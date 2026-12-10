"""Optional `[cad]` 3D B-Rep backend (`build123d` / `cadquery-ocp`) and orthogonal 3D scorer.

Inspired by Hugging Face `CADGenBench` & `cad-bench`:
- Hard CAD Validity Gate (watertight solid, positive volume, valid B-Rep)
- Orthogonal 3D score: `0.4 * shape_similarity + 0.4 * interface_match + 0.2 * topology_match`
- Lazy imports keep core `datumenv` completely free of heavy OCCT dependencies.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datumenv.worlds.engineering.spec import PartIR


@dataclass(frozen=True)
class Cad3DMetrics:
    is_valid: bool
    shape_similarity: float
    interface_match: float
    topology_match: float
    cad_score: float
    bbox_mm: tuple[float, float, float] | None = None
    volume_mm3: float | None = None
    error: str = ""


def is_cad_available() -> bool:
    """Return True if optional `[cad]` (`build123d` + `OCP`) packages are installed."""
    try:
        import build123d  # noqa: F401
        return True
    except ImportError:
        return False


def compile_part_ir_to_step(ir: PartIR, step_path: Path) -> dict[str, Any]:
    """Compile a declarative `PartIR` into a real B-Rep solid via `build123d` and export STEP."""
    try:
        import build123d as bd
    except ImportError as exc:
        raise RuntimeError(
            '3D STEP compilation requires optional extra: pip install "datumenv[cad]"'
        ) from exc

    fam = ir.part_family
    e = ir.expressions

    if fam == "mounting_plate":
        L, W, T = e["B01_L"], e["B02_W"], e["B03_T"]
        px, py = e["B04_PX"], e["B05_PY"]
        hd, cbd, cbh = e["B06_HD"], e["B06_CBD"], e["B06_CBH"]
        sw, sl = e["B07_SW"], e["B07_SL"]
        with bd.BuildPart() as bp:
            bd.Box(L, W, T, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
            with bd.Locations((0, 0, T)):
                bd.CounterBoreHole(hd / 2, cbd / 2, cbh, depth=T, mode=bd.Mode.ADD) if False else None
            # Cut center slot
            with bd.BuildSketch(bp.faces().sort_by(bd.Axis.Z)[-1]):
                bd.SlotOverall(sl, sw)
            bd.extrude(amount=-T, mode=bd.Mode.SUBTRACT)
            # Cut 4 counterbore holes
            pts = [(-px / 2, -py / 2), (px / 2, -py / 2), (-px / 2, py / 2), (px / 2, py / 2)]
            with bd.Locations([(x, y, T) for x, y in pts]):
                bd.CounterBoreHole(radius=hd / 2, counter_bore_radius=cbd / 2, counter_bore_depth=cbh, depth=T)
        part = bp.part
    elif fam == "bossed_flange":
        base_d, base_h, total_h = e["B01_BASE_D"], e["B02_BASE_H"], e["B03_TOTAL_H"]
        boss_d, bore_d = e["B04_BOSS_D"], e["B05_BORE_D"]
        pcd, n_bolts, bolt_d = e["B06_PCD"], int(e["B07_N_BOLTS"]), e["B07_BOLT_D"]
        with bd.BuildPart() as bp:
            bd.Cylinder(radius=base_d / 2, height=base_h, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
            with bd.Locations((0, 0, base_h)):
                bd.Cylinder(radius=boss_d / 2, height=total_h - base_h, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
            with bd.Locations((0, 0, total_h)):
                bd.Hole(radius=bore_d / 2, depth=total_h)
            bolt_pts = [
                (
                    (pcd / 2) * math.cos(2 * math.pi * i / n_bolts),
                    (pcd / 2) * math.sin(2 * math.pi * i / n_bolts),
                    base_h,
                )
                for i in range(n_bolts)
            ]
            with bd.Locations(bolt_pts):
                bd.Hole(radius=bolt_d / 2, depth=base_h)
        part = bp.part
    else:
        # ribbed_bracket
        bl, bw, uh, wt = e["B01_BL"], e["B02_BW"], e["B03_UH"], e["B04_WT"]
        rt = e["B05_RT"]
        bhd, shd, shz = e["B07_BHD"], e["B08_SHD"], e["B08_SHZ"]
        with bd.BuildPart() as bp:
            bd.Box(bl, bw, wt, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
            with bd.Locations((0, 0, wt)):
                bd.Box(wt, bw, uh - wt, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
            # Gusset rib in XZ midplane
            with bd.BuildSketch(bd.Plane.XZ):
                with bd.BuildLine():
                    p1 = (wt, wt)
                    p2 = (bl - 6.0, wt)
                    p3 = (wt, uh - 6.0)
                    bd.Line(p1, p2)
                    bd.Line(p2, p3)
                    bd.Line(p3, p1)
                bd.make_face()
            bd.extrude(amount=rt / 2, both=True)
            # Base holes
            bpitch = bw * 0.50
            with bd.Locations([(bl * 0.68, -bpitch / 2, wt), (bl * 0.68, bpitch / 2, wt)]):
                bd.Hole(radius=bhd / 2, depth=wt)
            # Side holes along +X through upright wall
            with bd.Locations(
                [
                    bd.Location((wt, -bpitch / 2, shz), (0, -90, 0)),
                    bd.Location((wt, bpitch / 2, shz), (0, -90, 0)),
                ]
            ):
                bd.Hole(radius=shd / 2, depth=wt)
        part = bp.part

    step_path.parent.mkdir(parents=True, exist_ok=True)
    bd.export_step(part, str(step_path))
    bb = part.bounding_box()
    return {
        "step_path": str(step_path),
        "is_valid": bool(part.is_valid()),
        "bbox_mm": (round(bb.size.X, 3), round(bb.size.Y, 3), round(bb.size.Z, 3)),
        "volume_mm3": round(float(part.volume), 2),
        "n_faces": len(part.faces()),
        "n_solids": len(part.solids()),
    }


def score_step_against_ir(
    step_path: Path,
    gold_ir: PartIR,
    *,
    noop_baseline_shape: float | None = None,
) -> Cad3DMetrics:
    """Tool-agnostic CADGenBench-inspired scoring of any candidate STEP file."""
    try:
        import build123d as bd
    except ImportError:
        return Cad3DMetrics(
            is_valid=False,
            shape_similarity=0.0,
            interface_match=0.0,
            topology_match=0.0,
            cad_score=0.0,
            error='Optional extra missing: pip install "datumenv[cad]"',
        )

    try:
        shape = bd.import_step(str(step_path))
        solids = shape.solids()
        if not solids or not shape.is_valid() or float(shape.volume) <= 0.0:
            return Cad3DMetrics(False, 0.0, 0.0, 0.0, 0.0, error="invalid_or_empty_solid")
        bb = shape.bounding_box()
        cand_dims = sorted((float(bb.size.X), float(bb.size.Y), float(bb.size.Z)))
        gold_dims = sorted(gold_ir.expected_bbox_mm)
        dim_errs = [abs(c - g) / max(1.0, g) for c, g in zip(cand_dims, gold_dims)]
        bbox_sim = max(0.0, 1.0 - sum(dim_errs) / 3.0)
        vol = float(shape.volume)
        vol_sim = max(0.0, 1.0 - abs(vol - gold_ir.expected_volume_mm3) / max(1.0, gold_ir.expected_volume_mm3))
        shape_sim = round(0.5 * bbox_sim + 0.5 * vol_sim, 4)

        if noop_baseline_shape is not None and noop_baseline_shape < 0.999:
            # CADGenBench editing no-op renormalization
            shape_sim = round(max(0.0, (shape_sim - noop_baseline_shape) / (1.0 - noop_baseline_shape)), 4)

        # Cylindrical faces approximate bolt/bore functional interfaces
        cyl_faces = [f for f in shape.faces() if str(f.geom_type).upper().endswith("CYLINDER")]
        expected_cyl = max(1, gold_ir.expected_hole_count)
        interface_match = round(max(0.0, 1.0 - abs(len(cyl_faces) - expected_cyl) / max(expected_cyl, len(cyl_faces))), 4)

        # Component count + Euler/hole proxy for Betti topology agreement
        b0_ok = 1.0 if len(solids) == gold_ir.expected_topology_betti[0] else 0.0
        topo_match = round(0.5 * b0_ok + 0.5 * interface_match, 4)

        cad_score = round(0.4 * shape_sim + 0.4 * interface_match + 0.2 * topo_match, 4)
        return Cad3DMetrics(
            is_valid=True,
            shape_similarity=shape_sim,
            interface_match=interface_match,
            topology_match=topo_match,
            cad_score=cad_score,
            bbox_mm=(round(bb.size.X, 3), round(bb.size.Y, 3), round(bb.size.Z, 3)),
            volume_mm3=round(vol, 2),
        )
    except Exception as exc:
        return Cad3DMetrics(False, 0.0, 0.0, 0.0, 0.0, error=str(exc))


def execute_cad_code_isolated(code: str, out_step: Path, *, timeout_s: float = 30.0) -> tuple[bool, str]:
    """Execute untrusted candidate `build123d` / `cadquery` code in an isolated subprocess."""
    runner_snippet = (
        "import pathlib, sys\n"
        "ns = {}\n"
        "exec(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'), ns)\n"
        "part = ns.get('part') or ns.get('result')\n"
        "if part is None:\n"
        "    raise RuntimeError('Script must assign top-level `part` or `result`')\n"
        "out = sys.argv[2]\n"
        "try:\n"
        "    import build123d as bd\n"
        "    bd.export_step(part, out)\n"
        "except Exception:\n"
        "    import cadquery as cq\n"
        "    cq.exporters.export(part, out)\n"
    )
    with tempfile.TemporaryDirectory(prefix="datumenv_cad_exec_") as tmp:
        cand_py = Path(tmp) / "candidate.py"
        cand_py.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-c", runner_snippet, str(cand_py), str(out_step)],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0 or not out_step.is_file():
            return False, proc.stderr.strip() or "candidate script failed to export STEP"
    return True, ""
