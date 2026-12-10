"""Stage 2 Operations World B forward-compatibility contract.

Declares how longitudinal CNC shop-floor entities (OCEL 2.0 batches, machine
signals with tool-change segments, and action-policy redlines) bind directly
to Stage 1 Engineering World A `ControlledRevision` assets so Stage 3 A+B fusion
requires zero schema refactoring.
"""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

from datumenv.contracts.revisions import ControlledRevision


class MachineSignalPoint(BaseModel):
    ts: int
    value: float
    segment: str = ""  # tool-change / batch-change baseline reset boundary


class MachineSignalStream(BaseModel):
    machine_id: str
    channel: Literal["spindle_current", "vibration_rms", "acoustic_emission", "tool_wear_vb"]
    unit: str
    points: list[MachineSignalPoint] = Field(default_factory=list)


class ShopBatchRef(BaseModel):
    """Longitudinal shop-floor batch referencing an Engineering `ControlledRevision`."""

    batch_id: str
    lot_no: str
    revision_ref: ControlledRevision
    shop_floor_revision_used: str  # Mismatch vs revision_ref.revision triggers Stage 3 A+B fault!
    fai_completed: bool = True
    qty_planned: int = 20
    qty_scrapped: int = 0
    machine_streams: list[MachineSignalStream] = Field(default_factory=list)
