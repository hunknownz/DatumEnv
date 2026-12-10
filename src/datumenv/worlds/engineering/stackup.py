"""Deterministic 1D worst-case (WC) and RSS tolerance stack-up evaluator."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class StackContributor:
    name: str
    sign: int  # +1 (increases gap) or -1 (decreases gap)
    nominal_mm: float
    upper_dev_mm: float
    lower_dev_mm: float

    @property
    def mean_mm(self) -> float:
        return self.nominal_mm + 0.5 * (self.upper_dev_mm + self.lower_dev_mm)

    @property
    def half_tol_mm(self) -> float:
        return 0.5 * abs(self.upper_dev_mm - self.lower_dev_mm)


@dataclass(frozen=True)
class StackupResult:
    nominal_gap_mm: float
    mean_gap_mm: float
    wc_min_mm: float
    wc_max_mm: float
    rss_min_mm: float
    rss_max_mm: float
    required_min_mm: float | None
    required_max_mm: float | None
    wc_pass: bool
    rss_pass: bool


def evaluate_stackup(
    contributors: Iterable[StackContributor],
    *,
    required_min_mm: float | None = None,
    required_max_mm: float | None = None,
) -> StackupResult:
    """Compute exact 1D worst-case and RSS assembly clearance stack-up."""
    items = list(contributors)
    if not items:
        raise ValueError("At least one StackContributor is required")

    nom = sum(c.sign * c.nominal_mm for c in items)
    mean = sum(c.sign * c.mean_mm for c in items)
    wc_half = sum(c.half_tol_mm for c in items)
    rss_half = math.sqrt(sum(c.half_tol_mm ** 2 for c in items))

    wc_min = round(mean - wc_half, 4)
    wc_max = round(mean + wc_half, 4)
    rss_min = round(mean - rss_half, 4)
    rss_max = round(mean + rss_half, 4)

    def _check(lo: float, hi: float) -> bool:
        if required_min_mm is not None and lo < required_min_mm - 1e-6:
            return False
        if required_max_mm is not None and hi > required_max_mm + 1e-6:
            return False
        return True

    return StackupResult(
        nominal_gap_mm=round(nom, 4),
        mean_gap_mm=round(mean, 4),
        wc_min_mm=wc_min,
        wc_max_mm=wc_max,
        rss_min_mm=rss_min,
        rss_max_mm=rss_max,
        required_min_mm=required_min_mm,
        required_max_mm=required_max_mm,
        wc_pass=_check(wc_min, wc_max),
        rss_pass=_check(rss_min, rss_max),
    )
