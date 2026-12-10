"""Field normalization helpers (DOI, title, authors, year)."""
from __future__ import annotations

import re
import unicodedata

_DOI_RE = re.compile(r"(10\.\d{4,9}/\S+)", re.IGNORECASE)
_YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d{2}|20\d{2})(?!\d)")
_NO_ABSTRACT = {"[no abstract available]", "no abstract available", "n/a", "na", "none"}


def clean_text(value: str | None) -> str:
    """Collapse whitespace/control characters; return '' for None."""
    if not value:
        return ""
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    return re.sub(r"\s+", " ", value).strip()


def clean_abstract(value: str | None) -> str:
    text = clean_text(value)
    if text.lower().strip("[]. ") in {s.strip("[]. ") for s in _NO_ABSTRACT}:
        return ""
    return text


def normalize_doi(value: str | None) -> str:
    """Return a bare lowercase DOI ('10.x/y') or '' if none can be found."""
    if not value:
        return ""
    match = _DOI_RE.search(value.strip())
    if not match:
        return ""
    return match.group(1).rstrip(".,;)>\"'").lower()


def parse_year(value: str | int | None) -> int | None:
    if value is None:
        return None
    match = _YEAR_RE.search(str(value))
    return int(match.group(1)) if match else None


def strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )


def normalize_title(title: str | None) -> str:
    """Casefold, strip accents/markup/punctuation, collapse whitespace."""
    if not title:
        return ""
    text = re.sub(r"<[^>]+>", " ", title)  # inline HTML such as <i>
    text = strip_accents(text).casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def split_author_string(value: str | None, sep: str = ";") -> list[str]:
    return [a for a in (clean_text(p) for p in (value or "").split(sep)) if a]


def author_surname(author: str) -> str:
    """Normalized surname of 'Last, First' or 'First Last' (best effort)."""
    author = clean_text(author)
    if not author:
        return ""
    if "," in author:
        surname = author.split(",", 1)[0]
    else:
        parts = author.split()
        # Scopus short form "Smith J." has the surname first; 'First Last' has it last.
        if len(parts) > 1 and re.fullmatch(r"(?:[A-Z]\.?-?)+", parts[-1]):
            surname = " ".join(parts[:-1])
        else:
            surname = parts[-1]
    return re.sub(r"[^a-z]", "", strip_accents(surname).casefold())


def first_author_surname(authors: list[str]) -> str:
    return author_surname(authors[0]) if authors else ""


def normalize_pages(value: str | None) -> tuple[str, str]:
    value = clean_text(value)
    if not value:
        return "", ""
    parts = re.split(r"\s*[-–—]+\s*", value, maxsplit=1)
    return parts[0], parts[1] if len(parts) > 1 else ""
