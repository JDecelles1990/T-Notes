"""Comprehensive unit + native Qt tests for the Right-Click Ticket TTS Reader."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

from src.core.tts_reader_state import (
    TabReadState,
    build_spoken_text_map,
    clamp_resume_position,
    compute_reading_progress_pct,
    next_speed_multiplier,
    resolve_reader_language,
    resolve_word_jump_target,
    resolve_word_span_at_spoken_offset,
    select_best_voice_name,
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
from src.ui.components.tts_reader_controller import TtsReaderCoordinator
from src.ui.detached_window import DetachedTicketWindow
from src.ui.main_window import TechPadMainWindow


# ---------------------------------------------------------------------------
# Deterministic Fake Backend (Zero Real Audio)
# ---------------------------------------------------------------------------


class FakeTtsBackend(QObject):
    """Deterministic in-memory TTS backend for unit and UI integration testing."""

    word_spoken = Signal(int, int)
    utterance_finished = Signal()
    backend_error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.spoken_calls: list[str] = []
        self.stop_calls: int = 0
        self.rate_calls: list[float] = []
        self.language_calls: list[str] = []
        self.available: bool = True
        self.missing_languages: set[str] = set()

    def is_available(self) -> bool:
        return self.available

    def set_rate_multiplier(self, multiplier: float) -> None:
        self.rate_calls.append(float(multiplier))

    def set_language(self, lang: str) -> tuple[bool, str]:
        norm = "FR" if str(lang).upper().startswith("FR") else "EN"
        self.language_calls.append(norm)
        if norm in self.missing_languages:
            return (
                False,
                f"{norm} voice pack not installed in Windows Settings — using default voice",
            )
        return True, "fr-CA" if norm == "FR" else "en-CA"

    def speak(self, text: str) -> None:
        self.spoken_calls.append(text)

    def stop(self) -> None:
        self.stop_calls += 1

    def emit_word(self, start: int, length: int) -> None:
        self.word_spoken.emit(start, length)

    def emit_finished(self) -> None:
        self.utterance_finished.emit()


def _find_action(menu, substring: str):
    for act in menu.actions():
        if substring in act.text():
            return act
        sub = act.menu()
        if sub is not None:
            found = _find_action(sub, substring)
            if found is not None:
                return found
    return None


@pytest.fixture
def isolated_workspace(qapp, tmp_path):
    """Creates an isolated TechPadMainWindow backed by a temp SQLite DB and FakeTtsBackend."""
    db_file = tmp_path / "tts_reader.db"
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
    fake_backend = FakeTtsBackend(win)
    coord = TtsReaderCoordinator(
        backend=fake_backend,
        scratchpad_service=scratch_service,
        company_service=getattr(win, "company_service", None),
        settings_service=getattr(win, "settings_service", None),
        parent=win,
    )
    win.tts_coordinator = coord
    for i in range(win.tab_widget.count()):
        ed = win.tab_widget.get_editor_at(i)
        if ed is not None:
            ed.set_tts_coordinator(coord)
    win.resize(1100, 750)
    win.show()
    qapp.processEvents()

    yield win, coord, fake_backend

    try:
        coord.shutdown()
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


# ---------------------------------------------------------------------------
# 1. Pure-Python Unit Tests (src/core/tts_reader_state.py)
# ---------------------------------------------------------------------------


def test_build_spoken_text_map_strips_images_and_dividers_with_exact_offsets():
    doc = "Alpha beta\n---\n\ufffcGamma delta"
    tmap = build_spoken_text_map(doc, 0, len(doc))
    assert "\ufffc" not in tmap.spoken_text
    assert "---" not in tmap.spoken_text
    assert [w.text for w in tmap.words] == ["Alpha", "beta", "Gamma", "delta"]
    for w in tmap.words:
        assert doc[w.doc_start : w.doc_end] == w.text

    # Map sayingWord offsets back to exact doc words
    gamma = tmap.words[2]
    resolved = resolve_word_span_at_spoken_offset(
        tmap, gamma.spoken_start, gamma.spoken_end - gamma.spoken_start
    )
    assert resolved == gamma
    assert doc[resolved.doc_start : resolved.doc_end] == "Gamma"


def test_clamp_resume_position_and_progress_and_speed_cycle():
    doc = "One two three four five"
    # Truncated mid-word position clamps safely to a valid word start
    state = TabReadState(
        scratchpad_id=1,
        mode="ticket",
        range_start=0,
        range_end=200,
        current_doc_pos=99,
        current_word_len=4,
        status="paused",
    )
    pos, end = clamp_resume_position(doc, state)
    assert end == len(doc)
    assert doc[pos:] == "five"

    tmap = build_spoken_text_map(doc, 0, len(doc))
    assert compute_reading_progress_pct(tmap, tmap.words[0].doc_start) == 0
    assert compute_reading_progress_pct(tmap, tmap.words[-1].doc_end) == 100
    assert 30 <= compute_reading_progress_pct(tmap, tmap.words[1].doc_start) <= 50

    assert next_speed_multiplier(0.85) == 1.0
    assert next_speed_multiplier(1.0) == 1.25
    assert next_speed_multiplier(1.25) == 1.5
    assert next_speed_multiplier(1.5) == 0.85


def test_resolve_reader_language_and_select_best_voice_name():
    # Company Directory explicit match
    assert resolve_reader_language({"language": "FR-CA"}, "Hello world") == "FR"
    assert resolve_reader_language({"language": "EN-CA"}, "Bonjour merci") == "EN"

    # Bilingual / unlinked auto-detect
    assert (
        resolve_reader_language(
            {"language": "Bilingual"},
            "Bonjour, problème de connexion pour votre courriel et billet.",
        )
        == "FR"
    )
    assert (
        resolve_reader_language(
            None,
            "Hello, please check the user account password and network access.",
        )
        == "EN"
    )
    assert resolve_reader_language(None, "12345", pref_default="FR") == "FR"
    assert resolve_reader_language(None, "12345", pref_default="EN") == "EN"

    # Locale ranking: fr-CA > fr-FR > fr-BE; en-CA > en-US > en-GB
    voices = [
        ("Hortense", "fr-FR"),
        ("Microsoft Claude", "fr-CA"),
        ("Microsoft Caroline", "fr-CA"),
        ("Zira", "en-US"),
        ("Microsoft Linda", "en-CA"),
        ("Hazel", "en-GB"),
    ]
    assert select_best_voice_name(voices, "FR") == "Microsoft Caroline"
    assert select_best_voice_name([("Hortense", "fr-FR")], "FR") == "Hortense"
    assert select_best_voice_name(voices, "EN") == "Microsoft Linda"
    assert select_best_voice_name([("Zira", "en-US")], "EN") == "Zira"
    assert select_best_voice_name([("Zira", "en-US")], "FR") is None


def test_resolve_word_jump_target_modes_and_image_rejection():
    doc = "Alpha beta \ufffc gamma delta epsilon"
    sel_state = TabReadState(
        scratchpad_id=1,
        mode="selection",
        range_start=0,
        range_end=len("Alpha beta"),
        current_doc_pos=0,
        current_word_len=5,
        status="playing",
    )

    # Clicking mid-word inside selection stays in selection mode
    res_in = resolve_word_jump_target(doc, 7, sel_state)
    assert res_in is not None
    assert res_in[2] == "selection"
    assert res_in[3].text == "beta"
    assert res_in[1] == sel_state.range_end

    # Clicking outside selection switches cleanly to ticket mode
    gamma_idx = doc.index("gamma")
    res_out = resolve_word_jump_target(doc, gamma_idx + 2, sel_state)
    assert res_out is not None
    assert res_out[2] == "ticket"
    assert res_out[3].text == "gamma"
    assert res_out[1] == len(doc)

    # Clicking directly on image placeholder returns None
    img_idx = doc.index("\ufffc")
    assert resolve_word_jump_target(doc, img_idx, sel_state) is None


# ---------------------------------------------------------------------------
# 2. Editor Highlighting, Pill Controls & Zero-Mutation Tests
# ---------------------------------------------------------------------------


def test_context_menu_read_selection_whole_ticket_find_merge_and_zero_mutation(isolated_workspace, qapp):
    win, coord, fake = isolated_workspace
    ed = win.tab_widget.get_current_editor()
    assert ed is not None

    text = "First second third fourth fifth sixth"
    ed.setPlainText(text)
    ed.document().setModified(False)
    html_before = ed.toHtml()

    # Add Find/Replace highlight first to prove merge doesn't wipe it
    ed.show_find_replace(replace_mode=False)
    ed.find_replace_bar.txt_find.setText("second")
    qapp.processEvents()
    find_count = len(ed._find_extra_selections)
    assert find_count >= 1

    # Select "third fourth" and trigger Read Selected Text via context menu
    cur = ed.textCursor()
    cur.setPosition(text.index("third"))
    cur.setPosition(text.index("fourth") + len("fourth"), QTextCursor.MoveMode.KeepAnchor)
    ed.setTextCursor(cur)

    menu = ed.create_custom_context_menu(QPoint(10, 10))
    try:
        act_sel = _find_action(menu, "Read Selected Text")
        act_all = _find_action(menu, "Read Whole Ticket")
        assert act_sel is not None
        assert act_all is not None
        act_sel.trigger()
        qapp.processEvents()
    finally:
        menu.deleteLater()

    assert fake.spoken_calls[-1] == "third fourth"
    pill = ed._tts_pill
    assert pill is not None and pill.isVisible()
    assert pill.btn_play_pause.text() == "⏸"

    # Simulated sayingWord advances highlight & preserves Find/Replace ExtraSelections
    fourth_offset = fake.spoken_calls[-1].index("fourth")
    fake.emit_word(fourth_offset, len("fourth"))
    qapp.processEvents()
    assert len(ed.extraSelections()) == find_count + 1
    assert ed.document().isModified() is False
    assert ed.toHtml() == html_before

    # Cycle speed 1.0x -> 1.25x restarts from current word ("fourth")
    pill.btn_speed.click()
    qapp.processEvents()
    assert pill.btn_speed.text() == "1.25x"
    assert fake.spoken_calls[-1] == "fourth"
    assert fake.rate_calls[-1] == 1.25

    # Pause & Stop
    pill.btn_play_pause.click()
    qapp.processEvents()
    assert pill.btn_play_pause.text() == "▶"
    assert "Paused" in pill.lbl_status.text()

    pill.btn_stop.click()
    qapp.processEvents()
    assert not pill.isVisible()
    assert coord.get_tab_state(ed.scratchpad_id) is None
    assert len(ed.extraSelections()) == find_count
    assert ed.document().isModified() is False
    assert ed.toHtml() == html_before


# ---------------------------------------------------------------------------
# 3. Tab-Switch Memory, Bilingual Auto-Match & Missing Voice Pack Tests
# ---------------------------------------------------------------------------


def test_tab_switch_memory_bilingual_auto_match_and_mid_read_switch(isolated_workspace, qapp):
    win, coord, fake = isolated_workspace

    # Create a FR-CA company and link Tab A to it
    if win.company_service is not None:
        win.company_service.create_company("Quebec IT Demo", language="FR-CA")
    ed_a = win.tab_widget.get_current_editor()
    assert ed_a is not None
    win.scratchpad_service.update_metadata(
        ed_a.scratchpad_id, "INC-FR", "Quebec IT Demo", "FR Ticket"
    )
    ed_a.setPlainText("Bonjour merci votre billet est résolu aujourd'hui")
    ed_a.document().setModified(False)

    # Create Tab B (English)
    win.create_new_tab()
    qapp.processEvents()
    ed_b = win.tab_widget.get_current_editor()
    assert ed_b is not None
    ed_b.setPlainText("Hello ticket resolved successfully today")
    ed_b.document().setModified(False)

    # Switch back to Tab A and start reading
    win.tab_widget.setCurrentIndex(0)
    qapp.processEvents()
    assert coord.read_whole_ticket(ed_a.scratchpad_id, ed_a) is True
    assert fake.language_calls[-1] == "FR"
    assert ed_a._tts_pill.btn_language.text() == "FR"

    # Advance to word #4 ("billet")
    spoken_a = fake.spoken_calls[-1]
    billet_idx = spoken_a.index("billet")
    fake.emit_word(billet_idx, len("billet"))
    qapp.processEvents()

    # Switch FR -> EN mid-read: must resume strictly from word #4 ("billet")
    ed_a._tts_pill.btn_language.click()
    qapp.processEvents()
    assert ed_a._tts_pill.btn_language.text() == "EN"
    assert fake.language_calls[-1] == "EN"
    assert fake.spoken_calls[-1].startswith("billet")

    # Switch back to FR, then switch to Tab B -> Tab A auto-pauses cleanly
    ed_a._tts_pill.btn_language.click()
    qapp.processEvents()
    assert ed_a._tts_pill.btn_language.text() == "FR"

    win.tab_widget.setCurrentIndex(1)
    qapp.processEvents()
    assert coord.is_tab_paused(ed_a.scratchpad_id) is True
    assert ed_a._tts_pill.btn_play_pause.text() == "▶"
    assert ed_b._tts_pill is None or not ed_b._tts_pill.isVisible()

    # Start reading Tab B in EN, verify Tab A stays FR paused
    assert coord.read_whole_ticket(ed_b.scratchpad_id, ed_b) is True
    assert ed_b._tts_pill.btn_language.text() == "EN"

    # Return to Tab A -> paused highlight + ▶ Resume pill + FR voice restored
    win.tab_widget.setCurrentIndex(0)
    qapp.processEvents()
    assert coord.is_tab_paused(ed_a.scratchpad_id) is True
    assert ed_a._tts_pill.isVisible()
    assert ed_a._tts_pill.btn_play_pause.text() == "▶"
    assert ed_a._tts_pill.btn_language.text() == "FR"
    assert len(ed_a._tts_extra_selections) == 1

    # Resume Tab A -> speaks strictly from "billet" onward (not from "Bonjour")
    ed_a._tts_pill.btn_play_pause.click()
    qapp.processEvents()
    assert fake.spoken_calls[-1].startswith("billet")
    assert "Bonjour" not in fake.spoken_calls[-1]

    # Missing FR voice pack surfaces non-blocking tooltip notice
    fake.missing_languages.add("FR")
    ed_a._tts_pill.btn_language.click()  # FR -> EN
    ed_a._tts_pill.btn_language.click()  # EN -> FR (missing)
    qapp.processEvents()
    assert "not installed" in ed_a._tts_pill.btn_language.toolTip().lower()


# ---------------------------------------------------------------------------
# 4. Ctrl+Click Word-Jump & Conflict Safety Tests (Main + Detached)
# ---------------------------------------------------------------------------


def test_ctrl_click_word_jump_and_link_checklist_safety(isolated_workspace, qapp):
    win, coord, fake = isolated_workspace
    ed = win.tab_widget.get_current_editor()
    assert ed is not None

    ed.setHtml(
        '<p>Word1 Word2 Word3 Word4 Word5 Target6 Word7</p>'
        '<p><a href="https://example.com">LinkText</a> '
        '<a href="task://toggle">[ ]</a> CheckItem</p>'
    )
    ed.document().setModified(False)
    qapp.processEvents()

    # While idle, Ctrl+Click must NOT start playback
    plain = ed.toPlainText()
    target_pos = plain.index("Target6") + 2
    cur_t = QTextCursor(ed.document())
    cur_t.setPosition(target_pos)
    pt_target = ed.cursorRect(cur_t).center()
    QTest.mouseClick(ed.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, pt_target)
    qapp.processEvents()
    assert coord.is_tab_reader_active(ed.scratchpad_id) is False
    assert not fake.spoken_calls

    # Start reading, change speed to 1.25x, pause, then Ctrl+Click Target6
    assert coord.read_whole_ticket(ed.scratchpad_id, ed) is True
    ed._tts_pill.btn_speed.click()
    ed._tts_pill.btn_play_pause.click()
    qapp.processEvents()
    assert coord.is_tab_paused(ed.scratchpad_id) is True

    QTest.mouseClick(ed.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, pt_target)
    qapp.processEvents()
    assert coord.get_tab_state(ed.scratchpad_id).status == "playing"
    assert coord.get_tab_state(ed.scratchpad_id).speed_multiplier == 1.25
    assert fake.spoken_calls[-1].startswith("Target6")
    assert ed._tts_pill.btn_play_pause.text() == "⏸"
    assert ed.document().isModified() is False

    # Ctrl+Click on checklist anchor must NOT hijack playback to "CheckItem" / anchor text
    prev_call_count = len(fake.spoken_calls)
    chk_pos = plain.index("[ ]") + 1
    cur_c = QTextCursor(ed.document())
    cur_c.setPosition(chk_pos)
    pt_chk = ed.cursorRect(cur_c).center()
    QTest.mouseClick(ed.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, pt_chk)
    qapp.processEvents()
    assert len(fake.spoken_calls) == prev_call_count


# ---------------------------------------------------------------------------
# 5. Detached Window 1:1 Parity & Cross-Window Memory Tests
# ---------------------------------------------------------------------------


def test_detached_window_parity_cross_window_pause_and_detach_dock_memory(isolated_workspace, qapp):
    win, coord, fake = isolated_workspace
    ed_main = win.tab_widget.get_current_editor()
    assert ed_main is not None
    ed_main.setPlainText("MainOne MainTwo MainThree MainFour")

    win.create_new_tab()
    qapp.processEvents()
    ids = [win.tab_widget.get_scratchpad_id_at(i) for i in range(win.tab_widget.count())]
    ed_two = win.tab_widget.get_editor_at(1)
    assert ed_two is not None
    ed_two.setPlainText("DetOne DetTwo DetThree DetFour")

    # Start reading Tab 2, advance to "DetThree", then detach (↗) into DetachedTicketWindow
    assert coord.read_whole_ticket(ids[1], ed_two) is True
    det_three_idx = fake.spoken_calls[-1].index("DetThree")
    fake.emit_word(det_three_idx, len("DetThree"))
    qapp.processEvents()

    detached = win.detach_active_ticket(ids[1])
    assert isinstance(detached, DetachedTicketWindow)
    detached.show()
    qapp.processEvents()

    det_ed = detached.get_active_editor()
    assert det_ed is not None and det_ed.scratchpad_id == ids[1]
    assert coord.is_tab_paused(ids[1]) is True
    assert det_ed._tts_pill is not None and det_ed._tts_pill.isVisible()
    assert det_ed._tts_pill.btn_play_pause.text() == "▶"
    assert len(det_ed._tts_extra_selections) == 1

    # Right-click menu inside Detached exposes Read Whole Ticket & Resume
    menu = det_ed.create_custom_context_menu(QPoint(10, 10))
    try:
        assert _find_action(menu, "Resume Reading Ticket") is not None
        assert _find_action(menu, "Read Whole Ticket") is not None
    finally:
        menu.deleteLater()

    # Start reading in Main, then resume in Detached -> Main auto-pauses cleanly
    main_cur_ed = win.tab_widget.get_current_editor()
    assert main_cur_ed is not None and main_cur_ed.scratchpad_id == ids[0]
    assert coord.read_whole_ticket(ids[0], main_cur_ed) is True
    main_two_idx = fake.spoken_calls[-1].index("MainTwo")
    fake.emit_word(main_two_idx, len("MainTwo"))
    qapp.processEvents()

    det_ed._tts_pill.btn_play_pause.click()
    qapp.processEvents()
    assert fake.spoken_calls[-1].startswith("DetThree")
    assert coord.is_tab_paused(ids[0]) is True
    assert coord.get_tab_state(ids[0]).current_doc_pos == main_two_idx

    # Ctrl+Click word-jump works identically inside DetachedTicketWindow
    det_four_pos = det_ed.toPlainText().index("DetFour") + 2
    c_jump = QTextCursor(det_ed.document())
    c_jump.setPosition(det_four_pos)
    pt_jump = det_ed.cursorRect(c_jump).center()
    QTest.mouseClick(det_ed.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, pt_jump)
    qapp.processEvents()
    assert fake.spoken_calls[-1].startswith("DetFour")

    # Dock back (↩) preserves paused highlight & ▶ Resume pill in Main
    assert win.dock_ticket_back(ids[1]) is True
    qapp.processEvents()
    assert coord.is_tab_paused(ids[1]) is True
    docked_ed = win.tab_widget.get_current_editor()
    assert docked_ed is not None and docked_ed.scratchpad_id == ids[1]
    assert docked_ed._tts_pill.isVisible()
    assert docked_ed._tts_pill.btn_play_pause.text() == "▶"


# ---------------------------------------------------------------------------
# 6. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_zero_sqlite_pyside_or_raw_sql():
    repo_root = Path(__file__).resolve().parents[1]
    state_path = repo_root / "src" / "core" / "tts_reader_state.py"
    targets = [
        state_path,
        repo_root / "src" / "ui" / "components" / "tts_reader_controller.py",
        repo_root / "src" / "ui" / "components" / "floating_tts_pill.py",
        repo_root / "src" / "ui" / "components" / "editor.py",
    ]
    raw_sql_pattern = re.compile(
        r"\b(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|PRAGMA\s+\w+)\b",
        re.IGNORECASE,
    )
    for path in targets:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
                    if path == state_path:
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("sqlite3"), f"sqlite3 import in {path}"
                if path == state_path:
                    assert not mod.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_pattern.search(node.value), f"Raw SQL in {path}: {node.value!r}"
