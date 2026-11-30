"""PL 94-171 redistricting files (2000, 2010, 2020) to count tables for the race layer.

Table P2 splits the population into Hispanic or Latino, and not Hispanic by single race or
two or more races. These eight groups are mutually exclusive and sum to the total, so each
person becomes one dot. Block records are summary level 750 in all three years.

When the Census site refuses a 2000 counts file (its filter has rejected Nebraska's with an
error page), the same table P2 is read from the Census Data API instead, county by county, into
a CSV beside it. It needs a free API key in data/census-api-key.
"""

import csv
import io
import json
import urllib.request
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass

from .. import tiger
from ..counts import Counts
from ..data import CENSUS, RAW, ROOT, NotAnArchive, download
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
        try:
            download(f"{CENSUS}/{YEARS[year].folder}/{st.path_name}/{p.name}", p)
        except NotAnArchive:
            if year not in API or p != _file(st, year, YEARS[year].seg1_file):
                raise
            print(f"{p.name} was refused; reading table P2 from the Census Data API instead", flush=True)
            _fetch_from_api(st, year)
    tiger.fetch_blocks(st, year)


# The Census Data API's dataset for each year that has a fallback, and P2's cells by segment column.
API = {"2000": "https://api.census.gov/data/2000/dec/pl"}
API_KEY = ROOT / "data" / "census-api-key"


def _api_var(column: int) -> str:
    return f"PL002{column - P2_TOTAL + 1:03d}"  # segment column 76 is P2's first cell, PL002001


def _api_file(st: State, year: str):
    return RAW / "pl94171" / year / f"{st.abbr.lower()}-p2-api.csv"


def _geoid(state: str, county: str, tract: str, block: str) -> str:
    """The 15-digit block GEOID. The API drops a tract's suffix when it is 00 (0301 for 030100)."""
    if len(tract) == 4:
        tract += "00"
    if (len(state), len(county), len(tract), len(block)) != (2, 3, 6, 4):
        raise ValueError(f"unexpected block code from the API: {state} {county} {tract} {block}")
    return state + county + tract + block


def _fetch_from_api(st: State, year: str) -> None:
    """Table P2 for every block, county by county, into a CSV of GEOID and P2 cells."""
    if not API_KEY.exists():
        raise FileNotFoundError(f"the Census Data API needs a key in {API_KEY} (free: https://api.census.gov/data/key_signup.html)")
    key = API_KEY.read_text().strip()
    names = [_api_var(c) for c in [P2_TOTAL, *FIELDS.values()]]
    counties = sorted({gid[2:5] for gid in _block_logrecs(st, year).values()})
    out = _api_file(st, year)
    part = out.with_name(out.name + ".part")
    with open(part, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["GEOID", *names])
        for county in counties:
            url = (f"{API[year]}?get={','.join(names)}&for=block:*&in=state:{st.fips}"
                   f"&in=county:{county}&in=tract:*&key={key}")
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dotmap-fetch"}), timeout=300) as r:
                body = r.read()
            try:
                header, *rows = json.loads(body)
            except ValueError:
                raise OSError(f"the Census Data API refused county {county}: {body[:120]!r}; check the key") from None
            at = {n: header.index(n) for n in [*names, "state", "county", "tract", "block"]}
            for row in rows:
                w.writerow([_geoid(row[at["state"]], row[at["county"]], row[at["tract"]], row[at["block"]]),
                            *(row[at[n]] for n in names)])
    part.replace(out)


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
    if not _file(st, year, y.seg1_file).exists() and _api_file(st, year).exists():
        return _read_api(layer, st, year)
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


def _read_api(layer, st: State, year: str) -> Counts:
    """The same counts as read(), from the API's CSV; the blocks must match the geo file's."""
    want = set(_block_logrecs(st, year).values())
    total, cols = _api_var(P2_TOTAL), [_api_var(FIELDS[c]) for c in layer.category_ids]
    geo_ids, rows = [], []
    with open(_api_file(st, year), newline="") as f:
        for r in csv.DictReader(f):
            cells = [int(r[c]) for c in cols]
            if sum(cells) != int(r[total]):
                raise ValueError(f"{year} block {r['GEOID']}: P2 categories sum to {sum(cells)}, total is {r[total]}")
            geo_ids.append(r["GEOID"])
            rows.append(cells)
    if set(geo_ids) != want or len(geo_ids) != len(want):
        raise ValueError(f"{year}: the API gave {len(geo_ids)} blocks, the geo file has {len(want)}; they must match")
    return Counts.from_rows(layer, year, f"tabblock{year}", "PL94-171:P2 (Census Data API)", geo_ids, rows)


def geometry(st: State, year: str) -> dict:
    return tiger.blocks(st, year)
