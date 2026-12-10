"""Typed isolation boundary contracts for DatumEnv."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class RawWorld:
    """Complete synthetic world including hidden truth.

    Only `isolation.split_instance` may touch `RawWorld`; it is NEVER passed
    to any solver or agent.
    """

    case_id: str
    world_name: str
    pack_name: str
    language: str
    facts: dict[str, Any]
    context: dict[str, Any]
    observations: dict[str, Any]
    evidence_ledger: list[dict[str, Any]]
    # ---- Verifier-only hidden fields (NEVER enter SolverPayload) ----
    gold: dict[str, Any]
    adjudication: dict[str, Any]
    latent_premise: dict[str, Any] = field(default_factory=dict)
    future_observations: dict[str, Any] = field(default_factory=dict)
    until_T: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SolverPayload:
    """Everything handed to the solver -- strictly visible, zero gold fields."""

    case_id: str
    world_name: str
    pack_name: str
    language: str
    facts: dict[str, Any]
    context: dict[str, Any]
    observations: dict[str, Any]
    evidence_ledger: list[dict[str, Any]]
    until_T: int | None = None

    def dumps(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SolverPayload":
        return cls(**data)


@dataclass
class VerifierPayload:
    """Verifier-only payload -- hidden truth, future streams, and adjudication."""

    case_id: str
    world_name: str
    pack_name: str
    language: str
    gold: dict[str, Any]
    adjudication: dict[str, Any]
    latent_premise: dict[str, Any] = field(default_factory=dict)
    future_observations: dict[str, Any] = field(default_factory=dict)
    visible_evidence_ids: list[str] = field(default_factory=list)
    until_T: int | None = None

    def dumps(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VerifierPayload":
        return cls(**data)


@dataclass
class StepObservation:
    """One interaction turn recorded during `gated` or `multi` execution."""

    round_index: int
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    feedback: dict[str, Any] = field(default_factory=dict)
    partial_answer: dict[str, Any] = field(default_factory=dict)


@dataclass
class SolverOutput:
    """Canonical structured answer emitted by a solver or agent."""

    case_id: str
    decision: str
    findings: list[dict[str, Any]] = field(default_factory=list)
    cited_evidence: list[str] = field(default_factory=list)
    artifact: dict[str, Any] = field(default_factory=dict)
    plan: dict[str, Any] = field(default_factory=dict)
    escalation_required: bool = False
    raw_response: str = ""
    trajectory: list[StepObservation] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def dumps(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SolverOutput":
        d = dict(data)
        traj = [
            StepObservation(**t) if isinstance(t, dict) else t
            for t in (d.get("trajectory") or [])
        ]
        d["trajectory"] = traj
        return cls(**d)


@dataclass
class GradeReport:
    """Deterministic grading output from a verifier."""

    case_id: str
    pack_name: str
    language: str
    hard_gate_failures: list[str]
    decision_score: float
    plan_quality: float
    final_score: float
    overall: str  # "FAIL(gate)" | "SCORED"
    details: dict[str, Any] = field(default_factory=dict)
    judge_errors: list[str] = field(default_factory=list)
    judging_sha16: str = ""
    world_sha16: str = ""

    def dumps(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GradeReport":
        return cls(**data)
