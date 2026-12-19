#!/usr/bin/env python3
"""Drive live Windows QGIS 4.2.3 (PyQt6) to capture 1920x1080 tutorial screenshots & video clip frames.

Run via OSGeo4W python-qgis.bat:
  C:\\Users\\kamit\\AppData\\Local\\Programs\\OSGeo4W\\bin\\python-qgis.bat scripts\\capture_live_qgis_tutorial.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsLayoutExporter,
    QgsLayerTreeModel,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDockWidget,
    QMainWindow,
    QToolBar,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MEDIA_DIR = REPO_ROOT / "docs" / "tutorial" / "media"
FRAMES_DIR = MEDIA_DIR / "_frames"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)


def _pump(ms: int = 250):
    end = time.time() + ms / 1000.0
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)


def _wait_canvas(canvas: QgsMapCanvas, ms: int = 900):
    canvas.refresh()
    canvas.waitWhileRendering()
    _pump(ms)


def _annotate_banner(img_path: Path, step_badge: str, caption: str) -> None:
    """Stamp a crisp subtle lower-left tutorial callout pill onto a captured frame for video/docs."""
    img = QImage(str(img_path))
    if img.isNull():
        return
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing if hasattr(QPainter, "RenderHint") else QPainter.Antialiasing)
    # Dark translucent bottom banner over the map canvas region only (bottom-left)
    bx, by, bw, bh = 28, img.height() - 88, 1080, 56
    p.setBrush(QColor(15, 23, 42, 215))
    p.setPen(QPen(QColor("#0f766e"), 2))
    p.drawRoundedRect(bx, by, bw, bh, 10, 10)

    # Teal step badge
    p.setBrush(QColor("#0f766e"))
    p.setPen(Qt.PenStyle.NoPen if hasattr(Qt, "PenStyle") else Qt.NoPen)
    p.drawRoundedRect(bx + 12, by + 10, 126, 36, 7, 7)

    f_badge = QFont("Segoe UI", 12)
    f_badge.setBold(True)
    p.setFont(f_badge)
    p.setPen(QColor("#ffffff"))
    align_c = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, "AlignmentFlag") else Qt.AlignCenter
    p.drawText(bx + 12, by + 10, 126, 36, align_c, step_badge)

    f_cap = QFont("Segoe UI", 13)
    f_cap.setBold(True)
    p.setFont(f_cap)
    p.setPen(QColor("#f8fafc"))
    align_l = (
        (Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if hasattr(Qt, "AlignmentFlag")
        else (Qt.AlignVCenter | Qt.AlignLeft)
    )
    p.drawText(bx + 154, by + 6, bw - 170, 44, align_l, caption)
    p.end()
    img.save(str(img_path))


def _grab_window(win: QMainWindow, dest: Path, badge: str = "", caption: str = "") -> None:
    _pump(220)
    pm = win.grab()
    pm.save(str(dest))
    if badge and caption:
        _annotate_banner(dest, badge, caption)
    print(f"Captured {dest.name} ({pm.width()}x{pm.height()})")


def main() -> None:
    qgs = QgsApplication([], True)
    qgs.initQgis()

    import corestack_qgis
    from corestack_qgis.core import evaluate_mws_stress_and_opportunities, trace_mws_hydrological_network
    from corestack_qgis.qgis_integrations import (
        apply_indicator_choropleth_qgis,
        compute_polygon_aoi_breakdown_qgis,
        create_categorized_memory_layer,
        create_watershed_print_layout,
        explore_vector_indicator_qgis,
        render_aoi_breakdown_html,
        render_indicator_explorer_html,
        run_nrm_suitability_layer_qgis,
    )

    project = QgsProject.instance()
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))

    win = QMainWindow()
    win.setWindowTitle("QGIS 4.2.3 — CoRE Stack Explorer Tutorial (Masalia, Dumka, Jharkhand)")
    win.resize(1920, 1080)
    win.setStyleSheet("QMainWindow { background: #f1f5f9; }")

    canvas = QgsMapCanvas(win)
    canvas.setCanvasColor(QColor("#f8fafc"))
    canvas.enableAntiAliasing(True)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    win.setCentralWidget(canvas)

    # Real QGIS Layer Tree Dock on Left
    tree_dock = QDockWidget("Layers", win)
    tree_view = QgsLayerTreeView(tree_dock)
    tree_model = QgsLayerTreeModel(project.layerTreeRoot())
    tree_model.setFlag(QgsLayerTreeModel.Flag.AllowNodeChangeVisibility if hasattr(QgsLayerTreeModel, "Flag") else QgsLayerTreeModel.AllowNodeChangeVisibility)
    tree_model.setFlag(QgsLayerTreeModel.Flag.ShowLegendAsTree if hasattr(QgsLayerTreeModel, "Flag") else QgsLayerTreeModel.ShowLegendAsTree)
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
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon if hasattr(Qt, "ToolButtonStyle") else Qt.ToolButtonTextBesideIcon
    )
    win.addToolBar(toolbar)

    class LiveIface:
        def mainWindow(self): return win
        def mapCanvas(self): return canvas
        def addDockWidget(self, area, dock):
            dock.setMinimumWidth(470)
            dock.setMaximumWidth(520)
            win.addDockWidget(area, dock)
        def removeDockWidget(self, dock): win.removeDockWidget(dock)
        def addToolBarIcon(self, action): toolbar.addAction(action)
        def removeToolBarIcon(self, action): toolbar.removeAction(action)
        def addPluginToWebMenu(self, _m, _a): pass
        def removePluginWebMenu(self, _m, _a): pass
        def registerLocatorFilter(self, _f): pass
        def deregisterLocatorFilter(self, _f): pass
        def openLayoutDesigner(self, _layout): pass
        def showAttributeTable(self, _lyr): pass

    iface = LiveIface()
    plugin = corestack_qgis.classFactory(iface)
    plugin.initGui()
    dock = plugin.dock
    dock._did_initial_live_sync = True  # control sync timing explicitly
    dock.show()
    win.show()
    _pump(400)

    # Fetch real Masalia, Dumka, Jharkhand block from index & sync live catalog
    synced = plugin.stac_client.sync_live_collections_fast(plugin.stac_index)
    plugin.stac_index = synced
    masalia = next(
        b for b in plugin.stac_index["blocks"]
        if b["state"] == "jharkhand" and b["district"] == "dumka" and b["block"] == "masalia"
    )
    scope_id = "jharkhand/dumka/masalia"

    # Synchronously fetch Masalia series so all tutorial steps are deterministic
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
    dock.bundle_combo.setCurrentIndex(0)
    dock._on_bundle_selected()
    plugin.focus_wgs84_bbox(tuple(masalia["bbox"]))
    _wait_canvas(canvas, 500)

    # Helper to load a real CoRE Stack layer cleanly (with official .qml style)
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
            item=item, data_path=dpath, qml_path=qml,
            layer_key=lkey, theme=ser.theme, group_label=group,
            year=ref.year, scope_id=scope_id,
        )
        return out["layer"]

    # Load core Masalia layers in optimal bottom-to-top cartographic order (latest LULC matches KYL bundle!)
    r_lulc_17 = load_layer("land_use_land_cover_raster", year="2017")
    r_lulc_latest = load_layer("land_use_land_cover_raster", year="latest")
    r_slope = load_layer("slope_percentage_raster")
    r_clart = load_layer("clart_raster")
    v_wd = load_layer("change_in_well_depth_vector")
    v_ci = load_layer("cropping_intensity_vector")
    v_dr = load_layer("drought_frequency_vector")
    v_admin = load_layer("admin_boundaries_vector")
    v_drain = load_layer("drainage_lines_vector")

    # Hide slope & LULC 2017 so CLART + Well Depth + Drainage + Admin shine visually (still inspectable when needed!)
    root = project.layerTreeRoot()
    for lyr in (r_slope, r_lulc_17, v_ci, v_dr):
        if lyr is not None:
            node = root.findLayer(lyr.id())
            if node is not None:
                node.setItemVisibilityChecked(False)

    dock._refresh_layer_list_widget()
    dock.refresh_layer_dependent_combos()
    dock._on_bundle_selected()
    dock._refresh_downloads_ledger_ui()
    plugin.focus_wgs84_bbox(tuple(masalia["bbox"]))
    _wait_canvas(canvas, 900)

    # --- SCREENSHOT 1: Layers Tab with [✓ On Map] badges & Bundle Download Manifest ---
    dock.tabs.setCurrentIndex(0)
    _grab_window(
        win,
        MEDIA_DIR / "01_explorer_overview.png",
        "STEP 1",
        "Browse 680+ live landscapes, Guided Bundles & [✓ On Map] / [● Cached] download manifests",
    )

    # --- SCREENSHOT 2: Auto-Styled CoRE Stack Layers (CLART + Drainage + Admin) ---
    for lyr in (v_wd,):
        if lyr is not None:
            node = root.findLayer(lyr.id())
            if node is not None:
                node.setItemVisibilityChecked(False)
    _wait_canvas(canvas, 800)
    _grab_window(
        win,
        MEDIA_DIR / "02_styled_watershed_layers.png",
        "STEP 2",
        "Official CoRE Stack .qml styling: 30m CLART recharge zones, drainage network & village boundaries",
    )

    # Re-enable Well Depth (with translucent polygons) + LULC 2017/latest for rich multi-year Inspection!
    for lyr in (v_wd, r_lulc_17, r_lulc_latest, v_dr):
        if lyr is not None:
            node = root.findLayer(lyr.id())
            if node is not None:
                node.setItemVisibilityChecked(True)
    if v_wd is not None:
        v_wd.setOpacity(0.55)
    _wait_canvas(canvas, 700)

    # Pick 4 distinct real MWS centroids inside Masalia for animated Inspector walkthrough clip!
    mws_pts = []
    if v_wd is not None:
        for feat in v_wd.getFeatures():
            pt = feat.geometry().pointOnSurface().asPoint()
            mws_pts.append((float(pt.y()), float(pt.x()), str(feat["uid"])))
            if len(mws_pts) >= 5:
                break

    # --- SCREENSHOT 3 + CLIP 1 FRAMES: Live CoRE Stack Inspector clicking across watersheds ---
    clip1_frames = []
    dock.set_inspect_tool_active = plugin.set_inspect_tool_active
    plugin.set_inspect_tool_active(True)
    for idx, (lat, lon, uid) in enumerate(mws_pts[:4]):
        plugin.inspect_point_on_canvas(lat, lon)
        _wait_canvas(canvas, 500)
        f_path = FRAMES_DIR / f"c1_{idx:02d}.png"
        _grab_window(
            win,
            f_path,
            f"INSPECT {idx + 1}/4",
            f"Click MWS {uid} — highlights actual polygon + decodes CLART, LULC trajectory & JSON water budget",
        )
        clip1_frames.append(f_path)
        if idx == 0:
            (MEDIA_DIR / "03_inspector_raster_and_polygon.png").write_bytes(f_path.read_bytes())
    plugin.set_inspect_tool_active(False)

    # --- SCREENSHOT 4: Watershed Stress & Opportunity Diagnostic + Canvas Selection ---
    dock.tabs.setCurrentIndex(2)
    diag_colls = {}
    for lk, lyr in [
        ("change_in_well_depth_vector", v_wd),
        ("cropping_intensity_vector", v_ci),
        ("drought_frequency_vector", v_dr),
    ]:
        if lyr is not None:
            p = Path(str(lyr.source()).split("|")[0])
            if p.is_file():
                diag_colls[lk] = json.loads(p.read_text(encoding="utf-8", errors="replace"))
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
    dock._last_stress_layer_id = lyr_stress.id()
    dock._last_stress_summary = diag_sum
    for b in (dock.sel_critical_btn, dock.sel_gw_btn, dock.sel_drought_btn, dock.sel_wb_btn):
        b.setEnabled(True)
    dock._on_select_stressed_mws("critical")
    tc, st = diag_sum["tier_counts"], diag_sum["stress_totals"]
    dock.analysis_browser.setHtml(
        f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Watershed Stress &amp; Opportunity — Masalia</h3>"
        f"<p style='font-size:11px;'>Scored <b>{diag_sum['total_mws']}</b> micro-watersheds: "
        f"<b>Critical:</b> {tc['Critical']} · <b>High:</b> {tc['High']} · <b>Moderate:</b> {tc['Moderate']} · <b>Stable:</b> {tc['Stable']}<br/>"
        f"GW Stress: <b>{st['gw_stress']}</b> · Drought: <b>{st['drought_stress']}</b> · Rainfed Single-Kharif Risk: <b>{st['irrigation_risk']}</b></p>"
    )
    plugin.clear_highlights()
    _wait_canvas(canvas, 800)
    _grab_window(
        win,
        MEDIA_DIR / "04_watershed_stress_diagnostic.png",
        "STEP 4",
        "Watershed Stress & Opportunity Diagnostic — 1-click selection of High/Critical MWS on canvas",
    )
    (FRAMES_DIR / "c2_00.png").write_bytes((MEDIA_DIR / "04_watershed_stress_diagnostic.png").read_bytes())

    # Clip 2 frame 1: 1-click GW Stress filter highlight
    dock._on_select_stressed_mws("gw")
    _wait_canvas(canvas, 500)
    _grab_window(
        win,
        FRAMES_DIR / "c2_01.png",
        "STEP 4B",
        "Filter micro-watersheds by Groundwater Stress with one click directly on the QGIS canvas",
    )

    # --- SCREENSHOT 5: Ridge-to-Valley Hydrological Network (Polygons + Flow Links) ---
    conn_ser = by_key.get("mws_connectivity_vector")
    if conn_ser is not None:
        citem = plugin.stac_client.fetch_item(conn_ser.latest_item().href)
        cpath = plugin.stac_client.download_item_data(citem, layer_key="mws_connectivity_vector", scope=scope_id)
        conn_fc = json.loads(cpath.read_text(encoding="utf-8", errors="replace"))
        # Pick a connected seed UID with both upstream & downstream links!
        seed_uid = mws_pts[0][2]
        for cf in conn_fc.get("features") or []:
            cp = cf.get("properties") or {}
            if cp.get("upstream") and cp.get("downstream") and cp.get("uid"):
                seed_uid = str(cp["uid"])
                break
        dock.trace_uid_input.setText(seed_uid)
        traced = trace_mws_hydrological_network(
            conn_fc.get("features") or [],
            [seed_uid],
            mws_polygon_features=diag_colls["change_in_well_depth_vector"]["features"],
        )
        create_categorized_memory_layer(
            f"Ridge-to-Valley Catchments (MWS {seed_uid})",
            traced["feature_collection"],
            category_field="flow_role",
            category_colors={
                "Upstream Catchment (Ridge)": "#2563eb",
                "Selected Watershed": "#dc2626",
                "Downstream Cascade (Valley)": "#0d9488",
            },
            group_name="Ridge-to-Valley Network",
            analytic_id=f"trace_poly:{scope_id}",
            replace_existing=True,
        )
        if traced["flow_lines_collection"]["features"]:
            create_categorized_memory_layer(
                f"Ridge-to-Valley Flow Links (MWS {seed_uid})",
                traced["flow_lines_collection"],
                category_field="flow_role",
                category_colors={
                    "Upstream Flow (Ridge -> Site)": "#1d4ed8",
                    "Downstream Flow (Site -> Valley)": "#0f766e",
                },
                group_name="Ridge-to-Valley Network",
                analytic_id=f"trace_lines:{scope_id}",
                replace_existing=True,
            )
        dock.analysis_browser.setHtml(
            f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Ridge-to-Valley Flow Network — MWS {seed_uid}</h3>"
            f"<p style='font-size:11px;'><b>Upstream Catchments (Ridge):</b> {len(traced['upstream_uids'])} MWS (blue)<br/>"
            f"<b>Downstream Cascade (Valley):</b> {len(traced['downstream_uids'])} MWS (teal)<br/>"
            "Joined onto full MWS polygons with directed flow links for ridge-to-valley planning.</p>"
        )
    node_s = root.findLayer(lyr_stress.id())
    if node_s is not None:
        node_s.setItemVisibilityChecked(False)
    _wait_canvas(canvas, 800)
    _grab_window(
        win,
        MEDIA_DIR / "05_ridge_to_valley_network.png",
        "STEP 5",
        "Ridge-to-Valley Hydrological Tracer — upstream catchments (blue) & downstream cascade (teal)",
    )
    (FRAMES_DIR / "c2_02.png").write_bytes((MEDIA_DIR / "05_ridge_to_valley_network.png").read_bytes())

    # --- SCREENSHOT 6: NRM Site Suitability + Village AOI Landscape Breakdown ---
    b = masalia["bbox"]
    suit_lyr, suit_info = run_nrm_suitability_layer_qgis("percolation_tank", QgsRectangle(b[0], b[1], b[2], b[3]), grid_dim=65)
    if v_admin is not None:
        first_vil = next(v_admin.getFeatures())
        v_admin.selectByIds([first_vil.id()])
        aoi_sum = compute_polygon_aoi_breakdown_qgis(v_admin, selected_only=True, grid_max_dim=50)
        dock.analysis_browser.setHtml(render_aoi_breakdown_html(aoi_sum))
    _wait_canvas(canvas, 800)
    _grab_window(
        win,
        MEDIA_DIR / "06_nrm_suitability_and_aoi_breakdown.png",
        "STEP 6",
        "NRM Percolation Tank Site Suitability + Custom Village AOI Hectare & % CLART Breakdown",
    )
    (FRAMES_DIR / "c2_03.png").write_bytes((MEDIA_DIR / "06_nrm_suitability_and_aoi_breakdown.png").read_bytes())

    # --- SCREENSHOT 7: Interactive Indicator Explorer & 1-Click Choropleth Switcher ---
    node_suit = root.findLayer(suit_lyr.id())
    if node_suit is not None:
        node_suit.setItemVisibilityChecked(False)
    if v_wd is not None:
        node_wd = root.findLayer(v_wd.id())
        if node_wd is not None:
            node_wd.setItemVisibilityChecked(True)
        v_wd.setOpacity(0.85)
        ind_info = explore_vector_indicator_qgis(v_wd, "Net2020_25", alias_label="Net Well Depth Change 2020–25 [m]")
        apply_indicator_choropleth_qgis(v_wd, "Net2020_25", classes=5)
        dock.analysis_browser.setHtml(render_indicator_explorer_html(ind_info))
    dock.refresh_layer_dependent_combos()
    _wait_canvas(canvas, 800)
    _grab_window(
        win,
        MEDIA_DIR / "07_indicator_explorer_choropleth.png",
        "STEP 7",
        "Interactive Indicator Explorer — live histogram, Top/Bottom-5 table & 1-click choropleth styling",
    )
    (FRAMES_DIR / "c2_04.png").write_bytes((MEDIA_DIR / "07_indicator_explorer_choropleth.png").read_bytes())

    # --- SCREENSHOT 8: Gram-Sabha Print-Ready A4 Map Layout (with Vectorized CoRE Stack Logo!) ---
    # Keep only the clean cartographic layers visible on the printed A4 map so the legend is crisp!
    for lyr in (r_lulc_17, r_lulc_latest, v_dr):
        if lyr is not None:
            node = root.findLayer(lyr.id())
            if node is not None:
                node.setItemVisibilityChecked(False)
    _wait_canvas(canvas, 500)
    layout = create_watershed_print_layout(
        iface,
        title="CoRE Stack — Masalia Watershed Plan",
        subtitle="Dumka, Jharkhand",
        summary_lines=[
            f"Micro-Watersheds: {diag_sum['total_mws']}",
            f"High/Critical Stress: {tc['Critical'] + tc['High']}",
            f"GW Stress MWS: {st['gw_stress']}",
            f"Percolation High Priority: {suit_info['high_ha']:,.0f} ha",
        ],
    )
    exporter = QgsLayoutExporter(layout)
    img_settings = QgsLayoutExporter.ImageExportSettings()
    img_settings.dpi = 160
    print_png = MEDIA_DIR / "08_print_layout_watershed_map.png"
    res_exp = exporter.exportToImage(str(print_png), img_settings)
    print("Exported Print Layout PNG status:", res_exp)

    # Composite Print Layout into a crisp 1920x1080 frame (c2_05.png) for Clip 2 finale
    if print_png.is_file():
        src_img = QImage(str(print_png))
        if not src_img.isNull():
            frame = QImage(1920, 1080, QImage.Format.Format_ARGB32 if hasattr(QImage, "Format") else QImage.Format_ARGB32)
            frame.fill(QColor("#0f172a"))
            scaled = src_img.scaled(
                1720,
                940,
                Qt.AspectRatioMode.KeepAspectRatio if hasattr(Qt, "AspectRatioMode") else Qt.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation if hasattr(Qt, "TransformationMode") else Qt.SmoothTransformation,
            )
            p = QPainter(frame)
            x0 = (1920 - scaled.width()) // 2
            y0 = (980 - scaled.height()) // 2
            p.drawImage(x0, y0, scaled)
            p.end()
            c2_05 = FRAMES_DIR / "c2_05.png"
            frame.save(str(c2_05))
            _annotate_banner(
                c2_05,
                "STEP 8",
                "1-Click Gram Sabha Print Map Layout (A4) with Vectorized CoRE Stack Logo & Metric Scale Bar",
            )

    # Also capture Settings & Downloads Transparency Ledger screenshot for docs!
    dock._open_downloads_ledger()
    _pump(300)
    _grab_window(
        win,
        MEDIA_DIR / "09_downloads_and_cache_ledger.png",
        "TRANSPARENCY",
        "Live Downloads & Cache Ledger + Auto-Updating STAC Discovery (Zero Duplicate Downloads)",
    )

    plugin.unload()
    qgs.exitQgis()
    print("Tutorial capture completed successfully!")


if __name__ == "__main__":
    main()
