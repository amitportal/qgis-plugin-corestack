"""CoRE Stack Watershed Analytics: Stress & Opportunity Diagnostics, Ridge-to-Valley Tracing, & NRM Suitability.

100% pure-Python stdlib — grounded in CoRE Stack's socio-ecological pattern rules
(dpr/utils/block_patterns.json), mws_connectivity hydrological graphs, and programmable
CLART / NRM engineering rules.
"""

from __future__ import annotations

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
from .vector_ops import extract_mws_uid, geometry_centroid, point_in_geometry


# ---------------------------------------------------------------------------
# 1. Watershed Socio-Ecological Stress & Opportunity Diagnostic
# ---------------------------------------------------------------------------

def evaluate_mws_stress_and_opportunities(
    mws_collections_by_key: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Join available MWS layers by `uid` and score socio-ecological stresses & NRM priorities.

    Evaluates 6 CoRE Stack diagnostic dimensions per Micro-Watershed:
      - gw_stress: declining net well-depth (<-0.5 m) or non-Safe SOGE class
      - drought_stress: >=2 Moderate/Severe drought years or dryspell >=4 weeks
      - irrigation_risk: Single-Kharif share >=65% of cropland (rainfed vulnerability)
      - waterbody_rejuv_count: intersecting seasonal ponds drying before Rabi (<35% persistence)
      - composite_stress_count: total active stresses (0..4)
      - priority_tier: 'Critical (3+ stresses)' | 'High (2 stresses)' | 'Moderate (1 stress)' | 'Stable (0)'
      - primary_nrm_focus: human-readable NRM action recommendation
    """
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

    # Map rejuvenation-candidate waterbodies into their enclosing MWS by centroid
    rejuv_wb_count_by_uid: Dict[str, int] = {}
    total_wb_count_by_uid: Dict[str, int] = {}
    if waterbody_features and mws_geoms:
        for wf in waterbody_features:
            c = geometry_centroid(wf.get("geometry"))
            if c is None:
                continue
            wb_dec = decode_waterbody_feature(wf.get("properties") or {})
            for uid, geom in mws_geoms.items():
                if point_in_geometry(c[0], c[1], geom):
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
# 2. Ridge-to-Valley Hydrological Network Tracer (mws_connectivity_vector)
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
) -> Dict[str, Any]:
    """Trace all upstream (ridge) and downstream (valley) Micro-Watersheds from seed_uids."""
    upstream_adj: Dict[str, Set[str]] = {}
    downstream_adj: Dict[str, Set[str]] = {}
    geom_by_uid: Dict[str, Dict[str, Any]] = {}

    for feat in connectivity_features:
        props = feat.get("properties") or {}
        uid = extract_mws_uid(props)
        if not uid:
            continue
        if feat.get("geometry"):
            geom_by_uid[uid] = feat["geometry"]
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

    # Assemble annotated GeoJSON FeatureCollection of the Ridge-to-Valley flow chain
    chain_features: List[Dict[str, Any]] = []
    for uid in sorted(seed_set | set(up_dists.keys()) | set(down_dists.keys())):
        if uid in seed_set:
            role, rank = "Selected Watershed", 0
        elif uid in up_dists:
            role, rank = "Upstream Catchment (Ridge)", -up_dists[uid]
        else:
            role, rank = "Downstream Cascade (Valley)", down_dists[uid]
        chain_features.append(
            {
                "type": "Feature",
                "id": uid,
                "properties": {
                    "uid": uid,
                    "flow_role": role,
                    "flow_hop": rank,
                },
                "geometry": geom_by_uid.get(uid),
            }
        )

    chain_features.sort(key=lambda f: (f["properties"]["flow_hop"], f["properties"]["uid"]))
    return {
        "seed_uids": seeds,
        "upstream_uids": sorted(up_dists.keys(), key=lambda u: (up_dists[u], u)),
        "downstream_uids": sorted(down_dists.keys(), key=lambda u: (down_dists[u], u)),
        "upstream_hops": up_dists,
        "downstream_hops": down_dists,
        "feature_collection": {"type": "FeatureCollection", "features": chain_features},
    }


# ---------------------------------------------------------------------------
# 3. Programmable NRM Intervention Site Suitability Engine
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

            # Never site earthworks on Built-up (1) or existing Perennial Water (4)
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
                if lu == 6:  # Avoid clearing dense forest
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
