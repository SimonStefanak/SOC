import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Window
from django.db.models.functions import RowNumber
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.text import Truncator
from django.utils.dateformat import format as format_date
from django.views.decorators.http import require_POST

from .forms import (
    AccountForm, AvatarForm, CheckedPasswordChangeForm, CustomListForm, DeleteAccountForm, MissingBookForm, RegisterForm, ReportForm,
    ReviewForm, ShelfForm,
    clean_review,
)
from .models import Book, BookGenre, BookList, BookRequest, CustomList, CustomListItem, Genre, PastReview, Profile, Report, ReviewLike, Series, UserBook
from .stats import reading_stats
from .recommend import MIN_TASTE_BOOKS, cached_recommendations
from .search import find_authors, find_books, find_series, load_books, normalize
from .review_rank import by_relevance
from .rankings import best_in_genre, genre_covers, rank_scores, top_100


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
        # books matching the genres and decades of what you liked (recommend.py)
        context["recommended"] = cached_recommendations(request.user)[:12]
        context["min_taste_books"] = MIN_TASTE_BOOKS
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
    """Search all books by title, author, series or ISBN (search.py): accents don't matter,
    every word must start a word of the book, most-read books first. Typos are fixed
    when nothing matches; ?exact=1 turns that off ("Search instead for ...")."""
    query = request.GET.get("q", "").strip()[:200]
    exact = request.GET.get("exact") == "1"
    page = corrected = None
    matches = []        # authors and series whose name matches: cards that open their page
    if query:
        digits = query.replace("-", "").replace(" ", "")
        if re.fullmatch(r"\d{9}[\dXx]|\d{13}", digits):  # looks like an ISBN-10 or ISBN-13
            books = (Book.objects.filter(Q(isbn__iexact=digits) | Q(isbn13=digits))
                     .order_by("-goodreads_ratings_count", "title"))
            page = Paginator(books, 24).get_page(request.GET.get("page"))
        else:
            ids, corrected = find_books(query, fix_typos=not exact)
            page = Paginator(ids, 24).get_page(request.GET.get("page"))
            page.object_list = load_books(list(page.object_list))   # only this page's books
            if page.number == 1:
                matches = _author_and_series_links(corrected or query, SEARCH_LINKS)
    # with nothing searched yet, the page shows the lists as cover stacks: the Top 100 first,
    # then the published lists. Each stack is the list's first three books that have a cover.
    lists = None
    if not query:
        lists = []
        # your recommendations first (only once we know your taste), then the Top 100
        recommended = cached_recommendations(request.user) if request.user.is_authenticated else []
        if recommended:
            lists.append({"url": reverse("recommended"), "title": "Recommended for you",
                          "subtitle": "Picked from what you liked",
                          "covers": [book for book in recommended if book.image_url][:3]})
        lists.append({"url": reverse("top_100"), "title": "Top 100 books",
                  "subtitle": "The best rated books, one per series", "covers": top_100()[:3]})
        for book_list in BookList.objects.all():
            covers = [entry["book"] for entry in _ranked_entries(book_list)
                      if entry["book"] and entry["book"].image_url][:3]
            lists.append({"url": reverse("book_list", args=[book_list.slug]),
                          "title": book_list.card_title or book_list.title,
                          "subtitle": book_list.subtitle, "covers": covers})
    genre_cards = None
    if not query:
        used = {book.pk for card in lists for book in card["covers"]}   # don't repeat row 1's covers
        genre_cards = _genre_cards(_relevant_genres(request.user, GENRE_CARDS), used)
    return render(request, "books/search/index.html", {
        "query": query, "page": page, "corrected": corrected, "exact": exact, "matches": matches,
        "lists": lists, "genre_cards": genre_cards})


SUGGESTIONS = 6     # books in the dropdown under the search box


def search_suggest(request):
    """The dropdown under the search box (search.js): up to two series and six books,
    with the same accent and typo tolerance as the search page."""
    query = request.GET.get("q", "").strip()[:100]
    if len(normalize(query)) < 2:
        return JsonResponse({"corrected": None, "series": [], "books": []})
    ids, corrected = find_books(query)
    links = _author_and_series_links(corrected or query, 2)
    authors = [m for m in links if m["kind"] == "author"]
    series = [m for m in links if m["kind"] == "series"]
    books = [{
        "id": book.pk,            # the list builder needs it (lists.js)
        "title": book.title,
        "author": book.author,
        "year": book.original_publication_year,
        "series": (f"{book.series.name} #{book.series_position}" if book.series_position else book.series.name)
                  if book.series_id else "",
        "cover": book.small_image_url or book.image_url,
        "url": reverse("book", args=[book.pk]),
    } for book in load_books(ids[:SUGGESTIONS])]
    return JsonResponse({"corrected": corrected, "authors": authors, "series": series, "books": books,
                         "total": len(ids)})


