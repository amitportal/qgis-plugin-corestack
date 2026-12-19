"""Unit tests for pure-Python hydrological water-flow, raindrop tracing, and DEM runoff simulation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    analyze_mws_inflow_outflow,
    extract_fortnightly_water_balance_series,
    extract_waterbody_seasonal_series,
    orient_channels_downhill,
    sample_flow_elevation_profile,
    sanitize_stac_url,
    simulate_dem_surface_flow_field,
    trace_dem_raindrop_path,
    trace_drainage_stream_network,
)


def _make_branching_drainage_fc():
    """Synthetic directed 3-order drainage tree matching CoRE Stack drainage_lines_vector schema."""
    return [
        # Two Order-1 headwater tributaries feeding into node B (87.12, 24.14)
        {
            "type": "Feature",
            "properties": {
                "ORDER": 1,
                "start_node": "87.10, 24.16",
                "end_node": "87.12, 24.14",
                "stream_typ": "start",
            },
            "geometry": {"type": "LineString", "coordinates": [[87.10, 24.16], [87.11, 24.15], [87.12, 24.14]]},
        },
        {
            "type": "Feature",
            "properties": {
                "ORDER": 1,
                "start_node": "87.14, 24.16",
                "end_node": "87.12, 24.14",
                "stream_typ": "start",
            },
            "geometry": {"type": "LineString", "coordinates": [[87.14, 24.16], [87.13, 24.15], [87.12, 24.14]]},
        },
        # Order-2 intermediate reach from B (87.12, 24.14) -> C (87.12, 24.11)
        {
            "type": "Feature",
            "properties": {
                "ORDER": 2,
                "start_node": "87.12, 24.14",
                "end_node": "87.12, 24.11",
                "stream_typ": "intermediate",
            },
            "geometry": {"type": "LineString", "coordinates": [[87.12, 24.14], [87.12, 24.125], [87.12, 24.11]]},
        },
        # Another Order-2 side tributary joining at C
        {
            "type": "Feature",
            "properties": {
                "ORDER": 2,
                "start_node": "87.15, 24.12",
                "end_node": "87.12, 24.11",
                "stream_typ": "intermediate",
            },
            "geometry": {"type": "LineString", "coordinates": [[87.15, 24.12], [87.12, 24.11]]},
        },
        # Order-3 main river outlet from C (87.12, 24.11) -> D (87.12, 24.08)
        {
            "type": "Feature",
            "properties": {
                "ORDER": 3,
                "start_node": "87.12, 24.11",
                "end_node": "87.12, 24.08",
                "stream_typ": "intermediate",
            },
            "geometry": {"type": "LineString", "coordinates": [[87.12, 24.11], [87.12, 24.08]]},
        },
    ]


def _make_tilted_valley_dem(rows: int = 36, cols: int = 36):
    """Synthetic V-shaped valley sloping north->south with a center trough at col=cols//2."""
    mid = cols // 2
    grid = []
    for r in range(rows):
        row = []
        for c in range(cols):
            # High ridges on east & west, sloping down toward south (higher r) and center trough
            valley_side = abs(c - mid) * 3.5
            north_south = (rows - 1 - r) * 1.4
            elev = 120.0 + valley_side + north_south
            row.append(elev)
        grid.append(row)
    # Inject a tiny 1-pixel DEM noise pit (should be smoothly breached)
    grid[8][6] -= 0.4
    # Inject a deep natural depression sink on the eastern bench (depth 3.2m -> detected as ponding sink!)
    grid[20][28] -= 6.5
    return grid


