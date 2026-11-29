"""Download raw source files into data/raw, once.

Every path a later stage reads is defined here, so adapters never build URLs or paths themselves.
Downloads are idempotent: a file that exists with a non-zero size is kept; a partial download
is written to a .part file and renamed only when complete.
"""

import csv
import math
import shutil
import urllib.request
from pathlib import Path

from .states import State

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CENSUS = "https://www2.census.gov"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "dotmap-fetch"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(part, "wb") as out:
        shutil.copyfileobj(resp, out)
    part.rename(dest)
    return dest


# ---- PL 94-171 redistricting files -------------------------------------------------------------

def pl94171_files(st: State, year: str) -> dict[str, Path]:
    d = RAW / "pl94171" / year
    a = st.abbr.lower()
    if year == "2000":
        return {"geo": d / f"{a}geo.upl.zip", "seg1": d / f"{a}00001.upl.zip"}
    if year in ("2010", "2020"):
        return {"zip": d / f"{a}{year}.pl.zip"}
    raise ValueError(f"no PL 94-171 layout for {year}")


def fetch_pl94171(st: State, year: str) -> dict[str, Path]:
    files = pl94171_files(st, year)
    base = {
        "2000": f"{CENSUS}/census_2000/datasets/redistricting_file--pl_94-171/{st.path_name}",
        "2010": f"{CENSUS}/census_2010/01-Redistricting_File--PL_94-171/{st.path_name}",
        "2020": f"{CENSUS}/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/{st.path_name}",
    }[year]
    for p in files.values():
        download(f"{base}/{p.name}", p)
    return files


# ---- TIGER/Line geometry ---------------------------------------------------------------------

def tabblock_file(st: State, year: str) -> Path:
    name = {"2000": f"tl_2010_{st.fips}_tabblock00.zip",
            "2010": f"tl_2010_{st.fips}_tabblock10.zip",
            "2020": f"tl_2020_{st.fips}_tabblock20.zip"}[year]
    return RAW / "tiger" / "tabblock" / year / name


def fetch_tabblock(st: State, year: str) -> Path:
    p = tabblock_file(st, year)
    url = {"2000": f"{CENSUS}/geo/tiger/TIGER2010/TABBLOCK/2000/{p.name}",
           "2010": f"{CENSUS}/geo/tiger/TIGER2010/TABBLOCK/2010/{p.name}",
           "2020": f"{CENSUS}/geo/tiger/TIGER2020/TABBLOCK20/{p.name}"}[year]
    return download(url, p)


def state_bounds(st: State) -> tuple[float, float, float, float]:
    """The state's extent, from its 2020 block file."""
    import pyogrio

    info = pyogrio.read_info(f"/vsizip/{fetch_tabblock(st, '2020')}")
    return tuple(float(v) for v in info["total_bounds"])


def relationship_file(st: State) -> Path:
    return RAW / "tiger" / "rel" / "t10t20" / f"TAB2010_TAB2020_ST{st.fips}.zip"


def fetch_relationship(st: State) -> Path:
    p = relationship_file(st)
    return download(f"{CENSUS}/geo/docs/maps-data/data/rel2020/t10t20/{p.name}", p)


def blockgroup_file(st: State, year: str) -> Path:
    return RAW / "tiger" / "bg" / year / f"tl_{year}_{st.fips}_bg.zip"


def fetch_blockgroups(st: State, year: str) -> Path:
    p = blockgroup_file(st, year)
    return download(f"{CENSUS}/geo/tiger/TIGER{year}/BG/{p.name}", p)


# ---- Building footprints (Microsoft Global ML Building Footprints) -------------------------------

BUILDINGS_INDEX = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"


def quadkey(tx: int, ty: int, z: int) -> str:
    key = ""
    for i in range(z, 0, -1):
        m = 1 << (i - 1)
        key += str((1 if tx & m else 0) + (2 if ty & m else 0))
    return key


def tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    s = math.sin(math.radians(lat))
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n)


def quadkeys_for_bounds(bounds: tuple[float, float, float, float], z: int = 9) -> set[str]:
    minx, miny, maxx, maxy = bounds
    x0, y0 = tile_xy(minx, maxy, z)
    x1, y1 = tile_xy(maxx, miny, z)
    return {quadkey(x, y, z) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


def buildings_dir(st: State) -> Path:
    return RAW / "buildings" / st.fips


def fetch_buildings(st: State, bounds: tuple[float, float, float, float]) -> list[Path]:
    index = download(BUILDINGS_INDEX, RAW / "buildings" / "dataset-links.csv")
    keys = quadkeys_for_bounds(bounds)
    rows = [r for r in csv.DictReader(open(index)) if r["Location"] == "UnitedStates" and r["QuadKey"] in keys]
    out = []
    for r in sorted(rows, key=lambda r: r["QuadKey"]):
        out.append(download(r["Url"], buildings_dir(st) / f"{r['QuadKey']}.csv.gz"))
    return out


# ---- LEHD LODES (version 8, on 2020 blocks) ----------------------------------------------------

LODES = "https://lehd.ces.census.gov/data/lodes/LODES8"


def lodes_wac_file(st: State, year: str) -> Path:
    return RAW / "lodes" / "LODES8" / st.abbr.lower() / "wac" / f"{st.abbr.lower()}_wac_S000_JT00_{year}.csv.gz"


def fetch_lodes_wac(st: State, year: str) -> Path:
    p = lodes_wac_file(st, year)
    return download(f"{LODES}/{st.abbr.lower()}/wac/{p.name}", p)


# ---- ACS 5-year table-based summary files (national, one file per table) -------------------------


def acs_table_file(vintage: str, table: str) -> Path:
    return RAW / "acs" / vintage / f"acsdt5y{vintage}-{table.lower()}.dat"


def fetch_acs_table(vintage: str, table: str) -> Path:
    p = acs_table_file(vintage, table)
    return download(f"{CENSUS}/programs-surveys/acs/summary_file/{vintage}/table-based-SF/data/5YRData/{p.name}", p)
