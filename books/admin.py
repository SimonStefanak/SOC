from django.contrib import admin

from .models import Book, BookGenre, BookList, BookListEntry, Genre, Profile, Report, Series, UserBook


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


@admin.register(UserBook)
class UserBookAdmin(admin.ModelAdmin):
    list_display = ("user", "book", "status", "rating", "favorite", "updated_at")
    list_filter = ("status", "favorite")
    search_fields = ("book__title", "user__username")
    autocomplete_fields = ("book",)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "theme", "avatar")
    # read-only: a picture uploaded here would skip books/avatars.make_avatar()
    readonly_fields = ("avatar",)
    list_filter = ("theme",)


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
