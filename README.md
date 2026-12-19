# CoRE Stack Explorer Plugin for QGIS (`corestack_qgis`)

**CoRE Stack Explorer** is a zero-dependency PyQGIS plugin for **[CoRE Stack](https://core-stack.org/)** — built for NGOs, watershed planners, Gram Sabhas, researchers, and GIS practitioners to **visualize, click-to-inspect, interpret, and analyze** CoRE Stack's 80+ socio-ecological layers and Natural Resource Management (NRM) methodologies directly inside **QGIS 3.28+ and QGIS 4.x**.

No local backend server, no cloned CoRE Stack repository, and no external `pip` packages are required — public data catalogs, styles, and schemas are fetched transparently under the hood (with automatic mirror failover).

## What You Can Do in QGIS

### 1. **CoRE Stack Inspector** (Dedicated Map Tool & Toolbar Button)
Click anywhere on the QGIS map canvas to immediately see the **real properties and plain-English socio-ecological meaning** at that exact spot across all your loaded layers:
- **Loaded Rasters (Exact Pixel Sampling):** Decodes CLART recharge/runoff classes (1–5), LULC classes (1–12), Terrain landforms (1–11), Slope %, Stream Order, Distance to Drainage, Soil Health (N/P/K/OC), Tree Health/Restoration, and DEM — plus **automatic multi-year pixel trajectory** whenever multiple years of LULC/water/tree layers are loaded (e.g. `2017 Single Kharif → 2023 Double Cropped`).
- **Loaded Vectors (Exact Enclosing Polygon / Nearest Line & Point):** Highlights the **actual clicked polygon or feature geometry** on the QGIS map canvas and decodes wide CoRE Stack tables into human-readable indicators, inline **trend charts**, and NRM recommendations:
  - Groundwater & 215-column Fortnightly Water Balance (net well-depth trend, recharge vs. decline)
  - 103-column LULC & 56-column Cropping Intensity (Single-Kharif rainfed dependence vs. Double/Triple cropping)
  - 169-column Surface Waterbodies (Kharif → Rabi → Zaid persistence & desilting/rejuvenation priority)
  - Drought Frequency & Causality (visual 2017–2024 severity strip & dry-spell count)
  - Aquifers & Stage of Groundwater Extraction (SOGE), Terrain Clusters, Villages / Mission Antyodaya, and NREGA assets
- Optional **"Fetch Remote Block Summary"** button queries enclosing tehsil data even before loading layers; export any inspection report to **HTML, GeoJSON, or CSV**.

### 2. **Analyze & Plan — Native QGIS Desktop Integrations**
Harness full desktop QGIS capabilities on CoRE Stack data:
- **Watershed Stress & Opportunity Diagnostic:** Evaluates every Micro-Watershed (`uid`) across groundwater stress, drought incidence, rainfed single-Kharif irrigation risk, and seasonal pond rejuvenation opportunities; adds a categorized priority layer (`Critical / High / Moderate / Stable`) with **1-click native QGIS canvas feature selection** filters (`Critical/High`, `GW Stress`, `Drought`, `Rainfed`, `Waterbody Rejuv`).
- **Ridge-to-Valley Hydrological Network Tracer:** Traces all upstream catchment (ridge) and downstream cascade (valley) micro-watersheds from the selected/clicked MWS using `mws_connectivity_vector` and adds an annotated flow-chain layer.
- **Custom AOI / Polygon Zonal Landscape & CLART Breakdown:** Pick *any* QGIS polygon layer (a village, Gram Panchayat, farm plot, or temporary scratch polygon you drew) to compute hectare & `%` class breakdowns across all loaded CoRE Stack rasters and intersecting vectors.
- **Programmable NRM Intervention Site Suitability Mapper:** Combines loaded CLART, Slope %, LULC, Stream Order, Drainage Distance, and Natural Depressions rasters into styled candidate-zone layers for **Check Dams**, **Percolation Tanks**, **Farm Ponds**, or **Contour Trenches & Commons Restoration** (automatically excluding Built-up & Perennial Water).
- **1-Click QGIS Temporal Animation (`QgsDateTimeRange`):** Auto-configures July 1 – June 30 Indian agricultural-year ranges on loaded multi-year layers so you can scrub or export animated time-lapses with QGIS's built-in Temporal Controller.
- **1-Click Print-Ready Watershed Map Layout (`QgsPrintLayout`):** Builds an A4 Landscape publication/Gram-Sabha planning map (map frame, title, linked legend, watershed summary box, metric scale bar, attribution footer) and opens QGIS Layout Designer directly.

### 3. **Layers & Guided NRM Methodology Bundles**
- Browse **643+ Tehsils/Blocks across 25 states** (`State → District → Block`) and **23 Pan-India collections** with multi-year selection (`Latest`, specific year, or `All Years Time-Series`).
- Load any of **6 Guided NRM Methodology Bundles** (*Know Your Landscape*, *CLART Water Recharge*, *Drought & Cropping Vulnerability*, *Forest & Restoration*, *Soil Health*, *Socio-Environmental & SHRUG*) in optimal cartographic z-order with official CoRE Stack `.qml` styles and human-readable field aliases.
- Quiet supporting helpers: `Ctrl+K` Locator (`cs`) with 9-script Indic search & DIGIPIN/OLC/`CS-*` coordinate lookup, plus an expandable Methodology Lineage Viewer.

### 4. **9 Native QGIS Processing Toolbox Algorithms (`CoRE Stack`)**
Chainable in QGIS Graphical Modeler & batch processing:
1. `corestack:fetch_stac_layers` — Load CoRE Stack Layers or Methodology Bundle
2. `corestack:watershed_stress_diagnostic` — Watershed Stress & Opportunity Diagnostic
3. `corestack:trace_watershed_network` — Trace Upstream & Downstream Watershed Network (Ridge-to-Valley)
4. `corestack:aoi_landscape_breakdown` — AOI / Polygon Landscape & CLART Area Breakdown
5. `corestack:nrm_site_suitability` — NRM Intervention Site Suitability Mapper
6. `corestack:merge_dedup_mws` — Multi-Tehsil Micro-Watershed Merge & Indicator Join
7. `corestack:batch_stac_dossier` — Sample CoRE Stack Layers at Points / Polygons
8. `corestack:socio_env_stac_synthesis` — Socio-Environmental & Welfare Choropleth Synthesis
9. `corestack:enrich_location_codes` — Enrich Vector Layer with Location Codes

## Installation

1. Open QGIS → **Plugins → Manage and Install Plugins → Install from ZIP**.
2. Select `qgis-corestack-0.2.0.zip` and click **Install Plugin**.
3. Pair optionally with `qgis-digipin-0.1.0.zip` (`DIGIPIN Spatial Grid & Search`) for live dynamic DIGIPIN canvas grid overlays.

## Development & Verification

```bash
python3 scripts/package_plugin.py
python3 -m unittest discover -s tests -v
```

## Author, License & Data Governance

- **Author:** Amit Kumar (`k.a.m.i.t@protonmail.com`)
- **Plugin code:** GNU Affero General Public License v3.0 or later (**AGPL-3.0-or-later**) — see [LICENSE](LICENSE).
- **CoRE Stack secondary datasets:** **CC-BY-4.0 / CC-BY-SA-4.0**
- **Community data governance:** Primary community datasets remain owned and governed by respective village Gram Sabhas.
