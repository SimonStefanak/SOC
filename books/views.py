import re
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.dateformat import format as format_date
from django.views.decorators.http import require_POST

from .forms import AccountForm, DeleteAccountForm, RegisterForm, ReviewForm, ShelfForm
from .models import Book, Genre, Profile, UserBook


def home(request):
    context = {}
    if request.user.is_authenticated:
        mine = UserBook.objects.filter(user=request.user).select_related("book")
        year = timezone.localdate().year

        # the book you started most recently (and haven't finished)
        context["current"] = (
            mine.filter(status=UserBook.Status.READING)
            .order_by("-date_started", "-updated_at")
            .first()
        )
        context["read_this_year"] = (
            mine.filter(status=UserBook.Status.READ, date_finished__year=year)
            .order_by("-date_finished", "-updated_at")
        )
        # genres of the books you've finished, most-finished first
        context["top_genres"] = (
            Genre.objects.filter(
                bookgenre__book__user_books__user=request.user,
                bookgenre__book__user_books__status=UserBook.Status.READ,
            )
            .annotate(read_count=Count("bookgenre__book", distinct=True))
            .order_by("-read_count", "name")[:8]
        )
    return render(request, "books/home/index.html", context)


@login_required
@require_POST
def finish_book(request, book_id):
    """'Mark as finished' on the homepage: shelf -> Finished, finish date -> today."""
    entry = get_object_or_404(UserBook, user=request.user, book_id=book_id)
    entry.status = UserBook.Status.READ
    entry.date_finished = entry.date_finished or timezone.localdate()
    entry.save()
    messages.success(request, f"Finished “{entry.book.title}”. Nice one!")
    return redirect("home")


@login_required
@require_POST
def quick_update(request, book_id):
    """Background save from the homepage card: changes only the fields that are
    sent (rating, favorite, review_text) and leaves shelf and dates alone."""
    entry = get_object_or_404(UserBook, user=request.user, book_id=book_id)
    fields = []

    if "rating" in request.POST:
        value = request.POST["rating"].strip()
        if value == "":
            entry.rating = None
        elif value.isdigit() and 1 <= int(value) <= 5:
            entry.rating = int(value)
        else:
            return JsonResponse({"ok": False, "errors": ["The rating must be 1 to 5 stars."]}, status=400)
        fields.append("rating")

    if "favorite" in request.POST:
        entry.favorite = request.POST["favorite"] == "true"
        fields += ["favorite", "liked_at"]   # UserBook.save() keeps liked_at in step

    if "review_text" in request.POST:
        entry.review_text = request.POST["review_text"].strip()
        fields.append("review_text")

    if fields:
        entry.save(update_fields=fields + ["updated_at"])
    return JsonResponse({"ok": True})


def search(request):
    """Search all books by title, author or ISBN. Every word must match
    (in the title or the author), most-rated books first."""
    query = request.GET.get("q", "").strip()[:200]
    page = None
    if query:
        books = Book.objects.all()
        digits = query.replace("-", "").replace(" ", "")
        if re.fullmatch(r"\d{9}[\dXx]|\d{13}", digits):  # looks like an ISBN-10 or ISBN-13
            books = books.filter(Q(isbn__iexact=digits) | Q(isbn13=digits))
        else:
            for word in query.split():
                books = books.filter(Q(title__icontains=word) | Q(author__icontains=word))
        books = books.order_by("-goodreads_ratings_count", "title")
        page = Paginator(books, 24).get_page(request.GET.get("page"))
    return render(request, "books/search/index.html", {"query": query, "page": page})


