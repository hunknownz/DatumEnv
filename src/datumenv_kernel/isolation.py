"""Layers 1 & 2 of isolation: physical split + recursive leakage probe."""
from __future__ import annotations

import copy
from typing import Any, Iterable

from .schema import RawWorld, SolverPayload, VerifierPayload

DEFAULT_FORBIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "gold",
        "gold_label",
        "gold_class",
        "gold_decision",
        "gold_drivers",
        "adjudication",
        "latent_premise",
        "hidden_truth",
        "hidden_defects",
        "hidden_state",
        "ground_truth",
        "expected_answer",
        "future_observations",
    }
)

DEFAULT_FORBIDDEN_TOKENS: tuple[str, ...] = (
    "gold_decision",
    "hidden_truth",
    "latent_premise",
    "adjudication",
    "expected_answer",
)


class LeakageError(RuntimeError):
    """Raised when `SolverPayload` fails any leakage check."""


def _cut_timeline(obj: Any, until_T: int | None) -> tuple[Any, Any]:
    """Split time-indexed lists (`[{"ts": int, ...}]`) into <=T and >T."""
    if until_T is None:
        return copy.deepcopy(obj), {}
    if isinstance(obj, dict):
        vis: dict[str, Any] = {}
        fut: dict[str, Any] = {}
        for k, v in obj.items():
            if (
                isinstance(v, list)
                and v
                and all(isinstance(pt, dict) and "ts" in pt for pt in v)
            ):
                vis[k] = [copy.deepcopy(pt) for pt in v if int(pt["ts"]) <= until_T]
                fut_pts = [copy.deepcopy(pt) for pt in v if int(pt["ts"]) > until_T]
                if fut_pts:
                    fut[k] = fut_pts
            else:
                v_vis, v_fut = _cut_timeline(v, until_T)
                vis[k] = v_vis
                if v_fut:
                    fut[k] = v_fut
        return vis, fut
    return copy.deepcopy(obj), {}


def split_instance(
    raw: RawWorld,
    *,
    until_T: int | None = None,
) -> tuple[SolverPayload, VerifierPayload]:
    """Physically split `RawWorld` into strictly isolated Solver and Verifier payloads."""
    cut_T = until_T if until_T is not None else raw.until_T
    vis_obs, future_from_obs = _cut_timeline(raw.observations, cut_T)

    # Strip any verifier-only underscore-prefixed out-of-band keys defensively
    if isinstance(vis_obs, dict):
        vis_obs = {k: v for k, v in vis_obs.items() if not str(k).startswith("_")}

    vis_ledger: list[dict[str, Any]] = []
    for entry in raw.evidence_ledger:
        ts = entry.get("ts") if "ts" in entry else entry.get("source_timestamp")
        if cut_T is not None and ts is not None and int(ts) > cut_T:
            continue
        cleaned = {k: copy.deepcopy(v) for k, v in entry.items() if not str(k).startswith("_")}
        vis_ledger.append(cleaned)

    visible_ev_ids = [
        str(e["evidence_id"]) for e in vis_ledger if e.get("evidence_id") is not None
    ]

    merged_future = copy.deepcopy(raw.future_observations)
    if isinstance(future_from_obs, dict) and future_from_obs:
        merged_future.update(future_from_obs)

    solver_payload = SolverPayload(
        case_id=raw.case_id,
        world_name=raw.world_name,
        pack_name=raw.pack_name,
        language=raw.language,
        facts={k: copy.deepcopy(v) for k, v in raw.facts.items() if not str(k).startswith("_")},
        context={k: copy.deepcopy(v) for k, v in raw.context.items() if not str(k).startswith("_")},
        observations=vis_obs,
        evidence_ledger=vis_ledger,
        until_T=cut_T,
    )
    verifier_payload = VerifierPayload(
        case_id=raw.case_id,
        world_name=raw.world_name,
        pack_name=raw.pack_name,
        language=raw.language,
        gold=copy.deepcopy(raw.gold),
        adjudication=copy.deepcopy(raw.adjudication),
        latent_premise=copy.deepcopy(raw.latent_premise),
        future_observations=merged_future,
        visible_evidence_ids=visible_ev_ids,
        until_T=cut_T,
    )
    return solver_payload, verifier_payload


def leakage_probe(
    payload: SolverPayload,
    *,
    until_T: int | None = None,
    extra_forbidden_keys: Iterable[str] = (),
    extra_forbidden_tokens: Iterable[str] = (),
    raise_on_hit: bool = False,
) -> tuple[bool, list[str]]:
    """Scan `SolverPayload` recursively for leaked keys, tokens, or future timestamps."""
    cut_T = until_T if until_T is not None else payload.until_T
    forbidden_keys = DEFAULT_FORBIDDEN_KEYS | set(extra_forbidden_keys)
    forbidden_tokens = tuple(DEFAULT_FORBIDDEN_TOKENS) + tuple(extra_forbidden_tokens)
    violations: list[str] = []

    def _walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                ks = str(k)
                sub = f"{path}.{ks}" if path else ks
                if ks.startswith("_") and ks != "_canary":
                    violations.append(f"private_key:{sub}")
                if ks.lower() in forbidden_keys:
                    violations.append(f"forbidden_key:{sub}")
                if cut_T is not None and ks in ("ts", "source_timestamp") and isinstance(v, (int, float)):
                    if v > cut_T:
                        violations.append(f"future_timepoint:{sub}@{v}>{cut_T}")
                _walk(v, sub)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            low = obj.lower()
            for tok in forbidden_tokens:
                if tok and tok.lower() in low:
                    violations.append(f"forbidden_token:{tok}@{path}")

    _walk(
        {
            "facts": payload.facts,
            "context": payload.context,
            "observations": payload.observations,
            "evidence_ledger": payload.evidence_ledger,
        },
        "",
    )

    ok = not violations
    if not ok and raise_on_hit:
        raise LeakageError(f"Leakage detected in {payload.case_id}: {violations}")
    return ok, violations
