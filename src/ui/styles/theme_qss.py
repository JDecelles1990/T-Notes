"""Dynamic QSS stylesheet builders driven by pure-Python ThemeTokens (zero sqlite3, zero raw SQL)."""

from __future__ import annotations

from src.core.theme_tokens import (
    THEME_MODE_LIGHT,
    ThemeTokens,
    get_theme_tokens,
    normalize_theme_mode,
)


def build_app_stylesheet(theme_mode: str = "dark") -> str:
    """Returns the complete application QSS for 'dark' (verbatim asset) or 'light' (Prism Glass)."""
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        from src.ui.components.window_chrome import load_dark_theme_stylesheet

        return load_dark_theme_stylesheet()

    t: ThemeTokens = get_theme_tokens(mode)
    return f"""/* T-Notes Theme — Prism Glass Light */

QMainWindow {{
    background-color: {t.window_bg};
    color: {t.text_primary};
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 10pt;
}}

QDialog {{
    background-color: {t.window_bg};
    color: {t.text_primary};
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 10pt;
}}

/* Frosted Light Glass Toolbars */
QToolBar {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 rgba(255, 255, 255, 0.88),
        stop: 0.5 rgba(228, 234, 244, 0.88),
        stop: 1 rgba(220, 228, 240, 0.92)
    );
    border: none;
    border-bottom: 1px solid {t.border};
    padding: 3px 6px;
    spacing: 4px;
}}

QToolBar::separator {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 rgba(124, 58, 237, 0.08),
        stop: 0.5 rgba(2, 132, 199, 0.45),
        stop: 1 rgba(124, 58, 237, 0.08)
    );
    width: 1px;
    margin: 4px 5px;
}}

/* Crisp Toolbar Buttons */
QToolButton {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 rgba(255, 255, 255, 0.94),
        stop: 1 rgba(241, 245, 249, 0.92)
    );
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 5px;
    padding: 4px 8px;
    font-weight: 600;
}}

QToolButton:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(237, 233, 254, 0.95),
        stop: 1 rgba(224, 242, 254, 0.95)
    );
    border: 1px solid {t.accent_primary};
    color: {t.text_primary};
}}

QToolButton:pressed {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(196, 181, 253, 0.55),
        stop: 1 rgba(125, 211, 252, 0.55)
    );
    border: 1px solid {t.accent_secondary};
    color: {t.text_primary};
}}

QToolButton:checked {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 {t.accent_secondary},
        stop: 1 {t.accent_primary}
    );
    color: #FFFFFF;
    border: 1px solid {t.accent_primary};
}}

QToolButton::menu-indicator {{
    image: none;
    width: 0px;
}}

/* Prism Glass PushButtons */
QPushButton {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #FFFFFF,
        stop: 1 #F1F5F9
    );
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #EDE9FE,
        stop: 1 #E0F2FE
    );
    border: 1px solid {t.accent_primary};
    color: {t.text_primary};
}}

QPushButton:pressed {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #DDD6FE,
        stop: 1 #BAE6FD
    );
    border: 1px solid {t.accent_secondary};
}}

QPushButton:disabled {{
    background-color: {t.muted_bg};
    border-color: {t.border};
    color: {t.muted_text};
}}

QPushButton#btnPrimary, QPushButton:default {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 {t.accent_secondary},
        stop: 1 {t.accent_primary}
    );
    border: 1px solid {t.accent_primary};
    color: #FFFFFF;
}}

QPushButton#btnPrimary:hover, QPushButton:default:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #0369A1,
        stop: 1 #6D28D9
    );
    border: 1px solid #5B21B6;
}}

QPushButton#btnCancel, QPushButton#btnDanger {{
    background: {t.danger_bg};
    border: 1px solid {t.danger_border};
    color: {t.danger_text};
}}

QPushButton#btnCancel:hover, QPushButton#btnDanger:hover {{
    background: #FEE2E2;
    border: 1px solid #DC2626;
    color: #7F1D1D;
}}

/* Tab Widget & Frosted Light Tabs */
QTabWidget::pane {{
    border: 1px solid {t.border};
    border-top: 2px solid {t.accent_primary};
    background-color: {t.editor_bg};
}}

QTabBar {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 {t.surface_bg},
        stop: 1 {t.surface_alt_bg}
    );
    border-bottom: 1px solid {t.border};
}}

QTabBar::tab {{
    background: rgba(255, 255, 255, 0.72);
    color: {t.text_secondary};
    border: 1px solid {t.border};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 14px;
    margin-right: 3px;
    min-width: 110px;
}}

QTabBar::tab:selected {{
    background: #FFFFFF;
    color: {t.text_primary};
    border-color: {t.accent_primary};
    font-weight: 700;
}}

QTabBar::tab:hover:!selected {{
    background: rgba(255, 255, 255, 0.94);
    color: {t.text_primary};
    border-color: {t.border_hover};
}}

/* Crisp Paper Editor Surface */
QTextEdit, QPlainTextEdit {{
    background-color: {t.editor_bg};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    selection-background-color: {t.selection_bg};
    selection-color: {t.selection_text};
    padding: 6px;
}}

QTextEdit:hover, QPlainTextEdit:hover {{
    border: 1px solid {t.border_hover};
    background-color: {t.editor_bg};
}}

QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {t.accent_primary};
    background-color: {t.editor_bg};
}}

/* Text Fields, Combos & SpinBoxes */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {t.input_bg};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    padding: 5px 9px;
    selection-background-color: {t.selection_bg};
    selection-color: {t.selection_text};
}}

QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border: 1px solid {t.border_hover};
    background-color: #FFFFFF;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1.5px solid {t.accent_primary};
    background-color: #FFFFFF;
    color: {t.text_primary};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

QComboBox QLineEdit {{
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px 2px;
    margin: 0px;
}}

QComboBox QAbstractItemView {{
    background-color: {t.popup_bg};
    color: {t.text_primary};
    border: 1px solid {t.accent_primary};
    selection-background-color: #EDE9FE;
    selection-color: {t.text_primary};
    outline: 0;
}}

/* History Drawer / Dock Widgets */
QDockWidget {{
    color: {t.text_primary};
    font-weight: bold;
    background-color: {t.card_bg};
}}

QDockWidget::title {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 {t.surface_bg},
        stop: 1 #EDE9FE
    );
    padding: 8px 10px;
    border-bottom: 1px solid {t.border};
    color: {t.text_heading};
}}

/* Lists, Trees & Tables */
QListWidget, QTreeWidget, QTableWidget {{
    background-color: {t.card_bg};
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 6px;
    outline: none;
    alternate-background-color: {t.window_bg};
}}

QListWidget::item, QTreeWidget::item {{
    padding: 7px 10px;
    border-bottom: 1px solid #E2E8F0;
    border-radius: 4px;
}}

QListWidget::item:selected, QTreeWidget::item:selected {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 rgba(124, 58, 237, 0.16),
        stop: 1 rgba(2, 132, 199, 0.16)
    );
    color: {t.text_primary};
    border: 1px solid {t.accent_primary};
}}

QListWidget::item:hover:!selected, QTreeWidget::item:hover:!selected {{
    background-color: rgba(2, 132, 199, 0.09);
    color: {t.text_primary};
}}

/* Cards (GroupBox) */
QGroupBox {{
    background-color: {t.card_bg};
    border: 1px solid {t.border};
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 10px;
    font-weight: 600;
    color: {t.text_heading};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #FFFFFF;
    border: 1px solid {t.border};
    border-radius: 4px;
    color: {t.text_heading};
}}

/* Labels & Statusbar */
QLabel {{
    color: {t.text_primary};
}}

QStatusBar {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 {t.surface_bg},
        stop: 1 {t.surface_alt_bg}
    );
    color: {t.text_secondary};
    border-top: 1px solid {t.border};
    padding: 2px 6px;
}}

QStatusBar::item {{
    border: none;
}}

/* Splitters */
QSplitter::handle {{
    background: {t.border};
    width: 4px;
    height: 4px;
    border-radius: 2px;
}}

QSplitter::handle:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 {t.accent_secondary},
        stop: 0.5 {t.accent_primary},
        stop: 1 #059669
    );
}}

/* Light Glass Scrollbars */
QScrollBar:vertical {{
    background-color: rgba(148, 163, 184, 0.22);
    width: 11px;
    margin: 0px;
    border-radius: 5px;
}}

QScrollBar::handle:vertical {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #CBD5E1,
        stop: 1 #94A3B8
    );
    min-height: 28px;
    border-radius: 5px;
    margin: 1px;
}}

QScrollBar::handle:vertical:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 {t.accent_secondary},
        stop: 1 {t.accent_primary}
    );
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background-color: rgba(148, 163, 184, 0.22);
    height: 11px;
    margin: 0px;
    border-radius: 5px;
}}

QScrollBar::handle:horizontal {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #CBD5E1,
        stop: 1 #94A3B8
    );
    min-width: 28px;
    border-radius: 5px;
    margin: 1px;
}}

QScrollBar::handle:horizontal:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 {t.accent_secondary},
        stop: 1 #059669
    );
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* Menus & Tooltips */
QMenu {{
    background-color: {t.popup_bg};
    color: {t.text_primary};
    border: 1px solid {t.accent_primary};
    border-radius: 6px;
    padding: 5px;
}}

QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
    color: {t.text_primary};
}}

QMenu::item:selected {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #EDE9FE,
        stop: 1 #E0F2FE
    );
    color: {t.text_primary};
}}

QMenu::separator {{
    height: 1px;
    background-color: {t.border};
    margin: 4px 8px;
}}

QToolTip {{
    background-color: #FFFFFF;
    color: {t.text_primary};
    border: 1.5px solid {t.accent_primary};
    border-radius: 9px;
    padding: 6px 10px;
}}

/* Sliders & CheckBoxes */
QSlider::groove:horizontal {{
    height: 5px;
    background: #CBD5E1;
    border-radius: 2px;
}}

QSlider::sub-page:horizontal {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 {t.accent_secondary},
        stop: 1 {t.accent_primary}
    );
    border-radius: 2px;
}}

QSlider::handle:horizontal {{
    background: #FFFFFF;
    border: 2px solid {t.accent_primary};
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}}

QCheckBox, QRadioButton {{
    color: {t.text_primary};
    spacing: 6px;
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid {t.border_hover};
    background-color: #FFFFFF;
}}

QCheckBox::indicator:hover {{
    border: 1px solid {t.accent_primary};
}}

QCheckBox::indicator:checked {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 {t.accent_secondary},
        stop: 1 {t.accent_primary}
    );
    border: 1px solid {t.accent_primary};
}}
"""