# The two shelf pages share one template; this is what differs between them.
SHELVES = {
    "to_read": {
        "filter": {"status": UserBook.Status.TO_READ},
        "title": "Want",
        "date_field": "added_at",        # a DateTimeField
        "date_label": "Date added",
        "card_label": "Added",
        "sorts": [
            ("-added", "Date added, newest", [F("added_at").desc()]),
            ("added", "Date added, oldest", [F("added_at").asc()]),
            ("title", "Title, A–Z", ["book__title"]),
            ("author", "Author, A–Z", ["book__author", "book__title"]),
        ],
        "empty": "Nothing on your Want shelf yet. Find a book and set it to “Want”.",
    },
    "finished": {
        "filter": {"status": UserBook.Status.READ},
        "title": "Finished",
        "date_field": "date_finished",   # a DateField, may be empty
        "date_label": "Date finished",
        "card_label": "Finished",
        "sorts": [
            ("-finished", "Date finished, newest", [F("date_finished").desc(nulls_last=True), "-updated_at"]),
            ("finished", "Date finished, oldest", [F("date_finished").asc(nulls_last=True), "updated_at"]),
            ("-rating", "Your rating, highest", [F("rating").desc(nulls_last=True), "book__title"]),
            ("title", "Title, A–Z", ["book__title"]),
            ("author", "Author, A–Z", ["book__author", "book__title"]),
        ],
        "empty": "No finished books yet. Mark a book as finished and it will land here.",
    },
    "liked": {
        "filter": {"favorite": True},      # any shelf: every book with the heart on
        "title": "Liked",
        "date_field": "liked_at",        # a DateTimeField
        "date_label": "Date liked",
        "card_label": "Liked",
        "sorts": [
            ("-liked", "Date liked, newest", [F("liked_at").desc(nulls_last=True), "-updated_at"]),
            ("liked", "Date liked, oldest", [F("liked_at").asc(nulls_last=True), "updated_at"]),
            ("-rating", "Your rating, highest", [F("rating").desc(nulls_last=True), "book__title"]),
            ("title", "Title, A–Z", ["book__title"]),
            ("author", "Author, A–Z", ["book__author", "book__title"]),
        ],
        "empty": "No liked books yet. Tap the heart on a book and it will show up here.",
    },
}
DATE_RANGES = [("7", "Last 7 days"), ("30", "Last 30 days"), ("365", "Last year")]


def _shelf_page(request, key):
    shelf = SHELVES[key]
    on_shelf = UserBook.objects.filter(user=request.user, **shelf["filter"])
    entries = on_shelf.select_related("book")

    # Date filter: only the values offered in the dropdown are accepted
    days = request.GET.get("added", "")
    if days in dict(DATE_RANGES):
        field = shelf["date_field"]
        since = timedelta(days=int(days))
        if field in ("added_at", "liked_at"):     # date-and-time fields
            entries = entries.filter(**{f"{field}__gte": timezone.now() - since})
        else:
            entries = entries.filter(**{f"{field}__gte": timezone.localdate() - since})
    else:
        days = ""

    # Genre filter: only genres that occur on this shelf are offered
    genres = Genre.objects.filter(bookgenre__book__user_books__in=on_shelf).distinct().order_by("name")
    genre = request.GET.get("genre", "")
    if genre and genres.filter(slug=genre).exists():
        entries = entries.filter(book__bookgenre__genre__slug=genre)
    else:
        genre = ""

    sorts = {value: ordering for value, _, ordering in shelf["sorts"]}
    sort = request.GET.get("sort", "")
    if sort not in sorts:
        sort = shelf["sorts"][0][0]
    entries = entries.order_by(*sorts[sort])

    return render(request, "books/shelf/index.html", {
        "shelf": shelf,
        "shelf_key": key,
        "entries": entries,
        "total": on_shelf.count(),
        "filtered": bool(days or genre),
        "date_ranges": DATE_RANGES,
        "genres": genres,
        "selected": {"added": days, "genre": genre, "sort": sort},
    })


@login_required
def to_be_read(request):
    return _shelf_page(request, "to_read")


@login_required
def finished(request):
    return _shelf_page(request, "finished")


@login_required
def liked(request):
    return _shelf_page(request, "liked")


def _save_entry(form):
    """Save the reader's UserBook row and return its status ("" = not on a shelf).

    - Shelf set to "Add to shelf" and nothing else filled in: the row is removed.
    - No shelf picked but something filled in (rating, review, dates, heart):
      a sensible shelf is chosen so the data isn't lost.
    """
    entry = form.save(commit=False)
    has_data = any([entry.rating, entry.favorite, entry.date_started, entry.date_finished, entry.review_text])

    if not entry.status:
        if not has_data:
            if entry.pk:
                entry.delete()
            return ""
        if entry.rating or entry.review_text or entry.date_finished:
            entry.status = UserBook.Status.READ
        elif entry.date_started:
            entry.status = UserBook.Status.READING
        else:
            entry.status = UserBook.Status.TO_READ

    entry.save()
    return entry.status


