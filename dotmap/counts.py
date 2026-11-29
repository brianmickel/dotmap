"""The count table: the one shape every source is converted to.

Each row says how many units of one category live in one area in one period.
Categories within a layer, period and area are mutually exclusive and exhaustive,
so each unit becomes exactly one dot. A suppressed count is null, never zero.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA = pa.schema([
    ("layer", pa.string()),
    ("unit", pa.string()),
    ("period", pa.string()),
    ("geo_vintage", pa.string()),
    ("geo_id", pa.string()),
    ("category", pa.string()),
    ("count", pa.int64()),
    ("moe", pa.int64()),
    ("source", pa.string()),
])


@dataclass
class Counts:
    """Counts for one layer and period, held as a dense block-by-category matrix."""

    layer: str
    unit: str
    period: str
    geo_vintage: str
    source: str
    categories: list[str]
    geo_ids: list[str]
    matrix: np.ndarray  # shape (len(geo_ids), len(categories)), int64, -1 marks a suppressed cell
    moe: np.ndarray | None = None  # same shape, or None when the source publishes exact counts

    def __post_init__(self):
        if self.matrix.shape != (len(self.geo_ids), len(self.categories)):
            raise ValueError(f"matrix shape {self.matrix.shape} does not match "
                             f"{len(self.geo_ids)} areas x {len(self.categories)} categories")
        if len(set(self.geo_ids)) != len(self.geo_ids):
            raise ValueError("duplicate geo_id in counts")
        if (self.matrix < -1).any():
            raise ValueError("negative count other than the -1 suppression marker")

    @property
    def total(self) -> int:
        return int(self.matrix[self.matrix > 0].sum())

    def to_table(self) -> pa.Table:
        n_geo, n_cat = self.matrix.shape
        counts = self.matrix.ravel()
        moe = self.moe.ravel() if self.moe is not None else None
        return pa.table({
            "layer": [self.layer] * counts.size,
            "unit": [self.unit] * counts.size,
            "period": [self.period] * counts.size,
            "geo_vintage": [self.geo_vintage] * counts.size,
            "geo_id": np.repeat(np.array(self.geo_ids, dtype=object), n_cat),
            "category": np.tile(np.array(self.categories, dtype=object), n_geo),
            "count": pa.array(counts, mask=counts < 0, type=pa.int64()),
            "moe": pa.array(moe, type=pa.int64()) if moe is not None else pa.nulls(counts.size, pa.int64()),
            "source": [self.source] * counts.size,
        }, schema=SCHEMA)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(self.to_table(), path)

    @classmethod
    def read(cls, path: Path) -> "Counts":
        t = pq.read_table(path).to_pydict()
        cats = list(dict.fromkeys(t["category"]))
        geos = list(dict.fromkeys(t["geo_id"]))
        n_geo, n_cat = len(geos), len(cats)
        if len(t["count"]) != n_geo * n_cat:
            raise ValueError(f"{path}: not a full area x category grid")
        counts = np.array([-1 if c is None else c for c in t["count"]], dtype=np.int64).reshape(n_geo, n_cat)
        moe = None
        if any(m is not None for m in t["moe"]):
            moe = np.array([-1 if m is None else m for m in t["moe"]], dtype=np.int64).reshape(n_geo, n_cat)
        return cls(t["layer"][0], t["unit"][0], t["period"][0], t["geo_vintage"][0], t["source"][0],
                   cats, geos, counts, moe)
