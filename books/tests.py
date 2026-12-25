import gzip
import json
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Book, BookGenre, Genre, Report, ReviewLike, UserBook

User = get_user_model()


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        for name in ("profile", "edit_profile"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)

    def test_profile_counts_and_recent_books(self):
        this_year = timezone.localdate().year
        for i in range(8):
            book = Book.objects.create(title=f"Book {i}", author="A")
            UserBook.objects.create(user=self.user, book=book, status=UserBook.Status.READ,
                                    date_finished=date(this_year if i < 3 else 2001, 1, 1 + i), rating=4)
        UserBook.objects.create(user=self.user, book=Book.objects.create(title="Later", author="B"),
                                status=UserBook.Status.TO_READ)

        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["finished_count"], 8)
        self.assertEqual(response.context["this_year_count"], 3)
        recent = list(response.context["recent"])
        self.assertEqual(len(recent), 6)
        self.assertEqual(recent[0].book.title, "Book 2")   # newest finish date first
        self.assertContains(response, "See all")

    def test_change_email_and_username(self):
        response = self.client.post(reverse("edit_profile"), {
            "form": "account", "email": "New@Example.com", "username": "newname",
        })
        self.assertRedirects(response, reverse("edit_profile"))
        self.user.refresh_from_db()
        self.assertEqual((self.user.email, self.user.username), ("new@example.com", "newname"))

    def test_taken_username_is_rejected_and_not_shown(self):
        User.objects.create_user("other", "other@example.com", "x")
        response = self.client.post(reverse("edit_profile"), {
            "form": "account", "email": "other@example.com", "username": "other",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["account_form"].errors.keys() >= {"email", "username"})
        self.assertEqual(response.context["user"].username, "reader")
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "reader")

    def test_change_password_keeps_you_logged_in(self):
        response = self.client.post(reverse("edit_profile"), {
            "form": "password", "old_password": "s3cret-pass-123",
            "new_password1": "brand-new-pass-456", "new_password2": "brand-new-pass-456",
        })
        self.assertRedirects(response, reverse("edit_profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("brand-new-pass-456"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)

    def test_wrong_old_password(self):
        response = self.client.post(reverse("edit_profile"), {
            "form": "password", "old_password": "nope",
            "new_password1": "brand-new-pass-456", "new_password2": "brand-new-pass-456",
        })
        self.assertIn("old_password", response.context["password_form"].errors)

    def test_delete_needs_the_password(self):
        self.client.post(reverse("edit_profile"), {"form": "delete", "password": "wrong"})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        response = self.client.post(reverse("edit_profile"), {"form": "delete", "password": "s3cret-pass-123"})
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())


class ErrorPageTests(TestCase):
    def test_404_uses_custom_page(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "Page not found", status_code=404)
        self.assertContains(response, reverse("search"), status_code=404)

    def test_500_renders_with_empty_context(self):
        # Django's server_error view renders 500.html with an empty context.
        from django.test import RequestFactory
        from django.views.defaults import server_error

        response = server_error(RequestFactory().get("/"))
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Something went wrong", response.content)


class ShelfButtonTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.entry = UserBook.objects.create(user=self.user, book=self.book, status=UserBook.Status.TO_READ)

    def test_want_card_has_start_reading(self):
        response = self.client.get(reverse("to_be_read"))
        self.assertContains(response, reverse("start_book", args=[self.book.pk]))

    def test_start_reading_moves_book_and_returns_to_list(self):
        back = reverse("to_be_read") + "?sort=title"
        response = self.client.post(reverse("start_book", args=[self.book.pk]), {"next": back})
        self.assertRedirects(response, back, fetch_redirect_response=False)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.status, UserBook.Status.READING)
        self.assertEqual(self.entry.date_started, timezone.localdate())

    def test_next_to_another_site_is_ignored(self):
        response = self.client.post(reverse("start_book", args=[self.book.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)

    def test_start_reading_needs_post(self):
        self.assertEqual(self.client.get(reverse("start_book", args=[self.book.pk])).status_code, 405)


class ResetFiltersTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        UserBook.objects.create(user=self.user, book=Book.objects.create(title="Dune", author="F"),
                                status=UserBook.Status.TO_READ)

    def test_no_reset_link_on_plain_list(self):
        self.assertNotContains(self.client.get(reverse("to_be_read")), "Reset filters")

    def test_reset_link_with_filter_or_sort(self):
        url = reverse("to_be_read")
        for query in ("?added=7", "?sort=title"):
            response = self.client.get(url + query)
            self.assertContains(response, f'<a class="filters__reset" href="{url}">Reset filters</a>', html=True)


import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from .models import Profile

MEDIA_TMP = tempfile.mkdtemp()   # tests write pictures here, never into the real media/ folder


def picture(size=(800, 600), fmt="JPEG", exif=False):
    """An in-memory test picture, uploaded the way a browser would send it."""
    out = BytesIO()
    image = Image.new("RGB", size, (200, 30, 30))
    kwargs = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "SecretCamera"     # "Make" tag, should not survive
        kwargs["exif"] = data
    image.save(out, format=fmt, **kwargs)
    return SimpleUploadedFile(f"me.{fmt.lower()}", out.getvalue(), content_type=f"image/{fmt.lower()}")


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class AvatarTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)

    def upload(self, file):
        return self.client.post(reverse("edit_profile"), {"form": "avatar", "avatar": file})

    def test_upload_is_turned_into_256px_webp_without_metadata(self):
        response = self.upload(picture(exif=True))
        self.assertRedirects(response, reverse("edit_profile"))
        avatar = Profile.objects.get(user=self.user).avatar
        self.assertTrue(avatar.name.startswith(f"avatars/{self.user.pk}/"))
        self.assertTrue(avatar.name.endswith(".webp"))
        with Image.open(avatar.path) as stored:
            self.assertEqual(stored.format, "WEBP")
            self.assertEqual(stored.size, (256, 256))
            self.assertNotIn(0x010F, stored.getexif())
        # shown in the nav on every page
        self.assertContains(self.client.get(reverse("home")), avatar.url)

    def test_not_a_picture_is_rejected(self):
        fake = SimpleUploadedFile("evil.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")
        response = self.upload(fake)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "isn&#x27;t a picture we can read")
        self.assertFalse(Profile.objects.filter(user=self.user).exclude(avatar="").exists())

    def test_too_big_file_is_rejected(self):
        big = SimpleUploadedFile("big.jpg", b"0" * (5 * 1024 * 1024 + 1), content_type="image/jpeg")
        self.assertContains(self.upload(big), "too big")

    def test_new_picture_replaces_and_deletes_old_file(self):
        self.upload(picture())
        old_path = Profile.objects.get(user=self.user).avatar.path
        self.upload(picture(fmt="PNG"))
        new = Profile.objects.get(user=self.user).avatar
        self.assertNotEqual(new.path, old_path)
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(new.path))

    def test_remove_picture_deletes_file(self):
        self.upload(picture())
        path = Profile.objects.get(user=self.user).avatar.path
        self.client.post(reverse("edit_profile"), {"form": "avatar-remove"})
        self.assertFalse(os.path.exists(path))
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_deleting_account_deletes_picture(self):
        self.upload(picture())
        path = Profile.objects.get(user=self.user).avatar.path
        self.client.post(reverse("edit_profile"), {"form": "delete", "password": "s3cret-pass-123"})
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(os.path.exists(path))


class ReviewLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.entry = UserBook.objects.create(user=self.user, book=self.book, status=UserBook.Status.READ)

    def save_review(self, text):
        return self.client.post(reverse("book", args=[self.book.pk]), {"status": "read", "review_text": text})

    def test_3000_characters_with_line_breaks_is_accepted(self):
        # 2999 letters + one line break the browser sends as \r\n: 3000 characters as the browser counts them
        text = "a" * 1500 + "\r\n" + "b" * 1499
        self.save_review(text)
        self.entry.refresh_from_db()
        self.assertEqual(len(self.entry.review_text), 3000)
        self.assertNotIn("\r", self.entry.review_text)

    def test_3001_characters_is_refused(self):
        self.save_review("a" * 3001)
        self.entry.refresh_from_db()
        self.assertFalse(self.entry.review_text)

    def test_homepage_autosave_has_the_same_limit(self):
        url = reverse("quick_update", args=[self.book.pk])
        self.assertEqual(self.client.post(url, {"review_text": "a" * 3001}).status_code, 400)
        self.assertEqual(self.client.post(url, {"review_text": "a" * 3000}).status_code, 200)

    def test_review_box_has_maxlength(self):
        self.assertContains(self.client.get(reverse("book", args=[self.book.pk])), 'maxlength="3000"')

    def test_review_box_has_character_counter(self):
        # the empty <p> that site.js fills with "123 / 3,000", linked to the box for screen readers
        page = self.client.get(reverse("book", args=[self.book.pk]))
        self.assertContains(page, 'aria-describedby="review-count"')
        self.assertContains(page, 'id="review-count" data-count-for="review"')


