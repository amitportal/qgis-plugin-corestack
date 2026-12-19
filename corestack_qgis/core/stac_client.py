"""Zero-dependency STAC-direct HTTP client, readable cache manifest, session download ledger, & live hybrid discovery.

Pure Python standard library with 3-tier failover:
  1. Dynamic STAC FastAPI (`https://api.stac.core-stack.org/`) for instant live block/layer discovery
  2. CloudFront Static STAC (`https://catalog.stac.core-stack.org/catalog.json`)
  3. S3 Mirror STAC (`https://spatio-temporal-asset-catalog.s3.ap-south-1.amazonaws.com/...`)

Handles real-world CoRE Stack catalog quirks:
  - Lenient JSON parsing (raw_decode fallback for trailing bytes)
  - Relative href resolution strictly against fetched HTTP URL (ignoring EC2 rel='self' paths)
  - EPSG:EPSG:4326 normalization & bogus collection bbox rejection
  - Human-readable cache filenames with backwards-compatible legacy SHA-256 cache hits
  - Thread-safe session activity log & persistent cache_manifest.json for full download transparency
"""

from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import http.client
import json
import logging
import math
import os
import re
import ssl
import tempfile
import threading
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .codes import build_corestack_handle

_LOG = logging.getLogger(__name__)

DEFAULT_STAC_API_URL = "https://api.stac.core-stack.org"
DEFAULT_STAC_ROOT_URL = "https://catalog.stac.core-stack.org/catalog.json"
MIRROR_STAC_ROOT_URL = (
    "https://spatio-temporal-asset-catalog.s3.ap-south-1.amazonaws.com/"
    "CorestackCatalogs_merged_collection/catalog.json"
)
USER_AGENT = "CoREStack-QGIS-Plugin/0.4.2 (+https://core-stack.org)"

_YEAR_SUFFIX_RE = re.compile(r"^(?P<base>.+?)_(?P<year>(?:19|20)\d{2})(?:_(?P<year2>(?:19|20)\d{2}))?$")
_DUP_EPSG_RE = re.compile(r"^(?:EPSG:)+(\d+)$", re.IGNORECASE)
_FIXED_YEAR_VECTOR_STEMS = {
    "antyodaya_2020_vector",
    "ccd_vector_2017_2023",
    "ch_vector_2017_2023",
    "tree_cover_change_vector_2017_2023",
}


def default_cache_dir() -> Path:
    base = os.environ.get("CORESTACK_QGIS_CACHE_DIR")
    if base:
        return Path(base)
    return Path.home() / ".cache" / "qgis_corestack"


def parse_json_lenient(text: str) -> Dict[str, Any]:
    """Parse JSON tolerating trailing extra bytes (observed on some legacy S3 STAC collections)."""
    stripped = text.lstrip()
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        obj, _ = json.JSONDecoder().raw_decode(stripped)
    if not isinstance(obj, dict):
        raise ValueError("Expected STAC JSON object")
    return obj


def sanitize_proj_code(raw: Optional[str]) -> str:
    """Normalize malformed codes such as 'EPSG:EPSG:4326' -> 'EPSG:4326'."""
    if not raw:
        return "EPSG:4326"
    s = str(raw).strip()
    m = _DUP_EPSG_RE.match(s)
    if m:
        return f"EPSG:{m.group(1)}"
    if s.isdigit():
        return f"EPSG:{s}"
    return s


def validate_wgs84_bbox(
    bbox: Any,
    *,
    require_india_block: bool = False,
) -> Optional[Tuple[float, float, float, float]]:
    """Return clean (west, south, east, north) if valid WGS84, else None."""
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return None
    try:
        w, s, e, n = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    except (TypeError, ValueError):
        return None
    if not (-180.0 <= w < e <= 180.0 and -90.0 <= s < n <= 90.0):
        return None
    if w == 0.0 and s == 0.0:
        return None
    if require_india_block:
        if not (60.0 <= w < e <= 100.0 and 5.0 <= s < n <= 40.0):
            return None
        if (e - w) > 15.0 or (n - s) > 15.0:
            return None
    return (w, s, e, n)


def extract_collection_bbox(
    doc: Dict[str, Any],
    *,
    require_india_block: bool = False,
) -> Optional[Tuple[float, float, float, float]]:
    bboxes = ((doc.get("extent") or {}).get("spatial") or {}).get("bbox") or []
    for candidate in bboxes:
        valid = validate_wgs84_bbox(candidate, require_india_block=require_india_block)
        if valid is not None:
            return valid
    return None


def resolve_stac_href(fetched_url: str, link_href: str) -> str:
    """Always resolve relative STAC child/item hrefs against the actual fetched HTTP URL."""
    href = (link_href or "").strip()
    if href.startswith(("http://", "https://")):
        return href
    return urllib.parse.urljoin(fetched_url, href)


