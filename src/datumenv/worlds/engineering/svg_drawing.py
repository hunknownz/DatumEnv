"""Pure-Python standards-compliant 2D engineering drawing SVG renderer.

Supports:
- First-angle (GB/T, ISO) and Third-angle (ASME) orthographic view layouts + projection icon
- Line hierarchy: thick continuous outline, thin dimension/witness, dashed hidden, dash-dot centerline
- 45-degree section hatching, Datum A/B/C triangles, GD&T frames, inspection balloons (B01..B08)
- Bilingual (`zh` / `en`) title block displaying standard, HB 5800 / GB/T 1804 / ISO 2768 general tol, unit, revision
"""
from __future__ import annotations

import html
import math
from typing import Any

from datumenv.worlds.engineering.spec import DimensionCallout, PartSpec


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _balloon(x: float, y: float, label: str, color: str) -> str:
    return (
        f'<g class="balloon">'
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" fill="#FFFFFF" stroke="{color}" stroke-width="1.3"/>'
        f'<text x="{x:.1f}" y="{y + 3.5:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="{color}">{_esc(label)}</text>'
        f"</g>"
    )


def _datum_tag(x: float, y: float, label: str, color: str) -> str:
    return (
        f'<g class="datum">'
        f'<polygon points="{x-6:.1f},{y:.1f} {x+6:.1f},{y:.1f} {x:.1f},{y-9:.1f}" fill="{color}"/>'
        f'<line x1="{x:.1f}" y1="{y-9:.1f}" x2="{x:.1f}" y2="{y-22:.1f}" stroke="{color}" stroke-width="1.2"/>'
        f'<rect x="{x-9:.1f}" y="{y-40:.1f}" width="18" height="18" fill="#FFFFFF" stroke="{color}" stroke-width="1.3"/>'
        f'<text x="{x:.1f}" y="{y-27.5:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="{color}">{_esc(label)}</text>'
        f"</g>"
    )


def _dim_h(x1: float, x2: float, y: float, text: str, color: str, balloon_id: str | None = None) -> str:
    mid = (x1 + x2) / 2.0
    parts = [
        f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="0.95"/>',
        f'<polygon points="{x1:.1f},{y:.1f} {x1+6:.1f},{y-2.5:.1f} {x1+6:.1f},{y+2.5:.1f}" fill="{color}"/>',
        f'<polygon points="{x2:.1f},{y:.1f} {x2-6:.1f},{y-2.5:.1f} {x2-6:.1f},{y+2.5:.1f}" fill="{color}"/>',
        f'<text x="{mid:.1f}" y="{y-5:.1f}" text-anchor="middle" font-size="10.5" font-weight="600" fill="{color}">{_esc(text)}</text>',
    ]
    if balloon_id:
        parts.append(_balloon(mid + max(32.0, len(text) * 3.2), y - 10.0, balloon_id, color))
    return "".join(parts)


def _dim_v(x: float, y1: float, y2: float, text: str, color: str, balloon_id: str | None = None) -> str:
    mid = (y1 + y2) / 2.0
    parts = [
        f'<line x1="{x:.1f}" y1="{y1:.1f}" x2="{x:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="0.95"/>',
        f'<polygon points="{x:.1f},{y1:.1f} {x-2.5:.1f},{y1+6:.1f} {x+2.5:.1f},{y1+6:.1f}" fill="{color}"/>',
        f'<polygon points="{x:.1f},{y2:.1f} {x-2.5:.1f},{y2-6:.1f} {x+2.5:.1f},{y2-6:.1f}" fill="{color}"/>',
        f'<text x="{x-6:.1f}" y="{mid+3:.1f}" text-anchor="end" font-size="10.5" font-weight="600" fill="{color}">{_esc(text)}</text>',
    ]
    if balloon_id:
        parts.append(_balloon(x + 18.0, mid, balloon_id, color))
    return "".join(parts)


def _view_boxes(projection: str) -> dict[str, tuple[float, float, float, float]]:
    """Return (cx, cy, w, h) centers for front, top, and side/section views."""
    if projection == "third_angle":
        # ASME third-angle: Top above Front, Side to right of Front
        return {
            "top": (280.0, 175.0, 340.0, 210.0),
            "front": (280.0, 440.0, 340.0, 210.0),
            "side": (720.0, 440.0, 300.0, 210.0),
        }
    # GB/T & ISO first-angle: Front above Top, Left-Side to right of Front
    return {
        "front": (280.0, 175.0, 340.0, 210.0),
        "top": (280.0, 440.0, 340.0, 210.0),
        "side": (720.0, 175.0, 300.0, 210.0),
    }


