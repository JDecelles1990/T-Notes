"""Offline mocked tests for shared OllamaActionSpec, ✨ AI Classify, and Detached parity."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication
import pytest

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    DEFAULT_OLLAMA_NUM_CTX,
    OLLAMA_ACTION_REGISTRY,
    ClassifiedEntity,
    EntityClassificationResult,
    get_action_spec,
    merge_classified_entities,
    normalize_qt_text,
    strip_markdown_fences,
)
from src.services.ollama_action_service import (
    check_action_runtime,
    classify_note_entities,
    run_structured_action,
)
from src.services.ollama_client import (
    OllamaClient,
    OllamaClientError,
    is_loopback_url,
    normalize_ollama_base_url,
)
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.ui.components.ollama_worker import OllamaActionWorker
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


def test_ollama_action_registry_and_chat_payload_contract() -> None:
    spec = get_action_spec("quick_tools_classify_entities")
    assert spec is OLLAMA_ACTION_REGISTRY["quick_tools_classify_entities"]
    assert spec.mode == "enrich_list"
    assert spec.temperature == 0.0
    assert spec.num_ctx == DEFAULT_OLLAMA_NUM_CTX == 16384
    assert spec.schema_name == "EntityClassificationResult"
    assert "entities" in spec.system_prompt
    assert "missing_info_hint" in spec.system_prompt
    assert "never invent" in spec.system_prompt.lower()
    assert (
        "If the note lacks enough context to assign a specific role, use 'Reference' "
        "and note what is missing in missing_info_hint."
    ) in spec.system_prompt

    captured: list[dict] = []

    def _transport(req, timeout):
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": req.full_url, "timeout": timeout, "body": body})
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "entities": [
                                {
                                    "value": "jane.doe@contoso.com",
                                    "category": "UPN/Email",
                                    "role": "Affected User",
                                    "confidence": "high",
                                }
                            ],
                            "missing_info_hint": "",
                        }
                    )
                }
            }
        )

    res = classify_note_entities(
        "Paragraph 1\u2029Paragraph 2 jane.doe@contoso.com",
        [{"category": "UPN/Email", "value": "jane.doe@contoso.com"}],
        base_url="http://localhost:11434/v1/",
        model=DEFAULT_OLLAMA_CHAT_MODEL,
        transport=_transport,
    )
    assert len(res.entities) == 1
    assert res.entities[0].role == "Affected User"

    req = captured[0]
    assert req["url"] == "http://127.0.0.1:11434/api/chat"
    assert "/v1" not in req["url"]
    assert req["body"]["model"] == "qwen3.5:4b"
    assert req["body"]["think"] is False
    assert req["body"]["stream"] is False
    assert req["body"]["options"] == {"temperature": 0.0, "num_ctx": 16384}
    assert req["body"]["format"] == EntityClassificationResult.model_json_schema()
    assert req["body"]["messages"][0] == {"role": "system", "content": spec.system_prompt}
    assert "Paragraph 1\nParagraph 2" in req["body"]["messages"][1]["content"]
    assert "\u2029" not in req["body"]["messages"][1]["content"]


def test_loopback_normalization_and_proxy_bypass(monkeypatch) -> None:
    assert normalize_ollama_base_url("http://localhost:11434/") == "http://127.0.0.1:11434"
    assert normalize_ollama_base_url("http://LOCALHOST:11434/v1/") == "http://127.0.0.1:11434"
    assert normalize_ollama_base_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434"
    assert is_loopback_url("http://127.0.0.1:11434/api/tags") is True
    assert is_loopback_url("http://localhost:11434/api/chat") is True
    assert is_loopback_url("http://[::1]:11434/api/tags") is True
    assert is_loopback_url("https://example.com/api/tags") is False

    monkeypatch.setenv("HTTP_PROXY", "http://proxy.corp.invalid:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp.invalid:8080")

    opener_calls: list[dict] = []

    class _FakeOpener:
        def __init__(self, handlers):
            self._handlers = handlers

        def open(self, req, timeout=None):
            opener_calls.append(
                {
                    "url": req.full_url,
                    "timeout": timeout,
                    "handlers": list(self._handlers),
                }
            )
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})

    def _fake_build_opener(*handlers):
        return _FakeOpener(handlers)

    with patch("urllib.request.build_opener", side_effect=_fake_build_opener):
        ok, msg = check_action_runtime("http://localhost:11434", timeout_s=2.0)

    assert ok is True
    assert "qwen3.5:4b" in msg
    assert len(opener_calls) == 1
    assert opener_calls[0]["url"] == "http://127.0.0.1:11434/api/tags"
    assert opener_calls[0]["timeout"] == 2.0
    proxy_handlers = [
        h for h in opener_calls[0]["handlers"] if isinstance(h, urllib.request.ProxyHandler)
    ]
    assert len(proxy_handlers) == 1
    assert proxy_handlers[0].proxies == {}


def test_fence_recovery_malformed_json_and_offline_runtime() -> None:
    assert normalize_qt_text("a\u2029b\r\nc") == "a\nb\nc"
    assert (
        strip_markdown_fences('<think>hidden</think>\n```json\n{"entities": []}\n```')
        == '{"entities": []}'
    )

    fenced_resp = _FakeHTTPResponse(
        {
            "message": {
                "content": (
                    "<think>analyze</think>\n```json\n"
                    '{"entities": [{"value": "0x80070005", "category": "Error Code", '
                    '"role": "Error", "confidence": "medium"}], '
                    '"missing_info_hint": "Confirm device name."}\n```'
                )
            }
        }
    )
    parsed = run_structured_action(
        "quick_tools_classify_entities",
        "Check 0x80070005",
        EntityClassificationResult,
        transport=lambda _req, _t: fenced_resp,
    )
    assert parsed.entities[0].value == "0x80070005"
    assert parsed.missing_info_hint == "Confirm device name."

    # Malformed JSON must fail cleanly with OllamaClientError
    with pytest.raises(OllamaClientError):
        run_structured_action(
            "quick_tools_classify_entities",
            "Check 0x80070005",
            EntityClassificationResult,
            transport=lambda _req, _t: _FakeHTTPResponse({"message": {"content": "{not-json"}}),
        )

    # Offline & timeout /api/tags degrade cleanly
    ok_err, msg_err = check_action_runtime(
        transport=lambda _req, _t: (_ for _ in ()).throw(urllib.error.URLError("refused"))
    )
    assert ok_err is False
    assert "Offline" in msg_err

    ok_to, msg_to = check_action_runtime(
        transport=lambda _req, _t: (_ for _ in ()).throw(TimeoutError("timed out"))
    )
    assert ok_to is False
    assert "Offline" in msg_to


def test_merge_classified_entities_deduplication_and_filtering() -> None:
    regex_entities = [
        {"category": "UPN/Email", "value": "Jane.Doe@Contoso.com"},
        {"category": "IPv4", "value": "127.0.0.1"},
    ]
    ai_result = EntityClassificationResult(
        entities=[
            ClassifiedEntity(
                value="jane.doe@contoso.com",
                category="UPN/Email",
                role="Affected User",
                confidence="high",
            ),
            ClassifiedEntity(
                value="127.0.0.1",
                category="IPv4",
                role="Test/Loopback",
                confidence="high",
            ),
            ClassifiedEntity(
                value="AADSTS50053",
                category="Error Code",
                role="Error",
                confidence="high",
            ),
            ClassifiedEntity(
                value="aadsts50053",
                category="Error Code",
                role="Error",
                confidence="low",
            ),
            ClassifiedEntity(
                value="4625",
                category="Event ID",
                role="Error",
                confidence="medium",
            ),
            ClassifiedEntity(
                value="WS-MTL-042",
                category="Hostname",
                role="Device",
                confidence="high",
            ),
            # Unverified UPN not in regex list must NOT be fabricated into list
            ClassifiedEntity(
                value="invented@contoso.com",
                category="UPN/Email",
                role="Reference",
                confidence="low",
            ),
        ],
        missing_info_hint="",
    )

    merged = merge_classified_entities(regex_entities, ai_result)
    assert len(merged) == 5
    assert merged[0]["value"] == "Jane.Doe@Contoso.com"
    assert merged[0]["role"] == "Affected User"
    assert merged[0]["source"] == "regex"
    assert merged[1]["value"] == "127.0.0.1"
    assert merged[1]["role"] == "Test/Loopback"
    assert [m["value"] for m in merged[2:]] == ["AADSTS50053", "4625", "WS-MTL-042"]
    assert all(m["source"] == "ai" for m in merged[2:])
    # Original input list was not mutated
    assert "role" not in regex_entities[0]


def test_dialog_offline_degradation_keeps_regex_and_generators_active(
    qapp: QApplication,
) -> None:
    def _offline_transport(_req, _timeout):
        raise TimeoutError("probe timed out")

    svc = QuickToolsAiService(OllamaClient(transport=_offline_transport))
    dlg = QuickToolsDialog(
        note_text="Target alice@contoso.com on 10.0.0.9 ticket INC-4040",
        ai_service=svc,
        auto_probe_ollama=True,
    )
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is False)
        assert dlg.lbl_ollama_status.text() == "○ Ollama Offline — Instant regex active"
        assert dlg.btn_ai_classify.isEnabled() is False
        assert dlg.entity_list.count() == 3

        # Generators keep working 100% offline
        orig_uuid = dlg.txt_uuid.text()
        dlg.btn_gen_uuid.click()
        assert len(dlg.txt_uuid.text()) == 36
        assert dlg.txt_uuid.text() != orig_uuid
        dlg.btn_gen_pw.click()
        assert len(dlg.txt_password.text()) >= 16
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_dialog_ai_classify_role_tags_and_clean_raw_outputs(qapp: QApplication) -> None:
    def _transport(req, _timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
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
                                    "value": "127.0.0.1",
                                    "category": "IPv4",
                                    "role": "Test/Loopback",
                                    "confidence": "high",
                                },
                                {
                                    "value": "AADSTS50053",
                                    "category": "Error Code",
                                    "role": "Error",
                                    "confidence": "high",
                                },
                                {
                                    "value": "SRV-EDGE-01",
                                    "category": "Hostname",
                                    "role": "Device",
                                    "confidence": "medium",
                                },
                            ],
                            "missing_info_hint": "Ask user for sign-in timestamp.",
                        }
                    )
                }
            }
        )

    assert TechQuickToolsDialog is QuickToolsDialog
    inserted: list[str] = []
    routed: list[tuple[str, str]] = []
    cb = QApplication.clipboard()
    assert cb is not None
    cb.clear()

    svc = QuickToolsAiService(OllamaClient(transport=_transport))
    dlg = QuickToolsDialog(
        note_text=(
            "bob@contoso.com received spoofed mail from phish@bad.example "
            "oid 11111111-2222-4333-8444-555555555555 via 127.0.0.1 on SRV-EDGE-01"
        ),
        on_insert_text=inserted.append,
        on_send_to_m365=lambda upn, guid: routed.append((upn, guid)),
        ai_service=svc,
        auto_probe_ollama=True,
    )
    try:
        dlg.show()
        _pump_until(lambda: dlg._ollama_online is True)
        assert dlg.lbl_ollama_status.text() == "● Ollama Ready (qwen3.5:4b)"
        assert dlg.btn_ai_classify.text() == "✨ AI Classify"

        dlg.btn_ai_classify.click()
        _pump_until(lambda: not dlg._classify_in_flight and "AADSTS50053" in dlg._entities.get("error_codes", []))

        rows = [dlg.entity_list.item(i).text() for i in range(dlg.entity_list.count())]
        assert any("bob@contoso.com" in t and "[Affected User]" in t for t in rows)
        assert any("phish@bad.example" in t and "[Suspicious Sender]" in t for t in rows)
        assert any("127.0.0.1" in t and "[Test/Loopback]" in t for t in rows)
        assert any("AADSTS50053" in t and "[Error]" in t for t in rows)
        assert "Ask user for sign-in timestamp." in dlg.lbl_feedback.text()

        # Select bob@contoso.com (which displays [Affected User]) and verify raw Copy / Insert / M365 Send
        for i in range(dlg.entity_list.count()):
            if "bob@contoso.com" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break

        dlg.btn_copy_entity.click()
        assert cb.text() == "bob@contoso.com"
        assert "[Affected User]" not in cb.text()

        dlg.btn_insert_entity.click()
        assert inserted == ["bob@contoso.com"]

        dlg.btn_send_m365.click()
        assert routed == [("bob@contoso.com", "11111111-2222-4333-8444-555555555555")]
    finally:
        cb.clear()
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_stale_request_id_discarded_and_close_midflight_does_not_hang(
    qapp: QApplication,
) -> None:
    dlg = QuickToolsDialog(
        note_text="bob@contoso.com",
        ai_service=QuickToolsAiService(OllamaClient()),
        auto_probe_ollama=False,
    )
    try:
        dlg._classify_request_id = 5
        stale = EntityClassificationResult(
            entities=[
                ClassifiedEntity(
                    value="bob@contoso.com",
                    category="UPN/Email",
                    role="Admin",
                    confidence="high",
                )
            ],
            missing_info_hint="Stale hint should never appear.",
        )
        dlg._on_classify_completed(4, stale)
        assert ("emails", "bob@contoso.com") not in dlg._entity_roles
        assert "Stale hint" not in dlg.lbl_feedback.text()

        dlg._on_classify_failed(4, "stale failure")
        assert dlg._ollama_online is True
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()

    # Mid-flight close discards late worker signal cleanly and never hangs
    gate = threading.Event()
    late_calls: list[int] = []

    def _slow_job() -> str:
        gate.wait(timeout=1.5)
        return "done"

    worker = OllamaActionWorker(1, _slow_job)
    worker.finished.connect(lambda rid, _res: late_calls.append(rid))
    worker.start()
    time.sleep(0.03)
    t0 = time.monotonic()
    worker.cancel(wait_ms=50)
    elapsed = time.monotonic() - t0
    assert elapsed < 0.6
    gate.set()
    time.sleep(0.05)
    QCoreApplication.processEvents()
    assert late_calls == []


def test_detached_window_ai_classify_parity(main_window, qapp: QApplication) -> None:
    def _transport(req, _timeout):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "entities": [
                                {
                                    "value": "det.user@contoso.com",
                                    "category": "UPN/Email",
                                    "role": "Affected User",
                                    "confidence": "high",
                                },
                                {
                                    "value": "AADSTS700016",
                                    "category": "Error Code",
                                    "role": "Error",
                                    "confidence": "high",
                                },
                            ],
                            "missing_info_hint": "",
                        }
                    )
                }
            }
        )

    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText("MAIN WINDOW ONLY main@contoso.com")

    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText(
        "Detached ticket for det.user@contoso.com oid 33333333-4444-4555-8666-777777777777"
    )
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    det_active = det_win.get_active_editor()
    assert det_active is not None
    det_active.setFocus()
    orig_det_text = det_active.toPlainText()

    mock_client = OllamaClient(transport=_transport)
    det_win._action_handlers["build_ollama_client"] = lambda: mock_client
    dlg = det_win._open_quick_tools(show_modal=False)
    try:
        _pump_until(lambda: dlg._ollama_online is True)
        dlg.btn_ai_classify.click()
        _pump_until(
            lambda: not dlg._classify_in_flight
            and "AADSTS700016" in dlg._entities.get("error_codes", [])
        )

        rows = [dlg.entity_list.item(i).text() for i in range(dlg.entity_list.count())]
        assert any("det.user@contoso.com" in t and "[Affected User]" in t for t in rows)
        assert not any("main@contoso.com" in t for t in rows)

        # Select AADSTS700016 and insert raw string into Detached editor with 1-step Ctrl+Z undo
        for i in range(dlg.entity_list.count()):
            if "AADSTS700016" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break
        dlg.btn_insert_entity.click()
        QCoreApplication.processEvents()
        assert "AADSTS700016" in det_active.toPlainText()
        assert "[Error]" not in det_active.toPlainText()
        assert "AADSTS700016" not in main_ed.toPlainText()

        det_active.undo()
        QCoreApplication.processEvents()
        assert det_active.toPlainText() == orig_det_text

        # Send UPN/GUID routes to DetachedTicketWindow's M365 workspace (not Main's)
        for i in range(dlg.entity_list.count()):
            if "det.user@contoso.com" in dlg.entity_list.item(i).text():
                dlg.entity_list.setCurrentRow(i)
                break
        dlg.btn_send_m365.click()
        QCoreApplication.processEvents()
        assert det_win.m365_workspace is not None
        assert det_win.m365_workspace.company_panel.target_upn.text() == "det.user@contoso.com"
        assert (
            det_win.m365_workspace.company_panel.target_object_id.text()
            == "33333333-4444-4555-8666-777777777777"
        )
        assert not main_window.is_m365_workspace
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()


def test_ast_layer_boundaries_and_zero_raw_sql() -> None:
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
    # Pre-existing dialogs that import sqlite3 solely for Connection type annotations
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
