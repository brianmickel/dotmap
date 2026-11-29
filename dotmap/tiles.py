"""Turn merged dots into one PMTiles file with Tippecanoe.

Thinning below full zoom is decided here, not by Tippecanoe. Each dot gets a stable uniform value
from its key, and each zoom keeps the dots whose value falls below one fraction chosen so that
the densest tile at that zoom holds at most MAX_FEATURES dots. Because the fraction is one number
per zoom and the value belongs to the dot, the result is the same however the build is split,
leaves no density seams between parts, and keeps the same dots at a zoom in every period.

Tiling is split by the zoom-8 tile each dot falls in: every tile from zoom 8 up lies inside one
zoom-8 tile, so the parts never share a tile. Zooms 4 to 7 come from one more run over the few
dots shown there. That run also goes to full zoom and is cut back, because Tippecanoe rounds
coordinates to a run's maximum zoom. tile-join merges the parts. The parts run in a pool of
`workers` processes; the result matches one Tippecanoe run over all dots (scripts/merge_check.py).
"""

import shutil
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
from pmtiles.reader import MmapSource, Reader, all_tiles

from .field import mix, unit_interval
from .mercator import tile_index

MINZOOM, MAXZOOM = 4, 14  # MAXZOOM is the lowest full-detail zoom; dense areas raise it (see full_zoom)
HIGHEST_FULL_ZOOM = 17
SPLIT_ZOOM = 8
MAX_FEATURES = 50_000  # per tile below full zoom; about 300 KB at the measured 5-7 bytes per dot
# Per tile at full zoom, which keeps every dot: 70,000 at up to 7 bytes a dot (5.0-5.6 measured) stays under
# 500 KB. Tippecanoe's own size limit is off, because it meets an oversize tile by quietly coarsening every
# coordinate in it; the caps here keep tiles small instead, and the acceptance gate checks their size.
MAX_FULL_FEATURES = 70_000
TIPPECANOE_FLAGS = ["-l", "dots", "-r1", "--no-feature-limit", "--no-tile-size-limit"]
ATTRIBUTION = "U.S. Census Bureau; Microsoft building footprints"
THIN_SALT = np.uint64(0x7417)


def full_zoom(x: np.ndarray, y: np.ndarray) -> int:
    """The lowest zoom, from MAXZOOM up, at which the densest tile can hold every dot."""
    for z in range(MAXZOOM, HIGHEST_FULL_ZOOM + 1):
        _, counts = np.unique(tile_index(x, y, z), return_counts=True)
        if not counts.size or counts.max() <= MAX_FULL_FEATURES:
            return z
    raise ValueError(f"over {MAX_FULL_FEATURES:,} dots in one zoom-{HIGHEST_FULL_ZOOM} tile; "
                     "the dots are denser than any tile can hold")


def keep_fractions(x: np.ndarray, y: np.ndarray, maxzoom: int) -> dict[int, float]:
    """The share of dots kept at each zoom, so the densest tile fits; 1.0 at full zoom."""
    fractions = {maxzoom: 1.0}
    for z in range(maxzoom - 1, MINZOOM - 1, -1):
        _, counts = np.unique(tile_index(x, y, z), return_counts=True)
        fractions[z] = min(fractions[z + 1], MAX_FEATURES / counts.max()) if counts.size else 1.0
    return fractions


def minzooms(keys: np.ndarray, fractions: dict[int, float]) -> np.ndarray:
    """The lowest zoom at which each dot is shown."""
    u = unit_interval(mix(keys.astype(np.uint64) ^ THIN_SALT))
    top = max(fractions)
    mz = np.full(keys.size, top, np.int8)
    for z in range(top - 1, MINZOOM - 1, -1):
        mz[u < fractions[z]] = z
    return mz