def normalize_qml_url(raw_url: str) -> str:
    """Normalize GitHub QML style URLs (including /refs/heads/main/ variants)."""
    url = (raw_url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return ""
    return url.replace(
        "raw.githubusercontent.com/core-stack-org/QGIS-Styles/refs/heads/main/",
        "raw.githubusercontent.com/core-stack-org/QGIS-Styles/main/",
    )


def strip_block_prefix(item_id: str, state: str = "", district: str = "", block: str = "") -> str:
    """Strip '<state>_<district>_<block>_' prefix from a tehsil_wise STAC Item ID."""
    clean_id = item_id
    if state and district and block:
        prefix = f"{state}_{district}_{block}_".lower()
        if clean_id.lower().startswith(prefix):
            return clean_id[len(prefix):]
    parts = [p for p in (state, district, block) if p]
    if len(parts) == 3:
        alt = "_".join(re.sub(r"[^a-zA-Z0-9_-]", "", p) for p in parts) + "_"
        if clean_id.lower().startswith(alt.lower()):
            return clean_id[len(alt):]
    return clean_id


def parse_layer_key_and_year(stem: str) -> Tuple[str, Optional[str]]:
    """Split a layer stem like 'land_use_land_cover_raster_2023' into ('land_use_land_cover_raster', '2023').

    Supports multi-year suffixes on both rasters and future yearly vector layers while keeping
    fixed composite names (e.g. 'antyodaya_2020_vector', 'ccd_vector_2017_2023') intact.
    """
    low = (stem or "").lower()
    if low in _FIXED_YEAR_VECTOR_STEMS or low.endswith("_vector"):
        return (stem, None)
    # Keep historical fixed dual-year vector stems intact
    if "_vector_" in low:
        m_vec = _YEAR_SUFFIX_RE.match(stem)
        if m_vec and m_vec.group("year2"):
            return (stem, None)
        if m_vec:
            return (m_vec.group("base"), m_vec.group("year"))
        return (stem, None)
    m = _YEAR_SUFFIX_RE.match(stem)
    if m:
        base = m.group("base")
        year = f"{m.group('year')}-{m.group('year2')}" if m.group("year2") else m.group("year")
        return (base, year)
    return (stem, None)


def infer_theme_and_display_name(
    layer_key: str,
    *,
    item_title: str = "",
    keywords: Optional[Sequence[str]] = None,
    metadata_registry: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, str]:
    """Infer (display_name, theme, layer_type) for both registered AND brand-new future STAC layers."""
    layers_meta = (metadata_registry or {}).get("layers") or {}
    meta = layers_meta.get(layer_key) or {}
    lk = (layer_key or "").lower()

    display_name = meta.get("display_name") or ""
    if not display_name and item_title:
        cleaned = re.sub(r"\s*\(?(?:19|20)\d{2}\)?\s*$", "", str(item_title)).strip()
        display_name = cleaned or str(item_title)
    if not display_name:
        display_name = (
            re.sub(r"_(?:raster|vector)$", "", layer_key, flags=re.IGNORECASE)
            .replace("_", " ")
            .strip()
            .title()
            or layer_key
        )

    ltype = meta.get("layer_type") or ("raster" if "raster" in lk else "vector")
    theme = meta.get("theme") or ""
    if not theme:
        blob = " ".join([lk, display_name.lower(), " ".join(str(k).lower() for k in (keywords or ()))])
        if any(tok in blob for tok in ("clart", "water", "well", "aquifer", "groundwater", "soge", "drainage", "stream", "river", "canal", "mws_connectivity", "depression", "catchment", "recharge")):
            theme = "Hydrology"
        elif any(tok in blob for tok in ("lulc", "land_use", "crop", "farm", "agri", "kharif", "rabi", "ndvi")):
            theme = "Land Use & Cropping"
        elif any(tok in blob for tok in ("tree", "forest", "canopy", "restoration", "afforest", "deforest", "biomass", "carbon", "grassland", "fire")):
            theme = "Tree & Forest"
        elif any(tok in blob for tok in ("drought", "rain", "climate", "heat", "dryspell", "flood", "precip")):
            theme = "Climate & Drought"
        elif any(tok in blob for tok in ("soil", "terrain", "slope", "dem", "elev", "litholog", "geolog")):
            theme = "Terrain & Soil"
        elif any(tok in blob for tok in ("shrug", "antyodaya", "nrega", "village", "admin", "census", "pop", "wealth", "livestock", "facilit", "poverty", "csr", "conflict", "credit")):
            theme = "Socio-Economic & Welfare"
        else:
            theme = "Emerging CoRE Stack Layers"
    return (display_name, theme, ltype)


def with_query_params(url: str, **updates: str) -> str:
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query.update({k: str(v) for k, v in updates.items() if v is not None})
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def quantize_bbox(bbox: Sequence[float], step: float = 0.02) -> Tuple[float, float, float, float]:
    """Quantize (w, s, e, n) outward onto a coarse grid so slight map pans hit the disk cache."""
    w = math.floor(float(bbox[0]) / step) * step
    s = math.floor(float(bbox[1]) / step) * step
    e = math.ceil(float(bbox[2]) / step) * step
    n = math.ceil(float(bbox[3]) / step) * step
    return (round(w, 4), round(s, 4), round(e, 4), round(n, 4))


def derive_wms_url_from_wcs_or_wfs(data_href: str) -> Optional[Tuple[str, str]]:
    """Derive (wms_base_url, geoserver_layer_name) from a GeoServer WCS/WFS asset URL."""
    parts = urllib.parse.urlsplit(data_href)
    if "/geoserver/" not in parts.path:
        return None
    query = dict(urllib.parse.parse_qsl(parts.query))
    layer_name = query.get("CoverageId") or query.get("coverage") or query.get("typeName") or ""
    if not layer_name:
        return None
    wms_path = re.sub(r"/(?:wcs|wfs|ows)$", "/wms", parts.path, flags=re.IGNORECASE)
    wms_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, wms_path, "", ""))
    return (wms_url, layer_name)


def _safe_cache_slug(raw: str, max_len: int = 56) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").strip()).strip("_")
    return s[:max_len] if s else ""


@dataclass
class StacItemRef:
    item_id: str
    layer_key: str
    year: Optional[str]
    href: str
    title: str = ""
    layer_type: str = ""  # 'raster' | 'vector'
    theme: str = "General"


@dataclass
class StacLayerSeries:
    layer_key: str
    display_name: str
    theme: str
    layer_type: str
    items_by_year: Dict[str, StacItemRef] = field(default_factory=dict)  # 'default' or '2024'

    def sorted_years(self) -> List[str]:
        years = [y for y in self.items_by_year.keys() if y != "default"]
        return sorted(years, reverse=True)

    def latest_item(self) -> StacItemRef:
        years = self.sorted_years()
        if years:
            return self.items_by_year[years[0]]
        return next(iter(self.items_by_year.values()))


@dataclass
class ParsedStacItem:
    item_id: str
    item_url: str
    title: str
    description: str
    bbox: Optional[Tuple[float, float, float, float]]
    proj_code: str
    gsd: Optional[float]
    start_datetime: str
    end_datetime: str
    keywords: List[str]
    data_href: str
    data_media_type: str
    style_href: str
    thumbnail_href: str
    gee_asset_href: str
    drive_link_href: str
    table_columns: List[Dict[str, Any]]
    classification_classes: List[Dict[str, Any]]
    raw: Dict[str, Any]

    @property
    def is_raster(self) -> bool:
        mt = self.data_media_type.lower()
        return (
            "tiff" in mt
            or "wcs" in self.data_href.lower()
            or bool(self.classification_classes)
            or self.item_id.lower().endswith("_raster")
            or "_raster_" in self.item_id.lower()
        )

    @property
    def is_direct_loadable(self) -> bool:
        return bool(self.data_href)


