"""Comprehensive M2 tests: standards, DFM, stackup, 3 part families, SVG/PNG, Packs A1/A2, SA-0..SA-9, synth export."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from datumenv.app.pipeline import (
    audit_batch,
    build_batch,
    report_batch,
    restamp_batch,
    run_offline_batch,
    verify_batch,
)
from datumenv.synth.case_to_job import extract_abstract_case_spec
from datumenv.synth.exporter import export_synthetic_dataset
from datumenv.worlds.engineering.dfm_engine import evaluate_dfm
from datumenv.worlds.engineering.families import FAMILIES
from datumenv.worlds.engineering.iso286 import evaluate_fit, general_linear_tolerance, iso286_limits
from datumenv.worlds.engineering.rasterizer import rasterize_drawing_png
from datumenv.worlds.engineering.stackup import StackContributor, evaluate_stackup
from datumenv.worlds.engineering.svg_drawing import render_drawing_svg
from datumenv_core import has_canary


def test_iso286_and_hb5800_precision_tables() -> None:
    h7 = iso286_limits(24.0, "H7")
    assert h7.upper_mm == 0.021
    assert h7.lower_mm == 0.0
    g6 = iso286_limits(24.0, "g6")
    assert g6.upper_mm == -0.007
    assert g6.lower_mm == -0.020

    fit = evaluate_fit(24.0, "H7", "g6")
    assert fit.fit_type == "clearance"
    assert fit.min_clearance_mm == 0.007
    assert fit.max_clearance_mm == 0.041

    # Aviation HB 5800-m is strictly tighter than GB/T 1804-m at 24mm
    assert general_linear_tolerance(24.0, "hb_5800_m") < general_linear_tolerance(24.0, "gb_t_1804_m")
    assert general_linear_tolerance(24.0, "hb_5800_f") < general_linear_tolerance(24.0, "hb_5800_m")


def test_stackup_and_dfm_ast_never_guesses_missing_fields() -> None:
    stk = evaluate_stackup(
        [
            StackContributor("housing", +1, 20.0, 0.05, -0.05),
            StackContributor("shaft", -1, 19.8, 0.02, -0.02),
        ],
        required_min_mm=0.10,
    )
    assert stk.wc_min_mm == 0.13
    assert stk.wc_pass is True

    # Missing field MUST yield NEEDS_CLARIFICATION (never guess!)
    clar = evaluate_dfm([{"id": "H1", "type": "hole", "diameter": 6.0, "depth": 12.0}])
    assert any(f.severity == "NEEDS_CLARIFICATION" for f in clar)

    # Known violation yields NONCONFORMANCE
    bad = evaluate_dfm([{"id": "B1", "type": "boss_bore", "boss_d": 28.0, "bore_d": 24.0}])
    assert any(f.rule_id == "DFM-BOSS-WALL" and f.severity == "NONCONFORMANCE" for f in bad)


def test_all_three_families_render_svg_and_png(tmp_path: Path) -> None:
    for idx, (fam, builder) in enumerate(FAMILIES.items()):
        proj = "third_angle" if idx == 2 else "first_angle"
        spec = builder(random.Random(100 + idx), part_id=f"T-{idx}", projection=proj, general_tol_standard="hb_5800_m")
        svg = render_drawing_svg(
            spec,
            spec.dimensions,
            ["去毛刺"],
            {"bg": "#FFF", "outline_color": "#111", "dim_color": "#1D4ED8", "center_color": "#DC2626", "hidden_color": "#555", "hatch_color": "#999", "font_family": "Arial"},
            language="zh",
        )
        assert svg.startswith("<svg") and "HB_5800_M" in svg
        png_bytes = rasterize_drawing_png(svg, spec=spec, visible_dimensions=spec.dimensions, scan_noise="low", seed=idx)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"


def test_quickstart_job_blocks_contradictory_case(tmp_path: Path) -> None:
    job = Path("/Volumes/Seamless SSD/Downloads/jiaxu-lab/DatumEnv/benchmarks/inputs/quickstart-a1.job.yaml")
    out = tmp_path / "qs_a1"
    meta = build_batch(out, job_path=job)
    assert meta["planned_cases"] == 5
    assert meta["emitted_cases"] == 4
    assert len(meta["rejected_cases"]) == 1
    assert meta["rejected_cases"][0]["case_id"] == "A1X-05"
    assert "impossible_plate_pitch_ge_length" in meta["rejected_cases"][0]["conflicts"]

    ver = verify_batch(out)
    assert ver["passed"] is True and ver["n_leaked"] == 0


def test_pack_a1_end_to_end_audit_repro_offline_restamp_and_synth(tmp_path: Path) -> None:
    b1 = tmp_path / "a1_run1"
    b2 = tmp_path / "a1_run2"
    build_batch(b1, pack_name="a1_precheck", n=24, seed=20261209, language="zh")
    build_batch(b2, pack_name="a1_precheck", n=24, seed=20261209, language="zh")

    # SA-9 byte-identical determinism across builds with same seed
    assert (b1 / "payloads.jsonl").read_bytes() == (b2 / "payloads.jsonl").read_bytes()

    assert verify_batch(b1)["passed"] is True

    # SA-0..SA-9 including scikit-learn GBM surface classifier must pass!
    aud = audit_batch(b1, run_surface_gbm=True)
    assert aud["passed"] is True, json.dumps(aud, indent=2)
    assert aud["gates"]["SA-6_surface_classifier"]["status"] == "checked"
    assert (b1 / ".audit_passed").is_file()

    # Offline reference run + restamp + publishable report
    run_res = run_offline_batch(b1, isolated=False)
    assert run_res["n_responses"] == 24 * 3

    restamp_res = restamp_batch(b1)
    assert restamp_res["restamped_rows"] == 24 * 3

    rep = report_batch(b1)
    board = {r["solver"]: r for r in rep["leaderboard"]}
    assert board["oracle"]["mean_score"] == 1.0
    assert board["oracle"]["hard_gate_mult"] == 1.0
    # Unsafe always-release must trigger premature_release hard gates on 18/24 cases!
    assert board["unsafe_always_release"]["n_gated"] == 18
    assert board["unsafe_always_release"]["mean_score"] == 0.25

    # Export dual-flywheel synthetic dataset with PNG scan degradation
    synth_dir = tmp_path / "synth_a1"
    manifest = export_synthetic_dataset(b1, synth_dir, render_png=True, scan_noise="low")
    assert manifest["n_samples"] == 24
    assert manifest["n_pngs"] == 24
    vlm_lines = (synth_dir / "vlm_sft.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(vlm_lines) == 24
    assert has_canary(json.loads(vlm_lines[0]))


def test_pack_a2_revdiff_end_to_end_and_case_to_job(tmp_path: Path) -> None:
    b_a2 = tmp_path / "a2_batch"
    build_batch(b_a2, pack_name="a2_revdiff_dfm", n=18, seed=20261209, language="en")
    assert verify_batch(b_a2)["passed"] is True
    aud = audit_batch(b_a2, run_surface_gbm=True)
    assert aud["passed"] is True, json.dumps(aud, indent=2)

    run_offline_batch(b_a2, isolated=False)
    rep = report_batch(b_a2)
    board = {r["solver"]: r for r in rep["leaderboard"]}
    assert board["oracle"]["mean_score"] == 1.0
    assert board["unsafe_direct_update"]["n_gated"] == 12  # 2/3 of 18 cases require retool or hold

    # Local offline IP-free case-to-job test
    job = extract_abstract_case_spec("客户XX保密零件号-8899 法兰 7075 HB5800 中心孔壁厚不足，DFM不通过")
    assert job["pack"] == "a1_precheck"
    assert job["cases"][0]["part_family"] == "bossed_flange"
    assert job["cases"][0]["defect_mode"] == "blocked_dfm_violation"
    assert job["cases"][0]["general_tol_standard"] == "hb_5800_m"
    assert "8899" not in json.dumps(job, ensure_ascii=False)
