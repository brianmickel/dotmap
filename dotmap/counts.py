"""The count table: the one shape every source is converted to.

Each row says how many units of one category live in one area in one period. Categories within a
layer, period and area are mutually exclusive and exhaustive, so each unit becomes exactly one
dot. A suppressed count or margin is null in the file, never zero.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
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
SUPPRESSED = -1  # in memory, the marker for a suppressed count or margin


@dataclass
class Counts:
    """Counts for one layer and period, held as a dense area-by-category matrix."""

    layer: str
    unit: str
    period: str
    geo_vintage: str
    source: str
    categories: list[str]
    geo_ids: list[str]
    matrix: np.ndarray  # shape (len(geo_ids), len(categories)), int64; SUPPRESSED marks a suppressed cell
    moe: np.ndarray | None = None  # 90% margins, same shape; None when the source publishes exact counts

    def __post_init__(self):
        shape = (len(self.geo_ids), len(self.categories))
        if self.matrix.shape != shape:
            raise ValueError(f"matrix shape {self.matrix.shape} does not match "
                             f"{shape[0]} areas x {shape[1]} categories")
        if self.moe is not None and self.moe.shape != shape:
            raise ValueError(f"moe shape {self.moe.shape} does not match the matrix {shape}")
        if len(set(self.geo_ids)) != len(self.geo_ids):
            raise ValueError("duplicate geo_id in counts")
        for name, m in (("count", self.matrix), ("moe", self.moe)):
            if m is not None and (m < SUPPRESSED).any():
                raise ValueError(f"negative {name} other than the {SUPPRESSED} suppression marker")

    @classmethod
    def from_rows(cls, layer, period: str, geo_vintage: str, source: str, geo_ids: list[str],
                  rows: list[list[int]], moe: list[list[int]] | None = None) -> "Counts":
        """A count table for a registry layer, its columns in the layer's category order."""
        n = len(layer.category_ids)
        grid = lambda r: np.array(r, dtype=np.int64).reshape(len(r), n)
        return cls(layer.id, layer.unit, period, geo_vintage, source, layer.category_ids, geo_ids,
                   grid(rows), None if moe is None else grid(moe))

    @property
    def total(self) -> int:
        return int(self.matrix[self.matrix > 0].sum())

    def to_table(self) -> pa.Table:
        n_geo, n_cat = self.matrix.shape
        n = n_geo * n_cat
        const = lambda v: pa.DictionaryArray.from_arrays(np.zeros(n, np.int32), pa.array([v])).cast(pa.string())
        counts = self.matrix.ravel()
        moe = self.moe.ravel() if self.moe is not None else None
        return pa.table({
            "layer": const(self.layer), "unit": const(self.unit), "period": const(self.period),
            "geo_vintage": const(self.geo_vintage),
            "geo_id": pa.DictionaryArray.from_arrays(np.repeat(np.arange(n_geo, dtype=np.int32), n_cat),
                                                     pa.array(self.geo_ids, pa.string())).cast(pa.string()),
            "category": pa.DictionaryArray.from_arrays(np.tile(np.arange(n_cat, dtype=np.int32), n_geo),
                                                       pa.array(self.categories, pa.string())).cast(pa.string()),
            "count": pa.array(counts, mask=counts < 0, type=pa.int64()),
            "moe": pa.array(moe, mask=moe < 0, type=pa.int64()) if moe is not None else pa.nulls(n, pa.int64()),
            "source": const(self.source),
        }, schema=SCHEMA)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        pq.write_table(self.to_table(), part)
        part.replace(path)

    @classmethod
    def read(cls, path: Path) -> "Counts":
        """Read a count table; rows may be in any order, but every (area, category) pair must appear once."""
        t = pq.read_table(path, schema=SCHEMA)
        geo = pc.dictionary_encode(t["geo_id"]).combine_chunks()
        cat = pc.dictionary_encode(t["category"]).combine_chunks()
        geo_ids, cats = geo.dictionary.to_pylist(), cat.dictionary.to_pylist()
        cell = geo.indices.to_numpy().astype(np.int64) * len(cats) + cat.indices.to_numpy()
        if t.num_rows != len(geo_ids) * len(cats) or np.bincount(cell, minlength=t.num_rows).max(initial=0) > 1:
            raise ValueError(f"{path}: not a full area x category grid")

        def grid(column: str) -> np.ndarray:
            out = np.empty(t.num_rows, np.int64)
            out[cell] = t[column].fill_null(SUPPRESSED).to_numpy()
            return out.reshape(len(geo_ids), len(cats))

        meta = {k: t[k][0].as_py() for k in ("layer", "unit", "period", "geo_vintage", "source")}
        return cls(categories=cats, geo_ids=geo_ids, matrix=grid("count"),
                   moe=grid("moe") if t["moe"].null_count < t.num_rows else None, **meta)
