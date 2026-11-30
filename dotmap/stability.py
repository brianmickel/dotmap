"""How many dots keep their place from one period to the next.

share_same: the share of the later period's dots that sit at a position (and category) the
earlier period also used. ceiling: the most that could, given the counts, measured on a grid
of GRID degrees as the smaller of the two periods' counts per square and category; it
overstates the true maximum, because it ignores moves between areas within a square.
For 2010 to 2020 blocks, the share is also split by whether the block is unchanged between
the two censuses, according to the Census Bureau's block relationship file.
"""

import io
import zipfile

import numpy as np

from .tiger import relationship_file

GRID = 0.005


def _grid_counts(x, y, cat):
    """(grid column, grid row, category) -> dots."""
    cells = np.stack([np.floor(x / GRID).astype(np.int64), np.floor(y / GRID).astype(np.int64), cat.astype(np.int64)])
    u, n = np.unique(cells, axis=1, return_counts=True)
    return dict(zip(map(tuple, u.T.tolist()), n.tolist()))


def unchanged_2020_blocks(st) -> dict[str, str]:
    """2020 block -> 2010 block, for blocks that match one to one with identical land area.

    Most such blocks were renumbered between the censuses, so the pair, not the GEOID, links them.
    """
    with zipfile.ZipFile(relationship_file(st)) as z:
        text = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8-sig")
        head = next(text).rstrip("\n").split("|")
        ix = {h: i for i, h in enumerate(head)}
        links, n10, n20 = [], {}, {}
        for line in text:
            f = line.rstrip("\n").split("|")
            if f[ix["STATE_2020"]] != st.fips:
                continue
            g10 = f[ix["STATE_2010"]] + f[ix["COUNTY_2010"]] + f[ix["TRACT_2010"]] + f[ix["BLK_2010"]]
            g20 = f[ix["STATE_2020"]] + f[ix["COUNTY_2020"]] + f[ix["TRACT_2020"]] + f[ix["BLK_2020"]]
            same_land = f[ix["AREALAND_INT"]] == f[ix["AREALAND_2010"]] == f[ix["AREALAND_2020"]]
            links.append((g10, g20, same_land))
            n10[g10] = n10.get(g10, 0) + 1
            n20[g20] = n20.get(g20, 0) + 1
    return {g20: g10 for g10, g20, same in links if same and n10[g10] == 1 and n20[g20] == 1}


def _area_cat_counts(d) -> dict:
    """(area id, category) -> dots, from one period's placed dots."""
    u, n = np.unique(np.stack([d.geo.astype(np.int64), d.cat.astype(np.int64)]), axis=1, return_counts=True)
    return {(d.geo_ids[g], c): int(k) for (g, c), k in zip(u.T.tolist(), n.tolist())}


def _share(part: float, whole: float) -> float | None:
    """part / whole to 4 places; None when whole is zero, since 0.0 would read as "nothing kept"."""
    return round(float(part) / whole, 4) if whole else None


def pair(a, b, unchanged: dict[str, str] | None = None) -> dict:
    """How many of the later period's dots (b) sit where an earlier dot (a) of the same group sat."""
    earlier = np.isin(b.key, a.key)
    ga, gb = _grid_counts(a.x, a.y, a.cat), _grid_counts(b.x, b.y, b.cat)
    ceiling = sum(min(n, ga.get(k, 0)) for k, n in gb.items())
    out = {"dots_later": int(b.key.size), "same_position": int(earlier.sum()),
           "share_same": _share(earlier.sum(), b.key.size),
           "ceiling": int(ceiling), "share_of_ceiling": _share(earlier.sum(), ceiling)}
    if unchanged is not None:
        area_unchanged = np.array([g in unchanged for g in b.geo_ids], bool)  # per area, then per dot
        in_unchanged = area_unchanged[b.geo]
        for name, sel in (("unchanged_blocks", in_unchanged), ("changed_blocks", ~in_unchanged)):
            out[name] = {"dots": int(sel.sum()), "share_same": _share(earlier[sel].sum(), sel.sum())}
        # In an unchanged block, at most min(earlier, later) dots per category can stay put.
        ca, cb = _area_cat_counts(a), _area_cat_counts(b)
        cap = sum(min(n, ca.get((unchanged[g20], c), 0)) for (g20, c), n in cb.items() if g20 in unchanged)
        u = out["unchanged_blocks"]
        u["exact_ceiling"] = _share(cap, u["dots"])
        u["share_of_exact_ceiling"] = _share(earlier[in_unchanged].sum(), cap)
    return out


def report(st, layer, periods: list) -> dict:
    res = {}
    for a, b in zip(periods, periods[1:]):
        unchanged = None
        # The one relationship file in use: decennial blocks, 2010 to 2020.
        if layer.geography == "block" and (a.period, b.period) == ("2010", "2020"):
            unchanged = unchanged_2020_blocks(st)
        res[f"{a.period}->{b.period}"] = pair(a, b, unchanged)
    return res
