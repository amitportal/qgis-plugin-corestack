"""Pure-Python hydrological water-flow, raindrop tracing, and DEM surface runoff engine.

Zero third-party dependencies (stdlib only), powering:
  1. Directed Drainage Stream Network Tracing (`trace_drainage_stream_network`):
     Uses CoRE Stack `drainage_lines_vector` (`start_node`/`end_node`, Strahler `ORDER`)
     or endpoint-snapped custom stream layers to trace both:
       - Downstream flow path from any clicked spot all the way to the river/block outlet
       - Upstream contributing tributary tree feeding into that exact reach
  2. D8 DEM Overland Raindrop Path (`trace_dem_raindrop_path`):
     Traces steepest-descent hillslope runoff across any DEM elevation grid (CoRE Stack
     `dem_raster` or any user SRTM/ALOS/CartoDEM raster anywhere), seamlessly handing off
     into a mapped stream channel when reached, or continuing to a valley outlet / ponding sink.
  3. Regional Surface Flow Field & Runoff Accumulation (`simulate_dem_surface_flow_field`):
     Fast O(N log N) topological D8 flow accumulation producing arrow-ready LineStrings
     for Major Valley Flow Corridors, Collector Nalas, Hillslope Overland Flow arrows, and
     Natural Ponding / Depression Sinks across any region.
  4. Longitudinal Elevation Profile sampling (`sample_flow_elevation_profile`) for inline PNG charts.
"""

from __future__ import annotations

import logging
import math
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

_LOG = logging.getLogger(__name__)

# 8 D8 neighbor offsets (dr, dc, diagonal_factor)
_D8_OFFSETS: Tuple[Tuple[int, int, float], ...] = (
    (-1, 0, 1.0),
    (1, 0, 1.0),
    (0, -1, 1.0),
    (0, 1, 1.0),
    (-1, -1, math.sqrt(2.0)),
    (-1, 1, math.sqrt(2.0)),
    (1, -1, math.sqrt(2.0)),
    (1, 1, math.sqrt(2.0)),
)


# ---------------------------------------------------------------------------
# Geodesic & Polyline Helpers
# ---------------------------------------------------------------------------

