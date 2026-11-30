import pytest

from dotmap import registry


def test_every_layer_loads_typed_with_its_adapter():
    for layer_id in registry.known():
        layer = registry.load(layer_id)
        assert layer.id == layer_id and layer.periods and layer.categories
        for fn in ("fetch", "read", "geometry"):
            assert callable(getattr(layer.source, fn))


def test_unknown_layer_names_the_known_ones():
    with pytest.raises(ValueError, match="race_ethnicity"):
        registry.load("nope")


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(periods=["2020", "2020"]), "periods must be distinct"),
    (lambda d: d.update(periods=[str(y) for y in range(1990, 2030)]), "between 1 and 32"),
    (lambda d: d.update(adapter="lode"), "no adapter module"),
    (lambda d: d.pop("unit"), "missing fields \\['unit'\\]"),
    (lambda d: d.update(geography="tract"), "geography"),
    (lambda d: d.update(colour="red"), "unknown fields"),
])
def test_a_bad_layer_file_fails_at_load_naming_the_file(tmp_path, monkeypatch, change, message):
    import json

    d = json.loads((registry.DIR / "jobs_by_sector.json").read_text())
    change(d)
    (tmp_path / "jobs_by_sector.json").write_text(json.dumps(d))
    monkeypatch.setattr(registry, "DIR", tmp_path)
    with pytest.raises(ValueError, match=f"jobs_by_sector.json: .*{message}"):
        registry.load("jobs_by_sector")


def test_states_by_fips_or_postal_code():
    from dotmap.states import state

    assert state("44") == state("RI") == state("ri") == state(" 44 ")
    assert state("6").abbr == "CA"
    with pytest.raises(ValueError, match="postal code such as RI"):
        state("XX")
