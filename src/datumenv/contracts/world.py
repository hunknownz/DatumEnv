"""World plugin contract with mandatory `fact / gold / knob` provenance separation."""
from __future__ import annotations

from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from datumenv_core.fingerprint import semantic_package_sha
from datumenv_kernel.schema import RawWorld

LatentClass = Literal["fact", "gold", "knob"]
VALID_LATENT_CLASSES: frozenset[str] = frozenset({"fact", "gold", "knob"})


@dataclass(frozen=True)
class LatentDecl:
    """Every parameter accepted by a world MUST declare its provenance class."""

    key: str
    provenance: LatentClass
    description: str = ""

    def __post_init__(self) -> None:
        if self.provenance not in VALID_LATENT_CLASSES:
            raise ValueError(
                f"Invalid provenance class {self.provenance!r} for key {self.key!r}; "
                f"must be one of {sorted(VALID_LATENT_CLASSES)}"
            )


@runtime_checkable
class WorldPlugin(Protocol):
    """Protocol implemented by Engineering (A), Operations (B), and Fused (A+B) worlds."""

    name: str
    package_root: Path
    latent_schema: dict[str, LatentDecl]

    def validate_case_spec(self, case_spec: dict[str, Any]) -> list[str]:
        """Return premise conflicts (non-empty list blocks emission)."""
        ...

    def render_case(
        self,
        case_spec: dict[str, Any],
        *,
        seed: str | int,
        pack_name: str,
        language: str = "zh",
    ) -> RawWorld:
        """Deterministically synthesize a complete `RawWorld` from `case_spec` + `seed`."""
        ...


def validate_latent_schema(schema: dict[str, LatentDecl]) -> None:
    """Enforce that every declared latent key has an explicit fact/gold/knob class."""
    if not schema:
        raise ValueError("WorldPlugin must declare a non-empty latent_schema.")
    for k, decl in schema.items():
        if decl.key != k:
            raise ValueError(f"Key mismatch in latent_schema: {k!r} != {decl.key!r}")
        if decl.provenance not in VALID_LATENT_CLASSES:
            raise ValueError(f"Unclassified latent key {k!r}: {decl.provenance!r}")


class WorldRegistry:
    """Registry supporting both programmatic registration and pyproject entry points."""

    def __init__(self) -> None:
        self._worlds: dict[str, WorldPlugin] = {}

    def register(self, world: WorldPlugin) -> None:
        validate_latent_schema(world.latent_schema)
        self._worlds[world.name] = world

    def get(self, name: str) -> WorldPlugin:
        if name not in self._worlds:
            self.load_entry_points()
        if name not in self._worlds:
            raise KeyError(f"Unknown world plugin {name!r}; registered: {sorted(self._worlds)}")
        return self._worlds[name]

    def list_names(self) -> list[str]:
        self.load_entry_points()
        return sorted(self._worlds)

    def world_sha(self, name: str) -> str:
        world = self.get(name)
        return semantic_package_sha(world.package_root)

    def load_entry_points(self) -> None:
        for ep in entry_points(group="datumenv.worlds"):
            if ep.name not in self._worlds:
                try:
                    plugin = ep.load()()
                    self.register(plugin)
                except ModuleNotFoundError:
                    # Allow partial builds during milestone bring-up
                    continue
