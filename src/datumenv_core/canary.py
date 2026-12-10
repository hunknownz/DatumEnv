"""Benchmark canary marking and detection."""
from __future__ import annotations

from typing import Any

CANARY_STRING = "DATUMENV-CANARY-2026:7f4c9a12-8b3e-4d51-9c2a-precision-mfg-synth-v1"
CANARY_FIELD = "_canary"


def stamp_canary(record: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy carrying the canonical top-level `_canary` stamp."""
    out = dict(record)
    out[CANARY_FIELD] = CANARY_STRING
    return out


def has_canary(obj: Any) -> bool:
    """Recursively check whether `obj` contains the canary string."""
    if isinstance(obj, str):
        return CANARY_STRING in obj
    if isinstance(obj, dict):
        return any(has_canary(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return any(has_canary(v) for v in obj)
    return False
