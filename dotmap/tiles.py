"""Turn merged dots into one PMTiles file with Tippecanoe.

Thinning below full zoom is decided here, not by Tippecanoe. Each dot gets a stable uniform value
from its key, and each zoom keeps the dots whose value falls below one fraction chosen so that
the densest tile at that zoom holds about MAX_FEATURES dots (the fraction is applied by sampling,
so a tile can run a little over). Because the fraction is one number
per zoom and the value belongs to the dot, the result is the same however the build is split,
leaves no density seams between parts, and keeps the same dots at a zoom in every period.

Tiling is split by the zoom-8 tile each dot falls in: every tile from zoom 8 up lies inside one
zoom-8 tile. Tippecanoe's tile buffer can copy a dot near a zoom-8 edge into a neighbouring part's
tile address; tile-join concatenates the features of tiles with the same address, so the joined
tile holds both. Zooms 4 to 7 come from one more run over the few dots shown there. That run also
goes to full zoom and is cut back, because Tippecanoe rounds coordinates to a run's maximum zoom.
The runs go `workers` at a time; the result matches one Tippecanoe run over all dots
(scripts/merge_check.py). Every run works on relative names inside one temporary folder, so the
file's metadata names no temporary path and rebuilding the same dots gives the same bytes.
"""

import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
from pmtiles.reader import MmapSource, Reader, all_tiles

from .field import SALT_THIN, mix, unit_interval
from .mercator import tile_index

MINZOOM = 2  # the whole country fits a laptop screen at about zoom 3.5
BASE_FULL_ZOOM = 14  # the lowest full-detail zoom; dense areas raise it (see full_zoom)
HIGHEST_FULL_ZOOM = 17
SPLIT_ZOOM = 8
MAX_FEATURES = 50_000  # about this many per tile below full zoom: about 300 KB at the measured 5-7 bytes a dot
# About this many dots inside a tile at full zoom, which keeps every dot, plus up to about 10% buffer
# copies from neighbouring tiles: under 500 KB at the measured 5.0-5.6 bytes a dot. Tippecanoe's own
# size limit is off, because it meets an oversize tile by quietly coarsening every coordinate in it;
# these caps keep tiles small instead, and the acceptance gate checks every tile's size.
MAX_FULL_FEATURES = 70_000
TIPPECANOE_FLAGS = ["-l", "dots", "-r1", "--no-feature-limit", "--no-tile-size-limit"]
GEOJSON_CHUNK = 200_000  # dots formatted per batch when writing GeoJSON lines
TOOLS = ("tippecanoe", "tile-join")


def require_tools() -> None:
    """Fail before any slow work when Tippecanoe's tools are missing."""
    missing = [t for t in TOOLS if shutil.which(t) is None]
    if missing:
        raise RuntimeError(f"{', '.join(missing)} not installed (brew install tippecanoe)")


def full_zoom(x: np.ndarray, y: np.ndarray) -> int:
    """The lowest zoom, from BASE_FULL_ZOOM up, at which the densest tile can hold every dot."""
    for z in range(BASE_FULL_ZOOM, HIGHEST_FULL_ZOOM + 1):
        _, counts = np.unique(tile_index(x, y, z), return_counts=True)
        if not counts.size or counts.max() <= MAX_FULL_FEATURES:
            return z
    raise ValueError(f"over {MAX_FULL_FEATURES:,} dots in one zoom-{HIGHEST_FULL_ZOOM} tile; raise "
                     "HIGHEST_FULL_ZOOM or MAX_FULL_FEATURES in dotmap/tiles.py")


def keep_fractions(x: np.ndarray, y: np.ndarray, maxzoom: int) -> dict[int, float]:
    """The share of dots kept at each zoom, so the densest tile fits; 1.0 at full zoom."""
    fractions = {maxzoom: 1.0}
    for z in range(maxzoom - 1, MINZOOM - 1, -1):
        _, counts = np.unique(tile_index(x, y, z), return_counts=True)
        fractions[z] = min(fractions[z + 1], MAX_FEATURES / counts.max()) if counts.size else 1.0
    return fractions


