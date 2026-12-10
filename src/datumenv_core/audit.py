"""Portable anti-gaming audit and paired bootstrap confidence intervals."""
from __future__ import annotations

import random
import statistics as st
from typing import Mapping, Sequence

RESOLVE_RATIO = 2.0
MIN_K = 3
_ROUND = 4


def noise_floor(samples: Mapping[str, Sequence[float]] | None) -> dict:
    """Noise floor = max per-solver self-range over repeats with k >= MIN_K."""
    if not samples:
        return {"usable": False, "noise_floor": None, "reason": "no_repeat_samples"}
    ranges: dict[str, float] = {}
    for solver, vals in samples.items():
        if len(vals) >= MIN_K:
            ranges[solver] = round(max(vals) - min(vals), _ROUND)
    if not ranges:
        return {
            "usable": False,
            "noise_floor": None,
            "reason": f"fewer_than_{MIN_K}_repeats",
        }
    worst = max(ranges, key=lambda s: ranges[s])
    return {
        "usable": True,
        "noise_floor": ranges[worst],
        "worst_solver": worst,
        "per_solver_range": ranges,
    }


def pairwise_resolution(
    scores: Mapping[str, float],
    nf: float | None,
    *,
    ratio: float = RESOLVE_RATIO,
) -> dict:
    """Check which adjacent ranked pairs are separated by >= ratio * noise_floor."""
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if nf is None:
        return {
            "resolved_adjacent": 0,
            "total_adjacent": max(0, len(ordered) - 1),
            "pairs": [],
            "reason": "noise_floor_unusable",
        }
    threshold = round(ratio * nf, _ROUND)
    pairs = []
    resolved = 0
    for (a, sa), (b, sb) in zip(ordered, ordered[1:]):
        gap = round(sa - sb, _ROUND)
        ok = gap >= threshold
        if ok:
            resolved += 1
        pairs.append({"higher": a, "lower": b, "gap": gap, "threshold": threshold, "resolved": ok})
    return {
        "resolved_adjacent": resolved,
        "total_adjacent": len(pairs),
        "threshold": threshold,
        "pairs": pairs,
    }


def paired_bootstrap_ci(
    per_item_scores: Mapping[str, Sequence[float]],
    *,
    n_draws: int = 2000,
    alpha: float = 0.05,
    seed: int = 20261209,
) -> dict[str, dict[str, float]]:
    """Compute paired item-cluster bootstrap CIs resampling identical item indices."""
    models = sorted(per_item_scores)
    if not models:
        return {}
    n_items = len(per_item_scores[models[0]])
    if n_items == 0:
        return {m: {"mean": 0.0, "ci_low": 0.0, "ci_high": 0.0} for m in models}
    for m in models:
        if len(per_item_scores[m]) != n_items:
            raise ValueError(f"Model {m} has {len(per_item_scores[m])} items, expected {n_items}")

    rng = random.Random(seed)
    draws: dict[str, list[float]] = {m: [] for m in models}
    for _ in range(n_draws):
        idxs = [rng.randrange(n_items) for _ in range(n_items)]
        for m in models:
            arr = per_item_scores[m]
            draws[m].append(sum(arr[i] for i in idxs) / n_items)

    lo_idx = max(0, int((alpha / 2.0) * n_draws))
    hi_idx = min(n_draws - 1, int((1.0 - alpha / 2.0) * n_draws) - 1)
    out: dict[str, dict[str, float]] = {}
    for m in models:
        s = sorted(draws[m])
        out[m] = {
            "mean": round(st.mean(per_item_scores[m]), _ROUND),
            "ci_low": round(s[lo_idx], _ROUND),
            "ci_high": round(s[hi_idx], _ROUND),
        }
    return out