class TestWaterFlowEngine(unittest.TestCase):
    def test_directed_stream_network_trace_downstream_and_upstream(self):
        feats = _make_branching_drainage_fc()
        # Click midway along the Order-2 reach at (87.1202, 24.125)
        res = trace_drainage_stream_network(feats, 87.1202, 24.125)
        self.assertTrue(res["found"])
        self.assertEqual(res["orders_traversed"], [2, 3])
        self.assertGreater(res["downstream_km"], 4.0)
        self.assertEqual(res["confluence_count"], 1)
        self.assertAlmostEqual(res["outlet_point"][1], 24.08, places=3)
        # Upstream should include upstream half of Order-2 reach + both Order-1 tributaries = 3 segments
        self.assertEqual(res["upstream_tributary_count"], 3)
        self.assertGreater(res["upstream_channel_km"], 5.0)

        # Verify coordinate-snapping fallback when start_node/end_node properties are absent (generic river layer)
        generic = [
            {"type": "Feature", "properties": {}, "geometry": f["geometry"]}
            for f in feats
        ]
        res_gen = trace_drainage_stream_network(generic, 87.1202, 24.125)
        self.assertTrue(res_gen["found"])
        self.assertAlmostEqual(res_gen["outlet_point"][1], 24.08, places=3)
        self.assertEqual(res_gen["upstream_tributary_count"], 3)

    def test_dem_raindrop_descent_stream_handoff_and_elevation_profile(self):
        dem = _make_tilted_valley_dem(36, 36)
        bbox = (87.08, 24.08, 87.16, 24.16)
        # Drop rain on the western ridge (87.095, 24.145) with NO drainage layer -> flows to valley & south exit
        ov_only = trace_dem_raindrop_path(dem, bbox, 87.095, 24.145)
        self.assertTrue(ov_only["found"])
        self.assertGreater(ov_only["overland_km"], 2.0)
        self.assertGreater(ov_only["drop_m"], 25.0)
        self.assertGreater(ov_only["mean_slope_pct"], 0.5)
        # Ends near central valley trough (lon ~ 87.12) and southern outlet
        self.assertAlmostEqual(ov_only["end_point"][0], 87.12, delta=0.015)

        # Now provide the drainage network along the center valley -> overland raindrop snaps cleanly onto stream!
        ov_handoff = trace_dem_raindrop_path(
            dem,
            bbox,
            87.105,
            24.125,
            drainage_features=_make_branching_drainage_fc(),
            stream_snap_m=150.0,
        )
        self.assertTrue(ov_handoff["reached_stream"])
        self.assertIsNotNone(ov_handoff["stream_entry_point"])

        # Longitudinal elevation profile sampling
        prof = sample_flow_elevation_profile(
            ov_only["overland_coords"],
            lambda lon, lat: 150.0 + (lat - 24.08) * 300.0,
        )
        self.assertGreaterEqual(len(prof), 4)
        self.assertGreater(prof[0][1], prof[-1][1])

    def test_regional_dem_surface_flow_field_and_ponding_sinks(self):
        dem = _make_tilted_valley_dem(36, 36)
        bbox = (87.08, 24.08, 87.16, 24.16)
        sim = simulate_dem_surface_flow_field(dem, bbox, arrow_stride=4, channel_threshold_cells=15)
        summary = sim["summary"]
        self.assertGreater(summary["relief_m"], 40.0)
        self.assertGreater(summary["hillslope_arrows"], 20)
        self.assertGreater(summary["valley_corridor_cells"] + summary["collector_cells"], 15)
        self.assertGreaterEqual(summary["sink_count"], 1)

        roles = {f["properties"]["flow_role"] for f in sim["lines_collection"]["features"]}
        self.assertIn("Hillslope Overland Flow", roles)
        self.assertTrue(
            "Major Valley Flow Corridor" in roles or "Collector Nala / Runoff Channel" in roles
        )

    def test_sanitize_stac_url_fixes_geoserver_river_spaces(self):
        broken = (
            "https://geoserver.core-stack.org:8443/geoserver/river /ows?"
            "service=WFS&version=1.0.0&request=GetFeature&typeName=river :river_masalia&outputFormat=application/json"
        )
        fixed = sanitize_stac_url(broken)
        self.assertNotIn(" ", fixed)
        self.assertIn("/geoserver/river/ows?", fixed)
        self.assertIn("typeName=river:river_masalia", fixed)

    def test_orient_channels_downhill_dem_and_drainage_alignment(self):
        # River digitized UPHILL from south (low z=100) to north (high z=150) -> must flip!
        uphill_river = [
            {
                "type": "Feature",
                "properties": {"rivname": "Mayurakshi"},
                "geometry": {"type": "LineString", "coordinates": [[87.12, 24.08], [87.12, 24.16]]},
            }
        ]
        res_dem = orient_channels_downhill(
            uphill_river,
            dem_sample_fn=lambda lon, lat: 100.0 + (lat - 24.08) * 600.0,
        )
        self.assertEqual(res_dem["total_segments"], 1)
        self.assertEqual(res_dem["flipped_segments"], 1)
        coords = res_dem["feature_collection"]["features"][0]["geometry"]["coordinates"]
        self.assertGreater(coords[0][1], coords[-1][1])  # Now flows north (high) -> south (low)!

        # Without DEM, align against reference drainage flowing north -> south
        res_ref = orient_channels_downhill(
            uphill_river,
            reference_drainage_features=_make_branching_drainage_fc(),
        )
        self.assertEqual(res_ref["flipped_segments"], 1)

    def test_mws_inflow_outflow_headwater_vs_midvalley_with_canal(self):
        # 3 stacked MWS polygons: North (12_100) -> Mid (12_200) -> South (12_300)
        polys = [
            {
                "type": "Feature",
                "properties": {"uid": "12_100", "area_in_ha": 420.0},
                "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.14], [87.15, 24.14], [87.15, 24.17], [87.09, 24.17], [87.09, 24.14]]]},
            },
            {
                "type": "Feature",
                "properties": {"uid": "12_200", "area_in_ha": 510.0},
                "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.11], [87.15, 24.11], [87.15, 24.14], [87.09, 24.14], [87.09, 24.11]]]},
            },
            {
                "type": "Feature",
                "properties": {"uid": "12_300", "area_in_ha": 480.0},
                "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.07], [87.15, 24.07], [87.15, 24.11], [87.09, 24.11], [87.09, 24.07]]]},
            },
        ]
        conn = [
            {"type": "Feature", "properties": {"uid": "12_100", "downstream": ["12_200"], "upstream": []}, "geometry": {"type": "Point", "coordinates": [87.12, 24.155]}},
            {"type": "Feature", "properties": {"uid": "12_200", "downstream": ["12_300"], "upstream": ["12_100"]}, "geometry": {"type": "Point", "coordinates": [87.12, 24.125]}},
            {"type": "Feature", "properties": {"uid": "12_300", "downstream": [], "upstream": ["12_200"]}, "geometry": {"type": "Point", "coordinates": [87.12, 24.09]}},
        ]
        drain = [
            # Stream entering 12_200 from 12_100
            {"type": "Feature", "properties": {"ORDER": 2}, "geometry": {"type": "LineString", "coordinates": [[87.12, 24.155], [87.12, 24.13]]}},
            # Stream exiting 12_200 into 12_300
            {"type": "Feature", "properties": {"ORDER": 3}, "geometry": {"type": "LineString", "coordinates": [[87.12, 24.125], [87.12, 24.095]]}},
        ]
        canal = [
            {"type": "Feature", "properties": {"canname": "Mayurakshi Left Bank Canal"}, "geometry": {"type": "LineString", "coordinates": [[87.10, 24.125], [87.14, 24.125]]}},
        ]

        # Mid-valley MWS 12_200 has inflow gate, outflow gate, upstream MWS 12_100, downstream MWS 12_300, and canal!
        mid = analyze_mws_inflow_outflow(
            "12_200", polys, connectivity_features=conn, drainage_features=drain, canal_features=canal
        )
        self.assertFalse(mid["is_headwater_ridge"])
        self.assertGreaterEqual(mid["inflow_gate_count"], 1)
        self.assertGreaterEqual(mid["outflow_gate_count"], 1)
        self.assertIn("12_100", mid["immediate_upstream_uids"])
        self.assertIn("12_300", mid["immediate_downstream_uids"])
        self.assertIn("Mayurakshi Left Bank Canal", mid["canal_names"])
        self.assertGreater(mid["canal_km"], 1.0)

        # Headwater MWS 12_100 has NO upstream MWS and NO inflow gates -> classified as Headwater Ridge!
        head = analyze_mws_inflow_outflow(
            "12_100", polys, connectivity_features=conn, drainage_features=drain
        )
        self.assertTrue(head["is_headwater_ridge"])
        self.assertEqual(head["inflow_gate_count"], 0)
        self.assertGreaterEqual(head["outflow_gate_count"], 1)

    def test_extract_fortnightly_water_balance_and_seasonal_waterbodies_series(self):
        import json

        wb_feats = [
            {
                "type": "Feature",
                "properties": {
                    "uid": "12_200",
                    "2025-05-15": json.dumps({"Precipitation": 5.0, "RunOff": 0.4, "ET": 42.0, "DeltaG": -18.5, "G": 90.0}),
                    "2025-07-15": json.dumps({"Precipitation": 185.0, "RunOff": 78.2, "ET": 55.0, "DeltaG": 48.0, "G": 165.0}),
                    "2025-11-15": json.dumps({"Precipitation": 12.0, "RunOff": 4.0, "ET": 36.0, "DeltaG": -4.2, "G": 140.0}),
                },
                "geometry": {"type": "Polygon", "coordinates": [[[87.09, 24.11], [87.15, 24.11], [87.15, 24.14], [87.09, 24.14], [87.09, 24.11]]]},
            }
        ]
        wb = extract_fortnightly_water_balance_series(wb_feats, metric="RunOff")
        self.assertEqual(len(wb["steps"]), 3)
        self.assertEqual(wb["steps"][0]["date"], "2025-05-15")
        self.assertEqual(wb["steps"][1]["date"], "2025-07-15")
        # Peak monsoon runoff step must carry a higher pulse_factor than dry pre-monsoon!
        self.assertGreater(wb["steps"][1]["pulse_factor"], wb["steps"][0]["pulse_factor"])
        self.assertFalse(wb["diverging"])

        wb_dg = extract_fortnightly_water_balance_series(wb_feats, metric="DeltaG")
        self.assertTrue(wb_dg["diverging"])

        swb_feats = [
            {
                "type": "Feature",
                "properties": {
                    "uid": "wb_1",
                    "category": "5000-10000",
                    "k_24-25": 92.0,
                    "kr_24-25": 58.0,
                    "krz_24-25": 3.0,
                    "k_25-26": 86.0,
                    "kr_25-26": 44.0,
                    "krz_25-26": 0.0,
                },
                "geometry": {"type": "Polygon", "coordinates": [[[87.10, 24.12], [87.102, 24.12], [87.102, 24.122], [87.10, 24.122], [87.10, 24.12]]]},
            }
        ]
        swb = extract_waterbody_seasonal_series(swb_feats)
        self.assertEqual(len(swb["steps"]), 6)
        self.assertEqual([s["source_col"] for s in swb["steps"][:3]], ["k_24-25", "kr_24-25", "krz_24-25"])
        self.assertEqual(swb["steps"][0]["brimming_count"], 1)  # Kharif 92% brimming
        self.assertEqual(swb["steps"][0]["wet_count"], 1)
        self.assertEqual(swb["steps"][2]["dry_count"], 1)       # Zaid 3% dried out!


if __name__ == "__main__":
    unittest.main()
