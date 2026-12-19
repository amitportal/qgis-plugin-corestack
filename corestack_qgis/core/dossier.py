"""100% STAC-Direct Place & Micro-Watershed Dossier Builder (pure stdlib).

Resolves any coordinate, DIGIPIN, OLC/Plus Code, CS-* handle, or 9-script Indic
fuzzy query to its enclosing CoRE Stack STAC block collection and samples key
STAC vector layers directly from https://catalog.stac.core-stack.org/ (with
automatic table:columns human-readable aliases and units).
"""

from __future__ import annotations

import concurrent.futures
import csv
import html as html_lib
import io
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .codes import build_corestack_handle, resolve_location_code, utm_epsg_for_latlon
from .indic_fuzzy import search_stac_index
from .resources import resolve_field_alias
from .stac_client import CoreStackStacClient, ParsedStacItem, StacLayerSeries
from .vector_ops import find_containing_feature

# Priority STAC vector layers sampled for a complete Place & Watershed Dossier
DOSSIER_PRIORITY_LAYERS: Tuple[str, ...] = (
    "admin_boundaries_vector",
    "change_in_well_depth_vector",
    "water_balance_fortnightly_vector",
    "drought_frequency_vector",
    "cropping_intensity_vector",
    "land_use_land_cover_vector",
    "terrain_vector",
    "aquifer_vector",
    "stage_of_groundwater_extraction_vector",
    "surface_water_bodies_vector",
    "antyodaya_2020_vector",
    "shrug_pm25_vector",
    "shrug_rwi_vector",
    "shrug_viirs_nightlights_vector",
    "shrug_vcf_forest_vector",
    "shrug_secc_consumption_vector",
    "shrug_economic_census_vector",
)


def find_enclosing_stac_blocks(
    lat: float,
    lon: float,
    stac_index: Dict[str, Any],
    *,
    max_results: int = 3,
) -> List[Dict[str, Any]]:
    """Find STAC blocks whose WGS84 bbox contains (lon, lat), or nearest blocks if outside."""
    containing: List[Tuple[float, Dict[str, Any]]] = []
    nearest: List[Tuple[float, Dict[str, Any]]] = []

    for b in stac_index.get("blocks") or []:
        bbox = b.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        w, s, e, n = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
        cx, cy = (w + e) / 2.0, (s + n) / 2.0
        d2 = (cx - lon) ** 2 + (cy - lat) ** 2
        if w <= lon <= e and s <= lat <= n:
            containing.append((d2, b))
        else:
            nearest.append((d2, b))

    if containing:
        containing.sort(key=lambda pair: pair[0])
        return [b for _, b in containing[:max_results]]
    nearest.sort(key=lambda pair: pair[0])
    # Only return nearest within ~0.35 deg (~38 km)
    return [b for d2, b in nearest[:max_results] if d2 <= 0.35 * 0.35]


