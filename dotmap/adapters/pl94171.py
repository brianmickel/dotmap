"""PL 94-171 redistricting files (2000, 2010, 2020) to count-table rows for the race layer.

Table P2 splits the population into Hispanic or Latino, and not Hispanic by single race or
two or more races. These eight groups are mutually exclusive and sum to the total, so each
person becomes one dot. Block records are summary level 750 in all three years.
"""

import io
import zipfile

import numpy as np
import pyogrio
import shapely

from ..counts import Counts
from ..fetch import fetch_pl94171, fetch_tabblock, pl94171_files, tabblock_file
from ..states import State

CATEGORIES = ["hispanic", "white", "black", "aian", "asian", "nhpi", "other", "two_plus"]

# Segment 1 holds five header fields, then P1 (71 cells), then P2 (73 cells), in every year.
P2_TOTAL = 76
P2_FIELDS = [77, 80, 81, 82, 83, 84, 85, 86]

# Fixed-width geographic header slices (0-based, end-exclusive), from each year's technical documentation.
GEO_2000 = dict(sumlev=(8, 11), logrecno=(18, 25), state=(29, 31), county=(31, 34), tract=(55, 61), block=(62, 66))
GEO_2010 = dict(sumlev=(8, 11), logrecno=(18, 25), state=(27, 29), county=(29, 32), tract=(54, 60), block=(61, 65))
BLOCK_SUMLEV = "750"


def _cut(line: str, span: tuple[int, int]) -> str:
    return line[span[0]:span[1]]


def _read_text(zip_path, member_suffix: str) -> io.TextIOWrapper:
    z = zipfile.ZipFile(zip_path)
    names = [n for n in z.namelist() if n.lower().endswith(member_suffix)]
    if len(names) != 1:
        raise ValueError(f"{zip_path}: expected one member ending {member_suffix}, found {names}")
    return io.TextIOWrapper(z.open(names[0]), encoding="latin-1")


def _block_logrecs(st: State, year: str) -> dict[str, str]:
    """LOGRECNO -> 15-digit block GEOID for every block record."""
    files = pl94171_files(st, year)
    out = {}
    if year == "2020":
        for line in _read_text(files["zip"], "geo2020.pl"):
            f = line.split("|")
            if f[2] == BLOCK_SUMLEV:
                out[f[7]] = f[9]
        return out
    layout, src = (GEO_2000, (files["geo"], "geo.upl")) if year == "2000" else (GEO_2010, (files["zip"], "geo2010.pl"))
    for line in _read_text(*src):
        if _cut(line, layout["sumlev"]) == BLOCK_SUMLEV:
            gid = "".join(_cut(line, layout[k]) for k in ("state", "county", "tract", "block"))
            out[_cut(line, layout["logrecno"])] = gid
    return out


def _segment1_rows(st: State, year: str):
    files = pl94171_files(st, year)
    if year == "2020":
        return (line.rstrip("\r\n").split("|") for line in _read_text(files["zip"], "000012020.pl"))
    if year == "2010":
        return (line.rstrip("\r\n").split(",") for line in _read_text(files["zip"], "000012010.pl"))
    return (line.rstrip("\r\n").split(",") for line in _read_text(files["seg1"], "00001.upl"))


def read(st: State, year: str) -> Counts:
    blocks = _block_logrecs(st, year)
    geo_ids, rows = [], []
    for f in _segment1_rows(st, year):
        gid = blocks.get(f[4])
        if gid is None:
            continue
        cells = [int(f[i]) for i in P2_FIELDS]
        if sum(cells) != int(f[P2_TOTAL]):
            raise ValueError(f"{year} block {gid}: P2 categories sum to {sum(cells)}, total is {f[P2_TOTAL]}")
        geo_ids.append(gid)
        rows.append(cells)
    if len(geo_ids) != len(blocks):
        raise ValueError(f"{year}: {len(blocks)} block records in the geo file, {len(geo_ids)} matched in segment 1")
    matrix = np.array(rows, dtype=np.int64)
    return Counts("race_ethnicity", "person", year, f"tabblock{year}", "PL94-171:P2",
                  CATEGORIES, geo_ids, matrix)


GEOID_FIELD = {"2000": "BLKIDFP00", "2010": "GEOID10", "2020": "GEOID20"}


def fetch(st: State, year: str) -> None:
    fetch_pl94171(st, year)
    fetch_tabblock(st, year)


def geometry(st: State, year: str) -> dict:
    """Block GEOID -> polygon, in longitude and latitude."""
    path = f"/vsizip/{tabblock_file(st, year)}"
    _, _, wkb, fields = pyogrio.raw.read(path, columns=[GEOID_FIELD[year]])
    return dict(zip(fields[0], shapely.from_wkb(wkb)))
