"""Self-contained bootstrap resource loader & STAC field alias/unit resolver."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from .stac_client import default_cache_dir

_LOG = logging.getLogger(__name__)

RESOURCES_DIR = Path(__file__).resolve().parent.parent / "resources"
USER_INDEX_FILENAME = "stac_catalog_index.json"


def load_stac_catalog_index(cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Load refreshed user-cached STAC catalog index if present, else bundled bootstrap snapshot."""
    cdir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    user_idx = cdir / USER_INDEX_FILENAME
    if user_idx.is_file():
        try:
            return json.loads(user_idx.read_text(encoding="utf-8"))
        except Exception as exc:
            _LOG.debug("Ignoring unreadable user catalog index %s: %s", user_idx, exc)
    bundled = RESOURCES_DIR / USER_INDEX_FILENAME
    if bundled.is_file():
        return json.loads(bundled.read_text(encoding="utf-8"))
    return {
        "schema_version": "1.0",
        "counts": {"states": 0, "districts": 0, "blocks": 0, "pan_india_collections": 0},
        "pan_india_collections": [],
        "blocks": [],
    }


def save_user_stac_catalog_index(index_doc: Dict[str, Any], cache_dir: Optional[Path] = None) -> Path:
    cdir = Path(cache_dir) if cache_dir is not None else default_cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    dest = cdir / USER_INDEX_FILENAME
    dest.write_text(json.dumps(index_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dest


def load_stac_metadata_registry() -> Dict[str, Any]:
    bundled = RESOURCES_DIR / "stac_metadata_registry.json"
    if bundled.is_file():
        return json.loads(bundled.read_text(encoding="utf-8"))
    return {
        "schema_version": "1.0",
        "layer_count": 0,
        "column_count": 0,
        "layers": {},
        "columns": {},
        "stacd_dags": [],
    }


def resolve_field_alias(
    field_name: str,
    table_columns: Optional[Sequence[Dict[str, Any]]] = None,
    metadata_registry: Optional[Dict[str, Any]] = None,
) -> str:
    """Return a clean human-readable QGIS field alias (with unit if available) from STAC metadata."""
    fname = (field_name or "").strip()
    if not fname:
        return ""
    fl = fname.lower()
    desc = ""
    units = ""

    # 1. Check STAC Item properties["table:columns"] first (authoritative per-item schema)
    for col in table_columns or ():
        if str(col.get("name", "")).lower() == fl:
            raw_d = str(col.get("description") or "").strip()
            if raw_d and raw_d.lower() != fl:
                desc = raw_d
            if col.get("unit"):
                units = str(col.get("unit")).strip()
            break

    # 2. Enrich alias / unit from bundled STAC metadata registry
    reg_cols = (metadata_registry or {}).get("columns") or {}
    reg_entry = reg_cols.get(fl)
    if reg_entry:
        if not desc and reg_entry.get("alias"):
            desc = str(reg_entry["alias"]).strip()
        if not units and reg_entry.get("units"):
            units = str(reg_entry["units"]).strip()

    if not desc:
        return fname
    label = desc[0].upper() + desc[1:] if len(desc) > 1 else desc.upper()
    if units and f"[{units}]" not in label and f"({units})" not in label.lower():
        return f"{label} [{units}]"
    return label
