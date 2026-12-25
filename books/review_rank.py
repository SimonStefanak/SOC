"""Which reviews of a book come first (book page and the page with all reviews).

Featured reviews (pinned by an admin) are always on top. The others are sorted by points:

    finished the book (status Finished)          +3
    comes with a rating                          +1
    length: 40+ / 150+ / 300+ characters         +1 / +2 / +3
    reviewer has 5 or more books on their shelves +1
    each full year since the text was written    -1

Same points: the newer review first. The database does the sum, so a page only loads the
reviews it shows.
"""

from django.db.models import Case, Count, ExpressionWrapper, F, IntegerField, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce, ExtractDay, ExtractMonth, ExtractYear, Length
from django.utils import timezone

from .models import UserBook

FINISHED_POINTS = 3
RATING_POINTS = 1
LENGTH_POINTS = [(300, 3), (150, 2), (40, 1)]     # (at least this many characters, points), longest first
ESTABLISHED_BOOKS = 5
ESTABLISHED_POINTS = 1
POINTS_PER_YEAR = -1


def _points(*whens):
    """The points of the first condition that is true, otherwise 0."""
    return Case(*whens, default=Value(0), output_field=IntegerField())


def by_relevance(reviews, reader=None):
    """Sort UserBooks with a review_text, most relevant first. Each gets a .score.
    `reader` (who is looking) sees their own review above everything else."""
    today = timezone.localdate()
    shelved = (UserBook.objects.filter(user=OuterRef("user")).order_by()
               .values("user").annotate(n=Count("pk")).values("n"))
    return reviews.annotate(
        _length=Length("review_text"),
        _shelved=Coalesce(Subquery(shelved), 0),
        _month_day=ExpressionWrapper(ExtractMonth("reviewed_at") * 100 + ExtractDay("reviewed_at"), IntegerField()),
    ).annotate(
        # full years, like a birthday: this year's only counts once its day has come
        _years=ExpressionWrapper(
            today.year - ExtractYear("reviewed_at")
            - _points(When(_month_day__gt=today.month * 100 + today.day, then=Value(1))),
            IntegerField(),
        ),
    ).annotate(
        own=_points(When(user=reader, then=Value(1))) if reader else Value(0),
        score=ExpressionWrapper(
            _points(When(status=UserBook.Status.READ, then=Value(FINISHED_POINTS)))
            + _points(When(rating__isnull=False, then=Value(RATING_POINTS)))
            + _points(*[When(_length__gte=at_least, then=Value(points)) for at_least, points in LENGTH_POINTS])
            + _points(When(_shelved__gte=ESTABLISHED_BOOKS, then=Value(ESTABLISHED_POINTS)))
            + Coalesce(F("_years"), 0) * POINTS_PER_YEAR,
            IntegerField(),
        ),
    ).order_by("-own", "-review_featured", "-score", "-reviewed_at", "-pk")
