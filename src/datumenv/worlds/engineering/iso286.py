"""Deterministic tolerance calculations: ISO 286 + GB/T 1804 + ISO 2768 + HB 5800."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from datumenv import repo_or_data_root

_FIT_RE = re.compile(r"^([A-Za-z]{1,2})(\d{1,2})$")


@dataclass(frozen=True)
class LimitDeviations:
    nominal_mm: float
    symbol: str
    upper_mm: float
    lower_mm: float
    tolerance_width_mm: float
    min_limit_mm: float
    max_limit_mm: float


@dataclass(frozen=True)
class FitResult:
    nominal_mm: float
    hole_symbol: str
    shaft_symbol: str
    hole: LimitDeviations
    shaft: LimitDeviations
    min_clearance_mm: float
    max_clearance_mm: float
    fit_type: str  # "clearance" | "transition" | "interference"


@lru_cache(maxsize=1)
def _load_tables() -> dict[str, Any]:
    path = repo_or_data_root() / "registry" / "tolerance_standards.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _size_step_index(nominal_mm: float, steps: list[list[float]]) -> int:
    if nominal_mm <= 0:
        raise ValueError(f"Nominal size must be > 0, got {nominal_mm}")
    for i, (lo, hi) in enumerate(steps):
        if (i == 0 and lo <= nominal_mm <= hi) or (lo < nominal_mm <= hi):
            return i
    raise ValueError(f"Nominal size {nominal_mm}mm outside supported ISO 286 range [{steps[0][0]}, {steps[-1][1]}]")


def iso286_limits(nominal_mm: float, symbol: str) -> LimitDeviations:
    """Compute exact ISO 286 upper/lower limit deviations in mm (e.g. `24.0`, `'H7'` or `'g6'`)."""
    m = _FIT_RE.fullmatch(symbol.strip())
    if not m:
        raise ValueError(f"Invalid ISO 286 symbol: {symbol!r}")
    zone, grade_s = m.group(1), m.group(2)
    it_key = f"IT{grade_s}"
    tables = _load_tables()
    if it_key not in tables["iso286_it_um"]:
        raise ValueError(f"Unsupported IT grade {it_key!r}")

    idx = _size_step_index(nominal_mm, tables["iso286_size_steps_mm"])
    it_um = float(tables["iso286_it_um"][it_key][idx])

    if zone == "JS" or zone == "js":
        es_um = round(it_um / 2.0, 3)
        ei_um = -es_um
    elif zone.isupper():
        if zone in tables["iso286_hole_ei_um"]:
            ei_um = float(tables["iso286_hole_ei_um"][zone][idx])
            es_um = ei_um + it_um
        else:
            raise ValueError(f"Unsupported ISO 286 hole zone {zone!r}")
    else:
        if zone in tables["iso286_shaft_es_um"]:
            es_um = float(tables["iso286_shaft_es_um"][zone][idx])
            ei_um = es_um - it_um
        elif zone in tables["iso286_shaft_ei_um"]:
            ei_um = float(tables["iso286_shaft_ei_um"][zone][idx])
            es_um = ei_um + it_um
        else:
            raise ValueError(f"Unsupported ISO 286 shaft zone {zone!r}")

    upper_mm = round(es_um / 1000.0, 4)
    lower_mm = round(ei_um / 1000.0, 4)
    return LimitDeviations(
        nominal_mm=nominal_mm,
        symbol=symbol.strip(),
        upper_mm=upper_mm,
        lower_mm=lower_mm,
        tolerance_width_mm=round(upper_mm - lower_mm, 4),
        min_limit_mm=round(nominal_mm + lower_mm, 4),
        max_limit_mm=round(nominal_mm + upper_mm, 4),
    )


def evaluate_fit(nominal_mm: float, hole_symbol: str, shaft_symbol: str) -> FitResult:
    """Evaluate a hole-shaft ISO 286 mating fit."""
    hole = iso286_limits(nominal_mm, hole_symbol)
    shaft = iso286_limits(nominal_mm, shaft_symbol)
    min_clear = round(hole.min_limit_mm - shaft.max_limit_mm, 4)
    max_clear = round(hole.max_limit_mm - shaft.min_limit_mm, 4)
    if min_clear >= 0:
        ftype = "clearance"
    elif max_clear <= 0:
        ftype = "interference"
    else:
        ftype = "transition"
    return FitResult(
        nominal_mm=nominal_mm,
        hole_symbol=hole_symbol,
        shaft_symbol=shaft_symbol,
        hole=hole,
        shaft=shaft,
        min_clearance_mm=min_clear,
        max_clearance_mm=max_clear,
        fit_type=ftype,
    )


def general_linear_tolerance(nominal_mm: float, standard: str = "gb_t_1804_m") -> float:
    """Lookup general untoleranced linear +/- mm for GB/T 1804, ISO 2768, or HB 5800."""
    tables = _load_tables()["general_linear_mm"]
    if standard not in tables:
        raise ValueError(f"Unknown general tolerance standard {standard!r}; valid: {sorted(tables)}")
    spec = tables[standard]
    for i, (lo, hi) in enumerate(spec["ranges"]):
        if (i == 0 and lo <= nominal_mm <= hi) or (lo < nominal_mm <= hi):
            return float(spec["tol"][i])
    return float(spec["tol"][-1])
