"""Community stats (the admin Community page, views.staff_community).

Every number here is about all readers together, never about one reader. The view calls
community_stats(scope) and the template only prints what comes back: bar sizes are ready-made
percentages ("p"), and the growth chart comes with its SVG coordinates already worked out.

scope is the range switch at the top of the page:
- "month": since the 1st of this month   - "year": since 1 January   - "all": everything
It applies to the tiles, the rating spread, the genres and the two tables. The "Books finished"
chart and the growth chart have their own time axis, so they ignore it. The want-list size is a
snapshot of today, so it ignores it too.

What "in this range" means for each number (the data has no other dates to go by):
- readers: accounts created in it (date_joined); "all" = every account
- books on shelves: added_at (when the book first went on a shelf)
- ratings, reviews: updated_at (when the shelf entry last changed; ratings have no date of their own)
- finish rate: books started in it (date_started, or added_at if no start date was entered)
- time to finish, pages, genres, finished per month: date_finished
"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import mean, median

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.utils import timezone

from .models import Book, BookGenre, Genre, UserBook

SCOPES = ("month", "year", "all")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MAX_YEARS = 8          # the yearly chart shows at most this many years
TOP_GENRES = 6
TABLE_ROWS = 5
MIN_RATINGS = 3        # "Best books": a book needs this many ratings to be ranked...
WEIGHT = 3             # ...and is pulled towards the site average as if it had 3 more average ones
GROWTH_POINTS = 12     # the growth line has at most this many points (one per week, or spread out)
SVG_W, SVG_H, SVG_TOP = 1104, 180, 10     # the growth chart's drawing box; SVG_TOP = room above the top gridline


def percent(value, biggest):
    """Bar size as a CSS percentage string, e.g. "70.7"."""
    return f"{value / biggest * 100:.1f}" if biggest else "0.0"


def short(n):
    """12 -> "12", 2.5 -> "2.5", 2.0 -> "2" (for medians and averages)."""
    return f"{n:.1f}".rstrip("0").rstrip(".") if n is not None else "–"


def nice_scale(biggest, lines=4):
    """A round step and top for a chart axis: about `lines` gridlines, each a 1, 2 or 5 times
    10, 100, ... step. nice_scale(48) -> (20, 60), nice_scale(396) -> (100, 400), nice_scale(3) -> (1, 3)."""
    if biggest <= 0:
        return 1, 1
    raw = biggest / lines
    magnitude = 10 ** (len(str(int(raw))) - 1) if raw >= 1 else 1
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
    return step, -(-biggest // step) * step


def _start(scope, today):
    if scope == "month":
        return today.replace(day=1)
    if scope == "year":
        return today.replace(month=1, day=1)
    return None


def _since(start, field):
    """A filter for "this field is in the range" (a date-and-time field compared from midnight)."""
    return {f"{field}__date__gte": start} if start else {}


# ---------------------------------------------------------------- the tiles

def _tiles(start):
    users = get_user_model().objects.filter(is_active=True)
    entries = UserBook.objects.all()
    started = entries.filter(status__in=[UserBook.Status.READING, UserBook.Status.READ])
    if start:
        # started in the range: by the start date if there is one, otherwise by when it was shelved
        started = [e for e in started.only("status", "date_started", "added_at")
                   if (e.date_started or timezone.localtime(e.added_at).date()) >= start]
    else:
        started = list(started.only("status"))
    finished_of_started = sum(e.status == UserBook.Status.READ for e in started)

    finished = entries.filter(status=UserBook.Status.READ)
    if start:
        finished = finished.filter(date_finished__gte=start)
    spans = [(e.date_finished - e.date_started).days + 1
             for e in finished.exclude(date_started=None).exclude(date_finished=None)
             if e.date_finished >= e.date_started]
    pages = list(finished.exclude(pages=None).values_list("pages", flat=True))

    # want list size: a snapshot of today, over readers with at least one book on any shelf
    want = Counter(entries.filter(status=UserBook.Status.TO_READ).values_list("user_id", flat=True))
    shelvers = set(entries.values_list("user_id", flat=True))
    want_sizes = [want.get(user_id, 0) for user_id in shelvers]

    return {
        "readers": users.filter(**_since(start, "date_joined")).count(),
        "shelved": entries.filter(**_since(start, "added_at")).count(),
        "ratings": entries.exclude(rating=None).filter(**_since(start, "updated_at")).count(),
        "reviews": entries.exclude(review_text=None).exclude(review_text="").filter(**_since(start, "updated_at")).count(),
        "finish_rate": round(finished_of_started / len(started) * 100) if started else None,
        "days_median": round(median(spans)) if spans else None,
        "want_median": short(median(want_sizes)) if want_sizes else None,
        "want_average": short(mean(want_sizes)) if want_sizes else None,
        "pages_average": round(mean(pages)) if pages else None,
        "pages_books": len(pages),
    }


# ---------------------------------------------------------------- books finished (month / year)

def _finished_chart(today):
    """{"month": {"total": cols, "reader": cols}, "year": {...}}. Total = books finished;
    per reader = the median among readers who finished at least one book then (readers who
    finished none would just pull every bar to 0), with the average next to it."""
    rows = list(UserBook.objects.filter(status=UserBook.Status.READ).exclude(date_finished=None)
                .values_list("user_id", "date_finished"))
    first_year = min((d.year for _, d in rows), default=today.year)
    years = list(range(max(first_year, today.year - MAX_YEARS + 1), today.year + 1))
    spans = {
        "month": ([(today.year, m) for m in range(1, 13)], lambda d: (d.year, d.month),
                  [(name, name[0]) for name in MONTHS]),
        "year": (years, lambda d: d.year, [(str(y), f"’{y % 100:02d}") for y in years]),
    }
    chart = {}
    for span, (keys, key_of, labels) in spans.items():
        per_reader = {k: Counter() for k in keys}
        for user_id, day in rows:
            k = key_of(day)
            if k in per_reader:
                per_reader[k][user_id] += 1
        totals = [sum(per_reader[k].values()) for k in keys]
        medians = [median(per_reader[k].values()) if per_reader[k] else 0 for k in keys]
        averages = [mean(per_reader[k].values()) if per_reader[k] else 0 for k in keys]
        chart[span] = {
            "total": [{"label": lab, "short": sh, "value": t, "text": str(t) if t else "", "p": percent(t, max(totals))}
                      for (lab, sh), t in zip(labels, totals)],
            "reader": [{"label": lab, "short": sh, "value": m, "text": short(m) if m else "",
                        "average": short(a) if m else "", "p": percent(m, max(medians))}
                       for (lab, sh), m, a in zip(labels, medians, averages)],
        }
    return chart


# ---------------------------------------------------------------- ratings and genres

def _rating_spread(start):
    """Ten bars, ½ to 5 stars (ratings are in half stars)."""
    counts = Counter(UserBook.objects.exclude(rating=None).filter(**_since(start, "updated_at"))
                     .values_list("rating", flat=True))
    steps = [Decimal(n) / 2 for n in range(1, 11)]
    most = max((counts[s] for s in steps), default=0)
    labels = ["½", "1", "1½", "2", "2½", "3", "3½", "4", "4½", "5"]
    return [{"label": lab, "count": counts[s], "p": percent(counts[s], most)} for lab, s in zip(labels, steps)]


def _genres(start):
    finished = UserBook.objects.filter(status=UserBook.Status.READ)
    if start:
        finished = finished.filter(date_finished__gte=start)
    genres = list(Genre.objects.filter(bookgenre__book__user_books__in=finished)
                  .annotate(n=Count("bookgenre__book__user_books", distinct=True))
                  .order_by("-n", "name")[:TOP_GENRES])
    most = genres[0].n if genres else 0
    return [{"name": g.name, "slug": g.slug, "count": g.n, "p": percent(g.n, most)} for g in genres]


# ---------------------------------------------------------------- growth since launch

def _growth(today):
    """Readers and books added, as running totals at the end of each week since the first
    account. More than GROWTH_POINTS weeks are thinned out to GROWTH_POINTS points, always
    keeping the first and the latest week. Returns the SVG coordinates ready to draw."""
    users = list(get_user_model().objects.values_list("date_joined", flat=True))
    if not users:
        return None
    added = sorted(timezone.localtime(a).date() for a in UserBook.objects.values_list("added_at", flat=True))
    joined = sorted(timezone.localtime(j).date() for j in users)
    first_monday = joined[0] - timedelta(days=joined[0].weekday())
    weeks = []
    week = first_monday
    while week <= today:
        weeks.append(week)
        week += timedelta(days=7)
    if len(weeks) > GROWTH_POINTS:
        step = (len(weeks) - 1) / (GROWTH_POINTS - 1)
        weeks = [weeks[round(i * step)] for i in range(GROWTH_POINTS)]

    def running(days):
        return [sum(d <= min(w + timedelta(days=6), today) for d in days) for w in weeks]

    series = {}
    n = len(weeks)
    labels = [f"{w.day} {MONTHS[w.month - 1]}" for w in weeks]
    for key, values in (("readers", running(joined)), ("books", running(added))):
        step, top = nice_scale(max(values))
        def y_of(v):
            return SVG_H - v / top * (SVG_H - SVG_TOP)
        points = [((i + 0.5) * SVG_W / n, y_of(v)) for i, v in enumerate(values)]
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        series[key] = {
            "line": line,
            "area": f"M{points[0][0]:.1f},{SVG_H} L" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)
                    + f" L{points[-1][0]:.1f},{SVG_H} Z",
            # the left-hand scale: round numbers from 0 to the top, each with its height on the chart
            "ticks": [{"value": v, "y": f"{y_of(v):.1f}", "top": f"{y_of(v) / SVG_H * 100:.2f}"}
                      for v in range(0, top + 1, step)],
            # the dots are HTML (round at any width), placed in percent of the chart box
            "dots": [{"left": f"{x / SVG_W * 100:.2f}", "top": f"{y / SVG_H * 100:.2f}", "value": v, "week": week}
                     for (x, y), v, week in zip(points, values, labels)],
            "first": values[0], "last": values[-1],
        }
    return {"series": series, "labels": labels, "count": n,
            "width": SVG_W, "height": SVG_H}


# ---------------------------------------------------------------- the two tables

def _best_books(start):
    """Best rated by BookLog readers: the weighted rating (like IMDb's Top 250, and like
    rankings.py does with Goodreads ratings), so 2 ratings of 5 don't beat 12 ratings of 4.6.
    weighted = (v * R + m * C) / (v + m): v = the book's number of ratings, R = their average,
    C = the average of every rating in the range, m = WEIGHT."""
    rated = list(UserBook.objects.exclude(rating=None).filter(**_since(start, "updated_at"))
                 .values_list("book_id", "rating"))
    if not rated:
        return []
    site_average = mean(float(r) for _, r in rated)
    by_book = defaultdict(list)
    for book_id, rating in rated:
        by_book[book_id].append(float(rating))
    scored = []
    for book_id, ratings in by_book.items():
        v = len(ratings)
        if v >= MIN_RATINGS:
            weighted = (v * mean(ratings) + WEIGHT * site_average) / (v + WEIGHT)
            scored.append((weighted, v, book_id))
    scored.sort(key=lambda s: (-s[0], -s[1]))
    books = Book.objects.in_bulk([b for _, _, b in scored[:TABLE_ROWS]])
    return [{"book": books[b], "ratings": v, "score": f"{w:.2f}"} for w, v, b in scored[:TABLE_ROWS]]


def _most_wanted(start):
    rows = (UserBook.objects.filter(status=UserBook.Status.TO_READ, **_since(start, "added_at"))
            .values("book_id").annotate(n=Count("user", distinct=True)).order_by("-n", "book__title")[:TABLE_ROWS])
    rows = list(rows)
    books = Book.objects.in_bulk([r["book_id"] for r in rows])
    return [{"book": books[r["book_id"]], "readers": r["n"]} for r in rows]


# ---------------------------------------------------------------- everything

def community_stats(scope):
    scope = scope if scope in SCOPES else "all"
    today = timezone.localdate()
    start = _start(scope, today)
    spread = _rating_spread(start)
    return {
        "scope": scope,
        "year": today.year,
        "tiles": _tiles(start),
        "finished": _finished_chart(today),
        "spread": spread,
        "rated": sum(bar["count"] for bar in spread),
        "genres": _genres(start),
        "growth": _growth(today),
        "best": _best_books(start),
        "wanted": _most_wanted(start),
        "min_ratings": MIN_RATINGS,
    }
