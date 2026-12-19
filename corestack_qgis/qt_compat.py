"""Qt5 (QGIS 3.28+) and Qt6 (QGIS 4.x) compatibility helpers."""

from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QAbstractItemView, QMessageBox


def _enum(owner, group_name: str, attr_name: str):
    group = getattr(owner, group_name, None)
    if group is not None and hasattr(group, attr_name):
        return getattr(group, attr_name)
    return getattr(owner, attr_name)


RIGHT_DOCK_AREA = _enum(Qt, "DockWidgetArea", "RightDockWidgetArea")
LEFT_DOCK_AREA = _enum(Qt, "DockWidgetArea", "LeftDockWidgetArea")
HORIZONTAL = _enum(Qt, "Orientation", "Horizontal")
VERTICAL = _enum(Qt, "Orientation", "Vertical")
USER_ROLE = _enum(Qt, "ItemDataRole", "UserRole")
CHECKED = _enum(Qt, "CheckState", "Checked")
UNCHECKED = _enum(Qt, "CheckState", "Unchecked")
ITEM_IS_USER_CHECKABLE = _enum(Qt, "ItemFlag", "ItemIsUserCheckable")
CROSS_CURSOR = _enum(Qt, "CursorShape", "CrossCursor")
KEEP_ASPECT_RATIO = _enum(Qt, "AspectRatioMode", "KeepAspectRatio")
SMOOTH_TRANSFORMATION = _enum(Qt, "TransformationMode", "SmoothTransformation")
EXTENDED_SELECTION = _enum(QAbstractItemView, "SelectionMode", "ExtendedSelection")
MSG_YES = _enum(QMessageBox, "StandardButton", "Yes")
MSG_NO = _enum(QMessageBox, "StandardButton", "No")
SCROLLBAR_AS_NEEDED = _enum(Qt, "ScrollBarPolicy", "ScrollBarAsNeeded") if (hasattr(Qt, "ScrollBarPolicy") or hasattr(Qt, "ScrollBarAsNeeded")) else 0
SCROLLBAR_ALWAYS_OFF = _enum(Qt, "ScrollBarPolicy", "ScrollBarAlwaysOff") if (hasattr(Qt, "ScrollBarPolicy") or hasattr(Qt, "ScrollBarAlwaysOff")) else 1


def dialog_exec(dialog) -> int:
    if hasattr(dialog, "exec"):
        return dialog.exec()
    return dialog.exec_()
