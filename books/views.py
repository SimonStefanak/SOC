import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.dateformat import format as format_date
from django.views.decorators.http import require_POST

from .forms import (
    AccountForm, AvatarForm, CheckedPasswordChangeForm, DeleteAccountForm, RegisterForm, ReportForm, ReviewForm, ShelfForm,
    clean_review,
)
from .models import Book, Genre, Profile, Report, UserBook
from .stats import reading_stats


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


def _back(request, default):
    """Where a card button sends you afterwards: the page it was pressed on
    (a "next" field, only if it's on this site), otherwise `default`."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(default)


@login_required
@require_POST
def finish_book(request, book_id):
    """'Mark as finished' (homepage card, Liked list): shelf -> Finished, finish date -> today."""
    entry = get_object_or_404(UserBook, user=request.user, book_id=book_id)
    entry.status = UserBook.Status.READ
    entry.date_finished = entry.date_finished or timezone.localdate()
    entry.save()
    messages.success(request, f"Finished “{entry.book.title}”. Nice one!")
    return _back(request, "home")


@login_required
@require_POST
def start_book(request, book_id):
    """'Start reading' on the Want and Liked lists: shelf -> Reading, start date -> today."""
    entry = get_object_or_404(UserBook, user=request.user, book_id=book_id)
    entry.status = UserBook.Status.READING
    entry.date_started = entry.date_started or timezone.localdate()
    entry.save()
    messages.success(request, f"Started “{entry.book.title}”. Enjoy!")
    return _back(request, "home")


@login_required
@require_POST
def quick_update(request, book_id):
    """Background save from the homepage card: changes only the fields that are
    sent (rating, favorite, review_text) and leaves shelf and dates alone."""
    entry = get_object_or_404(UserBook, user=request.user, book_id=book_id)
    fields = []

    if "rating" in request.POST:
        value = request.POST["rating"].strip()
        try:
            rating = Decimal(value) if value else None
        except InvalidOperation:
            rating = Decimal("-1")
        if rating is None:
            entry.rating = None
        elif Decimal("0.5") <= rating <= 5 and (rating * 2) % 1 == 0:
            entry.rating = rating
        else:
            return JsonResponse({"ok": False, "errors": ["The rating must be 0.5 to 5 stars, in half stars."]}, status=400)
        fields.append("rating")

    if "favorite" in request.POST:
        entry.favorite = request.POST["favorite"] == "true"
        fields += ["favorite", "liked_at"]   # UserBook.save() keeps liked_at in step

    if "review_text" in request.POST:
        try:
            entry.review_text = clean_review(request.POST["review_text"])   # same 3000-character limit
        except ValidationError as error:
            return JsonResponse({"ok": False, "errors": error.messages}, status=400)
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
        # anything to reset? (a filter, or a sort other than the default)
        "customised": bool(days or genre or sort != shelf["sorts"][0][0]),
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
    has_data = any([entry.rating, entry.favorite, entry.date_started, entry.date_finished, entry.review_text, entry.pages])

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
        .select_related("user", "user__profile")   # profile: the reviewer's picture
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
    })


# ---------- Calendar ----------

def _span_text(first, last):
    """'4 – 19 Nov', '28 Oct – 6 Nov', '28 Dec 2025 – 3 Jan 2026'."""
    if first.year != last.year:
        return f"{format_date(first, 'j M Y')} – {format_date(last, 'j M Y')}"
    if first.month != last.month:
        return f"{format_date(first, 'j M')} – {format_date(last, 'j M')}"
    return f"{first.day} – {format_date(last, 'j M')}"


@login_required
def calendar(request):
    """The Calendar page (the "Diary" design): what you're reading now, then
    finished books grouped by the month you finished them. Old links to the
    month/week/day grid (?view=..., ?date=...) simply land here too."""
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
        "reading": reading,
        "groups": groups,
        "title": "Your reading",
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
            # with two login backends (axes + Django's) login() must be told which one
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Welcome to BookLog, {user.username}!")
            return redirect(next_url or "home")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form, "next": next_url})


# ---------- Profile ----------

@login_required
def profile(request):
    """Your profile: name, a couple of numbers, the last six books you finished,
    and the reading stats for this year (?range=year, the default) or all time (?range=all)."""
    finished = UserBook.objects.filter(user=request.user, status=UserBook.Status.READ)
    scope = "all" if request.GET.get("range") == "all" else "year"
    return render(request, "books/profile/index.html", {
        "finished_count": finished.count(),
        "this_year_count": finished.filter(date_finished__year=timezone.localdate().year).count(),
        "recent": finished.select_related("book")
                          .order_by(F("date_finished").desc(nulls_last=True), "-updated_at")[:6],
        "stats": reading_stats(request.user, scope),
    })


# Colours for the little preview on each theme card (nav, page, panel, cards, accent).
THEME_PREVIEWS = {
    "default":  {"nav": "#171717", "hero": "#202628", "panel": "#171717", "card": "#202628", "accent": "#b78600"},
    "lavender": {"nav": "#5259FF", "hero": "#4AB5B5", "panel": "#5259FF", "card": "#8FD9FC", "accent": "#171947"},
    "steel":    {"nav": "#6C8495", "hero": "#B9BFC2", "panel": "#6C8495", "card": "#5A6C7A", "accent": "#F2E408"},
    "graphite": {"nav": "#464646", "hero": "#ADACA8", "panel": "#464646", "card": "#E0DEDC", "accent": "#00ADAE"},
}


@login_required
def edit_profile(request):
    """Edit profile. Each block on the page is its own form; the hidden "form"
    field says which one was sent."""
    user = request.user
    account_form = AccountForm(instance=user)
    password_form = CheckedPasswordChangeForm(user)
    delete_form = DeleteAccountForm(user)
    avatar_form = AvatarForm()

    if request.method == "POST":
        which = request.POST.get("form")
        if which == "avatar":
            # request.FILES holds uploaded files (the form must be multipart/form-data)
            avatar_form = AvatarForm(request.POST, request.FILES)
            if avatar_form.is_valid():
                profile, _ = Profile.objects.get_or_create(user=user)
                old = profile.avatar.name
                # save() writes the new file to disk under a fresh random name
                # (see avatar_path) and stores that path on the profile
                profile.avatar.save("avatar.webp", avatar_form.cleaned_data["avatar"], save=True)
                if old:
                    profile.avatar.storage.delete(old)   # the old picture is no longer used
                messages.success(request, "Profile picture saved.")
                return redirect("edit_profile")
        elif which == "avatar-remove":
            profile = Profile.objects.filter(user=user).first()
            if profile and profile.avatar:
                profile.avatar.delete(save=True)   # deletes the file and empties the field
                messages.success(request, "Profile picture removed.")
            return redirect("edit_profile")
        elif which == "account":
            account_form = AccountForm(request.POST, instance=user)
            if account_form.is_valid():
                account_form.save()
                messages.success(request, "Profile saved.")
                return redirect("edit_profile")
        elif which == "password":
            password_form = CheckedPasswordChangeForm(user, request.POST, request=request)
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
            delete_form = DeleteAccountForm(user, request.POST, request=request)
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
        "avatar_form": avatar_form,
    })


REPORTS_PER_DAY = 10   # enough for any honest reader; stops one account flooding the inbox


@login_required
def feedback(request):
    """Bug reports and ideas. Each one is a Report row, read in the admin."""
    if request.method == "POST":
        form = ReportForm(request.POST)
        recent = Report.objects.filter(user=request.user, created__gte=timezone.now() - timedelta(days=1))
        if recent.count() >= REPORTS_PER_DAY:
            form.add_error(None, "You've sent a lot of reports today. Please try again tomorrow.")
        if form.is_valid():
            report = form.save(commit=False)
            report.user = request.user
            report.user_agent = request.META.get("HTTP_USER_AGENT", "")[:300]
            report.save()
            # POST/redirect/GET: a reload can't send the same report twice
            return redirect(f"{request.path}?sent=1")
    else:
        # The footer link passes the page it was clicked on (?from=/book/12/),
        # so "Which page?" starts filled in. Only this site's own paths are used.
        came_from = request.GET.get("from", "")
        page = ""
        if came_from.startswith("/") and url_has_allowed_host_and_scheme(came_from, allowed_hosts={request.get_host()}):
            page = request.build_absolute_uri(came_from)
        form = ReportForm(initial={"page_url": page})
    return render(request, "books/pages/feedback.html", {
        "form": form,
        "sent": request.method == "GET" and "sent" in request.GET,
        "kind": form["kind"].value() or Report.Kind.BUG,
    })
