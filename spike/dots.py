"""Generate stable census dots for Rhode Island, 2010 and 2020.

Every candidate dot location comes from one fixed random field that does not
depend on the year or the block boundaries. Space is cut into fixed cells; each
(cell, category) pair yields an endless stream of candidate points in rank
order, built from a counter-based hash. A block with N people of a category
takes the N lowest-ranked candidates inside its polygon (and inside a building,
when the block has buildings). The same location therefore wins in every year
where the people are still there: bottom-k coordinated sampling with permanent
random numbers.

Usage: uv run python dots.py [--naive]
  --naive         reseed per year, the usual approach, for comparison
  --no-buildings  place in the whole block, ignoring building footprints
"""

import csv
import gzip
import json
import sys
import time
from pathlib import Path

import numpy as np
import pyogrio
import shapely

RAW = Path(__file__).parent / "data" / "raw"
OUT = Path(__file__).parent / "data" / "out"
CELL = 0.001  # degrees; about 110 m by 83 m in Rhode Island
PER_CHUNK = 32  # candidates per cell per chunk
SEED = 0x5EED

CATEGORIES = ["hispanic", "white", "black", "aian", "asian", "nhpi", "other", "two_plus"]
# P2 offsets in segment 1: five header fields, then P1 (71), then P2 (73).
P2_COLS = {"hispanic": 77, "white": 80, "black": 81, "aian": 82, "asian": 83,
           "nhpi": 84, "other": 85, "two_plus": 86}
P2_TOTAL = 76

M1, M2, M3 = np.uint64(0x9E3779B97F4A7C15), np.uint64(0xBF58476D1CE4E5B9), np.uint64(0x94D049BB133111EB)


def mix(x):
    """splitmix64 finaliser, vectorised over uint64 arrays."""
    with np.errstate(over="ignore"):
        x = (x + M1).astype(np.uint64)
        x = (x ^ (x >> np.uint64(30))) * M2
        x = (x ^ (x >> np.uint64(27))) * M3
        return x ^ (x >> np.uint64(31))


