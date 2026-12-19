"""Main PyQGIS plugin controller for CoRE Stack Explorer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsSettings,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsRubberBand
from qgis.PyQt.QtGui import QColor, QIcon
from qgis.PyQt.QtWidgets import QAction

from .core import (
    DEFAULT_STAC_ROOT_URL,
    MIRROR_STAC_ROOT_URL,
    CoreStackStacClient,
    ParsedStacItem,
    derive_wms_url_from_wcs_or_wfs,
    extract_year_from_layer_name,
    load_stac_catalog_index,
    load_stac_metadata_registry,
)
from .locator import CoreStackLocatorFilter
from .map_tool import CoreStackInspectorMapTool
from .processing_provider import CoreStackProcessingProvider
from .qt_compat import RIGHT_DOCK_AREA
from .styling import apply_stac_styling_and_schema
from .ui.dock_widget import CoreStackDockWidget

MENU_NAME = "&CoRE Stack"
_SETTINGS_PREFIX = "corestack_qgis"


class CoreStackQgisPlugin:
    """Lifecycle manager for the CoRE Stack Explorer QGIS plugin."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        settings = QgsSettings()
        primary = settings.value(f"{_SETTINGS_PREFIX}/primary_stac_url", DEFAULT_STAC_ROOT_URL) or DEFAULT_STAC_ROOT_URL
        mirror = settings.value(f"{_SETTINGS_PREFIX}/mirror_stac_url", MIRROR_STAC_ROOT_URL) or MIRROR_STAC_ROOT_URL

        self.stac_client = CoreStackStacClient(primary_root_url=str(primary), mirror_root_url=str(mirror))
        self.stac_index: Dict[str, Any] = load_stac_catalog_index(self.stac_client.cache_dir)
        self.metadata_registry: Dict[str, Any] = load_stac_metadata_registry()

        self.dock: Optional[CoreStackDockWidget] = None
        self.locator_filter: Optional[CoreStackLocatorFilter] = None
        self.map_tool: Optional[CoreStackInspectorMapTool] = None
        self.provider: Optional[CoreStackProcessingProvider] = None
        self._rubber_band: Optional[QgsRubberBand] = None
        self._point_marker: Optional[QgsRubberBand] = None
        self._actions = []
        self._inspect_action: Optional[QAction] = None
        self._prev_map_tool = None

    def _icon(self) -> QIcon:
        return QIcon(os.path.join(self.plugin_dir, "icons", "icon.png"))

    def initGui(self):
        icon = self._icon()
        self.dock = CoreStackDockWidget(self, self.iface.mainWindow())
        self.iface.addDockWidget(RIGHT_DOCK_AREA, self.dock)
        self.dock.hide()

        open_action = QAction(icon, "CoRE Stack Explorer", self.iface.mainWindow())
        open_action.triggered.connect(self.toggle_dock)
        self.iface.addToolBarIcon(open_action)
        self.iface.addPluginToWebMenu(MENU_NAME, open_action)
        self._actions.append(open_action)

        self.map_tool = CoreStackInspectorMapTool(self.iface.mapCanvas())
        self.map_tool.coordinateClicked.connect(self.inspect_point_on_canvas)

        inspect_action = QAction(icon, "CoRE Stack Inspector", self.iface.mainWindow())
        inspect_action.setCheckable(True)
        inspect_action.toggled.connect(self.set_inspect_tool_active)
        self.iface.addToolBarIcon(inspect_action)
        self.iface.addPluginToWebMenu(MENU_NAME, inspect_action)
        self._actions.append(inspect_action)
        self._inspect_action = inspect_action

        self.locator_filter = CoreStackLocatorFilter(self, self.iface.mainWindow())
        if hasattr(self.iface, "registerLocatorFilter"):
            self.iface.registerLocatorFilter(self.locator_filter)

        self.provider = CoreStackProcessingProvider()
        registry = QgsApplication.processingRegistry()
        if registry is not None:
            registry.addProvider(self.provider)

    def unload(self):
        self.set_inspect_tool_active(False)
        self.clear_highlights()
        if self.locator_filter is not None and hasattr(self.iface, "deregisterLocatorFilter"):
            self.iface.deregisterLocatorFilter(self.locator_filter)
            self.locator_filter = None
        if self.provider is not None:
            registry = QgsApplication.processingRegistry()
            if registry is not None:
                registry.removeProvider(self.provider)
            self.provider = None
        for action in self._actions:
            self.iface.removeToolBarIcon(action)
            self.iface.removePluginWebMenu(MENU_NAME, action)
        self._actions.clear()
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

    def toggle_dock(self):
        if self.dock is None:
            return
        if self.dock.isVisible():
            self.dock.hide()
        else:
            self.dock.show()
            self.dock.raise_()

    def update_stac_urls(self, primary_url: str, mirror_url: str):
        self.stac_client.primary_root_url = primary_url
        self.stac_client.mirror_root_url = mirror_url
        settings = QgsSettings()
        settings.setValue(f"{_SETTINGS_PREFIX}/primary_stac_url", primary_url)
        settings.setValue(f"{_SETTINGS_PREFIX}/mirror_stac_url", mirror_url)

    def set_inspect_tool_active(self, active: bool):
        canvas = self.iface.mapCanvas()
        if self._inspect_action is not None and hasattr(self._inspect_action, "setChecked"):
            if self._inspect_action.isChecked() != bool(active):
                self._inspect_action.blockSignals(True)
                self._inspect_action.setChecked(bool(active))
                self._inspect_action.blockSignals(False)
        if self.dock is not None and hasattr(self.dock, "sync_inspector_toggle"):
            self.dock.sync_inspector_toggle(bool(active))

        if active and self.map_tool is not None:
            self._prev_map_tool = canvas.mapTool()
            canvas.setMapTool(self.map_tool)
            if self.dock is not None:
                if not self.dock.isVisible():
                    self.dock.show()
                self.dock.tabs.setCurrentIndex(1)
        elif not active and self.map_tool is not None:
            if canvas.mapTool() == self.map_tool:
                if self._prev_map_tool is not None:
                    canvas.setMapTool(self._prev_map_tool)
                else:
                    canvas.unsetMapTool(self.map_tool)
            self._prev_map_tool = None

    def canvas_wgs84_bbox(self) -> Optional[Tuple[float, float, float, float]]:
        try:
            canvas = self.iface.mapCanvas()
            rect = canvas.extent()
            dest_crs = canvas.mapSettings().destinationCrs()
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            if dest_crs.isValid() and dest_crs.authid() != "EPSG:4326":
                rect = QgsCoordinateTransform(dest_crs, wgs84, QgsProject.instance()).transformBoundingBox(rect)
            return (rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum())
        except Exception:
            return None

    def canvas_wgs84_center(self) -> Optional[Tuple[float, float]]:
        bbox = self.canvas_wgs84_bbox()
        if bbox is None:
            return None
        return ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)

    def clear_highlights(self):
        for rb in (self._rubber_band, self._point_marker):
            if rb is not None:
                try:
                    rb.reset(QgsWkbTypes.PolygonGeometry)
                except Exception:
                    pass
        self._rubber_band = None
        self._point_marker = None

    def highlight_click_point(self, wgs_lat: float, wgs_lon: float):
        """Place a clean point crosshair marker at the exact clicked location."""
        canvas = self.iface.mapCanvas()
        if self._point_marker is not None:
            try:
                self._point_marker.reset(QgsWkbTypes.PointGeometry)
            except Exception:
                pass
        rb = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
        rb.setColor(QColor("#dc2626"))
        rb.setWidth(3)
        pt = QgsPointXY(wgs_lon, wgs_lat)
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        dest_crs = canvas.mapSettings().destinationCrs()
        if dest_crs.isValid() and dest_crs.authid() != "EPSG:4326":
            pt = QgsCoordinateTransform(wgs84, dest_crs, QgsProject.instance()).transform(pt)
        rb.setToGeometry(QgsGeometry.fromPointXY(pt), None)
        self._point_marker = rb

    def highlight_qgs_geometry(self, geom: QgsGeometry, src_crs: Optional[QgsCoordinateReferenceSystem] = None):
        """Highlight the ACTUAL clicked polygon, line, or point geometry on the QGIS map canvas."""
        if geom is None or (hasattr(geom, "isEmpty") and geom.isEmpty()):
            return
        canvas = self.iface.mapCanvas()
        if self._rubber_band is not None:
            try:
                self._rubber_band.reset(QgsWkbTypes.PolygonGeometry)
            except Exception:
                pass
        gcopy = QgsGeometry(geom)
        dest_crs = canvas.mapSettings().destinationCrs()
        if src_crs is not None and src_crs.isValid() and dest_crs.isValid() and src_crs.authid() != dest_crs.authid():
            try:
                if hasattr(gcopy, "transform"):
                    gcopy.transform(QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance()))
            except Exception:
                pass
        gtype = gcopy.type() if hasattr(gcopy, "type") else QgsWkbTypes.PolygonGeometry
        rb = QgsRubberBand(canvas, gtype)
        rb.setColor(QColor("#0f766e"))
        rb.setFillColor(QColor(15, 118, 110, 48))
        rb.setWidth(2.5 if hasattr(rb, "setWidth") else 2)
        rb.setToGeometry(gcopy, None)
        self._rubber_band = rb

    def highlight_point_or_bbox(self, bbox: Tuple[float, float, float, float]):
        w, s, e, n = bbox
        pts = [QgsPointXY(w, s), QgsPointXY(e, s), QgsPointXY(e, n), QgsPointXY(w, n), QgsPointXY(w, s)]
        self.highlight_qgs_geometry(
            QgsGeometry.fromPolygonXY([pts]),
            QgsCoordinateReferenceSystem("EPSG:4326"),
        )

    def focus_wgs84_bbox(self, bbox: Tuple[float, float, float, float]):
        w, s, e, n = bbox
        pad_x = max(0.002, (e - w) * 0.12)
        pad_y = max(0.002, (n - s) * 0.12)
        rect = QgsRectangle(w - pad_x, s - pad_y, e + pad_x, n + pad_y)
        canvas = self.iface.mapCanvas()
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        dest_crs = canvas.mapSettings().destinationCrs()
        if dest_crs.isValid() and dest_crs.authid() != "EPSG:4326":
            rect = QgsCoordinateTransform(wgs84, dest_crs, QgsProject.instance()).transformBoundingBox(rect)
        canvas.setExtent(rect)
        canvas.refresh()

    def zoom_to_qgs_geometry(self, geom: QgsGeometry, src_crs: Optional[QgsCoordinateReferenceSystem] = None):
        if geom is None or (hasattr(geom, "isEmpty") and geom.isEmpty()):
            return
        rect = geom.boundingBox()
        canvas = self.iface.mapCanvas()
        dest_crs = canvas.mapSettings().destinationCrs()
        if src_crs is not None and src_crs.isValid() and dest_crs.isValid() and src_crs.authid() != dest_crs.authid():
            rect = QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance()).transformBoundingBox(rect)
        if hasattr(rect, "scale"):
            rect.scale(1.25)
        canvas.setExtent(rect)
        canvas.refresh()

    def select_block_in_dock(self, block_rec: Dict[str, Any]):
        if self.dock is not None:
            self.dock.show()
            self.dock.raise_()
            self.dock.select_block_record(block_rec)

    def select_pan_india_in_dock(self, col_rec: Dict[str, Any]):
        if self.dock is not None:
            self.dock.show()
            self.dock.raise_()
            self.dock.select_pan_india_collection(col_rec)

    def filter_layer_in_dock(self, text: str):
        if self.dock is not None:
            self.dock.show()
            self.dock.raise_()
            self.dock.tabs.setCurrentIndex(0)
            self.dock.layer_filter_input.setText(text)

    def inspect_point_on_canvas(self, lat: float, lon: float):
        """Instant CoRE Stack Inspector action on canvas click."""
        self.highlight_click_point(lat, lon)
        if self.dock is not None:
            self.dock.show()
            self.dock.raise_()
            self.dock.run_inspector_at(lat, lon)

    # Backwards-compatible alias
    inspect_coordinate_dossier = inspect_point_on_canvas

    def _ensure_layer_group(self, group_label: str, theme: str):
        project = QgsProject.instance()
        root = project.layerTreeRoot()
        if root is None:
            return None
        top = root.findGroup("CoRE Stack") or root.insertGroup(0, "CoRE Stack")
        sub = top.findGroup(group_label) or top.addGroup(group_label)
        return sub.findGroup(theme) or sub.addGroup(theme)

    def add_prepared_stac_layer(
        self,
        *,
        item: ParsedStacItem,
        data_path: Optional[Path],
        qml_path: Optional[Path],
        layer_key: str,
        theme: str,
        group_label: str,
        year: Optional[str] = None,
        prefer_wms: bool = False,
    ) -> bool:
        """Main-thread loader constructing QgsRasterLayer/QgsVectorLayer with styling, aliases, & metadata tags."""
        title = item.title or layer_key
        layer = None

        if prefer_wms and item.is_raster:
            wms = derive_wms_url_from_wcs_or_wfs(item.data_href)
            if wms is not None:
                wms_url, lyr_name = wms
                uri = f"contextualWMSLegend=0&crs=EPSG:4326&dpiMode=7&format=image/png&layers={lyr_name}&styles=&url={wms_url}"
                layer = QgsRasterLayer(uri, f"{title} [WMS]", "wms")

        if layer is None and data_path is not None:
            if item.is_raster:
                layer = QgsRasterLayer(str(data_path), title, "gdal")
            else:
                layer = QgsVectorLayer(str(data_path), title, "ogr")

        if layer is None or (hasattr(layer, "isValid") and not layer.isValid()):
            return False

        # Tag layer so CoRE Stack Inspector, Temporal Controller & Analytics always identify it cleanly
        if hasattr(layer, "setCustomProperty"):
            layer.setCustomProperty("corestack/layer_key", layer_key)
            yr_tag = year or extract_year_from_layer_name(item.item_id) or ""
            if yr_tag:
                layer.setCustomProperty("corestack/year", yr_tag)

        if not (prefer_wms and item.is_raster):
            apply_stac_styling_and_schema(
                layer,
                item=item,
                qml_path=qml_path,
                layer_key=layer_key,
                metadata_registry=self.metadata_registry,
            )

        project = QgsProject.instance()
        group = self._ensure_layer_group(group_label, theme or "General")
        if group is not None and hasattr(project, "addMapLayer"):
            project.addMapLayer(layer, False)
            group.insertLayer(0, layer)
        else:
            project.addMapLayer(layer)
        if self.dock is not None and hasattr(self.dock, "refresh_aoi_layer_combo"):
            self.dock.refresh_aoi_layer_combo()
        return True
