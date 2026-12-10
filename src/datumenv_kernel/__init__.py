"""datumenv_kernel -- 5-layer code-enforced isolation kernel for DatumEnv.

Five enforced isolation layers:
1. Structural / temporal split (`isolation.split_instance`): physically divides
   `RawWorld` into `SolverPayload` (visible <= T) and `VerifierPayload` (hidden).
2. CI leakage probe (`isolation.leakage_probe`): recursively scans `SolverPayload`
   for future timestamps, hidden key names, and leaked gold tokens; aborts on hit.
3. Static type boundary (`schema.py`): `Solver.solve(SolverPayload)` cannot
   accept or observe `VerifierPayload`.
4. Subprocess process isolation (`runner.run_isolated` + `verifier_main.py`):
   verifier runs in a standalone stdin->stdout subprocess sharing zero memory.
5. Least-privilege directory sandbox (`runner.run_sandboxed`): external solver
   executes inside an isolated directory containing only `solver_payload.json`
   with `PYTHONPATH` stripped so ground truth files are unreachable.
"""
from __future__ import annotations

from .isolation import LeakageError, leakage_probe, split_instance
from .runner import Solver, run_inprocess, run_isolated, run_sandboxed
from .schema import (
    GradeReport,
    RawWorld,
    SolverOutput,
    SolverPayload,
    StepObservation,
    VerifierPayload,
)

__all__ = [
    "GradeReport",
    "LeakageError",
    "RawWorld",
    "Solver",
    "SolverOutput",
    "SolverPayload",
    "StepObservation",
    "VerifierPayload",
    "leakage_probe",
    "run_inprocess",
    "run_isolated",
    "run_sandboxed",
    "split_instance",
]
