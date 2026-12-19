# CoRE Stack Explorer for QGIS (`v0.4.2`) — YouTube Tutorial Script & Storyboard

- **Target Length:** 5 minutes 15 seconds (Full HD `1920×1080`, 24 fps)
- **Audience:** Watershed practitioners, CSOs, rural planning teams, researchers, GIS analysts, and QGIS users across India
- **Live Demo Landscape:** Masalia Block, Dumka District, Jharkhand (live QGIS 4.2.3 Desktop)
- **Ready-to-Edit Visual Assets (in `docs/tutorial/media/` & `docs/samples/`):**
  - **10 Clean Single-Focus Time-Series & Hydrology Full-HD MP4 (+ GIF) Animations & Posters (`s01`–`s10`):**
    1. `anim_01_rainfall_precipitation_cycle` — 14-Day Rainfall (`Precipitation`, 0 → 189.2 mm across 65 MWS)
    2. `anim_02_surface_runoff_pulse` — 14-Day Surface Runoff (`RunOff`, 10.3–140.0 mm spatial runoff hotspots)
    3. `anim_03_evapotranspiration_crop_water_use` — 14-Day Evapotranspiration (`ET`, crop & canopy water consumption)
    4. `anim_04_groundwater_recharge_vs_draft_deltag` — 14-Day Groundwater Recharge (+) vs Pumping Draft (-) (`DeltaG`)
    5. `anim_05_groundwater_storage_cycle` — 14-Day Cumulative Groundwater Storage (`G`, `+333.5 mm` west vs `-694 mm` eastern overdraft)
    6. `anim_06_waterbodies_kharif_rabi_zaid_clean` — 1,311 Village Ponds Fill & Dry Cycle (`Kharif → Rabi → Zaid`, zero overlapping streams)
    7. `anim_07_rivers_canals_streams_flow_clean` — Downhill Rivers (`54` segs), Mayurakshi Canal (violet) & Strahler Order 3–7 Trunk Streams (`1,303` segs)
    8. `anim_08_mws_inflow_outflow_closeup` — Click-any-MWS (`12_347489`) Cyan Entry Gates, Internal Canal/Streams & Red Exit Pour Points
    9. `anim_09_crop_cycles_lulc_8year_2017_2024` — 8-Year 10 m IndiaSAT Seasonal Crop Cycles (`2017–18 → 2024–25`, full vibrancy)
    10. `anim_10_cropping_intensity_9year_2017_2025` — 9-Year Micro-Watershed Cropping Intensity Evolution (`2017 → 2025`, `CI 0.50 → 1.82`)
  - **8 Full-HD Workflow & Planning MP4 (+ GIF) Clips & 16 UI Screenshots (`01_`–`16_`):**
    - `clip_01_inspector_walkthrough` (Live CoRE Stack Inspector across 4 MWS)
    - `clip_02_watershed_analytics_to_print_map` (Stress Diagnostic → Ridge-to-Valley → Choropleth → A4 Print Map)
    - `clip_03_animated_water_flow_wb_and_waterbodies` (Combined Hydrology Overview Reel)
    - `clip_04_live_streams_rivers_canals_mws_inout` (Streams, Rivers & Canal over 30 m CLART)
    - `clip_05_fortnightly_water_balance_monsoon_pulse` (Monsoon-Coupled Stream Speed + `DeltaG`)
    - `clip_06_waterbodies_kharif_rabi_zaid_cycle` (Waterbodies Regional Overview)
    - `clip_07_raindrop_and_dem_terrain_flow` (`v0.4.2` D8 DEM Terrain Runoff Corridors & Ponding Sinks + 23.47 km Raindrop Trace)
    - `clip_08_nrm_planning_suite_and_temporal_lulc` (All 5 NRM Suitability Models, Temporal LULC & STACD Lineage)
  - **4 Exported Masalia Planning Samples (`docs/samples/`):** `masalia_watershed_dpr_report.html`, `masalia_mws_stress_and_opportunity_scores.csv`, `masalia_nrm_suitability_summary.csv`, `masalia_gram_sabha_watershed_plan_a4.pdf`
  - **Vectorized CoRE Stack Brand SVGs (`assets/brand/corestack_logo.svg` & `corestack_logo_badge.svg`)**

---

## YouTube Chapter Markers (Copy-Paste into Video Description)

