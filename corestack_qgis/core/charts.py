"""Zero-dependency pure-Python Base64 PNG micro-chart & HTML visual strip generators.

Qt's QTextBrowser / QTextDocument ignores inline <svg> tags, whereas inline Base64 PNG
images (<img src="data:image/png;base64,...">) and HTML table bar strips render reliably
across Qt5 (QGIS 3.28+), Qt6 (QGIS 4.x), and standalone exported HTML reports.
"""

from __future__ import annotations

import base64
import html as html_lib
import math
import struct
import zlib
from typing import Dict, List, Optional, Sequence, Tuple


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = (hex_color or "#2a9d8f").lstrip("#").strip()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (42, 157, 143, alpha)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)
    except ValueError:
        return (42, 157, 143, alpha)


def _encode_rgba_png(width: int, height: int, pixels: bytearray) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        start = y * stride
        raw.extend(pixels[start : start + stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def _set_px(buf: bytearray, w: int, h: int, x: int, y: int, rgba: Tuple[int, int, int, int]) -> None:
    if 0 <= x < w and 0 <= y < h:
        idx = (y * w + x) * 4
        buf[idx : idx + 4] = bytes(rgba)


def _fill_rect(
    buf: bytearray,
    w: int,
    h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgba: Tuple[int, int, int, int],
) -> None:
    xa, xb = max(0, min(x0, x1)), min(w - 1, max(x0, x1))
    ya, yb = max(0, min(y0, y1)), min(h - 1, max(y0, y1))
    row_bytes = bytes(rgba) * max(0, xb - xa + 1)
    if not row_bytes:
        return
    for y in range(ya, yb + 1):
        start = (y * w + xa) * 4
        buf[start : start + len(row_bytes)] = row_bytes


def _draw_line(
    buf: bytearray,
    w: int,
    h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgba: Tuple[int, int, int, int],
    thickness: int = 2,
) -> None:
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    steps = max(dx, dy, 1)
    half = max(0, thickness // 2)
    for i in range(steps + 1):
        t = i / float(steps)
        cx = int(round(x0 + (x1 - x0) * t))
        cy = int(round(y0 + (y1 - y0) * t))
        for oy in range(-half, half + 1):
            for ox in range(-half, half + 1):
                _set_px(buf, w, h, cx + ox, cy + oy, rgba)


def render_bar_trend_png_base64(
    values: Sequence[float],
    *,
    width: int = 280,
    height: int = 72,
    pos_color: str = "#2a9d8f",
    neg_color: str = "#d94848",
    bg_color: str = "#f8fafc",
) -> str:
    """Render a signed or positive multi-year bar chart as a Base64 PNG string."""
    vals = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v)]
    if not vals:
        return ""
    buf = bytearray(bytes(_hex_to_rgba(bg_color)) * (width * height))
    axis_rgba = _hex_to_rgba("#94a3b8")
    grid_rgba = _hex_to_rgba("#e2e8f0")
    pos_rgba = _hex_to_rgba(pos_color)
    neg_rgba = _hex_to_rgba(neg_color)

    pad_x, pad_y = 10, 8
    plot_w = max(10, width - 2 * pad_x)
    plot_h = max(10, height - 2 * pad_y)

    vmin = min(0.0, min(vals))
    vmax = max(0.0, max(vals))
    if vmax == vmin:
        vmax = vmin + 1.0
    span = vmax - vmin

    def _y_for(v: float) -> int:
        return int(round(pad_y + (vmax - v) / span * plot_h))

    zero_y = _y_for(0.0)
    _fill_rect(buf, width, height, pad_x, pad_y, width - pad_x, pad_y, grid_rgba)
    _fill_rect(buf, width, height, pad_x, height - pad_y, width - pad_x, height - pad_y, grid_rgba)
    _fill_rect(buf, width, height, pad_x, zero_y, width - pad_x, zero_y, axis_rgba)

    n = len(vals)
    slot = plot_w / float(n)
    bar_w = max(3, int(slot * 0.68))
    for i, v in enumerate(vals):
        cx = pad_x + int((i + 0.5) * slot)
        x0 = cx - bar_w // 2
        x1 = x0 + bar_w
        vy = _y_for(v)
        color = pos_rgba if v >= 0 else neg_rgba
        _fill_rect(buf, width, height, x0, min(zero_y, vy), x1, max(zero_y, vy), color)

    png_bytes = _encode_rgba_png(width, height, buf)
    return base64.b64encode(png_bytes).decode("ascii")


def render_sparkline_png_base64(
    values: Sequence[float],
    *,
    width: int = 280,
    height: int = 64,
    line_color: str = "#0284c7",
    zero_line: bool = True,
    bg_color: str = "#f8fafc",
) -> str:
    """Render a continuous trend sparkline (e.g., fortnightly water balance or NDVI) as Base64 PNG."""
    vals = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v)]
    if len(vals) < 2:
        return ""
    buf = bytearray(bytes(_hex_to_rgba(bg_color)) * (width * height))
    axis_rgba = _hex_to_rgba("#cbd5e1")
    line_rgba = _hex_to_rgba(line_color)
    dot_rgba = _hex_to_rgba("#0f4c5c")

    pad_x, pad_y = 8, 8
    plot_w = max(10, width - 2 * pad_x)
    plot_h = max(10, height - 2 * pad_y)
    vmin, vmax = min(vals), max(vals)
    if zero_line:
        vmin = min(0.0, vmin)
        vmax = max(0.0, vmax)
    if vmax == vmin:
        vmax = vmin + 1.0
    span = vmax - vmin

    def _pt(i: int, v: float) -> Tuple[int, int]:
        x = int(round(pad_x + (i / float(len(vals) - 1)) * plot_w))
        y = int(round(pad_y + (vmax - v) / span * plot_h))
        return (x, y)

    if zero_line:
        zy = int(round(pad_y + (vmax - 0.0) / span * plot_h))
        _fill_rect(buf, width, height, pad_x, zy, width - pad_x, zy, axis_rgba)

    pts = [_pt(i, v) for i, v in enumerate(vals)]
    for i in range(len(pts) - 1):
        _draw_line(buf, width, height, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], line_rgba, thickness=2)
    if len(pts) <= 16:
        for px, py in pts:
            _fill_rect(buf, width, height, px - 2, py - 2, px + 2, py + 2, dot_rgba)

    png_bytes = _encode_rgba_png(width, height, buf)
    return base64.b64encode(png_bytes).decode("ascii")


