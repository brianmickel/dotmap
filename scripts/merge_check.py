"""Check that the parallel build gives the same dots and the same tiles as a single build.

Builds the Rhode Island race layer both ways into a temporary folder (the placement reuses the
built count tables), then compares:
  1. the merged dots: same keys, positions, categories and period masks;
  2. the tiles: the same tile addresses, and in every tile the same features inside its extent
     (buffer copies of neighbouring dots are left out, since split parts cannot see across).
Exit 0 when both match. Usage: uv run python scripts/merge_check.py [--workers 6]
"""

import gzip
import sys
import tempfile
import time
from pathlib import Path

import mapbox_vector_tile
import numpy as np
import pyarrow.parquet as pq
from pmtiles.reader import MmapSource, Reader, all_tiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotmap import parallel, registry, tiles  # noqa: E402

LAYER = "race_ethnicity"
SRC = ROOT / "data" / "build" / "44" / LAYER


def features(path: Path) -> dict:
    out = {}
    with open(path, "rb") as f:
        r = Reader(MmapSource(f))
        for zxy, data in all_tiles(r.get_bytes):
            layer = mapbox_vector_tile.decode(gzip.decompress(data))["dots"]
            ext = layer["extent"]
            feats = sorted((g["geometry"]["coordinates"][0], g["geometry"]["coordinates"][1],
                            g["properties"]["c"], g["properties"]["m"]) for g in layer["features"]
                           if 0 <= g["geometry"]["coordinates"][0] < ext and 0 <= g["geometry"]["coordinates"][1] < ext)
            out[zxy] = feats
    return out


def sorted_rows(t):
    order = np.argsort(t.column("key").to_numpy())
    return {c: t.column(c).to_numpy()[order] for c in ("key", "x", "y", "c", "m")}


def main(argv):
    workers = int(argv[argv.index("--workers") + 1]) if "--workers" in argv else 6
    reg = registry.load(LAYER)
    single = pq.read_table(SRC / "dots.parquet")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        res = parallel.build_parallel("44", LAYER, SRC / "counts", tmp / "parallel", workers)
        a, b = sorted_rows(single), sorted_rows(res["table"])
        same_dots = all(np.array_equal(a[c], b[c]) for c in a)
        print(f"dots: single {single.num_rows:,}, parallel {res['table'].num_rows:,}, identical: {same_dots}")
        t = time.time()
        tiles.build(single, tmp / "single.pmtiles", reg, log=lambda m: None)
        print(f"single-process tiling took {time.time() - t:.0f}s; parallel tiling took {res['tile_seconds']:.0f}s"
              f" in {res['tiles']['parts']} parts; parallel placement took {res['place_seconds']:.0f}s")
        fs, fp = features(tmp / "single.pmtiles"), features(tmp / "parallel" / "dots.pmtiles")
        diff = [k for k in fs.keys() | fp.keys() if fs.get(k) != fp.get(k)]
        n = sum(len(v) for v in fs.values())
        print(f"tiles: single {len(fs)}, parallel {len(fp)}, features {n:,}, tiles that differ: {len(diff)}")
        for k in sorted(diff)[:5]:
            print(f"  differs at z{k[0]}/{k[1]}/{k[2]}: {len(fs.get(k, []))} vs {len(fp.get(k, []))} features")
    ok = same_dots and not diff
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
