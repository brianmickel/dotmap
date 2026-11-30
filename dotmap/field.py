"""The shared random field every dot is drawn from.

The plane is cut into fixed cells of CELL degrees. Each (layer, category, cell) owns an endless
stream of candidate points, generated in chunks: chunk k holds PER_CHUNK points, each with a
uniform position in the cell and a rank in [k, k + 1). Every value comes from a counter-based
hash of (seed, layer, category, cell, chunk, index), so any chunk can be regenerated anywhere,
in any order, with no stored state.

Taking the lowest-ranked candidates inside a region is bottom-k sampling. Because the field does
not depend on the year or on any boundary, the same people in the same place get the same dots
in every period, and a region that splits keeps most of its dots.
"""

import zlib

import numpy as np

CELL = 0.001  # degrees; about 110 m by 83 m at 41 degrees north
PER_CHUNK = 32

_M1 = np.uint64(0x9E3779B97F4A7C15)
_M2 = np.uint64(0xBF58476D1CE4E5B9)
_M3 = np.uint64(0x94D049BB133111EB)
_TOP53 = float(1 << 53)

# Salts that derive independent values from one candidate's hash. Each derived value needs its own,
# or it would be correlated with position or rank.
SALT_X, SALT_Y, SALT_RANK, SALT_THIN = (np.uint64(v) for v in (1, 2, 3, 0x7417))


def mix(x: np.ndarray) -> np.ndarray:
    """splitmix64's finaliser: a bijection on uint64 with good avalanche."""
    with np.errstate(over="ignore"):
        x = (x + _M1).astype(np.uint64)
        x = (x ^ (x >> np.uint64(30))) * _M2
        x = (x ^ (x >> np.uint64(27))) * _M3
        return x ^ (x >> np.uint64(31))


def unit_interval(h: np.ndarray) -> np.ndarray:
    """The top 53 bits of each hash as a float in [0, 1)."""
    return (h >> np.uint64(11)).astype(np.float64) / _TOP53


def stream_id(layer: str, category: str) -> np.uint64:
    """A stable 64-bit id for a (layer, category) stream, independent of registry order."""
    a = zlib.crc32(f"{layer}\x00{category}".encode())
    b = zlib.crc32(f"{category}\x00{layer}".encode())
    return np.uint64((a << 32) | b)


def cell_range(bounds: tuple[float, float, float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Integer cell coordinates of every cell overlapping the bounds."""
    minx, miny, maxx, maxy = bounds
    i = np.arange(int(np.floor(minx / CELL)), int(np.floor(maxx / CELL)) + 1, dtype=np.int64)
    j = np.arange(int(np.floor(miny / CELL)), int(np.floor(maxy / CELL)) + 1, dtype=np.int64)
    ci, cj = np.meshgrid(i, j, indexing="ij")
    return ci.ravel(), cj.ravel()


def candidates(ci: np.ndarray, cj: np.ndarray, stream: np.uint64, chunk0: int, chunks: int,
               seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Candidates of one stream for cells (ci, cj) and chunks chunk0 .. chunk0 + chunks - 1.

    Returns x, y (degrees), rank (float, chunk + uniform) and key: a 64-bit hash of the candidate's
    coordinates, distinct between candidates with overwhelming probability. merge treats equal keys as
    one dot and checks that no period holds two.
    """
    n_cell = ci.size
    k = np.arange(chunk0, chunk0 + chunks, dtype=np.int64)
    idx = np.arange(PER_CHUNK, dtype=np.int64)
    # Broadcast to (cell, chunk, index) and flatten.
    CI = np.broadcast_to(ci[:, None, None], (n_cell, chunks, PER_CHUNK)).ravel()
    CJ = np.broadcast_to(cj[:, None, None], (n_cell, chunks, PER_CHUNK)).ravel()
    K = np.broadcast_to(k[None, :, None], (n_cell, chunks, PER_CHUNK)).ravel()
    IDX = np.broadcast_to(idx[None, None, :], (n_cell, chunks, PER_CHUNK)).ravel()
    with np.errstate(over="ignore"):
        h = mix(np.uint64(seed) ^ stream)
        h = mix(h ^ CI.astype(np.uint64))
        h = mix(h ^ CJ.astype(np.uint64))
        h = mix(h ^ (K.astype(np.uint64) * np.uint64(PER_CHUNK) + IDX.astype(np.uint64)))
    x = (CI + unit_interval(mix(h ^ SALT_X))) * CELL
    y = (CJ + unit_interval(mix(h ^ SALT_Y))) * CELL
    rank = K + unit_interval(mix(h ^ SALT_RANK))
    return x, y, rank, h
