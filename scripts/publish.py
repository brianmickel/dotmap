"""Upload one state's build to the site's R2 bucket, where dotmap.org serves it.

Uploads each layer's tiles, then its manifest, then the state's layer index, so the live viewer
never lists a layer whose files are not there yet. Needs `wrangler login` (or CLOUDFLARE_API_TOKEN).

Usage: uv run python scripts/publish.py --state 44 [--local] [--dry-run]
  --local fills the bucket of `npm run dev` in site/ instead, for checking a build before publishing.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUCKET = "dotmap-build"  # site/wrangler.jsonc binds the same bucket
LOCAL = ["--local", "--persist-to", ".wrangler/state"]  # where `npm run dev` keeps its bucket
TYPES = {".json": "application/json", ".pmtiles": "application/vnd.pmtiles"}


def uploads(state: str) -> list[Path]:
    """Every file to upload, in upload order; refuses an incomplete build before uploading anything."""
    build = ROOT / "data" / "build" / state
    index = build / "index.json"
    if not index.exists():
        raise SystemExit(f"no build for state {state}: {index} is missing; run `make build STATE={state}`")
    files = []
    for layer in json.loads(index.read_text())["layers"]:
        manifest = json.loads((build / layer["id"] / "manifest.json").read_text())
        files += [build / layer["id"] / manifest["tiles"]["archive"], build / layer["id"] / "manifest.json"]
    if missing := [str(p) for p in files if not p.exists()]:
        raise SystemExit(f"the build is incomplete, missing: {', '.join(missing)}")
    return files + [index]


def main(argv):
    p = argparse.ArgumentParser(description="Upload a state's build to the site's R2 bucket.")
    p.add_argument("--state", required=True, help="the state's FIPS code, as in data/build/<fips>")
    p.add_argument("--local", action="store_true", help="upload to the local development bucket, not dotmap.org's")
    p.add_argument("--dry-run", action="store_true", help="list the uploads without making them")
    args = p.parse_args(argv)
    for f in uploads(args.state):
        key = f.relative_to(ROOT).as_posix()
        print(f"{key} ({f.stat().st_size:,} bytes)")
        if not args.dry_run:
            subprocess.run(["npx", "wrangler", "r2", "object", "put", f"{BUCKET}/{key}", "--file", str(f),
                            "--content-type", TYPES[f.suffix], *(LOCAL if args.local else ["--remote"])],
                           cwd=ROOT / "site", check=True, stdout=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
