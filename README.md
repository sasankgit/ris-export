# Reference Intake for Covidence

Prepare citation exports for title and abstract screening in Covidence. The React interface runs with the task’s Python `bulkrefs` engine. Files are processed on the same computer as the app.

## Start the app

From this folder, use Node.js and Python 3.10 or newer.

```powershell
npm install
npm run dev
```

Open the local URL printed by Vite. The command starts the frontend and Python server together. Set `BULKREFS_API_PORT` if port 8765 is in use. Set `PYTHON` to the executable path if the development launcher should use a different Python installation. The bundled `bulkrefs/` directory contains the processing code and sample data. Upload, merge, and export work with the Python standard library. The optional [Python requirements](bulkrefs/requirements.txt) enable faster fuzzy matching, API fetchers, and the pytest suite.

To run the built app:

```powershell
npm run build
npm start
```

Open http://127.0.0.1:8765. Both commands bind to the local computer.

Use this whole folder as the deployment root. Build the frontend with Node.js, then run the Python server with the built `dist/`, `server.py`, and bundled `bulkrefs/` in place. The Python server serves the frontend and the `/api` routes together. A static host serving only `dist/` cannot process imports.

## Prepare an import

1. Export citation metadata from each database. Include abstracts and DOIs where available.
2. Add up to 32 exports totaling 95 MiB or less. The app accepts RIS, BibTeX, PubMed NBIB, Scopus CSV, Web of Science tab-delimited exports and compatible CSV/TSV files.
3. Confirm each file’s source. Optionally record the exact query, search date, and database hit count for the batch. Put the preferred source first when overlapping records should be attributed to it.
4. Select **Prepare import files**. Review read, duplicate and retained counts, missing metadata, and export-count warnings.
5. Download the individual RIS files. In Covidence, go to **Import**, choose the screening stage and source, and import one file at a time. Test a small batch in a Covidence test review before processing the production review.

**Try a sample batch** runs synthetic records with known overlaps. The ZIP holds the RIS files, two search logs, a deduplication report, and PRISMA-oriented counts. Keep it with the review’s search records. ZIP files need to be unpacked before importing the RIS files. Each RIS batch contains at most 15,000 references and is capped at 45 MiB. Results expire after 30 minutes. Clear results to remove them sooner.

See [Covidence’s import instructions](https://support.covidence.org/help/study-imports) and the [bulkrefs README](bulkrefs/README.md) for database exports and optional command-line API fetchers.

