"""Local offline privacy-safe `case-to-job` converter.

Reads a plain-text factory review ticket or defect summary locally (zero cloud
calls, zero customer IP retained) and distills ONLY abstract `(fact, gold, knob)`
parameters into a clean `job.yaml` so DatumEnv can synthesize brand-new,
legally shareable synthetic parts reproducing the same engineering failure mode.
"""
from __future__ import annotations

import re
from typing import Any

import yaml

from datumenv_core import CANARY_STRING


def extract_abstract_case_spec(
    note_text: str,
    *,
    case_id: str = "SYN-0001",
    language: str = "zh",
) -> dict[str, Any]:
    """Extract an IP-free abstract case recipe from a factory review note."""
    low = note_text.lower()

    # 1. Part family classification
    if any(k in low for k in ("法兰", "flange", "凸台", "pcd", "节圆", "中心孔")):
        part_family = "bossed_flange"
    elif any(k in low for k in ("支架", "bracket", "加强筋", "筋板", "rib", "l型", "折弯")):
        part_family = "ribbed_bracket"
    else:
        part_family = "mounting_plate"

    # 2. Standards & precision tolerance detection
    standard = "asme" if any(k in low for k in ("asme", "第三角", "third angle", "inch", "英制")) else "gb_t"
    if any(k in low for k in ("hb5800", "hb 5800", "航空", "aerospace")):
        general_tol = "hb_5800_m"
    elif "iso 2768" in low or "iso2768" in low:
        general_tol = "iso_2768_mk"
    else:
        general_tol = "gb_t_1804_m"
    projection = "third_angle" if standard == "asme" else "first_angle"

    # 3. Pack & failure mode classification
    is_rev = any(k in low for k in ("换版", "rev b", "revision", "eco", "升版", "改版"))
    if is_rev:
        pack = "a2_revdiff_dfm"
        if any(k in low for k in ("超差", "干涉", "过盈", "壁厚不足", "hold", "阻断", "不合格")):
            rev_scenario = "engineering_hold"
        elif any(k in low for k in ("首件", "fai", "h6", "收紧", "改孔", "换刀", "工装")):
            rev_scenario = "retool_and_fai"
        else:
            rev_scenario = "direct_update"
        spec: dict[str, Any] = {
            "case_id": case_id,
            "part_family": part_family,
            "standard": standard,
            "general_tol_standard": general_tol,
            "projection": projection,
            "unit": "mm",
            "rev_scenario": rev_scenario,
            "language": language,
        }
    else:
        pack = "a1_precheck"
        if any(k in low for k in ("欠约束", "漏标", "缺尺寸", "missing", "underconstrained")):
            defect_mode = "blocked_underconstrained"
        elif any(k in low for k in ("冲突", "打架", "英公制", "混用", "conflict", "unit")):
            defect_mode = "blocked_conflict"
        elif any(k in low for k in ("壁厚", "清根", "圆角", "深径比", "钻穿", "斜面", "dfm", "薄壁")):
            defect_mode = "blocked_dfm_violation"
        else:
            defect_mode = "releasable"
        spec = {
            "case_id": case_id,
            "part_family": part_family,
            "standard": standard,
            "general_tol_standard": general_tol,
            "projection": projection,
            "unit": "mm",
            "defect_mode": defect_mode,
            "language": language,
        }

    # Optional material cue (strictly standardized alloy names only, no customer strings!)
    for mat_key, mat_val in (("7075", "7075-T6"), ("6061", "6061-T6"), ("304", "304 Stainless"), ("45#", "45# Steel")):
        if mat_key in low:
            spec["material"] = mat_val
            break

    # Explicitly strip any customer drawing IDs/text -- return ONLY abstract parameters!
    return {
        "_canary": CANARY_STRING,
        "pack": pack,
        "world": "engineering",
        "language": language,
        "seed": 20261209,
        "cases": [spec],
    }


def dump_job_yaml(job_dict: dict[str, Any]) -> str:
    return yaml.safe_dump(job_dict, allow_unicode=True, sort_keys=False)
