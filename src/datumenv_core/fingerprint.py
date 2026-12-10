"""Coarse, fine, and AST-semantic code fingerprinting.

Semantic Python hashing strips comments and docstrings so documentation edits
do not invalidate scored batches, while any executable logic or table change
immediately flips the fingerprint.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from typing import Iterable, Mapping

WIDTH = 16


def _sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()[:WIDTH]


def hash_seed(seed: str | int) -> str:
    """Full SHA-256 hex digest of a seed (batches record only the hash)."""
    return hashlib.sha256(str(seed).encode("utf-8")).hexdigest()


def combined(parts: Mapping[str, bytes]) -> str:
    """Whole-set fingerprint over sorted `(name, bytes)` pairs."""
    h = hashlib.sha256()
    for name in sorted(parts):
        h.update(name.encode("utf-8"))
        h.update(b"\x00")
        h.update(parts[name])
        h.update(b"\x00")
    return h.hexdigest()[:WIDTH]


def part_shas(parts: Mapping[str, bytes]) -> dict[str, str]:
    """Per-part 16-hex fingerprints `{part_name: sha16}`."""
    return {name: _sha(blob) for name, blob in parts.items()}


def parts_changed(
    before: Mapping[str, str],
    after: Mapping[str, str],
    used: Iterable[str],
) -> list[str]:
    """Return sorted names among `used` that changed (fail-closed if missing)."""
    return sorted(
        name for name in set(used) if name not in before or before[name] != after.get(name)
    )


def _strip_docstrings(node: ast.AST) -> ast.AST:
    for child in ast.walk(node):
        if isinstance(child, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(child, "body", None)
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                child.body = body[1:] or [ast.Pass()]
    return node


def semantic_python_bytes(source: str) -> bytes:
    """Normalize Python source via AST without comments or docstrings."""
    tree = ast.parse(source)
    stripped = _strip_docstrings(tree)
    return ast.dump(stripped, include_attributes=False).encode("utf-8")


def semantic_package_sha(root: Path, *, include_extensions: tuple[str, ...] = (".py", ".yaml", ".yml", ".json")) -> str:
    """Compute a deterministic semantic fingerprint over a package directory."""
    parts: dict[str, bytes] = {}
    root = Path(root).resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix.lower() not in include_extensions:
            continue
        rel = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        if path.suffix.lower() == ".py":
            parts[rel] = semantic_python_bytes(raw.decode("utf-8"))
        else:
            parts[rel] = raw
    return combined(parts)
