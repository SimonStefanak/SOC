import uuid
from decimal import Decimal

from django.conf import settings

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone


class Genre(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Series(models.Model):
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "series"

    def __str__(self):
        return self.name


@receiver(post_save, sender=Series)
def _series_renamed(sender, instance, created, **kwargs):
    """A series' name is part of its books' search text."""
    if not created:
        from .search import rebuild_search_text
        rebuild_search_text(book_ids=list(instance.books.values_list("pk", flat=True)))


class Book(models.Model):
    class Source(models.TextChoices):
        GOODBOOKS = "goodbooks", "goodbooks-10k"
        OPENLIBRARY = "openlibrary", "Open Library"
        BOOK_GRAPH = "book_graph", "UCSD Goodreads Book Graph"

    title = models.CharField(max_length=500)
    author = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    original_publication_year = models.IntegerField(null=True, blank=True)
    language_code = models.CharField(max_length=10, blank=True)
    series = models.ForeignKey(Series, null=True, blank=True, on_delete=models.SET_NULL, related_name="books")
    series_position = models.CharField(max_length=50, blank=True)
    isbn = models.CharField(max_length=10, unique=True, null=True, blank=True)
    isbn13 = models.CharField(max_length=13, unique=True, null=True, blank=True)
    goodreads_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    # Goodreads "work" = the book itself, shared by all its editions (hardback, paperback,
    # translations...). Both datasets have it, so it is how a book is matched between them.
    goodreads_work_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    openlibrary_key = models.CharField(max_length=50, unique=True, null=True, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.GOODBOOKS)
    image_url = models.URLField(max_length=500, blank=True)
    small_image_url = models.URLField(max_length=500, blank=True)
    goodreads_avg_rating = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    goodreads_ratings_count = models.PositiveIntegerField(null=True, blank=True)
    genres = models.ManyToManyField(Genre, through="BookGenre", related_name="books")
    # title + author + series name, lowercase and without accents: what search looks in
    # (see search.py; filled on save and by rebuild_search_text after bulk imports)
    search_text = models.TextField(blank=True, default="", editable=False)

    class Meta:
        ordering = ["title"]
        indexes = [
            # Search reads only this small index, not the big rows with descriptions:
            # about 25 ms instead of 200 ms for a search over every book
            models.Index(fields=["search_text", "goodreads_ratings_count"], name="book_search_ix"),
            # Recommendations and the Top 100 read only these columns of well-known books;
            # with them all in one index SQLite never opens the big rows (0.7 s -> 0.25 s).
            # Not led by goodreads_ratings_count: then SQLite would sort searches with this index
            # instead of book_search_ix and open every row to read search_text (80 ms -> 800 ms).
            models.Index(fields=["original_publication_year", "goodreads_avg_rating", "goodreads_ratings_count",
                                 "series_id", "series_position", "author", "title"], name="book_pick_ix"),
        ]

    def save(self, *args, **kwargs):
        from .search import search_text_for
        self.search_text = search_text_for(self.title, self.author, self.series.name if self.series_id else "")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "search_text"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} by {self.author}"

    @property
    def catalog_stars(self):
        """Number of filled stars (0-5) for the catalog rating."""
        return int(round(float(self.goodreads_avg_rating))) if self.goodreads_avg_rating else 0


class BookGenre(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    genre = models.ForeignKey(Genre, on_delete=models.CASCADE)
    tag_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["book", "genre"], name="unique_book_genre")]
        ordering = ["-tag_count"]

    def __str__(self):
        return f"{self.book} - {self.genre}"


def validate_half_star(value):
    """Ratings go in half stars: 0.5, 1, 1.5 ... 5."""
    if value is not None and (value * 2) % 1 != 0:
        raise ValidationError("Ratings go in half stars (for example 3 or 3.5).")


PAGES_MAX = 20000   # longer than any real book; stops typos like 3200000


