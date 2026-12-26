"""Tests for Prompt 5: Suggest Metadata & MSP Output Presets with Detached Window parity."""

from __future__ import annotations

import ast
from contextlib import contextmanager
import json
from pathlib import Path
import re
from typing import Any
import urllib.error

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    DEFAULT_OLLAMA_NUM_CTX,
    OLLAMA_ACTION_REGISTRY,
    MspFormattedOutput,
    TicketMetadataSuggestion,
    build_offline_msp_preset,
    format_company_directory_hints,
    resolve_default_summary_language,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.ollama_action_service import (
    generate_msp_summary_preset,
    suggest_ticket_metadata,
)
from src.services.ollama_client import OllamaClient
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog
from src.ui.main_window import TechPadMainWindow


def _pump_until(qapp: QApplication, predicate, timeout_ms: int = 4000) -> None:
    import time

    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    qapp.processEvents()
    assert predicate(), "Timed out waiting for async UI predicate."


class _FakeHttpResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


def _build_services(tmp_path: Path):
    db = DatabaseManager(tmp_path / "test_prompt5.db")
    init_database(db)
    scratch_repo = ScratchpadRepository(db)
    img_repo = ImageRepository(db)
    session_repo = SessionRepository(db)
    template_repo = TemplateRepository(db)
    comp_repo = M365CompanyRepository(db)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service, template_repo)
    session_service = SessionService(session_repo, scratch_service)
    company_service = CompanyService(comp_repo)
    return scratch_service, img_service, session_service, company_service


def test_metadata_suggestion_runtime_contract_and_canonical_matching():
    captured_requests: list[tuple[str, dict[str, Any]]] = []
    companies = [
        {
            "display_name": "Alpine Ski House",
            "shortcode": "ASH",
            "language": "FR-CA",
            "primary_domain": "alpineski.ca",
        },
        {
            "display_name": "Northern Logistics",
            "shortcode": "NLOG",
            "language": "EN-CA",
            "primary_domain": "northernlog.com",
        },
    ]

    def _transport(req, _timeout):
        body = json.loads(req.data.decode("utf-8"))
        captured_requests.append((req.full_url, body))
        fenced_json = (
            "```json\n"
            + json.dumps(
                {
                    "subject": "MFA Loop on Outlook Mobile",
                    "company_name": "alpine ski house",
                    "triage_pill": "warn",
                    "missing_info_hint": "",
                }
            )
            + "\n```"
        )
        return _FakeHttpResponse({"message": {"content": fenced_json}})

    result = suggest_ticket_metadata(
        "User jdoe@alpineski.ca blocked on MFA\u2029Second paragraph line",
        companies,
        {"ticket_number": "INC-501", "client_name": "", "title": ""},
        base_url="http://localhost:11434",
        transport=_transport,
    )

    assert len(captured_requests) == 1
    url, body = captured_requests[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    assert body["model"] == DEFAULT_OLLAMA_CHAT_MODEL
    assert body["think"] is False
    assert body["stream"] is False
    assert body["options"]["num_ctx"] == DEFAULT_OLLAMA_NUM_CTX
    assert body["options"]["temperature"] == 0.0
    assert body["messages"][0]["content"] == OLLAMA_ACTION_REGISTRY["ticket_suggest_metadata"].system_prompt
    assert isinstance(body["format"], dict)
    assert "\u2029" not in body["messages"][1]["content"]
    assert "User jdoe@alpineski.ca blocked on MFA\nSecond paragraph line" in body["messages"][1]["content"]

    assert result.company_name == "Alpine Ski House"
    assert result.subject == "MFA Loop on Outlook Mobile"
    assert result.triage_pill == "WARN"

    # Reject unknown / invented company name cleanly
    def _unknown_company_transport(req, _timeout):
        return _FakeHttpResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "subject": "VPN Drop",
                            "company_name": "Hallucinated Corp",
                            "triage_pill": "FAIL",
                            "missing_info_hint": "",
                        }
                    )
                }
            }
        )

    rejected = suggest_ticket_metadata(
        "VPN dropping every 10 minutes",
        companies,
        {},
        transport=_unknown_company_transport,
    )
    assert rejected.company_name == ""
    assert "not in Company Directory" in rejected.missing_info_hint
    assert rejected.triage_pill == "FAIL"