def build_stac_place_dossier(
    client: CoreStackStacClient,
    stac_index: Dict[str, Any],
    metadata_registry: Optional[Dict[str, Any]] = None,
    *,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    query: Optional[str] = None,
    layer_keys: Sequence[str] = DOSSIER_PRIORITY_LAYERS,
    max_layers_to_sample: int = 8,
    max_workers: int = 6,
) -> Dict[str, Any]:
    """Assemble a complete Place & Micro-Watershed Dossier directly from public STAC assets."""
    resolved_input: Dict[str, Any] = {}
    chosen_block: Optional[Dict[str, Any]] = None

    if (lat is None or lon is None) and query:
        code_hit = resolve_location_code(query)
        if code_hit is not None:
            lat, lon = code_hit.lat, code_hit.lon
            resolved_input = {"source": code_hit.kind, "label": code_hit.label, "code": code_hit.code}
        else:
            hits = search_stac_index(query, stac_index, metadata_registry, limit=5)
            block_hit = next((h for h in hits if h.kind == "block" and h.lat is not None and h.lon is not None), None)
            if block_hit is None:
                raise ValueError(f"Could not resolve '{query}' to coordinates or an indexed CoRE Stack STAC block.")
            lat, lon = float(block_hit.lat), float(block_hit.lon)
            chosen_block = block_hit.payload
            resolved_input = {"source": "stac_fuzzy", "label": block_hit.title, "subtitle": block_hit.subtitle}

    if lat is None or lon is None:
        raise ValueError("Provide either (lat, lon) or a search/code query.")

    codes = build_corestack_handle("PT", lat, lon)
    utm_epsg = utm_epsg_for_latlon(lat, lon)
    enclosing = [chosen_block] if chosen_block else find_enclosing_stac_blocks(lat, lon, stac_index)

    dossier: Dict[str, Any] = {
        "query": query or f"{lat:.6f}, {lon:.6f}",
        "resolved_input": resolved_input,
        "location": {
            "lat": round(float(lat), 6),
            "lon": round(float(lon), 6),
            "utm_epsg": f"EPSG:{utm_epsg}",
            "olc": codes["olc"],
            "digipin": codes["digipin"],
            "cs_handle": codes["cs_handle"],
        },
        "stac_block": None,
        "candidate_blocks": [
            {
                "state": b["state"],
                "district": b["district"],
                "block": b["block"],
                "collection_url": b["collection_url"],
                "item_count": b.get("item_count", 0),
            }
            for b in enclosing
        ],
        "mws_id": None,
        "mws_handle": None,
        "sections": [],
        "attribution": "CoRE Stack Public STAC (CC-BY-4.0 / CC-BY-SA-4.0)",
    }

    if not enclosing:
        dossier["note"] = (
            "No published tehsil_wise STAC block overlaps this coordinate yet. "
            "Location codes (OLC, DIGIPIN, CS-PT) are computed offline; try refreshing "
            "the STAC catalog index in Settings if this tehsil was recently published."
        )
        return dossier

    block = enclosing[0]
    dossier["stac_block"] = {
        "state": block["state"],
        "district": block["district"],
        "block": block["block"],
        "collection_url": block["collection_url"],
        "bbox": block.get("bbox"),
        "item_count": block.get("item_count", 0),
    }

    _, series_list = client.fetch_block_collection(
        block["collection_url"],
        state=block["state"],
        district=block["district"],
        block=block["block"],
        metadata_registry=metadata_registry,
    )
    series_by_key: Dict[str, StacLayerSeries] = {s.layer_key: s for s in series_list}
    target_series = [series_by_key[k] for k in layer_keys if k in series_by_key][:max_layers_to_sample]

    eps = 0.0025  # ~275 m query window for fast WFS bbox filtering
    sample_bbox = (lon - eps, lat - eps, lon + eps, lat + eps)

    def _sample_one(ser: StacLayerSeries) -> Optional[Dict[str, Any]]:
        try:
            ref = ser.latest_item()
            item: ParsedStacItem = client.fetch_item(ref.href)
            if not item.is_direct_loadable or item.is_raster:
                return None
            data_path = client.download_item_data(item, bbox=sample_bbox)
            fc = json.loads(data_path.read_text(encoding="utf-8", errors="replace"))
            feat = find_containing_feature(
                lon, lat, fc.get("features") or [], fallback_nearest_deg=0.015
            )
            if feat is None:
                return None
            raw_props = feat.get("properties") or {}
            rows: List[Dict[str, Any]] = []
            for k, v in raw_props.items():
                if v in (None, "") or isinstance(v, (dict, list)) or k.lower() in ("geom", "the_geom", "geometry", "system:index"):
                    continue
                alias = resolve_field_alias(k, item.table_columns, metadata_registry)
                rows.append({"field": k, "label": alias, "value": v})
            return {
                "layer_key": ser.layer_key,
                "title": item.title or ser.display_name,
                "theme": ser.theme,
                "item_url": item.item_url,
                "raw_properties": raw_props,
                "fields": rows,
                "geometry": feat.get("geometry"),
            }
        except Exception:
            return None

    sections: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        for res in ex.map(_sample_one, target_series):
            if res is not None:
                sections.append(res)

    # Extract canonical MWS ID and upgrade handle to CS-MWS:<uid>@<OLC>
    for sec in sections:
        rp = sec["raw_properties"]
        for k in ("uid", "UID", "mws_id", "MWS_UID"):
            if rp.get(k) not in (None, ""):
                mws_id = str(rp[k]).strip()
                dossier["mws_id"] = mws_id
                mws_codes = build_corestack_handle("MWS", lat, lon, mws_id)
                dossier["mws_handle"] = mws_codes["cs_handle"]
                break
        if dossier["mws_id"]:
            break

    dossier["sections"] = sections
    return dossier


