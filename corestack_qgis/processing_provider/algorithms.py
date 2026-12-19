"""Ten zero-dependency QGIS Processing Toolbox algorithms for CoRE Stack Explorer.

Algorithms:
  1. corestack:fetch_stac_layers            — Load CoRE Stack Layers or Methodology Bundle
  2. corestack:watershed_stress_diagnostic  — Watershed Stress & Opportunity Diagnostic
  3. corestack:trace_watershed_network      — Trace Upstream & Downstream Watershed Network (Ridge-to-Valley)
  4. corestack:aoi_landscape_breakdown      — AOI / Polygon Landscape & CLART Area Breakdown
  5. corestack:nrm_site_suitability         — NRM Intervention Site Suitability Mapper
  6. corestack:merge_dedup_mws              — Multi-Tehsil Micro-Watershed Merge & Indicator Join
  7. corestack:batch_stac_dossier           — Sample CoRE Stack Layers at Points / Polygons
  8. corestack:socio_env_stac_synthesis     — Socio-Environmental & Welfare Choropleth Synthesis
  9. corestack:enrich_location_codes        — Enrich Vector Layer with Location Codes
 10. corestack:simulate_water_flow          — Trace & Simulate Water Flow (Drainage Network & DEM Runoff)
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterExtent,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterString,
    QgsProcessingParameterVectorLayer,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

from ..core import (
    DEFAULT_STAC_ROOT_URL,
    GUIDED_METHODOLOGY_BUNDLES,
    NRM_SUITABILITY_PRESETS,
    CoreStackStacClient,
    build_corestack_handle,
    compute_nrm_suitability_grid,
    evaluate_mws_stress_and_opportunities,
    find_enclosing_stac_blocks,
    get_methodology_bundle,
    infer_corestack_layer_key,
    infer_entity_type,
    load_stac_catalog_index,
    load_stac_metadata_registry,
    match_bundle_to_block_series,
    merge_and_deduplicate_mws_collections,
    parse_coordinate,
    search_stac_index,
    simulate_dem_surface_flow_field,
    synthesize_socio_env_rollup,
    trace_dem_raindrop_path,
    trace_drainage_stream_network,
    trace_mws_hydrological_network,
)
from ..core.vector_ops import extract_mws_uid, find_containing_feature
from ..qgis_integrations import (
    _approx_pixel_area_ha,
    _sample_raster_grid_for_extent,
    compute_polygon_aoi_breakdown_qgis,
    render_aoi_breakdown_html,
)
from ..styling import CategorizedLayerPostProcessor, StacLayerPostProcessor

_LOG = logging.getLogger(__name__)
_BUNDLE_IDS = ["none"] + [b.id for b in GUIDED_METHODOLOGY_BUNDLES]
_BUNDLE_LABELS = ["(Use explicit layer keys below)"] + [b.title for b in GUIDED_METHODOLOGY_BUNDLES]

_SUITABILITY_PRESET_IDS = list(NRM_SUITABILITY_PRESETS.keys())
_SUITABILITY_PRESET_LABELS = [NRM_SUITABILITY_PRESETS[k]["title"] for k in _SUITABILITY_PRESET_IDS]

_DIAGNOSTIC_LAYER_KEYS = (
    "change_in_well_depth_vector",
    "water_balance_fortnightly_vector",
    "drought_frequency_vector",
    "drought_causality_vector",
    "cropping_intensity_vector",
    "land_use_land_cover_vector",
    "stage_of_groundwater_extraction_vector",
    "aquifer_vector",
    "surface_water_bodies_vector",
)


def _resolve_block_records(
    block_queries_csv: str,
    stac_index: Dict[str, Any],
    metadata_registry: Dict[str, Any],
) -> List[Dict[str, Any]]:
    resolved: List[Dict[str, Any]] = []
    seen_urls = set()
    for token in [t.strip() for t in (block_queries_csv or "").split(";") if t.strip()]:
        hits = search_stac_index(token, stac_index, metadata_registry, limit=3)
        block_hit = next((h for h in hits if h.kind == "block"), None)
        if block_hit is None:
            raise QgsProcessingException(f"No CoRE Stack tehsil/block matched '{token}'.")
        rec = block_hit.payload
        if rec["collection_url"] not in seen_urls:
            seen_urls.add(rec["collection_url"])
            resolved.append(rec)
    if not resolved:
        raise QgsProcessingException("Specify at least one tehsil/block query (e.g. 'Masalia, Dumka').")
    return resolved


def _geojson_geom_to_qgs_geometry(geom_dict: Optional[Dict[str, Any]]) -> QgsGeometry:
    if not geom_dict or not isinstance(geom_dict, dict):
        return QgsGeometry()
    gtype = geom_dict.get("type")
    coords = geom_dict.get("coordinates") or []
    if gtype == "Point" and len(coords) >= 2:
        return QgsGeometry.fromPointXY(QgsPointXY(float(coords[0]), float(coords[1])))
    if gtype == "Polygon" and coords:
        rings = [[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in coords]
        return QgsGeometry.fromPolygonXY(rings)
    if gtype == "MultiPolygon" and coords:
        polys = [[[QgsPointXY(float(p[0]), float(p[1])) for p in ring] for ring in poly] for poly in coords]
        if hasattr(QgsGeometry, "fromMultiPolygonXY"):
            return QgsGeometry.fromMultiPolygonXY(polys)
        return QgsGeometry.fromPolygonXY(polys[0])
    if gtype == "LineString" and coords:
        return QgsGeometry.fromPolylineXY([QgsPointXY(float(p[0]), float(p[1])) for p in coords])
    return QgsGeometry()


def _qgs_geometry_to_geojson(geom: Optional[QgsGeometry]) -> Optional[Dict[str, Any]]:
    if geom is None or geom.isEmpty():
        return None
    if hasattr(geom, "asJson"):
        try:
            raw = geom.asJson()
            if raw:
                return json.loads(raw)
        except Exception as exc:
            _LOG.debug("Geometry asJson conversion skipped: %s", exc)
    if hasattr(geom, "asPolygon"):
        try:
            rings = geom.asPolygon()
            if rings:
                return {
                    "type": "Polygon",
                    "coordinates": [[[float(pt.x()), float(pt.y())] for pt in ring] for ring in rings],
                }
        except Exception as exc:
            _LOG.debug("Geometry asPolygon conversion skipped: %s", exc)
    if hasattr(geom, "asPoint"):
        try:
            pt = geom.asPoint()
            return {"type": "Point", "coordinates": [float(pt.x()), float(pt.y())]}
        except Exception as exc:
            _LOG.debug("Geometry asPoint conversion skipped: %s", exc)
    return None


def _qvariant_for_value(val: Any):
    if isinstance(val, bool):
        return QVariant.Int
    if isinstance(val, int):
        return QVariant.Int
    if isinstance(val, float):
        return QVariant.Double
    return QVariant.String


def _write_geojson_fc_to_sink(
    alg: QgsProcessingAlgorithm,
    parameters,
    output_param: str,
    context,
    fc: Dict[str, Any],
    wkb_type=QgsWkbTypes.Type.Polygon,
) -> Tuple[str, int]:
    features = fc.get("features") or []
    col_order: List[str] = []
    col_types: Dict[str, Any] = {}
    for feat in features:
        for k, v in (feat.get("properties") or {}).items():
            if isinstance(v, (dict, list)):
                continue
            if k not in col_types:
                col_order.append(k)
                col_types[k] = _qvariant_for_value(v)

    fields = QgsFields()
    for col in col_order:
        fields.append(QgsField(col, col_types[col]))

    sink, dest_id = alg.parameterAsSink(
        parameters,
        output_param,
        context,
        fields,
        wkb_type,
        QgsCoordinateReferenceSystem("EPSG:4326"),
    )
    count = 0
    for feat in features:
        props = feat.get("properties") or {}
        qf = QgsFeature(fields)
        qf.setGeometry(_geojson_geom_to_qgs_geometry(feat.get("geometry")))
        qf.setAttributes([props.get(col) for col in col_order])
        sink.addFeature(qf)
        count += 1
    return dest_id, count


# ---------------------------------------------------------------------------
# 1. Load CoRE Stack Layers or Methodology Bundle
# ---------------------------------------------------------------------------

class FetchStacLayersAlgorithm(QgsProcessingAlgorithm):
    """Load CoRE Stack layer(s) or a Guided Methodology Bundle with auto .qml styling & aliases."""

    BLOCK_QUERY = "BLOCK_QUERY"
    METHODOLOGY_BUNDLE = "METHODOLOGY_BUNDLE"
    LAYER_KEYS = "LAYER_KEYS"
    YEAR = "YEAR"
    STAC_ROOT_URL = "STAC_ROOT_URL"

    def __init__(self):
        super().__init__()
        self._post_processors: List[StacLayerPostProcessor] = []

    def name(self) -> str:
        return "fetch_stac_layers"

    def displayName(self) -> str:
        return "Load CoRE Stack Layers or Methodology Bundle"

    def group(self) -> str:
        return "Data & Methodologies"

    def groupId(self) -> str:
        return "data_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Loads one or more CoRE Stack layers — or a complete Guided NRM Methodology Bundle "
            "(KYL, CLART, Drought, Restoration, Soil, Socio-Env/SHRUG) — applying official CoRE Stack "
            "QGIS .qml styles, human-readable field aliases with units, and layer metadata for Inspector & Temporal use."
        )

    def createInstance(self):
        return FetchStacLayersAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERY,
                "Tehsil/Block Query (fuzzy/Indic supported, e.g. 'Masalia, Dumka' or 'मासलिया')",
                defaultValue="Masalia, Dumka",
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.METHODOLOGY_BUNDLE,
                "Guided NRM Methodology Bundle",
                options=_BUNDLE_LABELS,
                defaultValue=1,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.LAYER_KEYS,
                "Explicit Layer Keys (comma-separated, used if bundle is None)",
                defaultValue="clart_raster,drought_frequency_vector",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.YEAR,
                "Year ('latest' or YYYY, e.g. '2023')",
                defaultValue="latest",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        block_q = self.parameterAsString(parameters, self.BLOCK_QUERY, context)
        bundle_idx = int(self.parameterAsEnum(parameters, self.METHODOLOGY_BUNDLE, context))
        layer_keys_str = self.parameterAsString(parameters, self.LAYER_KEYS, context)
        year_pref = (self.parameterAsString(parameters, self.YEAR, context) or "latest").strip().lower()
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()
        client = CoreStackStacClient(primary_root_url=stac_root)
        block = _resolve_block_records(block_q, stac_index, registry)[0]

        _, series_list = client.fetch_block_collection(
            block["collection_url"],
            state=block["state"],
            district=block["district"],
            block=block["block"],
            metadata_registry=registry,
        )

        bundle_id = _BUNDLE_IDS[bundle_idx] if 0 <= bundle_idx < len(_BUNDLE_IDS) else "none"
        if bundle_id != "none":
            bundle = get_methodology_bundle(bundle_id)
            if bundle is None:
                raise QgsProcessingException(f"Unknown Guided Methodology Bundle '{bundle_id}'.")
            selected_series, missing = match_bundle_to_block_series(bundle, series_list)
            if missing:
                feedback.pushInfo(
                    f"Bundle '{bundle.title}': {len(missing)} optional layer(s) not published in this block yet."
                )
        else:
            wanted = [k.strip() for k in layer_keys_str.split(",") if k.strip()]
            by_key = {s.layer_key: s for s in series_list}
            selected_series = [by_key[k] for k in wanted if k in by_key]

        if not selected_series:
            raise QgsProcessingException("No matching CoRE Stack layers found for the selected tehsil/block.")

        loaded_ids: List[str] = []
        self._post_processors.clear()
        total = len(selected_series)

        for idx, ser in enumerate(selected_series):
            if feedback.isCanceled():
                break
            ref = (
                ser.items_by_year.get(year_pref)
                if year_pref not in ("", "latest")
                else ser.latest_item()
            ) or ser.latest_item()
            item = client.fetch_item(ref.href)
            if not item.is_direct_loadable:
                continue
            data_path = client.download_item_data(item)
            fallback_style = (registry.get("layers") or {}).get(ser.layer_key, {}).get("style_file_url", "")
            qml_path = client.download_item_qml(item, fallback_style_url=fallback_style)
            layer_title = f"{item.title or ser.display_name} ({block['block'].title()})"
            if item.is_raster:
                lyr = QgsRasterLayer(str(data_path), layer_title, "gdal")
            else:
                lyr = QgsVectorLayer(str(data_path), layer_title, "ogr")

            if hasattr(lyr, "setCustomProperty"):
                lyr.setCustomProperty("corestack/layer_key", ser.layer_key)
                if ref.year and ref.year.isdigit():
                    lyr.setCustomProperty("corestack/year", ref.year)

            post = StacLayerPostProcessor(
                item=item,
                qml_path=qml_path,
                layer_key=ser.layer_key,
                metadata_registry=registry,
            )
            self._post_processors.append(post)
            if hasattr(context, "temporaryLayerStore") and hasattr(context, "addLayerToLoadOnCompletion"):
                context.temporaryLayerStore().addMapLayer(lyr)
                details = QgsProcessingContext.LayerDetails(layer_title, context.project(), ser.layer_key)
                details.setPostProcessor(post)
                context.addLayerToLoadOnCompletion(lyr.id(), details)
            loaded_ids.append(lyr.id())
            feedback.setProgress(int((idx + 1) * 100 / total))

        return {"LOADED_LAYERS": loaded_ids, "BLOCK": f"{block['state']}/{block['district']}/{block['block']}"}


# ---------------------------------------------------------------------------
# 2. Watershed Stress & Opportunity Diagnostic (NEW)
# ---------------------------------------------------------------------------

class WatershedStressDiagnosticAlgorithm(QgsProcessingAlgorithm):
    """Join block MWS layers and classify groundwater, drought, irrigation & waterbody priorities."""

    BLOCK_QUERY = "BLOCK_QUERY"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[CategorizedLayerPostProcessor] = None

    def name(self) -> str:
        return "watershed_stress_diagnostic"

    def displayName(self) -> str:
        return "Watershed Stress & Opportunity Diagnostic"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Evaluates every Micro-Watershed (MWS) in a tehsil/block across CoRE Stack's socio-ecological "
            "stress rules: groundwater well-depth decline / SOGE status, multi-year drought incidence, "
            "rainfed single-Kharif irrigation vulnerability, and seasonal surface waterbody rejuvenation "
            "candidates. Outputs a categorized priority layer (Critical / High / Moderate / Stable) with "
            "per-MWS NRM action recommendations."
        )

    def createInstance(self):
        return WatershedStressDiagnosticAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERY,
                "Tehsil/Block Query (e.g. 'Masalia, Dumka')",
                defaultValue="Masalia, Dumka",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(self.OUTPUT, "Watershed Stress & Opportunity Layer")
        )

    def processAlgorithm(self, parameters, context, feedback):
        block_q = self.parameterAsString(parameters, self.BLOCK_QUERY, context)
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()
        client = CoreStackStacClient(primary_root_url=stac_root)
        block = _resolve_block_records(block_q, stac_index, registry)[0]

        _, series_list = client.fetch_block_collection(
            block["collection_url"],
            state=block["state"],
            district=block["district"],
            block=block["block"],
            metadata_registry=registry,
        )
        by_key = {s.layer_key: s for s in series_list}

        mws_collections: Dict[str, Dict[str, Any]] = {}
        available = [lk for lk in _DIAGNOSTIC_LAYER_KEYS if lk in by_key]
        if not available:
            raise QgsProcessingException(
                f"No diagnostic MWS layers are published for '{block['block']}' yet."
            )

        for idx, lk in enumerate(available):
            if feedback.isCanceled():
                break
            try:
                item = client.fetch_item(by_key[lk].latest_item().href)
                if item.is_direct_loadable and not item.is_raster:
                    path = client.download_item_data(item)
                    mws_collections[lk] = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except Exception as exc:
                feedback.pushInfo(f"Skipping optional diagnostic layer '{lk}': {exc}")
            feedback.setProgress(int((idx + 1) * 80 / max(1, len(available))))

        if not mws_collections:
            raise QgsProcessingException("Could not fetch any MWS vector layers for watershed diagnostic.")

        diag_fc, summary = evaluate_mws_stress_and_opportunities(mws_collections)
        tiers = summary["tier_counts"]
        feedback.pushInfo(
            f"Diagnosed {summary['total_mws']} micro-watersheds in {block['block'].title()}: "
            f"Critical={tiers['Critical']}, High={tiers['High']}, Moderate={tiers['Moderate']}, Stable={tiers['Stable']}."
        )

        dest_id, _ = _write_geojson_fc_to_sink(self, parameters, self.OUTPUT, context, diag_fc)
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = CategorizedLayerPostProcessor(
                category_field="priority_tier",
                category_colors={
                    "Critical": "#dc2626",
                    "High": "#ea580c",
                    "Moderate": "#eab308",
                    "Stable": "#16a34a",
                },
                extra_abstract=f"CoRE Stack Watershed Stress & Opportunity Diagnostic for {block['block'].title()}.",
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        feedback.setProgress(100)
        return {
            self.OUTPUT: dest_id,
            "TOTAL_MWS": summary["total_mws"],
            "SUMMARY_JSON": json.dumps(summary),
        }


# ---------------------------------------------------------------------------
# 3. Trace Upstream & Downstream Watershed Network (Ridge-to-Valley) (NEW)
# ---------------------------------------------------------------------------

class TraceWatershedNetworkAlgorithm(QgsProcessingAlgorithm):
    """Trace upstream (ridge) and downstream (valley) MWS connectivity from seed UID(s)."""

    CONNECTIVITY_LAYER = "CONNECTIVITY_LAYER"
    MWS_POLYGON_LAYER = "MWS_POLYGON_LAYER"
    BLOCK_QUERY = "BLOCK_QUERY"
    SEED_UIDS = "SEED_UIDS"
    MAX_HOPS = "MAX_HOPS"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[CategorizedLayerPostProcessor] = None

    def name(self) -> str:
        return "trace_watershed_network"

    def displayName(self) -> str:
        return "Trace Upstream & Downstream Watershed Network (Ridge-to-Valley)"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Traces all upstream catchment (ridge) and downstream cascade (valley) Micro-Watersheds "
            "from one or more seed MWS UIDs using CoRE Stack's mws_connectivity_vector hydrological graph. "
            "Works either on an already-loaded connectivity layer or by automatically fetching the block's "
            "connectivity layer."
        )

    def createInstance(self):
        return TraceWatershedNetworkAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.CONNECTIVITY_LAYER,
                "Loaded MWS Connectivity Layer (Point or Polygon; optional — leave blank to fetch by Tehsil/Block)",
                [QgsProcessing.SourceType.TypeVectorAnyGeometry],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.MWS_POLYGON_LAYER,
                "MWS Polygon Layer for Boundary Join (optional; e.g. Well Depth or Cropping Intensity)",
                [QgsProcessing.SourceType.TypeVectorPolygon],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERY,
                "Tehsil/Block Query (used if no Connectivity Layer provided)",
                defaultValue="Masalia, Dumka",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.SEED_UIDS,
                "Seed Micro-Watershed UID(s) (comma-separated)",
                defaultValue="",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_HOPS,
                "Maximum upstream/downstream hops",
                type=QgsProcessingParameterNumber.Type.Integer,
                defaultValue=25,
                minValue=1,
                maxValue=100,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(self.OUTPUT, "Ridge-to-Valley Watershed Network")
        )

    def processAlgorithm(self, parameters, context, feedback):
        conn_source = self.parameterAsSource(parameters, self.CONNECTIVITY_LAYER, context)
        poly_source = self.parameterAsSource(parameters, self.MWS_POLYGON_LAYER, context)
        block_q = (self.parameterAsString(parameters, self.BLOCK_QUERY, context) or "").strip()
        seed_raw = (self.parameterAsString(parameters, self.SEED_UIDS, context) or "").strip()
        max_hops = int(self.parameterAsInt(parameters, self.MAX_HOPS, context))
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        def _source_to_fc_features(src) -> List[Dict[str, Any]]:
            out_f: List[Dict[str, Any]] = []
            field_names = [f.name() for f in src.fields()]
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            xform = (
                QgsCoordinateTransform(src.sourceCrs(), wgs84, context.transformContext())
                if src.sourceCrs().isValid() and src.sourceCrs().authid() != "EPSG:4326"
                else None
            )
            for feat in src.getFeatures():
                attrs = list(feat.attributes())
                props = {field_names[i]: attrs[i] for i in range(min(len(field_names), len(attrs)))}
                geom = QgsGeometry(feat.geometry())
                if xform is not None and not geom.isEmpty() and hasattr(geom, "transform"):
                    geom.transform(xform)
                out_f.append(
                    {
                        "type": "Feature",
                        "properties": props,
                        "geometry": _qgs_geometry_to_geojson(geom),
                    }
                )
            return out_f

        conn_features: List[Dict[str, Any]] = []
        poly_features: List[Dict[str, Any]] = _source_to_fc_features(poly_source) if poly_source is not None else []
        if conn_source is not None:
            conn_features = _source_to_fc_features(conn_source)
        else:
            stac_index = load_stac_catalog_index()
            registry = load_stac_metadata_registry()
            client = CoreStackStacClient(primary_root_url=stac_root)
            block = _resolve_block_records(block_q, stac_index, registry)[0]
            _, series_list = client.fetch_block_collection(
                block["collection_url"],
                state=block["state"],
                district=block["district"],
                block=block["block"],
                metadata_registry=registry,
            )
            by_key = {s.layer_key: s for s in series_list}
            ser = by_key.get("mws_connectivity_vector")
            if ser is None:
                raise QgsProcessingException(
                    f"Micro-watershed connectivity layer is not published for '{block['block']}'."
                )
            item = client.fetch_item(ser.latest_item().href)
            path = client.download_item_data(item)
            fc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            conn_features = fc.get("features") or []
            if not poly_features:
                for pkey in ("change_in_well_depth_vector", "cropping_intensity_vector", "drought_frequency_vector"):
                    if pkey in by_key:
                        pitem = client.fetch_item(by_key[pkey].latest_item().href)
                        if pitem.is_direct_loadable and not pitem.is_raster:
                            ppath = client.download_item_data(pitem)
                            pfc = json.loads(ppath.read_text(encoding="utf-8", errors="replace"))
                            poly_features = pfc.get("features") or []
                            break

        if not conn_features:
            raise QgsProcessingException("No MWS connectivity features available to trace.")

        seed_uids = [t.strip() for t in seed_raw.replace(";", ",").split(",") if t.strip()]
        if not seed_uids:
            first_uid = extract_mws_uid(conn_features[0].get("properties") or {})
            if first_uid:
                seed_uids = [first_uid]
                feedback.pushInfo(f"No seed UID specified; tracing from first MWS UID '{first_uid}'.")
            else:
                raise QgsProcessingException("Specify at least one valid seed MWS UID.")

        result = trace_mws_hydrological_network(
            conn_features,
            seed_uids,
            max_hops=max_hops,
            mws_polygon_features=poly_features or None,
        )
        feedback.pushInfo(
            f"Traced Ridge-to-Valley network from {seed_uids}: "
            f"{len(result['upstream_uids'])} upstream (ridge) and {len(result['downstream_uids'])} downstream (valley) MWS."
        )

        out_wkb = QgsWkbTypes.Type.Polygon if result.get("has_polygon_geometries") else QgsWkbTypes.Type.Point
        dest_id, _ = _write_geojson_fc_to_sink(
            self, parameters, self.OUTPUT, context, result["feature_collection"], wkb_type=out_wkb
        )
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = CategorizedLayerPostProcessor(
                category_field="flow_role",
                category_colors={
                    "Selected Watershed": "#7c3aed",
                    "Upstream Catchment (Ridge)": "#0284c7",
                    "Downstream Cascade (Valley)": "#ea580c",
                },
                extra_abstract=f"Ridge-to-Valley hydrological network traced from MWS {', '.join(seed_uids)}.",
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {
            self.OUTPUT: dest_id,
            "UPSTREAM_COUNT": len(result["upstream_uids"]),
            "DOWNSTREAM_COUNT": len(result["downstream_uids"]),
            "SUMMARY_JSON": json.dumps(
                {
                    "seed_uids": result["seed_uids"],
                    "upstream_uids": result["upstream_uids"],
                    "downstream_uids": result["downstream_uids"],
                }
            ),
        }


# ---------------------------------------------------------------------------
# 4. AOI / Polygon Landscape & CLART Area Breakdown (NEW)
# ---------------------------------------------------------------------------

class AoiLandscapeBreakdownAlgorithm(QgsProcessingAlgorithm):
    """Compute hectare & percent breakdowns of all loaded CoRE Stack rasters inside any QGIS polygon layer."""

    AOI_LAYER = "AOI_LAYER"
    SELECTED_ONLY = "SELECTED_ONLY"
    GRID_MAX_DIM = "GRID_MAX_DIM"
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "aoi_landscape_breakdown"

    def displayName(self) -> str:
        return "AOI / Polygon Landscape & CLART Area Breakdown"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Computes hectare and percentage class breakdowns across all loaded CoRE Stack rasters "
            "(CLART recharge/runoff classes, LULC, Terrain, Slope %, Soil Health, Tree Health) and "
            "counts intersecting vector features inside any QGIS polygon layer (village, Gram Panchayat, "
            "farm boundary, or scratch polygon)."
        )

    def createInstance(self):
        return AoiLandscapeBreakdownAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.AOI_LAYER,
                "AOI Polygon Layer (Village, Gram Panchayat, Farm, or Custom Boundary)",
                [QgsProcessing.SourceType.TypeVectorPolygon],
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.SELECTED_ONLY,
                "Use selected polygon features only",
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.GRID_MAX_DIM,
                "Sampling grid resolution (max cells along longer axis)",
                type=QgsProcessingParameterNumber.Type.Integer,
                defaultValue=160,
                minValue=32,
                maxValue=512,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                "AOI Landscape Breakdown Table",
                QgsProcessing.SourceType.TypeVector,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        aoi_layer = self.parameterAsVectorLayer(parameters, self.AOI_LAYER, context)
        if aoi_layer is None:
            raise QgsProcessingException("Select a valid polygon AOI layer.")
        selected_only = bool(self.parameterAsBool(parameters, self.SELECTED_ONLY, context))
        grid_max_dim = int(self.parameterAsInt(parameters, self.GRID_MAX_DIM, context))

        summary = compute_polygon_aoi_breakdown_qgis(
            aoi_layer,
            selected_only=selected_only,
            grid_max_dim=grid_max_dim,
        )

        fields = QgsFields()
        fields.append(QgsField("layer_name", QVariant.String))
        fields.append(QgsField("layer_key", QVariant.String))
        fields.append(QgsField("metric_kind", QVariant.String))
        fields.append(QgsField("class_name", QVariant.String))
        fields.append(QgsField("class_value", QVariant.Int))
        fields.append(QgsField("area_ha", QVariant.Double))
        fields.append(QgsField("percent", QVariant.Double))
        fields.append(QgsField("mean_val", QVariant.Double))
        fields.append(QgsField("min_val", QVariant.Double))
        fields.append(QgsField("max_val", QVariant.Double))
        fields.append(QgsField("unit", QVariant.String))

        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            QgsWkbTypes.Type.NoGeometry,
            QgsCoordinateReferenceSystem("EPSG:4326"),
        )

        rows_written = 0
        for rs in summary.get("raster_summaries") or []:
            if rs["kind"] == "categorical":
                for cls in rs.get("classes") or []:
                    qf = QgsFeature(fields)
                    qf.setAttributes(
                        [
                            rs["layer_name"],
                            rs["layer_key"],
                            "categorical",
                            cls["class_name"],
                            int(cls["class_value"]),
                            float(cls["area_ha"]),
                            float(cls["percent"]),
                            None,
                            None,
                            None,
                            "ha",
                        ]
                    )
                    sink.addFeature(qf)
                    rows_written += 1
            else:
                qf = QgsFeature(fields)
                qf.setAttributes(
                    [
                        rs["layer_name"],
                        rs["layer_key"],
                        "continuous",
                        "Summary",
                        None,
                        None,
                        None,
                        float(rs["mean"]),
                        float(rs["min"]),
                        float(rs["max"]),
                        str(rs.get("unit") or ""),
                    ]
                )
                sink.addFeature(qf)
                rows_written += 1

        for vs in summary.get("vector_summaries") or []:
            qf = QgsFeature(fields)
            qf.setAttributes(
                [
                    vs["layer_name"],
                    "",
                    "vector_count",
                    "Intersecting Features",
                    int(vs["intersecting_features"]),
                    None,
                    None,
                    None,
                    None,
                    None,
                    "features",
                ]
            )
            sink.addFeature(qf)
            rows_written += 1

        feedback.pushInfo(
            f"Computed AOI breakdown for '{summary['aoi_name']}' ({summary['area_ha']:,.1f} ha): "
            f"{len(summary['raster_summaries'])} raster(s), {len(summary['vector_summaries'])} vector(s), {rows_written} table row(s)."
        )
        return {
            self.OUTPUT: dest_id,
            "AREA_HA": summary["area_ha"],
            "SUMMARY_JSON": json.dumps(summary),
            "SUMMARY_HTML": render_aoi_breakdown_html(summary),
        }


# ---------------------------------------------------------------------------
# 5. NRM Intervention Site Suitability Mapper (NEW)
# ---------------------------------------------------------------------------

class NrmSiteSuitabilityAlgorithm(QgsProcessingAlgorithm):
    """Map candidate sites for Check Dams, Percolation Tanks, Farm Ponds, or Contour Trenches."""

    PRESET = "PRESET"
    EXTENT = "EXTENT"
    GRID_DIM = "GRID_DIM"
    OUTPUT = "OUTPUT"

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[CategorizedLayerPostProcessor] = None

    def name(self) -> str:
        return "nrm_site_suitability"

    def displayName(self) -> str:
        return "NRM Intervention Site Suitability Mapper"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Evaluates loaded CoRE Stack rasters (CLART, Slope %, LULC, Stream Order, Drainage Distance, "
            "Natural Depressions) to map High Priority and Moderate Priority candidate zones for NRM "
            "interventions: Check Dams, Percolation Tanks, Farm Ponds, or Contour Trenches & Commons Restoration. "
            "Automatically excludes Built-up land and existing Perennial Water."
        )

    def createInstance(self):
        return NrmSiteSuitabilityAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterEnum(
                self.PRESET,
                "NRM Intervention Preset",
                options=_SUITABILITY_PRESET_LABELS,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterExtent(
                self.EXTENT,
                "Analysis Extent (optional; defaults to loaded CoRE Stack raster extent)",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.GRID_DIM,
                "Evaluation grid resolution (cells along longer axis)",
                type=QgsProcessingParameterNumber.Type.Integer,
                defaultValue=90,
                minValue=20,
                maxValue=300,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(self.OUTPUT, "NRM Candidate Suitability Zones")
        )

    def processAlgorithm(self, parameters, context, feedback):
        preset_idx = int(self.parameterAsEnum(parameters, self.PRESET, context))
        preset_id = (
            _SUITABILITY_PRESET_IDS[preset_idx]
            if 0 <= preset_idx < len(_SUITABILITY_PRESET_IDS)
            else _SUITABILITY_PRESET_IDS[0]
        )
        grid_dim = int(self.parameterAsInt(parameters, self.GRID_DIM, context))

        project = context.project() if (context is not None and hasattr(context, "project") and context.project()) else QgsProject.instance()
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")

        matched_rasters: Dict[str, Any] = {}
        used_layers: List[str] = []
        valid_keys = (
            "clart_raster",
            "slope_percentage_raster",
            "land_use_land_cover_raster",
            "stream_order_raster",
            "distance_to_upstream_drainage_line_raster",
            "natural_depressions_raster",
        )
        for lyr in (project.mapLayers().values() if hasattr(project, "mapLayers") else ()):
            if not isinstance(lyr, QgsRasterLayer):
                continue
            ckey = lyr.customProperty("corestack/layer_key", "") if hasattr(lyr, "customProperty") else ""
            lkey = infer_corestack_layer_key(lyr.name(), custom_key=str(ckey or ""))
            if lkey in valid_keys and lkey not in matched_rasters:
                matched_rasters[lkey] = lyr
                used_layers.append(lyr.name())

        if not matched_rasters:
            raise QgsProcessingException(
                "Load at least CLART (and optionally Slope %, LULC, or Stream Order) for your watershed first."
            )

        extent_wgs84: Optional[QgsRectangle] = None
        if hasattr(self, "parameterAsExtent"):
            try:
                ext = self.parameterAsExtent(parameters, self.EXTENT, context, wgs84)
                if ext is not None and not ext.isEmpty() and ext.width() > 0 and ext.height() > 0:
                    extent_wgs84 = ext
            except Exception:
                extent_wgs84 = None

        if extent_wgs84 is None:
            ref_lyr = next(iter(matched_rasters.values()))
            ref_ext = ref_lyr.extent()
            ref_crs = ref_lyr.crs() if hasattr(ref_lyr, "crs") else wgs84
            if ref_crs is not None and ref_crs.isValid() and ref_crs.authid() != "EPSG:4326":
                ref_ext = QgsCoordinateTransform(ref_crs, wgs84, project).transformBoundingBox(ref_ext)
            extent_wgs84 = ref_ext

        width_deg = max(1e-6, extent_wgs84.width())
        height_deg = max(1e-6, extent_wgs84.height())
        aspect = width_deg / height_deg
        cols = grid_dim if aspect >= 1.0 else max(20, int(round(grid_dim * aspect)))
        rows = max(20, int(round(grid_dim / aspect))) if aspect >= 1.0 else grid_dim

        grids = {
            lkey: _sample_raster_grid_for_extent(lyr, extent_wgs84, cols, rows)
            for lkey, lyr in matched_rasters.items()
        }
        score_grid, counts = compute_nrm_suitability_grid(preset_id, grids)
        dx = width_deg / float(cols)
        dy = height_deg / float(rows)
        cell_ha = round(
            _approx_pixel_area_ha(dx, dy, (extent_wgs84.yMinimum() + extent_wgs84.yMaximum()) / 2.0),
            3,
        )

        feats: List[Dict[str, Any]] = []
        for r in range(rows):
            y1 = extent_wgs84.yMaximum() - r * dy
            y0 = y1 - dy
            for c in range(cols):
                tier = score_grid[r][c]
                if tier <= 0:
                    continue
                x0 = extent_wgs84.xMinimum() + c * dx
                x1 = x0 + dx
                feats.append(
                    {
                        "type": "Feature",
                        "properties": {
                            "suitability": "High Priority" if tier == 2 else "Moderate Priority",
                            "tier": tier,
                            "preset": preset_id,
                            "cell_ha": cell_ha,
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]],
                        },
                    }
                )

        high_ha = round(counts["high"] * cell_ha, 2)
        mod_ha = round(counts["moderate"] * cell_ha, 2)
        preset_meta = NRM_SUITABILITY_PRESETS.get(preset_id, {"title": preset_id, "criteria": ""})
        feedback.pushInfo(
            f"{preset_meta['title']}: High Priority={high_ha:,.1f} ha, Moderate={mod_ha:,.1f} ha "
            f"(evaluated from {', '.join(used_layers)})."
        )

        dest_id, _ = _write_geojson_fc_to_sink(
            self, parameters, self.OUTPUT, context, {"type": "FeatureCollection", "features": feats}
        )
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = CategorizedLayerPostProcessor(
                category_field="suitability",
                category_colors={"High Priority": "#15803d", "Moderate Priority": "#f59e0b"},
                extra_abstract=f"{preset_meta['title']} — Criteria: {preset_meta.get('criteria', '')}",
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {
            self.OUTPUT: dest_id,
            "HIGH_HA": high_ha,
            "MODERATE_HA": mod_ha,
            "CANDIDATE_CELLS": len(feats),
            "USED_LAYERS": used_layers,
        }


# ---------------------------------------------------------------------------
# 6. Multi-Tehsil Micro-Watershed Merge & Indicator Join
# ---------------------------------------------------------------------------

class MergeDedupMwsAlgorithm(QgsProcessingAlgorithm):
    """Merge multi-tehsil, multi-layer MWS vectors with automatic uid/mws_id deduplication."""

    BLOCK_QUERIES = "BLOCK_QUERIES"
    LAYER_KEYS = "LAYER_KEYS"
    ENRICH_CODES = "ENRICH_CODES"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[StacLayerPostProcessor] = None

    def name(self) -> str:
        return "merge_dedup_mws"

    def displayName(self) -> str:
        return "Multi-Tehsil Micro-Watershed Merge & Indicator Join"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Fetches one or more MWS-level vector layers across multiple adjacent tehsils/blocks "
            "(semicolon-separated, e.g. 'Masalia, Dumka; Ranishwar, Dumka'), automatically deduplicates "
            "overlapping micro-watersheds by unique uid/mws_id, joins indicator columns cleanly, and "
            "optionally enriches every MWS with location codes."
        )

    def createInstance(self):
        return MergeDedupMwsAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERIES,
                "Tehsil/Block Queries (semicolon-separated)",
                defaultValue="Masalia, Dumka; Ranishwar, Dumka",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.LAYER_KEYS,
                "MWS Vector Layer Keys (comma-separated)",
                defaultValue="drought_frequency_vector,cropping_intensity_vector",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.ENRICH_CODES,
                "Enrich merged MWS features with OLC, DIGIPIN, and CS-MWS handle",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Deduplicated MWS Layer"))

    def processAlgorithm(self, parameters, context, feedback):
        blocks_str = self.parameterAsString(parameters, self.BLOCK_QUERIES, context)
        keys_str = self.parameterAsString(parameters, self.LAYER_KEYS, context)
        enrich_codes = bool(self.parameterAsBool(parameters, self.ENRICH_CODES, context))
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()
        client = CoreStackStacClient(primary_root_url=stac_root)
        blocks = _resolve_block_records(blocks_str, stac_index, registry)
        layer_keys = [k.strip() for k in keys_str.split(",") if k.strip()]

        named_fcs: List[Tuple[str, str, Dict[str, Any]]] = []
        for b in blocks:
            _, series_list = client.fetch_block_collection(
                b["collection_url"],
                state=b["state"],
                district=b["district"],
                block=b["block"],
                metadata_registry=registry,
            )
            by_key = {s.layer_key: s for s in series_list}
            tehsil_label = f"{b['state']}/{b['district']}/{b['block']}"
            for lk in layer_keys:
                if lk not in by_key:
                    continue
                item = client.fetch_item(by_key[lk].latest_item().href)
                if not item.is_direct_loadable or item.is_raster:
                    continue
                path = client.download_item_data(item)
                fc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                named_fcs.append((tehsil_label, lk, fc))

        if not named_fcs:
            raise QgsProcessingException("No MWS vector layers could be downloaded for the selected blocks.")

        merged_fc, stats = merge_and_deduplicate_mws_collections(named_fcs, enrich_codes=enrich_codes)
        feedback.pushInfo(
            f"Merged {stats['raw_features']} raw MWS features -> {stats['unique_mws']} unique MWS "
            f"(removed {stats['duplicates_removed']} cross-tehsil duplicates)."
        )

        dest_id, _ = _write_geojson_fc_to_sink(self, parameters, self.OUTPUT, context, merged_fc)
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = StacLayerPostProcessor(
                layer_key=layer_keys[0],
                metadata_registry=registry,
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {self.OUTPUT: dest_id, "UNIQUE_MWS": stats["unique_mws"], "DUPLICATES_REMOVED": stats["duplicates_removed"]}


# ---------------------------------------------------------------------------
# 7. Sample CoRE Stack Layers at Points / Polygons
# ---------------------------------------------------------------------------

class BatchStacDossierAlgorithm(QgsProcessingAlgorithm):
    """Sample enclosing CoRE Stack block vector layers at every feature of a point/polygon layer."""

    INPUT = "INPUT"
    LAYER_KEYS = "LAYER_KEYS"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "batch_stac_dossier"

    def displayName(self) -> str:
        return "Sample CoRE Stack Layers at Points / Polygons"

    def group(self) -> str:
        return "Data & Methodologies"

    def groupId(self) -> str:
        return "data_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Samples chosen CoRE Stack vector layers at every feature of an input point or polygon "
            "layer and appends the enclosing watershed/admin attributes alongside location codes."
        )

    def createInstance(self):
        return BatchStacDossierAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT, "Input point or polygon layer", [QgsProcessing.SourceType.TypeVectorAnyGeometry]
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.LAYER_KEYS,
                "CoRE Stack Vector Layer Keys to Sample (comma-separated)",
                defaultValue="admin_boundaries_vector,drought_frequency_vector",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "CoRE Stack Sampled Layer"))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException("Invalid input vector layer.")
        layer_keys = [k.strip() for k in self.parameterAsString(parameters, self.LAYER_KEYS, context).split(",") if k.strip()]
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()
        client = CoreStackStacClient(primary_root_url=stac_root)
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        xform = (
            QgsCoordinateTransform(source.sourceCrs(), wgs84, context.transformContext())
            if source.sourceCrs().isValid() and source.sourceCrs().authid() != "EPSG:4326"
            else None
        )

        block_layer_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
        enriched_rows: List[Tuple[QgsFeature, Dict[str, Any]]] = []
        extra_col_order: List[str] = ["stac_block", "olc", "digipin", "cs_handle"]
        extra_col_types: Dict[str, Any] = {
            "stac_block": QVariant.String,
            "olc": QVariant.String,
            "digipin": QVariant.String,
            "cs_handle": QVariant.String,
        }

        feats = list(source.getFeatures())
        total = len(feats) or 1
        for idx, feat in enumerate(feats):
            if feedback.isCanceled():
                break
            geom = feat.geometry()
            extras: Dict[str, Any] = {"stac_block": None, "olc": None, "digipin": None, "cs_handle": None}
            if geom and not geom.isEmpty():
                pt_geom = geom.pointOnSurface() if hasattr(geom, "pointOnSurface") else geom.centroid()
                pt = pt_geom.asPoint()
                if xform is not None:
                    pt = xform.transform(pt)
                lon, lat = float(pt.x()), float(pt.y())
                codes = build_corestack_handle("PT", lat, lon, idx + 1)
                extras["olc"] = codes["olc"]
                extras["digipin"] = codes["digipin"]
                extras["cs_handle"] = codes["cs_handle"]

                enclosing = find_enclosing_stac_blocks(lat, lon, stac_index, max_results=1)
                if enclosing:
                    blk = enclosing[0]
                    blk_key = blk["collection_url"]
                    extras["stac_block"] = f"{blk['state']}/{blk['district']}/{blk['block']}"
                    for lk in layer_keys:
                        cache_key = (blk_key, lk)
                        if cache_key not in block_layer_cache:
                            try:
                                _, sers = client.fetch_block_collection(
                                    blk_key,
                                    state=blk["state"],
                                    district=blk["district"],
                                    block=blk["block"],
                                    metadata_registry=registry,
                                )
                                ser = next((s for s in sers if s.layer_key == lk), None)
                                if ser is not None:
                                    item = client.fetch_item(ser.latest_item().href)
                                    if item.is_direct_loadable and not item.is_raster:
                                        p = client.download_item_data(item)
                                        block_layer_cache[cache_key] = json.loads(
                                            p.read_text(encoding="utf-8", errors="replace")
                                        )
                                    else:
                                        block_layer_cache[cache_key] = {"features": []}
                                else:
                                    block_layer_cache[cache_key] = {"features": []}
                            except Exception:
                                block_layer_cache[cache_key] = {"features": []}
                        fc = block_layer_cache[cache_key]
                        hit = find_containing_feature(lon, lat, fc.get("features") or [])
                        if hit is not None:
                            for k, v in (hit.get("properties") or {}).items():
                                if isinstance(v, (dict, list)) or k.lower() in ("geom", "geometry"):
                                    continue
                                col_name = f"{lk[:12]}_{k}"[:32]
                                extras[col_name] = v
                                if col_name not in extra_col_types:
                                    extra_col_order.append(col_name)
                                    extra_col_types[col_name] = _qvariant_for_value(v)
            enriched_rows.append((feat, extras))
            feedback.setProgress(int((idx + 1) * 100 / total))

        out_fields = QgsFields(source.fields())
        for col in extra_col_order:
            if out_fields.indexOf(col) < 0:
                out_fields.append(QgsField(col, extra_col_types[col]))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, out_fields, source.wkbType(), source.sourceCrs()
        )
        orig_names = [f.name() for f in source.fields()]
        for feat, extras in enriched_rows:
            out_feat = QgsFeature(out_fields)
            out_feat.setGeometry(feat.geometry())
            attrs = list(feat.attributes())
            for col in extra_col_order:
                if col not in orig_names:
                    attrs.append(extras.get(col))
            out_feat.setAttributes(attrs)
            sink.addFeature(out_feat)

        return {self.OUTPUT: dest_id}


# ---------------------------------------------------------------------------
# 8. Socio-Environmental & Welfare Choropleth Synthesis
# ---------------------------------------------------------------------------

class ShrugSocioEnvSynthesisAlgorithm(QgsProcessingAlgorithm):
    """Fetch socio-environmental / SHRUG vector layers & synthesize extensive/intensive rollups."""

    BLOCK_QUERY = "BLOCK_QUERY"
    LAYER_KEY = "LAYER_KEY"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    _SOCIO_OPTIONS = [
        ("auto", "Auto-select best published Socio-Env / SHRUG layer in block"),
        ("shrug_pm25_vector", "SHRUG PM2.5 Air Pollution (when published)"),
        ("shrug_rwi_vector", "SHRUG Relative Wealth & Population 2021 (when published)"),
        ("shrug_viirs_nightlights_vector", "SHRUG VIIRS Night Lights (when published)"),
        ("shrug_vcf_forest_vector", "SHRUG MODIS VCF Tree Cover (when published)"),
        ("shrug_secc_consumption_vector", "SHRUG SECC Consumption & Poverty (when published)"),
        ("shrug_economic_census_vector", "SHRUG Economic Census 2013 (when published)"),
        ("antyodaya_2020_vector", "Mission Antyodaya 2020"),
        ("facilities_proximity_vector", "Facilities Proximity"),
        ("livestocks_vector", "Livestock Census"),
    ]

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[StacLayerPostProcessor] = None

    def name(self) -> str:
        return "socio_env_stac_synthesis"

    def displayName(self) -> str:
        return "Socio-Environmental & Welfare Choropleth Synthesis"

    def group(self) -> str:
        return "Data & Methodologies"

    def groupId(self) -> str:
        return "data_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Fetches socio-environmental layers (SHRUG v2.2 layers, Mission Antyodaya, Facilities "
            "Proximity, or Livestock Census), computes extensive sums vs population/area-weighted "
            "intensive means using unit metadata, and outputs a choropleth-styled QGIS layer."
        )

    def createInstance(self):
        return ShrugSocioEnvSynthesisAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERY, "Tehsil/Block Query", defaultValue="Masalia, Dumka"
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.LAYER_KEY,
                "Socio-Environmental / Welfare Layer",
                options=[lbl for _, lbl in self._SOCIO_OPTIONS],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Synthesized Socio-Env Layer"))

    def processAlgorithm(self, parameters, context, feedback):
        block_q = self.parameterAsString(parameters, self.BLOCK_QUERY, context)
        opt_idx = int(self.parameterAsEnum(parameters, self.LAYER_KEY, context))
        chosen_key = self._SOCIO_OPTIONS[opt_idx][0] if 0 <= opt_idx < len(self._SOCIO_OPTIONS) else "auto"
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()
        client = CoreStackStacClient(primary_root_url=stac_root)
        block = _resolve_block_records(block_q, stac_index, registry)[0]

        _, series_list = client.fetch_block_collection(
            block["collection_url"],
            state=block["state"],
            district=block["district"],
            block=block["block"],
            metadata_registry=registry,
        )
        by_key = {s.layer_key: s for s in series_list}

        target_ser = None
        if chosen_key == "auto":
            for cand, _ in self._SOCIO_OPTIONS[1:]:
                if cand in by_key:
                    target_ser = by_key[cand]
                    break
        elif chosen_key in by_key:
            target_ser = by_key[chosen_key]

        if target_ser is None:
            raise QgsProcessingException(
                f"Layer '{chosen_key}' is not yet published for {block['block']}. "
                f"Available socio-env layers: {[k for k, _ in self._SOCIO_OPTIONS[1:] if k in by_key]}"
            )

        item = client.fetch_item(target_ser.latest_item().href)
        path = client.download_item_data(item)
        fc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        features = fc.get("features") or []
        rollup = synthesize_socio_env_rollup(features, column_registry=registry.get("columns"))
        feedback.pushInfo(
            f"Synthesized {rollup['feature_count']} features from '{target_ser.layer_key}' "
            f"(weight={rollup['weight_field']}, {len(rollup['indicators'])} numeric indicators)."
        )

        dest_id, _ = _write_geojson_fc_to_sink(self, parameters, self.OUTPUT, context, fc)
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = StacLayerPostProcessor(
                item=item,
                layer_key=target_ser.layer_key,
                metadata_registry=registry,
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {self.OUTPUT: dest_id, "SUMMARY_JSON": json.dumps(rollup)}


# ---------------------------------------------------------------------------
# 9. Enrich Vector Layer with Location Codes (Utility)
# ---------------------------------------------------------------------------

class EnrichLocationCodesAlgorithm(QgsProcessingAlgorithm):
    """Offline pure-Python enrichment adding olc, digipin, and CS-* entity handle columns."""

    INPUT = "INPUT"
    ENTITY_TYPE = "ENTITY_TYPE"
    OUTPUT = "OUTPUT"

    _ENTITY_CHOICES = ["AUTO", "MWS", "VIL", "WB", "TEH", "GP", "PT"]

    def name(self) -> str:
        return "enrich_location_codes"

    def displayName(self) -> str:
        return "Enrich Vector Layer with Location Codes"

    def group(self) -> str:
        return "Utilities"

    def groupId(self) -> str:
        return "utilities"

    def shortHelpString(self) -> str:
        return (
            "Offline enrichment utility that appends Open Location Code (olc), India Post DIGIPIN "
            "(digipin), and CoRE Stack entity handle (cs_handle, e.g. CS-MWS:<uid>@<OLC>) to every "
            "feature in a QGIS vector layer."
        )

    def createInstance(self):
        return EnrichLocationCodesAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT, "Input vector layer", [QgsProcessing.SourceType.TypeVectorAnyGeometry]
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.ENTITY_TYPE,
                "CoRE Stack Entity Type",
                options=self._ENTITY_CHOICES,
                defaultValue=0,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Code-Enriched Layer"))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException("Invalid input vector layer.")
        et_idx = int(self.parameterAsEnum(parameters, self.ENTITY_TYPE, context))
        forced_etype = self._ENTITY_CHOICES[et_idx] if 0 <= et_idx < len(self._ENTITY_CHOICES) else "AUTO"

        out_fields = QgsFields(source.fields())
        for col in ("olc", "digipin", "cs_handle"):
            if out_fields.indexOf(col) < 0:
                out_fields.append(QgsField(col, QVariant.String))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, out_fields, source.wkbType(), source.sourceCrs()
        )
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        xform = (
            QgsCoordinateTransform(source.sourceCrs(), wgs84, context.transformContext())
            if source.sourceCrs().isValid() and source.sourceCrs().authid() != "EPSG:4326"
            else None
        )
        src_names = [f.name() for f in source.fields()]
        total = source.featureCount() or 1

        for idx, feat in enumerate(source.getFeatures()):
            if feedback.isCanceled():
                break
            out_feat = QgsFeature(out_fields)
            out_feat.setGeometry(feat.geometry())
            attrs = list(feat.attributes())
            props = {src_names[i]: attrs[i] for i in range(min(len(src_names), len(attrs)))}
            olc_v = digi_v = handle_v = None
            geom = feat.geometry()
            if geom and not geom.isEmpty():
                pt_g = geom.pointOnSurface() if hasattr(geom, "pointOnSurface") else geom.centroid()
                pt = pt_g.asPoint()
                if xform is not None:
                    pt = xform.transform(pt)
                inferred_et, eid = infer_entity_type("", props)
                etype = inferred_et if forced_etype == "AUTO" else forced_etype
                built = build_corestack_handle(etype, float(pt.y()), float(pt.x()), eid)
                olc_v = built["olc"]
                digi_v = built["digipin"]
                handle_v = built["cs_handle"]
            for col, val in (("olc", olc_v), ("digipin", digi_v), ("cs_handle", handle_v)):
                if col in src_names:
                    attrs[src_names.index(col)] = val
                else:
                    attrs.append(val)
            out_feat.setAttributes(attrs)
            sink.addFeature(out_feat)
            feedback.setProgress(int((idx + 1) * 100 / total))
        return {self.OUTPUT: dest_id}


# ---------------------------------------------------------------------------
# 10. Trace & Simulate Water Flow (Drainage Network & DEM Surface Runoff)
# ---------------------------------------------------------------------------

class SimulateWaterFlowAlgorithm(QgsProcessingAlgorithm):
    """Trace raindrop/stream water flow from a point or simulate regional DEM surface flow arrows."""

    DEM_LAYER = "DEM_LAYER"
    DRAINAGE_LAYER = "DRAINAGE_LAYER"
    START_POINT = "START_POINT"
    BLOCK_QUERY = "BLOCK_QUERY"
    GRID_DIM = "GRID_DIM"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def __init__(self):
        super().__init__()
        self._post_processor: Optional[CategorizedLayerPostProcessor] = None

    def name(self) -> str:
        return "simulate_water_flow"

    def displayName(self) -> str:
        return "Trace & Simulate Water Flow (Drainage Network & DEM Runoff)"

    def group(self) -> str:
        return "Watershed Analysis & NRM Planning"

    def groupId(self) -> str:
        return "watershed_analysis"

    def shortHelpString(self) -> str:
        return (
            "Visualizes how water flows across any region with directional flow arrows. "
            "Supply START_POINT ('lat, lon') to trace overland DEM hillslope runoff, downstream "
            "stream channels to the river outlet, and all upstream contributing tributaries; "
            "leave START_POINT blank to simulate regional D8 surface flow direction arrows and "
            "valley runoff corridors across the DEM extent."
        )

    def createInstance(self):
        return SimulateWaterFlowAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.DEM_LAYER,
                "DEM Elevation Raster (optional — works in any region; leave blank to fetch by Block)",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.DRAINAGE_LAYER,
                "Drainage / Stream Line Layer (optional — leave blank to fetch by Block)",
                [QgsProcessing.SourceType.TypeVectorLine],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.START_POINT,
                "Raindrop Start Point ('lat, lon' — leave blank to simulate full-region DEM surface flow)",
                defaultValue="",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.BLOCK_QUERY,
                "Tehsil/Block Query (used if DEM/Drainage layers are not supplied)",
                defaultValue="Masalia, Dumka",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.GRID_DIM,
                "DEM simulation grid resolution (cells along longer axis)",
                type=QgsProcessingParameterNumber.Type.Integer,
                defaultValue=100,
                minValue=24,
                maxValue=240,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "Catalog Root URL (optional override)",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                "Water Flow Paths & Corridors",
                QgsProcessing.SourceType.TypeVectorLine,
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        dem_layer = (
            self.parameterAsRasterLayer(parameters, self.DEM_LAYER, context)
            if hasattr(self, "parameterAsRasterLayer")
            else parameters.get(self.DEM_LAYER)
        )
        drain_source = self.parameterAsSource(parameters, self.DRAINAGE_LAYER, context)
        start_raw = (self.parameterAsString(parameters, self.START_POINT, context) or "").strip()
        block_q = (self.parameterAsString(parameters, self.BLOCK_QUERY, context) or "").strip()
        grid_dim = int(self.parameterAsInt(parameters, self.GRID_DIM, context)) or 100
        stac_root = (self.parameterAsString(parameters, self.STAC_ROOT_URL, context) or DEFAULT_STAC_ROOT_URL).strip()

        drain_features: List[Dict[str, Any]] = []
        if drain_source is not None:
            field_names = [f.name() for f in drain_source.fields()]
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            xform = (
                QgsCoordinateTransform(drain_source.sourceCrs(), wgs84, context.transformContext())
                if drain_source.sourceCrs().isValid() and drain_source.sourceCrs().authid() != "EPSG:4326"
                else None
            )
            for feat in drain_source.getFeatures():
                g = QgsGeometry(feat.geometry())
                if g.isEmpty():
                    continue
                if xform is not None and hasattr(g, "transform"):
                    g.transform(xform)
                gdict = _qgs_geometry_to_geojson(g)
                if gdict is None:
                    continue
                attrs = list(feat.attributes())
                props = {field_names[i]: attrs[i] for i in range(min(len(field_names), len(attrs)))}
                drain_features.append({"type": "Feature", "properties": props, "geometry": gdict})

        if dem_layer is None and not drain_features:
            if not block_q:
                raise QgsProcessingException("Provide a DEM layer, a Drainage line layer, or a Block query.")
            stac_index = load_stac_catalog_index()
            registry = load_stac_metadata_registry()
            client = CoreStackStacClient(primary_root_url=stac_root)
            block = _resolve_block_records(block_q, stac_index, registry)[0]
            _, series_list = client.fetch_block_collection(
                block["collection_url"],
                state=block["state"],
                district=block["district"],
                block=block["block"],
                metadata_registry=registry,
            )
            by_key = {s.layer_key: s for s in series_list}
            if "drainage_lines_vector" in by_key:
                d_item = client.fetch_item(by_key["drainage_lines_vector"].latest_item().href)
                if d_item.is_direct_loadable:
                    d_path = client.download_item_data(d_item)
                    drain_features = json.loads(d_path.read_text(encoding="utf-8", errors="replace")).get("features") or []
            if "dem_raster" in by_key:
                r_item = client.fetch_item(by_key["dem_raster"].latest_item().href)
                if r_item.is_direct_loadable:
                    r_path = client.download_item_data(r_item)
                    cand = QgsRasterLayer(str(r_path), "CoRE Stack DEM", "gdal")
                    if cand.isValid():
                        dem_layer = cand

        # Mode A: Raindrop / Point Water Flow Trace
        if start_raw:
            parsed = parse_coordinate(start_raw)
            if parsed is None:
                raise QgsProcessingException(f"Invalid START_POINT coordinate: '{start_raw}'. Expected 'lat, lon'.")
            lat, lon = float(parsed.lat), float(parsed.lon)
            feats_out: List[Dict[str, Any]] = []
            seed_lon, seed_lat = lon, lat
            if dem_layer is not None:
                ext = dem_layer.extent()
                rect = QgsRectangle(
                    max(ext.xMinimum(), lon - 0.08),
                    max(ext.yMinimum(), lat - 0.08),
                    min(ext.xMaximum(), lon + 0.08),
                    min(ext.yMaximum(), lat + 0.08),
                )
                grid = _sample_raster_grid_for_extent(dem_layer, rect, grid_dim, grid_dim)
                ov = trace_dem_raindrop_path(
                    grid,
                    (rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum()),
                    lon,
                    lat,
                    drainage_features=drain_features or None,
                )
                if ov.get("found") and len(ov.get("overland_coords") or []) >= 2:
                    feats_out.append(
                        {
                            "type": "Feature",
                            "properties": {
                                "flow_role": "Overland Hillslope Runoff",
                                "stream_order": 0,
                                "length_km": ov["overland_km"],
                            },
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[p[0], p[1]] for p in ov["overland_coords"]],
                            },
                        }
                    )
                    if ov.get("stream_entry_point"):
                        seed_lon, seed_lat = ov["stream_entry_point"]
            if drain_features:
                st = trace_drainage_stream_network(drain_features, seed_lon, seed_lat)
                if st.get("found"):
                    feats_out.extend(st["feature_collection"]["features"])
            if not feats_out:
                raise QgsProcessingException("No water flow path could be traced at the specified point.")
            fc_out = {"type": "FeatureCollection", "features": feats_out}
            cat_colors = {
                "Overland Hillslope Runoff": "#d97706",
                "Downstream Flow Path to Outlet": "#1d4ed8",
                "Upstream Contributing Tributaries": "#38bdf8",
            }
            line_widths = {
                "Overland Hillslope Runoff": 0.90,
                "Downstream Flow Path to Outlet": 1.35,
                "Upstream Contributing Tributaries": 0.65,
            }
            dashed_cats = ("Overland Hillslope Runoff",)
            summary_obj = {"mode": "raindrop_trace", "lat": lat, "lon": lon, "features": len(feats_out)}
        else:
            # Mode B: Full-region DEM Surface Flow Direction & Runoff Corridor Simulation
            if dem_layer is None:
                raise QgsProcessingException(
                    "Provide a DEM raster (or a START_POINT for stream tracing) to simulate regional surface flow."
                )
            ext = dem_layer.extent()
            grid = _sample_raster_grid_for_extent(dem_layer, ext, grid_dim, grid_dim)
            sim = simulate_dem_surface_flow_field(
                grid,
                (ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum()),
            )
            fc_out = sim["lines_collection"]
            cat_colors = {
                "Major Valley Flow Corridor": "#1e3a8a",
                "Collector Nala / Runoff Channel": "#0284c7",
                "Hillslope Overland Flow": "#38bdf8",
            }
            line_widths = {
                "Major Valley Flow Corridor": 1.30,
                "Collector Nala / Runoff Channel": 0.80,
                "Hillslope Overland Flow": 0.44,
            }
            dashed_cats = ()
            summary_obj = {"mode": "terrain_surface_flow", **sim["summary"]}

        dest_id, count = _write_geojson_fc_to_sink(
            self,
            parameters,
            self.OUTPUT,
            context,
            fc_out,
            wkb_type=QgsWkbTypes.Type.LineString,
        )
        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = CategorizedLayerPostProcessor(
                category_field="flow_role",
                category_colors=cat_colors,
                extra_abstract="CoRE Stack Water Flow & Surface Runoff Simulation.",
                directional_arrows=True,
                line_widths=line_widths,
                dashed_categories=dashed_cats,
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        feedback.pushInfo(f"Generated {count} directional water-flow feature(s).")
        return {self.OUTPUT: dest_id, "SUMMARY_JSON": json.dumps(summary_obj)}
