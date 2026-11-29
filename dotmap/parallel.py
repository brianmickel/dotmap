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


_worker = {}


def _init_worker(fips, layer, use_buildings, counts_dir):
    """Load the state's buildings, counts and geometry once per worker process, not per county."""
    st, reg = state(fips), registry.load(layer)
    ad = adapter(reg)
    geoms = {}
    for period in reg["periods"]:
        counts = Counts.read(Path(counts_dir) / f"{period}.parquet")
        if counts.geo_vintage not in geoms:
            geoms[counts.geo_vintage] = ad.geometry(st, period)
        _worker[period] = (counts, geoms[counts.geo_vintage])
    _worker["reg"] = reg
    _worker["buildings"] = Buildings(load_buildings(st)) if use_buildings else NoBuildings()


def _place_county(county):
    reg, buildings = _worker["reg"], _worker["buildings"]
    out = []
    for period in reg["periods"]:
        counts, geoms = _worker[period]
        only = {g for g in counts.geo_ids if g[2:5] == county}
        out.append(place_period(counts, geoms, buildings, reg, only_geo=only))
    return county, out


def place_parallel(fips: str, layer: str, counts_dir: Path, workers: int, use_buildings: bool = True):
    """Per-period dots for the whole state, placed county by county in worker processes."""
    reg = registry.load(layer)
    counties = sorted({g[2:5] for p in reg["periods"] for g in Counts.read(counts_dir / f"{p}.parquet").geo_ids})
    if use_buildings:
        load_buildings(state(fips))  # fill the cache once, before the workers read it
    init = (fips, layer, use_buildings, str(counts_dir))
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=init) as pool:
        parts = dict(pool.map(_place_county, counties))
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
    """Tile the dots in parts split by zoom-8 tile, then join; identical to tiles.build."""
    maxzoom, fractions, mz = tiles.plan(table)
    x, y = table.column("x").to_numpy(), table.column("y").to_numpy()
    part = tiles.tile_index(x, y, SPLIT_ZOOM)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs = []
        for k in np.unique(part):
            sel = part == k
            src = tmp / f"p{k}.geojsonseq"
            tiles.write_geojsonseq(table.filter(pa.array(sel)), mz[sel], src)
            jobs.append((str(src), str(tmp / f"p{k}.pmtiles"), reg["title"], SPLIT_ZOOM, maxzoom))
        # Tile the low-zoom dots to full zoom too, because Tippecanoe rounds coordinates to the run's
        # maximum zoom; then keep only zooms below SPLIT_ZOOM from that run.
        low = mz < SPLIT_ZOOM
        src = tmp / "low.geojsonseq"
        tiles.write_geojsonseq(table.filter(pa.array(low)), mz[low], src)
        jobs.append((str(src), str(tmp / "low_full.pmtiles"), reg["title"], tiles.MINZOOM, maxzoom))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            outs = list(pool.map(_tile_part, jobs))
        low_only = tmp / "low.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "-z", str(SPLIT_ZOOM - 1), "-o", str(low_only), outs[-1]], check=True)
        outs[-1] = str(low_only)
        joined = tmp / "joined.pmtiles"
        subprocess.run(["tile-join", "-q", "-f", "--no-tile-size-limit", "-o", str(joined), *outs], check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(joined, out)
    return tiles.tile_stats(out, fractions, parts=len(jobs))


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
