"""Tests for 6 Guided Methodology Bundles, STACD DAG lineage, MWS deduplication, and socio-env synthesis."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    GUIDED_METHODOLOGY_BUNDLES,
    StacItemRef,
    StacLayerSeries,
    batch_sample_points_against_stac_layers,
    get_methodology_bundle,
    is_extensive_column,
    layer_cartographic_z_rank,
    load_stac_metadata_registry,
    match_bundle_to_block_series,
    merge_and_deduplicate_mws_collections,
    resolve_field_alias,
    resolve_stacd_lineage,
    synthesize_socio_env_rollup,
)


def _square(lon0: float, lat0: float, size: float = 0.05):
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [lon0, lat0],
                [lon0 + size, lat0],
                [lon0 + size, lat0 + size],
                [lon0, lat0 + size],
                [lon0, lat0],
            ]
        ],
    }


class TestMethodologiesAndOps(unittest.TestCase):
    def test_six_methodology_bundles_and_cartographic_z_ordering(self):
        self.assertEqual(len(GUIDED_METHODOLOGY_BUNDLES), 6)
        clart = get_methodology_bundle("clart_water_structures")
        self.assertIsNotNone(clart)

        # Verify z-ordering: rasters (0) < polygons (1) < admin/swb (2) < drainage lines (3) < NREGA points (4)
        self.assertEqual(layer_cartographic_z_rank("clart_raster", "raster"), 0)
        self.assertEqual(layer_cartographic_z_rank("aquifer_vector", "vector"), 1)
        self.assertEqual(layer_cartographic_z_rank("surface_water_bodies_vector", "vector"), 2)
        self.assertEqual(layer_cartographic_z_rank("drainage_lines_vector", "vector"), 3)
        self.assertEqual(layer_cartographic_z_rank("nrega_vector", "vector"), 4)

        mock_series = [
            StacLayerSeries("nrega_vector", "NREGA Works", "Nrega", "vector", {"default": StacItemRef("a", "nrega_vector", None, "https://x")}),
            StacLayerSeries("clart_raster", "CLART", "Water", "raster", {"default": StacItemRef("b", "clart_raster", None, "https://y")}),
            StacLayerSeries("drainage_lines_vector", "Drainage", "Hydro", "vector", {"default": StacItemRef("c", "drainage_lines_vector", None, "https://z")}),
        ]
        matched, missing = match_bundle_to_block_series(clart, mock_series)
        self.assertEqual([s.layer_key for s in matched], ["clart_raster", "drainage_lines_vector", "nrega_vector"])
        self.assertGreater(len(missing), 0)

    def test_stacd_dag_lineage_resolution(self):
        reg = load_stac_metadata_registry()
        dags = reg.get("stacd_dags") or []
        self.assertGreaterEqual(len(dags), 2)
        lineage = resolve_stacd_lineage(dags, "Change_Detection_Vector")
        self.assertTrue(lineage["found"])
        chain_ids = [a["id"] for a in lineage["upstream_chain"]]
        self.assertEqual(chain_ids, ["Change_Detection", "Change_Detection_Vector"])
        self.assertIn("change_tree_cover_gain_vector", lineage["stac_layer_keys"])

        lulc_lineage = resolve_stacd_lineage(dags, "LULC_Vectorization")
        self.assertTrue(lulc_lineage["found"])
        self.assertEqual([a["id"] for a in lulc_lineage["upstream_chain"]], ["LULC_Algorithm", "LULC_Vectorization"])
        self.assertIn("land_use_land_cover_vector", lulc_lineage["stac_layer_keys"])

    def test_multi_tehsil_mws_deduplication_and_multi_layer_indicator_join(self):
        fc_tehsil_a_drought = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {"uid": "12_100", "area_in_ha": 420.5, "w_sev_2022": 3}, "geometry": _square(87.0, 24.0)},
                {"type": "Feature", "properties": {"uid": "12_101", "area_in_ha": 510.0, "w_sev_2022": 1}, "geometry": _square(87.1, 24.0)},
            ],
        }
        # Tehsil B overlaps MWS 12_101 (straddling boundary!) + adds 12_102
        fc_tehsil_b_drought = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {"uid": "12_101", "area_in_ha": 510.0, "w_sev_2022": 1}, "geometry": _square(87.1, 24.0)},
                {"type": "Feature", "properties": {"uid": "12_102", "area_in_ha": 300.0, "w_sev_2022": 0}, "geometry": _square(87.2, 24.0)},
            ],
        }
        fc_tehsil_a_ci = {
            "type": "FeatureCollection",
            "features": [
                {"type": "Feature", "properties": {"uid": "12_100", "ci_mean": 1.45}, "geometry": _square(87.0, 24.0)},
                {"type": "Feature", "properties": {"uid": "12_101", "ci_mean": 1.82}, "geometry": _square(87.1, 24.0)},
            ],
        }
        merged, stats = merge_and_deduplicate_mws_collections(
            [
                ("jharkhand/dumka/masalia", "drought", fc_tehsil_a_drought),
                ("jharkhand/dumka/ranishwar", "drought", fc_tehsil_b_drought),
                ("jharkhand/dumka/masalia", "ci", fc_tehsil_a_ci),
            ],
            enrich_codes=True,
        )
        self.assertEqual(stats["unique_mws"], 3)
        self.assertGreaterEqual(stats["duplicates_removed"], 1)
        by_uid = {f["properties"]["uid"]: f["properties"] for f in merged["features"]}
        self.assertEqual(by_uid["12_101"]["tehsil_overlap_count"], 2)
        self.assertEqual(by_uid["12_101"]["w_sev_2022"], 1)
        self.assertEqual(by_uid["12_101"]["ci_mean"], 1.82)
        self.assertTrue(by_uid["12_101"]["cs_handle"].startswith("CS-MWS:12_101@"))
        self.assertIsNotNone(by_uid["12_101"]["digipin"])

    def test_socio_env_extensive_vs_intensive_rollup_and_batch_sampling(self):
        self.assertTrue(is_extensive_column("TOT_P", "count"))
        self.assertFalse(is_extensive_column("pm25_mean_2020", "ug/m3"))
        self.assertFalse(is_extensive_column("rwi_mean", "dimensionless"))

        feats = [
            {"type": "Feature", "properties": {"TOT_P": 1000, "pm25_mean_2020": 40.0}, "geometry": _square(87.0, 24.0)},
            {"type": "Feature", "properties": {"TOT_P": 3000, "pm25_mean_2020": 60.0}, "geometry": _square(87.1, 24.0)},
        ]
        reg = load_stac_metadata_registry()
        rollup = synthesize_socio_env_rollup(feats, column_registry=reg["columns"])
        self.assertEqual(rollup["indicators"]["TOT_P"]["aggregation"], "sum")
        self.assertAlmostEqual(rollup["indicators"]["TOT_P"]["value"], 4000.0)
        # Population-weighted mean: (1000*40 + 3000*60)/4000 = 55.0
        self.assertAlmostEqual(rollup["indicators"]["pm25_mean_2020"]["value"], 55.0)

        sampled = batch_sample_points_against_stac_layers(
            [("p1", 87.02, 24.02, {"site": "CheckDam_1"})],
            [("shrug", {"type": "FeatureCollection", "features": feats})],
        )
        self.assertEqual(sampled[0]["properties"]["shrug__TOT_P"], 1000)
        self.assertEqual(sampled[0]["properties"]["shrug__pm25_mean_2020"], 40.0)

        alias = resolve_field_alias("TOT_P", metadata_registry=reg)
        self.assertIn("population", alias.lower())
        self.assertIn("[count]", alias.lower())


if __name__ == "__main__":
    unittest.main()
