"""Build one layer for one state: counts, placement, merged dots, tiles and a manifest.

Output, in data/build/<state fips>/<layer>/:
  counts/<period>.parquet  the count table for each period
  dots.parquet             one row per distinct dot: x, y, category index, period mask, key
  dots.pmtiles             vector tiles, one feature per distinct dot, properties c and m
  manifest.json            periods, categories, totals, stability, tile facts
"""

import json
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from . import registry, stability, tiles
from .counts import Counts
from .data import BUILD
from .dots import SEED, PeriodDots, merge, place_layer
from .field import CELL
from .states import State

LAYER_ORDER = ["race_ethnicity", "household_income", "jobs_by_sector"]  # the viewer's layer menu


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


def period_facts(bit: int, counts: Counts, dots: PeriodDots) -> dict:
    if dots.x.size != counts.total:
        raise RuntimeError(f"{counts.period}: placed {dots.x.size:,} dots for {counts.total:,} units")
    return {"id": counts.period, "bit": bit, "count_total": counts.total, "dots": int(dots.x.size),
            "areas": len(counts.geo_ids), "areas_in_buildings": dots.areas_in_buildings,
            "geo_vintage": counts.geo_vintage, "source": counts.source,
            "by_category": {c: int((dots.cat == j).sum()) for j, c in enumerate(counts.categories)},
            **moe_summary(counts)}


def build_layer(st: State, layer_id: str, use_buildings: bool = True, workers: int = 1, log=print) -> Path:
    """Build one layer; `workers` processes place counties and tile zoom-8 tiles in parallel."""
    layer = registry.load(layer_id)
    out = BUILD / st.fips / layer.id
    counts = [layer.source.read(layer, st, period) for period in layer.periods]
    for c in counts:
        c.write(out / "counts" / f"{c.period}.parquet")
    t = time.time()
    periods = place_layer(st, layer, counts, use_buildings, workers)
    place_seconds = time.time() - t
    log(f"{layer.id}: placed {len(periods)} periods in {place_seconds:.0f}s with {workers} worker(s)")
    period_meta = [period_facts(i, c, d) for i, (c, d) in enumerate(zip(counts, periods))]
    table = merge(periods)
    pq.write_table(table, out / "dots.parquet")
    t = time.time()
    tile_facts = tiles.build(table, out / "dots.pmtiles", layer.title, workers)
    manifest = {
        "layer": layer.id, "title": layer.title, "unit": layer.unit, "unit_plural": layer.unit_plural,
        "state": st.fips, "period_span": layer.period_span, "periods": period_meta,
        "categories": layer.categories_json(), "notes": list(layer.notes),
        "distinct_dots": table.num_rows, "stability": stability.report(st, layer, periods), "tiles": tile_facts,
        "moe_recorded": any(p.get("moe_recorded") for p in period_meta),
        "build": {"cell_degrees": CELL, "seed": SEED, "buildings": use_buildings, "workers": workers,
                  "place_seconds": round(place_seconds, 1), "tile_seconds": round(time.time() - t, 1),
                  "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    write_index(st)
    log(f"{layer.id}: {table.num_rows:,} distinct dots, {tile_facts['bytes'] / 1e6:.1f} MB of tiles")
    return out


def write_index(st: State) -> Path:
    """data/build/<fips>/index.json: the layers built for the state, for the viewer's layer menu."""
    root = BUILD / st.fips
    layers = []
    for m in sorted(root.glob("*/manifest.json")):
        d = json.loads(m.read_text())
        layers.append({"id": d["layer"], "title": d["title"], "periods": [p["id"] for p in d["periods"]]})
    rank = {k: i for i, k in enumerate(LAYER_ORDER)}
    layers.sort(key=lambda l: (rank.get(l["id"], len(rank)), l["id"]))
    path = root / "index.json"
    path.write_text(json.dumps({"state": st.fips, "layers": layers}, indent=1))
    return path
