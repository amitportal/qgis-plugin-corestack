"""Unit tests for CoRE Stack socio-ecological meaning decoders, pixel trajectories, and PNG charts."""

from __future__ import annotations

import base64
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    build_pixel_trajectory,
    decode_vector_feature,
    extract_year_from_layer_name,
    html_chart_img,
    html_drought_timeline,
    html_horizontal_bars,
    infer_corestack_layer_key,
    interpret_raster_value,
    render_bar_trend_png_base64,
    render_histogram_png_base64,
    render_sparkline_png_base64,
    synthesize_site_takeaways,
)


class TestMeaningDecodersAndCharts(unittest.TestCase):
    def test_infer_corestack_layer_key_by_custom_name_and_schema(self):
        self.assertEqual(
            infer_corestack_layer_key("Any Custom Name", custom_key="clart_raster"),
            "clart_raster",
        )
        self.assertEqual(
            infer_corestack_layer_key("CLART Masalia 2023"),
            "clart_raster",
        )
        self.assertEqual(
            infer_corestack_layer_key("Renamed Layer", field_names=["uid", "upstream", "downstream"]),
            "mws_connectivity_vector",
        )
        self.assertEqual(
            infer_corestack_layer_key("My Fortnightly Table", field_names=["uid", "2017-07-01", "2024-06-30"]),
            "water_balance_fortnightly_vector",
        )
        self.assertEqual(
            infer_corestack_layer_key("Renamed GW", field_names=["uid", "Net2020_25", "area_in_ha"]),
            "change_in_well_depth_vector",
        )
        self.assertEqual(
            infer_corestack_layer_key("Renamed Drought", field_names=["uid", "drlb_2022", "drysp_2022"]),
            "drought_frequency_vector",
        )
        self.assertEqual(
            infer_corestack_layer_key("Renamed WB", field_names=["ba_id", "k_22-23", "kr_22-23"]),
            "surface_water_bodies_vector",
        )
        self.assertEqual(
            infer_corestack_layer_key("Renamed NREGA", field_names=["Work_Name", "WorkCategory", "Total_persondays"]),
            "nrega_vector",
        )
        self.assertEqual(extract_year_from_layer_name("LULC Masalia 2023"), "2023")
        self.assertEqual(extract_year_from_layer_name("LULC", custom_year="2021"), "2021")

    def test_interpret_raster_values_categorical_and_continuous(self):
        # CLART 1-5
        for cls_id, expected_kw in [
            (1, "Good Recharge"),
            (2, "Moderate Recharge"),
            (3, "Surface Water Harvesting"),
            (4, "Regeneration"),
            (5, "High Runoff"),
        ]:
            dec = interpret_raster_value("clart_raster", float(cls_id))
            self.assertTrue(dec["categorical"])
            self.assertIn(expected_kw, dec["class_name"])
            self.assertTrue(dec["meaning"])

        # LULC 1-12
        sk = interpret_raster_value("land_use_land_cover_raster", 8.0)
        self.assertEqual(sk["class_name"], "Single Kharif Cropping")
        self.assertIn("farm-pond", sk["meaning"].lower())

        # Terrain 1-11
        tr = interpret_raster_value("terrain_raster", 3.0)
        self.assertIn("Headwaters", tr["class_name"])

        # Slope %
        sl_gentle = interpret_raster_value("slope_percentage_raster", 2.1)
        self.assertFalse(sl_gentle["categorical"])
        self.assertEqual(sl_gentle["unit"], "%")
        self.assertIn("Very Gentle", sl_gentle["class_name"])

        sl_steep = interpret_raster_value("slope_percentage_raster", 22.0)
        self.assertIn("Steep", sl_steep["class_name"])

        # Stream Order & Distance to Drainage
        so = interpret_raster_value("stream_order_raster", 3.0)
        self.assertIn("check dam", so["meaning"].lower())
        dd = interpret_raster_value("distance_to_upstream_drainage_line_raster", 85.0)
        self.assertEqual(dd["unit"], "m")
        self.assertIn("Very close", dd["meaning"])

        # Soil Health N / P / K / OC
        oc = interpret_raster_value("soil_health_raster_OC", 0.38)
        self.assertIn("Low", oc["class_name"])
        n_med = interpret_raster_value("soil_health_raster_N", 350.0)
        self.assertIn("Medium", n_med["class_name"])
        p_hi = interpret_raster_value("soil_health_raster_P", 32.0)
        self.assertIn("High", p_hi["class_name"])
        k_lo = interpret_raster_value("soil_health_raster_K", 85.0)
        self.assertIn("Low", k_lo["class_name"])

    def test_pixel_trajectory(self):
        s2017 = interpret_raster_value("land_use_land_cover_raster", 8.0)
        s2020 = interpret_raster_value("land_use_land_cover_raster", 8.0)
        s2023 = interpret_raster_value("land_use_land_cover_raster", 10.0)
        traj = build_pixel_trajectory({"2017": s2017, "2020": s2020, "2023": s2023})
        self.assertTrue(traj["has_trajectory"])
        self.assertTrue(traj["changed"])
        self.assertIn("Single Kharif Cropping (2017)", traj["summary"])
        self.assertIn("Double Cropping (2023)", traj["summary"])

        stable = build_pixel_trajectory({"2017": s2017, "2023": s2017})
        self.assertFalse(stable["changed"])
        self.assertIn("Stable", stable["summary"])

    def test_vector_feature_decoders(self):
        # 1. Annual well depth
        wb = decode_vector_feature(
            "change_in_well_depth_vector",
            {
                "uid": "12_101",
                "area_in_ha": 420.5,
                "2019_2020": 0.4,
                "2020_2021": -0.6,
                "2021_2022": -0.9,
                "Net2020_25": -1.45,
            },
        )
        self.assertEqual(wb["kind"], "water_balance")
        self.assertTrue(wb["stress_flag"])
        self.assertEqual(len(wb["annual_series"]), 3)
        self.assertIn("-1.45 m", wb["verdict"])

        # 2. Fortnightly 208-col water balance
        fn_props = {"uid": "12_102", "area_in_ha": 350.0}
        for yr in (2020, 2021, 2022):
            fn_props[f"{yr}-07-15"] = 25.0
            fn_props[f"{yr}-08-15"] = 30.0
            fn_props[f"{yr}-02-15"] = -45.0
            fn_props[f"{yr}-04-15"] = -55.0
        wb_fn = decode_vector_feature("water_balance_fortnightly_vector", fn_props)
        self.assertEqual(len(wb_fn["fortnightly_series"]), 12)
        self.assertTrue(wb_fn["stress_flag"])

        # 3. LULC & Cropping Intensity
        ci = decode_vector_feature(
            "cropping_intensity_vector",
            {
                "area_in_ha": 500.0,
                "single_kharif_cropped_area_2018": 280.0,
                "doubly_cropped_area_2018": 40.0,
                "single_kharif_cropped_area_2023": 260.0,
                "doubly_cropped_area_2023": 60.0,
                "tree_forest_area_2023": 90.0,
            },
        )
        self.assertEqual(ci["kind"], "lulc_cropping")
        self.assertEqual(len(ci["ci_series"]), 2)
        self.assertGreater(ci["single_kharif_share_pct"], 75.0)
        self.assertIn("Single-Kharif rainfed", ci["verdict"])

        # 4. Drought frequency
        dr = decode_vector_feature(
            "drought_frequency_vector",
            {"drlb_2019": "Normal", "drlb_2020": "Moderate", "drlb_2021": "Severe", "drysp_2021": 5},
        )
        self.assertTrue(dr["stress_flag"])
        self.assertEqual(dr["severe_mod_years"], 2)
        self.assertEqual(dr["max_dryspell"], 5)

        # 5. Surface waterbody rejuvenation candidate
        swb = decode_vector_feature(
            "surface_water_bodies_vector",
            {"ba_id": "WB-42", "category_sq_m": 18500, "k_21-22": 1.2, "kr_21-22": 0.2, "krz_21-22": 0.0},
        )
        self.assertTrue(swb["rejuvenation_priority"])
        self.assertIn("desiltation", swb["verdict"].lower())

        # 6. Aquifer & SOGE
        aq = decode_vector_feature(
            "stage_of_groundwater_extraction_vector",
            {"Principal_": "Granite Gneiss", "class": "Semi-Critical", "sgw_dev_pe": 78.4},
        )
        self.assertTrue(aq["stress_flag"])
        self.assertIn("Semi-Critical", aq["verdict"])

        # 7. Terrain, Village, NREGA
        ter = decode_vector_feature(
            "terrain_vector", {"terrainClusters": "Undulating Plains", "plain_area": 200, "ridge_area": 80}
        )
        self.assertEqual(ter["kind"], "terrain")
        self.assertEqual(len(ter["bars"]), 2)

        vil = decode_vector_feature(
            "admin_boundaries_vector",
            {"vill_name": "Masalia", "TOT_P": 1200, "No_HH": 240, "P_ST": 600, "ADI_2019": 0.54},
        )
        self.assertIn("Masalia", vil["verdict"])
        self.assertIn("ST: 50.0%", vil["verdict"])

        nrega = decode_vector_feature(
            "nrega_vector",
            {"Work_Name": "Earthen Check Dam", "WorkCategory": "Water Conservation", "Total_persondays": 450},
        )
        self.assertIn("Earthen Check Dam", nrega["verdict"])

    def test_synthesize_site_takeaways(self):
        raster_hits = [
            interpret_raster_value("clart_raster", 1.0),
            interpret_raster_value("slope_percentage_raster", 2.5),
            interpret_raster_value("stream_order_raster", 3.0),
            interpret_raster_value("land_use_land_cover_raster", 8.0),
        ]
        vector_hits = [
            {
                "decoded": decode_vector_feature(
                    "change_in_well_depth_vector", {"uid": "12_1", "Net2020_25": -1.2}
                )
            },
            {
                "decoded": decode_vector_feature(
                    "drought_frequency_vector", {"drlb_2020": "Severe", "drlb_2022": "Moderate"}
                )
            },
        ]
        synth = synthesize_site_takeaways(raster_hits, vector_hits)
        self.assertIn("Groundwater Decline", synth["stresses"])
        self.assertIn("Recurring Drought", synth["stresses"])
        self.assertTrue(any("CLART Class 1" in b for b in synth["bullets"]))
        self.assertTrue(any("check dam" in b.lower() for b in synth["bullets"]))

    def test_base64_png_charts_and_html_strips(self):
        bar_b64 = render_bar_trend_png_base64([0.5, -0.8, 0.3, -1.2, 0.1])
        self.assertTrue(bar_b64)
        bar_bytes = base64.b64decode(bar_b64)
        self.assertTrue(bar_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

        spark_b64 = render_sparkline_png_base64([10.0, 22.0, -5.0, -18.0, 14.0])
        self.assertTrue(spark_b64)
        spark_bytes = base64.b64decode(spark_b64)
        self.assertTrue(spark_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

        img_html = html_chart_img(bar_b64, caption="Well depth trend")
        self.assertIn("data:image/png;base64,", img_html)
        self.assertIn("Well depth trend", img_html)

        bars_html = html_horizontal_bars([("Single Kharif", 120.0, 60.0, "#bad93e")], unit=" ha")
        self.assertIn("Single Kharif", bars_html)
        self.assertIn("120.0 ha", bars_html)

        drought_html = html_drought_timeline([("2020", "Moderate"), ("2021", "Severe"), ("2022", "Normal")])
        self.assertIn("#dc2626", drought_html)
        self.assertIn("2021", drought_html)

        hist_b64 = render_histogram_png_base64([1.0, 2.0, 2.5, 3.0, 5.0, 8.0, 9.5, 10.0])
        self.assertTrue(base64.b64decode(hist_b64).startswith(b"\x89PNG\r\n\x1a\n"))

    def test_serialized_json_water_balance_antyodaya_drainage_and_future_layers(self):
        # Real CoRE Stack serialized JSON annual well-depth cell
        wb_json = decode_vector_feature(
            "change_in_well_depth_vector",
            {
                "uid": "12_54970",
                "area_in_ha": 1554.7,
                "2017_2018": '{"Precipitation":375.06,"RunOff":39.58,"ET":483.67,"DeltaG":-148.18,"G":-148.18,"WellDepth":-8.03}',
                "2018_2019": '{"Precipitation":559.19,"RunOff":134.58,"ET":551.42,"DeltaG":-126.81,"G":-126.81,"WellDepth":-6.87}',
                "Net2020_25": -51.67,
            },
        )
        self.assertTrue(wb_json["stress_flag"])
        self.assertEqual(len(wb_json["annual_series"]), 2)
        self.assertEqual(len(wb_json["annual_budget_rows"]), 2)
        self.assertAlmostEqual(wb_json["annual_budget_rows"][0]["precip_mm"], 375.06, places=1)
        self.assertIn("Severe groundwater decline", wb_json["verdict"])

        # Real CoRE Stack serialized JSON fortnightly water balance
        fn_json = decode_vector_feature(
            "water_balance_fortnightly_vector",
            {
                "uid": "12_322153",
                "2017-07-01": '{"Precipitation":238.4,"RunOff":29.6,"ET":83.1,"DeltaG":125.6,"G":125.6}',
                "2018-02-15": '{"Precipitation":10.0,"RunOff":0.0,"ET":90.0,"DeltaG":-80.0,"G":45.6}',
            },
        )
        self.assertEqual(len(fn_json["fortnightly_series"]), 2)
        self.assertEqual(len(fn_json["cumulative_g_series"]), 2)
        self.assertIn("cumulative storage G = +45.6 mm", fn_json["verdict"])

        # Authoritative cropping_intensity_YYYY (<1.0 fallow year) & string category_sq_m waterbody
        ci_real = decode_vector_feature(
            "cropping_intensity_vector",
            {"cropping_intensity_2022": 0.52, "cropping_intensity_2023": 0.64, "single_kharif_cropped_area_2023": 90.0, "doubly_cropped_area_2023": 10.0},
        )
        self.assertEqual(ci_real["ci_series"], [("2022", 0.52), ("2023", 0.64)])

        swb_str = decode_vector_feature(
            "surface_water_bodies_vector",
            {"ba_id": "18", "category_sq_m": "0-500", "water_body_nature_name": "Pond", "k_21-22": 0, "kr_21-22": 0, "krz_21-22": 0},
        )
        self.assertEqual(swb_str["area_category"], "0-500")
        self.assertIn("Pond", swb_str["verdict"])
        self.assertTrue(swb_str["rejuvenation_priority"])

        # Antyodaya 2020 scorecard & Drainage lines
        self.assertEqual(
            infer_corestack_layer_key("Layer X", field_names=["village_name", "institutionalization_cat_cluster", "institutionalization_cat_value"]),
            "antyodaya_2020_vector",
        )
        ant = decode_vector_feature(
            "antyodaya_2020_vector",
            {
                "village_name": "Sangariya",
                "institutionalization_cat_cluster": "Medium",
                "institutionalization_cat_value": 0.25,
                "energy_access_cat_cluster": "Low",
                "energy_access_cat_value": 0.15,
                "total_hhd": 1000,
                "total_hhd_mobilized_into_shg": 400,
            },
        )
        self.assertEqual(ant["kind"], "antyodaya")
        self.assertEqual(len(ant["bars"]), 2)
        self.assertIn("Energy Access", ant["low_dimensions"])

        self.assertEqual(
            infer_corestack_layer_key("Streams", field_names=["ORDER", "stream_typ", "start_node"]),
            "drainage_lines_vector",
        )
        drn = decode_vector_feature("drainage_lines_vector", {"ORDER": 3, "stream_typ": "Seasonal"})
        self.assertEqual(drn["kind"], "drainage")
        self.assertIn("check dams", drn["verdict"].lower())

        # Universal future STAC raster & vector auto-decoding without code changes!
        fut_r = interpret_raster_value(
            "future_carbon_flux_raster",
            2.0,
            stac_classes=[{"value": 2, "name": "High Carbon Sink", "color_hint": "15803d"}],
            stac_description="Future satellite carbon sequestration map.",
        )
        self.assertTrue(fut_r["categorical"])
        self.assertEqual(fut_r["class_name"], "High Carbon Sink")
        self.assertEqual(fut_r["color"], "#15803d")

        fut_v = decode_vector_feature(
            "future_groundwater_quality_vector",
            {"nitrate_2021": 18.2, "nitrate_2022": 22.5, "nitrate_2023": 29.1},
        )
        self.assertEqual(fut_v["kind"], "generic_timeseries")
        self.assertEqual(len(fut_v["series"]), 3)
        self.assertIn("Nitrate", fut_v["verdict"])


if __name__ == "__main__":
    unittest.main()
