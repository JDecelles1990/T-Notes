"""Cyber Neon Aurora dialog for editing the M365 PowerShell Skill with full version history."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid as qt_is_valid

from src.core.m365_custom_script_validator import compute_skill_unified_diff
from src.services.m365_skill_service import M365SkillService, SkillVersion
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars


def _make_mono_font(point_size: int = 10) -> QFont:
    font = QFont("Consolas", point_size)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class M365SkillEditorDialog(QDialog):
    """Side-by-side editor + immutable version history / unified diff dialog for SKILL.md."""

    def __init__(
        self,
        skill_service: M365SkillService,
        parent: Optional[QWidget] = None,
        *,
        status_callback: Optional[Callable[[str, int], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.skill_service = skill_service
        self._status_callback = status_callback
        self._active_version: Optional[SkillVersion] = None
        self._versions_by_number: dict[int, SkillVersion] = {}
        self._editor_dirty = False
        self._unsubscribed = False

        self.setObjectName("m365SkillEditorDialog")
        self.setWindowTitle("M365 PowerShell Skill Editor & Version History")
        self.setMinimumSize(880, 580)
        self.resize(1040, 660)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)

        # Left Pane: Active Skill Editor
        left = QWidget(self.splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(6)

        header_row = QHBoxLayout()
        self.lbl_active_version = QLabel("Active Skill: —", left)
        self.lbl_active_version.setStyleSheet("font-weight: 700; font-size: 10.5pt; color: #7dd3fc;")
        header_row.addWidget(self.lbl_active_version, 1)
        self.lbl_active_sha = QLabel("", left)
        self.lbl_active_sha.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-family: Consolas;")
        header_row.addWidget(self.lbl_active_sha)
        left_layout.addLayout(header_row)

        self.editor = QPlainTextEdit(left)
        self.editor.setObjectName("skillEditorText")
        self.editor.setAccessibleName("M365 PowerShell Skill Markdown Editor")
        self.editor.setFont(_make_mono_font(10))
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        install_iridescent_scrollbars(
            self.editor,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.editor.textChanged.connect(self._on_editor_text_changed)
        left_layout.addWidget(self.editor, 1)

        self.change_note_input = QLineEdit(left)
        self.change_note_input.setObjectName("skillChangeNoteInput")
        self.change_note_input.setPlaceholderText("Optional note for this version...")
        self.change_note_input.setAccessibleName("Version change note")
        self.change_note_input.setMaxLength(200)
        left_layout.addWidget(self.change_note_input)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        self.btn_save_version = QPushButton("💾 Save New Version", left)
        self.btn_save_version.setObjectName("btnSkillSaveVersion")
        self.btn_save_version.clicked.connect(self.save_new_version)
        action_row.addWidget(self.btn_save_version)

        self.btn_download = QPushButton("⬇️ Download", left)
        self.btn_download.setObjectName("btnSkillDownload")
        self.btn_download.clicked.connect(self.download_active_skill)
        action_row.addWidget(self.btn_download)

        self.btn_reset_default = QPushButton("↺ Reset to Default", left)
        self.btn_reset_default.setObjectName("btnSkillResetDefault")
        self.btn_reset_default.clicked.connect(self.reset_to_default)
        action_row.addWidget(self.btn_reset_default)

        action_row.addStretch(1)

        self.btn_close = QPushButton("Close", left)
        self.btn_close.setObjectName("btnSkillClose")
        self.btn_close.clicked.connect(self.close)
        action_row.addWidget(self.btn_close)
        left_layout.addLayout(action_row)

        # Right Pane: Version History + Diff / Preview
        right = QWidget(self.splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(6)

        lbl_history = QLabel("Version History", right)
        lbl_history.setStyleSheet("font-weight: 700; font-size: 10.5pt; color: #c4b5fd;")
        right_layout.addWidget(lbl_history)

        self.version_list = QListWidget(right)
        self.version_list.setObjectName("skillVersionList")
        self.version_list.setAccessibleName("Saved skill versions")
        self.version_list.setMinimumHeight(130)
        self.version_list.setMaximumHeight(210)
        install_iridescent_scrollbars(
            self.version_list,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.version_list.currentItemChanged.connect(self._on_version_selected)
        right_layout.addWidget(self.version_list)

        self.history_tabs = QTabWidget(right)
        self.history_tabs.setObjectName("skillHistoryTabs")

        self.diff_view = QPlainTextEdit(self.history_tabs)
        self.diff_view.setObjectName("skillDiffView")
        self.diff_view.setReadOnly(True)
        self.diff_view.setFont(_make_mono_font(9))
        self.diff_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        install_iridescent_scrollbars(
            self.diff_view,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.history_tabs.addTab(self.diff_view, "Diff vs. Current")

        self.preview_view = QPlainTextEdit(self.history_tabs)
        self.preview_view.setObjectName("skillPreviewView")
        self.preview_view.setReadOnly(True)
        self.preview_view.setFont(_make_mono_font(9))
        self.preview_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        install_iridescent_scrollbars(
            self.preview_view,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.history_tabs.addTab(self.preview_view, "Preview")
        right_layout.addWidget(self.history_tabs, 1)

        self.btn_restore_version = QPushButton("⏪ Restore Selected Version", right)
        self.btn_restore_version.setObjectName("btnSkillRestoreVersion")
        self.btn_restore_version.setEnabled(False)
        self.btn_restore_version.clicked.connect(self.restore_selected_version)
        right_layout.addWidget(self.btn_restore_version)

        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([600, 420])
        root.addWidget(self.splitter, 1)

        self._listener = self._on_external_skill_change
        self.skill_service.add_listener(self._listener)
        self.reload_versions(sync_editor=True)
        install_cyber_popup_chrome(self)

    def _emit_status(self, message: str, timeout_ms: int = 4000) -> None:
        if callable(self._status_callback):
            try:
                self._status_callback(message, timeout_ms)
            except Exception:
                pass

    def _on_editor_text_changed(self) -> None:
        if self._active_version is not None:
            self._editor_dirty = self.editor.toPlainText() != self._active_version.content
        else:
            self._editor_dirty = bool(self.editor.toPlainText())
        self._update_selected_version_views()

    def _on_external_skill_change(self) -> None:
        try:
            if not qt_is_valid(self):
                return
            self.reload_versions(sync_editor=not self._editor_dirty)
        except RuntimeError:
            pass

    def reload_versions(self, *, sync_editor: bool = True) -> None:
        versions = self.skill_service.list_versions()
        self._versions_by_number = {v.version_number: v for v in versions}
        self._active_version = versions[0] if versions else None

        if self._active_version is not None:
            default_tag = " (Bundled Default)" if self._active_version.is_bundled_default else ""
            self.lbl_active_version.setText(
                f"Active Skill: v{self._active_version.version_number}{default_tag}"
            )
            self.lbl_active_sha.setText(f"SHA-256: {self._active_version.sha256[:12]}…")
            if sync_editor:
                self.editor.blockSignals(True)
                self.editor.setPlainText(self._active_version.content)
                self.editor.blockSignals(False)
                self._editor_dirty = False

        prev_selected = self.selected_version_number
        self.version_list.blockSignals(True)
        self.version_list.clear()
        select_row = 0
        for idx, ver in enumerate(versions):
            note_part = ver.change_note or "No note"
            label = f"v{ver.version_number} — {ver.created_at} — {note_part}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, ver.version_number)
            item.setToolTip(f"SHA-256: {ver.sha256}")
            self.version_list.addItem(item)
            if prev_selected is not None and ver.version_number == prev_selected:
                select_row = idx
        if self.version_list.count() > 0:
            self.version_list.setCurrentRow(select_row)
        self.version_list.blockSignals(False)
        self._update_selected_version_views()

    @property
    def selected_version_number(self) -> Optional[int]:
        item = self.version_list.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return int(val) if val is not None else None

    def _on_version_selected(self, *_args) -> None:
        self._update_selected_version_views()

    def _update_selected_version_views(self) -> None:
        ver_num = self.selected_version_number
        ver = self._versions_by_number.get(ver_num) if ver_num is not None else None
        if ver is None:
            self.diff_view.setPlainText("")
            self.preview_view.setPlainText("")
            self.btn_restore_version.setEnabled(False)
            return

        current_text = self.editor.toPlainText()
        current_label = (
            f"v{self._active_version.version_number} (working)"
            if self._active_version is not None and self._editor_dirty
            else (
                f"v{self._active_version.version_number}"
                if self._active_version is not None
                else "current"
            )
        )
        diff_text = compute_skill_unified_diff(
            ver.content,
            current_text,
            f"v{ver.version_number}",
            current_label,
        )
        self.diff_view.setPlainText(diff_text)
        self.preview_view.setPlainText(ver.content)
        is_older = (
            self._active_version is not None
            and ver.version_number != self._active_version.version_number
        )
        self.btn_restore_version.setEnabled(is_older)

    def save_new_version(self) -> Optional[SkillVersion]:
        content = self.editor.toPlainText()
        if not content.strip():
            QMessageBox.warning(self, "Empty Skill", "Skill content cannot be empty.")
            return None
        note = self.change_note_input.text().strip()
        prev_num = self._active_version.version_number if self._active_version else 0
        saved = self.skill_service.save_new_version(content, note)
        self.change_note_input.clear()
        self._editor_dirty = False
        self.reload_versions(sync_editor=True)
        if saved.version_number == prev_num:
            self._emit_status(
                f"M365 Skill unchanged (still v{saved.version_number}).", 3000
            )
        else:
            self._emit_status(
                f"Saved M365 Skill v{saved.version_number}.", 4000
            )
        return saved

    def restore_selected_version(self) -> Optional[SkillVersion]:
        ver_num = self.selected_version_number
        if ver_num is None:
            return None
        restored = self.skill_service.restore_version(ver_num)
        self._editor_dirty = False
        self.reload_versions(sync_editor=True)
        self._emit_status(
            f"Restored M365 Skill v{ver_num} as new version v{restored.version_number}.",
            4500,
        )
        return restored

    def reset_to_default(self) -> SkillVersion:
        reset_ver = self.skill_service.reset_to_bundled_default()
        self._editor_dirty = False
        self.reload_versions(sync_editor=True)
        self._emit_status(
            f"Reset M365 Skill to bundled default as v{reset_ver.version_number}.",
            4500,
        )
        return reset_ver

    def download_active_skill(self) -> Optional[Path]:
        active = self.skill_service.get_active_skill()
        dest_str, _ = QFileDialog.getSaveFileName(
            self,
            "Download M365 PowerShell Skill",
            "tnotes-m365-powershell-SKILL.md",
            "Markdown Files (*.md);;All Files (*)",
        )
        if not dest_str:
            return None
        exported = self.skill_service.export_skill_to_file(Path(dest_str), active.version_number)
        self._emit_status(f"Exported M365 Skill v{active.version_number} to {exported}", 5000)
        return exported

    def _unsubscribe(self) -> None:
        if not self._unsubscribed:
            self._unsubscribed = True
            self.skill_service.remove_listener(self._listener)

    def done(self, result: int) -> None:
        self._unsubscribe()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._unsubscribe()
        super().closeEvent(event)
