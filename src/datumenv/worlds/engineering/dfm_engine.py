"""Zero-dependency AST-safe deterministic CNC machining DFM rule checker.

Design principle (inspired by MIT `cad-design-review`):
- Safe AST arithmetic/comparison evaluation only (no `eval`).
- Missing feature field -> `NEEDS_CLARIFICATION` (never guesses).
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import yaml

from datumenv import repo_or_data_root

_SAFE_FUNCS = {"max": max, "min": min, "abs": abs, "round": round}


@dataclass(frozen=True)
class DFMFinding:
    rule_id: str
    feature_id: str
    severity: str  # "NONCONFORMANCE" | "RISK" | "NEEDS_CLARIFICATION"
    message_en: str
    message_zh: str
    context: dict[str, Any]


def _safe_eval(expr: str, env: dict[str, Any]) -> Any:
    tree = ast.parse(expr, mode="eval")

    def _visit(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, bool, str)):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise KeyError(node.id)
            return env[node.id]
        if isinstance(node, ast.UnaryOp):
            val = _visit(node.operand)
            if isinstance(node.op, ast.USub):
                return -val
            if isinstance(node.op, ast.Not):
                return not val
            raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            a, b = _visit(node.left), _visit(node.right)
            ops = {
                ast.Add: lambda: a + b,
                ast.Sub: lambda: a - b,
                ast.Mult: lambda: a * b,
                ast.Div: lambda: a / b,
                ast.Pow: lambda: a ** b,
            }
            if type(node.op) not in ops:
                raise ValueError(f"Unsupported binop: {type(node.op).__name__}")
            return ops[type(node.op)]()
        if isinstance(node, ast.BoolOp):
            vals = [_visit(v) for v in node.values]
            return all(vals) if isinstance(node.op, ast.And) else any(vals)
        if isinstance(node, ast.Compare):
            left = _visit(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = _visit(comp)
                ok = {
                    ast.Lt: left < right,
                    ast.LtE: left <= right,
                    ast.Gt: left > right,
                    ast.GtE: left >= right,
                    ast.Eq: left == right,
                    ast.NotEq: left != right,
                }.get(type(op))
                if ok is None:
                    raise ValueError(f"Unsupported compare: {type(op).__name__}")
                if not ok:
                    return False
                left = right
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            args = [_visit(a) for a in node.args]
            return _SAFE_FUNCS[node.func.id](*args)
        raise ValueError(f"Disallowed AST node: {type(node).__name__}")

    return _visit(tree)


@lru_cache(maxsize=1)
def load_dfm_rules() -> list[dict[str, Any]]:
    path = repo_or_data_root() / "registry" / "machining_dfm_rules.yaml"
    return list(yaml.safe_load(path.read_text(encoding="utf-8"))["rules"])


def evaluate_dfm(
    features: list[dict[str, Any]],
    *,
    part_globals: dict[str, Any] | None = None,
    rules: list[dict[str, Any]] | None = None,
) -> list[DFMFinding]:
    """Evaluate all matching machining DFM rules deterministically over feature dicts."""
    rule_list = rules if rules is not None else load_dfm_rules()
    gvars = dict(part_globals or {})
    findings: list[DFMFinding] = []

    for feat in features:
        ftype = str(feat.get("type", ""))
        fid = str(feat.get("id", "<unnamed>"))
        env = {**gvars, **feat}
        env.setdefault("has_entry_angle", "entry_angle_deg" in feat and feat["entry_angle_deg"] is not None)
        for rule in rule_list:
            if rule["applies_to"] != ftype:
                continue
            when = rule.get("when")
            if when:
                try:
                    if not bool(_safe_eval(when, env)):
                        continue
                except KeyError:
                    continue
            try:
                passed = bool(_safe_eval(rule["expr"], env))
            except KeyError as missing:
                findings.append(
                    DFMFinding(
                        rule_id=rule["id"],
                        feature_id=fid,
                        severity="NEEDS_CLARIFICATION",
                        message_en=f"Missing required field {missing} for rule {rule['id']} (never guessed).",
                        message_zh=f"规则 {rule['id']} 缺少必需字段 {missing}（禁止猜测，需工程澄清）。",
                        context={"missing_field": str(missing).strip("'")},
                    )
                )
                continue
            if not passed:
                findings.append(
                    DFMFinding(
                        rule_id=rule["id"],
                        feature_id=fid,
                        severity=rule["severity"],
                        message_en=rule["message_en"],
                        message_zh=rule["message_zh"],
                        context={k: v for k, v in feat.items() if k != "type"},
                    )
                )
    return findings
