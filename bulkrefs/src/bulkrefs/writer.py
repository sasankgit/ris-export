"""Covidence-ready RIS writer with size/record-count splitting."""
from __future__ import annotations

import re
from pathlib import Path

from .models import Record
from .normalize import clean_text

DEFAULT_MAX_BYTES = 45 * 1024 * 1024  # Covidence limit is 50 MB; keep a safety margin
DEFAULT_MAX_RECORDS = 15000  # Covidence advises batches of <=15,000 references


def _ris_type(r: Record) -> str:
    t = r.doc_type.lower()
    if "conference" in t or "proceeding" in t:
        return "CPAPER"
    if "chapter" in t:
        return "CHAP"
    if "book" in t and "review" not in t:
        return "BOOK"
    if "thesis" in t:
        return "THES"
    return "JOUR" if r.journal or not t else "GEN"


def _v(value: str) -> str:
    """Single-line value; RIS values must not contain line breaks."""
    return clean_text(value).replace('"', "'") if value else ""


def record_to_ris(r: Record) -> str:
    ty = _ris_type(r)
    lines = [f"TY  - {ty}"]

    def add(tag: str, val: str):
        val = _v(val)
        if val:
            lines.append(f"{tag}  - {val}")

    add("TI", r.title or "[No title]")
    for a in r.authors:
        add("AU", a)
    if r.year:
        add("PY", str(r.year))
    add("AB", r.abstract)
    add("DO", r.doi)
    add("JO" if ty == "JOUR" else "T2", r.journal)
    add("VL", r.volume)
    add("IS", r.issue)
    add("SP", r.start_page)
    add("EP", r.end_page)
    for k in r.keywords:
        add("KW", k)
    add("UR", r.url or (f"https://doi.org/{r.doi}" if r.doi else ""))
    add("AN", r.accession)
    add("LA", r.language)
    add("DB", r.source_db)
    srcs = r.sources or ([r.source_db] if r.source_db else [])
    add("N1", "Found in: " + "; ".join(srcs))
    lines.append("ER  - ")
    return "\r\n".join(lines) + "\r\n\r\n"


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "unknown"


def write_ris_split(records: list[Record], outdir: str | Path, prefix: str = "covidence",
                    max_bytes: int = DEFAULT_MAX_BYTES, max_records: int = DEFAULT_MAX_RECORDS,
                    by_source: bool = True) -> list[dict]:
    """Write records to RIS files; returns [{path, source, records, bytes}]."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    groups: dict[str, list[Record]] = {}
    for r in records:
        groups.setdefault(r.source_db if by_source else "all", []).append(r)
    written = []
    used_names = set()
    for source, recs in groups.items():
        part, buf, size, count = 1, [], 0, 0
        source_name = _safe(source)
        unique_name = source_name
        suffix = 2
        while unique_name.casefold() in used_names:
            unique_name = f"{source_name}_{suffix}"
            suffix += 1
        used_names.add(unique_name.casefold())

        def flush():
            nonlocal part, buf, size, count
            if not buf:
                return
            path = outdir / f"{prefix}_{unique_name}_{part:03d}.ris"
            path.write_bytes("".join(buf).encode("utf-8"))
            written.append({"path": str(path), "source": source, "records": count, "bytes": size})
            part, buf, size, count = part + 1, [], 0, 0

        for r in recs:
            chunk = record_to_ris(r)
            n = len(chunk.encode("utf-8"))
            if buf and (size + n > max_bytes or count + 1 > max_records):
                flush()
            buf.append(chunk)
            size += n
            count += 1
        flush()
    return written
