import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


@pytest.fixture
def raw():
    if not RAW.exists():
        pytest.skip("raw data not downloaded; run `make fetch`")
    return RAW
