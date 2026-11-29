"""ACS 5-year household income (table B19001) by block group, to count-table rows.

The table-based summary files are national, pipe-delimited and need no API key. B19001 splits
households into 16 income bands that sum to the total; they are grouped into five ordered
bands, few enough for a single-hue ramp whose steps stay distinguishable. Estimates carry 90% margins of error; a grouped band's margin is the root sum of squares
of its parts, the Census Bureau's approximation.
"""

import csv

import numpy as np
import pyogrio
import shapely

from ..counts import Counts
from ..fetch import acs_table_file, blockgroup_file, fetch_acs_table, fetch_blockgroups
from ..states import State

TABLE = "B19001"
GROUPS = {
    "under_25k": [2, 3, 4, 5],
    "25k_50k": [6, 7, 8, 9, 10],
    "50k_100k": [11, 12, 13],
    "100k_200k": [14, 15, 16],
    "200k_plus": [17],
}
CATEGORIES = list(GROUPS)
BLOCK_GROUP = "1500000US"


def fetch(st: State, vintage: str) -> None:
    fetch_acs_table(vintage, TABLE)
    fetch_blockgroups(st, vintage)


def read(st: State, vintage: str) -> Counts:
    prefix = BLOCK_GROUP + st.fips
    geo_ids, est, moe = [], [], []
    with open(acs_table_file(vintage, TABLE), newline="") as fh:
        rows = csv.reader(fh, delimiter="|")
        head = next(rows)
        ix = {h: i for i, h in enumerate(head)}
        for r in rows:
            if not r[0].startswith(prefix):
                continue
            cells_e = [sum(int(r[ix[f"{TABLE}_E{n:03d}"]]) for n in g) for g in GROUPS.values()]
            cells_m = [round(sum(int(r[ix[f"{TABLE}_M{n:03d}"]]) ** 2 for n in g) ** 0.5) for g in GROUPS.values()]
            total = int(r[ix[f"{TABLE}_E001"]])
            if sum(cells_e) != total:
                raise ValueError(f"{vintage} {r[0]}: bands sum to {sum(cells_e)}, total is {total}")
            geo_ids.append(r[0][len(BLOCK_GROUP):])
            est.append(cells_e)
            moe.append(cells_m)
    if not geo_ids:
        raise ValueError(f"no block groups for state {st.fips} in {acs_table_file(vintage, TABLE).name}")
    return Counts("household_income", "household", vintage, f"bg{vintage}", f"ACS5:{vintage}:{TABLE}",
                  CATEGORIES, geo_ids, np.array(est, dtype=np.int64), np.array(moe, dtype=np.int64))


def geometry(st: State, vintage: str) -> dict:
    _, _, wkb, fields = pyogrio.raw.read(f"/vsizip/{blockgroup_file(st, vintage)}", columns=["GEOID"])
    return dict(zip(fields[0], shapely.from_wkb(wkb)))
