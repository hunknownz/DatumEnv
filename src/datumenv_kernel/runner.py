"""Kernel runners enforcing build -> leakage_probe -> solve -> isolated grade."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Iterable, Protocol

from .isolation import leakage_probe, split_instance
from .schema import GradeReport, RawWorld, SolverOutput, SolverPayload, VerifierPayload


class Solver(Protocol):
    """Static type boundary: a solver ONLY ever receives a `SolverPayload`."""

    name: str

    def solve(self, payload: SolverPayload) -> SolverOutput: ...


VerifierFn = Callable[[SolverOutput, VerifierPayload], GradeReport]


def run_inprocess(
    raw: RawWorld,
    *,
    solver: Solver,
    verifier: VerifierFn,
    until_T: int | None = None,
    extra_forbidden_tokens: Iterable[str] = (),
) -> tuple[SolverOutput, GradeReport]:
    """Run build -> leakage_probe -> solve -> grade in-process (fast unit testing)."""
    sp, vp = split_instance(raw, until_T=until_T)
    leakage_probe(sp, until_T=sp.until_T, extra_forbidden_tokens=extra_forbidden_tokens, raise_on_hit=True)
    output = solver.solve(sp)
    report = verifier(output, vp)
    return output, report


def grade_in_subprocess(
    output: SolverOutput,
    vp: VerifierPayload,
    *,
    verifier_ref: str,
    timeout_s: float = 30.0,
) -> GradeReport:
    """Layer 4 isolation: execute verifier in a fresh child process over stdin/stdout."""
    req = {
        "verifier_fn": verifier_ref,
        "solver_output": asdict(output),
        "verifier_payload": asdict(vp),
    }
    proc = subprocess.run(
        [sys.executable, "-m", "datumenv_kernel.verifier_main"],
        input=json.dumps(req, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=timeout_s,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Isolated verifier subprocess failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    return GradeReport.from_dict(json.loads(proc.stdout))


def run_isolated(
    raw: RawWorld,
    *,
    solver: Solver,
    verifier_ref: str,
    until_T: int | None = None,
    extra_forbidden_tokens: Iterable[str] = (),
    timeout_s: float = 30.0,
) -> tuple[SolverOutput, GradeReport]:
    """Layer 4 run: solver in host process, verifier in isolated subprocess."""
    sp, vp = split_instance(raw, until_T=until_T)
    leakage_probe(sp, until_T=sp.until_T, extra_forbidden_tokens=extra_forbidden_tokens, raise_on_hit=True)
    output = solver.solve(sp)
    report = grade_in_subprocess(output, vp, verifier_ref=verifier_ref, timeout_s=timeout_s)
    return output, report


def run_sandboxed(
    raw: RawWorld,
    *,
    solver_cmd: list[str],
    verifier_ref: str,
    until_T: int | None = None,
    extra_forbidden_tokens: Iterable[str] = (),
    timeout_s: float = 60.0,
) -> tuple[SolverOutput, GradeReport]:
    """Layer 5 isolation: run external solver inside a least-privilege temp directory.

    The directory holds ONLY `solver_payload.json`. `PYTHONPATH` is stripped so
    the external solver cannot import ground truth or verifier internals.
    Protocol: read `solver_payload.json` -> write `solver_output.json`.
    """
    sp, vp = split_instance(raw, until_T=until_T)
    leakage_probe(sp, until_T=sp.until_T, extra_forbidden_tokens=extra_forbidden_tokens, raise_on_hit=True)

    with tempfile.TemporaryDirectory(prefix=f"datumenv_sbx_{raw.case_id}_") as tmp:
        sbx = Path(tmp)
        (sbx / "solver_payload.json").write_text(sp.dumps(), encoding="utf-8")

        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PYTHONPATH", "PYTHONSTARTUP", "DATUMENV_PRIVATE_SEED")
        }
        proc = subprocess.run(
            solver_cmd,
            cwd=str(sbx),
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Sandboxed solver failed (exit {proc.returncode}): {proc.stderr.strip()}"
            )
        out_path = sbx / "solver_output.json"
        if not out_path.is_file():
            raise RuntimeError("Sandboxed solver exited 0 without writing solver_output.json")
        output = SolverOutput.from_dict(json.loads(out_path.read_text(encoding="utf-8")))

    report = grade_in_subprocess(output, vp, verifier_ref=verifier_ref, timeout_s=timeout_s)
    return output, report
