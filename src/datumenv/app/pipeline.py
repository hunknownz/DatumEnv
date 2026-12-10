"""Core batch pipeline: build -> verify -> audit -> run -> restamp -> report."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from datumenv.audit.shared_audit import run_shared_audit
from datumenv.contracts.pack import PackPlugin, PackRegistry
from datumenv.contracts.world import WorldPlugin, WorldRegistry
from datumenv_core import (
    assert_publishable,
    audit as core_audit,
    degenerate,
    hash_seed,
    multiplier,
    stamp_canary,
)
from datumenv_kernel import (
    GradeReport,
    RawWorld,
    SolverOutput,
    SolverPayload,
    VerifierPayload,
    leakage_probe,
    run_inprocess,
    run_isolated,
    split_instance,
)

AUDIT_MARKER_NAME = ".audit_passed"


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(stamp_canary(r), ensure_ascii=False, separators=(",", ":")) + "\n")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_job_spec(
    *,
    job_path: Path | None = None,
    pack_name: str | None = None,
    n: int = 24,
    seed: str | int = 20261209,
    language: str = "zh",
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Load a job specification either from YAML file or dynamically via PackPlugin."""
    pack_reg = packs or PackRegistry()
    if job_path is not None:
        raw = yaml.safe_load(Path(job_path).read_text(encoding="utf-8"))
        if "cases" not in raw:
            p = pack_reg.get(raw["pack"])
            raw["cases"] = p.generate_job_cases(
                int(raw.get("n", n)),
                raw.get("seed", seed),
                str(raw.get("language", language)),
            )
        return raw
    if not pack_name:
        raise ValueError("Must specify either `job_path` or `pack_name`.")
    p = pack_reg.get(pack_name)
    return {
        "pack": pack_name,
        "world": p.world_name,
        "n": n,
        "seed": seed,
        "language": language,
        "cases": p.generate_job_cases(n, seed, language),
    }


