"""Pure-Python spatial & tabular vector operations for STAC layers (zero third-party deps).

Implements:
  - Point-in-polygon (Polygon & MultiPolygon with holes) & bbox intersection
  - Multi-tehsil MWS deduplicated merge & multi-layer indicator join by uid/mws_id
  - Intensive (area/population-weighted mean) vs Extensive (sum) socio-environmental synthesis
  - Batch point/polygon spatial sampling against STAC vector GeoJSON layers
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .codes import build_corestack_handle, infer_entity_type

# Known extensive (count/area/total) column keywords vs intensive (rate/mean/index/percent)
_EXTENSIVE_KEYWORDS = (
    "tot_", "total", "count", "num_", "no_hh", "pop", "area", "emp", "firm",
    "workers", "households", "livestock", "f_sc", "m_sc", "p_sc", "f_st", "m_st",
    "p_st", "p_lit", "m_lit", "f_lit", "p_ill", "m_ill", "f_ill", "ec13_firms",
    "ec13_emp", "n_cells", "pixels",
)
_INTENSIVE_KEYWORDS = (
    "mean", "avg", "med", "median", "pct", "percent", "share", "rate", "ratio",
    "index", "rwi", "pm25", "viirs", "vcf", "density", "yield", "trend", "slope",
    "adi_", "msw_", "bf_", "fc_", "ci_", "poverty", "cons_pc", "depth", "sd", "std",
)


def geometry_bbox(geometry: Optional[Dict[str, Any]]) -> Optional[Tuple[float, float, float, float]]:
    if not geometry or not isinstance(geometry, dict):
        return None
    lons: List[float] = []
    lats: List[float] = []

    def _walk(obj: Any) -> None:
        if isinstance(obj, (list, tuple)) and obj:
            if isinstance(obj[0], (int, float)) and len(obj) >= 2:
                lons.append(float(obj[0]))
                lats.append(float(obj[1]))
            else:
                for item in obj:
                    _walk(item)

    _walk(geometry.get("coordinates"))
    if not lons:
        return None
    return (min(lons), min(lats), max(lons), max(lats))


def geometry_centroid(geometry: Optional[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
    bbox = geometry_bbox(geometry)
    if bbox is None:
        return None
    return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)


def point_in_ring(lon: float, lat: float, ring: Sequence[Sequence[float]]) -> bool:
    n = len(ring)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if (yi > lat) != (yj > lat):
            denom = (yj - yi) or 1e-18
            x_int = (xj - xi) * (lat - yi) / denom + xi
            if lon < x_int:
                inside = not inside
        j = i
    return inside


def point_in_polygon(lon: float, lat: float, poly_coords: Sequence[Sequence[Sequence[float]]]) -> bool:
    if not poly_coords or not point_in_ring(lon, lat, poly_coords[0]):
        return False
    for hole in poly_coords[1:]:
        if point_in_ring(lon, lat, hole):
            return False
    return True


def point_in_geometry(lon: float, lat: float, geometry: Optional[Dict[str, Any]]) -> bool:
    if not geometry or not isinstance(geometry, dict):
        return False
    bbox = geometry_bbox(geometry)
    if bbox is None:
        return False
    if not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
        return False
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return point_in_polygon(lon, lat, coords)
    if gtype == "MultiPolygon":
        return any(point_in_polygon(lon, lat, poly) for poly in coords)
    return False


def find_containing_feature(
    lon: float,
    lat: float,
    features: Sequence[Dict[str, Any]],
    *,
    fallback_nearest_deg: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """Return the first polygon feature containing (lon, lat), or optionally nearest within threshold."""
    for feat in features:
        if point_in_geometry(lon, lat, feat.get("geometry")):
            return feat

    if fallback_nearest_deg > 0.0:
        best_feat = None
        best_dist2 = fallback_nearest_deg * fallback_nearest_deg
        for feat in features:
            c = geometry_centroid(feat.get("geometry"))
            if c is None:
                continue
            d2 = (c[0] - lon) ** 2 + (c[1] - lat) ** 2
            if d2 < best_dist2:
                best_dist2 = d2
                best_feat = feat
        return best_feat
    return None


def extract_mws_uid(props: Dict[str, Any]) -> Optional[str]:
    for key in ("uid", "UID", "mws_id", "MWS_ID", "MWS_UID", "mws_uid"):
        val = props.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def merge_and_deduplicate_mws_collections(
    named_collections: Sequence[Tuple[str, str, Dict[str, Any]]],
    *,
    enrich_codes: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Merge multi-tehsil, multi-layer MWS GeoJSON collections, deduplicating by uid/mws_id.

    `named_collections`: sequence of `(source_tehsil_label, layer_prefix, feature_collection)`.
    CoRE Stack's multi-tehsil rule: micro-watersheds straddling a tehsil boundary appear in
    every overlapping tehsil's STAC layer. This function deduplicates by unique `uid`/`mws_id`,
    merges attributes across layers (prefixing non-shared columns when multiple layers are joined),
    records `source_tehsils` provenance, and enriches every MWS with `olc`, `digipin`, `cs_handle`.
    """
    merged_by_uid: Dict[str, Dict[str, Any]] = {}
    tehsils_by_uid: Dict[str, List[str]] = {}
    layer_prefixes_seen: List[str] = []
    raw_feature_count = 0
    duplicates_removed = 0
    missing_uid_count = 0

    for tehsil_label, layer_prefix, fc in named_collections:
        if layer_prefix not in layer_prefixes_seen:
            layer_prefixes_seen.append(layer_prefix)
        multi_layer = len({lp for _, lp, _ in named_collections}) > 1

        for feat in fc.get("features") or []:
            raw_feature_count += 1
            props = dict(feat.get("properties") or {})
            uid = extract_mws_uid(props)
            if uid is None:
                missing_uid_count += 1
                # Fallback deterministic key on geometry centroid
                c = geometry_centroid(feat.get("geometry"))
                uid = f"anon_{c[0]:.5f}_{c[1]:.5f}" if c else f"anon_{raw_feature_count}"

            if uid not in merged_by_uid:
                base_props: Dict[str, Any] = {"uid": uid}
                tehsils_by_uid[uid] = [tehsil_label]
                merged_by_uid[uid] = {
                    "type": "Feature",
                    "id": uid,
                    "properties": base_props,
                    "geometry": feat.get("geometry"),
                }
            else:
                if tehsil_label not in tehsils_by_uid[uid]:
                    tehsils_by_uid[uid].append(tehsil_label)
                    duplicates_removed += 1
                elif not multi_layer:
                    duplicates_removed += 1

            target_props = merged_by_uid[uid]["properties"]
            for k, v in props.items():
                if k.lower() in ("uid", "mws_id", "mws_uid"):
                    continue
                if k == "area_in_ha" and "area_in_ha" not in target_props and v is not None:
                    target_props["area_in_ha"] = v
                    continue
                out_key = f"{layer_prefix}__{k}" if (multi_layer and k in target_props and target_props[k] != v) else k
                if out_key not in target_props or target_props[out_key] in (None, ""):
                    target_props[out_key] = v

    features_out: List[Dict[str, Any]] = []
    for uid, feat in sorted(merged_by_uid.items(), key=lambda kv: kv[0]):
        props = feat["properties"]
        props["source_tehsils"] = "; ".join(tehsils_by_uid[uid])
        props["tehsil_overlap_count"] = len(tehsils_by_uid[uid])
        if enrich_codes:
            c = geometry_centroid(feat.get("geometry"))
            if c is not None:
                codes = build_corestack_handle("MWS", c[1], c[0], uid)
                props["olc"] = codes["olc"]
                props["digipin"] = codes["digipin"]
                props["cs_handle"] = codes["cs_handle"]
        features_out.append(feat)

    stats = {
        "raw_features": raw_feature_count,
        "unique_mws": len(features_out),
        "duplicates_removed": duplicates_removed,
        "missing_uid_features": missing_uid_count,
        "layers_joined": layer_prefixes_seen,
    }
    return ({"type": "FeatureCollection", "features": features_out}, stats)


