"""Place dots in a region by bottom-k sampling over the shared random field."""

import math

import numpy as np
import shapely

from .field import CELL, PER_CHUNK, candidates, cell_range

MAX_BATCH = 4_000_000  # candidates generated per call, to bound memory
OVERSHOOT = 1.25  # generate 25% more chunks than the expected need, so one pass usually suffices
MAX_CHUNKS = 1_000_000  # past this, the region is far too small for its count (a degenerate area)
CELL_TEST_BLOCK = 500_000  # cell boxes tested against the region at a time


def touching_cells(region) -> tuple[np.ndarray, np.ndarray]:
    """Cells of the field that intersect the region, not merely its bounding box.

    A thin diagonal region can have a bounding box of millions of cells but touch only a few
    thousand; candidates in the others could never fall inside it.
    """
    ci, cj = cell_range(region.bounds)
    keep = np.zeros(ci.size, bool)
    for s in range(0, ci.size, CELL_TEST_BLOCK):
        i, j = ci[s:s + CELL_TEST_BLOCK], cj[s:s + CELL_TEST_BLOCK]
        boxes = shapely.box(i * CELL, j * CELL, (i + 1) * CELL, (j + 1) * CELL)
        keep[s:s + CELL_TEST_BLOCK] = shapely.intersects(region, boxes)
    return ci[keep], cj[keep]


def place(region, need: int, stream: np.uint64, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The `need` lowest-ranked candidates of `stream` inside `region`: x, y, key.

    Exact: every candidate not generated has a rank at or above the chunks generated, so once
    enough candidates fall inside the region, the lowest `need` of them are the lowest overall.
    Memory stays bounded: each call to the field generates at most MAX_BATCH candidates.
    """
    if need <= 0:
        return np.empty(0), np.empty(0), np.empty(0, np.uint64)
    if region.is_empty or region.area == 0:
        raise ValueError("cannot place dots in an empty region")
    shapely.prepare(region)
    ci, cj = cell_range(region.bounds)
    if ci.size * PER_CHUNK > MAX_BATCH:
        ci, cj = touching_cells(region)
    hits_per_chunk = PER_CHUNK * region.area / (CELL * CELL)
    chunks = max(1, math.ceil(OVERSHOOT * need / hits_per_chunk) + 1)
    cells_per_call = max(1, MAX_BATCH // PER_CHUNK)
    xs, ys, rs, ks = [], [], [], []
    have, chunk0 = 0, 0
    while have < need:
        batch = min(chunks, max(1, MAX_BATCH // (ci.size * PER_CHUNK)))
        for s in range(0, ci.size, cells_per_call):
            x, y, r, k = candidates(ci[s:s + cells_per_call], cj[s:s + cells_per_call], stream, chunk0, batch, seed)
            inside = shapely.contains_xy(region, x, y)
            xs.append(x[inside]); ys.append(y[inside]); rs.append(r[inside]); ks.append(k[inside])
            have += int(inside.sum())
        chunk0 += batch
        chunks = max(1, math.ceil(OVERSHOOT * (need - have) / hits_per_chunk) + 1)
        if chunk0 > MAX_CHUNKS:
            raise RuntimeError(f"region never filled: {have} of {need} after {chunk0} chunks")
    x, y, r, k = map(np.concatenate, (xs, ys, rs, ks))
    order = np.argsort(r, kind="stable")[:need]
    return x[order], y[order], k[order]