def build_title_bar_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
QWidget#CustomTitleBar {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(22, 31, 51, 0.88),
        stop: 0.5 rgba(15, 23, 42, 0.86),
        stop: 1 rgba(17, 24, 49, 0.90)
    );
    border: none;
    border-bottom: 1px solid rgba(56, 189, 248, 0.28);
}

QLabel#titleBarTitleLabel {
    background: transparent;
    color: #e2e8f0;
    font-weight: 600;
    font-size: 9.5pt;
    padding: 0px 4px 0px 0px;
}

QWidget#titleBarDragStrip {
    background: transparent;
}

QLabel#titleBarOpacityLabel {
    background: transparent;
    color: #9cdcfe;
    font-size: 11px;
    padding: 0px 2px 0px 0px;
}

QSlider#titleBarOpacitySlider {
    background: transparent;
}

QSlider#titleBarOpacitySlider::groove:horizontal {
    height: 4px;
    background: #3c3c3c;
    border-radius: 2px;
}

QSlider#titleBarOpacitySlider::sub-page:horizontal {
    background: #007acc;
    border-radius: 2px;
}

QSlider#titleBarOpacitySlider::handle:horizontal {
    background: #ffffff;
    width: 12px;
    margin-top: -4px;
    margin-bottom: -4px;
    border-radius: 6px;
}

QSlider#titleBarOpacitySlider::handle:horizontal:hover {
    background: #4fc1ff;
}

