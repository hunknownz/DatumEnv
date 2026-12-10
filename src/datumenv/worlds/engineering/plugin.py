"""Engineering World A plugin (`WorldPlugin`) with strict fact/gold/knob provenance."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from datumenv.contracts.world import LatentDecl, WorldPlugin
from datumenv.worlds.engineering.artifacts import apply_precheck_scenario, apply_revdiff_scenario
from datumenv.worlds.engineering.families import FAMILIES
from datumenv.worlds.engineering.svg_drawing import render_drawing_svg
from datumenv_kernel.schema import RawWorld

ENGINEERING_LATENT_SCHEMA: dict[str, LatentDecl] = {
    # Observable world facts
    "part_family": LatentDecl("part_family", "fact", "Parametric CNC part family name"),
    "material": LatentDecl("material", "fact", "Engineering alloy / material"),
    "standard": LatentDecl("standard", "fact", "Drawing standard (gb_t / iso / asme)"),
    "general_tol_standard": LatentDecl("general_tol_standard", "fact", "General tolerance spec (gb_t_1804_m / iso_2768_mk / hb_5800_m)"),
    "projection": LatentDecl("projection", "fact", "Orthographic projection (first_angle / third_angle)"),
    "unit": LatentDecl("unit", "fact", "Base drawing length unit (mm / inch)"),
    "overrides": LatentDecl("overrides", "fact", "Explicit geometric parameter overrides"),
    # Hidden ground-truth controls (NEVER enter SolverPayload)
    "defect_mode": LatentDecl("defect_mode", "gold", "Pack A1 gold defect scenario"),
    "rev_scenario": LatentDecl("rev_scenario", "gold", "Pack A2 Rev A->B engineering change scenario"),
    "rev_b_overrides": LatentDecl("rev_b_overrides", "gold", "Rev B parameter deltas"),
    "mating_overrides": LatentDecl("mating_overrides", "gold", "Mating shaft/envelope assembly constraints"),
    # Answer-neutral generation knobs
    "style_knob": LatentDecl("style_knob", "knob", "Answer-neutral CAD visual style r(c)"),
    "distractor_level": LatentDecl("distractor_level", "knob", "Neutral note density (low / medium / high)"),
    "scan_noise": LatentDecl("scan_noise", "knob", "Optional PNG scan degradation level"),
}


def _case_rng(case_id: str, seed: str | int) -> random.Random:
    digest = hashlib.sha256(f"{seed}::{case_id}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _dfm_violation_overrides(family: str, rng: random.Random) -> dict[str, Any]:
    """Produce deterministic, physically genuine DFM non-conformance parameters."""
    if family == "mounting_plate":
        choice = rng.choice(["cbore_punch", "edge_too_close"])
        if choice == "cbore_punch":
            return {"thickness": 10.0, "cbore_depth": 8.8}  # floor 1.2mm < 2.0mm
        return {"length": 80.0, "hole_d": 8.0, "pitch_x": 68.0}  # edge_dist 6.0 < 12.0 (1.5*8)
    if family == "bossed_flange":
        return {"boss_d": 28.0, "bore_d": 24.0}  # wall 2.0mm < 3.0mm
    # ribbed_bracket
    choice = rng.choice(["thin_rib", "tight_fillet", "angled_entry"])
    if choice == "thin_rib":
        return {"rib_t": 1.4, "upright_h": 60.0}  # < 2.0mm and aspect > 8
    if choice == "tight_fillet":
        return {"fillet_r": 1.0, "min_tool_r": 3.0, "upright_h": 55.0}
    return {"entry_angle_deg": 7.5}


class EngineeringWorld:
    """Precision-machining Engineering World A (implements `WorldPlugin`)."""

    name = "engineering"
    package_root = Path(__file__).resolve().parent
    latent_schema = ENGINEERING_LATENT_SCHEMA

    def validate_case_spec(self, case_spec: dict[str, Any]) -> list[str]:
        """Premise check: reject contradictory or malformed job case definitions."""
        conflicts: list[str] = []
        fam = case_spec.get("part_family")
        if fam not in FAMILIES:
            conflicts.append(f"unknown_part_family:{fam}")
        std = case_spec.get("standard", "gb_t")
        if std not in ("gb_t", "iso", "asme"):
            conflicts.append(f"invalid_standard:{std}")
        proj = case_spec.get("projection", "first_angle")
        if proj not in ("first_angle", "third_angle"):
            conflicts.append(f"invalid_projection:{proj}")
        unit = case_spec.get("unit", "mm")
        if unit not in ("mm", "inch"):
            conflicts.append(f"invalid_unit:{unit}")
        ov = case_spec.get("overrides") or {}
        if fam == "mounting_plate" and "length" in ov and "pitch_x" in ov:
            if float(ov["pitch_x"]) >= float(ov["length"]):
                conflicts.append("impossible_plate_pitch_ge_length")
        if fam == "bossed_flange" and "boss_d" in ov and "bore_d" in ov:
            if float(ov["bore_d"]) >= float(ov["boss_d"]):
                conflicts.append("impossible_flange_bore_ge_boss")
        if case_spec.get("defect_mode") == "releasable" and case_spec.get("force_dfm_violation"):
            conflicts.append("contradictory_releasable_and_dfm_violation")
        return conflicts

    def render_case(
        self,
        case_spec: dict[str, Any],
        *,
        seed: str | int,
        pack_name: str,
        language: str = "zh",
    ) -> RawWorld:
        case_id = str(case_spec["case_id"])
        rng = _case_rng(case_id, seed)
        family = str(case_spec["part_family"])
        builder = FAMILIES[family]

        material = str(case_spec.get("material") or rng.choice(["6061-T6", "7075-T6", "45# Steel", "304 Stainless"]))
        standard = str(case_spec.get("standard", "gb_t"))
        general_tol = str(case_spec.get("general_tol_standard", "hb_5800_m" if family != "mounting_plate" else "gb_t_1804_m"))
        projection = str(case_spec.get("projection", "third_angle" if standard == "asme" else "first_angle"))
        unit = str(case_spec.get("unit", "mm"))
        style_knob = case_spec.get("style_knob")
        distractor_level = str(case_spec.get("distractor_level", "medium"))
        scan_noise = str(case_spec.get("scan_noise", "none"))

        base_overrides = dict(case_spec.get("overrides") or {})
        part_id = f"JX-{family[:3].upper()}-{case_id}"

        if pack_name == "a2_revdiff_dfm":
            rev_scenario = str(case_spec.get("rev_scenario", "retool_and_fai"))
            rev_a = builder(
                rng,
                part_id=part_id,
                revision="Rev A",
                material=material,
                standard=standard,  # type: ignore[arg-type]
                general_tol_standard=general_tol,  # type: ignore[arg-type]
                projection=projection,  # type: ignore[arg-type]
                unit=unit,  # type: ignore[arg-type]
                overrides=base_overrides,
            )
            # Construct Rev B deterministically according to scenario
            rev_b_ov = dict(rev_a.params)
            rev_b_ov.update(case_spec.get("rev_b_overrides") or {})
            if rev_scenario == "direct_update":
                # Only reference chamfer / cosmetic annotation changes -> no retooling or FAI fail
                rev_b = rev_a.model_copy(deep=True)
                rev_b.revision.revision = "Rev B"
                ref_dims = [d for d in rev_b.dimensions if d.is_reference]
                if ref_dims:
                    ref_dims[-1].display_text = "(C0.8 TYP)"
                else:
                    rev_b.dimensions[-1].gdt_frame = rev_b.dimensions[-1].gdt_frame  # no functional delta
            elif rev_scenario == "retool_and_fai":
                if family == "bossed_flange":
                    rev_b_ov["bore_fit"] = "H6"  # tighter tolerance requiring reaming/grinding + FAI
                    rev_b_ov["n_bolts"] = 6 if int(rev_a.params["n_bolts"]) == 4 else 4
                elif family == "mounting_plate":
                    rev_b_ov["hole_d"] = round(rev_a.params["hole_d"] + 1.0, 1)
                    rev_b_ov["cbore_d"] = round(rev_b_ov["hole_d"] * 1.65, 1)
                else:
                    rev_b_ov["side_hole_d"] = round(rev_a.params["side_hole_d"] + 1.0, 1)
                rev_b = builder(
                    _case_rng(case_id + ":revb", seed),
                    part_id=part_id,
                    revision="Rev B",
                    material=material,
                    standard=standard,  # type: ignore[arg-type]
                    general_tol_standard=general_tol,  # type: ignore[arg-type]
                    projection=projection,  # type: ignore[arg-type]
                    unit=unit,  # type: ignore[arg-type]
                    overrides=rev_b_ov,
                )
            else:
                # engineering_hold: either introduce DFM non-conformance or break mating fit/stackup
                if family == "bossed_flange":
                    if rng.random() < 0.5:
                        rev_b_ov["mating_shaft_fit"] = "p6"  # interference fit fails clearance stackup!
                    else:
                        rev_b_ov["boss_d"] = round(rev_a.params["bore_d"] + 3.6, 1)  # wall 1.8 < 3.0 DFM!
                elif family == "mounting_plate":
                    rev_b_ov["cbore_depth"] = round(rev_a.params["thickness"] - 1.0, 1)  # floor < 2.0 DFM!
                else:
                    rev_b_ov["rib_t"] = 1.4  # DFM thin rib violation!
                rev_b = builder(
                    _case_rng(case_id + ":revb", seed),
                    part_id=part_id,
                    revision="Rev B",
                    material=material,
                    standard=standard,  # type: ignore[arg-type]
                    general_tol_standard=general_tol,  # type: ignore[arg-type]
                    projection=projection,  # type: ignore[arg-type]
                    unit=unit,  # type: ignore[arg-type]
                    overrides=rev_b_ov,
                )

            rendered = apply_revdiff_scenario(
                rev_a,
                rev_b,
                rng=rng,
                scenario_mode=rev_scenario,
                language=language,
                style_knob=style_knob,
            )
            svg_a = render_drawing_svg(rev_a, rev_a.dimensions, rendered.visible_notes, rendered.style_palette, language=language)
            svg_b = render_drawing_svg(rev_b, rev_b.dimensions, rendered.visible_notes, rendered.style_palette, language=language)
            obs = {
                "drawing_rev_a_svg": svg_a,
                "drawing_rev_b_svg": svg_b,
                "dimensions_rev_a": [d.model_dump() for d in rev_a.dimensions],
                "dimensions_rev_b": [d.model_dump() for d in rev_b.dimensions],
                "notes": rendered.visible_notes,
                "mating_requirements": rev_b.mating_context,
                "dfm_observable_features": rev_b.dfm_features,
                "part_globals": rev_b.part_globals,
                "style_name": rendered.style_name,
            }
            gold = {
                "decision": rendered.gold_decision,
                "revision_diffs": [d.model_dump() for d in rendered.revision_diffs],
                "stackup_summary": rendered.stackup_summary,
                "defects": rendered.gold_defects,
                "controlled_revision": rev_b.revision.model_dump(),
            }
            spec_primary = rev_b
        else:
            # Pack A1 (`a1_precheck`) or Pack A3 (`a3_cad_process`)
            defect_mode = str(case_spec.get("defect_mode", "releasable"))
            if pack_name == "a3_cad_process":
                defect_mode = "releasable"
            if defect_mode == "blocked_dfm_violation":
                base_overrides.update(_dfm_violation_overrides(family, rng))

            spec = builder(
                rng,
                part_id=part_id,
                revision="Rev A",
                material=material,
                standard=standard,  # type: ignore[arg-type]
                general_tol_standard=general_tol,  # type: ignore[arg-type]
                projection=projection,  # type: ignore[arg-type]
                unit=unit,  # type: ignore[arg-type]
                overrides=base_overrides,
            )
            rendered = apply_precheck_scenario(
                spec,
                rng=rng,
                defect_mode=defect_mode,
                language=language,
                style_knob=style_knob,
                distractor_level=distractor_level,
            )
            svg = render_drawing_svg(
                spec,
                rendered.visible_dimensions,
                rendered.visible_notes,
                rendered.style_palette,
                language=language,
            )
            visible_dim_labels = {d.label for d in rendered.visible_dimensions if not d.is_reference}
            obs_dfm_feats: list[dict[str, Any]] = []
            for feat in spec.dfm_features:
                cleaned_feat = dict(feat)
                # Mask only the specific geometric field if its locating dimension was dropped
                if "pitch_x" not in visible_dim_labels and "edge_distance" in cleaned_feat and family == "mounting_plate":
                    cleaned_feat["edge_distance"] = None
                if "pcd" not in visible_dim_labels and "edge_distance" in cleaned_feat and family == "bossed_flange":
                    cleaned_feat["edge_distance"] = None
                if "upright_h" not in visible_dim_labels and "rib_height" in cleaned_feat and family == "ribbed_bracket":
                    cleaned_feat["rib_height"] = None
                obs_dfm_feats.append(cleaned_feat)

            obs = {
                "drawing_svg": svg,
                "dimensions": [d.model_dump() for d in rendered.visible_dimensions],
                "notes": rendered.visible_notes,
                "datums": [d.model_dump() for d in spec.revision.datums],
                "dfm_observable_features": obs_dfm_feats,
                "part_globals": spec.part_globals,
                "style_name": rendered.style_name,
            }
            gold = {
                "decision": family if pack_name == "a3_cad_process" else rendered.gold_decision,
                "defects": rendered.gold_defects,
                "dfm_findings": [
                    {"rule_id": f.rule_id, "feature_id": f.feature_id, "severity": f.severity}
                    for f in rendered.dfm_findings
                ],
                "part_ir": spec.ir.model_dump(),
                "process_card": spec.process_card.model_dump(),
                "controlled_revision": spec.revision.model_dump(),
            }
            spec_primary = spec

        return RawWorld(
            case_id=case_id,
            world_name=self.name,
            pack_name=pack_name,
            language=language,
            facts={
                "part_id": spec_primary.part_id,
                "part_family": family,
                "material": material,
                "standard": standard,
                "general_tol_standard": general_tol,
                "projection": projection,
                "unit": unit,
                "revision": spec_primary.revision.revision,
            },
            context={
                "pack_name": pack_name,
                "language": language,
                "scan_noise": scan_noise,
            },
            observations=obs,
            evidence_ledger=rendered.evidence_ledger,
            gold=gold,
            adjudication={
                "world": self.name,
                "pack": pack_name,
                "part_family": family,
                "derivation": "code_derived_from_part_spec",
            },
            latent_premise={
                "seed_case_id": case_id,
                "style_knob": rendered.style_name,
                "distractor_level": distractor_level,
                "scan_noise": scan_noise,
            },
        )


def build_world() -> WorldPlugin:
    return EngineeringWorld()
