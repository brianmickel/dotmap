"""Place a layer in every state, then tile it for the whole country (data/build/us/<layer>/).

States go one at a time, largest first, each with as many worker processes as fit the memory
budget: every worker holds the state's building footprints, about 13 bytes in memory per byte of
the downloaded tiles (measured on Rhode Island: 2.1 GB peak for 162 MB of tiles). A state already
placed is skipped, so a stopped run resumes where it left off. Run `dotmap fetch` for each state first.

Usage: uv run python scripts/national.py race_ethnicity [--memory-gb 60] [--max-workers 12]
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotmap.data import BUILD, RAW  # noqa: E402
from dotmap.states import STATES  # noqa: E402

MEMORY_PER_TILE_BYTE = 13
BASE_GB = 0.5  # a worker's memory before footprints: geometry, counts, Python


def footprint_bytes(fips: str) -> int:
    return sum(p.stat().st_size for p in (RAW / "buildings" / fips).glob("*.csv.gz"))


def workers_for(fips: str, memory_gb: float, max_workers: int) -> int:
    per_worker = BASE_GB + MEMORY_PER_TILE_BYTE * footprint_bytes(fips) / 1e9
    return max(1, min(max_workers, int(memory_gb / per_worker)))


def main(argv):
    p = argparse.ArgumentParser(description="Place a layer in every state, then tile the country.")
    p.add_argument("layer")
    p.add_argument("--memory-gb", type=float, default=60, help="memory the workers may use together")
    p.add_argument("--max-workers", type=int, default=12)
    a = p.parse_args(argv)
    states = sorted(STATES.values(), key=lambda s: -footprint_bytes(s.fips))
    if missing := [s.abbr for s in states if footprint_bytes(s.fips) == 0]:
        raise SystemExit(f"no building footprints for {', '.join(missing)}; run `dotmap fetch` for them first")
    for st in states:
        if (BUILD / st.fips / a.layer / "placed.json").exists():
            print(f"{st.abbr}: already placed", flush=True)
            continue
        n = workers_for(st.fips, a.memory_gb, a.max_workers)
        t = time.time()
        subprocess.run(["uv", "run", "dotmap", "build", "--state", st.fips, a.layer, "--place-only",
                        "--workers", str(n)], cwd=ROOT, check=True)
        print(f"{st.abbr}: placed with {n} workers in {time.time() - t:.0f}s", flush=True)
    subprocess.run(["uv", "run", "dotmap", "national", a.layer, "--workers", str(a.max_workers)], cwd=ROOT, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