SEARCH_LINKS = 3     # author cards and series cards above the search results (up to 3 of each)
AUTHOR_PAGE = 40     # books per page on an author's page


def _author_and_series_links(query, limit):
    """Authors and series whose name matches the query, each with the address of its page.
    Used by the suggestions dropdown and by the cards above the search results."""
    authors = [{"kind": "author", "name": a["name"], "books": a["books"], "url": reverse("author", args=[a["name"]])}
               for a in find_authors(query, limit)]
    series = [{"kind": "series", "name": s["name"], "books": s["books"], "url": reverse("series", args=[s["id"]])}
              for s in find_series(query, limit)]
    return authors + series


def author(request, name):
    """Every book by one author (the exact name as the catalogue writes it), most-read first."""
    books = Book.objects.filter(author=name).select_related("series").order_by("-goodreads_ratings_count", "title")
    page = Paginator(books, AUTHOR_PAGE).get_page(request.GET.get("page"))
    if not page.paginator.count:
        raise Http404("No books by that author")
    return render(request, "books/catalog/author.html", {"name": name, "page": page})


def series(request, series_id):
    """Every book of one series, in reading order (#1, #2, ... then box sets, then the rest)."""
    one_series = get_object_or_404(Series, pk=series_id)
    books = sorted(one_series.books.all(), key=_series_order)
    if not books:
        raise Http404("This series has no books")
    authors = list(dict.fromkeys(book.author for book in books))     # in order, no repeats
    return render(request, "books/catalog/series.html", {"series": one_series, "books": books, "authors": authors})


GENRE_CARDS = 5     # genre lists shown on the search page; the rest are behind "See all"


def _relevant_genres(user, count):
    """The genres most relevant to this reader: the ones their own shelved books belong to most,
    topped up with the biggest genres (for visitors, and readers with only a few books)."""
    picked = []
    if user.is_authenticated:
        picked = list(Genre.objects.filter(bookgenre__book__user_books__user=user)
                      .annotate(n=Count("bookgenre")).order_by("-n", "name")[:count])
    if len(picked) < count:
        biggest = (Genre.objects.exclude(pk__in=[g.pk for g in picked])
                   .annotate(n=Count("bookgenre")).order_by("-n", "name"))
        picked += list(biggest[:count - len(picked)])
    return picked


def _genre_cards(genres, used=None):
    """A cover-stack card for each genre's Top 100 (covers not repeated across the page)."""
    covers = genre_covers([genre.pk for genre in genres], used=used)
    return [{"url": reverse("genre_list", args=[genre.slug]), "title": genre.name,
             "subtitle": "Top 100", "covers": covers.get(genre.pk, [])} for genre in genres]


def genre_lists_page(request):
    """Every genre's Top 100 as cover stacks (the "See all" behind the search page's genre row)."""
    genres = list(Genre.objects.order_by("name"))
    return render(request, "books/lists/index.html", {"cards": _genre_cards(genres)})


def genre_list(request, slug):
    """One genre's Top 100 (rankings.best_in_genre), laid out like the other lists."""
    genre = get_object_or_404(Genre, slug=slug)
    entries = [{"position": i, "book": book, "title": book.title, "author": book.author}
               for i, book in enumerate(best_in_genre(genre), start=1)]
    return _list_page(request, {
        "title": f"Top 100: {genre.name}",
        "intro": f"The best rated books shelved as {genre.name}: books with many ratings count for more, "
                 "first books of a series only, at most two per author.",
        "source_label": "All genres",
        "source_url": reverse("genre_lists"),
        "source_internal": True,
        "ranked": True,
        "entries": entries,
    })


