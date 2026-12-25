"""Book search: accent-free, typo-tolerant, and it finds books by their series too.

How it works:
1. Every book keeps a `search_text`: its title, author and series name, lowercased and
   without accents ("Gabriel García Márquez" -> "gabriel garcia marquez"). The query is
   cleaned the same way, so "marquez" finds "Márquez" and "Márquez" finds "Marquez".
2. Every word of the query must be the start of a word in that text, so "harr pott"
   already finds Harry Potter while you type.
3. Nothing found? Then the words are probably misspelled. Each unknown word is replaced
   by the closest word in the catalogue (rapidfuzz, 1 typo allowed in short words,
   2 in longer ones; ties go to the word used by the most-read books), and the search
   runs again: "hary poter" -> "harry potter". The page then says what it searched for.
"""
import math
import re
import time
import unicodedata

from django.db import connection, transaction
from rapidfuzz import process
from rapidfuzz.distance import OSA

# letters that NFKD doesn't split into a base letter + accent
SPECIAL_LETTERS = str.maketrans({"ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ð": "d", "ł": "l", "þ": "th", "ı": "i"})
VOCAB_SECONDS = 60 * 60 * 24      # how long the typo dictionary is kept in memory
MIN_TYPO_WORD = 3                 # shorter words are never "corrected"


def normalize(text):
    """Lowercase, no accents, only letters and digits separated by single spaces.
    Apostrophes are dropped ("Ender's" -> "enders"), other punctuation becomes a space."""
    text = unicodedata.normalize("NFKD", text or "").casefold().translate(SPECIAL_LETTERS)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"['’`]", "", text)
    return " ".join(re.findall(r"\w+", text))


def search_text_for(title, author, series_name):
    """Starts with a space, so every word can be matched as " word": words match from
    their start ("pott" finds Potter, but "hobit" doesn't find Chobits)."""
    return " " + normalize(" ".join(filter(None, [title, author, series_name])))


def rebuild_search_text(book_model=None, book_ids=None):
    """Fill search_text for all books (or the given ones). The imports call this after
    their bulk inserts, which skip Book.save()."""
    if book_model is None:
        from .models import Book as book_model
    books = book_model.objects.all()
    if book_ids is not None:
        books = books.filter(pk__in=book_ids)
    rows = [(search_text_for(title, author, series), pk)
            for pk, title, author, series in books.values_list("pk", "title", "author", "series__name")]
    # one transaction: otherwise SQLite commits (and syncs to disk) after every book
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.executemany(f"UPDATE {book_model._meta.db_table} SET search_text = %s WHERE id = %s", rows)
    _vocab.clear()
    return len(rows)


# ---- typo correction ----

_vocab = {}     # {"words": [...], "weight": {word: popularity}, "built": time}


def _vocabulary():
    """Every word in the catalogue, with how popular its books are (sum of ratings).
    Built once per server process and kept for a day."""
    if not _vocab or time.time() - _vocab["built"] > VOCAB_SECONDS:
        from .models import Book
        weight = {}
        for text, count in Book.objects.values_list("search_text", "goodreads_ratings_count"):
            for word in set(text.split()):
                if len(word) >= 2:
                    weight[word] = weight.get(word, 0) + (count or 0) + 1
        _vocab.update(words=list(weight), weight=weight, known=" " + " ".join(weight) + " ", built=time.time())
    return _vocab


def _is_known(word, vocab):
    """The word is in the catalogue, whole or as the start of a word (still being typed)."""
    return f" {word}" in vocab["known"]


def correct_word(word, vocab=None, other_word=False):
    """The closest catalogue word, or the word itself if nothing is close enough.
    other_word: the word exists, but find the closest *different* word (a real word
    can still be a typo: "metamorfosis" is in a Spanish title, Kafka's is "metamorphosis")."""
    vocab = vocab or _vocabulary()
    if len(word) < MIN_TYPO_WORD or word.isdigit():
        return word
    max_typos = 1 if len(word) <= 5 else 2
    matches = process.extract(word, vocab["words"], scorer=OSA.distance,
                              score_cutoff=max_typos, limit=20)
    if other_word:
        matches = [m for m in matches if m[0] != word]
    if not matches:
        return word
    # fewest typos wins, but popularity counts too: a word from books read 100 times
    # more often may have one typo more ("dostoevski" -> "dostoyevsky", how the catalogue
    # spells him, not the rare "dostoevsky"). Ties go to the more read word.
    best = min(matches, key=lambda m: (m[1] - math.log10(vocab["weight"][m[0]]) / 2, -vocab["weight"][m[0]]))
    return best[0]


