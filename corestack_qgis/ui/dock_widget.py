"""4-Tab Intuitive CoRE Stack STAC Explorer, Methodologies, Dossier & Settings DockWidget.

Thread-safety rule: ALL network/STAC I/O runs inside QThread worker objects;
QgsProject / QgsVectorLayer / QgsRasterLayer mutations execute ONLY on the main GUI thread.
"""

from __future__ import annotations

import html as html_lib
import json
from typing import Any, Callable, Dict, List, Optional, Tuple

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
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core import (
    DEFAULT_STAC_ROOT_URL,
    GUIDED_METHODOLOGY_BUNDLES,
    MIRROR_STAC_ROOT_URL,
    ParsedStacItem,
    StacLayerSeries,
    build_stac_place_dossier,
    dossier_to_csv,
    dossier_to_geojson,
    dossier_to_html,
    get_methodology_bundle,
    match_bundle_to_block_series,
    resolve_location_code,
    resolve_stacd_lineage,
    save_user_stac_catalog_index,
    search_stac_index,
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
    """Generic background QThread delivering pure-Python results safely to the main Qt thread."""

    finishedOk = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            result = self._fn()
            self.finishedOk.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class CoreStackDockWidget(QDockWidget):
    """4-tab CoRE Stack STAC Explorer & Methodologies dock panel."""

    def __init__(self, plugin, parent=None):
        super().__init__("CoRE Stack STAC Explorer", parent)
        self._plugin = plugin
        self.setObjectName("CoreStackStacExplorerDock")
        self._workers: List[_BackgroundWorker] = []

        self._active_block: Optional[Dict[str, Any]] = None
        self._active_series: List[StacLayerSeries] = []
        self._active_item: Optional[ParsedStacItem] = None
        self._active_dossier: Optional[Dict[str, Any]] = None

        root = QWidget(self)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(6)

        self.tabs = QTabWidget(root)
        main_layout.addWidget(self.tabs, 1)

        self._build_tab_explore()
        self._build_tab_methodologies()
        self._build_tab_dossier()
        self._build_tab_settings()

        # Footer progress & status bar
        self.progress_bar = QProgressBar(root)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.hide()
        main_layout.addWidget(self.progress_bar)

        self.status_label = QLabel(
            f"Ready — STAC Direct ({self._plugin.stac_index.get('counts', {}).get('blocks', 0)} blocks across "
            f"{self._plugin.stac_index.get('counts', {}).get('states', 0)} states)",
            root,
        )
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)

        self.setWidget(root)
        self._populate_state_dropdown()
        self._populate_pan_india_dropdown()
        self._populate_methodologies_ui()

    # ------------------------------------------------------------------
    # Thread runner helper
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Tab 1: Explore & Load STAC Layers
    # ------------------------------------------------------------------

    def _build_tab_explore(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        # Omnibox search
        search_row = QHBoxLayout()
        self.omnibox = QLineEdit(tab)
        self.omnibox.setPlaceholderText("Search 9 Indic scripts, tehsil, DIGIPIN, Plus Code, CS-*, or layer...")
        self.omnibox.returnPressed.connect(self._on_omnibox_search)
        self.scope_combo = QComboBox(tab)
        self.scope_combo.addItem("Smart", "auto")
        self.scope_combo.addItem("In View", "view")
        self.scope_combo.addItem("All India", "india")
        self.search_btn = QPushButton("Search", tab)
        self.search_btn.clicked.connect(self._on_omnibox_search)
        search_row.addWidget(self.omnibox, 1)
        search_row.addWidget(self.scope_combo)
        search_row.addWidget(self.search_btn)
        lay.addLayout(search_row)

        self.search_results_list = QListWidget(tab)
        self.search_results_list.setMaximumHeight(110)
        self.search_results_list.hide()
        self.search_results_list.itemClicked.connect(self._on_search_result_clicked)
        lay.addWidget(self.search_results_list)

        # Catalog Mode: Tehsil-Wise vs Pan-India
        mode_row = QHBoxLayout()
        self.catalog_mode_combo = QComboBox(tab)
        self.catalog_mode_combo.addItem("Tehsil-Wise STAC (State -> District -> Block)", "tehsil")
        self.catalog_mode_combo.addItem("Pan-India STAC Collections (23 themes)", "pan_india")
        self.catalog_mode_combo.currentIndexChanged.connect(self._on_catalog_mode_changed)
        mode_row.addWidget(QLabel("Catalog:", tab))
        mode_row.addWidget(self.catalog_mode_combo, 1)
        lay.addLayout(mode_row)

        # Cascading State -> District -> Block selectors
        self.tehsil_group = QGroupBox("Select Tehsil / Block from STAC", tab)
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

        # Pan-India collection selector
        self.pan_india_group = QGroupBox("Pan-India STAC Collection", tab)
        pf = QFormLayout(self.pan_india_group)
        self.pan_india_combo = QComboBox(self.pan_india_group)
        self.pan_india_combo.currentIndexChanged.connect(self._on_pan_india_changed)
        pf.addRow("Collection:", self.pan_india_combo)
        self.pan_india_group.hide()
        lay.addWidget(self.pan_india_group)

        # Theme & text filter + year selector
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

        # Layers list
        self.layers_list = QListWidget(tab)
        self.layers_list.setSelectionMode(EXTENDED_SELECTION)
        self.layers_list.currentItemChanged.connect(self._on_layer_highlighted)
        lay.addWidget(self.layers_list, 2)

        # Load controls
        opts_row = QHBoxLayout()
        self.clip_canvas_cb = QCheckBox("Clip vectors to canvas", tab)
        self.wms_preview_cb = QCheckBox("Fast WMS preview (rasters)", tab)
        opts_row.addWidget(self.clip_canvas_cb)
        opts_row.addWidget(self.wms_preview_cb)
        lay.addLayout(opts_row)

        btn_row = QHBoxLayout()
        self.load_selected_btn = QPushButton("Load Checked / Selected into QGIS (Auto-Styled)", tab)
        self.load_selected_btn.clicked.connect(self._on_load_selected_layers)
        self.zoom_block_btn = QPushButton("Zoom to Block", tab)
        self.zoom_block_btn.clicked.connect(self._on_zoom_active_block)
        btn_row.addWidget(self.load_selected_btn, 1)
        btn_row.addWidget(self.zoom_block_btn)
        lay.addLayout(btn_row)

        # STAC Item Inspector (Thumbnail + Methodology Description + Schema/Legend)
        insp_box = QGroupBox("STAC Metadata, Methodology & Preview", tab)
        insp_lay = QVBoxLayout(insp_box)
        self.thumb_label = QLabel(insp_box)
        self.thumb_label.setMaximumHeight(110)
        self.thumb_label.hide()
        self.item_info_browser = QTextBrowser(insp_box)
        self.item_info_browser.setOpenExternalLinks(True)
        self.item_info_browser.setMinimumHeight(130)
        self.item_info_browser.setHtml(
            "<p style='color:#64748b;'>Select any STAC layer above to inspect its live methodology "
            "description, STAC thumbnail, classification legend, or vector column schema.</p>"
        )
        self.open_source_btn = QPushButton("Open / Copy Pan-India GEE or Source Link", insp_box)
        self.open_source_btn.hide()
        self.open_source_btn.clicked.connect(self._on_open_external_asset)
        insp_lay.addWidget(self.thumb_label)
        insp_lay.addWidget(self.item_info_browser)
        insp_lay.addWidget(self.open_source_btn)
        lay.addWidget(insp_box, 1)

        self.tabs.addTab(tab, "Explore STAC")

    # ------------------------------------------------------------------
    # Tab 2: Guided NRM Methodologies & STACD Pipelines
    # ------------------------------------------------------------------

    def _build_tab_methodologies(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        bundle_box = QGroupBox("Guided NRM Methodology Bundles (1-Click Cartographic Stack)", tab)
        bl = QVBoxLayout(bundle_box)
        self.bundle_combo = QComboBox(bundle_box)
        for b in GUIDED_METHODOLOGY_BUNDLES:
            self.bundle_combo.addItem(b.title, b.id)
        self.bundle_combo.currentIndexChanged.connect(self._on_bundle_selected)
        self.bundle_browser = QTextBrowser(bundle_box)
        self.bundle_browser.setOpenExternalLinks(True)
        self.bundle_browser.setMaximumHeight(175)
        self.load_bundle_btn = QPushButton("Load Complete Methodology Bundle into QGIS", bundle_box)
        self.load_bundle_btn.clicked.connect(self._on_load_bundle)
        bl.addWidget(self.bundle_combo)
        bl.addWidget(self.bundle_browser)
        bl.addWidget(self.load_bundle_btn)
        lay.addWidget(bundle_box)

        dag_box = QGroupBox("STACD Pipeline & Methodology Lineage Explorer", tab)
        dl = QVBoxLayout(dag_box)
        self.dag_combo = QComboBox(dag_box)
        self.dag_combo.currentIndexChanged.connect(self._on_dag_changed)
        self.dag_node_list = QListWidget(dag_box)
        self.dag_node_list.setMaximumHeight(130)
        self.dag_node_list.currentItemChanged.connect(self._on_dag_node_selected)
        self.dag_lineage_browser = QTextBrowser(dag_box)
        self.dag_lineage_browser.setOpenExternalLinks(True)
        self.load_dag_output_btn = QPushButton("Load This Pipeline's Output Layer from STAC", dag_box)
        self.load_dag_output_btn.setEnabled(False)
        self.load_dag_output_btn.clicked.connect(self._on_load_dag_output)
        dl.addWidget(self.dag_combo)
        dl.addWidget(self.dag_node_list)
        dl.addWidget(self.dag_lineage_browser)
        dl.addWidget(self.load_dag_output_btn)
        lay.addWidget(dag_box, 1)

        self.tabs.addTab(tab, "Methodologies")

    # ------------------------------------------------------------------
    # Tab 3: Click-to-Inspect Place & MWS Dossier
    # ------------------------------------------------------------------

    def _build_tab_dossier(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(6)

        row1 = QHBoxLayout()
        self.dossier_input = QLineEdit(tab)
        self.dossier_input.setPlaceholderText("Enter DIGIPIN, Plus Code, CS-MWS:..., lat,lon, or place name...")
        self.dossier_input.returnPressed.connect(self._on_dossier_query)
        self.dossier_go_btn = QPushButton("Build Dossier", tab)
        self.dossier_go_btn.clicked.connect(self._on_dossier_query)
        row1.addWidget(self.dossier_input, 1)
        row1.addWidget(self.dossier_go_btn)
        lay.addLayout(row1)

        self.map_click_btn = QPushButton("Click Anywhere on Map for STAC Place & MWS Dossier", tab)
        self.map_click_btn.setCheckable(True)
        self.map_click_btn.toggled.connect(self._plugin.set_inspect_tool_active)
        lay.addWidget(self.map_click_btn)

        self.dossier_browser = QTextBrowser(tab)
        self.dossier_browser.setOpenExternalLinks(True)
        self.dossier_browser.setHtml(
            "<p style='color:#64748b;'>Click on the map or enter any Indian location, DIGIPIN, "
            "or Plus Code above to sample live CoRE Stack STAC watershed &amp; village indicators "
            "with human-readable column names and units.</p>"
        )
        lay.addWidget(self.dossier_browser, 1)

        act_row = QHBoxLayout()
        self.dossier_load_blk_btn = QPushButton("Open Block in Explorer", tab)
        self.dossier_load_blk_btn.setEnabled(False)
        self.dossier_load_blk_btn.clicked.connect(self._on_dossier_open_block)
        self.dossier_csv_btn = QPushButton("Export CSV", tab)
        self.dossier_csv_btn.setEnabled(False)
        self.dossier_csv_btn.clicked.connect(lambda: self._on_export_dossier("csv"))
        self.dossier_geojson_btn = QPushButton("Export GeoJSON", tab)
        self.dossier_geojson_btn.setEnabled(False)
        self.dossier_geojson_btn.clicked.connect(lambda: self._on_export_dossier("geojson"))
        self.dossier_html_btn = QPushButton("Export HTML", tab)
        self.dossier_html_btn.setEnabled(False)
        self.dossier_html_btn.clicked.connect(lambda: self._on_export_dossier("html"))
        act_row.addWidget(self.dossier_load_blk_btn)
        act_row.addWidget(self.dossier_csv_btn)
        act_row.addWidget(self.dossier_geojson_btn)
        act_row.addWidget(self.dossier_html_btn)
        lay.addLayout(act_row)

        self.tabs.addTab(tab, "Place Dossier")

    # ------------------------------------------------------------------
    # Tab 4: Settings & STAC Cache
    # ------------------------------------------------------------------

    def _build_tab_settings(self):
        tab = QWidget(self.tabs)
        lay = QVBoxLayout(tab)
        lay.setSpacing(8)

        cfg_box = QGroupBox("Public STAC Catalog Endpoints (Zero Backend Required)", tab)
        cf = QFormLayout(cfg_box)
        self.primary_stac_input = QLineEdit(self._plugin.stac_client.primary_root_url, cfg_box)
        self.mirror_stac_input = QLineEdit(self._plugin.stac_client.mirror_root_url, cfg_box)
        save_btn = QPushButton("Save STAC URLs", cfg_box)
        save_btn.clicked.connect(self._on_save_stac_urls)
        cf.addRow("Primary STAC Root:", self.primary_stac_input)
        cf.addRow("Mirror STAC Root:", self.mirror_stac_input)
        cf.addRow(save_btn)
        lay.addWidget(cfg_box)

        idx_box = QGroupBox("Live STAC Index & Local Disk Cache", tab)
        il = QVBoxLayout(idx_box)
        self.cache_info_label = QLabel(self._format_cache_info(), idx_box)
        self.cache_info_label.setWordWrap(True)
        refresh_idx_btn = QPushButton("Refresh Spatial Index from Live STAC Catalog", idx_box)
        refresh_idx_btn.clicked.connect(self._on_refresh_live_stac_index)
        clear_cache_btn = QPushButton("Clear Local STAC Download Cache", idx_box)
        clear_cache_btn.clicked.connect(self._on_clear_cache)
        il.addWidget(self.cache_info_label)
        il.addWidget(refresh_idx_btn)
        il.addWidget(clear_cache_btn)
        lay.addWidget(idx_box)

        gov_box = QGroupBox("Licensing & Community Data Governance", tab)
        gl = QVBoxLayout(gov_box)
        gov_text = QLabel(
            "All layers and schemas are fetched directly from CoRE Stack's open STAC catalog "
            "(https://catalog.stac.core-stack.org/). Secondary datasets are published under "
            "CC-BY-4.0 / CC-BY-SA-4.0; CoRE Stack software is AGPL-3.0. Primary community "
            "datasets (Commons Connect / NRM demands) belong to village Gram Sabhas — please "
            "respect community consent and stewardship guidelines.",
            gov_box,
        )
        gov_text.setWordWrap(True)
        gl.addWidget(gov_text)
        lay.addWidget(gov_box)
        lay.addStretch(1)

        self.tabs.addTab(tab, "Settings")

    # ------------------------------------------------------------------
    # State / District / Block / Pan-India population & selection
    # ------------------------------------------------------------------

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
            b
            for b in self._plugin.stac_index.get("blocks") or []
            if b["state"] == st and b["district"] == dt
        ]
        for b in blocks:
            self.block_combo.addItem(
                f"{b['block'].replace('_', ' ').title()} ({b.get('item_count', 0)} items)", b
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
                f"{col.get('title') or col.get('id')} ({col.get('item_count', 0)} items)", col
            )
        self.pan_india_combo.blockSignals(False)

    def _on_catalog_mode_changed(self):
        mode = self.catalog_mode_combo.currentData()
        if mode == "pan_india":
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
            self._on_bundle_selected()
            self.status_label.setText(
                f"Loaded STAC collection for {block_rec['block'].title()} "
                f"({len(series_list)} layer families)"
            )

        self._run_async(f"Fetching STAC collection for {block_rec['block']}...", _fetch, _ok)

    def _on_pan_india_changed(self):
        col = self.pan_india_combo.currentData()
        if not isinstance(col, dict):
            return
        self._active_block = None

        def _fetch():
            return self._plugin.stac_client.fetch_block_collection(
                col["collection_url"],
                metadata_registry=self._plugin.metadata_registry,
            )

        def _ok(res):
            _, series_list = res
            self._active_series = series_list
            self._populate_theme_and_year_filters(series_list)
            self._refresh_layer_list_widget()
            self.status_label.setText(
                f"Loaded Pan-India STAC collection '{col.get('title')}' ({len(series_list)} layer families)"
            )

        self._run_async(f"Fetching Pan-India STAC '{col.get('title')}'...", _fetch, _ok)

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
            yr_badge = f" [{yrs[-1]}..{yrs[0]}]" if len(yrs) > 1 else (f" [{yrs[0]}]" if yrs else "")
            type_tag = "RASTER" if ser.layer_type == "raster" else "VECTOR"
            item = QListWidgetItem(f"[{type_tag}] {ser.display_name}{yr_badge}  ({ser.theme})")
            item.setFlags(item.flags() | ITEM_IS_USER_CHECKABLE)
            item.setCheckState(UNCHECKED)
            item.setData(USER_ROLE, ser)
            self.layers_list.addItem(item)

    # ------------------------------------------------------------------
    # Omnibox search
    # ------------------------------------------------------------------

    def _on_omnibox_search(self):
        q = self.omnibox.text().strip()
        if not q:
            self.search_results_list.hide()
            return
        self.search_results_list.clear()

        code_hit = resolve_location_code(q, ref_lon_lat=self._plugin.canvas_wgs84_center())
        if code_hit is not None:
            li = QListWidgetItem(f"[CODE] {code_hit.label} — {code_hit.cs_handle}")
            li.setData(USER_ROLE, {"kind": "code", "hit": code_hit})
            self.search_results_list.addItem(li)

        scope = self.scope_combo.currentData() or "auto"
        hits = search_stac_index(
            q,
            self._plugin.stac_index,
            self._plugin.metadata_registry,
            view_bbox=self._plugin.canvas_wgs84_bbox(),
            scope=scope,
            limit=15,
        )
        for h in hits:
            badge = " [IN VIEW]" if h.in_view else ""
            li = QListWidgetItem(f"{h.title}{badge} — {h.subtitle}")
            li.setData(USER_ROLE, {"kind": h.kind, "hit": h})
            self.search_results_list.addItem(li)

        self.search_results_list.setVisible(self.search_results_list.count() > 0)
        self.status_label.setText(f"Found {self.search_results_list.count()} STAC search match(es) for '{q}'")

    def _on_search_result_clicked(self, list_item: QListWidgetItem):
        data = list_item.data(USER_ROLE) or {}
        kind = data.get("kind")
        hit = data.get("hit")
        if kind == "code" and hit is not None:
            self._plugin.focus_wgs84_bbox(hit.bbox)
            self.run_dossier_for_latlon(hit.lat, hit.lon)
        elif kind == "block" and hit is not None:
            if hit.bbox:
                self._plugin.focus_wgs84_bbox(hit.bbox)
            self.select_block_record(hit.payload)
        elif kind == "pan_india" and hit is not None:
            self.select_pan_india_collection(hit.payload)
        elif kind == "layer" and hit is not None:
            self.layer_filter_input.setText(hit.title)
        self.search_results_list.hide()

    # ------------------------------------------------------------------
    # STAC Item inspection & layer loading
    # ------------------------------------------------------------------

    def _on_layer_highlighted(self, current: Optional[QListWidgetItem], _prev=None):
        if current is None:
            return
        ser: Optional[StacLayerSeries] = current.data(USER_ROLE)
        if ser is None:
            return
        year_sel = self.year_combo.currentData() or "latest"
        ref = ser.items_by_year.get(year_sel) if year_sel not in ("latest", "all") else ser.latest_item()
        if ref is None:
            ref = ser.latest_item()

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
                    self.thumb_label.setPixmap(pix.scaled(260, 105, KEEP_ASPECT_RATIO, SMOOTH_TRANSFORMATION))
                    self.thumb_label.show()
                else:
                    self.thumb_label.hide()
            else:
                self.thumb_label.hide()

            meta_bits = []
            if item.gsd:
                meta_bits.append(f"GSD: {item.gsd:g} m")
            meta_bits.append(f"CRS: {item.proj_code}")
            if item.start_datetime:
                meta_bits.append(f"Period: {item.start_datetime[:10]} -> {item.end_datetime[:10]}")
            if item.style_href:
                meta_bits.append("Native QGIS .qml style included")

            extra_html = ""
            if item.classification_classes:
                swatches = []
                for c in item.classification_classes[:14]:
                    ch = str(c.get("color_hint") or "888888").lstrip("#")
                    nm = html_lib.escape(str(c.get("description") or c.get("name") or c.get("value")).replace("_", " "))
                    swatches.append(
                        f"<span style='display:inline-block;margin:1px 4px;'>"
                        f"<span style='background:#{ch};border:1px solid #333;padding:0 5px;'>&nbsp;</span> {nm}</span>"
                    )
                extra_html = f"<p><b>Classes:</b><br/>{''.join(swatches)}</p>"
            elif item.table_columns:
                cols_preview = ", ".join(
                    html_lib.escape(str(c.get("description") or c.get("name")))
                    for c in item.table_columns[:12]
                    if str(c.get("name", "")).lower() != "geom"
                )
                extra_html = f"<p><b>STAC Vector Columns ({len(item.table_columns)}):</b> {cols_preview}</p>"

            desc_html = html_lib.escape(item.description or "No description provided.").replace("\n", "<br/>")
            self.item_info_browser.setHtml(
                f"<h4 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(item.title)}</h4>"
                f"<p style='font-size:11px;color:#475569;margin:0 0 6px 0;'>{' · '.join(meta_bits)}</p>"
                f"<p style='font-size:11px;margin:0 0 6px 0;'>{desc_html}</p>{extra_html}"
            )
            if not item.is_direct_loadable and (item.gee_asset_href or item.drive_link_href):
                self.open_source_btn.show()
            else:
                self.open_source_btn.hide()

        self._run_async(f"Inspecting STAC item '{ser.display_name}'...", _fetch, _ok)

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
        self.status_label.setText(f"Opened & copied STAC source link: {url}")

    def _on_zoom_active_block(self):
        if self._active_block and self._active_block.get("bbox"):
            self._plugin.focus_wgs84_bbox(tuple(self._active_block["bbox"]))

    def _selected_series_from_list(self) -> List[StacLayerSeries]:
        checked: List[StacLayerSeries] = []
        for i in range(self.layers_list.count()):
            li = self.layers_list.item(i)
            if li.checkState() == CHECKED:
                ser = li.data(USER_ROLE)
                if ser is not None:
                    checked.append(ser)
        if checked:
            return checked
        return [li.data(USER_ROLE) for li in self.layers_list.selectedItems() if li.data(USER_ROLE) is not None]

    def _on_load_selected_layers(self):
        series_list = self._selected_series_from_list()
        if not series_list:
            self.status_label.setText("Check or select at least one STAC layer to load.")
            return
        year_sel = self.year_combo.currentData() or "latest"
        clip_bbox = self._plugin.canvas_wgs84_bbox() if self.clip_canvas_cb.isChecked() else None
        prefer_wms = self.wms_preview_cb.isChecked()
        block_label = (
            f"{self._active_block['state'].title()} / {self._active_block['district'].title()} / {self._active_block['block'].title()}"
            if self._active_block
            else "Pan-India"
        )
        self._download_and_add_series(series_list, year_sel, clip_bbox, prefer_wms, block_label)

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
                    data_path = None
                    if not (prefer_wms and item.is_raster):
                        data_path = self._plugin.stac_client.download_item_data(item, bbox=clip_bbox)
                    fallback_style = (self._plugin.metadata_registry.get("layers") or {}).get(
                        ser.layer_key, {}
                    ).get("style_file_url", "")
                    qml_path = self._plugin.stac_client.download_item_qml(item, fallback_style_url=fallback_style)
                    prepared.append((ser, item, data_path, qml_path))
            return prepared

        def _on_ready(prepared):
            added = 0
            for ser, item, data_path, qml_path in prepared:
                ok = self._plugin.add_prepared_stac_layer(
                    item=item,
                    data_path=data_path,
                    qml_path=qml_path,
                    layer_key=ser.layer_key,
                    theme=ser.theme,
                    group_label=group_label,
                    prefer_wms=prefer_wms,
                )
                if ok:
                    added += 1
            self.cache_info_label.setText(self._format_cache_info())
            self.status_label.setText(
                f"Loaded {added} auto-styled STAC layer(s) into QGIS group '{group_label}'."
            )

        self._run_async(
            f"Downloading {len(series_list)} STAC layer(s) + native QML styles...",
            _download_worker,
            _on_ready,
        )

    # ------------------------------------------------------------------
    # Tab 2 handlers: Methodologies & STACD DAG
    # ------------------------------------------------------------------

    def _populate_methodologies_ui(self):
        self._on_bundle_selected()
        self.dag_combo.blockSignals(True)
        self.dag_combo.clear()
        for dag in self._plugin.metadata_registry.get("stacd_dags") or []:
            self.dag_combo.addItem(dag.get("name") or dag.get("id"), dag)
        self.dag_combo.blockSignals(False)
        if self.dag_combo.count() > 0:
            self._on_dag_changed()

    def _on_bundle_selected(self):
        bid = self.bundle_combo.currentData()
        bundle = get_methodology_bundle(bid)
        if bundle is None:
            return
        matched, missing = match_bundle_to_block_series(bundle, self._active_series)
        avail_html = (
            f"<b>Ready in active block ({len(matched)}/{len(bundle.layer_keys)}):</b> "
            + ", ".join(html_lib.escape(s.display_name) for s in matched)
            if self._active_series
            else f"<b>Bundle layers ({len(bundle.layer_keys)}):</b> " + ", ".join(bundle.layer_keys)
        )
        missing_html = (
            f"<br/><span style='color:#64748b;'>Not yet in this STAC block: {', '.join(missing)}</span>"
            if (self._active_series and missing)
            else ""
        )
        self.bundle_browser.setHtml(
            f"<h4 style='margin:0 0 4px 0;color:#0f4c5c;'>{html_lib.escape(bundle.title)}</h4>"
            f"<p style='margin:0 0 6px 0;font-size:11px;'>{html_lib.escape(bundle.rubric)}</p>"
            f"<p style='margin:0 0 4px 0;font-size:11px;'>{avail_html}{missing_html}</p>"
            f"<p style='margin:0;font-size:11px;'><a href='{html_lib.escape(bundle.code_url)}'>View methodology code on GitHub</a></p>"
        )

    def _on_load_bundle(self):
        bid = self.bundle_combo.currentData()
        bundle = get_methodology_bundle(bid)
        if bundle is None or not self._active_series:
            self.status_label.setText("Select a Tehsil/Block in the Explore STAC tab first.")
            return
        matched, _ = match_bundle_to_block_series(bundle, self._active_series)
        if not matched:
            self.status_label.setText(f"None of the layers in '{bundle.title}' are available in this block yet.")
            return
        block_title = self._active_block["block"].title() if self._active_block else "STAC"
        self._download_and_add_series(
            matched,
            year_sel="latest",
            clip_bbox=None,
            prefer_wms=False,
            group_label=f"{block_title} — {bundle.title}",
        )

    def _on_dag_changed(self):
        dag = self.dag_combo.currentData()
        self.dag_node_list.clear()
        if not isinstance(dag, dict):
            return
        for algo in dag.get("algorithms") or []:
            item = QListWidgetItem(f"{algo.get('name')}  ->  {', '.join(algo.get('outputs') or [])}")
            item.setData(USER_ROLE, algo.get("id"))
            self.dag_node_list.addItem(item)

    def _on_dag_node_selected(self, current: Optional[QListWidgetItem], _prev=None):
        if current is None:
            return
        algo_id = current.data(USER_ROLE)
        dags = self._plugin.metadata_registry.get("stacd_dags") or []
        lineage = resolve_stacd_lineage(dags, algo_id)
        if not lineage.get("found"):
            self.load_dag_output_btn.setEnabled(False)
            return
        algo = lineage["algorithm"]
        chain_str = " &rarr; ".join(html_lib.escape(a["id"]) for a in lineage["upstream_chain"])
        down_str = ", ".join(html_lib.escape(a["id"]) for a in lineage["downstream_algorithms"]) or "Terminal output"
        stac_keys = lineage["stac_layer_keys"]
        self._selected_dag_layer_keys = stac_keys
        self.load_dag_output_btn.setEnabled(bool(stac_keys))
        self.dag_lineage_browser.setHtml(
            f"<h4 style='margin:0 0 4px 0;color:#115e59;'>{html_lib.escape(algo['name'])}</h4>"
            f"<p style='font-size:11px;margin:0 0 6px 0;'>{html_lib.escape(algo.get('description', ''))}</p>"
            f"<p style='font-size:11px;margin:0 0 4px 0;'><b>Execution Lineage:</b> {chain_str}</p>"
            f"<p style='font-size:11px;margin:0 0 4px 0;'><b>Inputs:</b> {', '.join(algo.get('inputs') or [])}<br/>"
            f"<b>Outputs:</b> {', '.join(algo.get('outputs') or [])}<br/>"
            f"<b>Downstream Dependents:</b> {down_str}<br/>"
            f"<b>Mapped STAC Layer(s):</b> {', '.join(stac_keys) or 'Intermediate dataset'}</p>"
            f"<p style='font-size:11px;margin:0;'><a href='{html_lib.escape(lineage['code_url'])}'>Open CoRE Stack computing pipelines on GitHub</a></p>"
        )

    def _on_load_dag_output(self):
        keys = getattr(self, "_selected_dag_layer_keys", []) or []
        by_key = {s.layer_key: s for s in self._active_series}
        matched = [by_key[k] for k in keys if k in by_key]
        if not matched:
            self.status_label.setText(
                f"Output layer {keys} is not present in the currently selected STAC block."
            )
            return
        block_title = self._active_block["block"].title() if self._active_block else "STAC"
        self._download_and_add_series(matched, "latest", None, False, f"{block_title} — Pipeline Output")

    # ------------------------------------------------------------------
    # Tab 3 handlers: Place & MWS Dossier
    # ------------------------------------------------------------------

    def _on_dossier_query(self):
        q = self.dossier_input.text().strip()
        if not q:
            return
        self.tabs.setCurrentIndex(2)
        self._run_async(
            f"Assembling STAC Place Dossier for '{q}'...",
            lambda: build_stac_place_dossier(
                self._plugin.stac_client,
                self._plugin.stac_index,
                self._plugin.metadata_registry,
                query=q,
            ),
            self._display_dossier,
        )

    def run_dossier_for_latlon(self, lat: float, lon: float):
        self.tabs.setCurrentIndex(2)
        self.dossier_input.setText(f"{lat:.6f}, {lon:.6f}")
        self._run_async(
            f"Sampling live STAC layers at ({lat:.5f}, {lon:.5f})...",
            lambda: build_stac_place_dossier(
                self._plugin.stac_client,
                self._plugin.stac_index,
                self._plugin.metadata_registry,
                lat=lat,
                lon=lon,
            ),
            self._display_dossier,
        )

    def _display_dossier(self, dossier: Dict[str, Any]):
        self._active_dossier = dossier
        self.dossier_browser.setHtml(dossier_to_html(dossier))
        has_blk = bool(dossier.get("stac_block"))
        self.dossier_load_blk_btn.setEnabled(has_blk)
        self.dossier_csv_btn.setEnabled(True)
        self.dossier_geojson_btn.setEnabled(True)
        self.dossier_html_btn.setEnabled(True)
        loc = dossier.get("location") or {}
        if loc.get("lat") is not None and loc.get("lon") is not None:
            self._plugin.highlight_point_or_bbox(
                (loc["lon"] - 0.004, loc["lat"] - 0.004, loc["lon"] + 0.004, loc["lat"] + 0.004)
            )
        self.status_label.setText(
            f"STAC Dossier ready: {len(dossier.get('sections') or [])} layer section(s) sampled."
        )

    def _on_dossier_open_block(self):
        blk = (self._active_dossier or {}).get("stac_block")
        if not blk:
            return
        match = next(
            (
                b
                for b in self._plugin.stac_index.get("blocks") or []
                if b["collection_url"] == blk["collection_url"]
            ),
            blk,
        )
        self.select_block_record(match)
        if blk.get("bbox"):
            self._plugin.focus_wgs84_bbox(tuple(blk["bbox"]))

    def _on_export_dossier(self, fmt: str):
        if not self._active_dossier:
            return
        ext_map = {"csv": ("CSV (*.csv)", "csv"), "geojson": ("GeoJSON (*.geojson)", "geojson"), "html": ("HTML (*.html)", "html")}
        filt, ext = ext_map[fmt]
        path, _ = QFileDialog.getSaveFileName(self, f"Export STAC Dossier ({fmt.upper()})", f"corestack_dossier.{ext}", filt)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                if fmt == "csv":
                    fh.write(dossier_to_csv(self._active_dossier) + "\n")
                elif fmt == "geojson":
                    json.dump(dossier_to_geojson(self._active_dossier), fh, indent=2)
                else:
                    fh.write(dossier_to_html(self._active_dossier))
            self.status_label.setText(f"Exported dossier to {path}")
        except OSError as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    # ------------------------------------------------------------------
    # Tab 4 handlers: Settings & Cache
    # ------------------------------------------------------------------

    def _format_cache_info(self) -> str:
        c = self._plugin.stac_index.get("counts") or {}
        mb = self._plugin.stac_client.cache_size_bytes() / (1024.0 * 1024.0)
        return (
            f"Indexed STAC Catalog: {c.get('states', 0)} states, {c.get('districts', 0)} districts, "
            f"{c.get('blocks', 0)} blocks, {c.get('pan_india_collections', 0)} Pan-India collections.\n"
            f"Cache directory: {self._plugin.stac_client.cache_dir} ({mb:.2f} MB)"
        )

    def _on_save_stac_urls(self):
        p = self.primary_stac_input.text().strip() or DEFAULT_STAC_ROOT_URL
        m = self.mirror_stac_input.text().strip() or MIRROR_STAC_ROOT_URL
        self._plugin.update_stac_urls(p, m)
        self.status_label.setText(f"Updated STAC endpoints: {p}")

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
                f"Refreshed live STAC index: {idx['counts']['blocks']} blocks across {idx['counts']['states']} states."
            )

        self._run_async("Crawling live CoRE Stack STAC catalog...", _crawl, _ok)

    def _on_clear_cache(self):
        removed = self._plugin.stac_client.clear_cache()
        self.cache_info_label.setText(self._format_cache_info())
        self.status_label.setText(f"Cleared {removed} cached file(s).")
