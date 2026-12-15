"""Best-rated lists: the Top 100 and the best rated books in each genre.

Every list starts from the weighted rating (the Bayesian average IMDb uses for its Top 250):

    weighted = (v * R + m * C) / (v + m)

    R = the book's average rating        v = its number of ratings
    C = the average the book is pulled towards (see below)
    m = how many ratings a book needs before its own average is trusted halfway

On top of that, four corrections against bias in the Goodreads data:

1. Genre levels (Top 100 only). Readers of some genres rate everything higher (comics 4.15,
   fantasy 3.98) than others (literary fiction 3.74). So in the Top 100 each book is compared
   with its own main genre: C is that genre's average, and books are ordered by how far their
   weighted rating rises above it. Inside one genre's list everyone shares the genre, so there
   C is simply the catalogue average.
2. Sequels. Book 7 of a series is only rated by readers who loved books 1-6, so late sequels
   always score high. Only standalone books and the first book of each series take part.
3. Not really books. Box sets, sheet music, comic issues, movie companions and study guides
   are left out of the lists (they stay in the catalogue and in search).
4. One author everywhere. At most PER_AUTHOR books per author in a list.

The lists only change when the catalogue is re-imported, so each one is worked out once and
kept in Django's cache (a file cache, so it survives restarts). The import
commands call refresh() at the end, so new books show up in the lists straight away.
"""
import re
from collections import defaultdict

from django.core.cache import cache

from .models import Book, BookGenre, Genre

M_RATINGS = 50_000         # m: trust threshold in number of ratings
PER_AUTHOR = 2             # most books by one author in a list
TOP_LENGTH = 100
GENRE_LIST_LENGTH = 100    # a Top 100 for every genre
CACHE_SECONDS = 30 * 24 * 60 * 60   # imports call refresh(), so the lists can be kept long

# Genres that share many books but shouldn't share list places: a book shelved under both goes
# only to the list of the genre more readers shelved it under (BookGenre.tag_count), e.g.
# The Name of the Wind -> Fantasy (24,071 vs 394), Dune -> Science Fiction (21,264 vs 2,860).
# An exact tie keeps the book in both.
EXCLUSIVE_GENRES = [("Fantasy", "Science Fiction")]

# Genres with their own list and no other. A book belongs to one when at least `share` as many
# readers shelved it under that genre as under its strongest genre; it is then taken out of every
# other genre list. Books below the line are not in that genre's list at all.
# - Comics, 0.3: Maus, Saga, Persepolis 1.0, Hellboy 0.48 are comics; Diary of a Wimpy Kid 0.25
#   and Captain Underpants 0.29 are illustrated novels.
# - Children, 0.5: Charlotte's Web, Matilda 1.0, The Little Prince 0.81, Narnia 0.52 are children's
#   books; Alice in Wonderland 0.46, The Lightning Thief 0.35, Harry Potter 0.27 and Treasure
#   Island 0.20 stay in Fantasy, Classics, ... (and leave the Children list).
# A book over the line for more than one keeps only the first of them in OWN_LIST_GENRES, so a
# children's comic (The Arrival) goes to Children and never to Graphic Novels & Comics.
COMICS_GENRE = "Graphic Novels & Comics"
COMIC_SHARE = 0.3
CHILDREN_GENRE = "Children"
CHILDREN_SHARE = 0.5
# Comics readers shelve almost every comic under "comics", so for a comic the Children share
# always looks small. A comic therefore counts as a children's book from a lower line:
# Amulet 0.46, Roller Girl 0.44, Smile 0.30, Drama 0.24, Bone 0.15 and every Calvin and Hobbes
# collection (0.14-0.28, so the whole series goes together) go to Children; Avatar 0.11 and
# The Far Side 0.04 (18 votes) stay in Graphic Novels & Comics.
CHILDREN_COMICS_SHARE = 0.13
OWN_LIST_GENRES = [(CHILDREN_GENRE, CHILDREN_SHARE), (COMICS_GENRE, COMIC_SHARE)]   # first wins

# Box sets: a range as series position ("A Song of Ice and Fire, #1-4") or these words in the title
BOX_SET_TITLE = r"(box(ed)? ?set|collection|omnibus|books? [0-9]+ ?- ?[0-9]+)"
# Things that aren't books in their own right
NOT_A_BOOK_TITLE = (r"(sheet music|for soprano|comic book, issue|issue #|movie companion|"
                    r"official illustrated|tribute guide|colou?ring book|graphic novel|sparknotes|cliffsnotes|study guide)")


def _leading_number(position):
    """'3: Part 2 of 2' -> 3.0, '0.5' -> 0.5, '' -> None"""
    found = re.match(r"\s*(\d+(?:\.\d+)?)", position or "")
    return float(found.group(1)) if found else None


