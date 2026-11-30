"""LEHD LODES workplace area characteristics (WAC) to count tables: jobs by sector group.

LODES8 reports every year on 2020 census blocks. The 20 NAICS sector columns (CNS01-CNS20)
sum to all jobs (C000), so grouping them keeps categories mutually exclusive and exhaustive.
"""

import csv
import gzip

from .. import tiger
from ..counts import Counts
from ..data import RAW, NotPublished, download
from ..states import State

URL = "https://lehd.ces.census.gov/data/lodes/LODES8"
GROUPS = {
    "goods": ["CNS01", "CNS02", "CNS03", "CNS04", "CNS05"],
    "trade_transport": ["CNS06", "CNS07", "CNS08"],
    "office": ["CNS09", "CNS10", "CNS11", "CNS12", "CNS13", "CNS14"],
    "education": ["CNS15"],
    "health": ["CNS16"],
    "leisure": ["CNS17", "CNS18"],
    "other_services": ["CNS19"],
    "public_admin": ["CNS20"],
}


def wac_file(st: State, year: str):
    a = st.abbr.lower()
    return RAW / "lodes" / "LODES8" / a / "wac" / f"{a}_wac_S000_JT00_{year}.csv.gz"


def _not_published(st: State, year: str):
    """A marker left by fetch: LODES has no file for this state and year (some states skip years)."""
    return wac_file(st, year).with_suffix(".not-published")


def fetch(st: State, year: str) -> None:
    p = wac_file(st, year)
    try:
        download(f"{URL}/{st.abbr.lower()}/wac/{p.name}", p)
    except NotPublished:
        _not_published(st, year).parent.mkdir(parents=True, exist_ok=True)
        _not_published(st, year).touch()
        print(f"LODES publishes no {year} file for {st.abbr}; that year is left out", flush=True)
    tiger.fetch_blocks(st, "2020")


def available(st: State, year: str) -> bool:
    return not _not_published(st, year).exists()


def read(layer, st: State, year: str) -> Counts:
    groups = [GROUPS[c] for c in layer.category_ids]
    geo_ids, rows = [], []
    path = wac_file(st, year)
    with gzip.open(path, "rt") as fh:
        for r in csv.DictReader(fh):
            cells = [sum(int(r[c]) for c in cols) for cols in groups]
            if sum(cells) != int(r["C000"]):
                raise ValueError(f"{year} block {r['w_geocode']}: sectors sum to {sum(cells)}, C000 is {r['C000']}")
            geo_ids.append(r["w_geocode"])
            rows.append(cells)
    if not geo_ids:
        raise ValueError(f"no blocks in {path.name}")
    return Counts.from_rows(layer, year, "tabblock2020", "LODES8:WAC:S000:JT00", geo_ids, rows)


def geometry(st: State, year: str) -> dict:
    return tiger.blocks(st, "2020")
