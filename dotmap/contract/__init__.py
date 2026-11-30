"""The build contract: the JSON the pipeline publishes and the viewer reads.

build.schema.json is the one definition. The pipeline validates every manifest and index against
it before writing, and the viewer's TypeScript types are generated from it, so the two cannot drift.
"""

import json
from functools import cache
from pathlib import Path
from typing import Literal

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).with_name("build.schema.json")
Kind = Literal["Index", "Manifest"]


@cache
def _validator(kind: Kind) -> Draft202012Validator:
    schema = json.loads(SCHEMA.read_text())
    return Draft202012Validator({**schema, "$ref": f"#/$defs/{kind}"})


def check(kind: Kind, value: dict) -> dict:
    """Return value unchanged, or raise ValueError naming every way it breaks the contract."""
    errors = sorted(_validator(kind).iter_errors(value), key=lambda e: list(e.absolute_path))
    if errors:
        lines = [f"  {'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}" for e in errors[:10]]
        raise ValueError(f"{kind} breaks the build contract ({SCHEMA.name}):\n" + "\n".join(lines))
    return value
