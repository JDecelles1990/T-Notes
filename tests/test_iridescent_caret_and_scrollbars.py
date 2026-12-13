"""Tests for animated iridescent caret, unified IridescentScrollBar, Preferences sync, and Main+Detached parity."""

from __future__ import annotations

import ast
from pathlib import Path
import random
import re

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QTextEdit

from src.core.iridescent_fx import (
    IRIDESCENT_STOPS,
    KeystrokePulse,
    TypingSpark,
    build_iridescent_gradient_stops,
    compute_caret_opacity,
    compute_pulse_state,
    compute_spark_state,
    compute_specular_position,
    sample_iridescent_rgb,
    spawn_typing_sparks,
    step_typing_sparks,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.ui.components.editor import TechPadEditor
from src.ui.components.neon_scrollbar import (
    IridescentScrollBar,
    NeonAnimatedScrollBar,
    _is_offscreen_qt,
    set_global_iridescent_fx_enabled,
)
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


def _build_main_window(tmp_path: Path):
    db_file = tmp_path / "iridescent_fx_test.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    settings_service = session_service.settings_service

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    return manager, win, scratch_service, session_service, settings_service


# ---------------------------------------------------------------------------
# 1. Pure-Python Iridescent Math Tests
# ---------------------------------------------------------------------------


def test_iridescent_palette_wrap_and_rgb_bounds():
    assert len(IRIDESCENT_STOPS) == 6
    assert IRIDESCENT_STOPS[0] == IRIDESCENT_STOPS[-1]
    assert sample_iridescent_rgb(0.0) == sample_iridescent_rgb(1.0)
    assert sample_iridescent_rgb(0.0) == sample_iridescent_rgb(-1.0)

    for i in range(101):
        rgb = sample_iridescent_rgb(i / 37.0)
        assert len(rgb) == 3
        for ch in rgb:
            assert isinstance(ch, int)
            assert 0 <= ch <= 255


def test_gradient_stops_specular_and_caret_opacity():
    stops_a = build_iridescent_gradient_stops(0.0, stop_count=5)
    stops_b = build_iridescent_gradient_stops(0.27, stop_count=5)
    assert len(stops_a) == 5
    assert [p for p, _ in stops_a] == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])
    assert [c for _, c in stops_a] != [c for _, c in stops_b]

    for k in range(50):
        pos = compute_specular_position(k / 19.0)
        assert 0.0 <= pos <= 1.0
        assert 0.1 <= pos <= 0.9

    # Typing flare stays at 1.0 within 0.45s
    assert compute_caret_opacity(0.0, 0.5) == 1.0
    assert compute_caret_opacity(0.44, 0.5) == 1.0
    # Smooth breathing in [0.35, 1.0] when idle
    opacities = [compute_caret_opacity(1.2, k / 20.0) for k in range(21)]
    assert min(opacities) >= 0.35
    assert max(opacities) <= 1.0
    assert min(opacities) < 0.5
    assert max(opacities) > 0.95


# ---------------------------------------------------------------------------
# 2. Caret Lifecycle & Paint Behavior Tests (Native Qt)
# ---------------------------------------------------------------------------


