"""QGIS entry point for the CoRE Stack STAC Explorer, Methodologies & Pipelines plugin.

Copyright (C) 2026 Amit Kumar <k.a.m.i.t@protonmail.com>
License: GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)
"""

from __future__ import annotations

__author__ = "Amit Kumar"
__email__ = "k.a.m.i.t@protonmail.com"
__license__ = "AGPL-3.0-or-later"


def classFactory(iface):
    """Load CoreStackQgisPlugin class from plugin.py."""
    from .plugin import CoreStackQgisPlugin

    return CoreStackQgisPlugin(iface)
