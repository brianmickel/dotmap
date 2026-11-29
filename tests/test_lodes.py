from dotmap.adapters import lodes, pl94171
from dotmap.registry import load
from dotmap.states import state


def test_lodes_sector_groups_cover_all_twenty_sectors():
    cols = [c for cols in lodes.GROUPS.values() for c in cols]
    assert sorted(cols) == [f"CNS{i:02d}" for i in range(1, 21)]
    assert lodes.CATEGORIES == [c["id"] for c in load("jobs_by_sector")["categories"]]


def test_lodes_blocks_are_2020_blocks(raw):
    st = state("44")
    c = lodes.read(st, "2022")
    blocks = set(pl94171.geometry(st, "2020"))
    assert c.total > 400_000
    assert all(g in blocks for g in c.geo_ids)
