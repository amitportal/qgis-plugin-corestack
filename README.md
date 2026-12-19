# CoRE Stack Explorer for QGIS (`corestack_qgis`)

<p align="center">
  <img src="assets/brand/corestack_logo.svg" alt="CoRE Stack Logo" width="110" />
</p>

**CoRE Stack Explorer (`v0.4.2`)** is a zero-dependency PyQGIS plugin for **[CoRE Stack](https://core-stack.org/)** — built for NGOs, watershed planners, Gram Sabhas, researchers, and GIS practitioners to **discover, click-to-inspect, animate, interpret, and analyze** CoRE Stack's open socio-ecological layers and Natural Resource Management (NRM) methodologies directly inside **QGIS 3.28+ and QGIS 4.x**.

No local backend server, no cloned CoRE Stack repository, and no external `pip` packages are required — public catalogs, official `.qml` styles, and schemas are fetched transparently under the hood (with live STAC API auto-discovery and automatic mirror failover).

---

## Quick Download & Installation

### Option 1 — Auto-Updating Custom QGIS Plugin Repository (Recommended)
1. Open QGIS → **Plugins → Manage and Install Plugins… → Settings**.
2. Click **Add…** under **Plugin Repositories**:
   - **Name:** `CoRE Stack Official Repository`
   - **URL:** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
3. Search for **CoRE Stack Explorer** in the **All** tab and click **Install Plugin**.

### Option 2 — Direct 1-Click ZIP Download
- **Latest Release ZIP:** [`qgis-corestack-0.4.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip)
- In QGIS: **Plugins → Manage and Install Plugins… → Install from ZIP** → select `qgis-corestack-0.4.2.zip` → **Install Plugin**.

### Illustrated Live Tutorial & Video Walkthrough
- **Complete Step-by-Step Guide (with live Windows QGIS 4.2.3 screenshots & animated clips):** [docs/tutorial/TUTORIAL.md](docs/tutorial/TUTORIAL.md) (and standalone [docs/tutorial/TUTORIAL.html](docs/tutorial/TUTORIAL.html))
- **YouTube Narration Script & Storyboard:** [docs/tutorial/YOUTUBE_SCRIPT_AND_STORYBOARD.md](docs/tutorial/YOUTUBE_SCRIPT_AND_STORYBOARD.md)
- **Publishing Guide (`plugins.qgis.org`):** [PUBLISHING.md](PUBLISHING.md)
- **Reusable Vectorized Brand Assets (for all CoRE Stack platforms):** [`assets/brand/corestack_logo.svg`](assets/brand/corestack_logo.svg) & [`assets/brand/corestack_logo_badge.svg`](assets/brand/corestack_logo_badge.svg)

---

## Key Capabilities (`v0.4.2`)

### 1. Zero Duplicate Layers, Transparent Downloads & Scrollable Ergonomics
- **Zero Duplicate Layers & Zero Redundant Downloads:** Live `[✓ On Map]` and `[● Cached]` badges prevent re-downloading cached layers or adding duplicate copies to your QGIS Layer Tree (with an explicit **Force reload** toggle when needed).
- **Pre-Flight Bundle Download Manifests:** Preview the exact list of layers a Guided Bundle will reuse, read from local disk cache, or download *before* clicking **Load Bundle**.
- **Live Downloads & Cache Activity Ledger:** Determinate step-by-step progress bar, live footer **Downloads (N)** pill, human-readable cache filenames, and 1-click **Open Cache Folder**.
- **Proper Scrollbars & Draggable Panes:** Full `QScrollArea` scrolling across all 4 tabs and draggable `QSplitter` dividers so every layer list, chart, and analytical result is comfortable to explore.

### 2. Auto-Updating Live STAC Discovery & Universal Future-Layer Support
- **Automatic Live Catalog Discovery:** Quietly syncs CoRE Stack's live STAC FastAPI (`https://api.stac.core-stack.org/`) alongside the Pan-India catalog (~2s, 683+ blocks across 25 states) so newly published regions and layers appear automatically.
- **Future Layers Work Automatically:** Any unseen future raster with STAC `classification:classes` metadata and any unseen future vector layer (including auto-detected yearly/date time-series columns) automatically work in **CoRE Stack Inspector**, **Interactive Indicator Explorer**, **1-Click Choropleth**, **AOI Breakdown**, and **Custom Multi-Layer Suitability**.

### 3. **CoRE Stack Inspector** (Dedicated Map Tool & Toolbar Button)
Click anywhere on the QGIS map canvas to inspect **exact pixel meaning & highlighted polygon properties**:
- **Rasters:** Decodes CLART recharge/runoff classes (1–5), LULC classes (1–12), Terrain (1–11), Slope %, Stream Order, Drainage Distance, Soil Health, Tree Restoration, DEM, and any future STAC raster — plus 3×3 continuous neighborhood stats and **automatic multi-year pixel trajectories** (`2017 → 2024`).
- **Vectors:** Highlights the exact clicked polygon/feature directly on the canvas with 1-click **Select**, **Zoom**, **Raindrop Flow**, and **MWS In/Out**; automatically decodes CoRE Stack's serialized JSON water-balance columns (`Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`, `WellDepth`) into annual hydrological tables and crisp embedded PNG charts, alongside Drought, Cropping Intensity, Waterbodies, Aquifers/SOGE, Mission Antyodaya, Village ADI, Drainage, and NREGA decoders.

### 4. **Analyze & Plan** — Full QGIS Desktop + CoRE Stack Analytics
- **Active Block Sync to Map View:** Always see which landscape your analytics target and snap to the block under the canvas center in one click.
- **Watershed Stress & Opportunity Diagnostic:** Fast micro-watershed scoring across Groundwater Stress, Drought, Rainfed Single-Kharif Risk, SOGE, and Seasonal Waterbody Rejuvenation with 1-click canvas selection filters.
- **Live Animated Water Flow, MWS Inflow/Outflow & Hydrological Time-Series Animator (New in `v0.4.0`):**
  - **Live Flowing Streams, Rivers & Canals (`Streams+Rivers+Canals` + `▶ Play`):** Loads & automatically orients CoRE Stack `Drainage Lines`, `Rivers` (royal blue), and `Irrigation Canals` (violet) strictly downhill using DEM elevation + stream tangents, then animates live glistening droplets and arrowheads smoothly along every channel using crash-proof native C++ `QgsMarkerLineSymbolLayer` rendering (QGIS 3.28+ Qt5 & QGIS 4.x Qt6).
  - **Click Any Micro-Watershed (`MWS In/Out` from Inspector or Analyze & Plan):** Shows *how water enters* the clicked MWS (immediate upstream feeding MWS, exact cyan inflow channel entry gates, or Headwater Ridge 100%-local-rainfall classification), *what flows inside it* (streams, rivers, named canals), and *where water exits* (red outflow pour points & receiving downstream MWS cascade).
  - **14-Day Fortnightly Water Balance Animator (`2017–2026`):** Interactive Play/Pause/Scrub/Speed (`0.5×–4×`) animation of `RunOff`, `Precipitation`, Groundwater Recharge/Draft (`DeltaG`), and Groundwater Storage (`G`) across 14-day hydrological cycles — coupling live stream-current speed to each fortnight's monsoon runoff pulse!
  - **Surface Waterbodies Fill & Dry Cycle Animator:** Steps smoothly across `Kharif (Monsoon Fill) → Rabi (Winter Retention) → Zaid (Summer Dry-Out)` seasonal frames (`2017–2026`) with live brimming/wet/dry pond counters showing ponds filling deep navy in Kharif and parching to golden-amber beds in Zaid.
  - **Drop a Raindrop Flow Tracer & Regional DEM Terrain Flow Simulator:** Click anywhere to trace **Overland DEM Hillslope Runoff → Stream Channel → River Outlet**, all **Upstream Contributing Tributaries**, and an inline **Longitudinal Elevation Profile PNG chart**, or run $O(N \log N)$ D8 surface runoff & ponding-sink simulation on any DEM anywhere!
- **Interactive Indicator Explorer & 1-Click Choropleth:** Histogram PNG, Min/Median/Mean/Max stats, Top/Bottom-5 table, instant 5-class quantile choropleth styling, Top/Bottom 20% canvas selection, and native Attribute Table shortcut for *any* loaded vector layer.
- **Custom Polygon / AOI Landscape Breakdown:** Exact hectare & `%` breakdown across all loaded rasters & vectors for any village, Gram Panchayat, or hand-drawn polygon.
- **NRM Presets & Custom Multi-Layer Raster Suitability Mapper:** Built-in presets (*Check Dams*, *Percolation Tanks*, *Farm Ponds*, *Contour Trenches*) plus **Custom Multi-Layer Raster Rules** (intersecting any 1–2 rasters by class list or range).
- **Native QGIS Temporal Animation, Gram Sabha A4 Print Map Layout & DPR Report Export:** Configure `QgsDateTimeRange` (2017–2026 agricultural years), generate an A4 Print Layout with the vectorized CoRE Stack logo and WGS84 metric scale bar, or export a combined HTML + CSV Watershed DPR Report.

### 5. **10 Native QGIS Processing Toolbox Algorithms (`CoRE Stack`)**
Chainable in QGIS Graphical Modeler & batch workflows:
1. `corestack:fetch_stac_layers` — Load CoRE Stack Layers or Methodology Bundle
2. `corestack:watershed_stress_diagnostic` — Watershed Stress & Opportunity Diagnostic
3. `corestack:trace_watershed_network` — Trace Upstream & Downstream Watershed Network (Ridge-to-Valley)
4. `corestack:aoi_landscape_breakdown` — AOI / Polygon Landscape & CLART Area Breakdown
5. `corestack:nrm_site_suitability` — NRM Intervention Site Suitability Mapper
6. `corestack:merge_dedup_mws` — Multi-Tehsil Micro-Watershed Merge & Indicator Join
7. `corestack:batch_stac_dossier` — Sample CoRE Stack Layers at Points / Polygons
8. `corestack:socio_env_stac_synthesis` — Socio-Environmental & Welfare Choropleth Synthesis
9. `corestack:enrich_location_codes` — Enrich Vector Layer with Location Codes
10. `corestack:simulate_water_flow` — Trace & Simulate Water Flow (Drainage Network & DEM Runoff)

---

## Development & Verification

```bash
python3 -m unittest discover -s tests -v
python3 scripts/package_plugin.py
python3 scripts/build_qgis_repo_xml.py
```

## Author, License & Community Data Governance

- **Author:** Amit Kumar (`k.a.m.i.t@protonmail.com`)
- **Plugin code:** GNU Affero General Public License v3.0 or later (**AGPL-3.0-or-later**) — see [LICENSE](LICENSE).
- **CoRE Stack secondary datasets:** **CC-BY-4.0 / CC-BY-SA-4.0**
- **Community data governance:** Primary community datasets remain owned and governed by respective village Gram Sabhas; always respect informed community consent.
