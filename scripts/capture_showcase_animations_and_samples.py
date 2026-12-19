#!/usr/bin/env python3
"""Capture all v0.4.2 live QGIS 4.2.3 animations, planning showcases, and real Masalia DPR/CSV/PDF samples.

Run via OSGeo4W python-qgis.bat:
  C:\\Users\\kamit\\AppData\\Local\\Programs\\OSGeo4W\\bin\\python-qgis.bat scripts\\capture_showcase_animations_and_samples.py
"""

from __future__ import annotations

import csv
import html as html_lib
import json
import sys
import time
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFillSymbol,
    QgsLayoutExporter,
    QgsLayerTreeModel,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QImage, QPainter, QPen
from qgis.PyQt.QtWidgets import QApplication, QDockWidget, QMainWindow, QToolBar

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MEDIA_DIR = REPO_ROOT / "docs" / "tutorial" / "media"
FRAMES_DIR = MEDIA_DIR / "_frames_v042"
SAMPLES_DIR = REPO_ROOT / "docs" / "samples"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)


def _pump(ms: int = 240) -> None:
    end = time.time() + ms / 1000.0
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)


def _wait_canvas(canvas: QgsMapCanvas, ms: int = 750) -> None:
    canvas.refresh()
    canvas.waitWhileRendering()
    _pump(ms)


