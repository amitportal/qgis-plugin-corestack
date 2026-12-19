#!/usr/bin/env python3
"""Build upload-ready, evergreen Full-HD (1920x1080, 30fps) YouTube Tutorial videos
for CoRE Stack Explorer for QGIS in BOTH Indian English and Hindi.

Features:
- High-retention animated opening hook right at 0:00 (rapid-cut live hydrology & crop
  animations dissolving into the branded CoRE Stack title card) + live 2x2 animated
  quad-split showcase mosaic in Beat 2
- Natural Indian neural voices via edge-tts:
    * Indian English: en-IN-PrabhatNeural (default) or en-IN-NeerjaExpressiveNeural
    * Indian Hindi:   hi-IN-MadhurNeural (default) or hi-IN-SwaraNeural
- Evergreen script, cards, thumbnails & upload metadata (no version numbers, no
  changing block/state counts, assumes normal QGIS Plugin Manager install + GitHub)
- Millisecond-accurate .srt subtitles synced to actual audio timing
- Crisp Devanagari shaping via Nirmala UI + Pillow raqm/HarfBuzz & vectorized SVG logo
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
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = REPO_ROOT / "docs" / "tutorial" / "media"
BRAND_BADGE_SVG = REPO_ROOT / "assets" / "brand" / "corestack_logo_badge.svg"
BRAND_LOGO_SVG = REPO_ROOT / "assets" / "brand" / "corestack_logo.svg"

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

WIDTH = 1920
HEIGHT = 1080
FPS = 30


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
# Evergreen Dual-Language Storyboard (17 Beats -> 8 YouTube Chapters)
# ---------------------------------------------------------------------------
@dataclass
class BeatSpec:
    beat_id: str
    chapter_idx: int
    chapter_en: str
    chapter_hi: str
    pill_en: str
    pill_hi: str
    visual_kind: str  # "hook_reel_then_intro", "animated_mosaic", "card_install", "still_pair", "clip", "clip_pair", "clip_then_outro"
    sources: List[str]
    loop_clip: bool
    narration_en: str
    narration_hi: str


BEATS: List[BeatSpec] = [
    BeatSpec(
        beat_id="01_intro",
        chapter_idx=1,
        chapter_en="Introducing CoRE Stack Explorer for QGIS",
        chapter_hi="परिचय: क्यूजीआईएस में कोर स्टैक एक्सप्लोरर",
        pill_en="CORE STACK EXPLORER FOR QGIS · LIVE PREVIEW",
        pill_hi="क्यूजीआईएस में कोर स्टैक एक्सप्लोरर · लाइव झलक",
        visual_kind="hook_reel_then_intro",
        sources=[
            "anim_02_surface_runoff_pulse.mp4",
            "anim_04_groundwater_recharge_vs_draft_deltag.mp4",
            "anim_06_waterbodies_kharif_rabi_zaid_clean.mp4",
            "anim_07_rivers_canals_streams_flow_clean.mp4",
            "anim_08_mws_inflow_outflow_closeup.mp4",
            "anim_09_crop_cycles_lulc_8year_2017_2024.mp4",
        ],
        loop_clip=False,
        narration_en=(
            "Namaste and welcome! Have you ever wanted to watch an entire Indian tehsil breathe across monsoon storms, "
            "surface runoff, groundwater recharge, village ponds, flowing rivers, and eight years of crop cycles — all live inside QGIS? "
            "Meet CoRE Stack Explorer — a free, open-source QGIS plugin "
            "built for watershed planners, NGOs, Gram Sabhas, and researchers across India."
        ),
        narration_hi=(
            "नमस्ते और स्वागत है! क्या आपने कभी पूरे एक भारतीय तहसील या ब्लॉक को मानसून की बारिश, सतही बहाव, भूजल रिचार्ज, "
            "गाँव के तालाबों, बहती नदियों और आठ साल के फसल चक्रों के साथ क्यू-जी-आई-एस में लाइव बदलते हुए देखा है? "
            "मिलिए कोर स्टैक एक्सप्लोरर से — एक पूरी तरह मुफ्त और ओपन-सोर्स क्यू-जी-आई-एस प्लगइन, "
            "जो भारत के वॉटरशेड प्लानर्स, स्वयंसेवी संस्थाओं, ग्राम सभाओं और शोधकर्ताओं के लिए बनाया गया है।"
        ),
    ),
    BeatSpec(
        beat_id="02_highlights_mosaic",
        chapter_idx=1,
        chapter_en="Introducing CoRE Stack Explorer for QGIS",
        chapter_hi="परिचय: क्यूजीआईएस में कोर स्टैक एक्सप्लोरर",
        pill_en="",
        pill_hi="",
        visual_kind="animated_mosaic",
        sources=[
            "anim_02_surface_runoff_pulse.mp4",
            "anim_06_waterbodies_kharif_rabi_zaid_clean.mp4",
            "anim_08_mws_inflow_outflow_closeup.mp4",
            "anim_09_crop_cycles_lulc_8year_2017_2024.mp4",
        ],
        loop_clip=True,
        narration_en=(
            "Everything you will see in this tutorial is captured live inside QGIS using real open CoRE Stack data "
            "for Masalia Block in Dumka District, Jharkhand — covering sixty-seven micro-watersheds, over thirteen hundred village ponds, "
            "and nearly a decade of satellite and hydrological observations, without any tedious setup or writing code."
        ),
        narration_hi=(
            "इस ट्यूटोरियल में आप जो भी देखेंगे, वह सब झारखंड के दुमका ज़िले के मासलिया ब्लॉक के वास्तविक ओपन कोर स्टैक डेटा पर "
            "क्यू-जी-आई-एस के अंदर लाइव रिकॉर्ड किया गया है — जिसमें सड़सठ माइक्रो-वॉटरशेड, तेरह सौ से ज़्यादा गाँव के तालाब "
            "और लगभग एक दशक का सैटेलाइट व जल-संतुलन डेटा शामिल है, बिना किसी झंझट वाले सेटअप या कोडिंग के।"
        ),
    ),
    BeatSpec(
        beat_id="03_install",
        chapter_idx=2,
        chapter_en="1-Click Install in QGIS (QGIS 3 & QGIS 4)",
        chapter_hi="क्यूजीआईएस में 1-क्लिक इंस्टॉलेशन (QGIS 3 और 4)",
        pill_en="",
        pill_hi="",
        visual_kind="card_install",
        sources=["01_explorer_overview.png"],
        loop_clip=False,
        narration_en=(
            "Installing takes less than thirty seconds on both QGIS three and QGIS four. "
            "Simply open Plugins, then Manage and Install Plugins inside QGIS, search for CoRE Stack Explorer, and click Install Plugin — "
            "just like any standard QGIS plugin. You can also install it anytime from our GitHub repository, either by adding the auto-updating "
            "plugin repository URL in Plugin Manager settings, or by downloading the latest release ZIP and choosing Install from ZIP. "
            "No extra Python packages are required, and two toolbar icons appear right away: CoRE Stack Explorer and CoRE Stack Inspector."
        ),
        narration_hi=(
            "इसे इंस्टॉल करने में तीस सेकंड से भी कम समय लगता है, और यह क्यू-जी-आई-एस तीन और क्यू-जी-आई-एस चार, दोनों पर चलता है। "
            "बस क्यू-जी-आई-एस में प्लगइन्स, फिर मैनेज एंड इंस्टॉल प्लगइन्स खोलें, कोर स्टैक एक्सप्लोरर खोजें और इंस्टॉल प्लगइन पर क्लिक करें — "
            "बिल्कुल किसी भी सामान्य क्यू-जी-आई-एस प्लगइन की तरह। आप इसे हमारी गिटहब रिपॉज़िटरी से भी कभी भी इंस्टॉल कर सकते हैं, "
            "चाहे प्लगइन मैनेजर में ऑटो-अपडेटिंग रिपॉज़िटरी यू-आर-एल जोड़कर या लेटेस्ट रिलीज़ ज़िप डाउनलोड करके। "
            "किसी अतिरिक्त पाइथन पैकेज की ज़रूरत नहीं पड़ती, और टूलबार पर तुरंत दो आइकन दिखने लगते हैं: कोर स्टैक एक्सप्लोरर और कोर स्टैक इंस्पेक्टर।"
        ),
    ),
    BeatSpec(
        beat_id="04_layers_bundles",
        chapter_idx=3,
        chapter_en="Precomputed CoRE Stack Datasets, Guided NRM Bundles & Smart Caching",
        chapter_hi="कोर स्टैक प्री-कंप्यूटेड डेटासेट, गाइडेड एनआरएम बंडल और स्मार्ट कैशिंग",
        pill_en="CH 3 · CORE STACK DATASETS & GUIDED NRM BUNDLES",
        pill_hi="अध्याय 3 · कोर स्टैक डेटासेट और गाइडेड एनआरएम बंडल",
        visual_kind="still_pair",
        sources=["01_explorer_overview.png", "02_styled_watershed_layers.png"],
        loop_clip=False,
        narration_en=(
            "In the Layers tab, the plugin connects straight to all precomputed, rich geospatial datasets from CoRE Stack across Indian tehsils — "
            "so newly published regions and layers appear automatically. "
            "Search in English or nine Indian scripts, pick any of the six Guided NRM Methodology Bundles — from Know Your Landscape and CLART water structures "
            "to drought, restoration, soil health, and SHRUG socio-environmental overlays — and preview a transparent pre-flight manifest "
            "showing exactly which layers are already on your map, cached on disk, or ready to download. "
            "Every layer loads auto-styled with official CoRE Stack cartography and zero duplicates."
        ),
        narration_hi=(
            "लेयर्स टैब में यह प्लगइन पूरे भारत के तहसीलों के लिए कोर स्टैक के सभी प्री-कंप्यूटेड और समृद्ध जियोस्पेशियल डेटासेट से सीधे जुड़ जाता है, "
            "ताकि हर नया क्षेत्र और नई लेयर अपने-आप दिखाई दे। आप अंग्रेज़ी या नौ भारतीय भाषाओं में खोज सकते हैं और छह गाइडेड एन-आर-एम बंडल में से चुन सकते हैं — "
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
            "directly into readable annual tables and embedded hydrological charts — without any cleaning or calculations on your part."
        ),
        narration_hi=(
            "अब टूलबार से कोर स्टैक इंस्पेक्टर चुनें और मैप पर कहीं भी क्लिक करें। "
            "तुरंत ही वह सटीक माइक्रो-वॉटरशेड पॉलीगॉन मैप पर हाइलाइट हो जाता है। "
            "इंस्पेक्टर हर रास्टर पिक्सेल का अर्थ समझाता है — जैसे तीस मीटर क्लार्ट भूजल रिचार्ज ज़ोन और उपयुक्त जल संरचनाएँ, "
            "दो हज़ार सत्रह से चौबीस तक के भूमि-उपयोग बदलाव दिखाता है, और कोर स्टैक के जटिल जेसन जल-संतुलन डेटा को "
            "सीधे साफ़ वार्षिक तालिकाओं और विज़ुअल चार्ट में बदल देता है — बिना किसी डेटा क्लीनिंग या मैनुअल गणना के।"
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
        pill_hi="भाग 1 · जल संतुलन (4/5) · भूजल रिचार्ज बनाम दोहन (DeltaG)",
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
        pill_hi="भाग 2 · 1,311 गाँव के तालाब (खरीफ़ - रबी - ज़ायद)",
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
        pill_hi="भाग 5 · स्ट्रेस स्कोरिंग · कोरोप्लेथ · ग्राम सभा A4 मैप",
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
# Branded Evergreen Graphic Card, Overlay & Thumbnail Renderers (EN & HI)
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
    fill: Optional[Tuple[int, ...]],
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
    plate = Image.open(MEDIA_DIR / "s09_crop_cycles_lulc_2024.png").convert("RGBA")
    plate = plate.crop((380, 120, 1340, 920)).resize((820, 680), Image.Resampling.LANCZOS)
    mask = Image.new("L", plate.size, 44)
    bg.paste(plate, (WIDTH - 920, 195), mask)

    ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    _draw_rounded_box(od, (90, 95, WIDTH - 90, HEIGHT - 95), 34, fill=(10, 20, 36, 215), outline=(20, 184, 166, 175), width=3)
    od.rounded_rectangle((90, HEIGHT - 109, WIDTH - 90, HEIGHT - 95), radius=8, fill=(217, 119, 6, 255))
    bg = Image.alpha_composite(bg, ov)

    logo = _render_svg_rgba(BRAND_BADGE_SVG, 210)
    bg.alpha_composite(logo, (165, 165))

    d = ImageDraw.Draw(bg)
    f_pill = get_font(lang, 26, bold=True)
    f_title = get_font(lang, 72 if lang == "en" else 64, bold=True)
    f_sub = get_font(lang, 34 if lang == "en" else 32, bold=False)
    f_chip = get_font(lang, 24, bold=True)

    pill_txt = "FREE & OPEN-SOURCE QGIS PLUGIN" if lang == "en" else "निःशुल्क ओपन-सोर्स क्यूजीआईएस प्लगइन"
    bb_p = d.textbbox((0, 0), pill_txt, font=f_pill)
    pw = (bb_p[2] - bb_p[0]) + 56
    _draw_rounded_box(d, (415, 185, 415 + pw, 240), 26, fill=(15, 118, 110, 245))
    d.text((443, 196), pill_txt, font=f_pill, fill=(255, 255, 255))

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
        ["Precomputed India Datasets", "QGIS 3 & QGIS 4", "No Code · No Setup", "Live Time-Series & Flow", "AGPL-3.0 · CC-BY-4.0"]
        if lang == "en"
        else ["प्री-कंप्यूटेड भारतीय डेटासेट", "QGIS 3 और QGIS 4", "बिना कोडिंग · सरल सेटअप", "लाइव टाइम-सीरीज़ व प्रवाह", "AGPL-3.0 · CC-BY-4.0"]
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
    d.text((170, 880), foot_txt, font=get_font(lang, 24, bold=False), fill=(148, 163, 184))
    bg.convert("RGB").save(str(out_path))


MOSAIC_SLOTS = [
    (70, 98, 865, 412),
    (985, 98, 865, 412),
    (70, 528, 865, 412),
    (985, 528, 865, 412),
]


def render_mosaic_frame_overlay(lang: str, out_path: Path) -> None:
    """Create a 1920x1080 RGBA frame with 4 transparent rectangular windows for live 2x2 video."""
    bg = _draw_gradient_bg(WIDTH, HEIGHT, (15, 23, 42), (17, 56, 68)).convert("RGBA")
    arr = np.array(bg)
    # Punch crisp transparent windows where the 4 animated videos shine through!
    for sx, sy, sw, sh in MOSAIC_SLOTS:
        arr[sy : sy + sh, sx : sx + sw, 3] = 0
    bg = Image.fromarray(arr, mode="RGBA")
    d = ImageDraw.Draw(bg, "RGBA")

    f_hdr = get_font(lang, 34 if lang == "en" else 32, bold=True)
    f_lbl = get_font(lang, 24, bold=True)
    hdr = (
        "Live Inside QGIS — Masalia Block, Dumka, Jharkhand (67 Micro-Watersheds · 1,311 Ponds)"
        if lang == "en"
        else "QGIS में लाइव — मासलिया ब्लॉक, दुमका, झारखंड (67 माइक्रो-वॉटरशेड · 1,311 तालाब)"
    )
    d.text((70, 38), hdr, font=f_hdr, fill=(248, 250, 252, 255))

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
            "2. 1,311 गाँव के तालाब (खरीफ़ - रबी - ज़ायद)",
            "3. MWS इनफ्लो/आउटफ्लो व मयूरक्षी नहर",
            "4. 8-वर्षीय 10m इंडियासैट फसल चक्र (2017–2024)",
        ]
    )
    accents = [(234, 88, 12), (2, 132, 199), (8, 145, 178), (22, 163, 74)]
    for (sx, sy, sw, sh), lbl, acc in zip(MOSAIC_SLOTS, labels, accents):
        d.rounded_rectangle((sx, sy, sx + sw, sy + sh), radius=12, fill=None, outline=(*acc, 255), width=5)
        d.rounded_rectangle((sx + 14, sy + sh - 54, sx + sw - 14, sy + sh - 10), radius=10, fill=(15, 23, 42, 232), outline=(*acc, 225), width=2)
        d.text((sx + 28, sy + sh - 47), lbl, font=f_lbl, fill=(248, 250, 252, 255))
    bg.save(str(out_path))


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
    sub = "Works on QGIS 3 & QGIS 4 · No Code · No Local Server · Zero Extra Packages" if lang == "en" else "QGIS 3 और QGIS 4 पर तैयार · बिना कोडिंग · कोई अतिरिक्त पैकेज नहीं"
    d.text((220, 62), title, font=f_title, fill=(248, 250, 252))
    d.text((220, 134), sub, font=f_sub, fill=(186, 230, 253))

    cards = (
        [
            (
                "RECOMMENDED · 1-CLICK",
                (15, 118, 110),
                "Option 1: QGIS Plugin Manager",
                "Open QGIS -> Plugins -> Manage and Install Plugins -> Search 'CoRE Stack Explorer' -> Click Install Plugin.",
                "plugins.qgis.org/plugins/corestack_qgis",
            ),
            (
                "GITHUB · AUTO-UPDATES",
                (2, 132, 199),
                "Option 2: Custom Repo XML",
                "In QGIS -> Plugins -> Manage & Install -> Settings -> Add Repository URL below. New releases appear automatically!",
                "raw.githubusercontent.com/amitportal/\nqgis-plugin-corestack/main/repo/plugins.xml",
            ),
            (
                "GITHUB · OFFLINE ZIP",
                (217, 119, 6),
                "Option 3: Direct Release ZIP",
                "Download the latest plugin ZIP from GitHub Releases -> QGIS Plugins -> Install from ZIP -> Install Plugin.",
                "github.com/amitportal/qgis-plugin-corestack\n/releases/latest",
            ),
        ]
        if lang == "en"
        else [
            (
                "सबसे आसान · 1-क्लिक",
                (15, 118, 110),
                "विकल्प 1: QGIS प्लगइन मैनेजर",
                "QGIS -> Plugins -> Manage and Install Plugins खोलें -> 'CoRE Stack Explorer' खोजें -> Install Plugin पर क्लिक करें।",
                "plugins.qgis.org/plugins/corestack_qgis",
            ),
            (
                "गिटहब · ऑटो-अपडेट",
                (2, 132, 199),
                "विकल्प 2: कस्टम रिपॉज़िटरी XML",
                "QGIS -> Plugins -> Manage & Install -> Settings -> Add Repository में नीचे दिया URL जोड़ें। नए अपडेट अपने-आप आएँगे!",
                "raw.githubusercontent.com/amitportal/\nqgis-plugin-corestack/main/repo/plugins.xml",
            ),
            (
                "गिटहब · डायरेक्ट ZIP",
                (217, 119, 6),
                "विकल्प 3: रिलीज़ ZIP इंस्टॉल",
                "GitHub Releases से लेटेस्ट प्लगइन ZIP डाउनलोड करें -> QGIS Plugins -> Install from ZIP चुनकर इंस्टॉल करें।",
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
            ("Official QGIS Plugins Portal:", "https://plugins.qgis.org/plugins/corestack_qgis"),
            ("GitHub Showcase, Tutorial & Masalia Samples:", "https://github.com/amitportal/qgis-plugin-corestack"),
            ("Auto-Updating QGIS Plugin Repo XML:", "https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml"),
            ("Open CoRE Stack Platform & STAC Catalog:", "https://core-stack.org"),
        ]
        if lang == "en"
        else [
            ("ऑफिशियल QGIS प्लगइन पोर्टल:", "https://plugins.qgis.org/plugins/corestack_qgis"),
            ("गिटहब शोकेस, ट्यूटोरियल व मासलिया सैंपल:", "https://github.com/amitportal/qgis-plugin-corestack"),
            ("ऑटो-अपडेट QGIS रिपॉज़िटरी XML:", "https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml"),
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
    """High-CTR evergreen 1280x720 YouTube thumbnail from 4 vivid Masalia plates + CoRE Stack logo."""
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

    kicker = "FREE QGIS PLUGIN · FULL TUTORIAL" if lang == "en" else "मुफ्त QGIS प्लगइन · हिंदी ट्यूटोरियल"
    bb_k = d.textbbox((0, 0), kicker, font=f_kicker)
    kw = (bb_k[2] - bb_k[0]) + 56
    _draw_rounded_box(d, (340, 212, 340 + kw, 266), 24, fill=(15, 118, 110, 255))
    d.text((368, 220), kicker, font=f_kicker, fill=(255, 255, 255))

    headline = "CoRE Stack in QGIS" if lang == "en" else "QGIS में CoRE Stack"
    d.text((340, 282), headline, font=f_big, fill=(255, 255, 255))

    subline = (
        "Water Balance · Ponds · Rivers · Crops · NRM"
        if lang == "en"
        else "जल संतुलन · तालाब · नदियाँ · फसल चक्र · NRM"
    )
    d.text((340, 405), subline, font=f_sub, fill=(253, 224, 71))

    tag = (
        "Open India Watershed Data · No Code · Gram Sabha Maps"
        if lang == "en"
        else "ओपन भारतीय वॉटरशेड डेटा · बिना कोडिंग · ग्राम सभा मैप्स"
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
    word_events: List[Tuple[float, float, str]] = []
    last_err: Optional[Exception] = None
    for attempt in range(1, 6):
        word_events = []
        try:
            comm = edge_tts.Communicate(text, voice=voice, rate=rate)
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
            if mp3_path.is_file() and mp3_path.stat().st_size > 1000:
                last_err = None
                break
        except Exception as exc:
            last_err = exc
            wait_s = 2.0 * attempt
            print(f"    edge-tts retry {attempt}/5 after {wait_s:.0f}s ({type(exc).__name__})")
            await asyncio.sleep(wait_s)
    if last_err is not None:
        raise last_err
    await asyncio.sleep(0.35)  # gentle pacing between TTS calls to avoid rate limits
    dur = _media_duration(mp3_path)
    raw_cues: List[Tuple[float, float, str]] = []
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
                raw_cues.append((seg_start, seg_end, joined))
                buf_words = []
        if buf_words:
            raw_cues.append((seg_start, seg_end, " ".join(buf_words)))
    else:
        sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
        total_chars = max(1, sum(len(s) for s in sents))
        t_cur = 0.0
        for s in sents:
            sd = dur * (len(s) / total_chars)
            raw_cues.append((t_cur, t_cur + sd, s))
            t_cur += sd

    # Sub-split long sentences (edge-tts emits SentenceBoundary events) into snappy
    # 1-to-2-line subtitle chunks (~11-16 words / <= 92 chars) with smooth proportional timing!
    captions: List[Tuple[float, float, str]] = []
    for cs, ce, ctxt in raw_cues:
        words = ctxt.split()
        if len(ctxt) <= 96 and len(words) <= 16:
            captions.append((cs, ce, ctxt))
            continue
        chunks: List[str] = []
        cur: List[str] = []
        for w in words:
            cand = " ".join(cur + [w])
            if cur and (len(cand) > 90 or len(cur) >= 14):
                chunks.append(" ".join(cur))
                cur = [w]
            else:
                cur.append(w)
        if cur:
            # Merge tiny trailing orphan (< 4 words) into previous chunk if reasonable
            if len(cur) < 4 and chunks and len(chunks[-1]) + len(" ".join(cur)) < 112:
                chunks[-1] = chunks[-1] + " " + " ".join(cur)
            else:
                chunks.append(" ".join(cur))
        tot_len = max(1, sum(len(ch) for ch in chunks))
        span = max(0.3, ce - cs)
        t_p = cs
        for ch in chunks:
            ch_d = span * (len(ch) / float(tot_len))
            captions.append((t_p, t_p + ch_d, ch))
            t_p += ch_d
    # Prevent microscopic overlaps between consecutive cues so burned pills switch crisply
    cleaned: List[Tuple[float, float, str]] = []
    for idx_c, (cs, ce, ctxt) in enumerate(captions):
        if cleaned and cs < cleaned[-1][1]:
            cs = cleaned[-1][1]
        if idx_c + 1 < len(captions) and ce > captions[idx_c + 1][0]:
            ce = max(cs + 0.15, captions[idx_c + 1][0] - 0.02)
        if ce <= cs + 0.08:
            ce = cs + 0.25
        cleaned.append((cs, ce, ctxt))
    return dur, cleaned


def _wrap_balanced(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    """Wrap into 1 line if it fits, or 2 visually balanced lines (never leaving a 1-word orphan)."""
    bb = draw.textbbox((0, 0), text, font=font)
    if (bb[2] - bb[0]) <= max_w:
        return [text]
    words = text.split()
    if len(words) <= 2:
        return _wrap_text(draw, text, font, max_w)
    # Try splitting cleanly into 2 balanced lines near the midpoint
    best_split = None
    best_score = 10**9
    for k in range(1, len(words)):
        l1 = " ".join(words[:k])
        l2 = " ".join(words[k:])
        w1 = draw.textbbox((0, 0), l1, font=font)[2]
        w2 = draw.textbbox((0, 0), l2, font=font)[2]
        if w1 <= max_w and w2 <= max_w:
            score = abs(w1 - w2)
            if score < best_score:
                best_score = score
                best_split = [l1, l2]
    if best_split is not None:
        return best_split
    return _wrap_text(draw, text, font, max_w)


def render_subtitle_strip_png(lang: str, text: str, out_path: Path) -> Tuple[int, int]:
    """Render a sleek centered translucent rounded-pill subtitle banner (RGBA PNG).

    Uses Pillow + HarfBuzz/raqm + Segoe UI / Nirmala UI so English & Devanagari
    matras/conjuncts render cleanly with zero libass fontconfig issues.
    Returns (strip_width, strip_height).
    """
    f = get_font(lang, 29 if lang == "en" else 28, bold=True)
    max_text_w = 1460
    tmp = Image.new("RGBA", (WIDTH, 220), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp, "RGBA")
    lines = _wrap_balanced(d, text, f, max_text_w)
    if len(lines) > 2:
        f = get_font(lang, 25, bold=True)
        lines = _wrap_balanced(d, text, f, 1540)
    line_heights: List[int] = []
    line_widths: List[int] = []
    for ln in lines:
        bb = d.textbbox((0, 0), ln, font=f)
        line_widths.append(bb[2] - bb[0])
        line_heights.append(bb[3] - bb[1])

    pad_x = 34
    pad_y = 12
    line_gap = 8
    box_w = min(WIDTH - 100, max(line_widths) + 2 * pad_x)
    content_h = sum(line_heights) + line_gap * max(0, len(lines) - 1)
    box_h = content_h + 2 * pad_y + 6

    strip = Image.new("RGBA", (WIDTH, box_h + 8), (0, 0, 0, 0))
    sd = ImageDraw.Draw(strip, "RGBA")
    bx0 = (WIDTH - box_w) // 2
    by0 = 4
    sd.rounded_rectangle(
        (bx0, by0, bx0 + box_w, by0 + box_h),
        radius=16,
        fill=(10, 18, 32, 208),
        outline=(255, 255, 255, 58),
        width=2,
    )
    y_cur = by0 + pad_y
    for ln, lw, lh in zip(lines, line_widths, line_heights):
        lx = (WIDTH - lw) // 2
        sd.text((lx + 1, y_cur + 2), ln, font=f, fill=(0, 0, 0, 180))
        sd.text((lx, y_cur), ln, font=f, fill=(248, 250, 252, 255))
        y_cur += lh + line_gap
    strip.save(str(out_path))
    return strip.size


def _burn_subtitles_onto_segment(
    src_mp4: Path,
    cues: List[Tuple[float, float, str]],
    lang: str,
    work_dir: Path,
    prefix: str,
    bottom_y: int,
    out_mp4: Path,
) -> None:
    """Overlay timed translucent Pillow subtitle strips onto a segment MP4."""
    if not cues:
        shutil.copy2(src_mp4, out_mp4)
        return
    inputs: List[str] = ["-i", str(src_mp4)]
    f_parts: List[str] = []
    prev = "0:v"
    for i, (cs, ce, ctxt) in enumerate(cues):
        spng = work_dir / f"{prefix}_sub_{i:02d}.png"
        _, sh = render_subtitle_strip_png(lang, ctxt, spng)
        y_pos = max(20, bottom_y - sh)
        inputs += ["-i", str(spng)]
        nxt = f"s{i}"
        f_parts.append(
            f"[{prev}][{i + 1}:v]overlay=0:{y_pos}:enable='between(t,{cs:.3f},{ce:.3f})'[{nxt}]"
        )
        prev = nxt
    f_parts.append(f"[{prev}]format=yuv420p[vout]")
    _run_ffmpeg([
        *inputs,
        "-filter_complex", ";".join(f_parts),
        "-map", "[vout]",
        "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _generate_ambient_bed(wav_path: Path, total_sec: float, sr: int = 48000) -> None:
    """Create a warm, ultra-subtle copyright-free ambient acoustic pad (ducked cleanly under voice)."""
    n_samples = int(math.ceil(total_sec * sr))
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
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
        lfo = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.125 * tb)
        sig[i0:i1] = pad * env * lfo

    fi = min(n_samples, int(2.0 * sr))
    fo = min(n_samples, int(3.0 * sr))
    sig[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    sig[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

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
# Single-Pass Video Segment Renderers (Including Opening Hook Reel & Live 2x2 Mosaic!)
# ---------------------------------------------------------------------------
def _run_ffmpeg(args: List[str]) -> None:
    res = subprocess.run([FFMPEG, "-y", *args], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{' '.join(args)}\n{res.stderr[-1500:]}")


def _fade_clause(dur: float, fade_in: float, fade_out: float) -> str:
    parts = []
    if fade_in > 0.0:
        parts.append(f"fade=t=in:st=0:d={fade_in:.2f}")
    if fade_out > 0.0:
        st_out = max(0.0, dur - fade_out)
        parts.append(f"fade=t=out:st={st_out:.3f}:d={fade_out:.2f}")
    return ("," + ",".join(parts)) if parts else ""


def _render_still_video(
    img_path: Path,
    dur: float,
    out_mp4: Path,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
) -> None:
    fc = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=#0f172a,fps={FPS}"
        f"{_fade_clause(dur, fade_in, fade_out)},format=yuv420p"
    )
    _run_ffmpeg([
        "-loop", "1", "-t", f"{dur:.3f}", "-i", str(img_path),
        "-vf", fc, "-t", f"{dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _render_timed_clip(
    src_mp4: Path,
    target_dur: float,
    out_mp4: Path,
    loop_clip: bool,
    pill_png: Optional[Path],
    fade_in: float = 0.0,
    fade_out: float = 0.0,
) -> None:
    src_dur = max(0.5, _media_duration(src_mp4))
    scale_pad = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=white"
    )
    if loop_clip or target_dur > src_dur * 1.48:
        inputs = ["-stream_loop", "-1", "-i", str(src_mp4)]
        vcore = f"[0:v]{scale_pad},fps={FPS},trim=0:{target_dur:.3f},setpts=PTS-STARTPTS[base]"
    else:
        pts_factor = target_dur / src_dur
        inputs = ["-i", str(src_mp4)]
        vcore = f"[0:v]{scale_pad},setpts=({pts_factor:.5f})*PTS,fps={FPS},trim=0:{target_dur:.3f},setpts=PTS-STARTPTS[base]"

    f_str = _fade_clause(target_dur, fade_in, fade_out)
    if pill_png is not None:
        inputs += ["-loop", "1", "-t", f"{target_dur:.3f}", "-i", str(pill_png)]
        fc = f"{vcore};[base][1:v]overlay=0:0:shortest=1{f_str},format=yuv420p[vout]"
    else:
        fc = f"{vcore};[base]null{f_str},format=yuv420p[vout]"

    _run_ffmpeg([
        *inputs,
        "-filter_complex", fc,
        "-map", "[vout]",
        "-t", f"{target_dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _concat_two_videos(
    v1: Path,
    v2: Path,
    out_mp4: Path,
    xfade: float = 0.35,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
) -> None:
    d1 = _media_duration(v1)
    d2 = _media_duration(v2)
    offset = max(0.1, d1 - xfade)
    tot = max(0.5, d1 + d2 - xfade)
    f_str = _fade_clause(tot, fade_in, fade_out)
    _run_ffmpeg([
        "-i", str(v1), "-i", str(v2),
        "-filter_complex",
        f"[0:v]fps={FPS},settb=1/30000,format=yuv420p[a];"
        f"[1:v]fps={FPS},settb=1/30000,format=yuv420p[b];"
        f"[a][b]xfade=transition=fade:duration={xfade:.2f}:offset={offset:.3f}{f_str},format=yuv420p[v]",
        "-map", "[v]", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


def _render_hook_reel_then_intro(
    clip_names: List[str],
    intro_png: Path,
    pill_png: Optional[Path],
    target_dur: float,
    out_mp4: Path,
    fade_in: float = 0.30,
    fade_out: float = 0.22,
) -> None:
    """Open right at 0:00 with rapid-cut energetic live animations, then dissolve cleanly into the CoRE Stack Title Card!"""
    intro_hold = min(10.5, max(7.5, target_dur * 0.34))
    n_clips = len(clip_names)
    xf = 0.28
    # Exact duration math: n_clips teaser segments + 1 intro card with n_clips crossfades of xf
    total_clips_budget = (target_dur - intro_hold) + n_clips * xf
    per_clip = max(2.4, total_clips_budget / float(n_clips))

    teaser_starts = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    inputs: List[str] = []
    f_parts: List[str] = []
    for i, cname in enumerate(clip_names):
        src = MEDIA_DIR / cname
        ss = teaser_starts[i] if i < len(teaser_starts) else 0.0
        if ss > 0.0:
            inputs += ["-ss", f"{ss:.2f}", "-i", str(src)]
        else:
            inputs += ["-stream_loop", "-1", "-i", str(src)]
        spd = 0.68 if cname.startswith(("anim_01", "anim_02", "anim_03", "anim_04", "anim_05", "anim_06")) else 1.0
        # Normalize fps, pad safely if any clip ends slightly short, trim to exact per_clip & match timebase!
        f_parts.append(
            f"[{i}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=white,"
            f"setpts=(PTS-STARTPTS)*{spd:.2f},fps={FPS},tpad=stop_mode=clone:stop_duration=4,"
            f"trim=0:{per_clip:.3f},setpts=PTS-STARTPTS,settb=1/30000,format=yuv420p[c{i}]"
        )

    prev = "c0"
    cur_len = per_clip
    for i in range(1, n_clips):
        nxt = f"m{i}"
        off = max(0.1, cur_len - xf)
        f_parts.append(f"[{prev}][c{i}]xfade=transition=fade:duration={xf:.2f}:offset={off:.3f}[{nxt}]")
        prev = nxt
        cur_len = off + per_clip

    intro_idx = n_clips
    inputs += ["-loop", "1", "-t", f"{intro_hold + 0.5:.3f}", "-i", str(intro_png)]
    f_parts.append(
        f"[{intro_idx}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=#0f172a,fps={FPS},"
        f"trim=0:{intro_hold:.3f},setpts=PTS-STARTPTS,settb=1/30000,format=yuv420p[intro]"
    )

    if pill_png is not None:
        pill_idx = n_clips + 1
        inputs += ["-loop", "1", "-t", f"{cur_len + 0.5:.3f}", "-i", str(pill_png)]
        f_parts.append(
            f"[{prev}][{pill_idx}:v]overlay=0:0:shortest=1,fps={FPS},settb=1/30000,format=yuv420p[reel]"
        )
        reel_lbl = "reel"
    else:
        reel_lbl = prev

    final_off = max(0.1, cur_len - xf)
    f_str = _fade_clause(target_dur, fade_in, fade_out)
    f_parts.append(
        f"[{reel_lbl}][intro]xfade=transition=fade:duration={xf:.2f}:offset={final_off:.3f},"
        f"trim=0:{target_dur:.3f},setpts=PTS-STARTPTS{f_str},format=yuv420p[vout]"
    )

    _run_ffmpeg([
        *inputs,
        "-filter_complex", ";".join(f_parts),
        "-map", "[vout]",
        "-t", f"{target_dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])
    got = _media_duration(out_mp4)
    if abs(got - target_dur) > 0.6:
        raise RuntimeError(f"Hook reel duration mismatch: expected {target_dur:.2f}s, got {got:.2f}s")


def _render_animated_mosaic(
    clip_names: List[str],
    frame_overlay_png: Path,
    target_dur: float,
    out_mp4: Path,
    fade_in: float = 0.22,
    fade_out: float = 0.22,
) -> None:
    """Animate ALL FOUR Masalia showcase videos LIVE simultaneously in a 2x2 grid inside the branded frame!"""
    # Crop boxes matching our clean map area inside each 1920x1080 clip (skip left legend & bottom HUD)
    crop_fracs = [
        (0.23, 0.08, 0.74, 0.80),  # anim_02 Runoff
        (0.23, 0.08, 0.74, 0.80),  # anim_06 Waterbodies
        (0.23, 0.08, 0.73, 0.80),  # anim_08 MWS In/Out
        (0.23, 0.08, 0.48, 0.80),  # anim_09 8-Year 10m Crop Cycles (skip left legend & right dock)
    ]
    inputs: List[str] = []
    f_parts: List[str] = [f"color=c=#0f172a:s={WIDTH}x{HEIGHT}:r={FPS}:d={target_dur:.3f}[bg0]"]

    prev = "bg0"
    for i, (cname, (sx, sy, sw, sh), (fx, fy, fw, fh)) in enumerate(zip(clip_names, MOSAIC_SLOTS, crop_fracs)):
        inputs += ["-stream_loop", "-1", "-i", str(MEDIA_DIR / cname)]
        f_parts.append(
            f"[{i}:v]crop=iw*{fw:.3f}:ih*{fh:.3f}:iw*{fx:.3f}:ih*{fy:.3f},"
            f"scale={sw}:{sh}:flags=lanczos,fps={FPS},trim=0:{target_dur:.3f},setpts=PTS-STARTPTS[t{i}]"
        )
        nxt = f"bg{i + 1}"
        f_parts.append(f"[{prev}][t{i}]overlay={sx}:{sy}:shortest=1[{nxt}]")
        prev = nxt

    ov_idx = len(clip_names)
    inputs += ["-loop", "1", "-t", f"{target_dur:.3f}", "-i", str(frame_overlay_png)]
    f_str = _fade_clause(target_dur, fade_in, fade_out)
    f_parts.append(f"[{prev}][{ov_idx}:v]overlay=0:0:shortest=1{f_str},format=yuv420p[vout]")

    _run_ffmpeg([
        *inputs,
        "-filter_complex", ";".join(f_parts),
        "-map", "[vout]",
        "-t", f"{target_dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an",
        str(out_mp4),
    ])


# ---------------------------------------------------------------------------
# Full Language Build Pipeline
# ---------------------------------------------------------------------------
async def build_language_video(
    lang: str,
    voice: str,
    rate: str,
    out_dir: Path,
    work_dir: Path,
) -> Dict[str, object]:
    lang_work = work_dir / lang
    lang_work.mkdir(parents=True, exist_ok=True)

    intro_png = lang_work / "card_intro.png"
    mosaic_ov_png = lang_work / "mosaic_frame_overlay.png"
    install_png = lang_work / "card_install.png"
    outro_png = lang_work / "card_outro.png"
    thumb_png = out_dir / f"thumbnail_{lang.upper()}_1280x720.png"

    render_intro_card(lang, intro_png)
    render_mosaic_frame_overlay(lang, mosaic_ov_png)
    render_install_card(lang, install_png)
    render_outro_card(lang, outro_png)
    render_thumbnail(lang, thumb_png)

    beat_videos: List[Path] = []
    beat_audios: List[Path] = []
    beat_durs: List[float] = []
    beat_captions: List[List[Tuple[float, float, str]]] = []
    beat_audio_lead = 0.25
    beat_audio_tail = 0.50

    print(f"\n=== Building [{lang.upper()}] Evergreen YouTube Tutorial with voice '{voice}' ===")
    n_beats = len(BEATS)
    for idx, beat in enumerate(BEATS):
        text = beat.narration_en if lang == "en" else beat.narration_hi
        pill_txt = beat.pill_en if lang == "en" else beat.pill_hi
        raw_mp3 = lang_work / f"{beat.beat_id}_voice.mp3"
        audio_dur, caps = await synthesize_beat_audio(text, voice=voice, rate=rate, mp3_path=raw_mp3)

        extra_tail = 3.2 if beat.beat_id == "17_planning_to_print_and_outro" else beat_audio_tail
        seg_dur = round(beat_audio_lead + audio_dur + extra_tail, 3)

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

        fi = 0.30 if idx == 0 else 0.20
        fo = 0.55 if idx == n_beats - 1 else 0.20

        shifted_caps = [(s + beat_audio_lead, e + beat_audio_lead, t) for s, e, t in caps]

        # Burn crisp translucent rounded-pill subtitles onto the segment!
        # Position cleanly above the bottom telemetry HUD (y=968) on map/QGIS clips,
        # and cleanly in the lower margin (y=1058) on branded cards & mosaic!
        sub_bottom_y = (
            1068
            if beat.visual_kind in ("card_install", "animated_mosaic")
            else 968
        )
        raw_seg_mp4 = lang_work / f"{beat.beat_id}_raw.mp4"
        seg_mp4 = lang_work / f"{beat.beat_id}_seg.mp4"
        if beat.visual_kind == "hook_reel_then_intro":
            _render_hook_reel_then_intro(
                beat.sources, intro_png, pill_png, seg_dur, raw_seg_mp4, fade_in=fi, fade_out=fo
            )
        elif beat.visual_kind == "animated_mosaic":
            _render_animated_mosaic(
                beat.sources, mosaic_ov_png, seg_dur, raw_seg_mp4, fade_in=fi, fade_out=fo
            )
        elif beat.visual_kind == "card_install":
            _render_still_video(install_png, seg_dur, raw_seg_mp4, fade_in=fi, fade_out=fo)
        elif beat.visual_kind == "still_pair":
            d_a = seg_dur * 0.56
            d_b = seg_dur - d_a + 0.35
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_still_video(MEDIA_DIR / beat.sources[0], d_a, tmp_a)
            _render_still_video(MEDIA_DIR / beat.sources[1], d_b, tmp_b)
            tmp_m = lang_work / f"{beat.beat_id}_merged.mp4"
            _concat_two_videos(tmp_a, tmp_b, tmp_m, xfade=0.35)
            _render_timed_clip(tmp_m, seg_dur, raw_seg_mp4, loop_clip=False, pill_png=pill_png, fade_in=fi, fade_out=fo)
        elif beat.visual_kind == "clip":
            _render_timed_clip(MEDIA_DIR / beat.sources[0], seg_dur, raw_seg_mp4, loop_clip=beat.loop_clip, pill_png=pill_png, fade_in=fi, fade_out=fo)
        elif beat.visual_kind == "clip_pair":
            d_a = seg_dur * 0.52
            d_b = seg_dur - d_a + 0.35
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_timed_clip(MEDIA_DIR / beat.sources[0], d_a, tmp_a, loop_clip=False, pill_png=pill_png)
            _render_timed_clip(MEDIA_DIR / beat.sources[1], d_b, tmp_b, loop_clip=False, pill_png=pill_png)
            _concat_two_videos(tmp_a, tmp_b, raw_seg_mp4, xfade=0.35, fade_in=fi, fade_out=fo)
        elif beat.visual_kind == "clip_then_outro":
            outro_hold = 6.5
            d_clip = max(8.0, seg_dur - outro_hold + 0.40)
            tmp_a = lang_work / f"{beat.beat_id}_a.mp4"
            tmp_b = lang_work / f"{beat.beat_id}_b.mp4"
            _render_timed_clip(MEDIA_DIR / beat.sources[0], d_clip, tmp_a, loop_clip=False, pill_png=pill_png)
            _render_still_video(outro_png, outro_hold, tmp_b)
            _concat_two_videos(tmp_a, tmp_b, raw_seg_mp4, xfade=0.40, fade_in=fi, fade_out=fo)
        else:
            raise ValueError(f"Unknown visual_kind: {beat.visual_kind}")

        _burn_subtitles_onto_segment(
            raw_seg_mp4,
            shifted_caps,
            lang=lang,
            work_dir=lang_work,
            prefix=beat.beat_id,
            bottom_y=sub_bottom_y,
            out_mp4=seg_mp4,
        )

        actual_v_dur = _media_duration(seg_mp4)
        beat_videos.append(seg_mp4)
        beat_audios.append(padded_wav)
        beat_durs.append(actual_v_dur)
        beat_captions.append(shifted_caps)
        print(f"  [{idx + 1:02d}/{n_beats}] {beat.beat_id:30s} voice={audio_dur:5.2f}s  seg={actual_v_dur:5.2f}s  cues={len(shifted_caps)}")

    # Concatenate video segments & audio segments cleanly (zero re-encode!)
    v_list = lang_work / "v_concat.txt"
    v_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in beat_videos) + "\n", encoding="utf-8")
    merged_video = lang_work / "merged_video.mp4"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(v_list), "-c", "copy", str(merged_video)])

    a_list = lang_work / "a_concat.txt"
    a_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in beat_audios) + "\n", encoding="utf-8")
    merged_voice = lang_work / "merged_voice.wav"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(a_list), "-c:a", "pcm_s16le", str(merged_voice)])

    total_dur = _media_duration(merged_video)
    ambient_wav = lang_work / "ambient_bed.wav"
    _generate_ambient_bed(ambient_wav, total_dur + 0.5)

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

    # Export QA inspection frames (hook reel, title card, live 2x2 mosaic, install card, outro)
    qa_dir = lang_work / "qa_frames"
    qa_dir.mkdir(exist_ok=True)
    qa_points = [
        ("hook", 2.0),
        ("title", max(1.0, beat_durs[0] - 3.0)),
        ("mosaic", beat_durs[0] + 5.0),
        ("install", beat_durs[0] + beat_durs[1] + 3.0),
        ("outro", max(1.0, total_dur - 2.0)),
    ]
    for label, ts in qa_points:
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

    md = f"""# CoRE Stack Explorer for QGIS — Ready-to-Upload YouTube Pack (Indian English & Hindi)

