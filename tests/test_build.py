import numpy as np

from dotmap.dots import PeriodDots, merge
from dotmap.stability import pair


def pd(period, keys, cats, geos, geo_ids):
    keys = np.array(keys, np.uint64)
    return PeriodDots(period, keys.astype(float) * 1e-6, keys.astype(float) * 1e-6,
                      np.array(cats, np.int16), keys, np.array(geos, np.int32), geo_ids, 0)


def test_merge_sets_one_bit_per_period_and_keeps_each_dot_once():
    a = pd("2010", [1, 2, 3], [0, 0, 1], [0, 0, 0], ["b1"])
    b = pd("2020", [2, 3, 4], [0, 1, 1], [0, 0, 0], ["b1"])
    t = merge([a, b]).to_pydict()
    masks = dict(zip(t["key"], t["m"]))
    assert masks == {1: 1, 2: 3, 3: 3, 4: 2}


def test_pair_counts_same_positions_and_exact_ceiling_on_renumbered_blocks():
    a = pd("2010", [1, 2, 3, 9], [0, 0, 0, 1], [0, 0, 0, 1], ["old1", "old2"])
    b = pd("2020", [2, 3, 5], [0, 0, 0], [0, 0, 0], ["new1"])
    r = pair(a, b, unchanged={"new1": "old1"})
    assert r["same_position"] == 2 and r["dots_later"] == 3
    u = r["unchanged_blocks"]
    assert u["dots"] == 3 and u["exact_ceiling"] == 1.0  # min(3 earlier, 3 later) of category 0
    assert u["share_of_exact_ceiling"] == round(2 / 3, 4)


def test_full_zoom_rises_when_a_zoom_14_tile_would_overflow():
    import numpy as np
    from dotmap import tiles

    rng = np.random.default_rng(1)
    # 200,000 dots inside one zoom-14 tile around Providence: zoom 14 overflows, zoom 15 holds them.
    x = -71.41 + rng.random(200_000) * 0.02
    y = 41.82 + rng.random(200_000) * 0.015
    assert tiles.full_zoom(x, y) == 15
    assert tiles.full_zoom(x[:1000], y[:1000]) == tiles.MAXZOOM
    fr = tiles.keep_fractions(x, y, 15)
    assert fr[15] == 1.0 and max(fr) == 15


def test_grid_counts_keep_categories_apart_beyond_sixteen():
    from dotmap.stability import _grid_counts

    # Under the old 4-bit packing, category 17 in one square collided with category 1 in the next.
    x = np.array([0.0001, 0.0001])
    y = np.array([0.0001, 0.0051])
    counts = _grid_counts(x, y, np.array([17, 1]))
    assert len(counts) == 2 and all(n == 1 for n in counts.values())
