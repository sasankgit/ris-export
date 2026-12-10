# bulkrefs: database exports -> deduplicated, Covidence-ready RIS

Replaces `database -> export -> Zotero -> Covidence` with one command. Read `AGENTS.md` for project context and
`docs/tool_survey.md` for the tool comparison and Covidence specs.

## What it does
1. Reads exports: RIS, BibTeX, Scopus CSV, Web of Science tab-delimited (or CSV), PubMed `.nbib`.
2. Normalises title, abstract, authors, year, DOI, journal, keywords and tags each record with its source database.
3. Deduplicates: exact DOI, then normalised title + year (within 1) + first author (fuzzy). Records with two different DOIs are never merged.
4. Writes RIS split into files below a size and record cap, one set of files per source database (so the Covidence "Source" can be set per file). A record found in several databases goes to the first database in your input order and lists all of them in a `N1` note.
5. Writes `dedup_report.csv` and `search_log.csv/.json` (database, query, date, reported hits, records read, duplicates removed, unique contributed, input file SHA-256) for PRISMA.

## Install and run
```
pip install -r requirements.txt
cp data/manifest.json my_manifest.json     # edit: paths, database, query, search_date, reported_hits
PYTHONPATH=src python -m bulkrefs merge --manifest my_manifest.json --outdir out
```
Quick form without a manifest (query/date then show as NOT RECORDED in the log):
`PYTHONPATH=src python -m bulkrefs merge -i scopus.csv::Scopus -i wos.txt::"Web of Science" --outdir out`

Options: `--max-mb` (default 45; Covidence limit is 50), `--max-records` (default 15000, Covidence's advised batch size),
`--title-threshold` (default 93), `--year-tolerance` (default 1). Use a tiny `--max-mb 0.001` to test splitting.

Put the number of hits shown by the database as `reported_hits`; the log prints a MISMATCH warning if the file has a
different count (typical for export caps). The sample manifest contains a deliberate mismatch for ACM.

## Export tips
- Scopus: export CSV with all fields incl. abstract, or RIS; max 20,000 per export, split by date range beyond that.
- Web of Science: export "Full Record" (not minimal) as tab-delimited or RIS, in record ranges below the cap.
- Keep the exact query string and the date you ran it in the manifest.

## Optional API fetch (not run live in development)
```
export SCOPUS_API_KEY=...        # never commit; needs ETH API entitlement; SCOPUS_INSTTOKEN optional
PYTHONPATH=src python -m bulkrefs fetch-scopus --query 'TITLE-ABS-KEY(...)' --out data/scopus_api.ris
export OPENALEX_API_KEY=...
PYTHONPATH=src python -m bulkrefs fetch-openalex --query '"social robot" AND tutor' --filter 'publication_year:>2009' --out data/openalex.ris
```
Each writes the RIS plus `<file>.search.json` (query, date, reported hits) which `merge` picks up automatically. Output is one file; check it is below 50 MB.
Confirm quotas and terms first (see survey). OpenAlex queries need translating from Scopus syntax.

## Tests
`python -m pytest -q` (17 tests, synthetic data in `data/`, all titles/authors are invented).
API modules are tested with mocked HTTP responses only; **no live API call, no real Covidence upload has been made.**

## Known limits
- Rule-based dedupe validated only on small synthetic samples and a synthetic 22,000-record timing run; review `dedup_report.csv` on real data and tune the threshold.
- Covidence's RIS field mapping is undocumented in its help pages: do a first import in a Covidence test project and check title, abstract, authors, year, DOI, journal and source.
- Very common first-author surnames create large comparison blocks (slower, still fine at tens of thousands).
