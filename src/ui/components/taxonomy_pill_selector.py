"""Reusable wrapping FlowLayout and compact dark-theme Platform + 2-tier Domain/Symptom/Resolution pill selector."""

from __future__ import annotations

import sys
from typing import Any, Iterable, Sequence

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.core.guideit_bridge import (
    DOMAIN_CHIP_LABELS,
    MACOS_SUBJECT_ID,
    filter_tags_by_query,
)
from src.database.history_fts import (
    list_taxonomy_nodes,
    load_taxonomy_seed,
    persist_taxonomy_assignments,
)
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu

# Expose as top-level `taxonomy_pill_selector` as well so direct imports work identically.
sys.modules.setdefault("taxonomy_pill_selector", sys.modules[__name__])

_AXIS_TITLES: tuple[tuple[str, str], ...] = (
    ("domain", "Domain"),
    ("symptom", "Symptom"),
    ("resolution", "Resolution"),
)

_SUGGESTION_AXES: tuple[str, ...] = ("platform", "domain", "symptom", "resolution")

_DOMAIN_CHIP_ORDER: tuple[str, ...] = (
    "01_Identity_AD_Entra",
    "02_M365_Email_Collab",
    "03_Windows_Endpoints",
    "04_Network_VPN_VoIP",
    "05_Printers_Devices",
    "06_Security_Access",
    "07_macOS_Mobile_MDM",
    "08_Servers_Cloud_Infra",
    "09_Apps_LOB",
)


