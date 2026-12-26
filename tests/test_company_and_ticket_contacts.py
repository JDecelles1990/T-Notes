"""Comprehensive unit & native Qt parity tests for multi-role company & ticket contacts."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import urllib.parse

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

from src.core.contacts_model import (
    ALL_CONTACT_ROLES,
    ROLE_MAIN_CONTACT,
    ROLE_SUPERVISOR_PERMS,
    ROLE_SUPERVISOR_TECH,
    ROLE_TICKET_CREATOR,
    ROLE_VIP,
    CompanyContact,
    TicketContactRef,
    TicketContactsBundle,
    format_non_empty_contact_fields,
    group_company_contacts_by_role,
    normalize_roles,
    resolve_summary_mailto_recipients,
    sanitize_contact_fields,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.company_contact_repository import CompanyContactRepository
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.summary_formatter_service import SummaryFormatterService
from src.ui.dialogs.company_contact_dialog import CompanyContactDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def isolated_env(qapp, tmp_path):
    db_file = tmp_path / "contacts_parity.db"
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
    win.resize(1120, 720)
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
# 1. Pure-Python Model Tests
# ---------------------------------------------------------------------------


def test_normalize_and_group_multi_role_contacts_without_duplication():
    roles = normalize_roles([ROLE_VIP, "invalid_role", ROLE_SUPERVISOR_PERMS, ROLE_SUPERVISOR_TECH, ROLE_VIP])
    assert roles == (ROLE_SUPERVISOR_TECH, ROLE_SUPERVISOR_PERMS, ROLE_VIP)

    alice = CompanyContact(
        id=1,
        company_id="co-1",
        full_name="Alice Tremblay",
        email="alice@acme.ca",
        roles=(ROLE_VIP, ROLE_SUPERVISOR_TECH, ROLE_SUPERVISOR_PERMS),
    )
    bob = CompanyContact(
        id=2,
        company_id="co-1",
        full_name="Bob Roy",
        email="bob@acme.ca",
        roles=(ROLE_MAIN_CONTACT,),
    )
    grouped = group_company_contacts_by_role([alice, bob])
    assert list(grouped.keys()) == [
        ROLE_MAIN_CONTACT,
        ROLE_SUPERVISOR_TECH,
        ROLE_SUPERVISOR_PERMS,
        ROLE_VIP,
    ]
    assert ROLE_TICKET_CREATOR not in grouped  # Empty role omitted
    assert grouped[ROLE_SUPERVISOR_TECH] == [alice]
    assert grouped[ROLE_SUPERVISOR_PERMS] == [alice]
    assert grouped[ROLE_VIP] == [alice]
    assert grouped[ROLE_MAIN_CONTACT] == [bob]
    assert alice.is_vip is True
    assert bob.is_vip is False
    assert ALL_CONTACT_ROLES == (
        ROLE_MAIN_CONTACT,
        ROLE_TICKET_CREATOR,
        ROLE_SUPERVISOR_TECH,
        ROLE_SUPERVISOR_PERMS,
        ROLE_VIP,
    )


def test_format_non_empty_contact_fields_omits_blanks():
    c = CompanyContact(
        id=1,
        company_id="co-1",
        full_name="  Claire Bouchard ",
        email="claire@co.ca",
        phone="   ",
        job_title="",
        notes="\t\n",
    )
    pairs = format_non_empty_contact_fields(c)
    assert pairs == [("Name", "Claire Bouchard"), ("Email", "claire@co.ca")]

    ref = TicketContactRef(full_name="Jean", email="", phone="514-555-0100")
    assert format_non_empty_contact_fields(ref) == [("Name", "Jean"), ("Phone", "514-555-0100")]


def test_sanitize_contact_fields_and_mailto_and_vip_detection():
    cleaned = sanitize_contact_fields(
        full_name="  Luc Gagnon  ",
        email="  LUC@ACME.CA ",
        phone=" 514-555-0199 ",
        roles=[ROLE_VIP, ROLE_MAIN_CONTACT],
    )
    assert cleaned["full_name"] == "Luc Gagnon"
    assert cleaned["email"] == "luc@acme.ca"
    assert cleaned["phone"] == "514-555-0199"
    assert cleaned["roles"] == (ROLE_MAIN_CONTACT, ROLE_VIP)

    with pytest.raises(ValueError, match="Full Name or Email"):
        sanitize_contact_fields(full_name="   ", email="", phone="555-0100")

    vip_co = CompanyContact(
        id=9,
        company_id="co-1",
        full_name="CEO",
        email="ceo@acme.ca",
        roles=(ROLE_VIP,),
    )
    # Main only
    b_main = TicketContactsBundle(
        main_contact=TicketContactRef(full_name="User", email="user@acme.ca"),
        ticket_creator=None,
        creator_same_as_main=True,
        vip_contacts=(vip_co,),
    )
    assert resolve_summary_mailto_recipients(b_main) == ("user@acme.ca", "")
    assert b_main.has_vip_requester is False

    # Creator same as main (even if creator ref supplied) -> no CC
    b_same = TicketContactsBundle(
        main_contact=TicketContactRef(full_name="User", email="user@acme.ca"),
        ticket_creator=TicketContactRef(full_name="Other", email="other@acme.ca"),
        creator_same_as_main=True,
    )
    assert resolve_summary_mailto_recipients(b_same) == ("user@acme.ca", "")

    # Distinct Main + Creator -> To=Main, CC=Creator
    b_both = TicketContactsBundle(
        main_contact=TicketContactRef(full_name="User", email="user@acme.ca"),
        ticket_creator=TicketContactRef(full_name="Admin", email="admin@acme.ca"),
        creator_same_as_main=False,
    )
    assert resolve_summary_mailto_recipients(b_both) == ("user@acme.ca", "admin@acme.ca")

    # Creator only
    b_creator = TicketContactsBundle(
        main_contact=None,
        ticket_creator=TicketContactRef(full_name="Admin", email="admin@acme.ca"),
        creator_same_as_main=False,
    )
    assert resolve_summary_mailto_recipients(b_creator) == ("admin@acme.ca", "")

    # VIP detection by contact_id and by case-folded email
    b_vip_id = TicketContactsBundle(
        main_contact=TicketContactRef(contact_id=9, full_name="CEO", email="other@x.com"),
        ticket_creator=None,
        creator_same_as_main=True,
        vip_contacts=(vip_co,),
    )
    assert b_vip_id.has_vip_requester is True

    b_vip_email = TicketContactsBundle(
        main_contact=TicketContactRef(contact_id=None, full_name="CEO", email="CEO@ACME.CA"),
        ticket_creator=None,
        creator_same_as_main=True,
        vip_contacts=(vip_co,),
    )
    assert b_vip_email.has_vip_requester is True


# ---------------------------------------------------------------------------
# 2. Migration Backfill, Idempotency & Snapshot Preservation on Delete
# ---------------------------------------------------------------------------


def test_legacy_migration_backfill_is_non_destructive_and_idempotent(tmp_path):
    db_path = tmp_path / "legacy_contacts.db"
    manager = DatabaseManager(db_path)
    conn = manager.get_connection()
    meta = json.dumps(
        {
            "authorized_approvers": "Alice Admin <alice@legacy.ca>, Marc Boss",
            "vip_users": "Alice Admin, CEO Bob <bob@legacy.ca>",
        }
    )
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
                contact_name TEXT NOT NULL DEFAULT '',
                contact_email TEXT NOT NULL DEFAULT '',
                contact_phone TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                is_vip INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO m365_directory_meta (id, revision, updated_at) VALUES (1, 1, '2026-01-01T00:00:00Z');
            """
        )
        conn.execute(
            """
            INSERT INTO m365_companies (
                company_id, display_name, contact_name, contact_email, contact_phone,
                metadata_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy-co-1",
                "Legacy Corp",
                "Alice Admin",
                "alice@legacy.ca",
                "514-555-0111",
                meta,
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
            ),
        )

    init_database(manager)
    contact_repo = CompanyContactRepository(manager)
    first_contacts = contact_repo.list_for_company("legacy-co-1")
    assert len(first_contacts) == 3

    by_name = {c.full_name: c for c in first_contacts}
    assert by_name["Alice Admin"].email == "alice@legacy.ca"
    assert by_name["Alice Admin"].phone == "514-555-0111"
    assert set(by_name["Alice Admin"].roles) == {
        ROLE_MAIN_CONTACT,
        ROLE_SUPERVISOR_TECH,
        ROLE_SUPERVISOR_PERMS,
        ROLE_VIP,
    }
    assert by_name["Marc Boss"].roles == (ROLE_SUPERVISOR_PERMS,)
    assert by_name["CEO Bob"].roles == (ROLE_VIP,)
    assert by_name["CEO Bob"].email == "bob@legacy.ca"

    # Legacy columns on m365_companies untouched
    row = conn.execute(
        "SELECT contact_name, contact_email, contact_phone, metadata_json FROM m365_companies WHERE company_id = 'legacy-co-1'"
    ).fetchone()
    assert row["contact_name"] == "Alice Admin"
    assert row["contact_email"] == "alice@legacy.ca"
    assert row["contact_phone"] == "514-555-0111"
    assert json.loads(row["metadata_json"])["authorized_approvers"].startswith("Alice Admin")

    # Re-running init_database is strictly idempotent (zero duplicate rows)
    init_database(manager)
    second_contacts = contact_repo.list_for_company("legacy-co-1")
    assert len(second_contacts) == 3
    manager.close()


def test_deleting_company_contact_preserves_historical_ticket_snapshot(tmp_path):
    manager = DatabaseManager(tmp_path / "delete_snapshot.db")
    init_database(manager)
    comp_repo = M365CompanyRepository(manager)
    comp_svc = CompanyService(comp_repo)
    scratch_svc = ScratchpadService(ScratchpadRepository(manager), ImageService(ImageRepository(manager)))

    co = comp_svc.create_company("Nordic Tech")
    ct = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Sophie Lavoie",
            email="sophie@nordic.ca",
            phone="418-555-0192",
            roles=(ROLE_MAIN_CONTACT,),
        )
    )
    t = scratch_svc.create_ticket("INC-900", "Nordic Tech", "Outlook crash")
    scratch_svc.save_ticket_contacts(
        t["id"],
        main_contact_id=ct.id,
        creator_same_as_main=True,
    )
    scratch_svc.archive_ticket(t["id"])

    assert comp_svc.delete_company_contact(ct.id) is True
    bundle = scratch_svc.get_ticket_contacts_bundle(t["id"])
    assert bundle.main_contact is not None
    assert bundle.main_contact.contact_id is None
    assert bundle.main_contact.full_name == "Sophie Lavoie"
    assert bundle.main_contact.email == "sophie@nordic.ca"
    assert bundle.main_contact.phone == "418-555-0192"
    manager.close()


# ---------------------------------------------------------------------------
# 3. Native Qt UI: Company Directory Overview, Edit Ticket Metadata, VIP & Mailto
# ---------------------------------------------------------------------------


def test_company_overview_hides_empty_fields_and_wires_quick_actions(isolated_env, qapp):
    win, _mgr, _scratch, comp_svc = isolated_env
    co = comp_svc.create_company(
        "Apex Medical",
        primary_domain="apexmed.ca",
        tenant_id="11111111-2222-4333-8444-555555555555",
    )
    # One person holding Supervisor 1 (Tech) + VIP with empty phone & notes
    ct = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Dr. Marc Cote",
            email="marc@apexmed.ca",
            phone="",
            job_title="Medical Director",
            notes="",
            roles=(ROLE_SUPERVISOR_TECH, ROLE_VIP),
        )
    )
    # Contact with NO email -> Copy & M365 buttons must NOT be created
    comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Front Desk",
            email="",
            phone="514-555-0144",
            roles=(ROLE_TICKET_CREATOR,),
        )
    )

    win.open_company_directory_page()
    win.company_directory_page.select_company_by_id(co["company_id"])
    qapp.processEvents()

    page = win.company_directory_page
    assert len(page._contact_cards) == 2

    # Role summary shows only populated roles (no Supervisor 2 (Permissions), no Main Contact)
    summary_roles = {
        lbl.property("roleId")
        for lbl in page.contacts_role_summary_widget.findChildren(QLabel)
    }
    assert summary_roles == {ROLE_TICKET_CREATOR, ROLE_SUPERVISOR_TECH, ROLE_VIP}

    # First card is pinned VIP Dr. Marc Cote (empty Phone and Notes NOT rendered)
    marc_card = page._contact_cards[0]
    field_objs = {lbl.objectName() for lbl in marc_card.findChildren(QLabel)}
    assert "lblContactField_Title" in field_objs
    assert "lblContactField_Email" in field_objs
    assert "lblContactField_Phone" not in field_objs
    assert "lblContactField_Notes" not in field_objs
    badge_roles = {
        lbl.property("roleId")
        for lbl in marc_card.findChildren(QLabel, "lblContactRoleBadge")
    }
    assert badge_roles == {ROLE_SUPERVISOR_TECH, ROLE_VIP}

    # Quick actions exist on Marc's card (Copy Email + M365)
    btn_copy = marc_card.findChild(QPushButton, "btnContactCopyEmail")
    btn_m365 = marc_card.findChild(QPushButton, "btnContactSendM365")
    assert btn_copy is not None and btn_m365 is not None
    btn_copy.click()
    assert QApplication.clipboard().text() == "marc@apexmed.ca"

    btn_m365.click()
    qapp.processEvents()
    assert win.m365_workspace.company_panel.target_upn.text() == "marc@apexmed.ca"

    # Front Desk card (no email) must NOT render Copy Email or M365 buttons
    desk_card = page._contact_cards[1]
    assert desk_card.findChild(QPushButton, "btnContactCopyEmail") is None
    assert desk_card.findChild(QPushButton, "btnContactSendM365") is None
    assert ct.id is not None


def test_edit_ticket_metadata_contacts_height_vip_badge_and_mailto(isolated_env, qapp):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    co = comp_svc.create_company(
        "Solstice Energy",
        primary_domain="solstice.ca",
        tenant_id="22222222-3333-4444-8555-666666666666",
    )
    vip_ceo = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Helene Roy",
            email="helene@solstice.ca",
            phone="",
            job_title="CEO",
            roles=(ROLE_SUPERVISOR_TECH, ROLE_VIP),
        )
    )
    assistant = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Paul Assistant",
            email="paul@solstice.ca",
            roles=(ROLE_TICKET_CREATOR,),
        )
    )

    tid = win.tab_widget.get_scratchpad_id_at(0)
    scratch_svc.update_metadata(tid, "INC-555", "Solstice Energy", "Boardroom VPN", company_id=co["company_id"])

    dlg = EditTicketDialog(
        ticket_number="INC-555",
        client_name="Solstice Energy",
        title="Boardroom VPN",
        parent=win,
        company_id=co["company_id"],
        company_service=comp_svc,
        ticket_id=tid,
        scratchpad_service=scratch_svc,
        on_send_to_m365=win._send_contact_email_to_m365,
    )
    try:
        # Must fit cleanly on 1280x720 screens
        assert dlg.sizeHint().height() <= 680

        # Auto-shown strip shows Supervisor 1 (Tech) + VIP, hides empty Supervisor 2 (Permissions)
        assert dlg.company_auto_contacts_card.isHidden() is False
        auto_roles = {
            lbl.property("roleId")
            for lbl in dlg.company_auto_contacts_card.findChildren(QLabel, "lblAutoContactRoleBadge")
        }
        assert auto_roles == {ROLE_SUPERVISOR_TECH, ROLE_VIP}
        assert ROLE_SUPERVISOR_PERMS not in auto_roles

        # Empty phone omitted in auto-contact details
        details_text = " ".join(
            lbl.text() for lbl in dlg.company_auto_contacts_card.findChildren(QLabel, "lblAutoContactDetails")
        )
        assert "Title: CEO" in details_text
        assert "helene@solstice.ca" in details_text
        assert "Phone:" not in details_text

        # Same as Main Contact collapses/expands Creator fields cleanly
        assert dlg.chk_creator_same_as_main.isChecked() is True
        assert dlg.creator_fields_widget.isHidden() is True
        dlg.chk_creator_same_as_main.setChecked(False)
        assert dlg.creator_fields_widget.isHidden() is False

        # Creator dropdown never includes "— None —"; Main Contact keeps it
        assert dlg.cmb_main_contact.findData(None) == 0
        assert dlg.cmb_creator_contact.findData(None) == -1
        assert "— None —" not in [
            dlg.cmb_creator_contact.itemText(i) for i in range(dlg.cmb_creator_contact.count())
        ]
        assert dlg.cmb_creator_contact.currentData() == -1  # defaults to Custom / One-off...
        first_creator_id = dlg.cmb_creator_contact.itemData(0)
        dlg.cmb_creator_contact.setCurrentIndex(0)
        assert dlg._creator_contact_id == first_creator_id
        assert bool(dlg.txt_creator_name.text().strip() or dlg.txt_creator_email.text().strip())

        # Pick VIP CEO as Main Contact & Assistant as distinct Creator
        dlg.cmb_main_contact.setCurrentIndex(dlg.cmb_main_contact.findData(vip_ceo.id))
        dlg.cmb_creator_contact.setCurrentIndex(dlg.cmb_creator_contact.findData(assistant.id))
        assert "⭐ VIP" in dlg.lbl_preview.text()

        # Quick actions update clipboard & M365 target
        dlg.btn_main_copy_email.click()
        assert QApplication.clipboard().text() == "helene@solstice.ca"
        dlg.btn_main_m365.click()
        assert win.m365_workspace.company_panel.target_upn.text() == "helene@solstice.ca"

        contacts_payload = dlg.get_contacts_data()
    finally:
        dlg.close()

    # Persist and verify live VIP badge on Main tab + status bar + rich tab tooltip
    scratch_svc.save_ticket_contacts(tid, **contacts_payload)
    win._refresh_open_ticket_metadata_from_db()
    win._on_editor_focused(tid)
    qapp.processEvents()
    assert "⭐ VIP" in win.tab_widget.tabText(0)
    assert win.lbl_vip_badge.isHidden() is False
    main_tip = win.tab_widget.tabToolTip(0)
    assert "Contacts:" in main_tip
    assert "Main Contact: Helene Roy (CEO • helene@solstice.ca) [⭐ VIP]" in main_tip
    assert "Ticket Creator: Paul Assistant (paul@solstice.ca)" in main_tip
    assert "Supervisor 1 (Tech), VIP ⭐: Helene Roy (CEO • helene@solstice.ca)" in main_tip

    # Tag and stopwatch updates must preserve the Contacts block
    win.tab_widget.set_tab_tag_labels(tid, ["M365"])
    win.tab_widget.update_tab_title(
        0, "INC-555", "Solstice Energy", "Boardroom VPN", elapsed_seconds=120
    )
    main_tip_after = win.tab_widget.tabToolTip(0)
    assert "Contacts:" in main_tip_after
    assert "Main Contact: Helene Roy" in main_tip_after
    assert "Ticket Creator: Paul Assistant" in main_tip_after
    assert "Troubleshooting Time: 2m" in main_tip_after
    assert "Tags: M365" in main_tip_after

    # SummaryFormatterDialog pre-fills To=helene@solstice.ca and CC=paul@solstice.ca
    ticket = scratch_svc.get_ticket(tid)
    sdlg = SummaryFormatterDialog(
        ticket=ticket,
        scratchpad_service=scratch_svc,
        company_service=comp_svc,
        default_lang="en",
    )
    try:
        assert sdlg.txt_mailto_to.text() == "helene@solstice.ca"
        assert sdlg.txt_mailto_cc.text() == "paul@solstice.ca"
        opened: list[str] = []
        assert sdlg._send_to_default_email(open_url_fn=lambda u: opened.append(u.toString()) or True) is True
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(opened[0]).query)
        assert opened[0].startswith("mailto:helene@solstice.ca?")
        assert qs["cc"][0] == "paul@solstice.ca"
    finally:
        sdlg.close()

    # Switching Main Contact to non-VIP clears badge immediately
    scratch_svc.save_ticket_contacts(tid, main_contact_id=assistant.id, creator_same_as_main=True)
    win._refresh_open_ticket_metadata_from_db()
    assert "⭐ VIP" not in win.tab_widget.tabText(0)
    assert win.lbl_vip_badge.isHidden() is True


# ---------------------------------------------------------------------------
# 4. Detached Window 1:1 Parity Test
# ---------------------------------------------------------------------------


def test_detached_window_1_to_1_contacts_vip_m365_and_mailto_parity(isolated_env, qapp, monkeypatch):
    win, _mgr, scratch_svc, comp_svc = isolated_env
    co = comp_svc.create_company(
        "Harbor Freight IT",
        primary_domain="harborit.ca",
        tenant_id="33333333-4444-4555-8666-777777777777",
    )
    vip = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Diane VIP",
            email="diane@harborit.ca",
            roles=(ROLE_SUPERVISOR_TECH, ROLE_VIP),
        )
    )
    non_vip = comp_svc.save_company_contact(
        CompanyContact(
            id=None,
            company_id=co["company_id"],
            full_name="Eric Staff",
            email="eric@harborit.ca",
            roles=(ROLE_TICKET_CREATOR,),
        )
    )

    tid = win.tab_widget.get_scratchpad_id_at(0)
    scratch_svc.update_metadata(tid, "INC-777", "Harbor Freight IT", "Exchange sync", company_id=co["company_id"])

    # Detach into DetachedTicketWindow
    det = win.detach_active_ticket(tid)
    assert det is not None
    det.show()
    qapp.processEvents()

    # 1. Detached Company Directory Overview shows contact card & M365 lazy init works
    det.open_company_directory_page()
    det.company_directory_page.select_company_by_id(co["company_id"])
    qapp.processEvents()
    assert len(det.company_directory_page._contact_cards) == 2
    m365_btn = det.company_directory_page._contact_cards[0].findChild(QPushButton, "btnContactSendM365")
    assert m365_btn is not None
    m365_btn.click()
    qapp.processEvents()
    assert det.m365_workspace is not None
    assert det.m365_workspace.company_panel.target_upn.text() == "diane@harborit.ca"
    det.close_company_directory_page()

    # 2. Detached Edit Ticket Metadata dialog: sizeHint <= 680, VIP + Creator saved & live badge updated
    def _fake_exec(dlg: EditTicketDialog) -> int:
        assert dlg.sizeHint().height() <= 680
        assert dlg.company_auto_contacts_card.isHidden() is False
        assert dlg.chk_creator_same_as_main.isChecked() is True
        assert dlg.cmb_creator_contact.findData(None) == -1
        assert dlg.cmb_main_contact.findData(None) == 0
        dlg.chk_creator_same_as_main.setChecked(False)
        dlg.cmb_main_contact.setCurrentIndex(dlg.cmb_main_contact.findData(vip.id))
        dlg.cmb_creator_contact.setCurrentIndex(dlg.cmb_creator_contact.findData(non_vip.id))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(EditTicketDialog, "exec", _fake_exec)
    det._edit_tab_metadata(det.tab_widget, 0)
    qapp.processEvents()

    assert "⭐ VIP" in det.tab_widget.tabText(0)
    assert det.lbl_vip_badge.isHidden() is False
    det_tip = det.tab_widget.tabToolTip(0)
    assert "Contacts:" in det_tip
    assert "Main Contact: Diane VIP (diane@harborit.ca) [⭐ VIP]" in det_tip
    assert "Ticket Creator: Eric Staff (eric@harborit.ca)" in det_tip
    assert "Supervisor 1 (Tech), VIP ⭐: Diane VIP (diane@harborit.ca)" in det_tip

    # 3. Summary Formatter opened from Detached Window pre-fills To & CC
    monkeypatch.setattr(SummaryFormatterDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    det._open_summary_formatter_dialog()
    sdlg = getattr(win, "_last_summary_formatter_dialog", None)
    assert sdlg is not None
    assert sdlg.txt_mailto_to.text() == "diane@harborit.ca"
    assert sdlg.txt_mailto_cc.text() == "eric@harborit.ca"

    # 4. Live sync: deleting VIP role via CompanyService refreshes Detached badge immediately
    comp_svc.save_company_contact(
        CompanyContact(
            id=vip.id,
            company_id=co["company_id"],
            full_name="Diane VIP",
            email="diane@harborit.ca",
            roles=(ROLE_SUPERVISOR_TECH,),
        )
    )
    qapp.processEvents()
    assert "⭐ VIP" not in det.tab_widget.tabText(0)
    assert det.lbl_vip_badge.isHidden() is True
    det_tip_after = det.tab_widget.tabToolTip(0)
    assert "Contacts:" in det_tip_after
    assert "[⭐ VIP]" not in det_tip_after
    assert "Supervisor 1 (Tech): Diane VIP (diane@harborit.ca)" in det_tip_after


def test_format_contacts_tooltip_lines_pure_helper():
    from src.core.contacts_model import (
        TicketContactRef,
        TicketContactsBundle,
        format_contacts_tooltip_lines,
    )

    # Empty bundle produces no lines
    assert format_contacts_tooltip_lines(None) == []
    assert (
        format_contacts_tooltip_lines(
            TicketContactsBundle(
                main_contact=None,
                ticket_creator=None,
                creator_same_as_main=True,
            )
        )
        == []
    )

    vip_sup = CompanyContact(
        id=1,
        company_id="c1",
        full_name="Alice VIP",
        email="alice@example.com",
        phone="",
        job_title="CTO",
        roles=(ROLE_SUPERVISOR_TECH, ROLE_SUPERVISOR_PERMS, ROLE_VIP),
    )
    sup2 = CompanyContact(
        id=2,
        company_id="c1",
        full_name="Bob Admin",
        email="bob@example.com",
        phone="555-0200",
        job_title="",
        roles=(ROLE_SUPERVISOR_PERMS,),
    )
    main_ref = TicketContactRef(
        contact_id=1,
        full_name="Alice VIP",
        email="alice@example.com",
        phone="",
        job_title="CTO",
        is_vip=True,
    )
    creator_ref = TicketContactRef(
        contact_id=None,
        full_name="Carl OneOff",
        email="carl@example.com",
        phone="555-0300",
    )

    # When creator_same_as_main=True, Ticket Creator is NOT duplicated
    same_lines = format_contacts_tooltip_lines(
        TicketContactsBundle(
            main_contact=main_ref,
            ticket_creator=main_ref,
            creator_same_as_main=True,
            supervisor_1_tech=(vip_sup,),
            supervisor_2_perms=(vip_sup, sup2),
            vip_contacts=(vip_sup,),
        )
    )
    assert same_lines[0] == "Contacts:"
    assert not any("Ticket Creator:" in ln for ln in same_lines)
    # Multi-role VIP appears once, before non-VIP supervisor, and empty phone is omitted
    company_lines = [ln for ln in same_lines if "Supervisor" in ln]
    assert len(company_lines) == 2
    assert company_lines[0] == "  • Supervisor 1 (Tech), Supervisor 2 (Permissions), VIP ⭐: Alice VIP (CTO • alice@example.com)"
    assert company_lines[1] == "  • Supervisor 2 (Permissions): Bob Admin (bob@example.com • 555-0200)"

    # When creator_same_as_main=False, distinct Ticket Creator is included
    diff_lines = format_contacts_tooltip_lines(
        TicketContactsBundle(
            main_contact=main_ref,
            ticket_creator=creator_ref,
            creator_same_as_main=False,
            vip_contacts=(vip_sup,),
        )
    )
    assert "  • Main Contact: Alice VIP (CTO • alice@example.com) [⭐ VIP]" in diff_lines
    assert "  • Ticket Creator: Carl OneOff (carl@example.com • 555-0300)" in diff_lines


# ---------------------------------------------------------------------------
# 5. Layer Integrity & Zero Blur AST Guardrail
# ---------------------------------------------------------------------------


def test_layer_integrity_and_no_blur_effect_in_core_and_ui():
    checked_paths = [
        Path("src/core/contacts_model.py"),
        Path("src/ui/dialogs/company_contact_dialog.py"),
        Path("src/ui/components/company_directory_page.py"),
        Path("src/ui/dialogs/edit_ticket_dialog.py"),
        Path("src/ui/dialogs/summary_formatter_dialog.py"),
        Path("src/ui/components/active_ticket_sidebar.py"),
        Path("src/ui/components/tab_widget.py"),
        Path("src/ui/components/window_chrome.py"),
        Path("src/ui/main_window.py"),
        Path("src/ui/detached_window.py"),
    ]
    sql_re = re.compile(
        r"\b(SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE)\b",
        re.IGNORECASE,
    )
    for path in checked_paths:
        src = path.read_text(encoding="utf-8")
        assert "QGraphicsBlurEffect" not in src, f"Forbidden QGraphicsBlurEffect in {path}"
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if len(node.value) >= 12 and sql_re.search(node.value):
                    raise AssertionError(f"Raw SQL string found in {path}: {node.value[:80]!r}")
