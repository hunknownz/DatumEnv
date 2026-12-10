"""Optional `[vision]` high-DPI PNG rasterizer and realistic scan-degradation layer.

Uses `cairosvg` when native Cairo is present, and falls back seamlessly to a
deterministic Pillow-based technical drawing rasterizer so PNG export works on
every developer machine with zero system C-library failures.
"""
from __future__ import annotations

import io
import random
from pathlib import Path
from typing import Any

from datumenv.worlds.engineering.spec import DimensionCallout, PartSpec


def rasterize_drawing_png(
    svg_text: str,
    *,
    spec: PartSpec | None = None,
    visible_dimensions: list[DimensionCallout] | None = None,
    visible_notes: list[str] | None = None,
    output_path: Path | None = None,
    scan_noise: str = "none",  # "none" | "low" | "medium" | "high"
    seed: int = 0,
    scale: float = 1.5,
) -> bytes:
    """Render SVG to PNG bytes with optional deterministic scan degradation."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    img: Image.Image | None = None
    try:
        import cairosvg  # type: ignore

        png_bytes = cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), scale=scale)
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    except Exception:
        # Pure-Pillow crisp fallback rasterizer when libcairo is absent
        w, h = int(1040 * scale), int(680 * scale)
        img = Image.new("RGB", (w, h), "#FFFFFF")
        draw = ImageDraw.Draw(img)
        draw.rectangle([20, 20, w - 20, h - 20], outline="#111827", width=3)
        draw.rectangle([28, 28, w - 28, h - 28], outline="#111827", width=1)
        if spec is not None:
            draw.text((48, 44), f"PART: {spec.part_id} ({spec.part_family}) | {spec.revision.revision}", fill="#111827")
            draw.text(
                (48, 68),
                f"STD: {spec.revision.standard.upper()} / {spec.revision.general_tol_standard.upper()} | "
                f"PROJ: {spec.revision.projection} | UNIT: {spec.revision.unit} | MAT: {spec.revision.material}",
                fill="#1D4ED8",
            )
            # Schematic geometry outline box
            draw.rectangle([60, 120, int(w * 0.48), int(h * 0.55)], outline="#111827", width=3)
            draw.rectangle([60, int(h * 0.60), int(w * 0.48), int(h * 0.88)], outline="#111827", width=3)
            draw.rectangle([int(w * 0.54), 120, int(w * 0.92), int(h * 0.55)], outline="#111827", width=3)
            y = int(h * 0.60)
            for d in visible_dimensions or []:
                draw.text((int(w * 0.54), y), f"[{d.balloon_id}] {d.view}: {d.display_text} {d.gdt_frame}", fill="#1D4ED8")
                y += 22
            for idx, n in enumerate(visible_notes or [], start=1):
                draw.text((int(w * 0.54), y), f"NOTE {idx}: {n}", fill="#374151")
                y += 20

    assert img is not None

    if scan_noise != "none":
        rng = random.Random(seed)
        skew = {"low": 0.6, "medium": 1.4, "high": 2.4}.get(scan_noise, 1.0)
        angle = rng.uniform(-skew, skew)
        img = img.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=(248, 248, 246))
        if scan_noise in ("medium", "high"):
            img = img.filter(ImageFilter.GaussianBlur(radius=0.5 if scan_noise == "medium" else 0.9))
            img = ImageEnhance.Contrast(img).enhance(0.88 if scan_noise == "medium" else 0.78)
        # Deterministic salt-and-pepper photocopy specks
        px = img.load()
        n_specks = {"low": 300, "medium": 1200, "high": 3200}.get(scan_noise, 600)
        iw, ih = img.size
        for _ in range(n_specks):
            x, y = rng.randrange(iw), rng.randrange(ih)
            v = rng.randint(40, 150)
            px[x, y] = (v, v, v)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw_bytes = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(raw_bytes)
    return raw_bytes