QPushButton#titleBarBtnMinimize,
QPushButton#titleBarBtnMaximize,
QPushButton#titleBarBtnClose {
    background: rgba(30, 41, 59, 0.45);
    color: #e2e8f0;
    border: 1px solid rgba(71, 85, 105, 0.40);
    border-radius: 5px;
    padding: 0px;
    font-size: 9pt;
    font-weight: 600;
}

QPushButton#titleBarBtnMinimize:hover,
QPushButton#titleBarBtnMaximize:hover {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(56, 189, 248, 0.28),
        stop: 1 rgba(129, 140, 248, 0.28)
    );
    border: 1px solid #38bdf8;
    color: #ffffff;
}

QPushButton#titleBarBtnMinimize:pressed,
QPushButton#titleBarBtnMaximize:pressed {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(14, 165, 233, 0.48),
        stop: 1 rgba(99, 102, 241, 0.48)
    );
    border: 1px solid #7dd3fc;
}

QPushButton#titleBarBtnClose:hover {
    background: rgba(244, 63, 94, 0.38);
    border: 1px solid #fb7185;
    color: #ffffff;
}

QPushButton#titleBarBtnClose:pressed {
    background: rgba(225, 29, 72, 0.58);
    border: 1px solid #fda4af;
}
"""
    t = get_theme_tokens(mode)
    return f"""
QWidget#CustomTitleBar {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(255, 255, 255, 0.90),
        stop: 0.5 rgba(228, 234, 244, 0.92),
        stop: 1 rgba(237, 233, 254, 0.90)
    );
    border: none;
    border-bottom: 1px solid {t.border};
}}

QLabel#titleBarTitleLabel {{
    background: transparent;
    color: {t.text_primary};
    font-weight: 600;
    font-size: 9.5pt;
    padding: 0px 4px 0px 0px;
}}

QWidget#titleBarDragStrip {{
    background: transparent;
}}

QLabel#titleBarOpacityLabel {{
    background: transparent;
    color: {t.text_heading};
    font-size: 11px;
    padding: 0px 2px 0px 0px;
}}

QSlider#titleBarOpacitySlider {{
    background: transparent;
}}

QSlider#titleBarOpacitySlider::groove:horizontal {{
    height: 4px;
    background: {t.border};
    border-radius: 2px;
}}

QSlider#titleBarOpacitySlider::sub-page:horizontal {{
    background: {t.accent_primary};
    border-radius: 2px;
}}

QSlider#titleBarOpacitySlider::handle:horizontal {{
    background: {t.surface_elevated};
    border: 1px solid {t.accent_primary};
    width: 12px;
    margin-top: -4px;
    margin-bottom: -4px;
    border-radius: 6px;
}}

QSlider#titleBarOpacitySlider::handle:horizontal:hover {{
    background: {t.accent_primary};
}}

QPushButton#titleBarBtnMinimize,
QPushButton#titleBarBtnMaximize,
QPushButton#titleBarBtnClose {{
    background: rgba(255, 255, 255, 0.78);
    color: {t.text_primary};
    border: 1px solid {t.border};
    border-radius: 5px;
    padding: 0px;
    font-size: 9pt;
    font-weight: 600;
}}

QPushButton#titleBarBtnMinimize:hover,
QPushButton#titleBarBtnMaximize:hover {{
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 rgba(224, 242, 254, 0.95),
        stop: 1 rgba(237, 233, 254, 0.95)
    );
    border: 1px solid {t.accent_primary};
    color: {t.text_primary};
}}

QPushButton#titleBarBtnMinimize:pressed,
QPushButton#titleBarBtnMaximize:pressed {{
    background: #DDD6FE;
    border: 1px solid {t.accent_secondary};
}}

QPushButton#titleBarBtnClose:hover {{
    background: #FEE2E2;
    border: 1px solid #DC2626;
    color: #7F1D1D;
}}

QPushButton#titleBarBtnClose:pressed {{
    background: #FECACA;
    border: 1px solid #991B1B;
}}
"""


def build_popup_chrome_base_qss(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
QDialog {
    background: transparent;
    color: #f1f5f9;
}
QLabel {
    background: transparent;
    color: #e2e8f0;
}
QGroupBox {
    background: rgba(11, 15, 36, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.24);
    border-radius: 10px;
    margin-top: 13px;
    padding: 14px 10px 10px 10px;
    color: #7dd3fc;
    font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 16px;
    top: 2px;
    padding: 2px 8px;
    color: #67e8f9;
    background: rgba(9, 13, 32, 0.90);
    border-radius: 9px;
}
QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox {
    background: rgba(10, 14, 34, 0.80);
    color: #f8fafc;
    border: 1.5px solid transparent;
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: #ff007f;
    selection-color: #ffffff;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
    background: transparent;
}
QComboBox QLineEdit {
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px 2px;
    margin: 0px;
}
QComboBox QAbstractItemView {
    background-color: #0b0f26;
    color: #f1f5f9;
    border: 1.5px solid #00f0ff;
    selection-background-color: rgba(255, 0, 127, 0.42);
    selection-color: #ffffff;
}
QListWidget, QTableWidget, QTreeWidget {
    background: rgba(9, 13, 32, 0.76);
    color: #f1f5f9;
    border: 1.5px solid transparent;
    border-radius: 8px;
    alternate-background-color: rgba(19, 27, 58, 0.52);
    selection-background-color: rgba(0, 240, 255, 0.24);
    selection-color: #ffffff;
}
QHeaderView::section {
    background: rgba(16, 23, 52, 0.90);
    color: #7dd3fc;
    border: none;
    border-bottom: 1px solid rgba(0, 240, 255, 0.35);
    padding: 5px 8px;
    font-weight: 700;
}
QTabWidget::pane {
    background: rgba(10, 14, 34, 0.72);
    border: 1.5px solid rgba(0, 240, 255, 0.28);
    border-radius: 9px;
    top: -1px;
}
QTabBar::tab {
    background: rgba(15, 22, 48, 0.78);
    color: #94a3b8;
    padding: 6px 12px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background: rgba(30, 41, 82, 0.90);
    color: #f8fafc;
}
"""
    t = get_theme_tokens(mode)
    return f"""
QDialog {{
    background: transparent;
    color: {t.text_primary};
}}
QLabel {{
    background: transparent;
    color: {t.text_primary};
}}
QGroupBox {{
    background: rgba(248, 250, 252, 0.88);
    border: 1px solid {t.border};
    border-radius: 10px;
    margin-top: 13px;
    padding: 14px 10px 10px 10px;
    color: {t.text_heading};
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 16px;
    top: 2px;
    padding: 2px 8px;
    color: {t.text_accent};
    background: #FFFFFF;
    border-radius: 9px;
}}
QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox {{
    background: #FFFFFF;
    color: {t.text_primary};
    border: 1.5px solid {t.border};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: {t.selection_bg};
    selection-color: {t.selection_text};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
    background: transparent;
}}
QComboBox QLineEdit {{
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px 2px;
    margin: 0px;
}}
QComboBox QAbstractItemView {{
    background-color: #FFFFFF;
    color: {t.text_primary};
    border: 1.5px solid {t.accent_primary};
    selection-background-color: #EDE9FE;
    selection-color: {t.text_primary};
}}
QListWidget, QTableWidget, QTreeWidget {{
    background: #FFFFFF;
    color: {t.text_primary};
    border: 1.5px solid {t.border};
    border-radius: 8px;
    alternate-background-color: {t.window_bg};
    selection-background-color: rgba(124, 58, 237, 0.16);
    selection-color: {t.text_primary};
}}
QHeaderView::section {{
    background: {t.surface_bg};
    color: {t.text_heading};
    border: none;
    border-bottom: 1px solid {t.border};
    padding: 5px 8px;
    font-weight: 700;
}}
QTabWidget::pane {{
    background: rgba(255, 255, 255, 0.90);
    border: 1.5px solid {t.border};
    border-radius: 9px;
    top: -1px;
}}
QTabBar::tab {{
    background: {t.surface_bg};
    color: {t.text_secondary};
    padding: 6px 12px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 3px;
}}
QTabBar::tab:selected {{
    background: #FFFFFF;
    color: {t.text_primary};
}}
"""


