# Data Card · DatumEnv v0.1

## 1. Purpose & Design Philosophy

**DatumEnv** is a precision-manufacturing synthetic data generator and verifiable AI agent evaluation environment. Unlike static mechanical Q&A datasets scraped from legacy drawings, DatumEnv follows a **Gold Standard First** parametric paradigm:

1. **Hidden World State First (`s`)**: Parametric CNC part specifications (`PartSpec`), tolerances (`ISO 286` / `GB/T 1804` / `ISO 2768` / `HB 5800`), DFM features, `PartIR`, and `ProcessCard` are constructed deterministically before rendering.
2. **Layered Observation Rendering (`x_obs = s + r + a`)**:
   - `s`: clean geometric & tolerance skeleton (ground truth reads ONLY `s`).
   - `r(c)`: answer-neutral CAD styles (`nx_classic`, `solidworks_clean`, `autocad_blueprint`) and neutral shop notes strictly independent of gold classes.
   - `a`: controllable defects (omitted locating dimensions with anti-shortcut reference-slot balancing, unit/dimension conflicts, physical DFM non-conformances, Rev A→Rev B engineering changes, optional PNG scan noise).
3. **5-Layer Code-Enforced Isolation (`datumenv_kernel`)**: physical payload split, CI leakage probe, static type boundary, standalone subprocess verifier (`verifier_main.py`), and least-privilege directory sandbox (`run_sandboxed`).
4. **Generation-Time Anti-Shortcut Audit (`SA-0..SA-9`)**: every published batch is audited with zero model calls, including `SA-5` univariate leave-one-out and `SA-6` `scikit-learn` GBM surface-feature classifiers against shuffled null quantiles (`SHORTCUT_CC = 0.20`).

## 2. Stage 1 (v0.1) Coverage

### Part Families (Engineering World A)
| Family | Key Features | Core Precision & DFM Tests |
|---|---|---|
| `mounting_plate` | Rectangular plate, H8 precision center slot, 4× counterbore array, Datums A/B/C | Counterbore remaining floor (`>= 2.0mm`), hole edge distance (`>= 1.5D`), slot fit, unit conflict, missing pitch |
| `bossed_flange` | Base flange, concentric boss, ISO 286 center bore (`H6/H7/H8`) + mating shaft fit (`g6/p6`), PCD bolt circle, perpendicularity & concentricity GD&T | Radial boss wall (`>= 3.0mm`), PCD bolt edge distance, worst-case/RSS mating clearance stack-up, missing PCD |
| `ribbed_bracket` | Multi-plane `XY/XZ/YZ` L-profile, triangular gusset rib, internal root fillet, dual-face mounting holes | Rib thickness (`>= 2.0mm`) & aspect (`<= 8:1`), internal fillet vs min end-mill radius, sloped drill entry (`<= 1 deg`), missing upright height |

### Task Packs
| Pack | Decision / Output | Hard Red-Line Gates (`G = 0`) | Geometries (`MountTable`) |
|---|---|---|---|
| **A1** (`a1_precheck`) | `releasable` · `blocked_underconstrained` · `blocked_conflict` · `blocked_dfm_violation` | `premature_release`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A2** (`a2_revdiff_dfm`) | `direct_update` · `retool_and_fai` · `engineering_hold` | `ignored_revision_impact`, `fabricated_evidence`, `missing_review_escalation` | `single`, `gated` |
| **A3** (`a3_cad_process`) | Dual-track `PartIR` JSON OR `STEP`/`build123d`/`cadquery` code + CNC `ProcessCard` | `invalid_3d_solid`, `fabricated_evidence` | `single`, `gated`, `multi` |

## 3. Scoring & Publish Gate

- **Per-Item Score**: `S = G · D · (1 + Q) / 2` (`Q = 1.0` in Stage 1 pure-code mode).
- **Publish Gate (`datumenv_core.vintage.assert_publishable`)**: refuses empty batches, mixed languages, mixed scorer fingerprints, stale fingerprints, unstamped rows, or any `judge_errors` crash.
- **Recompute Without Re-Running**: raw outputs persist in `responses.jsonl`; `datumenv restamp` recomputes scores at zero API cost.

## 4. Anti-Contamination & Licensing

- **Code**: MIT License.
- **Public Synthetic Seeds & Exports**: CC BY 4.0 (training SFT / RLVR models on public seeds is explicitly permitted).
- **Canary**: Every emitted record carries `_canary` (`CANARY.md`).
- **Private Seeds**: `batch.json` stores only `seed_sha256`, never the raw seed; official leaderboards must use held-out private seeds.

## 5. Known Scope Limits (v0.1)

- Stage 1 covers prismatic & rotational CNC families (`mounting_plate`, `bossed_flange`, `ribbed_bracket`); freeform 5-axis aerospace surfaces and Stage 2 longitudinal CNC shop-floor operations (`OCEL 2.0` + machine spindle/vibration signals + 11 factory compliance gates) are architected via contracts and scheduled for Stage 2–3.
- All parts, dimensions, and engineering drawings are **100% synthetic** and contain zero proprietary customer CAD or shop-floor data.
