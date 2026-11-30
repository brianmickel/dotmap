"""Serve the repository on localhost with byte-range support, which PMTiles needs.

Usage: uv run python scripts/serve.py [--port 8791]
Then open http://127.0.0.1:<port>/viewer/

Only the viewer and its data are meant to be read: paths with a segment starting with "." (such as
.git or .agent-outputs) are refused, and no cross-origin header is sent, so other web pages open in
the same browser cannot read local files through this server.
"""

import argparse
import http.server
import os
import re
from functools import partial
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
RANGE = re.compile(r"bytes=(\d*)-(\d*)")


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        if any(part.startswith(".") for part in unquote(urlsplit(self.path).path).split("/") if part):
            self.send_error(404)
            return None
        path = self.translate_path(self.path)
        span = self._range(path)
        if span is None:  # no Range, or one this server does not handle: send the whole file
            return super().send_head()
        start, end, size = span
        if start > end:  # a satisfiable request cannot start past the end
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return None
        f = open(path, "rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._remaining = end - start + 1
        return f

    def _range(self, path):
        """(start, end, size) for a single byte range on a file; None to serve the whole file.

        Multiple ranges and malformed headers are ignored, as RFC 9110 allows.
        """
        m = RANGE.fullmatch((self.headers.get("Range") or "").strip())
        if not m or not os.path.isfile(path) or (m.group(1) == "" and m.group(2) == ""):
            return None
        size = os.path.getsize(path)
        if m.group(1) == "":  # suffix: the last N bytes
            return max(0, size - int(m.group(2))), size - 1, size
        start = int(m.group(1))
        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
        if m.group(2) and int(m.group(2)) < start:
            return None  # reversed range: invalid, so ignored
        return start, end, size

    def copyfile(self, source, outputfile):
        remaining = getattr(self, "_remaining", None)
        if remaining is None:
            return super().copyfile(source, outputfile)
        while remaining > 0:
            chunk = source.read(min(1 << 16, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)
        self._remaining = None

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=8791)
    port = p.parse_args().port
    handler = partial(RangeHandler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"serving {ROOT} at http://127.0.0.1:{port}/viewer/", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
