"""Unit, native Qt, Main/Detached 1:1 parity, zero-mutation, and AST tests for Notepad++ Pass 2:
Regex Find/Replace with Extract Matching Lines & Split-View Diff (`Compare`).
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.core.regex_find_engine import (
    FindOptions,
    compile_find_pattern,
    evaluate_replacement,
    extract_matching_lines,
    find_all_matches,
)
from src.core.split_diff_engine import compute_split_diff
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
from src.ui.components.find_replace_bar import FindBar, FindReplaceBar
from src.ui.components.split_diff_bar import SplitDiffBar
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_app(qapp, tmp_path):
    db_file = tmp_path / "notepadpp_pass2.db"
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


@pytest.fixture
def standalone_editor(qapp):
    ed = TechPadEditor(1, None)
    ed.resize(780, 500)
    ed.show()
    ed.setFocus()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


# ---------------------------------------------------------------------------
# 1. Pure-Python Regex Find & Log-Extraction Engine Tests
# ---------------------------------------------------------------------------


class TestRegexFindEngine:
    def test_literal_case_whole_word_and_ip_regex(self):
        text = "ID=1 id=2 invalid\n10.0.0.1 and 192.168.1.25\nimg:\ufffc 10.0.0.2"

        r_lit = find_all_matches(text, FindOptions("id", use_regex=False, case_sensitive=False, whole_word=False))
        assert len(r_lit.spans) == 3

        r_case = find_all_matches(text, FindOptions("id", use_regex=False, case_sensitive=True, whole_word=True))
        assert len(r_case.spans) == 1
        assert text[r_case.spans[0].start : r_case.spans[0].end] == "id"

        r_ip = find_all_matches(
            text,
            FindOptions(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", use_regex=True),
        )
        matched_ips = [text[s.start : s.end] for s in r_ip.spans]
        assert matched_ips == ["10.0.0.1", "192.168.1.25", "10.0.0.2"]
        assert r_ip.spans[2].line_index == 2

    def test_zero_length_invalid_regex_and_truncation(self):
        res_zero = find_all_matches("abc\ndef", FindOptions(r"^", use_regex=True))
        assert res_zero.error is None
        assert res_zero.spans == []

        res_star = find_all_matches("bbb", FindOptions(r"a*", use_regex=True))
        assert res_star.error is None
        assert res_star.spans == []

        res_bad = find_all_matches("abc", FindOptions(r"[unclosed", use_regex=True))
        assert res_bad.error is not None
        assert res_bad.spans == []

        res_trunc = find_all_matches("x " * 30, FindOptions("x"), max_matches=5)
        assert res_trunc.truncated is True
        assert len(res_trunc.spans) == 5

    def test_extract_matching_lines_modes(self):
        text = "INFO ok\nERROR fail A and ERROR fail B\n\n\ufffcERROR img line\nDEBUG end"
        out, count, err = extract_matching_lines(text, FindOptions("ERROR"))
        assert err is None
        assert count == 2
        assert out == "ERROR fail A and ERROR fail B\nERROR img line"

        out_inv, count_inv, err_inv = extract_matching_lines(text, FindOptions("ERROR"), invert=True)
        assert err_inv is None
        assert count_inv == 2
        assert out_inv == "INFO ok\nDEBUG end"

        out_ln, count_ln, _ = extract_matching_lines(text, FindOptions("ERROR"), include_line_numbers=True)
        assert count_ln == 2
        assert out_ln.startswith("L2: ERROR fail A")
        assert "L4: ERROR img line" in out_ln

    def test_evaluate_replacement_backreferences_and_invalid_group(self):
        pat, err = compile_find_pattern(FindOptions(r"user=(\w+)", use_regex=True))
        assert err is None and pat is not None
        m = pat.search("user=alice")
        assert m is not None

        val, r_err = evaluate_replacement(m, r"upn:\1@alpine.example", use_regex=True)
        assert r_err is None
        assert val == "upn:alice@alpine.example"

        _, bad_err = evaluate_replacement(m, r"\9", use_regex=True)
        assert bad_err is not None


# ---------------------------------------------------------------------------
# 2. Pure-Python Split-View Diff Engine Tests
# ---------------------------------------------------------------------------


class TestSplitDiffEngine:
    def test_identical_additions_deletions_and_inline_spans(self):
        ident = compute_split_diff("a\nb\nc", "a\nb\nc")
        assert ident.is_identical is True
        assert ident.hunks == []

        added = compute_split_diff("a\nb", "a\nb\nc\nd")
        assert added.added_count == 2
        assert added.removed_count == 0
        assert added.changed_count == 0

        removed = compute_split_diff("a\nb\nc", "a")
        assert removed.removed_count == 2
        assert removed.added_count == 0

        changed = compute_split_diff("IP 10.0.0.1 ok", "IP 10.0.0.2 ok")
        assert changed.changed_count == 1
        assert len(changed.left_inline) >= 1
        assert len(changed.right_inline) >= 1
        assert "10.0.0.1"[changed.left_inline[0].start_col - 3 : changed.left_inline[0].end_col - 3] == "1"

    def test_ignore_whitespace_and_ignore_case(self):
        ws_diff = compute_split_diff("hello   world ", "hello world", ignore_whitespace=True)
        assert ws_diff.is_identical is True

        case_diff = compute_split_diff("Hello World", "hello world", ignore_case=True)
        assert case_diff.is_identical is True


# ---------------------------------------------------------------------------
# 3. Native Qt Find Bar, Regex Replace All & Extract to New Tab Tests
# ---------------------------------------------------------------------------


class TestFindBarRegexAndExtractQt:
    def test_find_bar_chips_invalid_regex_and_atomic_backref_replace(self, standalone_editor, qapp):
        ed = standalone_editor
        assert FindBar is FindReplaceBar
        ed.setPlainText("user=alice\nuser=bob\nother line")
        bar = ed.find_replace_bar
        bar.show_bar(replace_mode=True)
        qapp.processEvents()

        # Invalid regex sets error state cleanly without crash
        bar.btn_regex.setChecked(True)
        bar.txt_find.setText("[unclosed")
        qapp.processEvents()
        assert bar.lbl_matches.text() == "Invalid"
        assert bar._regex_error is not None
        assert bar.btn_extract.isEnabled() is False

        # Valid regex + \1 backreference Replace All reverts in ONE undo step
        bar.txt_find.setText(r"user=(\w+)")
        bar.txt_replace.setText(r"account:\1")
        qapp.processEvents()
        assert bar.lbl_matches.text() == "1 of 2"
        assert bar.btn_extract.isEnabled() is True

        # Extract Copy / Invert / Line Numbers
        assert bar.extract_copy_matching() == 2
        assert QApplication.clipboard().text() == "user=alice\nuser=bob"
        assert bar.extract_copy_inverted() == 1
        assert QApplication.clipboard().text() == "other line"
        assert bar.extract_copy_with_line_numbers() == 2
        assert QApplication.clipboard().text().startswith("L1: user=alice")

        bar.replace_all()
        qapp.processEvents()
        assert ed.toPlainText() == "account:alice\naccount:bob\nother line"
        ed.undo()
        assert ed.toPlainText() == "user=alice\nuser=bob\nother line"

    def test_extract_matching_lines_to_new_tab_in_main(self, isolated_app):
        win: TechPadMainWindow = isolated_app["win"]
        qapp = isolated_app["qapp"]
        src_ed = win.tab_widget.get_current_editor()
        assert src_ed is not None
        src_text = "INFO start\nERROR disk full\nWARN retry\nERROR timeout"
        src_ed.setPlainText(src_text)
        before_tabs = win.tab_widget.count()

        bar = src_ed.find_replace_bar
        bar.show_bar()
        bar.txt_find.setText("ERROR")
        qapp.processEvents()
        count = bar.extract_to_new_tab()
        qapp.processEvents()

        assert count == 2
        assert win.tab_widget.count() == before_tabs + 1
        new_ed = win.tab_widget.get_current_editor()
        assert new_ed is not src_ed
        assert new_ed.toPlainText() == "ERROR disk full\nERROR timeout"
        assert src_ed.toPlainText() == src_text


# ---------------------------------------------------------------------------
# 4. Native Qt Split-View Diff & Detached Window 1:1 Parity Tests
# ---------------------------------------------------------------------------


class TestSplitViewDiffAndDetachedParity:
    def test_main_split_diff_zero_mutation_hunks_sync_scroll_and_live_refresh(self, isolated_app):
        win: TechPadMainWindow = isolated_app["win"]
        qapp = isolated_app["qapp"]

        right_ed = win.tab_widget.get_current_editor()
        assert right_ed is not None
        right_ed.setPlainText("\n".join([f"line {i}" for i in range(40)] + ["target 10.0.0.2", "extra added"]))
        right_html = right_ed.toHtml()
        right_ed.document().setModified(False)

        win.create_new_tab()
        left_ed = win.tab_widget.get_current_editor()
        assert left_ed is not None
        left_ed.setPlainText("\n".join([f"line {i}" for i in range(40)] + ["target 10.0.0.1"]))
        left_html = left_ed.toHtml()
        left_ed.document().setModified(False)

        win.open_split_view(target_scratchpad_id=left_ed.scratchpad_id)
        qapp.processEvents()

        assert win.toggle_split_diff() is True
        qapp.processEvents()

        bar: SplitDiffBar = win.split_diff_bar
        assert bar.isVisible() is True
        assert bar.lbl_changed.text() == "~1"
        assert bar.lbl_added.text() == "+1"
        assert len(left_ed.extraSelections()) > 0
        assert len(right_ed.extraSelections()) > 0

        # Zero document mutation & dirty state untouched
        assert left_ed.document().isModified() is False
        assert right_ed.document().isModified() is False
        assert left_ed.toHtml() == left_html
        assert right_ed.toHtml() == right_html

        # Hunk navigation
        win.split_diff_controller.jump_next_hunk()
        qapp.processEvents()
        assert win.split_diff_controller.current_hunk_index == 0

        # Sync scroll without infinite recursion
        left_ed.verticalScrollBar().setValue(left_ed.verticalScrollBar().maximum())
        qapp.processEvents()
        assert right_ed.verticalScrollBar().value() > 0

        # Live edit recompute
        right_ed.setPlainText(left_ed.toPlainText())
        win.split_diff_controller.recompute_now()
        qapp.processEvents()
        assert bar.lbl_identical.isVisible() is True

        # Exiting Split View clears diff highlights and hides bar
        win.close_split_view()
        qapp.processEvents()
        assert bar.isVisible() is False
        assert len(left_ed._diff_extra_selections) == 0
        assert len(right_ed._diff_extra_selections) == 0

    def test_detached_window_split_diff_and_regex_extract_parity(self, isolated_app):
        win: TechPadMainWindow = isolated_app["win"]
        qapp = isolated_app["qapp"]

        main_ed = win.tab_widget.get_current_editor()
        assert main_ed is not None
        main_ed.setPlainText("Main untouched")
        main_tabs_before = win.tab_widget.count()

        win.create_new_tab()
        t_right = win.tab_widget.get_current_editor()
        t_right.setPlainText("ERROR alpha\nHello World\nOK beta")
        win.create_new_tab()
        t_left = win.tab_widget.get_current_editor()
        t_left.setPlainText("ERROR alpha\nhello   world\nOK gamma")

        det_win = win.detach_active_ticket(t_right.scratchpad_id)
        assert det_win is not None
        det_win.show()
        qapp.processEvents()

        # Mount left ticket using Detached Window's inline left-pane split picker
        picker = det_win.open_split_picker()
        assert picker.isVisible() is True
        det_win._on_picker_ticket_selected(t_left.scratchpad_id)
        qapp.processEvents()
        assert det_win.is_split_open is True

        # Toggle Compare inside DetachedTicketWindow
        assert det_win.toggle_split_diff() is True
        qapp.processEvents()
        dbar = det_win.split_diff_bar
        assert dbar.isVisible() is True
        assert det_win.btn_compare_split.isChecked() is True
        assert dbar.lbl_changed.text() == "~2"

        # Ignore Whitespace + Ignore Case collapses line 2 match -> only 1 changed line left
        dbar.btn_ignore_whitespace.setChecked(True)
        dbar.btn_ignore_case.setChecked(True)
        qapp.processEvents()
        assert dbar.lbl_changed.text() == "~1"

        # Regex Find + Extract to New Tab inside DetachedTicketWindow
        fbar = t_right.find_replace_bar
        fbar.show_bar()
        fbar.btn_regex.setChecked(True)
        fbar.txt_find.setText(r"^ERROR\s+\w+")
        qapp.processEvents()
        assert fbar.extract_to_new_tab() == 1
        qapp.processEvents()
        assert det_win.tab_widget.count() == 2
        assert win.tab_widget.count() == main_tabs_before
        assert main_ed.toPlainText() == "Main untouched"

        # Close diff cleanly
        det_win.split_diff_controller.deactivate()
        qapp.processEvents()
        assert dbar.isVisible() is False
        assert det_win.btn_compare_split.isChecked() is False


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
        "src/core/regex_find_engine.py",
        "src/core/split_diff_engine.py",
        "src/ui/components/find_replace_bar.py",
        "src/ui/components/split_diff_bar.py",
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


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/regex_find_engine.py",
        "src/core/split_diff_engine.py",
    ],
)
def test_core_engines_have_zero_pyside6_imports(rel_path: str):
    path = Path(__file__).resolve().parents[1] / rel_path
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6"), rel_path
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("PySide6"), rel_path
