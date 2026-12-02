"""
Vercel Serverless Function entrypoint for ArchaLearn Codex Web API.
Handles all /api/* routes by routing them through TutorHTTPRequestHandler.
"""
import os
import sys
import tempfile
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path

# Add project root to sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Ensure Vercel serverless environment flag is set
os.environ["VERCEL"] = "1"

from app.server import TutorHTTPRequestHandler, STATE


class handler(TutorHTTPRequestHandler):
    """
    Subclass that normalizes the request path from Vercel's edge rewrites
    before delegating to TutorHTTPRequestHandler.
    """

    def _resolve_target_path(self) -> str:
        # 1. Check query parameter from vercel.json rewrite: ?__path=$1
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if "__path" in qs and qs["__path"]:
            sub = qs["__path"][0].lstrip("/")
            base = f"/api/{sub}"
            # Preserve all original query parameters
            rem_qs = {k: v for k, v in qs.items() if k != "__path"}
            if rem_qs:
                encoded = urllib.parse.urlencode(rem_qs, doseq=True)
                return f"{base}?{encoded}"
            return base

        # 2. Check Vercel proxy headers
        forwarded = (
            self.headers.get("x-forwarded-uri")
            or self.headers.get("x-matched-path")
            or self.headers.get("x-vercel-matched-path")
        )
        if forwarded and forwarded.startswith("/api/"):
            return forwarded

        # 3. Fallback to original path
        return self.path

    def do_OPTIONS(self):
        super().do_OPTIONS()

    def do_GET(self):
        self.path = self._resolve_target_path()
        super().do_GET()

    def do_POST(self):
        self.path = self._resolve_target_path()
        super().do_POST()
