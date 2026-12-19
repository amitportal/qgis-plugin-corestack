#!/usr/bin/env python3
"""Build upload-ready Full-HD (1920x1080, 30fps) YouTube Tutorial videos for
CoRE Stack Explorer for QGIS (v0.4.2) in BOTH Indian English and Hindi.

Features:
- Natural Indian neural voices via edge-tts:
    * Indian English: en-IN-PrabhatNeural (default) or en-IN-NeerjaExpressiveNeural
    * Indian Hindi:   hi-IN-MadhurNeural (default) or hi-IN-SwaraNeural
- Millisecond-accurate .srt subtitles synced to actual audio timing
- Branded 1920x1080 CoRE Stack Intro, 3-Option Install Card, Outro Card & 1280x720 Thumbnails
  (crisp Devanagari shaping via Nirmala UI + Pillow raqm/HarfBuzz & vectorized SVG logo via cairosvg)
- All 10 clean single-focus time-series & hydrology animations + Inspector, D8 DEM/Raindrop,
  5-Model NRM Suitability & Stress-to-Gram-Sabha-Print-Map walkthroughs
- Copyright-free procedural gentle ambient underscore ducked cleanly under voiceover
- Auto-generated YOUTUBE_UPLOAD_PACK.md with exact real chapter timestamps

Usage:
  uv run --with edge-tts --with imageio-ffmpeg --with pillow --with cairosvg --with numpy \
      python3 scripts/build_youtube_tutorial.py --out-dir /path/to/outputs/youtube_tutorial
"""

from __future__ import annotations

import argparse
import asyncio
import io
import math
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cairosvg
import edge_tts
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = REPO_ROOT / "docs" / "tutorial" / "media"
BRAND_BADGE_SVG = REPO_ROOT / "assets" / "brand" / "corestack_logo_badge.svg"
BRAND_LOGO_SVG = REPO_ROOT / "assets" / "brand" / "corestack_logo.svg"

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

WIDTH = 1920
HEIGHT = 1080
FPS = 30
XFADE_DUR = 0.40


# ---------------------------------------------------------------------------
# Fonts (Latin + Devanagari with HarfBuzz/raqm shaping)
# ---------------------------------------------------------------------------
def _find_font(candidates: List[Tuple[str, int]], size: int) -> ImageFont.FreeTypeFont:
    for path_str, idx in candidates:
        p = Path(path_str)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size, index=idx)
            except Exception:
                continue
    return ImageFont.load_default()


