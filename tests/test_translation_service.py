import io
import json
import sys
import types
import urllib.error
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import QApplication

from src.services.translation_service import TranslationResult, TranslationService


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


@pytest.fixture
def fake_argos(monkeypatch):
    """Inject a lightweight stub for argostranslate.translate so tests run offline."""
    calls = []

    def _translate(text: str, from_code: str, to_code: str) -> str:
        calls.append((text, from_code, to_code))
        return f"[ARGOS:{from_code}->{to_code}] {text}"

    pkg_mod = types.ModuleType("argostranslate")
    trans_mod = types.ModuleType("argostranslate.translate")
    trans_mod.translate = _translate
    pkg_mod.translate = trans_mod

    monkeypatch.setitem(sys.modules, "argostranslate", pkg_mod)
    monkeypatch.setitem(sys.modules, "argostranslate.translate", trans_mod)
    return calls


# ---------------------------------------------------------------------------
# Service Layer Tests (Pure Python)
# ---------------------------------------------------------------------------


def test_empty_selection_returns_noop(tmp_path: Path):
    svc = TranslationService(models_dir=tmp_path)
    result = svc.translate_fr_to_en("   \n\t ")
    assert result.translated_text == "   \n\t "
    assert result.engine == "none"
    assert result.used_context is False


def test_ollama_online_uses_sanitized_ticket_context(tmp_path: Path):
    svc = TranslationService(
        ollama_url="http://127.0.0.1:11434",
        ollama_model="qwen3.5:4b",
        models_dir=tmp_path,
    )
    captured_requests = []

    def _fake_urlopen(req, timeout=None):
        captured_requests.append((req.full_url, req.data, timeout))
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        if req.full_url.endswith("/api/chat"):
            return _FakeHTTPResponse(
                {"message": {"content": "The user's shared mailbox is not syncing."}}
            )
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    full_text = (
        "Client: Alpine Ski House\n"
        "Screenshot: image://local/123e4567-e89b-12d3-a456-426614174000\n"
        "La boîte partagée de l'utilisateur ne synchronise pas.\n"
        "UPN: client@alpine.example"
    )
    selected = "La boîte partagée de l'utilisateur ne synchronise pas."
    start = full_text.index(selected)
    end = start + len(selected)

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        result = svc.translate_fr_to_en(
            selected_text=selected,
            ticket_title="INC-4821 - Exchange Online",
            ticket_full_text=full_text,
            selection_start=start,
            selection_end=end,
            use_context=True,
        )

    assert isinstance(result, TranslationResult)
    assert result.engine == "ollama"
    assert result.used_context is True
    assert result.translated_text == "The user's shared mailbox is not syncing."

    # Verify /api/chat payload sanitized image URI and isolated selection
    chat_body = json.loads(captured_requests[1][1].decode("utf-8"))
    assert chat_body["model"] == "qwen3.5:4b"
    assert chat_body.get("think") is False
    user_msg = chat_body["messages"][1]["content"]
    assert "image://local/" not in user_msg
    assert "[image]" in user_msg
    assert "INC-4821 - Exchange Online" in user_msg
    assert f"<selection>\n{selected}\n</selection>" in user_msg


def test_ollama_strips_leaked_think_tags(tmp_path: Path):
    svc = TranslationService(models_dir=tmp_path)

    def _fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": []})
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": "<think>Internal reasoning...</think>\nPassword reset completed."
                }
            }
        )

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        result = svc.translate_fr_to_en("Réinitialisation du mot de passe complétée.", use_context=False)

    assert result.engine == "ollama"
    assert result.translated_text == "Password reset completed."
    assert "<think>" not in result.translated_text


def test_ollama_offline_falls_back_to_python_argos(tmp_path: Path, fake_argos):
    svc = TranslationService(models_dir=tmp_path)

    with patch(
        "urllib.request.urlopen",
        side_effect=urllib.error.URLError("Connection refused"),
    ):
        result = svc.translate_fr_to_en(
            "Le poste ne répond plus après la mise à jour.",
            ticket_title="INC-9001",
            use_context=True,
        )

    assert result.engine == "argos"
    assert result.used_context is False
    assert result.translated_text == "[ARGOS:fr->en] Le poste ne répond plus après la mise à jour."
    assert len(fake_argos) == 1
    assert fake_argos[0][1:] == ("fr", "en")


def test_ollama_chat_failure_invalidates_health_cache_and_falls_back(tmp_path: Path, fake_argos):
    svc = TranslationService(models_dir=tmp_path, health_ttl_sec=60.0)
    calls = {"tags": 0, "chat": 0}

    def _flaky_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            calls["tags"] += 1
            return _FakeHTTPResponse({"models": []})
        calls["chat"] += 1
        raise TimeoutError("Ollama timed out mid-generation")

    with patch("urllib.request.urlopen", side_effect=_flaky_urlopen):
        first = svc.translate_fr_to_en("Compte bloqué dans Entra ID.")
        second = svc.translate_fr_to_en("MFA réinitialisé.")

    assert first.engine == "argos"
    assert second.engine == "argos"
    # Second call should skip /api/chat immediately because cache was invalidated
    assert calls["tags"] == 1
    assert calls["chat"] == 1