def build_batch(
    out_dir: Path,
    *,
    job_path: Path | None = None,
    pack_name: str | None = None,
    n: int = 24,
    seed: str | int = 20261209,
    language: str = "zh",
    worlds: WorldRegistry | None = None,
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Deterministically generate a batch of synthetic worlds and isolated payloads."""
    world_reg = worlds or WorldRegistry()
    pack_reg = packs or PackRegistry()
    job = load_job_spec(
        job_path=job_path,
        pack_name=pack_name,
        n=n,
        seed=seed,
        language=language,
        packs=pack_reg,
    )
    p_name = str(job["pack"])
    pack: PackPlugin = pack_reg.get(p_name)
    w_name = str(job.get("world") or pack.world_name)
    world: WorldPlugin = world_reg.get(w_name)
    effective_seed = job.get("seed", seed)
    lang = str(job.get("language", language))

    emitted_cases: list[dict[str, Any]] = []
    emitted_payloads: list[dict[str, Any]] = []
    emitted_verifiers: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for cspec in job["cases"]:
        cid = str(cspec.get("case_id", "<unnamed>"))
        conflicts = world.validate_case_spec(cspec)
        if conflicts:
            rejected.append({"case_id": cid, "conflicts": conflicts})
            continue
        raw = world.render_case(cspec, seed=effective_seed, pack_name=p_name, language=str(cspec.get("language", lang)))
        sp, vp = split_instance(raw)
        ok_leak, violations = leakage_probe(
            sp,
            extra_forbidden_tokens=pack.emission.extra_forbidden_tokens(raw),
        )
        if not ok_leak:
            rejected.append({"case_id": cid, "conflicts": [f"leakage:{v}" for v in violations]})
            continue
        emitted_cases.append(asdict(raw))
        emitted_payloads.append(asdict(sp))
        emitted_verifiers.append(asdict(vp))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove any stale audit marker on rebuild
    marker = out_dir / AUDIT_MARKER_NAME
    if marker.exists():
        marker.unlink()

    _write_jsonl(out_dir / "cases.jsonl", emitted_cases)
    _write_jsonl(out_dir / "payloads.jsonl", emitted_payloads)
    _write_jsonl(out_dir / "verifiers.jsonl", emitted_verifiers)

    meta = {
        "pack": p_name,
        "world": w_name,
        "language": lang,
        "seed_sha256": hash_seed(effective_seed),  # Never persist raw private seed!
        "world_sha16": world_reg.world_sha(w_name),
        "judging_sha16": pack_reg.judge_sha(p_name),
        "planned_cases": len(job["cases"]),
        "emitted_cases": len(emitted_cases),
        "rejected_cases": rejected,
    }
    (out_dir / "batch.json").write_text(
        json.dumps(stamp_canary(meta), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta


def _load_raw_cases(batch_dir: Path) -> list[RawWorld]:
    rows = _read_jsonl(batch_dir / "cases.jsonl")
    out: list[RawWorld] = []
    for r in rows:
        d = {k: v for k, v in r.items() if k != "_canary"}
        out.append(RawWorld(**d))
    return out


def verify_batch(
    batch_dir: Path,
    *,
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Per-item verification: leakage probe + gold re-derivation check."""
    batch_dir = Path(batch_dir)
    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    pack_reg = packs or PackRegistry()
    pack = pack_reg.get(meta["pack"])
    raws = _load_raw_cases(batch_dir)

    failed = 0
    leaked = 0
    errors: list[str] = []
    for raw in raws:
        sp, _ = split_instance(raw)
        ok_leak, viols = leakage_probe(sp, extra_forbidden_tokens=pack.emission.extra_forbidden_tokens(raw))
        if not ok_leak:
            leaked += 1
            failed += 1
            errors.append(f"{raw.case_id}:leak:{viols[:2]}")
            continue
        rederived = pack.emission.rederive_gold(raw)
        if rederived != str(raw.gold.get("decision", "")):
            failed += 1
            errors.append(f"{raw.case_id}:gold_mismatch")

    return {
        "batch_dir": str(batch_dir),
        "pack": meta["pack"],
        "n_items": len(raws),
        "n_failed": failed,
        "n_leaked": leaked,
        "passed": failed == 0 and len(raws) > 0,
        "errors": errors[:20],
    }


def audit_batch(
    batch_dir: Path,
    *,
    run_surface_gbm: bool = True,
    worlds: WorldRegistry | None = None,
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Run SA-0..SA-9 shared audit and emit `.audit_passed` marker only when all green."""
    batch_dir = Path(batch_dir)
    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    world_reg = worlds or WorldRegistry()
    pack_reg = packs or PackRegistry()
    pack = pack_reg.get(meta["pack"])
    world = world_reg.get(meta["world"])
    raws = _load_raw_cases(batch_dir)

    result = run_shared_audit(
        raws,
        pack=pack,
        world=world,
        planned_n=len(raws),
        run_surface_gbm=run_surface_gbm,
    )
    (batch_dir / "audit.json").write_text(
        json.dumps(stamp_canary(result), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    marker = batch_dir / AUDIT_MARKER_NAME
    if result["passed"]:
        marker.write_text(
            json.dumps(
                {
                    "pack": meta["pack"],
                    "world_sha16": meta["world_sha16"],
                    "payloads_sha16": result["gates"]["SA-9_repro"]["payloads_sha16"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    elif marker.exists():
        marker.unlink()
    return result


def run_offline_batch(
    batch_dir: Path,
    *,
    isolated: bool = False,
    require_audit_marker: bool = True,
    packs: PackRegistry | None = None,
    worlds: WorldRegistry | None = None,
) -> dict[str, Any]:
    """Execute offline reference solvers (oracle / unsafe / stub) and persist raw responses + scores."""
    batch_dir = Path(batch_dir)
    if require_audit_marker and not (batch_dir / AUDIT_MARKER_NAME).is_file():
        raise RuntimeError(
            f"Refusing to run unaudited batch {batch_dir}. Run `datumenv audit` first."
        )
    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    pack_reg = packs or PackRegistry()
    world_reg = worlds or WorldRegistry()
    pack = pack_reg.get(meta["pack"])
    j_sha = pack_reg.judge_sha(pack.name)
    w_sha = world_reg.world_sha(meta["world"])
    raws = _load_raw_cases(batch_dir)

    responses: list[dict[str, Any]] = []
    scores: list[dict[str, Any]] = []

    for sname, sfn in sorted(pack.reference_solvers.items()):
        class _FnSolver:
            name = sname

            def solve(self, payload: SolverPayload) -> SolverOutput:
                return sfn(payload)

        solver = _FnSolver()
        for raw in raws:
            if isolated:
                out, rep = run_isolated(raw, solver=solver, verifier_ref=pack.verifier_ref)
            else:
                out, rep = run_inprocess(raw, solver=solver, verifier=pack.grade)
            rep.judging_sha16 = j_sha
            rep.world_sha16 = w_sha

            responses.append({"solver": sname, "output": asdict(out)})
            row = asdict(rep)
            row["solver"] = sname
            scores.append(row)

    _write_jsonl(batch_dir / "responses.jsonl", responses)
    _write_jsonl(batch_dir / "scores.jsonl", scores)
    return {
        "batch_dir": str(batch_dir),
        "solvers": sorted(pack.reference_solvers),
        "n_responses": len(responses),
        "judging_sha16": j_sha,
    }


def restamp_batch(
    batch_dir: Path,
    *,
    packs: PackRegistry | None = None,
    worlds: WorldRegistry | None = None,
) -> dict[str, Any]:
    """Recompute `scores.jsonl` from persisted `responses.jsonl` without re-calling any model."""
    batch_dir = Path(batch_dir)
    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    pack_reg = packs or PackRegistry()
    world_reg = worlds or WorldRegistry()
    pack = pack_reg.get(meta["pack"])
    j_sha = pack_reg.judge_sha(pack.name)
    w_sha = world_reg.world_sha(meta["world"])

    verifiers = {
        r["case_id"]: VerifierPayload.from_dict({k: v for k, v in r.items() if k != "_canary"})
        for r in _read_jsonl(batch_dir / "verifiers.jsonl")
    }
    responses = _read_jsonl(batch_dir / "responses.jsonl")
    new_scores: list[dict[str, Any]] = []
    for entry in responses:
        sname = str(entry["solver"])
        out = SolverOutput.from_dict(entry["output"])
        vp = verifiers[out.case_id]
        rep = pack.grade(out, vp)
        rep.judging_sha16 = j_sha
        rep.world_sha16 = w_sha
        row = asdict(rep)
        row["solver"] = sname
        new_scores.append(row)

    _write_jsonl(batch_dir / "scores.jsonl", new_scores)
    return {"batch_dir": str(batch_dir), "restamped_rows": len(new_scores), "judging_sha16": j_sha}


def report_batch(
    batch_dir: Path,
    *,
    packs: PackRegistry | None = None,
) -> dict[str, Any]:
    """Verify publish gate (`assert_publishable`) and generate full summary report."""
    batch_dir = Path(batch_dir)
    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    pack_reg = packs or PackRegistry()
    pack = pack_reg.get(meta["pack"])
    current_j_sha = pack_reg.judge_sha(pack.name)

    rows = _read_jsonl(batch_dir / "scores.jsonl")
    assert_publishable(rows, current_j_sha, where=f"report:{pack.name}")

    by_solver: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_solver.setdefault(str(r["solver"]), []).append(r)

    per_item_map = {
        s: [float(r["final_score"]) for r in sorted(srows, key=lambda x: x["case_id"])]
        for s, srows in by_solver.items()
    }
    boot = core_audit.paired_bootstrap_ci(per_item_map, n_draws=1000)

    leaderboard: list[dict[str, Any]] = []
    for s, srows in sorted(by_solver.items()):
        gm = multiplier(srows)
        mean_d = round(sum(float(r["decision_score"]) for r in srows) / len(srows), 4)
        mean_s = boot[s]["mean"]
        leaderboard.append(
            {
                "solver": s,
                "mean_score": mean_s,
                "ci_low": boot[s]["ci_low"],
                "ci_high": boot[s]["ci_high"],
                "mean_decision": mean_d,
                "hard_gate_mult": gm["mult"],
                "n_gated": gm["n_gated_units"],
                "n_items": len(srows),
            }
        )
    leaderboard.sort(key=lambda x: (-x["mean_score"], x["solver"]))

    stubs = [s for s in by_solver if s.startswith("stub_") or s.startswith("unsafe_")]
    oracles = [s for s in by_solver if s == "oracle"]
    ceil_check = degenerate(
        rows,
        stub_solvers=stubs,
        oracle_solvers=oracles,
        dims=["final_score"],
        noise=None,
    )

    rep = {
        "pack": pack.name,
        "world": meta["world"],
        "language": meta["language"],
        "seed_sha256": meta["seed_sha256"],
        "world_sha16": meta["world_sha16"],
        "judging_sha16": current_j_sha,
        "leaderboard": leaderboard,
        "degenerate_check": ceil_check,
    }
    (batch_dir / "report.json").write_text(
        json.dumps(stamp_canary(rep), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return rep
