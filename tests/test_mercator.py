from dotmap.mercator import quadkey, quadkeys_for_bounds, tile_index, tile_xy


def test_quadkey_matches_bing_example():
    # Bing Maps tile system documentation: tile (3, 5) at level 3 is quadkey "213".
    assert quadkey(3, 5, 3) == "213"


def test_rhode_island_bounds_need_four_building_tiles():
    # Rhode Island's 2020 block extent; the same four tiles the previous implementation chose.
    bounds = (-71.907258, 41.095834, -71.088571, 42.018799)
    assert quadkeys_for_bounds(bounds, 9) == {"030233221", "030233223", "030233230", "030233232"}


def test_vector_and_scalar_agree():
    tx, ty = tile_xy(-71.41, 41.82, 14)
    assert int(tile_index(-71.41, 41.82, 14)) == int(tx) * (1 << 14) + int(ty)
