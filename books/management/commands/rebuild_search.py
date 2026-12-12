from django.core.management.base import BaseCommand

from books.search import rebuild_search_text


class Command(BaseCommand):
    help = "Refill every book's search text (title, author, series; lowercase, no accents)."

    def handle(self, *args, **options):
        count = rebuild_search_text()
        self.stdout.write(self.style.SUCCESS(f"Search text rebuilt for {count} books."))
