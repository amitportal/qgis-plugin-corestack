# CoRE Stack Explorer for QGIS — Complete Practitioner Tutorial & Animation Showcase

<p align="center">
  <img src="../../assets/brand/corestack_logo.svg" alt="CoRE Stack Logo" width="96" />
</p>

**CoRE Stack Explorer (`v0.4.2`)** brings India's open socio-ecological, hydrological, and watershed planning datasets from [CoRE Stack](https://core-stack.org/) directly into **QGIS 3.28+ (Qt5) and QGIS 4.x (Qt6)** — with zero local backend required, official CoRE Stack `.qml` styling, zero duplicate layers or redundant downloads, an interactive **CoRE Stack Inspector**, **8 live animated hydrology & NRM planning workflows**, built-in watershed diagnostics, real Gram Sabha DPR/PDF/CSV outputs, and automatic support for newly published STAC layers.

All **16 Full-HD screenshots**, **8 animated GIF / Full-HD 1080p MP4 walkthrough clips**, and **4 exported planning sample deliverables** below were generated live on **QGIS 4.2.3 (Windows)** using real open datasets for **Masalia Block, Dumka District, Jharkhand**.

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

### Animation 1 — Inspecting Multiple Micro-Watersheds Live

![Animation 1 — Live CoRE Stack Inspector Walkthrough](media/clip_01_inspector_walkthrough.gif)

*(Full HD `1920×1080` MP4: [`media/clip_01_inspector_walkthrough.mp4`](media/clip_01_inspector_walkthrough.mp4))*

---

## 4. Analyze & Plan — Live Hydrology Animations & Full Watershed Planning Toolkit

Switch to the scrollable **Analyze & Plan** tab (with a draggable divider between tools and rich HTML results). An **Active Block** banner at the top always shows which landscape your analyses target, with a **Sync to Map** button if you pan elsewhere.

### 4.1 Watershed Stress & Opportunity Diagnostic
Click **Score All Micro-Watersheds** to evaluate every micro-watershed (`67` in Masalia) across groundwater well-depth trends, drought frequency, cropping intensity, SOGE aquifer status, and seasonal/dry waterbodies.
- Use the 1-click filter buttons (**High/Crit**, **GW Stress**, **Drought**, **Ponds**) to select stressed micro-watersheds directly on the QGIS canvas for field prioritization or further QGIS geoprocessing.

![Step 4 — Watershed Stress & Opportunity Diagnostic](media/04_watershed_stress_diagnostic.png)

### 4.2 Live Animated Water Flow, MWS Inflow/Outflow, 14-Day Water Balance & Waterbodies Fill/Dry Cycle (`v0.4.0–v0.4.2`)

Card 2 (**Live Water Flow, MWS In/Out & Time-Series Animator**) turns static hydrological layers into a live, interactive watershed observatory powered by crash-proof native C++ `QgsMarkerLineSymbolLayer` rendering (QGIS 3.28+ Qt5 & QGIS 4.x Qt6):

#### A. Live Flowing Streams, Downhill Rivers & Mayurakshi Canal + Click-any-MWS Inflow/Outflow (`v0.4.2`)
- **Promoted Drainage + Downhill Rivers & Canals (`Streams+Rivers+Canals` + `▶ Play`):** Promotes Strahler-ordered `Drainage Lines` directly above opaque polygon/raster layers (e.g., 30 m CLART), orients `Rivers` (royal blue) and `Irrigation Canals` (violet, *Mayurakshi Left Bank Canal*) strictly downhill using DEM elevation + stream tangents, and animates moving arrowheads and droplets smoothly along every channel.
- **Click Any Micro-Watershed (`MWS In/Out`):** Shows **how water enters** the clicked MWS (`12_347489`: 9 cyan inflow entry gates fed by 23 upstream MWS covering `19,378 ha`, or Headwater Ridge 100%-local-rainfall classification), **what flows inside it** (`49.7 km` streams, `10.8 km` rivers, `6.3 km` canals), and **where water exits** (5 red outflow pour points → downstream MWS cascade).