def dossier_to_html(dossier: Dict[str, Any]) -> str:
    """Render a clean, intuitive HTML dossier card suitable for QTextBrowser or standalone export."""
    loc = dossier.get("location") or {}
    blk = dossier.get("stac_block")
    parts: List[str] = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        "<h2 style='margin:0 0 6px 0;color:#0f4c5c;'>CoRE Stack STAC Place &amp; Watershed Dossier</h2>",
        "<div style='background:#f1f5f9;border-radius:6px;padding:8px;margin-bottom:10px;'>",
        f"<b>Coordinates:</b> {loc.get('lat')}, {loc.get('lon')} ({html_lib.escape(str(loc.get('utm_epsg', '')) )})<br/>",
        f"<b>DIGIPIN:</b> <code>{html_lib.escape(str(loc.get('digipin') or 'Outside India'))}</code> &nbsp;|&nbsp; "
        f"<b>Plus Code (OLC):</b> <code>{html_lib.escape(str(loc.get('olc') or ''))}</code><br/>",
        f"<b>Entity Handle:</b> <code>{html_lib.escape(str(dossier.get('mws_handle') or loc.get('cs_handle') or ''))}</code>",
    ]
    if blk:
        parts.append(
            f"<br/><b>STAC Tehsil/Block:</b> {html_lib.escape(blk['block'].replace('_', ' ').title())}, "
            f"{html_lib.escape(blk['district'].replace('_', ' ').title())}, "
            f"{html_lib.escape(blk['state'].replace('_', ' ').title())} "
            f"({blk.get('item_count', 0)} STAC items)"
        )
    if dossier.get("mws_id"):
        parts.append(f"<br/><b>Micro-Watershed ID:</b> <code>{html_lib.escape(str(dossier['mws_id']))}</code>")
    parts.append("</div>")

    if dossier.get("note"):
        parts.append(f"<p style='color:#92400e;background:#fef3c7;padding:6px;border-radius:4px;'>{html_lib.escape(dossier['note'])}</p>")

    for sec in dossier.get("sections") or []:
        parts.append(
            f"<h3 style='margin:10px 0 4px 0;color:#115e59;border-bottom:1px solid #cbd5e1;'>"
            f"{html_lib.escape(sec['title'])} <span style='font-size:10px;color:#64748b;'>({html_lib.escape(sec['theme'])})</span></h3>"
        )
        parts.append("<table style='border-collapse:collapse;width:100%;font-size:11px;'>")
        for row in sec["fields"][:25]:
            parts.append(
                "<tr>"
                f"<td style='padding:2px 6px;border-bottom:1px solid #e2e8f0;font-weight:600;width:55%;'>{html_lib.escape(str(row['label']))}</td>"
                f"<td style='padding:2px 6px;border-bottom:1px solid #e2e8f0;'>{html_lib.escape(str(row['value']))}</td>"
                "</tr>"
            )
        if len(sec["fields"]) > 25:
            parts.append(
                f"<tr><td colspan='2' style='color:#64748b;padding:2px 6px;'>... and {len(sec['fields']) - 25} more fields (use Export CSV for full table)</td></tr>"
            )
        parts.append("</table>")

    parts.append(
        "<p style='margin-top:12px;font-size:10px;color:#64748b;'>"
        "Source: CoRE Stack Public STAC Catalog (CC-BY-4.0 / CC-BY-SA-4.0). "
        "Respect Gram Sabha community consent and stewardship for primary local datasets."
        "</p></body></html>"
    )
    return "\n".join(parts)


def dossier_to_csv(dossier: Dict[str, Any]) -> str:
    """Export all sampled STAC Place Dossier indicators as a tidy spreadsheet-ready CSV."""
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["section", "theme", "field", "label", "value", "lat", "lon", "olc", "digipin", "mws_id"],
        lineterminator="\n",
    )
    writer.writeheader()
    loc = dossier.get("location") or {}
    base = {
        "lat": loc.get("lat", ""),
        "lon": loc.get("lon", ""),
        "olc": loc.get("olc", ""),
        "digipin": loc.get("digipin", ""),
        "mws_id": dossier.get("mws_id", ""),
    }
    for sec in dossier.get("sections") or []:
        for row in sec["fields"]:
            writer.writerow(
                {
                    "section": sec["title"],
                    "theme": sec["theme"],
                    "field": row["field"],
                    "label": row["label"],
                    "value": row["value"],
                    **base,
                }
            )
    return buf.getvalue().rstrip("\n")


def dossier_to_geojson(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Export the Place Dossier location + sampled geometries as a GeoJSON FeatureCollection."""
    loc = dossier.get("location") or {}
    features: List[Dict[str, Any]] = [
        {
            "type": "Feature",
            "id": dossier.get("mws_handle") or loc.get("cs_handle") or "query_point",
            "properties": {
                "kind": "dossier_query_point",
                "olc": loc.get("olc"),
                "digipin": loc.get("digipin"),
                "cs_handle": dossier.get("mws_handle") or loc.get("cs_handle"),
                "mws_id": dossier.get("mws_id"),
                "stac_block": (dossier.get("stac_block") or {}).get("block"),
            },
            "geometry": {"type": "Point", "coordinates": [loc.get("lon"), loc.get("lat")]},
        }
    ]
    for sec in dossier.get("sections") or []:
        if sec.get("geometry"):
            features.append(
                {
                    "type": "Feature",
                    "id": sec["layer_key"],
                    "properties": {"_stac_layer": sec["layer_key"], "_title": sec["title"], **sec["raw_properties"]},
                    "geometry": sec["geometry"],
                }
            )
    return {"type": "FeatureCollection", "features": features}
