"""Crash-proof native PyQGIS live animation engine for flowing water & hydrological time series.

Uses native C++ QgsMarkerLineSymbolLayer.setOffsetAlongLine() + zero-copy renderer class-attribute
swapping driven by a single main-thread QTimer with a canvas.isDrawing() re-entrancy guard.
Works identically across QGIS 3.28+ (Qt5) and QGIS 4.x (Qt6) with zero custom QgsMapCanvasItem
virtual subclassing risk.

Animates simultaneously:
  1. Flowing Water Currents along Drainage Lines, Rivers, Canals, Overland Raindrop Paths,
     MWS Inflow/Outflow Channels, Ridge-to-Valley Links, and DEM Terrain Runoff Corridors.
  2. 14-Day Fortnightly Water Balance Time-Series (RunOff, Precipitation, DeltaG, ET, G)
     coupling live flow speed to each fortnight's monsoon runoff pulse.
  3. Surface Waterbodies Fill & Dry Cycle (Kharif Monsoon Fill -> Rabi Winter -> Zaid Summer Dry-Out).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import qgis.core as _qgis_core
from qgis.core import QgsProject, QgsVectorLayer, QgsWkbTypes
from qgis.PyQt.QtCore import QTimer

_LOG = logging.getLogger(__name__)


def _advance_renderer_marker_offsets(renderer, phase: float, marker_line_cls) -> bool:
    """Advance offsetAlongLine on every QgsMarkerLineSymbolLayer while keeping C++ context alive."""
    if renderer is None:
        return False

    def _mutate_symbols(sym_list) -> bool:
        changed_any = False
        for sym in sym_list:
            if sym is None or not hasattr(sym, "symbolLayers"):
                continue
            ml_idx = 0
            for sl in sym.symbolLayers():
                is_ml = (
                    isinstance(sl, marker_line_cls)
                    if marker_line_cls is not None
                    else hasattr(sl, "setOffsetAlongLine")
                )
                if is_ml and hasattr(sl, "setOffsetAlongLine") and hasattr(sl, "interval"):
                    iv = float(sl.interval())
                    if iv > 0.0:
                        sub_offset = 0.5 if (ml_idx % 2 == 1) else 0.0
                        sl.setOffsetAlongLine(((phase + sub_offset) % 1.0) * iv)
                        changed_any = True
                    ml_idx += 1
        return changed_any

    # Primary crash-proof PyQGIS API (QGIS 3.28+ Qt5 & QGIS 4.x Qt6):
    # keep QgsRenderContext alive in this stack frame while mutating live renderer-owned symbols.
    render_ctx_cls = getattr(_qgis_core, "QgsRenderContext", None)
    if render_ctx_cls is not None and hasattr(renderer, "symbols"):
        try:
            ctx = render_ctx_cls()
            syms = list(renderer.symbols(ctx))
            return _mutate_symbols(syms)
        except Exception as exc:
            _LOG.debug("Renderer symbols(QgsRenderContext) access skipped: %s", exc)

    # Fallback for custom/mock renderers without symbols(QgsRenderContext)
    changed = False
    if hasattr(renderer, "symbol"):
        try:
            s = renderer.symbol()
            if s is not None:
                changed = _mutate_symbols([s]) or changed
        except Exception as exc:
            _LOG.debug("Single symbol access skipped: %s", exc)
    if hasattr(renderer, "categories"):
        try:
            cats = list(renderer.categories())
            changed = _mutate_symbols([c.symbol() for c in cats if hasattr(c, "symbol")]) or changed
        except Exception as exc:
            _LOG.debug("Categorized symbols access skipped: %s", exc)
    if hasattr(renderer, "ranges"):
        try:
            rngs = list(renderer.ranges())
            changed = _mutate_symbols([r.symbol() for r in rngs if hasattr(r, "symbol")]) or changed
        except Exception as exc:
            _LOG.debug("Graduated symbols access skipped: %s", exc)
    return changed


class CoreStackHydroAnimationController:
    """Coordinated Play/Pause/Scrub animator for water-flow lines and hydrological time series."""

    def __init__(self, iface):
        self._iface = iface
        self._timer = QTimer()
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._on_tick)

        self._playing = False
        self._phase = 0.0
        self._speed = 1.0
        self._pulse_factor = 1.0
        self._ticks_per_step = 4
        self._tick_accum = 0

        # Active time-series state (14-day water balance or seasonal waterbodies)
        self._series_mode: str = "flow_only"
        self._series_layer_id: str = ""
        self._series_steps: List[Dict[str, Any]] = []
        self._series_renderer_builder: Optional[Callable[[str], Any]] = None
        self._current_frame: int = 0
        self._on_frame_changed: Optional[Callable[[int, Dict[str, Any]], None]] = None

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def frame_count(self) -> int:
        return len(self._series_steps)

    @property
    def current_frame(self) -> int:
        return self._current_frame

    @property
    def series_mode(self) -> str:
        return self._series_mode

    def set_frame_callback(self, cb: Optional[Callable[[int, Dict[str, Any]], None]]) -> None:
        self._on_frame_changed = cb

    def set_speed(self, multiplier: float) -> None:
        self._speed = max(0.25, min(6.0, float(multiplier)))
        self._ticks_per_step = max(2, int(round(5.0 / max(0.5, self._speed))))

    def configure_time_series(
        self,
        *,
        mode: str,
        layer_id: str = "",
        steps: Optional[List[Dict[str, Any]]] = None,
        renderer_builder: Optional[Callable[[str], Any]] = None,
    ) -> None:
        """Bind a pre-built time-series memory layer (14-day WB or seasonal SWB) to the animator."""
        self._series_mode = mode
        self._series_layer_id = layer_id
        self._series_steps = list(steps or [])
        self._series_renderer_builder = renderer_builder
        self._current_frame = 0
        self._tick_accum = 0
        self._pulse_factor = 1.0
        if self._series_steps:
            self.set_frame(0)

    def clear_time_series(self) -> None:
        self._series_mode = "flow_only"
        self._series_layer_id = ""
        self._series_steps = []
        self._series_renderer_builder = None
        self._current_frame = 0
        self._pulse_factor = 1.0

    def start(self) -> None:
        if not self._playing:
            self._playing = True
            self._timer.start()

    def pause(self) -> None:
        self._playing = False
        self._timer.stop()

    def stop(self) -> None:
        self._playing = False
        try:
            self._timer.stop()
        except Exception as exc:
            _LOG.debug("Animation timer stop skipped: %s", exc)

    def toggle(self) -> bool:
        if self._playing:
            self.pause()
        else:
            self.start()
        return self._playing

    def step_frame(self, delta: int) -> int:
        if not self._series_steps:
            self.advance_flow_phase(0.14 * (1 if delta >= 0 else -1))
            return 0
        nxt = (self._current_frame + delta) % len(self._series_steps)
        self.set_frame(nxt)
        return nxt

    def set_frame(self, idx: int) -> Optional[Dict[str, Any]]:
        if not self._series_steps:
            return None
        clamped = max(0, min(len(self._series_steps) - 1, int(idx)))
        self._current_frame = clamped
        meta = self._series_steps[clamped]
        self._pulse_factor = float(meta.get("pulse_factor") or 1.0)

        if self._series_layer_id and self._series_renderer_builder is not None:
            proj = QgsProject.instance()
            lyr = proj.mapLayer(self._series_layer_id) if hasattr(proj, "mapLayer") else None
            if lyr is not None:
                try:
                    rend = self._series_renderer_builder(meta["col_name"])
                    lyr.setRenderer(rend)
                    lyr.triggerRepaint()
                except Exception as exc:
                    _LOG.debug("Time-series frame renderer update skipped: %s", exc)

        if self._on_frame_changed is not None:
            try:
                self._on_frame_changed(clamped, meta)
            except Exception as exc:
                _LOG.debug("Frame changed callback error: %s", exc)
        return meta

    def _find_visible_animated_flow_layers(self) -> List[QgsVectorLayer]:
        proj = QgsProject.instance()
        if not hasattr(proj, "mapLayers"):
            return []
        root = proj.layerTreeRoot() if hasattr(proj, "layerTreeRoot") else None
        out: List[QgsVectorLayer] = []
        for lyr in proj.mapLayers().values():
            if not isinstance(lyr, QgsVectorLayer):
                continue
            gtype = lyr.geometryType() if hasattr(lyr, "geometryType") else QgsWkbTypes.GeometryType.PolygonGeometry
            if gtype != QgsWkbTypes.GeometryType.LineGeometry:
                continue
            flag = str(lyr.customProperty("corestack/animated_flow", "") or "") if hasattr(lyr, "customProperty") else ""
            if flag != "1":
                continue
            if root is not None and hasattr(root, "findLayer"):
                node = root.findLayer(lyr.id())
                if node is not None and hasattr(node, "isVisible") and not node.isVisible():
                    continue
            out.append(lyr)
        return out

    def advance_flow_phase(self, delta_phase: float) -> int:
        """Advance C++ marker-line offset along every visible animated flow layer."""
        self._phase = (self._phase + delta_phase) % 1.0
        marker_line_cls = getattr(_qgis_core, "QgsMarkerLineSymbolLayer", None)
        flow_layers = self._find_visible_animated_flow_layers()
        updated = 0

        for lyr in flow_layers:
            rend = lyr.renderer() if hasattr(lyr, "renderer") else None
            if _advance_renderer_marker_offsets(rend, self._phase, marker_line_cls):
                lyr.triggerRepaint()
                updated += 1
        return updated

    def _on_tick(self) -> None:
        if not self._playing:
            return
        canvas = self._iface.mapCanvas() if (self._iface and hasattr(self._iface, "mapCanvas")) else None
        if canvas is not None and hasattr(canvas, "isDrawing") and canvas.isDrawing():
            return

        # 1. Advance live flowing water arrows & droplets smoothly on every tick
        delta = 0.12 * self._speed * max(0.35, min(2.4, self._pulse_factor))
        self.advance_flow_phase(delta)

        # 2. Step hydrological time-series (14-day WB or seasonal SWB) every N flow ticks
        if self._series_steps:
            self._tick_accum += 1
            if self._tick_accum >= self._ticks_per_step:
                self._tick_accum = 0
                nxt = (self._current_frame + 1) % len(self._series_steps)
                self.set_frame(nxt)

    def export_animation_frames(self, out_dir: Path, *, max_frames: int = 24) -> List[Path]:
        """Export PNG animation frames of the active map canvas for reports/GIFs/videos."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        canvas = self._iface.mapCanvas() if (self._iface and hasattr(self._iface, "mapCanvas")) else None
        if canvas is None:
            return []
        was_playing = self._playing
        self.pause()
        saved: List[Path] = []
        try:
            total = min(max_frames, len(self._series_steps)) if self._series_steps else min(max_frames, 12)
            for idx in range(max(1, total)):
                if self._series_steps:
                    step_idx = int(idx * len(self._series_steps) / max(1, total))
                    self.set_frame(step_idx)
                self.advance_flow_phase(0.16)
                if hasattr(canvas, "refresh"):
                    canvas.refresh()
                if hasattr(canvas, "waitWhileRendering"):
                    canvas.waitWhileRendering()
                dest = out_dir / f"corestack_flow_frame_{idx:03d}.png"
                if hasattr(canvas, "saveAsImage"):
                    canvas.saveAsImage(str(dest))
                    saved.append(dest)
        finally:
            if was_playing:
                self.start()
        return saved
