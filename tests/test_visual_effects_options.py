"""Tests for Pass A granular VisualEffectsConfig, Preferences control center, and Main+Detached parity."""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from src.core.iridescent_fx import (
    FX_AURORA_GLOW_KEY,
    FX_CARET_KEY,
    FX_IMAGE_EDITOR_NEON_KEY,
    FX_INTENSITY_KEY,
    FX_KAOMOJI_COLOR_MODE_KEY,
    FX_SCROLLBARS_KEY,
    FX_SPARKS_KEY,
    FX_SPEED_KEY,
    LEGACY_IRIDESCENT_FX_KEY,
    LEGACY_KAOMOJI_COLOR_MODE_KEY,
    THEME_MODE_KEY,
    VisualEffectsConfig,
    get_fx_multipliers,
    preset_calm_screenshare,
    preset_full_prism,
    preset_minimal_classic,
    sanitize_visual_effects_config,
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
from src.ui.components.neon_scrollbar import (
    _is_offscreen_qt,
    get_global_visual_effects_config,
    set_global_visual_effects_config,
)
from src.ui.dialogs.resize_image_dialog import ResizeImageDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


def _build_main_window(tmp_path: Path):
    db_file = tmp_path / "visual_fx_options_test.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    settings_service = session_service.settings_service

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        settings_service=settings_service,
    )
    return manager, win, scratch_service, session_service, settings_service


# ---------------------------------------------------------------------------
# 1. Pure-Python Config, Presets, Sanitization & Multipliers
# ---------------------------------------------------------------------------


def test_visual_effects_config_defaults_and_presets():
    default_cfg = VisualEffectsConfig()
    assert default_cfg.theme_mode == "dark"
    assert default_cfg.iridescent_caret_enabled is True
    assert default_cfg.typing_sparks_enabled is True
    assert default_cfg.iridescent_scrollbars_enabled is True
    assert default_cfg.aurora_glow_enabled is True
    assert default_cfg.image_editor_neon_enabled is True
    assert default_cfg.kaomoji_color_mode == "semantic"
    assert default_cfg.intensity == "normal"
    assert default_cfg.speed == "normal"

    # Frozen dataclass immutability
    with pytest.raises(Exception):
        default_cfg.intensity = "vivid"  # type: ignore[misc]

    for mode in ("dark", "light"):
        prism = preset_full_prism(mode)
        assert prism.theme_mode == mode
        assert prism.iridescent_caret_enabled is True
        assert prism.typing_sparks_enabled is True
        assert prism.iridescent_scrollbars_enabled is True
        assert prism.aurora_glow_enabled is True
        assert prism.image_editor_neon_enabled is True
        assert prism.intensity == "normal"
        assert prism.speed == "normal"

        calm = preset_calm_screenshare(mode)
        assert calm.theme_mode == mode
        assert calm.iridescent_caret_enabled is True
        assert calm.typing_sparks_enabled is False
        assert calm.iridescent_scrollbars_enabled is True
        assert calm.aurora_glow_enabled is False
        assert calm.image_editor_neon_enabled is False
        assert calm.intensity == "subtle"
        assert calm.speed == "slow"

        classic = preset_minimal_classic(mode)
        assert classic.theme_mode == mode
        assert classic.iridescent_caret_enabled is False
        assert classic.typing_sparks_enabled is False
        assert classic.iridescent_scrollbars_enabled is False
        assert classic.aurora_glow_enabled is False
        assert classic.image_editor_neon_enabled is False