@login_required
def recommended(request):
    """Recommended for you (recommend.py) as a list page, like the Top 100."""
    books = cached_recommendations(request.user)
    return _list_page(request, {
        "title": "Recommended for you",
        "intro": "Books from the genres and decades of the books you liked or rated 4 stars or higher, "
                 "well-known books only, at most two per author and one per series. "
                 "The list changes as you like, rate and shelve books."
                 if books else
                 f"Like or rate at least {MIN_TASTE_BOOKS} books 4 stars or higher and "
                 "we'll suggest books that match your taste.",
        "ranked": False,
        "entries": [{"position": None, "book": b, "title": b.title, "author": b.author} for b in books],
    })


def top_list(request):
    """The Top 100 as a list page, like Want and Finished (see rankings.py; cached there for a day)."""
    entries = [{"position": i, "book": book, "title": book.title, "author": book.author}
               for i, book in enumerate(top_100(), start=1)]
    return _list_page(request, {
        "title": "Top 100 books",
        "intro": "The best rated books on BookLog: each book compared with others of its genre, "
                 "first books of a series only, at most two per author.",
        "ranked": True,
        "entries": entries,
    })


def _ranked_entries(book_list):
    """A published list's entries ordered by BookLog's rating (the Top 100 logic, see
    rankings.rank_scores), each with its new place. Books not in the catalogue, or without
    ratings, follow at the end in the list's own order, without a place."""
    entries = list(book_list.entries.select_related("book"))
    scores = rank_scores([entry.book for entry in entries if entry.book])
    scored = sorted((e for e in entries if e.book_id in scores),
                    key=lambda e: (-scores[e.book_id], e.position))
    rest = [e for e in entries if e.book_id not in scores]
    ranked = [{"position": place, "book": e.book, "title": e.title, "author": e.author}
              for place, e in enumerate(scored, start=1)]
    return ranked + [{"position": None, "book": e.book, "title": e.title, "author": e.author} for e in rest]


def book_list(request, slug):
    """A published list (BookList): every book is shown, also those not in the catalogue."""
    book_list = get_object_or_404(BookList, slug=slug)
    return _list_page(request, {
        "title": book_list.title,
        "intro": book_list.intro,
        "source_label": book_list.source_label,
        "source_url": book_list.source_url,
        "footnote": book_list.footnote,
        "ranked": book_list.ranked,
        "entries": _ranked_entries(book_list),
    })


# Filters on the list pages (Top 100, genre lists, published lists, Recommended).
# The lists are built in Python, so they are filtered here rather than in the database.
# Each book keeps its place in the full list, so a filtered Top 100 still shows "#37".
LIST_ERAS = [
    ("2010", "2010 and later", 2010, None),
    ("2000", "2000–2009", 2000, 2010),
    ("1950", "1950–1999", 1950, 2000),
    ("1900", "1900–1949", 1900, 1950),
    ("1800", "1800–1899", 1800, 1900),
    ("old", "Before 1800", None, 1800),
]
LIST_SORTS = [
    ("", "List order"),
    ("-rating", "Rating, highest"),
    ("-year", "Newest first"),
    ("year", "Oldest first"),
    ("title", "Title, A–Z"),
    ("author", "Author, A–Z"),
]
LIST_SHELVES = [("none", "Not on your shelves")] + [(value, label) for value, label in UserBook.Status.choices]


def _era(year):
    for value, _, start, end in LIST_ERAS:
        if year is not None and (start is None or year >= start) and (end is None or year < end):
            return value
    return None