![Animation 4 — v0.4.2 Live Streams, Downhill Rivers & Mayurakshi Canal + MWS 12_347489 In/Out over CLART](media/clip_04_live_streams_rivers_canals_mws_inout.gif)

*(Full HD `1920×1080` MP4: [`media/clip_04_live_streams_rivers_canals_mws_inout.mp4`](media/clip_04_live_streams_rivers_canals_mws_inout.mp4) · High-res plates: [`media/12_v042_clart_streams_rivers_canals_overlay.png`](media/12_v042_clart_streams_rivers_canals_overlay.png) & [`media/11_mws_inflow_outflow_rivers_canals.png`](media/11_mws_inflow_outflow_rivers_canals.png))*

#### B. 14-Day Fortnightly Water Balance Animator (`RunOff`, `Precipitation`, `DeltaG`, `G`)
- Pick `RunOff`, `Precipitation`, `DeltaG` (groundwater recharge/draft), or `G` (groundwater storage) and click **Load Cycle** to scrub or animate across fortnightly hydrological cycles (`2017–2026`) — watching pre-monsoon draft flip into emerald monsoon recharge (`+59.2 mm`, `111.3 mm` rainfall) while live stream flow speed pulses faster during monsoon runoff peaks!

![Animation 5 — 14-Day Fortnightly Water Balance Animator (DeltaG Recharge & Draft + Monsoon Stream Pulse)](media/clip_05_fortnightly_water_balance_monsoon_pulse.gif)

*(Full HD `1920×1080` MP4: [`media/clip_05_fortnightly_water_balance_monsoon_pulse.mp4`](media/clip_05_fortnightly_water_balance_monsoon_pulse.mp4) · High-res plate: [`media/13_fortnightly_water_balance_delta_g.png`](media/13_fortnightly_water_balance_delta_g.png))*

#### C. Surface Waterbodies Seasonal Fill & Dry Cycle (`Kharif → Rabi → Zaid`)
- Pick **Waterbodies Fill & Dry (Kharif → Rabi → Zaid)** to watch **`1,311` village ponds & tanks** brim deep navy during Kharif monsoon (`317` brimming, `645` wet), recede in Rabi winter, and dry to golden-amber beds in Zaid summer with live Brimming / Wet / Dry pond counters.

![Animation 6 — Surface Waterbodies Kharif-Rabi-Zaid Fill & Dry Cycle](media/clip_06_waterbodies_kharif_rabi_zaid_cycle.gif)

*(Full HD `1920×1080` MP4: [`media/clip_06_waterbodies_kharif_rabi_zaid_cycle.mp4`](media/clip_06_waterbodies_kharif_rabi_zaid_cycle.mp4) · High-res plate: [`media/14_waterbodies_seasonal_fill_dry.png`](media/14_waterbodies_seasonal_fill_dry.png) · Combined Hydrology Overview Reel: [`media/clip_03_animated_water_flow_wb_and_waterbodies.gif`](media/clip_03_animated_water_flow_wb_and_waterbodies.gif))*

#### D. `v0.4.2` Regional D8 DEM Terrain Flow Simulator & Drop-a-Raindrop Overland-to-River Tracer
- Click **Terrain Flow (DEM)** to run $O(N \log N)$ D8 surface runoff simulation on any DEM anywhere (`216` hillslope arrows, `480` collector nalas, `165` major valley corridors, and `60` natural ponding depression sinks over `82–425 m` Masalia relief).
- Click **Raindrop** (from Inspector or Analyze & Plan) to drop a raindrop anywhere (`24.215, 87.225`) and trace `23.47 km` of **Overland DEM Hillslope Runoff → Strahler Stream Channel → River Outlet** plus upstream contributing tributaries and an inline **Longitudinal Elevation Profile PNG chart** (`123.3 m → 78.5 m`, Δ `44.8 m`).

![Animation 7 — Regional D8 DEM Terrain Flow Simulator & Drop-a-Raindrop Overland-to-River Tracer](media/clip_07_raindrop_and_dem_terrain_flow.gif)

