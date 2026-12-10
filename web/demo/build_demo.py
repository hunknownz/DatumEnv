"""Build the standalone zero-backend `web/demo/index.html` by inlining `data.json`."""
from __future__ import annotations

from pathlib import Path


def build_demo() -> Path:
    demo_dir = Path(__file__).resolve().parent
    tpl = (demo_dir / "template.html").read_text(encoding="utf-8")
    data_json = (demo_dir / "data.json").read_text(encoding="utf-8")
    html = tpl.replace("__INLINED_DEMO_DATA__", data_json)
    out = demo_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = build_demo()
    print(f"[datumenv] built standalone demo -> {p} ({p.stat().st_size:,} bytes)")
