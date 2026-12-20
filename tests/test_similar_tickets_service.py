"""Offline unit, async worker, UI drawer, Detached parity, and AST tests for Similar Solved Tickets."""

import ast
import io
import json
from pathlib import Path
import re
import urllib.error

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest

from src.core.global_shortcuts import match_global_shortcut
from src.database.connection import DatabaseManager
from src.database.history_fts import HistorySearchResult
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.ollama_client import OllamaClient
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.similar_tickets_service import (
    SimilarTicketMatch,
    SimilarTicketsService,
)
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContext, TicketContextBuilder, TicketContextRequest
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.main_window import TechPadMainWindow


def _build_ctx(
    *,
    ticket_id: str = "10",
    title: str = "Exchange mailbox sync error 0x80070005",
    body: str = "User jdoe@contoso.com cannot connect to Outlook mailbox.",
) -> TicketContext:
    builder = TicketContextBuilder(TechToolsService)
    return builder.build(
        TicketContextRequest(
            ticket_id=ticket_id,
            title=title,
            plain_text=body,
        )
    )


class _FakeOllama:
    def __init__(self, *, online: bool = False, vec=None, embed_exc: Exception | None = None, chat_reply: str = "") -> None:
        self._online = online
        self._vec = vec if vec is not None else [0.1, 0.2, 0.3]
        self._embed_exc = embed_exc
        self._chat_reply = chat_reply
        self.embed_calls: list[tuple[str, str, int, float]] = []
        self.chat_calls: list[tuple[str, str, int, float]] = []
        self.marked_offline = False

    def is_online(self, force: bool = False) -> bool:
        return self._online

    def mark_offline(self) -> None:
        self._online = False
        self.marked_offline = True

    def embed(
        self,
        text: str,
        *,
        model: str = "qwen3-embedding:0.6b",
        num_ctx: int = 2048,
        timeout: float = 10.0,
    ) -> list[float]:
        self.embed_calls.append((text, model, num_ctx, timeout))
        if self._embed_exc is not None:
            self.mark_offline()
            raise self._embed_exc
        return list(self._vec)

    def chat(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        json_schema=None,
        num_ctx: int = 4096,
        temperature: float = 0.1,
        timeout: float = 25.0,
    ) -> str:
        self.chat_calls.append((system_prompt, user_prompt, num_ctx, temperature))
        return self._chat_reply


class _FakeHistoryService:
    def __init__(self, fts_rows=None, hybrid_rows=None) -> None:
        self.fts_rows = list(fts_rows or [])
        self.hybrid_rows = list(hybrid_rows or [])
        self.fts_queries: list[str] = []
        self.hybrid_queries: list[tuple[str, str | None]] = []

    def search_history(self, query: str = "", **kwargs):
        self.fts_queries.append(query)
        return list(self.fts_rows), len(self.fts_rows)

    def search_history_hybrid(self, query: str = "", *, model_id: str | None = None, **kwargs):
        self.hybrid_queries.append((query, model_id))
        return list(self.hybrid_rows), len(self.hybrid_rows)


# ---------------------------------------------------------------------------
# 1. Pure-Python SimilarTicketsService & OllamaClient.embed() unit tests
# ---------------------------------------------------------------------------


def test_excludes_active_ticket_id_from_results():
    fts = [
        HistorySearchResult(
            id=10,
            ticket_number="INC-1010",
            client="Contoso",
            title="Exchange mailbox sync error 0x80070005",
            tags="",
            archived_at="2026-11-01 10:00",
            snippet_html="jdoe@contoso.com error 0x80070005",
        ),
        HistorySearchResult(
            id=22,
            ticket_number="INC-1022",
            client="Contoso",
            title="Past Outlook permission fix",
            tags="RESOLVED",
            archived_at="2026-10-15 09:00",
            snippet_html="Fixed mailbox permissions for contoso.com RESOLVED",
        ),
    ]
    svc = SimilarTicketsService(_FakeHistoryService(fts_rows=fts), _FakeOllama(online=False))
    matches = svc.find_similar(_build_ctx(ticket_id="10"))
    assert [m.ticket_id for m in matches] == ["22"]
    assert matches[0].mode == "offline_fts"


def test_returns_empty_for_short_or_boilerplate_notes_without_calling_ollama():
    ollama = _FakeOllama(online=True)
    hist = _FakeHistoryService(
        fts_rows=[
            HistorySearchResult(
                id=99,
                ticket_number="INC-99",
                client="Contoso",
                title="Should not run",
                tags="",
                archived_at="2026-11-01",
                snippet_html="snippet",
            )
        ]
    )
    svc = SimilarTicketsService(hist, ollama)

    ctx_short = _build_ctx(ticket_id="1", title="Hi", body="[image] PASS RESOLVED ok")
    assert svc.find_similar(ctx_short) == []
    assert ollama.embed_calls == []
    assert hist.fts_queries == []


