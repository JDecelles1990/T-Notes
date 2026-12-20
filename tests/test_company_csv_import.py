"""Tests for MSP Company CSV bulk importer, dry-run diff planner, portable exporter, and UI parity."""

from __future__ import annotations

import ast
import csv
from pathlib import Path
import re

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog

from src.core.company_csv_importer import (
    CANONICAL_EXPORT_COLUMNS,
    export_companies_to_csv,
    is_secret_header,
    parse_company_csv_bytes,
    plan_company_csv_import,
)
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
from src.ui.dialogs.company_csv_import_dialog import CompanyCsvImportDialog
from src.ui.main_window import TechPadMainWindow


@pytest.fixture
def isolated_env(qapp, tmp_path):
    db_file = tmp_path / "company_csv_test.db"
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
    yield win, manager, scratch_service, win.company_service
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


def _make_service(tmp_path, db_name: str = "svc.db"):
    manager = DatabaseManager(tmp_path / db_name)
    init_database(manager)
    repo = M365CompanyRepository(manager)
    m365_dir = PersistentCompanyDirectory(repo, fallback_to_synthetic=True)
    svc = CompanyService(repo, m365_directory=m365_dir)
    return manager, repo, m365_dir, svc


# ---------------------------------------------------------------------------
# 1. Pure-Python CSV Parsing, Auto-Mapping & Secret Blocking
# ---------------------------------------------------------------------------


def test_parse_cipp_ninjarmm_and_quebec_cp1252_semicolon_csv():
    # CIPP preset
    cipp_csv = (
        "DisplayName,CustomerId,DefaultDomainName,InitialDomainName,CIPP\n"
        "Contoso MSP,11111111-1111-4111-8111-111111111111,contoso.com,contoso.onmicrosoft.com,contoso-cipp\n"
    ).encode("utf-8-sig")
    parsed_cipp = parse_company_csv_bytes(cipp_csv)
    assert parsed_cipp.detected_preset == "CIPP"
    assert parsed_cipp.encoding == "utf-8-sig"
    assert parsed_cipp.delimiter == ","
    assert parsed_cipp.suggested_mapping["name"] == "DisplayName"
    assert parsed_cipp.suggested_mapping["tenant_id"] == "CustomerId"
    assert parsed_cipp.suggested_mapping["primary_domain"] == "DefaultDomainName"
    assert parsed_cipp.suggested_mapping["onmicrosoft_domain"] == "InitialDomainName"

    # NinjaRMM preset
    ninja_csv = (
        "Organization Name,Organization ID,Domain,VIP,Language\n"
        "Alpine Ski House,NINJA-42,alpineski.ca,yes,english\n"
    ).encode("utf-8")
    parsed_ninja = parse_company_csv_bytes(ninja_csv)
    assert parsed_ninja.detected_preset == "NinjaRMM"
    assert parsed_ninja.suggested_mapping["name"] == "Organization Name"
    assert parsed_ninja.suggested_mapping["ninja_org"] == "Organization ID"
    assert parsed_ninja.suggested_mapping["primary_domain"] == "Domain"
    assert parsed_ninja.suggested_mapping["is_vip"] == "VIP"

    # Semicolon-delimited cp1252 Quebec French CSV
    quebec_text = (
        "Client Name;Key;Langue;Primary Domain;VIP;Notes\n"
        "Clinique Santé Montréal;CSM;fr;sante-mtl.ca;oui;Accès VPN FortiClient requis\n"
        "Équipements Côte-Sud;ECS;bilingue;cotesud.qc.ca;non;Serveur local DC01\n"
    )
    parsed_qc = parse_company_csv_bytes(quebec_text.encode("cp1252"))
    assert parsed_qc.encoding == "cp1252"
    assert parsed_qc.delimiter == ";"
    assert parsed_qc.suggested_mapping["shortcode"] == "Key"
    assert len(parsed_qc.rows) == 2
    assert parsed_qc.rows[0]["Client Name"] == "Clinique Santé Montréal"
    assert parsed_qc.rows[1]["Client Name"] == "Équipements Côte-Sud"

    plan = plan_company_csv_import(parsed_qc, [])
    assert len(plan.to_create) == 2
    assert plan.to_create[0].display_name == "Clinique Santé Montréal"
    assert plan.to_create[0].shortcode == "CSM"
    assert plan.to_create[0].language == "FR-CA"
    assert plan.to_create[0].is_vip is True
    assert plan.to_create[1].language == "Bilingual"
    assert plan.to_create[1].is_vip is False


