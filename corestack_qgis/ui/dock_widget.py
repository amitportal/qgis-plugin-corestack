"""4-Tab CoRE Stack Explorer DockWidget: Layers | Inspector | Analyze & Plan | Settings.

Thread-safety rule: ALL network I/O runs inside QThread workers; all QgsProject,
QgsVectorLayer, QgsRasterLayer, QgsPrintLayout, and Qt widget mutations run on the main thread.
"""

from __future__ import annotations

import html as html_lib
import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from qgis.core import QgsProject, QgsRectangle, QgsVectorLayer, QgsWkbTypes
from qgis.PyQt.QtCore import QThread, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QPixmap
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core import (
    DEFAULT_STAC_ROOT_URL,
    GUIDED_METHODOLOGY_BUNDLES,
    MIRROR_STAC_ROOT_URL,
    NRM_SUITABILITY_PRESETS,
    ParsedStacItem,
    StacLayerSeries,
    build_stac_place_dossier,
    dossier_to_html,
    evaluate_mws_stress_and_opportunities,
    get_methodology_bundle,
    match_bundle_to_block_series,
    resolve_location_code,
    resolve_stacd_lineage,
    save_user_stac_catalog_index,
    search_stac_index,
    trace_mws_hydrological_network,
)
from ..inspector import inspect_loaded_qgis_layers, render_inspector_html
from ..qgis_integrations import (
    compute_polygon_aoi_breakdown_qgis,
    configure_temporal_properties_on_loaded_layers,
    create_categorized_memory_layer,
    create_watershed_print_layout,
    render_aoi_breakdown_html,
    run_nrm_suitability_layer_qgis,
)
from ..qt_compat import (
    CHECKED,
    EXTENDED_SELECTION,
    ITEM_IS_USER_CHECKABLE,
    KEEP_ASPECT_RATIO,
    SMOOTH_TRANSFORMATION,
    UNCHECKED,
    USER_ROLE,
)


class _BackgroundWorker(QThread):
    """Generic background QThread returning pure-Python results safely to the main Qt thread."""

    finishedOk = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.finishedOk.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc))


