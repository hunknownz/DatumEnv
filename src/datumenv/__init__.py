"""DatumEnv -- precision-manufacturing synthetic data and verifiable agent environment."""
from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"


def repo_or_data_root() -> Path:
    """Return the workspace root (editable install) or packaged `_data` root."""
    pkg = Path(__file__).resolve().parent
    packaged = pkg / "_data"
    if packaged.is_dir():
        return packaged
    # Editable source layout: src/datumenv/__init__.py -> repo root
    return pkg.parent.parent
