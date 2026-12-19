"""4-Tab CoRE Stack Explorer DockWidget: Layers | Inspector | Analyze & Plan | Settings & Downloads.

Ergonomic, scrollable, zero-duplicate-layer UI with:
  - Proper QScrollArea scrollbars & draggable QSplitter dividers on all tabs
  - Live [✓ On Map] and [● Cached] layer badges + Pre-Flight Download Manifests
  - Real determinate step-by-step progress & live Session Download & Cache Ledger
  - Quiet live STAC FastAPI + static auto-discovery of newly published blocks & layers
  - Active Landscape sync to map view + Interactive Indicator Explorer & Choropleth Switcher
  - Custom Multi-Layer Suitability Builder + DPR/Gram-Sabha HTML+CSV Landscape Report Export
"""

from __future__ import annotations

import csv
import html as html_lib
import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from qgis.core import QgsProject, QgsRasterLayer, QgsRectangle, QgsVectorLayer, QgsWkbTypes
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
    QSlider,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core import (
    DEFAULT_STAC_API_URL,
    DEFAULT_STAC_ROOT_URL,
    GUIDED_METHODOLOGY_BUNDLES,
    MIRROR_STAC_ROOT_URL,
    NRM_SUITABILITY_PRESETS,
    ParsedStacItem,
    StacLayerSeries,
    build_stac_place_dossier,
    dossier_to_html,
    evaluate_mws_stress_and_opportunities,
    extract_mws_uid,
    get_methodology_bundle,
    infer_corestack_layer_key,
    match_bundle_to_block_series,
    parse_coordinate,
    point_in_geometry,
    resolve_field_alias,
    resolve_location_code,
    resolve_stacd_lineage,
    save_user_stac_catalog_index,
    search_stac_index,
    trace_mws_hydrological_network,
)
from ..inspector import inspect_loaded_qgis_layers, render_inspector_html
from ..qgis_integrations import (
    apply_indicator_choropleth_qgis,
    build_fortnightly_wb_animation_layer_qgis,
    build_oriented_channel_layer_qgis,
    build_waterbodies_seasonal_animation_layer_qgis,
    compute_polygon_aoi_breakdown_qgis,
    configure_temporal_properties_on_loaded_layers,
    create_categorized_memory_layer,
    create_watershed_print_layout,
    explore_vector_indicator_qgis,
    find_best_loaded_dem_layer,
    find_best_loaded_drainage_layer,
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
    select_indicator_extremes_qgis,
)
from ..styling import apply_drainage_flow_arrows_style
from ..qt_compat import (
    CHECKED,
    EXTENDED_SELECTION,
    HORIZONTAL,
    ITEM_IS_USER_CHECKABLE,
    KEEP_ASPECT_RATIO,
    SCROLLBAR_ALWAYS_OFF,
    SCROLLBAR_AS_NEEDED,
    SMOOTH_TRANSFORMATION,
    UNCHECKED,
    USER_ROLE,
    VERTICAL,
)


_LOG = logging.getLogger(__name__)


class _BackgroundWorker(QThread):
    """Generic background QThread with determinate step progress safely emitted to the main thread."""

    finishedOk = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)

    def __init__(self, fn: Callable[..., Any], parent=None, *, takes_progress: bool = False):
        super().__init__(parent)
        self._fn = fn
        self._takes_progress = takes_progress

    def run(self):
        try:
            if self._takes_progress:
                res = self._fn(lambda step, total, msg: self.progress.emit(int(step), int(total), str(msg)))
            else:
                res = self._fn()
            self.finishedOk.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


def _compact_combo(cb: QComboBox) -> QComboBox:
    """Prevent long dropdown item strings from forcing scroll areas wider than the dock."""
    cb.setMinimumWidth(0)
    if hasattr(cb, "setMinimumContentsLength"):
        cb.setMinimumContentsLength(10)
    if hasattr(cb, "setSizeAdjustPolicy"):
        pol_enum = getattr(QComboBox, "SizeAdjustPolicy", QComboBox)
        pol = getattr(pol_enum, "AdjustToMinimumContentsLengthWithIcon", None)
        if pol is not None:
            cb.setSizeAdjustPolicy(pol)
    return cb


def _wrap_scroll(inner: QWidget, parent: QWidget) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    if hasattr(scroll, "setVerticalScrollBarPolicy"):
        scroll.setVerticalScrollBarPolicy(SCROLLBAR_AS_NEEDED)
    if hasattr(scroll, "setHorizontalScrollBarPolicy"):
        scroll.setHorizontalScrollBarPolicy(SCROLLBAR_ALWAYS_OFF)
    scroll.setWidget(inner)
    return scroll


