from dotmap import tiger
from dotmap.adapters import lodes
from dotmap.registry import load
from dotmap.states import state


def test_lodes_sector_groups_cover_all_twenty_sectors():
    cols = [c for cols in lodes.GROUPS.values() for c in cols]
    assert sorted(cols) == [f"CNS{i:02d}" for i in range(1, 21)]
    assert set(lodes.GROUPS) == set(load("jobs_by_sector").category_ids)


def test_lodes_blocks_are_2020_blocks(needs):
    st = state("44")
    needs(lodes.wac_file(st, "2022"), tiger.block_file(st, "2020"))
    c = lodes.read(load("jobs_by_sector"), st, "2022")
    blocks = set(tiger.blocks(st, "2020"))
    assert c.total > 400_000
    assert all(g in blocks for g in c.geo_ids)
