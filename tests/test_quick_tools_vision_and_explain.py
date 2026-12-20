"""Offline mocked tests for 📸 Scan Clipboard (Vision OCR), 🔍 Explain Selected, and Detached parity."""

from __future__ import annotations

import ast
import base64
import json
from pathlib import Path
import re
import time

from PySide6.QtCore import QByteArray, QCoreApplication, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
import pytest

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_NUM_CTX,
    OLLAMA_ACTION_REGISTRY,
    ClipboardVisionTriageResult,
    SelectedEntityExplainResult,
    extract_surrounding_context,
    format_explain_note,
    format_vision_triage_note,
    get_action_spec,
    merge_vision_entities,
)
from src.services.ollama_action_service import (
    explain_selected_entity,
    load_verified_m365_catalog_hints,
    scan_clipboard_image,
)
from src.services.ollama_client import OllamaClient, OllamaClientError
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.ui.dialogs.quick_tools_dialog import (
    MAX_CLIPBOARD_IMAGE_EDGE,
    QuickToolsDialog,
    TechQuickToolsDialog,
    encode_clipboard_image_png,
)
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


def test_registry_specs_pure_helpers_and_downscaling(qapp: QApplication) -> None:
    vis_spec = get_action_spec("quick_tools_scan_clipboard_vision")
    exp_spec = get_action_spec("quick_tools_explain_selected")
    assert vis_spec is OLLAMA_ACTION_REGISTRY["quick_tools_scan_clipboard_vision"]
    assert exp_spec is OLLAMA_ACTION_REGISTRY["quick_tools_explain_selected"]
    assert vis_spec.num_ctx == DEFAULT_OLLAMA_NUM_CTX == 16384
    assert exp_spec.num_ctx == DEFAULT_OLLAMA_NUM_CTX == 16384
    assert vis_spec.temperature == 0.0 and exp_spec.temperature == 0.0
    assert (
        "If the image is blurry, cropped, or not an IT error/screen, state what is "
        "missing or unreadable in summary instead of guessing."
    ) in vis_spec.system_prompt
    assert (
        "If the selected item lacks enough context to diagnose reliably, explain what "
        "is missing in missing_info_hint instead of guessing."
    ) in exp_spec.system_prompt

    # Surrounding context normalization (\u2029 -> \n) + match window + fallback
    prefix = "A" * 600
    suffix = "B" * 600
    note = f"{prefix}\u2029Failure code AADSTS50076 on laptop\u2029{suffix}"
    ctx = extract_surrounding_context(note, "aadsts50076", window_chars=50)
    assert "\u2029" not in ctx
    assert "Failure code AADSTS50076 on laptop" in ctx
    assert len(ctx) < 200

    fallback_ctx = extract_surrounding_context("X" * 1500, "not-present")
    assert len(fallback_ctx) == 1000

    # Vision entity merge deduplicates cleanly and keeps raw values clean
    merged = merge_vision_entities(
        [{"category": "UPN/Email", "value": "alice@contoso.com", "role": "Affected User"}],
        ClipboardVisionTriageResult(
            summary="MFA prompt blocked.",
            error_codes=["AADSTS50076", "aadsts50076"],
            upns_or_emails=["ALICE@contoso.com", "bob@contoso.com"],
            hostnames=["WS-MTL-07"],
            probable_cause="MFA registration required.",
            next_checks=["Check user MFA methods"],
        ),
    )
    assert [m["value"] for m in merged] == [
        "alice@contoso.com",
        "AADSTS50076",
        "bob@contoso.com",
        "WS-MTL-07",
    ]
    assert merged[1]["role"] == "Clipboard OCR"
    assert "[Clipboard OCR]" not in merged[1]["value"]
    assert "Summary: MFA prompt blocked." in format_vision_triage_note(
        ClipboardVisionTriageResult(summary="MFA prompt blocked.")
    )
    assert "Item: AADSTS50076" in format_explain_note(
        SelectedEntityExplainResult(item="AADSTS50076", meaning="MFA required")
    )

    # Oversized QImage downscales cleanly to <= 1600px longest edge
    big = QImage(3200, 1800, QImage.Format.Format_RGB32)
    big.fill(Qt.GlobalColor.darkCyan)
    png_bytes = encode_clipboard_image_png(big, max_edge=MAX_CLIPBOARD_IMAGE_EDGE)
    assert png_bytes.startswith(b"\x89PNG")
    reloaded = QImage()
    assert reloaded.loadFromData(QByteArray(png_bytes), "PNG")
    assert reloaded.width() == 1600
    assert reloaded.height() == 900
    assert max(reloaded.width(), reloaded.height()) <= 1600


