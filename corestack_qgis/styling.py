"""Main-thread PyQGIS symbology, STAC table:columns field aliasing, and layer metadata applicator.

Cascade for automatic styling:
  1. Official CoRE Stack STAC assets.style.href (.qml from core-stack-org/QGIS-Styles) via loadNamedStyle().
  2. Raster fallback: QgsPalettedRasterRenderer built directly from STAC classification:classes (value, label, #color_hint).
  3. Vector fallback: 5-class graduated choropleth on primary numeric indicator (for SHRUG / Antyodaya / Soil / MWS)
     or crisp outline/fill symbol for boundaries.
  4. Human-readable QGIS Field Aliases ('Alias [unit]') set on every vector column from STAC table:columns + registry.
  5. Layer abstract, keywords, and CC-BY-4.0 / Gram Sabha attribution set in QgsLayerMetadata.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import qgis.core as _qgis_core
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPalettedRasterRenderer,
    QgsProcessingLayerPostProcessorInterface,
    QgsRasterLayer,
    QgsRendererCategory,
    QgsRendererRange,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtGui import QColor

from .core import ParsedStacItem, resolve_field_alias

_LOG = logging.getLogger(__name__)

# Viridis-inspired accessible 5-class choropleth ramp
_CHOROPLETH_RAMP = ("#440154", "#3b528b", "#21918c", "#5ec962", "#fde725")


def make_directional_arrow_line_symbol(
    color_hex: str,
    *,
    width_mm: float = 0.75,
    arrow_size_mm: float = 2.3,
    interval_mm: float = 11.0,
    dashed: bool = False,
    opacity: float = 0.92,
    pulse_dot: bool = True,
    pulse_color: str = "#e0f2fe",
) -> QgsLineSymbol:
    """Build a PyQGIS line symbol with downstream arrowheads (>) and animated water-pulse droplets."""
    props = {
        "color": color_hex,
        "width": f"{width_mm:.2f}",
        "line_style": "dash" if dashed else "solid",
    }
    sym = QgsLineSymbol.createSimple(props)
    marker_line_cls = getattr(_qgis_core, "QgsMarkerLineSymbolLayer", None)
    if marker_line_cls is not None and hasattr(sym, "appendSymbolLayer"):
        try:
            qgis_ns = getattr(_qgis_core, "Qgis", None)
            placement_enum = getattr(qgis_ns, "MarkerLinePlacement", None) if qgis_ns is not None else None
            p_interval = getattr(placement_enum, "Interval", None) if placement_enum is not None else None
            p_center = getattr(placement_enum, "CentralPoint", None) if placement_enum is not None else None

            arrow_sub = QgsMarkerSymbol.createSimple(
                {
                    "name": "filled_arrowhead",
                    "color": color_hex,
                    "outline_color": "#ffffff",
                    "outline_width": "0.15",
                    "size": f"{arrow_size_mm:.2f}",
                }
            )
            ml = marker_line_cls(True)
            if hasattr(ml, "setSubSymbol"):
                ml.setSubSymbol(arrow_sub)
            if hasattr(ml, "setInterval"):
                ml.setInterval(float(interval_mm))
            if hasattr(ml, "setPlacements"):
                if p_interval is not None and p_center is not None:
                    ml.setPlacements(p_interval | p_center)
                elif p_center is not None:
                    ml.setPlacements(p_center)
            elif hasattr(ml, "setPlacement"):
                if p_interval is not None and p_center is not None:
                    ml.setPlacement(p_interval | p_center)
                elif p_center is not None:
                    ml.setPlacement(p_center)
            sym.appendSymbolLayer(ml)

            # Secondary glistening water-droplet pulse half a cycle ahead of arrowheads
            if pulse_dot:
                dot_sz = max(1.15, min(2.4, width_mm * 1.45))
                dot_sub = QgsMarkerSymbol.createSimple(
                    {
                        "name": "circle",
                        "color": pulse_color or "#e0f2fe",
                        "outline_color": color_hex,
                        "outline_width": "0.22",
                        "size": f"{dot_sz:.2f}",
                    }
                )
                ml_dot = marker_line_cls(True)
                if hasattr(ml_dot, "setSubSymbol"):
                    ml_dot.setSubSymbol(dot_sub)
                if hasattr(ml_dot, "setInterval"):
                    ml_dot.setInterval(float(interval_mm))
                if hasattr(ml_dot, "setOffsetAlongLine"):
                    ml_dot.setOffsetAlongLine(float(interval_mm) * 0.5)
                if hasattr(ml_dot, "setPlacements") and p_interval is not None:
                    ml_dot.setPlacements(p_interval)
                elif hasattr(ml_dot, "setPlacement") and p_interval is not None:
                    ml_dot.setPlacement(p_interval)
                sym.appendSymbolLayer(ml_dot)
        except Exception as exc:
            _LOG.debug("Directional arrowhead overlay skipped: %s", exc)
    if hasattr(sym, "setOpacity"):
        sym.setOpacity(opacity)
    return sym


def apply_drainage_flow_arrows_style(layer: QgsVectorLayer) -> Dict[str, Any]:
    """Style a drainage/stream polyline layer with Strahler-scaled downstream water-flow arrows."""
    if hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/animated_flow", "1")
    field_names = [f.name() for f in layer.fields()] if hasattr(layer, "fields") else []
    order_field = next(
        (
            cand
            for cand in ("ORDER", "order", "strahler", "stream_ord", "stream_order", "grid_code")
            if cand in field_names
        ),
        None,
    )
    if order_field is not None:
        tiers = [
            (0.0, 1.5, "Order 1 — Headwater Rills", "#38bdf8", 0.42, 1.7, 13.0),
            (1.5, 3.5, "Order 2–3 — Feeder Nalas", "#0284c7", 0.72, 2.2, 12.0),
            (3.5, 5.5, "Order 4–5 — Sub-Basin Streams", "#1d4ed8", 1.08, 2.7, 11.0),
            (5.5, 99.0, "Order 6+ — Major River Channel", "#1e3a8a", 1.48, 3.2, 10.0),
        ]
        ranges = []
        for lo, hi, lbl, col, wid, arr_sz, iv in tiers:
            sym = make_directional_arrow_line_symbol(
                col, width_mm=wid, arrow_size_mm=arr_sz, interval_mm=iv, opacity=0.95
            )
            ranges.append(QgsRendererRange(lo, hi, sym, lbl))
        layer.setRenderer(QgsGraduatedSymbolRenderer(order_field, ranges))
        layer.triggerRepaint()
        return {"order_field": order_field, "classes": len(ranges)}

    # Fallback for any user polyline stream layer without a Strahler ORDER column
    sym = make_directional_arrow_line_symbol("#0284c7", width_mm=0.80, arrow_size_mm=2.3, interval_mm=11.0)
    if hasattr(layer, "renderer") and layer.renderer() is not None and hasattr(layer.renderer(), "setSymbol"):
        layer.renderer().setSymbol(sym)
    layer.triggerRepaint()
    return {"order_field": None, "classes": 1}


def apply_river_flow_style(layer: QgsVectorLayer) -> None:
    """Style a River polyline layer with bold royal-blue channel, arrowheads & cyan flowing water pulses."""
    if hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/animated_flow", "1")
    sym = make_directional_arrow_line_symbol(
        "#1d4ed8",
        width_mm=1.65,
        arrow_size_mm=3.1,
        interval_mm=11.0,
        opacity=0.96,
        pulse_dot=True,
        pulse_color="#7dd3fc",
    )
    if hasattr(layer, "renderer") and layer.renderer() is not None and hasattr(layer.renderer(), "setSymbol"):
        layer.renderer().setSymbol(sym)
    layer.triggerRepaint()


def apply_canal_flow_style(layer: QgsVectorLayer) -> None:
    """Style an Irrigation Canal polyline layer with distinct violet-cyan directional flow arrows."""
    if hasattr(layer, "setCustomProperty"):
        layer.setCustomProperty("corestack/animated_flow", "1")
    sym = make_directional_arrow_line_symbol(
        "#7c3aed",
        width_mm=1.35,
        arrow_size_mm=2.7,
        interval_mm=10.0,
        opacity=0.95,
        pulse_dot=True,
        pulse_color="#ddd6fe",
    )
    if hasattr(layer, "renderer") and layer.renderer() is not None and hasattr(layer.renderer(), "setSymbol"):
        layer.renderer().setSymbol(sym)
    layer.triggerRepaint()


def apply_vector_field_aliases(
    layer: QgsVectorLayer,
    table_columns: Optional[Sequence[Dict[str, Any]]] = None,
    metadata_registry: Optional[Dict[str, Any]] = None,
) -> int:
    """Apply human-readable STAC column aliases & units to every matching field in a QgsVectorLayer."""
    if not isinstance(layer, QgsVectorLayer) and not hasattr(layer, "setFieldAlias"):
        return 0
    applied = 0
    for idx, field in enumerate(layer.fields()):
        fname = field.name()
        alias = resolve_field_alias(fname, table_columns=table_columns, metadata_registry=metadata_registry)
        if alias and alias != fname:
            try:
                layer.setFieldAlias(idx, alias)
                applied += 1
            except Exception as exc:
                _LOG.debug("Field alias skipped for %s: %s", fname, exc)
    return applied


def apply_layer_metadata(layer, item: Optional[ParsedStacItem] = None, extra_abstract: str = "") -> None:
    """Attach STAC description, keywords, and CC-BY-4.0 attribution to QgsLayerMetadata."""
    if not hasattr(layer, "metadata") or not hasattr(layer, "setMetadata"):
        return
    try:
        meta = layer.metadata()
        abstract_parts = []
        if item and item.description:
            abstract_parts.append(item.description)
        if extra_abstract:
            abstract_parts.append(extra_abstract)
        abstract_parts.append(
            "Source: CoRE Stack (https://core-stack.org) — CC-BY-4.0 / CC-BY-SA-4.0. "
            "Primary community datasets remain governed by village Gram Sabhas."
        )
        meta.setAbstract("\n\n".join(abstract_parts))
        if item and item.title:
            meta.setTitle(item.title)
        if item and item.item_url:
            meta.setIdentifier(item.item_url)
        layer.setMetadata(meta)
    except Exception as exc:
        _LOG.debug("Layer metadata update skipped: %s", exc)


def apply_raster_classification_fallback(
    layer: QgsRasterLayer,
    classes: Sequence[Dict[str, Any]],
) -> bool:
    """Build a QgsPalettedRasterRenderer from STAC assets.data['classification:classes']."""
    if not classes:
        return False
    try:
        palette_entries = []
        for entry in classes:
            val = int(entry["value"])
            label = str(entry.get("description") or entry.get("name") or val).replace("_", " ").strip()
            hex_raw = str(entry.get("color_hint") or "888888").lstrip("#")
            color = QColor(f"#{hex_raw}")
            if val == 0 and label.lower() in ("clear", "background", "no data", "nodata"):
                color.setAlpha(0)
            palette_entries.append(QgsPalettedRasterRenderer.Class(val, color, label))
        if not palette_entries:
            return False
        renderer = QgsPalettedRasterRenderer(layer.dataProvider(), 1, palette_entries)
        layer.setRenderer(renderer)
        layer.triggerRepaint()
        return True
    except Exception:
        return False


def _pick_numeric_indicator_field(
    layer: QgsVectorLayer,
    preferred_field: str = "",
) -> Optional[str]:
    fields = list(layer.fields())
    names = [f.name() for f in fields]
    if preferred_field and preferred_field in names:
        return preferred_field
    skip = {"id", "fid", "objectid", "uid", "mws_id", "vill_id", "state_cen", "dist_cen", "block_cen"}
    for f in fields:
        if f.name().lower() in skip:
            continue
        if hasattr(f, "isNumeric") and f.isNumeric():
            return f.name()
    return None


def apply_vector_fallback_style(
    layer: QgsVectorLayer,
    layer_key: str = "",
    preferred_field: str = "",
) -> bool:
    """Apply clean boundary outline or 5-class quantile graduated choropleth when no .qml exists."""
    try:
        geom_type = (
            layer.geometryType() if hasattr(layer, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
        )
        lk = (layer_key or "").lower()

        if geom_type == QgsWkbTypes.GeometryType.LineGeometry:
            sym = QgsLineSymbol.createSimple({"color": "#0284c7", "width": "0.6"})
            layer.renderer().setSymbol(sym)
            layer.triggerRepaint()
            return True

        if geom_type == QgsWkbTypes.GeometryType.PointGeometry:
            sym = QgsMarkerSymbol.createSimple({"color": "#e11d48", "outline_color": "#ffffff", "size": "3.0"})
            layer.renderer().setSymbol(sym)
            layer.triggerRepaint()
            return True

        # Admin boundaries: crisp outline
        if "admin_boundaries" in lk:
            sym = QgsFillSymbol.createSimple(
                {"color": "0,0,0,0", "outline_color": "#1e293b", "outline_width": "0.55"}
            )
            layer.renderer().setSymbol(sym)
            layer.triggerRepaint()
            return True

        # Graduated choropleth for analytical / SHRUG / Antyodaya polygon layers
        ind_field = _pick_numeric_indicator_field(layer, preferred_field=preferred_field)
        if ind_field:
            vals: List[float] = []
            for feat in layer.getFeatures():
                v = feat[ind_field]
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vals.append(float(v))
            if len(vals) >= 2 and min(vals) < max(vals):
                vals.sort()
                n = len(vals)
                k = len(_CHOROPLETH_RAMP)
                ranges = []
                for i in range(k):
                    lo = vals[int(i * (n - 1) / k)]
                    hi = vals[int((i + 1) * (n - 1) / k)]
                    if i > 0 and lo == hi:
                        continue
                    sym = QgsFillSymbol.createSimple(
                        {
                            "color": _CHOROPLETH_RAMP[i],
                            "outline_color": "#334155",
                            "outline_width": "0.25",
                        }
                    )
                    sym.setOpacity(0.75)
                    ranges.append(QgsRendererRange(lo, hi, sym, f"{lo:.2f} – {hi:.2f}"))
                if ranges:
                    layer.setRenderer(QgsGraduatedSymbolRenderer(ind_field, ranges))
                    layer.triggerRepaint()
                    return True

        # Fallback clean translucent polygon
        sym = QgsFillSymbol.createSimple(
            {"color": "42,157,143,95", "outline_color": "#0f4c5c", "outline_width": "0.4"}
        )
        layer.renderer().setSymbol(sym)
        layer.triggerRepaint()
        return True
    except Exception:
        return False


def _verify_qml_vector_renderer_columns(layer: QgsVectorLayer) -> bool:
    """Ensure a loaded .qml renderer references columns that actually exist on this vector layer."""
    try:
        rend = layer.renderer() if hasattr(layer, "renderer") else None
        if rend is None or not hasattr(rend, "classAttribute"):
            return True
        attr = str(rend.classAttribute() or "").strip()
        if not attr:
            return True
        field_names = {f.name() for f in layer.fields()}
        if not field_names:
            return True
        # Simple column name reference
        if attr in field_names:
            return True
        # Quoted QGIS expression column references like ("cropping_intensity_2017" + ...)
        import re as _re

        quoted_cols = _re.findall(r'"([^"]+)"', attr)
        if quoted_cols:
            return all(col in field_names for col in quoted_cols)
        # Bare single-token attribute not present in layer fields -> invalid!
        if _re.match(r"^[A-Za-z_][A-Za-z0-9_-]*$", attr):
            return attr in field_names
        return True
    except Exception:
        return True


def apply_stac_styling_and_schema(
    layer,
    *,
    item: Optional[ParsedStacItem] = None,
    qml_path: Optional[Path] = None,
    layer_key: str = "",
    metadata_registry: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Apply full styling + field alias + metadata cascade to a loaded QGIS layer (main thread only)."""
    style_applied = "default"
    if qml_path is not None and Path(qml_path).is_file():
        try:
            _, ok = layer.loadNamedStyle(str(qml_path))
            if ok:
                is_vec = isinstance(layer, QgsVectorLayer)
                if is_vec and not _verify_qml_vector_renderer_columns(layer):
                    style_applied = "default"
                else:
                    layer.triggerRepaint()
                    style_applied = "stac_qml"
        except Exception as exc:
            _LOG.debug("QML style load failed for %s: %s", qml_path, exc)

    if style_applied == "default":
        if item and item.is_raster and item.classification_classes:
            if apply_raster_classification_fallback(layer, item.classification_classes):
                style_applied = "stac_classification_classes"
        elif not (item and item.is_raster):
            pref = ((metadata_registry or {}).get("layers") or {}).get(layer_key, {}).get("default_indicator", "")
            if apply_vector_fallback_style(layer, layer_key=layer_key, preferred_field=pref):
                style_applied = "graduated_fallback"

    aliases_count = 0
    if not (item and item.is_raster):
        aliases_count = apply_vector_field_aliases(
            layer,
            table_columns=item.table_columns if item else None,
            metadata_registry=metadata_registry,
        )

    apply_layer_metadata(layer, item=item)
    return {"style_applied": style_applied, "aliases_applied": aliases_count}


