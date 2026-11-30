"""A layer's dots: placed per period, area by area, then merged into one row per distinct dot.

Placement is independent per area, so the work is split into one job per census tract, and the
jobs run in a pool of worker processes, or in this process when there is one worker. Either way the
result is the same: the dots depend only on each area's counts and the shared random field.
Tracts, not counties, because one county holds 60% of Rhode Island's dots and would leave the
other workers idle.
"""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np
import pyarrow as pa

from .counts import Counts
from .field import stream_id
from .place import place
from .registry import MAX_PERIODS, Layer
from .regions import Buildings, NoBuildings, load_buildings
from .states import State

SEED = 0


@dataclass
class PeriodDots:
    period: str
    x: np.ndarray
    y: np.ndarray
    cat: np.ndarray   # int16, index into the layer's categories
    key: np.ndarray   # uint64, the candidate's identity in the shared field
    geo: np.ndarray   # int32, index into geo_ids
    geo_ids: list[str]
    areas_in_buildings: int


def place_areas(counts: Counts, rows: np.ndarray, geoms: dict, buildings, layer: Layer) -> PeriodDots:
    """Dots for the areas at `rows` of the count table."""
    streams = [stream_id(layer.id, c) for c in counts.categories]
    xs, ys, cs, ks, gs = [], [], [], [], []
    in_buildings = 0
    for gi in rows.tolist():
        row = counts.matrix[gi]
        units = int(row[row > 0].sum())
        if units == 0:
            continue
        gid = counts.geo_ids[gi]
        if gid not in geoms:
            raise ValueError(f"{counts.period}: no geometry for area {gid}")
        region, used = buildings.region_for(geoms[gid], units)
        in_buildings += used
        for ci, n in enumerate(row.tolist()):
            if n <= 0:
                continue
            try:
                x, y, k = place(region, n, streams[ci], SEED)
            except (ValueError, RuntimeError) as e:
                raise type(e)(f"{counts.period} area {gid}, {counts.categories[ci]} "
                              f"({'in buildings' if used else 'whole area'}): {e}") from e
            xs.append(x); ys.append(y); ks.append(k)
            cs.append(np.full(x.size, ci, np.int16)); gs.append(np.full(x.size, gi, np.int32))
    return PeriodDots(counts.period, _join(xs, np.float64), _join(ys, np.float64), _join(cs, np.int16),
                      _join(ks, np.uint64), _join(gs, np.int32), counts.geo_ids, in_buildings)


def _join(parts: list[np.ndarray], dtype) -> np.ndarray:
    return np.concatenate(parts) if parts else np.empty(0, dtype)


def job_of(geo_id: str) -> str:
    """The census tract: block and block-group GEOIDs both start with state (2), county (3), tract (6)."""
    return geo_id[:11]


class _Placer:
    """One process's share of the work: buildings and geometry loaded once, then jobs placed."""

    def __init__(self, st: State, layer: Layer, counts: list[Counts], use_buildings: bool):
        self.layer, self.counts = layer, counts
        self.buildings = Buildings(load_buildings(st)) if use_buildings else NoBuildings()
        by_vintage = {}
        for c in counts:  # the jobs layer reuses one block file for all 23 years
            if c.geo_vintage not in by_vintage:
                by_vintage[c.geo_vintage] = layer.source.geometry(st, c.period)
        self.geoms = [by_vintage[c.geo_vintage] for c in counts]
        self.rows = [_rows_by_job(c) for c in counts]

    def job(self, job: str) -> list[PeriodDots]:
        return [place_areas(c, rows.get(job, np.empty(0, np.int64)), g, self.buildings, self.layer)
                for c, g, rows in zip(self.counts, self.geoms, self.rows)]


def _rows_by_job(counts: Counts) -> dict[str, np.ndarray]:
    job = np.array([job_of(g) for g in counts.geo_ids])
    order = np.argsort(job, kind="stable")
    keys, starts = np.unique(job[order], return_index=True)
    return dict(zip(keys.tolist(), np.split(order, starts[1:])))


