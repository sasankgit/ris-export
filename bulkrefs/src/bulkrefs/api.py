"""Optional API fetchers for OpenAlex and Scopus.

Keys come ONLY from environment variables (OPENALEX_API_KEY, SCOPUS_API_KEY,
optionally SCOPUS_INSTTOKEN). Nothing is hardcoded. These functions were
unit-tested against mocked HTTP responses only; they have not been run against the
live services (see README).
"""
from __future__ import annotations

import os
import time

from .models import Record
from .normalize import clean_abstract, clean_text, normalize_doi, normalize_pages, parse_year

OPENALEX_URL = "https://api.openalex.org/works"
SCOPUS_URL = "https://api.elsevier.com/content/search/scopus"


def _http_get(url, params=None, headers=None):
    import requests

    for attempt in range(5):
        resp = requests.get(url, params=params, headers=headers, timeout=60)
        if resp.status_code in (429, 500, 502, 503):
            time.sleep(2 ** attempt)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Giving up on {url} after repeated {resp.status_code} responses")


def abstract_from_inverted_index(inv: dict | None) -> str:
    if not inv:
        return ""
    words = {}
    for word, positions in inv.items():
        for p in positions:
            words[p] = word
    return " ".join(words[i] for i in sorted(words))


def openalex_work_to_record(w: dict) -> Record:
    loc = (w.get("primary_location") or {}).get("source") or {}
    biblio = w.get("biblio") or {}
    r = Record(source_db="OpenAlex")
    r.title = clean_text(w.get("display_name") or w.get("title"))
    r.abstract = clean_abstract(abstract_from_inverted_index(w.get("abstract_inverted_index")))
    for a in w.get("authorships") or []:
        name = clean_text((a.get("author") or {}).get("display_name"))
        if name:
            parts = name.rsplit(" ", 1)
            r.authors.append(f"{parts[1]}, {parts[0]}" if len(parts) == 2 else name)
    r.year = parse_year(w.get("publication_year"))
    r.doi = normalize_doi(w.get("doi"))
    r.journal = clean_text(loc.get("display_name"))
    r.volume, r.issue = biblio.get("volume") or "", biblio.get("issue") or ""
    r.start_page, r.end_page = biblio.get("first_page") or "", biblio.get("last_page") or ""
    r.keywords = [clean_text(k.get("display_name")) for k in (w.get("keywords") or []) if k.get("display_name")]
    r.doc_type = w.get("type") or ""
    r.language = w.get("language") or ""
    r.accession = (w.get("id") or "").rsplit("/", 1)[-1]
    r.url = w.get("doi") or w.get("id") or ""
    return r


def fetch_openalex(search_filter: str, extra_filter: str = "", max_records: int | None = None,
                   http_get=_http_get, env=os.environ) -> tuple[list[Record], int]:
    """Cursor-page through works matching title_and_abstract.search:<search_filter>.

    Returns (records, total_hits_reported_by_api). OpenAlex query syntax differs from
    Scopus; translate the protocol string first and record the translated string.
    """
    flt = f"title_and_abstract.search:{search_filter}"
    if extra_filter:
        flt += "," + extra_filter
    params = {"filter": flt, "per_page": 100, "cursor": "*",
              "select": "id,doi,display_name,publication_year,authorships,abstract_inverted_index,"
                        "primary_location,biblio,keywords,type,language"}
    key = env.get("OPENALEX_API_KEY")
    if key:
        params["api_key"] = key
    records, total = [], 0
    while params["cursor"]:
        data = http_get(OPENALEX_URL, params=params)
        total = (data.get("meta") or {}).get("count", total)
        for w in data.get("results", []):
            records.append(openalex_work_to_record(w))
            if max_records and len(records) >= max_records:
                return records, total
        params["cursor"] = (data.get("meta") or {}).get("next_cursor")
        if not data.get("results"):
            break
        time.sleep(0.05)
    return records, total


def scopus_entry_to_record(e: dict) -> Record:
    r = Record(source_db="Scopus")
    r.title = clean_text(e.get("dc:title"))
    r.abstract = clean_abstract(e.get("dc:description"))
    auth = e.get("author")
    if isinstance(auth, list) and auth:
        for a in auth:
            name = clean_text(a.get("authname"))
            if name:
                r.authors.append(name)
    elif e.get("dc:creator"):
        r.authors = [clean_text(e["dc:creator"])]  # STANDARD view: first author only
    r.year = parse_year(e.get("prism:coverDate"))
    r.doi = normalize_doi(e.get("prism:doi"))
    r.journal = clean_text(e.get("prism:publicationName"))
    r.volume = e.get("prism:volume") or ""
    r.issue = e.get("prism:issueIdentifier") or ""
    r.start_page, r.end_page = normalize_pages(e.get("prism:pageRange"))
    kw = e.get("authkeywords") or ""
    r.keywords = [k.strip() for k in kw.split("|") if k.strip()]
    r.doc_type = e.get("subtypeDescription") or ""
    r.accession = e.get("eid") or ""
    return r


def fetch_scopus(query: str, view: str = "COMPLETE", max_records: int | None = None,
                 http_get=_http_get, env=os.environ) -> tuple[list[Record], int]:
    """Cursor-paginated Scopus Search API fetch. Requires SCOPUS_API_KEY (institutional access)."""
    key = env.get("SCOPUS_API_KEY")
    if not key:
        raise RuntimeError("Set the SCOPUS_API_KEY environment variable (never hardcode it).")
    headers = {"X-ELS-APIKey": key, "Accept": "application/json"}
    if env.get("SCOPUS_INSTTOKEN"):
        headers["X-ELS-Insttoken"] = env["SCOPUS_INSTTOKEN"]
    count = 25 if view in ("COMPLETE",) else 200
    params = {"query": query, "view": view, "count": count, "cursor": "*"}
    records, total = [], 0
    while True:
        data = http_get(SCOPUS_URL, params=params, headers=headers)["search-results"]
        total = int(data.get("opensearch:totalResults", total) or 0)
        entries = [e for e in data.get("entry", []) if "error" not in e]
        for e in entries:
            records.append(scopus_entry_to_record(e))
            if max_records and len(records) >= max_records:
                return records, total
        nxt = (data.get("cursor") or {}).get("@next")
        if not entries or not nxt:
            break
        params["cursor"] = nxt
        time.sleep(0.15)  # stay under 9 requests/second
    return records, total