*(Full HD `1920×1080` MP4: [`media/clip_07_raindrop_and_dem_terrain_flow.mp4`](media/clip_07_raindrop_and_dem_terrain_flow.mp4) · High-res plates: [`media/15_dem_terrain_flow_corridors_and_sinks.png`](media/15_dem_terrain_flow_corridors_and_sinks.png), [`media/10_water_flow_arrows_and_raindrop_trace.png`](media/10_water_flow_arrows_and_raindrop_trace.png) & Ridge-to-Valley Catchments [`media/05_ridge_to_valley_network.png`](media/05_ridge_to_valley_network.png))*

---

### 4.3 Multi-Intervention NRM Site Suitability Suite, Custom Rules, Village AOI Breakdown & Temporal LULC

Card 4 (**Custom Polygon / AOI Landscape Breakdown**) and Card 5 (**NRM & Custom Site Suitability Mapper**) power actionable village- and block-scale watershed planning:
- **All 4 Built-In NRM Presets + Custom Multi-Layer Raster Rules** (live Masalia Block results):
  - **Check Dam / Nala Bund Candidate Zones:** `18,093.1 ha` High Priority · `29,421.3 ha` Moderate Priority
  - **Percolation Tank / Groundwater Recharge Sites:** `4,323.1 ha` High Priority · `10,247.4 ha` Moderate Priority
  - **Farm Pond / Protective Irrigation Sites:** `1,521.1 ha` High Priority · `16,492.0 ha` Moderate Priority
  - **Contour Trenches & Commons Restoration / Agroforestry:** `40.0 ha` High Priority · `2,481.8 ha` Moderate Priority
  - **Custom Multi-Layer Raster Rule (`CLART [1,2] AND Slope [0–4%]`):** `11,448.3 ha` High Priority · `99,472.1 ha` Moderate Priority
- **Multi-Year Temporal Controller (`2017 → 2024`):** Configures QGIS's native **Temporal Controller** across yearly IndiaSAT LULC and Tree Canopy layers for year-by-year animation, paired with interactive **STACD Pipeline DAG Lineage** tracing.

![Animation 8 — Multi-Intervention NRM Planning Suite, Custom Raster Rules, Temporal LULC & STACD Lineage](media/clip_08_nrm_planning_suite_and_temporal_lulc.gif)

*(Full HD `1920×1080` MP4: [`media/clip_08_nrm_planning_suite_and_temporal_lulc.mp4`](media/clip_08_nrm_planning_suite_and_temporal_lulc.mp4) · High-res plates: [`media/16_nrm_multi_intervention_planning_comparison.png`](media/16_nrm_multi_intervention_planning_comparison.png) & [`media/06_nrm_suitability_and_aoi_breakdown.png`](media/06_nrm_suitability_and_aoi_breakdown.png))*

### 4.4 Interactive Indicator Explorer & 1-Click Choropleth Switcher (Works on Any Layer!)
Every vector layer loaded in QGIS — including newly released CoRE Stack layers that did not exist when this plugin was published — works out of the box:
1. Pick any loaded vector layer and numeric attribute (human-readable aliases are automatically resolved from CoRE Stack metadata).
2. Click **Histogram & Re-Color Map** to render a distribution histogram, Min/Median/Mean/Max summary, Highest-5 / Lowest-5 leaderboard, AND instantly re-style the layer on the QGIS map as a 5-class quantile choropleth.
3. Click **Top 20%**, **Bottom 20%**, or **Attr Table** to highlight extreme watersheds directly on the canvas or open QGIS's native Attribute Table.

![Step 7 — Interactive Indicator Explorer, Histogram & 1-Click Choropleth](media/07_indicator_explorer_choropleth.png)

### 4.5 Gram Sabha Print Map Layouts & Standalone HTML + CSV DPR Report Export
In Card 6 (**QGIS Animation, Print Map & DPR Report Export**):
- **Print Map:** Generates a clean A4 Landscape **QGIS Print Layout** featuring the vectorized CoRE Stack emblem, filtered map legend, key watershed statistics summary box, WGS84 geodesic metric scale bar, and community-governance attribution footer.
- **DPR Report:** Exports a shareable standalone **HTML + CSV Watershed Landscape DPR Report** summarizing active stress scores, NRM suitability hectares, AOI breakdowns, indicator histograms, and Inspector water-budget scorecards for Gram Sabhas and planning teams.

