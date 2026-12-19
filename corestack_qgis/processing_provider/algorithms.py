"""Five 100% STAC-direct QGIS Processing Toolbox algorithms for CoRE Stack.

Algorithms:
  1. corestack:fetch_stac_layers          — Load STAC layer(s) or a Guided Methodology Bundle with auto QML styling & aliases
  2. corestack:merge_dedup_mws            — Multi-Tehsil MWS deduplicated merge & multi-layer indicator join by uid/mws_id
  3. corestack:batch_stac_dossier         — Sample enclosing STAC block vector layers at every feature of a user point/polygon layer
  4. corestack:socio_env_stac_synthesis   — Socio-environmental & SHRUG STAC layer fetch + intensive/extensive rollup + choropleth
  5. corestack:enrich_location_codes      — Offline pure-Python OLC, DIGIPIN, and CS-* entity handle enrichment
"""

from __future__ import annotations

import json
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
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterString,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

from ..core import (
    DEFAULT_STAC_ROOT_URL,
    GUIDED_METHODOLOGY_BUNDLES,
    CoreStackStacClient,
    build_corestack_handle,
    find_enclosing_stac_blocks,
    get_methodology_bundle,
    infer_entity_type,
    load_stac_catalog_index,
    load_stac_metadata_registry,
    match_bundle_to_block_series,
    merge_and_deduplicate_mws_collections,
    search_stac_index,
    synthesize_socio_env_rollup,
)
from ..core.vector_ops import find_containing_feature
from ..styling import StacLayerPostProcessor

_BUNDLE_IDS = ["none"] + [b.id for b in GUIDED_METHODOLOGY_BUNDLES]
_BUNDLE_LABELS = ["(Use explicit layer keys below)"] + [b.title for b in GUIDED_METHODOLOGY_BUNDLES]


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
            raise QgsProcessingException(f"No CoRE Stack STAC block matched '{token}'.")
        rec = block_hit.payload
        if rec["collection_url"] not in seen_urls:
            seen_urls.add(rec["collection_url"])
            resolved.append(rec)
    if not resolved:
        raise QgsProcessingException("Specify at least one STAC block/tehsil query (e.g. 'Masalia, Dumka').")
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


def _qvariant_for_value(val: Any):
    if isinstance(val, bool):
        return QVariant.Int
    if isinstance(val, int):
        return QVariant.Int
    if isinstance(val, float):
        return QVariant.Double
    return QVariant.String


class FetchStacLayersAlgorithm(QgsProcessingAlgorithm):
    """Fetch STAC layer(s) or a Guided Methodology Bundle directly from CoRE Stack STAC."""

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
        return "Load CoRE Stack STAC Layers or Methodology Bundle"

    def group(self) -> str:
        return "STAC Data & Methodologies"

    def groupId(self) -> str:
        return "stac_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Fetches one or more CoRE Stack layers — or a complete Guided NRM Methodology Bundle "
            "(KYL, CLART, Drought, Restoration, Soil, Socio-Env/SHRUG) — directly from the public "
            "CoRE Stack STAC catalog, applying native QGIS .qml styles and STAC table:columns aliases."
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
                "Explicit STAC Layer Keys (comma-separated, used if bundle is None)",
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
                "STAC Root URL",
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
            assert bundle is not None
            selected_series, missing = match_bundle_to_block_series(bundle, series_list)
            if missing:
                feedback.pushInfo(f"Bundle '{bundle.title}': {len(missing)} optional layer(s) not published in this block yet.")
        else:
            wanted = [k.strip() for k in layer_keys_str.split(",") if k.strip()]
            by_key = {s.layer_key: s for s in series_list}
            selected_series = [by_key[k] for k in wanted if k in by_key]

        if not selected_series:
            raise QgsProcessingException("No matching STAC layers found in the selected block collection.")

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


