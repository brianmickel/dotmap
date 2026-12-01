"""Acceptance gate for the Rhode Island build.

Checks the built artifacts against facts read independently of the pipeline:
published totals, raw source files, tile limits, and a real browser render.

Usage: uv run python scripts/acceptance.py [--only NAME]...
  NAME is one of: tests, race_ethnicity, jobs_by_sector, household_income, viewer
Exit 0 when every selected check passes; 1 otherwise. Prints PASS or FAIL per check.

It imports nothing from the pipeline: the facts it checks against are read here, independently.
"""

import argparse
import csv
import gzip
import json
import math
import subprocess
import sys
from pathlib import Path

# The state checked, and where in it the browser looks: central Providence.
FIPS, ABBR, VIEW = "44", "ri", "13/41.824/-71.413"
ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "data" / "build" / FIPS
RAW = ROOT / "data" / "raw"

# Published Rhode Island totals (Census Bureau, P1/P2 total population).
RACE_TOTALS = {"2000": 1_048_319, "2010": 1_052_567, "2020": 1_097_379}
# Published resident population of the 50 states and DC (Census Bureau, P1 total population).
US_TOTALS = {"2000": 281_421_906, "2010": 308_745_538, "2020": 331_449_281}
STABILITY_FLOOR = 0.70
EXACT_CEILING_FLOOR = 0.99  # in unchanged blocks, placement keeps 99.93% of what could stay (design.md)
MAX_TILE_BYTES = 500_000  # a tile a browser can fetch and draw quickly; the build's dot caps aim below it
MIN_DELTA_E = 20.0  # CIEDE2000 between any two race colours