def test_empty_clipboard_makes_zero_http_calls_and_vision_payload_contract(
    qapp: QApplication,
) -> None:
    with pytest.raises(ValueError):
        scan_clipboard_image(b"")

    http_calls: list[dict] = []

    def _transport(req, timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        http_calls.append({"url": req.full_url, "timeout": timeout, "body": body})
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "summary": "Entra ID Conditional Access block detected.",
                            "error_codes": ["AADSTS53003"],
                            "upns_or_emails": ["vision.user@contoso.com"],
                            "hostnames": ["LAPTOP-OCR-01"],
                            "probable_cause": "Device is non-compliant.",
                            "next_checks": ["Inspect Intune device compliance state"],
                        }
                    )
                }
            }
        )

    cb = QApplication.clipboard()
    assert cb is not None
    cb.clear()

    svc = QuickToolsAiService(OllamaClient(transport=_transport))
    dlg = QuickToolsDialog(
        note_text="Existing note without errors",
        on_send_to_m365=lambda upn, guid: routed.append((upn, guid)),
        ai_service=svc,
        auto_probe_ollama=True,
    )
    routed: list[tuple[str, str]] = []
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is True)
        assert dlg.ai_result_panel.isVisibleTo(dlg) is False

        # Empty clipboard -> status message, zero /api/chat calls
        dlg.btn_scan_clipboard.click()
        QCoreApplication.processEvents()
        assert "No image found in clipboard" in dlg.lbl_feedback.text()
        assert "Win+Shift+S" in dlg.lbl_feedback.text()
        assert http_calls == []

        # Oversized synthetic QImage in clipboard -> downscaled + /api/chat payload verified
        oversized = QImage(2400, 1200, QImage.Format.Format_RGB32)
        oversized.fill(Qt.GlobalColor.darkBlue)
        cb.setImage(oversized)
        dlg.btn_scan_clipboard.click()
        _pump_until(
            lambda: not dlg._ai_in_flight
            and "AADSTS53003" in dlg._entities.get("error_codes", [])
        )

        assert len(http_calls) == 1
        req = http_calls[0]
        assert req["url"] == "http://127.0.0.1:11434/api/chat"
        assert "/v1" not in req["url"]
        body = req["body"]
        assert body["model"] == "qwen3.5:4b"
        assert body["think"] is False
        assert body["stream"] is False
        assert body["options"] == {"temperature": 0.0, "num_ctx": 16384}
        assert body["format"] == ClipboardVisionTriageResult.model_json_schema()
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][0]["content"] == get_action_spec(
            "quick_tools_scan_clipboard_vision"
        ).system_prompt
        images_b64 = body["messages"][1]["images"]
        assert isinstance(images_b64, list) and len(images_b64) == 1
        decoded = base64.b64decode(images_b64[0])
        assert decoded.startswith(b"\x89PNG")
        sent_img = QImage()
        assert sent_img.loadFromData(QByteArray(decoded), "PNG")
        assert max(sent_img.width(), sent_img.height()) <= 1600

        # Collapsible AI Result Card populated
        assert dlg.ai_result_panel.isVisibleTo(dlg) is True
        assert "Clipboard Vision Triage" in dlg.lbl_ai_result_title.text()
        assert "Conditional Access block" in dlg.txt_ai_result.toPlainText()

        # Copy Selected & Send to M365 Target emit clean raw strings without [Clipboard OCR]
        for i in range(dlg.entity_list.count()):
            if "vision.user@contoso.com" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break
        assert "[Clipboard OCR]" in dlg.entity_list.currentItem().text()
        dlg.btn_copy_entity.click()
        assert cb.text() == "vision.user@contoso.com"
        assert "[Clipboard OCR]" not in cb.text()

        dlg.btn_send_m365.click()
        assert routed == [("vision.user@contoso.com", "")]
    finally:
        cb.clear()
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_explain_selected_strips_role_tags_uses_m365_hints_and_handles_errors(
    qapp: QApplication,
) -> None:
    captured: list[dict] = []

    def _transport(req, _timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        captured.append(body)
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": (
                        "<think>reasoning</think>\n```json\n"
                        + json.dumps(
                            {
                                "item": "bob@contoso.com",
                                "meaning": "Affected mailbox owner experiencing sign-in lockouts.",
                                "likely_causes": ["Stale cached credentials", "Password spray"],
                                "suggested_m365_checks": [
                                    "M365.ENTRA.USER_SIGNINS: User Sign-Ins"
                                ],
                                "missing_info_hint": "",
                            }
                        )
                        + "\n```"
                    )
                }
            }
        )

    # Verify headless catalog hint loader returns compact read-only entries without error
    hints = load_verified_m365_catalog_hints()
    assert isinstance(hints, list)

    # Malformed JSON & timeout raise OllamaClientError cleanly
    with pytest.raises(OllamaClientError):
        explain_selected_entity(
            "AADSTS50053",
            "User locked out",
            transport=lambda _req, _t: _FakeHTTPResponse({"message": {"content": "not json"}}),
        )
    with pytest.raises(OllamaClientError):
        explain_selected_entity(
            "AADSTS50053",
            "User locked out",
            transport=lambda _req, _t: (_ for _ in ()).throw(TimeoutError("timed out")),
        )

    svc = QuickToolsAiService(OllamaClient(transport=_transport))
    dlg = QuickToolsDialog(
        note_text="Line 1\u2029User bob@contoso.com failed sign-in\u2029Line 3",
        ai_service=svc,
        m365_catalog_hints=["M365.ENTRA.USER_SIGNINS: User Sign-Ins"],
        auto_probe_ollama=True,
    )
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is True)
        # Attach a role tag in display text and ensure raw value is sent instead of "[Affected User]"
        dlg._entity_roles[("emails", "bob@contoso.com")] = "Affected User"
        dlg._populate_entities()
        assert "[Affected User]" in dlg.entity_list.item(0).text()

        dlg.btn_explain_selected.click()
        _pump_until(lambda: not dlg._ai_in_flight and dlg.ai_result_panel.isVisibleTo(dlg))

        req_body = captured[-1]
        assert req_body["options"] == {"temperature": 0.0, "num_ctx": 16384}
        assert req_body["format"] == SelectedEntityExplainResult.model_json_schema()
        user_msg = req_body["messages"][1]["content"]
        assert "Selected item: bob@contoso.com" in user_msg
        assert "[Affected User]" not in user_msg
        assert "\u2029" not in user_msg
        assert "M365.ENTRA.USER_SIGNINS: User Sign-Ins" in user_msg

        assert dlg.lbl_ai_result_title.text() == "🔍 Explain: bob@contoso.com"
        assert "Affected mailbox owner" in dlg.txt_ai_result.toPlainText()
        assert "M365.ENTRA.USER_SIGNINS: User Sign-Ins" in dlg.txt_ai_result.toPlainText()
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_stale_request_id_and_offline_degradation_for_vision_and_explain(
    qapp: QApplication,
) -> None:
    dlg = QuickToolsDialog(
        note_text="alice@contoso.com",
        ai_service=QuickToolsAiService(OllamaClient()),
        auto_probe_ollama=False,
    )
    try:
        dlg._ai_request_id = 10
        dlg._on_scan_clipboard_completed(
            9,
            ClipboardVisionTriageResult(
                summary="Stale summary",
                error_codes=["AADSTS99999"],
                upns_or_emails=["stale@contoso.com"],
            ),
        )
        dlg._on_explain_completed(
            9,
            SelectedEntityExplainResult(item="stale", meaning="Stale explanation"),
        )
        assert "AADSTS99999" not in dlg._entities.get("error_codes", [])
        assert dlg.ai_result_panel.isVisible() is False

        # Offline health disables all 3 Tab 1 AI buttons while keeping regex & generators active
        dlg._apply_ollama_health(False, "Ollama Offline — Instant regex active")
        assert dlg.btn_ai_classify.isEnabled() is False
        assert dlg.btn_scan_clipboard.isEnabled() is False
        assert dlg.btn_explain_selected.isEnabled() is False
        assert dlg.entity_list.count() == 1
        dlg.btn_gen_pw.click()
        assert len(dlg.txt_password.text()) >= 16
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_detached_window_vision_explain_insert_undo_and_m365_parity(
    main_window,
    qapp: QApplication,
) -> None:
    assert TechQuickToolsDialog is QuickToolsDialog

    def _transport(req, _timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        body = json.loads(req.data.decode("utf-8"))
        user_msg = body["messages"][1]
        if "images" in user_msg:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Exchange mailbox quota error on detached ticket.",
                                "error_codes": ["550 5.2.2"],
                                "upns_or_emails": ["detached.ocr@contoso.com"],
                                "hostnames": ["EXCH-DET-01"],
                                "probable_cause": "Mailbox over storage quota.",
                                "next_checks": ["Inspect mailbox size and archive status"],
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
                            "item": "550 5.2.2",
                            "meaning": "Recipient mailbox is full and rejecting incoming mail.",
                            "likely_causes": ["Archive not enabled", "Large Recoverable Items"],
                            "suggested_m365_checks": ["M365.EXO.MAILBOX_SUMMARY"],
                            "missing_info_hint": "",
                        }
                    )
                }
            }
        )

    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText("MAIN WINDOW ONLY main.user@contoso.com")

    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText(
        "Detached user det.owner@contoso.com oid 44444444-5555-4666-8777-888888888888"
    )
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    det_active = det_win.get_active_editor()
    assert det_active is not None
    det_active.setFocus()
    orig_det_text = det_active.toPlainText()

    cb = QApplication.clipboard()
    assert cb is not None
    img = QImage(32, 32, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.darkGreen)
    cb.setImage(img)

    mock_client = OllamaClient(transport=_transport)
    det_win._action_handlers["build_ollama_client"] = lambda: mock_client
    dlg = det_win._open_quick_tools(show_modal=False)
    try:
        _pump_until(lambda: dlg._ollama_online is True)

        # 1. Scan Clipboard in Detached QuickToolsDialog
        dlg.btn_scan_clipboard.click()
        _pump_until(
            lambda: not dlg._ai_in_flight
            and "detached.ocr@contoso.com" in dlg._entities.get("emails", [])
        )
        assert dlg.ai_result_panel.isVisibleTo(dlg) is True
        assert "Exchange mailbox quota error" in dlg.txt_ai_result.toPlainText()

        # 2. Select OCR error code & run Explain Selected
        for i in range(dlg.entity_list.count()):
            if "550 5.2.2" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break
        dlg.btn_explain_selected.click()
        _pump_until(
            lambda: not dlg._ai_in_flight
            and "Recipient mailbox is full" in dlg.txt_ai_result.toPlainText()
        )

        # 3. Insert AI Result Card into Detached editor -> single-step Ctrl+Z undo, Main untouched
        dlg.btn_insert_ai_result.click()
        QCoreApplication.processEvents()
        assert "Recipient mailbox is full" in det_active.toPlainText()
        assert "Recipient mailbox is full" not in main_ed.toPlainText()
        det_active.undo()
        QCoreApplication.processEvents()
        assert det_active.toPlainText() == orig_det_text

        # 4. Route OCR-discovered UPN to DetachedTicketWindow's M365 workspace
        for i in range(dlg.entity_list.count()):
            if "detached.ocr@contoso.com" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break
        dlg.btn_send_m365.click()
        QCoreApplication.processEvents()
        assert det_win.m365_workspace is not None
        assert (
            det_win.m365_workspace.company_panel.target_upn.text()
            == "detached.ocr@contoso.com"
        )
        assert not main_window.is_m365_workspace
    finally:
        cb.clear()
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_ast_layer_boundaries_zero_sqlite3_or_raw_sql() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+"
        r"|\bINSERT\s+INTO\s+\w+\s*(?:\(|VALUES|SELECT)"
        r"|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    all_targets = [
        root / "src" / "core" / "ollama_actions.py",
        root / "src" / "services" / "ollama_action_service.py",
        root / "src" / "ui" / "components" / "ollama_worker.py",
        *sorted((root / "src" / "ui" / "dialogs").glob("*.py")),
    ]
    legacy_type_hint_dialogs = {
        "archive_taxonomy_dialog.py",
        "semantic_settings_dialog.py",
    }
    no_pyside = {
        root / "src" / "core" / "ollama_actions.py",
        root / "src" / "services" / "ollama_action_service.py",
    }

    for path in all_targets:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        check_sqlite = path.name not in legacy_type_hint_dialogs
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if check_sqlite:
                        assert alias.name != "sqlite3", str(path)
                    if path in no_pyside:
                        assert not alias.name.startswith("PySide6"), str(path)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if check_sqlite:
                    assert not node.module.startswith("sqlite3"), str(path)
                if path in no_pyside:
                    assert not node.module.startswith("PySide6"), str(path)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL in {path}: {node.value!r}"