def _render_plate_views(spec: PartSpec, dims: dict[str, DimensionCallout], boxes: dict, pal: dict[str, str]) -> str:
    p = spec.params
    L, W, T = p["length"], p["width"], p["thickness"]
    px, py = p["pitch_x"], p["pitch_y"]
    hd, cbd = p["hole_d"], p["cbore_d"]
    sw, sl = p["slot_w"], p["slot_l"]

    scale = min(230.0 / L, 130.0 / W)
    out_c, dim_c, ctr_c, hid_c = pal["outline_color"], pal["dim_color"], pal["center_color"], pal["hidden_color"]
    elems: list[str] = []

    # Top view
    tcx, tcy, _, _ = boxes["top"]
    rw, rh = L * scale, W * scale
    x0, y0 = tcx - rw / 2, tcy - rh / 2
    elems.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rw:.1f}" height="{rh:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    # Centerlines
    elems.append(f'<line x1="{x0-12:.1f}" y1="{tcy:.1f}" x2="{x0+rw+12:.1f}" y2="{tcy:.1f}" stroke="{ctr_c}" stroke-width="0.8" stroke-dasharray="10,3,2,3"/>')
    elems.append(f'<line x1="{tcx:.1f}" y1="{y0-12:.1f}" x2="{tcx:.1f}" y2="{y0+rh+12:.1f}" stroke="{ctr_c}" stroke-width="0.8" stroke-dasharray="10,3,2,3"/>')
    # Center slot
    sl_px, sw_px = sl * scale, sw * scale
    elems.append(f'<rect x="{tcx - sl_px/2:.1f}" y="{tcy - sw_px/2:.1f}" width="{sl_px:.1f}" height="{sw_px:.1f}" rx="{sw_px/2:.1f}" ry="{sw_px/2:.1f}" fill="none" stroke="{out_c}" stroke-width="1.6"/>')
    # 4 counterbore holes
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            hx = tcx + sx * px * scale
            hy = tcy + sy * py * scale
            elems.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{max(2.5, hd * scale / 2):.1f}" fill="none" stroke="{out_c}" stroke-width="1.5"/>')
            elems.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{max(4.5, cbd * scale / 2):.1f}" fill="none" stroke="{out_c}" stroke-width="1.1"/>')
            elems.append(f'<line x1="{hx-8:.1f}" y1="{hy:.1f}" x2="{hx+8:.1f}" y2="{hy:.1f}" stroke="{ctr_c}" stroke-width="0.7"/>')
            elems.append(f'<line x1="{hx:.1f}" y1="{hy-8:.1f}" x2="{hx:.1f}" y2="{hy+8:.1f}" stroke="{ctr_c}" stroke-width="0.7"/>')

    # Dimensions on Top view
    if "D02" in dims:
        elems.append(_dim_v(x0 - 24, y0, y0 + rh, dims["D02"].display_text, dim_c, dims["D02"].balloon_id))
    if "D04" in dims:
        elems.append(_dim_h(tcx - px * scale / 2, tcx + px * scale / 2, y0 - 18, dims["D04"].display_text, dim_c, dims["D04"].balloon_id))
    if "D05" in dims:
        elems.append(_dim_v(x0 + rw + 68, tcy - py * scale / 2, tcy + py * scale / 2, dims["D05"].display_text, dim_c, dims["D05"].balloon_id))
    if "D06" in dims:
        elems.append(f'<text x="{x0:.1f}" y="{y0 + rh + 24:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D06"].balloon_id}] {_esc(dims["D06"].display_text)} {_esc(dims["D06"].gdt_frame)}</text>')
    if "D07" in dims:
        elems.append(f'<text x="{x0:.1f}" y="{y0 + rh + 40:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D07"].balloon_id}] {_esc(dims["D07"].display_text)} {_esc(dims["D07"].gdt_frame)}</text>')

    # Front view
    fcx, fcy, _, _ = boxes["front"]
    ft_px = max(24.0, T * scale * 1.4)
    fx0, fy0 = fcx - rw / 2, fcy - ft_px / 2
    elems.append(f'<rect x="{fx0:.1f}" y="{fy0:.1f}" width="{rw:.1f}" height="{ft_px:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    # Hidden lines for holes + slot
    for sx in (-0.5, 0.5):
        hx = fcx + sx * px * scale
        elems.append(f'<line x1="{hx - hd*scale/2:.1f}" y1="{fy0:.1f}" x2="{hx - hd*scale/2:.1f}" y2="{fy0+ft_px:.1f}" stroke="{hid_c}" stroke-width="1.0" stroke-dasharray="4,3"/>')
        elems.append(f'<line x1="{hx + hd*scale/2:.1f}" y1="{fy0:.1f}" x2="{hx + hd*scale/2:.1f}" y2="{fy0+ft_px:.1f}" stroke="{hid_c}" stroke-width="1.0" stroke-dasharray="4,3"/>')
    elems.append(_datum_tag(fcx - rw / 4, fy0 + ft_px + 42, "A", out_c))
    if "D01" in dims:
        elems.append(_dim_h(fx0, fx0 + rw, fy0 - 18, dims["D01"].display_text, dim_c, dims["D01"].balloon_id))

    # Side view
    scx, scy, _, _ = boxes["side"]
    sw_v = W * scale
    sx0, sy0 = scx - sw_v / 2, scy - ft_px / 2
    elems.append(f'<rect x="{sx0:.1f}" y="{sy0:.1f}" width="{sw_v:.1f}" height="{ft_px:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    if "D03" in dims:
        elems.append(_dim_v(sx0 - 18, sy0, sy0 + ft_px, dims["D03"].display_text, dim_c, dims["D03"].balloon_id))
    return "".join(elems)


def _render_flange_views(spec: PartSpec, dims: dict[str, DimensionCallout], boxes: dict, pal: dict[str, str]) -> str:
    p = spec.params
    bd, boss_d, bore_d, pcd = p["base_d"], p["boss_d"], p["bore_d"], p["pcd"]
    bh, th = p["base_h"], p["total_h"]
    nb = int(p["n_bolts"])
    bolt_d = p["bolt_d"]

    scale = min(170.0 / bd, 150.0 / max(bd, th * 2.5))
    out_c, dim_c, ctr_c, hatch_c = pal["outline_color"], pal["dim_color"], pal["center_color"], pal["hatch_color"]
    elems: list[str] = []

    # Front circular view
    fcx, fcy, _, _ = boxes["front"]
    r_base, r_boss, r_bore, r_pcd = bd * scale / 2, boss_d * scale / 2, bore_d * scale / 2, pcd * scale / 2
    elems.append(f'<circle cx="{fcx:.1f}" cy="{fcy:.1f}" r="{r_base:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    elems.append(f'<circle cx="{fcx:.1f}" cy="{fcy:.1f}" r="{r_boss:.1f}" fill="none" stroke="{out_c}" stroke-width="1.7"/>')
    elems.append(f'<circle cx="{fcx:.1f}" cy="{fcy:.1f}" r="{r_bore:.1f}" fill="none" stroke="{out_c}" stroke-width="1.7"/>')
    elems.append(f'<circle cx="{fcx:.1f}" cy="{fcy:.1f}" r="{r_pcd:.1f}" fill="none" stroke="{ctr_c}" stroke-width="0.9" stroke-dasharray="9,3,2,3"/>')
    elems.append(f'<line x1="{fcx-r_base-14:.1f}" y1="{fcy:.1f}" x2="{fcx+r_base+14:.1f}" y2="{fcy:.1f}" stroke="{ctr_c}" stroke-width="0.8" stroke-dasharray="10,3,2,3"/>')
    elems.append(f'<line x1="{fcx:.1f}" y1="{fcy-r_base-14:.1f}" x2="{fcx:.1f}" y2="{fcy+r_base+14:.1f}" stroke="{ctr_c}" stroke-width="0.8" stroke-dasharray="10,3,2,3"/>')
    for i in range(nb):
        ang = 2.0 * math.pi * i / nb + math.pi / 4.0
        hx = fcx + r_pcd * math.cos(ang)
        hy = fcy + r_pcd * math.sin(ang)
        elems.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{max(3.0, bolt_d * scale / 2):.1f}" fill="none" stroke="{out_c}" stroke-width="1.4"/>')

    if "D01" in dims:
        elems.append(_dim_h(fcx - r_base, fcx + r_base, fcy - r_base - 18, dims["D01"].display_text, dim_c, dims["D01"].balloon_id))
    if "D04" in dims:
        elems.append(f'<text x="{fcx + r_base + 14:.1f}" y="{fcy - 22:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D04"].balloon_id}] {_esc(dims["D04"].display_text)} {_esc(dims["D04"].gdt_frame)}</text>')
    if "D06" in dims:
        elems.append(f'<text x="{fcx + r_base + 14:.1f}" y="{fcy + 2:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D06"].balloon_id}] {_esc(dims["D06"].display_text)}</text>')
    if "D07" in dims:
        elems.append(f'<text x="{fcx + r_base + 14:.1f}" y="{fcy + 24:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D07"].balloon_id}] {_esc(dims["D07"].display_text)} {_esc(dims["D07"].gdt_frame)}</text>')

    # Full Section A-A in Side view slot
    scx, scy, _, _ = boxes["side"]
    h_scale = min(130.0 / th, scale * 1.6)
    bh_px, th_px = bh * h_scale, th * h_scale
    y_bot = scy + th_px / 2
    y_top = y_bot - th_px
    y_step = y_bot - bh_px

    # Left & right hatched cross-sections around center bore
    for sign in (-1, 1):
        x_in = scx + sign * r_bore
        x_boss = scx + sign * r_boss
        x_out = scx + sign * r_base
        pts = f"{x_in:.1f},{y_bot:.1f} {x_out:.1f},{y_bot:.1f} {x_out:.1f},{y_step:.1f} {x_boss:.1f},{y_step:.1f} {x_boss:.1f},{y_top:.1f} {x_in:.1f},{y_top:.1f}"
        elems.append(f'<polygon points="{pts}" fill="url(#hatch45)" stroke="{out_c}" stroke-width="1.9"/>')
    elems.append(f'<line x1="{scx:.1f}" y1="{y_top-14:.1f}" x2="{scx:.1f}" y2="{y_bot+14:.1f}" stroke="{ctr_c}" stroke-width="0.9" stroke-dasharray="10,3,2,3"/>')
    elems.append(_datum_tag(scx - r_base * 0.6, y_bot + 42, "A", out_c))
    elems.append(_datum_tag(scx, y_top - 4, "B", out_c))
    elems.append(f'<text x="{scx:.1f}" y="{y_top - 26:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="{out_c}">SECTION A-A</text>')

    if "D02" in dims:
        elems.append(_dim_v(scx + r_base + 54, y_step, y_bot, dims["D02"].display_text, dim_c, dims["D02"].balloon_id))
    if "D03" in dims:
        elems.append(_dim_v(scx - r_base - 18, y_top, y_bot, dims["D03"].display_text, dim_c, dims["D03"].balloon_id))
    if "D05" in dims:
        elems.append(_dim_h(scx - r_bore, scx + r_bore, y_bot + 18, dims["D05"].display_text, dim_c, dims["D05"].balloon_id))
    return "".join(elems)


def _render_bracket_views(spec: PartSpec, dims: dict[str, DimensionCallout], boxes: dict, pal: dict[str, str]) -> str:
    p = spec.params
    bl, bw, uh, wt = p["base_l"], p["base_w"], p["upright_h"], p["wall_t"]
    scale = min(210.0 / bl, 130.0 / uh, 120.0 / bw)
    out_c, dim_c, ctr_c = pal["outline_color"], pal["dim_color"], pal["center_color"]
    elems: list[str] = []

    # Front L-profile + gusset rib
    fcx, fcy, _, _ = boxes["front"]
    l_px, h_px, t_px = bl * scale, uh * scale, wt * scale
    x0, y_bot = fcx - l_px / 2, fcy + h_px / 2
    y_top = y_bot - h_px
    pts = f"{x0:.1f},{y_bot:.1f} {x0+l_px:.1f},{y_bot:.1f} {x0+l_px:.1f},{y_bot-t_px:.1f} {x0+t_px:.1f},{y_bot-t_px:.1f} {x0+t_px:.1f},{y_top:.1f} {x0:.1f},{y_top:.1f}"
    elems.append(f'<polygon points="{pts}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    # Gusset rib diagonal
    elems.append(f'<line x1="{x0+t_px:.1f}" y1="{y_top+10:.1f}" x2="{x0+l_px-10:.1f}" y2="{y_bot-t_px:.1f}" stroke="{out_c}" stroke-width="1.6"/>')
    elems.append(_datum_tag(x0 + l_px * 0.65, y_bot + 42, "A", out_c))
    if "D01" in dims:
        elems.append(_dim_h(x0, x0 + l_px, y_bot + 18, dims["D01"].display_text, dim_c, dims["D01"].balloon_id))
    if "D03" in dims:
        elems.append(_dim_v(x0 - 18, y_top, y_bot, dims["D03"].display_text, dim_c, dims["D03"].balloon_id))
    if "D04" in dims:
        elems.append(f'<text x="{x0 + t_px + 8:.1f}" y="{y_top + 14:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D04"].balloon_id}] {_esc(dims["D04"].display_text)}</text>')
    if "D06" in dims:
        elems.append(f'<text x="{x0 + t_px + 22:.1f}" y="{y_bot - t_px - 10:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D06"].balloon_id}] {_esc(dims["D06"].display_text)}</text>')

    # Top view
    tcx, tcy, _, _ = boxes["top"]
    w_px = bw * scale
    tx0, ty0 = tcx - l_px / 2, tcy - w_px / 2
    elems.append(f'<rect x="{tx0:.1f}" y="{ty0:.1f}" width="{l_px:.1f}" height="{w_px:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    elems.append(f'<line x1="{tx0+t_px:.1f}" y1="{ty0:.1f}" x2="{tx0+t_px:.1f}" y2="{ty0+w_px:.1f}" stroke="{out_c}" stroke-width="1.5"/>')
    # Rib strip
    rt_px = max(6.0, p["rib_t"] * scale)
    elems.append(f'<rect x="{tx0+t_px:.1f}" y="{tcy-rt_px/2:.1f}" width="{l_px-t_px-10:.1f}" height="{rt_px:.1f}" fill="none" stroke="{out_c}" stroke-width="1.3"/>')
    for sy in (-0.28, 0.28):
        elems.append(f'<circle cx="{tx0+l_px*0.68:.1f}" cy="{tcy+sy*w_px:.1f}" r="{max(3.5, p["base_hole_d"]*scale/2):.1f}" fill="none" stroke="{out_c}" stroke-width="1.4"/>')
    if "D02" in dims:
        elems.append(_dim_v(tx0 - 18, ty0, ty0 + w_px, dims["D02"].display_text, dim_c, dims["D02"].balloon_id))
    if "D05" in dims:
        elems.append(f'<text x="{tx0:.1f}" y="{ty0 + w_px + 20:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D05"].balloon_id}] {_esc(dims["D05"].display_text)}</text>')
    if "D07" in dims:
        elems.append(f'<text x="{tx0:.1f}" y="{ty0 + w_px + 36:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D07"].balloon_id}] {_esc(dims["D07"].display_text)}</text>')

    # Side view (YZ upright face)
    scx, scy, _, _ = boxes["side"]
    sx0, sy0 = scx - w_px / 2, scy - h_px / 2
    elems.append(f'<rect x="{sx0:.1f}" y="{sy0:.1f}" width="{w_px:.1f}" height="{h_px:.1f}" fill="none" stroke="{out_c}" stroke-width="2.0"/>')
    for sx in (-0.28, 0.28):
        elems.append(f'<circle cx="{scx+sx*w_px:.1f}" cy="{sy0+h_px*0.38:.1f}" r="{max(3.5, p["side_hole_d"]*scale/2):.1f}" fill="none" stroke="{out_c}" stroke-width="1.4"/>')
    elems.append(f'<line x1="{scx:.1f}" y1="{sy0-10:.1f}" x2="{scx:.1f}" y2="{sy0+h_px+10:.1f}" stroke="{ctr_c}" stroke-width="0.8" stroke-dasharray="10,3,2,3"/>')
    if "D08" in dims:
        elems.append(f'<text x="{sx0:.1f}" y="{sy0 + h_px + 22:.1f}" font-size="10" font-weight="600" fill="{dim_c}">[{dims["D08"].balloon_id}] {_esc(dims["D08"].display_text)} {_esc(dims["D08"].gdt_frame)}</text>')
    return "".join(elems)


def render_drawing_svg(
    spec: PartSpec,
    visible_dimensions: list[DimensionCallout],
    visible_notes: list[str],
    palette: dict[str, str],
    *,
    language: str = "zh",
) -> str:
    """Render a complete, deterministic, multi-view 2D engineering drawing SVG."""
    W_SVG, H_SVG = 1040, 680
    rev = spec.revision
    boxes = _view_boxes(rev.projection)
    dim_map = {d.dim_id: d for d in visible_dimensions}

    if spec.part_family == "mounting_plate":
        views_svg = _render_plate_views(spec, dim_map, boxes, palette)
    elif spec.part_family == "bossed_flange":
        views_svg = _render_flange_views(spec, dim_map, boxes, palette)
    else:
        views_svg = _render_bracket_views(spec, dim_map, boxes, palette)

    # Technical notes block (bottom-right above title block)
    notes_header = "技术要求 / GENERAL NOTES:" if language == "zh" else "GENERAL NOTES:"
    note_lines = [f'<text x="580" y="385" font-size="11" font-weight="700" fill="{palette["outline_color"]}">{_esc(notes_header)}</text>']
    for i, note in enumerate(visible_notes, start=1):
        note_lines.append(
            f'<text x="580" y="{403 + (i - 1) * 16}" font-size="10" fill="{palette["outline_color"]}">{i}. {_esc(note)}</text>'
        )

    # Dimension summary table in SVG (compact, deterministic, matches visible_dimensions)
    proj_lbl = (
        ("第一角投影 (1st Angle)" if rev.projection == "first_angle" else "第三角投影 (3rd Angle)")
        if language == "zh"
        else ("1ST ANGLE PROJ" if rev.projection == "first_angle" else "3RD ANGLE PROJ")
    )
    std_lbl = f"{rev.standard.upper()} | {rev.general_tol_standard.upper()} | UNIT: {rev.unit}"
    title_block = (
        f'<g class="title-block">'
        f'<rect x="570" y="530" width="450" height="130" fill="#FFFFFF" stroke="{palette["outline_color"]}" stroke-width="1.8"/>'
        f'<line x1="570" y1="564" x2="1020" y2="564" stroke="{palette["outline_color"]}" stroke-width="1.0"/>'
        f'<line x1="570" y1="598" x2="1020" y2="598" stroke="{palette["outline_color"]}" stroke-width="1.0"/>'
        f'<line x1="570" y1="630" x2="1020" y2="630" stroke="{palette["outline_color"]}" stroke-width="1.0"/>'
        f'<line x1="795" y1="564" x2="795" y2="660" stroke="{palette["outline_color"]}" stroke-width="1.0"/>'
        f'<text x="582" y="552" font-size="13" font-weight="700" fill="{palette["outline_color"]}">PART: {_esc(spec.part_id)} ({_esc(spec.part_family)})</text>'
        f'<text x="1008" y="552" text-anchor="end" font-size="12" font-weight="700" fill="{palette["dim_color"]}">{_esc(rev.revision)}</text>'
        f'<text x="582" y="585" font-size="10.5" fill="{palette["outline_color"]}">MAT: {_esc(rev.material)}</text>'
        f'<text x="807" y="585" font-size="10.5" fill="{palette["outline_color"]}">{_esc(proj_lbl)}</text>'
        f'<text x="582" y="618" font-size="10" fill="{palette["outline_color"]}">STD: {_esc(std_lbl)}</text>'
        f'<text x="807" y="618" font-size="10" fill="{palette["outline_color"]}">SCALE 1:1 · SYNTHETIC</text>'
        f'<text x="582" y="649" font-size="9.5" fill="#6B7280">DatumEnv Synthetic Drawing — Evaluation &amp; Training Only</text>'
        f"</g>"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W_SVG}" height="{H_SVG}" viewBox="0 0 {W_SVG} {H_SVG}" '
        f'style="font-family:{_esc(palette["font_family"])};background:{_esc(palette["bg"])}">'
        f'<defs>'
        f'<pattern id="hatch45" width="8" height="8" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">'
        f'<line x1="0" y1="0" x2="0" y2="8" stroke="{palette["hatch_color"]}" stroke-width="1.0"/>'
        f'</pattern>'
        f'</defs>'
        f'<rect x="14" y="14" width="{W_SVG-28}" height="{H_SVG-28}" fill="none" stroke="{palette["outline_color"]}" stroke-width="2.2"/>'
        f'<rect x="20" y="20" width="{W_SVG-40}" height="{H_SVG-40}" fill="none" stroke="{palette["outline_color"]}" stroke-width="0.9"/>'
        f'{views_svg}'
        f'{"".join(note_lines)}'
        f'{title_block}'
        f'</svg>'
    )
