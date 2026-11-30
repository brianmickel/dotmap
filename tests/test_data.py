import http.server
import threading

import pytest

from dotmap.data import NotPublished, download


class _Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/missing":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", "100000")  # promises more than it sends
        self.end_headers()
        self.wfile.write(b"x" * (1000 if self.path == "/short" else 100000))

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_a_cut_off_download_raises_and_leaves_nothing(server, tmp_path):
    with pytest.raises(OSError, match="received 1,000 of 100,000 bytes"):
        download(f"{server}/short", tmp_path / "f")
    assert not (tmp_path / "f").exists() and not (tmp_path / "f.part").exists()


def test_a_complete_download_is_kept(server, tmp_path):
    assert download(f"{server}/full", tmp_path / "f").stat().st_size == 100000


def test_a_missing_file_is_not_published(server, tmp_path):
    with pytest.raises(NotPublished):
        download(f"{server}/missing", tmp_path / "f")
