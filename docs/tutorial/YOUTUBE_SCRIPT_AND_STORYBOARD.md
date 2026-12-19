# CoRE Stack Explorer for QGIS (`v0.4.2`) — YouTube Tutorial Script & Storyboard

- **Target Length:** 4 minutes 30 seconds (Full HD `1920×1080`, 24 fps)
- **Audience:** Watershed practitioners, CSOs, rural planning teams, researchers, GIS analysts, and QGIS users across India
- **Live Demo Landscape:** Masalia Block, Dumka District, Jharkhand (live QGIS 4.2.3 Desktop)
- **Ready-to-Edit Visual Assets (in `docs/tutorial/media/` & `docs/samples/`):**
  - 16 Full-HD screenshots: `01_explorer_overview.png` through `16_nrm_multi_intervention_planning_comparison.png`
  - 8 Full-HD H.264 MP4 (+ animated GIF) clips:
    - `clip_01_inspector_walkthrough` (Live CoRE Stack Inspector across 4 MWS)
    - `clip_02_watershed_analytics_to_print_map` (Stress Diagnostic -> Ridge-to-Valley -> Choropleth -> A4 Print Map)
    - `clip_03_animated_water_flow_wb_and_waterbodies` (Combined Hydrology Overview Reel)
    - `clip_04_live_streams_rivers_canals_mws_inout` (`v0.4.2` Promoted Strahler Streams, Downhill Rivers & Mayurakshi Canal + MWS `12_347489` In/Out over 30 m CLART)
    - `clip_05_fortnightly_water_balance_monsoon_pulse` (14-Day Fortnightly Water Balance `DeltaG` Recharge/Draft & Monsoon Pulse)
    - `clip_06_waterbodies_kharif_rabi_zaid_cycle` (1,311 Village Ponds Fill & Dry Cycle: Kharif -> Rabi -> Zaid)
    - `clip_07_raindrop_and_dem_terrain_flow` (`v0.4.2` D8 DEM Terrain Runoff Corridors & Ponding Sinks + 23.47 km Raindrop Trace)
    - `clip_08_nrm_planning_suite_and_temporal_lulc` (All 5 NRM Suitability Models, Multi-Year 2017->2024 Temporal LULC & STACD Lineage)
  - 4 Exported Masalia Planning Samples (`docs/samples/`): `masalia_watershed_dpr_report.html`, `masalia_mws_stress_and_opportunity_scores.csv`, `masalia_nrm_suitability_summary.csv`, `masalia_gram_sabha_watershed_plan_a4.pdf`
  - Vectorized CoRE Stack brand SVGs (`assets/brand/corestack_logo.svg` & `corestack_logo_badge.svg`) for intro/outro cards & YouTube thumbnail

---

## YouTube Chapter Markers (Copy-Paste into Video Description)

```text
0:00 Introducing CoRE Stack Explorer for QGIS (v0.4.2)
0:30 1-Click Install (QGIS Plugins Portal, Custom Repo & Direct ZIP)
1:05 Browsing 720+ Landscapes, Bundles & Transparent Download Manifests
1:45 CoRE Stack Inspector: Instant Pixel, Polygon & Water-Budget Meaning
2:30 Live Animated Water Flow, MWS In/Out, 14-Day WB, Waterbodies & Stress Scoring
3:15 NRM Site Suitability, Village AOI Breakdown & 1-Click Choropleths
3:55 Gram Sabha Print Map Layouts, Cache Transparency & Auto-Updating Data
```

---

## Scene-by-Scene Storyboard & Narration Script

