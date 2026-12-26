"""Tests for Standalone Active Ticket & Split View HTML5 export and Qt Print Preview."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
import re

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QKeyEvent, QPageLayout
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication

from src.core.constants import LOG_BADGES
from src.core.global_shortcuts import match_global_shortcut
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.html_export_service import HtmlExportService, PaneExportInput
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.main_window import TechPadMainWindow


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _build_env(tmp_path: Path):
    manager = DatabaseManager(tmp_path / "html_print_test.db")
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    export_dir = tmp_path / "exports"
    html_service = HtmlExportService(image_service=img_service, default_export_dir=export_dir)
    return manager, scratch_repo, scratch_service, img_service, session_service, html_service


def test_active_ticket_html_embeds_base64_images_title_timestamp_and_conditional_duration(tmp_path: Path):
    manager, scratch_repo, _, img_service, _, html_service = _build_env(tmp_path)
    try:
        tid = scratch_repo.create("INC-501", "Acme Corp", "VPN Disconnect")
        qimg_mem = QImage(10, 10, QImage.Format_RGB32)
        qimg_mem.fill(0x22AA44)
        mem_name, _, mem_bytes, _ = img_service.create_embedded_image(qimg_mem)

        qimg_db = QImage(12, 12, QImage.Format_RGB32)
        qimg_db.fill(0xAA2244)
        db_name, _, db_bytes, _ = img_service.create_embedded_image(qimg_db)
        img_service.repo.save_image(tid, db_name, db_bytes)

        fixed_now = datetime(2026, 12, 6, 14, 30)
        raw_html = (
            '<body><p>Evidence:</p>'
            f'<p><img src="image://local/{mem_name}" /></p>'
            f'<p><img src="image://local/{db_name}" /></p></body>'
        )
        pane_timed = PaneExportInput(
            scratchpad_id=tid,
            title="#INC-501 — Acme Corp — VPN Disconnect",
            content_html=raw_html,
            elapsed_seconds=125,  # 00:02:05
            in_memory_images={mem_name: mem_bytes},
        )
        out_timed = html_service.build_active_ticket_html(pane_timed, exported_at=fixed_now)
        assert "<!DOCTYPE html>" in out_timed
        assert "#INC-501 — Acme Corp — VPN Disconnect" in out_timed
        assert "2026-12-06 14:30" in out_timed
        assert "00:02:05" in out_timed
        assert "image://local/" not in out_timed
        assert f"data:image/jpeg;base64,{base64.b64encode(mem_bytes).decode('ascii')}" in out_timed
        assert f"data:image/jpeg;base64,{base64.b64encode(db_bytes).decode('ascii')}" in out_timed

        pane_zero = PaneExportInput(
            scratchpad_id=tid,
            title="#INC-501 — No Stopwatch",
            content_html="<p>Quick check</p>",
            elapsed_seconds=0,
        )
        out_zero = html_service.build_active_ticket_html(pane_zero, exported_at=fixed_now)
        assert "2026-12-06 14:30" in out_zero
        assert "⏱" not in out_zero
    finally:
        manager.close()


def test_task_toggle_links_unwrap_to_non_link_checkbox_glyphs(tmp_path: Path):
    manager, _, _, _, _, html_service = _build_env(tmp_path)
    try:
        raw_html = (
            '<p><a href="task://toggle"><span style="color:#cbd5e1;">☐</span></a> Verify DNS</p>'
            '<p><a href="task://toggle">☑</a> Restart Tunnel</p>'
            '<p><a href="https://status.example.com">External Link</a></p>'
        )
        pane = PaneExportInput(scratchpad_id=1, title="Checklist Test", content_html=raw_html)
        out = html_service.build_active_ticket_html(pane)
        assert "task://toggle" not in out
        assert "☐" in out
        assert "☑" in out
        assert '<span class="task-checkbox"' in out
        assert 'href="https://status.example.com"' in out
    finally:
        manager.close()


def test_light_mode_sanitization_remaps_neutral_colors_and_preserves_all_log_badges(tmp_path: Path):
    manager, _, _, _, _, html_service = _build_env(tmp_path)
    try:
        badge_spans = "".join(
            (
                f'<span style="background-color: {b["bg_color"]}; color: {b["text_color"]}; '
                f'border: 1px solid {b["border_color"]};">{b["label"]}</span> '
            )
            for b in LOG_BADGES.values()
        )
        raw_html = (
            '<body style="background-color:#0f172a; color:#e2e8f0;">'
            '<p style="color:#f8fafc;">Light gray dark-mode paragraph</p>'
            '<pre style="background-color:#1e1e2e; color:#cbd5e1;">Get-MsolUser</pre>'
            f"<p>{badge_spans}</p>"
            "</body>"
        )
        pane = PaneExportInput(scratchpad_id=2, title="Light Mode Sanitization", content_html=raw_html)
        out = html_service.build_active_ticket_html(pane)

        assert 'color: #1e293b' in out
        assert 'background-color: #f1f5f9' in out
        assert "#f8fafc" not in out.lower()
        assert "#e2e8f0" not in out.lower()
        for key, badge in LOG_BADGES.items():
            assert badge["label"] in out, f"Missing label for {key}"
            assert badge["bg_color"].lower() in out.lower(), f"Lost bg_color for {key}"
            assert badge["text_color"].lower() in out.lower(), f"Lost text_color for {key}"
    finally:
        manager.close()


def test_active_ticket_portrait_pdf_render_via_qprinter(tmp_path: Path):
    _app()
    manager, scratch_repo, _, img_service, _, html_service = _build_env(tmp_path)
    try:
        tid = scratch_repo.create("INC-502", "Beta Ltd", "Outlook Profile")
        qimg = QImage(900, 400, QImage.Format_RGB32)
        qimg.fill(0x336699)
        img_name, _, img_bytes, _ = img_service.create_embedded_image(qimg)
        pane = PaneExportInput(
            scratchpad_id=tid,
            title="#INC-502 — Outlook Profile",
            content_html=f'<p>Profile corruption screenshot:</p><img src="image://local/{img_name}" width="900" />',
            elapsed_seconds=65,
            in_memory_images={img_name: img_bytes},
        )
        print_html = html_service.build_active_ticket_print_html(pane)
        assert 'width="640"' in print_html
        assert "00:01:05" in print_html

        pdf_path = tmp_path / "active_portrait.pdf"
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)
        printer.setOutputFileName(str(pdf_path))

        TechPadMainWindow.render_print_html_to_printer(print_html, printer)
        assert pdf_path.exists()
        raw_pdf = pdf_path.read_bytes()
        assert raw_pdf.startswith(b"%PDF-")
        assert len(raw_pdf) > 1000
    finally:
        manager.close()


def test_split_view_per_pane_image_isolation_no_cross_bleed(tmp_path: Path):
    manager, scratch_repo, _, img_service, _, html_service = _build_env(tmp_path)
    try:
        id1 = scratch_repo.create("INC-601", "Left Co", "Primary Issue")
        id2 = scratch_repo.create("INC-602", "Right Co", "Split Reference")

        q1 = QImage(10, 10, QImage.Format_RGB32)
        q1.fill(0xFF0000)
        n1, _, b1, _ = img_service.create_embedded_image(q1)
        img_service.repo.save_image(id1, n1, b1)

        q2 = QImage(14, 14, QImage.Format_RGB32)
        q2.fill(0x00FF00)
        n2, _, b2, _ = img_service.create_embedded_image(q2)
        img_service.repo.save_image(id2, n2, b2)

        assert b1 != b2
        # Give both panes DIFFERENT bytes under their own caches/IDs and verify Pane 1 cannot borrow Pane 2's asset
        pane1 = PaneExportInput(
            scratchpad_id=id1,
            title="INC-601 Left Co",
            content_html=f'<p>Left</p><img src="image://local/{n1}" /><img src="image://local/{n2}" />',
        )
        pane2 = PaneExportInput(
            scratchpad_id=id2,
            title="INC-602 Right Co",
            content_html=f'<p>Right</p><img src="image://local/{n2}" /><img src="image://local/{n1}" />',
        )

        out = html_service.build_split_view_html(pane1, pane2)
        b64_1 = base64.b64encode(b1).decode("ascii")
        b64_2 = base64.b64encode(b2).decode("ascii")

        sec1 = out.split('data-pane="primary"')[1].split('data-pane="split"')[0]
        sec2 = out.split('data-pane="split"')[1]
        assert b64_1 in sec1 and b64_2 not in sec1
        assert b64_2 in sec2 and b64_1 not in sec2
    finally:
        manager.close()


def test_split_view_html5_grid_landscape_excludes_history_and_filename_format(tmp_path: Path):
    manager, scratch_repo, scratch_service, _, _, html_service = _build_env(tmp_path)
    try:
        id1 = scratch_repo.create("INC-701", "Alpha", "AD Lockout")
        id2 = scratch_repo.create("INC-702", "Omega", "Firewall Rule")
        id_hist = scratch_repo.create("INC-999", "Archived", "Secret History Note")
        scratch_service.archive_ticket(id_hist)

        pane1 = PaneExportInput(scratchpad_id=id1, title="INC-701 AD Lockout", content_html="<p>Pane One Body</p>", elapsed_seconds=45)
        pane2 = PaneExportInput(scratchpad_id=id2, title="INC-702 Firewall Rule", content_html="<p>Pane Two Body</p>", elapsed_seconds=90)

        saved_path, filename = html_service.save_split_view_html(
            pane1,
            pane2,
            now=datetime(2026, 12, 6, 15, 0),
        )
        assert re.match(r"^SplitView_.+_and_.+\.html$", filename)
        content = saved_path.read_text(encoding="utf-8")
        assert "grid-template-columns: 1fr 1fr" in content
        assert "@page { size: landscape;" in content
        assert "Pane 1 — Primary" in content
        assert "Pane 2 — Split" in content
        assert "00:00:45" in content
        assert "00:01:30" in content
        assert "Secret History Note" not in content
    finally:
        manager.close()


def test_split_view_print_html_uses_two_column_table_and_48pct_image_width(tmp_path: Path):
    manager, _, _, _, _, html_service = _build_env(tmp_path)
    try:
        pane1 = PaneExportInput(
            scratchpad_id=10,
            title="Left Ticket",
            content_html='<p>Wide screenshot:</p><img src="data:image/jpeg;base64,AAAA" width="1200" height="600" />',
        )
        pane2 = PaneExportInput(
            scratchpad_id=11,
            title="Right Ticket",
            content_html='<p>Natural screenshot:</p><img src="data:image/jpeg;base64,BBBB" />',
        )
        print_html = html_service.build_split_view_print_html(pane1, pane2, printable_width_px=1000)
        assert '<table width="100%"' in print_html
        assert print_html.count('<td width="50%" valign="top"') == 2
        # ~48% of 1000px = 480px cap applied to oversized/unbounded images in Split View columns
        assert 'width="480"' in print_html
    finally:
        manager.close()


def test_split_view_landscape_pdf_render_and_inactive_split_guard(tmp_path: Path, monkeypatch):
    app = _app()
    manager, scratch_repo, scratch_service, img_service, session_service, _ = _build_env(tmp_path)
    win = TechPadMainWindow(scratch_service, img_service, session_service)
    try:
        # Initially Split View is inactive -> menu actions disabled, Ctrl+Shift+P blocked with toast
        assert not win.is_split_view_active
        assert not win.toolbar.act_export_split_html.isEnabled()
        assert not win.toolbar.act_print_split.isEnabled()
        assert match_global_shortcut(Qt.Key_P, has_ctrl=True, has_shift=False, has_alt=False) == "print_active"
        assert match_global_shortcut(Qt.Key_P, has_ctrl=True, has_shift=True, has_alt=False) == "print_split"

        preview_calls = []
        monkeypatch.setattr(
            win,
            "_open_print_preview",
            lambda html, orientation, title: preview_calls.append((orientation, title, html)),
        )

        # Dispatch Ctrl+Shift+P via eventFilter while Split View is closed -> status toast, no Print Preview
        ev_split_closed = QKeyEvent(QEvent.KeyPress, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
        assert win.eventFilter(win, ev_split_closed) is True
        assert "Split View is not active" in win.status_bar.currentMessage()
        assert preview_calls == []

        # Open a second ticket into Split View and verify actions enable + History is excluded + Landscape PDF renders
        t2 = scratch_repo.create("INC-802", "Client B", "Split Tab")
        t_hist = scratch_repo.create("INC-899", "Old Co", "Archived Excluded Note")
        scratch_service.archive_ticket(t_hist)
        win.open_split_view(t2)
        app.processEvents()

        assert win.is_split_view_active
        assert win.toolbar.act_export_split_html.isEnabled()
        assert win.toolbar.act_print_split.isEnabled()
        palette_labels = {entry.label for entry in win._build_command_palette_entries()}
        assert "Export Active Ticket (HTML)" in palette_labels
        assert "Print Active Ticket" in palette_labels
        assert "Export Split View (HTML)" in palette_labels
        assert "Print Split View" in palette_labels

        ev_split_open = QKeyEvent(QEvent.KeyPress, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
        assert win.eventFilter(win, ev_split_open) is True
        assert len(preview_calls) == 1
        orient, _, split_print_html = preview_calls[0]
        assert orient == QPageLayout.Orientation.Landscape
        assert "Archived Excluded Note" not in split_print_html

        # Render the generated Split View print HTML into a Landscape PDF file via QPrinter
        pdf_path = tmp_path / "split_landscape.pdf"
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        printer.setOutputFileName(str(pdf_path))
        TechPadMainWindow.render_print_html_to_printer(split_print_html, printer)
        raw_pdf = pdf_path.read_bytes()
        assert raw_pdf.startswith(b"%PDF-")
        assert len(raw_pdf) > 1000
    finally:
        win.quit_application()
        app.removeEventFilter(win)
        win.deleteLater()
        app.processEvents()
        manager.close()


def test_print_preview_default_margins_1_13mm_and_unclipped_zoom_combobox(tmp_path: Path, monkeypatch):
    import pytest
    from PySide6.QtCore import QMarginsF
    from PySide6.QtPrintSupport import QPrintPreviewDialog
    from PySide6.QtWidgets import QComboBox

    app = _app()
    manager, _scratch_repo, scratch_service, img_service, session_service, _ = _build_env(tmp_path)
    win = TechPadMainWindow(scratch_service, img_service, session_service)
    try:
        captured_previews: list[QPrintPreviewDialog] = []

        def _fake_exec(dlg: QPrintPreviewDialog) -> int:
            captured_previews.append(dlg)
            dlg.show()
            app.processEvents()
            return 0

        monkeypatch.setattr(QPrintPreviewDialog, "exec", _fake_exec)

        # Invoke via main window AND verify detached window delegates to same path
        win._on_print_active_ticket()
        assert len(captured_previews) == 1
        preview = captured_previews[0]

        printer = preview.printer()
        assert printer.fullPage() is True
        margins = printer.pageLayout().margins(QPageLayout.Unit.Millimeter)
        assert margins.left() == pytest.approx(1.13, abs=0.01)
        assert margins.top() == pytest.approx(1.13, abs=0.01)
        assert margins.right() == pytest.approx(1.13, abs=0.01)
        assert margins.bottom() == pytest.approx(1.13, abs=0.01)

        zoom_boxes = [cb for cb in preview.findChildren(QComboBox) if cb.isEditable()]
        assert zoom_boxes, "Expected editable zoom percentage QComboBox in QPrintPreviewDialog"
        for cb in zoom_boxes:
            le = cb.lineEdit()
            assert le is not None
            assert le.contentsRect().height() >= le.fontMetrics().height(), (
                f"Clipped vertically: contentsRect={le.contentsRect()} fontH={le.fontMetrics().height()}"
            )
            assert le.contentsRect().width() >= le.fontMetrics().horizontalAdvance("100,0%") + 8, (
                f"Clipped horizontally: contentsRect={le.contentsRect()}"
            )

        handlers = win._build_detached_action_handlers()
        handlers["print_active"](win._get_active_editor())
        assert len(captured_previews) == 2
        det_margins = captured_previews[1].printer().pageLayout().margins(QPageLayout.Unit.Millimeter)
        assert det_margins.left() == pytest.approx(1.13, abs=0.01)
        assert det_margins.top() == pytest.approx(1.13, abs=0.01)
        assert det_margins.right() == pytest.approx(1.13, abs=0.01)
        assert det_margins.bottom() == pytest.approx(1.13, abs=0.01)

        # Render multi-page HTML in FullPageMode with 1.13 mm margins to PDF
        pdf_path = tmp_path / "fullpage_1_13mm.pdf"
        pdf_printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        pdf_printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pdf_printer.setOutputFileName(str(pdf_path))
        pdf_printer.setFullPage(True)
        pdf_printer.setPageMargins(QMarginsF(1.13, 1.13, 1.13, 1.13), QPageLayout.Unit.Millimeter)
        multi_html = "<html><body>" + "".join(f"<p>Line {i}: T-Notes FullPageMode pagination check.</p>" for i in range(120)) + "</body></html>"
        TechPadMainWindow.render_print_html_to_printer(multi_html, pdf_printer)
        raw_pdf = pdf_path.read_bytes()
        assert raw_pdf.startswith(b"%PDF-")
        assert len(raw_pdf) > 1000
    finally:
        win.quit_application()
        app.removeEventFilter(win)
        win.deleteLater()
        app.processEvents()
        manager.close()
