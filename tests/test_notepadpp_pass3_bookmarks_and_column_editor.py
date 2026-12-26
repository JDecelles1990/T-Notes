"""Unit, native Qt, Main/Detached 1:1 parity, detach/dock bookmark survival, and AST tests
for Notepad++ Pass 3: Line Bookmarks (`Ctrl+F2` / `F2` / `Shift+F2`) & Column Editor (`Alt+C`).
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from src.core.bookmarks_and_column_ops import (
    COLUMN_EDITOR_PRESETS,
    ColumnTransformSpec,
    apply_column_transform,
    extract_bookmarked_text,
    filter_lines_by_bookmarks,
    find_next_bookmark_line,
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
from src.ui.dialogs.column_editor_dialog import ColumnEditorDialog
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
    db_file = tmp_path / "notepadpp_pass3.db"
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
    win.resize(1100, 720)
    win.show()
    qapp.processEvents()
    yield {"win": win, "scratch": scratch_service, "qapp": qapp}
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


class TestBookmarksAndColumnOpsCore:
    def test_find_next_bookmark_line_navigation_and_wrap(self):
        assert find_next_bookmark_line([], 0) is None
        assert find_next_bookmark_line([3], 0) == 3
        assert find_next_bookmark_line([3], 3) == 3
        assert find_next_bookmark_line([3], 3, reverse=True) == 3

        bms = [1, 4, 8]
        assert find_next_bookmark_line(bms, 0) == 1
        assert find_next_bookmark_line(bms, 1) == 4
        assert find_next_bookmark_line(bms, 8) == 1  # EOF wrap
        assert find_next_bookmark_line(bms, 1, reverse=True) == 8  # BOF wrap
        assert find_next_bookmark_line(bms, 6, reverse=True) == 4

    def test_filter_and_extract_bookmarked_lines(self):
        lines = ["zero", "one \ufffc", "two", "three"]
        kept, rm_cnt = filter_lines_by_bookmarks(lines, {1, 3}, keep_bookmarked=True)
        assert kept == ["one \ufffc", "three"] and rm_cnt == 2

        kept2, rm_cnt2 = filter_lines_by_bookmarks(lines, {1, 3}, keep_bookmarked=False)
        assert kept2 == ["zero", "two"] and rm_cnt2 == 2

        text, cnt = extract_bookmarked_text(lines, {1, 3}, include_line_numbers=True)
        assert cnt == 2
        assert text == "L2: one \nL4: three"

    def test_apply_column_transform_presets_numbering_and_protected(self):
        # ps_single_array removes trailing comma on final entry and wraps cleanly
        res, t_cnt, s_cnt = apply_column_transform(
            ["a", "b"],
            COLUMN_EDITOR_PRESETS["ps_single_array"],
        )
        assert res == ["@(", "'a',", "'b'", ")"]
        assert (t_cnt, s_cnt) == (2, 0)

        # All 5 built-in presets exist and run cleanly
        assert set(COLUMN_EDITOR_PRESETS.keys()) == {
            "ps_single_array",
            "ps_double_array",
            "csv_list",
            "bullet_list",
            "numbered_steps",
        }

        # Sequential numbering skips empty lines without advancing counter, protects image line
        spec = ColumnTransformSpec(
            mode="number",
            prefix="SRV-",
            start_num=1,
            step=1,
            zero_pad=2,
            number_base="dec",
            number_position="prefix",
            skip_empty_lines=True,
        )
        out, tc, sc = apply_column_transform(
            ["dc1", "", "img\ufffc", "app1"],
            spec,
            protected_indices={2},
        )
        assert out == ["SRV-01dc1", "", "img\ufffc", "SRV-02app1"]
        assert (tc, sc) == (2, 1)

        # Hex uppercase formatting
        hex_out, _, _ = apply_column_transform(
            ["x", "y"],
            ColumnTransformSpec(mode="number", start_num=10, step=5, zero_pad=2, number_base="HEX", suffix=": "),
        )
        assert hex_out == ["0A: x", "0F: y"]


# ---------------------------------------------------------------------------
# 2. Native Qt Bookmark Tests
# ---------------------------------------------------------------------------


class TestBookmarksQt:
    def test_ctrl_f2_zero_mutation_navigation_shift_and_gutter_ctrl_click(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("L0\nL1\nL2\nL3\nL4\nL5")
        before_html = ed.toHtml()
        ed.document().setModified(False)

        # Toggle bookmarks on lines 1 and 4 via Ctrl+F2
        for line_no in (1, 4):
            blk = ed.document().findBlockByNumber(line_no)
            c = ed.textCursor()
            c.setPosition(blk.position())
            ed.setTextCursor(c)
            QTest.keyClick(ed, Qt.Key_F2, Qt.ControlModifier)
            qapp.processEvents()

        assert ed.get_bookmarked_lines() == [1, 4]
        assert ed.document().isModified() is False
        assert ed.toHtml() == before_html
        ed._line_number_gutter.repaint()

        # F2 forward wrap & Shift+F2 reverse wrap
        c = ed.textCursor()
        c.setPosition(0)
        ed.setTextCursor(c)
        QTest.keyClick(ed, Qt.Key_F2)
        assert ed.textCursor().blockNumber() == 1
        QTest.keyClick(ed, Qt.Key_F2)
        assert ed.textCursor().blockNumber() == 4
        QTest.keyClick(ed, Qt.Key_F2)
        assert ed.textCursor().blockNumber() == 1
        QTest.keyClick(ed, Qt.Key_F2, Qt.ShiftModifier)
        assert ed.textCursor().blockNumber() == 4

        # Insert new line at line 0 -> bookmarks auto-shift to [2, 5]
        c.setPosition(0)
        ed.setTextCursor(c)
        c.insertText("NEW_TOP\n")
        qapp.processEvents()
        assert ed.get_bookmarked_lines() == [2, 5]

        # Ctrl+Click gutter toggles bookmark on line 0
        cr0 = ed.cursorRect(QTextCursor(ed.document().findBlockByNumber(0)))
        QTest.mouseClick(
            ed._line_number_gutter,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier,
            QPoint(6, cr0.center().y()),
        )
        qapp.processEvents()
        assert 0 in ed.get_bookmarked_lines()

    def test_bookmark_copy_cut_remove_undo_and_image_preservation(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("keep0\nmark1\nimg\ufffc\nmark3\nkeep4")
        ed.toggle_bookmark(1)
        ed.toggle_bookmark(3)

        # Copy
        assert ed.copy_bookmarked_lines() == 2
        assert QApplication.clipboard().text() == "mark1\nmark3"

        # Remove bookmarked (1-step undo)
        before = ed.toPlainText()
        removed, skipped = ed.remove_bookmarked_lines(keep_bookmarked=False)
        assert (removed, skipped) == (2, 0)
        assert "mark1" not in ed.toPlainText() and "img\ufffc" in ed.toPlainText()
        ed.undo()
        assert ed.toPlainText() == before

        # Remove unbookmarked preserves \ufffc image line cleanly
        ed.clear_all_bookmarks()
        ed.toggle_bookmark(1)
        ed.toggle_bookmark(3)
        rem_un, skip_un = ed.remove_bookmarked_lines(keep_bookmarked=True)
        assert rem_un == 2 and skip_un == 1
        assert "img\ufffc" in ed.toPlainText()
        ed.undo()
        assert ed.toPlainText() == before

        # Cut (processEvents flushes Win32 clipboard lock between consecutive writes)
        ed.clear_all_bookmarks()
        ed.toggle_bookmark(1)
        qapp.processEvents()
        assert ed.cut_bookmarked_lines() == 1
        qapp.processEvents()
        assert QApplication.clipboard().text() == "mark1"
        assert "mark1" not in ed.toPlainText()


# ---------------------------------------------------------------------------
# 3. Native Qt Column Editor (`Alt+C`) Tests
# ---------------------------------------------------------------------------


class TestColumnEditorQt:
    def test_column_editor_ps_array_preset_numbering_and_protected_line(self, standalone_editor, qapp, monkeypatch):
        ed = standalone_editor
        ed.setPlainText("u1@ex.com\nu2@ex.com\nu3@ex.com\nfooter")

        # Select first 3 lines and open ColumnEditorDialog via preset
        doc = ed.document()
        c = ed.textCursor()
        c.setPosition(0)
        c.setPosition(doc.findBlockByNumber(2).position() + len("u3@ex.com"), QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(c)

        def _pick_ps_array(dlg: ColumnEditorDialog) -> int:
            dlg.apply_preset("ps_single_array")
            assert "@(\n'u1@ex.com',\n'u2@ex.com',\n'u3@ex.com'\n)" == dlg.preview_edit.toPlainText()
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(ColumnEditorDialog, "exec", _pick_ps_array)
        assert ed.open_column_editor_dialog() is True
        assert "@(\n'u1@ex.com',\n'u2@ex.com',\n'u3@ex.com'\n)\nfooter" == ed.toPlainText()
        ed.undo()
        assert ed.toPlainText() == "u1@ex.com\nu2@ex.com\nu3@ex.com\nfooter"

        # Sequential SRV-01..SRV-03 skipping embedded image line
        ed.setPlainText("web\n\ufffc\ndb\napp")
        t_cnt, s_cnt = ed.apply_column_transform_spec(
            ColumnTransformSpec(mode="number", prefix="SRV-", start_num=1, step=1, zero_pad=2)
        )
        assert (t_cnt, s_cnt) == (3, 1)
        assert ed.toPlainText() == "SRV-01web\n\ufffc\nSRV-02db\nSRV-03app"


# ---------------------------------------------------------------------------
# 4. Detached Window 1:1 Parity & Detach/Dock Bookmark Survival
# ---------------------------------------------------------------------------


def test_detached_parity_extract_column_editor_and_bookmark_survival(isolated_app, monkeypatch):
    win: TechPadMainWindow = isolated_app["win"]
    qapp = isolated_app["qapp"]

    main_ed = win.tab_widget.get_current_editor()
    assert main_ed is not None
    main_ed.setPlainText("Main note untouched")
    main_tabs_before = win.tab_widget.count()

    win.create_new_tab()
    ed = win.tab_widget.get_current_editor()
    assert ed is not None
    ed.setPlainText("line0\nline1\nline2\nline3\nline4")
    ed.toggle_bookmark(1)
    ed.toggle_bookmark(3)
    assert ed.get_bookmarked_lines() == [1, 3]

    # Detach into DetachedTicketWindow -> bookmarks [1, 3] survive!
    det_win = win.detach_active_ticket(ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    qapp.processEvents()
    assert ed.get_bookmarked_lines() == [1, 3]

    # 🔖 Bookmarks submenu & Extract Bookmarked Lines to New Tab inside Detached
    menu = ed.create_custom_context_menu(QPoint(10, 10))
    act_ext = _find_menu_action(menu, "Extract Bookmarked Lines to New Tab")
    assert act_ext is not None and act_ext.isEnabled() is True
    act_ext.trigger()
    menu.deleteLater()
    qapp.processEvents()
    assert det_win.tab_widget.count() == 2
    assert win.tab_widget.count() == main_tabs_before
    assert det_win.get_active_editor().toPlainText() == "line1\nline3"

    # Column Editor works in DetachedTicketWindow
    def _pick_bullets(dlg: ColumnEditorDialog) -> int:
        dlg.apply_preset("bullet_list")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ColumnEditorDialog, "exec", _pick_bullets)
    assert det_win._open_column_editor() is True
    assert det_win.get_active_editor().toPlainText() == "- line1\n- line3"

    # Dock original ticket back -> bookmarks [1, 3] still intact in Main T-Notes!
    assert win.dock_ticket_back(ed.scratchpad_id) is True
    qapp.processEvents()
    assert ed.get_bookmarked_lines() == [1, 3]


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
        "src/core/bookmarks_and_column_ops.py",
        "src/ui/dialogs/column_editor_dialog.py",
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


def test_bookmarks_and_column_ops_has_zero_pyside6_imports():
    path = Path(__file__).resolve().parents[1] / "src/core/bookmarks_and_column_ops.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("PySide6")