def test_msp_presets_runtime_contract_fenced_recovery_and_offline_fallback():
    captured: list[tuple[str, dict[str, Any]]] = []

    def _ok_transport(req, _timeout):
        body = json.loads(req.data.decode("utf-8"))
        captured.append((req.full_url, body))
        payload = {
            "formatted_text": (
                "Bonjour,\n\nNous avons vérifié votre billet #INC-700.\n\n"
                "1. Vérification de votre courriel et de votre authentification multifacteur (MFA).\n\n"
                "Prochaine étape : Merci de confirmer."
            ),
            "missing_info_warnings": ["Exact timestamp", "exact timestamp", "Affected device hostname"],
        }
        return _FakeHttpResponse(
            {"message": {"content": f"```json\n{json.dumps(payload)}\n```"}}
        )

    for preset in ("halopsa_internal", "l2_escalation", "client_update"):
        out, used_ollama = generate_msp_summary_preset(
            preset,
            "FR-CA",
            {"ticket_number": "INC-700", "client_name": "Alpine Ski House", "title": "Outlook MFA"},
            "Erreur AADSTS50076\u2029sur poste WIN11-04",
            base_url="http://localhost:11434",
            transport=_ok_transport,
        )
        assert used_ollama is True
        assert out.missing_info_warnings == ["Exact timestamp", "Affected device hostname"]

    assert len(captured) == 3
    for idx, preset in enumerate(("halopsa_internal", "l2_escalation", "client_update")):
        url, body = captured[idx]
        assert url == "http://127.0.0.1:11434/api/chat"
        assert body["model"] == "qwen3.5:4b"
        assert body["think"] is False
        assert body["stream"] is False
        assert body["options"]["num_ctx"] == 16384
        assert body["options"]["temperature"] == 0.1
        spec_id = f"summary_preset_{preset}"
        assert body["messages"][0]["content"] == OLLAMA_ACTION_REGISTRY[spec_id].system_prompt
        assert "\u2029" not in body["messages"][1]["content"]

    # Offline fallback on URLError / TimeoutError / malformed JSON
    def _refused(_req, _timeout):
        raise urllib.error.URLError("connection refused")

    def _malformed(_req, _timeout):
        return _FakeHttpResponse({"message": {"content": "not valid json"}})

    for fn in (_refused, _malformed):
        fb_halo, ok1 = generate_msp_summary_preset(
            "halopsa_internal",
            "EN",
            {"ticket_number": "INC-101", "client_name": "", "title": "Printer offline"},
            "Used CIPP and NinjaOne check.",
            transport=fn,
        )
        assert ok1 is False
        assert "Scope:" in fb_halo.formatted_text
        assert "Checks & Actions Taken:" in fb_halo.formatted_text
        assert fb_halo.missing_info_warnings  # Missing client & UPN flagged

        fb_client_fr, ok2 = generate_msp_summary_preset(
            "client_update",
            "FR-CA",
            {"ticket_number": "INC-101", "client_name": "Alpine", "title": "Courriel bloqué"},
            "CIPP and NinjaOne checked mailbox for user@alpine.ca",
            transport=fn,
        )
        assert ok2 is False
        assert "Bonjour," in fb_client_fr.formatted_text
        assert "CIPP" not in fb_client_fr.formatted_text
        assert "NinjaOne" not in fb_client_fr.formatted_text

    # Pure helper checks
    hints = format_company_directory_hints(
        [{"display_name": "Acme", "shortcode": "ACM", "primary_domain": "acme.com"}]
    )
    assert hints == "Acme | ACM | acme.com"
    assert resolve_default_summary_language({"language": "FR-CA"}, "en") == "FR-CA"
    assert resolve_default_summary_language({"language": "EN-CA"}, "fr") == "EN"
    assert resolve_default_summary_language({"language": "Bilingual"}, "fr") == "FR-CA"