class CoreStackDockWidget(QDockWidget):
    """CoRE Stack Explorer Dock with 4 practitioner-focused tabs."""

    def __init__(self, plugin, parent=None):
        super().__init__("CoRE Stack Explorer", parent)
        self._plugin = plugin
        self.setObjectName("CoreStackExplorerDock")
        self._workers: List[_BackgroundWorker] = []

        self._active_block: Optional[Dict[str, Any]] = None
        self._active_series: List[StacLayerSeries] = []
        self._active_item: Optional[ParsedStacItem] = None
        self._last_inspect_result: Optional[Dict[str, Any]] = None
        self._last_stress_layer_id: Optional[str] = None
        self._last_stress_summary: Optional[Dict[str, Any]] = None

        root = QWidget(self)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(6)

        self.tabs = QTabWidget(root)
        main_layout.addWidget(self.tabs, 1)

        self._build_tab_layers()
        self._build_tab_inspector()
        self._build_tab_analyze_and_plan()
        self._build_tab_settings()

        self.progress_bar = QProgressBar(root)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.hide()
        main_layout.addWidget(self.progress_bar)

        cnt = self._plugin.stac_index.get("counts") or {}
        self.status_label = QLabel(
            f"Ready — {cnt.get('blocks', 0)} blocks across {cnt.get('states', 0)} states",
            root,
        )
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)

        self.setWidget(root)
        self._populate_state_dropdown()
        self._populate_pan_india_dropdown()
        self._populate_analyze_ui()

    def _run_async(self, status_msg: str, fn: Callable[[], Any], on_ok: Callable[[Any], None]):
        self.status_label.setText(status_msg)
        self.progress_bar.show()
        worker = _BackgroundWorker(fn, self)

        def _done(res):
            self.progress_bar.hide()
            if worker in self._workers:
                self._workers.remove(worker)
            on_ok(res)

        def _err(msg):
            self.progress_bar.hide()
            if worker in self._workers:
                self._workers.remove(worker)
            self.status_label.setText(f"Error: {msg}")

        worker.finishedOk.connect(_done)
        worker.failed.connect(_err)
        self._workers.append(worker)
        worker.start()

    # ==================================================================
    # Tab 1: Layers (Landscape & Layer Browser)
    # ==================================================================

    def _build_tab_layers(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        # Quick jump search bar (quiet supporting component)
        search_row = QHBoxLayout()
        self.omnibox = QLineEdit(tab)
        self.omnibox.setPlaceholderText("Jump to a block/tehsil, theme, or coordinates...")
        self.omnibox.returnPressed.connect(self._on_omnibox_search)
        self.scope_combo = QComboBox(tab)
        self.scope_combo.addItem("All India", "auto")
        self.scope_combo.addItem("In Map View", "view")
        self.search_btn = QPushButton("Find", tab)
        self.search_btn.clicked.connect(self._on_omnibox_search)
        search_row.addWidget(self.omnibox, 1)
        search_row.addWidget(self.scope_combo)
        search_row.addWidget(self.search_btn)
        lay.addLayout(search_row)

        self.search_results_list = QListWidget(tab)
        self.search_results_list.setMaximumHeight(105)
        self.search_results_list.hide()
        self.search_results_list.itemClicked.connect(self._on_search_result_clicked)
        lay.addWidget(self.search_results_list)

        mode_row = QHBoxLayout()
        self.catalog_mode_combo = QComboBox(tab)
        self.catalog_mode_combo.addItem("Block / Tehsil Landscapes", "tehsil")
        self.catalog_mode_combo.addItem("Pan-India Thematic Layers", "pan_india")
        self.catalog_mode_combo.currentIndexChanged.connect(self._on_catalog_mode_changed)
        mode_row.addWidget(QLabel("Scope:", tab))
        mode_row.addWidget(self.catalog_mode_combo, 1)
        lay.addLayout(mode_row)

        self.tehsil_group = QGroupBox("Select Landscape (State → District → Block)", tab)
        tf = QFormLayout(self.tehsil_group)
        self.state_combo = QComboBox(self.tehsil_group)
        self.district_combo = QComboBox(self.tehsil_group)
        self.block_combo = QComboBox(self.tehsil_group)
        self.state_combo.currentIndexChanged.connect(self._on_state_changed)
        self.district_combo.currentIndexChanged.connect(self._on_district_changed)
        self.block_combo.currentIndexChanged.connect(self._on_block_changed)
        tf.addRow("State:", self.state_combo)
        tf.addRow("District:", self.district_combo)
        tf.addRow("Block/Tehsil:", self.block_combo)
        lay.addWidget(self.tehsil_group)

        self.pan_india_group = QGroupBox("Pan-India Theme", tab)
        pf = QFormLayout(self.pan_india_group)
        self.pan_india_combo = QComboBox(self.pan_india_group)
        self.pan_india_combo.currentIndexChanged.connect(self._on_pan_india_changed)
        pf.addRow("Theme:", self.pan_india_combo)
        self.pan_india_group.hide()
        lay.addWidget(self.pan_india_group)

        # Guided bundle quick-load bar right inside Layers
        bundle_row = QHBoxLayout()
        self.bundle_combo = QComboBox(tab)
        for b in GUIDED_METHODOLOGY_BUNDLES:
            self.bundle_combo.addItem(b.title, b.id)
        self.bundle_combo.currentIndexChanged.connect(self._on_bundle_selected)
        self.load_bundle_btn = QPushButton("Load Bundle", tab)
        self.load_bundle_btn.clicked.connect(self._on_load_bundle)
        bundle_row.addWidget(self.bundle_combo, 1)
        bundle_row.addWidget(self.load_bundle_btn)
        lay.addLayout(bundle_row)

        filt_row = QHBoxLayout()
        self.theme_filter_combo = QComboBox(tab)
        self.theme_filter_combo.addItem("All Themes", "")
        self.theme_filter_combo.currentIndexChanged.connect(self._refresh_layer_list_widget)
        self.layer_filter_input = QLineEdit(tab)
        self.layer_filter_input.setPlaceholderText("Filter layers...")
        self.layer_filter_input.textChanged.connect(self._refresh_layer_list_widget)
        self.year_combo = QComboBox(tab)
        self.year_combo.addItem("Latest Year", "latest")
        self.year_combo.addItem("All Years", "all")
        filt_row.addWidget(self.theme_filter_combo)
        filt_row.addWidget(self.layer_filter_input, 1)
        filt_row.addWidget(self.year_combo)
        lay.addLayout(filt_row)

        self.layers_list = QListWidget(tab)
        self.layers_list.setSelectionMode(EXTENDED_SELECTION)
        self.layers_list.currentItemChanged.connect(self._on_layer_highlighted)
        lay.addWidget(self.layers_list, 2)

        opts_row = QHBoxLayout()
        self.clip_canvas_cb = QCheckBox("Clip vectors to map view", tab)
        self.wms_preview_cb = QCheckBox("Fast WMS preview (rasters)", tab)
        opts_row.addWidget(self.clip_canvas_cb)
        opts_row.addWidget(self.wms_preview_cb)
        lay.addLayout(opts_row)

        btn_row = QHBoxLayout()
        self.load_selected_btn = QPushButton("Add Selected Layers to Map (Auto-Styled)", tab)
        self.load_selected_btn.clicked.connect(self._on_load_selected_layers)
        self.zoom_block_btn = QPushButton("Zoom to Block", tab)
        self.zoom_block_btn.clicked.connect(self._on_zoom_active_block)
        btn_row.addWidget(self.load_selected_btn, 1)
        btn_row.addWidget(self.zoom_block_btn)
        lay.addLayout(btn_row)

        insp_box = QGroupBox("Layer Methodology & Legend", tab)
        insp_lay = QVBoxLayout(insp_box)
        self.thumb_label = QLabel(insp_box)
        self.thumb_label.setMaximumHeight(96)
        self.thumb_label.hide()
        self.item_info_browser = QTextBrowser(insp_box)
        self.item_info_browser.setOpenExternalLinks(True)
        self.item_info_browser.setMinimumHeight(115)
        self.item_info_browser.setHtml(
            "<p style='color:#64748b;'>Select a layer above to see its methodology, "
            "classes/columns, and preview thumbnail.</p>"
        )
        self.open_source_btn = QPushButton("Open / Copy External Source Link", insp_box)
        self.open_source_btn.hide()
        self.open_source_btn.clicked.connect(self._on_open_external_asset)
        insp_lay.addWidget(self.thumb_label)
        insp_lay.addWidget(self.item_info_browser)
        insp_lay.addWidget(self.open_source_btn)
        lay.addWidget(insp_box, 1)

        self.tabs.addTab(tab, "Layers")

    # ==================================================================
    # Tab 2: CoRE Stack Inspector (Instant Raster Pixel & Polygon Tool)
    # ==================================================================

    def _build_tab_inspector(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        top_row = QHBoxLayout()
        self.inspector_btn = QPushButton("Activate CoRE Stack Inspector (Click Map)", tab)
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.toggled.connect(self._plugin.set_inspect_tool_active)
        self.visible_only_cb = QCheckBox("Visible layers only", tab)
        self.visible_only_cb.setChecked(True)
        top_row.addWidget(self.inspector_btn, 1)
        top_row.addWidget(self.visible_only_cb)
        lay.addLayout(top_row)

        # Feature highlight & native QGIS selection bar for clicked vector polygons/lines/points
        feat_row = QHBoxLayout()
        self.inspected_feature_combo = QComboBox(tab)
        self.inspected_feature_combo.addItem("(Click a vector polygon/feature on map)", None)
        self.inspected_feature_combo.currentIndexChanged.connect(self._on_inspected_feature_selected)
        self.select_in_qgis_btn = QPushButton("Select", tab)
        self.select_in_qgis_btn.setEnabled(False)
        self.select_in_qgis_btn.clicked.connect(self._on_select_inspected_in_qgis)
        self.zoom_feature_btn = QPushButton("Zoom", tab)
        self.zoom_feature_btn.setEnabled(False)
        self.zoom_feature_btn.clicked.connect(self._on_zoom_inspected_feature)
        self.trace_from_inspector_btn = QPushButton("Trace Flow", tab)
        self.trace_from_inspector_btn.setEnabled(False)
        self.trace_from_inspector_btn.clicked.connect(self._on_trace_from_inspector)
        feat_row.addWidget(self.inspected_feature_combo, 1)
        feat_row.addWidget(self.select_in_qgis_btn)
        feat_row.addWidget(self.zoom_feature_btn)
        feat_row.addWidget(self.trace_from_inspector_btn)
        lay.addLayout(feat_row)

        self.inspector_browser = QTextBrowser(tab)
        self.inspector_browser.setOpenExternalLinks(True)
        self.inspector_browser.setHtml(
            "<div style='padding:8px;color:#334155;'>"
            "<h3 style='margin:0 0 6px 0;color:#0f4c5c;'>CoRE Stack Inspector</h3>"
            "<p>Click <b>Activate CoRE Stack Inspector</b> above (or click the Inspector toolbar icon), "
            "then click anywhere on the QGIS map canvas.</p>"
            "<ul>"
            "<li><b>For Rasters (LULC, CLART, Terrain, Slope, Soil, Restoration):</b> reads the exact "
            "pixel value, decodes its ecological meaning &amp; structure suitability, and charts "
            "multi-year pixel changes when multiple years are loaded.</li>"
            "<li><b>For Vectors (Watersheds, Drought, Water Balance, Waterbodies, Aquifers, Villages, NREGA):</b> "
            "highlights the actual clicked polygon/feature on the map, decodes multi-year trends into "
            "charts, and summarizes socio-ecological stresses.</li>"
            "</ul></div>"
        )
        lay.addWidget(self.inspector_browser, 1)

        bottom_row = QHBoxLayout()
        self.load_here_btn = QPushButton("Load Core Watershed Layers Here", tab)
        self.load_here_btn.setEnabled(False)
        self.load_here_btn.clicked.connect(self._on_load_core_layers_here)
        self.sample_remote_btn = QPushButton("Sample Unloaded Layers Online", tab)
        self.sample_remote_btn.setEnabled(False)
        self.sample_remote_btn.clicked.connect(self._on_sample_remote_at_click)
        self.export_inspect_btn = QPushButton("Export HTML", tab)
        self.export_inspect_btn.setEnabled(False)
        self.export_inspect_btn.clicked.connect(self._on_export_inspector_html)
        bottom_row.addWidget(self.load_here_btn)
        bottom_row.addWidget(self.sample_remote_btn)
        bottom_row.addWidget(self.export_inspect_btn)
        lay.addLayout(bottom_row)

        self.tabs.addTab(tab, "Inspector")

    # ==================================================================
    # Tab 3: Analyze & Plan (Meaningful Watershed & QGIS Desktop Tools)
    # ==================================================================

    def _build_tab_analyze_and_plan(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        # 1. Watershed Stress & Opportunity Diagnostic
        stress_box = QGroupBox("1. Watershed Stress & Opportunity Diagnostic", tab)
        sl = QVBoxLayout(stress_box)
        self.run_stress_btn = QPushButton("Score All Micro-Watersheds in Active Block", stress_box)
        self.run_stress_btn.clicked.connect(self._on_run_watershed_stress)
        sl.addWidget(self.run_stress_btn)

        filter_row = QHBoxLayout()
        self.sel_critical_btn = QPushButton("Select High/Critical", stress_box)
        self.sel_gw_btn = QPushButton("GW Stress", stress_box)
        self.sel_drought_btn = QPushButton("Drought", stress_box)
        self.sel_wb_btn = QPushButton("Pond Rejuv.", stress_box)
        for btn, mode in (
            (self.sel_critical_btn, "critical"),
            (self.sel_gw_btn, "gw"),
            (self.sel_drought_btn, "drought"),
            (self.sel_wb_btn, "wb"),
        ):
            btn.setEnabled(False)
            btn.clicked.connect(lambda _checked=False, m=mode: self._on_select_stressed_mws(m))
            filter_row.addWidget(btn)
        sl.addLayout(filter_row)
        lay.addWidget(stress_box)

        # 2. Ridge-to-Valley Hydrological Network Tracer
        net_box = QGroupBox("2. Ridge-to-Valley Watershed Network Tracer", tab)
        nl = QHBoxLayout(net_box)
        self.trace_uid_input = QLineEdit(net_box)
        self.trace_uid_input.setPlaceholderText("MWS UID (or click/select an MWS on map)")
        self.trace_network_btn = QPushButton("Trace Upstream & Downstream", net_box)
        self.trace_network_btn.clicked.connect(self._on_trace_watershed_network)
        nl.addWidget(self.trace_uid_input, 1)
        nl.addWidget(self.trace_network_btn)
        lay.addWidget(net_box)

        # 3. Custom AOI / Polygon Landscape & CLART Breakdown
        aoi_box = QGroupBox("3. Custom Polygon / AOI Landscape Breakdown", tab)
        al = QVBoxLayout(aoi_box)
        arow = QHBoxLayout()
        self.aoi_layer_combo = QComboBox(aoi_box)
        self.aoi_refresh_btn = QPushButton("↻", aoi_box)
        self.aoi_refresh_btn.setMaximumWidth(28)
        self.aoi_refresh_btn.clicked.connect(self.refresh_aoi_layer_combo)
        self.aoi_selected_cb = QCheckBox("Selected only", aoi_box)
        arow.addWidget(self.aoi_layer_combo, 1)
        arow.addWidget(self.aoi_refresh_btn)
        arow.addWidget(self.aoi_selected_cb)
        self.run_aoi_btn = QPushButton("Compute Hectare & % Breakdown Across Loaded Layers", aoi_box)
        self.run_aoi_btn.clicked.connect(self._on_run_aoi_breakdown)
        al.addLayout(arow)
        al.addWidget(self.run_aoi_btn)
        lay.addWidget(aoi_box)

        # 4. NRM Site Suitability Mapper
        suit_box = QGroupBox("4. NRM Intervention Site Suitability Mapper", tab)
        sul = QHBoxLayout(suit_box)
        self.suit_preset_combo = QComboBox(suit_box)
        for pid, meta in NRM_SUITABILITY_PRESETS.items():
            self.suit_preset_combo.addItem(meta["title"], pid)
        self.run_suit_btn = QPushButton("Map Sites", suit_box)
        self.run_suit_btn.clicked.connect(self._on_run_nrm_suitability)
        sul.addWidget(self.suit_preset_combo, 1)
        sul.addWidget(self.run_suit_btn)
        lay.addWidget(suit_box)

        # 5. Native QGIS Desktop Actions (Temporal Controller & Print Map Layout)
        qgis_box = QGroupBox("5. QGIS Time-Series Animation & Map Composer", tab)
        ql = QHBoxLayout(qgis_box)
        self.temporal_btn = QPushButton("Enable Temporal Animation", qgis_box)
        self.temporal_btn.clicked.connect(self._on_enable_temporal)
        self.layout_btn = QPushButton("Create Print Map Layout", qgis_box)
        self.layout_btn.clicked.connect(self._on_create_print_layout)
        ql.addWidget(self.temporal_btn)
        ql.addWidget(self.layout_btn)
        lay.addWidget(qgis_box)

        # Results / Methodology Output Browser
        self.analysis_browser = QTextBrowser(tab)
        self.analysis_browser.setOpenExternalLinks(True)
        self.analysis_browser.setMinimumHeight(140)
        self.analysis_browser.setHtml(
            "<p style='color:#475569;'>Run any analytical tool above to generate diagnostic layers, "
            "select stressed watersheds directly on the QGIS canvas, trace ridge-to-valley catchments, "
            "break down any custom polygon AOI, or compose a print-ready Gram Sabha map.</p>"
        )
        lay.addWidget(self.analysis_browser, 1)

        # Pipeline lineage lookup (compact single row)
        dag_row = QHBoxLayout()
        self.dag_combo = QComboBox(tab)
        self.dag_combo.currentIndexChanged.connect(self._on_dag_changed)
        self.dag_node_combo = QComboBox(tab)
        self.dag_info_btn = QPushButton("Lineage", tab)
        self.dag_info_btn.clicked.connect(self._on_show_dag_lineage)
        dag_row.addWidget(QLabel("Methodology Lineage:", tab))
        dag_row.addWidget(self.dag_combo)
        dag_row.addWidget(self.dag_node_combo, 1)
        dag_row.addWidget(self.dag_info_btn)
        lay.addLayout(dag_row)

        self.tabs.addTab(tab, "Analyze & Plan")

    # ==================================================================
    # Tab 4: Settings & Data Governance
    # ==================================================================

    def _build_tab_settings(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(8)

        cfg_box = QGroupBox("CoRE Stack Open Data Catalog Endpoints (Zero Local Setup)", tab)
        cf = QFormLayout(cfg_box)
        self.primary_stac_input = QLineEdit(self._plugin.stac_client.primary_root_url, cfg_box)
        self.mirror_stac_input = QLineEdit(self._plugin.stac_client.mirror_root_url, cfg_box)
        save_btn = QPushButton("Save Data Catalog URLs", cfg_box)
        save_btn.clicked.connect(self._on_save_stac_urls)
        cf.addRow("Primary Catalog:", self.primary_stac_input)
        cf.addRow("Fallback Mirror:", self.mirror_stac_input)
        cf.addRow(save_btn)
        lay.addWidget(cfg_box)

        idx_box = QGroupBox("Catalog Index & Local Cache", tab)
        il = QVBoxLayout(idx_box)
        self.cache_info_label = QLabel(self._format_cache_info(), idx_box)
        self.cache_info_label.setWordWrap(True)
        refresh_idx_btn = QPushButton("Refresh Available Blocks from CoRE Stack", idx_box)
        refresh_idx_btn.clicked.connect(self._on_refresh_live_stac_index)
        clear_cache_btn = QPushButton("Clear Local Download Cache", idx_box)
        clear_cache_btn.clicked.connect(self._on_clear_cache)
        il.addWidget(self.cache_info_label)
        il.addWidget(refresh_idx_btn)
        il.addWidget(clear_cache_btn)
        lay.addWidget(idx_box)

        gov_box = QGroupBox("Attribution, Licensing & Community Governance", tab)
        gl = QVBoxLayout(gov_box)
        gov_text = QLabel(
            "CoRE Stack Explorer fetches open datasets directly from CoRE Stack's public catalog "
            "(powered by STAC under the hood — no local backend required).\n"
            "• Plugin software: GNU AGPL-3.0-or-later (Author: Amit Kumar, k.a.m.i.t@protonmail.com)\n"
            "• Secondary datasets: CC-BY-4.0 / CC-BY-SA-4.0\n"
            "• Primary community datasets belong to respective village Gram Sabhas; respect community consent.",
            gov_box,
        )
        gov_text.setWordWrap(True)
        gl.addWidget(gov_text)
        lay.addWidget(gov_box)
        lay.addStretch(1)

        self.tabs.addTab(tab, "Settings")

    # ==================================================================
    # Inspector Logic (Instant Local Raster/Vector + Remote Optional)
    # ==================================================================

    def sync_inspector_toggle(self, active: bool):
        if self.inspector_btn.isChecked() != active:
            self.inspector_btn.blockSignals(True)
            self.inspector_btn.setChecked(active)
            self.inspector_btn.blockSignals(False)

    def run_inspector_at(self, lat: float, lon: float):
        """Immediately inspect all loaded QGIS rasters & vectors at (lat, lon)."""
        self.tabs.setCurrentIndex(1)
        res = inspect_loaded_qgis_layers(
            self._plugin.iface,
            lat,
            lon,
            stac_index=self._plugin.stac_index,
            metadata_registry=self._plugin.metadata_registry,
            visible_only=self.visible_only_cb.isChecked(),
        )
        self._last_inspect_result = res
        self.inspector_browser.setHtml(render_inspector_html(res))
        self.export_inspect_btn.setEnabled(True)
        self.load_here_btn.setEnabled(res.get("enclosing_block") is not None)
        self.sample_remote_btn.setEnabled(res.get("enclosing_block") is not None)

        # Populate clickable vector feature selector & prefer highlighting the containing polygon geometry!
        self.inspected_feature_combo.blockSignals(True)
        self.inspected_feature_combo.clear()
        vhits = res.get("vector_hits") or []
        for vh in vhits:
            uid_part = f" [MWS {vh['mws_uid']}]" if vh.get("mws_uid") else ""
            self.inspected_feature_combo.addItem(
                f"{vh['layer_name']} ({vh['geometry_kind']}){uid_part}", vh
            )
        default_idx = next(
            (i for i, vh in enumerate(vhits) if vh.get("geometry_kind") == "Polygon"),
            0,
        )
        if vhits:
            self.inspected_feature_combo.setCurrentIndex(default_idx)
        self.inspected_feature_combo.blockSignals(False)

        has_vec = len(vhits) > 0
        self.select_in_qgis_btn.setEnabled(has_vec)
        self.zoom_feature_btn.setEnabled(has_vec)
        self.trace_from_inspector_btn.setEnabled(bool(res.get("mws_uid")))
        if res.get("mws_uid"):
            self.trace_uid_input.setText(str(res["mws_uid"]))

        if has_vec:
            chosen = vhits[default_idx]
            self._plugin.highlight_qgs_geometry(chosen["geometry"], chosen.get("layer_crs"))
        self.status_label.setText(
            f"Inspected {len(res['raster_hits'])} raster(s) & {len(vhits)} vector feature(s) at ({lat:.5f}, {lon:.5f})."
        )

    def _on_inspected_feature_selected(self):
        vh = self.inspected_feature_combo.currentData()
        if isinstance(vh, dict) and vh.get("geometry") is not None:
            self._plugin.highlight_qgs_geometry(vh["geometry"], vh.get("layer_crs"))
            if vh.get("mws_uid"):
                self.trace_uid_input.setText(str(vh["mws_uid"]))
                self.trace_from_inspector_btn.setEnabled(True)

    def _on_select_inspected_in_qgis(self):
        vh = self.inspected_feature_combo.currentData()
        if not isinstance(vh, dict) or vh.get("feature_id") is None:
            return
        lyr = QgsProject.instance().mapLayer(vh["layer_id"])
        if lyr is not None and hasattr(lyr, "selectByIds"):
            lyr.selectByIds([vh["feature_id"]])
            self.status_label.setText(f"Selected feature #{vh['feature_id']} in '{vh['layer_name']}'.")

    def _on_zoom_inspected_feature(self):
        vh = self.inspected_feature_combo.currentData()
        if isinstance(vh, dict) and vh.get("geometry") is not None:
            self._plugin.zoom_to_qgs_geometry(vh["geometry"], vh.get("layer_crs"))

    def _on_trace_from_inspector(self):
        if self._last_inspect_result and self._last_inspect_result.get("mws_uid"):
            self.trace_uid_input.setText(str(self._last_inspect_result["mws_uid"]))
            self.tabs.setCurrentIndex(2)
            self._on_trace_watershed_network()

    def _on_load_core_layers_here(self):
        blk = (self._last_inspect_result or {}).get("enclosing_block")
        if not blk:
            return
        self.select_block_record(blk)
        if blk.get("bbox"):
            self._plugin.focus_wgs84_bbox(tuple(blk["bbox"]))

        def _fetch_bundle():
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                metadata_registry=self._plugin.metadata_registry,
            )
            bundle = get_methodology_bundle("kyl_diagnostic")
            matched, _ = match_bundle_to_block_series(bundle, series)
            # Also include CLART for immediate raster pixel meaning
            clart_s = next((s for s in series if s.layer_key == "clart_raster"), None)
            if clart_s and clart_s not in matched:
                matched.insert(0, clart_s)
            return matched[:6]

        def _ok(matched):
            self._download_and_add_series(
                matched,
                year_sel="latest",
                clip_bbox=None,
                prefer_wms=False,
                group_label=f"{blk['block'].title()} — Core Landscape",
            )

        self._run_async(f"Loading core watershed layers for {blk['block'].title()}...", _fetch_bundle, _ok)

    def _on_sample_remote_at_click(self):
        if not self._last_inspect_result:
            return
        lat = self._last_inspect_result["lat"]
        lon = self._last_inspect_result["lon"]
        self._run_async(
            f"Sampling unloaded layers online at ({lat:.5f}, {lon:.5f})...",
            lambda: build_stac_place_dossier(
                self._plugin.stac_client,
                self._plugin.stac_index,
                self._plugin.metadata_registry,
                lat=lat,
                lon=lon,
            ),
            lambda dos: self.inspector_browser.setHtml(dossier_to_html(dos)),
        )

    def _on_export_inspector_html(self):
        if not self._last_inspect_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Site Inspection Report", "corestack_site_report.html", "HTML (*.html)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(render_inspector_html(self._last_inspect_result))
            self.status_label.setText(f"Saved inspection report to {path}")
        except OSError as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    # ==================================================================
    # Analyze & Plan Handlers
    # ==================================================================

    def _populate_analyze_ui(self):
        self.refresh_aoi_layer_combo()
        self.dag_combo.blockSignals(True)
        self.dag_combo.clear()
        for dag in self._plugin.metadata_registry.get("stacd_dags") or []:
            self.dag_combo.addItem(dag.get("name") or dag.get("id"), dag)
        self.dag_combo.blockSignals(False)
        if self.dag_combo.count() > 0:
            self._on_dag_changed()

    def refresh_aoi_layer_combo(self):
        self.aoi_layer_combo.clear()
        proj = QgsProject.instance()
        for lyr in (proj.mapLayers().values() if hasattr(proj, "mapLayers") else ()):
            if isinstance(lyr, QgsVectorLayer):
                gtype = lyr.geometryType() if hasattr(lyr, "geometryType") else QgsWkbTypes.PolygonGeometry
                if gtype == QgsWkbTypes.PolygonGeometry:
                    self.aoi_layer_combo.addItem(lyr.name(), lyr.id())

    def _on_run_watershed_stress(self):
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        if not blk:
            self.status_label.setText("Select a block in the Layers tab first.")
            return

        diagnostic_keys = (
            "change_in_well_depth_vector",
            "drought_frequency_vector",
            "cropping_intensity_vector",
            "stage_of_groundwater_extraction_vector",
            "surface_water_bodies_vector",
        )

        def _worker():
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}
            colls: Dict[str, Dict[str, Any]] = {}
            for lk in diagnostic_keys:
                if lk not in by_key:
                    continue
                item = self._plugin.stac_client.fetch_item(by_key[lk].latest_item().href)
                if item.is_direct_loadable and not item.is_raster:
                    p = self._plugin.stac_client.download_item_data(item)
                    colls[lk] = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            return evaluate_mws_stress_and_opportunities(colls)

        def _done(res):
            fc, summary = res
            lyr = create_categorized_memory_layer(
                f"Watershed Stress Diagnostic ({blk['block'].title()})",
                fc,
                category_field="priority_tier",
                category_colors={
                    "Critical": "#b91c1c",
                    "High": "#ea580c",
                    "Moderate": "#f59e0b",
                    "Stable": "#16a34a",
                },
                group_name="Watershed Diagnostics",
            )
            self._last_stress_layer_id = lyr.id()
            self._last_stress_summary = summary
            for btn in (self.sel_critical_btn, self.sel_gw_btn, self.sel_drought_btn, self.sel_wb_btn):
                btn.setEnabled(True)
            self.refresh_aoi_layer_combo()
            tc = summary["tier_counts"]
            st = summary["stress_totals"]
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Watershed Stress &amp; Opportunity Summary — {html_lib.escape(blk['block'].title())}</h3>"
                f"<p style='font-size:11px;margin:2px 0;'>Scored <b>{summary['total_mws']}</b> micro-watersheds:<br/>"
                f"<b>Critical:</b> {tc['Critical']} &middot; <b>High:</b> {tc['High']} &middot; "
                f"<b>Moderate:</b> {tc['Moderate']} &middot; <b>Stable:</b> {tc['Stable']}</p>"
                f"<ul style='font-size:11px;margin:4px 0 0 16px;padding:0;'>"
                f"<li><b>Groundwater Stress:</b> {st['gw_stress']} MWS</li>"
                f"<li><b>Recurring Drought Incidence:</b> {st['drought_stress']} MWS</li>"
                f"<li><b>Rainfed Single-Kharif Risk:</b> {st['irrigation_risk']} MWS</li>"
                f"<li><b>Waterbody Rejuvenation Priority:</b> {st['waterbody_rejuv_mws']} MWS</li></ul>"
                "<p style='font-size:11px;color:#475569;'>Use the filter buttons above to select matching watersheds directly on the QGIS map canvas.</p>"
            )
            self.status_label.setText(f"Added Watershed Stress Diagnostic layer ({summary['total_mws']} MWS).")

        self._run_async(f"Evaluating socio-ecological stresses across {blk['block'].title()}...", _worker, _done)

    def _on_select_stressed_mws(self, mode: str):
        if not self._last_stress_layer_id:
            return
        lyr = QgsProject.instance().mapLayer(self._last_stress_layer_id)
        if lyr is None or not hasattr(lyr, "selectByIds"):
            return
        ids = []
        for f in lyr.getFeatures():
            if mode == "critical" and f["priority_tier"] in ("Critical", "High"):
                ids.append(f.id())
            elif mode == "gw" and int(f["gw_stress"] or 0) > 0:
                ids.append(f.id())
            elif mode == "drought" and int(f["drought_stress"] or 0) > 0:
                ids.append(f.id())
            elif mode == "wb" and int(f["wb_rejuv_candidates"] or 0) > 0:
                ids.append(f.id())
        lyr.selectByIds(ids)
        self.status_label.setText(f"Selected {len(ids)} micro-watershed(s) matching '{mode}' on canvas.")

    def _on_trace_watershed_network(self):
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        seed = self.trace_uid_input.text().strip()
        if not seed:
            self.status_label.setText("Click a Micro-Watershed with Inspector or enter an MWS UID first.")
            return
        if not blk:
            self.status_label.setText("Select a block in the Layers tab first.")
            return

        def _worker():
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                metadata_registry=self._plugin.metadata_registry,
            )
            conn_ser = next((s for s in series if s.layer_key == "mws_connectivity_vector"), None)
            if conn_ser is None:
                raise ValueError(f"MWS Connectivity layer is not published yet for {blk['block']}.")
            item = self._plugin.stac_client.fetch_item(conn_ser.latest_item().href)
            p = self._plugin.stac_client.download_item_data(item)
            fc = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            return trace_mws_hydrological_network(fc.get("features") or [], [seed])

        def _done(traced):
            fc = traced["feature_collection"]
            create_categorized_memory_layer(
                f"Ridge-to-Valley Chain (MWS {seed})",
                fc,
                category_field="flow_role",
                category_colors={
                    "Upstream Catchment (Ridge)": "#2563eb",
                    "Selected Watershed": "#dc2626",
                    "Downstream Cascade (Valley)": "#0d9488",
                },
                group_name="Ridge-to-Valley Network",
            )
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Ridge-to-Valley Flow Network — MWS {html_lib.escape(seed)}</h3>"
                f"<p style='font-size:11px;'><b>Upstream Contributing Catchments (Ridge):</b> {len(traced['upstream_uids'])} MWS<br/>"
                f"<b>Downstream Receiving Cascade (Valley):</b> {len(traced['downstream_uids'])} MWS</p>"
                "<p style='font-size:11px;color:#334155;'>Treat upstream ridge catchments (blue) with soil/moisture conservation first "
                "to protect downstream storage structures (teal) from siltation and peak-runoff damage.</p>"
            )
            self.status_label.setText(
                f"Traced {len(traced['upstream_uids'])} upstream & {len(traced['downstream_uids'])} downstream MWS."
            )

        self._run_async(f"Tracing ridge-to-valley connectivity for MWS {seed}...", _worker, _done)

    def _on_run_aoi_breakdown(self):
        lid = self.aoi_layer_combo.currentData()
        if not lid:
            self.status_label.setText("Load or digitize a polygon layer in QGIS first, then click ↻.")
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if not isinstance(lyr, QgsVectorLayer):
            return
        try:
            summary = compute_polygon_aoi_breakdown_qgis(
                lyr, selected_only=self.aoi_selected_cb.isChecked()
            )
            self.analysis_browser.setHtml(render_aoi_breakdown_html(summary))
            self.status_label.setText(
                f"Computed landscape breakdown for '{summary['aoi_name']}' ({summary['area_ha']:,.1f} ha)."
            )
        except Exception as exc:
            self.status_label.setText(f"AOI Breakdown error: {exc}")

    def _on_run_nrm_suitability(self):
        preset_id = self.suit_preset_combo.currentData()
        bbox = self._plugin.canvas_wgs84_bbox()
        if self._active_block and self._active_block.get("bbox"):
            b = self._active_block["bbox"]
            rect = QgsRectangle(b[0], b[1], b[2], b[3])
        elif bbox:
            rect = QgsRectangle(bbox[0], bbox[1], bbox[2], bbox[3])
        else:
            self.status_label.setText("Zoom to a watershed or select a block first.")
            return
        try:
            _, info = run_nrm_suitability_layer_qgis(preset_id, rect)
            pm = info["preset"]
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(pm['title'])}</h3>"
                f"<p style='font-size:11px;'><b>Criteria:</b> {html_lib.escape(pm['criteria'])}<br/>"
                f"<b>Inputs Used:</b> {', '.join(html_lib.escape(n) for n in info['used_layers'])}<br/>"
                f"<b>High Priority Area:</b> {info['high_ha']:,.1f} ha &middot; "
                f"<b>Moderate Priority Area:</b> {info['moderate_ha']:,.1f} ha</p>"
            )
            self.status_label.setText(f"Added suitability layer '{pm['title']}' ({info['high_ha']:,.1f} ha high priority).")
        except Exception as exc:
            self.status_label.setText(f"Suitability error: {exc}")

    def _on_enable_temporal(self):
        info = configure_temporal_properties_on_loaded_layers(QgsProject.instance())
        if info["configured_count"] == 0:
            self.status_label.setText("Load multi-year rasters (select 'All Years' on LULC / Tree Canopy) first.")
            return
        self.analysis_browser.setHtml(
            f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>QGIS Temporal Animation Configured</h3>"
            f"<p style='font-size:11px;'>Configured <b>{info['configured_count']}</b> yearly layers "
            f"({info['min_year']}–{info['max_year']} agricultural years). Open <b>View → Panels → Temporal Controller</b> "
            "in QGIS and click Play to animate landscape change year-by-year.</p>"
        )
        self.status_label.setText(f"Configured QGIS Temporal Controller on {info['configured_count']} yearly layers.")

    def _on_create_print_layout(self):
        blk_title = self._active_block["block"].replace("_", " ").title() if self._active_block else "Landscape"
        subtitle = (
            f"{self._active_block['district'].replace('_', ' ').title()}, {self._active_block['state'].replace('_', ' ').title()}"
            if self._active_block
            else ""
        )
        summary_lines = [f"CoRE Stack Planning Map: {blk_title}"]
        if self._last_stress_summary:
            tc = self._last_stress_summary["tier_counts"]
            st = self._last_stress_summary["stress_totals"]
            summary_lines.extend(
                [
                    f"Micro-Watersheds: {self._last_stress_summary['total_mws']}",
                    f"Critical/High Stress: {tc['Critical'] + tc['High']}",
                    f"Groundwater Stress MWS: {st['gw_stress']}",
                    f"Drought-Prone MWS: {st['drought_stress']}",
                    f"Pond Rejuv. MWS: {st['waterbody_rejuv_mws']}",
                ]
            )
        elif self._last_inspect_result:
            summary_lines.extend(self._last_inspect_result.get("takeaways", {}).get("bullets", [])[:3])
        layout = create_watershed_print_layout(
            self._plugin.iface,
            title=f"CoRE Stack — {blk_title} Watershed Plan",
            subtitle=subtitle,
            summary_lines=summary_lines,
        )
        if layout is not None:
            self.status_label.setText(f"Created print-ready layout '{layout.name()}' in QGIS Layout Manager.")

    def _on_dag_changed(self):
        dag = self.dag_combo.currentData()
        self.dag_node_combo.clear()
        if isinstance(dag, dict):
            for algo in dag.get("algorithms") or []:
                self.dag_node_combo.addItem(algo.get("name") or algo.get("id"), algo.get("id"))

    def _on_show_dag_lineage(self):
        algo_id = self.dag_node_combo.currentData()
        if not algo_id:
            return
        lineage = resolve_stacd_lineage(self._plugin.metadata_registry.get("stacd_dags") or [], algo_id)
        if not lineage.get("found"):
            return
        algo = lineage["algorithm"]
        chain = " &rarr; ".join(html_lib.escape(a["id"]) for a in lineage["upstream_chain"])
        self.analysis_browser.setHtml(
            f"<h4 style='margin:0 0 4px 0;color:#115e59;'>Pipeline Lineage: {html_lib.escape(algo['name'])}</h4>"
            f"<p style='font-size:11px;'>{html_lib.escape(algo.get('description', ''))}<br/>"
            f"<b>Upstream Chain:</b> {chain}<br/>"
            f"<b>Inputs:</b> {', '.join(algo.get('inputs') or [])} &middot; "
            f"<b>Outputs:</b> {', '.join(algo.get('outputs') or [])}<br/>"
            f"<a href='{html_lib.escape(lineage['code_url'])}'>Inspect open-source methodology on GitHub</a></p>"
        )

    # ==================================================================
    # Layers Tab Population, Search & Download Handlers
    # ==================================================================

    def _populate_state_dropdown(self):
        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        states = sorted({b["state"] for b in self._plugin.stac_index.get("blocks") or []})
        for st in states:
            self.state_combo.addItem(st.replace("_", " ").title(), st)
        self.state_combo.blockSignals(False)
        if states:
            self._on_state_changed()

    def _on_state_changed(self):
        st = self.state_combo.currentData()
        self.district_combo.blockSignals(True)
        self.district_combo.clear()
        districts = sorted(
            {b["district"] for b in self._plugin.stac_index.get("blocks") or [] if b["state"] == st}
        )
        for dt in districts:
            self.district_combo.addItem(dt.replace("_", " ").title(), dt)
        self.district_combo.blockSignals(False)
        if districts:
            self._on_district_changed()

    def _on_district_changed(self):
        st = self.state_combo.currentData()
        dt = self.district_combo.currentData()
        self.block_combo.blockSignals(True)
        self.block_combo.clear()
        blocks = [
            b for b in self._plugin.stac_index.get("blocks") or []
            if b["state"] == st and b["district"] == dt
        ]
        for b in blocks:
            self.block_combo.addItem(
                f"{b['block'].replace('_', ' ').title()} ({b.get('item_count', 0)} layers)", b
            )
        self.block_combo.blockSignals(False)
        if blocks:
            self._on_block_changed()

    def _on_block_changed(self):
        blk = self.block_combo.currentData()
        if isinstance(blk, dict):
            self.load_block_collection(blk)

    def _populate_pan_india_dropdown(self):
        self.pan_india_combo.blockSignals(True)
        self.pan_india_combo.clear()
        for col in self._plugin.stac_index.get("pan_india_collections") or []:
            self.pan_india_combo.addItem(
                f"{col.get('title') or col.get('id')} ({col.get('item_count', 0)} layers)", col
            )
        self.pan_india_combo.blockSignals(False)

    def _on_catalog_mode_changed(self):
        if self.catalog_mode_combo.currentData() == "pan_india":
            self.tehsil_group.hide()
            self.pan_india_group.show()
            self._on_pan_india_changed()
        else:
            self.pan_india_group.hide()
            self.tehsil_group.show()
            self._on_block_changed()

    def select_block_record(self, block_rec: Dict[str, Any]):
        self.tabs.setCurrentIndex(0)
        self.catalog_mode_combo.setCurrentIndex(0)
        for i in range(self.state_combo.count()):
            if self.state_combo.itemData(i) == block_rec["state"]:
                self.state_combo.setCurrentIndex(i)
                break
        for i in range(self.district_combo.count()):
            if self.district_combo.itemData(i) == block_rec["district"]:
                self.district_combo.setCurrentIndex(i)
                break
        for i in range(self.block_combo.count()):
            data = self.block_combo.itemData(i)
            if isinstance(data, dict) and data.get("block") == block_rec["block"]:
                self.block_combo.setCurrentIndex(i)
                break
        self.load_block_collection(block_rec)

    def select_pan_india_collection(self, col_rec: Dict[str, Any]):
        self.tabs.setCurrentIndex(0)
        self.catalog_mode_combo.setCurrentIndex(1)
        for i in range(self.pan_india_combo.count()):
            data = self.pan_india_combo.itemData(i)
            if isinstance(data, dict) and data.get("id") == col_rec.get("id"):
                self.pan_india_combo.setCurrentIndex(i)
                break

    def load_block_collection(self, block_rec: Dict[str, Any]):
        self._active_block = block_rec

        def _fetch():
            return self._plugin.stac_client.fetch_block_collection(
                block_rec["collection_url"],
                state=block_rec["state"],
                district=block_rec["district"],
                block=block_rec["block"],
                metadata_registry=self._plugin.metadata_registry,
            )

        def _ok(res):
            _, series_list = res
            self._active_series = series_list
            self._populate_theme_and_year_filters(series_list)
            self._refresh_layer_list_widget()
            self.status_label.setText(
                f"{block_rec['block'].title()}: {len(series_list)} CoRE Stack layer families ready."
            )

        self._run_async(f"Loading layer list for {block_rec['block'].title()}...", _fetch, _ok)

    def _on_pan_india_changed(self):
        col = self.pan_india_combo.currentData()
        if not isinstance(col, dict):
            return
        self._active_block = None

        def _fetch():
            return self._plugin.stac_client.fetch_block_collection(
                col["collection_url"], metadata_registry=self._plugin.metadata_registry
            )

        def _ok(res):
            _, series_list = res
            self._active_series = series_list
            self._populate_theme_and_year_filters(series_list)
            self._refresh_layer_list_widget()

        self._run_async(f"Loading Pan-India theme '{col.get('title')}'...", _fetch, _ok)

    def _populate_theme_and_year_filters(self, series_list: List[StacLayerSeries]):
        themes = sorted({s.theme for s in series_list if s.theme})
        self.theme_filter_combo.blockSignals(True)
        self.theme_filter_combo.clear()
        self.theme_filter_combo.addItem("All Themes", "")
        for t in themes:
            self.theme_filter_combo.addItem(t, t)
        self.theme_filter_combo.blockSignals(False)

        years = sorted({y for s in series_list for y in s.sorted_years()}, reverse=True)
        self.year_combo.clear()
        self.year_combo.addItem("Latest Year", "latest")
        self.year_combo.addItem("All Years (Time-Series)", "all")
        for y in years:
            self.year_combo.addItem(y, y)

    def _refresh_layer_list_widget(self):
        self.layers_list.clear()
        theme_filt = self.theme_filter_combo.currentData() or ""
        text_filt = self.layer_filter_input.text().strip().lower()
        for ser in self._active_series:
            if theme_filt and ser.theme != theme_filt:
                continue
            if text_filt and text_filt not in ser.display_name.lower() and text_filt not in ser.layer_key.lower() and text_filt not in ser.theme.lower():
                continue
            yrs = ser.sorted_years()
            yr_badge = f" [{yrs[-1]}–{yrs[0]}]" if len(yrs) > 1 else (f" [{yrs[0]}]" if yrs else "")
            type_tag = "Raster" if ser.layer_type == "raster" else "Vector"
            item = QListWidgetItem(f"{ser.display_name}{yr_badge}  ({type_tag} · {ser.theme})")
            item.setFlags(item.flags() | ITEM_IS_USER_CHECKABLE)
            item.setCheckState(UNCHECKED)
            item.setData(USER_ROLE, ser)
            self.layers_list.addItem(item)

    def _on_omnibox_search(self):
        q = self.omnibox.text().strip()
        if not q:
            self.search_results_list.hide()
            return
        self.search_results_list.clear()
        code_hit = resolve_location_code(q, ref_lon_lat=self._plugin.canvas_wgs84_center())
        if code_hit is not None:
            li = QListWidgetItem(f"Inspect {code_hit.label}")
            li.setData(USER_ROLE, {"kind": "code", "hit": code_hit})
            self.search_results_list.addItem(li)
        scope = self.scope_combo.currentData() or "auto"
        hits = search_stac_index(
            q, self._plugin.stac_index, self._plugin.metadata_registry,
            view_bbox=self._plugin.canvas_wgs84_bbox(), scope=scope, limit=12,
        )
        for h in hits:
            li = QListWidgetItem(f"{h.title} — {h.subtitle.replace('STAC ', '')}")
            li.setData(USER_ROLE, {"kind": h.kind, "hit": h})
            self.search_results_list.addItem(li)
        self.search_results_list.setVisible(self.search_results_list.count() > 0)

    def _on_search_result_clicked(self, list_item: QListWidgetItem):
        data = list_item.data(USER_ROLE) or {}
        kind, hit = data.get("kind"), data.get("hit")
        if kind == "code" and hit is not None:
            self._plugin.focus_wgs84_bbox(hit.bbox)
            self._plugin.inspect_point_on_canvas(hit.lat, hit.lon)
        elif kind == "block" and hit is not None:
            if hit.bbox:
                self._plugin.focus_wgs84_bbox(hit.bbox)
            self.select_block_record(hit.payload)
        elif kind == "pan_india" and hit is not None:
            self.select_pan_india_collection(hit.payload)
        elif kind == "layer" and hit is not None:
            self.layer_filter_input.setText(hit.title)
        self.search_results_list.hide()

    def _on_bundle_selected(self):
        bundle = get_methodology_bundle(self.bundle_combo.currentData())
        if bundle and self._active_series:
            matched, _ = match_bundle_to_block_series(bundle, self._active_series)
            self.item_info_browser.setHtml(
                f"<h4 style='margin:0 0 3px 0;color:#0f4c5c;'>{html_lib.escape(bundle.title)}</h4>"
                f"<p style='font-size:11px;margin:0 0 4px 0;'>{html_lib.escape(bundle.rubric)}</p>"
                f"<p style='font-size:11px;margin:0;'><b>Ready ({len(matched)}/{len(bundle.layer_keys)}):</b> "
                f"{', '.join(html_lib.escape(s.display_name) for s in matched)}</p>"
            )

    def _on_load_bundle(self):
        bundle = get_methodology_bundle(self.bundle_combo.currentData())
        if not bundle or not self._active_series:
            return
        matched, _ = match_bundle_to_block_series(bundle, self._active_series)
        if not matched:
            self.status_label.setText(f"No layers from '{bundle.title}' available in this block yet.")
            return
        blk_title = self._active_block["block"].title() if self._active_block else "CoRE Stack"
        self._download_and_add_series(matched, "latest", None, False, f"{blk_title} — {bundle.title}")

    def _on_layer_highlighted(self, current: Optional[QListWidgetItem], _prev=None):
        if current is None:
            return
        ser: Optional[StacLayerSeries] = current.data(USER_ROLE)
        if ser is None:
            return
        yr_sel = self.year_combo.currentData() or "latest"
        ref = ser.items_by_year.get(yr_sel) if yr_sel not in ("latest", "all") else ser.latest_item()
        ref = ref or ser.latest_item()

        def _fetch():
            item = self._plugin.stac_client.fetch_item(ref.href)
            thumb = self._plugin.stac_client.download_thumbnail(item)
            return (item, thumb)

        def _ok(res):
            item, thumb_path = res
            self._active_item = item
            if thumb_path is not None and thumb_path.is_file():
                pix = QPixmap(str(thumb_path))
                if not pix.isNull():
                    self.thumb_label.setPixmap(pix.scaled(240, 92, KEEP_ASPECT_RATIO, SMOOTH_TRANSFORMATION))
                    self.thumb_label.show()
                else:
                    self.thumb_label.hide()
            else:
                self.thumb_label.hide()

            extra_html = ""
            if item.classification_classes:
                swatches = [
                    f"<span style='display:inline-block;margin:1px 4px;'>"
                    f"<span style='background:#{str(c.get('color_hint') or '888').lstrip('#')};border:1px solid #333;padding:0 5px;'>&nbsp;</span> "
                    f"{html_lib.escape(str(c.get('description') or c.get('name') or c.get('value')).replace('_', ' '))}</span>"
                    for c in item.classification_classes[:14]
                ]
                extra_html = f"<p style='font-size:11px;'><b>Classes:</b><br/>{''.join(swatches)}</p>"
            desc_html = html_lib.escape(item.description or "").replace("\n", "<br/>")
            self.item_info_browser.setHtml(
                f"<h4 style='margin:0 0 3px 0;color:#0f4c5c;'>{html_lib.escape(item.title)}</h4>"
                f"<p style='font-size:11px;margin:0 0 5px 0;'>{desc_html}</p>{extra_html}"
            )
            self.open_source_btn.setVisible(not item.is_direct_loadable and bool(item.gee_asset_href or item.drive_link_href))

        self._run_async(f"Loading methodology details for '{ser.display_name}'...", _fetch, _ok)

    def _on_open_external_asset(self):
        if self._active_item is None:
            return
        url = self._active_item.gee_asset_href or self._active_item.drive_link_href
        if not url:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(url)
        QDesktopServices.openUrl(QUrl(url))

    def _on_zoom_active_block(self):
        if self._active_block and self._active_block.get("bbox"):
            self._plugin.focus_wgs84_bbox(tuple(self._active_block["bbox"]))

    def _selected_series_from_list(self) -> List[StacLayerSeries]:
        checked = [
            self.layers_list.item(i).data(USER_ROLE)
            for i in range(self.layers_list.count())
            if self.layers_list.item(i).checkState() == CHECKED
        ]
        checked = [s for s in checked if s is not None]
        if checked:
            return checked
        return [li.data(USER_ROLE) for li in self.layers_list.selectedItems() if li.data(USER_ROLE) is not None]

    def _on_load_selected_layers(self):
        series_list = self._selected_series_from_list()
        if not series_list:
            self.status_label.setText("Check or select at least one layer to add.")
            return
        year_sel = self.year_combo.currentData() or "latest"
        clip_bbox = self._plugin.canvas_wgs84_bbox() if self.clip_canvas_cb.isChecked() else None
        prefer_wms = self.wms_preview_cb.isChecked()
        grp = (
            f"{self._active_block['block'].title()} ({self._active_block['district'].title()})"
            if self._active_block
            else "Pan-India"
        )
        self._download_and_add_series(series_list, year_sel, clip_bbox, prefer_wms, grp)

    def _download_and_add_series(
        self,
        series_list: List[StacLayerSeries],
        year_sel: str,
        clip_bbox: Optional[Tuple[float, float, float, float]],
        prefer_wms: bool,
        group_label: str,
    ):
        def _download_worker():
            prepared = []
            for ser in series_list:
                if year_sel == "all":
                    refs = [ser.items_by_year[y] for y in ser.sorted_years()] or [ser.latest_item()]
                elif year_sel != "latest" and year_sel in ser.items_by_year:
                    refs = [ser.items_by_year[year_sel]]
                else:
                    refs = [ser.latest_item()]
                for ref in refs:
                    item = self._plugin.stac_client.fetch_item(ref.href)
                    if not item.is_direct_loadable:
                        continue
                    data_path = None if (prefer_wms and item.is_raster) else self._plugin.stac_client.download_item_data(item, bbox=clip_bbox)
                    fb_style = (self._plugin.metadata_registry.get("layers") or {}).get(ser.layer_key, {}).get("style_file_url", "")
                    qml_path = self._plugin.stac_client.download_item_qml(item, fallback_style_url=fb_style)
                    prepared.append((ser, ref.year, item, data_path, qml_path))
            return prepared

        def _on_ready(prepared):
            added = 0
            for ser, yr, item, data_path, qml_path in prepared:
                if self._plugin.add_prepared_stac_layer(
                    item=item, data_path=data_path, qml_path=qml_path,
                    layer_key=ser.layer_key, theme=ser.theme,
                    group_label=group_label, year=yr, prefer_wms=prefer_wms,
                ):
                    added += 1
            self.cache_info_label.setText(self._format_cache_info())
            self.status_label.setText(f"Added {added} auto-styled CoRE Stack layer(s) to '{group_label}'.")

        self._run_async(f"Fetching {len(series_list)} layer(s) & official QGIS styles...", _download_worker, _on_ready)

    # ==================================================================
    # Settings Handlers
    # ==================================================================

    def _format_cache_info(self) -> str:
        c = self._plugin.stac_index.get("counts") or {}
        mb = self._plugin.stac_client.cache_size_bytes() / (1024.0 * 1024.0)
        return (
            f"Indexed Landscapes: {c.get('states', 0)} states, {c.get('districts', 0)} districts, "
            f"{c.get('blocks', 0)} blocks, {c.get('pan_india_collections', 0)} Pan-India themes.\n"
            f"Local cache: {self._plugin.stac_client.cache_dir} ({mb:.2f} MB)"
        )

    def _on_save_stac_urls(self):
        p = self.primary_stac_input.text().strip() or DEFAULT_STAC_ROOT_URL
        m = self.mirror_stac_input.text().strip() or MIRROR_STAC_ROOT_URL
        self._plugin.update_stac_urls(p, m)
        self.status_label.setText(f"Saved data catalog endpoints: {p}")

    def _on_refresh_live_stac_index(self):
        def _crawl():
            idx = self._plugin.stac_client.crawl_live_stac_index(max_workers=12)
            save_user_stac_catalog_index(idx, cache_dir=self._plugin.stac_client.cache_dir)
            return idx

        def _ok(idx):
            self._plugin.stac_index = idx
            self._populate_state_dropdown()
            self._populate_pan_india_dropdown()
            self.cache_info_label.setText(self._format_cache_info())
            self.status_label.setText(
                f"Refreshed catalog: {idx['counts']['blocks']} blocks across {idx['counts']['states']} states."
            )

        self._run_async("Refreshing CoRE Stack landscape catalog...", _crawl, _ok)

    def _on_clear_cache(self):
        removed = self._plugin.stac_client.clear_cache()
        self.cache_info_label.setText(self._format_cache_info())
        self.status_label.setText(f"Cleared {removed} cached file(s).")