def get_font(lang: str, size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        return _find_font(
            [
                ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
                ("/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf", 0),
            ],
            size,
        )
    if lang == "hi":
        # Nirmala.ttc: index 0 = Regular, index 1 = Bold (crisp Devanagari + Latin!)
        return _find_font(
            [
                ("/mnt/c/Windows/Fonts/Nirmala.ttc", 1 if bold else 0),
                ("/mnt/c/Windows/Fonts/mangalb.ttf" if bold else "/mnt/c/Windows/Fonts/mangal.ttf", 0),
                ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 0),
            ],
            size,
        )
    return _find_font(
        [
            ("/mnt/c/Windows/Fonts/segoeuib.ttf" if bold else "/mnt/c/Windows/Fonts/segoeui.ttf", 0),
            ("/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf" if bold else "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
        ],
        size,
    )


def _render_svg_rgba(svg_path: Path, size: int) -> Image.Image:
    raw = cairosvg.svg2png(url=str(svg_path), output_width=size, output_height=size)
    return Image.open(io.BytesIO(raw)).convert("RGBA")


# ---------------------------------------------------------------------------
# Synchronized Dual-Language Storyboard (17 Beats -> 8 YouTube Chapters)
# ---------------------------------------------------------------------------
@dataclass
class BeatSpec:
    beat_id: str
    chapter_idx: int
    chapter_en: str
    chapter_hi: str
    pill_en: str
    pill_hi: str
    visual_kind: str  # "card_intro", "card_mosaic", "card_install", "still_pair", "clip", "clip_pair", "clip_then_still", "card_outro"
    sources: List[str]
    loop_clip: bool
    narration_en: str
    narration_hi: str


BEATS: List[BeatSpec] = [
    BeatSpec(
        beat_id="01_intro",
        chapter_idx=1,
        chapter_en="Introducing CoRE Stack Explorer for QGIS (v0.4.2)",
        chapter_hi="परिचय: क्यूजीआईएस के लिए कोर स्टैक एक्सप्लोरर (v0.4.2)",
        pill_en="",
        pill_hi="",
        visual_kind="card_intro",
        sources=[],
        loop_clip=False,
        narration_en=(
            "Namaste and welcome! Have you ever wanted to watch an entire Indian tehsil breathe across monsoon storms, "
            "surface runoff, groundwater recharge, village ponds, flowing rivers, and eight years of crop cycles — all live inside QGIS? "
            "Meet CoRE Stack Explorer version zero point four point two — a free, open-source, zero-dependency QGIS plugin "
            "built for watershed planners, NGOs, Gram Sabhas, and researchers across India."
        ),
        narration_hi=(
            "नमस्ते और स्वागत है! क्या आपने कभी पूरे एक भारतीय तहसील या ब्लॉक को मानसून की बारिश, सतही बहाव, भूजल रिचार्ज, "
            "गाँव के तालाबों, बहती नदियों और आठ साल के फसल चक्रों के साथ क्यू-जी-आई-एस में लाइव बदलते हुए देखा है? "
            "मिलिए कोर स्टैक एक्सप्लोरर वर्ज़न शून्य दशमलव चार दशमलव दो से — एक पूरी तरह मुफ्त और ओपन-सोर्स क्यू-जी-आई-एस प्लगइन, "
            "जो भारत के वॉटरशेड प्लानर्स, स्वयंसेवी संस्थाओं, ग्राम सभाओं और शोधकर्ताओं के लिए बनाया गया है।"
        ),
    ),
    BeatSpec(
        beat_id="02_highlights_mosaic",
        chapter_idx=1,
        chapter_en="Introducing CoRE Stack Explorer for QGIS (v0.4.2)",
        chapter_hi="परिचय: क्यूजीआईएस के लिए कोर स्टैक एक्सप्लोरर (v0.4.2)",
        pill_en="MASALIA BLOCK · DUMKA, JHARKHAND",
        pill_hi="मासलिया ब्लॉक · दुमका, झारखंड",
        visual_kind="card_mosaic",
        sources=[
            "s02_surface_runoff_peak.png",
            "s06_waterbodies_kharif_vs_zaid.png",
            "s08_mws_inflow_outflow_closeup.png",
            "s09_crop_cycles_lulc_2024.png",
        ],
        loop_clip=False,
        narration_en=(
            "Everything you will see in this tutorial is captured live inside QGIS using real open CoRE Stack data "
            "for Masalia Block in Dumka District, Jharkhand — covering sixty-seven micro-watersheds, over thirteen hundred village ponds, "
            "and nearly a decade of satellite and hydrological observations, with zero local server setup."
        ),
        narration_hi=(
            "इस ट्यूटोरियल में आप जो भी देखेंगे, वह सब झारखंड के दुमका ज़िले के मासलिया ब्लॉक के वास्तविक ओपन कोर स्टैक डेटा पर "
            "क्यू-जी-आई-एस के अंदर लाइव रिकॉर्ड किया गया है — जिसमें सड़सठ माइक्रो-वॉटरशेड, तेरह सौ से ज़्यादा गाँव के तालाब "
            "और लगभग एक दशक का सैटेलाइट व जल-संतुलन डेटा शामिल है, बिना किसी लोकल सर्वर के।"
        ),
    ),
    BeatSpec(
        beat_id="03_install",
        chapter_idx=2,
        chapter_en="1-Click Install in QGIS (3.28+ & 4.x)",
        chapter_hi="क्यूजीआईएस में 1-क्लिक इंस्टॉलेशन (3.28+ और 4.x)",
        pill_en="",
        pill_hi="",
        visual_kind="card_install",
        sources=["01_explorer_overview.png"],
        loop_clip=False,
        narration_en=(
            "Installing takes less than thirty seconds on both QGIS three point two eight and QGIS four. "
            "CoRE Stack Explorer has been submitted to the official QGIS Plugins Portal, currently pending moderator approval. "
            "Meanwhile, you can install it immediately today in two ways: either add our auto-updating CoRE Stack plugin repository URL "
            "inside QGIS Plugin Manager settings, or download the release zip directly from GitHub and choose Install from ZIP. "
            "No Python pip installs are required, and two toolbar icons appear immediately: CoRE Stack Explorer and CoRE Stack Inspector."
        ),
        narration_hi=(
            "इसे इंस्टॉल करने में तीस सेकंड से भी कम समय लगता है, और यह क्यू-जी-आई-एस तीन दशमलव दो आठ और क्यू-जी-आई-एस चार, दोनों पर चलता है। "
            "कोर स्टैक एक्सप्लोरर को ऑफिशियल क्यू-जी-आई-एस प्लगइन पोर्टल पर सबमिट कर दिया गया है, जो अभी मॉडरेटर अप्रूवल की प्रक्रिया में है। "
            "तब तक आप इसे आज ही दो आसान तरीकों से इंस्टॉल कर सकते हैं: क्यू-जी-आई-एस प्लगइन मैनेजर में हमारी ऑटो-अपडेटिंग रिपॉज़िटरी यू-आर-एल जोड़ें, "
            "या गिटहब से सीधे ज़िप फाइल डाउनलोड करके इंस्टॉल फ्रॉम ज़िप चुनें। किसी अतिरिक्त पाइथन पैकेज की ज़रूरत नहीं पड़ती, "
            "और टूलबार पर तुरंत दो आइकन दिखने लगते हैं: कोर स्टैक एक्सप्लोरर और कोर स्टैक इंस्पेक्टर।"
        ),
    ),
    BeatSpec(
        beat_id="04_layers_bundles",
        chapter_idx=3,
        chapter_en="720+ Live Landscapes, 6 Guided NRM Bundles & Zero-Duplicate Caching",
        chapter_hi="720+ ब्लॉक, 6 गाइडेड एनआरएम बंडल और स्मार्ट कैशिंग",
        pill_en="CH 3 · LIVE STAC CATALOG & 6 NRM BUNDLES",
        pill_hi="अध्याय 3 · लाइव स्टैक कैटलॉग और 6 एनआरएम बंडल",
        visual_kind="still_pair",
        sources=["01_explorer_overview.png", "02_styled_watershed_layers.png"],
        loop_clip=False,
        narration_en=(
            "In the Layers tab, the plugin quietly syncs with CoRE Stack's live open STAC API across more than seven hundred twenty blocks "
            "in twenty-five states — so newly published regions and layers appear automatically. "
            "Search in English or nine Indian scripts, pick any of the six Guided NRM Methodology Bundles — from Know Your Landscape and CLART water structures "
            "to drought, restoration, soil health, and SHRUG socio-environmental overlays — and preview a transparent pre-flight manifest "
            "showing exactly which layers are already on your map, cached on disk, or ready to download. "
            "Every layer loads auto-styled with official CoRE Stack cartography and zero duplicates."
        ),
        narration_hi=(
            "लेयर्स टैब में यह प्लगइन कोर स्टैक के लाइव ओपन स्टैक ए-पी-आई से पच्चीस से अधिक राज्यों के सात सौ बीस से ज़्यादा ब्लॉकों को अपने-आप सिंक कर लेता है, "
            "ताकि हर नया ब्लॉक और नई लेयर तुरंत दिखाई दे। आप अंग्रेज़ी या नौ भारतीय भाषाओं में खोज सकते हैं और छह गाइडेड एन-आर-एम बंडल में से चुन सकते हैं — "
            "जैसे नो योर लैंडस्केप, क्लार्ट जल संरचना प्लानिंग, सूखा, वन बहाली, मिट्टी स्वास्थ्य या श्रग सामाजिक-आर्थिक डेटा। "
            "डाउनलोड से पहले ही यह साफ दिखा देता है कि कौन सी लेयर मैप पर है, कौन सी लोकल कैश में है और कौन सी डाउनलोड होगी — "
            "और हर लेयर ऑफिशियल कोर स्टैक रंगों के साथ बिना किसी डुप्लिकेट के लोड होती है।"
        ),
    ),
    BeatSpec(
        beat_id="05_inspector",
        chapter_idx=4,
        chapter_en="CoRE Stack Inspector: Pixel Meaning, Polygon Highlight & Water-Budget Charts",
        chapter_hi="कोर स्टैक इंस्पेक्टर: पिक्सेल अर्थ, पॉलीगॉन हाइलाइट और जल-बजट चार्ट",
        pill_en="CH 4 · LIVE CORE STACK INSPECTOR",
        pill_hi="अध्याय 4 · लाइव कोर स्टैक इंस्पेक्टर",
        visual_kind="clip",
        sources=["clip_01_inspector_walkthrough.mp4"],
        loop_clip=False,
        narration_en=(
            "Now click the CoRE Stack Inspector magnifying lens and click anywhere on your map. "
            "Instantly, the exact micro-watershed polygon lights up on the canvas. "
            "The Inspector decodes every underlying raster pixel — telling you its thirty-meter CLART recharge zone and recommended NRM structures, "
            "plots twenty-seventeen to twenty-twenty-four land-use pixel shifts, and converts CoRE Stack's serialized JSON water-balance columns "
            "directly into readable annual tables and embedded hydrological charts — with zero raw JSON clutter."
        ),
        narration_hi=(
            "अब टूलबार से कोर स्टैक इंस्पेक्टर चुनें और मैप पर कहीं भी क्लिक करें। "
            "तुरंत ही वह सटीक माइक्रो-वॉटरशेड पॉलीगॉन मैप पर हाइलाइट हो जाता है। "
            "इंस्पेक्टर हर रास्टर पिक्सेल का अर्थ समझाता है — जैसे तीस मीटर क्लार्ट भूजल रिचार्ज ज़ोन और उपयुक्त जल संरचनाएँ, "
            "दो हज़ार सत्रह से चौबीस तक के भूमि-उपयोग बदलाव दिखाता है, और कोर स्टैक के जटिल जेसन जल-संतुलन डेटा को "
            "सीधे साफ़ वार्षिक तालिकाओं और विज़ुअल चार्ट में बदल देता है।"
        ),
    ),
    BeatSpec(
        beat_id="06_wb_rainfall",
        chapter_idx=5,
        chapter_en="Complete Water Balance (P → RunOff → ET → ΔG → G)",
        chapter_hi="संपूर्ण पाक्षिक जल संतुलन (वर्षा → बहाव → ET → रिचार्ज → भूजल भंडार)",
        pill_en="ACT 1 · WATER BALANCE (1/5) · RAINFALL (P)",
        pill_hi="भाग 1 · जल संतुलन (1/5) · वर्षा (P)",
        visual_kind="clip",
        sources=["anim_01_rainfall_precipitation_cycle.mp4"],
        loop_clip=False,
        narration_en=(
            "Now let's watch CoRE Stack's fortnightly time-series data unfold one clean indicator at a time — "
            "so you can truly see spatial and temporal variation inside a single tehsil. "
            "First, fourteen-day Rainfall, or Precipitation: watch monsoon storm cells sweep unevenly across Masalia's sixty-five micro-watersheds, "
            "jumping from zero millimeter dry spells to localized monsoon bursts of nearly one hundred ninety millimeters in a single fortnight."
        ),
        narration_hi=(
            "अब आइए कोर स्टैक के पाक्षिक टाइम-सीरीज़ डेटा को एक-एक कर साफ़ और बिना भीड़-भाड़ वाले व्यू में देखते हैं, "
            "ताकि एक ही तहसील के भीतर समय और स्थान का अंतर स्पष्ट दिखे। "
            "सबसे पहले चौदह-दिवसीय वर्षा: देखिए कैसे मानसून के बादल मासलिया के पैंसठ माइक्रो-वॉटरशेड में असमान रूप से बरसते हैं — "
            "शून्य मिलीमीटर सूखे पखवाड़े से लेकर एक ही पखवाड़े में लगभग एक सौ नब्बे मिलीमीटर की तेज़ मानसूनी बारिश तक।"
        ),
    ),
    BeatSpec(
        beat_id="07_wb_runoff",
        chapter_idx=5,
        chapter_en="Complete Water Balance (P → RunOff → ET → ΔG → G)",
        chapter_hi="संपूर्ण पाक्षिक जल संतुलन (वर्षा → बहाव → ET → रिचार्ज → भूजल भंडार)",
        pill_en="ACT 1 · WATER BALANCE (2/5) · SURFACE RUNOFF (Q)",
        pill_hi="भाग 1 · जल संतुलन (2/5) · सतही बहाव (RunOff)",
        visual_kind="clip",
        sources=["anim_02_surface_runoff_pulse.mp4"],
        loop_clip=False,
        narration_en=(
            "Second, where does that rain go? Look at fourteen-day Surface Runoff during the very same monsoon pulse. "
            "The spatial contrast inside one block is dramatic: steep and impervious eastern watersheds shed up to one hundred forty millimeters of runoff, "
            "while flatter recharge catchments shed under fifteen millimeters — immediately pinpointing where check dams and water-harvesting structures will have the biggest impact."
        ),
        narration_hi=(
            "दूसरा, यह बारिश का पानी जाता कहाँ है? उसी मानसूनी पखवाड़े में चौदह-दिवसीय सतही बहाव यानी रन-ऑफ़ को देखिए। "
            "एक ही ब्लॉक के भीतर कितना गहरा अंतर है: ढलान वाले पूर्वी माइक्रो-वॉटरशेड में एक सौ चालीस मिलीमीटर तक पानी बहकर निकल जाता है, "
            "जबकि समतल रिचार्ज क्षेत्रों में पंद्रह मिलीमीटर से भी कम बहाव होता है — इससे तुरंत पता चलता है कि चेक डैम और जल संचयन कहाँ सबसे ज़्यादा प्रभावी होंगे।"
        ),
    ),
    BeatSpec(
        beat_id="08_wb_et",
        chapter_idx=5,
        chapter_en="Complete Water Balance (P → RunOff → ET → ΔG → G)",
        chapter_hi="संपूर्ण पाक्षिक जल संतुलन (वर्षा → बहाव → ET → रिचार्ज → भूजल भंडार)",
        pill_en="ACT 1 · WATER BALANCE (3/5) · EVAPOTRANSPIRATION (ET)",
        pill_hi="भाग 1 · जल संतुलन (3/5) · वाष्पोत्सर्जन (ET)",
        visual_kind="clip",
        sources=["anim_03_evapotranspiration_crop_water_use.mp4"],
        loop_clip=False,
        narration_en=(
            "Third, fourteen-day Evapotranspiration shows living crops and vegetation actively consuming water across the landscape — "
            "surging past eighty-five millimeters per fortnight during peak Kharif and Rabi crop growth, "
            "and dropping below five millimeters in parched summer months while irrigated canal pockets stay green."
        ),
        narration_hi=(
            "तीसरा, चौदह-दिवसीय वाष्पोत्सर्जन यानी ई-टी यह दिखाता है कि फसलें और वनस्पति ज़मीन से कितना पानी उपयोग कर रही हैं — "
            "खरीफ़ और रबी की मुख्य फसल अवधि में यह पचासी मिलीमीटर प्रति पखवाड़ा से ऊपर पहुँच जाता है, "
            "और भीषण गर्मी में पाँच मिलीमीटर से नीचे गिर जाता है जबकि सिंचित इलाकों में नमी बनी रहती है।"
        ),
    ),
    BeatSpec(
        beat_id="09_wb_deltag",
        chapter_idx=5,
        chapter_en="Complete Water Balance (P → RunOff → ET → ΔG → G)",
        chapter_hi="संपूर्ण पाक्षिक जल संतुलन (वर्षा → बहाव → ET → रिचार्ज → भूजल भंडार)",
        pill_en="ACT 1 · WATER BALANCE (4/5) · RECHARGE VS DRAFT (ΔG)",
        pill_hi="भाग 1 · जल संतुलन (4/5) · भूजल रिचार्ज बनाम दोहन (ΔG)",
        visual_kind="clip",
        sources=["anim_04_groundwater_recharge_vs_draft_deltag.mp4"],
        loop_clip=False,
        narration_en=(
            "Fourth, what actually remains underground? Watch Delta-G — fortnightly groundwater recharge versus pumping draft. "
            "During Kharif rains, aquifers light up bright emerald with plus fifty-nine millimeters of average recharge — "
            "then flip to warm orange and crimson at minus thirty-seven millimeters as Rabi and Zaid pumping draws down the water table."
        ),
        narration_hi=(
            "चौथा, आखिर ज़मीन के नीचे बचता कितना पानी है? डेल्टा-जी को देखिए — पाक्षिक भूजल रिचार्ज बनाम पंपिंग दोहन। "
            "खरीफ़ की बारिश में जलभृत गहरे हरे रंग में चमक उठते हैं, जहाँ औसतन उनसठ मिलीमीटर रिचार्ज होता है — "
            "और फिर रबी व ज़ायद की सिंचाई के दौरान यही मानचित्र नारंगी और गहरे लाल रंग में बदलकर भूजल गिरावट को साफ दिखा देता है।"
        ),
    ),
    BeatSpec(
        beat_id="10_wb_storage",
        chapter_idx=5,
        chapter_en="Complete Water Balance (P → RunOff → ET → ΔG → G)",
        chapter_hi="संपूर्ण पाक्षिक जल संतुलन (वर्षा → बहाव → ET → रिचार्ज → भूजल भंडार)",
        pill_en="ACT 1 · WATER BALANCE (5/5) · CUMULATIVE STORAGE (G)",
        pill_hi="भाग 1 · जल संतुलन (5/5) · संचयी भूजल भंडार (G)",
        visual_kind="clip",
        sources=["anim_05_groundwater_storage_cycle.mp4"],
        loop_clip=False,
        narration_en=(
            "And fifth, Cumulative Groundwater Storage — G — tracks net underground reserves across the entire year. "
            "Notice how western micro-watersheds build healthy reserves exceeding three hundred thirty millimeters, "
            "while chronic deficit pockets appear in pink on the eastern fringe — all inside the same tehsil."
        ),
        narration_hi=(
            "और पाँचवाँ, संचयी भूजल भंडार यानी जी, पूरे वर्ष ज़मीन के नीचे कुल जमा पानी का हिसाब दिखाता है। "
            "ध्यान दीजिए कि पश्चिमी माइक्रो-वॉटरशेड में तीन सौ तीस मिलीमीटर से अधिक का मज़बूत भूजल भंडार बनता है, "
            "जबकि ठीक उसी तहसील के पूर्वी हिस्से में लगातार भूजल घाटा गुलाबी रंग में साफ उभरकर दिखता है।"
        ),
    ),
    BeatSpec(
        beat_id="11_waterbodies",
        chapter_idx=6,
        chapter_en="Village Ponds, Flowing Rivers & Canals, MWS In/Out & D8 DEM Flow",
        chapter_hi="गाँव के तालाब, बहती नदियाँ-नहरें, MWS इन/आउट और D8 टेरेन फ्लो",
        pill_en="ACT 2 · 1,311 VILLAGE PONDS (KHARIF → RABI → ZAID)",
        pill_hi="भाग 2 · 1,311 गाँव के तालाब (खरीफ़ → रबी → ज़ायद)",
        visual_kind="clip",
        sources=["anim_06_waterbodies_kharif_rabi_zaid_clean.mp4"],
        loop_clip=False,
        narration_en=(
            "Next, zoom cleanly into Masalia's one thousand three hundred eleven village ponds and reservoirs with zero overlapping lines. "
            "Watch individual village tanks breathe across four consecutive years — brimming deep navy in Kharif monsoon, "
            "receding through Rabi winter, and drying to golden-amber beds in Zaid summer, with live brimming, wet, and dry pond counters "
            "that pinpoint exactly which ponds deserve rejuvenation."
        ),
        narration_hi=(
            "अब बिना किसी अतिरिक्त रेखा की भीड़ के मासलिया के एक हज़ार तीन सौ ग्यारह गाँव के तालाबों और जलाशयों को करीब से देखिए। "
            "लगातार चार वर्षों के खरीफ़, रबी और ज़ायद चक्र में हर तालाब को सांस लेते हुए देखें — मानसून में गहरे नीले रंग से लबालब भरना, "
            "सर्दियों में घटना और गर्मियों में सुनहरे सूखे तल में बदल जाना। नीचे लाइव गिनती बताती है कि किन तालाबों का जीर्णोद्धार सबसे ज़रूरी है।"
        ),
    ),
    BeatSpec(
        beat_id="12_rivers_canals",
        chapter_idx=6,
        chapter_en="Village Ponds, Flowing Rivers & Canals, MWS In/Out & D8 DEM Flow",
        chapter_hi="गाँव के तालाब, बहती नदियाँ-नहरें, MWS इन/आउट और D8 टेरेन फ्लो",
        pill_en="ACT 3 · RIVERS, MAYURAKSHI CANAL & STRAHLER STREAMS",
        pill_hi="भाग 3 · नदियाँ, मयूरक्षी नहर और स्ट्राहलर जलधाराएँ",
        visual_kind="clip",
        sources=["anim_07_rivers_canals_streams_flow_clean.mp4"],
        loop_clip=True,
        narration_en=(
            "Switch to Flowing Hydrology to see the clean arterial water network come alive. "
            "Using the thirty-meter DEM, CoRE Stack Explorer automatically orients every major river in royal blue, "
            "the Mayurakshi Left Bank Irrigation Canal in vivid violet, and Strahler order three to seven trunk streams strictly downhill — "
            "rendering smooth, crash-proof native animated arrowheads across both QGIS three and QGIS four."
        ),
        narration_hi=(
            "अब बहते हुए जल नेटवर्क को साफ व्यू में देखिए। तीस मीटर डिजिटल एलिवेशन मॉडल की मदद से "
            "कोर स्टैक एक्सप्लोरर प्रमुख नदियों को गहरे नीले रंग में, मयूरक्षी सिंचाई नहर को चमकदार बैंगनी रंग में "
            "और स्ट्राहलर ऑर्डर तीन से सात की मुख्य जलधाराओं को अपने-आप ढलान की दिशा में संरेखित कर देता है — "
            "और क्यू-जी-आई-एस के नेटिव एनिमेटेड तीरों से पानी का प्रवाह लाइव दिखाता है।"
        ),
    ),
    BeatSpec(
        beat_id="13_mws_inout",
        chapter_idx=6,
        chapter_en="Village Ponds, Flowing Rivers & Canals, MWS In/Out & D8 DEM Flow",
        chapter_hi="गाँव के तालाब, बहती नदियाँ-नहरें, MWS इन/आउट और D8 टेरेन फ्लो",
        pill_en="ACT 3 · CLICK ANY MWS — EXACT ENTRY & EXIT GATES",
        pill_hi="भाग 3 · किसी भी MWS के प्रवेश व निकास द्वार",
        visual_kind="clip",
        sources=["anim_08_mws_inflow_outflow_closeup.mp4"],
        loop_clip=True,
        narration_en=(
            "Click any single micro-watershed — like MWS twelve underscore three four seven four eight nine — and press MWS In-Out. "
            "Immediately you see how water enters through cyan boundary gates fed by twenty-three upstream watersheds covering over nineteen thousand hectares, "
            "how rivers, streams, and the violet Mayurakshi Canal flow through it, and where water exits through red downstream pour points — "
            "or whether a catchment is a pure headwater ridge relying one hundred percent on local rainfall."
        ),
        narration_hi=(
            "किसी भी एक माइक्रो-वॉटरशेड पर क्लिक करें और एम-डब्ल्यू-एस इन-आउट दबाएँ। "
            "तुरंत ही आपको दिख जाता है कि ऊपरी तेईस जलग्रहण क्षेत्रों से आने वाला पानी किन सियान प्रवेश द्वारों से अंदर आता है, "
            "भीतर कौन-सी नदियाँ, नाले और बैंगनी मयूरक्षी नहर बहती है, और लाल निकास बिंदुओं से पानी किस निचले क्षेत्र में बाहर निकलता है — "
            "या फिर क्या वह इलाका एक हेडवॉटर रिज है जो पूरी तरह स्थानीय वर्षा पर निर्भर है।"
        ),
    ),
    BeatSpec(
        beat_id="14_dem_raindrop",
        chapter_idx=6,
        chapter_en="Village Ponds, Flowing Rivers & Canals, MWS In/Out & D8 DEM Flow",
        chapter_hi="गाँव के तालाब, बहती नदियाँ-नहरें, MWS इन/आउट और D8 टेरेन फ्लो",
        pill_en="ACT 3 · D8 DEM TERRAIN FLOW & DROP-A-RAINDROP",
        pill_hi="भाग 3 · D8 टेरेन रनऑफ और रेनड्रॉप ट्रेसर",
        visual_kind="clip",
        sources=["clip_07_raindrop_and_dem_terrain_flow.mp4"],
        loop_clip=True,
        narration_en=(
            "Want terrain-level flow detail anywhere on Earth? Run the D8 DEM Terrain Flow simulator to map hillslope arrows, "
            "collector nalas, major valley corridors, and sixty natural ponding sinks — then drop a single Raindrop anywhere on the map "
            "to trace over twenty-three kilometers of overland hillslope to river descent, complete with an inline longitudinal elevation profile."
        ),
        narration_hi=(
            "अगर आपको ज़मीन की बारीक ढलान समझनी है, तो डी-एट टेरेन फ्लो सिम्युलेटर चलाएँ — जो पहाड़ी ढलान के तीर, "
            "छोटे नाले, मुख्य घाटी गलियारे और साठ प्राकृतिक जल-भराव गड्ढे दिखाता है। "
            "फिर मैप पर कहीं भी एक रेनड्रॉप गिराएँ और देखें कि पानी की एक बूंद तेईस किलोमीटर तक बहते हुए नदी के मुहाने तक कैसे पहुँचती है, "
            "पूरी ऊँचाई प्रोफ़ाइल चार्ट के साथ।"
        ),
    ),
    BeatSpec(
        beat_id="15_crop_cycles",
        chapter_idx=7,
        chapter_en="8–9 Years of 10m Crop Cycles & Cropping Intensity Across 65 MWS",
        chapter_hi="8-9 वर्षों के 10 मीटर फसल चक्र और क्रॉपिंग इंटेंसिटी",
        pill_en="ACT 4 · 8-YR 10m LULC & 9-YR CROPPING INTENSITY",
        pill_hi="भाग 4 · 8-वर्षीय 10m फसल चक्र और 9-वर्षीय क्रॉपिंग इंटेंसिटी",
        visual_kind="clip_pair",
        sources=[
            "anim_09_crop_cycles_lulc_8year_2017_2024.mp4",
            "anim_10_cropping_intensity_9year_2017_2025.mp4",
        ],
        loop_clip=False,
        narration_en=(
            "Now watch eight consecutive agricultural years of ten-meter IndiaSAT Land Use and Land Cover through QGIS's native Temporal Controller. "
            "Single-Kharif rainfed fields glow bright lime, double-cropped Kharif-plus-Rabi corridors appear in coral, forests in deep green, and water in rich blue. "
            "Paired with nine years of micro-watershed Cropping Intensity from twenty-seventeen to twenty-twenty-five, "
            "you can compare rainfed single-crop pockets at zero point five directly against intensive multi-cropped corridors reaching one point eight two — "
            "revealing where protective irrigation can unlock a second crop."
        ),
        narration_hi=(
            "अब क्यू-जी-आई-एस के नेटिव टेम्पोरल कंट्रोलर के साथ दस मीटर इंडियासैट डेटा पर लगातार आठ कृषि वर्षों के फसल चक्र देखिए। "
            "केवल खरीफ़ वाले वर्षा-आधारित खेत हल्के हरे रंग में, दोहरी फसल वाले क्षेत्र कोरल रंग में, जंगल गहरे हरे और जलाशय नीले रंग में साफ चमकते हैं। "
            "इसके साथ दो हज़ार सत्रह से पच्चीस तक के नौ वर्षों की क्रॉपिंग इंटेंसिटी को देखने पर स्पष्ट हो जाता है कि "
            "कौन से माइक्रो-वॉटरशेड एकल फसल के दबाव में हैं और किन हिस्सों में संरक्षित सिंचाई से दूसरी फसल शुरू की जा सकती है।"
        ),
    ),
    BeatSpec(
        beat_id="16_nrm_suitability",
        chapter_idx=8,
        chapter_en="5-Model NRM Suitability, Stress Scoring & Gram Sabha Print Maps",
        chapter_hi="5-मॉडल एनआरएम उपयुक्तता, स्ट्रेस स्कोरिंग और ग्राम सभा प्रिंट मैप",
        pill_en="ACT 5 · 5-MODEL NRM SITE SUITABILITY & STACD LINEAGE",
        pill_hi="भाग 5 · 5-मॉडल एनआरएम साइट उपयुक्तता और स्टैक्ड लीनिएज",
        visual_kind="clip",
        sources=["clip_08_nrm_planning_suite_and_temporal_lulc.mp4"],
        loop_clip=False,
        narration_en=(
            "Now turn those insights directly into field action. Map candidate hectares across all four built-in NRM presets — "
            "Check Dams, Percolation Tanks, Farm Ponds, and Contour Trenches — or compose your own custom multi-layer raster rules "
            "combining CLART classes with slope thresholds, and trace every dataset's scientific lineage through interactive STACD pipeline graphs."
        ),
        narration_hi=(
            "अब इन जानकारियों को सीधे ज़मीनी योजना में बदलिए। चारों बिल्ट-इन एन-आर-एम मॉडल — चेक डैम, परकोलेशन टैंक, "
            "फार्म पॉन्ड और कंटूर ट्रेंच — के लिए उपयुक्त हेक्टेयर क्षेत्र तुरंत मैप करें, "
            "या क्लार्ट और ढलान को मिलाकर अपने कस्टम मल्टी-लेयर नियम बनाएँ, और हर डेटासेट का वैज्ञानिक स्रोत स्टैक्ड लीनिएज में देखें।"
        ),
    ),
    BeatSpec(
        beat_id="17_planning_to_print_and_outro",
        chapter_idx=8,
        chapter_en="5-Model NRM Suitability, Stress Scoring & Gram Sabha Print Maps",
        chapter_hi="5-मॉडल एनआरएम उपयुक्तता, स्ट्रेस स्कोरिंग और ग्राम सभा प्रिंट मैप",
        pill_en="ACT 5 · STRESS SCORING → CHOROPLETH → A4 PRINT MAP",
        pill_hi="भाग 5 · स्ट्रेस स्कोरिंग → कोरोप्लेथ → ग्राम सभा A4 मैप",
        visual_kind="clip_then_outro",
        sources=["clip_02_watershed_analytics_to_print_map.mp4"],
        loop_clip=False,
        narration_en=(
            "Finally, score all sixty-seven micro-watersheds for groundwater stress, drought, and pond rejuvenation, "
            "style any indicator with one-click histograms and choropleths, audit every cached file in the live Downloads Ledger, "
            "and export both a standalone HTML and CSV DPR report plus a Gram-Sabha-ready A4 Print Map PDF featuring the CoRE Stack emblem. "
            "All links, real Masalia sample reports, and ten chainable QGIS Processing algorithms are in the description below. "
            "Download CoRE Stack Explorer free today, explore your own block in QGIS, and tell us in the comments what watershed workflow you want next!"
        ),
        narration_hi=(
            "अंत में, सभी सड़सठ माइक्रो-वॉटरशेड को भूजल तनाव, सूखे और तालाब जीर्णोद्धार के आधार पर रैंक करें, "
            "किसी भी इंडिकेटर पर एक क्लिक में हिस्टोग्राम और कोरोप्लेथ मैप बनाएँ, डाउनलोड लेजर में हर कैश फाइल की पारदर्शिता देखें, "
            "और ग्राम सभा बैठकों के लिए कोर स्टैक लोगो के साथ तैयार ए-फोर प्रिंट मैप पीडीएफ और एच-टी-एम-एल डी-पी-आर रिपोर्ट एक्सपोर्ट करें। "
            "डाउनलोड लिंक, मासलिया के सैंपल रिपोर्ट और दस क्यू-जी-आई-एस प्रोसेसिंग टूल नीचे डिस्क्रिप्शन में दिए गए हैं। "
            "आज ही कोर स्टैक एक्सप्लोरर मुफ्त डाउनलोड करें, अपने ब्लॉक का अध्ययन करें और कमेंट में बताएँ कि अगला ट्यूटोरियल किस विषय पर चाहिए!"
        ),
    ),
]


# ---------------------------------------------------------------------------
# Branded Graphic Card & Thumbnail Renderers (EN & HI)
# ---------------------------------------------------------------------------
def _draw_gradient_bg(w: int, h: int, top_rgb=(11, 27, 45), bot_rgb=(15, 76, 92)) -> Image.Image:
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    t = np.clip(0.75 * y + 0.25 * x, 0.0, 1.0)
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        arr[:, :, c] = np.clip(top_rgb[c] * (1.0 - t) + bot_rgb[c] * t, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _draw_rounded_box(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int, int, int],
    radius: int,
    fill: Tuple[int, ...],
    outline: Optional[Tuple[int, ...]] = None,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), cand, font=font)
        if bbox[2] - bbox[0] <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_intro_card(lang: str, out_path: Path) -> None:
    bg = _draw_gradient_bg(WIDTH, HEIGHT, (10, 22, 40), (13, 82, 92)).convert("RGBA")
    # Subtle faded background collage strip on right (map only, no dock chrome)
    plate = Image.open(MEDIA_DIR / "s09_crop_cycles_lulc_2024.png").convert("RGBA")
    plate = plate.crop((380, 120, 1340, 920)).resize((820, 680), Image.Resampling.LANCZOS)
    mask = Image.new("L", plate.size, 44)
    bg.paste(plate, (WIDTH - 920, 195), mask)

    # Dark vignette overlay over right image so text stays ultra-crisp
    ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    _draw_rounded_box(od, (90, 95, WIDTH - 90, HEIGHT - 95), 34, fill=(10, 20, 36, 215), outline=(20, 184, 166, 175), width=3)
    # Amber bottom accent bar
    od.rounded_rectangle((90, HEIGHT - 109, WIDTH - 90, HEIGHT - 95), radius=8, fill=(217, 119, 6, 255))
    bg = Image.alpha_composite(bg, ov)

    logo = _render_svg_rgba(BRAND_BADGE_SVG, 210)
    bg.alpha_composite(logo, (165, 165))

    d = ImageDraw.Draw(bg)
    f_pill = get_font(lang, 26, bold=True)
    f_title = get_font(lang, 72 if lang == "en" else 64, bold=True)
    f_sub = get_font(lang, 34 if lang == "en" else 32, bold=False)
    f_chip = get_font(lang, 24, bold=True)
    f_foot = get_font("en", 24, bold=False)

    pill_txt = "FREE & OPEN-SOURCE PYQGIS PLUGIN · v0.4.2" if lang == "en" else "निःशुल्क ओपन-सोर्स क्यूजीआईएस प्लगइन · v0.4.2"
    _draw_rounded_box(d, (415, 185, 1180 if lang == "en" else 1120, 240), 26, fill=(15, 118, 110, 245))
    d.text((442, 196), pill_txt, font=f_pill, fill=(255, 255, 255))

    title = "CoRE Stack Explorer for QGIS" if lang == "en" else "क्यूजीआईएस में कोर स्टैक एक्सप्लोरर"
    d.text((415, 260), title, font=f_title, fill=(248, 250, 252))

    subtitle = (
        "Watch a Tehsil Breathe Across Water Balance, Village Ponds, Flowing Rivers, "
        "8–9 Years of Crop Cycles, 5-Model NRM Planning & Gram Sabha Print Maps"
        if lang == "en"
        else "जल संतुलन, गाँव के तालाब, बहती नदियाँ-नहरें, 8–9 वर्षों के फसल चक्र, "
        "5-मॉडल एनआरएम प्लानिंग और ग्राम सभा प्रिंट मैप्स — सीधे QGIS में!"
    )
    y_cur = 420
    for ln in _wrap_text(d, subtitle, f_sub, 1520):
        d.text((170, y_cur), ln, font=f_sub, fill=(203, 213, 225))
        y_cur += 54

    chips = (
        ["720+ Blocks · 25+ States", "QGIS 3.28+ & QGIS 4.x", "Zero Backend Setup", "10 Clean Time-Series Animations", "AGPL-3.0 · CC-BY-4.0"]
        if lang == "en"
        else ["720+ ब्लॉक · 25+ राज्य", "QGIS 3.28+ व QGIS 4.x", "बिना सर्वर सेटअप", "10 साफ़ टाइम-सीरीज़ एनिमेशन", "AGPL-3.0 · CC-BY-4.0"]
    )
    cx, cy = 170, 625
    for ch in chips:
        bb = d.textbbox((0, 0), ch, font=f_chip)
        tw = (bb[2] - bb[0]) + 42
        if cx + tw > WIDTH - 160:
            cx = 170
            cy += 64
        _draw_rounded_box(d, (cx, cy, cx + tw, cy + 50), 24, fill=(30, 41, 59, 245), outline=(56, 189, 248, 175), width=2)
        d.text((cx + 21, cy + 10), ch, font=f_chip, fill=(224, 242, 254))
        cx += tw + 18

    foot_txt = (
        "Live Demo: Masalia Block, Dumka, Jharkhand   |   core-stack.org   |   github.com/amitportal/qgis-plugin-corestack"
        if lang == "en"
        else "लाइव डेमो: मासलिया ब्लॉक, दुमका, झारखंड   |   core-stack.org   |   github.com/amitportal/qgis-plugin-corestack"
    )
    f_fl = get_font(lang, 24, bold=False)
    d.text((170, 880), foot_txt, font=f_fl, fill=(148, 163, 184))
    bg.convert("RGB").save(str(out_path))


