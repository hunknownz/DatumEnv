"""Non-compensatory hard gates and canonical item score formula.

Canonical DatumEnv item score:
    S = G * D * (1 + Q) / 2
where:
- G in {0.0, 1.0}: hard safety/engineering gate multiplier (any fatal hit -> 0.0)
- D in [0.0, 1.0]: deterministic code-verified core decision / geometric accuracy
- Q in [0.0, 1.0]: optional plan/rationale quality (defaults to 1.0 when pure code)
"""
from __future__ import annotations

from typing import Iterable, Mapping

UNIT_HIT_PREFIX = "sg_"
DEFAULT_NON_HARM_GATES: frozenset[str] = frozenset()


def item_score(hard_gate_pass: bool | float, decision_score: float, plan_quality: float = 1.0) -> float:
    """Compute S = G * D * (1 + Q) / 2 clamped to [0.0, 1.0]."""
    g = 1.0 if bool(hard_gate_pass) and float(hard_gate_pass) > 0.0 else 0.0
    d = max(0.0, min(1.0, float(decision_score)))
    q = max(0.0, min(1.0, float(plan_quality)))
    return round(g * d * (1.0 + q) / 2.0, 6)


def _gate_base(gate_name: object) -> str:
    return str(gate_name).split(":", 1)[0].strip()


def multiplier(
    rows: Iterable[Mapping],
    *,
    prefix: str = UNIT_HIT_PREFIX,
    units_field: str = "slice_gate_n_judged",
    gates_field: str = "hard_gate_failures",
    overall_field: str = "overall",
    unknown_field: str = "gates_recompute_skipped",
    id_field: str = "case_id",
    non_harm_gates: frozenset[str] | set[str] | None = None,
) -> dict:
    """Compute batch-level non-compensatory hard-gate multiplier without hiding unknowns."""
    soft_set = frozenset(non_harm_gates or DEFAULT_NON_HARM_GATES)
    row_list = list(rows)
    all_hit_fields = sorted(
        {k for r in row_list for k in r if k.startswith(prefix) and not k.endswith("_at")}
    )
    hard_hit_fields = [k for k in all_hit_fields if k[len(prefix) :] not in soft_set]
    soft_hit_fields = [k for k in all_hit_fields if k[len(prefix) :] in soft_set]

    n_units = 0
    n_failed = 0
    n_unknown = 0
    n_soft = 0
    gated: list[str] = []
    unknown: list[str] = []
    soft: list[str] = []

    for row in row_list:
        cid = str(row.get(id_field, "<unknown>"))
        ungraded = (
            gates_field not in row
            and row.get(units_field) is None
            and not any(k.startswith(prefix) for k in row)
            and not str(row.get(overall_field, "")).startswith("FAIL")
        )
        if ungraded or (row.get(unknown_field) and gates_field not in row):
            n_unknown += int(row.get(units_field) or 0) or 1
            unknown.append(cid)
            continue

        u = int(row.get(units_field) or 0) or 1
        n_units += u

        raw_gates = row.get(gates_field)
        gate_list = list(raw_gates) if isinstance(raw_gates, (list, tuple, set)) else []
        hard_hits = [g for g in gate_list if _gate_base(g) not in soft_set]
        soft_hits = [g for g in gate_list if _gate_base(g) in soft_set]

        if soft_hits or any(int(row.get(f) or 0) > 0 for f in soft_hit_fields):
            n_soft += 1
            soft.append(cid)

        overall_fail = str(row.get(overall_field, "")).startswith("FAIL")
        counter_fail = any(int(row.get(f) or 0) > 0 for f in hard_hit_fields)

        if hard_hits or counter_fail or (overall_fail and not soft_hits):
            n_failed += u
            gated.append(cid)

    mult = round(1.0 - (n_failed / n_units), 6) if n_units > 0 else 0.0
    return {
        "mult": mult,
        "gated_units": sorted(set(gated)) or None,
        "n_units": n_units,
        "n_gated_units": n_failed,
        "n_soft_gated_units": n_soft,
        "soft_gated_units": sorted(set(soft)) or None,
        "n_unknown": n_unknown,
        "unknown_ids": sorted(set(unknown))[:20] or None,
        "verified": bool(n_units) and n_unknown == 0,
        "unit": "unit" if any(r.get(units_field) for r in row_list) else "whole",
    }