All files in this folder are evergreen and ready to upload directly to YouTube Studio (`1920×1080`, `30 fps`, H.264 + `48 kHz` AAC stereo audio normalized to YouTube loudness, copyright-free procedural ambient underscore, millisecond-synced `.srt` captions, and `1280×720` thumbnails):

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
CoRE Stack Explorer for QGIS — Live Water Balance, Ponds, Rivers, Crop Cycles & Watershed Planning
```

### Description
```text
Watch an entire Indian tehsil (Masalia Block, Dumka, Jharkhand) breathe across fortnightly Rainfall, Surface Runoff, Evapotranspiration, Groundwater Recharge vs Pumping Draft, Cumulative Aquifer Storage, 1,311 Village Ponds, Downhill Rivers & the Mayurakshi Canal, Click-any-MWS Inflow/Outflow Gates, 8–9 Years of 10m IndiaSAT Crop Cycles, 5-Model NRM Site Suitability, and Gram-Sabha-ready A4 Print Maps — all live inside QGIS 3 and QGIS 4 with no tedious setup or coding!

Install & Links:
• Official QGIS Plugins Portal (search "CoRE Stack Explorer" inside QGIS Plugin Manager): https://plugins.qgis.org/plugins/corestack_qgis
• GitHub Showcase, Illustrated Tutorial & Real Masalia DPR/CSV/PDF Samples: https://github.com/amitportal/qgis-plugin-corestack
• Auto-Updating QGIS Plugin Repo URL: https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml
• Latest Release ZIP: https://github.com/amitportal/qgis-plugin-corestack/releases/latest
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
QGIS में CoRE Stack Explorer — जल संतुलन, गाँव के तालाब, नदियाँ, फसल चक्र और ग्राम सभा वॉटरशेड प्लानिंग (हिंदी ट्यूटोरियल)
```

### Description
```text
देखिए कैसे पूरे एक भारतीय ब्लॉक (मासलिया ब्लॉक, दुमका, झारखंड) का पाक्षिक जल संतुलन — वर्षा (Rainfall), सतही बहाव (RunOff), वाष्पोत्सर्जन (ET), भूजल रिचार्ज बनाम दोहन (DeltaG) और संचयी भूजल भंडार (G) — साथ ही 1,311 गाँव के तालाब (खरीफ़-रबी-ज़ायद), बहती नदियाँ और मयूरक्षी नहर, किसी भी माइक्रो-वॉटरशेड के प्रवेश/निकास द्वार, 8–9 वर्षों के 10 मीटर फसल चक्र, 5-मॉडल एनआरएम साइट उपयुक्तता और ग्राम सभा A4 प्रिंट मैप सीधे QGIS 3 और QGIS 4 में लाइव चलते हैं — बिना किसी झंझट वाले सेटअप या कोडिंग के!