class BookGraphImportTests(TestCase):
    """import_book_graph on three tiny .json.gz files: shelves must stay on their books."""

    def write(self, folder, name, rows):
        with gzip.open(os.path.join(folder, f"goodreads_{name}.json.gz"), "wt", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        # on a shelf and in the new data -> updated in place
        self.matched = Book.objects.create(title="Old title", author="Old", goodreads_id=1, goodreads_work_id=100)
        # on a shelf but not in the new data -> kept
        self.gone = Book.objects.create(title="Gone", author="X", goodreads_id=2, goodreads_work_id=200)
        # not on any shelf and not in the new data -> deleted
        self.unused = Book.objects.create(title="Unused", author="Y", goodreads_id=3, goodreads_work_id=300)
        for book in (self.matched, self.gone):
            UserBook.objects.create(user=self.user, book=book, status=UserBook.Status.READ, review_text="Loved it")
        self.write(self.dir, "book_works", [
            {"work_id": "100", "best_book_id": "11", "ratings_count": "2000", "ratings_sum": "8000",
             "original_publication_year": "1990", "media_type": "book"},
            {"work_id": "400", "best_book_id": "44", "ratings_count": "1500", "ratings_sum": "6150",
             "original_publication_year": "2010", "media_type": "book"},
            {"work_id": "500", "best_book_id": "55", "ratings_count": "10", "ratings_sum": "40",
             "original_publication_year": "2011", "media_type": "book"},  # too few ratings
            {"work_id": "600", "best_book_id": "66", "ratings_count": "5000", "ratings_sum": "20000",
             "original_publication_year": "2005", "media_type": "book"},  # only exists in Arabic
        ])
        shelves = [{"name": "fantasy", "count": "50"}, {"name": "to-read", "count": "900"}, {"name": "ya", "count": "20"}]
        self.write(self.dir, "books", [
            {"book_id": "11", "work_id": "100", "language_code": "eng", "ratings_count": "900",
             "title": "New Title", "authors": [{"author_id": "7", "role": ""}],
             "description": "Line one\nLine two", "isbn": "0439023483", "isbn13": "",
             "image_url": "https://images.gr-assets.com/books/123m/11.jpg", "popular_shelves": shelves},
            # a Spanish edition of work 100 with MORE ratings: not English, so it must not win
            {"book_id": "12", "work_id": "100", "language_code": "spa", "ratings_count": "5000",
             "title": "Nuevo titulo", "authors": [{"author_id": "7", "role": ""}], "popular_shelves": []},
            # no language given, Latin title: counts as English
            {"book_id": "44", "work_id": "400", "language_code": "", "ratings_count": "10",
             "title": "Second Book (The Saga, #2)",
             "authors": [{"author_id": "9", "role": "Illustrator"}, {"author_id": "8", "role": ""}],
             "description": "", "isbn": "", "isbn13": "",
             "image_url": "https://s.gr-assets.com/assets/nophoto/book/111x148.png", "popular_shelves": []},
            {"book_id": "55", "work_id": "500", "title": "Obscure", "authors": [], "popular_shelves": []},
            {"book_id": "66", "work_id": "600", "language_code": "", "ratings_count": "4000",
             "title": "\u0643\u062a\u0627\u0628", "authors": [{"author_id": "7", "role": ""}], "popular_shelves": []},
            # another edition of work 400, with a real cover -> used for "Second Book"
            {"book_id": "46", "work_id": "400", "ratings_count": "5", "title": "Second Book",
             "image_url": "https://images.gr-assets.com/books/999m/46.jpg", "popular_shelves": []},
        ])
        self.write(self.dir, "book_authors", [
            {"author_id": "7", "name": "Ann Author"}, {"author_id": "8", "name": "Ben Writer"},
            {"author_id": "9", "name": "Ivy Illustrator"},
        ])

    def test_import_keeps_shelves_and_adds_books(self):
        call_command("import_book_graph", dir=self.dir, stdout=StringIO())

        self.matched.refresh_from_db()  # same row, new data
        self.assertEqual((self.matched.title, self.matched.author, self.matched.goodreads_id), ("New Title", "Ann Author", 11))
        self.assertEqual(self.matched.goodreads_avg_rating, Decimal("4.00"))
        self.assertEqual(self.matched.isbn13, "9780439023481")
        self.assertEqual(self.matched.small_image_url, "https://images.gr-assets.com/books/123s/11.jpg")
        self.assertEqual(list(self.matched.genres.values_list("name", flat=True)), ["Fantasy", "Young Adult"])
        self.assertEqual(UserBook.objects.get(book=self.matched).review_text, "Loved it")

        self.assertTrue(Book.objects.filter(pk=self.gone.pk).exists())       # shelved: kept
        self.assertFalse(Book.objects.filter(pk=self.unused.pk).exists())    # unused: deleted
        self.assertFalse(Book.objects.filter(title="Obscure").exists())      # under 1000 ratings
        self.assertFalse(Book.objects.filter(goodreads_work_id=600).exists())  # no English edition

        second = Book.objects.get(goodreads_work_id=400)
        self.assertEqual((second.title, second.author), ("Second Book", "Ben Writer"))  # not the illustrator
        self.assertEqual((second.series.name, second.series_position), ("The Saga", "2"))
        # its own edition only had the "no photo" placeholder, so another edition's cover is used
        self.assertEqual(second.image_url, "https://images.gr-assets.com/books/999m/46.jpg")
        self.assertEqual(UserBook.objects.count(), 2)


class BruteForceTests(TestCase):
    """django-axes: 5 wrong passwords for one username from one IP lock that pair for 15 minutes."""

    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")

    def log_in(self, password, ip="10.0.0.1", username="reader"):
        return self.client.post(reverse("login"), {"username": username, "password": password}, REMOTE_ADDR=ip)

    def test_fifth_wrong_password_locks_out_even_the_right_one(self):
        for _ in range(4):
            self.assertEqual(self.log_in("wrong").status_code, 200)   # the form again, with an error
        locked = self.log_in("wrong")
        self.assertEqual(locked.status_code, 429)
        self.assertContains(locked, "Too many attempts", status_code=429)
        self.assertContains(locked, "15 minutes", status_code=429)
        # locked means locked: the right password doesn't get through either
        self.assertEqual(self.log_in("s3cret-pass-123").status_code, 429)

    def test_lockout_is_per_username_and_ip(self):
        for _ in range(5):
            self.log_in("wrong", ip="10.0.0.1")
        # the real user on another network can still log in
        self.assertEqual(self.log_in("s3cret-pass-123", ip="10.0.0.2").status_code, 302)
        # and the locked IP can still try a different account
        User.objects.create_user("other", "other@example.com", "an0ther-pass-456")
        self.assertEqual(self.log_in("an0ther-pass-456", ip="10.0.0.1", username="other").status_code, 302)

    def test_correct_login_clears_earlier_failures(self):
        for _ in range(4):
            self.log_in("wrong")
        self.assertEqual(self.log_in("s3cret-pass-123").status_code, 302)
        self.client.logout()
        for _ in range(4):   # 4 more wrong ones: not locked, the count started over
            self.assertEqual(self.log_in("wrong").status_code, 200)

    def test_wrong_current_password_on_edit_profile_counts_too(self):
        self.client.force_login(self.user)
        data = {"form": "password", "old_password": "wrong", "new_password1": "Brand-new-pass-789",
                "new_password2": "Brand-new-pass-789"}
        for _ in range(4):
            self.assertEqual(self.client.post(reverse("edit_profile"), data).status_code, 200)
        self.assertEqual(self.client.post(reverse("edit_profile"), data).status_code, 429)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("s3cret-pass-123"))   # unchanged

    def test_register_still_logs_you_in(self):
        response = self.client.post(reverse("register"), {
            "username": "newbie", "email": "newbie@example.com",
            "password1": "Brand-new-pass-789", "password2": "Brand-new-pass-789"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.get(username="newbie").pk)


class ClientIpTests(TestCase):
    def ip(self, remote, forwarded=None):
        from django.test import RequestFactory
        from .security import client_ip
        extra = {"REMOTE_ADDR": remote}
        if forwarded is not None:
            extra["HTTP_X_FORWARDED_FOR"] = forwarded
        return client_ip(RequestFactory().get("/", **extra))

    def test_without_proxy_the_header_is_ignored(self):
        # a visitor can't dodge the lockout by sending a made-up X-Forwarded-For
        self.assertEqual(self.ip("203.0.113.5", "1.2.3.4"), "203.0.113.5")

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_behind_one_proxy_the_entry_it_added_is_used(self):
        # the visitor wrote "1.2.3.4"; our proxy appended the real address
        self.assertEqual(self.ip("10.0.0.1", "1.2.3.4, 203.0.113.5"), "203.0.113.5")


class DataSourcesPageTests(TestCase):
    def test_page_shows_and_footer_links_to_it(self):
        response = self.client.get(reverse("data_sources"))
        self.assertContains(response, "UCSD Goodreads Book Graph")
        self.assertContains(response, "Fine-Grained Spoiler")   # the citations the licence asks for
        self.assertContains(response, f'href="{reverse("data_sources")}" aria-current="page"')


class PrivacyPageTests(TestCase):
    def test_page_shows_and_is_linked_from_footer_and_data_sources(self):
        response = self.client.get(reverse("privacy"))
        self.assertContains(response, "What we store")
        self.assertContains(response, f'href="{reverse("privacy")}" aria-current="page"')
        self.assertContains(self.client.get(reverse("data_sources")), f'<a href="{reverse("privacy")}">Privacy page</a>')


class FeedbackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.url = reverse("feedback")

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('login')}?next={self.url}", fetch_redirect_response=False)

    def test_bug_report_is_saved_with_user_and_browser(self):
        response = self.client.post(self.url, {
            "kind": "bug", "message": "The cover\r\nis missing.", "page_url": "https://booklog.sk/book/1/",
        }, HTTP_USER_AGENT="TestBrowser/1.0")
        self.assertRedirects(response, f"{self.url}?sent=1")
        report = Report.objects.get()
        self.assertEqual((report.user, report.kind, report.page_url), (self.user, "bug", "https://booklog.sk/book/1/"))
        self.assertEqual(report.message, "The cover\nis missing.")
        self.assertEqual(report.user_agent, "TestBrowser/1.0")
        self.assertContains(self.client.get(response.url), "that&rsquo;s been sent")

    def test_idea_drops_the_page_even_if_it_is_invalid(self):
        self.client.post(self.url, {"kind": "idea", "message": "Dark mode", "page_url": "not a url"})
        self.assertEqual(Report.objects.get().page_url, "")

    def test_line_breaks_count_as_one_character(self):
        # 1000 line breaks: 2000 characters in the browser, 2999 as sent (\r\n)
        text = ("a\r\n" * 1000).rstrip()
        self.client.post(self.url, {"kind": "other", "message": text})
        self.assertEqual(Report.objects.count(), 1)

    def test_empty_and_too_long_messages_are_refused(self):
        self.assertContains(self.client.post(self.url, {"kind": "bug", "message": "   "}), "aria-invalid")
        self.client.post(self.url, {"kind": "bug", "message": "x" * 2001})
        self.assertEqual(Report.objects.count(), 0)

    def test_daily_limit(self):
        for _ in range(10):
            Report.objects.create(user=self.user, message="hi")
        response = self.client.post(self.url, {"kind": "bug", "message": "one more"})
        self.assertContains(response, "a lot of reports today")
        self.assertEqual(Report.objects.count(), 10)

    def test_footer_link_prefills_the_page(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, f'href="{self.url}?from=%2F"')
        response = self.client.get(self.url, {"from": "/book/7/"})
        self.assertContains(response, 'value="http://testserver/book/7/"')
        # another site's address is ignored
        response = self.client.get(self.url, {"from": "//evil.example/"})
        self.assertNotContains(response, "evil.example")

    def test_reports_go_with_the_account(self):
        Report.objects.create(user=self.user, message="hi")
        self.user.delete()
        self.assertEqual(Report.objects.count(), 0)


class PagesFieldTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.url = reverse("book", args=[self.book.pk])

    def save(self, **data):
        return self.client.post(self.url, data, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_pages_box_is_on_the_book_page(self):
        UserBook.objects.create(user=self.user, book=self.book, status="read", pages=412)
        self.assertContains(self.client.get(self.url), 'name="pages" form="book-form"\n               value="412"')

    def test_pages_save_in_the_background(self):
        UserBook.objects.create(user=self.user, book=self.book, status="reading")
        self.assertEqual(self.save(status="reading", pages="412").json(), {"ok": True, "status": "reading"})
        self.assertEqual(UserBook.objects.get().pages, 412)
        # cleared again
        self.save(status="reading", pages="")
        self.assertIsNone(UserBook.objects.get().pages)

    def test_pages_alone_puts_the_book_on_want(self):
        self.save(status="", pages="300")
        self.assertEqual(UserBook.objects.get().status, "to_read")

    def test_silly_page_counts_are_refused(self):
        UserBook.objects.create(user=self.user, book=self.book, status="reading")
        for value, message in [("0", "at least 1"), ("3200000", "more pages than any book"), ("abc", "whole number")]:
            response = self.save(status="reading", pages=value)
            self.assertEqual(response.status_code, 400)
            self.assertIn(message, " ".join(response.json()["errors"]))
        self.assertIsNone(UserBook.objects.get().pages)


class ReadingStatsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.year = timezone.localdate().year
        fantasy = Genre.objects.create(name="Fantasy", slug="fantasy")
        poetry = Genre.objects.create(name="Poetry", slug="poetry")

        def finished(title, month, pages=None, rating=None, days=None, year=None, genre=None):
            book = Book.objects.create(title=title, author="A")
            if genre:
                BookGenre.objects.create(book=book, genre=genre)
            end = date(year or self.year, month, 20)
            UserBook.objects.create(
                user=self.user, book=book, status="read", pages=pages, rating=rating,
                date_finished=end, date_started=end - timezone.timedelta(days=days - 1) if days else None,
            )

        finished("A", 1, pages=300, rating=Decimal("4"), days=10, genre=fantasy)
        finished("B", 1, pages=200, rating=Decimal("3.5"), days=4, genre=fantasy)
        finished("C", 3, rating=Decimal("5"), genre=poetry)                 # no page count
        finished("Old", 5, pages=1000, rating=Decimal("1"), year=self.year - 2)
        UserBook.objects.create(user=self.user, book=Book.objects.create(title="W", author="A"), status="to_read")
        UserBook.objects.create(user=self.user, book=Book.objects.create(title="R", author="A"), status="reading")

    def stats(self, query=""):
        return self.client.get(reverse("profile") + query).context["stats"]

    def test_this_year(self):
        stats = self.stats()
        self.assertEqual(stats["tiles"]["books"], 3)
        self.assertEqual(stats["tiles"]["pages"], 500)
        self.assertEqual(stats["tiles"]["avg_pages"], 250)   # 300 and 200; the book with no count is left out
        self.assertEqual(stats["tiles"]["avg_rating"], Decimal("12.5") / 3)
        self.assertEqual(stats["tiles"]["avg_days"], 7)        # 10 and 4 days
        jan, feb, mar = stats["columns"][:3]
        self.assertEqual((jan["books"], jan["pages"], jan["books_p"], jan["pages_p"]), (2, 500, "100.0", "100.0"))
        self.assertEqual((feb["books"], feb["pages"]), (0, 0))
        self.assertEqual((mar["books"], mar["pages"], mar["pages_p"]), (1, 0, "0.0"))
        self.assertEqual(len(stats["columns"]), 12)
        self.assertEqual(stats["missing_pages"], 1)
        # each bar is a rating and the half star above: 3.5 counts as 3 (like the Finished filter)
        self.assertEqual({b["stars"]: b["count"] for b in stats["rating_bars"]}, {5: 1, 4: 1, 3: 1, 2: 0, 1: 0})
        self.assertEqual([(g["name"], g["count"]) for g in stats["genre_bars"]], [("Fantasy", 2), ("Poetry", 1)])

    def test_stats_link_to_lists_and_calendar(self):
        page = self.client.get(reverse("profile")).content.decode()
        finished, calendar = reverse("finished"), reverse("calendar")
        self.assertIn(f'<a href="{finished}">Books finished</a>', page)                     # the tile
        self.assertIn(f'href="{calendar}#m-{self.year}-01"', page)                          # January's column
        self.assertNotIn(f'href="{calendar}#m-{self.year}-02"', page)                       # no books: no link
        self.assertIn(f'href="{finished}?rating=3"', page)                                  # the 3-star row
        self.assertNotIn(f'href="{finished}?rating=2"', page)                               # empty row
        self.assertIn(f'href="{finished}?genre=fantasy"', page)
        # all time: a year column links to its latest month
        page = self.client.get(reverse("profile") + "?range=all").content.decode()
        self.assertIn(f'href="{calendar}#m-{self.year - 2}-05"', page)
        # and the Calendar has those month headings
        self.assertContains(self.client.get(calendar), f'id="m-{self.year}-01"')

    def test_finished_rating_filter(self):
        def titles(query):
            return {e.book.title for e in self.client.get(reverse("finished") + query).context["entries"]}
        self.assertEqual(titles("?rating=3"), {"B"})             # 3.5
        self.assertEqual(titles("?rating=4"), {"A"})             # 4
        self.assertEqual(titles("?rating=1"), {"Old"})
        self.assertEqual(titles("?rating=9"), {"A", "B", "C", "Old"})   # not an option: ignored
        self.assertEqual(titles("?rating=3&genre=fantasy"), {"B"})
        self.assertNotContains(self.client.get(reverse("to_be_read")), 'name="rating"')    # Want has no ratings

    def test_home_genres_link_to_finished(self):
        self.assertContains(self.client.get(reverse("home")), f'href="{reverse("finished")}?genre=fantasy"')

    def test_all_time_counts_every_year(self):
        stats = self.stats("?range=all")
        self.assertEqual((stats["tiles"]["books"], stats["tiles"]["pages"]), (4, 1500))
        self.assertEqual([c["label"] for c in stats["columns"]], [str(self.year - 2), str(self.year - 1), str(self.year)])
        self.assertEqual([c["books"] for c in stats["columns"]], [1, 0, 3])

    def test_page_shows_the_numbers_and_switches(self):
        response = self.client.get(reverse("profile"))
        self.assertContains(response, "Pages read")
        self.assertContains(response, "<strong>500</strong>")
        self.assertContains(response, 'value="pages" class="chart__pages-radio"')
        self.assertContains(response, "1 finished book has no page count yet")
        self.assertNotContains(response, "Reading now")
        self.assertNotContains(response, "Want to read")
        self.assertContains(response, "250<small>pages</small>")
        self.assertContains(self.client.get(reverse("profile") + "?range=all"), 'value="all" checked')

    def test_empty_profile(self):
        self.client.force_login(User.objects.create_user("new", "new@example.com", "s3cret-pass-123"))
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["stats"]["tiles"]["avg_rating"], None)
        self.assertContains(response, "Finish a few books and their genres will show up here.")



from django.core.cache import cache

from .models import Series
from .rankings import top_100


class TopListTests(TestCase):
    """Top 100 on the search page (rankings.py): weighted rating against the book's own genre,
    first books of a series only, no box sets or non-books, at most 2 books per author."""

    def setUp(self):
        cache.clear()
        self.fantasy = Genre.objects.create(name="Fantasy", slug="fantasy")
        self.n = 0

    def mk(self, title, avg, count, author=None, genre=None, **kw):
        self.n += 1
        book = Book.objects.create(title=title, author=author or f"Author {self.n}",
                                   goodreads_avg_rating=Decimal(avg), goodreads_ratings_count=count, **kw)
        BookGenre.objects.create(book=book, genre=genre or self.fantasy, tag_count=10)
        return book

    def titles(self):
        return [b.title for b in top_100()]

    def test_many_ratings_beat_a_tiny_perfect_score(self):
        for i in range(10):
            self.mk(f"Ordinary {i}", "3.90", 1_000)
        solid = self.mk("Solid", "4.40", 2_000_000)
        self.mk("Few", "4.90", 20)
        self.assertEqual(top_100()[0], solid)

    def test_only_first_book_of_a_series(self):
        saga = Series.objects.create(name="Saga")
        self.mk("Saga 0.5", "4.90", 300_000, series=saga, series_position="0.5")
        self.mk("Saga 1", "4.20", 300_000, series=saga, series_position="1")
        self.mk("Saga 7", "4.80", 300_000, series=saga, series_position="7")
        self.assertEqual(self.titles(), ["Saga 1"])

    def test_box_sets_and_non_books_left_out(self):
        self.mk("Real Book", "4.00", 100_000)
        self.mk("Saga Box Set", "4.80", 900_000)
        self.mk("A Game: Comic Book, Issue 1", "4.80", 900_000)
        self.mk("The Movie Companion", "4.80", 900_000)
        self.mk("Saga", "4.80", 900_000, series=Series.objects.create(name="S"), series_position="1-3")
        Book.objects.create(title="Unrated", author="X")
        self.assertEqual(self.titles(), ["Real Book"])

    def test_at_most_two_books_per_author(self):
        for i in range(4):
            self.mk(f"Same {i}", "4.50", 200_000, author="Prolific")
        self.assertEqual(len(self.titles()), 2)

    def test_book_is_compared_with_its_own_genre(self):
        comics = Genre.objects.create(name="Comics", slug="comics")
        for i in range(5):                       # comics readers rate everything high
            self.mk(f"Comic {i}", "4.40", 200_000, genre=comics)
        self.mk("Great Comic", "4.50", 200_000, genre=comics)
        for i in range(5):                       # fantasy readers are stricter
            self.mk(f"Fantasy {i}", "3.80", 200_000)
        self.mk("Great Fantasy", "4.30", 200_000)
        titles = self.titles()
        self.assertLess(titles.index("Great Fantasy"), titles.index("Great Comic"))  # 4.30 beats 4.50

    def test_search_page_shows_the_list_card_only_without_query(self):
        for i in range(4):
            self.mk(f"Book {i}", "4.40", 2_000_000)
        page = self.client.get(reverse("search"))
        self.assertContains(page, f'href="{reverse("top_100")}"')
        lists_row = page.content.split(b"Top 100 by genre")[0]   # the first row only
        self.assertEqual(lists_row.count(b"stack__cover"), 3)    # the first three covers
        self.assertNotContains(self.client.get(reverse("search"), {"q": "book"}), "Top 100 books")

    def test_top_100_page_shows_place_and_rating(self):
        self.mk("Solid Classic", "4.40", 2_000_000)
        self.mk("Runner Up", "4.10", 2_000_000)
        page = self.client.get(reverse("top_100"))
        self.assertContains(page, "Top 100 books")
        self.assertContains(page, "2 books")
        self.assertContains(page, '<span class="sr-only">Place </span>1</span>', html=False)
        self.assertContains(page, "4.40")
        self.assertLess(page.content.index(b"Solid Classic"), page.content.index(b"Runner Up"))


from .models import BookList, BookListEntry


class BookListTests(TestCase):
    """Published lists (Guardian, Bokklubben): import command, list page, search card."""

    def test_import_loads_both_lists_and_matches_by_work_id(self):
        wolf = Book.objects.create(title="Wolf Hall", author="Hilary Mantel", goodreads_work_id=6278354)
        out = StringIO()
        call_command("import_lists", stdout=out)
        guardian = BookList.objects.get(slug="guardian-21st-century")
        bokklubben = BookList.objects.get(slug="bokklubben-world-library")
        self.assertEqual(guardian.entries.count(), 100)
        self.assertEqual(bokklubben.entries.count(), 100)
        self.assertTrue(guardian.ranked and bokklubben.ranked)     # both ordered by BookLog's rating
        self.assertTrue(guardian.source_url.startswith("https://www.theguardian.com/"))
        first = guardian.entries.get(position=1)
        self.assertEqual(first.book, wolf)
        self.assertIsNone(guardian.entries.get(position=25).book)    # Normal People: no work id
        call_command("import_lists", stdout=out)                      # running again replaces, no duplicates
        self.assertEqual(guardian.entries.count(), 100)

    def _make_list(self, ranked):
        book = Book.objects.create(title="In Catalogue", author="A", image_url="https://example.com/c.jpg",
                                   goodreads_avg_rating=Decimal("4.20"), goodreads_ratings_count=1000)
        book_list = BookList.objects.create(slug="test-list", title="Test List", subtitle="Sub",
                                            intro="Where it comes from.", ranked=ranked)
        BookListEntry.objects.create(book_list=book_list, position=1, title="In Catalogue", author="A", book=book)
        BookListEntry.objects.create(book_list=book_list, position=2, title="Missing Book", author="B")
        return book_list, book

    def test_ranked_list_page(self):
        _, book = self._make_list(ranked=True)
        page = self.client.get(reverse("book_list", args=["test-list"]))
        self.assertContains(page, "Where it comes from.")
        self.assertContains(page, "2 books")
        self.assertContains(page, reverse("book", args=[book.pk]))
        self.assertContains(page, "4.20")
        self.assertContains(page, "Missing Book")
        self.assertContains(page, "Not on BookLog yet")
        self.assertContains(page, '<span class="sr-only">Place </span>1</span>', html=False)
        self.assertNotContains(page, '<span class="sr-only">Place </span>2</span>', html=False)  # missing: no place
        self.assertContains(page, '<ol class="shelf-grid">', html=False)

    def test_list_is_ordered_by_booklog_rating_with_texts(self):
        cache.clear()
        book_list, _ = self._make_list(ranked=True)
        book_list.source_label, book_list.source_url = "About the list", "https://example.com/list"
        book_list.footnote = "Books missing from BookLog's catalogue are shown without a link."
        book_list.save()
        better = Book.objects.create(title="Better Book", author="C",
                                     goodreads_avg_rating=Decimal("4.60"), goodreads_ratings_count=500_000)
        BookListEntry.objects.create(book_list=book_list, position=3, title="Better Book", author="C", book=better)
        page = self.client.get(reverse("book_list", args=["test-list"]))
        html = page.content
        # originally 3rd, but rated higher: first; the missing book goes last
        self.assertLess(html.index(b"Better Book"), html.index(b"In Catalogue"))
        self.assertLess(html.index(b"In Catalogue"), html.index(b"Missing Book"))
        self.assertContains(page, 'href="https://example.com/list"', html=False)
        self.assertContains(page, "About the list")
        self.assertContains(page, "shown without a link")

    def test_unranked_list_has_no_places(self):
        self._make_list(ranked=False)
        page = self.client.get(reverse("book_list", args=["test-list"]))
        self.assertNotContains(page, "tbr-card__place")
        self.assertContains(page, '<ul class="shelf-grid">', html=False)

    def test_unknown_list_is_404(self):
        self.assertEqual(self.client.get(reverse("book_list", args=["nope"])).status_code, 404)

    def test_search_page_has_a_card_per_list(self):
        cache.clear()
        self._make_list(ranked=True)
        page = self.client.get(reverse("search"))
        self.assertContains(page, reverse("top_100"))
        self.assertContains(page, reverse("book_list", args=["test-list"]))
        self.assertContains(page, "Test List")
        self.assertContains(page, "Sub")


