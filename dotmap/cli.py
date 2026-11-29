"""Command line: `dotmap fetch` and `dotmap build`.

  dotmap fetch --state 44 race_ethnicity [layer ...]
  dotmap build --state 44 race_ethnicity [layer ...] [--no-buildings] [--workers N]
"""

import argparse
import sys

from . import registry
from .build import adapter, build_layer
from .fetch import fetch_buildings, fetch_relationship, state_bounds
from .states import state


def fetch(st, layers):
    for layer in layers:
        reg = registry.load(layer)
        ad = adapter(reg)
        for period in reg["periods"]:
            print(f"fetch {layer} {period}", flush=True)
            ad.fetch(st, period)
    fetch_relationship(st)
    print("fetch building footprints", flush=True)
    fetch_buildings(st, state_bounds(st))


def main(argv=None):
    p = argparse.ArgumentParser(prog="dotmap")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "build"):
        s = sub.add_parser(name)
        s.add_argument("--state", required=True, help="two-digit FIPS code, such as 44")
        s.add_argument("layers", nargs="+")
        if name == "build":
            s.add_argument("--no-buildings", action="store_true", help="place in whole areas, ignoring footprints")
            s.add_argument("--workers", type=int, default=1, help="processes for placement and tiling (default 1)")
    a = p.parse_args(argv)
    st = state(a.state)
    if a.cmd == "fetch":
        fetch(st, a.layers)
    else:
        for layer in a.layers:
            build_layer(st, layer, use_buildings=not a.no_buildings, workers=a.workers,
                        log=lambda m: print(m, flush=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
