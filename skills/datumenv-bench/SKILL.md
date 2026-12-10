---
name: datumenv-bench
description: Run offline reference solvers or live OpenAI-compatible models against audited DatumEnv packs with hard USD budget caps, crash-safe resume, restamping, and publish-gated reports.
---

# datumenv-bench — Evaluate Agents & Build Leaderboards

## 1. Zero-Cost Offline Smoke & Reference Run

```bash
uv run datumenv build --job benchmarks/inputs/quickstart-a1.job.yaml --out artifacts/qs_a1
uv run datumenv verify artifacts/qs_a1
uv run datumenv audit artifacts/qs_a1
uv run datumenv run artifacts/qs_a1 --offline
uv run datumenv report artifacts/qs_a1
```

## 2. Live / Paid Model Run (Hard Budget Ceiling Required)

1. Copy `.env.example` to `.env` (gitignored) and add your API key (e.g. `OPENROUTER_API_KEY` or local `LOCAL_LLM_BASE_URL`).
2. Add or customize model entries in `config.local.yaml` (gitignored).
3. Run with BOTH `--budget-usd` and `--budget-ledger`:

```bash
uv run datumenv run artifacts/a1_batch \
  --models gpt-4o-mini,deepseek-chat \
  --geometry gated \
  --limit 2 \
  --budget-usd 5.0 \
  --budget-ledger ~/.datumenv/budget.json
```

Runs automatically resume from `resume.json` and skip finished `(model, case_id)` cells.

## 3. Recompute Scores Without Paying Twice

After updating any judge logic, recompute from persisted `responses.jsonl`:

```bash
uv run datumenv restamp artifacts/a1_batch
uv run datumenv report artifacts/a1_batch
```

## 4. Full Multi-Pack Leaderboard Build

```bash
uv run python tools/run_v01_leaderboard.py --offline
# Or with live models once `.env` is configured:
uv run python tools/run_v01_leaderboard.py --models gpt-4o-mini,deepseek-chat --n 24 --budget-usd 10.0 --budget-ledger ~/.datumenv/budget.json
```
