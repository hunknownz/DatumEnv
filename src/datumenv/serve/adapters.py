"""Thin ecosystem adapters for OpenEnv, Prime Intellect `verifiers`, and Harbor."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from datumenv.contracts.pack import PackPlugin
from datumenv.serve.session import ToolSession
from datumenv.synth.exporter import _prompt_for_pack
from datumenv_kernel.isolation import leakage_probe, split_instance
from datumenv_kernel.schema import GradeReport, RawWorld, SolverOutput


class DatumOpenEnv:
    """Standard `reset / step / close` agentic RL environment wrapper (OpenEnv compatible)."""

    def __init__(self, raw: RawWorld, pack: PackPlugin, *, tool_budget: int = 12) -> None:
        self._raw = raw
        self._pack = pack
        self._budget = tool_budget
        self._sp = None
        self._vp = None
        self._session: ToolSession | None = None
        self._done = False

    def reset(self) -> dict[str, Any]:
        sp, vp = split_instance(self._raw)
        leakage_probe(sp, raise_on_hit=True)
        self._sp, self._vp = sp, vp
        self._session = ToolSession(sp, budget=self._budget)
        self._done = False
        return {
            "case_id": sp.case_id,
            "pack": sp.pack_name,
            "prompt": _prompt_for_pack(sp.pack_name, sp.language, sp.case_id),
            "facts": sp.facts,
            "tools": [s.name for s in self._session.specs()],
            "budget": self._budget,
        }

    def step(self, action: dict[str, Any]) -> tuple[dict[str, Any], float, bool, dict[str, Any]]:
        """Execute either `{"type": "tool", "name": ..., "args": ...}` or `{"type": "submit", "output": ...}`."""
        if self._done or self._session is None or self._vp is None:
            raise RuntimeError("Environment is done or not reset(); call reset() first.")
        act_type = action.get("type")
        if act_type == "tool":
            res, err = self._session.call(str(action.get("name", "")), action.get("args") or {})
            return {"tool_result": res, "error": err, "budget_remaining": self._budget - self._session.spent}, 0.0, False, {}
        if act_type == "submit":
            out_dict = dict(action.get("output") or {})
            out_dict.setdefault("case_id", self._raw.case_id)
            so = SolverOutput.from_dict(out_dict)
            rep: GradeReport = self._pack.grade(so, self._vp)
            self._done = True
            return {"grade_report": asdict(rep)}, float(rep.final_score), True, {"hard_gate_failures": rep.hard_gate_failures}
        raise ValueError(f"Unsupported action type: {act_type!r}")

    def close(self) -> None:
        self._done = True
        self._session = None


def to_verifiers_records(raw_cases: list[RawWorld], pack: PackPlugin) -> list[dict[str, Any]]:
    """Export records directly consumable by Prime Intellect `verifiers` RLVR rubrics."""
    out: list[dict[str, Any]] = []
    for raw in raw_cases:
        sp, vp = split_instance(raw)
        leakage_probe(sp, raise_on_hit=True)
        out.append(
            {
                "id": raw.case_id,
                "prompt": [{"role": "user", "content": _prompt_for_pack(raw.pack_name, raw.language, raw.case_id)}],
                "answer": str(vp.gold.get("decision", "")),
                "info": {
                    "pack": pack.name,
                    "verifier_ref": pack.verifier_ref,
                    "facts": sp.facts,
                    "visible_evidence_ids": vp.visible_evidence_ids,
                    "gold": vp.gold,
                },
            }
        )
    return out


def export_harbor_tasks(raw_cases: list[RawWorld], out_dir: Path) -> list[Path]:
    """Export Harbor-style task directories (`task.toml`, `instruction.md`, `contract.toml`)."""
    out_dir = Path(out_dir)
    created: list[Path] = []
    for raw in raw_cases:
        sp, vp = split_instance(raw)
        tdir = out_dir / raw.case_id
        tdir.mkdir(parents=True, exist_ok=True)
        (tdir / "instruction.md").write_text(
            _prompt_for_pack(raw.pack_name, raw.language, raw.case_id) + "\n",
            encoding="utf-8",
        )
        (tdir / "solver_payload.json").write_text(sp.dumps(), encoding="utf-8")
        (tdir / "task.toml").write_text(
            f'task_id = "{raw.case_id}"\npack = "{raw.pack_name}"\nworld = "{raw.world_name}"\n',
            encoding="utf-8",
        )
        gold_dec = str(vp.gold.get("decision", ""))
        (tdir / "contract.toml").write_text(
            f'task_id = "{raw.case_id}"\nexpected_decision = "{gold_dec}"\n',
            encoding="utf-8",
        )
        created.append(tdir)
    return created