def test_secret_columns_are_blocked_and_never_stored(tmp_path):
    assert is_secret_header("key") is False
    assert is_secret_header("keeper_folder_ref") is False
    for col in CANONICAL_EXPORT_COLUMNS:
        assert is_secret_header(col) is False

    for bad in ("password", "passwd", "secret", "token", "api_key", "mfa_secret", "seed", "credential", "private_key"):
        assert is_secret_header(bad) is True

    raw_csv = (
        "Name,Primary Domain,password,api_key,mfa_secret,token,private_key,Keeper Folder Ref\n"
        "Secure Corp,securecorp.com,Hunter2!,sk-live-999,JBSWY3DPEHPK3PXP,eyJhbG,-----BEGIN,MSP/Secure\n"
    ).encode("utf-8")

    parsed = parse_company_csv_bytes(raw_csv)
    assert set(parsed.blocked_secret_columns) == {"password", "api_key", "mfa_secret", "token", "private_key"}
    for row in parsed.rows:
        for secret_col in parsed.blocked_secret_columns:
            assert secret_col not in row

    # Even if a caller passes a manual mapping trying to route a secret column into notes, planner rejects it
    sneaky_mapping = dict(parsed.suggested_mapping)
    sneaky_mapping["notes"] = "password"
    sneaky_mapping["vpn_info"] = "mfa_secret"

    manager, _repo, _m365_dir, svc = _make_service(tmp_path)
    try:
        plan = plan_company_csv_import(parsed, svc.list_companies(), mapping=sneaky_mapping)
        assert len(plan.to_create) == 1
        assert plan.to_create[0].notes == ""
        assert "vpn_info" not in plan.to_create[0].metadata

        summary = svc.apply_csv_import_plan(plan)
        assert summary == {"created": 1, "updated": 0, "skipped": 0}
        saved = svc.get_company_by_name("Secure Corp")
        assert saved is not None
        assert saved["notes"] == ""
        assert saved["metadata"].get("keeper_folder_ref") == "MSP/Secure"
        assert "Hunter2!" not in saved["metadata_json"]
        assert "sk-live-999" not in saved["metadata_json"]
        assert "JBSWY3DPEHPK3PXP" not in saved["metadata_json"]
    finally:
        manager.close()


# ---------------------------------------------------------------------------
# 2. Merge Policy, Skip Policy, Deduplication & Atomic Batch Upsert (175+ rows)
# ---------------------------------------------------------------------------


