"""Comprehensive tests for expanded GuideIT taxonomy, bridge service, 1280x720 dialog & Main/Detached 1:1 parity."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from src.core.guideit_bridge import (
    DOMAIN_CHIP_LABELS,
    GUIDEIT_EXE_SETTING_KEY,
    GUIDEIT_TAXONOMY_SETTING_KEY,
    MACOS_PLATFORM_ID,
    MACOS_SUBJECT_ID,
    build_guideit_launch_command,
    expand_filter_slugs_for_history,
    filter_tags_by_query,
    merge_taxonomy_with_guideit,
    parse_guideit_taxonomy_export,
    resolve_guideit_launch_hint,
    suggest_domain_tags,
    suggest_platform_tags,
)
from src.database.connection import DatabaseManager
from src.database.history_fts import get_ticket_taxonomy, list_taxonomy_nodes, persist_taxonomy_assignments
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.guideit_bridge_service import (
    CREATE_NEW_PROCESS_GROUP,
    CREATE_NO_WINDOW,
    GuideITBridgeService,
)
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.dialogs.archive_taxonomy_dialog import ArchiveTaxonomyDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# 1. Seed Structure & Collision-Free IDs
# ---------------------------------------------------------------------------


def test_taxonomy_seed_has_5_platforms_9_domains_28_subjects_and_no_macos_collision():
    svc = GuideITBridgeService()
    loaded = svc.load_bundled_taxonomy()

    assert loaded.mode == "bundled"
    assert len(loaded.platform_tags) == 5
    plat_ids = [p.id for p in loaded.platform_tags]
    assert plat_ids == [
        "platform::windows",
        "platform::macos",
        "platform::linux",
        "platform::mobile",
        "platform::cloud-m365",
    ]

    domain_ids = sorted({t.domain_id for t in loaded.domain_tags})
    assert domain_ids == sorted(DOMAIN_CHIP_LABELS.keys())
    assert len(domain_ids) == 9
    assert len(loaded.domain_tags) == 28

    # Domain 07 has general macOS tag first + 3 Intune/macOS sub-subjects
    dom07 = [t for t in loaded.domain_tags if t.domain_id == "07_macOS_Mobile_MDM"]
    assert len(dom07) == 4
    assert dom07[0].id == MACOS_SUBJECT_ID
    assert dom07[0].is_general_tag is True
    assert dom07[0].label == "macOS"

    # Zero VolP typos anywhere in loaded domains/subjects
    for tag in loaded.domain_tags:
        assert "VolP" not in tag.domain_label
        assert "VolP" not in tag.label
        assert "VolP" not in tag.pill_label

    # Existing symptom (7) and resolution (8) preserved intact
    assert len(loaded.symptom_tags) == 7
    assert len(loaded.resolution_tags) == 8

    # platform::macos and 07_macOS_Mobile_MDM::macos are strictly distinct IDs
    assert MACOS_PLATFORM_ID != MACOS_SUBJECT_ID


def test_macos_platform_and_domain_pills_toggle_independently(qapp):
    svc = GuideITBridgeService()
    loaded = svc.load_bundled_taxonomy()
    nodes = svc.to_selector_nodes(loaded)
    dlg = ArchiveTaxonomyDialog(
        ticket_number="INC-MAC-1",
        client_name="Contoso",
        title="General ticket",
        nodes=nodes,
        suggestions={},
    )
    try:
        plat_btn = dlg.pill_selector.pill_buttons[MACOS_PLATFORM_ID]
        dom_btn = dlg.pill_selector.pill_buttons[MACOS_SUBJECT_ID]
        assert plat_btn is not dom_btn
        assert plat_btn.isChecked() is False
        assert dom_btn.isChecked() is False

        plat_btn.click()
        assert plat_btn.isChecked() is True
        assert dom_btn.isChecked() is False

        dom_btn.click()
        assert plat_btn.isChecked() is True
        assert dom_btn.isChecked() is True

        plat_btn.click()
        assert plat_btn.isChecked() is False
        assert dom_btn.isChecked() is True
    finally:
        dlg.close()
        dlg.deleteLater()


# ---------------------------------------------------------------------------
# 2. Auto-Suggestion & Accent-Folded Filtering
# ---------------------------------------------------------------------------


def test_autosuggest_and_accent_folded_filter(qapp):
    svc = GuideITBridgeService()
    loaded = svc.load_bundled_taxonomy()

    plat_mac_teams = suggest_platform_tags("MacBook Keychain / Teams sign-in", loaded.platform_tags)
    assert MACOS_PLATFORM_ID in plat_mac_teams
    assert "platform::cloud-m365" in plat_mac_teams

    dom_mac_teams = suggest_domain_tags("MacBook Keychain / Teams sign-in", loaded.domain_tags)
    assert MACOS_SUBJECT_ID in dom_mac_teams

    plat_mobile_fr = suggest_platform_tags("Portail d'entreprise sur iPhone", loaded.platform_tags)
    assert plat_mobile_fr == ["platform::mobile"]

    # Accent-folded EN/FR filtering across Platform + Domain/Subject + Symptom + Resolution
    nodes = svc.to_selector_nodes(loaded)
    assert any(n["slug"] == MACOS_SUBJECT_ID for n in filter_tags_by_query(nodes, "trousseau"))
    assert any(n["slug"] == "01_Identity_AD_Entra::lockout-mfa-account-recovery" for n in filter_tags_by_query(nodes, "verrouille"))
    assert any(n["slug"] == "04_Network_VPN_VoIP::dns-dhcp-wifi-voip" for n in filter_tags_by_query(nodes, "voip"))

    dlg = ArchiveTaxonomyDialog(
        ticket_number="INC-MAC-2",
        client_name="Contoso",
        title="MacBook Keychain / Teams sign-in",
        body_text="",
        guideit_bridge_service=svc,
    )
    try:
        # Auto-suggested macOS platform & domain pills
        assert dlg.pill_selector.pill_buttons[MACOS_PLATFORM_ID].isChecked() is True
        assert dlg.pill_selector.pill_buttons["platform::cloud-m365"].isChecked() is True
        assert dlg.pill_selector.pill_buttons[MACOS_SUBJECT_ID].isChecked() is True

        # Live filter shows matching Domain pills across all domains
        dlg.pill_selector.filter_input.setText("trousseau")
        qapp.processEvents()
        assert dlg.pill_selector._pill_containers[MACOS_SUBJECT_ID].isHidden() is False
        assert dlg.pill_selector._pill_containers["05_Printers_Devices::printers-spooler-scan-to-email"].isHidden() is True

        # Clear All resets all groups
        dlg.pill_selector.clear_all_btn.click()
        qapp.processEvents()
        assert dlg.pill_selector.selected_slugs() == []
    finally:
        dlg.close()
        dlg.deleteLater()


# ---------------------------------------------------------------------------
# 3. Live GuideIT Sync & Bundled Fallback
# ---------------------------------------------------------------------------


def test_live_guideit_sync_and_bundled_fallback(tmp_path):
    synthetic_export = tmp_path / "taxonomy_export.json"
    payload = {
        "schema": "guideit.taxonomy.v1",
        "generated_at": "2026-12-24T19:20:00Z",
        "domains": [
            {
                "id": "04_Network_VPN_VolP",
                "code": "04",
                "label": "Network, VPN & VolP",
                "playbook_count": 5,
                "subjects": [
                    {
                        "id": "04_Network_VPN_VoIP::custom-sdwan-branch",
                        "label": "Custom SD-WAN Branch",
                        "pill_label": "SD-WAN Branch",
                        "playbook_count": 2,
                        "is_general_tag": False,
                        "keywords": ["sdwan", "meraki mx"],
                    }
                ],
            }
        ],
    }
    synthetic_export.write_text(json.dumps(payload), encoding="utf-8")

    svc = GuideITBridgeService(
        auto_detect_taxonomy_candidates=[synthetic_export],
    )
    loaded = svc.load_taxonomy()
    assert loaded.mode == "live_guideit"
    assert len(loaded.platform_tags) == 5
    dom_ids = {t.id for t in loaded.domain_tags}
    assert "04_Network_VPN_VoIP::custom-sdwan-branch" in dom_ids
    assert MACOS_SUBJECT_ID in dom_ids
    custom_tag = next(t for t in loaded.domain_tags if t.id == "04_Network_VPN_VoIP::custom-sdwan-branch")
    assert custom_tag.domain_label == "Network, VPN & VoIP"

    # Malformed / wrong schema / missing file -> clean "bundled" fallback
    assert parse_guideit_taxonomy_export("{bad json") is None
    assert parse_guideit_taxonomy_export({"schema": "other.v0", "domains": []}) is None

    missing_svc = GuideITBridgeService(auto_detect_taxonomy_candidates=[tmp_path / "missing.json"])
    fallback = missing_svc.load_taxonomy()
    assert fallback.mode == "bundled"
    assert len(fallback.domain_tags) == 28
    assert len(fallback.platform_tags) == 5


# ---------------------------------------------------------------------------
# 4. Legacy Aliases & History Search/Drawer Compatibility
# ---------------------------------------------------------------------------


def test_legacy_aliases_and_macos_cross_filter_in_history(qapp, tmp_path):
    db_mgr = DatabaseManager(tmp_path / "legacy_history.db")
    init_database(db_mgr)
    conn = db_mgr.get_connection()
    sp_svc = ScratchpadService(
        ScratchpadRepository(db_mgr),
        ImageService(ImageRepository(db_mgr)),
        TemplateRepository(db_mgr),
    )

    try:
        t_exch = sp_svc.create_ticket("INC-7001", "Contoso", "Legacy Exchange ticket", "<p>Old OST issue</p>")
        sp_svc.archive_ticket(t_exch["id"])
        persist_taxonomy_assignments(conn, t_exch["id"], [{"slug": "domain.m365.exchange", "source": "legacy"}])

        t_win = sp_svc.create_ticket("INC-7002", "Contoso", "Legacy Windows ticket", "<p>Old BSOD</p>")
        sp_svc.archive_ticket(t_win["id"])
        persist_taxonomy_assignments(conn, t_win["id"], [{"slug": "domain.endpoint.windows_os", "source": "legacy"}])

        t_mac_plat = sp_svc.create_ticket("INC-7003", "Fabrikam", "MacBook Wi-Fi", "<p>Wireless profile</p>")
        sp_svc.archive_ticket(t_mac_plat["id"])
        persist_taxonomy_assignments(conn, t_mac_plat["id"], [{"slug": MACOS_PLATFORM_ID, "source": "manual"}])

        t_mac_dom = sp_svc.create_ticket("INC-7004", "Fabrikam", "Finder SMB mount", "<p>Keychain prompt</p>")
        sp_svc.archive_ticket(t_mac_dom["id"])
        persist_taxonomy_assignments(conn, t_mac_dom["id"], [{"slug": MACOS_SUBJECT_ID, "source": "manual"}])

        # Verify expansion helper matches macOS across both axes
        assert set(expand_filter_slugs_for_history(MACOS_PLATFORM_ID)) == {MACOS_PLATFORM_ID, MACOS_SUBJECT_ID}
        assert "02_M365_Email_Collab::outlook-exchange-mail-flow" in expand_filter_slugs_for_history("M365 › Exchange")

        page = HistorySearchPage(get_conn=lambda: conn)
        page.scratchpad_service = sp_svc
        page.refresh_and_focus()
        try:
            # Canonical Exchange subject matches legacy domain.m365.exchange ticket
            page.domain_combo.setCurrentIndex(
                page.domain_combo.findData("02_M365_Email_Collab::outlook-exchange-mail-flow")
            )
            page._run_fresh_search()
            assert page.results_list.count() == 1
            assert page.results_list.item(0).data(Qt.ItemDataRole.UserRole + 1).ticket_number == "INC-7001"

            # Canonical Windows subject matches legacy domain.endpoint.windows_os ticket
            page.domain_combo.setCurrentIndex(
                page.domain_combo.findData("03_Windows_Endpoints::bitlocker-bsod-performance")
            )
            page._run_fresh_search()
            assert page.results_list.count() == 1
            assert page.results_list.item(0).data(Qt.ItemDataRole.UserRole + 1).ticket_number == "INC-7002"

            # Filtering by platform::macos matches BOTH platform::macos and 07_macOS_Mobile_MDM::macos
            page.domain_combo.setCurrentIndex(0)
            page.platform_combo.setCurrentIndex(page.platform_combo.findData(MACOS_PLATFORM_ID))
            page._run_fresh_search()
            found_nums = {
                page.results_list.item(i).data(Qt.ItemDataRole.UserRole + 1).ticket_number
                for i in range(page.results_list.count())
            }
            assert found_nums == {"INC-7003", "INC-7004"}
        finally:
            page.close()
            page.deleteLater()

        # ScratchpadService / HistoryDrawer tag filtering supports legacy + macOS too
        mac_drawer = sp_svc.get_archived_tickets(taxonomy_slug=MACOS_PLATFORM_ID)
        assert {t["ticket_number"] for t in mac_drawer} == {"INC-7003", "INC-7004"}
        exch_drawer = sp_svc.search_tickets("", status="archived", taxonomy_slug="02_M365_Email_Collab::outlook-exchange-mail-flow")
        assert {t["ticket_number"] for t in exch_drawer} == {"INC-7001"}
    finally:
        db_mgr.close()


# ---------------------------------------------------------------------------
# 5. Detached Launch Guard & Platform-to-Domain Fallback
# ---------------------------------------------------------------------------


def test_detached_launch_guard_and_platform_fallback(tmp_path):
    fake_exe = tmp_path / "GuideIT_Master.exe"
    fake_exe.write_bytes(b"MZ")

    # Domain wins when present
    assert resolve_guideit_launch_hint(
        ["05_Printers_Devices::printers-spooler-scan-to-email"],
        [MACOS_PLATFORM_ID],
        "spooler",
    ) == ("05_Printers_Devices", "spooler")

    # Platform fallback mappings
    assert resolve_guideit_launch_hint([], ["platform::macos"], "") == ("07_macOS_Mobile_MDM", None)
    assert resolve_guideit_launch_hint([], ["platform::windows"], "") == ("03_Windows_Endpoints", None)
    assert resolve_guideit_launch_hint([], ["platform::cloud-m365"], "") == ("02_M365_Email_Collab", None)
    assert resolve_guideit_launch_hint([], ["platform::linux"], "") == ("08_Servers_Cloud_Infra", "Linux")
    assert resolve_guideit_launch_hint([], ["platform::mobile"], "") == ("07_macOS_Mobile_MDM", None)

    cmd = build_guideit_launch_command(str(fake_exe), domain="07_macOS_Mobile_MDM", search="x\n\r" + "a" * 200)
    assert cmd is not None
    assert cmd[0] == str(fake_exe)
    assert cmd[1:3] == ["--domain", "07_macOS_Mobile_MDM"]
    assert cmd[3] == "--search"
    assert "\n" not in cmd[4] and "\r" not in cmd[4]
    assert len(cmd[4]) <= 160

    svc = GuideITBridgeService(auto_detect_exe_candidates=[fake_exe])
    with patch("src.services.guideit_bridge_service.subprocess.Popen") as mock_popen:
        ok, msg = svc.open_in_guideit(domain_id="07_macOS_Mobile_MDM", search_query="Keychain")
        assert ok is True
        assert mock_popen.call_count == 1
        args, kwargs = mock_popen.call_args
        assert args[0] == [str(fake_exe), "--domain", "07_macOS_Mobile_MDM", "--search", "Keychain"]
        assert kwargs.get("shell", False) is False
        assert kwargs["creationflags"] == (CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP)


# ---------------------------------------------------------------------------
# 6. Native Qt 1280x720 Fit & Main/Detached 1:1 Parity
# ---------------------------------------------------------------------------


def test_dialog_1280x720_fit_settings_and_detached_window_parity(qapp, tmp_path):
    db_mgr = DatabaseManager(tmp_path / "parity.db")
    init_database(db_mgr)
    conn = db_mgr.get_connection()
    scratch_repo = ScratchpadRepository(db_mgr)
    img_svc = ImageService(ImageRepository(db_mgr))
    sp_svc = ScratchpadService(scratch_repo, img_svc, TemplateRepository(db_mgr))
    sess_svc = SessionService(SessionRepository(db_mgr), sp_svc)

    fake_exe = tmp_path / "GuideIT_Master.exe"
    fake_exe.write_bytes(b"MZ")
    synth_tax = tmp_path / "taxonomy_export.json"
    synth_tax.write_text(
        json.dumps(
            {
                "schema": "guideit.taxonomy.v1",
                "domains": [
                    {
                        "id": "07_macOS_Mobile_MDM",
                        "code": "07",
                        "label": "macOS, Mobile & MDM",
                        "subjects": [
                            {
                                "id": "07_macOS_Mobile_MDM::macos",
                                "label": "macOS",
                                "pill_label": "macOS",
                                "is_general_tag": True,
                                "keywords": ["macos", "macbook", "keychain", "trousseau"],
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    win = TechPadMainWindow(sp_svc, img_svc, sess_svc)
    win.guideit_bridge_service = GuideITBridgeService(
        settings_service=win.settings_service,
        auto_detect_exe_candidates=[fake_exe],
        auto_detect_taxonomy_candidates=[synth_tax],
    )
    win.history_search_page.guideit_bridge_service = win.guideit_bridge_service
    win.resize(1280, 720)
    win.show()
    qapp.processEvents()

    try:
        # 1. Settings GuideIT Master Bridge controls
        sdlg = SettingsDialog(
            win.settings_service.get_all_settings(),
            parent=win,
            guideit_bridge_service=win.guideit_bridge_service,
        )
        try:
            sdlg.btn_guideit_autodetect.click()
            assert sdlg.txt_guideit_exe.text() == str(fake_exe)
            assert sdlg.txt_guideit_taxonomy.text() == str(synth_tax)
            assert sdlg.lbl_guideit_status.text() == "Live GuideIT Sync"
            new_s = sdlg.get_settings()
            assert new_s[GUIDEIT_EXE_SETTING_KEY] == str(fake_exe)
            assert new_s[GUIDEIT_TAXONOMY_SETTING_KEY] == str(synth_tax)
        finally:
            sdlg.close()
            sdlg.deleteLater()

        # 2. Toolbar 📖 button & Command Palette entry present in Main
        assert hasattr(win.toolbar, "btn_guideit")
        palette_labels = [e.label for e in win._build_command_palette_entries()]
        assert "📖 Open in GuideIT" in palette_labels

        # 3. Create 2 tickets, detach second into DetachedTicketWindow
        ed_main = win.tab_widget.get_current_editor()
        ed_main.setPlainText("Main window ticket.")
        win.create_new_tab()
        qapp.processEvents()
        ed_det = win.tab_widget.get_current_editor()
        det_id = ed_det.scratchpad_id
        sp_svc.update_metadata(det_id, "INC-MAC-99", "Contoso", "MacBook Keychain / Teams sign-in")
        ed_det.setPlainText("MacBook Keychain prompt during Teams sign-in.")
        detached = win.detach_active_ticket(det_id)
        assert detached is not None
        detached.resize(1280, 720)
        detached.show()
        qapp.processEvents()

        # Toolbar 📖 button parity in DetachedTicketWindow
        assert hasattr(detached.toolbar, "btn_guideit")
        assert detached.history_search_page is not None
        assert hasattr(detached.history_search_page, "platform_combo")

        # 4. Main EditTicketDialog embeds Categorize & Tag + 📖 GuideIT and fits 1280x720
        ed_main_id = ed_main.scratchpad_id
        launched_hints: list[tuple[str | None, str | None]] = []

        def _fake_guideit_launch(dom_id: str | None, q: str | None):
            launched_hints.append((dom_id, q))
            return True, "Opened in GuideIT Master"

        with patch.object(
            win.guideit_bridge_service,
            "open_in_guideit",
            side_effect=lambda *, domain_id=None, search_query=None, exe_path=None: _fake_guideit_launch(domain_id, search_query),
        ):
            def _inspect_and_save_main_edit():
                modal = QApplication.activeModalWidget()
                assert isinstance(modal, EditTicketDialog)
                assert modal.sizeHint().height() <= 680, f"EditTicketDialog too tall: {modal.sizeHint().height()}px"
                assert modal.sizeHint().width() <= 1240, f"EditTicketDialog too wide: {modal.sizeHint().width()}px"
                assert len(modal.pill_selector.domain_chip_buttons) == 9
                assert modal.pill_selector.sync_status_badge.text() == "GuideIT Sync"
                assert modal.btn_guideit.text() == "📖 GuideIT"
                assert modal.btn_suggest_tags.isVisible()
                # Tag platform::macos + 07_macOS_Mobile_MDM::macos manually while editing
                modal.pill_selector.set_pill_state(MACOS_PLATFORM_ID, True, source="manual")
                modal.pill_selector.set_pill_state(MACOS_SUBJECT_ID, True, source="manual")
                modal.btn_guideit.click()
                modal.btn_save.click()

            QTimer.singleShot(30, _inspect_and_save_main_edit)
            win._edit_tab_metadata(win.tab_widget, win.tab_widget.indexOf(ed_main))
            qapp.processEvents()

        assert len(launched_hints) == 1
        assert launched_hints[0][0] == "07_macOS_Mobile_MDM"
        main_saved_tax = {r["slug"]: r["source"] for r in get_ticket_taxonomy(conn, ed_main_id)}
        assert main_saved_tax[MACOS_PLATFORM_ID] == "manual"
        assert main_saved_tax[MACOS_SUBJECT_ID] == "manual"

        # 4b. Main ArchiveTaxonomyDialog has NO 📖 GuideIT button and is pre-filled from EditTicketDialog
        def _inspect_and_cancel_main_archive():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            assert not hasattr(modal, "guideit_btn")
            assert modal.sizeHint().height() <= 680, f"Dialog too tall: {modal.sizeHint().height()}px"
            assert len(modal.pill_selector.domain_chip_buttons) == 9
            assert modal.pill_selector.sync_status_badge.text() == "GuideIT Sync"
            assert modal.pill_selector.pill_buttons[MACOS_PLATFORM_ID].isChecked() is True
            assert modal.pill_selector.pill_buttons[MACOS_SUBJECT_ID].isChecked() is True
            assert modal.pill_selector.pill_buttons[MACOS_PLATFORM_ID].property("pillState") == "manual"
            assert modal.archive_btn.isVisible()
            assert modal.archive_untagged_btn.isVisible()
            assert modal.cancel_btn.isVisible()
            modal.cancel_btn.click()

        QTimer.singleShot(30, _inspect_and_cancel_main_archive)
        assert win._archive_tab(win.tab_widget.indexOf(ed_main), prompt_taxonomy=True) is False

        # 5. DetachedTicketWindow EditTicketDialog 1:1 parity + GuideIT + pre-filled Archive flow
        detached_hints: list[tuple[str | None, str | None]] = []

        with patch.object(
            win.guideit_bridge_service,
            "open_in_guideit",
            side_effect=lambda *, domain_id=None, search_query=None, exe_path=None: (
                detached_hints.append((domain_id, search_query)) or (True, "Opened in GuideIT Master")
            ),
        ):
            def _inspect_and_save_detached_edit():
                modal = QApplication.activeModalWidget()
                assert isinstance(modal, EditTicketDialog)
                assert modal.parent() is detached
                assert modal.sizeHint().height() <= 680, f"Detached EditTicketDialog too tall: {modal.sizeHint().height()}px"
                assert modal.sizeHint().width() <= 1240, f"Detached EditTicketDialog too wide: {modal.sizeHint().width()}px"
                assert len(modal.pill_selector.domain_chip_buttons) == 9
                assert modal.btn_guideit.text() == "📖 GuideIT"
                assert modal.pill_selector.pill_buttons[MACOS_PLATFORM_ID].isChecked() is True
                assert modal.pill_selector.pill_buttons[MACOS_SUBJECT_ID].isChecked() is True
                modal.btn_guideit.click()
                # Explicitly select macOS tags as manual on save
                modal.pill_selector.set_pill_state(MACOS_PLATFORM_ID, True, source="manual")
                modal.pill_selector.set_pill_state(MACOS_SUBJECT_ID, True, source="manual")
                modal.btn_save.click()

            QTimer.singleShot(30, _inspect_and_save_detached_edit)
            detached._edit_tab_metadata(detached.tab_widget, 0)
            qapp.processEvents()

        assert detached_hints and detached_hints[0][0] == "07_macOS_Mobile_MDM"

        def _inspect_and_archive_detached():
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, ArchiveTaxonomyDialog)
            assert modal.parent() is detached
            assert not hasattr(modal, "guideit_btn")
            assert modal.sizeHint().height() <= 680, f"Detached dialog too tall: {modal.sizeHint().height()}px"
            assert len(modal.pill_selector.domain_chip_buttons) == 9
            assert modal.pill_selector.pill_buttons[MACOS_PLATFORM_ID].isChecked() is True
            assert modal.pill_selector.pill_buttons[MACOS_SUBJECT_ID].isChecked() is True
            assert modal.pill_selector.pill_buttons[MACOS_PLATFORM_ID].property("pillState") == "manual"
            # Add Resolution tag on archive close
            modal.pill_selector.set_pill_state("resolution.profile_cache_rebuild", True, source="manual")
            modal._on_archive_with_tags()

        QTimer.singleShot(30, _inspect_and_archive_detached)
        assert detached.archive_active_ticket(prompt_taxonomy=True) is True
        qapp.processEvents()

        archived_ticket = sp_svc.get_ticket(det_id)
        assert archived_ticket["status"] == "archived"
        saved_slugs = {r["slug"] for r in get_ticket_taxonomy(conn, det_id)}
        assert MACOS_PLATFORM_ID in saved_slugs
        assert MACOS_SUBJECT_ID in saved_slugs
        assert "resolution.profile_cache_rebuild" in saved_slugs

        # 6. Allowed Difference #5: closing tab X on DetachedTicketWindow docks back, never archives
        win.create_new_tab()
        qapp.processEvents()
        dock_id = win.tab_widget.get_current_editor().scratchpad_id
        detached2 = win.detach_active_ticket(dock_id)
        qapp.processEvents()
        detached2._on_left_tab_close_requested(0)
        qapp.processEvents()
        assert sp_svc.get_ticket(dock_id)["status"] == "active"
    finally:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        QApplication.instance().removeEventFilter(win)
        win.deleteLater()
        db_mgr.close()


# ---------------------------------------------------------------------------
# 7. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_ast_zero_sqlite_zero_raw_sql_zero_sibling_db_refs():
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "core" / "guideit_bridge.py",
        repo_root / "src" / "services" / "guideit_bridge_service.py",
        repo_root / "src" / "ui" / "components" / "taxonomy_pill_selector.py",
        repo_root / "src" / "ui" / "dialogs" / "archive_taxonomy_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "edit_ticket_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "settings_dialog.py",
        repo_root / "src" / "ui" / "components" / "history_search_page.py",
        repo_root / "src" / "ui" / "components" / "history_drawer.py",
        repo_root / "src" / "ui" / "components" / "toolbar.py",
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
        # Collect docstring nodes so prose descriptions do not trigger SQL heuristics
        docstring_nodes: set[int] = set()
        for parent in ast.walk(tree):
            if isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    parent.body
                    and isinstance(parent.body[0], ast.Expr)
                    and isinstance(parent.body[0].value, ast.Constant)
                    and isinstance(parent.body[0].value.value, str)
                ):
                    docstring_nodes.add(id(parent.body[0].value))

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "guideit.db" not in node.value.lower(), f"Forbidden sibling DB ref in {path}"
                assert "powershell_store.db" not in node.value.lower(), f"Forbidden sibling DB ref in {path}"
                if id(node) not in docstring_nodes:
                    assert not raw_sql_re.search(node.value), f"Raw SQL detected in {path}: {node.value[:80]!r}"
