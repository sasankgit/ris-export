# Reference Intake for Covidence

Prepare citation exports for title and abstract screening in Covidence. The React interface and Python `bulkrefs` engine run as one app. Files are processed by the machine running the Python server.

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

## Deploy on Vercel

Select the `covidence-bulkimport` folder as the project root, or leave the root blank if the Git repository starts at this folder. The included `vercel.json` selects the Vite preset, `npm run build`, and the `dist` output directory. Vercel deploys the Python Functions in `api/` alongside the frontend. Vercel invokes those functions per request and does not need an `npm start` command.

After redeploying, check that the top bar shows **v0.3.0** and that `/api/health` returns `{"status":"ok","version":"0.3.0","runtime":"vercel"}`. Try the sample batch, then confirm the ZIP and individual RIS downloads work.

The Vercel mode keeps requests and ZIP responses below 4 MB to fit the default Functions limit. Its results stay in the browser until the page closes or reloads. For larger batches, use the local or long-running Python deployment described below.

## Deploy as a long-running Python service

Use this folder as the root of a service with Node.js at build time and Python at runtime.

- **Build command:** `npm ci && npm run build`
- **Start command:** `npm start`
- **Environment variable:** Set `BULKREFS_PUBLIC_ORIGIN` to the browser address, such as `https://references.example.org`, without a path.

The runtime needs the built `dist/`, `server.py`, `package.json`, and bundled `bulkrefs/`. It serves the frontend and `/api` together. With the public origin set, the server listens on all interfaces. It uses the host’s `PORT` when provided, with 8765 as the default. A reverse proxy can forward requests to a local-only server started with `python server.py --serve --host 127.0.0.1`. Keep the public origin set and forward both page and API requests.

To check a deployment, compare the version in the top bar with the version at `/api/health` on the same address. A working backend returns JSON such as `{"status":"ok","version":"0.3.0"}`. If the versions differ, rebuild and redeploy both from the same release. If the health URL returns a web page or a 404, check that the deployment routes `/api` to the Python service.

## Prepare an import

1. Export citation metadata from each database. Include abstracts and DOIs where available.
2. Add up to 32 exports totaling 95 MiB or less. The app accepts RIS, BibTeX, PubMed NBIB, Scopus CSV, Web of Science tab-delimited exports and compatible CSV/TSV files.
3. Confirm each file’s source. Optionally record the exact query, search date, and database hit count for the batch. Put the preferred source first when overlapping records should be attributed to it.
4. Select **Prepare import files**. Review read, duplicate and retained counts, missing metadata, and export-count warnings.
5. Download the individual RIS files. In Covidence, go to **Import**, choose the screening stage and source, and import one file at a time. Test a small batch in a Covidence test review before processing the production review.

**Try a sample batch** runs synthetic records with known overlaps. The ZIP holds the RIS files, two search logs, a deduplication report, and PRISMA-oriented counts. Keep it with the review’s search records. ZIP files need to be unpacked before importing the RIS files. Each RIS batch contains at most 15,000 references and is capped at 45 MiB on a long-running service. Local and long-running results expire after 30 minutes. Clear results to remove them sooner.

See [Covidence’s import instructions](https://support.covidence.org/help/study-imports) and the [bulkrefs README](bulkrefs/README.md) for database exports and optional command-line API fetchers.

