"""Layer registry: one JSON file per layer, loaded once into a typed Layer.

A layer names its unit, its periods, the source adapter that counts it, and its categories in
display order. The registry owns each category's id, label and colour; the adapter owns which
source columns sum into each category id.
"""

import importlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType

DIR = Path(__file__).parent
GEOGRAPHIES = ("block", "block group")  # the finest areas an adapter can report


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    color: str


@dataclass(frozen=True)
class Layer:
    id: str
    title: str
    menu_order: int  # position in the viewer's layer menu
    unit: str
    unit_plural: str
    adapter: str
    periods: tuple[str, ...]
    geography: str
    categories: tuple[Category, ...]
    notes: tuple[str, ...] = ()
    period_span: int = 1  # years each period covers: 5 for ACS 5-year estimates

    @property
    def category_ids(self) -> list[str]:
        return [c.id for c in self.categories]

    @property
    def source(self) -> ModuleType:
        """The adapter module: fetch(st, period), read(layer, st, period), geometry(st, period)."""
        return importlib.import_module(f"dotmap.adapters.{self.adapter}")

    def categories_json(self) -> list[dict]:
        return [asdict(c) for c in self.categories]


def known() -> list[str]:
    return sorted(q.stem for q in DIR.glob("*.json"))


def menu_rank(layer_id: str) -> tuple:
    """Sort key for the viewer's layer menu; layers no longer in the registry go last."""
    return (load(layer_id).menu_order, layer_id) if layer_id in known() else (float("inf"), layer_id)


def load(layer: str) -> Layer:
    p = DIR / f"{layer}.json"
    if not p.exists():
        raise ValueError(f"unknown layer {layer!r}; known layers: {', '.join(known())}")
    d = json.loads(p.read_text())
    if d["id"] != layer:
        raise ValueError(f"{p.name}: id is {d['id']!r}")
    cats = tuple(Category(**c) for c in d.pop("categories"))
    if len({c.id for c in cats}) != len(cats):
        raise ValueError(f"{p.name}: duplicate category id")
    fields = {k: d.pop(k) for k in list(d) if k in Layer.__dataclass_fields__}
    if d:
        raise ValueError(f"{p.name}: unknown fields {sorted(d)}")
    if fields["geography"] not in GEOGRAPHIES:
        raise ValueError(f"{p.name}: geography {fields['geography']!r} is not one of {GEOGRAPHIES}")
    fields["periods"] = tuple(fields["periods"])
    fields["notes"] = tuple(fields.get("notes", ()))
    return Layer(categories=cats, **fields)
