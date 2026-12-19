"""Mock PyQGIS tests: zip compliance, CoRE Stack Explorer lifecycle, live Inspector, QGIS integrations & 9 Processing algorithms."""

from __future__ import annotations

import ast
import configparser
import importlib
import json
import re
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class _FakeSignal:
    def __init__(self):
        self._cbs = []

    def connect(self, fn):
        self._cbs.append(fn)

    def disconnect(self, fn):
        if fn in self._cbs:
            self._cbs.remove(fn)

    def emit(self, *args, **kwargs):
        for fn in list(self._cbs):
            fn(*args, **kwargs)


class _SignalDescriptor:
    def __set_name__(self, owner, name):
        self._name = f"_sig_{name}"

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        sig = getattr(obj, self._name, None)
        if sig is None:
            sig = _FakeSignal()
            setattr(obj, self._name, sig)
        return sig


def _install_fake_qgis():
    saved = {k: sys.modules[k] for k in list(sys.modules) if k == "qgis" or k.startswith("qgis.")}
    qgis_mod = types.ModuleType("qgis")
    core_mod = types.ModuleType("qgis.core")
    gui_mod = types.ModuleType("qgis.gui")
    pyqt_mod = types.ModuleType("qgis.PyQt")
    qtcore_mod = types.ModuleType("qgis.PyQt.QtCore")
    qtgui_mod = types.ModuleType("qgis.PyQt.QtGui")
    qtwidgets_mod = types.ModuleType("qgis.PyQt.QtWidgets")

    class Qt:
        RightDockWidgetArea = 2
        LeftDockWidgetArea = 1
        Horizontal = 1
        Vertical = 2
        UserRole = 256
        Checked = 2
        Unchecked = 0
        ItemIsUserCheckable = 16
        CrossCursor = 2
        KeepAspectRatio = 1
        SmoothTransformation = 1
        ScrollBarAsNeeded = 0
        ScrollBarAlwaysOff = 1

    class QVariant:
        String = "String"
        Int = "Int"
        Double = "Double"

    class QDate:
        def __init__(self, y, m, d):
            self.y, self.m, self.d = y, m, d

    class QTime:
        def __init__(self, h, m, s):
            self.h, self.m, self.s = h, m, s

    class QDateTime:
        def __init__(self, date, time):
            self.date, self.time = date, time

    class QThread:
        def __init__(self, parent=None):
            self.parent = parent

        def start(self):
            self.run()

        def run(self):
            pass

    class QUrl:
        def __init__(self, s=""):
            self.s = s

    class QTimer:
        def __init__(self, parent=None):
            self.parent = parent
            self._interval = 100
            self._active = False
            self.timeout = _FakeSignal()

        def setInterval(self, ms):
            self._interval = int(ms)

        def start(self):
            self._active = True

        def stop(self):
            self._active = False

        def isActive(self):
            return self._active

    qtcore_mod.Qt = Qt
    qtcore_mod.QVariant = QVariant
    qtcore_mod.QDate = QDate
    qtcore_mod.QTime = QTime
    qtcore_mod.QDateTime = QDateTime
    qtcore_mod.QThread = QThread
    qtcore_mod.QTimer = QTimer
    qtcore_mod.QUrl = QUrl
    qtcore_mod.pyqtSignal = lambda *args, **kwargs: _SignalDescriptor()

    class QIcon:
        def __init__(self, path=""):
            self.path = path

    class QColor:
        def __init__(self, *args):
            self.args = args

        def setAlpha(self, _a):
            pass

        def name(self):
            if self.args and isinstance(self.args[0], str):
                return self.args[0]
            return "#4ee323"

    class QFont:
        Bold = 75

        def __init__(self, family="Sans Serif", size=10, weight=50):
            self.family, self.size, self.weight = family, size, weight
            self.bold = False

        def setBold(self, v):
            self.bold = bool(v)

    class QPixmap:
        def __init__(self, _p=""):
            pass

        def isNull(self):
            return True

        def scaled(self, *args):
            return self

    class QDesktopServices:
        @staticmethod
        def openUrl(_u):
            return True

    qtgui_mod.QIcon = QIcon
    qtgui_mod.QColor = QColor
    qtgui_mod.QFont = QFont
    qtgui_mod.QPixmap = QPixmap
    qtgui_mod.QDesktopServices = QDesktopServices

    class _Widget:
        def __init__(self, *args, **kwargs):
            self._visible = False
            self._text = ""
            self._html = ""
            self._checked = False
            self._enabled = True
            self._items = []
            self._idx = 0
            self._signals_blocked = False
            self._data = {}
            self._flags = 0
            self._check_state = 0
            self._value = 0
            self.clicked = _FakeSignal()
            self.toggled = _FakeSignal()
            self.triggered = _FakeSignal()
            self.returnPressed = _FakeSignal()
            self.textChanged = _FakeSignal()
            self.currentIndexChanged = _FakeSignal()
            self.currentItemChanged = _FakeSignal()
            self.itemClicked = _FakeSignal()
            self.valueChanged = _FakeSignal()

        def setValue(self, v):
            self._value = int(v)
            if not self._signals_blocked:
                self.valueChanged.emit(self._value)

        def value(self):
            return self._value

        def blockSignals(self, v):
            self._signals_blocked = bool(v)

        def setObjectName(self, _n):
            pass

        def setWidget(self, w):
            self._child = w

        def setWidgetResizable(self, _v):
            pass

        def setVerticalScrollBarPolicy(self, _p):
            pass

        def setHorizontalScrollBarPolicy(self, _p):
            pass

        def setStretchFactor(self, *args):
            pass

        def setPlaceholderText(self, _t):
            pass

        def setCheckable(self, _v):
            pass

        def setChecked(self, v):
            self._checked = bool(v)

        def isChecked(self):
            return self._checked

        def setEnabled(self, v):
            self._enabled = bool(v)

        def setOpenExternalLinks(self, _v):
            pass

        def setMinimumHeight(self, _h):
            pass

        def setMaximumHeight(self, _h):
            pass

        def setMinimumWidth(self, _w):
            pass

        def setMaximumWidth(self, _w):
            pass

        def setFixedWidth(self, _w):
            pass

        def setFixedHeight(self, _h):
            pass

        def setHtml(self, h):
            self._html = h

        def toHtml(self):
            return self._html

        def setText(self, t):
            self._text = str(t)

        def text(self):
            return self._text

        def setStyleSheet(self, _s):
            pass

        def setToolTip(self, _t):
            pass

        def setWordWrap(self, _v):
            pass

        def setRange(self, *args):
            pass

        def setPixmap(self, _p):
            pass

        def setSelectionMode(self, _m):
            pass

        def addItem(self, label_or_item, data=None):
            if isinstance(label_or_item, _Widget):
                self._items.append(label_or_item)
            else:
                self._items.append((label_or_item, data))

        def clear(self):
            self._items.clear()
            self._idx = 0

        def count(self):
            return len(self._items)

        def item(self, i):
            return self._items[i]

        def itemData(self, i):
            val = self._items[i]
            return val[1] if isinstance(val, tuple) else val.data(Qt.UserRole)

        def currentData(self):
            if not self._items:
                return None
            val = self._items[self._idx]
            return val[1] if isinstance(val, tuple) else val.data(Qt.UserRole)

        def currentText(self):
            if not self._items:
                return ""
            val = self._items[self._idx]
            return str(val[0]) if isinstance(val, tuple) else val.text()

        def setCurrentIndex(self, idx):
            self._idx = idx

        def selectedItems(self):
            return []

        def setFlags(self, f):
            self._flags = f

        def flags(self):
            return self._flags

        def setCheckState(self, s):
            self._check_state = s

        def checkState(self):
            return self._check_state

        def setData(self, role, val):
            self._data[role] = val

        def data(self, role):
            return self._data.get(role)

        def addTab(self, _w, _title):
            pass

        def show(self):
            self._visible = True

        def hide(self):
            self._visible = False

        def setVisible(self, v):
            self._visible = bool(v)

        def isVisible(self):
            return self._visible

        def raise_(self):
            pass

        def deleteLater(self):
            pass

        def setContentsMargins(self, *args):
            pass

        def setSpacing(self, _s):
            pass

        def addWidget(self, *args, **kwargs):
            pass

        def addLayout(self, *args, **kwargs):
            pass

        def addRow(self, *args, **kwargs):
            pass

        def addStretch(self, *args):
            pass

    class QAbstractItemView:
        ExtendedSelection = 3

    class QMessageBox:
        Yes = 1
        No = 0

        @staticmethod
        def warning(*args, **kwargs):
            pass

        @staticmethod
        def information(*args, **kwargs):
            pass

    class QApplication:
        @staticmethod
        def clipboard():
            return None

    class QFileDialog:
        @staticmethod
        def getSaveFileName(*args, **kwargs):
            return ("", "")

    for name in (
        "QAction",
        "QCheckBox",
        "QComboBox",
        "QDockWidget",
        "QFormLayout",
        "QGroupBox",
        "QHBoxLayout",
        "QLabel",
        "QLineEdit",
        "QListWidget",
        "QListWidgetItem",
        "QProgressBar",
        "QPushButton",
        "QScrollArea",
        "QSlider",
        "QSplitter",
        "QTabWidget",
        "QTextBrowser",
        "QVBoxLayout",
        "QWidget",
    ):
        setattr(qtwidgets_mod, name, type(name, (_Widget,), {}))
    qtwidgets_mod.QAbstractItemView = QAbstractItemView
    qtwidgets_mod.QMessageBox = QMessageBox
    qtwidgets_mod.QApplication = QApplication
    qtwidgets_mod.QFileDialog = QFileDialog

    # --- qgis.core ---
    class QgsCoordinateReferenceSystem:
        def __init__(self, authid="EPSG:4326"):
            self._authid = authid

        def isValid(self):
            return True

        def authid(self):
            return self._authid

    class QgsPointXY:
        def __init__(self, x, y):
            self._x, self._y = float(x), float(y)

        def x(self):
            return self._x

        def y(self):
            return self._y

    class QgsRectangle:
        def __init__(self, x1=0.0, y1=0.0, x2=0.0, y2=0.0):
            self._x1, self._y1 = min(float(x1), float(x2)), min(float(y1), float(y2))
            self._x2, self._y2 = max(float(x1), float(x2)), max(float(y1), float(y2))

        def xMinimum(self):
            return self._x1

        def yMinimum(self):
            return self._y1

        def xMaximum(self):
            return self._x2

        def yMaximum(self):
            return self._y2

        def width(self):
            return self._x2 - self._x1

        def height(self):
            return self._y2 - self._y1

        def isEmpty(self):
            return self.width() <= 0 and self.height() <= 0

        def scale(self, factor):
            cx = (self._x1 + self._x2) / 2.0
            cy = (self._y1 + self._y2) / 2.0
            hw = self.width() * factor / 2.0
            hh = self.height() * factor / 2.0
            self._x1, self._x2 = cx - hw, cx + hw
            self._y1, self._y2 = cy - hh, cy + hh

    class QgsCoordinateTransform:
        def __init__(self, src, dst, ctx):
            pass

        def transform(self, pt):
            return pt

        def transformBoundingBox(self, rect):
            return rect

    class QgsDateTimeRange:
        def __init__(self, begin, end):
            self.begin, self.end = begin, end

    class QgsGeometry:
        def __init__(self, kind="empty", data=None):
            if isinstance(kind, QgsGeometry):
                self.kind = kind.kind
                self.data = kind.data
            else:
                self.kind = kind
                self.data = data

        def isEmpty(self):
            return self.kind == "empty"

        def transform(self, _xform):
            return 0

        def pointOnSurface(self):
            return QgsGeometry.fromPointXY(self.asPoint())

        def centroid(self):
            return QgsGeometry.fromPointXY(self.asPoint())

        def _all_pts(self):
            if self.kind == "point" and isinstance(self.data, QgsPointXY):
                return [self.data]
            if self.kind == "polygon" and self.data:
                return [pt for ring in self.data for pt in ring]
            if self.kind == "multipolygon" and self.data:
                return [pt for poly in self.data for ring in poly for pt in ring]
            if self.kind == "line" and self.data:
                return list(self.data)
            return []

        def boundingBox(self):
            pts = self._all_pts()
            if not pts:
                return QgsRectangle()
            xs = [p.x() for p in pts]
            ys = [p.y() for p in pts]
            return QgsRectangle(min(xs), min(ys), max(xs), max(ys))

        def asPoint(self):
            if self.kind == "point" and isinstance(self.data, QgsPointXY):
                return self.data
            bb = self.boundingBox()
            return QgsPointXY((bb.xMinimum() + bb.xMaximum()) / 2.0, (bb.yMinimum() + bb.yMaximum()) / 2.0)

        def asPolygon(self):
            return self.data if self.kind == "polygon" else []

        def asJson(self):
            if self.kind == "polygon" and self.data:
                return json.dumps(
                    {
                        "type": "Polygon",
                        "coordinates": [[[p.x(), p.y()] for p in ring] for ring in self.data],
                    }
                )
            if self.kind == "point" and isinstance(self.data, QgsPointXY):
                return json.dumps({"type": "Point", "coordinates": [self.data.x(), self.data.y()]})
            if self.kind == "line" and self.data:
                return json.dumps({"type": "LineString", "coordinates": [[p.x(), p.y()] for p in self.data]})
            return ""

        def contains(self, other):
            pt = other.asPoint()
            bb = self.boundingBox()
            return (
                bb.xMinimum() <= pt.x() <= bb.xMaximum()
                and bb.yMinimum() <= pt.y() <= bb.yMaximum()
            )

        def intersects(self, other):
            a = self.boundingBox()
            b = other.boundingBox()
            return not (
                a.xMaximum() < b.xMinimum()
                or b.xMaximum() < a.xMinimum()
                or a.yMaximum() < b.yMinimum()
                or b.yMaximum() < a.yMinimum()
            )

        @staticmethod
        def fromPointXY(pt):
            return QgsGeometry("point", pt)

        @staticmethod
        def fromPolygonXY(rings):
            return QgsGeometry("polygon", rings)

        @staticmethod
        def fromMultiPolygonXY(polys):
            return QgsGeometry("multipolygon", polys)

        @staticmethod
        def fromPolylineXY(pts):
            return QgsGeometry("line", pts)

        @staticmethod
        def fromRect(rect):
            ring = [
                QgsPointXY(rect.xMinimum(), rect.yMinimum()),
                QgsPointXY(rect.xMaximum(), rect.yMinimum()),
                QgsPointXY(rect.xMaximum(), rect.yMaximum()),
                QgsPointXY(rect.xMinimum(), rect.yMaximum()),
                QgsPointXY(rect.xMinimum(), rect.yMinimum()),
            ]
            return QgsGeometry("polygon", [ring])

        @staticmethod
        def unaryUnion(geoms):
            if not geoms:
                return QgsGeometry()
            xs, ys = [], []
            for g in geoms:
                bb = g.boundingBox()
                xs.extend([bb.xMinimum(), bb.xMaximum()])
                ys.extend([bb.yMinimum(), bb.yMaximum()])
            return QgsGeometry.fromRect(QgsRectangle(min(xs), min(ys), max(xs), max(ys)))

    class QgsFeatureRequest:
        def __init__(self):
            self.rect = None

        def setFilterRect(self, rect):
            self.rect = rect
            return self

    class QgsField:
        def __init__(self, name, qtype):
            self._name = name
            self._type = qtype

        def name(self):
            return self._name

        def isNumeric(self):
            return self._type in (QVariant.Int, QVariant.Double)

    class QgsFields:
        def __init__(self, other=None):
            self._fields = list(other._fields) if other is not None else []

        def append(self, field):
            self._fields.append(field)

        def indexOf(self, name):
            for i, f in enumerate(self._fields):
                if f.name() == name:
                    return i
            return -1

        def count(self):
            return len(self._fields)

        def __iter__(self):
            return iter(self._fields)

    class QgsFeature:
        _next_id = 1

        def __init__(self, fields=None):
            self._id = QgsFeature._next_id
            QgsFeature._next_id += 1
            self._fields = fields or QgsFields()
            self._attrs = []
            self._geom = QgsGeometry()

        def id(self):
            return self._id

        def setGeometry(self, g):
            self._geom = g

        def geometry(self):
            return self._geom

        def setAttributes(self, attrs):
            self._attrs = list(attrs)

        def attributes(self):
            return list(self._attrs)

        def __getitem__(self, key):
            idx = key if isinstance(key, int) else self._fields.indexOf(key)
            return self._attrs[idx]

    class _Meta:
        def __init__(self):
            self.abstract = ""
            self.title = ""
            self.identifier = ""

        def setAbstract(self, a):
            self.abstract = a

        def setTitle(self, t):
            self.title = t

        def setIdentifier(self, i):
            self.identifier = i

    class _TemporalProps:
        def __init__(self):
            self.active = False
            self.range = None

        def setIsActive(self, v):
            self.active = bool(v)

        def setFixedTemporalRange(self, r):
            self.range = r

    class _RasterBlock:
        def __init__(self, val_fn, rect, cols, rows):
            self._val_fn = val_fn
            self._rect = rect
            self._cols = cols
            self._rows = rows

        def isValid(self):
            return True

        def isNoData(self, r, c):
            return self.value(r, c) is None

        def value(self, r, c):
            dx = self._rect.width() / float(max(1, self._cols))
            dy = self._rect.height() / float(max(1, self._rows))
            x = self._rect.xMinimum() + (c + 0.5) * dx
            y = self._rect.yMaximum() - (r + 0.5) * dy
            return self._val_fn(x, y)

    class _MockRasterProvider:
        def __init__(self, sample_fn=None):
            self._sample_fn = sample_fn

        def sample(self, pt, _band=1):
            if self._sample_fn is None:
                return (None, False)
            val = self._sample_fn(pt.x(), pt.y())
            return (val, val is not None)

        def block(self, _band, rect, cols, rows):
            if self._sample_fn is None:
                return None
            return _RasterBlock(self._sample_fn, rect, cols, rows)

    class _MockVectorProvider:
        def __init__(self, layer):
            self._layer = layer

        def addAttributes(self, fields):
            for f in fields:
                self._layer._fields.append(f)

        def addFeatures(self, feats):
            self._layer._features.extend(feats)

    class _BaseLayer:
        _c = 0

        def __init__(self, uri, name, provider):
            _BaseLayer._c += 1
            self._id = f"lyr_{_BaseLayer._c}"
            self.uri = uri
            self._name = name
            self._provider_type = provider
            self.aliases = {}
            self.custom_props = {}
            self.styled_qml = None
            self.renderer_obj = types.SimpleNamespace(setSymbol=lambda _s: None)
            self._meta = _Meta()
            self._fields = QgsFields()
            self._features = []
            self._selected = []
            self._geom_type = 2
            self._crs = QgsCoordinateReferenceSystem("EPSG:4326")
            self._extent = QgsRectangle(87.0, 24.0, 87.3, 24.3)
            self._temporal = _TemporalProps()
            self._dp = None

        def id(self):
            return self._id

        def name(self):
            return self._name

        def source(self):
            return self.uri

        def providerType(self):
            return self._provider_type

        def crs(self):
            return self._crs

        def extent(self):
            return self._extent

        def isValid(self):
            return True

        def fields(self):
            return self._fields

        def updateFields(self):
            pass

        def updateExtents(self):
            pass

        def getFeatures(self, req=None):
            if req is not None and getattr(req, "rect", None) is not None:
                rect_geom = QgsGeometry.fromRect(req.rect)
                return [
                    f
                    for f in self._features
                    if f.geometry() and not f.geometry().isEmpty() and f.geometry().intersects(rect_geom)
                ]
            return list(self._features)

        def selectedFeatures(self):
            return list(self._selected)

        def selectByExpression(self, _expr):
            self._selected = list(self._features)

        def selectByIds(self, ids):
            id_set = set(ids)
            self._selected = [f for f in self._features if f.id() in id_set]

        def selectedFeatureCount(self):
            return len(self._selected)

        def dataProvider(self):
            return self._dp

        def geometryType(self):
            return self._geom_type

        def setFieldAlias(self, idx, alias):
            self.aliases[idx] = alias

        def attributeAlias(self, idx):
            return self.aliases.get(idx, "")

        def setCustomProperty(self, key, val):
            self.custom_props[key] = val

        def customProperty(self, key, default=""):
            return self.custom_props.get(key, default)

        def temporalProperties(self):
            return self._temporal

        def loadNamedStyle(self, path):
            self.styled_qml = path
            return ("", True)

        def setRenderer(self, r):
            self.renderer_obj = r

        def renderer(self):
            return self.renderer_obj

        def triggerRepaint(self):
            pass

        def metadata(self):
            return self._meta

        def setMetadata(self, m):
            self._meta = m

    class QgsVectorLayer(_BaseLayer):
        def __init__(self, uri, name, provider):
            super().__init__(uri, name, provider)
            self._dp = _MockVectorProvider(self)
            low = str(uri).lower()
            if low.startswith("linestring") or low.startswith("multilinestring"):
                self._geom_type = 1
            elif low.startswith("point") or low.startswith("multipoint"):
                self._geom_type = 0

    class QgsRasterLayer(_BaseLayer):
        def __init__(self, uri, name, provider, sample_fn=None):
            super().__init__(uri, name, provider)
            self._dp = _MockRasterProvider(sample_fn)

    class _LayerNode:
        def __init__(self, lyr):
            self._lyr = lyr

        def isVisible(self):
            return True

    class _LayerGroup:
        def __init__(self, name):
            self.name = name
            self.groups = {}
            self.layers = []

        def findGroup(self, n):
            return self.groups.get(n)

        def insertGroup(self, _idx, n):
            g = _LayerGroup(n)
            self.groups[n] = g
            return g

        def addGroup(self, n):
            return self.insertGroup(0, n)

        def insertLayer(self, _idx, lyr):
            self.layers.insert(0, lyr)

        def addLayer(self, lyr):
            self.layers.append(lyr)

        def layerOrder(self):
            out = list(self.layers)
            for g in self.groups.values():
                out.extend(g.layerOrder())
            return out

        def findLayer(self, lyr_id):
            for lyr in self.layerOrder():
                if lyr.id() == lyr_id:
                    return _LayerNode(lyr)
            return None

    class _LayoutManager:
        def __init__(self):
            self.layouts = {}

        def layoutByName(self, n):
            return self.layouts.get(n)

        def removeLayout(self, lyr):
            self.layouts.pop(lyr.name, None)

        def addLayout(self, lyr):
            self.layouts[lyr.name] = lyr

    class QgsProject:
        _inst = None

        def __init__(self):
            self._layers = {}
            self._root = _LayerGroup("root")
            self._layout_mgr = _LayoutManager()

        @classmethod
        def instance(cls):
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

        def layerTreeRoot(self):
            return self._root

        def layoutManager(self):
            return self._layout_mgr

        def mapLayers(self):
            return dict(self._layers)

        def mapLayer(self, lid):
            return self._layers.get(lid)

        def removeMapLayer(self, lid):
            self._layers.pop(lid, None)

        def addMapLayer(self, layer, add_to_legend=True):
            self._layers[layer.id()] = layer
            if add_to_legend:
                self._root.insertLayer(0, layer)

    class QgsSettings:
        _store = {}

        def value(self, k, default=None):
            return self._store.get(k, default)

        def setValue(self, k, v):
            self._store[k] = v

    class QgsProcessingProvider:
        def __init__(self):
            self._algs = []

        def addAlgorithm(self, alg):
            self._algs.append(alg)

    class QgsProcessingAlgorithm:
        def __init__(self):
            self._params = []

        def addParameter(self, p):
            self._params.append(p)

        def parameterAsSource(self, p, k, _c):
            return p.get(k)

        def parameterAsVectorLayer(self, p, k, _c):
            return p.get(k)

        def parameterAsRasterLayer(self, p, k, _c):
            return p.get(k)

        def parameterAsString(self, p, k, _c):
            return str(p.get(k, ""))

        def parameterAsEnum(self, p, k, _c):
            return int(p.get(k, 0))

        def parameterAsInt(self, p, k, _c):
            return int(p.get(k, 0))

        def parameterAsBool(self, p, k, _c):
            return bool(p.get(k, False))

        def parameterAsExtent(self, p, k, _c, _crs=None):
            return p.get(k)

        def parameterAsSink(self, p, k, _c, fields, wkb, crs):
            sink = p[k]
            sink.fields = fields
            return sink, "memory:out"

    class QgsProcessingLayerPostProcessorInterface:
        pass

    class QgsProcessingContext:
        class LayerDetails:
            def __init__(self, name, project, key):
                self.name = name
                self.post = None

            def setPostProcessor(self, pp):
                self.post = pp

    class _Registry:
        def __init__(self):
            self.providers = []

        def addProvider(self, p):
            p.loadAlgorithms()
            self.providers.append(p)

        def removeProvider(self, p):
            if p in self.providers:
                self.providers.remove(p)

    class QgsApplication:
        _reg = _Registry()

        @classmethod
        def processingRegistry(cls):
            return cls._reg

    class QgsLocatorFilter:
        resultFetched = _SignalDescriptor()

        def __init__(self, parent=None):
            pass

    class QgsLocatorResult:
        def __init__(self):
            self.filter = None
            self.displayString = ""
            self.description = ""
            self.userData = None

    class QgsPalettedRasterRenderer:
        class Class:
            def __init__(self, val, color, label):
                self.value, self.val, self.color, self.label = val, val, color, label

        def __init__(self, _dp, _band, entries):
            self.entries = entries

        def classes(self):
            return list(self.entries)

    class QgsRenderContext:
        pass

    class QgsCategorizedSymbolRenderer:
        def __init__(self, field, categories):
            self.field = field
            self._categories = list(categories)

        def categories(self):
            return list(self._categories)

        def symbols(self, _ctx=None):
            return [c.symbol() for c in self._categories]

    class QgsSingleSymbolRenderer:
        def __init__(self, sym):
            self._sym = sym

        def symbol(self):
            return self._sym

        def symbols(self, _ctx=None):
            return [self._sym]

    class QgsRendererCategory:
        def __init__(self, val, sym, label):
            self.val, self.sym, self.label = val, sym, label

        def symbol(self):
            return self.sym

    class QgsMarkerLineSymbolLayer:
        def __init__(self, rotate=True, interval=10.0):
            self._rotate = rotate
            self._interval = float(interval)
            self._offset = 0.0
            self._sub = None

        def setInterval(self, iv):
            self._interval = float(iv)

        def interval(self):
            return self._interval

        def setOffsetAlongLine(self, off):
            self._offset = float(off)

        def offsetAlongLine(self):
            return self._offset

        def setRotateMarker(self, v):
            self._rotate = bool(v)

        def setSubSymbol(self, s):
            self._sub = s

    class QgsRaster:
        class IdentifyFormat:
            IdentifyFormatValue = 1

        IdentifyFormatValue = 1

    class QgsUnitTypes:
        class LayoutUnit:
            LayoutMillimeters = 0

        class DistanceUnit:
            DistanceKilometers = 1

        LayoutMillimeters = 0
        DistanceKilometers = 1

    class QgsLayoutPoint:
        def __init__(self, x, y, unit=0):
            self.x, self.y, self.unit = x, y, unit

    class QgsLayoutSize:
        def __init__(self, w, h, unit=0):
            self.w, self.h, self.unit = w, h, unit

    class _LayoutItem:
        def __init__(self, layout):
            self.layout = layout
            self.text = ""
            self.title = ""
            self.extent = None

        def setRect(self, *args):
            pass

        def attemptMove(self, _p):
            pass

        def attemptResize(self, _s):
            pass

        def setExtent(self, ext):
            self.extent = ext

        def setFrameEnabled(self, _v):
            pass

        def setText(self, t):
            self.text = t

        def setTitle(self, t):
            self.title = t

        def setFont(self, _f):
            pass

        def setLinkedMap(self, _m):
            pass

        def setStyle(self, _s):
            pass

        def setUnits(self, _u):
            pass

        def setUnitLabel(self, _l):
            pass

        def setPicturePath(self, p):
            self.picture_path = p

    class QgsPrintLayout:
        def __init__(self, project):
            self.project = project
            self.name = ""
            self.items = []

        def initializeDefaults(self):
            pass

        def setName(self, n):
            self.name = n

        def addLayoutItem(self, item):
            self.items.append(item)

    class QgsProcessing:
        class SourceType:
            TypeVectorAnyGeometry = 0
            TypeVectorLine = 1
            TypeVectorPolygon = 2
            TypeVector = 5

        TypeVectorAnyGeometry = 0
        TypeVectorLine = 1
        TypeVectorPolygon = 2
        TypeVector = 5

    class QgsWkbTypes:
        class Type:
            NoGeometry = 0
            Point = 1
            LineString = 2
            Polygon = 3

        class GeometryType:
            PointGeometry = 0
            LineGeometry = 1
            PolygonGeometry = 2

        NoGeometry = 0
        Point = 1
        LineString = 2
        Polygon = 3
        PointGeometry = 0
        LineGeometry = 1
        PolygonGeometry = 2

    class QgsProcessingException(RuntimeError):
        pass

    class _Param:
        class Type:
            Integer = 0
            Double = 1

        Integer = 0
        Double = 1

        def __init__(self, *args, **kwargs):
            pass

    class _Sym:
        def __init__(self):
            self._layers = []

        def setOpacity(self, _o):
            pass

        def appendSymbolLayer(self, sl):
            self._layers.append(sl)

        def symbolLayers(self):
            return list(self._layers)

    core_mod.QgsApplication = QgsApplication
    core_mod.QgsCategorizedSymbolRenderer = QgsCategorizedSymbolRenderer
    core_mod.QgsCoordinateReferenceSystem = QgsCoordinateReferenceSystem
    core_mod.QgsCoordinateTransform = QgsCoordinateTransform
    core_mod.QgsDateTimeRange = QgsDateTimeRange
    core_mod.QgsFeature = QgsFeature
    core_mod.QgsFeatureRequest = QgsFeatureRequest
    core_mod.QgsField = QgsField
    core_mod.QgsFields = QgsFields
    core_mod.QgsFillSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsGeometry = QgsGeometry
    core_mod.QgsGraduatedSymbolRenderer = lambda fld, rngs: types.SimpleNamespace(field=fld, ranges=rngs)
    core_mod.QgsLayoutItemLabel = type("QgsLayoutItemLabel", (_LayoutItem,), {})
    core_mod.QgsLayoutItemLegend = type("QgsLayoutItemLegend", (_LayoutItem,), {})
    core_mod.QgsLayoutItemMap = type("QgsLayoutItemMap", (_LayoutItem,), {})
    core_mod.QgsLayoutItemPicture = type("QgsLayoutItemPicture", (_LayoutItem,), {})
    core_mod.QgsLayoutItemScaleBar = type("QgsLayoutItemScaleBar", (_LayoutItem,), {})
    core_mod.QgsLayoutPoint = QgsLayoutPoint
    core_mod.QgsLayoutSize = QgsLayoutSize
    core_mod.QgsLineSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsLocatorFilter = QgsLocatorFilter
    core_mod.QgsLocatorResult = QgsLocatorResult
    core_mod.QgsMarkerLineSymbolLayer = QgsMarkerLineSymbolLayer
    core_mod.QgsMarkerSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsPalettedRasterRenderer = QgsPalettedRasterRenderer
    core_mod.QgsPointXY = QgsPointXY
    core_mod.QgsPrintLayout = QgsPrintLayout
    core_mod.QgsProcessing = QgsProcessing
    core_mod.QgsProcessingAlgorithm = QgsProcessingAlgorithm
    core_mod.QgsProcessingContext = QgsProcessingContext
    core_mod.QgsProcessingException = QgsProcessingException
    core_mod.QgsProcessingLayerPostProcessorInterface = QgsProcessingLayerPostProcessorInterface
    core_mod.QgsProcessingParameterBoolean = _Param
    core_mod.QgsProcessingParameterEnum = _Param
    core_mod.QgsProcessingParameterExtent = _Param
    core_mod.QgsProcessingParameterFeatureSink = _Param
    core_mod.QgsProcessingParameterFeatureSource = _Param
    core_mod.QgsProcessingParameterNumber = _Param
    core_mod.QgsProcessingParameterRasterLayer = _Param
    core_mod.QgsProcessingParameterString = _Param
    core_mod.QgsProcessingParameterVectorLayer = _Param
    core_mod.QgsProcessingProvider = QgsProcessingProvider
    core_mod.QgsProject = QgsProject
    core_mod.QgsRaster = QgsRaster
    core_mod.QgsRasterLayer = QgsRasterLayer
    core_mod.QgsRectangle = QgsRectangle
    core_mod.QgsRenderContext = QgsRenderContext
    core_mod.QgsRendererCategory = QgsRendererCategory
    core_mod.QgsRendererRange = lambda lo, hi, sym, lbl: types.SimpleNamespace(lo=lo, hi=hi, lbl=lbl, symbol=lambda: sym)
    core_mod.QgsSettings = QgsSettings
    core_mod.QgsSingleSymbolRenderer = QgsSingleSymbolRenderer
    core_mod.QgsUnitTypes = QgsUnitTypes
    core_mod.QgsVectorLayer = QgsVectorLayer
    core_mod.QgsWkbTypes = QgsWkbTypes

    class QgsMapToolEmitPoint:
        def __init__(self, canvas):
            self._canvas = canvas

        def setCursor(self, _c):
            pass

        def toMapCoordinates(self, pos):
            return pos

    class QgsRubberBand:
        def __init__(self, canvas, gtype):
            self.gtype = gtype
            self.last_geometry = None
            self.reset_count = 0

        def setColor(self, _c):
            pass

        def setFillColor(self, _c):
            pass

        def setWidth(self, _w):
            pass

        def setIcon(self, _i):
            pass

        def setIconSize(self, _s):
            pass

        def setToGeometry(self, geom, _l=None):
            self.last_geometry = geom

        def reset(self, _t):
            self.last_geometry = None
            self.reset_count += 1

    QgsRubberBand.ICON_CIRCLE = 4
    gui_mod.QgsMapToolEmitPoint = QgsMapToolEmitPoint
    gui_mod.QgsRubberBand = QgsRubberBand

    qgis_mod.core = core_mod
    qgis_mod.gui = gui_mod
    qgis_mod.PyQt = pyqt_mod
    pyqt_mod.QtCore = qtcore_mod
    pyqt_mod.QtGui = qtgui_mod
    pyqt_mod.QtWidgets = qtwidgets_mod

    sys.modules["qgis"] = qgis_mod
    sys.modules["qgis.core"] = core_mod
    sys.modules["qgis.gui"] = gui_mod
    sys.modules["qgis.PyQt"] = pyqt_mod
    sys.modules["qgis.PyQt.QtCore"] = qtcore_mod
    sys.modules["qgis.PyQt.QtGui"] = qtgui_mod
    sys.modules["qgis.PyQt.QtWidgets"] = qtwidgets_mod
    return saved


