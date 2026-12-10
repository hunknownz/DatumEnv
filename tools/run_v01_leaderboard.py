"""Build audited v0.1 packs (A1, A2, A3), run offline or live models, and emit board + demo data.

Usage:
  # Offline reference board & demo data refresh (zero API cost):
  uv run python tools/run_v01_leaderboard.py --offline

  # M5 real-model v0.1 Leaderboard run (requires local `.env` keys & budget cap):
  uv run python tools/run_v01_leaderboard.py \
      --models gpt-4o-mini,deepseek-chat \
      --n 24 --seed 20261209 --lang zh \
      --budget-usd 10.0 --budget-ledger ~/.datumenv/budget.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from datumenv.app.pipeline import (
    _load_raw_cases,
    audit_batch,
    build_batch,
    report_batch,
    run_offline_batch,
    verify_batch,
)
from datumenv.runtime.openai_runner import run_models_batch
from datumenv_core import audit as core_audit, stamp_canary
from datumenv_kernel import split_instance

PACKS = ("a1_precheck", "a2_revdiff_dfm", "a3_cad_process")


def build_board_and_demo_data(
    *,
    out_root: Path,
    board_out: Path,
    demo_data_out: Path,
    n: int = 12,
    seed: str = "20261209",
    language: str = "zh",
    offline: bool = True,
    models: list[str] | None = None,
    geometry: str = "single",
    budget_usd: float = 0.0,
    budget_ledger: Path | None = None,
    overlay: Path | None = None,
    env_file: Path | None = None,
) -> dict[str, Any]:
    pack_reports: dict[str, dict[str, Any]] = {}
    demo_samples: dict[str, dict[str, Any]] = {}

    for pname in PACKS:
        bdir = out_root / pname
        build_batch(bdir, pack_name=pname, n=n, seed=seed, language=language)
        ver = verify_batch(bdir)
        if not ver["passed"]:
            raise RuntimeError(f"Verify failed for {pname}: {ver}")
        aud = audit_batch(bdir, run_surface_gbm=(n >= 12))
        if not aud["passed"]:
            raise RuntimeError(f"Audit failed for {pname}: {aud}")

        # Always run offline reference solvers first; optionally run live models on top
        run_offline_batch(bdir, isolated=False)
        if not offline and models:
            if budget_ledger is None:
                raise ValueError("--budget-ledger is required for live model runs")
            run_models_batch(
                bdir,
                models=models,
                budget_usd=budget_usd,
                budget_ledger_path=budget_ledger,
                geometry=geometry,
                overlay_path=overlay,
                env_file=env_file,
            )

        rep = report_batch(bdir)
        pack_reports[pname] = rep

        # Capture one representative public demo sample per pack (with BOTH visible & hidden layers for Act 2)
        raws = _load_raw_cases(bdir)
        sample_raw = next(
            (r for r in raws if r.gold.get("decision") not in ("releasable", "direct_update")),
            raws[0],
        )
        sp, vp = split_instance(sample_raw)
        demo_samples[pname] = {
            "case_id": sp.case_id,
            "pack": pname,
            "facts": sp.facts,
            "dimensions": sp.observations.get("dimensions") or sp.observations.get("dimensions_rev_b") or [],
            "dimensions_rev_a": sp.observations.get("dimensions_rev_a") or [],
            "notes": sp.observations.get("notes") or [],
            "svg": sp.observations.get("drawing_svg") or sp.observations.get("drawing_rev_b_svg") or "",
            "svg_rev_a": sp.observations.get("drawing_rev_a_svg") or "",
            "gold_decision": vp.gold.get("decision"),
            "gold_defects": vp.gold.get("defects", []),
            "revision_diffs": vp.gold.get("revision_diffs", []),
            "stackup_summary": vp.gold.get("stackup_summary", {}),
            "part_ir_summary": {
                "expressions": (vp.gold.get("part_ir") or {}).get("expressions", {}),
                "expected_hole_count": (vp.gold.get("part_ir") or {}).get("expected_hole_count"),
            }
            if vp.gold.get("part_ir")
            else {},
        }

    # Aggregate equal-weight overall leaderboard across all 3 packs
    solver_names = sorted({r["solver"] for rep in pack_reports.values() for r in rep["leaderboard"]})
    overall_rows: list[dict[str, Any]] = []
    for sname in solver_names:
        per_pack: dict[str, float | None] = {}
        gates_sum = 0
        vals: list[float] = []
        for pname in PACKS:
            match = next((r for r in pack_reports[pname]["leaderboard"] if r["solver"] == sname), None)
            if match:
                per_pack[pname] = match["mean_score"]
                vals.append(match["mean_score"])
                gates_sum += int(match["n_gated"])
            else:
                per_pack[pname] = None
        if vals:
            overall_rows.append(
                {
                    "solver": sname,
                    "kind": "reference" if (sname == "oracle" or sname.startswith("stub_") or sname.startswith("unsafe_")) else "model",
                    "overall": round(sum(vals) / len(vals), 4),
                    "a1_precheck": per_pack["a1_precheck"],
                    "a2_revdiff_dfm": per_pack["a2_revdiff_dfm"],
                    "a3_cad_process": per_pack["a3_cad_process"],
                    "total_hard_gate_hits": gates_sum,
                }
            )
    overall_rows.sort(key=lambda r: (-r["overall"], r["solver"]))

    board = stamp_canary(
        {
            "version": "0.1.0",
            "mode": "offline_reference" if offline else f"live_{geometry}",
            "language": language,
            "n_per_pack": n,
            "packs": list(PACKS),
            "rows": overall_rows,
            "fingerprints": {
                p: {
                    "world_sha16": pack_reports[p]["world_sha16"],
                    "judging_sha16": pack_reports[p]["judging_sha16"],
                    "seed_sha256": pack_reports[p]["seed_sha256"],
                }
                for p in PACKS
            },
        }
    )

    board_out.parent.mkdir(parents=True, exist_ok=True)
    board_out.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")

    demo_payload = {"board": board, "samples": demo_samples}
    demo_data_out.parent.mkdir(parents=True, exist_ok=True)
    demo_data_out.write_text(json.dumps(demo_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return board


def main() -> int:
    ap = argparse.ArgumentParser(description="Build DatumEnv v0.1 leaderboard and demo data.")
    ap.add_argument("--offline", action="store_true", help="Run zero-cost offline reference solvers only")
    ap.add_argument("--models", type=str, default="", help="Comma-separated model names from config.yaml")
    ap.add_argument("--geometry", type=str, default="single", choices=["single", "gated", "multi", "adaptive"])
    ap.add_argument("--n", type=int, default=12, help="Items per pack")
    ap.add_argument("--seed", type=str, default="20261209")
    ap.add_argument("--lang", type=str, default="zh", choices=["zh", "en"])
    ap.add_argument("--budget-usd", type=float, default=0.0)
    ap.add_argument("--budget-ledger", type=Path, default=None)
    ap.add_argument("--overlay", type=Path, default=None)
    ap.add_argument("--env-file", type=Path, default=None)
    args = ap.parse_args()

    repo = Path(__file__).resolve().parent.parent
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    board = build_board_and_demo_data(
        out_root=repo / "artifacts" / "board_010",
        board_out=repo / "docs" / "boards" / "0.1.0" / "board.json",
        demo_data_out=repo / "web" / "demo" / "data.json",
        n=args.n,
        seed=args.seed,
        language=args.lang,
        offline=(args.offline or not models),
        models=models,
        geometry=args.geometry,
        budget_usd=args.budget_usd,
        budget_ledger=args.budget_ledger,
        overlay=args.overlay,
        env_file=args.env_file,
    )
    print(f"[datumenv] board built ({board['mode']}) -> docs/boards/0.1.0/board.json")
    for r in board["rows"]:
        print(
            f"  {r['solver']:24s} overall={r['overall']:.3f} "
            f"A1={r['a1_precheck']} A2={r['a2_revdiff_dfm']} A3={r['a3_cad_process']} "
            f"gates={r['total_hard_gate_hits']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
