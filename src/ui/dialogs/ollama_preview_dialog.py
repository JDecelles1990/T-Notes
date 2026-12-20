"""Dark Neon Glass modal preview dialog for editable Local Ollama outputs."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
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

from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars


class OllamaPreviewDialog(QDialog):
    """Editable preview dialog for Local Ollama outputs and stale-selection fallbacks."""

    def __init__(
        self,
        title: str,
        output_text: str,
        *,
        notice: str = "",
        allow_replace: bool = False,
        allow_insert: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.chosen_action: Optional[str] = None
        self._allow_replace = bool(allow_replace)
        self._allow_insert = bool(allow_insert)

        self.setWindowTitle(f"✨ {title}")
        self.setMinimumSize(620, 420)
        self.setModal(True)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0e111a;
                color: #f8fafc;
            }
            QLabel#HeaderTitle {
                color: #67e8f9;
                font-size: 12pt;
                font-weight: 700;
            }
            QLabel#NoticeBanner {
                background-color: rgba(245, 158, 11, 0.14);
                color: #fde68a;
                border: 1px solid rgba(245, 158, 11, 0.45);
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 9.5pt;
            }
            QPlainTextEdit {
                background-color: #161b26;
                color: #e2e8f0;
                border: 1px solid rgba(56, 189, 248, 0.40);
                border-radius: 6px;
                padding: 8px;
                font-size: 10pt;
            }
            """
        )

        self._build_ui(title, output_text, notice)
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self)

    def _build_ui(self, title: str, output_text: str, notice: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.lbl_header = QLabel(f"✨ {title}", self)
        self.lbl_header.setObjectName("HeaderTitle")
        layout.addWidget(self.lbl_header)

        self.lbl_notice = QLabel(notice, self)
        self.lbl_notice.setObjectName("NoticeBanner")
        self.lbl_notice.setWordWrap(True)
        self.lbl_notice.setVisible(bool(notice.strip()))
        layout.addWidget(self.lbl_notice)

        self.output_edit = QPlainTextEdit(self)
        self.output_edit.setPlainText(output_text)
        self.output_edit.setAccessibleName("Ollama preview output")
        install_iridescent_scrollbars(
            self.output_edit,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        layout.addWidget(self.output_edit, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)

        self.btn_replace = QPushButton("Replace Selection", self)
        self.btn_replace.setVisible(self._allow_replace)
        self.btn_replace.setEnabled(self._allow_replace)
        self.btn_replace.clicked.connect(self._on_replace)
        footer.addWidget(self.btn_replace)

        self.btn_insert = QPushButton("Insert", self)
        self.btn_insert.setEnabled(self._allow_insert)
        self.btn_insert.clicked.connect(self._on_insert)
        footer.addWidget(self.btn_insert)

        self.btn_copy = QPushButton("📋 Copy", self)
        self.btn_copy.clicked.connect(self._on_copy)
        footer.addWidget(self.btn_copy)

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        layout.addLayout(footer)

    def result_text(self) -> str:
        """Return the current edited output text."""
        return self.output_edit.toPlainText()

    def _on_replace(self) -> None:
        self.chosen_action = "replace"
        self.accept()

    def _on_insert(self) -> None:
        self.chosen_action = "insert"
        self.accept()

    def _on_copy(self) -> None:
        if cb := QApplication.clipboard():
            cb.setText(self.result_text())
        self.chosen_action = "copy"
        self.accept()