def test_edit_ticket_dialog_suggest_apply_and_undoable_triage_pill(tmp_path, qapp):
    scratch_service, _img, _session, company_service = _build_services(tmp_path)
    company_service.create_company(
        "Alpine Ski House",
        shortcode="ASH",
        language="FR-CA",
        primary_domain="alpineski.ca",
    )

    def _transport(_req, _timeout):
        return _FakeHttpResponse(
            {
                "message": {
                    "content": json.dumps(
                        {
                            "subject": "Entra MFA Prompt Loop",
                            "company_name": "Alpine Ski House",
                            "triage_pill": "WARN",
                            "missing_info_hint": "Verify device hostname.",
                        }
                    )
                }
            }
        )

    client = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3.5:4b", transport=_transport)
    dlg = EditTicketDialog(
        ticket_number="INC-800",
        client_name="",
        title="Original Title",
        company_service=company_service,
        note_text="User jdoe@alpineski.ca sees AADSTS50076 MFA loop.",
        ollama_client=client,
    )
    try:
        dlg.show()
        assert dlg.btn_suggest_metadata.isEnabled() is True
        dlg.btn_suggest_metadata.click()
        _pump_until(qapp, lambda: dlg.suggestion_strip.isVisible())

        # Suggestion NEVER mutates inputs automatically before Apply is clicked
        assert dlg.txt_title.text() == "Original Title"
        assert dlg.get_data()["client_name"] == ""
        assert "Alpine Ski House" in dlg.lbl_suggestion_summary.text()

        dlg.btn_apply_suggestion.click()
        assert dlg.get_data()["client_name"] == "Alpine Ski House"
        assert dlg.get_data()["title"] == "Entra MFA Prompt Loop"
        assert dlg.chk_insert_triage_pill.isVisible() is True
        assert dlg.chk_insert_triage_pill.isChecked() is False
        assert dlg.triage_pill_to_insert == ""

        dlg.chk_insert_triage_pill.setChecked(True)
        assert dlg.triage_pill_to_insert == "WARN"
    finally:
        dlg.close()
        dlg.deleteLater()


def test_summary_formatter_msp_presets_language_autoselect_and_mailto_guard(tmp_path, qapp):
    _scratch, _img, session_service, company_service = _build_services(tmp_path)
    company_service.create_company("Quebec Hydro", shortcode="QH", language="FR-CA")

    def _transport(req, _timeout):
        body = json.loads(req.data.decode("utf-8"))
        user_msg = body["messages"][1]["content"]
        if "summary_preset_halopsa_internal" in body["messages"][0]["content"] or "HaloPSA" in body["messages"][0]["content"]:
            payload = {
                "formatted_text": "Scope:\n- Client: Quebec Hydro\nIssue:\n- VPN down\nChecks & Actions Taken:\n- Checked firewall\nStatus & Next Steps:\n- Escalate",
                "missing_info_warnings": ["Affected UPN", "Exact failure timestamp"],
            }
        else:
            payload = {
                "formatted_text": f"Bonjour,\n\nSuivi de votre billet.\n\n({user_msg[:20]})",
                "missing_info_warnings": [],
            }
        return _FakeHttpResponse({"message": {"content": json.dumps(payload)}})

    client = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3.5:4b", transport=_transport)
    ticket = {
        "ticket_number": "INC-901",
        "client_name": "Quebec Hydro",
        "title": "VPN timeout",
        "elapsed_seconds": 600,
        "content_html": "<p>VPN timeout on Windows 11.</p>",
    }

    dlg = SummaryFormatterDialog(
        ticket=ticket,
        session_service=session_service,
        company_service=company_service,
        ollama_client=client,
        note_text="VPN timeout on Windows 11.",
    )
    try:
        dlg.show()
        # Company language FR-CA auto-selected French without explicit default_lang
        assert dlg.current_lang == "fr"
        assert dlg.btn_lang_fr.isChecked() is True

        # Trigger HaloPSA Internal preset -> shows amber missing-info banner and Ollama badge
        dlg.btn_preset_halopsa.click()
        _pump_until(qapp, lambda: "✨ Ollama" in dlg.lbl_engine_badge.text())
        assert "Scope:" in dlg.preview_edit.toPlainText()
        assert dlg.missing_info_banner.isVisible() is True
        assert "Affected UPN" in dlg.lbl_missing_info.text()
        assert dlg.is_internal_preset() is True

        # Internal preset mailto safety guard blocks accidental email send when declined
        dlg.txt_email.setText("tech@example.com")
        opened: list[str] = []
        sent = dlg._send_to_default_email(
            open_url_fn=lambda u: opened.append(u.toString()) or True,
            confirm_internal_fn=lambda: False,
        )
        assert sent is False
        assert opened == []

        # Offline fallback on refused connection sets Offline Template badge
        offline_client = OllamaClient(
            base_url="http://127.0.0.1:11434",
            model="qwen3.5:4b",
            transport=lambda _r, _t: (_ for _ in ()).throw(urllib.error.URLError("down")),
        )
        dlg._ollama_client = offline_client
        dlg.btn_preset_l2.click()
        _pump_until(qapp, lambda: "⚡ Offline Template" in dlg.lbl_engine_badge.text())
        assert "Summary & Business Impact:" in dlg.preview_edit.toPlainText()
    finally:
        dlg.close()
        dlg.deleteLater()


