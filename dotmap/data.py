"""Where data lives on disk, and the one way raw files are downloaded.

Each source module owns its own file names and URLs; this module owns only the folders and the
download rule: a file that exists with a non-zero size is kept; a download goes to a .part file,
is checked against the server's stated length and, for archives, against the archive format's
signature, and is renamed only when it passes.
"""

import shutil
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "cache"
BUILD = ROOT / "data" / "build"
CENSUS = "https://www2.census.gov"


# The first bytes every file of these kinds starts with. Servers sometimes answer 200 with an HTML
# error page; this keeps such a page from being saved under an archive's name.
SIGNATURES = {".zip": b"PK\x03\x04", ".gz": b"\x1f\x8b"}


class NotAnArchive(OSError):
    """The server answered with something that is not the archive asked for (an error page)."""


class NotPublished(FileNotFoundError):
    """The server has no such file (HTTP 404): the source does not publish it."""


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "dotmap-fetch"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp, open(part, "wb") as out:
            expected = resp.headers.get("Content-Length")
            shutil.copyfileobj(resp, out)
    except urllib.error.HTTPError as e:
        part.unlink(missing_ok=True)
        if e.code == 404:
            raise NotPublished(f"{url}: not published (HTTP 404)") from e
        raise OSError(f"{url}: HTTP {e.code} {e.reason}; run fetch again to retry") from e
    got = part.stat().st_size
    if expected is not None and got != int(expected):  # the connection closed early
        part.unlink()
        raise OSError(f"{url}: received {got:,} of {int(expected):,} bytes; run fetch again to retry")
    if (sig := SIGNATURES.get(dest.suffix)) is not None:
        with open(part, "rb") as f:
            head = f.read(64)
        if not head.startswith(sig):
            part.unlink()
            raise NotAnArchive(f"{url}: the server sent something that is not a {dest.suffix} file "
                          f"({head[:40]!r}); run fetch again to retry")
    part.replace(dest)
    return dest
