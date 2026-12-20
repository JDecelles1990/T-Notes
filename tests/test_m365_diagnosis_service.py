"""Offline unit and UI parity tests for M365DiagnosisService and 1-click Diagnosis insertion."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication
import pytest

from src.services.m365_diagnosis_service import (
    MAX_COMPACT_SUMMARY_CHARS,
    VALID_PILLS,
    DiagnosisNote,
    M365DiagnosisService,
)
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContextBuilder, TicketContextRequest
from src.ui.components.editor import TechPadEditor
from src.ui.detached_window import DetachedTicketWindow
from src.ui.m365.launcher_widget import M365LauncherWidget
from src.ui.m365.m365_diagnosis_worker import M365DiagnosisWorker


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pytest-offscreen"])
    return app


def _ctx(ticket_id: str, title: str, text: str):
    builder = TicketContextBuilder(TechToolsService)
    return builder.build(
        TicketContextRequest(ticket_id=ticket_id, title=title, plain_text=text)
    )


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


def test_diagnosis_service_has_zero_pyside6_or_sqlite_imports() -> None:
    path = Path(__file__).resolve().parent.parent / "src" / "services" / "m365_diagnosis_service.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("PySide6", "sqlite3"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("PySide6", "sqlite3"))


def test_cross_ticket_isolation_store_and_clear() -> None:
    svc = M365DiagnosisService()
    rec_a = svc.summarize_execution(
        ticket_id="ticket-A",
        operation_id="M365.ENTRA.USER_IDENTITY",
        operation_title="Get-UserIdentity",
        target="clientA@alpine.example",
        mode="live",
        raw_result={"userPrincipalName": "clientA@alpine.example", "accountEnabled": True},
        status="success",
    )
    svc.set_latest_record(rec_a)

    assert "clientA@alpine.example" in svc.get_latest_summary("ticket-A")
    assert svc.get_latest_record("ticket-A") is rec_a
    assert svc.get_latest_summary("ticket-B") == ""
    assert svc.get_latest_record("ticket-B") is None

    svc.clear_record("ticket-A")
    assert svc.get_latest_summary("ticket-A") == ""
    assert svc.get_latest_record("ticket-A") is None


def test_payload_compaction_strips_noise_and_preserves_upn_and_aadsts() -> None:
    svc = M365DiagnosisService()
    huge_payload = {
        "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#users/$entity",
        "@odata.nextLink": "https://graph.microsoft.com/v1.0/users?$skiptoken=verylongtoken",
        "emptyString": "",
        "nullField": None,
        "emptyList": [],
        "rawBase64Blob": "A" * 5000,
        "userPrincipalName": "jdoe@alpine.example",
        "accountEnabled": False,
        "errorCode": "AADSTS50053",
        "signInError": "Account locked due to repeated invalid sign-ins (AADSTS50053).",
        "warnings": [{"code": "LOCKOUT_ACTIVE", "message": "User is temporarily locked out."}],
    }
    rec = svc.summarize_execution(
        ticket_id="101",
        operation_id="M365.SECURITY.LEGACY_AUTH_AND_LOCKOUT_AUDIT",
        operation_title="Audit Account Lockouts & Legacy Auth Sign-Ins",
        target="jdoe@alpine.example",
        mode="live",
        raw_result=huge_payload,
        status="failed",
    )
    assert len(rec.compact_summary) <= MAX_COMPACT_SUMMARY_CHARS
    assert "@odata.context" not in rec.compact_summary
    assert "AAAA" * 20 not in rec.compact_summary
    assert "jdoe@alpine.example" in rec.compact_summary
    assert "AADSTS50053" in rec.compact_summary
    assert rec.status == "error"


def test_synthetic_mode_always_tags_summary_and_diagnosis_note() -> None:
    fake_ollama = _FakeOllama(
        online=True,
        response=json.dumps(
            {
                "suggested_pill": "PASS",
                "finding": "User client@alpine.example is enabled with healthy mailbox.",
                "likely_cause": "No tenant restriction found.",
                "recommended_next_step": "Confirm client Outlook profile sync.",
            }
        ),
    )
    svc = M365DiagnosisService(ollama_client=fake_ollama)
    rec = svc.summarize_execution(
        ticket_id="202",
        operation_id="M365.EXCHANGE.MAILBOX_SUMMARY",
        operation_title="Get-MailboxSummary",
        target="client@alpine.example",
        mode="synthetic",
        raw_result={"userPrincipalName": "client@alpine.example", "mailboxSize": "1.2 GB"},
        status="success",
    )
    assert rec.compact_summary.startswith("[Synthetic]")

    ctx = _ctx("202", "Mailbox Check", "Check mailbox size for client@alpine.example.")
    note_rules = svc.build_diagnosis_note(ctx, rec, use_ollama=False)
    assert "[Synthetic]" in note_rules.markdown_block
    assert note_rules.engine == "rules"

    note_ollama = svc.build_diagnosis_note(ctx, rec, use_ollama=True)
    assert "[Synthetic]" in note_ollama.markdown_block
    assert note_ollama.engine == "ollama"


def test_offline_deterministic_rules_assign_pass_fail_warn_info() -> None:
    svc = M365DiagnosisService()
    ctx = _ctx("303", "Auth Check", "Checking user account status.")

    pass_rec = svc.summarize_execution(
        "303", "M365.ENTRA.USER_IDENTITY", "Get-UserIdentity", "u@alpine.example",
        "live", {"userPrincipalName": "u@alpine.example", "accountEnabled": True}, status="success",
    )
    assert svc.build_diagnosis_note(ctx, pass_rec, use_ollama=False).suggested_pill == "PASS"

    warn_rec = svc.summarize_execution(
        "303", "M365.INTUNE.COMPLIANCE_AND_ENROLLMENT", "Intune Compliance", "u@alpine.example",
        "live", {"complianceState": "gracePeriod", "warnings": ["TELEMETRY_SCOPE inferred"]}, status="partial",
    )
    assert svc.build_diagnosis_note(ctx, warn_rec, use_ollama=False).suggested_pill == "WARN"

    fail_rec = svc.summarize_execution(
        "303", "M365.ENTRA.USER_SIGNINS", "Get-UserSignIns", "u@alpine.example",
        "live", {"errorCode": "AADSTS50053", "status": "failed"}, status="failed",
    )
    fail_note = svc.build_diagnosis_note(ctx, fail_rec, use_ollama=False)
    assert fail_note.suggested_pill == "FAIL"
    assert fail_note.markdown_block.startswith("[FAIL] M365 Diagnostic:")

    info_rec = svc.summarize_execution(
        "303", "M365.REPORTS.USER_ACCESS_AUDIT_REPORT", "Access Audit", "u@alpine.example",
        "live", {}, status="success",
    )
    assert svc.build_diagnosis_note(ctx, info_rec, use_ollama=False).suggested_pill == "INFO"


def test_ollama_synthesis_clamps_invalid_pill_and_falls_back_on_errors() -> None:
    svc = M365DiagnosisService()
    rec = svc.summarize_execution(
        "404", "M365.ENTRA.USER_MFA_AUDIT", "MFA Audit", "u@alpine.example",
        "live", {"errorCode": "AADSTS50076", "mfaRequired": True}, status="failed",
    )
    ctx = _ctx("404", "MFA Issue", "User u@alpine.example gets AADSTS50076.")

    # Invalid pill "CRITICAL" is clamped to fallback Tier 1 pill ("FAIL")
    bad_pill_ollama = _FakeOllama(
        online=True,
        response=json.dumps(
            {
                "suggested_pill": "CRITICAL",
                "finding": "Sign-in blocked with AADSTS50076.",
                "likely_cause": "Conditional Access requires MFA re-verification.",
                "recommended_next_step": "Guide user through Authenticator prompt.",
            }
        ),
    )
    note = svc.build_diagnosis_note(ctx, rec, use_ollama=True, ollama_client=bad_pill_ollama)
    assert note.engine == "ollama"
    assert note.suggested_pill in VALID_PILLS
    assert note.suggested_pill == "FAIL"
    assert "Finding: Sign-in blocked with AADSTS50076." in note.markdown_block

    # Timeout and malformed JSON fall back silently to Tier 1 rules
    timeout_note = svc.build_diagnosis_note(
        ctx, rec, use_ollama=True, ollama_client=_FakeOllama(online=True, response=TimeoutError("timeout"))
    )
    assert timeout_note.engine == "rules"
    assert timeout_note.suggested_pill == "FAIL"

    bad_json_note = svc.build_diagnosis_note(
        ctx, rec, use_ollama=True, ollama_client=_FakeOllama(online=True, response="{broken")
    )
    assert bad_json_note.engine == "rules"


def test_offscreen_qtextdocument_atomic_undo_mismatch_guard_and_detached_parity(
    qapp: QApplication,
) -> None:
    shared_diag = M365DiagnosisService()
    launcher = M365LauncherWidget(diagnosis_service=shared_diag)
    editor_a = TechPadEditor(101, None)
    editor_a.setPlainText("Initial client A notes.")

    editor_b = TechPadEditor(202, None)
    editor_b.setPlainText("Initial client B notes.")

    statuses: list[str] = []
    launcher.status_message_requested.connect(lambda msg, _ms: statuses.append(msg))

    try:
        launcher.set_active_ticket(
            editor=editor_a,
            ticket_data={"id": 101, "ticket_number": "INC-101", "title": "Lockout"},
        )
        rec = shared_diag.summarize_execution(
            "101", "M365.ENTRA.USER_IDENTITY", "Get-UserIdentity", "a@alpine.example",
            "synthetic", {"userPrincipalName": "a@alpine.example", "accountEnabled": True}, status="success",
        )
        shared_diag.set_latest_record(rec)
        launcher._sync_diagnosis_link_ui()
        assert launcher.btn_insert_diagnosis.isEnabled() is True
        assert launcher.lbl_diagnosis_linked.text() == "🔗 Linked [Synthetic]"

        note = DiagnosisNote(
            suggested_pill="PASS",
            finding="User is enabled.",
            likely_cause="No lockout found.",
            recommended_next_step="Verify password.",
            markdown_block="[PASS] M365 Diagnostic: Get-UserIdentity (a@alpine.example) [Synthetic]\n- Finding: User is enabled.",
            engine="rules",
            elapsed_ms=4,
        )

        # Atomic insertion into active ticket A + single doc.undo() restores exact initial state
        before_text = launcher.ticket_editor.toPlainText()
        assert launcher.insert_diagnosis_note_into_document("101", note) is True
        assert "M365 Diagnostic: Get-UserIdentity" in launcher.ticket_editor.toPlainText()
        assert any("Diagnosis inserted via Offline Rules" in s for s in statuses)

        launcher.ticket_editor.document().undo()
        QCoreApplication.processEvents()
        assert launcher.ticket_editor.toPlainText() == before_text

        # Ticket mismatch guard: switching to ticket B prevents inserting ticket A's note into B
        launcher.set_active_ticket(
            editor=editor_b,
            ticket_data={"id": 202, "ticket_number": "INC-202", "title": "Other"},
        )
        assert launcher.insert_diagnosis_note_into_document("101", note) is False
        assert launcher.ticket_editor.toPlainText() == "Initial client B notes."

        # Unlink clears ticket A record cleanly
        launcher.set_active_ticket(
            editor=editor_a,
            ticket_data={"id": 101, "ticket_number": "INC-101", "title": "Lockout"},
        )
        launcher.unlink_active_ticket_diagnosis()
        assert shared_diag.get_latest_record("101") is None
        assert launcher.btn_insert_diagnosis.isEnabled() is False

        # Worker run emits finished with expected ticket_id and seq
        rec_w = shared_diag.summarize_execution(
            "101", "M365.ENTRA.USER_IDENTITY", "Get-UserIdentity", "a@alpine.example",
            "synthetic", {"userPrincipalName": "a@alpine.example"}, status="success",
        )
        worker = M365DiagnosisWorker(
            shared_diag,
            _ctx("101", "Lockout", "Check a@alpine.example"),
            rec_w,
            request_seq=7,
            use_ollama=False,
        )
        emitted: list[tuple[str, int, object]] = []
        worker.signals.finished.connect(lambda tid, seq, n: emitted.append((tid, seq, n)))
        worker.run()
        assert len(emitted) == 1
        assert emitted[0][0] == "101" and emitted[0][1] == 7
        assert isinstance(emitted[0][2], DiagnosisNote)

        # DetachedTicketWindow parity check
        detached = DetachedTicketWindow(action_handlers={"m365_diagnosis_service": shared_diag})
        try:
            assert hasattr(detached, "_insert_m365_diagnosis_note")
            m365 = detached._init_m365_workspace()
            assert m365.diagnosis_service is shared_diag
            assert hasattr(m365, "btn_insert_diagnosis")
            assert hasattr(m365, "lbl_diagnosis_linked")
            assert hasattr(m365, "btn_unlink_diagnosis")
        finally:
            detached.shutdown_embedded_workspaces()
            detached.close()
            detached.deleteLater()
            QCoreApplication.processEvents()
    finally:
        launcher.shutdown()
        launcher.close()
        launcher.deleteLater()
        editor_a.deleteLater()
        editor_b.deleteLater()
        QCoreApplication.processEvents()
