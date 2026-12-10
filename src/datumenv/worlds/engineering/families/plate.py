"""Family 1: Precision Mounting Plate (`mounting_plate`) -- slot, counterbore array, Datums A/B/C."""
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


def build_mounting_plate(
    rng: random.Random,
    *,
    part_id: str,
    revision: str = "Rev A",
    material: str = "6061-T6",
    standard: DrawingStandard = "gb_t",
    general_tol_standard: GeneralTolStandard = "gb_t_1804_m",
    projection: ProjectionAngle = "first_angle",
    unit: LengthUnit = "mm",
    overrides: dict[str, Any] | None = None,
) -> PartSpec:
    """Deterministically generate a clean mounting plate skeleton `s`."""
    ov = dict(overrides or {})
    length = float(ov.get("length", rng.choice([80.0, 100.0, 120.0, 140.0])))
    width = float(ov.get("width", rng.choice([50.0, 60.0, 70.0, 80.0])))
    thickness = float(ov.get("thickness", rng.choice([10.0, 12.0, 15.0, 18.0])))

    hole_d = float(ov.get("hole_d", rng.choice([6.0, 6.6, 8.0, 9.0])))
    cbore_d = float(ov.get("cbore_d", round(hole_d * 1.65, 1)))
    cbore_depth = float(ov.get("cbore_depth", round(min(thickness - 4.0, hole_d * 0.85), 1)))
    edge_margin = float(ov.get("edge_margin", round(max(12.0, hole_d * 2.0), 1)))
    pitch_x = float(ov.get("pitch_x", round(length - 2.0 * edge_margin, 1)))
    pitch_y = float(ov.get("pitch_y", round(width - 2.0 * edge_margin, 1)))

    slot_w = float(ov.get("slot_w", rng.choice([8.0, 10.0, 12.0])))
    slot_l = float(ov.get("slot_l", round(min(length * 0.35, 36.0), 1)))
    slot_depth = float(ov.get("slot_depth", thickness))  # through-slot by default
    pocket_fillet_r = float(ov.get("pocket_fillet_r", round(slot_w / 2.0, 1)))
    min_tool_r = float(ov.get("min_tool_r", 2.0))

    edge_dist_x = round((length - pitch_x) / 2.0, 2)
    edge_dist_y = round((width - pitch_y) / 2.0, 2)
    min_edge_dist = min(edge_dist_x, edge_dist_y)

    # Exact clean analytical volume (mm^3)
    vol_box = length * width * thickness
    vol_holes = 4 * (
        math.pi * (hole_d / 2.0) ** 2 * (thickness - cbore_depth)
        + math.pi * (cbore_d / 2.0) ** 2 * cbore_depth
    )
    vol_slot = ((slot_l - slot_w) * slot_w + math.pi * (slot_w / 2.0) ** 2) * min(slot_depth, thickness)
    vol_net = round(max(1.0, vol_box - vol_holes - vol_slot), 2)

    params = {
        "length": length,
        "width": width,
        "thickness": thickness,
        "hole_d": hole_d,
        "cbore_d": cbore_d,
        "cbore_depth": cbore_depth,
        "pitch_x": pitch_x,
        "pitch_y": pitch_y,
        "slot_w": slot_w,
        "slot_l": slot_l,
        "slot_depth": slot_depth,
        "pocket_fillet_r": pocket_fillet_r,
        "min_edge_dist": min_edge_dist,
    }

    datums = [
        DatumRef(label="A", feature_id="F01_BOTTOM", kind="plane", description="Primary mounting bottom plane Z=0"),
        DatumRef(label="B", feature_id="F02_LEFT_EDGE", kind="plane", description="Secondary datum edge X=0"),
        DatumRef(label="C", feature_id="F03_FRONT_EDGE", kind="plane", description="Tertiary datum edge Y=0"),
    ]
    tols = [
        ToleranceSpec(feature_id="F04_SLOT", nominal=slot_w, iso_fit="H8", gdt_type="position", gdt_value=0.05, datum_refs=["A", "B", "C"]),
        ToleranceSpec(feature_id="F05_HOLES", nominal=pitch_x, upper_dev=0.05, lower_dev=-0.05, gdt_type="position", gdt_value=0.10, datum_refs=["A", "B", "C"]),
    ]

    ctrl_rev = ControlledRevision(
        part_id=part_id,
        part_family="mounting_plate",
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
        DimensionCallout(dim_id="D01", balloon_id="B01", view="front", feature_id="F01_PLATE", label="length", nominal=length, display_text=f"{length:.1f}"),
        DimensionCallout(dim_id="D02", balloon_id="B02", view="top", feature_id="F01_PLATE", label="width", nominal=width, display_text=f"{width:.1f}"),
        DimensionCallout(dim_id="D03", balloon_id="B03", view="side", feature_id="F01_PLATE", label="thickness", nominal=thickness, tol_text="±0.05", display_text=f"{thickness:.1f} ±0.05"),
        DimensionCallout(dim_id="D04", balloon_id="B04", view="top", feature_id="F05_HOLES", label="pitch_x", nominal=pitch_x, tol_text="±0.05", display_text=f"{pitch_x:.1f} ±0.05"),
        DimensionCallout(dim_id="D05", balloon_id="B05", view="top", feature_id="F05_HOLES", label="pitch_y", nominal=pitch_y, tol_text="±0.05", display_text=f"{pitch_y:.1f} ±0.05"),
        DimensionCallout(dim_id="D06", balloon_id="B06", view="top", feature_id="F05_HOLES", label="hole_cbore", nominal=hole_d, gdt_frame="⌖|Ø0.10|A|B|C", display_text=f"4×Ø{hole_d:.1f} THRU / ⌴Ø{cbore_d:.1f}↧{cbore_depth:.1f}"),
        DimensionCallout(dim_id="D07", balloon_id="B07", view="top", feature_id="F04_SLOT", label="slot_w", nominal=slot_w, tol_text="H8", gdt_frame="⌖|0.05|A|B|C", display_text=f"SLOT {slot_w:.1f}H8 × {slot_l:.1f}"),
        DimensionCallout(dim_id="D08", balloon_id="B08", view="front", feature_id="F01_CHAMFER", label="edge_chamfer", nominal=1.0, is_critical_constraint=False, is_reference=True, display_text="(C1.0 TYP)"),
    ]

    dfm_features = [
        {"id": "F05_HOLES", "type": "hole", "diameter": hole_d, "depth": thickness, "edge_distance": min_edge_dist},
        {"id": "F05_CBORE", "type": "counterbore", "plate_thickness": thickness, "cbore_depth": cbore_depth, "cbore_d": cbore_d},
        {"id": "F04_SLOT_CORNER", "type": "internal_corner", "fillet_r": pocket_fillet_r, "depth": slot_depth, "min_tool_r": min_tool_r},
    ]

    ir = PartIR(
        part_id=part_id,
        part_family="mounting_plate",
        units=unit,
        expressions={
            "B01_L": length,
            "B02_W": width,
            "B03_T": thickness,
            "B04_PX": pitch_x,
            "B05_PY": pitch_y,
            "B06_HD": hole_d,
            "B06_CBD": cbore_d,
            "B06_CBH": cbore_depth,
            "B07_SW": slot_w,
            "B07_SL": slot_l,
        },
        operations=[
            FeatureOp(op_id="F00_DATUM_ABC", op_type="datum_csys", workplane="XY", params={"origin": [0, 0, 0]}),
            FeatureOp(op_id="F01_BASE_PLATE", op_type="extrude_box", workplane="XY", params={"length": length, "width": width, "thickness": thickness}, expression_refs=["B01_L", "B02_W", "B03_T"]),
            FeatureOp(op_id="F04_CENTER_SLOT", op_type="cut_slot", workplane="XY", params={"slot_w": slot_w, "slot_l": slot_l, "depth": slot_depth}, expression_refs=["B07_SW", "B07_SL"]),
            FeatureOp(op_id="F05_CBORE_ARRAY", op_type="hole_pattern_rect", workplane="XY", params={"count": 4, "pitch_x": pitch_x, "pitch_y": pitch_y, "hole_d": hole_d, "cbore_d": cbore_d, "cbore_depth": cbore_depth}, expression_refs=["B04_PX", "B05_PY", "B06_HD", "B06_CBD", "B06_CBH"]),
        ],
        expected_bbox_mm=(length, width, thickness),
        expected_volume_mm3=vol_net,
        expected_hole_count=5,  # 4 bolt holes + 1 through slot
        expected_topology_betti=(1, 5, 0),
    )

    steps = [
        ProcessStep(op_no=10, name_en="Face & Contour Mill Datum A/B/C", name_zh="粗精铣六面与基准 A/B/C", setup_datum="A/B/C", machine_type="3-axis VMC", tool_spec="Ø50 Face Mill + Ø12 End Mill", est_minutes=round(4.5 + vol_box / 40000.0, 1)),
        ProcessStep(op_no=20, name_en="Mill Precision Center Slot H8", name_zh="粗精铣中心定位长圆槽 H8", setup_datum="A/B/C", machine_type="3-axis VMC", tool_spec=f"Ø{max(4.0, slot_w - 2.0):.0f} Carbide End Mill", est_minutes=round(3.5 + slot_l / 15.0, 1)),
        ProcessStep(op_no=30, name_en="Drill & Counterbore 4x Mounting Holes", name_zh="钻削并锪平 4×安装沉头孔", setup_datum="A/B/C", machine_type="3-axis VMC", tool_spec=f"Ø{hole_d:.1f} Drill + Ø{cbore_d:.1f} Flat End Mill", est_minutes=4.0),
        ProcessStep(op_no=40, name_en="Deburr & CMM First-Article Inspection", name_zh="去毛刺与三坐标首件全检(FAI)", setup_datum="A/B/C", machine_type="CMM", tool_spec="Ø2 Ruby Probe", est_minutes=3.0),
    ]
    pcard = ProcessCard(
        part_id=part_id,
        revision=revision,
        material=material,
        blank_size_mm=(length + 4.0, width + 4.0, thickness + 2.0),
        steps=steps,
        total_est_minutes=round(sum(s.est_minutes for s in steps), 1),
    )

    return PartSpec(
        part_id=part_id,
        part_family="mounting_plate",
        revision=ctrl_rev,
        params=params,
        dfm_features=dfm_features,
        part_globals={"plate_thickness": thickness, "min_tool_r": min_tool_r},
        dimensions=dims,
        ir=ir,
        process_card=pcard,
        mating_context={
            "mating_key_width_mm": slot_w,
            "mating_key_fit": "h7",
            "slot_fit": "H8",
            "required_min_clearance_mm": 0.0,
            "required_max_clearance_mm": 0.08,
        },
    )
