"""Upload a build to the site's R2 bucket, where dotmap.org serves it.

Uploads each layer's tiles, then its manifest, then the area's layer index, so the live viewer
never lists a layer whose files are not there yet.

Remote uploads go through R2's S3-compatible API with the AWS CLI, which sends large files in
parts (a national archive is several GB; Wrangler refuses files over 300 MiB). They need, in
git-ignored files under data/: cloudflare-account-id, and an R2 API token's r2-access-key-id and
r2-secret-access-key (Object Read & Write on the dotmap-build bucket).

Usage: uv run python scripts/publish.py --area 44 [--local] [--dry-run]
  --local fills the bucket of `npm run dev` in site/ instead, for checking a build before publishing.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUCKET = "dotmap-build"  # site/wrangler.jsonc binds the same bucket
LOCAL = ["--local", "--persist-to", ".wrangler/state"]  # where `npm run dev` keeps its bucket
TYPES = {".json": "application/json", ".pmtiles": "application/vnd.pmtiles"}
SECRETS = {"account": "cloudflare-account-id", "AWS_ACCESS_KEY_ID": "r2-access-key-id",
           "AWS_SECRET_ACCESS_KEY": "r2-secret-access-key"}


def uploads(area: str) -> list[Path]:
    """Every file to upload, in upload order; refuses an incomplete build before uploading anything."""
    build = ROOT / "data" / "build" / area
    index = build / "index.json"
    if not index.exists():
        raise SystemExit(f"no build for area {area}: {index} is missing")
    files = []
    for layer in json.loads(index.read_text())["layers"]:
        manifest = json.loads((build / layer["id"] / "manifest.json").read_text())
        files += [build / layer["id"] / manifest["tiles"]["archive"], build / layer["id"] / "manifest.json"]
    if missing := [str(p) for p in files if not p.exists()]:
        raise SystemExit(f"the build is incomplete, missing: {', '.join(missing)}")
    return files + [index]


def r2_s3() -> tuple[str, dict]:
    """The bucket's S3 endpoint and an environment carrying the R2 token, read from data/."""
    missing = [name for name in SECRETS.values() if not (ROOT / "data" / name).exists()]
    if missing:
        raise SystemExit(f"remote uploads need data/{', data/'.join(missing)} (see this script's docstring)")
    values = {k: (ROOT / "data" / name).read_text().strip() for k, name in SECRETS.items()}
    env = {**os.environ, "AWS_ACCESS_KEY_ID": values["AWS_ACCESS_KEY_ID"],
           "AWS_SECRET_ACCESS_KEY": values["AWS_SECRET_ACCESS_KEY"], "AWS_DEFAULT_REGION": "auto",
           "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required",  # R2 does not take every default checksum
           "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required",
           "AWS_CONFIG_FILE": str(ROOT / "scripts" / "r2-aws.cfg"), "AWS_MAX_ATTEMPTS": "10"}
    return f"https://{values['account']}.r2.cloudflarestorage.com", env


def main(argv):
    p = argparse.ArgumentParser(description="Upload a build to the site's R2 bucket.")
    p.add_argument("--area", required=True, help="the area's id, as in data/build/<area>: a state's FIPS code, or us")
    p.add_argument("--local", action="store_true", help="upload to the local development bucket, not dotmap.org's")
    p.add_argument("--dry-run", action="store_true", help="list the uploads without making them")
    args = p.parse_args(argv)
    files = uploads(args.area)
    endpoint, env = (None, None) if args.local or args.dry_run else r2_s3()
    for f in files:
        key = f.relative_to(ROOT).as_posix()
        print(f"{key} ({f.stat().st_size:,} bytes)", flush=True)
        if args.dry_run:
            continue
        if args.local:
            subprocess.run(["npx", "wrangler", "r2", "object", "put", f"{BUCKET}/{key}", "--file", str(f),
                            "--content-type", TYPES[f.suffix], *LOCAL],
                           cwd=ROOT / "site", check=True, stdout=subprocess.DEVNULL)
        else:
            subprocess.run(["aws", "s3", "cp", str(f), f"s3://{BUCKET}/{key}", "--endpoint-url", endpoint,
                            "--content-type", TYPES[f.suffix], "--only-show-errors"], env=env, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
