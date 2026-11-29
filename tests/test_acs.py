import numpy as np

from dotmap.adapters import acs
from dotmap.build import moe_summary
from dotmap.registry import load
from dotmap.states import state


def test_income_bands_cover_b19001_and_match_registry():
    assert sorted(n for g in acs.GROUPS.values() for n in g) == list(range(2, 18))
    assert set(acs.GROUPS) == set(load("household_income").category_ids)


def test_rhode_island_block_groups_have_estimates_and_margins(needs):
    needs(acs.table_file("2024"))
    c = acs.read(load("household_income"), state("44"), "2024")
    assert len(c.geo_ids) == 792 and all(len(g) == 12 for g in c.geo_ids)
    assert c.moe is not None and (c.moe >= 0).all()
    s = moe_summary(c)
    assert s["moe_recorded"] and 0 < s["median_cv_by_category"]["200k_plus"] < 2