def test_detached_window_parity_suggest_metadata_and_msp_summary(tmp_path, qapp, monkeypatch):
    scratch_service, img_service, session_service, _company_service = _build_services(tmp_path)

    win = TechPadMainWindow(
        scratch_service,
        img_service,
        session_service,
    )
    win.company_service.create_company("Nordic Cloud", shortcode="NC", language="FR-CA")
    try:
        main_ed = win._get_active_editor()
        assert main_ed is not None
        main_ed.setPlainText("Main window ticket note stays untouched.")
        main_id = main_ed.scratchpad_id

        # Route mocked Ollama calls to our fake transport before detaching
        def _fake_transport(req, _timeout):
            body = json.loads(req.data.decode("utf-8"))
            sys_prompt = body["messages"][0]["content"]
            if sys_prompt == OLLAMA_ACTION_REGISTRY["ticket_suggest_metadata"].system_prompt:
                content = json.dumps(
                    {
                        "subject": "Outbound 550 5.7.1 NDR",
                        "company_name": "Nordic Cloud",
                        "triage_pill": "FAIL",
                        "missing_info_hint": "",
                    }
                )
            else:
                content = json.dumps(
                    {
                        "formatted_text": "=== HaloPSA Internal Note ===\nScope:\n- Nordic Cloud (marc@nordiccloud.ca)",
                        "missing_info_warnings": [],
                    }
                )
            return _FakeHttpResponse({"message": {"content": content}})

        monkeypatch.setattr(
            win,
            "_build_ollama_client",
            lambda: OllamaClient(
                base_url="http://127.0.0.1:11434",
                model="qwen3.5:4b",
                transport=_fake_transport,
            ),
        )

        # Open a second tab and detach it to DetachedTicketWindow
        win.create_new_tab()
        det_ed = win._get_active_editor()
        assert det_ed is not None and det_ed.scratchpad_id != main_id
        det_ed.setPlainText("User marc@nordiccloud.ca hits 550 5.7.1 NDR on outbound email.")
        det_id = det_ed.scratchpad_id

        det = win.detach_active_ticket(det_id)
        assert det is not None
        det.show()
        qapp.processEvents()

        # 1) Detached EditTicketDialog -> Suggest -> Apply -> Opt-in Triage Pill -> Save
        def _run_edit_dialog(dlg_self: EditTicketDialog) -> int:
            dlg_self.show()
            dlg_self.btn_suggest_metadata.click()
            _pump_until(qapp, lambda: dlg_self.suggestion_strip.isVisible())
            assert dlg_self.btn_apply_suggestion.isVisible()
            dlg_self.btn_apply_suggestion.click()
            assert dlg_self.get_data()["client_name"] == "Nordic Cloud"
            assert dlg_self.get_data()["title"] == "Outbound 550 5.7.1 NDR"
            dlg_self.chk_insert_triage_pill.setChecked(True)
            dlg_self.accept()
            return QDialog.Accepted

        monkeypatch.setattr(EditTicketDialog, "exec", _run_edit_dialog)
        det._edit_tab_metadata(det.tab_widget, det.tab_widget.currentIndex())

        det_active_editor = det.get_active_editor()
        assert det_active_editor is not None
        assert det_active_editor.scratchpad_id == det_id
        assert "Nordic Cloud" in det.lbl_active_info.text()
        assert "Outbound 550 5.7.1 NDR" in det.lbl_active_info.text()
        assert "FAIL" in det_active_editor.toPlainText()

        # Single Ctrl+Z reverts the inserted FAIL triage pill cleanly
        det_active_editor.undo()
        assert "FAIL" not in det_active_editor.toPlainText()

        # Main window editor remains completely untouched
        main_editor_after = win.tab_widget.get_editor_at(0)
        assert main_editor_after is not None
        assert main_editor_after.scratchpad_id == main_id
        assert main_editor_after.toPlainText() == "Main window ticket note stays untouched."

        # 2) Detached SummaryFormatterDialog -> HaloPSA Preset -> Append to Note -> Undo
        def _run_summary_dialog(sum_dlg: SummaryFormatterDialog) -> int:
            sum_dlg.show()
            assert sum_dlg.parent() is det
            assert sum_dlg.current_lang == "fr"  # Auto-selected from Nordic Cloud FR-CA
            sum_dlg.btn_preset_halopsa.click()
            _pump_until(qapp, lambda: "HaloPSA Internal Note" in sum_dlg.preview_edit.toPlainText())
            sum_dlg.btn_append_note.click()
            sum_dlg.accept()
            return QDialog.Accepted

        monkeypatch.setattr(SummaryFormatterDialog, "exec", _run_summary_dialog)
        det.toolbar.summary_dialog_requested.emit()

        assert "HaloPSA Internal Note" in det_active_editor.toPlainText()
        assert "HaloPSA Internal Note" not in main_editor_after.toPlainText()

        det_active_editor.undo()
        assert "HaloPSA Internal Note" not in det_active_editor.toPlainText()
    finally:
        if win._detached_window is not None:
            win._detached_window.close()
        win._force_quit = True
        win.close()
        win.deleteLater()


