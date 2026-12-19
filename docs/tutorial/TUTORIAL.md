# CoRE Stack Explorer for QGIS — Complete Practitioner Tutorial

<p align="center">
  <img src="../../assets/brand/corestack_logo.svg" alt="CoRE Stack Logo" width="96" />
</p>

**CoRE Stack Explorer (`v0.3.2`)** brings India's open socio-ecological, hydrological, and watershed planning datasets from [CoRE Stack](https://core-stack.org/) directly into **QGIS 3.28+ and QGIS 4.x** — with zero local backend required, official CoRE Stack `.qml` styling, zero duplicate layers or redundant downloads, an interactive **CoRE Stack Inspector**, built-in watershed planning analytics, and automatic support for newly published STAC layers.

All screenshots and animated walkthrough clips below were captured live on **QGIS 4.2.3 (Windows)** using real open datasets for **Masalia Block, Dumka District, Jharkhand**.

---

## Quick Links

- **Direct Plugin Download (`.zip`):** [`qgis-corestack-0.3.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.3.2.zip)
- **Auto-Updating QGIS Plugin Repository URL:** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
- **Source Repository & Issue Tracker:** [amitportal/qgis-plugin-corestack](https://github.com/amitportal/qgis-plugin-corestack)
- **License:** GNU AGPL-3.0-or-later (Author: Amit Kumar, `k.a.m.i.t@protonmail.com`) · Datasets: CC-BY-4.0 / CC-BY-SA-4.0

---

## 1. Installing CoRE Stack Explorer in QGIS (2 Easy Options)

### Option A — Auto-Updating Custom Plugin Repository (Recommended)
1. Open QGIS (`3.28+` or `4.x`) and go to **Plugins → Manage and Install Plugins… → Settings**.
2. Under **Plugin Repositories**, click **Add…**:
   - **Name:** `CoRE Stack Official Repository`
   - **URL:** `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
3. Switch to the **All** tab, search for **CoRE Stack Explorer**, and click **Install Plugin**. Future releases will appear automatically inside QGIS Plugin Manager.

### Option B — Direct 1-Click ZIP Install
1. Download [`qgis-corestack-0.3.2.zip`](https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.3.2.zip).
2. In QGIS, open **Plugins → Manage and Install Plugins… → Install from ZIP**, choose the downloaded file, and click **Install Plugin**.

Once installed, two icons appear on your QGIS toolbar:
- **CoRE Stack Explorer** (opens the 4-tab scrollable dock panel).
- **CoRE Stack Inspector** (activates instant pixel & polygon inspection on click).

---

## 2. Discovering Landscapes, Guided Bundles & Transparent Download Manifests

Open the **Layers** tab in the CoRE Stack Explorer dock:

- **Auto-Updating Live Catalog:** On startup, the plugin quietly queries CoRE Stack's live STAC API (`https://api.stac.core-stack.org/`) alongside the Pan-India catalog so newly published blocks and newly added thematic layers appear automatically — no plugin update required.
- **Jump Anywhere Instantly:** Use the top search bar (supports English, 9 Indic scripts, block/district/state names, coordinates, or DIGIPINs), pick **State → District → Block/Tehsil**, or click **Sync to Map View** to snap directly to the block under your current QGIS canvas center.
- **Zero Duplicate Layers & Zero Redundant Downloads:** Every layer row displays `[✓ On Map]` if it is already loaded in QGIS or `[● Cached 1.2 MB]` if it is stored locally on disk. Re-loading a layer or bundle reuses the existing layer cleanly instead of downloading a second copy.
- **Pre-Flight Bundle Download Manifest:** Before clicking **Load Bundle**, select any Guided Methodology Bundle (e.g., *Know Your Landscape (KYL) Watershed Diagnostic*) to see the exact list of layers that will be reused (`✓ On Map`), read from local cache (`● Cached`), or fetched (`↓ Will Download`).

![Step 1 — CoRE Stack Explorer Overview, Badges & Pre-Flight Bundle Download Manifest](media/01_explorer_overview.png)

Every loaded raster and vector automatically receives CoRE Stack's official `.qml` symbology (30 m CLART groundwater recharge classes, 10 m IndiaSAT seasonal Land Use Land Cover, Drainage Lines by Strahler order, Micro-Watershed boundaries, etc.), organized cleanly inside your QGIS Layer Tree:

![Step 2 — Auto-Styled Official CoRE Stack Watershed Layers](media/02_styled_watershed_layers.png)

---

## 3. CoRE Stack Inspector — Instant Pixel, Polygon & Hydrological Meaning

Click the **CoRE Stack Inspector** toolbar button (or **Activate CoRE Stack Inspector** in the **Inspector** tab), then click any location on your QGIS map canvas:

- **Actual Polygon Highlight:** Clicking a vector layer highlights the exact clicked polygon or feature directly on the canvas (with 1-click **Select on Map**, **Zoom to Feature**, and **Trace Flow** buttons).
- **Raster Ecological Meaning + 3×3 Context + Multi-Year Trajectory:** Reads the exact pixel value across all loaded rasters (CLART recharge class & recommended NRM structures, LULC cropping pattern, Slope %, Terrain, Soil, Restoration — plus any newly added future STAC raster via its live STAC `classification:classes` metadata!), computes a 3×3 neighborhood summary for continuous rasters, and plots multi-year pixel shifts (e.g., 2017 → 2024 LULC).
- **Decoded JSON Water Budgets & Charts:** CoRE Stack's annual and fortnightly water-balance vectors store hydrological components as serialized JSON strings; the Inspector automatically decodes `Precipitation`, `RunOff`, `ET`, `DeltaG`, `G`, and `WellDepth` into readable tables and crisp embedded PNG bar/sparkline charts (with zero raw JSON clutter).

![Step 3 — Live CoRE Stack Inspector Decoding CLART, LULC Trajectory & Water Balance](media/03_inspector_raster_and_polygon.png)

### Animated Walkthrough — Inspecting Multiple Micro-Watersheds Live

![Animated Clip 1 — Live CoRE Stack Inspector Walkthrough](media/clip_01_inspector_walkthrough.gif)

*(Full HD 1920×1080 YouTube video version: [`media/clip_01_inspector_walkthrough.mp4`](media/clip_01_inspector_walkthrough.mp4))*

---

## 4. Analyze & Plan — Unlocking CoRE Stack + Full QGIS Desktop Power

Switch to the scrollable **Analyze & Plan** tab (with a draggable divider between tools and rich HTML results). An **Active Block** banner at the top always shows which landscape your analyses target, with a **Sync to Map** button if you pan elsewhere.

### 4.1 Watershed Stress & Opportunity Diagnostic
Click **Score All Micro-Watersheds** to evaluate every micro-watershed in the active block across groundwater well-depth trends, drought frequency, cropping intensity, SOGE aquifer status, and seasonal/dry waterbodies.
- Use the 1-click filter buttons (**High/Crit**, **GW Stress**, **Drought**, **Ponds**) to select stressed micro-watersheds directly on the QGIS canvas for field prioritization or further QGIS geoprocessing.

![Step 4 — Watershed Stress & Opportunity Diagnostic](media/04_watershed_stress_diagnostic.png)

### 4.2 Water Flow Visualization, Stream Arrows, Raindrop Simulator & Ridge-to-Valley Tracing
Card 2 (**Water Flow, Stream Arrows & Raindrop Simulator**) makes it effortless to see **how water actually flows — or would flow overland — in any region**:
- **Stream Arrows:** Loads or styles CoRE Stack `Drainage Lines` (or any loaded stream/river polyline layer) with 4-tier Strahler-ordered downstream arrowheads (`>`), from Order 1 headwater rills (sky-blue) to Order 6+ major river channels (deep-navy).
- **Drop a Raindrop (`Trace Flow` / `Trace Water Flow` in Inspector):** Click anywhere on the map to trace **Overland Hillslope Runoff** (amber dashed arrows descending the DEM) seamlessly into the directed stream network (**Downstream Flow Path to Outlet** in cobalt blue + **Upstream Contributing Tributaries** in sky blue), complete with a **Longitudinal Elevation Profile PNG chart** and NRM intervention guidance.
- **Terrain Flow (DEM):** Simulates D8 surface runoff across any loaded DEM raster (or auto-fetched CoRE Stack `dem_raster`), rendering **Hillslope Overland Flow arrows**, **Collector Nalas**, **Major Valley Flow Corridors**, and **Natural Ponding & Depression Sinks** — even in regions outside CoRE Stack blocks!
- **MWS Catchments (Ridge-to-Valley):** Traces complete upstream ridge micro-watershed polygons (blue) and downstream valley cascades (teal) joined onto full MWS polygons with directional flow links.

![Water Flow Visualization — Strahler Stream Arrows, Raindrop Trace, Elevation Profile & DEM Runoff Corridors](media/10_water_flow_arrows_and_raindrop_trace.png)

![Step 5 — Ridge-to-Valley Hydrological Network Tracer](media/05_ridge_to_valley_network.png)

### 4.3 NRM Intervention & Custom Multi-Layer Site Suitability + Village AOI Breakdown
- **Built-in NRM Presets:** 1-click candidate site mapping for *Percolation Tanks*, *Check Dams / Nala Bunds*, *Farm Ponds*, *Contour Trenches*, and *Afforestation / Agro-Horticulture* (automatically excluding built-up & existing water pixels).
- **Custom Multi-Layer Raster Rules:** Choose **Custom Multi-Layer Raster Rule…** to intersect *any* 1–2 loaded rasters (including brand-new future STAC layers!) using class lists (`1,2`) or continuous ranges (`0..5`).
- **Custom Polygon / AOI Landscape Breakdown:** Select any village, Gram Panchayat, or custom digitized polygon layer to compute exact **hectare & percentage breakdowns** across all loaded rasters and vectors.

![Step 6 — NRM Percolation Tank Site Suitability & Custom Village AOI Breakdown](media/06_nrm_suitability_and_aoi_breakdown.png)

### 4.4 Interactive Indicator Explorer & 1-Click Choropleth Switcher (Works on Any Layer!)
Every vector layer loaded in QGIS — including newly released CoRE Stack layers that did not exist when this plugin was published — works out of the box:
1. Pick any loaded vector layer and numeric attribute (human-readable aliases are automatically resolved from CoRE Stack metadata).
2. Click **Histogram & Re-Color Map** to render a distribution histogram, Min/Median/Mean/Max summary, Highest-5 / Lowest-5 leaderboard, AND instantly re-style the layer on the QGIS map as a 5-class quantile choropleth.
3. Click **Top 20%**, **Bottom 20%**, or **Attr Table** to highlight extreme watersheds directly on the canvas or open QGIS's native Attribute Table.

![Step 7 — Interactive Indicator Explorer, Histogram & 1-Click Choropleth](media/07_indicator_explorer_choropleth.png)

### 4.5 Native QGIS Temporal Animation, Gram Sabha Print Maps & DPR Report Export
In Card 6 (**QGIS Animation, Print Map & DPR Report Export**):
- **Temporal:** Configures QGIS's native **Temporal Controller** (July 1 – June 30 agricultural years, 2017–2026) across all loaded yearly layers so you can scrub or export land-use animations.
- **Print Map:** Generates a clean A4 Landscape **QGIS Print Layout** featuring the vectorized CoRE Stack emblem, filtered map legend, key watershed statistics summary box, WGS84 geodesic metric scale bar, and community-governance attribution footer.
- **DPR Report:** Exports a shareable standalone **HTML + CSV Watershed Landscape DPR Report** summarizing active stress scores, AOI breakdowns, and indicator tables for Gram Sabhas and planning teams.

![Step 8 — Publication- & Gram-Sabha-Ready A4 Print Map Layout](media/08_print_layout_watershed_map.png)

### Animated Walkthrough — End-to-End Analytics to Gram Sabha Print Map

![Animated Clip 2 — Watershed Diagnostics, Ridge-to-Valley, Suitability, Choropleth & Print Map](media/clip_02_watershed_analytics_to_print_map.gif)

*(Full HD 1920×1080 YouTube video version: [`media/clip_02_watershed_analytics_to_print_map.mp4`](media/clip_02_watershed_analytics_to_print_map.mp4))*

---

## 5. Full Download Transparency, Local Cache Ledger & Future STAC Auto-Updates

Open the **Settings** tab (or click the **Downloads (N)** pill in the bottom-right footer at any time) to inspect:
- **Live STAC API + Static Catalog + S3 Mirror** endpoints (with **Sync New Blocks & Themes (~2s)** to pull newly published regions on demand).
- **Local Disk Cache Size + Open Cache Folder + Clear Cache** — files are stored with human-readable names (`<layer_slug>__<hash>.tif/.geojson`) so you always know what is stored locally.
- **Live Downloads, Cache & Layer Reuse Activity Ledger** — every operation logs a timestamp, layer name, landscape scope, file size, and badge (`Downloaded`, `Disk Cache`, or `Reused On Map`).

![Step 9 — Live Downloads & Cache Activity Ledger and Auto-Updating STAC Discovery](media/09_downloads_and_cache_ledger.png)

---

## 6. Using Future CoRE Stack Layers Automatically

As CoRE Stack publishes new datasets to `https://api.stac.core-stack.org/` and `https://catalog.stac.core-stack.org/`, you do **not** have to wait for a plugin update:
1. New blocks and new layers appear automatically in the **Layers** list (click **↻** next to the filter box to check an open block immediately).
2. Any unseen raster with STAC `classification:classes` metadata is automatically decoded by **CoRE Stack Inspector**, summarized in **AOI Breakdown**, and usable in **Custom Multi-Layer Suitability**.
3. Any unseen vector layer is automatically inspectable (including auto-detected yearly/date time-series charts!), chartable with **Interactive Indicator Explorer**, and styleable with **1-Click Choropleth**.

---

## 7. Attribution & Community Governance

- **Plugin Software:** GNU AGPL-3.0-or-later — Author: **Amit Kumar** (`k.a.m.i.t@protonmail.com`).
- **CoRE Stack Open Data:** Secondary datasets are licensed under CC-BY-4.0 / CC-BY-SA-4.0 via [core-stack.org](https://core-stack.org/).
- **Primary Community Data:** Primary village-level community datasets belong to respective Gram Sabhas; always respect informed community consent and local governance protocols.
