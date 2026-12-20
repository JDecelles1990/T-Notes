"""End-to-end tests for relational ticket->company linking across EditTicketDialog, SQLite, Company Page, and M365 Launcher."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtWidgets import QDialog, QFormLayout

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
from src.core.m365_ticket_context import (
    resolve_target_from_ticket_text,
    suggest_company_from_ticket_text,
)
from src.services.m365_company_service import Administrator, Company, CompanyDirectory
from src.services.m365_context_service import CompanyContextService
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog, QuickAddCompanyDialog
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def isolated_env(qapp, tmp_path):
    db_file = tmp_path / "ticket_company_link.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()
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
# 1. Migration & Backfill + Rename Propagation + Safe Delete
# ---------------------------------------------------------------------------


def test_legacy_scratchpads_migration_backfills_company_id_and_preserves_unmatched(tmp_path):
    db_path = tmp_path / "legacy_link.db"
    manager = DatabaseManager(db_path)
    conn = manager.get_connection()
    with conn:
        conn.executescript(
            """
            CREATE TABLE scratchpads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_number TEXT NOT NULL,
                client_name TEXT DEFAULT '',
                title TEXT DEFAULT '',
                content_html TEXT DEFAULT '',
                status TEXT DEFAULT 'active',
                tab_order INTEGER DEFAULT 0,
                elapsed_seconds INTEGER DEFAULT 0,
                archived_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE m365_directory_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                revision INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE m365_companies (
                company_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                tenant_id TEXT NOT NULL DEFAULT '',
                primary_domain TEXT NOT NULL DEFAULT '',
                additional_verified_domains_json TEXT NOT NULL DEFAULT '[]',
                preferred_administrator_id TEXT,
                preferred_cloud TEXT NOT NULL DEFAULT 'Global',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO m365_directory_meta (id, revision, updated_at) VALUES (1, 1, '2026-01-01T00:00:00Z');
            INSERT INTO m365_companies (
                company_id, display_name, tenant_id, primary_domain, created_at, updated_at
            ) VALUES (
                'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
                'Contoso Cloud',
                'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
                'contoso.com',
                '2026-01-01T00:00:00Z',
                '2026-01-01T00:00:00Z'
            );
            INSERT INTO scratchpads (ticket_number, client_name, title)
            VALUES ('INC-10', 'contoso cloud', 'Matched case-insensitively');
            INSERT INTO scratchpads (ticket_number, client_name, title)
            VALUES ('INC-11', 'Unknown Legacy Org', 'Unmatched free text');
            """
        )

    init_database(manager)

    cols = {r[1] for r in conn.execute("PRAGMA table_info(scratchpads);").fetchall()}
    assert "company_id" in cols

    scratch_repo = ScratchpadRepository(manager)
    matched = scratch_repo.get_by_id(1)
    unmatched = scratch_repo.get_by_id(2)
    assert matched is not None
    assert matched["company_id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert unmatched is not None
    assert unmatched["company_id"] is None
    assert unmatched["client_name"] == "Unknown Legacy Org"
    manager.close()


def test_company_rename_propagates_and_delete_preserves_tickets(tmp_path):
    manager = DatabaseManager(tmp_path / "rename_delete.db")
    init_database(manager)

    comp_repo = M365CompanyRepository(manager)
    m365_dir = PersistentCompanyDirectory(comp_repo, fallback_to_synthetic=True)
    comp_svc = CompanyService(comp_repo, m365_directory=m365_dir)
    scratch_svc = ScratchpadService(ScratchpadRepository(manager), ImageService(ImageRepository(manager)))

    comp = comp_svc.create_company(
        "Alpine Ski House",
        primary_domain="alpineski.com",
        tenant_id="11111111-2222-4333-8444-555555555555",
    )
    t_pre = scratch_svc.create_ticket(
        ticket_number="INC-200",
        client_name="Alpine Ski House",
        title="MFA reset",
    )
    assert t_pre["company_id"] == comp["company_id"]

    # Rename company -> linked ticket's client_name updates atomically & FTS5 stays searchable
    renamed = comp_svc.update_company(comp["company_id"], name="Alpine Resort Group")
    t_after = scratch_svc.get_ticket(t_pre["id"])
    assert t_after is not None
    assert t_after["company_id"] == renamed["company_id"]
    assert t_after["client_name"] == "Alpine Resort Group"

    fts_hits = scratch_svc.search_tickets("Alpine Resort Group", status="active")
    assert any(h["id"] == t_pre["id"] for h in fts_hits)

    # Delete company -> ticket survives with client_name kept and company_id cleared to NULL
    comp_svc.delete_company(comp["company_id"])
    t_surv = scratch_svc.get_ticket(t_pre["id"])
    assert t_surv is not None
    assert t_surv["company_id"] is None
    assert t_surv["client_name"] == "Alpine Resort Group"
    manager.close()


# ---------------------------------------------------------------------------
# 2. EditTicketDialog Company Dropdown & Live Link Status Badge
# ---------------------------------------------------------------------------


def test_edit_ticket_dialog_company_dropdown_status_badge_and_quick_add(isolated_env, qapp, monkeypatch):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    m365_co = comp_svc.create_company(
        "Fabrikam M365",
        primary_domain="fabrikam.com",
        tenant_id="22222222-3333-4444-8555-666666666666",
    )
    dir_only_co = comp_svc.create_company("Local Bakery")

    dlg = EditTicketDialog(
        ticket_number="INC-300",
        client_name="Old Name Before Rename",
        title="VPN Drop",
        parent=win,
        company_id=m365_co["company_id"],
        company_service=comp_svc,
    )
    try:
        # Label says "Company:" and cmb_company aliases cmb_client
        assert dlg.cmb_company is dlg.cmb_client
        form_layouts = dlg.findChildren(QFormLayout)
        assert form_layouts
        labels = [
            form_layouts[0].itemAt(r, QFormLayout.LabelRole).widget().text()
            for r in range(form_layouts[0].rowCount())
            if form_layouts[0].itemAt(r, QFormLayout.LabelRole) is not None
            and form_layouts[0].itemAt(r, QFormLayout.LabelRole).widget() is not None
        ]
        assert "Company:" in labels

        # Pre-selected by company_id even when passed legacy client_name differed
        data = dlg.get_data()
        assert data["company_id"] == m365_co["company_id"]
        assert data["client_name"] == "Fabrikam M365"
        assert "M365 Ready" in dlg.lbl_company_link_status.text()
        assert "fabrikam.com" in dlg.lbl_company_link_status.text()

        # Switch to ticket-client-only company -> status updates
        idx_dir = dlg.cmb_company.findData(dir_only_co["company_id"])
        assert idx_dir > 0
        dlg.cmb_company.setCurrentIndex(idx_dir)
        qapp.processEvents()
        assert "Company Directory" in dlg.lbl_company_link_status.text()
        assert dlg.get_data()["company_id"] == dir_only_co["company_id"]

        # Unlinked free-text -> warning status + company_id None
        dlg.cmb_company.setEditText("Adhoc Unlisted Client")
        qapp.processEvents()
        assert "Unlinked" in dlg.lbl_company_link_status.text()
        assert dlg.get_data()["company_id"] is None

        # Blank / None -> neutral hint + company_id None
        dlg.cmb_company.setEditText("")
        qapp.processEvents()
        assert "No company linked" in dlg.lbl_company_link_status.text()
        assert dlg.get_data()["company_id"] is None

        # Quick-add '+' links immediately by company_id
        def _fake_quick_add(self):
            self.txt_name.setText("Wingtip Toys")
            self.txt_primary_domain.setText("wingtiptoys.com")
            self.txt_tenant_id.setText("33333333-4444-4555-8666-777777777777")
            self._on_save()
            return QDialog.Accepted

        monkeypatch.setattr(QuickAddCompanyDialog, "exec", _fake_quick_add)
        dlg.btn_add_company.click()
        qapp.processEvents()
        wingtip = comp_svc.get_company_by_name("Wingtip Toys")
        assert wingtip is not None
        assert dlg.get_data()["company_id"] == wingtip["company_id"]
        assert "M365 Ready" in dlg.lbl_company_link_status.text()
    finally:
        dlg.close()


# ---------------------------------------------------------------------------
# 3. Full Automation Flow: Edit Ticket -> M365 Auto-Select -> Company Page -> Rename Sync (Main & Detached)
# ---------------------------------------------------------------------------


def test_full_company_automation_main_and_detached_parity(isolated_env, qapp, monkeypatch):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    contoso = comp_svc.create_company(
        "Contoso MSP",
        primary_domain="contoso.com",
        tenant_id="44444444-5555-4666-8777-888888888888",
    )
    tailspin = comp_svc.create_company(
        "Tailspin Aero",
        primary_domain="tailspin.com",
        tenant_id="55555555-6666-4777-8888-999999999999",
    )

    tid0 = win.tab_widget.get_scratchpad_id_at(0)

    # 1. Double-click ticket in Main -> select Contoso MSP -> Save
    def _pick_contoso(self_dlg: EditTicketDialog) -> int:
        idx = self_dlg.cmb_company.findData(contoso["company_id"])
        assert idx > 0
        self_dlg.cmb_company.setCurrentIndex(idx)
        return QDialog.Accepted

    monkeypatch.setattr(EditTicketDialog, "exec", _pick_contoso)
    win._on_tab_double_clicked(0)
    qapp.processEvents()

    saved0 = scratch_svc.get_ticket(tid0)
    assert saved0["company_id"] == contoso["company_id"]
    assert saved0["client_name"] == "Contoso MSP"

    # 2. Open M365 PowerShell Launcher -> Contoso MSP is already selected automatically
    assert win.show_m365_workspace() is True
    qapp.processEvents()
    assert win.m365_workspace.context_service.company_id == contoso["company_id"]
    assert win.m365_workspace.company_panel.company_combo.currentData() == contoso["company_id"]

    # 3. Open Company Directory page -> Contoso MSP is auto-selected & ticket appears in Tickets tab
    win.show_notes_workspace()
    win.open_company_directory_page()
    qapp.processEvents()
    assert win.company_directory_page._selected_company_id == contoso["company_id"]
    assert win.company_directory_page.list_active_tickets.count() == 1
    assert saved0["ticket_number"] in win.company_directory_page.list_active_tickets.item(0).text()

    # 4. Rename company on Company page -> tab title, status bar, & M365 Launcher all stay linked
    win.company_directory_page.txt_name.setText("Contoso Enterprise")
    renamed = win.company_directory_page.save_current_company()
    qapp.processEvents()
    assert renamed is not None
    assert "Contoso Enterprise" in win.tab_widget.tabText(0)
    assert "Contoso Enterprise" in win.lbl_active_info.text()
    assert scratch_svc.get_ticket(tid0)["company_id"] == contoso["company_id"]
    assert scratch_svc.get_ticket(tid0)["client_name"] == "Contoso Enterprise"
    win.close_company_directory_page()
    assert win.show_m365_workspace() is True
    qapp.processEvents()
    assert win.m365_workspace.context_service.company_id == contoso["company_id"]
    assert "Contoso Enterprise" in win.m365_workspace.company_panel.company_combo.currentText()

    # 5. DetachedTicketWindow 1:1 parity: Edit Ticket Metadata -> link Tailspin Aero -> M365 + Company Page
    win.show_notes_workspace()
    win.create_new_tab()
    qapp.processEvents()
    tid1 = win.tab_widget.get_scratchpad_id_at(1)
    detached = win.detach_active_ticket(tid1)
    assert detached is not None
    qapp.processEvents()

    def _pick_tailspin(self_dlg: EditTicketDialog) -> int:
        idx = self_dlg.cmb_company.findData(tailspin["company_id"])
        assert idx > 0
        self_dlg.cmb_company.setCurrentIndex(idx)
        return QDialog.Accepted

    monkeypatch.setattr(EditTicketDialog, "exec", _pick_tailspin)
    detached._edit_tab_metadata(detached.tab_widget, 0)
    qapp.processEvents()

    assert scratch_svc.get_ticket(tid1)["company_id"] == tailspin["company_id"]
    assert detached.show_m365_workspace() is True
    qapp.processEvents()
    assert detached.m365_workspace.context_service.company_id == tailspin["company_id"]

    detached.show_notes_workspace()
    detached.open_company_directory_page()
    qapp.processEvents()
    assert detached.company_directory_page._selected_company_id == tailspin["company_id"]
    assert detached.company_directory_page.list_active_tickets.count() == 1


# ---------------------------------------------------------------------------
# 4. Pure-Python Context Resolver & Sole-Admin Auto-Selection
# ---------------------------------------------------------------------------


def test_resolve_target_from_ticket_text_unambiguous_and_ambiguous():
    admin_upns = ["admin@contoso.com"]
    tenant_id = "11111111-1111-4111-8111-111111111111"
    user_guid = "22222222-2222-4222-8222-222222222222"
    user_guid_2 = "33333333-3333-4333-8333-333333333333"

    # Single domain email wins over admin UPN and external CC email
    res = resolve_target_from_ticket_text(
        "Opened by admin@contoso.com for jdoe@contoso.com, cc vendor@external.org",
        company_domains=["contoso.com", "contoso.onmicrosoft.com"],
        admin_upns=admin_upns,
        company_tenant_id=tenant_id,
    )
    assert res.auto_upn == "jdoe@contoso.com"
    assert res.auto_object_id == ""
    assert res.reason == "matched_single_domain_upn"

    # Additional verified domain match
    res_extra = resolve_target_from_ticket_text(
        "User: alice@sub.contoso.ca (cc external@other.io)",
        company_domains=["contoso.com", "sub.contoso.ca"],
        admin_upns=admin_upns,
    )
    assert res_extra.auto_upn == "alice@sub.contoso.ca"

    # 2+ domain user emails -> never guess, return candidates
    res_multi = resolve_target_from_ticket_text(
        "Between alice@contoso.com and bob@contoso.com (admin@contoso.com)",
        company_domains=["contoso.com"],
        admin_upns=admin_upns,
    )
    assert res_multi.auto_upn == ""
    assert [c.value for c in res_multi.candidates] == ["alice@contoso.com", "bob@contoso.com"]
    assert res_multi.reason == "multiple_domain_upns"

    # Single non-tenant GUID with no emails -> auto_object_id (tenant GUID ignored)
    res_guid = resolve_target_from_ticket_text(
        f"Tenant: {tenant_id}, Target ObjectId: {user_guid.upper()}",
        company_domains=["contoso.com"],
        admin_upns=admin_upns,
        company_tenant_id=tenant_id,
    )
    assert res_guid.auto_upn == ""
    assert res_guid.auto_object_id == user_guid

    # 2+ non-tenant GUIDs -> never guess
    res_multi_guid = resolve_target_from_ticket_text(
        f"Tenant: {tenant_id}, ids: {user_guid}, {user_guid_2}",
        company_domains=["contoso.com"],
        company_tenant_id=tenant_id,
    )
    assert res_multi_guid.auto_object_id == ""
    assert [c.value for c in res_multi_guid.candidates] == [user_guid, user_guid_2]


def test_suggest_company_from_ticket_text_priority_and_ambiguity():
    companies = [
        {
            "company_id": "c1",
            "display_name": "Contoso",
            "tenant_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "primary_domain": "contoso.com",
            "onmicrosoft_domain": "contoso.onmicrosoft.com",
            "additional_verified_domains": ("contoso.ca",),
            "is_m365_ready": True,
        },
        {
            "company_id": "c2",
            "display_name": "Tailspin",
            "tenant_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
            "primary_domain": "tailspin.com",
            "onmicrosoft_domain": "",
            "additional_verified_domains": (),
            "is_m365_ready": True,
        },
    ]

    # Tenant GUID takes priority over email domain
    s_guid = suggest_company_from_ticket_text(
        "tenant bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb user@contoso.com",
        companies,
    )
    assert s_guid is not None and s_guid.company_id == "c2" and s_guid.matched_by == "tenant_id"

    # Primary domain
    s_dom = suggest_company_from_ticket_text("help user@tailspin.com", companies)
    assert s_dom is not None and s_dom.company_id == "c2" and s_dom.matched_by == "domain"

    # onmicrosoft_domain
    s_onms = suggest_company_from_ticket_text("user@contoso.onmicrosoft.com", companies)
    assert s_onms is not None and s_onms.company_id == "c1"

    # additional_verified_domains
    s_extra = suggest_company_from_ticket_text("user@contoso.ca", companies)
    assert s_extra is not None and s_extra.company_id == "c1"

    # Ambiguous (2 different companies) -> None
    assert suggest_company_from_ticket_text("user@contoso.com and user@tailspin.com", companies) is None


def test_sole_administrator_auto_selection():
    c_one = Company(
        company_id="10000000-0000-4000-8000-000000000011",
        display_name="Solo Admin Org",
        tenant_id="20000000-0000-4000-8000-000000000011",
        primary_domain="solo.example",
        administrators=(
            Administrator("30000000-0000-4000-8000-000000000011", "sole@solo.example", "Sole"),
        ),
        preferred_administrator_id=None,
    )
    c_two_no_default = Company(
        company_id="10000000-0000-4000-8000-000000000012",
        display_name="Dual Admin No Default",
        tenant_id="20000000-0000-4000-8000-000000000012",
        primary_domain="dual.example",
        administrators=(
            Administrator("30000000-0000-4000-8000-000000000021", "a1@dual.example", "A1"),
            Administrator("30000000-0000-4000-8000-000000000022", "a2@dual.example", "A2"),
        ),
        preferred_administrator_id=None,
    )
    c_two_default = Company(
        company_id="10000000-0000-4000-8000-000000000013",
        display_name="Dual Admin With Default",
        tenant_id="20000000-0000-4000-8000-000000000013",
        primary_domain="dualdef.example",
        administrators=(
            Administrator("30000000-0000-4000-8000-000000000031", "a1@dualdef.example", "A1"),
            Administrator("30000000-0000-4000-8000-000000000032", "a2@dualdef.example", "A2"),
        ),
        preferred_administrator_id="30000000-0000-4000-8000-000000000032",
    )
    directory = CompanyDirectory((c_one, c_two_no_default, c_two_default))
    ctx = CompanyContextService(directory)

    ctx.select_company(c_one.company_id)
    assert ctx.administrator_id == "30000000-0000-4000-8000-000000000011"
    assert ctx.administrator_upn == "sole@solo.example"

    ctx.select_company(c_two_no_default.company_id)
    assert ctx.administrator_id is None
    assert ctx.administrator_upn == ""

    ctx.select_company(c_two_default.company_id)
    assert ctx.administrator_id == "30000000-0000-4000-8000-000000000032"
    assert ctx.administrator_upn == "a2@dualdef.example"


# ---------------------------------------------------------------------------
# 5. M365 Automation: Auto-Confirm, Target Auto-Fill, Quick-Pick & Smart Banner
#    (Main + Detached Window 1:1 Parity)
# ---------------------------------------------------------------------------


def _seed_contoso_and_tailspin(comp_svc: CompanyService):
    contoso = comp_svc.create_company(
        "Contoso Cloud",
        primary_domain="contoso.com",
        tenant_id="44444444-5555-4666-8777-888888888888",
    )
    comp_svc.m365_directory.save_administrator(
        contoso["company_id"],
        Administrator("aaaaaaaa-1111-4111-8111-111111111111", "admin@contoso.com", "Sole Admin"),
    )
    tailspin = comp_svc.create_company(
        "Tailspin Aero",
        primary_domain="tailspin.com",
        tenant_id="55555555-6666-4777-8888-999999999999",
    )
    incomplete = comp_svc.create_company("Incomplete Bakery")
    return contoso, tailspin, incomplete


def _exercise_m365_automation_on_window(win, scratch_svc, comp_svc, qapp, *, is_detached: bool = False):
    contoso = comp_svc.get_company_by_name("Contoso Cloud")
    tailspin = comp_svc.get_company_by_name("Tailspin Aero")
    incomplete = comp_svc.get_company_by_name("Incomplete Bakery")

    ed0 = win.tab_widget.get_editor_at(0)
    tid0 = ed0.scratchpad_id

    # A. Linked company + sole admin + unambiguous UPN auto-fill + auto-confirm (Synthetic)
    scratch_svc.update_metadata(tid0, "INC-501", contoso["display_name"], "MFA issue", company_id=contoso["company_id"])
    ed0.setPlainText("Admin admin@contoso.com reported issue for jdoe@contoso.com, cc vendor@external.org")
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    qapp.processEvents()

    m365 = win.m365_workspace
    assert m365.context_service.company_id == contoso["company_id"]
    assert m365.context_service.administrator_upn == "admin@contoso.com"
    assert m365.context_service.confirmed_company is not None
    assert m365.company_panel.target_upn.text() == "jdoe@contoso.com"
    assert m365.company_panel.target_candidates_widget.isHidden()

    # B. Manual target preserved across leaving M365 and returning to SAME ticket
    m365.company_panel.target_upn.setText("manual@contoso.com")
    qapp.processEvents()
    win.show_notes_workspace()
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    qapp.processEvents()
    assert m365.company_panel.target_upn.text() == "manual@contoso.com"

    # C. Auto-confirm also works in Live Pilot mode when ticket is explicitly linked
    m365.context_service.set_mode("live")
    m365.sync_company_from_active_ticket(scratch_svc.get_ticket(tid0))
    qapp.processEvents()
    assert m365.context_service.confirmed_company is not None
    m365.context_service.set_mode("synthetic")

    # D. Multiple user UPNs -> never guess, show Quick-Pick strip
    ed0.setPlainText("Check between alice@contoso.com and bob@contoso.com (ignore admin@contoso.com)")
    qapp.processEvents()
    m365._manual_target_key = None
    m365._auto_filled_target_key = None
    m365.company_panel.set_target_values_programmatically("", "")
    m365.set_active_ticket(ed0, scratch_svc.get_ticket(tid0))
    qapp.processEvents()
    assert m365.company_panel.target_upn.text() == ""
    assert not m365.company_panel.target_candidates_widget.isHidden()
    idx_bob = m365.company_panel.target_candidates_combo.findText("bob@contoso.com")
    assert idx_bob > 0
    m365.company_panel.target_candidates_combo.setCurrentIndex(idx_bob)
    qapp.processEvents()
    assert m365.company_panel.target_upn.text() == "bob@contoso.com"
    assert m365.context_service.target_input.upn == "bob@contoso.com"

    # E. Bidirectional 1-click link-back when manually switching company in M365
    idx_ts = m365.company_panel.company_combo.findData(tailspin["company_id"])
    assert idx_ts > 0
    m365.company_panel.company_combo.setCurrentIndex(idx_ts)
    qapp.processEvents()
    assert not m365.btn_link_company_to_ticket.isHidden()
    assert "Link 'Tailspin Aero' to Active Ticket" in m365.btn_link_company_to_ticket.text()
    m365.btn_link_company_to_ticket.click()
    qapp.processEvents()
    assert scratch_svc.get_ticket(tid0)["company_id"] == tailspin["company_id"]
    assert m365.context_service.confirmed_company is not None
    assert m365.ticket_company_banner.isHidden()

    # F. Switching to a DIFFERENT ticket on the SAME company clears previous user's target
    if not is_detached:
        win.show_notes_workspace()
        win.create_new_tab()
        qapp.processEvents()
        ed1 = win.tab_widget.get_editor_at(1)
        tid1 = ed1.scratchpad_id
        scratch_svc.update_metadata(tid1, "INC-502", tailspin["display_name"], "Other user", company_id=tailspin["company_id"])
        ed1.setPlainText("Contact newuser@tailspin.com")
        qapp.processEvents()
        assert win.show_m365_workspace() is True
        qapp.processEvents()
        assert m365.company_panel.target_upn.text() == "newuser@tailspin.com"

    # G. Incomplete linked company -> 1-click Edit in Company Directory button
    cur_ed = win.tab_widget.get_current_editor()
    cur_tid = cur_ed.scratchpad_id
    scratch_svc.update_metadata(cur_tid, "INC-503", incomplete["display_name"], "Missing tenant", company_id=incomplete["company_id"])
    m365.sync_company_from_active_ticket(scratch_svc.get_ticket(cur_tid))
    qapp.processEvents()
    assert not m365.btn_edit_company_in_directory.isHidden()
    assert "Edit 'Incomplete Bakery' in Company Directory" in m365.btn_edit_company_in_directory.text()
    m365.btn_edit_company_in_directory.click()
    qapp.processEvents()
    assert win.is_company_directory_page
    assert win.company_directory_page._selected_company_id == incomplete["company_id"]

    # H. Unlinked ticket with note domain match -> 1-click Link & Select
    win.close_company_directory_page()
    scratch_svc.update_metadata(cur_tid, "INC-504", "", "Unlinked ticket", company_id=None)
    cur_ed.setPlainText("Please reset MFA for pilot@tailspin.com")
    qapp.processEvents()
    assert win.show_m365_workspace() is True
    qapp.processEvents()
    assert not m365.btn_link_company_to_ticket.isHidden()
    assert "Link & Select 'Tailspin Aero'" in m365.btn_link_company_to_ticket.text()
    m365.btn_link_company_to_ticket.click()
    qapp.processEvents()
    assert scratch_svc.get_ticket(cur_tid)["company_id"] == tailspin["company_id"]
    assert m365.context_service.company_id == tailspin["company_id"]
    assert m365.context_service.confirmed_company is not None
    assert m365.company_panel.target_upn.text() == "pilot@tailspin.com"


def test_m365_deeper_automation_main_window(isolated_env, qapp):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    _seed_contoso_and_tailspin(comp_svc)
    _exercise_m365_automation_on_window(win, scratch_svc, comp_svc, qapp, is_detached=False)


def test_m365_deeper_automation_detached_window_parity(isolated_env, qapp):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    _seed_contoso_and_tailspin(comp_svc)
    tid = win.tab_widget.get_scratchpad_id_at(0)
    detached = win.detach_active_ticket(tid)
    assert detached is not None
    qapp.processEvents()
    _exercise_m365_automation_on_window(detached, scratch_svc, comp_svc, qapp, is_detached=True)


# ---------------------------------------------------------------------------
# 6. Layer Integrity AST Check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/m365_ticket_context.py",
        "src/ui/dialogs/edit_ticket_dialog.py",
        "src/ui/components/company_directory_page.py",
        "src/ui/m365/company_context_panel.py",
        "src/ui/m365/launcher_widget.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
    ],
)
def test_zero_sqlite3_or_raw_sql_in_ui_layer(rel_path):
    root = Path(__file__).resolve().parents[1]
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\s+\w+\s*(\(|VALUES)|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bCREATE\s+TABLE\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3", f"sqlite3 import in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3", f"sqlite3 import in {rel_path}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value), f"Raw SQL in {rel_path}: {node.value[:80]!r}"