def is_extensive_column(col_name: str, units: str = "") -> bool:
    """Classify a numeric socio-environmental column as extensive (sum) vs intensive (weighted mean)."""
    cl = (col_name or "").lower()
    ul = (units or "").lower()
    if any(k in ul for k in ("percent", "%", "ug/m3", "nw/", "persons/km2", "dimensionless", "index", "ratio", "inr/year")):
        return False
    if any(k in cl for k in _INTENSIVE_KEYWORDS):
        return False
    if any(k in ul for k in ("count", "ha", "km2", "persons", "firms", "workers", "households")):
        return True
    return any(k in cl for k in _EXTENSIVE_KEYWORDS)


def synthesize_socio_env_rollup(
    features: Sequence[Dict[str, Any]],
    *,
    column_registry: Optional[Dict[str, Dict[str, str]]] = None,
    weight_fields: Sequence[str] = ("TOT_P", "pop_2021", "area_in_ha", "area_km2", "Shape_Area"),
) -> Dict[str, Any]:
    """Compute rigorous extensive sums & area/population-weighted intensive means over STAC vector features."""
    col_reg = column_registry or {}
    numeric_cols: Dict[str, List[Tuple[float, float]]] = {}
    weight_used = "uniform"

    # Pick first available positive weight column
    chosen_weight_col: Optional[str] = None
    for wf in weight_fields:
        for feat in features:
            val = (feat.get("properties") or {}).get(wf)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val) and val > 0:
                chosen_weight_col = wf
                weight_used = wf
                break
        if chosen_weight_col:
            break

    for feat in features:
        props = feat.get("properties") or {}
        w_val = 1.0
        if chosen_weight_col:
            raw_w = props.get(chosen_weight_col)
            if isinstance(raw_w, (int, float)) and not isinstance(raw_w, bool) and math.isfinite(raw_w) and raw_w > 0:
                w_val = float(raw_w)
        for k, v in props.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                continue
            if k.lower() in ("id", "objectid", "fid", "uid", "vill_id", "dist_cen", "state_cen", "block_cen"):
                continue
            numeric_cols.setdefault(k, []).append((float(v), w_val))

    summary: Dict[str, Dict[str, Any]] = {}
    for col, pairs in sorted(numeric_cols.items()):
        meta = col_reg.get(col.lower()) or {}
        units = meta.get("units", "")
        extensive = is_extensive_column(col, units)
        vals = [p[0] for p in pairs]
        if extensive:
            agg_val = sum(vals)
            method = "sum"
        else:
            w_sum = sum(p[1] for p in pairs)
            agg_val = sum(v * w for v, w in pairs) / w_sum if w_sum > 0 else (sum(vals) / len(vals))
            method = f"weighted_mean({weight_used})"
        summary[col] = {
            "alias": meta.get("alias") or col,
            "units": units,
            "aggregation": method,
            "value": round(agg_val, 4),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
            "count": len(vals),
        }
    return {
        "feature_count": len(features),
        "weight_field": weight_used,
        "indicators": summary,
    }


def batch_sample_points_against_stac_layers(
    points: Sequence[Tuple[str, float, float, Dict[str, Any]]],
    stac_layers: Sequence[Tuple[str, Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Sample multiple STAC GeoJSON vector layers at a batch of (fid, lon, lat, props) points."""
    results: List[Dict[str, Any]] = []
    for fid, lon, lat, orig_props in points:
        out_props = dict(orig_props)
        etype, eid = infer_entity_type("point", out_props)
        codes = build_corestack_handle(etype, lat, lon, eid or fid)
        out_props["olc"] = codes["olc"]
        out_props["digipin"] = codes["digipin"]
        out_props["cs_handle"] = codes["cs_handle"]
        for prefix, fc in stac_layers:
            hit = find_containing_feature(lon, lat, fc.get("features") or [])
            if hit is not None:
                for k, v in (hit.get("properties") or {}).items():
                    if isinstance(v, (dict, list)):
                        continue
                    out_props[f"{prefix}__{k}"] = v
        results.append(
            {
                "type": "Feature",
                "id": fid,
                "properties": out_props,
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
            }
        )
    return results
