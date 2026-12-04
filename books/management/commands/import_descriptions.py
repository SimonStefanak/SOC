"""
Fill in book descriptions from goodbooks-10k-extended (books_enriched.csv).

Usage:
    python manage.py import_descriptions              # fill only books with no description yet
    python manage.py import_descriptions --overwrite  # replace every description from the file

Reads data/books_enriched.csv (next to manage.py). Download:
    https://raw.githubusercontent.com/malcolmosh/goodbooks-10k-extended/master/books_enriched.csv
Licence: CC BY-SA 4.0 - credit it on the site's "Data sources" page.

Books are matched on the Goodreads book id (books_enriched.csv "goodreads_book_id"
= Book.goodreads_id), so the same id the main import used.
"""

import re

from django.core.management.base import BaseCommand
from django.db import transaction

from books.models import Book

from .import_books import read_csv

# The dataset lost its line breaks, so paragraphs run together:
# "...FAME AND FORTUNE.LOSING MEANS..."  /  "...change her life forever.As she did..."
# Put a blank line back wherever a sentence end is glued straight onto the next
# sentence. The lookbehinds need two letters before the full stop, so initials
# like "J.K. Rowling" or "U.S." are left alone.
GLUED_SENTENCE = re.compile(
    r"(?<=[a-z0-9”\"’')\]][.!?])(?=[A-Z“\"])"   # forever.As  /  "end."Next
    r"|(?<=[A-Z]{2}[.!?])(?=[A-Z])"           # FORTUNE.LOSING  /  live TV.Sixteen
    r"|(?<=[.!?][”\"’])(?=[A-Z])"             # ...end."Next
    r"|(?<=\. \.)(?=[A-Z])"                   # HAVE BEGUN. . . .In
)


def clean_description(text):
    text = (text or "").strip()
    if not text:
        return ""
    return GLUED_SENTENCE.sub("\n\n", text)


class Command(BaseCommand):
    help = "Fill book descriptions from data/books_enriched.csv (goodbooks-10k-extended)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Replace descriptions that are already filled in (default: only fill empty ones).",
        )

    def handle(self, *args, **options):
        rows = read_csv("books_enriched.csv")
        self.stdout.write(f"Read {len(rows)} rows from books_enriched.csv")

        # goodreads id -> cleaned description (rows without a description are skipped)
        new_text = {}
        for row in rows:
            gr_id = (row.get("goodreads_book_id") or "").strip()
            text = clean_description(row.get("description"))
            if gr_id.isdigit() and text:
                new_text[int(gr_id)] = text

        books = Book.objects.filter(goodreads_id__in=new_text.keys())
        if not options["overwrite"]:
            books = books.filter(description="")

        changed = []
        for book in books.only("id", "goodreads_id", "description"):
            book.description = new_text[book.goodreads_id]
            changed.append(book)

        with transaction.atomic():
            Book.objects.bulk_update(changed, ["description"], batch_size=500)

        still_empty = Book.objects.filter(description="").count()
        self.stdout.write(self.style.SUCCESS(
            f"Filled {len(changed)} descriptions. Books still without one: {still_empty}."
        ))
