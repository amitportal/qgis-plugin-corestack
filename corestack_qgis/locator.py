"""QGIS Ctrl+K Universal Locator Filter ('cs') for CoRE Stack Explorer."""

from __future__ import annotations

from qgis.core import QgsLocatorFilter, QgsLocatorResult

from .core import resolve_location_code, search_stac_index


class CoreStackLocatorFilter(QgsLocatorFilter):
    """Quick-jump filter for CoRE Stack blocks, Pan-India themes, layers, and coordinates/codes."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin

    def name(self) -> str:
        return "corestack_explorer_locator"

    def displayName(self) -> str:
        return "CoRE Stack Explorer"

    def prefix(self) -> str:
        return "cs"

    def clone(self):
        return CoreStackLocatorFilter(self._plugin)

    def fetchResults(self, string: str, context, feedback):
        query = (string or "").strip()
        if not query or self._plugin is None:
            return

        ref_center = self._plugin.canvas_wgs84_center()
        code_hit = resolve_location_code(query, ref_lon_lat=ref_center)
        if code_hit is not None:
            res = QgsLocatorResult()
            res.filter = self
            res.displayString = f"Inspect {code_hit.label}"
            res.description = f"Lat {code_hit.lat:.5f}, Lon {code_hit.lon:.5f} · {code_hit.cs_handle}"
            res.userData = {
                "kind": "code",
                "lat": code_hit.lat,
                "lon": code_hit.lon,
                "bbox": list(code_hit.bbox),
            }
            self.resultFetched.emit(res)

        view_bbox = self._plugin.canvas_wgs84_bbox()
        hits = search_stac_index(
            query,
            self._plugin.stac_index,
            self._plugin.metadata_registry,
            view_bbox=view_bbox,
            scope="auto",
            limit=12,
        )
        for hit in hits:
            if feedback and hasattr(feedback, "isCanceled") and feedback.isCanceled():
                break
            res = QgsLocatorResult()
            res.filter = self
            badge = " [In View]" if hit.in_view else ""
            res.displayString = f"{hit.title}{badge}"
            res.description = hit.subtitle.replace("STAC ", "")
            res.userData = {
                "kind": hit.kind,
                "bbox": list(hit.bbox) if hit.bbox else None,
                "lat": hit.lat,
                "lon": hit.lon,
                "payload": hit.payload,
            }
            self.resultFetched.emit(res)

    def triggerResult(self, result):
        if self._plugin is None:
            return
        data = getattr(result, "userData", None) or {}
        kind = data.get("kind")
        bbox = data.get("bbox")
        if bbox and len(bbox) == 4:
            self._plugin.focus_wgs84_bbox(tuple(bbox))
        if kind == "block" and data.get("payload"):
            self._plugin.select_block_in_dock(data["payload"])
        elif kind == "pan_india" and data.get("payload"):
            self._plugin.select_pan_india_in_dock(data["payload"])
        elif kind == "code" and data.get("lat") is not None and data.get("lon") is not None:
            self._plugin.inspect_point_on_canvas(float(data["lat"]), float(data["lon"]))
        elif kind == "layer" and data.get("payload"):
            self._plugin.filter_layer_in_dock(data["payload"].get("display_name", ""))
