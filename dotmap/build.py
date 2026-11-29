"""Build one layer for one state: counts, placement, merged dots, tiles and a manifest.

Output, in data/build/<state fips>/<layer>/:
  counts/<period>.parquet  the count table for each period
  dots.parquet             one row per distinct dot: x, y, category index, period mask
  dots.pmtiles             vector tiles, one feature per distinct dot, properties c and m
  manifest.json            periods, categories, totals, stability, tile facts
"""

import importlib
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from . import registry, stability, tiles
from .counts import Counts
from .field import CELL, stream_id
from .fetch import ROOT
from .place import place
from .regions import Buildings, NoBuildings, load_buildings
from .states import State

BUILD = ROOT / "data" / "build"
SEED = 0


def adapter(reg: dict):
    return importlib.import_module(f"dotmap.adapters.{reg['adapter']}")


@dataclass
class PeriodDots:
    period: str
    x: np.ndarray
    y: np.ndarray
    cat: np.ndarray   # int16, index into the registry's categories
    key: np.ndarray   # uint64, the candidate's identity in the shared field
    geo: np.ndarray   # int32, index into geo_ids
    geo_ids: list[str]
    masked_areas: int


def place_period(counts: Counts, geoms: dict, buildings, reg: dict, only_geo: set | None = None) -> PeriodDots:
    cat_ids = [c["id"] for c in reg["categories"]]
    if counts.categories != cat_ids:
        raise ValueError(f"{counts.period}: count categories {counts.categories} differ from registry {cat_ids}")
    if (counts.layer, counts.unit) != (reg["id"], reg["unit"]):
        raise ValueError(f"{counts.period}: counts are {counts.layer}/{counts.unit}, registry is {reg['id']}/{reg['unit']}")
    streams = [stream_id(reg["id"], c) for c in cat_ids]
    xs, ys, cs, ks, gs = [], [], [], [], []
    masked = 0
    for gi, gid in enumerate(counts.geo_ids):
        if only_geo is not None and gid not in only_geo:
            continue
        row = counts.matrix[gi]
        units = int(row[row > 0].sum())
        if units == 0:
            continue
        if gid not in geoms:
            raise ValueError(f"{counts.period}: no geometry for area {gid}")
        region, used = buildings.region_for(geoms[gid], units)
        masked += used
        for ci, n in enumerate(row):
            if n <= 0:
                continue
            x, y, k = place(region, int(n), streams[ci], SEED)
            xs.append(x); ys.append(y); ks.append(k)
            cs.append(np.full(x.size, ci, np.int16)); gs.append(np.full(x.size, gi, np.int32))
    cat = lambda parts, dt: np.concatenate(parts) if parts else np.empty(0, dt)
    return PeriodDots(counts.period, cat(xs, np.float64), cat(ys, np.float64), cat(cs, np.int16),
                      cat(ks, np.uint64), cat(gs, np.int32), counts.geo_ids, masked)


def merge(periods: list[PeriodDots]) -> pa.Table:
    """One row per distinct dot, with a bit per period it appears in."""
    if len(periods) > 32:
        raise ValueError("a 32-bit period mask holds at most 32 periods")
    keys = np.concatenate([p.key for p in periods])
    bits = np.concatenate([np.full(p.key.size, 1 << i, np.uint32) for i, p in enumerate(periods)])
    xs = np.concatenate([p.x for p in periods])
    ys = np.concatenate([p.y for p in periods])
    cs = np.concatenate([p.cat for p in periods])
    uniq, first, inv = np.unique(keys, return_index=True, return_inverse=True)
    mask = np.zeros(uniq.size, np.uint32)
    np.bitwise_or.at(mask, inv, bits)
    return pa.table({"x": xs[first], "y": ys[first], "c": cs[first], "m": mask, "key": uniq})


def moe_summary(counts: Counts) -> dict:
    """For estimates: the median coefficient of variation per category, over areas with a non-zero estimate."""
    if counts.moe is None:
        return {}
    est, se = counts.matrix.astype(float), counts.moe.astype(float) / 1.645
    out = {}
    for j, c in enumerate(counts.categories):
        ok = est[:, j] > 0
        out[c] = round(float(np.median(se[ok, j] / est[ok, j])), 3) if ok.any() else None
    return {"moe_recorded": True, "median_cv_by_category": out}


