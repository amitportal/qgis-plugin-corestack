"""Unit tests for Watershed Stress Diagnostics, Ridge-to-Valley Tracer, and NRM Suitability Engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    NRM_SUITABILITY_PRESETS,
    compute_custom_raster_rule_grid,
    compute_nrm_suitability_grid,
    compute_numeric_distribution,
    evaluate_mws_stress_and_opportunities,
    trace_mws_hydrological_network,
)


def _square_poly(x0: float, y0: float, size: float = 0.05):
    return {
        "type": "Polygon",
        "coordinates": [[[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]],
    }


class TestWatershedAnalyticsAndNetwork(unittest.TestCase):
    def test_evaluate_mws_stress_and_opportunities(self):
        # MWS 1: Critical (GW decline + Drought + Single-Kharif + Seasonal pond needing rejuv)
        # MWS 2: Stable (Positive GW + Normal rainfall + Double cropped)
        collections = {
            "change_in_well_depth_vector": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_1", "area_in_ha": 450.0, "Net2020_25": -1.6},
                        "geometry": _square_poly(87.0, 24.0),
                    },
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_2", "area_in_ha": 380.0, "Net2020_25": 0.9},
                        "geometry": _square_poly(87.1, 24.0),
                    },
                ],
            },
            "drought_frequency_vector": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_1", "drlb_2020": "Severe", "drlb_2022": "Moderate"},
                        "geometry": _square_poly(87.0, 24.0),
                    },
                    {
                        "type": "Feature",
                        "properties": {"uid": "12_2", "drlb_2020": "Normal", "drlb_2022": "Normal"},
                        "geometry": _square_poly(87.1, 24.0),
                    },
                ],
            },
            "cropping_intensity_vector": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "uid": "12_1",
                            "single_kharif_cropped_area_2023": 240.0,
                            "doubly_cropped_area_2023": 40.0,
                        },
                        "geometry": _square_poly(87.0, 24.0),
                    },
                    {
                        "type": "Feature",
                        "properties": {
                            "uid": "12_2",
                            "single_kharif_cropped_area_2023": 80.0,
                            "doubly_cropped_area_2023": 200.0,
                        },
                        "geometry": _square_poly(87.1, 24.0),
                    },
                ],
            },
            "surface_water_bodies_vector": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"ba_id": "WB_1", "k_22-23": 1.5, "kr_22-23": 0.2, "krz_22-23": 0.0},
                        "geometry": _square_poly(87.01, 24.01, size=0.01),
                    }
                ],
            },
        }

        fc, summary = evaluate_mws_stress_and_opportunities(collections)
        self.assertEqual(summary["total_mws"], 2)
        self.assertEqual(summary["tier_counts"]["Critical"], 1)
        self.assertEqual(summary["tier_counts"]["Stable"], 1)

        by_uid = {f["properties"]["uid"]: f["properties"] for f in fc["features"]}
        m1 = by_uid["12_1"]
        self.assertEqual(m1["priority_tier"], "Critical")
        self.assertEqual(m1["gw_stress"], 1)
        self.assertEqual(m1["drought_stress"], 1)
        self.assertEqual(m1["irrigation_risk"], 1)
        self.assertEqual(m1["wb_rejuv_candidates"], 1)
        self.assertEqual(m1["stress_count"], 4)
        self.assertIn("Recharge", m1["primary_nrm_focus"])

        m2 = by_uid["12_2"]
        self.assertEqual(m2["priority_tier"], "Stable")
        self.assertEqual(m2["stress_count"], 0)

    def test_trace_mws_hydrological_network_and_cycle_guard(self):
        # Chain: U2 -> U1 -> MID -> D1 -> D2, plus a cycle edge D2 -> U2 to verify BFS never loops
        conn = [
            {"properties": {"uid": "U2", "upstream": "", "downstream": "U1"}, "geometry": _square_poly(87.0, 24.4)},
            {"properties": {"uid": "U1", "upstream": "U2", "downstream": "MID"}, "geometry": _square_poly(87.0, 24.3)},
            {"properties": {"uid": "MID", "upstream": "U1", "downstream": "D1"}, "geometry": _square_poly(87.0, 24.2)},
            {"properties": {"uid": "D1", "upstream": "MID", "downstream": "D2"}, "geometry": _square_poly(87.0, 24.1)},
            {"properties": {"uid": "D2", "upstream": "D1", "downstream": ""}, "geometry": _square_poly(87.0, 24.0)},
        ]
        res = trace_mws_hydrological_network(conn, ["MID"], max_hops=10)
        self.assertEqual(res["upstream_uids"], ["U1", "U2"])
        self.assertEqual(res["downstream_uids"], ["D1", "D2"])
        self.assertEqual(res["upstream_hops"]["U1"], 1)
        self.assertEqual(res["upstream_hops"]["U2"], 2)
        self.assertEqual(res["downstream_hops"]["D1"], 1)
        self.assertEqual(res["downstream_hops"]["D2"], 2)

        roles = {f["properties"]["uid"]: f["properties"]["flow_role"] for f in res["feature_collection"]["features"]}
        self.assertEqual(roles["MID"], "Selected Watershed")
        self.assertEqual(roles["U2"], "Upstream Catchment (Ridge)")
        self.assertEqual(roles["D2"], "Downstream Cascade (Valley)")

        # Cycle resilience check
        cyclic = [
            {"properties": {"uid": "A", "upstream": "B", "downstream": "B"}, "geometry": _square_poly(87.0, 24.0)},
            {"properties": {"uid": "B", "upstream": "A", "downstream": "A"}, "geometry": _square_poly(87.1, 24.0)},
        ]
        cyc_res = trace_mws_hydrological_network(cyclic, ["A"], max_hops=10)
        self.assertEqual(cyc_res["upstream_uids"], ["B"])
        self.assertEqual(cyc_res["downstream_uids"], ["B"])

    def test_nrm_suitability_presets_and_exclusions(self):
        self.assertEqual(
            set(NRM_SUITABILITY_PRESETS.keys()),
            {"check_dam", "percolation_tank", "farm_pond", "contour_trench_plantation"},
        )

        # 2x3 synthetic grid testing built-up (1) & perennial water (4) exclusions + ideal targets
        # Cell (0,0): Built-up (LULC=1) -> MUST always be 0 (unsuitable)
        # Cell (0,1): Perennial water (LULC=4) -> MUST always be 0 (unsuitable)
        # Cell (0,2): CLART=1, Slope=3%, LULC=8 (Single Kharif), Stream=3 -> High for check_dam & percolation_tank
        # Cell (1,0): CLART=3, Slope=2%, LULC=8 -> High for farm_pond
        # Cell (1,1): CLART=5, Slope=12%, LULC=7 (Barren) -> High for contour_trench_plantation
        # Cell (1,2): CLART=1, Slope=2%, LULC=6 (Forest) -> Excluded (0) for percolation_tank
        grids = {
            "clart_raster": [[1, 1, 1], [3, 5, 1]],
            "slope_percentage_raster": [[2.0, 2.0, 3.0], [2.0, 12.0, 2.0]],
            "land_use_land_cover_raster": [[1, 4, 8], [8, 7, 6]],
            "stream_order_raster": [[3, 3, 3], [0, 0, 0]],
        }

        cd_grid, cd_counts = compute_nrm_suitability_grid("check_dam", grids)
        self.assertEqual(cd_grid[0][0], 0)
        self.assertEqual(cd_grid[0][1], 0)
        self.assertEqual(cd_grid[0][2], 2)
        self.assertGreaterEqual(cd_counts["high"], 1)

        pt_grid, _ = compute_nrm_suitability_grid("percolation_tank", grids)
        self.assertEqual(pt_grid[0][0], 0)
        self.assertEqual(pt_grid[0][1], 0)
        self.assertEqual(pt_grid[0][2], 2)
        self.assertEqual(pt_grid[1][2], 0)  # Dense forest avoided for percolation tank excavation

        fp_grid, _ = compute_nrm_suitability_grid("farm_pond", grids)
        self.assertEqual(fp_grid[0][0], 0)
        self.assertEqual(fp_grid[1][0], 2)

        ct_grid, _ = compute_nrm_suitability_grid("contour_trench_plantation", grids)
        self.assertEqual(ct_grid[0][0], 0)
        self.assertEqual(ct_grid[1][1], 2)

    def test_point_connectivity_polygon_join_custom_rules_and_distribution(self):
        # Real mws_connectivity_vector has Point centroids -> join with MWS Polygons + generate flow LineStrings!
        conn_pts = [
            {"properties": {"uid": "UP", "upstream": "", "downstream": "MID"}, "geometry": {"type": "Point", "coordinates": [87.02, 24.12]}},
            {"properties": {"uid": "MID", "upstream": "UP", "downstream": "DN"}, "geometry": {"type": "Point", "coordinates": [87.07, 24.07]}},
            {"properties": {"uid": "DN", "upstream": "MID", "downstream": ""}, "geometry": {"type": "Point", "coordinates": [87.12, 24.02]}},
        ]
        mws_polys = [
            {"properties": {"uid": "UP"}, "geometry": _square_poly(87.0, 24.1)},
            {"properties": {"uid": "MID"}, "geometry": _square_poly(87.05, 24.05)},
            {"properties": {"uid": "DN"}, "geometry": _square_poly(87.1, 24.0)},
        ]
        traced = trace_mws_hydrological_network(conn_pts, ["MID"], mws_polygon_features=mws_polys)
        self.assertTrue(traced["has_polygon_geometries"])
        self.assertEqual(len(traced["flow_lines_collection"]["features"]), 2)
        self.assertEqual(traced["flow_lines_collection"]["features"][0]["geometry"]["type"], "LineString")

        # Custom multi-layer suitability rule (e.g. brand-new raster class set + continuous slope range)
        c_grid, c_counts = compute_custom_raster_rule_grid(
            [("a", "1,2"), ("b", "0..5")],
            {"a": [[1, 3], [2, 1]], "b": [[2.5, 2.0], [9.0, 4.0]]},
        )
        self.assertEqual(c_grid, [[2, 1], [1, 2]])
        self.assertEqual(c_counts["high"], 2)

        dist = compute_numeric_distribution([("A", 10.0, 1), ("B", 20.0, 2), ("C", 30.0, 3), ("D", 40.0, 4)])
        self.assertEqual(dist["count"], 4)
        self.assertEqual(dist["mean"], 25.0)
        self.assertEqual(dist["top5"][0][0], "D")
        self.assertEqual(dist["bottom5"][0][0], "A")


if __name__ == "__main__":
    unittest.main()