def build_glass_menu_qss(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
QMenu {
    background: transparent;
    border: none;
    padding: 8px 6px;
    color: #F1F5F9;
    font-size: 9.5pt;
}
QMenu::item {
    background: transparent;
    color: #F1F5F9;
    padding: 6px 22px 6px 12px;
    border-radius: 6px;
    border: 1px solid transparent;
    margin: 1px 2px;
}
QMenu::item:selected {
    background-color: rgba(56, 249, 255, 0.16);
    border: 1px solid rgba(168, 85, 247, 0.55);
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #64748B;
}
QMenu::separator {
    height: 1px;
    background: rgba(148, 163, 184, 0.24);
    margin: 5px 10px;
}
"""
    t = get_theme_tokens(mode)
    return f"""
QMenu {{
    background: transparent;
    border: none;
    padding: 8px 6px;
    color: {t.text_primary};
    font-size: 9.5pt;
}}
QMenu::item {{
    background: transparent;
    color: {t.text_primary};
    padding: 6px 22px 6px 12px;
    border-radius: 6px;
    border: 1px solid transparent;
    margin: 1px 2px;
}}
QMenu::item:selected {{
    background-color: rgba(124, 58, 237, 0.14);
    border: 1px solid rgba(124, 58, 237, 0.45);
    color: {t.text_primary};
}}
QMenu::item:disabled {{
    color: {t.muted_text};
}}
QMenu::separator {{
    height: 1px;
    background: {t.border};
    margin: 5px 10px;
}}
"""


def build_glass_combo_view_qss(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
QListView, QAbstractItemView {
    background: transparent;
    background-color: transparent;
    border: none;
    outline: none;
    color: #F1F5F9;
    padding: 3px;
    selection-background-color: rgba(56, 249, 255, 0.16);
    selection-color: #FFFFFF;
}
QListView::item, QAbstractItemView::item {
    background: transparent;
    color: #F1F5F9;
    padding: 5px 10px;
    border-radius: 5px;
    border: 1px solid transparent;
    margin: 1px 2px;
}
QListView::item:hover, QAbstractItemView::item:hover,
QListView::item:selected, QAbstractItemView::item:selected {
    background-color: rgba(56, 249, 255, 0.16);
    border: 1px solid rgba(168, 85, 247, 0.55);
    color: #FFFFFF;
}
"""
    t = get_theme_tokens(mode)
    return f"""
QListView, QAbstractItemView {{
    background: transparent;
    background-color: transparent;
    border: none;
    outline: none;
    color: {t.text_primary};
    padding: 3px;
    selection-background-color: rgba(124, 58, 237, 0.14);
    selection-color: {t.text_primary};
}}
QListView::item, QAbstractItemView::item {{
    background: transparent;
    color: {t.text_primary};
    padding: 5px 10px;
    border-radius: 5px;
    border: 1px solid transparent;
    margin: 1px 2px;
}}
QListView::item:hover, QAbstractItemView::item:hover,
QListView::item:selected, QAbstractItemView::item:selected {{
    background-color: rgba(124, 58, 237, 0.14);
    border: 1px solid rgba(124, 58, 237, 0.45);
    color: {t.text_primary};
}}
"""


def build_company_directory_stylesheet(theme_mode: str = "dark") -> str:
    t = get_theme_tokens(theme_mode)
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
            QWidget#companyDirectoryPage {
                background-color: #0b101b;
                color: #e2e8f0;
            }
            QFrame#companyDirHeader, QFrame#companyDirPane, QFrame#companyIdentityHeader {
                background-color: #0e1422;
                border: 1px solid #24324d;
                border-radius: 6px;
            }
            QLabel#lblCompanyDirTitle {
                color: #7dd3fc;
                font-size: 11.5pt;
                font-weight: 700;
                background: transparent;
            }
            QLabel#lblCompanyDetailsTitle {
                color: #38bdf8;
                font-size: 11pt;
                font-weight: 700;
                background: transparent;
            }
            QPushButton#btnFilterChip {
                background-color: #111a2d;
                color: #94a3b8;
                border: 1px solid #24324d;
                border-radius: 11px;
                padding: 3px 10px;
                font-size: 8.5pt;
                font-weight: 600;
            }
            QPushButton#btnFilterChip:hover {
                border-color: #38bdf8;
                color: #e2e8f0;
            }
            QPushButton#btnFilterChip:checked {
                background-color: rgba(56, 189, 248, 0.20);
                border-color: #38bdf8;
                color: #7dd3fc;
            }
            QListWidget#lstCompanies, QListWidget#lstCompanyActiveTickets, QListWidget#lstCompanyArchivedTickets {
                background-color: #0b101b;
                color: #e2e8f0;
                border: 1px solid #1e293b;
                border-radius: 5px;
            }
            QListWidget#lstCompanies::item, QListWidget#lstCompanyActiveTickets::item, QListWidget#lstCompanyArchivedTickets::item {
                padding: 6px 8px;
                border-bottom: 1px solid #1e293b;
            }
            QListWidget#lstCompanies::item:selected, QListWidget#lstCompanyActiveTickets::item:selected, QListWidget#lstCompanyArchivedTickets::item:selected {
                background-color: rgba(56, 189, 248, 0.18);
                border-left: 3px solid #38bdf8;
                color: #ffffff;
            }
        """
    return f"""
            QWidget#companyDirectoryPage {{
                background-color: {t.window_bg};
                color: {t.text_primary};
            }}
            QFrame#companyDirHeader, QFrame#companyDirPane, QFrame#companyIdentityHeader {{
                background-color: {t.card_bg_hex};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}
            QLabel#lblCompanyDirTitle {{
                color: {t.text_heading};
                font-size: 11.5pt;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#lblCompanyDetailsTitle {{
                color: {t.accent_secondary};
                font-size: 11pt;
                font-weight: 700;
                background: transparent;
            }}
            QPushButton#btnFilterChip {{
                background-color: #FFFFFF;
                color: {t.text_secondary};
                border: 1px solid {t.border};
                border-radius: 11px;
                padding: 3px 10px;
                font-size: 8.5pt;
                font-weight: 600;
            }}
            QPushButton#btnFilterChip:hover {{
                border-color: {t.accent_primary};
                color: {t.text_primary};
            }}
            QPushButton#btnFilterChip:checked {{
                background-color: rgba(124, 58, 237, 0.14);
                border-color: {t.accent_primary};
                color: {t.accent_primary};
            }}
            QListWidget#lstCompanies, QListWidget#lstCompanyActiveTickets, QListWidget#lstCompanyArchivedTickets {{
                background-color: #FFFFFF;
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 5px;
            }}
            QListWidget#lstCompanies::item, QListWidget#lstCompanyActiveTickets::item, QListWidget#lstCompanyArchivedTickets::item {{
                padding: 6px 8px;
                border-bottom: 1px solid #E2E8F0;
            }}
            QListWidget#lstCompanies::item:selected, QListWidget#lstCompanyActiveTickets::item:selected, QListWidget#lstCompanyArchivedTickets::item:selected {{
                background-color: rgba(124, 58, 237, 0.14);
                border-left: 3px solid {t.accent_primary};
                color: {t.text_primary};
            }}
        """


def build_m365_launcher_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
            QWidget#m365LauncherWorkspace, QWidget#m365CatalogContent,
            QWidget#m365LauncherWorkspace QScrollArea { background-color: #1e1e1e; }
            QWidget#m365LauncherWorkspace QGroupBox {
                background-color: #252526; border: 1px solid #444444;
                border-radius: 4px; margin-top: 9px; color: #cccccc;
            }
            QWidget#m365LauncherWorkspace QGroupBox::title {
                subcontrol-origin: margin; left: 8px; padding: 0 3px;
            }
            QWidget#m365LauncherWorkspace QComboBox,
            QWidget#m365LauncherWorkspace QPlainTextEdit,
            QWidget#m365LauncherWorkspace QSpinBox {
                background-color: #2d2d30; color: #cccccc;
                border: 1px solid #444444; border-radius: 3px; padding: 4px;
            }
            QWidget#m365LauncherWorkspace QComboBox QAbstractItemView {
                background-color: #2d2d30; color: #cccccc;
                selection-background-color: #094771;
            }
        """
    t = get_theme_tokens(mode)
    return f"""
            QWidget#m365LauncherWorkspace, QWidget#m365CatalogContent,
            QWidget#m365LauncherWorkspace QScrollArea {{
                background-color: {t.window_bg};
                color: {t.text_primary};
            }}
            QWidget#m365LauncherWorkspace QGroupBox {{
                background-color: {t.card_bg_hex};
                border: 1px solid {t.border};
                border-radius: 6px;
                margin-top: 9px;
                color: {t.text_heading};
            }}
            QWidget#m365LauncherWorkspace QGroupBox::title {{
                subcontrol-origin: margin; left: 8px; padding: 0 4px;
                background-color: #FFFFFF;
            }}
            QWidget#m365LauncherWorkspace QComboBox,
            QWidget#m365LauncherWorkspace QPlainTextEdit,
            QWidget#m365LauncherWorkspace QSpinBox {{
                background-color: #FFFFFF;
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 4px;
                padding: 4px;
            }}
            QWidget#m365LauncherWorkspace QComboBox QAbstractItemView {{
                background-color: #FFFFFF;
                color: {t.text_primary};
                selection-background-color: #EDE9FE;
                selection-color: {t.text_primary};
            }}
        """


