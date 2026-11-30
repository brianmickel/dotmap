import sys
import types

import numpy as np
import shapely

from dotmap.counts import Counts
from dotmap.dots import PeriodDots, merge, place_layer
from dotmap.registry import Category, Layer
from dotmap.states import state


def pd(period, keys, cats):
    keys = np.array(keys, np.uint64)
    return PeriodDots(period, keys * 1e-6, keys * 2e-6, np.array(cats, np.int16), keys,
                      np.zeros(keys.size, np.int32), ["b1"], 0)


def test_merge_sets_one_bit_per_period_and_keeps_each_dot_once():
    t = merge([pd("2010", [1, 2, 3], [0, 0, 1]), pd("2020", [2, 3, 4], [0, 1, 1])]).to_pydict()
    assert dict(zip(t["key"], t["m"])) == {1: 1, 2: 3, 3: 3, 4: 2}


def test_merge_keeps_each_dots_position_and_category():
    t = merge([pd("2010", [1, 2, 3], [0, 0, 1]), pd("2020", [2, 3, 4], [0, 1, 1])]).to_pydict()
    assert {k: (x, y, c) for k, x, y, c in zip(t["key"], t["x"], t["y"], t["c"])} == \
        {k: (k * 1e-6, k * 2e-6, c) for k, c in ((1, 0), (2, 0), (3, 1), (4, 1))}


def _fake_layer(monkeypatch, geoms):
    mod = types.ModuleType("dotmap.adapters._fake")
    mod.geometry = lambda st, period: geoms
    monkeypatch.setitem(sys.modules, "dotmap.adapters._fake", mod)
    return Layer(id="_fake", title="Fake", menu_order=9, unit="person", unit_plural="people", adapter="_fake",
                 periods=("2010", "2020"), geography="block",
                 categories=(Category("a", "A", "#000000"), Category("b", "B", "#ffffff")))


def test_place_layer_places_every_unit_in_every_county_and_skips_suppressed(monkeypatch):
    # Two counties, and one suppressed cell (-1) that must place no dots.
    geoms = {"44001000100001": shapely.box(-71.30, 41.70, -71.29, 41.71),
             "44003000100001": shapely.box(-71.50, 41.70, -71.49, 41.71)}
    layer = _fake_layer(monkeypatch, geoms)
    ids = list(geoms)
    c10 = Counts("_fake", "person", "2010", "v", "s", ["a", "b"], ids, np.array([[30, 5], [12, -1]]))
    c20 = Counts("_fake", "person", "2020", "v", "s", ["a", "b"], ids, np.array([[35, 5], [10, 2]]))
    p10, p20 = place_layer(state("44"), layer, [c10, c20], use_buildings=False)
    assert p10.x.size == c10.total and p20.x.size == c20.total
    assert np.bincount(p10.geo, minlength=2).tolist() == [35, 12]
    t = merge([p10, p20]).to_pydict()
    assert sum(m == 3 for m in t["m"]) >= 10 + 5 + 30  # growth keeps the earlier dots
