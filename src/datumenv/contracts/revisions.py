"""Cross-world manufacturing asset contracts (bridges Stage 1 A -> Stage 2 B -> Stage 3 A+B).

Every synthetic part generated in Engineering World A emits a `ControlledRevision`
object so Operations World B (RFQs, work orders, production batches, FAI records,
machine signals, and recall scopes) can directly reference it without refactoring.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

DrawingStandard = Literal["gb_t", "iso", "asme"]
GeneralTolStandard = Literal["gb_t_1804_m", "gb_t_1804_f", "iso_2768_mk", "hb_5800_m", "hb_5800_f"]
ProjectionAngle = Literal["first_angle", "third_angle"]
LengthUnit = Literal["mm", "inch"]


class DatumRef(BaseModel):
    label: Literal["A", "B", "C"]
    feature_id: str
    kind: Literal["plane", "axis", "center_plane"]
    description: str


class ToleranceSpec(BaseModel):
    feature_id: str
    nominal: float
    unit: LengthUnit = "mm"
    iso_fit: str | None = None  # e.g. "H7", "h6", "g6"
    upper_dev: float | None = None
    lower_dev: float | None = None
    gdt_type: Literal[
        "position", "concentricity", "perpendicularity", "flatness", "parallelism", "runout"
    ] | None = None
    gdt_value: float | None = None
    datum_refs: list[str] = Field(default_factory=list)


class RevisionDiffItem(BaseModel):
    field_path: str
    feature_id: str
    change_type: Literal["modified", "added", "removed", "tolerance_tightened", "tolerance_relaxed"]
    old_value: str
    new_value: str
    affects_tooling: bool = False
    affects_fai: bool = True
    summary: str = ""


class ControlledRevision(BaseModel):
    """First-class controlled engineering revision shared across A, B, and A+B worlds."""

    part_id: str
    part_family: str
    revision: str = "Rev A"
    previous_revision: str | None = None
    release_day: int = 0
    standard: DrawingStandard = "gb_t"
    general_tol_standard: GeneralTolStandard = "gb_t_1804_m"
    projection: ProjectionAngle = "first_angle"
    unit: LengthUnit = "mm"
    material: str = "6061-T6"
    datums: list[DatumRef] = Field(default_factory=list)
    tolerances: list[ToleranceSpec] = Field(default_factory=list)
    revision_diffs: list[RevisionDiffItem] = Field(default_factory=list)
    released_for_production: bool = True
