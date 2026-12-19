# CoRE Stack Explorer for QGIS (`corestack_qgis`)

<p align="center">
  <img src="assets/brand/corestack_logo.svg" alt="CoRE Stack Logo" width="110" />
</p>

<p align="center">
  <a href="https://plugins.qgis.org/plugins/corestack_qgis"><strong>QGIS Plugins Portal (Pending Approval)</strong></a> ·
  <a href="https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip"><strong>Download v0.4.2 ZIP</strong></a> ·
  <a href="docs/tutorial/TUTORIAL.md"><strong>Illustrated Tutorial</strong></a> ·
  <a href="docs/samples/masalia_watershed_dpr_report.html"><strong>Sample DPR Report</strong></a> ·
  <a href="docs/samples/masalia_gram_sabha_watershed_plan_a4.pdf"><strong>Sample A4 Print Map (PDF)</strong></a>
</p>

**CoRE Stack Explorer (`v0.4.2`)** is a zero-dependency PyQGIS plugin for **[CoRE Stack](https://core-stack.org/)** — built for NGOs, watershed planners, Gram Sabhas, researchers, and GIS practitioners to **discover, click-to-inspect, animate, interpret, and plan** with CoRE Stack's open socio-ecological time-series layers and Natural Resource Management (NRM) methodologies directly inside **QGIS 3.28+ (Qt5) and QGIS 4.x (Qt6)**.

No local backend server, no cloned CoRE Stack repository, and no external `pip` packages are required — public STAC catalogs, official `.qml` styles, and schemas are fetched transparently under the hood (with live STAC API auto-discovery across **720+ blocks in 25+ states** and automatic mirror failover).

---

## Watch a Tehsil Breathe Across Water, Aquifers, Ponds, Rivers & Crop Cycles

Every animation below was captured live inside **Windows QGIS 4.2.3** for **Masalia Block, Dumka District, Jharkhand** (65–67 micro-watersheds, 1,311 village ponds, 8–9 years of CoRE Stack open STAC data). Each time series is presented **separately and unobstructed** so you can watch water arrive, run off, nourish crops, recharge or drain groundwater, fill village ponds, flow down rivers & canals, and reshape cropping across the tehsil.

---

### Act 1 — Complete Fortnightly Water Balance (`P = RunOff + ET + ΔG → G`)

See how unevenly water moves through **one single tehsil** across 26 consecutive fortnights (`2025–2026`, out of `234` fortnights available from `2017–2026`):

#### 1. Water Arriving — 14-Day Rainfall (`Precipitation`, mm)
Watch monsoon storm cells sweep unevenly across Masalia's 65 micro-watersheds — from `0 mm` dry spells up to `189.2 mm` localized monsoon bursts:

![Clean 14-Day Rainfall Animation across 65 Micro-Watersheds in Masalia](docs/tutorial/media/anim_01_rainfall_precipitation_cycle.gif)

*(Full-HD MP4: [`anim_01_rainfall_precipitation_cycle.mp4`](docs/tutorial/media/anim_01_rainfall_precipitation_cycle.mp4) · High-res plate: [`s01_rainfall_precipitation_peak.png`](docs/tutorial/media/s01_rainfall_precipitation_peak.png))*

#### 2. Water Flowing Off — 14-Day Surface Runoff (`RunOff`, mm)
See stark within-tehsil spatial contrast during the exact same storm: up to `140.0 mm` runoff surging off steep/impervious micro-watersheds while flatter recharge catchments shed `< 15 mm` — instantly revealing where check dams and runoff-harvesting structures matter most:

![Clean 14-Day Surface Runoff Spatial Hotspots Animation in Masalia](docs/tutorial/media/anim_02_surface_runoff_pulse.gif)

*(Full-HD MP4: [`anim_02_surface_runoff_pulse.mp4`](docs/tutorial/media/anim_02_surface_runoff_pulse.mp4) · High-res plate: [`s02_surface_runoff_peak.png`](docs/tutorial/media/s02_surface_runoff_peak.png))*

#### 3. Water Used by Crops & Landscape — 14-Day Evapotranspiration (`ET`, mm)
Watch living crops and vegetation actively transpire water — climbing to `85+ mm/fortnight` across dense Kharif/Rabi corridors and falling `< 5 mm` in parched summer while irrigated canal pockets stay green:

![Clean 14-Day Evapotranspiration Crop & Landscape Water Use Animation](docs/tutorial/media/anim_03_evapotranspiration_crop_water_use.gif)

*(Full-HD MP4: [`anim_03_evapotranspiration_crop_water_use.mp4`](docs/tutorial/media/anim_03_evapotranspiration_crop_water_use.mp4) · High-res plate: [`s03_evapotranspiration_peak.png`](docs/tutorial/media/s03_evapotranspiration_peak.png))*

#### 4. What Remains — Groundwater Recharge (`+`) vs Dry-Season Pumping Draft (`-`) (`DeltaG`, mm)
Watch aquifers fill bright emerald (`+59 mm` tehsil mean, up to `+77 mm`) during monsoon rains, then flip warm orange & crimson (`-37 mm`) during Rabi and Zaid extraction:

![Clean 14-Day Groundwater Recharge vs Pumping Draft (DeltaG) Animation](docs/tutorial/media/anim_04_groundwater_recharge_vs_draft_deltag.gif)

*(Full-HD MP4: [`anim_04_groundwater_recharge_vs_draft_deltag.mp4`](docs/tutorial/media/anim_04_groundwater_recharge_vs_draft_deltag.mp4) · High-res plate: [`s04_groundwater_deltag_contrast.png`](docs/tutorial/media/s04_groundwater_deltag_contrast.png))*

#### 5. Aquifer Reserves Over the Year — Cumulative Groundwater Storage (`G`, mm)
Track net underground water reserves filling past `+275–333.5 mm` across healthy western micro-watersheds while exposing chronic deficit zones (`< 0 mm`, down to `-694 mm`) along the eastern fringe — right inside the same tehsil:

![Clean 14-Day Cumulative Groundwater Storage (G) Animation](docs/tutorial/media/anim_05_groundwater_storage_cycle.gif)

*(Full-HD MP4: [`anim_05_groundwater_storage_cycle.mp4`](docs/tutorial/media/anim_05_groundwater_storage_cycle.mp4) · High-res plate: [`s05_groundwater_storage_peak.png`](docs/tutorial/media/s05_groundwater_storage_peak.png) · Monsoon-coupled stream speed overlay: [`clip_05_fortnightly_water_balance_monsoon_pulse.gif`](docs/tutorial/media/clip_05_fortnightly_water_balance_monsoon_pulse.gif))*

---

### Act 2 — Village Surface Waterbodies Breathing Across Seasons (Zero Clutter)

#### 6. 1,311 Village Ponds & Reservoirs (`Kharif → Rabi → Zaid`, 4 Consecutive Years)
Zoomed cleanly into Masalia's village pond cluster with **zero overlapping drainage lines**: watch individual tanks brim **deep navy** during Kharif monsoon (`317` brimming / `645` wet), recede through Rabi winter, and dry to **golden-amber beds** in Zaid summer — immediately spotlighting priority pond rejuvenation targets:

![Clean Seasonal Surface Waterbodies Fill & Dry Animation (Kharif to Rabi to Zaid)](docs/tutorial/media/anim_06_waterbodies_kharif_rabi_zaid_clean.gif)

*(Full-HD MP4: [`anim_06_waterbodies_kharif_rabi_zaid_clean.mp4`](docs/tutorial/media/anim_06_waterbodies_kharif_rabi_zaid_clean.mp4) · High-res plate: [`s06_waterbodies_kharif_vs_zaid.png`](docs/tutorial/media/s06_waterbodies_kharif_vs_zaid.png))*

---

### Act 3 — Live Flowing Hydrology: Rivers, Mayurakshi Canal, Streams & MWS In/Out

#### 7. Downhill Rivers, Mayurakshi Canal & Order 3–7 Strahler Trunk Streams
Clean arterial hydrology network with zero polygon clutter underneath: automatic 30 m DEM downhill orientation drives native C++ moving arrowheads and water pulses across **Rivers** (`54` segments, royal blue), the **Mayurakshi Left Bank Irrigation Canal** (vivid violet), and **Strahler Order 3–7 Trunk Streams** (`1,303` segments):

![Clean Animated Downhill Rivers, Mayurakshi Canal & Strahler Trunk Streams](docs/tutorial/media/anim_07_rivers_canals_streams_flow_clean.gif)

*(Full-HD MP4: [`anim_07_rivers_canals_streams_flow_clean.mp4`](docs/tutorial/media/anim_07_rivers_canals_streams_flow_clean.mp4) · High-res plate: [`s07_rivers_canals_streams_clean.png`](docs/tutorial/media/s07_rivers_canals_streams_clean.png))*

#### 8. Click Any Micro-Watershed (`12_347489`) — Exact Water Entry & Exit Gates (`MWS In/Out`)
Click any micro-watershed on the map to answer three essential watershed planning questions: **how water enters** (cyan entry gates fed by `23` upstream MWS covering `19,378 ha`, or *Headwater Ridge* 100%-local-rainfall classification), **what flows inside it** (internal streams, rivers, and violet Mayurakshi Canal), and **where water exits** (red downstream pour points):

![Clean Click-Any-MWS (12_347489) Inflow & Outflow Close-Up Animation](docs/tutorial/media/anim_08_mws_inflow_outflow_closeup.gif)

*(Full-HD MP4: [`anim_08_mws_inflow_outflow_closeup.mp4`](docs/tutorial/media/anim_08_mws_inflow_outflow_closeup.mp4) · High-res plate: [`s08_mws_inflow_outflow_closeup.png`](docs/tutorial/media/s08_mws_inflow_outflow_closeup.png) · Combined 30 m CLART overlay: [`clip_04_live_streams_rivers_canals_mws_inout.gif`](docs/tutorial/media/clip_04_live_streams_rivers_canals_mws_inout.gif))*

#### 9. Regional D8 DEM Terrain Runoff Simulator & Drop-a-Raindrop Overland-to-River Tracer
Run $O(N \log N)$ D8 surface runoff simulation on any DEM (`216` hillslope arrows, `480` collector nalas, `165` major valley corridors, and `60` natural ponding sinks over `82–425 m` relief), then drop a raindrop anywhere to trace **`23.47 km`** of overland hillslope -> Strahler stream -> river outlet with an inline **Longitudinal Elevation Profile PNG chart**:

![D8 DEM Terrain Runoff Corridors, Ponding Sinks & Drop-a-Raindrop Tracer](docs/tutorial/media/clip_07_raindrop_and_dem_terrain_flow.gif)

*(Full-HD MP4: [`clip_07_raindrop_and_dem_terrain_flow.mp4`](docs/tutorial/media/clip_07_raindrop_and_dem_terrain_flow.mp4) · High-res plates: [`15_dem_terrain_flow_corridors_and_sinks.png`](docs/tutorial/media/15_dem_terrain_flow_corridors_and_sinks.png) & [`10_water_flow_arrows_and_raindrop_trace.png`](docs/tutorial/media/10_water_flow_arrows_and_raindrop_trace.png))*

---

### Act 4 — 8 to 9 Years of Crop Cycles & Spatial-Temporal Variation Across All 65 MWS

#### 10. 8-Year 10 m IndiaSAT Seasonal Crop Cycles (`2017–18 → 2024–25`)
Stepped year-by-year via QGIS's native **Temporal Controller** at full 10 m resolution: watch **Single-Kharif rainfed cropping (bright lime)**, **Double-Cropped corridors (coral/salmon)**, **Trees & Forests (deep green)**, and **Kharif / Rabi / Perennial Water (blues)** shift across 8 consecutive agricultural years inside Masalia's 65 micro-watersheds:

![Clean 8-Year 10m IndiaSAT Seasonal Crop Cycles Animation (2017–18 to 2024–25)](docs/tutorial/media/anim_09_crop_cycles_lulc_8year_2017_2024.gif)

*(Full-HD MP4: [`anim_09_crop_cycles_lulc_8year_2017_2024.mp4`](docs/tutorial/media/anim_09_crop_cycles_lulc_8year_2017_2024.mp4) · High-res plate: [`s09_crop_cycles_lulc_2024.png`](docs/tutorial/media/s09_crop_cycles_lulc_2024.png))*

#### 11. 9-Year Micro-Watershed Cropping Intensity Evolution (`2017 → 2025`)
Watch all 65 micro-watersheds shift across nine agricultural years (`2017–18` to `2025–26`) — comparing amber **Single-Kharif rainfed pockets (`CI 0.50–1.08`)** against deep emerald **Intensive Multi-Cropped corridors (`CI 1.45–1.82`)** within one tehsil:

![Clean 9-Year Micro-Watershed Cropping Intensity Evolution Animation (2017 to 2025)](docs/tutorial/media/anim_10_cropping_intensity_9year_2017_2025.gif)

*(Full-HD MP4: [`anim_10_cropping_intensity_9year_2017_2025.mp4`](docs/tutorial/media/anim_10_cropping_intensity_9year_2017_2025.mp4) · High-res plate: [`s10_cropping_intensity_2025.png`](docs/tutorial/media/s10_cropping_intensity_2025.png))*

---

### Act 5 — Interactive Inspector, 5-Model NRM Planning Suite & Gram Sabha Print Maps

#### 12. Live `CoRE Stack Inspector` — Instant Pixel Meaning, Polygon Highlight & JSON Water-Budget Charts
Click anywhere on the map to highlight the exact polygon, decode 30 m CLART recharge classes & NRM structure recommendations, plot `2017 → 2024` multi-year LULC pixel trajectories, and turn serialized-JSON water budgets (`Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`, `WellDepth`) into visual charts:

![Live CoRE Stack Inspector Walkthrough across Micro-Watersheds](docs/tutorial/media/clip_01_inspector_walkthrough.gif)

*(Full-HD MP4: [`clip_01_inspector_walkthrough.mp4`](docs/tutorial/media/clip_01_inspector_walkthrough.mp4) · High-res plate: [`03_inspector_raster_and_polygon.png`](docs/tutorial/media/03_inspector_raster_and_polygon.png))*

#### 13. Complete NRM Multi-Intervention Site Suitability Suite, Custom Rules & STACD Lineage
Cycle across all **4 built-in NRM presets** (*Check Dams / Nala Bunds*, *Percolation Tanks*, *Farm Ponds*, *Contour Trenches & Agroforestry*) plus **Custom Multi-Layer Raster Rules** (`CLART [1,2] × Slope [0–4%]`), multi-year Temporal LULC, and interactive **STACD Pipeline Lineage**:

![NRM Multi-Intervention Suitability Suite, Custom Rules, Temporal LULC & STACD Lineage](docs/tutorial/media/clip_08_nrm_planning_suite_and_temporal_lulc.gif)

*(Full-HD MP4: [`clip_08_nrm_planning_suite_and_temporal_lulc.mp4`](docs/tutorial/media/clip_08_nrm_planning_suite_and_temporal_lulc.mp4) · High-res plate: [`16_nrm_multi_intervention_planning_comparison.png`](docs/tutorial/media/16_nrm_multi_intervention_planning_comparison.png))*

#### 14. End-to-End Watershed Diagnostics → Ridge-to-Valley → 1-Click Choropleth → Gram Sabha A4 Print Map
Score all 67 micro-watersheds across groundwater stress, drought, rainfed cropping risk, and seasonal waterbodies; trace upstream ridge catchments & downstream cascades; re-color any vector indicator with histograms; and export a publication-ready A4 Print Map Layout with the vectorized CoRE Stack logo:

![End-to-End Watershed Diagnostics, Ridge-to-Valley, Indicator Choropleth & Print Map](docs/tutorial/media/clip_02_watershed_analytics_to_print_map.gif)

*(Full-HD MP4: [`clip_02_watershed_analytics_to_print_map.mp4`](docs/tutorial/media/clip_02_watershed_analytics_to_print_map.mp4) · Combined Hydrology Reel: [`clip_03_animated_water_flow_wb_and_waterbodies.gif`](docs/tutorial/media/clip_03_animated_water_flow_wb_and_waterbodies.gif) · A4 Print Layout PNG: [`08_print_layout_watershed_map.png`](docs/tutorial/media/08_print_layout_watershed_map.png))*

---

## Real Exported Watershed Planning Sample Deliverables (Masalia Block, Dumka, Jharkhand)

Every planning output below was generated directly by **CoRE Stack Explorer (`v0.4.2`)** in QGIS 4.2.3 — click any file to inspect real practitioner outputs:

| Sample Deliverable | File in Repo | What It Demonstrates |
| :--- | :--- | :--- |
| **Standalone Gram Sabha / DPR Landscape Planning Report (HTML)** | [`docs/samples/masalia_watershed_dpr_report.html`](docs/samples/masalia_watershed_dpr_report.html) | Complete shareable DPR report combining 67-MWS Stress KPIs, 5-model NRM Suitability hectare table, MWS `12_347489` Inflow/Outflow budget, Village AOI CLART/LULC breakdown, Well-Depth Histogram & Leaderboard, and Inspector water-budget charts |
| **67-MWS Stress & Opportunity Prioritization Table (CSV)** | [`docs/samples/masalia_mws_stress_and_opportunity_scores.csv`](docs/samples/masalia_mws_stress_and_opportunity_scores.csv) | Spreadsheet-ready prioritization across all 67 micro-watersheds (`priority_tier`, `gw_stress`, `drought_stress`, `wb_rejuv_candidates`, `net_well_depth_m`, `cropping_intensity`, and `primary_nrm_focus`) |
| **5-Model NRM Site Suitability Hectare Summary (CSV)** | [`docs/samples/masalia_nrm_suitability_summary.csv`](docs/samples/masalia_nrm_suitability_summary.csv) | Exact Masalia candidate hectares across **Check Dams** (`18,093 ha` high / `29,421 ha` mod), **Percolation Tanks** (`4,323 ha` / `10,247 ha`), **Farm Ponds** (`1,521 ha` / `16,492 ha`), **Contour Trenches** (`40 ha` / `2,482 ha`), and **Custom CLART 1–2 × Slope 0–4%** (`11,448 ha`) |
| **Gram-Sabha-Ready A4 Watershed Plan Map (PDF)** | [`docs/samples/masalia_gram_sabha_watershed_plan_a4.pdf`](docs/samples/masalia_gram_sabha_watershed_plan_a4.pdf) | Print-ready A4 Landscape PDF composed in QGIS Layout Manager with vectorized CoRE Stack SVG emblem, filtered legend, WGS84 geodesic metric scale bar, block KPI box, and Gram Sabha governance footer |

---

## Quick Download & Installation

### Official QGIS Plugins Portal (Submitted — Pending Moderator Approval)
- **Portal Listing:** [`https://plugins.qgis.org/plugins/corestack_qgis`](https://plugins.qgis.org/plugins/corestack_qgis) *(uploaded & pending initial QGIS portal moderator approval — passes all portal checks with 0 Bandit security issues, 0 Flake8 warnings, and 0 Qt6 findings; once approved, installable directly from QGIS's default Plugin Manager with zero repository setup).*

### Option 1 — Auto-Updating Custom QGIS Plugin Repository (Live Now, Recommended While Pending Approval)
1. Open QGIS → **Plugins → Manage and Install Plugins… → Settings**.
2. Click **Add…** under **Plugin Repositories**:
   - **Name:** `CoRE Stack Official Repository`
   - **URL:** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
3. Search for **CoRE Stack Explorer** in the **All** tab and click **Install Plugin**.

### Option 2 — Direct 1-Click ZIP Download (Live Now)
- **Latest Release ZIP:** [`qgis-corestack-0.4.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip)
- In QGIS: **Plugins → Manage and Install Plugins… → Install from ZIP** → select `qgis-corestack-0.4.2.zip` → **Install Plugin**.

### Complete Guides, Video Storyboard & Brand Assets
- **Complete Illustrated Practitioner Tutorial (10 clean single-focus time-series/hydrology GIF/MP4 animations + 8 workflow clips + 26 high-res plates):** [docs/tutorial/TUTORIAL.md](docs/tutorial/TUTORIAL.md) (and standalone [docs/tutorial/TUTORIAL.html](docs/tutorial/TUTORIAL.html))
- **YouTube Narration Script & Storyboard:** [docs/tutorial/YOUTUBE_SCRIPT_AND_STORYBOARD.md](docs/tutorial/YOUTUBE_SCRIPT_AND_STORYBOARD.md)
- **Publishing & Portal Compliance Guide (`plugins.qgis.org`):** [PUBLISHING.md](PUBLISHING.md)
- **Reusable Vectorized Brand Assets (for all CoRE Stack platforms):** [`assets/brand/corestack_logo.svg`](assets/brand/corestack_logo.svg) & [`assets/brand/corestack_logo_badge.svg`](assets/brand/corestack_logo_badge.svg)

---

## 6 Guided NRM Methodology Bundles (1-Click Auto-Styled & Z-Ordered)

Select any planning goal in the **Layers** tab to preview a pre-flight download manifest (`[✓ On Map]`, `[● Cached]`, `[↓ Will Download]`) and load all layers stacked cleanly from base rasters → polygons → outlines → hydrology lines → asset points:

| Guided Methodology Bundle | Planning Goal | Key Auto-Styled Layers Included |
| :--- | :--- | :--- |
| **1. Know Your Landscape (KYL) Watershed Diagnostic** | Baseline hydrological, land-use, cropping & socio-economic overview | 10 m IndiaSAT LULC, Annual Well Depth / Water Balance, 14-Day Water Balance, Cropping Intensity, Surface Waterbodies, Village Boundaries, Mission Antyodaya, Drainage Lines |
| **2. Water Structure & Recharge Planning (CLART)** | Siting recharge structures, check dams, percolation tanks & SWC | 30 m CLART (Classes 1–5), Slope %, Natural Depressions, Stream Order, Aquifers, SOGE, Waterbody Zone of Influence (ZOI), Surface Waterbodies, Drainage Lines, NREGA Works |
| **3. Agricultural Drought & Cropping Vulnerability** | GoI Drought Manual vulnerability & cropping degradation tracking | Cropping Area Reduction & Intensity Change rasters, Drought Frequency & Causality, Cropping Intensity, Well Depth Change, Village Boundaries |
| **4. Tree Health, Forest Fringe & Landscape Restoration** | Prioritizing ecological restoration & plantation suitability | WRI Restoration Opportunities, Plantation Site Suitability, 25 m Canopy Cover Density (CCD) & Height (CH), Tree Gain/Loss, Forest Fringe, Tree-in-Grassland, Forest Fire |
| **5. Soil Health & Agro-Ecology Assessment** | Regenerative agriculture & soil-nutrient intervention targeting | 30 m Soil Organic Carbon (OC) & NPK rasters, Terrain Classification, Soil Type, LULC on Plains vs Slopes, Agroecological Service Organizations |
| **6. Socio-Environmental & SHRUG v2.2 Multilevel Overlay** | Equitable targeting with welfare, air, wealth, lights & economic data | Mission Antyodaya, Facilities Proximity, Livestock Census, Village Boundaries + published SHRUG v2.2 STAC layers (PM2.5, RWI, VIIRS Nightlights, MODIS VCF, SECC Consumption, Economic Census) |

---

## Key Capabilities (`v0.4.2`)

### 1. Zero Duplicate Layers, Transparent Downloads & Scrollable Ergonomics
- **Zero Duplicate Layers & Zero Redundant Downloads:** Live `[✓ On Map]` and `[● Cached]` badges prevent re-downloading cached layers or adding duplicate copies to your QGIS Layer Tree (with an explicit **Force reload** toggle when needed).
- **Pre-Flight Bundle Download Manifests & Live Ledger:** Preview exact reused/cached/to-download layers before clicking **Load Bundle**, monitor progress with a determinate bar, inspect the footer **Downloads (N)** pill, and jump straight to **Open Cache Folder**.
- **Scrollable Ergonomics:** Full `QScrollArea` scrolling across all 4 tabs and draggable `QSplitter` dividers.

### 2. Auto-Updating Live STAC Discovery & Universal Future-Layer Support
- **Automatic Live Catalog Discovery:** Quietly syncs CoRE Stack's live STAC FastAPI (`https://api.stac.core-stack.org/`) alongside the Pan-India catalog (~2 s, **720+ blocks across 25+ states**) so newly published regions and layers appear automatically.
- **Future Layers Work Automatically:** Any unseen future raster with STAC `classification:classes` metadata and any unseen future vector layer (including auto-detected yearly/date time-series columns) automatically work in **CoRE Stack Inspector**, **Interactive Indicator Explorer**, **1-Click Choropleth**, **AOI Breakdown**, and **Custom Multi-Layer Suitability**.

### 3. **CoRE Stack Inspector** (Dedicated Map Tool & Toolbar Button)
Click anywhere on the QGIS map canvas to inspect **exact pixel meaning & highlighted polygon properties**:
- **Rasters:** Decodes CLART recharge/runoff classes (1–5), LULC classes (1–12), Terrain (1–11), Slope %, Stream Order, Drainage Distance, Soil Health, Tree Restoration, DEM, and any future STAC raster — plus 3×3 continuous neighborhood stats and **automatic multi-year pixel trajectories** (`2017 → 2024`).
- **Vectors:** Highlights the exact clicked polygon/feature directly on the canvas with 1-click **Select**, **Zoom**, **Raindrop Flow**, and **MWS In/Out**; automatically decodes CoRE Stack's serialized JSON water-balance columns (`Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`, `WellDepth`) into annual hydrological tables and crisp embedded PNG charts, alongside Drought, Cropping Intensity, Waterbodies, Aquifers/SOGE, Mission Antyodaya, Village ADI, Drainage, and NREGA decoders.

### 4. **Analyze & Plan** — Full QGIS Desktop + CoRE Stack Analytics
- **Active Block Sync to Map View** & **Watershed Stress & Opportunity Diagnostic** (`1,000×` bbox-indexed speedup, 1-click **High/Crit**, **GW Stress**, **Drought**, and **Ponds** canvas selectors).
- **Live Animated Water Flow, MWS Inflow/Outflow & Hydrological Time-Series Animator (`v0.4.0–v0.4.2`):** Crash-proof native C++ `QgsMarkerLineSymbolLayer` animated droplets & arrowheads across promoted Strahler `Drainage Lines`, downhill-oriented `Rivers` & `Irrigation Canals`, **Click-any-MWS Inflow/Outflow**, **14-Day Fortnightly Water Balance** (`Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`), **Surface Waterbodies Kharif–Rabi–Zaid Fill & Dry Cycle**, **Drop-a-Raindrop Flow Tracer** with Longitudinal Elevation Profile PNG, and $O(N \log N)$ **Regional D8 DEM Terrain Flow Simulator**.
- **Interactive Indicator Explorer & 1-Click Choropleth**, **Custom Village / AOI Hectare & `%` Breakdown**, **4 Built-In NRM Suitability Presets + Custom Multi-Layer Raster Rules**, **STACD Pipeline DAG Lineage**, **Native QGIS Temporal Controller (`2017–2026`)**, **Gram Sabha A4 Print Map Layout Composer**, and **Standalone HTML + CSV DPR Report Export**.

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
9. `corestack:enrich_location_codes` — Enrich Vector Layer with Location Codes (OLC / Plus Codes, India Post DIGIPIN & `CS-*`)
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
