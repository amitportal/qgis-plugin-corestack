#!/usr/bin/env python3
"""Capture 10 ultra-clean, single-focus live QGIS 4.2.3 time-series & hydrology animations.

Complete physical water-balance & landscape story for Masalia Block, Dumka, Jharkhand:
  anim_01: 14-Day Rainfall (Precipitation, mm) — water arriving across 65 MWS
  anim_02: 14-Day Surface Runoff (RunOff, mm) — spatial runoff hotspots across 65 MWS
  anim_03: 14-Day Evapotranspiration (ET, mm) — crop, vegetation & soil water use
  anim_04: 14-Day Groundwater Recharge vs Draft (DeltaG, mm) — what remains vs pumping
  anim_05: 14-Day Cumulative Groundwater Storage (G, mm) — aquifer reserves filling & draining
  anim_06: 1,311 Village Waterbodies Fill & Dry Cycle (Kharif -> Rabi -> Zaid, 4 years)
  anim_07: Clean Flowing Rivers, Mayurakshi Canal & Order >= 3 Strahler Streams
  anim_08: Click-any-MWS (12_347489) Inflow/Outflow Close-Up (entry gates, canal, exit pour points)
  anim_09: 8-Year 10m IndiaSAT Seasonal Crop Cycles (2017–18 -> 2024–25, full vibrancy)
  anim_10: 9-Year Micro-Watershed Cropping Intensity Evolution (2017 -> 2025)

Run via OSGeo4W python-qgis.bat:
  C:\\Users\\kamit\\AppData\\Local\\Programs\\OSGeo4W\\bin\\python-qgis.bat scripts\\capture_clean_timeseries_animations.py
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLayerTreeModel,
    QgsProject,
    QgsPalettedRasterRenderer,
    QgsRasterLayer,
    QgsRendererRange,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas
from qgis.PyQt.QtCore import QSize, Qt, QVariant
from qgis.PyQt.QtGui import QColor, QFont, QImage, QPainter, QPen
from qgis.PyQt.QtWidgets import QApplication, QDockWidget, QMainWindow, QToolBar

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MEDIA_DIR = REPO_ROOT / "docs" / "tutorial" / "media"
FRAMES_DIR = MEDIA_DIR / "_frames_clean"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)


def _pump(ms: int = 200) -> None:
    end = time.time() + ms / 1000.0
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)


def _wait_canvas(canvas: QgsMapCanvas, ms: int = 580) -> None:
    canvas.refresh()
    canvas.waitWhileRendering()
    _pump(ms)


def _stamp_clean_hud(
    img_path: Path,
    canvas: QgsMapCanvas,
    win: QMainWindow,
    badge: str,
    title: str,
    subtitle: str,
    accent: str = "#0f766e",
    progress_frac: Optional[float] = None,
) -> None:
    """Stamp a crisp telemetry HUD bar strictly inside the central map canvas bounds."""
    img = QImage(str(img_path))
    if img.isNull():
        return
    # Map canvas geometry in window coordinates (scaled cleanly for HiDPI if needed)
    top_left = canvas.mapTo(win, canvas.rect().topLeft())
    scale_x = img.width() / max(1.0, float(win.width()))
    scale_y = img.height() / max(1.0, float(win.height()))
    cx = int(round(top_left.x() * scale_x))
    cw = int(round(canvas.width() * scale_x))

    margin = 18
    bx = cx + margin
    bw = max(480, cw - 2 * margin)
    bh = 76
    by = img.height() - bh - 18

    p = QPainter(img)
    p.setRenderHint(
        QPainter.RenderHint.Antialiasing if hasattr(QPainter, "RenderHint") else QPainter.Antialiasing
    )
    p.setBrush(QColor(15, 23, 42, 235))
    p.setPen(QPen(QColor(accent), 2))
    p.drawRoundedRect(bx, by, bw, bh, 11, 11)

    p.setBrush(QColor(accent))
    p.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else Qt.NoPen)
    p.drawRoundedRect(bx + 12, by + 12, 166, 44, 8, 8)

    f_badge = QFont("Segoe UI", 11)
    f_badge.setBold(True)
    p.setFont(f_badge)
    p.setPen(QColor("#ffffff"))
    align_c = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, "AlignmentFlag") else Qt.AlignCenter
    p.drawText(bx + 12, by + 12, 166, 44, align_c, badge)

    align_l = (
        (Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if hasattr(Qt, "AlignmentFlag")
        else (Qt.AlignVCenter | Qt.AlignLeft)
    )
    f_title = QFont("Segoe UI", 12)
    f_title.setBold(True)
    p.setFont(f_title)
    p.setPen(QColor("#f8fafc"))
    p.drawText(bx + 190, by + 8, bw - 204, 28, align_l, title)

    f_sub = QFont("Segoe UI", 10)
    p.setFont(f_sub)
    p.setPen(QColor("#cbd5e1"))
    p.drawText(bx + 190, by + 36, bw - 204, 24, align_l, subtitle)

    if progress_frac is not None:
        bar_x, bar_y, bar_w, bar_h = bx + 12, by + bh - 9, bw - 24, 4
        p.setBrush(QColor(51, 65, 85, 220))
        p.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 2, 2)
        fill_w = max(8, int(round(bar_w * max(0.0, min(1.0, progress_frac)))))
        p.setBrush(QColor(accent))
        p.drawRoundedRect(bar_x, bar_y, fill_w, bar_h, 2, 2)

    p.end()
    img.save(str(img_path))


def _grab(
    win: QMainWindow,
    canvas: QgsMapCanvas,
    dest: Path,
    badge: str,
    title: str,
    subtitle: str,
    accent: str = "#0f766e",
    progress_frac: Optional[float] = None,
) -> None:
    _pump(140)
    pm = win.grab()
    pm.save(str(dest))
    _stamp_clean_hud(dest, canvas, win, badge, title, subtitle, accent=accent, progress_frac=progress_frac)
    print(f"Captured {dest.name} ({pm.width()}x{pm.height()})")


def _reset_project(project: QgsProject) -> None:
    project.removeAllMapLayers()
    root = project.layerTreeRoot()
    for child in list(root.children()):
        root.removeChildNode(child)


def _pad_bbox(bbox: Tuple[float, float, float, float], pad_x: float = 0.05, pad_s: float = 0.14) -> Tuple[float, float, float, float]:
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    return (bbox[0] - w * pad_x, bbox[1] - h * pad_s, bbox[2] + w * pad_x, bbox[3] + h * 0.05)


def _make_clean_outline_layer(
    name: str,
    fc: Dict[str, Any],
    *,
    hollow: bool = True,
    fill_hex: str = "#f8fafc",
    outline_hex: str = "#64748b",
    outline_width: str = "0.24",
    to_bottom: bool = False,
) -> QgsVectorLayer:
    from corestack_qgis.qgis_integrations import _geojson_to_qgs_geom

    lyr = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
    dp = lyr.dataProvider()
    dp.addAttributes([QgsField("id", QVariant.String)])
    lyr.updateFields()
    qfields = lyr.fields()
    qfeats = []
    for idx, feat in enumerate(fc.get("features") or []):
        qg = _geojson_to_qgs_geom(feat.get("geometry"))
        if qg is None or qg.isEmpty():
            continue
        qf = QgsFeature(qfields)
        qf.setGeometry(qg)
        qf.setAttributes([str(idx)])
        qfeats.append(qf)
    if qfeats:
        dp.addFeatures(qfeats)
    lyr.updateExtents()
    props = {"outline_color": outline_hex, "outline_width": outline_width}
    if hollow:
        props["style"] = "no"
        props["color"] = "0,0,0,0"
    else:
        props["style"] = "solid"
        props["color"] = fill_hex
    sym = QgsFillSymbol.createSimple(props)
    lyr.setRenderer(QgsSingleSymbolRenderer(sym))
    proj = QgsProject.instance()
    root = proj.layerTreeRoot()
    proj.addMapLayer(lyr, False)
    if to_bottom:
        root.addLayer(lyr)
    else:
        root.insertLayer(0, lyr)
    return lyr


def _step_spatial_minmax(layer: QgsVectorLayer, col_name: str) -> Tuple[float, float]:
    vals = []
    idx = layer.fields().indexOf(col_name)
    if idx < 0:
        return (0.0, 0.0)
    for feat in layer.getFeatures():
        v = feat.attributes()[idx]
        if v is not None:
            try:
                fv = float(v)
                if math.isfinite(fv):
                    vals.append(fv)
            except (TypeError, ValueError):
                pass
    return (min(vals), max(vals)) if vals else (0.0, 0.0)


def main() -> None:
    qgs = QgsApplication([], True)
    qgs.initQgis()

    import corestack_qgis
    from corestack_qgis.qgis_integrations import (
        _geojson_to_qgs_geom,
        build_fortnightly_wb_animation_layer_qgis,
        build_oriented_channel_layer_qgis,
        build_waterbodies_seasonal_animation_layer_qgis,
        configure_temporal_properties_on_loaded_layers,
        render_mws_inflow_outflow_html,
        run_mws_inflow_outflow_qgis,
    )
    from corestack_qgis.styling import apply_drainage_flow_arrows_style

    project = QgsProject.instance()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))

    win = QMainWindow()
    win.setWindowTitle("QGIS 4.2.3 — CoRE Stack Explorer v0.4.2 Time-Series & Hydrology Showcase (Masalia, Dumka)")
    win.resize(1920, 1080)
    win.setStyleSheet("QMainWindow { background: #f8fafc; }")

    canvas = QgsMapCanvas(win)
    canvas.setCanvasColor(QColor("#ffffff"))
    canvas.enableAntiAliasing(True)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    win.setCentralWidget(canvas)

    tree_dock = QDockWidget("Legend & Active Layers", win)
    tree_view = QgsLayerTreeView(tree_dock)
    tree_model = QgsLayerTreeModel(project.layerTreeRoot())
    tree_model.setFlag(
        QgsLayerTreeModel.Flag.AllowNodeChangeVisibility
        if hasattr(QgsLayerTreeModel, "Flag")
        else QgsLayerTreeModel.AllowNodeChangeVisibility
    )
    tree_model.setFlag(
        QgsLayerTreeModel.Flag.ShowLegendAsTree
        if hasattr(QgsLayerTreeModel, "Flag")
        else QgsLayerTreeModel.ShowLegendAsTree
    )
    tree_view.setModel(tree_model)
    tree_dock.setWidget(tree_view)
    tree_dock.setMinimumWidth(285)
    tree_dock.setMaximumWidth(290)
    left_area = Qt.DockWidgetArea.LeftDockWidgetArea if hasattr(Qt, "DockWidgetArea") else Qt.LeftDockWidgetArea
    win.addDockWidget(left_area, tree_dock)

    bridge = QgsLayerTreeMapCanvasBridge(project.layerTreeRoot(), canvas)
    bridge.setAutoSetupOnFirstLayer(False)

    toolbar = QToolBar("CoRE Stack Toolbar", win)
    toolbar.setIconSize(QSize(30, 30))
    toolbar.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        if hasattr(Qt, "ToolButtonStyle")
        else Qt.ToolButtonTextBesideIcon
    )
    win.addToolBar(toolbar)

    class LiveIface:
        def mainWindow(self):
            return win

        def mapCanvas(self):
            return canvas

        def addDockWidget(self, area, dock_w):
            dock_w.setMinimumWidth(415)
            dock_w.setMaximumWidth(425)
            win.addDockWidget(area, dock_w)

        def removeDockWidget(self, dock_w):
            win.removeDockWidget(dock_w)

        def addToolBarIcon(self, action):
            toolbar.addAction(action)

        def removeToolBarIcon(self, action):
            toolbar.removeAction(action)

        def addPluginToWebMenu(self, _m, _a):
            pass

        def removePluginWebMenu(self, _m, _a):
            pass

        def registerLocatorFilter(self, _f):
            pass

        def deregisterLocatorFilter(self, _f):
            pass

        def openLayoutDesigner(self, _layout):
            pass

        def showAttributeTable(self, _lyr):
            pass

    iface = LiveIface()
    plugin = corestack_qgis.classFactory(iface)
    plugin.initGui()
    dock = plugin.dock
    dock._did_initial_live_sync = True
    dock.show()
    win.show()
    _pump(350)

    masalia = next(
        b
        for b in plugin.stac_index["blocks"]
        if b["state"] == "jharkhand" and b["district"] == "dumka" and b["block"] == "masalia"
    )
    scope_id = "jharkhand/dumka/masalia"
    bbox = tuple(masalia["bbox"])
    padded_bbox = _pad_bbox(bbox)

    _, series_list = plugin.stac_client.fetch_block_collection(
        masalia["collection_url"],
        state=masalia["state"],
        district=masalia["district"],
        block=masalia["block"],
        api_collection_id=masalia.get("api_collection_id", ""),
        metadata_registry=plugin.metadata_registry,
    )
    by_key = {s.layer_key: s for s in series_list}
    dock._active_block = masalia
    dock._active_series = series_list
    dock._populate_state_dropdown(preserve_block=masalia)
    dock._update_active_block_banner()
    dock.tabs.setCurrentIndex(2)  # Analyze & Plan

    def fetch_fc(lkey: str) -> Tuple[Optional[Dict[str, Any]], Optional[Path]]:
        ser = by_key.get(lkey)
        if ser is None:
            return None, None
        item = plugin.stac_client.fetch_item(ser.latest_item().href)
        dpath = plugin.stac_client.download_item_data(item, layer_key=lkey, scope=scope_id)
        return json.loads(dpath.read_text(encoding="utf-8", errors="replace")), dpath

    def fetch_raster_asset(lkey: str, year: str = "latest"):
        ser = by_key.get(lkey)
        if ser is None:
            return None, None, None, None
        ref = ser.items_by_year.get(year) if year != "latest" else ser.latest_item()
        ref = ref or ser.latest_item()
        item = plugin.stac_client.fetch_item(ref.href)
        dpath = plugin.stac_client.download_item_data(item, layer_key=lkey, scope=scope_id)
        fb = (plugin.metadata_registry.get("layers") or {}).get(lkey, {}).get("style_file_url", "")
        qml = plugin.stac_client.download_item_qml(item, fallback_style_url=fb)
        return item, dpath, qml, ref.year

    print("Pre-fetching Masalia cached GeoJSON & raster assets...")
    wb14_fc, _ = fetch_fc("water_balance_fortnightly_vector")
    swb_fc, _ = fetch_fc("surface_water_bodies_vector")
    wd_fc, _ = fetch_fc("change_in_well_depth_vector")
    ci_fc, _ = fetch_fc("cropping_intensity_vector")
    admin_fc, _ = fetch_fc("admin_boundaries_vector")
    conn_fc, _ = fetch_fc("mws_connectivity_vector")
    drain_fc, _ = fetch_fc("drainage_lines_vector")
    river_fc, _ = fetch_fc("river_vector")
    canal_fc, _ = fetch_fc("canal_vector")
    _, dem_path, _, _ = fetch_raster_asset("dem_raster")

    # =========================================================================
    # PART A: COMPLETE 5-COMPONENT WATER BALANCE STORY (P = RunOff + ET + DeltaG -> G)
    #   Rich 6-class spatial palettes so within-tehsil differences pop even at monsoon peak!
    # =========================================================================
    wb_configs = [
        (
            "a01",
            "Precipitation",
            2,
            "RAINFALL (P)",
            "14-Day Rainfall (Precipitation) — Monsoon Arriving Across 65 MWS",
            "#0284c7",
            "s01_rainfall_precipitation_peak.png",
            "14-Day Rainfall (Precipitation, mm)",
            "Watch monsoon storm cells arrive unevenly across Masalia's 65 micro-watersheds — from 0 mm summer dry spells to 189 mm localized monsoon bursts.",
            [
                (-999.0, 1.0, "Dry (0–1 mm)", "#fefce8"),
                (1.0, 20.0, "Light Rain (1–20 mm)", "#e0f2fe"),
                (20.0, 55.0, "Moderate (20–55 mm)", "#7dd3fc"),
                (55.0, 100.0, "Heavy (55–100 mm)", "#0ea5e9"),
                (100.0, 150.0, "Very Heavy (100–150 mm)", "#1d4ed8"),
                (150.0, 9999.0, "Monsoon Burst (>150 mm)", "#1e1b4b"),
            ],
        ),
        (
            "a02",
            "RunOff",
            1,
            "RUNOFF (Q)",
            "14-Day Surface Runoff — Spatial Runoff Hotspots Within Masalia",
            "#c2410c",
            "s02_surface_runoff_peak.png",
            "14-Day Surface Runoff (RunOff, mm)",
            "Watch stark spatial contrast inside one tehsil: up to 140 mm runoff surging off steep/impervious MWS while flat recharge MWS shed <15 mm.",
            [
                (-999.0, 0.2, "Zero Runoff (0 mm)", "#fffbeb"),
                (0.2, 3.0, "Low (0.2–3 mm)", "#fde68a"),
                (3.0, 15.0, "Moderate (3–15 mm)", "#fb923c"),
                (15.0, 35.0, "High (15–35 mm)", "#ea580c"),
                (35.0, 70.0, "Severe (35–70 mm)", "#0284c7"),
                (70.0, 9999.0, "Extreme Hotspot (>70 mm)", "#1e1b4b"),
            ],
        ),
        (
            "a03",
            "ET",
            1,
            "EVAPOTRANSP. (ET)",
            "14-Day Evapotranspiration (ET) — Crop & Landscape Water Consumption",
            "#65a30d",
            "s03_evapotranspiration_peak.png",
            "14-Day Evapotranspiration (ET, mm)",
            "See living vegetation and crops actively using water across the tehsil — soaring to 85+ mm/fortnight in dense cropped Kharif/Rabi corridors and dropping <10 mm in parched summer.",
            [
                (-999.0, 5.0, "Parched (<5 mm)", "#fef3c7"),
                (5.0, 18.0, "Low ET (5–18 mm)", "#ecfccb"),
                (18.0, 35.0, "Moderate (18–35 mm)", "#bef264"),
                (35.0, 55.0, "Active Crops (35–55 mm)", "#4ade80"),
                (55.0, 75.0, "High Growth (55–75 mm)", "#16a34a"),
                (75.0, 9999.0, "Peak Canopy ET (>75 mm)", "#14532d"),
            ],
        ),
        (
            "a04",
            "DeltaG",
            3,
            "GW BALANCE (ΔG)",
            "What Remains: Monsoon Aquifer Recharge (+) vs Dry-Season Pumping (-)",
            "#047857",
            "s04_groundwater_deltag_contrast.png",
            "14-Day Groundwater Recharge / Draft (DeltaG, mm)",
            "Watch aquifers fill emerald green (+59 mm mean) during Kharif rains, then flip warm orange & crimson (-37 mm) during Rabi & Zaid extraction.",
            [
                (-9999.0, -20.0, "Heavy Draft (< -20 mm)", "#b91c1c"),
                (-20.0, -5.0, "Moderate Draft (-20 to -5)", "#f97316"),
                (-5.0, 5.0, "Balanced (-5 to +5 mm)", "#fef3c7"),
                (5.0, 25.0, "Recharge (+5 to +25 mm)", "#6ee7b7"),
                (25.0, 50.0, "Strong Recharge (+25–50)", "#10b981"),
                (50.0, 9999.0, "Peak Recharge (> +50 mm)", "#065f46"),
            ],
        ),
        (
            "a05",
            "G",
            4,
            "GW STORAGE (G)",
            "Cumulative Groundwater Storage (G, mm) — Aquifers Filling & Draining",
            "#0f766e",
            "s05_groundwater_storage_peak.png",
            "14-Day Cumulative Groundwater Storage (G, mm)",
            "Track net underground reserves rising past 275–334 mm after monsoon and steadily drawing down through winter & summer — exposing chronic overdraft zones.",
            [
                (-9999.0, 0.0, "Deficit (< 0 mm)", "#fca5a5"),
                (0.0, 65.0, "Low Reserve (0–65 mm)", "#fef3c7"),
                (65.0, 140.0, "Moderate (65–140 mm)", "#99f6e4"),
                (140.0, 215.0, "Healthy (140–215 mm)", "#2dd4bf"),
                (215.0, 275.0, "High Reserve (215–275)", "#0d9488"),
                (275.0, 9999.0, "Peak Reserve (> 275 mm)", "#115e59"),
            ],
        ),
    ]

    only_set = set()
    for arg in sys.argv[1:]:
        if arg.startswith("--only="):
            only_set = {x.strip() for x in arg.split("=", 1)[1].split(",") if x.strip()}

    def _want(tag: str) -> bool:
        return (not only_set) or (tag in only_set)

    for prefix, metric, combo_idx, badge, short_title, accent, poster_name, card_title, card_desc, class_defs in wb_configs:
        if not _want(prefix):
            continue
        print(f"--- Capturing Clean Animation {prefix}: 14-Day Water Balance ({metric}) ---")
        _reset_project(project)
        built = build_fortnightly_wb_animation_layer_qgis(wb14_fc, metric=metric, max_steps=26, scope_id=scope_id)
        steps = built["steps"]
        lyr = built["layer"]

        def _make_clean_renderer(col_name: str, _defs=class_defs):
            ranges = []
            for lo, hi, lbl, hex_c in _defs:
                sym = QgsFillSymbol.createSimple(
                    {"color": hex_c, "outline_color": "#334155", "outline_width": "0.26"}
                )
                sym.setOpacity(0.96)
                ranges.append(QgsRendererRange(lo, hi, sym, lbl))
            return QgsGraduatedSymbolRenderer(col_name, ranges)

        plugin.anim_controller.configure_time_series(
            mode=f"wb:{metric}",
            layer_id=lyr.id(),
            steps=steps,
            renderer_builder=_make_clean_renderer,
        )
        tree_view.expandAll()
        dock.anim_mode_combo.setCurrentIndex(combo_idx)
        dock.anim_slider.setRange(0, max(0, len(steps) - 1))
        dock.anim_slider.setEnabled(True)
        dock.anim_play_btn.setText("⏸ Pause")
        dock.analysis_browser.setHtml(
            f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{card_title}</h3>"
            f"<p style='font-size:11px;'>{card_desc}</p>"
            "<p style='font-size:11px;color:#475569;'><b>Clean Single-Layer View:</b> "
            "All 65 micro-watersheds shown unobstructed so spatial gradients and fortnightly seasonal shifts stand out immediately.</p>"
        )
        plugin.focus_wgs84_bbox(padded_bbox)
        _wait_canvas(canvas, 450)

        # Pick poster frame with rich spatial spread AND strong signal!
        best_poster_i = max(
            range(len(steps)),
            key=lambda i_s: abs(float(steps[i_s].get("mean_value", 0.0)))
            + 0.35 * (_step_spatial_minmax(lyr, steps[i_s]["col_name"])[1] - _step_spatial_minmax(lyr, steps[i_s]["col_name"])[0]),
        )
        for f_i in range(len(steps)):
            meta = plugin.anim_controller.set_frame(f_i)
            dock._on_animation_frame_updated(f_i, meta)
            _wait_canvas(canvas, 220)
            lo_v, hi_v = _step_spatial_minmax(lyr, meta["col_name"])
            fp = FRAMES_DIR / f"{prefix}_{f_i:02d}.png"
            sub = (
                f"[{f_i + 1}/{len(steps)}] {meta['label']}  ·  "
                f"Tehsil Mean: {meta['mean_value']:.1f} mm  ·  "
                f"Spatial Spread Across 65 MWS: {lo_v:.1f} to {hi_v:.1f} mm"
            )
            _grab(
                win,
                canvas,
                fp,
                badge,
                short_title,
                sub,
                accent=accent,
                progress_frac=(f_i + 1) / float(len(steps)),
            )
            if f_i == best_poster_i:
                (MEDIA_DIR / poster_name).write_bytes(fp.read_bytes())

    # =========================================================================
    # PART B: CLEAN 1,311 SURFACE WATERBODIES ANIMATION (anim_06)
    # =========================================================================
    if _want("a06"):
        print("--- Capturing Clean Animation a06: 1,311 Village Ponds Fill & Dry (Kharif -> Rabi -> Zaid) ---")
        _reset_project(project)
        _make_clean_outline_layer(
            "Village Boundaries (Masalia)",
            admin_fc,
            hollow=False,
            fill_hex="#f8fafc",
            outline_hex="#cbd5e1",
            outline_width="0.20",
            to_bottom=True,
        )
        swb_built = build_waterbodies_seasonal_animation_layer_qgis(swb_fc, scope_id=scope_id)
        swb_steps = swb_built["steps"]
        swb_lyr = swb_built["layer"]
        plugin.anim_controller.configure_time_series(
            mode="swb:seasonal",
            layer_id=swb_lyr.id(),
            steps=swb_steps,
            renderer_builder=swb_built["renderer_builder"],
        )
        tree_view.expandAll()
        dock.anim_mode_combo.setCurrentIndex(5)
        dock.anim_slider.setRange(0, max(0, len(swb_steps) - 1))
        dock.anim_slider.setEnabled(True)
        dock.anim_play_btn.setText("⏸ Pause")
        dock.analysis_browser.setHtml(
            "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>1,311 Surface Waterbodies — Kharif → Rabi → Zaid</h3>"
            "<p style='font-size:11px;'>Zero-clutter seasonal view zoomed into Masalia's village pond cluster. "
            "Watch individual village tanks brim <b>deep navy</b> in Kharif monsoon, recede in Rabi winter, and dry to "
            "<b>golden-amber beds</b> in Zaid summer.</p>"
        )

        cx = bbox[0] + (bbox[2] - bbox[0]) * 0.54
        cy = bbox[1] + (bbox[3] - bbox[1]) * 0.50
        hw = (bbox[2] - bbox[0]) * 0.21
        hh = (bbox[3] - bbox[1]) * 0.24
        plugin.focus_wgs84_bbox((cx - hw, cy - hh * 1.15, cx + hw, cy + hh * 0.90))
        _wait_canvas(canvas, 450)

        swb_indices = list(range(max(0, len(swb_steps) - 12), len(swb_steps)))
        best_kharif = max(swb_indices, key=lambda idx: int(swb_steps[idx].get("brimming_count", 0)))
        for f_i, s_i in enumerate(swb_indices):
            meta = plugin.anim_controller.set_frame(s_i)
            dock._on_animation_frame_updated(s_i, meta)
            _wait_canvas(canvas, 280)
            fp = FRAMES_DIR / f"a06_{f_i:02d}.png"
            lbl = meta["label"]
            accent_s = "#1e3a8a" if "Kharif" in lbl else ("#0284c7" if "Rabi" in lbl else "#d97706")
            badge_s = "KHARIF FILL" if "Kharif" in lbl else ("RABI RETAIN" if "Rabi" in lbl else "ZAID DRY-OUT")
            sub = (
                f"{lbl}  ·  Brimming (≥55%): {meta['brimming_count']:,} ponds  ·  "
                f"Wet (≥5%): {meta['wet_count']:,}  ·  Dry/Parched (<5%): {meta['dry_count']:,}"
            )
            _grab(
                win,
                canvas,
                fp,
                badge_s,
                "1,311 Village Ponds & Reservoirs Breathing Across Seasons",
                sub,
                accent=accent_s,
                progress_frac=(f_i + 1) / float(len(swb_indices)),
            )
            if s_i == best_kharif:
                (MEDIA_DIR / "s06_waterbodies_kharif_vs_zaid.png").write_bytes(fp.read_bytes())

        # =========================================================================
        # PART C: CLEAN FLOWING HYDROLOGY (2 SEPARATE ANIMATIONS)
        #   anim_07: Rivers + Mayurakshi Canal + Order >= 3 Strahler Trunk Streams
        #   anim_08: Click-any-MWS (12_347489) Inflow/Outflow Close-Up
        # =========================================================================
    tmp_dem = QgsRasterLayer(str(dem_path), 'DEM', 'gdal') if dem_path is not None else None
    if tmp_dem is not None and not tmp_dem.isValid(): tmp_dem = None
    if _want("a07"):
        print("--- Capturing Clean Animation a07: Downhill Rivers, Mayurakshi Canal & Order >= 3 Trunk Streams ---")
        _reset_project(project)
        plugin.anim_controller.clear_time_series()
        dock.anim_mode_combo.setCurrentIndex(0)
        dock.anim_slider.setRange(0, 0)
        dock.anim_slider.setEnabled(False)

        _make_clean_outline_layer(
            "Masalia Tehsil & 65 MWS",
            wd_fc,
            hollow=False,
            fill_hex="#f8fafc",
            outline_hex="#cbd5e1",
            outline_width="0.22",
            to_bottom=True,
        )
        tmp_dem = None
        if dem_path is not None:
            tmp_dem = QgsRasterLayer(str(dem_path), "DEM", "gdal")
            if not tmp_dem.isValid():
                tmp_dem = None

        # Keep Order >= 3 trunk streams so Rivers (royal blue) & Mayurakshi Canal (violet) shine with crystal clarity!
        drain_order3 = {
            "type": "FeatureCollection",
            "features": [
                f
                for f in (drain_fc.get("features") or [])
                if int((f.get("properties") or {}).get("ORDER") or (f.get("properties") or {}).get("order") or 1) >= 3
            ],
        }
        lyr_drain_clean = QgsVectorLayer("LineString?crs=EPSG:4326", "Strahler Trunk Streams (Order 3–7)", "memory")
        dp_d = lyr_drain_clean.dataProvider()
        dp_d.addAttributes([QgsField("ORDER", QVariant.Int)])
        lyr_drain_clean.updateFields()
        qf_d = lyr_drain_clean.fields()
        d_feats = []
        for f in drain_order3["features"]:
            qg = _geojson_to_qgs_geom(f.get("geometry"))
            if qg is None or qg.isEmpty():
                continue
            ord_v = int((f.get("properties") or {}).get("ORDER") or (f.get("properties") or {}).get("order") or 3)
            qf = QgsFeature(qf_d)
            qf.setGeometry(qg)
            qf.setAttributes([ord_v])
            d_feats.append(qf)
        dp_d.addFeatures(d_feats)
        lyr_drain_clean.updateExtents()
        apply_drainage_flow_arrows_style(lyr_drain_clean)
        lyr_drain_clean.setOpacity(0.82)
        root = project.layerTreeRoot()
        top_g = root.insertGroup(0, "CoRE Stack")
        hydro_g = top_g.insertGroup(0, "Water Flow & Hydrology")
        project.addMapLayer(lyr_drain_clean, False)
        hydro_g.addLayer(lyr_drain_clean)

        build_oriented_channel_layer_qgis(
            "Rivers — Downhill Flow (Masalia)",
            river_fc,
            kind="river",
            dem_layer=tmp_dem,
            reference_drainage_fc=drain_fc,
            scope_id=scope_id,
        )
        from corestack_qgis.styling import make_directional_arrow_line_symbol

        canal_res = build_oriented_channel_layer_qgis(
            "Irrigation Canals — Mayurakshi",
            canal_fc,
            kind="canal",
            dem_layer=tmp_dem,
            reference_drainage_fc=drain_fc,
            scope_id=scope_id,
        )
        canal_lyr = canal_res[0] if isinstance(canal_res, tuple) else canal_res
        if canal_lyr is not None and canal_lyr.renderer() is not None and hasattr(canal_lyr.renderer(), "setSymbol"):
            sym_c = make_directional_arrow_line_symbol(
                "#a21caf",
                width_mm=2.2,
                arrow_size_mm=3.5,
                interval_mm=9.0,
                opacity=1.0,
                pulse_dot=True,
                pulse_color="#f5d0fe",
            )
            canal_lyr.renderer().setSymbol(sym_c)
            canal_lyr.triggerRepaint()
        tree_view.expandAll()
        dock.anim_play_btn.setText("⏸ Pause")
        dock.anim_hud_label.setText(
            "<b>▶ Clean Flowing Hydrology (v0.4.2)</b><br/>"
            f"Downhill Rivers ({len(river_fc['features'])} segs) · Mayurakshi Canal ({len(canal_fc['features'])} segs) · "
            f"Order 3–7 Trunk Streams ({len(d_feats)} segs)"
        )
        dock.analysis_browser.setHtml(
            "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Live Flowing Rivers, Canals &amp; Trunk Streams</h3>"
            "<p style='font-size:11px;'>Clean arterial hydrology network with zero polygon clutter underneath:</p>"
            "<ul style='font-size:11px;'>"
            "<li><b>Royal Blue:</b> Major Rivers automatically oriented downhill via 30m DEM</li>"
            "<li><b>Vivid Violet:</b> Mayurakshi Left Bank Irrigation Canal</li>"
            "<li><b>Sky → Deep Navy:</b> Strahler Order 3–7 Tributary Network</li></ul>"
        )
        plugin.focus_wgs84_bbox(padded_bbox)
        _wait_canvas(canvas, 600)

        for idx in range(16):
            plugin.anim_controller.advance_flow_phase(1.0 / 16.0)
            _wait_canvas(canvas, 250)
            fp = FRAMES_DIR / f"a07_{idx:02d}.png"
            _grab(
                win,
                canvas,
                fp,
                "RIVERS & CANALS",
                "Downhill Rivers (Blue), Mayurakshi Canal (Violet) & Strahler Streams Flowing Live",
                "Automatic DEM downhill orientation · Native C++ animated droplets & directional arrowheads (QGIS 3.28+ & 4.x)",
                accent="#1d4ed8",
                progress_frac=(idx + 1) / 16.0,
            )
            if idx == 4:
                (MEDIA_DIR / "s07_rivers_canals_streams_clean.png").write_bytes(fp.read_bytes())

        # --- anim_08: Click-any-MWS (12_347489) Inflow/Outflow Close-Up ---
    if _want("a08"):
        print("--- Capturing Clean Animation a08: Click-any-MWS (12_347489) Inflow/Outflow Close-Up ---")
        _reset_project(project)
        _make_clean_outline_layer(
            "Surrounding MWS Context",
            wd_fc,
            hollow=False,
            fill_hex="#f8fafc",
            outline_hex="#e2e8f0",
            outline_width="0.18",
            to_bottom=True,
        )
        drain_order2 = {
            "type": "FeatureCollection",
            "features": [
                f
                for f in (drain_fc.get("features") or [])
                if int((f.get("properties") or {}).get("ORDER") or (f.get("properties") or {}).get("order") or 1) >= 2
            ],
        }
        mws_io = run_mws_inflow_outflow_qgis(
            "12_347489",
            wd_fc,
            connectivity_fc=conn_fc,
            drainage_fc=drain_order2,
            river_fc=river_fc,
            canal_fc=canal_fc,
            dem_layer=tmp_dem,
            scope_id=scope_id,
        )
        if mws_io.get("catchments_layer") is not None:
            mws_io["catchments_layer"].setOpacity(0.75)
        tree_view.expandAll()
        dock.trace_uid_input.setText("12_347489")
        dock.anim_play_btn.setText("⏸ Pause")
        dock.anim_hud_label.setText(
            "<b>▶ MWS 12_347489 Inflow &amp; Outflow Close-Up</b><br/>"
            f"{mws_io['inflow_gate_count']} cyan inflow entry gates · {mws_io['outflow_gate_count']} red exit pour points · "
            f"{mws_io['total_upstream_mws']} upstream MWS ({mws_io['upstream_area_ha']:,.0f} ha)"
        )
        dock.analysis_browser.setHtml(render_mws_inflow_outflow_html(mws_io))

        target_bb = None
        for feat in wd_fc.get("features") or []:
            if str((feat.get("properties") or {}).get("uid")) == "12_347489":
                qg = _geojson_to_qgs_geom(feat.get("geometry"))
                if qg is not None:
                    r = qg.boundingBox()
                    rw, rh = r.width(), r.height()
                    target_bb = (
                        r.xMinimum() - rw * 1.15,
                        r.yMinimum() - rh * 0.90,
                        r.xMaximum() + rw * 0.55,
                        r.yMaximum() + rh * 0.90,
                    )
                    break
        plugin.focus_wgs84_bbox(target_bb or padded_bbox)
        _wait_canvas(canvas, 600)

        for idx in range(14):
            plugin.anim_controller.advance_flow_phase(1.0 / 14.0)
            _wait_canvas(canvas, 260)
            fp = FRAMES_DIR / f"a08_{idx:02d}.png"
            _grab(
                win,
                canvas,
                fp,
                "MWS IN / OUT",
                "Click Any Micro-Watershed (MWS 12_347489) — Exact Water Entry & Exit Gates",
                f"Cyan Gates: {mws_io['inflow_gate_count']} Inflows (23 upstream MWS) · Violet: Mayurakshi Canal · Red Gates: {mws_io['outflow_gate_count']} Downstream Exits",
                accent="#0891b2",
                progress_frac=(idx + 1) / 14.0,
            )
            if idx == 4:
                (MEDIA_DIR / "s08_mws_inflow_outflow_closeup.png").write_bytes(fp.read_bytes())

        # =========================================================================
        # PART D: VIVID MULTI-YEAR CROP CYCLES & SPATIAL VARIATION (anim_09 & anim_10)
        #   anim_09: 8-Year 10m IndiaSAT Crop Cycles (2017–18 -> 2024–25, 100% opaque vivid!)
        #   anim_10: 9-Year Micro-Watershed Cropping Intensity (2017 -> 2025)
        # =========================================================================
    if _want("a09"):
        print("--- Capturing Clean Animation a09: 8-Year 10m IndiaSAT Crop Cycles (Full Vibrancy) ---")
        _reset_project(project)
        lulc_ser = by_key["land_use_land_cover_raster"]
        lulc_years = sorted(y for y in lulc_ser.items_by_year.keys() if y.isdigit())
        loaded_lulc = []
        for yr in lulc_years:
            item, dpath, qml, _ = fetch_raster_asset("land_use_land_cover_raster", year=yr)
            out = plugin.add_prepared_stac_layer(
                item=item,
                data_path=dpath,
                qml_path=qml,
                layer_key="land_use_land_cover_raster",
                theme="Crop Cycles (10m IndiaSAT)",
                group_label="LULC 2017–2024",
                year=yr,
                scope_id=scope_id,
            )
            rl = out["layer"]
            try:
                rl.setOpacity(1.0)
                rnd = rl.renderer()
                if rnd is not None:
                    rnd.setOpacity(1.0)
                    if hasattr(rnd, "classes"):
                        vivid_classes = []
                        for c in rnd.classes():
                            col = QColor(c.color)
                            if int(c.value) == 0:
                                col.setAlpha(0)
                            else:
                                col.setAlpha(255)
                            vivid_classes.append(QgsPalettedRasterRenderer.Class(c.value, col, c.label))
                        if vivid_classes:
                            new_rnd = QgsPalettedRasterRenderer(rl.dataProvider(), 1, vivid_classes)
                            new_rnd.setOpacity(1.0)
                            rl.setRenderer(new_rnd)
                rl.triggerRepaint()
            except Exception as _exc:
                print("LULC opacity boost warning:", _exc)
            loaded_lulc.append((yr, rl))

        configure_temporal_properties_on_loaded_layers(project)
        # CRITICAL: hollow=True (style="no") so 10m LULC raster shines at 100% vivid saturation!
        mws_outline = _make_clean_outline_layer(
            "Micro-Watershed Boundaries (65 MWS)",
            wd_fc,
            hollow=True,
            outline_hex="#0f172a",
            outline_width="0.24",
            to_bottom=False,
        )
        root = project.layerTreeRoot()
        dock.analysis_browser.setHtml(
            "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>8-Year Crop Cycles at 10 m Resolution (IndiaSAT LULC)</h3>"
            f"<p style='font-size:11px;'>Stepping across <b>{len(loaded_lulc)} consecutive agricultural years "
            f"({lulc_years[0]}–{int(lulc_years[0])+1} to {lulc_years[-1]}–{int(lulc_years[-1])+1})</b> via QGIS Temporal Controller:</p>"
            "<ul style='font-size:11px;'>"
            "<li><b>Bright Lime:</b> Single-Kharif Cropping (rainfed)</li>"
            "<li><b>Coral / Salmon:</b> Double Cropping (Kharif + Rabi)</li>"
            "<li><b>Deep Green:</b> Trees / Forests · <b>Blues:</b> Kharif, Rabi &amp; Perennial Water</li></ul>"
        )
        dock.anim_hud_label.setText(
            "<b>▶ Native QGIS Temporal Controller (8 Years)</b><br/>"
            "10m IndiaSAT Seasonal Crop Cycles: 2017–18 → 2024–25"
        )
        plugin.focus_wgs84_bbox(padded_bbox)

        for f_i, (yr, lyr_yr) in enumerate(loaded_lulc):
            for _, other_lyr in loaded_lulc:
                node = root.findLayer(other_lyr.id())
                if node is not None:
                    is_cur = other_lyr.id() == lyr_yr.id()
                    node.setItemVisibilityChecked(is_cur)
                    node.setExpanded(is_cur)
            node_o = root.findLayer(mws_outline.id())
            if node_o is not None:
                node_o.setItemVisibilityChecked(True)
            _wait_canvas(canvas, 500)
            yr_span = f"{yr}–{str(int(yr) + 1)[-2:]}"
            fp = FRAMES_DIR / f"a09_{f_i:02d}.png"
            _grab(
                win,
                canvas,
                fp,
                f"LULC {yr_span}",
                f"10m IndiaSAT Seasonal Crop Cycles Across Masalia ({yr_span})",
                f"Year {f_i + 1}/{len(loaded_lulc)} · Watch Single-Kharif (lime), Double-Cropped (coral), Trees (green) & Water (blue) evolve across 65 MWS",
                accent="#15803d",
                progress_frac=(f_i + 1) / float(len(loaded_lulc)),
            )
            if f_i == len(loaded_lulc) - 1:
                (MEDIA_DIR / "s09_crop_cycles_lulc_2024.png").write_bytes(fp.read_bytes())

        # --- anim_10: 9-Year Micro-Watershed Cropping Intensity Evolution (2017 -> 2025) ---
    if _want("a10"):
        print("--- Capturing Clean Animation a10: 9-Year Cropping Intensity Evolution (2017 -> 2025) ---")
        _reset_project(project)
        ci_years = [
            y
            for y in range(2017, 2026)
            if any(f"cropping_intensity_{y}" in (feat.get("properties") or {}) for feat in (ci_fc.get("features") or [])[:5])
        ]
        ci_lyr = QgsVectorLayer("Polygon?crs=EPSG:4326", "Cropping Intensity (2017–2025)", "memory")
        dp_ci = ci_lyr.dataProvider()
        dp_ci.addAttributes([QgsField("uid", QVariant.String)] + [QgsField(f"ci_{y}", QVariant.Double) for y in ci_years])
        ci_lyr.updateFields()
        qf_ci = ci_lyr.fields()
        ci_feats = []
        for feat in ci_fc.get("features") or []:
            qg = _geojson_to_qgs_geom(feat.get("geometry"))
            if qg is None or qg.isEmpty():
                continue
            props = feat.get("properties") or {}
            vals = []
            for y in ci_years:
                rv = props.get(f"cropping_intensity_{y}")
                try:
                    fv = float(rv) if rv not in (None, "", "NA") else None
                    vals.append(round(fv, 3) if fv is not None and math.isfinite(fv) else None)
                except (TypeError, ValueError):
                    vals.append(None)
            qf = QgsFeature(qf_ci)
            qf.setGeometry(qg)
            qf.setAttributes([str(props.get("uid") or "")] + vals)
            ci_feats.append(qf)
        dp_ci.addFeatures(ci_feats)
        ci_lyr.updateExtents()
        project.addMapLayer(ci_lyr)

        ci_breaks = [
            (0.0, 1.08, "Single Kharif (< 1.08)", "#fde68a"),
            (1.08, 1.25, "Low Multi-Crop (1.08–1.25)", "#bef264"),
            (1.25, 1.45, "Moderate (1.25–1.45)", "#4ade80"),
            (1.45, 1.65, "High Double-Crop (1.45–1.65)", "#16a34a"),
            (1.65, 3.50, "Intensive Multi-Crop (> 1.65)", "#14532d"),
        ]

        def _make_ci_renderer(col_name: str):
            ranges = []
            for lo, hi, lbl, hex_c in ci_breaks:
                sym = QgsFillSymbol.createSimple(
                    {"color": hex_c, "outline_color": "#334155", "outline_width": "0.26"}
                )
                sym.setOpacity(0.96)
                ranges.append(QgsRendererRange(lo, hi, sym, lbl))
            return QgsGraduatedSymbolRenderer(col_name, ranges)

        dock.analysis_browser.setHtml(
            "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>9-Year Cropping Intensity Variation (2017 → 2025)</h3>"
            "<p style='font-size:11px;'>Compare how <b>all 65 micro-watersheds</b> within Masalia shift between "
            "<b>Single-Kharif rainfed stress (amber, CI &lt; 1.08)</b> and <b>Double/Multi-cropped corridors (deep emerald, CI &gt; 1.65)</b> "
            "across wet and dry agricultural years.</p>"
        )
        plugin.focus_wgs84_bbox(padded_bbox)

        for f_i, y in enumerate(ci_years):
            col = f"ci_{y}"
            ci_lyr.setRenderer(_make_ci_renderer(col))
            ci_lyr.triggerRepaint()
            tree_view.expandAll()
            _wait_canvas(canvas, 400)
            lo_v, hi_v = _step_spatial_minmax(ci_lyr, col)
            idx_c = ci_lyr.fields().indexOf(col)
            vlist = [float(ft.attributes()[idx_c]) for ft in ci_lyr.getFeatures() if ft.attributes()[idx_c] is not None]
            mean_ci = sum(vlist) / max(1, len(vlist))
            dock.anim_hud_label.setText(
                f"<b>[{f_i + 1}/{len(ci_years)}] Cropping Year {y}–{str(y+1)[-2:]}</b><br/>"
                f"Tehsil Mean CI: <b>{mean_ci:.2f}</b> · Spatial Range: <b>{lo_v:.2f} – {hi_v:.2f}</b>"
            )
            fp = FRAMES_DIR / f"a10_{f_i:02d}.png"
            _grab(
                win,
                canvas,
                fp,
                f"CROP {y}–{str(y+1)[-2:]}",
                f"9-Year Micro-Watershed Cropping Intensity Across Masalia ({y}–{str(y+1)[-2:]})",
                f"Tehsil Mean CI: {mean_ci:.2f}  ·  Spatial Variation Across 65 MWS: {lo_v:.2f} (Single-Kharif) to {hi_v:.2f} (Multi-Cropped)",
                accent="#16a34a",
                progress_frac=(f_i + 1) / float(len(ci_years)),
            )
            if f_i == len(ci_years) - 1:
                (MEDIA_DIR / "s10_cropping_intensity_2025.png").write_bytes(fp.read_bytes())

    plugin.unload()
    qgs.exitQgis()
    print("ALL 10 ultra-clean single-focus time-series & hydrology animations captured successfully!")


if __name__ == "__main__":
    main()
