"""Mock PyQGIS lifecycle tests (classFactory, Dock, Locator, MapTool, 5 Processing algorithms, styling) + zip validator."""

from __future__ import annotations

import configparser
import importlib
import json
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

    class QVariant:
        String = "String"
        Int = "Int"
        Double = "Double"

    class QThread:
        def __init__(self, parent=None):
            self.parent = parent

        def start(self):
            # Execute synchronously in unit tests
            self.run()

        def run(self):
            pass

    class QUrl:
        def __init__(self, s=""):
            self.s = s

    qtcore_mod.Qt = Qt
    qtcore_mod.QVariant = QVariant
    qtcore_mod.QThread = QThread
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
    qtgui_mod.QPixmap = QPixmap
    qtgui_mod.QDesktopServices = QDesktopServices

    class _Widget:
        def __init__(self, *args, **kwargs):
            self._visible = False
            self._text = ""
            self._checked = False
            self._enabled = True
            self._items = []
            self._idx = 0
            self._signals_blocked = False
            self._data = {}
            self._flags = 0
            self._check_state = 0
            self.clicked = _FakeSignal()
            self.toggled = _FakeSignal()
            self.triggered = _FakeSignal()
            self.returnPressed = _FakeSignal()
            self.textChanged = _FakeSignal()
            self.currentIndexChanged = _FakeSignal()
            self.currentItemChanged = _FakeSignal()
            self.itemClicked = _FakeSignal()

        def blockSignals(self, v):
            self._signals_blocked = bool(v)

        def setObjectName(self, _n):
            pass

        def setWidget(self, w):
            self._child = w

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

        def setHtml(self, h):
            self._html = h

        def setText(self, t):
            self._text = str(t)

        def text(self):
            return self._text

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

    # qgis.core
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
        def __init__(self, x1, y1, x2, y2):
            self._x1, self._y1, self._x2, self._y2 = float(x1), float(y1), float(x2), float(y2)

        def xMinimum(self):
            return self._x1

        def yMinimum(self):
            return self._y1

        def xMaximum(self):
            return self._x2

        def yMaximum(self):
            return self._y2

    class QgsCoordinateTransform:
        def __init__(self, src, dst, ctx):
            pass

        def transform(self, pt):
            return pt

        def transformBoundingBox(self, rect):
            return rect

    class QgsGeometry:
        def __init__(self, kind="empty", data=None):
            self.kind = kind
            self.data = data

        def isEmpty(self):
            return self.kind == "empty"

        def pointOnSurface(self):
            return self

        def centroid(self):
            return self

        def asPoint(self):
            return self.data if isinstance(self.data, QgsPointXY) else QgsPointXY(87.13, 24.14)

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
        def __init__(self, fields=None):
            self._fields = fields or QgsFields()
            self._attrs = []
            self._geom = QgsGeometry()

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

    class _BaseLayer:
        _c = 0

        def __init__(self, uri, name, provider):
            _BaseLayer._c += 1
            self._id = f"lyr_{_BaseLayer._c}"
            self.uri = uri
            self.name = name
            self.provider = provider
            self.aliases = {}
            self.styled_qml = None
            self.renderer_obj = types.SimpleNamespace(setSymbol=lambda _s: None)
            self._meta = _Meta()
            self._fields = QgsFields()
            self._features = []

        def id(self):
            return self._id

        def isValid(self):
            return True

        def fields(self):
            return self._fields

        def getFeatures(self):
            return list(self._features)

        def dataProvider(self):
            return object()

        def geometryType(self):
            return 2

        def setFieldAlias(self, idx, alias):
            self.aliases[idx] = alias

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
        pass

    class QgsRasterLayer(_BaseLayer):
        pass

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
            self.layers.append(lyr)

    class QgsProject:
        _inst = None

        def __init__(self):
            self._layers = {}
            self._root = _LayerGroup("root")

        @classmethod
        def instance(cls):
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

        def layerTreeRoot(self):
            return self._root

        def addMapLayer(self, layer, _add_to_legend=True):
            self._layers[layer.id()] = layer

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
            return p[k]

        def parameterAsString(self, p, k, _c):
            return str(p.get(k, ""))

        def parameterAsEnum(self, p, k, _c):
            return int(p.get(k, 0))

        def parameterAsBool(self, p, k, _c):
            return bool(p.get(k, False))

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
                self.val, self.color, self.label = val, color, label

        def __init__(self, _dp, _band, entries):
            self.entries = entries

    class QgsProcessing:
        TypeVectorAnyGeometry = 0

    class QgsWkbTypes:
        Point = 1
        Polygon = 3
        PointGeometry = 0
        LineGeometry = 1
        PolygonGeometry = 2

    class QgsProcessingException(RuntimeError):
        pass

    class _Param:
        def __init__(self, *args, **kwargs):
            pass

    class _Sym:
        def setOpacity(self, _o):
            pass

    core_mod.QgsApplication = QgsApplication
    core_mod.QgsCoordinateReferenceSystem = QgsCoordinateReferenceSystem
    core_mod.QgsCoordinateTransform = QgsCoordinateTransform
    core_mod.QgsFeature = QgsFeature
    core_mod.QgsField = QgsField
    core_mod.QgsFields = QgsFields
    core_mod.QgsFillSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsGeometry = QgsGeometry
    core_mod.QgsGraduatedSymbolRenderer = lambda fld, rngs: types.SimpleNamespace(field=fld, ranges=rngs)
    core_mod.QgsLineSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsLocatorFilter = QgsLocatorFilter
    core_mod.QgsLocatorResult = QgsLocatorResult
    core_mod.QgsMarkerSymbol = types.SimpleNamespace(createSimple=lambda _d: _Sym())
    core_mod.QgsPalettedRasterRenderer = QgsPalettedRasterRenderer
    core_mod.QgsPointXY = QgsPointXY
    core_mod.QgsProcessing = QgsProcessing
    core_mod.QgsProcessingAlgorithm = QgsProcessingAlgorithm
    core_mod.QgsProcessingContext = QgsProcessingContext
    core_mod.QgsProcessingException = QgsProcessingException
    core_mod.QgsProcessingLayerPostProcessorInterface = QgsProcessingLayerPostProcessorInterface
    core_mod.QgsProcessingParameterBoolean = _Param
    core_mod.QgsProcessingParameterEnum = _Param
    core_mod.QgsProcessingParameterFeatureSink = _Param
    core_mod.QgsProcessingParameterFeatureSource = _Param
    core_mod.QgsProcessingParameterString = _Param
    core_mod.QgsProcessingProvider = QgsProcessingProvider
    core_mod.QgsProject = QgsProject
    core_mod.QgsRasterLayer = QgsRasterLayer
    core_mod.QgsRectangle = QgsRectangle
    core_mod.QgsRendererRange = lambda lo, hi, sym, lbl: (lo, hi, lbl)
    core_mod.QgsSettings = QgsSettings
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
            pass

        def setColor(self, _c):
            pass

        def setFillColor(self, _c):
            pass

        def setWidth(self, _w):
            pass

        def setToGeometry(self, _g, _l):
            pass

        def reset(self, _t):
            pass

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
        zip_path = ROOT / "dist" / "qgis-corestack-0.1.0.zip"
        self.assertTrue(zip_path.is_file(), f"Run scripts/package_plugin.py first: {zip_path}")
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            self.assertTrue(names)
            for name in names:
                self.assertTrue(name.startswith("corestack_qgis/"), f"Bad top-level zip entry: {name}")
                self.assertNotIn("__pycache__", name)
            self.assertIn("corestack_qgis/__init__.py", names)
            self.assertIn("corestack_qgis/metadata.txt", names)
            self.assertIn("corestack_qgis/icons/icon.png", names)
            self.assertIn("corestack_qgis/resources/stac_catalog_index.json", names)
            self.assertIn("corestack_qgis/resources/stac_metadata_registry.json", names)
            self.assertTrue(zf.read("corestack_qgis/icons/icon.png").startswith(b"\x89PNG\r\n\x1a\n"))
            cfg = configparser.ConfigParser()
            cfg.read_string(zf.read("corestack_qgis/metadata.txt").decode("utf-8"))
            self.assertEqual(cfg["general"]["version"], "0.1.0")
            self.assertEqual(cfg["general"]["hasProcessingProvider"], "yes")

    def test_mock_pyqgis_lifecycle_locator_styling_and_five_processing_algorithms(self):
        saved = _install_fake_qgis()
        try:
            from qgis.core import (
                QgsApplication,
                QgsCoordinateReferenceSystem,
                QgsFeature,
                QgsField,
                QgsFields,
                QgsGeometry,
                QgsPointXY,
                QgsRectangle,
                QgsVectorLayer,
            )
            from qgis.PyQt.QtCore import QVariant

            import corestack_qgis
            from corestack_qgis.core import ParsedStacItem
            from corestack_qgis.styling import StacLayerPostProcessor

            importlib.reload(corestack_qgis)

            extents = []
            canvas = types.SimpleNamespace(
                mapSettings=lambda: types.SimpleNamespace(
                    destinationCrs=lambda: QgsCoordinateReferenceSystem("EPSG:4326")
                ),
                extent=lambda: QgsRectangle(86.8, 23.9, 87.5, 24.4),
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
            )

            # Avoid live HTTP call during Dock initial dropdown population
            with mock.patch(
                "corestack_qgis.core.stac_client.CoreStackStacClient.fetch_block_collection",
                return_value=({}, []),
            ):
                plugin = corestack_qgis.classFactory(iface)
                plugin.initGui()

            self.assertEqual(len(locators), 1)
            self.assertEqual(len(QgsApplication.processingRegistry().providers), 1)

            # Test Ctrl+K Locator ('cs') with Hindi query and DIGIPIN
            fetched = []
            loc = locators[0]
            loc.resultFetched.connect(fetched.append)
            loc.fetchResults("मासलिया", None, None)
            self.assertTrue(any("Masalia" in r.displayString for r in fetched))

            fetched.clear()
            loc.fetchResults("39J-49LL-8T4", None, None)
            self.assertTrue(any("DIGIPIN" in r.displayString for r in fetched))

            # Verify all 5 Processing algorithms are registered
            provider = QgsApplication.processingRegistry().providers[0]
            algs = {a.name(): a for a in provider._algs}
            self.assertEqual(
                set(algs.keys()),
                {
                    "fetch_stac_layers",
                    "merge_dedup_mws",
                    "batch_stac_dossier",
                    "socio_env_stac_synthesis",
                    "enrich_location_codes",
                },
            )

            # Run EnrichLocationCodesAlgorithm end-to-end against mock layer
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
            ctx = types.SimpleNamespace(transformContext=lambda: None)
            fb = _FakeFeedback()
            algs["enrich_location_codes"].processAlgorithm(
                {"INPUT": src, "ENTITY_TYPE": 0, "OUTPUT": sink}, ctx, fb
            )
            self.assertEqual(len(sink.features), 1)
            self.assertEqual(sink.features[0]["digipin"], "39J-49LL-8T4")
            self.assertTrue(sink.features[0]["cs_handle"].startswith("CS-MWS:12_999@"))

            # Verify StacLayerPostProcessor applies QML style & table:columns aliases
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
                    table_columns=[{"name": "w_sev_2022", "type": "int64", "description": "number of weeks in severe drought for 2022"}],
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


if __name__ == "__main__":
    unittest.main()
