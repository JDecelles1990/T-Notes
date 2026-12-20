"""Tests for Pass B Prism Glass Light Mode, dual-theme FX palettes, live Main+Detached parity, and layer integrity."""

from __future__ import annotations

import ast
from pathlib import Path
import random
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from src.core.constants import LOG_BADGES
from src.core.iridescent_fx import (
    DARK_IRIDESCENT_STOPS,
    IRIDESCENT_STOPS,
    LIGHT_IRIDESCENT_STOPS,
    VisualEffectsConfig,
    build_iridescent_gradient_stops,
    preset_full_prism,
    sample_iridescent_rgb,
    spawn_typing_sparks,
)
from src.core.kaomoji_colorizer import (
    KAOMOJI_CHAR_COLORS,
    LIGHT_KAOMOJI_CHAR_COLORS,
    colorize_kaomoji_line,
)
from src.core.theme_tokens import (
    DARK_THEME_TOKENS,
    LIGHT_LOG_BADGES,
    LIGHT_THEME_TOKENS,
    contrast_ratio,
    get_theme_tokens,
    get_triage_badges,
    normalize_theme_mode,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.components.neon_scrollbar import (
    IridescentScrollBar,
    _is_offscreen_qt,
    get_global_visual_effects_config,
    set_global_visual_effects_config,
)
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog
from src.ui.dialogs.resize_image_dialog import ResizeImageDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


def _build_main_window(tmp_path: Path):
    db_file = tmp_path / "light_mode_test.db"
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
# 1. Pure-Python Palette, Contrast & Kaomoji Unit Tests
# ---------------------------------------------------------------------------


def test_theme_tokens_and_wcag_contrast():
    assert normalize_theme_mode("light") == "light"
    assert normalize_theme_mode(" LIGHT ") == "light"
    assert normalize_theme_mode("dark") == "dark"
    assert normalize_theme_mode("bogus") == "dark"

    dark = get_theme_tokens("dark")
    light = get_theme_tokens("light")
    assert dark == DARK_THEME_TOKENS
    assert light == LIGHT_THEME_TOKENS

    # Core canvas / text separation meets WCAG AA (>= 4.5)
    assert contrast_ratio(dark.text_primary, dark.window_bg) >= 4.5
    assert contrast_ratio(dark.text_primary, dark.editor_bg_hex) >= 4.5
    assert contrast_ratio(light.text_primary, light.window_bg) >= 4.5
    assert contrast_ratio(light.text_primary, light.editor_bg_hex) >= 4.5
    assert contrast_ratio(light.text_primary, light.card_bg_hex) >= 4.5
    assert contrast_ratio(light.text_secondary, light.editor_bg_hex) >= 4.5

    # Exact Prism Glass Light tokens
    assert light.window_bg == "#EEF2F8"
    assert light.surface_bg == "#E4EAF4"
    assert light.editor_bg == "#FFFFFF"
    assert light.text_primary == "#0F172A"
    assert light.accent_primary == "#7C3AED"
    assert light.accent_secondary == "#0284C7"

    # Dark triage badges remain unchanged; Light badges meet WCAG AA (>= 4.5)
    assert get_triage_badges("dark") is LOG_BADGES
    light_badges = get_triage_badges("light")
    assert light_badges is LIGHT_LOG_BADGES
    assert set(light_badges.keys()) == set(LOG_BADGES.keys())
    for key, spec in light_badges.items():
        ratio = contrast_ratio(spec["text_color"], spec["bg_color"])
        assert ratio >= 4.5, f"Light triage badge {key} contrast {ratio:.2f} < 4.5"


def test_dual_theme_iridescent_palettes_and_kaomoji_colors():
    # Dark stops unchanged
    assert IRIDESCENT_STOPS == DARK_IRIDESCENT_STOPS
    assert DARK_IRIDESCENT_STOPS == (
        "#38F9FF",
        "#A855F7",
        "#F472B6",
        "#FDE047",
        "#34D399",
        "#38F9FF",
    )
    assert LIGHT_IRIDESCENT_STOPS == (
        "#0284C7",
        "#7C3AED",
        "#DB2777",
        "#D97706",
        "#059669",
        "#0284C7",
    )

    assert sample_iridescent_rgb(0.0, theme="dark") != sample_iridescent_rgb(0.0, theme="light")
    assert build_iridescent_gradient_stops(0.15, theme="dark") != build_iridescent_gradient_stops(
        0.15, theme="light"
    )
    pulse_d, sparks_d = spawn_typing_sparks(10, 10, 0.2, 1.0, count=3, rng=random.Random(7), theme="dark")
    pulse_l, sparks_l = spawn_typing_sparks(10, 10, 0.2, 1.0, count=3, rng=random.Random(7), theme="light")
    assert pulse_d.rgb != pulse_l.rgb
    assert [s.rgb for s in sparks_d] != [s.rgb for s in sparks_l]

    # Dark kaomoji colors unchanged; Light uses jewel tones
    assert KAOMOJI_CHAR_COLORS["✧"] == "#FFD84D"
    assert KAOMOJI_CHAR_COLORS["◕"] == "#4ADE80"
    assert LIGHT_KAOMOJI_CHAR_COLORS["✧"] == "#B45309"
    assert LIGHT_KAOMOJI_CHAR_COLORS["◕"] == "#15803D"
    assert LIGHT_KAOMOJI_CHAR_COLORS["◡"] == "#0369A1"
    assert LIGHT_KAOMOJI_CHAR_COLORS["✿"] == "#7E22CE"
    assert LIGHT_KAOMOJI_CHAR_COLORS["｡"] == "#BE185D"
    assert LIGHT_KAOMOJI_CHAR_COLORS["■"] == "#334155"
    assert LIGHT_KAOMOJI_CHAR_COLORS["*"] == "#1D4ED8"

    sample = "✧(◕‿◕✿)*■｡"
    html_dark = colorize_kaomoji_line(sample, mode="semantic", theme="dark", rng=random.Random(1))
    html_light = colorize_kaomoji_line(sample, mode="semantic", theme="light", rng=random.Random(1))
    assert "#FFD84D" in html_dark and "#B45309" not in html_dark
    assert "#B45309" in html_light and "#15803D" in html_light and "#7E22CE" in html_light
    assert "#0369A1" in html_light and "#BE185D" in html_light and "#334155" in html_light
    assert "#1D4ED8" in html_light


# ---------------------------------------------------------------------------
# 2. Live Theme Switching (Main + Detached Parity) & SQLite HTML Integrity
# ---------------------------------------------------------------------------


def test_live_theme_switching_parity_and_saved_html_untouched(qapp, tmp_path: Path):
    prev_global = get_global_visual_effects_config()
    set_global_visual_effects_config(preset_full_prism("dark"))
    manager, win, scratch_svc, _session_svc, settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        original_html = "<p>Plain diagnostic line</p><p><b>Bold</b> note body</p>"
        ticket = scratch_svc.create_ticket(
            ticket_number="INC-9001",
            client_name="Contoso",
            title="Light Mode Integrity",
            content_html=original_html,
        )
        tid = int(ticket["id"])
        persisted_before = scratch_svc.get_ticket(tid)["content_html"]

        win.create_new_tab()
        qapp.processEvents()
        detached = win.detach_active_ticket()
        assert detached is not None
        detached.show()
        qapp.processEvents()

        main_ed = win.tab_widget.get_current_editor()
        det_ed = detached.tab_widget.get_current_editor()
        assert main_ed is not None and det_ed is not None

        # Verify Preferences dialog exposes Theme selector at top of Appearance group
        dlg = SettingsDialog(settings_svc.get_all_settings(), parent=win)
        try:
            assert dlg.combo_theme_mode.currentData() == "dark"
            dlg.combo_theme_mode.setCurrentIndex(1)
            assert dlg.combo_theme_mode.currentData() == "light"
            assert dlg.get_visual_effects_config().theme_mode == "light"
            new_settings = dlg.get_settings()
            assert new_settings["theme_mode"] == "light"
        finally:
            dlg.close()
            dlg.deleteLater()
            qapp.processEvents()

        # Switch Dark -> Light via SettingsService
        light_cfg = preset_full_prism("light")
        settings_svc.save_visual_effects_config(light_cfg)
        qapp.processEvents()

        assert "#EEF2F8" in win.styleSheet()
        assert "#EEF2F8" in detached.styleSheet()
        assert win.get_visual_effects_config().theme_mode == "light"
        assert detached.get_visual_effects_config().theme_mode == "light"
        assert win._toolbar_aurora_bar._theme_mode == "light"
        assert detached._toolbar_aurora_bar._theme_mode == "light"
        assert win.glass_backdrop._theme_mode == "light"
        assert detached.glass_backdrop._theme_mode == "light"
        assert main_ed._fx_config.theme_mode == "light"
        assert det_ed._fx_config.theme_mode == "light"
        assert main_ed.verticalScrollBar()._fx_config.theme_mode == "light"
        assert det_ed.verticalScrollBar()._fx_config.theme_mode == "light"
        assert win.title_bar._theme_mode == "light"
        assert detached.title_bar._theme_mode == "light"

        # Existing ticket HTML in SQLite MUST NOT be modified by theme toggle
        persisted_light = scratch_svc.get_ticket(tid)["content_html"]
        assert persisted_light == persisted_before

        # Switch Light -> Dark live
        dark_cfg = preset_full_prism("dark")
        settings_svc.save_visual_effects_config(dark_cfg)
        qapp.processEvents()

        assert "#EEF2F8" not in win.styleSheet()
        assert "#EEF2F8" not in detached.styleSheet()
        assert win._toolbar_aurora_bar._theme_mode == "dark"
        assert detached._toolbar_aurora_bar._theme_mode == "dark"
        assert main_ed._fx_config.theme_mode == "dark"
        assert det_ed._fx_config.theme_mode == "dark"
        assert scratch_svc.get_ticket(tid)["content_html"] == persisted_before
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
# 3. Paint & Dialog Smoke Tests in Light Mode
# ---------------------------------------------------------------------------


def test_light_mode_paint_and_dialog_smoke(qapp, tmp_path: Path):
    prev_global = get_global_visual_effects_config()
    light_cfg = preset_full_prism("light")
    set_global_visual_effects_config(light_cfg)
    manager, win, _scratch_svc, _session_svc, settings_svc = _build_main_window(tmp_path)
    try:
        win.show()
        win.apply_theme_and_effects(light_cfg)
        qapp.processEvents()

        ed = win.tab_widget.get_current_editor()
        assert ed is not None
        ed.setFocus()
        ed.setPlainText("\n".join(f"Light prism line {i} " * 8 for i in range(40)))
        QTest.keyClicks(ed, "ok")
        qapp.processEvents()

        assert not ed.grab().isNull()

        # Paint vertical & horizontal IridescentScrollBar in light mode
        vbar = ed.verticalScrollBar()
        hbar = IridescentScrollBar(Qt.Orientation.Horizontal, ed)
        hbar.apply_visual_effects(light_cfg)
        hbar.resize(220, 12)
        hbar.setRange(0, 100)
        hbar.show()
        assert not vbar.grab().isNull()
        assert not hbar.grab().isNull()
        hbar.close()
        hbar.deleteLater()

        # QuickToolsDialog smoke
        qt_dlg = QuickToolsDialog("alice@contoso.com hit 0x80070005", auto_probe_ollama=False, parent=win)
        qt_dlg.show()
        qapp.processEvents()
        assert not qt_dlg.grab().isNull()
        qt_dlg.close()
        qt_dlg.deleteLater()

        # SettingsDialog smoke
        sd = SettingsDialog(settings_svc.get_all_settings(), parent=win)
        sd.show()
        qapp.processEvents()
        assert not sd.grab().isNull()
        sd.close()
        sd.deleteLater()

        # Cyber Neon Studio (ResizeImageDialog) smoke
        sample_img = QImage(240, 160, QImage.Format.Format_ARGB32_Premultiplied)
        sample_img.fill(QColor("#14213d"))
        img_dlg = ResizeImageDialog(240, 160, 240, 160, image=sample_img, visual_effects_config=light_cfg, parent=win)
        img_dlg.showNormal()
        img_dlg.resize(900, 580)
        qapp.processEvents()
        assert not img_dlg.grab().isNull()
        img_dlg.close()
        img_dlg.deleteLater()
        if not _is_offscreen_qt():
            assert win.styleSheet()
    finally:
        set_global_visual_effects_config(prev_global)
        win.quit_application()
        qapp.removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        manager.close()


# ---------------------------------------------------------------------------
# 4. Layer Integrity AST Check
# ---------------------------------------------------------------------------


def test_layer_integrity_pass_b_zero_sqlite_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    pure_core = [
        root / "src" / "core" / "theme_tokens.py",
        root / "src" / "core" / "iridescent_fx.py",
        root / "src" / "core" / "kaomoji_colorizer.py",
    ]
    ui_files = [
        root / "src" / "ui" / "styles" / "theme_qss.py",
        root / "src" / "ui" / "components" / "custom_title_bar.py",
        root / "src" / "ui" / "components" / "window_chrome.py",
        root / "src" / "ui" / "components" / "editor.py",
        root / "src" / "ui" / "components" / "neon_scrollbar.py",
        root / "src" / "ui" / "components" / "glow_effect.py",
        root / "src" / "ui" / "components" / "glass_backdrop.py",
        root / "src" / "ui" / "components" / "tab_widget.py",
        root / "src" / "ui" / "components" / "backdrop_ripple_painter.py",
        root / "src" / "ui" / "components" / "cyber_popup_chrome.py",
        root / "src" / "ui" / "components" / "iridescent_glass_menu.py",
        root / "src" / "ui" / "dialogs" / "settings_dialog.py",
        root / "src" / "ui" / "dialogs" / "quick_tools_dialog.py",
        root / "src" / "ui" / "dialogs" / "summary_formatter_dialog.py",
        root / "src" / "ui" / "dialogs" / "command_palette_dialog.py",
        root / "src" / "ui" / "dialogs" / "screenshot_ocr_dialog.py",
        root / "src" / "ui" / "dialogs" / "ai_selection_preview_dialog.py",
        root / "src" / "ui" / "dialogs" / "image_editor_cyber_fx.py",
        root / "src" / "ui" / "dialogs" / "resize_image_dialog.py",
        root / "src" / "ui" / "main_window.py",
        root / "src" / "ui" / "detached_window.py",
    ]
    sql_re = re.compile(
        r"\b(?:SELECT\s+.+?\s+FROM|INSERT\s+INTO\s+\w+\s*(?:\(|VALUES)|UPDATE\s+\w+\s+SET\s+\w+\s*=|DELETE\s+FROM\s+\w+|CREATE\s+TABLE)\b",
        re.IGNORECASE | re.DOTALL,
    )

    for path in pure_core + ui_files:
        src_text = path.read_text(encoding="utf-8")
        tree = ast.parse(src_text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("sqlite3"), f"sqlite3 import in {path}"
                    if path in pure_core:
                        assert not alias.name.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("sqlite3"), f"sqlite3 import in {path}"
                if path in pure_core:
                    assert not mod.startswith("PySide6"), f"PySide6 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not sql_re.search(node.value), f"Raw SQL string in {path}: {node.value!r}"
