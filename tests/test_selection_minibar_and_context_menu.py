"""Tests for Rounded Box / Remove Box, SelectionMiniBar, and curated context menu."""

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtTest import QTest

from src.services.image_service import ImageService
from src.ui.components.editor import TechPadEditor
from test_ui_integration import main_window  # noqa: F401


@pytest.fixture
def editor(qapp):
    ed = TechPadEditor(1, ImageService(None))
    ed.resize(700, 450)
    ed.show()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


# ---------------------------------------------------------------------------
# 1. Rounded Box & Remove Box + HTML round-trip + Single-Step Undo
# ---------------------------------------------------------------------------


def test_wrap_and_remove_rounded_box_preserves_formatting_and_round_trips(editor, qapp):
    editor.setHtml("<p>Intro line</p><p>Highlight <b>BoldText</b> target</p><p>Outro line</p>")

    # Cursor without selection should not wrap
    c = editor.textCursor()
    c.setPosition(2)
    editor.setTextCursor(c)
    assert editor.wrap_selection_in_rounded_box() is False

    # Select "Highlight BoldText target"
    plain = editor.toPlainText()
    start = plain.index("Highlight")
    end = start + len("Highlight BoldText target")
    c.setPosition(start)
    c.setPosition(end, QTextCursor.KeepAnchor)
    editor.setTextCursor(c)

    assert editor.wrap_selection_in_rounded_box() is True
    assert editor.is_selection_or_cursor_in_rounded_box() is True

    wrapped_html = editor.toHtml().lower()
    assert "#38bdf8" in wrapped_html
    assert "#1e293b" in wrapped_html
    assert "700" in wrapped_html or "bold" in wrapped_html

    # Sanitization + reload round-trip keeps the rounded box table intact
    sanitized = TechPadEditor.sanitize_layout_html(editor.toHtml())
    assert "#38bdf8" in sanitized.lower()
    assert "#1e293b" in sanitized.lower()
    editor2 = TechPadEditor(2, ImageService(None))
    editor2.resize(700, 450)
    editor2.setHtml(sanitized)
    assert "#38bdf8" in editor2.toHtml().lower()
    assert 'width="100%"' in editor2.toHtml().lower()
    editor2.deleteLater()

    # Remove Box cleanly unwraps text while keeping bold formatting
    assert editor.remove_rounded_box_from_selection_or_block() is True
    assert editor.is_selection_or_cursor_in_rounded_box() is False
    unwrapped_plain = editor.toPlainText()
    assert "Intro line" in unwrapped_plain
    assert "Highlight BoldText target" in unwrapped_plain
    assert "Outro line" in unwrapped_plain
    unwrapped_html = editor.toHtml().lower()
    assert "#1e293b" not in unwrapped_html
    assert "700" in unwrapped_html

    # Single Ctrl+Z restores the box, and a second undo restores original unboxed text
    editor.undo()
    qapp.processEvents()
    assert editor.is_selection_or_cursor_in_rounded_box() is True
    editor.undo()
    qapp.processEvents()
    assert editor.is_selection_or_cursor_in_rounded_box() is False
    assert "Highlight BoldText target" in editor.toPlainText()


# ---------------------------------------------------------------------------
# 2. Floating Selection Mini Formatting Bar
# ---------------------------------------------------------------------------


