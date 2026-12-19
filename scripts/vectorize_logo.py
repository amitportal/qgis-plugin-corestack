#!/usr/bin/env python3
"""Vectorize CoRE Stack's 718x716 master logo PNG into pure-<path> SVGs + compressed crisp PNG icons.

Uses pure Python stdlib + numpy only:
  1. Decodes PNG RGBA scanlines (all filter modes 0..4).
  2. Flood-fills exterior warm-cream background connected to image borders so interior
     clouds & river-bed cream inside the teal medallions are 100% preserved.
  3. Quantizes foreground into clean CoRE Stack brand color layers (with morphological
     speckle cleanup) and traces closed subpixel contours via Marching Squares.
  4. Simplifies with Ramer-Douglas-Peucker + fits smooth Cubic Bezier SVG paths ('C')
     using fill-rule='evenodd' to preserve holes cleanly.
  5. Generates:
     - assets/brand/corestack_logo.svg          (transparent background pure vector)
     - assets/brand/corestack_logo_badge.svg    (rounded warm cream badge pure vector)
     - assets/brand/corestack_logo_256.png      (256x256 compressed transparent PNG)
     - corestack_qgis/icons/icon.svg            (copy of corestack_logo.svg)
     - corestack_qgis/icons/icon.png            (128x128 compressed crisp PNG < 25 KB)
     - corestack_qgis/icons/inspector_icon.png  (128x128 CoRE Stack + Inspector badge PNG)
"""

from __future__ import annotations

import math
import struct
import zlib
from collections import deque
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MASTER_PNG = ROOT / "assets" / "brand" / "corestack_logo_master_718.png"
BRAND_DIR = ROOT / "assets" / "brand"
ICONS_DIR = ROOT / "corestack_qgis" / "icons"


# ---------------------------------------------------------------------------
# PNG Decoder & Optimized Paeth-Filtered Encoder (pure stdlib + numpy)
# ---------------------------------------------------------------------------

def read_png_rgba(path: Path) -> np.ndarray:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"Not a PNG file: {path}")
    pos = 8
    w = h = col_t = 0
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h, bd, col_t, _, _, _ = struct.unpack(">IIBBBBB", chunk)
            if bd != 8 or col_t not in (2, 6):
                raise ValueError(f"Unsupported PNG bitdepth={bd}, colortype={col_t}")
        elif tag == b"IDAT":
            idat.extend(chunk)
    raw = zlib.decompress(bytes(idat))
    bpp = 4 if col_t == 6 else 3
    stride = w * bpp
    arr = np.zeros((h, stride), dtype=np.uint8)
    idx = 0
    for y in range(h):
        flt = raw[idx]
        row = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=idx + 1).copy()
        idx += 1 + stride
        if flt == 1:
            for i in range(bpp, stride):
                row[i] = (int(row[i]) + int(row[i - bpp])) & 255
        elif flt == 2 and y > 0:
            row = ((row.astype(np.int32) + arr[y - 1].astype(np.int32)) & 255).astype(np.uint8)
        elif flt == 3:
            prev = arr[y - 1] if y > 0 else np.zeros(stride, dtype=np.uint8)
            for i in range(stride):
                a = int(row[i - bpp]) if i >= bpp else 0
                b = int(prev[i])
                row[i] = (int(row[i]) + ((a + b) >> 1)) & 255
        elif flt == 4:
            prev = arr[y - 1] if y > 0 else np.zeros(stride, dtype=np.uint8)
            for i in range(stride):
                a = int(row[i - bpp]) if i >= bpp else 0
                b = int(prev[i])
                c = int(prev[i - bpp]) if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (int(row[i]) + pr) & 255
        arr[y] = row
    if bpp == 4:
        return arr.reshape((h, w, 4))
    rgb = arr.reshape((h, w, 3))
    alpha = np.full((h, w, 1), 255, dtype=np.uint8)
    return np.concatenate([rgb, alpha], axis=2)


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def write_png_rgba(path: Path, img: np.ndarray) -> None:
    """Write an RGBA uint8 numpy array using Sub-filtered scanlines + zlib level 9."""
    h, w, _ = img.shape
    raw = bytearray()
    # Compare filter 0 (None) vs filter 1 (Sub) per row for tightest compression
    for y in range(h):
        row = img[y].reshape(-1)
        sub = row.copy()
        sub[4:] = ((row[4:].astype(np.int16) - row[:-4].astype(np.int16)) & 255).astype(np.uint8)
        raw.append(1)
        raw.extend(sub.tobytes())
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