def test_offline_fts_entity_overlap_boost_ranks_shared_domain_and_error_higher():
    fts = [
        HistorySearchResult(
            id=1,
            ticket_number="INC-101",
            client="Fabrikam",
            title="Generic Outlook sync troubleshooting",
            tags="",
            archived_at="2026-11-02 12:00",
            snippet_html="Cleared OST cache for user",
        ),
        HistorySearchResult(
            id=2,
            ticket_number="INC-102",
            client="Contoso",
            title="Outlook 0x80070005 permission fix",
            tags="RESOLVED",
            archived_at="2026-11-01 08:00",
            snippet_html="Re-granted FullAccess for alice@contoso.com 0x80070005 RESOLVED",
        ),
    ]
    svc = SimilarTicketsService(_FakeHistoryService(fts_rows=fts), _FakeOllama(online=False))
    matches = svc.find_similar(_build_ctx(ticket_id="50"))

    assert len(matches) == 2
    assert matches[0].ticket_id == "2"
    assert matches[0].mode == "offline_fts"
    assert "Entity" in matches[0].match_reasons
    assert "FTS5" in matches[0].match_reasons
    assert "RESOLVED" in matches[0].match_reasons
    assert matches[0].is_resolved is True


def test_online_hybrid_rrf_and_timeout_fallback_to_offline_fts():
    fts = [
        HistorySearchResult(
            id=11,
            ticket_number="INC-111",
            client="Contoso",
            title="FTS hit",
            tags="",
            archived_at="2026-11-01",
            snippet_html="mailbox sync",
            match_type="exact",
        ),
    ]
    hybrid = [
        HistorySearchResult(
            id=12,
            ticket_number="INC-112",
            client="Contoso",
            title="Semantic RRF hit",
            tags="RESOLVED",
            archived_at="2026-11-02",
            snippet_html="Autodiscover credential prompt fixed RESOLVED",
            match_type="semantic",
        ),
        HistorySearchResult(
            id=11,
            ticket_number="INC-111",
            client="Contoso",
            title="FTS hit",
            tags="",
            archived_at="2026-11-01",
            snippet_html="mailbox sync",
            match_type="both",
        ),
    ]

    # Online Hybrid RRF fuses both lists
    ollama_ok = _FakeOllama(online=True)
    hist_ok = _FakeHistoryService(fts_rows=fts, hybrid_rows=hybrid)
    svc_ok = SimilarTicketsService(hist_ok, ollama_ok)
    matches = svc_ok.find_similar(_build_ctx(ticket_id="99"), limit=5)

    assert len(ollama_ok.embed_calls) == 1
    assert ollama_ok.embed_calls[0][1] == "qwen3-embedding:0.6b"
    assert ollama_ok.embed_calls[0][2] == 2048
    assert len(matches) == 2
    assert all(m.mode == "hybrid_rrf" for m in matches)
    assert any("Semantic" in m.match_reasons for m in matches)

    # Timeout during embed() marks client offline and falls back cleanly to offline_fts
    ollama_timeout = _FakeOllama(online=True, embed_exc=TimeoutError("timed out"))
    svc_fb = SimilarTicketsService(_FakeHistoryService(fts_rows=fts, hybrid_rows=hybrid), ollama_timeout)
    fb_matches = svc_fb.find_similar(_build_ctx(ticket_id="99"), limit=5)
    assert ollama_timeout.marked_offline is True
    assert len(fb_matches) == 1
    assert fb_matches[0].ticket_id == "11"
    assert fb_matches[0].mode == "offline_fts"


def test_compute_signature_stability_and_change_sensitivity():
    svc = SimilarTicketsService(_FakeHistoryService())
    ctx1 = _build_ctx(ticket_id="5", title="VPN error 789", body="Cannot connect L2TP")
    ctx2 = _build_ctx(ticket_id="5", title="VPN error 789", body="Cannot connect L2TP")
    ctx3 = _build_ctx(ticket_id="5", title="VPN error 809", body="Cannot connect L2TP")
    ctx4 = _build_ctx(ticket_id="5", title="VPN error 789", body="Cannot connect IKEv2")

    assert svc.compute_signature(ctx1) == svc.compute_signature(ctx2)
    assert svc.compute_signature(ctx1) != svc.compute_signature(ctx3)
    assert svc.compute_signature(ctx1) != svc.compute_signature(ctx4)


