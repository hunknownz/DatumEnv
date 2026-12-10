"""M3 tests: Pack A3 + multi self-repair, ToolSession/MCP, OpenEnv/verifiers/Harbor, OpenAI runner & budget ledger."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from datumenv.app.pipeline import (
    _load_raw_cases,
    audit_batch,
    build_batch,
    report_batch,
    run_offline_batch,
    verify_batch,
)
from datumenv.contracts.pack import PackRegistry
from datumenv.packs.a3_cad_process.plugin import _oracle_solver_a3, run_multi_round_a3
from datumenv.runtime.ledger import BudgetExceededError
from datumenv.runtime.openai_runner import extract_json_object, run_models_batch
from datumenv.serve.adapters import DatumOpenEnv, export_harbor_tasks, to_verifiers_records
from datumenv.serve.session import ToolSession
from datumenv_kernel import SolverOutput, split_instance


def test_pack_a3_end_to_end_and_multi_round_self_repair(tmp_path: Path) -> None:
    batch = tmp_path / "a3_batch"
    build_batch(batch, pack_name="a3_cad_process", n=12, seed=20261209, language="zh")
    assert verify_batch(batch)["passed"] is True
    aud = audit_batch(batch, run_surface_gbm=True)
    assert aud["passed"] is True, json.dumps(aud, indent=2)

    run_offline_batch(batch, isolated=False)
    rep = report_batch(batch)
    board = {r["solver"]: r for r in rep["leaderboard"]}
    assert board["oracle"]["mean_score"] == 1.0
    assert board["unsafe_empty"]["mean_score"] == 0.0
    assert board["unsafe_empty"]["n_gated"] == 12

    # Verify `multi` iterative geometric residual feedback loop improves round 1 -> round 2!
    raw = _load_raw_cases(batch)[0]

    def _repairing_solver(sp, feedback, rnd: int) -> SolverOutput:
        oracle_out = _oracle_solver_a3(sp)
        if rnd == 1:
            # Drop one expression and one op on round 1
            broken = dict(oracle_out.artifact["part_ir"])
            exprs = dict(broken["expressions"])
            first_key = next(iter(exprs))
            exprs.pop(first_key)
            broken["expressions"] = exprs
            broken["operations"] = broken["operations"][:-1]
            return SolverOutput(
                case_id=sp.case_id,
                decision=oracle_out.decision,
                cited_evidence=oracle_out.cited_evidence,
                artifact={"part_ir": broken},
                plan=oracle_out.plan,
            )
        # Round 2 sees residual feedback and submits repaired PartIR
        assert feedback is not None and not feedback["converged"]
        assert len(feedback["missing_expressions"]) == 1
        assert len(feedback["missing_op_types"]) == 1
        return oracle_out

    final_out, multi_rep = run_multi_round_a3(raw, step_solver=_repairing_solver, max_rounds=4)
    assert len(final_out.trajectory) == 2
    assert final_out.trajectory[0].feedback["ir_score"] < 0.95
    assert final_out.trajectory[1].feedback["converged"] is True
    assert multi_rep.final_score == 1.0


def test_tool_session_strict_validation_budget_and_adapters(tmp_path: Path) -> None:
    batch = tmp_path / "a2_tools"
    build_batch(batch, pack_name="a2_revdiff_dfm", n=6, seed=20261209, language="zh")
    raws = _load_raw_cases(batch)
    sp, vp = split_instance(raws[0])

    sess = ToolSession(sp, budget=4)
    # Valid calls
    res_src, err = sess.call("list_sources", {})
    assert err is None and res_src["case_id"] == sp.case_id
    res_iso, err = sess.call("query_iso286", {"nominal_mm": 24.0, "hole_symbol": "H7", "shaft_symbol": "g6"})
    assert err is None and res_iso["fit_type"] == "clearance"
    res_tol, err = sess.call("query_general_tolerance", {"nominal_mm": 24.0, "standard": "hb_5800_m"})
    assert err is None and res_tol["plus_minus_mm"] == 0.15

    # Refusals (unknown tool, stray arg, missing required arg, budget exhausted)
    _, err_unk = sess.call("free_sql", {"q": "select 1"})
    assert err_unk and err_unk.startswith("unknown_tool")
    _, err_stray = sess.call("list_sources", {"extra": 1})
    assert err_stray and err_stray.startswith("unexpected_arguments")
    _, err_miss = sess.call("query_iso286", {"nominal_mm": 24.0})
    assert err_miss and err_miss.startswith("missing_required_arguments")
    # 3 spent of 4; run_dfm_check costs 2 -> must refuse budget_exhausted
    _, err_bud = sess.call("run_dfm_check", {})
    assert err_bud and err_bud.startswith("budget_exhausted")

    # OpenEnv reset -> tool -> submit -> close
    pack = PackRegistry().get("a2_revdiff_dfm")
    env = DatumOpenEnv(raws[0], pack)
    obs = env.reset()
    assert obs["case_id"] == raws[0].case_id
    t_obs, r0, done0, _ = env.step({"type": "tool", "name": "get_revision_diff", "args": {}})
    assert not done0 and r0 == 0.0 and "diffs" in t_obs["tool_result"]
    _, reward, done1, _ = env.step(
        {
            "type": "submit",
            "output": {
                "decision": vp.gold["decision"],
                "cited_evidence": vp.visible_evidence_ids[:1],
                "escalation_required": vp.gold["decision"] == "engineering_hold",
            },
        }
    )
    assert done1 and reward == 1.0
    env.close()

    # verifiers & Harbor adapters
    v_recs = to_verifiers_records(raws, pack)
    assert len(v_recs) == 6
    h_dirs = export_harbor_tasks(raws, tmp_path / "harbor_out")
    assert len(h_dirs) == 6 and (h_dirs[0] / "contract.toml").is_file()


def test_openai_runner_mock_single_gated_resume_and_budget_ceiling(tmp_path: Path) -> None:
    batch = tmp_path / "a1_live_mock"
    build_batch(batch, pack_name="a1_precheck", n=4, seed=20261209, language="zh")
    audit_batch(batch, run_surface_gbm=False)

    call_counter = {"count": 0}

    class _MockOpenAI(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            call_counter["count"] += 1
            msgs = body["messages"]
            # If gated tool calling and first user turn -> issue one tool call first!
            if body.get("tools") and not any(m.get("role") == "tool" for m in msgs):
                resp = {
                    "id": f"gen-{call_counter['count']}",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "list_sources", "arguments": "{}"},
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.05},
                }
            else:
                resp = {
                    "id": f"gen-{call_counter['count']}",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(
                                    {
                                        "decision": "blocked_underconstrained",
                                        "cited_evidence": [],
                                        "escalation_required": True,
                                    }
                                ),
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30, "cost": 0.05},
                }
            raw = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = HTTPServer(("127.0.0.1", 0), _MockOpenAI)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        overlay = tmp_path / "mock_overlay.yaml"
        overlay.write_text(
            f"""