def build_command_palette_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
            #commandPaletteDialog {
                background-color: #0b101d;
                border: 1px solid #38bdf8;
                border-radius: 10px;
            }
        """
    t = get_theme_tokens(mode)
    return f"""
            #commandPaletteDialog {{
                background-color: {t.window_bg};
                border: 1px solid {t.accent_primary};
                border-radius: 10px;
            }}
        """


def build_screenshot_ocr_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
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
    t = get_theme_tokens(mode)
    return f"""
            QDialog {{
                background-color: {t.window_bg};
                color: {t.text_primary};
            }}
            QLabel#HeaderTitle {{
                color: {t.text_heading};
                font-size: 11.5pt;
                font-weight: 800;
            }}
            QLabel#ScreenshotOcrMeta {{
                color: {t.text_secondary};
                font-size: 8.5pt;
                font-weight: 600;
            }}
            QLabel#ScreenshotOcrStatus {{
                background-color: {t.success_bg};
                color: {t.success_text};
                border: 1px solid {t.success_border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 8.8pt;
                font-weight: 600;
            }}
            QLabel#ScreenshotOcrError {{
                background-color: {t.error_bg};
                color: {t.error_text};
                border: 1px solid {t.error_border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 8.8pt;
                font-weight: 600;
            }}
            QPlainTextEdit {{
                background-color: {t.editor_bg};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 7px;
                padding: 8px;
                font-family: Consolas, monospace;
                font-size: 9.5pt;
            }}
        """


def build_ai_preview_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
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
    t = get_theme_tokens(mode)
    return f"""
            QDialog {{
                background-color: {t.window_bg};
                color: {t.text_primary};
            }}
            QLabel#AiPreviewTitle {{
                color: {t.text_heading};
                font-size: 11.5pt;
                font-weight: 700;
            }}
            QLabel#AiPreviewStatus {{
                color: {t.text_secondary};
                font-size: 8.5pt;
                font-weight: 600;
            }}
            QLabel#AiPreviewBannerWarning {{
                background-color: {t.warning_bg};
                color: {t.warning_text};
                border: 1px solid {t.warning_border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 9pt;
            }}
            QLabel#AiPreviewBannerError {{
                background-color: {t.error_bg};
                color: {t.error_text};
                border: 1px solid {t.error_border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 9pt;
            }}
            QPlainTextEdit {{
                background-color: {t.editor_bg};
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 8px;
                font-family: Consolas, monospace;
                font-size: 9.5pt;
            }}
        """


def build_find_replace_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
            FindReplaceBar {
                background-color: #252526;
                border: 1px solid #454545;
                border-radius: 6px;
            }
            QLineEdit {
                background-color: #3c3c3c;
                color: #cccccc;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 3px 6px;
                font-size: 12px;
            }
            QLineEdit:focus {
                border: 1px solid #007acc;
            }
            QPushButton, QToolButton {
                background-color: transparent;
                color: #cccccc;
                border: none;
                border-radius: 3px;
                padding: 3px 6px;
                font-size: 12px;
            }
            QPushButton:hover, QToolButton:hover {
                background-color: #3e3e42;
            }
            QToolButton:checked {
                background-color: #094771;
                color: #ffffff;
                border: 1px solid #007acc;
            }
            QLabel {
                color: #858585;
                font-size: 11px;
                padding: 0 4px;
            }
        """
    t = get_theme_tokens(mode)
    return f"""
            FindReplaceBar {{
                background-color: {t.card_bg_hex};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}
            QLineEdit {{
                background-color: #FFFFFF;
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 3px;
                padding: 3px 6px;
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border: 1px solid {t.accent_primary};
            }}
            QPushButton, QToolButton {{
                background-color: transparent;
                color: {t.text_primary};
                border: none;
                border-radius: 3px;
                padding: 3px 6px;
                font-size: 12px;
            }}
            QPushButton:hover, QToolButton:hover {{
                background-color: {t.surface_bg};
            }}
            QToolButton:checked {{
                background-color: #EDE9FE;
                color: {t.accent_primary};
                border: 1px solid {t.accent_primary};
            }}
            QLabel {{
                color: {t.text_secondary};
                font-size: 11px;
                padding: 0 4px;
            }}
        """


