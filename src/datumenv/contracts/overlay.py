"""Configuration & private local overlay loader (zero customer data in git)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from datumenv import repo_or_data_root


@dataclass
class OverlayConfig:
    """Declares an external, non-committed private evaluation overlay directory."""

    overlay_dir: Path
    config_patch: dict[str, Any] = field(default_factory=dict)
    private_job_files: list[Path] = field(default_factory=list)


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(
    config_path: Path | None = None,
    *,
    overlay_path: Path | None = None,
) -> dict[str, Any]:
    """Load packaged `config.yaml`, then merge `config.local.yaml` and optional overlay."""
    root = repo_or_data_root()
    base_path = config_path or (root / "config.yaml")
    cfg = yaml.safe_load(base_path.read_text(encoding="utf-8")) if base_path.is_file() else {}

    local_cfg = root / "config.local.yaml"
    if local_cfg.is_file():
        cfg = _deep_merge(cfg, yaml.safe_load(local_cfg.read_text(encoding="utf-8")) or {})

    env_overlay = os.environ.get("DATUMENV_CONFIG_OVERLAY")
    for extra in (Path(env_overlay) if env_overlay else None, overlay_path):
        if extra and extra.is_file():
            cfg = _deep_merge(cfg, yaml.safe_load(extra.read_text(encoding="utf-8")) or {})

    return cfg


def load_private_overlay_dir(overlay_dir: Path) -> OverlayConfig:
    """Discover private local config patches and job YAML files outside git."""
    d = Path(overlay_dir).resolve()
    if not d.is_dir():
        raise FileNotFoundError(f"Overlay directory does not exist: {d}")
    patch_file = d / "config.yaml"
    patch = yaml.safe_load(patch_file.read_text(encoding="utf-8")) if patch_file.is_file() else {}
    jobs = sorted(d.glob("*.job.yaml")) + sorted((d / "jobs").glob("*.job.yaml")) if (d / "jobs").is_dir() else sorted(d.glob("*.job.yaml"))
    return OverlayConfig(overlay_dir=d, config_patch=patch or {}, private_job_files=jobs)
