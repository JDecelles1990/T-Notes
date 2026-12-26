"""Cyber Neon Aurora dialog for adding contract-validated custom M365 PowerShell (.ps1) scripts."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Literal, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.m365_custom_script_validator import (
    ContractValidationResult,
    CustomM365ScriptMeta,
    OFFICIAL_M365_OPERATION_CATEGORIES,
    PROVIDER_LABELS,
    VALID_TARGET_TYPES,
    slugify_script_id,
    validate_custom_m365_ps1,
)
from src.services.m365_custom_script_service import M365CustomScriptService
from src.services.m365_execution_service import LIVE_PILOT_SCRIPT_IDS
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars


def _make_mono_font(point_size: int = 9) -> QFont:
    font = QFont("Consolas", point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class AddM365ScriptDialog(QDialog):
    """Modal dialog to import/paste, contract-validate, and save a custom read-only `.ps1` script."""

    def __init__(
        self,
        custom_script_service: M365CustomScriptService,
        parent: Optional[QWidget] = None,
        *,
        initial_category_id: Optional[str] = None,
        status_callback: Optional[Callable[[str, int], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.custom_script_service = custom_script_service
        self._status_callback = status_callback
        self._script_id_manually_edited = False
        self._last_validation: Optional[ContractValidationResult] = None
        self.saved_script: Optional[CustomM365ScriptMeta] = None

        self.setObjectName("addM365ScriptDialog")
        self.setWindowTitle("Add Contract-Validated M365 PowerShell Script (.ps1)")
        self.setMinimumSize(760, 620)
        self.resize(860, 700)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(6)

        self.category_combo = QComboBox(self)
        self.category_combo.setObjectName("customScriptCategoryCombo")
        self.category_combo.setAccessibleName("Target M365 category")
        selected_idx = 0
        for idx, (cat_id, label, icon) in enumerate(OFFICIAL_M365_OPERATION_CATEGORIES):
            self.category_combo.addItem(f"{icon} {label}", cat_id)
            if initial_category_id and cat_id == initial_category_id:
                selected_idx = idx
        self.category_combo.setCurrentIndex(selected_idx)
        form.addRow("Category:", self.category_combo)

        self.display_name_input = QLineEdit(self)
        self.display_name_input.setObjectName("customScriptDisplayName")
        self.display_name_input.setPlaceholderText("e.g., Check Guest Expiration Status")
        self.display_name_input.textChanged.connect(self._on_display_name_changed)
        form.addRow("Display Name:", self.display_name_input)

        self.script_id_input = QLineEdit(self)
        self.script_id_input.setObjectName("customScriptIdInput")
        self.script_id_input.setPlaceholderText("Auto-generated ASCII slug (editable)")
        self.script_id_input.textEdited.connect(self._on_script_id_edited)
        form.addRow("Script ID:", self.script_id_input)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        self.provider_combo = QComboBox(self)
        self.provider_combo.setObjectName("customScriptProviderCombo")
        for key in ("graph", "exo"):
            self.provider_combo.addItem(PROVIDER_LABELS[key], key)
        self.provider_combo.currentIndexChanged.connect(self._invalidate_preflight)
        meta_row.addWidget(self.provider_combo, 1)

        meta_row.addWidget(QLabel("Target Type:", self))
        self.target_type_combo = QComboBox(self)
        self.target_type_combo.setObjectName("customScriptTargetTypeCombo")
        for tkey, tlabel in VALID_TARGET_TYPES:
            self.target_type_combo.addItem(tlabel, tkey)
        meta_row.addWidget(self.target_type_combo, 1)
        form.addRow("Provider:", meta_row)

        self.description_input = QLineEdit(self)
        self.description_input.setObjectName("customScriptDescription")
        self.description_input.setPlaceholderText("Concise description of what this read-only diagnostic checks")
        form.addRow("Description:", self.description_input)

        root.addLayout(form)

        # Script source toolbar + editor
        src_bar = QHBoxLayout()
        lbl_src = QLabel("PowerShell 7 Script Source (UTF-8, read_only, Callable ABI v1):", self)
        lbl_src.setStyleSheet("font-weight: 600; color: #7dd3fc;")
        src_bar.addWidget(lbl_src, 1)
        self.btn_import_file = QPushButton("📂 Import .ps1 File", self)
        self.btn_import_file.setObjectName("btnImportCustomPs1")
        self.btn_import_file.clicked.connect(self.import_ps1_file)
        src_bar.addWidget(self.btn_import_file)
        root.addLayout(src_bar)

        self.script_editor = QPlainTextEdit(self)
        self.script_editor.setObjectName("customScriptEditor")
        self.script_editor.setAccessibleName("Custom PowerShell script editor")
        self.script_editor.setFont(_make_mono_font(9))
        self.script_editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.script_editor.setPlaceholderText(
            "Paste or import a contract-compliant read-only PowerShell 7 (.ps1) script..."
        )
        install_iridescent_scrollbars(
            self.script_editor,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.script_editor.textChanged.connect(self._invalidate_preflight)
        root.addWidget(self.script_editor, 2)

        # Live Contract Pre-Flight Panel
        preflight_bar = QHBoxLayout()
        self.btn_validate = QPushButton("🛡️ Validate Contract", self)
        self.btn_validate.setObjectName("btnValidateCustomPs1")
        self.btn_validate.clicked.connect(self.validate_current_script)
        preflight_bar.addWidget(self.btn_validate)

        self.validation_status_label = QLabel(
            "Click 'Validate Contract' to run static safety & ABI v1 checks.",
            self,
        )
        self.validation_status_label.setObjectName("customScriptValidationStatus")
        self.validation_status_label.setStyleSheet("color: #94a3b8; font-weight: 600;")
        self.validation_status_label.setWordWrap(True)
        preflight_bar.addWidget(self.validation_status_label, 1)
        root.addLayout(preflight_bar)

        self.validation_diagnostics = QPlainTextEdit(self)
        self.validation_diagnostics.setObjectName("customScriptValidationDiagnostics")
        self.validation_diagnostics.setReadOnly(True)
        self.validation_diagnostics.setFont(_make_mono_font(9))
        self.validation_diagnostics.setMaximumHeight(110)
        self.validation_diagnostics.setPlaceholderText("Validation diagnostics will appear here.")
        install_iridescent_scrollbars(
            self.validation_diagnostics,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        root.addWidget(self.validation_diagnostics)

        # Bottom action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("💾 Save Script", self)
        self.btn_save.setObjectName("btnSaveCustomPs1")
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self.save_script)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        install_cyber_popup_chrome(self)

    def _existing_reserved_ids(self) -> set[str]:
        existing = {s.script_id for s in self.custom_script_service.list_scripts()}
        existing |= set(LIVE_PILOT_SCRIPT_IDS)
        return existing

    def _on_display_name_changed(self, text: str) -> None:
        if not self._script_id_manually_edited:
            slug = slugify_script_id(text, self._existing_reserved_ids()) if text.strip() else ""
            self.script_id_input.blockSignals(True)
            self.script_id_input.setText(slug)
            self.script_id_input.blockSignals(False)
        self._sync_save_enabled()

    def _on_script_id_edited(self, _text: str) -> None:
        self._script_id_manually_edited = True

    def _invalidate_preflight(self) -> None:
        self._last_validation = None
        self.btn_save.setEnabled(False)

    def _sync_save_enabled(self) -> None:
        ok = (
            self._last_validation is not None
            and self._last_validation.is_valid
            and bool(self.display_name_input.text().strip())
        )
        self.btn_save.setEnabled(ok)

    def import_ps1_file(self) -> Optional[Path]:
        file_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import PowerShell 7 Script",
            "",
            "PowerShell Scripts (*.ps1);;All Files (*)",
        )
        if not file_str:
            return None
        path = Path(file_str)
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.warning(
                self,
                "Import Failed",
                f"Could not read '{path.name}' as UTF-8 text:\n{exc}",
            )
            return None
        if not self.display_name_input.text().strip():
            self.display_name_input.setText(path.stem.replace("-", " ").replace("_", " ").strip())
        self.script_editor.setPlainText(content)
        self.validate_current_script()
        return path

    def validate_current_script(self) -> ContractValidationResult:
        provider_val = self.provider_combo.currentData()
        provider: Literal["graph", "exo"] = "exo" if provider_val == "exo" else "graph"
        content = self.script_editor.toPlainText()
        result = validate_custom_m365_ps1(content, provider=provider)
        self._last_validation = result

        lines: list[str] = []
        for issue in result.issues:
            prefix = "ERROR" if issue.severity == "error" else "WARN"
            loc = f"Line {issue.line_number}: " if issue.line_number is not None else ""
            lines.append(f"[{prefix}] {issue.code} — {loc}{issue.message}")

        if result.is_valid:
            warn_cnt = sum(1 for i in result.issues if i.severity == "warning")
            warn_note = f" ({warn_cnt} warning(s))" if warn_cnt else ""
            self.validation_status_label.setText(
                f"✓ Contract Compliant{warn_note} (SHA-256: {result.sha256[:12]}…)"
            )
            self.validation_status_label.setStyleSheet("color: #4ade80; font-weight: 700;")
            self.validation_diagnostics.setPlainText(
                "\n".join(lines) if lines else "No errors or warnings detected."
            )
        else:
            err_cnt = sum(1 for i in result.issues if i.severity == "error")
            self.validation_status_label.setText(
                f"✕ Contract Violation — {err_cnt} error(s) must be fixed before saving."
            )
            self.validation_status_label.setStyleSheet("color: #f87171; font-weight: 700;")
            self.validation_diagnostics.setPlainText("\n".join(lines))

        self._sync_save_enabled()
        return result

    def save_script(self) -> Optional[CustomM365ScriptMeta]:
        result = self.validate_current_script()
        if not result.is_valid:
            return None

        display_name = self.display_name_input.text().strip()
        if not display_name:
            self.validation_status_label.setText("✕ Display Name is required.")
            self.validation_status_label.setStyleSheet("color: #f87171; font-weight: 700;")
            return None

        category_id = str(self.category_combo.currentData())
        provider_val = self.provider_combo.currentData()
        provider: Literal["graph", "exo"] = "exo" if provider_val == "exo" else "graph"
        target_type = str(self.target_type_combo.currentData() or "user")
        description = self.description_input.text().strip()
        raw_script_id = self.script_id_input.text().strip() or None

        meta, save_result = self.custom_script_service.add_custom_script(
            display_name=display_name,
            category_id=category_id,
            provider=provider,
            target_type=target_type,
            description=description,
            script_content=self.script_editor.toPlainText(),
            script_id=raw_script_id,
            reserved_ids=set(LIVE_PILOT_SCRIPT_IDS),
        )
        if meta is None or not save_result.is_valid:
            lines = [
                f"[{'ERROR' if i.severity == 'error' else 'WARN'}] {i.code}: {i.message}"
                for i in save_result.issues
            ]
            self.validation_diagnostics.setPlainText("\n".join(lines))
            self.validation_status_label.setText("✕ Could not save script — contract check failed.")
            self.validation_status_label.setStyleSheet("color: #f87171; font-weight: 700;")
            return None

        self.saved_script = meta
        if callable(self._status_callback):
            try:
                self._status_callback(
                    f"Added custom M365 script '{meta.display_name}' to {category_id}.",
                    4500,
                )
            except Exception:
                pass
        self.accept()
        return meta