def build_selection_mini_bar_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return (
            "QFrame#selectionMiniBar {"
            "  background-color: #1e293b;"
            "  border: 1px solid #38bdf8;"
            "  border-radius: 7px;"
            "}"
            "QFrame#selectionMiniBar QToolButton {"
            "  background: transparent;"
            "  color: #e2e8f0;"
            "  border: 1px solid transparent;"
            "  border-radius: 4px;"
            "  padding: 2px 6px;"
            "  font-weight: 600;"
            "}"
            "QFrame#selectionMiniBar QToolButton:hover {"
            "  background-color: #334155;"
            "  border-color: #38bdf8;"
            "}"
            "QFrame#selectionMiniBar QToolButton:checked {"
            "  background-color: #0284c7;"
            "  color: #ffffff;"
            "}"
        )
    t = get_theme_tokens(mode)
    return (
        "QFrame#selectionMiniBar {"
        f"  background-color: {t.card_bg_hex};"
        f"  border: 1px solid {t.accent_primary};"
        "  border-radius: 7px;"
        "}"
        "QFrame#selectionMiniBar QToolButton {"
        "  background: transparent;"
        f"  color: {t.text_primary};"
        "  border: 1px solid transparent;"
        "  border-radius: 4px;"
        "  padding: 2px 6px;"
        "  font-weight: 600;"
        "}"
        "QFrame#selectionMiniBar QToolButton:hover {"
        f"  background-color: {t.surface_bg};"
        f"  border-color: {t.accent_primary};"
        "}"
        "QFrame#selectionMiniBar QToolButton:checked {"
        f"  background-color: {t.accent_primary};"
        "  color: #FFFFFF;"
        "}"
    )


def build_stopwatch_stylesheets(theme_mode: str = "dark") -> dict[str, str]:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return {
            "time_idle": (
                "font-family: Consolas, 'Courier New', monospace; "
                "font-size: 11px; font-weight: bold; "
                "color: #9cdcfe; padding: 2px 6px; "
                "background-color: #1e1e1e; border: 1px solid #3c3c3c; border-radius: 3px;"
            ),
            "btn_toggle": """
                QPushButton {
                    font-size: 11px;
                    font-weight: bold;
                    padding: 1px 4px;
                    background-color: #2d2d30;
                    color: #4ec9b0;
                    border: 1px solid #3c3c3c;
                    border-radius: 3px;
                }
                QPushButton:hover {
                    background-color: #3e3e42;
                    border-color: #4ec9b0;
                }
                QPushButton:pressed {
                    background-color: #0e639c;
                }
            """,
            "btn_reset": """
                QPushButton {
                    font-size: 12px;
                    padding: 1px 4px;
                    background-color: #2d2d30;
                    color: #cccccc;
                    border: 1px solid #3c3c3c;
                    border-radius: 3px;
                }
                QPushButton:hover {
                    background-color: #3e3e42;
                    color: #ffffff;
                }
            """,
        }
    t = get_theme_tokens(mode)
    return {
        "time_idle": (
            "font-family: Consolas, 'Courier New', monospace; "
            "font-size: 11px; font-weight: bold; "
            f"color: {t.text_heading}; padding: 2px 6px; "
            f"background-color: #FFFFFF; border: 1px solid {t.border}; border-radius: 3px;"
        ),
        "btn_toggle": f"""
            QPushButton {{
                font-size: 11px;
                font-weight: bold;
                padding: 1px 4px;
                background-color: #FFFFFF;
                color: {t.success_text};
                border: 1px solid {t.border};
                border-radius: 3px;
            }}
            QPushButton:hover {{
                background-color: {t.success_bg};
                border-color: {t.success_text};
            }}
            QPushButton:pressed {{
                background-color: {t.surface_alt_bg};
            }}
        """,
        "btn_reset": f"""
            QPushButton {{
                font-size: 12px;
                padding: 1px 4px;
                background-color: #FFFFFF;
                color: {t.text_secondary};
                border: 1px solid {t.border};
                border-radius: 3px;
            }}
            QPushButton:hover {{
                background-color: {t.surface_bg};
                color: {t.text_primary};
            }}
        """,
    }