def _list_page(request, context):
    """Render a list page with its filters: genre, publication era, your shelves and sort.
    Only options that some book in this list has are offered."""
    entries = context["entries"]
    books = [e["book"] for e in entries if e["book"]]
    ids = [b.pk for b in books]

    genres_of = {}
    for book_id, genre_id in BookGenre.objects.filter(book_id__in=ids).values_list("book_id", "genre_id"):
        genres_of.setdefault(book_id, set()).add(genre_id)
    genres = list(Genre.objects.filter(pk__in={g for gs in genres_of.values() for g in gs}).order_by("name"))
    eras_here = {_era(b.original_publication_year) for b in books}
    eras = [(value, label) for value, label, *_ in LIST_ERAS if value in eras_here]
    shelf_of = {}
    if request.user.is_authenticated:
        shelf_of = dict(UserBook.objects.filter(user=request.user, book_id__in=ids).values_list("book_id", "status"))

    # read the choices; anything not offered is ignored
    genre = request.GET.get("genre", "")
    genre_obj = next((g for g in genres if g.slug == genre), None)
    genre = genre if genre_obj else ""
    era = request.GET.get("era", "")
    era = era if era in dict(eras) else ""
    shelf = request.GET.get("shelf", "") if request.user.is_authenticated else ""
    shelf = shelf if shelf in dict(LIST_SHELVES) else ""
    sort = request.GET.get("sort", "")
    sort = sort if sort in dict(LIST_SORTS) else ""

    shown = entries
    if genre_obj:
        shown = [e for e in shown if e["book"] and genre_obj.pk in genres_of.get(e["book"].pk, ())]
    if era:
        shown = [e for e in shown if e["book"] and _era(e["book"].original_publication_year) == era]
    if shelf == "none":
        shown = [e for e in shown if not (e["book"] and e["book"].pk in shelf_of)]
    elif shelf:
        shown = [e for e in shown if e["book"] and shelf_of.get(e["book"].pk) == shelf]

    # sorting: books missing from the catalogue (or without the value) go last
    def value(e, attr):
        return getattr(e["book"], attr, None) if e["book"] else None
    if sort == "-rating":
        shown = sorted(shown, key=lambda e: (value(e, "goodreads_avg_rating") is None, -(value(e, "goodreads_avg_rating") or 0)))
    elif sort in ("year", "-year"):
        sign = -1 if sort == "-year" else 1
        shown = sorted(shown, key=lambda e: (value(e, "original_publication_year") is None,
                                             sign * (value(e, "original_publication_year") or 0)))
    elif sort == "title":
        shown = sorted(shown, key=lambda e: e["title"].lower())
    elif sort == "author":
        shown = sorted(shown, key=lambda e: (e["author"].lower(), e["title"].lower()))

    filtered = bool(genre or era or shelf)
    return render(request, "books/lists/list.html", {
        **context,
        "entries": shown,
        "total": len(entries),
        "filtered": filtered,
        "customised": filtered or bool(sort),
        "genres": genres,
        "eras": eras,
        "shelves": LIST_SHELVES if request.user.is_authenticated else None,
        "sorts": LIST_SORTS,
        "selected": {"genre": genre, "era": era, "shelf": shelf, "sort": sort},
    })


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
        "rated": True,                   # offers the rating filter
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
        "rated": True,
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
RATING_FILTERS = [("5", "★★★★★ 5"), ("4", "★★★★ 4–4.5"), ("3", "★★★ 3–3.5"),
                  ("2", "★★ 2–2.5"), ("1", "★ 0.5–1.5")]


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

    # Rating filter (Finished and Liked): a whole star and the half star above it,
    # like the Ratings bars on the profile (4 = 4 and 4.5; 1 also takes 0.5)
    rating = request.GET.get("rating", "") if shelf.get("rated") else ""
    if rating in dict(RATING_FILTERS):
        stars = int(rating)
        entries = entries.filter(rating__gte=Decimal(stars if stars > 1 else 0), rating__lte=Decimal(stars) + Decimal("0.5"))
    else:
        rating = ""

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
        "filtered": bool(days or genre or rating),
        # anything to reset? (a filter, or a sort other than the default)
        "customised": bool(days or genre or rating or sort != shelf["sorts"][0][0]),
        "date_ranges": DATE_RANGES,
        "genres": genres,
        "rating_filters": RATING_FILTERS if shelf.get("rated") else [],
        "selected": {"added": days, "genre": genre, "rating": rating, "sort": sort},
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


# ---------- The reader's own lists (Lists -> Other) ----------

@login_required
def my_lists(request):
    """The "Other" page: a plus card, then every list the reader made, last changed first."""
    lists = list(request.user.custom_lists.annotate(n=Count("items")))
    # the first three covers of every list, in one query: number each list's books, keep 1-3
    covers = {}
    first_three = (CustomListItem.objects.filter(custom_list__user=request.user, book__image_url__gt="")
                   .annotate(row=Window(RowNumber(), partition_by=F("custom_list_id"), order_by="position"))
                   .filter(row__lte=3).select_related("book").order_by("position"))
    for item in first_three:
        covers.setdefault(item.custom_list_id, []).append(item.book)
    cards = [{"url": reverse("my_list", args=[one.pk]), "title": one.name,
              "subtitle": f"{one.n} book{'' if one.n == 1 else 's'}", "covers": covers.get(one.pk, [])}
             for one in lists]
    return render(request, "books/mylists/index.html", {"cards": cards, "shelf_key": "other"})


