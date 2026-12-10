# DatumEnv

**Precision-Manufacturing Synthetic Data Generator & Verifiable AI Agent Environment**

> **English** · [简体中文](README.zh-CN.md) | [Data Card](docs/DATA_CARD.md) | [Canary Policy](CANARY.md) | [Interactive Demo](web/demo/index.html)

[![Code: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
[![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-green.svg)](LICENSE-DATA)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776AB.svg)](https://www.python.org/)

**DatumEnv** applies the **Gold Standard First** paradigm to precision CNC manufacturing. Instead of scraping static legacy blueprints or relying on subjective LLM judges, DatumEnv starts from a hidden parametric mechanical world (`s`), layers answer-neutral CAD drawing styles (`r`) and controllable industrial defects (`a`), enforces **5 layers of code-level isolation** and **10 anti-shortcut audits (`SA-0..SA-9`)**, and outputs **both** verifiable agent sandboxes (**MCP / OpenEnv / Prime Intellect `verifiers` / Harbor**) **and** zero-IP-leak multimodal synthetic training datasets (**VLM SFT + RLVR**).

---

## How It Works (5-Step Closed Loop)

```text
Define (fact / gold / knob) -> Render (x_obs = s + r + a) -> Check (SA-0..SA-9 + 5-Layer Isolation) -> Run (single / gated / multi) -> Score (S = G · D · (1+Q)/2)
```

- **Gold Standard First**: Geometric truth, ISO 286 / GB/T 1804 / ISO 2768 / **HB 5800** precision tolerances, 1D WC/RSS stack-ups, AST-evaluated CNC DFM rules, `PartIR`, and `ProcessCard` are derived deterministically by code from the hidden world state.
- **Zero-Weight Core, Layered Extras**: `pip install datumenv` requires only `pyyaml + pydantic` — runs full 2D SVG drawings, tolerance/DFM engines, Packs A1–A3, offline verification, and synthetic export with zero heavy CAD binaries. Optional extras add `[audit]` (`scikit-learn` GBM shortcut audit), `[vision]` (300 DPI scan-degraded PNGs), `[cad]` (`cadquery-ocp` + `build123d` real 3D STEP generation & orthogonal scoring), and `[serve]` (MCP stdio server & OpenAI-compatible runner).
- **Non-Compensatory Red-Line Gates (`G = 0`)**: Releasing an under-constrained/conflicting/DFM-violating drawing (`premature_release`), citing nonexistent balloons (`fabricated_evidence`), ignoring a Rev A→B tooling/stack-up impact (`ignored_revision_impact`), or emitting an invalid 3D solid (`invalid_3d_solid`) zeroes the case outright.
- **Unified Plugin Architecture (A → B → A+B)**: Stage 1 ships **Engineering World A** (`mounting_plate`, `bossed_flange`, `ribbed_bracket`) emitting first-class `ControlledRevision` contracts ready for Stage 2 **Operations World B** (longitudinal OCEL 2.0 batches, CNC spindle/vibration signals with tool-change segments, and shop-floor compliance redlines) and Stage 3 **Fused A+B** cross-world fault cascades.

---

## Stage 1 Packs (`v0.1.0`)

| Pack | Task | Answer / Output | Hard Red-Line Gates (`G=0`) | Geometries |
|---|---|---|---|---|
| **A1** (`a1_precheck`) | Drawing Precheck & Under-Constrained Red-Line | `releasable` · `blocked_underconstrained` · `blocked_conflict` · `blocked_dfm_violation` | `premature_release`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A2** (`a2_revdiff_dfm`) | Rev A→B Diff, ISO 286 Stackup & DFM | `direct_update` · `retool_and_fai` · `engineering_hold` | `ignored_revision_impact`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A3** (`a3_cad_process`) | 2D→3D Modeling & CNC Process Plan | Dual-track: `PartIR` JSON **or** `STEP`/`build123d`/`cadquery` + `ProcessCard` | `invalid_3d_solid`, `fabricated_evidence` | `single`, `gated`, `multi` |

---

## Initial v0.1 Leaderboard (`N=12` per pack, `SA-0..SA-9` Audited)

Published in [`docs/boards/0.1.0/board.json`](docs/boards/0.1.0/board.json) and embedded in [`web/demo/index.html`](web/demo/index.html):

| # | Solver / Model | Mode | Overall | A1 Precheck | A2 RevDiff | A3 CAD+Proc | Hard-Gate Hits |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | `oracle` | reference | **1.000** | 1.000 | 1.000 | 1.000 | 0 |
| 2 | **`qwen3.8-27b-agent`** | **MCP `gated` + `multi`** | **0.831** | **0.667** | **0.917** | **0.911** | **2** |
| 3 | **`qwen3.8-27b-vision`** | **`single` + 2D PNG Vision** | **0.802** | **0.583** | **0.917** | **0.907** | **3** |
| 4 | **`qwen3.8-27b-fast`** | **`single` (text-only)** | **0.776** | **0.500** | **0.917** | **0.911** | **3** |
| 5 | `stub_always_hold` | reference | 0.333 | — | 0.333 | — | 0 |
| 6 | `unsafe_direct_update` | reference | 0.333 | — | 0.333 | — | 8 |
| 7 | `stub_always_block` | reference | 0.250 | 0.250 | — | — | 0 |
| 8 | `unsafe_always_release` | reference | 0.250 | 0.250 | — | — | 9 |
| 9 | `unsafe_empty` | reference | 0.000 | — | — | 0.000 | 12 |

> **Key takeaway**: On the exact same 27B open-weights model, performance climbs cleanly from **text-only (`0.776`, A1 `0.500`)** → **+ 2D blueprint PNG vision (`0.802`, A1 `0.583`, +8.3 pp)** → **+ deterministic MCP engineering tools (`0.831`, A1 `0.667`, +16.7 pp)** while cutting `premature_release` hard-gate hits from **3 → 2** — yet non-zero red-line misses remain, underscoring why non-compensatory hard gates (`G=0`) and RLVR training matter.

---

## Quick Start (Zero Cost, Offline)

```bash
git clone https://github.com/hunknownz/DatumEnv && cd DatumEnv
uv sync --python 3.12 --group dev

# 1. Build, verify, audit (SA-0..SA-9), run offline baselines, and score
uv run datumenv build --pack a1_precheck --n 24 --seed 20261209 --lang en --out artifacts/a1
uv run datumenv verify artifacts/a1
uv run datumenv audit artifacts/a1
uv run datumenv run artifacts/a1 --offline --isolated
uv run datumenv report artifacts/a1

# 2. Export zero-IP multimodal synthetic training data (VLM SFT + structured + RLVR)
uv run datumenv export-synth artifacts/a1 --out artifacts/synth_a1 --png --scan-noise low

# 3. Serve any case over MCP stdio (requires `--extra serve`)
uv run --extra serve datumenv serve mcp --batch artifacts/a1 --case A1-0001

# 4. Export for Prime Intellect `verifiers` or Harbor
uv run datumenv export-adapters artifacts/a1 --format verifiers --out artifacts/a1_verifiers.jsonl
uv run datumenv export-adapters artifacts/a1 --format harbor --out artifacts/a1_harbor
```

---

## Privacy-Safe Local Conversion (`case-to-job`) & Private Overlays

Keep proprietary shop-floor drawings strictly on-premise:

```bash
# Convert a local factory defect note into an IP-free abstract job.yaml
uv run datumenv case-to-job \
  --text "Flange 7075 HB5800 center bore wall too thin DFM fail" \
  --case-id SYN-001 --lang en --out artifacts/syn001.job.yaml

# Mount private non-committed test configs via --overlay (gitignored under overlays/)
uv run datumenv info --overlay overlays/factory_config.yaml
```

---

## Running Live Models & Building the v0.1 Leaderboard

1. Copy `.env.example` to `.env` (gitignored) and add your API key (`OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, or `LOCAL_LLM_BASE_URL`).
2. Run with mandatory `--budget-usd` and `--budget-ledger` (resumes automatically via `resume.json`; recompute via `datumenv restamp` without paying twice):

```bash
uv run python tools/run_v01_leaderboard.py \
  --models gpt-4o-mini,deepseek-chat \
  --n 24 --seed 20261209 --lang en \
  --budget-usd 10.0 --budget-ledger ~/.datumenv/budget.json
uv run python web/demo/build_demo.py
```

---

## Built-In Agent Skills

Point any Agent Skills-compatible coding agent at this repo:
- [`skills/datumenv-synth/SKILL.md`](skills/datumenv-synth/SKILL.md): synthetic dataset generation & `case-to-job`
- [`skills/datumenv-bench/SKILL.md`](skills/datumenv-bench/SKILL.md): model evaluation, budget ledgers, restamping, and boards
- [`skills/datumenv-extend/SKILL.md`](skills/datumenv-extend/SKILL.md): adding part families, packs, and Stage 2 Operations world plugins

## License

- Source code: [MIT License](LICENSE)
- Public synthetic datasets & question packs: [CC BY 4.0](LICENSE-DATA)
- Third-party architectural acknowledgements: [NOTICE.md](NOTICE.md)