# ---------------------------------------------------------------------------
# Exterior Background Removal & Area-Averaged Downsampling
# ---------------------------------------------------------------------------

def compute_exterior_bg_mask(img: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Flood-fill warm-cream background connected to image borders, preserving interior clouds/river."""
    h, w, _ = img.shape
    bg_rgb = np.median(
        np.vstack([img[0, :, :3], img[-1, :, :3], img[:, 0, :3], img[:, -1, :3]]),
        axis=0,
    ).astype(np.float32)

    rgb = img[:, :, :3].astype(np.float32)
    dist = np.sqrt(np.sum((rgb - bg_rgb) ** 2, axis=2))
    # Candidate background: within distance 42 of corner cream color
    cand = dist < 42.0

    exterior = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if cand[0, x]:
            exterior[0, x] = True
            q.append((0, x))
        if cand[h - 1, x] and not exterior[h - 1, x]:
            exterior[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if cand[y, 0] and not exterior[y, 0]:
            exterior[y, 0] = True
            q.append((y, 0))
        if cand[y, w - 1] and not exterior[y, w - 1]:
            exterior[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not exterior[ny, nx] and cand[ny, nx]:
                exterior[ny, nx] = True
                q.append((ny, nx))

    return exterior, bg_rgb


def make_transparent_master(img: np.ndarray, exterior: np.ndarray, bg_rgb: np.ndarray) -> np.ndarray:
    """Apply smooth anti-aliased alpha along exterior edge while keeping interior opaque."""
    out = img.copy()
    h, w, _ = out.shape
    rgb = img[:, :, :3].astype(np.float32)
    dist = np.sqrt(np.sum((rgb - bg_rgb) ** 2, axis=2))

    # Dilate exterior by 2 pixels to feather anti-aliased cream halo on outside of teal strokes
    ext_d1 = exterior.copy()
    ext_d1[1:, :] |= exterior[:-1, :]
    ext_d1[:-1, :] |= exterior[1:, :]
    ext_d1[:, 1:] |= exterior[:, :-1]
    ext_d1[:, :-1] |= exterior[:, 1:]

    ext_d2 = ext_d1.copy()
    ext_d2[1:, :] |= ext_d1[:-1, :]
    ext_d2[:-1, :] |= ext_d1[1:, :]
    ext_d2[:, 1:] |= ext_d1[:, :-1]
    ext_d2[:, :-1] |= ext_d1[:, 1:]

    edge_band = ext_d2 & (~exterior)
    alpha = np.full((h, w), 255, dtype=np.uint8)
    alpha[exterior] = 0
    # Smoothly map color distance in edge band [20..95] -> alpha [0..255]
    edge_alpha = np.clip((dist[edge_band] - 18.0) / 72.0 * 255.0, 0, 255).astype(np.uint8)
    alpha[edge_band] = edge_alpha
    # De-fringe faint cream tint on semi-transparent exterior fringe pixels
    fringe = edge_band & (alpha < 220) & (alpha > 0)
    a_f = (alpha[fringe].astype(np.float32) / 255.0)[:, None]
    defringed = np.clip((rgb[fringe] - (1.0 - a_f) * bg_rgb) / np.maximum(a_f, 0.25), 0, 255)
    out[fringe, :3] = defringed.astype(np.uint8)
    out[:, :, 3] = alpha
    out[exterior, :3] = 0
    return out


def crop_to_content_square(img: np.ndarray, pad_ratio: float = 0.04) -> np.ndarray:
    """Tightly crop transparent RGBA image to content bbox with balanced square padding."""
    ys, xs = np.where(img[:, :, 3] > 24)
    if len(ys) == 0:
        return img
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    cw, ch = x1 - x0, y1 - y0
    side = int(math.ceil(max(cw, ch) * (1.0 + 2.0 * pad_ratio)))
    canvas = np.zeros((side, side, 4), dtype=np.uint8)
    oy = (side - ch) // 2
    ox = (side - cw) // 2
    canvas[oy : oy + ch, ox : ox + cw] = img[y0:y1, x0:x1]
    return canvas


def downsample_area_rgba(img: np.ndarray, size: int) -> np.ndarray:
    """High-quality premultiplied-alpha area-averaged downsampling to (size x size)."""
    h, w, _ = img.shape
    a = img[:, :, 3:4].astype(np.float32) / 255.0
    premul = np.concatenate([img[:, :, :3].astype(np.float32) * a, a], axis=2)

    out = np.zeros((size, size, 4), dtype=np.uint8)
    y_edges = np.linspace(0, h, size + 1)
    x_edges = np.linspace(0, w, size + 1)
    for dy in range(size):
        ya = int(math.floor(y_edges[dy]))
        yb = max(ya + 1, int(math.ceil(y_edges[dy + 1])))
        strip = premul[ya:yb]
        for dx in range(size):
            xa = int(math.floor(x_edges[dx]))
            xb = max(xa + 1, int(math.ceil(x_edges[dx + 1])))
            patch = strip[:, xa:xb]
            mean_v = patch.mean(axis=(0, 1))
            oa = float(mean_v[3])
            if oa > 1e-4:
                rgb = np.clip(mean_v[:3] / oa, 0.0, 255.0)
                out[dy, dx, :3] = np.round(rgb).astype(np.uint8)
                out[dy, dx, 3] = int(round(min(1.0, oa) * 255.0))
    return out


def add_inspector_lens_badge(icon_128: np.ndarray) -> np.ndarray:
    """Overlay a crisp bottom-right magnifying-lens + crosshair badge for the Inspector toolbar icon."""
    out = icon_128.copy()
    h, w, _ = out.shape
    # Badge center at bottom-right (97, 96), radius 22 (keeps central tree & people clearly visible)
    cx, cy = 97.0, 96.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)

    # Soft white halo backing
    halo = dist <= 25.5
    out[halo] = np.array([255, 255, 255, 245], dtype=np.uint8)

    # Outer teal circle
    ring = dist <= 22.0
    out[ring] = np.array([7, 70, 89, 255], dtype=np.uint8)

    # Inner bright cyan-white lens glass
    glass = dist <= 16.5
    out[glass] = np.array([232, 247, 252, 255], dtype=np.uint8)

    # Handle diagonal bottom-right
    t_proj = ((xx - 109.0) + (yy - 108.0)) / 2.0
    perp = np.abs((xx - 109.0) - (yy - 108.0)) / math.sqrt(2.0)
    handle = (t_proj >= 0.0) & (t_proj <= 14.0) & (perp <= 3.8)
    out[handle] = np.array([7, 70, 89, 255], dtype=np.uint8)

    # Crisp red-orange inspection crosshair inside lens
    horiz = (np.abs(yy - cy) <= 1.3) & (np.abs(xx - cx) <= 10.0) & (np.abs(xx - cx) >= 3.0)
    vert = (np.abs(xx - cx) <= 1.3) & (np.abs(yy - cy) <= 10.0) & (np.abs(yy - cy) >= 3.0)
    dot = dist <= 2.1
    out[horiz | vert | dot] = np.array([220, 38, 38, 255], dtype=np.uint8)
    return out


# ---------------------------------------------------------------------------
# Pure-Vector Multi-Color Marching-Squares + Cubic Bezier SVG Tracer
# ---------------------------------------------------------------------------

def _marching_squares_loops(mask: np.ndarray) -> List[List[Tuple[float, float]]]:
    """Extract closed subpixel contour polygons from a boolean 2D mask (padded with False)."""
    padded = np.pad(mask.astype(np.uint8), 1, mode="constant", constant_values=0)
    h, w = padded.shape

    # Edge midpoint coordinates in pixel space (shifted back by -1 for padding)
    # Edges of cell (y, x) spanning [x..x+1] x [y..y+1]:
    # 0=top (x+0.5, y), 1=right (x+1, y+0.5), 2=bottom (x+0.5, y+1), 3=left (x, y+0.5)
    def edge_pt(y: int, x: int, e: int) -> Tuple[int, int]:
        # Use doubled integer grid coords (2*x, 2*y) to eliminate floating-point hashing mismatch!
        if e == 0:
            return (2 * x - 1, 2 * y - 2)
        if e == 1:
            return (2 * x, 2 * y - 1)
        if e == 2:
            return (2 * x - 1, 2 * y)
        return (2 * x - 2, 2 * y - 1)

    # Directed segments keeping foreground (1) on the LEFT side (consistent CCW/CW winding)
    # Bit order: TL=8, TR=4, BR=2, BL=1
    SEG_TABLE: Dict[int, List[Tuple[int, int]]] = {
        1: [(3, 2)],
        2: [(2, 1)],
        3: [(3, 1)],
        4: [(1, 0)],
        5: [(3, 0), (1, 2)],
        6: [(2, 0)],
        7: [(3, 0)],
        8: [(0, 3)],
        9: [(0, 2)],
        10: [(0, 1), (2, 3)],
        11: [(0, 1)],
        12: [(1, 3)],
        13: [(1, 2)],
        14: [(2, 3)],
    }

    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    tl = padded[:-1, :-1]
    tr = padded[:-1, 1:]
    br = padded[1:, 1:]
    bl = padded[1:, :-1]
    codes = (tl << 3) | (tr << 2) | (br << 1) | bl
    ys, xs = np.where((codes > 0) & (codes < 15))
    for y, x in zip(ys.tolist(), xs.tolist()):
        for e0, e1 in SEG_TABLE[int(codes[y, x])]:
            p0 = edge_pt(y, x, e0)
            p1 = edge_pt(y, x, e1)
            adj.setdefault(p0, []).append(p1)

    loops: List[List[Tuple[float, float]]] = []
    while adj:
        start = next(iter(adj))
        nxt_list = adj[start]
        nxt = nxt_list.pop()
        if not nxt_list:
            del adj[start]
        pts = [start]
        cur = nxt
        while cur != start:
            pts.append(cur)
            cand = adj.get(cur)
            if not cand:
                break
            nxt = cand.pop()
            if not cand:
                del adj[cur]
            cur = nxt
        if len(pts) >= 4:
            loops.append([(p[0] * 0.5, p[1] * 0.5) for p in pts])
    return loops


def _polygon_area(pts: Sequence[Tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return abs(s) * 0.5


def _rdp_open(pts: Sequence[Tuple[float, float]], eps: float) -> List[Tuple[float, float]]:
    if len(pts) <= 2:
        return list(pts)
    x0, y0 = pts[0]
    x1, y1 = pts[-1]
    dx, dy = x1 - x0, y1 - y0
    denom = math.hypot(dx, dy)
    max_d = -1.0
    idx = 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        if denom < 1e-9:
            d = math.hypot(px - x0, py - y0)
        else:
            d = abs(dy * px - dx * py + x1 * y0 - y1 * x0) / denom
        if d > max_d:
            max_d = d
            idx = i
    if max_d > eps:
        left = _rdp_open(pts[: idx + 1], eps)
        right = _rdp_open(pts[idx:], eps)
        return left[:-1] + right
    return [pts[0], pts[-1]]


def _rdp_closed(pts: Sequence[Tuple[float, float]], eps: float) -> List[Tuple[float, float]]:
    n = len(pts)
    if n <= 4:
        return list(pts)
    # Split at the two points farthest apart
    p0 = pts[0]
    far_idx = max(range(1, n), key=lambda i: (pts[i][0] - p0[0]) ** 2 + (pts[i][1] - p0[1]) ** 2)
    a = _rdp_open(list(pts[: far_idx + 1]), eps)
    b = _rdp_open(list(pts[far_idx:]) + [p0], eps)
    merged = a[:-1] + b[:-1]
    return merged if len(merged) >= 3 else list(pts[:3])


def _closed_loop_to_smooth_svg_path(pts: Sequence[Tuple[float, float]], tension: float = 0.22) -> str:
    """Convert a closed simplified polygon into a smooth Catmull-Rom Cubic Bezier SVG subpath."""
    n = len(pts)
    if n < 3:
        return ""
    parts = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        p_next = pts[(i + 2) % n]
        # Only curve gently when turning smoothly; preserve sharper corners naturally
        c1x = p0[0] + (p1[0] - p_prev[0]) * tension
        c1y = p0[1] + (p1[1] - p_prev[1]) * tension
        c2x = p1[0] - (p_next[0] - p0[0]) * tension
        c2y = p1[1] - (p_next[1] - p0[1]) * tension
        parts.append(f"C{c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {p1[0]:.1f},{p1[1]:.1f}")
    parts.append("Z")
    return "".join(parts)


def _morph_close_3x3(mask: np.ndarray) -> np.ndarray:
    """3x3 binary closing (dilate then erode) to remove 1px anti-aliasing pinholes."""
    def _dil(m: np.ndarray) -> np.ndarray:
        p = np.pad(m, 1, mode="constant", constant_values=False)
        out = m.copy()
        for dy in range(3):
            for dx in range(3):
                out |= p[dy : dy + m.shape[0], dx : dx + m.shape[1]]
        return out

    def _ero(m: np.ndarray) -> np.ndarray:
        p = np.pad(m, 1, mode="constant", constant_values=False)
        out = m.copy()
        for dy in range(3):
            for dx in range(3):
                out &= p[dy : dy + m.shape[0], dx : dx + m.shape[1]]
        return out

    return _ero(_dil(mask))


def vectorize_master_to_svgs(
    img: np.ndarray,
    exterior: np.ndarray,
    out_transparent_svg: Path,
    out_badge_svg: Path,
) -> Dict[str, int]:
    """Trace multi-color pure-<path> vector SVGs from the 718x716 master logo."""
    h, w, _ = img.shape
    fg = ~exterior
    rgb = img[:, :, :3].astype(np.float32)

    # Canonical CoRE Stack brand seeds (RGB) — painted back-to-front so dark teal outlines stay razor-crisp on top!
    # Order: light fills first -> dark teal outline & silhouettes last on top!
    palette_specs = [
        ("cloud_white", np.array([250.0, 246.0, 238.0]), "#faf6ee", 30.0, 1.3),
        ("river_peach", np.array([245.0, 206.0, 180.0]), "#f5ceb4", 30.0, 1.3),
        ("sky_blue", np.array([136.0, 205.0, 224.0]), "#88cde0", 36.0, 1.3),
        ("meadow_green", np.array([110.0, 168.0, 62.0]), "#6ea83e", 36.0, 1.3),
        ("canopy_orange", np.array([242.0, 134.0, 24.0]), "#f28618", 36.0, 1.3),
        ("layer_gold", np.array([246.0, 168.0, 32.0]), "#f6a820", 30.0, 1.3),
        ("soil_brown", np.array([148.0, 92.0, 50.0]), "#945c32", 30.0, 1.3),
        ("deep_teal", np.array([6.0, 68.0, 88.0]), "#064458", 12.0, 1.15),
    ]

    # Nearest-prototype color assignment on foreground pixels
    centers = np.stack([p[1] for p in palette_specs], axis=0)  # (K, 3)
    fg_rgb = rgb[fg]  # (N, 3)
    dists = np.sum((fg_rgb[:, None, :] - centers[None, :, :]) ** 2, axis=2)
    labels_fg = np.argmin(dists, axis=1)

    label_map = np.full((h, w), -1, dtype=np.int16)
    label_map[fg] = labels_fg

    # Refine each color's actual hex from the median RGB of its assigned pixels!
    path_elements: List[str] = []
    total_subpaths = 0
    for idx, (name, _seed, fallback_hex, min_area, rdp_eps) in enumerate(palette_specs):
        layer_mask = label_map == idx
        px_count = int(layer_mask.sum())
        if px_count < 25:
            continue
        med_rgb = np.median(rgb[layer_mask], axis=0)
        hex_col = "#{:02x}{:02x}{:02x}".format(
            int(round(med_rgb[0])), int(round(med_rgb[1])), int(round(med_rgb[2]))
        )
        # Slightly expand fill layers by 2px underneath deep_teal so there are zero hairline gaps!
        if name != "deep_teal":
            clean_mask = _morph_close_3x3(layer_mask)
            teal_mask = label_map == len(palette_specs) - 1
            for _ in range(2):
                d1 = clean_mask.copy()
                d1[1:, :] |= clean_mask[:-1, :]
                d1[:-1, :] |= clean_mask[1:, :]
                d1[:, 1:] |= clean_mask[:, :-1]
                d1[:, :-1] |= clean_mask[:, 1:]
                clean_mask = clean_mask | (d1 & teal_mask)
        else:
            clean_mask = layer_mask

        loops = _marching_squares_loops(clean_mask)
        subpaths = []
        for loop in loops:
            if _polygon_area(loop) < min_area:
                continue
            simp = _rdp_closed(loop, eps=rdp_eps)
            if len(simp) >= 3:
                sp = _closed_loop_to_smooth_svg_path(simp, tension=0.20)
                if sp:
                    subpaths.append(sp)
        if subpaths:
            total_subpaths += len(subpaths)
            d_attr = " ".join(subpaths)
            path_elements.append(
                f'  <path id="{name}" fill="{hex_col}" fill-rule="evenodd" d="{d_attr}"/>'
            )

    body = "\n".join(path_elements)
    svg_transparent = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n'
        f"  <title>CoRE Stack Logo</title>\n"
        f"{body}\n"
        f"</svg>\n"
    )
    svg_badge = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n'
        f"  <title>CoRE Stack Logo (Badge)</title>\n"
        f'  <rect x="0" y="0" width="{w}" height="{h}" rx="112" ry="112" fill="#fcf5ea"/>\n'
        f"{body}\n"
        f"</svg>\n"
    )

    out_transparent_svg.parent.mkdir(parents=True, exist_ok=True)
    out_transparent_svg.write_text(svg_transparent, encoding="utf-8")
    out_badge_svg.write_text(svg_badge, encoding="utf-8")
    return {
        "layers": len(path_elements),
        "subpaths": total_subpaths,
        "transparent_bytes": len(svg_transparent.encode("utf-8")),
        "badge_bytes": len(svg_badge.encode("utf-8")),
    }


def main() -> None:
    if not MASTER_PNG.is_file():
        raise SystemExit(f"Missing master logo: {MASTER_PNG}")
    img = read_png_rgba(MASTER_PNG)
    exterior, bg_rgb = compute_exterior_bg_mask(img)

    # 1. Pure-path vector SVGs
    svg_main = BRAND_DIR / "corestack_logo.svg"
    svg_badge = BRAND_DIR / "corestack_logo_badge.svg"
    stats = vectorize_master_to_svgs(img, exterior, svg_main, svg_badge)
    (ICONS_DIR / "icon.svg").write_bytes(svg_main.read_bytes())

    # 2. Compressed crisp transparent RGBA PNGs
    trans = make_transparent_master(img, exterior, bg_rgb)
    cropped = crop_to_content_square(trans, pad_ratio=0.04)

    png_256 = downsample_area_rgba(cropped, 256)
    png_128 = downsample_area_rgba(cropped, 128)
    insp_128 = add_inspector_lens_badge(png_128)

    write_png_rgba(BRAND_DIR / "corestack_logo_256.png", png_256)
    write_png_rgba(ICONS_DIR / "icon.png", png_128)
    write_png_rgba(ICONS_DIR / "inspector_icon.png", insp_128)

    print("Vectorized SVGs:", stats)
    for p in (
        svg_main,
        svg_badge,
        BRAND_DIR / "corestack_logo_256.png",
        ICONS_DIR / "icon.svg",
        ICONS_DIR / "icon.png",
        ICONS_DIR / "inspector_icon.png",
    ):
        print(f"  {p.relative_to(ROOT)}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
