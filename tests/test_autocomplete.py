"""Comprehensive unit, native Qt, Main/Detached 1:1 parity, custom dictionary, and AST tests
for Notepad++-style text auto-completion.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.core.autocomplete_engine import (
    BILINGUAL_IT_GLOSSARY,
    AutocompleteConfig,
    AutocompleteItem,
    CustomDictionaryEntry,
    append_to_custom_dictionary,
    extract_word_prefix,
    fold_text,
    normalize_dictionary_candidate,
    parse_custom_dictionary,
    rank_suggestions,
    sanitize_autocomplete_config,
    tokenize_document_words,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.ui.components.autocomplete_popup import AutocompletePopup, badge_for_source
from src.ui.components.editor import TechPadEditor
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_app(qapp, tmp_path):
    """Spins up an isolated TechPadMainWindow backed by a temporary SQLite database."""
    db_file = tmp_path / "autocomplete_parity.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    company_repo = M365CompanyRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    settings_service = SettingsService(session_repo)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    company_service = win.company_service
    win.show()
    qapp.processEvents()
    yield {
        "win": win,
        "settings": settings_service,
        "scratch": scratch_service,
        "company": company_service,
        "qapp": qapp,
    }
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


@pytest.fixture
def standalone_editor(qapp):
    ed = TechPadEditor(1, None)
    ed.resize(720, 480)
    ed.show()
    ed.setFocus()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


def _type_text(widget, text: str, qapp) -> None:
    for ch in text:
        QTest.keyClicks(widget, ch)
        qapp.processEvents()


def _find_context_action(menu, substring: str):
    for act in menu.actions():
        if substring in act.text():
            return act
    return None


# ---------------------------------------------------------------------------
# 1. Pure-Python Engine Tests
# ---------------------------------------------------------------------------


class TestAutocompleteEngine:
    def test_extract_word_prefix_handles_standard_it_and_french_tokens(self):
        assert extract_word_prefix("hello world", 11) == ("world", 6, 11)
        assert extract_word_prefix("effectuer réin", 14) == ("réin", 10, 14)
        assert extract_word_prefix("host SRV-DC", 11) == ("SRV-DC", 5, 11)
        assert extract_word_prefix("run Get-Mg", 10) == ("Get-Mg", 4, 10)
        assert extract_word_prefix("upn client@alp", 14) == ("client@alp", 4, 14)
        assert extract_word_prefix("server app_node.local", 21) == ("app_node.local", 7, 21)

    def test_extract_word_prefix_triggers_and_boundaries(self):
        assert extract_word_prefix(";mfa", 4) == (";mfa", 0, 4)
        assert extract_word_prefix("note /flush", 11) == ("/flush", 5, 11)
        assert extract_word_prefix(";", 1) == ("", 1, 1)
        assert extract_word_prefix("/", 1) == ("", 1, 1)
        assert extract_word_prefix("word ", 5) == ("", 5, 5)
        assert extract_word_prefix("word, ", 6) == ("", 6, 6)
        assert extract_word_prefix("word!", 5) == ("", 5, 5)
        assert extract_word_prefix("https://x.com/flush", 19) == ("flush", 14, 19)
        # Mid-word suppressed by default, allowed on manual trigger
        assert extract_word_prefix("testing", 3, allow_mid_word=False) == ("", 3, 3)
        assert extract_word_prefix("testing", 3, allow_mid_word=True) == ("tes", 0, 3)

    def test_fold_text_and_accent_insensitive_matching(self):
        assert fold_text("Réinitialisation") == "reinitialisation"
        assert fold_text("boîte aux lettres") == "boite aux lettres"

        items_reinit = rank_suggestions("reinit", [], glossary_words=BILINGUAL_IT_GLOSSARY)
        assert any(it.text == "réinitialisation" and it.source == "glossary" for it in items_reinit)

        items_boite = rank_suggestions("boite", [], glossary_words=BILINGUAL_IT_GLOSSARY)
        assert any(it.text == "boîte aux lettres" and it.source == "glossary" for it in items_boite)

    def test_tokenize_document_words_excludes_noise_and_dividers(self):
        text = "SRV-DC01 123456\n-----\n=====\n\ufffc\nRéinitialisation reinitialisation Reinitialisation\n"
        tokens = tokenize_document_words(text, min_len=3)
        assert "SRV-DC01" in tokens
        assert "123456" not in tokens
        assert "-----" not in tokens
        assert "=====" not in tokens
        assert len([t for t in tokens if fold_text(t) == "reinitialisation"]) == 1

    def test_sanitize_autocomplete_config_clamps_bounds_and_invalid_types(self):
        cfg = sanitize_autocomplete_config(
            {
                "enabled": "false",
                "min_chars": 99,
                "max_suggestions": 1,
                "accept_with_tab": "0",
                "accept_with_enter": "yes",
                "include_open_tabs": "off",
                "include_it_glossary": "on",
                "include_custom_dictionary": "1",
                "custom_dictionary_raw": None,
            }
        )
        assert cfg.enabled is False
        assert cfg.min_chars == 6
        assert cfg.max_suggestions == 4
        assert cfg.accept_with_tab is False
        assert cfg.accept_with_enter is True
        assert cfg.include_open_tabs is False
        assert cfg.include_it_glossary is True
        assert cfg.include_custom_dictionary is True
        assert cfg.custom_dictionary_raw == ""

        cfg_low = sanitize_autocomplete_config({"min_chars": True, "max_suggestions": "abc"})
        assert cfg_low.min_chars == 3
        assert cfg_low.max_suggestions == 8

        cfg_min = sanitize_autocomplete_config({"min_chars": 0, "max_suggestions": 50})
        assert cfg_min.min_chars == 2
        assert cfg_min.max_suggestions == 12

    def test_parse_custom_dictionary_terms_snippets_comments_dedup_and_limit(self):
        raw = "\n".join(
            [
                "# MSP header comment",
                "",
                "Exchange Online Protection",
                "exchange online protection",  # duplicate folded
                "gpuf => gpupdate /force",
                ";mfa => Bonjour,\\nVeuillez approuver la demande MFA.",
                "bad => ",
                " => missing trigger",
            ]
        )
        entries = parse_custom_dictionary(raw)
        assert len(entries) == 3
        assert entries[0].trigger == "Exchange Online Protection"
        assert entries[0].is_snippet is False
        assert entries[1].trigger == "gpuf"
        assert entries[1].insertion_text == "gpupdate /force"
        assert entries[1].is_snippet is True
        assert "→" in entries[1].display_label
        assert entries[2].trigger == ";mfa"
        assert "\n" in entries[2].insertion_text

        many = "\n".join(f"term{i}" for i in range(600))
        assert len(parse_custom_dictionary(many, max_entries=500)) == 500

    def test_rank_suggestions_five_tier_priority_dedup_and_exact_match(self):
        custom = parse_custom_dictionary("alp-custom => Alpine Custom Expansion\nalpine-term")
        items = rank_suggestions(
            "alp",
            active_ticket_words=["alpha-ticket", "Alpine-Shared"],
            company_words=["Alpine-Shared", "alpine-company"],
            open_tab_words=["alpine-company", "alpine-tab"],
            glossary_words=["alpine-tab", "alpine-glossary"],
            max_results=10,
            custom_entries=custom,
        )
        sources = [it.source for it in items]
        assert sources == ["custom", "custom", "ticket", "ticket", "company", "tabs", "glossary"]
        assert items[0].insertion_text == "Alpine Custom Expansion"

        # Exact match suppressed for plain words, allowed for snippet triggers
        snippet = parse_custom_dictionary(";mfa => Approve MFA prompt\nalpine")
        exact_plain = rank_suggestions("alpine", ["alpine"], custom_entries=snippet)
        assert exact_plain == []
        exact_snip = rank_suggestions(";mfa", [], custom_entries=snippet)
        assert len(exact_snip) == 1
        assert exact_snip[0].source == "custom"
        assert exact_snip[0].insertion_text == "Approve MFA prompt"

    def test_normalize_and_append_custom_dictionary_candidate(self):
        assert normalize_dictionary_candidate("  SRV-DC01\u2029  \ufffc  client@alpine.example  ") == (
            "SRV-DC01 client@alpine.example"
        )
        assert normalize_dictionary_candidate("réinitialisation") == "réinitialisation"
        assert normalize_dictionary_candidate("a") is None
        assert normalize_dictionary_candidate("\ufffc\ufffc") is None
        assert normalize_dictionary_candidate("x" * 201) is None
        assert normalize_dictionary_candidate("foo => bar") is None

        base = "# keep comment\nRéinitialisation"
        updated, status = append_to_custom_dictionary(base, "reinitialisation")
        assert status == "duplicate"
        assert updated == base

        updated2, status2 = append_to_custom_dictionary(base, "Get-MgAuditLogSignIn")
        assert status2 == "added"
        assert "# keep comment" in updated2
        assert updated2.endswith("\nGet-MgAuditLogSignIn")

        full = "\n".join(f"item{i}" for i in range(5))
        _, status3 = append_to_custom_dictionary(full, "extra-item", max_entries=5)
        assert status3 == "limit_reached"


# ---------------------------------------------------------------------------
# 2. Native Qt Editor, Popup, Key-Priority & Zero-Regression Tests
# ---------------------------------------------------------------------------


class TestEditorAndPopupQt:
    def test_typing_shows_popup_without_focus_steal_and_nav_accept_undo(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.load_content("<p>WorkstationDiagnosticReport placeholder</p>")
        ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(ed, Qt.Key_Return)
        qapp.processEvents()

        _type_text(ed, "Work", qapp)
        assert ed.is_autocomplete_visible()
        assert ed.hasFocus() is True

        popup = ed._autocomplete_popup
        assert isinstance(popup, AutocompletePopup)
        assert bool(popup.windowFlags() & Qt.WindowType.ToolTip)
        assert popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating) is True
        assert popup.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert popup.list_widget.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert popup.current_text() == "WorkstationDiagnosticReport"

        # Navigate Down/Up and accept with Tab
        QTest.keyClick(ed, Qt.Key_Down)
        QTest.keyClick(ed, Qt.Key_Up)
        qapp.processEvents()
        QTest.keyClick(ed, Qt.Key_Tab)
        qapp.processEvents()
        assert not ed.is_autocomplete_visible()
        assert ed.toPlainText().endswith("WorkstationDiagnosticReport")

        # One Ctrl+Z / undo reverts cleanly back to typed prefix
        ed.undo()
        qapp.processEvents()
        assert ed.toPlainText().endswith("Work")

    def test_enter_accept_and_escape_dismiss_and_ctrl_space_manual_trigger(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.load_content("<p>AuthentificationOK</p>")
        ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(ed, Qt.Key_Return)
        qapp.processEvents()

        # At 2 chars auto-popup stays hidden; Ctrl+Space triggers manually
        _type_text(ed, "Au", qapp)
        assert not ed.is_autocomplete_visible()
        QTest.keyClick(ed, Qt.Key_Space, Qt.ControlModifier)
        qapp.processEvents()
        assert ed.is_autocomplete_visible()
        assert ed.hasFocus() is True

        # Escape hides popup cleanly without closing editor
        QTest.keyClick(ed, Qt.Key_Escape)
        qapp.processEvents()
        assert not ed.is_autocomplete_visible()
        assert ed.isVisible() is True

        # Trigger again and accept via Enter
        QTest.keyClick(ed, Qt.Key_Space, Qt.ControlModifier)
        qapp.processEvents()
        QTest.keyClick(ed, Qt.Key_Return)
        qapp.processEvents()
        assert not ed.is_autocomplete_visible()
        assert "AuthentificationOK" in ed.toPlainText().splitlines()[-1]

    def test_zero_regressions_tables_dividers_checklists_and_ctrl_enter_kaomoji(self, standalone_editor, qapp):
        ed = standalone_editor

        # Table Tab navigation when popup hidden
        ed.insert_table(2, 2, has_header=True)
        qapp.processEvents()
        start_col = ed.textCursor().currentTable().cellAt(ed.textCursor()).column()
        assert not ed.is_autocomplete_visible()
        QTest.keyClick(ed, Qt.Key_Tab)
        qapp.processEvents()
        end_col = ed.textCursor().currentTable().cellAt(ed.textCursor()).column()
        assert end_col != start_col

        # Auto horizontal divider --- + Enter when popup hidden
        ed.clear()
        _type_text(ed, "---", qapp)
        assert not ed.is_autocomplete_visible()
        QTest.keyClick(ed, Qt.Key_Return)
        qapp.processEvents()
        assert "<table" in ed.toHtml().lower() or "<hr" in ed.toHtml().lower()

        # Interactive checklist [] + Space when popup hidden
        ed.clear()
        _type_text(ed, "[] ", qapp)
        qapp.processEvents()
        assert "task://toggle" in ed.toHtml()

        # Ctrl+Enter still inserts Kaomoji line even while popup is visible
        ed.load_content("<p>DiagnosticSampleText</p>")
        ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(ed, Qt.Key_Return)
        _type_text(ed, "Diag", qapp)
        assert ed.is_autocomplete_visible()
        before_text = ed.toPlainText()
        QTest.keyClick(ed, Qt.Key_Return, Qt.ControlModifier)
        qapp.processEvents()
        assert not ed.is_autocomplete_visible()
        assert "DiagnosticSampleText" not in ed.toPlainText().replace(before_text.splitlines()[0], "")
        assert len(ed.toPlainText()) > len(before_text) + 4


# ---------------------------------------------------------------------------
# 3. SettingsService, Preferences UI, Custom Dict Import/Export & Detached Parity
# ---------------------------------------------------------------------------


class TestSettingsCustomDictAndDetachedParity:
    def test_settings_roundtrip_and_import_export_utf8(self, isolated_app, tmp_path):
        settings: SettingsService = isolated_app["settings"]
        cfg = AutocompleteConfig(
            enabled=True,
            min_chars=2,
            accept_with_tab=True,
            accept_with_enter=False,
            include_open_tabs=True,
            include_it_glossary=False,
            max_suggestions=10,
            include_custom_dictionary=True,
            custom_dictionary_raw="réinit => Réinitialisation\\nMot de passe temporaire",
        )
        saved = settings.save_autocomplete_config(cfg)
        reloaded = settings.get_autocomplete_config()
        assert reloaded == saved
        assert reloaded.accept_with_enter is False
        assert reloaded.include_it_glossary is False

        dlg = SettingsDialog(settings.get_all_settings())
        try:
            assert dlg.get_autocomplete_config().custom_dictionary_raw == cfg.custom_dictionary_raw
            assert "1 entry" in dlg.lbl_custom_dict_count.text()

            export_file = tmp_path / "custom_dict_fr.txt"
            dlg.export_custom_dictionary_to_file(export_file)
            assert "réinit" in export_file.read_text(encoding="utf-8")

            dlg.txt_custom_dictionary.clear()
            assert "0 entries" in dlg.lbl_custom_dict_count.text()
            count = dlg.import_custom_dictionary_from_file(export_file)
            assert count == 1
            assert "é" in dlg.txt_custom_dictionary.toPlainText()
        finally:
            dlg.close()
            dlg.deleteLater()

    def test_detached_window_parity_context_snippet_and_right_click_add(self, isolated_app):
        win: TechPadMainWindow = isolated_app["win"]
        settings: SettingsService = isolated_app["settings"]
        scratch: ScratchpadService = isolated_app["scratch"]
        company: CompanyService = isolated_app["company"]
        qapp = isolated_app["qapp"]

        company.create_company(
            "Alpine Ski House",
            primary_domain="alpine.example",
            notes="Primary firewall FortiGateHQ",
        )

        # Configure custom multi-line snippet & persist
        settings.save_autocomplete_config(
            AutocompleteConfig(
                enabled=True,
                min_chars=3,
                include_custom_dictionary=True,
                custom_dictionary_raw=";mfa => Bonjour,\\nVeuillez approuver la demande MFA.",
            )
        )

        # Create Main ticket (open tab context) + ticket to detach (linked to company)
        main_ed = win.tab_widget.get_current_editor()
        assert main_ed is not None
        main_ed.load_content("<p>MainTabUniqueToken</p>")

        win.create_new_tab()
        det_ed = win.tab_widget.get_current_editor()
        assert det_ed is not None
        det_id = det_ed.scratchpad_id
        scratch.update_metadata(det_id, "INC-9001", "Alpine Ski House", "MFA Reset")
        det_ed.load_content("<p>SelectMePhrase</p>")
        qapp.processEvents()

        # Detach ticket into DetachedTicketWindow
        det_win = win.detach_active_ticket()
        assert det_win is not None
        det_ed.setFocus()
        qapp.processEvents()

        # 1. Open-tab & company context inside DetachedTicketWindow
        det_ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(det_ed, Qt.Key_Return)
        _type_text(det_ed, "MainTabU", qapp)
        assert det_ed.is_autocomplete_visible()
        assert det_ed.hasFocus() is True
        assert det_ed._autocomplete_popup.current_text() == "MainTabUniqueToken"
        QTest.keyClick(det_ed, Qt.Key_Escape)

        det_ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(det_ed, Qt.Key_Return)
        _type_text(det_ed, "FortiGa", qapp)
        assert det_ed.is_autocomplete_visible()
        assert det_ed._autocomplete_popup.current_text() == "FortiGateHQ"
        QTest.keyClick(det_ed, Qt.Key_Escape)

        # 2. Custom multi-line snippet expansion + User badge + single-step undo
        det_ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(det_ed, Qt.Key_Return)
        _type_text(det_ed, ";mfa", qapp)
        assert det_ed.is_autocomplete_visible()
        item = det_ed._autocomplete_popup.current_item()
        assert item is not None and item.source == "custom"
        assert badge_for_source(item.source) == "User"
        assert "→" in item.text
        QTest.keyClick(det_ed, Qt.Key_Tab)
        qapp.processEvents()
        assert "Bonjour,\nVeuillez approuver la demande MFA." in det_ed.toPlainText()
        det_ed.undo()
        qapp.processEvents()
        assert det_ed.toPlainText().endswith(";mfa")

        # 3. Right-click ➕ Add to Custom Dictionary in Detached -> live in BOTH windows
        cur = det_ed.textCursor()
        cur.setPosition(0)
        cur.setPosition(len("SelectMePhrase"), QTextCursor.MoveMode.KeepAnchor)
        det_ed.setTextCursor(cur)
        menu = det_ed.create_custom_context_menu(det_ed.cursorRect().center())
        add_act = _find_context_action(menu, "Add to Custom Dictionary")
        assert add_act is not None and add_act.isEnabled()
        add_act.trigger()
        menu.deleteLater()
        qapp.processEvents()

        assert "SelectMePhrase" in settings.get_autocomplete_config().custom_dictionary_raw

        # Re-open menu on same selection -> disabled ✓ In Custom Dictionary
        menu2 = det_ed.create_custom_context_menu(det_ed.cursorRect().center())
        in_act = _find_context_action(menu2, "In Custom Dictionary")
        assert in_act is not None and not in_act.isEnabled()
        menu2.deleteLater()

        # Immediately available in Main T-Notes without restart
        main_ed.setFocus()
        main_ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(main_ed, Qt.Key_Return)
        _type_text(main_ed, "SelectMeP", qapp)
        assert main_ed.is_autocomplete_visible()
        assert main_ed._autocomplete_popup.current_item().source == "custom"
        QTest.keyClick(main_ed, Qt.Key_Escape)

        # 4. Disabling include_custom_dictionary hides custom suggestions live without deleting text
        settings.save_autocomplete_config(
            AutocompleteConfig(
                enabled=True,
                min_chars=3,
                include_custom_dictionary=False,
                custom_dictionary_raw=settings.get_autocomplete_config().custom_dictionary_raw,
            )
        )
        qapp.processEvents()
        assert "SelectMePhrase" in settings.get_autocomplete_config().custom_dictionary_raw
        det_ed.setFocus()
        det_ed.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(det_ed, Qt.Key_Return)
        _type_text(det_ed, ";mfa", qapp)
        assert not det_ed.is_autocomplete_visible()

        # 5. Image placeholder (\ufffc) or >200-char block omits dictionary action cleanly
        det_ed.load_content(f"<p>\ufffc {'a' * 210}</p>")
        c_img = det_ed.textCursor()
        c_img.setPosition(0)
        c_img.setPosition(1, QTextCursor.MoveMode.KeepAnchor)
        det_ed.setTextCursor(c_img)
        m_img = det_ed.create_custom_context_menu(det_ed.cursorRect().center())
        assert _find_context_action(m_img, "Custom Dictionary") is None
        m_img.deleteLater()

        c_long = det_ed.textCursor()
        c_long.setPosition(2)
        c_long.setPosition(212, QTextCursor.MoveMode.KeepAnchor)
        det_ed.setTextCursor(c_long)
        m_long = det_ed.create_custom_context_menu(det_ed.cursorRect().center())
        assert _find_context_action(m_long, "Custom Dictionary") is None
        m_long.deleteLater()


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check (Zero sqlite3 imports / zero raw SQL)
# ---------------------------------------------------------------------------


_RAW_SQL_RE = re.compile(
    r"^\s*(?:SELECT\s+.+\s+FROM\s+|INSERT\s+INTO\s+|UPDATE\s+\w+\s+SET\s+|DELETE\s+FROM\s+|CREATE\s+TABLE\s+|PRAGMA\s+)",
    re.IGNORECASE | re.DOTALL,
)


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/autocomplete_engine.py",
        "src/ui/components/autocomplete_popup.py",
        "src/ui/components/editor.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
    ],
)
def test_zero_sqlite3_and_zero_raw_sql_in_core_and_ui(rel_path: str):
    path = Path(__file__).resolve().parents[1] / rel_path
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3" and not alias.name.startswith("sqlite3."), rel_path
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert mod != "sqlite3" and not mod.startswith("sqlite3."), rel_path
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not _RAW_SQL_RE.match(node.value), f"Raw SQL literal found in {rel_path}: {node.value[:80]!r}"


def test_autocomplete_engine_has_zero_pyside6_imports():
    path = Path(__file__).resolve().parents[1] / "src/core/autocomplete_engine.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("PySide6")