def test_editor_caret_width_timer_lifecycle_and_paint(qapp):
    set_global_iridescent_fx_enabled(True)
    editor = TechPadEditor(scratchpad_id=1, image_service=None)
    editor.resize(540, 260)
    try:
        assert editor.is_iridescent_caret_enabled() == (not _is_offscreen_qt())
        editor.set_iridescent_caret_enabled(True)
        assert editor.cursorWidth() == 0

        editor.set_iridescent_caret_enabled(False)
        assert editor.cursorWidth() > 0

        editor.set_iridescent_caret_enabled(True)
        assert editor.cursorWidth() == 0

        editor.show()
        editor.setFocus()
        qapp.processEvents()
        QTest.qWait(15)

        if not _is_offscreen_qt() and editor.hasFocus():
            assert editor._caret_anim_timer.isActive() is True

        # Paint on empty document
        pm_empty = editor.grab()
        assert not pm_empty.isNull()

        # Paint on normal text
        editor.setPlainText("Diagnostic line 1\nDiagnostic line 2")
        QTest.keyClicks(editor, " ok")
        qapp.processEvents()
        pm_text = editor.grab()
        assert not pm_text.isNull()

        # Paint with active selection (caret suppresses without error)
        cur = editor.textCursor()
        cur.select(QTextCursor.Document)
        editor.setTextCursor(cur)
        qapp.processEvents()
        pm_sel = editor.grab()
        assert not pm_sel.isNull()

        # Focus out immediately stops timer
        editor.focusOutEvent(QFocusEvent(QEvent.FocusOut))
        assert editor._caret_anim_timer.isActive() is False

        # Re-focus starts timer (when native), hideEvent immediately stops it
        editor.focusInEvent(QFocusEvent(QEvent.FocusIn))
        qapp.processEvents()
        if not _is_offscreen_qt() and editor.hasFocus():
            assert editor._caret_anim_timer.isActive() is True

        editor.hide()
        qapp.processEvents()
        assert editor._caret_anim_timer.isActive() is False

        # Close stops timer cleanly
        editor.show()
        editor.setFocus()
        qapp.processEvents()
        editor.close()
        qapp.processEvents()
        assert editor._caret_anim_timer.isActive() is False
    finally:
        set_global_iridescent_fx_enabled(True)
        editor.close()
        editor.deleteLater()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 3. IridescentScrollBar Behavior & Main + Detached 1:1 Parity Tests
# ---------------------------------------------------------------------------


def test_iridescent_scrollbar_orientations_and_timer_hygiene(qapp):
    set_global_iridescent_fx_enabled(True)
    area = QScrollArea()
    area.resize(260, 180)
    content = QTextEdit()
    content.setPlainText("\n".join(f"Long scrollable row {i} " * 8 for i in range(60)))
    content.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
    area.setWidget(content)
    area.setWidgetResizable(True)

    vbar, hbar = (
        IridescentScrollBar(Qt.Orientation.Vertical, area),
        IridescentScrollBar(Qt.Orientation.Horizontal, area),
    )
    assert NeonAnimatedScrollBar is IridescentScrollBar
    try:
        area.setVerticalScrollBar(vbar)
        area.setHorizontalScrollBar(hbar)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        area.show()
        vbar.setRange(0, 100)
        vbar.setPageStep(20)
        hbar.setRange(0, 100)
        hbar.setPageStep(20)
        qapp.processEvents()
        QTest.qWait(15)

        # Paint both orientations cleanly
        assert not vbar.grab().isNull()
        assert not hbar.grab().isNull()

        if not _is_offscreen_qt():
            assert vbar._anim_timer.isActive() is True
            assert hbar._anim_timer.isActive() is True

        # Range collapsed (maximum == minimum) stops timer immediately
        vbar.setRange(0, 0)
        qapp.processEvents()
        assert vbar._anim_timer.isActive() is False

        # Hide stops timer immediately
        hbar.hide()
        qapp.processEvents()
        assert hbar._anim_timer.isActive() is False
    finally:
        set_global_iridescent_fx_enabled(True)
        vbar.close()
        hbar.close()
        area.close()
        area.deleteLater()
        qapp.processEvents()