def test_sanitize_visual_effects_config_and_legacy_mapping():
    # Invalid containers return safe defaults
    assert sanitize_visual_effects_config(None) == VisualEffectsConfig()
    assert sanitize_visual_effects_config(["bad"]) == VisualEffectsConfig()

    # Legacy iridescent_fx_enabled=False turns off caret, sparks, and scrollbars safely
    legacy_off = sanitize_visual_effects_config({LEGACY_IRIDESCENT_FX_KEY: "false"})
    assert legacy_off.iridescent_caret_enabled is False
    assert legacy_off.typing_sparks_enabled is False
    assert legacy_off.iridescent_scrollbars_enabled is False
    assert legacy_off.aurora_glow_enabled is True
    assert legacy_off.image_editor_neon_enabled is True

    # Invalid strings & types clamp to defaults
    clamped = sanitize_visual_effects_config(
        {
            THEME_MODE_KEY: "neon-pink",
            FX_CARET_KEY: "maybe",
            FX_SPARKS_KEY: 123,
            FX_SCROLLBARS_KEY: "false",
            FX_AURORA_GLOW_KEY: "0",
            FX_IMAGE_EDITOR_NEON_KEY: "no",
            FX_KAOMOJI_COLOR_MODE_KEY: "invalid_mode",
            FX_INTENSITY_KEY: "EXTREME",
            FX_SPEED_KEY: "ludicrous",
        }
    )
    assert clamped.theme_mode == "dark"
    assert clamped.iridescent_caret_enabled is True
    assert clamped.typing_sparks_enabled is True
    assert clamped.iridescent_scrollbars_enabled is False
    assert clamped.aurora_glow_enabled is False
    assert clamped.image_editor_neon_enabled is False
    assert clamped.kaomoji_color_mode == "semantic"
    assert clamped.intensity == "normal"
    assert clamped.speed == "normal"

    # Caret OFF forces sparks OFF even when sparks explicitly requested True
    caret_off = sanitize_visual_effects_config(
        {
            FX_CARET_KEY: "false",
            FX_SPARKS_KEY: "true",
        }
    )
    assert caret_off.iridescent_caret_enabled is False
    assert caret_off.typing_sparks_enabled is False


def test_get_fx_multipliers_scaling_values():
    m_subtle_slow = get_fx_multipliers(VisualEffectsConfig(intensity="subtle", speed="slow"))
    assert m_subtle_slow == pytest.approx(
        {
            "alpha_scale": 0.6,
            "halo_scale": 0.6,
            "spark_count_scale": 0.6,
            "phase_speed_scale": 0.55,
        }
    )

    m_normal = get_fx_multipliers(VisualEffectsConfig(intensity="normal", speed="normal"))
    assert m_normal == pytest.approx(
        {
            "alpha_scale": 1.0,
            "halo_scale": 1.0,
            "spark_count_scale": 1.0,
            "phase_speed_scale": 1.0,
        }
    )

    m_vivid_fast = get_fx_multipliers(VisualEffectsConfig(intensity="vivid", speed="fast"))
    assert m_vivid_fast == pytest.approx(
        {
            "alpha_scale": 1.35,
            "halo_scale": 1.35,
            "spark_count_scale": 1.35,
            "phase_speed_scale": 1.65,
        }
    )


# ---------------------------------------------------------------------------
# 2. SettingsService Round-Trip Persistence
# ---------------------------------------------------------------------------


def test_settings_service_visual_effects_round_trip(tmp_path: Path):
    manager = DatabaseManager(tmp_path / "fx_settings.db")
    init_database(manager)
    try:
        repo = SessionRepository(manager)
        svc = SettingsService(repo)

        custom = VisualEffectsConfig(
            theme_mode="light",
            iridescent_caret_enabled=True,
            typing_sparks_enabled=False,
            iridescent_scrollbars_enabled=False,
            aurora_glow_enabled=True,
            image_editor_neon_enabled=False,
            kaomoji_color_mode="gradient",
            intensity="vivid",
            speed="slow",
        )
        saved = svc.save_visual_effects_config(custom)
        assert saved == custom
        assert svc.get_visual_effects_config() == custom

        raw = repo.get_all_settings()
        assert raw[THEME_MODE_KEY] == "light"
        assert raw[FX_CARET_KEY] == "true"
        assert raw[FX_SPARKS_KEY] == "false"
        assert raw[FX_SCROLLBARS_KEY] == "false"
        assert raw[FX_AURORA_GLOW_KEY] == "true"
        assert raw[FX_IMAGE_EDITOR_NEON_KEY] == "false"
        assert raw[FX_KAOMOJI_COLOR_MODE_KEY] == "gradient"
        assert raw[FX_INTENSITY_KEY] == "vivid"
        assert raw[FX_SPEED_KEY] == "slow"
        assert raw[LEGACY_IRIDESCENT_FX_KEY] == "true"
        assert raw[LEGACY_KAOMOJI_COLOR_MODE_KEY] == "gradient"

        # Minimal classic round-trip sets legacy iridescent_fx_enabled=false
        classic = preset_minimal_classic("dark")
        svc.save_visual_effects_config(classic)
        assert svc.get_visual_effects_config() == classic
        assert repo.get_setting(LEGACY_IRIDESCENT_FX_KEY) == "false"
    finally:
        manager.close()


# ---------------------------------------------------------------------------
# 3. Preferences UI, Presets & Live Main + Detached Window Parity
# ---------------------------------------------------------------------------


