"""Layer registry: one JSON file per layer names its unit, periods, adapter and categories."""

import json
from pathlib import Path

DIR = Path(__file__).parent


def load(layer: str) -> dict:
    p = DIR / f"{layer}.json"
    if not p.exists():
        known = sorted(q.stem for q in DIR.glob("*.json"))
        raise ValueError(f"unknown layer {layer!r}; known layers: {', '.join(known)}")
    reg = json.loads(p.read_text())
    ids = [c["id"] for c in reg["categories"]]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{p.name}: duplicate category id")
    return reg
