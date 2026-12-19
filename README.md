# CoRE Stack STAC Explorer & Methodologies Plugin for QGIS (`corestack_qgis`)

100% **STAC-direct**, zero-dependency PyQGIS plugin for **[CoRE Stack](https://core-stack.org/)** — enabling NGOs, watershed planners, researchers, and GIS practitioners to discover, visualize, style, and analyze CoRE Stack's 80+ socio-ecological layers and Natural Resource Management (NRM) methodologies directly inside **QGIS 3.28+ and QGIS 4.x** with **no local backend server, no cloned CoRE Stack repository, and no external `pip` packages required**.

Everything flows directly from CoRE Stack's public STAC catalog (`https://catalog.stac.core-stack.org/catalog.json`, with automatic failover to the S3 STAC mirror).

## Four Native QGIS Integration Surfaces

1. **CoRE Stack STAC Explorer Dock (`Explore STAC`):**
   - Browse **643+ Tehsil/Block STAC collections across 25 states** (`State → District → Block`) and **23 Pan-India STAC collections**, grouped by theme with multi-year series selection (`Latest`, specific year, or `All Years Time-Series`).
   - Live STAC Item Inspector showing methodology documentation (`properties.description`), S3 thumbnail preview (`assets.thumbnail.href`), raster class legends (`classification:classes`), and vector column schemas (`table:columns`).
   - **1-Click Auto-Styled Loading:** Automatically downloads and applies official CoRE Stack QGIS `.qml` styles (`assets.style.href` from `core-stack-org/QGIS-Styles`), falls back to `QgsPalettedRasterRenderer` (from STAC `classification:classes`) or 5-class graduated choropleths (for SHRUG / Antyodaya / numeric indicators), and assigns human-readable **QGIS Field Aliases with units** from `table:columns`.
2. **Guided NRM Methodology Bundles & STACD Pipeline Explorer (`Methodologies`):**
   - **6 One-Click Methodology Bundles** loaded in optimal cartographic z-order (rasters bottom → polygons → boundaries → drainage lines → point assets on top):
     1. *Know Your Landscape (KYL) Watershed Diagnostic*
     2. *Water Structure & Recharge Planning (CLART Methodology)*
     3. *Agricultural Drought & Cropping Vulnerability*
     4. *Tree Health, Forest Fringe & Landscape Restoration*
     5. *Soil Health & Agro-Ecology Assessment*
     6. *Socio-Environmental & SHRUG v2.2 Multilevel Overlay*
   - Interactive **STACD Pipeline DAG Explorer** tracing upstream inputs → algorithm → outputs → GitHub source code and loading any pipeline's output layer straight from STAC.
3. **QGIS `Ctrl+K` Universal Locator (`cs`) & Click-to-Inspect Place Dossier (`Place Dossier`):**
   - Search in **9 Indian Unicode scripts** (Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam), English fuzzy/phonetic spellings (`Orissa`/`Odisha`, `Masaliya`/`Masalia`), **DIGIPIN**, **Open Location Codes (Plus Codes)**, **`CS-*` entity handles**, or DD/DMS coordinates.
   - Click anywhere on the QGIS map canvas to sample live STAC vector layers at that point and generate a formatted **Place & Micro-Watershed Dossier** exportable to **CSV, GeoJSON, or HTML**.
4. **5 Native QGIS Processing Toolbox Algorithms (`CoRE Stack STAC & Methodologies`):**
   - `corestack:fetch_stac_layers` — Load STAC layers or a complete Guided Methodology Bundle
   - `corestack:merge_dedup_mws` — Multi-Tehsil MWS deduplicated merge & multi-layer indicator join by `uid`/`mws_id`
   - `corestack:batch_stac_dossier` — Batch point/polygon spatial join & dossier enrichment against STAC layers
   - `corestack:socio_env_stac_synthesis` — SHRUG & Socio-Environmental STAC rollup (extensive sum vs weighted intensive mean) + choropleth
   - `corestack:enrich_location_codes` — Offline pure-Python OLC, DIGIPIN, and `CS-*` handle enrichment

## Installation

1. Open QGIS → **Plugins → Manage and Install Plugins → Install from ZIP**.
2. Select `qgis-corestack-0.1.0.zip` and click **Install Plugin**.
3. Pair optionally with `qgis-digipin-0.1.0.zip` (`DIGIPIN Spatial Grid & Search`) for live dynamic DIGIPIN canvas grid overlays.

## Development, Bootstrapping & Testing

```bash
python3 scripts/build_stac_bootstrap_resources.py
python3 scripts/package_plugin.py
python3 -m unittest discover -s tests -v
```

## Author, License & Data Governance

- **Author:** Amit Kumar (`k.a.m.i.t@protonmail.com`)
- **Plugin code:** GNU Affero General Public License v3.0 or later (**AGPL-3.0-or-later**) — see [LICENSE](LICENSE).
- **CoRE Stack public STAC secondary datasets:** **CC-BY-4.0 / CC-BY-SA-4.0**
- **Community data governance:** Primary community datasets remain owned and governed by respective village Gram Sabhas.
