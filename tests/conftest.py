from pathlib import Path

import pytest


def _require(*paths):
    """Skip the test unless every source file it reads has been downloaded."""
    missing = [p for p in map(Path, paths) if not p.exists()]
    if missing:
        pytest.skip(f"{missing[0]} not downloaded; run `make fetch`")


@pytest.fixture
def needs():
    return _require
