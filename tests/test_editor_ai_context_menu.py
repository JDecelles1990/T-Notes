"""Offline mocked tests for right-click Local AI micro-skills, preview popover, undo safety, and Detached parity."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import threading
import time
import urllib.error
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QPoint
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication
import pytest

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_NUM_CTX,
    EDITOR_SELECTION_AI_ACTION_IDS,
    OLLAMA_ACTION_REGISTRY,
    ChecklistConversionResult,
    SelectionSnapshot,
    clean_plain_llm_output,
    get_action_spec,
    is_selection_snapshot_valid,
)
from src.services.image_service import ImageService
from src.services.ollama_action_service import (
    convert_selection_to_checklists,
    run_text_action,
)
from src.services.ollama_client import OllamaClient
from src.ui.components.editor import TechPadEditor
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.dialogs.ai_selection_preview_dialog import STALE_SELECTION_BANNER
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


def _pump_until(predicate, timeout_sec: float = 3.5) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    QCoreApplication.processEvents()
    assert predicate(), "Timed out waiting for async AI preview worker"


def _find_ai_submenu(menu: IridescentGlassMenu) -> IridescentGlassMenu:
    for act in menu.actions():
        if "Local AI (Ollama)" in act.text() and act.menu() is not None:
            return act.menu()
    raise AssertionError("Expected '✨ Local AI (Ollama)' submenu in editor context menu")


def test_context_menu_visibility_standard_items_and_zero_network_calls(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.resize(640, 360)
    ed.setPlainText("   \nHello world ticket text")

    def _fail_network(*_args, **_kwargs):
        raise AssertionError("Context menu must never trigger network requests")

    try:
        with (
            patch("urllib.request.urlopen", side_effect=_fail_network),
            patch("urllib.request.build_opener", side_effect=_fail_network),
        ):
            # 1. No selection -> submenu absent, standard items preserved
            cur = ed.textCursor()
            cur.clearSelection()
            ed.setTextCursor(cur)
            menu_none = ed.create_custom_context_menu(QPoint(12, 12))
            try:
                labels = [a.text() for a in menu_none.actions()]
                assert not any("Local AI (Ollama)" in lbl for lbl in labels)
                assert any("Copy" in lbl for lbl in labels)
                assert any("Select All" in lbl for lbl in labels)
            finally:
                menu_none.close()
                menu_none.deleteLater()

            # 2. Whitespace-only selection -> submenu absent
            cur.setPosition(0)
            cur.setPosition(3, QTextCursor.MoveMode.KeepAnchor)
            ed.setTextCursor(cur)
            menu_ws = ed.create_custom_context_menu(QPoint(12, 12))
            try:
                assert not any("Local AI (Ollama)" in a.text() for a in menu_ws.actions())
            finally:
                menu_ws.close()
                menu_ws.deleteLater()

            # 3. Non-empty text selection -> submenu present with exact 4 actions
            start = ed.toPlainText().index("Hello world")
            cur.setPosition(start)
            cur.setPosition(start + len("Hello world"), QTextCursor.MoveMode.KeepAnchor)
            ed.setTextCursor(cur)
            menu_sel = ed.create_custom_context_menu(QPoint(12, 12))
            try:
                sub = _find_ai_submenu(menu_sel)
                assert isinstance(sub, IridescentGlassMenu)
                sub_labels = [a.text() for a in sub.actions() if not a.isSeparator()]
                assert sub_labels == [
                    "📝 TL;DR Selection",
                    "🔍 Explain Log / NDR / Header",
                    "🧹 Clean Email / Teams Thread",
                    "☑️ Convert Selection to Checklists",
                ]
                assert any("Copy" in a.text() for a in menu_sel.actions())
            finally:
                menu_sel.close()
                menu_sel.deleteLater()
    finally:
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_runtime_contract_for_all_4_micro_skills_and_pure_helpers() -> None:
    assert list(EDITOR_SELECTION_AI_ACTION_IDS) == [
        "editor_tldr_selection",
        "editor_explain_log_ndr",
        "editor_clean_email_thread",
        "editor_selection_to_checklists",
    ]
    assert clean_plain_llm_output("<think>hmm</think>\n```markdown\n- Bullet\n```") == "- Bullet"

    snap = SelectionSnapshot(start=0, end=9, original_text="Line 1\u2029L2")
    assert snap.original_text == "Line 1\nL2"
    assert is_selection_snapshot_valid("Line 1\u2029L2", snap) is True
    assert is_selection_snapshot_valid("Line 1\nEdited", snap) is False

    # Checklist result caps cleanly at 15 and deduplicates
    capped = ChecklistConversionResult(
        items=[f"Task {i}" for i in range(1, 20)] + ["task 1", "   "]
    )
    assert len(capped.items) == 15
    assert capped.items[0] == "Task 1" and capped.items[-1] == "Task 15"

    captured: list[dict] = []

    def _transport(req, timeout):
        body = json.loads(req.data.decode("utf-8"))
        captured.append({"url": req.full_url, "timeout": timeout, "body": body})
        if body.get("format") is not None:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": '```json\n{"items": ["Check DNS", "Verify MFA"], "missing_info_hint": ""}\n```'
                    }
                }
            )
        return _FakeHTTPResponse({"message": {"content": "```\n- Bullet one\n- Bullet two\n```"}})

    for action_id in (
        "editor_tldr_selection",
        "editor_explain_log_ndr",
        "editor_clean_email_thread",
    ):
        spec = get_action_spec(action_id)
        assert spec is OLLAMA_ACTION_REGISTRY[action_id]
        assert spec.temperature == 0.1
        assert spec.num_ctx == DEFAULT_OLLAMA_NUM_CTX == 16384
        out = run_text_action(
            action_id,
            "Paragraph 1\u2029Paragraph 2",
            base_url="http://localhost:11434/v1/",
            transport=_transport,
        )
        assert out == "- Bullet one\n- Bullet two"
        req = captured[-1]
        assert req["url"] == "http://127.0.0.1:11434/api/chat"
        assert "/v1" not in req["url"]
        assert req["body"]["model"] == "qwen3.5:4b"
        assert req["body"]["think"] is False
        assert req["body"]["stream"] is False
        assert req["body"]["options"] == {"temperature": 0.1, "num_ctx": 16384}
        assert req["body"]["messages"][0] == {"role": "system", "content": spec.system_prompt}
        assert req["body"]["messages"][1]["content"] == "Paragraph 1\nParagraph 2"
        assert "\u2029" not in req["body"]["messages"][1]["content"]

    chk_res = convert_selection_to_checklists(
        "Please check DNS\u2029and verify MFA",
        base_url="http://localhost:11434",
        transport=_transport,
    )
    assert chk_res.items == ["Check DNS", "Verify MFA"]
    chk_req = captured[-1]
    assert chk_req["url"] == "http://127.0.0.1:11434/api/chat"
    assert chk_req["body"]["model"] == "qwen3.5:4b"
    assert chk_req["body"]["think"] is False
    assert chk_req["body"]["stream"] is False
    assert chk_req["body"]["options"] == {"temperature": 0.0, "num_ctx": 16384}
    assert chk_req["body"]["format"] == ChecklistConversionResult.model_json_schema()


def test_undo_safe_replace_insert_below_and_no_link_bleed(qapp: QApplication) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setHtml(
        '<p>Ticket link <a href="https://status.example.com">https://status.example.com</a></p>'
        "<p>Trailing paragraph</p>"
    )

    def _transport(_req, _t):
        return _FakeHTTPResponse({"message": {"content": "- Condensed summary item"}})

    ed._ollama_client_factory = lambda: OllamaClient(transport=_transport)
    try:
        orig_plain = ed.toPlainText()
        link_start = orig_plain.index("https://status.example.com")
        link_end = link_start + len("https://status.example.com")

        # 1. Insert Below near an https:// link -> zero anchor bleed & single Ctrl+Z undo
        cur = ed.textCursor()
        cur.setPosition(link_start)
        cur.setPosition(link_end, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        dlg_ins = ed.trigger_local_ai_selection_action("editor_tldr_selection", show_modal=False)
        assert dlg_ins is not None
        _pump_until(lambda: dlg_ins.btn_insert_below.isEnabled())
        dlg_ins.btn_insert_below.click()
        QCoreApplication.processEvents()

        assert "- Condensed summary item" in ed.toPlainText()
        ins_idx = ed.toPlainText().index("- Condensed summary item")
        probe = ed.textCursor()
        probe.setPosition(ins_idx + 2)
        assert probe.charFormat().isAnchor() is False
        assert probe.charFormat().anchorHref() == ""

        ed.undo()
        QCoreApplication.processEvents()
        assert ed.toPlainText() == orig_plain

        # 2. Replace Selection near an https:// link -> zero anchor bleed & single Ctrl+Z undo
        cur = ed.textCursor()
        cur.setPosition(link_start)
        cur.setPosition(link_end, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        dlg_rep = ed.trigger_local_ai_selection_action("editor_tldr_selection", show_modal=False)
        assert dlg_rep is not None
        _pump_until(lambda: dlg_rep.btn_replace.isEnabled())
        dlg_rep.btn_replace.click()
        QCoreApplication.processEvents()

        assert "- Condensed summary item" in ed.toPlainText()
        assert "https://status.example.com" not in ed.toPlainText()
        rep_idx = ed.toPlainText().index("- Condensed summary item")
        probe2 = ed.textCursor()
        probe2.setPosition(rep_idx + 2)
        assert probe2.charFormat().isAnchor() is False
        assert probe2.charFormat().anchorHref() == ""

        ed.undo()
        QCoreApplication.processEvents()
        assert ed.toPlainText() == orig_plain
    finally:
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_convert_selection_to_checklists_native_task_and_single_undo(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setPlainText("Header line\nUser asked us to reset MFA and verify mailbox quota.\nFooter")
    orig_plain = ed.toPlainText()

    def _transport(_req, _t):
        return _FakeHTTPResponse(
            {
                "message": {
                    "content": '```json\n{"items": ["Reset user MFA", "Verify mailbox quota"], "missing_info_hint": ""}\n```'
                }
            }
        )

    ed._ollama_client_factory = lambda: OllamaClient(transport=_transport)
    try:
        target = "User asked us to reset MFA and verify mailbox quota."
        start = orig_plain.index(target)
        cur = ed.textCursor()
        cur.setPosition(start)
        cur.setPosition(start + len(target), QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(cur)

        dlg = ed.trigger_local_ai_selection_action(
            "editor_selection_to_checklists",
            show_modal=False,
        )
        assert dlg is not None
        _pump_until(lambda: dlg.btn_replace.isEnabled())
        assert "[ ] Reset user MFA" in dlg.preview_edit.toPlainText()
        assert "[ ] Verify mailbox quota" in dlg.preview_edit.toPlainText()

        dlg.btn_replace.click()
        QCoreApplication.processEvents()

        html = ed.toHtml()
        assert "task://toggle" in html
        assert ed.get_checklist_stats() == (0, 2)
        assert "Reset user MFA" in ed.toPlainText()
        assert "Verify mailbox quota" in ed.toPlainText()

        # Single Ctrl+Z reverts the entire checklist batch
        ed.undo()
        QCoreApplication.processEvents()
        assert ed.toPlainText() == orig_plain
        assert ed.get_checklist_stats() == (0, 0)
    finally:
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_stale_selection_protection_and_offline_error_handling(
    qapp: QApplication,
) -> None:
    ed = TechPadEditor(1, ImageService(None))
    ed.setPlainText("Original selected paragraph")
    gate = threading.Event()
    started = threading.Event()

    def _slow_transport(_req, _t):
        started.set()
        gate.wait(timeout=2.0)
        return _FakeHTTPResponse({"message": {"content": "- Summarized point"}})

    ed._ollama_client_factory = lambda: OllamaClient(transport=_slow_transport)
    cb = QApplication.clipboard()
    assert cb is not None
    cb.clear()

    try:
        cur = ed.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        ed.setTextCursor(cur)

        dlg = ed.trigger_local_ai_selection_action("editor_tldr_selection", show_modal=False)
        assert dlg is not None
        assert started.wait(timeout=1.5)

        # Mutate document mid-flight
        ed.setPlainText("User edited note while AI was running")
        gate.set()

        _pump_until(lambda: dlg._is_stale is True)
        assert dlg.btn_replace.isEnabled() is False
        assert dlg.lbl_banner.isVisibleTo(dlg) is True
        assert STALE_SELECTION_BANNER in dlg.lbl_banner.text()
        assert dlg.btn_insert_below.isEnabled() is True
        assert dlg.btn_copy.isEnabled() is True

        dlg.btn_copy.click()
        assert cb.text() == "- Summarized point"

        # Offline / connection refused shows clean error banner without mutating editor
        ed._ollama_client_factory = lambda: OllamaClient(
            transport=lambda _r, _t: (_ for _ in ()).throw(
                urllib.error.URLError("Connection refused")
            )
        )
        cur2 = ed.textCursor()
        cur2.select(QTextCursor.SelectionType.Document)
        ed.setTextCursor(cur2)
        dlg_err = ed.trigger_local_ai_selection_action(
            "editor_explain_log_ndr",
            show_modal=False,
        )
        assert dlg_err is not None
        _pump_until(lambda: dlg_err._failed is True)
        assert dlg_err.lbl_banner.isVisibleTo(dlg_err) is True
        assert "unavailable" in dlg_err.lbl_banner.text().lower()
        assert dlg_err.btn_replace.isEnabled() is False
        assert ed.toPlainText() == "User edited note while AI was running"
    finally:
        gate.set()
        cb.clear()
        ed.close()
        ed.deleteLater()
        QCoreApplication.processEvents()


def test_detached_window_and_split_view_1to1_parity(
    main_window,
    qapp: QApplication,
) -> None:
    def _transport(req, _t):
        body = json.loads(req.data.decode("utf-8"))
        if body.get("format") is not None:
            return _FakeHTTPResponse(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "items": ["Check detached VPN profile", "Confirm certificate"],
                                "missing_info_hint": "",
                            }
                        )
                    }
                }
            )
        return _FakeHTTPResponse({"message": {"content": "- Detached TL;DR summary"}})

    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText("MAIN WINDOW UNTOUCHED")

    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText("Check detached VPN profile and confirm certificate on laptop")
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    det_active = det_win.get_active_editor()
    assert det_active is not None
    det_active.setFocus()
    orig_det = det_active.toPlainText()

    mock_client = OllamaClient(transport=_transport)
    det_win._action_handlers["build_ollama_client"] = lambda: mock_client

    # Verify selection-gated menu parity in Detached editor
    cur = det_active.textCursor()
    cur.select(QTextCursor.SelectionType.Document)
    det_active.setTextCursor(cur)
    det_menu = det_active.create_custom_context_menu(QPoint(10, 10))
    try:
        sub = _find_ai_submenu(det_menu)
        assert len([a for a in sub.actions() if not a.isSeparator()]) == 4
    finally:
        det_menu.close()
        det_menu.deleteLater()

    # 1. Replace Selection with TL;DR in Detached editor -> Main untouched, 1-step undo
    dlg_tldr = det_active.trigger_local_ai_selection_action(
        "editor_tldr_selection",
        show_modal=False,
    )
    assert dlg_tldr is not None
    _pump_until(lambda: dlg_tldr.btn_replace.isEnabled())
    dlg_tldr.btn_replace.click()
    QCoreApplication.processEvents()
    assert det_active.toPlainText() == "- Detached TL;DR summary"
    assert main_ed.toPlainText() == "MAIN WINDOW UNTOUCHED"

    det_active.undo()
    QCoreApplication.processEvents()
    assert det_active.toPlainText() == orig_det

    # 2. Convert Selection to Checklists in Detached editor -> clickable task://toggle & 1-step undo
    cur2 = det_active.textCursor()
    cur2.select(QTextCursor.SelectionType.Document)
    det_active.setTextCursor(cur2)
    dlg_chk = det_active.trigger_local_ai_selection_action(
        "editor_selection_to_checklists",
        show_modal=False,
    )
    assert dlg_chk is not None
    _pump_until(lambda: dlg_chk.btn_replace.isEnabled())
    dlg_chk.btn_replace.click()
    QCoreApplication.processEvents()
    assert "task://toggle" in det_active.toHtml()
    assert det_active.get_checklist_stats() == (0, 2)
    assert main_ed.toPlainText() == "MAIN WINDOW UNTOUCHED"

    det_active.undo()
    QCoreApplication.processEvents()
    assert det_active.toPlainText() == orig_det


def test_ast_layer_boundaries_zero_sqlite3_or_raw_sql() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+"
        r"|\bINSERT\s+INTO\s+\w+\s*(?:\(|VALUES|SELECT)"
        r"|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    targets = (
        root / "src" / "core" / "ollama_actions.py",
        root / "src" / "services" / "ollama_action_service.py",
        root / "src" / "ui" / "components" / "editor.py",
        root / "src" / "ui" / "dialogs" / "ai_selection_preview_dialog.py",
    )
    no_pyside = {
        root / "src" / "core" / "ollama_actions.py",
        root / "src" / "services" / "ollama_action_service.py",
    }

    for path in targets:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", str(path)
                    if path in no_pyside:
                        assert not alias.name.startswith("PySide6"), str(path)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3"), str(path)
                if path in no_pyside:
                    assert not node.module.startswith("PySide6"), str(path)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL in {path}: {node.value!r}"