def _fmt_mb(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 KB"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.0f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.1f} MB"


class CoreStackDockWidget(QDockWidget):
    """CoRE Stack Explorer Dock with 4 scrollable, transparent, practitioner-focused tabs."""

    def __init__(self, plugin, parent=None):
        super().__init__("CoRE Stack Explorer", parent)
        self._plugin = plugin
        self.setObjectName("CoreStackExplorerDock")
        self._workers: List[_BackgroundWorker] = []
        self._did_initial_live_sync = False

        self._active_block: Optional[Dict[str, Any]] = None
        self._active_series: List[StacLayerSeries] = []
        self._active_item: Optional[ParsedStacItem] = None
        self._last_inspect_result: Optional[Dict[str, Any]] = None
        self._last_stress_layer_id: Optional[str] = None
        self._last_stress_summary: Optional[Dict[str, Any]] = None
        self._last_aoi_summary: Optional[Dict[str, Any]] = None
        self._last_indicator_info: Optional[Dict[str, Any]] = None

        root = QWidget(self)
        root.setMinimumWidth(340)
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

        footer = QHBoxLayout()
        cnt = self._plugin.stac_index.get("counts") or {}
        self.status_label = QLabel(
            f"Ready — {cnt.get('blocks', 0)} blocks across {cnt.get('states', 0)} states",
            root,
        )
        self.status_label.setWordWrap(True)
        self.downloads_pill_btn = QPushButton("Downloads (0)", root)
        self.downloads_pill_btn.setMaximumWidth(118)
        self.downloads_pill_btn.clicked.connect(self._open_downloads_ledger)
        footer.addWidget(self.status_label, 1)
        footer.addWidget(self.downloads_pill_btn)
        main_layout.addLayout(footer)

        self.setWidget(root)
        self._populate_state_dropdown()
        self._populate_pan_india_dropdown()
        self._populate_analyze_ui()
        self._update_active_block_banner()
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is not None:
            anim.set_frame_callback(self._on_animation_frame_updated)

    def showEvent(self, event):
        try:
            super().showEvent(event)
        except Exception as exc:
            _LOG.debug("Dock showEvent base call warning: %s", exc)
        if not self._did_initial_live_sync:
            self._did_initial_live_sync = True
            self._sync_live_catalog_silently()

    def _run_async(
        self,
        status_msg: str,
        fn: Callable[..., Any],
        on_ok: Callable[[Any], None],
        *,
        takes_progress: bool = False,
        silent: bool = False,
    ):
        if not silent:
            self.status_label.setText(status_msg)
            self.progress_bar.setRange(0, 0)
            self.progress_bar.show()
        worker = _BackgroundWorker(fn, self, takes_progress=takes_progress)

        def _prog(step: int, total: int, msg: str):
            if total > 0:
                self.progress_bar.setRange(0, total)
                self.progress_bar.setValue(min(step, total))
            if msg:
                self.status_label.setText(msg)

        def _done(res):
            if not silent:
                self.progress_bar.hide()
            if worker in self._workers:
                self._workers.remove(worker)
            self._refresh_downloads_ledger_ui()
            on_ok(res)

        def _err(msg):
            if not silent:
                self.progress_bar.hide()
                self.status_label.setText(f"Error: {msg}")
            if worker in self._workers:
                self._workers.remove(worker)

        worker.progress.connect(_prog)
        worker.finishedOk.connect(_done)
        worker.failed.connect(_err)
        self._workers.append(worker)
        worker.start()

    def _active_scope_id(self) -> str:
        if self._active_block:
            return f"{self._active_block['state']}/{self._active_block['district']}/{self._active_block['block']}"
        col = self.pan_india_combo.currentData() if hasattr(self, "pan_india_combo") else None
        if isinstance(col, dict) and col.get("id"):
            return f"pan_india/{col['id']}"
        return "corestack"

    # ==================================================================
    # Tab 1: Layers (Scrollable Browser + Draggable Splitter + Transparency)
    # ==================================================================

    def _build_tab_layers(self):
        splitter = QSplitter(VERTICAL, self.tabs)

        top_inner = QWidget(splitter)
        lay = QVBoxLayout(top_inner)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)

        search_row = QHBoxLayout()
        self.omnibox = QLineEdit(top_inner)
        self.omnibox.setPlaceholderText("Jump to a block/tehsil, theme, or coordinates...")
        self.omnibox.returnPressed.connect(self._on_omnibox_search)
        self.scope_combo = QComboBox(top_inner)
        self.scope_combo.addItem("All India", "auto")
        self.scope_combo.addItem("In Map View", "view")
        self.search_btn = QPushButton("Find", top_inner)
        self.search_btn.clicked.connect(self._on_omnibox_search)
        search_row.addWidget(self.omnibox, 1)
        search_row.addWidget(self.scope_combo)
        search_row.addWidget(self.search_btn)
        lay.addLayout(search_row)

        self.search_results_list = QListWidget(top_inner)
        self.search_results_list.setMaximumHeight(110)
        self.search_results_list.hide()
        self.search_results_list.itemClicked.connect(self._on_search_result_clicked)
        lay.addWidget(self.search_results_list)

        mode_row = QHBoxLayout()
        self.catalog_mode_combo = QComboBox(top_inner)
        self.catalog_mode_combo.addItem("Block / Tehsil Landscapes", "tehsil")
        self.catalog_mode_combo.addItem("Pan-India Thematic Layers", "pan_india")
        self.catalog_mode_combo.currentIndexChanged.connect(self._on_catalog_mode_changed)
        self.sync_map_block_btn = QPushButton("Sync to Map View", top_inner)
        self.sync_map_block_btn.setToolTip("Automatically select the CoRE Stack block at the current QGIS map center")
        self.sync_map_block_btn.clicked.connect(self._on_sync_block_to_map)
        mode_row.addWidget(QLabel("Scope:", top_inner))
        mode_row.addWidget(self.catalog_mode_combo, 1)
        mode_row.addWidget(self.sync_map_block_btn)
        lay.addLayout(mode_row)

        self.tehsil_group = QGroupBox("Select Landscape (State → District → Block)", top_inner)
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

        self.pan_india_group = QGroupBox("Pan-India Theme", top_inner)
        pf = QFormLayout(self.pan_india_group)
        self.pan_india_combo = QComboBox(self.pan_india_group)
        self.pan_india_combo.currentIndexChanged.connect(self._on_pan_india_changed)
        pf.addRow("Theme:", self.pan_india_combo)
        self.pan_india_group.hide()
        lay.addWidget(self.pan_india_group)

        bundle_row = QHBoxLayout()
        self.bundle_combo = QComboBox(top_inner)
        for b in GUIDED_METHODOLOGY_BUNDLES:
            self.bundle_combo.addItem(b.title, b.id)
        self.bundle_combo.currentIndexChanged.connect(self._on_bundle_selected)
        self.load_bundle_btn = QPushButton("Load Bundle", top_inner)
        self.load_bundle_btn.clicked.connect(self._on_load_bundle)
        bundle_row.addWidget(self.bundle_combo, 1)
        bundle_row.addWidget(self.load_bundle_btn)
        lay.addLayout(bundle_row)

        filt_row = QHBoxLayout()
        self.theme_filter_combo = QComboBox(top_inner)
        self.theme_filter_combo.addItem("All Themes", "")
        self.theme_filter_combo.currentIndexChanged.connect(self._refresh_layer_list_widget)
        self.layer_filter_input = QLineEdit(top_inner)
        self.layer_filter_input.setPlaceholderText("Filter layers...")
        self.layer_filter_input.textChanged.connect(self._refresh_layer_list_widget)
        self.year_combo = QComboBox(top_inner)
        self.year_combo.addItem("Latest Year", "latest")
        self.year_combo.addItem("All Years", "all")
        self.refresh_block_btn = QPushButton("↻", top_inner)
        self.refresh_block_btn.setMaximumWidth(28)
        self.refresh_block_btn.setToolTip("Check CoRE Stack live for newly published layers in this block")
        self.refresh_block_btn.clicked.connect(self._on_force_refresh_active_collection)
        filt_row.addWidget(self.theme_filter_combo)
        filt_row.addWidget(self.layer_filter_input, 1)
        filt_row.addWidget(self.year_combo)
        filt_row.addWidget(self.refresh_block_btn)
        lay.addLayout(filt_row)

        self.layers_list = QListWidget(top_inner)
        self.layers_list.setSelectionMode(EXTENDED_SELECTION)
        self.layers_list.setMinimumHeight(175)
        self.layers_list.currentItemChanged.connect(self._on_layer_highlighted)
        lay.addWidget(self.layers_list, 1)

        opts_row = QHBoxLayout()
        self.clip_canvas_cb = QCheckBox("Clip vectors to view", top_inner)
        self.wms_preview_cb = QCheckBox("Fast WMS (rasters)", top_inner)
        self.force_reload_cb = QCheckBox("Force reload", top_inner)
        self.force_reload_cb.setToolTip("Unchecked = automatically reuse layers already loaded in QGIS (zero duplicates)")
        opts_row.addWidget(self.clip_canvas_cb)
        opts_row.addWidget(self.wms_preview_cb)
        opts_row.addWidget(self.force_reload_cb)
        lay.addLayout(opts_row)

        btn_row = QHBoxLayout()
        self.load_selected_btn = QPushButton("Add Selected Layers to Map (Auto-Styled)", top_inner)
        self.load_selected_btn.clicked.connect(self._on_load_selected_layers)
        self.zoom_block_btn = QPushButton("Zoom to Block", top_inner)
        self.zoom_block_btn.clicked.connect(self._on_zoom_active_block)
        btn_row.addWidget(self.load_selected_btn, 1)
        btn_row.addWidget(self.zoom_block_btn)
        lay.addLayout(btn_row)

        top_scroll = _wrap_scroll(top_inner, splitter)

        # Bottom pane of splitter: Layer Methodology, Legend & Bundle Download Manifest
        insp_box = QGroupBox("Layer Methodology, Legend && Download Manifest", splitter)
        insp_lay = QVBoxLayout(insp_box)
        insp_lay.setContentsMargins(6, 6, 6, 6)
        self.thumb_label = QLabel(insp_box)
        self.thumb_label.setMaximumHeight(96)
        self.thumb_label.hide()
        self.item_info_browser = QTextBrowser(insp_box)
        self.item_info_browser.setOpenExternalLinks(True)
        self.item_info_browser.setMinimumHeight(130)
        self.item_info_browser.setHtml(
            "<p style='color:#64748b;'>Select any layer above to preview its methodology, classes/columns, "
            "and cache status — or select a Guided Bundle to see the exact list of layers it will load or reuse.</p>"
        )
        self.open_source_btn = QPushButton("Open / Copy External Source Link", insp_box)
        self.open_source_btn.hide()
        self.open_source_btn.clicked.connect(self._on_open_external_asset)
        insp_lay.addWidget(self.thumb_label)
        insp_lay.addWidget(self.item_info_browser, 1)
        insp_lay.addWidget(self.open_source_btn)

        splitter.addWidget(top_scroll)
        splitter.addWidget(insp_box)
        if hasattr(splitter, "setStretchFactor"):
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)

        self.tabs.addTab(splitter, "Layers")

    # ==================================================================
    # Tab 2: CoRE Stack Inspector (Instant Raster Pixel & Polygon Tool)
    # ==================================================================

    def _build_tab_inspector(self):
        inner = QWidget(self.tabs)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)

        top_row = QHBoxLayout()
        self.inspector_btn = QPushButton("Activate CoRE Stack Inspector (Click Map)", inner)
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.toggled.connect(self._plugin.set_inspect_tool_active)
        self.visible_only_cb = QCheckBox("Visible layers only", inner)
        self.visible_only_cb.setChecked(True)
        top_row.addWidget(self.inspector_btn, 1)
        top_row.addWidget(self.visible_only_cb)
        lay.addLayout(top_row)

        self.inspected_feature_combo = QComboBox(inner)
        self.inspected_feature_combo.setMinimumWidth(0)
        self.inspected_feature_combo.addItem("(Click a vector polygon/feature on map)", None)
        self.inspected_feature_combo.currentIndexChanged.connect(self._on_inspected_feature_selected)
        lay.addWidget(self.inspected_feature_combo)

        feat_row = QHBoxLayout()
        self.select_in_qgis_btn = QPushButton("Select", inner)
        self.select_in_qgis_btn.setToolTip("Select the clicked feature in QGIS")
        self.select_in_qgis_btn.setEnabled(False)
        self.select_in_qgis_btn.clicked.connect(self._on_select_inspected_in_qgis)
        self.zoom_feature_btn = QPushButton("Zoom", inner)
        self.zoom_feature_btn.setToolTip("Zoom canvas to the clicked feature")
        self.zoom_feature_btn.setEnabled(False)
        self.zoom_feature_btn.clicked.connect(self._on_zoom_inspected_feature)
        self.trace_from_inspector_btn = QPushButton("Raindrop Flow", inner)
        self.trace_from_inspector_btn.setToolTip(
            "Trace how water flows from this clicked point (overland hillslope -> stream -> river outlet + upstream tributaries)"
        )
        self.trace_from_inspector_btn.setEnabled(False)
        self.trace_from_inspector_btn.clicked.connect(self._on_trace_from_inspector)
        self.mws_io_from_inspector_btn = QPushButton("MWS In/Out", inner)
        self.mws_io_from_inspector_btn.setToolTip(
            "Show how water enters this Micro-Watershed (upstream inflows & entry gates) and where it exits (outflow & downstream cascade)"
        )
        self.mws_io_from_inspector_btn.setEnabled(False)
        self.mws_io_from_inspector_btn.clicked.connect(self._on_mws_io_from_inspector)
        feat_row.addWidget(self.select_in_qgis_btn)
        feat_row.addWidget(self.zoom_feature_btn)
        feat_row.addWidget(self.trace_from_inspector_btn)
        feat_row.addWidget(self.mws_io_from_inspector_btn)
        lay.addLayout(feat_row)

        self.inspector_browser = QTextBrowser(inner)
        self.inspector_browser.setOpenExternalLinks(True)
        self.inspector_browser.setMinimumHeight(340)
        self.inspector_browser.setHtml(
            "<div style='padding:8px;color:#334155;'>"
            "<h3 style='margin:0 0 6px 0;color:#0f4c5c;'>CoRE Stack Inspector</h3>"
            "<p>Click <b>Activate CoRE Stack Inspector</b> above (or click the Inspector magnifying-lens toolbar icon), "
            "then click anywhere on the QGIS map canvas.</p>"
            "<ul>"
            "<li><b>Rasters (LULC, CLART, Terrain, Slope, Soil, Restoration, &amp; any new STAC raster):</b> reads the exact "
            "pixel value, decodes ecological meaning &amp; structure suitability, shows 3×3 neighborhood context, and charts "
            "multi-year pixel changes.</li>"
            "<li><b>Vectors (Water Balance, Drought, Cropping, Waterbodies, Antyodaya, Villages, Drainage, NREGA, &amp; any new STAC vector):</b> "
            "highlights the actual clicked polygon/feature on the map, decodes JSON water budgets &amp; trends into "
            "charts, and summarizes socio-ecological stresses.</li>"
            "</ul></div>"
        )
        lay.addWidget(self.inspector_browser, 1)

        bottom_row = QHBoxLayout()
        self.load_here_btn = QPushButton("Load Core Layers Here", inner)
        self.load_here_btn.setToolTip("Loads KYL + CLART layers for the clicked block (skips layers already on map)")
        self.load_here_btn.setEnabled(False)
        self.load_here_btn.clicked.connect(self._on_load_core_layers_here)
        self.sample_remote_btn = QPushButton("Sample Online", inner)
        self.sample_remote_btn.setEnabled(False)
        self.sample_remote_btn.clicked.connect(self._on_sample_remote_at_click)
        self.export_inspect_btn = QPushButton("Export HTML", inner)
        self.export_inspect_btn.setEnabled(False)
        self.export_inspect_btn.clicked.connect(self._on_export_inspector_html)
        bottom_row.addWidget(self.load_here_btn)
        bottom_row.addWidget(self.sample_remote_btn)
        bottom_row.addWidget(self.export_inspect_btn)
        lay.addLayout(bottom_row)

        self.tabs.addTab(_wrap_scroll(inner, self.tabs), "Inspector")

    # ==================================================================
    # Tab 3: Analyze & Plan (Scrollable Cards + Draggable Result Splitter)
    # ==================================================================

    def _build_tab_analyze_and_plan(self):
        splitter = QSplitter(VERTICAL, self.tabs)

        top_inner = QWidget(splitter)
        lay = QVBoxLayout(top_inner)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)

        # Active Landscape Banner (so user always knows which block analytics target!)
        blk_bar = QHBoxLayout()
        self.active_block_banner = QLabel("<b>Active Block:</b> (select in Layers or Sync to Map)", top_inner)
        self.active_block_banner.setWordWrap(True)
        self.analyze_sync_btn = QPushButton("Sync to Map", top_inner)
        self.analyze_sync_btn.setMaximumWidth(95)
        self.analyze_sync_btn.clicked.connect(self._on_sync_block_to_map)
        blk_bar.addWidget(self.active_block_banner, 1)
        blk_bar.addWidget(self.analyze_sync_btn)
        lay.addLayout(blk_bar)

        # 1. Watershed Stress & Opportunity Diagnostic
        stress_box = QGroupBox("1. Watershed Stress && Opportunity Diagnostic", top_inner)
        sl = QVBoxLayout(stress_box)
        self.stress_manifest_label = QLabel(
            "Uses: Well Depth, Drought, Cropping, SOGE & Waterbodies (reuses cached).",
            stress_box,
        )
        self.stress_manifest_label.setWordWrap(True)
        self.stress_manifest_label.setMinimumWidth(0)
        self.add_diag_inputs_cb = QCheckBox("Also add fetched input layers to QGIS Layer Tree", stress_box)
        self.run_stress_btn = QPushButton("Score All Micro-Watersheds in Active Block", stress_box)
        self.run_stress_btn.clicked.connect(self._on_run_watershed_stress)
        sl.addWidget(self.stress_manifest_label)
        sl.addWidget(self.add_diag_inputs_cb)
        sl.addWidget(self.run_stress_btn)

        filter_row = QHBoxLayout()
        self.sel_critical_btn = QPushButton("High/Crit", stress_box)
        self.sel_critical_btn.setToolTip("Select all High & Critical priority micro-watersheds on the map")
        self.sel_gw_btn = QPushButton("GW Stress", stress_box)
        self.sel_gw_btn.setToolTip("Select groundwater-declining micro-watersheds on the map")
        self.sel_drought_btn = QPushButton("Drought", stress_box)
        self.sel_drought_btn.setToolTip("Select recurrent drought micro-watersheds on the map")
        self.sel_wb_btn = QPushButton("Ponds", stress_box)
        self.sel_wb_btn.setToolTip("Select micro-watersheds with dry/seasonal waterbody rejuvenation opportunities")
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

        # 2. Live Water Flow, MWS In/Out & Time-Series Animator
        net_box = QGroupBox("2. Live Water Flow, MWS In/Out && Time-Series Animator", top_inner)
        nl_v = QVBoxLayout(net_box)
        nl = QHBoxLayout()
        self.trace_uid_input = QLineEdit(net_box)
        self.trace_uid_input.setPlaceholderText("Click map with Inspector — or enter 'lat, lon' or MWS UID")
        self.trace_network_btn = QPushButton("Raindrop", net_box)
        self.trace_network_btn.setToolTip(
            "Drop a raindrop at clicked/entered lat,lon (overland DEM + stream network + tributaries)"
        )
        self.trace_network_btn.clicked.connect(self._on_trace_water_flow)
        self.mws_network_btn = QPushButton("MWS In/Out", net_box)
        self.mws_network_btn.setToolTip(
            "Show how water enters the clicked Micro-Watershed (upstream inflows & entry gates), moves inside it, and exits downstream"
        )
        self.mws_network_btn.clicked.connect(self._on_run_mws_inflow_outflow)
        nl.addWidget(self.trace_uid_input, 1)
        nl.addWidget(self.trace_network_btn)
        nl.addWidget(self.mws_network_btn)
        nl_v.addLayout(nl)

        flow_btns = QHBoxLayout()
        self.stream_arrows_btn = QPushButton("Streams+Rivers+Canals", net_box)
        self.stream_arrows_btn.setToolTip(
            "Load & orient Drainage Lines, Rivers, and Canals downhill with live animated directional flow arrows"
        )
        self.stream_arrows_btn.clicked.connect(self._on_style_stream_flow_arrows)
        self.terrain_flow_btn = QPushButton("Terrain Flow (DEM)", net_box)
        self.terrain_flow_btn.setToolTip(
            "Simulate D8 hillslope flow arrows, valley runoff corridors & ponding sinks from any loaded or CoRE Stack DEM"
        )
        self.terrain_flow_btn.clicked.connect(self._on_simulate_terrain_flow)
        flow_btns.addWidget(self.stream_arrows_btn)
        flow_btns.addWidget(self.terrain_flow_btn)
        nl_v.addLayout(flow_btns)

        anim_mode_row = QHBoxLayout()
        self.anim_mode_combo = _compact_combo(QComboBox(net_box))
        self.anim_mode_combo.addItem("Flowing Streams, Rivers & Canals Only", "flow_only")
        self.anim_mode_combo.addItem("14-Day Water Balance: Runoff (mm)", "wb:RunOff")
        self.anim_mode_combo.addItem("14-Day Water Balance: Rainfall (mm)", "wb:Precipitation")
        self.anim_mode_combo.addItem("14-Day Water Balance: GW Recharge/Draft (DeltaG)", "wb:DeltaG")
        self.anim_mode_combo.addItem("14-Day Water Balance: GW Storage (G)", "wb:G")
        self.anim_mode_combo.addItem("Waterbodies Fill & Dry (Kharif → Rabi → Zaid)", "swb:seasonal")
        self.load_anim_btn = QPushButton("Load Cycle", net_box)
        self.load_anim_btn.setMaximumWidth(86)
        self.load_anim_btn.setToolTip("Prepare and animate the selected 14-day water balance or waterbody seasonal cycle")
        self.load_anim_btn.clicked.connect(self._on_load_animation_cycle)
        anim_mode_row.addWidget(self.anim_mode_combo, 1)
        anim_mode_row.addWidget(self.load_anim_btn)
        nl_v.addLayout(anim_mode_row)

        transport_row = QHBoxLayout()
        self.anim_play_btn = QPushButton("▶ Play", net_box)
        self.anim_play_btn.setMaximumWidth(66)
        self.anim_play_btn.setToolTip("Play or pause live water flow & time-series animation on the map canvas")
        self.anim_play_btn.clicked.connect(self._on_toggle_animation_play)
        self.anim_prev_btn = QPushButton("◀", net_box)
        self.anim_prev_btn.setMaximumWidth(26)
        self.anim_prev_btn.setToolTip("Previous time-series frame / pulse step")
        self.anim_prev_btn.clicked.connect(lambda: self._on_step_animation(-1))
        self.anim_slider = QSlider(HORIZONTAL, net_box)
        self.anim_slider.setRange(0, 0)
        self.anim_slider.setEnabled(False)
        self.anim_slider.valueChanged.connect(self._on_animation_slider_moved)
        self.anim_next_btn = QPushButton("▶", net_box)
        self.anim_next_btn.setMaximumWidth(26)
        self.anim_next_btn.setToolTip("Next time-series frame / pulse step")
        self.anim_next_btn.clicked.connect(lambda: self._on_step_animation(1))
        self.anim_speed_combo = QComboBox(net_box)
        self.anim_speed_combo.setMaximumWidth(54)
        for lbl, mult in (("0.5×", 0.5), ("1×", 1.0), ("2×", 2.0), ("4×", 4.0)):
            self.anim_speed_combo.addItem(lbl, mult)
        self.anim_speed_combo.setCurrentIndex(1)
        self.anim_speed_combo.currentIndexChanged.connect(self._on_animation_speed_changed)
        transport_row.addWidget(self.anim_play_btn)
        transport_row.addWidget(self.anim_prev_btn)
        transport_row.addWidget(self.anim_slider, 1)
        transport_row.addWidget(self.anim_next_btn)
        transport_row.addWidget(self.anim_speed_combo)
        nl_v.addLayout(transport_row)

        self.anim_hud_label = QLabel(
            "Click <b>▶ Play</b> to animate streams/rivers/canals, or pick a 14-day / Waterbody cycle &amp; click <b>Load Cycle</b>.",
            net_box,
        )
        self.anim_hud_label.setWordWrap(True)
        self.anim_hud_label.setMinimumWidth(0)
        self.anim_hud_label.setStyleSheet(
            "background:#f0f9ff;border:1px solid #bae6fd;border-radius:4px;padding:4px 6px;font-size:11px;color:#0c4a6e;"
        )
        nl_v.addWidget(self.anim_hud_label)
        lay.addWidget(net_box)

        # 3. Interactive Layer & Indicator Explorer (Unlock ANY layer — including brand-new STAC layers!)
        ind_box = QGroupBox("3. Indicator Explorer && 1-Click Choropleth", top_inner)
        il = QVBoxLayout(ind_box)
        ind_row1 = QHBoxLayout()
        self.ind_layer_combo = _compact_combo(QComboBox(ind_box))
        self.ind_layer_combo.currentIndexChanged.connect(self._on_indicator_layer_changed)
        self.ind_refresh_btn = QPushButton("↻", ind_box)
        self.ind_refresh_btn.setMaximumWidth(28)
        self.ind_refresh_btn.clicked.connect(self.refresh_layer_dependent_combos)
        ind_row1.addWidget(self.ind_layer_combo, 1)
        ind_row1.addWidget(self.ind_refresh_btn)
        self.ind_field_combo = _compact_combo(QComboBox(ind_box))
        self.explore_ind_btn = QPushButton("Histogram && Re-Color Map", ind_box)
        self.explore_ind_btn.clicked.connect(self._on_explore_and_style_indicator)
        ind_row3 = QHBoxLayout()
        self.sel_top20_btn = QPushButton("Top 20%", ind_box)
        self.sel_top20_btn.clicked.connect(lambda: self._on_select_indicator_extremes("top20"))
        self.sel_bot20_btn = QPushButton("Bottom 20%", ind_box)
        self.sel_bot20_btn.clicked.connect(lambda: self._on_select_indicator_extremes("bottom20"))
        self.open_attr_btn = QPushButton("Attr Table", ind_box)
        self.open_attr_btn.setToolTip("Open QGIS Attribute Table for the selected layer")
        self.open_attr_btn.clicked.connect(self._on_open_indicator_attribute_table)
        ind_row3.addWidget(self.sel_top20_btn)
        ind_row3.addWidget(self.sel_bot20_btn)
        ind_row3.addWidget(self.open_attr_btn)
        il.addLayout(ind_row1)
        il.addWidget(self.ind_field_combo)
        il.addWidget(self.explore_ind_btn)
        il.addLayout(ind_row3)
        lay.addWidget(ind_box)

        # 4. Custom AOI / Polygon Landscape & CLART Breakdown
        aoi_box = QGroupBox("4. Custom Polygon / AOI Landscape Breakdown", top_inner)
        al = QVBoxLayout(aoi_box)
        arow = QHBoxLayout()
        self.aoi_layer_combo = _compact_combo(QComboBox(aoi_box))
        self.aoi_refresh_btn = QPushButton("↻", aoi_box)
        self.aoi_refresh_btn.setMaximumWidth(28)
        self.aoi_refresh_btn.clicked.connect(self.refresh_layer_dependent_combos)
        self.aoi_selected_cb = QCheckBox("Selected only", aoi_box)
        arow.addWidget(self.aoi_layer_combo, 1)
        arow.addWidget(self.aoi_refresh_btn)
        arow.addWidget(self.aoi_selected_cb)
        self.run_aoi_btn = QPushButton("Compute Hectare && % Breakdown", aoi_box)
        self.run_aoi_btn.setToolTip("Compute hectare and percentage breakdown across all loaded CoRE Stack rasters & vectors")
        self.run_aoi_btn.clicked.connect(self._on_run_aoi_breakdown)
        al.addLayout(arow)
        al.addWidget(self.run_aoi_btn)
        lay.addWidget(aoi_box)

        # 5. NRM Intervention & Custom Multi-Layer Site Suitability Mapper
        suit_box = QGroupBox("5. NRM && Custom Site Suitability Mapper", top_inner)
        sul_v = QVBoxLayout(suit_box)
        sul = QHBoxLayout()
        self.suit_preset_combo = _compact_combo(QComboBox(suit_box))
        for pid, meta in NRM_SUITABILITY_PRESETS.items():
            self.suit_preset_combo.addItem(meta["title"], pid)
        self.suit_preset_combo.addItem("Custom Multi-Layer Raster Rule...", "custom_rule")
        self.suit_preset_combo.currentIndexChanged.connect(self._on_suit_preset_changed)
        self.run_suit_btn = QPushButton("Map Sites", suit_box)
        self.run_suit_btn.clicked.connect(self._on_run_nrm_suitability)
        sul.addWidget(self.suit_preset_combo, 1)
        sul.addWidget(self.run_suit_btn)
        sul_v.addLayout(sul)

        self.custom_suit_panel = QWidget(suit_box)
        cfl = QFormLayout(self.custom_suit_panel)
        cfl.setContentsMargins(0, 2, 0, 0)
        self.custom_raster_a_combo = _compact_combo(QComboBox(self.custom_suit_panel))
        self.custom_rule_a_input = QLineEdit("1,2", self.custom_suit_panel)
        self.custom_rule_a_input.setPlaceholderText("Classes e.g. 1,2 or range e.g. 0..5")
        self.custom_raster_b_combo = _compact_combo(QComboBox(self.custom_suit_panel))
        self.custom_rule_b_input = QLineEdit("", self.custom_suit_panel)
        self.custom_rule_b_input.setPlaceholderText("Optional 2nd raster classes or range e.g. 0..8")
        cfl.addRow("Raster A:", self.custom_raster_a_combo)
        cfl.addRow("Rule A:", self.custom_rule_a_input)
        cfl.addRow("Raster B:", self.custom_raster_b_combo)
        cfl.addRow("Rule B:", self.custom_rule_b_input)
        self.custom_suit_panel.hide()
        sul_v.addWidget(self.custom_suit_panel)
        lay.addWidget(suit_box)

        # 6. Native QGIS Desktop Actions (Temporal, Print Layout, DPR Report Export)
        qgis_box = QGroupBox("6. QGIS Animation, Print Map && DPR Report Export", top_inner)
        ql = QHBoxLayout(qgis_box)
        self.temporal_btn = QPushButton("Temporal", qgis_box)
        self.temporal_btn.setToolTip("Configure native QGIS Temporal Controller (2017–2026) on loaded yearly layers")
        self.temporal_btn.clicked.connect(self._on_enable_temporal)
        self.layout_btn = QPushButton("Print Map", qgis_box)
        self.layout_btn.setToolTip("Compose a Gram-Sabha-ready A4 Print Layout with vectorized CoRE Stack logo")
        self.layout_btn.clicked.connect(self._on_create_print_layout)
        self.export_dpr_btn = QPushButton("DPR Report", qgis_box)
        self.export_dpr_btn.setToolTip("Export combined HTML + CSV Watershed DPR Landscape Report")
        self.export_dpr_btn.clicked.connect(self._on_export_dpr_report)
        ql.addWidget(self.temporal_btn)
        ql.addWidget(self.layout_btn)
        ql.addWidget(self.export_dpr_btn)
        lay.addWidget(qgis_box)

        # Methodology lineage lookup (compact)
        dag_row = QHBoxLayout()
        self.dag_combo = _compact_combo(QComboBox(top_inner))
        self.dag_combo.currentIndexChanged.connect(self._on_dag_changed)
        self.dag_node_combo = _compact_combo(QComboBox(top_inner))
        self.dag_info_btn = QPushButton("Lineage", top_inner)
        self.dag_info_btn.clicked.connect(self._on_show_dag_lineage)
        dag_row.addWidget(QLabel("Lineage:", top_inner))
        dag_row.addWidget(self.dag_combo)
        dag_row.addWidget(self.dag_node_combo, 1)
        dag_row.addWidget(self.dag_info_btn)
        lay.addLayout(dag_row)

        top_scroll = _wrap_scroll(top_inner, splitter)

        # Bottom pane of splitter: Analysis Results Browser
        res_box = QGroupBox("Analysis Results && Diagnostics", splitter)
        res_lay = QVBoxLayout(res_box)
        res_lay.setContentsMargins(6, 6, 6, 6)
        self.analysis_browser = QTextBrowser(res_box)
        self.analysis_browser.setOpenExternalLinks(True)
        self.analysis_browser.setMinimumHeight(140)
        self.analysis_browser.setHtml(
            "<p style='color:#475569;'>Run any analytical tool above to diagnose stressed watersheds, "
            "trace ridge-to-valley catchments, explore any indicator histogram &amp; choropleth, "
            "compute AOI hectare breakdowns, or compose a Gram Sabha print map.</p>"
        )
        res_lay.addWidget(self.analysis_browser, 1)

        splitter.addWidget(top_scroll)
        splitter.addWidget(res_box)
        if hasattr(splitter, "setStretchFactor"):
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)

        self.tabs.addTab(splitter, "Analyze && Plan")

    # ==================================================================
    # Tab 4: Settings, Live Catalog Sync & Downloads Ledger
    # ==================================================================

    def _build_tab_settings(self):
        inner = QWidget(self.tabs)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(8)

        cfg_box = QGroupBox("CoRE Stack Open Data Catalog Endpoints (Auto-Updating)", inner)
        cf = QFormLayout(cfg_box)
        self.api_stac_input = QLineEdit(self._plugin.stac_client.api_root_url, cfg_box)
        self.primary_stac_input = QLineEdit(self._plugin.stac_client.primary_root_url, cfg_box)
        self.mirror_stac_input = QLineEdit(self._plugin.stac_client.mirror_root_url, cfg_box)
        save_btn = QPushButton("Save Data Catalog URLs", cfg_box)
        save_btn.clicked.connect(self._on_save_stac_urls)
        cf.addRow("Live STAC API:", self.api_stac_input)
        cf.addRow("Static Catalog:", self.primary_stac_input)
        cf.addRow("Fallback Mirror:", self.mirror_stac_input)
        cf.addRow(save_btn)
        lay.addWidget(cfg_box)

        idx_box = QGroupBox("Catalog Discovery && Local Cache", inner)
        il = QVBoxLayout(idx_box)
        self.cache_info_label = QLabel(self._format_cache_info(), idx_box)
        self.cache_info_label.setWordWrap(True)
        btn_r = QHBoxLayout()
        fast_sync_btn = QPushButton("Sync New Blocks && Themes (~2s)", idx_box)
        fast_sync_btn.clicked.connect(self._on_fast_sync_live_catalog)
        open_cache_btn = QPushButton("Open Cache Folder", idx_box)
        open_cache_btn.clicked.connect(self._on_open_cache_folder)
        clear_cache_btn = QPushButton("Clear Cache", idx_box)
        clear_cache_btn.clicked.connect(self._on_clear_cache)
        btn_r.addWidget(fast_sync_btn, 1)
        btn_r.addWidget(open_cache_btn)
        btn_r.addWidget(clear_cache_btn)
        il.addWidget(self.cache_info_label)
        il.addLayout(btn_r)
        lay.addWidget(idx_box)

        ledger_box = QGroupBox("Downloads, Cache && Layer Reuse Activity Ledger", inner)
        ll = QVBoxLayout(ledger_box)
        self.downloads_ledger_browser = QTextBrowser(ledger_box)
        self.downloads_ledger_browser.setMinimumHeight(180)
        self.downloads_ledger_browser.setHtml(
            "<p style='color:#64748b;'>No layers downloaded or loaded yet in this session. "
            "Every download, local disk cache hit, and in-map layer reuse appears here with file size.</p>"
        )
        ll.addWidget(self.downloads_ledger_browser)
        lay.addWidget(ledger_box)

        gov_box = QGroupBox("Attribution, Licensing && Community Governance", inner)
        gl = QVBoxLayout(gov_box)
        gov_text = QLabel(
            "CoRE Stack Explorer fetches open datasets directly from CoRE Stack's public catalog "
            "(powered by live STAC under the hood — no local backend required).\n"
            "• Plugin software: GNU AGPL-3.0-or-later (Author: Amit Kumar, k.a.m.i.t@protonmail.com)\n"
            "• Secondary datasets: CC-BY-4.0 / CC-BY-SA-4.0\n"
            "• Primary community datasets belong to respective village Gram Sabhas; respect community consent.",
            gov_box,
        )
        gov_text.setWordWrap(True)
        gl.addWidget(gov_text)
        lay.addWidget(gov_box)
        lay.addStretch(1)

        self.tabs.addTab(_wrap_scroll(inner, self.tabs), "Settings")

    # ==================================================================
    # Downloads Ledger & Active Block Helpers
    # ==================================================================

    def _open_downloads_ledger(self):
        self._refresh_downloads_ledger_ui()
        self.tabs.setCurrentIndex(3)

    def _refresh_downloads_ledger_ui(self):
        log = self._plugin.stac_client.get_activity_log()
        dl_count = sum(1 for e in log if e["action"] == "downloaded")
        self.downloads_pill_btn.setText(f"Downloads ({dl_count})")
        self.cache_info_label.setText(self._format_cache_info())
        if not log:
            return
        badges = {
            "downloaded": ("Downloaded", "#0284c7", "#ffffff"),
            "disk_cache": ("Disk Cache", "#0f766e", "#ffffff"),
            "reused_map": ("Reused On Map", "#16a34a", "#ffffff"),
        }
        rows = [
            "<html><body style='font-family:sans-serif;font-size:11px;color:#1e293b;'>",
            "<table style='width:100%;border-collapse:collapse;'>"
            "<tr style='background:#e2e8f0;'><th style='padding:2px 4px;text-align:left;'>Time</th>"
            "<th style='padding:2px 4px;text-align:left;'>Layer</th>"
            "<th style='padding:2px 4px;text-align:left;'>Status</th>"
            "<th style='padding:2px 4px;text-align:right;'>Size</th></tr>",
        ]
        for entry in reversed(log[-40:]):
            lbl, bg, fg = badges.get(entry["action"], (entry["action"], "#64748b", "#ffffff"))
            rows.append(
                f"<tr><td style='padding:2px 4px;border-top:1px solid #f1f5f9;color:#64748b;'>{html_lib.escape(entry['time'])}</td>"
                f"<td style='padding:2px 4px;border-top:1px solid #f1f5f9;'><b>{html_lib.escape(entry['label'])}</b>"
                f"<br/><span style='font-size:9.5px;color:#64748b;'>{html_lib.escape(entry.get('scope', ''))}</span></td>"
                f"<td style='padding:2px 4px;border-top:1px solid #f1f5f9;'>"
                f"<span style='background:{bg};color:{fg};padding:1px 5px;border-radius:3px;font-size:9.5px;'>{lbl}</span></td>"
                f"<td style='padding:2px 4px;border-top:1px solid #f1f5f9;text-align:right;'>{_fmt_mb(entry.get('size_bytes', 0))}</td></tr>"
            )
        rows.append("</table></body></html>")
        self.downloads_ledger_browser.setHtml("\n".join(rows))

    def _update_active_block_banner(self):
        blk = self._active_block
        if blk:
            b_title = f"{blk['block'].replace('_', ' ').title()}, {blk['district'].replace('_', ' ').title()}, {blk['state'].replace('_', ' ').title()}"
            self.active_block_banner.setText(f"<b>Active Block:</b> {html_lib.escape(b_title)}")
            self.run_stress_btn.setText(f"Score All Micro-Watersheds in {blk['block'].replace('_', ' ').title()}")
        else:
            self.active_block_banner.setText("<b>Active Block:</b> (Pan-India mode — select a block or click Sync to Map)")
            self.run_stress_btn.setText("Score All Micro-Watersheds in Active Block")

    def _on_sync_block_to_map(self):
        blk = self._plugin.find_block_at_canvas_center()
        if blk is None:
            self.status_label.setText("No CoRE Stack block encloses the current map center. Zoom to an Indian block first.")
            return
        self.select_block_record(blk)
        self.status_label.setText(
            f"Synced active landscape to {blk['block'].replace('_', ' ').title()}, {blk['district'].replace('_', ' ').title()}."
        )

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
        self.trace_from_inspector_btn.setEnabled(True)
        self.mws_io_from_inspector_btn.setEnabled(bool(res.get("mws_uid") or res.get("enclosing_block")))
        if res.get("mws_uid"):
            self.trace_uid_input.setText(f"{lat:.5f}, {lon:.5f} | {res['mws_uid']}")
        else:
            self.trace_uid_input.setText(f"{lat:.5f}, {lon:.5f}")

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
                self.mws_io_from_inspector_btn.setEnabled(True)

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
        if not self._last_inspect_result:
            return
        lat = self._last_inspect_result.get("lat")
        lon = self._last_inspect_result.get("lon")
        uid = self._last_inspect_result.get("mws_uid")
        if lat is not None and lon is not None:
            self.trace_uid_input.setText(f"{lat:.5f}, {lon:.5f}" + (f" | {uid}" if uid else ""))
        elif uid:
            self.trace_uid_input.setText(str(uid))
        self.tabs.setCurrentIndex(2)
        self._on_trace_water_flow()

    def _on_mws_io_from_inspector(self):
        if not self._last_inspect_result:
            return
        lat = self._last_inspect_result.get("lat")
        lon = self._last_inspect_result.get("lon")
        uid = self._last_inspect_result.get("mws_uid")
        if uid and lat is not None and lon is not None:
            self.trace_uid_input.setText(f"{lat:.5f}, {lon:.5f} | {uid}")
        elif uid:
            self.trace_uid_input.setText(str(uid))
        self.tabs.setCurrentIndex(2)
        self._on_run_mws_inflow_outflow()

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
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            bundle = get_methodology_bundle("kyl_diagnostic")
            matched, _ = match_bundle_to_block_series(bundle, series)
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
                scope_id=f"{blk['state']}/{blk['district']}/{blk['block']}",
            )

        self._run_async(f"Checking core watershed layers for {blk['block'].title()}...", _fetch_bundle, _ok)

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
        self.refresh_layer_dependent_combos()
        self.dag_combo.blockSignals(True)
        self.dag_combo.clear()
        for dag in self._plugin.metadata_registry.get("stacd_dags") or []:
            self.dag_combo.addItem(dag.get("name") or dag.get("id"), dag)
        self.dag_combo.blockSignals(False)
        if self.dag_combo.count() > 0:
            self._on_dag_changed()

    def refresh_aoi_layer_combo(self):
        self.refresh_layer_dependent_combos()

    def refresh_layer_dependent_combos(self):
        """Sync AOI polygon dropdown, Indicator Explorer layer dropdown, and Custom Suitability raster combos."""
        proj = QgsProject.instance()
        layers = list(proj.mapLayers().values()) if hasattr(proj, "mapLayers") else []

        prev_aoi = self.aoi_layer_combo.currentData() if hasattr(self, "aoi_layer_combo") else None
        prev_ind = self.ind_layer_combo.currentData() if hasattr(self, "ind_layer_combo") else None

        self.aoi_layer_combo.clear()
        self.ind_layer_combo.blockSignals(True)
        self.ind_layer_combo.clear()
        self.custom_raster_a_combo.clear()
        self.custom_raster_b_combo.clear()
        self.custom_raster_b_combo.addItem("(None — single raster rule)", None)

        for lyr in layers:
            if lyr is None:
                continue
            if isinstance(lyr, QgsVectorLayer):
                gtype = (
                    lyr.geometryType() if hasattr(lyr, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
                )
                if gtype == QgsWkbTypes.GeometryType.PolygonGeometry:
                    self.aoi_layer_combo.addItem(lyr.name(), lyr.id())
                self.ind_layer_combo.addItem(lyr.name(), lyr.id())
            elif isinstance(lyr, QgsRasterLayer):
                prov = lyr.providerType() if hasattr(lyr, "providerType") else ""
                if prov not in ("wms", "xyz"):
                    self.custom_raster_a_combo.addItem(lyr.name(), lyr.id())
                    self.custom_raster_b_combo.addItem(lyr.name(), lyr.id())

        if prev_aoi:
            for i in range(self.aoi_layer_combo.count()):
                if self.aoi_layer_combo.itemData(i) == prev_aoi:
                    self.aoi_layer_combo.setCurrentIndex(i)
                    break
        if prev_ind:
            for i in range(self.ind_layer_combo.count()):
                if self.ind_layer_combo.itemData(i) == prev_ind:
                    self.ind_layer_combo.setCurrentIndex(i)
                    break
        self.ind_layer_combo.blockSignals(False)
        self._on_indicator_layer_changed()

    def _on_indicator_layer_changed(self):
        self.ind_field_combo.clear()
        lid = self.ind_layer_combo.currentData()
        if not lid:
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if not isinstance(lyr, QgsVectorLayer):
            return
        skip = {"id", "fid", "objectid", "state_id", "district_id", "tehsil_id", "village_id", "pc11_state_id", "pc11_district_id", "pc11_subdistrict_id"}
        for idx, f in enumerate(lyr.fields()):
            fname = f.name()
            if fname.lower() in skip:
                continue
            if hasattr(f, "isNumeric") and not f.isNumeric():
                continue
            q_alias = lyr.attributeAlias(idx) if hasattr(lyr, "attributeAlias") else ""
            lbl = q_alias or resolve_field_alias(fname, metadata_registry=self._plugin.metadata_registry)
            disp = f"{lbl} ({fname})" if lbl != fname else fname
            self.ind_field_combo.addItem(disp[:80], fname)

    def _on_explore_and_style_indicator(self):
        lid = self.ind_layer_combo.currentData()
        fname = self.ind_field_combo.currentData()
        if not lid or not fname:
            self.status_label.setText("Load a vector layer with numeric indicators first, then click ↻.")
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if not isinstance(lyr, QgsVectorLayer):
            return
        try:
            lbl = self.ind_field_combo.currentText()
            info = explore_vector_indicator_qgis(lyr, fname, alias_label=lbl)
            self._last_indicator_info = info
            styled = apply_indicator_choropleth_qgis(lyr, fname, classes=5)
            self.analysis_browser.setHtml(render_indicator_explorer_html(info))
            style_msg = " & re-colored map as 5-class choropleth" if styled else ""
            self.status_label.setText(f"Analyzed '{fname}' on '{lyr.name()}'{style_msg}.")
        except Exception as exc:
            self.status_label.setText(f"Indicator Explorer error: {exc}")

    def _on_select_indicator_extremes(self, mode: str):
        lid = self.ind_layer_combo.currentData()
        fname = self.ind_field_combo.currentData()
        if not lid or not fname:
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if not isinstance(lyr, QgsVectorLayer):
            return
        n = select_indicator_extremes_qgis(lyr, fname, mode=mode)
        tag = "top 20%" if mode == "top20" else "bottom 20%"
        self.status_label.setText(f"Selected {n} feature(s) in the {tag} of '{fname}' on canvas.")

    def _on_open_indicator_attribute_table(self):
        lid = self.ind_layer_combo.currentData()
        if not lid:
            return
        lyr = QgsProject.instance().mapLayer(lid)
        if lyr is not None and hasattr(self._plugin.iface, "showAttributeTable"):
            self._plugin.iface.showAttributeTable(lyr)

    def _collect_loaded_block_vector_paths(self, scope_id: str, wanted_keys: Tuple[str, ...]) -> Dict[str, Path]:
        """Find already-loaded GeoJSON file paths in QGIS for this block so analytics reuse them with 0 download!"""
        found: Dict[str, Path] = {}
        proj = QgsProject.instance()
        for lyr in (proj.mapLayers().values() if hasattr(proj, "mapLayers") else ()):
            if not isinstance(lyr, QgsVectorLayer):
                continue
            l_scope = str(lyr.customProperty("corestack/scope_id", "") or "") if hasattr(lyr, "customProperty") else ""
            l_key = str(lyr.customProperty("corestack/layer_key", "") or "") if hasattr(lyr, "customProperty") else ""
            if not l_key:
                l_key = infer_corestack_layer_key(lyr.name(), field_names=[f.name() for f in lyr.fields()])
            if l_key in wanted_keys and (not l_scope or l_scope == scope_id):
                src = str(lyr.source() or "").split("|")[0]
                if src and Path(src).is_file():
                    found[l_key] = Path(src)
        return found

    def _on_run_watershed_stress(self):
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        if not blk:
            self.status_label.setText("Select a block in the Layers tab (or click Sync to Map) first.")
            return

        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}"
        diagnostic_keys = (
            "change_in_well_depth_vector",
            "drought_frequency_vector",
            "cropping_intensity_vector",
            "stage_of_groundwater_extraction_vector",
            "surface_water_bodies_vector",
        )
        loaded_paths = self._collect_loaded_block_vector_paths(scope_id, diagnostic_keys)
        add_inputs = self.add_diag_inputs_cb.isChecked()

        def _worker(emit_prog):
            emit_prog(0, len(diagnostic_keys) + 1, f"Checking diagnostic layers for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}
            colls: Dict[str, Dict[str, Any]] = {}
            fetched_meta: List[Tuple[StacLayerSeries, ParsedStacItem, Path, Optional[Path]]] = []
            sources_report: List[str] = []

            for idx, lk in enumerate(diagnostic_keys, start=1):
                if lk in loaded_paths and not add_inputs:
                    p = loaded_paths[lk]
                    emit_prog(idx, len(diagnostic_keys) + 1, f"Reusing loaded layer ({idx}/{len(diagnostic_keys)}): {lk}")
                    self._plugin.stac_client.record_activity(
                        action="reused_map", label=lk, layer_key=lk, scope=scope_id, size_bytes=p.stat().st_size, path=str(p)
                    )
                    colls[lk] = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    sources_report.append(f"{lk} (reused from map)")
                    continue
                if lk not in by_key:
                    continue
                ser = by_key[lk]
                emit_prog(idx, len(diagnostic_keys) + 1, f"Loading ({idx}/{len(diagnostic_keys)}): {ser.display_name}...")
                item = self._plugin.stac_client.fetch_item(ser.latest_item().href)
                if item.is_direct_loadable and not item.is_raster:
                    was_cached = self._plugin.stac_client.is_item_data_cached(item) is not None
                    p = self._plugin.stac_client.download_item_data(item, layer_key=lk, scope=scope_id)
                    colls[lk] = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    sources_report.append(
                        f"{ser.display_name} ({'disk cache' if was_cached else 'downloaded'}, {_fmt_mb(p.stat().st_size)})"
                    )
                    if add_inputs:
                        fb = (self._plugin.metadata_registry.get("layers") or {}).get(lk, {}).get("style_file_url", "")
                        qml = self._plugin.stac_client.download_item_qml(item, fallback_style_url=fb)
                        fetched_meta.append((ser, item, p, qml))

            emit_prog(len(diagnostic_keys) + 1, len(diagnostic_keys) + 1, "Scoring socio-ecological stresses...")
            fc, summary = evaluate_mws_stress_and_opportunities(colls)
            return fc, summary, sources_report, fetched_meta

        def _done(res):
            fc, summary, sources_report, fetched_meta = res
            for ser, item, p, qml in fetched_meta:
                self._plugin.add_prepared_stac_layer(
                    item=item, data_path=p, qml_path=qml,
                    layer_key=ser.layer_key, theme=ser.theme,
                    group_label=f"{blk['block'].title()} — Diagnostic Inputs",
                    scope_id=scope_id,
                )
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
                analytic_id=f"stress:{scope_id}",
                replace_existing=True,
            )
            self._last_stress_layer_id = lyr.id()
            self._last_stress_summary = summary
            for btn in (self.sel_critical_btn, self.sel_gw_btn, self.sel_drought_btn, self.sel_wb_btn):
                btn.setEnabled(True)
            self.refresh_layer_dependent_combos()
            self._refresh_layer_list_widget()
            tc = summary["tier_counts"]
            st = summary["stress_totals"]
            src_html = "".join(f"<li>{html_lib.escape(s)}</li>" for s in sources_report)
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Watershed Stress &amp; Opportunity — {html_lib.escape(blk['block'].title())}</h3>"
                f"<p style='font-size:11px;margin:2px 0;'>Scored <b>{summary['total_mws']}</b> micro-watersheds:<br/>"
                f"<b>Critical:</b> {tc['Critical']} &middot; <b>High:</b> {tc['High']} &middot; "
                f"<b>Moderate:</b> {tc['Moderate']} &middot; <b>Stable:</b> {tc['Stable']}</p>"
                f"<ul style='font-size:11px;margin:4px 0 0 16px;padding:0;'>"
                f"<li><b>Groundwater Stress:</b> {st['gw_stress']} MWS</li>"
                f"<li><b>Recurring Drought Incidence:</b> {st['drought_stress']} MWS</li>"
                f"<li><b>Rainfed Single-Kharif Risk:</b> {st['irrigation_risk']} MWS</li>"
                f"<li><b>Waterbody Rejuvenation Priority:</b> {st['waterbody_rejuv_mws']} MWS</li></ul>"
                f"<div style='margin-top:6px;font-size:10px;color:#475569;'><b>Input Layers Used:</b><ul style='margin:2px 0 0 16px;padding:0;'>{src_html}</ul></div>"
            )
            self.status_label.setText(f"Updated Watershed Stress Diagnostic ({summary['total_mws']} MWS).")

        self._run_async(
            f"Evaluating socio-ecological stresses across {blk['block'].title()}...",
            _worker,
            _done,
            takes_progress=True,
        )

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

    def _parse_trace_input(self) -> Tuple[Optional[Tuple[float, float]], str]:
        """Parse trace input accepting 'lat, lon', 'lat, lon | MWS_UID', or plain 'MWS_UID'."""
        raw = self.trace_uid_input.text().strip()
        if not raw:
            if self._last_inspect_result:
                lat = self._last_inspect_result.get("lat")
                lon = self._last_inspect_result.get("lon")
                uid = str(self._last_inspect_result.get("mws_uid") or "").strip()
                pt = (float(lat), float(lon)) if (lat is not None and lon is not None) else None
                return pt, uid
            return None, ""
        uid_part = ""
        coord_part = raw
        if "|" in raw:
            coord_part, uid_part = [p.strip() for p in raw.split("|", 1)]
        parsed = parse_coordinate(coord_part)
        if parsed is not None:
            return (float(parsed.lat), float(parsed.lon)), uid_part
        return None, raw

    def _on_style_stream_flow_arrows(self):
        """Load & orient Drainage Lines, Rivers, and Canals downhill with animated directional flow arrows."""
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        existing_drain = find_best_loaded_drainage_layer()

        # Outside CoRE Stack blocks: style any already-loaded drainage/river line layer directly
        if not blk:
            if existing_drain is not None:
                res = apply_drainage_flow_arrows_style(existing_drain)
                self._plugin._reveal_layer_in_tree(existing_drain)
                ofld = res.get("order_field") or "single-tier"
                self.analysis_browser.setHtml(
                    "<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Animated Directional Water Flow Arrows Applied</h3>"
                    f"<p style='font-size:11px;'>Styled <b>{html_lib.escape(existing_drain.name())}</b> with "
                    f"animated downstream arrowheads &amp; flowing droplets ({html_lib.escape(str(ofld))}, {res['classes']} tier(s)). "
                    "Click <b>▶ Play</b> above to animate live flow.</p>"
                )
                self.status_label.setText(f"Applied animated water-flow arrows to '{existing_drain.name()}'.")
                return
            self.status_label.setText(
                "Load any drainage/river polyline layer or select a CoRE Stack block to show Streams, Rivers & Canals."
            )
            return

        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}"
        loaded_paths = self._collect_loaded_block_vector_paths(
            scope_id, ("drainage_lines_vector", "river_vector", "canal_vector")
        )

        def _worker(emit_prog):
            emit_prog(1, 4, f"Checking Streams, Rivers & Canals for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}
            out: Dict[str, Any] = {"drain": None, "river_fc": None, "canal_fc": None, "drain_fc": None}

            if "drainage_lines_vector" in loaded_paths:
                p_d = loaded_paths["drainage_lines_vector"]
                out["drain_fc"] = json.loads(p_d.read_text(encoding="utf-8", errors="replace"))
            elif "drainage_lines_vector" in by_key:
                emit_prog(2, 4, "Loading Drainage Lines stream network...")
                d_ser = by_key["drainage_lines_vector"]
                d_item = self._plugin.stac_client.fetch_item(d_ser.latest_item().href)
                if d_item.is_direct_loadable:
                    p_d = self._plugin.stac_client.download_item_data(
                        d_item, layer_key="drainage_lines_vector", scope=scope_id
                    )
                    out["drain"] = (d_item, p_d, d_ser)
                    out["drain_fc"] = json.loads(p_d.read_text(encoding="utf-8", errors="replace"))

            if "river_vector" in loaded_paths:
                out["river_fc"] = json.loads(loaded_paths["river_vector"].read_text(encoding="utf-8", errors="replace"))
            elif "river_vector" in by_key:
                emit_prog(3, 4, "Loading & orienting Rivers downhill...")
                r_item = self._plugin.stac_client.fetch_item(by_key["river_vector"].latest_item().href)
                if r_item.is_direct_loadable:
                    p_r = self._plugin.stac_client.download_item_data(
                        r_item, layer_key="river_vector", scope=scope_id
                    )
                    out["river_fc"] = json.loads(p_r.read_text(encoding="utf-8", errors="replace"))

            if "canal_vector" in loaded_paths:
                out["canal_fc"] = json.loads(loaded_paths["canal_vector"].read_text(encoding="utf-8", errors="replace"))
            elif "canal_vector" in by_key:
                emit_prog(4, 4, "Loading & orienting Canals downhill...")
                c_item = self._plugin.stac_client.fetch_item(by_key["canal_vector"].latest_item().href)
                if c_item.is_direct_loadable:
                    p_c = self._plugin.stac_client.download_item_data(
                        c_item, layer_key="canal_vector", scope=scope_id
                    )
                    out["canal_fc"] = json.loads(p_c.read_text(encoding="utf-8", errors="replace"))

            return out

        def _done(res_dict):
            summary_lines: List[str] = []
            dem_lyr = find_best_loaded_dem_layer(scope_id=scope_id)

            if res_dict.get("drain") is not None:
                d_item, p_d, d_ser = res_dict["drain"]
                added = self._plugin.add_prepared_stac_layer(
                    item=d_item,
                    data_path=p_d,
                    qml_path=None,
                    layer_key="drainage_lines_vector",
                    theme=d_ser.theme,
                    group_label="Water Flow & Hydrology",
                    scope_id=scope_id,
                )
                d_lyr = added.get("layer")
            else:
                d_lyr = find_best_loaded_drainage_layer(scope_id=scope_id)

            if d_lyr is not None:
                st = apply_drainage_flow_arrows_style(d_lyr)
                self._plugin.promote_layer_to_flow_group(d_lyr)
                summary_lines.append(
                    f"<li><b>Drainage Streams:</b> {html_lib.escape(d_lyr.name())} "
                    f"({st['classes']}-tier Strahler directional arrows — placed in <i>Water Flow &amp; Hydrology</i> above polygons)</li>"
                )

            if res_dict.get("river_fc") and res_dict["river_fc"].get("features"):
                _, r_info = build_oriented_channel_layer_qgis(
                    f"Rivers — Animated Flow ({blk['block'].title()})",
                    res_dict["river_fc"],
                    kind="river",
                    dem_layer=dem_lyr,
                    reference_drainage_fc=res_dict.get("drain_fc"),
                    scope_id=scope_id,
                )
                summary_lines.append(
                    f"<li><b>Rivers (Royal Blue):</b> {r_info['total_segments']} segment(s) oriented downhill "
                    f"({r_info['flipped_segments']} flipped via {html_lib.escape(str(r_info.get('method', 'DEM/stream')))})</li>"
                )

            if res_dict.get("canal_fc") and res_dict["canal_fc"].get("features"):
                _, c_info = build_oriented_channel_layer_qgis(
                    f"Canals — Animated Flow ({blk['block'].title()})",
                    res_dict["canal_fc"],
                    kind="canal",
                    dem_layer=dem_lyr,
                    reference_drainage_fc=res_dict.get("drain_fc"),
                    scope_id=scope_id,
                )
                summary_lines.append(
                    f"<li><b>Irrigation Canals (Violet):</b> {c_info['total_segments']} segment(s) oriented downhill "
                    f"({c_info['flipped_segments']} flipped via {html_lib.escape(str(c_info.get('method', 'DEM/stream')))})</li>"
                )

            if not summary_lines:
                self.status_label.setText(f"No Drainage, River, or Canal layers are published yet for {blk['block'].title()}.")
                return

            self.refresh_layer_dependent_combos()
            self._refresh_layer_list_widget()
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Animated Streams, Rivers &amp; Canals — {html_lib.escape(blk['block'].title())}</h3>"
                f"<ul style='margin:4px 0;padding-left:18px;font-size:11px;'>{''.join(summary_lines)}</ul>"
                "<p style='font-size:11px;color:#334155;'>Click <b>▶ Play</b> in the animator above to watch water currents "
                "and droplets glide smoothly downhill along every stream, river, and canal!</p>"
            )
            self.status_label.setText(
                f"Prepared {len(summary_lines)} animated channel layer(s) for {blk['block'].title()} — press ▶ Play."
            )

        self._run_async(
            f"Loading & orienting Streams, Rivers & Canals for {blk['block'].title()}...",
            _worker,
            _done,
            takes_progress=True,
        )

    def _on_run_mws_inflow_outflow(self):
        """Show how water enters a clicked MWS (upstream inflows & gates), moves inside it, and exits downstream."""
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        coord, seed = self._parse_trace_input()
        if not seed and self._last_inspect_result and self._last_inspect_result.get("mws_uid"):
            seed = str(self._last_inspect_result["mws_uid"])
        if not seed and coord is None:
            self.status_label.setText(
                "Click anywhere in a Micro-Watershed with CoRE Stack Inspector (or type an MWS UID) first."
            )
            return
        if not blk:
            self.status_label.setText("Select a CoRE Stack block in the Layers tab first.")
            return

        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}"
        wanted = (
            "mws_connectivity_vector",
            "drainage_lines_vector",
            "river_vector",
            "canal_vector",
            "change_in_well_depth_vector",
            "cropping_intensity_vector",
            "drought_frequency_vector",
            "water_balance_fortnightly_vector",
        )
        loaded_paths = self._collect_loaded_block_vector_paths(scope_id, wanted)

        def _worker(emit_prog):
            emit_prog(1, 5, f"Preparing MWS Inflow/Outflow layers for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}

            def _load_key(lk: str) -> Optional[Dict[str, Any]]:
                if lk in loaded_paths:
                    return json.loads(loaded_paths[lk].read_text(encoding="utf-8", errors="replace"))
                if lk not in by_key:
                    return None
                it = self._plugin.stac_client.fetch_item(by_key[lk].latest_item().href)
                if not it.is_direct_loadable or it.is_raster:
                    return None
                p = self._plugin.stac_client.download_item_data(it, layer_key=lk, scope=scope_id)
                return json.loads(p.read_text(encoding="utf-8", errors="replace"))

            emit_prog(2, 5, "Loading MWS polygon boundaries...")
            poly_fc = None
            for pkey in (
                "change_in_well_depth_vector",
                "cropping_intensity_vector",
                "drought_frequency_vector",
                "water_balance_fortnightly_vector",
            ):
                poly_fc = _load_key(pkey)
                if poly_fc and poly_fc.get("features"):
                    break
            if not poly_fc:
                raise ValueError(f"No MWS polygon layer found for {blk['block']}.")

            resolved_seed = seed
            if not resolved_seed and coord is not None:
                c_lat, c_lon = coord
                for pf in poly_fc.get("features") or []:
                    geom = pf.get("geometry")
                    if geom and point_in_geometry(c_lon, c_lat, geom):
                        resolved_seed = extract_mws_uid(pf.get("properties") or {})
                        if resolved_seed:
                            break
            if not resolved_seed:
                raise ValueError("Clicked point does not fall inside any Micro-Watershed polygon in this block.")

            emit_prog(3, 5, "Loading MWS watershed connectivity graph...")
            conn_fc = _load_key("mws_connectivity_vector")

            emit_prog(4, 5, "Loading Drainage Lines, Rivers & Canals...")
            drain_fc = _load_key("drainage_lines_vector")
            river_fc = _load_key("river_vector")
            canal_fc = _load_key("canal_vector")
            emit_prog(5, 5, f"Tracing inflow entry gates & outflow exits for MWS {resolved_seed}...")
            return resolved_seed, poly_fc, conn_fc, drain_fc, river_fc, canal_fc

        def _done(res_tuple):
            resolved_seed, poly_fc, conn_fc, drain_fc, river_fc, canal_fc = res_tuple
            try:
                info = run_mws_inflow_outflow_qgis(
                    resolved_seed,
                    poly_fc,
                    connectivity_fc=conn_fc,
                    drainage_fc=drain_fc,
                    river_fc=river_fc,
                    canal_fc=canal_fc,
                    dem_layer=find_best_loaded_dem_layer(),
                    scope_id=scope_id,
                )
                self.refresh_layer_dependent_combos()
                self._refresh_layer_list_widget()
                self.analysis_browser.setHtml(render_mws_inflow_outflow_html(info))
                self.status_label.setText(
                    f"MWS {resolved_seed}: {info['inflow_gate_count']} inflow gate(s), "
                    f"{info['outflow_gate_count']} outflow exit(s), "
                    f"{info['total_upstream_mws']} upstream & {info['total_downstream_mws']} downstream MWS."
                )
            except Exception as exc:
                self.status_label.setText(f"MWS Inflow/Outflow error: {exc}")

        target_lbl = f"MWS {seed}" if seed else "clicked MWS"
        self._run_async(
            f"Analyzing {target_lbl} water inflows & outflows...", _worker, _done, takes_progress=True
        )

    def _on_load_animation_cycle(self):
        """Prepare & start the selected animation cycle (Flow-Only, 14-Day Water Balance, or Seasonal Waterbodies)."""
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is None:
            return
        mode = str(self.anim_mode_combo.currentData() or "flow_only")
        if mode == "flow_only":
            anim.clear_time_series()
            self.anim_slider.blockSignals(True)
            self.anim_slider.setRange(0, 0)
            self.anim_slider.setValue(0)
            self.anim_slider.setEnabled(False)
            self.anim_slider.blockSignals(False)
            self.anim_hud_label.setText("<b>Mode:</b> Flowing Streams, Rivers &amp; Canals — press <b>▶ Play</b>.")
            self.status_label.setText("Animator set to continuous stream/river/canal flow mode.")
            return

        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        if not blk:
            self.status_label.setText("Select a CoRE Stack block in the Layers tab first to load a time-series cycle.")
            return

        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}"
        is_wb = mode.startswith("wb:")
        metric = mode.split(":", 1)[1] if is_wb else "seasonal"
        target_key = "water_balance_fortnightly_vector" if is_wb else "surface_water_bodies_vector"
        loaded_paths = self._collect_loaded_block_vector_paths(scope_id, (target_key,))

        def _worker(emit_prog):
            emit_prog(1, 2, f"Fetching {target_key.replace('_', ' ')} for {blk['block'].title()}...")
            if target_key in loaded_paths:
                p = loaded_paths[target_key]
                return json.loads(p.read_text(encoding="utf-8", errors="replace"))
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            ser = next((s for s in series if s.layer_key == target_key), None)
            if ser is None:
                raise ValueError(f"Layer '{target_key}' is not published yet for {blk['block']}.")
            item = self._plugin.stac_client.fetch_item(ser.latest_item().href)
            emit_prog(2, 2, f"Caching & indexing {ser.display_name}...")
            p = self._plugin.stac_client.download_item_data(item, layer_key=target_key, scope=scope_id)
            return json.loads(p.read_text(encoding="utf-8", errors="replace"))

        def _done(fc):
            try:
                if is_wb:
                    built = build_fortnightly_wb_animation_layer_qgis(
                        fc, metric=metric, max_steps=52, scope_id=scope_id
                    )
                else:
                    built = build_waterbodies_seasonal_animation_layer_qgis(
                        fc, scope_id=scope_id
                    )
                steps = built["steps"]
                lyr = built["layer"]
                anim.configure_time_series(
                    mode=mode,
                    layer_id=lyr.id(),
                    steps=steps,
                    renderer_builder=built["renderer_builder"],
                )
                self.anim_slider.blockSignals(True)
                self.anim_slider.setRange(0, max(0, len(steps) - 1))
                self.anim_slider.setValue(0)
                self.anim_slider.setEnabled(len(steps) > 1)
                self.anim_slider.blockSignals(False)
                self._on_animation_frame_updated(0, steps[0])
                anim.start()
                self.anim_play_btn.setText("⏸ Pause")
                self.refresh_layer_dependent_combos()
                self._refresh_layer_list_widget()
                title = (
                    f"14-Day Water Balance Animator — {metric}"
                    if is_wb
                    else "Surface Waterbodies Fill & Dry Cycle (Kharif → Rabi → Zaid)"
                )
                self.analysis_browser.setHtml(
                    f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(title)}</h3>"
                    f"<p style='font-size:11px;'>Loaded <b>{built['feature_count']:,}</b> features across "
                    f"<b>{len(steps)}</b> time steps for <b>{html_lib.escape(blk['block'].title())}</b>.<br/>"
                    "Use the slider, <b>◀/▶</b> step buttons, and speed dropdown above to scrub through "
                    + (
                        "14-day monsoon runoff pulses, rainfall surges, and groundwater recharge/draft cycles "
                        "(stream flow animation speed pulses faster during peak monsoon runoff!)."
                        if is_wb
                        else "Kharif monsoon filling (deep navy/cobalt), Rabi winter retention, and Zaid summer drying (amber/parched beds)."
                    )
                    + "</p>"
                )
                self.status_label.setText(f"Animating {len(steps)} time steps for {blk['block'].title()}.")
            except Exception as exc:
                self.status_label.setText(f"Animation cycle error: {exc}")

        self._run_async(f"Loading animation cycle for {blk['block'].title()}...", _worker, _done, takes_progress=True)

    def _on_toggle_animation_play(self):
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is None:
            return
        playing = anim.toggle()
        self.anim_play_btn.setText("⏸ Pause" if playing else "▶ Play")
        if playing and anim.frame_count == 0:
            self.anim_hud_label.setText(
                "<b>▶ Live Water Flow Running</b> — moving droplets &amp; arrows along visible streams, rivers, canals &amp; flow traces."
            )
            self.status_label.setText("Live water flow animation started.")
        elif not playing:
            self.status_label.setText("Water flow animation paused.")

    def _on_step_animation(self, delta: int):
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is None:
            return
        anim.pause()
        self.anim_play_btn.setText("▶ Play")
        anim.step_frame(delta)

    def _on_animation_slider_moved(self, val: int):
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is None or anim.frame_count == 0:
            return
        anim.set_frame(int(val))

    def _on_animation_speed_changed(self):
        anim = getattr(self._plugin, "anim_controller", None)
        if anim is None:
            return
        mult = float(self.anim_speed_combo.currentData() or 1.0)
        anim.set_speed(mult)

    def _on_animation_frame_updated(self, idx: int, meta: Dict[str, Any]):
        anim = getattr(self._plugin, "anim_controller", None)
        total = anim.frame_count if anim is not None else 1
        self.anim_slider.blockSignals(True)
        self.anim_slider.setValue(idx)
        self.anim_slider.blockSignals(False)
        lbl = html_lib.escape(str(meta.get("label") or f"Step {idx + 1}"))
        if "wet_count" in meta:
            detail = (
                f"Brimming (&ge;55%): <b>{meta.get('brimming_count', 0)}</b> · "
                f"Wet (&ge;5%): <b>{meta.get('wet_count', 0)}</b> · "
                f"Dry (&lt;5%): <b>{meta.get('dry_count', 0)}</b>"
            )
        else:
            detail = (
                f"Mean: <b>{meta.get('mean_value', 0.0)} mm</b> · "
                f"Rain: <b>{meta.get('mean_rain_mm', 0.0)} mm</b> · "
                f"Runoff: <b>{meta.get('mean_runoff_mm', 0.0)} mm</b>"
            )
        self.anim_hud_label.setText(f"<b>[{idx + 1}/{total}] {lbl}</b><br/>{detail}")

    def _on_trace_water_flow(self):
        """Drop a raindrop & trace overland DEM + stream channel flow + upstream tributaries at any point."""
        coord, uid = self._parse_trace_input()
        if coord is None:
            if uid:
                self._on_trace_watershed_network()
                return
            self.status_label.setText("Click anywhere on the map with CoRE Stack Inspector (or type 'lat, lon') first.")
            return

        lat, lon = coord
        blk = (self._last_inspect_result or {}).get("enclosing_block") or self._active_block
        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}" if blk else ""
        dem_lyr = find_best_loaded_dem_layer(scope_id=scope_id) or (find_best_loaded_dem_layer() if not blk else None)
        drain_lyr = find_best_loaded_drainage_layer(scope_id=scope_id) or (find_best_loaded_drainage_layer() if not blk else None)
        scope_id = scope_id or "custom_region"

        # Fast path: user already has DEM and/or Drainage loaded (works in ANY region on Earth!)
        if dem_lyr is not None or drain_lyr is not None or blk is None:
            if dem_lyr is None and drain_lyr is None:
                self.status_label.setText(
                    "Load any DEM raster or Drainage/River line layer (or select a CoRE Stack block) to trace water flow."
                )
                return
            try:
                info = run_raindrop_and_stream_flow_trace_qgis(
                    lat, lon, dem_layer=dem_lyr, scope_id=scope_id
                )
                self.refresh_layer_dependent_combos()
                self.analysis_browser.setHtml(render_water_flow_trace_html(info))
                self.status_label.setText(
                    f"Traced {info['total_flow_km']:.2f} km downstream flow & {info['upstream_tributary_count']} upstream tributaries."
                )
            except Exception as exc:
                self.status_label.setText(f"Water flow trace error: {exc}")
            return

        # Transparently fetch/reuse cached Drainage Lines + DEM for the enclosing CoRE Stack block
        def _worker(emit_prog):
            emit_prog(1, 3, f"Preparing Drainage Lines & DEM for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}
            drain_fc = None
            dem_item = None
            dem_path = None
            if "drainage_lines_vector" in by_key:
                emit_prog(2, 3, "Loading Drainage Lines stream graph...")
                d_item = self._plugin.stac_client.fetch_item(by_key["drainage_lines_vector"].latest_item().href)
                if d_item.is_direct_loadable:
                    d_path = self._plugin.stac_client.download_item_data(
                        d_item, layer_key="drainage_lines_vector", scope=scope_id
                    )
                    drain_fc = json.loads(d_path.read_text(encoding="utf-8", errors="replace"))
            if "dem_raster" in by_key:
                emit_prog(3, 3, "Loading 30m DEM for overland hillslope runoff & elevation profile...")
                r_item = self._plugin.stac_client.fetch_item(by_key["dem_raster"].latest_item().href)
                if r_item.is_direct_loadable:
                    dem_path = self._plugin.stac_client.download_item_data(
                        r_item, layer_key="dem_raster", scope=scope_id
                    )
                    dem_item = r_item
            return drain_fc, dem_item, dem_path

        def _done(res_tuple):
            drain_fc, dem_item, dem_path = res_tuple
            local_dem = find_best_loaded_dem_layer()
            if local_dem is None and dem_path is not None:
                local_dem = QgsRasterLayer(str(dem_path), f"DEM ({blk['block'].title()})", "gdal")
                if not local_dem.isValid():
                    local_dem = None
            try:
                info = run_raindrop_and_stream_flow_trace_qgis(
                    lat, lon, drainage_fc=drain_fc, dem_layer=local_dem, scope_id=scope_id
                )
                self.refresh_layer_dependent_combos()
                self._refresh_layer_list_widget()
                self.analysis_browser.setHtml(render_water_flow_trace_html(info))
                self.status_label.setText(
                    f"Traced {info['total_flow_km']:.2f} km water flow & {info['upstream_tributary_count']} upstream tributaries."
                )
            except Exception as exc:
                self.status_label.setText(f"Water flow trace error: {exc}")

        self._run_async(f"Tracing water flow from ({lat:.4f}, {lon:.4f})...", _worker, _done, takes_progress=True)

    def _on_simulate_terrain_flow(self):
        """Simulate regional D8 surface flow direction arrows, valley runoff corridors, and ponding sinks."""
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}" if blk else ""
        dem_lyr = find_best_loaded_dem_layer(scope_id=scope_id) or (find_best_loaded_dem_layer() if not blk else None)
        scope_id = scope_id or "custom_dem"

        def _run_sim(target_dem: QgsRasterLayer):
            ext = self._plugin.canvas_wgs84_bbox()
            if ext is None or (ext[2] - ext[0]) <= 1e-4 or (ext[3] - ext[1]) <= 1e-4:
                d_ext = target_dem.extent()
                rect = d_ext
            else:
                rect = QgsRectangle(ext[0], ext[1], ext[2], ext[3])
                # Intersect canvas view with DEM extent so off-DEM margins don't waste grid cells
                d_ext = target_dem.extent()
                if blk and blk.get("bbox"):
                    b = blk["bbox"]
                    rect = QgsRectangle(b[0], b[1], b[2], b[3])
                elif hasattr(rect, "intersect"):
                    inter = rect.intersect(d_ext)
                    if inter is not None and not inter.isEmpty():
                        rect = inter
            info = run_terrain_surface_flow_simulation_qgis(target_dem, rect, grid_dim=110, scope_id=scope_id)
            self.refresh_layer_dependent_combos()
            self.analysis_browser.setHtml(render_surface_flow_simulation_html(info))
            s = info["summary"]
            self.status_label.setText(
                f"Simulated terrain water flow ({s['hillslope_arrows']} arrows, {s['valley_corridor_cells']} valley cells, {s['sink_count']} sinks)."
            )

        if dem_lyr is not None:
            try:
                _run_sim(dem_lyr)
            except Exception as exc:
                self.status_label.setText(f"Terrain flow simulation error: {exc}")
            return

        if not blk:
            self.status_label.setText(
                "Load any DEM GeoTIFF raster in QGIS (works in any region) or select a CoRE Stack block first."
            )
            return

        def _worker(emit_prog):
            emit_prog(1, 2, f"Fetching 30m DEM for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            dem_ser = next((s for s in series if s.layer_key == "dem_raster"), None)
            if dem_ser is None:
                raise ValueError(f"DEM raster is not published yet for {blk['block']}.")
            item = self._plugin.stac_client.fetch_item(dem_ser.latest_item().href)
            emit_prog(2, 2, "Caching DEM raster & simulating surface flow...")
            path = self._plugin.stac_client.download_item_data(item, layer_key="dem_raster", scope=scope_id)
            return item, path

        def _done(res_tuple):
            _, path = res_tuple
            tmp_dem = QgsRasterLayer(str(path), f"DEM ({blk['block'].title()})", "gdal")
            if not tmp_dem.isValid():
                self.status_label.setText("Downloaded DEM raster could not be read by GDAL.")
                return
            try:
                _run_sim(tmp_dem)
                self._refresh_layer_list_widget()
            except Exception as exc:
                self.status_label.setText(f"Terrain flow simulation error: {exc}")

        self._run_async(f"Simulating terrain water flow for {blk['block'].title()}...", _worker, _done, takes_progress=True)

    def _on_trace_watershed_network(self):
        blk = self._active_block or (self._last_inspect_result or {}).get("enclosing_block")
        _, seed = self._parse_trace_input()
        if not seed:
            self.status_label.setText("Click a Micro-Watershed with Inspector or enter an MWS UID first.")
            return
        if not blk:
            self.status_label.setText("Select a block in the Layers tab first.")
            return

        scope_id = f"{blk['state']}/{blk['district']}/{blk['block']}"
        loaded_paths = self._collect_loaded_block_vector_paths(
            scope_id,
            ("mws_connectivity_vector", "change_in_well_depth_vector", "cropping_intensity_vector", "drought_frequency_vector"),
        )

        def _worker(emit_prog):
            emit_prog(1, 3, f"Loading MWS connectivity graph for {blk['block'].title()}...")
            _, series = self._plugin.stac_client.fetch_block_collection(
                blk["collection_url"],
                state=blk["state"],
                district=blk["district"],
                block=blk["block"],
                api_collection_id=blk.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
            )
            by_key = {s.layer_key: s for s in series}
            if "mws_connectivity_vector" in loaded_paths:
                p_conn = loaded_paths["mws_connectivity_vector"]
            else:
                conn_ser = by_key.get("mws_connectivity_vector")
                if conn_ser is None:
                    raise ValueError(f"MWS Connectivity layer is not published yet for {blk['block']}.")
                item = self._plugin.stac_client.fetch_item(conn_ser.latest_item().href)
                p_conn = self._plugin.stac_client.download_item_data(item, layer_key="mws_connectivity_vector", scope=scope_id)
            fc_conn = json.loads(p_conn.read_text(encoding="utf-8", errors="replace"))

            # Join with MWS Polygon boundaries so Ridge-to-Valley displays FULL watershed polygons!
            emit_prog(2, 3, "Joining traced catchments onto MWS polygon boundaries...")
            poly_feats: List[Dict[str, Any]] = []
            for pkey in ("change_in_well_depth_vector", "cropping_intensity_vector", "drought_frequency_vector"):
                if pkey in loaded_paths:
                    p_poly = loaded_paths[pkey]
                    poly_feats = json.loads(p_poly.read_text(encoding="utf-8", errors="replace")).get("features") or []
                    break
            if not poly_feats:
                for pkey in ("change_in_well_depth_vector", "cropping_intensity_vector", "drought_frequency_vector"):
                    if pkey in by_key:
                        pitem = self._plugin.stac_client.fetch_item(by_key[pkey].latest_item().href)
                        if pitem.is_direct_loadable and not pitem.is_raster:
                            p_poly = self._plugin.stac_client.download_item_data(pitem, layer_key=pkey, scope=scope_id)
                            poly_feats = json.loads(p_poly.read_text(encoding="utf-8", errors="replace")).get("features") or []
                            break

            emit_prog(3, 3, f"Tracing upstream & downstream flow for MWS {seed}...")
            return trace_mws_hydrological_network(
                fc_conn.get("features") or [],
                [seed],
                mws_polygon_features=poly_feats or None,
            )

        def _done(traced):
            fc = traced["feature_collection"]
            create_categorized_memory_layer(
                f"Ridge-to-Valley Catchments (MWS {seed})",
                fc,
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
            flow_lines = traced.get("flow_lines_collection") or {}
            if flow_lines.get("features"):
                create_categorized_memory_layer(
                    f"Ridge-to-Valley Flow Links (MWS {seed})",
                    flow_lines,
                    category_field="flow_role",
                    category_colors={
                        "Upstream Flow (Ridge -> Site)": "#1d4ed8",
                        "Downstream Flow (Site -> Valley)": "#0f766e",
                    },
                    group_name="Ridge-to-Valley Network",
                    analytic_id=f"trace_lines:{scope_id}",
                    replace_existing=True,
                    directional_arrows=True,
                    line_widths={
                        "Upstream Flow (Ridge -> Site)": 1.05,
                        "Downstream Flow (Site -> Valley)": 1.20,
                    },
                )
            self.refresh_layer_dependent_combos()
            geom_note = "full MWS polygons + flow links" if traced.get("has_polygon_geometries") else "centroid nodes + flow links"
            self.analysis_browser.setHtml(
                f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>Ridge-to-Valley Flow Network — MWS {html_lib.escape(seed)}</h3>"
                f"<p style='font-size:11px;'><b>Upstream Contributing Catchments (Ridge):</b> {len(traced['upstream_uids'])} MWS<br/>"
                f"<b>Downstream Receiving Cascade (Valley):</b> {len(traced['downstream_uids'])} MWS<br/>"
                f"<b>Rendered as:</b> {geom_note}</p>"
                "<p style='font-size:11px;color:#334155;'>Treat upstream ridge catchments (blue) with soil/moisture conservation first "
                "to protect downstream storage structures (teal) from siltation and peak-runoff damage.</p>"
            )
            self.status_label.setText(
                f"Traced {len(traced['upstream_uids'])} upstream & {len(traced['downstream_uids'])} downstream MWS."
            )

        self._run_async(f"Tracing ridge-to-valley connectivity for MWS {seed}...", _worker, _done, takes_progress=True)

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
            self._last_aoi_summary = summary
            self.analysis_browser.setHtml(render_aoi_breakdown_html(summary))
            self.status_label.setText(
                f"Computed landscape breakdown for '{summary['aoi_name']}' ({summary['area_ha']:,.1f} ha)."
            )
        except Exception as exc:
            self.status_label.setText(f"AOI Breakdown error: {exc}")

    def _on_suit_preset_changed(self):
        is_custom = self.suit_preset_combo.currentData() == "custom_rule"
        self.custom_suit_panel.setVisible(is_custom)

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
            if preset_id == "custom_rule":
                aid = self.custom_raster_a_combo.currentData()
                if not aid:
                    raise ValueError("Load at least one CoRE Stack raster first, then click ↻.")
                la = QgsProject.instance().mapLayer(aid)
                bid = self.custom_raster_b_combo.currentData()
                lb = QgsProject.instance().mapLayer(bid) if bid else None
                _, info = run_custom_suitability_layer_qgis(
                    la,
                    self.custom_rule_a_input.text().strip(),
                    rect,
                    layer_b=lb,
                    rule_b=self.custom_rule_b_input.text().strip(),
                )
                self.analysis_browser.setHtml(
                    f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(info['title'])}</h3>"
                    f"<p style='font-size:11px;'><b>Custom Rule:</b> {html_lib.escape(info['criteria'])}<br/>"
                    f"<b>High Priority (matches all):</b> {info['high_ha']:,.1f} ha &middot; "
                    f"<b>Moderate:</b> {info['moderate_ha']:,.1f} ha</p>"
                )
                self.status_label.setText(f"Updated custom suitability layer ({info['high_ha']:,.1f} ha high priority).")
            else:
                _, info = run_nrm_suitability_layer_qgis(preset_id, rect)
                pm = info["preset"]
                self.analysis_browser.setHtml(
                    f"<h3 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(pm['title'])}</h3>"
                    f"<p style='font-size:11px;'><b>Criteria:</b> {html_lib.escape(pm['criteria'])}<br/>"
                    f"<b>Inputs Used:</b> {', '.join(html_lib.escape(n) for n in info['used_layers'])}<br/>"
                    f"<b>High Priority Area:</b> {info['high_ha']:,.1f} ha &middot; "
                    f"<b>Moderate Priority Area:</b> {info['moderate_ha']:,.1f} ha</p>"
                )
                self.status_label.setText(f"Updated suitability layer '{pm['title']}' ({info['high_ha']:,.1f} ha high priority).")
            self.refresh_layer_dependent_combos()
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

    def _on_export_dpr_report(self):
        blk_title = self._active_block["block"].replace("_", " ").title() if self._active_block else "Landscape"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export DPR / Gram Sabha Landscape Report", f"corestack_{blk_title.lower()}_report.html", "HTML (*.html)"
        )
        if not path:
            return
        sections = [
            "<html><head><meta charset='utf-8'><title>CoRE Stack Landscape Report</title></head>"
            "<body style='font-family:sans-serif;max-width:860px;margin:20px auto;color:#1e293b;'>",
            f"<h1 style='color:#0f4c5c;border-bottom:2px solid #0f766e;'>CoRE Stack Landscape Planning Report — {html_lib.escape(blk_title)}</h1>",
        ]
        if self._last_stress_summary:
            tc = self._last_stress_summary["tier_counts"]
            st = self._last_stress_summary["stress_totals"]
            sections.append(
                f"<h2>Watershed Stress &amp; Opportunity Diagnostic ({self._last_stress_summary['total_mws']} MWS)</h2>"
                f"<p>Critical: <b>{tc['Critical']}</b> · High: <b>{tc['High']}</b> · Moderate: <b>{tc['Moderate']}</b> · Stable: <b>{tc['Stable']}</b><br/>"
                f"GW Stress: {st['gw_stress']} · Drought: {st['drought_stress']} · Rainfed Risk: {st['irrigation_risk']} · Pond Rejuv: {st['waterbody_rejuv_mws']}</p>"
            )
        if self._last_aoi_summary:
            sections.append(render_aoi_breakdown_html(self._last_aoi_summary))
        if self._last_indicator_info:
            sections.append(render_indicator_explorer_html(self._last_indicator_info))
        if self._last_inspect_result:
            sections.append(render_inspector_html(self._last_inspect_result))
        sections.append(
            "<p style='font-size:11px;color:#64748b;margin-top:24px;'>Generated with CoRE Stack Explorer for QGIS "
            "(https://core-stack.org · CC-BY-4.0 / CC-BY-SA-4.0 · Primary data governed by village Gram Sabhas).</p></body></html>"
        )
        try:
            Path(path).write_text("\n".join(sections), encoding="utf-8")
            # Write companion CSV summary if stress layer is loaded
            if self._last_stress_layer_id:
                lyr = QgsProject.instance().mapLayer(self._last_stress_layer_id)
                if isinstance(lyr, QgsVectorLayer):
                    csv_path = Path(path).with_suffix(".csv")
                    fnames = [f.name() for f in lyr.fields()]
                    with csv_path.open("w", encoding="utf-8", newline="") as cf:
                        w = csv.writer(cf)
                        w.writerow(fnames)
                        for feat in lyr.getFeatures():
                            w.writerow(feat.attributes())
            self.status_label.setText(f"Exported DPR report to {path}")
        except OSError as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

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
    # Layers Tab Population, Live Sync, Manifests & Zero-Duplicate Loading
    # ==================================================================

    def _populate_state_dropdown(self, preserve_block: Optional[Dict[str, Any]] = None):
        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        states = sorted({b["state"] for b in self._plugin.stac_index.get("blocks") or []})
        for st in states:
            self.state_combo.addItem(st.replace("_", " ").title(), st)
        if preserve_block and preserve_block.get("state"):
            for i in range(self.state_combo.count()):
                if self.state_combo.itemData(i) == preserve_block["state"]:
                    self.state_combo.setCurrentIndex(i)
                    break
        self.state_combo.blockSignals(False)
        if states:
            self._on_state_changed(preserve_block=preserve_block)

    def _on_state_changed(self, _idx=None, *, preserve_block: Optional[Dict[str, Any]] = None):
        st = self.state_combo.currentData()
        self.district_combo.blockSignals(True)
        self.district_combo.clear()
        districts = sorted(
            {b["district"] for b in self._plugin.stac_index.get("blocks") or [] if b["state"] == st}
        )
        for dt in districts:
            self.district_combo.addItem(dt.replace("_", " ").title(), dt)
        if preserve_block and preserve_block.get("district"):
            for i in range(self.district_combo.count()):
                if self.district_combo.itemData(i) == preserve_block["district"]:
                    self.district_combo.setCurrentIndex(i)
                    break
        self.district_combo.blockSignals(False)
        if districts:
            self._on_district_changed(preserve_block=preserve_block)

    def _on_district_changed(self, _idx=None, *, preserve_block: Optional[Dict[str, Any]] = None):
        st = self.state_combo.currentData()
        dt = self.district_combo.currentData()
        self.block_combo.blockSignals(True)
        self.block_combo.clear()
        blocks = [
            b for b in self._plugin.stac_index.get("blocks") or []
            if b["state"] == st and b["district"] == dt
        ]
        for b in blocks:
            cnt = b.get("item_count") or 0
            cnt_txt = f" ({cnt} layers)" if cnt > 0 else " (Live STAC)"
            self.block_combo.addItem(f"{b['block'].replace('_', ' ').title()}{cnt_txt}", b)
        if preserve_block and preserve_block.get("block"):
            for i in range(self.block_combo.count()):
                data = self.block_combo.itemData(i)
                if isinstance(data, dict) and data.get("block") == preserve_block["block"]:
                    self.block_combo.setCurrentIndex(i)
                    break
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
            cnt = col.get("item_count") or 0
            cnt_txt = f" ({cnt} layers)" if cnt > 0 else ""
            self.pan_india_combo.addItem(f"{col.get('title') or col.get('id')}{cnt_txt}", col)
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

    def load_block_collection(self, block_rec: Dict[str, Any], *, refresh_live: bool = False):
        self._active_block = block_rec
        self._update_active_block_banner()

        def _fetch():
            return self._plugin.stac_client.fetch_block_collection(
                block_rec["collection_url"],
                state=block_rec["state"],
                district=block_rec["district"],
                block=block_rec["block"],
                api_collection_id=block_rec.get("api_collection_id", ""),
                metadata_registry=self._plugin.metadata_registry,
                use_cache=not refresh_live,
                include_api_union=refresh_live,
            )

        def _ok(res):
            _, series_list = res
            self._active_series = series_list
            self._populate_theme_and_year_filters(series_list)
            self._refresh_layer_list_widget()
            self.status_label.setText(
                f"{block_rec['block'].replace('_', ' ').title()}: {len(series_list)} CoRE Stack layer families ready."
            )

        msg = (
            f"Checking CoRE Stack live for new layers in {block_rec['block'].title()}..."
            if refresh_live
            else f"Loading layer list for {block_rec['block'].title()}..."
        )
        self._run_async(msg, _fetch, _ok)

    def _on_force_refresh_active_collection(self):
        if self._active_block:
            self.load_block_collection(self._active_block, refresh_live=True)
        else:
            self._on_pan_india_changed(refresh_live=True)

    def _on_pan_india_changed(self, _idx=None, *, refresh_live: bool = False):
        col = self.pan_india_combo.currentData()
        if not isinstance(col, dict):
            return
        self._active_block = None
        self._update_active_block_banner()

        def _fetch():
            return self._plugin.stac_client.fetch_block_collection(
                col["collection_url"],
                metadata_registry=self._plugin.metadata_registry,
                use_cache=not refresh_live,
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

    def _series_status_badge(self, ser: StacLayerSeries, year_sel: str = "latest") -> Tuple[str, str]:
        """Return (short_tag, html_pill) showing On Map / Cached / Will Download status."""
        ref = ser.items_by_year.get(year_sel) if year_sel not in ("latest", "all") else ser.latest_item()
        ref = ref or ser.latest_item()
        scope_id = self._active_scope_id()
        loaded = self._plugin.find_loaded_corestack_layer(
            item_url=ref.href,
            item_id=ref.item_id,
            scope_id=scope_id,
            layer_key=ser.layer_key,
            year=ref.year or "",
        )
        if loaded is not None:
            return ("✓ On Map", "<span style='background:#16a34a;color:#fff;padding:0 4px;border-radius:3px;font-size:9.5px;'>✓ On Map</span>")
        is_cached, sz = self._plugin.stac_client.cached_info_for_ref(ref)
        if is_cached:
            return (f"● Cached {_fmt_mb(sz)}", f"<span style='background:#0f766e;color:#fff;padding:0 4px;border-radius:3px;font-size:9.5px;'>● Cached ({_fmt_mb(sz)})</span>")
        return ("", "<span style='background:#0284c7;color:#fff;padding:0 4px;border-radius:3px;font-size:9.5px;'>↓ Will Download</span>")

    def _refresh_layer_list_widget(self):
        self.layers_list.clear()
        theme_filt = self.theme_filter_combo.currentData() or ""
        text_filt = self.layer_filter_input.text().strip().lower()
        yr_sel = self.year_combo.currentData() or "latest"
        for ser in self._active_series:
            if theme_filt and ser.theme != theme_filt:
                continue
            if text_filt and text_filt not in ser.display_name.lower() and text_filt not in ser.layer_key.lower() and text_filt not in ser.theme.lower():
                continue
            yrs = ser.sorted_years()
            yr_badge = f" [{yrs[-1]}–{yrs[0]}]" if len(yrs) > 1 else (f" [{yrs[0]}]" if yrs else "")
            type_tag = "Raster" if ser.layer_type == "raster" else "Vector"
            status_tag, _ = self._series_status_badge(ser, yr_sel)
            prefix = f"[{status_tag}] " if status_tag else ""
            item = QListWidgetItem(f"{prefix}{ser.display_name}{yr_badge}  ({type_tag} · {ser.theme})")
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
            rows = []
            for s in matched:
                _, pill = self._series_status_badge(s, "latest")
                rows.append(f"<li>{html_lib.escape(s.display_name)} &nbsp;{pill}</li>")
            self.item_info_browser.setHtml(
                f"<h4 style='margin:0 0 3px 0;color:#0f4c5c;'>{html_lib.escape(bundle.title)}</h4>"
                f"<p style='font-size:11px;margin:0 0 4px 0;'>{html_lib.escape(bundle.rubric)}</p>"
                f"<div style='font-size:11px;'><b>Bundle Download Manifest ({len(matched)}/{len(bundle.layer_keys)} available):</b>"
                f"<ul style='margin:3px 0 0 16px;padding:0;'>{''.join(rows)}</ul></div>"
            )

    def _on_load_bundle(self):
        bundle = get_methodology_bundle(self.bundle_combo.currentData())
        if not bundle or not self._active_series:
            return
        matched, _ = match_bundle_to_block_series(bundle, self._active_series)
        if not matched:
            self.status_label.setText(f"No layers from '{bundle.title}' available in this block yet.")
            return
        blk_title = self._active_block["block"].replace("_", " ").title() if self._active_block else "CoRE Stack"
        self._download_and_add_series(
            matched, "latest", None, False, f"{blk_title} — {bundle.title}", scope_id=self._active_scope_id()
        )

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

            _, pill = self._series_status_badge(ser, yr_sel)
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
                f"<h4 style='margin:0 0 3px 0;color:#0f4c5c;'>{html_lib.escape(item.title)} &nbsp;{pill}</h4>"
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
            f"{self._active_block['block'].replace('_', ' ').title()} ({self._active_block['district'].replace('_', ' ').title()})"
            if self._active_block
            else "Pan-India"
        )
        self._download_and_add_series(
            series_list, year_sel, clip_bbox, prefer_wms, grp, scope_id=self._active_scope_id()
        )

    def _download_and_add_series(
        self,
        series_list: List[StacLayerSeries],
        year_sel: str,
        clip_bbox: Optional[Tuple[float, float, float, float]],
        prefer_wms: bool,
        group_label: str,
        *,
        scope_id: str = "",
    ):
        force_reload = self.force_reload_cb.isChecked()
        # Expand refs on main thread so we can skip already-loaded QGIS layers BEFORE touching the network!
        planned: List[Tuple[StacLayerSeries, Any]] = []
        already_loaded: List[Tuple[StacLayerSeries, Any, Any]] = []
        for ser in series_list:
            if year_sel == "all":
                refs = [ser.items_by_year[y] for y in ser.sorted_years()] or [ser.latest_item()]
            elif year_sel != "latest" and year_sel in ser.items_by_year:
                refs = [ser.items_by_year[year_sel]]
            else:
                refs = [ser.latest_item()]
            for ref in refs:
                if not force_reload:
                    existing = self._plugin.find_loaded_corestack_layer(
                        item_url=ref.href,
                        item_id=ref.item_id,
                        scope_id=scope_id,
                        layer_key=ser.layer_key,
                        year=ref.year or "",
                        prefer_wms=prefer_wms and ser.layer_type == "raster",
                    )
                    if existing is not None:
                        already_loaded.append((ser, ref, existing))
                        continue
                planned.append((ser, ref))

        reused_pre = 0
        for ser, ref, existing in already_loaded:
            self._plugin._reveal_layer_in_tree(existing)
            self._plugin.stac_client.record_activity(
                action="reused_map",
                label=ref.title or ser.display_name,
                layer_key=ser.layer_key,
                scope=scope_id or group_label,
                url=ref.href,
            )
            reused_pre += 1

        if not planned:
            self._refresh_downloads_ledger_ui()
            self._refresh_layer_list_widget()
            self.status_label.setText(
                f"All {reused_pre} layer(s) are already on the map (reused with 0 downloads). Check 'Force reload' to replace."
            )
            return

        total_n = len(planned)

        def _download_worker(emit_prog):
            prepared = []
            cache_hits = 0
            net_dls = 0
            for idx, (ser, ref) in enumerate(planned, start=1):
                emit_prog(idx - 1, total_n, f"Preparing ({idx}/{total_n}): {ref.title or ser.display_name}...")
                item = self._plugin.stac_client.fetch_item(ref.href, use_cache=not force_reload)
                if not item.is_direct_loadable:
                    continue
                if prefer_wms and item.is_raster:
                    data_path = None
                else:
                    was_cached = (not force_reload) and (
                        self._plugin.stac_client.is_item_data_cached(item, bbox=clip_bbox) is not None
                    )
                    verb = "Loading cached" if was_cached else "Downloading"
                    emit_prog(idx, total_n, f"{verb} ({idx}/{total_n}): {item.title or ser.display_name}...")
                    data_path = self._plugin.stac_client.download_item_data(
                        item,
                        bbox=clip_bbox,
                        use_cache=not force_reload,
                        layer_key=ser.layer_key,
                        scope=scope_id or group_label,
                    )
                    if was_cached:
                        cache_hits += 1
                    else:
                        net_dls += 1
                fb_style = (self._plugin.metadata_registry.get("layers") or {}).get(ser.layer_key, {}).get("style_file_url", "")
                qml_path = self._plugin.stac_client.download_item_qml(item, fallback_style_url=fb_style, use_cache=not force_reload)
                prepared.append((ser, ref.year, item, data_path, qml_path))
            return prepared, cache_hits, net_dls

        def _on_ready(res):
            prepared, cache_hits, net_dls = res
            added = replaced = reused_post = 0
            for ser, yr, item, data_path, qml_path in prepared:
                out = self._plugin.add_prepared_stac_layer(
                    item=item,
                    data_path=data_path,
                    qml_path=qml_path,
                    layer_key=ser.layer_key,
                    theme=ser.theme,
                    group_label=group_label,
                    year=yr,
                    scope_id=scope_id,
                    prefer_wms=prefer_wms,
                    force_reload=force_reload,
                )
                st = out.get("status")
                if st == "added":
                    added += 1
                elif st == "replaced":
                    replaced += 1
                elif st == "reused":
                    reused_post += 1
            total_reused = reused_pre + reused_post
            self._refresh_layer_list_widget()
            self.refresh_layer_dependent_combos()
            parts = []
            if added:
                parts.append(f"added {added} new ({cache_hits} cached, {net_dls} downloaded)")
            if replaced:
                parts.append(f"reloaded {replaced}")
            if total_reused:
                parts.append(f"reused {total_reused} already on map")
            self.status_label.setText(f"Done: {'; '.join(parts) or 'no loadable layers'}.")

        self._run_async(
            f"Loading {total_n} layer(s) for '{group_label}'...",
            _download_worker,
            _on_ready,
            takes_progress=True,
        )

    # ==================================================================
    # Settings & Live Auto-Sync Handlers
    # ==================================================================

    def _format_cache_info(self) -> str:
        c = self._plugin.stac_index.get("counts") or {}
        mb = self._plugin.stac_client.cache_size_bytes() / (1024.0 * 1024.0)
        synced = self._plugin.stac_index.get("synced_at") or "bundled snapshot"
        return (
            f"Indexed Landscapes: {c.get('states', 0)} states, {c.get('districts', 0)} districts, "
            f"{c.get('blocks', 0)} blocks, {c.get('pan_india_collections', 0)} Pan-India themes (synced: {synced}).\n"
            f"Local cache: {self._plugin.stac_client.cache_dir} ({mb:.2f} MB)"
        )

    def _on_save_stac_urls(self):
        p = self.primary_stac_input.text().strip() or DEFAULT_STAC_ROOT_URL
        m = self.mirror_stac_input.text().strip() or MIRROR_STAC_ROOT_URL
        a = self.api_stac_input.text().strip() or DEFAULT_STAC_API_URL
        self._plugin.update_stac_urls(p, m, a)
        self.status_label.setText(f"Saved data catalog endpoints ({a}).")

    def _sync_live_catalog_silently(self):
        cur_blk = self._active_block

        def _sync():
            idx = self._plugin.stac_client.sync_live_collections_fast(self._plugin.stac_index)
            if (idx.get("counts") or {}).get("blocks", 0) >= (self._plugin.stac_index.get("counts") or {}).get("blocks", 0):
                save_user_stac_catalog_index(idx, cache_dir=self._plugin.stac_client.cache_dir)
            return idx

        def _ok(idx):
            old_n = (self._plugin.stac_index.get("counts") or {}).get("blocks", 0)
            new_n = (idx.get("counts") or {}).get("blocks", 0)
            if new_n >= old_n:
                self._plugin.stac_index = idx
                if new_n > old_n:
                    self._populate_state_dropdown(preserve_block=cur_blk)
                    self._populate_pan_india_dropdown()
                    self.status_label.setText(
                        f"Live catalog updated: {new_n} blocks available (+{new_n - old_n} newly published)."
                    )
                self.cache_info_label.setText(self._format_cache_info())

        self._run_async("Syncing live catalog...", _sync, _ok, silent=True)

    def _on_fast_sync_live_catalog(self):
        cur_blk = self._active_block

        def _sync():
            idx = self._plugin.stac_client.sync_live_collections_fast(self._plugin.stac_index)
            save_user_stac_catalog_index(idx, cache_dir=self._plugin.stac_client.cache_dir)
            return idx

        def _ok(idx):
            self._plugin.stac_index = idx
            self._populate_state_dropdown(preserve_block=cur_blk)
            self._populate_pan_india_dropdown()
            self.cache_info_label.setText(self._format_cache_info())
            self.status_label.setText(
                f"Synced live catalog: {idx['counts']['blocks']} blocks across {idx['counts']['states']} states."
            )

        self._run_async("Syncing newly published blocks & themes from CoRE Stack...", _sync, _ok)

    def _on_open_cache_folder(self):
        cdir = self._plugin.stac_client.cache_dir
        cdir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(cdir)) if hasattr(QUrl, "fromLocalFile") else QUrl(str(cdir)))

    def _on_clear_cache(self):
        res = self._plugin.stac_client.clear_cache_detailed()
        self.cache_info_label.setText(self._format_cache_info())
        self._refresh_layer_list_widget()
        locked_note = f" ({res['locked_files']} currently open in QGIS were kept)" if res["locked_files"] else ""
        self.status_label.setText(
            f"Cleared {res['removed_files']} cached file(s) ({_fmt_mb(res['freed_bytes'])} freed){locked_note}."
        )
