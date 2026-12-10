"""MountTable: enforces explicit geometry mounting and `why_not` documentation."""
from __future__ import annotations

from dataclasses import dataclass, field

GEOMETRIES: tuple[str, ...] = ("single", "gated", "slices", "multi")
SUBJECTS: tuple[str, ...] = ("LAST", "TRAJ", "SLICE", "TOOL_TRACE")


@dataclass(frozen=True)
class MountEntry:
    pack_name: str
    mounts: dict[str, str]
    why_not: dict[str, str]


class MountTable:
    """Every registered pack/judge must cover ALL geometries in `mounts` or `why_not`."""

    def __init__(self) -> None:
        self._entries: dict[str, MountEntry] = {}

    def mount(
        self,
        name: str,
        mounts: dict[str, str],
        *,
        why_not: dict[str, str] | None = None,
    ) -> MountEntry:
        reasons = dict(why_not or {})
        for geo, subj in mounts.items():
            if geo not in GEOMETRIES:
                raise ValueError(f"Unknown geometry {geo!r}; allowed: {GEOMETRIES}")
            if subj not in SUBJECTS:
                raise ValueError(f"Unknown subject {subj!r}; allowed: {SUBJECTS}")
            if geo in reasons:
                raise ValueError(f"Geometry {geo!r} cannot appear in both mounts and why_not")

        missing = [g for g in GEOMETRIES if g not in mounts and not str(reasons.get(g) or "").strip()]
        if missing:
            raise ValueError(
                f"MountTable violation for {name!r}: unmounted geometries {missing} "
                "must provide non-empty reasons in `why_not`."
            )

        entry = MountEntry(pack_name=name, mounts=dict(mounts), why_not=reasons)
        self._entries[name] = entry
        return entry

    def subject_for(self, name: str, geometry: str) -> str | None:
        if geometry not in GEOMETRIES:
            raise ValueError(f"Unknown geometry {geometry!r}")
        entry = self._entries[name]
        return entry.mounts.get(geometry)

    def summary(self) -> dict[str, dict]:
        return {
            k: {"mounts": v.mounts, "why_not": v.why_not}
            for k, v in sorted(self._entries.items())
        }