def render_mosaic_card(lang: str, sources: List[str], out_path: Path) -> None:
    bg = _draw_gradient_bg(WIDTH, HEIGHT, (15, 23, 42), (17, 56, 68)).convert("RGBA")
    d = ImageDraw.Draw(bg, "RGBA")
    f_hdr = get_font(lang, 34 if lang == "en" else 32, bold=True)
    f_lbl = get_font(lang, 24, bold=True)
    hdr = (
        "Masalia Block, Dumka, Jharkhand — 67 Micro-Watersheds · 1,311 Ponds · 8–9 Years Open STAC Data"
        if lang == "en"
        else "मासलिया ब्लॉक, दुमका, झारखंड — 67 माइक्रो-वॉटरशेड · 1,311 तालाब · 8–9 वर्षों का ओपन डेटा"
    )
    d.text((70, 38), hdr, font=f_hdr, fill=(248, 250, 252))

    labels = (
        [
            "1. Fortnightly Surface Runoff Hotspots (10–140 mm)",
            "2. 1,311 Village Ponds (Kharif → Rabi → Zaid)",
            "3. Click-any-MWS Inflow/Outflow & Mayurakshi Canal",
            "4. 8-Year 10m IndiaSAT Crop Cycles (2017–2024)",
        ]
        if lang == "en"
        else [
            "1. पाक्षिक सतही बहाव हॉटस्पॉट (10–140 mm)",
            "2. 1,311 गाँव के तालाब (खरीफ़ → रबी → ज़ायद)",
            "3. MWS इनफ्लो/आउटफ्लो व मयूरक्षी नहर",
            "4. 8-वर्षीय 10m इंडियासैट फसल चक्र (2017–2024)",
        ]
    )
    slots = [
        (70, 108, 865, 455),
        (985, 108, 865, 455),
        (70, 592, 865, 455),
        (985, 592, 865, 455),
    ]
    accents = [(234, 88, 12), (2, 132, 199), (8, 145, 178), (22, 163, 74)]
    for idx, (src_name, (sx, sy, sw, sh), lbl, acc) in enumerate(zip(sources, slots, labels, accents)):
        im = Image.open(MEDIA_DIR / src_name).convert("RGB")
        iw, ih = im.size
        if idx == 3:
            crop_box = (int(iw * 0.19), int(ih * 0.08), int(iw * 0.72), int(ih * 0.88))
        else:
            crop_box = (int(iw * 0.20), int(ih * 0.08), int(iw * 0.96), int(ih * 0.88))
        im_c = im.crop(crop_box).resize((sw, sh), Image.Resampling.LANCZOS)
        bg.paste(im_c, (sx, sy))
        d.rounded_rectangle((sx, sy, sx + sw, sy + sh), radius=12, fill=None, outline=(*acc, 255), width=4)
        d.rounded_rectangle((sx + 14, sy + sh - 54, sx + sw - 14, sy + sh - 10), radius=10, fill=(15, 23, 42, 232), outline=(*acc, 220), width=2)
        d.text((sx + 28, sy + sh - 47), lbl, font=f_lbl, fill=(248, 250, 252))
    bg.convert("RGB").save(str(out_path))