def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 points."""
    r_km = 6371.0088
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * r_km * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def polyline_length_km(coords: Sequence[Sequence[float]]) -> float:
    if len(coords) < 2:
        return 0.0
    total = 0.0
    for idx in range(len(coords) - 1):
        total += haversine_km(coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1])
    return total


def _extract_linestrings(geom: Optional[Dict[str, Any]]) -> List[List[Tuple[float, float]]]:
    if not isinstance(geom, dict):
        return []
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    out: List[List[Tuple[float, float]]] = []
    if gtype == "LineString":
        pts = [(float(p[0]), float(p[1])) for p in coords if isinstance(p, (list, tuple)) and len(p) >= 2]
        if len(pts) >= 2:
            out.append(pts)
    elif gtype == "MultiLineString":
        for line in coords:
            pts = [(float(p[0]), float(p[1])) for p in line if isinstance(p, (list, tuple)) and len(p) >= 2]
            if len(pts) >= 2:
                out.append(pts)
    return out


def _nearest_point_on_polyline(
    lon: float,
    lat: float,
    coords: Sequence[Tuple[float, float]],
) -> Tuple[float, float, int, float]:
    """Return (snap_lon, snap_lat, seg_idx, dist_m) for the closest projection onto `coords`."""
    cos_lat = max(0.05, math.cos(math.radians(lat)))
    best_dist_m = float("inf")
    best_lon = coords[0][0]
    best_lat = coords[0][1]
    best_seg = 0

    for idx in range(len(coords) - 1):
        ax, ay = coords[idx]
        bx, by = coords[idx + 1]
        dx = (bx - ax) * cos_lat
        dy = by - ay
        px = (lon - ax) * cos_lat
        py = lat - ay
        denom = dx * dx + dy * dy
        t = 0.0 if denom <= 1e-18 else max(0.0, min(1.0, (px * dx + py * dy) / denom))
        sx = ax + t * (bx - ax)
        sy = ay + t * (by - ay)
        dist_m = haversine_km(lon, lat, sx, sy) * 1000.0
        if dist_m < best_dist_m:
            best_dist_m = dist_m
            best_lon = sx
            best_lat = sy
            best_seg = idx
    return (best_lon, best_lat, best_seg, best_dist_m)


def _node_key_from_prop_or_pt(raw_prop: Any, pt: Tuple[float, float]) -> Tuple[str, str]:
    """Return (exact_prop_key, quantized_coord_key) for robust directed topology matching."""
    coord_key = f"{round(pt[0], 4):.4f},{round(pt[1], 4):.4f}"
    if raw_prop is not None:
        s = str(raw_prop).strip()
        if s and s.lower() not in ("none", "null", "nan"):
            return (s, coord_key)
    return ("", coord_key)


def _extract_strahler_order(props: Dict[str, Any]) -> int:
    for key in ("ORDER", "order", "strahler", "stream_ord", "stream_order", "grid_code"):
        val = props.get(key)
        if val is not None and val != "":
            try:
                return int(round(float(val)))
            except (TypeError, ValueError):
                continue
    return 1


# ---------------------------------------------------------------------------
# 1. Directed Drainage Stream Network Tracer (Downstream + Upstream Tree)
# ---------------------------------------------------------------------------

def trace_drainage_stream_network(
    drainage_features: Sequence[Dict[str, Any]],
    click_lon: float,
    click_lat: float,
    *,
    max_downstream_hops: int = 300,
    max_upstream_hops: int = 200,
) -> Dict[str, Any]:
    """Trace downstream river path and upstream contributing tributaries from nearest stream reach."""
    segments: List[Dict[str, Any]] = []
    by_start_prop: Dict[str, List[int]] = {}
    by_start_coord: Dict[str, List[int]] = {}
    by_end_prop: Dict[str, List[int]] = {}
    by_end_coord: Dict[str, List[int]] = {}

    for feat in drainage_features:
        props = feat.get("properties") or {}
        lines = _extract_linestrings(feat.get("geometry"))
        if not lines:
            continue
        order_val = _extract_strahler_order(props)
        stream_typ = str(props.get("stream_typ") or "")
        network_id = props.get("network")
        for line in lines:
            idx = len(segments)
            xs = [p[0] for p in line]
            ys = [p[1] for p in line]
            sp_key, sc_key = _node_key_from_prop_or_pt(props.get("start_node"), line[0])
            ep_key, ec_key = _node_key_from_prop_or_pt(props.get("end_node"), line[-1])
            segments.append(
                {
                    "idx": idx,
                    "coords": line,
                    "bbox": (min(xs), min(ys), max(xs), max(ys)),
                    "order": order_val,
                    "stream_typ": stream_typ,
                    "network": network_id,
                    "sp": sp_key,
                    "sc": sc_key,
                    "ep": ep_key,
                    "ec": ec_key,
                }
            )
            if sp_key:
                by_start_prop.setdefault(sp_key, []).append(idx)
            by_start_coord.setdefault(sc_key, []).append(idx)
            if ep_key:
                by_end_prop.setdefault(ep_key, []).append(idx)
            by_end_coord.setdefault(ec_key, []).append(idx)

    if not segments:
        return {
            "found": False,
            "feature_collection": {"type": "FeatureCollection", "features": []},
            "downstream_coords": [],
            "downstream_km": 0.0,
            "upstream_channel_km": 0.0,
            "upstream_tributary_count": 0,
            "downstream_segment_count": 0,
            "orders_traversed": [],
            "confluence_count": 0,
            "snap_point": None,
            "snap_distance_m": None,
            "outlet_point": None,
        }

    # Fast nearest-segment lookup with bbox lower-bound pruning
    cos_lat = max(0.05, math.cos(math.radians(click_lat)))
    best_seg_idx = -1
    best_snap = (click_lon, click_lat, 0, float("inf"))
    for seg in segments:
        x0, y0, x1, y1 = seg["bbox"]
        dx_deg = 0.0 if x0 <= click_lon <= x1 else min(abs(click_lon - x0), abs(click_lon - x1))
        dy_deg = 0.0 if y0 <= click_lat <= y1 else min(abs(click_lat - y0), abs(click_lat - y1))
        lb_m = math.hypot(dx_deg * cos_lat, dy_deg) * 111_195.0
        if lb_m >= best_snap[3]:
            continue
        cand = _nearest_point_on_polyline(click_lon, click_lat, seg["coords"])
        if cand[3] < best_snap[3]:
            best_snap = cand
            best_seg_idx = seg["idx"]

    entry = segments[best_seg_idx]
    snap_lon, snap_lat, snap_vidx, snap_dist_m = best_snap
    ecoords = entry["coords"]

    # Split matched entry segment into upstream half (start -> snap) & downstream half (snap -> end)
    up_half: List[Tuple[float, float]] = list(ecoords[:snap_vidx + 1])
    if up_half[-1] != (snap_lon, snap_lat):
        up_half.append((snap_lon, snap_lat))
    down_half: List[Tuple[float, float]] = [(snap_lon, snap_lat)] + list(ecoords[snap_vidx + 1:])
    if len(down_half) == 1:
        down_half.append(ecoords[-1])

    def _downstream_neighbors(seg_obj: Dict[str, Any]) -> List[int]:
        cands = list(by_start_prop.get(seg_obj["ep"], ())) if seg_obj["ep"] else []
        if not cands:
            cands = list(by_start_coord.get(seg_obj["ec"], ()))
        return [c for c in cands if c != seg_obj["idx"]]

    def _upstream_neighbors(seg_obj: Dict[str, Any]) -> List[int]:
        cands = list(by_end_prop.get(seg_obj["sp"], ())) if seg_obj["sp"] else []
        if not cands:
            cands = list(by_end_coord.get(seg_obj["sc"], ()))
        return [c for c in cands if c != seg_obj["idx"]]

    # Walk downstream to main river/block outlet
    out_features: List[Dict[str, Any]] = []
    downstream_coords: List[Tuple[float, float]] = list(down_half)
    orders_seen: List[int] = [entry["order"]]
    visited_down: Set[int] = {entry["idx"]}
    confluence_count = 0

    if len(down_half) >= 2:
        out_features.append(
            {
                "type": "Feature",
                "properties": {
                    "flow_role": "Downstream Flow Path to Outlet",
                    "hop": 0,
                    "stream_order": entry["order"],
                    "length_km": round(polyline_length_km(down_half), 3),
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[p[0], p[1]] for p in down_half],
                },
            }
        )

    cur = entry
    for hop in range(1, max_downstream_hops + 1):
        nxts = [c for c in _downstream_neighbors(cur) if c not in visited_down]
        if not nxts:
            break
        # Prefer the continuing main stem (highest Strahler ORDER)
        nxts.sort(key=lambda i: (-segments[i]["order"], i))
        nxt_idx = nxts[0]
        visited_down.add(nxt_idx)
        nxt = segments[nxt_idx]
        if len(_upstream_neighbors(nxt)) > 1:
            confluence_count += 1
        if nxt["order"] != orders_seen[-1]:
            orders_seen.append(nxt["order"])
        seg_pts = nxt["coords"]
        if downstream_coords and seg_pts[0] == downstream_coords[-1]:
            downstream_coords.extend(seg_pts[1:])
        else:
            downstream_coords.extend(seg_pts)
        out_features.append(
            {
                "type": "Feature",
                "properties": {
                    "flow_role": "Downstream Flow Path to Outlet",
                    "hop": hop,
                    "stream_order": nxt["order"],
                    "length_km": round(polyline_length_km(seg_pts), 3),
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[p[0], p[1]] for p in seg_pts],
                },
            }
        )
        cur = nxt

    downstream_km = polyline_length_km(downstream_coords)
    outlet_pt = downstream_coords[-1] if downstream_coords else (snap_lon, snap_lat)

    # Reverse BFS for all upstream contributing tributaries feeding into the entry reach
    upstream_km = 0.0
    upstream_count = 0
    visited_up: Set[int] = {entry["idx"]}

    if len(up_half) >= 2 and polyline_length_km(up_half) > 0.001:
        seg_len = polyline_length_km(up_half)
        upstream_km += seg_len
        upstream_count += 1
        out_features.append(
            {
                "type": "Feature",
                "properties": {
                    "flow_role": "Upstream Contributing Tributaries",
                    "hop": 0,
                    "stream_order": entry["order"],
                    "length_km": round(seg_len, 3),
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[p[0], p[1]] for p in up_half],
                },
            }
        )

    queue: deque = deque([(entry["idx"], 0)])
    while queue:
        cur_idx, depth = queue.popleft()
        if depth >= max_upstream_hops or upstream_count >= 1200:
            continue
        for up_idx in _upstream_neighbors(segments[cur_idx]):
            if up_idx in visited_up or up_idx in visited_down:
                continue
            visited_up.add(up_idx)
            up_seg = segments[up_idx]
            seg_len = polyline_length_km(up_seg["coords"])
            upstream_km += seg_len
            upstream_count += 1
            out_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "flow_role": "Upstream Contributing Tributaries",
                        "hop": depth + 1,
                        "stream_order": up_seg["order"],
                        "length_km": round(seg_len, 3),
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[p[0], p[1]] for p in up_seg["coords"]],
                    },
                }
            )
            queue.append((up_idx, depth + 1))

    return {
        "found": True,
        "feature_collection": {"type": "FeatureCollection", "features": out_features},
        "downstream_coords": downstream_coords,
        "downstream_km": round(downstream_km, 2),
        "upstream_channel_km": round(upstream_km, 2),
        "upstream_tributary_count": upstream_count,
        "downstream_segment_count": len(visited_down),
        "orders_traversed": orders_seen,
        "entry_order": entry["order"],
        "max_strahler_order": max(orders_seen) if orders_seen else entry["order"],
        "confluence_count": confluence_count,
        "snap_point": (snap_lon, snap_lat),
        "snap_distance_m": round(snap_dist_m, 1),
        "outlet_point": outlet_pt,
    }


# ---------------------------------------------------------------------------
# 2. DEM Micro-Pit Smoothing & D8 Overland Raindrop Tracer
# ---------------------------------------------------------------------------

def _smooth_single_cell_pits(
    dem_grid: Sequence[Sequence[Optional[float]]],
    *,
    passes: int = 2,
    sink_depth_m: float = 0.75,
) -> Tuple[List[List[Optional[float]]], List[Tuple[int, int, float]]]:
    """Fill tiny 1-pixel DEM noise pits while recording genuine local depression sinks."""
    rows = len(dem_grid)
    cols = len(dem_grid[0]) if rows else 0
    work: List[List[Optional[float]]] = [
        [float(v) if (v is not None and math.isfinite(float(v))) else None for v in row]
        for row in dem_grid
    ]
    for _ in range(max(1, passes)):
        updates: List[Tuple[int, int, float]] = []
        for r in range(1, rows - 1):
            for c in range(1, cols - 1):
                z = work[r][c]
                if z is None:
                    continue
                min_nbr = float("inf")
                for dr, dc, _ in _D8_OFFSETS:
                    nz = work[r + dr][c + dc]
                    if nz is not None and nz < min_nbr:
                        min_nbr = nz
                if math.isfinite(min_nbr) and min_nbr > z and (min_nbr - z) < sink_depth_m:
                    updates.append((r, c, min_nbr + 0.01))
        for r, c, nz in updates:
            work[r][c] = nz

    # Record genuine depression sinks remaining after micro-pit smoothing
    sinks: List[Tuple[int, int, float]] = []
    for r in range(1, rows - 1):
        for c in range(1, cols - 1):
            z = work[r][c]
            if z is None:
                continue
            min_nbr = float("inf")
            for dr, dc, _ in _D8_OFFSETS:
                nz = work[r + dr][c + dc]
                if nz is not None and nz < min_nbr:
                    min_nbr = nz
            if math.isfinite(min_nbr) and (min_nbr - z) >= sink_depth_m:
                sinks.append((r, c, min_nbr - z))
    return work, sinks


def _cell_center(
    r: int,
    c: int,
    rows: int,
    cols: int,
    extent_bbox: Tuple[float, float, float, float],
) -> Tuple[float, float]:
    w, s, e, n = extent_bbox
    dx = (e - w) / float(max(1, cols))
    dy = (n - s) / float(max(1, rows))
    return (w + (c + 0.5) * dx, n - (r + 0.5) * dy)


def _steepest_d8_step(
    grid: Sequence[Sequence[Optional[float]]],
    r: int,
    c: int,
    cell_x_m: float,
    cell_y_m: float,
) -> Optional[Tuple[int, int, float]]:
    """Return (next_r, next_c, slope_pct) for steepest downhill neighbor, or None if local minimum."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    z = grid[r][c]
    if z is None:
        return None
    best_grad = 0.0
    best_target: Optional[Tuple[int, int, float]] = None
    for dr, dc, _ in _D8_OFFSETS:
        nr, nc = r + dr, c + dc
        if not (0 <= nr < rows and 0 <= nc < cols):
            continue
        nz = grid[nr][nc]
        if nz is None or nz >= z:
            continue
        dist_m = math.hypot(dc * cell_x_m, dr * cell_y_m)
        if dist_m <= 0.0:
            continue
        grad = (z - nz) / dist_m
        if grad > best_grad:
            best_grad = grad
            best_target = (nr, nc, grad * 100.0)
    if best_target is not None:
        return best_target

    # Secondary 2-cell ring breach for flat terraces / bench pixels
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            if abs(dr) <= 1 and abs(dc) <= 1:
                continue
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols):
                continue
            nz = grid[nr][nc]
            if nz is None or nz >= z:
                continue
            dist_m = math.hypot(dc * cell_x_m, dr * cell_y_m)
            grad = (z - nz) / max(1.0, dist_m)
            if grad > best_grad:
                best_grad = grad
                step_r = r + (1 if dr > 0 else (-1 if dr < 0 else 0))
                step_c = c + (1 if dc > 0 else (-1 if dc < 0 else 0))
                best_target = (step_r, step_c, grad * 100.0)
    return best_target


