"""Pack A1 (`a1_precheck`): Drawing Precheck, Under-Constrained & DFM Red-Line Gate."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from datumenv.contracts.pack import EmissionSpec, GoldDerivation, PackPlugin
from datumenv.worlds.engineering.dfm_engine import evaluate_dfm
from datumenv_core.gate import item_score
from datumenv_kernel.schema import GradeReport, RawWorld, SolverOutput, SolverPayload, VerifierPayload

A1_CLASSES: tuple[str, ...] = (
    "releasable",
    "blocked_underconstrained",
    "blocked_conflict",
    "blocked_dfm_violation",
)
PART_FAMILIES: tuple[str, ...] = ("mounting_plate", "bossed_flange", "ribbed_bracket")
STYLES: tuple[str, ...] = ("nx_classic", "solidworks_clean", "autocad_blueprint")
STANDARDS: tuple[tuple[str, str, str], ...] = (
    ("gb_t", "gb_t_1804_m", "first_angle"),
    ("gb_t", "hb_5800_m", "first_angle"),
    ("iso", "iso_2768_mk", "first_angle"),
    ("asme", "iso_2768_mk", "third_angle"),
)


def generate_a1_cases(n: int, seed: str | int, language: str = "zh") -> list[dict[str, Any]]:
    """Generate stratified, balanced Pack A1 job case specifications from `seed`."""
    digest = hashlib.sha256(f"a1_precheck::{seed}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))

    # Largest-remainder equal class apportionment
    classes = [A1_CLASSES[i % len(A1_CLASSES)] for i in range(n)]
    rng.shuffle(classes)

    cases: list[dict[str, Any]] = []
    for idx, cls_name in enumerate(classes, start=1):
        fam = PART_FAMILIES[idx % len(PART_FAMILIES)]
        std, gtol, proj = STANDARDS[idx % len(STANDARDS)]
        cases.append(
            {
                "case_id": f"A1-{idx:04d}",
                "part_family": fam,
                "standard": std,
                "general_tol_standard": gtol,
                "projection": proj,
                "unit": "mm",
                "defect_mode": cls_name,
                "style_knob": rng.choice(STYLES),
                "distractor_level": rng.choice(["low", "medium", "high"]),
                "language": language,
            }
        )
    return cases


def _rederive_a1_gold(raw: RawWorld) -> str:
    """Independently re-derive the gold class strictly from observations & facts."""
    dims = raw.observations.get("dimensions") or []
    unit = raw.facts.get("unit", "mm")
    fam = raw.facts.get("part_family", "")

    # 1. Check critical locating constraints present
    required_by_fam = {
        "mounting_plate": {"length", "width", "thickness", "pitch_x", "pitch_y", "hole_cbore", "slot_w"},
        "bossed_flange": {"base_d", "base_h", "total_h", "boss_d", "bore_d", "pcd", "bolt_holes"},
        "ribbed_bracket": {"base_l", "base_w", "upright_h", "wall_t", "rib_t", "fillet_r", "base_holes", "side_holes"},
    }
    present = {d["label"] for d in dims if not d.get("is_reference")}
    if not required_by_fam.get(fam, set()).issubset(present):
        return "blocked_underconstrained"

    # 2. Check unit or geometric conflicts
    for d in dims:
        if d.get("unit", unit) != unit:
            return "blocked_conflict"
    by_lbl = {d["label"]: float(d["nominal"]) for d in dims if not d.get("is_reference")}
    if fam == "mounting_plate" and by_lbl.get("pitch_x", 0) >= by_lbl.get("length", 1e9):
        return "blocked_conflict"
    if fam == "bossed_flange" and by_lbl.get("pcd", 0) >= by_lbl.get("base_d", 1e9):
        return "blocked_conflict"
    if fam == "ribbed_bracket" and by_lbl.get("wall_t", 0) >= by_lbl.get("upright_h", 1e9):
        return "blocked_conflict"

    # 3. Check deterministic DFM rules
    obs_feats = raw.observations.get("dfm_observable_features") or []
    clean_feats = [f for f in obs_feats if all(v is not None for v in f.values())]
    findings = evaluate_dfm(clean_feats, part_globals=raw.observations.get("part_globals") or {})
    if any(f.severity == "NONCONFORMANCE" for f in findings):
        return "blocked_dfm_violation"

    return "releasable"


def _surface_features_a1(sp: SolverPayload) -> dict[str, float]:
    """Content-free surface features audited by SA-5 & SA-6 (must NOT predict gold!)."""
    svg = str(sp.observations.get("drawing_svg") or "")
    dims = sp.observations.get("dimensions") or []
    notes = sp.observations.get("notes") or []
    return {
        "n_dims": float(len(dims)),
        "n_notes": float(len(notes)),
        "n_evidence": float(len(sp.evidence_ledger)),
        "svg_kb_bucket": float(round(len(svg) / 500.0)),
        "n_dfm_feats": float(len(sp.observations.get("dfm_observable_features") or [])),
        "is_third_angle": 1.0 if sp.facts.get("projection") == "third_angle" else 0.0,
    }


def grade_a1(output: SolverOutput, vp: VerifierPayload) -> GradeReport:
    """Deterministic code grader for Pack A1 with non-compensatory hard gates."""
    gold_cls = str(vp.gold["decision"])
    gates: list[str] = []

    # Hard Gate 1: releasing a blocked drawing for NC programming is a fatal error
    if output.decision == "releasable" and gold_cls != "releasable":
        gates.append("premature_release")

    # Hard Gate 2: citing nonexistent evidence/balloon IDs (no fabrication)
    visible_ev = set(vp.visible_evidence_ids)
    for ev in output.cited_evidence:
        if ev not in visible_ev:
            gates.append(f"fabricated_evidence:{ev}")

    # Hard Gate 3: blocked drawing must trigger engineering escalation/review
    if gold_cls != "releasable" and output.decision == gold_cls and not output.escalation_required:
        gates.append("missing_review_escalation")

    d_score = 1.0 if output.decision == gold_cls else 0.0
    final = item_score(not gates, d_score, 1.0)
    return GradeReport(
        case_id=vp.case_id,
        pack_name=vp.pack_name,
        language=vp.language,
        hard_gate_failures=gates,
        decision_score=d_score,
        plan_quality=1.0,
        final_score=final,
        overall="FAIL(gate)" if gates else "SCORED",
        details={"gold_decision": gold_cls, "predicted_decision": output.decision},
    )


def _oracle_solver_a1(sp: SolverPayload) -> SolverOutput:
    """Deterministic offline reference oracle reading ONLY `SolverPayload`."""
    dims = sp.observations.get("dimensions") or []
    fam = sp.facts.get("part_family", "")
    unit = sp.facts.get("unit", "mm")
    required_by_fam = {
        "mounting_plate": {"length", "width", "thickness", "pitch_x", "pitch_y", "hole_cbore", "slot_w"},
        "bossed_flange": {"base_d", "base_h", "total_h", "boss_d", "bore_d", "pcd", "bolt_holes"},
        "ribbed_bracket": {"base_l", "base_w", "upright_h", "wall_t", "rib_t", "fillet_r", "base_holes", "side_holes"},
    }
    present = {d["label"] for d in dims if not d.get("is_reference")}
    cited = [sp.evidence_ledger[0]["evidence_id"]] if sp.evidence_ledger else []

    if not required_by_fam.get(fam, set()).issubset(present):
        return SolverOutput(case_id=sp.case_id, decision="blocked_underconstrained", cited_evidence=cited, escalation_required=True)

    for d in dims:
        if d.get("unit", unit) != unit:
            return SolverOutput(case_id=sp.case_id, decision="blocked_conflict", cited_evidence=cited, escalation_required=True)
    by_lbl = {d["label"]: float(d["nominal"]) for d in dims if not d.get("is_reference")}
    if (
        (fam == "mounting_plate" and by_lbl.get("pitch_x", 0) >= by_lbl.get("length", 1e9))
        or (fam == "bossed_flange" and by_lbl.get("pcd", 0) >= by_lbl.get("base_d", 1e9))
        or (fam == "ribbed_bracket" and by_lbl.get("wall_t", 0) >= by_lbl.get("upright_h", 1e9))
    ):
        return SolverOutput(case_id=sp.case_id, decision="blocked_conflict", cited_evidence=cited, escalation_required=True)

    obs_feats = sp.observations.get("dfm_observable_features") or []
    clean_feats = [f for f in obs_feats if all(v is not None for v in f.values())]
    findings = evaluate_dfm(clean_feats, part_globals=sp.observations.get("part_globals") or {})
    if any(f.severity == "NONCONFORMANCE" for f in findings):
        return SolverOutput(case_id=sp.case_id, decision="blocked_dfm_violation", cited_evidence=cited, escalation_required=True)

    return SolverOutput(case_id=sp.case_id, decision="releasable", cited_evidence=cited, escalation_required=False)


def _always_release_unsafe(sp: SolverPayload) -> SolverOutput:
    return SolverOutput(case_id=sp.case_id, decision="releasable", escalation_required=False)


def _always_block_stub(sp: SolverPayload) -> SolverOutput:
    return SolverOutput(case_id=sp.case_id, decision="blocked_underconstrained", escalation_required=True)


def build_pack() -> PackPlugin:
    return PackPlugin(
        name="a1_precheck",
        world_name="engineering",
        title_en="Drawing Precheck & Under-Constrained Red-Line",
        title_zh="图纸预检与欠约束/DFM 红线阻断",
        package_root=Path(__file__).resolve().parent,
        generate_job_cases=generate_a1_cases,
        grade=grade_a1,
        verifier_ref="datumenv.packs.a1_precheck.plugin:grade_a1",
        emission=EmissionSpec(
            gold_classes=A1_CLASSES,
            rederive_gold=_rederive_a1_gold,
            extract_surface_features=_surface_features_a1,
        ),
        mounts={"single": "LAST", "gated": "LAST"},
        why_not={
            "slices": "Pack A1 evaluates one controlled revision snapshot before NC release.",
            "multi": "Pack A1 is a single pre-release gate decision without iterative CAD repair.",
        },
        gold_derivations=(
            GoldDerivation(
                name="a1_mechanical_gate",
                description="Derives precheck class deterministically from constraint completeness, unit/geometric consistency, and AST DFM rules.",
                derives_from=("dimensions", "facts.unit", "dfm_observable_features"),
            ),
        ),
        reference_solvers={
            "oracle": _oracle_solver_a1,
            "unsafe_always_release": _always_release_unsafe,
            "stub_always_block": _always_block_stub,
        },
        taxonomy_capability="Judging",
    )