class GenreListTests(TestCase):
    """A Top 100 per genre: list page, the all-genres page and the search page's genre row."""

    def setUp(self):
        cache.clear()
        self.genres = [Genre.objects.create(name=f"Genre {c}", slug=f"genre-{c.lower()}") for c in "ABCDEFG"]
        self.n = 0
        for i, genre in enumerate(self.genres):       # Genre A biggest (7 books), Genre G smallest (1)
            for _ in range(7 - i):
                self.n += 1
                book = Book.objects.create(title=f"Book {self.n}", author=f"Author {self.n}",
                                           image_url="https://example.com/c.jpg",
                                           goodreads_avg_rating=Decimal("4.00") + Decimal(self.n) / 100,
                                           goodreads_ratings_count=100_000)
                BookGenre.objects.create(book=book, genre=genre, tag_count=10)
        self.shared = Book.objects.create(title="Everywhere", author="X", image_url="https://example.com/x.jpg",
                                          goodreads_avg_rating=Decimal("4.90"), goodreads_ratings_count=900_000)
        for genre in self.genres:                     # tops every genre
            BookGenre.objects.create(book=self.shared, genre=genre, tag_count=5)

    def test_genre_page_ranked_like_the_others(self):
        page = self.client.get(reverse("genre_list", args=["genre-c"]))
        self.assertContains(page, "Top 100: Genre C")
        self.assertContains(page, "6 books")                         # 5 of its own + Everywhere
        self.assertContains(page, '<span class="sr-only">Place </span>1</span>', html=False)
        self.assertLess(page.content.index(b"Everywhere"), page.content.index(b"Book 14"))
        self.assertContains(page, reverse("genre_lists"))
        self.assertEqual(self.client.get(reverse("genre_list", args=["nope"])).status_code, 404)

    def test_all_genres_page(self):
        page = self.client.get(reverse("genre_lists"))
        self.assertContains(page, "7 lists")
        for genre in self.genres:
            self.assertContains(page, reverse("genre_list", args=[genre.slug]))

    def test_search_shows_five_biggest_genres_for_visitors(self):
        page = self.client.get(reverse("search"))
        self.assertContains(page, "Top 100 by genre")
        self.assertContains(page, f'href="{reverse("genre_lists")}"')
        shown = [g.slug for g in self.genres if reverse("genre_list", args=[g.slug]).encode() in page.content]
        self.assertEqual(shown, ["genre-a", "genre-b", "genre-c", "genre-d", "genre-e"])

    def test_search_prefers_the_readers_own_genres(self):
        user = get_user_model().objects.create_user("reader", password="pw-12345-long")
        for book in Book.objects.filter(bookgenre__genre__slug="genre-g").exclude(pk=self.shared.pk):
            UserBook.objects.create(user=user, book=book, status=UserBook.Status.READ)
        self.client.force_login(user)
        page = self.client.get(reverse("search"))
        self.assertContains(page, reverse("genre_list", args=["genre-g"]))      # smallest, but theirs
        self.assertNotContains(page, reverse("genre_list", args=["genre-e"]))   # pushed out

    def test_a_book_is_a_front_cover_only_once(self):
        page = self.client.get(reverse("genre_lists"))
        self.assertEqual(page.content.count(b"https://example.com/x.jpg"), 1)


class ExclusiveGenreTests(TestCase):
    """Fantasy and Science Fiction: a book shelved under both is only in the stronger one's list."""

    def setUp(self):
        cache.clear()
        self.fantasy = Genre.objects.create(name="Fantasy", slug="fantasy")
        self.scifi = Genre.objects.create(name="Science Fiction", slug="science-fiction")
        self.adventure = Genre.objects.create(name="Adventure", slug="adventure")

    def mk(self, title, shelvings):
        book = Book.objects.create(title=title, author=title, goodreads_avg_rating=Decimal("4.30"),
                                   goodreads_ratings_count=300_000)
        for genre, count in shelvings.items():
            BookGenre.objects.create(book=book, genre=genre, tag_count=count)
        return book

    def titles(self, genre):
        from .rankings import best_in_genre
        return {b.title for b in best_in_genre(genre)}

    def test_book_goes_to_the_genre_more_readers_chose(self):
        self.mk("Wind", {self.fantasy: 24_071, self.scifi: 394, self.adventure: 500})
        self.mk("Dune", {self.fantasy: 2_860, self.scifi: 21_264})
        self.mk("Tie", {self.fantasy: 100, self.scifi: 100})
        self.assertEqual(self.titles(self.fantasy), {"Wind", "Tie"})
        self.assertEqual(self.titles(self.scifi), {"Dune", "Tie"})
        self.assertEqual(self.titles(self.adventure), {"Wind"})      # other genres are not affected

    def test_comics_only_in_the_comics_list(self):
        comics = Genre.objects.create(name="Graphic Novels & Comics", slug="graphic-novels-comics")
        self.mk("Saga", {comics: 12_000, self.scifi: 3_000, self.fantasy: 2_000})     # a comic (share 1.0)
        self.mk("Hellboy", {comics: 480, self.fantasy: 1_000})                        # still a comic (0.48)
        self.mk("Wimpy Kid", {comics: 250, self.adventure: 1_000})                    # illustrated novel (0.25)
        self.assertEqual(self.titles(comics), {"Saga", "Hellboy"})
        self.assertEqual(self.titles(self.scifi), set())
        self.assertEqual(self.titles(self.fantasy), set())
        self.assertEqual(self.titles(self.adventure), {"Wimpy Kid"})

    def test_childrens_books_only_in_the_children_list(self):
        children = Genre.objects.create(name="Children", slug="children")
        comics = Genre.objects.create(name="Graphic Novels & Comics", slug="graphic-novels-comics")
        self.mk("Narnia", {self.fantasy: 20_836, children: 10_843})          # children's book (0.52)
        self.mk("Potter", {self.fantasy: 53_625, children: 14_286})          # fantasy (0.27)
        self.mk("Charlotte", {children: 15_920, self.adventure: 1_883})      # children's book (1.0)
        self.mk("Picture comic", {comics: 900, children: 1_000})             # both: children wins
        self.mk("Arrival", {comics: 2_000, children: 1_000})                 # children wins even when smaller
        self.mk("Saga", {comics: 12_000, children: 1_000})                   # a comic, not for children (0.08)
        self.mk("Calvin", {comics: 1_060, self.adventure: 518, children: 149})   # children's comic (0.14)
        self.mk("Far Side", {comics: 469, self.adventure: 506, children: 30})    # a comic, not for children (0.06)
        self.mk("Potter 2", {self.fantasy: 1_608, children: 455})              # not a comic: 0.28 is too little
        self.assertEqual(self.titles(children), {"Narnia", "Charlotte", "Picture comic", "Arrival", "Calvin"})
        self.assertEqual(self.titles(self.fantasy), {"Potter", "Potter 2"})
        self.assertEqual(self.titles(self.adventure), set())
        self.assertEqual(self.titles(comics), {"Saga", "Far Side"})


