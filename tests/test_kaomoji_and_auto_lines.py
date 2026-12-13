"""Tests for kaomoji insertion (Ctrl+Enter / toolbar) and Word-style auto horizontal dividers."""

import random

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtTest import QTest

from src.core.kaomoji_bank import (
    KAOMOJI_ITEMS,
    format_kaomoji_line,
    random_single_kaomoji,
)
from src.services.image_service import ImageService
from src.ui.components.editor import TechPadEditor
from src.ui.components.toolbar import TechPadToolBar


# ---------------------------------------------------------------------------
# Pure-Python kaomoji_bank tests
# ---------------------------------------------------------------------------


def test_kaomoji_bank_deterministic_seeding():
    rng_a = random.Random(42)
    rng_b = random.Random(42)
    line_a = format_kaomoji_line(count=8, rng=rng_a)
    line_b = format_kaomoji_line(count=8, rng=rng_b)
    assert line_a == line_b
    assert line_a

    single_a = random_single_kaomoji(rng=random.Random(99))
    single_b = random_single_kaomoji(rng=random.Random(99))
    assert single_a == single_b
    assert single_a in KAOMOJI_ITEMS


def test_kaomoji_bank_edge_counts_and_special_chars():
    assert format_kaomoji_line(count=0) == ""
    assert format_kaomoji_line(count=-3) == ""

    # Larger than len(KAOMOJI_ITEMS) uses choices cleanly
    long_line = format_kaomoji_line(count=len(KAOMOJI_ITEMS) + 4, rng=random.Random(7))
    assert len(long_line) > len(KAOMOJI_ITEMS)

    # Backslashes and angle brackets must be preserved verbatim in the bank and editor
    wing_kaomoji = r"~~~///(^v^)\\\~~~"
    shrug_kaomoji = r"¯\_(ツ)_/¯"
    assert wing_kaomoji in KAOMOJI_ITEMS
    assert shrug_kaomoji in KAOMOJI_ITEMS


# ---------------------------------------------------------------------------
# Editor fixture
# ---------------------------------------------------------------------------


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
# Ctrl+Enter / Ctrl+Shift+Enter & Toolbar Kaomoji insertion tests
# ---------------------------------------------------------------------------


def test_ctrl_enter_kaomoji_line_and_single_undo(editor, qapp):
    editor.setFocus()
    QTest.keyClicks(editor, "Call notes before divider")
    QTest.keyClick(editor, Qt.Key_Return, Qt.ControlModifier)
    qapp.processEvents()

    plain = editor.toPlainText()
    assert plain.startswith("Call notes before divider\n")
    inserted_line = [ln for ln in plain.splitlines() if ln and ln != "Call notes before divider"][0]
    assert any(item in inserted_line for item in KAOMOJI_ITEMS)

    # Caret lands on a clean empty paragraph with reset default body formatting
    cursor = editor.textCursor()
    assert cursor.block().text() == ""
    assert not cursor.charFormat().isAnchor()
    assert cursor.charFormat().fontWeight() != QFont.Bold

    # Single Ctrl+Z reverts the entire kaomoji line cleanly
    editor.undo()
    qapp.processEvents()
    assert editor.toPlainText() == "Call notes before divider"