def test_prompt5_layer_integrity_zero_sqlite_or_raw_sql():
    repo_root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\b(?:SELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+|"
        r"INSERT\s+INTO\s+\w+\s*\(|UPDATE\s+\w+\s+SET|DELETE\s+FROM\s+\w+|CREATE\s+TABLE)\b",
        re.IGNORECASE,
    )
    preexisting_sqlite_type_only = {
        "archive_taxonomy_dialog.py",
        "semantic_settings_dialog.py",
    }

    checked_files: list[Path] = [
        repo_root / "src/core/ollama_actions.py",
        repo_root / "src/ui/components/editor.py",
        repo_root / "src/ui/main_window.py",
        repo_root / "src/ui/detached_window.py",
    ]
    dialogs_dir = repo_root / "src/ui/dialogs"
    checked_files.extend(sorted(dialogs_dir.glob("*.py")))

    for path in checked_files:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        if path.name not in preexisting_sqlite_type_only:
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    assert all(alias.name != "sqlite3" for alias in node.names), (
                        f"Forbidden sqlite3 import in {path}"
                    )
                elif isinstance(node, ast.ImportFrom):
                    assert node.module != "sqlite3", f"Forbidden sqlite3 import in {path}"
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), (
                    f"Forbidden raw SQL string in {path}: {node.value!r}"
                )


