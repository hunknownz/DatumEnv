---
name: datumenv-synth
description: Generate audited synthetic precision-machining parts, 2D engineering drawings, and VLM/RLVR training datasets from `job.yaml`, built-in packs, or privacy-safe local review notes (`case-to-job`). Zero model calls required for generation.
---

# datumenv-synth — Generate Synthetic Parts & Training Datasets

## Entry Point A: Generate from a built-in pack or `job.yaml` (Zero API Cost)

```bash
uv run datumenv build --pack a1_precheck --n 40 --seed 20261209 --lang zh --out artifacts/a1_batch
uv run datumenv verify artifacts/a1_batch
uv run datumenv audit artifacts/a1_batch
uv run datumenv export-synth artifacts/a1_batch --out artifacts/synth_a1 --png --scan-noise low
```

Outputs under `artifacts/synth_a1/`:
- `vlm_sft.jsonl`: Multimodal VLM SFT records (aligned with `Recognition / Reasoning / Judging` taxonomy)
- `structured_full.jsonl`: Full `PartSpec + ControlledRevision + DFM + ProcessCard + Gold`
- `rlvr_tasks.jsonl`: Verifiable RLVR task tuples (`solver_payload + verifier_ref + gold`)
- `drawings/*.svg` and `drawings/*.png`: Standards-compliant 2D engineering drawings
- `manifest.json`: Provenance (`seed_sha256`, `world_sha16`, CC-BY-4.0, `_canary`)

## Entry Point B: Privacy-Safe Local Conversion from Factory Notes

Never upload customer drawings or proprietary part IDs. Run `case-to-job` offline locally to distill ONLY abstract `(fact, gold, knob)` parameters and synthesize a brand-new, IP-free part:

```bash
uv run datumenv case-to-job \
  --text "法兰 7075 HB5800 中心孔壁厚不足 DFM不通过" \
  --case-id SYN-001 --out artifacts/syn001.job.yaml
uv run datumenv build --job artifacts/syn001.job.yaml --out artifacts/syn001_batch
```

## Reading Emission & Audit Rejections

- **Premise conflict** during `build`: contradictory geometry (e.g. `pitch_x >= length`) is blocked before emission.
- **SA-5 / SA-6 red** during `audit`: a blind classifier guessed the gold class from content-free surface features (`cc >= 0.20`). Balance note/dimension counts or style knobs before publishing.