class FlowLayout(QLayout):
    """Standard Qt wrapping layout that flows pill widgets across rows without horizontal scroll."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h_spacing: int = 5,
        v_spacing: int = 4,
    ) -> None:
        super().__init__(parent)
        self._item_list: list[QLayoutItem] = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self) -> None:
        while self._item_list:
            self.takeAt(0)

    def addItem(self, item: QLayoutItem) -> None:
        self._item_list.append(item)

    def horizontalSpacing(self) -> int:
        return self._h_space

    def verticalSpacing(self) -> int:
        return self._v_space

    def count(self) -> int:
        return len(self._item_list)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._item_list):
            return self._item_list[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._item_list):
            return self._item_list.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._item_list:
            wid = item.widget()
            if wid is not None and wid.isHidden():
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        effective = rect.adjusted(left, top, -right, -bottom)
        x = effective.x()
        y = effective.y()
        line_height = 0

        for item in self._item_list:
            wid = item.widget()
            if wid is not None and wid.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_space
            if next_x - self._h_space > effective.right() and line_height > 0:
                x = effective.x()
                y = y + line_height + self._v_space
                next_x = x + hint.width() + self._h_space
                line_height = 0

            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))

            x = next_x
            line_height = max(line_height, hint.height())

        return y + line_height - rect.y() + bottom


def _pill_stylesheet(state: str, *, compact: bool = False) -> str:
    """Return high-contrast dark-theme QSS styling for unselected, manual, and auto-suggested pill states."""
    pad = "2px 7px" if compact else "3px 9px"
    pad_un = "3px 8px" if compact else "3px 9px"
    font_sz = "10.5px" if compact else "11px"
    if state == "auto":
        return (
            "QPushButton {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #2563eb);"
            "  color: #ffffff;"
            "  border: 2px solid #ddd6fe;"
            "  border-radius: 11px;"
            f"  padding: {pad};"
            f"  font-size: {font_sz};"
            "  font-weight: 700;"
            "}"
            "QPushButton:hover {"
            "  border: 2px solid #ffffff;"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d28d9, stop:1 #1d4ed8);"
            "}"
        )
    if state == "manual":
        return (
            "QPushButton {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #06b6d4);"
            "  color: #ffffff;"
            "  border: 2px solid #bae6fd;"
            "  border-radius: 11px;"
            f"  padding: {pad};"
            f"  font-size: {font_sz};"
            "  font-weight: 700;"
            "}"
            "QPushButton:hover {"
            "  border: 2px solid #ffffff;"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0369a1, stop:1 #0891b2);"
            "}"
        )
    return (
        "QPushButton {"
        "  background-color: rgba(11, 16, 30, 0.88);"
        "  color: #94a3b8;"
        "  border: 1px solid rgba(100, 116, 139, 0.42);"
        "  border-radius: 11px;"
        f"  padding: {pad_un};"
        f"  font-size: {font_sz};"
        "  font-weight: 500;"
        "}"
        "QPushButton:hover {"
        "  border: 1px solid rgba(125, 211, 252, 0.75);"
        "  color: #e2e8f0;"
        "  background-color: rgba(30, 41, 59, 0.94);"
        "}"
    )


def _domain_chip_stylesheet(active: bool, has_selection: bool) -> str:
    if active:
        return (
            "QPushButton {"
            "  background-color: rgba(14, 116, 144, 0.55);"
            "  color: #e0f2fe;"
            "  border: 1px solid #38bdf8;"
            "  border-radius: 6px;"
            "  padding: 2px 7px;"
            "  font-size: 10.5px;"
            "  font-weight: 700;"
            "}"
            "QPushButton:hover { border-color: #bae6fd; }"
        )
    if has_selection:
        return (
            "QPushButton {"
            "  background-color: rgba(30, 58, 138, 0.45);"
            "  color: #bae6fd;"
            "  border: 1px solid rgba(96, 165, 250, 0.72);"
            "  border-radius: 6px;"
            "  padding: 2px 7px;"
            "  font-size: 10.5px;"
            "  font-weight: 700;"
            "}"
            "QPushButton:hover { border-color: #7dd3fc; color: #ffffff; }"
        )
    return (
        "QPushButton {"
        "  background-color: rgba(15, 23, 42, 0.85);"
        "  color: #cbd5e1;"
        "  border: 1px solid rgba(71, 85, 105, 0.55);"
        "  border-radius: 6px;"
        "  padding: 2px 7px;"
        "  font-size: 10.5px;"
        "  font-weight: 600;"
        "}"
        "QPushButton:hover { border-color: rgba(125, 211, 252, 0.65); color: #f8fafc; }"
    )


def _node_domain_group_id(node: dict[str, object]) -> str:
    dom_id = str(node.get("domain_id") or "").strip()
    if dom_id:
        return dom_id
    slug = str(node.get("slug") or "").strip()
    if "::" in slug and node.get("axis") == "domain":
        return slug.split("::", 1)[0]
    parent_slug = str(node.get("parent_slug") or "").strip()
    if parent_slug in DOMAIN_CHIP_LABELS:
        return parent_slug
    return ""


class TaxonomyPillSelector(QWidget):
    """Compact dark-mode pill selector with Platform row, 2-tier Domain chips, Symptom, and Resolution."""

    selection_changed = Signal()
    custom_tag_delete_requested = Signal(str)

    def __init__(
        self,
        nodes: Sequence[dict[str, object]] | None = None,
        *,
        conn: Any = None,
        taxonomy_mode: str = "bundled",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._taxonomy_mode = "live_guideit" if taxonomy_mode == "live_guideit" else "bundled"
        self._nodes = self._resolve_nodes(nodes=nodes, conn=conn)
        self._nodes_by_slug: dict[str, dict[str, object]] = {
            str(n["slug"]): dict(n) for n in self._nodes if n.get("slug")
        }
        self._provenance: dict[str, str] = {}
        self._confidence: dict[str, float] = {}
        self.pill_buttons: dict[str, QPushButton] = {}
        self.delete_custom_buttons: dict[str, QPushButton] = {}
        self._pill_containers: dict[str, QWidget] = {}
        self._axis_layouts: dict[str, FlowLayout] = {}
        self.domain_chip_buttons: dict[str, QPushButton] = {}
        self._pinned_buttons: dict[str, QPushButton] = {}
        self._active_domain_id: str = ""
        self._use_two_tier_domain: bool = False
        self._current_filter: str = ""

        self._build_ui()

    @staticmethod
    def _resolve_nodes(
        *,
        nodes: Sequence[dict[str, object]] | None,
        conn: Any = None,
    ) -> list[dict[str, object]]:
        if nodes is not None:
            return [dict(n) for n in nodes]
        if conn is not None:
            try:
                loaded = list_taxonomy_nodes(conn, active_only=True)
                if loaded:
                    return loaded
            except Exception:
                pass
        return [dict(n) for n in load_taxonomy_seed().get("nodes", [])]

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(5)

        # Row 1: Legend + Filter tags… + Sync Status Badge + Clear All
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self.legend_label = QLabel("✨ Auto-suggested · ✓ Selected · Click any pill to toggle", self)
        self.legend_label.setStyleSheet("color: #94a3b8; font-size: 10.5px;")
        header_row.addWidget(self.legend_label)

        header_row.addStretch(1)

        self.filter_input = QLineEdit(self)
        self.filter_input.setPlaceholderText("Filter tags…")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.setFixedHeight(25)
        self.filter_input.setMinimumWidth(145)
        self.filter_input.setMaximumWidth(210)
        self.filter_input.setStyleSheet(
            "QLineEdit {"
            "  background-color: rgba(15, 23, 42, 0.90);"
            "  border: 1px solid rgba(56, 189, 248, 0.38);"
            "  border-radius: 5px;"
            "  color: #e2e8f0;"
            "  padding: 2px 7px;"
            "  font-size: 11px;"
            "}"
            "QLineEdit:focus { border-color: #38bdf8; }"
        )
        self.filter_input.textChanged.connect(self._apply_filter)
        header_row.addWidget(self.filter_input)

        self.sync_status_badge = QLabel(self)
        self.set_taxonomy_mode(self._taxonomy_mode)
        header_row.addWidget(self.sync_status_badge)

        self.clear_all_btn = QPushButton("Clear All", self)
        self.clear_all_btn.setProperty("cyberSkipColorButton", True)
        self.clear_all_btn.setFlat(True)
        self.clear_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_all_btn.setAutoDefault(False)
        self.clear_all_btn.setStyleSheet(
            "QPushButton { color: #7dd3fc; border: none; background: transparent; padding: 2px 5px; font-size: 10.5px; }"
            "QPushButton:hover { color: #bae6fd; text-decoration: underline; }"
        )
        self.clear_all_btn.clicked.connect(self.clear_all)
        header_row.addWidget(self.clear_all_btn)
        root.addLayout(header_row)

        # Section A: Single-Row Platform Group (5 canonical platform::* IDs directly above Domain)
        platform_nodes = [n for n in self._nodes if n.get("axis") == "platform"]
        self.platform_header_label = QLabel("Platform", self)
        self.platform_header_label.setStyleSheet(
            "color: #7dd3fc; font-weight: 700; font-size: 10.5px; margin-top: 1px;"
        )
        self.platform_row_widget = QWidget(self)
        self.platform_row_widget.setFixedHeight(32)
        self.platform_row_layout = QHBoxLayout(self.platform_row_widget)
        self.platform_row_layout.setContentsMargins(0, 0, 0, 0)
        self.platform_row_layout.setSpacing(6)

        for node in platform_nodes:
            slug = str(node["slug"])
            btn = self._create_pill_button_widget(slug, str(node.get("pill_label") or node["label"]), self.platform_row_widget, compact=True)
            self.platform_row_layout.addWidget(btn)
        self.platform_row_layout.addStretch(1)

        if platform_nodes:
            root.addWidget(self.platform_header_label)
            root.addWidget(self.platform_row_widget)
        else:
            self.platform_header_label.setVisible(False)
            self.platform_row_widget.setVisible(False)

        parent_domain_slugs = {
            str(n["parent_slug"])
            for n in self._nodes
            if n.get("axis") == "domain" and n.get("parent_slug")
        }

        # Detect whether domain nodes belong to the 9 GuideIT domains (2-tier mode) or flat injected test nodes
        guideit_domain_ids_present: list[str] = []
        for node in self._nodes:
            if node.get("axis") != "domain":
                continue
            slug = str(node["slug"])
            if slug in parent_domain_slugs:
                continue
            gid = _node_domain_group_id(node)
            if gid and gid not in guideit_domain_ids_present:
                guideit_domain_ids_present.append(gid)

        ordered_group_ids = [d for d in _DOMAIN_CHIP_ORDER if d in guideit_domain_ids_present]
        for gid in guideit_domain_ids_present:
            if gid not in ordered_group_ids:
                ordered_group_ids.append(gid)
        self._use_two_tier_domain = len(ordered_group_ids) >= 2 or any(
            gid in DOMAIN_CHIP_LABELS for gid in ordered_group_ids
        )

        # Build Domain, Symptom, Resolution sections
        self._domain_chips_container = QWidget(self)
        self._domain_chips_grid = QGridLayout(self._domain_chips_container)
        self._domain_chips_grid.setContentsMargins(0, 0, 0, 0)
        self._domain_chips_grid.setHorizontalSpacing(5)
        self._domain_chips_grid.setVerticalSpacing(3)

        self.pinned_domain_container = QWidget(self)
        self.pinned_domain_layout = FlowLayout(self.pinned_domain_container, margin=0, h_spacing=5, v_spacing=3)
        self.pinned_domain_container.setLayout(self.pinned_domain_layout)
        self.pinned_domain_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.pinned_domain_container.setVisible(False)

        for axis_key, axis_title in _AXIS_TITLES:
            axis_label = QLabel(axis_title, self)
            axis_label.setStyleSheet(
                "color: #7dd3fc; font-weight: 700; font-size: 10.5px; margin-top: 2px;"
            )
            root.addWidget(axis_label)

            if axis_key == "domain":
                root.addWidget(self.pinned_domain_container)
                if self._use_two_tier_domain:
                    for idx, dom_id in enumerate(ordered_group_ids):
                        chip_label = DOMAIN_CHIP_LABELS.get(dom_id, dom_id)
                        chip = QPushButton(chip_label, self._domain_chips_container)
                        chip.setProperty("cyberSkipColorButton", True)
                        chip.setProperty("domainChipId", dom_id)
                        chip.setCheckable(True)
                        chip.setAutoDefault(False)
                        chip.setCursor(Qt.CursorShape.PointingHandCursor)
                        chip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
                        chip.clicked.connect(lambda _checked=False, d=dom_id: self.select_domain_chip(d))
                        self.domain_chip_buttons[dom_id] = chip
                        row_i = 0 if idx < 5 else 1
                        col_i = idx if idx < 5 else idx - 5
                        self._domain_chips_grid.addWidget(chip, row_i, col_i)
                    root.addWidget(self._domain_chips_container)
                    if ordered_group_ids:
                        self._active_domain_id = ordered_group_ids[0]
                else:
                    self._domain_chips_container.setVisible(False)

            container = QWidget(self)
            flow = FlowLayout(container, margin=0, h_spacing=5, v_spacing=4)
            container.setLayout(flow)
            container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self._axis_layouts[axis_key] = flow

            axis_nodes = [n for n in self._nodes if n.get("axis") == axis_key]
            if axis_key == "domain":
                # Keep 07_macOS_Mobile_MDM::macos first inside Domain 07
                axis_nodes.sort(
                    key=lambda n: (
                        0 if str(n.get("slug")) == MACOS_SUBJECT_ID else (1 if n.get("is_general_tag") else 2),
                        int(n.get("sort_order", 0)),
                        str(n.get("slug", "")),
                    )
                )

            for node in axis_nodes:
                slug = str(node["slug"])
                if axis_key == "domain" and slug in parent_domain_slugs:
                    continue
                self._create_pill_button(slug, str(node.get("label", slug)), flow, container)

            root.addWidget(container)

        self._refresh_domain_chips()
        self._refresh_pill_visibility()

    def set_taxonomy_mode(self, mode: str) -> None:
        """Update sync badge between `'live_guideit'` (`GuideIT Sync`) and `'bundled'` (`Built-in`)."""
        self._taxonomy_mode = "live_guideit" if mode == "live_guideit" else "bundled"
        if self._taxonomy_mode == "live_guideit":
            self.sync_status_badge.setText("GuideIT Sync")
            self.sync_status_badge.setToolTip("Merged live read-only with GuideIT Master taxonomy_export.json")
            self.sync_status_badge.setStyleSheet(
                "QLabel {"
                "  background-color: rgba(16, 185, 129, 0.22);"
                "  color: #6ee7b7;"
                "  border: 1px solid rgba(52, 211, 153, 0.55);"
                "  border-radius: 9px;"
                "  padding: 1px 7px;"
                "  font-size: 9.5px;"
                "  font-weight: 700;"
                "}"
            )
        else:
            self.sync_status_badge.setText("Built-in")
            self.sync_status_badge.setToolTip("Using bundled T-Notes taxonomy baseline (5 platforms + 28 subjects)")
            self.sync_status_badge.setStyleSheet(
                "QLabel {"
                "  background-color: rgba(56, 189, 248, 0.16);"
                "  color: #7dd3fc;"
                "  border: 1px solid rgba(56, 189, 248, 0.42);"
                "  border-radius: 9px;"
                "  padding: 1px 7px;"
                "  font-size: 9.5px;"
                "  font-weight: 700;"
                "}"
            )

    def set_legend_text(self, text: str) -> None:
        """Updates the helper subtitle shown above the taxonomy pill sections."""
        self.legend_label.setText(text)

    def select_domain_chip(self, domain_id: str) -> None:
        """Switch the active domain chip and display its sub-subject pills."""
        if domain_id not in self.domain_chip_buttons:
            return
        self._active_domain_id = domain_id
        self._refresh_domain_chips()
        self._refresh_pill_visibility()

    def _display_text_for_node(self, slug: str) -> str:
        node = self._nodes_by_slug.get(slug, {})
        if self._use_two_tier_domain and node.get("axis") == "domain" and not node.get("is_custom"):
            pill_lbl = str(node.get("pill_label") or "").strip()
            if pill_lbl:
                return pill_lbl
        return str(node.get("label", slug))

    def _create_pill_button_widget(
        self,
        slug: str,
        label: str,
        parent_widget: QWidget,
        *,
        compact: bool = False,
    ) -> QPushButton:
        btn = QPushButton(label, parent_widget)
        btn.setProperty("cyberSkipColorButton", True)
        btn.setCheckable(True)
        btn.setAutoDefault(False)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda checked=False, s=slug: self._on_pill_clicked(s, checked))
        self.pill_buttons[slug] = btn
        self._pill_containers[slug] = btn
        self._sync_button_appearance(slug)
        return btn

    def has_label_in_axis(self, axis: str, label: str) -> bool:
        """Returns True if an active node in `axis` matches `label` case-insensitively."""
        norm_axis = (axis or "").strip().lower()
        norm_label = " ".join((label or "").strip().split()).lower()
        if not norm_axis or not norm_label:
            return False
        for node in self._nodes:
            if str(node.get("axis", "")).strip().lower() != norm_axis:
                continue
            existing = " ".join(str(node.get("label", "")).strip().split()).lower()
            if existing == norm_label:
                return True
        return False

    def add_custom_node(self, node: dict[str, object], *, checked: bool = True) -> QPushButton | None:
        """Appends a newly created custom tag pill into its matching category section."""
        slug = str(node.get("slug", "")).strip()
        if not slug:
            return None
        node_copy = dict(node)
        node_copy["is_custom"] = True
        self._nodes.append(node_copy)
        self._nodes_by_slug[slug] = node_copy
        btn = self._ensure_pill_button(slug)
        if btn is not None and checked:
            self.set_pill_state(slug, True, source="manual", confidence=1.0)
        self._refresh_pill_visibility()
        self._rebuild_pinned_domain_strip()
        axis = str(node_copy.get("axis", ""))
        flow = self._axis_layouts.get(axis)
        if flow is not None and flow.parentWidget() is not None:
            flow.parentWidget().updateGeometry()
        self.updateGeometry()
        return btn

    def remove_custom_node(self, slug: str) -> bool:
        """Removes a custom tag pill widget and its selection state from the selector."""
        norm_slug = (slug or "").strip()
        node = self._nodes_by_slug.get(norm_slug)
        if node is None:
            return False
        axis = str(node.get("axis", ""))
        flow = self._axis_layouts.get(axis)
        container = self._pill_containers.pop(norm_slug, None)
        if flow is not None and container is not None:
            for idx in range(flow.count()):
                item = flow.itemAt(idx)
                if item is not None and item.widget() is container:
                    flow.takeAt(idx)
                    break
        if container is not None:
            container.setParent(None)
            container.deleteLater()
        self.pill_buttons.pop(norm_slug, None)
        self.delete_custom_buttons.pop(norm_slug, None)
        self._nodes_by_slug.pop(norm_slug, None)
        self._nodes = [n for n in self._nodes if str(n.get("slug", "")) != norm_slug]
        self._provenance.pop(norm_slug, None)
        self._confidence.pop(norm_slug, None)
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        if flow is not None and flow.parentWidget() is not None:
            flow.parentWidget().updateGeometry()
        self.updateGeometry()
        self.selection_changed.emit()
        return True

    def _show_custom_pill_context_menu(self, slug: str, pos: QPoint) -> None:
        btn = self.pill_buttons.get(slug)
        node = self._nodes_by_slug.get(slug)
        if btn is None or node is None or not node.get("is_custom"):
            return
        menu = IridescentGlassMenu(parent=btn)
        act_delete = menu.addAction(f"Delete Custom Tag '{node.get('label', slug)}'")
        try:
            chosen = menu.exec(btn.mapToGlobal(pos))
        finally:
            menu.deleteLater()
        if chosen is act_delete:
            self.custom_tag_delete_requested.emit(slug)

    def _create_pill_button(
        self,
        slug: str,
        label: str,
        flow: FlowLayout,
        parent_widget: QWidget,
    ) -> QPushButton:
        if slug in self.pill_buttons:
            return self.pill_buttons[slug]
        is_custom = bool(self._nodes_by_slug.get(slug, {}).get("is_custom", False))
        btn = QPushButton(label, parent_widget)
        btn.setProperty("cyberSkipColorButton", True)
        btn.setCheckable(True)
        btn.setAutoDefault(False)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda checked=False, s=slug: self._on_pill_clicked(s, checked))
        self.pill_buttons[slug] = btn

        if is_custom:
            wrapper = QWidget(parent_widget)
            wrapper.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            row = QHBoxLayout(wrapper)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            btn.setParent(wrapper)
            row.addWidget(btn)

            del_btn = QPushButton("×", wrapper)
            del_btn.setProperty("cyberSkipColorButton", True)
            del_btn.setObjectName(f"deleteCustomTag_{slug}")
            del_btn.setAutoDefault(False)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setToolTip(f"Delete custom tag '{label}'")
            del_btn.setFixedSize(18, 20)
            del_btn.setStyleSheet(
                "QPushButton {"
                "  border-radius: 9px;"
                "  border: 1px solid rgba(248, 113, 113, 0.35);"
                "  background-color: rgba(127, 29, 29, 0.35);"
                "  color: #fca5a5;"
                "  font-weight: 700;"
                "  font-size: 10.5px;"
                "  padding: 0px;"
                "}"
                "QPushButton:hover {"
                "  background-color: rgba(220, 38, 38, 0.72);"
                "  border-color: #f87171;"
                "  color: #ffffff;"
                "}"
            )
            del_btn.clicked.connect(lambda _checked=False, s=slug: self.custom_tag_delete_requested.emit(s))
            row.addWidget(del_btn)
            self.delete_custom_buttons[slug] = del_btn
            self._pill_containers[slug] = wrapper
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, s=slug: self._show_custom_pill_context_menu(s, pos)
            )
            flow.addWidget(wrapper)
        else:
            self._pill_containers[slug] = btn
            flow.addWidget(btn)

        self._sync_button_appearance(slug)
        return btn

    def _ensure_pill_button(self, slug: str) -> QPushButton | None:
        if slug in self.pill_buttons:
            return self.pill_buttons[slug]
        node = self._nodes_by_slug.get(slug)
        if node is None:
            return None
        axis = str(node.get("axis", ""))
        if axis == "platform":
            btn = self._create_pill_button_widget(
                slug,
                str(node.get("label", slug)),
                self.platform_row_widget,
                compact=True,
            )
            self.platform_row_layout.insertWidget(max(0, self.platform_row_layout.count() - 1), btn)
            self.platform_header_label.setVisible(True)
            self.platform_row_widget.setVisible(True)
            return btn
        flow = self._axis_layouts.get(axis)
        if flow is None:
            return None
        parent_widget = flow.parentWidget() or self
        return self._create_pill_button(slug, str(node.get("label", slug)), flow, parent_widget)

    def _sync_button_appearance(self, slug: str) -> None:
        btn = self.pill_buttons.get(slug)
        if btn is None:
            return
        node = self._nodes_by_slug.get(slug, {})
        base_label = self._display_text_for_node(slug)
        full_label = str(node.get("label", slug))
        is_compact = node.get("axis") in ("platform", "domain", "symptom", "resolution")
        if not btn.isChecked():
            state = "unselected"
            btn.setText(base_label)
            btn.setToolTip(full_label)
        elif self._provenance.get(slug) == "auto":
            state = "auto"
            btn.setText(f"✦ {base_label}")
            btn.setToolTip(f"{full_label} (Auto-suggested)")
        else:
            state = "manual"
            btn.setText(f"✓ {base_label}")
            btn.setToolTip(f"{full_label} (Manual)")
        btn.setProperty("pillState", state)
        btn.setStyleSheet(_pill_stylesheet(state, compact=is_compact))

    def _on_pill_clicked(self, slug: str, checked: bool) -> None:
        if checked:
            self._provenance[slug] = "manual"
            self._confidence[slug] = 1.0
        else:
            self._provenance.pop(slug, None)
            self._confidence.pop(slug, None)
        self._sync_button_appearance(slug)
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self.selection_changed.emit()

    def _refresh_domain_chips(self) -> None:
        if not self.domain_chip_buttons:
            return
        counts: dict[str, int] = {dom_id: 0 for dom_id in self.domain_chip_buttons}
        for slug, btn in self.pill_buttons.items():
            if not btn.isChecked():
                continue
            node = self._nodes_by_slug.get(slug)
            if not node or node.get("axis") != "domain":
                continue
            gid = _node_domain_group_id(node)
            if gid in counts:
                counts[gid] += 1

        for dom_id, chip in self.domain_chip_buttons.items():
            base = DOMAIN_CHIP_LABELS.get(dom_id, dom_id)
            cnt = counts.get(dom_id, 0)
            chip.setText(f"{base} ({cnt})" if cnt > 0 else base)
            is_active = dom_id == self._active_domain_id
            chip.blockSignals(True)
            chip.setChecked(is_active)
            chip.blockSignals(False)
            chip.setStyleSheet(_domain_chip_stylesheet(is_active, cnt > 0))

    def _rebuild_pinned_domain_strip(self) -> None:
        while self.pinned_domain_layout.count() > 0:
            item = self.pinned_domain_layout.takeAt(0)
            wid = item.widget() if item is not None else None
            if wid is not None:
                wid.setParent(None)
                wid.deleteLater()
        self._pinned_buttons.clear()

        if not self._use_two_tier_domain:
            self.pinned_domain_container.setVisible(False)
            return

        selected_domain_slugs = [
            slug
            for slug, btn in self.pill_buttons.items()
            if btn.isChecked() and self._nodes_by_slug.get(slug, {}).get("axis") == "domain"
        ]
        if not selected_domain_slugs:
            self.pinned_domain_container.setVisible(False)
            return

        for slug in selected_domain_slugs:
            node = self._nodes_by_slug.get(slug, {})
            prov = self._provenance.get(slug, "manual")
            base = self._display_text_for_node(slug)
            pbtn = QPushButton(
                f"✦ {base}" if prov == "auto" else f"✓ {base}",
                self.pinned_domain_container,
            )
            pbtn.setProperty("cyberSkipColorButton", True)
            pbtn.setProperty("pinnedSlug", slug)
            pbtn.setProperty("pillState", prov)
            pbtn.setCheckable(True)
            pbtn.setChecked(True)
            pbtn.setAutoDefault(False)
            pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            pbtn.setToolTip(f"{node.get('label', slug)} — Click to toggle")
            pbtn.setStyleSheet(_pill_stylesheet(prov, compact=True))
            pbtn.clicked.connect(lambda _c=False, s=slug: self._on_pinned_pill_clicked(s))
            self._pinned_buttons[slug] = pbtn
            self.pinned_domain_layout.addWidget(pbtn)

        self.pinned_domain_container.setVisible(True)
        self.pinned_domain_container.updateGeometry()

    def _on_pinned_pill_clicked(self, slug: str) -> None:
        btn = self.pill_buttons.get(slug)
        if btn is not None:
            btn.click()

    def _apply_filter(self, query: str) -> None:
        self._current_filter = (query or "").strip()
        self._refresh_pill_visibility()

    def _refresh_pill_visibility(self) -> None:
        q = self._current_filter
        if q:
            matched_nodes = filter_tags_by_query(self._nodes, q)
            matched_slugs = {str(n.get("slug", "")) for n in matched_nodes}
        else:
            matched_slugs = set(self._nodes_by_slug.keys())

        for slug, widget in self._pill_containers.items():
            node = self._nodes_by_slug.get(slug, {})
            axis = str(node.get("axis", ""))
            if q:
                visible = slug in matched_slugs
            elif axis == "domain" and self._use_two_tier_domain and not node.get("is_custom"):
                gid = _node_domain_group_id(node)
                visible = gid == self._active_domain_id
            else:
                visible = True
            widget.setVisible(visible)

        for flow in self._axis_layouts.values():
            parent = flow.parentWidget()
            if parent is not None:
                flow.invalidate()
                parent.updateGeometry()
        self.updateGeometry()

    def set_pill_state(
        self,
        slug: str,
        checked: bool,
        *,
        source: str = "manual",
        confidence: float = 1.0,
    ) -> bool:
        """Programmatically set a pill checked/unchecked with explicit provenance."""
        btn = self._ensure_pill_button(slug)
        if btn is None:
            return False
        btn.blockSignals(True)
        btn.setChecked(bool(checked))
        btn.blockSignals(False)
        if checked:
            self._provenance[slug] = "auto" if source == "auto" else "manual"
            self._confidence[slug] = max(0.0, min(1.0, float(confidence)))
        else:
            self._provenance.pop(slug, None)
            self._confidence.pop(slug, None)
        self._sync_button_appearance(slug)
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self.selection_changed.emit()
        return True

    def clear_all(self) -> None:
        """Uncheck all pills across Platform, Domain, Symptom, and Resolution."""
        self._provenance.clear()
        self._confidence.clear()
        for slug, btn in self.pill_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
            self._sync_button_appearance(slug)
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self.selection_changed.emit()

    def set_auto_suggestions(
        self,
        suggestions: dict[str, Sequence[dict[str, object]]],
        *,
        clear_existing: bool = True,
        max_per_axis: int | None = None,
    ) -> None:
        """Pre-select suggested tags as source='auto' across Platform, Domain, Symptom, Resolution."""
        if clear_existing:
            self.clear_all()

        first_domain_group = ""
        for axis_key in _SUGGESTION_AXES:
            axis_items = suggestions.get(axis_key) or ()
            limit = max_per_axis
            if axis_key == "platform" and limit is not None:
                limit = max(2, limit)
            applied = 0
            for item in axis_items:
                slug = str(item.get("slug", "")).strip()
                if not slug or slug not in self.pill_buttons:
                    continue
                if limit is not None and applied >= limit:
                    break
                btn = self.pill_buttons[slug]
                if not clear_existing and btn.isChecked() and self._provenance.get(slug) == "manual":
                    applied += 1
                    continue
                conf = float(item.get("confidence", 0.7))
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
                self._provenance[slug] = "auto"
                self._confidence[slug] = max(0.0, min(1.0, conf))
                self._sync_button_appearance(slug)
                if axis_key == "domain" and not first_domain_group:
                    first_domain_group = _node_domain_group_id(self._nodes_by_slug.get(slug, {}))
                applied += 1

        if first_domain_group and first_domain_group in self.domain_chip_buttons:
            self._active_domain_id = first_domain_group
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self._refresh_pill_visibility()
        self.selection_changed.emit()

    def set_saved_tags(self, saved_tags: Iterable[dict[str, object] | str]) -> None:
        """Pre-select saved tags from SQLite (preserving 'auto' vs 'manual' provenance)."""
        self.clear_all()
        first_domain_group = ""
        for entry in saved_tags:
            if isinstance(entry, str):
                slug = entry.strip()
                source = "manual"
                confidence = 1.0
            else:
                slug = str(entry.get("slug", "")).strip()
                raw_source = str(entry.get("source", "manual")).strip().lower()
                source = "auto" if raw_source == "auto" else "manual"
                confidence = float(entry.get("confidence", 1.0))
            if not slug:
                continue
            btn = self._ensure_pill_button(slug)
            if btn is None:
                continue
            btn.blockSignals(True)
            btn.setChecked(True)
            btn.blockSignals(False)
            self._provenance[slug] = source
            self._confidence[slug] = max(0.0, min(1.0, confidence))
            self._sync_button_appearance(slug)
            if not first_domain_group and self._nodes_by_slug.get(slug, {}).get("axis") == "domain":
                first_domain_group = _node_domain_group_id(self._nodes_by_slug.get(slug, {}))

        if first_domain_group and first_domain_group in self.domain_chip_buttons:
            self._active_domain_id = first_domain_group
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self._refresh_pill_visibility()
        self.selection_changed.emit()

    def set_initial_state(
        self,
        saved_tag_ids: Iterable[str],
        suggested_tag_ids: Iterable[str] = (),
    ) -> None:
        """Populate picker with saved tags (`✓ Selected`) and non-overlapping suggestions (`✦ Auto-suggested`)."""
        self.clear_all()
        saved_seen: set[str] = set()
        first_domain_group = ""

        for raw_id in saved_tag_ids:
            slug = str(raw_id or "").strip()
            if not slug or slug in saved_seen:
                continue
            saved_seen.add(slug)
            btn = self._ensure_pill_button(slug)
            if btn is None:
                continue
            btn.blockSignals(True)
            btn.setChecked(True)
            btn.blockSignals(False)
            self._provenance[slug] = "manual"
            self._confidence[slug] = 1.0
            self._sync_button_appearance(slug)
            if not first_domain_group and self._nodes_by_slug.get(slug, {}).get("axis") == "domain":
                first_domain_group = _node_domain_group_id(self._nodes_by_slug.get(slug, {}))

        for raw_id in suggested_tag_ids:
            slug = str(raw_id or "").strip()
            if not slug or slug in saved_seen:
                continue
            btn = self.pill_buttons.get(slug)
            if btn is None:
                continue
            btn.blockSignals(True)
            btn.setChecked(True)
            btn.blockSignals(False)
            self._provenance[slug] = "auto"
            self._confidence[slug] = 0.8
            self._sync_button_appearance(slug)
            if not first_domain_group and self._nodes_by_slug.get(slug, {}).get("axis") == "domain":
                first_domain_group = _node_domain_group_id(self._nodes_by_slug.get(slug, {}))

        if first_domain_group and first_domain_group in self.domain_chip_buttons:
            self._active_domain_id = first_domain_group
        self._refresh_domain_chips()
        self._rebuild_pinned_domain_strip()
        self._refresh_pill_visibility()
        self.selection_changed.emit()

    def selected_tag_ids(self) -> list[str]:
        """Return currently selected canonical tag IDs across all axes."""
        return self.selected_slugs()

    def clear_selection(self) -> None:
        """Clear every selected tag and reset provenance state."""
        self.clear_all()

    def selected_slugs(self) -> list[str]:
        """Return currently checked taxonomy slugs."""
        return [slug for slug, btn in self.pill_buttons.items() if btn.isChecked()]

    def selected_platform_slugs(self) -> list[str]:
        """Return currently checked `platform::*` IDs."""
        return [
            slug
            for slug in self.selected_slugs()
            if self._nodes_by_slug.get(slug, {}).get("axis") == "platform"
        ]

    def selected_domain_slugs(self) -> list[str]:
        """Return currently checked domain/subject IDs."""
        return [
            slug
            for slug in self.selected_slugs()
            if self._nodes_by_slug.get(slug, {}).get("axis") == "domain"
        ]

    def selected_assignments(self) -> list[dict[str, object]]:
        """Return checked tags paired with provenance ('auto' or 'manual') and confidence."""
        return [
            {
                "slug": slug,
                "source": self._provenance.get(slug, "manual"),
                "confidence": self._confidence.get(slug, 1.0),
            }
            for slug in self.selected_slugs()
        ]


def __getattr__(name: str):
    if name in ("ArchiveTaxonomyDialog", "EditTicketTaxonomyDialog"):
        from src.ui.dialogs import archive_taxonomy_dialog as _dlg_mod

        return getattr(_dlg_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "FlowLayout",
    "TaxonomyPillSelector",
    "persist_taxonomy_assignments",
]