def correct_query(words):
    """Replace the words that don't start any catalogue word by their closest one."""
    vocab = _vocabulary()
    return [w if _is_known(w, vocab) else correct_word(w, vocab) for w in words]


# ---- the search itself ----

def _matching_ids(words):
    """Ids of the books whose search text contains every word, most-read first.
    Only the id is read, so SQLite answers from the search index alone (see Book.Meta)."""
    from .models import Book
    books = Book.objects.all()
    for word in words:
        books = books.filter(search_text__contains=" " + word)
    return list(books.order_by("-goodreads_ratings_count", "pk").values_list("pk", flat=True))


def find_books(query, fix_typos=True):
    """Ids of the books matching every word of the query, most-read first.
    Returns (ids, corrected): `corrected` is the query actually used when typos were
    fixed, otherwise None."""
    words = normalize(query).split()
    if not words:
        return [], None
    ids = _matching_ids(words)
    if ids or not fix_typos:
        return ids, None
    # 1) fix the words that aren't in the catalogue at all
    fixed = correct_query(words)
    if fixed != words:
        ids = _matching_ids(fixed)
        if ids:
            return ids, " ".join(fixed)
    # 2) still nothing: a real word may be a typo of another one ("kafka metamorfosis":
    #    "metamorfosis" exists in a Spanish title). Try another spelling of one word at
    #    a time, keeping the rest.
    vocab = _vocabulary()
    for i, word in enumerate(fixed):
        other = correct_word(word, vocab, other_word=True)
        if other != word:
            attempt = fixed[:i] + [other] + fixed[i + 1:]
            ids = _matching_ids(attempt)
            if ids:
                return ids, " ".join(attempt)
    return [], None


def load_books(ids):
    """The books for these ids, in the same order."""
    from .models import Book
    found = Book.objects.select_related("series").in_bulk(ids)
    return [found[pk] for pk in ids if pk in found]


def find_series(query, limit=2):
    """Series whose name contains every word of the query, most-read first
    (for the search suggestions). Kept in memory with the typo dictionary."""
    words = normalize(query).split()
    if not words:
        return []
    vocab = _vocabulary()
    if "series" not in vocab:
        from django.db.models import Count, Sum
        from .models import Series
        rows = (Series.objects.annotate(readers=Sum("books__goodreads_ratings_count"), count=Count("books"))
                .order_by("-readers").values_list("pk", "name", "readers", "count"))
        vocab["series"] = [(pk, name, normalize(name), readers or 0, count) for pk, name, readers, count in rows]
    found = []
    for pk, name, clean, readers, count in vocab["series"]:
        if all(f" {w}" in f" {clean}" for w in words):
            found.append({"id": pk, "name": name, "readers": readers, "books": count})
            if len(found) == limit:
                break
    return found


def find_authors(query, limit=2):
    """Authors whose name contains every word of the query (each word starting a word of
    the name), most-read first. Like find_series: the list of authors (name, books, how
    much they're read) is built once and kept in memory with the typo dictionary."""
    words = normalize(query).split()
    if not words:
        return []
    vocab = _vocabulary()
    if "authors" not in vocab:
        from django.db.models import Count, Sum
        from .models import Book
        rows = (Book.objects.values("author").annotate(readers=Sum("goodreads_ratings_count"), count=Count("id"))
                .order_by("-readers").values_list("author", "readers", "count"))
        vocab["authors"] = [(name, " " + normalize(name), readers or 0, count) for name, readers, count in rows if name]
    found = []
    for name, clean, readers, count in vocab["authors"]:
        if all(f" {w}" in clean for w in words):
            found.append({"name": name, "readers": readers, "books": count})
            if len(found) == limit:
                break
    return found
