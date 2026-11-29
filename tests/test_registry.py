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
