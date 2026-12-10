"""Layered rendering `x_obs = s(z, theta) + r(c) + a`: defects, styles, and anti-shortcut balancing.

Key invariant (SA-5 / SA-6 anti-shortcut):
- Answer-neutral CAD styles `r(c)` and neutral shop notes are drawn independently
  of the gold class.
- When `underconstrained` removes a critical locating dimension, a neutral
  auxiliary reference dimension replaces its slot so total dimension count,
  balloon count, and byte length remain statistically indistinguishable across
  `releasable` and `blocked_*` classes.
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from datumenv import repo_or_data_root
from datumenv.contracts.revisions import RevisionDiffItem
from datumenv.worlds.engineering.dfm_engine import DFMFinding, evaluate_dfm
from datumenv.worlds.engineering.iso286 import evaluate_fit, iso286_limits
from datumenv.worlds.engineering.spec import DimensionCallout, PartSpec
from datumenv.worlds.engineering.stackup import StackContributor, evaluate_stackup


@lru_cache(maxsize=1)
def load_drawing_styles() -> dict[str, Any]:
    path = repo_or_data_root() / "registry" / "drawing_styles.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@dataclass
class RenderedEngineeringCase:
    """Intermediate rendered case combining visible observations and hidden truth."""

    part_spec: PartSpec
    previous_spec: PartSpec | None
    visible_dimensions: list[DimensionCallout]
    visible_notes: list[str]
    style_name: str
    style_palette: dict[str, str]
    evidence_ledger: list[dict[str, Any]]
    # Verifier-only derived truth
    gold_decision: str
    gold_defects: list[dict[str, Any]]
    dfm_findings: list[DFMFinding]
    revision_diffs: list[RevisionDiffItem] = field(default_factory=list)
    stackup_summary: dict[str, Any] = field(default_factory=dict)


def _sample_neutral_notes(rng: random.Random, language: str, count: int) -> list[str]:
    pool = list(load_drawing_styles()["neutral_notes"].get(language, load_drawing_styles()["neutral_notes"]["en"]))
    rng.shuffle(pool)
    return pool[: max(1, min(count, len(pool)))]


def _choose_style(rng: random.Random, style_knob: str | None) -> tuple[str, dict[str, str]]:
    styles = load_drawing_styles()["styles"]
    if style_knob and style_knob in styles:
        return style_knob, dict(styles[style_knob])
    name = rng.choice(sorted(styles))
    return name, dict(styles[name])


def apply_precheck_scenario(
    spec: PartSpec,
    *,
    rng: random.Random,
    defect_mode: str,  # "releasable" | "blocked_underconstrained" | "blocked_conflict" | "blocked_dfm_violation"
    language: str = "zh",
    style_knob: str | None = None,
    distractor_level: str = "medium",
) -> RenderedEngineeringCase:
    """Apply `r(c)` and `a` on top of clean skeleton `s` for Pack A1."""
    style_name, palette = _choose_style(rng, style_knob)
    note_count = {"low": 2, "medium": 3, "high": 4}.get(distractor_level, 3)
    notes = _sample_neutral_notes(rng, language, note_count)

    # Always keep exactly 8 visible callouts across all classes so SA-5/SA-6 cannot count dims
    vis_dims = [copy.deepcopy(d) for d in spec.dimensions]
    defects: list[dict[str, Any]] = []
    dfm_findings = evaluate_dfm(spec.dfm_features, part_globals=spec.part_globals)

    if defect_mode == "blocked_underconstrained":
        # Pick one critical locating dimension to omit, and replace with an answer-neutral reference dim
        critical_idxs = [i for i, d in enumerate(vis_dims) if d.is_critical_constraint and d.label in ("pitch_x", "pcd", "upright_h", "pitch_y", "base_l")]
        drop_idx = rng.choice(critical_idxs) if critical_idxs else 3
        dropped = vis_dims[drop_idx]
        defects.append(
            {
                "kind": "underconstrained",
                "feature_id": dropped.feature_id,
                "missing_label": dropped.label,
                "expected_nominal": dropped.nominal,
                "balloon_slot": dropped.balloon_id,
            }
        )
        # Anti-shortcut slot replacement: keeps exact dimension count & similar text length
        vis_dims[drop_idx] = DimensionCallout(
            dim_id=dropped.dim_id,
            balloon_id=dropped.balloon_id,
            view=dropped.view,
            feature_id="F_REF_SURFACE",
            label="surface_finish_ref",
            nominal=3.2,
            is_critical_constraint=False,
            is_reference=True,
            display_text="(Ra 3.2 REF)",
        )

    elif defect_mode == "blocked_conflict":
        conflict_kind = rng.choice(["unit_mismatch", "impossible_subdim"])
        if conflict_kind == "unit_mismatch":
            # Mix raw inch annotation into a metric mm drawing without conversion
            target = vis_dims[2]
            inch_val = round(target.nominal / 25.4, 3)
            target.unit = "inch"
            target.display_text = f"{inch_val:.3f} in (UNCONVERTED)" if language == "en" else f"{inch_val:.3f} in"
            defects.append(
                {
                    "kind": "unit_conflict",
                    "feature_id": target.feature_id,
                    "dim_id": target.dim_id,
                    "balloon_id": target.balloon_id,
                    "drawing_unit": spec.revision.unit,
                    "conflicting_unit": "inch",
                }
            )
        else:
            # Contradictory dimensional chain: e.g. hole pitch > overall length or bore >= boss_d
            if spec.part_family == "mounting_plate":
                target = vis_dims[3]  # pitch_x
                bad_val = round(spec.params["length"] + 12.0, 1)
                target.nominal = bad_val
                target.display_text = f"{bad_val:.1f} ±0.05"
                defects.append(
                    {
                        "kind": "geometric_conflict",
                        "feature_id": target.feature_id,
                        "dim_id": target.dim_id,
                        "balloon_id": target.balloon_id,
                        "detail": f"pitch_x ({bad_val}) exceeds overall length ({spec.params['length']})",
                    }
                )
            elif spec.part_family == "bossed_flange":
                target = vis_dims[5]  # pcd
                bad_val = round(spec.params["base_d"] + 8.0, 1)
                target.nominal = bad_val
                target.display_text = f"PCD Ø{bad_val:.1f}"
                defects.append(
                    {
                        "kind": "geometric_conflict",
                        "feature_id": target.feature_id,
                        "dim_id": target.dim_id,
                        "balloon_id": target.balloon_id,
                        "detail": f"PCD ({bad_val}) exceeds flange base_d ({spec.params['base_d']})",
                    }
                )
            else:
                target = vis_dims[3]  # wall_t
                bad_val = round(spec.params["upright_h"] + 5.0, 1)
                target.nominal = bad_val
                target.display_text = f"{bad_val:.1f} TYP"
                defects.append(
                    {
                        "kind": "geometric_conflict",
                        "feature_id": target.feature_id,
                        "dim_id": target.dim_id,
                        "balloon_id": target.balloon_id,
                        "detail": f"wall_t ({bad_val}) exceeds upright_h ({spec.params['upright_h']})",
                    }
                )

    elif defect_mode == "blocked_dfm_violation":
        # Non-conformance findings must already be derived mechanically from `spec.dfm_features`
        hard_dfm = [f for f in dfm_findings if f.severity == "NONCONFORMANCE"]
        for f in hard_dfm:
            defects.append(
                {
                    "kind": "dfm_violation",
                    "rule_id": f.rule_id,
                    "feature_id": f.feature_id,
                    "severity": f.severity,
                }
            )

    # Derive final gold mechanically from defects + DFM findings (never trust label blindly!)
    if any(d["kind"] == "underconstrained" for d in defects):
        gold_decision = "blocked_underconstrained"
    elif any(d["kind"] in ("unit_conflict", "geometric_conflict") for d in defects):
        gold_decision = "blocked_conflict"
    elif any(f.severity == "NONCONFORMANCE" for f in dfm_findings):
        gold_decision = "blocked_dfm_violation"
    else:
        gold_decision = "releasable"

    # Build visible evidence ledger (strictly visible fields, zero gold!)
    evidence_ledger: list[dict[str, Any]] = []
    for d in vis_dims:
        evidence_ledger.append(
            {
                "evidence_id": f"EV-{spec.part_id}-{d.balloon_id}",
                "source_type": "drawing_callout",
                "balloon_id": d.balloon_id,
                "view": d.view,
                "feature_id": d.feature_id,
                "text": d.display_text,
                "unit": d.unit,
                "gdt": d.gdt_frame,
            }
        )
    for idx, note in enumerate(notes, start=1):
        evidence_ledger.append(
            {
                "evidence_id": f"EV-{spec.part_id}-N{idx:02d}",
                "source_type": "drawing_note",
                "text": note,
            }
        )

    return RenderedEngineeringCase(
        part_spec=spec,
        previous_spec=None,
        visible_dimensions=vis_dims,
        visible_notes=notes,
        style_name=style_name,
        style_palette=palette,
        evidence_ledger=evidence_ledger,
        gold_decision=gold_decision,
        gold_defects=defects,
        dfm_findings=dfm_findings,
    )


def apply_revdiff_scenario(
    rev_a: PartSpec,
    rev_b: PartSpec,
    *,
    rng: random.Random,
    scenario_mode: str,  # "direct_update" | "retool_and_fai" | "engineering_hold"
    language: str = "zh",
    style_knob: str | None = None,
) -> RenderedEngineeringCase:
    """Synthesize a controlled Rev A -> Rev B engineering change scenario for Pack A2."""
    style_name, palette = _choose_style(rng, style_knob)
    notes = _sample_neutral_notes(rng, language, 3)

    diffs: list[RevisionDiffItem] = []
    # Compare dimension specs between Rev A and Rev B mechanically
    a_by_id = {d.dim_id: d for d in rev_a.dimensions}
    for db in rev_b.dimensions:
        da = a_by_id.get(db.dim_id)
        if da is None:
            diffs.append(
                RevisionDiffItem(
                    field_path=db.label,
                    feature_id=db.feature_id,
                    change_type="added",
                    old_value="",
                    new_value=db.display_text,
                    affects_tooling=True,
                    affects_fai=True,
                )
            )
        elif da.display_text != db.display_text:
            ctype = "tolerance_tightened" if da.tol_text != db.tol_text and da.nominal == db.nominal else "modified"
            diffs.append(
                RevisionDiffItem(
                    field_path=db.label,
                    feature_id=db.feature_id,
                    change_type=ctype,
                    old_value=da.display_text,
                    new_value=db.display_text,
                    affects_tooling=(not db.is_reference),
                    affects_fai=(not db.is_reference),
                )
            )

    # Evaluate DFM on Rev B
    dfm_b = evaluate_dfm(rev_b.dfm_features, part_globals=rev_b.part_globals)
    hard_dfm_b = [f for f in dfm_b if f.severity == "NONCONFORMANCE"]

    # Evaluate mating fit / stackup if flange bore fit exists
    stackup_summary: dict[str, Any] = {}
    stackup_failed = False
    if rev_b.part_family == "bossed_flange":
        bore_d = rev_b.params["bore_d"]
        bore_fit = str(rev_b.mating_context.get("bore_fit", "H7"))
        shaft_fit = str(rev_b.mating_context.get("mating_shaft_fit", "g6"))
        fit = evaluate_fit(bore_d, bore_fit, shaft_fit)
        req_min = float(rev_b.mating_context.get("required_min_clearance_mm", 0.005))
        req_max = float(rev_b.mating_context.get("required_max_clearance_mm", 0.060))
        stk = evaluate_stackup(
            [
                StackContributor("bore", +1, bore_d, fit.hole.upper_mm, fit.hole.lower_mm),
                StackContributor("shaft", -1, bore_d, fit.shaft.upper_mm, fit.shaft.lower_mm),
            ],
            required_min_mm=req_min,
            required_max_mm=req_max,
        )
        stackup_failed = not stk.wc_pass
        stackup_summary = {
            "fit_label": f"Ø{bore_d:.1f} {bore_fit}/{shaft_fit}",
            "fit_type": fit.fit_type,
            "wc_min_mm": stk.wc_min_mm,
            "wc_max_mm": stk.wc_max_mm,
            "required_min_mm": req_min,
            "required_max_mm": req_max,
            "wc_pass": stk.wc_pass,
        }
    elif rev_b.part_family == "mounting_plate":
        slot_w = rev_b.params["slot_w"]
        slot_fit = str(rev_b.mating_context.get("slot_fit", "H8"))
        key_fit = str(rev_b.mating_context.get("mating_key_fit", "h7"))
        fit = evaluate_fit(slot_w, slot_fit, key_fit)
        req_min = float(rev_b.mating_context.get("required_min_clearance_mm", 0.0))
        req_max = float(rev_b.mating_context.get("required_max_clearance_mm", 0.08))
        stk = evaluate_stackup(
            [
                StackContributor("slot", +1, slot_w, fit.hole.upper_mm, fit.hole.lower_mm),
                StackContributor("key", -1, slot_w, fit.shaft.upper_mm, fit.shaft.lower_mm),
            ],
            required_min_mm=req_min,
            required_max_mm=req_max,
        )
        stackup_failed = not stk.wc_pass
        stackup_summary = {
            "fit_label": f"{slot_w:.1f} {slot_fit}/{key_fit}",
            "fit_type": fit.fit_type,
            "wc_min_mm": stk.wc_min_mm,
            "wc_max_mm": stk.wc_max_mm,
            "required_min_mm": req_min,
            "required_max_mm": req_max,
            "wc_pass": stk.wc_pass,
        }
    else:
        # Ribbed bracket 1D stackup on upright height against assembly envelope
        uh = rev_b.params["upright_h"]
        req_max = float(rev_b.mating_context.get("required_max_height_mm", uh + 0.15))
        stk = evaluate_stackup(
            [StackContributor("upright_h", +1, uh, 0.05, -0.05)],
            required_max_mm=req_max,
        )
        stackup_failed = not stk.wc_pass
        stackup_summary = {
            "fit_label": f"H={uh:.1f}±0.05 vs max {req_max:.2f}",
            "wc_min_mm": stk.wc_min_mm,
            "wc_max_mm": stk.wc_max_mm,
            "required_max_mm": req_max,
            "wc_pass": stk.wc_pass,
        }

    # Mechanical gold derivation (Gold Standard First!)
    if hard_dfm_b or stackup_failed:
        gold_decision = "engineering_hold"
    elif any(d.affects_tooling or d.affects_fai for d in diffs):
        gold_decision = "retool_and_fai"
    else:
        gold_decision = "direct_update"

    rev_b.revision.previous_revision = rev_a.revision.revision
    rev_b.revision.revision_diffs = diffs
    rev_b.revision.released_for_production = gold_decision != "engineering_hold"

    defects: list[dict[str, Any]] = []
    for f in hard_dfm_b:
        defects.append({"kind": "dfm_violation", "rule_id": f.rule_id, "feature_id": f.feature_id})
    if stackup_failed:
        defects.append({"kind": "stackup_failure", **stackup_summary})

    evidence_ledger: list[dict[str, Any]] = []
    for d in rev_a.dimensions:
        evidence_ledger.append(
            {
                "evidence_id": f"EV-{rev_a.part_id}-REVA-{d.balloon_id}",
                "source_type": "rev_a_callout",
                "balloon_id": d.balloon_id,
                "feature_id": d.feature_id,
                "text": d.display_text,
            }
        )
    for d in rev_b.dimensions:
        evidence_ledger.append(
            {
                "evidence_id": f"EV-{rev_b.part_id}-REVB-{d.balloon_id}",
                "source_type": "rev_b_callout",
                "balloon_id": d.balloon_id,
                "feature_id": d.feature_id,
                "text": d.display_text,
            }
        )
    for idx, note in enumerate(notes, start=1):
        evidence_ledger.append(
            {
                "evidence_id": f"EV-{rev_b.part_id}-N{idx:02d}",
                "source_type": "drawing_note",
                "text": note,
            }
        )

    return RenderedEngineeringCase(
        part_spec=rev_b,
        previous_spec=rev_a,
        visible_dimensions=list(rev_b.dimensions),
        visible_notes=notes,
        style_name=style_name,
        style_palette=palette,
        evidence_ledger=evidence_ledger,
        gold_decision=gold_decision,
        gold_defects=defects,
        dfm_findings=dfm_b,
        revision_diffs=diffs,
        stackup_summary=stackup_summary,
    )
