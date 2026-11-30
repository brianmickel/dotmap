"""Layer registry: one JSON file per layer, loaded once into a typed Layer.

A layer names its unit, its periods, the source adapter that counts it, and its categories in
display order. The registry owns each category's id, label and colour; the adapter owns which
source columns sum into each category id.
"""

import importlib
import importlib.util
import json
from dataclasses import MISSING, asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..adapters import Adapter

DIR = Path(__file__).parent
GEOGRAPHIES = ("block", "block group")  # the finest areas an adapter can report
MAX_PERIODS = 32  # each dot's period mask is a uint32 (decision D3)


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
    def source(self) -> "Adapter":
        """The adapter module (see dotmap.adapters.Adapter for its functions)."""
        return importlib.import_module(f"dotmap.adapters.{self.adapter}")

    def categories_json(self) -> list[dict]:
        return [asdict(c) for c in self.categories]


def known() -> list[str]:
    return sorted(q.stem for q in DIR.glob("*.json"))


def menu_rank(layer_id: str) -> tuple:
    """Sort key for the viewer's layer menu; layers no longer in the registry go last."""
    return (load(layer_id).menu_order, layer_id) if layer_id in known() else (float("inf"), layer_id)


def load(layer: str) -> Layer:
    """Load and check one layer file; every problem names the file."""
    p = DIR / f"{layer}.json"
    if not p.exists():
        raise ValueError(f"unknown layer {layer!r}; known layers: {', '.join(known())}")
    d = json.loads(p.read_text())
    bad = lambda why: ValueError(f"{p.name}: {why}")
    unknown = sorted(set(d) - set(Layer.__dataclass_fields__))
    if unknown:
        raise bad(f"unknown fields {unknown}")
    required = [k for k, f in Layer.__dataclass_fields__.items() if f.default is MISSING]
    if missing := [k for k in required if k not in d]:
        raise bad(f"missing fields {missing}")
    if d["id"] != layer:
        raise bad(f"id is {d['id']!r}, but the file name says {layer!r}")
    cats = tuple(Category(**c) for c in d["categories"])
    if not cats or len({c.id for c in cats}) != len(cats):
        raise bad("categories must be present and have distinct ids")
    periods = tuple(d["periods"])
    if not periods or len(set(periods)) != len(periods) or len(periods) > MAX_PERIODS:
        raise bad(f"periods must be distinct, and between 1 and {MAX_PERIODS}")
    if d["geography"] not in GEOGRAPHIES:
        raise bad(f"geography {d['geography']!r} is not one of {GEOGRAPHIES}")
    if importlib.util.find_spec(f"dotmap.adapters.{d['adapter']}") is None:
        raise bad(f"no adapter module dotmap/adapters/{d['adapter']}.py")
    return Layer(**{**d, "categories": cats, "periods": periods, "notes": tuple(d.get("notes", ()))})
