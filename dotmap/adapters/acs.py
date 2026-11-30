"""ACS 5-year household income (table B19001) by block group, to count tables.

The table-based summary files are national, pipe-delimited and need no API key. B19001 splits
households into 16 income bands that sum to the total; they are grouped into five ordered
bands, few enough for a single-hue ramp whose steps stay distinguishable. Estimates carry 90%
margins of error; a grouped band's margin is the root sum of squares of its parts, the Census
Bureau's approximation.
"""

import csv

from .. import tiger
from ..counts import SUPPRESSED, Counts
from ..data import CENSUS, RAW, download
from ..states import State

TABLE = "B19001"
GROUPS = {
    "under_25k": [2, 3, 4, 5],
    "25k_50k": [6, 7, 8, 9, 10],
    "50k_100k": [11, 12, 13],
    "100k_200k": [14, 15, 16],
    "200k_plus": [17],
}
BLOCK_GROUP = "1500000US"


def table_file(vintage: str):
    return RAW / "acs" / vintage / f"acsdt5y{vintage}-{TABLE.lower()}.dat"


def fetch(st: State, vintage: str) -> None:
    p = table_file(vintage)
    download(f"{CENSUS}/programs-surveys/acs/summary_file/{vintage}/table-based-SF/data/5YRData/{p.name}", p)
    tiger.fetch_blockgroups(st, vintage)


def available(st: State, vintage: str) -> bool:
    return True  # the summary files are national


def read(layer, st: State, vintage: str) -> Counts:
    groups = [GROUPS[c] for c in layer.category_ids]
    prefix = BLOCK_GROUP + st.fips
    geo_ids, est, moe = [], [], []
    with open(table_file(vintage), newline="") as fh:
        rows = csv.reader(fh, delimiter="|")
        ix = {h: i for i, h in enumerate(next(rows))}
        col = lambda kind, n: ix[f"{TABLE}_{kind}{n:03d}"]
        for r in rows:
            if not r[0].startswith(prefix):
                continue
            cells_e = [sum(int(r[col("E", n)]) for n in g) for g in groups]
            # A negative margin is a Census Bureau annotation code (such as -555555), not a margin;
            # a band containing one has no computable margin, so it is stored as suppressed.
            margins = [[int(r[col("M", n)]) for n in g] for g in groups]
            cells_m = [round(sum(m * m for m in ms) ** 0.5) if min(ms) >= 0 else SUPPRESSED for ms in margins]
            total = int(r[col("E", 1)])
            if sum(cells_e) != total:
                raise ValueError(f"{vintage} {r[0]}: bands sum to {sum(cells_e)}, total is {total}")
            geo_ids.append(r[0][len(BLOCK_GROUP):])
            est.append(cells_e)
            moe.append(cells_m)
    if not geo_ids:
        raise ValueError(f"no block groups for state {st.fips} in {table_file(vintage).name}")
    return Counts.from_rows(layer, vintage, f"bg{vintage}", f"ACS5:{vintage}:{TABLE}", geo_ids, est, moe)


def geometry(st: State, vintage: str) -> dict:
    return tiger.blockgroups(st, vintage)
