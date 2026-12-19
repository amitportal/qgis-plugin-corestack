"""9-script Indic transliteration, Indian toponym alias folding, and viewport-aware fuzzy search.

Pure Python standard library — powers Ctrl+K Locator, Omnibox search over STAC states,
districts, blocks, Pan-India collections, 80+ layer families, and loaded vector features.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .codes import normalize_indic_digits

# ---------------------------------------------------------------------------
# 1. Nine-Script Indic Unicode -> Phonetic Latin Transliterator
# ---------------------------------------------------------------------------
# Offsets relative to each Indic block's base codepoint (Devanagari = 0x0900):
# All 9 major Brahmic scripts in India share the ISCII-aligned Unicode layout!

_INDIC_BLOCK_BASES = (
    0x0900,  # Devanagari (Hindi, Marathi, Nepali, Sanskrit)
    0x0980,  # Bengali / Assamese
    0x0A00,  # Gurmukhi (Punjabi)
    0x0A80,  # Gujarati
    0x0B00,  # Odia
    0x0B80,  # Tamil
    0x0C00,  # Telugu
    0x0C80,  # Kannada
    0x0D00,  # Malayalam
)

_INDEPENDENT_VOWELS = {
    0x05: "a", 0x06: "aa", 0x07: "i", 0x08: "ee", 0x09: "u", 0x0A: "oo",
    0x0B: "ri", 0x0E: "e", 0x0F: "e", 0x10: "ai", 0x12: "o", 0x13: "o", 0x14: "au",
}

_CONSONANTS = {
    0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "ng",
    0x1A: "ch", 0x1B: "chh", 0x1C: "j", 0x1D: "jh", 0x1E: "ny",
    0x1F: "t", 0x20: "th", 0x21: "d", 0x22: "dh", 0x23: "n",
    0x24: "t", 0x25: "th", 0x26: "d", 0x27: "dh", 0x28: "n", 0x29: "n",
    0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m",
    0x2F: "y", 0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l",
    0x35: "v", 0x36: "sh", 0x37: "sh", 0x38: "s", 0x39: "h",
    0x58: "k", 0x59: "kh", 0x5A: "g", 0x5B: "z", 0x5C: "d", 0x5D: "dh",
    0x5E: "f", 0x5F: "y",
}

_MATRAS = {
    0x3E: "a", 0x3F: "i", 0x40: "i", 0x41: "u", 0x42: "u", 0x43: "ri",
    0x46: "e", 0x47: "e", 0x48: "ai", 0x4A: "o", 0x4B: "o", 0x4C: "au",
}

_ANUSVARA = {0x01: "n", 0x02: "n", 0x03: "h"}
_VIRAMA = 0x4D
_NUKTA = 0x3C


def transliterate_indic(text: str) -> str:
    """Transliterate 9 Indian scripts to clean Latin ASCII while preserving non-Indic text."""
    if not isinstance(text, str) or not text:
        return ""
    text = normalize_indic_digits(text)
    out: List[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        cp = ord(ch)
        matched_base = None
        for base in _INDIC_BLOCK_BASES:
            if base <= cp < base + 0x80:
                matched_base = base
                break
        if matched_base is None:
            out.append(ch)
            i += 1
            continue

        off = cp - matched_base
        if off in _INDEPENDENT_VOWELS:
            out.append(_INDEPENDENT_VOWELS[off])
            i += 1
        elif off in _CONSONANTS:
            base_cons = _CONSONANTS[off]
            i += 1
            # Consume optional nukta
            if i < n and (ord(text[i]) - matched_base) == _NUKTA:
                i += 1
            # Peek next sign: virama suppresses inherent 'a'; matra replaces it
            if i < n and matched_base <= ord(text[i]) < matched_base + 0x80:
                nxt = ord(text[i]) - matched_base
                if nxt == _VIRAMA:
                    out.append(base_cons)
                    i += 1
                elif nxt in _MATRAS:
                    out.append(base_cons + _MATRAS[nxt])
                    i += 1
                else:
                    # Drop schwa at word end
                    out.append(base_cons + "a")
            else:
                out.append(base_cons)
        elif off in _MATRAS:
            out.append(_MATRAS[off])
            i += 1
        elif off in _ANUSVARA:
            out.append(_ANUSVARA[off])
            i += 1
        elif off in (_VIRAMA, _NUKTA):
            i += 1
        else:
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------
# 2. Indian Historical / Spelling Alias Table & Phonetic Folding
# ---------------------------------------------------------------------------

_INDIAN_ALIAS_MAP: Dict[str, str] = {
    "orissa": "odisha",
    "uttaranchal": "uttarakhand",
    "pondicherry": "puducherry",
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "madras": "chennai",
    "ananthapur": "anantapur",
    "ananthapuramu": "anantapur",
    "anantapuramu": "anantapur",
    "ahmednagar": "ahmadnagar",
    "ahilyanagar": "ahmadnagar",
    "bandipura": "bandipora",
    "bandipore": "bandipora",
    "karsiyang": "kurseong",
    "mandlgarh": "mandalgarh",
    "masaliya": "masalia",
    "seraikela": "saraikela",
    "saraikela kharsawan": "saraikela-kharsawan",
    "east singhbhum": "east singhbhum",
    "purbi singhbhum": "east singhbhum",
    "pashchimi singhbhum": "west singhbhum",
    "daltonganj": "medininagar",
    "allahabad": "prayagraj",
    "faizabad": "ayodhya",
    "gurgaon": "gurugram",
    "mysore": "mysuru",
    "mangalore": "mangaluru",
    "belgaum": "belagavi",
    "gulbarga": "kalaburagi",
    "bellary": "ballari",
    "bijapur": "vijayapura",
    "shimoga": "shivamogga",
    "trivandrum": "thiruvananthapuram",
    "cochin": "kochi",
    "baroda": "vadodara",
    "poona": "pune",
    "aurangabad": "chhatrapati sambhajinagar",
    "osmanabad": "dharashiv",
    "hoshangabad": "narmadapuram",
    "cawnpore": "kanpur",
    "banaras": "varanasi",
    "benares": "varanasi",
    "j&k": "jammu and kashmir",
    "jk": "jammu and kashmir",
    "jh": "jharkhand",
    "rj": "rajasthan",
    "mp": "madhya pradesh",
    "up": "uttar pradesh",
    "ap": "andhra pradesh",
    "wb": "west bengal",
    "mh": "maharashtra",
    "gj": "gujarat",
    "tn": "tamil nadu",
    "ka": "karnataka",
    "kl": "kerala",
    "cg": "chhattisgarh",
    "od": "odisha",
    "or": "odisha",
    "br": "bihar",
    "hp": "himachal pradesh",
    "uk": "uttarakhand",
    "pb": "punjab",
    "hr": "haryana",
    "as": "assam",
    "ts": "telangana",
    "tg": "telangana",
}

_ORDINAL_RE = re.compile(r"\b(\d+|i{1,3}|iv|v|vi{1,3}|ix|x)\b", re.IGNORECASE)
_CLEAN_RE = re.compile(r"[^\w\s]+", re.UNICODE)


def normalize_search_text(text: str) -> str:
    """Transliterate Indic scripts, fold accents & aliases, collapse whitespace."""
    if not isinstance(text, str):
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = transliterate_indic(s).lower().replace("_", " ").replace("-", " ")
    s = _CLEAN_RE.sub(" ", s)
    tokens = [t for t in s.split() if t]
    if not tokens:
        return ""
    joined = " ".join(tokens)
    if joined in _INDIAN_ALIAS_MAP:
        joined = _INDIAN_ALIAS_MAP[joined]
        tokens = joined.split()
    else:
        tokens = [_INDIAN_ALIAS_MAP.get(tok, tok) for tok in tokens]
    return " ".join(tokens)


def phonetic_skeleton(text: str) -> str:
    """Fold common Indian Romanization variants (ph->f, bh->b, w->v, aa->a, ee->i, oo->u, z->j)."""
    s = normalize_search_text(text)
    if not s:
        return ""
    # Strip trailing 'a' on long words from Devanagari inherent schwa
    words = []
    for w in s.split():
        w = (
            w.replace("ph", "f")
            .replace("sh", "s")
            .replace("kh", "k")
            .replace("gh", "g")
            .replace("bh", "b")
            .replace("dh", "d")
            .replace("th", "t")
            .replace("chh", "c")
            .replace("ch", "c")
            .replace("zh", "j")
            .replace("w", "v")
            .replace("z", "j")
            .replace("q", "k")
        )
        w = re.sub(r"([a-z])\1+", r"\1", w)
        w = w.replace("ee", "i").replace("oo", "u").replace("ou", "u").replace("au", "o")
        w = w.replace("iya", "ia").replace("ya", "ia")
        if len(w) > 4 and w.endswith("a"):
            w = w[:-1]
        # Fold Indic inherent medial schwa 'a' between consonants (e.g. 'dumaka' <-> 'dumka')
        if len(w) >= 4:
            w = re.sub(r"(?<=[bcdfghjklmnpqrstvwxyz])a(?=[bcdfghjklmnpqrstvwxyz])", "", w)
        words.append(w)
    return " ".join(words)


def _extract_numeric_ordinals(text: str) -> Tuple[str, ...]:
    nums = re.findall(r"\b\d+\b", normalize_indic_digits(text or ""))
    return tuple(nums)


def _trigrams(s: str) -> set:
    if not s:
        return set()
    padded = f"  {s} "
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def _levenshtein_ratio(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    la, lb = len(a), len(b)
    if abs(la - lb) > max(la, lb) * 0.65:
        return 0.0
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, 1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    dist = prev[lb]
    return max(0.0, 1.0 - dist / float(max(la, lb)))


def score_fuzzy_text(query: str, candidate: str) -> float:
    """Compute a [0.0..1.0] Unicode-safe, Indic-phonetic, ordinal-protected fuzzy score."""
    if not query or not candidate:
        return 0.0
    raw_q = unicodedata.normalize("NFKC", str(query)).strip().lower()
    raw_c = unicodedata.normalize("NFKC", str(candidate)).strip().lower()
    if not raw_q or not raw_c:
        return 0.0
    if raw_q == raw_c:
        return 1.0

    # Numeric ordinal protection: 'Ward 1' must never fuzzy-match 'Ward 2'
    q_nums = _extract_numeric_ordinals(raw_q)
    c_nums = _extract_numeric_ordinals(raw_c)
    if q_nums and c_nums and set(q_nums) != set(c_nums):
        return 0.0

    nq = normalize_search_text(raw_q)
    nc = normalize_search_text(raw_c)
    if not nq or not nc:
        # Handle CJK / non-Latin exact or substring matches cleanly
        if raw_q in raw_c:
            return 0.9 if raw_c.startswith(raw_q) else 0.8
        return 0.0

    if nq == nc:
        return 1.0
    if nc.startswith(nq):
        return 0.95
    if nq in nc:
        return 0.88

    pq = phonetic_skeleton(nq)
    pc = phonetic_skeleton(nc)
    if pq and pc:
        if pq == pc:
            return 0.96
        if pc.startswith(pq):
            return 0.91
        if pq in pc:
            return 0.85

    q_toks = [t for t in nq.split() if t]
    c_toks = [t for t in nc.split() if t]
    if not q_toks or not c_toks:
        return 0.0

    # Token-wise best match across normalized and phonetic forms
    pq_toks = [t for t in pq.split() if t]
    pc_toks = [t for t in pc.split() if t]
    scores: List[float] = []
    for idx, qt in enumerate(q_toks):
        pqt = pq_toks[idx] if idx < len(pq_toks) else qt
        best = 0.0
        for c_idx, ct in enumerate(c_toks):
            pct = pc_toks[c_idx] if c_idx < len(pc_toks) else ct
            if qt == ct:
                best = 1.0
                break
            if pqt == pct:
                best = max(best, 0.95)
            elif ct.startswith(qt) or pct.startswith(pqt):
                best = max(best, 0.88)
            else:
                lev = max(_levenshtein_ratio(qt, ct), _levenshtein_ratio(pqt, pct))
                if lev > best:
                    best = lev
        scores.append(best)
    token_avg = sum(scores) / len(scores)

    tq = _trigrams(pq or nq)
    tc = _trigrams(pc or nc)
    jaccard = len(tq & tc) / float(len(tq | tc)) if (tq and tc) else 0.0

    combined = max(token_avg * 0.92, jaccard * 0.85)
    return round(min(1.0, combined), 4)


# ---------------------------------------------------------------------------
# 3. Viewport-Aware STAC Catalog & Loaded-Layer Fuzzy Search
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StacSearchHit:
    kind: str  # 'block' | 'district' | 'state' | 'pan_india' | 'layer' | 'feature'
    title: str
    subtitle: str
    score: float
    in_view: bool
    bbox: Optional[Tuple[float, float, float, float]]
    lat: Optional[float]
    lon: Optional[float]
    payload: Dict[str, Any]


def bbox_intersects(a: Sequence[float], b: Sequence[float]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def search_stac_index(
    query: str,
    stac_index: Dict[str, Any],
    metadata_registry: Optional[Dict[str, Any]] = None,
    view_bbox: Optional[Sequence[float]] = None,
    scope: str = "auto",  # 'auto' | 'view' | 'india'
    limit: int = 25,
) -> List[StacSearchHit]:
    """Search STAC blocks, districts, states, Pan-India collections, and 80+ layer types."""
    q = (query or "").strip()
    hits: List[StacSearchHit] = []
    blocks = stac_index.get("blocks") or []

    # 1. Tehsil / Block collections
    for b in blocks:
        bbox = b.get("bbox")
        in_view = bool(bbox and view_bbox and bbox_intersects(bbox, view_bbox))
        if scope == "view" and not in_view:
            continue

        block_name = b.get("block", "")
        district_name = b.get("district", "")
        state_name = b.get("state", "")
        full_label = f"{block_name} {district_name} {state_name}"

        if not q:
            if scope == "view" and in_view:
                score = 0.8
            else:
                continue
        else:
            score = max(
                score_fuzzy_text(q, block_name),
                score_fuzzy_text(q, f"{block_name}, {district_name}") * 0.98,
                score_fuzzy_text(q, full_label) * 0.95,
                score_fuzzy_text(q, district_name) * 0.78,
                score_fuzzy_text(q, state_name) * 0.65,
            )
            if score < 0.56:
                continue

        boosted = min(1.0, score + (0.08 if (in_view and scope == "auto") else 0.0))
        hits.append(
            StacSearchHit(
                kind="block",
                title=f"{block_name.replace('_', ' ').title()}",
                subtitle=(
                    f"Tehsil/Block · {district_name.replace('_', ' ').title()}, "
                    f"{state_name.replace('_', ' ').title()} ({b.get('item_count', 0)} STAC items)"
                ),
                score=round(boosted, 4),
                in_view=in_view,
                bbox=tuple(bbox) if bbox and len(bbox) == 4 else None,
                lat=b.get("lat"),
                lon=b.get("lon"),
                payload=b,
            )
        )

    # 2. Pan-India STAC Collections
    if q and scope != "view":
        for col in stac_index.get("pan_india_collections") or []:
            title = col.get("title") or col.get("id") or ""
            score = max(
                score_fuzzy_text(q, title),
                score_fuzzy_text(q, col.get("id", "")) * 0.92,
            )
            if score >= 0.60:
                hits.append(
                    StacSearchHit(
                        kind="pan_india",
                        title=title,
                        subtitle=f"Pan-India STAC Collection ({col.get('item_count', 0)} items)",
                        score=round(score * 0.94, 4),
                        in_view=True,
                        bbox=(68.0, 6.0, 97.4, 37.1),
                        lat=22.0,
                        lon=82.5,
                        payload=col,
                    )
                )

    # 3. Canonical Layer Families / Methodologies
    if q and metadata_registry:
        for lkey, lmeta in (metadata_registry.get("layers") or {}).items():
            dname = lmeta.get("display_name") or lkey
            theme = lmeta.get("theme") or ""
            score = max(
                score_fuzzy_text(q, dname),
                score_fuzzy_text(q, lkey) * 0.9,
                score_fuzzy_text(q, theme) * 0.8,
            )
            if score >= 0.68:
                hits.append(
                    StacSearchHit(
                        kind="layer",
                        title=dname,
                        subtitle=f"STAC Layer ({lmeta.get('layer_type', '')}) · Theme: {theme or 'General'}",
                        score=round(score * 0.88, 4),
                        in_view=False,
                        bbox=None,
                        lat=None,
                        lon=None,
                        payload={"layer_key": lkey, **lmeta},
                    )
                )

    hits.sort(key=lambda h: (-h.score, not h.in_view, h.title))
    return hits[:limit]


def search_loaded_features(
    query: str,
    features: Iterable[Dict[str, Any]],
    layer_name: str = "Layer",
    view_bbox: Optional[Sequence[float]] = None,
    limit: int = 20,
) -> List[StacSearchHit]:
    """Value-only, arbitrary-int-safe fuzzy search across GeoJSON feature property values."""
    q = (query or "").strip()
    if not q:
        return []
    hits: List[StacSearchHit] = []
    for feat in features:
        props = feat.get("properties") or {}
        best = 0.0
        matched_val = ""
        # Match ONLY property VALUES (never property key names!)
        for val in props.values():
            if val is None or isinstance(val, (dict, list)):
                continue
            sval = str(val).strip()
            if not sval:
                continue
            sc = score_fuzzy_text(q, sval)
            if sc > best:
                best = sc
                matched_val = sval
        if best < 0.65:
            continue
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates")
        bbox = None
        lat = lon = None
        if coords:
            lons: List[float] = []
            lats: List[float] = []

            def _walk(obj: Any) -> None:
                if isinstance(obj, (list, tuple)) and obj:
                    if isinstance(obj[0], (int, float)) and len(obj) >= 2:
                        lons.append(float(obj[0]))
                        lats.append(float(obj[1]))
                    else:
                        for item in obj:
                            _walk(item)

            _walk(coords)
            if lons:
                bbox = (min(lons), min(lats), max(lons), max(lats))
                lon = (bbox[0] + bbox[2]) / 2.0
                lat = (bbox[1] + bbox[3]) / 2.0
        in_view = bool(bbox and view_bbox and bbox_intersects(bbox, view_bbox))
        hits.append(
            StacSearchHit(
                kind="feature",
                title=matched_val,
                subtitle=f"Loaded Layer: {layer_name}",
                score=round(min(1.0, best + (0.05 if in_view else 0.0)), 4),
                in_view=in_view,
                bbox=bbox,
                lat=lat,
                lon=lon,
                payload={"feature": feat, "layer_name": layer_name},
            )
        )
    hits.sort(key=lambda h: (-h.score, not h.in_view, h.title))
    return hits[:limit]
