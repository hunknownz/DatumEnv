"""Pack plugin contract (decouples core runner from specific task packs)."""
from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, Callable

from datumenv_core.fingerprint import semantic_package_sha
from datumenv_kernel.schema import GradeReport, RawWorld, SolverOutput, SolverPayload, VerifierPayload


@dataclass(frozen=True)
class PayloadView:
    """Controls which observation streams/keys are visible to a pack's solver."""

    include_observations: tuple[str, ...] | None = None
    drop_context_keys: tuple[str, ...] = ()
    drop_fact_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class GoldDerivation:
    """Named deterministic provenance policy for a gold field."""

    name: str
    description: str
    derives_from: tuple[str, ...]


@dataclass(frozen=True)
class EmissionSpec:
    """Pack-specific callbacks consumed by the shared SA-0..SA-10 audit."""

    gold_classes: tuple[str, ...]
    rederive_gold: Callable[[RawWorld], str]
    extract_surface_features: Callable[[SolverPayload], dict[str, float]]
    realism_predicates: tuple[Callable[[RawWorld], str | None], ...] = ()
    extra_forbidden_tokens: Callable[[RawWorld], tuple[str, ...]] = lambda _raw: ()


@dataclass
class PackPlugin:
    """Self-contained evaluation & synthetic-data pack registered via entry-points."""

    name: str
    world_name: str
    title_en: str
    title_zh: str
    package_root: Path
    generate_job_cases: Callable[[int, str | int, str], list[dict[str, Any]]]
    grade: Callable[[SolverOutput, VerifierPayload], GradeReport]
    verifier_ref: str  # dotted `pkg.mod:func` for Layer 4 subprocess execution
    emission: EmissionSpec
    mounts: dict[str, str]
    why_not: dict[str, str]
    view: PayloadView = field(default_factory=PayloadView)
    gold_derivations: tuple[GoldDerivation, ...] = ()
    reference_solvers: dict[str, Callable[[SolverPayload], SolverOutput]] = field(default_factory=dict)
    taxonomy_capability: str = "Reasoning"  # Recognition | Reasoning | Judging (MechVQA alignment)


class PackRegistry:
    """Registry for built-in and external pack plugins."""

    def __init__(self) -> None:
        self._packs: dict[str, PackPlugin] = {}

    def register(self, pack: PackPlugin) -> None:
        self._packs[pack.name] = pack

    def get(self, name: str) -> PackPlugin:
        if name not in self._packs:
            self.load_entry_points()
        if name not in self._packs:
            raise KeyError(f"Unknown pack plugin {name!r}; registered: {sorted(self._packs)}")
        return self._packs[name]

    def list_names(self) -> list[str]:
        self.load_entry_points()
        return sorted(self._packs)

    def judge_sha(self, name: str) -> str:
        pack = self.get(name)
        return semantic_package_sha(pack.package_root)

    def load_entry_points(self) -> None:
        for ep in entry_points(group="datumenv.packs"):
            if ep.name not in self._packs:
                try:
                    plugin = ep.load()()
                    self.register(plugin)
                except ModuleNotFoundError:
                    continue
