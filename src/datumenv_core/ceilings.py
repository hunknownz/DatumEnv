"""Degenerate ceiling comparison against noise floor."""
from __future__ import annotations

from typing import Callable, Iterable, Mapping

RESOLVE_MULTIPLIER = 2.0


def resolve_noise(
    dim: str,
    noise: Mapping[str, float] | float | None,
    *,
    alias: Mapping[str, str] | None = None,
) -> float | None:
    """Resolve the noise floor for dimension `dim` (None means unmeasured, never 0)."""
    if noise is None:
        return None
    if isinstance(noise, (int, float)):
        val = float(noise)
        return val if val >= 0 else None
    if dim in noise and noise[dim] is not None:
        return float(noise[dim])
    if alias and dim in alias and alias[dim] in noise and noise[alias[dim]] is not None:
        return float(noise[alias[dim]])
    return None


def degenerate(
    rows: Iterable[Mapping],
    *,
    stub_solvers: Iterable[str],
    oracle_solvers: Iterable[str] = (),
    dims: Iterable[str] = (),
    solver_field: str = "solver",
    noise: Mapping[str, float] | float | None = None,
    noise_alias: Mapping[str, str] | None = None,
    direction: Mapping[str, str] | None = None,
    extractor: Callable[[Mapping, str], float | None] | None = None,
) -> dict[str, dict]:
    """Compare best real solver against best degenerate stub per dimension."""
    stubs = set(stub_solvers)
    oracles = set(oracle_solvers)
    get_val = extractor or (lambda r, k: r.get(k))
    row_list = list(rows)
    dim_list = list(dims)

    per: dict[str, dict[str, list[float]]] = {d: {} for d in dim_list}
    for row in row_list:
        sname = str(row.get(solver_field, ""))
        keys = dim_list or [k for k, v in row.items() if isinstance(v, (int, float, bool))]
        for k in keys:
            v = get_val(row, k)
            if isinstance(v, (int, float, bool)):
                per.setdefault(k, {}).setdefault(sname, []).append(float(v))

    out: dict[str, dict] = {}
    for dim, by_solver in per.items():
        means = {s: sum(vs) / len(vs) for s, vs in by_solver.items() if vs}
        deg = {s: m for s, m in means.items() if s in stubs and s not in oracles}
        real = {s: m for s, m in means.items() if s not in stubs and s not in oracles}
        if not deg or not real:
            why = "no_degenerate_floor" if real and not deg else ("no_real_solver" if deg else "empty")
            out[dim] = {
                "verdict": why,
                "n_deg": len(deg),
                "n_real": len(real),
                "degenerate_ceiling": None,
                "ceiling_by": None,
                "best_real": None,
                "best_real_by": None,
                "margin": None,
                "margin_over_noise": None,
                "noise": None,
            }
            continue

        d_dir = str((direction or {}).get(dim) or "higher")
        pick = min if d_dir == "lower" else max
        best_deg_name = pick(deg, key=lambda k: deg[k])
        best_real_name = pick(real, key=lambda k: real[k])
        bd = deg[best_deg_name]
        br = real[best_real_name]
        margin = (bd - br) if d_dir == "lower" else (br - bd)
        nz = resolve_noise(dim, noise, alias=noise_alias)

        if margin <= 0:
            verdict = "not_a_capability_dim"
        elif nz is None:
            verdict = "noise_unknown"
        elif margin < RESOLVE_MULTIPLIER * nz:
            verdict = "unresolved"
        else:
            verdict = "ok"

        out[dim] = {
            "degenerate_ceiling": round(bd, 4),
            "ceiling_by": best_deg_name,
            "best_real": round(br, 4),
            "best_real_by": best_real_name,
            "margin": round(margin, 4),
            "margin_over_noise": (round(margin / nz, 2) if nz and nz > 0 else None),
            "noise": nz,
            "direction": d_dir,
            "n_deg": len(deg),
            "n_real": len(real),
            "verdict": verdict,
        }
    return out