```text
0:00 Introducing CoRE Stack Explorer for QGIS (v0.4.2)
0:30 1-Click Install (QGIS Plugins Portal, Auto-Updating Repo & Direct ZIP)
1:00 Browsing 720+ Landscapes, 6 Guided Bundles & Zero-Duplicate Caching
1:35 CoRE Stack Inspector: Instant Pixel, Polygon & Water-Budget Meaning
2:15 Watching One Tehsil Breathe: Rainfall, Runoff, ET, Recharge & Aquifer Storage
3:05 Village Ponds (Kharif–Rabi–Zaid), Flowing Rivers/Canals, MWS In/Out & D8 Terrain
3:55 8–9 Years of 10 m Crop Cycles & Micro-Watershed Cropping Intensity
4:25 5-Model NRM Site Suitability, Stress Diagnostics & Gram Sabha A4 Print Maps
```

---

## Scene-by-Scene Storyboard & Narration Script

### Scene 1 — Opening Hook (0:00 – 0:30)
- **Visual:** CoRE Stack logo intro card (`assets/brand/corestack_logo_badge.svg`) -> quick 3-second montage of `anim_02_surface_runoff_pulse.mp4`, `anim_06_waterbodies_kharif_rabi_zaid_clean.mp4`, `anim_08_mws_inflow_outflow_closeup.mp4`, and `anim_09_crop_cycles_lulc_8year_2017_2024.mp4`.
- **Lower Third:** `CoRE Stack Explorer for QGIS (v0.4.2) — Free & Open Source (AGPL-3.0)`
- **Narration:**
  > "What does it look like when an entire Indian tehsil breathes across monsoon storms, surface runoff, groundwater recharge, village ponds, flowing rivers, and eight years of crop cycles — all live inside QGIS? Today we're exploring **CoRE Stack Explorer for QGIS**, a zero-dependency open-source plugin bringing 720+ blocks and 70+ CoRE Stack socio-ecological layers straight into QGIS 3.28+ and QGIS 4."

### Scene 2 — 1-Click Installation in QGIS (0:30 – 1:00)
- **Visual:** Install overlay (`https://plugins.qgis.org/plugins/corestack_qgis` pending approval · auto-updating repo XML · GitHub Release ZIP) + toolbar zoom-in from `01_explorer_overview.png`.
- **Narration:**
  > "Install takes thirty seconds: look for **CoRE Stack Explorer** on the official QGIS Plugins Portal (pending initial approval), add our auto-updating repository XML in QGIS Plugin Manager, or download the release ZIP from GitHub. Zero local server and zero `pip` packages needed."

### Scene 3 — Discovering Landscapes, 6 Guided Bundles & Zero-Duplicate Downloads (1:00 – 1:35)
- **Visual:** `01_explorer_overview.png` -> Pre-Flight Bundle Download Manifest -> `02_styled_watershed_layers.png`.
- **Narration:**
  > "Search any block in English or nine Indian scripts — here we're in Masalia, Dumka, Jharkhand. Pick from six Guided NRM Methodology Bundles, preview exact `[✓ On Map]` and `[● Cached]` manifests before downloading, and get official CoRE Stack `.qml` cartography automatically."

### Scene 4 — Live `CoRE Stack Inspector` (1:35 – 2:15)
- **Visual:** Roll `clip_01_inspector_walkthrough.mp4` + pause on `03_inspector_raster_and_polygon.png`.
- **Narration:**
  > "Click anywhere with **CoRE Stack Inspector** to highlight the exact micro-watershed polygon, decode 30 m CLART recharge classes and recommended NRM structures, trace 2017–2024 LULC pixel shifts, and turn CoRE Stack's JSON water-balance fields into crisp annual hydrological charts."

