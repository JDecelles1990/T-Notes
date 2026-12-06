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


def test_wide_main_editor_never_shrinks_alongside_narrow_m365_and_history_panes(qapp, tmp_path):
    """Wide main editor textWidth must track its own viewport even alongside narrow/hidden M365 and History panes."""
    from PySide6.QtTest import QTest
    from src.services.scratchpad_service import ScratchpadService
    from src.ui.components.history_search_page import HistorySearchPage
    from src.ui.m365.launcher_widget import M365LauncherWidget

    db_mgr = DatabaseManager(tmp_path / "layout_isolation.db")
    init_database(db_mgr)
    conn = db_mgr.get_connection()
    repo = ScratchpadRepository(db_mgr)
    img_service = ImageService(ImageRepository(db_mgr))
    service = ScratchpadService(repo, img_service)

    sid = repo.create("INC-9001", "Contoso", "Wrap Isolation Test", "")
    ticket = service.get_ticket(sid)

    main_editor = TechPadEditor(scratchpad_id=sid, image_service=img_service)
    m365 = M365LauncherWidget(scratchpad_service=service, image_service=img_service)
    history = HistorySearchPage(get_conn=lambda: conn)
    history.scratchpad_service = service

    try:
        main_editor.resize(980, 620)
        main_editor.show()
        main_editor.load_content("<p>" + ("Long diagnostic note sentence for full-width wrapping. " * 8) + "</p>")

        # Bind narrow visible M365 pane (260px) and narrow/hidden History pane (220px)
        m365.resize(860, 560)
        m365.show()
        m365.ticket_sidebar.setFixedWidth(260)
        m365.set_active_ticket(main_editor, ticket_data=ticket, scratchpad_service=service, image_service=img_service)

        history.resize(860, 560)
        history.set_active_ticket(main_editor, ticket_data=ticket, scratchpad_service=service, image_service=img_service)
        # Keep History's ticket sidebar hidden initially, then show narrow
        assert history.ticket_sidebar.isHidden()

        qapp.processEvents()
        QTest.qWait(50)
        qapp.processEvents()

        main_vw = float(main_editor.viewport().width())
        assert main_vw > 700.0
        assert main_editor.lineWrapMode() == TechPadEditor.LineWrapMode.WidgetWidth
        assert main_editor.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert abs(main_editor.document().textWidth() - main_vw) <= 2.0

        # Show History Active Ticket sidebar at narrow width and process events/timers
        history.show()
        history.ticket_panel_toggle.setChecked(True)
        history.ticket_sidebar.setFixedWidth(220)
        qapp.processEvents()
        QTest.qWait(100)
        qapp.processEvents()

        # Documents remain independent and main editor never shrinks to M365 or History width
        assert m365.ticket_editor.document() is not main_editor.document()
        assert history.ticket_editor.document() is not main_editor.document()
        assert abs(main_editor.document().textWidth() - main_vw) <= 2.0
        assert main_editor.document().textWidth() > 700.0

        # Resizing main editor updates its own document width cleanly
        main_editor.resize(1120, 640)
        qapp.processEvents()
        new_vw = float(main_editor.viewport().width())
        assert new_vw > main_vw
        assert abs(main_editor.document().textWidth() - new_vw) <= 2.0
    finally:
        m365.unbind_active_ticket()
        history.unbind_active_ticket()
        main_editor.close()
        m365.close()
        history.close()
        main_editor.deleteLater()
        m365.deleteLater()
        history.deleteLater()
        db_mgr.close()
