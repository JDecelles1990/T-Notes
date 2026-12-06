"""Tests for Pass 1 enhancements: active-only 2-pane exports, compact bottom-left icons, and Find/Replace focus."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.active_export_service import ActiveExportService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.main_window import TechPadMainWindow


def _build_services(tmp_path: Path):
    manager = DatabaseManager(tmp_path / "pass1_test.db")
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    export_service = ActiveExportService(scratch_service, img_service)
    return manager, scratch_repo, img_repo, scratch_service, img_service, session_service, export_service


def test_active_export_two_pane_folders_and_excludes_archived(tmp_path: Path):
    manager, scratch_repo, _, scratch_service, img_service, _, export_service = _build_services(tmp_path)
    try:
        id_prim = scratch_repo.create("INC-101/A", "Client:One", "Primary Note *1")
        id_split = scratch_repo.create("INC-102", "Client Two", "Split Reference")
        id_arch = scratch_repo.create("INC-999", "Archived Co", "Old History Note")
        scratch_repo.update_content(id_prim, "<p>Primary body line</p>")
        scratch_repo.update_content(id_split, "<p>Split body line</p>")
        scratch_repo.update_content(id_arch, "<p>Should never export</p>")
        scratch_service.archive_ticket(id_arch)

        # Attach an embedded JPEG image to the primary ticket
        qimg = QImage(8, 8, QImage.Format_RGB32)
        qimg.fill(0x115599)
        img_name, _, jpeg_bytes, _ = img_service.create_embedded_image(qimg)
        img_service.repo.save_image(id_prim, img_name, jpeg_bytes)

        dest = tmp_path / "export_2_panes"
        summary = export_service.export_two_pane_folders(
            dest,
            primary_ids=[id_prim, id_arch],
            split_ids=[id_split],
        )

        active_dir = dest / "1_Active_Pane"
        split_dir = dest / "2_Split_Pane"
        assert active_dir.is_dir()
        assert split_dir.is_dir()

        active_md_files = list(active_dir.glob("*.md"))
        split_md_files = list(split_dir.glob("*.md"))
        assert len(active_md_files) == 1
        assert len(split_md_files) == 1
        assert summary.exported_count == 2
        assert summary.primary_count == 1
        assert summary.split_count == 1
        assert summary.skipped_non_active == 1
        assert "INC-999" not in active_md_files[0].name
        assert (active_dir / "images" / img_name).is_file()
        assert "Primary body line" in active_md_files[0].read_text(encoding="utf-8")
        assert "Split body line" in split_md_files[0].read_text(encoding="utf-8")

        # Empty split view cleanly creates empty 2_Split_Pane folder
        dest_no_split = tmp_path / "export_no_split"
        empty_summary = export_service.export_two_pane_folders(dest_no_split, [id_prim], [])
        assert (dest_no_split / "2_Split_Pane").is_dir()
        assert list((dest_no_split / "2_Split_Pane").iterdir()) == []
        assert empty_summary.split_count == 0
    finally:
        manager.close()


def test_active_export_all_flat_deduplicates_and_excludes_archived(tmp_path: Path):
    manager, scratch_repo, _, scratch_service, _, _, export_service = _build_services(tmp_path)
    try:
        id1 = scratch_repo.create("INC-201", "Alpha", "Ticket One")
        id2 = scratch_repo.create("INC-202", "Beta", "Ticket Two")
        id_arch = scratch_repo.create("INC-203", "Gamma", "Archived Ticket")
        scratch_repo.update_content(id1, "<p>Alpha content</p>")
        scratch_repo.update_content(id2, "<p>Beta content</p>")
        scratch_repo.update_content(id_arch, "<p>Archived content</p>")
        scratch_service.archive_ticket(id_arch)

        dest = tmp_path / "export_all_flat"
        summary = export_service.export_all_active_flat(
            dest,
            primary_ids=[id1, id_arch],
            split_ids=[id1, id2],
        )

        md_files = list(dest.glob("*.md"))
        assert len(md_files) == 2
        assert summary.exported_count == 2
        assert summary.skipped_non_active == 1
        names = " ".join(p.name for p in md_files)
        assert "INC-201" in names and "INC-202" in names and "INC-203" not in names
    finally:
        manager.close()


def test_bottom_left_emoji_buttons_and_440px_hud_non_overlapping(qapp, tmp_path: Path):
    manager, _, _, scratch_service, img_service, session_service, _ = _build_services(tmp_path)
    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    try:
        win.show()
        qapp.processEvents()

        assert win.btn_status_hud.text() == "📌"
        assert "Alt+T" in win.btn_status_hud.toolTip()
        assert win.btn_m365.text() == "🪟"
        assert "Alt+F8" in win.btn_m365.toolTip()
        assert win.btn_toggle_split.text() == "◫"
        assert "Alt+Z" in win.btn_toggle_split.toolTip()
        assert win.btn_toggle_drawer.text() == "🕰️"
        assert "Ctrl+Shift+F" in win.btn_toggle_drawer.toolTip()

        # Verify History button keeps its navigation target to HistorySearchPage
        win.btn_toggle_drawer.click()
        qapp.processEvents()
        assert win.is_history_search_page is True
        win.close_history_search_page()
        qapp.processEvents()
        assert win.is_history_search_page is False

        # Verify Split View toggle flips symbol to ▭ and M365 flips to 📝
        win.create_new_tab()
        win.open_split_view()
        qapp.processEvents()
        assert win.btn_toggle_split.text() == "▭"

        win.show_m365_workspace()
        qapp.processEvents()
        assert win.btn_m365.text() == "📝"
        win.show_notes_workspace()
        qapp.processEvents()
        assert win.btn_m365.text() == "🪟"

        # Mini-HUD 440px width: verify zero horizontal overlap among left-side controls
        win.toggle_mini_hud_mode()
        win.resize(440, 680)
        qapp.processEvents()
        left_buttons = [win.btn_status_hud, win.btn_m365, win.btn_toggle_split, win.btn_toggle_drawer]
        for idx in range(len(left_buttons) - 1):
            curr_geo = left_buttons[idx].geometry()
            next_geo = left_buttons[idx + 1].geometry()
            assert curr_geo.right() <= next_geo.left(), (
                f"Overlap between {left_buttons[idx].text()} ({curr_geo}) and {left_buttons[idx + 1].text()} ({next_geo})"
            )
    finally:
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


def test_find_and_replace_keeps_focus_highlights_and_navigates(qapp, tmp_path: Path):
    manager, _, _, scratch_service, img_service, session_service, _ = _build_services(tmp_path)
    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    try:
        win.show()
        win.activateWindow()
        qapp.processEvents()

        editor = win._get_active_editor()
        editor.setPlainText("First mailbox error happened.\nSecond mailbox error recovered.")
        editor.setFocus()
        qapp.processEvents()

        # Open Find (Ctrl+F)
        win._on_find_requested()
        qapp.processEvents()
        bar = editor.find_replace_bar
        assert bar.isVisible()
        assert QApplication.focusWidget() is bar.txt_find

        # Type character-by-character: focus MUST stay in txt_find and NOT jump back to editor
        for ch in "mailbox":
            QTest.keyClick(bar.txt_find, ch)
            qapp.processEvents()
            assert QApplication.focusWidget() is bar.txt_find, f"Focus stolen after typing '{ch}'"

        assert bar.txt_find.text() == "mailbox"
        assert bar.lbl_matches.text() == "1 of 2"
        assert len(editor.extraSelections()) == 2

        # Arrow navigation (▼ / ▲) keeps highlights accurate
        bar.btn_next.click()
        qapp.processEvents()
        assert bar.lbl_matches.text() == "2 of 2"
        bar.btn_prev.click()
        qapp.processEvents()
        assert bar.lbl_matches.text() == "1 of 2"

        # Open Replace mode (Ctrl+H) while bar is open: focuses txt_replace & preserves txt_find
        win._on_replace_requested()
        qapp.processEvents()
        assert bar.replace_container.isVisible()
        assert bar.txt_find.text() == "mailbox"
        assert QApplication.focusWidget() is bar.txt_replace

        for ch in "inbox":
            QTest.keyClick(bar.txt_replace, ch)
            qapp.processEvents()
            assert QApplication.focusWidget() is bar.txt_replace

        bar.replace_all()
        qapp.processEvents()
        assert "inbox" in editor.toPlainText()
        assert "mailbox" not in editor.toPlainText()
        assert bar.lbl_matches.text() == "0 of 0"
        assert editor.extraSelections() == []
    finally:
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()