def unit(h):
    return (h >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def candidates(ci, cj, cat, chunk, seed):
    """Candidates for cells (ci, cj) at one chunk: x, y, rank, and a stable 64-bit key."""
    n = ci.size * PER_CHUNK
    ci = np.repeat(ci.astype(np.int64), PER_CHUNK)
    cj = np.repeat(cj.astype(np.int64), PER_CHUNK)
    k = np.tile(np.arange(PER_CHUNK, dtype=np.int64), n // PER_CHUNK)
    with np.errstate(over="ignore"):
        key = mix(mix(mix(mix(np.uint64(seed) ^ ci.astype(np.uint64)) ^ cj.astype(np.uint64))
                      ^ np.uint64(cat * 1_000_003 + chunk)) ^ k.astype(np.uint64))
    hx, hy, hr = mix(key ^ np.uint64(1)), mix(key ^ np.uint64(2)), mix(key ^ np.uint64(3))
    x = (ci + unit(hx)) * CELL
    y = (cj + unit(hy)) * CELL
    rank = chunk + unit(hr)
    return x, y, rank, key


def read_counts(year):
    """Block GEOID -> category counts from the PL 94-171 files."""
    d = RAW / f"ri{year}.pl"
    geo = {}
    if year == 2020:
        for line in open(d / "rigeo2020.pl", encoding="latin-1"):
            f = line.split("|")
            if f[2] == "750":
                geo[f[7]] = f[9]
        rows = (line.rstrip("\n").split("|") for line in open(d / "ri000012020.pl", encoding="latin-1"))
    else:
        for line in open(d / "rigeo2010.pl", encoding="latin-1"):
            if line[8:11] == "750":
                geo[line[18:25]] = line[27:29] + line[29:32] + line[54:60] + line[61:65]
        rows = (line.rstrip("\n").split(",") for line in open(d / "ri000012010.pl", encoding="latin-1"))
    counts = {}
    for f in rows:
        gid = geo.get(f[4])
        if gid:
            c = np.array([int(f[P2_COLS[k]]) for k in CATEGORIES], dtype=np.int64)
            assert c.sum() == int(f[P2_TOTAL]), gid
            counts[gid] = c
    return counts


def read_blocks(year):
    suffix = "20" if year == 2020 else "10"
    path = RAW / f"tl_{year}_44_tabblock{suffix}" / f"tl_{year}_44_tabblock{suffix}.shp"
    _, _, geometry, fields = pyogrio.raw.read(path, columns=[f"GEOID{suffix}"])
    return dict(zip(fields[0], shapely.from_wkb(geometry)))


def read_buildings():
    cache = OUT / "buildings.wkb.npy"
    if cache.exists():
        return shapely.from_wkb(np.load(cache, allow_pickle=True))
    geoms = []
    for p in sorted((RAW / "buildings").glob("part*.csv.gz")):
        with gzip.open(p, "rt") as fh:
            for line in fh:
                g = json.loads(line)["geometry"]
                c = g["coordinates"][0]
                lon0 = c[0][0]
                lat0 = c[0][1]
                if -71.95 < lon0 < -71.05 and 41.1 < lat0 < 42.05:
                    geoms.append(shapely.Polygon(c))
    geoms = np.array(geoms, dtype=object)
    np.save(cache, shapely.to_wkb(geoms), allow_pickle=True)
    return geoms


M2_PER_DEG2 = 111_320.0 ** 2 * np.cos(np.radians(41.7))
MIN_BUILDING_M2_PER_PERSON = 5.0
NO_BUILDINGS = "--no-buildings" in sys.argv


def region_for(poly, people, bldg_tree, bldg_geoms):
    """The block, or the part of it inside buildings when that part has room for its people."""
    if NO_BUILDINGS:
        return poly, False
    local = bldg_geoms[bldg_tree.query(poly, predicate="intersects")]
    if len(local):
        inside = shapely.intersection(poly, shapely.union_all(local))
        if inside.area * M2_PER_DEG2 >= MIN_BUILDING_M2_PER_PERSON * people:
            return inside, True
    return poly, False


def place(region, need, cat, seed):
    """The `need` lowest-ranked candidates of category `cat` that fall inside `region`."""
    minx, miny, maxx, maxy = region.bounds
    i0, i1 = int(np.floor(minx / CELL)), int(np.floor(maxx / CELL))
    j0, j1 = int(np.floor(miny / CELL)), int(np.floor(maxy / CELL))
    ci, cj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
    ci, cj = ci.ravel(), cj.ravel()
    shapely.prepare(region)
    kept_x, kept_y, kept_r, kept_k = [], [], [], []
    have, chunk = 0, 0
    while have < need:
        x, y, r, k = candidates(ci, cj, cat, chunk, seed)
        inside = shapely.contains_xy(region, x, y)
        kept_x.append(x[inside]); kept_y.append(y[inside]); kept_r.append(r[inside]); kept_k.append(k[inside])
        have += int(inside.sum())
        chunk += 1
        if chunk > 100_000:
            raise RuntimeError("region never filled")
    x, y, r, k = map(np.concatenate, (kept_x, kept_y, kept_r, kept_k))
    order = np.argsort(r)[:need]
    return x[order], y[order], k[order], chunk


def run(year, seed, bldg_tree, bldg_geoms):
    counts = read_counts(year)
    blocks = read_blocks(year)
    xs, ys, cats, keys = [], [], [], []
    chunks, masked_blocks = 0, 0
    for gid, c in counts.items():
        if c.sum() == 0:
            continue
        region, masked = region_for(blocks[gid], int(c.sum()), bldg_tree, bldg_geoms)
        masked_blocks += masked
        for ci, n in enumerate(c):
            if n == 0:
                continue
            x, y, k, ch = place(region, int(n), ci, seed)
            xs.append(x); ys.append(y); keys.append(k)
            cats.append(np.full(x.size, ci, np.int8))
            chunks += ch
    total = sum(int(c.sum()) for c in counts.values())
    out = {k: np.concatenate(v) for k, v in dict(x=xs, y=ys, cat=cats, key=keys).items()}
    assert out["x"].size == total, (out["x"].size, total)
    print(f"  {year}: blocks placed within buildings: {masked_blocks:,}")
    return out, total, len(counts)


def main():
    naive = "--naive" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    t = time.time()
    bldg = read_buildings()
    tree = shapely.STRtree(bldg)
    print(f"buildings: {len(bldg):,} in {time.time() - t:.0f}s")
    res = {}
    for year in (2010, 2020):
        t = time.time()
        seed = SEED + (year if naive else 0)
        d, total, nblocks = run(year, seed, tree, bldg)
        res[year] = d
        print(f"{year}: {total:,} people, {nblocks:,} blocks, {time.time() - t:.0f}s")
    def spots(d):  # same place and same group, to the nearest centimetre or so
        return zip(np.round(d["x"], 7).tolist(), np.round(d["y"], 7).tolist(), d["cat"].tolist())
    k10 = set(spots(res[2010]))
    k20 = list(spots(res[2020]))
    same = sum(1 for kc in k20 if kc in k10)
    # Upper bound: people who could stay put, given the counts, on a fixed 0.005-degree grid.
    def grid_counts(d):
        g = {}
        gx = np.floor(d["x"] / 0.005).astype(np.int64)
        gy = np.floor(d["y"] / 0.005).astype(np.int64)
        for a, b, c in zip(gx.tolist(), gy.tolist(), d["cat"].tolist()):
            g[(a, b, c)] = g.get((a, b, c), 0) + 1
        return g
    g10, g20 = grid_counts(res[2010]), grid_counts(res[2020])
    bound = sum(min(v, g10.get(k, 0)) for k, v in g20.items())
    tag = ("naive" if naive else "stable") + ("-nobuildings" if NO_BUILDINGS else "")
    stats = dict(mode=tag, people_2010=int(res[2010]["x"].size), people_2020=len(k20),
                 same_position_2020=same, share_same=same / len(k20),
                 grid_bound=bound, share_of_bound=same / bound)
    print(json.dumps(stats, indent=1))
    (OUT / f"stats-{tag}.json").write_text(json.dumps(stats, indent=1))
    if naive or NO_BUILDINGS:
        return
    # One feature per distinct dot, with a bit mask of the years it appears in.
    union = {}
    for bit, year in ((1, 2010), (2, 2020)):
        d = res[year]
        for x, y, c, k in zip(d["x"].tolist(), d["y"].tolist(), d["cat"].tolist(), d["key"].tolist()):
            e = union.get((k, c))
            if e:
                e[3] |= bit
            else:
                union[(k, c)] = [x, y, c, bit]
    with open(OUT / "dots-union.geojsonseq", "w") as fh:
        for x, y, c, m in union.values():
            fh.write('{"type":"Feature","properties":{"c":%d,"m":%d},"geometry":{"type":"Point","coordinates":[%.6f,%.6f]}}\n' % (c, m, x, y))
    with open(OUT / "dots-per-year.geojsonseq", "w") as fh:
        for year in (2010, 2020):
            d = res[year]
            for x, y, c in zip(d["x"].tolist(), d["y"].tolist(), d["cat"].tolist()):
                fh.write('{"type":"Feature","properties":{"c":%d,"y":%d},"geometry":{"type":"Point","coordinates":[%.6f,%.6f]}}\n' % (c, year, x, y))
    print(f"union features: {len(union):,}")


if __name__ == "__main__":
    main()
