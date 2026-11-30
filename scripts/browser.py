"""The local server and the Chrome the viewer checks run in.

The viewer needs WebGL 2, which Playwright's bundled headless shell lacks, so the checks drive the
installed Google Chrome (Playwright's "chrome" channel) with its GPU on.
"""

import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
GPU_ARGS = ["--enable-gpu", "--ignore-gpu-blocklist"] + (["--use-angle=metal"] if sys.platform == "darwin" else [])
READY_SECONDS = 60  # wrangler dev bundles the Worker before it listens


@contextmanager
def served(state: str = "44"):
    """The site as it runs on dotmap.org, run locally: the built viewer and the Worker, reading the
    state's build from a local bucket. Yields the base URL."""
    site = ROOT / "site"
    subprocess.run(["npm", "run", "-s", "build"], cwd=site, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "publish.py"), "--state", state, "--local"],
                   check=True, stdout=subprocess.DEVNULL)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen(["npx", "wrangler", "dev", "--local", "--persist-to", ".wrangler/state",
                               "--ip", "127.0.0.1", "--port", str(port)],
                              cwd=site, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + READY_SECONDS
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"the local Worker did not start on port {port}") from None
                time.sleep(0.2)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.terminate()
        server.wait(timeout=10)


@contextmanager
def chrome(headless: bool = True):
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=headless, args=GPU_ARGS)
        except PlaywrightError as e:
            raise RuntimeError("Google Chrome is not installed where Playwright looks for it; the viewer "
                               "checks need it for WebGL 2") from e
        try:
            yield browser
        finally:
            browser.close()


def open_viewer(browser, url: str, viewport=(1440, 900)):
    """Open the viewer and wait until the map is idle; returns the page and its uncaught errors.

    A load failure the viewer reports itself (its #error line) raises at once with its message.
    """
    page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector("body[data-idle], #error:not([hidden])", state="attached", timeout=90_000)
    if page.is_visible("#error"):
        raise RuntimeError(f"viewer error at {url}: {page.text_content('#error')}")
    return page, errors
