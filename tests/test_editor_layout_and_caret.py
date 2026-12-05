"""Regression tests for full-width ticket layout sanitization and rapid-Enter caret stability."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTextEdit

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.services.image_service import ImageService
from src.ui.components.editor import TechPadEditor


def _make_editor(tmp_path) -> tuple[DatabaseManager, TechPadEditor, int]:
    db_mgr = DatabaseManager(tmp_path / "editor_layout_caret.db")
    init_database(db_mgr)
    tid = ScratchpadRepository(db_mgr).create("INC-9999", "Contoso", "Layout & Caret Test", "")
    img_svc = ImageService(ImageRepository(db_mgr))
    editor = TechPadEditor(scratchpad_id=tid, image_service=img_svc)
    editor.resize(900, 600)
    return db_mgr, editor, tid


def test_narrow_html_load_paste_and_shared_sidebar_width(qapp, tmp_path):
    """Narrow HTML wrappers/tables and shared sidebar setDocument() must never lock TechPadEditor to a narrow column."""
    db_mgr, editor, tid = _make_editor(tmp_path)
    try:
        # Store an 85% JPEG screenshot so we also verify image://local/ rendering & width preservation
        sample_img = QImage(320, 120, QImage.Format_ARGB32)
        sample_img.fill(0xFF007ACC)
        img_name, img_url, jpeg_bytes, _ = editor.image_service.create_embedded_image(sample_img)
        editor.image_service.repo.save_image(tid, img_name, jpeg_bytes)

        narrow_stored_html = (
            '<div style="width: 220px; max-width: 240px; margin-right: 420px; padding-right: 180px;">'
            '<table width="210" style="width: 210px;"><tr><td width="210" style="width: 210px;">'
            '<p>This long diagnostic paragraph should wrap across the full 900px editor pane instead of being squeezed into 220 pixels on the left side.</p>'
            '<p><a href="task://toggle" style="color: #4ade80; text-decoration: none; font-family: Consolas; font-weight: bold;">[ ]</a>&nbsp;Verify DNS on <a href="https://portal.azure.com" style="color: #4fc1ff; text-decoration: underline;">https://portal.azure.com</a></p>'
            '<div style="background-color: #252526; border: 1px solid #3c3c3c; font-family: Consolas; color: #9cdcfe;"><code>ipconfig /flushdns</code></div>'
            f'<p><img src="{img_url}" width="320" height="120" /></p>'
            "</td></tr></table></div>"
        )

        editor.show()
        qapp.processEvents()
        editor.load_content(narrow_stored_html)
        qapp.processEvents()

        # 1. LineWrapMode is WidgetWidth and document textWidth tracks full viewport width
        assert editor.lineWrapMode() == QTextEdit.LineWrapMode.WidgetWidth
        vp_w = editor.viewport().width()
        assert vp_w > 700
        assert abs(editor.document().textWidth() - vp_w) <= 2.0
        # Narrow container CSS did not survive into Qt's laid-out HTML
        out_html = editor.toHtml()
        assert "margin-right:420px" not in out_html.replace(" ", "").lower()
        assert "max-width:240px" not in out_html.replace(" ", "").lower()
        assert 'width="210"' not in out_html
        # Preserved image dimensions, task://toggle link, https:// link, and Consolas code block
        assert img_url in out_html
        assert 'width="320"' in out_html
        assert 'href="task://toggle"' in out_html
        assert "https://portal.azure.com" in out_html
        assert "Consolas" in out_html
        # Line wrapping spans wide viewport (text does not wrap into 6+ short lines)
        first_block_layout = editor.document().firstBlock().layout()
        assert first_block_layout.lineCount() <= 2

        # 2. Simulate narrow 240px sidebar sharing editor.document() (like M365 / History Active Ticket pane)
        sidebar_ed = TechPadEditor(scratchpad_id=1, image_service=editor.image_service)
        sidebar_ed.resize(240, 500)
        sidebar_ed.setDocument(editor.document())
        sidebar_ed.show()
        qapp.processEvents()
        assert editor.document().textWidth() <= 250.0

        # Returning focus / showing main editor restores full width even without a resizeEvent
        sidebar_ed.hide()
        editor.sync_document_width()
        qapp.processEvents()
        assert abs(editor.document().textWidth() - editor.viewport().width()) <= 2.0

        # 3. Pasting rich HTML with fixed narrow width from clipboard sanitizes it & preserves full width
        paste_mime = QMimeData()
        paste_mime.setHtml('<div style="width: 180px; margin-right: 500px;"><p>Pasted wide line from Outlook email body for ticket triage.</p></div>')
        paste_mime.setText("Pasted wide line from Outlook email body for ticket triage.")
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        editor.setTextCursor(cursor)
        editor.insertFromMimeData(paste_mime)
        qapp.processEvents()
        pasted_out = editor.toHtml().replace(" ", "").lower()
        assert "margin-right:500px" not in pasted_out
        assert "width:180px" not in pasted_out
        assert abs(editor.document().textWidth() - editor.viewport().width()) <= 2.0
    finally:
        editor.close()
        editor.deleteLater()
        db_mgr.close()


def test_rapid_enter_caret_stability_never_splits_words(qapp, tmp_path):
    """Pressing Enter rapidly near URLs and checklists must never jump the caret or split words like 'destination'."""
    db_mgr, editor, _tid = _make_editor(tmp_path)
    try:
        editor.show()
        qapp.processEvents()

        # Case A: Rapid Enter at end of document after bare URL and word 'destination'
        editor.setPlainText(
            "Check https://portal.azure.com/login first.\n"
            "Verify destination server health and firewall rules www.contoso.com"
        )
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        editor.setTextCursor(cursor)
        qapp.processEvents()

        initial_blocks = editor.document().blockCount()
        for _ in range(6):
            QTest.keyClick(editor, Qt.Key.Key_Return)
            qapp.processEvents()

        plain_after_end = editor.toPlainText()
        assert "destination" in plain_after_end
        assert editor.document().blockCount() == initial_blocks + 6
        end_cursor = editor.textCursor()
        assert end_cursor.blockNumber() == editor.document().blockCount() - 1
        assert end_cursor.positionInBlock() == 0

        # Case B: Rapid Enter mid-document between a bare URL line and a line containing 'destination'
        editor.setPlainText(
            "Step 1: Open https://admin.microsoft.com\n"
            "Step 2: Confirm destination mailbox replication completes"
        )
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.Start)
        cursor.movePosition(QTextCursor.EndOfBlock)
        editor.setTextCursor(cursor)
        qapp.processEvents()

        mid_initial_blocks = editor.document().blockCount()
        for _ in range(5):
            QTest.keyClick(editor, Qt.Key.Key_Return)
            qapp.processEvents()

        plain_after_mid = editor.toPlainText()
        assert "destination" in plain_after_mid
        assert editor.document().blockCount() == mid_initial_blocks + 5
        mid_cursor = editor.textCursor()
        assert mid_cursor.blockNumber() == 5
        assert mid_cursor.positionInBlock() == 0

        # Bare URL on first line was converted in-place without scrambling following text
        check_anchor_cur = QTextCursor(editor.document())
        pos_url = plain_after_mid.find("https://admin.microsoft.com")
        assert pos_url >= 0
        check_anchor_cur.setPosition(pos_url + 3)
        assert check_anchor_cur.charFormat().isAnchor() is True
        assert check_anchor_cur.charFormat().anchorHref() == "https://admin.microsoft.com"

        # Typing after Space-linkified URL continues on normal non-link formatting and Enter works cleanly
        tail_cur = editor.textCursor()
        tail_cur.movePosition(QTextCursor.End)
        editor.setTextCursor(tail_cur)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClicks(editor, "https://example.org")
        QTest.keyClick(editor, Qt.Key.Key_Space)
        QTest.keyClicks(editor, "destination")
        for _ in range(3):
            QTest.keyClick(editor, Qt.Key.Key_Return)
        qapp.processEvents()
        assert "destination" in editor.toPlainText()
        assert editor.textCursor().blockNumber() == editor.document().blockCount() - 1
        assert editor.textCursor().positionInBlock() == 0
    finally:
        editor.close()
        editor.deleteLater()
        db_mgr.close()
