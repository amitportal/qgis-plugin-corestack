"""CoRE Stack Inspector: instant pixel & polygon/line/point inspection of loaded QGIS layers.

Supports both canonical CoRE Stack layers AND any brand-new future STAC raster or vector layer:
  1. Raster layers: samples exact pixel + live QGIS renderer class/color + STAC classification:classes
     + local 3x3 neighborhood stats for continuous rasters + automatic multi-year pixel trajectories.
  2. Vector layers: queries containing polygons (or lines/points within pixel tolerance), preserves
     exact QgsGeometry for canvas highlighting, decodes wide & serialized-JSON CoRE Stack attributes
     into plain-English insights, hydrological budgets, Antyodaya scorecards, and Base64 PNG charts,
     and suppresses raw date/JSON-blob columns from the compact attribute summary table.
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRaster,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .core import (
    build_corestack_handle,
    build_pixel_trajectory,
    decode_vector_feature,
    extract_mws_uid,
    extract_year_from_layer_name,
    find_enclosing_stac_blocks,
    html_chart_img,
    html_drought_timeline,
    html_horizontal_bars,
    infer_corestack_layer_key,
    interpret_raster_value,
    render_bar_trend_png_base64,
    render_sparkline_png_base64,
    resolve_field_alias,
    synthesize_site_takeaways,
)

_LOG = logging.getLogger(__name__)

_RAW_SERIES_COL_RE = re.compile(
    r"^(?:20\d{2}[-_]\d{2}|(?:k|kr|krz|area)_\d{2}-\d{2}|.+_(?:19|20)\d{2})$",
    re.IGNORECASE,
)


def _layer_custom_prop(layer, key: str) -> str:
    if hasattr(layer, "customProperty"):
        try:
            val = layer.customProperty(key, "")
            return str(val or "").strip()
        except Exception as exc:
            _LOG.debug("Could not read customProperty %s: %s", key, exc)
    return ""


def _layer_custom_json(layer, key: str) -> Any:
    raw = _layer_custom_prop(layer, key)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _renderer_class_for_value(layer: QgsRasterLayer, value: float) -> Tuple[str, str]:
    """Read exact class label & #rrggbb color from the live QGIS raster renderer if available."""
    try:
        rend = layer.renderer()
        if rend is None:
            return ("", "")
        if hasattr(rend, "classes"):
            ival = int(round(value))
            for cls in rend.classes():
                if int(round(cls.value)) == ival:
                    col_hex = cls.color.name() if hasattr(cls.color, "name") else ""
                    return (str(cls.label or "").strip(), col_hex)
        if hasattr(rend, "shader") and rend.shader() is not None:
            fn = rend.shader().rasterShaderFunction()
            if fn is not None and hasattr(fn, "colorRampItemList"):
                items = fn.colorRampItemList()
                best = None
                for item in items:
                    if value <= item.value:
                        best = item
                        break
                if best is None and items:
                    best = items[-1]
                if best is not None:
                    col_hex = best.color.name() if hasattr(best.color, "name") else ""
                    return (str(best.label or "").strip(), col_hex)
    except Exception as exc:
        _LOG.debug("Renderer class lookup skipped: %s", exc)
    return ("", "")


def _sample_raster_at_point(layer: QgsRasterLayer, pt_layer_crs: QgsPointXY) -> Optional[float]:
    dp = layer.dataProvider() if hasattr(layer, "dataProvider") else None
    if dp is None:
        return None
    if hasattr(dp, "sample"):
        try:
            res = dp.sample(pt_layer_crs, 1)
            if isinstance(res, tuple) and len(res) >= 2:
                val, ok = res[0], res[1]
                if ok and val is not None and math.isfinite(float(val)):
                    return float(val)
        except Exception as exc:
            _LOG.debug("Raster dp.sample failed: %s", exc)
    if hasattr(dp, "identify") and hasattr(QgsRaster, "IdentifyFormat"):
        try:
            ident = dp.identify(pt_layer_crs, QgsRaster.IdentifyFormat.IdentifyFormatValue)
            if ident is not None and ident.isValid():
                vals = ident.results()
                if vals:
                    first_val = next(iter(vals.values()))
                    if first_val is not None and math.isfinite(float(first_val)):
                        return float(first_val)
        except Exception as exc:
            _LOG.debug("Raster dp.identify failed: %s", exc)
    return None


