"""Dark Neon Glass modal dialog for deterministic PII Scrubbing & Clean KB export."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.services.pii_scrubber_service import PiiScrubberService, ScrubbedExport
from src.services.ticket_context_builder import TicketContext
from src.ui.components.context_tools_workers import PiiScrubberWorker
from src.ui.components.cyber_popup_chrome import (
    install_cyber_popup_chrome,
    install_shiny_color_box_frame,
)
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars


class PiiScrubberDialog(QDialog):
    """Interactive PII Scrubber & Clean KB Exporter preview dialog."""

    copied_to_clipboard = Signal(object)  # Emits ScrubbedExport

    def __init__(
        self,
        context: TicketContext,
        service: PiiScrubberService,
        *,
        ollama_online: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._service = service
        self._ollama_online = bool(ollama_online)
        self._request_seq = 0
        self.current_export: Optional[ScrubbedExport] = None
        self._badge_labels: list[QLabel] = []

        self.setWindowTitle("🛡️ PII Scrubber & Clean KB Exporter")
        self.setMinimumSize(640, 480)
        self.setModal(True)
        self.setStyleSheet("""
            QDialog {
                background-color: #0e111a;
                color: #f8fafc;
            }
            QLabel#HeaderTitle {
                color: #67e8f9;
                font-size: 12pt;
                font-weight: 700;
            }
            QLineEdit, QPlainTextEdit {
                background-color: #161b26;
                color: #e2e8f0;
                border: 1px solid rgba(56, 189, 248, 0.40);
                border-radius: 6px;
                padding: 6px 8px;
            }
            QCheckBox {
                color: #cbd5e1;
                spacing: 6px;
            }
            QCheckBox:disabled {
                color: #64748b;
            }
        """)

        self._build_ui()
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        self._chrome = install_cyber_popup_chrome(self, title="🛡️ PII Scrubber & Clean KB Exporter")
        self._refresh_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QLabel("🛡️ PII Scrubber & Clean KB Exporter", self)
        header.setObjectName("HeaderTitle")
        layout.addWidget(header)

        self.custom_terms_input = QLineEdit(self)
        self.custom_terms_input.setPlaceholderText(
            "Extra terms to redact (comma-separated, e.g., Client Name)"
        )
        self.custom_terms_input.setAccessibleName("Extra terms to redact")
        self.custom_terms_input.textChanged.connect(self._refresh_preview)
        layout.addWidget(self.custom_terms_input)

        options_row = QHBoxLayout()
        options_row.setSpacing(14)

        self.chk_format_kb = QCheckBox("Format as KB Article", self)
        self.chk_format_kb.toggled.connect(self._on_format_kb_toggled)
        options_row.addWidget(self.chk_format_kb)

        self.chk_polish_ollama = QCheckBox("Polish with Ollama", self)
        self.chk_polish_ollama.setEnabled(False)
        if not self._ollama_online:
            self.chk_polish_ollama.setToolTip("Ollama is offline — deterministic regex KB template active")
        else:
            self.chk_polish_ollama.setToolTip(
                "Polish already-scrubbed text into a structured KB article via local Ollama"
            )
        self.chk_polish_ollama.toggled.connect(self._refresh_preview)
        options_row.addWidget(self.chk_polish_ollama)
        options_row.addStretch(1)
        layout.addLayout(options_row)

        self.badges_row = QHBoxLayout()
        self.badges_row.setSpacing(6)
        self.lbl_redaction_summary = QLabel("0 PII items redacted", self)
        self.lbl_redaction_summary.setStyleSheet("color: #94a3b8; font-size: 9pt;")
        self.badges_row.addWidget(self.lbl_redaction_summary)
        self.badges_row.addStretch(1)
        layout.addLayout(self.badges_row)

        self.preview_edit = QPlainTextEdit(self)
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setAccessibleName("Scrubbed clean preview")
        install_iridescent_scrollbars(
            self.preview_edit,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        layout.addWidget(self.preview_edit, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)

        self.btn_copy_clean = QPushButton("📋 Copy Clean Text", self)
        self.btn_copy_clean.setObjectName("btnPrimary")
        self.btn_copy_clean.clicked.connect(self._on_copy_clicked)
        footer.addWidget(self.btn_copy_clean)

        self.btn_close = QPushButton("Close", self)
        self.btn_close.clicked.connect(self.reject)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

    def _parsed_custom_terms(self) -> tuple[str, ...]:
        raw = self.custom_terms_input.text()
        return tuple(part.strip() for part in raw.split(",") if part.strip())

    def _on_format_kb_toggled(self, checked: bool) -> None:
        self.chk_polish_ollama.setEnabled(bool(checked) and self._ollama_online)
        if not checked and self.chk_polish_ollama.isChecked():
            self.chk_polish_ollama.blockSignals(True)
            self.chk_polish_ollama.setChecked(False)
            self.chk_polish_ollama.blockSignals(False)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        self._request_seq += 1
        seq = self._request_seq
        terms = self._parsed_custom_terms()
        format_kb = self.chk_format_kb.isChecked()
        use_ollama = format_kb and self.chk_polish_ollama.isChecked() and self._ollama_online

        # Always show instant deterministic scrubbed output first.
        immediate = self._service.scrub(
            self._context,
            custom_terms=terms,
            format_as_kb=format_kb,
            use_ollama=False,
        )
        self._apply_export(immediate)

        if use_ollama:
            self.lbl_redaction_summary.setText(
                f"{immediate.total_redactions} PII items redacted • Polishing KB via Ollama…"
            )
            worker = PiiScrubberWorker(
                self._service,
                self._context,
                request_seq=seq,
                custom_terms=terms,
                format_as_kb=True,
                use_ollama=True,
            )
            worker.signals.finished.connect(self._on_async_finished)
            worker.signals.failed.connect(self._on_async_failed)
            QThreadPool.globalInstance().start(worker)

    def _on_async_finished(self, request_seq: int, exported: object) -> None:
        if request_seq != self._request_seq:
            return
        if isinstance(exported, ScrubbedExport):
            self._apply_export(exported)

    def _on_async_failed(self, request_seq: int, _error: str) -> None:
        if request_seq != self._request_seq:
            return
        if self.current_export is not None:
            self._apply_export(self.current_export)

    def _apply_export(self, exported: ScrubbedExport) -> None:
        self.current_export = exported
        self.preview_edit.setPlainText(exported.scrubbed_text)

        for lbl in self._badge_labels:
            self.badges_row.removeWidget(lbl)
            lbl.hide()
            lbl.deleteLater()
        self._badge_labels.clear()

        if exported.redaction_counts:
            self.lbl_redaction_summary.setText(
                f"{exported.total_redactions} PII items redacted ({exported.engine}):"
            )
            for idx, (cat, count) in enumerate(exported.redaction_counts.items()):
                badge = QLabel(f"{cat}: {count}", self)
                badge.setStyleSheet(
                    "color: #67e8f9; background-color: rgba(15, 23, 52, 0.78); "
                    "border: 1px solid rgba(56, 189, 248, 0.40); border-radius: 6px; "
                    "padding: 3px 8px; font-size: 8.5pt; font-weight: 700;"
                )
                chrome = getattr(self, "_chrome", None)
                if chrome is not None:
                    install_shiny_color_box_frame(badge, chrome.clock, radius=6.0, phase_offset=(idx * 0.19) % 1.0)
                self.badges_row.insertWidget(1 + idx, badge)
                self._badge_labels.append(badge)
        else:
            self.lbl_redaction_summary.setText("0 PII items redacted")

    def _on_copy_clicked(self) -> None:
        if self.current_export is None:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.current_export.scrubbed_text)
        self.copied_to_clipboard.emit(self.current_export)
        self.accept()