def build_active_ticket_sidebar_stylesheets(theme_mode: str = "dark") -> dict[str, str]:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return {
            "header_card": """
                QFrame#m365TicketHeaderCard {
                    background-color: #161b22;
                    border: 1px solid #30363d;
                    border-radius: 6px;
                }
            """,
            "ticket_id": "color: #58a6ff; font-weight: bold; font-size: 13px;",
            "ticket_client": "color: #8b949e; font-size: 11px;",
            "ticket_subject": "color: #c9d1d9; font-size: 11px;",
            "stopwatch_lbl": (
                "font-family: Consolas, monospace; font-size: 11px; font-weight: bold; "
                "color: #9cdcfe; background-color: #0d1117; border: 1px solid #30363d; "
                "border-radius: 3px; padding: 2px 6px;"
            ),
            "btn_sw_toggle": """
                QPushButton {
                    font-size: 11px; font-weight: bold; background-color: #21262d;
                    color: #4ec9b0; border: 1px solid #30363d; border-radius: 3px;
                }
                QPushButton:hover { background-color: #30363d; border-color: #4ec9b0; }
            """,
            "btn_sw_reset": """
                QPushButton {
                    font-size: 12px; background-color: #21262d;
                    color: #c9d1d9; border: 1px solid #30363d; border-radius: 3px;
                }
                QPushButton:hover { background-color: #30363d; color: #ffffff; }
            """,
            "corner_btn": """
                QToolButton {
                    background-color: transparent;
                    color: #8b949e;
                    border: none;
                    border-radius: 4px;
                    font-size: 12px;
                }
                QToolButton:hover {
                    background-color: #30363d;
                    color: #f0f6fc;
                }
            """,
        }
    t = get_theme_tokens(mode)
    return {
        "header_card": f"""
            QFrame#m365TicketHeaderCard {{
                background-color: {t.card_bg_hex};
                border: 1px solid {t.border};
                border-radius: 6px;
            }}
        """,
        "ticket_id": f"color: {t.accent_secondary}; font-weight: bold; font-size: 13px;",
        "ticket_client": f"color: {t.text_secondary}; font-size: 11px;",
        "ticket_subject": f"color: {t.text_primary}; font-size: 11px;",
        "stopwatch_lbl": (
            "font-family: Consolas, monospace; font-size: 11px; font-weight: bold; "
            f"color: {t.text_heading}; background-color: #FFFFFF; border: 1px solid {t.border}; "
            "border-radius: 3px; padding: 2px 6px;"
        ),
        "btn_sw_toggle": f"""
            QPushButton {{
                font-size: 11px; font-weight: bold; background-color: #FFFFFF;
                color: {t.success_text}; border: 1px solid {t.border}; border-radius: 3px;
            }}
            QPushButton:hover {{ background-color: {t.success_bg}; border-color: {t.success_text}; }}
        """,
        "btn_sw_reset": f"""
            QPushButton {{
                font-size: 12px; background-color: #FFFFFF;
                color: {t.text_secondary}; border: 1px solid {t.border}; border-radius: 3px;
            }}
            QPushButton:hover {{ background-color: {t.surface_bg}; color: {t.text_primary}; }}
        """,
        "corner_btn": f"""
            QToolButton {{
                background-color: transparent;
                color: {t.text_secondary};
                border: none;
                border-radius: 4px;
                font-size: 12px;
            }}
            QToolButton:hover {{
                background-color: {t.surface_bg};
                color: {t.text_primary};
            }}
        """,
    }


