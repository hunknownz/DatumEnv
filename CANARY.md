# Benchmark Canary String

Every public benchmark pack, generated job artifact, and exported synthetic
record emitted by DatumEnv carries the following canary string so corpus
maintainers and auditors can detect benchmark presence in training sets:

```text
DATUMENV-CANARY-2026:7f4c9a12-8b3e-4d51-9c2a-precision-mfg-synth-v1
```

## Policy

- **Training on public seeds is permitted** under CC BY 4.0 (synthetic data
  generation is a first-class purpose of DatumEnv).
- **Official leaderboards MUST use private held-out seeds** (only `seed_sha256`
  is recorded in published batches until a board is retired).
- Never report a score measured on a seed the model was trained on as an
  uncontaminated leaderboard result.
