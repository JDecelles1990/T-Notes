"""Dark Cyber Neon dry-run CSV import preview dialog for MSP Company Directory."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.config import DEFAULT_EXPORT_DIR
from src.core.company_csv_importer import (
    CANONICAL_EXPORT_COLUMNS,
    FIELD_LABELS,
    CsvImportPlan,
    ParsedCsvData,
    parse_company_csv_bytes,
    parse_company_csv_file,
    plan_company_csv_import,
)
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.neon_scrollbar import install_neon_scrollbars


class CompanyCsvImportDialog(QDialog):
    """Modal dry-run preview & column mapping dialog for MSP CSV bulk imports."""

    def __init__(
        self,
        company_service: Any,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.company_service = company_service
        self.parsed_csv: Optional[ParsedCsvData] = None
        self.current_plan: Optional[CsvImportPlan] = None
        self.import_summary: Optional[dict[str, int]] = None
        self.mapping_combos: dict[str, QComboBox] = {}
        self._populating_combos: bool = False

        self.setWindowTitle("Import MSP Companies from CSV (Dry-Run Preview)")
        self.setMinimumSize(820, 620)
        self.resize(920, 680)
        self.setModal(True)

        self.setStyleSheet(
            """
            QDialog {
                background-color: #0b101b;
                color: #e2e8f0;
            }
            QFrame#csvCard {
                background-color: #0e1422;
                border: 1px solid #24324d;
                border-radius: 6px;
            }
            QLabel#lblCsvSection {
                color: #7dd3fc;
                font-size: 9.5pt;
                font-weight: 700;
                background: transparent;
            }
            QLabel#lblSecretNotice {
                color: #fcd34d;
                background-color: rgba(245, 158, 11, 0.14);
                border: 1px solid rgba(251, 191, 36, 0.45);
                border-radius: 5px;
                padding: 6px 9px;
                font-size: 8.5pt;
                font-weight: 600;
            }
            QLineEdit, QComboBox {
                background-color: #111a2d;
                color: #e2e8f0;
                border: 1px solid #24324d;
                border-radius: 5px;
                padding: 4px 8px;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: #38bdf8;
            }
            QScrollArea#csvMapScroll {
                background-color: #0b101b;
                border: 1px solid #1e293b;
                border-radius: 5px;
            }
            QWidget#csvMapContent {
                background-color: #0b101b;
            }
            QTableWidget#tblCsvPreview {
                background-color: #0b101b;
                color: #e2e8f0;
                border: 1px solid #1e293b;
                border-radius: 5px;
                gridline-color: #1e293b;
                selection-background-color: rgba(56, 189, 248, 0.22);
            }
            QHeaderView::section {
                background-color: #111a2d;
                color: #93c5fd;
                border: 1px solid #1e293b;
                padding: 5px 8px;
                font-weight: 700;
            }
            """
        )

        self._setup_ui()
        install_cyber_popup_chrome(self, icon="📥")

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # 1. File Picker & Preset Strip
        file_card = QFrame(self)
        file_card.setObjectName("csvCard")
        file_vbox = QVBoxLayout(file_card)
        file_vbox.setContentsMargins(10, 10, 10, 10)
        file_vbox.setSpacing(6)

        pick_row = QHBoxLayout()
        pick_row.setSpacing(8)
        self.txt_file_path = QLineEdit(file_card)
        self.txt_file_path.setReadOnly(True)
        self.txt_file_path.setPlaceholderText("Select an MSP CSV export (CIPP, NinjaRMM, HaloPSA, or T-Notes backup)...")
        pick_row.addWidget(self.txt_file_path, 1)

        self.btn_browse = QPushButton("📂 Choose CSV File...", file_card)
        self.btn_browse.clicked.connect(self._on_browse_clicked)
        pick_row.addWidget(self.btn_browse)
        file_vbox.addLayout(pick_row)

        self.lbl_file_meta = QLabel("No CSV loaded yet.", file_card)
        self.lbl_file_meta.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-weight: 600;")
        file_vbox.addWidget(self.lbl_file_meta)

        self.lbl_secret_notice = QLabel("", file_card)
        self.lbl_secret_notice.setObjectName("lblSecretNotice")
        self.lbl_secret_notice.setWordWrap(True)
        self.lbl_secret_notice.setVisible(False)
        file_vbox.addWidget(self.lbl_secret_notice)
        root.addWidget(file_card)

        # 2. Column Mapping Grid
        map_card = QFrame(self)
        map_card.setObjectName("csvCard")
        map_vbox = QVBoxLayout(map_card)
        map_vbox.setContentsMargins(10, 8, 10, 10)
        map_vbox.setSpacing(6)

        lbl_map = QLabel("Column Mapping (auto-detected — adjust any field to live-update preview)", map_card)
        lbl_map.setObjectName("lblCsvSection")
        map_vbox.addWidget(lbl_map)

        scroll = QScrollArea(map_card)
        scroll.setObjectName("csvMapScroll")
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(140)
        scroll.setMaximumHeight(195)
        install_neon_scrollbars(
            scroll,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )

        map_inner = QWidget(scroll)
        map_inner.setObjectName("csvMapContent")
        grid = QGridLayout(map_inner)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)

        for idx, field_key in enumerate(CANONICAL_EXPORT_COLUMNS):
            row_idx = idx // 2
            col_offset = (idx % 2) * 2
            lbl = QLabel(f"{FIELD_LABELS.get(field_key, field_key)}:", map_inner)
            lbl.setStyleSheet("color: #cbd5e1; font-size: 8.5pt;")
            cmb = QComboBox(map_inner)
            cmb.addItem("— Ignore —", "")
            cmb.currentIndexChanged.connect(self._on_mapping_changed)
            self.mapping_combos[field_key] = cmb
            grid.addWidget(lbl, row_idx, col_offset)
            grid.addWidget(cmb, row_idx, col_offset + 1)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        scroll.setWidget(map_inner)
        map_vbox.addWidget(scroll)
        root.addWidget(map_card)

        # 3. Duplicate Policy Toggle + Summary Strip
        policy_card = QFrame(self)
        policy_card.setObjectName("csvCard")
        policy_row = QHBoxLayout(policy_card)
        policy_row.setContentsMargins(10, 8, 10, 8)
        policy_row.setSpacing(14)

        lbl_pol = QLabel("Duplicate Policy:", policy_card)
        lbl_pol.setObjectName("lblCsvSection")
        policy_row.addWidget(lbl_pol)

        self.rb_merge = QRadioButton(
            "Merge non-empty fields (Recommended — preserves existing notes)",
            policy_card,
        )
        self.rb_skip = QRadioButton("Skip existing companies", policy_card)
        self.rb_merge.setChecked(True)
        self._policy_group = QButtonGroup(self)
        self._policy_group.addButton(self.rb_merge)
        self._policy_group.addButton(self.rb_skip)
        self.rb_merge.toggled.connect(lambda _checked: self.recompute_preview())
        policy_row.addWidget(self.rb_merge)
        policy_row.addWidget(self.rb_skip)
        policy_row.addStretch()

        self.lbl_summary = QLabel("Create: 0 | Merge: 0 | Skip: 0", policy_card)
        self.lbl_summary.setStyleSheet("color: #7dd3fc; font-weight: 700; font-size: 9pt;")
        policy_row.addWidget(self.lbl_summary)
        root.addWidget(policy_card)

        # 4. Dry-Run Preview Table
        self.tbl_preview = QTableWidget(0, 5, self)
        self.tbl_preview.setObjectName("tblCsvPreview")
        self.tbl_preview.setHorizontalHeaderLabels(
            ["Action", "Company Name", "Primary Domain", "Tenant ID", "Details / Fields to Update"]
        )
        self.tbl_preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_preview.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_preview.verticalHeader().setVisible(False)
        hdr = self.tbl_preview.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        install_neon_scrollbars(
            self.tbl_preview,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        root.addWidget(self.tbl_preview, 1)

        # 5. Error & Footer Buttons
        self.lbl_error = QLabel("", self)
        self.lbl_error.setStyleSheet("color: #fca5a5; font-weight: 600;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        root.addWidget(self.lbl_error)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton("Import 0 Companies", self)
        self.btn_confirm.setDefault(True)
        self.btn_confirm.setEnabled(False)
        self.btn_confirm.clicked.connect(self._on_confirm_clicked)
        btn_row.addWidget(self.btn_confirm)
        root.addLayout(btn_row)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show

            animate_dialog_show(self)

    def _on_browse_clicked(self) -> None:
        start_dir = str(DEFAULT_EXPORT_DIR if DEFAULT_EXPORT_DIR.exists() else Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select MSP Company CSV File",
            start_dir,
            "CSV Files (*.csv);;All Files (*)",
        )
        if file_path:
            self.load_csv_file(file_path)

    def load_csv_file(self, path: Path | str) -> bool:
        """Read and parse a CSV file from disk into the dry-run preview."""
        file_path = Path(path)
        try:
            raw_bytes = file_path.read_bytes()
        except OSError as exc:
            self._show_error(f"Could not read CSV file: {exc}")
            return False
        return self.load_csv_bytes(raw_bytes, source_label=str(file_path))

    def load_csv_bytes(self, raw_bytes: bytes, source_label: str = "") -> bool:
        """Parse raw CSV bytes, populate mapping dropdowns, and compute dry-run preview."""
        self._hide_error()
        try:
            parsed = parse_company_csv_bytes(raw_bytes)
        except Exception as exc:
            self._show_error(f"Failed to parse CSV: {exc}")
            return False

        self.parsed_csv = parsed
        if source_label:
            self.txt_file_path.setText(source_label)

        delim_label = "semicolon (;)" if parsed.delimiter == ";" else "comma (,)"
        self.lbl_file_meta.setText(
            f"Preset: {parsed.detected_preset} • Encoding: {parsed.encoding} • "
            f"Delimiter: {delim_label} • Rows: {len(parsed.rows)}"
        )

        if parsed.blocked_secret_columns:
            cols = ", ".join(parsed.blocked_secret_columns)
            self.lbl_secret_notice.setText(
                f"Security Notice: Excluded {len(parsed.blocked_secret_columns)} secret-like column(s) "
                f"so credentials are never stored in techpad.db: {cols}"
            )
            self.lbl_secret_notice.setVisible(True)
        else:
            self.lbl_secret_notice.clear()
            self.lbl_secret_notice.setVisible(False)

        self._populate_mapping_combos(parsed)
        self.recompute_preview()
        return True

    def _populate_mapping_combos(self, parsed: ParsedCsvData) -> None:
        blocked = set(parsed.blocked_secret_columns)
        usable_headers = [h for h in parsed.headers if h not in blocked]

        self._populating_combos = True
        try:
            for field_key, cmb in self.mapping_combos.items():
                cmb.clear()
                cmb.addItem("— Ignore —", "")
                for header in usable_headers:
                    cmb.addItem(header, header)
                mapped_header = parsed.suggested_mapping.get(field_key, "")
                idx = cmb.findData(mapped_header)
                cmb.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._populating_combos = False

    def _on_mapping_changed(self, _index: int) -> None:
        if not self._populating_combos and self.parsed_csv is not None:
            self.recompute_preview()

    def current_mapping(self) -> dict[str, str]:
        """Returns the active {canonical_field: csv_header} mapping selected in the UI."""
        mapping: dict[str, str] = {}
        for field_key, cmb in self.mapping_combos.items():
            chosen = str(cmb.currentData() or "").strip()
            if chosen:
                mapping[field_key] = chosen
        return mapping

    def current_policy(self) -> str:
        """Returns 'merge_non_empty' or 'skip_existing' based on the active radio button."""
        return "skip_existing" if self.rb_skip.isChecked() else "merge_non_empty"

    def recompute_preview(self) -> Optional[CsvImportPlan]:
        """Re-runs the pure-Python dry-run planner and refreshes the preview table."""
        if self.parsed_csv is None:
            return None
        self._hide_error()
        existing = (
            self.company_service.list_companies()
            if self.company_service is not None
            else []
        )
        plan = plan_company_csv_import(
            self.parsed_csv,
            existing,
            mapping=self.current_mapping(),
            policy=self.current_policy(),
        )
        self.current_plan = plan
        self._render_plan(plan)
        return plan

    def _render_plan(self, plan: CsvImportPlan) -> None:
        n_create = len(plan.to_create)
        n_update = len(plan.to_update)
        n_skip = len(plan.skipped_rows)
        self.lbl_summary.setText(f"Create: {n_create} | Merge: {n_update} | Skip: {n_skip}")

        actionable = n_create + n_update
        self.btn_confirm.setText(f"Import {actionable} {'Company' if actionable == 1 else 'Companies'}")
        self.btn_confirm.setEnabled(actionable > 0)

        entries: list[tuple[int, str, QColor, str, str, str, str]] = []
        for c in plan.to_create:
            entries.append(
                (
                    c.row_number,
                    "+ Create",
                    QColor("#4ade80"),
                    c.display_name,
                    c.primary_domain,
                    c.tenant_id,
                    "New company profile",
                )
            )
        for u in plan.to_update:
            fields_desc = ", ".join(u.updated_field_names)
            entries.append(
                (
                    u.row_number,
                    "↻ Merge",
                    QColor("#38bdf8"),
                    u.display_name,
                    u.primary_domain,
                    u.tenant_id,
                    f"Fill blank: {fields_desc}",
                )
            )
        for s in plan.skipped_rows:
            entries.append(
                (
                    s.row_number,
                    "⊘ Skip",
                    QColor("#94a3b8"),
                    s.display_name or f"(Row {s.row_number})",
                    s.primary_domain,
                    s.tenant_id,
                    s.reason,
                )
            )
        entries.sort(key=lambda item: item[0])

        self.tbl_preview.setRowCount(len(entries))
        for row_idx, (_rn, badge, color, name, domain, tid, detail) in enumerate(entries):
            act_item = QTableWidgetItem(badge)
            act_item.setForeground(QBrush(color))
            self.tbl_preview.setItem(row_idx, 0, act_item)
            self.tbl_preview.setItem(row_idx, 1, QTableWidgetItem(name))
            self.tbl_preview.setItem(row_idx, 2, QTableWidgetItem(domain))
            self.tbl_preview.setItem(row_idx, 3, QTableWidgetItem(tid))
            self.tbl_preview.setItem(row_idx, 4, QTableWidgetItem(detail))

    def _on_confirm_clicked(self) -> None:
        if self.company_service is None or self.current_plan is None:
            return
        try:
            self.import_summary = self.company_service.apply_csv_import_plan(self.current_plan)
        except Exception as exc:
            self._show_error(f"Import failed (no changes saved): {exc}")
            return
        self.accept()

    def _show_error(self, msg: str) -> None:
        self.lbl_error.setText(msg)
        self.lbl_error.setVisible(True)

    def _hide_error(self) -> None:
        self.lbl_error.clear()
        self.lbl_error.setVisible(False)