def test_context_window_truncates_large_tickets(tmp_path: Path):
    svc = TranslationService(models_dir=tmp_path)
    huge_prefix = "A" * 3000
    target = "Erreur d'authentification."
    huge_suffix = "B" * 3000
    full_text = f"{huge_prefix}{target}{huge_suffix}"
    start = len(huge_prefix)
    end = start + len(target)

    snippet = svc._build_context_window("Ticket #1", full_text, start, end, radius=400)
    assert len(snippet) < 1000
    assert "[SELECTED TEXT]" in snippet
    assert "Ticket #1" in snippet


# ---------------------------------------------------------------------------
# Offscreen QTextDocument / Cursor Safety Tests
# ---------------------------------------------------------------------------


def _apply_translation_to_document(
    doc: QTextDocument,
    start: int,
    end: int,
    original: str,
    translated: str,
    append_below: bool = False,
) -> bool:
    """Reference helper matching the editor callback contract."""
    if doc.toPlainText()[start:end] != original:
        return False

    cursor = QTextCursor(doc)
    cursor.beginEditBlock()
    if append_below:
        cursor.setPosition(end)
        cursor.insertText(f"\n[EN] {translated}")
    else:
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(translated)
    cursor.endEditBlock()
    return True


def test_cursor_replace_supports_single_step_undo(qapp):
    doc = QTextDocument()
    doc.setPlainText("Note: L'utilisateur a oublié son mot de passe.\nAction: À suivre.")
    original = "L'utilisateur a oublié son mot de passe."
    start = doc.toPlainText().index(original)
    end = start + len(original)

    applied = _apply_translation_to_document(
        doc, start, end, original, "The user forgot their password."
    )
    assert applied is True
    assert "The user forgot their password." in doc.toPlainText()

    doc.undo()
    assert original in doc.toPlainText()


def test_stale_selection_guard_prevents_overwrite(qapp):
    doc = QTextDocument()
    doc.setPlainText("Bonjour le monde")
    original = "Bonjour"

    # Simulate user typing while async worker is still running
    doc.setPlainText("Salut le monde")

    applied = _apply_translation_to_document(doc, 0, len(original), original, "Hello")
    assert applied is False
    assert doc.toPlainText() == "Salut le monde"


def test_shift_click_appends_english_below_french(qapp):
    doc = QTextDocument()
    doc.setPlainText("Problème résolu après redémarrage.")
    original = doc.toPlainText()

    applied = _apply_translation_to_document(
        doc,
        0,
        len(original),
        original,
        "Issue resolved after reboot.",
        append_below=True,
    )
    assert applied is True
    assert doc.toPlainText() == "Problème résolu après redémarrage.\n[EN] Issue resolved after reboot."


def test_translation_worker_emits_finished_and_failed(qapp, tmp_path: Path):
    from src.ui.components.translation_worker import TranslationWorker

    class _OkService:
        def translate_fr_to_en(self, **kwargs):
            return TranslationResult(
                translated_text="Password reset completed.",
                engine="argos",
                used_context=False,
                elapsed_ms=12,
            )

    class _FailService:
        def translate_fr_to_en(self, **kwargs):
            raise RuntimeError("offline translation failure")

    results = []
    errors = []

    worker = TranslationWorker(_OkService(), "Mot de passe réinitialisé.", 0, 27)
    worker.signals.finished.connect(lambda res, s, e, orig: results.append((res, s, e, orig)))
    worker.run()
    qapp.processEvents()
    assert len(results) == 1
    assert results[0][0].translated_text == "Password reset completed."
    assert (results[0][1], results[0][2]) == (0, 27)

    fail_worker = TranslationWorker(_FailService(), "Test", 0, 4)
    fail_worker.signals.failed.connect(lambda msg: errors.append(msg))
    fail_worker.run()
    qapp.processEvents()
    assert errors == ["offline translation failure"]


