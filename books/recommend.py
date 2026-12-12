"""Recommended for you: books that match the genres and decades of what a reader liked.

How it works, in three steps:
1. Taste: take the reader's liked books and books they rated well, and count which
   genres and which publication decades they come from (each book adds its weight).
2. Score: every book the reader hasn't shelved gets points for each of those genres it
   has, plus a smaller bonus if it comes from one of those decades.
3. Pick: highest score first (ties go to the more popular book), with at most a couple
   of books per author and one per series, so the list isn't all one saga.
"""
from collections import Counter, defaultdict

from django.db.models import Case, FloatField, Q, Sum, Value, When

from .models import Book, BookGenre, UserBook

# ---- settings you can tune ----
MIN_TASTE_BOOKS = 3        # fewer taste books than this -> no recommendations yet
TOP_GENRES = 5             # how many of the reader's genres count
TOP_DECADES = 3            # how many of the reader's decades count
DECADE_WEIGHT = 0.5        # a decade match is worth half as much as all genres together
MIN_RATINGS = 5000         # only fairly well-known books, so the list feels trustworthy
CANDIDATES = 300           # best-scored books looked at before author/series limits
PER_AUTHOR = 2
PER_SERIES = 1
GOOD_RATING = 4            # rated this or higher = "I liked it"


def _taste_weight(entry):
    """How much one shelf entry says about the reader's taste."""
    weight = 0.0
    if entry.favorite:
        weight += 2.0
    if entry.rating is not None and entry.rating >= GOOD_RATING:
        weight += float(entry.rating) - 3      # 4 -> 1, 4.5 -> 1.5, 5 -> 2
    return weight


def reader_taste(user):
    """The reader's genres and decades as {id_or_decade: share}, each adding up to 1.
    Returns None while there aren't enough liked or well-rated books."""
    entries = (UserBook.objects.filter(user=user)
               .filter(Q(favorite=True) | Q(rating__gte=GOOD_RATING))
               .select_related("book"))
    weights = {e.book_id: _taste_weight(e) for e in entries}
    weights = {book_id: w for book_id, w in weights.items() if w > 0}
    if len(weights) < MIN_TASTE_BOOKS:
        return None

    genres = Counter()
    for book_id, genre_id in BookGenre.objects.filter(book_id__in=weights).values_list("book_id", "genre_id"):
        genres[genre_id] += weights[book_id]

    decades = Counter()
    for e in entries:
        year = e.book.original_publication_year
        if year and e.book_id in weights:
            decades[year // 10 * 10] += weights[e.book_id]

    def shares(counter, top):
        best = counter.most_common(top)
        total = sum(w for _, w in best) or 1
        return {key: w / total for key, w in best}

    return {"genres": shares(genres, TOP_GENRES), "decades": shares(decades, TOP_DECADES)}


def _candidates(taste, count):
    """The `count` best-scored well-known books for this taste, best first, as
    (book_id, author, series_id). This is the slow part, so it is cached by taste: it only
    changes when the reader likes or rates a book, not when they shelve one.

    Two small queries that SQLite answers from indexes alone, so the big rows with
    descriptions are never opened (about 0.2 s instead of 0.7 s, or 4 s with a cold disk):
    the well-known books' year/popularity/author/series (book_pick_ix), and each one's genre
    points (BookGenre). The decade bonus and the ordering are then done here."""
    genre_shares, decade_shares = taste["genres"], taste["decades"]

    well_known = Book.objects.filter(goodreads_ratings_count__gte=MIN_RATINGS)
    info = {book_id: (year, ratings, author, series_id) for book_id, year, ratings, author, series_id
            in well_known.values_list("id", "original_publication_year", "goodreads_ratings_count",
                                      "author", "series_id")}

    # Points for each of the reader's genres the book has (shares add up to 1 at most)
    genre_score = Sum(Case(
        *[When(genre_id=g, then=Value(share)) for g, share in genre_shares.items()],
        default=Value(0.0), output_field=FloatField(),
    ))
    genre_points = dict(BookGenre.objects
                        .filter(genre_id__in=genre_shares, book_id__in=well_known.values("id"))
                        .order_by().values("book_id").annotate(points=genre_score)
                        .values_list("book_id", "points"))

    def score(book_id):
        year = info[book_id][0]
        # a smaller bonus for a matching decade
        decade = decade_shares.get(year // 10 * 10, 0) * DECADE_WEIGHT if year is not None else 0
        return genre_points[book_id] + decade

    best = sorted(genre_points, key=lambda book_id: (-score(book_id), -info[book_id][1]))[:count]
    return [(book_id, info[book_id][2], info[book_id][3]) for book_id in best]


def _pick(candidates, shelved, limit):
    """Best first, skipping shelved books, at most PER_AUTHOR per author and PER_SERIES per series."""
    picked, per_author, per_series = [], defaultdict(int), defaultdict(int)
    for book_id, author, series_id in candidates:
        if book_id in shelved:
            continue
        if per_author[author] >= PER_AUTHOR:
            continue
        if series_id and per_series[series_id] >= PER_SERIES:
            continue
        per_author[author] += 1
        if series_id:
            per_series[series_id] += 1
        picked.append(book_id)
        if len(picked) == limit:
            break
    return picked


def _as_books(ids):
    books = Book.objects.in_bulk(ids)
    return [books[book_id] for book_id in ids if book_id in books]


def _shelved(user):
    return set(UserBook.objects.filter(user=user).values_list("book_id", flat=True))


def _room(shelved):
    """Shelved books are skipped after the query, so fetch that many extra candidates
    (rounded up to a hundred, so the cache key doesn't change with every book)."""
    return CANDIDATES + -(-len(shelved) // 100) * 100


def recommended_for(user, limit=12):
    """Up to `limit` books for this reader, or None if their taste isn't known yet."""
    taste = reader_taste(user)
    if taste is None:
        return None
    shelved = _shelved(user)
    return _as_books(_pick(_candidates(taste, _room(shelved)), shelved, limit))


CACHE_SECONDS = 60 * 60 * 24
PAGE_LENGTH = 48          # books on the Recommended for you page (the home row shows the first 12)


def cached_recommendations(user, limit=PAGE_LENGTH):
    """recommended_for(), with the slow candidate query kept in the cache.
    The key is the reader's taste itself (rounded), so:
    - shelving a book needs no new query, the book is just skipped from the cached candidates;
    - liking or rating a book changes the taste, so the next visit gets a fresh list;
    - two readers with the same taste share one cache entry."""
    import hashlib

    from django.core.cache import cache

    taste = reader_taste(user)
    if taste is None:
        return []
    shelved = _shelved(user)
    room = _room(shelved)
    fingerprint = repr((sorted((g, round(w, 4)) for g, w in taste["genres"].items()),
                        sorted((d, round(w, 4)) for d, w in taste["decades"].items()), room))
    key = "recommend:" + hashlib.md5(fingerprint.encode()).hexdigest()
    candidates = cache.get(key)
    if candidates is None:
        candidates = _candidates(taste, room)
        cache.set(key, candidates, CACHE_SECONDS)
    return _as_books(_pick(candidates, shelved, limit))
