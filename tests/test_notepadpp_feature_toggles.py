"""Tests for individual Notepad++ feature toggles, Document Map, presets, and Main/Detached 1:1 parity."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog

from src.core.autocomplete_engine import AutocompleteConfig
from src.core.editor_power_ops import EditorPowerOpsConfig
from src.core.notepadpp_features_config import (
    NOTEPADPP_FEATURE_PRESETS,
    NOTEPADPP_FEATURE_SETTING_KEYS,
    NOTEPADPP_SETTING_KEYS,
    NotepadPPFeaturesConfig,
    all_enabled_notepadpp_config,
    detect_active_notepadpp_preset,
    minimal_notepadpp_config,
    notepadpp_features_config_to_settings,
    sanitize_notepadpp_features_config,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.ui.components.editor import TechPadEditor
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


def _key_event(key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier, text: str = "") -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, int(key), modifiers, text)


def _make_settings_service(tmp_path: Path) -> tuple[DatabaseManager, SettingsService]:
    db = DatabaseManager(tmp_path / "toggles_test.db")
    init_database(db)
    svc = SettingsService(SessionRepository(db))
    return db, svc


# ---------------------------------------------------------------------------
# 1. Pure-Python Config, Presets & SettingsService Persistence
# ---------------------------------------------------------------------------
def test_sanitize_defaults_and_coercion():
    cfg = sanitize_notepadpp_features_config({})
    assert cfg.show_line_numbers is True
    assert cfg.show_document_map is False
    assert cfg.autocomplete_enabled is True
    assert cfg.smart_highlight_enabled is True
    assert cfg.line_operations_enabled is True
    assert cfg.auto_wrap_pairs_enabled is True
    assert cfg.regex_find_and_extract_enabled is True
    assert cfg.split_diff_enabled is True
    assert cfg.line_bookmarks_enabled is True
    assert cfg.column_editor_enabled is True

    coerced = sanitize_notepadpp_features_config(
        {
            "editor_show_line_numbers": "false",
            "editor_show_document_map": "1",
            "autocomplete_enabled": "invalid_garbage",
            "editor_smart_highlight_enabled": "OFF",
            "editor_line_operations_enabled": 0,
            "editor_auto_wrap_pairs_enabled": "yes",
            "editor_regex_find_and_extract_enabled": "0",
            "editor_split_diff_enabled": "no",
            "editor_line_bookmarks_enabled": "TRUE",
            "editor_column_editor_enabled": 99,  # invalid int -> default True
        }
    )
    assert coerced.show_line_numbers is False
    assert coerced.show_document_map is True
    assert coerced.autocomplete_enabled is True
    assert coerced.smart_highlight_enabled is False
    assert coerced.line_operations_enabled is False
    assert coerced.auto_wrap_pairs_enabled is True
    assert coerced.regex_find_and_extract_enabled is False
    assert coerced.split_diff_enabled is False
    assert coerced.line_bookmarks_enabled is True
    assert coerced.column_editor_enabled is True

    assert sanitize_notepadpp_features_config(None) == NotepadPPFeaturesConfig()


def test_presets_and_active_preset_detector():
    full = all_enabled_notepadpp_config()
    minimal = minimal_notepadpp_config()
    assert NOTEPADPP_FEATURE_PRESETS["full"] == full
    assert NOTEPADPP_FEATURE_PRESETS["minimalist"] == minimal

    log_triage = NOTEPADPP_FEATURE_PRESETS["log_triage"]
    assert log_triage.show_line_numbers is True
    assert log_triage.show_document_map is True
    assert log_triage.autocomplete_enabled is False
    assert log_triage.smart_highlight_enabled is True
    assert log_triage.line_operations_enabled is True
    assert log_triage.auto_wrap_pairs_enabled is False
    assert log_triage.regex_find_and_extract_enabled is True
    assert log_triage.split_diff_enabled is True
    assert log_triage.line_bookmarks_enabled is True
    assert log_triage.column_editor_enabled is True

    assert detect_active_notepadpp_preset(full) == "full"
    assert detect_active_notepadpp_preset(log_triage) == "log_triage"
    assert detect_active_notepadpp_preset(minimal) == "minimalist"

    diverged = NotepadPPFeaturesConfig(**{**log_triage.__dict__, "show_document_map": False})
    assert detect_active_notepadpp_preset(diverged) == "custom"


def test_settings_service_round_trip_and_key_unification(tmp_path: Path):
    db, svc = _make_settings_service(tmp_path)
    try:
        # Preserve custom dictionary text when toggling autocomplete_enabled
        svc.save_autocomplete_config(
            AutocompleteConfig(enabled=True, custom_dictionary_raw="gpuf => gpupdate /force")
        )
        triage = NOTEPADPP_FEATURE_PRESETS["log_triage"]
        saved = svc.save_notepadpp_features_config(triage)
        assert saved == triage
        assert svc.get_notepadpp_features_config() == triage

        # Unified autocomplete_enabled key and preserved dictionary
        ac = svc.get_autocomplete_config()
        assert ac.enabled is False
        assert "gpuf => gpupdate /force" in ac.custom_dictionary_raw

        # Unified Pass 1 keys
        po = svc.get_editor_power_ops_config()
        assert po == EditorPowerOpsConfig(
            show_line_numbers=True,
            smart_highlight_enabled=True,
            auto_wrap_pairs_enabled=False,
        )

        # Updating Pass 1 reflects in unified config
        svc.save_editor_power_ops_config(
            EditorPowerOpsConfig(
                show_line_numbers=False,
                smart_highlight_enabled=False,
                auto_wrap_pairs_enabled=True,
            )
        )
        reloaded = svc.get_notepadpp_features_config()
        assert reloaded.show_line_numbers is False
        assert reloaded.smart_highlight_enabled is False
        assert reloaded.auto_wrap_pairs_enabled is True
        assert reloaded.show_document_map is True

        # Canonical serialization includes all 10 keys
        serialized = notepadpp_features_config_to_settings(triage)
        assert set(serialized.keys()) == set(NOTEPADPP_FEATURE_SETTING_KEYS)
        assert len(NOTEPADPP_SETTING_KEYS) == 10
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 2. Per-Feature Live Toggle Tests (Native Qt, All 10 OFF & Back ON)
# ---------------------------------------------------------------------------
def _context_menu_labels(editor: TechPadEditor) -> list[str]:
    menu = editor.create_custom_context_menu(QPoint(10, 10))
    try:
        labels: list[str] = []
        for act in menu.actions():
            if act.text():
                labels.append(act.text())
        return labels
    finally:
        menu.deleteLater()


def test_editor_per_feature_live_toggles_zero_mutation(qapp):
    editor = TechPadEditor(1, None)
    editor.resize(700, 420)
    sample_lines = [f"Line {i:03d} server alpha-host.contoso.com 10.0.0.{i % 250}" for i in range(1, 121)]
    editor.load_content("".join(f"<p>{line}</p>" for line in sample_lines))
    editor.document().setModified(False)
    editor.show()
    qapp.processEvents()

    baseline_html = editor.toHtml()
    assert editor.document().isModified() is False

    # 1. Line Numbers OFF -> ON
    editor.apply_notepadpp_features_config(
        NotepadPPFeaturesConfig(show_line_numbers=False, line_bookmarks_enabled=False)
    )
    qapp.processEvents()
    assert not editor._line_number_gutter.isVisible()
    assert editor.viewportMargins().left() == 0
    editor.apply_notepadpp_features_config(all_enabled_notepadpp_config())
    qapp.processEvents()
    assert editor._line_number_gutter.isVisible()
    assert editor.viewportMargins().left() > 0

    # 2. Document Map OFF -> ON + click-to-scroll without dirtying
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(show_document_map=False))
    qapp.processEvents()
    assert not editor._document_map.isVisible()
    assert editor.viewportMargins().right() == 0
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(show_document_map=True))
    qapp.processEvents()
    assert editor._document_map.isVisible()
    assert editor.viewportMargins().right() == editor._document_map.MAP_WIDTH
    vbar = editor.verticalScrollBar()
    assert vbar.maximum() > 0
    click_y = float(editor._document_map.height() * 0.85)
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(10.0, click_y),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(10.0, click_y),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    editor._document_map.mousePressEvent(press)
    editor._document_map.mouseReleaseEvent(release)
    qapp.processEvents()
    assert vbar.value() > 0

    # 3. Auto-Completion OFF ignores Ctrl+Space & stops timer; ON restores
    editor.apply_autocomplete_config(
        AutocompleteConfig(enabled=True, custom_dictionary_raw="srv => SRV-DC01")
    )
    editor._word_index_timer.start(80)
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(autocomplete_enabled=False))
    assert not editor._word_index_timer.isActive()
    assert not editor.is_autocomplete_visible()
    with patch.object(editor, "trigger_autocomplete") as mock_trig:
        editor.keyPressEvent(_key_event(Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier))
        mock_trig.assert_not_called()
    assert "srv => SRV-DC01" in editor.get_autocomplete_config().custom_dictionary_raw
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(autocomplete_enabled=True))
    with patch.object(editor, "trigger_autocomplete") as mock_trig:
        editor.keyPressEvent(_key_event(Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier))
        mock_trig.assert_called_once_with(manual=True)

    # 4. Smart Occurrence Highlighting OFF clears ExtraSelections; ON restores
    cur = editor.textCursor()
    cur.setPosition(9)
    cur.setPosition(15, cur.MoveMode.KeepAnchor)  # "server"
    editor.setTextCursor(cur)
    editor._update_smart_highlights()
    assert len(editor._smart_highlight_selections) > 0
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(smart_highlight_enabled=False))
    assert len(editor._smart_highlight_selections) == 0
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(smart_highlight_enabled=True))
    assert len(editor._smart_highlight_selections) > 0

    # 5. Regex Find & Extract OFF hides buttons and forces literal mode
    fb = editor.find_replace_bar
    fb.show_bar(initial_query=r"\d{3}")
    fb.btn_regex.setChecked(True)
    fb.btn_whole_word.setChecked(True)
    qapp.processEvents()
    assert fb.get_find_options().use_regex is True
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(regex_find_and_extract_enabled=False))
    qapp.processEvents()
    assert not fb.btn_regex.isVisible()
    assert not fb.btn_whole_word.isVisible()
    assert not fb.btn_extract.isVisible()
    assert fb.get_find_options().use_regex is False
    assert fb.get_find_options().whole_word is False
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(regex_find_and_extract_enabled=True))
    qapp.processEvents()
    assert fb.btn_regex.isVisible()
    assert fb.btn_whole_word.isVisible()
    assert fb.btn_extract.isVisible()
    fb.hide_bar()

    # 6. Line Bookmarks OFF hides menu/tint/gutter strip WITHOUT deleting QTextBlockUserData
    assert editor.toggle_bookmark(2) is True
    assert editor.get_bookmarked_lines() == [2]
    assert len(editor._bookmark_extra_selections) == 1
    assert any("Bookmarks" in lbl for lbl in _context_menu_labels(editor))
    editor.apply_notepadpp_features_config(
        NotepadPPFeaturesConfig(show_line_numbers=False, line_bookmarks_enabled=False)
    )
    qapp.processEvents()
    assert editor.get_bookmarked_lines() == [2]  # preserved in memory!
    assert len(editor._bookmark_extra_selections) == 0
    assert not editor._line_number_gutter.isVisible()
    assert editor.viewportMargins().left() == 0
    assert not any("Bookmarks" in lbl for lbl in _context_menu_labels(editor))
    assert editor.toggle_bookmark(5) is False
    assert editor.jump_to_next_bookmark() is False
    editor.apply_notepadpp_features_config(
        NotepadPPFeaturesConfig(show_line_numbers=False, line_bookmarks_enabled=True)
    )
    qapp.processEvents()
    assert editor.get_bookmarked_lines() == [2]
    assert len(editor._bookmark_extra_selections) == 1
    assert editor._line_number_gutter.isVisible()  # slim bookmark strip returns!
    assert any("Bookmarks" in lbl for lbl in _context_menu_labels(editor))

    # 7. Line Operations OFF hides menu & ignores Ctrl+D; ON restores
    editor.apply_notepadpp_features_config(
        NotepadPPFeaturesConfig(line_operations_enabled=False, column_editor_enabled=False)
    )
    labels_off = _context_menu_labels(editor)
    assert not any("Line Operations" in lbl for lbl in labels_off)
    assert not any("Column Editor" in lbl for lbl in labels_off)
    with patch.object(editor, "duplicate_current_line_or_selection") as mock_dup:
        editor.keyPressEvent(_key_event(Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier))
        mock_dup.assert_not_called()
    with patch.object(editor, "open_column_editor_dialog") as mock_col:
        editor.keyPressEvent(_key_event(Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier))
        mock_col.assert_not_called()
    assert editor.open_column_editor_dialog() is False

    # Independent Column Editor ON while Line Operations OFF shows standalone action
    editor.apply_notepadpp_features_config(
        NotepadPPFeaturesConfig(line_operations_enabled=False, column_editor_enabled=True)
    )
    labels_col_only = _context_menu_labels(editor)
    assert not any("Line Operations" in lbl for lbl in labels_col_only)
    assert any("Column Editor" in lbl for lbl in labels_col_only)

    # Restore full and assert zero document mutation across ALL toggle transitions
    editor.apply_notepadpp_features_config(all_enabled_notepadpp_config())
    assert editor.document().isModified() is False
    assert editor.toHtml() == baseline_html

    # 8. Auto-Wrap Quotes & Brackets OFF replaces instead of wrapping
    cur = editor.textCursor()
    cur.setPosition(0)
    cur.setPosition(4, cur.MoveMode.KeepAnchor)  # "Line"
    editor.setTextCursor(cur)
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(auto_wrap_pairs_enabled=False))
    editor.keyPressEvent(_key_event(Qt.Key.Key_QuoteDbl, Qt.KeyboardModifier.ShiftModifier, '"'))
    assert editor.toPlainText().startswith('" ')
    editor.undo()
    cur = editor.textCursor()
    cur.setPosition(0)
    cur.setPosition(4, cur.MoveMode.KeepAnchor)
    editor.setTextCursor(cur)
    editor.apply_notepadpp_features_config(NotepadPPFeaturesConfig(auto_wrap_pairs_enabled=True))
    editor.keyPressEvent(_key_event(Qt.Key.Key_QuoteDbl, Qt.KeyboardModifier.ShiftModifier, '"'))
    assert editor.toPlainText().startswith('"Line"')
    editor.close()
    editor.deleteLater()


# ---------------------------------------------------------------------------
# 3. SettingsDialog Preset Pills & Main/Detached Window 1:1 Parity
# ---------------------------------------------------------------------------
def test_settings_dialog_presets_and_main_detached_parity(qapp, tmp_path: Path):
    db_file = tmp_path / "parity_toggles.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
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
    win.resize(1200, 760)
    win.show()
    qapp.processEvents()

    try:
        ed1 = win._get_active_editor()
        assert ed1 is not None
        ed1.load_content("<p>alpha line</p><p>beta line</p><p>gamma line</p>")
        ed1.document().setModified(False)
        assert ed1.toggle_bookmark(1) is True

        # Create a second ticket and open Split View + Detached window
        win.create_new_tab()
        ed2 = win._get_active_editor()
        assert ed2 is not None
        ed2.load_content("<p>alpha line</p><p>BETA changed</p><p>gamma line</p>")
        ed2.document().setModified(False)
        win.open_split_view()
        qapp.processEvents()

        # Activate Split-View Diff on Main
        assert win.toggle_split_diff() is True
        assert win.split_diff_controller.is_active is True

        # Detach ticket 2 into DetachedTicketWindow and verify Split Diff parity
        win.detach_active_ticket()
        det = win._detached_window
        assert det is not None
        det.show()
        qapp.processEvents()
        det_ed = det.get_active_editor()
        assert det_ed is not None

        # Open SettingsDialog: click Log Triage -> verify checkboxes + pill -> tweak -> Custom -> Cancel
        dlg = SettingsDialog(win.settings_service.get_all_settings(), parent=win)
        dlg.btn_preset_npp_log_triage.click()
        qapp.processEvents()
        assert dlg.get_notepadpp_features_config() == NOTEPADPP_FEATURE_PRESETS["log_triage"]
        assert dlg.btn_preset_npp_log_triage.isChecked() is True
        assert dlg.chk_autocomplete_enabled.isChecked() is False
        assert not dlg.txt_custom_dictionary.isEnabled()

        dlg.chk_show_document_map.setChecked(False)
        qapp.processEvents()
        assert detect_active_notepadpp_preset(dlg.get_notepadpp_features_config()) == "custom"
        assert not dlg.btn_preset_npp_log_triage.isChecked()
        assert not dlg.btn_preset_npp_full.isChecked()
        assert not dlg.btn_preset_npp_minimalist.isChecked()

        before_cancel = win.settings_service.get_notepadpp_features_config()
        dlg.reject()
        assert win.settings_service.get_notepadpp_features_config() == before_cancel
        dlg.deleteLater()

        # Save Minimalist preset via open_settings -> verify live Main + Detached parity
        def _apply_minimalist(self_dlg: SettingsDialog):
            self_dlg.btn_preset_npp_minimalist.click()
            self_dlg._on_save_clicked()
            return QDialog.DialogCode.Accepted

        with patch.object(SettingsDialog, "exec", _apply_minimalist):
            win._open_settings_dialog()
        qapp.processEvents()

        assert win.settings_service.get_notepadpp_features_config() == minimal_notepadpp_config()
        assert win.split_diff_controller.is_active is False
        assert not win.btn_compare_split.isVisible()
        assert not det.btn_compare_split.isVisible()
        assert win.toggle_split_diff() is False
        assert det.toggle_split_diff() is False
        assert not ed1._line_number_gutter.isVisible()
        assert not ed1._document_map.isVisible()
        assert not det_ed._line_number_gutter.isVisible()
        assert not det_ed._document_map.isVisible()
        assert ed1.document().isModified() is False
        assert det_ed.document().isModified() is False

        # Command Palette hides Column Editor & Bookmarks when disabled
        palette_labels_min = [e.label for e in win._build_command_palette_entries()]
        assert not any("Column Editor" in lbl for lbl in palette_labels_min)
        assert not any("Bookmark" in lbl for lbl in palette_labels_min)

        # Save Full Notepad++ preset -> verify live restore in BOTH Main and Detached
        def _apply_full(self_dlg: SettingsDialog):
            self_dlg.btn_preset_npp_full.click()
            self_dlg._on_save_clicked()
            return QDialog.DialogCode.Accepted

        with patch.object(SettingsDialog, "exec", _apply_full):
            win._open_settings_dialog()
        qapp.processEvents()

        assert win.settings_service.get_notepadpp_features_config() == all_enabled_notepadpp_config()
        assert win.btn_compare_split.isVisible()
        assert det.btn_compare_split.isVisible()
        assert ed1._line_number_gutter.isVisible()
        assert ed1._document_map.isVisible()
        assert det_ed._line_number_gutter.isVisible()
        assert det_ed._document_map.isVisible()
        assert ed1.get_bookmarked_lines() == [1]

        palette_labels_full = [e.label for e in win._build_command_palette_entries()]
        assert any("Column Editor" in lbl for lbl in palette_labels_full)
        assert any("Bookmark" in lbl for lbl in palette_labels_full)
    finally:
        # Restore and cleanly shut down
        det = getattr(win, "_detached_window", None)
        if det is not None:
            det.close()
        win.quit_application()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 3b. Portrait-Screen Document Map Accuracy & Detached Parity
# ---------------------------------------------------------------------------
def test_document_map_portrait_accuracy_wrapping_images_and_detached_parity(qapp, tmp_path: Path):
    from PySide6.QtGui import QColor, QImage

    def _build_portrait_html() -> str:
        parts = [
            f"<p>Paragraph {i}: "
            + ("Long troubleshooting detail wrapping across multiple lines on a vertical portrait monitor. " * 3)
            + "</p>"
            for i in range(18)
        ]
        parts.insert(5, '<p><img src="image://local/shot1.jpg" width="500" height="360"></p>')
        parts.insert(
            10,
            '<table width="100%" border="1"><tr><td>Col A</td><td>Col B</td></tr>'
            "<tr><td>Val 1</td><td>Val 2</td></tr></table>",
        )
        return "".join(parts)

    def _attach_test_image(editor: TechPadEditor) -> None:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice

        img = QImage(500, 360, QImage.Format.Format_ARGB32)
        img.fill(QColor("#38bdf8"))
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "JPEG", 85)
        buf.close()
        editor.in_memory_images["shot1.jpg"] = bytes(ba.data())
        editor.document().addResource(editor.document().ResourceType.ImageResource, "image://local/shot1.jpg", img)

    def _has_lower_half_content(dmap) -> bool:
        img = dmap.grab().toImage()
        assert not img.isNull()
        w, h = img.width(), img.height()
        # Sample background color from lower-right corner near bottom margin (avoiding cyan slider border)
        bg = img.pixelColor(max(0, w - 3), max(0, h - 3))
        y_start = int(h * 0.60)
        y_end = int(h * 0.96)
        hits = 0
        for y in range(y_start, y_end, 2):
            for x in range(8, max(9, w - 12), 4):
                c = img.pixelColor(x, y)
                if abs(c.red() - bg.red()) + abs(c.green() - bg.green()) + abs(c.blue() - bg.blue()) > 20:
                    hits += 1
                    if hits >= 6:
                        return True
        return False

    # 1. Standalone editor at portrait dimensions (660 x 1400)
    ed = TechPadEditor(1, None)
    try:
        ed.resize(660, 1400)
        ed.show()
        ed.apply_notepadpp_features_config(NotepadPPFeaturesConfig(show_document_map=True))
        _attach_test_image(ed)
        ed.load_content(_build_portrait_html())
        qapp.processEvents()

        dmap = ed._document_map
        assert dmap.isVisible()
        map_h = float(dmap.height())
        doc = ed.document()
        doc_layout = doc.documentLayout()
        doc_h = float(doc_layout.documentSize().height())
        assert doc_h > ed.viewport().height()

        metrics = dmap.compute_metrics()
        assert metrics.total_height == pytest.approx(doc_h, abs=4.0)
        assert metrics.scale == pytest.approx(map_h / metrics.total_height, rel=1e-3)

        last_blk = doc.findBlockByNumber(doc.blockCount() - 1)
        last_rect = doc_layout.blockBoundingRect(last_blk)
        mapped_bottom = dmap.map_doc_y(last_rect.bottom())
        assert mapped_bottom >= map_h * 0.95

        # Lower half of minimap actually renders document lines (not empty blank void)
        assert _has_lower_half_content(dmap) is True

        # Clicking inside the viewport slider box preserves scroll position (no jump)
        vbar = ed.verticalScrollBar()
        vbar.setValue(0)
        qapp.processEvents()
        slider = dmap._slider_rect(dmap.height())
        inside_y = float(slider.top() + slider.height() * 0.5)
        press_in = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(16.0, inside_y),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        rel_in = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            QPointF(16.0, inside_y),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        dmap.mousePressEvent(press_in)
        dmap.mouseReleaseEvent(rel_in)
        assert vbar.value() == 0

        # Clicking near bottom scrolls down cleanly
        click_y = float(dmap.height() * 0.95)
        press_out = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(16.0, click_y),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        rel_out = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            QPointF(16.0, click_y),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        dmap.mousePressEvent(press_out)
        dmap.mouseReleaseEvent(rel_out)
        assert vbar.value() > 0

        # Disabling clears cached offscreen pixmap cleanly
        dmap.set_enabled(False)
        assert dmap._content_cache is None
    finally:
        ed.close()
        ed.deleteLater()

    # 2. DetachedTicketWindow portrait parity (660 x 1300)
    db_file = tmp_path / "dmap_portrait_parity.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    settings_service = SettingsService(session_repo)
    settings_service.save_notepadpp_features_config(NotepadPPFeaturesConfig(show_document_map=True))

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    try:
        win.create_new_tab()
        det = win.detach_active_ticket()
        assert det is not None
        det.resize(660, 1300)
        det.show()
        qapp.processEvents()
        det_ed = det.tab_widget.get_current_editor()
        assert det_ed is not None
        _attach_test_image(det_ed)
        det_ed.load_content(_build_portrait_html())
        qapp.processEvents()

        det_map = det_ed._document_map
        assert det_map.isVisible()
        det_doc = det_ed.document()
        det_last = det_doc.documentLayout().blockBoundingRect(det_doc.findBlockByNumber(det_doc.blockCount() - 1))
        assert det_map.map_doc_y(det_last.bottom()) >= det_map.height() * 0.95
        assert _has_lower_half_content(det_map) is True
    finally:
        det = getattr(win, "_detached_window", None)
        if det is not None:
            det.close()
        win.quit_application()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------
def test_layer_integrity_zero_sqlite_sql_blur_and_pyside_in_core():
    root = Path(__file__).resolve().parent.parent
    checked_files = [
        root / "src/core/notepadpp_features_config.py",
        root / "src/ui/components/document_map.py",
        root / "src/ui/components/line_number_gutter.py",
        root / "src/ui/components/find_replace_bar.py",
        root / "src/ui/components/editor.py",
        root / "src/ui/dialogs/settings_dialog.py",
        root / "src/ui/main_window.py",
        root / "src/ui/detached_window.py",
    ]
    sql_markers = ("INSERT INTO ", "DELETE FROM ", "CREATE TABLE ")

    for path in checked_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"sqlite3 import in {path}"
                    assert "QGraphicsBlurEffect" not in alias.name, f"QGraphicsBlurEffect forbidden in {path}"
                    if path.parent.name == "core":
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in core file {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod != "sqlite3", f"sqlite3 import in {path}"
                for alias in node.names:
                    assert "QGraphicsBlurEffect" not in alias.name, f"QGraphicsBlurEffect forbidden in {path}"
                if path.parent.name == "core":
                    assert not mod.startswith("PySide6"), f"PySide6 import in core file {path}"
            elif isinstance(node, ast.Name):
                assert node.id != "QGraphicsBlurEffect", f"QGraphicsBlurEffect forbidden in {path}"
            elif isinstance(node, ast.Attribute):
                assert node.attr != "QGraphicsBlurEffect", f"QGraphicsBlurEffect forbidden in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                upper = node.value.upper()
                if "SELECT " in upper and " FROM " in upper:
                    raise AssertionError(f"Raw SQL string detected in {path}: {node.value[:80]!r}")
                for marker in sql_markers:
                    assert marker not in upper, f"Raw SQL string detected in {path}: {node.value[:80]!r}"
