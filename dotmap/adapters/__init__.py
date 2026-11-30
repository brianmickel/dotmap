"""Source adapters. Each module turns one source into count tables for one layer.

Each adapter owns its source's file names, URLs and layouts, and the mapping from the layer's
category ids to source columns. The layer's id, unit and category order come from the registry.
"""

from typing import Protocol

from ..counts import Counts
from ..states import State


class Adapter(Protocol):
    def fetch(self, st: State, period: str) -> None:
        """Download what read and geometry need."""

    def available(self, st: State, period: str) -> bool:
        """False when the source does not publish this period for this state (known after fetch)."""

    def read(self, layer, st: State, period: str) -> Counts:
        """A Counts whose columns are layer.category_ids, in that order."""

    def geometry(self, st: State, period: str) -> dict:
        """Area id -> polygon in longitude and latitude, for the areas read returns."""
