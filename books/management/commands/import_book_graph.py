"""
Import the UCSD Goodreads Book Graph (Wan & McAuley, 2018) into the database.

Usage:
    python manage.py import_book_graph                          # files in data/goodreads-graph/
    python manage.py import_book_graph --dir "C:/path/to/files"
    python manage.py import_book_graph --min-ratings 5000       # fewer, more popular books

Needs these files from https://mengtingwan.github.io/data/goodreads (one JSON object per line):
    goodreads_book_works.json.gz    one row per *work* (the book itself) with ratings across all editions
    goodreads_books.json.gz         one row per *edition* (2.36 million, 2 GB) - read line by line
    goodreads_book_authors.json.gz  author_id -> name
Licence: academic, non-commercial use; cite the paper (credited in the site footer).

What it does, in order:
 1. works file  -> keep the works with at least --min-ratings ratings
 2. books file  -> for each of those works, pick ONE edition to show: English first, then
                   the most-rated (see edition_rank). Works with no English edition are
                   left out. Lines of other works are skipped without parsing.
 3. authors     -> look up the names of the authors that are needed
 4. database    -> one transaction (all or nothing):
       * a book that is already in the database AND in the new data is updated in place,
         so its id stays the same and everyone's shelves, ratings and reviews stay attached
       * a book that is on somebody's shelf but not in the new data is kept as it is
       * every other old book is deleted; the new ones are added
       * genres are worked out again from the shelves readers put the book on
"""

import csv
import gzip
import json
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils.text import slugify

from books import rankings
from books.search import rebuild_search_text
from books.models import Book, BookGenre, Genre, Series, UserBook

from .import_descriptions import clean_description
from .import_books import (GENRES, TOP_GENRES_PER_BOOK, clean_cover, isbn10_is_valid,
                           isbn10_to_isbn13, parse_title)

DEFAULT_DIR = Path(settings.BASE_DIR) / "data" / "goodreads-graph"
GOODBOOKS_CSV = Path(settings.BASE_DIR) / "data" / "books.csv"

# Cheap test before parsing a 2 GB file: pull the work id out of the raw line and only
# run json.loads on the editions of works that are wanted.
WORK_ID = re.compile(r'"work_id": "(\d+)"')
# Goodreads cover sizes are a letter after the timestamp: .../books/1447303603m/2767052.jpg
COVER_SIZE = re.compile(r"/(\d+)m/")
GENRE_FOR_SHELF = {shelf: genre for genre, shelves in GENRES.items() for shelf in shelves}


