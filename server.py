"""Covidence batch builder and optional same-origin frontend server."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

APP = Path(__file__).resolve().parent
APP_VERSION = json.loads((APP / "package.json").read_text(encoding="utf-8"))["version"]
BULKREFS = APP / "bulkrefs"
sys.path.insert(0, str(BULKREFS / "src"))

from bulkrefs.cli import load_specs, run_merge
from bulkrefs.dedupe import DedupConfig
from bulkrefs.report import InputSpec
from bulkrefs.writer import DEFAULT_MAX_BYTES, DEFAULT_MAX_RECORDS

MAX_UPLOAD = 96 * 1024 * 1024
MAX_FILES = 32
BATCH_TTL = 30 * 60
MAX_BATCHES = 8
EXTENSIONS = {".ris", ".bib", ".bibtex", ".nbib", ".csv", ".tsv", ".txt"}
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
log = logging.getLogger(__name__)


class BadRequest(ValueError):
    pass


def validate_input(item, name):
    if not isinstance(item, dict):
        raise BadRequest("The file details have an invalid format.")
    database = item.get("database", "")
    query = item.get("query", "")
    search_date = item.get("searchDate", "")
    hits = item.get("reportedHits")
    for value, limit, label in (
        (database, 80, "Database"), (query, 32768, "Search query"), (search_date, 10, "Search date")
    ):
        if not isinstance(value, str) or len(value) > limit or "\x00" in value:
            raise BadRequest(f"{name}: {label} is invalid or too long.")
    if not database.strip():
        raise BadRequest(f"{name}: Enter a source database.")
    if search_date:
        try:
            if dt.date.fromisoformat(search_date).isoformat() != search_date:
                raise ValueError
        except ValueError as error:
            raise BadRequest(f"{name}: Enter a valid search date.") from error
    if hits is not None and (type(hits) is not int or not 0 <= hits <= 9_007_199_254_740_991):
        raise BadRequest(f"{name}: Reported hits must be a nonnegative whole number.")
    return database.strip(), query.strip(), search_date, hits


def upload_specs(content_type, payload, directory):
    if len(content_type) > 1024 or "\r" in content_type or "\n" in content_type:
        raise BadRequest("Invalid upload headers.")
    headers = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii")
    message = BytesParser(policy=policy.default).parsebytes(headers + payload)
    if message.get_content_type() != "multipart/form-data" or not message.is_multipart():
        raise BadRequest("Choose one or more database export files.")
    manifest = None
    uploads = []
    for part in message.iter_parts():
        name = part.get_param("name", header="Content-Disposition")
        if name == "metadata" and manifest is None and not part.get_filename():
            body = part.get_payload(decode=True)
            if body is None or len(body) > MAX_FILES * 33_000:
                raise BadRequest("The file details are too large.")
            try:
                manifest = json.loads(body)
            except (ValueError, UnicodeError) as error:
                raise BadRequest("Could not read the file details.") from error
        elif name == "files" and part.get_filename() and len(uploads) < MAX_FILES:
            uploads.append(part)
        else:
            raise BadRequest(f"Upload up to {MAX_FILES} files with their source details.")
    if message.defects or not uploads or not isinstance(manifest, list) or len(uploads) != len(manifest):
        raise BadRequest("The uploaded files and source details do not match.")
    specs = []
    for index, (part, item) in enumerate(zip(uploads, manifest, strict=True)):
        name = re.split(r"[/\\]", part.get_filename())[-1].strip()
        if len(name) > 180 or any(ord(char) < 32 for char in name) or re.search(r'[<>:"|?*]', name):
            raise BadRequest("Use an export filename under 180 characters with no special path characters.")
        if Path(name).suffix.lower() not in EXTENSIONS:
            raise BadRequest(f"{name}: Upload RIS, BibTeX, PubMed NBIB, CSV, TSV or plain-text exports.")
        content = part.get_payload(decode=True)
        if not content:
            raise BadRequest(f"{name}: This file is empty.")
        database, query, search_date, hits = validate_input(item, name)
        input_folder = directory / f"input-{index}"
        input_folder.mkdir()
        filename = input_folder / name
        try:
            filename.write_bytes(content)
        except OSError as error:
            raise BadRequest(f"{name}: Rename this file and try again.") from error
        specs.append(InputSpec(str(filename), database, query, search_date, hits))
    return specs


def read_upload(handler, directory, max_bytes):
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as error:
        raise BadRequest("Invalid upload length.") from error
    if not 0 < length <= max_bytes:
        raise BadRequest("The upload is empty or exceeds this deployment’s request limit.")
    payload = handler.rfile.read(length)
    if len(payload) != length:
        raise BadRequest("The upload ended before all files arrived.")
    return upload_specs(handler.headers.get("Content-Type", ""), payload, directory)


def protect_spreadsheet_cells(path):
    """Keep CSV logs safe to open when an imported value resembles a formula."""
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        for row in rows:
            writer.writerow(
                "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
                for value in row
            )


def build_batch(specs, directory):
    output = directory / "output"
    try:
        result, files, rows = run_merge(
            specs, output, DEFAULT_MAX_BYTES / 1048576, DEFAULT_MAX_RECORDS, DedupConfig()
        )
    except (ValueError, UnicodeError, csv.Error) as error:
        raise BadRequest(f"Could not read one of the exports. {error}") from error
    for row in rows[:-1]:
        if not row["records_read"]:
            raise BadRequest(f"{row['input_file']}: No references could be read. Export the full citation records and try again.")
    if any(file["bytes"] > DEFAULT_MAX_BYTES for file in files):
        raise BadRequest("A single reference is too large to fit in a Covidence RIS batch.")

    for name in ("search_log.csv", "dedup_report.csv"):
        protect_spreadsheet_cells(output / name)

    counts = {
        "records_read": result.total_in,
        "duplicates_removed": result.duplicates_removed,
        "unique_contributed": len(result.unique),
        "sources": {},
    }
    for row in rows[:-1]:
        source = counts["sources"].setdefault(
            row["database"], dict(records_read=0, duplicates_removed=0, unique_contributed=0)
        )
        for field in source:
            source[field] += row[field]
    (output / "prisma_counts.json").write_text(json.dumps(counts, ensure_ascii=False, indent=2), encoding="utf-8")
    with ZipFile(output / "covidence-import.zip", "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for file in files:
            archive.write(file["path"], f"covidence_import/{Path(file['path']).name}")
        for name in ("search_log.csv", "search_log.json", "dedup_report.csv", "prisma_counts.json"):
            archive.write(output / name, name)

    # Uploads are no longer needed after the search log records their hashes.
    for folder in directory.glob("input-*"):
        shutil.rmtree(folder)
    artifacts = [
        {**file, "name": Path(file["path"]).name}
        for file in files
    ]
    for artifact in artifacts:
        del artifact["path"]
    return {
        "counts": counts,
        "files": artifacts,
        "inputs": rows[:-1],
        "missing": {
            "abstracts": sum(not record.abstract for record in result.unique),
            "dois": sum(not record.doi for record in result.unique),
        },
    }


class Batches:
    def __init__(self, root):
        self.root = root
        self.expiry = {}
        self.lock = threading.Lock()

    def prune(self):
        for key, until in list(self.expiry.items()):
            if until <= time.monotonic():
                try:
                    shutil.rmtree(self.root / key)
                except OSError:
                    continue
                del self.expiry[key]

    @contextmanager
    def create(self):
        key = uuid.uuid4().hex
        with self.lock:
            self.prune()
            if len(self.expiry) >= MAX_BATCHES:
                raise BadRequest("This session has several saved batches. Remove an old batch or restart the local app.")
            directory = self.root / key
            directory.mkdir()
            self.expiry[key] = float("inf")
        try:
            yield key, directory
        except BaseException:
            with self.lock:
                shutil.rmtree(directory, ignore_errors=True)
                self.expiry.pop(key, None)
            raise
        with self.lock:
            self.expiry[key] = time.monotonic() + BATCH_TTL

    def open_file(self, key, name):
        with self.lock:
            self.prune()
            if key not in self.expiry:
                raise FileNotFoundError
            return (self.root / key / "output" / name).open("rb")

    def discard(self, key):
        with self.lock:
            if self.expiry.get(key, float("inf")) == float("inf"):
                return
            shutil.rmtree(self.root / key, ignore_errors=True)
            self.expiry[key] = 0
            if not (self.root / key).exists():
                del self.expiry[key]


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(120)
        super().setup()

    def send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        is_api = urlsplit(self.path).path.startswith("/api/")
        public_origin = self.server.public_origin
        public_host = urlsplit(public_origin).hostname if public_origin else None
        try:
            host = urlsplit("//" + self.headers.get("Host", "")).hostname
            origin = self.headers.get("Origin")
            if public_origin:
                valid_host = host == public_host or host in LOOPBACK
                valid_origin = not origin or origin.casefold() == public_origin
            else:
                valid_host = host in LOOPBACK
                valid_origin = not origin or (
                    urlsplit(origin).scheme == "http" and urlsplit(origin).hostname in LOOPBACK
                )
        except ValueError:
            valid_host = False
            valid_origin = False
        if not valid_host or (is_api and (not valid_origin or self.headers.get("Sec-Fetch-Site") == "cross-site")):
            self.send_json(403, {"error": "Open the app from its configured address to process files."})
            return False
        return True

    def do_POST(self):
        if not self.allowed():
            return
        target = urlsplit(self.path)
        route = target.path
        if route not in {"/api/batches", "/api/sample"}:
            self.send_json(404, {"error": "Unknown endpoint."})
            return
        sample = route == "/api/sample" or target.query == "sample=1"
        try:
            if not self.server.processing.acquire(blocking=False):
                self.send_json(503, {"error": "A batch is already processing. Try again when it finishes."})
                return
            try:
                with self.server.batches.create() as (key, directory):
                    if sample:
                        specs = load_specs(str(BULKREFS / "data" / "manifest.json"), [])
                    else:
                        specs = read_upload(self, directory, MAX_UPLOAD)
                    summary = build_batch(specs, directory)
            finally:
                self.server.processing.release()
        except (BadRequest, UnicodeError) as error:
            self.send_json(400, {"error": str(error)})
            return
        except TimeoutError:
            self.send_json(408, {"error": "The upload timed out."})
            return
        except Exception:
            log.exception("Batch creation failed")
            self.send_json(500, {"error": "The batch could not be built. Check the local server log."})
            return
        self.send_json(201, {"id": key, "sample": sample, **summary})

    def do_DELETE(self):
        if not self.allowed():
            return
        match = re.fullmatch(r"/api/batches/([0-9a-f]{32})", urlsplit(self.path).path)
        if not match:
            self.send_json(404, {"error": "Unknown endpoint."})
            return
        self.server.batches.discard(match[1])
        self.send_response(HTTPStatus.NO_CONTENT)
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/health":
            self.send_json(200, {"status": "ok", "version": APP_VERSION})
            return
        if not self.allowed():
            return
        match = re.fullmatch(r"/api/batches/([0-9a-f]{32})/([a-zA-Z0-9_.-]{1,240})", path)
        if match and re.fullmatch(r"covidence_.*\.ris|covidence-import\.zip", match[2]):
            try:
                stream = self.server.batches.open_file(*match.groups())
            except OSError:
                self.send_json(404, {"error": "This batch expired or was cleared. Build it again to download."})
                return
            content_type = "application/zip" if match[2].endswith(".zip") else "application/x-research-info-systems"
            with stream:
                self.send_file(stream, content_type, match[2])
            return
        if self.server.serve_dist:
            root = APP / "dist"
            candidate = (root / path.lstrip("/")).resolve()
            if path == "/":
                candidate = root / "index.html"
            if candidate.is_relative_to(root) and candidate.is_file():
                with candidate.open("rb") as stream:
                    self.send_file(stream, CONTENT_TYPES.get(candidate.suffix, "application/octet-stream"))
                return
        self.send_json(404, {"error": "Unknown endpoint."})

    def send_file(self, stream, content_type, download=None):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Cache-Control", "no-store")
        elif content_type == CONTENT_TYPES[".html"]:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            shutil.copyfileobj(stream, self.wfile)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=os.environ.get("PORT") or os.environ.get("BULKREFS_API_PORT", "8765"))
    parser.add_argument("--host", help="bind address; defaults to loopback unless a public origin is configured")
    parser.add_argument("--serve", action="store_true", help="also serve the built React app")
    args = parser.parse_args()
    public_origin = os.environ.get("BULKREFS_PUBLIC_ORIGIN", "").strip().rstrip("/").casefold()
    if public_origin:
        try:
            parsed = urlsplit(public_origin)
            if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                    or parsed.password or parsed.path or parsed.query or parsed.fragment
                    or parsed.port == 0 or any(char.isspace() for char in public_origin)):
                raise ValueError
        except ValueError:
            parser.error("Set BULKREFS_PUBLIC_ORIGIN to the public app address, for example https://references.example.org.")
    host = args.host or ("0.0.0.0" if public_origin else "127.0.0.1")
    if host not in LOOPBACK and not public_origin:
        parser.error("Set BULKREFS_PUBLIC_ORIGIN before binding to a non-local address.")
    if args.serve and not (APP / "dist" / "index.html").is_file():
        parser.error("Run npm run build before starting the built app.")
    logging.basicConfig(level=logging.INFO)
    with tempfile.TemporaryDirectory(prefix="covidence-batches-") as tmp:
        with ThreadingHTTPServer((host, args.port), Handler) as httpd:
            httpd.batches = Batches(Path(tmp))
            httpd.processing = threading.BoundedSemaphore(1)
            httpd.serve_dist = args.serve
            httpd.public_origin = public_origin
            print(f"Covidence import tool listening on http://{host}:{httpd.server_port}", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