def _annotate_banner(img_path: Path, step_badge: str, caption: str, accent: str = "#0f766e") -> None:
    img = QImage(str(img_path))
    if img.isNull():
        return
    p = QPainter(img)
    p.setRenderHint(
        QPainter.RenderHint.Antialiasing if hasattr(QPainter, "RenderHint") else QPainter.Antialiasing
    )
    bx, by, bw, bh = 28, img.height() - 88, 1180, 56
    p.setBrush(QColor(15, 23, 42, 222))
    p.setPen(QPen(QColor(accent), 2))
    p.drawRoundedRect(bx, by, bw, bh, 10, 10)

    p.setBrush(QColor(accent))
    p.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else Qt.NoPen)
    p.drawRoundedRect(bx + 12, by + 10, 152, 36, 7, 7)

    f_badge = QFont("Segoe UI", 11)
    f_badge.setBold(True)
    p.setFont(f_badge)
    p.setPen(QColor("#ffffff"))
    align_c = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, "AlignmentFlag") else Qt.AlignCenter
    p.drawText(bx + 12, by + 10, 152, 36, align_c, step_badge)

    f_cap = QFont("Segoe UI", 12)
    f_cap.setBold(True)
    p.setFont(f_cap)
    p.setPen(QColor("#f8fafc"))
    align_l = (
        (Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if hasattr(Qt, "AlignmentFlag")
        else (Qt.AlignVCenter | Qt.AlignLeft)
    )
    p.drawText(bx + 178, by + 6, bw - 192, 44, align_l, caption)
    p.end()
    img.save(str(img_path))


def _grab_window(
    win: QMainWindow,
    dest: Path,
    badge: str = "",
    caption: str = "",
    accent: str = "#0f766e",
) -> None:
    _pump(180)
    pm = win.grab()
    pm.save(str(dest))
    if badge and caption:
        _annotate_banner(dest, badge, caption, accent=accent)
    print(f"Captured {dest.name} ({pm.width()}x{pm.height()})")


def _set_vis(root, layer, visible: bool) -> None:
    if layer is None:
        return
    node = root.findLayer(layer.id())
    if node is not None:
        node.setItemVisibilityChecked(visible)


def _hide_all_layers(project: QgsProject) -> None:
    root = project.layerTreeRoot()
    for lyr in project.mapLayers().values():
        _set_vis(root, lyr, False)


def _promote_layer_to_hydro_group(project: QgsProject, layer) -> None:
    """Mirror v0.4.2 promotion of Drainage Lines into CoRE Stack -> Water Flow & Hydrology."""
    root = project.layerTreeRoot()
    top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
    hydro = top.findGroup("Water Flow & Hydrology") or top.insertGroup(0, "Water Flow & Hydrology")
    existing = root.findLayer(layer.id())
    if existing is not None and existing.parent() is not hydro:
        clone = existing.clone()
        hydro.insertChildNode(0, clone)
        existing.parent().removeChildNode(existing)


def main() -> None:
    qgs = QgsApplication([], True)
    qgs.initQgis()

    import corestack_qgis
    from corestack_qgis.core import (
        NRM_SUITABILITY_PRESETS,
        evaluate_mws_stress_and_opportunities,
        resolve_stacd_lineage,
    )
    from corestack_qgis.inspector import render_inspector_html
    from corestack_qgis.qgis_integrations import (
        apply_indicator_choropleth_qgis,
        build_fortnightly_wb_animation_layer_qgis,
        build_oriented_channel_layer_qgis,
        build_waterbodies_seasonal_animation_layer_qgis,
        compute_polygon_aoi_breakdown_qgis,
        configure_temporal_properties_on_loaded_layers,
        create_categorized_memory_layer,
        create_watershed_print_layout,
        explore_vector_indicator_qgis,
        render_aoi_breakdown_html,
        render_indicator_explorer_html,
        render_mws_inflow_outflow_html,
        render_surface_flow_simulation_html,
        render_water_flow_trace_html,
        run_custom_suitability_layer_qgis,
        run_mws_inflow_outflow_qgis,
        run_nrm_suitability_layer_qgis,
        run_raindrop_and_stream_flow_trace_qgis,
        run_terrain_surface_flow_simulation_qgis,
    )
    from corestack_qgis.styling import apply_drainage_flow_arrows_style

    project = QgsProject.instance()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))

    win = QMainWindow()
    win.setWindowTitle("QGIS 4.2.3 — CoRE Stack Explorer v0.4.2 Showcase (Masalia, Dumka, Jharkhand)")
    win.resize(1920, 1080)
    win.setStyleSheet("QMainWindow { background: #f1f5f9; }")

    canvas = QgsMapCanvas(win)
    canvas.setCanvasColor(QColor("#f8fafc"))
    canvas.enableAntiAliasing(True)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    win.setCentralWidget(canvas)

    tree_dock = QDockWidget("Layers", win)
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
    tree_dock.setMinimumWidth(290)
    tree_dock.setMaximumWidth(320)
    left_area = Qt.DockWidgetArea.LeftDockWidgetArea if hasattr(Qt, "DockWidgetArea") else Qt.LeftDockWidgetArea
    win.addDockWidget(left_area, tree_dock)

    bridge = QgsLayerTreeMapCanvasBridge(project.layerTreeRoot(), canvas)
    bridge.setAutoSetupOnFirstLayer(False)

    toolbar = QToolBar("CoRE Stack Toolbar", win)
    toolbar.setIconSize(QSize(32, 32))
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
            dock_w.setMinimumWidth(470)
            dock_w.setMaximumWidth(520)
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
    _pump(400)

    # Fetch Masalia block from live/bootstrap catalog
    synced = plugin.stac_client.sync_live_collections_fast(plugin.stac_index)
    plugin.stac_index = synced
    masalia = next(
        b
        for b in plugin.stac_index["blocks"]
        if b["state"] == "jharkhand" and b["district"] == "dumka" and b["block"] == "masalia"
    )
    scope_id = "jharkhand/dumka/masalia"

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
    dock._populate_theme_and_year_filters(series_list)
    dock._refresh_layer_list_widget()
    dock._update_active_block_banner()

    def fetch_fc(lkey: str):
        ser = by_key.get(lkey)
        if ser is None:
            return None, None
        ref = ser.latest_item()
        item = plugin.stac_client.fetch_item(ref.href)
        if not item.is_direct_loadable or item.is_raster:
            return None, None
        dpath = plugin.stac_client.download_item_data(item, layer_key=lkey, scope=scope_id)
        return json.loads(dpath.read_text(encoding="utf-8", errors="replace")), dpath

    def load_layer(lkey: str, year: str = "latest", group: str = "Masalia — Core Landscape"):
        ser = by_key.get(lkey)
        if ser is None:
            return None
        ref = ser.items_by_year.get(year) if year != "latest" else ser.latest_item()
        ref = ref or ser.latest_item()
        item = plugin.stac_client.fetch_item(ref.href)
        if not item.is_direct_loadable:
            return None
        dpath = plugin.stac_client.download_item_data(item, layer_key=lkey, scope=scope_id)
        fb = (plugin.metadata_registry.get("layers") or {}).get(lkey, {}).get("style_file_url", "")
        qml = plugin.stac_client.download_item_qml(item, fallback_style_url=fb)
        out = plugin.add_prepared_stac_layer(
            item=item,
            data_path=dpath,
            qml_path=qml,
            layer_key=lkey,
            theme=ser.theme,
            group_label=group,
            year=ref.year,
            scope_id=scope_id,
        )
        return out["layer"]

    print("Loading Masalia rasters and vectors...")
    r_lulc_17 = load_layer("land_use_land_cover_raster", year="2017")
    r_lulc_latest = load_layer("land_use_land_cover_raster", year="latest")
    r_slope = load_layer("slope_percentage_raster")
    r_stream_order = load_layer("stream_order_raster")
    r_dem = load_layer("dem_raster")
    r_clart = load_layer("clart_raster")
    v_wd = load_layer("change_in_well_depth_vector")
    v_ci = load_layer("cropping_intensity_vector")
    v_dr = load_layer("drought_frequency_vector")
    v_admin = load_layer("admin_boundaries_vector")
    v_drain = load_layer("drainage_lines_vector")

    wd_fc, _ = fetch_fc("change_in_well_depth_vector")
    ci_fc, _ = fetch_fc("cropping_intensity_vector")
    dr_fc, _ = fetch_fc("drought_frequency_vector")
    wb14_fc, _ = fetch_fc("water_balance_fortnightly_vector")
    swb_fc, _ = fetch_fc("surface_water_bodies_vector")
    conn_fc, _ = fetch_fc("mws_connectivity_vector")
    drain_fc, _ = fetch_fc("drainage_lines_vector")
    river_fc, _ = fetch_fc("river_vector")
    canal_fc, _ = fetch_fc("canal_vector")

    root = project.layerTreeRoot()
    bbox = tuple(masalia["bbox"])
    masalia_rect = QgsRectangle(bbox[0], bbox[1], bbox[2], bbox[3])
    dock.tabs.setCurrentIndex(2)  # Analyze & Plan

    # Apply animated directional arrow styling to Drainage Lines & promote into Water Flow & Hydrology (v0.4.2!)
    if v_drain is not None:
        apply_drainage_flow_arrows_style(v_drain)
        _promote_layer_to_hydro_group(project, v_drain)

    lyr_rivers = None
    if river_fc and river_fc.get("features"):
        lyr_rivers, _ = build_oriented_channel_layer_qgis(
            "Rivers — Animated Flow (Masalia)",
            river_fc,
            kind="river",
            dem_layer=r_dem,
            reference_drainage_fc=drain_fc,
            scope_id=scope_id,
        )

    lyr_canals = None
    if canal_fc and canal_fc.get("features"):
        lyr_canals, _ = build_oriented_channel_layer_qgis(
            "Canals — Animated Flow (Masalia)",
            canal_fc,
            kind="canal",
            dem_layer=r_dem,
            reference_drainage_fc=drain_fc,
            scope_id=scope_id,
        )

    # =========================================================================
    # CLIP 04: v0.4.2 Live Flowing Streams, Downhill Rivers & Mayurakshi Canal
    #          + Click-any-MWS (12_347489) Inflow/Outflow Gates over 30m CLART!
    # =========================================================================
    print("--- Capturing Clip 04: v0.4.2 Live Streams+Rivers+Canals + MWS In/Out over CLART ---")
    mws_io_info = run_mws_inflow_outflow_qgis(
        "12_347489",
        wd_fc,
        connectivity_fc=conn_fc,
        drainage_fc=drain_fc,
        river_fc=river_fc,
        canal_fc=canal_fc,
        dem_layer=r_dem,
        scope_id=scope_id,
    )
    if mws_io_info.get("catchments_layer") is not None:
        mws_io_info["catchments_layer"].setOpacity(0.62)

    _hide_all_layers(project)
    for lyr in (
        r_clart,
        mws_io_info.get("catchments_layer"),
        v_drain,
        lyr_rivers,
        lyr_canals,
        mws_io_info.get("channels_layer"),
        mws_io_info.get("gates_layer"),
    ):
        _set_vis(root, lyr, True)

    dock.trace_uid_input.setText("12_347489")
    dock.anim_mode_combo.setCurrentIndex(0)
    dock.anim_play_btn.setText("⏸ Pause")
    dock.anim_hud_label.setText(
        "<b>▶ Live Water Flow (v0.4.2) — MWS 12_347489</b><br/>"
        f"{mws_io_info['inflow_gate_count']} inflow gates · {mws_io_info['outflow_gate_count']} exit pour points · "
        "Promoted Drainage Lines, Downhill Rivers &amp; Mayurakshi Canal over 30m CLART"
    )
    dock.analysis_browser.setHtml(render_mws_inflow_outflow_html(mws_io_info))
    plugin.focus_wgs84_bbox(bbox)
    _wait_canvas(canvas, 850)

    for idx in range(12):
        plugin.anim_controller.advance_flow_phase(1.0 / 12.0)
        _wait_canvas(canvas, 320)
        fp = FRAMES_DIR / f"c4_{idx:02d}.png"
        _grab_window(
            win,
            fp,
            "v0.4.2 FLOW",
            "Live Animated Strahler Streams, Downhill Rivers & Mayurakshi Canal + MWS 12_347489 In/Out Gates over 30m CLART",
            accent="#0284c7",
        )
        if idx == 3:
            (MEDIA_DIR / "12_v042_clart_streams_rivers_canals_overlay.png").write_bytes(fp.read_bytes())

    # =========================================================================
    # CLIP 05: 14-Day Fortnightly Water Balance Animator (DeltaG Recharge/Draft
    #          & Monsoon-Coupled Stream Flow Pulse)
    # =========================================================================
    print("--- Capturing Clip 05: 14-Day Fortnightly Water Balance Animator (DeltaG) ---")
    wb_built = build_fortnightly_wb_animation_layer_qgis(wb14_fc, metric="DeltaG", max_steps=26, scope_id=scope_id)
    wb_steps = wb_built["steps"]
    wb_lyr = wb_built["layer"]
    plugin.anim_controller.configure_time_series(
        mode="wb:DeltaG",
        layer_id=wb_lyr.id(),
        steps=wb_steps,
        renderer_builder=wb_built["renderer_builder"],
    )
    dock.anim_mode_combo.setCurrentIndex(3)  # wb:DeltaG
    dock.anim_slider.setRange(0, max(0, len(wb_steps) - 1))
    dock.anim_slider.setEnabled(True)
    dock.anim_play_btn.setText("⏸ Pause")
    dock.analysis_browser.setHtml(
        "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>14-Day Water Balance Animator — DeltaG (GW Recharge/Draft)</h3>"
        f"<p style='font-size:11px;'>Animating <b>{wb_built['feature_count']}</b> micro-watersheds across "
        f"<b>{len(wb_steps)}</b> fortnightly hydrological cycles (dry pre-monsoon → peak Kharif recharge → "
        "post-monsoon Rabi/Zaid groundwater draft) with monsoon-coupled flowing streams.</p>"
    )

    _hide_all_layers(project)
    for lyr in (wb_lyr, v_drain, lyr_rivers, lyr_canals):
        _set_vis(root, lyr, True)
    plugin.focus_wgs84_bbox(bbox)
    _wait_canvas(canvas, 600)

    # Pick 14 evenly spaced fortnightly steps across the full annual hydrological cycle
    step_indices = sorted(set(int(round(i * (len(wb_steps) - 1) / 13.0)) for i in range(14)))
    peak_idx = max(step_indices, key=lambda s_i: float(wb_steps[s_i].get("mean_value", -999.0)))
    for f_i, s_i in enumerate(step_indices):
        meta = plugin.anim_controller.set_frame(s_i)
        dock._on_animation_frame_updated(s_i, meta)
        plugin.anim_controller.advance_flow_phase(0.14 * float(meta.get("pulse_factor") or 1.0))
        _wait_canvas(canvas, 340)
        fp = FRAMES_DIR / f"c5_{f_i:02d}.png"
        lbl = meta.get("label", f"Step {s_i + 1}")
        mean_v = meta.get("mean_value", 0.0)
        rain_v = meta.get("mean_rain_mm", 0.0)
        runoff_v = meta.get("mean_runoff_mm", 0.0)
        _grab_window(
            win,
            fp,
            "14-DAY WB",
            f"Fortnightly GW Recharge/Draft ({lbl}) · DeltaG: {mean_v:+.1f} mm · Rain: {rain_v:.1f} mm · Runoff: {runoff_v:.1f} mm",
            accent="#047857",
        )
        if s_i == peak_idx:
            (MEDIA_DIR / "13_fortnightly_water_balance_delta_g.png").write_bytes(fp.read_bytes())

    # =========================================================================
    # CLIP 06: Surface Waterbodies Fill & Dry Seasonal Cycle (Kharif -> Rabi -> Zaid)
    # =========================================================================
    print("--- Capturing Clip 06: Surface Waterbodies Fill & Dry Cycle (Kharif -> Rabi -> Zaid) ---")
    swb_built = build_waterbodies_seasonal_animation_layer_qgis(swb_fc, scope_id=scope_id)
    swb_steps = swb_built["steps"]
    swb_lyr = swb_built["layer"]
    plugin.anim_controller.configure_time_series(
        mode="swb:seasonal",
        layer_id=swb_lyr.id(),
        steps=swb_steps,
        renderer_builder=swb_built["renderer_builder"],
    )
    dock.anim_mode_combo.setCurrentIndex(5)  # swb:seasonal
    dock.anim_slider.setRange(0, max(0, len(swb_steps) - 1))
    dock.anim_slider.setEnabled(True)
    dock.anim_play_btn.setText("⏸ Pause")
    dock.analysis_browser.setHtml(
        "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Surface Waterbodies Fill &amp; Dry Cycle (Kharif → Rabi → Zaid)</h3>"
        f"<p style='font-size:11px;'>Tracking <b>{swb_built['feature_count']:,}</b> village ponds &amp; tanks across "
        f"<b>{len(swb_steps)}</b> seasonal frames — brimming deep navy in Kharif monsoon, receding in Rabi winter, "
        "and drying to golden-amber beds in Zaid summer for pond-rejuvenation targeting.</p>"
    )

    # Style village admin boundaries as clean subtle hollow outline behind ponds
    if v_admin is not None:
        outline_sym = QgsFillSymbol.createSimple(
            {"color": "255,255,255,0", "outline_color": "#94a3b8", "outline_width": "0.22"}
        )
        v_admin.setRenderer(QgsSingleSymbolRenderer(outline_sym))

    _hide_all_layers(project)
    for lyr in (v_admin, v_drain, swb_lyr):
        _set_vis(root, lyr, True)

    # Zoom to a dense village pond cluster inside Masalia (~46% width) so ponds stand out dramatically
    cx = (bbox[0] + bbox[2]) * 0.50
    cy = (bbox[1] + bbox[3]) * 0.50
    hw = (bbox[2] - bbox[0]) * 0.23
    hh = (bbox[3] - bbox[1]) * 0.25
    plugin.focus_wgs84_bbox((cx - hw, cy - hh, cx + hw, cy + hh))
    _wait_canvas(canvas, 650)

    # Take last 12 seasonal steps (4 full Kharif -> Rabi -> Zaid hydrological years!)
    swb_sel = list(range(max(0, len(swb_steps) - 12), len(swb_steps)))
    best_kharif_i = max(swb_sel, key=lambda idx: int(swb_steps[idx].get("brimming_count", 0)))
    for f_i, s_i in enumerate(swb_sel):
        meta = plugin.anim_controller.set_frame(s_i)
        dock._on_animation_frame_updated(s_i, meta)
        plugin.anim_controller.advance_flow_phase(0.14)
        _wait_canvas(canvas, 340)
        fp = FRAMES_DIR / f"c6_{f_i:02d}.png"
        lbl = meta.get("label", f"Season {s_i + 1}")
        brim = meta.get("brimming_count", 0)
        wet = meta.get("wet_count", 0)
        dry = meta.get("dry_count", 0)
        _grab_window(
            win,
            fp,
            "WATERBODIES",
            f"Village Ponds Fill & Dry ({lbl}) · Brimming: {brim:,} · Wet: {wet:,} · Dry/Parched: {dry:,}",
            accent="#1d4ed8",
        )
        if s_i == best_kharif_i:
            (MEDIA_DIR / "14_waterbodies_seasonal_fill_dry.png").write_bytes(fp.read_bytes())

    # =========================================================================
    # CLIP 07: Drop-a-Raindrop Overland->River Tracer + v0.4.2 D8 DEM Terrain Flow
    # =========================================================================
    print("--- Capturing Clip 07: Raindrop Overland-to-River Tracer & D8 DEM Terrain Flow ---")
    plugin.anim_controller.clear_time_series()
    dock.anim_mode_combo.setCurrentIndex(0)
    dock.anim_slider.setRange(0, 0)
    dock.anim_slider.setEnabled(False)

    dem_sim = run_terrain_surface_flow_simulation_qgis(r_dem, masalia_rect, grid_dim=110, scope_id=scope_id)
    _hide_all_layers(project)
    for lyr in (r_dem, dem_sim.get("lines_layer"), dem_sim.get("sinks_layer")):
        _set_vis(root, lyr, True)
    dock.analysis_browser.setHtml(render_surface_flow_simulation_html(dem_sim))
    dock.anim_hud_label.setText(
        "<b>▶ Regional D8 DEM Terrain Flow Simulator (v0.4.2)</b><br/>"
        f"{dem_sim['summary']['hillslope_arrows']} hillslope arrows · "
        f"{dem_sim['summary']['valley_corridor_cells']} valley corridor cells · "
        f"{dem_sim['summary']['sink_count']} natural ponding sinks"
    )
    plugin.focus_wgs84_bbox(bbox)
    _wait_canvas(canvas, 750)

    for idx in range(6):
        plugin.anim_controller.advance_flow_phase(1.0 / 6.0)
        _wait_canvas(canvas, 320)
        fp = FRAMES_DIR / f"c7_{idx:02d}.png"
        _grab_window(
            win,
            fp,
            "DEM FLOW",
            "v0.4.2 Regional D8 DEM Terrain Flow: Hillslope Arrows, Collector Nalas, Valley Corridors & Ponding Sinks",
            accent="#0369a1",
        )
        if idx == 2:
            (MEDIA_DIR / "15_dem_terrain_flow_corridors_and_sinks.png").write_bytes(fp.read_bytes())

    # Now trace Drop-a-Raindrop overland -> stream -> outlet + elevation profile PNG!
    raindrop_info = run_raindrop_and_stream_flow_trace_qgis(
        24.215,
        87.225,
        drainage_fc=drain_fc,
        dem_layer=r_dem,
        scope_id=scope_id,
    )
    for lyr in (v_drain, raindrop_info.get("path_layer"), raindrop_info.get("markers_layer")):
        _set_vis(root, lyr, True)
    dock.trace_uid_input.setText("24.21500, 87.22500")
    dock.analysis_browser.setHtml(render_water_flow_trace_html(raindrop_info))
    dock.anim_hud_label.setText(
        "<b>▶ Drop-a-Raindrop Overland → River Flow Tracer</b><br/>"
        f"{raindrop_info['total_flow_km']:.2f} km downstream · "
        f"Δ {raindrop_info.get('total_drop_m', 0):.1f} m drop · "
        f"{raindrop_info['upstream_tributary_count']} upstream tributaries"
    )
    _wait_canvas(canvas, 700)

    for idx in range(6):
        plugin.anim_controller.advance_flow_phase(1.0 / 6.0)
        _wait_canvas(canvas, 320)
        fp = FRAMES_DIR / f"c7_{6 + idx:02d}.png"
        _grab_window(
            win,
            fp,
            "RAINDROP",
            f"Drop-a-Raindrop Trace (24.215, 87.225): {raindrop_info['total_flow_km']:.1f} km Overland → Stream Outlet + Elevation Profile",
            accent="#ea580c",
        )

    # =========================================================================
    # CLIP 08: Complete NRM Multi-Intervention Planning Suite (4 Presets + Custom
    #          Rule) + Multi-Year Temporal LULC (2017 -> Latest) + STACD Lineage!
    # =========================================================================
    print("--- Capturing Clip 08: NRM Multi-Intervention Planning Suite & Temporal LULC ---")
    nrm_summary_rows = []
    c8_idx = 0

    for preset_id, preset_meta in NRM_SUITABILITY_PRESETS.items():
        _hide_all_layers(project)
        for lyr in (r_clart, v_drain, v_admin):
            _set_vis(root, lyr, True)
        if r_clart is not None:
            r_clart.setOpacity(0.55)
        suit_lyr, sinfo = run_nrm_suitability_layer_qgis(preset_id, masalia_rect, grid_dim=75)
        _set_vis(root, suit_lyr, True)
        nrm_summary_rows.append(
            {
                "intervention_id": preset_id,
                "title": preset_meta["title"],
                "criteria": preset_meta["criteria"],
                "high_priority_ha": sinfo["high_ha"],
                "moderate_priority_ha": sinfo["moderate_ha"],
            }
        )
        dock.analysis_browser.setHtml(
            f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(preset_meta['title'])}</h3>"
            f"<p style='font-size:11px;'><b>Criteria:</b> {html_lib.escape(preset_meta['criteria'])}<br/>"
            f"<b>High Priority Area:</b> {sinfo['high_ha']:,.1f} ha &middot; "
            f"<b>Moderate Priority Area:</b> {sinfo['moderate_ha']:,.1f} ha</p>"
        )
        plugin.focus_wgs84_bbox(bbox)
        _wait_canvas(canvas, 650)
        fp = FRAMES_DIR / f"c8_{c8_idx:02d}.png"
        _grab_window(
            win,
            fp,
            "NRM PLAN",
            f"{preset_meta['title']} — High Priority: {sinfo['high_ha']:,.0f} ha · Moderate: {sinfo['moderate_ha']:,.0f} ha",
            accent="#15803d",
        )
        if preset_id == "check_dam":
            (MEDIA_DIR / "16_nrm_multi_intervention_planning_comparison.png").write_bytes(fp.read_bytes())
        c8_idx += 1

    # 5th suitability model: Custom Multi-Layer Raster Rule (CLART 1,2 AND Slope 0..4%)
    _hide_all_layers(project)
    for lyr in (r_clart, v_drain, v_admin):
        _set_vis(root, lyr, True)
    custom_lyr, cinfo = run_custom_suitability_layer_qgis(
        r_clart,
        "1,2",
        masalia_rect,
        layer_b=r_slope,
        rule_b="0..4",
        grid_dim=75,
    )
    _set_vis(root, custom_lyr, True)
    nrm_summary_rows.append(
        {
            "intervention_id": "custom_clart12_slope0_4",
            "title": "Custom Multi-Layer Rule: CLART Recharge (1,2) AND Gentle Slope (0–4%)",
            "criteria": cinfo["criteria"],
            "high_priority_ha": cinfo["high_ha"],
            "moderate_priority_ha": cinfo["moderate_ha"],
        }
    )
    dock.analysis_browser.setHtml(
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Custom Multi-Layer Raster Suitability</h3>"
        f"<p style='font-size:11px;'><b>Rule:</b> CLART Classes [1,2] AND Slope [0..4%]<br/>"
        f"<b>High Priority (Matches All):</b> {cinfo['high_ha']:,.1f} ha &middot; "
        f"<b>Moderate:</b> {cinfo['moderate_ha']:,.1f} ha</p>"
    )
    _wait_canvas(canvas, 650)
    _grab_window(
        win,
        FRAMES_DIR / f"c8_{c8_idx:02d}.png",
        "CUSTOM RULE",
        f"Custom Multi-Layer Suitability (CLART 1,2 × Slope 0–4%) — High Priority: {cinfo['high_ha']:,.0f} ha",
        accent="#15803d",
    )
    c8_idx += 1

    # Temporal LULC comparison frames (2017 -> Latest + Temporal Controller configured!)
    temp_info = configure_temporal_properties_on_loaded_layers(project)
    for yr_lbl, r_yr in (("2017–18", r_lulc_17), ("Latest (2023–24)", r_lulc_latest)):
        if r_yr is None:
            continue
        _hide_all_layers(project)
        for lyr in (r_yr, v_admin, v_drain):
            _set_vis(root, lyr, True)
        dock.analysis_browser.setHtml(
            "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Native QGIS Temporal Controller — IndiaSAT 10m LULC</h3>"
            f"<p style='font-size:11px;'>Configured <b>{temp_info['configured_count']}</b> yearly layers "
            f"({temp_info['min_year']}–{temp_info['max_year']} agricultural years). Viewing <b>{yr_lbl}</b> "
            "seasonal cropping &amp; land-use cover for Masalia Block.</p>"
        )
        _wait_canvas(canvas, 650)
        _grab_window(
            win,
            FRAMES_DIR / f"c8_{c8_idx:02d}.png",
            f"LULC {yr_lbl[:4]}",
            f"Multi-Year IndiaSAT 10m LULC Temporal Shift ({yr_lbl}) — QGIS Temporal Controller Ready",
            accent="#0f766e",
        )
        c8_idx += 1

    # STACD Pipeline DAG Lineage frame
    dags = plugin.metadata_registry.get("stacd_dags") or []
    sample_algo_id = ""
    for dag in dags:
        algos = dag.get("algorithms") or []
        if algos:
            sample_algo_id = algos[-1].get("id") or ""
            break
    if sample_algo_id:
        lin = resolve_stacd_lineage(dags, sample_algo_id)
        if lin.get("found"):
            algo = lin["algorithm"]
            chain = " &rarr; ".join(html_lib.escape(a["id"]) for a in lin["upstream_chain"])
            dock.analysis_browser.setHtml(
                f"<h4 style='margin:0 0 4px 0;color:#115e59;'>STACD Methodology Lineage: {html_lib.escape(algo['name'])}</h4>"
                f"<p style='font-size:11px;'>{html_lib.escape(algo.get('description', ''))}<br/>"
                f"<b>Upstream Chain:</b> {chain}<br/>"
                f"<b>Outputs:</b> {', '.join(algo.get('outputs') or [])}</p>"
            )
            _wait_canvas(canvas, 500)
            _grab_window(
                win,
                FRAMES_DIR / f"c8_{c8_idx:02d}.png",
                "LINEAGE DAG",
                f"Interactive STACD Methodology Lineage Inspector — Full Upstream Algorithm Chain & GitHub Code Links",
                accent="#7c3aed",
            )
            c8_idx += 1

    # =========================================================================
    # REAL EXPORTED MASALIA WATERSHED PLANNING DELIVERABLES (docs/samples/)
    # =========================================================================
    print("--- Exporting real Masalia planning samples (DPR HTML, MWS CSV, NRM CSV, A4 PDF) ---")
    if r_clart is not None:
        r_clart.setOpacity(1.0)

    # 1. Stress & Opportunity Diagnostic (67 MWS) + Export CSV
    diag_colls = {
        "change_in_well_depth_vector": wd_fc,
        "cropping_intensity_vector": ci_fc,
        "drought_frequency_vector": dr_fc,
        "surface_water_bodies_vector": swb_fc,
    }
    diag_fc, diag_sum = evaluate_mws_stress_and_opportunities(diag_colls)
    lyr_stress = create_categorized_memory_layer(
        "Watershed Stress Diagnostic (Masalia)",
        diag_fc,
        category_field="priority_tier",
        category_colors={"Critical": "#b91c1c", "High": "#ea580c", "Moderate": "#f59e0b", "Stable": "#16a34a"},
        group_name="Watershed Diagnostics",
        analytic_id=f"stress:{scope_id}",
        replace_existing=True,
    )
    mws_csv_path = SAMPLES_DIR / "masalia_mws_stress_and_opportunity_scores.csv"
    fnames = [f.name() for f in lyr_stress.fields()]
    with mws_csv_path.open("w", encoding="utf-8", newline="") as cf:
        w = csv.writer(cf)
        w.writerow(fnames)
        for feat in lyr_stress.getFeatures():
            w.writerow(feat.attributes())
    print(f"Exported {mws_csv_path.name} ({lyr_stress.featureCount()} rows)")

    # 2. Multi-Intervention NRM Suitability Summary CSV
    nrm_csv_path = SAMPLES_DIR / "masalia_nrm_suitability_summary.csv"
    with nrm_csv_path.open("w", encoding="utf-8", newline="") as cf:
        w = csv.DictWriter(
            cf,
            fieldnames=["intervention_id", "title", "criteria", "high_priority_ha", "moderate_priority_ha"],
        )
        w.writeheader()
        w.writerows(nrm_summary_rows)
    print(f"Exported {nrm_csv_path.name} ({len(nrm_summary_rows)} models)")

    # 3. Village AOI Breakdown + Indicator Explorer + Inspector Scorecard for DPR HTML Report
    _hide_all_layers(project)
    for lyr in (r_clart, r_lulc_latest, v_wd, v_admin, v_drain):
        _set_vis(root, lyr, True)
    _wait_canvas(canvas, 500)

    aoi_sum = None
    if v_admin is not None:
        first_vil = next(v_admin.getFeatures())
        v_admin.selectByIds([first_vil.id()])
        aoi_sum = compute_polygon_aoi_breakdown_qgis(v_admin, selected_only=True, grid_max_dim=55)

    ind_info = None
    if v_wd is not None:
        ind_info = explore_vector_indicator_qgis(
            v_wd, "Net2020_25", alias_label="Net Well Depth Change 2020–25 [m]"
        )
        apply_indicator_choropleth_qgis(v_wd, "Net2020_25", classes=5)

    # Inspect a real MWS point inside Masalia (MWS 12_347489 centroid or first feature)
    inspect_res = None
    if v_wd is not None:
        target_feat = None
        for feat in v_wd.getFeatures():
            if str(feat["uid"]) == "12_347489":
                target_feat = feat
                break
        if target_feat is None:
            target_feat = next(v_wd.getFeatures())
        pt = target_feat.geometry().pointOnSurface().asPoint()
        plugin.inspect_point_on_canvas(float(pt.y()), float(pt.x()))
        inspect_res = dock._last_inspect_result

    tc, st = diag_sum["tier_counts"], diag_sum["stress_totals"]
    nrm_table_rows = "\n".join(
        "<tr>"
        f"<td style='padding:6px 10px;border:1px solid #cbd5e1;'><b>{html_lib.escape(r['title'])}</b></td>"
        f"<td style='padding:6px 10px;border:1px solid #cbd5e1;'>{html_lib.escape(r['criteria'])}</td>"
        f"<td style='padding:6px 10px;border:1px solid #cbd5e1;text-align:right;'><b>{r['high_priority_ha']:,.1f} ha</b></td>"
        f"<td style='padding:6px 10px;border:1px solid #cbd5e1;text-align:right;'>{r['moderate_priority_ha']:,.1f} ha</td>"
        "</tr>"
        for r in nrm_summary_rows
    )
    dpr_sections = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<title>CoRE Stack Watershed DPR Landscape Report — Masalia, Dumka, Jharkhand</title>"
        "<style>body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:960px;margin:24px auto;padding:0 18px;color:#1e293b;line-height:1.55;}"
        "h1{color:#0f4c5c;border-bottom:3px solid #0f766e;padding-bottom:8px;}h2{color:#0f766e;margin-top:26px;border-bottom:1px solid #e2e8f0;padding-bottom:4px;}"
        ".kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:14px 0;}"
        ".kpi{background:#f0fdfa;border:1px solid #99f6e4;border-radius:8px;padding:10px 12px;}.kpi b{font-size:1.25rem;color:#0f4c5c;display:block;}"
        "table{border-collapse:collapse;width:100%;font-size:13px;margin:10px 0;}th{background:#0f4c5c;color:#fff;padding:7px 10px;text-align:left;border:1px solid #0f4c5c;}</style></head><body>",
        "<h1>CoRE Stack Watershed &amp; Gram Sabha DPR Landscape Report — Masalia Block (Dumka, Jharkhand)</h1>",
        "<p>Generated directly by <b>CoRE Stack Explorer for QGIS (v0.4.2)</b> using live open STAC datasets from "
        "<a href='https://core-stack.org/'>core-stack.org</a> (zero backend server required).</p>",
        f"<h2>1. Block-Wide Watershed Stress &amp; Opportunity Diagnostic ({diag_sum['total_mws']} Micro-Watersheds)</h2>",
        "<div class='kpi-grid'>"
        f"<div class='kpi'><span>Total Micro-Watersheds</span><b>{diag_sum['total_mws']}</b></div>"
        f"<div class='kpi'><span>Critical / High Stress</span><b>{tc['Critical']} / {tc['High']}</b></div>"
        f"<div class='kpi'><span>Groundwater Stress MWS</span><b>{st['gw_stress']}</b></div>"
        f"<div class='kpi'><span>Drought-Prone MWS</span><b>{st['drought_stress']}</b></div>"
        f"<div class='kpi'><span>Rainfed Single-Kharif Risk</span><b>{st['irrigation_risk']}</b></div>"
        f"<div class='kpi'><span>Pond Rejuvenation MWS</span><b>{st['waterbody_rejuv_mws']}</b></div>"
        "</div>",
        "<h2>2. Multi-Intervention NRM Site Suitability Summary (Masalia Block)</h2>",
        "<table><thead><tr><th>NRM Intervention / Custom Rule</th><th>Biophysical Criteria</th>"
        "<th>High Priority (ha)</th><th>Moderate Priority (ha)</th></tr></thead>"
        f"<tbody>{nrm_table_rows}</tbody></table>",
        "<h2>3. Micro-Watershed Inflow &amp; Outflow Budget (MWS 12_347489)</h2>",
        render_mws_inflow_outflow_html(mws_io_info),
    ]
    if aoi_sum:
        dpr_sections.extend(["<h2>4. Custom Village / AOI Hectare &amp; % CLART/LULC Breakdown</h2>", render_aoi_breakdown_html(aoi_sum)])
    if ind_info:
        dpr_sections.extend(["<h2>5. Indicator Distribution Explorer (Net Well Depth Change 2020–25)</h2>", render_indicator_explorer_html(ind_info)])
    if inspect_res:
        dpr_sections.extend(["<h2>6. Sample Clicked MWS Ecological &amp; Water-Budget Scorecard</h2>", render_inspector_html(inspect_res)])
    dpr_sections.append(
        "<hr/><p style='font-size:12px;color:#64748b;'>Generated with <b>CoRE Stack Explorer for QGIS (v0.4.2)</b> "
        "(<a href='https://github.com/amitportal/qgis-plugin-corestack'>github.com/amitportal/qgis-plugin-corestack</a> · "
        "QGIS Plugins Portal: <a href='https://plugins.qgis.org/plugins/corestack_qgis'>plugins.qgis.org/plugins/corestack_qgis</a> [pending approval] · "
        "Datasets: CC-BY-4.0 / CC-BY-SA-4.0 · Primary community data governed by respective village Gram Sabhas).</p></body></html>"
    )
    dpr_html_path = SAMPLES_DIR / "masalia_watershed_dpr_report.html"
    dpr_html_path.write_text("\n".join(dpr_sections), encoding="utf-8")
    print(f"Exported {dpr_html_path.name} ({dpr_html_path.stat().st_size / 1024:.1f} KB)")

    # 4. Publication-Ready A4 Gram Sabha Watershed Plan PDF
    _hide_all_layers(project)
    for lyr in (r_clart, v_drain, lyr_rivers, lyr_canals, v_admin):
        _set_vis(root, lyr, True)
    plugin.focus_wgs84_bbox(bbox)
    _wait_canvas(canvas, 600)
    perc_ha = next((r["high_priority_ha"] for r in nrm_summary_rows if r["intervention_id"] == "percolation_tank"), 0.0)
    cd_ha = next((r["high_priority_ha"] for r in nrm_summary_rows if r["intervention_id"] == "check_dam"), 0.0)
    layout = create_watershed_print_layout(
        iface,
        title="CoRE Stack — Masalia Watershed Plan",
        subtitle="Dumka District, Jharkhand (QGIS 4.2.3 · v0.4.2)",
        summary_lines=[
            f"Micro-Watersheds: {diag_sum['total_mws']}",
            f"Critical/High Stress: {tc['Critical'] + tc['High']} (GW: {st['gw_stress']})",
            f"Pond Rejuv. MWS: {st['waterbody_rejuv_mws']}",
            f"Percolation High Priority: {perc_ha:,.0f} ha",
            f"Check Dam High Priority: {cd_ha:,.0f} ha",
        ],
    )
    exporter = QgsLayoutExporter(layout)
    pdf_path = SAMPLES_DIR / "masalia_gram_sabha_watershed_plan_a4.pdf"
    pdf_res = exporter.exportToPdf(str(pdf_path), QgsLayoutExporter.PdfExportSettings())
    print(f"Exported {pdf_path.name} (status={pdf_res}, {pdf_path.stat().st_size / 1024:.1f} KB)")

    plugin.unload()
    qgs.exitQgis()
    print("ALL v0.4.2 showcase animations, screenshots, and planning samples captured successfully!")


if __name__ == "__main__":
    main()
