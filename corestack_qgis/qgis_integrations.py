"""Native PyQGIS desktop integrations for CoRE Stack Explorer.

Harnesses QGIS desktop capabilities directly on loaded CoRE Stack & user layers:
  1. Custom AOI / Polygon Zonal Landscape & CLART Breakdown (fast spatial index + future STAC raster support)
  2. All-Geometry Styled Memory Layer Builder with in-place replacement (zero duplicate analytical layers)
  3. Programmable NRM Presets + Custom Multi-Layer Raster Suitability Mapper
  4. Interactive Vector Indicator Explorer, Distribution Histogram, 1-Click Choropleth & Extreme Selector
  5. Native QGIS Temporal Controller Configuration (QgsDateTimeRange for 2017-2026 agricultural years)
  6. Print-Ready Watershed Planning Map Layout Composer (Qt5/Qt6 safe + vectorized CoRE Stack logo)
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import qgis.core as _qgis_core
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDateTimeRange,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsRendererCategory,
    QgsRendererRange,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime, QVariant
from qgis.PyQt.QtGui import QColor, QFont

from .core import (
    NRM_SUITABILITY_PRESETS,
    analyze_mws_inflow_outflow,
    compute_custom_raster_rule_grid,
    compute_nrm_suitability_grid,
    compute_numeric_distribution,
    extract_fortnightly_water_balance_series,
    extract_waterbody_seasonal_series,
    extract_year_from_layer_name,
    html_chart_img,
    html_horizontal_bars,
    infer_corestack_layer_key,
    interpret_raster_value,
    orient_channels_downhill,
    render_histogram_png_base64,
    render_sparkline_png_base64,
    sample_flow_elevation_profile,
    simulate_dem_surface_flow_field,
    trace_dem_raindrop_path,
    trace_drainage_stream_network,
)
from .styling import apply_canal_flow_style, apply_river_flow_style, make_directional_arrow_line_symbol

_CHOROPLETH_RAMP = ("#eff3ff", "#bdd7e7", "#6baed6", "#3182bd", "#08519c")
_LOG = logging.getLogger(__name__)


def _approx_pixel_area_ha(dx_deg: float, dy_deg: float, lat_deg: float) -> float:
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = m_per_deg_lat * max(0.05, math.cos(math.radians(lat_deg)))
    area_m2 = abs(dx_deg) * m_per_deg_lon * abs(dy_deg) * m_per_deg_lat
    return area_m2 / 10_000.0


def _sample_raster_grid_for_extent(
    layer: QgsRasterLayer,
    extent_wgs84: QgsRectangle,
    cols: int,
    rows: int,
) -> List[List[Optional[float]]]:
    """Read an aligned (rows x cols) float grid over extent_wgs84 via native C++ QgsRasterBlock."""
    project = QgsProject.instance()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    layer_crs = layer.crs() if hasattr(layer, "crs") else wgs84
    rect_l = extent_wgs84
    if layer_crs is not None and layer_crs.isValid() and layer_crs.authid() != "EPSG:4326":
        rect_l = QgsCoordinateTransform(wgs84, layer_crs, project).transformBoundingBox(extent_wgs84)

    dp = layer.dataProvider()
    grid: List[List[Optional[float]]] = [[None] * cols for _ in range(rows)]
    if dp is None:
        return grid

    if hasattr(dp, "block"):
        try:
            blk = dp.block(1, rect_l, cols, rows)
            if blk is not None and blk.isValid():
                for r in range(rows):
                    for c in range(cols):
                        if hasattr(blk, "isNoData") and blk.isNoData(r, c):
                            continue
                        val = blk.value(r, c)
                        if val is not None and math.isfinite(float(val)):
                            grid[r][c] = float(val)
                return grid
        except Exception as exc:
            _LOG.debug("Raster block read fallback to sample(): %s", exc)

    if hasattr(dp, "sample"):
        dx = rect_l.width() / float(max(1, cols))
        dy = rect_l.height() / float(max(1, rows))
        for r in range(rows):
            y = rect_l.yMaximum() - (r + 0.5) * dy
            for c in range(cols):
                x = rect_l.xMinimum() + (c + 0.5) * dx
                val, ok = dp.sample(QgsPointXY(x, y), 1)
                if ok and val is not None and math.isfinite(float(val)):
                    grid[r][c] = float(val)
    return grid


def _read_layer_stac_classes(layer) -> Optional[List[Dict[str, Any]]]:
    if not hasattr(layer, "customProperty"):
        return None
    raw = layer.customProperty("corestack/classification_json", "")
    if not raw:
        return None
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, list) else None
    except Exception:
        return None


def compute_polygon_aoi_breakdown_qgis(
    aoi_layer: QgsVectorLayer,
    *,
    selected_only: bool = False,
    grid_max_dim: int = 160,
) -> Dict[str, Any]:
    """Compute hectare & % breakdowns of all loaded CoRE Stack rasters + vectors inside any QGIS polygon layer."""
    project = QgsProject.instance()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    aoi_crs = aoi_layer.crs() if hasattr(aoi_layer, "crs") else wgs84
    xform = (
        QgsCoordinateTransform(aoi_crs, wgs84, project)
        if (aoi_crs is not None and aoi_crs.isValid() and aoi_crs.authid() != "EPSG:4326")
        else None
    )

    feats = (
        list(aoi_layer.selectedFeatures())
        if (selected_only and hasattr(aoi_layer, "selectedFeatures"))
        else list(aoi_layer.getFeatures())
    )
    if not feats:
        raise ValueError("No features found in the selected AOI polygon layer.")

    geoms: List[QgsGeometry] = []
    for f in feats:
        g = QgsGeometry(f.geometry())
        if g.isEmpty():
            continue
        if xform is not None and hasattr(g, "transform"):
            g.transform(xform)
        geoms.append(g)
    if not geoms:
        raise ValueError("AOI layer contains no valid polygon geometries.")

    union_geom = QgsGeometry.unaryUnion(geoms) if hasattr(QgsGeometry, "unaryUnion") and len(geoms) > 1 else geoms[0]
    bbox = union_geom.boundingBox()
    width_deg = max(1e-6, bbox.width())
    height_deg = max(1e-6, bbox.height())
    aspect = width_deg / height_deg
    if aspect >= 1.0:
        cols = grid_max_dim
        rows = max(16, int(round(grid_max_dim / aspect)))
    else:
        rows = grid_max_dim
        cols = max(16, int(round(grid_max_dim * aspect)))

    dx = width_deg / float(cols)
    dy = height_deg / float(rows)
    center_lat = (bbox.yMinimum() + bbox.yMaximum()) / 2.0
    cell_ha = _approx_pixel_area_ha(dx, dy, center_lat)

    engine = None
    if hasattr(QgsGeometry, "createGeometryEngine") and hasattr(union_geom, "constGet"):
        try:
            engine = QgsGeometry.createGeometryEngine(union_geom.constGet())
            engine.prepareGeometry()
        except Exception:
            engine = None

    mask: List[List[bool]] = [[False] * cols for _ in range(rows)]
    inside_cells = 0
    for r in range(rows):
        y = bbox.yMaximum() - (r + 0.5) * dy
        for c in range(cols):
            x = bbox.xMinimum() + (c + 0.5) * dx
            pt_geom = QgsGeometry.fromPointXY(QgsPointXY(x, y))
            is_in = (
                engine.contains(pt_geom.constGet())
                if (engine is not None and hasattr(pt_geom, "constGet"))
                else (union_geom.contains(pt_geom) if hasattr(union_geom, "contains") else True)
            )
            if is_in:
                mask[r][c] = True
                inside_cells += 1

    aoi_area_ha = round(inside_cells * cell_ha, 2)
    raster_summaries: List[Dict[str, Any]] = []
    vector_summaries: List[Dict[str, Any]] = []

    all_layers = list(project.mapLayers().values()) if hasattr(project, "mapLayers") else []
    for lyr in all_layers:
        if lyr is None or lyr.id() == aoi_layer.id():
            continue
        lname = lyr.name()
        ckey = lyr.customProperty("corestack/layer_key", "") if hasattr(lyr, "customProperty") else ""

        if isinstance(lyr, QgsRasterLayer):
            prov_type = lyr.providerType() if hasattr(lyr, "providerType") else ""
            if prov_type in ("wms", "xyz"):
                continue
            lkey = infer_corestack_layer_key(lname, custom_key=str(ckey or ""))
            stac_classes = _read_layer_stac_classes(lyr)
            grid = _sample_raster_grid_for_extent(lyr, bbox, cols, rows)
            sample_vals: List[float] = [
                grid[r][c]
                for r in range(rows)
                for c in range(cols)
                if mask[r][c] and grid[r][c] is not None
            ]
            if not sample_vals:
                continue

            first_interp = interpret_raster_value(lkey, sample_vals[0], stac_classes=stac_classes)
            if first_interp["categorical"]:
                counts_by_cls: Dict[int, int] = {}
                for v in sample_vals:
                    iv = int(round(v))
                    if iv == 0:
                        continue
                    counts_by_cls[iv] = counts_by_cls.get(iv, 0) + 1
                total_valid = sum(counts_by_cls.values()) or 1
                classes_out = []
                for iv, cnt in sorted(counts_by_cls.items(), key=lambda kv: -kv[1]):
                    meta = interpret_raster_value(lkey, float(iv), stac_classes=stac_classes)
                    classes_out.append(
                        {
                            "class_value": iv,
                            "class_name": meta["class_name"],
                            "color": meta["color"],
                            "area_ha": round(cnt * cell_ha, 2),
                            "percent": round(100.0 * cnt / total_valid, 1),
                        }
                    )
                raster_summaries.append(
                    {
                        "layer_name": lname,
                        "layer_key": lkey,
                        "kind": "categorical",
                        "classes": classes_out,
                    }
                )
            else:
                raster_summaries.append(
                    {
                        "layer_name": lname,
                        "layer_key": lkey,
                        "kind": "continuous",
                        "unit": first_interp.get("unit", ""),
                        "mean": round(sum(sample_vals) / len(sample_vals), 2),
                        "min": round(min(sample_vals), 2),
                        "max": round(max(sample_vals), 2),
                    }
                )

        elif isinstance(lyr, QgsVectorLayer):
            v_crs = lyr.crs() if hasattr(lyr, "crs") else wgs84
            vxform = (
                QgsCoordinateTransform(v_crs, wgs84, project)
                if (v_crs is not None and v_crs.isValid() and v_crs.authid() != "EPSG:4326")
                else None
            )
            rect_v = bbox
            if vxform is not None:
                try:
                    rect_v = QgsCoordinateTransform(wgs84, v_crs, project).transformBoundingBox(bbox)
                except Exception:
                    rect_v = bbox
            req = QgsFeatureRequest().setFilterRect(rect_v)
            hit_count = 0
            for f in lyr.getFeatures(req):
                g = QgsGeometry(f.geometry())
                if g.isEmpty():
                    continue
                if vxform is not None and hasattr(g, "transform"):
                    g.transform(vxform)
                if hasattr(union_geom, "intersects") and union_geom.intersects(g):
                    hit_count += 1
            if hit_count > 0:
                vector_summaries.append({"layer_name": lname, "intersecting_features": hit_count})

    return {
        "aoi_name": aoi_layer.name(),
        "feature_count": len(geoms),
        "area_ha": aoi_area_ha,
        "raster_summaries": raster_summaries,
        "vector_summaries": vector_summaries,
    }


def render_aoi_breakdown_html(summary: Dict[str, Any]) -> str:
    parts = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>AOI Landscape Breakdown: {html_lib.escape(summary['aoi_name'])}</h3>",
        f"<p style='margin:0 0 8px 0;font-size:11px;color:#475569;'>"
        f"{summary['feature_count']} polygon(s) &middot; Estimated Area: <b>{summary['area_ha']:,.1f} ha</b></p>",
    ]
    for rs in summary.get("raster_summaries") or []:
        parts.append(f"<h4 style='margin:8px 0 3px 0;color:#115e59;'>{html_lib.escape(rs['layer_name'])}</h4>")
        if rs["kind"] == "categorical":
            rows = [(c["class_name"], c["area_ha"], c["percent"], c["color"]) for c in rs["classes"][:10]]
            parts.append(html_horizontal_bars(rows, unit=" ha"))
        else:
            u = f" {rs['unit']}" if rs.get("unit") else ""
            parts.append(
                f"<p style='font-size:11px;margin:2px 0;'>Mean: <b>{rs['mean']}{u}</b> "
                f"(Min: {rs['min']}{u}, Max: {rs['max']}{u})</p>"
            )
    if summary.get("vector_summaries"):
        parts.append("<h4 style='margin:8px 0 3px 0;color:#115e59;'>Intersecting Vector Layers</h4><ul style='margin:0 0 0 16px;padding:0;font-size:11px;'>")
        for vs in summary["vector_summaries"]:
            parts.append(f"<li><b>{html_lib.escape(vs['layer_name'])}</b>: {vs['intersecting_features']} feature(s)</li>")
        parts.append("</ul>")
    parts.append("</body></html>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# All-Geometry Categorized Memory Layer Builder (Upserts in Place!)
# ---------------------------------------------------------------------------

def _detect_fc_geometry_family(features_raw: Sequence[Dict[str, Any]]) -> str:
    for feat in features_raw:
        gtype = ((feat.get("geometry") or {}).get("type") or "").lower()
        if "polygon" in gtype:
            return "Polygon"
        if "line" in gtype:
            return "LineString"
        if "point" in gtype:
            return "Point"
    return "Polygon"


def _geojson_to_qgs_geom(geom: Optional[Dict[str, Any]]) -> Optional[QgsGeometry]:
    if not geom or not isinstance(geom, dict):
        return None
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon" and coords:
        return QgsGeometry.fromPolygonXY([[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in coords])
    if gtype == "MultiPolygon" and coords:
        polys = [[[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in poly] for poly in coords]
        if hasattr(QgsGeometry, "fromMultiPolygonXY"):
            return QgsGeometry.fromMultiPolygonXY(polys)
        return QgsGeometry.fromPolygonXY(polys[0])
    if gtype == "LineString" and coords:
        return QgsGeometry.fromPolylineXY([QgsPointXY(float(p[0]), float(p[1])) for p in coords])
    if gtype == "MultiLineString" and coords:
        if hasattr(QgsGeometry, "fromMultiPolylineXY"):
            return QgsGeometry.fromMultiPolylineXY([[QgsPointXY(float(p[0]), float(p[1])) for p in line] for line in coords])
        return QgsGeometry.fromPolylineXY([QgsPointXY(float(p[0]), float(p[1])) for p in coords[0]])
    if gtype == "Point" and len(coords) >= 2:
        return QgsGeometry.fromPointXY(QgsPointXY(float(coords[0]), float(coords[1])))
    if gtype == "MultiPoint" and coords:
        return QgsGeometry.fromPointXY(QgsPointXY(float(coords[0][0]), float(coords[0][1])))
    return None


def create_categorized_memory_layer(
    name: str,
    fc: Dict[str, Any],
    *,
    category_field: str,
    category_colors: Dict[str, str],
    group_name: str = "CoRE Stack Analytics",
    analytic_id: str = "",
    replace_existing: bool = True,
    directional_arrows: bool = False,
    line_widths: Optional[Dict[str, float]] = None,
    dashed_categories: Optional[Sequence[str]] = None,
) -> QgsVectorLayer:
    """Create a styled Polygon, LineString, or Point categorized memory layer in QGIS (replacing prior runs cleanly)."""
    project = QgsProject.instance()
    if replace_existing and hasattr(project, "mapLayers") and hasattr(project, "removeMapLayer"):
        for existing in list(project.mapLayers().values()):
            if existing is None:
                continue
            eid = existing.customProperty("corestack/analytic_id", "") if hasattr(existing, "customProperty") else ""
            if (analytic_id and eid == analytic_id) or (not analytic_id and existing.name() == name):
                try:
                    project.removeMapLayer(existing.id())
                except Exception as exc:
                    _LOG.debug("Could not remove prior analytic layer: %s", exc)

    features_raw = fc.get("features") or []
    geom_family = _detect_fc_geometry_family(features_raw)
    layer = QgsVectorLayer(f"{geom_family}?crs=EPSG:4326", name, "memory")
    dp = layer.dataProvider()

    col_order: List[str] = []
    col_types: Dict[str, Any] = {}
    for feat in features_raw:
        for k, v in (feat.get("properties") or {}).items():
            if k not in col_types:
                col_order.append(k)
                if isinstance(v, bool) or isinstance(v, int):
                    col_types[k] = QVariant.Int
                elif isinstance(v, float):
                    col_types[k] = QVariant.Double
                else:
                    col_types[k] = QVariant.String

    dp.addAttributes([QgsField(c, col_types[c]) for c in col_order])
    layer.updateFields()
    qfields = layer.fields()

    qfeats: List[QgsFeature] = []
    for feat in features_raw:
        qg = _geojson_to_qgs_geom(feat.get("geometry"))
        if qg is None or qg.isEmpty():
            continue
        qf = QgsFeature(qfields)
        qf.setGeometry(qg)
        props = feat.get("properties") or {}
        qf.setAttributes([props.get(c) for c in col_order])
        qfeats.append(qf)

    if qfeats:
        dp.addFeatures(qfeats)
    layer.updateExtents()
    if analytic_id and hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/analytic_id", analytic_id)
    if directional_arrows and geom_family == "LineString" and hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/animated_flow", "1")

    try:
        categories = []
        width_map = dict(line_widths or {})
        dashed_set = set(dashed_categories or ())
        for cat_val, hex_col in category_colors.items():
            if geom_family == "LineString":
                wid = float(width_map.get(cat_val, 1.1))
                if directional_arrows:
                    sym = make_directional_arrow_line_symbol(
                        hex_col,
                        width_mm=wid,
                        arrow_size_mm=max(1.8, min(3.4, wid * 2.2)),
                        interval_mm=10.5,
                        dashed=(cat_val in dashed_set),
                        opacity=0.94,
                    )
                else:
                    sym = QgsLineSymbol.createSimple({"color": hex_col, "width": f"{wid:.2f}"})
                    sym.setOpacity(0.92)
            elif geom_family == "Point":
                sym = QgsMarkerSymbol.createSimple(
                    {"color": hex_col, "outline_color": "#ffffff", "size": "3.8"}
                )
                sym.setOpacity(0.95)
            else:
                sym = QgsFillSymbol.createSimple(
                    {"color": hex_col, "outline_color": "#1e293b", "outline_width": "0.35"}
                )
                sym.setOpacity(0.72)
            categories.append(QgsRendererCategory(cat_val, sym, str(cat_val)))
        layer.setRenderer(QgsCategorizedSymbolRenderer(category_field, categories))
    except Exception as exc:
        _LOG.debug("Categorized memory layer styling skipped: %s", exc)

    root = project.layerTreeRoot() if hasattr(project, "layerTreeRoot") else None
    if root is not None:
        top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
        sub = top.findGroup(group_name) or top.insertGroup(0, group_name)
        project.addMapLayer(layer, False)
        sub.insertLayer(0, layer)
    else:
        project.addMapLayer(layer)
    return layer


# ---------------------------------------------------------------------------
# Programmable & Custom Multi-Layer NRM Site Suitability Layers
# ---------------------------------------------------------------------------

def _score_grid_to_fc(
    score_grid: List[List[int]],
    extent_wgs84: QgsRectangle,
    preset_id: str,
) -> Tuple[Dict[str, Any], float]:
    rows = len(score_grid)
    cols = len(score_grid[0]) if rows else 0
    dx = max(1e-6, extent_wgs84.width()) / float(max(1, cols))
    dy = max(1e-6, extent_wgs84.height()) / float(max(1, rows))
    cell_ha = round(_approx_pixel_area_ha(dx, dy, (extent_wgs84.yMinimum() + extent_wgs84.yMaximum()) / 2.0), 3)
    feats: List[Dict[str, Any]] = []
    for r in range(rows):
        y1 = extent_wgs84.yMaximum() - r * dy
        y0 = y1 - dy
        for c in range(cols):
            tier = score_grid[r][c]
            if tier <= 0:
                continue
            x0 = extent_wgs84.xMinimum() + c * dx
            x1 = x0 + dx
            feats.append(
                {
                    "type": "Feature",
                    "properties": {
                        "suitability": "High Priority" if tier == 2 else "Moderate Priority",
                        "tier": tier,
                        "preset": preset_id,
                        "cell_ha": cell_ha,
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]],
                    },
                }
            )
    return {"type": "FeatureCollection", "features": feats}, cell_ha


def run_nrm_suitability_layer_qgis(
    preset_id: str,
    extent_wgs84: QgsRectangle,
    *,
    grid_dim: int = 90,
) -> Tuple[QgsVectorLayer, Dict[str, Any]]:
    """Build a styled NRM Intervention Site Suitability candidate-zone layer from loaded CoRE Stack rasters."""
    project = QgsProject.instance()
    grids: Dict[str, List[List[Optional[float]]]] = {}
    used_layers: List[str] = []

    width_deg = max(1e-6, extent_wgs84.width())
    height_deg = max(1e-6, extent_wgs84.height())
    aspect = width_deg / height_deg
    cols = grid_dim if aspect >= 1.0 else max(20, int(round(grid_dim * aspect)))
    rows = max(20, int(round(grid_dim / aspect))) if aspect >= 1.0 else grid_dim

    for lyr in (project.mapLayers().values() if hasattr(project, "mapLayers") else ()):
        if not isinstance(lyr, QgsRasterLayer):
            continue
        ckey = lyr.customProperty("corestack/layer_key", "") if hasattr(lyr, "customProperty") else ""
        lkey = infer_corestack_layer_key(lyr.name(), custom_key=str(ckey or ""))
        if lkey in (
            "clart_raster",
            "slope_percentage_raster",
            "land_use_land_cover_raster",
            "stream_order_raster",
            "distance_to_upstream_drainage_line_raster",
            "natural_depressions_raster",
        ) and lkey not in grids:
            grids[lkey] = _sample_raster_grid_for_extent(lyr, extent_wgs84, cols, rows)
            used_layers.append(lyr.name())

    if not grids:
        raise ValueError(
            "Load at least CLART (and optionally Slope %, LULC, or Stream Order) for your watershed first."
        )

    score_grid, counts = compute_nrm_suitability_grid(preset_id, grids)
    fc, cell_ha = _score_grid_to_fc(score_grid, extent_wgs84, preset_id)
    preset_meta = NRM_SUITABILITY_PRESETS.get(preset_id, {"title": preset_id, "criteria": ""})

    layer = create_categorized_memory_layer(
        preset_meta["title"],
        fc,
        category_field="suitability",
        category_colors={"High Priority": "#15803d", "Moderate Priority": "#f59e0b"},
        group_name="NRM Planning & Suitability",
        analytic_id=f"suitability:{preset_id}",
        replace_existing=True,
    )
    return layer, {
        "preset": preset_meta,
        "used_layers": used_layers,
        "high_ha": round(counts["high"] * cell_ha, 2),
        "moderate_ha": round(counts["moderate"] * cell_ha, 2),
        "candidate_cells": len(fc["features"]),
    }


def run_custom_suitability_layer_qgis(
    layer_a: QgsRasterLayer,
    rule_a: str,
    extent_wgs84: QgsRectangle,
    *,
    layer_b: Optional[QgsRasterLayer] = None,
    rule_b: str = "",
    grid_dim: int = 85,
) -> Tuple[QgsVectorLayer, Dict[str, Any]]:
    """Intersect any 1-2 loaded QGIS rasters (including brand-new STAC rasters) with custom class/range rules."""
    width_deg = max(1e-6, extent_wgs84.width())
    height_deg = max(1e-6, extent_wgs84.height())
    aspect = width_deg / height_deg
    cols = grid_dim if aspect >= 1.0 else max(20, int(round(grid_dim * aspect)))
    rows = max(20, int(round(grid_dim / aspect))) if aspect >= 1.0 else grid_dim

    grids: Dict[str, List[List[Optional[float]]]] = {
        "a": _sample_raster_grid_for_extent(layer_a, extent_wgs84, cols, rows)
    }
    rules: List[Tuple[str, str]] = [("a", rule_a)]
    used_names = [f"{layer_a.name()} [{rule_a}]"]
    if layer_b is not None and rule_b.strip():
        grids["b"] = _sample_raster_grid_for_extent(layer_b, extent_wgs84, cols, rows)
        rules.append(("b", rule_b))
        used_names.append(f"{layer_b.name()} [{rule_b}]")

    score_grid, counts = compute_custom_raster_rule_grid(rules, grids)
    fc, cell_ha = _score_grid_to_fc(score_grid, extent_wgs84, "custom_rule")
    title = f"Custom Suitability ({layer_a.name()[:24]})"
    layer = create_categorized_memory_layer(
        title,
        fc,
        category_field="suitability",
        category_colors={"High Priority": "#15803d", "Moderate Priority": "#f59e0b"},
        group_name="NRM Planning & Suitability",
        analytic_id="suitability:custom_rule",
        replace_existing=True,
    )
    return layer, {
        "title": title,
        "criteria": " AND ".join(used_names),
        "used_layers": used_names,
        "high_ha": round(counts["high"] * cell_ha, 2),
        "moderate_ha": round(counts["moderate"] * cell_ha, 2),
        "candidate_cells": len(fc["features"]),
    }


# ---------------------------------------------------------------------------
# Interactive Vector Indicator Explorer & 1-Click Choropleth Switcher
# ---------------------------------------------------------------------------

def _feature_display_label(feat, field_names: Sequence[str]) -> str:
    for cand in ("village_name", "vill_name", "uid", "UID", "mws_id", "ba_id", "Work_Name", "name", "id"):
        if cand in field_names:
            val = feat[cand]
            if val not in (None, ""):
                return str(val)
    return f"Feature #{feat.id()}" if hasattr(feat, "id") else "Feature"


def explore_vector_indicator_qgis(
    layer: QgsVectorLayer,
    field_name: str,
    *,
    alias_label: str = "",
) -> Dict[str, Any]:
    """Compute summary stats, histogram PNG, top-5 & bottom-5 features for any numeric column on any vector layer."""
    field_names = [f.name() for f in layer.fields()]
    if field_name not in field_names:
        raise ValueError(f"Field '{field_name}' not found in layer '{layer.name()}'.")

    labeled: List[Tuple[str, float, Any]] = []
    for feat in layer.getFeatures():
        raw = feat[field_name]
        if raw is None or isinstance(raw, bool):
            continue
        try:
            fv = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv):
            labeled.append((_feature_display_label(feat, field_names), fv, feat.id() if hasattr(feat, "id") else None))

    dist = compute_numeric_distribution(labeled)
    hist_b64 = render_histogram_png_base64(dist["values"]) if dist["count"] else ""
    return {
        "layer_id": layer.id(),
        "layer_name": layer.name(),
        "field_name": field_name,
        "label": alias_label or field_name,
        "histogram_b64": hist_b64,
        **dist,
    }


def apply_indicator_choropleth_qgis(
    layer: QgsVectorLayer,
    field_name: str,
    *,
    classes: int = 5,
) -> bool:
    """Apply an instant 5-class quantile graduated choropleth on `field_name` for any polygon/point/line layer."""
    vals: List[float] = []
    for feat in layer.getFeatures():
        raw = feat[field_name]
        if raw is None or isinstance(raw, bool):
            continue
        try:
            fv = float(raw)
            if math.isfinite(fv):
                vals.append(fv)
        except (TypeError, ValueError):
            continue
    if len(vals) < 2 or min(vals) == max(vals):
        return False

    vals.sort()
    n = len(vals)
    k = min(len(_CHOROPLETH_RAMP), max(2, int(classes)))
    gtype = layer.geometryType() if hasattr(layer, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
    ranges = []
    for i in range(k):
        lo = vals[int(i * (n - 1) / k)]
        hi = vals[int((i + 1) * (n - 1) / k)]
        if i > 0 and lo == hi:
            continue
        if gtype == QgsWkbTypes.GeometryType.LineGeometry:
            sym = QgsLineSymbol.createSimple({"color": _CHOROPLETH_RAMP[i], "width": "0.9"})
        elif gtype == QgsWkbTypes.GeometryType.PointGeometry:
            sym = QgsMarkerSymbol.createSimple(
                {"color": _CHOROPLETH_RAMP[i], "outline_color": "#1e293b", "size": "3.4"}
            )
        else:
            sym = QgsFillSymbol.createSimple(
                {"color": _CHOROPLETH_RAMP[i], "outline_color": "#334155", "outline_width": "0.25"}
            )
        sym.setOpacity(0.78)
        ranges.append(QgsRendererRange(lo, hi, sym, f"{lo:.2f} – {hi:.2f}"))
    if not ranges:
        return False
    layer.setRenderer(QgsGraduatedSymbolRenderer(field_name, ranges))
    layer.triggerRepaint()
    return True


def select_indicator_extremes_qgis(
    layer: QgsVectorLayer,
    field_name: str,
    *,
    mode: str = "top20",
) -> int:
    """Select Top 20% or Bottom 20% features for `field_name` directly on the QGIS map canvas."""
    pairs: List[Tuple[Any, float]] = []
    for feat in layer.getFeatures():
        raw = feat[field_name]
        if raw is None or isinstance(raw, bool):
            continue
        try:
            fv = float(raw)
            if math.isfinite(fv):
                pairs.append((feat.id(), fv))
        except (TypeError, ValueError):
            continue
    if not pairs:
        return 0
    pairs.sort(key=lambda t: t[1])
    k = max(1, int(math.ceil(len(pairs) * 0.2)))
    ids = [fid for fid, _ in (pairs[-k:] if mode == "top20" else pairs[:k])]
    if hasattr(layer, "selectByIds"):
        layer.selectByIds(ids)
    return len(ids)


def render_indicator_explorer_html(info: Dict[str, Any]) -> str:
    if not info.get("count"):
        return f"<p style='color:#92400e;'>No numeric values found for '{html_lib.escape(info.get('label', ''))}'.</p>"
    parts = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        f"<h3 style='margin:0 0 3px 0;color:#0f4c5c;'>{html_lib.escape(info['label'])}</h3>",
        f"<div style='font-size:10.5px;color:#475569;margin-bottom:5px;'>Layer: <b>{html_lib.escape(info['layer_name'])}</b> &middot; n = {info['count']}</div>",
        f"<div style='background:#f8fafc;border:1px solid #cbd5e1;border-radius:4px;padding:5px 7px;font-size:11px;margin-bottom:6px;'>"
        f"<b>Min:</b> {info['min']:.2f} &middot; <b>Median:</b> {info['median']:.2f} &middot; "
        f"<b>Mean:</b> {info['mean']:.2f} &middot; <b>Max:</b> {info['max']:.2f}</div>",
    ]
    if info.get("histogram_b64"):
        parts.append(html_chart_img(info["histogram_b64"], f"Distribution across {info['count']} features ({info['min']:.2f} to {info['max']:.2f})"))
    parts.append("<table style='width:100%;border-collapse:collapse;font-size:10.5px;'><tr><th style='text-align:left;color:#15803d;'>Highest 5</th><th style='text-align:left;color:#b91c1c;'>Lowest 5</th></tr>")
    top5 = info.get("top5") or []
    bot5 = info.get("bottom5") or []
    for i in range(max(len(top5), len(bot5))):
        t_cell = f"{html_lib.escape(top5[i][0])}: <b>{top5[i][1]:g}</b>" if i < len(top5) else ""
        b_cell = f"{html_lib.escape(bot5[i][0])}: <b>{bot5[i][1]:g}</b>" if i < len(bot5) else ""
        parts.append(f"<tr><td style='padding:1px 4px;border-top:1px solid #f1f5f9;'>{t_cell}</td><td style='padding:1px 4px;border-top:1px solid #f1f5f9;'>{b_cell}</td></tr>")
    parts.append("</table></body></html>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Native QGIS Temporal Controller & Print-Ready Map Layout Composer
# ---------------------------------------------------------------------------

def configure_temporal_properties_on_loaded_layers(project: Optional[QgsProject] = None) -> Dict[str, Any]:
    """Configure native QGIS Temporal Controller date ranges (July 1 – June 30 agricultural year) on yearly layers."""
    proj = project or QgsProject.instance()
    configured: List[str] = []
    years_found: List[int] = []

    for lyr in (proj.mapLayers().values() if hasattr(proj, "mapLayers") else ()):
        if lyr is None or not hasattr(lyr, "temporalProperties"):
            continue
        cyear = lyr.customProperty("corestack/year", "") if hasattr(lyr, "customProperty") else ""
        yr_str = extract_year_from_layer_name(lyr.name(), custom_year=str(cyear or ""))
        if not yr_str or not yr_str.isdigit():
            continue
        yr = int(yr_str)
        if not (2000 <= yr <= 2035):
            continue
        tprops = lyr.temporalProperties()
        if tprops is None:
            continue
        try:
            start_dt = QDateTime(QDate(yr, 7, 1), QTime(0, 0, 0))
            end_dt = QDateTime(QDate(yr + 1, 6, 30), QTime(23, 59, 59))
            tprops.setIsActive(True)
            if hasattr(tprops, "setFixedTemporalRange"):
                tprops.setFixedTemporalRange(QgsDateTimeRange(start_dt, end_dt))
            configured.append(f"{lyr.name()} ({yr}-{yr + 1})")
            years_found.append(yr)
        except Exception as exc:
            _LOG.debug("Temporal range configuration skipped for %s: %s", lyr.name(), exc)
            continue

    return {
        "configured_count": len(configured),
        "layers": configured,
        "min_year": min(years_found) if years_found else None,
        "max_year": max(years_found) if years_found else None,
    }


def create_watershed_print_layout(
    iface,
    *,
    title: str = "CoRE Stack Watershed Planning Map",
    subtitle: str = "",
    summary_lines: Optional[Sequence[str]] = None,
) -> Optional[QgsPrintLayout]:
    """Create a publication- & Gram-Sabha-ready A4 Landscape QgsPrintLayout with CoRE Stack logo."""
    project = QgsProject.instance()
    mgr = project.layoutManager() if hasattr(project, "layoutManager") else None
    if mgr is None:
        return None

    layout_name = title
    existing = mgr.layoutByName(layout_name) if hasattr(mgr, "layoutByName") else None
    if existing is not None and hasattr(mgr, "removeLayout"):
        mgr.removeLayout(existing)

    layout = QgsPrintLayout(project)
    layout.initializeDefaults()
    layout.setName(layout_name)

    # Ensure WGS84 ellipsoid is active so EPSG:4326 maps compute metric scalebars accurately
    if (
        hasattr(project, "ellipsoid")
        and hasattr(project, "setEllipsoid")
        and (not project.ellipsoid() or str(project.ellipsoid()).upper() == "NONE")
    ):
        try:
            project.setEllipsoid("WGS84")
        except Exception as exc:
            _LOG.debug("Could not set WGS84 ellipsoid on project: %s", exc)

    mm = QgsUnitTypes.LayoutUnit.LayoutMillimeters

    # 1. Main Map Frame (left 205 mm x 162 mm on A4 297x210 mm landscape)
    map_item = QgsLayoutItemMap(layout)
    map_item.setRect(20, 20, 20, 20)
    map_item.attemptMove(QgsLayoutPoint(10, 24, mm))
    map_item.attemptResize(QgsLayoutSize(205, 162, mm))
    if iface and hasattr(iface, "mapCanvas"):
        map_item.setExtent(iface.mapCanvas().extent())
    if hasattr(map_item, "setFrameEnabled"):
        map_item.setFrameEnabled(True)
    layout.addLayoutItem(map_item)

    # 2. Vectorized CoRE Stack Logo Emblem in Top-Left Header (Qt5 + Qt6 safe)
    logo_offset_x = 10
    QgsLayoutItemPicture = getattr(_qgis_core, "QgsLayoutItemPicture", None)
    if QgsLayoutItemPicture is not None:
        icons_dir = os.path.join(os.path.dirname(__file__), "icons")
        logo_file = os.path.join(icons_dir, "icon.svg")
        if not os.path.isfile(logo_file):
            logo_file = os.path.join(icons_dir, "icon.png")
        if os.path.isfile(logo_file):
            try:
                pic = QgsLayoutItemPicture(layout)
                pic.setPicturePath(logo_file)
                pic.attemptMove(QgsLayoutPoint(10, 5, mm))
                pic.attemptResize(QgsLayoutSize(15, 15, mm))
                layout.addLayoutItem(pic)
                logo_offset_x = 28
            except Exception as exc:
                _LOG.debug("Print layout logo item skipped: %s", exc)

    def _apply_label_font(lbl_item, font_obj: QFont, size_pt: float) -> None:
        text_fmt_cls = getattr(_qgis_core, "QgsTextFormat", None)
        if text_fmt_cls is not None and hasattr(lbl_item, "setTextFormat"):
            fmt = text_fmt_cls()
            fmt.setFont(font_obj)
            fmt.setSize(float(size_pt))
            lbl_item.setTextFormat(fmt)
        elif hasattr(lbl_item, "setFont"):
            lbl_item.setFont(font_obj)

    # 3. Title & Subtitle Banner (Qt5 + Qt6 safe bold font via QgsTextFormat)
    title_lbl = QgsLayoutItemLabel(layout)
    title_lbl.setText(f"{title}" + (f" — {subtitle}" if subtitle else ""))
    title_font = QFont("Sans Serif", 14)
    if hasattr(title_font, "setBold"):
        title_font.setBold(True)
    _apply_label_font(title_lbl, title_font, 14.0)
    title_lbl.attemptMove(QgsLayoutPoint(logo_offset_x, 8, mm))
    title_lbl.attemptResize(QgsLayoutSize(287 - logo_offset_x, 13, mm))
    layout.addLayoutItem(title_lbl)

    # 4. Legend (right column — filtered to visible map layers & clipped cleanly above callout)
    legend = QgsLayoutItemLegend(layout)
    legend.setTitle("Map Legend")
    if hasattr(legend, "setLinkedMap"):
        legend.setLinkedMap(map_item)
    if hasattr(legend, "setLegendFilterByMapEnabled"):
        legend.setLegendFilterByMapEnabled(True)
    if hasattr(legend, "setResizeToContents"):
        legend.setResizeToContents(False)
    legend.attemptMove(QgsLayoutPoint(220, 24, mm))
    legend.attemptResize(QgsLayoutSize(68, 104, mm))
    layout.addLayoutItem(legend)

    # 5. Key Watershed Summary Callout Box (bottom-right, opaque white card)
    callout_text = "\n".join(summary_lines or ("Generated with CoRE Stack Explorer for QGIS",))
    callout = QgsLayoutItemLabel(layout)
    callout.setText(callout_text)
    _apply_label_font(callout, QFont("Sans Serif", 8), 8.0)
    callout.attemptMove(QgsLayoutPoint(220, 134, mm))
    callout.attemptResize(QgsLayoutSize(68, 52, mm))
    if hasattr(callout, "setBackgroundEnabled"):
        callout.setBackgroundEnabled(True)
    if hasattr(callout, "setBackgroundColor"):
        callout.setBackgroundColor(QColor("#ffffff"))
    if hasattr(callout, "setMarginX"):
        callout.setMarginX(2.5)
    if hasattr(callout, "setMarginY"):
        callout.setMarginY(2.0)
    if hasattr(callout, "setFrameEnabled"):
        callout.setFrameEnabled(True)
    layout.addLayoutItem(callout)

    # 6. Metric Scale Bar (explicit clean round km segments for geographic & projected maps)
    scalebar = QgsLayoutItemScaleBar(layout)
    if hasattr(scalebar, "setLinkedMap"):
        scalebar.setLinkedMap(map_item)
    if hasattr(scalebar, "setStyle"):
        scalebar.setStyle("Single Box")
    if hasattr(scalebar, "setUnits"):
        scalebar.setUnits(QgsUnitTypes.DistanceUnit.DistanceKilometers)
    if hasattr(scalebar, "setUnitLabel"):
        scalebar.setUnitLabel("km")
    try:
        ext = map_item.extent()
        mid_lat = float(ext.center().y()) if abs(float(ext.center().y())) <= 90.0 else 22.0
        width_km = max(1.0, float(ext.width()) * 111.32 * math.cos(math.radians(mid_lat)))
        if width_km > 2000.0:  # already projected meters
            width_km = float(ext.width()) / 1000.0
        target_seg = max(0.5, width_km / 14.0)
        seg_km = min((0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 25.0, 50.0), key=lambda c: abs(c - target_seg))
        if hasattr(scalebar, "setNumberOfSegmentsLeft"):
            scalebar.setNumberOfSegmentsLeft(0)
        if hasattr(scalebar, "setNumberOfSegments"):
            scalebar.setNumberOfSegments(4)
        if hasattr(scalebar, "setUnitsPerSegment"):
            scalebar.setUnitsPerSegment(seg_km)
    except Exception as exc:
        _LOG.debug("Dynamic scalebar segment calculation skipped: %s", exc)
    scalebar.attemptMove(QgsLayoutPoint(10, 190, mm))
    scalebar.attemptResize(QgsLayoutSize(76, 12, mm))
    layout.addLayoutItem(scalebar)

    # 7. Attribution Footer
    footer = QgsLayoutItemLabel(layout)
    footer.setText("Source: CoRE Stack (https://core-stack.org) · CC-BY-4.0 / CC-BY-SA-4.0 · Respect Gram Sabha community governance")
    _apply_label_font(footer, QFont("Sans Serif", 7), 7.0)
    footer.attemptMove(QgsLayoutPoint(110, 196, mm))
    footer.attemptResize(QgsLayoutSize(178, 8, mm))
    layout.addLayoutItem(footer)

    mgr.addLayout(layout)
    if iface and hasattr(iface, "openLayoutDesigner"):
        try:
            iface.openLayoutDesigner(layout)
        except Exception as exc:
            _LOG.debug("openLayoutDesigner skipped: %s", exc)
    return layout


# ---------------------------------------------------------------------------
# Water Flow Visualization, Raindrop Tracing & Regional DEM Runoff Simulation
# ---------------------------------------------------------------------------

def find_best_loaded_dem_layer(
    project: Optional[QgsProject] = None,
    *,
    scope_id: str = "",
) -> Optional[QgsRasterLayer]:
    """Return a loaded CoRE Stack DEM (matching scope_id when given) or any user-loaded elevation raster."""
    proj = project or QgsProject.instance()
    if not hasattr(proj, "mapLayers"):
        return None
    exact_corestack: Optional[QgsRasterLayer] = None
    any_corestack: Optional[QgsRasterLayer] = None
    fallback: Optional[QgsRasterLayer] = None
    dem_tokens = ("dem", "elev", "srtm", "alos", "cartodem", "aster", "dtm", "fabdem", "copernicus_dem")
    for lyr in proj.mapLayers().values():
        if not isinstance(lyr, QgsRasterLayer):
            continue
        prov = lyr.providerType() if hasattr(lyr, "providerType") else ""
        if prov in ("wms", "xyz"):
            continue
        ckey = str(lyr.customProperty("corestack/layer_key", "") or "") if hasattr(lyr, "customProperty") else ""
        cscope = str(lyr.customProperty("corestack/scope_id", "") or "") if hasattr(lyr, "customProperty") else ""
        if ckey == "dem_raster":
            if scope_id and cscope == scope_id:
                exact_corestack = lyr
            elif not scope_id or not cscope:
                any_corestack = any_corestack or lyr
            continue
        lname = lyr.name().lower()
        if any(tok in lname for tok in dem_tokens) and "slope" not in lname and "depression" not in lname:
            fallback = fallback or lyr
    return exact_corestack or any_corestack or (None if scope_id else fallback)


def find_best_loaded_drainage_layer(
    project: Optional[QgsProject] = None,
    *,
    scope_id: str = "",
) -> Optional[QgsVectorLayer]:
    """Return a loaded CoRE Stack Drainage Lines layer (matching scope_id when given) or external stream layer."""
    proj = project or QgsProject.instance()
    if not hasattr(proj, "mapLayers"):
        return None
    exact_corestack: Optional[QgsVectorLayer] = None
    any_corestack: Optional[QgsVectorLayer] = None
    fallback: Optional[QgsVectorLayer] = None
    stream_tokens = ("drain", "stream", "river", "nala", "canal", "channel", "hydro")
    for lyr in proj.mapLayers().values():
        if not isinstance(lyr, QgsVectorLayer):
            continue
        gtype = lyr.geometryType() if hasattr(lyr, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
        if gtype != QgsWkbTypes.GeometryType.LineGeometry:
            continue
        # Never mistake synthetic analytic output layers (MWS snippets, raindrop path, rivers/canals overlay) for full Drainage Lines
        analytic = str(lyr.customProperty("corestack/analytic_id", "") or "") if hasattr(lyr, "customProperty") else ""
        if analytic:
            continue
        ckey = str(lyr.customProperty("corestack/layer_key", "") or "") if hasattr(lyr, "customProperty") else ""
        cscope = str(lyr.customProperty("corestack/scope_id", "") or "") if hasattr(lyr, "customProperty") else ""
        if ckey == "drainage_lines_vector":
            if scope_id and cscope == scope_id:
                exact_corestack = lyr
            elif not scope_id or not cscope:
                any_corestack = any_corestack or lyr
            continue
        lname = lyr.name().lower()
        if any(tok in lname for tok in stream_tokens) and "water flow path" not in lname and "terrain water flow" not in lname:
            fallback = fallback or lyr
    return exact_corestack or any_corestack or (None if scope_id else fallback)


def _extract_vector_layer_features_wgs84(layer: QgsVectorLayer) -> List[Dict[str, Any]]:
    """Extract GeoJSON-style feature dicts in EPSG:4326 from any loaded QgsVectorLayer."""
    project = QgsProject.instance()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    l_crs = layer.crs() if hasattr(layer, "crs") else wgs84
    xform = (
        QgsCoordinateTransform(l_crs, wgs84, project)
        if (l_crs is not None and l_crs.isValid() and l_crs.authid() != "EPSG:4326")
        else None
    )
    field_names = [f.name() for f in layer.fields()] if hasattr(layer, "fields") else []
    feats_out: List[Dict[str, Any]] = []
    for feat in layer.getFeatures():
        g = QgsGeometry(feat.geometry())
        if g.isEmpty():
            continue
        if xform is not None and hasattr(g, "transform"):
            try:
                g.transform(xform)
            except Exception as exc:
                _LOG.debug("Drainage feature transform skipped: %s", exc)
                continue
        geom_dict = None
        if hasattr(g, "asJson"):
            try:
                raw = g.asJson()
                if raw:
                    geom_dict = json.loads(raw)
            except Exception as exc:
                _LOG.debug("asJson skipped for drainage feature: %s", exc)
        if geom_dict is None:
            continue
        attrs = list(feat.attributes())
        props = {field_names[i]: attrs[i] for i in range(min(len(field_names), len(attrs)))}
        feats_out.append({"type": "Feature", "properties": props, "geometry": geom_dict})
    return feats_out


def _make_dem_point_sampler(dem_layer: QgsRasterLayer):
    project = QgsProject.instance()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    l_crs = dem_layer.crs() if hasattr(dem_layer, "crs") else wgs84
    xform = (
        QgsCoordinateTransform(wgs84, l_crs, project)
        if (l_crs is not None and l_crs.isValid() and l_crs.authid() != "EPSG:4326")
        else None
    )
    dp = dem_layer.dataProvider() if hasattr(dem_layer, "dataProvider") else None

    def _sample(lon: float, lat: float) -> Optional[float]:
        if dp is None or not hasattr(dp, "sample"):
            return None
        pt = QgsPointXY(lon, lat)
        if xform is not None:
            pt = xform.transform(pt)
        val, ok = dp.sample(pt, 1)
        if ok and val is not None and math.isfinite(float(val)):
            return float(val)
        return None

    return _sample


def run_raindrop_and_stream_flow_trace_qgis(
    lat: float,
    lon: float,
    *,
    drainage_fc: Optional[Dict[str, Any]] = None,
    dem_layer: Optional[QgsRasterLayer] = None,
    scope_id: str = "map",
    window_pad_deg: float = 0.08,
) -> Dict[str, Any]:
    """Trace overland DEM runoff + directed drainage channel path + upstream tributaries from (lat, lon)."""
    sc_filter = scope_id if "/" in str(scope_id or "") else ""
    if dem_layer is None:
        dem_layer = find_best_loaded_dem_layer(scope_id=sc_filter) or find_best_loaded_dem_layer()
    drain_features: List[Dict[str, Any]] = list((drainage_fc or {}).get("features") or [])
    if not drain_features:
        loaded_drain = find_best_loaded_drainage_layer(scope_id=sc_filter) or find_best_loaded_drainage_layer()
        if loaded_drain is not None:
            drain_features = _extract_vector_layer_features_wgs84(loaded_drain)

    if dem_layer is None and not drain_features:
        raise ValueError(
            "Load a Drainage Lines layer or a DEM raster (or select a CoRE Stack block) to trace water flow."
        )

    overland_res: Optional[Dict[str, Any]] = None
    stream_res: Optional[Dict[str, Any]] = None
    flow_features: List[Dict[str, Any]] = []
    combined_downstream_coords: List[Tuple[float, float]] = []

    # Stage A — Overland D8 hillslope descent on DEM (when any DEM raster is available)
    if dem_layer is not None:
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        dem_ext = dem_layer.extent()
        dem_crs = dem_layer.crs() if hasattr(dem_layer, "crs") else wgs84
        if dem_crs is not None and dem_crs.isValid() and dem_crs.authid() != "EPSG:4326":
            try:
                dem_ext = QgsCoordinateTransform(dem_crs, wgs84, QgsProject.instance()).transformBoundingBox(dem_ext)
            except Exception as exc:
                _LOG.debug("DEM extent transform skipped: %s", exc)
        win_w = max(dem_ext.xMinimum(), lon - window_pad_deg)
        win_e = min(dem_ext.xMaximum(), lon + window_pad_deg)
        win_s = max(dem_ext.yMinimum(), lat - window_pad_deg)
        win_n = min(dem_ext.yMaximum(), lat + window_pad_deg)
        if win_e > win_w + 1e-4 and win_n > win_s + 1e-4:
            win_rect = QgsRectangle(win_w, win_s, win_e, win_n)
            dem_grid = _sample_raster_grid_for_extent(dem_layer, win_rect, 130, 130)
            overland_res = trace_dem_raindrop_path(
                dem_grid,
                (win_w, win_s, win_e, win_n),
                lon,
                lat,
                drainage_features=drain_features or None,
                stream_snap_m=65.0,
            )

    # Stage B — Stream Channel & Upstream Tributary Network Trace
    stream_seed_lon, stream_seed_lat = lon, lat
    if overland_res and overland_res.get("found") and overland_res.get("overland_coords"):
        ov_coords = overland_res["overland_coords"]
        if len(ov_coords) >= 2:
            flow_features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "flow_role": "Overland Hillslope Runoff",
                        "hop": 0,
                        "stream_order": 0,
                        "length_km": overland_res["overland_km"],
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[p[0], p[1]] for p in ov_coords],
                    },
                }
            )
            combined_downstream_coords.extend(ov_coords)
        if overland_res.get("stream_entry_point"):
            stream_seed_lon, stream_seed_lat = overland_res["stream_entry_point"]
        elif overland_res.get("end_point"):
            stream_seed_lon, stream_seed_lat = overland_res["end_point"]

    if drain_features:
        stream_res = trace_drainage_stream_network(drain_features, stream_seed_lon, stream_seed_lat)
        if stream_res.get("found"):
            # If no DEM was loaded (or overland didn't quite reach the stream), add a clean connector to stream entry
            snap_pt = stream_res.get("snap_point")
            if snap_pt and not (overland_res and overland_res.get("reached_stream")):
                conn_start = (stream_seed_lon, stream_seed_lat)
                if conn_start != snap_pt:
                    flow_features.append(
                        {
                            "type": "Feature",
                            "properties": {
                                "flow_role": "Overland Hillslope Runoff",
                                "hop": 0,
                                "stream_order": 0,
                                "length_km": round((stream_res.get("snap_distance_m") or 0.0) / 1000.0, 3),
                            },
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[conn_start[0], conn_start[1]], [snap_pt[0], snap_pt[1]]],
                            },
                        }
                    )
                    if not combined_downstream_coords:
                        combined_downstream_coords.extend([conn_start, snap_pt])
                    else:
                        combined_downstream_coords.append(snap_pt)
            flow_features.extend(stream_res["feature_collection"]["features"])
            if stream_res.get("downstream_coords"):
                combined_downstream_coords.extend(stream_res["downstream_coords"])

    if not flow_features:
        raise ValueError("Could not trace a downhill water-flow path at the clicked location (outside DEM/drainage bounds).")

    # Stage C — Longitudinal Elevation Profile PNG Chart
    profile_pts: List[Tuple[float, float]] = []
    if dem_layer is not None and len(combined_downstream_coords) >= 2:
        profile_pts = sample_flow_elevation_profile(combined_downstream_coords, _make_dem_point_sampler(dem_layer))
    elif overland_res and overland_res.get("elevation_profile"):
        profile_pts = overland_res["elevation_profile"]

    profile_b64 = ""
    start_elev_m = None
    end_elev_m = None
    total_drop_m = None
    if len(profile_pts) >= 2:
        start_elev_m = profile_pts[0][1]
        end_elev_m = profile_pts[-1][1]
        total_drop_m = round(max(0.0, start_elev_m - end_elev_m), 1)
        profile_b64 = render_sparkline_png_base64([p[1] for p in profile_pts], line_color="#0284c7", zero_line=False)

    outlet_pt = (
        stream_res["outlet_point"]
        if (stream_res and stream_res.get("outlet_point"))
        else (overland_res["end_point"] if overland_res else combined_downstream_coords[-1])
    )
    overland_km = overland_res["overland_km"] if (overland_res and overland_res.get("found")) else round(
        (stream_res.get("snap_distance_m") or 0.0) / 1000.0 if stream_res else 0.0, 3
    )
    downstream_km = stream_res["downstream_km"] if (stream_res and stream_res.get("found")) else 0.0
    total_flow_km = round(overland_km + downstream_km, 2)
    mean_gradient_pct = (
        round((total_drop_m / max(10.0, total_flow_km * 1000.0)) * 100.0, 2)
        if (total_drop_m is not None and total_flow_km > 0)
        else None
    )

    # Render directional arrow flow path layer & drop/outlet markers on QGIS canvas
    lines_layer = create_categorized_memory_layer(
        f"Water Flow Path ({lat:.4f}, {lon:.4f})",
        {"type": "FeatureCollection", "features": flow_features},
        category_field="flow_role",
        category_colors={
            "Overland Hillslope Runoff": "#d97706",
            "Downstream Flow Path to Outlet": "#1d4ed8",
            "Upstream Contributing Tributaries": "#38bdf8",
        },
        group_name="Water Flow & Hydrology",
        analytic_id=f"water_flow_lines:{scope_id}",
        replace_existing=True,
        directional_arrows=True,
        line_widths={
            "Overland Hillslope Runoff": 0.90,
            "Downstream Flow Path to Outlet": 1.35,
            "Upstream Contributing Tributaries": 0.65,
        },
        dashed_categories=("Overland Hillslope Runoff",),
    )

    pt_feats = [
        {
            "type": "Feature",
            "properties": {"marker_role": "Raindrop / Source Point", "lat": round(lat, 5), "lon": round(lon, 5)},
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
        }
    ]
    if outlet_pt is not None:
        end_lbl = (
            "Natural Ponding Sink"
            if (overland_res and overland_res.get("stopped_at_sink") and not (stream_res and stream_res.get("found")))
            else "Downstream Outlet"
        )
        pt_feats.append(
            {
                "type": "Feature",
                "properties": {"marker_role": end_lbl, "lat": round(outlet_pt[1], 5), "lon": round(outlet_pt[0], 5)},
                "geometry": {"type": "Point", "coordinates": [outlet_pt[0], outlet_pt[1]]},
            }
        )
    pts_layer = create_categorized_memory_layer(
        "Water Flow Drop & Outlet Markers",
        {"type": "FeatureCollection", "features": pt_feats},
        category_field="marker_role",
        category_colors={
            "Raindrop / Source Point": "#dc2626",
            "Downstream Outlet": "#0f766e",
            "Natural Ponding Sink": "#7c3aed",
        },
        group_name="Water Flow & Hydrology",
        analytic_id=f"water_flow_pts:{scope_id}",
        replace_existing=True,
    )

    return {
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "lines_layer": lines_layer,
        "points_layer": pts_layer,
        "overland_km": overland_km,
        "downstream_km": downstream_km,
        "total_flow_km": total_flow_km,
        "upstream_tributary_count": stream_res["upstream_tributary_count"] if stream_res else 0,
        "upstream_channel_km": stream_res["upstream_channel_km"] if stream_res else 0.0,
        "orders_traversed": stream_res["orders_traversed"] if stream_res else [],
        "confluence_count": stream_res["confluence_count"] if stream_res else 0,
        "used_dem": dem_layer is not None,
        "used_drainage": bool(stream_res and stream_res.get("found")),
        "stopped_at_sink": bool(overland_res and overland_res.get("stopped_at_sink")),
        "start_elev_m": start_elev_m,
        "end_elev_m": end_elev_m,
        "total_drop_m": total_drop_m,
        "mean_gradient_pct": mean_gradient_pct,
        "profile_png_b64": profile_b64,
        "outlet_point": outlet_pt,
    }


def run_terrain_surface_flow_simulation_qgis(
    dem_layer: QgsRasterLayer,
    extent_wgs84: QgsRectangle,
    *,
    grid_dim: int = 115,
    scope_id: str = "map",
) -> Dict[str, Any]:
    """Simulate regional D8 surface flow direction arrows, valley corridors, and ponding sinks from any DEM."""
    width_deg = max(1e-6, extent_wgs84.width())
    height_deg = max(1e-6, extent_wgs84.height())
    aspect = width_deg / height_deg
    cols = grid_dim if aspect >= 1.0 else max(28, int(round(grid_dim * aspect)))
    rows = max(28, int(round(grid_dim / aspect))) if aspect >= 1.0 else grid_dim

    dem_grid = _sample_raster_grid_for_extent(dem_layer, extent_wgs84, cols, rows)
    sim = simulate_dem_surface_flow_field(
        dem_grid,
        (extent_wgs84.xMinimum(), extent_wgs84.yMinimum(), extent_wgs84.xMaximum(), extent_wgs84.yMaximum()),
        arrow_stride=max(4, min(cols, rows) // 18),
        channel_threshold_cells=max(14, (rows * cols) // 550),
    )

    lines_layer = create_categorized_memory_layer(
        f"Terrain Water Flow & Runoff ({dem_layer.name()[:24]})",
        sim["lines_collection"],
        category_field="flow_role",
        category_colors={
            "Major Valley Flow Corridor": "#1e3a8a",
            "Collector Nala / Runoff Channel": "#0284c7",
            "Hillslope Overland Flow": "#38bdf8",
        },
        group_name="Water Flow & Hydrology",
        analytic_id=f"terrain_flow_lines:{scope_id}",
        replace_existing=True,
        directional_arrows=True,
        line_widths={
            "Major Valley Flow Corridor": 1.30,
            "Collector Nala / Runoff Channel": 0.80,
            "Hillslope Overland Flow": 0.44,
        },
    )
    sinks_layer = None
    if sim["sinks_collection"]["features"]:
        sinks_layer = create_categorized_memory_layer(
            "Natural Ponding & Depression Sinks",
            sim["sinks_collection"],
            category_field="flow_role",
            category_colors={"Natural Ponding / Depression Sink": "#0d9488"},
            group_name="Water Flow & Hydrology",
            analytic_id=f"terrain_flow_sinks:{scope_id}",
            replace_existing=True,
        )

    return {
        "dem_name": dem_layer.name(),
        "lines_layer": lines_layer,
        "sinks_layer": sinks_layer,
        "summary": sim["summary"],
    }


def build_oriented_channel_layer_qgis(
    title: str,
    fc: Dict[str, Any],
    *,
    kind: str = "river",
    dem_layer: Optional[QgsRasterLayer] = None,
    reference_drainage_fc: Optional[Dict[str, Any]] = None,
    scope_id: str = "map",
) -> Tuple[QgsVectorLayer, Dict[str, Any]]:
    """Orient River or Canal polylines downhill and load them with animated directional flow styling."""
    sc_filter = scope_id if "/" in str(scope_id or "") else ""
    if dem_layer is None:
        dem_layer = find_best_loaded_dem_layer(scope_id=sc_filter) or find_best_loaded_dem_layer()
    dem_fn = _make_dem_point_sampler(dem_layer) if dem_layer is not None else None
    ref_feats = (reference_drainage_fc or {}).get("features") or None
    if ref_feats is None:
        d_lyr = find_best_loaded_drainage_layer(scope_id=sc_filter) or find_best_loaded_drainage_layer()
        if d_lyr is not None:
            ref_feats = _extract_vector_layer_features_wgs84(d_lyr)

    oriented = orient_channels_downhill(
        fc.get("features") or (),
        dem_sample_fn=dem_fn,
        reference_drainage_features=ref_feats,
    )
    is_canal = kind.lower() == "canal"
    layer = create_categorized_memory_layer(
        title,
        oriented["feature_collection"],
        category_field="flow_role",
        category_colors={"Channel": "#7c3aed" if is_canal else "#1d4ed8"},
        group_name="Water Flow & Hydrology",
        analytic_id=f"oriented_{kind}:{scope_id}",
        replace_existing=True,
        directional_arrows=True,
    )
    if is_canal:
        apply_canal_flow_style(layer)
    else:
        apply_river_flow_style(layer)
    return layer, oriented


def run_mws_inflow_outflow_qgis(
    mws_uid: str,
    mws_poly_fc: Dict[str, Any],
    *,
    connectivity_fc: Optional[Dict[str, Any]] = None,
    drainage_fc: Optional[Dict[str, Any]] = None,
    river_fc: Optional[Dict[str, Any]] = None,
    canal_fc: Optional[Dict[str, Any]] = None,
    dem_layer: Optional[QgsRasterLayer] = None,
    scope_id: str = "map",
) -> Dict[str, Any]:
    """Visualize how water enters a clicked MWS, moves inside it, and exits to downstream MWS/rivers."""
    sc_filter = scope_id if "/" in str(scope_id or "") else ""
    if dem_layer is None:
        dem_layer = find_best_loaded_dem_layer(scope_id=sc_filter) or find_best_loaded_dem_layer()
    dem_fn = _make_dem_point_sampler(dem_layer) if dem_layer is not None else None

    drain_feats = list((drainage_fc or {}).get("features") or [])
    if not drain_feats:
        d_lyr = find_best_loaded_drainage_layer(scope_id=sc_filter) or find_best_loaded_drainage_layer()
        if d_lyr is not None:
            drain_feats = _extract_vector_layer_features_wgs84(d_lyr)

    river_feats = list((river_fc or {}).get("features") or [])
    if river_feats:
        river_feats = orient_channels_downhill(
            river_feats, dem_sample_fn=dem_fn, reference_drainage_features=drain_feats or None
        )["feature_collection"]["features"]

    canal_feats = list((canal_fc or {}).get("features") or [])
    if canal_feats:
        canal_feats = orient_channels_downhill(
            canal_feats, dem_sample_fn=dem_fn, reference_drainage_features=drain_feats or None
        )["feature_collection"]["features"]

    res = analyze_mws_inflow_outflow(
        mws_uid,
        mws_poly_fc.get("features") or (),
        connectivity_features=(connectivity_fc or {}).get("features") or (),
        drainage_features=drain_feats,
        river_features=river_feats,
        canal_features=canal_feats,
    )

    catch_lyr = create_categorized_memory_layer(
        f"MWS Inflow & Outflow Catchments ({mws_uid})",
        res["catchments_collection"],
        category_field="mws_flow_role",
        category_colors={
            "Selected Micro-Watershed": "#f59e0b",
            "Direct Inflow MWS (Enters Here)": "#38bdf8",
            "Upstream Ridge Catchment": "#93c5fd",
            "Direct Receiving MWS (Exits Here)": "#10b981",
            "Downstream Valley Cascade": "#99f6e4",
        },
        group_name="Water Flow & Hydrology",
        analytic_id=f"mws_io_catchments:{scope_id}",
        replace_existing=True,
    )

    chan_lyr = None
    if res["channels_collection"]["features"]:
        chan_lyr = create_categorized_memory_layer(
            f"MWS Inflow, Internal & Outflow Channels ({mws_uid})",
            res["channels_collection"],
            category_field="flow_role",
            category_colors={
                "Inflow Channel (Entering MWS)": "#06b6d4",
                "Internal MWS Drainage": "#2563eb",
                "Canal Flow": "#7c3aed",
                "Outflow Channel (Leaving MWS)": "#059669",
            },
            group_name="Water Flow & Hydrology",
            analytic_id=f"mws_io_channels:{scope_id}",
            replace_existing=True,
            directional_arrows=True,
            line_widths={
                "Inflow Channel (Entering MWS)": 1.25,
                "Internal MWS Drainage": 0.85,
                "Canal Flow": 1.30,
                "Outflow Channel (Leaving MWS)": 1.40,
            },
        )

    gates_lyr = None
    if res["gates_collection"]["features"]:
        gates_lyr = create_categorized_memory_layer(
            f"MWS Inflow & Outflow Boundary Gates ({mws_uid})",
            res["gates_collection"],
            category_field="gate_role",
            category_colors={
                "Inflow Entry (Water Enters MWS)": "#0284c7",
                "Outflow Exit (Water Leaves MWS)": "#dc2626",
            },
            group_name="Water Flow & Hydrology",
            analytic_id=f"mws_io_gates:{scope_id}",
            replace_existing=True,
        )

    res["catchments_layer"] = catch_lyr
    res["channels_layer"] = chan_lyr
    res["gates_layer"] = gates_lyr
    return res


def render_mws_inflow_outflow_html(info: Dict[str, Any]) -> str:
    """Render plain-English summary of how water enters, moves inside, and exits a clicked MWS."""
    uid = html_lib.escape(str(info["mws_uid"]))
    up_list = ", ".join(info.get("immediate_upstream_uids") or []) or "None (Headwater Ridge)"
    dn_list = ", ".join(info.get("immediate_downstream_uids") or []) or "Block / Basin Outlet"
    headwater_badge = (
        "<span style='background:#0284c7;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;'>"
        "Headwater Ridge MWS — 100% Local Rainfall</span>"
        if info.get("is_headwater_ridge")
        else f"<span style='background:#0f766e;color:#fff;padding:1px 6px;border-radius:3px;font-size:10px;'>"
        f"Receiving Watershed ({info['total_upstream_mws']} Upstream MWS · {info['upstream_area_ha']:,.0f} ha)</span>"
    )
    parts = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Water Inflow &amp; Outflow — MWS {uid}</h3>",
        f"<div style='margin-bottom:6px;'>{headwater_badge}</div>",
        "<div style='background:#f8fafc;border:1px solid #cbd5e1;border-radius:4px;padding:6px 8px;font-size:11px;margin-bottom:6px;'>"
        f"<b>1. How Water Enters (Inflow):</b> {info['inflow_gate_count']} channel entry gate(s) · "
        f"Direct Inflow MWS: <b>{html_lib.escape(up_list)}</b><br/>"
        f"<b>2. Inside MWS {uid} ({info['mws_area_ha']:,.0f} ha):</b> "
        f"Streams: <b>{info['internal_stream_km']:.1f} km</b>"
        + (f" · Rivers: <b>{info['river_km']:.1f} km</b>" if info.get("river_km") else "")
        + (f" · Canals: <b>{info['canal_km']:.1f} km</b> ({html_lib.escape(', '.join(info['canal_names']))})" if info.get("canal_km") else "")
        + "<br/>"
        f"<b>3. Where Water Exits (Outflow):</b> {info['outflow_gate_count']} exit pour point(s) → "
        f"Direct Receiving MWS: <b>{html_lib.escape(dn_list)}</b> "
        f"({info['total_downstream_mws']} downstream MWS in cascade)</div>",
        "<p style='font-size:11px;color:#334155;'>Click <b>▶ Play</b> in the Water Flow Animator to watch live "
        "inflow currents enter through cyan gates, traverse internal streams &amp; canals, and exit through "
        "emerald outflow channels into downstream watersheds.</p></body></html>",
    ]
    return "\n".join(parts)


def build_fortnightly_wb_animation_layer_qgis(
    wb_fc: Dict[str, Any],
    *,
    metric: str = "RunOff",
    max_steps: int = 52,
    scope_id: str = "map",
) -> Dict[str, Any]:
    """Build a zero-copy multi-step memory polygon layer for live 14-day Water Balance animation."""
    parsed = extract_fortnightly_water_balance_series(
        wb_fc.get("features") or (),
        metric=metric,
        max_steps=max_steps,
    )
    steps = parsed["steps"]
    breaks = parsed["breaks"]
    diverging = parsed["diverging"]

    project = QgsProject.instance()
    analytic_id = f"anim_wb_14d:{scope_id}"
    if hasattr(project, "mapLayers") and hasattr(project, "removeMapLayer"):
        for existing in list(project.mapLayers().values()):
            if existing is None:
                continue
            eid = existing.customProperty("corestack/analytic_id", "") if hasattr(existing, "customProperty") else ""
            if eid == analytic_id:
                try:
                    project.removeMapLayer(existing.id())
                except Exception as exc:
                    _LOG.debug("Removing prior animated WB layer skipped: %s", exc)

    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", f"14-Day Water Balance ({metric})", "memory")
    dp = layer.dataProvider()
    col_names = [s["col_name"] for s in steps]
    dp.addAttributes([QgsField("uid", QVariant.String)] + [QgsField(c, QVariant.Double) for c in col_names])
    layer.updateFields()
    qfields = layer.fields()

    qfeats: List[QgsFeature] = []
    for row in parsed["features"]:
        qg = _geojson_to_qgs_geom(row.get("geometry"))
        if qg is None or qg.isEmpty():
            continue
        qf = QgsFeature(qfields)
        qf.setGeometry(qg)
        qf.setAttributes([row["uid"]] + [row["values"].get(c) for c in col_names])
        qfeats.append(qf)
    if qfeats:
        dp.addFeatures(qfeats)
    layer.updateExtents()
    if hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/analytic_id", analytic_id)

    ramp = (
        ("#b91c1c", "#f97316", "#fef3c7", "#34d399", "#047857")
        if diverging
        else ("#fef3c7", "#bae6fd", "#38bdf8", "#0284c7", "#1e3a8a")
    )
    labels = (
        ("High Draft (< -15 mm)", "Moderate Draft (-15 to -2 mm)", "Neutral (-2 to +2 mm)", "Recharge (+2 to +25 mm)", "Strong Recharge (> +25 mm)")
        if diverging
        else ("Dry / Near Zero", "Low", "Moderate", "High", "Peak Pulse")
    )

    def _make_renderer(col_name: str):
        ranges = []
        for idx, (lo, hi) in enumerate(breaks):
            sym = QgsFillSymbol.createSimple(
                {"color": ramp[idx], "outline_color": "#475569", "outline_width": "0.22"}
            )
            sym.setOpacity(0.74)
            lbl = labels[idx] if idx < len(labels) else f"{lo:.1f} – {hi:.1f}"
            ranges.append(QgsRendererRange(lo, hi, sym, lbl))
        return QgsGraduatedSymbolRenderer(col_name, ranges)

    layer.setRenderer(_make_renderer(col_names[0]))
    root = project.layerTreeRoot() if hasattr(project, "layerTreeRoot") else None
    if root is not None:
        top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
        sub = top.findGroup("Water Flow & Hydrology") or top.insertGroup(0, "Water Flow & Hydrology")
        project.addMapLayer(layer, False)
        sub.addLayer(layer)
    else:
        project.addMapLayer(layer)

    return {
        "layer": layer,
        "steps": steps,
        "metric": metric,
        "renderer_builder": _make_renderer,
        "feature_count": len(qfeats),
    }


def build_waterbodies_seasonal_animation_layer_qgis(
    swb_fc: Dict[str, Any],
    *,
    scope_id: str = "map",
) -> Dict[str, Any]:
    """Build a zero-copy memory polygon layer animating Surface Water Bodies filling & drying (Kharif->Rabi->Zaid)."""
    parsed = extract_waterbody_seasonal_series(swb_fc.get("features") or ())
    steps = parsed["steps"]

    project = QgsProject.instance()
    analytic_id = f"anim_swb_seasonal:{scope_id}"
    if hasattr(project, "mapLayers") and hasattr(project, "removeMapLayer"):
        for existing in list(project.mapLayers().values()):
            if existing is None:
                continue
            eid = existing.customProperty("corestack/analytic_id", "") if hasattr(existing, "customProperty") else ""
            if eid == analytic_id:
                try:
                    project.removeMapLayer(existing.id())
                except Exception as exc:
                    _LOG.debug("Removing prior animated SWB layer skipped: %s", exc)

    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", "Waterbodies Fill & Dry Cycle (Kharif → Zaid)", "memory")
    dp = layer.dataProvider()
    col_names = [s["col_name"] for s in steps]
    dp.addAttributes(
        [QgsField("wb_id", QVariant.String), QgsField("category_sq_m", QVariant.String)]
        + [QgsField(c, QVariant.Double) for c in col_names]
    )
    layer.updateFields()
    qfields = layer.fields()

    qfeats: List[QgsFeature] = []
    for row in parsed["features"]:
        qg = _geojson_to_qgs_geom(row.get("geometry"))
        if qg is None or qg.isEmpty():
            continue
        qf = QgsFeature(qfields)
        qf.setGeometry(qg)
        qf.setAttributes([row["wb_id"], row["category_sq_m"]] + [row["values"].get(c, 0.0) for c in col_names])
        qfeats.append(qf)
    if qfeats:
        dp.addFeatures(qfeats)
    layer.updateExtents()
    if hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/analytic_id", analytic_id)

    tiers = [
        (-0.1, 2.0, "Dry / Parched Bed (0–2%)", "#fef3c7", "#d97706", "0.35", 0.50),
        (2.0, 25.0, "Shallow / Shrinking (2–25%)", "#bae6fd", "#0284c7", "0.35", 0.78),
        (25.0, 55.0, "Moderately Filled (25–55%)", "#38bdf8", "#0369a1", "0.45", 0.88),
        (55.0, 80.0, "Well-Filled Tank (55–80%)", "#0284c7", "#1e40af", "0.55", 0.94),
        (80.0, 101.0, "Brimming / Perennial (80–100%)", "#1e3a8a", "#38bdf8", "0.70", 0.98),
    ]

    def _make_renderer(col_name: str):
        ranges = []
        for lo, hi, lbl, fill_c, out_c, ow, op in tiers:
            sym = QgsFillSymbol.createSimple(
                {"color": fill_c, "outline_color": out_c, "outline_width": ow}
            )
            sym.setOpacity(op)
            ranges.append(QgsRendererRange(lo, hi, sym, lbl))
        return QgsGraduatedSymbolRenderer(col_name, ranges)

    layer.setRenderer(_make_renderer(col_names[0]))
    root = project.layerTreeRoot() if hasattr(project, "layerTreeRoot") else None
    if root is not None:
        top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
        sub = top.findGroup("Water Flow & Hydrology") or top.insertGroup(0, "Water Flow & Hydrology")
        project.addMapLayer(layer, False)
        sub.insertLayer(0, layer)
    else:
        project.addMapLayer(layer)

    return {
        "layer": layer,
        "steps": steps,
        "renderer_builder": _make_renderer,
        "feature_count": len(qfeats),
    }


def render_water_flow_trace_html(info: Dict[str, Any]) -> str:
    """Render practitioner-friendly hydrological flow summary + longitudinal elevation profile PNG."""
    orders = info.get("orders_traversed") or []
    order_str = " → ".join(f"Order {o}" for o in orders) if orders else "Overland Hillslope (DEM)"
    parts = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Water Flow Path from ({info['lat']}, {info['lon']})</h3>",
        "<div style='background:#f0f9ff;border:1px solid #bae6fd;border-radius:4px;padding:6px 8px;font-size:11px;margin-bottom:6px;'>"
        f"<b>Total Downstream Travel:</b> {info['total_flow_km']:.2f} km "
        f"(Overland: {info['overland_km']:.2f} km · Stream Channel: {info['downstream_km']:.2f} km)<br/>"
        f"<b>Channel Progression:</b> {html_lib.escape(order_str)}"
        + (f" ({info['confluence_count']} confluence(s))" if info.get("confluence_count") else "")
        + "<br/>"
        f"<b>Upstream Contributing Tributaries:</b> {info['upstream_tributary_count']} segments ({info['upstream_channel_km']:.2f} km)",
    ]
    if info.get("start_elev_m") is not None and info.get("end_elev_m") is not None:
        grad_part = f" · Avg Slope: <b>{info['mean_gradient_pct']}%</b>" if info.get("mean_gradient_pct") is not None else ""
        parts.append(
            f"<br/><b>Elevation Drop:</b> {info['start_elev_m']:.1f} m → {info['end_elev_m']:.1f} m "
            f"(<b>Δ {info['total_drop_m']:.1f} m</b>{grad_part})"
        )
    parts.append("</div>")

    if info.get("profile_png_b64"):
        parts.append(
            html_chart_img(
                info["profile_png_b64"],
                f"Longitudinal Elevation Profile ({info['start_elev_m']:.0f} m → {info['end_elev_m']:.0f} m over {info['total_flow_km']:.2f} km)",
            )
        )

    # Actionable NRM insight based on terrain slope & stream order
    recs: List[str] = []
    if info.get("overland_km", 0) >= 0.15:
        recs.append("Amber dashed arrows show overland hillslope runoff before entering the stream — ideal zone for field bunds, contour trenches, or diversion drains.")
    if orders and orders[0] <= 2:
        recs.append(f"Enters a headwater Order {orders[0]} stream — suitable for loose-boulder gully plugs, gabion structures, or small percolation tanks.")
    elif orders and orders[0] >= 3:
        recs.append(f"Enters an Order {orders[0]} mid-order channel with {info['upstream_tributary_count']} upstream tributaries — assess peak discharge and treat upstream ridge rills first.")
    if info.get("stopped_at_sink") and not info.get("used_drainage"):
        recs.append("Overland runoff terminates in a natural topographic depression — potential farm-pond or recharge-pit storage location.")
    if recs:
        parts.append("<ul style='margin:4px 0 0 16px;padding:0;font-size:11px;color:#334155;'>")
        for r in recs:
            parts.append(f"<li>{html_lib.escape(r)}</li>")
        parts.append("</ul>")
    parts.append("</body></html>")
    return "\n".join(parts)


def render_surface_flow_simulation_html(info: Dict[str, Any]) -> str:
    """Render regional DEM terrain flow direction & runoff accumulation summary."""
    s = info["summary"]
    parts = [
        "<html><body style='font-family:sans-serif;font-size:12px;color:#1e293b;'>",
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Simulated Surface Water Flow — {html_lib.escape(info['dem_name'])}</h3>",
        "<div style='background:#f0fdfa;border:1px solid #99f6e4;border-radius:4px;padding:6px 8px;font-size:11px;margin-bottom:6px;'>"
        f"<b>Elevation Range:</b> {s['min_elev_m']:.0f} m – {s['max_elev_m']:.0f} m (Relief: <b>{s['relief_m']:.0f} m</b>)<br/>"
        f"<b>Peak Runoff Corridor Catchment:</b> {s['max_catchment_ha']:,.1f} ha · "
        f"<b>Steep Slopes (&ge;8%):</b> {s['steep_area_pct']:.1f}%<br/>"
        f"<b>Mapped Flow Vectors:</b> {s['hillslope_arrows']} hillslope arrows · "
        f"{s['collector_cells']} collector cells · {s['valley_corridor_cells']} valley corridor cells · "
        f"<b>{s['sink_count']} natural ponding sinks</b></div>"
        "<p style='font-size:11px;color:#334155;'>Sky-blue arrows show downhill hillside drainage; ocean-blue lines mark "
        "collector nalas; deep-navy arrows show major valley runoff corridors; teal points highlight natural topographic "
        "depressions where surface water pools naturally.</p></body></html>",
    ]
    return "\n".join(parts)
