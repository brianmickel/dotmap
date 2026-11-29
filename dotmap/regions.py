"""Placement regions: the part of an area where its dots may fall.

A region is the area itself, cut down to the part inside buildings when the buildings have room
for its people. One building vintage is used for every period, so buildings also anchor dots in
place when block lines move between censuses.
"""

import gzip
from pathlib import Path

import numpy as np
import shapely

from .fetch import ROOT, buildings_dir
from .states import State

CACHE = ROOT / "data" / "cache" / "buildings"
M2_PER_DEG2_AT_EQUATOR = 111_320.0 ** 2
MIN_BUILDING_M2_PER_UNIT = 5.0


def load_buildings(st: State) -> np.ndarray:
    """Every footprint in the state's building tiles, as shapely polygons (cached as WKB)."""
    cache = CACHE / f"{st.fips}.npy"
    if cache.exists():
        return shapely.from_wkb(np.load(cache, allow_pickle=True))
    files = sorted(buildings_dir(st).glob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(f"no building tiles in {buildings_dir(st)}; run `dotmap fetch`")
    parts = []
    for p in files:
        with gzip.open(p, "rt") as fh:
            parts.append(shapely.from_geojson(np.array(fh.readlines(), dtype=object)))
    geoms = np.concatenate(parts)
    geoms = geoms[~shapely.is_empty(geoms) & shapely.is_valid(geoms)]
    CACHE.mkdir(parents=True, exist_ok=True)
    part = cache.with_suffix(".part.npy")
    np.save(part, shapely.to_wkb(geoms), allow_pickle=True)
    part.replace(cache)
    return geoms


def area_m2(geom) -> float:
    """Approximate area in square metres for a small geometry in degrees."""
    lat = (geom.bounds[1] + geom.bounds[3]) / 2
    return geom.area * M2_PER_DEG2_AT_EQUATOR * np.cos(np.radians(lat))


class Buildings:
    def __init__(self, geoms: np.ndarray):
        self.geoms = geoms
        self.tree = shapely.STRtree(geoms)

    def region_for(self, area, units: int):
        """The area, or its part inside buildings when that part has room for `units` units.

        Returns (region, used_buildings).
        """
        local = self.geoms[self.tree.query(area, predicate="intersects")]
        if len(local):
            inside = shapely.intersection(area, shapely.union_all(local))
            if not inside.is_empty and area_m2(inside) >= MIN_BUILDING_M2_PER_UNIT * units:
                return inside, True
        return area, False


class NoBuildings:
    """Stand-in that always places in the whole area."""

    def region_for(self, area, units: int):
        return area, False
