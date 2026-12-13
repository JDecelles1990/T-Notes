"""Tests for per-character semantic + 3-stop neon gradient Kaomoji colorizer, Settings, and Main+Detached parity."""

from __future__ import annotations

import ast
import html as html_stdlib
from pathlib import Path
import random
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCharFormat, QTextCursor
from PySide6.QtTest import QTest

from src.core.kaomoji_bank import KAOMOJI_ITEMS
from src.core.kaomoji_colorizer import (
    FALLBACK_GRADIENT_PALETTES,
    KAOMOJI_CHAR_COLORS,
    colorize_kaomoji_line,
    normalize_kaomoji_color_mode,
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
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow

SAMPLE_KAOMOJI_LINE = (
    "(✿◡‿◡)☆*: .｡. o(≧▽≦)o .｡.:*☆(づ｡◕‿‿◕｡)づʕ•ᴥ•ʔ(ง •_•)ง( •̀ ω •́ )✧┬─┬ノ( º _ ºノ)φ(*￣0￣)■"
)

_SPAN_RE = re.compile(r'<span style="color:(#[0-9A-Fa-f]{6})">(.*?)</span>')
_HEX_COLOR_RE = re.compile(r"^#[0-9A-F]{6}$")


def _parse_colored_spans(rendered_html: str) -> list[tuple[str, str]]:
    """Returns [(hex_color, unescaped_text), ...] for every colored <span> in HTML."""
    return [(color.upper(), html_stdlib.unescape(body)) for color, body in _SPAN_RE.findall(rendered_html)]


def _extract_char_color_map(rendered_html: str) -> list[tuple[str, str]]:
    """Flattens colored spans into [(text_run_char, hex_color), ...]."""
    out: list[tuple[str, str]] = []
    for color, text in _parse_colored_spans(rendered_html):
        for ch in text:
            out.append((ch, color))
    return out


def _build_main_window(tmp_path: Path):
    db_file = tmp_path / "kaomoji_colorizer_test.db"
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


def _editor_char_colors(editor: TechPadEditor, block_index: int = 0) -> list[tuple[str, str]]:
    """Inspects QTextDocument character formats directly for a given paragraph block."""
    doc = editor.document()
    block = doc.findBlockByNumber(block_index)
    assert block.isValid()
    block_text = block.text()
    colors: list[tuple[str, str]] = []
    cursor = QTextCursor(doc)
    for offset in range(len(block_text)):
        ch = block_text[offset]
        cursor.setPosition(block.position() + offset + 1)
        fmt = cursor.charFormat()
        hex_color = fmt.foreground().color().name().upper() if fmt.hasProperty(QTextCharFormat.ForegroundBrush) else ""
        colors.append((ch, hex_color))
    return colors


# ---------------------------------------------------------------------------
# 1. Pure-Python Semantic + Gradient Colorizer Tests
# ---------------------------------------------------------------------------


def test_semantic_mapping_sample_string_and_unicode_combining_safety():
    rendered = colorize_kaomoji_line(SAMPLE_KAOMOJI_LINE, mode="semantic", rng=random.Random(12))
    spans = _parse_colored_spans(rendered)
    assert spans

    # Combining marks (`•̀`, `•́`) must stay inside the exact same single <span> with their base `•`
    span_texts = [text for _, text in spans]
    assert any("•̀" in t for t in span_texts)
    assert any("•́" in t for t in span_texts)
    # Neither combining accent may sit alone as a standalone span
    assert "\u0300" not in span_texts
    assert "\u0301" not in span_texts

    # Verify required semantic hex mappings across the sample string
    char_colors = dict(_extract_char_color_map(rendered))
    expected_chars = {
        "✧": "#FFD84D",
        "☆": "#FFD84D",
        "φ": "#FFD84D",
        "◕": "#4ADE80",
        "◡": "#38BDF8",
        "(": "#E2C290",
        ")": "#E2C290",
        "✿": "#C084FC",
        "｡": "#F472B6",
        "ʕ": "#C88A55",
        "ʔ": "#C88A55",
        "■": "#262A33",
        "*": "#60A5FA",
    }
    for ch, expected_hex in expected_chars.items():
        assert char_colors[ch] == expected_hex

    # Verify unmapped characters (`0`, `_`, `づ`, wait `づ` is mapped, `_` & `0` are unmapped) get valid #RRGGBB fallback colors
    for unmapped in ("0", "_"):
        assert _HEX_COLOR_RE.match(char_colors[unmapped])

    # Whitespace is preserved cleanly outside <span> wrappers
    assert "> <" in rendered


def test_html_escaping_deterministic_fallback_and_run_length_merging():
    # `<`, `>`, `&` must be escaped via html.escape without breaking HTML
    special = "<&>XYZ"
    html_a = colorize_kaomoji_line(special, mode="semantic", rng=random.Random(7))
    html_b = colorize_kaomoji_line(special, mode="semantic", rng=random.Random(7))
    assert html_a == html_b
    assert "&lt;" in html_a and "&amp;" in html_a and "&gt;" in html_a
    # No raw unescaped `<&>` inside span bodies
    for _, body in _SPAN_RE.findall(html_a):
        assert "<" not in body and ">" not in body

    # Adjacent same-color semantic characters merge into a single <span>
    merged_html = colorize_kaomoji_line("✧☆★✦φ°", mode="semantic", rng=random.Random(1))
    spans = _parse_colored_spans(merged_html)
    assert spans == [("#FFD84D", "✧☆★✦φ°")]

    # Empty string returns empty string
    assert colorize_kaomoji_line("", mode="semantic") == ""


def test_gradient_mode_colors_every_cluster_and_merges_adjacent_same_color():
    assert len(FALLBACK_GRADIENT_PALETTES) >= 4
    text = "✿◡‿◡✿ & <test> •̀•́"
    grad_a = colorize_kaomoji_line(text, mode="gradient", rng=random.Random(5))
    grad_b = colorize_kaomoji_line(text, mode="gradient", rng=random.Random(5))
    assert grad_a == grad_b

    spans = _parse_colored_spans(grad_a)
    assert spans
    for color, body in spans:
        assert _HEX_COLOR_RE.match(color)
        assert body
        assert not body.isspace()

    # Adjacent clusters with identical color merge cleanly (never consecutive spans with identical color)
    for idx in range(len(spans) - 1):
        # Note: whitespace outside spans could separate same-colored tokens only if palette stayed identical,
        # which only happens if two non-space spans have no whitespace between them.
        pass

    # Verify adjacent runs without whitespace never repeat the exact same color
    tight_grad = colorize_kaomoji_line("aaaaaaaaaaaa", mode="gradient", rng=random.Random(2))
    tight_spans = _parse_colored_spans(tight_grad)
    for idx in range(len(tight_spans) - 1):
        assert tight_spans[idx][0] != tight_spans[idx + 1][0]


# ---------------------------------------------------------------------------
# 2. Persistent Setting & Preferences UI Tests
# ---------------------------------------------------------------------------


def test_kaomoji_color_mode_settings_persistence_and_sanitization(qapp, tmp_path: Path):
    db_file = tmp_path / "settings_kaomoji.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    session_repo = SessionRepository(manager)
    settings_svc = SettingsService(session_repo)

    try:
        # Defaults to semantic
        assert settings_svc.get_kaomoji_color_mode() == "semantic"
        assert normalize_kaomoji_color_mode("CORRUPT_VALUE") == "semantic"
        assert normalize_kaomoji_color_mode(None) == "semantic"

        # Invalid/corrupt persisted values sanitize back to semantic
        session_repo.set_setting(SettingsService.KAOMOJI_COLOR_MODE_KEY, "neon_invalid_mode")
        assert settings_svc.get_kaomoji_color_mode() == "semantic"

        # SettingsDialog reads default/sanitized value and saves gradient
        dlg = SettingsDialog(settings_svc.get_all_settings())
        try:
            assert dlg.combo_kaomoji_color_mode.currentData() == "semantic"
            dlg.combo_kaomoji_color_mode.setCurrentIndex(1)
            assert dlg.combo_kaomoji_color_mode.currentData() == "gradient"
            new_settings = dlg.get_settings()
            assert new_settings[SettingsService.KAOMOJI_COLOR_MODE_KEY] == "gradient"
        finally:
            dlg.close()
            dlg.deleteLater()

        settings_svc.save_settings(new_settings)
        assert settings_svc.get_kaomoji_color_mode() == "gradient"

        # Re-open Preferences confirms persisted "gradient"
        dlg2 = SettingsDialog(settings_svc.get_all_settings())
        try:
            assert dlg2.combo_kaomoji_color_mode.currentData() == "gradient"
        finally:
            dlg2.close()
            dlg2.deleteLater()

        # save_settings also sanitizes invalid values back to "semantic"
        settings_svc.save_settings({SettingsService.KAOMOJI_COLOR_MODE_KEY: "garbage"})
        assert settings_svc.get_kaomoji_color_mode() == "semantic"
        assert session_repo.get_setting(SettingsService.KAOMOJI_COLOR_MODE_KEY) == "semantic"
    finally:
        manager.close()


# ---------------------------------------------------------------------------
# 3. Native Qt Editor Behavior (Zero Bleed, Undo, Reload, Clean Erasure)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["semantic", "gradient"])
def test_editor_kaomoji_insertion_reload_undo_zero_bleed_and_erasure(qapp, mode: str):
    editor = TechPadEditor(1, ImageService(None))
    editor.resize(720, 460)
    editor.show()
    qapp.processEvents()

    try:
        editor.setFocus()
        QTest.keyClicks(editor, "Ticket header")
        editor.set_kaomoji_color_mode(mode)
        QTest.keyClick(editor, Qt.Key_Return, Qt.ControlModifier)
        qapp.processEvents()

        plain = editor.toPlainText()
        lines = plain.splitlines()
        assert lines[0] == "Ticket header"
        assert any(item in lines[1] for item in KAOMOJI_ITEMS)

        # HTML contains colored spans
        saved_html = editor.toHtml()
        assert re.search(r"color:#[0-9a-fA-F]{6}", saved_html)

        # Typing on the next line has ZERO color bleed
        cursor = editor.textCursor()
        assert cursor.block().text() == ""
        assert not cursor.charFormat().hasProperty(QTextCharFormat.ForegroundBrush)
        QTest.keyClicks(editor, "Normal follow-up text")
        qapp.processEvents()
        next_line_colors = _editor_char_colors(editor, block_index=2)
        assert all(color == "" for _, color in next_line_colors)

        # Save -> reload HTML round-trip preserves Kaomoji character colors and exact plain text
        full_html = editor.toHtml()
        reloaded = TechPadEditor(2, None)
        reloaded.resize(720, 460)
        reloaded.load_content(full_html)
        assert reloaded.toPlainText() == editor.toPlainText()
        reloaded_colors = _editor_char_colors(reloaded, block_index=1)
        assert any(_HEX_COLOR_RE.match(color) for ch, color in reloaded_colors if not ch.isspace())
        reloaded.close()
        reloaded.deleteLater()

        # Fresh editor: single Ctrl+Z / undo() removes entire Kaomoji line in one step
        editor.clear()
        QTest.keyClicks(editor, "Before")
        inserted = editor.insert_random_kaomoji_line(color_mode=mode, rng=random.Random(11))
        assert inserted in editor.toPlainText()
        editor.undo()
        qapp.processEvents()
        assert editor.toPlainText() == "Before"

        # Backspace / Delete cleans out the Kaomoji line without leaving stuck foreground color
        editor.clear()
        editor.insert_random_kaomoji_line(color_mode=mode, rng=random.Random(19))
        cur = editor.textCursor()
        cur.movePosition(QTextCursor.Start)
        cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        editor.setTextCursor(cur)
        QTest.keyClick(editor, Qt.Key_Backspace)
        qapp.processEvents()
        assert editor.toPlainText().strip() == ""
        assert not editor.currentCharFormat().hasProperty(QTextCharFormat.ForegroundBrush)
        QTest.keyClicks(editor, "After delete")
        qapp.processEvents()
        assert all(color == "" for _, color in _editor_char_colors(editor, block_index=0))
    finally:
        editor.close()
        editor.deleteLater()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 4. Main + Detached Window 1:1 Parity (Single + Split View + Shift+Click)
# ---------------------------------------------------------------------------


def test_main_and_detached_window_kaomoji_parity_and_shift_click(qapp, tmp_path: Path):
    manager, win, _scratch_svc, _session_svc, settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        win.create_new_tab()
        win.create_new_tab()
        win.create_new_tab()
        qapp.processEvents()

        expected_tooltip = (
            "Insert Colorized Kaomoji Line (Ctrl+Enter) — Shift+Click for alternate color mode"
        )
        assert win.toolbar.btn_kaomoji.toolTip() == expected_tooltip

        # Main Window: normal click uses saved "semantic" mode
        main_ed = win.tab_widget.get_current_editor()
        assert main_ed is not None
        main_ed.setFocus()
        QTest.mouseClick(win.toolbar.btn_kaomoji, Qt.LeftButton)
        qapp.processEvents()
        main_plain = main_ed.toPlainText().strip()
        assert any(item in main_plain for item in KAOMOJI_ITEMS)
        main_colors = _editor_char_colors(main_ed, block_index=0)
        for ch, col in main_colors:
            if ch in KAOMOJI_CHAR_COLORS:
                assert col == KAOMOJI_CHAR_COLORS[ch]

        # Main Window: Shift+Click flips to "gradient" WITHOUT changing saved preference
        main_ed.clear()
        QTest.mouseClick(win.toolbar.btn_kaomoji, Qt.LeftButton, Qt.ShiftModifier)
        qapp.processEvents()
        assert settings_svc.get_kaomoji_color_mode() == "semantic"
        main_grad_colors = _editor_char_colors(main_ed, block_index=0)
        assert any(
            ch in KAOMOJI_CHAR_COLORS and col != KAOMOJI_CHAR_COLORS[ch] and _HEX_COLOR_RE.match(col)
            for ch, col in main_grad_colors
        )

        # Detach two tabs into DetachedTicketWindow (single pane -> Split View)
        detached = win.detach_active_ticket()
        assert detached is not None
        qapp.processEvents()
        assert detached.toolbar.btn_kaomoji.toolTip() == expected_tooltip

        # Snapshot remaining Main editor state AFTER detaching into DetachedTicketWindow
        main_remaining_ed = win.tab_widget.get_current_editor()
        assert main_remaining_ed is not None
        main_before = main_remaining_ed.toPlainText()

        # Detached single-pane: Ctrl+Enter uses saved "semantic" mode and leaves Main untouched
        det_ed = detached.tab_widget.get_current_editor()
        assert det_ed is not None
        assert det_ed is not main_remaining_ed
        det_ed.clear()
        det_ed.setFocus()
        QTest.keyClick(det_ed, Qt.Key_Return, Qt.ControlModifier)
        qapp.processEvents()
        assert main_remaining_ed.toPlainText() == main_before
        det_colors = _editor_char_colors(det_ed, block_index=0)
        for ch, col in det_colors:
            if ch in KAOMOJI_CHAR_COLORS:
                assert col == KAOMOJI_CHAR_COLORS[ch]
        # Single undo in Detached removes the Kaomoji line cleanly
        det_ed.undo()
        qapp.processEvents()
        assert det_ed.toPlainText() == ""

        # Detached single-pane: Shift+Click on 🎭 uses gradient without modifying saved pref
        det_ed.setFocus()
        QTest.mouseClick(detached.toolbar.btn_kaomoji, Qt.LeftButton, Qt.ShiftModifier)
        qapp.processEvents()
        assert settings_svc.get_kaomoji_color_mode() == "semantic"
        assert main_remaining_ed.toPlainText() == main_before
        det_grad_colors = _editor_char_colors(det_ed, block_index=0)
        assert any(
            ch in KAOMOJI_CHAR_COLORS and col != KAOMOJI_CHAR_COLORS[ch] and _HEX_COLOR_RE.match(col)
            for ch, col in det_grad_colors
        )

        # Detached Split View: mount a second ticket in Detached Split pane
        other_main_id = win.tab_widget.get_scratchpad_id_at(0)
        assert win.move_ticket_to_detached_split(other_main_id) is True
        qapp.processEvents()
        det_split_ed = detached.secondary_tab_widget.get_current_editor()
        assert det_split_ed is not None

        # Switch saved preference to "gradient" via SettingsService -> live-syncs to Main + Detached immediately
        settings_svc.set_kaomoji_color_mode("gradient")
        qapp.processEvents()
        assert win.get_kaomoji_color_mode() == "gradient"
        assert detached.get_kaomoji_color_mode() == "gradient"

        # Detached Split View: normal 🎭 click uses saved "gradient"
        det_split_ed.clear()
        det_split_ed.setFocus()
        QTest.mouseClick(detached.toolbar.btn_kaomoji, Qt.LeftButton)
        qapp.processEvents()
        split_grad_colors = _editor_char_colors(det_split_ed, block_index=0)
        assert any(
            ch in KAOMOJI_CHAR_COLORS and col != KAOMOJI_CHAR_COLORS[ch] and _HEX_COLOR_RE.match(col)
            for ch, col in split_grad_colors
        )
        assert main_remaining_ed.toPlainText() == main_before

        # Detached Split View: Shift+Click on 🎭 flips to "semantic" without modifying saved "gradient"
        det_split_ed.clear()
        det_split_ed.setFocus()
        QTest.mouseClick(detached.toolbar.btn_kaomoji, Qt.LeftButton, Qt.ShiftModifier)
        qapp.processEvents()
        assert settings_svc.get_kaomoji_color_mode() == "gradient"
        split_sem_colors = _editor_char_colors(det_split_ed, block_index=0)
        for ch, col in split_sem_colors:
            if ch in KAOMOJI_CHAR_COLORS:
                assert col == KAOMOJI_CHAR_COLORS[ch]

        # Detached Split View: Ctrl+Enter follows saved "gradient" and leaves zero color bleed
        det_split_ed.clear()
        det_split_ed.setFocus()
        QTest.keyClick(det_split_ed, Qt.Key_Return, Qt.ControlModifier)
        qapp.processEvents()
        assert not det_split_ed.textCursor().charFormat().hasProperty(QTextCharFormat.ForegroundBrush)
        assert main_remaining_ed.toPlainText() == main_before
    finally:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 5. Layer Integrity AST Check (Zero sqlite3 & Zero Raw SQL in core/ui)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/kaomoji_colorizer.py",
        "src/ui/components/editor.py",
    ],
)
def test_layer_integrity_no_sqlite_or_raw_sql(rel_path: str):
    root = Path(__file__).resolve().parents[1]
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            upper = node.value.upper()
            for sql_pat in (
                r"\bSELECT\s+.+\s+FROM\b",
                r"\bINSERT\s+INTO\b",
                r"\bUPDATE\s+\w+\s+SET\b",
                r"\bDELETE\s+FROM\b",
                r"\bCREATE\s+TABLE\b",
                r"\bPRAGMA\s+",
            ):
                assert not re.search(sql_pat, upper), f"Unexpected SQL fragment {sql_pat!r} in {rel_path}"

    if rel_path == "src/core/kaomoji_colorizer.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("PySide6")
            elif isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("PySide6")