def test_merge_non_empty_preserves_notes_while_skip_existing_leaves_untouched(tmp_path):
    manager, _repo, _m365_dir, svc = _make_service(tmp_path)
    try:
        existing = svc.create_company(
            "Existing Client",
            shortcode="EX",
            notes="Custom T-Notes firewall note — DO NOT OVERWRITE",
            metadata={"vpn_info": "FortiGate existing"},
        )

        raw_csv = (
            "Name,Tenant ID,Primary Domain,Notes,VPN Info,Backup Platform\n"
            "Existing Client,22222222-2222-4222-8222-222222222222,existing.com,CSV generic note,Cisco AnyConnect,Cove Backup\n"
            "Existing Client,22222222-2222-4222-8222-222222222222,existing.com,Dup row,,\n"
            ",33333333-3333-4333-8333-333333333333,noname.com,,,\n"
            "Bad Tenant Co,not-a-guid,badtenant.com,,,\n"
            "Brand New Client,44444444-4444-4444-8444-444444444444,brandnew.com,Fresh note,,Veeam\n"
        ).encode("utf-8")

        parsed = parse_company_csv_bytes(raw_csv)

        # Policy 1: skip_existing
        skip_plan = plan_company_csv_import(parsed, svc.list_companies(), policy="skip_existing")
        assert len(skip_plan.to_create) == 1
        assert len(skip_plan.to_update) == 0
        assert len(skip_plan.skipped_rows) == 4

        # Policy 2: merge_non_empty (default)
        merge_plan = plan_company_csv_import(parsed, svc.list_companies(), policy="merge_non_empty")
        assert len(merge_plan.to_create) == 1
        assert len(merge_plan.to_update) == 1
        assert len(merge_plan.skipped_rows) == 3

        upd = merge_plan.to_update[0]
        assert upd.company_id == existing["company_id"]
        assert "tenant_id" in upd.field_updates
        assert "primary_domain" in upd.field_updates
        assert "notes" not in upd.field_updates  # Preserved!
        assert "vpn_info" not in upd.metadata_updates  # Preserved!
        assert upd.metadata_updates["backup_platform"] == "Cove Backup"

        summary = svc.apply_csv_import_plan(merge_plan)
        assert summary == {"created": 1, "updated": 1, "skipped": 3}

        reloaded = svc.get_company(existing["company_id"])
        assert reloaded is not None
        assert reloaded["tenant_id"] == "22222222-2222-4222-8222-222222222222"
        assert reloaded["primary_domain"] == "existing.com"
        assert reloaded["notes"] == "Custom T-Notes firewall note — DO NOT OVERWRITE"
        assert reloaded["metadata"]["vpn_info"] == "FortiGate existing"
        assert reloaded["metadata"]["backup_platform"] == "Cove Backup"
    finally:
        manager.close()


def test_atomic_batch_import_175_rows_and_rollback_on_error(isolated_env, qapp):
    win, _mgr, _scratch_svc, company_service = isolated_env

    # Build 175 synthetic MSP client rows
    lines = ["Name,Shortcode,Language,Primary Domain,Tenant ID,VIP,NinjaRMM Org"]
    for idx in range(1, 176):
        tid = f"{idx:08x}-0000-4000-8000-{idx:012x}"
        vip = "oui" if idx % 10 == 0 else "non"
        lang = "FR-CA" if idx % 2 == 0 else "EN-CA"
        lines.append(f"Client Montréal {idx:03d},C{idx:03d},{lang},client{idx:03d}.ca,{tid},{vip},Ninja-{idx:03d}")

    parsed = parse_company_csv_bytes("\n".join(lines).encode("utf-8"))
    plan = plan_company_csv_import(parsed, company_service.list_companies())
    assert len(plan.to_create) == 175

    # Verify rollback if batch_upsert raises mid-flight
    orig_exec = company_service.repo.batch_upsert_msp_companies

    def _boom(_rows):
        raise RuntimeError("Simulated SQLite batch failure")

    company_service.repo.batch_upsert_msp_companies = _boom
    with pytest.raises(RuntimeError, match="Simulated"):
        company_service.apply_csv_import_plan(plan)
    assert company_service.list_companies() == []
    company_service.repo.batch_upsert_msp_companies = orig_exec

    # Verify single refresh signal broadcast on atomic apply
    notify_calls = []
    company_service.add_listener(lambda: notify_calls.append(1))
    summary = company_service.apply_csv_import_plan(plan)
    qapp.processEvents()

    assert summary == {"created": 175, "updated": 0, "skipped": 0}
    assert len(notify_calls) == 1
    assert len(company_service.list_companies()) == 175
    assert win.company_directory_page.list_companies.count() == 175

    combo_items = [
        win.m365_workspace.company_panel.company_combo.itemText(i)
        for i in range(win.m365_workspace.company_panel.company_combo.count())
    ]
    assert any("Client Montréal 001" in item for item in combo_items)
    assert any("Client Montréal 175" in item for item in combo_items)


# ---------------------------------------------------------------------------
# 3. Portable CSV Backup Export & Lossless Round-Trip
# ---------------------------------------------------------------------------