SERIES_NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")
SERIES_LEADING = re.compile(r"^\s*(\d+(?:\.\d+)?)")


def _series_order(book):
    """Single numbered books first (#1, #2, #2.5 ...), then box sets and
    part-volumes ("1-5", "5, Part 1"), then anything without a number."""
    pos = book.series_position or ""
    single = SERIES_NUMBER.match(pos)
    if single:
        return (0, float(single.group(1)), book.title)
    leading = SERIES_LEADING.match(pos)
    if leading:
        return (1, float(leading.group(1)), book.title)
    return (2, 0.0, book.title)


def book(request, book_id):
    book = get_object_or_404(Book, pk=book_id)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"

    entry = None
    if request.user.is_authenticated:
        entry = UserBook.objects.filter(user=request.user, book=book).first()

    if request.method == "POST":
        if not request.user.is_authenticated:
            if is_ajax:
                return JsonResponse({"ok": False, "errors": ["Log in to save this book."]}, status=403)
            return redirect_to_login(request.get_full_path())

        # Card controls save in the background (ShelfForm, review text untouched);
        # the "Save review" button posts everything (ReviewForm).
        form_class = ShelfForm if is_ajax else ReviewForm
        form = form_class(request.POST, instance=entry or UserBook(user=request.user, book=book))

        if form.is_valid():
            status = _save_entry(form)
            if is_ajax:
                return JsonResponse({"ok": True, "status": status})
            messages.success(request, "Review saved.")
            return redirect("book", book_id=book.pk)

        errors = [e for field_errors in form.errors.values() for e in field_errors]
        if is_ajax:
            return JsonResponse({"ok": False, "errors": errors}, status=400)
        for e in errors:
            messages.error(request, e)

    # Which part of the dates field to show (see script.js)
    if entry and entry.date_finished:
        dates_step = "done"
    elif entry and entry.date_started:
        dates_step = "finish"
    else:
        dates_step = "start"

    reviews = (
        book.user_books.exclude(review_text__isnull=True)
        .exclude(review_text="")
        .select_related("user")
        .order_by("-updated_at")
    )
    if request.user.is_authenticated:
        reviews = reviews.exclude(user=request.user)  # your own review is in the form

    series_books = []
    if book.series_id:
        series_books = sorted(book.series.books.exclude(pk=book.pk), key=_series_order)

    return render(request, "books/book/index.html", {
        "book": book,
        "series_books": series_books,
        "genres": book.genres.order_by("-bookgenre__tag_count")[:3],
        "entry": entry,
        "dates_step": dates_step,
        "reviews": reviews,
        "status_choices": UserBook.Status.choices,
    })


# ---------- Calendar ----------

CAL_VIEWS = [("month", "Month"), ("week", "Week"), ("day", "Day")]
CAL_COLOURS = ["blue", "green", "purple", "cyan"]  # one per book (by id); gold = reading


def _cal_range(view, anchor):
    """First and last day shown, the dates the arrows jump to, and the title."""
    if view == "month":
        first = anchor.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        start = first - timedelta(days=first.weekday())          # back to Monday
        end = last + timedelta(days=6 - last.weekday())           # on to Sunday
        prev, nxt = (first - timedelta(days=1)).replace(day=1), last + timedelta(days=1)
        title = format_date(first, "F Y")
    elif view == "week":
        start = anchor - timedelta(days=anchor.weekday())
        end = start + timedelta(days=6)
        prev, nxt = start - timedelta(days=7), start + timedelta(days=7)
        if start.month == end.month:
            title = f"{start.day} – {format_date(end, 'j F Y')}"
        else:
            title = f"{format_date(start, 'j M')} – {format_date(end, 'j M Y')}"
    else:
        start = end = anchor
        prev, nxt = anchor - timedelta(days=1), anchor + timedelta(days=1)
        title = format_date(anchor, "l j F Y")
    return start, end, prev, nxt, title