class StacLayerPostProcessor(QgsProcessingLayerPostProcessorInterface):
    """Main-thread post-processor for QGIS Processing algorithms to apply QML styles & field aliases."""

    def __init__(
        self,
        *,
        item: Optional[ParsedStacItem] = None,
        qml_path: Optional[Path] = None,
        layer_key: str = "",
        metadata_registry: Optional[Dict[str, Any]] = None,
    ):
        super().__init__()
        self._item = item
        self._qml_path = qml_path
        self._layer_key = layer_key
        self._registry = metadata_registry
        self.last_result: Dict[str, Any] = {}

    def postProcessLayer(self, layer, context, feedback):
        self.last_result = apply_stac_styling_and_schema(
            layer,
            item=self._item,
            qml_path=self._qml_path,
            layer_key=self._layer_key,
            metadata_registry=self._registry,
        )


class CategorizedLayerPostProcessor(QgsProcessingLayerPostProcessorInterface):
    """Main-thread post-processor applying a clean categorized renderer (with optional flow arrows)."""

    def __init__(
        self,
        *,
        category_field: str,
        category_colors: Dict[str, str],
        opacity: float = 0.72,
        extra_abstract: str = "",
        directional_arrows: bool = False,
        line_widths: Optional[Dict[str, float]] = None,
        dashed_categories: Optional[Sequence[str]] = None,
    ):
        super().__init__()
        self._field = category_field
        self._colors = dict(category_colors)
        self._opacity = opacity
        self._abstract = extra_abstract
        self._directional_arrows = directional_arrows
        self._line_widths = dict(line_widths or {})
        self._dashed = set(dashed_categories or ())

    def postProcessLayer(self, layer, context, feedback):
        try:
            gtype = (
                layer.geometryType() if hasattr(layer, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
            )
            categories = []
            for cat_val, hex_col in self._colors.items():
                if gtype == QgsWkbTypes.GeometryType.LineGeometry:
                    wid = float(self._line_widths.get(cat_val, 1.1))
                    if self._directional_arrows:
                        sym = make_directional_arrow_line_symbol(
                            hex_col,
                            width_mm=wid,
                            arrow_size_mm=max(1.8, wid * 2.2),
                            interval_mm=10.5,
                            dashed=(cat_val in self._dashed),
                            opacity=max(0.85, self._opacity),
                        )
                    else:
                        sym = QgsLineSymbol.createSimple({"color": hex_col, "width": f"{wid:.2f}"})
                        sym.setOpacity(self._opacity)
                elif gtype == QgsWkbTypes.GeometryType.PointGeometry:
                    sym = QgsMarkerSymbol.createSimple(
                        {"color": hex_col, "outline_color": "#ffffff", "size": "3.6"}
                    )
                    sym.setOpacity(self._opacity)
                else:
                    sym = QgsFillSymbol.createSimple(
                        {"color": hex_col, "outline_color": "#1e293b", "outline_width": "0.35"}
                    )
                    sym.setOpacity(self._opacity)
                categories.append(QgsRendererCategory(cat_val, sym, str(cat_val)))
            if categories:
                layer.setRenderer(QgsCategorizedSymbolRenderer(self._field, categories))
                layer.triggerRepaint()
        except Exception as exc:
            _LOG.debug("Categorized renderer post-processing skipped: %s", exc)
        apply_layer_metadata(layer, extra_abstract=self._abstract)
