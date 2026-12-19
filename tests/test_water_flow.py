"""Unit tests for pure-Python hydrological water-flow, raindrop tracing, and DEM runoff simulation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    sample_flow_elevation_profile,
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


if __name__ == "__main__":
    unittest.main()
