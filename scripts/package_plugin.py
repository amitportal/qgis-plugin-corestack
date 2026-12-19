#!/usr/bin/env python3
"""Validate plugins.qgis.org compliance & brand icons, and build dist/qgis-corestack-<version>.zip."""

from __future__ import annotations

import configparser
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_NAME = "corestack_qgis"
PKG_DIR = ROOT / PKG_NAME
DIST_DIR = ROOT / "dist"
REQUIRED_META_KEYS = (
    "name",
    "qgisMinimumVersion",
    "description",
    "version",
    "author",
    "email",
    "about",
    "tracker",
    "repository",
    "icon",
)


def validate_package() -> str:
    meta_path = PKG_DIR / "metadata.txt"
    if not meta_path.is_file():
        raise SystemExit(f"Missing {meta_path}")
    cfg = configparser.ConfigParser()
    cfg.read(meta_path, encoding="utf-8")
    if "general" not in cfg:
        raise SystemExit("metadata.txt missing [general] section")
    gen = cfg["general"]
    for key in REQUIRED_META_KEYS:
        if not gen.get(key, "").strip():
            raise SystemExit(f"metadata.txt missing required key: {key}")

    icon_path = PKG_DIR / gen["icon"].strip()
    if not icon_path.is_file() or not icon_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        raise SystemExit(f"Invalid PNG icon at {icon_path}")
    if icon_path.stat().st_size > 65_536:
        raise SystemExit(f"Icon {icon_path} too large ({icon_path.stat().st_size} bytes > 64 KB); run scripts/vectorize_logo.py")

    insp_icon = PKG_DIR / "icons" / "inspector_icon.png"
    if not insp_icon.is_file() or not insp_icon.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        raise SystemExit(f"Missing or invalid Inspector icon at {insp_icon}")

    svg_icon = PKG_DIR / "icons" / "icon.svg"
    if not svg_icon.is_file():
        raise SystemExit(f"Missing vectorized SVG icon at {svg_icon}")
    svg_txt = svg_icon.read_text(encoding="utf-8", errors="replace")
    if "<svg" not in svg_txt or "data:image/png" in svg_txt:
        raise SystemExit(f"SVG icon at {svg_icon} must be pure vector paths (no embedded bitmap)")

    # Verify STAC bootstrap resources exist and are populated
    idx_path = PKG_DIR / "resources" / "stac_catalog_index.json"
    reg_path = PKG_DIR / "resources" / "stac_metadata_registry.json"
    if not idx_path.is_file() or not reg_path.is_file():
        raise SystemExit("Missing STAC bootstrap resources; run scripts/build_stac_bootstrap_resources.py first.")
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    if idx.get("counts", {}).get("blocks", 0) < 600:
        raise SystemExit(f"STAC index has too few blocks: {idx.get('counts')}")

    # Verify zero backend repo runtime dependencies
    for py_file in PKG_DIR.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        if "public_api." in text or "from utilities." in text or "/api/v2/" in text:
            raise SystemExit(f"Forbidden backend dependency found in {py_file}")
    return gen["version"].strip()


def build_zip() -> Path:
    version = validate_package()
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    zip_name = f"qgis-corestack-{version}.zip"
    zip_path = DIST_DIR / zip_name

    # Remove stale zip / sha256 artifacts from earlier versions in dist/
    for old in DIST_DIR.glob("qgis-corestack-*.zip*"):
        if old.name not in (zip_name, f"{zip_name}.sha256"):
            old.unlink()

    license_dst = PKG_DIR / "LICENSE"
    license_src = ROOT / "LICENSE"
    if license_src.is_file():
        license_dst.write_bytes(license_src.read_bytes())

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(PKG_DIR.rglob("*")):
            if path.is_dir():
                continue
            if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
                continue
            if "Zone.Identifier" in path.name or path.name.startswith("."):
                continue
            arcname = f"{PKG_NAME}/{path.relative_to(PKG_DIR).as_posix()}"
            zi = zipfile.ZipInfo(arcname)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zf.writestr(zi, path.read_bytes())

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_path = DIST_DIR / f"{zip_name}.sha256"
    sha_path.write_text(f"{digest}  {zip_name}\n", encoding="utf-8")
    print(f"Built {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"SHA-256: {digest}")
    return zip_path


if __name__ == "__main__":
    build_zip()
