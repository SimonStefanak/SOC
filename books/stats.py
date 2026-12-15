"""Reading stats for the profile page.

Everything is computed here, in Python; the template only prints the numbers
and uses the ready-made percentages as bar heights/widths."""
from decimal import Decimal

from django.db.models import Count
from django.utils import timezone

from .models import Genre, UserBook

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MAX_YEARS = 12   # the all-time chart shows at most the last twelve years


def short_number(n):
    """1234 -> "1.2k", so page totals fit above a narrow bar."""
    if n < 1000:
        return str(n)
    return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "k"


def percent(value, biggest):
    return f"{value / biggest * 100:.1f}" if biggest else "0"


def reading_stats(user, scope):
    """scope is "year" (books finished this calendar year) or "all"."""
    today = timezone.localdate()
    finished = UserBook.objects.filter(user=user, status=UserBook.Status.READ)
    if scope == "year":
        finished = finished.filter(date_finished__year=today.year)
    rows = list(finished.values("rating", "pages", "date_started", "date_finished"))

    # ---- the five tiles: books, pages, average rating (centre), average pages, average days ----
    ratings = [r["rating"] for r in rows if r["rating"]]
    # days from start to finish, counting both days (started and finished on one day = 1 day)
    spans = [
        (r["date_finished"] - r["date_started"]).days + 1
        for r in rows
        if r["date_started"] and r["date_finished"] and r["date_finished"] >= r["date_started"]
    ]
    page_counts = [r["pages"] for r in rows if r["pages"]]
    tiles = {
        "books": len(rows),
        "pages": sum(page_counts),
        "avg_rating": sum(ratings) / len(ratings) if ratings else None,
        # only books with a page count: a missing number would drag the average down
        "avg_pages": round(sum(page_counts) / len(page_counts)) if page_counts else None,
        "avg_days": round(sum(spans) / len(spans)) if spans else None,
    }

    # ---- books and pages per month (this year) or per year (all time) ----
    dated = [r for r in rows if r["date_finished"]]
    if scope == "year":
        keys = list(range(1, 13))
        key_of = lambda d: d.month   # noqa: E731
        labels = [(name, name[0]) for name in MONTHS]          # (label, label on narrow phones)
    else:
        first = min((r["date_finished"].year for r in dated), default=today.year)
        keys = list(range(max(first, today.year - MAX_YEARS + 1), today.year + 1))
        key_of = lambda d: d.year    # noqa: E731
        labels = [(str(y), f"’{y % 100:02d}") for y in keys]
    books_by = dict.fromkeys(keys, 0)
    pages_by = dict.fromkeys(keys, 0)
    latest = {}       # column -> latest finish date in it (where the Calendar link lands)
    for r in dated:
        k = key_of(r["date_finished"])
        if k in books_by:
            books_by[k] += 1
            pages_by[k] += r["pages"] or 0
            latest[k] = max(latest.get(k, r["date_finished"]), r["date_finished"])
    most_books, most_pages = max(books_by.values()), max(pages_by.values())
    columns = [
        {
            "label": label, "short": short,
            "books": books_by[k], "books_p": percent(books_by[k], most_books),
            "pages": pages_by[k], "pages_text": short_number(pages_by[k]), "pages_p": percent(pages_by[k], most_pages),
            # the Calendar's month heading to jump to (a year column: its latest month); none for empty columns
            "anchor": f"m-{latest[k]:%Y-%m}" if k in latest else "",
        }
        for k, (label, short) in zip(keys, labels)
    ]

    # ---- how the ratings spread over 1-5 stars: each bar is that rating and the half star above
    # (4 = 4 and 4.5; 1 also takes 0.5), the same groups as the rating filter on the Finished page ----
    spread = dict.fromkeys(range(5, 0, -1), 0)
    for rating in ratings:
        spread[min(5, max(1, int(rating)))] += 1
    most_rated = max(spread.values())
    rating_bars = [{"stars": n, "glyphs": "★" * n, "count": c, "p": percent(c, most_rated)} for n, c in spread.items()]

    # ---- top five genres among the finished books ----
    genres = list(
        Genre.objects.filter(bookgenre__book__in=finished.values("book"))
        .annotate(n=Count("bookgenre__book", distinct=True))
        .order_by("-n", "name")[:5]
    )
    most_genre = genres[0].n if genres else 0
    genre_bars = [{"name": g.name, "slug": g.slug, "count": g.n, "p": percent(g.n, most_genre)} for g in genres]

    return {
        "scope": scope,
        "year": today.year,
        "tiles": tiles,
        "columns": columns,
        "per": "month" if scope == "year" else "year",
        # finished books in the chart that have no page count yet (pages view says so)
        "missing_pages": sum(1 for r in dated if not r["pages"]),
        "rated": len(ratings),
        "rating_bars": rating_bars,
        "genre_bars": genre_bars,
    }
