"""Offline tests for Deterministic PII Scrubber, Clean KB Exporter, and Detached Parity."""

from __future__ import annotations

import ast
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication
import pytest

from src.core.global_shortcuts import match_global_shortcut
from src.services.pii_scrubber_service import PiiScrubberService
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContextBuilder, TicketContextRequest
from src.ui.detached_window import DetachedTicketWindow
from src.ui.dialogs.pii_scrubber_dialog import PiiScrubberDialog


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest-offscreen"])
    return app


def _ctx(title: str, text: str):
    builder = TicketContextBuilder(TechToolsService)
    return builder.build(TicketContextRequest(ticket_id="555", title=title, plain_text=text))


class _RecordingOllama:
    def __init__(self, *, online: bool = True, response: str | Exception = "") -> None:
        self._online = online
        self._response = response
        self.prompts: list[str] = []

    def is_online(self) -> bool:
        return self._online

    def chat(self, system_prompt: str, user_prompt: str, **kwargs) -> str:
        self.prompts.append(user_prompt)
        if isinstance(self._response, Exception):
            raise self._response
        return str(self._response)


def test_pii_scrubber_service_is_pure_python_with_zero_pyside6_or_sqlite() -> None:
    path = Path(__file__).resolve().parent.parent / "src" / "services" / "pii_scrubber_service.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("PySide6", "sqlite3"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("PySide6", "sqlite3"))


def test_stable_numbered_placeholders_and_all_pii_categories_while_preserving_diagnostics() -> None:
    svc = PiiScrubberService()
    note = (
        "Client Alpine Ski House reported INC-45102.\n"
        "Primary user jdoe@alpine.example called from (438) 555-0142; "
        "again jdoe@alpine.example failed while admin@alpine.example checked.\n"
        "Object ID: 40000000-0000-4000-8000-000000000001\n"
        "Workstation IP 192.168.10.44 MAC AA:BB:CC:11:22:33\n"
        "SharePoint: https://alpineskihouse.sharepoint.com/sites/Finance on alpineski.onmicrosoft.com\n"
        "Profile: C:\\Users\\jdoe\\AppData\\Local\\Microsoft\\Outlook\n"
        "Temp password: SuperSecret!99\n"
        "Diagnostics: Get-MgAuditLogSignIn returned AADSTS50053 and 0x80070005 (loopback 127.0.0.1 OK).\n"
        "image://local/11111111-2222-3333-4444-555555555555 task://toggle"
    )
    ctx = _ctx("INC-45102 — Alpine Ski House", note)
    exported = svc.scrub(ctx, custom_terms=("Alpine Ski House",), format_as_kb=False)

    assert exported.engine == "regex"
    assert exported.kb_formatted is False
    out = exported.scrubbed_text

    # Stable numbered placeholders for repeated email vs second email
    assert out.count("[USER_1]") == 2
    assert "[USER_2]" in out
    assert "jdoe@alpine.example" not in out
    assert "admin@alpine.example" not in out

    # All sensitive categories scrubbed
    assert "Alpine Ski House" not in out and "[CLIENT_1]" in out
    assert "SuperSecret!99" not in out and "[SECRET_1]" in out
    assert "alpineskihouse.sharepoint.com" not in out and "[TENANT_URL_1]" in out
    assert "alpineski.onmicrosoft.com" not in out and "[TENANT_DOMAIN_1]" in out
    assert "40000000-0000-4000-8000-000000000001" not in out and "[GUID_1]" in out
    assert "INC-45102" not in out and "[TICKET_1]" in out
    assert "192.168.10.44" not in out and "[IP_1]" in out
    assert "AA:BB:CC:11:22:33" not in out and "[MAC_1]" in out
    assert "(438) 555-0142" not in out and "[PHONE_1]" in out
    assert "C:\\Users\\[USERNAME_1]\\AppData" in out
    assert "image://local/" not in out
    assert "task://toggle" not in out

    # Diagnostic signals preserved verbatim
    assert "Get-MgAuditLogSignIn" in out
    assert "AADSTS50053" in out
    assert "0x80070005" in out
    assert "127.0.0.1" in out
    assert exported.total_redactions >= 10


def test_ollama_kb_polish_receives_only_scrubbed_text_and_falls_back_on_error() -> None:
    ctx = _ctx(
        "INC-9001",
        "User victim@client.example on 10.20.30.40 with password: SecretValue123 hit AADSTS50076.",
    )
    kb_reply = (
        "## Symptom\n[USER_1] on [IP_1] hit AADSTS50076.\n\n"
        "## Root Cause\nConditional Access MFA challenge.\n\n"
        "## Resolution\nReset MFA method using [SECRET_1] flow.\n\n"
        "## Verification\nSign-in succeeded."
    )
    recorder = _RecordingOllama(online=True, response=kb_reply)
    svc = PiiScrubberService(ollama_client=recorder)
    exported = svc.scrub(ctx, format_as_kb=True, use_ollama=True)

    assert exported.engine == "regex+ollama"
    assert exported.kb_formatted is True
    assert len(recorder.prompts) == 1
    sent_prompt = recorder.prompts[0]
    # Privacy invariant: raw PII MUST NEVER reach Ollama prompt
    assert "victim@client.example" not in sent_prompt
    assert "10.20.30.40" not in sent_prompt
    assert "SecretValue123" not in sent_prompt
    assert "INC-9001" not in sent_prompt
    assert "[USER_1]" in sent_prompt
    assert "AADSTS50076" in sent_prompt

    # Ollama failure falls back cleanly to deterministic regex KB template
    fail_svc = PiiScrubberService(
        ollama_client=_RecordingOllama(online=True, response=RuntimeError("offline"))
    )
    fallback = fail_svc.scrub(ctx, format_as_kb=True, use_ollama=True)
    assert fallback.engine == "regex"
    assert fallback.kb_formatted is True
    assert "## Symptom" in fallback.scrubbed_text
    assert "victim@client.example" not in fallback.scrubbed_text


def test_pii_scrubber_dialog_live_custom_terms_and_detached_parity(qapp: QApplication) -> None:
    ctx = _ctx("Contoso Ltd Issue", "Contoso Ltd user bob@contoso.com hit AADSTS50053.")
    svc = PiiScrubberService()
    dlg = PiiScrubberDialog(ctx, svc, ollama_online=False)
    try:
        assert dlg.chk_polish_ollama.isEnabled() is False
        assert "bob@contoso.com" not in dlg.preview_edit.toPlainText()
        assert "Contoso Ltd" in dlg.preview_edit.toPlainText()

        dlg.custom_terms_input.setText("Contoso Ltd")
        QCoreApplication.processEvents()
        assert "Contoso Ltd" not in dlg.preview_edit.toPlainText()
        assert "[CLIENT_1]" in dlg.preview_edit.toPlainText()
        assert "AADSTS50053" in dlg.preview_edit.toPlainText()
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()

    assert (
        match_global_shortcut(
            Qt.Key_P,
            has_ctrl=True,
            has_shift=False,
            has_alt=True,
        )
        == "open_pii_scrubber"
    )

    win = DetachedTicketWindow()
    try:
        assert hasattr(win, "_shortcut_pii_scrubber")
        assert win._shortcut_pii_scrubber.key().toString() == "Ctrl+Alt+P"
        assert hasattr(win.toolbar, "btn_pii_scrubber")
    finally:
        win.shutdown_embedded_workspaces()
        win.close()
        win.deleteLater()
        QCoreApplication.processEvents()