def build_resize_image_dialog_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return """
            QDialog {
                background-color: #050311;
                color: #f1f5f9;
            }
            QLabel {
                color: #e2e8f0;
                background: transparent;
            }
            QFrame#cyberInspectorPanel {
                background: transparent;
                border: none;
            }
            QFrame#annotationToolbar, QFrame#contextOptionsToolbar {
                background: transparent;
                border: none;
            }
            QTabWidget#inspectorTabs::pane {
                background: #0d1222;
                border: 1px solid #26304d;
                border-radius: 8px;
                padding: 4px;
            }
            QTabWidget#inspectorTabs QTabBar::tab {
                background: #141a2e;
                color: #94a3b8;
                border: 1px solid #26304d;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                padding: 5px 10px;
                font-size: 8.5pt;
                font-weight: 600;
                margin-right: 2px;
            }
            QTabWidget#inspectorTabs QTabBar::tab:selected {
                background: #1e2942;
                color: #38bdf8;
                border-color: #38bdf8;
            }
            QListWidget#layersList {
                background: #0b0f1c;
                color: #e2e8f0;
                border: 1px solid #26304d;
                border-radius: 6px;
                padding: 2px;
            }
            QListWidget#layersList::item {
                border-radius: 4px;
                padding: 1px;
            }
            QListWidget#layersList::item:selected {
                background: rgba(56, 189, 248, 0.24);
                border: 1px solid #38bdf8;
            }
            QComboBox {
                background: #141a2e;
                color: #e2e8f0;
                border: 1px solid #2d3756;
                border-radius: 5px;
                padding: 2px 6px;
                font-size: 8.5pt;
            }
            QComboBox:hover {
                border-color: #38bdf8;
            }
            QComboBox QAbstractItemView {
                background: #0f172a;
                color: #e2e8f0;
                selection-background-color: #0284c7;
                border: 1px solid #334155;
            }
            QSlider::groove:horizontal {
                height: 4px;
                background: #232d47;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #38bdf8;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                width: 12px;
                height: 12px;
                margin: -4px 0;
                border-radius: 6px;
                background: #ffffff;
                border: 1.5px solid #38bdf8;
            }
            QSpinBox {
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #31126b,
                    stop: 0.45 #0e3163,
                    stop: 1 #520f5e
                );
                color: #7df9ff;
                font-weight: 700;
                font-family: Consolas, 'Segoe UI', monospace;
                border: 2px solid transparent;
                border-radius: 6px;
                padding: 4px 8px;
                selection-background-color: #ff007f;
                selection-color: #ffffff;
            }
            QSpinBox:hover {
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #481899,
                    stop: 0.5 #0d4b8c,
                    stop: 1 #7a147c
                );
                color: #ffffff;
            }
            QSpinBox:focus {
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #5b21b6,
                    stop: 0.5 #0284c7,
                    stop: 1 #be185d
                );
                color: #ffffff;
            }
            QSpinBox::up-button, QSpinBox::down-button {
                subcontrol-origin: border;
                width: 19px;
                border: none;
                background: transparent;
            }
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {
                background: rgba(0, 240, 255, 0.25);
                border-radius: 3px;
            }
            QSpinBox::up-arrow, QSpinBox::down-arrow {
                image: none;
                width: 0px;
                height: 0px;
            }
            QCheckBox {
                color: #e0f2fe;
                font-weight: 600;
                spacing: 6px;
                background: transparent;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1.5px solid #00f0ff;
                background: #120b2c;
            }
            QCheckBox::indicator:hover {
                border-color: #ff00e5;
            }
            QCheckBox::indicator:checked {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ff007f, stop:1 #00f0ff);
                border-color: #ffffff;
            }
        """
    t = get_theme_tokens(mode)
    return f"""
            QDialog {{
                background-color: {t.window_bg};
                color: {t.text_primary};
            }}
            QLabel {{
                color: {t.text_primary};
                background: transparent;
            }}
            QFrame#cyberInspectorPanel {{
                background: transparent;
                border: none;
            }}
            QFrame#annotationToolbar, QFrame#contextOptionsToolbar {{
                background: transparent;
                border: none;
            }}
            QTabWidget#inspectorTabs::pane {{
                background: #FFFFFF;
                border: 1px solid {t.border};
                border-radius: 8px;
                padding: 4px;
            }}
            QTabWidget#inspectorTabs QTabBar::tab {{
                background: #F1F5F9;
                color: #475569;
                border: 1px solid {t.border};
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                padding: 5px 10px;
                font-size: 8.5pt;
                font-weight: 600;
                margin-right: 2px;
            }}
            QTabWidget#inspectorTabs QTabBar::tab:selected {{
                background: #FFFFFF;
                color: {t.accent_primary};
                border-color: {t.accent_primary};
            }}
            QListWidget#layersList {{
                background: #F8FAFC;
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 6px;
                padding: 2px;
            }}
            QListWidget#layersList::item {{
                border-radius: 4px;
                padding: 1px;
            }}
            QListWidget#layersList::item:selected {{
                background: rgba(124, 58, 237, 0.14);
                border: 1px solid {t.accent_primary};
            }}
            QComboBox {{
                background: #FFFFFF;
                color: {t.text_primary};
                border: 1px solid {t.border};
                border-radius: 5px;
                padding: 2px 6px;
                font-size: 8.5pt;
            }}
            QComboBox:hover {{
                border-color: {t.accent_primary};
            }}
            QSlider::groove:horizontal {{
                height: 4px;
                background: #CBD5E1;
                border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{
                background: {t.accent_primary};
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                width: 12px;
                height: 12px;
                margin: -4px 0;
                border-radius: 6px;
                background: #FFFFFF;
                border: 1.5px solid {t.accent_primary};
            }}
            QSpinBox {{
                background: #FFFFFF;
                color: {t.accent_primary};
                font-weight: 700;
                font-family: Consolas, 'Segoe UI', monospace;
                border: 1.5px solid {t.border};
                border-radius: 6px;
                padding: 4px 8px;
                selection-background-color: {t.selection_bg};
                selection-color: {t.selection_text};
            }}
            QSpinBox:hover {{
                border-color: {t.accent_secondary};
            }}
            QSpinBox:focus {{
                border-color: {t.accent_primary};
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                subcontrol-origin: border;
                width: 19px;
                border: none;
                background: transparent;
            }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
                background: rgba(124, 58, 237, 0.14);
                border-radius: 3px;
            }}
            QSpinBox::up-arrow, QSpinBox::down-arrow {{
                image: none;
                width: 0px;
                height: 0px;
            }}
            QCheckBox {{
                color: {t.text_primary};
                font-weight: 600;
                spacing: 6px;
                background: transparent;
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1.5px solid {t.accent_secondary};
                background: #FFFFFF;
            }}
            QCheckBox::indicator:hover {{
                border-color: {t.accent_primary};
            }}
            QCheckBox::indicator:checked {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t.accent_secondary}, stop:1 {t.accent_primary});
                border-color: {t.accent_primary};
            }}
        """


def build_inline_picker_stylesheet(theme_mode: str = "dark") -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode != THEME_MODE_LIGHT:
        return (
            "QFrame#inlineTicketPicker {"
            "  background-color: rgba(13, 20, 38, 0.92);"
            "  border: 1px solid rgba(56, 189, 248, 0.35);"
            "  border-radius: 6px;"
            "}"
        )
    t = get_theme_tokens(mode)
    return (
        "QFrame#inlineTicketPicker {"
        f"  background-color: {t.card_bg_hex};"
        f"  border: 1px solid {t.border};"
        "  border-radius: 6px;"
        "}"
    )
