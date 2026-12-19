#!/usr/bin/env python3
"""Generate PNG icon, validate plugins.qgis.org compliance, and build dist/qgis-corestack-<version>.zip."""

from __future__ import annotations

import configparser
import hashlib
import json
import struct
import zipfile
import zlib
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


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def generate_icon_png(dest: Path, size: int = 64) -> None:
    """Generate a crisp deterministic 64x64 RGBA PNG showing CoRE Stack's watershed + layered terrain motif."""
    bg = (13, 59, 76, 255)
    teal = (42, 157, 143, 255)
    ochre = (233, 196, 106, 255)
    stream = (142, 202, 230, 255)
    white = (255, 255, 255, 255)
    transparent = (0, 0, 0, 0)

    raw_rows = bytearray()
    for y in range(size):
        raw_rows.append(0)
        for x in range(size):
            dx = max(0, 6 - x, x - (size - 7))
            dy = max(0, 6 - y, y - (size - 7))
            if dx * dx + dy * dy > 36:
                px = transparent
            else:
                # Watershed confluence marker at (32, 42)
                if (x - 32) ** 2 + (y - 42) ** 2 <= 16:
                    px = white
                # Two drainage arms converging into (32, 42)
                elif (
                    (12 <= x <= 32 and abs(y - (18 + (x - 12) * 1.2)) <= 2.2)
                    or (32 <= x <= 52 and abs(y - (42 - (x - 32) * 1.3)) <= 2.2)
                ):
                    px = stream
                elif y >= 42 + int(4 * ((x - 32) / 32.0) ** 2):
                    px = ochre
                elif y >= 30 + int(6 * ((x - 24) / 32.0) ** 2):
                    px = teal
                else:
                    px = bg
            raw_rows.extend(px)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=9)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(png)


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
    generate_icon_png(PKG_DIR / "icons" / "icon.png")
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
            arcname = f"{PKG_NAME}/{path.relative_to(PKG_DIR).as_posix()}"
            zf.write(path, arcname)

    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_path = DIST_DIR / f"{zip_name}.sha256"
    sha_path.write_text(f"{digest}  {zip_name}\n", encoding="utf-8")
    print(f"Built {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"SHA-256: {digest}")
    return zip_path


if __name__ == "__main__":
    build_zip()
