"""Deployment check for the Vercel processing function."""
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import APP_VERSION, Handler


class handler(BaseHTTPRequestHandler):
    send_json = Handler.send_json

    def do_GET(self):
        self.send_json(200, {"status": "ok", "version": APP_VERSION, "runtime": "vercel"})
