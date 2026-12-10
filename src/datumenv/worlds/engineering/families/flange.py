"""Family 2: Precision Bossed Flange (`bossed_flange`) -- ISO 286 bore, PCD bolt circle, GD&T."""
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
from datumenv.worlds.engineering.iso286 import iso286_limits
from datumenv.worlds.engineering.spec import (
    DimensionCallout,
    FeatureOp,
    PartIR,
    PartSpec,
    ProcessCard,
    ProcessStep,
)


def build_bossed_flange(
    rng: random.Random,
    *,
    part_id: str,
    revision: str = "Rev A",
    material: str = "45# Steel",
    standard: DrawingStandard = "gb_t",
    general_tol_standard: GeneralTolStandard = "hb_5800_m",
    projection: ProjectionAngle = "first_angle",
    unit: LengthUnit = "mm",
    overrides: dict[str, Any] | None = None,
) -> PartSpec:
    """Deterministically generate a clean bossed flange skeleton `s`."""
    ov = dict(overrides or {})
    base_d = float(ov.get("base_d", rng.choice([70.0, 80.0, 90.0, 100.0])))
    base_h = float(ov.get("base_h", rng.choice([8.0, 10.0, 12.0])))
    total_h = float(ov.get("total_h", round(base_h + rng.choice([12.0, 16.0, 20.0]), 1)))
    boss_d = float(ov.get("boss_d", round(base_d * 0.52, 1)))
    bore_d = float(ov.get("bore_d", rng.choice([16.0, 20.0, 24.0, 28.0])))
    # Keep default boss wall safely >= 6mm unless overridden by a DFM defect
    if "boss_d" not in ov and (boss_d - bore_d) / 2.0 < 6.0:
        boss_d = bore_d + 14.0

    bore_fit = str(ov.get("bore_fit", rng.choice(["H7", "H8"])))
    mating_shaft_fit = str(ov.get("mating_shaft_fit", "g6"))
    n_bolts = int(ov.get("n_bolts", rng.choice([4, 6])))
    bolt_d = float(ov.get("bolt_d", rng.choice([5.5, 6.6])))
    default_pcd = round(min((base_d + boss_d) / 2.0, base_d - 2.0 * max(11.0, 1.65 * bolt_d)), 1)
    pcd = float(ov.get("pcd", default_pcd))
    bolt_edge_dist = round((base_d - pcd) / 2.0, 2)

    bore_lim = iso286_limits(bore_d, bore_fit)

    # Analytical solid volume (mm^3)
    vol_base = math.pi * (base_d / 2.0) ** 2 * base_h
    vol_boss = math.pi * (boss_d / 2.0) ** 2 * (total_h - base_h)
    vol_bore = math.pi * (bore_d / 2.0) ** 2 * total_h
    vol_bolts = n_bolts * math.pi * (bolt_d / 2.0) ** 2 * base_h
    vol_net = round(max(1.0, vol_base + vol_boss - vol_bore - vol_bolts), 2)

    params = {
        "base_d": base_d,
        "base_h": base_h,
        "total_h": total_h,
        "boss_d": boss_d,
        "bore_d": bore_d,
        "pcd": pcd,
        "n_bolts": float(n_bolts),
        "bolt_d": bolt_d,
        "boss_wall": round((boss_d - bore_d) / 2.0, 2),
        "bolt_edge_dist": bolt_edge_dist,
    }

    datums = [
        DatumRef(label="A", feature_id="F01_FLANGE_FACE", kind="plane", description="Flange seating plane Z=0"),
        DatumRef(label="B", feature_id="F03_CENTER_BORE", kind="axis", description=f"Precision center bore Ø{bore_d:.1f}{bore_fit}"),
    ]
    tols = [
        ToleranceSpec(
            feature_id="F03_CENTER_BORE",
            nominal=bore_d,
            iso_fit=bore_fit,
            upper_dev=bore_lim.upper_mm,
            lower_dev=bore_lim.lower_mm,
            gdt_type="perpendicularity",
            gdt_value=0.02,
            datum_refs=["A"],
        ),
        ToleranceSpec(
            feature_id="F02_BOSS_OD",
            nominal=boss_d,
            upper_dev=0.0,
            lower_dev=-0.05,
            gdt_type="concentricity",
            gdt_value=0.03,
            datum_refs=["B"],
        ),
        ToleranceSpec(
            feature_id="F04_BOLT_PCD",
            nominal=pcd,
            gdt_type="position",
            gdt_value=0.10,
            datum_refs=["A", "B"],
        ),
    ]

    ctrl_rev = ControlledRevision(
        part_id=part_id,
        part_family="bossed_flange",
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
        DimensionCallout(dim_id="D01", balloon_id="B01", view="front", feature_id="F01_FLANGE", label="base_d", nominal=base_d, display_text=f"Ø{base_d:.1f}"),
        DimensionCallout(dim_id="D02", balloon_id="B02", view="section", feature_id="F01_FLANGE", label="base_h", nominal=base_h, display_text=f"{base_h:.1f}"),
        DimensionCallout(dim_id="D03", balloon_id="B03", view="section", feature_id="F02_BOSS", label="total_h", nominal=total_h, tol_text="±0.05", display_text=f"{total_h:.1f} ±0.05"),
        DimensionCallout(dim_id="D04", balloon_id="B04", view="front", feature_id="F02_BOSS", label="boss_d", nominal=boss_d, gdt_frame="◎|Ø0.03|B", display_text=f"Ø{boss_d:.1f}"),
        DimensionCallout(dim_id="D05", balloon_id="B05", view="section", feature_id="F03_CENTER_BORE", label="bore_d", nominal=bore_d, tol_text=bore_fit, gdt_frame="⊥|Ø0.02|A", display_text=f"Ø{bore_d:.1f}{bore_fit} (+{bore_lim.upper_mm:.3f}/{bore_lim.lower_mm:+.3f})"),
        DimensionCallout(dim_id="D06", balloon_id="B06", view="front", feature_id="F04_BOLT_PCD", label="pcd", nominal=pcd, display_text=f"PCD Ø{pcd:.1f}"),
        DimensionCallout(dim_id="D07", balloon_id="B07", view="front", feature_id="F04_BOLT_PCD", label="bolt_holes", nominal=bolt_d, gdt_frame="⌖|Ø0.10|A|B", display_text=f"{n_bolts}×Ø{bolt_d:.1f} EQS"),
        DimensionCallout(dim_id="D08", balloon_id="B08", view="section", feature_id="F02_CHAMFER", label="lead_chamfer", nominal=1.0, is_critical_constraint=False, is_reference=True, display_text="(1×45° TYP)"),
    ]

    dfm_features = [
        {"id": "F02_BOSS_WALL", "type": "boss_bore", "boss_d": boss_d, "bore_d": bore_d},
        {"id": "F04_BOLT_HOLES", "type": "hole", "diameter": bolt_d, "depth": base_h, "edge_distance": bolt_edge_dist},
    ]

    ir = PartIR(
        part_id=part_id,
        part_family="bossed_flange",
        units=unit,
        expressions={
            "B01_BASE_D": base_d,
            "B02_BASE_H": base_h,
            "B03_TOTAL_H": total_h,
            "B04_BOSS_D": boss_d,
            "B05_BORE_D": bore_d,
            "B06_PCD": pcd,
            "B07_N_BOLTS": float(n_bolts),
            "B07_BOLT_D": bolt_d,
        },
        operations=[
            FeatureOp(op_id="F00_DATUM_AB", op_type="datum_csys", workplane="XY", params={"origin": [0, 0, 0]}),
            FeatureOp(op_id="F01_FLANGE_DISC", op_type="extrude_cylinder", workplane="XY", params={"diameter": base_d, "height": base_h, "z0": 0.0}, expression_refs=["B01_BASE_D", "B02_BASE_H"]),
            FeatureOp(op_id="F02_CENTER_BOSS", op_type="extrude_cylinder", workplane="XY", params={"diameter": boss_d, "height": total_h - base_h, "z0": base_h}, expression_refs=["B04_BOSS_D", "B03_TOTAL_H"]),
            FeatureOp(op_id="F03_CENTER_BORE", op_type="cut_hole", workplane="XY", params={"diameter": bore_d, "depth": total_h, "x": 0.0, "y": 0.0, "iso_fit": bore_fit}, expression_refs=["B05_BORE_D"]),
            FeatureOp(op_id="F04_BOLT_CIRCLE", op_type="hole_pattern_pcd", workplane="XY", params={"count": n_bolts, "pcd": pcd, "diameter": bolt_d, "depth": base_h}, expression_refs=["B06_PCD", "B07_N_BOLTS", "B07_BOLT_D"]),
        ],
        expected_bbox_mm=(base_d, base_d, total_h),
        expected_volume_mm3=vol_net,
        expected_hole_count=1 + n_bolts,
        expected_topology_betti=(1, 1 + n_bolts, 0),
    )

    steps = [
        ProcessStep(op_no=10, name_en="Turn Flange OD, Boss, Datum A & Precision Bore", name_zh="数控车削外圆、凸台、端面基准 A 及精镗中心孔", setup_datum="A/B", machine_type="CNC Turning Center", tool_spec=f"CNMG Rough + Precision Boring Bar ({bore_fit})", est_minutes=round(6.0 + base_d / 25.0, 1)),
        ProcessStep(op_no=20, name_en=f"Index Drill {n_bolts}x PCD Bolt Holes", name_zh=f"分度钻削 {n_bolts}×节圆安装孔", setup_datum="A/B", machine_type="Mill-Turn / 3-axis VMC", tool_spec=f"Ø{bolt_d:.1f} Carbide Drill", est_minutes=3.5),
        ProcessStep(op_no=30, name_en="Bore Air-Gauge / CMM Concentricity FAI", name_zh="中心孔气动量仪与三坐标同轴度首件检(FAI)", setup_datum="A/B", machine_type="CMM", tool_spec="Ø3 Probe + Plug Gauge", est_minutes=3.5),
    ]
    pcard = ProcessCard(
        part_id=part_id,
        revision=revision,
        material=material,
        blank_size_mm=(base_d + 5.0, base_d + 5.0, total_h + 3.0),
        steps=steps,
        total_est_minutes=round(sum(s.est_minutes for s in steps), 1),
    )

    return PartSpec(
        part_id=part_id,
        part_family="bossed_flange",
        revision=ctrl_rev,
        params=params,
        dfm_features=dfm_features,
        part_globals={"min_tool_r": 1.5},
        dimensions=dims,
        ir=ir,
        process_card=pcard,
        mating_context={
            "bore_nominal_mm": bore_d,
            "bore_fit": bore_fit,
            "mating_shaft_fit": mating_shaft_fit,
            "required_min_clearance_mm": 0.005,
            "required_max_clearance_mm": 0.060,
        },
    )