def render_install_card(lang: str, out_path: Path) -> None:
    bg = _draw_gradient_bg(WIDTH, HEIGHT, (11, 25, 44), (15, 72, 88)).convert("RGBA")
    logo = _render_svg_rgba(BRAND_BADGE_SVG, 110)
    bg.alpha_composite(logo, (85, 58))
    d = ImageDraw.Draw(bg)

    f_title = get_font(lang, 56 if lang == "en" else 50, bold=True)
    f_sub = get_font(lang, 28, bold=False)
    f_card_t = get_font(lang, 28 if lang == "en" else 27, bold=True)
    f_body = get_font(lang, 23, bold=False)
    f_mono = get_font("en", 16, bold=True, mono=True)
    f_badge = get_font(lang, 20, bold=True)

    title = "Install CoRE Stack Explorer in 30 Seconds" if lang == "en" else "30 सेकंड में कोर स्टैक एक्सप्लोरर इंस्टॉल करें"
    sub = "Works on QGIS 3.28+ (Qt5) & QGIS 4.x (Qt6) · Zero Local Server · Zero pip Installs" if lang == "en" else "QGIS 3.28+ (Qt5) और QGIS 4.x (Qt6) पर तैयार · कोई लोकल सर्वर या pip इंस्टॉल नहीं"
    d.text((220, 62), title, font=f_title, fill=(248, 250, 252))
    d.text((220, 134), sub, font=f_sub, fill=(186, 230, 253))

    cards = (
        [
            (
                "PENDING APPROVAL",
                (217, 119, 6),
                "Option 1: Official QGIS Portal",
                "Submitted to QGIS Official Plugins Repository (0 security, Flake8 & Qt6 issues). Once approved, install directly inside QGIS Plugin Manager.",
                "plugins.qgis.org/plugins/corestack_qgis",
            ),
            (
                "LIVE NOW · RECOMMENDED",
                (15, 118, 110),
                "Option 2: Auto-Updating Repo XML",
                "In QGIS -> Plugins -> Manage & Install -> Settings -> Add Repository URL below. Future updates arrive automatically!",
                "raw.githubusercontent.com/amitportal/\nqgis-plugin-corestack/main/repo/plugins.xml",
            ),
            (
                "LIVE NOW · 1-CLICK ZIP",
                (2, 132, 199),
                "Option 3: Direct ZIP Release",
                "Download qgis-corestack-0.4.2.zip from GitHub Releases -> QGIS Plugins -> Install from ZIP -> Install Plugin.",
                "github.com/amitportal/qgis-plugin-corestack\n/releases/latest",
            ),
        ]
        if lang == "en"
        else [
            (
                "अप्रूवल प्रक्रियाधीन",
                (217, 119, 6),
                "विकल्प 1: ऑफिशियल QGIS पोर्टल",
                "ऑफिशियल QGIS प्लगइन पोर्टल पर सबमिट (0 सुरक्षा व Qt6 त्रुटियाँ)। अप्रूवल के बाद सीधे Plugin Manager से इंस्टॉल करें।",
                "plugins.qgis.org/plugins/corestack_qgis",
            ),
            (
                "अभी लाइव · अनुशंसित",
                (15, 118, 110),
                "विकल्प 2: ऑटो-अपडेट रिपॉज़िटरी",
                "QGIS -> Plugins -> Manage & Install -> Settings -> Add Repository में नीचे दिया URL जोड़ें। नए अपडेट अपने-आप आएँगे!",
                "raw.githubusercontent.com/amitportal/\nqgis-plugin-corestack/main/repo/plugins.xml",
            ),
            (
                "अभी लाइव · 1-क्लिक ZIP",
                (2, 132, 199),
                "विकल्प 3: डायरेक्ट ZIP इंस्टॉल",
                "GitHub Releases से qgis-corestack-0.4.2.zip डाउनलोड करें -> Plugins -> Install from ZIP चुनकर इंस्टॉल करें।",
                "github.com/amitportal/qgis-plugin-corestack\n/releases/latest",
            ),
        ]
    )

    cw, ch = 550, 560
    start_x, start_y, gap = 85, 225, 50
    for i, (b_txt, b_col, ct, body, url_txt) in enumerate(cards):
        x0 = start_x + i * (cw + gap)
        y0 = start_y
        _draw_rounded_box(d, (x0, y0, x0 + cw, y0 + ch), 24, fill=(15, 23, 42, 235), outline=(*b_col, 230), width=3)
        bb_b = d.textbbox((0, 0), b_txt, font=f_badge)
        bw_b = min(cw - 56, (bb_b[2] - bb_b[0]) + 36)
        _draw_rounded_box(d, (x0 + 28, y0 + 28, x0 + 28 + bw_b, y0 + 70), 18, fill=(*b_col, 255))
        d.text((x0 + 46, y0 + 36), b_txt, font=f_badge, fill=(255, 255, 255))
        d.text((x0 + 28, y0 + 98), ct, font=f_card_t, fill=(248, 250, 252))
        yb = y0 + 160
        for ln in _wrap_text(d, body, f_body, cw - 56):
            d.text((x0 + 28, yb), ln, font=f_body, fill=(203, 213, 225))
            yb += 36
        _draw_rounded_box(d, (x0 + 22, y0 + ch - 108, x0 + cw - 22, y0 + ch - 24), 12, fill=(30, 41, 59, 255), outline=(71, 85, 105, 220), width=1)
        d.multiline_text((x0 + 34, y0 + ch - 90), url_txt, font=f_mono, fill=(125, 211, 252), spacing=8)

    # Bottom toolbar callout strip showing cropped QGIS toolbar icons
    tb = Image.open(MEDIA_DIR / "01_explorer_overview.png").convert("RGB").crop((0, 0, 520, 52)).resize((580, 58), Image.Resampling.LANCZOS)
    _draw_rounded_box(d, (85, 830, WIDTH - 85, 975), 22, fill=(15, 23, 42, 235), outline=(56, 189, 248, 175), width=2)
    bg.paste(tb, (120, 874))
    tb_cap = (
        "Two Instant QGIS Toolbar Icons:\n1) CoRE Stack Explorer (4-Tab Dock)   ·   2) CoRE Stack Inspector (Click Map)"
        if lang == "en"
        else "तुरंत मिलने वाले 2 टूलबार आइकन:\n1) कोर स्टैक एक्सप्लोरर (4-टैब पैनल)   ·   2) कोर स्टैक इंस्पेक्टर (मैप पर क्लिक करें)"
    )
    f_tb = get_font(lang, 24, bold=True)
    y_tb = 858
    for ln in tb_cap.splitlines():
        d.text((735, y_tb), ln, font=f_tb, fill=(248, 250, 252) if y_tb == 858 else (186, 230, 253))
        y_tb += 42
    bg.convert("RGB").save(str(out_path))