def test_preferences_presets_sparks_dependency_and_live_main_detached_parity(
    qapp, tmp_path: Path
):
    prev_global = get_global_visual_effects_config()
    set_global_visual_effects_config(preset_full_prism("dark"))
    manager, win, _scratch_svc, _session_svc, settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        win.create_new_tab()
        win.create_new_tab()
        win.create_new_tab()
        qapp.processEvents()

        # Detach two tickets so DetachedTicketWindow has both primary & split panes
        detached = win.detach_active_ticket()
        assert detached is not None
        qapp.processEvents()
        other_main_id = win.tab_widget.get_scratchpad_id_at(0)
        win.move_ticket_to_detached_split(other_main_id)
        detached.show()
        # Open Split View on Main as well so all 4 panes have live editors
        win.open_split_view()
        qapp.processEvents()

        main_ed = win.tab_widget.get_current_editor()
        main_split_ed = win.secondary_tab_widget.get_current_editor()
        det_ed = detached.tab_widget.get_current_editor()
        det_split_ed = detached.secondary_tab_widget.get_current_editor()
        assert all(ed is not None for ed in (main_ed, main_split_ed, det_ed, det_split_ed))

        # Verify Preferences dialog layout, scrollability, presets, and caret->sparks gating
        dlg = SettingsDialog(settings_svc.get_all_settings(), parent=win)
        try:
            assert dlg.findChild(QScrollArea, "preferencesScrollArea") is not None
            assert dlg.height() <= 750

            # Calm preset updates all controls immediately
            dlg.btn_preset_calm.click()
            assert dlg.get_visual_effects_config() == preset_calm_screenshare("dark")

            # Minimal preset unchecks & disables Typing Sparks when Caret is unchecked
            dlg.btn_preset_minimal.click()
            assert dlg.chk_fx_caret.isChecked() is False
            assert dlg.chk_fx_sparks.isChecked() is False
            assert dlg.chk_fx_sparks.isEnabled() is False
            assert dlg.get_visual_effects_config() == preset_minimal_classic("dark")

            # Re-checking Caret re-enables Sparks checkbox
            dlg.chk_fx_caret.setChecked(True)
            assert dlg.chk_fx_sparks.isEnabled() is True

            # Full Prism preset restores all FX
            dlg.btn_preset_full_prism.click()
            assert dlg.get_visual_effects_config() == preset_full_prism("dark")
        finally:
            dlg.close()
            dlg.deleteLater()
            qapp.processEvents()

        # Case A: Caret ON + Sparks OFF live across Main & Detached
        caret_only_cfg = VisualEffectsConfig(
            iridescent_caret_enabled=True,
            typing_sparks_enabled=False,
            iridescent_scrollbars_enabled=True,
            aurora_glow_enabled=True,
            image_editor_neon_enabled=True,
            intensity="normal",
            speed="normal",
        )
        settings_svc.save_visual_effects_config(caret_only_cfg)
        qapp.processEvents()

        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.is_iridescent_caret_enabled() == (not _is_offscreen_qt())
            assert ed.is_typing_sparks_enabled() is False
            if not _is_offscreen_qt():
                assert ed.cursorWidth() == 0
            ed.setFocus()
            ed.clear_typing_sparks()
            QTest.keyClicks(ed, "abc")
            qapp.processEvents()
            assert ed._typing_sparks == []
            assert ed._keystroke_pulses == []

        # Case B: Scrollbars OFF stops scrollbar timers on BOTH windows
        no_sb_cfg = VisualEffectsConfig(
            iridescent_caret_enabled=True,
            typing_sparks_enabled=False,
            iridescent_scrollbars_enabled=False,
            aurora_glow_enabled=True,
            image_editor_neon_enabled=True,
        )
        settings_svc.save_visual_effects_config(no_sb_cfg)
        qapp.processEvents()
        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.verticalScrollBar().is_iridescent_enabled() is False
            assert ed.verticalScrollBar()._anim_timer.isActive() is False
            assert ed.horizontalScrollBar()._anim_timer.isActive() is False

        # Case C: Minimal Classic stops caret, scrollbar, aurora bar, and backdrop timers on BOTH windows
        settings_svc.save_visual_effects_config(preset_minimal_classic("dark"))
        qapp.processEvents()
        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.is_iridescent_caret_enabled() is False
            assert ed.cursorWidth() > 0
            assert ed._caret_anim_timer.isActive() is False
            assert ed.verticalScrollBar().is_iridescent_enabled() is False
            assert ed.verticalScrollBar()._anim_timer.isActive() is False

        for target_win in (win, detached):
            assert target_win._toolbar_aurora_bar.is_aurora_enabled is False
            assert target_win._toolbar_aurora_bar._timer.isActive() is False
            assert target_win._statusbar_aurora_bar.is_aurora_enabled is False
            assert target_win._statusbar_aurora_bar._timer.isActive() is False
            assert target_win.glass_backdrop.is_aurora_enabled is False
            assert target_win.glass_backdrop.is_active is False

        # Case D: Full Prism restores FX cleanly on both Main and Detached
        settings_svc.save_visual_effects_config(preset_full_prism("dark"))
        qapp.processEvents()
        for ed in (main_ed, main_split_ed, det_ed, det_split_ed):
            assert ed.verticalScrollBar().is_iridescent_enabled() is True
            assert ed.is_iridescent_caret_enabled() == (not _is_offscreen_qt())
            assert ed.is_typing_sparks_enabled() == (not _is_offscreen_qt())
            if not _is_offscreen_qt():
                assert ed.cursorWidth() == 0
        for target_win in (win, detached):
            assert target_win._toolbar_aurora_bar.is_aurora_enabled is True
            assert target_win._statusbar_aurora_bar.is_aurora_enabled is True
            assert target_win.glass_backdrop.is_aurora_enabled is True
    finally:
        set_global_visual_effects_config(prev_global)
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 4. Cyber Neon Studio Respects image_editor_neon_enabled=False
# ---------------------------------------------------------------------------


