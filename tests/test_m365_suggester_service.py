"""Offline unit and UI parity tests for the Context-Aware M365 Diagnostic Suggester."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication
import pytest

from src.core.global_shortcuts import match_global_shortcut
from src.services.m365_execution_service import build_synthetic_catalog_service
from src.services.m365_suggester_service import M365SuggesterService, M365Suggestion
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContextBuilder, TicketContextRequest
from src.ui.detached_window import DetachedTicketWindow
from src.ui.m365.launcher_widget import M365LauncherWidget, WORKFLOW_DEFINITIONS
from src.ui.m365.m365_suggester_worker import M365SuggesterWorker


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest-offscreen"])
    return app


def _build_ctx(title: str, text: str) -> object:
    builder = TicketContextBuilder(TechToolsService)
    req = TicketContextRequest(
        ticket_id="42",
        title=title,
        plain_text=text,
    )
    return builder.build(req)


class _FakeOllama:
    def __init__(self, *, online: bool = True, response: str | Exception = "") -> None:
        self._online = online
        self._response = response
        self.chat_calls = 0

    def is_online(self) -> bool:
        return self._online

    def chat(self, system_prompt: str, user_prompt: str, **kwargs) -> str:
        self.chat_calls += 1
        if isinstance(self._response, Exception):
            raise self._response
        return str(self._response)


def test_suggester_service_is_pure_python_with_zero_pyside6_or_sqlite() -> None:
    svc_path = Path(__file__).resolve().parent.parent / "src" / "services" / "m365_suggester_service.py"
    tree = ast.parse(svc_path.read_text(encoding="utf-8"), filename=str(svc_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("PySide6", "sqlite3"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("PySide6", "sqlite3"))


def test_empty_or_short_scratchpad_returns_empty_without_calling_ollama() -> None:
    catalog = build_synthetic_catalog_service()
    fake_ollama = _FakeOllama(online=True, response='{"suggestions": []}')
    svc = M365SuggesterService(catalog, WORKFLOW_DEFINITIONS, ollama_client=fake_ollama)

    assert svc.suggest(_build_ctx("", "hi"), use_ollama=True) == []
    assert svc.suggest(_build_ctx("Note", "Called"), use_ollama=True) == []
    assert svc.suggest(_build_ctx("Lunch", "Grabbed coffee and sandwich at noon."), use_ollama=True) == []
    assert fake_ollama.chat_calls == 0


def test_offline_french_shared_mailbox_ticket_returns_exchange_rules_and_target() -> None:
    catalog = build_synthetic_catalog_service()
    svc = M365SuggesterService(catalog, WORKFLOW_DEFINITIONS, ollama_client=None)

    ctx = _build_ctx(
        "INC-4012 — Boîte partagée",
        "La boîte partagée ne synchronise plus pour client@alpine.example depuis ce matin.",
    )
    results = svc.suggest(ctx, limit=3, use_ollama=True)

    assert results
    assert all(r.engine == "rules" for r in results)
    assert all(r.suggested_target == "client@alpine.example" for r in results)
    assert any(
        r.category == "exchange-online" or r.item_id == "mailbox_delivery_triage"
        for r in results
    )


def test_offline_english_lockout_mfa_filters_noreply_and_recommends_lockout_triage() -> None:
    catalog = build_synthetic_catalog_service()
    svc = M365SuggesterService(catalog, WORKFLOW_DEFINITIONS, ollama_client=None)

    ctx = _build_ctx(
        "FAIL — Account Locked Out & MFA Prompt Loop",
        (
            "Notification from no-reply@contoso.com and noreply@microsoft.com. "
            "User jdoe@alpine.example is locked out with AADSTS50053 and Microsoft Authenticator MFA loop."
        ),
    )
    assert svc.pick_best_target(ctx) == "jdoe@alpine.example"

    results = svc.suggest(ctx, limit=3, use_ollama=False)
    assert results
    assert results[0].item_id == "lockout_and_auth_triage"
    assert results[0].item_type == "workflow"
    assert results[0].suggested_target == "jdoe@alpine.example"
    assert results[0].engine == "rules"


def test_online_ollama_reranker_returns_whitelisted_suggestions() -> None:
    catalog = build_synthetic_catalog_service()
    payload = json.dumps(
        {
            "suggestions": [
                {
                    "item_id": "M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY",
                    "item_type": "operation",
                    "reason": "Ticket mentions suspicious inbox forwarding rule.",
                    "suggested_target": "client@alpine.example",
                },
                {
                    "item_id": "security_triage",
                    "item_type": "workflow",
                    "reason": "Covers risky sign-ins and MFA audit after phishing.",
                    "suggested_target": "client@alpine.example",
                },
            ]
        }
    )
    fake_ollama = _FakeOllama(online=True, response=payload)
    svc = M365SuggesterService(catalog, WORKFLOW_DEFINITIONS, ollama_client=fake_ollama)

    ctx = _build_ctx(
        "Phishing & Inbox Rule",
        "User client@alpine.example clicked a phishing link; suspicious inbox forwarding rule found.",
    )
    results = svc.suggest(ctx, limit=3, use_ollama=True)
    assert fake_ollama.chat_calls == 1
    assert len(results) == 2
    assert all(r.engine == "ollama" for r in results)
    assert results[0].item_id == "M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY"
    assert results[0].category == "exchange-online"
    assert results[1].item_id == "security_triage"
    assert results[1].category == "workflows"


def test_ollama_anti_hallucination_whitelist_rejects_fake_ids_and_targets() -> None:
    catalog = build_synthetic_catalog_service()

    # Partial hallucination: 1 fake ID + 1 valid ID with hallucinated target email
    partial_payload = json.dumps(
        {
            "suggestions": [
                {
                    "item_id": "Fake-Script-999",
                    "item_type": "operation",
                    "reason": "Hallucinated script",
                    "suggested_target": "invented@evil.example",
                },
                {
                    "item_id": "M365.ENTRA.USER_MFA_AUDIT",
                    "item_type": "operation",
                    "reason": "Verify user MFA sign-in posture.",
                    "suggested_target": "invented@evil.example",
                },
            ]
        }
    )
    svc = M365SuggesterService(
        catalog,
        WORKFLOW_DEFINITIONS,
        ollama_client=_FakeOllama(online=True, response=partial_payload),
    )
    ctx = _build_ctx(
        "MFA Locked",
        "User real.user@alpine.example is blocked at MFA challenge.",
    )
    results = svc.suggest(ctx, limit=3, use_ollama=True)
    assert len(results) == 1
    assert results[0].item_id == "M365.ENTRA.USER_MFA_AUDIT"
    assert results[0].suggested_target == "real.user@alpine.example"
    assert results[0].engine == "ollama"

    # Total hallucination: only fake IDs -> silent fallback to rules
    all_fake_payload = json.dumps(
        {
            "suggestions": [
                {
                    "item_id": "Fake-Script-999",
                    "item_type": "operation",
                    "reason": "Invented",
                    "suggested_target": "invented@evil.example",
                }
            ]
        }
    )
    svc_fallback = M365SuggesterService(
        catalog,
        WORKFLOW_DEFINITIONS,
        ollama_client=_FakeOllama(online=True, response=all_fake_payload),
    )
    fallback_results = svc_fallback.suggest(ctx, limit=3, use_ollama=True)
    assert fallback_results
    assert all(r.engine == "rules" for r in fallback_results)
    assert all(r.item_id != "Fake-Script-999" for r in fallback_results)


def test_ollama_timeout_or_malformed_json_falls_back_to_rules() -> None:
    catalog = build_synthetic_catalog_service()
    ctx = _build_ctx(
        "OneDrive Sync Broken",
        "OneDrive sync stuck on Windows laptop for client@alpine.example.",
    )

    timeout_svc = M365SuggesterService(
        catalog,
        WORKFLOW_DEFINITIONS,
        ollama_client=_FakeOllama(online=True, response=TimeoutError("timed out")),
    )
    res_timeout = timeout_svc.suggest(ctx, limit=3, use_ollama=True)
    assert res_timeout
    assert all(r.engine == "rules" for r in res_timeout)

    malformed_svc = M365SuggesterService(
        catalog,
        WORKFLOW_DEFINITIONS,
        ollama_client=_FakeOllama(online=True, response="not json {{"),
    )
    res_malformed = malformed_svc.suggest(ctx, limit=3, use_ollama=True)
    assert res_malformed
    assert all(r.engine == "rules" for r in res_malformed)


def test_launcher_stale_request_seq_guard_and_manual_select_only(qapp: QApplication) -> None:
    launcher = M365LauncherWidget()
    executed_calls: list[str] = []
    launcher.execution_service.execute_operation = lambda *a, **kw: executed_calls.append("op")  # type: ignore[method-assign]
    launcher.execution_service.execute_workflow = lambda *a, **kw: executed_calls.append("wf")  # type: ignore[method-assign]
    try:
        launcher.show()
        QCoreApplication.processEvents()

        # Simulate active request_seq = 5 while stale seq = 4 arrives
        launcher._suggester_request_seq = 5
        stale_item = M365Suggestion(
            item_id="M365.ENTRA.USER_IDENTITY",
            item_type="operation",
            title="Get-UserIdentity",
            category="entra-id",
            reason="Stale",
            suggested_target="stale@alpine.example",
            confidence=0.9,
            engine="rules",
        )
        launcher._on_suggestions_ready(4, [stale_item])
        assert launcher._suggester_suggestions == []

        # Fresh seq = 5 updates UI cards
        fresh_op = M365Suggestion(
            item_id="M365.EXCHANGE.MAILBOX_SUMMARY",
            item_type="operation",
            title="Get-MailboxSummary",
            category="exchange-online",
            reason="Matches mailbox symptoms.",
            suggested_target="client@alpine.example",
            confidence=0.88,
            engine="rules",
        )
        launcher._on_suggestions_ready(5, [fresh_op])
        assert len(launcher._suggester_suggestions) == 1
        assert len(launcher._suggester_cards) == 1

        # Clicking / applying suggestion selects operation & fills target WITHOUT executing
        assert launcher.apply_suggestion(fresh_op) is True
        assert launcher.company_panel.target_upn.text() == "client@alpine.example"
        assert launcher.current_category_id == "exchange-online"
        assert launcher.current_operation_id == "M365.EXCHANGE.MAILBOX_SUMMARY"
        assert executed_calls == []

        # Workflow selection navigates to workflows without running
        wf_suggestion = M365Suggestion(
            item_id="lockout_and_auth_triage",
            item_type="workflow",
            title="Account Lockout & Auth Triage (4 Steps)",
            category="workflows",
            reason="Matches lockout & MFA symptoms.",
            suggested_target="jdoe@alpine.example",
            confidence=0.92,
            engine="rules",
        )
        assert launcher.apply_suggestion(wf_suggestion) is True
        assert launcher.current_category_id == "workflows"
        assert launcher.company_panel.target_upn.text() == "jdoe@alpine.example"
        assert executed_calls == []

        # Worker emits finished cleanly on direct run()
        svc = M365SuggesterService(build_synthetic_catalog_service(), WORKFLOW_DEFINITIONS)
        worker = M365SuggesterWorker(
            svc,
            _build_ctx("Lockout", "User jdoe@alpine.example locked out with MFA"),
            request_seq=9,
            use_ollama=False,
        )
        captured: list[tuple[int, list]] = []
        worker.signals.finished.connect(lambda seq, items: captured.append((seq, items)))
        worker.run()
        assert len(captured) == 1
        assert captured[0][0] == 9
        assert captured[0][1]
    finally:
        launcher.shutdown()
        launcher.close()
        launcher.deleteLater()
        QCoreApplication.processEvents()


def test_global_shortcut_ctrl_alt_d_and_detached_window_parity(qapp: QApplication) -> None:
    assert (
        match_global_shortcut(
            Qt.Key_D,
            has_ctrl=True,
            has_shift=False,
            has_alt=True,
        )
        == "suggest_m365_diagnostics"
    )

    win = DetachedTicketWindow()
    try:
        assert hasattr(win, "_shortcut_m365_suggest")
        assert win._shortcut_m365_suggest.key().toString() == "Ctrl+Alt+D"
        assert hasattr(win, "_open_m365_suggester")
        m365 = win._init_m365_workspace()
        assert m365 is not None
        assert hasattr(m365, "suggester_strip")
        assert hasattr(m365, "btn_suggester_refresh")
    finally:
        win.shutdown_embedded_workspaces()
        win.close()
        win.deleteLater()
        QCoreApplication.processEvents()
