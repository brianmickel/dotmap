"""PL 94-171 redistricting files (2000, 2010, 2020) to count tables for the race layer.

Table P2 splits the population into Hispanic or Latino, and not Hispanic by single race or
two or more races. These eight groups are mutually exclusive and sum to the total, so each
person becomes one dot. Block records are summary level 750 in all three years.
"""

import io
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass

from .. import tiger
from ..counts import Counts
from ..data import CENSUS, RAW, download
from ..states import State

# Segment 1 holds five header fields, then P1 (71 cells), then P2 (73 cells), in every year.
P2_TOTAL = 76
FIELDS = {"hispanic": 77, "white": 80, "black": 81, "aian": 82, "asian": 83, "nhpi": 84, "other": 85, "two_plus": 86}
BLOCK_SUMLEV = "750"


@dataclass(frozen=True)
class Year:
    """Everything that differs between the three years' file layouts."""

    folder: str                   # download folder under www2.census.gov
    geo_file: str                 # zip holding the geographic header; {a} is the state's postal abbreviation
    geo_member: str               # suffix of the geographic header inside its zip
    seg1_file: str                # zip holding segment 1 (P1 and P2)
    seg1_member: str
    delimiter: str                # segment 1's field separator
    geo_slices: dict | None       # fixed-width spans (0-based, end-exclusive); None when pipe-delimited


YEARS = {
    "2000": Year("census_2000/datasets/redistricting_file--pl_94-171", "{a}geo.upl.zip", "geo.upl",
                 "{a}00001.upl.zip", "00001.upl", ",",
                 dict(sumlev=(8, 11), logrecno=(18, 25), state=(29, 31), county=(31, 34), tract=(55, 61), block=(62, 66))),
    "2010": Year("census_2010/01-Redistricting_File--PL_94-171", "{a}2010.pl.zip", "geo2010.pl",
                 "{a}2010.pl.zip", "000012010.pl", ",",
                 dict(sumlev=(8, 11), logrecno=(18, 25), state=(27, 29), county=(29, 32), tract=(54, 60), block=(61, 65))),
    "2020": Year("programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171", "{a}2020.pl.zip", "geo2020.pl",
                 "{a}2020.pl.zip", "000012020.pl", "|", None),
}


def _file(st: State, year: str, name: str):
    return RAW / "pl94171" / year / name.format(a=st.abbr.lower())


def source_files(st: State, year: str) -> list:
    """The year's PL 94-171 zips: one in 2010 and 2020, two in 2000."""
    y = YEARS[year]
    return [_file(st, year, name) for name in dict.fromkeys([y.geo_file, y.seg1_file])]


def fetch(st: State, year: str) -> None:
    for p in source_files(st, year):
        download(f"{CENSUS}/{YEARS[year].folder}/{st.path_name}/{p.name}", p)
    tiger.fetch_blocks(st, year)


def available(st: State, year: str) -> bool:
    return True  # every state, every year


@contextmanager
def _member(zip_path, suffix: str):
    """The one text member of a zip whose name ends with suffix, closed with the zip on exit."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(suffix)]
        if len(names) != 1:
            raise ValueError(f"{zip_path}: expected one member ending {suffix}, found {names}")
        with z.open(names[0]) as raw:
            yield io.TextIOWrapper(raw, encoding="latin-1")


def _block_logrecs(st: State, year: str) -> dict[str, str]:
    """LOGRECNO -> 15-digit block GEOID for every block record."""
    y = YEARS[year]
    out = {}
    with _member(_file(st, year, y.geo_file), y.geo_member) as lines:
        for line in lines:
            if y.geo_slices is None:  # 2020: pipe-delimited
                f = line.split("|")
                if f[2] == BLOCK_SUMLEV:
                    out[f[7]] = f[9]
                continue
            cut = lambda k: line[slice(*y.geo_slices[k])]
            if cut("sumlev") == BLOCK_SUMLEV:
                out[cut("logrecno")] = cut("state") + cut("county") + cut("tract") + cut("block")
    if not out:
        raise ValueError(f"{year}: no block records for state {st.fips} in {_file(st, year, y.geo_file).name}")
    return out


def read(layer, st: State, year: str) -> Counts:
    y = YEARS[year]
    blocks = _block_logrecs(st, year)
    cols = [FIELDS[c] for c in layer.category_ids]
    geo_ids, rows = [], []
    with _member(_file(st, year, y.seg1_file), y.seg1_member) as lines:
        for line in lines:
            f = line.rstrip("\r\n").split(y.delimiter)
            gid = blocks.get(f[4])
            if gid is None:
                continue
            cells = [int(f[i]) for i in cols]
            if sum(cells) != int(f[P2_TOTAL]):
                raise ValueError(f"{year} block {gid}: P2 categories sum to {sum(cells)}, total is {f[P2_TOTAL]}")
            geo_ids.append(gid)
            rows.append(cells)
    if len(geo_ids) != len(blocks):
        raise ValueError(f"{year}: {len(blocks)} block records in the geo file, {len(geo_ids)} matched in segment 1")
    return Counts.from_rows(layer, year, f"tabblock{year}", "PL94-171:P2", geo_ids, rows)


def geometry(st: State, year: str) -> dict:
    return tiger.blocks(st, year)
