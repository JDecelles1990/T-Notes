"""Unit, native Windows Qt, Preferences, Detached 1:1 parity, and AST tests
for the offline bilingual (EN/FR) IT-safe spell-checker.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QTextEdit

import src.core.spellcheck_engine as spellcheck_engine
from src.core.autocomplete_engine import AutocompleteConfig
from src.core.notepadpp_features_config import (
    NOTEPADPP_FEATURE_PRESETS,
    NOTEPADPP_SETTING_KEYS,
)
from src.core.spellcheck_engine import (
    BilingualSpellChecker,
    MisspelledSpan,
    SPELLCHECK_ENABLED_KEY,
    SPELLCHECK_LANGUAGE_KEY,
    SpellCheckConfig,
    clear_session_ignored,
    collect_company_contact_terms,
    extract_checkable_words,
    get_shared_spellchecker,
    match_word_casing,
    sanitize_spellcheck_config,
    spellcheck_config_to_settings,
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
from src.ui.components.editor import TechPadEditor
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


@pytest.fixture(autouse=True)
def _reset_session_ignores():
    clear_session_ignored()
    yield
    clear_session_ignored()


@pytest.fixture
def isolated_app(qapp, tmp_path):
    """Spins up an isolated TechPadMainWindow backed by a temporary SQLite database."""
    db_file = tmp_path / "spellcheck_parity.db"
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
    company_service = CompanyService(company_repo)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    win.show()
    qapp.processEvents()
    yield {
        "win": win,
        "settings": settings_service,
        "scratch": scratch_service,
        "company": win.company_service or company_service,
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
    ed.resize(760, 480)
    ed.show()
    ed.setFocus()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


def _find_action(menu, substring: str):
    for act in menu.actions():
        if substring in act.text():
            return act
    return None


def _spellcheck_underlines(editor: TechPadEditor) -> list[tuple[str, QTextEdit.ExtraSelection]]:
    results: list[tuple[str, QTextEdit.ExtraSelection]] = []
    for sel in editor.extraSelections():
        if (
            sel.format.underlineStyle() == QTextCharFormat.UnderlineStyle.SpellCheckUnderline
            and sel.format.underlineColor().name().lower() == "#ff5370"
        ):
            results.append((sel.cursor.selectedText(), sel))
    return results


# ---------------------------------------------------------------------------
# 1. Pure-Python Engine Tests
# ---------------------------------------------------------------------------


class TestSpellCheckEngine:
    def test_config_sanitization_and_serialization(self):
        cfg = sanitize_spellcheck_config({})
        assert cfg == SpellCheckConfig(enabled=True, language="bilingual")

        coerced = sanitize_spellcheck_config(
            {
                SPELLCHECK_ENABLED_KEY: "false",
                SPELLCHECK_LANGUAGE_KEY: "FR",
            }
        )
        assert coerced == SpellCheckConfig(enabled=False, language="fr")

        fallback = sanitize_spellcheck_config({"enabled": "bogus", "language": "de"})
        assert fallback == SpellCheckConfig(enabled=True, language="bilingual")

        assert spellcheck_config_to_settings(SpellCheckConfig(enabled=False, language="en")) == {
            SPELLCHECK_ENABLED_KEY: "false",
            SPELLCHECK_LANGUAGE_KEY: "en",
        }

    def test_english_and_french_typos_spans_suggestions_and_casing(self):
        checker = BilingualSpellChecker()

        # English typos
        en_spans = checker.find_misspellings("Please check your compter and say helo.", language="en")
        assert [s.word for s in en_spans] == ["compter", "helo"]
        en_compter_sugs = checker.suggest_corrections("compter", language="en", max_suggestions=5)
        assert "computer" in en_compter_sugs
        assert en_compter_sugs[0] == "computer"
        assert "hello" in checker.suggest_corrections("helo", language="bilingual", max_suggestions=5)

        # French typos + elision prefix splitting
        fr_text = "Le couriel et l'ordinater ne répondent pas."
        fr_spans = checker.find_misspellings(fr_text, language="bilingual")
        assert [s.word for s in fr_spans] == ["couriel", "ordinater"]
        # Exact span indices point strictly at "ordinater", not "l'"
        ord_span = fr_spans[1]
        assert fr_text[ord_span.start : ord_span.end] == "ordinater"
        assert "courriel" in checker.suggest_corrections("couriel", language="bilingual", max_suggestions=5)
        assert "ordinateur" in checker.suggest_corrections("ordinater", language="bilingual", max_suggestions=5)

        # Capitalization preservation
        assert checker.suggest_corrections("Courieel", language="fr", max_suggestions=5)[0] == "Courriel"
        assert checker.suggest_corrections("HELO", language="en", max_suggestions=5)[0] == "HELO".replace("HELO", checker.suggest_corrections("helo", language="en", max_suggestions=5)[0].upper())
        assert match_word_casing("Courieel", "courriel") == "Courriel"
        assert match_word_casing("ORDINATER", "ordinateur") == "ORDINATEUR"
        assert match_word_casing("couriel", "courriel") == "courriel"

    def test_bilingual_vs_single_language_modes(self):
        checker = BilingualSpellChecker()

        # Mixed EN + FR sentence passes cleanly in bilingual mode
        mixed = "Le serveur Windows est prêt pour le déploiement"
        assert checker.find_misspellings(mixed, language="bilingual") == []

        # "en" flags French-only words
        en_flagged = {s.word for s in checker.find_misspellings(mixed, language="en")}
        assert {"serveur", "prêt", "déploiement"}.issubset(en_flagged)

        # "fr" flags English-only words
        fr_sample = "The computer needs a ready update today"
        fr_flagged = {s.word for s in checker.find_misspellings(fr_sample, language="fr")}
        assert {"computer", "update", "ready"}.issubset(fr_flagged)

        # "bilingual" accepts both EN and FR prose including aujourd'hui & d'accès
        assert checker.find_misspellings("Today aujourd'hui problème d'accès mailbox inbox", language="bilingual") == []

        # Default T-Notes Welcome text produces zero false positives
        welcome_text = (
            "Welcome to T-Notes 🚀\n"
            "Use this tab for troubleshooting notes, CLI logs, and screenshot snips (Win+Shift+S)."
        )
        assert checker.find_misspellings(welcome_text, language="bilingual") == []

    def test_it_safe_skip_rules_zero_false_positives(self):
        checker = BilingualSpellChecker()
        it_samples = (
            "Run Get-Mailbox Set-ADUser Test-NetConnection on host",
            "Open https://portal.azure.com and www.contoso.com",
            "Email client@alpine.example about HKLM\\Software\\Policies",
            r"Check C:\Windows\System32 and \\filesrv01\share and /etc/hosts",
            "GUID 550e8400-e29b-41d4-a716-446655440000 IP 192.168.1.10 v6 2001:db8::1",
            "MAC 00:1A:2B:3C:4D:5E code 0x80070005 ticket INC-40291 #456",
            "Upgrade Win11 M365 O365 SHA256 kb5034441 with PySide6",
            "Verify MFA GPO DNS DHCP UPN VLAN BSOD SSO RMM VIP AD",
            "Check OneDrive SharePoint BitLocker PowerShell FileVault camelCase",
        )
        for line in it_samples:
            assert checker.find_misspellings(line, language="bilingual") == [], f"False positive in: {line}"

        # Lines > 500 chars are skipped cleanly
        long_line = "zyxwvut " * 80
        assert len(long_line) > 500
        assert extract_checkable_words(long_line) == []
        assert checker.find_misspellings(long_line, language="bilingual") == []

        # Custom Dictionary, IT Glossary, Company & Contact whitelist, and session ignore
        assert checker.find_misspellings("Zorblaxian custom term", language="bilingual", extra_whitelist=["Zorblaxian"]) == []
        company_terms = collect_company_contact_terms(
            ticket={"client_name": "Kryptonex Corp"},
            company={"display_name": "Kryptonex Corp", "shortcode": "KRPX", "contact_name": "Jean-Luc Bélanger"},
        )
        assert checker.find_misspellings("Client Kryptonex spoke with Bélanger", language="bilingual", extra_whitelist=company_terms) == []

        checker.ignore_for_session("qwertzuiop")
        assert checker.find_misspellings("Testing qwertzuiop", language="bilingual") == []

    def test_settings_service_round_trip_and_notepadpp_contract_unchanged(self, tmp_path: Path):
        db = DatabaseManager(tmp_path / "sc_settings.db")
        init_database(db)
        try:
            svc = SettingsService(SessionRepository(db))
            assert svc.get_spellcheck_config() == SpellCheckConfig(enabled=True, language="bilingual")
            events: list[tuple[str, str]] = []
            svc.add_listener(lambda k, v: events.append((k, v)))

            saved = svc.save_spellcheck_config(SpellCheckConfig(enabled=False, language="fr"))
            assert saved == SpellCheckConfig(enabled=False, language="fr")
            assert svc.get_spellcheck_config() == SpellCheckConfig(enabled=False, language="fr")
            assert (SPELLCHECK_ENABLED_KEY, "false") in events
            assert (SPELLCHECK_LANGUAGE_KEY, "fr") in events

            # Existing 10-toggle NotepadPPFeaturesConfig contract stays strictly untouched
            assert len(NOTEPADPP_SETTING_KEYS) == 10
            assert SPELLCHECK_ENABLED_KEY not in NOTEPADPP_SETTING_KEYS.values()
            assert set(NOTEPADPP_FEATURE_PRESETS.keys()) == {"full", "log_triage", "minimalist"}
        finally:
            db.close()

    def test_graceful_degradation_when_library_unavailable(self, monkeypatch):
        monkeypatch.setattr(spellcheck_engine, "_SPELLCHECKER_AVAILABLE", False)
        monkeypatch.setattr(spellcheck_engine, "_EN_CHECKER", None)
        monkeypatch.setattr(spellcheck_engine, "_FR_CHECKER", None)

        checker = BilingualSpellChecker()
        assert spellcheck_engine.is_spellchecker_available() is False
        assert checker.find_misspellings("helo couriel ordinater", language="bilingual") == []
        assert checker.suggest_corrections("helo", language="bilingual") == []


# ---------------------------------------------------------------------------
# 2. Non-Destructive Qt Editor, CLI Block Skipping & Right-Click Menu Tests
# ---------------------------------------------------------------------------


class TestEditorSpellCheckQt:
    def test_prose_flagged_cli_block_skipped_images_safe_and_zero_mutation(self, standalone_editor, qapp):
        ed = standalone_editor
        html = (
            "<p>Please check l'ordinater and helo right now.</p>"
            '<table width="100%" bgcolor="#252526"><tr><td>xyzzyfoobar badcmdletzz</td></tr></table>'
            '<div style="background-color: #252526; font-family: Consolas, monospace;"><code>anotherclitoken</code></div>'
            "<p>Done.</p>"
        )
        ed.load_content(html)

        # Also embed a real QImage resource (\ufffc) beside a typo
        img = QImage(16, 12, QImage.Format.Format_ARGB32)
        img.fill(QColor("#38bdf8"))
        ed.document().addResource(ed.document().ResourceType.ImageResource, "image://local/t.jpg", img)
        cur = ed.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        cur.insertImage("image://local/t.jpg")
        cur.insertText(" couriel")
        ed.document().setModified(False)
        before_html = ed.toHtml()

        ed.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()

        flagged = [w for w, _ in _spellcheck_underlines(ed)]
        assert flagged == ["ordinater", "helo", "couriel"]
        assert "xyzzyfoobar" not in flagged
        assert "badcmdletzz" not in flagged
        assert "anotherclitoken" not in flagged
        assert ed.document().isModified() is False
        assert ed.toHtml() == before_html

    def test_inserted_cli_code_block_via_editor_helper_is_skipped(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("Normal prose with couriel")
        cur = ed.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        ed.setTextCursor(cur)
        ed._insert_code_block()
        # Move inside newly created CLI block and type nonsense
        doc = ed.document()
        for i in range(doc.blockCount()):
            blk = doc.findBlockByNumber(i)
            if ed._find_cli_code_block_range(blk) is not None:
                c = QTextCursor(blk)
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                c.insertText(" zyxwvutsrq")
                break
        ed.document().setModified(False)
        ed.run_spellcheck_now()
        flagged = [w for w, _ in _spellcheck_underlines(ed)]
        assert flagged == ["couriel"]
        assert "zyxwvutsrq" not in flagged
        assert ed.document().isModified() is False

    def test_right_click_suggestion_replace_preserves_formatting_and_single_undo(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setHtml('<p>Check <b><span style="color:#38bdf8;">l\'ordinater</span></b> now.</p>')
        ed.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()

        idx = ed.toPlainText().index("ordinater")
        cur = ed.textCursor()
        cur.setPosition(idx + 2)
        rect = ed.cursorRect(cur)
        menu = ed.create_custom_context_menu(rect.center())
        try:
            act_fix = _find_action(menu, "ordinateur")
            assert act_fix is not None
            assert _find_action(menu, 'Add "ordinater" to Custom Dictionary') is not None
            assert _find_action(menu, 'Ignore "ordinater" (Session)') is not None
            act_fix.trigger()
        finally:
            menu.deleteLater()
        qapp.processEvents()

        assert "l'ordinateur" in ed.toPlainText()
        assert _spellcheck_underlines(ed) == []

        # Formatting preserved on replacement
        probe = ed.textCursor()
        new_idx = ed.toPlainText().index("ordinateur")
        probe.setPosition(new_idx)
        probe.setPosition(new_idx + 1, QTextCursor.MoveMode.KeepAnchor)
        assert probe.charFormat().font().bold() is True

        # Single Ctrl+Z undo reverts cleanly
        ed.undo()
        qapp.processEvents()
        assert "l'ordinater" in ed.toPlainText()

    def test_no_suggestions_item_disabled_for_gibberish(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("Check xqzjvkpmwq")
        ed.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()

        idx = ed.toPlainText().index("xqzjvkpmwq")
        cur = ed.textCursor()
        cur.setPosition(idx + 3)
        menu = ed.create_custom_context_menu(ed.cursorRect(cur).center())
        try:
            no_sug = _find_action(menu, "(No spelling suggestions)")
            assert no_sug is not None
            assert no_sug.isEnabled() is False
        finally:
            menu.deleteLater()

    def test_extra_selection_coexistence_and_layer_order(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("Host 10.0.0.1 failed couriel retry 10.0.0.1")
        ed.document().setModified(False)

        # Bookmarks
        ed.toggle_bookmark(0)
        # Split-View Diff
        from src.core.split_diff_engine import DiffLineHighlight

        ed.set_diff_highlights([DiffLineHighlight(line_index=0, kind="changed")], [])
        # Spell-Check
        ed.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        # Smart Occurrence
        s_idx = ed.toPlainText().index("10.0.0.1")
        c = ed.textCursor()
        c.setPosition(s_idx)
        c.setPosition(s_idx + 8, QTextCursor.MoveMode.KeepAnchor)
        ed.setTextCursor(c)
        ed._update_smart_highlights()
        # Find/Replace
        find_sel = QTextEdit.ExtraSelection()
        fc = ed.textCursor()
        fc.setPosition(0)
        fc.setPosition(4, QTextCursor.MoveMode.KeepAnchor)
        find_sel.cursor = fc
        find_sel.format.setBackground(QColor("#f59e0b"))
        ed.set_find_extra_selections([find_sel])
        # TTS
        ed.set_tts_highlight(0, 4, paused=False)
        qapp.processEvents()

        # Re-running spellcheck must NOT wipe any other layer
        ed.run_spellcheck_now()
        assert len(ed._bookmark_extra_selections) == 1
        assert len(ed._diff_extra_selections) == 1
        assert len(ed._spellcheck_selections) == 1
        assert len(ed._smart_highlight_selections) == 1
        assert len(ed._find_extra_selections) == 1
        assert len(ed._tts_extra_selections) == 1
        assert len(ed.extraSelections()) == 6
        assert ed.document().isModified() is False

        # Verify exact merge order: Bookmarks -> Diff -> Spell-Check -> Smart -> Find -> TTS
        all_sels = ed.extraSelections()
        assert all_sels[2].format.underlineStyle() == QTextCharFormat.UnderlineStyle.SpellCheckUnderline
        assert all_sels[2].format.underlineColor().name().lower() == "#ff5370"
        assert all_sels[5].format.underlineColor().name().lower() == "#38f9ff"

    def test_stale_spellcheck_selections_pruned_immediately_on_set_plain_text(self, standalone_editor, qapp):
        ed = standalone_editor
        ed.setPlainText("Check couriel and helo now.")
        ed.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()
        assert [w for w, _ in _spellcheck_underlines(ed)] == ["couriel", "helo"]

        # Replacing text immediately drops stale ExtraSelections BEFORE the 400ms timer fires
        ed.setPlainText("First mailbox error happened.")
        assert ed._spellcheck_timer.isActive() is True
        assert _spellcheck_underlines(ed) == []
        assert ed._spellcheck_active_spans == []


# ---------------------------------------------------------------------------
# 3. Preferences Dialog & Detached Window 1:1 Parity Tests
# ---------------------------------------------------------------------------


class TestPreferencesAndDetachedParity:
    def test_settings_dialog_spellcheck_controls_and_round_trip(self, qapp):
        dlg = SettingsDialog(
            {
                SPELLCHECK_ENABLED_KEY: "true",
                SPELLCHECK_LANGUAGE_KEY: "bilingual",
            }
        )
        try:
            assert hasattr(dlg, "spellcheck_group")
            assert dlg.chk_spellcheck_enabled.isChecked() is True
            assert dlg.combo_spellcheck_language.isEnabled() is True
            assert dlg.combo_spellcheck_language.count() == 3

            # Unchecking disables combo box cleanly
            dlg.chk_spellcheck_enabled.setChecked(False)
            assert dlg.combo_spellcheck_language.isEnabled() is False
            dlg.chk_spellcheck_enabled.setChecked(True)
            assert dlg.combo_spellcheck_language.isEnabled() is True

            fr_idx = dlg.combo_spellcheck_language.findData("fr")
            assert fr_idx >= 0
            dlg.combo_spellcheck_language.setCurrentIndex(fr_idx)
            saved = dlg.get_settings()
            assert saved[SPELLCHECK_ENABLED_KEY] == "true"
            assert saved[SPELLCHECK_LANGUAGE_KEY] == "fr"
            assert dlg.get_spellcheck_config() == SpellCheckConfig(enabled=True, language="fr")
        finally:
            dlg.close()
            dlg.deleteLater()
            qapp.processEvents()

    def test_main_and_detached_split_live_toggle_language_dictionary_ignore_and_company(self, isolated_app):
        win = isolated_app["win"]
        settings = isolated_app["settings"]
        company_svc = isolated_app["company"]
        qapp = isolated_app["qapp"]

        # Create 3 tickets: Main + Detached left + Detached split
        win.create_new_tab()
        win.create_new_tab()
        qapp.processEvents()

        main_ed = win.tab_widget.get_editor_at(0)
        main_ed.setPlainText("Le serveur est prêt; check couriel and computer")
        main_ed.document().setModified(False)
        main_html_before = main_ed.toHtml()

        win.tab_widget.setCurrentIndex(1)
        det_win = win.detach_active_ticket()
        assert det_win is not None
        det_left_ed = det_win.tab_widget.get_current_editor()
        det_left_ed.setPlainText("Le serveur est prêt; check couriel and computer")
        det_left_ed.document().setModified(False)
        det_left_html_before = det_left_ed.toHtml()

        # Open a second ticket inside Detached Split View
        win.tab_widget.setCurrentIndex(1)
        det_split_ed = win.tab_widget.get_current_editor()
        det_split_ed.setPlainText("Check customtypo and ignorablespam")
        win.detach_active_ticket()
        det_win.move_ticket_to_detached_split_requested.emit(det_split_ed.scratchpad_id)
        qapp.processEvents()
        det_win.show()
        qapp.processEvents()

        # Bilingual mode: serveur / prêt / computer valid, only couriel flagged
        win.apply_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()
        assert [w for w, _ in _spellcheck_underlines(main_ed)] == ["couriel"]
        assert [w for w, _ in _spellcheck_underlines(det_left_ed)] == ["couriel"]
        assert "customtypo" in [w for w, _ in _spellcheck_underlines(det_split_ed)]

        # Switch live to EN -> flags French words across BOTH Main & Detached
        settings.save_spellcheck_config(SpellCheckConfig(enabled=True, language="en"))
        qapp.processEvents()
        assert "serveur" in [w for w, _ in _spellcheck_underlines(main_ed)]
        assert "serveur" in [w for w, _ in _spellcheck_underlines(det_left_ed)]
        assert "computer" not in [w for w, _ in _spellcheck_underlines(main_ed)]

        # Switch live to FR -> flags English word across BOTH Main & Detached
        settings.save_spellcheck_config(SpellCheckConfig(enabled=True, language="fr"))
        qapp.processEvents()
        assert "computer" in [w for w, _ in _spellcheck_underlines(main_ed)]
        assert "computer" in [w for w, _ in _spellcheck_underlines(det_left_ed)]
        assert "serveur" not in [w for w, _ in _spellcheck_underlines(det_left_ed)]

        # Toggle OFF -> clears underlines, stops timers, omits right-click spell items, zero HTML mutation
        settings.save_spellcheck_config(SpellCheckConfig(enabled=False, language="fr"))
        qapp.processEvents()
        assert _spellcheck_underlines(main_ed) == []
        assert _spellcheck_underlines(det_left_ed) == []
        assert _spellcheck_underlines(det_split_ed) == []
        assert not main_ed._spellcheck_timer.isActive()
        assert not det_left_ed._spellcheck_timer.isActive()
        assert main_ed.toHtml() == main_html_before
        assert det_left_ed.toHtml() == det_left_html_before
        assert main_ed.document().isModified() is False
        assert det_left_ed.document().isModified() is False

        idx_c = det_left_ed.toPlainText().index("couriel")
        cc = det_left_ed.textCursor()
        cc.setPosition(idx_c + 2)
        menu_off = det_left_ed.create_custom_context_menu(det_left_ed.cursorRect(cc).center())
        try:
            assert _find_action(menu_off, "Ignore") is None
            assert _find_action(menu_off, "courriel") is None
        finally:
            menu_off.deleteLater()

        # Re-enable bilingual & right-click Add to Custom Dictionary in Detached Split -> clears everywhere
        settings.save_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))
        qapp.processEvents()
        ct_idx = det_split_ed.toPlainText().index("customtypo")
        c_ct = det_split_ed.textCursor()
        c_ct.setPosition(ct_idx + 2)
        menu_add = det_split_ed.create_custom_context_menu(det_split_ed.cursorRect(c_ct).center())
        try:
            act_add = _find_action(menu_add, 'Add "customtypo" to Custom Dictionary')
            assert act_add is not None
            act_add.trigger()
        finally:
            menu_add.deleteLater()
        qapp.processEvents()
        assert "customtypo" in settings.get_autocomplete_config().custom_dictionary_raw
        assert "customtypo" not in [w for w, _ in _spellcheck_underlines(det_split_ed)]

        # Right-click Ignore (Session) clears word across both Main and Detached
        main_ed.setPlainText("Check ignorablespam here")
        main_ed.run_spellcheck_now()
        assert "ignorablespam" in [w for w, _ in _spellcheck_underlines(main_ed)]
        ig_idx = det_split_ed.toPlainText().index("ignorablespam")
        c_ig = det_split_ed.textCursor()
        c_ig.setPosition(ig_idx + 2)
        menu_ig = det_split_ed.create_custom_context_menu(det_split_ed.cursorRect(c_ig).center())
        try:
            act_ig = _find_action(menu_ig, 'Ignore "ignorablespam" (Session)')
            assert act_ig is not None
            act_ig.trigger()
        finally:
            menu_ig.deleteLater()
        qapp.processEvents()
        assert "ignorablespam" not in [w for w, _ in _spellcheck_underlines(det_split_ed)]
        assert "ignorablespam" not in [w for w, _ in _spellcheck_underlines(main_ed)]

        # Linked company & contact names are automatically whitelisted
        comp = company_svc.create_company("Zylopharma", contact_name="Alphonse Tremblayson")
        det_left_ed.setPlainText("Client Zylopharma contact Tremblayson")
        det_win._assign_company_to_active_ticket(comp["display_name"], company_id=comp["company_id"])
        qapp.processEvents()
        assert _spellcheck_underlines(det_left_ed) == []


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------


_RAW_SQL_RE = re.compile(
    r"\b(?:SELECT\s+(?:\*|\w+)\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|ALTER\s+TABLE|CREATE\s+TABLE)\b",
    re.IGNORECASE,
)


def test_layer_integrity_no_sqlite_raw_sql_or_blur():
    root = Path(__file__).resolve().parent.parent
    checked_files = (
        "src/core/spellcheck_engine.py",
        "src/ui/components/editor.py",
        "src/ui/dialogs/settings_dialog.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
        "src/ui/components/active_ticket_sidebar.py",
    )
    for rel in checked_files:
        path = root / rel
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name != "sqlite3" for alias in node.names), f"sqlite3 import in {rel}"
            if isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3", f"sqlite3 import in {rel}"
        assert _RAW_SQL_RE.search(src) is None, f"Raw SQL found in {rel}"
        assert "QGraphicsBlurEffect" not in src, f"QGraphicsBlurEffect found in {rel}"
