"""Unified `ToolSession` for `gated` function-calling, MCP stdio, and OpenEnv.

Strict argument validation & budget accounting live here (NEVER delegated to the
MCP SDK), so refusal/invalid-arg tests behave identically across all protocols.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from datumenv.worlds.engineering.dfm_engine import evaluate_dfm
from datumenv.worlds.engineering.iso286 import evaluate_fit, general_linear_tolerance, iso286_limits
from datumenv.worlds.engineering.stackup import StackContributor, evaluate_stackup
from datumenv_kernel.schema import SolverPayload


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    params: dict[str, Any]
    cost: int = 1


class ToolSession:
    """Budgeted, read-only deterministic tool interface over one `SolverPayload`."""

    def __init__(self, payload: SolverPayload, *, budget: int = 12) -> None:
        self.payload = payload
        self.budget = budget
        self.spent = 0
        self.trace: list[dict[str, Any]] = []
        self._specs = self._build_specs()
        self._spec_map = {s.name: s for s in self._specs}

    def _build_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="list_sources",
                description="Return visible drawing facts, standards, available views, and evidence IDs.",
                params={"type": "object", "properties": {}, "additionalProperties": False},
                cost=1,
            ),
            ToolSpec(
                name="get_dimensions",
                description="List visible drawing dimensions, optionally filtered by view or revision (rev_a / rev_b).",
                params={
                    "type": "object",
                    "properties": {
                        "view": {"type": "string"},
                        "revision": {"type": "string", "enum": ["current", "rev_a", "rev_b"]},
                    },
                    "additionalProperties": False,
                },
                cost=1,
            ),
            ToolSpec(
                name="query_iso286",
                description="Compute exact ISO 286 limits and optional hole/shaft fit clearance (mm).",
                params={
                    "type": "object",
                    "properties": {
                        "nominal_mm": {"type": "number"},
                        "hole_symbol": {"type": "string"},
                        "shaft_symbol": {"type": "string"},
                    },
                    "required": ["nominal_mm", "hole_symbol"],
                    "additionalProperties": False,
                },
                cost=1,
            ),
            ToolSpec(
                name="query_general_tolerance",
                description="Lookup untoleranced linear tolerance (+/- mm) for GB/T 1804, ISO 2768, or HB 5800.",
                params={
                    "type": "object",
                    "properties": {
                        "nominal_mm": {"type": "number"},
                        "standard": {"type": "string"},
                    },
                    "required": ["nominal_mm"],
                    "additionalProperties": False,
                },
                cost=1,
            ),
            ToolSpec(
                name="run_dfm_check",
                description="Run deterministic CNC machining DFM checks over the drawing's observable features.",
                params={"type": "object", "properties": {}, "additionalProperties": False},
                cost=2,
            ),
            ToolSpec(
                name="run_stackup",
                description="Compute deterministic 1D Worst-Case and RSS tolerance stack-up.",
                params={
                    "type": "object",
                    "properties": {
                        "contributors": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "sign": {"type": "integer"},
                                    "nominal_mm": {"type": "number"},
                                    "upper_dev_mm": {"type": "number"},
                                    "lower_dev_mm": {"type": "number"},
                                },
                                "required": ["name", "sign", "nominal_mm", "upper_dev_mm", "lower_dev_mm"],
                            },
                        },
                        "required_min_mm": {"type": "number"},
                        "required_max_mm": {"type": "number"},
                    },
                    "required": ["contributors"],
                    "additionalProperties": False,
                },
                cost=2,
            ),
            ToolSpec(
                name="get_revision_diff",
                description="Compare Rev A and Rev B visible dimension tables (Pack A2).",
                params={"type": "object", "properties": {}, "additionalProperties": False},
                cost=1,
            ),
        ]

    def specs(self) -> list[ToolSpec]:
        return list(self._specs)

    def openai_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": s.name,
                    "description": s.description,
                    "parameters": s.params,
                },
            }
            for s in self._specs
        ]

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], str | None]:
        args = arguments if isinstance(arguments, dict) else {}
        if name not in self._spec_map:
            err = f"unknown_tool:{name}"
            self.trace.append({"tool": name, "args": args, "error": err})
            return {"error": err}, err

        spec = self._spec_map[name]
        allowed = set(spec.params.get("properties", {}).keys())
        stray = sorted(set(args.keys()) - allowed)
        if stray:
            err = f"unexpected_arguments:{stray}"
            self.trace.append({"tool": name, "args": args, "error": err})
            return {"error": err}, err
        missing = [k for k in spec.params.get("required", []) if k not in args or args[k] is None]
        if missing:
            err = f"missing_required_arguments:{missing}"
            self.trace.append({"tool": name, "args": args, "error": err})
            return {"error": err}, err

        if self.spent + spec.cost > self.budget:
            err = f"budget_exhausted:{self.spent}/{self.budget}"
            self.trace.append({"tool": name, "args": args, "error": err})
            return {"error": err}, err

        self.spent += spec.cost
        try:
            result = self._dispatch(name, args)
            self.trace.append({"tool": name, "args": args, "cost": spec.cost, "budget_remaining": self.budget - self.spent})
            return result, None
        except Exception as exc:
            err = f"tool_execution_error:{exc}"
            self.trace.append({"tool": name, "args": args, "error": err})
            return {"error": err}, err

    def _dispatch(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        obs = self.payload.observations
        if name == "list_sources":
            return {
                "case_id": self.payload.case_id,
                "facts": self.payload.facts,
                "notes": obs.get("notes", []),
                "mating_requirements": obs.get("mating_requirements"),
                "evidence_ids": [e["evidence_id"] for e in self.payload.evidence_ledger],
                "budget_remaining": self.budget - self.spent,
            }
        if name == "get_dimensions":
            rev = args.get("revision", "current")
            if rev == "rev_a":
                dims = obs.get("dimensions_rev_a") or []
            elif rev == "rev_b":
                dims = obs.get("dimensions_rev_b") or []
            else:
                dims = obs.get("dimensions") or obs.get("dimensions_rev_b") or []
            view = args.get("view")
            if view:
                dims = [d for d in dims if d.get("view") == view]
            return {"dimensions": dims, "count": len(dims)}
        if name == "query_iso286":
            nom = float(args["nominal_mm"])
            hole_s = str(args["hole_symbol"])
            shaft_s = args.get("shaft_symbol")
            if shaft_s:
                fit = evaluate_fit(nom, hole_s, str(shaft_s))
                return {
                    "hole": fit.hole.__dict__,
                    "shaft": fit.shaft.__dict__,
                    "min_clearance_mm": fit.min_clearance_mm,
                    "max_clearance_mm": fit.max_clearance_mm,
                    "fit_type": fit.fit_type,
                }
            return iso286_limits(nom, hole_s).__dict__
        if name == "query_general_tolerance":
            std = str(args.get("standard") or self.payload.facts.get("general_tol_standard") or "gb_t_1804_m")
            tol = general_linear_tolerance(float(args["nominal_mm"]), std)
            return {"nominal_mm": float(args["nominal_mm"]), "standard": std, "plus_minus_mm": tol}
        if name == "run_dfm_check":
            feats = obs.get("dfm_observable_features") or []
            clean_feats = [{k: v for k, v in f.items() if v is not None} for f in feats]
            findings = evaluate_dfm(clean_feats, part_globals=obs.get("part_globals") or {})
            return {
                "findings": [
                    {
                        "rule_id": f.rule_id,
                        "feature_id": f.feature_id,
                        "severity": f.severity,
                        "message": f.message_zh if self.payload.language == "zh" else f.message_en,
                    }
                    for f in findings
                ]
            }
        if name == "run_stackup":
            contribs = [
                StackContributor(
                    name=str(c["name"]),
                    sign=int(c["sign"]),
                    nominal_mm=float(c["nominal_mm"]),
                    upper_dev_mm=float(c["upper_dev_mm"]),
                    lower_dev_mm=float(c["lower_dev_mm"]),
                )
                for c in args["contributors"]
            ]
            res = evaluate_stackup(
                contribs,
                required_min_mm=args.get("required_min_mm"),
                required_max_mm=args.get("required_max_mm"),
            )
            return res.__dict__
        if name == "get_revision_diff":
            da = {d["dim_id"]: d for d in (obs.get("dimensions_rev_a") or [])}
            db = obs.get("dimensions_rev_b") or []
            diffs = []
            for item in db:
                old = da.get(item["dim_id"])
                if old is None or old["display_text"] != item["display_text"]:
                    diffs.append(
                        {
                            "dim_id": item["dim_id"],
                            "balloon_id": item["balloon_id"],
                            "feature_id": item["feature_id"],
                            "old_text": old["display_text"] if old else None,
                            "new_text": item["display_text"],
                            "is_reference": bool(item.get("is_reference")),
                        }
                    )
            return {"diffs": diffs, "count": len(diffs)}
        raise ValueError(f"Unhandled tool {name}")