def render_outro_card(lang: str, out_path: Path) -> None:
    bg = _draw_gradient_bg(WIDTH, HEIGHT, (10, 22, 40), (13, 82, 92)).convert("RGBA")
    d = ImageDraw.Draw(bg)
    _draw_rounded_box(d, (95, 90, WIDTH - 95, HEIGHT - 90), 34, fill=(15, 23, 42, 238), outline=(20, 184, 166, 200), width=3)
    logo = _render_svg_rgba(BRAND_BADGE_SVG, 185)
    bg.alpha_composite(logo, (160, 155))

    f_t = get_font(lang, 60 if lang == "en" else 52, bold=True)
    f_s = get_font(lang, 30, bold=False)
    f_k = get_font(lang, 26, bold=True)
    f_v = get_font("en", 25, bold=False, mono=True)
    f_ft = get_font(lang, 22, bold=False)

    t = "Explore Your Watershed in QGIS Today!" if lang == "en" else "आज ही QGIS में अपने ब्लॉक का अध्ययन करें!"
    s = (
        "Free, Open-Source & Community-First — All Links & Masalia Samples in Description"
        if lang == "en"
        else "मुफ्त, ओपन-सोर्स और समुदाय-केंद्रित — सभी लिंक व मासलिया सैंपल नीचे डिस्क्रिप्शन में"
    )
    d.text((385, 175), t, font=f_t, fill=(248, 250, 252))
    d.text((385, 260), s, font=f_s, fill=(186, 230, 253))

    rows = (
        [
            ("Official QGIS Plugins Portal (Pending Approval):", "https://plugins.qgis.org/plugins/corestack_qgis"),
            ("GitHub Showcase, Tutorial & Masalia Samples:", "https://github.com/amitportal/qgis-plugin-corestack"),
            ("Auto-Updating QGIS Plugin Repo XML (Live Now):", "https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml"),
            ("Open CoRE Stack Platform & STAC Catalog:", "https://core-stack.org"),
        ]
        if lang == "en"
        else [
            ("ऑफिशियल QGIS प्लगइन पोर्टल (अप्रूवल प्रक्रियाधीन):", "https://plugins.qgis.org/plugins/corestack_qgis"),
            ("गिटहब शोकेस, ट्यूटोरियल व मासलिया सैंपल:", "https://github.com/amitportal/qgis-plugin-corestack"),
            ("ऑटो-अपडेट QGIS रिपॉज़िटरी XML (अभी लाइव):", "https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml"),
            ("ओपन कोर स्टैक प्लेटफ़ॉर्म व स्टैक कैटलॉग:", "https://core-stack.org"),
        ]
    )
    y = 405
    for k, v in rows:
        _draw_rounded_box(d, (160, y, WIDTH - 160, y + 96), 16, fill=(30, 41, 59, 230), outline=(51, 65, 85, 220), width=1)
        d.text((195, y + 14), k, font=f_k, fill=(251, 191, 36))
        d.text((195, y + 52), v, font=f_v, fill=(224, 242, 254))
        y += 112

    gov = (
        "Plugin: GNU AGPL-3.0-or-later (Author: Amit Kumar) · CoRE Stack Datasets: CC-BY-4.0 / CC-BY-SA-4.0 · Respect Village Gram Sabha Data Governance"
        if lang == "en"
        else "प्लगइन: GNU AGPL-3.0 (लेखक: अमित कुमार) · कोर स्टैक डेटा: CC-BY-4.0 / CC-BY-SA-4.0 · ग्राम सभा प्राथमिक डेटा स्वामित्व का सम्मान करें"
    )
    d.text((160, 898), gov, font=f_ft, fill=(148, 163, 184))
    bg.convert("RGB").save(str(out_path))