def trace_dem_raindrop_path(
    dem_grid: Sequence[Sequence[Optional[float]]],
    extent_bbox: Tuple[float, float, float, float],
    start_lon: float,
    start_lat: float,
    *,
    max_steps: int = 500,
    drainage_features: Optional[Sequence[Dict[str, Any]]] = None,
    stream_snap_m: float = 55.0,
) -> Dict[str, Any]:
    """Trace steepest-descent overland water flow from (start_lon, start_lat) on any DEM grid."""
    rows = len(dem_grid)
    cols = len(dem_grid[0]) if rows else 0
    if rows < 3 or cols < 3:
        return {"found": False, "overland_coords": [], "elevation_profile": []}

    w, s, e, n = extent_bbox
    dx_deg = max(1e-9, (e - w) / float(cols))
    dy_deg = max(1e-9, (n - s) / float(rows))
    mid_lat = (s + n) * 0.5
    cell_x_m = max(1.0, dx_deg * 111_320.0 * max(0.05, math.cos(math.radians(mid_lat))))
    cell_y_m = max(1.0, dy_deg * 111_320.0)

    c0 = int((start_lon - w) / dx_deg)
    r0 = int((n - start_lat) / dy_deg)
    if not (0 <= r0 < rows and 0 <= c0 < cols):
        return {"found": False, "overland_coords": [], "elevation_profile": []}

    work, _ = _smooth_single_cell_pits(dem_grid, passes=2)
    if work[r0][c0] is None:
        return {"found": False, "overland_coords": [], "elevation_profile": []}

    # Coarse spatial bucket index over drainage polylines for fast stream-intersection check
    stream_buckets: Dict[Tuple[int, int], List[List[Tuple[float, float]]]] = {}
    bucket_deg = 0.01
    if drainage_features:
        for feat in drainage_features:
            for line in _extract_linestrings(feat.get("geometry")):
                xs = [p[0] for p in line]
                ys = [p[1] for p in line]
                bx0, bx1 = int(math.floor(min(xs) / bucket_deg)), int(math.floor(max(xs) / bucket_deg))
                by0, by1 = int(math.floor(min(ys) / bucket_deg)), int(math.floor(max(ys) / bucket_deg))
                for bx in range(bx0, bx1 + 1):
                    for by in range(by0, by1 + 1):
                        stream_buckets.setdefault((bx, by), []).append(line)

    def _near_stream(lon: float, lat: float) -> Optional[Tuple[float, float]]:
        if not stream_buckets:
            return None
        bx, by = int(math.floor(lon / bucket_deg)), int(math.floor(lat / bucket_deg))
        best_pt: Optional[Tuple[float, float]] = None
        best_d = stream_snap_m
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                for line in stream_buckets.get((bx + ox, by + oy), ()):
                    sx, sy, _, dist_m = _nearest_point_on_polyline(lon, lat, line)
                    if dist_m <= best_d:
                        best_d = dist_m
                        best_pt = (sx, sy)
        return best_pt

    coords: List[Tuple[float, float]] = [(start_lon, start_lat)]
    start_elev = float(work[r0][c0])
    profile: List[Tuple[float, float]] = [(0.0, round(start_elev, 2))]
    cum_km = 0.0
    r, c = r0, c0
    visited: Set[Tuple[int, int]] = {(r, c)}
    reached_stream = False
    stopped_at_sink = False
    stream_entry_pt: Optional[Tuple[float, float]] = None

    # Check if starting point is already on a stream channel
    init_snap = _near_stream(start_lon, start_lat)
    if init_snap is not None:
        reached_stream = True
        stream_entry_pt = init_snap
        if init_snap != (start_lon, start_lat):
            cum_km += haversine_km(start_lon, start_lat, init_snap[0], init_snap[1])
            coords.append(init_snap)
            profile.append((round(cum_km, 3), round(start_elev, 2)))
    else:
        for _ in range(max_steps):
            nxt = _steepest_d8_step(work, r, c, cell_x_m, cell_y_m)
            if nxt is None:
                stopped_at_sink = True
                break
            nr, nc, _ = nxt
            if (nr, nc) in visited:
                stopped_at_sink = True
                break
            visited.add((nr, nc))
            nx, ny = _cell_center(nr, nc, rows, cols, extent_bbox)
            cum_km += haversine_km(coords[-1][0], coords[-1][1], nx, ny)
            coords.append((nx, ny))
            nz = work[nr][nc]
            if nz is not None:
                profile.append((round(cum_km, 3), round(float(nz), 2)))
            r, c = nr, nc

            hit = _near_stream(nx, ny)
            if hit is not None:
                reached_stream = True
                stream_entry_pt = hit
                cum_km += haversine_km(nx, ny, hit[0], hit[1])
                coords.append(hit)
                if nz is not None:
                    profile.append((round(cum_km, 3), round(float(nz), 2)))
                break
            if r in (0, rows - 1) or c in (0, cols - 1):
                break

    end_elev = profile[-1][1] if profile else start_elev
    drop_m = round(max(0.0, start_elev - end_elev), 2)
    mean_slope_pct = round((drop_m / max(1.0, cum_km * 1000.0)) * 100.0, 2) if cum_km > 0 else 0.0

    return {
        "found": True,
        "overland_coords": coords,
        "elevation_profile": profile,
        "overland_km": round(cum_km, 3),
        "start_elev_m": round(start_elev, 1),
        "end_elev_m": round(end_elev, 1),
        "drop_m": drop_m,
        "mean_slope_pct": mean_slope_pct,
        "reached_stream": reached_stream,
        "stream_entry_point": stream_entry_pt,
        "stopped_at_sink": stopped_at_sink and not reached_stream,
        "end_point": coords[-1],
    }


