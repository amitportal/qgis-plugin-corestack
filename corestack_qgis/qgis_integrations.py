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
    compute_custom_raster_rule_grid,
    compute_nrm_suitability_grid,
    compute_numeric_distribution,
    extract_year_from_layer_name,
    html_chart_img,
    html_horizontal_bars,
    infer_corestack_layer_key,
    interpret_raster_value,
    render_histogram_png_base64,
)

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

    try:
        categories = []
        for cat_val, hex_col in category_colors.items():
            if geom_family == "LineString":
                sym = QgsLineSymbol.createSimple({"color": hex_col, "width": "1.1"})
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
        sub = top.findGroup(group_name) or top.addGroup(group_name)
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

    # 3. Title & Subtitle Banner (Qt5 + Qt6 safe bold font)
    title_lbl = QgsLayoutItemLabel(layout)
    title_lbl.setText(f"{title}" + (f" — {subtitle}" if subtitle else ""))
    title_font = QFont("Sans Serif", 14)
    if hasattr(title_font, "setBold"):
        title_font.setBold(True)
    title_lbl.setFont(title_font)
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
    callout.setFont(QFont("Sans Serif", 8))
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
    footer.setFont(QFont("Sans Serif", 7))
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