def read_lines(path):
    """Yield the lines of a .json.gz file one at a time (the file is never loaded whole)."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield line


def chunks(items, size=900):
    """Split a long id list: SQLite refuses a query with too many values in it."""
    for i in range(0, len(items), size):
        yield items[i:i + size]


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clean_isbns(isbn, isbn13):
    """Return (isbn10, isbn13); either may be None. ISBN-13 is derived from ISBN-10 if missing."""
    isbn = (isbn or "").strip().upper()
    isbn13 = (isbn13 or "").strip()
    isbn = isbn if isbn10_is_valid(isbn) else None
    if not (len(isbn13) == 13 and isbn13.isdigit()):
        isbn13 = isbn10_to_isbn13(isbn) if isbn else None
    return isbn, isbn13


def small_cover(url):
    """The same Goodreads cover in the small size ("m" -> "s")."""
    return COVER_SIZE.sub(r"/\1s/", url, count=1) if url else ""


# a line break after the end of a sentence starts a new paragraph; other line breaks
# (lists, poems: "protect the diamonds / survive the clubs") stay single
PARAGRAPH_BREAK = re.compile(r'(?<=[.!?"”’)])[ \t]*\n(?!\n)')


def tidy_description(text):
    """Same fix as the goodbooks import (sentences glued together: "Mars.Now he's"), and
    a blank line between paragraphs so the book page shows them apart."""
    text = clean_description((text or "").replace("\r\n", "\n"))
    text = PARAGRAPH_BREAK.sub("\n\n", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def is_latin(text):
    """True if every letter is from the Latin alphabet (accents allowed): "Les Misérables"
    yes, Arabic, Japanese or Cyrillic titles no."""
    return all(ord(ch) < 0x250 for ch in text if ch.isalpha())


def edition_rank(language_code, title):
    """Is this edition English? 2 = marked English (eng, en-US, en-GB...),
    1 = probably: no language given but a Latin-script title (many English editions,
    even the main ones, have no code), 0 = no, another language: never picked."""
    code = (language_code or "").lower()
    if code == "eng" or code == "en" or code.startswith("en-"):
        return 2
    if not code and is_latin(title or ""):
        return 1
    return 0


def top_genres(popular_shelves):
    """Readers' shelves -> the book's top genres as [(genre, count)], synonyms added up."""
    totals = defaultdict(int)
    for shelf in popular_shelves:
        genre = GENRE_FOR_SHELF.get(shelf.get("name"))
        count = to_int(shelf.get("count")) or 0
        if genre and count > 0:
            totals[genre] += count
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:TOP_GENRES_PER_BOOK]


class Command(BaseCommand):
    help = "Import the UCSD Goodreads Book Graph, keeping existing shelves attached to their books."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=str(DEFAULT_DIR), help="Folder with the .json.gz files.")
        parser.add_argument("--min-ratings", type=int, default=1000,
                            help="Only import books with at least this many ratings (default 1000).")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        files = {name: folder / f"goodreads_{name}.json.gz" for name in ("book_works", "books", "book_authors")}
        for path in files.values():
            if not path.exists():
                raise CommandError(f"Missing file: {path}")

        works = self.read_works(files["book_works"], options["min_ratings"])
        editions = self.read_editions(files["books"], works)
        authors = self.read_authors(files["book_authors"], editions)
        self.save(works, editions, authors)

    # ---------- 1-3: read the files ----------

    def read_works(self, path, min_ratings):
        """work_id -> work info, for works with enough ratings."""
        works = {}
        for line in read_lines(path):
            w = json.loads(line)
            ratings = to_int(w["ratings_count"]) or 0
            best = to_int(w["best_book_id"])
            if ratings < min_ratings or not best or w.get("media_type") not in ("book", ""):
                continue
            total = to_int(w["ratings_sum"]) or 0
            works[int(w["work_id"])] = {
                "work_id": int(w["work_id"]),
                "best_book_id": best,   # Goodreads' default edition: breaks ties below
                "ratings": ratings,
                "avg": (Decimal(total) / ratings).quantize(Decimal("0.01"), ROUND_HALF_UP),
                "year": to_int(w["original_publication_year"]),
            }
        self.stdout.write(f"Works with at least {min_ratings} ratings: {len(works)}")
        return works

    def read_editions(self, path, works):
        """work_id -> the fields we keep from the edition chosen for that work.

        Every edition of a wanted work competes. Only English editions (rank 1 or 2) can
        win; among them the most-rated edition wins, then Goodreads' default edition, then
        the one actually marked English."""
        editions, best_key = {}, {}
        # Cover fallback: the chosen edition may only have Goodreads' "no photo" picture,
        # but another edition of the same book (paperback, hardback...) often has one.
        # work_id -> ((is English, ratings), cover) of the best edition that has a real cover.
        self.other_covers = {}
        for n, line in enumerate(read_lines(path), 1):
            if n % 500_000 == 0:
                self.stdout.write(f"  ...{n:,} editions read, {len(editions):,} books chosen so far")
            work = WORK_ID.search(line)
            if not work or int(work.group(1)) not in works:
                continue
            work_id = int(work.group(1))
            b = json.loads(line)
            ratings = to_int(b.get("ratings_count")) or 0   # ratings of this edition
            title = b.get("title") or b.get("title_without_series") or ""
            rank = edition_rank(b.get("language_code"), title)

            # covers of English editions first too, so an English book doesn't get a translation's cover
            cover = clean_cover(b.get("image_url"))
            cover_key = (rank > 0, ratings)
            if cover and cover_key > self.other_covers.get(work_id, ((False, -1), ""))[0]:
                self.other_covers[work_id] = (cover_key, cover)

            if rank == 0:
                continue   # not English: never chosen
            key = (ratings, int(b["book_id"]) == works[work_id]["best_book_id"], rank)
            if work_id in best_key and key <= best_key[work_id]:
                continue
            best_key[work_id] = key
            # the first author listed without a role ("Illustrator", "Translator"...) is the author
            people = b.get("authors") or []
            main = next((a for a in people if not a.get("role")), people[0] if people else None)
            editions[work_id] = {
                "book_id": int(b["book_id"]),
                "title": title,
                "author_id": main["author_id"] if main else None,
                "description": tidy_description(b.get("description")),
                "language_code": (b.get("language_code") or "")[:10],
                "isbn": b.get("isbn"),
                "isbn13": b.get("isbn13"),
                "image_url": clean_cover(b.get("image_url")),
                "genres": top_genres(b.get("popular_shelves") or []),
            }
        marked = sum(1 for k in best_key.values() if k[2] == 2)
        self.stdout.write(
            f"Books with an English edition: {len(editions)} of {len(works)} works "
            f"({marked} marked English, {len(editions) - marked} with no language given but a "
            f"Latin-script title); {len(works) - len(editions)} left out as not English.")
        return editions

    def read_authors(self, path, editions):
        wanted = {e["author_id"] for e in editions.values() if e["author_id"]}
        names = {}
        for line in read_lines(path):
            a = json.loads(line)
            if a["author_id"] in wanted:
                names[a["author_id"]] = a["name"].strip()
        return names

    # ---------- 4: write to the database ----------

    @transaction.atomic  # all or nothing: if anything fails, the database is left untouched
    def save(self, works, editions, authors):
        self.backfill_goodbooks_work_ids()

        new_work_ids = set(editions)
        shelved = set(UserBook.objects.values_list("book_id", flat=True).distinct())

        # Old books: update the ones that are in the new data, keep the shelved rest, delete the others.
        # (Matched in Python: SQLite can't take 88,000 ids in one query.)
        existing = {b.goodreads_work_id: b for b in Book.objects.filter(goodreads_work_id__isnull=False)
                    if b.goodreads_work_id in new_work_ids}
        matched_ids = {b.pk for b in existing.values()}
        kept_old_ids = [pk for pk in shelved if pk not in matched_ids]
        kept_old = Book.objects.filter(pk__in=kept_old_ids)
        keep = matched_ids | set(kept_old_ids)
        deleted = 0
        for ids in chunks([pk for pk in Book.objects.values_list("pk", flat=True) if pk not in keep]):
            deleted += Book.objects.filter(pk__in=ids).delete()[1].get("books.Book", 0)

        # Unique values still held by the old books that stay as they are
        taken = {"isbn": set(), "isbn13": set(), "goodreads_id": set()}
        for isbn, isbn13, gr_id in kept_old.values_list("isbn", "isbn13", "goodreads_id"):
            taken["isbn"].add(isbn); taken["isbn13"].add(isbn13); taken["goodreads_id"].add(gr_id)
        # Clear them on the books about to be overwritten, so two books never hold the same ISBN mid-way
        for ids in chunks(list(matched_ids)):
            Book.objects.filter(pk__in=ids).update(isbn=None, isbn13=None, goodreads_id=None, series=None)

        # Series are rebuilt from the new titles ("Title (Series, #2)")
        BookGenre.objects.exclude(book_id__in=kept_old_ids).delete()
        Series.objects.filter(books__isnull=True).delete()
        series_by_name = {s.name: s for s in Series.objects.all()}

        to_create, to_update, genres_for_work = [], [], {}
        for work_id, e in editions.items():
            work, book_id = works[work_id], e["book_id"]
            title, series_name, position = parse_title(e["title"])
            if series_name and series_name not in series_by_name:
                series_by_name[series_name] = Series.objects.create(name=series_name[:255])
            isbn, isbn13 = clean_isbns(e["isbn"], e["isbn13"])
            # an ISBN shared by two records (it happens) is kept only on the first one
            if isbn in taken["isbn"]:
                isbn = None
            if isbn13 in taken["isbn13"]:
                isbn13 = None
            taken["isbn"].add(isbn); taken["isbn13"].add(isbn13)

            book = existing.get(work["work_id"]) or Book()
            book.title = title[:500]
            book.author = authors.get(e["author_id"], "Unknown author")[:255]
            if e["description"] or not book.description:
                book.description = e["description"]
            book.original_publication_year = work["year"]
            book.language_code = e["language_code"]
            book.series = series_by_name.get(series_name)
            book.series_position = position[:50]
            book.isbn, book.isbn13 = isbn, isbn13
            book.goodreads_id = None if book_id in taken["goodreads_id"] else book_id
            book.goodreads_work_id = work["work_id"]
            book.source = Book.Source.BOOK_GRAPH
            # this edition's cover, else another edition's, else the cover the book already had
            cover = e["image_url"] or self.other_covers.get(work_id, (None, ""))[1]
            if cover or not book.image_url:
                book.image_url = cover
                book.small_image_url = small_cover(cover)
            book.goodreads_avg_rating = work["avg"]
            book.goodreads_ratings_count = work["ratings"]
            (to_update if book.pk else to_create).append(book)
            genres_for_work[work["work_id"]] = e["genres"]

        fields = ["title", "author", "description", "original_publication_year", "language_code",
                  "series", "series_position", "isbn", "isbn13", "goodreads_id", "goodreads_work_id",
                  "source", "image_url", "small_image_url", "goodreads_avg_rating", "goodreads_ratings_count"]
        # One plain "UPDATE ... WHERE id = ?" per book, sent in a single batch. (Django's
        # bulk_update builds a giant CASE WHEN per 500 rows, which SQLite crawls through
        # when nearly all 88,000 books are updates, as on a second run.)
        columns = [Book._meta.get_field(name) for name in fields]
        sql = "UPDATE {} SET {} WHERE id = %s".format(
            Book._meta.db_table, ", ".join(f"{c.column} = %s" for c in columns))
        with connection.cursor() as cursor:
            cursor.executemany(sql, [
                [c.get_db_prep_save(getattr(book, c.attname), connection) for c in columns] + [book.pk]
                for book in to_update])
        Book.objects.bulk_create(to_create, batch_size=1000)

        # Genres: same whitelist as the goodbooks import, now from each book's reader shelves
        for name in GENRES:
            Genre.objects.get_or_create(name=name, defaults={"slug": slugify(name)})
        genre_id = dict(Genre.objects.values_list("name", "id"))
        book_for_work = dict(Book.objects.filter(goodreads_work_id__isnull=False)
                             .values_list("goodreads_work_id", "id"))
        links = [BookGenre(book_id=book_for_work[work_id], genre_id=genre_id[g], tag_count=count)
                 for work_id, top in genres_for_work.items() for g, count in top]
        BookGenre.objects.bulk_create(links, batch_size=2000)
        Series.objects.filter(books__isnull=True).delete()

        self.stdout.write(
            f"Updated {len(to_update)} existing books (shelves stay attached), "
            f"added {len(to_create)}, deleted {deleted} old books, "
            f"kept {len(kept_old_ids)} shelved books that are not in the new data.\n"
            f"{len(links)} book-genre links, {Series.objects.count()} series.")
        rebuild_search_text()     # bulk inserts skip Book.save(), which normally fills it
        rankings.refresh()        # the cached Top 100 and genre lists, with the new books
        self.stdout.write(self.style.SUCCESS("Import finished."))

    def backfill_goodbooks_work_ids(self):
        """Books from goodbooks-10k don't know their work id yet; data/books.csv has it."""
        if not GOODBOOKS_CSV.exists():
            return
        with open(GOODBOOKS_CSV, encoding="utf-8", newline="") as f:
            work_for = {int(r["goodreads_book_id"]): int(r["work_id"]) for r in csv.DictReader(f)}
        todo = [b for b in Book.objects.filter(goodreads_work_id__isnull=True, goodreads_id__isnull=False)
                if b.goodreads_id in work_for]
        for book in todo:
            book.goodreads_work_id = work_for[book.goodreads_id]
        Book.objects.bulk_update(todo, ["goodreads_work_id"], batch_size=500)