# ---------------------------------------------------------------------------
# 3. Regional O(N log N) D8 Surface Runoff & Flow Vector Field Simulator
# ---------------------------------------------------------------------------

def simulate_dem_surface_flow_field(
    dem_grid: Sequence[Sequence[Optional[float]]],
    extent_bbox: Tuple[float, float, float, float],
    *,
    arrow_stride: int = 5,
    channel_threshold_cells: int = 20,
) -> Dict[str, Any]:
    """Compute D8 topological flow accumulation, runoff corridors, hillslope arrows, and ponding sinks."""
    rows = len(dem_grid)
    cols = len(dem_grid[0]) if rows else 0
    if rows < 4 or cols < 4:
        raise ValueError("DEM grid is too small to simulate surface water flow.")

    w, s, e, n = extent_bbox
    dx_deg = max(1e-9, (e - w) / float(cols))
    dy_deg = max(1e-9, (n - s) / float(rows))
    mid_lat = (s + n) * 0.5
    cell_x_m = max(1.0, dx_deg * 111_320.0 * max(0.05, math.cos(math.radians(mid_lat))))
    cell_y_m = max(1.0, dy_deg * 111_320.0)
    cell_ha = (cell_x_m * cell_y_m) / 10_000.0

    work, sinks_raw = _smooth_single_cell_pits(dem_grid, passes=2, sink_depth_m=0.8)

    # 1. Compute D8 downhill target & slope for every valid cell
    down_target: List[List[Optional[Tuple[int, int]]]] = [[None] * cols for _ in range(rows)]
    slope_grid: List[List[float]] = [[0.0] * cols for _ in range(rows)]
    valid_cells: List[Tuple[float, int, int]] = []
    steep_count = 0

    for r in range(rows):
        for c in range(cols):
            z = work[r][c]
            if z is None:
                continue
            valid_cells.append((z, r, c))
            step = _steepest_d8_step(work, r, c, cell_x_m, cell_y_m)
            if step is not None:
                nr, nc, slp = step
                down_target[r][c] = (nr, nc)
                slope_grid[r][c] = slp
                if slp >= 8.0:
                    steep_count += 1

    if not valid_cells:
        raise ValueError("DEM raster contains no valid elevation values in the selected extent.")

    # 2. Sort valid cells descending by elevation and push contributing area downstream in O(N log N)
    valid_cells.sort(key=lambda t: -t[0])
    acc: List[List[int]] = [[1 if work[r][c] is not None else 0 for c in range(cols)] for r in range(rows)]
    for _, r, c in valid_cells:
        tgt = down_target[r][c]
        if tgt is not None:
            nr, nc = tgt
            acc[nr][nc] += acc[r][c]

    max_elev = valid_cells[0][0]
    min_elev = valid_cells[-1][0]
    max_acc_cells = max(acc[r][c] for _, r, c in valid_cells)

    # Adaptive thresholds so both small farm DEMs and full-block DEMs show crisp corridors
    eff_thresh = max(8, min(channel_threshold_cells, max(8, int(max_acc_cells * 0.04))))
    valley_thresh = eff_thresh * 4

    line_features: List[Dict[str, Any]] = []
    valley_cells = 0
    collector_cells = 0
    hillslope_arrows = 0

    # 3. Chain high-accumulation runoff cells into continuous oriented valley/collector corridors
    used_channel: Set[Tuple[int, int]] = set()
    channel_cells = [
        (acc[r][c], r, c)
        for _, r, c in valid_cells
        if acc[r][c] >= eff_thresh and down_target[r][c] is not None
    ]
    # Start chains from upstream heads (lowest accumulation above threshold first)
    channel_cells.sort(key=lambda t: t[0])

    for _, sr, sc in channel_cells:
        if (sr, sc) in used_channel:
            continue
        tier_is_valley = acc[sr][sc] >= valley_thresh
        role = "Major Valley Flow Corridor" if tier_is_valley else "Collector Nala / Runoff Channel"
        chain_coords: List[List[float]] = []
        r, c = sr, sc
        peak_acc = acc[r][c]
        steps = 0
        while steps < 240:
            x0, y0 = _cell_center(r, c, rows, cols, extent_bbox)
            chain_coords.append([round(x0, 6), round(y0, 6)])
            used_channel.add((r, c))
            if tier_is_valley:
                valley_cells += 1
            else:
                collector_cells += 1
            tgt = down_target[r][c]
            if tgt is None:
                break
            nr, nc = tgt
            peak_acc = max(peak_acc, acc[nr][nc])
            nx, ny = _cell_center(nr, nc, rows, cols, extent_bbox)
            next_is_valley = acc[nr][nc] >= valley_thresh
            if (nr, nc) in used_channel or next_is_valley != tier_is_valley:
                chain_coords.append([round(nx, 6), round(ny, 6)])
                break
            r, c = nr, nc
            steps += 1
        if len(chain_coords) >= 2:
            line_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "flow_role": role,
                        "catchment_ha": round(peak_acc * cell_ha, 1),
                        "slope_pct": round(slope_grid[sr][sc], 1),
                    },
                    "geometry": {"type": "LineString", "coordinates": chain_coords},
                }
            )

    # 4. Add subsampled hillslope overland flow direction arrows across ridges & slopes
    stride = max(2, int(arrow_stride))
    for r in range(1, rows - 1, stride):
        for c in range(1, cols - 1, stride):
            if acc[r][c] >= eff_thresh:
                continue
            tgt = down_target[r][c]
            if tgt is None or slope_grid[r][c] < 0.35:
                continue
            nr, nc = tgt
            x0, y0 = _cell_center(r, c, rows, cols, extent_bbox)
            x1, y1 = _cell_center(nr, nc, rows, cols, extent_bbox)
            # Extend vector gently (~1.7 cells) so directional arrowhead is visually unmistakable
            ex = x0 + (x1 - x0) * 1.7
            ey = y0 + (y1 - y0) * 1.7
            hillslope_arrows += 1
            line_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "flow_role": "Hillslope Overland Flow",
                        "catchment_ha": round(acc[r][c] * cell_ha, 2),
                        "slope_pct": round(slope_grid[r][c], 1),
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[round(x0, 6), round(y0, 6)], [round(ex, 6), round(ey, 6)]],
                    },
                }
            )

    # 5. Natural Ponding / Depression Sinks (sorted by contributing catchment area)
    sinks_sorted = sorted(
        [(acc[r][c], depth, r, c) for r, c, depth in sinks_raw],
        key=lambda t: (-t[0], -t[1]),
    )[:60]
    sink_features: List[Dict[str, Any]] = []
    for s_acc, depth, r, c in sinks_sorted:
        sx, sy = _cell_center(r, c, rows, cols, extent_bbox)
        sink_features.append(
            {
                "type": "Feature",
                "properties": {
                    "flow_role": "Natural Ponding / Depression Sink",
                    "depth_m": round(depth, 2),
                    "catchment_ha": round(s_acc * cell_ha, 1),
                    "elev_m": round(float(work[r][c] or 0.0), 1),
                },
                "geometry": {"type": "Point", "coordinates": [round(sx, 6), round(sy, 6)]},
            }
        )

    return {
        "lines_collection": {"type": "FeatureCollection", "features": line_features},
        "sinks_collection": {"type": "FeatureCollection", "features": sink_features},
        "summary": {
            "min_elev_m": round(min_elev, 1),
            "max_elev_m": round(max_elev, 1),
            "relief_m": round(max_elev - min_elev, 1),
            "cell_ha": round(cell_ha, 2),
            "max_catchment_ha": round(max_acc_cells * cell_ha, 1),
            "valley_corridor_cells": valley_cells,
            "collector_cells": collector_cells,
            "hillslope_arrows": hillslope_arrows,
            "sink_count": len(sink_features),
            "steep_area_pct": round(100.0 * steep_count / max(1, len(valid_cells)), 1),
        },
    }


