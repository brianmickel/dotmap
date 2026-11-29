"""Build a layer in parallel: place dots per county, tile per zoom-8 tile, then join.

Placement is independent per area, so placing each county in its own process and concatenating
gives exactly the dots of a single build. Tiling splits the dots by the zoom-8 tile they fall in:
every tile from zoom 8 up lies inside one zoom-8 tile, so the parts never share a tile at those
zooms. Zooms 4 to 7 are tiled once from the few dots shown there. Thinning fractions are computed
once from all dots, so every part thins identically and no seams appear where parts meet.
"""

import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa

from . import registry, tiles
from .build import PeriodDots, adapter, merge, place_period
from .counts import Counts
from .regions import Buildings, NoBuildings, load_buildings
from .states import state

SPLIT_ZOOM = 8


def _place_county(args):
    fips, layer, county, use_buildings, counts_dir = args
    st, reg = state(fips), registry.load(layer)
    ad = adapter(reg)
    buildings = Buildings(load_buildings(st)) if use_buildings else NoBuildings()
    out = []
    for period in reg["periods"]:
        counts = Counts.read(Path(counts_dir) / f"{period}.parquet")
        only = {g for g in counts.geo_ids if g[2:5] == county}
        out.append(place_period(counts, ad.geometry(st, period), buildings, reg, only_geo=only))
    return county, out


def place_parallel(fips: str, layer: str, counts_dir: Path, workers: int, use_buildings: bool = True):
    """Per-period dots for the whole state, placed county by county in worker processes."""
    reg = registry.load(layer)
    counties = sorted({g[2:5] for p in reg["periods"] for g in Counts.read(counts_dir / f"{p}.parquet").geo_ids})
    jobs = [(fips, layer, c, use_buildings, str(counts_dir)) for c in counties]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        parts = dict(pool.map(_place_county, jobs))
    periods = []
    for i, period in enumerate(reg["periods"]):
        ps = [parts[c][i] for c in counties]
        periods.append(PeriodDots(period, *(np.concatenate([getattr(p, f) for p in ps]) for f in ("x", "y", "cat", "key", "geo")),
                                  ps[0].geo_ids, sum(p.masked_areas for p in ps)))
    return periods


def _tile_part(args):
    src, out, title, minzoom, maxzoom = args
    tiles.tippecanoe(Path(src), Path(out), title, minzoom, maxzoom)
    return out


def tile_parallel(table: pa.Table, out: Path, reg: dict, workers: int) -> dict:
    x, y = table.column("x").to_numpy(), table.column("y").to_numpy()
    fractions = tiles.keep_fractions(x, y)
    mz = tiles.minzooms(table.column("key").to_numpy(), fractions)
    part = tiles.tile_index(x, y, SPLIT_ZOOM)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs = []
        for k in np.unique(part):
            sel = part == k
            src = tmp / f"p{k}.geojsonseq"
            tiles.write_geojsonseq(table.filter(pa.array(sel)), mz[sel], src)
            jobs.append((str(src), str(tmp / f"p{k}.pmtiles"), reg["title"], SPLIT_ZOOM, tiles.MAXZOOM))
        # Tile the low-zoom dots to full zoom too, because Tippecanoe rounds coordinates to the run's
        # maximum zoom; then keep only zooms below SPLIT_ZOOM from that run.
        low = mz < SPLIT_ZOOM
        src = tmp / "low.geojsonseq"
        tiles.write_geojsonseq(table.filter(pa.array(low)), mz[low], src)
        jobs.append((str(src), str(tmp / "low_full.pmtiles"), reg["title"], tiles.MINZOOM, tiles.MAXZOOM))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            outs = list(pool.map(_tile_part, jobs))
        low_only = tmp / "low.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "-z", str(SPLIT_ZOOM - 1), "-o", str(low_only), outs[-1]], check=True)
        outs[-1] = str(low_only)
        joined = tmp / "joined.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "--no-tile-size-limit", "-o", str(joined), *outs], check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(joined, out)
    facts = tiles.tile_stats(out)
    facts["keep_fraction_by_zoom"] = {str(z): round(float(f), 6) for z, f in sorted(fractions.items())}
    facts["parts"] = len(jobs)
    return facts


def build_parallel(fips: str, layer: str, counts_dir: Path, out_dir: Path, workers: int = 4, log=print) -> dict:
    """Place and tile in parallel into out_dir; returns timings and the merged table's size."""
    reg = registry.load(layer)
    t = time.time()
    periods = place_parallel(fips, layer, counts_dir, workers)
    t_place = time.time() - t
    table = merge(periods)
    t = time.time()
    facts = tile_parallel(table, out_dir / "dots.pmtiles", reg, workers)
    log(f"parallel {layer}: placed in {t_place:.0f}s, tiled in {time.time() - t:.0f}s with {workers} workers")
    return {"table": table, "tiles": facts, "place_seconds": t_place, "tile_seconds": time.time() - t}
