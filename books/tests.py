from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Book, UserBook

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
