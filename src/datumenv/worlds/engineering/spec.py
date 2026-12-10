"""Typed declarative specification models for Engineering World A.

Everything is CAD-library-agnostic (`PartSpec` & `PartIR`) so core installs
require only `pyyaml + pydantic`, while optional `[cad]` compiles `PartIR`
directly into OCCT/build123d STEP solids.
"""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

from datumenv.contracts.revisions import ControlledRevision


class FeatureOp(BaseModel):
    """One declarative parametric modeling step in `PartIR` (aligned with PartFeatureIR)."""

    op_id: str
    op_type: Literal[
        "datum_csys",
        "extrude_box",
        "extrude_cylinder",
        "revolve",
        "cut_hole",
        "cut_counterbore",
        "cut_slot",
        "add_rib",
        "fillet",
        "chamfer",
        "hole_pattern_rect",
        "hole_pattern_pcd",
    ]
    workplane: Literal["XY", "XZ", "YZ"] = "XY"
    params: dict[str, Any] = Field(default_factory=dict)
    expression_refs: list[str] = Field(default_factory=list)


class PartIR(BaseModel):
    """Declarative CAD intermediate representation compiled by optional `[cad]` backend."""

    schema_version: str = "datumenv.part_ir.v1"
    part_id: str
    part_family: str
    units: Literal["mm", "inch"] = "mm"
    expressions: dict[str, float] = Field(default_factory=dict)
    operations: list[FeatureOp] = Field(default_factory=list)
    expected_bbox_mm: tuple[float, float, float]
    expected_volume_mm3: float
    expected_hole_count: int = 0
    expected_topology_betti: tuple[int, int, int] = (1, 0, 0)  # (b0 components, b1 tunnels, b2 cavities)


class DimensionCallout(BaseModel):
    """One dimension or GD&T annotation rendered on the 2D engineering drawing."""

    dim_id: str
    balloon_id: str
    view: Literal["front", "top", "side", "section", "title_block"]
    feature_id: str
    label: str
    nominal: float
    unit: Literal["mm", "inch"] = "mm"
    tol_text: str = ""
    is_critical_constraint: bool = True
    is_reference: bool = False
    gdt_frame: str = ""
    display_text: str = ""


class ProcessStep(BaseModel):
    op_no: int
    name_en: str
    name_zh: str
    setup_datum: str
    machine_type: str
    tool_spec: str
    est_minutes: float


class ProcessCard(BaseModel):
    part_id: str
    revision: str
    material: str
    blank_size_mm: tuple[float, float, float]
    steps: list[ProcessStep] = Field(default_factory=list)
    total_est_minutes: float = 0.0
    requires_fai: bool = True


class PartSpec(BaseModel):
    """Complete clean truth skeleton `s(z, theta)` of one parametric machined part."""

    part_id: str
    part_family: Literal["mounting_plate", "bossed_flange", "ribbed_bracket"]
    revision: ControlledRevision
    params: dict[str, float]
    dfm_features: list[dict[str, Any]]
    part_globals: dict[str, Any] = Field(default_factory=dict)
    dimensions: list[DimensionCallout]
    ir: PartIR
    process_card: ProcessCard
    mating_context: dict[str, Any] = Field(default_factory=dict)
