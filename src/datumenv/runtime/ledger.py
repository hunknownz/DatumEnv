"""Crash-safe shared budget ledger and per-cell resume tracker (inspired by HAEnv)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class BudgetExceededError(RuntimeError):
    """Raised before sending any paid request once the USD ceiling is reached."""


class BudgetLedger:
    """Persistent USD spend ledger enforcing strict pre-call budget ceilings."""

    def __init__(self, path: Path, *, ceiling_usd: float) -> None:
        self.path = Path(path)
        self.ceiling_usd = float(ceiling_usd)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.is_file():
            self._save({"ceiling_usd": self.ceiling_usd, "total_usd": 0.0, "entries": []})

    def _load(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def total_usd(self) -> float:
        return float(self._load().get("total_usd", 0.0))

    def assert_within_budget(self, estimated_next_usd: float = 0.0) -> None:
        cur = self.total_usd
        if cur + estimated_next_usd > self.ceiling_usd + 1e-9:
            raise BudgetExceededError(
                f"Budget ceiling reached: spent ${cur:.4f} + est ${estimated_next_usd:.4f} > ceiling ${self.ceiling_usd:.4f}"
            )

    def record(
        self,
        *,
        backend: str,
        model: str,
        case_id: str,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
    ) -> dict[str, Any]:
        data = self._load()
        entry = {
            "ts": round(time.time(), 3),
            "backend": backend,
            "model": model,
            "case_id": case_id,
            "prompt_tokens": int(prompt_tokens),
            "completion_tokens": int(completion_tokens),
            "cost_usd": round(float(cost_usd), 6),
        }
        data["entries"].append(entry)
        data["total_usd"] = round(float(data.get("total_usd", 0.0)) + entry["cost_usd"], 6)
        data["ceiling_usd"] = self.ceiling_usd
        self._save(data)
        return entry


class ResumeState:
    """Tracks completed `(model, case_id)` cells so resumed runs skip finished work."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: dict[str, Any] = (
            json.loads(self.path.read_text(encoding="utf-8"))
            if self.path.is_file()
            else {"completed": {}, "failed": {}}
        )

    def is_done(self, model: str, case_id: str) -> bool:
        return f"{model}::{case_id}" in self._data["completed"]

    def mark_done(self, model: str, case_id: str, response_record: dict[str, Any]) -> None:
        key = f"{model}::{case_id}"
        self._data["completed"][key] = response_record
        self._data["failed"].pop(key, None)
        self._flush()

    def mark_failed(self, model: str, case_id: str, reason: str) -> None:
        key = f"{model}::{case_id}"
        self._data["failed"][key] = reason
        self._flush()

    def all_completed(self) -> list[dict[str, Any]]:
        return list(self._data["completed"].values())

    def _flush(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