def _restore_qgis(saved):
    prefixes = (
        "qgis",
        "corestack_qgis.plugin",
        "corestack_qgis.ui",
        "corestack_qgis.locator",
        "corestack_qgis.map_tool",
        "corestack_qgis.inspector",
        "corestack_qgis.qgis_integrations",
        "corestack_qgis.styling",
        "corestack_qgis.processing_provider",
    )
    for k in list(sys.modules):
        if k == "qgis" or any(k.startswith(p) for p in prefixes):
            sys.modules.pop(k, None)
    sys.modules.update(saved)


class _FakeSink:
    def __init__(self):
        self.features = []

    def addFeature(self, f):
        self.features.append(f)


class _FakeFeedback:
    def __init__(self):
        self.infos = []

    def isCanceled(self):
        return False

    def setProgress(self, _p):
        pass

    def pushInfo(self, msg):
        self.infos.append(msg)


class TestCoreStackPluginPackagingAndLifecycle(unittest.TestCase):
    def test_plugins_qgis_org_zip_compliance(self):
        meta_cfg = configparser.ConfigParser()
        meta_cfg.read(ROOT / "corestack_qgis" / "metadata.txt", encoding="utf-8")
        ver = meta_cfg["general"]["version"].strip()
        zip_path = ROOT / "dist" / f"qgis-corestack-{ver}.zip"
        self.assertTrue(zip_path.is_file(), f"Run scripts/package_plugin.py first: {zip_path}")
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            self.assertTrue(names)
            for name in names:
                self.assertTrue(name.startswith("corestack_qgis/"), f"Bad top-level zip entry: {name}")
                self.assertNotIn("__pycache__", name)
                self.assertNotIn("Zone.Identifier", name)
            self.assertIn("corestack_qgis/__init__.py", names)
            self.assertIn("corestack_qgis/metadata.txt", names)
            self.assertIn("corestack_qgis/LICENSE", names)
            self.assertIn("corestack_qgis/icons/icon.png", names)
            self.assertIn("corestack_qgis/icons/inspector_icon.png", names)
            self.assertIn("corestack_qgis/icons/icon.svg", names)
            self.assertIn("corestack_qgis/inspector.py", names)
            self.assertIn("corestack_qgis/qgis_integrations.py", names)
            self.assertIn("corestack_qgis/core/meaning.py", names)
            self.assertIn("corestack_qgis/core/charts.py", names)
            self.assertIn("corestack_qgis/core/analytics.py", names)
            self.assertIn("corestack_qgis/core/water_flow.py", names)
            self.assertIn("corestack_qgis/resources/stac_catalog_index.json", names)
            self.assertIn("corestack_qgis/resources/stac_metadata_registry.json", names)

            icon_bytes = zf.read("corestack_qgis/icons/icon.png")
            self.assertTrue(icon_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertLess(len(icon_bytes), 65_536)
            svg_txt = zf.read("corestack_qgis/icons/icon.svg").decode("utf-8")
            self.assertIn("<svg", svg_txt)
            self.assertNotIn("data:image/png", svg_txt)

            license_txt = zf.read("corestack_qgis/LICENSE").decode("utf-8")
            self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", license_txt)

            cfg = configparser.ConfigParser()
            cfg.read_string(zf.read("corestack_qgis/metadata.txt").decode("utf-8"))
            self.assertEqual(cfg["general"]["name"], "CoRE Stack Explorer")
            self.assertEqual(cfg["general"]["version"], ver)
            self.assertEqual(cfg["general"]["author"], "Amit Kumar")
            self.assertEqual(cfg["general"]["email"], "k.a.m.i.t@protonmail.com")
            self.assertEqual(cfg["general"]["hasProcessingProvider"], "yes")

    def test_mock_pyqgis_lifecycle_inspector_integrations_and_nine_algorithms(self):
        saved = _install_fake_qgis()
        try:
            from qgis.core import (
                QgsApplication,
                QgsCoordinateReferenceSystem,
                QgsFeature,
                QgsField,
                QgsFields,
                QgsGeometry,
                QgsPalettedRasterRenderer,
                QgsPointXY,
                QgsProject,
                QgsRasterLayer,
                QgsRectangle,
                QgsVectorLayer,
                QgsWkbTypes,
            )
            from qgis.PyQt.QtCore import QVariant
            from qgis.PyQt.QtGui import QColor

            import corestack_qgis
            from corestack_qgis.core import ParsedStacItem
            from corestack_qgis.inspector import inspect_loaded_qgis_layers, render_inspector_html
            from corestack_qgis.qgis_integrations import (
                apply_indicator_choropleth_qgis,
                compute_polygon_aoi_breakdown_qgis,
                configure_temporal_properties_on_loaded_layers,
                create_watershed_print_layout,
                explore_vector_indicator_qgis,
                run_custom_suitability_layer_qgis,
                run_nrm_suitability_layer_qgis,
                select_indicator_extremes_qgis,
            )
            from corestack_qgis.styling import StacLayerPostProcessor

            importlib.reload(corestack_qgis)

            extents = []
            opened_layouts = []
            canvas = types.SimpleNamespace(
                mapSettings=lambda: types.SimpleNamespace(
                    destinationCrs=lambda: QgsCoordinateReferenceSystem("EPSG:4326")
                ),
                mapUnitsPerPixel=lambda: 0.0001,
                extent=lambda: QgsRectangle(87.0, 24.0, 87.3, 24.3),
                setExtent=lambda r: extents.append(r),
                refresh=lambda: None,
                mapTool=lambda: None,
                setMapTool=lambda _t: None,
                unsetMapTool=lambda _t: None,
            )
            locators = []
            iface = types.SimpleNamespace(
                mainWindow=lambda: None,
                mapCanvas=lambda: canvas,
                addDockWidget=lambda _a, _d: None,
                removeDockWidget=lambda _d: None,
                addToolBarIcon=lambda _a: None,
                removeToolBarIcon=lambda _a: None,
                addPluginToWebMenu=lambda _m, _a: None,
                removePluginWebMenu=lambda _m, _a: None,
                registerLocatorFilter=lambda f: locators.append(f),
                deregisterLocatorFilter=lambda f: locators.remove(f),
                openLayoutDesigner=lambda layout: opened_layouts.append(layout),
            )

            with mock.patch(
                "corestack_qgis.core.stac_client.CoreStackStacClient.fetch_block_collection",
                return_value=({}, []),
            ):
                plugin = corestack_qgis.classFactory(iface)
                plugin.initGui()

            self.assertEqual(len(locators), 1)
            self.assertEqual(len(QgsApplication.processingRegistry().providers), 1)

            # 1. Verify Provider name & all 10 Processing algorithms
            provider = QgsApplication.processingRegistry().providers[0]
            self.assertEqual(provider.name(), "CoRE Stack")
            algs = {a.name(): a for a in provider._algs}
            self.assertEqual(
                set(algs.keys()),
                {
                    "fetch_stac_layers",
                    "watershed_stress_diagnostic",
                    "trace_watershed_network",
                    "aoi_landscape_breakdown",
                    "nrm_site_suitability",
                    "merge_dedup_mws",
                    "batch_stac_dossier",
                    "socio_env_stac_synthesis",
                    "enrich_location_codes",
                    "simulate_water_flow",
                },
            )

            # 2. Populate project with mock loaded rasters (CLART, LULC 2017, LULC 2023, Slope %)
            #    and mock loaded vectors (MWS Water Balance polygon + NREGA point)
            project = QgsProject.instance()

            r_clart = QgsRasterLayer("clart.tif", "CLART (Masalia)", "gdal", sample_fn=lambda x, y: 1.0)
            r_clart.setCustomProperty("corestack/layer_key", "clart_raster")
            r_clart.setRenderer(
                QgsPalettedRasterRenderer(
                    r_clart.dataProvider(),
                    1,
                    [QgsPalettedRasterRenderer.Class(1, QColor("#4ee323"), "Good Recharge")],
                )
            )
            project.addMapLayer(r_clart)

            r_lulc_17 = QgsRasterLayer("lulc_2017.tif", "LULC 2017 (Masalia)", "gdal", sample_fn=lambda x, y: 8.0)
            r_lulc_17.setCustomProperty("corestack/layer_key", "land_use_land_cover_raster")
            r_lulc_17.setCustomProperty("corestack/year", "2017")
            project.addMapLayer(r_lulc_17)

            r_lulc_23 = QgsRasterLayer("lulc_2023.tif", "LULC 2023 (Masalia)", "gdal", sample_fn=lambda x, y: 10.0)
            r_lulc_23.setCustomProperty("corestack/layer_key", "land_use_land_cover_raster")
            r_lulc_23.setCustomProperty("corestack/year", "2023")
            project.addMapLayer(r_lulc_23)

            r_slope = QgsRasterLayer("slope.tif", "Slope Percentage (Masalia)", "gdal", sample_fn=lambda x, y: 2.5)
            r_slope.setCustomProperty("corestack/layer_key", "slope_percentage_raster")
            project.addMapLayer(r_slope)

            v_mws = QgsVectorLayer("mws_wb.geojson", "Change in Well Depth (Masalia)", "ogr")
            v_mws.setCustomProperty("corestack/layer_key", "change_in_well_depth_vector")
            v_mws._fields.append(QgsField("uid", QVariant.String))
            v_mws._fields.append(QgsField("area_in_ha", QVariant.Double))
            v_mws._fields.append(QgsField("2020_2021", QVariant.Double))
            v_mws._fields.append(QgsField("2021_2022", QVariant.Double))
            v_mws._fields.append(QgsField("Net2020_25", QVariant.Double))
            mws_poly = QgsGeometry.fromRect(QgsRectangle(87.05, 24.05, 87.25, 24.25))
            f_mws = QgsFeature(v_mws.fields())
            f_mws.setGeometry(mws_poly)
            f_mws.setAttributes(["12_404", 512.0, -0.4, -0.9, -1.3])
            v_mws._features.append(f_mws)
            project.addMapLayer(v_mws)

            v_nrega = QgsVectorLayer("nrega.geojson", "NREGA Assets (Masalia)", "ogr")
            v_nrega._geom_type = QgsWkbTypes.PointGeometry
            v_nrega.setCustomProperty("corestack/layer_key", "nrega_vector")
            v_nrega._fields.append(QgsField("Work_Name", QVariant.String))
            v_nrega._fields.append(QgsField("Total_persondays", QVariant.Int))
            f_nr = QgsFeature(v_nrega.fields())
            f_nr.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(87.13, 24.14)))
            f_nr.setAttributes(["Percolation Tank Construction", 320])
            v_nrega._features.append(f_nr)
            project.addMapLayer(v_nrega)

            # 3. Test live CoRE Stack Inspector at (24.14, 87.13) + exact polygon canvas highlight!
            plugin.inspect_point_on_canvas(24.14, 87.13)
            self.assertIsNotNone(plugin._rubber_band.last_geometry)
            self.assertEqual(plugin._rubber_band.last_geometry.kind, "polygon")

            insp = inspect_loaded_qgis_layers(
                iface, 24.14, 87.13, stac_index=plugin.stac_index, metadata_registry=plugin.metadata_registry
            )
            self.assertEqual(len(insp["raster_hits"]), 4)
            self.assertEqual(len(insp["vector_hits"]), 2)
            self.assertEqual(insp["mws_uid"], "12_404")
            self.assertIn("land_use_land_cover_raster", insp["raster_trajectories"])
            traj = insp["raster_trajectories"]["land_use_land_cover_raster"]
            self.assertIn("Single Kharif Cropping (2017)", traj["summary"])
            self.assertIn("Double Cropping (2023)", traj["summary"])

            insp_html = render_inspector_html(insp)
            self.assertIn("Good Recharge", insp_html)
            self.assertIn("Multi-Year Pixel Trajectory", insp_html)
            self.assertIn("data:image/png;base64,", insp_html)
            self.assertIn("Percolation Tank Construction", insp_html)

            # 4. Test Custom AOI Polygon Zonal Breakdown (direct + Processing algorithm)
            aoi = QgsVectorLayer("memory", "My Village AOI", "memory")
            f_aoi = QgsFeature(aoi.fields())
            f_aoi.setGeometry(QgsGeometry.fromRect(QgsRectangle(87.10, 24.10, 87.18, 24.18)))
            aoi._features.append(f_aoi)
            aoi_res = compute_polygon_aoi_breakdown_qgis(aoi, grid_max_dim=20)
            self.assertGreater(aoi_res["area_ha"], 0.0)
            self.assertGreaterEqual(len(aoi_res["raster_summaries"]), 3)
            clart_sum = next(r for r in aoi_res["raster_summaries"] if r["layer_key"] == "clart_raster")
            self.assertEqual(clart_sum["classes"][0]["class_name"], "Good Recharge")
            self.assertEqual(clart_sum["classes"][0]["percent"], 100.0)

            fb = _FakeFeedback()
            ctx = types.SimpleNamespace(transformContext=lambda: None, project=lambda: project)
            aoi_sink = _FakeSink()
            aoi_out = algs["aoi_landscape_breakdown"].processAlgorithm(
                {"AOI_LAYER": aoi, "SELECTED_ONLY": False, "GRID_MAX_DIM": 20, "OUTPUT": aoi_sink},
                ctx,
                fb,
            )
            self.assertGreater(len(aoi_sink.features), 0)
            self.assertIn("Good Recharge", aoi_out["SUMMARY_HTML"])

            # 5. Test Programmable NRM Site Suitability (direct + Processing algorithm)
            suit_lyr, suit_stats = run_nrm_suitability_layer_qgis(
                "percolation_tank", QgsRectangle(87.10, 24.10, 87.18, 24.18), grid_dim=20
            )
            self.assertIsNotNone(suit_lyr)
            self.assertGreater(suit_stats["high_ha"], 0.0)

            suit_sink = _FakeSink()
            suit_out = algs["nrm_site_suitability"].processAlgorithm(
                {"PRESET": 1, "EXTENT": QgsRectangle(87.10, 24.10, 87.18, 24.18), "GRID_DIM": 20, "OUTPUT": suit_sink},
                ctx,
                fb,
            )
            self.assertGreater(suit_out["HIGH_HA"], 0.0)
            self.assertGreater(len(suit_sink.features), 0)

            # 6. Test Ridge-to-Valley Processing Algorithm on mock connectivity source
            c_fields = QgsFields()
            c_fields.append(QgsField("uid", QVariant.String))
            c_fields.append(QgsField("upstream", QVariant.String))
            c_fields.append(QgsField("downstream", QVariant.String))
            c_feats = []
            for uid, up, dn, x0 in [("UP1", "", "MID1", 87.0), ("MID1", "UP1", "DN1", 87.1), ("DN1", "MID1", "", 87.2)]:
                cf = QgsFeature(c_fields)
                cf.setGeometry(QgsGeometry.fromRect(QgsRectangle(x0, 24.0, x0 + 0.05, 24.05)))
                cf.setAttributes([uid, up, dn])
                c_feats.append(cf)
            conn_src = types.SimpleNamespace(
                fields=lambda: c_fields,
                sourceCrs=lambda: QgsCoordinateReferenceSystem("EPSG:4326"),
                getFeatures=lambda: c_feats,
            )
            net_sink = _FakeSink()
            net_out = algs["trace_watershed_network"].processAlgorithm(
                {"CONNECTIVITY_LAYER": conn_src, "SEED_UIDS": "MID1", "MAX_HOPS": 10, "OUTPUT": net_sink},
                ctx,
                fb,
            )
            self.assertEqual(net_out["UPSTREAM_COUNT"], 1)
            self.assertEqual(net_out["DOWNSTREAM_COUNT"], 1)
            self.assertEqual(len(net_sink.features), 3)

            # 7. Test QGIS Temporal Controller Setup & Print-Ready Map Layout Composer
            t_res = configure_temporal_properties_on_loaded_layers(project)
            self.assertEqual(t_res["configured_count"], 2)
            self.assertEqual(t_res["min_year"], 2017)
            self.assertEqual(t_res["max_year"], 2023)
            self.assertTrue(r_lulc_17.temporalProperties().active)
            self.assertEqual(r_lulc_23.temporalProperties().range.begin.date.y, 2023)

            layout = create_watershed_print_layout(
                iface,
                title="Masalia Watershed Plan",
                subtitle="Dumka, Jharkhand",
                summary_lines=["CLART Good Recharge: 48%", "GW Stress MWS: 12_404"],
            )
            self.assertIsNotNone(layout)
            self.assertEqual(len(layout.items), 7)
            self.assertEqual(len(opened_layouts), 1)
            self.assertIn("Masalia Watershed Plan", project.layoutManager().layouts)

            # 7b. Test project-level layer deduplication (added -> reused -> replaced)
            dedup_item = ParsedStacItem(
                item_id="jharkhand_dumka_masalia_clart_raster",
                item_url="https://catalog.stac.core-stack.org/masalia/clart.json",
                title="CLART Masalia",
                description="CLART recharge classes",
                bbox=None,
                proj_code="EPSG:4326",
                gsd=30.0,
                start_datetime="",
                end_datetime="",
                keywords=["clart"],
                data_href="https://example.org/clart.tif",
                data_media_type="image/tiff",
                style_href="",
                thumbnail_href="",
                gee_asset_href="",
                drive_link_href="",
                table_columns=[],
                classification_classes=[{"value": 1, "name": "Good Recharge", "color_hint": "4ee323"}],
                raw={},
            )
            r_add = plugin.add_prepared_stac_layer(
                item=dedup_item, data_path=Path("/tmp/clart_masalia.tif"), qml_path=None,
                layer_key="clart_raster", theme="Hydrology", group_label="Masalia", scope_id="jharkhand/dumka/masalia",
            )
            self.assertEqual(r_add["status"], "added")
            r_reuse = plugin.add_prepared_stac_layer(
                item=dedup_item, data_path=Path("/tmp/clart_masalia.tif"), qml_path=None,
                layer_key="clart_raster", theme="Hydrology", group_label="Masalia", scope_id="jharkhand/dumka/masalia",
            )
            self.assertEqual(r_reuse["status"], "reused")
            self.assertEqual(r_reuse["layer"].id(), r_add["layer"].id())
            r_rep = plugin.add_prepared_stac_layer(
                item=dedup_item, data_path=Path("/tmp/clart_masalia.tif"), qml_path=None,
                layer_key="clart_raster", theme="Hydrology", group_label="Masalia", scope_id="jharkhand/dumka/masalia",
                force_reload=True,
            )
            self.assertEqual(r_rep["status"], "replaced")

            # 7c. Test Interactive Indicator Explorer, Choropleth & Custom Suitability
            f_mws2 = QgsFeature(v_mws.fields())
            f_mws2.setGeometry(QgsGeometry.fromRect(QgsRectangle(87.25, 24.05, 87.35, 24.25)))
            f_mws2.setAttributes(["12_405", 220.0, 0.5, 0.8, 1.4])
            v_mws._features.append(f_mws2)
            ind_info = explore_vector_indicator_qgis(v_mws, "Net2020_25")
            self.assertEqual(ind_info["count"], 2)
            self.assertTrue(ind_info["histogram_b64"])
            self.assertTrue(apply_indicator_choropleth_qgis(v_mws, "Net2020_25"))
            self.assertEqual(select_indicator_extremes_qgis(v_mws, "Net2020_25", mode="top20"), 1)

            _, cust_stats = run_custom_suitability_layer_qgis(
                r_clart, "1,2", QgsRectangle(87.10, 24.10, 87.18, 24.18), layer_b=r_slope, rule_b="0..5", grid_dim=16
            )
            self.assertGreater(cust_stats["high_ha"], 0.0)

            # 8. Test Ctrl+K Locator ('cs') with Hindi query and DIGIPIN
            fetched = []
            loc = locators[0]
            loc.resultFetched.connect(fetched.append)
            loc.fetchResults("मासलिया", None, None)
            self.assertTrue(any("Masalia" in r.displayString for r in fetched))

            fetched.clear()
            loc.fetchResults("39J-49LL-8T4", None, None)
            self.assertTrue(any("DIGIPIN" in r.displayString for r in fetched))

            # 9. Test EnrichLocationCodesAlgorithm & StacLayerPostProcessor
            src_fields = QgsFields()
            src_fields.append(QgsField("uid", QVariant.String))
            f_in = QgsFeature(src_fields)
            f_in.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(77.213033, 28.622788)))
            f_in.setAttributes(["12_999"])
            src = types.SimpleNamespace(
                fields=lambda: src_fields,
                wkbType=lambda: 1,
                sourceCrs=lambda: QgsCoordinateReferenceSystem("EPSG:4326"),
                featureCount=lambda: 1,
                getFeatures=lambda: [f_in],
            )
            sink = _FakeSink()
            algs["enrich_location_codes"].processAlgorithm(
                {"INPUT": src, "ENTITY_TYPE": 0, "OUTPUT": sink}, ctx, fb
            )
            self.assertEqual(len(sink.features), 1)
            self.assertEqual(sink.features[0]["digipin"], "39J-49LL-8T4")
            self.assertTrue(sink.features[0]["cs_handle"].startswith("CS-MWS:12_999@"))

            # Verify 10th Processing algorithm: simulate_water_flow (DEM surface flow + raindrop trace)
            r_dem = QgsRasterLayer(
                "dem.tif",
                "DEM Raster (Masalia)",
                "gdal",
                sample_fn=lambda x, y: 120.0 + abs(x - 87.15) * 200.0 + (y - 24.0) * 150.0,
            )
            r_dem.setCustomProperty("corestack/layer_key", "dem_raster")
            project.addMapLayer(r_dem)
            flow_sink = _FakeSink()
            flow_res = algs["simulate_water_flow"].processAlgorithm(
                {"DEM_LAYER": r_dem, "START_POINT": "", "GRID_DIM": 28, "OUTPUT": flow_sink},
                ctx,
                fb,
            )
            self.assertGreater(len(flow_sink.features), 5)
            self.assertIn("terrain_surface_flow", flow_res["SUMMARY_JSON"])

            # Verify START_POINT Raindrop mode in SimulateWaterFlowAlgorithm & dock._parse_trace_input()
            # (regression guard against ParsedCoordinate subscript TypeError)
            raindrop_sink = _FakeSink()
            raindrop_res = algs["simulate_water_flow"].processAlgorithm(
                {"DEM_LAYER": r_dem, "START_POINT": "24.20, 87.10", "GRID_DIM": 24, "OUTPUT": raindrop_sink},
                ctx,
                fb,
            )
            self.assertGreaterEqual(len(raindrop_sink.features), 1)
            self.assertIn("raindrop_trace", raindrop_res["SUMMARY_JSON"])

            plugin.dock.trace_uid_input.setText("24.16500, 87.17500 | 12_315140")
            parsed_pt, parsed_uid = plugin.dock._parse_trace_input()
            self.assertEqual(parsed_pt, (24.165, 87.175))
            self.assertEqual(parsed_uid, "12_315140")
            plugin.dock.trace_uid_input.setText("24.16500, 87.17500")
            parsed_pt2, parsed_uid2 = plugin.dock._parse_trace_input()
            self.assertEqual(parsed_pt2, (24.165, 87.175))
            self.assertEqual(parsed_uid2, "")
            plugin.dock.trace_uid_input.setText("12_347489")
            parsed_pt3, parsed_uid3 = plugin.dock._parse_trace_input()
            self.assertIsNone(parsed_pt3)
            self.assertEqual(parsed_uid3, "12_347489")

            from corestack_qgis.qgis_integrations import (
                render_water_flow_trace_html,
                run_raindrop_and_stream_flow_trace_qgis,
            )

            wf_info = run_raindrop_and_stream_flow_trace_qgis(24.20, 87.10, dem_layer=r_dem, scope_id="test")
            self.assertGreater(wf_info["total_flow_km"], 0.5)
            self.assertIn("data:image/png;base64,", render_water_flow_trace_html(wf_info))

            # Verify v0.4.0 Live Hydrological Animation Controller, Oriented Rivers/Canals,
            # MWS Inflow/Outflow, 14-Day Water Balance & Seasonal Waterbodies Fill/Dry Cycles
            from corestack_qgis.qgis_integrations import (
                build_fortnightly_wb_animation_layer_qgis,
                build_oriented_channel_layer_qgis,
                build_waterbodies_seasonal_animation_layer_qgis,
                render_mws_inflow_outflow_html,
                run_mws_inflow_outflow_qgis,
            )

            riv_fc = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"rivname": "Mayurakshi"},
                        "geometry": {"type": "LineString", "coordinates": [[87.15, 24.05], [87.15, 24.22]]},
                    }
                ],
            }
            riv_lyr, riv_meta = build_oriented_channel_layer_qgis(
                "Rivers — Animated Flow", riv_fc, kind="river", dem_layer=r_dem, scope_id="test"
            )
            self.assertEqual(riv_meta["flipped_segments"], 1)
            self.assertEqual(riv_lyr.customProperty("corestack/animated_flow", ""), "1")

            # Advance flow phase via CoreStackHydroAnimationController and verify C++ marker offsets move!
            moved = plugin.anim_controller.advance_flow_phase(0.25)
            self.assertGreaterEqual(moved, 1)

            mws_polys = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_100", "area_in_ha": 400.0},
                        "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.14], [87.18, 24.14], [87.18, 24.20], [87.09, 24.20], [87.09, 24.14]]]},
                    },
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_200", "area_in_ha": 500.0},
                        "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.08], [87.18, 24.08], [87.18, 24.14], [87.09, 24.14], [87.09, 24.08]]]},
                    },
                ],
            }
            mws_conn = {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": {"uid": "12_100", "downstream": ["12_200"], "upstream": []}, "geometry": {"type": "Point", "coordinates": [87.13, 24.17]}},
                    {"type": "Feature", "properties": {"uid": "12_200", "downstream": [], "upstream": ["12_100"]}, "geometry": {"type": "Point", "coordinates": [87.13, 24.11]}},
                ],
            }
            mws_io = run_mws_inflow_outflow_qgis(
                "12_200", mws_polys, connectivity_fc=mws_conn, river_fc=riv_fc, dem_layer=r_dem, scope_id="test"
            )
            self.assertIn("12_100", mws_io["immediate_upstream_uids"])
            self.assertIn("Water Inflow &amp; Outflow", render_mws_inflow_outflow_html(mws_io))

            wb_anim_fc = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "uid": "12_200",
                            "2025-05-15": json.dumps({"Precipitation": 8.0, "RunOff": 1.0, "DeltaG": -12.0, "G": 95.0}),
                            "2025-07-15": json.dumps({"Precipitation": 190.0, "RunOff": 82.0, "DeltaG": 45.0, "G": 160.0}),
                        },
                        "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.08], [87.18, 24.08], [87.18, 24.14], [87.09, 24.14], [87.09, 24.08]]]},
                    }
                ],
            }
            wb_built = build_fortnightly_wb_animation_layer_qgis(wb_anim_fc, metric="RunOff", scope_id="test")
            self.assertEqual(len(wb_built["steps"]), 2)
            seen_frames = []
            plugin.anim_controller.set_frame_callback(lambda i, m: seen_frames.append((i, m["col_name"])))
            plugin.anim_controller.configure_time_series(
                mode="wb:RunOff",
                layer_id=wb_built["layer"].id(),
                steps=wb_built["steps"],
                renderer_builder=wb_built["renderer_builder"],
            )
            plugin.anim_controller.step_frame(1)
            self.assertEqual(seen_frames[-1][0], 1)

            swb_anim_fc = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"uid": "wb1", "category": "5000-10000", "k_25-26": 90.0, "kr_25-26": 45.0, "krz_25-26": 2.0},
                        "geometry": {"type": "Polygon", "coordinates": [[[87.10, 24.10], [87.11, 24.10], [87.11, 24.11], [87.10, 24.11], [87.10, 24.10]]]},
                    }
                ],
            }
            swb_built = build_waterbodies_seasonal_animation_layer_qgis(swb_anim_fc, scope_id="test")
            self.assertEqual(len(swb_built["steps"]), 3)
            plugin.anim_controller.configure_time_series(
                mode="swb:seasonal",
                layer_id=swb_built["layer"].id(),
                steps=swb_built["steps"],
                renderer_builder=swb_built["renderer_builder"],
            )
            plugin.anim_controller.step_frame(2)
            self.assertEqual(plugin.anim_controller.current_frame, 2)
            plugin.anim_controller.stop()

            vl = QgsVectorLayer("memory", "Drought", "ogr")
            vl._fields.append(QgsField("w_sev_2022", QVariant.Int))
            with tempfile.NamedTemporaryFile("w", suffix=".qml", delete=False) as tf:
                tf.write("<qgis></qgis>")
                qml_file = Path(tf.name)
            try:
                fake_item = ParsedStacItem(
                    item_id="drought",
                    item_url="https://catalog.stac.core-stack.org/item.json",
                    title="Drought frequency",
                    description="Drought desc",
                    bbox=None,
                    proj_code="EPSG:4326",
                    gsd=None,
                    start_datetime="",
                    end_datetime="",
                    keywords=[],
                    data_href="https://x",
                    data_media_type="application/geo+json",
                    style_href="",
                    thumbnail_href="",
                    gee_asset_href="",
                    drive_link_href="",
                    table_columns=[
                        {"name": "w_sev_2022", "type": "int64", "description": "number of weeks in severe drought for 2022"}
                    ],
                    classification_classes=[],
                    raw={},
                )
                pp = StacLayerPostProcessor(
                    item=fake_item,
                    qml_path=qml_file,
                    layer_key="drought_frequency_vector",
                    metadata_registry=plugin.metadata_registry,
                )
                pp.postProcessLayer(vl, ctx, fb)
                self.assertEqual(pp.last_result["style_applied"], "stac_qml")
                self.assertEqual(pp.last_result["aliases_applied"], 1)
                self.assertIn("severe drought", vl.aliases[0].lower())
            finally:
                qml_file.unlink(missing_ok=True)

            plugin.unload()
            self.assertEqual(len(locators), 0)
            self.assertEqual(len(QgsApplication.processingRegistry().providers), 0)
        finally:
            _restore_qgis(saved)

    def test_portal_security_flake8_and_qt6_ast_compliance(self):
        """Enforce zero Bandit B101/B110/B112/B310, zero Flake8 E741, and zero Qt6 unscoped enum regressions."""
        pkg_dir = ROOT / "corestack_qgis"
        unscoped_re = re.compile(
            r"\b(?:QgsWkbTypes\.(?:PolygonGeometry|LineGeometry|PointGeometry|Polygon|Point|LineString|NoGeometry)"
            r"|QgsUnitTypes\.(?:LayoutMillimeters|DistanceKilometers)"
            r"|QgsRaster\.IdentifyFormatValue"
            r"|QgsProcessing\.(?:TypeVector|TypeVectorAnyGeometry|TypeVectorPolygon|TypeVectorLine)"
            r"|QgsProcessingParameterNumber\.Integer)\b"
            r"|\.exec_\b"
        )
        violations = []
        for py_path in sorted(pkg_dir.rglob("*.py")):
            rel = py_path.relative_to(ROOT).as_posix()
            src = py_path.read_text(encoding="utf-8")
            for m in unscoped_re.finditer(src):
                line_no = src.count("\n", 0, m.start()) + 1
                violations.append(f"{rel}:{line_no}: Qt6 issue '{m.group(0)}'")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    violations.append(f"{rel}:{node.lineno}: B101 assert statement")
                elif isinstance(node, ast.Call):
                    fn = node.func
                    if isinstance(fn, ast.Attribute) and fn.attr == "urlopen":
                        violations.append(f"{rel}:{node.lineno}: B310 urlopen call")
                elif isinstance(node, ast.ExceptHandler):
                    is_broad = node.type is None or (
                        isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")
                    )
                    if is_broad and len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Continue)):
                        violations.append(f"{rel}:{node.lineno}: B110/B112 silent broad except handler")
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == "l":
                    violations.append(f"{rel}:{node.lineno}: E741 ambiguous variable name 'l'")
        self.assertEqual(violations, [], "Portal security/Qt6/Flake8 violations:\n" + "\n".join(violations))

    def test_dock_plugin_attribute_references_exist(self):
        """Ensure every self._plugin.<attr> reference in dock_widget.py exists on CoreStackQgisPlugin."""
        plugin_tree = ast.parse((ROOT / "corestack_qgis" / "plugin.py").read_text(encoding="utf-8"))
        cls = next(
            n for n in plugin_tree.body if isinstance(n, ast.ClassDef) and n.name == "CoreStackQgisPlugin"
        )
        defined = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
        for node in ast.walk(cls):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) and tgt.value.id == "self":
                        defined.add(tgt.attr)
            elif isinstance(node, ast.AnnAssign):
                tgt = node.target
                if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) and tgt.value.id == "self":
                    defined.add(tgt.attr)

        dock_src = (ROOT / "corestack_qgis" / "ui" / "dock_widget.py").read_text(encoding="utf-8")
        used = sorted(set(re.findall(r"self\._plugin\.([A-Za-z_][A-Za-z0-9_]*)", dock_src)))
        missing = [u for u in used if u not in defined]
        self.assertEqual(missing, [], f"dock_widget.py references undefined plugin attributes: {missing}")


if __name__ == "__main__":
    unittest.main()
