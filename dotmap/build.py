"""Build one layer for one state: counts, placement, merged dots, tiles and a manifest.

Output, in data/build/<state fips>/<layer>/:
  counts/<period>.parquet  the count table for each period
  dots.parquet             one row per distinct dot: x, y, category index, period mask, key
  dots-<sha12>.pmtiles     vector tiles, one feature per distinct dot, properties c and m; named by
                           content, so a published tile archive never changes under its name
  manifest.json            periods, categories, totals, stability, tile facts
"""

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from . import contract, registry, stability, tiles
from .counts import Counts
from .data import BUILD
from .dots import SEED, PeriodDots, merge, place_layer
from .field import CELL
from .states import State

Z_90 = 1.645  # ACS margins of error are at 90% confidence: standard error = margin / 1.645
CENSUS = "U.S. Census Bureau"
BUILDINGS = "Microsoft building footprints"


def write_json(path: Path, value) -> None:
    """Write JSON through a temporary file and a rename, so a reader never sees half a file."""
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(value, indent=1))
    part.replace(path)


def moe_summary(counts: Counts) -> dict:
    """For estimates: the median coefficient of variation per category, over areas with a non-zero estimate."""
    if counts.moe is None:
        return {}
    est, se = counts.matrix.astype(float), counts.moe.astype(float) / Z_90
    out = {}
    for j, c in enumerate(counts.categories):
        ok = (est[:, j] > 0) & (se[:, j] >= 0)  # skip zero estimates and suppressed margins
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
    """Build one layer; `workers` processes place counties and tile zoom-8 tiles in parallel.

    Periods the source does not publish for this state (some LODES years) are left out and logged.
    The tiles are written before dots.parquet and the manifest, so a failed build leaves the
    previous build's files consistent with each other.
    """
    tiles.require_tools()
    layer = registry.load(layer_id)
    out = BUILD / st.fips / layer.id
    have = [p for p in layer.periods if layer.source.available(st, p)]
    if missing := sorted(set(layer.periods) - set(have)):
        log(f"{layer.id}: no source data for {st.abbr} in {', '.join(missing)}; those periods are left out")
    if not have:
        raise RuntimeError(f"{layer.id}: no source data for {st.abbr}; run `dotmap fetch --state {st.fips} {layer.id}`")
    counts = [layer.source.read(layer, st, period) for period in have]
    for c in counts:
        c.write(out / "counts" / f"{c.period}.parquet")
    t = time.time()
    periods = place_layer(st, layer, counts, use_buildings, workers)
    place_seconds = time.time() - t
    log(f"{layer.id}: placed {len(periods)} periods in {place_seconds:.0f}s with {workers} worker(s)")
    period_meta = [period_facts(i, c, d) for i, (c, d) in enumerate(zip(counts, periods))]
    table = merge(periods)
    stab = stability.report(st, layer, periods)
    attribution = f"{CENSUS}; {BUILDINGS}" if use_buildings else CENSUS
    t = time.time()
    tile_facts = tiles.build(table, out / "dots.pmtiles", layer.title, attribution, workers)
    archive = name_by_content(out / "dots.pmtiles")
    tile_facts = {"archive": archive.name, **tile_facts}
    pq.write_table(table, out / "dots.parquet")
    manifest = {
        "layer": layer.id, "title": layer.title, "unit": layer.unit, "unit_plural": layer.unit_plural,
        "area": st.fips, "period_span": layer.period_span, "periods": period_meta,
        "categories": layer.categories_json(), "notes": list(layer.notes), "attribution": attribution,
        "distinct_dots": table.num_rows, "stability": stab, "tiles": tile_facts,
        "moe_recorded": any(p.get("moe_recorded") for p in period_meta),
        "build": {"cell_degrees": CELL, "seed": SEED, "buildings": use_buildings, "workers": workers,
                  "place_seconds": round(place_seconds, 1), "tile_seconds": round(time.time() - t, 1),
                  "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }
    write_json(out / "manifest.json", contract.check("Manifest", manifest))
    for old in out.glob("dots-*.pmtiles"):  # only once the manifest no longer names them
        if old != archive:
            old.unlink()
    write_index(st)
    log(f"{layer.id}: {table.num_rows:,} distinct dots, {tile_facts['bytes'] / 1e6:.1f} MB of tiles")
    return out


def name_by_content(path: Path) -> Path:
    """Rename a tile archive to dots-<first 12 hex of its SHA-256>.pmtiles; returns the new path."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    named = path.with_name(f"dots-{h.hexdigest()[:12]}.pmtiles")
    path.replace(named)
    return named


def write_index(st: State) -> Path:
    """data/build/<fips>/index.json: the layers built for the state, for the viewer's layer menu."""
    root = BUILD / st.fips
    layers = []
    for m in sorted(root.glob("*/manifest.json")):
        d = json.loads(m.read_text())
        layers.append({"id": d["layer"], "title": d["title"], "periods": [p["id"] for p in d["periods"]]})
    layers.sort(key=lambda l: registry.menu_rank(l["id"]))
    path = root / "index.json"
    write_json(path, contract.check("Index", {"area": st.fips, "layers": layers}))
    return path
