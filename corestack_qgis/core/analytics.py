"""CoRE Stack Watershed Analytics: Stress & Opportunity Diagnostics, Ridge-to-Valley Tracing,
Programmable & Custom NRM Suitability, and Indicator Distribution Analysis (100% pure stdlib).
"""

from __future__ import annotations

import math
import re
from collections import deque
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .meaning import (
    decode_aquifer_and_soge_feature,
    decode_drought_feature,
    decode_lulc_and_cropping_feature,
    decode_water_balance_feature,
    decode_waterbody_feature,
)
from .vector_ops import extract_mws_uid, geometry_bbox, geometry_centroid, point_in_geometry


# ---------------------------------------------------------------------------
# 1. Watershed Socio-Ecological Stress & Opportunity Diagnostic (Fast BBox-Indexed)
# ---------------------------------------------------------------------------

def evaluate_mws_stress_and_opportunities(
    mws_collections_by_key: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Join available MWS layers by `uid` and score socio-ecological stresses & NRM priorities."""
    mws_geoms: Dict[str, Dict[str, Any]] = {}
    mws_area: Dict[str, float] = {}
    per_uid_layer_props: Dict[str, Dict[str, Dict[str, Any]]] = {}
    waterbody_features: List[Dict[str, Any]] = []

    for lkey, fc in mws_collections_by_key.items():
        feats = fc.get("features") or []
        if lkey == "surface_water_bodies_vector":
            waterbody_features.extend(feats)
            continue
        for feat in feats:
            props = feat.get("properties") or {}
            uid = extract_mws_uid(props)
            if not uid:
                continue
            if uid not in mws_geoms and feat.get("geometry"):
                mws_geoms[uid] = feat["geometry"]
            if uid not in mws_area and props.get("area_in_ha") not in (None, ""):
                try:
                    mws_area[uid] = float(props["area_in_ha"])
                except (TypeError, ValueError):
                    pass
            per_uid_layer_props.setdefault(uid, {})[lkey] = props

    # Precompute MWS bounding boxes ONCE -> ~1,000x faster matching for 6,800+ waterbodies!
    rejuv_wb_count_by_uid: Dict[str, int] = {}
    total_wb_count_by_uid: Dict[str, int] = {}
    if waterbody_features and mws_geoms:
        indexed_mws: List[Tuple[str, Tuple[float, float, float, float], Dict[str, Any]]] = []
        for uid, geom in mws_geoms.items():
            bb = geometry_bbox(geom)
            if bb is not None:
                indexed_mws.append((uid, bb, geom))

        for wf in waterbody_features:
            c = geometry_centroid(wf.get("geometry"))
            if c is None:
                continue
            cx, cy = c
            wb_dec = decode_waterbody_feature(wf.get("properties") or {})
            for uid, bb, geom in indexed_mws:
                if bb[0] <= cx <= bb[2] and bb[1] <= cy <= bb[3]:
                    if point_in_geometry(cx, cy, geom):
                        total_wb_count_by_uid[uid] = total_wb_count_by_uid.get(uid, 0) + 1
                        if wb_dec["rejuvenation_priority"]:
                            rejuv_wb_count_by_uid[uid] = rejuv_wb_count_by_uid.get(uid, 0) + 1
                        break

    features_out: List[Dict[str, Any]] = []
    tier_counts = {"Critical": 0, "High": 0, "Moderate": 0, "Stable": 0}
    stress_totals = {
        "gw_stress": 0,
        "drought_stress": 0,
        "irrigation_risk": 0,
        "waterbody_rejuv_mws": 0,
    }

    for uid in sorted(per_uid_layer_props.keys()):
        lmap = per_uid_layer_props[uid]
        wb_props = lmap.get("change_in_well_depth_vector") or lmap.get("water_balance_fortnightly_vector")
        dr_props = lmap.get("drought_frequency_vector") or lmap.get("drought_causality_vector")
        ci_props = lmap.get("cropping_intensity_vector") or lmap.get("land_use_land_cover_vector")
        aq_props = lmap.get("stage_of_groundwater_extraction_vector") or lmap.get("aquifer_vector")

        wb_dec = decode_water_balance_feature(wb_props) if wb_props else None
        dr_dec = decode_drought_feature(dr_props) if dr_props else None
        ci_dec = decode_lulc_and_cropping_feature(ci_props) if ci_props else None
        aq_dec = decode_aquifer_and_soge_feature(aq_props) if aq_props else None

        gw_stress = int(bool((wb_dec and wb_dec["stress_flag"]) or (aq_dec and aq_dec["stress_flag"])))
        drought_stress = int(bool(dr_dec and dr_dec["stress_flag"]))
        sk_pct = ci_dec.get("single_kharif_share_pct") if ci_dec else None
        irrigation_risk = int(sk_pct is not None and sk_pct >= 65.0)
        wb_rejuv_n = rejuv_wb_count_by_uid.get(uid, 0)
        wb_total_n = total_wb_count_by_uid.get(uid, 0)
        wb_rejuv_flag = int(wb_rejuv_n > 0)

        active_labels: List[str] = []
        recs: List[str] = []
        if gw_stress:
            active_labels.append("Groundwater Stress")
            recs.append("Recharge structures (percolation tanks/check dams) & groundwater demand governance")
            stress_totals["gw_stress"] += 1
        if drought_stress:
            active_labels.append("High Drought Incidence")
            recs.append("In-situ soil moisture conservation, drought-tolerant crops & protective irrigation")
            stress_totals["drought_stress"] += 1
        if irrigation_risk:
            active_labels.append("Rainfed Single-Kharif Risk")
            recs.append("Farm ponds / surface harvesting to unlock Rabi second cropping")
            stress_totals["irrigation_risk"] += 1
        if wb_rejuv_flag:
            active_labels.append(f"Waterbody Rejuvenation ({wb_rejuv_n} pond(s))")
            recs.append("Desilt & strengthen seasonal surface waterbodies to extend Rabi persistence")
            stress_totals["waterbody_rejuv_mws"] += 1

        score = gw_stress + drought_stress + irrigation_risk + wb_rejuv_flag
        if score >= 3:
            tier = "Critical"
        elif score == 2:
            tier = "High"
        elif score == 1:
            tier = "Moderate"
        else:
            tier = "Stable"
        tier_counts[tier] += 1

        props_out: Dict[str, Any] = {
            "uid": uid,
            "area_in_ha": round(mws_area.get(uid, 0.0), 2),
            "stress_count": score,
            "priority_tier": tier,
            "gw_stress": gw_stress,
            "drought_stress": drought_stress,
            "irrigation_risk": irrigation_risk,
            "wb_rejuv_candidates": wb_rejuv_n,
            "wb_total_count": wb_total_n,
            "net_well_depth_m": wb_dec["net_value"] if (wb_dec and wb_dec["net_value"] is not None) else None,
            "drought_mod_sev_yrs": dr_dec["severe_mod_years"] if dr_dec else None,
            "cropping_intensity": ci_dec["ci_series"][-1][1] if (ci_dec and ci_dec["ci_series"]) else None,
            "single_kharif_pct": sk_pct,
            "soge_class": aq_dec["soge_class"] if aq_dec else "",
            "active_stresses": "; ".join(active_labels) if active_labels else "None detected",
            "primary_nrm_focus": recs[0] if recs else "Maintain watershed health & monitor seasonal water balance",
        }
        features_out.append(
            {
                "type": "Feature",
                "id": uid,
                "properties": props_out,
                "geometry": mws_geoms.get(uid),
            }
        )

    summary = {
        "total_mws": len(features_out),
        "tier_counts": tier_counts,
        "stress_totals": stress_totals,
        "layers_evaluated": sorted(mws_collections_by_key.keys()),
    }
    return ({"type": "FeatureCollection", "features": features_out}, summary)


# ---------------------------------------------------------------------------
# 2. Ridge-to-Valley Hydrological Network Tracer (Point->Polygon Join + Flow Lines)
# ---------------------------------------------------------------------------

def _parse_uid_list(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        return [str(x).strip() for x in raw if str(x).strip()]
    text = str(raw).strip()
    if not text or text.lower() in ("none", "null", "nan", "[]"):
        return []
    text = text.strip("[](){}")
    tokens = [t.strip().strip("'\"") for t in re.split(r"[,;\s]+", text) if t.strip().strip("'\"")]
    return [t for t in tokens if t.lower() not in ("none", "null", "nan", "")]


def trace_mws_hydrological_network(
    connectivity_features: Sequence[Dict[str, Any]],
    seed_uids: Sequence[str],
    *,
    max_hops: int = 25,
    mws_polygon_features: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Trace all upstream (ridge) and downstream (valley) MWS from seed_uids.

    Because CoRE Stack's `mws_connectivity_vector` stores centroid Point geometries,
    passing `mws_polygon_features` (from any loaded MWS polygon layer) automatically
    joins traced UIDs onto full MWS Polygon boundaries AND builds directed flow LineStrings.
    """
    upstream_adj: Dict[str, Set[str]] = {}
    downstream_adj: Dict[str, Set[str]] = {}
    conn_geom_by_uid: Dict[str, Dict[str, Any]] = {}
    poly_geom_by_uid: Dict[str, Dict[str, Any]] = {}
    centroid_by_uid: Dict[str, Tuple[float, float]] = {}

    for feat in mws_polygon_features or ():
        props = feat.get("properties") or {}
        uid = extract_mws_uid(props)
        geom = feat.get("geometry")
        if uid and geom:
            poly_geom_by_uid[uid] = geom
            c = geometry_centroid(geom)
            if c is not None:
                centroid_by_uid[uid] = c

    for feat in connectivity_features:
        props = feat.get("properties") or {}
        uid = extract_mws_uid(props)
        if not uid:
            continue
        geom = feat.get("geometry")
        if geom:
            conn_geom_by_uid[uid] = geom
            if uid not in centroid_by_uid:
                c = geometry_centroid(geom)
                if c is not None:
                    centroid_by_uid[uid] = c
        ups = _parse_uid_list(props.get("upstream"))
        downs = _parse_uid_list(props.get("downstream"))
        for u in ups:
            if u != uid:
                upstream_adj.setdefault(uid, set()).add(u)
                downstream_adj.setdefault(u, set()).add(uid)
        for d in downs:
            if d != uid:
                downstream_adj.setdefault(uid, set()).add(d)
                upstream_adj.setdefault(d, set()).add(uid)

    seeds = [str(s).strip() for s in seed_uids if str(s).strip()]
    seed_set = set(seeds)

    def _bfs(adj: Dict[str, Set[str]]) -> Dict[str, int]:
        dist: Dict[str, int] = {}
        q = deque([(s, 0) for s in seeds])
        visited = set(seeds)
        while q:
            cur, hop = q.popleft()
            if hop >= max_hops:
                continue
            for nxt in sorted(adj.get(cur) or ()):
                if nxt not in visited:
                    visited.add(nxt)
                    dist[nxt] = hop + 1
                    q.append((nxt, hop + 1))
        return dist

    up_dists = _bfs(upstream_adj)
    down_dists = _bfs(downstream_adj)
    traced_set = seed_set | set(up_dists.keys()) | set(down_dists.keys())

    # Assemble annotated GeoJSON FeatureCollection preferring real MWS Polygons!
    chain_features: List[Dict[str, Any]] = []
    for uid in sorted(traced_set):
        if uid in seed_set:
            role, rank = "Selected Watershed", 0
        elif uid in up_dists:
            role, rank = "Upstream Catchment (Ridge)", -up_dists[uid]
        else:
            role, rank = "Downstream Cascade (Valley)", down_dists[uid]
        geom = poly_geom_by_uid.get(uid) or conn_geom_by_uid.get(uid)
        chain_features.append(
            {
                "type": "Feature",
                "id": uid,
                "properties": {
                    "uid": uid,
                    "flow_role": role,
                    "flow_hop": rank,
                },
                "geometry": geom,
            }
        )
    chain_features.sort(key=lambda f: (f["properties"]["flow_hop"], f["properties"]["uid"]))

    # Build directed flow connector LineStrings between traced upstream -> downstream centroids
    flow_lines: List[Dict[str, Any]] = []
    seen_edges: Set[Tuple[str, str]] = set()
    for u in sorted(traced_set):
        if u not in centroid_by_uid:
            continue
        for d in sorted(downstream_adj.get(u) or ()):
            if d not in traced_set or d not in centroid_by_uid or (u, d) in seen_edges:
                continue
            seen_edges.add((u, d))
            cu, cd = centroid_by_uid[u], centroid_by_uid[d]
            edge_role = (
                "Upstream Flow (Ridge -> Site)"
                if (u in up_dists)
                else "Downstream Flow (Site -> Valley)"
            )
            flow_lines.append(
                {
                    "type": "Feature",
                    "id": f"{u}->{d}",
                    "properties": {
                        "from_uid": u,
                        "to_uid": d,
                        "flow_role": edge_role,
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[cu[0], cu[1]], [cd[0], cd[1]]],
                    },
                }
            )

    return {
        "seed_uids": seeds,
        "upstream_uids": sorted(up_dists.keys(), key=lambda u: (up_dists[u], u)),
        "downstream_uids": sorted(down_dists.keys(), key=lambda u: (down_dists[u], u)),
        "upstream_hops": up_dists,
        "downstream_hops": down_dists,
        "has_polygon_geometries": any(
            (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon") for f in chain_features
        ),
        "feature_collection": {"type": "FeatureCollection", "features": chain_features},
        "flow_lines_collection": {"type": "FeatureCollection", "features": flow_lines},
    }


# ---------------------------------------------------------------------------
# 3. Programmable & Custom Multi-Layer NRM Site Suitability Engine
# ---------------------------------------------------------------------------

NRM_SUITABILITY_PRESETS: Dict[str, Dict[str, str]] = {
    "check_dam": {
        "title": "Check Dam / Nala Bund Candidate Zones",
        "criteria": "CLART Good/Moderate Recharge or High Runoff + Stream Order 2–4 (or near drainage) + Slope 1–10%",
    },
    "percolation_tank": {
        "title": "Percolation Tank / Groundwater Recharge Sites",
        "criteria": "CLART Good Recharge (Class 1) + Gentle Slope (0–5%) + Non-builtup / Non-dense-forest",
    },
    "farm_pond": {
        "title": "Farm Pond / Protective Irrigation Sites",
        "criteria": "CLART Surface Water Harvesting (3) or Moderate Recharge (2) + Single-Kharif Cropland + Gentle Slope (0–5%)",
    },
    "contour_trench_plantation": {
        "title": "Contour Trenches & Commons Restoration / Agroforestry",
        "criteria": "CLART Regeneration (4) or High Runoff (5) + Barren/Scrubland (7/12) + Moderate-to-Steep Slope (5–25%)",
    },
}


def compute_nrm_suitability_grid(
    preset_id: str,
    grids: Dict[str, List[List[Optional[float]]]],
) -> Tuple[List[List[int]], Dict[str, int]]:
    """Evaluate a 2D suitability grid (0=Unsuitable, 1=Moderate, 2=High Priority) from aligned raster grids."""
    if not grids:
        raise ValueError("Provide at least one raster grid (e.g. clart_raster).")
    ref = next(iter(grids.values()))
    rows = len(ref)
    cols = len(ref[0]) if rows else 0

    clart_g = grids.get("clart_raster")
    slope_g = grids.get("slope_percentage_raster")
    lulc_g = grids.get("land_use_land_cover_raster")
    stream_g = grids.get("stream_order_raster")
    dist_g = grids.get("distance_to_upstream_drainage_line_raster")
    depr_g = grids.get("natural_depressions_raster")

    out = [[0] * cols for _ in range(rows)]
    counts = {"unsuitable": 0, "moderate": 0, "high": 0}

    for r in range(rows):
        for c in range(cols):
            cl = int(round(clart_g[r][c])) if (clart_g and clart_g[r][c] is not None) else None
            sl = float(slope_g[r][c]) if (slope_g and slope_g[r][c] is not None) else None
            lu = int(round(lulc_g[r][c])) if (lulc_g and lulc_g[r][c] is not None) else None
            so = int(round(stream_g[r][c])) if (stream_g and stream_g[r][c] is not None) else None
            dl = float(dist_g[r][c]) if (dist_g and dist_g[r][c] is not None) else None
            dp = float(depr_g[r][c]) if (depr_g and depr_g[r][c] is not None) else None

            if lu in (1, 4):
                counts["unsuitable"] += 1
                continue

            tier = 0
            if preset_id == "check_dam":
                cl_ok = cl in (1, 2, 5) if cl is not None else True
                drain_high = (so is not None and 2 <= so <= 4) or (dl is not None and dl <= 90.0)
                drain_mod = (so is not None and so == 1) or (dl is not None and dl <= 200.0)
                slope_high = sl is None or (1.0 <= sl <= 8.0)
                slope_mod = sl is None or (0.0 <= sl <= 15.0)
                if cl_ok and drain_high and slope_high:
                    tier = 2
                elif cl_ok and (drain_mod or (so is None and dl is None and cl in (1, 2))) and slope_mod:
                    tier = 1

            elif preset_id == "percolation_tank":
                if lu == 6:
                    tier = 0
                else:
                    cl_high = cl == 1
                    cl_mod = cl in (1, 2)
                    sl_high = sl is None or sl <= 5.0
                    sl_mod = sl is None or sl <= 8.0
                    depr_bonus = dp is not None and dp > 0
                    if (cl_high and sl_high) or (cl_mod and depr_bonus and sl_high):
                        tier = 2
                    elif cl_mod and sl_mod:
                        tier = 1

            elif preset_id == "farm_pond":
                cl_high = cl == 3
                cl_mod = cl in (2, 3)
                crop_high = lu in (8, 5, 9) if lu is not None else True
                crop_mod = lu in (5, 7, 8, 9, 10, 12) if lu is not None else True
                sl_high = sl is None or sl <= 5.0
                sl_mod = sl is None or sl <= 8.0
                if cl_high and crop_high and sl_high:
                    tier = 2
                elif cl_mod and crop_mod and sl_mod:
                    tier = 1

            elif preset_id == "contour_trench_plantation":
                cl_high = cl in (4, 5)
                cl_mod = cl in (2, 4, 5)
                lu_high = lu in (7, 12) if lu is not None else True
                lu_mod = lu in (7, 12, 8) if lu is not None else True
                sl_high = sl is None or (5.0 <= sl <= 25.0)
                sl_mod = sl is None or (2.0 <= sl <= 30.0)
                if cl_high and lu_high and sl_high:
                    tier = 2
                elif cl_mod and lu_mod and sl_mod:
                    tier = 1

            out[r][c] = tier
            if tier == 2:
                counts["high"] += 1
            elif tier == 1:
                counts["moderate"] += 1
            else:
                counts["unsuitable"] += 1

    return out, counts


def parse_value_filter_spec(spec: str) -> Tuple[str, Any]:
    """Parse user filter expression like '1,2,3' (class set) or '0..8' / '1-10' (continuous range)."""
    s = (spec or "").strip()
    if not s:
        return ("any", None)
    m_rng = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*(?:\.\.|-|to)\s*(-?\d+(?:\.\d+)?)\s*$", s, re.IGNORECASE)
    if m_rng:
        lo, hi = float(m_rng.group(1)), float(m_rng.group(2))
        return ("range", (min(lo, hi), max(lo, hi)))
    nums: Set[int] = set()
    for tok in re.split(r"[,;\s]+", s):
        if tok:
            nums.add(int(round(float(tok))))
    return ("classes", nums)


def compute_custom_raster_rule_grid(
    rules: Sequence[Tuple[str, str]],
    grids: Dict[str, List[List[Optional[float]]]],
) -> Tuple[List[List[int]], Dict[str, int]]:
    """Combine any 1..3 loaded rasters (including brand-new STAC layers) via custom class/range rules.

    Cell scores: 2 = matches ALL active rules, 1 = matches partial rules (when >=2 rules), 0 = none.
    """
    active = [(k, parse_value_filter_spec(spec)) for k, spec in rules if k in grids and spec.strip()]
    if not active:
        raise ValueError("Provide at least one raster layer and class/range rule (e.g. '1,2' or '0..8').")
    ref = grids[active[0][0]]
    rows = len(ref)
    cols = len(ref[0]) if rows else 0
    out = [[0] * cols for _ in range(rows)]
    counts = {"unsuitable": 0, "moderate": 0, "high": 0}
    n_rules = len(active)

    for r in range(rows):
        for c in range(cols):
            matched = 0
            valid_seen = 0
            for k, (mode, target) in active:
                val = grids[k][r][c]
                if val is None:
                    continue
                valid_seen += 1
                if mode == "any":
                    matched += 1
                elif mode == "range" and target[0] <= float(val) <= target[1]:
                    matched += 1
                elif mode == "classes" and int(round(float(val))) in target:
                    matched += 1
            if valid_seen == 0:
                tier = 0
            elif matched == n_rules:
                tier = 2
            elif n_rules >= 2 and matched >= 1:
                tier = 1
            else:
                tier = 0
            out[r][c] = tier
            if tier == 2:
                counts["high"] += 1
            elif tier == 1:
                counts["moderate"] += 1
            else:
                counts["unsuitable"] += 1
    return out, counts


# ---------------------------------------------------------------------------
# 4. Indicator Distribution & Extreme-Feature Finder (Interactive Explorer)
# ---------------------------------------------------------------------------

def compute_numeric_distribution(
    labeled_values: Sequence[Tuple[str, float, Any]],
) -> Dict[str, Any]:
    """Summarize (label, numeric_val, feature_id) rows into quantiles, top-5, and bottom-5."""
    clean = [
        (str(lbl), float(val), fid)
        for lbl, val, fid in labeled_values
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
    ]
    if not clean:
        return {"count": 0, "values": []}
    clean.sort(key=lambda t: t[1])
    vals = [t[1] for t in clean]
    n = len(vals)

    def _pct(p: float) -> float:
        idx = min(n - 1, max(0, int(round(p * (n - 1)))))
        return round(vals[idx], 4)

    return {
        "count": n,
        "values": vals,
        "min": round(vals[0], 4),
        "p25": _pct(0.25),
        "median": _pct(0.50),
        "mean": round(sum(vals) / n, 4),
        "p75": _pct(0.75),
        "p80": _pct(0.80),
        "p20": _pct(0.20),
        "max": round(vals[-1], 4),
        "bottom5": [(lbl, round(v, 3), fid) for lbl, v, fid in clean[:5]],
        "top5": [(lbl, round(v, 3), fid) for lbl, v, fid in reversed(clean[-5:])],
    }
