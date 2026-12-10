"""Readers for RIS, BibTeX, Scopus CSV, Web of Science tab-delimited/CSV, PubMed/nbib."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from .models import Record
from .normalize import (
    clean_abstract, clean_text, normalize_doi, normalize_pages, parse_year,
    split_author_string,
)

csv.field_size_limit(10_000_000)


def read_text(path: str | Path) -> str:
    """Read a text export, handling BOM and falling back from UTF-8 to UTF-16/latin-1."""
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


# ---------------------------------------------------------------- RIS
_RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  ?-(?: (.*))?$")
_RIS_TYPES = {
    "JOUR": "Journal article", "CONF": "Conference proceedings", "CPAPER": "Conference paper",
    "CHAP": "Book chapter", "BOOK": "Book", "THES": "Thesis", "RPRT": "Report",
    "EJOUR": "Journal article", "GEN": "", "ABST": "Abstract",
}


def _ris_blocks(text: str):
    current: list[tuple[str, str]] = []
    for line in text.splitlines():
        line = line.rstrip("\r\n")
        m = _RIS_LINE.match(line)
        if m:
            tag, val = m.group(1), (m.group(2) or "")
            if tag == "TY" and current:  # tolerate missing ER
                yield current
                current = []
            if tag == "ER":
                if current:
                    yield current
                current = []
                continue
            current.append((tag, val))
        elif line.strip() and current:  # continuation of a wrapped value
            tag, val = current[-1]
            current[-1] = (tag, val + " " + line.strip())
    if current:
        yield current


def parse_ris(text: str, source_db: str = "") -> list[Record]:
    records = []
    for block in _ris_blocks(text):
        r = Record()
        db_tag = ""
        sp = ep = ""
        for tag, val in block:
            val = val.strip()
            if tag == "TY":
                r.doc_type = _RIS_TYPES.get(val, val)
            elif tag in ("TI", "T1") and not r.title:
                r.title = clean_text(val)
            elif tag in ("AB", "N2") and not r.abstract:
                r.abstract = clean_abstract(val)
            elif tag in ("AU", "A1"):
                r.authors.append(clean_text(val))
            elif tag in ("PY", "Y1") and r.year is None:
                r.year = parse_year(val)
            elif tag == "DA" and r.year is None:
                r.year = parse_year(val)
            elif tag == "DO":
                r.doi = normalize_doi(val) or r.doi
            elif tag in ("JO", "JF", "T2") and not r.journal:
                r.journal = clean_text(val)
            elif tag in ("JA", "J2") and not r.journal:
                r.journal = clean_text(val)
            elif tag == "VL":
                r.volume = clean_text(val)
            elif tag == "IS":
                r.issue = clean_text(val)
            elif tag == "SP":
                sp = clean_text(val)
                if "-" in sp and not ep:
                    sp, ep = normalize_pages(sp)
            elif tag == "EP":
                ep = clean_text(val)
            elif tag == "KW":
                r.keywords += split_author_string(val)
            elif tag == "UR" and not r.url:
                r.url = clean_text(val)
                r.doi = r.doi or normalize_doi(val)
            elif tag == "AN":
                r.accession = clean_text(val)
            elif tag == "LA":
                r.language = clean_text(val)
            elif tag == "DB":
                db_tag = clean_text(val)
        r.start_page, r.end_page = sp, ep
        r.source_db = source_db or db_tag
        records.append(r)
    return records


# ---------------------------------------------------------------- BibTeX
_BIB_TYPES = {"article": "Journal article", "inproceedings": "Conference paper",
              "conference": "Conference paper", "incollection": "Book chapter",
              "book": "Book", "phdthesis": "Thesis", "mastersthesis": "Thesis"}


def _brace_value(s: str, i: int) -> tuple[str, int]:
    depth, j = 0, i
    while j < len(s):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def _bib_clean(v: str) -> str:
    v = re.sub(r"\\[\"'`^~=.]\{?(\w)\}?", r"\1", v)  # \"u, \'{e} -> u, e (accent dropped)
    v = v.replace("\\&", "&").replace("\\%", "%").replace("\\_", "_")
    v = re.sub(r"[{}]", "", v)
    return clean_text(v)


def parse_bibtex(text: str, source_db: str = "") -> list[Record]:
    records = []
    for m in re.finditer(r"@(\w+)\s*\{", text):
        etype = m.group(1).lower()
        if etype in ("comment", "string", "preamble"):
            continue
        body, _ = _brace_value(text, m.end() - 1)
        comma = body.find(",")
        fields: dict[str, str] = {}
        i = comma + 1 if comma >= 0 else len(body)
        while i < len(body):
            fm = re.compile(r"\s*([\w-]+)\s*=\s*").match(body, i)
            if not fm:
                i += 1
                continue
            name = fm.group(1).lower()
            i = fm.end()
            if i < len(body) and body[i] == "{":
                val, i = _brace_value(body, i)
            elif i < len(body) and body[i] == '"':
                j = body.find('"', i + 1)
                while j > 0 and body[j - 1] == "\\":
                    j = body.find('"', j + 1)
                j = len(body) if j < 0 else j
                val, i = body[i + 1:j], j + 1
            else:
                vm = re.compile(r"[^,\s]+").match(body, i)
                val, i = (vm.group(0), vm.end()) if vm else ("", i + 1)
            fields[name] = val
        r = Record(source_db=source_db)
        r.title = _bib_clean(fields.get("title", ""))
        r.abstract = clean_abstract(_bib_clean(fields.get("abstract", "")))
        r.authors = [_bib_clean(a) for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        r.year = parse_year(fields.get("year") or fields.get("date"))
        r.doi = normalize_doi(fields.get("doi") or fields.get("url"))
        r.journal = _bib_clean(fields.get("journal") or fields.get("booktitle") or "")
        r.volume = _bib_clean(fields.get("volume", ""))
        r.issue = _bib_clean(fields.get("number", ""))
        r.start_page, r.end_page = normalize_pages(_bib_clean(fields.get("pages", "")))
        kw = _bib_clean(fields.get("keywords", ""))
        r.keywords = [k.strip() for k in re.split(r"[;,]", kw) if k.strip()]
        r.doc_type = _BIB_TYPES.get(etype, etype)
        r.url = _bib_clean(fields.get("url", ""))
        r.language = _bib_clean(fields.get("language", ""))
        records.append(r)
    return records


# ---------------------------------------------------------------- CSV (Scopus / WoS / generic)
_COLS = {  # canonical field -> accepted header names (lowercase)
    "title": ["title", "article title", "ti", "document title"],
    "abstract": ["abstract", "ab"],
    "authors_full": ["author full names", "af", "author(s) id"],
    "authors": ["authors", "au", "author", "author names"],
    "year": ["year", "publication year", "py"],
    "doi": ["doi", "di"],
    "journal": ["source title", "so", "journal", "publication title", "source"],
    "volume": ["volume", "vl"],
    "issue": ["issue", "is"],
    "start_page": ["page start", "bp", "start page"],
    "end_page": ["page end", "ep", "end page"],
    "keywords": ["author keywords", "de", "keywords"],
    "index_keywords": ["index keywords", "keywords plus", "id"],
    "doc_type": ["document type", "dt", "publication type", "pt"],
    "language": ["language of original document", "la", "language", "languages"],
    "url": ["link", "url"],
    "accession": ["eid", "ut (unique wos id)", "ut", "unique-id"],
}


def _header_map(header: list[str]) -> dict[str, int]:
    lower = [h.strip().lstrip("\ufeff").lower() for h in header]
    out = {}
    for canon, names in _COLS.items():
        for n in names:
            if n in lower:
                out[canon] = lower.index(n)
                break
    return out


def detect_csv_flavour(header: list[str]) -> str:
    lower = {h.strip().lstrip("\ufeff").lower() for h in header}
    if "eid" in lower and "source title" in lower:
        return "Scopus"
    if "ut (unique wos id)" in lower or ("ut" in lower and "pt" in lower and "so" in lower):
        return "Web of Science"
    return ""


def _scopus_authors(full: str, short: str) -> list[str]:
    if full:  # "Smith, John (12345); Doe, Anna (678)"
        return [re.sub(r"\s*\(\d+\)\s*$", "", a) for a in split_author_string(full)]
    return split_author_string(short)


def parse_table(text: str, source_db: str = "", delimiter: str | None = None) -> list[Record]:
    first = text.lstrip("\ufeff").split("\n", 1)[0]
    if delimiter is None:
        delimiter = "\t" if first.count("\t") > first.count(",") else ","
    # WoS tab-delimited exports contain unescaped quotes: never treat quotes specially for tabs.
    kwargs = {"quoting": csv.QUOTE_NONE} if delimiter == "\t" else {}
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter, **kwargs))
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    cmap = _header_map(header)
    if "title" not in cmap:
        raise ValueError("No title column found; headers: " + ", ".join(header[:12]))
    flavour = detect_csv_flavour(header)
    source_db = source_db or flavour
    records = []
    for cells in body:
        if not any(c.strip() for c in cells):
            continue

        def g(key: str) -> str:
            i = cmap.get(key)
            return cells[i].strip().strip('"') if i is not None and i < len(cells) else ""

        r = Record(source_db=source_db)
        r.title = clean_text(g("title"))
        r.abstract = clean_abstract(g("abstract"))
        r.authors = _scopus_authors(g("authors_full") if flavour == "Scopus" else g("authors_full"),
                                    g("authors"))
        r.year = parse_year(g("year"))
        r.doi = normalize_doi(g("doi"))
        r.journal = clean_text(g("journal"))
        r.volume, r.issue = g("volume"), g("issue")
        r.start_page, r.end_page = g("start_page"), g("end_page")
        r.keywords = split_author_string(g("keywords"))
        r.doc_type = clean_text(g("doc_type"))
        r.language = clean_text(g("language"))
        r.url = g("url")
        r.accession = g("accession")
        records.append(r)
    return records


# ---------------------------------------------------------------- PubMed / MEDLINE (.nbib)
def parse_nbib(text: str, source_db: str = "PubMed") -> list[Record]:
    records, cur, tag = [], [], None
    entries: list[list[tuple[str, str]]] = []
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9 ]{0,3}?)\s*- (.*)$", line)
        if m:
            tag = m.group(1).strip()
            if tag == "PMID" and cur:
                entries.append(cur)
                cur = []
            cur.append((tag, m.group(2)))
        elif line.startswith("      ") and cur:
            t, v = cur[-1]
            cur[-1] = (t, v + " " + line.strip())
        elif not line.strip() and cur and any(t == "PMID" for t, _ in cur):
            pass
    if cur:
        entries.append(cur)
    for e in entries:
        r = Record(source_db=source_db)
        fau, au = [], []
        for t, v in e:
            if t == "PMID":
                r.accession = v.strip()
            elif t == "TI" and not r.title:
                r.title = clean_text(v)
            elif t == "AB" and not r.abstract:
                r.abstract = clean_abstract(v)
            elif t == "FAU":
                fau.append(clean_text(v))
            elif t == "AU":
                au.append(clean_text(v))
            elif t == "DP" and r.year is None:
                r.year = parse_year(v)
            elif t == "JT":
                r.journal = clean_text(v)
            elif t == "TA" and not r.journal:
                r.journal = clean_text(v)
            elif t == "VI":
                r.volume = v.strip()
            elif t == "IP":
                r.issue = v.strip()
            elif t == "PG":
                r.start_page, r.end_page = normalize_pages(v)
            elif t in ("AID", "LID") and "[doi]" in v and not r.doi:
                r.doi = normalize_doi(v.replace("[doi]", ""))
            elif t == "OT":
                r.keywords.append(clean_text(v))
            elif t == "PT" and not r.doc_type:
                r.doc_type = clean_text(v)
            elif t == "LA":
                r.language = clean_text(v)
        r.authors = fau or au
        records.append(r)
    return records


# ---------------------------------------------------------------- dispatch
def detect_format(path: str | Path, text: str | None = None) -> str:
    ext = Path(path).suffix.lower()
    if ext in (".ris",):
        return "ris"
    if ext in (".bib", ".bibtex"):
        return "bibtex"
    if ext in (".nbib",):
        return "nbib"
    if ext in (".csv", ".tsv"):
        return "table"
    text = text if text is not None else read_text(path)
    head = text.lstrip("\ufeff").lstrip()[:2000]
    if re.match(r"TY  ?- ", head):
        return "ris"
    if head.startswith("@"):
        return "bibtex"
    if head.startswith("PMID-") or "\nPMID- " in head:
        return "nbib"
    if "\t" in head.split("\n", 1)[0] or "," in head.split("\n", 1)[0]:
        return "table"
    raise ValueError(f"Cannot detect format of {path}")


def read_file(path: str | Path, source_db: str = "", fmt: str | None = None) -> list[Record]:
    text = read_text(path)
    fmt = fmt or detect_format(path, text)
    if fmt == "ris":
        recs = parse_ris(text, source_db)
    elif fmt == "bibtex":
        recs = parse_bibtex(text, source_db)
    elif fmt == "nbib":
        recs = parse_nbib(text, source_db or "PubMed")
    elif fmt == "table":
        recs = parse_table(text, source_db)
    else:
        raise ValueError(f"Unknown format {fmt!r}")
    for i, r in enumerate(recs):
        r.row = i
        if not r.source_db:
            r.source_db = source_db or Path(path).stem
    return recs
