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


def test_api_variables_are_table_p2s_cells():
    from dotmap.adapters.pl94171 import FIELDS, P2_TOTAL, _api_var
    assert _api_var(P2_TOTAL) == "PL002001"
    assert _api_var(FIELDS["hispanic"]) == "PL002002" and _api_var(FIELDS["white"]) == "PL002005"
    assert _api_var(FIELDS["two_plus"]) == "PL002011"


def test_api_block_codes_become_15_digit_geoids():
    from dotmap.adapters.pl94171 import _geoid
    assert _geoid("44", "001", "0301", "1000") == "440010301001000"
    assert _geoid("44", "007", "012101", "2003") == "440070121012003"
    with pytest.raises(ValueError):
        _geoid("44", "001", "301", "1000")
