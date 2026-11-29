"""Check that splitting the build across processes changes nothing.

Places the Rhode Island race layer with one worker and with several (from the built count
tables), then tiles it in zoom-8 parts and, as an independent oracle, in one Tippecanoe run.
Passes when:
  1. the merged dots match: same keys, positions, categories and period masks;
  2. the tiles match: the same tile addresses, and in every tile the same features inside its
     extent (buffer copies of neighbouring dots are left out, since split parts cannot see across).
Usage: uv run python scripts/merge_check.py [--workers 6]
"""

import gzip
import sys
import tempfile
import time
from pathlib import Path

import mapbox_vector_tile
import numpy as np
from pmtiles.reader import MmapSource, Reader, all_tiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotmap import registry, tiles  # noqa: E402
from dotmap.counts import Counts  # noqa: E402
from dotmap.data import BUILD  # noqa: E402
from dotmap.dots import merge, place_layer  # noqa: E402
from dotmap.states import state  # noqa: E402

LAYER = "race_ethnicity"


def features(path: Path) -> dict:
    out = {}
    with open(path, "rb") as f:
        r = Reader(MmapSource(f))
        for zxy, data in all_tiles(r.get_bytes):
            layer = mapbox_vector_tile.decode(gzip.decompress(data))["dots"]
            ext = layer["extent"]
            out[zxy] = sorted((g["geometry"]["coordinates"][0], g["geometry"]["coordinates"][1],
                               g["properties"]["c"], g["properties"]["m"]) for g in layer["features"]
                              if 0 <= g["geometry"]["coordinates"][0] < ext and 0 <= g["geometry"]["coordinates"][1] < ext)
    return out


def sorted_rows(t):
    order = np.argsort(t.column("key").to_numpy())
    return {c: t.column(c).to_numpy()[order] for c in ("key", "x", "y", "c", "m")}


def timed(label, fn):
    t = time.time()
    out = fn()
    print(f"{label}: {time.time() - t:.0f}s", flush=True)
    return out


def main(argv):
    workers = int(argv[argv.index("--workers") + 1]) if "--workers" in argv else 6
    st, layer = state("44"), registry.load(LAYER)
    counts = [Counts.read(BUILD / st.fips / LAYER / "counts" / f"{p}.parquet") for p in layer.periods]
    one = timed("placement, 1 worker", lambda: merge(place_layer(st, layer, counts, workers=1)))
    many = timed(f"placement, {workers} workers", lambda: merge(place_layer(st, layer, counts, workers=workers)))
    a, b = sorted_rows(one), sorted_rows(many)
    same_dots = all(np.array_equal(a[c], b[c]) for c in a)
    print(f"dots: {one.num_rows:,} and {many.num_rows:,}, identical: {same_dots}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        facts = timed(f"split tiling, {workers} workers",
                      lambda: tiles.build(many, tmp / "split.pmtiles", layer.title, workers))

        def oracle():
            maxzoom, _, mz = tiles.plan(many)
            tiles.write_geojsonseq(many, mz, tmp / "all.geojsonseq")
            return tiles.tippecanoe(tmp / "all.geojsonseq", tmp / "single.pmtiles", layer.title, tiles.MINZOOM, maxzoom)

        timed("one Tippecanoe run", oracle)
        fs, fp = features(tmp / "single.pmtiles"), features(tmp / "split.pmtiles")
    diff = [k for k in fs.keys() | fp.keys() if fs.get(k) != fp.get(k)]
    print(f"tiles: single {len(fs)}, split {len(fp)} from {facts['parts']} parts, "
          f"features {sum(len(v) for v in fs.values()):,}, tiles that differ: {len(diff)}")
    for k in sorted(diff)[:5]:
        print(f"  differs at z{k[0]}/{k[1]}/{k[2]}: {len(fs.get(k, []))} vs {len(fp.get(k, []))} features")
    ok = same_dots and not diff
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
