#!/usr/bin/env python3
"""Build self-contained STAC bootstrap resources bundled inside corestack_qgis/resources/.

Generates:
  1. corestack_qgis/resources/stac_catalog_index.json
     Live crawl of https://catalog.stac.core-stack.org/catalog.json (all Pan-India
     collections + all tehsil_wise states/districts/blocks with validated WGS84 bboxes).
  2. corestack_qgis/resources/stac_metadata_registry.json
     Distilled public STAC layer catalog (80+ layers incl. all 6 SHRUG v2.2 STAC layers),
     column aliases & units dictionary, 6 Guided NRM Methodology Bundles, and STACD
     Static/Dynamic pipeline DAG definitions.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corestack_qgis.core.stac_client import (
    DEFAULT_STAC_ROOT_URL,
    CoreStackStacClient,
    normalize_qml_url,
)

RESOURCES_DIR = ROOT / "corestack_qgis" / "resources"

LOCAL_LAYERS_META_DIR = Path("/home/kamit/core-stack/layers_metadata")
LOCAL_DAGS_DIR = Path("/home/kamit/core-stack/core-stack-backend/computing/dags/generated_yamls")

GITHUB_LAYER_MAP = "https://raw.githubusercontent.com/core-stack-org/layers_metadata/main/layer_mapping.csv"
GITHUB_LAYER_DESC = "https://raw.githubusercontent.com/core-stack-org/layers_metadata/main/layer_descriptions.csv"
GITHUB_COL_DESC = "https://raw.githubusercontent.com/core-stack-org/layers_metadata/main/vector_column_descriptions.csv"

# Default primary indicator field when a STAC vector layer lacks a QML style
DEFAULT_INDICATOR_COLUMNS: Dict[str, str] = {
    "shrug_pm25_vector": "pm25_mean_2020",
    "shrug_rwi_vector": "rwi_mean",
    "shrug_viirs_nightlights_vector": "viirs_med_2023",
    "shrug_vcf_forest_vector": "vcf_mean_2020",
    "shrug_secc_consumption_vector": "secc_cons_pc",
    "shrug_economic_census_vector": "ec13_emp_all",
    "antyodaya_2020_vector": "TOT_P",
    "livestocks_vector": "total_livestock",
    "drought_frequency_vector": "w_sev_2022",
    "cropping_intensity_vector": "ci_mean",
    "change_in_well_depth_vector": "net_well_depth_change",
    "soil_health_vector": "OC_mean",
    "forest_fire_vector": "fire_count",
}


def _read_csv_text(local_path: Path, remote_url: str) -> str:
    if local_path.is_file():
        return local_path.read_text(encoding="utf-8", errors="replace")
    with urllib.request.urlopen(remote_url, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _parse_stacd_dag_yaml_simple(yaml_path: Path) -> Dict[str, Any]:
    """Minimal stdlib parser for STACD multi-document dag.yaml without requiring PyYAML."""
    if not yaml_path.is_file():
        return {}
    text = yaml_path.read_text(encoding="utf-8", errors="replace")
    docs = re.split(r"(?m)^---\s+", text)
    dag_meta: Dict[str, Any] = {}
    algorithms: List[Dict[str, Any]] = []
    datasets: List[Dict[str, Any]] = []

    for block in docs:
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        tag = lines[0].strip()
        body_lines = lines[1:]
        obj: Dict[str, Any] = {}
        cur_key = None
        for line in body_lines:
            if not line.strip():
                continue
            if line.startswith("- ") and cur_key:
                val = line[2:].strip()
                if val.startswith("name:"):
                    obj.setdefault(cur_key, []).append(val.split(":", 1)[1].strip())
                else:
                    obj.setdefault(cur_key, []).append(val)
            elif line.startswith("  ") and cur_key:
                if isinstance(obj.get(cur_key), str):
                    obj[cur_key] = (obj[cur_key] + " " + line.strip()).strip()
            elif ":" in line:
                k, v = line.split(":", 1)
                cur_key = k.strip()
                v = v.strip().strip("'\"")
                obj[cur_key] = v if v else []

        if tag == "!DAG":
            dag_meta = obj
        elif tag == "!Algorithm_Type":
            algorithms.append(
                {
                    "id": str(obj.get("id", "")),
                    "name": str(obj.get("name", "")),
                    "description": str(obj.get("description", "")),
                    "params": obj.get("params") if isinstance(obj.get("params"), list) else [],
                    "inputs": obj.get("input_datasets") if isinstance(obj.get("input_datasets"), list) else [],
                    "outputs": obj.get("outputs") if isinstance(obj.get("outputs"), list) else [],
                }
            )
        elif tag == "!Dataset_Type":
            datasets.append(
                {
                    "id": str(obj.get("id", "")),
                    "name": str(obj.get("name", "")),
                }
            )

    return {
        "id": str(dag_meta.get("id", yaml_path.parent.name)),
        "name": str(dag_meta.get("name", yaml_path.parent.name)),
        "version": str(dag_meta.get("version", "1")),
        "description": str(dag_meta.get("description", "")),
        "datasets": datasets,
        "algorithms": algorithms,
    }


def _build_metadata_registry() -> Dict[str, Any]:
    desc_text = _read_csv_text(LOCAL_LAYERS_META_DIR / "layer_descriptions.csv", GITHUB_LAYER_DESC)
    descriptions: Dict[str, str] = {}
    for row in csv.DictReader(io.StringIO(desc_text)):
        lname = (row.get("layer_name") or "").strip()
        if lname:
            descriptions[lname] = (row.get("layer_description") or "").strip()

    map_text = _read_csv_text(LOCAL_LAYERS_META_DIR / "layer_mapping.csv", GITHUB_LAYER_MAP)
    layers: Dict[str, Dict[str, Any]] = {}
    for row in csv.DictReader(io.StringIO(map_text)):
        lname = (row.get("layer_name") or "").strip()
        if not lname or lname.startswith("layer name which"):
            continue
        display_name = (row.get("display_name") or "").strip() or lname.replace("_", " ").title()
        ltype = (row.get("layer_type") or "").strip().lower() or ("raster" if "raster" in lname else "vector")
        theme_raw = (row.get("theme") or "").strip()
        theme = theme_raw.split(",")[0].strip().title() if theme_raw else "General"
        res_raw = (row.get("spatial_resolution_in_meters") or "").strip()
        style_url = normalize_qml_url(row.get("style_file_url") or "")
        layers[lname] = {
            "display_name": display_name,
            "layer_type": ltype,
            "theme": theme,
            "themes_all": [t.strip() for t in theme_raw.split(",") if t.strip()],
            "spatial_resolution_m": float(res_raw) if res_raw.replace(".", "", 1).isdigit() else None,
            "style_file_url": style_url,
            "description": descriptions.get(lname, ""),
            "default_indicator": DEFAULT_INDICATOR_COLUMNS.get(lname, ""),
        }

    # Compact STAC vector column dictionary (all ~2,946 columns including all 566 SHRUG columns)
    col_text = _read_csv_text(LOCAL_LAYERS_META_DIR / "vector_column_descriptions.csv", GITHUB_COL_DESC)
    columns: Dict[str, Dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(col_text)):
        cname = (row.get("column_name") or "").strip()
        if not cname:
            continue
        desc = (row.get("column_name_description") or "").strip()
        units = (
            row.get("units (for verifying and using in description if required)")
            or row.get("units")
            or ""
        ).strip()
        if units.upper() in ("NA", "NONE", "NULL"):
            units = ""
        alias = (row.get("column_alias") or "").strip() or desc
        if not alias and not units:
            continue
        key = cname.lower()
        # Keep the richer definition if column appears across multiple layers
        existing = columns.get(key)
        if existing is None or (len(alias) > len(existing.get("alias", "")) and not existing.get("units")):
            entry: Dict[str, str] = {"alias": alias[:140]}
            if units:
                entry["units"] = units
            columns[key] = entry

    # Parse STACD DAGs
    dags: List[Dict[str, Any]] = []
    for dag_folder in (
        "CoreStack_DAG_LocalCompute_DynamicLayers_v1",
        "CoreStack_DAG_LocalCompute_StaticLayers_v1",
    ):
        parsed = _parse_stacd_dag_yaml_simple(LOCAL_DAGS_DIR / dag_folder / "dag.yaml")
        if parsed and parsed.get("algorithms"):
            dags.append(parsed)

    return {
        "schema_version": "1.0",
        "layer_count": len(layers),
        "column_count": len(columns),
        "layers": layers,
        "columns": columns,
        "stacd_dags": dags,
    }


def main() -> None:
    RESOURCES_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Crawling live CoRE Stack STAC catalog: {DEFAULT_STAC_ROOT_URL} ...")
    client = CoreStackStacClient()

    def _prog(msg: str, done: int, total: int) -> None:
        if done % 100 == 0 or done == total:
            print(f"  {msg}")

    stac_index = client.crawl_live_stac_index(max_workers=16, progress_cb=_prog)
    index_path = RESOURCES_DIR / "stac_catalog_index.json"
    index_path.write_text(
        json.dumps(stac_index, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    counts = stac_index["counts"]
    valid_bboxes = sum(1 for b in stac_index["blocks"] if b.get("bbox"))
    print(
        f"Wrote {index_path} ({index_path.stat().st_size} bytes): "
        f"states={counts['states']}, districts={counts['districts']}, "
        f"blocks={counts['blocks']} (valid WGS84 bboxes={valid_bboxes}), "
        f"pan_india_collections={counts['pan_india_collections']}"
    )

    registry = _build_metadata_registry()
    reg_path = RESOURCES_DIR / "stac_metadata_registry.json"
    reg_path.write_text(
        json.dumps(registry, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(
        f"Wrote {reg_path} ({reg_path.stat().st_size} bytes): "
        f"layers={registry['layer_count']}, columns={registry['column_count']}, "
        f"stacd_dags={len(registry['stacd_dags'])}"
    )


if __name__ == "__main__":
    main()
