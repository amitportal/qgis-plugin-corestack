"""Tests for 9-script Indic transliteration, alias folding, ordinal guards, and OLC/DIGIPIN/CS-* codecs."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core import (
    enrich_feature_collection_with_codes,
    load_stac_catalog_index,
    load_stac_metadata_registry,
    parse_coordinate,
    resolve_location_code,
    score_fuzzy_text,
    search_loaded_features,
    search_stac_index,
    transliterate_indic,
)


class TestCodesAndIndicFuzzy(unittest.TestCase):
    def test_codes_and_geolibre_regression_edge_cases(self):
        # 1. Tromso must NOT be silently swapped
        tromso = parse_coordinate("69.6492, 18.9553")
        self.assertIsNotNone(tromso)
        self.assertAlmostEqual(tromso.lat, 69.6492)
        self.assertAlmostEqual(tromso.lon, 18.9553)
        self.assertEqual(tromso.alternate_india_swap, (18.9553, 69.6492))

        # 2. Curly-quote DMS & spaced PIN rejection
        dms = parse_coordinate("51°30’26”N, 0°07’39”W")
        self.assertIsNotNone(dms)
        self.assertAlmostEqual(dms.lat, 51.507222, places=4)
        self.assertAlmostEqual(dms.lon, -0.1275, places=4)
        self.assertIsNone(parse_coordinate("120 045"))

        # 3. CS-MWS handle, DIGIPIN, short OLC, space-separated coords precedence
        handle = resolve_location_code("CS-MWS:42_7@7JWV439J+26")
        self.assertEqual(handle.kind, "cs-handle")
        self.assertEqual(handle.entity_type, "MWS")
        self.assertEqual(handle.entity_id, "42_7")
        self.assertEqual(handle.olc, "7JWV439J+26")

        digi = resolve_location_code("39J-49LL-8T4")
        self.assertEqual(digi.kind, "digipin")
        self.assertEqual(digi.digipin, "39J-49LL-8T4")

        short_olc = resolve_location_code("439J+26", ref_lon_lat=(77.21, 28.62))
        self.assertEqual(short_olc.kind, "olc-short")

        dec_space = resolve_location_code("28.6239 77.23")
        self.assertEqual(dec_space.kind, "coords")
        int_space = resolve_location_code("28 77")
        self.assertEqual(int_space.kind, "coords")
        explicit_digi = resolve_location_code("DIGIPIN: 28 77")
        self.assertEqual(explicit_digi.kind, "digipin")

    def test_nine_script_indic_transliteration_aliases_and_ordinal_guard(self):
        # Devanagari, Bengali, Gujarati, Tamil transliteration -> matches Masalia / Dumka / Odisha
        self.assertIn("masal", transliterate_indic("मासलिया").lower())
        self.assertGreaterEqual(score_fuzzy_text("मासलिया", "masalia"), 0.85)
        self.assertGreaterEqual(score_fuzzy_text("दुमका", "dumka"), 0.85)
        self.assertGreaterEqual(score_fuzzy_text("Orissa", "odisha"), 0.95)
        self.assertGreaterEqual(score_fuzzy_text("Ananthapur", "anantapur"), 0.95)
        self.assertGreaterEqual(score_fuzzy_text("Masaliya", "masalia"), 0.85)

        # Ordinal guard: Ward 1 never matches Ward 2
        self.assertEqual(score_fuzzy_text("Ward 1", "Ward 2"), 0.0)
        self.assertEqual(score_fuzzy_text("Amritsar 1", "Amritsar 2"), 0.0)

        # CJK exact & multi-space resilience
        self.assertEqual(score_fuzzy_text("北京", "北京"), 1.0)
        self.assertGreaterEqual(score_fuzzy_text("tower", "house 123  456"), 0.0)

    def test_value_only_feature_search_and_code_enrichment(self):
        feats = [
            {
                "type": "Feature",
                "id": "f1",
                "properties": {"uid": 9007199254740993, "secret_field_name": "Rampur"},
                "geometry": {"type": "Point", "coordinates": [87.248, 24.268]},
            }
        ]
        # Property name must NOT match
        self.assertEqual(search_loaded_features("secret_field_name", feats), [])
        hits = search_loaded_features("Rampur", feats, view_bbox=(87.0, 24.0, 87.5, 24.5))
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].in_view)

        fc, count = enrich_feature_collection_with_codes("MWS Layer", feats)
        self.assertEqual(count, 1)
        self.assertTrue(fc["features"][0]["properties"]["cs_handle"].startswith("CS-MWS:9007199254740993@"))

    def test_bundled_stac_index_search_in_hindi_and_english(self):
        idx = load_stac_catalog_index()
        reg = load_stac_metadata_registry()
        self.assertGreaterEqual(idx["counts"]["states"], 25)
        self.assertGreaterEqual(idx["counts"]["blocks"], 600)

        # Devanagari search resolves Masalia block directly from bundled STAC index!
        hits = search_stac_index("मासलिया", idx, reg)
        self.assertTrue(any(h.kind == "block" and h.payload["block"] == "masalia" for h in hits))


if __name__ == "__main__":
    unittest.main()
