"""Offline mocked tests for 2-tab Quick-Tools AI, Company Match Strip, and Main+Detached parity."""

from __future__ import annotations

import ast
import base64
import json
import os
from pathlib import Path
import re
import time
import urllib.error

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
import pytest

from src.core.quick_tools_ai import (
    ALL_QUICK_TOOLS_ACTIONS,
    OLLAMA_QUICK_TOOLS_MODEL,
    OLLAMA_QUICK_TOOLS_NUM_CTX,
    extract_company_lookup_key,
    is_consumer_domain,
    strip_markdown_fences,
)
from src.services.ollama_client import OllamaClient, OllamaClientError
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.ui.dialogs import quick_tools_dialog as qtd_mod
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog, TechQuickToolsDialog
from test_ui_integration import main_window  # noqa: F401


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _pump_until(predicate, timeout_sec: float = 3.5) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    QCoreApplication.processEvents()
    assert predicate(), "Timed out waiting for async Quick-Tools worker"


def test_extract_company_lookup_key_and_fence_cleaner() -> None:
    assert extract_company_lookup_key("jane.doe@contoso.com") == ("domain", "contoso.com")
    assert extract_company_lookup_key("admin@alpine.onmicrosoft.com") == (
        "domain",
        "alpine.onmicrosoft.com",
    )
    assert extract_company_lookup_key("https://portal.contoso.com/login") == ("domain", "contoso.com")
    assert extract_company_lookup_key("https://www.fabrikam.ca/support") == ("domain", "fabrikam.ca")
    assert extract_company_lookup_key("https://mail.tailspin.io") == ("domain", "tailspin.io")
    assert extract_company_lookup_key("11111111-2222-4333-8444-555555555555") == (
        "tenant_id",
        "11111111-2222-4333-8444-555555555555",
    )
    assert extract_company_lookup_key("10.0.0.5") == (None, None)
    assert extract_company_lookup_key("INC-12345") == (None, None)
    assert extract_company_lookup_key("AADSTS50053") == (None, None)

    assert is_consumer_domain("gmail.com") is True
    assert is_consumer_domain("OUTLOOK.COM") is True
    assert is_consumer_domain("contoso.com") is False

    fenced = "<think>reasoning</think>\n```json\n{\"entities\": [], \"missing_info_hint\": \"ok\"}\n```"
    assert strip_markdown_fences(fenced) == '{"entities": [], "missing_info_hint": "ok"}'


def test_quick_tools_ai_service_contract_fences_normalization_and_errors() -> None:
    captured: list[dict] = []

    def _transport(req, timeout):
        url = req.full_url
        if url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": url, "timeout": timeout, "body": body})
        sys_p = body["messages"][0]["content"]
        if "missing triage details" in sys_p.lower():
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": '```json\n{"output_text": "Bonjour, pouvez-vous confirmer l\'heure de l\'erreur ? Merci.", "safety_note": ""}\n```'
                    }
                }
            )
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": '```json\n{"entities": [{"value": "AADSTS50053", "category": "Error Code", "role": "Error", "confidence": "high"}], "missing_info_hint": ""}\n```'
                }
            }
        )

    client = OllamaClient(model="ignored-model", transport=_transport)
    svc = QuickToolsAiService(client)

    online, status = svc.check_health(timeout_s=2.0)
    assert online is True
    assert "qwen3.5:4b" in status

    # Static prompt checks
    assert len(ALL_QUICK_TOOLS_ACTIONS) == 5
    for spec in ALL_QUICK_TOOLS_ACTIONS:
        assert "instead of guessing" in spec.system_prompt

    res = svc.classify_and_deep_extract("Line 1\u2029Line 2 AADSTS50053", [])
    assert res.entities[0].value == "AADSTS50053"
    req0 = captured[-1]
    assert req0["url"] == "http://127.0.0.1:11434/api/chat"
    assert "/v1" not in req0["url"]
    assert req0["body"]["model"] == OLLAMA_QUICK_TOOLS_MODEL == "qwen3.5:4b"
    assert req0["body"]["think"] is False
    assert req0["body"]["stream"] is False
    assert req0["body"]["options"]["num_ctx"] == OLLAMA_QUICK_TOOLS_NUM_CTX == 16384
    assert "Line 1\nLine 2" in req0["body"]["messages"][1]["content"]

    fu = svc.generate_missing_info_followup("User cannot sign in\u2029No timestamp.", language="FR-CA")
    assert "pouvez-vous" in fu.output_text
    assert captured[-1]["body"]["options"]["num_ctx"] == 16384

    # Malformed JSON raises OllamaClientError
    bad_client = OllamaClient(
        transport=lambda req, t: _FakeHTTPResponse({"message": {"content": "not valid json"}})
    )
    bad_svc = QuickToolsAiService(bad_client)
    with pytest.raises(OllamaClientError):
        bad_svc.explain_selected_item("AADSTS50053", "sign-in blocked")

    # Offline /api/tags returns clean tuple without raising
    off_client = OllamaClient(
        transport=lambda req, t: (_ for _ in ()).throw(urllib.error.URLError("refused"))
    )
    off_svc = QuickToolsAiService(off_client)
    off_ok, off_msg = off_svc.check_health(timeout_s=0.5)
    assert off_ok is False
    assert "offline" in off_msg.lower()