class MergeDedupMwsAlgorithm(QgsProcessingAlgorithm):
    """Merge multi-tehsil, multi-layer MWS STAC vectors with automatic uid/mws_id deduplication."""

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
        return "Multi-Tehsil MWS Deduplicated Merge & Indicator Join (STAC)"

    def group(self) -> str:
        return "STAC Data & Methodologies"

    def groupId(self) -> str:
        return "stac_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Fetches one or more MWS-level vector STAC layers across multiple adjacent tehsils/blocks "
            "(semicolon-separated, e.g. 'Masalia, Dumka; Ranishwar, Dumka'), automatically deduplicates "
            "overlapping micro-watersheds by unique uid/mws_id, joins indicator columns cleanly, and "
            "enriches every MWS with OLC, DIGIPIN, and CS-MWS handles."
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
                "MWS STAC Vector Layer Keys (comma-separated)",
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
                "STAC Root URL",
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
        collected_table_cols: List[Dict[str, Any]] = []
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
                collected_table_cols.extend(item.table_columns)

        if not named_fcs:
            raise QgsProcessingException("No MWS vector STAC layers could be downloaded for the selected blocks.")

        merged_fc, stats = merge_and_deduplicate_mws_collections(named_fcs, enrich_codes=enrich_codes)
        feedback.pushInfo(
            f"Merged {stats['raw_features']} raw MWS features -> {stats['unique_mws']} unique MWS "
            f"(removed {stats['duplicates_removed']} cross-tehsil duplicates)."
        )

        # Infer schema across merged features
        col_order: List[str] = []
        col_types: Dict[str, Any] = {}
        for feat in merged_fc["features"]:
            for k, v in (feat.get("properties") or {}).items():
                if k not in col_types:
                    col_order.append(k)
                    col_types[k] = _qvariant_for_value(v)

        fields = QgsFields()
        for col in col_order:
            fields.append(QgsField(col, col_types[col]))

        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            QgsWkbTypes.Polygon,
            QgsCoordinateReferenceSystem("EPSG:4326"),
        )
        for feat in merged_fc["features"]:
            props = feat.get("properties") or {}
            qfeat = QgsFeature(fields)
            qfeat.setGeometry(_geojson_geom_to_qgs_geometry(feat.get("geometry")))
            qfeat.setAttributes([props.get(col) for col in col_order])
            sink.addFeature(qfeat)

        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = StacLayerPostProcessor(
                layer_key=layer_keys[0],
                metadata_registry=registry,
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {self.OUTPUT: dest_id, "UNIQUE_MWS": stats["unique_mws"], "DUPLICATES_REMOVED": stats["duplicates_removed"]}


class BatchStacDossierAlgorithm(QgsProcessingAlgorithm):
    """Enrich any user point/polygon layer with OLC/DIGIPIN/CS-* handles + sampled STAC attributes."""

    INPUT = "INPUT"
    LAYER_KEYS = "LAYER_KEYS"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "batch_stac_dossier"

    def displayName(self) -> str:
        return "Batch Point / Polygon STAC Dossier & Spatial Join"

    def group(self) -> str:
        return "STAC Data & Methodologies"

    def groupId(self) -> str:
        return "stac_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Resolves every feature in the input layer to its OLC, DIGIPIN, CS-* handle, and "
            "enclosing CoRE Stack STAC block, then samples the chosen STAC vector layers directly "
            "from public STAC to produce an enriched GIS layer."
        )

    def createInstance(self):
        return BatchStacDossierAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT, "Input point or polygon layer", [QgsProcessing.TypeVectorAnyGeometry]
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.LAYER_KEYS,
                "STAC Vector Layer Keys to Sample (comma-separated)",
                defaultValue="admin_boundaries_vector,drought_frequency_vector",
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "STAC Root URL",
                defaultValue=DEFAULT_STAC_ROOT_URL,
                optional=True,
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "STAC-Enriched Layer"))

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

        # First pass: collect features, compute location codes, cache STAC block GeoJSONs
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


