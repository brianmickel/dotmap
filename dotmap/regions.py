"""Placement regions: the part of an area where its dots may fall.

A region is the area itself, cut down to the part inside buildings when the buildings have room
for its units. One building vintage (Microsoft's Global ML Building Footprints) is used for
every period, so buildings also anchor dots in place when block lines move between censuses.
"""

import csv
import gzip
import hashlib

import numpy as np
import shapely

from .data import CACHE, RAW, download
from .mercator import quadkeys_for_bounds
from .states import State

INDEX_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
QUADKEY_ZOOM = 9  # the footprints are published in zoom-9 quadkey tiles
M2_PER_DEG2_AT_EQUATOR = 111_320.0 ** 2
MIN_BUILDING_M2_PER_UNIT = 5.0


def buildings_dir(st: State):
    return RAW / "buildings" / st.fips


def fetch_buildings(st: State, bounds: tuple[float, float, float, float]) -> list:
    index = download(INDEX_URL, RAW / "buildings" / "dataset-links.csv")
    keys = quadkeys_for_bounds(bounds, QUADKEY_ZOOM)
    with open(index) as fh:
        rows = [r for r in csv.DictReader(fh) if r["Location"] == "UnitedStates" and r["QuadKey"] in keys]
    return [download(r["Url"], buildings_dir(st) / f"{r['QuadKey']}.csv.gz")
            for r in sorted(rows, key=lambda r: r["QuadKey"])]


def load_buildings(st: State) -> np.ndarray:
    """Every footprint in the state's building tiles, as shapely polygons.

    Cached as WKB under a name that hashes the tile files' names and sizes, so a fetch that adds or
    replaces a tile makes a new cache instead of reusing one built from fewer tiles.
    """
    files = sorted(buildings_dir(st).glob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(f"no building tiles in {buildings_dir(st)}; run `dotmap fetch`")
    tiles = hashlib.sha256("\n".join(f"{p.name} {p.stat().st_size}" for p in files).encode()).hexdigest()[:12]
    cache = CACHE / "buildings" / f"{st.fips}-{tiles}.npy"
    if cache.exists():
        return shapely.from_wkb(np.load(cache, allow_pickle=True))
    parts = []
    for p in files:
        with gzip.open(p, "rt") as fh:
            parts.append(shapely.from_geojson(np.array(fh.readlines(), dtype=object)))
    geoms = np.concatenate(parts)
    geoms = geoms[~shapely.is_empty(geoms) & shapely.is_valid(geoms)]
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_suffix(".part.npy")
    np.save(part, shapely.to_wkb(geoms), allow_pickle=True)
    part.replace(cache)  # atomic, so a concurrent reader never sees half a cache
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
        """(region, in_buildings): the area's part inside buildings when it has room for `units` units, else the area."""
        local = self.geoms[self.tree.query(area, predicate="intersects")]
        if len(local):
            inside = shapely.intersection(area, shapely.union_all(local))
            if not inside.is_empty and area_m2(inside) >= MIN_BUILDING_M2_PER_UNIT * units:
                return inside, True
        return area, False


class NoBuildings:
    """Stand-in for `--no-buildings`: always places in the whole area."""

    def region_for(self, area, units: int):
        return area, False