# ---------------------------------------------------------------------------
# 4. Longitudinal Flow Elevation Profile Sampler
# ---------------------------------------------------------------------------

def sample_flow_elevation_profile(
    coords_lonlat: Sequence[Tuple[float, float]],
    sample_elev_fn: Callable[[float, float], Optional[float]],
    *,
    max_samples: int = 55,
) -> List[Tuple[float, float]]:
    """Sample (cumulative_km, elevation_m) along a traced water-flow polyline."""
    n = len(coords_lonlat)
    if n < 2:
        return []
    step = max(1, n // max(2, max_samples))
    indices = list(range(0, n, step))
    if indices[-1] != n - 1:
        indices.append(n - 1)

    cum_dists: List[float] = [0.0]
    for i in range(1, n):
        cum_dists.append(
            cum_dists[-1]
            + haversine_km(
                coords_lonlat[i - 1][0],
                coords_lonlat[i - 1][1],
                coords_lonlat[i][0],
                coords_lonlat[i][1],
            )
        )

    profile: List[Tuple[float, float]] = []
    for idx in indices:
        lon, lat = coords_lonlat[idx]
        try:
            elev = sample_elev_fn(lon, lat)
        except Exception as exc:
            _LOG.debug("Elevation profile sample failed at (%s, %s): %s", lon, lat, exc)
            elev = None
        if elev is not None and math.isfinite(float(elev)):
            profile.append((round(cum_dists[idx], 3), round(float(elev), 1)))
    return profile