### Scene 1 — Opening Hook (0:00 – 0:30)
- **Visual:** CoRE Stack logo intro card (`assets/brand/corestack_logo_badge.svg`) dissolving into `02_styled_watershed_layers.png` (Masalia 30 m CLART recharge map + drainage network inside live QGIS 4.2.3).
- **Lower Third:** `CoRE Stack Explorer for QGIS (v0.4.2) — Free & Open Source (AGPL-3.0)`
- **Narration:**
  > "If you work on watershed planning, rural livelihoods, or natural resource management in India, you already know how powerful CoRE Stack's open socio-ecological datasets are. Today, we're walking through **CoRE Stack Explorer for QGIS** — a free, open-source plugin that brings over 720 blocks and 70+ landscape layers directly into QGIS, auto-styled, inspectable with a single click, with live animated watershed flow and ready-to-print Gram Sabha planning maps — with zero backend setup."

---

### Scene 2 — 1-Click Installation in QGIS (0:30 – 1:05)
- **Visual:** Clean title slide showing the installation options + toolbar zoom-in from top-left of `01_explorer_overview.png` highlighting the **CoRE Stack Explorer** and **CoRE Stack Inspector** icons.
- **On-Screen Callout:**
  - Official QGIS Plugins Portal (pending approval): `https://plugins.qgis.org/plugins/corestack_qgis`
  - Auto-Updating Repository XML (live now): `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
  - Direct 1-Click Release ZIP (live now): `github.com/amitportal/qgis-plugin-corestack/releases/latest`
- **Narration:**
  > "Installing takes thirty seconds on both QGIS 3.28+ and QGIS 4. You can find it on the official QGIS Plugins Portal (`plugins.qgis.org/plugins/corestack_qgis`, pending initial approval), add our auto-updating CoRE Stack repository URL inside QGIS Plugin Manager so updates arrive automatically, or download the latest ZIP directly from GitHub Releases and choose *Install from ZIP*. Immediately, you'll see two icons on your QGIS toolbar: **CoRE Stack Explorer** and **CoRE Stack Inspector**."

---

### Scene 3 — Discovering Landscapes, Guided Bundles & Zero-Duplicate Downloads (1:05 – 1:45)
- **Visual:** `01_explorer_overview.png` → zoom into the Layers dock, Guided Bundle dropdown, `[● Cached]` badges, and Pre-Flight Bundle Download Manifest → cut to `02_styled_watershed_layers.png`.
- **Lower Third:** `Zero Duplicate Layers · Pre-Flight Download Manifests · Auto-Styled .qml`
- **Narration:**
  > "In the **Layers** tab, CoRE Stack Explorer connects directly to CoRE Stack's live open catalog — so as new blocks and new thematic layers are published, they appear right here automatically. Search in English or nine Indian scripts, pick a State, District, and Block — here we're looking at Masalia in Dumka, Jharkhand — or hit **Sync to Map View**.
  > Notice how transparent every download is: before you click **Load Bundle**, the manifest tells you exactly which layers are already on your map, which ones are cached locally on disk, and which ones will be downloaded. You'll never get duplicate copies or redundant downloads again, and every layer loads with CoRE Stack's official cartography."

---

### Scene 4 — Live Demo: CoRE Stack Inspector (1:45 – 2:30)
- **Visual:** Roll **`clip_01_inspector_walkthrough.mp4`** (14s live animation across 4 micro-watersheds) + hold on `03_inspector_raster_and_polygon.png` zooming into the decoded annual hydrological budget & PNG chart.
- **Lower Third:** `CoRE Stack Inspector — Exact Pixel Meaning + Highlighted Polygons + Charts`
- **Narration:**
  > "Loading layers is just the beginning — CoRE Stack is about getting actionable *meaning* from the landscape. Click the **CoRE Stack Inspector** magnifying lens and click anywhere on your map.
  > Instantly, the plugin highlights the exact micro-watershed polygon on the canvas, reads every underlying raster pixel — telling you its CLART groundwater recharge suitability, slope context, and 2017-to-2024 land-use shift — and decodes CoRE Stack's water-balance tables directly into visual charts of precipitation, runoff, evapotranspiration, and well-depth trends. Even brand-new STAC layers added in the future are decoded automatically."

---

### Scene 5 — Live Animated Water Flow, MWS In/Out, Hydrological Time-Series & Stress Diagnostics (2:30 – 3:15)
- **Visual:** Roll **`clip_03_animated_water_flow_wb_and_waterbodies.mp4`** (`10_water_flow_arrows_and_raindrop_trace.png`, `11_mws_inflow_outflow_rivers_canals.png`) + first half of **`clip_02_watershed_analytics_to_print_map.mp4`** (`04_watershed_stress_diagnostic.png` and `05_ridge_to_valley_network.png`).
- **Lower Third:** `Live Water Flow Animation · MWS In/Out · 14-Day WB · Kharif–Rabi–Zaid Ponds`
- **Narration:**
  > "Now switch to the scrollable **Analyze & Plan** tab. With one click on **Streams+Rivers+Canals** and **Play**, CoRE Stack Explorer orients Drainage Lines, Rivers, and Canals downhill and animates live water flow across your block — click any micro-watershed for exact **MWS Inflow/Outflow** entry gates and downstream cascades, drop a **Raindrop** to trace hillslope-to-river flow with an elevation profile, or animate **14-day fortnightly water balance** and **Kharif–Rabi–Zaid pond fill-and-dry cycles**. Then click **Score All Micro-Watersheds** to rank groundwater decline, drought recurrence, single-kharif risk, and seasonal waterbodies and select stressed watersheds right on the canvas."

---

### Scene 6 — NRM Suitability, Village AOI Breakdown & Interactive Indicator Explorer (3:15 – 3:55)
- **Visual:** Continue **`clip_02_watershed_analytics_to_print_map.mp4`** (Scenes 3–4: `06_nrm_suitability_and_aoi_breakdown.png` and `07_indicator_explorer_choropleth.png`).
- **Lower Third:** `NRM Site Suitability · Village Hectare Breakdown · 1-Click Choropleths`
- **Narration:**
  > "Next, map candidate sites for Percolation Tanks, Check Dams, Farm Ponds, or your own custom multi-layer raster rules, and run a **Custom Polygon / AOI Breakdown** on any village boundary to get exact hectare and percentage totals across CLART and LULC classes.
  > And to unlock the full power of QGIS on *any* attribute — including future layers — open the **Indicator Explorer**: choose any numeric column, click **Histogram & Re-Color Map**, and instantly inspect the block-wide distribution, Top and Bottom 20% watersheds, and a 5-class choropleth directly on the map."

---

### Scene 7 — Gram Sabha Print Maps, Download Ledger & Outro (3:55 – 4:30)
- **Visual:** Finale of **`clip_02_watershed_analytics_to_print_map.mp4`** (`08_print_layout_watershed_map.png` and `09_downloads_and_cache_ledger.png`) → end card with CoRE Stack logo (`assets/brand/corestack_logo_badge.svg`) and GitHub URL.
- **Lower Third:** `1-Click Print Map · DPR HTML+CSV Export · Full Cache Transparency`
- **Narration:**
  > "Finally, generate a Gram-Sabha-ready A4 **Print Map Layout** complete with the vectorized CoRE Stack emblem, filtered map legend, metric scale bar, and watershed summary — or export a combined HTML and CSV DPR Report. And whenever you want to audit what's on disk, click the **Downloads** pill in the footer to view your live Downloads and Cache Ledger or open your local cache folder.
  > Download CoRE Stack Explorer free from the link in the description, explore your block in QGIS, and tell us what watershed workflows you'd like to see next!"

---

## Suggested YouTube Metadata
- **Title:** `CoRE Stack Explorer for QGIS — Open Watershed Data, Inspector & Planning Toolkit (Full Tutorial)`
- **Tags:** `QGIS, CoRE Stack, Watershed Planning, India GIS, CLART, IndiaSAT, LULC, Groundwater, NRM, MGNREGA, Open Source GIS, STAC, PyQGIS`
- **Thumbnail Composition:** Split screen of `02_styled_watershed_layers.png` (left) + `03_inspector_raster_and_polygon.png` chart callout (right) + `assets/brand/corestack_logo_badge.svg` top-left + bold title *"CoRE Stack in QGIS"*.
