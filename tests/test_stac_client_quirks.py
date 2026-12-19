"""Unit tests for all real-world STAC quirks: lenient JSON, rel='self' immunity, proj:code, bbox, failover."""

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
    derive_wms_url_from_wcs_or_wfs,
    extract_collection_bbox,
    normalize_qml_url,
    parse_json_lenient,
    parse_layer_key_and_year,
    parse_stac_item_doc,
    resolve_stac_href,
    sanitize_proj_code,
    strip_block_prefix,
    validate_wgs84_bbox,
)


class TestStacClientQuirks(unittest.TestCase):
    def test_lenient_json_handles_trailing_extra_data(self):
        corrupt = '{"type":"Collection","id":"masalia","links":[]}   {"extra": 1}'
        parsed = parse_json_lenient(corrupt)
        self.assertEqual(parsed["id"], "masalia")

    def test_ignores_ec2_local_self_link_and_resolves_against_http_url(self):
        fetched = "https://catalog.stac.core-stack.org/tehsil_wise/jharkhand/dumka/collection.json"
        resolved = resolve_stac_href(fetched, "./masalia/collection.json")
        self.assertEqual(
            resolved,
            "https://catalog.stac.core-stack.org/tehsil_wise/jharkhand/dumka/masalia/collection.json",
        )

    def test_sanitizes_double_epsg_and_rejects_bogus_projected_collection_bbox(self):
        self.assertEqual(sanitize_proj_code("EPSG:EPSG:4326"), "EPSG:4326")
        self.assertEqual(sanitize_proj_code("4326"), "EPSG:4326")
        self.assertIsNone(validate_wgs84_bbox([0, 0, 2785740.0, 9726690.0]))
        self.assertIsNone(validate_wgs84_bbox([0.0, 0.0, 85.910926, 25.271716]))
        self.assertEqual(
            validate_wgs84_bbox([86.907, 23.994, 87.355, 24.285]),
            (86.907, 23.994, 87.355, 24.285),
        )
        col = {"extent": {"spatial": {"bbox": [[0, 0, 2785740.0, 9726690.0]]}}}
        self.assertIsNone(extract_collection_bbox(col))

    def test_multi_year_layer_series_grouping_and_qml_normalization(self):
        stem = strip_block_prefix(
            "jharkhand_dumka_masalia_land_use_land_cover_raster_2023",
            state="jharkhand",
            district="dumka",
            block="masalia",
        )
        key, year = parse_layer_key_and_year(stem)
        self.assertEqual(key, "land_use_land_cover_raster")
        self.assertEqual(year, "2023")

        # Keep vector layer names with embedded years intact
        vkey, vyear = parse_layer_key_and_year("antyodaya_2020_vector")
        self.assertEqual(vkey, "antyodaya_2020_vector")
        self.assertIsNone(vyear)

        self.assertEqual(
            normalize_qml_url(
                "https://raw.githubusercontent.com/core-stack-org/QGIS-Styles/refs/heads/main/Land/x.qml"
            ),
            "https://raw.githubusercontent.com/core-stack-org/QGIS-Styles/main/Land/x.qml",
        )

    def test_dual_root_failover_and_wms_derivation(self):
        primary = "https://primary.example/catalog.json"
        mirror = "https://mirror.example/root/catalog.json"
        calls = []

        def fake_get(url: str, _timeout: int) -> bytes:
            calls.append(url)
            if url.startswith("https://primary.example"):
                raise OSError("primary offline")
            if url == mirror:
                return json.dumps({"type": "Catalog", "id": "mirror_ok", "links": []}).encode("utf-8")
            raise OSError("404")

        with tempfile.TemporaryDirectory() as tmp:
            client = CoreStackStacClient(
                primary_root_url=primary,
                mirror_root_url=mirror,
                cache_dir=Path(tmp),
                http_get_bytes=fake_get,
            )
            url, doc = client.fetch_root_catalog(use_cache=False)
            self.assertEqual(url, mirror)
            self.assertEqual(doc["id"], "mirror_ok")
            self.assertEqual(calls, [primary, mirror])

        wms = derive_wms_url_from_wcs_or_wfs(
            "https://geoserver.core-stack.org:8443/geoserver/clart/wcs?service=WCS&version=2.0.1&request=GetCoverage&CoverageId=clart:dumka_masalia_clart&format=geotiff"
        )
        self.assertEqual(
            wms,
            ("https://geoserver.core-stack.org:8443/geoserver/clart/wms", "clart:dumka_masalia_clart"),
        )

    def test_parse_stac_item_extracts_classification_and_table_columns(self):
        item = parse_stac_item_doc(
            {
                "id": "jharkhand_dumka_masalia_clart_raster",
                "bbox": [86.9, 23.9, 87.3, 24.3],
                "properties": {
                    "title": "CLART",
                    "description": "CLART desc",
                    "proj:code": "EPSG:EPSG:4326",
                    "gsd": 30.0,
                },
                "assets": {
                    "data": {
                        "href": "https://geoserver.core-stack.org:8443/geoserver/clart/wcs?CoverageId=x",
                        "type": "image/tiff; application=geotiff",
                        "classification:classes": [
                            {"value": 1, "name": "Good_recharge", "color_hint": "4ee323"}
                        ],
                    },
                    "style": {"href": "https://raw.githubusercontent.com/core-stack-org/QGIS-Styles/main/Hydrology/CLART-Layer-Style.qml"},
                },
            },
            "https://catalog.stac.core-stack.org/item.json",
        )
        self.assertTrue(item.is_raster)
        self.assertEqual(item.proj_code, "EPSG:4326")
        self.assertEqual(len(item.classification_classes), 1)


if __name__ == "__main__":
    unittest.main()