class RecommendTests(TestCase):
    """Recommended for you: books from the genres and decades of what the reader liked."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()       # the rankings and recommendations are cached between tests
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.fantasy = Genre.objects.create(name="Fantasy", slug="fantasy")
        self.crime = Genre.objects.create(name="Crime", slug="crime")
        n = iter(range(1, 1000))

        def book(title, author, genre, year=2005, count=10_000):
            b = Book.objects.create(title=title, author=author, goodreads_work_id=next(n),
                                    original_publication_year=year, goodreads_ratings_count=count)
            BookGenre.objects.create(book=b, genre=genre, tag_count=100)
            return b

        self.liked = [book(f"Liked {i}", f"Author {i}", self.fantasy) for i in range(3)]
        self.fantasy_new = book("Unread fantasy", "Someone", self.fantasy)
        self.crime_new = book("Unread crime", "Other", self.crime)
        self.obscure = book("Obscure fantasy", "Nobody", self.fantasy, count=10)
        self.same_author = [book(f"Saga {i}", "Prolific", self.fantasy) for i in range(4)]

    def like_all(self):
        for b in self.liked:
            UserBook.objects.create(user=self.user, book=b, status=UserBook.Status.READ, favorite=True)

    def test_needs_enough_liked_books(self):
        from .recommend import recommended_for
        UserBook.objects.create(user=self.user, book=self.liked[0], status=UserBook.Status.READ, favorite=True)
        self.assertIsNone(recommended_for(self.user))
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Like or rate at least 3 books")

    def test_matches_taste_and_skips_shelved(self):
        from .recommend import recommended_for
        self.like_all()
        picked = recommended_for(self.user)
        self.assertIn(self.fantasy_new, picked)
        self.assertNotIn(self.crime_new, picked)            # not one of the reader's genres
        self.assertNotIn(self.obscure, picked)              # too few ratings
        for b in self.liked:
            self.assertNotIn(b, picked)                     # already on a shelf
        self.assertEqual(sum(b.author == "Prolific" for b in picked), 2)   # per-author limit

    def test_home_shows_section_and_refreshes(self):
        self.like_all()
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Recommended for you")
        self.assertContains(response, "Unread fantasy")
        # shelving a recommended book drops it out next time, without a new candidate query
        UserBook.objects.create(user=self.user, book=self.fantasy_new, status=UserBook.Status.TO_READ)
        from unittest import mock

        from . import recommend
        with mock.patch.object(recommend, "_candidates", wraps=recommend._candidates) as query:
            self.assertNotContains(self.client.get(reverse("home")), "Unread fantasy")
        query.assert_not_called()

    def test_new_taste_gets_fresh_list(self):
        from .recommend import cached_recommendations
        self.like_all()
        self.assertNotIn(self.crime_new, cached_recommendations(self.user))
        # liking crime books changes the taste (the cache key), so crime gets recommended
        for i in range(4):
            b = Book.objects.create(title=f"Crime {i}", author=f"Crime author {i}", goodreads_work_id=500 + i,
                                    original_publication_year=2005, goodreads_ratings_count=10_000)
            BookGenre.objects.create(book=b, genre=self.crime, tag_count=100)
            UserBook.objects.create(user=self.user, book=b, status=UserBook.Status.READ, favorite=True)
        self.assertIn(self.crime_new, cached_recommendations(self.user))

    def test_cached_matches_uncached(self):
        from .recommend import cached_recommendations, recommended_for
        self.like_all()
        self.assertEqual(cached_recommendations(self.user, 12), recommended_for(self.user, 12))
        self.assertEqual(cached_recommendations(self.user, 12), recommended_for(self.user, 12))   # from the cache

    def test_recommended_list_card_and_page(self):
        self.like_all()
        search = self.client.get(reverse("search"))
        self.assertContains(search, reverse("recommended"))
        self.assertContains(search, "Recommended for you")
        page = self.client.get(reverse("recommended"))
        self.assertContains(page, "Unread fantasy")
        self.assertNotContains(page, "Unread crime")
        self.assertContains(page, 'name="sort"')                 # the list filters

    def test_no_card_without_taste(self):
        self.assertNotContains(self.client.get(reverse("search")), reverse("recommended"))
        self.assertContains(self.client.get(reverse("recommended")), "Like or rate at least 3 books")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("recommended")).status_code, 302)

    def test_discover_link_in_navbar(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, f'<a href="{reverse("search")}">Discover</a>', html=True)


class ListFilterTests(TestCase):
    """Filters on the list pages: genre, publication era, your shelves and sort."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.crime = Genre.objects.create(name="Crime", slug="crime")
        self.poetry = Genre.objects.create(name="Poetry", slug="poetry")
        self.list = BookList.objects.create(slug="mixed", title="Mixed", ranked=False)
        specs = [("Old Crime", "Zed", 1850, self.crime, "3.90"), ("New Crime", "Amy", 2015, self.crime, "4.10"),
                 ("Poems", "Bob", 1950, self.poetry, "4.50")]
        self.books = []
        for i, (title, author, year, genre, rating) in enumerate(specs, start=1):
            b = Book.objects.create(title=title, author=author, goodreads_work_id=i, original_publication_year=year,
                                    goodreads_avg_rating=Decimal(rating), goodreads_ratings_count=1000)
            BookGenre.objects.create(book=b, genre=genre, tag_count=10)
            BookListEntry.objects.create(book_list=self.list, position=i, title=title, author=author, book=b)
            self.books.append(b)
        BookListEntry.objects.create(book_list=self.list, position=4, title="Missing", author="Nobody")
        self.url = reverse("book_list", args=["mixed"])

    def titles(self, **params):
        response = self.client.get(self.url, params)
        return [e["title"] for e in response.context["entries"]], response

    def test_only_present_options_are_offered(self):
        _, response = self.titles()
        self.assertEqual([g.slug for g in response.context["genres"]], ["crime", "poetry"])
        self.assertEqual([v for v, _ in response.context["eras"]], ["2010", "1950", "1800"])
        self.assertContains(response, "Your shelves")
        self.assertNotContains(response, "Reset filters")

    def test_genre_era_and_counts(self):
        titles, response = self.titles(genre="crime")
        self.assertCountEqual(titles, ["Old Crime", "New Crime"])
        self.assertContains(response, "2 of 4 books")
        self.assertContains(response, "Reset filters")
        self.assertEqual(self.titles(era="1950")[0], ["Poems"])
        self.assertEqual(self.titles(genre="crime", era="1950")[0], [])
        self.assertEqual(len(self.titles(genre="nonsense")[0]), 4)      # unknown values are ignored

    def test_shelf_filter(self):
        UserBook.objects.create(user=self.user, book=self.books[0], status=UserBook.Status.READ)
        self.assertEqual(self.titles(shelf="read")[0], ["Old Crime"])
        self.assertCountEqual(self.titles(shelf="none")[0], ["New Crime", "Poems", "Missing"])
        self.client.logout()
        _, response = self.titles(shelf="read")
        self.assertEqual(len(response.context["entries"]), 4)            # no shelf filter when logged out
        self.assertNotContains(response, "Your shelves")

    def test_sorts_keep_missing_books_last(self):
        self.assertEqual(self.titles(sort="-rating")[0], ["Poems", "New Crime", "Old Crime", "Missing"])
        self.assertEqual(self.titles(sort="year")[0], ["Old Crime", "Poems", "New Crime", "Missing"])
        self.assertEqual(self.titles(sort="author")[0], ["New Crime", "Poems", "Missing", "Old Crime"])

    def test_ranked_list_keeps_places_when_filtered(self):
        self.list.ranked = True
        self.list.save()
        full = {e["title"]: e["position"] for e in self.client.get(self.url).context["entries"]}
        filtered = self.client.get(self.url, {"genre": "poetry"}).context["entries"]
        self.assertEqual([(e["title"], e["position"]) for e in filtered], [("Poems", full["Poems"])])

    def test_every_list_page_has_filters(self):
        Genre.objects.filter(pk=self.crime.pk).update(slug="crime")
        # (Recommended too, once the reader has liked enough books: see RecommendTests)
        for url in (reverse("top_100"), reverse("genre_list", args=["crime"]), self.url):
            self.assertContains(self.client.get(url), 'name="sort"', msg_prefix=url)


class SearchTests(TestCase):
    """Search (search.py): accents, word starts, series, typo fixes and the suggestions."""

    def setUp(self):
        from . import search
        search._vocab.clear()           # the typo dictionary is kept in memory between requests
        stormlight = Series.objects.create(name="The Stormlight Archive")
        self.kings = Book.objects.create(title="The Way of Kings", author="Brandon Sanderson",
                                         series=stormlight, series_position="1", goodreads_ratings_count=500_000)
        self.solitude = Book.objects.create(title="One Hundred Years of Solitude", author="Gabriel García Márquez",
                                            goodreads_ratings_count=800_000, original_publication_year=1967)
        self.hp = Book.objects.create(title="Harry Potter and the Sorcerer's Stone", author="J.K. Rowling",
                                      goodreads_ratings_count=900_000)
        self.chobits = Book.objects.create(title="Chobits, Vol. 1", author="CLAMP", goodreads_ratings_count=5_000)
        self.hobbit = Book.objects.create(title="The Hobbit", author="J.R.R. Tolkien", goodreads_ratings_count=700_000)

    def results(self, q, **extra):
        response = self.client.get(reverse("search"), {"q": q, **extra})
        return [b.title for b in response.context["page"].object_list], response

    def test_search_text_is_filled_on_save(self):
        self.assertEqual(self.solitude.search_text, " one hundred years of solitude gabriel garcia marquez")
        self.assertIn("stormlight archive", self.kings.search_text)

    def test_accents_dont_matter(self):
        self.assertEqual(self.results("marquez")[0], ["One Hundred Years of Solitude"])
        self.assertEqual(self.results("GARCÍA Márquez")[0], ["One Hundred Years of Solitude"])

    def test_series_and_partial_words(self):
        self.assertEqual(self.results("stormlight")[0], ["The Way of Kings"])
        self.assertEqual(self.results("harr pott")[0], ["Harry Potter and the Sorcerer's Stone"])

    def test_words_match_from_their_start(self):
        # "hobit" is inside "chobits" but starts no word: it's a typo of "hobbit"
        titles, response = self.results("hobit")
        self.assertEqual(titles, ["The Hobbit"])
        self.assertContains(response, "Showing results for <strong>hobbit</strong>")
        self.assertContains(response, "exact=1")

    def test_typos_are_fixed_only_when_nothing_matches(self):
        self.assertEqual(self.results("hary poter")[0], ["Harry Potter and the Sorcerer's Stone"])
        self.assertEqual(self.results("sandersen")[0], ["The Way of Kings"])
        _, response = self.results("harry")
        self.assertIsNone(response.context["corrected"])
        titles, response = self.results("hary poter", exact="1")        # "Search instead for ..."
        self.assertEqual(titles, [])
        self.assertContains(response, "Allow spelling fixes")

    def test_isbn_search_still_works(self):
        Book.objects.filter(pk=self.hobbit.pk).update(isbn13="9780547928227")
        self.assertEqual(self.results("978-0-547-92822-7")[0], ["The Hobbit"])

    def test_suggestions(self):
        data = self.client.get(reverse("search_suggest"), {"q": "stormlight"}).json()
        self.assertEqual([s["name"] for s in data["series"]], ["The Stormlight Archive"])
        self.assertEqual(data["books"][0]["title"], "The Way of Kings")
        self.assertEqual(data["books"][0]["series"], "The Stormlight Archive #1")
        data = self.client.get(reverse("search_suggest"), {"q": "tolkein"}).json()
        self.assertEqual(data["corrected"], "tolkien")
        self.assertEqual(data["books"][0]["title"], "The Hobbit")
        self.assertEqual(self.client.get(reverse("search_suggest"), {"q": "a"}).json()["books"], [])

    def test_renaming_a_series_updates_its_books(self):
        series = self.kings.series
        series.name = "Roshar Cycle"
        series.save()
        self.assertEqual(self.results("roshar")[0], ["The Way of Kings"])

    def test_title_links_back_to_the_empty_search_page(self):
        _, response = self.results("hobbit")
        self.assertContains(response, f'<a class="search-hero__home" href="{reverse("search")}">Search</a>', html=True)


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class AddBookTests(TestCase):
    """Add a missing book: checked, then saved as a BookRequest for admins."""

    def setUp(self):
        self.user = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.client.force_login(self.user)
        self.url = reverse("add_book")

    def image(self, fmt="PNG", size=(20, 30), name="cover.png"):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buffer = BytesIO()
        Image.new("RGB", size, "red").save(buffer, fmt)
        return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")

    def test_needs_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_title_comes_from_the_search(self):
        response = self.client.get(self.url, {"title": "The Old Man"})
        self.assertContains(response, 'value="The Old Man"')
        search = self.client.get(reverse("search"), {"q": "nothing like this"})
        self.assertContains(search, f'{self.url}?title=nothing%20like%20this')

    def test_valid_request_is_saved_for_admins(self):
        from PIL import Image
        from .models import BookRequest
        books = Book.objects.count()
        response = self.client.post(self.url, {"title": " The  Old Man ", "author": "Ernest Hemingway ,Someone",
                                               "series": "Sea", "series_number": "2", "isbn": "978-0-684-80122-3",
                                               "cover": self.image(size=(1200, 1800))})
        self.assertRedirects(response, f"{self.url}?sent=1")
        self.assertEqual(Book.objects.count(), books)              # it joins the catalog only once approved
        self.assertContains(self.client.get(response.url), "An admin will check it")
        req = BookRequest.objects.get()
        self.assertEqual((req.user, req.title, req.author, req.series, req.series_number, req.isbn),
                         (self.user, "The Old Man", "Ernest Hemingway, Someone", "Sea", 2, "9780684801223"))
        # the cover was redrawn: a WebP under a random name, shrunk to fit 600 x 900
        self.assertRegex(req.cover.name, r"^book-requests/[0-9a-f]{32}\.webp$")
        with Image.open(req.cover.path) as cover:
            self.assertEqual((cover.format, cover.size), ("WEBP", (600, 900)))
        # deleting the account deletes the request and its cover file
        path = req.cover.path
        self.user.delete()
        self.assertFalse(BookRequest.objects.exists())
        self.assertFalse(os.path.exists(path))

    def test_without_cover(self):
        from .models import BookRequest
        self.client.post(self.url, {"title": "T", "author": "A"})
        self.assertFalse(BookRequest.objects.get().cover)

    def test_daily_limit(self):
        from .models import BookRequest
        from .views import REPORTS_PER_DAY
        for i in range(REPORTS_PER_DAY):
            BookRequest.objects.create(user=self.user, title=f"T{i}", author="A")
        response = self.client.post(self.url, {"title": "One more", "author": "A"})
        self.assertContains(response, "a lot of books today")
        self.assertEqual(BookRequest.objects.count(), REPORTS_PER_DAY)

    def test_checks(self):
        response = self.client.post(self.url, {"title": "", "author": "", "series_number": "2", "isbn": "12345"})
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(set(form.errors), {"title", "author", "series", "isbn"})
        self.assertContains(response, 'aria-invalid="true"')

    def test_cover_must_be_a_small_jpg_or_png(self):
        response = self.client.post(self.url, {"title": "T", "author": "A",
                                               "cover": self.image("GIF", name="cover.gif")})
        self.assertIn("cover", response.context["form"].errors)
        # random pixels don't compress, so this PNG is about 2.9 MB
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buffer = BytesIO()
        Image.frombytes("RGB", (1000, 960), os.urandom(1000 * 960 * 3)).save(buffer, "PNG")
        big = SimpleUploadedFile("big.png", buffer.getvalue(), content_type="image/png")
        response = self.client.post(self.url, {"title": "T", "author": "A", "cover": big})
        self.assertIn("over 2 MB", str(response.context["form"].errors))


