"""Throwaway three-job shell prototype server. Bind 127.0.0.1. Do not merge as product."""

from __future__ import annotations

import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
PORT = 8769


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(REPO), **kwargs)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main() -> None:
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(
        "Three-job shell prototype http://%s:%s/prototypes/three-job-shell.html?variant=A"
        % (HOST, PORT)
    )
    print("Throwaway. Bind 127.0.0.1. Do not merge as product code.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
