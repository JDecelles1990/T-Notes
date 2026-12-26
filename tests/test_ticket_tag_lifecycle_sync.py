"""Focused tests for shared TaxonomyTagPickerWidget and Start-to-Close tag lifecycle sync."""

from __future__ import annotations

import ast
from pathlib import Path
import re

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QGraphicsBlurEffect

from src.core.guideit_bridge import MACOS_PLATFORM_ID, MACOS_SUBJECT_ID
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.guideit_bridge_service import GuideITBridgeService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.taxonomy_tag_picker import TaxonomyTagPickerWidget
from src.ui.dialogs.archive_taxonomy_dialog import ArchiveTaxonomyDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.main_window import TechPadMainWindow


def _build_workspace(tmp_path: Path):
    db_mgr = DatabaseManager(tmp_path / "tag_lifecycle.db")
    init_database(db_mgr)
    scratch_repo = ScratchpadRepository(db_mgr)
    img_svc = ImageService(ImageRepository(db_mgr))
    sp_svc = ScratchpadService(scratch_repo, img_svc, TemplateRepository(db_mgr))
    sess_svc = SessionService(SessionRepository(db_mgr), sp_svc)
    win = TechPadMainWindow(sp_svc, img_svc, sess_svc)
    return db_mgr, sp_svc, win


def test_shared_taxonomy_tag_picker_widget_api_and_macos_separation(qapp):
    svc = GuideITBridgeService()
    loaded = svc.load_bundled_taxonomy()
    nodes = svc.to_selector_nodes(loaded)
    picker = TaxonomyTagPickerWidget(nodes=nodes, taxonomy_mode="bundled")
    try:
        assert not picker.findChildren(QGraphicsBlurEffect)
        assert picker.sync_status_badge.text() == "Built-in"
        assert len(picker.domain_chip_buttons) == 9

        # set_initial_state preserves saved tags as manual and non-overlapping suggestions as auto
        picker.set_initial_state(
            saved_tag_ids=[MACOS_PLATFORM_ID, MACOS_SUBJECT_ID],
            suggested_tag_ids=[MACOS_SUBJECT_ID, "resolution.profile_cache_rebuild"],
        )
        selected = picker.selected_tag_ids()
        assert MACOS_PLATFORM_ID in selected
        assert MACOS_SUBJECT_ID in selected
        assert "resolution.profile_cache_rebuild" in selected

        assert picker.pill_buttons[MACOS_PLATFORM_ID].property("pillState") == "manual"
        assert picker.pill_buttons[MACOS_SUBJECT_ID].property("pillState") == "manual"
        assert picker.pill_buttons["resolution.profile_cache_rebuild"].property("pillState") == "auto"
        assert picker.pill_buttons[MACOS_PLATFORM_ID].text().startswith("✓ ")
        assert picker.pill_buttons["resolution.profile_cache_rebuild"].text().startswith("✦ ")

        # platform::macos and 07_macOS_Mobile_MDM::macos toggle independently
        picker.pill_buttons[MACOS_PLATFORM_ID].click()
        assert MACOS_PLATFORM_ID not in picker.selected_tag_ids()
        assert MACOS_SUBJECT_ID in picker.selected_tag_ids()

        # Accent-folded Filter tags… matches across domains
        picker.filter_input.setText("trousseau")
        qapp.processEvents()
        assert picker._pill_containers[MACOS_SUBJECT_ID].isHidden() is False
        assert picker._pill_containers["05_Printers_Devices::printers-spooler-scan-to-email"].isHidden() is True

        # clear_selection resets every axis
        picker.clear_selection()
        assert picker.selected_tag_ids() == []
    finally:
        picker.deleteLater()


