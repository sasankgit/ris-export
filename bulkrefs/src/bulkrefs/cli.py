"""Command line interface: python -m bulkrefs {merge,fetch-openalex,fetch-scopus}."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from . import __version__
from .api import fetch_openalex, fetch_scopus
from .dedupe import DedupConfig, deduplicate
from .readers import read_file
from .report import InputSpec, build_search_log, write_dedup_report, write_search_log
from .writer import DEFAULT_MAX_BYTES, DEFAULT_MAX_RECORDS, record_to_ris, write_ris_split


def load_specs(manifest: str | None, inputs: list[str]) -> list[InputSpec]:
    specs: list[InputSpec] = []
    if manifest:
        base = Path(manifest).parent
        for item in json.loads(Path(manifest).read_text(encoding="utf-8"))["inputs"]:
            item = dict(item)
            p = Path(item["path"])
            item["path"] = str(p if p.is_absolute() else base / p)
            specs.append(InputSpec(**item))
    for raw in inputs:
        path, _, db = raw.partition("::")
        specs.append(InputSpec(path=path, database=db))
    for s in specs:  # sidecar written by the fetch commands supplies query/date/hits
        side = Path(s.path + ".search.json")
        if side.exists():
            meta = json.loads(side.read_text(encoding="utf-8"))
            s.database = s.database or meta.get("database", "")
            s.query = s.query or meta.get("query", "")
            s.search_date = s.search_date or meta.get("search_date", "")
            if s.reported_hits is None:
                s.reported_hits = meta.get("reported_hits")
    return specs


def run_merge(specs, outdir, max_mb, max_records, cfg, prefix="covidence"):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    all_records, counts = [], []
    for i, s in enumerate(specs):
        recs = read_file(s.path, s.database, s.fmt)
        for r in recs:
            r.input_index = i
            if not s.database:
                s.database = r.source_db
        counts.append(len(recs))
        all_records += recs
    result = deduplicate(all_records, cfg)
    files = write_ris_split(result.unique, outdir, prefix, int(max_mb * 1024 * 1024), max_records)
    write_dedup_report(result, outdir / "dedup_report.csv")
    rows = build_search_log(specs, counts, result)
    write_search_log(rows, outdir / "search_log.csv", outdir / "search_log.json")
    return result, files, rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bulkrefs", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("merge", help="merge exports, deduplicate, write Covidence RIS")
    m.add_argument("--manifest", help="JSON manifest listing inputs, queries, dates")
    m.add_argument("-i", "--input", action="append", default=[], help="file::Database name")
    m.add_argument("--outdir", default="out")
    m.add_argument("--max-mb", type=float, default=DEFAULT_MAX_BYTES / 1048576,
                   help="max size per RIS file in MB (Covidence limit 50; default 45)")
    m.add_argument("--max-records", type=int, default=DEFAULT_MAX_RECORDS)
    m.add_argument("--title-threshold", type=float, default=93.0)
    m.add_argument("--year-tolerance", type=int, default=1)

    for name in ("fetch-openalex", "fetch-scopus"):
        f = sub.add_parser(name)
        f.add_argument("--query", required=True)
        f.add_argument("--out", required=True, help="output RIS path")
        f.add_argument("--max-records", type=int, default=None)
        if name == "fetch-openalex":
            f.add_argument("--filter", default="", help="extra OpenAlex filter, e.g. publication_year:>2009")
    a = ap.parse_args(argv)

    if a.cmd == "merge":
        specs = load_specs(a.manifest, a.input)
        if not specs:
            ap.error("give --manifest or at least one -i file::Database")
        cfg = DedupConfig(title_threshold=a.title_threshold, year_tolerance=a.year_tolerance)
        result, files, rows = run_merge(specs, a.outdir, a.max_mb, a.max_records, cfg)
        print(f"read {result.total_in} records, {len(result.unique)} unique, "
              f"{result.duplicates_removed} duplicates removed")
        for f in files:
            print(f"  wrote {f['path']}  ({f['records']} records, {f['bytes']} bytes)")
        for r in rows:
            if r["warning"]:
                print("WARNING:", r["database"], r["warning"], file=sys.stderr)
        return 0

    if a.cmd == "fetch-openalex":
        recs, total = fetch_openalex(a.query, a.filter, a.max_records)
        db = "OpenAlex"
    else:
        recs, total = fetch_scopus(a.query, max_records=a.max_records)
        db = "Scopus"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as fh:  # one file; check size vs 50 MB
        for r in recs:
            fh.write(record_to_ris(r))
    Path(a.out + ".search.json").write_text(json.dumps({
        "database": db, "query": a.query + (f" [filter: {a.filter}]" if getattr(a, "filter", "") else ""),
        "search_date": dt.date.today().isoformat(), "reported_hits": total}, indent=2), encoding="utf-8")
    print(f"fetched {len(recs)} of {total} reported hits -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