def _eligible_rows():
    """The books that may appear in a ranked list, as plain dicts, plus each one's main genre."""
    books = (Book.objects
             .filter(goodreads_ratings_count__gt=0, goodreads_avg_rating__isnull=False)
             .exclude(series_position__contains="-")
             .exclude(title__iregex=BOX_SET_TITLE)
             .exclude(title__iregex=NOT_A_BOOK_TITLE)
             .values("id", "author", "series_id", "series_position",
                     "goodreads_avg_rating", "goodreads_ratings_count"))
    rows = list(books)

    # First book of each series = the lowest position from 1 up. Prequels and novellas numbered
    # 0 or 0.5 ("Harry Potter: The Prequel") don't count, unless a series has nothing else.
    first, first_any = {}, {}
    for row in rows:
        number = _leading_number(row["series_position"])
        if row["series_id"] and number is not None:
            first_any[row["series_id"]] = min(number, first_any.get(row["series_id"], number))
            if number >= 1:
                first[row["series_id"]] = min(number, first.get(row["series_id"], number))
    first = {**first_any, **first}
    rows = [row for row in rows
            if not row["series_id"] or _leading_number(row["series_position"]) == first.get(row["series_id"])]

    # Main genre = the genre most readers shelved the book under
    main_genre = {}
    for book_id, genre_id in BookGenre.objects.order_by("book_id", "-tag_count").values_list("book_id", "genre_id"):
        main_genre.setdefault(book_id, genre_id)
    for row in rows:
        row["genre_id"] = main_genre.get(row["id"])
        row["R"] = float(row["goodreads_avg_rating"])
        row["v"] = row["goodreads_ratings_count"]
    return rows


def _weighted(row, c):
    return (row["v"] * row["R"] + M_RATINGS * c) / (row["v"] + M_RATINGS)


def _pick(scored, length):
    """Best score first, at most PER_AUTHOR books per author; returns [(book_id, score)]."""
    scored.sort(key=lambda pair: (-pair[1], -pair[0]["v"]))
    picked, per_author = [], defaultdict(int)
    for row, score in scored:
        if per_author[row["author"]] >= PER_AUTHOR:
            continue
        per_author[row["author"]] += 1
        picked.append((row["id"], score))
        if len(picked) == length:
            break
    return picked


def _as_books(picked):
    """[(id, score)] -> Book objects in that order, each with .rank_score."""
    books = Book.objects.in_bulk([book_id for book_id, _ in picked])
    result = []
    for book_id, score in picked:
        book = books[book_id]
        book.rank_score = score
        result.append(book)
    return result


def _catalog_average(rows):
    return sum(row["R"] for row in rows) / len(rows) if rows else 0.0


def genre_averages(rows=None):
    """{genre_id: average rating of books whose main genre it is}"""
    rows = rows if rows is not None else _eligible_rows()
    total, count = defaultdict(float), defaultdict(int)
    for row in rows:
        total[row["genre_id"]] += row["R"]
        count[row["genre_id"]] += 1
    return {genre_id: total[genre_id] / count[genre_id] for genre_id in total}


def _build_all():
    """Work out every ranked list in one pass over the catalogue and cache them together:
    the Top 100, the genre levels used by rank_scores, and a Top 100 for every genre.
    (Reading the catalogue is the slow part, about 3 s, so it is done once, not per list.)"""
    rows = _eligible_rows()
    averages = genre_averages(rows)
    catalog = _catalog_average(rows)

    scored = []
    for row in rows:
        c = averages.get(row["genre_id"], catalog)
        scored.append((row, _weighted(row, c) - c))
    top = _pick(scored, TOP_LENGTH)

    # genre lists: a book counts in every genre it is shelved under, not only its main one
    by_id = {row["id"]: row for row in rows}
    shelved = defaultdict(dict)                 # book_id -> {genre_id: tag_count}
    for book_id, genre_id, tag_count in BookGenre.objects.values_list("book_id", "genre_id", "tag_count"):
        if book_id in by_id:
            shelved[book_id][genre_id] = tag_count
    _separate_own_lists(shelved)
    _apply_exclusive_genres(shelved)
    members = defaultdict(list)
    for book_id, genre_counts in shelved.items():
        for genre_id in genre_counts:
            members[genre_id].append(by_id[book_id])
    genres = {genre_id: _pick([(row, _weighted(row, catalog)) for row in genre_rows], GENRE_LIST_LENGTH)
              for genre_id, genre_rows in members.items()}

    cache.set_many({
        "rankings:top": top,
        "rankings:levels": (averages, catalog),
        "rankings:genres": genres,
    }, CACHE_SECONDS)
    return top, (averages, catalog), genres


