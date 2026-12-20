"""Tests for Prompt 4: On-Demand Screenshot Vision OCR -> FTS5 History Search & Detached Window Parity."""

from __future__ import annotations

import ast
import base64
import io
import json
from pathlib import Path
import re
import sqlite3
import time
import urllib.error

from PIL import Image
import pytest
from PySide6.QtCore import QCoreApplication, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QTextCursor
from PySide6.QtWidgets import QApplication

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    DEFAULT_OLLAMA_NUM_CTX,
    OLLAMA_ACTION_REGISTRY,
    ScreenshotOcrResult,
    build_searchable_ocr_text,
)
from src.database.connection import DatabaseManager
from src.database.history_fts import HistorySearchResult, search_history
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.image_service import ImageService
from src.services.ollama_action_service import extract_screenshot_ocr
from src.services.ollama_client import OllamaClient, OllamaClientError
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.history_search_page import HistoryItemDelegate, _RESULT_ROLE
from src.ui.main_window import TechPadMainWindow


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _pump_until(predicate, timeout_s: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.015)
    QCoreApplication.processEvents()
    assert predicate(), "Timed out waiting for async UI condition"


def _make_jpeg_bytes(width: int = 240, height: int = 160, color: tuple[int, int, int] = (22, 44, 88)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_migration_preserves_blobs_and_cascade_syncs_ocr_fts(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_upgrade.db"
    legacy_conn = sqlite3.connect(str(db_file))
    legacy_conn.executescript(
        """
        CREATE TABLE scratchpads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_number TEXT NOT NULL,
            client_name TEXT DEFAULT '',
            title TEXT DEFAULT '',
            content_html TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            tab_order INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE scratchpad_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scratchpad_id INTEGER NOT NULL,
            image_name TEXT NOT NULL,
            image_data BLOB NOT NULL,
            mime_type TEXT DEFAULT 'image/jpeg',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(scratchpad_id) REFERENCES scratchpads(id) ON DELETE CASCADE
        );
        CREATE TABLE app_session (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            active_scratchpad_id INTEGER,
            window_geometry TEXT DEFAULT '',
            history_drawer_open INTEGER DEFAULT 0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    legacy_blob = _make_jpeg_bytes(160, 100)
    legacy_conn.execute(
        "INSERT INTO scratchpads (id, ticket_number, client_name, title, content_html, status) VALUES (1, 'INC-501', 'Alpine', 'Legacy', '<p>Original note</p>', 'archived')"
    )
    legacy_conn.execute(
        "INSERT INTO scratchpad_images (id, scratchpad_id, image_name, image_data) VALUES (10, 1, 'legacy.jpg', ?)",
        (legacy_blob,),
    )
    legacy_conn.commit()
    legacy_conn.close()

    # Run idempotent init_database twice
    db_mgr = DatabaseManager(db_file)
    try:
        init_database(db_mgr)
        init_database(db_mgr)

        conn = db_mgr.get_connection()
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpad_images)").fetchall()}
        assert {"ocr_summary", "ocr_text", "ocr_model", "ocr_updated_at"}.issubset(cols)

        img_repo = ImageRepository(db_mgr)
        assert img_repo.get_image_blob("legacy.jpg", scratchpad_id=1) == legacy_blob

        # UPDATE triggers FTS5 sync
        assert img_repo.update_image_ocr(
            "image://local/legacy.jpg",
            "Legacy screen caption",
            "Error 0x80070005 Access Denied",
            "qwen3.5:4b",
            "2026-12-13T10:00:00Z",
            scratchpad_id=1,
        )
        fts_hits = conn.execute(
            "SELECT rowid FROM scratchpad_images_ocr_fts WHERE scratchpad_images_ocr_fts MATCH '\"0x80070005\"*'"
        ).fetchall()
        assert [r[0] for r in fts_hits] == [10]

        # Parent scratchpad ON DELETE CASCADE removes image row AND cleans FTS5 with zero orphans
        sp_repo = ScratchpadRepository(db_mgr)
        sp_repo.delete_permanently(1)
        fts_after = conn.execute(
            "SELECT rowid FROM scratchpad_images_ocr_fts WHERE scratchpad_images_ocr_fts MATCH '\"0x80070005\"*'"
        ).fetchall()
        assert fts_after == []
        conn.execute("INSERT INTO scratchpad_images_ocr_fts(scratchpad_images_ocr_fts) VALUES('integrity-check')")
    finally:
        db_mgr.close()


def test_runtime_contract_downscaling_fenced_recovery_and_offline_handling(tmp_path: Path) -> None:
    captured_payloads: list[dict] = []
    oversized_bytes = _make_jpeg_bytes(3200, 1800)

    def _fenced_transport(req, timeout):
        body = json.loads(req.data.decode("utf-8"))
        captured_payloads.append(body)
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": "```json\n"
                    + json.dumps(
                        {
                            "caption": "Conditional Access MFA challenge blocked user login.",
                            "extracted_text": "Sign-in failed\nError Code: AADSTS50076\nUser: jdoe@alpine.example",
                            "error_codes": ["AADSTS50076"],
                            "upns_or_emails": ["jdoe@alpine.example"],
                            "hostnames": ["ALPINE-LAPTOP-09"],
                        }
                    )
                    + "\n```"
                }
            }
        )

    res = extract_screenshot_ocr(
        oversized_bytes,
        base_url="http://localhost:11434",
        model=DEFAULT_OLLAMA_CHAT_MODEL,
        transport=_fenced_transport,
    )
    assert isinstance(res, ScreenshotOcrResult)
    assert res.error_codes == ["AADSTS50076"]
    assert res.upns_or_emails == ["jdoe@alpine.example"]
    assert res.hostnames == ["ALPINE-LAPTOP-09"]

    assert len(captured_payloads) == 1
    sent = captured_payloads[0]
    assert sent["model"] == DEFAULT_OLLAMA_CHAT_MODEL
    assert sent["think"] is False
    assert sent["stream"] is False
    assert sent["options"]["num_ctx"] == DEFAULT_OLLAMA_NUM_CTX
    assert sent["options"]["temperature"] == 0.0
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][0]["content"] == OLLAMA_ACTION_REGISTRY["screenshot_vision_ocr"].system_prompt
    assert isinstance(sent["format"], dict)

    # Verify sent image was downscaled in memory to <= 1600 px on longest edge
    sent_b64 = sent["messages"][1]["images"][0]
    sent_raw = base64.b64decode(sent_b64)
    with Image.open(io.BytesIO(sent_raw)) as sent_img:
        assert max(sent_img.size) <= 1600

    # Verify DB JPEG blob remains untouched and original byte-for-byte
    db_mgr = DatabaseManager(tmp_path / "ocr_blob_intact.db")
    try:
        init_database(db_mgr)
        sp_repo = ScratchpadRepository(db_mgr)
        img_repo = ImageRepository(db_mgr)
        img_svc = ImageService(img_repo)
        sid = sp_repo.create("INC-900", "Alpine", "Login", "<p>Hi</p>", status="archived")
        img_repo.save_image(sid, "bigshot.jpg", oversized_bytes)

        saved_payload = img_svc.index_screenshot_ocr(
            "bigshot.jpg",
            scratchpad_id=sid,
            transport=_fenced_transport,
        )
        assert saved_payload["saved"] is True
        assert img_repo.get_image_blob("bigshot.jpg", scratchpad_id=sid) == oversized_bytes

        # Offline connection degrades cleanly with OllamaClientError
        with pytest.raises(OllamaClientError):
            extract_screenshot_ocr(
                oversized_bytes,
                transport=lambda _r, _t: (_ for _ in ()).throw(urllib.error.URLError("refused")),
            )
    finally:
        db_mgr.close()


def test_end_to_end_fts5_history_search_and_badge_rendering(qapp, tmp_path: Path) -> None:
    db_mgr = DatabaseManager(tmp_path / "history_ocr.db")
    try:
        init_database(db_mgr)
        sp_repo = ScratchpadRepository(db_mgr)
        img_repo = ImageRepository(db_mgr)
        img_svc = ImageService(img_repo)

        sid = sp_repo.create(
            "INC-4040",
            "Alpine Ski House",
            "Login issue",
            '<p>User called about login issue</p><p><img src="image://local/shot404.jpg" /></p>',
            status="archived",
        )
        raw_blob = _make_jpeg_bytes(400, 250)
        img_repo.save_image(sid, "shot404.jpg", raw_blob)
        img_repo.update_image_ocr(
            "shot404.jpg",
            "Entra ID MFA prompt required on laptop sign-in.",
            "AADSTS50076 MFA required for jdoe@alpine.example",
            "qwen3.5:4b",
            "2026-12-13T10:15:00Z",
            scratchpad_id=sid,
        )

        # Full error code match in search_history
        hits_full, total_full = search_history(db_mgr.get_connection(), "AADSTS50076")
        assert total_full == 1
        assert len(hits_full) == 1
        assert hits_full[0].id == sid
        assert hits_full[0].matched_in_screenshot is True
        assert "AADSTS50076" in hits_full[0].ocr_snippet

        # Substring numeric token match ("50076") in search_history
        hits_sub, total_sub = search_history(db_mgr.get_connection(), "50076")
        assert total_sub == 1
        assert hits_sub[0].id == sid
        assert hits_sub[0].matched_in_screenshot is True
        assert "50076" in hits_sub[0].ocr_snippet

        # Combined HistoryDrawer query (ScratchpadRepository.search) finds screenshot too
        drawer_hits = sp_repo.search("AADSTS50076", status="archived")
        assert len(drawer_hits) == 1
        assert drawer_hits[0]["id"] == sid
        assert drawer_hits[0]["matched_in_screenshot"] is True
        assert "AADSTS50076" in drawer_hits[0]["ocr_snippet"]

        # Verify HistoryItemDelegate renders the 🖼️ Screenshot Match pill
        delegate = HistoryItemDelegate()
        from PySide6.QtWidgets import QStyleOptionViewItem

        opt = QStyleOptionViewItem()
        opt.rect = opt.rect.__class__(0, 0, 420, 90)
        doc = delegate._build_document(opt, hits_full[0])
        html_out = doc.toHtml()
        assert "Screenshot Match" in doc.toPlainText()
        assert "AADSTS50076" in doc.toPlainText()
    finally:
        db_mgr.close()


def test_non_destructive_indexing_and_detached_window_parity(qapp, tmp_path: Path) -> None:
    db_mgr = DatabaseManager(tmp_path / "detached_ocr.db")
    init_database(db_mgr)
    scratch_repo = ScratchpadRepository(db_mgr)
    img_repo = ImageRepository(db_mgr)
    img_svc = ImageService(img_repo)
    sp_svc = ScratchpadService(scratch_repo, img_svc, TemplateRepository(db_mgr))
    sess_svc = SessionService(SessionRepository(db_mgr), sp_svc)

    transport_calls = 0

    def _mock_vision_transport(req, timeout):
        nonlocal transport_calls
        transport_calls += 1
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "caption": "Entra sign-in blocked with AADSTS50076 for jdoe@alpine.example.",
                            "extracted_text": "AADSTS50076 MFA required for jdoe@alpine.example",
                            "error_codes": ["AADSTS50076"],
                            "upns_or_emails": ["jdoe@alpine.example"],
                            "hostnames": ["ALPINE-WS01"],
                        }
                    )
                }
            }
        )

    win = TechPadMainWindow(sp_svc, img_svc, sess_svc)
    win.show()
    qapp.processEvents()
    try:
        main_ed = win._get_active_editor()
        assert main_ed is not None
        main_ed.setPlainText("Main window ticket note")

        win.create_new_tab()
        det_src_ed = win._get_active_editor()
        assert det_src_ed is not None

        det = win.detach_active_ticket(det_src_ed.scratchpad_id)
        assert det is not None
        det.show()
        qapp.processEvents()

        det_ed = det.get_active_editor()
        assert det_ed is not None
        det_ed.setPlainText("User called about login issue\n")
        qimg = QImage(160, 120, QImage.Format.Format_RGB32)
        qimg.fill(QColor("#1e293b"))
        det_ed.insert_embedded_image(qimg)
        qapp.processEvents()

        # Persist ticket & image
        det.save_requested.emit(det_ed.scratchpad_id)
        qapp.processEvents()
        html_before_ocr = det_ed.toHtml()
        main_html_before = main_ed.toHtml()

        # Locate embedded image position cleanly and verify right-click menu action appears with ZERO HTTP calls
        img_pos = det_ed._find_image_doc_pos("", preferred_pos=-1)
        # Resolve exact image position from document scan
        doc = det_ed.document()
        found_info = None
        for p in range(doc.characterCount()):
            info = det_ed._get_image_info_at_doc_pos(p)
            if info is not None:
                found_info = info
                break
        assert found_info is not None
        img_rect = found_info["rect"]
        menu = det_ed.create_custom_context_menu(img_rect.center())
        action_texts = [a.text() for a in menu.actions()]
        assert any("Index Screenshot Text (Ollama OCR)" in txt for txt in action_texts)
        assert transport_calls == 0

        # Mock DetachedWindow Ollama client & open ScreenshotOcrDialog non-modally
        det._action_handlers["build_ollama_client"] = lambda: OllamaClient(transport=_mock_vision_transport)
        dlg = det_ed.open_screenshot_ocr_dialog(found_info, show_modal=False, auto_start=True)
        assert dlg is not None
        try:
            _pump_until(lambda: transport_calls == 1 and dlg.btn_insert_caption.isEnabled())

            # Non-destructive: HTML MUST NOT be modified automatically on OCR completion
            assert det_ed.toHtml() == html_before_ocr
            assert "AADSTS50076" not in det_ed.toPlainText()

            # Explicit user click: Insert Caption Below Image -> single Ctrl+Z undo reverts cleanly
            dlg.btn_insert_caption.click()
            qapp.processEvents()
            assert "[Screenshot OCR]" in det_ed.toPlainText()
            assert "AADSTS50076" in det_ed.toPlainText()
            assert main_ed.toHtml() == main_html_before

            det_ed.undo()
            qapp.processEvents()
            assert "[Screenshot OCR]" not in det_ed.toPlainText()

            # Archive detached ticket cleanly and verify History Search in DetachedTicketWindow finds it by OCR text
            # Re-check DB OCR persisted cleanly
            stored = img_svc.get_image_ocr(found_info["name"], scratchpad_id=det_ed.scratchpad_id)
            assert stored is not None and "AADSTS50076" in stored["ocr_text"]

            sp_svc.archive_ticket(det_ed.scratchpad_id)
            drawer = det._init_history_drawer()
            assert drawer is not None
            drawer.txt_search.setText("AADSTS50076")
            qapp.processEvents()
            assert drawer.list_tickets.count() == 1
            assert "Screenshot Match" in drawer.list_tickets.item(0).text()
        finally:
            dlg.close()
    finally:
        win.quit_application()
        QApplication.instance().removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        db_mgr.close()


def test_ast_zero_sqlite_and_zero_raw_sql_in_prompt4_ui_and_core() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "core" / "ollama_actions.py",
        repo_root / "src" / "ui" / "components" / "editor.py",
        repo_root / "src" / "ui" / "dialogs" / "screenshot_ocr_dialog.py",
        repo_root / "src" / "ui" / "main_window.py",
        repo_root / "src" / "ui" / "detached_window.py",
    ]
    raw_sql_re = re.compile(
        r"\b(?:SELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+|INSERT\s+INTO\s+\w+\s*\(|UPDATE\s+\w+\s+SET|DELETE\s+FROM\s+\w+|CREATE\s+TABLE)\b",
        re.IGNORECASE,
    )

    for path in targets:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "") != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL string found in {path}: {node.value!r}"