def _sample_local_neighborhood(layer: QgsRasterLayer, pt: QgsPointXY) -> Optional[Dict[str, float]]:
    """Sample a tiny 3x3 neighborhood around continuous raster clicks for local context."""
    try:
        dx = float(layer.rasterUnitsPerPixelX()) if hasattr(layer, "rasterUnitsPerPixelX") else 0.0
        dy = float(layer.rasterUnitsPerPixelY()) if hasattr(layer, "rasterUnitsPerPixelY") else 0.0
        if dx <= 0 or dy <= 0:
            return None
        vals: List[float] = []
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                v = _sample_raster_at_point(layer, QgsPointXY(pt.x() + ox * dx, pt.y() + oy * dy))
                if v is not None:
                    vals.append(v)
        if len(vals) >= 3:
            return {
                "min": round(min(vals), 2),
                "mean": round(sum(vals) / len(vals), 2),
                "max": round(max(vals), 2),
            }
    except Exception as exc:
        _LOG.debug("3x3 neighborhood sampling skipped: %s", exc)
    return None


def _iter_project_layers(project: QgsProject, visible_only: bool) -> List[Any]:
    layers: List[Any] = []
    root = project.layerTreeRoot() if hasattr(project, "layerTreeRoot") else None
    if root is not None and hasattr(root, "layerOrder"):
        for lyr in root.layerOrder():
            if lyr is None:
                continue
            if visible_only and hasattr(root, "findLayer"):
                node = root.findLayer(lyr.id())
                if node is not None and hasattr(node, "isVisible") and not node.isVisible():
                    continue
            layers.append(lyr)
    if not layers and hasattr(project, "mapLayers"):
        layers = list(project.mapLayers().values())
    return layers


def _safe_qgis_value(val: Any) -> Any:
    if val is None:
        return None
    if hasattr(val, "isNull") and callable(val.isNull):
        try:
            if val.isNull():
                return None
        except Exception as exc:
            _LOG.debug("isNull check skipped: %s", exc)
    if isinstance(val, (int, float, str, bool)):
        return val
    return str(val)


def _should_hide_in_compact_table(raw_field_name: str, val: Any) -> bool:
    """Keep the compact Inspector table clean by suppressing 200+ date/year cols & JSON blobs."""
    if raw_field_name.lower() in ("geom", "the_geom", "geometry", "system:index"):
        return True
    if _RAW_SERIES_COL_RE.match(raw_field_name):
        return True
    if isinstance(val, str):
        s = val.strip()
        if (s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]")):
            return True
    return False