def test_offline_degradation_disables_only_ai_and_keeps_instant_tools_working(
    qapp: QApplication,
) -> None:
    def _offline_transport(req, timeout):
        raise urllib.error.URLError("Connection refused")

    svc = QuickToolsAiService(OllamaClient(transport=_offline_transport))
    dlg = QuickToolsDialog(
        note_text="User user@contoso.com on 10.2.3.4",
        ai_service=svc,
        auto_probe_ollama=True,
    )
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is False)
        assert "Offline" in dlg.lbl_ollama_status.text()
        for ai_btn in (
            dlg.btn_ai_classify,
            dlg.btn_scan_clipboard,
            dlg.btn_explain_selected,
            dlg.btn_gen_cmd,
            dlg.btn_gen_followup,
        ):
            assert ai_btn.isEnabled() is False

        # Instant regex & generators remain 100% functional
        assert dlg.entity_list.count() == 2
        assert len(dlg.txt_password.text()) >= 16
        assert len(dlg.txt_uuid.text()) == 36
        dlg.btn_gen_pw.click()
        dlg.btn_gen_uuid.click()
        assert len(dlg.txt_password.text()) >= 16
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_tab1_ai_classify_scan_clipboard_and_explain_selected(qapp: QApplication) -> None:
    captured_payloads: list[dict] = []

    def _transport(req, timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        captured_payloads.append(body)
        sys_p = body["messages"][0]["content"]
        if "pre-extracted regex entities" in body["messages"][1]["content"].lower():
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "entities": [
                                    {
                                        "value": "bob@contoso.com",
                                        "category": "UPN/Email",
                                        "role": "Affected User",
                                        "confidence": "high",
                                    },
                                    {
                                        "value": "phish@bad.example",
                                        "category": "UPN/Email",
                                        "role": "Suspicious Sender",
                                        "confidence": "high",
                                    },
                                    {
                                        "value": "AADSTS50053",
                                        "category": "Error Code",
                                        "role": "Error",
                                        "confidence": "high",
                                    },
                                    {
                                        "value": "SRV-MTL-02",
                                        "category": "Hostname",
                                        "role": "Device",
                                        "confidence": "medium",
                                    },
                                ],
                                "missing_info_hint": "Ask user for exact timestamp.",
                            }
                        )
                    }
                }
            )
        if "images" in body["messages"][1]:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Entra sign-in blocked due to Conditional Access.",
                                "error_codes": ["AADSTS53003"],
                                "upns_or_emails": ["alice@contoso.com"],
                                "hostnames": ["LAPTOP-09"],
                                "probable_cause": "Unmanaged device policy.",
                                "next_checks": ["Verify Intune compliance status."],
                            }
                        )
                    }
                }
            )
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "item": "AADSTS50053",
                            "meaning": "Account locked due to too many invalid sign-in attempts.",
                            "likely_causes": ["Brute force spray", "Cached wrong password"],
                            "suggested_m365_check": "Run User Sign-In Risk & Lockout Check",
                        }
                    )
                }
            }
        )

    assert TechQuickToolsDialog is QuickToolsDialog
    svc = QuickToolsAiService(OllamaClient(transport=_transport))
    inserted: list[str] = []
    cb = QApplication.clipboard()
    assert cb is not None
    cb.clear()

    dlg = QuickToolsDialog(
        note_text="bob@contoso.com reported email from phish@bad.example on SRV-MTL-02",
        on_insert_text=inserted.append,
        ai_service=svc,
        auto_probe_ollama=True,
    )
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is True)

        # 1. Empty clipboard guard
        dlg.btn_scan_clipboard.click()
        QCoreApplication.processEvents()
        assert "No image found in clipboard" in dlg.lbl_feedback.text()

        # 2. AI Classify & Deep Extract
        dlg.btn_ai_classify.click()
        _pump_until(lambda: "AADSTS50053" in dlg._entities.get("error_codes", []))
        items_text = [dlg.entity_list.item(i).text() for i in range(dlg.entity_list.count())]
        assert any("bob@contoso.com" in t and "[Affected User]" in t for t in items_text)
        assert any("phish@bad.example" in t and "[Suspicious Sender]" in t for t in items_text)
        assert any("SRV-MTL-02" in t for t in items_text)
        assert dlg.ai_result_panel.isVisibleTo(dlg) is True

        # 3. Scan Clipboard with synthetic QImage
        img = QImage(24, 24, QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.darkBlue)
        cb.setImage(img)
        dlg.btn_scan_clipboard.click()
        _pump_until(lambda: "alice@contoso.com" in dlg._entities.get("emails", []))
        assert "Conditional Access" in dlg.txt_ai_result.toPlainText()
        vision_req = [p for p in captured_payloads if "images" in p["messages"][1]][-1]
        assert vision_req["options"]["num_ctx"] == 16384
        raw_decoded = base64.b64decode(vision_req["messages"][1]["images"][0])
        assert raw_decoded.startswith(b"\x89PNG")

        # 4. Explain Selected
        for row in range(dlg.entity_list.count()):
            if "AADSTS50053" in dlg.entity_list.item(row).text():
                dlg.entity_list.setCurrentRow(row)
                break
        dlg.btn_explain_selected.click()
        _pump_until(lambda: "Account locked" in dlg.txt_ai_result.toPlainText())
        dlg.btn_insert_ai_result.click()
        assert inserted and "AADSTS50053" in inserted[-1]
    finally:
        cb.clear()
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_tab2_command_followup_and_single_step_undo_and_detached_parity(
    main_window,
    qapp: QApplication,
) -> None:
    captured: list[dict] = []

    def _transport(req, timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        user_msg = body["messages"][1]["content"]
        if "Target syntax:" in user_msg:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "output_text": "Get-MgUser -UserId 'det@contoso.com'",
                                "safety_note": "Read-only Graph query",
                            }
                        )
                    }
                }
            )
        if "French" in user_msg:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "output_text": "Bonjour, pouvez-vous confirmer votre poste ? Merci.",
                                "safety_note": "",
                            }
                        )
                    }
                }
            )
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "output_text": "Hello, could you confirm your device name? Thanks.",
                            "safety_note": "",
                        }
                    )
                }
            }
        )

    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText("MAIN WINDOW ONLY TEXT")

    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText("Detached note for det@contoso.com oid 22222222-3333-4444-8555-666666666666")
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    det_active = det_win.get_active_editor()
    assert det_active is not None
    det_active.setFocus()
    orig_det_text = det_active.toPlainText()

    # Patch DetachedTicketWindow's Ollama client builder cleanly
    mock_client = OllamaClient(transport=_transport)
    det_win._action_handlers["build_ollama_client"] = lambda: mock_client
    dlg = det_win._open_quick_tools(show_modal=False)
    try:
        _pump_until(lambda: dlg._ollama_online is True)
        # Verify QuickTools read Detached's text, NOT Main's text
        assert "det@contoso.com" in dlg._note_text
        assert "MAIN WINDOW ONLY TEXT" not in dlg._note_text

        # Tab 2 Read-Only Command reflects Tab 1 selected entity
        assert "det@contoso.com" in dlg.lbl_cmd_entity_chip.text()
        dlg.tabs.setCurrentIndex(1)
        dlg.cmb_cmd_target.setCurrentText("PowerShell")
        dlg.txt_cmd_goal.setText("Inspect user profile")
        dlg.btn_gen_cmd.click()
        _pump_until(lambda: "Get-MgUser" in dlg.txt_cmd_preview.toPlainText())
        assert "det@contoso.com" in captured[-1]["messages"][1]["content"]

        # Insert command into Detached editor and verify single-step Ctrl+Z undo
        dlg.btn_insert_cmd.click()
        QCoreApplication.processEvents()
        assert "Get-MgUser -UserId 'det@contoso.com'" in det_active.toPlainText()
        assert "Get-MgUser" not in main_ed.toPlainText()
        det_active.undo()
        QCoreApplication.processEvents()
        assert det_active.toPlainText() == orig_det_text

        # EN and FR-CA follow-up drafts + single-step undo
        dlg.cmb_followup_lang.setCurrentText("EN")
        dlg.btn_gen_followup.click()
        _pump_until(lambda: "could you confirm" in dlg.txt_followup_preview.toPlainText())

        dlg.cmb_followup_lang.setCurrentText("FR-CA")
        dlg.btn_gen_followup.click()
        _pump_until(lambda: "pouvez-vous" in dlg.txt_followup_preview.toPlainText())

        dlg.btn_insert_followup.click()
        QCoreApplication.processEvents()
        assert "pouvez-vous" in det_active.toPlainText()
        det_active.undo()
        QCoreApplication.processEvents()
        assert det_active.toPlainText() == orig_det_text

        # Send UPN/GUID routes to DetachedTicketWindow's M365 Workspace (not Main's)
        dlg.btn_send_m365.click()
        QCoreApplication.processEvents()
        assert det_win.m365_workspace is not None
        assert det_win.m365_workspace.company_panel.target_upn.text() == "det@contoso.com"
        assert (
            det_win.m365_workspace.company_panel.target_object_id.text()
            == "22222222-3333-4444-8555-666666666666"
        )
        assert not main_window.is_m365_workspace
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_inline_company_match_strip_main_and_detached_parity(
    main_window,
    qapp: QApplication,
    monkeypatch,
) -> None:
    main_window.show()
    QCoreApplication.processEvents()
    comp_svc = main_window.company_service
    assert comp_svc is not None

    known = comp_svc.create_company(
        "Alpine Ski Resort",
        primary_domain="alpine.example",
        tenant_id="99999999-aaaa-4bbb-8ccc-dddddddddddd",
        is_vip=True,
    )

    # 1. Main Window: Known company + Consumer domain + Unknown business domain (+ Add Company)
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText(
        "Users: client@alpine.example, personal@gmail.com, ops@newclient.ca"
    )
    dlg_main = QuickToolsDialog(
        note_text=main_ed.toPlainText(),
        company_service=comp_svc,
        on_assign_company=main_window._assign_company_to_active_ticket,
        on_open_company_directory=main_window._open_company_directory_for_company,
        on_open_m365_company=main_window._open_m365_for_company,
        ai_service=None,  # Explicitly offline
        parent=main_window,
    )
    try:
        dlg_main.show()
        QCoreApplication.processEvents()
        assert dlg_main.company_strip.isVisibleTo(dlg_main) is True
        assert "Alpine Ski Resort" in dlg_main.lbl_company_match.text()
        assert "VIP" in dlg_main.lbl_company_match.text()
        assert dlg_main.btn_assign_company.isVisibleTo(dlg_main) is True

        # Assign to Main Window's active ticket
        dlg_main.btn_assign_company.click()
        QCoreApplication.processEvents()
        t_main = main_window.scratchpad_service.get_ticket(main_ed.scratchpad_id)
        assert t_main["client_name"] == "Alpine Ski Resort"
        assert "Alpine Ski Resort" in main_window.lbl_active_info.text()

        # Select consumer domain (gmail.com) -> skipped without Add button
        for i in range(dlg_main.entity_list.count()):
            if "personal@gmail.com" in dlg_main.entity_list.item(i).text():
                dlg_main.entity_list.setCurrentRow(i)
                break
        QCoreApplication.processEvents()
        assert "skipped" in dlg_main.lbl_company_match.text().lower()
        assert dlg_main.btn_add_company.isVisibleTo(dlg_main) is False

        # Select unknown business domain (newclient.ca) -> + Add Company pre-fills primary_domain
        for i in range(dlg_main.entity_list.count()):
            if "ops@newclient.ca" in dlg_main.entity_list.item(i).text():
                dlg_main.entity_list.setCurrentRow(i)
                break
        QCoreApplication.processEvents()
        assert "Not in Directory: newclient.ca" in dlg_main.lbl_company_match.text()
        assert dlg_main.btn_add_company.isVisibleTo(dlg_main) is True

        captured_prefill: dict[str, str] = {}

        def _fake_add_exec(self_add):
            captured_prefill["domain"] = self_add.txt_primary_domain.text()
            self_add.txt_name.setText("New Client Inc")
            self_add._on_save()
            return 1

        monkeypatch.setattr(qtd_mod.QuickAddCompanyDialog, "exec", _fake_add_exec)
        dlg_main.btn_add_company.click()
        QCoreApplication.processEvents()
        assert captured_prefill["domain"] == "newclient.ca"
        assert "Matched: New Client Inc" in dlg_main.lbl_company_match.text()
    finally:
        dlg_main.close()
        dlg_main.deleteLater()
        QCoreApplication.processEvents()

    # 2. Detached Window: Assign to Ticket updates Detached ticket ONLY, not Main
    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText(f"Ticket for tenant {known['tenant_id']}")
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    dlg_det = QuickToolsDialog(
        note_text=det_ed.toPlainText(),
        company_service=comp_svc,
        on_assign_company=det_win._assign_company_to_active_ticket,
        on_open_company_directory=det_win._open_company_directory_for_company,
        on_open_m365_company=det_win._open_m365_for_company,
        ai_service=None,
        parent=det_win,
    )
    try:
        dlg_det.show()
        QCoreApplication.processEvents()
        assert "Alpine Ski Resort" in dlg_det.lbl_company_match.text()
        dlg_det.btn_assign_company.click()
        QCoreApplication.processEvents()
        t_det = det_win.scratchpad_service.get_ticket(det_ed.scratchpad_id)
        assert t_det["client_name"] == "Alpine Ski Resort"
        assert "Alpine Ski Resort" in det_win.lbl_active_info.text()
    finally:
        dlg_det.close()
        dlg_det.deleteLater()
        QCoreApplication.processEvents()