@login_required
def my_list(request, list_id):
    """One of the reader's own lists. Someone else's list is a 404, like one that doesn't exist."""
    custom_list = get_object_or_404(CustomList, pk=list_id, user=request.user)
    books = [item.book for item in custom_list.items.select_related("book__series")]
    return render(request, "books/mylists/list.html", {"list": custom_list, "books": books, "shelf_key": "other"})


# "From your lists" in the list builder: the shelves a reader can add books from
LIST_SOURCES = [
    ("to_read", "Want", {"status": UserBook.Status.TO_READ}, "-added_at"),
    ("reading", "Reading", {"status": UserBook.Status.READING}, "-added_at"),
    ("finished", "Finished", {"status": UserBook.Status.READ}, F("date_finished").desc(nulls_last=True)),
    ("liked", "Liked", {"favorite": True}, F("liked_at").desc(nulls_last=True)),
]


def _list_sources(user, editing=None):
    """The choices of that dropdown: shelves and own lists that have books, with how many.
    The list being edited isn't offered to itself."""
    shelves = [{"value": key, "label": label, "n": user.user_books.filter(**which).count()}
               for key, label, which, _ in LIST_SOURCES]
    own = [{"value": one.pk, "label": one.name, "n": one.n}
           for one in user.custom_lists.exclude(pk=editing).annotate(n=Count("items"))]
    return {"shelves": [s for s in shelves if s["n"]], "own": [o for o in own if o["n"]]}


@login_required
def list_source(request):
    """The books of one of the reader's shelves or own lists, for the list builder (lists.js).
    ?from= is a shelf's key or a list's id. Never more than fit on a list."""
    wanted = request.GET.get("from", "")
    shelf = next((s for s in LIST_SOURCES if s[0] == wanted), None)
    if shelf:
        rows = request.user.user_books.filter(**shelf[2]).select_related("book").order_by(shelf[3], "-pk")
    elif wanted.isascii() and wanted.isdigit() and len(wanted) < 12:
        rows = get_object_or_404(CustomList, pk=int(wanted), user=request.user).items.select_related("book")
    else:
        raise Http404("No such list")
    return JsonResponse({"books": [
        {"id": row.book.pk, "title": row.book.title, "author": row.book.author,
         "cover": row.book.small_image_url or row.book.image_url}
        for row in rows[:CustomList.MAX_BOOKS]]})


@login_required
def edit_my_list(request, list_id=None):
    """Make a new list, or change one: its name and its books, saved together."""
    if list_id is None:
        custom_list = CustomList(user=request.user)
    else:
        custom_list = get_object_or_404(CustomList, pk=list_id, user=request.user)
    old_name = custom_list.name
    form = CustomListForm(request.POST or None, instance=custom_list)
    if request.method == "POST":
        if form.is_valid():
            saved = form.save()
            messages.success(request, "List saved.")
            return redirect("my_list", list_id=saved.pk)
        # show the picked books again next to the error
        books = load_books(form.cleaned_data.get("books", []))
    else:
        books = [item.book for item in custom_list.items.select_related("book")] if custom_list.pk else []
    return render(request, "books/mylists/edit.html", {
        "form": form, "list": custom_list, "old_name": old_name, "books": books, "max_books": CustomList.MAX_BOOKS,
        "sources": _list_sources(request.user, editing=custom_list.pk)})


@login_required
@require_POST
def delete_my_list(request, list_id):
    custom_list = get_object_or_404(CustomList, pk=list_id, user=request.user)
    custom_list.delete()
    messages.success(request, "List deleted.")
    return redirect("my_lists")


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


REVIEWS_SHOWN = 3         # review bubbles on a book page
REVIEWS_PER_PAGE = 20     # on the page with all of them
EXCERPT_LENGTH = 240      # longer reviews are shortened on the book page


def _reviews_of(book, user):
    """Every written review of a book, most relevant first (review_rank.py), with its likes and whether `user` liked it."""
    reviews = (
        book.user_books.exclude(review_text__isnull=True)
        .exclude(review_text="")
        .select_related("user", "user__profile")   # profile: the reviewer's picture
        .prefetch_related("past_reviews")          # opens under the bubble
        .annotate(likes=Count("review_likes"))
    )
    if user.is_authenticated:
        reviews = reviews.annotate(liked=Exists(ReviewLike.objects.filter(review=OuterRef("pk"), user=user)))
        return by_relevance(reviews, reader=user)
    return by_relevance(reviews)


