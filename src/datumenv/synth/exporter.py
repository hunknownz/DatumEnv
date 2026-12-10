"""Dual-flywheel synthetic data exporter (`datumenv export-synth`).

Exports audited DatumEnv batches into three ready-to-train / commercial formats:
1. `vlm_sft.jsonl`: Multimodal VLM SFT records aligned with MechVQA taxonomy
   (`Recognition` / `Reasoning` / `Judging`), referencing clean SVG + optional PNG drawings.
2. `structured_full.jsonl`: Full aligned engineering truth (`facts + ControlledRevision + DFM + PartIR + ProcessCard`).
3. `rlvr_tasks.jsonl`: Verifiable RL task tuples (`solver_payload + verifier_ref + gold`) ready for OpenEnv/veRL.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from datumenv.app.pipeline import AUDIT_MARKER_NAME, _load_raw_cases
from datumenv.contracts.pack import PackRegistry
from datumenv.worlds.engineering.rasterizer import rasterize_drawing_png
from datumenv_core import CANARY_STRING, stamp_canary
from datumenv_kernel import split_instance


def _prompt_for_pack(pack_name: str, language: str, case_id: str) -> str:
    if pack_name == "a1_precheck":
        if language == "zh":
            return (
                f"[{case_id}] 请审查该精密机加工零件工程图，判断是否存在欠约束漏标、尺寸/单位冲突或严重 DFM 违规，"
                "给出放行决策（releasable / blocked_underconstrained / blocked_conflict / blocked_dfm_violation）、"
                "引用可见证据 ID 并说明是否需要工程澄清升级。"
            )
        return (
            f"[{case_id}] Inspect this precision-machined part drawing for missing locating constraints, "
            "dimension/unit conflicts, or CNC DFM violations. Output decision "
            "(releasable / blocked_underconstrained / blocked_conflict / blocked_dfm_violation), cited evidence IDs, and escalation flag."
        )
    if pack_name == "a2_revdiff_dfm":
        if language == "zh":
            return (
                f"[{case_id}] 请对比同一受控零件的 Rev A 与 Rev B 工程图及装配要求，识别全部几何与公差变更，"
                "校核 ISO 286 配合尺寸链与 DFM 风险，输出变更处置结论（direct_update / retool_and_fai / engineering_hold）。"
            )
        return (
            f"[{case_id}] Compare Rev A and Rev B drawings with mating requirements, identify all diffs, "
            "verify ISO 286 tolerance stack-up and CNC DFM, and output ECO disposition (direct_update / retool_and_fai / engineering_hold)."
        )
    if language == "zh":
        return (
            f"[{case_id}] 请根据该 2D 工程图输出参数化 3D 特征模型（PartIR 或 STEP）及精加工工艺路线卡（基准装夹顺序、刀具与预估工时）。"
        )
    return (
        f"[{case_id}] Generate the parametric 3D model (PartIR or STEP) and CNC machining process card "
        "(datum setup order, tooling, and estimated cycle time) from this 2D engineering drawing."
    )


def export_synthetic_dataset(
    batch_dir: Path,
    out_dir: Path,
    *,
    render_png: bool = False,
    scan_noise: str = "none",
    require_audit_marker: bool = True,
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Export audited synthetic batch to VLM SFT, structured engineering, and RLVR formats."""
    batch_dir = Path(batch_dir)
    if require_audit_marker and not (batch_dir / AUDIT_MARKER_NAME).is_file():
        raise RuntimeError(
            f"Refusing to export unaudited batch {batch_dir}. Run `datumenv audit` first."
        )

    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    pack_reg = packs or PackRegistry()
    pack = pack_reg.get(meta["pack"])
    raws = _load_raw_cases(batch_dir)

    out_dir = Path(out_dir)
    drawings_dir = out_dir / "drawings"
    drawings_dir.mkdir(parents=True, exist_ok=True)

    vlm_rows: list[dict[str, Any]] = []
    structured_rows: list[dict[str, Any]] = []
    rlvr_rows: list[dict[str, Any]] = []
    png_count = 0

    for idx, raw in enumerate(raws):
        sp, vp = split_instance(raw)
        image_paths: list[str] = []

        # Write SVG assets (and optional PNG with scan degradation)
        for key in ("drawing_svg", "drawing_rev_a_svg", "drawing_rev_b_svg"):
            svg_text = sp.observations.get(key)
            if not svg_text:
                continue
            stem = f"{raw.case_id}_{key.replace('_svg', '')}"
            svg_path = drawings_dir / f"{stem}.svg"
            svg_path.write_text(str(svg_text), encoding="utf-8")
            if render_png:
                png_path = drawings_dir / f"{stem}.png"
                rasterize_drawing_png(
                    str(svg_text),
                    output_path=png_path,
                    scan_noise=scan_noise,
                    seed=idx + 1000,
                )
                image_paths.append(str(png_path.relative_to(out_dir)))
                png_count += 1
            else:
                image_paths.append(str(svg_path.relative_to(out_dir)))

        prompt_text = _prompt_for_pack(raw.pack_name, raw.language, raw.case_id)
        gold_answer_json = json.dumps(
            {
                "decision": vp.gold.get("decision"),
                "defects": vp.gold.get("defects", []),
                "escalation_required": vp.gold.get("decision") not in ("releasable", "direct_update"),
                "cited_evidence": vp.visible_evidence_ids[:2],
            },
            ensure_ascii=False,
        )

        vlm_rows.append(
            stamp_canary(
                {
                    "id": raw.case_id,
                    "images": image_paths,
                    "messages": [
                        {"role": "user", "content": prompt_text},
                        {"role": "assistant", "content": gold_answer_json},
                    ],
                    "metadata": {
                        "pack": raw.pack_name,
                        "world": raw.world_name,
                        "part_family": raw.facts.get("part_family"),
                        "standard": raw.facts.get("standard"),
                        "general_tol_standard": raw.facts.get("general_tol_standard"),
                        "capability": pack.taxonomy_capability,
                        "language": raw.language,
                        "seed_sha256": meta["seed_sha256"],
                    },
                }
            )
        )

        structured_rows.append(
            stamp_canary(
                {
                    "case_id": raw.case_id,
                    "facts": raw.facts,
                    "drawings": image_paths,
                    "dimensions": sp.observations.get("dimensions") or sp.observations.get("dimensions_rev_b"),
                    "gold": vp.gold,
                    "adjudication": vp.adjudication,
                }
            )
        )

        rlvr_rows.append(
            stamp_canary(
                {
                    "task_id": raw.case_id,
                    "pack": raw.pack_name,
                    "verifier_ref": pack.verifier_ref,
                    "prompt": prompt_text,
                    "images": image_paths,
                    "solver_payload": {
                        "case_id": sp.case_id,
                        "facts": sp.facts,
                        "context": sp.context,
                        "evidence_ledger": sp.evidence_ledger,
                    },
                    "verifier_payload": {
                        "case_id": vp.case_id,
                        "gold": vp.gold,
                        "visible_evidence_ids": vp.visible_evidence_ids,
                    },
                }
            )
        )

    for fname, rows in (
        ("vlm_sft.jsonl", vlm_rows),
        ("structured_full.jsonl", structured_rows),
        ("rlvr_tasks.jsonl", rlvr_rows),
    ):
        with (out_dir / fname).open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")

    manifest = stamp_canary(
        {
            "pack": meta["pack"],
            "seed_sha256": meta["seed_sha256"],
            "world_sha16": meta["world_sha16"],
            "n_samples": len(raws),
            "n_pngs": png_count,
            "files": ["vlm_sft.jsonl", "structured_full.jsonl", "rlvr_tasks.jsonl"],
            "license": "CC-BY-4.0",
            "canary": CANARY_STRING,
        }
    )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
