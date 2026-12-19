"""QGIS Ctrl+K Universal Locator Filter ('cs') for 9-script Indic STAC search & location codes."""

from __future__ import annotations

from qgis.core import QgsLocatorFilter, QgsLocatorResult

from .core import resolve_location_code, search_stac_index


class CoreStackLocatorFilter(QgsLocatorFilter):
    """Searches CoRE Stack STAC blocks, Pan-India collections, 80+ layers, DIGIPIN, OLC & CS-* in Ctrl+K."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin

    def name(self) -> str:
        return "corestack_stac_locator"

    def displayName(self) -> str:
        return "CoRE Stack STAC & Gazetteer"

    def prefix(self) -> str:
        return "cs"

    def clone(self):
        return CoreStackLocatorFilter(self._plugin)

    def fetchResults(self, string: str, context, feedback):
        query = (string or "").strip()
        if not query or self._plugin is None:
            return

        # 1. Offline location code / CS-* handle / coordinate check
        ref_center = self._plugin.canvas_wgs84_center()
        code_hit = resolve_location_code(query, ref_lon_lat=ref_center)
        if code_hit is not None:
            res = QgsLocatorResult()
            res.filter = self
            res.displayString = f"{code_hit.label} ({code_hit.cs_handle})"
            res.description = (
                f"OLC {code_hit.olc} | DIGIPIN {code_hit.digipin or 'N/A'} | "
                f"Lat {code_hit.lat:.5f}, Lon {code_hit.lon:.5f}"
            )
            res.userData = {
                "kind": "code",
                "lat": code_hit.lat,
                "lon": code_hit.lon,
                "bbox": list(code_hit.bbox),
                "label": code_hit.label,
            }
            self.resultFetched.emit(res)

        # 2. 9-script Indic fuzzy search over bundled/refreshed STAC index + 80+ layer metadata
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
            badge = " [IN VIEW]" if hit.in_view else ""
            res.displayString = f"{hit.title}{badge}"
            res.description = hit.subtitle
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
            self._plugin.inspect_coordinate_dossier(float(data["lat"]), float(data["lon"]))
        elif kind == "layer" and data.get("payload"):
            self._plugin.filter_layer_in_dock(data["payload"].get("display_name", ""))