def test_start_to_close_tag_lifecycle_carry_forward_merge_cancel_and_untagged(qapp, tmp_path):
    db_mgr, sp_svc, win = _build_workspace(tmp_path)
    win.resize(1280, 720)
    win.show()
    qapp.processEvents()
    try:
        ed = win.tab_widget.get_current_editor()
        sid = ed.scratchpad_id
        sp_svc.update_metadata(sid, "INC-SYNC-1", "Contoso", "MacBook sign-in failure")
        ed.setPlainText("Initial MacBook sign-in report.")

        # 1. Save 3 tags in Edit Ticket Metadata (ticket stays active)
        def _select_and_save_meta():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            assert isinstance(modal.tag_picker, TaxonomyTagPickerWidget)
            assert modal.sizeHint().height() <= 680
            modal.tag_picker.clear_selection()
            modal.tag_picker.set_initial_state(
                [MACOS_PLATFORM_ID, MACOS_SUBJECT_ID, "symptom.auth_signin"],
                (),
            )
            modal.btn_save.click()

        QTimer.singleShot(30, _select_and_save_meta)
        win._edit_tab_metadata(win.tab_widget, 0)
        qapp.processEvents()

        assert sp_svc.get_ticket(sid)["status"] == "active"
        saved_after_edit = {r["slug"]: r["source"] for r in sp_svc.get_ticket_taxonomy(sid)}
        assert set(saved_after_edit.keys()) == {MACOS_PLATFORM_ID, MACOS_SUBJECT_ID, "symptom.auth_signin"}
        assert all(src == "manual" for src in saved_after_edit.values())
        assert "Tags:" in win.tab_widget.tabToolTip(0)
        assert "macOS" in win.tab_widget.tabToolTip(0)

        # 2. Re-open Edit Ticket Metadata -> all 3 tags restored as ✓ Selected
        def _verify_reopen_meta():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            for tag_id in (MACOS_PLATFORM_ID, MACOS_SUBJECT_ID, "symptom.auth_signin"):
                btn = modal.tag_picker.pill_buttons[tag_id]
                assert btn.isChecked() is True
                assert btn.property("pillState") == "manual"
            modal.btn_cancel.click()

        QTimer.singleShot(30, _verify_reopen_meta)
        win._edit_tab_metadata(win.tab_widget, 0)
        qapp.processEvents()

        # 3. Append resolution notes -> open Archive Ticket -> Cancel leaves original 3 tags intact
        ed.setPlainText("Initial MacBook sign-in report.\nRebuilt profile and cleared cache.")

        def _verify_merge_and_cancel():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            assert isinstance(modal.tag_picker, TaxonomyTagPickerWidget)
            assert not hasattr(modal, "guideit_btn")
            assert modal.sizeHint().height() <= 680
            for tag_id in (MACOS_PLATFORM_ID, MACOS_SUBJECT_ID, "symptom.auth_signin"):
                btn = modal.tag_picker.pill_buttons[tag_id]
                assert btn.isChecked() is True
                assert btn.property("pillState") == "manual"
            # New resolution clue surfaces as ✨ Auto-suggested without overwriting saved tags
            res_btn = modal.tag_picker.pill_buttons["resolution.profile_cache_rebuild"]
            assert res_btn.isChecked() is True
            assert res_btn.property("pillState") == "auto"
            modal.cancel_btn.click()

        QTimer.singleShot(30, _verify_merge_and_cancel)
        assert win._archive_tab(0, prompt_taxonomy=True) is False
        assert sp_svc.get_ticket(sid)["status"] == "active"
        assert {r["slug"] for r in sp_svc.get_ticket_taxonomy(sid)} == {
            MACOS_PLATFORM_ID,
            MACOS_SUBJECT_ID,
            "symptom.auth_signin",
        }

        # 4. Re-open Archive Ticket -> confirm all 4 tags -> archives cleanly & History Drawer tooltip updates
        def _confirm_archive_with_resolution():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            modal.tag_picker.set_pill_state("resolution.profile_cache_rebuild", True, source="manual")
            modal._on_archive_with_tags()

        QTimer.singleShot(30, _confirm_archive_with_resolution)
        assert win._archive_tab(0, prompt_taxonomy=True) is True
        qapp.processEvents()

        assert sp_svc.get_ticket(sid)["status"] == "archived"
        assert {r["slug"] for r in sp_svc.get_ticket_taxonomy(sid)} == {
            MACOS_PLATFORM_ID,
            MACOS_SUBJECT_ID,
            "symptom.auth_signin",
            "resolution.profile_cache_rebuild",
        }
        drawer_item = next(
            win.history_drawer.list_tickets.item(i)
            for i in range(win.history_drawer.list_tickets.count())
            if win.history_drawer.list_tickets.item(i).data(256) == sid  # Qt.UserRole == 256
        )
        assert "Tags:" in drawer_item.toolTip()
        assert "macOS" in drawer_item.toolTip()

        # 5. Archive Without Tags on a pre-tagged ticket clears all tags
        ed2 = win.tab_widget.get_current_editor()
        sid2 = ed2.scratchpad_id
        sp_svc.persist_ticket_taxonomy(
            sid2,
            [{"slug": MACOS_PLATFORM_ID, "source": "manual", "confidence": 1.0}],
            replace_existing=True,
        )
        assert len(sp_svc.get_ticket_taxonomy(sid2)) == 1

        def _click_untagged():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            modal.archive_untagged_btn.click()

        QTimer.singleShot(30, _click_untagged)
        assert win._archive_tab(win.tab_widget.indexOf(ed2), prompt_taxonomy=True) is True
        qapp.processEvents()
        assert sp_svc.get_ticket(sid2)["status"] == "archived"
        assert sp_svc.get_ticket_taxonomy(sid2) == []
    finally:
        win.quit_application()
        QApplication.instance().removeEventFilter(win)
        win.deleteLater()
        db_mgr.close()


