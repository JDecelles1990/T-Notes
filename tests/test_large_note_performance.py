"""Performance, lazy-hydration, and layer-isolation regression tests for large notes."""

import ast
import json
from pathlib import Path
import re
from unittest.mock import patch

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPointingDevice, QTextDocument
from PySide6.QtTest import QTest

from src.core.editor_performance import (
    HEAVY_DOCUMENT_CHAR_THRESHOLD,
    LARGE_DOCUMENT_CHAR_THRESHOLD,
    compute_autosave_debounce_ms,
    compute_telemetry_debounce_ms,
    should_pause_decorative_animations,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.editor import TechPadEditor
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# 1. Pure-python threshold & policy tests
# ---------------------------------------------------------------------------


def test_editor_performance_policy_thresholds():
    assert LARGE_DOCUMENT_CHAR_THRESHOLD == 25_000
    assert HEAVY_DOCUMENT_CHAR_THRESHOLD == 60_000

    assert compute_autosave_debounce_ms(0, base_ms=800) == 800
    assert compute_autosave_debounce_ms(24_999, base_ms=800) == 800
    assert compute_autosave_debounce_ms(25_000, base_ms=800) == 1800
    assert compute_autosave_debounce_ms(59_999, base_ms=800) == 1800
    assert compute_autosave_debounce_ms(60_000, base_ms=800) == 2800
    assert compute_autosave_debounce_ms(135_000, base_ms=1500) == 2800

    assert compute_telemetry_debounce_ms(100) == 400
    assert compute_telemetry_debounce_ms(24_999) == 400
    assert compute_telemetry_debounce_ms(25_000) == 750

    assert should_pause_decorative_animations(0, False) is False
    assert should_pause_decorative_animations(24_999, False) is False
    assert should_pause_decorative_animations(100, True) is True
    assert should_pause_decorative_animations(25_000, False) is True
    assert should_pause_decorative_animations(130_000, True) is True


# ---------------------------------------------------------------------------
# 2. sync_document_width() guard & span cleanup tests
# ---------------------------------------------------------------------------


def test_sync_document_width_skips_unchanged_and_unloaded_stubs(qapp):
    editor = TechPadEditor(1, ImageService(None))
    editor.resize(700, 450)
    editor.show()
    qapp.processEvents()

    doc = editor.document()
    initial_width = doc.textWidth()
    assert abs(initial_width - float(editor.viewport().width())) <= 1.0

    set_width_calls = []
    orig_set_text_width = QTextDocument.setTextWidth

    def spy_set_text_width(self_doc: QTextDocument, val: float) -> None:
        if self_doc is doc:
            set_width_calls.append(val)
        return orig_set_text_width(self_doc, val)

    with patch.object(QTextDocument, "setTextWidth", spy_set_text_width):
        # Repeated calls when viewport width has not changed (<= 1.0 px) must be no-ops
        editor.sync_document_width()
        editor.sync_document_width()
        editor.sync_document_width()
        assert set_width_calls == []

        # Simulate narrow width left by shared sidebar while marked as unloaded stub:
        # sync_document_width() skips unloaded stubs completely
        orig_set_text_width(doc, 250.0)
        editor.mark_as_lazy_stub()
        editor.sync_document_width()
        assert set_width_calls == []
        assert doc.textWidth() == 250.0

        # Re-hydrating and calling sync_document_width restores full viewport width once
        editor._content_loaded = True
        editor.sync_document_width()
        assert set_width_calls == [float(editor.viewport().width())]
        editor.sync_document_width()
        assert len(set_width_calls) == 1
        assert abs(doc.textWidth() - float(editor.viewport().width())) <= 1.0

    editor.close()
    editor.deleteLater()


def test_sanitize_layout_html_collapses_empty_spans_preserving_nested_styles():
    raw = (
        '<span>plain wrapper</span>'
        '<span><span style="font-weight:bold; color:#ff0000;">Keep Bold</span> tail</span>'
        '<span style="width:120px;"></span>'
    )
    cleaned = TechPadEditor.sanitize_layout_html(raw)
    assert "plain wrapper" in cleaned
    assert "<span>plain wrapper</span>" not in cleaned
    assert "color:#ff0000" in cleaned
    assert "Keep Bold" in cleaned
    assert cleaned.count("<span") == cleaned.count("</span>")


# ---------------------------------------------------------------------------
# 3. mouseMoveEvent() bypasses anchorAt() during drag-selection
# ---------------------------------------------------------------------------


def test_mouse_move_skips_anchor_at_during_drag_selection(qapp):
    editor = TechPadEditor(1, ImageService(None))
    editor.resize(700, 450)
    editor.setHtml("<p>Visit https://example.com for details</p>" * 40)
    editor.show()
    qapp.processEvents()

    anchor_calls = []
    orig_anchor_at = editor.anchorAt

    def spy_anchor_at(pt: QPoint) -> str:
        anchor_calls.append(pt)
        return orig_anchor_at(pt)

    with patch.object(editor, "anchorAt", side_effect=spy_anchor_at):
        # Simulate drag-selection (LeftButton held during mouse move)
        for x in (20, 60, 120, 180):
            pt = QPointF(float(x), 20.0)
            ev = QMouseEvent(
                QEvent.Type.MouseMove,
                pt,
                pt,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                QPointingDevice.primaryPointingDevice(),
            )
            editor.mouseMoveEvent(ev)
        assert len(anchor_calls) == 0

        # Normal hover without mouse buttons pressed still inspects anchors once per move
        hover_pt = QPointF(80.0, 20.0)
        hover_ev = QMouseEvent(
            QEvent.Type.MouseMove,
            hover_pt,
            hover_pt,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            QPointingDevice.primaryPointingDevice(),
        )
        editor.mouseMoveEvent(hover_ev)
        assert len(anchor_calls) == 1

    editor.close()
    editor.deleteLater()


# ---------------------------------------------------------------------------
# 4 & 5. Lazy-loading 16 heavy tabs + adaptive auto-save + zero data-loss flush
# ---------------------------------------------------------------------------


def _build_heavy_html(lines_count: int = 2350) -> str:
    line = "Troubleshooting Exchange Online &amp; Intune compliance status check line 0123456789ABCDEF"
    body = "".join(f"<p>{i:04d}: {line}</p>" for i in range(lines_count))
    return f"<html><body>{body}</body></html>"


def test_lazy_load_16_heavy_tabs_zero_data_loss_and_adaptive_debounce(qapp, tmp_path):
    db_file = tmp_path / "heavy_16_tabs.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    heavy_html = _build_heavy_html(2350)
    assert len(heavy_html) > 130_000

    ticket_ids = []
    for i in range(16):
        t = scratch_service.create_ticket(
            ticket_number=f"INC-{5000 + i}",
            client_name=f"Client {i}",
            title=f"Heavy Ticket {i}",
        )
        content = heavy_html if i in (0, 3, 15) else f"<p>Ticket {i} short body marker-{i}</p>"
        scratch_service.save_content(t["id"], content, {})
        ticket_ids.append(t["id"])

    # Persist session with tab index 2 focused in primary pane (leaves index 0 and 15 inactive stubs)
    focused_tid = ticket_ids[2]
    session_service.persist_workspace(
        active_scratchpad_id=focused_tid,
        window_geometry="",
        window_opacity=100,
        history_drawer_open=False,
        split_view_active=False,
        split_active_scratchpad_id=None,
        primary_scratchpad_ids=json.dumps(ticket_ids),
        secondary_scratchpad_ids=json.dumps([]),
        split_sizes="",
    )

    window = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    try:
        assert window.tab_widget.count() == 16
        loaded_flags = [
            window.tab_widget.get_editor_at(i)._content_loaded
            for i in range(window.tab_widget.count())
        ]
        # Only the focused tab (index 2) was parsed eagerly on startup
        assert sum(loaded_flags) == 1
        assert window.tab_widget.get_editor_at(2)._content_loaded is True
        assert window.tab_widget.get_editor_at(0)._content_loaded is False
        assert window.tab_widget.get_editor_at(15)._content_loaded is False
        assert window._dirty_scratchpad_ids == set()

        # Flushing all saves must NEVER overwrite inactive unloaded heavy stub tabs
        window._dirty_scratchpad_ids.add(ticket_ids[15])  # even if spuriously marked
        assert window.flush_all_saves() is True
        assert ticket_ids[15] not in window._dirty_scratchpad_ids

        stored_15 = scratch_service.get_ticket(ticket_ids[15])
        assert stored_15 is not None and len(stored_15["content_html"]) > 130_000

        # Switching to the 130K-char inactive tab hydrates it cleanly without marking dirty
        window.tab_widget.setCurrentIndex(15)
        qapp.processEvents()
        heavy_ed = window.tab_widget.get_editor_at(15)
        assert heavy_ed._content_loaded is True
        assert len(heavy_ed.toPlainText()) > 130_000
        assert ticket_ids[15] not in window._dirty_scratchpad_ids

        # Decorative aurora shimmer bars pause automatically on >= 25K char notes
        assert window._toolbar_aurora_bar.is_paused is True
        assert window._statusbar_aurora_bar.is_paused is True

        # Saving session state preserves all 16 primary tab IDs in exact order
        window._save_session_state()
        split_info = session_service.get_split_view_session()
        assert json.loads(split_info["primary_scratchpad_ids"]) == ticket_ids

        # Typing in the 130K-char tab schedules the heavy adaptive auto-save interval (2800 ms)
        heavy_ed.textCursor().insertText("EDITED_HEAVY_END ")
        qapp.processEvents()
        assert ticket_ids[15] in window._dirty_scratchpad_ids
        debouncer = window._debounce_timers[ticket_ids[15]]
        assert debouncer.is_active() is True
        assert debouncer._timer.interval() == 2800

        # Explicit flush persists the edit synchronously
        assert window.flush_all_saves() is True
        assert ticket_ids[15] not in window._dirty_scratchpad_ids
        updated_15 = scratch_service.get_ticket(ticket_ids[15])
        assert "EDITED_HEAVY_END" in updated_15["content_html"]
    finally:
        window.quit_application()
        qapp.removeEventFilter(window)
        window.deleteLater()


# ---------------------------------------------------------------------------
# 6. Static AST check: zero sqlite3 imports & zero raw SQL in src/core & src/ui
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/editor_performance.py",
        "src/core/debouncer.py",
        "src/ui/components/editor.py",
        "src/ui/components/glow_effect.py",
        "src/ui/main_window.py",
    ],
)
def test_no_sqlite3_or_raw_sql_in_core_and_ui(rel_path):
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
            assert not raw_sql_re.search(node.value), f"Unexpected raw SQL in {rel_path}: {node.value[:80]!r}"