class StaffPagesTests(TestCase):
    """Community and Feedback (admin): only admins (is_staff) see the links and can open the pages."""

    def setUp(self):
        self.admin = User.objects.create_user("boss", "boss@example.com", "s3cret-pass-123", is_staff=True)
        self.reader = User.objects.create_user("reader", "reader@example.com", "s3cret-pass-123")
        self.pages = [reverse("staff_community"), reverse("staff_feedback")]

    def test_admin_sees_links_and_pages(self):
        self.client.force_login(self.admin)
        home = self.client.get(reverse("home"))
        for url in self.pages:
            self.assertContains(home, f'href="{url}"')
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(self.pages[0]), '<h1 class="community__title">Community</h1>', html=True)

    def test_reader_gets_404_and_no_links(self):
        self.client.force_login(self.reader)
        home = self.client.get(reverse("home"))
        for url in self.pages:
            self.assertNotContains(home, url)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_logged_out_gets_404(self):
        for url in self.pages:
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_feedback_sections_are_separate_pages(self):
        from .models import BookRequest
        Report.objects.create(user=self.reader, kind="bug", message="Button broken", page_url="https://booklog.sk/book/1/")
        Report.objects.create(user=self.reader, kind="idea", message="Dark mode please")
        Report.objects.create(user=self.reader, kind="other", message="Just saying hi")
        BookRequest.objects.create(user=self.reader, title="Lost Novel", author="Someone", isbn="9780684801223")
        self.client.force_login(self.admin)
        everything = ["Button broken", "Dark mode please", "Lost Novel", "Just saying hi"]
        for key, shown in zip(["bugs", "ideas", "missing-books", "other"], everything):
            page = self.client.get(reverse("staff_feedback_section", args=[key]))
            self.assertContains(page, shown)
            for other in everything:
                if other != shown:
                    self.assertNotContains(page, other)                  # only its own section
            self.assertContains(page, f'href="{reverse("staff_feedback_section", args=[key])}" aria-current="page"')
        # /staff/feedback/ opens Bugs; the tabs show every section's count
        page = self.client.get(reverse("staff_feedback"))
        self.assertContains(page, "Button broken")
        self.assertEqual([s["count"] for s in page.context["sections"]], [1, 1, 1, 1])
        missing = self.client.get(reverse("staff_feedback_section", args=["missing-books"]))
        self.assertContains(missing, "ISBN 9780684801223")
        self.assertContains(missing, reverse("admin:books_bookrequest_change", args=[BookRequest.objects.get().pk]))
        self.assertContains(self.client.get(reverse("staff_feedback_section", args=["bugs"])), "https://booklog.sk/book/1/")
        self.assertEqual(self.client.get("/staff/feedback/nope/").status_code, 404)
        # readers can't open a section either
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse("staff_feedback_section", args=["ideas"])).status_code, 404)

    def test_sent_from_the_forms_lands_here(self):
        self.client.force_login(self.reader)
        self.client.post(reverse("feedback"), {"kind": "idea", "message": "More lists"})
        self.client.post(reverse("add_book"), {"title": "Missing One", "author": "Writer"})
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("staff_feedback_section", args=["ideas"])), "More lists")
        self.assertContains(self.client.get(reverse("staff_feedback_section", args=["missing-books"])), "Missing One")

    def test_public_feedback_form_still_works(self):
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(reverse("feedback")), "Send report")


class CommunityStatsTests(TestCase):
    """The admin Community page: numbers about all readers together (books/community.py)."""

    def setUp(self):
        self.admin = User.objects.create_user("boss", "boss@example.com", "s3cret-pass-123", is_staff=True)
        self.readers = [User.objects.create_user(f"r{i}", f"r{i}@example.com", "s3cret-pass-123") for i in range(4)]
        self.today = timezone.localdate()

    def shelve(self, user, book, status="read", rating=None, **extra):
        return UserBook.objects.create(user=user, book=book, status=status,
                                       rating=Decimal(str(rating)) if rating is not None else None, **extra)

    def test_page_renders_with_stats(self):
        book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.shelve(self.readers[0], book, rating=4.5, date_started=self.today, date_finished=self.today,
                    pages=412, review_text="Great")
        self.shelve(self.readers[1], book, status="to_read")
        self.client.force_login(self.admin)
        page = self.client.get(reverse("staff_community"))
        self.assertEqual(page.status_code, 200)
        tiles = page.context["stats"]["tiles"]
        self.assertEqual(tiles["readers"], 5)              # 4 readers + the admin
        self.assertEqual(tiles["shelved"], 2)
        self.assertEqual((tiles["ratings"], tiles["reviews"]), (1, 1))
        self.assertEqual(tiles["finish_rate"], 100)        # the only started book was finished
        self.assertEqual(tiles["days_median"], 1)          # started and finished the same day = 1 day
        self.assertEqual(tiles["pages_average"], 412)
        self.assertEqual(tiles["want_median"], "0.5")      # 2 shelvers: 0 and 1 on the want list
        self.assertContains(page, "Dune")
        self.assertEqual(page.context["stats"]["spread"][8]["count"], 1)   # the 4½ bar

    def test_unknown_range_falls_back_to_all(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("staff_community") + "?range=nope").context["stats"]["scope"], "all")
        self.assertEqual(self.client.get(reverse("staff_community") + "?range=year").context["stats"]["scope"], "year")

    def test_best_books_need_three_ratings_and_are_weighted(self):
        from .community import community_stats
        two_fives = Book.objects.create(title="Two fives", author="A")
        solid = Book.objects.create(title="Solid", author="B")
        for user in self.readers[:2]:
            self.shelve(user, two_fives, rating=5)
        for user, r in zip(self.readers, [4.5, 4.5, 4, 4.5]):
            self.shelve(user, solid, rating=r)
        best = community_stats("all")["best"]
        self.assertEqual([row["book"] for row in best], [solid])   # 2 ratings are not enough
        self.assertEqual(best[0]["ratings"], 4)
        # site average = 27.5 / 6 = 4.583; (4 * 4.375 + 3 * 4.583) / 7 = 4.46
        self.assertEqual(best[0]["score"], "4.46")

    def test_most_wanted_counts_readers(self):
        from .community import community_stats
        popular = Book.objects.create(title="Popular", author="A")
        other = Book.objects.create(title="Other", author="B")
        for user in self.readers[:3]:
            self.shelve(user, popular, status="to_read")
        self.shelve(self.readers[0], other, status="to_read")
        wanted = community_stats("all")["wanted"]
        self.assertEqual([(w["book"], w["readers"]) for w in wanted], [(popular, 3), (other, 1)])

    def test_finished_chart_per_reader_is_a_median(self):
        from .community import community_stats
        for i, user in enumerate(self.readers[:3]):
            for n in range(i + 1):                 # readers finish 1, 2 and 3 books this month
                self.shelve(user, Book.objects.create(title=f"B{i}{n}", author="A"), date_finished=self.today)
        month = community_stats("all")["finished"]["month"]
        this = month["total"][self.today.month - 1]
        self.assertEqual(this["value"], 6)
        self.assertEqual(month["reader"][self.today.month - 1]["text"], "2")

    def test_empty_site_still_renders(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("staff_community") + "?range=month")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["stats"]["best"], [])

    def test_growth_chart_has_a_scale_and_hover_numbers(self):
        from .community import community_stats, nice_scale
        self.assertEqual(nice_scale(48), (20, 60))
        self.assertEqual(nice_scale(396), (100, 400))
        self.assertEqual(nice_scale(3), (1, 3))
        self.assertEqual(nice_scale(0), (1, 1))
        readers = community_stats("all")["growth"]["series"]["readers"]
        self.assertEqual([t["value"] for t in readers["ticks"]], [0, 2, 4, 6])   # 5 accounts
        self.assertEqual(readers["dots"][-1]["value"], 5)
        self.client.force_login(self.admin)
        page = self.client.get(reverse("staff_community"))
        self.assertContains(page, '<span class="line__tip"><strong>5</strong> readers', html=False)


