"""Guided CoRE Stack NRM Methodology Bundles & STACD Pipeline DAG Lineage Engine.

Turns CoRE Stack's 80+ STAC layers into intuitive, goal-driven Natural Resource Management
(NRM) methodology bundles with optimal GIS cartographic z-order and interactive STACD
pipeline dependency exploration.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .stac_client import StacLayerSeries

CORESTACK_CODE_BASE_URL = "https://github.com/core-stack-org/core-stack-backend/tree/main/computing"


@dataclass(frozen=True)
class MethodologyBundle:
    id: str
    title: str
    subtitle: str
    rubric: str
    layer_keys: Tuple[str, ...]  # ordered logically; z-order helper sorts rasters -> polygons -> lines -> points
    code_url: str


GUIDED_METHODOLOGY_BUNDLES: Tuple[MethodologyBundle, ...] = (
    MethodologyBundle(
        id="kyl_diagnostic",
        title="Know Your Landscape (KYL) Watershed Diagnostic",
        subtitle="Baseline administrative, hydrological, land-use, cropping, and socio-economic overview",
        rubric=(
            "Combine micro-watershed water balance (delta-G / well-depth trend) with 10 m IndiaSAT "
            "seasonal LULC, cropping intensity, mapped surface waterbodies, village boundaries, and "
            "Mission Antyodaya indicators to identify water-stressed and single-cropped watersheds."
        ),
        layer_keys=(
            "land_use_land_cover_raster",
            "change_in_well_depth_vector",
            "water_balance_fortnightly_vector",
            "cropping_intensity_vector",
            "surface_water_bodies_vector",
            "admin_boundaries_vector",
            "antyodaya_2020_vector",
            "drainage_lines_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/mws",
    ),
    MethodologyBundle(
        id="clart_water_structures",
        title="Water Structure & Recharge Planning (CLART Methodology)",
        subtitle="Site selection for recharge, surface water harvesting, check dams, and soil-water conservation",
        rubric=(
            "Overlay 30 m CLART classes (1: Good recharge, 2: Moderate recharge, 3: Surface water "
            "harvesting, 4: Regeneration, 5: High runoff zone) with Slope %, Natural Depressions, "
            "Stream Order, Drainage Lines, Aquifers, Stage of Groundwater Extraction (SOGE), "
            "Waterbody Zone of Influence (ZOI), and existing NREGA works."
        ),
        layer_keys=(
            "clart_raster",
            "slope_percentage_raster",
            "natural_depressions_raster",
            "stream_order_raster",
            "aquifer_vector",
            "stage_of_groundwater_extraction_vector",
            "swb_waterbodies_ZoI_vector",
            "surface_water_bodies_vector",
            "drainage_lines_vector",
            "nrega_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/clart",
    ),
    MethodologyBundle(
        id="drought_cropping_vulnerability",
        title="Agricultural Drought & Cropping Vulnerability",
        subtitle="Multi-year drought frequency, causality, cropping intensity, and land-use degradation",
        rubric=(
            "Implement the GoI Manual for Drought Management (CHIRPS + VCI + IndiaSAT): inspect "
            "Severe/Moderate/Mild drought frequency and dryspell lengths alongside Drought Causality, "
            "Cropping Intensity, Cropping Area Reduction change detection, and Annual Water Balance."
        ),
        layer_keys=(
            "change_cropping_reduction_raster",
            "change_cropping_intensity_raster",
            "drought_frequency_vector",
            "drought_causality_vector",
            "cropping_intensity_vector",
            "change_in_well_depth_vector",
            "admin_boundaries_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/drought",
    ),
    MethodologyBundle(
        id="tree_health_restoration",
        title="Tree Health, Forest Fringe & Landscape Restoration",
        subtitle="Canopy density/height trajectories, forest fringe degradation, and plantation suitability",
        rubric=(
            "Prioritize ecological restoration by combining WRI Restoration Opportunities and "
            "Plantation Site Suitability with 25 m Tree Canopy Cover Density (CCD), Canopy Height (CH), "
            "Tree Cover Gain/Loss, Forest Fringe degradation, and Tree-in-Grassland layers."
        ),
        layer_keys=(
            "wri_restoration_raster",
            "site_suitability_raster",
            "tree_canopy_cover_density_raster",
            "tree_canopy_height_raster",
            "change_tree_cover_gain_raster",
            "change_tree_cover_loss_raster",
            "restoration_vector",
            "forest_fringe_vector",
            "tree_in_grassland_vector",
            "forest_fire_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/tree_health",
    ),
    MethodologyBundle(
        id="soil_agroecology",
        title="Soil Health & Agro-Ecology Assessment",
        subtitle="Soil organic carbon & NPK nutrients with terrain-stratified LULC and agro-ecological context",
        rubric=(
            "Compare 30 m Soil Health nutrient rasters (Organic Carbon, N, P, K) and Soil Type "
            "against Terrain Classification, LULC on Plains vs Slopes, and Agroecological Service "
            "Organizations to guide regenerative agriculture interventions."
        ),
        layer_keys=(
            "soil_health_raster_OC",
            "soil_health_raster_N",
            "soil_health_raster_P",
            "soil_health_raster_K",
            "terrain_raster",
            "soil_type_vector",
            "lulcXplain_vector",
            "lulcXslope_vector",
            "agroecological_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/terrain_descriptor",
    ),
    MethodologyBundle(
        id="socio_env_shrug",
        title="Socio-Environmental & SHRUG v2.2 Multilevel Overlay",
        subtitle="Community welfare, access to facilities, livestock, and SHRUG air/wealth/lights/poverty layers",
        rubric=(
            "Integrate hydrological boundaries with Mission Antyodaya, Facilities Proximity, Livestock "
            "Census, and any published SHRUG v2.2 STAC layers (PM2.5 Air Pollution, Relative Wealth & "
            "Population, VIIRS Nightlights, MODIS VCF Tree Cover, SECC Consumption & Poverty, Economic "
            "Census) for equitable NRM targeting."
        ),
        layer_keys=(
            "shrug_pm25_vector",
            "shrug_rwi_vector",
            "shrug_viirs_nightlights_vector",
            "shrug_vcf_forest_vector",
            "shrug_secc_consumption_vector",
            "shrug_economic_census_vector",
            "antyodaya_2020_vector",
            "facilities_proximity_vector",
            "livestocks_vector",
            "admin_boundaries_vector",
        ),
        code_url=f"{CORESTACK_CODE_BASE_URL}/misc",
    ),
)

# Maps STACD dataset IDs -> canonical STAC layer_key so clicking a pipeline node loads its STAC item!
STACD_DATASET_TO_STAC_LAYER_KEY: Dict[str, str] = {
    "MWS_Boundaries": "change_in_well_depth_vector",
    "Admin_Boundary_Asset": "admin_boundaries_vector",
    "NREGA_Layer": "nrega_vector",
    "LULC_Raster": "land_use_land_cover_raster",
    "LULC_Vector": "land_use_land_cover_vector",
    "Change_Detection_Asset": "change_tree_cover_gain_raster",
    "Change_Detection_Vector_Asset": "change_tree_cover_gain_vector",
    "Terrain_Raster": "terrain_raster",
    "Terrain_Vector": "terrain_vector",
    "LULC_Terrain_Plain_Asset": "lulcXplain_vector",
    "LULC_Terrain_Slope_Asset": "lulcXslope_vector",
    "Cropping_Intensity_Asset": "cropping_intensity_vector",
    "SWB_Layer_Asset": "surface_water_bodies_vector",
    "ZOI_Asset": "swb_waterbodies_ZoI_vector",
    "Tree_Health_CH_Raster_Asset": "tree_canopy_height_raster",
    "Tree_Health_CH_Vector_Asset": "ch_vector_2017_2023",
    "Tree_Health_CCD_Raster_Asset": "tree_canopy_cover_density_raster",
    "Tree_Health_CCD_Vector_Asset": "ccd_vector_2017_2023",
    "Tree_Health_OC_Raster_Asset": "tree_cover_change_raster",
    "Tree_Health_OC_Vector_Asset": "tree_cover_change_vector",
    "Soil_Health_Asset": "soil_health_vector",
    "Aquifer_Vector_Asset": "aquifer_vector",
    "Livestock_Asset": "livestocks_vector",
    "Antyodaya_Asset": "antyodaya_2020_vector",
    "PM25_Asset": "shrug_pm25_vector",
    "RWI_Asset": "shrug_rwi_vector",
    "VIIRS_Asset": "shrug_viirs_nightlights_vector",
    "VCF_Asset": "shrug_vcf_forest_vector",
    "SECC_Consumption_Asset": "shrug_secc_consumption_vector",
    "EC13_Asset": "shrug_economic_census_vector",
    "Drainage_Density_Asset": "drainage_density_vector",
    "River_Asset": "river_vector",
    "Canal_Asset": "canal_vector",
    "Digital_Elevation_Model_Asset": "dem_raster",
    "Facilities_Proximity_Asset": "facilities_proximity_vector",
    "Drainage_Lines_Asset": "drainage_lines_vector",
    "Restoration_Opportunity_Asset": "wri_restoration_raster",
    "SOGE_Vector_Asset": "stage_of_groundwater_extraction_vector",
    "LCW_Conflict_Asset": "lcw_conflict_vector",
    "Agro_Ecological_Asset": "agroecological_vector",
    "Factory_CSR_Asset": "factory_csr_vector",
    "Green_Credit_Asset": "green_credits_vector",
    "Natural_Depression_Asset": "natural_depressions_raster",
    "Dist_to_Drainage_Asset": "distance_to_upstream_drainage_line_raster",
    "Catchment_Area_Asset": "catchment_area_singleflow_raster",
    "Slope_Percentage_Asset": "slope_percentage_raster",
    "MWS_Connectivity_Asset": "mws_connectivity_vector",
    "Soil_Type_Asset": "soil_type_vector",
}


def get_methodology_bundle(bundle_id: str) -> Optional[MethodologyBundle]:
    for b in GUIDED_METHODOLOGY_BUNDLES:
        if b.id == bundle_id:
            return b
    return None


def layer_cartographic_z_rank(layer_key: str, layer_type: str = "") -> int:
    """Return GIS stacking rank (higher = drawn on top in QGIS Layer Tree).

    Order (bottom -> top):
      0: Base rasters (LULC, CLART, Terrain, Soil, Restoration, Tree rasters)
      1: Polygon analytical layers (MWS water balance, Drought, Cropping, SHRUG, Aquifer)
      2: Administrative / Village outlines & Waterbodies
      3: Linear networks (Drainage lines, Rivers, Canals, Stream order)
      4: Point / Asset overlays (NREGA works, Facilities, Industry/CSR, Agroecological orgs)
    """
    lk = (layer_key or "").lower()
    lt = (layer_type or "").lower()
    if lt == "raster" or "raster" in lk:
        return 0
    if any(tok in lk for tok in ("nrega", "factory_csr", "agroecological", "green_credit", "facilities")):
        return 4
    if any(tok in lk for tok in ("drainage_lines", "stream_order_vector", "river", "canal")):
        return 3
    if any(tok in lk for tok in ("admin_boundaries", "surface_water_bodies", "zoi")):
        return 2
    return 1


def match_bundle_to_block_series(
    bundle: MethodologyBundle,
    block_series: Sequence[StacLayerSeries],
) -> Tuple[List[StacLayerSeries], List[str]]:
    """Return (matched_series_sorted_bottom_to_top, missing_layer_keys) for a block's STAC series."""
    by_key = {s.layer_key: s for s in block_series}
    matched: List[StacLayerSeries] = []
    missing: List[str] = []
    for key in bundle.layer_keys:
        if key in by_key:
            matched.append(by_key[key])
        else:
            missing.append(key)
    matched.sort(key=lambda s: (layer_cartographic_z_rank(s.layer_key, s.layer_type), s.display_name))
    return (matched, missing)


