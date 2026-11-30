import json

import pytest

from dotmap import contract
from dotmap.data import BUILD


def manifest(**over):
    m = {
        "layer": "race_ethnicity", "title": "Race", "unit": "person", "unit_plural": "people", "area": "44",
        "period_span": 1, "notes": [], "attribution": "U.S. Census Bureau", "distinct_dots": 3,
        "periods": [{"id": "2020", "bit": 0, "count_total": 3, "dots": 3, "by_category": {"a": 3}}],
        "categories": [{"id": "a", "label": "A", "color": "#112233"}],
        "tiles": {"archive": "dots-0123456789ab.pmtiles", "bounds": [-72, 41, -71, 42], "minzoom": 4,
                  "maxzoom": 14, "bytes": 10},
        "home": [-72, 41, -71, 42],
        "stability": {}, "moe_recorded": False, "build": {},
    }
    return {**m, **over}


def test_a_complete_manifest_passes():
    assert contract.check("Manifest", manifest()) == manifest()


@pytest.mark.parametrize("bad, where", [
    ({"area": "RI"}, "area"),
    ({"periods": []}, "periods"),
    ({"categories": [{"id": "a", "label": "A", "color": "red"}]}, "categories/0/color"),
    ({"tiles": {"archive": "dots.pmtiles", "bounds": [0, 0, 1, 1], "minzoom": 4, "maxzoom": 14, "bytes": 1}}, "tiles/archive"),
    ({"surprise": 1}, "(top)"),
])
def test_each_break_is_named(bad, where):
    with pytest.raises(ValueError, match=where):
        contract.check("Manifest", manifest(**bad))


def test_every_built_file_meets_the_contract():
    files = sorted(BUILD.glob("*/index.json")) + sorted(BUILD.glob("*/*/manifest.json"))
    if not files:
        pytest.skip("no build in data/build; run `make build`")
    for f in files:
        contract.check("Index" if f.name == "index.json" else "Manifest", json.loads(f.read_text()))