class AuthorAndSeriesPageTests(TestCase):
    """Search finds authors and series; each has its own page with all its books."""

    def setUp(self):
        from .models import Series
        from .search import _vocab
        _vocab.clear()                       # the author and series lists are kept in memory
        self.saga = Series.objects.create(name="Earthsea Cycle")
        self.second = Book.objects.create(title="The Tombs of Atuan", author="Ursula K. Le Guin",
                                          series=self.saga, series_position="2", goodreads_ratings_count=50)
        self.first = Book.objects.create(title="A Wizard of Earthsea", author="Ursula K. Le Guin",
                                         series=self.saga, series_position="1", goodreads_ratings_count=90)
        self.other = Book.objects.create(title="The Dispossessed", author="Ursula K. Le Guin", goodreads_ratings_count=70)
        Book.objects.create(title="Dune", author="Frank Herbert")

    def tearDown(self):
        from .search import _vocab
        _vocab.clear()

    def test_author_page_lists_their_books_most_read_first(self):
        page = self.client.get(reverse("author", args=["Ursula K. Le Guin"]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(list(page.context["page"].object_list), [self.first, self.other, self.second])
        self.assertContains(page, "Author · 3 books")
        self.assertNotContains(page, "Dune")
        self.assertContains(page, "Earthsea Cycle #1")          # series shown on the card
        self.assertEqual(self.client.get(reverse("author", args=["Nobody"])).status_code, 404)

    def test_author_name_with_a_slash(self):
        Book.objects.create(title="Two names", author="Misty Paquette / Misty Provencher")
        url = reverse("author", args=["Misty Paquette / Misty Provencher"])
        self.assertContains(self.client.get(url), "Two names")

    def test_series_page_is_in_reading_order(self):
        page = self.client.get(reverse("series", args=[self.saga.pk]))
        self.assertEqual(page.context["books"], [self.first, self.second])
        self.assertContains(page, "Book 1")
        self.assertContains(page, reverse("author", args=["Ursula K. Le Guin"]))
        self.assertEqual(self.client.get(reverse("series", args=[9999])).status_code, 404)

    def test_search_shows_author_and_series_cards(self):
        page = self.client.get(reverse("search"), {"q": "le guin"})
        self.assertEqual([m["kind"] for m in page.context["matches"]], ["author"])
        self.assertContains(page, f'href="{reverse("author", args=["Ursula K. Le Guin"])}"')
        page = self.client.get(reverse("search"), {"q": "earthsea"})
        self.assertContains(page, f'href="{reverse("series", args=[self.saga.pk])}"')

    def test_suggestions_link_to_the_pages(self):
        data = self.client.get(reverse("search_suggest"), {"q": "ursula"}).json()
        self.assertEqual(data["authors"], [{"kind": "author", "name": "Ursula K. Le Guin", "books": 3,
                                            "url": reverse("author", args=["Ursula K. Le Guin"])}])
        data = self.client.get(reverse("search_suggest"), {"q": "earthsea"}).json()
        self.assertEqual(data["series"][0]["url"], reverse("series", args=[self.saga.pk]))

    def test_book_page_links_author_and_series(self):
        page = self.client.get(reverse("book", args=[self.first.pk]))
        self.assertContains(page, f'href="{reverse("author", args=["Ursula K. Le Guin"])}"')
        self.assertContains(page, f'href="{reverse("series", args=[self.saga.pk])}"')


class MyListsTests(TestCase):
    """Lists -> Other: the reader's own lists."""

    def setUp(self):
        self.user = User.objects.create_user("ann", "ann@example.com", "s3cret-pass-123")
        self.other = User.objects.create_user("bob", "bob@example.com", "s3cret-pass-123")
        self.books = [Book.objects.create(title=f"Title {i}", author="A", image_url=f"https://example.com/{i}.jpg")
                      for i in range(5)]
        self.client.force_login(self.user)

    def make(self, name="Summer", books=(), user=None):
        from .models import CustomList, CustomListItem
        one = CustomList.objects.create(user=user or self.user, name=name)
        for i, b in enumerate(books, start=1):
            CustomListItem.objects.create(custom_list=one, book=b, position=i)
        return one

    def titles(self, one):
        return [item.book.title for item in one.items.select_related("book")]

    def test_nav_and_switch(self):
        page = self.client.get(reverse("finished"))
        for name, label in [("to_be_read", "Want"), ("liked", "Liked"), ("my_lists", "Lists")]:      # desktop nav
            self.assertContains(page, f'<li><a href="{reverse(name)}">{label}</a></li>', html=True)
        self.assertContains(page, f'<a href="{reverse("finished")}" aria-current="page">Finished</a>', html=True)
        self.assertContains(page, f'<a href="{reverse("my_lists")}">Other</a>', html=True)           # phone switch
        page = self.client.get(reverse("new_my_list"))
        self.assertContains(page, f'<li><a href="{reverse("my_lists")}" aria-current="page">Lists</a></li>', html=True)

    def test_create_keeps_order_and_ignores_repeats_and_junk(self):
        from .models import CustomList
        a, b = self.books[3], self.books[1]
        response = self.client.post(reverse("new_my_list"), {
            "name": "  For   the summer ", "books": [a.pk, b.pk, a.pk, "x", "999999", "9" * 40, "²"]})
        one = CustomList.objects.get()
        self.assertRedirects(response, reverse("my_list", args=[one.pk]))
        self.assertEqual((one.name, one.user), ("For the summer", self.user))
        self.assertEqual(self.titles(one), ["Title 3", "Title 1"])

    def test_name_is_needed_and_unique_per_reader(self):
        from .models import CustomList
        self.make("Summer", user=self.other)
        page = self.client.post(reverse("new_my_list"), {"name": " ", "books": [self.books[0].pk]})
        self.assertContains(page, "Give your list a name.")
        self.assertContains(page, f'name="books" value="{self.books[0].pk}"')     # picked books aren't lost
        self.client.post(reverse("new_my_list"), {"name": "Summer"})              # someone else's name is fine
        self.assertEqual(self.user.custom_lists.count(), 1)
        self.assertContains(self.client.post(reverse("new_my_list"), {"name": "SUMMER"}), "already have a list")
        self.assertEqual(CustomList.objects.count(), 2)

    def test_edit_changes_name_and_books(self):
        one = self.make(books=self.books[:3])
        self.assertContains(self.client.get(reverse("edit_my_list", args=[one.pk])), 'name="books"', count=3)
        self.client.post(reverse("edit_my_list", args=[one.pk]),
                         {"name": "Summer", "books": [self.books[2].pk, self.books[4].pk]})
        self.assertEqual(self.titles(one), ["Title 2", "Title 4"])

    def test_limits(self):
        from .models import CustomList
        from unittest import mock
        with mock.patch.object(CustomList, "MAX_BOOKS", 2), mock.patch.object(CustomList, "MAX_PER_READER", 1):
            page = self.client.post(reverse("new_my_list"), {"name": "Big", "books": [b.pk for b in self.books]})
            self.assertContains(page, "up to 2 books")
            one = self.make()
            self.assertContains(self.client.post(reverse("new_my_list"), {"name": "Second"}), "up to 1 lists")
            self.client.post(reverse("edit_my_list", args=[one.pk]), {"name": "Renamed"})    # editing still works
        self.assertEqual([x.name for x in self.user.custom_lists.all()], ["Renamed"])

    def test_overview_shows_only_my_lists_with_three_covers(self):
        self.make("Mine", self.books)
        self.make("Empty")
        self.make("Secret", self.books, user=self.other)
        page = self.client.get(reverse("my_lists"))
        self.assertContains(page, reverse("new_my_list"))
        self.assertNotContains(page, "Secret")
        cards = {c["title"]: c for c in page.context["cards"]}
        self.assertEqual([b.title for b in cards["Mine"]["covers"]], ["Title 0", "Title 1", "Title 2"])
        self.assertEqual((cards["Mine"]["subtitle"], cards["Empty"]["subtitle"]), ("5 books", "0 books"))

    def test_someone_elses_list_is_a_404(self):
        from .models import CustomList
        theirs = self.make(user=self.other)
        for name in ("my_list", "edit_my_list"):
            self.assertEqual(self.client.get(reverse(name, args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("edit_my_list", args=[theirs.pk]), {"name": "Hacked"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("delete_my_list", args=[theirs.pk])).status_code, 404)
        self.assertTrue(CustomList.objects.filter(pk=theirs.pk, name="Summer").exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("my_lists")).status_code, 302)

    def test_delete_needs_post_and_keeps_shelves(self):
        UserBook.objects.create(user=self.user, book=self.books[0], status="read")
        one = self.make(books=self.books[:1])
        self.assertEqual(self.client.get(reverse("delete_my_list", args=[one.pk])).status_code, 405)
        self.assertRedirects(self.client.post(reverse("delete_my_list", args=[one.pk])), reverse("my_lists"))
        self.assertEqual((self.user.custom_lists.count(), self.user.user_books.count()), (0, 1))

    def test_builder_offers_shelves_and_own_lists_with_books(self):
        UserBook.objects.create(user=self.user, book=self.books[0], status="read", favorite=True)
        UserBook.objects.create(user=self.other, book=self.books[1], status="to_read")
        one, two = self.make("One", self.books[:2]), self.make("Two", self.books[:3])
        self.make("Empty")
        self.make("Secret", self.books, user=self.other)
        sources = self.client.get(reverse("edit_my_list", args=[one.pk])).context["sources"]
        self.assertEqual([(s["value"], s["n"]) for s in sources["shelves"]], [("finished", 1), ("liked", 1)])
        self.assertEqual(sources["own"], [{"value": two.pk, "label": "Two", "n": 3}])     # not itself, not empty

    def test_list_source_gives_only_my_books(self):
        for book, status, liked in [(self.books[0], "read", True), (self.books[1], "to_read", False),
                                    (self.books[2], "reading", False)]:
            UserBook.objects.create(user=self.user, book=book, status=status, favorite=liked)
        UserBook.objects.create(user=self.other, book=self.books[3], status="read", favorite=True)
        mine, theirs = self.make("One", [self.books[4], self.books[0]]), self.make(user=self.other)
        def titles(value):
            response = self.client.get(reverse("list_source"), {"from": value})
            return [b["title"] for b in response.json()["books"]] if response.status_code == 200 else response.status_code
        self.assertEqual([titles(v) for v in ("to_read", "reading", "finished", "liked", mine.pk)],
                         [["Title 1"], ["Title 2"], ["Title 0"], ["Title 0"], ["Title 4", "Title 0"]])
        self.assertEqual([titles(v) for v in (theirs.pk, "", "nope", "9" * 40)], [404] * 4)
        self.client.logout()
        self.assertEqual(titles("liked"), 302)


class ReviewLikeTests(TestCase):
    def setUp(self):
        self.ann, self.bob, self.eve = [User.objects.create_user(n, f"{n}@example.com", "s3cret-pass-123")
                                        for n in ("ann", "bob", "eve")]
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.review = UserBook.objects.create(user=self.bob, book=self.book, status="read", review_text="Great")
        self.url = reverse("like_review", args=[self.review.pk])
        self.client.force_login(self.ann)

    def like(self, on="true"):
        return self.client.post(self.url, {"on": on}, headers={"x-requested-with": "XMLHttpRequest"})

    def test_like_twice_counts_once_and_unlike(self):
        changed = self.review.updated_at
        self.assertEqual(self.like().json(), {"ok": True, "liked": True, "likes": 1})
        self.assertEqual(self.like().json()["likes"], 1)
        self.client.force_login(self.eve)
        self.assertEqual(self.like().json()["likes"], 2)
        self.assertEqual(self.like("false").json(), {"ok": True, "liked": False, "likes": 1})
        self.assertEqual(self.like("false").json()["likes"], 1)
        self.review.refresh_from_db()
        self.assertEqual(self.review.updated_at, changed)          # the review's date stays

    def test_book_page_shows_likes(self):
        page_url = reverse("book", args=[self.book.pk])
        self.assertContains(self.client.get(page_url), "0 likes")
        self.like()
        page = self.client.get(page_url)
        self.assertContains(page, "1 like<")
        self.assertTrue(page.context["reviews"][0].liked)
        self.client.force_login(self.eve)
        self.assertFalse(self.client.get(page_url).context["reviews"][0].liked)
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(page_url), "Your review · 1 like<")
        self.client.logout()
        page = self.client.get(page_url)
        self.assertContains(page, "Log in to like this review")
        self.assertNotContains(page, self.url)

    def test_what_cannot_be_liked(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post(self.url, {"on": "true"}).status_code, 302)
        self.client.force_login(self.bob)
        self.assertEqual(self.like().status_code, 400)             # your own
        self.client.force_login(self.ann)
        empty = UserBook.objects.create(user=self.eve, book=self.book, status="read")
        self.assertEqual(self.client.post(reverse("like_review", args=[empty.pk]), {"on": "true"}).status_code, 404)
        self.assertEqual(self.ann.review_likes.count(), 0)

    def test_likes_stay_on_edit_and_go_with_the_review(self):
        self.like()
        self.review.review_text = "Great!"
        self.review.save()
        self.assertEqual(self.review.review_likes.count(), 1)
        self.review.review_text = None
        self.review.save()
        self.assertEqual(self.review.review_likes.count(), 0)

    def test_works_without_javascript(self):
        all_reviews = reverse("book_reviews", args=[self.book.pk]) + f"#review-{self.review.pk}"
        for sent, goes_to in [("", all_reviews), ("https://evil.example/", all_reviews),
                              (f"/book/{self.book.pk}/#review-{self.review.pk}", f"/book/{self.book.pk}/#review-{self.review.pk}")]:
            response = self.client.post(self.url, {"on": "true", "next": sent})
            self.assertRedirects(response, goes_to, fetch_redirect_response=False)


class AllReviewsTests(TestCase):
    """A book page shows three reviews and "Show more"; the rest are on their own page."""

    def setUp(self):
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.page_url, self.all_url = reverse("book", args=[self.book.pk]), reverse("book_reviews", args=[self.book.pk])

    def add(self, n, text=None):
        user = User.objects.create_user(f"r{n}", f"r{n}@example.com", "s3cret-pass-123")
        return UserBook.objects.create(user=user, book=self.book, status="read", review_text=text or f"Review number {n}.")

    def test_three_reviews_then_show_more(self):
        made = [self.add(n) for n in range(3)]
        page = self.client.get(self.page_url)
        self.assertEqual(page.context["reviews"], made[::-1])
        self.assertNotContains(page, "Show more")
        made += [self.add(3), self.add(4)]
        page = self.client.get(self.page_url)
        self.assertEqual((page.context["reviews"], page.context["peek"]), (made[:1:-1], made[1]))
        self.assertContains(page, f'href="{self.all_url}"')
        self.assertNotContains(page, "Review number 0.")

    def test_your_own_review_is_on_top(self):
        made = [self.add(n) for n in range(4)]
        UserBook.objects.filter(pk=made[2].pk).update(review_featured=True)
        self.client.force_login(made[0].user)
        page = self.client.get(self.page_url)
        self.assertEqual((page.context["reviews"], page.context["peek"]), ([made[0], made[2], made[3]], made[1]))
        page = self.client.get(self.all_url)
        self.assertEqual(list(page.context["page"])[0], made[0])
        self.assertContains(page, "Your review · 0 likes")
        self.assertNotContains(page, reverse("like_review", args=[made[0].pk]))       # no heart on your own
        self.assertContains(page, reverse("like_review", args=[made[1].pk]))

    def test_long_reviews_are_short_on_the_book_page_only(self):
        self.add(0, "word " * 100 + "the very end")
        self.add(1, "a\nb\nc\nd\ne\nf")
        page = self.client.get(self.page_url)
        self.assertContains(page, "Read more", count=2)
        self.assertNotContains(page, "the very end")
        page = self.client.get(self.all_url)
        self.assertContains(page, "the very end")
        self.assertNotContains(page, "Read more")

    def test_pages_and_missing_books(self):
        from . import views
        from unittest import mock
        self.assertContains(self.client.get(self.all_url), "No reviews yet")
        [self.add(n) for n in range(3)]
        with mock.patch.object(views, "REVIEWS_PER_PAGE", 2):
            self.assertContains(self.client.get(self.all_url + "?page=2"), "Review number 0.")
        self.assertEqual(self.client.get(reverse("book_reviews", args=[99999])).status_code, 404)


class ReviewOrderTests(TestCase):
    """The most relevant review is on top (review_rank.py)."""

    def setUp(self):
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.n = 0

    def add(self, length=10, status="to_read", rating=None, days=0, books=1, **more):
        """A review by a new reader who has `books` books, written `days` ago."""
        self.n += 1
        user = User.objects.create_user(f"r{self.n}", f"r{self.n}@example.com", "s3cret-pass-123")
        for i in range(books - 1):
            UserBook.objects.create(user=user, book=Book.objects.create(title=f"B{self.n}-{i}", author="A"), status="to_read")
        return UserBook.objects.create(user=user, book=self.book, status=status, rating=rating, review_text="x" * length,
                                       reviewed_at=timezone.now() - timedelta(days=days), **more)

    def ranked(self):
        return list(self.client.get(reverse("book_reviews", args=[self.book.pk])).context["page"])

    def score(self, **kw):
        entry = self.add(**kw)
        return next(r.score for r in self.ranked() if r.pk == entry.pk)

    def test_points(self):
        for expected, kw in [
            (0, {}), (3, {"status": "read"}), (0, {"status": "reading"}), (1, {"rating": 1}),
            (0, {"length": 39}), (1, {"length": 40}), (1, {"length": 149}), (2, {"length": 150}),
            (2, {"length": 299}), (3, {"length": 300}), (3, {"length": 3000}),
            (0, {"books": 4}), (1, {"books": 5}),
            (0, {"days": 360}), (-1, {"days": 370}), (-3, {"days": 3 * 366}),
            (8, {"status": "read", "rating": 5, "length": 300, "books": 6}),
        ]:
            with self.subTest(kw):
                self.assertEqual(self.score(**kw), expected)

    def test_a_year_is_full_on_its_day(self):
        from unittest import mock
        entry = self.add()
        UserBook.objects.filter(pk=entry.pk).update(reviewed_at=timezone.make_aware(datetime(2024, 6, 15, 12)))
        for today, expected in [(date(2025, 6, 14), 0), (date(2025, 6, 15), -1), (date(2026, 1, 1), -1), (date(2026, 7, 1), -2)]:
            with mock.patch("books.review_rank.timezone.localdate", return_value=today):
                self.assertEqual(self.ranked()[0].score, expected, today)

    def test_order_on_both_pages(self):
        old, new = self.add(days=20), self.add(days=2)
        best = self.add(days=50, status="read", length=300)
        pinned = self.add(days=800, review_featured=True)
        expected = [pinned, best, new, old]
        self.assertEqual(self.ranked(), expected)
        page = self.client.get(reverse("book", args=[self.book.pk]))
        self.assertEqual(page.context["reviews"] + [page.context["peek"]], expected)
        self.assertContains(page, "Pinned ·", count=1)

    def test_only_a_changed_text_gets_a_new_date(self):
        entry = self.add(days=400, review_featured=True)
        entry.review_text = "a\nb"
        entry.save()
        UserBook.objects.filter(pk=entry.pk).update(reviewed_at=timezone.now() - timedelta(days=400))
        entry.refresh_from_db()
        written = entry.reviewed_at
        self.client.force_login(entry.user)
        url = reverse("book", args=[self.book.pk])
        self.client.post(url, {"status": "read", "rating": "4", "review_text": "a\r\nb"})        # same text, new rating
        entry.refresh_from_db()
        self.assertEqual((entry.rating, entry.reviewed_at), (4, written))
        entry.review_text = "Better words"
        entry.save(update_fields=["review_text"])
        entry.refresh_from_db()
        self.assertGreater(entry.reviewed_at, written)
        self.assertTrue(entry.review_featured)
        entry.review_text = ""
        entry.save(update_fields=["review_text"])
        entry.refresh_from_db()
        self.assertEqual((entry.reviewed_at, entry.review_featured), (None, False))

    def test_admin_pins_and_unpins(self):
        review = self.add()
        empty = self.add(length=0)
        self.client.force_login(User.objects.create_superuser("boss", "boss@example.com", "s3cret-pass-123"))
        url = reverse("admin:books_userbook_changelist")
        self.assertEqual(self.client.get(url).status_code, 200)
        for action, expected in [("feature_reviews", True), ("unfeature_reviews", False)]:
            self.client.post(url, {"action": action, "_selected_action": [review.pk, empty.pk]})
            changed = UserBook.objects.get(pk=review.pk)
            self.assertEqual((changed.review_featured, changed.updated_at), (expected, review.updated_at))
            self.assertFalse(UserBook.objects.get(pk=empty.pk).review_featured)


class SeveralReviewsTests(TestCase):
    """A reader can review a book again: the newest is shown, the earlier ones open under it."""

    def setUp(self):
        self.ann, self.bob = [User.objects.create_user(n, f"{n}@example.com", "s3cret-pass-123") for n in ("ann", "bob")]
        self.book = Book.objects.create(title="Dune", author="Frank Herbert")
        self.url = reverse("book", args=[self.book.pk])
        self.client.force_login(self.ann)

    def write(self, text, ajax=True, **more):
        headers = {"x-requested-with": "XMLHttpRequest"} if ajax else {}
        return self.client.post(self.url, {"status": "read", "review_text": text, **more}, headers=headers)

    def entry(self):
        return UserBook.objects.get(user=self.ann, book=self.book)

    def past(self):
        return [p.text for p in self.entry().past_reviews.all()]

    def test_new_review_replaces_the_shown_one(self):
        answer = self.write("First try").json()
        self.assertEqual((answer["ok"], answer["status"]), (True, "read"))
        self.assertIn("First try", answer["html"])
        self.assertNotIn("earlier review", answer["html"])
        first = self.entry()
        ReviewLike.objects.create(user=self.bob, review=first)
        UserBook.objects.filter(pk=first.pk).update(review_featured=True)
        html = self.write("Second try").json()["html"]
        self.assertIn("1 earlier review<", html)
        self.write("Third try", ajax=False)
        entry = self.entry()
        self.assertEqual((entry.review_text, self.past()), ("Third try", ["Second try", "First try"]))
        old = entry.past_reviews.last()
        self.assertEqual((old.likes, old.written_at), (1, first.reviewed_at))
        self.assertEqual((entry.review_likes.count(), entry.review_featured), (0, False))
        # everyone can open them, only the author gets Delete
        self.client.force_login(self.bob)
        for url in (self.url, reverse("book_reviews", args=[self.book.pk])):
            page = self.client.get(url)
            self.assertContains(page, "2 earlier reviews")
            self.assertContains(page, "First try")
            self.assertNotContains(page, reverse("delete_review", args=[entry.pk]))

    def test_same_or_empty_text_changes_nothing(self):
        self.write("First try")
        self.write("First try")
        self.write("", rating="4")
        self.assertEqual((self.entry().review_text, self.entry().rating, self.past()), ("First try", 4, []))
        # the card's own saves send no review at all
        self.client.post(self.url, {"status": "reading"}, headers={"x-requested-with": "XMLHttpRequest"})
        self.assertEqual((self.entry().review_text, self.entry().status), ("First try", "reading"))
        self.assertEqual(self.write("a" * 3001).status_code, 400)
        self.assertEqual((self.entry().review_text, self.past()), ("First try", []))

    def test_edit_changes_the_shown_review(self):
        self.assertNotContains(self.client.get(self.url + "?edit=1"), "Edit your review")     # nothing to edit yet
        self.write("Frist try")
        ReviewLike.objects.create(user=self.bob, review=self.entry())
        self.assertContains(self.client.get(self.url), "Write another review")
        self.assertContains(self.client.get(self.url + "?edit=1"), "Frist try</textarea>")
        self.write("First try", edit="1")
        self.assertEqual((self.entry().review_text, self.past(), self.entry().review_likes.count()), ("First try", [], 1))

    def test_delete(self):
        for text in ("One", "Two", "Three"):
            self.write(text)
        entry = self.entry()
        url = reverse("delete_review", args=[entry.pk])
        two, one = entry.past_reviews.all()
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url).status_code, 404)              # not yours
        self.client.force_login(self.ann)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"past": "x"}).status_code, 404)
        self.assertRedirects(self.client.post(url), self.url + "#reviews", fetch_redirect_response=False)
        entry = self.entry()                                                   # "Two" is shown again, with its own date
        self.assertEqual((entry.review_text, entry.reviewed_at, self.past()), ("Two", two.written_at, ["One"]))
        self.client.post(url, {"past": one.pk})
        self.assertEqual((self.entry().review_text, self.past()), ("Two", []))
        self.client.post(url)
        self.assertEqual((self.entry().review_text, self.entry().reviewed_at, self.entry().status), (None, None, "read"))