def test_ast_integrity_quick_tools_boundaries() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\s+\w+\s*(?:\(|VALUES|SELECT)|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    no_sqlite_targets = (
        "src/core/quick_tools_ai.py",
        "src/services/quick_tools_ai_service.py",
        "src/ui/dialogs/quick_tools_dialog.py",
        "src/ui/dialogs/edit_ticket_dialog.py",
        "src/ui/dialogs/ollama_preview_dialog.py",
        "src/ui/dialogs/settings_dialog.py",
        "src/ui/dialogs/add_template_dialog.py",
        "src/ui/dialogs/summary_formatter_dialog.py",
        "src/ui/dialogs/command_palette_dialog.py",
        "src/ui/dialogs/pii_scrubber_dialog.py",
    )
    no_pyside_targets = {
        "src/core/quick_tools_ai.py",
        "src/services/quick_tools_ai_service.py",
    }

    for rel in no_sqlite_targets:
        source = (root / rel).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", rel
                    if rel in no_pyside_targets:
                        assert not alias.name.startswith("PySide6"), rel
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3"), rel
                if rel in no_pyside_targets:
                    assert not node.module.startswith("PySide6"), rel
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), rel


@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_OLLAMA") != "1",
    reason="Live Ollama smoke test skipped by default; set RUN_LIVE_OLLAMA=1 to run",
)
def test_live_ollama_quick_tools_smoke() -> None:
    svc = QuickToolsAiService(OllamaClient(model=OLLAMA_QUICK_TOOLS_MODEL))
    ok, _ = svc.check_health(timeout_s=2.0)
    if not ok:
        pytest.skip("Local Ollama server not running")
    res = svc.explain_selected_item("AADSTS50053", "User locked out on sign-in.")
    assert res.item and res.meaning