### Scene 5 — Complete 5-Component Fortnightly Water Balance (2:15 – 3:05)
- **Visual:** Clean sequence rolling **`anim_01_rainfall_precipitation_cycle.mp4`** -> **`anim_02_surface_runoff_pulse.mp4`** -> **`anim_03_evapotranspiration_crop_water_use.mp4`** -> **`anim_04_groundwater_recharge_vs_draft_deltag.mp4`** -> **`anim_05_groundwater_storage_cycle.mp4`**.
- **Lower Third:** `Complete Water Balance: Rainfall (P) → Runoff (Q) → ET → Recharge/Draft (ΔG) → Storage (G)`
- **Narration:**
  > "Now watch each component of the fortnightly water balance unobstructed across all 65 micro-watersheds. First, monsoon **Rainfall** arrives unevenly across the tehsil — up to 189 mm in a fortnight. Next, **Surface Runoff** reveals dramatic spatial hotspots where steep catchments shed 140 mm while flat zones absorb rain. **Evapotranspiration** tracks living crops transpiring water across the seasons. **DeltaG** shows aquifers recharging bright emerald during Kharif, then flipping crimson under Rabi and Zaid pumping. Finally, **Cumulative Groundwater Storage (G)** exposes healthy +330 mm reserves on the west right next to chronic overdraft zones in the east — all inside one tehsil."

### Scene 6 — Village Ponds, Flowing Rivers & Canals, MWS In/Out & D8 Terrain (3:05 – 3:55)
- **Visual:** Roll **`anim_06_waterbodies_kharif_rabi_zaid_clean.mp4`** -> **`anim_07_rivers_canals_streams_flow_clean.mp4`** -> **`anim_08_mws_inflow_outflow_closeup.mp4`** -> **`clip_07_raindrop_and_dem_terrain_flow.mp4`**.
- **Lower Third:** `1,311 Village Ponds · Downhill Rivers & Mayurakshi Canal · MWS In/Out · D8 DEM & Raindrop`
- **Narration:**
  > "Zoom into **1,311 village ponds** with zero clutter to watch individual tanks brim deep navy in Kharif and dry to amber beds in Zaid. Switch to **Flowing Hydrology** to watch DEM-oriented downhill rivers, the violet Mayurakshi Canal, and Strahler trunk streams flow live. Click any micro-watershed for exact **cyan inflow entry gates**, upstream feeding catchments, and **red exit pour points** — or drop a **Raindrop** anywhere to trace 23.5 km from hillslope to river outlet with an elevation profile."

### Scene 7 — 8–9 Years of Crop Cycles & Spatial-Temporal Variation (3:55 – 4:25)
- **Visual:** Roll **`anim_09_crop_cycles_lulc_8year_2017_2024.mp4`** -> **`anim_10_cropping_intensity_9year_2017_2025.mp4`**.
- **Lower Third:** `8-Year 10m IndiaSAT Crop Cycles (2017–24) · 9-Year Cropping Intensity (2017–25)`
- **Narration:**
  > "With native QGIS Temporal Controller support, step across **8 consecutive years of 10-meter IndiaSAT LULC** to see rainfed single-kharif lime patches, double-cropped coral corridors, forests, and surface water shift — and compare **9 years of micro-watershed cropping intensity** from 0.50 single-crop pockets to 1.82 intensive multi-cropped zones."

### Scene 8 — 5-Model NRM Suitability, Stress Scoring, Gram Sabha Print Map & Outro (4:25 – 5:15)
- **Visual:** Roll **`clip_08_nrm_planning_suite_and_temporal_lulc.mp4`** -> **`clip_02_watershed_analytics_to_print_map.mp4`** -> `08_print_layout_watershed_map.png` -> end card with `assets/brand/corestack_logo_badge.svg`.
- **Narration:**
  > "Turn those insights directly into Gram Sabha action: map candidate hectares across Check Dams, Percolation Tanks, Farm Ponds, Contour Trenches, or Custom CLART-by-Slope rules; score all 67 micro-watersheds for stress; and export a print-ready A4 Watershed Plan PDF and standalone HTML/CSV DPR report in one click. Download CoRE Stack Explorer free from the link below!"

---

## Suggested YouTube Metadata
- **Title:** `CoRE Stack Explorer for QGIS — Live Water Balance, Ponds, Rivers, Crop Cycles & Watershed Planning`
- **Tags:** `QGIS, CoRE Stack, Watershed Planning, Water Balance Animation, India GIS, CLART, IndiaSAT, LULC, Groundwater, NRM, MGNREGA, Open Source GIS, STAC, PyQGIS`
- **Thumbnail Composition:** 4-panel split of `s02_surface_runoff_peak.png`, `s06_waterbodies_kharif_vs_zaid.png`, `s08_mws_inflow_outflow_closeup.png`, and `s09_crop_cycles_lulc_2024.png` + `assets/brand/corestack_logo_badge.svg` + bold title *"Watch a Tehsil Breathe in QGIS"*.
