"""On-demand Vision OCR preview, FTS5 indexing, and undo-safe caption dialog."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, Signal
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
    ScreenshotOcrResult,
    format_ocr_dialog_text,
    format_ocr_note_caption,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars
from src.ui.components.ollama_worker import OllamaActionWorker, stop_ollama_worker
from src.ui.components.panel_transition import animate_dialog_show

SAVED_FTS5_STATUS = (
    "Saved to FTS5 History Search — this screenshot is now searchable via Ctrl+Shift+F & Alt+H"
)


class ScreenshotOcrDialog(QDialog):
    """Modal preview & indexing dialog for embedded ticket screenshots."""

    ocr_indexed = Signal(int, str)  # (scratchpad_id, image_name)

    def __init__(
        self,
        image_name: str,
        scratchpad_id: Optional[int],
        *,
        existing_ocr: Optional[dict[str, Any]] = None,
        model_name: str = DEFAULT_OLLAMA_CHAT_MODEL,
        scan_fn: Callable[[], dict[str, Any]],
        on_insert_caption: Optional[Callable[[str], bool]] = None,
        auto_start: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.image_name = str(image_name or "")
        self.scratchpad_id = int(scratchpad_id) if scratchpad_id is not None else None
        self._model_name = (model_name or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
        self._scan_fn = scan_fn
        self._on_insert_caption = on_insert_caption

        self._request_id: int = 0
        self._worker: Optional[OllamaActionWorker] = None
        self._closing: bool = False
        self._shown_once: bool = False
        self._ocr_payload: Optional[dict[str, Any]] = None

        self.setWindowTitle("🔎 Screenshot Vision OCR")
        self.setMinimumSize(500, 380)
        self.resize(580, 440)
        self.setModal(True)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0e111a;
                color: #f8fafc;
            }
            QLabel#HeaderTitle {
                color: #67e8f9;
                font-size: 11.5pt;
                font-weight: 800;
            }
            QLabel#ScreenshotOcrMeta {
                color: #94a3b8;
                font-size: 8.5pt;
                font-weight: 600;
            }
            QLabel#ScreenshotOcrStatus {
                background-color: rgba(16, 185, 129, 0.14);
                color: #6ee7b7;
                border: 1px solid rgba(16, 185, 129, 0.42);
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 8.8pt;
                font-weight: 600;
            }
            QLabel#ScreenshotOcrError {
                background-color: rgba(239, 68, 68, 0.14);
                color: #fca5a5;
                border: 1px solid rgba(239, 68, 68, 0.45);
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 8.8pt;
                font-weight: 600;
            }
            QPlainTextEdit {
                background-color: #161b26;
                color: #e2e8f0;
                border: 1px solid rgba(56, 189, 248, 0.42);
                border-radius: 7px;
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
        install_cyber_popup_chrome(self, title="🔎 Screenshot Vision OCR")
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self.apply_theme(get_global_visual_effects_config().theme_mode)

        has_existing = bool(
            existing_ocr
            and (
                str(existing_ocr.get("ocr_summary", "") or "").strip()
                or str(existing_ocr.get("ocr_text", "") or "").strip()
            )
        )
        if has_existing and existing_ocr is not None:
            self._apply_existing_ocr(existing_ocr)
        elif auto_start:
            self.start_scan()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles ScreenshotOcrDialog for 'dark' or 'light' mode."""
        from src.ui.styles.theme_qss import build_screenshot_ocr_stylesheet

        self.setStyleSheet(build_screenshot_ocr_stylesheet(theme_mode))
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(theme_mode)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        self.lbl_title = QLabel("🔎 Screenshot Vision OCR", self)
        self.lbl_title.setObjectName("HeaderTitle")
        header_row.addWidget(self.lbl_title, 1)

        self.lbl_meta = QLabel(f"Model: {self._model_name}", self)
        self.lbl_meta.setObjectName("ScreenshotOcrMeta")
        header_row.addWidget(self.lbl_meta)
        layout.addLayout(header_row)

        self.lbl_status = QLabel("", self)
        self.lbl_status.setObjectName("ScreenshotOcrStatus")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setVisible(False)
        layout.addWidget(self.lbl_status)

        self.lbl_error = QLabel("", self)
        self.lbl_error.setObjectName("ScreenshotOcrError")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        self.ocr_edit = QPlainTextEdit(self)
        self.ocr_edit.setReadOnly(True)
        self.ocr_edit.setAccessibleName("Screenshot OCR text preview")
        self.ocr_edit.setPlaceholderText("Running local Ollama Vision OCR...")
        install_iridescent_scrollbars(
            self.ocr_edit,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        layout.addWidget(self.ocr_edit, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)

        self.btn_rescan = QPushButton("🔄 Re-Scan with Ollama", self)
        self.btn_rescan.clicked.connect(self.start_scan)
        footer.addWidget(self.btn_rescan)

        footer.addStretch(1)

        self.btn_copy = QPushButton("📋 Copy OCR Text", self)
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        footer.addWidget(self.btn_copy)

        self.btn_insert_caption = QPushButton("📥 Insert Caption Below Image", self)
        self.btn_insert_caption.setObjectName("btnPrimary")
        self.btn_insert_caption.setEnabled(False)
        self.btn_insert_caption.clicked.connect(self._on_insert_caption_clicked)
        footer.addWidget(self.btn_insert_caption)

        self.btn_close = QPushButton("Close", self)
        self.btn_close.setObjectName("btnCancel")
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)

        layout.addLayout(footer)

    def _apply_existing_ocr(self, existing: dict[str, Any]) -> None:
        summary = str(existing.get("ocr_summary", "") or "").strip()
        ocr_text = str(existing.get("ocr_text", "") or "").strip()
        model = str(existing.get("ocr_model", "") or self._model_name).strip()
        updated_at = str(existing.get("ocr_updated_at", "") or "").strip()

        meta_parts = [f"Model: {model}"]
        if updated_at:
            meta_parts.append(f"Indexed: {updated_at}")
        self.lbl_meta.setText(" • ".join(meta_parts))

        res = ScreenshotOcrResult(
            caption=summary or "(No summary caption)",
            extracted_text=ocr_text,
        )
        display_text = format_ocr_dialog_text(res)
        caption_text = format_ocr_note_caption(res)
        self._ocr_payload = {
            "ocr_summary": summary,
            "ocr_text": ocr_text,
            "ocr_model": model,
            "ocr_updated_at": updated_at,
            "dialog_text": display_text,
            "note_caption": caption_text,
        }
        self.ocr_edit.setPlainText(display_text)
        self.lbl_error.setVisible(False)
        self.lbl_status.setText(SAVED_FTS5_STATUS)
        self.lbl_status.setVisible(True)
        self.btn_copy.setEnabled(bool(display_text))
        self.btn_insert_caption.setEnabled(
            bool(caption_text) and callable(self._on_insert_caption)
        )
        self.btn_rescan.setEnabled(True)

    def start_scan(self) -> None:
        """Starts an asynchronous Vision OCR extraction + FTS5 index pass."""
        if self._closing:
            return
        self._request_id += 1
        req_id = self._request_id
        stop_ollama_worker(self._worker)
        self._worker = None

        self.lbl_error.setVisible(False)
        self.lbl_status.setText(f"Scanning screenshot via {self._model_name} (127.0.0.1)...")
        self.lbl_status.setVisible(True)
        self.btn_rescan.setEnabled(False)
        self.btn_copy.setEnabled(False)
        self.btn_insert_caption.setEnabled(False)

        worker = OllamaActionWorker(req_id, self._scan_fn, parent=self)
        worker.finished.connect(self._on_scan_finished)
        worker.failed.connect(self._on_scan_failed)
        self._worker = worker
        worker.start()

    def _on_scan_finished(self, request_id: int, payload: object) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._worker = None
        if not isinstance(payload, dict):
            self._on_scan_failed(request_id, "Unexpected Vision OCR response format.")
            return

        self._ocr_payload = payload
        model = str(payload.get("ocr_model", "") or self._model_name).strip()
        updated_at = str(payload.get("ocr_updated_at", "") or "").strip()
        meta_parts = [f"Model: {model}"]
        if updated_at:
            meta_parts.append(f"Indexed: {updated_at}")
        self.lbl_meta.setText(" • ".join(meta_parts))

        dialog_text = str(payload.get("dialog_text", "") or "").strip()
        if not dialog_text:
            summary = str(payload.get("ocr_summary", "") or "").strip()
            ocr_text = str(payload.get("ocr_text", "") or "").strip()
            dialog_text = "\n\n".join(p for p in (summary, ocr_text) if p)
        self.ocr_edit.setPlainText(dialog_text)
        self.lbl_error.setVisible(False)
        self.lbl_status.setText(SAVED_FTS5_STATUS)
        self.lbl_status.setVisible(True)

        self.btn_rescan.setEnabled(True)
        self.btn_copy.setEnabled(bool(dialog_text))
        caption = str(payload.get("note_caption", "") or "").strip()
        self.btn_insert_caption.setEnabled(bool(caption) and callable(self._on_insert_caption))

        if self.scratchpad_id is not None:
            self.ocr_indexed.emit(self.scratchpad_id, self.image_name)

    def _on_scan_failed(self, request_id: int, error_msg: str) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._worker = None
        self.lbl_status.setVisible(False)
        self.lbl_error.setText(
            f"Ollama Vision OCR unavailable — existing notes & screenshots untouched.\n{error_msg}"
        )
        self.lbl_error.setVisible(True)
        self.btn_rescan.setEnabled(True)
        has_prev = bool(self.ocr_edit.toPlainText().strip())
        self.btn_copy.setEnabled(has_prev)
        self.btn_insert_caption.setEnabled(
            has_prev
            and self._ocr_payload is not None
            and bool(str(self._ocr_payload.get("note_caption", "") or "").strip())
            and callable(self._on_insert_caption)
        )

    def _on_copy_clicked(self) -> None:
        if self._ocr_payload is not None:
            txt = str(
                self._ocr_payload.get("ocr_text")
                or self._ocr_payload.get("dialog_text")
                or self.ocr_edit.toPlainText()
            ).strip()
        else:
            txt = self.ocr_edit.toPlainText().strip()
        if not txt:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(txt)
        self.lbl_status.setText("Copied Screenshot OCR text to clipboard.")
        self.lbl_status.setVisible(True)

    def _on_insert_caption_clicked(self) -> None:
        if not callable(self._on_insert_caption) or self._ocr_payload is None:
            return
        caption = str(
            self._ocr_payload.get("note_caption")
            or self._ocr_payload.get("ocr_summary")
            or ""
        ).strip()
        if not caption:
            return
        ok = bool(self._on_insert_caption(caption))
        if ok:
            self.lbl_status.setText("Inserted OCR caption below screenshot (Ctrl+Z to undo).")
            self.lbl_status.setVisible(True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            animate_dialog_show(self)

    def closeEvent(self, event) -> None:
        self._closing = True
        self._request_id += 1
        stop_ollama_worker(self._worker)
        self._worker = None
        super().closeEvent(event)

    def reject(self) -> None:
        self._closing = True
        self._request_id += 1
        stop_ollama_worker(self._worker)
        self._worker = None
        super().reject()
