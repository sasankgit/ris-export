"""Dedup report and PRISMA-oriented search log."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .dedupe import DedupResult


@dataclass
class InputSpec:
    path: str
    database: str = ""
    query: str = ""
    search_date: str = ""
    reported_hits: int | None = None  # hit count shown by the database UI/API, if known
    fmt: str | None = None
    notes: str = ""


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_dedup_report(result: DedupResult, path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cluster", "method", "min_title_similarity", "n_records", "kept_source",
                    "doi", "year", "title", "members(source|row|title|doi)"])
        for c in result.clusters:
            kept = c.members[0]
            members = " || ".join(f"{m.source_db}|{m.row}|{m.title[:80]}|{m.doi}" for m in c.members)
            w.writerow([c.cluster_id, "+".join(c.methods), f"{c.min_score:.1f}", len(c.members),
                        kept.source_db, kept.doi, kept.year or "", kept.title, members])


def build_search_log(specs: list[InputSpec], counts: list[int], result: DedupResult) -> list[dict]:
    unique_by_input: dict[int, int] = {}
    for r in result.unique:
        unique_by_input[r.input_index] = unique_by_input.get(r.input_index, 0) + 1
    rows = []
    for i, (s, n) in enumerate(zip(specs, counts)):
        u = unique_by_input.get(i, 0)
        warn = ""
        if s.reported_hits is not None and s.reported_hits != n:
            warn = (f"MISMATCH: database reported {s.reported_hits} hits but {n} records were read "
                    "(export cap or truncated file?)")
        rows.append({
            "database": s.database, "query": s.query or "NOT RECORDED",
            "search_date": s.search_date or "NOT RECORDED",
            "reported_hits": "" if s.reported_hits is None else s.reported_hits,
            "records_read": n, "duplicates_removed": n - u, "unique_contributed": u,
            "input_file": Path(s.path).name, "input_sha256": sha256(s.path),
            "warning": warn, "notes": s.notes,
        })
    rows.append({
        "database": "TOTAL", "query": "", "search_date": "",
        "reported_hits": "", "records_read": sum(counts),
        "duplicates_removed": result.duplicates_removed,
        "unique_contributed": len(result.unique), "input_file": "", "input_sha256": "",
        "warning": "", "notes": f"bulkrefs {__version__}; processed {dt.datetime.now().isoformat(timespec='seconds')}",
    })
    return rows


def write_search_log(rows: list[dict], csv_path: str | Path, json_path: str | Path) -> None:
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    Path(json_path).write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
