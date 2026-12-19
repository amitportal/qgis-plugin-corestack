# CoRE Stack Explorer for QGIS — Complete Practitioner Tutorial & Time-Series Animation Showcase

<p align="center">
  <img src="../../assets/brand/corestack_logo.svg" alt="CoRE Stack Logo" width="96" />
</p>

**CoRE Stack Explorer (`v0.4.2`)** brings India's open socio-ecological, hydrological, and watershed planning datasets from [CoRE Stack](https://core-stack.org/) directly into **QGIS 3.28+ (Qt5) and QGIS 4.x (Qt6)** — with zero local backend required, official CoRE Stack `.qml` styling, zero duplicate layers or redundant downloads, an interactive **CoRE Stack Inspector**, **10 dedicated single-focus time-series & hydrology animations** plus **8 end-to-end planning walkthrough clips**, built-in watershed diagnostics, real Gram Sabha DPR/PDF/CSV outputs, and automatic support for newly published STAC layers.

All **26 Full-HD screenshots & clean time-series plates**, **18 animated GIF / Full-HD `1920×1080` MP4 clips** (10 unobstructed single-focus time-series/hydrology animations + 8 workflow clips), and **4 exported planning sample deliverables** below were generated live on **QGIS 4.2.3 (Windows)** using real open datasets for **Masalia Block, Dumka District, Jharkhand**.

---

## Quick Links

