"""Tests for shared MSP CompanyService, EditTicketDialog searchable dropdown, CompanyDirectoryPage, and M365 auto-preselect."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCompleter, QDialog, QPushButton

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.m365_company_store import PersistentCompanyDirectory
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog, QuickAddCompanyDialog
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def isolated_env(qapp, tmp_path):
    db_file = tmp_path / "company_test.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    company_repo = M365CompanyRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    m365_dir = PersistentCompanyDirectory(company_repo, fallback_to_synthetic=True)
    company_service = CompanyService(company_repo, m365_directory=m365_dir)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    yield win, manager, scratch_service, win.company_service
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


# ---------------------------------------------------------------------------
# 1. Legacy Schema Rebuild Migration & CompanyService CRUD
# ---------------------------------------------------------------------------


def test_legacy_m365_companies_migration_preserves_rows_and_supports_crud(tmp_path):
    db_path = tmp_path / "legacy.db"
    manager = DatabaseManager(db_path)
    conn = manager.get_connection()
    with conn:
        conn.executescript(
            """
            CREATE TABLE m365_directory_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                revision INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE m365_companies (
                company_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                tenant_id TEXT NOT NULL UNIQUE,
                primary_domain TEXT NOT NULL,
                additional_verified_domains_json TEXT NOT NULL DEFAULT '[]',
                preferred_administrator_id TEXT,
                preferred_cloud TEXT NOT NULL DEFAULT 'Global',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE m365_administrators (
                administrator_id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                upn TEXT NOT NULL,
                display_label TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(company_id) REFERENCES m365_companies(company_id) ON DELETE CASCADE
            );
            INSERT INTO m365_directory_meta (id, revision, updated_at) VALUES (1, 3, '2026-01-01T00:00:00Z');
            INSERT INTO m365_companies (
                company_id, display_name, tenant_id, primary_domain, notes, created_at, updated_at
            ) VALUES (
                '11111111-1111-4111-8111-111111111111',
                'Legacy Corp',
                '22222222-2222-4222-8222-222222222222',
                'legacycorp.com',
                'Existing firewall notes',
                '2026-01-01T00:00:00Z',
                '2026-01-01T00:00:00Z'
            );
            INSERT INTO m365_administrators (administrator_id, company_id, upn, display_label)
            VALUES ('33333333-3333-4333-8333-333333333333', '11111111-1111-4111-8111-111111111111', 'admin@legacycorp.com', 'GA');
            """
        )

    init_database(manager)

    repo = M365CompanyRepository(manager)
    m365_dir = PersistentCompanyDirectory(repo, fallback_to_synthetic=True)
    svc = CompanyService(repo, m365_directory=m365_dir)
    scratch_svc = ScratchpadService(ScratchpadRepository(manager), ImageService(ImageRepository(manager)))

    # Existing M365 company & admin rows preserved
    legacy = svc.get_company_by_name("legacy corp")
    assert legacy is not None
    assert legacy["tenant_id"] == "22222222-2222-4222-8222-222222222222"
    assert legacy["notes"] == "Existing firewall notes"
    assert legacy["is_m365_ready"] is True
    assert len(m365_dir.administrators(legacy["company_id"])) == 1

    # Multiple name-only ticket clients allowed (empty tenant_id allowed by partial unique index)
    c1 = svc.create_company(
        "Acme Bakery",
        shortcode="ACME",
        language="Bilingual",
        contact_name="Bob",
        is_vip=True,
        metadata={"ninja_org": "Acme Ninja", "keeper_folder_ref": "Clients/Acme"},
    )
    c2 = svc.create_company("Beta Clinic")
    assert c1["is_m365_ready"] is False and c1["is_vip"] is True
    assert c1["shortcode"] == "ACME" and c1["language"] == "Bilingual"
    assert c1["metadata"]["ninja_org"] == "Acme Ninja"
    assert c1["metadata"]["keeper_folder_ref"] == "Clients/Acme"
    assert c2["is_m365_ready"] is False

    # Filter chips: vip_only & m365_only
    assert [c["display_name"] for c in svc.list_companies(vip_only=True)] == ["Acme Bakery"]
    assert [c["display_name"] for c in svc.list_companies(m365_only=True)] == ["Legacy Corp"]

    # Case-insensitive duplicate name rejected
    with pytest.raises(ValueError, match="already exists"):
        svc.create_company("acme bakery")

    # Update company
    updated = svc.update_company(
        c2["company_id"],
        primary_domain="betaclinic.org",
        tenant_id="44444444-4444-4444-8444-444444444444",
        contact_email="it@betaclinic.org",
    )
    assert updated["is_m365_ready"] is True
    assert m365_dir.get(c2["company_id"]) is not None

    # Safe delete leaves referencing tickets untouched
    ticket = scratch_svc.create_ticket(ticket_number="INC-501", client_name="Acme Bakery", title="Printer offline")
    svc.delete_company(c1["company_id"])
    assert svc.get_company(c1["company_id"]) is None
    assert scratch_svc.get_ticket(ticket["id"])["client_name"] == "Acme Bakery"
    manager.close()


# ---------------------------------------------------------------------------
# 2. EditTicketDialog Searchable Dropdown & '+' Quick-Add
# ---------------------------------------------------------------------------


def test_edit_ticket_dialog_searchable_completer_quick_add_and_status_refresh(isolated_env, qapp, monkeypatch):
    win, _mgr, scratch_service, company_service = isolated_env
    win.show()
    qapp.processEvents()

    company_service.create_company(
        "Alpine Ski House",
        primary_domain="alpineski.com",
        tenant_id="55555555-5555-4555-8555-555555555555",
    )

    # Legacy free-text client name not in Companies table is preserved cleanly
    tid = win.tab_widget.get_scratchpad_id_at(0)
    scratch_service.update_metadata(tid, "INC-101", "Legacy FreeText Co", "Initial Subject")
    dlg_legacy = EditTicketDialog(
        ticket_number="INC-101",
        client_name="Legacy FreeText Co",
        title="Initial Subject",
        parent=win,
        company_service=company_service,
    )
    assert dlg_legacy.get_data()["client_name"] == "Legacy FreeText Co"

    # MatchContains completer filters 'alpine' and 'ski' -> 'Alpine Ski House'
    assert dlg_legacy.client_completer is not None
    assert dlg_legacy.client_completer.completionMode() == QCompleter.PopupCompletion
    assert dlg_legacy.client_completer.caseSensitivity() == Qt.CaseInsensitive
    assert dlg_legacy.client_completer.filterMode() == Qt.MatchContains
    dlg_legacy.client_completer.setCompletionPrefix("ski")
    assert dlg_legacy.client_completer.completionCount() == 1
    assert dlg_legacy.client_completer.currentCompletion() == "Alpine Ski House"
    dlg_legacy.close()

    # Clicking '+' opens QuickAddCompanyDialog, creates & auto-selects new company, and refreshes Main status bar
    def _fake_exec(self):
        self.txt_name.setText("Northwind Traders")
        self.txt_shortcode.setText("NWT")
        self.cmb_language.setCurrentText("EN-CA")
        self.txt_primary_domain.setText("northwind.com")
        self.txt_tenant_id.setText("66666666-6666-4666-8666-666666666666")
        self._on_save()
        return QDialog.Accepted

    monkeypatch.setattr(QuickAddCompanyDialog, "exec", _fake_exec)
    monkeypatch.setattr(EditTicketDialog, "exec", lambda self: (self.btn_add_company.click(), QDialog.Accepted)[1])

    win._on_tab_double_clicked(0)
    qapp.processEvents()

    assert scratch_service.get_ticket(tid)["client_name"] == "Northwind Traders"
    assert "Client: Northwind Traders" in win.lbl_active_info.text()
    nwt = company_service.get_company_by_name("Northwind Traders")
    assert nwt is not None and nwt["shortcode"] == "NWT" and nwt["language"] == "EN-CA"


# ---------------------------------------------------------------------------
# 3. Bottom-left '🏢' Button, CompanyDirectoryPage CRUD & Sync
# ---------------------------------------------------------------------------


def test_company_directory_page_placement_crud_sync_and_detached_parity(isolated_env, qapp):
    win, _mgr, scratch_service, company_service = isolated_env
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    # Verify bottom-left button strip order in Main T-Notes: 📌, ◫, 🪟, 🕰️, 🏢, ↗
    main_buttons = [
        w.text()
        for w in win.status_bar.findChildren(QPushButton)
        if w in (win.btn_status_hud, win.btn_m365, win.btn_toggle_split, win.btn_toggle_drawer, win.btn_companies, win.btn_detach_ticket)
    ]
    assert win.status_bar.children().index(win.btn_companies) > win.status_bar.children().index(win.btn_toggle_drawer)
    assert win.status_bar.children().index(win.btn_detach_ticket) > win.status_bar.children().index(win.btn_companies)
    assert win.btn_companies.text() == "🏢"
    assert win.btn_companies.toolTip() == "Company Directory"
    assert set(main_buttons) == {"📌", "◫", "🪟", "🕰️", "🏢", "↗"}

    # Open CompanyDirectoryPage via 🏢 button and verify 4 tabs (Overview, Environment, Notes, Tickets)
    win.btn_companies.click()
    qapp.processEvents()
    assert win.is_company_directory_page is True

    page = win.company_directory_page
    assert [page.detail_tabs.tabText(i) for i in range(page.detail_tabs.count())] == [
        "Overview",
        "Environment",
        "Notes",
        "Tickets",
    ]

    page.start_new_company()
    page.txt_name.setText("Fabrikam Labs")
    page.txt_shortcode.setText("FAB")
    page.cmb_language.setCurrentText("EN-CA")
    page.txt_primary_domain.setText("fabrikam.com")
    page.txt_onmicrosoft_domain.setText("fabrikam.onmicrosoft.com")
    page.txt_tenant_id.setText("77777777-7777-4777-8777-777777777777")
    page.cmb_identity_mode.setCurrentText("Hybrid AD Sync")
    page.txt_licensing_summary.setText("M365 Business Premium (35)")
    page.txt_defender_ca_notes.setPlainText("CA enforces Duo MFA")
    page.txt_contact_name.setText("Alice Admin")
    page.txt_contact_email.setText("alice@fabrikam.com")
    page.txt_contact_phone.setText("555-0199")
    page.txt_authorized_approvers.setText("Alice Admin, Bob CEO")
    page.txt_vip_users.setText("Bob CEO")
    page.txt_escalation_rules.setPlainText("Call Bob for P1 after hours")
    page.txt_ninja_org.setText("Fabrikam Ninja")
    page.txt_halopsa_id.setText("HALO-42")
    page.txt_cipp_ref.setText("fabrikam-cipp")
    page.txt_keeper_folder_ref.setText("MSP/Fabrikam")
    page.txt_vpn_info.setText("FortiClient -> vpn.fabrikam.com")
    page.txt_onprem_servers.setText("DC01, FS01")
    page.txt_firewall_isp.setText("FortiGate 60F / Bell Fibre")
    page.txt_backup_platform.setText("Veeam + Cove")
    page.chk_vip.setChecked(True)
    page.txt_notes.setPlainText("SonicWall VPN + Duo MFA")
    saved = page.save_current_company()
    assert saved is not None and saved["is_vip"] is True
    assert saved["shortcode"] == "FAB"
    assert saved["language"] == "EN-CA"
    assert saved["onmicrosoft_domain"] == "fabrikam.onmicrosoft.com"
    assert saved["identity_mode"] == "Hybrid AD Sync"
    assert saved["metadata"]["ninja_org"] == "Fabrikam Ninja"
    assert saved["metadata"]["keeper_folder_ref"] == "MSP/Fabrikam"
    assert saved["metadata"]["licensing_summary"] == "M365 Business Premium (35)"

    # Portrait (< 750 px) collapses left directory pane and shows toggle button
    win.resize(680, 620)
    qapp.processEvents()
    assert page.btn_toggle_directory.isVisible() is True
    assert page.left_pane.isVisible() is False
    page.btn_toggle_directory.click()
    qapp.processEvents()
    assert page.left_pane.isVisible() is True
    win.resize(1100, 750)
    qapp.processEvents()
    assert page.btn_toggle_directory.isVisible() is False
    assert page.left_pane.isVisible() is True

    # M365 Launcher dropdown synced automatically
    combo_names = [
        win.m365_workspace.company_panel.company_combo.itemText(i)
        for i in range(win.m365_workspace.company_panel.company_combo.count())
    ]
    assert any("Fabrikam Labs" in item for item in combo_names)

    # Assign as Active Ticket Client + verify Tickets tab shows Active Tabs & Archived History
    archived_t = scratch_service.create_ticket(
        ticket_number="INC-OLD",
        client_name="Fabrikam Labs",
        title="Old firewall upgrade",
    )
    scratch_service.archive_ticket(archived_t["id"])

    page.btn_assign_active.click()
    qapp.processEvents()
    tid = win.tab_widget.get_scratchpad_id_at(0)
    assert scratch_service.get_ticket(tid)["client_name"] == "Fabrikam Labs"
    assert "Client: Fabrikam Labs" in win.lbl_active_info.text()
    assert page.list_active_tickets.count() == 1
    assert page.list_archived_tickets.count() == 1

    # Double-clicking Active Ticket item closes Company Directory and focuses that ticket
    page._on_active_ticket_double_clicked(page.list_active_tickets.item(0))
    qapp.processEvents()
    assert win.is_company_directory_page is False
    assert win.tab_widget.get_current_editor().scratchpad_id == tid

    # Reopen Company Directory, test filter chips & Open M365 ⚡ action
    win.btn_companies.click()
    qapp.processEvents()
    page.btn_filter_vip.click()
    qapp.processEvents()
    assert page.list_companies.count() >= 1
    page.btn_filter_all.click()
    qapp.processEvents()

    page.txt_search.setText("Duo MFA")
    assert page.list_companies.count() == 1
    page.txt_search.clear()

    page.btn_open_m365.click()
    qapp.processEvents()
    assert win.is_m365_workspace is True
    assert win.m365_workspace.context_service.company_id == saved["company_id"]
    win.show_notes_workspace()
    qapp.processEvents()
    win.btn_companies.click()
    qapp.processEvents()

    # Return to Notes and confirm editor.sync_document_width() matches viewport width
    ed = win.tab_widget.get_current_editor()
    ed.document().setTextWidth(180.0)
    win.btn_companies.click()
    qapp.processEvents()
    assert win.is_company_directory_page is False
    assert abs(ed.document().textWidth() - float(ed.viewport().width())) <= 1.0

    # Safe delete removes company without deleting referencing ticket
    win.btn_companies.click()
    qapp.processEvents()
    assert page.delete_current_company(skip_confirm=True) is True
    assert company_service.get_company_by_name("Fabrikam Labs") is None
    assert scratch_service.get_ticket(tid) is not None

    # DetachedTicketWindow parity: 🏢 sits right of 🕰️, before ↩, and opens Detached CompanyDirectoryPage + 4 tabs
    win.btn_companies.click()
    qapp.processEvents()
    detached = win.detach_active_ticket()
    qapp.processEvents()
    assert detached is not None
    assert detached.btn_companies.text() == "🏢"
    assert detached.btn_companies.toolTip() == "Company Directory"
    assert detached.status_bar.children().index(detached.btn_companies) > detached.status_bar.children().index(detached.btn_toggle_drawer)
    assert detached.status_bar.children().index(detached.btn_dock_back) > detached.status_bar.children().index(detached.btn_companies)
    detached.btn_companies.click()
    qapp.processEvents()
    assert detached.is_company_directory_page is True
    assert [
        detached.company_directory_page.detail_tabs.tabText(i)
        for i in range(detached.company_directory_page.detail_tabs.count())
    ] == ["Overview", "Environment", "Notes", "Tickets"]
    detached.btn_companies.click()
    qapp.processEvents()
    assert detached.is_company_directory_page is False


# ---------------------------------------------------------------------------
# 4. Section 3.5: M365 Active-Ticket Auto-Preselect & Live Mismatch Guard
# ---------------------------------------------------------------------------


def test_m365_auto_preselect_and_live_mismatch_guard_in_main_and_detached(isolated_env, qapp):
    win, _mgr, scratch_service, company_service = isolated_env
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    contoso = company_service.create_company(
        "Contoso Ltd",
        primary_domain="contoso.com",
        tenant_id="88888888-8888-4888-8888-888888888888",
    )
    tailspin = company_service.create_company(
        "Tailspin Toys",
        primary_domain="tailspin.com",
        tenant_id="99999999-9999-4999-8999-999999999999",
    )

    # Ticket 0 -> Contoso Ltd; Ticket 1 -> Tailspin Toys; Ticket 2 -> blank/unmatched
    t0 = win.tab_widget.get_scratchpad_id_at(0)
    scratch_service.update_metadata(t0, "INC-200", "Contoso Ltd", "SSO issue")

    win.create_new_tab()
    t1 = win.tab_widget.get_scratchpad_id_at(1)
    scratch_service.update_metadata(t1, "INC-201", "Tailspin Toys", "Mailbox quota")

    win.create_new_tab()
    t2 = win.tab_widget.get_scratchpad_id_at(2)
    scratch_service.update_metadata(t2, "INC-202", "Unregistered Legacy Client", "Misc")

    # 1. Main T-Notes: switching from Contoso ticket into M365 pre-selects Contoso Ltd
    win.tab_widget.setCurrentIndex(0)
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    qapp.processEvents()
    assert win.m365_workspace.context_service.company_id == contoso["company_id"]
    assert win.m365_workspace.ticket_company_banner.isVisible() is False

    # Return to Notes, switch to Tailspin, simulate active Live M365 connection to Contoso -> mismatch warning!
    win.show_notes_workspace()
    win.m365_workspace.enable_live_pilot_mode()
    # Select Contoso in Live mode and stub an active verified connection without running PowerShell
    win.m365_workspace.context_service.select_company(contoso["company_id"])
    live_mgr = win.m365_workspace.context_service.connections
    from src.services.m365_connection_manager import LiveConnectionState
    live_mgr._states["Graph"] = LiveConnectionState(
        service="Graph",
        state="verified",
        tenant_id=contoso["tenant_id"],
        account_upn="admin@contoso.com",
    )

    win.tab_widget.setCurrentIndex(1)
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    qapp.processEvents()

    # Must NOT drop Contoso connection or silently switch to Tailspin
    assert win.m365_workspace.context_service.company_id == contoso["company_id"]
    assert live_mgr.state("Graph").state == "verified"
    assert win.m365_workspace.ticket_company_banner.isVisible() is True
    notice = win.m365_workspace.lbl_ticket_company_notice.text()
    assert "Tailspin Toys" in notice
    assert "Contoso Ltd" in notice
    assert "Switch context and reconnect before running live operations." in notice
    assert win.m365_workspace.btn_switch_company_context.isVisible() is True

    # Clicking explicit Switch Context switches to Tailspin cleanly
    win.m365_workspace.btn_switch_company_context.click()
    qapp.processEvents()
    assert win.m365_workspace.context_service.company_id == tailspin["company_id"]
    assert win.m365_workspace.ticket_company_banner.isVisible() is False

    # Blank / unmatched client leaves M365 Launcher stable without clearing manual selection
    win.show_notes_workspace()
    win.tab_widget.setCurrentIndex(2)
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    assert win.m365_workspace.context_service.company_id == tailspin["company_id"]
    assert "No linked company on active ticket" in win.m365_workspace.lbl_ticket_company_notice.text()

    # 2. DetachedTicketWindow: detaching Contoso ticket and opening M365 pre-selects Contoso Ltd
    win.show_notes_workspace()
    detached = win.detach_active_ticket(t0)
    qapp.processEvents()
    assert detached is not None
    assert detached.show_m365_workspace() is True
    qapp.processEvents()
    assert detached.m365_workspace.context_service.company_id == contoso["company_id"]


# ---------------------------------------------------------------------------
# 5. Architectural AST / Zero-SQL Audit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/ui/components/company_directory_page.py",
        "src/ui/dialogs/edit_ticket_dialog.py",
        "src/ui/m365/launcher_widget.py",
        "src/ui/m365/company_context_panel.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
        "src/core/global_shortcuts.py",
    ],
)
def test_company_ui_and_core_modules_contain_zero_sqlite3_or_raw_sql(rel_path):
    root = Path(__file__).resolve().parent.parent
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\s+\w+\s*(\(|VALUES)|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bCREATE\s+TABLE\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value), f"Raw SQL string in {rel_path}: {node.value[:80]!r}"