def _reading_spans(user, start, end, today):
    """Each dated shelf entry as a (first day, last day) span that touches the range.
    A book you're still reading runs up to today."""
    spans = []
    entries = (
        UserBook.objects.filter(user=user)
        .filter(Q(date_started__isnull=False) | Q(date_finished__isnull=False))
        .select_related("book")
    )
    for entry in entries:
        reading = entry.status == UserBook.Status.READING
        first = entry.date_started or entry.date_finished
        if entry.date_finished:
            last = entry.date_finished
        elif reading:
            last = max(today, first)
        else:
            last = first
        first, last = min(first, last), max(first, last)
        if last < start or first > end:
            continue
        spans.append({
            "entry": entry,
            "first": first,
            "last": last,
            "reading": reading,
            "colour": "reading" if reading else CAL_COLOURS[entry.book_id % len(CAL_COLOURS)],
        })
    # earlier first, then longer first, so long bars claim the top rows
    spans.sort(key=lambda sp: (sp["first"], -(sp["last"] - sp["first"]).days, sp["entry"].pk))
    return spans


def _lay_out_row(days, spans):
    """Place the bars for one row of days (a week, or a single day).
    Each bar gets a grid column, span and row; overlapping bars stack."""
    row_first, row_last = days[0]["date"], days[-1]["date"]
    lane_ends = []   # last column taken in each stacked row
    bars = []
    for sp in spans:
        if sp["last"] < row_first or sp["first"] > row_last:
            continue
        a, b = max(sp["first"], row_first), min(sp["last"], row_last)
        col = (a - row_first).days + 1
        span = (b - a).days + 1
        lane = next((i for i, taken in enumerate(lane_ends) if taken < col), None)
        if lane is None:
            lane = len(lane_ends)
            lane_ends.append(0)
        lane_ends[lane] = col + span - 1
        bars.append({**sp, "col": col, "span": span, "row": lane + 2,
                     "open_start": sp["first"] < row_first, "open_end": sp["last"] > row_last})
    return bars


def _span_text(first, last):
    """'4 – 19 Nov', '28 Oct – 6 Nov', '28 Dec 2025 – 3 Jan 2026'."""
    if first.year != last.year:
        return f"{format_date(first, 'j M Y')} – {format_date(last, 'j M Y')}"
    if first.month != last.month:
        return f"{format_date(first, 'j M')} – {format_date(last, 'j M')}"
    return f"{first.day} – {format_date(last, 'j M')}"


def _calendar_list(request):
    """The list view of the Calendar page (the "Diary" design): what you're
    reading now, then finished books grouped by the month you finished them."""
    today = timezone.localdate()
    mine = UserBook.objects.filter(user=request.user).select_related("book")

    reading = []
    for e in mine.filter(status=UserBook.Status.READING).order_by(F("date_started").desc(nulls_last=True)):
        if e.date_started:
            days = (today - e.date_started).days + 1
            text = f"Started {format_date(e.date_started, 'j M')} · day {days}"
        else:
            text = "No start date"
        reading.append({"entry": e, "day": e.date_started, "dates": text})

    groups = []
    finished = mine.filter(status=UserBook.Status.READ).order_by(F("date_finished").desc(nulls_last=True), "-updated_at")
    for e in finished:
        if e.date_finished and e.date_started and e.date_started <= e.date_finished:
            days = (e.date_finished - e.date_started).days + 1
            text = f"{_span_text(e.date_started, e.date_finished)} · {days} day{'s' if days != 1 else ''}"
        elif e.date_finished:
            text = "No start date"
        else:
            text = "No dates"
        label = format_date(e.date_finished, "F Y") if e.date_finished else "No finish date"
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "rows": []})
        groups[-1]["rows"].append({"entry": e, "day": e.date_finished, "dates": text})

    return render(request, "books/calendar/index.html", {
        "mode": "list",
        "reading": reading,
        "groups": groups,
        "title": "Your reading",
    })


