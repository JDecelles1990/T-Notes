"""Offline tests for Adaptive Next-Step Checklist Generator and atomic editor insertion."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication
import pytest

from src.core.global_shortcuts import match_global_shortcut
from src.services.next_steps_service import NextStepsService
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContextBuilder, TicketContextRequest
from src.ui.components.editor import TechPadEditor
from src.ui.detached_window import DetachedTicketWindow


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest-offscreen"])
    return app


def _ctx(title: str, text: str, ticket_id: str = "101"):
    builder = TicketContextBuilder(TechToolsService)
    return builder.build(TicketContextRequest(ticket_id=ticket_id, title=title, plain_text=text))


class _FakeOllama:
    def __init__(self, *, online: bool = True, response: str | Exception = "") -> None:
        self._online = online
        self._response = response
        self.calls = 0

    def is_online(self) -> bool:
        return self._online

    def chat(self, system_prompt: str, user_prompt: str, **kwargs) -> str:
        self.calls += 1
        if isinstance(self._response, Exception):
            raise self._response
        return str(self._response)


def test_next_steps_service_is_pure_python_with_zero_pyside6_or_sqlite() -> None:
    path = Path(__file__).resolve().parent.parent / "src" / "services" / "next_steps_service.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("PySide6", "sqlite3"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("PySide6", "sqlite3"))


def test_deduplication_drops_steps_already_in_done_or_open_checklists() -> None:
    svc = NextStepsService(ollama_client=None)
    ctx = _ctx(
        "Exchange Shared Mailbox Delivery Issue",
        (
            "[✔] Verify primary SMTP, alias, and mailbox quota in Exchange Online\n"
            "[ ] Run Message Trace for recent failed or quarantined deliveries\n"
            "User reports NDR bounce on shared mailbox."
        ),
    )
    res = svc.generate_steps(ctx, max_steps=4, use_ollama=False)
    assert res.engine == "rules"
    assert res.category == "Exchange / Mailbox"
    assert len(res.steps) >= 2
    joined = "\n".join(res.steps).lower()
    assert "primary smtp" not in joined
    assert "message trace" not in joined


def test_offline_bilingual_classification_en_and_fr_ca() -> None:
    svc = NextStepsService(ollama_client=None)

    vpn_ctx = _ctx("VPN Tunnel Drops", "FortiClient VPN disconnects after DNS resolution failure.")
    vpn_res = svc.generate_steps(vpn_ctx, max_steps=3, use_ollama=False)
    assert vpn_res.category == "Network / VPN"
    assert vpn_res.engine == "rules"
    assert len(vpn_res.steps) == 3

    fr_ctx = _ctx(
        "Compte bloqué MFA",
        "L'utilisateur ne peut pas se connecter à Entra ID (erreur AADSTS50053, mot de passe expiré).",
    )
    fr_res = svc.generate_steps(fr_ctx, max_steps=3, use_ollama=False)
    assert fr_res.category == "Entra ID / Auth"
    assert fr_res.engine == "rules"
    assert len(fr_res.steps) == 3
    assert any(
        any(tok in step.casefold() for tok in ("vérifier", "consulter", "révoquer", "contrôler"))
        for step in fr_res.steps
    )


def test_online_ollama_parsing_prefix_stripping_and_timeout_fallback() -> None:
    ctx = _ctx(
        "Intune Compliance",
        "[ ] Verify Intune device enrollment, last check-in time, and compliance state\nLaptop failing BitLocker.",
    )
    fake_ollama = _FakeOllama(
        online=True,
        response=json.dumps(
            {
                "category": "Intune / Endpoint",
                "steps": [
                    "[ ] Verify Intune device enrollment, last check-in time, and compliance state",
                    "- [ ] Check TPM status in tpm.msc and BitLocker protector",
                    "1. Trigger Company Portal sync and verify compliance refresh",
                    "• Confirm Windows Update KB5034441 install status",
                ],
            }
        ),
    )
    svc = NextStepsService(ollama_client=fake_ollama)
    res = svc.generate_steps(ctx, max_steps=2, use_ollama=True)
    assert res.engine == "ollama"
    assert len(res.steps) == 2
    assert not res.steps[0].startswith(("[ ]", "-", "1.", "•"))
    assert "Verify Intune device enrollment" not in "\n".join(res.steps)

    # Timeout and malformed JSON fall back silently to rules
    timeout_res = NextStepsService(_FakeOllama(online=True, response=TimeoutError("timed out"))).generate_steps(
        ctx, max_steps=3, use_ollama=True
    )
    assert timeout_res.engine == "rules"
    assert timeout_res.steps

    bad_res = NextStepsService(_FakeOllama(online=True, response="not json")).generate_steps(
        ctx, max_steps=3, use_ollama=True
    )
    assert bad_res.engine == "rules"
    assert bad_res.steps


def test_editor_batch_checklist_insertion_atomic_undo_and_stats(qapp: QApplication) -> None:
    editor = TechPadEditor(101, None)
    stats_events: list[tuple[int, int, int]] = []
    editor.checklist_stats_changed.connect(
        lambda sid, done, total: stats_events.append((sid, done, total))
    )
    try:
        editor.setPlainText("Initial triage notes.")
        QCoreApplication.processEvents()

        inserted = editor.insert_checklist_items(
            [
                "Inspect Entra ID sign-in logs",
                "Check Conditional Access policies",
                "Test InPrivate browser session",
            ]
        )
        assert inserted == 3
        html = editor.toHtml()
        assert html.count("task://toggle") == 3
        assert editor.get_checklist_stats() == (0, 3)
        assert stats_events[-1] == (101, 0, 3)

        # Single Ctrl+Z undo reverts the entire generated batch cleanly
        editor.undo()
        QCoreApplication.processEvents()
        assert editor.toPlainText() == "Initial triage notes."
        assert editor.get_checklist_stats() == (0, 0)
    finally:
        editor.deleteLater()
        QCoreApplication.processEvents()


def test_global_shortcut_and_detached_window_parity_for_next_steps(qapp: QApplication) -> None:
    assert (
        match_global_shortcut(
            Qt.Key_L,
            has_ctrl=True,
            has_shift=True,
            has_alt=True,
        )
        == "suggest_next_steps"
    )

    win = DetachedTicketWindow()
    try:
        assert hasattr(win, "_shortcut_next_steps")
        assert win._shortcut_next_steps.key().toString() == "Ctrl+Alt+Shift+L"
        assert hasattr(win.toolbar, "btn_next_steps")
    finally:
        win.shutdown_embedded_workspaces()
        win.close()
        win.deleteLater()
        QCoreApplication.processEvents()
