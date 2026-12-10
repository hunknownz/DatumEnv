"""Local `.env` / `DATUMENV_ENV_FILE` secret loader (never prints or persists keys)."""
from __future__ import annotations

import os
from pathlib import Path

from datumenv import repo_or_data_root


def load_env_map(env_file: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from `env_file`, `DATUMENV_ENV_FILE`, or repo `.env`, merged with `os.environ`."""
    out = dict(os.environ)
    candidates: list[Path] = []
    if env_file is not None:
        candidates.append(Path(env_file))
    env_var = os.environ.get("DATUMENV_ENV_FILE")
    if env_var:
        candidates.append(Path(env_var))
    candidates.append(Path.cwd() / ".env")
    candidates.append(repo_or_data_root() / ".env")

    for path in candidates:
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in out:
                out[k] = v
            elif k and not out.get(k):
                out[k] = v
    return out