def sanitize_stac_url(url: str) -> str:
    """Fix CoRE Stack STAC URL quirks (e.g. stray space in '/geoserver/river /ows?...typeName=river :...')."""
    raw = (url or "").strip()
    if not raw:
        return ""
    cleaned = re.sub(r"\s+([/:])", r"\1", raw)
    return cleaned.replace(" ", "%20")


def parse_stac_item_doc(doc: Dict[str, Any], item_url: str) -> ParsedStacItem:
    props = doc.get("properties") or {}
    assets = doc.get("assets") or {}
    data_asset = assets.get("data") or {}
    style_asset = assets.get("style") or {}
    thumb_asset = assets.get("thumbnail") or {}
    gee_asset = assets.get("gee_asset") or {}
    drive_asset = assets.get("drive-link") or assets.get("drive_link") or {}

    classes = (
        data_asset.get("classification:classes")
        or gee_asset.get("classification:classes")
        or props.get("classification:classes")
        or []
    )
    table_cols = props.get("table:columns") or data_asset.get("table:columns") or []
    kws = props.get("keywords") or []
    if isinstance(kws, str):
        kws = [k.strip() for k in kws.split(",") if k.strip()]

    return ParsedStacItem(
        item_id=str(doc.get("id") or ""),
        item_url=item_url,
        title=str(props.get("title") or doc.get("id") or ""),
        description=str(props.get("description") or ""),
        bbox=validate_wgs84_bbox(doc.get("bbox")),
        proj_code=sanitize_proj_code(
            props.get("proj:code") or (f"EPSG:{props['proj:epsg']}" if props.get("proj:epsg") else None)
        ),
        gsd=float(props["gsd"]) if props.get("gsd") not in (None, "") else None,
        start_datetime=str(props.get("start_datetime") or ""),
        end_datetime=str(props.get("end_datetime") or ""),
        keywords=[str(k) for k in kws],
        data_href=sanitize_stac_url(str(data_asset.get("href") or "")),
        data_media_type=str(data_asset.get("type") or ""),
        style_href=normalize_qml_url(str(style_asset.get("href") or "")),
        thumbnail_href=str(thumb_asset.get("href") or ""),
        gee_asset_href=str(gee_asset.get("href") or ""),
        drive_link_href=str(drive_asset.get("href") or ""),
        table_columns=list(table_cols) if isinstance(table_cols, list) else [],
        classification_classes=list(classes) if isinstance(classes, list) else [],
        raw=doc,
    )


