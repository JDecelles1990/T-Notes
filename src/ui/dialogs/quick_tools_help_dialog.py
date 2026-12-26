"""Modal bilingual help guide dialog for all 7 Tech Quick-Tools tabs."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.core.quick_tools_help import (
    QUICK_TOOLS_HELP_TABS,
    build_quick_tools_help_html,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars


class QuickToolsHelpDialog(QDialog):
    """Bilingual EN / FR-CA per-tab user guide for Tech Quick-Tools."""

    def __init__(
        self,
        tab_key: str = "entities",
        *,
        language: str = "en",
        theme_mode: str = "dark",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(None)
        self._owner_window = parent
        self._tab_key = tab_key if any(k == tab_key for k, _, _ in QUICK_TOOLS_HELP_TABS) else "entities"
        self._language = "fr" if str(language or "en").strip().lower().startswith("fr") else "en"
        self._theme_mode = "light" if str(theme_mode or "dark").strip().lower() == "light" else "dark"

        self.setWindowTitle("❔ Tech Quick-Tools — Help & Guide")
        self.setMinimumSize(700, 540)
        self.resize(880, 680)
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setObjectName("quickToolsHelpDialog")
        self._setup_ui()
        chrome = install_cyber_popup_chrome(
            self,
            title="❔ Tech Quick-Tools — Help & Guide",
            independent_window=True,
        )
        QShortcut(QKeySequence("F11"), self, chrome.title_bar.toggle_maximize_restore)
        self.apply_theme(self._theme_mode)
        self._refresh_html()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        self.hdr_label = QLabel("❔ Tech Quick-Tools — Help & Guide", self)
        self.hdr_label.setObjectName("HeaderTitle")
        self.hdr_label.setStyleSheet("font-size: 12.5pt; font-weight: 800; color: #67e8f9;")
        top_row.addWidget(self.hdr_label, 1)

        self.cmb_help_tab = QComboBox(self)
        for key, en_title, fr_title in QUICK_TOOLS_HELP_TABS:
            self.cmb_help_tab.addItem(fr_title if self._language == "fr" else en_title, key)
        idx = self.cmb_help_tab.findData(self._tab_key)
        if idx >= 0:
            self.cmb_help_tab.setCurrentIndex(idx)
        self.cmb_help_tab.currentIndexChanged.connect(self._on_tab_changed)
        top_row.addWidget(self.cmb_help_tab)

        self.cmb_help_lang = QComboBox(self)
        self.cmb_help_lang.addItem("EN", "en")
        self.cmb_help_lang.addItem("FR-CA", "fr")
        self.cmb_help_lang.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_help_lang.setMinimumWidth(96)
        if self.cmb_help_lang.view() is not None:
            self.cmb_help_lang.view().setMinimumWidth(96)
            self.cmb_help_lang.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.cmb_help_lang.setCurrentIndex(1 if self._language == "fr" else 0)
        self.cmb_help_lang.currentIndexChanged.connect(self._on_lang_changed)
        top_row.addWidget(self.cmb_help_lang)
        layout.addLayout(top_row)

        self.help_browser = QTextBrowser(self)
        self.help_browser.setObjectName("quickToolsHelpBrowser")
        self.help_browser.setOpenExternalLinks(False)
        self.help_browser.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        install_iridescent_scrollbars(
            self.help_browser,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        layout.addWidget(self.help_browser, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_close = QPushButton("Close", self)
        self.btn_close.setObjectName("btnCancel")
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

        QShortcut(QKeySequence("Escape"), self, self.reject)
        apply_glow_to_buttons([self])

    def select_tab(
        self,
        tab_key: str,
        *,
        language: Optional[str] = None,
        theme_mode: Optional[str] = None,
    ) -> None:
        """Switches the displayed help guide (and optional language/theme) in place."""
        if tab_key and any(k == tab_key for k, _, _ in QUICK_TOOLS_HELP_TABS):
            self._tab_key = tab_key
            self.cmb_help_tab.blockSignals(True)
            idx = self.cmb_help_tab.findData(tab_key)
            if idx >= 0:
                self.cmb_help_tab.setCurrentIndex(idx)
            self.cmb_help_tab.blockSignals(False)
        if language is not None:
            lang = "fr" if str(language).strip().lower().startswith("fr") else "en"
            self._language = lang
            self.cmb_help_lang.blockSignals(True)
            self.cmb_help_lang.setCurrentIndex(1 if lang == "fr" else 0)
            for i, (_key, en_title, fr_title) in enumerate(QUICK_TOOLS_HELP_TABS):
                self.cmb_help_tab.setItemText(i, fr_title if lang == "fr" else en_title)
            self.cmb_help_lang.blockSignals(False)
        if theme_mode is not None:
            self.apply_theme(theme_mode)
        else:
            self._refresh_html()

    def _on_tab_changed(self, _idx: int) -> None:
        self._tab_key = str(self.cmb_help_tab.currentData() or "entities")
        self._refresh_html()

    def _on_lang_changed(self, _idx: int) -> None:
        self._language = str(self.cmb_help_lang.currentData() or "en")
        self.cmb_help_tab.blockSignals(True)
        for i, (_key, en_title, fr_title) in enumerate(QUICK_TOOLS_HELP_TABS):
            self.cmb_help_tab.setItemText(i, fr_title if self._language == "fr" else en_title)
        self.cmb_help_tab.blockSignals(False)
        self._refresh_html()

    def _refresh_html(self) -> None:
        self.help_browser.setHtml(
            build_quick_tools_help_html(
                self._tab_key,
                language=self._language,
                theme_mode=self._theme_mode,
            )
        )

    def apply_theme(self, theme_mode: str) -> None:
        mode = "light" if str(theme_mode or "dark").strip().lower() == "light" else "dark"
        self._theme_mode = mode
        if mode == "light":
            self.help_browser.setStyleSheet(
                "QTextBrowser#quickToolsHelpBrowser { background: rgba(255,255,255,0.92); "
                "color: #0f172a; border: 1.5px solid #cbd5e1; border-radius: 8px; padding: 12px; }"
            )
        else:
            self.help_browser.setStyleSheet(
                "QTextBrowser#quickToolsHelpBrowser { background: rgba(11,16,38,0.78); "
                "color: #e2e8f0; border: 1.5px solid rgba(56,189,248,0.35); border-radius: 8px; padding: 12px; }"
            )
        self._refresh_html()
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)
