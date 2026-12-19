"""CoRE Stack Socio-Ecological Domain Meaning & Universal Future-Layer Interpretation Engine (pure stdlib).

Decodes raw CoRE Stack raster pixel values (known & brand-new STAC classification layers)
and wide multi-year vector polygon/line/point attributes — including serialized JSON
water-balance columns, Mission Antyodaya scorecards, Census/ADI trajectories, Drainage lines,
and automatic time-series detection on any brand-new future STAC vector layer.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 1. Canonical CoRE Stack Raster Class Dictionaries & NRM Meanings
# ---------------------------------------------------------------------------

LULC_CLASSES: Dict[int, Dict[str, str]] = {
    1: {
        "name": "Built-up",
        "color": "#ff0000",
        "meaning": "Settlements, roads, and impervious built surfaces (high local runoff; avoid soil-conservation excavation).",
    },
    2: {
        "name": "Kharif Water (Monsoon Only)",
        "color": "#74ccf4",
        "meaning": "Seasonal surface water holding moisture during Kharif monsoon only — dries before winter Rabi; candidate for silt-trap or bund repair.",
    },
    3: {
        "name": "Kharif & Rabi Water",
        "color": "#1ca3ec",
        "meaning": "Two-season surface water body sustaining monsoon and winter Rabi availability — valuable for protective winter irrigation.",
    },
    4: {
        "name": "Perennial Water (Kharif + Rabi + Zaid)",
        "color": "#0f5e9c",
        "meaning": "Year-round surface water persistence — high potential for community drinking security, fisheries, and drought resilience.",
    },
    5: {
        "name": "Cropland (General)",
        "color": "#f1c232",
        "meaning": "Agricultural land active during the agricultural year.",
    },
    6: {
        "name": "Trees & Forest",
        "color": "#38761d",
        "meaning": "Tree canopy / forest cover — protect against fringe degradation and prioritize assisted natural regeneration rather than earthworks.",
    },
    7: {
        "name": "Barren Land",
        "color": "#a9a9a9",
        "meaning": "Exposed rock/soil or degraded fallow — check CLART & slope for recharge trenches, gully plugs, or commons plantation.",
    },
    8: {
        "name": "Single Kharif Cropping",
        "color": "#bad93e",
        "meaning": "Rainfed single-season monsoon crop (fallow in Rabi/Zaid) — strong indicator of winter moisture/irrigation deficit; check farm-pond / water-harvesting potential.",
    },
    9: {
        "name": "Single Non-Kharif Cropping",
        "color": "#f59d22",
        "meaning": "Cropped only in Rabi or Zaid season (often residual moisture, tank-bed, or irrigated winter cropping).",
    },
    10: {
        "name": "Double Cropping",
        "color": "#ff9371",
        "meaning": "Two cropping seasons per year (typically Kharif + Rabi) — sustained by reliable soil moisture or groundwater/canal irrigation.",
    },
    11: {
        "name": "Triple / Annual Cropping",
        "color": "#c95932",
        "meaning": "Intensive year-round or perennial cropping — monitor groundwater well-depth balance and SOGE extraction stage closely.",
    },
    12: {
        "name": "Shrubs & Scrubs",
        "color": "#c7d49c",
        "meaning": "Open scrubland / commons — evaluate ecological value (open natural ecosystem / pastoral commons) before converting; suitable for soil-moisture conservation.",
    },
}

CLART_CLASSES: Dict[int, Dict[str, str]] = {
    1: {
        "name": "Good Recharge",
        "color": "#4ee323",
        "meaning": "Favorable slope, drainage, and lithology for aquifer replenishment — prioritize percolation tanks, recharge shafts, continuous contour trenches (CCTs), and check dams.",
    },
    2: {
        "name": "Moderate Recharge",
        "color": "#f3ff33",
        "meaning": "Moderate groundwater recharge potential — suitable for earthen check dams / nala bunds, farm ponds with recharge pits, and field bunding.",
    },
    3: {
        "name": "Surface Water Harvesting",
        "color": "#f21223",
        "meaning": "Low-permeability zone best suited for surface storage — prioritize farm ponds, village tanks/dohas, and check dams for protective irrigation rather than deep recharge.",
    },
    4: {
        "name": "Regeneration",
        "color": "#b40f7d",
        "meaning": "Degraded upland / slope zone — prioritize assisted natural regeneration (ANR), staggered contour trenches, vegetative barriers, and community grazing governance.",
    },
    5: {
        "name": "High Runoff Zone",
        "color": "#1774de",
        "meaning": "Rapid overland flow & erosion risk — prioritize ridge-to-valley velocity arresters: loose boulder checks (LBCs), gully plugs, and gabion structures.",
    },
}

TERRAIN_CLASSES: Dict[int, Dict[str, str]] = {
    1: {"name": "V-shape River Valleys / Deep Canyons", "color": "#1d3557", "meaning": "Incised drainage valley — check stream order for check dam / stop-dam siting."},
    2: {"name": "Midslope Incised Drainages / Local Valleys", "color": "#457b9d", "meaning": "Drainage convergence zone in plains/midslopes — strong nala-bund / gully-treatment zone."},
    3: {"name": "Upland Incised Drainages / Headwaters", "color": "#2a9d8f", "meaning": "Upper-catchment headwaters — start ridge-to-valley treatment here with LBCs and staggered trenches."},
    4: {"name": "U-shape Valleys", "color": "#4ea8de", "meaning": "Alluvial valley bottom — high potential for groundwater recharge and perennial agriculture."},
    5: {"name": "Broad Flat Areas (Plains)", "color": "#e9c46a", "meaning": "Gentle agricultural plains — suitable for field bunding, farm ponds, and soil-moisture conservation."},
    6: {"name": "Broad Open Slopes", "color": "#f4a261", "meaning": "Mid-slope transition — use contour bunds, trenches, and agroforestry to arrest sheet erosion."},
    7: {"name": "Mesa Tops / Flat Uplands", "color": "#e76f51", "meaning": "Elevated flat plateau — capture rainwater locally before it runs off escarpments."},
    8: {"name": "Upper Slopes", "color": "#d62828", "meaning": "Steeper upper slopes — avoid heavy excavation; prioritize vegetative cover and contour trenches."},
    9: {"name": "Local Ridges / Hilltops in Broad Valleys", "color": "#9b5de5", "meaning": "Local drainage divide — treat upper margins to recharge surrounding valley cropland."},
    10: {"name": "Midslope Drainage Divides", "color": "#7b2cbf", "meaning": "Watershed sub-divide — ideal for ridge-line moisture trapping."},
    11: {"name": "Mountain Tops / High Ridges", "color": "#5a189a", "meaning": "Highest watershed ridge — conserve native vegetation and headwater infiltration."},
}

TREE_GAIN_CLASSES: Dict[int, Dict[str, str]] = {
    1: {"name": "Trees -> Trees (Stable)", "color": "#2d6a4f", "meaning": "Persistent tree cover across comparison period."},
    2: {"name": "Built-up -> Trees", "color": "#52b788", "meaning": "Urban/peri-urban greening."},
    3: {"name": "Farm -> Trees (Agroforestry Gain)", "color": "#74c69d", "meaning": "Transition from cropland to tree cover / orchards / agroforestry."},
    4: {"name": "Barren -> Trees (Restoration Gain)", "color": "#40916c", "meaning": "Successful regeneration or plantation on previously barren land."},
    5: {"name": "Scrubland -> Trees", "color": "#1b4332", "meaning": "Woody canopy densification over scrubland (verify against open-ecosystem conservation)."},
}

TREE_LOSS_CLASSES: Dict[int, Dict[str, str]] = {
    1: {"name": "Trees -> Built-up", "color": "#dc2626", "meaning": "Tree cover cleared for built infrastructure / settlements."},
    2: {"name": "Trees -> Cropland", "color": "#f97316", "meaning": "Forest/tree cover converted to agriculture."},
    3: {"name": "Trees -> Barren", "color": "#991b1b", "meaning": "Severe deforestation / clearing to bare land — high restoration priority."},
    4: {"name": "Trees -> Scrubland", "color": "#eab308", "meaning": "Canopy thinning / forest degradation to scrub."},
}

CROP_REDUCTION_CLASSES: Dict[int, Dict[str, str]] = {
    1: {"name": "Farm -> Barren", "color": "#b91c1c", "meaning": "Agricultural abandonment or severe land degradation to barren land."},
    2: {"name": "Farm -> Scrubland", "color": "#f59e0b", "meaning": "Cropland left fallow / reverting to scrub (check water stress or labor migration)."},
    3: {"name": "Farm -> Built-up", "color": "#7c3aed", "meaning": "Permanent loss of farmland to built-up expansion."},
}

RESTORATION_CLASSES: Dict[int, Dict[str, str]] = {
    1: {"name": "High Restoration Opportunity", "color": "#15803d", "meaning": "Strong ecological and landscape suitability for forest/landscape restoration."},
    2: {"name": "Moderate Restoration Opportunity", "color": "#65a30d", "meaning": "Suitable for agroforestry, silvipasture, or assisted regeneration."},
    3: {"name": "Low / Constrained", "color": "#ca8a04", "meaning": "Requires local ground-truthing for tenure, soil depth, and moisture constraints."},
}

_YEAR_4_RE = re.compile(r"(20\d{2})")
_FORTNIGHT_DATE_RE = re.compile(r"^(20\d{2})-(\d{2})-(\d{2})$")
_ANNUAL_PAIR_RE = re.compile(r"^(20\d{2})_(20\d{2})$")


def infer_corestack_layer_key(
    layer_name: str,
    field_names: Optional[Sequence[str]] = None,
    custom_key: str = "",
) -> str:
    """Identify the canonical CoRE Stack layer key from custom property, schema fields, or layer title."""
    if custom_key:
        return custom_key.strip()
    ln = (layer_name or "").lower().replace("-", "_").replace(" ", "_")
    fields = {f.lower() for f in (field_names or ())}

    # Schema-based detection for vectors (works even if user renamed the layer in QGIS!)
    if fields:
        if "upstream" in fields and "downstream" in fields and "uid" in fields:
            return "mws_connectivity_vector"
        if any(_FORTNIGHT_DATE_RE.match(f) for f in fields) and "uid" in fields:
            return "water_balance_fortnightly_vector"
        if ("net2017_22" in fields or "net2020_25" in fields or "weighted_avg_yeild" in fields) and "uid" in fields:
            return "change_in_well_depth_vector"
        if any(f.startswith("drlb_") or f.startswith("drysp_") or f.startswith("w_sev_") for f in fields):
            return "drought_frequency_vector"
        if any(f.startswith("se_mo_") for f in fields) and any(f.startswith("mild_") for f in fields):
            return "drought_causality_vector"
        if "ba_id" in fields or any(f.startswith("krz_17") or f.startswith("kr_20") or f.startswith("k_21-") for f in fields):
            return "surface_water_bodies_vector"
        if "built-up_area_2017" in fields or "tree_forest_area_2017" in fields:
            return "land_use_land_cover_vector"
        if any(f.startswith("single_kharif_cropped_area_") or f.startswith("cropping_intensity_") for f in fields):
            return "cropping_intensity_vector"
        if "terrainclusters" in fields or ("plain_area" in fields and "ridge_area" in fields):
            return "terrain_vector"
        if "principal_" in fields or "lithology_" in fields or "total_weighted_yield" in fields:
            return "aquifer_vector"
        if "sgw_dev_pe" in fields or "pct_area_soge" in fields or "agwd_irr" in fields:
            return "stage_of_groundwater_extraction_vector"
        if "work_code" in fields or "workcategory" in fields or "total_persondays" in fields:
            return "nrega_vector"
        if "order" in fields and ("stream_typ" in fields or "start_node" in fields or "end_node" in fields):
            return "drainage_lines_vector"
        if (
            "antyodaya_status" in fields
            or "institutionalization_cat_cluster" in fields
            or "institutionalization_cat_value" in fields
            or "shg_pen_feat_value" in fields
            or any(f.endswith("_cat_cluster") for f in fields)
        ):
            return "antyodaya_2020_vector"
        if "vill_name" in fields or "village_name" in fields or "adi_2019" in fields or "tot_p" in fields or "f_lit" in fields:
            return "admin_boundaries_vector"

    # Name-based detection (especially for rasters)
    patterns = (
        ("clart", "clart_raster"),
        ("land_use_land_cover", "land_use_land_cover_raster"),
        ("lulc", "land_use_land_cover_raster"),
        ("terrain_cluster", "terrain_vector"),
        ("terrain", "terrain_raster"),
        ("slope_percentage", "slope_percentage_raster"),
        ("slope", "slope_percentage_raster"),
        ("natural_depression", "natural_depressions_raster"),
        ("distance_to_upstream_drainage", "distance_to_upstream_drainage_line_raster"),
        ("catchment_area", "catchment_area_singleflow_raster"),
        ("stream_order", "stream_order_raster"),
        ("tree_cover_gain", "change_tree_cover_gain_raster"),
        ("afforestation", "change_tree_cover_gain_raster"),
        ("tree_cover_loss", "change_tree_cover_loss_raster"),
        ("deforestation", "change_tree_cover_loss_raster"),
        ("cropping_reduction", "change_cropping_reduction_raster"),
        ("degradation", "change_cropping_reduction_raster"),
        ("tree_canopy_cover_density", "tree_canopy_cover_density_raster"),
        ("ccd_raster", "tree_canopy_cover_density_raster"),
        ("tree_canopy_height", "tree_canopy_height_raster"),
        ("ch_raster", "tree_canopy_height_raster"),
        ("site_suitability", "site_suitability_raster"),
        ("restoration", "wri_restoration_raster"),
        ("soil_health_raster_oc", "soil_health_raster_OC"),
        ("soil_health_raster_n", "soil_health_raster_N"),
        ("soil_health_raster_p", "soil_health_raster_P"),
        ("soil_health_raster_k", "soil_health_raster_K"),
        ("dem", "dem_raster"),
        ("drainage", "drainage_lines_vector"),
        ("antyodaya", "antyodaya_2020_vector"),
    )
    for token, key in patterns:
        if token in ln:
            return key
    return ln


def extract_year_from_layer_name(layer_name: str, custom_year: str = "") -> Optional[str]:
    if custom_year:
        return custom_year
    matches = _YEAR_4_RE.findall(layer_name or "")
    return matches[-1] if matches else None


def interpret_raster_value(
    layer_key: str,
    raw_value: float,
    *,
    renderer_label: str = "",
    renderer_color: str = "",
    stac_classes: Optional[Sequence[Dict[str, Any]]] = None,
    stac_description: str = "",
) -> Dict[str, Any]:
    """Decode a raster pixel value into class name, swatch hex color, physical unit, and NRM meaning.

    Works seamlessly for both canonical CoRE Stack layers AND brand-new future STAC rasters
    by reading live `stac_classes` (`classification:classes`) and `renderer_label`/`stac_description`.
    """
    val = float(raw_value)
    ival = int(round(val))
    lk = (layer_key or "").lower()

    def _from_dict(table: Dict[int, Dict[str, str]]) -> Optional[Dict[str, Any]]:
        if ival in table:
            entry = table[ival]
            return {
                "layer_key": layer_key,
                "raw_value": ival,
                "display_value": f"Class {ival}: {renderer_label or entry['name']}",
                "class_name": renderer_label or entry["name"],
                "color": renderer_color or entry["color"],
                "unit": "",
                "meaning": entry["meaning"],
                "categorical": True,
            }
        return None

    if "clart" in lk:
        res = _from_dict(CLART_CLASSES)
        if res:
            return res
    elif "land_use_land_cover" in lk or "lulc" in lk:
        res = _from_dict(LULC_CLASSES)
        if res:
            return res
    elif "terrain" in lk:
        res = _from_dict(TERRAIN_CLASSES)
        if res:
            return res
    elif "tree_cover_gain" in lk or "afforestation" in lk:
        res = _from_dict(TREE_GAIN_CLASSES)
        if res:
            return res
    elif "tree_cover_loss" in lk or "deforestation" in lk:
        res = _from_dict(TREE_LOSS_CLASSES)
        if res:
            return res
    elif "cropping_reduction" in lk or "degradation" in lk:
        res = _from_dict(CROP_REDUCTION_CLASSES)
        if res:
            return res
    elif "restoration" in lk or "site_suitability" in lk:
        res = _from_dict(RESTORATION_CLASSES)
        if res:
            return res

    # Continuous & ordinal CoRE Stack physical rasters
    if "slope" in lk:
        if val < 3.0:
            band, col, meaning = "Very Gentle (<3%)", "#22c55e", "Ideal for farm ponds, percolation tanks, and field bunds."
        elif val < 8.0:
            band, col, meaning = "Gentle (3–8%)", "#84cc16", "Suitable for contour bunds, farm ponds, and earthen check dams."
        elif val < 15.0:
            band, col, meaning = "Moderate (8–15%)", "#f59e0b", "Use staggered contour trenches, vegetative barriers, and loose boulder checks."
        elif val < 30.0:
            band, col, meaning = "Steep (15–30%)", "#ea580c", "High erosion risk — avoid deep ponds; focus on gully plugs and assisted regeneration."
        else:
            band, col, meaning = "Very Steep (>30%)", "#dc2626", "Protect natural vegetation and headwater stability."
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 2),
            "display_value": f"{val:.1f}% ({band})",
            "class_name": band,
            "color": renderer_color or col,
            "unit": "%",
            "meaning": meaning,
            "categorical": False,
        }

    if "stream_order" in lk:
        if ival <= 2:
            meaning = "Headwater / 1st–2nd order stream — suitable for loose boulder checks, gully plugs, and small recharge structures."
        elif ival <= 4:
            meaning = "Mid-order stream (3rd–4th) — prime candidate for check dams / nala bunds (verify bank stability & catchment)."
        else:
            meaning = "Major stream/river (5th+ order) — high peak discharge; requires engineered hydraulic assessment."
        return {
            "layer_key": layer_key,
            "raw_value": ival,
            "display_value": f"Strahler Order {ival}",
            "class_name": f"Order {ival}",
            "color": renderer_color or "#0284c7",
            "unit": "order",
            "meaning": meaning,
            "categorical": True,
        }

    if "distance_to_upstream_drainage" in lk:
        meaning = (
            "Very close to drainage line (<150 m) — high runoff access for check dams or off-stream recharge."
            if val < 150.0
            else "Upland / interfluve distance from drainage — favor in-situ moisture conservation (bunding / trenches)."
        )
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} m",
            "class_name": f"{val:.0f} m",
            "color": renderer_color or "#0ea5e9",
            "unit": "m",
            "meaning": meaning,
            "categorical": False,
        }

    if "soil_health_raster_oc" in lk:
        rating = "Low (<0.5%)" if val < 0.5 else ("Medium (0.5–0.75%)" if val <= 0.75 else "High (>0.75%)")
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 3),
            "display_value": f"{val:.2f}% Organic Carbon ({rating})",
            "class_name": rating,
            "color": renderer_color or "#854d0e",
            "unit": "%",
            "meaning": "Soil Organic Carbon (SOC) governs moisture retention and fertility; low SOC responds strongly to mulching, compost, and agroforestry.",
            "categorical": False,
        }

    if "soil_health_raster_n" in lk:
        rating = "Low (<280)" if val < 280 else ("Medium (280–560)" if val <= 560 else "High (>560)")
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} kg/ha Nitrogen ({rating})",
            "class_name": rating,
            "color": renderer_color or "#15803d",
            "unit": "kg/ha",
            "meaning": "Available soil Nitrogen rating per Indian Soil Health Card thresholds.",
            "categorical": False,
        }

    if "soil_health_raster_p" in lk:
        rating = "Low (<10)" if val < 10 else ("Medium (10–25)" if val <= 25 else "High (>25)")
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} kg/ha Phosphorus ({rating})",
            "class_name": rating,
            "color": renderer_color or "#7c3aed",
            "unit": "kg/ha",
            "meaning": "Available soil Phosphorus rating per Indian Soil Health Card thresholds.",
            "categorical": False,
        }

    if "soil_health_raster_k" in lk:
        rating = "Low (<108)" if val < 108 else ("Medium (108–280)" if val <= 280 else "High (>280)")
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} kg/ha Potassium ({rating})",
            "class_name": rating,
            "color": renderer_color or "#b45309",
            "unit": "kg/ha",
            "meaning": "Available soil Potassium rating per Indian Soil Health Card thresholds.",
            "categorical": False,
        }

    if "tree_canopy_cover_density" in lk or "ccd" in lk:
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f}% Canopy Cover",
            "class_name": f"{val:.0f}%",
            "color": renderer_color or "#166534",
            "unit": "%",
            "meaning": "Estimated woody tree canopy cover density (25 m).",
            "categorical": False,
        }

    if "tree_canopy_height" in lk or "ch_raster" in lk:
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} m Canopy Height",
            "class_name": f"{val:.1f} m",
            "color": renderer_color or "#15803d",
            "unit": "m",
            "meaning": "Estimated vertical tree canopy height (25 m).",
            "categorical": False,
        }

    if "dem" in lk:
        return {
            "layer_key": layer_key,
            "raw_value": round(val, 1),
            "display_value": f"{val:.1f} m elevation",
            "class_name": f"{val:.1f} m",
            "color": renderer_color or "#64748b",
            "unit": "m",
            "meaning": "FABDEM bare-earth terrain elevation above sea level.",
            "categorical": False,
        }

    # Universal future STAC raster support: decode directly from STAC classification:classes!
    if stac_classes:
        for entry in stac_classes:
            try:
                if int(round(float(entry.get("value")))) == ival:
                    cname = str(entry.get("description") or entry.get("name") or f"Class {ival}").replace("_", " ").strip()
                    col_raw = str(entry.get("color_hint") or "").lstrip("#")
                    col_hex = f"#{col_raw}" if len(col_raw) in (3, 6) else (renderer_color or "#475569")
                    short_desc = (stac_description or "").strip().split("\n")[0][:180]
                    return {
                        "layer_key": layer_key,
                        "raw_value": ival,
                        "display_value": f"Class {ival}: {renderer_label or cname}",
                        "class_name": renderer_label or cname,
                        "color": renderer_color or col_hex,
                        "unit": "",
                        "meaning": short_desc,
                        "categorical": True,
                    }
            except (TypeError, ValueError):
                continue

    # Generic fallback using live QGIS renderer label/color + STAC description
    disp = f"{renderer_label} ({val:g})" if renderer_label else f"{val:g}"
    short_desc = (stac_description or "").strip().split("\n")[0][:180]
    return {
        "layer_key": layer_key,
        "raw_value": round(val, 4),
        "display_value": disp,
        "class_name": renderer_label or f"{val:g}",
        "color": renderer_color or "#475569",
        "unit": "",
        "meaning": short_desc,
        "categorical": bool(renderer_label),
    }


def build_pixel_trajectory(samples_by_year: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize multi-year pixel samples (e.g. LULC 2017..2024) into a concise trajectory."""
    ordered_years = sorted(samples_by_year.keys())
    if len(ordered_years) < 2:
        return {"has_trajectory": False, "years": ordered_years}

    steps = []
    values = []
    for yr in ordered_years:
        s = samples_by_year[yr]
        steps.append((yr, s["class_name"], s["color"]))
        if isinstance(s.get("raw_value"), (int, float)):
            values.append(float(s["raw_value"]))

    first_cls = steps[0][1]
    last_cls = steps[-1][1]
    changed = any(c != first_cls for _, c, _ in steps)
    summary = (
        f"Changed from {first_cls} ({ordered_years[0]}) -> {last_cls} ({ordered_years[-1]})"
        if changed
        else f"Stable as {first_cls} across {ordered_years[0]}–{ordered_years[-1]}"
    )
    return {
        "has_trajectory": True,
        "years": ordered_years,
        "steps": steps,
        "values": values,
        "changed": changed,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# 2. Vector Feature Domain Decoders (Turning Wide & JSON Tables into Meaning)
# ---------------------------------------------------------------------------

def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _parse_wb_period_cell(val: Any) -> Optional[Dict[str, Optional[float]]]:
    """Parse either a numeric scalar OR a CoRE Stack serialized JSON water-balance cell."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return {"WellDepth": f, "DeltaG": f, "G": None, "Precipitation": None, "RunOff": None, "ET": None} if math.isfinite(f) else None
    if isinstance(val, dict):
        obj = val
    elif isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
            except Exception:
                return None
        else:
            fv = _to_float(s)
            return {"WellDepth": fv, "DeltaG": fv, "G": None, "Precipitation": None, "RunOff": None, "ET": None} if fv is not None else None
    else:
        return None

    if not isinstance(obj, dict):
        return None
    out = {
        "Precipitation": _to_float(obj.get("Precipitation") or obj.get("precipitation")),
        "RunOff": _to_float(obj.get("RunOff") or obj.get("runoff") or obj.get("Runoff")),
        "ET": _to_float(obj.get("ET") or obj.get("et")),
        "DeltaG": _to_float(obj.get("DeltaG") or obj.get("delta_g")),
        "G": _to_float(obj.get("G") or obj.get("g")),
        "WellDepth": _to_float(obj.get("WellDepth") or obj.get("well_depth")),
    }
    if all(v is None for v in out.values()):
        return None
    return out


def decode_water_balance_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode annual well-depth change OR 200+ col fortnightly JSON water-balance vectors."""
    uid = str(props.get("uid") or props.get("UID") or props.get("mws_id") or "")
    area_ha = _to_float(props.get("area_in_ha"))
    specific_yield = _to_float(props.get("weighted_avg_yeild"))

    # 1. Annual water-balance columns: 2017_2018 .. 2029_2030 (scalar OR JSON budget dicts)
    annual_series: List[Tuple[str, float]] = []
    annual_budget_rows: List[Dict[str, Any]] = []
    annual_metric_unit = "m"
    for k, v in props.items():
        if _ANNUAL_PAIR_RE.match(str(k)):
            parsed = _parse_wb_period_cell(v)
            if parsed is None:
                continue
            metric_val = parsed["WellDepth"] if parsed["WellDepth"] is not None else parsed["DeltaG"]
            if parsed["WellDepth"] is None and parsed["DeltaG"] is not None:
                annual_metric_unit = "mm"
            if metric_val is not None:
                annual_series.append((str(k), round(metric_val, 3)))
            if any(parsed[f] is not None for f in ("Precipitation", "RunOff", "ET")):
                annual_budget_rows.append(
                    {
                        "year": str(k).replace("_", "-"),
                        "precip_mm": parsed["Precipitation"],
                        "runoff_mm": parsed["RunOff"],
                        "et_mm": parsed["ET"],
                        "delta_g_mm": parsed["DeltaG"],
                        "well_depth_m": parsed["WellDepth"],
                    }
                )
    annual_series.sort(key=lambda pair: pair[0])
    annual_budget_rows.sort(key=lambda r: r["year"])

    # Latest 5-year net well-depth column (Net2021_26 .. Net2017_22)
    net_label = ""
    net_val: Optional[float] = None
    net_candidates = sorted(
        [str(k) for k in props.keys() if re.match(r"^Net20\d{2}_\d{2}$", str(k))],
        reverse=True,
    )
    for nk in net_candidates or ("Net2020_25", "Net2019_24", "Net2018_23", "Net2017_22"):
        fv = _to_float(props.get(nk))
        if fv is not None:
            net_label, net_val = nk, fv
            break

    # 2. Fortnightly columns (YYYY-MM-DD): parse both JSON dicts and numeric scalars
    fortnightly: List[Tuple[str, float]] = []
    cumulative_g_series: List[Tuple[str, float]] = []
    monsoon_vals: List[float] = []
    dry_vals: List[float] = []
    for k, v in props.items():
        m = _FORTNIGHT_DATE_RE.match(str(k))
        if m:
            parsed = _parse_wb_period_cell(v)
            if parsed is None:
                continue
            dg = parsed["DeltaG"]
            cg = parsed["G"]
            if dg is not None:
                fortnightly.append((str(k), round(dg, 2)))
                month = int(m.group(2))
                if 6 <= month <= 10:
                    monsoon_vals.append(dg)
                else:
                    dry_vals.append(dg)
            if cg is not None:
                cumulative_g_series.append((str(k), round(cg, 2)))
    fortnightly.sort(key=lambda pair: pair[0])
    cumulative_g_series.sort(key=lambda pair: pair[0])

    verdict = "Balanced groundwater storage."
    stress_flag = False
    if net_val is not None:
        if net_val < -5.0:
            verdict = (
                f"Severe groundwater decline ({net_label}: {net_val:+.2f} m) — extraction far exceeds "
                "monsoon recharge; prioritize percolation tanks, recharge shafts & groundwater demand governance."
            )
            stress_flag = True
        elif net_val < -1.0:
            verdict = (
                f"Moderate groundwater decline ({net_label}: {net_val:+.2f} m) — declining net well depth; "
                "prioritize recharge structures & water-efficient cropping."
            )
            stress_flag = True
        elif net_val > 1.0:
            verdict = f"Positive net storage trend ({net_label}: {net_val:+.2f} m) — stable/recovering aquifer balance."
        else:
            verdict = f"Near-neutral storage ({net_label}: {net_val:+.2f} m) — sensitive to dry monsoon years."
    elif fortnightly:
        mean_monsoon = sum(monsoon_vals) / len(monsoon_vals) if monsoon_vals else 0.0
        mean_dry = sum(dry_vals) / len(dry_vals) if dry_vals else 0.0
        latest_cum_g = cumulative_g_series[-1][1] if cumulative_g_series else sum(v for _, v in fortnightly)
        verdict = (
            f"Fortnightly water balance ({fortnightly[0][0][:4]}–{fortnightly[-1][0][:4]}, {len(fortnightly)} fortnights): "
            f"avg monsoon ΔG = {mean_monsoon:+.1f} mm, avg dry-season ΔG = {mean_dry:+.1f} mm, "
            f"latest cumulative storage G = {latest_cum_g:+.1f} mm."
        )
        stress_flag = latest_cum_g < -50.0

    return {
        "kind": "water_balance",
        "uid": uid,
        "area_ha": area_ha,
        "specific_yield": specific_yield,
        "annual_series": annual_series,
        "annual_metric_unit": annual_metric_unit,
        "annual_budget_rows": annual_budget_rows,
        "net_label": net_label,
        "net_value": net_val,
        "fortnightly_series": fortnightly,
        "cumulative_g_series": cumulative_g_series,
        "stress_flag": stress_flag,
        "verdict": verdict,
    }


def decode_lulc_and_cropping_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode multi-year 103-col LULC vector or 61-col Cropping Intensity vector."""
    years = sorted(
        {
            m.group(1)
            for k in props.keys()
            for m in [re.search(r"_(20\d{2})$", str(k))]
            if m
        }
    )
    area_ha = _to_float(props.get("area_in_ha")) or 0.0
    ci_series: List[Tuple[str, float]] = []
    latest_breakdown: List[Tuple[str, float, float, str]] = []
    single_kharif_share_pct: Optional[float] = None
    latest_yr = years[-1] if years else ""

    for yr in years:
        sk = _to_float(props.get(f"single_kharif_cropped_area_{yr}")) or 0.0
        snk = _to_float(props.get(f"single_non_kharif_cropped_area_{yr}")) or 0.0
        dbl = _to_float(props.get(f"doubly_cropped_area_{yr}")) or 0.0
        trp = _to_float(props.get(f"triply_cropped_area_{yr}")) or 0.0
        total_crop = sk + snk + dbl + trp

        # Prefer CoRE Stack's precomputed cropping_intensity_YYYY when present (captures <1.0 fallow drops!)
        precomputed_ci = _to_float(props.get(f"cropping_intensity_{yr}"))
        if precomputed_ci is not None and precomputed_ci >= 0:
            ci_series.append((yr, round(precomputed_ci, 2)))
        elif total_crop > 0:
            ci = (sk + snk + 2.0 * dbl + 3.0 * trp) / total_crop
            ci_series.append((yr, round(ci, 2)))

        if yr == latest_yr and total_crop > 0:
            single_kharif_share_pct = round(100.0 * sk / total_crop, 1)

    if latest_yr:
        cat_specs = (
            ("Single Kharif", f"single_kharif_cropped_area_{latest_yr}", "#bad93e"),
            ("Double Cropped", f"doubly_cropped_area_{latest_yr}", "#ff9371"),
            ("Triple Cropped", f"triply_cropped_area_{latest_yr}", "#c95932"),
            ("Single Non-Kharif", f"single_non_kharif_cropped_area_{latest_yr}", "#f59d22"),
            ("Trees & Forest", f"tree_forest_area_{latest_yr}", "#38761d"),
            ("Shrubs & Scrubs", f"shrub_scrub_area_{latest_yr}", "#c7d49c"),
            ("Barren Land", f"barrenlands_area_{latest_yr}", "#a9a9a9"),
            ("Built-up", f"built-up_area_{latest_yr}", "#ef4444"),
            ("Perennial Water", f"krz_water_area_{latest_yr}", "#0f5e9c"),
            ("Kharif+Rabi Water", f"kr_water_area_{latest_yr}", "#1ca3ec"),
        )
        raw_rows = [(lbl, _to_float(props.get(col)) or 0.0, col_hex) for lbl, col, col_hex in cat_specs if col in props]
        denom = area_ha if area_ha > 0 else sum(v for _, v, _ in raw_rows)
        if denom > 0:
            for lbl, ha_val, col_hex in sorted(raw_rows, key=lambda r: -r[1]):
                if ha_val > 0.05:
                    latest_breakdown.append((lbl, ha_val, 100.0 * ha_val / denom, col_hex))

    verdict = ""
    if ci_series:
        ci_start, ci_end = ci_series[0], ci_series[-1]
        delta_ci = ci_end[1] - ci_start[1]
        verdict = f"Cropping Intensity {ci_end[0]}: {ci_end[1]:.2f} (change since {ci_start[0]}: {delta_ci:+.2f})."
        if single_kharif_share_pct is not None and single_kharif_share_pct >= 65.0:
            verdict += f" {single_kharif_share_pct:.0f}% of cropland is Single-Kharif rainfed — high potential for protective Rabi irrigation via farm ponds / check dams."
    return {
        "kind": "lulc_cropping",
        "years": years,
        "latest_year": latest_yr,
        "ci_series": ci_series,
        "single_kharif_share_pct": single_kharif_share_pct,
        "latest_breakdown": latest_breakdown[:8],
        "verdict": verdict,
    }


def decode_drought_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode drought frequency (drlb_*, drysp_*, w_sev_*) or causality (se_mo_*, mild_*)."""
    timeline: List[Tuple[str, str]] = []
    severe_mod_years = 0
    max_dryspell = 0

    years = sorted(
        {
            m.group(1)
            for k in props.keys()
            for m in [re.search(r"_(20\d{2})$", str(k))]
            if m
        }
    )
    for yr in years:
        lbl = props.get(f"drlb_{yr}")
        dry = _to_float(props.get(f"drysp_{yr}"))
        sev_wks = _to_float(props.get(f"w_sev_{yr}"))
        se_mo = _to_float(props.get(f"se_mo_{yr}"))
        mild = _to_float(props.get(f"mild_{yr}"))
        if dry is not None:
            max_dryspell = max(max_dryspell, int(dry))

        status = ""
        if lbl not in (None, ""):
            status = str(lbl).strip()
        elif sev_wks is not None and sev_wks > 0:
            status = f"Severe ({int(sev_wks)}w)"
        elif se_mo is not None and se_mo > 0:
            status = "Mod/Severe"
        elif mild is not None and mild > 0:
            status = "Mild"
        elif f"drlb_{yr}" in props or f"se_mo_{yr}" in props:
            status = "Normal"

        if status:
            timeline.append((yr, status))
            sl = status.lower()
            if "sev" in sl or "mod" in sl:
                severe_mod_years += 1

    stress = severe_mod_years >= 2 or max_dryspell >= 4
    verdict = (
        f"Recurring drought stress: {severe_mod_years} Moderate/Severe year(s)"
        + (f", max dryspell {max_dryspell} weeks." if max_dryspell else ".")
        if stress
        else f"Low-to-moderate drought incidence ({severe_mod_years} Moderate/Severe year(s))."
    )
    return {
        "kind": "drought",
        "timeline": timeline,
        "severe_mod_years": severe_mod_years,
        "max_dryspell": max_dryspell,
        "stress_flag": stress,
        "verdict": verdict,
    }


def decode_waterbody_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode surface_water_bodies_vector seasonal persistence (K / KR / KRZ) & Census metadata."""
    wb_id = str(props.get("ba_id") or props.get("id") or "")
    raw_cat = props.get("category_sq_m")
    max_area_sqm = _to_float(raw_cat)
    area_category = str(raw_cat).strip() if raw_cat not in (None, "", "NA") else ""
    seasons: List[Tuple[str, float, float, float]] = []

    yr_tags = sorted(
        {
            m.group(1)
            for k in props.keys()
            for m in [re.match(r"^(?:k|kr|krz|area)_(\d{2}-\d{2})$", str(k))]
            if m
        }
    )
    for tag in yr_tags:
        k_v = _to_float(props.get(f"k_{tag}")) or 0.0
        kr_v = _to_float(props.get(f"kr_{tag}")) or 0.0
        krz_v = _to_float(props.get(f"krz_{tag}")) or 0.0
        seasons.append((f"20{tag}", k_v, kr_v, krz_v))

    rejuv_priority = False
    bits: List[str] = []
    if area_category:
        bits.append(f"Size class: {area_category} m²")
    nature = str(props.get("water_body_nature_name") or "").strip()
    owner = str(props.get("water_body_ownership_name") or "").strip()
    if nature and nature.upper() != "NA":
        bits.append(f"Type: {nature}")
    if owner and owner.upper() != "NA":
        bits.append(f"Ownership: {owner}")

    status_note = "Surface waterbody mapped."
    if seasons:
        avg_k = sum(s[1] for s in seasons) / len(seasons)
        avg_kr = sum(s[2] for s in seasons) / len(seasons)
        avg_krz = sum(s[3] for s in seasons) / len(seasons)
        if avg_k == 0 and avg_kr == 0 and avg_krz == 0:
            rejuv_priority = True
            status_note = "Dry/silted waterbody across recent monitoring years — verify encroachment/siltation for restoration."
        elif avg_krz > 0.2 * max(avg_k, 0.01):
            status_note = f"Perennial / near-perennial waterbody across {len(seasons)} years — strong fishery & year-round community water asset."
        elif avg_k > 0 and avg_kr < 0.35 * avg_k:
            rejuv_priority = True
            status_note = "Seasonal monsoon pond that dries quickly after Kharif (<35% Rabi persistence) — high-priority candidate for desiltation, feeder-channel clearance & bund strengthening."
        else:
            status_note = "Two-season waterbody (holds water through Kharif & Rabi) — valuable for protective Rabi irrigation."

    bits.append(status_note)
    return {
        "kind": "waterbody",
        "wb_id": wb_id,
        "max_area_sqm": max_area_sqm,
        "area_category": area_category,
        "seasons": seasons,
        "rejuvenation_priority": rejuv_priority,
        "verdict": " · ".join(bits),
    }


def decode_aquifer_and_soge_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode Aquifer lithology/yield and Stage of Groundwater Extraction (SOGE)."""
    principal = str(props.get("Principal_") or props.get("Major_Aqui") or props.get("Major_Aq_1") or "").strip()
    lithology = str(props.get("Lithology_") or "").strip()
    zone_m = _to_float(props.get("zone_m"))
    sp_yield = _to_float(props.get("total_weighted_yield") or props.get("yeild__"))
    recommended = str(props.get("Recommende") or "").strip()
    soge_class = str(props.get("class") or props.get("class_name") or "").strip()
    soge_pct = _to_float(props.get("sgw_dev_pe"))

    bits = []
    if principal:
        bits.append(f"Principal Aquifer: {principal}")
    if lithology:
        bits.append(f"Lithology: {lithology}")
    if zone_m is not None:
        bits.append(f"Weathered zone: {zone_m:.1f} m")
    if sp_yield is not None:
        bits.append(f"Specific yield: {sp_yield:.2f}%")
    if soge_class:
        soge_str = f"Groundwater Extraction Stage (SOGE): {soge_class}"
        if soge_pct is not None:
            soge_str += f" ({soge_pct:.1f}%)"
        bits.append(soge_str)
    if recommended:
        bits.append(f"Recommended management: {recommended}")

    stress = bool(soge_class and soge_class.lower() not in ("safe", ""))
    return {
        "kind": "aquifer_soge",
        "principal": principal,
        "lithology": lithology,
        "zone_m": zone_m,
        "specific_yield": sp_yield,
        "soge_class": soge_class,
        "soge_pct": soge_pct,
        "recommended": recommended,
        "stress_flag": stress,
        "verdict": " · ".join(bits) if bits else "Hydrogeological layer matched.",
    }


def decode_terrain_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    cluster = str(props.get("terrainClusters") or "").strip()
    area = _to_float(props.get("area_in_ha")) or 0.0
    parts = [
        ("Plains", _to_float(props.get("plain_area")) or 0.0, "#e9c46a"),
        ("Valleys", _to_float(props.get("valley_area")) or 0.0, "#457b9d"),
        ("Slopy", _to_float(props.get("slopy_area")) or 0.0, "#f4a261"),
        ("Hill Slopes", _to_float(props.get("hill_slopes_area")) or 0.0, "#e76f51"),
        ("Ridges", _to_float(props.get("ridge_area")) or 0.0, "#7b2cbf"),
    ]
    denom = area if area > 0 else sum(v for _, v, _ in parts)
    bars = [(lbl, v, 100.0 * v / denom, col) for lbl, v, col in parts if denom > 0 and v > 0.05]
    return {
        "kind": "terrain",
        "cluster": cluster,
        "bars": bars,
        "verdict": f"Terrain archetype: {cluster}." if cluster else "Terrain cluster breakdown.",
    }


def decode_antyodaya_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode Mission Antyodaya 2020 225-287 col village development scorecard & SHG mobilization."""
    vname = str(props.get("village_name") or props.get("vill_name") or props.get("gp_name") or "").strip()
    tehsil = str(props.get("tehsil_name") or props.get("TEHSIL") or "").strip()
    status = str(props.get("antyodaya_status") or "").strip()

    cluster_colors = {"high": "#16a34a", "medium": "#f59e0b", "low": "#dc2626"}
    bars: List[Tuple[str, float, float, str]] = []
    low_dims: List[str] = []

    for k, v in props.items():
        kl = str(k).lower()
        if kl.endswith("_cat_value"):
            fv = _to_float(v)
            if fv is None:
                continue
            prefix = kl[: -len("_cat_value")]
            cluster_lbl = str(props.get(f"{prefix}_cat_cluster") or "").strip()
            pct = fv * 100.0 if 0.0 <= fv <= 1.0 else max(0.0, min(100.0, fv))
            col = cluster_colors.get(cluster_lbl.lower(), "#0f766e")
            nice = prefix.replace("_", " ").title()
            if cluster_lbl:
                nice = f"{nice} ({cluster_lbl})"
                if cluster_lbl.lower() == "low":
                    low_dims.append(prefix.replace("_", " ").title())
            bars.append((nice, round(pct, 1), round(pct, 1), col))

    bars.sort(key=lambda r: r[2])  # lowest-scoring needs first!

    hhd = _to_float(props.get("total_hhd"))
    shg_hhd = _to_float(props.get("total_hhd_mobilized_into_shg"))
    total_shg = _to_float(props.get("total_shg"))

    bits: List[str] = []
    if vname:
        bits.append(f"Village: {vname}" + (f" ({tehsil})" if tehsil else ""))
    if status and "no village" in status.lower() and not bars:
        bits.append(f"Mission Antyodaya status: {status}")
    if hhd is not None:
        shg_note = f" ({int(shg_hhd):,} in SHGs, {100.0 * shg_hhd / hhd:.0f}%)" if (shg_hhd is not None and hhd > 0) else ""
        bits.append(f"Households: {int(hhd):,}{shg_note}")
    if total_shg is not None:
        bits.append(f"SHGs: {int(total_shg):,}")
    if low_dims:
        bits.append(f"Priority welfare gaps (Low): {', '.join(low_dims[:4])}")

    return {
        "kind": "antyodaya",
        "village_name": vname,
        "bars": bars[:10],
        "low_dimensions": low_dims,
        "verdict": " · ".join(bits) if bits else "Mission Antyodaya 2020 village record.",
    }


def decode_village_antyodaya_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode Admin/Village boundaries with Census 2011 demographics & 2001->2011->2019 ADI trend."""
    vname = str(props.get("vill_name") or props.get("village_name") or props.get("gp_name") or "").strip()
    pop = _to_float(props.get("TOT_P") or props.get("tot_p"))
    hh = _to_float(props.get("No_HH") or props.get("no_hh"))
    sc = _to_float(props.get("P_SC") or props.get("p_sc"))
    st = _to_float(props.get("P_ST") or props.get("p_st"))
    lit = _to_float(props.get("P_LIT") or props.get("p_lit"))
    if lit is None:
        fl = _to_float(props.get("F_LIT") or props.get("f_lit"))
        ml = _to_float(props.get("M_LIT") or props.get("m_lit"))
        if fl is not None and ml is not None:
            lit = fl + ml
    if pop is None and lit is not None:
        fi = _to_float(props.get("F_ILL") or props.get("f_ill")) or 0.0
        mi = _to_float(props.get("M_ILL") or props.get("m_ill")) or 0.0
        if fi + mi > 0:
            pop = lit + fi + mi

    adi_series: List[Tuple[str, float]] = []
    for yr in ("2001", "2011", "2019"):
        av = _to_float(props.get(f"ADI_{yr}") or props.get(f"adi_{yr}"))
        if av is not None:
            adi_series.append((yr, av))

    bits = []
    if vname:
        bits.append(f"Village: {vname}")
    if pop is not None:
        bits.append(f"Population: {int(pop):,}")
    if hh is not None:
        bits.append(f"Households: {int(hh):,}")
    if pop and pop > 0:
        if sc is not None:
            bits.append(f"SC: {100.0 * sc / pop:.1f}%")
        if st is not None:
            bits.append(f"ST: {100.0 * st / pop:.1f}%")
        if lit is not None:
            bits.append(f"Literacy: {100.0 * lit / pop:.1f}%")
    if adi_series:
        trend = " → ".join(f"{yr}: {val:g}" for yr, val in adi_series)
        bits.append(f"Asset Development Index (ADI): {trend}")
    return {
        "kind": "village",
        "village_name": vname,
        "population": pop,
        "households": hh,
        "adi_series": adi_series,
        "verdict": " · ".join(bits) if bits else "Administrative / community boundary matched.",
    }


def decode_drainage_line_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    """Decode CoRE Stack drainage_lines_vector (Strahler ORDER, stream_typ, network)."""
    order_v = _to_float(props.get("ORDER") or props.get("order"))
    stype = str(props.get("stream_typ") or "").strip()
    network = props.get("network")
    bits: List[str] = []
    if order_v is not None:
        oi = int(round(order_v))
        bits.append(f"Strahler Stream Order {oi}")
        if oi <= 2:
            bits.append("Headwater channel — suited for loose boulder checks (LBCs) & gully plugs")
        elif oi <= 4:
            bits.append("Mid-order nala — candidate for earthen check dams / stop-dams (verify CLART & slope)")
        else:
            bits.append("Major stream channel — requires engineered hydraulic design")
    if stype:
        bits.append(f"Stream type: {stype}")
    if network not in (None, ""):
        bits.append(f"Network ID: {network}")
    return {
        "kind": "drainage",
        "stream_order": int(round(order_v)) if order_v is not None else None,
        "verdict": " · ".join(bits) if bits else "Drainage line segment matched.",
    }


def decode_nrega_feature(props: Dict[str, Any]) -> Dict[str, Any]:
    wname = str(props.get("Work_Name") or props.get("Asset_Name") or "NREGA Asset").strip()
    cat = str(props.get("WorkCategory") or props.get("Work_Type") or "").strip()
    gp = str(props.get("Gram_panchayat") or props.get("Panchayat") or "").strip()
    exp = _to_float(props.get("Total_Expenditure") or props.get("Estimated_Cost"))
    pdays = _to_float(props.get("Total_persondays"))
    sdate = str(props.get("Work_start_date") or "").strip()

    bits = [wname]
    if cat:
        bits.append(f"Category: {cat}")
    if gp:
        bits.append(f"GP: {gp}")
    if exp is not None:
        bits.append(f"Expenditure: Rs. {exp:,.0f}")
    if pdays is not None:
        bits.append(f"Person-days: {int(pdays):,}")
    if sdate:
        bits.append(f"Start: {sdate}")
    return {
        "kind": "nrega",
        "work_name": wname,
        "category": cat,
        "verdict": " · ".join(bits),
    }


def decode_generic_stac_vector_feature(
    props: Dict[str, Any],
    table_columns: Optional[Sequence[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Universal future-layer decoder: automatically detects time-series & key stats on ANY new STAC vector."""
    if not props:
        return None
    # Group multi-year numeric columns by prefix: e.g. pm25_2015..pm25_2024 or 2017..2025
    grouped: Dict[str, List[Tuple[str, float]]] = {}
    for k, v in props.items():
        ks = str(k)
        fv = _to_float(v)
        if fv is None:
            continue
        m_pref = re.match(r"^(.+?)_((?:19|20)\d{2})$", ks)
        m_bare = re.match(r"^((?:19|20)\d{2})$", ks)
        if m_pref:
            grouped.setdefault(m_pref.group(1), []).append((m_pref.group(2), fv))
        elif m_bare:
            grouped.setdefault("value", []).append((m_bare.group(1), fv))

    best_metric = ""
    best_series: List[Tuple[str, float]] = []
    for metric, pairs in grouped.items():
        if len(pairs) >= 2 and len(pairs) > len(best_series):
            best_metric = metric
            best_series = sorted(pairs, key=lambda p: p[0])

    if not best_series:
        return None

    nice_metric = best_metric.replace("_", " ").strip().title()
    y0, v0 = best_series[0]
    y1, v1 = best_series[-1]
    delta = v1 - v0
    return {
        "kind": "generic_timeseries",
        "metric_name": nice_metric,
        "series": best_series,
        "verdict": (
            f"Auto-detected {nice_metric} time series ({y0}–{y1}): "
            f"{v0:.2f} → {v1:.2f} (change: {delta:+.2f})."
        ),
    }


def decode_vector_feature(
    layer_key: str,
    props: Dict[str, Any],
    *,
    table_columns: Optional[Sequence[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Dispatch a vector polygon/line/point feature to its specialized or universal future-layer decoder."""
    lk = (layer_key or "").lower()
    if lk in ("change_in_well_depth_vector", "water_balance_fortnightly_vector"):
        return decode_water_balance_feature(props)
    if lk in ("land_use_land_cover_vector", "cropping_intensity_vector"):
        return decode_lulc_and_cropping_feature(props)
    if lk in ("drought_frequency_vector", "drought_causality_vector"):
        return decode_drought_feature(props)
    if lk in ("surface_water_bodies_vector", "swb_waterbodies_zoi_vector"):
        return decode_waterbody_feature(props)
    if lk in ("aquifer_vector", "stage_of_groundwater_extraction_vector"):
        return decode_aquifer_and_soge_feature(props)
    if lk == "terrain_vector":
        return decode_terrain_feature(props)
    if lk == "antyodaya_2020_vector":
        return decode_antyodaya_feature(props)
    if lk == "admin_boundaries_vector":
        return decode_village_antyodaya_feature(props)
    if lk == "drainage_lines_vector":
        return decode_drainage_line_feature(props)
    if lk == "nrega_vector":
        return decode_nrega_feature(props)
    return decode_generic_stac_vector_feature(props, table_columns=table_columns)


def synthesize_site_takeaways(
    raster_hits: Sequence[Dict[str, Any]],
    vector_hits: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Combine raster pixels + vector polygons at a clicked site into actionable NRM insights."""
    bullets: List[str] = []
    stresses: List[str] = []

    by_rkey = {r["layer_key"]: r for r in raster_hits}
    clart = by_rkey.get("clart_raster")
    lulc = by_rkey.get("land_use_land_cover_raster")
    slope = by_rkey.get("slope_percentage_raster")
    stream = by_rkey.get("stream_order_raster")

    if clart:
        cval = clart["raw_value"]
        slope_note = f" on {slope['display_value']}" if slope else ""
        lulc_note = f" ({lulc['class_name']})" if lulc else ""
        if cval == 1:
            bullets.append(
                f"High groundwater recharge suitability (CLART Class 1{slope_note}{lulc_note}): "
                "favor percolation tanks, recharge shafts, or contour trenches."
            )
        elif cval == 3:
            bullets.append(
                f"Surface water harvesting zone (CLART Class 3{slope_note}{lulc_note}): "
                "favor farm ponds or village storage tanks over deep recharge."
            )
        elif cval in (4, 5):
            bullets.append(
                f"Upland regeneration / high-runoff zone (CLART Class {cval}{slope_note}{lulc_note}): "
                "start with ridge-to-valley gully plugs, loose boulder checks, or vegetative cover."
            )
        else:
            bullets.append(f"CLART {clart['display_value']}{slope_note}{lulc_note}: {clart['meaning']}")

    if stream and clart and clart["raw_value"] in (1, 2, 5) and 2 <= int(stream["raw_value"]) <= 4:
        bullets.append(
            f"Intersects Order {int(stream['raw_value'])} drainage in a CLART conservation zone — strong candidate for a check dam / nala bund."
        )

    if lulc and lulc["raw_value"] == 8:
        bullets.append("Pixel is Single Kharif rainfed cropland — check winter moisture / farm-pond siting to unlock a second Rabi crop.")

    for vh in vector_hits:
        dec = vh.get("decoded")
        if not dec:
            continue
        kind = dec.get("kind")
        if kind == "water_balance" and dec.get("stress_flag"):
            stresses.append("Groundwater Decline")
            bullets.append(dec["verdict"])
        elif kind == "drought" and dec.get("stress_flag"):
            stresses.append("Recurring Drought")
            bullets.append(dec["verdict"])
        elif kind == "aquifer_soge" and dec.get("stress_flag"):
            stresses.append(f"SOGE: {dec.get('soge_class')}")
        elif kind == "waterbody" and dec.get("rejuvenation_priority"):
            stresses.append("Waterbody Rejuvenation Candidate")
            bullets.append(dec["verdict"])
        elif kind == "lulc_cropping" and (dec.get("single_kharif_share_pct") or 0) >= 65.0:
            stresses.append("Rainfed Single-Kharif Dominance")
        elif kind == "antyodaya" and dec.get("low_dimensions"):
            stresses.append(f"Welfare Gap: {dec['low_dimensions'][0]}")

    if not bullets and (raster_hits or vector_hits):
        bullets.append(
            f"Inspected {len(raster_hits)} raster layer(s) and {len(vector_hits)} vector feature(s) at this location."
        )

    return {
        "stresses": list(dict.fromkeys(stresses)),
        "bullets": bullets[:6],
    }
