"""DatumEnv CLI entrypoint (`build / verify / audit / run / report / restamp / export-synth / case-to-job`)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from datumenv import __version__
from datumenv.app.pipeline import (
    audit_batch,
    build_batch,
    report_batch,
    restamp_batch,
    run_offline_batch,
    verify_batch,
)
from datumenv.contracts.overlay import load_config
from datumenv.contracts.pack import PackRegistry
from datumenv.contracts.world import WorldRegistry
from datumenv.synth.case_to_job import dump_job_yaml, extract_abstract_case_spec
from datumenv.synth.exporter import export_synthetic_dataset


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="datumenv",
        description="DatumEnv: Precision-manufacturing synthetic data & verifiable agent environment",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    sub.add_parser("version", help="Print DatumEnv version")

    p_info = sub.add_parser("info", help="Show registered worlds, packs, and loaded config summary")
    p_info.add_argument("--overlay", type=Path, default=None, help="Optional local config overlay YAML")

    p_build = sub.add_parser("build", help="Generate synthetic parts/cases into an isolated batch directory")
    p_build.add_argument("--job", type=Path, default=None, help="Job YAML file")
    p_build.add_argument("--pack", type=str, default=None, help="Built-in pack name (e.g. a1_precheck, a2_revdiff_dfm)")
    p_build.add_argument("--n", type=int, default=24, help="Number of cases to generate")
    p_build.add_argument("--seed", type=str, default="20261209", help="Deterministic generation seed")
    p_build.add_argument("--lang", type=str, default="zh", choices=["zh", "en"], help="Prompt/drawing language")
    p_build.add_argument("--out", type=Path, required=True, help="Output batch directory")

    p_verify = sub.add_parser("verify", help="Run per-item leakage probe and gold re-derivation checks")
    p_verify.add_argument("batch", type=Path, help="Batch directory")

    p_audit = sub.add_parser("audit", help="Run SA-0..SA-9 anti-shortcut & reproducibility audit")
    p_audit.add_argument("batch", type=Path, help="Batch directory")
    p_audit.add_argument("--no-gbm", action="store_true", help="Skip SA-6 scikit-learn GBM check")

    p_run = sub.add_parser("run", help="Run offline reference solvers (or real models in M3)")
    p_run.add_argument("batch", type=Path, help="Batch directory")
    p_run.add_argument("--offline", action="store_true", help="Run zero-cost offline reference solvers")
    p_run.add_argument("--isolated", action="store_true", help="Grade in Layer 4 isolated subprocesses")
    p_run.add_argument("--skip-audit-marker", action="store_true", help="Allow running without .audit_passed marker")

    p_restamp = sub.add_parser("restamp", help="Recompute scores from persisted raw responses without re-running models")
    p_restamp.add_argument("batch", type=Path, help="Batch directory")

    p_report = sub.add_parser("report", help="Enforce publish gate and write report.json")
    p_report.add_argument("batch", type=Path, help="Batch directory")

    p_export = sub.add_parser("export-synth", help="Export audited synthetic dataset (VLM SFT, structured, RLVR)")
    p_export.add_argument("batch", type=Path, help="Batch directory")
    p_export.add_argument("--out", type=Path, required=True, help="Synthetic export output directory")
    p_export.add_argument("--png", action="store_true", help="Also rasterize high-DPI PNG drawings")
    p_export.add_argument("--scan-noise", type=str, default="none", choices=["none", "low", "medium", "high"])
    p_export.add_argument("--skip-audit-marker", action="store_true")

    p_c2j = sub.add_parser("case-to-job", help="Local IP-free converter from plain-text review note to abstract job.yaml")
    p_c2j.add_argument("--text", type=str, required=True, help="Plain-text engineering defect note")
    p_c2j.add_argument("--case-id", type=str, default="SYN-0001")
    p_c2j.add_argument("--lang", type=str, default="zh", choices=["zh", "en"])
    p_c2j.add_argument("--out", type=Path, default=None, help="Optional YAML output file")

    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(f"datumenv {__version__}")
        return 0

    if args.command == "info":
        cfg = load_config(overlay_path=args.overlay)
        worlds = WorldRegistry()
        packs = PackRegistry()
        print(
            json.dumps(
                {
                    "version": __version__,
                    "defaults": cfg.get("defaults", {}),
                    "worlds": worlds.list_names(),
                    "packs": packs.list_names(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "build":
        res = build_batch(
            args.out,
            job_path=args.job,
            pack_name=args.pack,
            n=args.n,
            seed=args.seed,
            language=args.lang,
        )
        print(
            f"[datumenv] build: {res['emitted_cases']}/{res['planned_cases']} case(s) emitted "
            f"(rejected {len(res['rejected_cases'])}) -> {args.out}"
        )
        return 0

    if args.command == "verify":
        res = verify_batch(args.batch)
        print(
            f"[datumenv] verify: {res['n_items']} item(s) · failed {res['n_failed']} · leaked {res['n_leaked']}"
        )
        return 0 if res["passed"] else 1

    if args.command == "audit":
        res = audit_batch(args.batch, run_surface_gbm=not args.no_gbm)
        status = "PASSED" if res["passed"] else "FAILED"
        print(f"[datumenv] audit ({res['pack']}): {status} ({res['n_items']} items)")
        for gname, ginfo in res["gates"].items():
            mark = "OK" if ginfo["passed"] else "RED"
            print(f"  [{mark}] {gname}")
        return 0 if res["passed"] else 1

    if args.command == "run":
        if not args.offline:
            print("[datumenv] Paid/live model runner lands in M3; pass `--offline` for reference solvers.")
            return 2
        res = run_offline_batch(
            args.batch,
            isolated=args.isolated,
            require_audit_marker=not args.skip_audit_marker,
        )
        print(f"[datumenv] run (--offline): {res['n_responses']} response(s) across {res['solvers']}")
        return 0

    if args.command == "restamp":
        res = restamp_batch(args.batch)
        print(f"[datumenv] restamp: {res['restamped_rows']} row(s) updated to {res['judging_sha16']}")
        return 0

    if args.command == "report":
        res = report_batch(args.batch)
        print(f"[datumenv] report ({res['pack']} · judging={res['judging_sha16']}):")
        for row in res["leaderboard"]:
            print(
                f"  {row['solver']:24s} score={row['mean_score']:.3f} "
                f"[{row['ci_low']:.3f}, {row['ci_high']:.3f}] gate_mult={row['hard_gate_mult']:.3f}"
            )
        return 0

    if args.command == "export-synth":
        res = export_synthetic_dataset(
            args.batch,
            args.out,
            render_png=args.png,
            scan_noise=args.scan_noise,
            require_audit_marker=not args.skip_audit_marker,
        )
        print(f"[datumenv] export-synth: {res['n_samples']} samples ({res['n_pngs']} PNGs) -> {args.out}")
        return 0

    if args.command == "case-to-job":
        job = extract_abstract_case_spec(args.text, case_id=args.case_id, language=args.lang)
        txt = dump_job_yaml(job)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(txt, encoding="utf-8")
            print(f"[datumenv] case-to-job -> {args.out}")
        else:
            print(txt)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
