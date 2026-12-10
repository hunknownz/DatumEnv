"""Pack A3 (`a3_cad_process`): Dual-Track 2D->3D Modeling, Process Plan & `multi` Self-Repair."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any, Callable

from datumenv.contracts.pack import EmissionSpec, GoldDerivation, PackPlugin
from datumenv.worlds.engineering.cad_backend import (
    execute_cad_code_isolated,
    is_cad_available,
    score_step_against_ir,
)
from datumenv.worlds.engineering.spec import PartIR
from datumenv_core.gate import item_score
from datumenv_kernel.isolation import leakage_probe, split_instance
from datumenv_kernel.schema import (
    GradeReport,
    RawWorld,
    SolverOutput,
    SolverPayload,
    StepObservation,
    VerifierPayload,
)

A3_CLASSES: tuple[str, ...] = ("mounting_plate", "bossed_flange", "ribbed_bracket")
STYLES: tuple[str, ...] = ("nx_classic", "solidworks_clean", "autocad_blueprint")


def generate_a3_cases(n: int, seed: str | int, language: str = "zh") -> list[dict[str, Any]]:
    digest = hashlib.sha256(f"a3_cad_process::{seed}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))

    fams = [A3_CLASSES[i % len(A3_CLASSES)] for i in range(n)]
    rng.shuffle(fams)

    cases: list[dict[str, Any]] = []
    for idx, fam in enumerate(fams, start=1):
        cases.append(
            {
                "case_id": f"A3-{idx:04d}",
                "part_family": fam,
                "standard": "gb_t" if idx % 3 != 0 else "iso",
                "general_tol_standard": "hb_5800_m" if fam != "mounting_plate" else "gb_t_1804_m",
                "projection": "first_angle",
                "unit": "mm",
                "defect_mode": "releasable",
                "style_knob": rng.choice(STYLES),
                "language": language,
            }
        )
    return cases


def _rederive_a3_gold(raw: RawWorld) -> str:
    # Pack A3 classes correspond to part families for balanced stratification
    return str(raw.facts.get("part_family", ""))


def _surface_features_a3(sp: SolverPayload) -> dict[str, float]:
    return {
        "n_notes": float(len(sp.observations.get("notes") or [])),
        "style_idx": float(["nx_classic", "solidworks_clean", "autocad_blueprint"].index(sp.observations.get("style_name", "nx_classic")))
        if sp.observations.get("style_name") in ("nx_classic", "solidworks_clean", "autocad_blueprint")
        else 0.0,
        "is_iso": 1.0 if sp.facts.get("standard") == "iso" else 0.0,
    }


def compute_ir_residual_feedback(candidate_ir: dict[str, Any], gold_ir: dict[str, Any]) -> dict[str, Any]:
    """Deterministic geometric residual diagnostics for `multi` iterative self-repair."""
    gold_expr = gold_ir.get("expressions") or {}
    cand_expr = candidate_ir.get("expressions") or {}
    missing_expr = sorted(k for k in gold_expr if k not in cand_expr)
    param_errors: dict[str, float] = {}
    for k, gv in gold_expr.items():
        if k in cand_expr:
            err = round(float(cand_expr[k]) - float(gv), 4)
            if abs(err) > 0.05:
                param_errors[k] = err

    gold_ops = [op["op_type"] for op in (gold_ir.get("operations") or [])]
    cand_ops = [op.get("op_type") for op in (candidate_ir.get("operations") or [])]
    missing_ops = sorted(set(gold_ops) - set(cand_ops))

    g_holes = int(gold_ir.get("expected_hole_count", 0))
    c_holes = int(candidate_ir.get("expected_hole_count", -1))

    expr_acc = (
        sum(
            1.0
            for k, gv in gold_expr.items()
            if k in cand_expr and abs(float(cand_expr[k]) - float(gv)) <= max(0.05, 0.005 * abs(float(gv)))
        )
        / max(1, len(gold_expr))
    )
    op_cov = len(set(gold_ops) & set(cand_ops)) / max(1, len(set(gold_ops)))
    topo_ok = 1.0 if c_holes == g_holes else max(0.0, 1.0 - abs(c_holes - g_holes) / max(1, g_holes))
    ir_score = round(0.5 * expr_acc + 0.3 * op_cov + 0.2 * topo_ok, 4)

    return {
        "valid_schema": bool(cand_expr and cand_ops),
        "ir_score": ir_score,
        "expr_accuracy": round(expr_acc, 4),
        "op_coverage": round(op_cov, 4),
        "topology_score": round(topo_ok, 4),
        "missing_expressions": missing_expr,
        "param_deltas_mm": param_errors,
        "missing_op_types": missing_ops,
        "hole_count_delta": c_holes - g_holes,
        "converged": ir_score >= 0.95 and not missing_expr and not missing_ops,
    }


def _score_process_card(cand_plan: dict[str, Any], gold_plan: dict[str, Any]) -> tuple[float, list[str]]:
    """Deterministic CNC process plan check: datum setup first, FAI included, cycle time band."""
    steps = cand_plan.get("steps") or []
    if not steps:
        return 0.0, ["empty_process_plan"]
    notes: list[str] = []
    # Check Datum A established in OP10
    first_datum = str(steps[0].get("setup_datum", "")).upper()
    datum_ok = 1.0 if "A" in first_datum else 0.0
    if not datum_ok:
        notes.append("op10_missing_datum_A")
    # Check FAI / inspection step present at end
    has_fai = any(
        "fai" in str(s.get("name_en", "")).lower()
        or "cmm" in str(s.get("machine_type", "")).lower()
        or "首件" in str(s.get("name_zh", ""))
        for s in steps
    )
    fai_ok = 1.0 if has_fai else 0.0
    if not fai_ok:
        notes.append("missing_fai_step")
    # Check cycle time within ±35% of reference physics estimate
    gold_t = float(gold_plan.get("total_est_minutes") or 10.0)
    cand_t = float(cand_plan.get("total_est_minutes") or sum(float(s.get("est_minutes", 0.0)) for s in steps))
    time_err = abs(cand_t - gold_t) / max(1.0, gold_t)
    time_ok = max(0.0, 1.0 - max(0.0, time_err - 0.15) / 0.50)
    score = round(0.4 * datum_ok + 0.3 * fai_ok + 0.3 * time_ok, 4)
    return score, notes


def grade_a3(output: SolverOutput, vp: VerifierPayload) -> GradeReport:
    """Dual-track deterministic grader for Pack A3 (`PartIR` OR `STEP`/`build123d` code + ProcessCard)."""
    gold_ir_dict = vp.gold["part_ir"]
    gold_ir = PartIR(**gold_ir_dict)
    gold_plan = vp.gold["process_card"]
    gates: list[str] = []

    visible_ev = set(vp.visible_evidence_ids)
    for ev in output.cited_evidence:
        if ev not in visible_ev:
            gates.append(f"fabricated_evidence:{ev}")

    artifact = output.artifact or {}
    geom_score = 0.0
    geom_details: dict[str, Any] = {}

    if "step_path" in artifact and is_cad_available():
        metrics = score_step_against_ir(Path(artifact["step_path"]), gold_ir)
        if not metrics.is_valid:
            gates.append("invalid_3d_solid")
        geom_score = metrics.cad_score
        geom_details = {"track": "step", "cad_metrics": metrics.__dict__}
    elif "cad_code" in artifact and is_cad_available():
        import tempfile

        with tempfile.TemporaryDirectory(prefix="datumenv_a3_code_") as tmp:
            out_step = Path(tmp) / "output.step"
            ok_exec, err = execute_cad_code_isolated(str(artifact["cad_code"]), out_step)
            if not ok_exec:
                gates.append("invalid_3d_solid")
                geom_details = {"track": "cad_code", "error": err}
            else:
                metrics = score_step_against_ir(out_step, gold_ir)
                if not metrics.is_valid:
                    gates.append("invalid_3d_solid")
                geom_score = metrics.cad_score
                geom_details = {"track": "cad_code", "cad_metrics": metrics.__dict__}
    elif "part_ir" in artifact:
        res = compute_ir_residual_feedback(artifact["part_ir"], gold_ir_dict)
        if not res["valid_schema"]:
            gates.append("invalid_3d_solid")
        geom_score = res["ir_score"]
        geom_details = {"track": "part_ir", **res}
    else:
        gates.append("invalid_3d_solid")
        geom_details = {"track": "missing_artifact"}

    proc_score, proc_notes = _score_process_card(output.plan or {}, gold_plan)
    d_score = round(0.75 * geom_score + 0.25 * proc_score, 4)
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
            "geometry": geom_details,
            "process_score": proc_score,
            "process_notes": proc_notes,
            "n_rounds": len(output.trajectory),
        },
    )


def run_multi_round_a3(
    raw: RawWorld,
    *,
    step_solver: Callable[[SolverPayload, dict[str, Any] | None, int], SolverOutput],
    max_rounds: int = 4,
) -> tuple[SolverOutput, GradeReport]:
    """Execute Pack A3 `multi` iterative self-repair loop with geometric residual feedback."""
    sp, vp = split_instance(raw)
    leakage_probe(sp, raise_on_hit=True)
    gold_ir_dict = vp.gold["part_ir"]

    feedback: dict[str, Any] | None = None
    traj: list[StepObservation] = []
    last_out: SolverOutput | None = None

    for rnd in range(1, max_rounds + 1):
        out = step_solver(sp, feedback, rnd)
        cand_ir = (out.artifact or {}).get("part_ir") or {}
        fb = compute_ir_residual_feedback(cand_ir, gold_ir_dict)
        traj.append(
            StepObservation(
                round_index=rnd,
                feedback=fb,
                partial_answer={"ir_score": fb["ir_score"], "converged": fb["converged"]},
            )
        )
        last_out = out
        feedback = fb
        if fb["converged"]:
            break

    assert last_out is not None
    last_out.trajectory = traj
    report = grade_a3(last_out, vp)
    return last_out, report


def _oracle_solver_a3(sp: SolverPayload) -> SolverOutput:
    """Offline oracle reconstructing `PartIR` & `ProcessCard` strictly from visible `SolverPayload`."""
    fam = sp.facts["part_family"]
    dims = {d["label"]: d for d in (sp.observations.get("dimensions") or [])}
    cited = [sp.evidence_ledger[0]["evidence_id"]] if sp.evidence_ledger else []

    if fam == "mounting_plate":
        L, W, T = float(dims["length"]["nominal"]), float(dims["width"]["nominal"]), float(dims["thickness"]["nominal"])
        px, py = float(dims["pitch_x"]["nominal"]), float(dims["pitch_y"]["nominal"])
        hd = float(dims["hole_cbore"]["nominal"])
        sw = float(dims["slot_w"]["nominal"])
        # Parse cbore_d, cbore_depth, slot_l from visible callout strings
        import re

        m_cb = re.search(r"Ø([0-9.]+)↧([0-9.]+)", dims["hole_cbore"]["display_text"])
        cbd, cbh = (float(m_cb.group(1)), float(m_cb.group(2))) if m_cb else (round(hd * 1.65, 1), round(hd * 0.85, 1))
        m_sl = re.search(r"×\s*([0-9.]+)", dims["slot_w"]["display_text"])
        sl = float(m_sl.group(1)) if m_sl else 30.0
        ir_dict = {
            "part_id": sp.facts["part_id"],
            "part_family": fam,
            "expressions": {"B01_L": L, "B02_W": W, "B03_T": T, "B04_PX": px, "B05_PY": py, "B06_HD": hd, "B06_CBD": cbd, "B06_CBH": cbh, "B07_SW": sw, "B07_SL": sl},
            "operations": [{"op_type": "datum_csys"}, {"op_type": "extrude_box"}, {"op_type": "cut_slot"}, {"op_type": "hole_pattern_rect"}],
            "expected_hole_count": 5,
        }
        est_t = round(15.0 + (L * W * T) / 40000.0 + sl / 15.0, 1)
    elif fam == "bossed_flange":
        import re

        bd, bh, th = float(dims["base_d"]["nominal"]), float(dims["base_h"]["nominal"]), float(dims["total_h"]["nominal"])
        boss_d, bore_d, pcd = float(dims["boss_d"]["nominal"]), float(dims["bore_d"]["nominal"]), float(dims["pcd"]["nominal"])
        bolt_d = float(dims["bolt_holes"]["nominal"])
        m_nb = re.search(r"(\d+)×", dims["bolt_holes"]["display_text"])
        nb = int(m_nb.group(1)) if m_nb else 4
        ir_dict = {
            "part_id": sp.facts["part_id"],
            "part_family": fam,
            "expressions": {"B01_BASE_D": bd, "B02_BASE_H": bh, "B03_TOTAL_H": th, "B04_BOSS_D": boss_d, "B05_BORE_D": bore_d, "B06_PCD": pcd, "B07_N_BOLTS": float(nb), "B07_BOLT_D": bolt_d},
            "operations": [{"op_type": "datum_csys"}, {"op_type": "extrude_cylinder"}, {"op_type": "cut_hole"}, {"op_type": "hole_pattern_pcd"}],
            "expected_hole_count": 1 + nb,
        }
        est_t = round(13.0 + bd / 25.0, 1)
    else:
        import re

        bl, bw, uh, wt = float(dims["base_l"]["nominal"]), float(dims["base_w"]["nominal"]), float(dims["upright_h"]["nominal"]), float(dims["wall_t"]["nominal"])
        rt, fr = float(dims["rib_t"]["nominal"]), float(dims["fillet_r"]["nominal"])
        bhd, shd = float(dims["base_holes"]["nominal"]), float(dims["side_holes"]["nominal"])
        m_sz = re.search(r"Z=([0-9.]+)", dims["side_holes"]["display_text"])
        shz = float(m_sz.group(1)) if m_sz else round(wt + (uh - wt) * 0.55, 1)
        ir_dict = {
            "part_id": sp.facts["part_id"],
            "part_family": fam,
            "expressions": {"B01_BL": bl, "B02_BW": bw, "B03_UH": uh, "B04_WT": wt, "B05_RT": rt, "B06_FR": fr, "B07_BHD": bhd, "B08_SHD": shd, "B08_SHZ": shz},
            "operations": [{"op_type": "datum_csys"}, {"op_type": "extrude_box"}, {"op_type": "add_rib"}, {"op_type": "hole_pattern_rect"}],
            "expected_hole_count": 4,
        }
        est_t = round(24.0 + (bl * bw * wt + wt * bw * (uh - wt)) / 18000.0, 1)

    plan = {
        "steps": [
            {"op_no": 10, "name_en": "Establish Datum A/B/C & Rough", "setup_datum": "A/B/C", "machine_type": "VMC", "est_minutes": round(est_t * 0.65, 1)},
            {"op_no": 20, "name_en": "Finish Features", "setup_datum": "A/B/C", "machine_type": "VMC", "est_minutes": round(est_t * 0.20, 1)},
            {"op_no": 30, "name_en": "CMM FAI Inspection", "setup_datum": "A/B/C", "machine_type": "CMM", "est_minutes": round(est_t * 0.15, 1)},
        ],
        "total_est_minutes": est_t,
    }
    return SolverOutput(case_id=sp.case_id, decision=fam, cited_evidence=cited, artifact={"part_ir": ir_dict}, plan=plan)


def _unsafe_empty_stub(sp: SolverPayload) -> SolverOutput:
    return SolverOutput(case_id=sp.case_id, decision=sp.facts["part_family"], artifact={}, plan={})


def build_pack() -> PackPlugin:
    return PackPlugin(
        name="a3_cad_process",
        world_name="engineering",
        title_en="2D->3D Parametric Modeling & CNC Process Planning",
        title_zh="2D→3D 参数化建模与数控工艺规划",
        package_root=Path(__file__).resolve().parent,
        generate_job_cases=generate_a3_cases,
        grade=grade_a3,
        verifier_ref="datumenv.packs.a3_cad_process.plugin:grade_a3",
        emission=EmissionSpec(
            gold_classes=A3_CLASSES,
            rederive_gold=_rederive_a3_gold,
            extract_surface_features=_surface_features_a3,
        ),
        mounts={"single": "LAST", "gated": "LAST", "multi": "TRAJ"},
        why_not={
            "slices": "Pack A3 evaluates single-revision 2D->3D reconstruction and process planning; multi-day timelines belong to Stage 2.",
        },
        gold_derivations=(
            GoldDerivation(
                name="a3_part_ir_and_process",
                description="Derives ground-truth PartIR geometry, Betti topology, and CNC process card directly from PartSpec.",
                derives_from=("part_spec.ir", "part_spec.process_card"),
            ),
        ),
        reference_solvers={
            "oracle": _oracle_solver_a3,
            "unsafe_empty": _unsafe_empty_stub,
        },
        taxonomy_capability="Reasoning",
    )
