import numpy as np

from dotmap import tiles
from dotmap.mercator import tile_index

RNG = np.random.default_rng(1)
# 200,000 dots inside one zoom-14 tile around Providence.
X = -71.41 + RNG.random(200_000) * 0.02
Y = 41.82 + RNG.random(200_000) * 0.015


def test_full_zoom_rises_until_a_tile_holds_every_dot():
    z = tiles.full_zoom(X, Y)
    assert z > tiles.BASE_FULL_ZOOM
    _, n = np.unique(tile_index(X, Y, z), return_counts=True)
    assert n.max() <= tiles.MAX_FULL_FEATURES
    assert tiles.full_zoom(X[:1000], Y[:1000]) == tiles.BASE_FULL_ZOOM


def test_thinning_caps_every_zoom_and_keeps_the_planned_share():
    fr = tiles.keep_fractions(X, Y, 15)
    mz = tiles.minzooms(np.arange(X.size, dtype=np.uint64), fr)
    assert fr[15] == 1.0 and (mz <= 15).all()
    for z in range(tiles.MINZOOM, 15):
        shown = mz <= z
        _, n = np.unique(tile_index(X[shown], Y[shown], z), return_counts=True)
        assert n.max() <= tiles.MAX_FEATURES * 1.01
        assert abs(shown.mean() - fr[z]) < 0.01