class UserBook(models.Model):
    """One row per (user, book): reading status, dates, rating and review."""

    class Status(models.TextChoices):
        TO_READ = "to_read", "Want"
        READING = "reading", "Reading"
        READ = "read", "Finished"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_books")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="user_books")
    status = models.CharField(max_length=10, choices=Status.choices)
    owned = models.BooleanField(default=False)
    favorite = models.BooleanField(default=False)
    rating = models.DecimalField(
        max_digits=2, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.5")), MaxValueValidator(Decimal("5")), validate_half_star],
    )  # 0.5-5 stars, in half stars
    review_text = models.TextField(null=True, blank=True)
    # when the text was written or last changed (set in save); updated_at also moves on shelf changes
    reviewed_at = models.DateTimeField(null=True, blank=True, editable=False)
    review_featured = models.BooleanField(
        "featured review", default=False, help_text="Pinned: shown above all other reviews of the book.",
    )
    date_started = models.DateField(null=True, blank=True)
    date_finished = models.DateField(null=True, blank=True)
    # pages in the reader's own copy (editions differ, so the reader types it in);
    # the profile's "Pages read" numbers add these up
    pages = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(PAGES_MAX)],
    )
    updated_at = models.DateTimeField(auto_now=True)
    added_at = models.DateTimeField(default=timezone.now, editable=False)  # when it first went on a shelf
    liked_at = models.DateTimeField(null=True, blank=True, editable=False)  # when the heart was last turned on

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "book"], name="unique_user_book")]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.user} - {self.book} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        # liked_at follows the heart: set when it's turned on, cleared when it's turned off
        if self.favorite and not self.liked_at:
            self.liked_at = timezone.now()
        elif not self.favorite:
            self.liked_at = None
        self._date_review(kwargs)
        super().save(*args, **kwargs)
        # no review any more: its likes go too, so a later review starts from zero
        if not self.review_text:
            self.review_likes.all().delete()

    def _date_review(self, save_kwargs):
        """reviewed_at follows the text: a new or changed text gets the time now, any other
        change leaves it alone. Without a text there is no date and nothing to feature."""
        fields = save_kwargs.get("update_fields")
        if fields is not None and "review_text" not in fields:
            return
        if not self.review_text:
            self.reviewed_at, self.review_featured = None, False
        else:
            old = UserBook.objects.filter(pk=self.pk).values_list("review_text", flat=True).first() if self.pk else None
            # browsers send line breaks as \r\n: that alone is not a change
            if old and old.splitlines() != self.review_text.splitlines() or not self.reviewed_at:
                self.reviewed_at = timezone.now()
        if fields is not None:
            save_kwargs["update_fields"] = {*fields, "reviewed_at", "review_featured"}


class PastReview(models.Model):
    """A reader's earlier review of a book. The newest one is always UserBook.review_text; writing
    another moves the old one here (views.book), and it opens under the newest one's bubble."""

    entry = models.ForeignKey(UserBook, on_delete=models.CASCADE, related_name="past_reviews")
    text = models.TextField()
    written_at = models.DateTimeField()
    likes = models.PositiveIntegerField(default=0)     # how many it had when it was replaced

    class Meta:
        ordering = ["-written_at", "-pk"]

    def __str__(self):
        return f"Earlier review: {self.entry}"


