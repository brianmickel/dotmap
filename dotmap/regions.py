"""Placement regions: the part of an area where its dots may fall.

A region is the area itself, cut down to the part inside buildings when the buildings have room
for its units. One building vintage (Microsoft's Global ML Building Footprints) is used for
every period, so buildings also anchor dots in place when block lines move between censuses.
"""

import csv
import gzip
import hashlib

import numpy as np
import pyarrow as pa
import shapely

from . import tiger
from .data import CACHE, RAW, download
from .mercator import quadkeys_for_bounds
from .states import State

INDEX_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
QUADKEY_ZOOM = 9  # the footprints are published in zoom-9 quadkey tiles
M2_PER_DEG2_AT_EQUATOR = 111_320.0 ** 2
MIN_BUILDING_M2_PER_UNIT = 5.0


def buildings_dir(st: State):
    return RAW / "buildings" / st.fips


def _tiles(st: State, bounds: tuple[float, float, float, float]) -> list[dict]:
    """The footprint index's rows for the zoom-9 tiles covering the state's extent."""
    index = download(INDEX_URL, RAW / "buildings" / "dataset-links.csv")
    keys = quadkeys_for_bounds(bounds, QUADKEY_ZOOM)
    with open(index, newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["Location"] == "UnitedStates" and r["QuadKey"] in keys]
    return sorted(rows, key=lambda r: r["QuadKey"])


def _tile_file(st: State, row: dict):
    return buildings_dir(st) / f"{row['QuadKey']}.csv.gz"


def fetch_buildings(st: State, bounds: tuple[float, float, float, float]) -> list:
    return [download(r["Url"], _tile_file(st, r)) for r in _tiles(st, bounds)]


def load_buildings(st: State) -> np.ndarray:
    """Every footprint in the tiles covering the state, as shapely polygons.

    Only the state's own tiles are read, so tiles left in the folder by other fetches are ignored.
    Cached under a name that hashes the tiles' names and sizes, so a fetch that adds or replaces a
    tile makes a new cache instead of reusing one built from fewer tiles. The cache is an Arrow file
    of WKB, which loads without unpickling.
    """
    files = [_tile_file(st, r) for r in _tiles(st, tiger.state_bounds(st))]
    if missing := [p for p in files if not p.exists()]:
        raise FileNotFoundError(f"{len(missing)} building tiles missing, such as {missing[0]}; "
                                f"run `dotmap fetch --state {st.fips} <layer>`")
    tiles = hashlib.sha256("\n".join(f"{p.name} {p.stat().st_size}" for p in files).encode()).hexdigest()[:12]
    cache = CACHE / "buildings" / f"{st.fips}-{tiles}.arrow"
    if cache.exists():
        with pa.memory_map(str(cache)) as source:
            return shapely.from_wkb(pa.ipc.open_file(source).read_all().column("wkb").to_numpy(zero_copy_only=False))
    parts = []
    for p in files:
        with gzip.open(p, "rt") as fh:
            parts.append(shapely.from_geojson(np.array(fh.readlines(), dtype=object)))
    geoms = np.concatenate(parts)
    geoms = geoms[~shapely.is_empty(geoms) & shapely.is_valid(geoms)]
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_name(cache.name + ".part")
    table = pa.table({"wkb": pa.array(shapely.to_wkb(geoms), pa.binary())})
    with pa.OSFile(str(part), "wb") as sink, pa.ipc.new_file(sink, table.schema) as writer:
        writer.write_table(table)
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
        self._inside = {}  # area -> (its part inside buildings, that part's m2); the same in every period

    def _inside_of(self, area):
        hit = self._inside.get(area)
        if hit is None:
            local = self.geoms[self.tree.query(area, predicate="intersects")]
            inside = shapely.intersection(area, shapely.union_all(local)) if len(local) else shapely.Polygon()
            hit = self._inside[area] = (inside, 0.0 if inside.is_empty else area_m2(inside))
        return hit

    def region_for(self, area, units: int):
        """(region, in_buildings): the area's part inside buildings when it has room for `units` units, else the area."""
        inside, m2 = self._inside_of(area)
        return (inside, True) if m2 >= MIN_BUILDING_M2_PER_UNIT * units else (area, False)


class NoBuildings:
    """Stand-in for `--no-buildings`: always places in the whole area."""

    def region_for(self, area, units: int):
        return area, False