इंस्टॉल और महत्वपूर्ण लिंक:
• ऑफिशियल QGIS प्लगइन पोर्टल (QGIS Plugin Manager में "CoRE Stack Explorer" खोजें): https://plugins.qgis.org/plugins/corestack_qgis
• गिटहब शोकेस, ट्यूटोरियल और मासलिया सैंपल रिपोर्ट (HTML/CSV/PDF): https://github.com/amitportal/qgis-plugin-corestack
• ऑटो-अपडेटिंग QGIS रिपॉज़िटरी XML: https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml
• लेटेस्ट रिलीज़ ज़िप डाउनलोड: https://github.com/amitportal/qgis-plugin-corestack/releases/latest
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
    langs = [args.only_lang] if args.only_lang else ["en", "hi"]
    if "en" in langs:
        results["en"] = await build_language_video("en", args.voice_en, args.rate, out_dir, work_dir)
    if "hi" in langs:
        results["hi"] = await build_language_video("hi", args.voice_hi, args.rate, out_dir, work_dir)
    if "en" in results and "hi" in results:
        pack_path = write_upload_pack(results, out_dir)
        print(f"\nWrote YouTube Upload Pack: {pack_path}")
    if not args.keep_tmp:
        qa_out = out_dir / "_qa_frames"
        qa_out.mkdir(exist_ok=True)
        for lg in langs:
            for fp in Path(results[lg]["qa_dir"]).glob("*.png"):
                shutil.copy2(fp, qa_out / fp.name)
        shutil.rmtree(work_dir)
        print(f"Cleaned temporary build intermediates; saved QA frames in {qa_out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build evergreen Indian English & Hindi 1080p YouTube tutorials for CoRE Stack QGIS.")
    ap.add_argument(
        "--out-dir",
        default="/home/kamit/core-stack/core-stack-backend/outputs/youtube_tutorial",
        help="Destination folder for upload-ready MP4s, SRTs, thumbnails, and metadata pack.",
    )
    ap.add_argument("--voice-en", default="en-IN-PrabhatNeural", help="Indian English edge-tts voice.")
    ap.add_argument("--voice-hi", default="hi-IN-MadhurNeural", help="Indian Hindi edge-tts voice.")
    ap.add_argument("--rate", default="+5%", help="Speech rate adjustment (e.g. +5%, +0%).")
    ap.add_argument("--only-lang", choices=["en", "hi"], default=None, help="Build only one language (en or hi).")
    ap.add_argument("--keep-tmp", action="store_true", help="Keep intermediate build files.")
    args = ap.parse_args()
    asyncio.run(_amain(args))


if __name__ == "__main__":
    main()