def test_summarize_resolution_online_and_offline_checklist_fallback():
    ctx = _build_ctx(ticket_id="10", title="Print spooler crash", body="Printer offline")

    # Online Ollama qwen3.5:4b path
    ollama_on = _FakeOllama(
        online=True,
        chat_reply="• Cause: Corrupted spooler queue file.\n• Fix: Cleared C:\\Windows\\System32\\spool\\PRINTERS.",
    )
    svc_on = SimilarTicketsService(_FakeHistoryService(), ollama_on)
    summary_on, engine_on = svc_on.summarize_resolution(ctx, "Spooler crash", "notes")
    assert engine_on == "ollama"
    assert "Cause:" in summary_on and "Fix:" in summary_on
    assert ollama_on.chat_calls[0][2] == 4096
    assert ollama_on.chat_calls[0][3] == 0.1

    # Offline deterministic checklist / RESOLVED extraction
    svc_off = SimilarTicketsService(_FakeHistoryService(), _FakeOllama(online=False))
    past_text = (
        "Initial triage\n"
        "[ ] Unchecked step\n"
        "[x] Stopped spooler service\n"
        "[✓] Cleared PRINTERS queue folder\n"
        "RESOLVED Verified test page prints\n"
    )
    summary_off, engine_off = svc_off.summarize_resolution(ctx, "Spooler crash", past_text)
    assert engine_off == "offline_extract"
    assert "Stopped spooler service" in summary_off
    assert "Cleared PRINTERS queue folder" in summary_off
    assert "RESOLVED Verified test page prints" in summary_off
    assert "Unchecked step" not in summary_off


def test_ollama_client_embed_handles_fallback_and_offline(monkeypatch):
    client = OllamaClient(base_url="http://127.0.0.1:11434")

    class _Resp:
        def __init__(self, body: dict):
            self._data = json.dumps(body).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def read(self):
            return self._data

    calls: list[str] = []

    def _fake_urlopen(req, timeout=0):
        calls.append(req.full_url)
        if req.full_url.endswith("/api/embed"):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b""))
        return _Resp({"embedding": [0.25, 0.75]})

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    vec = client.embed("hello world", model="qwen3-embedding:0.6b")
    assert vec == [0.25, 0.75]
    assert calls == [
        "http://127.0.0.1:11434/api/embed",
        "http://127.0.0.1:11434/api/embeddings",
    ]

    # Timeout marks offline and re-raises
    def _timeout_urlopen(req, timeout=0):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", _timeout_urlopen)
    client._online = True
    with pytest.raises(TimeoutError):
        client.embed("hello")
    assert client.is_online() is False


# ---------------------------------------------------------------------------
# 2. UI Drawer, Stale Sequence Guard, Ctrl+Alt+S Shortcut & Detached Parity
# ---------------------------------------------------------------------------


@pytest.fixture
def workspace(qapp, tmp_path):
    db_file = tmp_path / "similar_tickets_test.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    win.show()
    qapp.processEvents()
    yield win, scratch_service, manager
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


def test_stale_request_seq_guard_discards_out_of_order_results(workspace, qapp):
    win, _svc, _mgr = workspace
    win._open_similar_tickets()
    qapp.processEvents()

    win._similar_request_seq = 5
    stale_match = [
        SimilarTicketMatch(
            ticket_id="999",
            title="Stale Result",
            updated_at="2026-11-01",
            snippet="Should be discarded",
            score=0.9,
            match_reasons=("FTS5",),
            mode="offline_fts",
            is_resolved=True,
        )
    ]
    win._on_similar_tickets_ready(4, "oldsig", stale_match)
    assert "999" not in win.history_drawer._similar_cards

    fresh_match = [
        SimilarTicketMatch(
            ticket_id="777",
            title="Fresh Result",
            updated_at="2026-11-02",
            snippet="Should render",
            score=0.95,
            match_reasons=("Entity", "FTS5"),
            mode="offline_fts",
            is_resolved=True,
        )
    ]
    win._on_similar_tickets_ready(5, "newsig", fresh_match)
    assert "777" in win.history_drawer._similar_cards
    assert "999" not in win.history_drawer._similar_cards


def _wait_until(qapp, predicate, timeout_ms: int = 2500) -> None:
    elapsed = 0
    step = 25
    while elapsed < timeout_ms:
        qapp.processEvents()
        if predicate():
            return
        QTest.qWait(step)
        elapsed += step
    qapp.processEvents()


