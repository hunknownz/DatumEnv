"""datumenv_core -- domain-independent verification & anti-gaming primitives.

Zero domain vocabulary: imports only the Python standard library and never
imports `datumenv` or any world/pack package.

Four design invariants:
1. Refuse, do not annotate: publish gates raise `NotPublishable`.
2. Unstamped is distinct from stamped-with-old (`UNSTAMPED != old_sha`).
3. When in doubt, recompute from stored raw responses.
4. Absent / crashed is never zero: `not_applicable`, `judge_errors`, and `0.0`
   remain distinguishable all the way to the report.
"""
from __future__ import annotations

from . import audit
from .canary import CANARY_STRING, has_canary, stamp_canary
from .ceilings import degenerate, resolve_noise
from .fingerprint import (
    WIDTH as FINGERPRINT_WIDTH,
    combined,
    hash_seed,
    part_shas,
    parts_changed,
    semantic_package_sha,
    semantic_python_bytes,
)
from .gate import item_score, multiplier
from .vintage import (
    UNSTAMPED,
    NotPublishable,
    assert_publishable,
    provenance,
    vintages,
)

__all__ = [
    "CANARY_STRING",
    "FINGERPRINT_WIDTH",
    "NotPublishable",
    "UNSTAMPED",
    "assert_publishable",
    "audit",
    "combined",
    "degenerate",
    "has_canary",
    "hash_seed",
    "item_score",
    "multiplier",
    "part_shas",
    "parts_changed",
    "provenance",
    "resolve_noise",
    "semantic_package_sha",
    "semantic_python_bytes",
    "stamp_canary",
    "vintages",
]
__version__ = "0.1.0"
