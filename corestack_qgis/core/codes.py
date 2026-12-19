"""Pure-Python OLC (Plus Code), India Post DIGIPIN, DD/DMS coordinates, and CS-* entity handles.

Zero third-party or PyQGIS dependencies.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 1. Indic Digit Normalization (9 Indian Unicode scripts)
# ---------------------------------------------------------------------------

_INDIC_ZERO_CODEPOINTS = (
    0x0966,  # Devanagari
    0x09E6,  # Bengali
    0x0A66,  # Gurmukhi
    0x0AE6,  # Gujarati
    0x0B66,  # Odia
    0x0BE6,  # Tamil
    0x0C66,  # Telugu
    0x0CE6,  # Kannada
    0x0D66,  # Malayalam
)


def normalize_indic_digits(text: str) -> str:
    if not isinstance(text, str):
        return ""
    out: List[str] = []
    for ch in text:
        cp = ord(ch)
        mapped = False
        for zero in _INDIC_ZERO_CODEPOINTS:
            if zero <= cp <= zero + 9:
                out.append(str(cp - zero))
                mapped = True
                break
        if not mapped:
            out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------------------
# 2. Open Location Code (Plus Code) — Spec-Compliant, 15-Digit Cap, O(1) Wrap
# ---------------------------------------------------------------------------

OLC_ALPHABET = "23456789CFGHJMPQRVWX"
_OLC_SEPARATOR = "+"
_OLC_SEPARATOR_POSITION = 8
_OLC_PADDING_CHAR = "0"
_OLC_ENCODING_BASE = 20
_OLC_LATITUDE_MAX = 90.0
_OLC_LONGITUDE_MAX = 180.0
_OLC_PAIR_CODE_LENGTH = 10
_OLC_MAX_DIGIT_COUNT = 15
_OLC_GRID_CODE_LENGTH = _OLC_MAX_DIGIT_COUNT - _OLC_PAIR_CODE_LENGTH
_OLC_GRID_ROWS = 5
_OLC_GRID_COLUMNS = 4
_OLC_PAIR_PRECISION = _OLC_ENCODING_BASE ** 3
_OLC_FINAL_LAT_PRECISION = _OLC_PAIR_PRECISION * (_OLC_GRID_ROWS ** _OLC_GRID_CODE_LENGTH)
_OLC_FINAL_LON_PRECISION = _OLC_PAIR_PRECISION * (_OLC_GRID_COLUMNS ** _OLC_GRID_CODE_LENGTH)
_OLC_CHAR_VALUES = {ch: idx for idx, ch in enumerate(OLC_ALPHABET)}


@dataclass(frozen=True)
class OlcArea:
    code: str
    latitude_lo: float
    longitude_lo: float
    latitude_hi: float
    longitude_hi: float
    latitude_center: float
    longitude_center: float
    code_length: int
    bbox: Tuple[float, float, float, float]


def _clip_latitude(lat: float) -> float:
    return min(_OLC_LATITUDE_MAX, max(-_OLC_LATITUDE_MAX, lat))


def _normalize_longitude(lon: float) -> float:
    wrapped = (((lon + _OLC_LONGITUDE_MAX) % 360.0) + 360.0) % 360.0 - _OLC_LONGITUDE_MAX
    return 0.0 if wrapped == 0.0 else wrapped


def _olc_lat_precision(length: int) -> float:
    if length <= _OLC_PAIR_CODE_LENGTH:
        return float(_OLC_ENCODING_BASE ** math.floor(length / -2 + 2))
    return (_OLC_ENCODING_BASE ** -3) / (_OLC_GRID_ROWS ** (length - _OLC_PAIR_CODE_LENGTH))


def is_valid_olc(code: str) -> bool:
    if not isinstance(code, str) or len(code) <= 1:
        return False
    sep_index = code.find(_OLC_SEPARATOR)
    if sep_index == -1 or sep_index != code.rfind(_OLC_SEPARATOR):
        return False
    if sep_index > _OLC_SEPARATOR_POSITION or sep_index % 2 == 1:
        return False
    if len(code) - sep_index - 1 == 1:
        return False

    upper = code.upper()
    pad_index = upper.find(_OLC_PADDING_CHAR)
    if pad_index != -1:
        if sep_index < _OLC_SEPARATOR_POSITION:
            return False
        if pad_index == 0 or pad_index % 2 == 1:
            return False
        if len(upper) != sep_index + 1:
            return False
        for i in range(pad_index, sep_index):
            if upper[i] != _OLC_PADDING_CHAR:
                return False

    clean = upper.replace("+", "").replace("0", "")
    if len(clean) > _OLC_MAX_DIGIT_COUNT:
        return False
    for ch in upper:
        if ch not in (_OLC_SEPARATOR, _OLC_PADDING_CHAR) and ch not in _OLC_CHAR_VALUES:
            return False
    return True


def is_short_olc(code: str) -> bool:
    if not is_valid_olc(code):
        return False
    sep_index = code.find(_OLC_SEPARATOR)
    return 0 <= sep_index < _OLC_SEPARATOR_POSITION


def is_full_olc(code: str) -> bool:
    if not is_valid_olc(code) or is_short_olc(code):
        return False
    upper = code.upper()
    first_lat = _OLC_CHAR_VALUES.get(upper[0], 0) * _OLC_ENCODING_BASE
    if first_lat >= _OLC_LATITUDE_MAX * 2:
        return False
    if len(upper) > 1:
        first_lon = _OLC_CHAR_VALUES.get(upper[1], 0) * _OLC_ENCODING_BASE
        if first_lon >= _OLC_LONGITUDE_MAX * 2:
            return False
    return True


def encode_olc(latitude: float, longitude: float, code_length: int = 10) -> str:
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        raise ValueError("encode_olc: coordinates must be finite")
    if (
        not isinstance(code_length, int)
        or code_length < 2
        or (code_length < _OLC_PAIR_CODE_LENGTH and code_length % 2 == 1)
    ):
        raise ValueError(f"Invalid OLC length: {code_length}")

    length = min(code_length, _OLC_MAX_DIGIT_COUNT)
    lat = _clip_latitude(latitude)
    lon = _normalize_longitude(longitude)
    if lat == _OLC_LATITUDE_MAX:
        lat -= _olc_lat_precision(length)

    lat_int = int(math.floor(round((lat + _OLC_LATITUDE_MAX) * _OLC_FINAL_LAT_PRECISION * 1e6) / 1e6))
    lon_int = int(math.floor(round((lon + _OLC_LONGITUDE_MAX) * _OLC_FINAL_LON_PRECISION * 1e6) / 1e6))
    max_lat_int = int(_OLC_LATITUDE_MAX * 2 * _OLC_FINAL_LAT_PRECISION)
    lat_int = max(0, min(max_lat_int - 1, lat_int))
    max_lon_int = int(_OLC_LONGITUDE_MAX * 2 * _OLC_FINAL_LON_PRECISION)
    lon_int = ((lon_int % max_lon_int) + max_lon_int) % max_lon_int

    digits = [""] * _OLC_MAX_DIGIT_COUNT
    for i in range(_OLC_MAX_DIGIT_COUNT - 1, _OLC_PAIR_CODE_LENGTH - 1, -1):
        lat_digit = lat_int % _OLC_GRID_ROWS
        lon_digit = lon_int % _OLC_GRID_COLUMNS
        digits[i] = OLC_ALPHABET[lat_digit * _OLC_GRID_COLUMNS + lon_digit]
        lat_int //= _OLC_GRID_ROWS
        lon_int //= _OLC_GRID_COLUMNS
    for pos in range(_OLC_PAIR_CODE_LENGTH - 2, -1, -2):
        lat_digit = lat_int % _OLC_ENCODING_BASE
        lon_digit = lon_int % _OLC_ENCODING_BASE
        digits[pos] = OLC_ALPHABET[lat_digit]
        digits[pos + 1] = OLC_ALPHABET[lon_digit]
        lat_int //= _OLC_ENCODING_BASE
        lon_int //= _OLC_ENCODING_BASE

    if length < _OLC_SEPARATOR_POSITION:
        return "".join(digits[:length]).ljust(_OLC_SEPARATOR_POSITION, _OLC_PADDING_CHAR) + _OLC_SEPARATOR
    return "".join(digits[:_OLC_SEPARATOR_POSITION]) + _OLC_SEPARATOR + "".join(digits[_OLC_SEPARATOR_POSITION:length])


def decode_olc(code: str) -> OlcArea:
    if not is_full_olc(code):
        raise ValueError(f"Invalid full OLC: {code}")
    upper = code.upper()
    clean = upper.replace("+", "").replace("0", "")
    code_length = len(clean)

    lat_res = _OLC_ENCODING_BASE * _OLC_FINAL_LAT_PRECISION
    lon_res = _OLC_ENCODING_BASE * _OLC_FINAL_LON_PRECISION
    lat_int = 0.0
    lon_int = 0.0

    pair_count = min(code_length, _OLC_PAIR_CODE_LENGTH)
    for i in range(0, pair_count, 2):
        if i > 0:
            lat_res /= _OLC_ENCODING_BASE
            lon_res /= _OLC_ENCODING_BASE
        lat_int += _OLC_CHAR_VALUES[clean[i]] * lat_res
        lon_int += _OLC_CHAR_VALUES[clean[i + 1]] * lon_res
    for i in range(_OLC_PAIR_CODE_LENGTH, code_length):
        lat_res /= _OLC_GRID_ROWS
        lon_res /= _OLC_GRID_COLUMNS
        digit = _OLC_CHAR_VALUES[clean[i]]
        lat_int += (digit // _OLC_GRID_COLUMNS) * lat_res
        lon_int += (digit % _OLC_GRID_COLUMNS) * lon_res

    lat_lo = -_OLC_LATITUDE_MAX + lat_int / _OLC_FINAL_LAT_PRECISION
    lat_hi = -_OLC_LATITUDE_MAX + (lat_int + lat_res) / _OLC_FINAL_LAT_PRECISION
    lon_lo = -_OLC_LONGITUDE_MAX + lon_int / _OLC_FINAL_LON_PRECISION
    lon_hi = -_OLC_LONGITUDE_MAX + (lon_int + lon_res) / _OLC_FINAL_LON_PRECISION

    return OlcArea(
        code=upper,
        latitude_lo=lat_lo,
        longitude_lo=lon_lo,
        latitude_hi=lat_hi,
        longitude_hi=lon_hi,
        latitude_center=min((lat_lo + lat_hi) / 2.0, _OLC_LATITUDE_MAX),
        longitude_center=min((lon_lo + lon_hi) / 2.0, _OLC_LONGITUDE_MAX),
        code_length=code_length,
        bbox=(lon_lo, lat_lo, lon_hi, lat_hi),
    )


def recover_nearest_olc(short_code: str, ref_lat: float, ref_lon: float) -> str:
    if is_full_olc(short_code):
        return short_code.upper()
    if not is_short_olc(short_code):
        raise ValueError(f"Invalid short OLC: {short_code}")
    ref_lat = _clip_latitude(ref_lat)
    ref_lon = _normalize_longitude(ref_lon)
    upper_short = short_code.upper()
    padding_len = _OLC_SEPARATOR_POSITION - upper_short.index(_OLC_SEPARATOR)
    resolution = float(_OLC_ENCODING_BASE ** (2 - padding_len / 2))
    half_res = resolution / 2.0

    ref_full = encode_olc(ref_lat, ref_lon, _OLC_PAIR_CODE_LENGTH)
    area = decode_olc(ref_full[:padding_len] + upper_short)
    lat_c = area.latitude_center
    lon_c = area.longitude_center

    if ref_lat + half_res < lat_c and lat_c - resolution >= -_OLC_LATITUDE_MAX:
        lat_c -= resolution
    elif ref_lat - half_res > lat_c and lat_c + resolution <= _OLC_LATITUDE_MAX:
        lat_c += resolution
    if ref_lon + half_res < lon_c:
        lon_c -= resolution
    elif ref_lon - half_res > lon_c:
        lon_c += resolution

    return encode_olc(lat_c, lon_c, area.code_length)


# ---------------------------------------------------------------------------
# 3. India Post DIGIPIN Codec (Levels 1..10)
# ---------------------------------------------------------------------------

DIGIPIN_MIN_LAT = 2.5
DIGIPIN_MAX_LAT = 38.5
DIGIPIN_MIN_LON = 63.5
DIGIPIN_MAX_LON = 99.5

_DIGIPIN_GRID = (
    ("F", "C", "9", "8"),
    ("J", "3", "2", "7"),
    ("K", "4", "5", "6"),
    ("L", "M", "P", "T"),
)
_DIGIPIN_CELL_MAP = {
    ch: (r, c)
    for r, row in enumerate(_DIGIPIN_GRID)
    for c, ch in enumerate(row)
}


@dataclass(frozen=True)
class DigipinArea:
    code: str
    display_code: str
    level: int
    lat: float
    lon: float
    bbox: Tuple[float, float, float, float]


def normalize_digipin(raw: str) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    body = normalize_indic_digits(raw).strip().replace(".", "-")
    if not body:
        return None
    body = re.sub(r"^digipin\s*:\s*", "", body, flags=re.IGNORECASE).strip()
    if not body or body.startswith("-") or body.endswith("-") or "--" in body:
        return None
    if not re.match(r"^[23456789CFJKLMPT\s-]+$", body, re.IGNORECASE):
        return None
    compact = re.sub(r"[\s-]+", "", body).upper()
    if not (1 <= len(compact) <= 10):
        return None
    if any(ch not in _DIGIPIN_CELL_MAP for ch in compact):
        return None
    return compact


def format_digipin_display(raw: str) -> str:
    code = normalize_digipin(raw)
    if not code:
        raise ValueError(f"Invalid DIGIPIN: {raw}")
    if len(code) <= 3:
        return code
    if len(code) <= 7:
        return f"{code[:3]}-{code[3:]}"
    return f"{code[:3]}-{code[3:7]}-{code[7:]}"


def encode_digipin(lat: float, lon: float, level: int = 10) -> Optional[str]:
    if not (
        math.isfinite(lat)
        and math.isfinite(lon)
        and DIGIPIN_MIN_LAT <= lat <= DIGIPIN_MAX_LAT
        and DIGIPIN_MIN_LON <= lon <= DIGIPIN_MAX_LON
    ):
        return None
    min_lat, max_lat = DIGIPIN_MIN_LAT, DIGIPIN_MAX_LAT
    min_lon, max_lon = DIGIPIN_MIN_LON, DIGIPIN_MAX_LON
    chars: List[str] = []
    for _ in range(level):
        lat_div = (max_lat - min_lat) / 4.0
        lon_div = (max_lon - min_lon) / 4.0
        row = 3
        next_max_lat = max_lat
        next_min_lat = max_lat - lat_div
        for r in range(4):
            if next_min_lat <= lat <= next_max_lat:
                row = r
                break
            next_max_lat = next_min_lat
            next_min_lat = next_max_lat - lat_div
        col = 3
        next_min_lon = min_lon
        next_max_lon = min_lon + lon_div
        for c in range(4):
            if next_min_lon <= lon <= next_max_lon:
                col = c
                break
            next_min_lon = next_max_lon
            next_max_lon = next_min_lon + lon_div
        chars.append(_DIGIPIN_GRID[row][col])
        min_lat, max_lat = next_min_lat, next_max_lat
        min_lon, max_lon = next_min_lon, next_max_lon
    return "".join(chars)


def decode_digipin(raw: str) -> DigipinArea:
    code = normalize_digipin(raw)
    if not code:
        raise ValueError(f"Invalid DIGIPIN: {raw}")
    min_lat, max_lat = DIGIPIN_MIN_LAT, DIGIPIN_MAX_LAT
    min_lon, max_lon = DIGIPIN_MIN_LON, DIGIPIN_MAX_LON
    for ch in code:
        row, col = _DIGIPIN_CELL_MAP[ch]
        lat_div = (max_lat - min_lat) / 4.0
        lon_div = (max_lon - min_lon) / 4.0
        new_max_lat = max_lat - row * lat_div
        min_lat = new_max_lat - lat_div
        max_lat = new_max_lat
        new_min_lon = min_lon + col * lon_div
        max_lon = new_min_lon + lon_div
        min_lon = new_min_lon
    return DigipinArea(
        code=code,
        display_code=format_digipin_display(code),
        level=len(code),
        lat=(min_lat + max_lat) / 2.0,
        lon=(min_lon + max_lon) / 2.0,
        bbox=(min_lon, min_lat, max_lon, max_lat),
    )


# ---------------------------------------------------------------------------
# 4. Coordinates (Curly-Quote DMS Safe, Non-Destructive Global Pairs)
# ---------------------------------------------------------------------------

_DMS_PART_RE = re.compile(
    r"^([+-]?\d+(?:\.\d+)?)\s*°"
    r"(?:\s*(\d+(?:\.\d+)?)\s*['′’])?"
    r"(?:\s*(\d+(?:\.\d+)?)\s*(?:\"|″|”|''))?"
    r"\s*([NSEW])?$",
    re.IGNORECASE,
)
_DMS_TOKEN_RE = re.compile(r"[+-]?\d+(?:\.\d+)?\s*°[^NSEW°]*[NSEW]?", re.IGNORECASE)
_DD_RE = re.compile(
    r"^([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*([NS])?"
    r"\s*(?:,|;|\s+)\s*"
    r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*([EW])?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedCoordinate:
    lat: float
    lon: float
    alternate_india_swap: Optional[Tuple[float, float]] = None


def parse_coordinate(raw: str) -> Optional[ParsedCoordinate]:
    if not isinstance(raw, str):
        return None
    clean = normalize_indic_digits(raw).strip()
    if not clean:
        return None

    if "°" in clean:
        parts = (
            [p.strip() for p in clean.split(",")]
            if "," in clean
            else [m.group(0).strip() for m in _DMS_TOKEN_RE.finditer(clean)]
        )
        if len(parts) == 2:
            vals = []
            for p in parts:
                m = _DMS_PART_RE.match(p)
                if not m:
                    break
                deg = float(m.group(1))
                mins = float(m.group(2)) if m.group(2) is not None else 0.0
                secs = float(m.group(3)) if m.group(3) is not None else 0.0
                if not (0.0 <= mins < 60.0 and 0.0 <= secs < 60.0):
                    break
                val = (-1.0 if deg < 0 else 1.0) * (abs(deg) + mins / 60.0 + secs / 3600.0)
                hemi = m.group(4).upper() if m.group(4) else None
                if hemi in ("S", "W"):
                    val = -abs(val)
                vals.append((val, hemi))
            if len(vals) == 2:
                lat, ha = vals[0]
                lon, hb = vals[1]
                if ha in ("E", "W") and hb in ("N", "S"):
                    lat, lon = lon, lat
                if abs(lat) <= 90.0 and abs(lon) <= 180.0:
                    return ParsedCoordinate(lat=lat, lon=lon)

    m = _DD_RE.match(clean)
    if m:
        has_delim_or_dec = bool(re.search(r"[,;.]|[NSEW+-]", clean, re.IGNORECASE))
        lat = float(m.group(1))
        lon = float(m.group(3))
        ha = m.group(2).upper() if m.group(2) else None
        hb = m.group(4).upper() if m.group(4) else None
        if ha == "S":
            lat = -abs(lat)
        if hb == "W":
            lon = -abs(lon)
        if abs(lat) > 90.0 or abs(lon) > 180.0:
            return None
        if not has_delim_or_dec and re.match(r"^0\d+$", m.group(3)):
            return None
        unlabeled = ha is None and hb is None
        alt_swap = None
        if (
            unlabeled
            and DIGIPIN_MIN_LON <= lat <= DIGIPIN_MAX_LON
            and DIGIPIN_MIN_LAT <= lon <= DIGIPIN_MAX_LAT
        ):
            alt_swap = (lon, lat)
        return ParsedCoordinate(lat=lat, lon=lon, alternate_india_swap=alt_swap)
    return None


# ---------------------------------------------------------------------------
# 5. CoRE Stack CS-* Handles & Unified Offline Location Code Resolver
# ---------------------------------------------------------------------------

CORESTACK_ENTITY_TYPES = (
    "STATE",
    "DIST",
    "TEH",
    "GP",
    "BASIN",
    "SUBBASIN",
    "MWS",
    "VIL",
    "WB",
    "ZOI",
    "PLAN",
    "PT",
)

_CS_HANDLE_RE = re.compile(
    r"^CS-(" + "|".join(CORESTACK_ENTITY_TYPES) + r")(?::([^@\s]+))?@([^\s]+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ResolvedLocationCode:
    kind: Literal["olc", "olc-short", "digipin", "coords", "cs-handle"]
    code: str
    label: str
    lat: float
    lon: float
    bbox: Tuple[float, float, float, float]
    olc: str
    digipin: Optional[str]
    cs_handle: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    alternate_india_swap: Optional[Tuple[float, float]] = None


def utm_epsg_for_latlon(lat: float, lon: float) -> int:
    zone = min(60, max(1, int((lon + 180.0) // 6.0) + 1))
    return (32600 if lat >= 0 else 32700) + zone


def build_corestack_handle(
    entity_type: str,
    lat: float,
    lon: float,
    entity_id: Optional[Any] = None,
) -> Dict[str, Optional[str]]:
    etype = entity_type.upper() if entity_type.upper() in CORESTACK_ENTITY_TYPES else "PT"
    olc = encode_olc(lat, lon, 10)
    raw_digi = encode_digipin(lat, lon, 10)
    digi = format_digipin_display(raw_digi) if raw_digi else None
    eid_str = str(entity_id).strip() if entity_id is not None and str(entity_id).strip() else ""
    handle = f"CS-{etype}:{eid_str}@{olc}" if eid_str else f"CS-{etype}@{olc}"
    return {"olc": olc, "digipin": digi, "cs_handle": handle}


def resolve_location_code(
    raw: str,
    ref_lon_lat: Optional[Tuple[float, float]] = None,
) -> Optional[ResolvedLocationCode]:
    """Resolve CS-* handles, full/short OLC (Plus Codes), DIGIPIN (L1..L10), or DD/DMS coords offline."""
    if not isinstance(raw, str):
        return None
    text = normalize_indic_digits(raw).strip()
    if not text:
        return None

    # 1. CoRE Stack CS-* handle (e.g. CS-MWS:12_312558@7MP964CX+WJ)
    m = _CS_HANDLE_RE.match(text)
    if m:
        etype = m.group(1).upper()
        eid = m.group(2)
        loc_part = m.group(3)
        if is_full_olc(loc_part):
            area = decode_olc(loc_part)
            built = build_corestack_handle(etype, area.latitude_center, area.longitude_center, eid)
            return ResolvedLocationCode(
                kind="cs-handle",
                code=built["cs_handle"] or text,
                label=f"{etype} {eid}" if eid else etype,
                lat=area.latitude_center,
                lon=area.longitude_center,
                bbox=area.bbox,
                olc=area.code,
                digipin=built["digipin"],
                cs_handle=built["cs_handle"] or text,
                entity_type=etype,
                entity_id=eid,
            )
        if normalize_digipin(loc_part):
            area = decode_digipin(loc_part)
            built = build_corestack_handle(etype, area.lat, area.lon, eid)
            return ResolvedLocationCode(
                kind="cs-handle",
                code=built["cs_handle"] or text,
                label=f"{etype} {eid}" if eid else etype,
                lat=area.lat,
                lon=area.lon,
                bbox=area.bbox,
                olc=built["olc"] or "",
                digipin=area.display_code,
                cs_handle=built["cs_handle"] or text,
                entity_type=etype,
                entity_id=eid,
            )

    # 2. Full OLC / Plus Code
    if is_full_olc(text):
        area = decode_olc(text)
        built = build_corestack_handle("PT", area.latitude_center, area.longitude_center)
        return ResolvedLocationCode(
            kind="olc",
            code=area.code,
            label=f"Plus Code {area.code}",
            lat=area.latitude_center,
            lon=area.longitude_center,
            bbox=area.bbox,
            olc=area.code,
            digipin=built["digipin"],
            cs_handle=built["cs_handle"] or "",
        )

    # 3. Short OLC + optional viewport reference (default India center 78.96, 20.59)
    if is_short_olc(text):
        ref_lon, ref_lat = ref_lon_lat if ref_lon_lat is not None else (78.9629, 20.5937)
        recovered = recover_nearest_olc(text, ref_lat, ref_lon)
        area = decode_olc(recovered)
        built = build_corestack_handle("PT", area.latitude_center, area.longitude_center)
        return ResolvedLocationCode(
            kind="olc-short",
            code=area.code,
            label=f"Plus Code {area.code} (from {text.upper()})",
            lat=area.latitude_center,
            lon=area.longitude_center,
            bbox=area.bbox,
            olc=area.code,
            digipin=built["digipin"],
            cs_handle=built["cs_handle"] or "",
        )

    # 4. Coordinates checked BEFORE unprefixed numeric DIGIPINs (so '28 77' stays lat=28, lon=77)
    has_explicit_digipin = bool(re.match(r"^digipin\s*:", text, re.IGNORECASE))
    if not has_explicit_digipin:
        coord = parse_coordinate(text)
        if coord is not None:
            built = build_corestack_handle("PT", coord.lat, coord.lon)
            pad = 0.002
            return ResolvedLocationCode(
                kind="coords",
                code=f"{coord.lat:.6f}, {coord.lon:.6f}",
                label=f"Coordinates {coord.lat:.5f}, {coord.lon:.5f}",
                lat=coord.lat,
                lon=coord.lon,
                bbox=(coord.lon - pad, coord.lat - pad, coord.lon + pad, coord.lat + pad),
                olc=built["olc"] or "",
                digipin=built["digipin"],
                cs_handle=built["cs_handle"] or "",
                alternate_india_swap=coord.alternate_india_swap,
            )

    # 5. DIGIPIN (L1..L10)
    norm_digi = normalize_digipin(text)
    if norm_digi is not None:
        area = decode_digipin(norm_digi)
        built = build_corestack_handle("PT", area.lat, area.lon)
        return ResolvedLocationCode(
            kind="digipin",
            code=area.display_code,
            label=f"DIGIPIN {area.display_code} (L{area.level})",
            lat=area.lat,
            lon=area.lon,
            bbox=area.bbox,
            olc=built["olc"] or "",
            digipin=area.display_code,
            cs_handle=built["cs_handle"] or "",
        )

    return None


def _geometry_representative_lonlat(geometry: Optional[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
    if not geometry or not isinstance(geometry, dict):
        return None
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if not coords:
        return None
    if gtype == "Point" and len(coords) >= 2:
        return (float(coords[0]), float(coords[1]))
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
    if not lons:
        return None
    return ((min(lons) + max(lons)) / 2.0, (min(lats) + max(lats)) / 2.0)


def infer_entity_type(layer_name: str, props: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    lname = (layer_name or "").lower()
    for key in ("uid", "mws_id", "MWS_UID"):
        if props.get(key) not in (None, ""):
            return ("MWS", str(props[key]))
    if "waterbod" in lname or "swb" in lname:
        for key in ("wb_id", "swb_id", "id", "ID"):
            if props.get(key) not in (None, ""):
                return ("WB", str(props[key]))
        return ("WB", None)
    if "village" in lname or "admin" in lname or "antyodaya" in lname:
        for key in ("vill_ID", "vill_id", "shrid2", "lgd_code", "id"):
            if props.get(key) not in (None, ""):
                return ("VIL", str(props[key]))
        return ("VIL", None)
    return ("PT", str(props.get("id")) if props.get("id") not in (None, "") else None)


def enrich_feature_collection_with_codes(
    layer_name: str,
    features: Sequence[Dict[str, Any]],
) -> Tuple[Dict[str, Any], int]:
    """Attach olc, digipin, and cs_handle properties to GeoJSON features."""
    enriched: List[Dict[str, Any]] = []
    count = 0
    for feat in features:
        props = dict(feat.get("properties") or {})
        pt = _geometry_representative_lonlat(feat.get("geometry"))
        if pt is not None:
            lon, lat = pt
            etype, eid = infer_entity_type(layer_name, props)
            built = build_corestack_handle(etype, lat, lon, eid)
            props["olc"] = built["olc"]
            props["digipin"] = built["digipin"]
            props["cs_handle"] = built["cs_handle"]
            count += 1
        enriched.append(
            {
                "type": "Feature",
                "id": feat.get("id"),
                "properties": props,
                "geometry": feat.get("geometry"),
            }
        )
    return ({"type": "FeatureCollection", "features": enriched}, count)
