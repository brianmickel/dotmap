"""Place dots in a region by bottom-k sampling over the shared random field."""

import math

import numpy as np
import shapely

from .field import CELL, PER_CHUNK, candidates, cell_range

MAX_BATCH = 4_000_000  # candidates generated per call, to bound memory


def place(region, need: int, stream: np.uint64, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The `need` lowest-ranked candidates of `stream` inside `region`: x, y, key.

    Exact: every candidate not generated has a rank at or above the chunks generated, so once
    enough candidates fall inside the region, the lowest `need` of them are the lowest overall.
    """
    if need <= 0:
        return np.empty(0), np.empty(0), np.empty(0, np.uint64)
    if region.is_empty or region.area == 0:
        raise ValueError("cannot place dots in an empty region")
    ci, cj = cell_range(region.bounds)
    shapely.prepare(region)
    hits_per_chunk = PER_CHUNK * region.area / (CELL * CELL)
    chunks = max(1, math.ceil(1.25 * need / hits_per_chunk) + 1)
    per_chunk = ci.size * PER_CHUNK
    xs, ys, rs, ks = [], [], [], []
    have, chunk0 = 0, 0
    while have < need:
        batch = min(chunks, max(1, MAX_BATCH // per_chunk))
        x, y, r, k = candidates(ci, cj, stream, chunk0, batch, seed)
        inside = shapely.contains_xy(region, x, y)
        xs.append(x[inside]); ys.append(y[inside]); rs.append(r[inside]); ks.append(k[inside])
        have += int(inside.sum())
        chunk0 += batch
        chunks = max(1, math.ceil(1.25 * (need - have) / hits_per_chunk) + 1)
        if chunk0 > 1_000_000:
            raise RuntimeError(f"region never filled: {have} of {need} after {chunk0} chunks")
    x, y, r, k = map(np.concatenate, (xs, ys, rs, ks))
    order = np.argsort(r, kind="stable")[:need]
    return x[order], y[order], k[order]
