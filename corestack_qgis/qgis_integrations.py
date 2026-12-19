"""Native PyQGIS desktop integrations for CoRE Stack Explorer.

Harnesses QGIS desktop capabilities directly on loaded CoRE Stack & user layers:
  1. Custom AOI / Polygon Zonal Landscape & CLART Breakdown (QgsRasterDataProvider.block + QgsGeometryEngine)
  2. Programmable NRM Intervention Site Suitability Layer Generator
  3. Native QGIS Temporal Controller Configuration (QgsDateTimeRange for 2017-2025 agricultural years)
  4. Print-Ready Watershed Planning Map Layout Composer (QgsPrintLayout -> Layout Designer)
  5. Styled Memory Vector Layer Builders for Watershed Stress Diagnostics & Ridge-to-Valley Flow Chains
"""

from __future__ import annotations

import html as html_lib
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDateTimeRange,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGeometry,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPointXY,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsRendererCategory,
    QgsUnitTypes,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QDate, QDateTime, QTime, QVariant
from qgis.PyQt.QtGui import QColor, QFont

from .core import (
    NRM_SUITABILITY_PRESETS,
    compute_nrm_suitability_grid,
    extract_year_from_layer_name,
    html_horizontal_bars,
    infer_corestack_layer_key,
    interpret_raster_value,
)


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
        except Exception:
            pass

    # Portable fallback via provider.sample()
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

    feats = list(aoi_layer.selectedFeatures()) if (selected_only and hasattr(aoi_layer, "selectedFeatures")) else list(aoi_layer.getFeatures())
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

    # Pre-compute inside-polygon boolean mask (using fast GEOS prepareGeometry if available)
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
            grid = _sample_raster_grid_for_extent(lyr, bbox, cols, rows)
            sample_vals: List[float] = [
                grid[r][c]
                for r in range(rows)
                for c in range(cols)
                if mask[r][c] and grid[r][c] is not None
            ]
            if not sample_vals:
                continue

            first_interp = interpret_raster_value(lkey, sample_vals[0])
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
                    meta = interpret_raster_value(lkey, float(iv))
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
            hit_count = 0
            for f in lyr.getFeatures():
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


