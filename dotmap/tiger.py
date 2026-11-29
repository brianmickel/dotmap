"""TIGER/Line geometry: census blocks, block groups, and the 2010-2020 block relationship file."""

import pyogrio
import shapely

from .data import CENSUS, RAW, download
from .states import State

# Census year -> (file name, download folder, GEOID column) for that year's blocks.
BLOCKS = {
    "2000": ("tl_2010_{fips}_tabblock00.zip", "TIGER2010/TABBLOCK/2000", "BLKIDFP00"),
    "2010": ("tl_2010_{fips}_tabblock10.zip", "TIGER2010/TABBLOCK/2010", "GEOID10"),
    "2020": ("tl_2020_{fips}_tabblock20.zip", "TIGER2020/TABBLOCK20", "GEOID20"),
}


def block_file(st: State, year: str):
    name, _, _ = BLOCKS[year]
    return RAW / "tiger" / "tabblock" / year / name.format(fips=st.fips)


def fetch_blocks(st: State, year: str):
    p = block_file(st, year)
    return download(f"{CENSUS}/geo/tiger/{BLOCKS[year][1]}/{p.name}", p)


def blocks(st: State, year: str) -> dict:
    """Block GEOID -> polygon, in longitude and latitude."""
    return _read(block_file(st, year), BLOCKS[year][2])


def blockgroup_file(st: State, year: str):
    return RAW / "tiger" / "bg" / year / f"tl_{year}_{st.fips}_bg.zip"


def fetch_blockgroups(st: State, year: str):
    p = blockgroup_file(st, year)
    return download(f"{CENSUS}/geo/tiger/TIGER{year}/BG/{p.name}", p)


def blockgroups(st: State, year: str) -> dict:
    """Block group GEOID -> polygon."""
    return _read(blockgroup_file(st, year), "GEOID")


def relationship_file(st: State):
    return RAW / "tiger" / "rel" / "t10t20" / f"TAB2010_TAB2020_ST{st.fips}.zip"


def fetch_relationship(st: State):
    p = relationship_file(st)
    return download(f"{CENSUS}/geo/docs/maps-data/data/rel2020/t10t20/{p.name}", p)


def state_bounds(st: State) -> tuple[float, float, float, float]:
    """The state's extent, from its 2020 block file."""
    info = pyogrio.read_info(f"/vsizip/{fetch_blocks(st, '2020')}")
    return tuple(float(v) for v in info["total_bounds"])


def _read(path, id_column: str) -> dict:
    _, _, wkb, fields = pyogrio.raw.read(f"/vsizip/{path}", columns=[id_column])
    return dict(zip(fields[0], shapely.from_wkb(wkb)))
