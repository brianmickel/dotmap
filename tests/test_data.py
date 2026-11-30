import http.server
import threading

import pytest

from dotmap.data import NotPublished, download


class _Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/missing":
            self.send_error(404)
            return
        if self.path.startswith("/page"):  # an error page answered with 200, as the Census server once did
            body = b"<html><body>Service unavailable</body></html>"
        elif self.path.startswith("/zip"):
            body = b"PK\x03\x04" + b"x" * 100
        else:
            body = b"x" * (1000 if self.path == "/short" else 100000)
        self.send_response(200)
        self.send_header("Content-Length", str(len(body) if self.path != "/short" else 100000))  # /short promises more
        self.end_headers()
        self.wfile.write(body)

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



def test_an_error_page_is_not_kept_as_an_archive(server, tmp_path):
    with pytest.raises(OSError, match="not a .zip file"):
        download(f"{server}/page", tmp_path / "ne00001.upl.zip")
    assert not (tmp_path / "ne00001.upl.zip").exists() and not (tmp_path / "ne00001.upl.zip.part").exists()


def test_a_real_archive_is_kept(server, tmp_path):
    assert download(f"{server}/zip", tmp_path / "a.zip").read_bytes().startswith(b"PK")
