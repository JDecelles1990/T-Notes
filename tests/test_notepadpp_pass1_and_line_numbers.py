"""Unit, native Qt, Main/Detached 1:1 parity, and AST integrity tests for Notepad++ Pass 1:
Line Numbers Gutter, Smart Occurrence Highlighting, Line Operations, and Auto-Wrap.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

from src.core.editor_power_ops import (
    AUTO_WRAP_PAIRS,
    EditorPowerOpsConfig,
    duplicate_selected_lines,
    find_occurrence_spans,
    move_selected_lines,
    normalize_highlight_needle,
    remove_duplicate_lines,
    remove_empty_lines,
    resolve_auto_wrap_pair,
    sanitize_editor_power_ops_config,
    sort_lines,
    trim_trailing_whitespace,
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
from src.ui.components.line_number_gutter import LineNumberGutter
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def standalone_editor(qapp):
    ed = TechPadEditor(1, None)
    ed.resize(760, 480)
    ed.show()
    ed.setFocus()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


@pytest.fixture
def isolated_app(qapp, tmp_path):
    db_file = tmp_path / "notepadpp_pass1.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    settings_service = SettingsService(session_repo)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    win.show()
    qapp.processEvents()
    yield {"win": win, "settings": settings_service, "qapp": qapp}
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


def _find_menu_action(menu, substring: str):
    for act in menu.actions():
        if substring in act.text():
            return act
        sub = act.menu()
        if sub is not None:
            found = _find_menu_action(sub, substring)
            if found is not None:
                return found
    return None


# ---------------------------------------------------------------------------
# 1. Pure-Python Unit Tests
# ---------------------------------------------------------------------------


class TestEditorPowerOpsCore:
    def test_sanitize_config_handles_invalid_values(self):
        cfg = sanitize_editor_power_ops_config(
            {
                "show_line_numbers": "false",
                "smart_highlight_enabled": "0",
                "auto_wrap_pairs_enabled": "yes",
            }
        )
        assert cfg == EditorPowerOpsConfig(
            show_line_numbers=False,
            smart_highlight_enabled=False,
            auto_wrap_pairs_enabled=True,
        )
        assert sanitize_editor_power_ops_config(None) == EditorPowerOpsConfig()

    def test_normalize_highlight_needle_rules(self):
        assert normalize_highlight_needle("  10.0.0.1  ") == "10.0.0.1"
        assert normalize_highlight_needle("client\ufffc") == "client"
        assert normalize_highlight_needle("a") is None
        assert normalize_highlight_needle("line1\nline2") is None
        assert normalize_highlight_needle("   ---   ") is None
        assert normalize_highlight_needle("x" * 121) is None

    def test_find_occurrence_spans_ips_upns_words_and_cap(self):
        text = "id ID invalid user_id 10.0.0.1 10.0.0.10 IP:10.0.0.1, client@alpine.example client@alpine.example.ca"
        # Word 'id' excludes active selection [0, 2], matches 'ID' and 'user_id', skips 'invalid'
        id_spans = find_occurrence_spans(text, "id", active_start=0, active_end=2)
        matched_id = [text[s:e] for s, e in id_spans]
        assert matched_id == ["ID", "id"]

        # Exact IP token excludes '10.0.0.10'
        ip_start = text.index("10.0.0.1 ")
        ip_spans = find_occurrence_spans(text, "10.0.0.1", active_start=ip_start, active_end=ip_start + 8)
        assert len(ip_spans) == 1
        assert text[ip_spans[0][0] : ip_spans[0][1]] == "10.0.0.1"

        # UPN token excludes '.ca' extended domain
        upn_start = text.index("client@alpine.example ")
        upn_spans = find_occurrence_spans(
            text, "client@alpine.example", active_start=upn_start, active_end=upn_start + 21
        )
        assert upn_spans == []

        # Respects max_matches
        repeated = " ".join(["token"] * 40)
        assert len(find_occurrence_spans(repeated, "token", active_start=0, active_end=5, max_matches=5)) == 5

    def test_line_transforms(self):
        lines = ["b", "a", "b", "  ", "c  "]
        dup, ns, ne = duplicate_selected_lines(lines, 0, 1)
        assert dup == ["b", "a", "b", "a", "b", "  ", "c  "]
        assert (ns, ne) == (2, 3)

        moved_up, us, ue, did_up = move_selected_lines(["x", "y", "z"], 0, 0, -1)
        assert did_up is False and moved_up == ["x", "y", "z"]

        moved_dn, ds, de, did_dn = move_selected_lines(["x", "y", "z"], 2, 2, 1)
        assert did_dn is False and moved_dn == ["x", "y", "z"]

        moved_ok, ms, me, did_ok = move_selected_lines(["x", "y", "z"], 1, 1, -1)
        assert did_ok is True and moved_ok == ["y", "x", "z"] and (ms, me) == (0, 0)

        assert sort_lines(["c", "A", "b"]) == ["A", "b", "c"]
        assert sort_lines(["c", "A", "b"], descending=True) == ["c", "b", "A"]
        assert remove_duplicate_lines(["b", "a", "b", "c", "a"]) == ["b", "a", "c"]
        assert remove_empty_lines(["a", "", "   ", "b"]) == ["a", "b"]
        assert trim_trailing_whitespace(["a  ", "b\t ", "c"]) == ["a", "b", "c"]

    def test_resolve_auto_wrap_pair_all_pairs(self):
        for open_ch, close_ch in AUTO_WRAP_PAIRS.items():
            assert resolve_auto_wrap_pair(open_ch, has_selection=True) == (open_ch, close_ch)
            assert resolve_auto_wrap_pair(open_ch, has_selection=False) is None
        assert resolve_auto_wrap_pair("x", has_selection=True) is None


# ---------------------------------------------------------------------------
# 2. Native Qt Line Numbers Gutter Tests
# ---------------------------------------------------------------------------


class TestLineNumberGutterQt:
    def test_gutter_visible_dynamic_width_click_select_and_toggle(self, standalone_editor, qapp):
        ed = standalone_editor
        gutter = ed._line_number_gutter
        assert isinstance(gutter, LineNumberGutter)
        assert gutter.isVisible() is True
        width_2_digits = ed.viewportMargins().left()
        assert width_2_digits >= 30

        # Populate 1,000 lines -> gutter widens dynamically for 4 digits
        ed.setPlainText("\n".join(f"Line {i}" for i in range(1, 1001)))
        qapp.processEvents()
        width_4_digits = ed.viewportMargins().left()
        assert width_4_digits > width_2_digits

        # Click line #3 in gutter -> selects "Line 3"
        blk3 = ed.document().findBlockByNumber(2)
        cr3 = ed.cursorRect(QTextCursor(blk3))
        QTest.mouseClick(gutter, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, cr3.center().y()))
        qapp.processEvents()
        assert ed.textCursor().selectedText() == "Line 3"

        # Shift+Click line #5 -> extends selection across lines 3..5
        blk5 = ed.document().findBlockByNumber(4)
        cr5 = ed.cursorRect(QTextCursor(blk5))
        QTest.mouseClick(gutter, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, QPoint(10, cr5.center().y()))
        qapp.processEvents()
        assert "Line 3" in ed.textCursor().selectedText()
        assert "Line 5" in ed.textCursor().selectedText()

        # Paint with wrapped long text and image placeholder without error
        ed.insertPlainText("\n" + "wrapped " * 60 + "\n\ufffc\nend")
        qapp.processEvents()
        gutter.repaint()

        # Toggle off -> hides gutter and resets left margin to 0
        ed.apply_editor_power_ops_config(EditorPowerOpsConfig(show_line_numbers=False))
        qapp.processEvents()
        assert gutter.isVisible() is False
        assert ed.viewportMargins().left() == 0

    def test_gutter_never_covers_text_on_wide_image_table_return_or_margin_reset(self, standalone_editor, qapp):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QImage, QWheelEvent

        ed = standalone_editor
        gutter = ed._line_number_gutter
        ed._document_map.set_enabled(True)
        qapp.processEvents()

        # Embed a wide screenshot image (wider than editor viewport) + wide HTML table
        wide_img = QImage(1150, 220, QImage.Format.Format_RGB32)
        wide_img.fill(0x223344)
        ed.document().addResource(ed.document().ResourceType.ImageResource, "image://local/wide_test.jpg", wide_img)
        ed.setHtml(
            "<p>[COM &amp; DLL — Component Object Model &amp; Dynamic-Link Library]</p>"
            "<p>Reply from 192.168.0.1: bytes=32 time=1ms TTL=64</p>"
            "<p>Save changes in the 'Edit Ticket Metadata' window.</p>"
            "<table border='1' width='1200'><tr><td>Wide table content</td></tr></table>"
            "<p><img src='image://local/wide_test.jpg' width='1120' height='220'/></p>"
        )
        qapp.processEvents()

        # Simulate clicking/moving caret onto the wide image and calling ensureCursorVisible()
        img_pos = ed.toPlainText().index("\ufffc")
        cur = ed.textCursor()
        cur.setPosition(img_pos + 1)
        ed.setTextCursor(cur)
        ed.ensureCursorVisible()
        qapp.processEvents()

        c0 = QTextCursor(ed.document().findBlockByNumber(0))
        assert ed.horizontalScrollBar().value() == 0
        assert ed.cursorRect(c0).left() >= 0
        assert ed.viewportMargins().left() >= gutter.width()
        assert gutter.geometry().right() < ed.viewport().geometry().left()

        # Simulate moving caret to end of text line, hide/show, and focusInEvent
        blk2 = ed.document().findBlockByNumber(2)
        c2 = ed.textCursor()
        c2.setPosition(blk2.position() + len(blk2.text()))
        ed.setTextCursor(c2)
        ed.ensureCursorVisible()
        ed.hide()
        qapp.processEvents()
        ed.show()
        ed.setFocus()
        qapp.processEvents()
        assert ed.horizontalScrollBar().value() == 0
        assert ed.cursorRect(c0).left() >= 0
        assert ed.viewportMargins().left() >= gutter.width()

        # Stale-margin recovery: resetting margins recovers immediately (and via sync_editor_overlays / StyleChange)
        expected_left = gutter.compute_width()
        expected_right = ed._document_map.MAP_WIDTH
        ed.setViewportMargins(0, 0, 0, 0)
        ed.sync_editor_overlays()
        qapp.processEvents()
        assert ed.viewportMargins().left() == expected_left
        assert ed.viewportMargins().right() == expected_right

        ed.setViewportMargins(0, 0, 0, 0)
        qapp.sendEvent(ed, QEvent(QEvent.Type.StyleChange))
        qapp.processEvents()
        assert ed.viewportMargins().left() == expected_left
        assert ed.viewportMargins().right() == expected_right

        # Explicit Ctrl+Shift+Wheel horizontal scroll still works, then reset/focus restores 0
        hbar = ed.horizontalScrollBar()
        assert hbar.maximum() > 0
        ev_right = QWheelEvent(
            QPointF(50, 50),
            QPointF(50, 50),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.NoButton,
            Qt.ControlModifier | Qt.ShiftModifier,
            Qt.ScrollUpdate,
            False,
        )
        ed.wheelEvent(ev_right)
        assert hbar.value() > 0
        ed.reset_horizontal_scroll()
        assert hbar.value() == 0

    def test_line_number_gutter_dynamic_animated_gradient_dark_and_light(self, standalone_editor, qapp):
        from PySide6.QtGui import QImage
        from src.core.iridescent_fx import preset_full_prism, preset_minimal_classic

        ed = standalone_editor
        gutter = ed._line_number_gutter
        ed.setPlainText("\n".join(f"Line {i}: dynamic gradient check" for i in range(1, 35)))
        qapp.processEvents()

        def _render_gutter() -> QImage:
            img = QImage(gutter.size(), QImage.Format.Format_ARGB32)
            img.fill(Qt.GlobalColor.transparent)
            gutter.render(img)
            return img

        for theme in ("dark", "light"):
            ed.apply_visual_effects(preset_full_prism(theme))
            qapp.processEvents()
            assert gutter.is_gradient_animated() is True

            img_p0 = _render_gutter()
            gutter.advance_gradient_phase(0.35)
            qapp.processEvents()
            img_p1 = _render_gutter()

            # Verify visible pixels change between gradient phases and span multiple distinct hues
            changed_pixels = 0
            hues: set[int] = set()
            for y in range(0, img_p0.height(), 2):
                for x in range(4, max(5, img_p0.width() - 3)):
                    c0 = img_p0.pixelColor(x, y)
                    c1 = img_p1.pixelColor(x, y)
                    if c0 != c1:
                        changed_pixels += 1
                    if c0.saturation() > 70 and c0.hue() >= 0:
                        hues.add(c0.hue() // 25)
            assert changed_pixels > 40, f"{theme}: expected animated pixel change, got {changed_pixels}"
            assert len(hues) >= 3, f"{theme}: expected multi-hue gradient, got hue buckets {sorted(hues)}"

        # Minimal Classic disables gradient animation and stops timer cleanly
        ed.apply_visual_effects(preset_minimal_classic("dark"))
        qapp.processEvents()
        assert gutter.is_gradient_animated() is False
        assert gutter._anim_timer.isActive() is False

        # Full Prism restores animation flag cleanly
        ed.apply_visual_effects(preset_full_prism("dark"))
        qapp.processEvents()
        assert gutter.is_gradient_animated() is True


# ---------------------------------------------------------------------------
# 3. Smart Highlighting, Line Ops, Rich-Object Safety & Auto-Wrap Tests
# ---------------------------------------------------------------------------


class TestSmartHighlightLineOpsAndAutoWrapQt:
    def test_smart_highlight_non_destructive_and_merges_with_find_and_tts(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("Host 10.0.0.1 failed; retry 10.0.0.1 and log 10.0.0.1")
        before_html = ed.toHtml()
        ed.document().setModified(False)

        # Simulate Find/Replace and TTS layers present simultaneously
        dummy_find = ed.extraSelections()
        c_find = ed.textCursor()
        c_find.setPosition(0)
        c_find.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        from PySide6.QtWidgets import QTextEdit

        s_find = QTextEdit.ExtraSelection()
        s_find.cursor = c_find
        ed.set_find_extra_selections([s_find])
        ed.set_tts_highlight(0, 4, paused=False)

        # Select first occurrence of 10.0.0.1
        start = ed.toPlainText().index("10.0.0.1")
        cur = ed.textCursor()
        cur.setPosition(start)
        cur.setPosition(start + 8, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)
        ed._update_smart_highlights()
        qapp.processEvents()

        # 2 smart highlights + 1 find + 1 TTS = 4 ExtraSelections
        assert len(ed.extraSelections()) == 4
        assert ed.document().isModified() is False
        assert ed.toHtml() == before_html

    def test_line_ops_shortcuts_context_menu_undo_and_rich_object_safety(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("charlie  \nalpha\n\nbravo\nalpha")

        # Ctrl+D duplicates line 0
        c = ed.textCursor()
        c.setPosition(0)
        ed.setTextCursor(c)
        QTest.keyClick(ed, Qt.Key_D, Qt.ControlModifier)
        qapp.processEvents()
        assert ed.toPlainText().splitlines()[:2] == ["charlie  ", "charlie  "]
        ed.undo()
        assert ed.toPlainText().splitlines()[0] == "charlie  "
        assert len(ed.toPlainText().splitlines()) == 5

        # Ctrl+Shift+Down moves line 0 down
        c = ed.textCursor()
        c.setPosition(0)
        ed.setTextCursor(c)
        QTest.keyClick(ed, Qt.Key_Down, Qt.ControlModifier | Qt.ShiftModifier)
        qapp.processEvents()
        assert ed.toPlainText().splitlines()[:2] == ["alpha", "charlie  "]

        # Ctrl+Shift+Up moves it back up
        QTest.keyClick(ed, Qt.Key_Up, Qt.ControlModifier | Qt.ShiftModifier)
        qapp.processEvents()
        assert ed.toPlainText().splitlines()[:2] == ["charlie  ", "alpha"]

        # Context menu 📝 Line Operations: Sort, Dedup, Remove Empty, Trim (each 1-step undo)
        for label, check in (
            ("Trim Trailing Whitespace", lambda t: "charlie  " not in t),
            ("Remove Empty Lines", lambda t: "\n\n" not in t),
            ("Remove Duplicate Lines", lambda t: t.splitlines().count("alpha") == 1),
            ("Sort Lines A → Z", lambda t: t.splitlines() == ["", "alpha", "alpha", "bravo", "charlie  "]),
        ):
            before = ed.toPlainText()
            menu = ed.create_custom_context_menu(QPoint(10, 10))
            act = _find_menu_action(menu, label)
            assert act is not None, label
            act.trigger()
            menu.deleteLater()
            qapp.processEvents()
            assert check(ed.toPlainText()), label
            ed.undo()
            assert ed.toPlainText() == before, f"Single undo failed for {label}"

        # Rich-object safety: refuse destructive sort on embedded table
        ed.clear()
        ed.insert_table(2, 2, has_header=True)
        qapp.processEvents()
        assert ed.sort_lines_in_scope() is False

    def test_auto_wrap_quotes_brackets_and_single_undo(self, standalone_editor, qapp):
        ed = standalone_editor
        for open_ch, close_ch in (('"', '"'), ("(", ")"), ("[", "]"), ("`", "`")):
            ed.setPlainText("target")
            cur = ed.textCursor()
            cur.setPosition(0)
            cur.setPosition(6, QTextCursor.MoveMode.KeepAnchor)
            ed.setTextCursor(cur)
            QTest.keyClicks(ed, open_ch)
            qapp.processEvents()
            assert ed.toPlainText() == f"{open_ch}target{close_ch}"
            assert ed.textCursor().selectedText() == "target"
            ed.undo()
            assert ed.toPlainText() == "target"


# ---------------------------------------------------------------------------
# 4. Detached Window 1:1 Parity & Preferences Live Sync Test
# ---------------------------------------------------------------------------


def test_detached_window_1_to_1_parity_and_preferences_sync(isolated_app):
    win: TechPadMainWindow = isolated_app["win"]
    settings: SettingsService = isolated_app["settings"]
    qapp = isolated_app["qapp"]

    main_ed = win.tab_widget.get_current_editor()
    assert main_ed is not None

    win.create_new_tab()
    det_ed = win.tab_widget.get_current_editor()
    assert det_ed is not None
    det_ed.setPlainText("alpha 10.0.0.5\nbeta 10.0.0.5\ngamma")
    det_win = win.detach_active_ticket()
    assert det_win is not None
    det_ed.setFocus()
    qapp.processEvents()

    # Gutter renders in Detached with non-zero left margin
    assert det_ed._line_number_gutter.isVisible() is True
    assert det_ed.viewportMargins().left() >= 30

    # Smart Occurrence Highlighting works without dirtying
    det_ed.document().setModified(False)
    ip_idx = det_ed.toPlainText().index("10.0.0.5")
    c = det_ed.textCursor()
    c.setPosition(ip_idx)
    c.setPosition(ip_idx + 8, QTextCursor.MoveMode.KeepAnchor)
    det_ed.setTextCursor(c)
    det_ed._update_smart_highlights()
    assert len(det_ed.extraSelections()) == 1
    assert det_ed.document().isModified() is False

    # Auto-Wrap works in Detached
    QTest.keyClicks(det_ed, "(")
    qapp.processEvents()
    assert "(10.0.0.5)" in det_ed.toPlainText()
    det_ed.undo()

    # Ctrl+D and Ctrl+Shift+Down work in Detached
    c.setPosition(0)
    det_ed.setTextCursor(c)
    QTest.keyClick(det_ed, Qt.Key_D, Qt.ControlModifier)
    qapp.processEvents()
    assert det_ed.toPlainText().splitlines()[0] == det_ed.toPlainText().splitlines()[1]
    det_ed.undo()

    # Preferences dialog round-trip & live broadcast to BOTH Main and Detached
    dlg = SettingsDialog(settings.get_all_settings())
    try:
        dlg.chk_show_line_numbers.setChecked(False)
        dlg.chk_smart_highlight.setChecked(False)
        dlg.chk_auto_wrap_pairs.setChecked(False)
        new_cfg = dlg.get_editor_power_ops_config()
    finally:
        dlg.close()
        dlg.deleteLater()

    settings.save_editor_power_ops_config(new_cfg)
    qapp.processEvents()

    for ed in (main_ed, det_ed):
        assert ed._line_number_gutter.isVisible() is False
        assert ed.viewportMargins().left() == 0
        assert ed.get_editor_power_ops_config().smart_highlight_enabled is False
        assert ed.get_editor_power_ops_config().auto_wrap_pairs_enabled is False


def test_detached_and_main_gutter_scroll_guard_and_gradient_parity(isolated_app):
    from PySide6.QtGui import QImage
    from src.core.iridescent_fx import preset_full_prism, preset_minimal_classic
    from src.ui.components.neon_scrollbar import stop_iridescent_fx_in_window

    win: TechPadMainWindow = isolated_app["win"]
    settings: SettingsService = isolated_app["settings"]
    qapp = isolated_app["qapp"]

    main_ed = win.tab_widget.get_current_editor()
    assert main_ed is not None

    win.create_new_tab()
    det_ed = win.tab_widget.get_current_editor()
    assert det_ed is not None
    det_win = win.detach_active_ticket()
    assert det_win is not None
    qapp.processEvents()

    for label, target_win, ed in (("main", win, main_ed), ("detached", det_win, det_ed)):
        wide_img = QImage(1200, 180, QImage.Format.Format_RGB32)
        wide_img.fill(0x224466)
        img_name, img_url, jpeg_bytes, _ = ed.image_service.create_embedded_image(wide_img)
        ed.in_memory_images[img_name] = jpeg_bytes
        ed.image_service.register_image_in_document(ed.document(), img_name, wide_img)
        ed.setHtml(
            f"<p>[COM &amp; DLL — {label} header line]</p>"
            f"<p><img src='{img_url}' width='1150' height='180'/></p>"
        )
        ed._document_map.set_enabled(True)
        qapp.processEvents()

        qt_dlg = target_win._open_quick_tools(target_editor=ed)
        try:
            qapp.processEvents()
            qt_dlg._on_insert_text("\n[Inserted from Quick-Tools]\n")
            qapp.processEvents()
            c0 = QTextCursor(ed.document().findBlockByNumber(0))
            assert ed.horizontalScrollBar().value() == 0, label
            assert ed.cursorRect(c0).left() >= 0, label
            assert ed.viewportMargins().left() >= ed._line_number_gutter.width(), label
        finally:
            qt_dlg.close()
            qt_dlg.deleteLater()
            qapp.processEvents()

    # VisualEffectsConfig live sync across BOTH Main and Detached gutters
    settings.save_visual_effects_config(preset_minimal_classic("dark"))
    qapp.processEvents()
    for ed in (main_ed, det_ed):
        assert ed._line_number_gutter.is_gradient_animated() is False
        assert ed._line_number_gutter._anim_timer.isActive() is False

    settings.save_visual_effects_config(preset_full_prism("dark"))
    qapp.processEvents()
    for ed in (main_ed, det_ed):
        assert ed._line_number_gutter.is_gradient_animated() is True

    # stop_iridescent_fx_in_window stops gutter timers on BOTH windows
    for target_win, ed in ((win, main_ed), (det_win, det_ed)):
        stop_iridescent_fx_in_window(target_win)
        assert ed._line_number_gutter._anim_timer.isActive() is False


# ---------------------------------------------------------------------------
# 5. Layer Integrity AST Checks
# ---------------------------------------------------------------------------


_RAW_SQL_RE = re.compile(
    r"^\s*(?:SELECT\s+.+\s+FROM\s+|INSERT\s+INTO\s+|UPDATE\s+\w+\s+SET\s+|DELETE\s+FROM\s+|CREATE\s+TABLE\s+|PRAGMA\s+)",
    re.IGNORECASE | re.DOTALL,
)


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/editor_power_ops.py",
        "src/ui/components/line_number_gutter.py",
        "src/ui/components/editor.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
    ],
)
def test_zero_sqlite3_and_zero_raw_sql(rel_path: str):
    path = Path(__file__).resolve().parents[1] / rel_path
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3" and not alias.name.startswith("sqlite3."), rel_path
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert mod != "sqlite3" and not mod.startswith("sqlite3."), rel_path
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not _RAW_SQL_RE.match(node.value), f"Raw SQL literal in {rel_path}: {node.value[:80]!r}"


def test_editor_power_ops_has_zero_pyside6_imports():
    path = Path(__file__).resolve().parents[1] / "src/core/editor_power_ops.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("PySide6")
