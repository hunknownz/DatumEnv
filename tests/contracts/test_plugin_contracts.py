"""Tests for plugin contracts: fact/gold/knob separation, MountTable, revisions, overlay."""
from __future__ import annotations

from pathlib import Path
import pytest

from datumenv.contracts import (
    ControlledRevision,
    DatumRef,
    LatentDecl,
    MountTable,
    RevisionDiffItem,
    ToleranceSpec,
    load_config,
)
from datumenv.contracts.overlay import load_private_overlay_dir
from datumenv.contracts.world import validate_latent_schema
from datumenv.worlds.operations.contract import MachineSignalPoint, MachineSignalStream, ShopBatchRef


def test_latent_decl_requires_valid_provenance() -> None:
    schema = {
        "material": LatentDecl("material", "fact"),
        "missing_dim": LatentDecl("missing_dim", "gold"),
        "scan_noise": LatentDecl("scan_noise", "knob"),
    }
    validate_latent_schema(schema)

    with pytest.raises(ValueError, match="Invalid provenance"):
        LatentDecl("bad", "unknown")  # type: ignore[arg-type]


def test_mount_table_enforces_why_not_for_every_unmounted_geometry() -> None:
    mt = MountTable()
    entry = mt.mount(
        "a1_precheck",
        {"single": "LAST", "gated": "LAST"},
        why_not={
            "slices": "Engineering precheck is evaluated at one controlled revision snapshot",
            "multi": "Precheck has no iterative repair loop",
        },
    )
    assert entry.mounts["single"] == "LAST"
    assert mt.subject_for("a1_precheck", "slices") is None

    with pytest.raises(ValueError, match="why_not"):
        mt.mount("incomplete", {"single": "LAST"}, why_not={"gated": "not used"})


def test_cross_world_controlled_revision_binds_to_stage2_ops() -> None:
    rev = ControlledRevision(
        part_id="FLG-1001",
        part_family="bossed_flange",
        revision="Rev B",
        previous_revision="Rev A",
        standard="gb_t",
        general_tol_standard="hb_5800_m",
        datums=[DatumRef(label="A", feature_id="F01_BASE", kind="plane", description="Bottom face")],
        tolerances=[ToleranceSpec(feature_id="F03_BORE", nominal=24.0, iso_fit="H7")],
        revision_diffs=[
            RevisionDiffItem(
                field_path="bore.iso_fit",
                feature_id="F03_BORE",
                change_type="tolerance_tightened",
                old_value="H8",
                new_value="H7",
                affects_tooling=True,
                affects_fai=True,
            )
        ],
    )
    batch = ShopBatchRef(
        batch_id="B-2026-001",
        lot_no="LOT-7075-09",
        revision_ref=rev,
        shop_floor_revision_used="Rev A",  # Stage 3 A+B mismatch!
        fai_completed=False,
        machine_streams=[
            MachineSignalStream(
                machine_id="CNC-03",
                channel="spindle_current",
                unit="A",
                points=[MachineSignalPoint(ts=10, value=14.2, segment="T01_INS01")],
            )
        ],
    )
    assert batch.revision_ref.part_id == "FLG-1001"
    assert batch.shop_floor_revision_used != batch.revision_ref.revision


def test_config_and_private_overlay_loader(tmp_path: Path) -> None:
    overlay_dir = tmp_path / "private_factory"
    overlay_dir.mkdir()
    (overlay_dir / "config.yaml").write_text("defaults:\n  language: en\n", encoding="utf-8")
    (overlay_dir / "sample.job.yaml").write_text("pack: a1_precheck\n", encoding="utf-8")

    ov = load_private_overlay_dir(overlay_dir)
    assert len(ov.private_job_files) == 1

    merged = load_config(overlay_path=overlay_dir / "config.yaml")
    assert merged["defaults"]["language"] == "en"
    assert merged["defaults"]["standard"] == "gb_t"
