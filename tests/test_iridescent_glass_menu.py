"""Unit, native Qt, Main+Detached parity, and AST integrity tests for IridescentGlassMenu."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import re

from PySide6.QtCore import QCoreApplication, QPoint, Qt
from PySide6.QtGui import QAction, QImage, QPixmap, QTextCursor
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QWidget
import pytest

from src.core.glass_menu_fx import (
    DARK_GLASS_MENU_STOPS,
    AuroraOrbFrame,
    compute_glass_menu_orbs,
    compute_glass_menu_rim_angle,
)
from src.core.iridescent_fx import is_offscreen_platform_env
from src.services.settings_service import SettingsService
from src.ui.components.auto_width_combo import AutoWidthComboBox
from src.ui.components.iridescent_glass_menu import (
    GlassComboPopupFilter,
    IridescentGlassMenu,
    install_glass_combobox_popup,
    is_global_glass_menu_enabled,
    set_global_glass_menu_enabled,
)
from src.ui.components.selection_mini_bar import SelectionMiniBar
from src.ui.components.system_tray import TechPadSystemTray
from src.ui.dialogs.settings_dialog import SettingsDialog
from test_ui_integration import main_window  # noqa: F401


def _collect_nested_submenus(menu: IridescentGlassMenu) -> list:
    subs = []
    for act in menu.actions():
        sub = act.menu()
        if sub is not None:
            subs.append(sub)
            if isinstance(sub, IridescentGlassMenu):
                subs.extend(_collect_nested_submenus(sub))
    return subs


def test_glass_menu_fx_pure_math_bounds_continuity_and_custom_palette() -> None:
    custom_palette = ("#FFFFFF", "#0EA5E9", "#10B981")
    prev_orbs = None
    for step in range(40):
        phase = step * 0.15
        orbs = compute_glass_menu_orbs(phase)
        assert len(orbs) == 3
        for idx, orb in enumerate(orbs):
            assert isinstance(orb, AuroraOrbFrame)
            assert 0.0 <= orb.cx_norm <= 1.0
            assert 0.0 <= orb.cy_norm <= 1.0
            assert orb.radius_norm > 0.0
            assert all(0 <= ch <= 255 for ch in orb.rgb)
            assert 0.0 <= orb.alpha <= 0.22 + 1e-9
            if prev_orbs is not None:
                # Smooth continuity between adjacent phase samples
                assert math.hypot(orb.cx_norm - prev_orbs[idx].cx_norm, orb.cy_norm - prev_orbs[idx].cy_norm) < 0.15
        prev_orbs = orbs

        angle = compute_glass_menu_rim_angle(phase)
        assert 0.0 <= angle < 360.0

    scaled = compute_glass_menu_orbs(1.25, palette=custom_palette, alpha_scale=0.5)
    assert len(scaled) == 3
    assert all(orb.alpha <= 0.11 + 1e-9 for orb in scaled)


def test_glass_menu_flags_submenus_painting_and_timer_lifecycle(qapp: QApplication) -> None:
    prev_global = is_global_glass_menu_enabled()
    try:
        for anim_flag in (True, False):
            menu = IridescentGlassMenu(animated=anim_flag)
            try:
                assert menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
                flags = menu.windowFlags()
                assert bool(flags & Qt.WindowType.Popup)
                assert bool(flags & Qt.WindowType.FramelessWindowHint)
                assert bool(flags & Qt.WindowType.NoDropShadowWindowHint)

                act_enabled = menu.addAction("Copy")
                menu.addSeparator()
                act_disabled = menu.addAction("Disabled Action")
                act_disabled.setEnabled(False)
                sub = menu.addMenu("✨ Local AI (Ollama)")
                assert isinstance(sub, IridescentGlassMenu)
                assert sub.animated is anim_flag
                sub.addAction("Summarize")

                menu.ensurePolished()
                menu.resize(menu.sizeHint())
                menu.setActiveAction(act_enabled)

                # Paint frame onto offscreen pixmap to exercise paintEvent cleanly
                pixmap = QPixmap(max(120, menu.width()), max(100, menu.height()))
                pixmap.fill(Qt.GlobalColor.transparent)
                menu.render(pixmap)
                assert not pixmap.isNull()

                # Show / Hide / Close lifecycle verifies timer start & zero idle CPU stop
                menu.popup(QPoint(40, 40))
                QCoreApplication.processEvents()
                if anim_flag and not is_offscreen_platform_env():
                    assert menu._anim_timer.isActive() is True
                else:
                    assert menu._anim_timer.isActive() is False

                menu.hide()
                QCoreApplication.processEvents()
                assert menu._anim_timer.isActive() is False

                menu.popup(QPoint(40, 40))
                QCoreApplication.processEvents()
                menu.close()
                QCoreApplication.processEvents()
                assert menu._anim_timer.isActive() is False
            finally:
                menu.close()
                menu.deleteLater()
                QCoreApplication.processEvents()
    finally:
        set_global_glass_menu_enabled(prev_global)


def test_editor_context_menu_main_and_detached_parity_and_live_setting_toggle(
    main_window,
    qapp: QApplication,
) -> None:
    prev_global = is_global_glass_menu_enabled()
    try:
        # 1. Verify MainWindow editor context menu (without and with selection)
        main_window.show()
        QCoreApplication.processEvents()
        main_ed = main_window._get_active_editor()
        assert main_ed is not None
        main_ed.setPlainText("Alpha context test line")

        menu_no_sel = main_ed.create_custom_context_menu(QPoint(8, 8))
        try:
            assert isinstance(menu_no_sel, IridescentGlassMenu)
            labels = [a.text() for a in menu_no_sel.actions() if not a.isSeparator()]
            assert any("Paste" in lbl for lbl in labels)
            assert any("Select All" in lbl for lbl in labels)
            nested = _collect_nested_submenus(menu_no_sel)
            assert nested and all(isinstance(s, IridescentGlassMenu) for s in nested)
        finally:
            menu_no_sel.close()
            menu_no_sel.deleteLater()

        cursor = main_ed.textCursor()
        cursor.setPosition(0)
        cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
        main_ed.setTextCursor(cursor)

        menu_sel = main_ed.create_custom_context_menu(QPoint(8, 8))
        try:
            assert isinstance(menu_sel, IridescentGlassMenu)
            sel_labels = [a.text() for a in menu_sel.actions() if not a.isSeparator()]
            assert any("Copy" in lbl for lbl in sel_labels)
            assert any("Translate Selection" in lbl for lbl in sel_labels)
            assert any("Wrap Selection in Rounded Box" in lbl for lbl in sel_labels)
        finally:
            menu_sel.close()
            menu_sel.deleteLater()

        # 2. Detach a second ticket into DetachedTicketWindow and verify 1:1 parity
        main_window.create_new_tab()
        det_ed = main_window._get_active_editor()
        det_ed.setPlainText("Detached window glass menu text")
        det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
        assert det_win is not None
        QCoreApplication.processEvents()

        det_active_ed = det_win.get_active_editor()
        assert det_active_ed is not None
        det_cur = det_active_ed.textCursor()
        det_cur.setPosition(0)
        det_cur.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
        det_active_ed.setTextCursor(det_cur)

        det_menu = det_active_ed.create_custom_context_menu(QPoint(8, 8))
        try:
            assert isinstance(det_menu, IridescentGlassMenu)
            det_labels = [a.text() for a in det_menu.actions() if not a.isSeparator()]
            assert any("Copy" in lbl for lbl in det_labels)
            assert any("Translate Selection" in lbl for lbl in det_labels)
            det_subs = _collect_nested_submenus(det_menu)
            assert det_subs and all(isinstance(s, IridescentGlassMenu) for s in det_subs)
        finally:
            det_menu.close()
            det_menu.deleteLater()

        # 3. Verify live toggling via SettingsService updates both Main and Detached windows
        assert main_window.settings_service is not None
        main_window.settings_service.set_glass_context_menu_enabled(False)
        QCoreApplication.processEvents()
        assert is_global_glass_menu_enabled() is False
        assert main_window._glass_context_menu_enabled is False
        assert det_win._glass_context_menu_enabled is False

        static_menu = det_active_ed.create_custom_context_menu(QPoint(8, 8))
        try:
            assert isinstance(static_menu, IridescentGlassMenu)
            assert static_menu.animated is False
        finally:
            static_menu.close()
            static_menu.deleteLater()

        main_window.settings_service.set_glass_context_menu_enabled(True)
        QCoreApplication.processEvents()
        assert is_global_glass_menu_enabled() is True
        assert main_window._glass_context_menu_enabled is True
        assert det_win._glass_context_menu_enabled is True

        # 4. Verify Preferences dialog exposes the checkbox cleanly
        dlg = SettingsDialog(main_window.settings_service.get_all_settings(), parent=main_window)
        try:
            assert hasattr(dlg, "chk_glass_context_menu")
            assert dlg.chk_glass_context_menu.isChecked() is True
            dlg.chk_glass_context_menu.setChecked(False)
            assert dlg.get_settings()[SettingsService.GLASS_CONTEXT_MENU_KEY] == "false"
        finally:
            dlg.close()
            dlg.deleteLater()
            QCoreApplication.processEvents()
    finally:
        set_global_glass_menu_enabled(prev_global)


def test_editor_context_menu_no_embedded_standard_menu_widget(
    main_window,
    qapp: QApplication,
) -> None:
    """Regression guard: transplanted standard actions must NOT embed standard_menu as a child widget."""
    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    assert main_ed is not None
    main_ed.setPlainText("Regression guard sample text for context menu")

    for use_selection in (False, True):
        cursor = main_ed.textCursor()
        cursor.setPosition(0)
        if use_selection:
            cursor.setPosition(10, QTextCursor.MoveMode.KeepAnchor)
        main_ed.setTextCursor(cursor)

        menu = main_ed.create_custom_context_menu(QPoint(8, 8))
        try:
            QCoreApplication.processEvents()
            attached_submenus = {id(sub) for sub in _collect_nested_submenus(menu)}
            for child_menu in menu.findChildren(QMenu):
                assert isinstance(child_menu, IridescentGlassMenu)
                assert id(child_menu) in attached_submenus
                assert child_menu.isVisible() is False

            action_texts = {
                act.text().replace("&", ""): act
                for act in menu.actions()
                if not act.isSeparator()
            }
            for expected_prefix in ("Undo", "Redo", "Cut", "Copy", "Paste", "Select All"):
                matched = [act for txt, act in action_texts.items() if expected_prefix in txt]
                assert matched, f"Missing standard action {expected_prefix}"
                assert matched[0].parent() is menu
        finally:
            menu.close()
            menu.deleteLater()
            QCoreApplication.processEvents()


def test_dropdown_menus_glass_parity_main_and_detached(
    main_window,
    qapp: QApplication,
) -> None:
    """All toolbar, sidebar, M365, and tray dropdown menus use IridescentGlassMenu and sync live."""
    prev_global = is_global_glass_menu_enabled()
    try:
        main_window.show()
        QCoreApplication.processEvents()

        # Main toolbar dropdowns
        main_tb = main_window.toolbar
        main_dropdowns = [
            main_tb.btn_skeleton.menu(),
            main_tb.badge_menu,
            main_tb.menu_more,
            main_tb.btn_copy_note.menu(),
        ]
        assert all(isinstance(m, IridescentGlassMenu) for m in main_dropdowns)
        more_subs = _collect_nested_submenus(main_tb.menu_more)
        assert more_subs and all(isinstance(s, IridescentGlassMenu) for s in more_subs)

        # M365 workspace dropdowns & shared sidebar
        main_window.switch_workspace()
        QCoreApplication.processEvents()
        assert main_window.m365_workspace is not None
        assert isinstance(main_window.m365_workspace.live_menu, IridescentGlassMenu)
        sidebar = main_window.m365_workspace.ticket_sidebar
        sidebar_menus = [
            sidebar.btn_copy_note.menu(),
            sidebar.menu_text_features,
            sidebar.menu_badge,
            sidebar.btn_template.menu(),
        ]
        assert all(isinstance(m, IridescentGlassMenu) for m in sidebar_menus)
        main_window.show_notes_workspace()
        QCoreApplication.processEvents()

        # System tray context menu uses IridescentGlassMenu cleanly
        tray = TechPadSystemTray()
        try:
            assert isinstance(tray.contextMenu(), IridescentGlassMenu)
        finally:
            tray.hide()
            tray.deleteLater()
            QCoreApplication.processEvents()

        # Detached window toolbar & sidebar parity
        main_window.create_new_tab()
        det_ed = main_window._get_active_editor()
        det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
        assert det_win is not None
        det_win.show()
        QCoreApplication.processEvents()

        det_tb = det_win.toolbar
        det_dropdowns = [
            det_tb.btn_skeleton.menu(),
            det_tb.badge_menu,
            det_tb.menu_more,
            det_tb.btn_copy_note.menu(),
        ]
        assert all(isinstance(m, IridescentGlassMenu) for m in det_dropdowns)
        det_more_subs = _collect_nested_submenus(det_tb.menu_more)
        assert det_more_subs and all(isinstance(s, IridescentGlassMenu) for s in det_more_subs)

        # Live toggle updates persistent dropdowns in both Main and Detached
        main_window.settings_service.set_glass_context_menu_enabled(False)
        QCoreApplication.processEvents()
        assert all(m.animated is False for m in main_dropdowns)
        assert all(m.animated is False for m in det_dropdowns)
        assert main_window.m365_workspace.live_menu.animated is False

        main_window.settings_service.set_glass_context_menu_enabled(True)
        QCoreApplication.processEvents()
        assert all(m.animated is True for m in main_dropdowns)
        assert all(m.animated is True for m in det_dropdowns)
        assert main_window.m365_workspace.live_menu.animated is True
    finally:
        set_global_glass_menu_enabled(prev_global)


def test_selection_mini_bar_glass_style_lifecycle_and_focus_preservation(
    main_window,
    qapp: QApplication,
) -> None:
    prev_global = is_global_glass_menu_enabled()
    try:
        for anim_flag in (True, False):
            bar = SelectionMiniBar(animated=anim_flag)
            try:
                assert bar.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
                assert bar.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating) is True
                flags = bar.windowFlags()
                assert bool(flags & Qt.WindowType.ToolTip)
                assert bool(flags & Qt.WindowType.FramelessWindowHint)
                assert bool(flags & Qt.WindowType.WindowDoesNotAcceptFocus)
                assert bool(flags & Qt.WindowType.NoDropShadowWindowHint)

                bar.resize(bar.sizeHint())
                pixmap = QPixmap(max(160, bar.width()), max(44, bar.height()))
                pixmap.fill(Qt.GlobalColor.transparent)
                bar.render(pixmap)
                assert not pixmap.isNull()

                bar.show()
                QCoreApplication.processEvents()
                if anim_flag and not is_offscreen_platform_env():
                    assert bar._anim_timer.isActive() is True
                else:
                    assert bar._anim_timer.isActive() is False

                bar.hide()
                QCoreApplication.processEvents()
                assert bar._anim_timer.isActive() is False
            finally:
                bar.close()
                bar.deleteLater()
                QCoreApplication.processEvents()

        # Verify editor focus is preserved in both Main and Detached windows
        main_window.show()
        QCoreApplication.processEvents()
        main_ed = main_window._get_active_editor()
        main_ed.setPlainText("Glass mini bar focus test")
        main_ed.setFocus()
        c = main_ed.textCursor()
        c.setPosition(0)
        c.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
        main_ed.setTextCursor(c)
        assert main_ed.show_selection_mini_bar() is True
        assert main_ed.hasFocus() is True
        assert main_ed.selection_mini_bar.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
        main_ed.hide_selection_mini_bar()

        main_window.create_new_tab()
        det_ed = main_window._get_active_editor()
        det_ed.setPlainText("Detached mini bar focus test")
        det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
        assert det_win is not None
        det_win.show()
        QCoreApplication.processEvents()
        det_active = det_win.get_active_editor()
        det_active.setFocus()
        dc = det_active.textCursor()
        dc.setPosition(0)
        dc.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
        det_active.setTextCursor(dc)
        assert det_active.show_selection_mini_bar() is True
        assert det_active.hasFocus() is True
        assert det_active.selection_mini_bar.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
        det_active.hide_selection_mini_bar()
    finally:
        set_global_glass_menu_enabled(prev_global)


def test_combobox_glass_popup_flags_paint_and_timer_lifecycle(qapp: QApplication) -> None:
    host = QWidget()
    host.resize(320, 120)
    combo = AutoWidthComboBox(host)
    combo.addItems(["Alpha Option", "Beta Longer Option Label", "Gamma Option"])
    plain_combo = QComboBox(host)
    plain_combo.addItems(["One", "Two", "Three"])
    flt = install_glass_combobox_popup(plain_combo)
    assert isinstance(flt, GlassComboPopupFilter)

    try:
        host.show()
        QCoreApplication.processEvents()
        for target_combo in (combo, plain_combo):
            popup = target_combo.view().window()
            assert popup is not None and popup is not host
            assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground) is True
            pflags = popup.windowFlags()
            assert bool(pflags & Qt.WindowType.FramelessWindowHint)
            assert bool(pflags & Qt.WindowType.NoDropShadowWindowHint)

            target_combo.showPopup()
            QCoreApplication.processEvents()
            pixmap = QPixmap(max(140, popup.width()), max(80, popup.height()))
            pixmap.fill(Qt.GlobalColor.transparent)
            popup.render(pixmap)
            assert not pixmap.isNull()

            target_combo.hidePopup()
            QCoreApplication.processEvents()
            combo_flt = target_combo._glass_popup_filter
            assert combo_flt._anim_timer.isActive() is False
    finally:
        host.close()
        host.deleteLater()
        QCoreApplication.processEvents()


def test_ast_integrity_no_sqlite3_raw_sql_or_qgraphicsblureffect() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\s+\w+\s*(?:\(|VALUES|SELECT)|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    targets = (
        "src/core/glass_menu_fx.py",
        "src/ui/components/iridescent_glass_menu.py",
        "src/ui/components/selection_mini_bar.py",
        "src/ui/components/toolbar.py",
        "src/ui/components/active_ticket_sidebar.py",
        "src/ui/components/auto_width_combo.py",
        "src/ui/components/history_drawer.py",
        "src/ui/components/company_directory_page.py",
        "src/ui/components/system_tray.py",
        "src/ui/m365/launcher_widget.py",
        "src/ui/components/editor.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
    )
    for rel in targets:
        source = (root / rel).read_text(encoding="utf-8")
        assert "QGraphicsBlurEffect" not in source, rel
        tree = ast.parse(source, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", rel
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3"), rel
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), rel

    fx_source = (root / "src/core/glass_menu_fx.py").read_text(encoding="utf-8")
    fx_tree = ast.parse(fx_source, filename="src/core/glass_menu_fx.py")
    for node in ast.walk(fx_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6")
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("PySide6")
