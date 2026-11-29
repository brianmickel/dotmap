"""Turn merged dots into one PMTiles file with Tippecanoe."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pyarrow as pa
from pmtiles.reader import MmapSource, Reader, all_tiles

MINZOOM, MAXZOOM = 4, 14
TIPPECANOE_ARGS = ["-l", "dots", "-Z", str(MINZOOM), "-z", str(MAXZOOM), "-r1",
                   "--drop-fraction-as-needed", "--extend-zooms-if-still-dropping", "-B", str(MINZOOM)]


def write_geojsonseq(table: pa.Table, path: Path) -> None:
    x = table.column("x").to_numpy()
    y = table.column("y").to_numpy()
    c = table.column("c").to_numpy()
    m = table.column("m").to_numpy()
    with open(path, "w") as fh:
        for i in range(0, x.size, 200_000):
            sl = slice(i, i + 200_000)
            fh.writelines(
                f'{{"type":"Feature","properties":{{"c":{ci},"m":{mi}}},"geometry":{{"type":"Point","coordinates":[{xi:.6f},{yi:.6f}]}}}}\n'
                for xi, yi, ci, mi in zip(x[sl].tolist(), y[sl].tolist(), c[sl].tolist(), m[sl].tolist()))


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


def build(table: pa.Table, out: Path, reg: dict, log=print) -> dict:
    if shutil.which("tippecanoe") is None:
        raise RuntimeError("tippecanoe is not installed (brew install tippecanoe)")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "dots.geojsonseq"
        write_geojsonseq(table, src)
        tmp_out = Path(tmp) / "dots.pmtiles"
        cmd = ["tippecanoe", "-q", "-f", "-o", str(tmp_out), "-n", reg["title"],
               "-A", "U.S. Census Bureau; Microsoft building footprints", *TIPPECANOE_ARGS, str(src)]
        subprocess.run(cmd, check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(tmp_out, out)
    facts = tile_stats(out)
    facts["tippecanoe_args"] = TIPPECANOE_ARGS
    return facts