def resolve_stacd_lineage(
    dags: Sequence[Dict[str, Any]],
    algorithm_or_dataset_id: str,
) -> Dict[str, Any]:
    """Trace upstream inputs and downstream dependents for a STACD algorithm or dataset node."""
    target = (algorithm_or_dataset_id or "").strip()
    producers: Dict[str, Dict[str, Any]] = {}
    consumers: Dict[str, List[Dict[str, Any]]] = {}
    all_algos: Dict[str, Dict[str, Any]] = {}

    for dag in dags:
        for algo in dag.get("algorithms") or []:
            aid = algo.get("id", "")
            enriched = {**algo, "dag_id": dag.get("id", ""), "dag_name": dag.get("name", "")}
            all_algos[aid] = enriched
            for out_ds in algo.get("outputs") or []:
                producers[out_ds] = enriched
            for in_ds in algo.get("inputs") or []:
                consumers.setdefault(in_ds, []).append(enriched)

    # Identify starting algorithm
    start_algo = all_algos.get(target) or producers.get(target)
    if start_algo is None:
        return {
            "found": False,
            "query": target,
            "upstream_chain": [],
            "downstream_algorithms": [],
            "stac_layer_keys": [],
        }

    # Walk upstream dependency chain (BFS with cycle guard)
    upstream_chain: List[Dict[str, Any]] = []
    visited = set()
    queue = [start_algo]
    while queue:
        cur = queue.pop(0)
        cid = cur["id"]
        if cid in visited:
            continue
        visited.add(cid)
        upstream_chain.append(cur)
        for in_ds in cur.get("inputs") or []:
            prod = producers.get(in_ds)
            if prod and prod["id"] not in visited:
                queue.append(prod)
    upstream_chain.reverse()  # root -> target execution order

    downstream: List[Dict[str, Any]] = []
    for out_ds in start_algo.get("outputs") or []:
        for cons in consumers.get(out_ds) or []:
            if cons["id"] not in {d["id"] for d in downstream}:
                downstream.append(cons)

    mapped_keys = [
        STACD_DATASET_TO_STAC_LAYER_KEY[ds]
        for ds in (start_algo.get("outputs") or [])
        if ds in STACD_DATASET_TO_STAC_LAYER_KEY
    ]
    return {
        "found": True,
        "query": target,
        "algorithm": start_algo,
        "upstream_chain": upstream_chain,
        "downstream_algorithms": downstream,
        "stac_layer_keys": mapped_keys,
        "code_url": f"{CORESTACK_CODE_BASE_URL}",
    }