def test_edit_ticket_dialog_layout_no_duplicate_title_no_clipping_and_detached_parity(
    tmp_path, qapp, monkeypatch
):
    """Verifies single title bar header, aligned suggest buttons, unclipped swatches and triage checkbox on Main and Detached."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QLabel
    from src.core.ollama_actions import TicketMetadataSuggestion

    scratch, img, session_service, _company_service = _build_services(tmp_path)
    main_win = TechPadMainWindow(
        scratch,
        img,
        session_service,
    )
    main_win.company_service.create_company("Cie1", shortcode="C1", language="FR-CA")
    try:
        main_ed = main_win._get_active_editor()
        assert main_ed is not None
        t1_id = main_ed.scratchpad_id
        scratch.update_metadata(t1_id, "INC-501", "Cie1", "Image Editor enhancements")
        main_ed.setPlainText("Urgent P1 outage affecting Cie1.")
        qapp.processEvents()
        def _assert_dialog_layout(dlg: EditTicketDialog) -> None:
            # 1. No duplicate body header label ("Edit Ticket Metadata" only in window title bar)
            assert dlg.findChild(QLabel, "HeaderTitle") is None
            assert "Edit Ticket Metadata" in dlg.windowTitle()

            # 2. Compact dialog bounds
            assert dlg.sizeHint().height() <= 680, f"Too tall: {dlg.sizeHint().height()}px"
            assert dlg.sizeHint().width() <= 1240, f"Too wide: {dlg.sizeHint().width()}px"

            # 3. Distinct suggestion buttons in their respective columns
            left_col = dlg.findChild(QWidget, "editTicketLeftCol")
            assert left_col is not None
            assert dlg.btn_suggest_metadata.text() == "✨ AI Suggest Details"
            assert left_col.isAncestorOf(dlg.btn_suggest_metadata)
            assert dlg.btn_suggest_tags.text() == "✦ Suggest Tags"
            assert not left_col.isAncestorOf(dlg.btn_suggest_tags)

            # 4. All 12 Tab Color swatches + custom color picker fit inside left_col without clipping
            assert len(dlg.color_swatch_buttons) == 12
            last_sw = dlg.color_swatch_buttons[-1]
            sw_right = last_sw.mapTo(left_col, last_sw.rect().topRight()).x()
            picker_right = dlg.btn_custom_tab_color.mapTo(
                left_col, dlg.btn_custom_tab_color.rect().topRight()
            ).x()
            assert sw_right <= left_col.width(), (
                f"Last swatch clipped: {sw_right} > {left_col.width()}"
            )
            assert picker_right <= left_col.width(), (
                f"Custom color picker clipped: {picker_right} > {left_col.width()}"
            )

            # 5. Triage badge checkbox sits on its own full-width row below Apply Suggestion
            dlg._on_suggest_metadata_finished(
                dlg._suggest_request_id,
                TicketMetadataSuggestion(
                    company_name="Cie1",
                    subject="Image Editor enhancements",
                    triage_pill="P1",
                    missing_info_hint="",
                ),
            )
            dlg.btn_apply_suggestion.click()
            qapp.processEvents()
            assert dlg.chk_insert_triage_pill.isVisible() is True
            assert dlg.chk_insert_triage_pill.text() == "Insert [P1] triage badge into note on Save"
            btn_bottom = dlg.btn_apply_suggestion.mapTo(
                dlg.suggestion_strip, dlg.btn_apply_suggestion.rect().bottomLeft()
            ).y()
            chk_top = dlg.chk_insert_triage_pill.mapTo(
                dlg.suggestion_strip, dlg.chk_insert_triage_pill.rect().topLeft()
            ).y()
            assert chk_top >= btn_bottom, (
                f"Checkbox should be on row below Apply Suggestion ({chk_top} < {btn_bottom})"
            )
            assert dlg.chk_insert_triage_pill.sizeHint().width() <= dlg.suggestion_strip.width(), (
                f"Checkbox text clipped: {dlg.chk_insert_triage_pill.sizeHint().width()} > "
                f"{dlg.suggestion_strip.width()}"
            )

        # Verify on Main T-Notes EditTicketDialog
        main_idx = next(
            i
            for i in range(main_win.tab_widget.count())
            if main_win.tab_widget.get_scratchpad_id_at(i) == t1_id
        )
        main_checked: list[bool] = []

        def _check_main() -> None:
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            _assert_dialog_layout(modal)
            main_checked.append(True)
            modal.reject()

        QTimer.singleShot(30, _check_main)
        main_win._edit_tab_metadata(main_win.tab_widget, main_idx)
        qapp.processEvents()
        assert main_checked == [True]

        # Verify 1:1 parity on DetachedTicketWindow EditTicketDialog
        detached = main_win.detach_active_ticket(t1_id)
        assert detached is not None
        qapp.processEvents()
        det_checked: list[bool] = []

        def _check_detached() -> None:
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, EditTicketDialog)
            assert modal.parent() is detached
            _assert_dialog_layout(modal)
            det_checked.append(True)
            modal.reject()

        QTimer.singleShot(30, _check_detached)
        detached._edit_tab_metadata(detached.tab_widget, 0)
        qapp.processEvents()
        assert det_checked == [True]
    finally:
        try:
            if getattr(main_win, "_detached_window", None) is not None:
                main_win._detached_window.close()
            main_win.quit_application()
        except Exception:
            pass