def _excerpt(text):
    """The start of a review that is too long (or has too many lines) for a small bubble;
    "" when it fits as it is."""
    if len(text) <= EXCERPT_LENGTH and text.count("\n") <= 4:
        return ""
    return Truncator(" ".join(text.split())).chars(EXCERPT_LENGTH)


def _shown_reviews(book, user):
    """What a book page lists: the first three reviews (your own is on top), plus one that
    fades out over "Show more" (book_reviews has them all)."""
    reviews = list(_reviews_of(book, user)[:REVIEWS_SHOWN + 1])
    for review in reviews:
        review.excerpt = _excerpt(review.review_text)
    peek = reviews.pop() if len(reviews) > REVIEWS_SHOWN else None
    return {"reviews": reviews, "peek": peek}


def _save_review(form, old_text, editing):
    """Save the book form with its review. A new text replaces the shown review, and the old one
    is kept as a PastReview; with `editing` the shown review itself is changed. An empty box
    leaves the review as it is (delete_review removes it)."""
    entry = form.instance
    with transaction.atomic():
        if not entry.review_text:
            entry.review_text = old_text
        elif old_text and not editing and entry.review_text != old_text:
            PastReview.objects.create(entry=entry, text=old_text, likes=entry.review_likes.count(),
                                      written_at=entry.reviewed_at or entry.updated_at)
            entry.review_likes.all().delete()     # likes and the pin were for the old text
            entry.review_featured = False
        return _save_entry(form)


@login_required
@require_POST
def delete_review(request, review_id):
    """"Delete" on your own review. With `past` it removes that earlier review; otherwise the
    shown one, and the newest earlier review takes its place."""
    entry = get_object_or_404(UserBook, pk=review_id, user=request.user)
    if "past" in request.POST:
        past = request.POST["past"]
        get_object_or_404(entry.past_reviews, pk=past if past.isdecimal() else 0).delete()
    else:
        with transaction.atomic():
            previous = entry.past_reviews.first()
            entry.review_likes.all().delete()
            # update() and not save(): the older text keeps the date it was written
            UserBook.objects.filter(pk=entry.pk).update(
                review_text=previous.text if previous else None,
                reviewed_at=previous.written_at if previous else None,
                review_featured=False,
            )
            if previous:
                previous.delete()
    messages.success(request, "Review deleted.")
    return _back(request, reverse("book", args=[entry.book_id]) + "#reviews")


def book_reviews(request, book_id):
    """"Show more" on a book page: all its reviews in full, your own included."""
    book = get_object_or_404(Book, pk=book_id)
    page = Paginator(_reviews_of(book, request.user), REVIEWS_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "books/book/reviews.html", {"book": book, "page": page})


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
        with_review = not is_ajax or "review_text" in request.POST
        form_class = ReviewForm if with_review else ShelfForm
        old_text = entry.review_text if entry else None
        form = form_class(request.POST, instance=entry or UserBook(user=request.user, book=book))

        if form.is_valid():
            if with_review:
                status = _save_review(form, old_text, editing=request.POST.get("edit") == "1")
            else:
                status = _save_entry(form)
            if is_ajax:
                answer = {"ok": True, "status": status}
                if with_review:      # script.js puts the new list in and slides your review over
                    answer["html"] = render_to_string(
                        "books/book/_review_list.html", {"book": book, **_shown_reviews(book, request.user)}, request)
                return JsonResponse(answer)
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

    series_books = []
    if book.series_id:
        series_books = sorted(book.series.books.exclude(pk=book.pk), key=_series_order)

    return render(request, "books/book/index.html", {
        "book": book,
        "series_books": series_books,
        "genres": book.genres.order_by("-bookgenre__tag_count")[:3],
        "entry": entry,
        "dates_step": dates_step,
        # "Edit" on your own review (without JavaScript, or from the page with all reviews)
        "editing": bool(request.GET.get("edit") and entry and entry.review_text),
        **_shown_reviews(book, request.user),
    })


