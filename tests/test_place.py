import numpy as np
import shapely

from dotmap.field import stream_id
from dotmap.place import place

S = stream_id("test", "a")
SQUARE = shapely.box(-71.42, 41.81, -71.40, 41.83)


def spots(x, y):
    return set(zip(np.round(x, 9).tolist(), np.round(y, 9).tolist()))


def test_exact_count_inside_region_and_deterministic():
    x, y, k = place(SQUARE, 1234, S)
    assert x.size == 1234
    assert shapely.contains_xy(SQUARE, x, y).all()
    x2, y2, k2 = place(SQUARE, 1234, S)
    assert np.array_equal(x, x2) and np.array_equal(k, k2)


def test_growth_keeps_every_earlier_dot():
    x1, y1, _ = place(SQUARE, 500, S)
    x2, y2, _ = place(SQUARE, 650, S)
    assert spots(x1, y1) <= spots(x2, y2)


def test_split_region_keeps_most_dots():
    left = shapely.box(-71.42, 41.81, -71.41, 41.83)
    right = shapely.box(-71.41, 41.81, -71.40, 41.83)
    whole = spots(*place(SQUARE, 1000, S)[:2])
    halves = spots(*place(left, 500, S)[:2]) | spots(*place(right, 500, S)[:2])
    assert len(halves) == 1000
    assert len(whole & halves) / 1000 >= 0.9


def test_small_dense_region_fills():
    tiny = shapely.box(-71.4100, 41.8200, -71.4098, 41.8202)  # about 17 m by 22 m
    x, y, _ = place(tiny, 300, S)
    assert x.size == 300 and shapely.contains_xy(tiny, x, y).all()


def test_streams_do_not_share_positions():
    a = spots(*place(SQUARE, 500, stream_id("test", "a"))[:2])
    b = spots(*place(SQUARE, 500, stream_id("test", "b"))[:2])
    assert not a & b


def test_building_region_used_only_when_it_has_room():
    from dotmap.regions import Buildings

    block = shapely.box(-71.4200, 41.8100, -71.4180, 41.8120)  # about 170 m by 220 m
    house = shapely.box(-71.4195, 41.8105, -71.4194, 41.8106)  # about 8 m by 11 m, about 92 m2
    b = Buildings(np.array([house]))
    region, used = b.region_for(block, 10)
    assert used and region.equals(shapely.intersection(block, house))
    region, used = b.region_for(block, 100)  # 5 m2 each would need 500 m2
    assert not used and region.equals(block)


def test_huge_thin_region_stays_within_memory_and_matches_unfiltered_cells():
    # A 2-degree diagonal strip about 50 m wide: its bounding box spans millions of cells.
    import dotmap.place as P

    strip = shapely.LineString([(-112.0, 40.0), (-110.0, 42.0)]).buffer(0.0003)
    x, y, k = place(strip, 200, S)
    assert x.size == 200 and shapely.contains_xy(strip, x, y).all()
    # Same dots when every cell in the box is considered: filtering cells changes no ranks.
    small = shapely.LineString([(-71.42, 41.81), (-71.40, 41.83)]).buffer(0.0003)
    old = P.MAX_BATCH
    try:
        P.MAX_BATCH = 10**12
        full = place(small, 150, S)
        P.MAX_BATCH = 64
        filtered = place(small, 150, S)
    finally:
        P.MAX_BATCH = old
    assert np.array_equal(full[2], filtered[2])