def build_layer(st: State, layer: str, use_buildings: bool = True, log=print, workers: int = 1) -> Path:
    """Build one layer; with workers > 1, place per county and tile per zoom-8 tile in parallel."""
    reg = registry.load(layer)
    ad = adapter(reg)
    out = BUILD / st.fips / layer
    (out / "counts").mkdir(parents=True, exist_ok=True)
    counts_by_period = {}
    for period in reg["periods"]:
        counts_by_period[period] = ad.read(st, period)
        counts_by_period[period].write(out / "counts" / f"{period}.parquet")
    t = time.time()
    if workers > 1:
        from .parallel import place_parallel

        periods = place_parallel(st.fips, layer, out / "counts", workers, use_buildings)
        seconds = {p.period: None for p in periods}
        log(f"{layer}: placed {len(periods)} periods in {time.time() - t:.0f}s with {workers} workers")
    else:
        buildings = Buildings(load_buildings(st)) if use_buildings else NoBuildings()
        periods, seconds, geoms = [], {}, {}
        for period, counts in counts_by_period.items():
            t = time.time()
            if counts.geo_vintage not in geoms:  # the jobs layer reuses one block file for 23 years
                geoms[counts.geo_vintage] = ad.geometry(st, period)
            periods.append(place_period(counts, geoms[counts.geo_vintage], buildings, reg))
            seconds[period] = round(time.time() - t, 1)
            log(f"{layer} {period}: {periods[-1].x.size:,} dots in {seconds[period]}s")
    period_meta = []
    for i, pd in enumerate(periods):
        counts = counts_by_period[pd.period]
        if pd.x.size != counts.total:
            raise RuntimeError(f"{pd.period}: placed {pd.x.size:,} dots for {counts.total:,} units")
        period_meta.append({"id": pd.period, "bit": i, "count_total": counts.total, "dots": int(pd.x.size),
                            "areas": len(counts.geo_ids), "areas_in_buildings": pd.masked_areas,
                            "geo_vintage": counts.geo_vintage, "source": counts.source,
                            "by_category": {c: int((pd.cat == j).sum()) for j, c in enumerate(counts.categories)},
                            "seconds": seconds[pd.period], **moe_summary(counts)})
    table = merge(periods)
    pq.write_table(table, out / "dots.parquet")
    stab = stability.report(st, reg, periods)
    if workers > 1:
        from .parallel import tile_parallel

        tile_facts = tile_parallel(table, out / "dots.pmtiles", reg, workers)
    else:
        tile_facts = tiles.build(table, out / "dots.pmtiles", reg)
    manifest = {
        "layer": layer, "title": reg["title"], "unit": reg["unit"], "unit_plural": reg["unit_plural"],
        "state": st.fips, "period_span": reg.get("period_span", 1), "periods": period_meta,
        "categories": reg["categories"], "notes": reg.get("notes", []),
        "distinct_dots": table.num_rows, "stability": stab, "tiles": tile_facts,
        "moe_recorded": any(p.get("moe_recorded") for p in period_meta),
        "build": {"cell_degrees": CELL, "seed": SEED, "buildings": use_buildings, "workers": workers,
                  "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    write_index(st)
    log(f"{layer}: {table.num_rows:,} distinct dots, {tile_facts['bytes'] / 1e6:.1f} MB of tiles")
    return out


def write_index(st: State) -> Path:
    """data/build/<fips>/index.json: the layers built for the state, for the viewer's layer menu."""
    root = BUILD / st.fips
    layers = []
    for m in sorted(root.glob("*/manifest.json")):
        d = json.loads(m.read_text())
        layers.append({"id": d["layer"], "title": d["title"], "periods": [p["id"] for p in d["periods"]]})
    order = {"race_ethnicity": 0, "household_income": 1, "jobs_by_sector": 2}
    layers.sort(key=lambda l: (order.get(l["id"], 99), l["id"]))
    path = root / "index.json"
    path.write_text(json.dumps({"state": st.fips, "layers": layers}, indent=1))
    return path
