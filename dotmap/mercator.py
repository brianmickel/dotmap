"""Web Mercator tile addresses, for tiling and for finding building-footprint tiles."""

import math

import numpy as np


def tile_xy(lon, lat, z: int) -> tuple[np.ndarray, np.ndarray]:
    """Tile column and row containing each point at zoom z (scalars or arrays)."""
    n = 1 << z
    s = np.sin(np.radians(lat))
    tx = np.clip(((np.asarray(lon) + 180.0) / 360.0 * n).astype(np.int64), 0, n - 1)
    ty = np.clip(((0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n).astype(np.int64), 0, n - 1)
    return tx, ty


def tile_index(lon, lat, z: int) -> np.ndarray:
    """Each point's tile at zoom z, packed into one int64."""
    tx, ty = tile_xy(lon, lat, z)
    return tx * (1 << z) + ty


def quadkey(tx: int, ty: int, z: int) -> str:
    return "".join(str((1 if tx & (1 << (i - 1)) else 0) + (2 if ty & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))


def quadkeys_for_bounds(bounds: tuple[float, float, float, float], z: int) -> set[str]:
    minx, miny, maxx, maxy = bounds
    x0, y0 = (int(v) for v in tile_xy(minx, maxy, z))
    x1, y1 = (int(v) for v in tile_xy(maxx, miny, z))
    return {quadkey(x, y, z) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