class ReviewLike(models.Model):
    """A reader liked another reader's review (the review is the UserBook's review_text)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_likes")
    review = models.ForeignKey(UserBook, on_delete=models.CASCADE, related_name="review_likes")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "review"], name="unique_review_like")]

    def __str__(self):
        return f"{self.user} likes {self.review}"


def avatar_path(profile, filename):
    """Where an uploaded profile picture is stored, inside MEDIA_ROOT.
    The reader's own file name is thrown away: every picture gets a random
    name, so names can't clash, can't be guessed, and a new picture gets a
    new address (browsers never show a stale cached one)."""
    return f"avatars/{profile.user_id}/{uuid.uuid4().hex}.webp"


class Profile(models.Model):
    """Per-reader settings chosen on Edit profile: colour theme and profile picture."""

    class Theme(models.TextChoices):
        DEFAULT = "default", "Default"
        LAVENDER = "lavender", "Lavender"
        STEEL = "steel", "Steel"
        GRAPHITE = "graphite", "Graphite"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    theme = models.CharField(max_length=20, choices=Theme.choices, default=Theme.DEFAULT)
    # The database only keeps the file's path (e.g. "avatars/3/9f2c....webp");
    # the image itself lives on disk under MEDIA_ROOT. Empty = no picture.
    # Always a 256x256 WebP made by books.avatars.make_avatar(), never the raw upload.
    avatar = models.ImageField(upload_to=avatar_path, blank=True)

    def __str__(self):
        return f"{self.user} ({self.get_theme_display()})"


# When a Profile row is deleted (including when the whole account is deleted,
# which deletes the Profile with it), delete its picture file from disk too.
# The database only held the path, so nothing else would ever clean the file up.
@receiver(post_delete, sender=Profile)
def delete_avatar_file(sender, instance, **kwargs):
    if instance.avatar:
        instance.avatar.delete(save=False)


class Report(models.Model):
    """A bug report, idea or note sent from the Feedback page. Read in the admin."""

    class Kind(models.TextChoices):
        BUG = "bug", "Bug"
        IDEA = "idea", "Idea"
        OTHER = "other", "Other"

    MESSAGE_MAX_LENGTH = 2000

    # CASCADE on purpose: the privacy page promises that deleting an account
    # removes the reader's content, and reports are part of that.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.BUG)
    message = models.TextField(max_length=MESSAGE_MAX_LENGTH)
    page_url = models.URLField("page", blank=True)      # bugs only
    # filled in by the view, never by the form: the client can't be trusted with these
    user_agent = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.get_kind_display()} from {self.user} on {self.created:%d.%m.%Y}"


def book_request_cover_path(request, filename):
    """Where a cover sent with "Add a missing book" is stored, inside MEDIA_ROOT.
    A random name, like the avatars (see avatar_path)."""
    return f"book-requests/{uuid.uuid4().hex}.webp"


class BookRequest(models.Model):
    """A book a reader asked to add ("Add a missing book"). Shown to admins on the admin
    Feedback page under "Missing books"; an admin checks it before the book joins the catalog."""

    # CASCADE like Report: deleting an account removes what the reader sent
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="book_requests")
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=255)
    series = models.CharField(max_length=255, blank=True)
    series_number = models.PositiveIntegerField(null=True, blank=True)
    isbn = models.CharField("ISBN", max_length=13, blank=True)
    # a clean WebP made by avatars.make_cover(), never the uploaded file itself
    cover = models.ImageField(upload_to=book_request_cover_path, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    handled = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.title} by {self.author} (from {self.user})"


# Deleting a request (or the account it belongs to) deletes its cover file too
@receiver(post_delete, sender=BookRequest)
def delete_book_request_cover(sender, instance, **kwargs):
    if instance.cover:
        instance.cover.delete(save=False)


class BookList(models.Model):
    """A published list of books (e.g. the Guardian's 100 best books of the 21st century),
    loaded from a CSV in books/data/lists/ by `manage.py import_lists`."""
    slug = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=120)                  # the list page's heading
    card_title = models.CharField(max_length=60, blank=True)  # shorter, on the search page card
    subtitle = models.CharField(max_length=200, blank=True)   # under the title on the card
    intro = models.TextField(blank=True)                      # a sentence about where it comes from
    source_label = models.CharField(max_length=60, blank=True)   # link text after the intro
    source_url = models.URLField(blank=True)
    footnote = models.CharField(max_length=200, blank=True)   # a smaller line under the intro
    ranked = models.BooleanField(default=True)                # False: in no particular order (no places shown)
    order = models.PositiveSmallIntegerField(default=0)       # order of the cards on the search page

    class Meta:
        ordering = ["order", "title"]

    def __str__(self):
        return self.title


class BookListEntry(models.Model):
    """One place in a list. Title and author are kept from the source, so a book that isn't
    in the catalogue (book is empty) still shows up in its place."""
    book_list = models.ForeignKey(BookList, on_delete=models.CASCADE, related_name="entries")
    position = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=300)
    author = models.CharField(max_length=200)
    book = models.ForeignKey(Book, null=True, blank=True, on_delete=models.SET_NULL, related_name="list_entries")

    class Meta:
        ordering = ["book_list", "position"]
        constraints = [models.UniqueConstraint(fields=["book_list", "position"], name="unique_list_position")]

    def __str__(self):
        return f"{self.book_list}: {self.position}. {self.title}"


class CustomList(models.Model):
    """A list a reader made and named themselves (Lists -> Other). Only its owner sees it."""

    NAME_MAX_LENGTH = 60
    MAX_PER_READER = 100
    MAX_BOOKS = 500

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="custom_lists")
    name = models.CharField(max_length=NAME_MAX_LENGTH)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    books = models.ManyToManyField(Book, through="CustomListItem", related_name="custom_lists")

    class Meta:
        ordering = ["-updated"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_custom_list_name")]

    def __str__(self):
        return f"{self.name} ({self.user})"


class CustomListItem(models.Model):
    """One book on a reader's own list; position is its place, from 1."""

    custom_list = models.ForeignKey(CustomList, on_delete=models.CASCADE, related_name="items")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="custom_list_items")
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["custom_list", "book"], name="unique_custom_list_book")]

    def __str__(self):
        return f"{self.position}. {self.book}"
