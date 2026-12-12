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

from django.db.models import Case, F, FloatField, Q, Sum, Value, When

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


def recommended_for(user, limit=12):
    """Up to `limit` books for this reader, or None if their taste isn't known yet."""
    taste = reader_taste(user)
    if taste is None:
        return None
    genre_shares, decade_shares = taste["genres"], taste["decades"]

    # Points for each of the reader's genres the book has (shares add up to 1 at most)
    genre_score = Sum(Case(
        *[When(bookgenre__genre_id=g, then=Value(share)) for g, share in genre_shares.items()],
        default=Value(0.0), output_field=FloatField(),
    ))
    # A smaller bonus for a matching decade
    decade_score = Case(
        *[When(original_publication_year__gte=d, original_publication_year__lt=d + 10,
               then=Value(share * DECADE_WEIGHT)) for d, share in decade_shares.items()],
        default=Value(0.0), output_field=FloatField(),
    )

    shelved = UserBook.objects.filter(user=user).values("book_id")
    candidates = (Book.objects
                  .filter(bookgenre__genre_id__in=genre_shares, goodreads_ratings_count__gte=MIN_RATINGS)
                  .exclude(id__in=shelved)
                  .annotate(genre_score=genre_score)
                  .annotate(score=F("genre_score") + decade_score)
                  .order_by("-score", "-goodreads_ratings_count")[:CANDIDATES])

    picked, per_author, per_series = [], defaultdict(int), defaultdict(int)
    for book in candidates:
        if per_author[book.author] >= PER_AUTHOR:
            continue
        if book.series_id and per_series[book.series_id] >= PER_SERIES:
            continue
        per_author[book.author] += 1
        if book.series_id:
            per_series[book.series_id] += 1
        picked.append(book)
        if len(picked) == limit:
            break
    return picked


CACHE_SECONDS = 60 * 60 * 24
PAGE_LENGTH = 48          # books on the Recommended for you page (the home row shows the first 12)


def cached_recommendations(user, limit=PAGE_LENGTH):
    """recommended_for(), kept in the cache because the query takes a few seconds.
    The key includes how many books the reader has shelved and when they last changed
    one, so liking, rating or shelving a book gives a fresh list on the next visit."""
    from django.core.cache import cache
    from django.db.models import Count, Max

    shelf = UserBook.objects.filter(user=user).aggregate(n=Count("id"), last=Max("updated_at"))
    stamp = shelf["last"].timestamp() if shelf["last"] else 0
    key = f"recommend:{user.pk}:{shelf['n']}:{stamp}:{limit}"
    books = cache.get(key)
    if books is None:
        books = recommended_for(user, limit) or []
        cache.set(key, books, CACHE_SECONDS)
    return books
