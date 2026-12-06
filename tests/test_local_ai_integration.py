"""Automated integration and unit tests for the local Ollama AI engine."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, List
import warnings

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.embedding_repository import (
    EmbeddingRepository,
    compute_content_hash,
    html_to_plain_text,
)
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.ai import (
    BackgroundEmbeddingIndexer,
    OllamaHelper,
    OllamaQtBridge,
    OllamaRuntimeConfig,
    PROFILE_DUAL_GPU_8K,
    PROFILE_GPU16K_CPU_EMBED,
    ScreenshotOcrResult,
    TicketHandoff,
)
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog
from src.ui.main_window import TechPadMainWindow


class _MockAsyncOllamaClient:
    """Deterministic async double for ollama.AsyncClient."""

    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.chat_calls: List[dict[str, Any]] = []
        self.embed_calls: List[dict[str, Any]] = []

    async def list(self) -> dict[str, Any]:
        if not self.available:
            raise ConnectionRefusedError("Ollama daemon offline")
        return {"models": [{"name": "qwen3.5:4b"}, {"name": "qwen3-embedding:0.6b"}]}

    async def chat(self, **kwargs: Any) -> dict[str, Any]:
        if not self.available:
            raise ConnectionRefusedError("Ollama daemon offline")
        self.chat_calls.append(kwargs)
        messages = kwargs.get("messages") or []
        has_images = any(bool(msg.get("images")) for msg in messages)
        if has_images:
            payload = ScreenshotOcrResult(
                extracted_text="AADSTS50076: Multi-factor authentication required.",
                error_codes=["AADSTS50076", "0x80070005"],
                summary="Sign-in prompt blocked by conditional access MFA challenge.",
            )
        else:
            payload = TicketHandoff(
                symptom="Shared mailbox fails to load in Outlook.",
                checks_done=["Verified Automapping", "Cleared OST cache"],
                root_cause="Corrupted local Outlook profile OST.",
                next_steps=["Rebuild Outlook mail profile", "Confirm sync with user"],
            )
        return {"message": {"content": payload.model_dump_json()}}

    async def embed(self, **kwargs: Any) -> dict[str, Any]:
        if not self.available:
            raise ConnectionRefusedError("Ollama daemon offline")
        self.embed_calls.append(kwargs)
        inputs = kwargs.get("input") or []
        return {"embeddings": [[1.0, 0.0, 0.0, 0.0] for _ in inputs]}


def _create_services(tmp_path: Path):
    manager = DatabaseManager(tmp_path / "ai_test.db")
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    embedding_repo = EmbeddingRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    return manager, scratch_repo, embedding_repo, scratch_service, img_service, session_service


def test_migration_is_idempotent_and_preserves_existing_tables(tmp_path: Path):
    manager, *_ = _create_services(tmp_path)
    init_database(manager)  # Re-run to confirm idempotency
    conn = manager.get_connection()

    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    assert "scratchpad_embeddings" in tables
    assert "ticket_embeddings" in tables

    settings = {
        r["key"]: r["value"]
        for r in conn.execute(
            "SELECT key, value FROM app_settings WHERE key IN ('ai_vram_profile', 'ai_indexing_paused')"
        ).fetchall()
    }
    assert settings == {
        "ai_vram_profile": "gpu16k_cpu_embed",
        "ai_indexing_paused": "false",
    }
    manager.close()


def test_vram_profiles_enforce_locked_invariants():
    default_cfg = OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED)
    assert default_cfg.chat_model == "qwen3.5:4b"
    assert default_cfg.chat_num_ctx == 16384
    assert default_cfg.chat_think is False
    assert default_cfg.chat_temperature == 0.0
    assert default_cfg.chat_keep_alive == "15m"
    assert default_cfg.embed_model == "qwen3-embedding:0.6b"
    assert default_cfg.embed_num_gpu == 0
    assert default_cfg.embed_num_ctx == 2048
    assert default_cfg.embed_keep_alive == "10m"
    assert default_cfg.embed_batch_size == 8

    dual_cfg = OllamaRuntimeConfig.from_profile(PROFILE_DUAL_GPU_8K)
    assert dual_cfg.chat_num_ctx == 8192
    assert dual_cfg.embed_num_gpu is None
    assert dual_cfg.embed_batch_size == 16


def test_embedding_repository_batch_stale_skip_and_cosine_ranking(tmp_path: Path):
    manager, scratch_repo, emb_repo, *_ = _create_services(tmp_path)
    try:
        id1 = scratch_repo.create("INC-100", "Contoso", "Exchange MFA failure")
        id2 = scratch_repo.create("INC-101", "Fabrikam", "Exchange conditional access")
        id3 = scratch_repo.create("INC-102", "Northwind", "Printer paper jam")
        scratch_repo.create("INC-103", "DeletedCo", "Deleted ticket", status="deleted")

        scratch_repo.update_content(id1, "<p>User blocked on Exchange MFA prompt.</p>")
        scratch_repo.update_content(id2, "<p>Conditional access blocking Exchange ActiveSync.</p>")
        scratch_repo.update_content(id3, "<p>Warehouse Zebra label printer jammed.</p>")

        assert emb_repo.find_related(id1, "qwen3-embedding:0.6b") == []
        assert emb_repo.count_pending("qwen3-embedding:0.6b") == 3

        pending = emb_repo.fetch_pending("qwen3-embedding:0.6b", limit=8)
        hash_map = {sid: h for sid, h, _ in pending}
        assert set(hash_map) == {id1, id2, id3}

        # Include one stale hash alongside valid vectors -> stale item must be skipped
        saved = emb_repo.save_embeddings_batch(
            "qwen3-embedding:0.6b",
            [
                (id1, hash_map[id1], [1.0, 0.0, 0.0]),
                (id2, hash_map[id2], [0.9, 0.43589, 0.0]),
                (id3, "wrong_stale_hash", [0.1, 0.99, 0.0]),
            ],
        )
        assert saved == 2
        assert emb_repo.count_pending("qwen3-embedding:0.6b") == 1

        # Save remaining id3 vector below threshold, id2 above threshold
        emb_repo.save_embeddings_batch(
            "qwen3-embedding:0.6b",
            [(id3, hash_map[id3], [0.05, 0.9987, 0.0])],
        )
        assert emb_repo.count_pending("qwen3-embedding:0.6b") == 0

        hits = emb_repo.find_related(id1, "qwen3-embedding:0.6b", limit=5, min_score=0.25)
        assert [h.scratchpad_id for h in hits] == [id2]
        assert hits[0].score > 0.85

        assert compute_content_hash("Title", html_to_plain_text("<p>Hello&nbsp;World</p>")) == compute_content_hash(
            "Title", "Hello World"
        )
    finally:
        manager.close()


def test_ollama_helper_extract_ocr_embed_and_offline_mode():
    cfg = OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED)
    client = _MockAsyncOllamaClient(available=True)
    helper = OllamaHelper(cfg, client=client)

    assert asyncio.run(helper.is_available()) is True

    handoff = asyncio.run(helper.extract("Shared mailbox broken", schema=TicketHandoff))
    assert isinstance(handoff, TicketHandoff)
    assert handoff.checks_done == ["Verified Automapping", "Cleared OST cache"]

    ocr = asyncio.run(helper.extract_from_image(b"\xff\xd8\xff\xe0fakejpeg", schema=ScreenshotOcrResult))
    assert isinstance(ocr, ScreenshotOcrResult)
    assert "AADSTS50076" in ocr.error_codes

    # Locked num_ctx must not change between text extraction and vision OCR
    assert client.chat_calls[0]["options"]["num_ctx"] == 16384
    assert client.chat_calls[1]["options"]["num_ctx"] == 16384
    assert client.chat_calls[0]["think"] is False

    vecs = asyncio.run(helper.embed(["hello world"]))
    assert len(vecs) == 1
    assert client.embed_calls[0]["options"] == {"num_ctx": 2048, "num_gpu": 0}

    offline_helper = OllamaHelper(cfg, client=_MockAsyncOllamaClient(available=False))
    assert asyncio.run(offline_helper.is_available()) is False


def test_settings_summary_and_history_drawer_ai_controls(qapp, tmp_path: Path):
    manager, scratch_repo, emb_repo, scratch_service, _, session_service = _create_services(tmp_path)
    try:
        dlg = SettingsDialog(
            {
                "ai_vram_profile": PROFILE_GPU16K_CPU_EMBED,
                "ai_indexing_paused": "false",
            },
            ai_status_text="Status: Online • Pending embeddings: 2",
        )
        assert dlg.rb_ai_gpu16k.isChecked()
        assert not dlg.chk_ai_pause_indexing.isChecked()
        assert "Pending embeddings: 2" in dlg.lbl_ai_status.text()

        dlg.rb_ai_dual8k.setChecked(True)
        dlg.chk_ai_pause_indexing.setChecked(True)
        out = dlg.get_settings()
        assert out["ai_vram_profile"] == PROFILE_DUAL_GPU_8K
        assert out["ai_indexing_paused"] == "true"
        dlg.close()

        # Bridge + SummaryFormatterDialog AI Handoff + Append callback
        client = _MockAsyncOllamaClient(available=True)
        bridge = OllamaQtBridge(
            config=OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED),
            helper=OllamaHelper(OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED), client=client),
        )
        appended: List[str] = []
        tid = scratch_repo.create("INC-555", "Acme", "Mailbox issue")
        scratch_repo.update_content(tid, "<p>User cannot open shared mailbox.</p>")
        ticket = scratch_service.get_ticket(tid)
        s_dlg = SummaryFormatterDialog(
            ticket=ticket,
            session_service=session_service,
            ai_bridge=bridge,
            append_to_note_callback=appended.append,
        )
        s_dlg.trigger_ai_handoff()
        # Process events briefly until mock async result populates UI fields
        for _ in range(40):
            qapp.processEvents()
            if s_dlg.lbl_status.text() == "✓ AI Handoff ready":
                break
            asyncio.run(asyncio.sleep(0.01))
        assert s_dlg.lbl_status.text() == "✓ AI Handoff ready"
        assert "Corrupted local Outlook profile OST." in s_dlg.txt_root_cause.toPlainText()
        s_dlg._append_to_note()
        assert len(appended) == 1
        s_dlg.close()
        bridge.shutdown()

        # HistoryDrawer Related Past Notes
        drawer = HistoryDrawer(scratch_service)
        t2 = scratch_repo.create("INC-556", "Beta", "Exchange outage")
        scratch_repo.update_content(t2, "<p>Outlook disconnected from Exchange.</p>")
        pending = emb_repo.fetch_pending("qwen3-embedding:0.6b", limit=10)
        emb_repo.save_embeddings_batch(
            "qwen3-embedding:0.6b",
            [(sid, h, [1.0, 0.0]) for sid, h, _ in pending],
        )
        hits = emb_repo.find_related(tid, "qwen3-embedding:0.6b", limit=5)
        drawer.set_related_notes(hits)
        assert drawer.list_related.count() == 1
        assert "#INC-556" in drawer.list_related.item(0).text()
        drawer.close()
    finally:
        manager.close()


def test_main_window_startup_ocr_offline_degradation_and_clean_shutdown(qapp, tmp_path: Path):
    manager, _, _, scratch_service, img_service, session_service = _create_services(tmp_path)
    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    try:
        QApplication.clipboard().clear()
        editor = win._get_active_editor()
        img = QImage(8, 8, QImage.Format_RGB32)
        img.fill(0x224466)
        editor.insert_embedded_image(img)

        assert win.toolbar.btn_ocr.text() == "📷"

        # 1. Online OCR inserts structured [Screenshot OCR] block with single-step undo
        win.ai_bridge._helper._client = _MockAsyncOllamaClient(available=True)
        win._on_screenshot_ocr_requested()
        for _ in range(40):
            qapp.processEvents()
            if "[Screenshot OCR]" in editor.toPlainText():
                break
            asyncio.run(asyncio.sleep(0.01))
        assert "[Screenshot OCR]" in editor.toPlainText()
        assert "AADSTS50076" in editor.toPlainText()
        editor.undo()
        assert "[Screenshot OCR]" not in editor.toPlainText()

        # 2. Offline Ollama fails gracefully without blocking or crashing
        win.ai_bridge._helper._client = _MockAsyncOllamaClient(available=False)
        win._on_screenshot_ocr_requested()
        for _ in range(40):
            qapp.processEvents()
            if "unavailable" in win.status_bar.currentMessage().lower():
                break
            asyncio.run(asyncio.sleep(0.01))

        assert "unavailable" in win.status_bar.currentMessage().lower()
    finally:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            win.quit_application()
            qapp.removeEventFilter(win)
            win.deleteLater()
            qapp.processEvents()
        thread_warnings = [w for w in caught if "QThread" in str(w.message)]
        assert thread_warnings == []
        manager.close()