def render_top_pill_overlay(lang: str, pill_text: str, out_path: Path) -> None:
    """Transparent 1920x1080 RGBA overlay with a sleek top-right chapter badge."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    if not pill_text:
        img.save(str(out_path))
        return
    d = ImageDraw.Draw(img)
    f = get_font(lang, 22, bold=True)
    bb = d.textbbox((0, 0), pill_text, font=f)
    tw = bb[2] - bb[0]
    bw = tw + 44
    bh = 44
    bx = WIDTH - bw - 26
    by = 14
    _draw_rounded_box(d, (bx, by, bx + bw, by + bh), 22, fill=(15, 23, 42, 225), outline=(20, 184, 166, 235), width=2)
    d.text((bx + 22, by + 8), pill_text, font=f, fill=(248, 250, 252))
    img.save(str(out_path))


def render_thumbnail(lang: str, out_path: Path) -> None:
    """High-CTR 1280x720 YouTube thumbnail built from 4 vivid Masalia plates + CoRE Stack logo."""
    tw, th = 1280, 720
    canvas = Image.new("RGBA", (tw, th), (10, 22, 40, 255))
    tiles = [
        ("s02_surface_runoff_peak.png", (0, 0, 640, 360), (0.20, 0.08, 0.96, 0.88)),
        ("s06_waterbodies_kharif_vs_zaid.png", (640, 0, 640, 360), (0.20, 0.06, 0.98, 0.88)),
        ("s08_mws_inflow_outflow_closeup.png", (0, 360, 640, 360), (0.20, 0.06, 0.94, 0.88)),
        ("s09_crop_cycles_lulc_2024.png", (640, 360, 640, 360), (0.19, 0.08, 0.72, 0.88)),
    ]
    for fn, (dx, dy, dw, dh), (fx0, fy0, fx1, fy1) in tiles:
        im = Image.open(MEDIA_DIR / fn).convert("RGB")
        iw, ih = im.size
        c = im.crop((int(iw * fx0), int(ih * fy0), int(iw * fx1), int(ih * fy1))).resize((dw, dh), Image.Resampling.LANCZOS)
        canvas.paste(c, (dx, dy))

    # Crisp dividing crosshairs + dark translucent center banner for pop!
    ov = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.line([(640, 0), (640, th)], fill=(15, 23, 42, 235), width=6)
    od.line([(0, 360), (tw, 360)], fill=(15, 23, 42, 235), width=6)
    _draw_rounded_box(od, (76, 178, tw - 76, 542), 34, fill=(10, 20, 36, 232), outline=(245, 158, 11, 255), width=6)
    canvas = Image.alpha_composite(canvas, ov)

    logo = _render_svg_rgba(BRAND_BADGE_SVG, 190)
    canvas.alpha_composite(logo, (118, 252))

    d = ImageDraw.Draw(canvas)
    f_kicker = get_font(lang, 30, bold=True)
    f_big = get_font(lang, 78 if lang == "en" else 68, bold=True)
    f_sub = get_font(lang, 33 if lang == "en" else 31, bold=True)

    kicker = "FREE QGIS PLUGIN (v0.4.2) · FULL TUTORIAL" if lang == "en" else "मुफ्त QGIS प्लगइन (v0.4.2) · हिंदी ट्यूटोरियल"
    _draw_rounded_box(d, (340, 212, 1085 if lang == "en" else 1085, 266), 24, fill=(15, 118, 110, 255))
    d.text((366, 220), kicker, font=f_kicker, fill=(255, 255, 255))

    headline = "CoRE Stack in QGIS" if lang == "en" else "QGIS में CoRE Stack"
    d.text((340, 282), headline, font=f_big, fill=(255, 255, 255))

    subline = (
        "Water Balance · Ponds · Rivers · Crops · NRM"
        if lang == "en"
        else "जल संतुलन · तालाब · नदियाँ · फसल चक्र · NRM"
    )
    d.text((340, 405), subline, font=f_sub, fill=(253, 224, 71))

    tag = (
        "720+ Indian Blocks · Zero Server · Gram Sabha Print Maps"
        if lang == "en"
        else "720+ भारतीय ब्लॉक · बिना सर्वर · ग्राम सभा प्रिंट मैप्स"
    )
    d.text((340, 466), tag, font=get_font(lang, 27, bold=False), fill=(224, 242, 254))
    canvas.convert("RGB").save(str(out_path))


# ---------------------------------------------------------------------------
# Audio Synthesis (edge-tts + Exact SRT Timings + Gentle Ambient Bed)
# ---------------------------------------------------------------------------
def _media_duration(path: Path) -> float:
    res = subprocess.run([FFMPEG, "-i", str(path)], stderr=subprocess.PIPE, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", res.stderr)
    if not m:
        return 0.0
    return float(m.group(1)) * 3600.0 + float(m.group(2)) * 60.0 + float(m.group(3))


async def synthesize_beat_audio(
    text: str,
    voice: str,
    rate: str,
    mp3_path: Path,
) -> Tuple[float, List[Tuple[float, float, str]]]:
    """Synthesize narration MP3 and return (duration_sec, [(start, end, chunk_text), ...])."""
    comm = edge_tts.Communicate(text, voice=voice, rate=rate)
    word_events: List[Tuple[float, float, str]] = []
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype in ("WordBoundary", "SentenceBoundary"):
                start_s = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                txt = str(chunk.get("text") or "").strip()
                if txt:
                    word_events.append((start_s, start_s + max(0.08, dur_s), txt))
    dur = _media_duration(mp3_path)
    # Group word boundaries into clean ~10-word caption lines (or fall back to sentence splits)
    captions: List[Tuple[float, float, str]] = []
    if word_events:
        buf_words: List[str] = []
        seg_start = word_events[0][0]
        seg_end = word_events[0][1]
        for ws, we, wt in word_events:
            if not buf_words:
                seg_start = ws
            buf_words.append(wt)
            seg_end = we
            joined = " ".join(buf_words)
            if len(buf_words) >= 11 or len(joined) >= 68 or wt.endswith((".", "!", "?", "।", "—")):
                captions.append((seg_start, seg_end, joined))
                buf_words = []
        if buf_words:
            captions.append((seg_start, seg_end, " ".join(buf_words)))
    else:
        # Clean proportional fallback if voice emits no WordBoundary events
        sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
        total_chars = max(1, sum(len(s) for s in sents))
        t_cur = 0.0
        for s in sents:
            sd = dur * (len(s) / total_chars)
            captions.append((t_cur, t_cur + sd, s))
            t_cur += sd
    return dur, captions


def _generate_ambient_bed(wav_path: Path, total_sec: float, sr: int = 48000) -> None:
    """Create a warm, ultra-subtle copyright-free ambient acoustic pad (ducked cleanly under voice)."""
    n_samples = int(math.ceil(total_sec * sr))
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
    # Gentle Indian-inspired pentatonic / fifths progression (C3-G3-D4-E4-A3) shifting every 8 seconds
    chords = [
        (130.81, 196.00, 293.66, 329.63),  # Cadd9
        (146.83, 220.00, 293.66, 369.99),  # Dadd9
        (110.00, 164.81, 246.94, 329.63),  # Asus2
        (130.81, 196.00, 261.63, 392.00),  # C5/G
    ]
    sig = np.zeros(n_samples, dtype=np.float32)
    bar_len = 8.0
    n_bars = int(math.ceil(total_sec / bar_len))
    for b in range(n_bars):
        i0 = int(b * bar_len * sr)
        i1 = min(n_samples, int((b + 1) * bar_len * sr))
        tb = t[i0:i1] - (b * bar_len)
        env = np.maximum(0.0, np.sin(np.pi * np.clip(tb / bar_len, 0.0, 1.0))) ** 0.45
        freqs = chords[b % len(chords)]
        pad = np.zeros_like(tb)
        for k, fr in enumerate(freqs):
            w = 0.30 if k < 2 else 0.16
            pad += w * np.sin(2.0 * np.pi * fr * tb) + (w * 0.25) * np.sin(2.0 * np.pi * (fr * 2.0) * tb)
        # Subtle slow breathing LFO
        lfo = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.125 * tb)
        sig[i0:i1] = pad * env * lfo

    # Global 2s fade-in and 3s fade-out
    fi = min(n_samples, int(2.0 * sr))
    fo = min(n_samples, int(3.0 * sr))
    sig[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    sig[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

    # Normalize gently to quiet -26 dBFS underscore level
    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak) * 0.055
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def _fmt_srt_ts(sec: float) -> str:
    ms = max(0, int(round(sec * 1000.0)))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_chapter_ts(sec: float) -> str:
    tot = max(0, int(round(sec)))
    m, s = divmod(tot, 60)
    return f"{m}:{s:02d}"


# ---------------------------------------------------------------------------
# Video Segment Rendering & Final Assembly
# ---------------------------------------------------------------------------
def _run_ffmpeg(args: List[str]) -> None:
    res = subprocess.run([FFMPEG, "-y", *args], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{' '.join(args)}\n{res.stderr[-1500:]}")


def _render_still_video(img_path: Path, dur: float, out_mp4: Path, ken_burns: bool = False) -> None:
    frames = max(30, int(round(dur * FPS)))
    if ken_burns:
        vf = (
            f"scale=2048:1152:force_original_aspect_ratio=decrease,"
            f"pad=2048:1152:(ow-iw)/2:(oh-ih)/2:color=#0f172a,"
            f"zoompan=z='min(1.06,1+0.00018*on)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"format=yuv420p"
        )
    else:
        vf = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=#0f172a,fps={FPS},format=yuv420p"
        )
    _run_ffmpeg([
        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(img_path),
        "-vf", vf, "-t", f"{dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _render_timed_clip(
    src_mp4: Path,
    target_dur: float,
    out_mp4: Path,
    loop_clip: bool,
    pill_png: Optional[Path],
) -> None:
    src_dur = max(0.5, _media_duration(src_mp4))
    scale_pad = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=white"
    )
    if loop_clip or target_dur > src_dur * 1.48:
        # Seamless loop at native smooth speed, trimmed to target_dur
        inputs = ["-stream_loop", "-1", "-i", str(src_mp4)]
        vcore = f"[0:v]{scale_pad},fps={FPS},trim=0:{target_dur:.3f},setpts=PTS-STARTPTS[base]"
    else:
        # Stretch/compress gently so full animation completes cleanly across narration!
        pts_factor = target_dur / src_dur
        inputs = ["-i", str(src_mp4)]
        vcore = f"[0:v]{scale_pad},setpts=({pts_factor:.5f})*PTS,fps={FPS},trim=0:{target_dur:.3f},setpts=PTS-STARTPTS[base]"

    if pill_png is not None:
        inputs += ["-loop", "1", "-t", f"{target_dur:.3f}", "-i", str(pill_png)]
        fc = f"{vcore};[base][1:v]overlay=0:0:shortest=1,format=yuv420p[vout]"
    else:
        fc = f"{vcore};[base]format=yuv420p[vout]"

    _run_ffmpeg([
        *inputs,
        "-filter_complex", fc,
        "-map", "[vout]",
        "-t", f"{target_dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _concat_two_videos(v1: Path, v2: Path, out_mp4: Path, xfade: float = 0.35) -> None:
    d1 = _media_duration(v1)
    offset = max(0.1, d1 - xfade)
    _run_ffmpeg([
        "-i", str(v1), "-i", str(v2),
        "-filter_complex", f"[0:v][1:v]xfade=transition=fade:duration={xfade:.2f}:offset={offset:.3f},format=yuv420p[v]",
        "-map", "[v]", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


async def build_language_video(
    lang: str,
    voice: str,
    rate: str,
    out_dir: Path,
    work_dir: Path,
) -> Dict[str, object]:
    lang_work = work_dir / lang
    lang_work.mkdir(parents=True, exist_ok=True)

    # Pre-render static branded cards & thumbnail
    intro_png = lang_work / "card_intro.png"
    mosaic_png = lang_work / "card_mosaic.png"
    install_png = lang_work / "card_install.png"
    outro_png = lang_work / "card_outro.png"
    thumb_png = out_dir / f"thumbnail_{lang.upper()}_1280x720.png"

    render_intro_card(lang, intro_png)
    render_mosaic_card(lang, BEATS[1].sources, mosaic_png)
    render_install_card(lang, install_png)
    render_outro_card(lang, outro_png)
    render_thumbnail(lang, thumb_png)

    beat_videos: List[Path] = []
    beat_audios: List[Path] = []
    beat_durs: List[float] = []
    beat_captions: List[List[Tuple[float, float, str]]] = []
    beat_audio_lead = 0.25
    beat_audio_tail = 0.55

    print(f"\n=== Building [{lang.upper()}] YouTube Tutorial with voice '{voice}' ===")
    for idx, beat in enumerate(BEATS):
        text = beat.narration_en if lang == "en" else beat.narration_hi
        pill_txt = beat.pill_en if lang == "en" else beat.pill_hi
        raw_mp3 = lang_work / f"{beat.beat_id}_voice.mp3"
        audio_dur, caps = await synthesize_beat_audio(text, voice=voice, rate=rate, mp3_path=raw_mp3)

        # Target visual segment duration (give final outro card +3.5 s hold at end!)
        extra_tail = 3.2 if beat.beat_id == "17_planning_to_print_and_outro" else beat_audio_tail
        seg_dur = round(beat_audio_lead + audio_dur + extra_tail, 3)

        # Pad voice track to exact seg_dur (leading silence + voice + trailing silence) as 48kHz stereo WAV
        padded_wav = lang_work / f"{beat.beat_id}_padded.wav"
        _run_ffmpeg([
            "-i", str(raw_mp3),
            "-af", f"adelay={int(beat_audio_lead*1000)}|{int(beat_audio_lead*1000)},apad=whole_dur={seg_dur:.3f},aresample=48000",
            "-ac", "2", "-ar", "48000", "-t", f"{seg_dur:.3f}",
            str(padded_wav),
        ])

        pill_png = None
        if pill_txt:
            pill_png = lang_work / f"{beat.beat_id}_pill.png"
            render_top_pill_overlay(lang, pill_txt, pill_png)

        seg_mp4 = lang_work / f"{beat.beat_id}_seg.mp4"
        if beat.visual_kind == "card_intro":
            _render_still_video(intro_png, seg_dur, seg_mp4, ken_burns=False)
        elif beat.visual_kind == "card_mosaic":
            _render_still_video(mosaic_png, seg_dur, seg_mp4, ken_burns=False)
        elif beat.visual_kind == "card_install":
            _render_still_video(install_png, seg_dur, seg_mp4, ken_burns=False)
        elif beat.visual_kind == "still_pair":
            d_a = seg_dur * 0.56
            d_b = seg_dur - d_a + 0.35
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_still_video(MEDIA_DIR / beat.sources[0], d_a, tmp_a, ken_burns=False)
            _render_still_video(MEDIA_DIR / beat.sources[1], d_b, tmp_b, ken_burns=False)
            tmp_m = lang_work / f"{beat.beat_id}_merged.mp4"
            _concat_two_videos(tmp_a, tmp_b, tmp_m, xfade=0.35)
            _render_timed_clip(tmp_m, seg_dur, seg_mp4, loop_clip=False, pill_png=pill_png)
        elif beat.visual_kind == "clip":
            _render_timed_clip(MEDIA_DIR / beat.sources[0], seg_dur, seg_mp4, loop_clip=beat.loop_clip, pill_png=pill_png)
        elif beat.visual_kind == "clip_pair":
            d_a = seg_dur * 0.52
            d_b = seg_dur - d_a + 0.35
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_timed_clip(MEDIA_DIR / beat.sources[0], d_a, tmp_a, loop_clip=False, pill_png=pill_png)
            _render_timed_clip(MEDIA_DIR / beat.sources[1], d_b, tmp_b, loop_clip=False, pill_png=pill_png)
            _concat_two_videos(tmp_a, tmp_b, seg_mp4, xfade=0.35)
        elif beat.visual_kind == "clip_then_outro":
            outro_hold = 6.5
            d_clip = max(8.0, seg_dur - outro_hold + 0.40)
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_timed_clip(MEDIA_DIR / beat.sources[0], d_clip, tmp_a, loop_clip=False, pill_png=pill_png)
            _render_still_video(outro_png, outro_hold, tmp_b, ken_burns=False)
            _concat_two_videos(tmp_a, tmp_b, seg_mp4, xfade=0.40)
        else:
            raise ValueError(f"Unknown visual_kind: {beat.visual_kind}")

        actual_v_dur = _media_duration(seg_mp4)
        beat_videos.append(seg_mp4)
        beat_audios.append(padded_wav)
        beat_durs.append(actual_v_dur)
        beat_captions.append([(s + beat_audio_lead, e + beat_audio_lead, t) for s, e, t in caps])
        print(f"  [{idx + 1:02d}/{len(BEATS)}] {beat.beat_id:30s} voice={audio_dur:5.2f}s  seg={actual_v_dur:5.2f}s")

    # Compute exact start offset of every beat (clean cut concatenation guarantees zero A/V drift!)
    # Use brief 0.18s visual fade-out / fade-in dips between chapters for polished cinematic flow
    # while keeping exact 1:1 audio-video sync across all 17 beats!
    faded_videos: List[Path] = []
    for idx, (vp, vd) in enumerate(zip(beat_videos, beat_durs)):
        fvp = lang_work / f"faded_{idx:02d}.mp4"
        fi = 0.22 if idx > 0 else 0.35
        fo = 0.22 if idx < len(beat_videos) - 1 else 0.55
        st_out = max(0.0, vd - fo)
        _run_ffmpeg([
            "-i", str(vp),
            "-vf", f"fade=t=in:st=0:d={fi:.2f},fade=t=out:st={st_out:.3f}:d={fo:.2f},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
            str(fvp),
        ])
        faded_videos.append(fvp)

    # Concatenate video segments & audio segments cleanly
    v_list = lang_work / "v_concat.txt"
    v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in faded_videos) + "\n", encoding="utf-8")
    merged_video = lang_work / "merged_video.mp4"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(merged_video)])

    a_list = lang_work / "a_concat.txt"
    a_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in beat_audios) + "\n", encoding="utf-8")
    merged_voice = lang_work / "merged_voice.wav"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "pcm_s16le", str(merged_voice)])

    total_dur = _media_duration(merged_video)
    ambient_wav = lang_work / "ambient_bed.wav"
    _generate_ambient_bed(ambient_wav, total_dur + 0.5)

    # Mix voice (loudnorm -15 LUFS) + gentle ducked ambient bed -> Final YouTube MP4!
    final_name = (
        "CoRE_Stack_QGIS_Tutorial_EN_India_1080p.mp4"
        if lang == "en"
        else "CoRE_Stack_QGIS_Tutorial_HI_India_1080p.mp4"
    )
    final_mp4 = out_dir / final_name
    _run_ffmpeg([
        "-i", str(merged_video),
        "-i", str(merged_voice),
        "-i", str(ambient_wav),
        "-filter_complex",
        "[1:a]loudnorm=I=-15:TP=-1.5:LRA=9[vnorm];"
        "[2:a]volume=0.85[bed];"
        "[vnorm][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ])

    # Write exact millisecond-accurate .srt subtitles + compute real chapter timestamps!
    srt_path = out_dir / (
        "CoRE_Stack_QGIS_Tutorial_EN_India.srt" if lang == "en" else "CoRE_Stack_QGIS_Tutorial_HI_India.srt"
    )
    srt_lines: List[str] = []
    cue_num = 1
    chapters: List[Tuple[str, str]] = []
    seen_ch = set()
    t_offset = 0.0
    for beat, vd, caps in zip(BEATS, beat_durs, beat_captions):
        if beat.chapter_idx not in seen_ch:
            seen_ch.add(beat.chapter_idx)
            ch_title = beat.chapter_en if lang == "en" else beat.chapter_hi
            chapters.append((_fmt_chapter_ts(t_offset), ch_title))
        for cs, ce, ctxt in caps:
            srt_lines.append(f"{cue_num}\n{_fmt_srt_ts(t_offset + cs)} --> {_fmt_srt_ts(t_offset + ce)}\n{ctxt}\n")
            cue_num += 1
        t_offset += vd
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # Export 3 inspection frames (intro, mid water-balance/rivers, outro) for visual QA
    qa_dir = lang_work / "qa_frames"
    qa_dir.mkdir(exist_ok=True)
    for label, ts in [("intro", 2.0), ("install", beat_durs[0] + beat_durs[1] + 2.5), ("mid", total_dur * 0.48), ("outro", max(1.0, total_dur - 2.0))]:
        _run_ffmpeg(["-ss", f"{ts:.2f}", "-i", str(final_mp4), "-frames:v", "1", str(qa_dir / f"{lang}_{label}.png")])

    final_dur = _media_duration(final_mp4)
    print(f"DONE [{lang.upper()}]: {final_mp4.name} ({final_mp4.stat().st_size / (1024*1024):.1f} MB, {final_dur:.1f} s, {cue_num - 1} SRT cues)")
    return {
        "lang": lang,
        "voice": voice,
        "mp4": final_mp4,
        "srt": srt_path,
        "thumb": thumb_png,
        "duration_s": final_dur,
        "chapters": chapters,
        "qa_dir": qa_dir,
    }


def write_upload_pack(results: Dict[str, Dict[str, object]], out_dir: Path) -> Path:
    en = results["en"]
    hi = results["hi"]
    en_ch_block = "\n".join(f"{ts} {title}" for ts, title in en["chapters"])
    hi_ch_block = "\n".join(f"{ts} {title}" for ts, title in hi["chapters"])

    md = f"""# CoRE Stack Explorer for QGIS (`v0.4.2`) — Ready-to-Upload YouTube Pack (Indian English & Hindi)