def render_histogram_png_base64(
    values: Sequence[float],
    *,
    bins: int = 12,
    width: int = 300,
    height: int = 76,
    bar_color: str = "#0f766e",
    bg_color: str = "#f8fafc",
) -> str:
    """Render a clean distribution histogram for numeric vector indicators as Base64 PNG."""
    vals = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v)]
    if not vals:
        return ""
    lo, hi = min(vals), max(vals)
    nbins = max(4, min(24, int(bins)))
    counts = [0] * nbins
    if hi == lo:
        counts[nbins // 2] = len(vals)
    else:
        span = hi - lo
        for v in vals:
            idx = int((v - lo) / span * nbins)
            if idx >= nbins:
                idx = nbins - 1
            counts[idx] += 1
    return render_bar_trend_png_base64(
        [float(c) for c in counts],
        width=width,
        height=height,
        pos_color=bar_color,
        neg_color=bar_color,
        bg_color=bg_color,
    )


def html_chart_img(b64_png: str, caption: str = "", alt: str = "Trend chart") -> str:
    if not b64_png:
        return ""
    cap = f"<div style='font-size:10px;color:#64748b;margin-top:2px;'>{html_lib.escape(caption)}</div>" if caption else ""
    return (
        "<div style='margin:4px 0 6px 0;'>"
        f"<img src='data:image/png;base64,{b64_png}' alt='{html_lib.escape(alt)}' "
        "style='border:1px solid #e2e8f0;border-radius:4px;max-width:100%;'/>"
        f"{cap}</div>"
    )


def html_horizontal_bars(
    rows: Sequence[Tuple[str, float, float, str]],
    unit: str = "%",
) -> str:
    """Render clean Qt-safe HTML/CSS horizontal bar rows: (label, display_val, pct_0_100, hex_color)."""
    if not rows:
        return ""
    out = ["<table style='width:100%;border-collapse:collapse;font-size:11px;margin:4px 0;'>"]
    for label, val, pct, color in rows:
        clamped = max(0.0, min(100.0, float(pct)))
        bar_w = int(round(clamped))
        out.append(
            "<tr>"
            f"<td style='padding:2px 4px;width:44%;'>{html_lib.escape(label)}</td>"
            "<td style='padding:2px 4px;width:36%;'>"
            "<table style='width:100%;border-collapse:collapse;background:#e2e8f0;height:9px;'><tr>"
            f"<td style='width:{bar_w}%;background:{html_lib.escape(color)};'></td>"
            f"<td style='width:{100 - bar_w}%;'></td>"
            "</tr></table></td>"
            f"<td style='padding:2px 4px;width:20%;text-align:right;font-weight:600;'>"
            f"{val:.1f}{html_lib.escape(unit)}</td>"
            "</tr>"
        )
    out.append("</table>")
    return "".join(out)


def html_drought_timeline(year_statuses: Sequence[Tuple[str, str]]) -> str:
    """Render a color-coded drought severity timeline strip across years."""
    palette: Dict[str, Tuple[str, str]] = {
        "severe": ("#dc2626", "#ffffff"),
        "moderate": ("#f97316", "#ffffff"),
        "mild": ("#facc15", "#1e293b"),
        "none": ("#22c55e", "#ffffff"),
        "no drought": ("#22c55e", "#ffffff"),
        "normal": ("#22c55e", "#ffffff"),
    }
    if not year_statuses:
        return ""
    cells = []
    for yr, status in year_statuses:
        key = str(status or "none").strip().lower()
        bg, fg = "#cbd5e1", "#1e293b"
        for k, pair in palette.items():
            if k in key:
                bg, fg = pair
                break
        short_lbl = str(status or "Normal").strip()[:8]
        cells.append(
            f"<td style='padding:3px 5px;text-align:center;background:{bg};color:{fg};"
            f"border:1px solid #ffffff;font-size:10px;border-radius:3px;'>"
            f"<b>{html_lib.escape(str(yr))}</b><br/>{html_lib.escape(short_lbl)}</td>"
        )
    return f"<table style='border-collapse:collapse;margin:4px 0;'><tr>{''.join(cells)}</tr></table>"
