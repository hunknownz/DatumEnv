"""M4 release-readiness tests: board, standalone demo, skills, docs, and hygiene."""
from __future__ import annotations

import json
import re
from pathlib import Path

from datumenv_core.canary import CANARY_FIELD, CANARY_STRING

REPO = Path(__file__).resolve().parent.parent


def test_required_docs_and_skills_exist() -> None:
    required = [
        "README.md",
        "README.zh-CN.md",
        "LICENSE",
        "LICENSE-DATA",
        "NOTICE.md",
        "CANARY.md",
        "config.yaml",
        ".env.example",
        "docs/DATA_CARD.md",
        "docs/boards/0.1.0/board.json",
        "web/demo/index.html",
        "web/demo/data.json",
        "web/demo/build_demo.py",
        "tools/run_v01_leaderboard.py",
        ".github/workflows/ci.yml",
        "skills/datumenv-synth/SKILL.md",
        "skills/datumenv-bench/SKILL.md",
        "skills/datumenv-extend/SKILL.md",
    ]
    for rel in required:
        p = REPO / rel
        assert p.exists(), f"Missing release file: {rel}"

    for skill in ("datumenv-synth", "datumenv-bench", "datumenv-extend"):
        text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith("---\n")
        assert f"name: {skill}" in text
        assert "description:" in text


def test_board_json_and_standalone_demo_integrity() -> None:
    board = json.loads((REPO / "docs" / "boards" / "0.1.0" / "board.json").read_text(encoding="utf-8"))
    assert board["version"] == "0.1.0"
    assert board[CANARY_FIELD] == CANARY_STRING
    assert set(board["packs"]) == {"a1_precheck", "a2_revdiff_dfm", "a3_cad_process"}
    oracle_row = next(r for r in board["rows"] if r["solver"] == "oracle")
    assert oracle_row["overall"] == 1.0
    assert oracle_row["total_hard_gate_hits"] == 0
    for pack in board["packs"]:
        fp = board["fingerprints"][pack]
        assert len(fp["world_sha16"]) == 16
        assert len(fp["judging_sha16"]) == 16
        assert len(fp["seed_sha256"]) == 64

    demo_data = json.loads((REPO / "web" / "demo" / "data.json").read_text(encoding="utf-8"))
    for pack in ("a1_precheck", "a2_revdiff_dfm", "a3_cad_process"):
        sample = demo_data["samples"][pack]
        assert "<svg" in sample["svg"]
    assert "<svg" in demo_data["samples"]["a2_revdiff_dfm"]["svg_rev_a"]

    html = (REPO / "web" / "demo" / "index.html").read_text(encoding="utf-8")
    assert "__INLINED_DEMO_DATA__" not in html
    assert "a1_precheck" in html and "a2_revdiff_dfm" in html and "a3_cad_process" in html
    assert re.search(r"<script>.*const DEMO_DATA = \{", html, flags=re.S)
