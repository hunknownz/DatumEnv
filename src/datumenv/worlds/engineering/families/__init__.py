"""Parametric precision-machining part family generators."""
from __future__ import annotations

from .bracket import build_ribbed_bracket
from .flange import build_bossed_flange
from .plate import build_mounting_plate

FAMILIES = {
    "mounting_plate": build_mounting_plate,
    "bossed_flange": build_bossed_flange,
    "ribbed_bracket": build_ribbed_bracket,
}

__all__ = [
    "FAMILIES",
    "build_bossed_flange",
    "build_mounting_plate",
    "build_ribbed_bracket",
]
