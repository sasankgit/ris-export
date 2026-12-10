"""Stateless Vercel function. Results leave the function in the same request."""
import json
import logging
import sys
import tempfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import BULKREFS, BadRequest, Handler, build_batch, load_specs, read_upload

MAX_FUNCTION_PAYLOAD = 4_000_000
log = logging.getLogger(__name__)


class handler(BaseHTTPRequestHandler):
    send_json = Handler.send_json
    send_file = Handler.send_file

    def do_POST(self):
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_json(403, {"error": "Open the app directly to process files."})
            return
        sample = urlsplit(self.path).query == "sample=1"
        try:
            if not sample and int(self.headers.get("Content-Length", "0")) > MAX_FUNCTION_PAYLOAD:
                self.send_json(413, {"error": "Vercel batches are limited to 4 MB per request, including search details."})
                return
            with tempfile.TemporaryDirectory(prefix="covidence-vercel-") as temp:
                directory = Path(temp)
                if sample:
                    specs = load_specs(str(BULKREFS / "data" / "manifest.json"), [])
                else:
                    specs = read_upload(self, directory, MAX_FUNCTION_PAYLOAD)
                summary = build_batch(specs, directory)
                archive = directory / "output" / "covidence-import.zip"
                with ZipFile(archive, "a", ZIP_DEFLATED, compresslevel=6) as bundle:
                    bundle.writestr("batch_summary.json", json.dumps({"sample": sample, **summary}, ensure_ascii=False))
                if archive.stat().st_size > MAX_FUNCTION_PAYLOAD:
                    self.send_json(413, {"error": "The generated ZIP exceeds the Vercel response limit. Prepare a smaller batch."})
                    return
                with archive.open("rb") as stream:
                    self.send_file(stream, "application/zip", archive.name)
        except (ValueError, UnicodeError) as error:
            message = str(error) if isinstance(error, BadRequest) else "The upload could not be read."
            self.send_json(400, {"error": message})
        except TimeoutError:
            self.send_json(408, {"error": "The upload timed out."})
        except Exception:
            log.exception("Vercel batch creation failed")
            self.send_json(500, {"error": "The batch could not be built. Check the Vercel function log."})
