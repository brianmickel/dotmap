import io
import zipfile

import numpy as np

from dotmap import stability
from dotmap.dots import PeriodDots
from dotmap.states import state


def pd(period, keys, cats, geos, geo_ids):
    keys = np.array(keys, np.uint64)
    return PeriodDots(period, keys * 1e-6, keys * 1e-6, np.array(cats, np.int16), keys,
                      np.array(geos, np.int32), geo_ids, 0)


def test_pair_counts_same_positions_and_exact_ceiling_on_renumbered_blocks():
    a = pd("2010", [1, 2, 3, 9], [0, 0, 0, 1], [0, 0, 0, 1], ["old1", "old2"])
    b = pd("2020", [2, 3, 5], [0, 0, 0], [0, 0, 0], ["new1"])
    r = stability.pair(a, b, unchanged={"new1": "old1"})
    assert r["same_position"] == 2 and r["dots_later"] == 3
    u = r["unchanged_blocks"]
    assert u["dots"] == 3 and u["exact_ceiling"] == 1.0  # min(3 earlier, 3 later) of category 0
    assert u["share_of_exact_ceiling"] == round(2 / 3, 4)


def test_grid_counts_keep_categories_apart_beyond_sixteen():
    # Under the old 4-bit packing, category 17 in one square collided with category 1 in the next.
    counts = stability._grid_counts(np.array([0.0001, 0.0001]), np.array([0.0001, 0.0051]), np.array([17, 1]))
    assert len(counts) == 2 and all(n == 1 for n in counts.values())


def test_unchanged_blocks_are_one_to_one_with_the_same_land(tmp_path, monkeypatch):
    head = "STATE_2010|COUNTY_2010|TRACT_2010|BLK_2010|STATE_2020|COUNTY_2020|TRACT_2020|BLK_2020|AREALAND_2010|AREALAND_2020|AREALAND_INT"
    rows = [
        "44|001|000100|1000|44|001|000100|1001|500|500|500",  # renumbered, same land: unchanged
        "44|001|000100|1002|44|001|000100|1002|500|600|500",  # land changed
        "44|001|000100|1003|44|001|000100|1003|500|500|250",  # split into two 2020 blocks
        "44|001|000100|1003|44|001|000100|1004|500|500|250",
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("rel.txt", "\n".join([head, *rows]) + "\n")
    f = tmp_path / "rel.zip"
    f.write_bytes(buf.getvalue())
    monkeypatch.setattr(stability, "relationship_file", lambda st: f)
    assert stability.unchanged_2020_blocks(state("44")) == {"440010001001001": "440010001001000"}