def test_selection_mini_bar_visibility_no_focus_steal_and_dismissal(editor, qapp):
    editor.setPlainText("Line one with selectable sample text\nLine two body")
    editor.setFocus()
    qapp.processEvents()
    assert editor.hasFocus() is True

    # Highlight "selectable"
    c = editor.textCursor()
    c.setPosition(14)
    c.setPosition(24, QTextCursor.KeepAnchor)
    editor.setTextCursor(c)
    assert editor.show_selection_mini_bar() is True

    mini_bar = editor.selection_mini_bar
    assert mini_bar.isVisible() is True
    assert editor.hasFocus() is True  # Never steals focus from editor
    assert mini_bar.btn_box.text() == "▭ Box"

    # Toggle Bold via mini bar button without losing editor focus
    QTest.mouseClick(mini_bar.btn_bold, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert "700" in editor.toHtml()
    assert editor.hasFocus() is True

    # Wrap selection in Rounded Box via mini bar button
    QTest.mouseClick(mini_bar.btn_box, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert editor.is_selection_or_cursor_in_rounded_box() is True

    # Select inside the box -> mini bar switches to Remove Box label
    box_cur = editor.textCursor()
    box_cur.select(QTextCursor.SelectionType.WordUnderCursor)
    editor.setTextCursor(box_cur)
    assert editor.show_selection_mini_bar() is True
    assert mini_bar.btn_box.text() == "✕ Remove Box"

    # Dismiss on Esc key
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert mini_bar.isVisible() is False

    # Show again, dismiss on scrollContentsBy
    assert editor.show_selection_mini_bar() is True
    assert mini_bar.isVisible() is True
    editor.scrollContentsBy(0, 10)
    qapp.processEvents()
    assert mini_bar.isVisible() is False

    # Show again, dismiss when selection clears
    assert editor.show_selection_mini_bar() is True
    assert mini_bar.isVisible() is True
    clear_c = editor.textCursor()
    clear_c.clearSelection()
    editor.setTextCursor(clear_c)
    qapp.processEvents()
    assert mini_bar.isVisible() is False


# ---------------------------------------------------------------------------
# 3. Curated, Context-Aware Right-Click Menu
# ---------------------------------------------------------------------------


def _collect_menu_labels(menu):
    labels = []
    for act in menu.actions():
        if act.isSeparator():
            continue
        labels.append(act.text())
        if act.menu() is not None:
            labels.extend(_collect_menu_labels(act.menu()))
    return labels


def test_context_menu_curated_with_image_link_checklist_and_box(main_window, qapp):
    main_window.show()
    qapp.processEvents()
    editor = main_window.tab_widget.get_current_editor()
    assert editor is not None

    # Default text selection -> Wrap Selection in Rounded Box + standard actions + curated submenus
    editor.setPlainText("Selected phrase for context menu")
    c = editor.textCursor()
    c.setPosition(0)
    c.setPosition(8, QTextCursor.KeepAnchor)
    editor.setTextCursor(c)

    menu = editor.create_custom_context_menu(QPoint(10, 10))
    top_labels = [a.text() for a in menu.actions() if not a.isSeparator()]
    all_labels = _collect_menu_labels(menu)

    assert "▭ Wrap Selection in Rounded Box" in top_labels
    assert any("Copy" in lbl for lbl in top_labels)
    assert any("Insert" in lbl for lbl in top_labels)
    assert any("Ticket & Tools" in lbl for lbl in top_labels)
    assert any("View & Export" in lbl for lbl in top_labels)
    assert any("Random Kaomoji Line" in lbl for lbl in all_labels)
    assert any("Horizontal Divider" in lbl for lbl in all_labels)
    assert any("Copy Entire Formatted Note" in lbl for lbl in all_labels)
    assert any("Format Ticket Summary" in lbl for lbl in all_labels)
    assert any("Detach Active Tab" in lbl for lbl in all_labels)
    assert any("Translate Selection" in lbl for lbl in all_labels)
    # Unimplemented features must NOT appear on MainWindow when absent
    assert not any("Scrub PII" in lbl for lbl in all_labels)

    # Inside rounded box -> offers Remove Rounded Box instead of Wrap
    assert editor.wrap_selection_in_rounded_box() is True
    menu_in_box = editor.create_custom_context_menu(QPoint(10, 10))
    top_box_labels = [a.text() for a in menu_in_box.actions() if not a.isSeparator()]
    assert "✕ Remove Rounded Box" in top_box_labels
    assert "▭ Wrap Selection in Rounded Box" not in top_box_labels

    # Right-clicking an image preserves image actions alongside curated menu
    editor.clear()
    img = QImage(24, 24, QImage.Format.Format_RGB32)
    img.fill(0x00FF00)
    editor.insert_embedded_image(img)
    qapp.processEvents()
    img_cur = editor.textCursor()
    img_cur.setPosition(0)
    img_pt = editor.cursorRect(img_cur).center()
    menu_img = editor.create_custom_context_menu(img_pt)
    img_labels = _collect_menu_labels(menu_img)
    assert "📐 Resize & Annotate Image..." in img_labels
    assert "📋 Copy Image" in img_labels

    # Right-clicking a task://toggle checkbox or https:// link exposes context actions
    editor.setHtml('<p><a href="task://toggle">[ ]</a> check item &nbsp; <a href="https://contoso.com">contoso</a></p>')
    qapp.processEvents()
    task_cur = editor.textCursor()
    task_cur.setPosition(1)
    task_menu = editor.create_custom_context_menu(editor.cursorRect(task_cur).center())
    assert "☑ Toggle Task Completion" in _collect_menu_labels(task_menu)

    link_idx = editor.toPlainText().index("contoso")
    link_cur = editor.textCursor()
    link_cur.setPosition(link_idx + 2)
    link_menu = editor.create_custom_context_menu(editor.cursorRect(link_cur).center())
    link_labels = _collect_menu_labels(link_menu)
    assert "🔗 Open Link in Browser" in link_labels
    assert "📋 Copy Link URL" in link_labels


def test_selection_mini_bar_has_no_sqlite3_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    source = (root / "src/ui/components/selection_mini_bar.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value)