def test_main_and_detached_window_parity_and_preferences_toggle(qapp, tmp_path: Path):
    set_global_iridescent_fx_enabled(True)
    manager, win, _scratch_svc, _session_svc, settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        win.create_new_tab()
        win.create_new_tab()
        win.open_split_view()
        qapp.processEvents()

        # Main primary + split editors use IridescentScrollBar & iridescent caret
        main_ed = win.tab_widget.get_current_editor()
        main_split_ed = win.secondary_tab_widget.get_current_editor()
        assert main_ed is not None and main_split_ed is not None
        for ed in (main_ed, main_split_ed):
            assert isinstance(ed.verticalScrollBar(), IridescentScrollBar)
            assert isinstance(ed.horizontalScrollBar(), IridescentScrollBar)
            assert ed.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            assert ed.is_iridescent_caret_enabled() == (not _is_offscreen_qt())

        # Main M365 & History & Company widgets use IridescentScrollBar
        assert isinstance(win.history_drawer.list_tickets.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.navigation.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.scroll_area.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.operation_list.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.operation_details.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.history_list.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(win.m365_workspace.results_output.verticalScrollBar(), IridescentScrollBar)

        # Detach two tabs so DetachedTicketWindow has both primary & split panes
        detached = win.detach_active_ticket()
        assert detached is not None
        qapp.processEvents()
        other_main_id = win.tab_widget.get_scratchpad_id_at(0)
        win.move_ticket_to_detached_split(other_main_id)
        qapp.processEvents()

        det_ed = detached.tab_widget.get_current_editor()
        det_split_ed = detached.secondary_tab_widget.get_current_editor()
        assert det_ed is not None and det_split_ed is not None
        for ed in (det_ed, det_split_ed):
            assert isinstance(ed.verticalScrollBar(), IridescentScrollBar)
            assert isinstance(ed.horizontalScrollBar(), IridescentScrollBar)
            assert ed.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            assert ed.is_iridescent_caret_enabled() == (not _is_offscreen_qt())

        assert isinstance(detached.ticket_picker_panel.list_widget.verticalScrollBar(), IridescentScrollBar)
        if detached.m365_workspace is not None:
            assert isinstance(detached.m365_workspace.scroll_area.verticalScrollBar(), IridescentScrollBar)
            assert isinstance(detached.m365_workspace.operation_list.verticalScrollBar(), IridescentScrollBar)
        assert isinstance(detached.company_directory_page.list_companies.verticalScrollBar(), IridescentScrollBar)

        # Preferences dialog exposes Animated Iridescent Caret & Scrollbars checkbox
        dlg = SettingsDialog(settings_svc.get_all_settings(), parent=win)
        try:
            assert dlg.chk_iridescent_fx.isChecked() is True
            assert dlg.get_settings()["iridescent_fx_enabled"] == "true"
            dlg.chk_iridescent_fx.setChecked(False)
            assert dlg.get_settings()["iridescent_fx_enabled"] == "false"
        finally:
            dlg.close()
            dlg.deleteLater()

        # Toggling off via SettingsService updates BOTH Main and Detached immediately
        settings_svc.set_iridescent_fx_enabled(False)
        qapp.processEvents()

        assert settings_svc.is_iridescent_fx_enabled() is False
        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.is_iridescent_caret_enabled() is False
            assert ed.cursorWidth() == 2
            assert ed.verticalScrollBar().is_iridescent_enabled() is False
            assert ed._caret_anim_timer.isActive() is False
            assert ed.verticalScrollBar()._anim_timer.isActive() is False

        # Toggling back on restores both Main and Detached immediately
        settings_svc.set_iridescent_fx_enabled(True)
        qapp.processEvents()

        assert settings_svc.is_iridescent_fx_enabled() is True
        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.is_iridescent_caret_enabled() == (not _is_offscreen_qt())
            assert ed.verticalScrollBar().is_iridescent_enabled() is True
            if not _is_offscreen_qt():
                assert ed.cursorWidth() == 0
    finally:
        set_global_iridescent_fx_enabled(True)
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


def test_typing_spark_pure_physics():
    rng = random.Random(42)
    now = 100.0
    pulse, sparks = spawn_typing_sparks(50.0, 24.0, 0.35, now, count=3, rng=rng)
    assert isinstance(pulse, KeystrokePulse)
    assert pulse.x == 50.0 and pulse.y == 24.0
    assert pulse.ttl == pytest.approx(0.24)
    assert all(isinstance(c, int) and 0 <= c <= 255 for c in pulse.rgb)

    assert len(sparks) == 3
    for sp in sparks:
        assert isinstance(sp, TypingSpark)
        assert 1.2 <= sp.radius <= 2.4
        assert 0.22 <= sp.ttl <= 0.32
        assert all(isinstance(c, int) and 0 <= c <= 255 for c in sp.rgb)

    # Monotonic decay to 0.0 alpha at ttl
    prev_p_alpha = 1.0
    prev_p_rad = 0.0
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        rad, alpha = compute_pulse_state(pulse, now + frac * pulse.ttl)
        assert 4.0 <= rad <= 15.0
        assert rad >= prev_p_rad
        assert 0.0 <= alpha <= 0.38
        assert alpha <= prev_p_alpha
        prev_p_rad = rad
        prev_p_alpha = alpha
    assert compute_pulse_state(pulse, now + pulse.ttl) == (15.0, 0.0)

    for sp in sparks:
        prev_s_alpha = 2.0
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            _sx, _sy, dr, s_alpha = compute_spark_state(sp, now + frac * sp.ttl)
            assert 0.0 <= dr <= sp.radius
            assert 0.0 <= s_alpha <= 1.0
            assert s_alpha <= prev_s_alpha
            prev_s_alpha = s_alpha
        _sx_end, _sy_end, dr_end, alpha_end = compute_spark_state(sp, now + sp.ttl)
        assert dr_end == 0.0
        assert alpha_end == 0.0

    # Pruning removes expired items cleanly
    live_s, live_p = step_typing_sparks(sparks, [pulse], now + 0.10)
    assert len(live_s) == 3 and len(live_p) == 1
    empty_s, empty_p = step_typing_sparks(sparks, [pulse], now + 0.50)
    assert empty_s == [] and empty_p == []


def test_typing_spark_gating_caps_clear_and_detached_parity(qapp, tmp_path: Path):
    set_global_iridescent_fx_enabled(True)
    manager, win, _scratch_svc, _session_svc, _settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        win.create_new_tab()
        qapp.processEvents()

        detached = win.detach_active_ticket()
        assert detached is not None
        qapp.processEvents()
        main_ed = win.tab_widget.get_current_editor()
        det_ed = detached.tab_widget.get_current_editor()
        assert main_ed is not None and det_ed is not None
        assert main_ed is not det_ed

        for ed in (main_ed, det_ed):
            ed.setFocus()
            qapp.processEvents()

            # 1. Arrow keys and Ctrl+C spawn ZERO sparks/pulses
            ed.clear_typing_sparks()
            for nav_key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
                QTest.keyClick(ed, nav_key)
            QTest.keyClick(ed, Qt.Key_C, Qt.ControlModifier)
            qapp.processEvents()
            assert ed._typing_sparks == []
            assert ed._keystroke_pulses == []

            # 2. Rapid printable typing spawns capped sparks/pulses (<= 18 / <= 4)
            QTest.keyClicks(ed, "abcdefghijkl")
            qapp.processEvents()
            if not _is_offscreen_qt():
                assert 1 <= len(ed._typing_sparks) <= TechPadEditor.MAX_TYPING_SPARKS
                assert 1 <= len(ed._keystroke_pulses) <= TechPadEditor.MAX_KEYSTROKE_PULSES
                assert len(ed._typing_sparks) <= 18
                assert len(ed._keystroke_pulses) <= 4
                # Paint cleanly while sparks & pulses are active
                assert not ed.grab().isNull()

            # 3. focusOutEvent immediately clears all sparks and pulses
            ed.focusOutEvent(QFocusEvent(QEvent.FocusOut))
            assert ed._typing_sparks == []
            assert ed._keystroke_pulses == []

            # 4. set_iridescent_caret_enabled(False) clears all sparks and suppresses spawning
            ed.setFocus()
            QTest.keyClicks(ed, "xy")
            ed.set_iridescent_caret_enabled(False)
            assert ed._typing_sparks == []
            assert ed._keystroke_pulses == []
            QTest.keyClicks(ed, "z")
            assert ed._typing_sparks == []
            assert ed._keystroke_pulses == []

            ed.set_iridescent_caret_enabled(True)
    finally:
        set_global_iridescent_fx_enabled(True)
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_no_sqlite_or_sql_in_iridescent_modules():
    root = Path(__file__).resolve().parent.parent
    checked = [
        root / "src" / "core" / "iridescent_fx.py",
        root / "src" / "ui" / "components" / "editor.py",
        root / "src" / "ui" / "components" / "neon_scrollbar.py",
    ]
    sql_re = re.compile(
        r"\b(?:SELECT\s+.+?\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE)\b",
        re.IGNORECASE | re.DOTALL,
    )

    for path in checked:
        src_text = path.read_text(encoding="utf-8")
        tree = ast.parse(src_text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
                    if path.name == "iridescent_fx.py":
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("sqlite3"), f"sqlite3 import in {path}"
                if path.name == "iridescent_fx.py":
                    assert not mod.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not sql_re.search(node.value), f"Raw SQL string in {path}: {node.value!r}"