def _separate_own_lists(shelved):
    """Comics and children's books go only to their own list; other books leave those lists
    (see OWN_LIST_GENRES). shelved: {book_id: {genre_id: tag_count}}, changed in place."""
    ids = dict(Genre.objects.filter(name__in=[name for name, _ in OWN_LIST_GENRES]).values_list("name", "pk"))
    own = [(ids[name], share) for name, share in OWN_LIST_GENRES if name in ids]
    for genre_counts in shelved.values():
        present = [(g, share) for g, share in own if g in genre_counts]
        if not present:
            continue
        strongest = max(genre_counts.values())
        belongs = [g for g, share in present if genre_counts[g] >= share * strongest]
        # a comic counts as a children's book from the lower CHILDREN_COMICS_SHARE line
        if (ids.get(COMICS_GENRE) in belongs and ids.get(CHILDREN_GENRE) in genre_counts
                and genre_counts[ids[CHILDREN_GENRE]] >= CHILDREN_COMICS_SHARE * strongest):
            belongs.insert(0, ids[CHILDREN_GENRE])
        if belongs:
            keep = belongs[0]             # OWN_LIST_GENRES order: Children before comics
            for genre_id in [g for g in genre_counts if g != keep]:
                del genre_counts[genre_id]
        else:
            for g, _ in present:
                del genre_counts[g]


def _apply_exclusive_genres(shelved):
    """For each EXCLUSIVE_GENRES group, keep a book only in the genre with the most shelvings.
    shelved: {book_id: {genre_id: tag_count}}, changed in place."""
    names = {name for group in EXCLUSIVE_GENRES for name in group}
    ids = dict(Genre.objects.filter(name__in=names).values_list("name", "pk"))
    for group in EXCLUSIVE_GENRES:
        group_ids = [ids[name] for name in group if name in ids]
        for genre_counts in shelved.values():
            present = [g for g in group_ids if g in genre_counts]
            if len(present) < 2:
                continue
            strongest = max(genre_counts[g] for g in present)
            for g in present:
                if genre_counts[g] < strongest:
                    del genre_counts[g]


def refresh():
    """Work the lists out again and replace the cached ones (after an import)."""
    _build_all()


def top_100():
    """The Top 100: how far each book's weighted rating rises above its own genre's average."""
    picked = cache.get("rankings:top")
    if picked is None:
        picked = _build_all()[0]
    return _as_books(picked)


def genre_lists():
    """{genre_id: [(book_id, score), ...]} – every genre's Top 100, best first (cached)."""
    genres = cache.get("rankings:genres")
    if genres is None:
        genres = _build_all()[2]
    return genres


def best_in_genre(genre):
    """Best rated books in one genre (any of its genres, not only the main one), best first."""
    return _as_books(genre_lists().get(genre.pk, []))


def genre_covers(genre_ids, per_list=3, used=None):
    """{genre_id: [Book, ...]}: covers for each genre's stack, in list order. The same book is
    often near the top of several genres (The Name of the Wind: Fantasy, Science Fiction,
    Adventure), so a book already used by an earlier card on the page (`used`, a set of ids,
    updated here) is skipped for the next one down the list. One query for all of them."""
    used = set() if used is None else used
    genres = genre_lists()
    firsts = {}
    for genre_id in genre_ids:
        picked = []
        for book_id, _ in genres.get(genre_id, []):
            if book_id not in used:
                picked.append(book_id)
                used.add(book_id)
                if len(picked) == per_list:
                    break
        firsts[genre_id] = picked
    books = Book.objects.in_bulk([book_id for ids in firsts.values() for book_id in ids])
    return {genre_id: [books[book_id] for book_id in ids if book_id in books] for genre_id, ids in firsts.items()}


def most_popular(books=None):
    """Books by number of ratings, most first (box sets and non-books left out)."""
    books = Book.objects.all() if books is None else books
    return (books.exclude(series_position__contains="-")
                 .exclude(title__iregex=BOX_SET_TITLE)
                 .exclude(title__iregex=NOT_A_BOOK_TITLE)
                 .order_by("-goodreads_ratings_count", "title"))


def _levels():
    """(genre averages, catalogue average), cached like the lists."""
    levels = cache.get("rankings:levels")
    if levels is None:
        levels = _build_all()[1]
    return levels


def rank_scores(books):
    """{book_id: score} with the Top 100 logic (how far the weighted rating rises above the
    book's own genre), for any books, e.g. the books of a published list. No filters here:
    the list decides which books are in it. Books without ratings get no score."""
    averages, catalog = _levels()
    ids = [book.id for book in books]
    main_genre = {}
    for book_id, genre_id in (BookGenre.objects.filter(book_id__in=ids)
                              .order_by("book_id", "-tag_count").values_list("book_id", "genre_id")):
        main_genre.setdefault(book_id, genre_id)
    scores = {}
    for book in books:
        if not book.goodreads_ratings_count or book.goodreads_avg_rating is None:
            continue
        row = {"R": float(book.goodreads_avg_rating), "v": book.goodreads_ratings_count}
        c = averages.get(main_genre.get(book.id), catalog)
        scores[book.id] = _weighted(row, c) - c
    return scores