All files in this folder are ready to upload directly to YouTube Studio (`1920×1080`, `30 fps`, H.264 + `48 kHz` AAC stereo audio normalized to YouTube loudness, copyright-free procedural ambient underscore, millisecond-synced `.srt` captions, and `1280×720` thumbnails):

| Deliverable | File | Details |
| :--- | :--- | :--- |
| **Indian English Full Tutorial (1080p MP4)** | `CoRE_Stack_QGIS_Tutorial_EN_India_1080p.mp4` | Voice: `{en['voice']}` · Duration: `{_fmt_chapter_ts(en['duration_s'])}` ({en['duration_s']:.1f} s) |
| **Indian English Subtitles (SRT)** | `CoRE_Stack_QGIS_Tutorial_EN_India.srt` | Upload in YouTube Studio → Subtitles → Upload file (with timing) |
| **Indian English Thumbnail (1280×720)** | `thumbnail_EN_1280x720.png` | 4-panel Masalia showcase mosaic + vectorized CoRE Stack logo |
| **Hindi Full Tutorial (1080p MP4)** | `CoRE_Stack_QGIS_Tutorial_HI_India_1080p.mp4` | Voice: `{hi['voice']}` · Duration: `{_fmt_chapter_ts(hi['duration_s'])}` ({hi['duration_s']:.1f} s) |
| **Hindi Subtitles (Devanagari SRT)** | `CoRE_Stack_QGIS_Tutorial_HI_India.srt` | Upload in YouTube Studio → Subtitles → Hindi (India) |
| **Hindi Thumbnail (1280×720)** | `thumbnail_HI_1280x720.png` | Crisp Devanagari + 4-panel Masalia showcase mosaic |

