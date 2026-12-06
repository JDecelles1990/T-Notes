"""Tests for Pass 2 enhancements: clickable https links, link-bleed prevention, and NeonAnimatedScrollBar."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl, QVariantAnimation
from PySide6.QtGui import QColor, QEnterEvent, QMouseEvent, QPointingDevice, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.editor import TechPadEditor
from src.ui.components.neon_scrollbar import NeonAnimatedScrollBar
from src.ui.detached_window import DetachedSplitPickerDialog
from src.core.ticket_placement import TicketLocationEntry, DETACHED_SPLIT
from src.ui.main_window import TechPadMainWindow


def _build_services(tmp_path: Path):
    manager = DatabaseManager(tmp_path / "pass2_test.db")
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    return manager, scratch_service, img_service, session_service


def test_pasting_https_creates_clickable_anchor_and_prevents_link_bleed(qapp):
    editor = TechPadEditor(scratchpad_id=1, image_service=None)
    editor.resize(500, 300)
    editor.show()
    qapp.processEvents()

    # (a) Paste plain URL text
    mime = QMimeData()
    mime.setText("https://example.com")
    editor.insertFromMimeData(mime)
    qapp.processEvents()

    # Verify inserted link text is a clickable neon-cyan anchor
    c_inside = QTextCursor(editor.document())
    c_inside.setPosition(5)
    fmt_inside = c_inside.charFormat()
    assert fmt_inside.isAnchor() is True
    assert fmt_inside.anchorHref() == "https://example.com"
    assert fmt_inside.foreground().color().name().lower() == "#38bdf8"

    # (b) Typing immediately after the pasted link MUST produce plain non-anchor text
    editor.setFocus()
    QTest.keyClicks(editor, " follow-up")
    qapp.processEvents()

    plain = editor.toPlainText()
    assert "https://example.com follow-up" in plain

    after_pos = plain.index("follow-up") + 2
    c_after = QTextCursor(editor.document())
    c_after.setPosition(after_pos)
    fmt_after = c_after.charFormat()
    assert fmt_after.isAnchor() is False
    assert fmt_after.anchorHref() == ""
    assert fmt_after.fontUnderline() is False
    assert editor.currentCharFormat().isAnchor() is False
    assert editor.currentCharFormat().anchorHref() == ""

    # Rich-HTML link paste also resets anchor format afterward
    editor.clear()
    html_mime = QMimeData()
    html_mime.setHtml('<a href="https://contoso.example/docs">Contoso Docs</a>')
    html_mime.setText("Contoso Docs")
    editor.insertFromMimeData(html_mime)
    QTest.keyClick(editor, Qt.Key_Space)
    QTest.keyClicks(editor, "plain")
    c_rich_after = QTextCursor(editor.document())
    c_rich_after.setPosition(len(editor.toPlainText()) - 1)
    assert c_rich_after.charFormat().isAnchor() is False
    assert c_rich_after.charFormat().anchorHref() == ""
    editor.close()


def test_https_click_opens_browser_drag_does_not_and_task_toggle_preserved(qapp):
    editor = TechPadEditor(scratchpad_id=2, image_service=None)
    editor.resize(600, 320)
    editor.show()
    qapp.processEvents()

    mime = QMimeData()
    mime.setText("https://portal.azure.com")
    editor.insertFromMimeData(mime)
    QTest.keyPress(editor, Qt.Key_Return)
    editor.insert_checklist_item()
    QTest.keyClicks(editor, "Verify tenant MFA")
    qapp.processEvents()

    # Locate midpoint of the https link and midpoint of the [ ] task anchor
    link_pos = editor.cursorRect(QTextCursor(editor.document())).center()
    # Find char 5 inside "https://portal.azure.com"
    c_link = QTextCursor(editor.document())
    c_link.setPosition(5)
    link_pt = editor.cursorRect(c_link).center()
    assert editor.anchorAt(link_pt) == "https://portal.azure.com"

    with patch("src.ui.components.editor.QDesktopServices.openUrl") as mock_open:
        QTest.mouseClick(editor.viewport(), Qt.LeftButton, Qt.NoModifier, link_pt)
        qapp.processEvents()
        mock_open.assert_called_once()
        assert mock_open.call_args[0][0] == QUrl("https://portal.azure.com")

        # Drag-selection starting on link and ending far away should NOT open browser
        mock_open.reset_mock()
        drag_end = QPoint(link_pt.x() + 45, link_pt.y())
        QTest.mousePress(editor.viewport(), Qt.LeftButton, Qt.NoModifier, link_pt)
        ev_move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(drag_end),
            QPointF(editor.viewport().mapToGlobal(drag_end)),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
            QPointingDevice.primaryPointingDevice(),
        )
        editor.mouseMoveEvent(ev_move)
        QTest.mouseRelease(editor.viewport(), Qt.LeftButton, Qt.NoModifier, drag_end)
        qapp.processEvents()
        mock_open.assert_not_called()

    # (c) Checklist task://toggle anchor remains intact
    plain_before = editor.toPlainText()
    assert "[ ]" in plain_before
    task_idx = plain_before.index("[ ]") + 1
    c_task = QTextCursor(editor.document())
    c_task.setPosition(task_idx)
    task_pt = editor.cursorRect(c_task).center()
    assert editor.anchorAt(task_pt) == "task://toggle"

    with patch("src.ui.components.editor.QDesktopServices.openUrl") as mock_open:
        QTest.mouseClick(editor.viewport(), Qt.LeftButton, Qt.NoModifier, task_pt)
        qapp.processEvents()
        mock_open.assert_not_called()
    assert "[✔]" in editor.toPlainText()
    editor.close()


def test_neon_animated_scrollbars_on_split_panels_and_lists(qapp, tmp_path: Path):
    manager, scratch_service, img_service, session_service = _build_services(tmp_path)
    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    try:
        win.show()
        win.create_new_tab()
        win.open_split_view()
        qapp.processEvents()

        sec_ed = win.secondary_tab_widget.get_current_editor()
        assert sec_ed is not None
        vbar = sec_ed.verticalScrollBar()
        hbar = sec_ed.horizontalScrollBar()
        assert isinstance(vbar, NeonAnimatedScrollBar)
        assert isinstance(hbar, NeonAnimatedScrollBar)

        # HistoryDrawer lists also use NeonAnimatedScrollBar vertically & horizontally
        assert isinstance(win.history_drawer.list_tickets.verticalScrollBar(), NeonAnimatedScrollBar)
        assert isinstance(win.history_drawer.list_tickets.horizontalScrollBar(), NeonAnimatedScrollBar)
        assert isinstance(win.history_drawer.list_related.verticalScrollBar(), NeonAnimatedScrollBar)
        assert isinstance(win.history_drawer.list_related.horizontalScrollBar(), NeonAnimatedScrollBar)

        # Hover & scroll shimmer animation behavior + clean idle/hide stop
        sec_ed.setPlainText("\n".join(f"Split pane reference line {i}" for i in range(120)))
        qapp.processEvents()
        vbar._on_value_changed(20)
        if vbar.isVisible() and vbar.minimum() < vbar.maximum():
            assert vbar._shimmer_anim.state() == QVariantAnimation.Running
        vbar.enterEvent(QEnterEvent(QPointF(2.0, 2.0), QPointF(2.0, 2.0), QPointF(2.0, 2.0)))
        assert vbar._hovered is True
        vbar.stop_animations()
        assert vbar._shimmer_anim.state() != QVariantAnimation.Running
        assert not vbar._scroll_idle_timer.isActive()

        # Narrow Split Ticket Picker enables horizontal scrolling for long titles/badges
        directory = {
            DETACHED_SPLIT: [
                TicketLocationEntry(
                    scratchpad_id=10,
                    slot=DETACHED_SPLIT,
                    title="#INC-99999 (45m) ✅4/4 — Very Long Customer Organization Name & Exchange Hybrid Certificate Renewal",
                    is_pane_active=False,
                    is_dirty=False,
                )
            ]
        }
        picker = DetachedSplitPickerDialog(directory, split_open=True)
        picker.resize(220, 240)
        picker.show()
        qapp.processEvents()
        p_hbar = picker.list_widget.horizontalScrollBar()
        p_vbar = picker.list_widget.verticalScrollBar()
        assert isinstance(p_hbar, NeonAnimatedScrollBar)
        assert isinstance(p_vbar, NeonAnimatedScrollBar)
        assert p_hbar.maximum() > 0
        picker.hide()
        qapp.processEvents()
        assert not p_hbar._scroll_idle_timer.isActive()
        picker.close()
    finally:
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()
