import numpy as np
import pytest

from dotmap import tiger
from dotmap.adapters import pl94171
from dotmap.counts import Counts
from dotmap.registry import load
from dotmap.states import state

RACE = load("race_ethnicity")

# Published Rhode Island totals and Hispanic or Latino counts.
PUBLISHED = {"2000": (1_048_319, 90_820), "2010": (1_052_567, 130_655), "2020": (1_097_379, 182_101)}
BLOCKS = {"2000": 21_023, "2010": 25_181, "2020": 25_649}


def needs_year(needs, year):
    needs(*pl94171.source_files(state("44"), year))


@pytest.mark.parametrize("year", ["2000", "2010", "2020"])
def test_rhode_island_totals_match_published(needs, year):
    needs_year(needs, year)
    c = pl94171.read(RACE, state("44"), year)
    total, hispanic = PUBLISHED[year]
    assert c.total == total
    assert int(c.matrix[:, c.categories.index("hispanic")].sum()) == hispanic
    assert len(c.geo_ids) == BLOCKS[year]
    assert all(len(g) == 15 and g.startswith("44") for g in c.geo_ids)


def test_every_registry_category_has_a_p2_field_and_every_year_has_blocks():
    assert set(pl94171.FIELDS) == set(RACE.category_ids)
    assert set(pl94171.YEARS) == set(tiger.BLOCKS) >= set(RACE.periods)


def test_columns_follow_registry_order(needs):
    needs_year(needs, "2020")
    assert pl94171.read(RACE, state("44"), "2020").categories == RACE.category_ids


def test_count_table_round_trips(needs, tmp_path):
    needs_year(needs, "2010")
    c = pl94171.read(RACE, state("44"), "2010")
    c.write(tmp_path / "c.parquet")
    back = Counts.read(tmp_path / "c.parquet")
    assert back.geo_ids == c.geo_ids and back.categories == c.categories
    assert np.array_equal(back.matrix, c.matrix)


def test_suppressed_cells_survive_as_null(tmp_path):
    m = np.array([[3, -1], [0, 2]], dtype=np.int64)
    c = Counts("x", "person", "2030", "v", "s", ["a", "b"], ["g1", "g2"], m)
    assert c.total == 5
    t = c.to_table()
    assert t.column("count").null_count == 1
    c.write(tmp_path / "s.parquet")
    assert np.array_equal(Counts.read(tmp_path / "s.parquet").matrix, m)
