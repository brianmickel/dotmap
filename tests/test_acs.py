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



def test_grouped_band_margin_is_root_sum_of_squares(tmp_path, monkeypatch):
    head = ["GEO_ID"] + [f"B19001_{k}{n:03d}" for n in range(1, 18) for k in "EM"]
    vals = {"E001": 16, "M001": 9}
    for n in range(2, 18):
        vals[f"E{n:03d}"], vals[f"M{n:03d}"] = 1, 3
    vals["M017"] = -555555  # an annotation code, not a margin
    row = ["1500000US440010001001"] + [str(vals[c.split("_")[1]]) for c in head[1:]]
    f = tmp_path / "t.dat"
    f.write_text("|".join(head) + "\n" + "|".join(row) + "\n")
    monkeypatch.setattr(acs, "table_file", lambda v: f)
    c = acs.read(load("household_income"), state("44"), "2099")
    assert c.matrix[0].tolist() == [4, 5, 3, 3, 1]
    assert c.moe[0].tolist() == [6, 7, 5, 5, -1]  # 3*sqrt(4), 3*sqrt(5), 3*sqrt(3); the coded one suppressed
