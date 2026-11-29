"""Turn merged dots into one PMTiles file with Tippecanoe.

Thinning below full zoom is decided here, not by Tippecanoe. Each dot gets a stable uniform value
from its key, and each zoom keeps the dots whose value falls below one fraction chosen so that
the densest tile at that zoom holds at most MAX_FEATURES dots. Because the fraction is one number
per zoom and the value belongs to the dot, the result is the same however the build is split,
leaves no density seams between parts, and keeps the same dots at a zoom in every period.
"""

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pyarrow as pa
from pmtiles.reader import MmapSource, Reader, all_tiles

from .field import mix, unit_interval

MINZOOM, MAXZOOM = 4, 14
MAX_FEATURES = 50_000  # per tile below full zoom; about 300 KB at the measured 5-7 bytes per dot
TIPPECANOE_ARGS = ["-l", "dots", "-Z", str(MINZOOM), "-z", str(MAXZOOM), "-r1", "--no-feature-limit"]
THIN_SALT = np.uint64(0x7417)


def tile_index(x: np.ndarray, y: np.ndarray, z: int) -> np.ndarray:
    """Web Mercator tile of each point at zoom z, packed into one int64."""
    n = 1 << z
    tx = np.clip(((x + 180.0) / 360.0 * n).astype(np.int64), 0, n - 1)
    s = np.sin(np.radians(y))
    ty = np.clip(((0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n).astype(np.int64), 0, n - 1)
    return tx * n + ty


def keep_fractions(x: np.ndarray, y: np.ndarray, max_features: int = MAX_FEATURES) -> dict[int, float]:
    """The share of dots kept at each zoom, so the densest tile fits; 1.0 at full zoom."""
    fractions = {MAXZOOM: 1.0}
    for z in range(MAXZOOM - 1, MINZOOM - 1, -1):
        _, counts = np.unique(tile_index(x, y, z), return_counts=True)
        fractions[z] = min(fractions[z + 1], max_features / counts.max()) if counts.size else 1.0
    return fractions


def minzooms(keys: np.ndarray, fractions: dict[int, float]) -> np.ndarray:
    """The lowest zoom at which each dot is shown."""
    u = unit_interval(mix(keys.astype(np.uint64) ^ THIN_SALT))
    mz = np.full(keys.size, MAXZOOM, np.int8)
    for z in range(MAXZOOM - 1, MINZOOM - 1, -1):
        mz[u < fractions[z]] = z
    return mz


def write_geojsonseq(table: pa.Table, mz: np.ndarray, path: Path) -> None:
    x = table.column("x").to_numpy()
    y = table.column("y").to_numpy()
    c = table.column("c").to_numpy()
    m = table.column("m").to_numpy()
    with open(path, "w") as fh:
        for i in range(0, x.size, 200_000):
            sl = slice(i, i + 200_000)
            fh.writelines(
                f'{{"type":"Feature","properties":{{"c":{ci},"m":{mi}}},"tippecanoe":{{"minzoom":{zi}}},'
                f'"geometry":{{"type":"Point","coordinates":[{xi:.6f},{yi:.6f}]}}}}\n'
                for xi, yi, ci, mi, zi in zip(x[sl].tolist(), y[sl].tolist(), c[sl].tolist(), m[sl].tolist(),
                                              mz[sl].tolist()))


def tippecanoe(src: Path, out: Path, title: str, minzoom: int = MINZOOM, maxzoom: int = MAXZOOM) -> None:
    if shutil.which("tippecanoe") is None:
        raise RuntimeError("tippecanoe is not installed (brew install tippecanoe)")
    args = [a for a in TIPPECANOE_ARGS]
    args[args.index("-Z") + 1], args[args.index("-z") + 1] = str(minzoom), str(maxzoom)
    cmd = ["tippecanoe", "-q", "-f", "-o", str(out), "-n", title,
           "-A", "U.S. Census Bureau; Microsoft building footprints", *args, str(src)]
    subprocess.run(cmd, check=True)


def tile_stats(path: Path) -> dict:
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
    }


def build(table: pa.Table, out: Path, reg: dict, log=print, fractions: dict[int, float] | None = None) -> dict:
    x, y = table.column("x").to_numpy(), table.column("y").to_numpy()
    fractions = fractions or keep_fractions(x, y)
    mz = minzooms(table.column("key").to_numpy(), fractions)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "dots.geojsonseq"
        write_geojsonseq(table, mz, src)
        tmp_out = Path(tmp) / "dots.pmtiles"
        tippecanoe(src, tmp_out, reg["title"])
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(tmp_out, out)
    facts = tile_stats(out)
    facts["tippecanoe_args"] = TIPPECANOE_ARGS
    facts["keep_fraction_by_zoom"] = {str(z): round(f, 6) for z, f in sorted(fractions.items())}
    return facts
