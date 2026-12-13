"""Offline unit & UI tests for Ollama-enhanced Bilingual Summary Formatter & Settings."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.services.ollama_client import OllamaClient
from src.services.summary_formatter_service import (
    FormattedSummary,
    SUMMARY_AUDIENCES,
    SummaryFormatterService,
)
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContextBuilder,
    TicketContextRequest,
)
from src.ui.components.translation_worker import SummaryWorker
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog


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


def _sample_context():
    req = TicketContextRequest(
        ticket_id="4092",
        title="INC-4092 — Contoso — Shared mailbox sync",
        plain_text=(
            "PASS Verified license assignment for alice@contoso.com\n"
            "[x] Cleared OST cache\n"
            "[ ] Confirm sync after 15 minutes\n"
            "GUID: 123e4567-e89b-12d3-a456-426614174000"
        ),
        elapsed_seconds=1800,
        last_m365_summary="Get-MailboxPermission: FullAccess verified",
    )
    return TicketContextBuilder(TechToolsService).build(req)


@pytest.mark.parametrize("audience", SUMMARY_AUDIENCES)
def test_ollama_structured_json_across_audiences(audience: str):
    client = OllamaClient()
    captured: list[dict] = []
    payload = {
        "subject": "[INC-4092] Shared mailbox sync",
        "body_en": "Cleared OST cache for alice@contoso.com and verified FullAccess permissions.",
        "body_fr": "Cache OST vidé pour alice@contoso.com et droits FullAccess vérifiés.",
        "next_steps": ["Confirm sync after 15 minutes"],
    }

    def _fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        captured.append(json.loads(req.data.decode("utf-8")))
        return _FakeHTTPResponse({"message": {"content": json.dumps(payload)}})

    ctx = _sample_context()
    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        summary = SummaryFormatterService.format_with_context(
            ctx,
            audience=audience,
            ollama=client,
            prefer_ollama=True,
        )

    assert isinstance(summary, FormattedSummary)
    assert summary.engine == "ollama"
    assert summary.subject == "[INC-4092] Shared mailbox sync"
    assert summary.next_steps == ("Confirm sync after 15 minutes",)
    assert captured[0]["options"] == {"temperature": 0.2, "num_ctx": 8192}
    assert captured[0]["think"] is False
    assert "format" in captured[0]


def test_combined_text_formatting_for_client_modes():
    summary = FormattedSummary(
        subject="[INC-100] VPN Restored",
        body_en="VPN profile refreshed and verified.",
        body_fr="Profil VPN actualisé et vérifié.",
        next_steps=("Test connection from home Wi-Fi",),
        engine="ollama",
        elapsed_ms=250,
    )

    en = summary.combined_text("client_en")
    assert "VPN profile refreshed and verified." in en
    assert "Next Steps:\n- Test connection from home Wi-Fi" in en
    assert "Profil VPN" not in en

    fr = summary.combined_text("client_fr")
    assert "Profil VPN actualisé et vérifié." in fr
    assert "Prochaines étapes :\n- Test connection from home Wi-Fi" in fr
    assert "VPN profile refreshed" not in fr

    bi = summary.combined_text("client_bilingual")
    assert "--- ENGLISH ---\nVPN profile refreshed and verified." in bi
    assert "--- FRANÇAIS ---\nProfil VPN actualisé et vérifié." in bi
    assert "Next Steps / Prochaines étapes:" in bi

    psa = summary.combined_text("internal_psa")
    assert psa.startswith("Subject: [INC-100] VPN Restored")


def test_malformed_json_and_timeout_fall_back_to_deterministic_template():
    ctx = _sample_context()

    # 1. Malformed JSON
    client_bad_json = OllamaClient()

    def _bad_json_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": []})
        return _FakeHTTPResponse({"message": {"content": "not valid json {"}})

    with patch("urllib.request.urlopen", side_effect=_bad_json_urlopen):
        res1 = SummaryFormatterService.format_with_context(
            ctx, audience="escalation_l2", ollama=client_bad_json, prefer_ollama=True
        )
    assert res1.engine == "template"
    assert "alice@contoso.com" in res1.body_en
    assert "Escalade N2/N3" in res1.body_fr

    # 2. Timeout invalidates cache and falls back cleanly
    client_timeout = OllamaClient(health_ttl_sec=60.0)

    def _timeout_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": []})
        raise TimeoutError("timeout")

    with patch("urllib.request.urlopen", side_effect=_timeout_urlopen):
        res2 = SummaryFormatterService.format_with_context(
            ctx, audience="client_bilingual", ollama=client_timeout, prefer_ollama=True
        )
    assert res2.engine == "template"
    assert client_timeout.is_online() is False


def test_summary_worker_and_dialog_controls(qapp):
    ctx = _sample_context()
    results = []
    worker = SummaryWorker(ctx, audience="client_bilingual", ollama=None, prefer_ollama=False)
    worker.signals.finished.connect(results.append)
    worker.run()
    qapp.processEvents()
    assert len(results) == 1
    assert results[0].engine == "template"

    ticket = {
        "id": 4092,
        "ticket_number": "INC-4092",
        "client_name": "Contoso",
        "title": "Shared mailbox sync",
        "elapsed_seconds": 1800,
        "content_html": "<p>Cleared OST cache.</p>",
    }
    dlg = SummaryFormatterDialog(ticket=ticket, ticket_context=ctx, ollama_client=None)
    try:
        assert dlg.combo_audience.count() == 5
        assert hasattr(dlg, "chk_prefer_ollama")
        assert hasattr(dlg, "lbl_engine_badge")
        dlg.chk_prefer_ollama.setChecked(False)
        dlg.combo_audience.setCurrentIndex(4)  # client_bilingual
        qapp.processEvents()
        # Wait briefly if worker queued on global thread pool
        from PySide6.QtCore import QThreadPool

        QThreadPool.globalInstance().waitForDone(2000)
        qapp.processEvents()
        assert "--- ENGLISH ---" in dlg.preview_edit.toPlainText()
        assert "--- FRANÇAIS ---" in dlg.preview_edit.toPlainText()
        assert "Template" in dlg.lbl_engine_badge.text()
    finally:
        dlg.close()


def test_settings_dialog_persists_ollama_chat_model_and_summary_prefer_ollama(qapp):
    dlg = SettingsDialog(
        current_settings={
            "ollama_base_url": "http://127.0.0.1:11434",
            "ollama_chat_model": "qwen3.5:4b",
            "translation_use_context": "true",
            "summary_prefer_ollama": "false",
        }
    )
    try:
        assert dlg.txt_ollama_model.text() == "qwen3.5:4b"
        assert dlg.chk_summary_prefer_ollama.isChecked() is False
        dlg.txt_ollama_model.setText("qwen3.5:9b")
        dlg.chk_summary_prefer_ollama.setChecked(True)
        out = dlg.get_settings()
        assert out["ollama_chat_model"] == "qwen3.5:9b"
        assert out["ollama_model"] == "qwen3.5:9b"
        assert out["summary_prefer_ollama"] == "true"
        assert out["translation_use_context"] == "true"
    finally:
        dlg.close()


def test_detached_window_and_main_window_capture_context_parity(qapp, tmp_path: Path):
    from src.database.connection import DatabaseManager
    from src.database.migrations import init_database
    from src.repositories.image_repository import ImageRepository
    from src.repositories.scratchpad_repository import ScratchpadRepository
    from src.repositories.session_repository import SessionRepository
    from src.services.image_service import ImageService
    from src.services.scratchpad_service import ScratchpadService
    from src.services.session_service import SessionService
    from src.ui.main_window import TechPadMainWindow

    db = DatabaseManager(tmp_path / "parity_ctx.db")
    init_database(db)
    img_svc = ImageService(ImageRepository(db))
    scratch_svc = ScratchpadService(ScratchpadRepository(db), img_svc)
    session_svc = SessionService(SessionRepository(db), scratch_svc)

    win = TechPadMainWindow(scratch_svc, img_svc, session_svc)
    try:
        editor = win._get_active_editor()
        assert editor is not None
        editor.setPlainText("Vérification de alice@contoso.com")
        cursor = editor.textCursor()
        cursor.setPosition(0)
        cursor.setPosition(12, cursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)

        req = win.capture_active_ticket_request(target_editor=editor)
        assert req is not None
        assert req.selection_text == "Vérification"
        assert req.plain_text == "Vérification de alice@contoso.com"

        det = win._get_or_create_detached_window()
        assert det.toolbar.btn_translate.text() == "🌐"
        assert det._shortcut_translate.key().toString() == "Ctrl+Alt+T"
        assert det._shortcut_send_email.key().toString() == "Ctrl+Alt+M"
        assert hasattr(det.toolbar, "act_summary_dialog")
    finally:
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
