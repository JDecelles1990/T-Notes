"""Compact Cyber Neon Aurora preview popover for right-click Local AI micro-skills."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    ChecklistConversionResult,
    SelectionSnapshot,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars
from src.ui.components.ollama_worker import OllamaActionWorker, stop_ollama_worker
from src.ui.components.panel_transition import animate_dialog_show

STALE_SELECTION_BANNER = (
    "Note changed while AI was running — Replace disabled to protect your edits. "
    "Use Insert Below or Copy."
)


class AiSelectionPreviewDialog(QDialog):
    """Non-blocking preview modal with stale-selection protection and 1-step undo actions."""

    def __init__(
        self,
        action_id: str,
        action_label: str,
        snapshot: SelectionSnapshot,
        *,
        model_name: str = DEFAULT_OLLAMA_CHAT_MODEL,
        worker_fn: Callable[[], Any],
        is_snapshot_still_valid: Callable[[SelectionSnapshot], bool],
        on_replace: Callable[[SelectionSnapshot, Any], bool],
        on_insert_below: Callable[[SelectionSnapshot, Any], None],
        auto_start: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.action_id = action_id
        self.action_label = action_label
        self._snapshot = snapshot
        self._model_name = (model_name or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
        self._worker_fn = worker_fn
        self._is_snapshot_still_valid = is_snapshot_still_valid
        self._on_replace = on_replace
        self._on_insert_below = on_insert_below

        self.chosen_action: Optional[str] = None
        self._result: Any = None
        self._request_id: int = 0
        self._worker: Optional[OllamaActionWorker] = None
        self._is_stale: bool = False
        self._failed: bool = False
        self._closing: bool = False
        self._shown_once: bool = False

        self.setWindowTitle(f"✨ {action_label}")
        self.setMinimumSize(460, 320)
        self.resize(540, 380)
        self.setModal(True)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0e111a;
                color: #f8fafc;
            }
            QLabel#AiPreviewTitle {
                color: #67e8f9;
                font-size: 11.5pt;
                font-weight: 700;
            }
            QLabel#AiPreviewStatus {
                color: #94a3b8;
                font-size: 8.5pt;
                font-weight: 600;
            }
            QLabel#AiPreviewBannerWarning {
                background-color: rgba(245, 158, 11, 0.14);
                color: #fde68a;
                border: 1px solid rgba(245, 158, 11, 0.48);
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 9pt;
            }
            QLabel#AiPreviewBannerError {
                background-color: rgba(239, 68, 68, 0.14);
                color: #fca5a5;
                border: 1px solid rgba(239, 68, 68, 0.48);
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 9pt;
            }
            QPlainTextEdit {
                background-color: #161b26;
                color: #e2e8f0;
                border: 1px solid rgba(56, 189, 248, 0.42);
                border-radius: 6px;
                padding: 8px;
                font-family: Consolas, monospace;
                font-size: 9.5pt;
            }
            """
        )

        self._build_ui()
        QShortcut(QKeySequence("Escape"), self, self.reject)
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self)
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self.apply_theme(get_global_visual_effects_config().theme_mode)

        if auto_start:
            self.start()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles AiSelectionPreviewDialog for 'dark' or 'light' mode."""
        from src.ui.styles.theme_qss import build_ai_preview_stylesheet

        self.setStyleSheet(build_ai_preview_stylesheet(theme_mode))
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(theme_mode)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        self.lbl_title = QLabel(self.action_label, self)
        self.lbl_title.setObjectName("AiPreviewTitle")
        header.addWidget(self.lbl_title, 1)

        self.lbl_status = QLabel(f"Running on {self._model_name}...", self)
        self.lbl_status.setObjectName("AiPreviewStatus")
        header.addWidget(self.lbl_status)
        layout.addLayout(header)

        self.lbl_banner = QLabel("", self)
        self.lbl_banner.setObjectName("AiPreviewBannerWarning")
        self.lbl_banner.setWordWrap(True)
        self.lbl_banner.setVisible(False)
        layout.addWidget(self.lbl_banner)

        self.preview_edit = QPlainTextEdit(self)
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setPlaceholderText(f"Waiting for {self._model_name}...")
        self.preview_edit.setAccessibleName("Local AI selection preview")
        install_iridescent_scrollbars(
            self.preview_edit,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        layout.addWidget(self.preview_edit, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)

        self.btn_replace = QPushButton("Replace Selection", self)
        self.btn_replace.setObjectName("btnPrimary")
        self.btn_replace.setEnabled(False)
        self.btn_replace.clicked.connect(self._on_replace_clicked)
        footer.addWidget(self.btn_replace)

        self.btn_insert_below = QPushButton("Insert Below", self)
        self.btn_insert_below.setEnabled(False)
        self.btn_insert_below.clicked.connect(self._on_insert_below_clicked)
        footer.addWidget(self.btn_insert_below)

        self.btn_copy = QPushButton("📋 Copy", self)
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        footer.addWidget(self.btn_copy)

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        layout.addLayout(footer)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            animate_dialog_show(self)

    def closeEvent(self, event) -> None:
        self._shutdown_worker()
        super().closeEvent(event)

    def accept(self) -> None:
        self._shutdown_worker()
        super().accept()

    def reject(self) -> None:
        self._shutdown_worker()
        super().reject()

    def _shutdown_worker(self) -> None:
        self._closing = True
        self._request_id += 1
        stop_ollama_worker(self._worker)
        self._worker = None

    def start(self) -> int:
        """Start the background OllamaActionWorker and return its request_id."""
        if self._closing:
            return self._request_id
        stop_ollama_worker(self._worker)
        self._request_id += 1
        req_id = self._request_id
        self._result = None
        self._is_stale = False
        self._failed = False
        self.lbl_banner.setVisible(False)
        self.lbl_status.setText(f"Running on {self._model_name}...")
        self.btn_replace.setEnabled(False)
        self.btn_insert_below.setEnabled(False)
        self.btn_copy.setEnabled(False)

        worker = OllamaActionWorker(req_id, self._worker_fn, parent=self)
        worker.finished.connect(self._on_worker_finished)
        worker.failed.connect(self._on_worker_failed)
        self._worker = worker
        worker.start()
        return req_id

    def _show_banner(self, message: str, *, error: bool = False) -> None:
        self.lbl_banner.setObjectName("AiPreviewBannerError" if error else "AiPreviewBannerWarning")
        self.lbl_banner.style().unpolish(self.lbl_banner)
        self.lbl_banner.style().polish(self.lbl_banner)
        self.lbl_banner.setText(message)
        self.lbl_banner.setVisible(True)

    @staticmethod
    def _format_display_text(result: Any) -> str:
        if isinstance(result, ChecklistConversionResult):
            if not result.items:
                return ""
            return "\n".join(f"[ ] {item}" for item in result.items)
        return str(result or "").strip()

    @staticmethod
    def _format_copy_text(result: Any) -> str:
        if isinstance(result, ChecklistConversionResult):
            if not result.items:
                return ""
            return "\n".join(f"- [ ] {item}" for item in result.items)
        return str(result or "").strip()

    def _on_worker_finished(self, request_id: int, result: Any) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._result = result
        display = self._format_display_text(result)
        self.preview_edit.setPlainText(display)

        if isinstance(result, ChecklistConversionResult) and not result.items:
            hint = result.missing_info_hint.strip() or "No actionable checklist items found."
            self.lbl_status.setText(f"No tasks extracted ({self._model_name})")
            self._show_banner(hint, error=False)
            self.btn_replace.setEnabled(False)
            self.btn_insert_below.setEnabled(False)
            self.btn_copy.setEnabled(False)
            return

        if not display:
            self._on_worker_failed(request_id, "Local Ollama returned an empty result.")
            return

        self.lbl_status.setText(f"Ready ({self._model_name})")
        stale = not self._is_snapshot_still_valid(self._snapshot)
        self._is_stale = stale
        if stale:
            self._show_banner(STALE_SELECTION_BANNER, error=False)
            self.btn_replace.setEnabled(False)
        else:
            self.btn_replace.setEnabled(True)
        self.btn_insert_below.setEnabled(True)
        self.btn_copy.setEnabled(True)

    def _on_worker_failed(self, request_id: int, error_msg: str) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._failed = True
        self.lbl_status.setText("Ollama offline / error")
        self._show_banner(
            f"Local Ollama unavailable or failed: {error_msg}",
            error=True,
        )
        self.btn_replace.setEnabled(False)
        self.btn_insert_below.setEnabled(False)
        self.btn_copy.setEnabled(False)

    def _on_replace_clicked(self) -> None:
        if self._result is None:
            return
        if not self._is_snapshot_still_valid(self._snapshot):
            self._is_stale = True
            self._show_banner(STALE_SELECTION_BANNER, error=False)
            self.btn_replace.setEnabled(False)
            return
        applied = self._on_replace(self._snapshot, self._result)
        if not applied:
            self._is_stale = True
            self._show_banner(STALE_SELECTION_BANNER, error=False)
            self.btn_replace.setEnabled(False)
            return
        self.chosen_action = "replace"
        self.accept()

    def _on_insert_below_clicked(self) -> None:
        if self._result is None:
            return
        self._on_insert_below(self._snapshot, self._result)
        self.chosen_action = "insert_below"
        self.accept()

    def _on_copy_clicked(self) -> None:
        text = self._format_copy_text(self._result) or self.preview_edit.toPlainText()
        if not text:
            return
        if cb := QApplication.clipboard():
            cb.setText(text)
        self.chosen_action = "copy"
        self.accept()