- **Official QGIS Plugins Portal (Pending Moderator Approval):** [`https://plugins.qgis.org/plugins/corestack_qgis`](https://plugins.qgis.org/plugins/corestack_qgis)
- **Direct Plugin Download (`.zip` — Live Now):** [`qgis-corestack-0.4.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip)
- **Auto-Updating QGIS Plugin Repository URL (Live Now):** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
- **Source Repository & Issue Tracker:** [amitportal/qgis-plugin-corestack](https://github.com/amitportal/qgis-plugin-corestack)
- **Real Exported Masalia Planning Samples:** [HTML DPR Report](../samples/masalia_watershed_dpr_report.html) · [67-MWS Stress CSV](../samples/masalia_mws_stress_and_opportunity_scores.csv) · [5-Model NRM Suitability CSV](../samples/masalia_nrm_suitability_summary.csv) · [A4 Print Map PDF](../samples/masalia_gram_sabha_watershed_plan_a4.pdf)
- **License:** GNU AGPL-3.0-or-later (Author: Amit Kumar, `k.a.m.i.t@protonmail.com`) · Datasets: CC-BY-4.0 / CC-BY-SA-4.0

---

## 1. Installing CoRE Stack Explorer in QGIS (3 Easy Options)

> **Official QGIS Plugins Portal:** **CoRE Stack Explorer** has been submitted to [`https://plugins.qgis.org/plugins/corestack_qgis`](https://plugins.qgis.org/plugins/corestack_qgis) (**pending initial moderator approval**). Once approved, you will be able to search for **CoRE Stack Explorer** directly in QGIS's built-in Plugin Manager with zero extra setup. In the meantime, use either live option below:

### Option A — Auto-Updating Custom Plugin Repository (Live Now, Recommended)
1. Open QGIS (`3.28+` or `4.x`) and go to **Plugins → Manage and Install Plugins… → Settings**.
2. Under **Plugin Repositories**, click **Add…**:
   - **Name:** `CoRE Stack Official Repository`
   - **URL:** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
3. Switch to the **All** tab, search for **CoRE Stack Explorer**, and click **Install Plugin**. Future releases will appear automatically inside QGIS Plugin Manager.

### Option B — Direct 1-Click ZIP Install (Live Now)
1. Download [`qgis-corestack-0.4.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip).
2. In QGIS, open **Plugins → Manage and Install Plugins… → Install from ZIP**, choose the downloaded file, and click **Install Plugin**.

Once installed, two icons appear on your QGIS toolbar:
- **CoRE Stack Explorer** (opens the 4-tab scrollable dock panel).
- **CoRE Stack Inspector** (activates instant pixel & polygon inspection on click).

---

## 2. Discovering Landscapes, 6 Guided NRM Bundles & Transparent Download Manifests

Open the **Layers** tab in the CoRE Stack Explorer dock:

- **Auto-Updating Live Catalog:** On startup, the plugin quietly queries CoRE Stack's live STAC API (`https://api.stac.core-stack.org/`) alongside the Pan-India catalog (~2 s, **720+ blocks across 25+ states**) so newly published blocks and thematic layers appear automatically — no plugin update required.
- **Jump Anywhere Instantly:** Use the top search bar (supports English, 9 Indic scripts, block/district/state names, coordinates, or DIGIPINs), pick **State → District → Block/Tehsil**, or click **Sync to Map View** to snap directly to the block under your current QGIS canvas center.
- **Zero Duplicate Layers & Zero Redundant Downloads:** Every layer row displays `[✓ On Map]` if it is already loaded in QGIS or `[● Cached 1.2 MB]` if it is stored locally on disk. Re-loading a layer or bundle reuses the existing layer cleanly instead of downloading a second copy.
- **Pre-Flight Bundle Download Manifest:** Before clicking **Load Bundle**, select any of the **6 Guided Methodology Bundles** (*Know Your Landscape (KYL)*, *CLART Water Structure & Recharge Planning*, *Agricultural Drought & Cropping Vulnerability*, *Tree Health & Landscape Restoration*, *Soil Health & Agro-Ecology*, or *Socio-Environmental & SHRUG v2.2 Overlay*) to see the exact list of layers that will be reused (`✓ On Map`), read from local cache (`● Cached`), or fetched (`↓ Will Download`).

![Step 1 — CoRE Stack Explorer Overview, Badges & Pre-Flight Bundle Download Manifest](media/01_explorer_overview.png)

Every loaded raster and vector automatically receives CoRE Stack's official `.qml` symbology (30 m CLART groundwater recharge classes, 10 m IndiaSAT seasonal Land Use Land Cover, Drainage Lines by Strahler order, Micro-Watershed boundaries, etc.), organized cleanly inside your QGIS Layer Tree:

![Step 2 — Auto-Styled Official CoRE Stack Watershed Layers](media/02_styled_watershed_layers.png)

---

## 3. CoRE Stack Inspector — Instant Pixel, Polygon & Hydrological Meaning

Click the **CoRE Stack Inspector** toolbar button (or **Activate CoRE Stack Inspector** in the **Inspector** tab), then click any location on your QGIS map canvas:

- **Actual Polygon Highlight:** Clicking a vector layer highlights the exact clicked polygon or feature directly on the canvas (with 1-click **Select**, **Zoom**, **Raindrop Flow**, and **MWS In/Out** buttons).
- **Raster Ecological Meaning + 3×3 Context + Multi-Year Trajectory:** Reads the exact pixel value across all loaded rasters (CLART recharge class & recommended NRM structures, LULC cropping pattern, Slope %, Terrain, Soil, Restoration — plus any newly added future STAC raster via its live STAC `classification:classes` metadata!), computes a 3×3 neighborhood summary for continuous rasters, and plots multi-year pixel shifts (e.g., `2017 → 2024` LULC).
- **Decoded JSON Water Budgets & Charts:** CoRE Stack's annual and fortnightly water-balance vectors store hydrological components as serialized JSON strings; the Inspector automatically decodes `Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`, and `WellDepth` into readable tables and crisp embedded PNG bar/sparkline charts (with zero raw JSON clutter).

![Step 3 — Live CoRE Stack Inspector Decoding CLART, LULC Trajectory & Water Balance](media/03_inspector_raster_and_polygon.png)

### Live Inspector Walkthrough

![Live CoRE Stack Inspector Walkthrough](media/clip_01_inspector_walkthrough.gif)

*(Full HD `1920×1080` MP4: [`media/clip_01_inspector_walkthrough.mp4`](media/clip_01_inspector_walkthrough.mp4))*

---

## 4. Watching CoRE Stack Time-Series & Hydrology Unfold (10 Clean, Separate Animations)

> **Pro Tip for Clear Storytelling in QGIS:** When studying dynamic CoRE Stack time-series layers — water balance, village waterbodies, rivers/canals, or 8–9 year crop cycles — toggle off unrelated base rasters or drainage overlays so each single indicator's **within-tehsil spatial contrast and seasonal rhythm** stands out crystal-clear! Below are all **10 unobstructed single-focus animations** captured live in QGIS 4.2.3 for Masalia Block.

### 4.1 Complete 5-Component Fortnightly Water Balance (`P = RunOff + ET + ΔG → G`)

In Card 2 (**Live Water Flow, MWS In/Out & Time-Series Animator**), choose any metric from `water_balance_fortnightly_vector` (`234` fortnightly dates from `2017–2026`) and click **Load Cycle** + **▶ Play** to watch water move through all 65 micro-watersheds:

#### 1) Water Arriving — 14-Day Rainfall (`Precipitation`, mm)
Monsoon storms arrive unevenly across Masalia (`0 mm` dry spells → `189.2 mm` localized monsoon bursts):

![Clean 14-Day Rainfall (Precipitation) Animation](media/anim_01_rainfall_precipitation_cycle.gif)

*(Full-HD MP4: [`media/anim_01_rainfall_precipitation_cycle.mp4`](media/anim_01_rainfall_precipitation_cycle.mp4) · High-res plate: [`media/s01_rainfall_precipitation_peak.png`](media/s01_rainfall_precipitation_peak.png))*

#### 2) Water Flowing Off — 14-Day Surface Runoff (`RunOff`, mm)
Stark spatial contrast inside one tehsil: `10.3` to `140.0 mm` during peak monsoon, separating high-runoff hills from flat recharge zones:

![Clean 14-Day Surface Runoff (RunOff) Animation](media/anim_02_surface_runoff_pulse.gif)

*(Full-HD MP4: [`media/anim_02_surface_runoff_pulse.mp4`](media/anim_02_surface_runoff_pulse.mp4) · High-res plate: [`media/s02_surface_runoff_peak.png`](media/s02_surface_runoff_peak.png))*

#### 3) Water Used by Crops & Vegetation — 14-Day Evapotranspiration (`ET`, mm)
Active crop canopy & landscape water consumption climbing to `85+ mm/fortnight` in Kharif/Rabi corridors and falling `< 5 mm` in summer:

![Clean 14-Day Evapotranspiration (ET) Animation](media/anim_03_evapotranspiration_crop_water_use.gif)

*(Full-HD MP4: [`media/anim_03_evapotranspiration_crop_water_use.mp4`](media/anim_03_evapotranspiration_crop_water_use.mp4) · High-res plate: [`media/s03_evapotranspiration_peak.png`](media/s03_evapotranspiration_peak.png))*

#### 4) What Remains — Groundwater Recharge (`+`) vs Pumping Draft (`-`) (`DeltaG`, mm)
Aquifers filling bright emerald (`+59 mm` mean, up to `+77 mm`) in monsoon, then flipping crimson/amber (`-37 mm`) during Rabi & Zaid pumping:

![Clean 14-Day Groundwater Recharge vs Draft (DeltaG) Animation](media/anim_04_groundwater_recharge_vs_draft_deltag.gif)

*(Full-HD MP4: [`media/anim_04_groundwater_recharge_vs_draft_deltag.mp4`](media/anim_04_groundwater_recharge_vs_draft_deltag.mp4) · High-res plate: [`media/s04_groundwater_deltag_contrast.png`](media/s04_groundwater_deltag_contrast.png))*

#### 5) Aquifer Reserves — Cumulative Groundwater Storage (`G`, mm)
Track net underground storage surging to `+333.5 mm` in western MWS while exposing chronic deficit zones (`-694 mm`) along the eastern fringe:

![Clean 14-Day Cumulative Groundwater Storage (G) Animation](media/anim_05_groundwater_storage_cycle.gif)

*(Full-HD MP4: [`media/anim_05_groundwater_storage_cycle.mp4`](media/anim_05_groundwater_storage_cycle.mp4) · High-res plate: [`media/s05_groundwater_storage_peak.png`](media/s05_groundwater_storage_peak.png) · Monsoon-coupled flowing stream overlay: [`media/clip_05_fortnightly_water_balance_monsoon_pulse.gif`](media/clip_05_fortnightly_water_balance_monsoon_pulse.gif))*

---

### 4.2 Clean Surface Waterbodies Seasonal Cycle (`1,311` Village Ponds: `Kharif → Rabi → Zaid`)

Pick **Waterbodies Fill & Dry (Kharif → Rabi → Zaid)** with drainage lines hidden to watch **`1,311` village ponds & tanks** breathe clearly over subtle village boundaries — brimming **deep navy** in Kharif (`317` brimming, `645` wet), receding in Rabi winter, and parching to **golden-amber beds** in Zaid summer:

![Clean Seasonal Surface Waterbodies Fill & Dry Cycle (1,311 Village Ponds)](media/anim_06_waterbodies_kharif_rabi_zaid_clean.gif)

*(Full-HD MP4: [`media/anim_06_waterbodies_kharif_rabi_zaid_clean.mp4`](media/anim_06_waterbodies_kharif_rabi_zaid_clean.mp4) · High-res plate: [`media/s06_waterbodies_kharif_vs_zaid.png`](media/s06_waterbodies_kharif_vs_zaid.png))*

---

### 4.3 Clean Flowing Hydrology — Rivers, Mayurakshi Canal, Trunk Streams, MWS In/Out & D8 Terrain Flow

#### A. Clean Downhill Rivers, Mayurakshi Canal & Order 3–7 Strahler Trunk Streams
With polygon clutter turned off, watch automatic 30 m DEM downhill orientation animate royal-blue **Rivers** (`54` segments), the vivid violet **Mayurakshi Left Bank Irrigation Canal**, and sky-to-navy **Strahler Order 3–7 Trunk Streams** (`1,303` segments) smoothly via crash-proof native C++ `QgsMarkerLineSymbolLayer` rendering:

![Clean Animated Downhill Rivers, Mayurakshi Canal & Strahler Trunk Streams](media/anim_07_rivers_canals_streams_flow_clean.gif)

*(Full-HD MP4: [`media/anim_07_rivers_canals_streams_flow_clean.mp4`](media/anim_07_rivers_canals_streams_flow_clean.mp4) · High-res plate: [`media/s07_rivers_canals_streams_clean.png`](media/s07_rivers_canals_streams_clean.png))*

#### B. Click Any Micro-Watershed (`12_347489`) — Exact Inflow Entry & Outflow Exit Gates (`MWS In/Out`)
Zoomed close-up showing **how water enters** MWS `12_347489` (cyan inflow entry gates fed by `23` upstream MWS covering `19,378 ha`), **what flows inside** (internal streams, rivers & violet Mayurakshi Canal), and **where water exits** (red downstream pour points):

![Clean MWS 12_347489 Inflow & Outflow Close-Up Animation](media/anim_08_mws_inflow_outflow_closeup.gif)

*(Full-HD MP4: [`media/anim_08_mws_inflow_outflow_closeup.mp4`](media/anim_08_mws_inflow_outflow_closeup.mp4) · High-res plate: [`media/s08_mws_inflow_outflow_closeup.png`](media/s08_mws_inflow_outflow_closeup.png) · Combined 30 m CLART overlay: [`media/clip_04_live_streams_rivers_canals_mws_inout.gif`](media/clip_04_live_streams_rivers_canals_mws_inout.gif))*

#### C. Regional D8 DEM Terrain Flow Simulator & Drop-a-Raindrop Overland-to-River Tracer
- Click **Terrain Flow (DEM)** to run $O(N \log N)$ D8 surface runoff simulation on any DEM (`216` hillslope arrows, `480` collector nalas, `165` major valley corridors, and `60` natural ponding depression sinks over `82–425 m` Masalia relief).
- Click **Raindrop** to drop a raindrop anywhere (`24.215, 87.225`) and trace `23.47 km` of **Overland DEM Hillslope Runoff → Strahler Stream Channel → River Outlet** plus upstream tributaries and an inline **Longitudinal Elevation Profile PNG chart** (`123.3 m → 78.5 m`, Δ `44.8 m`).

![Regional D8 DEM Terrain Flow Simulator & Drop-a-Raindrop Overland-to-River Tracer](media/clip_07_raindrop_and_dem_terrain_flow.gif)

*(Full-HD MP4: [`media/clip_07_raindrop_and_dem_terrain_flow.mp4`](media/clip_07_raindrop_and_dem_terrain_flow.mp4) · High-res plates: [`media/15_dem_terrain_flow_corridors_and_sinks.png`](media/15_dem_terrain_flow_corridors_and_sinks.png), [`media/10_water_flow_arrows_and_raindrop_trace.png`](media/10_water_flow_arrows_and_raindrop_trace.png) & Ridge-to-Valley Catchments [`media/05_ridge_to_valley_network.png`](media/05_ridge_to_valley_network.png))*

---

### 4.4 8–9 Years of Crop Cycles & Spatial Variation Across All 65 Micro-Watersheds

#### A. 8-Year 10 m IndiaSAT Seasonal Crop Cycles (`2017–18 → 2024–25`, Native Temporal Controller)
Click **Configure Temporal Controller** to animate 8 consecutive agricultural years of 10 m IndiaSAT LULC — watching **Single-Kharif rainfed cropping (bright lime)**, **Double-Cropped corridors (coral/salmon)**, **Trees & Forests (deep green)**, and **Kharif / Rabi / Perennial Water (blues)** shift cleanly within Masalia's 65 MWS:

![Clean 8-Year 10m IndiaSAT Seasonal Crop Cycles Animation (2017–18 to 2024–25)](media/anim_09_crop_cycles_lulc_8year_2017_2024.gif)

*(Full-HD MP4: [`media/anim_09_crop_cycles_lulc_8year_2017_2024.mp4`](media/anim_09_crop_cycles_lulc_8year_2017_2024.mp4) · High-res plate: [`media/s09_crop_cycles_lulc_2024.png`](media/s09_crop_cycles_lulc_2024.png))*

#### B. 9-Year Micro-Watershed Cropping Intensity Evolution (`2017 → 2025`)
Track all 65 micro-watersheds across nine consecutive agricultural years (`2017–18` to `2025–26`) — comparing amber **Single-Kharif rainfed pockets (`CI 0.50–1.08`)** against deep emerald **Intensive Multi-Cropped corridors (`CI 1.45–1.82`)** right inside a single tehsil:

![Clean 9-Year Micro-Watershed Cropping Intensity Evolution Animation (2017 to 2025)](media/anim_10_cropping_intensity_9year_2017_2025.gif)

*(Full-HD MP4: [`media/anim_10_cropping_intensity_9year_2017_2025.mp4`](media/anim_10_cropping_intensity_9year_2017_2025.mp4) · High-res plate: [`media/s10_cropping_intensity_2025.png`](media/s10_cropping_intensity_2025.png))*

---

## 5. Full Watershed Planning Toolkit — Diagnostics, 5-Model NRM Suitability, Choropleths & Gram Sabha Print Maps

### 5.1 Watershed Stress & Opportunity Diagnostic
Click **Score All Micro-Watersheds** to evaluate every micro-watershed (`67` in Masalia) across groundwater well-depth trends, drought frequency, cropping intensity, SOGE aquifer status, and seasonal/dry waterbodies — with 1-click **High/Crit**, **GW Stress**, **Drought**, and **Ponds** canvas selectors.

![Step 4 — Watershed Stress & Opportunity Diagnostic](media/04_watershed_stress_diagnostic.png)

### 5.2 Multi-Intervention NRM Site Suitability Suite, Custom Rules, Village AOI Breakdown & STACD Lineage
Card 4 (**Custom Polygon / AOI Landscape Breakdown**) and Card 5 (**NRM & Custom Site Suitability Mapper**) power actionable village- and block-scale watershed planning:
- **Check Dam / Nala Bund Candidate Zones:** `18,093.1 ha` High Priority · `29,421.3 ha` Moderate Priority
- **Percolation Tank / Groundwater Recharge Sites:** `4,323.1 ha` High Priority · `10,247.4 ha` Moderate Priority
- **Farm Pond / Protective Irrigation Sites:** `1,521.1 ha` High Priority · `16,492.0 ha` Moderate Priority
- **Contour Trenches & Commons Restoration / Agroforestry:** `40.0 ha` High Priority · `2,481.8 ha` Moderate Priority
- **Custom Multi-Layer Raster Rule (`CLART [1,2] AND Slope [0–4%]`):** `11,448.3 ha` High Priority · `99,472.1 ha` Moderate Priority

![Multi-Intervention NRM Planning Suite, Custom Raster Rules, Temporal LULC & STACD Lineage](media/clip_08_nrm_planning_suite_and_temporal_lulc.gif)

*(Full-HD MP4: [`media/clip_08_nrm_planning_suite_and_temporal_lulc.mp4`](media/clip_08_nrm_planning_suite_and_temporal_lulc.mp4) · High-res plates: [`media/16_nrm_multi_intervention_planning_comparison.png`](media/16_nrm_multi_intervention_planning_comparison.png) & [`media/06_nrm_suitability_and_aoi_breakdown.png`](media/06_nrm_suitability_and_aoi_breakdown.png))*

### 5.3 Interactive Indicator Explorer & 1-Click Choropleth Switcher (Works on Any Layer!)
Every vector layer loaded in QGIS — including newly released CoRE Stack layers that did not exist when this plugin was published — works out of the box with distribution histograms, Min/Median/Mean/Max, Highest-5 / Lowest-5 leaderboards, 1-click 5-class quantile choropleths, and **Top 20%** / **Bottom 20%** canvas selectors:

![Step 7 — Interactive Indicator Explorer, Histogram & 1-Click Choropleth](media/07_indicator_explorer_choropleth.png)

### 5.4 Gram Sabha Print Map Layouts & Standalone HTML + CSV DPR Report Export
In Card 6 (**QGIS Animation, Print Map & DPR Report Export**), generate a clean A4 Landscape **QGIS Print Layout** (vectorized CoRE Stack emblem, filtered map legend, key watershed statistics summary box, WGS84 geodesic metric scale bar, and community-governance footer) or export a standalone **HTML + CSV Watershed DPR Report**:

![Step 8 — Publication- & Gram-Sabha-Ready A4 Print Map Layout](media/08_print_layout_watershed_map.png)

![End-to-End Watershed Diagnostics, Ridge-to-Valley, Suitability, Choropleth & Print Map](media/clip_02_watershed_analytics_to_print_map.gif)

*(Full-HD MP4: [`media/clip_02_watershed_analytics_to_print_map.mp4`](media/clip_02_watershed_analytics_to_print_map.mp4))*

---

## 6. Download & Inspect Real Masalia Watershed Planning Sample Deliverables

All four deliverables below were exported directly from **CoRE Stack Explorer (`v0.4.2`)** during this tutorial run:

- **Standalone DPR / Gram Sabha HTML Report (with embedded charts):** [`../samples/masalia_watershed_dpr_report.html`](../samples/masalia_watershed_dpr_report.html)
- **67-Micro-Watershed Stress & Opportunity Scores (CSV):** [`../samples/masalia_mws_stress_and_opportunity_scores.csv`](../samples/masalia_mws_stress_and_opportunity_scores.csv)
- **5-Model NRM Site Suitability Hectare Summary (CSV):** [`../samples/masalia_nrm_suitability_summary.csv`](../samples/masalia_nrm_suitability_summary.csv)
- **Publication-Ready A4 Landscape Watershed Plan (PDF):** [`../samples/masalia_gram_sabha_watershed_plan_a4.pdf`](../samples/masalia_gram_sabha_watershed_plan_a4.pdf)

---

## 7. Full Download Transparency, Local Cache Ledger & Automatic Future STAC Updates

Open the **Settings** tab (or click the **Downloads (N)** pill in the bottom-right footer at any time) to inspect live STAC discovery, readable local disk cache files, and the **Live Downloads, Cache & Layer Reuse Activity Ledger**:

![Step 9 — Live Downloads & Cache Activity Ledger and Auto-Updating STAC Discovery](media/09_downloads_and_cache_ledger.png)

As CoRE Stack publishes new datasets to `https://api.stac.core-stack.org/` and `https://catalog.stac.core-stack.org/`, new blocks, new `classification:classes` rasters, and new time-series vectors work automatically without waiting for a plugin update.

---

## 8. Attribution & Community Governance

- **Plugin Software:** GNU AGPL-3.0-or-later — Author: **Amit Kumar** (`k.a.m.i.t@protonmail.com`).
- **CoRE Stack Open Data:** Secondary datasets are licensed under CC-BY-4.0 / CC-BY-SA-4.0 via [core-stack.org](https://core-stack.org/).
- **Primary Community Data:** Primary village-level community datasets belong to respective Gram Sabhas; always respect informed community consent and local governance protocols.
