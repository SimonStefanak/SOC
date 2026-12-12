"""Load the published book lists from books/data/lists/*.csv into BookList / BookListEntry.

    python manage.py import_lists

Safe to run again (e.g. after re-importing the catalogue): each list is replaced as a whole.
Books are matched by goodreads_work_id; rows without one (or with one that isn't in the
catalogue) are kept with their title and author, but without a link.
"""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from books.models import Book, BookList, BookListEntry

DATA = Path(__file__).resolve().parents[2] / "data" / "lists"

# Every list is shown ordered by BookLog's own rating (rankings.rank_scores), not in its
# original order; position keeps the original order (Guardian: its rank, Bokklubben: by author).
MISSING_NOTE = "Books missing from BookLog's catalogue are shown without a link."
LISTS = [
    {
        "file": "guardian.csv",
        "slug": "guardian-21st-century",
        "title": "The Guardian's 100 best books of the 21st century",
        "card_title": "Guardian: 21st century",
        "subtitle": "The 100 best books since 2000",
        "intro": "Chosen by The Guardian's critics, published 21 September 2019. "
                 "Ordered here by BookLog's rating, not the Guardian's original ranking.",
        "source_label": "Read the original article",
        "source_url": "https://www.theguardian.com/books/2019/sep/21/best-books-of-the-21st-century",
        "footnote": MISSING_NOTE,
        "ranked": True,
        "order": 1,
    },
    {
        "file": "bokklubben.csv",
        "slug": "bokklubben-world-library",
        "title": "Bokklubben World Library",
        "card_title": "Bokklubben World Library",
        "subtitle": "100 best books of all time",
        "intro": "100 books chosen in 2002 by writers from around the world for the Norwegian Book Clubs. "
                 "The original list has no ranking; here it is ordered by BookLog's rating.",
        "source_label": "About the list",
        "source_url": "https://en.wikipedia.org/wiki/Bokklubben_World_Library",
        "footnote": MISSING_NOTE,
        "ranked": True,
        "order": 2,
    },
]


class Command(BaseCommand):
    help = "Load the published book lists (books/data/lists/*.csv)."

    @transaction.atomic
    def handle(self, *args, **options):
        for spec in LISTS:
            with open(DATA / spec["file"], encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            ids = [int(r["goodreads_work_id"]) for r in rows if r["goodreads_work_id"]]
            books = {b.goodreads_work_id: b for b in Book.objects.filter(goodreads_work_id__in=ids)}

            fields = {k: spec[k] for k in ("title", "card_title", "subtitle", "intro", "source_label",
                                           "source_url", "footnote", "ranked", "order")}
            book_list, _ = BookList.objects.update_or_create(slug=spec["slug"], defaults=fields)
            book_list.entries.all().delete()
            entries = []
            for i, row in enumerate(rows, start=1):
                work_id = int(row["goodreads_work_id"]) if row["goodreads_work_id"] else None
                entries.append(BookListEntry(
                    book_list=book_list,
                    position=int(row.get("position") or i),
                    title=row["title"].strip(),
                    author=row["author"].strip(),
                    book=books.get(work_id),
                ))
            BookListEntry.objects.bulk_create(entries)
            found = sum(1 for e in entries if e.book)
            self.stdout.write(f"{book_list.title}: {len(entries)} books, {found} in the catalogue")