def test_detach_dock_back_tag_sync_and_1280x720_parity(qapp, tmp_path):
    db_mgr, sp_svc, win = _build_workspace(tmp_path)
    win.resize(1280, 720)
    win.show()
    qapp.processEvents()
    try:
        ed = win.tab_widget.get_current_editor()
        sid = ed.scratchpad_id
        sp_svc.update_metadata(sid, "INC-DET-1", "Fabrikam", "MacBook Keychain issue")
        ed.setPlainText("MacBook Keychain prompt.")

        # Tag active ticket in Main via Edit Ticket Metadata
        def _tag_in_main():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            modal.tag_picker.set_initial_state([MACOS_PLATFORM_ID, MACOS_SUBJECT_ID], ())
            modal.btn_save.click()

        QTimer.singleShot(30, _tag_in_main)
        win._edit_tab_metadata(win.tab_widget, 0)
        qapp.processEvents()
        assert "Tags:" in win.tab_widget.tabToolTip(0)

        # Detach into DetachedTicketWindow -> tooltip & both dialogs reflect identical saved tags
        detached = win.detach_active_ticket(sid)
        assert detached is not None
        detached.resize(1280, 720)
        detached.show()
        qapp.processEvents()
        assert "Tags:" in detached.tab_widget.tabToolTip(0)

        def _verify_detached_edit():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            assert isinstance(modal.tag_picker, TaxonomyTagPickerWidget)
            assert modal.sizeHint().height() <= 680
            assert set(modal.tag_picker.selected_tag_ids()) == {MACOS_PLATFORM_ID, MACOS_SUBJECT_ID}
            assert modal.tag_picker.pill_buttons[MACOS_PLATFORM_ID].property("pillState") == "manual"
            modal.btn_cancel.click()

        QTimer.singleShot(30, _verify_detached_edit)
        detached._edit_tab_metadata(detached.tab_widget, 0)
        qapp.processEvents()

        def _verify_detached_archive_cancel():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            assert isinstance(modal.tag_picker, TaxonomyTagPickerWidget)
            assert not hasattr(modal, "guideit_btn")
            assert modal.sizeHint().height() <= 680
            assert modal.tag_picker.pill_buttons[MACOS_PLATFORM_ID].isChecked() is True
            assert modal.tag_picker.pill_buttons[MACOS_SUBJECT_ID].isChecked() is True
            assert modal.tag_picker.pill_buttons[MACOS_PLATFORM_ID].property("pillState") == "manual"
            modal.cancel_btn.click()

        QTimer.singleShot(30, _verify_detached_archive_cancel)
        assert detached.archive_active_ticket(prompt_taxonomy=True) is False
        assert sp_svc.get_ticket(sid)["status"] == "active"

        # Dock back into Main -> saved tags & tooltip remain synced
        assert win.dock_ticket_back(sid) is True
        qapp.processEvents()
        _, tw_back, idx_back = win._find_editor_by_id(sid)
        assert tw_back is not None and idx_back >= 0
        assert "Tags:" in tw_back.tabToolTip(idx_back)
        assert {r["slug"] for r in sp_svc.get_ticket_taxonomy(sid)} == {MACOS_PLATFORM_ID, MACOS_SUBJECT_ID}

        def _verify_main_after_dock():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            assert set(modal.tag_picker.selected_tag_ids()) == {MACOS_PLATFORM_ID, MACOS_SUBJECT_ID}
            modal.btn_cancel.click()

        QTimer.singleShot(30, _verify_main_after_dock)
        win._edit_tab_metadata(tw_back, idx_back)
        qapp.processEvents()
    finally:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        QApplication.instance().removeEventFilter(win)
        win.deleteLater()
        db_mgr.close()


def test_ast_zero_sqlite_zero_raw_sql_and_zero_blur_effect():
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "core" / "guideit_bridge.py",
        repo_root / "src" / "ui" / "components" / "taxonomy_tag_picker.py",
        repo_root / "src" / "ui" / "components" / "taxonomy_pill_selector.py",
        repo_root / "src" / "ui" / "dialogs" / "edit_ticket_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "archive_taxonomy_dialog.py",
        repo_root / "src" / "ui" / "components" / "tab_widget.py",
        repo_root / "src" / "ui" / "components" / "history_drawer.py",
        repo_root / "src" / "ui" / "main_window.py",
        repo_root / "src" / "ui" / "detached_window.py",
    ]
    raw_sql_re = re.compile(
        r"(?<!-)\b(?:SELECT\s+(?:\*|[\w.,`\"' ]+\s+FROM\s+\w+)|INSERT\s+INTO\s+\w+|DELETE\s+FROM\s+\w+|CREATE\s+TABLE\s+|ALTER\s+TABLE\s+)\b",
        re.IGNORECASE,
    )

    for path in targets:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        doc_ids: set[int] = set()
        for parent in ast.walk(tree):
            if isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    parent.body
                    and isinstance(parent.body[0], ast.Expr)
                    and isinstance(parent.body[0].value, ast.Constant)
                    and isinstance(parent.body[0].value.value, str)
                ):
                    doc_ids.add(id(parent.body[0].value))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.Name) and path.name in ("taxonomy_tag_picker.py", "taxonomy_pill_selector.py"):
                assert node.id != "QGraphicsBlurEffect", f"Forbidden QGraphicsBlurEffect in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
                assert not raw_sql_re.search(node.value), f"Raw SQL detected in {path}: {node.value[:80]!r}"