def test_export_companies_to_csv_bom_and_lossless_roundtrip(tmp_path):
    mgr1, _r1, _m1, svc1 = _make_service(tmp_path, "src.db")
    mgr2, _r2, _m2, svc2 = _make_service(tmp_path, "dst.db")
    try:
        svc1.create_company(
            "Clinique Santé Montréal",
            shortcode="CSM",
            language="FR-CA",
            primary_domain="sante-mtl.ca",
            onmicrosoft_domain="santemtl.onmicrosoft.com",
            tenant_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            identity_mode="Hybrid AD Sync",
            contact_name="Marie Tremblay",
            contact_email="marie@sante-mtl.ca",
            contact_phone="514-555-0101",
            notes="Accès VPN requis — Bell Fibre",
            is_vip=True,
            metadata={
                "ninja_org": "Ninja CSM",
                "halopsa_id": "HALO-99",
                "cipp_ref": "csm-cipp",
                "keeper_folder_ref": "Clients/CSM",
                "vpn_info": "FortiClient -> vpn.sante-mtl.ca",
                "onprem_servers": "DC01, SQL01",
                "firewall_isp": "FortiGate 60F",
                "backup_platform": "Cove + Veeam",
                "licensing_summary": "M365 BP (40)",
                "defender_ca_notes": "Duo MFA enforced",
                "authorized_approvers": "Marie Tremblay",
                "vip_users": "Dr. Gagnon",
                "escalation_rules": "Call Marie first",
            },
        )
        svc1.create_company(
            "Équipements Côte-Sud",
            shortcode="ECS",
            language="Bilingual",
            is_vip=False,
            notes="Standard client",
        )

        export_path = tmp_path / "backup.csv"
        exported_count = export_companies_to_csv(svc1.list_companies(), export_path)
        assert exported_count == 2

        raw_bytes = export_path.read_bytes()
        assert raw_bytes.startswith(b"\xef\xbb\xbf")

        with export_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            assert tuple(reader.fieldnames or ()) == CANONICAL_EXPORT_COLUMNS
            for col in reader.fieldnames or ():
                assert not is_secret_header(col)
            rows = list(reader)
            assert rows[0]["name"] == "Clinique Santé Montréal"
            assert rows[0]["is_vip"] == "true"
            assert rows[1]["is_vip"] == "false"

        # Lossless re-import into fresh DB with zero manual remapping
        parsed_back = parse_company_csv_bytes(raw_bytes)
        assert parsed_back.detected_preset == "T-Notes"
        plan = plan_company_csv_import(parsed_back, svc2.list_companies())
        assert len(plan.to_create) == 2
        assert svc2.apply_csv_import_plan(plan) == {"created": 2, "updated": 0, "skipped": 0}

        restored = svc2.get_company_by_name("Clinique Santé Montréal")
        assert restored is not None
        assert restored["is_vip"] is True
        assert restored["language"] == "FR-CA"
        assert restored["onmicrosoft_domain"] == "santemtl.onmicrosoft.com"
        assert restored["identity_mode"] == "Hybrid AD Sync"
        assert restored["notes"] == "Accès VPN requis — Bell Fibre"
        assert restored["metadata"]["vpn_info"] == "FortiClient -> vpn.sante-mtl.ca"
        assert restored["metadata"]["keeper_folder_ref"] == "Clients/CSM"
        assert restored["metadata"]["escalation_rules"] == "Call Marie first"
    finally:
        mgr1.close()
        mgr2.close()


# ---------------------------------------------------------------------------
# 4. CompanyDirectoryPage Import/Export UI, Filtered Export & Detached Parity
# ---------------------------------------------------------------------------