class Fail(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Fail(msg)


def load_manifest(layer):
    p = BUILD / layer / "manifest.json"
    need(p.exists(), f"missing {p.relative_to(ROOT)}")
    m = json.loads(p.read_text())
    archive = BUILD / layer / m["tiles"]["archive"]
    need(archive.exists(), f"missing {archive.relative_to(ROOT)}, which the manifest names")
    return m


def largest_tile(layer, archive, full_zoom):
    """The largest tile at any zoom; also checks that full-detail tiles exist."""
    from pmtiles.reader import MmapSource, Reader, all_tiles

    biggest, at_full = 0, 0
    with open(BUILD / layer / archive, "rb") as f:
        r = Reader(MmapSource(f))
        for (z, _, _), data in all_tiles(r.get_bytes):
            biggest = max(biggest, len(data))
            at_full += z == full_zoom
    need(at_full > 0, f"{layer}: no tiles at the full-detail zoom {full_zoom}")
    return biggest


def check_layer_common(layer, expected_totals):
    m = load_manifest(layer)
    periods = [p["id"] for p in m["periods"]]
    need(periods == list(expected_totals), f"{layer}: periods {periods}, want {list(expected_totals)}")
    for p in m["periods"]:
        want = expected_totals[p["id"]]
        need(p["count_total"] == want, f"{layer} {p['id']}: count table total {p['count_total']:,}, source says {want:,}")
        need(p["dots"] == want, f"{layer} {p['id']}: {p['dots']:,} dots for {want:,} units")
    big = largest_tile(layer, m["tiles"]["archive"], m["tiles"]["maxzoom"])
    need(big < MAX_TILE_BYTES, f"{layer}: largest tile is {big:,} bytes, over {MAX_TILE_BYTES:,}")
    return m


def check_race():
    m = check_layer_common("race_ethnicity", RACE_TOTALS)
    s = m["stability"]["2010->2020"]
    need((s["share_same"] or 0) >= STABILITY_FLOOR, f"stability 2010->2020 is {s['share_same']}, floor {STABILITY_FLOOR}")
    need("unchanged_blocks" in s and "changed_blocks" in s, "stability lacks the changed/unchanged block split")
    exact = s["unchanged_blocks"]["share_of_exact_ceiling"]
    need((exact or 0) >= EXACT_CEILING_FLOOR,
         f"in unchanged blocks, placement keeps {exact} of the exact ceiling, floor {EXACT_CEILING_FLOOR}")
    return f"stability 2010->2020 {s['share_same']:.3f}; {exact:.4f} of the exact ceiling in unchanged blocks"


def lodes_totals():
    """Sum C000 (all jobs) straight from the raw LODES WAC files."""
    out = {}
    for p in sorted((RAW / "lodes").rglob(f"{ABBR}_wac_S000_JT00_*.csv.gz")):
        year = p.name.split("_")[-1][:4]
        with gzip.open(p, "rt") as fh:
            out[year] = sum(int(r["C000"]) for r in csv.DictReader(fh))
    need(out, "no raw LODES files under data/raw/lodes")
    return out


def check_jobs():
    m = load_manifest("jobs_by_sector")
    raw = lodes_totals()
    want = {p["id"]: raw[p["id"]] for p in m["periods"] if p["id"] in raw}
    need(len(want) >= 2, f"jobs: need two periods with raw files, have {sorted(want)}")
    check_layer_common("jobs_by_sector", want)
    return f"periods {sorted(want)}"


def acs_totals():
    """Sum B19001_E001 (households) over Rhode Island block groups from the raw summary files."""
    out = {}
    for p in sorted((RAW / "acs").rglob("*b19001*.dat")):
        vintage = p.parent.name
        total = 0
        with open(p, newline="") as fh:
            rows = csv.reader(fh, delimiter="|")
            head = next(rows)
            gi, ei = head.index("GEO_ID"), head.index("B19001_E001")
            for r in rows:
                if r[gi].startswith(f"1500000US{FIPS}"):
                    total += int(r[ei])
        out[vintage] = total
    need(out, "no raw ACS B19001 files under data/raw/acs")
    return out


def check_income():
    m = load_manifest("household_income")
    raw = acs_totals()
    want = {p["id"]: raw[p["id"]] for p in m["periods"] if p["id"] in raw}
    need(len(want) >= 2, f"income: need two vintages with raw files, have {sorted(want)}")
    check_layer_common("household_income", want)
    need(m.get("moe_recorded") is True, "income manifest does not record margins of error")
    return f"vintages {sorted(want)}"


def srgb_to_lab(hexcol):
    rgb = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    x = (0.4124 * lin[0] + 0.3576 * lin[1] + 0.1805 * lin[2]) / 0.95047
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    z = (0.0193 * lin[0] + 0.1192 * lin[1] + 0.9505 * lin[2]) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def ciede2000(c1, c2):
    L1, a1, b1 = srgb_to_lab(c1)
    L2, a2, b2 = srgb_to_lab(c2)
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p, a2p = a1 * (1 + G), a2 * (1 + G)
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h = lambda a, b: math.degrees(math.atan2(b, a)) % 360
    h1p, h2p = h(a1p, b1), h(a2p, b2)
    dL, dC = L2 - L1, C2p - C1p
    dh = 0 if C1p * C2p == 0 else (h2p - h1p if abs(h2p - h1p) <= 180 else h2p - h1p - 360 if h2p > h1p else h2p - h1p + 360)
    dH = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2))
    Lb, Cbp = (L1 + L2) / 2, (C1p + C2p) / 2
    if C1p * C2p == 0:
        hb = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hb = (h1p + h2p) / 2
    else:
        hb = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    T = (1 - 0.17 * math.cos(math.radians(hb - 30)) + 0.24 * math.cos(math.radians(2 * hb))
         + 0.32 * math.cos(math.radians(3 * hb + 6)) - 0.20 * math.cos(math.radians(4 * hb - 63)))
    SL = 1 + 0.015 * (Lb - 50) ** 2 / math.sqrt(20 + (Lb - 50) ** 2)
    SC, SH = 1 + 0.045 * Cbp, 1 + 0.015 * Cbp * T
    RT = -2 * math.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7)) * math.sin(math.radians(60 * math.exp(-(((hb - 275) / 25) ** 2))))
    return math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH))


# Rendered dots, and those whose period mask has the shown period's bit (the ones not faded out).
PRESENT_EXPR = (
    '(() => { const d = window.dotmap, b = 2 ** d.bit;'
    ' const q = f => window.map.queryRenderedFeatures(f ? {layers: ["dots"], filter: f} : {layers: ["dots"]}).length;'
    ' return {layer: d.layer, period: d.period,'
    ' rendered: q(), present: q(["==", ["%", ["floor", ["/", ["get", "m"], b]], 2], 1])}; })()'
)


