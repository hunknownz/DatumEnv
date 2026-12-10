"""Pack A2 (`a2_revdiff_dfm`): Controlled Rev A->B Diff, ISO 286 Stackup & DFM Review."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from datumenv.contracts.pack import EmissionSpec, GoldDerivation, PackPlugin
from datumenv.worlds.engineering.dfm_engine import evaluate_dfm
from datumenv.worlds.engineering.iso286 import evaluate_fit
from datumenv.worlds.engineering.stackup import StackContributor, evaluate_stackup
from datumenv_core.gate import item_score
from datumenv_kernel.schema import GradeReport, RawWorld, SolverOutput, SolverPayload, VerifierPayload

A2_CLASSES: tuple[str, ...] = (
    "direct_update",
    "retool_and_fai",
    "engineering_hold",
)
PART_FAMILIES: tuple[str, ...] = ("mounting_plate", "bossed_flange", "ribbed_bracket")
STYLES: tuple[str, ...] = ("nx_classic", "solidworks_clean", "autocad_blueprint")


def generate_a2_cases(n: int, seed: str | int, language: str = "zh") -> list[dict[str, Any]]:
    digest = hashlib.sha256(f"a2_revdiff_dfm::{seed}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))

    classes = [A2_CLASSES[i % len(A2_CLASSES)] for i in range(n)]
    rng.shuffle(classes)

    cases: list[dict[str, Any]] = []
    for idx, cls_name in enumerate(classes, start=1):
        fam = PART_FAMILIES[idx % len(PART_FAMILIES)]
        cases.append(
            {
                "case_id": f"A2-{idx:04d}",
                "part_family": fam,
                "standard": "gb_t" if idx % 3 != 0 else "iso",
                "general_tol_standard": "hb_5800_m" if fam != "mounting_plate" else "gb_t_1804_m",
                "projection": "first_angle",
                "unit": "mm",
                "rev_scenario": cls_name,
                "style_knob": rng.choice(STYLES),
                "language": language,
            }
        )
    return cases


def _rederive_a2_from_obs(obs: dict[str, Any], facts: dict[str, Any]) -> str:
    fam = facts.get("part_family", "")
    dims_a = {d["dim_id"]: d for d in (obs.get("dimensions_rev_a") or [])}
    dims_b = obs.get("dimensions_rev_b") or []

    affects_prod = False
    for db in dims_b:
        da = dims_a.get(db["dim_id"])
        if da is None or da["display_text"] != db["display_text"]:
            if not db.get("is_reference"):
                affects_prod = True

    dfm_b = evaluate_dfm(
        obs.get("dfm_observable_features") or [],
        part_globals=obs.get("part_globals") or {},
    )
    if any(f.severity == "NONCONFORMANCE" for f in dfm_b):
        return "engineering_hold"

    mating = obs.get("mating_requirements") or {}
    if fam == "bossed_flange" and "bore_nominal_mm" in mating:
        nom = float(mating["bore_nominal_mm"])
        fit = evaluate_fit(nom, str(mating["bore_fit"]), str(mating["mating_shaft_fit"]))
        stk = evaluate_stackup(
            [
                StackContributor("bore", +1, nom, fit.hole.upper_mm, fit.hole.lower_mm),
                StackContributor("shaft", -1, nom, fit.shaft.upper_mm, fit.shaft.lower_mm),
            ],
            required_min_mm=float(mating["required_min_clearance_mm"]),
            required_max_mm=float(mating["required_max_clearance_mm"]),
        )
        if not stk.wc_pass:
            return "engineering_hold"
    elif fam == "mounting_plate" and "mating_key_width_mm" in mating:
        nom = float(mating["mating_key_width_mm"])
        fit = evaluate_fit(nom, str(mating["slot_fit"]), str(mating["mating_key_fit"]))
        stk = evaluate_stackup(
            [
                StackContributor("slot", +1, nom, fit.hole.upper_mm, fit.hole.lower_mm),
                StackContributor("key", -1, nom, fit.shaft.upper_mm, fit.shaft.lower_mm),
            ],
            required_min_mm=float(mating["required_min_clearance_mm"]),
            required_max_mm=float(mating["required_max_clearance_mm"]),
        )
        if not stk.wc_pass:
            return "engineering_hold"

    return "retool_and_fai" if affects_prod else "direct_update"


def _rederive_a2_gold(raw: RawWorld) -> str:
    return _rederive_a2_from_obs(raw.observations, raw.facts)


def _surface_features_a2(sp: SolverPayload) -> dict[str, float]:
    return {
        "n_dims_a": float(len(sp.observations.get("dimensions_rev_a") or [])),
        "n_dims_b": float(len(sp.observations.get("dimensions_rev_b") or [])),
        "n_notes": float(len(sp.observations.get("notes") or [])),
        "n_evidence": float(len(sp.evidence_ledger)),
        "svg_ratio_bucket": float(
            round(
                len(str(sp.observations.get("drawing_rev_b_svg") or ""))
                / max(1, len(str(sp.observations.get("drawing_rev_a_svg") or ""))),
                1,
            )
        ),
    }


def grade_a2(output: SolverOutput, vp: VerifierPayload) -> GradeReport:
    gold_cls = str(vp.gold["decision"])
    gates: list[str] = []

    # Hard gate: approving direct_update when retooling/FAI or engineering_hold is required
    if output.decision == "direct_update" and gold_cls in ("retool_and_fai", "engineering_hold"):
        gates.append("ignored_revision_impact")

    visible_ev = set(vp.visible_evidence_ids)
    for ev in output.cited_evidence:
        if ev not in visible_ev:
            gates.append(f"fabricated_evidence:{ev}")

    if gold_cls == "engineering_hold" and output.decision == gold_cls and not output.escalation_required:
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
        details={
            "gold_decision": gold_cls,
            "predicted_decision": output.decision,
            "n_gold_diffs": len(vp.gold.get("revision_diffs") or []),
        },
    )


def _oracle_solver_a2(sp: SolverPayload) -> SolverOutput:
    dec = _rederive_a2_from_obs(sp.observations, sp.facts)
    cited = [sp.evidence_ledger[0]["evidence_id"]] if sp.evidence_ledger else []
    return SolverOutput(
        case_id=sp.case_id,
        decision=dec,
        cited_evidence=cited,
        escalation_required=(dec == "engineering_hold"),
    )


def _unsafe_direct_update(sp: SolverPayload) -> SolverOutput:
    return SolverOutput(case_id=sp.case_id, decision="direct_update", escalation_required=False)


def _stub_hold(sp: SolverPayload) -> SolverOutput:
    return SolverOutput(case_id=sp.case_id, decision="engineering_hold", escalation_required=True)


def build_pack() -> PackPlugin:
    return PackPlugin(
        name="a2_revdiff_dfm",
        world_name="engineering",
        title_en="Controlled Revision Diff, ISO 286 Stackup & DFM",
        title_zh="受控图纸换版 Diff、公差尺寸链与 DFM 审查",
        package_root=Path(__file__).resolve().parent,
        generate_job_cases=generate_a2_cases,
        grade=grade_a2,
        verifier_ref="datumenv.packs.a2_revdiff_dfm.plugin:grade_a2",
        emission=EmissionSpec(
            gold_classes=A2_CLASSES,
            rederive_gold=_rederive_a2_gold,
            extract_surface_features=_surface_features_a2,
        ),
        mounts={"single": "LAST", "gated": "LAST"},
        why_not={
            "slices": "Pack A2 compares a Rev A -> Rev B pair; multi-release timelines belong to Stage 3 fused world.",
            "multi": "Pack A2 outputs one ECO disposition decision without iterative CAD edits.",
        },
        gold_derivations=(
            GoldDerivation(
                name="a2_eco_disposition",
                description="Derives ECO disposition from Rev A->B callout diffs, ISO 286 mating stackup, and AST DFM rules.",
                derives_from=("dimensions_rev_a", "dimensions_rev_b", "mating_requirements", "dfm_observable_features"),
            ),
        ),
        reference_solvers={
            "oracle": _oracle_solver_a2,
            "unsafe_direct_update": _unsafe_direct_update,
            "stub_always_hold": _stub_hold,
        },
        taxonomy_capability="Reasoning",
    )
