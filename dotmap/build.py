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
import pyarrow as pa
import pyarrow.parquet as pq

from . import contract, registry, stability, tiles
from .counts import Counts
from .data import BUILD
from .dots import SEED, PeriodDots, merge, place_layer
from .field import CELL
from .states import STATES, State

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


def place_state(st: State, layer_id: str, use_buildings: bool = True, workers: int = 1, log=print) -> pa.Table:
    """Count and place one layer for one state; writes counts/, dots.parquet and placed.json.

    placed.json holds the placement facts (periods, stability, how it ran) that a manifest repeats;
    the national build reads it from every state. Periods the source does not publish for this
    state (some LODES years) are left out and logged.
    """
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
    log(f"{layer.id} {st.abbr}: placed {len(periods)} periods in {place_seconds:.0f}s with {workers} worker(s)")
    table = merge(periods)
    pq.write_table(table, out / "dots.parquet")
    write_json(out / "placed.json", {
        "periods": [period_facts(i, c, d) for i, (c, d) in enumerate(zip(counts, periods))],
        "stability": stability.report(st, layer, periods),
        "attribution": f"{CENSUS}; {BUILDINGS}" if use_buildings else CENSUS,
        "build": {"cell_degrees": CELL, "seed": SEED, "buildings": use_buildings, "workers": workers,
                  "place_seconds": round(place_seconds, 1)},
    })
    return table


def build_layer(st: State, layer_id: str, use_buildings: bool = True, workers: int = 1, log=print) -> Path:
    """Build one layer for one state: place it, then tile it and write its manifest."""
    tiles.require_tools()
    table = place_state(st, layer_id, use_buildings, workers, log)
    placed = json.loads((BUILD / st.fips / layer_id / "placed.json").read_text())
    return publish_layer(st.fips, layer_id, table, placed, workers, log)


def build_national(layer_id: str, workers: int = 1, log=print) -> Path:
    """Tile one layer for the whole country from every state's placed dots (see place_state).

    Each state is placed on its own; the dots are independent of how the country is split, so the
    national tiles are the states' dots tiled together. Every state must have the same periods,
    so each period has the same mask bit everywhere.
    """
    tiles.require_tools()
    placed, tables = [], []
    for st in sorted(STATES.values(), key=lambda s: s.fips):
        d = BUILD / st.fips / layer_id
        if not (d / "placed.json").exists() or not (d / "dots.parquet").exists():
            raise FileNotFoundError(f"{layer_id}: {st.abbr} is not placed; run `dotmap build --state {st.fips} {layer_id} --place-only`")
        placed.append((st, json.loads((d / "placed.json").read_text())))
        tables.append(pq.read_table(d / "dots.parquet"))
    first = placed[0][1]
    shape = [(p["id"], p["bit"]) for p in first["periods"]]
    for st, p in placed:
        if [(q["id"], q["bit"]) for q in p["periods"]] != shape:
            raise ValueError(f"{layer_id}: {st.abbr} has periods {[q['id'] for q in p['periods']]}, others have {[i for i, _ in shape]}")
    table = pa.concat_tables(tables)
    if len(np.unique(table.column("key").to_numpy())) != table.num_rows:
        raise ValueError(f"{layer_id}: two states placed a dot with the same key")
    log(f"{layer_id}: {table.num_rows:,} dots from {len(placed)} states")
    national = {
        "periods": [_sum_periods([p["periods"][i] for _, p in placed]) for i in range(len(shape))],
        "stability": {"by_state": {st.abbr: p["stability"] for st, p in placed}},
        "attribution": first["attribution"],
        "build": {**first["build"], "states": len(placed),
                  "place_seconds": round(sum(p["build"]["place_seconds"] for _, p in placed), 1)},
    }
    return publish_layer("us", layer_id, table, national, workers, log)


def _sum_periods(per_state: list[dict]) -> dict:
    """One period's facts for the country: counts summed over states."""
    total = lambda k: sum(p[k] for p in per_state)
    by_category = {c: sum(p["by_category"][c] for p in per_state) for c in per_state[0]["by_category"]}
    first = per_state[0]
    return {"id": first["id"], "bit": first["bit"], "count_total": total("count_total"), "dots": total("dots"),
            "areas": total("areas"), "areas_in_buildings": total("areas_in_buildings"),
            "geo_vintage": first["geo_vintage"], "source": first["source"], "by_category": by_category}


# Where the map opens for areas whose bounds cross the 180th meridian (the Aleutians), which would
# otherwise open on the whole globe: the lower 48 states, and mainland Alaska.
HOME = {"us": [-125.0, 24.5, -66.9, 49.4], "02": [-170.0, 51.0, -130.0, 71.5]}


def publish_layer(area: str, layer_id: str, table: pa.Table, placed: dict, workers: int, log=print) -> Path:
    """Tile the dots and write the manifest and the area's index.

    The tiles are written before the manifest, so a failed build leaves the previous build's files
    consistent with each other; old archives go only once the new manifest no longer names them.
    """
    layer = registry.load(layer_id)
    out = BUILD / area / layer.id
    t = time.time()
    tile_facts = tiles.build(table, out / "dots.pmtiles", layer.title, placed["attribution"], workers)
    archive = name_by_content(out / "dots.pmtiles")
    manifest = {
        "layer": layer.id, "title": layer.title, "unit": layer.unit, "unit_plural": layer.unit_plural,
        "area": area, "period_span": layer.period_span, "periods": placed["periods"],
        "categories": layer.categories_json(), "notes": list(layer.notes), "attribution": placed["attribution"],
        "distinct_dots": table.num_rows, "stability": placed["stability"],
        "tiles": {"archive": archive.name, **tile_facts}, "home": HOME.get(area, tile_facts["bounds"]),
        "moe_recorded": any(p.get("moe_recorded") for p in placed["periods"]),
        "build": {**placed["build"], "tile_seconds": round(time.time() - t, 1),
                  "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }
    write_json(out / "manifest.json", contract.check("Manifest", manifest))
    for old in out.glob("dots-*.pmtiles"):
        if old != archive:
            old.unlink()
    write_index(area)
    log(f"{layer.id} {area}: {table.num_rows:,} distinct dots, {tile_facts['bytes'] / 1e6:.1f} MB of tiles")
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


def write_index(area: str) -> Path:
    """data/build/<area>/index.json: the layers built for the area, for the viewer's layer menu."""
    root = BUILD / area
    layers = []
    for m in sorted(root.glob("*/manifest.json")):
        d = json.loads(m.read_text())
        layers.append({"id": d["layer"], "title": d["title"], "periods": [p["id"] for p in d["periods"]]})
    layers.sort(key=lambda l: registry.menu_rank(l["id"]))
    path = root / "index.json"
    write_json(path, contract.check("Index", {"area": area, "layers": layers}))
    return path
