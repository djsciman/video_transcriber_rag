"""Throwaway Accept-home prototype server. Bind 127.0.0.1. Do not merge as product."""

from __future__ import annotations

import json
import mimetypes
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

REPO = Path(__file__).resolve().parents[1]
DEFAULT_VIDEO_ROOT = Path(r"W:\BJJ Instructional Videos Jellyfin")
SUFFIXES = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}
HOST = "127.0.0.1"
PORT = 8767

_settings = {"video_root": str(DEFAULT_VIDEO_ROOT)}


def _safe_video(folder: str, file: str) -> tuple[Path, bool]:
    root = Path(_settings["video_root"]).resolve()
    rel = Path(folder.replace("\\", "/")) / file
    if ".." in rel.parts or rel.is_absolute():
        return root / "denied", False
    named = (root / rel).resolve()
    try:
        named.relative_to(root)
    except ValueError:
        return named, False
    ok = named.is_file() and named.suffix.casefold() in SUFFIXES
    return named, ok


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(REPO), **kwargs)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/proto/settings":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self.send_error(400)
            return
        root = payload.get("video_root")
        if isinstance(root, str) and root.strip():
            _settings["video_root"] = root.strip()
        self._send_json(_settings)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/proto/settings":
            self._send_json(_settings)
            return
        if parsed.path == "/proto/playback-info":
            qs = parse_qs(parsed.query)
            folder = (qs.get("folder") or [""])[0]
            file = (qs.get("file") or [""])[0]
            named, ok = _safe_video(folder, file)
            url = ""
            if ok:
                url = "/proto/video?folder=%s&file=%s" % (quote(folder), quote(file))
            self._send_json(
                {
                    "available": ok,
                    "url": url,
                    "path": str(named) if ok else "",
                }
            )
            return
        if parsed.path == "/proto/video":
            qs = parse_qs(parsed.query)
            folder = (qs.get("folder") or [""])[0]
            file = (qs.get("file") or [""])[0]
            named, ok = _safe_video(folder, file)
            if not ok:
                self.send_error(404)
                return
            self._send_range(named)
            return
        super().do_GET()

    def _send_json(self, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_range(self, path: Path):
        size = path.stat().st_size
        start, end = 0, size - 1
        status = 200
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            spec = rng.split("=", 1)[1].strip()
            left, _, right = spec.partition("-")
            if left:
                start = int(left)
            if right:
                end = int(right)
            end = min(end, size - 1)
            if start > end or start >= size:
                self.send_error(416)
                return
            status = 206
        length = end - start + 1
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix.casefold() == ".mp4":
            ctype = "video/mp4"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", "bytes %s-%s/%s" % (start, end, size))
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def main():
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print("Accept-home prototype http://%s:%s/prototypes/accept-home.html" % (HOST, PORT))
    print("Video root %s" % _settings["video_root"])
    httpd.serve_forever()


if __name__ == "__main__":
    main()
