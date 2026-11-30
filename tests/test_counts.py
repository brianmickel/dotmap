import numpy as np
import pyarrow.parquet as pq
import pytest

from dotmap.counts import Counts


def test_suppressed_counts_and_margins_survive_as_null(tmp_path):
    m = np.array([[3, -1], [0, 2]], dtype=np.int64)
    moe = np.array([[1, -1], [2, 0]], dtype=np.int64)
    c = Counts("x", "person", "2030", "v", "s", ["a", "b"], ["g1", "g2"], m, moe)
    assert c.total == 5
    t = c.to_table()
    assert t.column("count").null_count == 1 and t.column("moe").null_count == 1
    c.write(tmp_path / "s.parquet")
    back = Counts.read(tmp_path / "s.parquet")
    assert np.array_equal(back.matrix, m) and np.array_equal(back.moe, moe)


def test_read_places_rows_by_area_and_category_not_by_order(tmp_path):
    m = np.array([[1, 2], [3, 4], [5, 6]], dtype=np.int64)
    Counts("x", "person", "2030", "v", "s", ["a", "b"], ["g1", "g2", "g3"], m).write(tmp_path / "c.parquet")
    t = pq.read_table(tmp_path / "c.parquet").sort_by("category")  # another writer's row order
    pq.write_table(t, tmp_path / "sorted.parquet")
    assert np.array_equal(Counts.read(tmp_path / "sorted.parquet").matrix, m)


def test_a_margin_array_of_the_wrong_shape_is_refused():
    with pytest.raises(ValueError, match="moe shape"):
        Counts("x", "person", "2030", "v", "s", ["a"], ["g1"], np.array([[1]]), np.array([[1, 2]]))
