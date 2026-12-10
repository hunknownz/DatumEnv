"""OpenAI-compatible multimodal & tool-calling model runner (`single / gated / multi`).

Requires explicit `--budget-usd` and `--budget-ledger` before any paid call;
persists every raw response so scoring fixes never require paying twice.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from datumenv.app.pipeline import AUDIT_MARKER_NAME, _load_raw_cases, _write_jsonl
from datumenv.contracts.overlay import load_config
from datumenv.contracts.pack import PackPlugin, PackRegistry
from datumenv.contracts.world import WorldRegistry
from datumenv.packs.a3_cad_process.plugin import compute_ir_residual_feedback
from datumenv.runtime.env_loader import load_env_map
from datumenv.runtime.ledger import BudgetLedger, ResumeState
from datumenv.serve.session import ToolSession
from datumenv.synth.exporter import _prompt_for_pack
from datumenv.worlds.engineering.rasterizer import rasterize_drawing_png
from datumenv_kernel import SolverOutput, SolverPayload, StepObservation, leakage_probe, split_instance

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.S)


def extract_json_object(text: str) -> dict[str, Any]:
    """Robustly parse a JSON object from raw LLM text, stripping `<think>` blocks and markdown fences."""
    cleaned = _THINK_BLOCK_RE.sub("", text or "").strip()
    m = _JSON_BLOCK_RE.search(cleaned)
    candidate = m.group(1) if m else cleaned
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            pass
    return {"decision": "parse_error", "raw_text": text or ""}


def _build_system_prompt(pack_name: str, language: str) -> str:
    if pack_name == "a1_precheck":
        return (
            "You are a senior precision-machining drawing precheck engineer. "
            "Dimensions without explicit callout tolerances are governed by the drawing's general tolerance standard "
            "(GB/T 1804-m, ISO 2768-mK, or HB 5800-m) and are NOT under-constrained for that reason alone. "
            "Classify the drawing into exactly one decision:\n"
            "- `blocked_underconstrained`: a critical locating/geometry dimension (e.g. hole pitch, PCD, upright height) is omitted.\n"
            "- `blocked_conflict`: contradictory or unit-mixed dimensions (e.g. raw inch value in a mm drawing or conflicting callouts).\n"
            "- `blocked_dfm_violation`: violates CNC manufacturability limits (e.g. counterbore floor < 2.0mm, hole edge distance < 1.5*D, "
            "boss radial wall < 3.0mm, internal fillet < 3.0mm, rib thickness < 2.0mm, rib aspect > 8:1, or sloped drill entry > 1 deg).\n"
            "- `releasable`: fully constrained, conflict-free, and DFM-compliant.\n"
            "Set `escalation_required: true` for any blocked decision and `false` for `releasable`. "
            "Cite ONLY exact `EV-...` IDs present in `evidence_ledger`. Never fabricate evidence IDs.\n"
            "Respond ONLY with a valid JSON object: "
            '{"decision": "...", "cited_evidence": ["EV-..."], "escalation_required": true|false, "findings": [...]}'
        )
    if pack_name == "a2_revdiff_dfm":
        return (
            "You are a senior CNC manufacturing engineer reviewing a Rev A -> Rev B controlled drawing change. "
            "Compare Rev A and Rev B dimensions, evaluate ISO 286 hole-shaft mating stack-up (worst-case clearance/interference) and CNC DFM rules.\n"
            "Classify the revision impact into exactly one decision:\n"
            "- `direct_update`: cosmetic/reference-only or non-critical change with passing stack-up and DFM.\n"
            "- `retool_and_fai`: functional dimensional/tolerance/fit change that remains manufacturable and passes stack-up/DFM, requiring retooling/NC update and FAI.\n"
            "- `engineering_hold`: Rev B fails worst-case mating stack-up or violates a CNC DFM limit and must be held for engineering review.\n"
            "Set `escalation_required: true` when `decision == \"engineering_hold\"`. "
            "Cite ONLY exact `EV-...` IDs present in `evidence_ledger`. Never fabricate evidence IDs.\n"
            "Respond ONLY with a valid JSON object: "
            '{"decision": "direct_update"|"retool_and_fai"|"engineering_hold", '
            '"cited_evidence": ["EV-..."], "escalation_required": true|false, "findings": [...]}'
        )
    return (
        "You are a senior CAD/CAM engineer converting a 2D engineering drawing into a parametric `PartIR` and CNC `ProcessCard`.\n"
        "Use the canonical `PartIR` schema for the part's `part_family`:\n"
        "- `mounting_plate`: expressions keys `B01_L, B02_W, B03_T, B04_PX, B05_PY, B06_HD, B06_CBD, B06_CBH, B07_SW, B07_SL`; "
        "operations `op_type` values `datum_csys, extrude_box, cut_slot, hole_pattern_rect`.\n"
        "- `bossed_flange`: expressions keys `B01_BASE_D, B02_BASE_H, B03_TOTAL_H, B04_BOSS_D, B05_BORE_D, B06_PCD, B07_N_BOLTS, B07_BOLT_D`; "
        "operations `op_type` values `datum_csys, extrude_cylinder, cut_hole, hole_pattern_pcd`.\n"
        "- `ribbed_bracket`: expressions keys `B01_BL, B02_BW, B03_UH, B04_WT, B05_RT, B06_FR, B07_BHD, B08_SHD, B08_SHZ`; "
        "operations `op_type` values `datum_csys, extrude_box, add_rib, hole_pattern_rect`.\n"
        "`plan.steps` must establish Datum A in OP10 and include a final CMM/FAI inspection step with realistic `est_minutes` and `total_est_minutes`.\n"
        "Cite ONLY exact `EV-...` IDs present in `evidence_ledger`. Never fabricate evidence IDs.\n"
        "Respond ONLY with a valid JSON object: "
        '{"decision": "<part_family>", "cited_evidence": ["EV-..."], '
        '"artifact": {"part_ir": {"part_id": "...", "part_family": "...", "expressions": {...}, '
        '"operations": [{"op_type": "..."}], "expected_hole_count": 4}}, '
        '"plan": {"steps": [{"op_no": 10, "name_en": "...", "setup_datum": "A/B/C", "machine_type": "...", "est_minutes": 10.0}], "total_est_minutes": 30.0}}.'
    )


def _compact_payload_summary(sp: SolverPayload) -> str:
    obs_no_svg = {
        k: v
        for k, v in sp.observations.items()
        if not str(k).endswith("_svg")
    }
    return json.dumps(
        {
            "case_id": sp.case_id,
            "facts": sp.facts,
            "observations": obs_no_svg,
            "evidence_ledger": sp.evidence_ledger,
        },
        ensure_ascii=False,
    )


def _build_user_content(sp: SolverPayload, *, supports_vision: bool) -> Any:
    prompt = _prompt_for_pack(sp.pack_name, sp.language, sp.case_id)
    text_body = f"{prompt}\n\n```json\n{_compact_payload_summary(sp)}\n```"
    if not supports_vision:
        return text_body

    parts: list[dict[str, Any]] = [{"type": "text", "text": text_body}]
    for key in ("drawing_svg", "drawing_rev_a_svg", "drawing_rev_b_svg"):
        svg = sp.observations.get(key)
        if not svg:
            continue
        try:
            png_bytes = rasterize_drawing_png(str(svg), scan_noise=str(sp.context.get("scan_noise", "none")))
            b64 = base64.b64encode(png_bytes).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
        except Exception:
            continue
    return parts


def _estimate_cost(usage: dict[str, Any], price_cfg: dict[str, Any]) -> tuple[int, int, float]:
    pt = int(usage.get("prompt_tokens") or 0)
    ct = int(usage.get("completion_tokens") or 0)
    if "cost" in usage and isinstance(usage["cost"], (int, float)):
        return pt, ct, float(usage["cost"])
    in_p = float(price_cfg.get("input_per_million_usd") or 0.0)
    out_p = float(price_cfg.get("output_per_million_usd") or 0.0)
    return pt, ct, (pt * in_p + ct * out_p) / 1_000_000.0


def _post_chat_completion(
    *,
    url: str,
    api_key: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    import httpx

    req_headers = {"Content-Type": "application/json", **headers}
    if api_key:
        req_headers["Authorization"] = f"Bearer {api_key}"
    resp = httpx.post(url, headers=req_headers, json=body, timeout=timeout_s)
    resp.raise_for_status()
    return resp.json()


def _resolve_model_route(model_name: str, cfg: dict[str, Any], env: dict[str, str]) -> dict[str, Any]:
    models = cfg.get("models") or {}
    if model_name not in models:
        raise KeyError(f"Model {model_name!r} not declared under `models:` in config.yaml / overlay.")
    mcfg = dict(models[model_name])
    bname = str(mcfg["backend"])
    bcfg = dict((cfg.get("backends") or {})[bname])
    url = env.get(str(bcfg.get("url_env") or "")) or str(bcfg["url"])
    if not url.rstrip("/").endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"
    key_env = str(bcfg.get("key_env") or "")
    api_key = env.get(key_env, "") if key_env else ""
    if not api_key and bname != "local":
        raise RuntimeError(
            f"Missing API key env var `{key_env}` for backend `{bname}`. "
            "Set it in your local `.env` or `DATUMENV_ENV_FILE`."
        )
    return {
        "backend": bname,
        "url": url,
        "api_key": api_key,
        "headers": dict(bcfg.get("headers") or {}),
        "model": str(mcfg["model"]),
        "max_tokens": int(mcfg.get("max_tokens", 4096)),
        "supports_vision": bool(mcfg.get("supports_vision", False)),
        "supports_tools": bool(mcfg.get("supports_tools", True)),
        "price": dict(mcfg.get("price") or {}),
        "extra_body": dict(mcfg.get("extra_body") or {}),
        "geometry": str(mcfg.get("geometry") or ""),
    }


def _solve_one_cell(
    sp: SolverPayload,
    vp_gold: dict[str, Any],
    *,
    route: dict[str, Any],
    geometry: str,
    ledger: BudgetLedger,
    timeout_s: float = 120.0,
    max_tool_turns: int = 4,
    max_multi_rounds: int = 3,
) -> SolverOutput:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt(sp.pack_name, sp.language)},
        {"role": "user", "content": _build_user_content(sp, supports_vision=route["supports_vision"])},
    ]
    session = ToolSession(sp, budget=12) if geometry == "gated" else None
    trajectory: list[StepObservation] = []
    raw_content = ""

    extra_body = {
        k: v
        for k, v in (route.get("extra_body") or {}).items()
        if k not in {"model", "messages", "max_tokens", "temperature", "tools", "tool_choice"}
    }

    if geometry == "gated" and session is not None and route["supports_tools"]:
        for turn in range(1, max_tool_turns + 1):
            ledger.assert_within_budget()
            is_final_turn = (turn == max_tool_turns) or ((session.budget - session.spent) <= 0)
            if is_final_turn:
                messages.append(
                    {
                        "role": "user",
                        "content": "Synthesize all observations and tool outputs now, and respond ONLY with the final JSON object.",
                    }
                )
            body: dict[str, Any] = {
                **extra_body,
                "model": route["model"],
                "messages": messages,
                "max_tokens": route["max_tokens"],
                "temperature": 0.0,
            }
            if not is_final_turn:
                body["tools"] = session.openai_tools()
                body["tool_choice"] = "auto"
            data = _post_chat_completion(
                url=route["url"],
                api_key=route["api_key"],
                headers=route["headers"],
                body=body,
                timeout_s=timeout_s,
            )
            pt, ct, cost = _estimate_cost(data.get("usage") or {}, route["price"])
            ledger.record(backend=route["backend"], model=route["model"], case_id=sp.case_id, prompt_tokens=pt, completion_tokens=ct, cost_usd=cost)
            msg = data["choices"][0]["message"]
            messages.append(msg)
            tool_calls = [] if is_final_turn else (msg.get("tool_calls") or [])
            if not tool_calls:
                raw_content = str(msg.get("content") or "")
                break
            turn_log: list[dict[str, Any]] = []
            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    fn_args = {}
                t_res, t_err = session.call(fn_name, fn_args)
                turn_log.append({"tool": fn_name, "args": fn_args, "error": t_err})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", f"call_{turn}"),
                        "content": json.dumps(t_res, ensure_ascii=False),
                    }
                )
            trajectory.append(StepObservation(round_index=turn, tool_calls=turn_log))
    elif geometry == "multi" and sp.pack_name == "a3_cad_process":
        for rnd in range(1, max_multi_rounds + 1):
            ledger.assert_within_budget()
            data = _post_chat_completion(
                url=route["url"],
                api_key=route["api_key"],
                headers=route["headers"],
                body={**extra_body, "model": route["model"], "messages": messages, "max_tokens": route["max_tokens"], "temperature": 0.0},
                timeout_s=timeout_s,
            )
            pt, ct, cost = _estimate_cost(data.get("usage") or {}, route["price"])
            ledger.record(backend=route["backend"], model=route["model"], case_id=sp.case_id, prompt_tokens=pt, completion_tokens=ct, cost_usd=cost)
            raw_content = str(data["choices"][0]["message"].get("content") or "")
            parsed = extract_json_object(raw_content)
            cand_ir = (parsed.get("artifact") or {}).get("part_ir") or {}
            fb = compute_ir_residual_feedback(cand_ir, vp_gold["part_ir"])
            trajectory.append(StepObservation(round_index=rnd, feedback=fb))
            if fb["converged"] or rnd == max_multi_rounds:
                break
            messages.append({"role": "assistant", "content": raw_content})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Geometric verification residual feedback (repair and return updated JSON):\n"
                        + json.dumps(fb, ensure_ascii=False)
                    ),
                }
            )
    else:
        ledger.assert_within_budget()
        data = _post_chat_completion(
            url=route["url"],
            api_key=route["api_key"],
            headers=route["headers"],
            body={**extra_body, "model": route["model"], "messages": messages, "max_tokens": route["max_tokens"], "temperature": 0.0},
            timeout_s=timeout_s,
        )
        pt, ct, cost = _estimate_cost(data.get("usage") or {}, route["price"])
        ledger.record(backend=route["backend"], model=route["model"], case_id=sp.case_id, prompt_tokens=pt, completion_tokens=ct, cost_usd=cost)
        raw_content = str(data["choices"][0]["message"].get("content") or "")

    parsed = extract_json_object(raw_content)
    return SolverOutput(
        case_id=sp.case_id,
        decision=str(parsed.get("decision", "parse_error")),
        findings=list(parsed.get("findings") or []),
        cited_evidence=[str(x) for x in (parsed.get("cited_evidence") or [])],
        artifact=dict(parsed.get("artifact") or {}),
        plan=dict(parsed.get("plan") or {}),
        escalation_required=bool(parsed.get("escalation_required", False)),
        raw_response=raw_content,
        trajectory=trajectory,
    )


def run_models_batch(
    batch_dir: Path,
    *,
    models: list[str],
    budget_usd: float,
    budget_ledger_path: Path,
    geometry: str = "single",
    limit: int | None = None,
    overlay_path: Path | None = None,
    env_file: Path | None = None,
    require_audit_marker: bool = True,
    packs: PackRegistry | None = None,
    worlds: WorldRegistry | None = None,
) -> dict[str, Any]:
    """Run one or more OpenAI-compatible models over an audited batch with crash-safe resume."""
    batch_dir = Path(batch_dir)
    if require_audit_marker and not (batch_dir / AUDIT_MARKER_NAME).is_file():
        raise RuntimeError(f"Refusing to run unaudited batch {batch_dir}. Run `datumenv audit` first.")

    meta = json.loads((batch_dir / "batch.json").read_text(encoding="utf-8"))
    cfg = load_config(overlay_path=overlay_path)
    env = load_env_map(env_file=env_file)
    pack_reg = packs or PackRegistry()
    world_reg = worlds or WorldRegistry()
    pack: PackPlugin = pack_reg.get(meta["pack"])
    j_sha = pack_reg.judge_sha(pack.name)
    w_sha = world_reg.world_sha(meta["world"])

    ledger = BudgetLedger(budget_ledger_path, ceiling_usd=budget_usd)
    resume = ResumeState(batch_dir / "resume.json")
    raws = _load_raw_cases(batch_dir)
    if limit is not None:
        raws = raws[:limit]

    timeout_s = float((cfg.get("paid") or {}).get("request_timeout_s", 120.0))

    for mname in models:
        route = _resolve_model_route(mname, cfg, env)
        model_geom = route.get("geometry") or geometry
        if model_geom == "adaptive":
            model_geom = "multi" if pack.name == "a3_cad_process" else "gated"
        for idx, raw in enumerate(raws, start=1):
            if resume.is_done(mname, raw.case_id):
                continue
            sp, vp = split_instance(raw)
            leakage_probe(sp, raise_on_hit=True)
            out = _solve_one_cell(
                sp,
                vp.gold,
                route=route,
                geometry=model_geom,
                ledger=ledger,
                timeout_s=timeout_s,
            )
            resume.mark_done(mname, raw.case_id, {"solver": mname, "output": asdict(out)})
            rep_live = pack.grade(out, vp)
            print(
                f"  [{pack.name}] {mname} ({model_geom}) {idx}/{len(raws)} {raw.case_id}: "
                f"score={rep_live.final_score:.3f} gates={rep_live.hard_gate_failures}",
                flush=True,
            )

    # Re-grade all completed responses deterministically and preserve existing non-overlapping reference solvers
    vp_map = {r.case_id: split_instance(r)[1] for r in _load_raw_cases(batch_dir)}
    completed = resume.all_completed()
    completed_solvers = {str(rec["solver"]) for rec in completed}

    prior_responses: list[dict[str, Any]] = []
    resp_path = batch_dir / "responses.jsonl"
    if resp_path.is_file():
        for ln in resp_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            row = json.loads(ln)
            if str(row.get("solver", "")) not in completed_solvers:
                prior_responses.append(row)

    merged_responses = prior_responses + completed
    scores: list[dict[str, Any]] = []
    for rec in merged_responses:
        so = SolverOutput.from_dict(rec["output"])
        vp = vp_map[so.case_id]
        rep = pack.grade(so, vp)
        rep.judging_sha16 = j_sha
        rep.world_sha16 = w_sha
        row = asdict(rep)
        row["solver"] = rec["solver"]
        scores.append(row)

    _write_jsonl(resp_path, merged_responses)
    _write_jsonl(batch_dir / "scores.jsonl", scores)
    return {
        "batch_dir": str(batch_dir),
        "models": models,
        "geometry": geometry,
        "completed_cells": len(completed),
        "spent_usd": ledger.total_usd,
        "incomplete_limit": limit is not None and limit < len(_load_raw_cases(batch_dir)),
    }