class ShrugSocioEnvSynthesisAlgorithm(QgsProcessingAlgorithm):
    """Fetch socio-environmental / SHRUG STAC vector layers & synthesize extensive/intensive rollups."""

    BLOCK_QUERY = "BLOCK_QUERY"
    LAYER_KEY = "LAYER_KEY"
    STAC_ROOT_URL = "STAC_ROOT_URL"
    OUTPUT = "OUTPUT"

    _SOCIO_OPTIONS = [
        ("auto", "Auto-select best published Socio-Env / SHRUG STAC layer in block"),
        ("shrug_pm25_vector", "SHRUG PM2.5 Air Pollution (when published in STAC)"),
        ("shrug_rwi_vector", "SHRUG Relative Wealth & Population 2021 (when published in STAC)"),
        ("shrug_viirs_nightlights_vector", "SHRUG VIIRS Night Lights (when published in STAC)"),
        ("shrug_vcf_forest_vector", "SHRUG MODIS VCF Tree Cover (when published in STAC)"),
        ("shrug_secc_consumption_vector", "SHRUG SECC Consumption & Poverty (when published in STAC)"),
        ("shrug_economic_census_vector", "SHRUG Economic Census 2013 (when published in STAC)"),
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
        return "SHRUG & Socio-Environmental STAC Choropleth & Rollup"

    def group(self) -> str:
        return "STAC Data & Methodologies"

    def groupId(self) -> str:
        return "stac_methodologies"

    def shortHelpString(self) -> str:
        return (
            "Fetches socio-environmental STAC vector layers (published SHRUG v2.2 STAC layers, "
            "Mission Antyodaya, Facilities Proximity, or Livestock Census) directly from STAC, "
            "computes extensive sums vs population/area-weighted intensive means using STAC unit "
            "metadata, and outputs a choropleth-styled QGIS layer."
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
                "Socio-Environmental / SHRUG STAC Layer",
                options=[lbl for _, lbl in self._SOCIO_OPTIONS],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.STAC_ROOT_URL,
                "STAC Root URL",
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
                f"Layer '{chosen_key}' is not yet published in STAC for {block['block']}. "
                f"Available socio-env layers: {[k for k, _ in self._SOCIO_OPTIONS[1:] if k in by_key]}"
            )

        item = client.fetch_item(target_ser.latest_item().href)
        path = client.download_item_data(item)
        fc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        features = fc.get("features") or []
        rollup = synthesize_socio_env_rollup(features, column_registry=registry.get("columns"))
        feedback.pushInfo(
            f"Synthesized {rollup['feature_count']} features from STAC '{target_ser.layer_key}' "
            f"(weight={rollup['weight_field']}, {len(rollup['indicators'])} numeric indicators)."
        )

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

        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            QgsWkbTypes.Polygon,
            QgsCoordinateReferenceSystem("EPSG:4326"),
        )
        for feat in features:
            props = feat.get("properties") or {}
            qf = QgsFeature(fields)
            qf.setGeometry(_geojson_geom_to_qgs_geometry(feat.get("geometry")))
            qf.setAttributes([props.get(c) for c in col_order])
            sink.addFeature(qf)

        if hasattr(context, "willLoadLayerOnCompletion") and context.willLoadLayerOnCompletion(dest_id):
            self._post_processor = StacLayerPostProcessor(
                item=item,
                layer_key=target_ser.layer_key,
                metadata_registry=registry,
            )
            context.layerToLoadOnCompletionDetails(dest_id).setPostProcessor(self._post_processor)

        return {self.OUTPUT: dest_id, "SUMMARY_JSON": json.dumps(rollup)}


class EnrichLocationCodesAlgorithm(QgsProcessingAlgorithm):
    """Offline pure-Python enrichment adding olc, digipin, and CS-* entity handle columns."""

    INPUT = "INPUT"
    ENTITY_TYPE = "ENTITY_TYPE"
    OUTPUT = "OUTPUT"

    _ENTITY_CHOICES = ["AUTO", "MWS", "VIL", "WB", "TEH", "GP", "PT"]

    def name(self) -> str:
        return "enrich_location_codes"

    def displayName(self) -> str:
        return "Enrich Vector Layer with CoRE Stack Handles, OLC & DIGIPIN"

    def group(self) -> str:
        return "Location Codes & Spatial Indexing"

    def groupId(self) -> str:
        return "location_codes"

    def shortHelpString(self) -> str:
        return (
            "100% offline enrichment that appends Open Location Code (olc), India Post DIGIPIN "
            "(digipin), and CoRE Stack entity handle (cs_handle, e.g. CS-MWS:<uid>@<OLC>) to every "
            "feature in a QGIS vector layer."
        )

    def createInstance(self):
        return EnrichLocationCodesAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT, "Input vector layer", [QgsProcessing.TypeVectorAnyGeometry]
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
