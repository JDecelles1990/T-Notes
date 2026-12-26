"""Tests for SettingsDialog fullscreen default, removed ticket prefix, and animated gradient letters."""

from __future__ import annotations

import ast
from pathlib import Path
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
)

from src.ui.components.cyber_popup_chrome import (
    CyberAnimatedComboTextEffect,
    CyberAnimatedGroupBoxTitleEffect,
    CyberAnimatedInputTextEffect,
    CyberAnimatedTextGradientEffect,
    CyberAnimatedToggleTextEffect,
    CyberColorChangingButtonEffect,
    _groupbox_title_geometry,
)
from src.ui.dialogs.settings_dialog import SettingsDialog


def test_settings_dialog_opens_maximized_by_default_and_toggles_restore(qapp):
    dlg = SettingsDialog({"theme_mode": "dark"})
    try:
        assert bool(dlg.windowState() & Qt.WindowState.WindowMaximized)
        chrome = dlg._cyber_popup_chrome
        assert chrome.title_bar.btn_maximize.text() == "❐"

        dlg.show()
        qapp.processEvents()
        assert dlg.isMaximized() or bool(dlg.windowState() & Qt.WindowState.WindowMaximized)
        assert chrome.title_bar.btn_maximize.text() == "❐"

        # Restore toggles cleanly to normal size (960x720) with ⬜ glyph
        chrome.title_bar.toggle_maximize_restore()
        qapp.processEvents()
        assert not dlg.isMaximized()
        assert chrome.title_bar.btn_maximize.text() == "⬜"
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_settings_dialog_removes_default_ticket_prefix(qapp):
    raw_settings = {"ticket_prefix": "SYNTH-", "auto_save_delay_ms": "1500"}
    dlg = SettingsDialog(raw_settings)
    try:
        assert not hasattr(dlg, "txt_prefix")
        labels = [lbl.text() for lbl in dlg.findChildren(QLabel)]
        assert all("Default Ticket Prefix" not in txt for txt in labels)
        saved = dlg.get_settings()
        assert "ticket_prefix" not in saved
        # Existing input dictionary is never mutated
        assert raw_settings["ticket_prefix"] == "SYNTH-"
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_settings_dialog_animates_all_letters_dark_and_light(qapp):
    dlg = SettingsDialog({"theme_mode": "dark", "technician_name": "Jordan Example"})
    try:
        dlg.show()
        qapp.processEvents()

        # Verify every text-bearing widget class has an animated gradient effect attached
        assert all(
            isinstance(getattr(w, "_cyber_text_grad_fx", None), CyberAnimatedTextGradientEffect)
            for w in dlg.findChildren(QLabel)
            if not bool(w.property("cyberColorBox"))
        )
        assert all(
            isinstance(getattr(w, "_cyber_group_text_fx", None), CyberAnimatedGroupBoxTitleEffect)
            for w in dlg.findChildren(QGroupBox)
        )
        assert all(
            isinstance(getattr(w, "_cyber_toggle_text_fx", None), CyberAnimatedToggleTextEffect)
            for w in dlg.findChildren(QCheckBox) + dlg.findChildren(QRadioButton)
        )
        assert all(
            isinstance(getattr(w, "_cyber_combo_text_fx", None), CyberAnimatedComboTextEffect)
            for w in dlg.findChildren(QComboBox)
            if not w.isEditable()
        )
        assert all(
            isinstance(getattr(w, "_cyber_input_text_fx", None), CyberAnimatedInputTextEffect)
            for w in dlg.findChildren(QLineEdit) + dlg.findChildren(QPlainTextEdit)
            if not (isinstance(w, QLineEdit) and isinstance(w.parentWidget(), QComboBox))
        )
        # QSpinBox internal lineEdit receives input gradient text too
        for spin in dlg.findChildren(QSpinBox):
            assert isinstance(getattr(spin.lineEdit(), "_cyber_input_text_fx", None), CyberAnimatedInputTextEffect)
        for btn in dlg.findChildren(QPushButton):
            fx = getattr(btn, "_cyber_color_btn_fx", None)
            if isinstance(fx, CyberColorChangingButtonEffect):
                assert fx._animated_text_gradient is True

        # Render Dark mode before and after advancing phase -> pixels change on letters!
        def _grab_diff(widget) -> bool:
            img_a: QImage = widget.grab().toImage()
            dlg._cyber_clock.advance(0.32)
            qapp.processEvents()
            img_b: QImage = widget.grab().toImage()
            assert not img_a.isNull() and not img_b.isNull()
            w, h = img_a.width(), img_a.height()
            return any(
                img_a.pixelColor(x, y) != img_b.pixelColor(x, y)
                for y in range(0, h, max(1, h // 12))
                for x in range(0, w, max(1, w // 24))
            )

        assert _grab_diff(dlg.hdr_label)
        assert _grab_diff(dlg.chk_autostart)
        assert _grab_diff(dlg.combo_close_action)
        assert _grab_diff(dlg.txt_technician_name)
        assert _grab_diff(dlg.btn_save)

        # Light mode smoke & live theme propagation
        dlg.apply_theme("light")
        qapp.processEvents()
        assert dlg.hdr_label._cyber_text_grad_fx._theme_mode == "light"
        assert dlg.chk_autostart._cyber_toggle_text_fx._theme_mode == "light"
        assert dlg.combo_close_action._cyber_combo_text_fx._theme_mode == "light"
        assert dlg.txt_technician_name._cyber_input_text_fx._theme_mode == "light"
        assert _grab_diff(dlg.hdr_label)
        assert not dlg.grab().isNull()
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_settings_groupbox_neon_circles_title_without_strikethrough(qapp):
    dlg = SettingsDialog({"theme_mode": "dark"})
    try:
        dlg.show()
        qapp.processEvents()

        for mode in ("dark", "light"):
            dlg.apply_theme(mode)
            qapp.processEvents()

            boxes = dlg.findChildren(QGroupBox)
            assert len(boxes) >= 8

            for box in boxes:
                overlay = box._cyber_shiny_frame.overlay
                text_rect, pill_rect, _pill_radius = _groupbox_title_geometry(box)
                assert pill_rect.isValid(), f"{mode}: invalid pill_rect for {box.title()}"
                assert overlay.width() > 0 and overlay.height() > 0

                img = QImage(overlay.size(), QImage.Format.Format_ARGB32)
                img.fill(Qt.GlobalColor.transparent)
                overlay.render(img)

                # 1. No strike-through: interior midline band across title letters has alpha == 0
                mid_y = int(round(text_rect.center().y()))
                x_start = int(text_rect.left()) + 2
                x_end = int(text_rect.right()) - 2
                assert x_end > x_start, f"{mode}: narrow text_rect for {box.title()}"
                for y in (mid_y - 2, mid_y, mid_y + 2):
                    for x in range(x_start, x_end + 1):
                        assert img.pixelColor(x, y).alpha() == 0, (
                            f"{mode} {box.title()}: overlay painted at ({x}, {y}) "
                            f"alpha={img.pixelColor(x, y).alpha()}"
                        )

                # 2. Circled by neon: both top and bottom capsule borders have visible alpha
                mid_x = int(round(text_rect.center().x()))
                top_max_alpha = max(
                    img.pixelColor(mid_x, y).alpha()
                    for y in range(max(0, int(pill_rect.top()) - 1), int(pill_rect.top()) + 3)
                )
                bot_max_alpha = max(
                    img.pixelColor(mid_x, y).alpha()
                    for y in range(int(pill_rect.bottom()) - 2, min(img.height(), int(pill_rect.bottom()) + 2))
                )
                assert top_max_alpha > 40, f"{mode} {box.title()}: missing top pill border ({top_max_alpha})"
                assert bot_max_alpha > 40, f"{mode} {box.title()}: missing bottom pill border ({bot_max_alpha})"

                # 3. Continuous box contour to the right of the title capsule
                contour_y = int(round(pill_rect.center().y()))
                rx_start = int(pill_rect.right()) + 12
                rx_end = min(img.width() - 12, int(pill_rect.right()) + 80)
                if rx_end > rx_start:
                    right_max_alpha = max(
                        img.pixelColor(x, contour_y).alpha() for x in range(rx_start, rx_end + 1)
                    )
                    assert right_max_alpha > 40, (
                        f"{mode} {box.title()}: missing right box contour ({right_max_alpha})"
                    )
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_settings_and_cyber_popup_layer_integrity():
    root = Path(__file__).resolve().parent.parent
    sql_re = re.compile(
        r"\b(?:SELECT\s+(?:\*|\w+)\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|ALTER\s+TABLE|CREATE\s+TABLE)\b",
        re.IGNORECASE,
    )
    for rel in ("src/ui/dialogs/settings_dialog.py", "src/ui/components/cyber_popup_chrome.py"):
        path = root / rel
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name != "sqlite3" for alias in node.names), path
            if isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3", path
        assert sql_re.search(src) is None, path