class CoreStackStacClient:
    """Thread-safe STAC client with readable cache manifest, download ledger, and live STAC API sync."""

    def __init__(
        self,
        primary_root_url: str = DEFAULT_STAC_ROOT_URL,
        mirror_root_url: str = MIRROR_STAC_ROOT_URL,
        api_root_url: str = DEFAULT_STAC_API_URL,
        cache_dir: Optional[Path] = None,
        timeout: int = 30,
        http_get_bytes: Optional[Callable[[str, int], bytes]] = None,
    ):
        self.primary_root_url = (primary_root_url or DEFAULT_STAC_ROOT_URL).strip()
        self.mirror_root_url = (mirror_root_url or MIRROR_STAC_ROOT_URL).strip()
        self.api_root_url = (api_root_url or DEFAULT_STAC_API_URL).strip().rstrip("/")
        self.cache_dir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
        self.timeout = int(timeout)
        self._http_get_bytes = http_get_bytes
        self._active_root_url = self.primary_root_url
        self._log_lock = threading.Lock()
        self.activity_log: List[Dict[str, Any]] = []
        self._inline_items_cache: Dict[str, ParsedStacItem] = {}

    # ------------------------------------------------------------------
    # Activity Ledger & Persistent Cache Manifest
    # ------------------------------------------------------------------

    @property
    def manifest_path(self) -> Path:
        return self.cache_dir / "cache_manifest.json"

    def load_cache_manifest(self) -> Dict[str, Dict[str, Any]]:
        if not self.manifest_path.is_file():
            return {}
        try:
            doc = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return doc if isinstance(doc, dict) else {}
        except Exception:
            return {}

    def _update_cache_manifest(
        self,
        cache_path: Path,
        *,
        label: str,
        layer_key: str,
        scope: str,
        url: str,
        size_bytes: int,
    ) -> None:
        with self._log_lock:
            manifest = self.load_cache_manifest()
            rel = str(cache_path.relative_to(self.cache_dir).as_posix()) if cache_path.is_relative_to(self.cache_dir) else str(cache_path)
            manifest[rel] = {
                "label": label,
                "layer_key": layer_key,
                "scope": scope,
                "url": url,
                "size_bytes": int(size_bytes),
                "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self.manifest_path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except OSError:
                pass

    def record_activity(
        self,
        *,
        action: str,
        label: str,
        layer_key: str = "",
        scope: str = "",
        size_bytes: int = 0,
        path: str = "",
        url: str = "",
    ) -> None:
        """Record a layer reuse / disk-cache hit / network download event for full user transparency."""
        entry = {
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "action": action,  # 'reused_map' | 'disk_cache' | 'downloaded'
            "label": label,
            "layer_key": layer_key,
            "scope": scope,
            "size_bytes": int(size_bytes),
            "path": str(path),
            "url": url,
        }
        with self._log_lock:
            self.activity_log.append(entry)
            if len(self.activity_log) > 250:
                self.activity_log = self.activity_log[-250:]

    def get_activity_log(self) -> List[Dict[str, Any]]:
        with self._log_lock:
            return list(self.activity_log)

    # ------------------------------------------------------------------
    # HTTP & Cache Helpers (Readable Paths + Legacy Hash Compatibility)
    # ------------------------------------------------------------------

    def _default_get_bytes(self, url: str, timeout: int) -> bytes:
        current_url = sanitize_stac_url(url)
        ctx = ssl.create_default_context()
        for _ in range(6):
            parsed = urllib.parse.urlsplit(current_url)
            scheme = parsed.scheme.lower()
            if scheme not in ("https", "http") or not parsed.hostname:
                raise ValueError(f"Unsupported or unsafe URL scheme for STAC fetch: {parsed.scheme!r}")
            target = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
            if scheme == "https":
                conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                    parsed.hostname,
                    parsed.port or 443,
                    timeout=timeout,
                    context=ctx,
                )
            else:
                conn = http.client.HTTPConnection(
                    parsed.hostname,
                    parsed.port or 80,
                    timeout=timeout,
                )
            try:
                conn.request("GET", target, headers={"User-Agent": USER_AGENT})
                resp = conn.getresponse()
                body = resp.read()
                status = resp.status
                reason = resp.reason
                headers = resp.headers
                location = resp.getheader("Location")
            finally:
                conn.close()
            if status in (301, 302, 303, 307, 308) and location:
                current_url = urllib.parse.urljoin(current_url, location)
                continue
            if status >= 400:
                raise urllib.error.HTTPError(current_url, status, reason, headers, None)
            return body
        raise urllib.error.URLError(f"Too many HTTP redirects while fetching {url}")

    def _candidate_cache_paths(
        self,
        url: str,
        *,
        cache_subdir: str,
        suffix: str,
        slug: str = "",
    ) -> Tuple[Path, Path]:
        """Return (preferred_path, legacy_hash_path) so old hash caches are reused seamlessly."""
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        subdir = self.cache_dir / cache_subdir
        legacy = subdir / f"{digest[:24]}{suffix}"
        safe_slug = _safe_cache_slug(slug)
        preferred = subdir / f"{safe_slug}__{digest[:12]}{suffix}" if safe_slug else legacy
        return preferred, legacy

    def _find_cached_file(
        self,
        url: str,
        *,
        cache_subdir: str,
        suffix: str,
        slug: str = "",
    ) -> Optional[Path]:
        preferred, legacy = self._candidate_cache_paths(
            url, cache_subdir=cache_subdir, suffix=suffix, slug=slug
        )
        for cand in (preferred, legacy):
            if cand.is_file() and cand.stat().st_size > 0:
                return cand
        return None

    def fetch_bytes(
        self,
        url: str,
        *,
        use_cache: bool = True,
        cache_subdir: str = "http",
        suffix: str = ".bin",
        slug: str = "",
        max_bytes: int = 120 * 1024 * 1024,
        return_cache_hit: bool = False,
    ):
        cache_path: Optional[Path] = None
        if use_cache:
            existing = self._find_cached_file(url, cache_subdir=cache_subdir, suffix=suffix, slug=slug)
            if existing is not None:
                data = existing.read_bytes()
                return (data, existing, True) if return_cache_hit else (data, existing)
            preferred, _ = self._candidate_cache_paths(url, cache_subdir=cache_subdir, suffix=suffix, slug=slug)
            preferred.parent.mkdir(parents=True, exist_ok=True)
            cache_path = preferred

        fetcher = self._http_get_bytes or self._default_get_bytes
        data = fetcher(url, self.timeout)
        if len(data) > max_bytes:
            raise ValueError(f"Asset exceeds {max_bytes} byte safety limit: {url}")
        if cache_path is not None:
            fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=suffix, dir=str(cache_path.parent))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.replace(tmp_name, cache_path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        return (data, cache_path, False) if return_cache_hit else (data, cache_path)

    def fetch_json(self, url: str, *, use_cache: bool = True) -> Dict[str, Any]:
        raw, _ = self.fetch_bytes(url, use_cache=use_cache, cache_subdir="stac_json", suffix=".json")
        return parse_json_lenient(raw.decode("utf-8", errors="replace"))

    def fetch_root_catalog(self, *, use_cache: bool = True) -> Tuple[str, Dict[str, Any]]:
        """Fetch root STAC catalog with automatic failover to the S3 mirror."""
        urls = [self.primary_root_url]
        if self.mirror_root_url and self.mirror_root_url not in urls:
            urls.append(self.mirror_root_url)
        last_exc: Optional[Exception] = None
        for url in urls:
            try:
                doc = self.fetch_json(url, use_cache=use_cache)
                self._active_root_url = url
                return url, doc
            except Exception as exc:
                last_exc = exc
        raise RuntimeError(f"All STAC root URLs failed ({urls}): {last_exc}") from last_exc

    def fetch_json_with_failover(self, url: str, *, use_cache: bool = True) -> Tuple[str, Dict[str, Any]]:
        """Fetch a STAC catalog/collection/item URL, failing over to mirror base if primary fails."""
        try:
            return url, self.fetch_json(url, use_cache=use_cache)
        except Exception as primary_exc:
            primary_base = self.primary_root_url.rsplit("/", 1)[0]
            mirror_base = self.mirror_root_url.rsplit("/", 1)[0]
            if primary_base != mirror_base and url.startswith(primary_base):
                alt_url = mirror_base + url[len(primary_base):]
                return alt_url, self.fetch_json(alt_url, use_cache=use_cache)
            raise primary_exc

    # ------------------------------------------------------------------
    # Cache Inspection Helpers (for UI '[Cached]' badges & pre-flight)
    # ------------------------------------------------------------------

    def is_item_data_cached(
        self,
        item: ParsedStacItem,
        *,
        bbox: Optional[Sequence[float]] = None,
    ) -> Optional[Path]:
        if not item.data_href:
            return None
        if item.is_raster:
            return self._find_cached_file(
                item.data_href, cache_subdir="rasters", suffix=".tif", slug=item.item_id
            )
        suffix = ".gpkg" if "geopackage" in item.data_media_type.lower() or item.data_href.lower().endswith(".gpkg") else ".geojson"
        # Full-block cached file always satisfies any bbox-clipped request too!
        full_hit = self._find_cached_file(item.data_href, cache_subdir="vectors", suffix=suffix, slug=item.item_id)
        if full_hit is not None:
            return full_hit
        if bbox is not None and len(bbox) == 4 and "service=wfs" in item.data_href.lower():
            qb = quantize_bbox(bbox)
            bbox_str = f"{qb[0]},{qb[1]},{qb[2]},{qb[3]},EPSG:4326"
            qurl = with_query_params(item.data_href, bbox=bbox_str, srsName="EPSG:4326")
            return self._find_cached_file(qurl, cache_subdir="vectors", suffix=suffix, slug=item.item_id)
        return None

    def cached_info_for_ref(self, ref: StacItemRef) -> Tuple[bool, int]:
        """Check locally (0 network I/O) whether a StacItemRef's data asset is already cached on disk."""
        item = self._inline_items_cache.get(ref.href)
        if item is None:
            jpath = self._find_cached_file(ref.href, cache_subdir="stac_json", suffix=".json")
            if jpath is None:
                return (False, 0)
            try:
                doc = parse_json_lenient(jpath.read_text(encoding="utf-8", errors="replace"))
                item = parse_stac_item_doc(doc, ref.href)
            except Exception:
                return (False, 0)
        dpath = self.is_item_data_cached(item)
        if dpath is not None and dpath.is_file():
            return (True, dpath.stat().st_size)
        return (False, 0)

    def is_series_cached(self, series: StacLayerSeries, year_sel: str = "latest") -> Tuple[bool, int]:
        ref = series.items_by_year.get(year_sel) if year_sel not in ("latest", "all") else series.latest_item()
        ref = ref or series.latest_item()
        return self.cached_info_for_ref(ref)

    # ------------------------------------------------------------------
    # Live Collection & Item Fetching (Static + STAC FastAPI Union)
    # ------------------------------------------------------------------

    def fetch_block_collection(
        self,
        collection_url: str,
        *,
        state: str = "",
        district: str = "",
        block: str = "",
        api_collection_id: str = "",
        metadata_registry: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
        include_api_union: bool = False,
    ) -> Tuple[Dict[str, Any], List[StacLayerSeries]]:
        """Fetch a tehsil/block (or Pan-India) collection and group items into StacLayerSeries.

        Automatically unions newly published layers from CoRE Stack's live STAC FastAPI when
        requested or when a newly published block exists only on STAC FastAPI.
        """
        doc: Dict[str, Any] = {}
        series_map: Dict[str, StacLayerSeries] = {}

        def _add_ref(
            item_id: str,
            item_url: str,
            *,
            item_title: str = "",
            keywords: Optional[Sequence[str]] = None,
            parsed_item: Optional[ParsedStacItem] = None,
        ) -> None:
            stripped = strip_block_prefix(item_id, state=state, district=district, block=block)
            layer_key, year = parse_layer_key_and_year(stripped)
            display_name, theme, ltype = infer_theme_and_display_name(
                layer_key,
                item_title=item_title,
                keywords=keywords,
                metadata_registry=metadata_registry,
            )
            if parsed_item is not None:
                ltype = "raster" if parsed_item.is_raster else "vector"
                self._inline_items_cache[item_url] = parsed_item

            if layer_key not in series_map:
                series_map[layer_key] = StacLayerSeries(
                    layer_key=layer_key,
                    display_name=display_name,
                    theme=theme,
                    layer_type=ltype,
                )
            yr_key = year or "default"
            if yr_key not in series_map[layer_key].items_by_year:
                series_map[layer_key].items_by_year[yr_key] = StacItemRef(
                    item_id=item_id,
                    layer_key=layer_key,
                    year=year,
                    href=item_url,
                    title=f"{display_name} ({year})" if year else display_name,
                    layer_type=ltype,
                    theme=theme,
                )

        # 1. Static collection (primary CloudFront -> S3 mirror)
        static_err: Optional[Exception] = None
        if collection_url:
            try:
                resolved_url, doc = self.fetch_json_with_failover(collection_url, use_cache=use_cache)
                for link in doc.get("links") or []:
                    if link.get("rel") != "item":
                        continue
                    item_url = resolve_stac_href(resolved_url, link.get("href", ""))
                    stem = Path(urllib.parse.urlsplit(item_url).path).stem
                    _add_ref(stem, item_url)
            except Exception as exc:
                static_err = exc

        # 2. Live STAC FastAPI union (when static failed OR include_api_union=True for live refresh)
        api_cid = (api_collection_id or block or "").strip()
        if api_cid and self.api_root_url and (static_err is not None or include_api_union):
            api_items_url = f"{self.api_root_url}/collections/{urllib.parse.quote(api_cid)}/items?limit=250"
            try:
                api_doc = self.fetch_json(api_items_url, use_cache=use_cache)
                if not doc:
                    doc = api_doc
                for feat in api_doc.get("features") or []:
                    fid = str(feat.get("id") or "")
                    if not fid:
                        continue
                    self_href = next(
                        (
                            resolve_stac_href(api_items_url, lnk.get("href", ""))
                            for lnk in (feat.get("links") or [])
                            if lnk.get("rel") == "self" and lnk.get("href")
                        ),
                        f"{self.api_root_url}/collections/{urllib.parse.quote(api_cid)}/items/{urllib.parse.quote(fid)}",
                    )
                    parsed = parse_stac_item_doc(feat, self_href)
                    _add_ref(
                        fid,
                        self_href,
                        item_title=parsed.title,
                        keywords=parsed.keywords,
                        parsed_item=parsed,
                    )
            except Exception:
                if static_err is not None and not series_map:
                    raise static_err

        if static_err is not None and not series_map:
            raise static_err

        series_list = sorted(series_map.values(), key=lambda s: (s.theme.lower(), s.display_name.lower()))
        return doc, series_list

    def fetch_item(self, item_url: str, *, use_cache: bool = True) -> ParsedStacItem:
        if use_cache and item_url in self._inline_items_cache:
            return self._inline_items_cache[item_url]
        resolved_url, doc = self.fetch_json_with_failover(item_url, use_cache=use_cache)
        parsed = parse_stac_item_doc(doc, resolved_url)
        self._inline_items_cache[item_url] = parsed
        return parsed

    def download_item_data(
        self,
        item: ParsedStacItem,
        *,
        bbox: Optional[Sequence[float]] = None,
        use_cache: bool = True,
        layer_key: str = "",
        scope: str = "",
    ) -> Path:
        """Download a STAC item's vector or raster data asset to local cache and return file Path."""
        if not item.data_href:
            raise ValueError(f"STAC item '{item.item_id}' has no direct data asset href.")
        url = item.data_href
        label = item.title or item.item_id
        slug = item.item_id or layer_key

        if item.is_raster:
            raw, path, was_cached = self.fetch_bytes(
                url,
                use_cache=use_cache,
                cache_subdir="rasters",
                suffix=".tif",
                slug=slug,
                max_bytes=200 * 1024 * 1024,
                return_cache_hit=True,
            )
            if path is None:
                raise RuntimeError(f"Cache path missing after fetching raster {item.item_id}")
            self.record_activity(
                action="disk_cache" if was_cached else "downloaded",
                label=label,
                layer_key=layer_key,
                scope=scope,
                size_bytes=len(raw),
                path=str(path),
                url=url,
            )
            if not was_cached:
                self._update_cache_manifest(
                    path, label=label, layer_key=layer_key, scope=scope, url=url, size_bytes=len(raw)
                )
            return path

        # Vector asset (GeoJSON / GeoPackage)
        suffix = ".gpkg" if "geopackage" in item.data_media_type.lower() or url.lower().endswith(".gpkg") else ".geojson"
        if bbox is not None and len(bbox) == 4 and "service=wfs" in url.lower():
            # Reuse unclipped full-block file if already cached locally -> zero extra download!
            if use_cache:
                full_cached = self._find_cached_file(url, cache_subdir="vectors", suffix=suffix, slug=slug)
                if full_cached is not None:
                    self.record_activity(
                        action="disk_cache",
                        label=label,
                        layer_key=layer_key,
                        scope=scope,
                        size_bytes=full_cached.stat().st_size,
                        path=str(full_cached),
                        url=url,
                    )
                    return full_cached
            qb = quantize_bbox(bbox)
            bbox_str = f"{qb[0]},{qb[1]},{qb[2]},{qb[3]},EPSG:4326"
            url = with_query_params(url, bbox=bbox_str, srsName="EPSG:4326")

        raw, path, was_cached = self.fetch_bytes(
            url,
            use_cache=use_cache,
            cache_subdir="vectors",
            suffix=suffix,
            slug=slug,
            max_bytes=150 * 1024 * 1024,
            return_cache_hit=True,
        )
        if suffix == ".geojson":
            head = raw[:120].lstrip()
            if head.startswith(b"<"):
                if path is not None and path.is_file():
                    try:
                        path.unlink()
                    except OSError:
                        pass
                raise ValueError(f"Server returned XML exception instead of GeoJSON for {item.item_id}")
        if path is None:
            raise RuntimeError(f"Cache path missing after fetching vector {item.item_id}")
        self.record_activity(
            action="disk_cache" if was_cached else "downloaded",
            label=label,
            layer_key=layer_key,
            scope=scope,
            size_bytes=len(raw),
            path=str(path),
            url=url,
        )
        if not was_cached:
            self._update_cache_manifest(
                path, label=label, layer_key=layer_key, scope=scope, url=url, size_bytes=len(raw)
            )
        return path

    def download_item_qml(
        self,
        item: ParsedStacItem,
        fallback_style_url: str = "",
        *,
        use_cache: bool = True,
    ) -> Optional[Path]:
        style_url = item.style_href or normalize_qml_url(fallback_style_url)
        if not style_url:
            return None
        try:
            raw, path = self.fetch_bytes(
                style_url,
                use_cache=use_cache,
                cache_subdir="styles",
                suffix=".qml",
                max_bytes=5 * 1024 * 1024,
            )
            if b"<qgis" not in raw[:512].lower():
                return None
            return path
        except Exception:
            return None

    def download_thumbnail(self, item: ParsedStacItem, *, use_cache: bool = True) -> Optional[Path]:
        if not item.thumbnail_href:
            return None
        try:
            raw, path = self.fetch_bytes(
                item.thumbnail_href,
                use_cache=use_cache,
                cache_subdir="thumbnails",
                suffix=".png",
                max_bytes=10 * 1024 * 1024,
            )
            if not raw.startswith(b"\x89PNG"):
                return None
            return path
        except Exception:
            return None

    def clear_cache_detailed(self) -> Dict[str, int]:
        removed = 0
        freed = 0
        locked = 0
        if not self.cache_dir.exists():
            return {"removed_files": 0, "freed_bytes": 0, "locked_files": 0}
        manifest = self.load_cache_manifest()
        for p in list(self.cache_dir.rglob("*")):
            if not p.is_file() or p.name in ("stac_catalog_index.json", "cache_manifest.json"):
                continue
            sz = p.stat().st_size
            try:
                p.unlink()
                removed += 1
                freed += sz
                rel = str(p.relative_to(self.cache_dir).as_posix())
                manifest.pop(rel, None)
            except OSError:
                locked += 1
        try:
            self.manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        self._inline_items_cache.clear()
        return {"removed_files": removed, "freed_bytes": freed, "locked_files": locked}

    def clear_cache(self) -> int:
        return self.clear_cache_detailed()["removed_files"]

    def cache_size_bytes(self) -> int:
        if not self.cache_dir.exists():
            return 0
        return sum(p.stat().st_size for p in self.cache_dir.rglob("*") if p.is_file())

    # ------------------------------------------------------------------
    # Fast Live Hybrid Sync (STAC FastAPI + Pan-India Static Root, ~1.5s)
    # ------------------------------------------------------------------

    def sync_live_collections_fast(
        self,
        existing_index: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Fast (~1.5s) live discovery merging all STAC FastAPI collections + Pan-India catalog."""
        base_blocks = list((existing_index or {}).get("blocks") or [])
        by_key: Dict[Tuple[str, str, str], Dict[str, Any]] = {
            (b["state"].lower(), b["district"].lower(), b["block"].lower()): dict(b)
            for b in base_blocks
            if b.get("state") and b.get("district") and b.get("block")
        }
        pan_india_by_id: Dict[str, Dict[str, Any]] = {
            str(c.get("id")): dict(c)
            for c in ((existing_index or {}).get("pan_india_collections") or [])
            if c.get("id")
        }

        primary_base = self.primary_root_url.rsplit("/", 1)[0]
        added_blocks = 0

        # 1. Paginate live STAC FastAPI /collections (4 fast requests cover 750-1,000+ collections)
        if self.api_root_url:
            offset = 0
            limit = 250
            for _ in range(12):  # safety cap: up to 3,000 collections
                url = f"{self.api_root_url}/collections?limit={limit}&offset={offset}"
                try:
                    doc = self.fetch_json(url, use_cache=False)
                except Exception:
                    break
                cols = doc.get("collections") or []
                if not cols:
                    break
                for c in cols:
                    cid = str(c.get("id") or "").strip()
                    kws = [str(k).strip() for k in (c.get("keywords") or []) if str(k).strip()]
                    # Block collections carry [..., <block>, <district>, <state>] (len >= 6)
                    if len(kws) >= 6:
                        blk_slug = kws[-3].lower().replace(" ", "_")
                        dst_slug = kws[-2].lower().replace(" ", "_")
                        st_slug = kws[-1].lower().replace(" ", "_")
                        key = (st_slug, dst_slug, blk_slug)
                        bbox = extract_collection_bbox(c, require_india_block=True)
                        if key in by_key:
                            by_key[key]["api_collection_id"] = cid
                            if by_key[key].get("bbox") is None and bbox is not None:
                                by_key[key]["bbox"] = [round(x, 6) for x in bbox]
                        else:
                            lat = lon = olc = digi = cs_handle = None
                            if bbox is not None:
                                lon = round((bbox[0] + bbox[2]) / 2.0, 6)
                                lat = round((bbox[1] + bbox[3]) / 2.0, 6)
                                codes = build_corestack_handle("TEH", lat, lon, f"{st_slug}.{dst_slug}.{blk_slug}")
                                olc, digi, cs_handle = codes["olc"], codes["digipin"], codes["cs_handle"]
                            by_key[key] = {
                                "state": st_slug,
                                "district": dst_slug,
                                "block": blk_slug,
                                "collection_url": f"{primary_base}/tehsil_wise/{st_slug}/{dst_slug}/{blk_slug}/collection.json",
                                "api_collection_id": cid,
                                "bbox": [round(x, 6) for x in bbox] if bbox else None,
                                "lat": lat,
                                "lon": lon,
                                "olc": olc,
                                "digipin": digi,
                                "cs_handle": cs_handle,
                                "item_count": 0,
                                "layer_keys": [],
                            }
                            added_blocks += 1
                if len(cols) < limit:
                    break
                offset += limit

        # 2. Check root catalog for any newly published PanIndiaCatalogs collections
        try:
            root_url, root_doc = self.fetch_root_catalog(use_cache=False)
            pi_link = next(
                (
                    resolve_stac_href(root_url, lnk["href"])
                    for lnk in (root_doc.get("links") or [])
                    if lnk.get("rel") == "child" and "PanIndiaCatalogs" in str(lnk.get("href", ""))
                ),
                None,
            )
            if pi_link:
                _, pi_doc = self.fetch_json_with_failover(pi_link, use_cache=False)
                for lnk in pi_doc.get("links") or []:
                    if lnk.get("rel") != "child":
                        continue
                    curl = resolve_stac_href(pi_link, lnk["href"])
                    cid = Path(urllib.parse.urlsplit(curl).path).parts[-2]
                    if cid not in pan_india_by_id:
                        pan_india_by_id[cid] = {
                            "id": cid,
                            "title": str(lnk.get("title") or cid.replace("_", " ").title()),
                            "description": "",
                            "collection_url": curl,
                            "item_count": 0,
                            "items": [],
                        }
        except Exception as exc:
            _LOG.debug("Pan-India catalog sync skipped: %s", exc)

        merged_blocks = sorted(by_key.values(), key=lambda b: (b["state"], b["district"], b["block"]))
        merged_pi = sorted(pan_india_by_id.values(), key=lambda c: str(c.get("title", "")).lower())
        states_set = {b["state"] for b in merged_blocks}
        districts_set = {(b["state"], b["district"]) for b in merged_blocks}

        return {
            "schema_version": "1.1",
            "stac_root_url": self.primary_root_url,
            "mirror_root_url": self.mirror_root_url,
            "api_root_url": self.api_root_url,
            "synced_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "newly_discovered_blocks": added_blocks,
            "counts": {
                "states": len(states_set),
                "districts": len(districts_set),
                "blocks": len(merged_blocks),
                "pan_india_collections": len(merged_pi),
            },
            "pan_india_collections": merged_pi,
            "blocks": merged_blocks,
        }

    def crawl_live_stac_index(
        self,
        *,
        max_workers: int = 16,
        progress_cb: Optional[Callable[[str, int, int], None]] = None,
    ) -> Dict[str, Any]:
        """Crawl full static STAC catalog + union with live STAC FastAPI into a complete spatial index."""
        root_url, root_doc = self.fetch_root_catalog(use_cache=False)
        child_links = {
            Path(urllib.parse.urlsplit(resolve_stac_href(root_url, lnk["href"])).path).parts[-2]: resolve_stac_href(
                root_url, lnk["href"]
            )
            for lnk in root_doc.get("links") or []
            if lnk.get("rel") == "child"
        }

        # 1. Crawl PanIndiaCatalogs
        pan_india_cols: List[Dict[str, Any]] = []
        pi_url = child_links.get("PanIndiaCatalogs")
        if pi_url:
            _, pi_doc = self.fetch_json_with_failover(pi_url, use_cache=False)
            pi_children = [
                (
                    lnk.get("title") or Path(urllib.parse.urlsplit(resolve_stac_href(pi_url, lnk["href"])).path).parts[-2],
                    resolve_stac_href(pi_url, lnk["href"]),
                )
                for lnk in pi_doc.get("links") or []
                if lnk.get("rel") == "child"
            ]

            def _fetch_pi(entry: Tuple[str, str]) -> Optional[Dict[str, Any]]:
                title, curl = entry
                try:
                    resolved, cdoc = self.fetch_json_with_failover(curl, use_cache=False)
                    items = [
                        {
                            "id": Path(urllib.parse.urlsplit(resolve_stac_href(resolved, il["href"])).path).stem,
                            "href": resolve_stac_href(resolved, il["href"]),
                        }
                        for il in cdoc.get("links") or []
                        if il.get("rel") == "item"
                    ]
                    return {
                        "id": str(cdoc.get("id") or Path(urllib.parse.urlsplit(resolved).path).parts[-2]),
                        "title": str(cdoc.get("title") or title),
                        "description": str(cdoc.get("description") or ""),
                        "collection_url": resolved,
                        "item_count": len(items),
                        "items": items,
                    }
                except Exception:
                    return None

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, 12)) as ex:
                for res in ex.map(_fetch_pi, pi_children):
                    if res is not None:
                        pan_india_cols.append(res)
            pan_india_cols.sort(key=lambda c: c["title"].lower())

        # 2. Crawl tehsil_wise -> states -> districts -> blocks
        tw_url = child_links.get("tehsil_wise")
        blocks_out: List[Dict[str, Any]] = []
        states_set = set()
        districts_set = set()
        if tw_url:
            _, tw_doc = self.fetch_json_with_failover(tw_url, use_cache=False)
            state_entries = [
                (
                    Path(urllib.parse.urlsplit(resolve_stac_href(tw_url, lnk["href"])).path).parts[-2],
                    resolve_stac_href(tw_url, lnk["href"]),
                )
                for lnk in tw_doc.get("links") or []
                if lnk.get("rel") == "child"
            ]

            district_entries: List[Tuple[str, str, str]] = []

            def _fetch_state(entry: Tuple[str, str]) -> List[Tuple[str, str, str]]:
                st_slug, surl = entry
                out: List[Tuple[str, str, str]] = []
                try:
                    resolved, sdoc = self.fetch_json_with_failover(surl, use_cache=False)
                    for lnk in sdoc.get("links") or []:
                        if lnk.get("rel") == "child":
                            durl = resolve_stac_href(resolved, lnk["href"])
                            d_slug = Path(urllib.parse.urlsplit(durl).path).parts[-2]
                            out.append((st_slug, d_slug, durl))
                except Exception as exc:
                    _LOG.debug("State catalog fetch failed for %s: %s", st_slug, exc)
                return out

            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
                for rows in ex.map(_fetch_state, state_entries):
                    district_entries.extend(rows)

            block_entries: List[Tuple[str, str, str, str]] = []

            def _fetch_district(entry: Tuple[str, str, str]) -> List[Tuple[str, str, str, str]]:
                st_slug, dt_slug, durl = entry
                out: List[Tuple[str, str, str, str]] = []
                try:
                    resolved, ddoc = self.fetch_json_with_failover(durl, use_cache=False)
                    for lnk in ddoc.get("links") or []:
                        if lnk.get("rel") == "child":
                            burl = resolve_stac_href(resolved, lnk["href"])
                            b_slug = Path(urllib.parse.urlsplit(burl).path).parts[-2]
                            out.append((st_slug, dt_slug, b_slug, burl))
                except Exception as exc:
                    _LOG.debug("District catalog fetch failed for %s/%s: %s", st_slug, dt_slug, exc)
                return out

            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
                for rows in ex.map(_fetch_district, district_entries):
                    block_entries.extend(rows)

            total_blocks = len(block_entries)

            def _fetch_block(entry: Tuple[str, str, str, str]) -> Optional[Dict[str, Any]]:
                st_slug, dt_slug, b_slug, burl = entry
                try:
                    resolved, bdoc = self.fetch_json_with_failover(burl, use_cache=False)
                    item_links = [
                        resolve_stac_href(resolved, lnk["href"])
                        for lnk in bdoc.get("links") or []
                        if lnk.get("rel") == "item"
                    ]
                    bbox = extract_collection_bbox(bdoc, require_india_block=True)
                    if bbox is None and item_links:
                        for candidate_url in item_links[:8]:
                            try:
                                _, idoc = self.fetch_json_with_failover(candidate_url, use_cache=False)
                                bbox = validate_wgs84_bbox(idoc.get("bbox"), require_india_block=True)
                                if bbox is not None:
                                    break
                            except Exception as exc:
                                _LOG.debug("Skipping bbox candidate %s: %s", candidate_url, exc)
                                continue
                    layer_keys = sorted(
                        {
                            parse_layer_key_and_year(
                                strip_block_prefix(
                                    Path(urllib.parse.urlsplit(iu).path).stem,
                                    state=st_slug,
                                    district=dt_slug,
                                    block=b_slug,
                                )
                            )[0]
                            for iu in item_links
                        }
                    )
                    lat = lon = olc = digi = cs_handle = None
                    if bbox is not None:
                        lon = round((bbox[0] + bbox[2]) / 2.0, 6)
                        lat = round((bbox[1] + bbox[3]) / 2.0, 6)
                        codes = build_corestack_handle("TEH", lat, lon, f"{st_slug}.{dt_slug}.{b_slug}")
                        olc, digi, cs_handle = codes["olc"], codes["digipin"], codes["cs_handle"]
                    return {
                        "state": st_slug,
                        "district": dt_slug,
                        "block": b_slug,
                        "collection_url": resolved,
                        "api_collection_id": b_slug,
                        "bbox": [round(x, 6) for x in bbox] if bbox else None,
                        "lat": lat,
                        "lon": lon,
                        "olc": olc,
                        "digipin": digi,
                        "cs_handle": cs_handle,
                        "item_count": len(item_links),
                        "layer_keys": layer_keys,
                    }
                except Exception:
                    return None

            done = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
                for res in ex.map(_fetch_block, block_entries):
                    done += 1
                    if progress_cb and (done % 25 == 0 or done == total_blocks):
                        progress_cb(f"Indexing landscapes ({done}/{total_blocks})", done, total_blocks)
                    if res is not None:
                        states_set.add(res["state"])
                        districts_set.add((res["state"], res["district"]))
                        blocks_out.append(res)

            blocks_out.sort(key=lambda b: (b["state"], b["district"], b["block"]))

        base_idx = {
            "schema_version": "1.1",
            "stac_root_url": root_url,
            "mirror_root_url": self.mirror_root_url,
            "counts": {
                "states": len(states_set),
                "districts": len(districts_set),
                "blocks": len(blocks_out),
                "pan_india_collections": len(pan_india_cols),
            },
            "pan_india_collections": pan_india_cols,
            "blocks": blocks_out,
        }
        # Union with any additional blocks published on live STAC FastAPI
        return self.sync_live_collections_fast(base_idx)
