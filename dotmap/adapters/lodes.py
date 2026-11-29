"""LEHD LODES workplace area characteristics (WAC) to count-table rows: jobs by sector group.

LODES8 reports every year on 2020 census blocks. The 20 NAICS sector columns (CNS01-CNS20)
sum to all jobs (C000), so grouping them keeps categories mutually exclusive and exhaustive.
"""

import csv
import gzip

import numpy as np

from ..counts import Counts
from ..fetch import fetch_lodes_wac, fetch_tabblock, lodes_wac_file
from ..states import State
from . import pl94171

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
CATEGORIES = list(GROUPS)


def fetch(st: State, year: str) -> None:
    fetch_lodes_wac(st, year)
    fetch_tabblock(st, "2020")


def read(st: State, year: str) -> Counts:
    geo_ids, rows = [], []
    with gzip.open(lodes_wac_file(st, year), "rt") as fh:
        for r in csv.DictReader(fh):
            cells = [sum(int(r[c]) for c in cols) for cols in GROUPS.values()]
            if sum(cells) != int(r["C000"]):
                raise ValueError(f"{year} block {r['w_geocode']}: sectors sum to {sum(cells)}, C000 is {r['C000']}")
            geo_ids.append(r["w_geocode"])
            rows.append(cells)
    return Counts("jobs_by_sector", "job", year, "tabblock2020", "LODES8:WAC:S000:JT00",
                  CATEGORIES, geo_ids, np.array(rows, dtype=np.int64))


def geometry(st: State, year: str) -> dict:
    return pl94171.geometry(st, "2020")