_worker: _Placer | None = None


def _init_worker(*args):
    global _worker
    _worker = _Placer(*args)


def _place_job(job: str) -> list[PeriodDots]:
    return _worker.job(job)


def place_layer(st: State, layer: Layer, counts: list[Counts], use_buildings: bool = True,
                workers: int = 1) -> list[PeriodDots]:
    """Every period's dots for the state, placed tract by tract."""
    if not counts:
        raise ValueError(f"{layer.id}: no periods to place")
    jobs = sorted({job_of(g) for c in counts for g in c.geo_ids})
    args = (st, layer, counts, use_buildings)
    if workers == 1:
        placer = _Placer(*args)
        parts = [placer.job(k) for k in jobs]
    else:
        if use_buildings:
            load_buildings(st)  # fill the cache once, before any worker reads it
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=args) as pool:
            parts = list(pool.map(_place_job, jobs, chunksize=max(1, len(jobs) // (workers * 8))))
    periods = []
    for i, c in enumerate(counts):
        ps = [part[i] for part in parts]
        periods.append(PeriodDots(c.period, *(np.concatenate([getattr(p, f) for p in ps])
                                              for f in ("x", "y", "cat", "key", "geo")),
                                  c.geo_ids, sum(p.areas_in_buildings for p in ps)))
    return periods


def merge(periods: list[PeriodDots]) -> pa.Table:
    """One row per distinct dot, with a bit per period it appears in."""
    if not periods:
        raise ValueError("no periods to merge")
    if len(periods) > MAX_PERIODS:
        raise ValueError(f"a period mask holds at most {MAX_PERIODS} periods")
    keys = np.concatenate([p.key for p in periods])
    bits = np.concatenate([np.full(p.key.size, 1 << i, np.uint32) for i, p in enumerate(periods)])
    xs = np.concatenate([p.x for p in periods])
    ys = np.concatenate([p.y for p in periods])
    cs = np.concatenate([p.cat for p in periods])
    uniq, first, inv = np.unique(keys, return_index=True, return_inverse=True)
    mask = np.zeros(uniq.size, np.uint32)
    np.bitwise_or.at(mask, inv, bits)
    for i, p in enumerate(periods):  # two dots with one key in one period would silently become one
        if (n := int(((mask >> i) & 1).sum())) != p.key.size:
            raise ValueError(f"{p.period}: {p.key.size - n} dots share a key with another dot in the same period")
    return pa.table({"x": xs[first], "y": ys[first], "c": cs[first], "m": mask, "key": uniq})


def merge_tables(tables: list[pa.Table]) -> pa.Table:
    """Merged dot tables (one per state) as one, with one row per distinct dot.

    Census blocks are redrawn each decade, so along a state border one state's 2000 or 2010 block
    can overlap the neighbour's 2020 block, and both states can place the same candidate (same
    key, so the same position and group) in different periods. That is one dot present in both
    periods, as within a state, so its period masks are combined. Two tables claiming one key in
    the same period would lose a dot, and raise.
    """
    if not tables:
        raise ValueError("no tables to merge")
    t = pa.concat_tables(tables)
    keys, masks = t.column("key").to_numpy(), t.column("m").to_numpy()
    uniq, first, inv = np.unique(keys, return_index=True, return_inverse=True)
    mask = np.zeros(uniq.size, np.uint32)
    np.bitwise_or.at(mask, inv, masks)
    for bit in range(MAX_PERIODS):
        before = int(((masks >> bit) & 1).sum())
        if before and int(((mask >> bit) & 1).sum()) != before:
            raise ValueError(f"period bit {bit}: two tables placed the same dot in the same period")
    take = lambda name: t.column(name).to_numpy()[first]
    return pa.table({"x": take("x"), "y": take("y"), "c": take("c"), "m": mask, "key": uniq})