def test_ctrl_alt_s_shortcut_drawer_mode_and_split_recap_actions(workspace, qapp, monkeypatch):
    win, scratch_service, _mgr = workspace

    assert match_global_shortcut(Qt.Key_S, has_ctrl=True, has_shift=False, has_alt=True) == "open_similar_tickets"

    # Seed an archived resolved ticket matching active ticket content
    arch = scratch_service.create_ticket(
        ticket_number="INC-4040",
        client_name="Contoso",
        title="OneDrive sync stuck error 0x80070005",
        content_html="<p>[x] Reset OneDrive.exe /reset<br>RESOLVED Sync healthy</p>",
    )
    scratch_service.archive_ticket(arch["id"])

    active_ed = win._get_underlying_tab_editor()
    assert active_ed is not None
    scratch_service.update_metadata(
        scratchpad_id=active_ed.scratchpad_id,
        ticket_number="INC-5050",
        client_name="Contoso",
        title="OneDrive sync stuck error 0x80070005",
    )
    active_ed.setPlainText("User alice@contoso.com sees OneDrive sync error 0x80070005.")
    qapp.processEvents()

    # Keep test 100% offline
    monkeypatch.setattr(OllamaClient, "is_online", lambda self, force=False: False)

    # Trigger Ctrl+Alt+S via global eventFilter
    QTest.keyClick(active_ed, Qt.Key_S, Qt.ControlModifier | Qt.AltModifier)
    _wait_until(qapp, lambda: str(arch["id"]) in win.history_drawer._similar_cards)

    assert win.history_drawer.isVisible() is True
    assert win.history_drawer.is_similar_mode is True
    assert win.history_drawer.btn_mode_similar.isChecked() is True
    assert str(arch["id"]) in win.history_drawer._similar_cards

    card = win.history_drawer._similar_cards[str(arch["id"])]
    # Click ✨ for on-demand 2-bullet offline recap
    card.btn_recap.click()
    _wait_until(
        qapp,
        lambda: card.lbl_recap.isVisible() and "Reset OneDrive.exe /reset" in card.lbl_recap.text(),
    )
    assert card.lbl_recap.isVisible() is True
    assert "Reset OneDrive.exe /reset" in card.lbl_recap.text()

    # Click ◫ to restore into Side-by-Side Split View
    card.btn_split.click()
    qapp.processEvents()
    assert win.secondary_tab_widget.isVisible() is True
    split_ids = [win.secondary_tab_widget.get_scratchpad_id_at(i) for i in range(win.secondary_tab_widget.count())]
    assert arch["id"] in split_ids


def test_detached_window_similar_tickets_parity(workspace, qapp, monkeypatch):
    win, scratch_service, _mgr = workspace
    monkeypatch.setattr(OllamaClient, "is_online", lambda self, force=False: False)

    arch = scratch_service.create_ticket(
        ticket_number="INC-8080",
        client_name="Fabrikam",
        title="Teams audio crackling error",
        content_html="<p>[x] Updated Realtek driver<br>RESOLVED Audio clear</p>",
    )
    scratch_service.archive_ticket(arch["id"])

    ticket_b = scratch_service.create_ticket(
        ticket_number="INC-8081",
        client_name="Fabrikam",
        title="Teams audio crackling on call",
        content_html="<p>User at fabrikam.com reports Teams audio crackling.</p>",
    )
    det_ed = win._create_editor(ticket_b["id"], ticket_b["content_html"])
    idx_b = win.tab_widget.add_ticket_tab(ticket_b, det_ed)
    win.tab_widget.setCurrentIndex(idx_b)
    qapp.processEvents()

    detached = win.detach_active_ticket()
    assert detached is not None
    detached.show()
    qapp.processEvents()

    # Trigger Detached Ctrl+Alt+S slot directly
    detached._open_similar_tickets()
    _wait_until(
        qapp,
        lambda: detached.history_drawer is not None and str(arch["id"]) in detached.history_drawer._similar_cards,
    )

    assert detached.history_drawer is not None
    assert detached.history_drawer.isVisible() is True
    assert detached.history_drawer.is_similar_mode is True
    assert str(arch["id"]) in detached.history_drawer._similar_cards

    # Stale request_seq guard on Detached
    detached._similar_request_seq = 9
    detached._on_similar_tickets_ready(
        8,
        "stale",
        [
            SimilarTicketMatch(
                ticket_id="12345",
                title="Stale Detached",
                updated_at="",
                snippet="",
                score=0.5,
                match_reasons=("FTS5",),
                mode="offline_fts",
                is_resolved=True,
            )
        ],
    )
    assert "12345" not in detached.history_drawer._similar_cards


# ---------------------------------------------------------------------------
# 3. Architectural Isolation AST Checks
# ---------------------------------------------------------------------------


def test_similar_tickets_service_is_pure_python():
    root = Path(__file__).resolve().parent.parent
    rel_path = "src/services/similar_tickets_service.py"
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6"), f"PySide6 imported in {rel_path}"
                assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("PySide6"), f"PySide6 imported in {rel_path}"
            assert mod != "sqlite3", f"sqlite3 imported in {rel_path}"


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/ui/components/history_drawer.py",
        "src/ui/components/similar_tickets_worker.py",
    ],
)
def test_ui_similar_modules_have_zero_sqlite3_or_raw_sql(rel_path):
    root = Path(__file__).resolve().parent.parent
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bCREATE\s+TABLE\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value), f"Raw SQL string in {rel_path}: {node.value[:80]!r}"
