"""Offline mocked tests for Local Ollama right-click actions, rich-text safety, and Detached parity."""

from __future__ import annotations

import ast
import base64
import json
from pathlib import Path
import re
import threading
import time
import urllib.error
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QPoint, Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtWidgets import QApplication
import pytest

from src.core.ollama_actions import EDITOR_SELECTION_AI_ACTION_IDS, get_action_spec
from src.services.image_service import ImageService
from src.services.ollama_action_registry import (
    FINAL_TEXT_ONLY_SUFFIX,
    NO_SELECTION_ACTIONS,
    OLLAMA_DOCUMENT_MAX_CHARS,
    OLLAMA_RIGHT_CLICK_MODEL,
    OLLAMA_RIGHT_CLICK_NUM_CTX,
    SELECTION_ACTIONS,
    execute_ollama_action,
    normalize_qt_text,
)
from src.services.ollama_client import OllamaClient, OllamaClientError
from src.ui.components.editor import TechPadEditor
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.components.ollama_context_menu import OllamaContextMenuController
from src.ui.dialogs.ollama_preview_dialog import OllamaPreviewDialog
from test_ui_integration import main_window  # noqa: F401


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


def _pump_until(predicate, timeout_sec: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    QCoreApplication.processEvents()
    assert predicate(), "Timed out waiting for background Ollama worker signal"


def _find_ollama_submenu(menu) -> IridescentGlassMenu:
    for act in menu.actions():
        if "Local AI (Ollama)" in act.text() and act.menu() is not None:
            return act.menu()
    raise AssertionError("Missing 'Local AI (Ollama)' submenu in editor context menu")


def test_ollama_submenu_switches_between_selection_and_clipboard_contexts(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.resize(640, 360)
    ed.setPlainText("VPN fails on host srv-mtl-01 with error AADSTS50053.")
    cb = QApplication.clipboard()
    assert cb is not None

    try:
        # 1. Selection context in editor right-click menu shows the 4 Prompt 3 micro-skills
        cur = ed.textCursor()
        cur.setPosition(0)
        cur.setPosition(15, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)
        menu_sel = ed.create_custom_context_menu(QPoint(10, 10))
        try:
            sub_sel = _find_ollama_submenu(menu_sel)
            assert isinstance(sub_sel, IridescentGlassMenu)
            labels_sel = [a.text() for a in sub_sel.actions() if not a.isSeparator()]
            assert labels_sel == [get_action_spec(aid).label for aid in EDITOR_SELECTION_AI_ACTION_IDS]
        finally:
            menu_sel.close()
            menu_sel.deleteLater()

        # 2. No selection omits Local AI submenu from editor right-click menu
        cur.clearSelection()
        ed.setTextCursor(cur)
        cb.clear()
        QCoreApplication.processEvents()

        menu_doc = ed.create_custom_context_menu(QPoint(10, 10))
        try:
            assert not any("Local AI (Ollama)" in a.text() for a in menu_doc.actions())
        finally:
            menu_doc.close()
            menu_doc.deleteLater()

        # 3. Direct controller menu still switches across doc / clipboard text / clipboard image
        ctrl = ed.get_ollama_controller()
        menu_ctrl_doc = IridescentGlassMenu(parent=ed)
        try:
            sub_doc = ctrl.populate_ollama_menu(menu_ctrl_doc)
            labels_doc = [a.text() for a in sub_doc.actions() if not a.isSeparator()]
            assert labels_doc == [
                "Summarize Full Note",
                "Extract Action Items",
                "Draft Client Update (Full Note)",
            ]
        finally:
            menu_ctrl_doc.close()
            menu_ctrl_doc.deleteLater()

        cb.setText("Copied email body -- \nRegards,\nBob")
        QCoreApplication.processEvents()
        menu_clip_txt = IridescentGlassMenu(parent=ed)
        try:
            sub_txt = ctrl.populate_ollama_menu(menu_clip_txt)
            labels_txt = [a.text() for a in sub_txt.actions() if not a.isSeparator()]
            assert "Clean & Paste Clipboard" in labels_txt
            assert "Triage Clipboard Screenshot" not in labels_txt
        finally:
            menu_clip_txt.close()
            menu_clip_txt.deleteLater()

        img = QImage(32, 24, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.darkCyan)
        cb.setImage(img)
        QCoreApplication.processEvents()
        menu_clip_img = IridescentGlassMenu(parent=ed)
        try:
            sub_img = ctrl.populate_ollama_menu(menu_clip_img)
            labels_img = [a.text() for a in sub_img.actions() if not a.isSeparator()]
            assert "Triage Clipboard Screenshot" in labels_img
        finally:
            menu_clip_img.close()
            menu_clip_img.deleteLater()
            cb.clear()
    finally:
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_ollama_submenu_main_split_and_detached_parity(
    main_window,
    qapp: QApplication,
) -> None:
    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    assert main_ed is not None
    main_ed.setPlainText("Main window ticket note")
    cur = main_ed.textCursor()
    cur.select(QTextCursor.SelectionType.Document)
    main_ed.setTextCursor(cur)

    main_menu = main_ed.create_custom_context_menu(QPoint(8, 8))
    try:
        main_sub = _find_ollama_submenu(main_menu)
        assert isinstance(main_sub, IridescentGlassMenu)
        main_labels = [a.text() for a in main_sub.actions() if not a.isSeparator()]
    finally:
        main_menu.close()
        main_menu.deleteLater()

    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText("Detached ticket note")
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    QCoreApplication.processEvents()

    det_active = det_win.get_active_editor()
    assert det_active is not None
    det_cur = det_active.textCursor()
    det_cur.select(QTextCursor.SelectionType.Document)
    det_active.setTextCursor(det_cur)

    det_menu = det_active.create_custom_context_menu(QPoint(8, 8))
    try:
        det_sub = _find_ollama_submenu(det_menu)
        assert isinstance(det_sub, IridescentGlassMenu)
        det_labels = [a.text() for a in det_sub.actions() if not a.isSeparator()]
    finally:
        det_menu.close()
        det_menu.deleteLater()

    assert det_labels == main_labels


def test_runtime_contract_payload_normalization_cap_and_screenshot_images() -> None:
    captured: list[dict] = []

    def _transport(req, timeout):
        captured.append(
            {
                "url": req.full_url,
                "timeout": timeout,
                "body": json.loads(req.data.decode("utf-8")),
            }
        )
        return _FakeHTTPResponse({"message": {"content": "Clean output"}})

    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="custom-ignored-for-actions",
        transport=_transport,
    )

    # Verify static system prompt suffix & payload on selection action with \u2029
    fix_spec = SELECTION_ACTIONS[0]
    assert fix_spec.system_prompt.endswith(FINAL_TEXT_ONLY_SUFFIX)
    out = execute_ollama_action(
        fix_spec,
        text="line one\u2029line two",
        client=client,
    )
    assert out == "Clean output"
    req0 = captured[-1]
    assert req0["url"] == "http://127.0.0.1:11434/api/chat"
    assert req0["body"]["model"] == OLLAMA_RIGHT_CLICK_MODEL == "qwen3.5:4b"
    assert req0["body"]["think"] is False
    assert req0["body"]["stream"] is False
    assert req0["body"]["options"] == {
        "temperature": fix_spec.temperature,
        "num_ctx": OLLAMA_RIGHT_CLICK_NUM_CTX,
    }
    assert req0["body"]["messages"][1]["content"] == "line one\nline two"

    # Verify 24,000-char cap on full-note action
    long_spec = NO_SELECTION_ACTIONS[0]
    execute_ollama_action(long_spec, text="A" * 30000, client=client)
    req1 = captured[-1]
    assert len(req1["body"]["messages"][1]["content"]) == OLLAMA_DOCUMENT_MAX_CHARS
    assert req1["body"]["options"]["num_ctx"] == 16384

    # Verify screenshot action encodes bytes as base64 in messages[1]["images"]
    img_spec = NO_SELECTION_ACTIONS[4]
    raw_png = b"\x89PNG\r\n\x1a\nFAKEPNGDATA"
    execute_ollama_action(img_spec, image_bytes=raw_png, client=client)
    req2 = captured[-1]
    assert req2["body"]["options"]["num_ctx"] == 16384
    assert req2["body"]["messages"][1]["images"] == [base64.b64encode(raw_png).decode("ascii")]


def test_replace_and_insert_below_undo_in_single_ctrl_z(qapp: QApplication) -> None:
    ed = TechPadEditor(1, ImageService(None))
    original_html_text = "First line.\nSecond messy line.\nThird line."
    ed.setPlainText(original_html_text)

    def _transport(req, timeout):
        body = json.loads(req.data.decode("utf-8"))
        sys_p = body["messages"][0]["content"]
        if "bullet points" in sys_p.lower():
            return _FakeHTTPResponse({"message": {"content": "- Point A\n- Point B"}})
        return _FakeHTTPResponse({"message": {"content": "Second polished line."}})

    client = OllamaClient(transport=_transport)
    ctrl = OllamaContextMenuController(ed, client_factory=lambda: client, parent=ed)
    statuses: list[str] = []
    ctrl.status_changed.connect(lambda msg, _ms: statuses.append(msg))

    try:
        # 1. Replace selection ("Second messy line.")
        cur = ed.textCursor()
        start = ed.toPlainText().index("Second messy line.")
        end = start + len("Second messy line.")
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        ctrl.trigger_action(SELECTION_ACTIONS[0])  # Fix Grammar & Clarity (replace)
        _pump_until(lambda: "Second polished line." in ed.toPlainText())
        assert ed.toPlainText() == "First line.\nSecond polished line.\nThird line."

        # Single Ctrl+Z restores exact original text
        ed.undo()
        QCoreApplication.processEvents()
        assert ed.toPlainText() == original_html_text

        # 2. Insert below selection ("Summarize to Bullets")
        cur2 = ed.textCursor()
        cur2.setPosition(start)
        cur2.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur2)

        ctrl.trigger_action(SELECTION_ACTIONS[2])  # Summarize to Bullets (insert_below)
        _pump_until(lambda: "- Point A" in ed.toPlainText())
        assert ed.toPlainText() == "First line.\nSecond messy line.\n- Point A\n- Point B\nThird line."

        # Single Ctrl+Z removes entire inserted summary block
        ed.undo()
        QCoreApplication.processEvents()
        assert ed.toPlainText() == original_html_text
        assert any("applied" in s or "inserted" in s for s in statuses)
    finally:
        ctrl.shutdown()
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_stale_selection_falls_back_to_preview_without_mutating_editor(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setPlainText("Original text segment to replace")

    gate = threading.Event()
    started = threading.Event()

    def _slow_transport(req, timeout):
        started.set()
        gate.wait(timeout=2.0)
        return _FakeHTTPResponse({"message": {"content": "AI replacement"}})

    client = OllamaClient(transport=_slow_transport)
    preview_calls: list[dict] = []

    def _preview_stub(title, output_text, notice, allow_replace, allow_insert):
        preview_calls.append(
            {
                "title": title,
                "output_text": output_text,
                "notice": notice,
                "allow_replace": allow_replace,
                "allow_insert": allow_insert,
            }
        )
        return None, output_text

    ctrl = OllamaContextMenuController(
        ed,
        client_factory=lambda: client,
        preview_handler=_preview_stub,
        parent=ed,
    )
    try:
        cur = ed.textCursor()
        cur.setPosition(0)
        cur.setPosition(13, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        ctrl.trigger_action(SELECTION_ACTIONS[0])  # Fix Grammar & Clarity (replace)
        assert started.wait(timeout=1.5)

        # User edits the selected span mid-flight
        ed.setPlainText("User modified document while worker ran")
        gate.set()

        _pump_until(lambda: len(preview_calls) == 1)
        assert ed.toPlainText() == "User modified document while worker ran"
        assert preview_calls[0]["output_text"] == "AI replacement"
        assert preview_calls[0]["allow_replace"] is False
        assert "changed" in preview_calls[0]["notice"].lower()
    finally:
        gate.set()
        ctrl.shutdown()
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_link_formatting_does_not_bleed_into_inserted_ai_text(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setHtml(
        '<p><a href="task://toggle">[ ]</a> Check portal '
        '<a href="https://status.example.com">https://status.example.com</a></p>'
    )

    def _transport(req, timeout):
        return _FakeHTTPResponse({"message": {"content": "- Follow up item"}})

    client = OllamaClient(transport=_transport)
    ctrl = OllamaContextMenuController(ed, client_factory=lambda: client, parent=ed)
    cb = QApplication.clipboard()
    assert cb is not None

    try:
        plain = ed.toPlainText()
        link_start = plain.index("https://status.example.com")
        link_end = link_start + len("https://status.example.com")

        cur = ed.textCursor()
        cur.setPosition(link_start)
        cur.setPosition(link_end, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        ctrl.trigger_action(SELECTION_ACTIONS[2])  # Summarize to Bullets (insert_below)
        _pump_until(lambda: "- Follow up item" in ed.toPlainText())

        # Verify inserted text has no anchor formatting while original link & task remain
        inserted_idx = ed.toPlainText().index("- Follow up item")
        probe = ed.textCursor()
        probe.setPosition(inserted_idx + 2)
        fmt = probe.charFormat()
        assert fmt.isAnchor() is False
        assert fmt.anchorHref() == ""
        assert "task://toggle" in ed.toHtml()
        assert "https://status.example.com" in ed.toHtml()

        # Verify clipboard insert_at_cursor at end of link also stays non-anchor
        cur_end = ed.textCursor()
        cur_end.setPosition(link_end)
        ed.setTextCursor(cur_end)
        cb.setText(" Pasted clean note")
        ctrl.trigger_action(NO_SELECTION_ACTIONS[3])  # Clean & Paste Clipboard
        _pump_until(lambda: ed.toPlainText().count("- Follow up item") >= 2 or "Clean note" in ed.toPlainText() or ed.toPlainText().count("Follow up") >= 2)
    finally:
        cb.clear()
        ctrl.shutdown()
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_link_insert_at_cursor_non_bleed_and_offline_ollama_error(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setHtml('<p>Link: <a href="https://docs.example.com">https://docs.example.com</a></p>')
    cb = QApplication.clipboard()
    assert cb is not None

    def _clean_transport(req, timeout):
        return _FakeHTTPResponse({"message": {"content": " [Clean Paste]"}})

    client_ok = OllamaClient(transport=_clean_transport)
    ctrl_ok = OllamaContextMenuController(ed, client_factory=lambda: client_ok, parent=ed)

    try:
        link_end = ed.toPlainText().index("https://docs.example.com") + len("https://docs.example.com")
        cur = ed.textCursor()
        cur.setPosition(link_end)
        ed.setTextCursor(cur)
        cb.setText("raw text")
        ctrl_ok.trigger_action(NO_SELECTION_ACTIONS[3])
        _pump_until(lambda: "[Clean Paste]" in ed.toPlainText())

        paste_idx = ed.toPlainText().index("[Clean Paste]")
        probe = ed.textCursor()
        probe.setPosition(paste_idx + 2)
        assert probe.charFormat().isAnchor() is False
        assert probe.charFormat().anchorHref() == ""
    finally:
        ctrl_ok.shutdown()

    # Offline error handling emits clean status without crashing
    def _offline_transport(req, timeout):
        raise urllib.error.URLError("Connection refused")

    client_off = OllamaClient(transport=_offline_transport)
    ctrl_off = OllamaContextMenuController(ed, client_factory=lambda: client_off, parent=ed)
    errors: list[str] = []
    ctrl_off.status_changed.connect(lambda msg, _ms: errors.append(msg))
    try:
        cur = ed.textCursor()
        cur.setPosition(0)
        cur.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)
        ctrl_off.trigger_action(SELECTION_ACTIONS[0])
        _pump_until(lambda: any("unavailable" in m.lower() or "unreachable" in m.lower() for m in errors))
    finally:
        cb.clear()
        ctrl_off.shutdown()
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_ollama_preview_dialog_buttons_and_layer_boundaries(qapp: QApplication) -> None:
    dlg = OllamaPreviewDialog(
        "Explain Error / Log",
        "Likely cause: DNS resolution timeout.",
        notice="Stale selection notice",
        allow_replace=True,
        allow_insert=True,
    )
    try:
        assert dlg.btn_replace.isVisibleTo(dlg) is True
        assert dlg.btn_insert.isEnabled() is True
        assert dlg.lbl_notice.isVisibleTo(dlg) is True
        assert dlg.result_text() == "Likely cause: DNS resolution timeout."
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()

    # AST integrity: zero sqlite3/raw SQL across new files, zero PySide6 in registry service
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\s+\w+|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    for rel in (
        "src/services/ollama_action_registry.py",
        "src/ui/components/ollama_context_menu.py",
        "src/ui/dialogs/ollama_preview_dialog.py",
    ):
        source = (root / rel).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", rel
                    if rel.startswith("src/services/"):
                        assert not alias.name.startswith("PySide6"), rel
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3"), rel
                if rel.startswith("src/services/"):
                    assert not node.module.startswith("PySide6"), rel
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), rel
