"""100% STAC-direct HTTP client, cache, live crawler, and asset fetcher for CoRE Stack.

Pure Python standard library with optional QgsBlockingNetworkRequest adapter when
running inside QGIS. Handles all known real-world quirks of CoRE Stack's public
STAC catalog:
  - Dual-root failover (CloudFront primary -> S3 mirror)
  - Lenient JSON parsing (raw_decode fallback for trailing bytes)
  - Relative href resolution strictly against fetched HTTP URL (ignoring EC2 rel='self' paths)
  - EPSG:EPSG:4326 normalization
  - Bogus collection bbox rejection ([0, 0, 2785740, 9726690]) with item-level WGS84 fallback
  - Multi-year STAC item grouping into LayerSeries
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .codes import build_corestack_handle

DEFAULT_STAC_ROOT_URL = "https://catalog.stac.core-stack.org/catalog.json"
MIRROR_STAC_ROOT_URL = (
    "https://spatio-temporal-asset-catalog.s3.ap-south-1.amazonaws.com/"
    "CorestackCatalogs_merged_collection/catalog.json"
)
USER_AGENT = "CoREStack-QGIS-Plugin/0.1.0 (+https://core-stack.org)"

_YEAR_SUFFIX_RE = re.compile(r"^(?P<base>.+?)_(?P<year>(?:19|20)\d{2})(?:_(?P<year2>(?:19|20)\d{2}))?$")
_DUP_EPSG_RE = re.compile(r"^(?:EPSG:)+(\d+)$", re.IGNORECASE)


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
    """Return clean (west, south, east, north) if valid WGS84, else None.

    Explicitly rejects bogus projected or Null-Island origin bboxes such as
    [0, 0, 2785740.0, 9726690.0] and [0.0, 0.0, 85.91, 25.27].
    """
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
            return clean_id[len(prefix) :]
    # Fallback for hyphenated district/block slugs
    parts = [p for p in (state, district, block) if p]
    if len(parts) == 3:
        alt = "_".join(re.sub(r"[^a-zA-Z0-9_-]", "", p) for p in parts) + "_"
        if clean_id.lower().startswith(alt.lower()):
            return clean_id[len(alt) :]
    return clean_id


def parse_layer_key_and_year(stem: str) -> Tuple[str, Optional[str]]:
    """Split a layer stem like 'land_use_land_cover_raster_2023' into ('land_use_land_cover_raster', '2023')."""
    # Keep fixed composite names like antyodaya_2020_vector, ccd_vector_2017_2023 intact
    if stem.endswith("_vector") or "_vector_" in stem:
        return (stem, None)
    m = _YEAR_SUFFIX_RE.match(stem)
    if m:
        base = m.group("base")
        year = f"{m.group('year')}-{m.group('year2')}" if m.group("year2") else m.group("year")
        return (base, year)
    return (stem, None)


def with_query_params(url: str, **updates: str) -> str:
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query.update({k: str(v) for k, v in updates.items() if v is not None})
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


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
        proj_code=sanitize_proj_code(props.get("proj:code") or (f"EPSG:{props['proj:epsg']}" if props.get("proj:epsg") else None)),
        gsd=float(props["gsd"]) if props.get("gsd") not in (None, "") else None,
        start_datetime=str(props.get("start_datetime") or ""),
        end_datetime=str(props.get("end_datetime") or ""),
        keywords=[str(k) for k in kws],
        data_href=str(data_asset.get("href") or ""),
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
    """Thread-safe STAC-direct client with local disk caching and automatic mirror failover."""

    def __init__(
        self,
        primary_root_url: str = DEFAULT_STAC_ROOT_URL,
        mirror_root_url: str = MIRROR_STAC_ROOT_URL,
        cache_dir: Optional[Path] = None,
        timeout: int = 30,
        http_get_bytes: Optional[Callable[[str, int], bytes]] = None,
    ):
        self.primary_root_url = (primary_root_url or DEFAULT_STAC_ROOT_URL).strip()
        self.mirror_root_url = (mirror_root_url or MIRROR_STAC_ROOT_URL).strip()
        self.cache_dir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
        self.timeout = int(timeout)
        self._http_get_bytes = http_get_bytes
        self._active_root_url = self.primary_root_url

    def _default_get_bytes(self, url: str, timeout: int) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()

    def fetch_bytes(
        self,
        url: str,
        *,
        use_cache: bool = True,
        cache_subdir: str = "http",
        suffix: str = ".bin",
        max_bytes: int = 120 * 1024 * 1024,
    ) -> Tuple[bytes, Optional[Path]]:
        cache_path: Optional[Path] = None
        if use_cache:
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
            subdir = self.cache_dir / cache_subdir
            subdir.mkdir(parents=True, exist_ok=True)
            cache_path = subdir / f"{digest}{suffix}"
            if cache_path.is_file() and cache_path.stat().st_size > 0:
                return cache_path.read_bytes(), cache_path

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
        return data, cache_path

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
                alt_url = mirror_base + url[len(primary_base) :]
                return alt_url, self.fetch_json(alt_url, use_cache=use_cache)
            raise primary_exc

    def fetch_block_collection(
        self,
        collection_url: str,
        *,
        state: str = "",
        district: str = "",
        block: str = "",
        metadata_registry: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
    ) -> Tuple[Dict[str, Any], List[StacLayerSeries]]:
        """Fetch a tehsil/block STAC collection and group items into multi-year StacLayerSeries."""
        resolved_url, doc = self.fetch_json_with_failover(collection_url, use_cache=use_cache)
        layers_meta = (metadata_registry or {}).get("layers") or {}
        series_map: Dict[str, StacLayerSeries] = {}

        for link in doc.get("links") or []:
            if link.get("rel") != "item":
                continue
            item_url = resolve_stac_href(resolved_url, link.get("href", ""))
            stem = Path(urllib.parse.urlsplit(item_url).path).stem
            stripped = strip_block_prefix(stem, state=state, district=district, block=block)
            layer_key, year = parse_layer_key_and_year(stripped)
            meta = layers_meta.get(layer_key) or {}
            display_name = meta.get("display_name") or layer_key.replace("_", " ").title()
            theme = meta.get("theme") or "General"
            ltype = meta.get("layer_type") or ("raster" if "raster" in layer_key.lower() else "vector")

            if layer_key not in series_map:
                series_map[layer_key] = StacLayerSeries(
                    layer_key=layer_key,
                    display_name=display_name,
                    theme=theme,
                    layer_type=ltype,
                )
            ref = StacItemRef(
                item_id=stem,
                layer_key=layer_key,
                year=year,
                href=item_url,
                title=f"{display_name} ({year})" if year else display_name,
                layer_type=ltype,
                theme=theme,
            )
            series_map[layer_key].items_by_year[year or "default"] = ref

        series_list = sorted(series_map.values(), key=lambda s: (s.theme.lower(), s.display_name.lower()))
        return doc, series_list

    def fetch_item(self, item_url: str, *, use_cache: bool = True) -> ParsedStacItem:
        resolved_url, doc = self.fetch_json_with_failover(item_url, use_cache=use_cache)
        return parse_stac_item_doc(doc, resolved_url)

    def download_item_data(
        self,
        item: ParsedStacItem,
        *,
        bbox: Optional[Sequence[float]] = None,
        use_cache: bool = True,
    ) -> Path:
        """Download a STAC item's vector or raster data asset to local cache and return file Path."""
        if not item.data_href:
            raise ValueError(f"STAC item '{item.item_id}' has no direct data asset href.")
        url = item.data_href
        if item.is_raster:
            _, path = self.fetch_bytes(
                url,
                use_cache=use_cache,
                cache_subdir="rasters",
                suffix=".tif",
                max_bytes=200 * 1024 * 1024,
            )
            assert path is not None
            return path

        # Vector asset (GeoJSON / GeoPackage / FlatGeobuf)
        if bbox is not None and len(bbox) == 4 and "service=wfs" in url.lower():
            bbox_str = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]},EPSG:4326"
            url = with_query_params(url, bbox=bbox_str, srsName="EPSG:4326")
        suffix = ".gpkg" if "geopackage" in item.data_media_type.lower() or url.lower().endswith(".gpkg") else ".geojson"
        raw, path = self.fetch_bytes(
            url,
            use_cache=use_cache,
            cache_subdir="vectors",
            suffix=suffix,
            max_bytes=150 * 1024 * 1024,
        )
        if suffix == ".geojson":
            # Guard against OGC XML ServiceExceptionReport masquerading as HTTP 200
            head = raw[:120].lstrip()
            if head.startswith(b"<"):
                raise ValueError(f"Server returned XML exception instead of GeoJSON for {item.item_id}")
        assert path is not None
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

    def clear_cache(self) -> int:
        removed = 0
        if not self.cache_dir.exists():
            return 0
        for p in self.cache_dir.rglob("*"):
            if p.is_file():
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed

    def cache_size_bytes(self) -> int:
        if not self.cache_dir.exists():
            return 0
        return sum(p.stat().st_size for p in self.cache_dir.rglob("*") if p.is_file())

    def crawl_live_stac_index(
        self,
        *,
        max_workers: int = 16,
        progress_cb: Optional[Callable[[str, int, int], None]] = None,
    ) -> Dict[str, Any]:
        """Crawl live STAC catalog (PanIndiaCatalogs + tehsil_wise) into a compact spatial index."""
        root_url, root_doc = self.fetch_root_catalog(use_cache=False)
        child_links = {
            Path(urllib.parse.urlsplit(resolve_stac_href(root_url, l["href"])).path).parts[-2]: resolve_stac_href(
                root_url, l["href"]
            )
            for l in root_doc.get("links") or []
            if l.get("rel") == "child"
        }

        # 1. Crawl PanIndiaCatalogs
        pan_india_cols: List[Dict[str, Any]] = []
        pi_url = child_links.get("PanIndiaCatalogs")
        if pi_url:
            _, pi_doc = self.fetch_json_with_failover(pi_url, use_cache=False)
            pi_children = [
                (
                    l.get("title") or Path(urllib.parse.urlsplit(resolve_stac_href(pi_url, l["href"])).path).parts[-2],
                    resolve_stac_href(pi_url, l["href"]),
                )
                for l in pi_doc.get("links") or []
                if l.get("rel") == "child"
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
                    Path(urllib.parse.urlsplit(resolve_stac_href(tw_url, l["href"])).path).parts[-2],
                    resolve_stac_href(tw_url, l["href"]),
                )
                for l in tw_doc.get("links") or []
                if l.get("rel") == "child"
            ]

            district_entries: List[Tuple[str, str, str]] = []

            def _fetch_state(entry: Tuple[str, str]) -> List[Tuple[str, str, str]]:
                st_slug, surl = entry
                out: List[Tuple[str, str, str]] = []
                try:
                    resolved, sdoc = self.fetch_json_with_failover(surl, use_cache=False)
                    for l in sdoc.get("links") or []:
                        if l.get("rel") == "child":
                            durl = resolve_stac_href(resolved, l["href"])
                            d_slug = Path(urllib.parse.urlsplit(durl).path).parts[-2]
                            out.append((st_slug, d_slug, durl))
                except Exception:
                    pass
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
                    for l in ddoc.get("links") or []:
                        if l.get("rel") == "child":
                            burl = resolve_stac_href(resolved, l["href"])
                            b_slug = Path(urllib.parse.urlsplit(burl).path).parts[-2]
                            out.append((st_slug, dt_slug, b_slug, burl))
                except Exception:
                    pass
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
                        resolve_stac_href(resolved, l["href"])
                        for l in bdoc.get("links") or []
                        if l.get("rel") == "item"
                    ]
                    bbox = extract_collection_bbox(bdoc, require_india_block=True)
                    # Fix bogus projected or Null-Island [0,0,...] collection bboxes via item lookup!
                    if bbox is None and item_links:
                        for candidate_url in item_links[:8]:
                            try:
                                _, idoc = self.fetch_json_with_failover(candidate_url, use_cache=False)
                                bbox = validate_wgs84_bbox(idoc.get("bbox"), require_india_block=True)
                                if bbox is not None:
                                    break
                            except Exception:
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
                    lat = lon = None
                    olc = digi = cs_handle = None
                    if bbox is not None:
                        lon = round((bbox[0] + bbox[2]) / 2.0, 6)
                        lat = round((bbox[1] + bbox[3]) / 2.0, 6)
                        codes = build_corestack_handle("TEH", lat, lon, f"{st_slug}.{dt_slug}.{b_slug}")
                        olc = codes["olc"]
                        digi = codes["digipin"]
                        cs_handle = codes["cs_handle"]
                    return {
                        "state": st_slug,
                        "district": dt_slug,
                        "block": b_slug,
                        "collection_url": resolved,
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
                        progress_cb(f"Indexing STAC blocks ({done}/{total_blocks})", done, total_blocks)
                    if res is not None:
                        states_set.add(res["state"])
                        districts_set.add((res["state"], res["district"]))
                        blocks_out.append(res)

            blocks_out.sort(key=lambda b: (b["state"], b["district"], b["block"]))

        return {
            "schema_version": "1.0",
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
