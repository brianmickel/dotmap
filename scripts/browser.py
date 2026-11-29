"""The local server and the Chrome the viewer checks run in.

The viewer needs WebGL 2, which Playwright's bundled headless shell lacks, so the checks drive the
installed Google Chrome with its GPU on.
"""

import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
GPU_ARGS = ["--enable-gpu", "--ignore-gpu-blocklist"] + (["--use-angle=metal"] if sys.platform == "darwin" else [])


@contextmanager
def served():
    """Serve the repository with byte-range support on a free port; yields the base URL."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "serve.py"), "--port", str(port)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.terminate()


@contextmanager
def chrome(headless: bool = True):
    if not CHROME.exists():
        raise RuntimeError(f"Google Chrome not found at {CHROME}; the viewer checks need it for WebGL 2")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=str(CHROME), headless=headless, args=GPU_ARGS)
        try:
            yield browser
        finally:
            browser.close()


def open_viewer(browser, url: str, viewport=(1440, 900)):
    """Open the viewer and wait until the map is idle; returns the page and its uncaught errors."""
    page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector("body[data-idle]", state="attached", timeout=90_000)
    return page, errors
