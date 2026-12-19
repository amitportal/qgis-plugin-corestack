"""Live HTTPS end-to-end integration test against https://catalog.stac.core-stack.org/.

Verifies 100% STAC-direct execution with zero backend server or local CoRE Stack repo:
  1. Resolves Hindi query 'मासलिया' -> Masalia live STAC block collection
  2. Fetches live STAC block collection & groups multi-year items
  3. Fetches real CLART raster item (verifies EPSG:4326 fix, classification:classes, QML style download)
  4. Fetches real Drought Frequency vector item (verifies table:columns, GeoJSON download, QML style)
  5. Assembles a live STAC Place & Watershed Dossier at Masalia and exports HTML / CSV / GeoJSON
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    CoreStackStacClient,
    build_stac_place_dossier,
    dossier_to_csv,
    dossier_to_geojson,
    dossier_to_html,
    load_stac_catalog_index,
    load_stac_metadata_registry,
    resolve_field_alias,
    search_stac_index,
)


class TestLiveStacEndToEnd(unittest.TestCase):
    def test_live_stac_masalia_discovery_items_qml_and_dossier(self):
        stac_index = load_stac_catalog_index()
        registry = load_stac_metadata_registry()

        # Verify all 643+ indexed blocks have valid WGS84 bboxes (zero [0, 0, 2785740, ...])
        self.assertGreaterEqual(stac_index["counts"]["states"], 25)
        self.assertGreaterEqual(stac_index["counts"]["blocks"], 600)
        for blk in stac_index["blocks"]:
            bbox = blk.get("bbox")
            self.assertIsNotNone(bbox, f"Missing WGS84 bbox for {blk['state']}/{blk['district']}/{blk['block']}")
            self.assertGreaterEqual(bbox[0], 60.0)
            self.assertLessEqual(bbox[2], 100.0)
            self.assertGreaterEqual(bbox[1], 5.0)
            self.assertLessEqual(bbox[3], 40.0)

        # 1. Resolve Devanagari 'मासलिया' via bundled STAC index
        hits = search_stac_index("मासलिया", stac_index, registry)
        masalia_hit = next((h for h in hits if h.kind == "block" and h.payload["block"] == "masalia"), None)
        self.assertIsNotNone(masalia_hit)
        masalia = masalia_hit.payload

        with tempfile.TemporaryDirectory() as tmp:
            client = CoreStackStacClient(cache_dir=Path(tmp))

            # 2. Fetch live Masalia block STAC collection
            _, series_list = client.fetch_block_collection(
                masalia["collection_url"],
                state=masalia["state"],
                district=masalia["district"],
                block=masalia["block"],
                metadata_registry=registry,
            )
            by_key = {s.layer_key: s for s in series_list}
            self.assertIn("clart_raster", by_key)
            self.assertIn("drought_frequency_vector", by_key)
            self.assertIn("land_use_land_cover_raster", by_key)
            self.assertGreaterEqual(len(by_key["land_use_land_cover_raster"].sorted_years()), 5)

            # 3. Inspect live CLART raster item & download its native .qml style
            clart_item = client.fetch_item(by_key["clart_raster"].latest_item().href)
            self.assertTrue(clart_item.is_raster)
            self.assertEqual(clart_item.proj_code, "EPSG:4326")
            self.assertGreaterEqual(len(clart_item.classification_classes), 5)
            clart_qml = client.download_item_qml(clart_item)
            self.assertIsNotNone(clart_qml)
            self.assertTrue(clart_qml.is_file())
            self.assertIn(b"<qgis", clart_qml.read_bytes()[:512].lower())

            # 4. Inspect live Drought vector item, table:columns aliases & clipped GeoJSON download
            drought_item = client.fetch_item(by_key["drought_frequency_vector"].latest_item().href)
            self.assertFalse(drought_item.is_raster)
            self.assertGreater(len(drought_item.table_columns), 5)
            alias = resolve_field_alias("w_sev_2022", drought_item.table_columns, registry)
            self.assertIn("severe drought", alias.lower())
            cx, cy = float(masalia["lon"]), float(masalia["lat"])
            drought_geojson_path = client.download_item_data(
                drought_item, bbox=(cx - 0.02, cy - 0.02, cx + 0.02, cy + 0.02)
            )
            fc = json.loads(drought_geojson_path.read_text(encoding="utf-8"))
            self.assertEqual(fc.get("type"), "FeatureCollection")
            self.assertGreater(len(fc.get("features") or []), 0)

            # 5. Live STAC-direct Place & Watershed Dossier
            dossier = build_stac_place_dossier(
                client,
                stac_index,
                registry,
                lat=cy,
                lon=cx,
                layer_keys=("admin_boundaries_vector", "drought_frequency_vector", "cropping_intensity_vector"),
                max_layers_to_sample=3,
            )
            self.assertEqual(dossier["stac_block"]["block"], "masalia")
            self.assertIsNotNone(dossier["location"]["digipin"])
            self.assertIsNotNone(dossier["location"]["olc"])
            self.assertGreaterEqual(len(dossier["sections"]), 1)
            self.assertIn("CoRE Stack STAC Place", dossier_to_html(dossier))
            self.assertGreater(len(dossier_to_csv(dossier).splitlines()), 2)
            self.assertEqual(dossier_to_geojson(dossier)["type"], "FeatureCollection")


if __name__ == "__main__":
    unittest.main()
