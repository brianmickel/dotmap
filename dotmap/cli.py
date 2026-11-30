"""Command line: `dotmap fetch`, `dotmap build` and `dotmap national`.

  dotmap fetch --state RI race_ethnicity [layer ...]
  dotmap build --state 44 race_ethnicity [layer ...] [--no-buildings] [--workers N] [--place-only]
  dotmap national race_ethnicity [layer ...] [--workers N]    (after every state is placed)

Arguments are checked before any work starts, so a typo never costs a build.
"""

import argparse
import sys

from . import registry, tiger
from .build import build_layer, build_national, place_state
from .regions import fetch_buildings
from .states import state


def _state(code: str):
    try:
        return state(code)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _workers(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def fetch(st, layer_ids):
    for layer_id in layer_ids:
        layer = registry.load(layer_id)
        for period in layer.periods:
            print(f"fetch {layer.id} {period}", flush=True)
            layer.source.fetch(st, period)
    tiger.fetch_relationship(st)
    print("fetch building footprints", flush=True)
    fetch_buildings(st)


def main(argv=None):
    p = argparse.ArgumentParser(prog="dotmap")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "build", "national"):
        s = sub.add_parser(name)
        if name != "national":
            s.add_argument("--state", required=True, type=_state, help="FIPS code (44) or postal code (RI)")
        s.add_argument("layers", nargs="+", choices=registry.known(), metavar="LAYER",
                       help=f"one or more of: {', '.join(registry.known())}")
        if name != "fetch":
            s.add_argument("--workers", type=_workers, default=1, help="processes for placement and tiling (default 1)")
        if name == "build":
            s.add_argument("--no-buildings", action="store_true", help="place in whole areas, ignoring footprints")
            s.add_argument("--place-only", action="store_true",
                           help="place the dots for `dotmap national` without tiling the state")
    a = p.parse_args(argv)
    layers = list(dict.fromkeys(a.layers))  # each layer once, in the order given
    log = lambda m: print(m, flush=True)
    if a.cmd == "fetch":
        fetch(a.state, layers)
    elif a.cmd == "national":
        for layer_id in layers:
            build_national(layer_id, workers=a.workers, log=log)
    else:
        step = place_state if a.place_only else build_layer
        for layer_id in layers:
            step(a.state, layer_id, use_buildings=not a.no_buildings, workers=a.workers, log=log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