def create_categorized_memory_layer(
    name: str,
    fc: Dict[str, Any],
    *,
    category_field: str,
    category_colors: Dict[str, str],
    group_name: str = "CoRE Stack Analytics",
) -> QgsVectorLayer:
    """Create a styled categorized polygon memory layer in QGIS from a GeoJSON FeatureCollection."""
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
    dp = layer.dataProvider()
    features_raw = fc.get("features") or []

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
        geom = feat.get("geometry")
        if not geom:
            continue
        qf = QgsFeature(qfields)
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        if gtype == "Polygon" and coords:
            qf.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in coords]))
        elif gtype == "MultiPolygon" and coords:
            polys = [[[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in poly] for poly in coords]
            if hasattr(QgsGeometry, "fromMultiPolygonXY"):
                qf.setGeometry(QgsGeometry.fromMultiPolygonXY(polys))
            else:
                qf.setGeometry(QgsGeometry.fromPolygonXY(polys[0]))
        props = feat.get("properties") or {}
        qf.setAttributes([props.get(c) for c in col_order])
        qfeats.append(qf)

    if qfeats:
        dp.addFeatures(qfeats)
    layer.updateExtents()

    try:
        categories = []
        for cat_val, hex_col in category_colors.items():
            sym = QgsFillSymbol.createSimple(
                {"color": hex_col, "outline_color": "#1e293b", "outline_width": "0.35"}
            )
            sym.setOpacity(0.72)
            categories.append(QgsRendererCategory(cat_val, sym, str(cat_val)))
        layer.setRenderer(QgsCategorizedSymbolRenderer(category_field, categories))
    except Exception:
        pass

    project = QgsProject.instance()
    root = project.layerTreeRoot() if hasattr(project, "layerTreeRoot") else None
    if root is not None:
        top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
        sub = top.findGroup(group_name) or top.addGroup(group_name)
        project.addMapLayer(layer, False)
        sub.insertLayer(0, layer)
    else:
        project.addMapLayer(layer)
    return layer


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
    dx = width_deg / float(cols)
    dy = height_deg / float(rows)
    cell_ha = round(_approx_pixel_area_ha(dx, dy, (extent_wgs84.yMinimum() + extent_wgs84.yMaximum()) / 2.0), 3)

    preset_meta = NRM_SUITABILITY_PRESETS.get(preset_id, {"title": preset_id, "criteria": ""})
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
            label = "High Priority" if tier == 2 else "Moderate Priority"
            feats.append(
                {
                    "type": "Feature",
                    "properties": {
                        "suitability": label,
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

    layer = create_categorized_memory_layer(
        preset_meta["title"],
        {"type": "FeatureCollection", "features": feats},
        category_field="suitability",
        category_colors={"High Priority": "#15803d", "Moderate Priority": "#f59e0b"},
        group_name="NRM Planning & Suitability",
    )
    return layer, {
        "preset": preset_meta,
        "used_layers": used_layers,
        "high_ha": round(counts["high"] * cell_ha, 2),
        "moderate_ha": round(counts["moderate"] * cell_ha, 2),
        "candidate_cells": len(feats),
    }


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
        except Exception:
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
    """Create a publication- & Gram-Sabha-ready A4 Landscape QgsPrintLayout and open Layout Designer."""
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

    mm = QgsUnitTypes.LayoutMillimeters

    # 1. Main Map Frame (left 205 mm x 165 mm on A4 297x210 mm landscape)
    map_item = QgsLayoutItemMap(layout)
    map_item.setRect(20, 20, 20, 20)
    map_item.attemptMove(QgsLayoutPoint(10, 24, mm))
    map_item.attemptResize(QgsLayoutSize(205, 168, mm))
    if iface and hasattr(iface, "mapCanvas"):
        map_item.setExtent(iface.mapCanvas().extent())
    if hasattr(map_item, "setFrameEnabled"):
        map_item.setFrameEnabled(True)
    layout.addLayoutItem(map_item)

    # 2. Title & Subtitle Banner
    title_lbl = QgsLayoutItemLabel(layout)
    title_lbl.setText(f"{title}" + (f" — {subtitle}" if subtitle else ""))
    title_lbl.setFont(QFont("Sans Serif", 14, QFont.Bold if hasattr(QFont, "Bold") else 75))
    title_lbl.attemptMove(QgsLayoutPoint(10, 8, mm))
    title_lbl.attemptResize(QgsLayoutSize(277, 13, mm))
    layout.addLayoutItem(title_lbl)

    # 3. Legend (right column)
    legend = QgsLayoutItemLegend(layout)
    legend.setTitle("Map Legend")
    if hasattr(legend, "setLinkedMap"):
        legend.setLinkedMap(map_item)
    legend.attemptMove(QgsLayoutPoint(220, 24, mm))
    legend.attemptResize(QgsLayoutSize(68, 108, mm))
    layout.addLayoutItem(legend)

    # 4. Key Watershed Summary Callout Box (bottom-right)
    callout_text = "\n".join(summary_lines or ("Generated with CoRE Stack Explorer for QGIS",))
    callout = QgsLayoutItemLabel(layout)
    callout.setText(callout_text)
    callout.setFont(QFont("Sans Serif", 8))
    callout.attemptMove(QgsLayoutPoint(220, 136, mm))
    callout.attemptResize(QgsLayoutSize(68, 56, mm))
    if hasattr(callout, "setFrameEnabled"):
        callout.setFrameEnabled(True)
    layout.addLayoutItem(callout)

    # 5. Metric Scale Bar
    scalebar = QgsLayoutItemScaleBar(layout)
    if hasattr(scalebar, "setLinkedMap"):
        scalebar.setLinkedMap(map_item)
    if hasattr(scalebar, "setStyle"):
        scalebar.setStyle("Single Box")
    if hasattr(scalebar, "setUnits"):
        scalebar.setUnits(QgsUnitTypes.DistanceKilometers)
    if hasattr(scalebar, "setUnitLabel"):
        scalebar.setUnitLabel("km")
    scalebar.attemptMove(QgsLayoutPoint(14, 194, mm))
    scalebar.attemptResize(QgsLayoutSize(70, 10, mm))
    layout.addLayoutItem(scalebar)

    # 6. Attribution Footer
    footer = QgsLayoutItemLabel(layout)
    footer.setText("Source: CoRE Stack (https://core-stack.org) · CC-BY-4.0 / CC-BY-SA-4.0 · Respect Gram Sabha community governance")
    footer.setFont(QFont("Sans Serif", 7))
    footer.attemptMove(QgsLayoutPoint(95, 197, mm))
    footer.attemptResize(QgsLayoutSize(192, 8, mm))
    layout.addLayoutItem(footer)

    mgr.addLayout(layout)
    if iface and hasattr(iface, "openLayoutDesigner"):
        try:
            iface.openLayoutDesigner(layout)
        except Exception:
            pass
    return layout