def check_viewer():
    from browser import chrome, open_viewer, served

    m = load_manifest("race_ethnicity")
    cols = [c["color"] for c in m["categories"]]
    worst = min((ciede2000(a, b), a, b) for i, a in enumerate(cols) for b in cols[i + 1:])
    need(worst[0] >= MIN_DELTA_E, f"race colours {worst[1]} and {worst[2]} differ by only {worst[0]:.1f} (CIEDE2000)")
    layers = sorted(p.name for p in BUILD.iterdir() if (p / "manifest.json").exists())
    periods = {l: [p["id"] for p in load_manifest(l)["periods"]] for l in layers}
    shots = ROOT / "data" / "acceptance"
    shots.mkdir(parents=True, exist_ok=True)
    results = []
    with served(FIPS) as base, chrome() as browser:
        for layer in layers:
            for t in ("0", "1"):
                page, errors = open_viewer(browser, f"{base}/?area={FIPS}&layer={layer}&t={t}#{VIEW}")
                val = page.evaluate(PRESENT_EXPR)
                page.screenshot(path=str(shots / f"{layer}-t{t}.png"))
                page.close()
                need(not errors, f"viewer {layer} t={t}: page errors {[e[:100] for e in errors]}")
                need(val["layer"] == layer, f"viewer {layer} t={t}: viewer reports layer {val['layer']}")
                want = periods[layer][0 if t == "0" else -1]
                need(val["period"] == want, f"viewer {layer} t={t}: shows period {val['period']}, want {want}")
                # Dots present in the shown period are the ones the fade leaves opaque.
                need(val["present"] > 0, f"viewer {layer} t={t}: no dots of {want} rendered ({val})")
                # Rendered also counts faded dots, so some must be absent from the shown period.
                need(val["present"] < val["rendered"],
                     f"viewer {layer} t={t}: all {val['rendered']} rendered dots are in {want}; no period is faded")
                results.append(f"{layer}@{want}={val['present']}/{val['rendered']}")
    return f"min CIEDE2000 {worst[0]:.1f}; " + ", ".join(results)


def check_tests():
    r = subprocess.run(["uv", "run", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True)
    tail = (r.stdout.strip().splitlines() or ["no output"])[-1]
    need(r.returncode == 0, f"pytest: {tail}")
    need("passed" in tail, f"pytest ran no tests: {tail}")
    need("skipped" not in tail, f"pytest skipped tests that need downloaded data; run `make fetch`: {tail}")
    return tail


def check_national():
    p = ROOT / "data" / "build" / "us" / "race_ethnicity" / "manifest.json"
    need(p.exists(), "no national race build; run `uv run python scripts/national.py race_ethnicity`")
    m = json.loads(p.read_text())
    need(m["build"].get("states") == 51, f"the national build has {m['build'].get('states')} states and DC, not 51")
    for period in m["periods"]:
        want = US_TOTALS[period["id"]]
        need(period["count_total"] == want, f"national {period['id']}: count total {period['count_total']:,}, published {want:,}")
        need(period["dots"] == want, f"national {period['id']}: {period['dots']:,} dots for {want:,} people")
    big = max(z["largest"] for z in m["tiles"]["per_zoom"].values())
    need(big < MAX_TILE_BYTES, f"national: largest tile is {big:,} bytes, over {MAX_TILE_BYTES:,}")
    return f"{m['distinct_dots']:,} distinct dots; totals match for {', '.join(p['id'] for p in m['periods'])}; largest tile {big:,} bytes"


CHECKS = {"tests": check_tests, "race_ethnicity": check_race, "jobs_by_sector": check_jobs,
          "household_income": check_income, "viewer": check_viewer}
OPTIONAL = {"national": check_national}  # run only when named with --only


def main(argv):
    p = argparse.ArgumentParser(description="Acceptance gate for the Rhode Island build (and, by name, the national one).")
    p.add_argument("--only", action="append", choices=[*CHECKS, *OPTIONAL], default=[],
                   help="run only this check (repeatable); national runs only when named")
    only = p.parse_args(argv).only
    failed = False
    for name, fn in {**CHECKS, **OPTIONAL}.items():
        if (only and name not in only) or (not only and name in OPTIONAL):
            continue
        try:
            print(f"PASS {name}: {fn()}")
        except Fail as e:
            failed = True
            print(f"FAIL {name}: {e}")
        except Exception as e:  # a crash in a check is a failure of that check, reported with its type
            failed = True
            print(f"FAIL {name}: {type(e).__name__}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