def plan(table: pa.Table) -> tuple[int, dict[int, float], np.ndarray]:
    """The full-detail zoom, the keep fraction per zoom, and each dot's lowest zoom."""
    x, y = table.column("x").to_numpy(), table.column("y").to_numpy()
    maxzoom = full_zoom(x, y)
    fractions = keep_fractions(x, y, maxzoom)
    return maxzoom, fractions, minzooms(table.column("key").to_numpy(), fractions)


def write_geojsonseq(table: pa.Table, mz: np.ndarray, path: Path) -> None:
    x, y = table.column("x").to_numpy(), table.column("y").to_numpy()
    c, m = table.column("c").to_numpy(), table.column("m").to_numpy()
    with open(path, "w") as fh:
        for i in range(0, x.size, 200_000):
            sl = slice(i, i + 200_000)
            fh.writelines(
                f'{{"type":"Feature","properties":{{"c":{ci},"m":{mi}}},"tippecanoe":{{"minzoom":{zi}}},'
                f'"geometry":{{"type":"Point","coordinates":[{xi:.6f},{yi:.6f}]}}}}\n'
                for xi, yi, ci, mi, zi in zip(x[sl].tolist(), y[sl].tolist(), c[sl].tolist(), m[sl].tolist(),
                                              mz[sl].tolist()))


def tippecanoe(src: Path, out: Path, title: str, minzoom: int, maxzoom: int) -> Path:
    if shutil.which("tippecanoe") is None:
        raise RuntimeError("tippecanoe is not installed (brew install tippecanoe)")
    subprocess.run(["tippecanoe", "-q", "-f", "-o", str(out), "-n", title, "-A", ATTRIBUTION,
                    "-Z", str(minzoom), "-z", str(maxzoom), *TIPPECANOE_FLAGS, str(src)], check=True)
    return out


def _tippecanoe(job: tuple) -> Path:
    return tippecanoe(*job)


def build(table: pa.Table, out: Path, title: str, workers: int = 1) -> dict:
    """Tile the dots in parts split by zoom-8 tile, join them into `out`, and return tile facts."""
    maxzoom, fractions, mz = plan(table)
    part = tile_index(table.column("x").to_numpy(), table.column("y").to_numpy(), SPLIT_ZOOM)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs = []
        for name, sel, lo in [*((f"p{k}", part == k, SPLIT_ZOOM) for k in np.unique(part).tolist()),
                              ("low", mz < SPLIT_ZOOM, MINZOOM)]:
            src = tmp / f"{name}.geojsonseq"
            write_geojsonseq(table.filter(pa.array(sel)), mz[sel], src)
            jobs.append((src, tmp / f"{name}.pmtiles", title, lo, maxzoom))
        if workers == 1:
            outs = [_tippecanoe(j) for j in jobs]
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                outs = list(pool.map(_tippecanoe, jobs))
        low = tmp / "low_cut.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "-z", str(SPLIT_ZOOM - 1), "-o", str(low), str(outs[-1])], check=True)
        joined = tmp / "joined.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "--no-tile-size-limit", "-o", str(joined),
                        *map(str, outs[:-1]), str(low)], check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(joined, out)
    return stats(out, fractions, parts=len(jobs))


def stats(path: Path, fractions: dict[int, float], parts: int) -> dict:
    per_zoom = {}
    with open(path, "rb") as f:
        r = Reader(MmapSource(f))
        header = r.header()
        for (z, _, _), data in all_tiles(r.get_bytes):
            n, b, big = per_zoom.get(z, (0, 0, 0))
            per_zoom[z] = (n + 1, b + len(data), max(big, len(data)))
    return {
        "minzoom": header["min_zoom"], "maxzoom": header["max_zoom"], "bytes": path.stat().st_size,
        "per_zoom": {str(z): {"tiles": n, "bytes": b, "largest": big} for z, (n, b, big) in sorted(per_zoom.items())},
        "keep_fraction_by_zoom": {str(z): round(float(f), 6) for z, f in sorted(fractions.items())},
        "tippecanoe_flags": TIPPECANOE_FLAGS, "parts": parts,
    }
