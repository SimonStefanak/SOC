from django.contrib import admin
from django.utils.text import Truncator

from .models import Book, BookGenre, BookList, BookListEntry, BookRequest, CustomList, Genre, PastReview, Profile, Report, Series, UserBook


class BookGenreInline(admin.TabularInline):
    model = BookGenre
    extra = 0


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "original_publication_year", "goodreads_avg_rating")
    search_fields = ("title", "author", "isbn", "isbn13")
    list_filter = ("source", "genres")
    inlines = [BookGenreInline]


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Series)
class SeriesAdmin(admin.ModelAdmin):
    search_fields = ("name",)


class PastReviewInline(admin.TabularInline):
    model = PastReview
    extra = 0
    readonly_fields = ("written_at", "likes")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(UserBook)
class UserBookAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "status", "rating", "favorite", "review", "review_featured", "updated_at")
    list_filter = ("review_featured", "status", "favorite")
    search_fields = ("book__title", "user__username", "review_text")
    autocomplete_fields = ("book",)
    readonly_fields = ("reviewed_at",)
    inlines = [PastReviewInline]
    actions = ["feature_reviews", "unfeature_reviews"]

    @admin.display(description="Review")
    def review(self, obj):
        return Truncator(obj.review_text or "").chars(60)

    # update() and not save(): pinning must not change the reader's own "last changed" date
    @admin.action(description="Pin reviews to the top of their book page", permissions=["change"])
    def feature_reviews(self, request, queryset):
        n = queryset.exclude(review_text=None).exclude(review_text="").update(review_featured=True)
        self.message_user(request, f"Pinned: {n}. Entries without a review are skipped.")

    @admin.action(description="Unpin reviews", permissions=["change"])
    def unfeature_reviews(self, request, queryset):
        self.message_user(request, f"Unpinned: {queryset.update(review_featured=False)}.")


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "theme", "avatar")
    # read-only: a picture uploaded here would skip books/avatars.make_avatar()
    readonly_fields = ("avatar",)
    list_filter = ("theme",)


@admin.register(BookRequest)
class BookRequestAdmin(admin.ModelAdmin):
    """Missing books readers sent ("Add a missing book"): tick "handled" once checked."""

    list_display = ("created", "title", "author", "user", "handled")
    list_filter = ("handled", "created")
    list_editable = ("handled",)
    search_fields = ("title", "author", "isbn", "user__username")
    # what the reader sent stays as they sent it; the cover is read-only like avatars,
    # because a file uploaded here would skip avatars.make_cover()
    readonly_fields = ("user", "title", "author", "series", "series_number", "isbn", "cover", "created")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    """The Feedback inbox: tick "handled" in the list once a report is dealt with."""

    list_display = ("created", "kind", "user", "handled", "snippet")
    list_filter = ("kind", "handled", "created")
    list_editable = ("handled",)
    search_fields = ("message", "user__username")
    # what the reader sent stays as they sent it
    readonly_fields = ("user", "kind", "message", "page_url", "user_agent", "created")

    @admin.display(description="Message")
    def snippet(self, obj):
        return obj.message[:80] + ("…" if len(obj.message) > 80 else "")


class BookListEntryInline(admin.TabularInline):
    model = BookListEntry
    extra = 0
    raw_id_fields = ("book",)
    fields = ("position", "title", "author", "book")


@admin.register(BookList)
class BookListAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "ranked", "order")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [BookListEntryInline]


@admin.register(CustomList)
class CustomListAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "updated")
    search_fields = ("name", "user__username")
    raw_id_fields = ("user",)
