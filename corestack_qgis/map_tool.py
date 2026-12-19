"""CRS-safe CoRE Stack Inspector map tool (inspects raster pixels & vector features on click)."""

from __future__ import annotations

import logging

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
)
from qgis.gui import QgsMapToolEmitPoint
from qgis.PyQt.QtCore import pyqtSignal

from .qt_compat import CROSS_CURSOR

_LOG = logging.getLogger(__name__)


class CoreStackInspectorMapTool(QgsMapToolEmitPoint):
    """Emits WGS84 (lat, lon) on canvas click to run the CoRE Stack Inspector."""

    coordinateClicked = pyqtSignal(float, float)

    def __init__(self, canvas):
        super().__init__(canvas)
        self._canvas = canvas
        self._wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        try:
            self.setCursor(CROSS_CURSOR)
        except Exception as exc:
            _LOG.debug("Could not set cross cursor: %s", exc)

    def canvasReleaseEvent(self, event):
        pt = self.toMapCoordinates(event.pos())
        wgs = self._to_wgs84(pt)
        if wgs is not None:
            self.coordinateClicked.emit(float(wgs.y()), float(wgs.x()))

    def _to_wgs84(self, point: QgsPointXY):
        dest_crs = self._canvas.mapSettings().destinationCrs()
        if not dest_crs.isValid() or dest_crs.authid() == "EPSG:4326":
            return point
        xform = QgsCoordinateTransform(dest_crs, self._wgs84, QgsProject.instance())
        return xform.transform(point)


# Backwards-compatible alias
CoreStackInspectMapTool = CoreStackInspectorMapTool