def test_directory_page_import_dialog_filtered_export_and_detached_parity(isolated_env, qapp, tmp_path, monkeypatch):
    win, _mgr, _scratch, company_service = isolated_env
    win.resize(1120, 760)
    win.show()
    qapp.processEvents()

    company_service.create_company(
        "VIP Cloud Co",
        primary_domain="vipcloud.ca",
        tenant_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        is_vip=True,
    )
    company_service.create_company("Standard Local Co", is_vip=False)

    win.btn_companies.click()
    qapp.processEvents()
    page = win.company_directory_page

    # Top-bar buttons present and visible even in <750px portrait layout
    assert page.btn_import_csv.text() == "📥 Import CSV"
    assert page.btn_export_csv.text() == "📤 Export CSV"
    win.resize(680, 620)
    qapp.processEvents()
    assert page.btn_import_csv.isVisible() is True
    assert page.btn_export_csv.isVisible() is True
    assert page.btn_import_csv.text() == "📥 Import CSV"
    win.resize(1120, 760)
    qapp.processEvents()

    # No filter active -> Export Filtered is disabled
    page._update_export_menu_actions()
    assert page.act_export_all.isEnabled() is True
    assert "Export All Companies (2)" in page.act_export_all.text()
    assert page.act_export_filtered.isEnabled() is False

    # Activate VIP filter -> Export Filtered is enabled and exports only VIP row
    page.btn_filter_vip.click()
    qapp.processEvents()
    assert page.act_export_filtered.isEnabled() is True
    assert "Export Current Filtered View (1)" in page.act_export_filtered.text()

    captured_suggestions: list[str] = []
    vip_out = tmp_path / "vip_only.csv"
    all_out = tmp_path / "all_companies.csv"

    def _fake_save_vip(_parent, _title, suggested, _filter):
        captured_suggestions.append(Path(suggested).name)
        return str(vip_out), "CSV Files (*.csv)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(_fake_save_vip))
    page.act_export_filtered.trigger()
    qapp.processEvents()
    assert vip_out.exists()
    assert "T-Notes_Companies_VIP_" in captured_suggestions[-1]
    assert len(parse_company_csv_bytes(vip_out.read_bytes()).rows) == 1
    assert parse_company_csv_bytes(vip_out.read_bytes()).rows[0]["name"] == "VIP Cloud Co"

    def _fake_save_all(_parent, _title, suggested, _filter):
        captured_suggestions.append(Path(suggested).name)
        return str(all_out), "CSV Files (*.csv)"

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(_fake_save_all))
    page.act_export_all.trigger()
    qapp.processEvents()
    assert all_out.exists()
    assert len(parse_company_csv_bytes(all_out.read_bytes()).rows) == 2

    page.btn_filter_all.click()
    qapp.processEvents()

    # Test CompanyCsvImportDialog interactive flow
    csv_file = tmp_path / "import_test.csv"
    csv_file.write_bytes(
        (
            "Company Name,Domain,Tenant ID,password\n"
            "Imported Via UI Co,importedui.ca,cccccccc-cccc-4ccc-8ccc-cccccccccccc,secret123\n"
            "VIP Cloud Co,vipcloud.ca,bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb,secret456\n"
        ).encode("utf-8")
    )

    dlg = CompanyCsvImportDialog(company_service, parent=page)
    dlg.show()
    qapp.processEvents()
    assert dlg.btn_confirm.isEnabled() is False
    assert dlg.load_csv_file(csv_file) is True
    qapp.processEvents()
    assert dlg.lbl_secret_notice.isVisible() is True
    assert "password" in dlg.lbl_secret_notice.text()
    assert "Create: 1 | Merge: 0 | Skip: 1" in dlg.lbl_summary.text()
    assert dlg.btn_confirm.isEnabled() is True

    # Toggling policy keeps 1 create, 1 skip
    dlg.rb_skip.setChecked(True)
    qapp.processEvents()
    assert "Skip: 1" in dlg.lbl_summary.text()
    dlg.rb_merge.setChecked(True)
    qapp.processEvents()

    dlg._on_confirm_clicked()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.import_summary == {"created": 1, "updated": 0, "skipped": 1}
    dlg.deleteLater()

    # Verify DetachedTicketWindow parity
    win.btn_companies.click()
    qapp.processEvents()
    detached = win.detach_active_ticket()
    qapp.processEvents()
    assert detached is not None
    detached.btn_companies.click()
    qapp.processEvents()
    det_page = detached.company_directory_page
    assert det_page.btn_import_csv.text() == "📥 Import CSV"
    assert det_page.btn_export_csv.text() == "📤 Export CSV"
    assert det_page.list_companies.count() == 3
    assert hasattr(det_page, "act_export_all") and hasattr(det_page, "act_export_filtered")


# ---------------------------------------------------------------------------
# 5. Architectural AST / Zero-SQL Audit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/company_csv_importer.py",
        "src/ui/dialogs/company_csv_import_dialog.py",
        "src/ui/components/company_directory_page.py",
    ],
)
def test_csv_importer_modules_contain_zero_sqlite3_or_raw_sql(rel_path):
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
