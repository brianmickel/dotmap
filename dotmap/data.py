"""Where data lives on disk, and the one way raw files are downloaded.

Each source module owns its own file names and URLs; this module owns only the folders and the
download rule: a file that exists with a non-zero size is kept, and a partial download is
written to a .part file and renamed only when complete.
"""

import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "cache"
BUILD = ROOT / "data" / "build"
CENSUS = "https://www2.census.gov"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "dotmap-fetch"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(part, "wb") as out:
        shutil.copyfileobj(resp, out)
    part.rename(dest)
    return dest