@login_required
@require_POST
def like_review(request, review_id):
    """The heart under a review. The page says which way (on=true or false), so a double
    click or a second tab can't flip it back. Your own review can't be liked."""
    review = get_object_or_404(UserBook.objects.exclude(review_text=None).exclude(review_text=""), pk=review_id)
    if review.user_id == request.user.pk:
        return JsonResponse({"ok": False, "errors": ["You can't like your own review."]}, status=400)
    liked = request.POST.get("on") == "true"
    if liked:
        ReviewLike.objects.get_or_create(user=request.user, review=review)
    else:
        ReviewLike.objects.filter(user=request.user, review=review).delete()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "liked": liked, "likes": review.review_likes.count()})
    # without JavaScript: back to the review on the page the heart was clicked on
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = reverse("book_reviews", args=[review.book_id]) + f"#review-{review.pk}"
    return redirect(next_url)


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
            # the anchor lets the profile's chart link straight to a month (#m-2026-11)
            anchor = f"m-{e.date_finished:%Y-%m}" if e.date_finished else ""
            groups.append({"label": label, "anchor": anchor, "rows": []})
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
def add_book(request):
    """Add a missing book. A valid request is saved as a BookRequest, which admins see on
    the admin Feedback page under "Missing books" (views.staff_feedback)."""
    if request.method == "POST":
        form = MissingBookForm(request.POST, request.FILES)
        recent = BookRequest.objects.filter(user=request.user, created__gte=timezone.now() - timedelta(days=1))
        if recent.count() >= REPORTS_PER_DAY:
            form.add_error(None, "You've sent a lot of books today. Please try again tomorrow.")
        if form.is_valid():
            data = form.cleaned_data
            book_request = BookRequest(
                user=request.user, title=data["title"], author=data["author"], series=data["series"],
                series_number=data["series_number"], isbn=data["isbn"],
            )
            if data["cover"]:
                # the clean WebP from make_cover(); the name is replaced by a random one
                book_request.cover.save("cover.webp", data["cover"], save=False)
            book_request.save()
            return redirect(f"{request.path}?sent=1")      # POST/redirect/GET, like Feedback
    else:
        # "Add it" from an empty search passes what was searched as the title
        form = MissingBookForm(initial={"title": request.GET.get("title", "")[:500]})
    return render(request, "books/pages/add_book.html", {
        "form": form,
        "sent": request.method == "GET" and "sent" in request.GET,
    })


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



# ---------- Admin-only pages (Community, Feedback) ----------
# Only for admins: users with is_staff (the "Staff status" box in the Django admin; every
# superuser has it). Everyone else, logged in or not, gets a 404, as if the pages didn't exist,
# so nobody learns they are there. Their nav links are only rendered for admins (base.html).

def staff_only(view):
    """Like @login_required, but for admins, and a 404 instead of a login page for everyone else."""
    from functools import wraps

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_active and request.user.is_staff):
            raise Http404
        return view(request, *args, **kwargs)
    return wrapper


@staff_only
def staff_community(request):
    """Community stats (admins only): numbers about all readers together, worked out in
    books/community.py. ?range=month|year|all picks the range (All time by default)."""
    from .community import community_stats
    return render(request, "books/staff/community.html", {"stats": community_stats(request.GET.get("range", "all"))})


STAFF_FEEDBACK_LIMIT = 100    # newest items shown on a section's page; older ones are in the Django admin


def _feedback_sections():
    """The four sections of the admin Feedback pages, in tab order, each with all its items
    (newest first). Bugs, Ideas and Other are Reports from the public Feedback form
    (views.feedback); Missing books are BookRequests from "Add a missing book" (views.add_book)."""
    reports = Report.objects.select_related("user")
    return [
        {"key": "bugs", "title": "Bugs", "items": reports.filter(kind=Report.Kind.BUG)},
        {"key": "ideas", "title": "Ideas", "items": reports.filter(kind=Report.Kind.IDEA)},
        {"key": "missing-books", "title": "Missing books", "items": BookRequest.objects.select_related("user")},
        {"key": "other", "title": "Other", "items": reports.filter(kind=Report.Kind.OTHER)},
    ]


@staff_only
def staff_feedback(request, section="bugs"):
    """Feedback (admins only): one page per section (/staff/feedback/<section>/), with tabs
    to switch. The tabs show every section's count; only the open section's items are loaded."""
    sections = _feedback_sections()
    current = next((s for s in sections if s["key"] == section), None)
    if current is None:
        raise Http404
    for s in sections:
        s["count"] = s["items"].count()
    return render(request, "books/staff/feedback.html", {
        "sections": sections,
        "section": current,
        "items": current["items"][:STAFF_FEEDBACK_LIMIT],
        "limit": STAFF_FEEDBACK_LIMIT,
    })