def test_cyber_neon_studio_respects_disabled_neon_fx(qapp):
    prev_global = get_global_visual_effects_config()
    disabled_cfg = VisualEffectsConfig(image_editor_neon_enabled=False)
    set_global_visual_effects_config(disabled_cfg)

    img = QImage(320, 200, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#14213d"))

    dlg = ResizeImageDialog(
        current_width=320,
        current_height=200,
        original_width=320,
        original_height=200,
        image=img,
    )
    try:
        dlg.showNormal()
        dlg.resize(960, 620)
        qapp.processEvents()

        assert dlg._cyber_clock.is_enabled is False
        assert dlg._cyber_clock.is_running is False
        assert dlg._glass_backdrop.is_neon_enabled is False

        # Send hover & click events — zero crashes and zero ripples spawned
        move_ev = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(160.0, 24.0),
            QPointF(160.0, 24.0),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        press_ev = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(160.0, 24.0),
            QPointF(160.0, 24.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(dlg, move_ev)
        QApplication.sendEvent(dlg, press_ev)
        qapp.processEvents()

        assert dlg._glass_backdrop.active_ripples == []
        assert dlg._cyber_clock.is_running is False
        assert not dlg.grab().isNull()

        # Exported image remains uncorrupted
        exported = dlg.get_annotated_image()
        assert exported is not None
        assert exported.pixelColor(10, 10) == QColor("#14213d")
    finally:
        set_global_visual_effects_config(prev_global)
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 5. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_no_sqlite_or_raw_sql_in_fx_and_window_modules():
    root = Path(__file__).resolve().parent.parent
    checked = [
        root / "src" / "core" / "iridescent_fx.py",
        root / "src" / "ui" / "dialogs" / "settings_dialog.py",
        root / "src" / "ui" / "dialogs" / "resize_image_dialog.py",
        root / "src" / "ui" / "dialogs" / "image_editor_cyber_fx.py",
        root / "src" / "ui" / "components" / "editor.py",
        root / "src" / "ui" / "components" / "neon_scrollbar.py",
        root / "src" / "ui" / "components" / "glow_effect.py",
        root / "src" / "ui" / "components" / "glass_backdrop.py",
        root / "src" / "ui" / "components" / "tab_widget.py",
        root / "src" / "ui" / "main_window.py",
        root / "src" / "ui" / "detached_window.py",
    ]
    sql_re = re.compile(
        r"\b(?:SELECT\s+.+?\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE)\b",
        re.IGNORECASE | re.DOTALL,
    )

    for path in checked:
        src_text = path.read_text(encoding="utf-8")
        tree = ast.parse(src_text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
                    if path.name == "iridescent_fx.py":
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("sqlite3"), f"sqlite3 import in {path}"
                if path.name == "iridescent_fx.py":
                    assert not mod.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not sql_re.search(node.value), f"Raw SQL string in {path}: {node.value!r}"
