"""Scorer vintage & publish gate.

Refuses publication if a batch is empty, mixes languages, mixes scorer versions,
is stale relative to current code, contains unstamped rows, or contains any
row where a judge crashed (`judge_errors`).
"""
from __future__ import annotations

from typing import Iterable, Mapping

UNSTAMPED = "<unstamped>"


class NotPublishable(RuntimeError):
    """Raised by the publish gate; cannot be silently ignored."""


def vintages(rows: Iterable[Mapping], key: str = "judging_sha16") -> dict[str, int]:
    """Count rows per scorer fingerprint; missing/empty maps to `UNSTAMPED`."""
    counts: dict[str, int] = {}
    for row in rows:
        stamp = str(row.get(key) or UNSTAMPED)
        counts[stamp] = counts.get(stamp, 0) + 1
    return counts


def provenance(
    rows: Iterable[Mapping],
    current: str,
    key: str = "judging_sha16",
) -> dict:
    """Summarize measurement provenance without raising."""
    row_list = list(rows)
    vint = vintages(row_list, key=key)
    unstamped = vint.get(UNSTAMPED, 0)
    stamped = {k: v for k, v in vint.items() if k != UNSTAMPED}
    why: list[str] = []
    if unstamped:
        why.append(f"{unstamped} rows carry no judging stamp ({key})")
    if len(stamped) > 1:
        why.append(f"mixed judging versions: {sorted(stamped)}")
    stale_versions = {k: v for k, v in stamped.items() if k != current}
    if stale_versions:
        why.append(
            f"{sum(stale_versions.values())} rows at {sorted(stale_versions)} != current {current}"
        )
    return {
        "measured_under": vint,
        "current": current,
        "stale": bool(unstamped or stale_versions or len(stamped) > 1),
        "why": why,
    }


def assert_publishable(
    rows: Iterable[Mapping],
    current: str,
    *,
    where: str = "",
    key: str = "judging_sha16",
) -> None:
    """Raise `NotPublishable` unless every row is clean, current, and homogeneous."""
    row_list = list(rows)
    loc = f" · {where}" if where else ""
    if not row_list:
        raise NotPublishable(f"Publish gate failed{loc}: zero rows (empty batch is not a pass).")

    prov = provenance(row_list, current, key=key)
    vint = prov["measured_under"]
    stamped = {k: v for k, v in vint.items() if k != UNSTAMPED}
    unstamped = vint.get(UNSTAMPED, 0)
    issues: list[str] = []

    languages = {str(r.get("language") or "zh") for r in row_list}
    if len(languages) > 1:
        issues.append(f"mixed languages sharing one denominator: {sorted(languages)}")
    if len(stamped) > 1:
        issues.append(f"mixed judging versions sharing one denominator: {sorted(stamped)}")
    stale_versions = {k: v for k, v in stamped.items() if k != current}
    if stale_versions:
        issues.append(
            f"stale batch: {sum(stale_versions.values())} rows at {sorted(stale_versions)} != current {current}"
        )
    if unstamped:
        issues.append(f"unstamped rows: {unstamped} rows lack `{key}`")

    crashed = [r for r in row_list if r.get("judge_errors")]
    if crashed:
        names = sorted({str(n) for r in crashed for n in (r.get("judge_errors") or ())})
        issues.append(
            f"judge errors in {len(crashed)} rows ({names[:5]}): a crash is a failed measurement, not N/A"
        )

    if issues:
        bullet_list = "\n  · ".join(issues)
        raise NotPublishable(
            f"Publish gate failed{loc}:\n  · {bullet_list}\n"
            "Remediation: recompute the batch from stored raw responses via `datumenv restamp`."
        )