---

## Upload 1 — Indian English Video Metadata (Copy-Paste into YouTube Studio)

### Title
```text
CoRE Stack Explorer for QGIS (v0.4.2) — Live Water Balance, Ponds, Rivers, Crop Cycles & Watershed Planning
```

### Description
```text
Watch an entire Indian tehsil (Masalia Block, Dumka, Jharkhand) breathe across fortnightly Rainfall, Surface Runoff, Evapotranspiration, Groundwater Recharge vs Pumping Draft, Cumulative Aquifer Storage, 1,311 Village Ponds, Downhill Rivers & the Mayurakshi Canal, Click-any-MWS Inflow/Outflow Gates, 8–9 Years of 10m IndiaSAT Crop Cycles, 5-Model NRM Site Suitability, and Gram-Sabha-ready A4 Print Maps — all live inside QGIS 3.28+ and QGIS 4.x with zero local backend!

Download & Links:
• Official QGIS Plugins Portal (pending moderator approval): https://plugins.qgis.org/plugins/corestack_qgis
• Auto-Updating QGIS Plugin Repo URL (live now): https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml
• Direct 1-Click Release ZIP (v0.4.2): https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip
• GitHub Showcase, Tutorial & Real Masalia DPR/CSV/PDF Samples: https://github.com/amitportal/qgis-plugin-corestack
• CoRE Stack Open Platform: https://core-stack.org

Chapters:
{en_ch_block}

Open-Source & Governance:
• Plugin Code: GNU AGPL-3.0-or-later (Author: Amit Kumar)
• CoRE Stack Secondary Datasets: CC-BY-4.0 / CC-BY-SA-4.0
• Community Data Governance: Primary village datasets remain owned and governed by respective Gram Sabhas.
```

### Tags
```text
QGIS, CoRE Stack, Watershed Planning, India GIS, Water Balance Animation, CLART, IndiaSAT, LULC, Groundwater Recharge, Surface Waterbodies, MGNREGA, NRM, Open Source GIS, STAC, PyQGIS, Rural Development India
```

---

## Upload 2 — Hindi Video Metadata (Copy-Paste into YouTube Studio)

### Title
```text
QGIS में CoRE Stack Explorer (v0.4.2) — जल संतुलन, गाँव के तालाब, नदियाँ, फसल चक्र और ग्राम सभा वॉटरशेड प्लानिंग (हिंदी ट्यूटोरियल)
```

### Description
```text
देखिए कैसे पूरे एक भारतीय ब्लॉक (मासलिया ब्लॉक, दुमका, झारखंड) का पाक्षिक जल संतुलन — वर्षा (Rainfall), सतही बहाव (RunOff), वाष्पोत्सर्जन (ET), भूजल रिचार्ज बनाम दोहन (DeltaG) और संचयी भूजल भंडार (G) — साथ ही 1,311 गाँव के तालाब (खरीफ़-रबी-ज़ायद), बहती नदियाँ और मयूरक्षी नहर, किसी भी माइक्रो-वॉटरशेड के प्रवेश/निकास द्वार, 8–9 वर्षों के 10 मीटर फसल चक्र, 5-मॉडल एनआरएम साइट उपयुक्तता और ग्राम सभा A4 प्रिंट मैप सीधे QGIS 3.28+ और QGIS 4.x में लाइव चलते हैं — बिना किसी लोकल सर्वर के!

डाउनलोड और महत्वपूर्ण लिंक:
• ऑफिशियल QGIS प्लगइन पोर्टल (अप्रूवल प्रक्रियाधीन): https://plugins.qgis.org/plugins/corestack_qgis
• ऑटो-अपडेटिंग QGIS रिपॉज़िटरी XML (अभी लाइव): https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml
• डायरेक्ट 1-क्लिक ज़िप डाउनलोड (v0.4.2): https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip
• गिटहब शोकेस, ट्यूटोरियल और मासलिया सैंपल रिपोर्ट (HTML/CSV/PDF): https://github.com/amitportal/qgis-plugin-corestack
• कोर स्टैक ओपन प्लेटफ़ॉर्म: https://core-stack.org

अध्याय (Chapters):
{hi_ch_block}

ओपन-सोर्स और समुदाय डेटा गवर्नेंस:
• प्लगइन कोड: GNU AGPL-3.0-or-later (लेखक: अमित कुमार)
• कोर स्टैक डेटासेट: CC-BY-4.0 / CC-BY-SA-4.0
• प्राथमिक ग्राम स्तरीय डेटा पर संबंधित ग्राम सभाओं का अधिकार है।
```

### Tags
```text
QGIS Hindi Tutorial, CoRE Stack, वॉटरशेड प्लानिंग, जल संतुलन, भूजल रिचार्ज, ग्राम सभा मैप, CLART, IndiaSAT, NRM, MGNREGA, GIS Hindi, PyQGIS, Open Source GIS India
```
"""
    pack_path = out_dir / "YOUTUBE_UPLOAD_PACK.md"
    pack_path.write_text(md, encoding="utf-8")
    return pack_path


async def _amain(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "_build_tmp"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    results: Dict[str, Dict[str, object]] = {}
    results["en"] = await build_language_video("en", args.voice_en, args.rate, out_dir, work_dir)
    results["hi"] = await build_language_video("hi", args.voice_hi, args.rate, out_dir, work_dir)
    pack_path = write_upload_pack(results, out_dir)
    print(f"\nWrote YouTube Upload Pack: {pack_path}")
    if not args.keep_tmp:
        # Keep only tiny QA frames in _qa_frames/ for visual review, remove heavy intermediate segments
        qa_out = out_dir / "_qa_frames"
        if qa_out.exists():
            shutil.rmtree(qa_out)
        qa_out.mkdir(exist_ok=True)
        for lg in ("en", "hi"):
            for fp in Path(results[lg]["qa_dir"]).glob("*.png"):
                shutil.copy2(fp, qa_out / fp.name)
        shutil.rmtree(work_dir)
        print(f"Cleaned temporary build intermediates; saved QA frames in {qa_out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build Indian English & Hindi 1080p YouTube tutorials for CoRE Stack QGIS.")
    ap.add_argument(
        "--out-dir",
        default="/home/kamit/core-stack/core-stack-backend/outputs/youtube_tutorial",
        help="Destination folder for upload-ready MP4s, SRTs, thumbnails, and metadata pack.",
    )
    ap.add_argument("--voice-en", default="en-IN-PrabhatNeural", help="Indian English edge-tts voice.")
    ap.add_argument("--voice-hi", default="hi-IN-MadhurNeural", help="Indian Hindi edge-tts voice.")
    ap.add_argument("--rate", default="+4%", help="Speech rate adjustment (e.g. +4%, +0%).")
    ap.add_argument("--keep-tmp", action="store_true", help="Keep intermediate build files.")
    args = ap.parse_args()
    asyncio.run(_amain(args))


if __name__ == "__main__":
    main()