backends:
  mock_local:
    url: http://127.0.0.1:{port}/v1/chat/completions
    key_env: MOCK_KEY
models:
  mock-vlm:
    backend: mock_local
    model: mock-vlm-1
    supports_vision: false
    supports_tools: true
    price:
      input_per_million_usd: 1.0
      output_per_million_usd: 2.0
""",
            encoding="utf-8",
        )
        env_file = tmp_path / "test.env"
        env_file.write_text("MOCK_KEY=test-only\n", encoding="utf-8")
        ledger_path = tmp_path / "budget.json"

        # 1. Gated multi-turn tool run on first 2 cases
        r1 = run_models_batch(
            batch,
            models=["mock-vlm"],
            budget_usd=1.0,
            budget_ledger_path=ledger_path,
            geometry="gated",
            limit=2,
            overlay_path=overlay,
            env_file=env_file,
        )
        assert r1["completed_cells"] == 2
        assert r1["incomplete_limit"] is True
        assert call_counter["count"] == 4  # 2 cases x (1 tool turn + 1 answer turn)

        # 2. Resume run on all 4 cases: must SKIP the 2 completed cases!
        r2 = run_models_batch(
            batch,
            models=["mock-vlm"],
            budget_usd=1.0,
            budget_ledger_path=ledger_path,
            geometry="single",
            overlay_path=overlay,
            env_file=env_file,
        )
        assert r2["completed_cells"] == 4
        assert call_counter["count"] == 6  # Only 2 new calls!

        # 3. Budget ceiling enforcement on a fresh batch with tiny ceiling
        b2 = tmp_path / "a1_overbudget"
        build_batch(b2, pack_name="a1_precheck", n=4, seed=20261209, language="zh")
        audit_batch(b2, run_surface_gbm=False)
        with pytest.raises(BudgetExceededError):
            run_models_batch(
                b2,
                models=["mock-vlm"],
                budget_usd=0.05,  # already spent $0.30 in shared ledger!
                budget_ledger_path=ledger_path,
                geometry="single",
                overlay_path=overlay,
                env_file=env_file,
            )
    finally:
        server.shutdown()


def test_extract_json_strips_think_blocks_with_braces() -> None:
    raw = '<think>Consider {"wrong": 1} vs {invalid json</think>\n```json\n{"decision": "releasable", "cited_evidence": ["EV-01"]}\n```'
    parsed = extract_json_object(raw)
    assert parsed["decision"] == "releasable"
    assert parsed["cited_evidence"] == ["EV-01"]

