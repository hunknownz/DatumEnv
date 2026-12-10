---
name: datumenv-extend
description: Extend DatumEnv with custom precision-machining part families, task packs, tolerance/DFM rules, private local `--overlay` test suites, or Stage 2 Operations World plugins.
---

# datumenv-extend — Add Worlds, Part Families, Packs & Private Overlays

## Architecture Rules

1. **Every world parameter MUST declare `fact`, `gold`, or `knob`** in `WorldPlugin.latent_schema`. Unclassified keys are rejected at registration time.
2. **Every pack MUST declare `mounts` and `why_not`** covering all 4 geometries (`single`, `gated`, `slices`, `multi`).
3. **Register external packages via `pyproject.toml` entry points**:

```toml
[project.entry-points."datumenv.worlds"]
my_world = "my_pkg.world:build_world"

[project.entry-points."datumenv.packs"]
my_pack = "my_pkg.pack:build_pack"
```

## Mounting Private Factory Test Suites (`--overlay`)

Keep proprietary customer test cases outside Git in a local `overlays/` directory (already gitignored):

```bash
uv run datumenv info --overlay overlays/factory_config.yaml
uv run datumenv run artifacts/private_batch --models local-qwen --overlay overlays/factory_config.yaml --budget-usd 0 --budget-ledger ~/.datumenv/budget.json
```

## Connecting to Stage 2 Operations World B

Every Engineering World A part emits a `ControlledRevision` (`datumenv.contracts.revisions`). Stage 2 shop-floor batches (`datumenv.worlds.operations.contract.ShopBatchRef`) reference `ControlledRevision` directly so Rev A→B engineering changes fuse seamlessly with CNC machine signals and OCEL 2.0 batch genealogy.