![Step 8 — Publication- & Gram-Sabha-Ready A4 Print Map Layout](media/08_print_layout_watershed_map.png)

### Animation 2 — End-to-End Analytics to Gram Sabha Print Map

![Animation 2 — Watershed Diagnostics, Ridge-to-Valley, Suitability, Choropleth & Print Map](media/clip_02_watershed_analytics_to_print_map.gif)

*(Full HD `1920×1080` MP4: [`media/clip_02_watershed_analytics_to_print_map.mp4`](media/clip_02_watershed_analytics_to_print_map.mp4))*

---

## 5. Download & Inspect Real Masalia Watershed Planning Sample Deliverables

All four deliverables below were exported directly from **CoRE Stack Explorer (`v0.4.2`)** during this tutorial run:

- **Standalone DPR / Gram Sabha HTML Report (with embedded charts):** [`../samples/masalia_watershed_dpr_report.html`](../samples/masalia_watershed_dpr_report.html)
- **67-Micro-Watershed Stress & Opportunity Scores (CSV):** [`../samples/masalia_mws_stress_and_opportunity_scores.csv`](../samples/masalia_mws_stress_and_opportunity_scores.csv)
- **5-Model NRM Site Suitability Hectare Summary (CSV):** [`../samples/masalia_nrm_suitability_summary.csv`](../samples/masalia_nrm_suitability_summary.csv)
- **Publication-Ready A4 Landscape Watershed Plan (PDF):** [`../samples/masalia_gram_sabha_watershed_plan_a4.pdf`](../samples/masalia_gram_sabha_watershed_plan_a4.pdf)

---

## 6. Full Download Transparency, Local Cache Ledger & Future STAC Auto-Updates

Open the **Settings** tab (or click the **Downloads (N)** pill in the bottom-right footer at any time) to inspect:
- **Live STAC API + Static Catalog + S3 Mirror** endpoints (with **Sync New Blocks & Themes (~2 s)** to pull newly published regions on demand).
- **Local Disk Cache Size + Open Cache Folder + Clear Cache** — files are stored with human-readable names (`<layer_slug>__<hash>.tif/.geojson`) so you always know what is stored locally.
- **Live Downloads, Cache & Layer Reuse Activity Ledger** — every operation logs a timestamp, layer name, landscape scope, file size, and badge (`Downloaded`, `Disk Cache`, or `Reused On Map`).

![Step 9 — Live Downloads & Cache Activity Ledger and Auto-Updating STAC Discovery](media/09_downloads_and_cache_ledger.png)

As CoRE Stack publishes new datasets to `https://api.stac.core-stack.org/` and `https://catalog.stac.core-stack.org/`, you do **not** have to wait for a plugin update:
1. New blocks and new layers appear automatically in the **Layers** list (click **↻** next to the filter box to check an open block immediately).
2. Any unseen raster with STAC `classification:classes` metadata is automatically decoded by **CoRE Stack Inspector**, summarized in **AOI Breakdown**, and usable in **Custom Multi-Layer Suitability**.
3. Any unseen vector layer is automatically inspectable (including auto-detected yearly/date time-series charts!), chartable with **Interactive Indicator Explorer**, and styleable with **1-Click Choropleth**.

---

## 7. Attribution & Community Governance

- **Plugin Software:** GNU AGPL-3.0-or-later — Author: **Amit Kumar** (`k.a.m.i.t@protonmail.com`).
- **CoRE Stack Open Data:** Secondary datasets are licensed under CC-BY-4.0 / CC-BY-SA-4.0 via [core-stack.org](https://core-stack.org/).
- **Primary Community Data:** Primary village-level community datasets belong to respective Gram Sabhas; always respect informed community consent and local governance protocols.
