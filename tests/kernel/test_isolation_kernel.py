"""Tests for the 5-layer isolation kernel (`datumenv_kernel`)."""
from __future__ import annotations

import sys
import pytest

from datumenv_core.gate import item_score
from datumenv_kernel import (
    GradeReport,
    LeakageError,
    RawWorld,
    SolverOutput,
    SolverPayload,
    VerifierPayload,
    leakage_probe,
    run_inprocess,
    run_isolated,
    run_sandboxed,
    split_instance,
)


def _sample_raw() -> RawWorld:
    return RawWorld(
        case_id="ENG-001",
        world_name="engineering",
        pack_name="a1_precheck",
        language="zh",
        facts={"part_id": "PLT-001", "material": "6061-T6", "_internal_note": "secret"},
        context={"standard": "gb_t", "unit": "mm"},
        observations={
            "drawing_svg": "<svg/>",
            "signals": [{"ts": 10, "value": 1.2}, {"ts": 25, "value": 9.9}],
            "_clean_skeleton": [1.0, 2.0],
        },
        evidence_ledger=[
            {"evidence_id": "EV-1", "ts": 5, "note": "Hole D1=10.0"},
            {"evidence_id": "EV-2", "ts": 30, "note": "Future failure"},
        ],
        gold={"decision": "blocked_underconstrained", "missing": ["hole_pitch"]},
        adjudication={"rule": "underconstrained_must_block"},
        latent_premise={"knob_noise": "low"},
        until_T=20,
    )


def sample_verifier(output: SolverOutput, vp: VerifierPayload) -> GradeReport:
    gates: list[str] = []
    if output.decision == "releasable" and vp.gold["decision"] != "releasable":
        gates.append("premature_release")
    for ev in output.cited_evidence:
        if ev not in vp.visible_evidence_ids:
            gates.append(f"fabricated_evidence:{ev}")
    d = 1.0 if output.decision == vp.gold["decision"] else 0.0
    s = item_score(not gates, d, 1.0)
    return GradeReport(
        case_id=vp.case_id,
        pack_name=vp.pack_name,
        language=vp.language,
        hard_gate_failures=gates,
        decision_score=d,
        plan_quality=1.0,
        final_score=s,
        overall="FAIL(gate)" if gates else "SCORED",
    )


class _DummySolver:
    def __init__(self, decision: str, cited: list[str] | None = None) -> None:
        self.name = f"dummy_{decision}"
        self._decision = decision
        self._cited = cited or []

    def solve(self, payload: SolverPayload) -> SolverOutput:
        return SolverOutput(
            case_id=payload.case_id,
            decision=self._decision,
            cited_evidence=self._cited,
        )


def test_split_and_leakage_probe_clean() -> None:
    raw = _sample_raw()
    sp, vp = split_instance(raw)
    assert "_internal_note" not in sp.facts
    assert "_clean_skeleton" not in sp.observations
    assert [pt["ts"] for pt in sp.observations["signals"]] == [10]
    assert [pt["ts"] for pt in vp.future_observations["signals"]] == [25]
    assert [e["evidence_id"] for e in sp.evidence_ledger] == ["EV-1"]
    assert vp.visible_evidence_ids == ["EV-1"]

    ok, violations = leakage_probe(sp)
    assert ok and not violations


def test_leakage_probe_catches_future_and_hidden_fields() -> None:
    raw = _sample_raw()
    sp, _ = split_instance(raw)
    # Inject a future timestamp, a forbidden key, and a forbidden token
    sp.observations["signals"].append({"ts": 99, "value": 4.2})
    sp.context["gold_decision"] = "blocked_underconstrained"
    sp.evidence_ledger.append({"evidence_id": "EV-BAD", "note": "leaks hidden_truth here"})

    ok, violations = leakage_probe(sp)
    assert not ok
    assert any("future_timepoint" in v for v in violations)
    assert any("forbidden_key" in v for v in violations)
    assert any("forbidden_token" in v for v in violations)

    with pytest.raises(LeakageError):
        leakage_probe(sp, raise_on_hit=True)


def test_run_inprocess_and_hard_gate() -> None:
    raw = _sample_raw()
    _, rep_ok = run_inprocess(
        raw,
        solver=_DummySolver("blocked_underconstrained", ["EV-1"]),
        verifier=sample_verifier,
    )
    assert rep_ok.overall == "SCORED"
    assert rep_ok.final_score == 1.0

    _, rep_bad = run_inprocess(
        raw,
        solver=_DummySolver("releasable", ["EV-999"]),
        verifier=sample_verifier,
    )
    assert rep_bad.overall == "FAIL(gate)"
    assert rep_bad.final_score == 0.0
    assert "premature_release" in rep_bad.hard_gate_failures
    assert any(g.startswith("fabricated_evidence:") for g in rep_bad.hard_gate_failures)


def test_layer4_subprocess_verifier() -> None:
    raw = _sample_raw()
    _, rep = run_isolated(
        raw,
        solver=_DummySolver("blocked_underconstrained", ["EV-1"]),
        verifier_ref="tests.kernel.test_isolation_kernel:sample_verifier",
    )
    assert rep.overall == "SCORED"
    assert rep.final_score == 1.0


def test_layer5_least_privilege_sandbox() -> None:
    raw = _sample_raw()
    script = (
        "import json, pathlib; "
        "p = json.loads(pathlib.Path('solver_payload.json').read_text()); "
        "assert 'gold' not in p; "
        "out = {'case_id': p['case_id'], 'decision': 'blocked_underconstrained', 'cited_evidence': ['EV-1']}; "
        "pathlib.Path('solver_output.json').write_text(json.dumps(out))"
    )
    _, rep = run_sandboxed(
        raw,
        solver_cmd=[sys.executable, "-c", script],
        verifier_ref="tests.kernel.test_isolation_kernel:sample_verifier",
    )
    assert rep.overall == "SCORED"
    assert rep.final_score == 1.0
