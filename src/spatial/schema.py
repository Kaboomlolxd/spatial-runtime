from __future__ import annotations

import json
from importlib.resources import files
from typing import Any, cast

_SCHEMA_NAMES = {"scene", "patch", "canvas", "inspection", "feedback"}


def load_schema(name: str) -> dict[str, Any]:
    """Load one of the JSON Schemas distributed with Spatial Runtime."""

    if name not in _SCHEMA_NAMES:
        raise KeyError(f"Unknown Spatial Runtime schema {name!r}")
    resource = files("spatial.schemas").joinpath(f"{name}.schema.json")
    return cast(
        dict[str, Any],
        json.loads(resource.read_text(encoding="utf-8")),
    )