def inspect_loaded_qgis_layers(
    iface,
    wgs_lat: float,
    wgs_lon: float,
    *,
    stac_index: Optional[Dict[str, Any]] = None,
    metadata_registry: Optional[Dict[str, Any]] = None,
    visible_only: bool = True,
    pixel_tolerance: int = 10,
) -> Dict[str, Any]:
    """Inspect every loaded raster pixel and vector polygon/line/point at (wgs_lat, wgs_lon)."""
    project = QgsProject.instance()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    click_wgs = QgsPointXY(float(wgs_lon), float(wgs_lat))

    canvas = iface.mapCanvas() if iface and hasattr(iface, "mapCanvas") else None
    map_units_per_px = float(canvas.mapUnitsPerPixel()) if (canvas and hasattr(canvas, "mapUnitsPerPixel")) else 0.0001
    canvas_crs = (
        canvas.mapSettings().destinationCrs()
        if (canvas and hasattr(canvas, "mapSettings"))
        else wgs84
    )

    raster_hits: List[Dict[str, Any]] = []
    vector_hits: List[Dict[str, Any]] = []
    multiyear_rasters: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for layer in _iter_project_layers(project, visible_only=visible_only):
        if hasattr(layer, "isValid") and not layer.isValid():
            continue
        lname = layer.name() if hasattr(layer, "name") else str(layer)
        layer_crs = layer.crs() if hasattr(layer, "crs") else wgs84
        pt_in_layer = click_wgs
        if layer_crs is not None and layer_crs.isValid() and layer_crs.authid() != "EPSG:4326":
            try:
                pt_in_layer = QgsCoordinateTransform(wgs84, layer_crs, project).transform(click_wgs)
            except Exception as exc:
                _LOG.debug("CRS transform skipped for %s: %s", lname, exc)
                continue

        # --- RASTER LAYER ---
        if isinstance(layer, QgsRasterLayer):
            prov_type = layer.providerType() if hasattr(layer, "providerType") else ""
            if prov_type in ("wms", "xyz") and "geoserver.core-stack.org" not in (
                layer.source() if hasattr(layer, "source") else ""
            ):
                continue
            raw_val = _sample_raster_at_point(layer, pt_in_layer)
            if raw_val is None:
                continue
            custom_key = _layer_custom_prop(layer, "corestack/layer_key")
            custom_year = _layer_custom_prop(layer, "corestack/year")
            stac_classes = _layer_custom_json(layer, "corestack/classification_json")
            stac_desc = _layer_custom_prop(layer, "corestack/description")
            lkey = infer_corestack_layer_key(lname, custom_key=custom_key)
            yr = extract_year_from_layer_name(lname, custom_year=custom_year)
            r_label, r_color = _renderer_class_for_value(layer, raw_val)
            decoded = interpret_raster_value(
                lkey,
                raw_val,
                renderer_label=r_label,
                renderer_color=r_color,
                stac_classes=stac_classes if isinstance(stac_classes, list) else None,
                stac_description=stac_desc,
            )
            nbr = None if decoded.get("categorical") else _sample_local_neighborhood(layer, pt_in_layer)
            hit = {
                "layer_id": layer.id(),
                "layer_name": lname,
                "year": yr,
                "neighborhood": nbr,
                **decoded,
            }
            raster_hits.append(hit)
            if yr:
                multiyear_rasters.setdefault(lkey, {})[yr] = hit

        # --- VECTOR LAYER ---
        elif isinstance(layer, QgsVectorLayer):
            geom_type = (
                layer.geometryType() if hasattr(layer, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
            )
            tol = 0.00001
            if geom_type != QgsWkbTypes.GeometryType.PolygonGeometry:
                tol_canvas = max(map_units_per_px * pixel_tolerance, 0.0005)
                if layer_crs is not None and canvas_crs is not None and layer_crs.authid() != canvas_crs.authid():
                    try:
                        p_c = QgsCoordinateTransform(wgs84, canvas_crs, project).transform(click_wgs)
                        rect_c = QgsRectangle(p_c.x() - tol_canvas, p_c.y() - tol_canvas, p_c.x() + tol_canvas, p_c.y() + tol_canvas)
                        rect_l = QgsCoordinateTransform(canvas_crs, layer_crs, project).transformBoundingBox(rect_c)
                    except Exception:
                        rect_l = QgsRectangle(pt_in_layer.x() - 0.002, pt_in_layer.y() - 0.002, pt_in_layer.x() + 0.002, pt_in_layer.y() + 0.002)
                else:
                    rect_l = QgsRectangle(pt_in_layer.x() - tol_canvas, pt_in_layer.y() - tol_canvas, pt_in_layer.x() + tol_canvas, pt_in_layer.y() + tol_canvas)
            else:
                rect_l = QgsRectangle(pt_in_layer.x() - tol, pt_in_layer.y() - tol, pt_in_layer.x() + tol, pt_in_layer.y() + tol)

            click_geom_layer = QgsGeometry.fromPointXY(pt_in_layer)
            req = QgsFeatureRequest().setFilterRect(rect_l)
            matched_feat = None
            for feat in layer.getFeatures(req):
                g = feat.geometry()
                if g is None or g.isEmpty():
                    continue
                if geom_type == QgsWkbTypes.GeometryType.PolygonGeometry:
                    if hasattr(g, "contains") and g.contains(click_geom_layer):
                        matched_feat = feat
                        break
                    elif not hasattr(g, "contains"):
                        matched_feat = feat
                        break
                else:
                    if hasattr(g, "intersects") and g.intersects(QgsGeometry.fromRect(rect_l)):
                        matched_feat = feat
                        break
                    elif not hasattr(g, "intersects"):
                        matched_feat = feat
                        break

            if matched_feat is None:
                continue

            fields = list(layer.fields())
            field_names = [f.name() for f in fields]
            attrs = matched_feat.attributes()
            props = {
                field_names[i]: _safe_qgis_value(attrs[i])
                for i in range(min(len(field_names), len(attrs)))
            }
            custom_key = _layer_custom_prop(layer, "corestack/layer_key")
            table_cols = _layer_custom_json(layer, "corestack/table_columns_json")
            lkey = infer_corestack_layer_key(lname, field_names=field_names, custom_key=custom_key)
            decoded = decode_vector_feature(
                lkey, props, table_columns=table_cols if isinstance(table_cols, list) else None
            )
            aliased_rows: List[Tuple[str, str, Any]] = []
            for idx, fname in enumerate(field_names):
                val = props.get(fname)
                if val in (None, "", "NA"):
                    continue
                if _should_hide_in_compact_table(fname, val):
                    continue
                qgis_alias = layer.attributeAlias(idx) if hasattr(layer, "attributeAlias") else ""
                lbl = qgis_alias or resolve_field_alias(
                    fname,
                    table_columns=table_cols if isinstance(table_cols, list) else None,
                    metadata_registry=metadata_registry,
                )
                aliased_rows.append((fname, lbl, val))

            mws_uid = extract_mws_uid(props)
            geom_label = "Polygon" if geom_type == QgsWkbTypes.GeometryType.PolygonGeometry else (
                "Line" if geom_type == QgsWkbTypes.GeometryType.LineGeometry else "Point"
            )
            vector_hits.append(
                {
                    "layer_id": layer.id(),
                    "layer_name": lname,
                    "layer_key": lkey,
                    "feature_id": matched_feat.id() if hasattr(matched_feat, "id") else None,
                    "geometry": matched_feat.geometry(),
                    "layer_crs": layer_crs,
                    "geometry_kind": geom_label,
                    "mws_uid": mws_uid,
                    "properties": props,
                    "aliased_rows": aliased_rows,
                    "decoded": decoded,
                }
            )

    trajectories: Dict[str, Dict[str, Any]] = {}
    for lkey, yr_map in multiyear_rasters.items():
        traj = build_pixel_trajectory(yr_map)
        if traj.get("has_trajectory"):
            trajectories[lkey] = traj

    takeaways = synthesize_site_takeaways(raster_hits, vector_hits)
    enclosing_blocks = find_enclosing_stac_blocks(wgs_lat, wgs_lon, stac_index or {}, max_results=2)
    codes = build_corestack_handle("PT", wgs_lat, wgs_lon)
    primary_mws_uid = next((v["mws_uid"] for v in vector_hits if v.get("mws_uid")), None)

    return {
        "lat": round(float(wgs_lat), 6),
        "lon": round(float(wgs_lon), 6),
        "olc": codes["olc"],
        "digipin": codes["digipin"],
        "mws_uid": primary_mws_uid,
        "enclosing_block": enclosing_blocks[0] if enclosing_blocks else None,
        "raster_hits": raster_hits,
        "raster_trajectories": trajectories,
        "vector_hits": vector_hits,
        "takeaways": takeaways,
    }


def render_inspector_html(result: Dict[str, Any]) -> str:
    """Render a crisp, meaning-first CoRE Stack Inspector HTML report with inline Base64 PNG charts."""
    raster_hits = result.get("raster_hits") or []
    vector_hits = result.get("vector_hits") or []
    trajectories = result.get("raster_trajectories") or {}
    takeaways = result.get("takeaways") or {}
    blk = result.get("enclosing_block")

    parts: List[str] = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;margin:2px;'>",
    ]

    blk_str = (
        f"{blk['block'].replace('_', ' ').title()}, {blk['district'].replace('_', ' ').title()}, "
        f"{blk['state'].replace('_', ' ').title()}"
        if blk
        else f"Point ({result['lat']:.5f}, {result['lon']:.5f})"
    )
    mws_badge = (
        f" &nbsp;<span style='background:#0f4c5c;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;'>"
        f"MWS {html_lib.escape(str(result['mws_uid']))}</span>"
        if result.get("mws_uid")
        else ""
    )
    parts.append(
        f"<div style='background:#f0fdfa;border-left:4px solid #0f766e;padding:6px 8px;margin-bottom:8px;'>"
        f"<div style='font-size:13px;font-weight:700;color:#0f4c5c;'>{html_lib.escape(blk_str)}{mws_badge}</div>"
        f"<div style='font-size:10px;color:#475569;margin-top:2px;'>"
        f"Inspected {len(raster_hits)} raster pixel(s) &amp; {len(vector_hits)} vector feature(s) at "
        f"{result['lat']:.5f}°N, {result['lon']:.5f}°E</div></div>"
    )

    if not raster_hits and not vector_hits:
        parts.append(
            "<div style='background:#fffbeb;border:1px solid #f59e0b;border-radius:4px;padding:8px;margin-bottom:8px;'>"
            "<b>No CoRE Stack layers loaded at this click point yet.</b><br/>"
            "Use <b>Load Core Watershed Layers Here</b> below (or load layers from the <i>Layers</i> tab), "
            "then click anywhere on the map to inspect pixel meanings and polygon diagnostics instantly.</div>"
        )
    else:
        stresses = takeaways.get("stresses") or []
        bullets = takeaways.get("bullets") or []
        if stresses or bullets:
            stress_html = ""
            if stresses:
                badges = " ".join(
                    f"<span style='background:#fee2e2;color:#991b1b;padding:1px 6px;border-radius:3px;font-size:10px;font-weight:600;'>"
                    f"&#9888; {html_lib.escape(s)}</span>"
                    for s in stresses
                )
                stress_html = f"<div style='margin-bottom:5px;'>{badges}</div>"
            bullet_html = "".join(f"<li style='margin-bottom:3px;'>{html_lib.escape(b)}</li>" for b in bullets)
            parts.append(
                "<div style='background:#f8fafc;border:1px solid #cbd5e1;border-radius:5px;padding:7px;margin-bottom:8px;'>"
                "<div style='font-weight:700;color:#0f4c5c;margin-bottom:4px;'>Site Diagnosis &amp; Planning Meaning</div>"
                f"{stress_html}<ul style='margin:0 0 0 16px;padding:0;font-size:11px;'>{bullet_html}</ul></div>"
            )

    # 2. Raster Pixels at This Point
    if raster_hits:
        parts.append(
            "<h3 style='margin:8px 0 4px 0;color:#0f4c5c;border-bottom:1px solid #cbd5e1;'>"
            "Raster Pixel Properties at Clicked Point</h3>"
        )
        for rh in raster_hits:
            swatch = (
                f"<span style='display:inline-block;width:11px;height:11px;background:{html_lib.escape(rh['color'])};"
                "border:1px solid #334155;margin-right:5px;'>&nbsp;&nbsp;</span>"
            )
            nbr = rh.get("neighborhood")
            nbr_note = (
                f" <span style='font-size:10px;color:#64748b;'>(3×3 local avg: {nbr['mean']}, range {nbr['min']}–{nbr['max']})</span>"
                if nbr
                else ""
            )
            meaning_p = (
                f"<div style='font-size:11px;color:#334155;margin-top:2px;'>{html_lib.escape(rh['meaning'])}</div>"
                if rh.get("meaning")
                else ""
            )
            parts.append(
                "<div style='padding:4px 6px;margin-bottom:4px;border-bottom:1px solid #e2e8f0;'>"
                f"<div><b>{html_lib.escape(rh['layer_name'])}</b>: {swatch}"
                f"<span style='font-weight:600;'>{html_lib.escape(rh['display_value'])}</span>{nbr_note}</div>"
                f"{meaning_p}</div>"
            )
        for lkey, traj in trajectories.items():
            steps_html = " &rarr; ".join(
                f"<span style='background:{html_lib.escape(c)};color:#111;padding:0 4px;border-radius:2px;font-size:10px;'>"
                f"{html_lib.escape(yr)}: {html_lib.escape(cls)}</span>"
                for yr, cls, c in traj["steps"]
            )
            parts.append(
                "<div style='background:#f1f5f9;padding:5px 7px;border-radius:4px;margin:4px 0 8px 0;'>"
                f"<b>Multi-Year Pixel Trajectory ({html_lib.escape(lkey.replace('_', ' ').title())}):</b> "
                f"{html_lib.escape(traj['summary'])}<br/>{steps_html}</div>"
            )

    # 3. Vector Polygons / Lines / Points at This Location
    if vector_hits:
        parts.append(
            "<h3 style='margin:10px 0 4px 0;color:#0f4c5c;border-bottom:1px solid #cbd5e1;'>"
            "Intersecting Polygons &amp; Vector Features</h3>"
        )
        for vh in vector_hits:
            parts.append(
                f"<div style='background:#ffffff;border:1px solid #e2e8f0;border-radius:5px;padding:6px 8px;margin-bottom:8px;'>"
                f"<div style='font-weight:700;color:#115e59;'>{html_lib.escape(vh['layer_name'])} "
                f"<span style='font-size:10px;color:#64748b;'>({html_lib.escape(vh['geometry_kind'])})</span></div>"
            )
            dec = vh.get("decoded")
            if dec:
                if dec.get("verdict"):
                    parts.append(
                        f"<div style='font-size:11px;margin:3px 0 5px 0;color:#0f172a;'>{html_lib.escape(dec['verdict'])}</div>"
                    )
                kind = dec.get("kind")
                if kind == "water_balance":
                    if dec.get("annual_series"):
                        vals = [v for _, v in dec["annual_series"]]
                        yrs = [y.replace("_", "-") for y, _ in dec["annual_series"]]
                        unit = dec.get("annual_metric_unit", "m")
                        b64 = render_bar_trend_png_base64(vals)
                        parts.append(
                            html_chart_img(b64, f"Annual net groundwater change ({unit}, {yrs[0]} to {yrs[-1]})")
                        )
                    if dec.get("annual_budget_rows"):
                        parts.append(
                            "<table style='width:100%;border-collapse:collapse;font-size:10px;margin:4px 0;background:#f8fafc;'>"
                            "<tr style='background:#e2e8f0;color:#0f172a;'>"
                            "<th style='padding:2px 3px;text-align:left;'>Year</th>"
                            "<th style='padding:2px 3px;text-align:right;'>Rain</th>"
                            "<th style='padding:2px 3px;text-align:right;'>Runoff</th>"
                            "<th style='padding:2px 3px;text-align:right;'>ET</th>"
                            "<th style='padding:2px 3px;text-align:right;'>ΔG</th>"
                            "<th style='padding:2px 3px;text-align:right;'>Well</th></tr>"
                        )
                        for r in dec["annual_budget_rows"][-6:]:
                            p_s = f"{r['precip_mm']:.0f}" if r["precip_mm"] is not None else "—"
                            ro_s = f"{r['runoff_mm']:.0f}" if r["runoff_mm"] is not None else "—"
                            et_s = f"{r['et_mm']:.0f}" if r["et_mm"] is not None else "—"
                            dg_s = f"{r['delta_g_mm']:+.0f}" if r["delta_g_mm"] is not None else "—"
                            wd_s = f"{r['well_depth_m']:+.1f}m" if r["well_depth_m"] is not None else "—"
                            parts.append(
                                f"<tr><td style='padding:1px 3px;border-top:1px solid #e2e8f0;'>{html_lib.escape(r['year'])}</td>"
                                f"<td style='padding:1px 3px;border-top:1px solid #e2e8f0;text-align:right;'>{p_s}</td>"
                                f"<td style='padding:1px 3px;border-top:1px solid #e2e8f0;text-align:right;'>{ro_s}</td>"
                                f"<td style='padding:1px 3px;border-top:1px solid #e2e8f0;text-align:right;'>{et_s}</td>"
                                f"<td style='padding:1px 3px;border-top:1px solid #e2e8f0;text-align:right;'>{dg_s}</td>"
                                f"<td style='padding:1px 3px;border-top:1px solid #e2e8f0;text-align:right;font-weight:600;'>{wd_s}</td></tr>"
                            )
                        parts.append("</table>")
                    if dec.get("cumulative_g_series") and len(dec["cumulative_g_series"]) >= 2:
                        vals = [v for _, v in dec["cumulative_g_series"]]
                        b64 = render_sparkline_png_base64(vals, line_color="#0f766e", zero_line=True)
                        parts.append(
                            html_chart_img(
                                b64,
                                f"Cumulative groundwater balance G (mm, {dec['cumulative_g_series'][0][0]} to {dec['cumulative_g_series'][-1][0]})",
                            )
                        )
                    elif dec.get("fortnightly_series") and len(dec["fortnightly_series"]) >= 2:
                        vals = [v for _, v in dec["fortnightly_series"]]
                        b64 = render_sparkline_png_base64(vals, line_color="#0284c7")
                        parts.append(
                            html_chart_img(
                                b64,
                                f"Fortnightly ΔG water balance ({dec['fortnightly_series'][0][0]} to {dec['fortnightly_series'][-1][0]})",
                            )
                        )
                elif kind == "lulc_cropping":
                    if dec.get("latest_breakdown"):
                        parts.append(html_horizontal_bars(dec["latest_breakdown"], unit=" ha"))
                    if len(dec.get("ci_series") or []) >= 2:
                        vals = [v for _, v in dec["ci_series"]]
                        b64 = render_sparkline_png_base64(vals, line_color="#15803d", zero_line=False)
                        parts.append(
                            html_chart_img(
                                b64,
                                f"Cropping Intensity trend ({dec['ci_series'][0][0]}–{dec['ci_series'][-1][0]})",
                            )
                        )
                elif kind == "drought" and dec.get("timeline"):
                    parts.append(html_drought_timeline(dec["timeline"]))
                elif kind == "terrain" and dec.get("bars"):
                    parts.append(html_horizontal_bars(dec["bars"], unit=" ha"))
                elif kind == "antyodaya" and dec.get("bars"):
                    parts.append(html_horizontal_bars(dec["bars"], unit="%"))
                elif kind == "village" and len(dec.get("adi_series") or []) >= 2:
                    vals = [v for _, v in dec["adi_series"]]
                    b64 = render_bar_trend_png_base64(vals, pos_color="#0f766e")
                    parts.append(
                        html_chart_img(
                            b64,
                            f"Asset Development Index ({dec['adi_series'][0][0]}–{dec['adi_series'][-1][0]})",
                        )
                    )
                elif kind == "waterbody" and dec.get("seasons"):
                    vals = [s[2] for s in dec["seasons"]]
                    b64 = render_bar_trend_png_base64(vals, pos_color="#0284c7")
                    parts.append(
                        html_chart_img(
                            b64,
                            f"Kharif+Rabi surface water retention ({dec['seasons'][0][0]}–{dec['seasons'][-1][0]})",
                        )
                    )
                elif kind == "generic_timeseries" and dec.get("series"):
                    vals = [v for _, v in dec["series"]]
                    b64 = render_sparkline_png_base64(vals, line_color="#0f766e", zero_line=False)
                    parts.append(
                        html_chart_img(
                            b64,
                            f"{dec['metric_name']} ({dec['series'][0][0]}–{dec['series'][-1][0]})",
                        )
                    )

            # Compact attribute summary (top 12 clean non-series, non-JSON aliased attributes)
            display_rows = (vh.get("aliased_rows") or [])[:12]
            if display_rows:
                parts.append("<table style='width:100%;border-collapse:collapse;font-size:10.5px;margin-top:4px;'>")
                for _raw_name, lbl, val in display_rows:
                    val_str = f"{val:.3f}" if isinstance(val, float) else str(val)
                    if len(val_str) > 90:
                        val_str = val_str[:87] + "..."
                    parts.append(
                        "<tr>"
                        f"<td style='padding:1px 4px;border-top:1px solid #f1f5f9;color:#475569;width:54%;'>{html_lib.escape(str(lbl))}</td>"
                        f"<td style='padding:1px 4px;border-top:1px solid #f1f5f9;font-weight:600;'>{html_lib.escape(val_str)}</td>"
                        "</tr>"
                    )
                parts.append("</table>")
            parts.append("</div>")

    parts.append(
        "<div style='margin-top:8px;padding-top:5px;border-top:1px solid #e2e8f0;font-size:10px;color:#64748b;'>"
        f"Coords: {result['lat']:.5f}, {result['lon']:.5f} &middot; "
        f"Plus Code: {html_lib.escape(str(result.get('olc') or ''))} &middot; "
        f"DIGIPIN: {html_lib.escape(str(result.get('digipin') or 'N/A'))}</div>"
    )
    parts.append("</body></html>")
    return "\n".join(parts)