def test_main_window_translation_replace_append_and_stale_guard(qapp, tmp_path: Path):
    from src.database.connection import DatabaseManager
    from src.database.migrations import init_database
    from src.repositories.image_repository import ImageRepository
    from src.repositories.scratchpad_repository import ScratchpadRepository
    from src.repositories.session_repository import SessionRepository
    from src.services.image_service import ImageService
    from src.services.scratchpad_service import ScratchpadService
    from src.services.session_service import SessionService
    from src.ui.main_window import TechPadMainWindow

    manager = DatabaseManager(tmp_path / "trans_ui.db")
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    win = TechPadMainWindow(scratch_service, img_service, session_service)
    try:
        assert win.toolbar.btn_translate.text() == "🌐"
        assert win.translate_shortcut.key().toString() == "Ctrl+Alt+T"

        editor = win._get_active_editor()
        editor.setPlainText("Bonjour le monde")
        res = TranslationResult(
            translated_text="Hello world",
            engine="ollama",
            used_context=True,
            elapsed_ms=25,
        )

        # Replace selection with single-step undo
        win._on_translation_finished(
            editor.document(), editor, False, res, 0, len("Bonjour le monde"), "Bonjour le monde"
        )
        assert editor.toPlainText() == "Hello world"
        editor.undo()
        assert editor.toPlainText() == "Bonjour le monde"

        # Shift+Click append mode
        win._on_translation_finished(
            editor.document(), editor, True, res, 0, len("Bonjour le monde"), "Bonjour le monde"
        )
        assert editor.toPlainText() == "Bonjour le monde\n[EN] Hello world"

        # Stale edit guard copies translation to clipboard instead of overwriting
        editor.setPlainText("Texte modifié entre-temps")
        win._on_translation_finished(
            editor.document(), editor, False, res, 0, len("Bonjour le monde"), "Bonjour le monde"
        )
        assert editor.toPlainText() == "Texte modifié entre-temps"
        assert QApplication.clipboard().text() == "Hello world"
    finally:
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()


def test_translation_service_accepts_injected_ollama_client_and_ticket_context(tmp_path: Path, fake_argos):
    from src.services.ollama_client import OllamaClient
    from src.services.tech_tools_service import TechToolsService
    from src.services.ticket_context_builder import (
        TicketContextBuilder,
        TicketContextRequest,
    )

    ollama = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3.5:4b")
    svc = TranslationService(ollama=ollama, models_dir=tmp_path)

    full_text = (
        "PASS Verified UPN alice@contoso.com\n"
        "Screenshot: image://local/123e4567-e89b-12d3-a456-426614174000\n"
        "L'utilisateur ne peut pas accéder à sa boîte partagée."
    )
    sel = "L'utilisateur ne peut pas accéder à sa boîte partagée."
    start = full_text.index(sel)
    ctx = TicketContextBuilder(TechToolsService).build(
        TicketContextRequest(
            ticket_id="55",
            title="INC-5555 — Exchange Online",
            plain_text=full_text,
            selection_text=sel,
            selection_start=start,
            selection_end=start + len(sel),
        )
    )

    captured = []

    def _fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/api/tags"):
            return _FakeHTTPResponse({"models": [{"name": "qwen3.5:4b"}]})
        captured.append(json.loads(req.data.decode("utf-8")))
        return _FakeHTTPResponse({"message": {"content": "The user cannot access their shared mailbox."}})

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        res = svc.translate_fr_to_en(ctx, use_context=True)

    assert res.engine == "ollama"
    assert res.used_context is True
    assert res.translated_text == "The user cannot access their shared mailbox."
    prompt = captured[0]["messages"][1]["content"]
    assert "<preserved_tokens>" in prompt
    assert "alice@contoso.com" in prompt
    assert "INC-5555" in prompt
    assert "<context>" in prompt
    assert "[image]" in prompt
    assert "image://local/" not in prompt


def test_ensure_argos_fr_en_installed_raises_when_missing(tmp_path: Path, monkeypatch):
    pkg_mod = types.ModuleType("argostranslate")
    pkg_sub = types.ModuleType("argostranslate.package")
    pkg_sub.get_installed_packages = lambda: []
    pkg_sub.update_package_index = lambda: None
    pkg_sub.get_available_packages = lambda: []
    pkg_mod.package = pkg_sub
    monkeypatch.setitem(sys.modules, "argostranslate", pkg_mod)
    monkeypatch.setitem(sys.modules, "argostranslate.package", pkg_sub)

    svc = TranslationService(models_dir=tmp_path)
    with pytest.raises(RuntimeError, match="fr->en"):
        svc.ensure_argos_fr_en_installed()


def test_global_shortcut_matcher_ctrl_alt_t_no_clash():
    from PySide6.QtCore import Qt
    from src.core.global_shortcuts import match_global_shortcut

    assert match_global_shortcut(Qt.Key_T, has_ctrl=True, has_shift=False, has_alt=True) == "translate_selection"
    assert match_global_shortcut(Qt.Key_T, has_ctrl=False, has_shift=False, has_alt=True) is None
    assert match_global_shortcut(Qt.Key_T, has_ctrl=True, has_shift=True, has_alt=False) is None
    assert match_global_shortcut(Qt.Key_P, has_ctrl=True, has_shift=False, has_alt=False) == "print_active"
    assert match_global_shortcut(Qt.Key_P, has_ctrl=True, has_shift=True, has_alt=False) == "print_split"
    assert match_global_shortcut(Qt.Key_N, has_ctrl=True, has_shift=True, has_alt=False) == "detach_active_ticket"
