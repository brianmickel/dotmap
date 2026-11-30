import numpy as np

from dotmap.field import CELL, PER_CHUNK, candidates, cell_range, stream_id


def test_candidates_are_deterministic_and_chunk_order_free():
    ci, cj = cell_range((-71.41, 41.82, -71.405, 41.825))
    s = stream_id("race_ethnicity", "white")
    a = candidates(ci, cj, s, 0, 3)
    b = candidates(ci, cj, s, 0, 3)
    for u, v in zip(a, b):
        assert np.array_equal(u, v)
    # Generating chunk 2 alone gives the same candidates as its slice of chunks 0-2.
    x2, y2, r2, k2 = candidates(ci, cj, s, 2, 1)
    keep = (a[2] >= 2) & (a[2] < 3)
    assert set(k2.tolist()) == set(a[3][keep].tolist())


def test_candidates_stay_in_their_cell_and_rank_band():
    ci, cj = np.array([-71400]), np.array([41820])
    x, y, r, k = candidates(ci, cj, stream_id("l", "c"), 5, 2)
    assert x.size == 2 * PER_CHUNK
    assert ((x >= -71400 * CELL) & (x < -71399 * CELL)).all()
    assert ((y >= 41820 * CELL) & (y < 41821 * CELL)).all()
    assert ((r >= 5) & (r < 7)).all()
    assert len(set(k.tolist())) == k.size


def test_streams_differ_by_layer_and_category():
    assert stream_id("race_ethnicity", "white") != stream_id("race_ethnicity", "black")
    assert stream_id("race_ethnicity", "white") != stream_id("jobs_by_sector", "white")


def test_the_field_is_pinned():
    # Golden values: any change to the hash moves every dot, so tiles already published for earlier
    # periods would no longer line up with a new period's. Change these only on purpose, with a decision.
    s = stream_id("race_ethnicity", "white")
    assert int(s) == 6441779944653740614
    x, y, r, k = candidates(np.array([-71410]), np.array([41820]), s, 0, 1)
    assert (float(x[0]), float(y[0]), float(r[0]), int(k[0])) == (
        -71.40985746402707, 41.8206945788907, 0.36252192932246463, 12446945322301512216)