def minzooms(keys: np.ndarray, fractions: dict[int, float]) -> np.ndarray:
    """The lowest zoom at which each dot is shown."""
    u = unit_interval(mix(keys.astype(np.uint64) ^ SALT_THIN))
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
        for i in range(0, x.size, GEOJSON_CHUNK):
            sl = slice(i, i + GEOJSON_CHUNK)
            fh.writelines(
                f'{{"type":"Feature","properties":{{"c":{ci},"m":{mi}}},"tippecanoe":{{"minzoom":{zi}}},'
                f'"geometry":{{"type":"Point","coordinates":[{xi:.6f},{yi:.6f}]}}}}\n'
                for xi, yi, ci, mi, zi in zip(x[sl].tolist(), y[sl].tolist(), c[sl].tolist(), m[sl].tolist(),
                                              mz[sl].tolist()))


def tippecanoe(src: Path, out: Path, title: str, attribution: str, minzoom: int, maxzoom: int) -> Path:
    """One Tippecanoe run; src and out must share a folder, which the run works in."""
    subprocess.run(["tippecanoe", "-q", "-f", "-o", out.name, "-n", title, "-A", attribution,
                    "-Z", str(minzoom), "-z", str(maxzoom), *TIPPECANOE_FLAGS, src.name], check=True, cwd=out.parent)
    return out


def tile_join(out: Path, title: str, sources: list[Path], *flags: str) -> Path:
    """Merge PMTiles files that share out's folder; tiles at the same address are concatenated."""
    subprocess.run(["tile-join", "-q", "-f", "--no-tile-size-limit", "-n", title, *flags, "-o", out.name,
                    *(p.name for p in sources)], check=True, cwd=out.parent)
    return out


def build(table: pa.Table, out: Path, title: str, attribution: str, workers: int = 1) -> dict:
    """Tile the dots in parts split by zoom-8 tile, join them into `out`, and return tile facts."""
    if table.num_rows == 0:
        raise ValueError(f"{title}: no dots to tile; check the layer's counts for this state")
    maxzoom, fractions, mz = plan(table)
    part = tile_index(table.column("x").to_numpy(), table.column("y").to_numpy(), SPLIT_ZOOM)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".tiling-") as tmp:
        tmp = Path(tmp)
        jobs = []
        for name, sel, lo in [*((f"p{k}", part == k, SPLIT_ZOOM) for k in np.unique(part).tolist()),
                              ("low", mz < SPLIT_ZOOM, MINZOOM)]:
            src = tmp / f"{name}.geojsonseq"
            write_geojsonseq(table.filter(pa.array(sel)), mz[sel], src)
            jobs.append((src, tmp / f"{name}.pmtiles", title, attribution, lo, maxzoom))
        with ThreadPoolExecutor(max_workers=workers) as pool:  # each job is a Tippecanoe process
            outs = list(pool.map(lambda job: tippecanoe(*job), jobs))
        low = tile_join(tmp / "low_cut.pmtiles", title, [outs[-1]], "-z", str(SPLIT_ZOOM - 1))
        joined = tile_join(tmp / "joined.pmtiles", title, [*outs[:-1], low])
        joined.replace(out)  # same folder, so an atomic rename
    return stats(out, fractions, tippecanoe_runs=len(jobs))


def stats(path: Path, fractions: dict[int, float], tippecanoe_runs: int) -> dict:
    per_zoom = {}
    with open(path, "rb") as f:
        r = Reader(MmapSource(f))
        header = r.header()
        for (z, _, _), data in all_tiles(r.get_bytes):
            n, b, big = per_zoom.get(z, (0, 0, 0))
            per_zoom[z] = (n + 1, b + len(data), max(big, len(data)))
    return {
        "bounds": [header[k] / 1e7 for k in ("min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7")],
        "minzoom": header["min_zoom"], "maxzoom": header["max_zoom"], "bytes": path.stat().st_size,
        "per_zoom": {str(z): {"tiles": n, "bytes": b, "largest": big} for z, (n, b, big) in sorted(per_zoom.items())},
        "keep_fraction_by_zoom": {str(z): round(float(f), 6) for z, f in sorted(fractions.items())},
        "tippecanoe_flags": TIPPECANOE_FLAGS, "tippecanoe_runs": tippecanoe_runs,
    }
