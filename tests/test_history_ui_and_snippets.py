"""Offscreen UI layout, AutoWidthComboBox popup, HTML snippet sanitizer, and Detached parity tests."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QListWidgetItem, QStyleOptionViewItem

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.snippet_sanitizer import sanitize_preview_snippet, sanitize_snippet_html
from src.ui.components.auto_width_combo import AutoWidthComboBox
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.components.history_search_page import HistoryItemDelegate, HistorySearchPage
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def history_env(qapp, tmp_path):
    db_file = tmp_path / "history_ui_test.db"
    db_mgr = DatabaseManager(db_file)
    init_database(db_mgr)

    scratch_repo = ScratchpadRepository(db_mgr)
    img_repo = ImageRepository(db_mgr)
    session_repo = SessionRepository(db_mgr)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    return db_mgr, scratch_service, img_service, session_service


def _mapped_rect(widget, ancestor) -> QRect:
    top_left = widget.mapTo(ancestor, QPoint(0, 0))
    return QRect(top_left, widget.size())


def test_history_filter_header_no_overlap_at_1200_and_960(history_env, qapp):
    db_mgr, _scratch, _img, _sess = history_env
    page = HistorySearchPage(get_conn=db_mgr.get_connection)
    page.client_combo.addItem("Enterprise Cloud Infrastructure & Managed Services Inc.", "ent")
    page.domain_combo.addItem("Identity › Active Directory / GPO", "domain.ad")
    page.symptom_combo.addItem("Provisioning / Onboarding", "symptom.prov")
    page.resolution_combo.addItem("Permissions / Access", "res.perm")

    header_controls = [
        page.back_btn,
        page.search_input,
        page.mode_combo,
        page.semantic_btn,
        page.count_label,
        page.client_combo,
        page.date_combo,
        page.domain_combo,
        page.symptom_combo,
        page.resolution_combo,
        page.sort_combo,
    ]

    try:
        for width, height in ((1200, 800), (960, 720)):
            page.resize(width, height)
            page.show()
            if page.layout():
                page.layout().activate()
            if page.filter_header.layout():
                page.filter_header.layout().activate()
            if page.filter_row_widget.layout():
                page.filter_row_widget.layout().activate()
            qapp.processEvents()

            assert page.search_input.width() >= 200
            rects = []
            for ctrl in header_controls:
                if ctrl.isVisible():
                    r = _mapped_rect(ctrl, page)
                    assert r.width() > 0 and r.height() > 0
                    assert r.right() <= page.width() + 2, f"{ctrl} clipped horizontally at {width}x{height}"
                    rects.append((ctrl, r))

            for i in range(len(rects)):
                ctrl_a, rect_a = rects[i]
                for j in range(i + 1, len(rects)):
                    ctrl_b, rect_b = rects[j]
                    assert not rect_a.intersects(rect_b), (
                        f"Overlap at {width}x{height}: {ctrl_a.objectName() or type(ctrl_a).__name__} {rect_a} "
                        f"intersects {ctrl_b.objectName() or type(ctrl_b).__name__} {rect_b}"
                    )
    finally:
        page.stop_background_workers()
        page.close()
        page.deleteLater()


def test_history_filter_autowidth_combobox_popups_and_tooltips(history_env, qapp):
    db_mgr, _scratch, _img, _sess = history_env
    page = HistorySearchPage(get_conn=db_mgr.get_connection)

    long_labels = {
        page.client_combo: "Contoso Global Enterprise Cloud Infrastructure Partners Ltd.",
        page.domain_combo: "Identity › Active Directory / GPO",
        page.symptom_combo: "Provisioning / Onboarding",
        page.resolution_combo: "Permissions / Access",
        page.date_combo: "Last 90 Days",
        page.sort_combo: "Newest Archived",
        page.mode_combo: "Smart",
    }

    page.client_combo.addItem(long_labels[page.client_combo], "contoso_ent")
    page.domain_combo.addItem(long_labels[page.domain_combo], "domain.ad_gpo")
    page.symptom_combo.addItem(long_labels[page.symptom_combo], "symptom.provisioning")
    page.resolution_combo.addItem(long_labels[page.resolution_combo], "resolution.permissions")

    page.resize(1100, 760)
    page.show()
    qapp.processEvents()

    try:
        for combo, expected_long_label in long_labels.items():
            assert isinstance(combo, AutoWidthComboBox)
            assert combo.view().textElideMode() == Qt.TextElideMode.ElideNone

            fm = combo.view().fontMetrics()
            max_item_advance = max(fm.horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))

            combo.showPopup()
            qapp.processEvents()
            try:
                assert combo.view().minimumWidth() > max_item_advance
            finally:
                combo.hidePopup()
                qapp.processEvents()

            idx = combo.findText(expected_long_label)
            assert idx >= 0
            combo.setCurrentIndex(idx)
            qapp.processEvents()
            assert expected_long_label in combo.toolTip()
    finally:
        page.stop_background_workers()
        page.close()
        page.deleteLater()


def test_sanitize_preview_snippet_strips_qt_html_and_truncated_tags():
    qt_html = (
        '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0//EN" '
        '"http://www.w3.org/TR/REC-html40/strict.dtd">\n'
        "<html><head><meta name=\"qrichtext\" content=\"1\" />"
        '<style type="text/css">p, li { white-space: pre-wrap; }</style></head>'
        '<body style="font-family:\'Segoe UI\';">'
        '<p style="margin-top:0px; margin-bottom:0px;">'
        '<a href="task://toggle/42">[x] Check DNS</a> &amp; flush cache&nbsp;'
        '<img src="image://local/abc-123" />'
        "</p>"
        '<p style="margin-top:0px; margin-bottom'
    )
    cleaned = sanitize_preview_snippet(qt_html, max_len=160)
    assert "<" not in cleaned and ">" not in cleaned
    assert "white-space" not in cleaned
    assert "DOCTYPE" not in cleaned
    assert "margin-top" not in cleaned
    assert "[x] Check DNS & flush cache" in cleaned
    assert "[Image]" in cleaned

    # Mid-tag leading attribute fragment from an FTS5 snippet window
    mid_slice = (
        'margin-bottom:0px; text-indent:0px;">VPN \x01timeout\x02 for '
        '&lt;jdoe@contoso.com&gt; <span style="color:#fff;">resolved</span>'
        '<p style="margin-top:0px;'
    )
    snip_html = sanitize_snippet_html(mid_slice)
    assert "margin-bottom" not in snip_html
    assert "margin-top" not in snip_html
    assert "<span" not in snip_html
    assert "<p" not in snip_html
    assert "<b>timeout</b>" in snip_html
    assert "&lt;jdoe@contoso.com&gt;" in snip_html


def test_history_card_and_drawer_render_sanitized_plain_text(history_env, qapp):
    db_mgr, scratch_service, _img, _sess = history_env

    qt_body = (
        '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0//EN" '
        '"http://www.w3.org/TR/REC-html40/strict.dtd">\n'
        '<html><head><style type="text/css">p, li { white-space: pre-wrap; }</style></head>'
        '<body><p style="margin-top:0px; margin-bottom:0px;">'
        'VPN tunnel reset for Acme &amp; Co&nbsp;after MFA token refresh'
        "</p></body></html>"
    )
    ticket = scratch_service.create_ticket(
        ticket_number="INC-9001",
        client_name="Acme",
        title="VPN MFA Reset",
    )
    scratch_service.save_content(ticket["id"], qt_body, {})
    scratch_service.archive_ticket(ticket["id"])

    # 1. HistorySearchPage browse + search card delegate rendering
    page = HistorySearchPage(get_conn=db_mgr.get_connection)
    page.resize(1100, 750)
    page.show()
    try:
        page.refresh_and_focus()
        qapp.processEvents()
        assert page.results_list.count() == 1

        item: QListWidgetItem = page.results_list.item(0)
        delegate = HistoryItemDelegate(page.results_list)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 340, 90)
        res = item.data(Qt.ItemDataRole.UserRole + 1)
        doc = delegate._build_document(opt, res)
        plain = doc.toPlainText()
        assert "VPN tunnel reset for Acme & Co after MFA token refresh" in plain
        assert "<p style=" not in plain
        assert "<style" not in plain
        assert "DOCTYPE" not in plain

        # Search query path (FTS5 snippet)
        page.search_input.setText("MFA")
        page._run_fresh_search()
        qapp.processEvents()
        assert page.results_list.count() == 1
        res_search = page.results_list.item(0).data(Qt.ItemDataRole.UserRole + 1)
        assert "<p style=" not in res_search.snippet_html
        assert "<style" not in res_search.snippet_html
        assert "<b>MFA</b>" in res_search.snippet_html
    finally:
        page.stop_background_workers()
        page.close()
        page.deleteLater()

    # 2. HistoryDrawer list preview
    drawer = HistoryDrawer(scratch_service)
    try:
        drawer.refresh_list()
        assert drawer.list_tickets.count() == 1
        drawer_text = drawer.list_tickets.item(0).text()
        assert "VPN tunnel reset for Acme" in drawer_text
        assert "<p" not in drawer_text
        assert "<style" not in drawer_text
    finally:
        drawer.close()
        drawer.deleteLater()


def test_detached_window_history_search_parity_and_sql_isolation(history_env, qapp):
    _db_mgr, scratch_service, img_service, session_service = history_env
    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    try:
        win.create_new_tab()
        qapp.processEvents()
        detached = win.detach_active_ticket()
        assert detached is not None
        assert detached.open_history_search_page(refresh_default=True) is True
        qapp.processEvents()

        det_page = detached.history_search_page
        assert det_page is not None
        for combo in (
            det_page.client_combo,
            det_page.date_combo,
            det_page.domain_combo,
            det_page.symptom_combo,
            det_page.resolution_combo,
            det_page.sort_combo,
            det_page.mode_combo,
        ):
            assert isinstance(combo, AutoWidthComboBox)
    finally:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()

    # Zero sqlite3 / raw SQL in new UI/service modules
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    for rel_path in (
        "src/ui/components/auto_width_combo.py",
        "src/ui/components/flow_layout.py",
        "src/services/snippet_sanitizer.py",
    ):
        source = (root / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(a.name != "sqlite3" for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value)