@login_required
def calendar(request):
    if request.GET.get("view") == "list":
        return _calendar_list(request)
    today = timezone.localdate()
    view = request.GET.get("view", "")
    if view not in dict(CAL_VIEWS):
        view = "month"
    try:
        anchor = date.fromisoformat(request.GET.get("date", ""))
        if not 1900 <= anchor.year <= 2200:
            raise ValueError
    except ValueError:
        anchor = today

    start, end, prev, nxt, title = _cal_range(view, anchor)
    spans = _reading_spans(request.user, start, end, today)

    days = []
    d = start
    while d <= end:
        days.append({
            "date": d,
            "label": format_date(d, "j M") if d.day == 1 else d.day,
            "out": view == "month" and d.month != anchor.month,
            "today": d == today,
        })
        d += timedelta(days=1)

    per_row = 1 if view == "day" else 7
    rows = []
    for i in range(0, len(days), per_row):
        row_days = days[i:i + per_row]
        rows.append({"days": row_days, "bars": _lay_out_row(row_days, spans)})

    if view == "day":
        weekdays = [format_date(start, "D")]
    else:
        weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    return render(request, "books/calendar/index.html", {
        "mode": "grid",
        "view": view,
        "views": CAL_VIEWS,
        "title": title,
        "anchor": anchor,
        "prev": prev,
        "next": nxt,
        "today": today,
        "weekdays": weekdays,
        "rows": rows,
        "has_books": bool(spans),
    })


# ---------- Create account ----------

def register(request):
    """Sign-up page: creates the account, logs it in and goes back to where the
    visitor came from (?next=...) or the homepage."""
    if request.user.is_authenticated:
        return redirect("home")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        next_url = ""

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome to BookLog, {user.username}!")
            return redirect(next_url or "home")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form, "next": next_url})


# ---------- Profile ----------

@login_required
def profile(request):
    """Your profile: name, a couple of numbers and the last six books you finished."""
    finished = UserBook.objects.filter(user=request.user, status=UserBook.Status.READ)
    return render(request, "books/profile/index.html", {
        "finished_count": finished.count(),
        "this_year_count": finished.filter(date_finished__year=timezone.localdate().year).count(),
        "recent": finished.select_related("book")
                          .order_by(F("date_finished").desc(nulls_last=True), "-updated_at")[:6],
    })


# Colours for the little preview on each theme card (nav, page, panel, cards, accent).
THEME_PREVIEWS = {
    "default":  {"nav": "#171717", "hero": "#202628", "panel": "#171717", "card": "#202628", "accent": "#b78600"},
    "lavender": {"nav": "#7b7cff", "hero": "#72c4c4", "panel": "#7b7cff", "card": "#a9e0fb", "accent": "#4b4f6e"},
    "steel":    {"nav": "#8ea1ae", "hero": "#c9cdd1", "panel": "#8ea1ae", "card": "#808d95", "accent": "#f5e53f"},
    "graphite": {"nav": "#727272", "hero": "#bfbfba", "panel": "#727272", "card": "#e6e5e3", "accent": "#3fbfc4"},
}


@login_required
def edit_profile(request):
    """Edit profile. Each block on the page is its own form; the hidden "form"
    field says which one was sent. The profile picture isn't built yet."""
    user = request.user
    account_form = AccountForm(instance=user)
    password_form = PasswordChangeForm(user)
    delete_form = DeleteAccountForm(user)

    if request.method == "POST":
        which = request.POST.get("form")
        if which == "account":
            account_form = AccountForm(request.POST, instance=user)
            if account_form.is_valid():
                account_form.save()
                messages.success(request, "Profile saved.")
                return redirect("edit_profile")
        elif which == "password":
            password_form = PasswordChangeForm(user, request.POST)
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, password_form.user)  # stay logged in
                messages.success(request, "Password updated.")
                return redirect("edit_profile")
        elif which == "theme":
            theme = request.POST.get("theme", "")
            if theme in Profile.Theme.values:
                Profile.objects.update_or_create(user=user, defaults={"theme": theme})
                messages.success(request, "Colours saved.")
            return redirect("edit_profile")
        elif which == "delete":
            delete_form = DeleteAccountForm(user, request.POST)
            if delete_form.is_valid():
                logout(request)
                user.delete()   # UserBook rows go with it (on_delete=CASCADE)
                messages.success(request, "Your account has been deleted.")
                return redirect("home")

        if which == "account":
            # a failed save must not leave the new username in the nav and heading
            user.refresh_from_db()

    current_theme = Profile.objects.filter(user=user).values_list("theme", flat=True).first() or Profile.Theme.DEFAULT
    return render(request, "books/profile/edit.html", {
        "themes": [dict(THEME_PREVIEWS[value], value=value, label=label) for value, label in Profile.Theme.choices],
        "current_theme": current_theme,
        "account_form": account_form,
        "password_form": password_form,
        "delete_form": delete_form,
    })
