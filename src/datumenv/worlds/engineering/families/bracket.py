"""Family 3: Multi-Plane Ribbed L-Bracket (`ribbed_bracket`) -- XY/XZ/YZ, gusset rib, internal fillet."""
from __future__ import annotations

import math
import random
from typing import Any

from datumenv.contracts.revisions import (
    ControlledRevision,
    DatumRef,
    DrawingStandard,
    GeneralTolStandard,
    LengthUnit,
    ProjectionAngle,
    ToleranceSpec,
)
from datumenv.worlds.engineering.spec import (
    DimensionCallout,
    FeatureOp,
    PartIR,
    PartSpec,
    ProcessCard,
    ProcessStep,
)


def build_ribbed_bracket(
    rng: random.Random,
    *,
    part_id: str,
    revision: str = "Rev A",
    material: str = "7075-T6",
    standard: DrawingStandard = "gb_t",
    general_tol_standard: GeneralTolStandard = "hb_5800_m",
    projection: ProjectionAngle = "first_angle",
    unit: LengthUnit = "mm",
    overrides: dict[str, Any] | None = None,
) -> PartSpec:
    """Deterministically generate a clean multi-plane ribbed L-bracket skeleton `s`."""
    ov = dict(overrides or {})
    base_l = float(ov.get("base_l", rng.choice([60.0, 70.0, 80.0, 90.0])))
    base_w = float(ov.get("base_w", rng.choice([50.0, 60.0, 70.0])))
    upright_h = float(ov.get("upright_h", rng.choice([45.0, 50.0, 55.0])))
    wall_t = float(ov.get("wall_t", rng.choice([8.0, 10.0, 12.0])))
    rib_t = float(ov.get("rib_t", rng.choice([6.0, 8.0])))
    pocket_depth = round(upright_h - wall_t, 1)
    min_tool_r = float(ov.get("min_tool_r", 3.0))
    fillet_r = float(ov.get("fillet_r", round(max(min_tool_r + 1.0, 0.18 * pocket_depth), 1)))
    base_hole_d = float(ov.get("base_hole_d", rng.choice([6.0, 6.6])))
    side_hole_d = float(ov.get("side_hole_d", rng.choice([6.0, 6.6])))
    entry_angle_deg = float(ov.get("entry_angle_deg", 0.0))

    safe_margin = round(max(12.0, 1.7 * max(base_hole_d, side_hole_d)), 1)
    base_hole_pitch = round(max(16.0, base_w - 2.0 * safe_margin), 1)
    side_hole_z = round(wall_t + (upright_h - wall_t) * 0.55, 1)
    edge_dist = round((base_w - base_hole_pitch) / 2.0, 2)

    # Analytical solid volume (mm^3)
    vol_base = base_l * base_w * wall_t
    vol_upright = wall_t * base_w * (upright_h - wall_t)
    rib_run = base_l - wall_t - 6.0
    rib_rise = upright_h - wall_t - 6.0
    vol_rib = 0.5 * rib_run * rib_rise * rib_t
    vol_holes = (
        2 * math.pi * (base_hole_d / 2.0) ** 2 * wall_t
        + 2 * math.pi * (side_hole_d / 2.0) ** 2 * wall_t
    )
    vol_net = round(max(1.0, vol_base + vol_upright + vol_rib - vol_holes), 2)

    params = {
        "base_l": base_l,
        "base_w": base_w,
        "upright_h": upright_h,
        "wall_t": wall_t,
        "rib_t": rib_t,
        "fillet_r": fillet_r,
        "pocket_depth": pocket_depth,
        "base_hole_d": base_hole_d,
        "side_hole_d": side_hole_d,
        "base_hole_pitch": base_hole_pitch,
        "side_hole_z": side_hole_z,
        "entry_angle_deg": entry_angle_deg,
    }

    datums = [
        DatumRef(label="A", feature_id="F01_BASE_BOTTOM", kind="plane", description="Horizontal mounting base Z=0"),
        DatumRef(label="B", feature_id="F02_BACK_FACE", kind="plane", description="Vertical mounting back plane X=0"),
        DatumRef(label="C", feature_id="F03_CENTER_PLANE", kind="center_plane", description="Symmetry midplane Y=0"),
    ]
    tols = [
        ToleranceSpec(feature_id="F02_BACK_FACE", nominal=90.0, gdt_type="perpendicularity", gdt_value=0.03, datum_refs=["A"]),
        ToleranceSpec(feature_id="F05_SIDE_HOLES", nominal=side_hole_z, upper_dev=0.05, lower_dev=-0.05, gdt_type="position", gdt_value=0.08, datum_refs=["A", "B", "C"]),
    ]

    ctrl_rev = ControlledRevision(
        part_id=part_id,
        part_family="ribbed_bracket",
        revision=revision,
        standard=standard,
        general_tol_standard=general_tol_standard,
        projection=projection,
        unit=unit,
        material=material,
        datums=datums,
        tolerances=tols,
    )

    dims = [
        DimensionCallout(dim_id="D01", balloon_id="B01", view="front", feature_id="F01_BASE", label="base_l", nominal=base_l, display_text=f"{base_l:.1f}"),
        DimensionCallout(dim_id="D02", balloon_id="B02", view="top", feature_id="F01_BASE", label="base_w", nominal=base_w, display_text=f"{base_w:.1f}"),
        DimensionCallout(dim_id="D03", balloon_id="B03", view="front", feature_id="F02_UPRIGHT", label="upright_h", nominal=upright_h, tol_text="±0.05", gdt_frame="⊥|0.03|A", display_text=f"{upright_h:.1f} ±0.05"),
        DimensionCallout(dim_id="D04", balloon_id="B04", view="front", feature_id="F01_WALL", label="wall_t", nominal=wall_t, display_text=f"{wall_t:.1f} TYP"),
        DimensionCallout(dim_id="D05", balloon_id="B05", view="top", feature_id="F03_RIB", label="rib_t", nominal=rib_t, display_text=f"RIB {rib_t:.1f}"),
        DimensionCallout(dim_id="D06", balloon_id="B06", view="front", feature_id="F03_FILLET", label="fillet_r", nominal=fillet_r, display_text=f"R{fillet_r:.1f}"),
        DimensionCallout(dim_id="D07", balloon_id="B07", view="top", feature_id="F04_BASE_HOLES", label="base_holes", nominal=base_hole_d, display_text=f"2×Ø{base_hole_d:.1f} P={base_hole_pitch:.1f}"),
        DimensionCallout(dim_id="D08", balloon_id="B08", view="side", feature_id="F05_SIDE_HOLES", label="side_holes", nominal=side_hole_d, gdt_frame="⌖|Ø0.08|A|B|C", display_text=f"2×Ø{side_hole_d:.1f} Z={side_hole_z:.1f}"),
    ]

    dfm_features = [
        {"id": "F03_RIB", "type": "rib", "rib_thickness": rib_t, "rib_height": rib_rise},
        {"id": "F03_FILLET", "type": "internal_corner", "fillet_r": fillet_r, "depth": pocket_depth, "min_tool_r": min_tool_r},
        {"id": "F04_BASE_HOLES", "type": "hole", "diameter": base_hole_d, "depth": wall_t, "edge_distance": edge_dist, "entry_angle_deg": entry_angle_deg},
        {"id": "F05_SIDE_HOLES", "type": "hole", "diameter": side_hole_d, "depth": wall_t, "edge_distance": edge_dist},
    ]

    ir = PartIR(
        part_id=part_id,
        part_family="ribbed_bracket",
        units=unit,
        expressions={
            "B01_BL": base_l,
            "B02_BW": base_w,
            "B03_UH": upright_h,
            "B04_WT": wall_t,
            "B05_RT": rib_t,
            "B06_FR": fillet_r,
            "B07_BHD": base_hole_d,
            "B08_SHD": side_hole_d,
            "B08_SHZ": side_hole_z,
        },
        operations=[
            FeatureOp(op_id="F00_DATUM_ABC", op_type="datum_csys", workplane="XY", params={"origin": [0, 0, 0]}),
            FeatureOp(op_id="F01_HORIZONTAL_BASE", op_type="extrude_box", workplane="XY", params={"length": base_l, "width": base_w, "thickness": wall_t}, expression_refs=["B01_BL", "B02_BW", "B04_WT"]),
            FeatureOp(op_id="F02_VERTICAL_WALL", op_type="extrude_box", workplane="YZ", params={"length": wall_t, "width": base_w, "height": upright_h - wall_t}, expression_refs=["B04_WT", "B02_BW", "B03_UH"]),
            FeatureOp(op_id="F03_GUSSET_RIB", op_type="add_rib", workplane="XZ", params={"run": rib_run, "rise": rib_rise, "thickness": rib_t, "fillet_r": fillet_r}, expression_refs=["B05_RT", "B06_FR"]),
            FeatureOp(op_id="F04_BASE_HOLES", op_type="hole_pattern_rect", workplane="XY", params={"count": 2, "pitch_y": base_hole_pitch, "hole_d": base_hole_d, "depth": wall_t}, expression_refs=["B07_BHD"]),
            FeatureOp(op_id="F05_SIDE_HOLES", op_type="hole_pattern_rect", workplane="YZ", params={"count": 2, "z_pos": side_hole_z, "hole_d": side_hole_d, "depth": wall_t}, expression_refs=["B08_SHD", "B08_SHZ"]),
        ],
        expected_bbox_mm=(base_l, base_w, upright_h),
        expected_volume_mm3=vol_net,
        expected_hole_count=4,
        expected_topology_betti=(1, 4, 0),
    )

    steps = [
        ProcessStep(op_no=10, name_en="OP10: Rough & Semi-Finish L-Profile & Rib (XY)", name_zh="OP10：XY 装夹粗半精铣 L 型底面基准 A 与加强筋", setup_datum="A/C", machine_type="3+2 / 4-axis VMC", tool_spec=f"Ø16 Rougher + Ø{min_tool_r * 2:.0f} Finish End Mill", est_minutes=round(9.0 + vol_net / 18000.0, 1)),
        ProcessStep(op_no=20, name_en="OP20: Finish Upright Face B & Side Holes (YZ)", name_zh="OP20：翻转装夹精铣基准 B 端面与侧面孔系", setup_datum="A/B/C", machine_type="3+2 / 4-axis VMC", tool_spec=f"Ø12 End Mill + Ø{side_hole_d:.1f} Drill", est_minutes=6.5),
        ProcessStep(op_no=30, name_en="OP30: Finish Base Holes & Root Fillet Cleanup", name_zh="OP30：精加工底面安装孔并清根内圆角", setup_datum="A/B/C", machine_type="3+2 VMC", tool_spec=f"Ø{base_hole_d:.1f} Drill + R{fillet_r:.1f} Ball/Corner Mill", est_minutes=4.5),
        ProcessStep(op_no=40, name_en="OP40: Deburr & CMM Perpendicularity FAI", name_zh="OP40：去毛刺与垂直度/孔位三坐标首件检(FAI)", setup_datum="A/B/C", machine_type="CMM", tool_spec="Ø2 Ruby Probe", est_minutes=4.0),
    ]
    pcard = ProcessCard(
        part_id=part_id,
        revision=revision,
        material=material,
        blank_size_mm=(base_l + 6.0, base_w + 6.0, upright_h + 6.0),
        steps=steps,
        total_est_minutes=round(sum(s.est_minutes for s in steps), 1),
    )

    return PartSpec(
        part_id=part_id,
        part_family="ribbed_bracket",
        revision=ctrl_rev,
        params=params,
        dfm_features=dfm_features,
        part_globals={"min_tool_r": min_tool_r},
        dimensions=dims,
        ir=ir,
        process_card=pcard,
        mating_context={
            "wall_t_nominal_mm": wall_t,
            "required_min_bolt_grip_mm": 6.0,
            "required_max_height_mm": upright_h + 0.15,
        },
    )
