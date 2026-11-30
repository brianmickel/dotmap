import numpy as np

from dotmap.mercator import quadkey, quadkeys_for_boxes, tile_index, tile_xy


def test_quadkey_matches_bing_example():
    # Bing Maps tile system documentation: tile (3, 5) at level 3 is quadkey "213".
    assert quadkey(3, 5, 3) == "213"


def test_rhode_island_extent_needs_four_building_tiles():
    # Rhode Island's 2020 block extent as one box: the same four tiles as before.
    boxes = np.array([[-71.907258, 41.095834, -71.088571, 42.018799]])
    assert quadkeys_for_boxes(boxes, 9) == {"030233221", "030233223", "030233230", "030233232"}


def test_boxes_either_side_of_the_antimeridian_stay_apart():
    # Two Aleutian blocks, one each side of 180 degrees: two tiles, not every tile around the globe.
    boxes = np.array([[179.70, 51.90, 179.75, 51.95], [-179.95, 51.80, -179.90, 51.85]])
    assert len(quadkeys_for_boxes(boxes, 9)) == 2


def test_vector_and_scalar_agree():
    tx, ty = tile_xy(-71.41, 41.82, 14)
    assert int(tile_index(-71.41, 41.82, 14)) == int(tx) * (1 << 14) + int(ty)
