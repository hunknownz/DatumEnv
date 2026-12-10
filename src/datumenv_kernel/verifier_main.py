"""Layer 4 isolation: standalone subprocess verifier (`stdin -> stdout`).

Reads JSON `{"verifier_fn": "pkg.mod:func", "solver_output": {...}, "verifier_payload": {...}}`
from stdin and writes `GradeReport` JSON to stdout. Shares zero memory or
conversation state with the solver.
"""
from __future__ import annotations

import importlib
import json
import sys
from dataclasses import asdict

from .schema import GradeReport, SolverOutput, VerifierPayload


def _load_callable(dotted: str):
    module_name, _, attr = dotted.partition(":")
    if not module_name or not attr:
        raise ValueError(f"Expected 'module:callable', got {dotted!r}")
    mod = importlib.import_module(module_name)
    return getattr(mod, attr)


def main() -> int:
    raw = sys.stdin.read()
    req = json.loads(raw)
    fn = _load_callable(req["verifier_fn"])
    so = SolverOutput.from_dict(req["solver_output"])
    vp = VerifierPayload.from_dict(req["verifier_payload"])
    report: GradeReport = fn(so, vp)
    sys.stdout.write(json.dumps(asdict(report), ensure_ascii=False))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
