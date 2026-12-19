#!/usr/bin/env python3
"""Generate a standards-compliant QGIS Custom Plugin Repository XML (repo/plugins.xml).

Users can paste:
  https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml
into QGIS -> Plugins -> Manage and Install Plugins -> Settings -> Plugin Repositories
to install and receive automatic updates directly inside QGIS.
"""

from __future__ import annotations

import configparser
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.dom import minidom

REPO_ROOT = Path(__file__).resolve().parent.parent
META_PATH = REPO_ROOT / "corestack_qgis" / "metadata.txt"
OUT_PATH = REPO_ROOT / "repo" / "plugins.xml"

GITHUB_OWNER = "amitportal"
GITHUB_REPO = "qgis-plugin-corestack"


def build_plugins_xml() -> Path:
    cp = configparser.ConfigParser()
    cp.read(META_PATH, encoding="utf-8")
    g = cp["general"]

    version = g["version"].strip()
    zip_name = f"qgis-corestack-{version}.zip"
    download_url = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/v{version}/{zip_name}"
    icon_url = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/corestack_qgis/icons/icon.png"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    plugins_el = ET.Element("plugins")
    plugin_el = ET.SubElement(
        plugins_el,
        "pyqgis_plugin",
        {
            "name": g.get("name", "CoRE Stack Explorer").strip(),
            "version": version,
            "plugin_id": "corestack_qgis",
        },
    )

    fields = [
        ("description", g.get("description", "").strip()),
        ("about", g.get("about", "").strip()),
        ("version", version),
        ("qgis_minimum_version", g.get("qgisMinimumVersion", "3.28").strip()),
        ("qgis_maximum_version", g.get("qgisMaximumVersion", "4.99").strip()),
        ("homepage", g.get("homepage", "https://core-stack.org/").strip()),
        ("file_name", zip_name),
        ("icon", icon_url),
        ("author_name", g.get("author", "Amit Kumar").strip()),
        ("download_url", download_url),
        ("uploaded_by", g.get("author", "Amit Kumar").strip()),
        ("create_date", "2026-04-01T00:00:00Z"),
        ("update_date", now_iso),
        ("experimental", g.get("experimental", "False").strip()),
        ("deprecated", g.get("deprecated", "False").strip()),
        ("tracker", g.get("tracker", f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/issues").strip()),
        ("repository", g.get("repository", f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}").strip()),
        ("tags", g.get("tags", "").strip()),
        ("downloads", "0"),
        ("average_vote", "5.0"),
        ("rating_votes", "1"),
        ("external_dependencies", ""),
        ("server", "False"),
    ]
    for tag, text in fields:
        child = ET.SubElement(plugin_el, tag)
        child.text = text

    raw_xml = ET.tostring(plugins_el, encoding="utf-8")
    pretty = minidom.parseString(raw_xml).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(pretty, encoding="utf-8")

    # Validate XML cleanly before returning
    ET.parse(OUT_PATH)
    return OUT_PATH


if __name__ == "__main__":
    out = build_plugins_xml()
    print(f"Generated valid QGIS repository XML: {out} ({out.stat().st_size} bytes)")