def test_ctrl_shift_enter_inserts_single_kaomoji_without_bleeding_bold_or_link(editor, qapp):
    editor.setFocus()
    # Type a URL + Space first to verify URL auto-linking still works alongside Ctrl+Enter
    QTest.keyClicks(editor, "https://example.com ")
    qapp.processEvents()
    assert 'href="https://example.com"' in editor.toHtml()

    # Apply bold right before Ctrl+Shift+Enter; single kaomoji should use clean body format
    fmt = editor.currentCharFormat()
    fmt.setFontWeight(QFont.Bold)
    editor.setCurrentCharFormat(fmt)

    QTest.keyClick(editor, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
    qapp.processEvents()

    plain = editor.toPlainText()
    after_url = plain.replace("https://example.com ", "")
    assert after_url in KAOMOJI_ITEMS
    assert not editor.currentCharFormat().isAnchor()
    assert editor.currentCharFormat().fontWeight() != QFont.Bold

    # Special backslash kaomojis never get stripped when inserted directly via cursor.insertText
    wing_kaomoji = r"~~~///(^v^)\\\~~~"
    editor.clear()
    rng_mock = random.Random(KAOMOJI_ITEMS.index(wing_kaomoji))
    # Force deterministic selection of wing_kaomoji via subclassed Random
    class _FixedRandom(random.Random):
        def choice(self, seq):
            return wing_kaomoji

    inserted = editor.insert_random_kaomoji_line(single=True, rng=_FixedRandom())
    assert inserted == wing_kaomoji
    assert wing_kaomoji in editor.toPlainText()


def test_kaomoji_toolbar_button_normal_and_shift_click(editor, qapp):
    toolbar = TechPadToolBar()
    toolbar.set_active_editor(editor)
    emitted = []
    toolbar.kaomoji_requested.connect(
        lambda alternate_mode: (
            emitted.append(alternate_mode),
            editor.insert_random_kaomoji_line(
                single=False,
                color_mode="gradient" if alternate_mode else "semantic",
            ),
        )
    )

    assert "🎭" == toolbar.btn_kaomoji.text()
    assert toolbar.btn_kaomoji.toolTip() == (
        "Insert Colorized Kaomoji Line (Ctrl+Enter) — Shift+Click for alternate color mode"
    )

    # Normal click -> default mode (alternate_mode=False)
    QTest.mouseClick(toolbar.btn_kaomoji, Qt.LeftButton)
    qapp.processEvents()
    assert emitted == [False]
    line_len = len(editor.toPlainText().strip())
    assert line_len >= 12

    # Shift+Click -> alternate color mode (alternate_mode=True) full kaomoji line
    editor.clear()
    QTest.mouseClick(toolbar.btn_kaomoji, Qt.LeftButton, Qt.ShiftModifier)
    qapp.processEvents()
    assert emitted == [False, True]
    assert len(editor.toPlainText().strip()) >= 12
    assert any(item in editor.toPlainText() for item in KAOMOJI_ITEMS)
    toolbar.deleteLater()


# ---------------------------------------------------------------------------
# Word-style Auto Horizontal Dividers (---, ___, ===, *** + Enter)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "trigger,expected_tokens",
    [
        ("---", ("border-bottom:1px", "#64748b", "border-bottom-style:solid")),
        ("_____", ("border-bottom:3px", "#38bdf8", "border-bottom-style:solid")),
        ("===", ("border-bottom:3px", "#818cf8", "border-bottom-style:double")),
        ("***", ("border-bottom:2px", "#f472b6", "border-bottom-style:dotted")),
    ],
)
def test_word_style_auto_dividers_convert_undo_and_round_trip(editor, qapp, trigger, expected_tokens):
    editor.setFocus()
    QTest.keyClicks(editor, "Header line")
    QTest.keyClick(editor, Qt.Key_Return)
    QTest.keyClicks(editor, trigger)
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()

    html = editor.toHtml()
    lower_html = html.lower()
    for token in expected_tokens:
        assert token in lower_html
    assert 'width="100%"' in lower_html
    assert trigger not in editor.toPlainText()

    # Caret must sit outside the table on a clean empty paragraph with reset formatting
    cursor = editor.textCursor()
    assert cursor.currentTable() is None
    assert cursor.block().text() == ""
    assert not cursor.charFormat().isAnchor()
    assert cursor.charFormat().fontWeight() != QFont.Bold

    # Typing after the divider produces clean body text below it
    QTest.keyClicks(editor, "Follow-up notes")
    qapp.processEvents()
    assert "Follow-up notes" in editor.toPlainText()

    # sanitize_layout_html + reload round-trip preserves the distinct divider style
    saved_html = editor.toHtml()
    sanitized = TechPadEditor.sanitize_layout_html(saved_html)
    for token in expected_tokens:
        assert token in sanitized.lower()

    editor2 = TechPadEditor(2, ImageService(None))
    editor2.resize(700, 450)
    editor2.setHtml(sanitized)
    reloaded_html = editor2.toHtml().lower()
    for token in expected_tokens:
        assert token in reloaded_html
    assert 'width="100%"' in reloaded_html
    editor2.deleteLater()

    # Undo typing "Follow-up notes", then verify ONE undo reverts the divider back to raw chars
    # First reset cleanly to test pure single-step Ctrl+Z right after divider conversion
    editor.clear()
    QTest.keyClicks(editor, trigger)
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()
    assert trigger not in editor.toPlainText()

    editor.undo()
    qapp.processEvents()
    assert editor.toPlainText() == trigger


@pytest.mark.parametrize("text_line", ["foo --- bar", "--", "__", "==", "**", "-_-", "prefix === suffix"])
def test_inline_or_short_punctuation_does_not_trigger_divider(editor, qapp, text_line):
    editor.setFocus()
    QTest.keyClicks(editor, text_line)
    QTest.keyClick(editor, Qt.Key_Return)
    qapp.processEvents()

    html = editor.toHtml().lower()
    assert "<table" not in html
    assert "border-bottom" not in html
    assert editor.toPlainText().startswith(text_line + "\n")
