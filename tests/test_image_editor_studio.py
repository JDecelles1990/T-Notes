"""Comprehensive tests for the Enhanced Image Editor Studio (all 6 pillars + Detached parity)."""

from __future__ import annotations

import ast
from pathlib import Path
import sqlite3

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QMessageBox
import pytest

from src.core.image_edit_model import (
    ImageTransformState,
    deserialize_edit_state,
    serialize_edit_state,
    transform_point_for_canvas,
    transform_rect_for_canvas,
    transform_rotation_for_canvas,
)
from src.core.image_editor_prefs import (
    ImageEditorPrefs,
    image_editor_prefs_to_settings,
    sanitize_image_editor_prefs,
)
from src.core.iridescent_fx import VisualEffectsConfig
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.ui.detached_window import DetachedTicketWindow
from src.ui.dialogs.resize_image_dialog import (
    AnnotationItem,
    ImageAnnotationCanvas,
    ResizeImageDialog,
)
from src.ui.main_window import TechPadMainWindow


def _make_services(tmp_path):
    db_file = tmp_path / "studio.db"
    manager = DatabaseManager(db_file)
    init_database(manager)
    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    img_svc = ImageService(img_repo)
    tmpl_repo = TemplateRepository(manager)
    scratch_svc = ScratchpadService(scratch_repo, img_svc, tmpl_repo)
    sess_repo = SessionRepository(manager)
    sess_svc = SessionService(sess_repo, scratch_svc)
    settings_svc = SettingsService(sess_repo)
    return manager, scratch_svc, img_svc, sess_svc, settings_svc


def _drag(canvas: ImageAnnotationCanvas, p1: QPoint, p2: QPoint, mods=Qt.NoModifier) -> None:
    disp = canvas.get_image_display_rect()
    sx = disp.width() / max(1, canvas._current_image.width())
    sy = disp.height() / max(1, canvas._current_image.height())
    vp1 = QPointF(disp.x() + p1.x() * sx, disp.y() + p1.y() * sy)
    vp2 = QPointF(disp.x() + p2.x() * sx, disp.y() + p2.y() * sy)
    canvas.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, vp1, vp1, Qt.LeftButton, Qt.LeftButton, mods))
    canvas.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, vp2, vp2, Qt.LeftButton, Qt.LeftButton, mods))
    canvas.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, vp2, vp2, Qt.LeftButton, Qt.NoButton, mods))


# ---------------------------------------------------------------------------
# 1. Pure-Core Models & Preferences
# ---------------------------------------------------------------------------

def test_image_editor_prefs_sanitization_and_roundtrip():
    raw = {
        "img_editor_color": "#00FFAA",
        "img_editor_stroke_width": "99",
        "img_editor_font_size": "2",
        "img_editor_font_family": "mono",
        "img_editor_redact_mode": "blur",
        "img_editor_redact_strength": "50",
        "img_editor_show_grid": "true",
        "img_editor_inspector_collapsed": "1",
        "img_editor_shape_fill_mode": "translucent",
        "img_editor_opacity": "0.01",
        "img_editor_stroke_style": "dashed",
        "img_editor_corner_radius": "12",
        "img_editor_arrow_style": "double",
        "img_editor_spotlight_dim": "0.75",
    }
    cfg = sanitize_image_editor_prefs(raw)
    assert cfg.color == "#00ffaa"
    assert cfg.stroke_width == 12
    assert cfg.font_size == 8
    assert cfg.font_family == "mono"
    assert cfg.redact_mode == "blur"
    assert cfg.redact_strength == 40
    assert cfg.show_grid is True
    assert cfg.inspector_collapsed is True
    assert cfg.shape_fill_mode == "translucent"
    assert cfg.opacity == 0.1
    assert cfg.stroke_style == "dashed"
    assert cfg.corner_radius == 12
    assert cfg.arrow_style == "double"
    assert cfg.spotlight_dim == 0.75

    serialized = image_editor_prefs_to_settings(cfg)
    assert sanitize_image_editor_prefs(serialized) == cfg
    assert sanitize_image_editor_prefs({"img_editor_color": "invalid"}) == ImageEditorPrefs()


def test_transform_geometry_and_edit_state_serialization():
    assert transform_point_for_canvas(10, 20, "rot_cw", 200, 100) == (80, 10)
    assert transform_point_for_canvas(10, 20, "rot_ccw", 200, 100) == (20, 190)
    assert transform_point_for_canvas(10, 20, "flip_h", 200, 100) == (190, 20)
    assert transform_point_for_canvas(10, 20, "flip_v", 200, 100) == (10, 80)
    assert transform_rect_for_canvas(10, 20, 30, 40, "rot_cw", 200, 100) == (40, 10, 40, 30)
    assert transform_rotation_for_canvas(30.0, "rot_cw") == 120.0
    assert transform_rotation_for_canvas(30.0, "flip_h") == 330.0

    tr = ImageTransformState(rotate_steps=1, flip_h=True, crop_rect=(5, 10, 120, 80), pad_left=8, border_width=3)
    raw = serialize_edit_state(tr, [{"type": "arrow", "points": [[1, 2], [30, 40]]}], next_step_number=4)
    tr2, items2, next_step = deserialize_edit_state(raw)
    assert tr2 == tr
    assert len(items2) == 1 and items2[0]["type"] == "arrow"
    assert next_step == 4

    # Safe fallback on corrupted JSON
    bad_tr, bad_items, bad_step = deserialize_edit_state("{not json")
    assert bad_tr.is_identity()
    assert bad_items == []
    assert bad_step == 1


# ---------------------------------------------------------------------------
# 2. Database Migration & Lazy Non-Destructive Persistence
# ---------------------------------------------------------------------------

def test_legacy_migration_and_lazy_nondestructive_storage(tmp_path):
    db_file = tmp_path / "legacy.db"
    raw = sqlite3.connect(db_file)
    raw.execute(
        """
        CREATE TABLE scratchpads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_number TEXT NOT NULL,
            client_name TEXT DEFAULT '',
            title TEXT DEFAULT '',
            tags TEXT DEFAULT '',
            content_html TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            tab_order INTEGER DEFAULT 0,
            elapsed_seconds INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    raw.execute(
        """
        CREATE TABLE scratchpad_images (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scratchpad_id INTEGER NOT NULL,
            image_name TEXT NOT NULL,
            image_data BLOB NOT NULL,
            mime_type TEXT DEFAULT 'image/jpeg',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    raw.commit()
    raw.close()

    manager = DatabaseManager(db_file)
    try:
        init_database(manager)
        init_database(manager)  # Idempotent re-run
        cols = {str(r[1]) for r in manager.get_connection().execute("PRAGMA table_info(scratchpad_images);").fetchall()}
        assert "original_image_data" in cols
        assert "edit_state_json" in cols

        scratch_repo = ScratchpadRepository(manager)
        img_repo = ImageRepository(manager)
        img_svc = ImageService(img_repo)
        scratch_svc = ScratchpadService(scratch_repo, img_svc, TemplateRepository(manager))

        ticket = scratch_svc.create_ticket("INC-900")
        sid = ticket["id"]

        # Unedited image leaves original_image_data NULL
        baked = b"baked-v1"
        html = '<p><img src="image://local/pic.jpg" /></p>'
        scratch_svc.save_content(sid, html, {"pic.jpg": baked})
        st0 = img_svc.get_image_edit_state(sid, "pic.jpg")
        assert st0 is not None
        assert st0["original_image_data"] is None
        assert st0["edit_state_json"] == ""

        # First edit saves lazy original + edit_state_json atomically
        edit_json = serialize_edit_state(ImageTransformState(rotate_steps=1), [], next_step_number=2)
        scratch_svc.save_content(
            sid,
            html,
            {"pic.jpg": b"baked-v2"},
            in_memory_image_edits={"pic.jpg": {"original_image_data": baked, "edit_state_json": edit_json}},
        )
        st1 = img_svc.get_image_edit_state(sid, "pic.jpg")
        assert st1["image_data"] == b"baked-v2"
        assert st1["original_image_data"] == baked
        assert st1["edit_state_json"] == edit_json

        # Failed atomic save leaves stored row untouched
        with pytest.raises(ValueError):
            scratch_svc.save_content(
                sid,
                '<p><img src="image://local/missing.jpg" /></p>',
                {"pic.jpg": b"baked-v3"},
                in_memory_image_edits={"pic.jpg": {"original_image_data": b"bad", "edit_state_json": "bad"}},
            )
        st2 = img_svc.get_image_edit_state(sid, "pic.jpg")
        assert st2["image_data"] == b"baked-v2"
        assert st2["original_image_data"] == baked
    finally:
        manager.close()


# ---------------------------------------------------------------------------
# 3. Annotation Tools, Post-Draw Behavior & Redaction / Spotlight
# ---------------------------------------------------------------------------

def test_new_tools_arrow_redact_step_spotlight_eyedropper(qapp):
    # Create image with distinct colored quadrants for redact & eyedropper verification
    img = QImage(400, 300, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ffffff"))
    for y in range(60, 120):
        for x in range(40, 160):
            img.setPixelColor(x, y, QColor("#e11d48") if (x // 6) % 2 == 0 else QColor("#0284c7"))
    for y in range(200, 260):
        for x in range(250, 320):
            img.setPixelColor(x, y, QColor("#10b981"))

    canvas = ImageAnnotationCanvas(img)
    canvas.resize(400, 300)

    # Arrow (double-head + Shift snap) auto-switches to SELECT
    canvas.set_tool(ImageAnnotationCanvas.TOOL_ARROW)
    canvas.set_arrow_style("double")
    _drag(canvas, QPoint(40, 200), QPoint(180, 206), mods=Qt.ShiftModifier)
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_SELECT
    arrow = canvas.get_items()[-1]
    assert arrow.item_type == AnnotationItem.TYPE_ARROW
    assert arrow.arrow_style == "double"
    assert arrow.points[0].y() == arrow.points[1].y()

    # Step tool stays active & auto-increments 1 -> 2 -> 3
    canvas.set_tool(ImageAnnotationCanvas.TOOL_STEP)
    _drag(canvas, QPoint(60, 30), QPoint(60, 30))
    _drag(canvas, QPoint(110, 30), QPoint(110, 30))
    _drag(canvas, QPoint(160, 30), QPoint(160, 30))
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_STEP
    steps = [it.step_number for it in canvas.get_items() if it.item_type == AnnotationItem.TYPE_STEP]
    assert steps == [1, 2, 3]
    assert canvas.get_next_step_number() == 4

    # Redact tool stays active and blurs/pixelates/blackouts
    canvas.set_tool(ImageAnnotationCanvas.TOOL_REDACT)
    canvas.set_redact_mode("pixelate")
    canvas.set_redact_strength(16)
    _drag(canvas, QPoint(40, 60), QPoint(160, 120))
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_REDACT
    assert canvas.has_unburned_redactions() is True
    # Neighboring pixels inside a mosaic block become identical
    baked = canvas.get_annotated_image()
    assert baked.pixelColor(45, 70) == baked.pixelColor(49, 70)

    canvas.set_redact_mode("blackout")
    _drag(canvas, QPoint(180, 60), QPoint(240, 100))
    assert canvas.get_annotated_image().pixelColor(200, 80) == QColor("#000000")

    # Spotlight dims outside without double-darkening overlapping cutouts
    canvas.set_tool(ImageAnnotationCanvas.TOOL_SPOTLIGHT)
    canvas.set_spotlight_dim(0.6)
    _drag(canvas, QPoint(200, 180), QPoint(350, 270))
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_SELECT
    # Inside spotlight retains bright emerald color, outside white turns dimmed gray
    baked_spot = canvas.get_annotated_image()
    assert baked_spot.pixelColor(280, 220) == QColor("#10b981")
    outside_px = baked_spot.pixelColor(10, 280)
    assert outside_px.red() < 140

    # Drawing a shape over the spotlight draws on top instead of dragging the spotlight
    canvas.set_tool(ImageAnnotationCanvas.TOOL_RECTANGLE)
    canvas.set_fill_mode("translucent")
    spot = [it for it in canvas.get_items() if it.item_type == AnnotationItem.TYPE_SPOTLIGHT][0]
    spot_orig = QRect(spot.rect)
    _drag(canvas, QPoint(220, 190), QPoint(260, 230), mods=Qt.ShiftModifier)
    assert spot.rect == spot_orig
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_SELECT
    new_rect = canvas.get_items()[-1]
    assert new_rect.item_type == AnnotationItem.TYPE_RECTANGLE
    assert new_rect.rect.width() == new_rect.rect.height()  # Shift square constrain

    # Eyedropper samples exact pixel color (emerald inside spotlight, outside square) and returns to previous tool
    canvas.set_tool(ImageAnnotationCanvas.TOOL_PEN)
    canvas.set_tool(ImageAnnotationCanvas.TOOL_EYEDROPPER)
    _drag(canvas, QPoint(300, 240), QPoint(300, 240))
    assert canvas._current_color.name(QColor.HexRgb) == "#10b981"
    assert canvas._active_tool == ImageAnnotationCanvas.TOOL_PEN


def test_burn_in_redactions_removes_redact_and_clears_undo(qapp):
    img = QImage(200, 120, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ef4444"))
    canvas = ImageAnnotationCanvas(img)
    canvas.resize(200, 120)

    canvas.set_tool(ImageAnnotationCanvas.TOOL_REDACT)
    canvas.set_redact_mode("blackout")
    _drag(canvas, QPoint(20, 20), QPoint(100, 80))
    canvas.set_tool(ImageAnnotationCanvas.TOOL_ARROW)
    _drag(canvas, QPoint(110, 50), QPoint(180, 50))
    assert canvas.has_unburned_redactions() is True
    assert canvas.can_undo() is True

    assert canvas.burn_in_redactions() is True
    assert canvas.has_unburned_redactions() is False
    assert canvas.was_redactions_burned() is True
    assert canvas.can_undo() is False
    assert canvas.get_original_image().pixelColor(50, 50) == QColor("#000000")
    assert any(it.item_type == AnnotationItem.TYPE_ARROW for it in canvas.get_items())


# ---------------------------------------------------------------------------
# 4. Inline Text, Focus-Safe Tool Keys, Crop, Transforms & Multi-Select
# ---------------------------------------------------------------------------

def test_inline_text_suppresses_single_letter_shortcuts(qapp):
    img = QImage(500, 300, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#1e293b"))
    dlg = ResizeImageDialog(500, 300, 500, 300, image=img)
    try:
        dlg._skip_dirty_confirm = True
        dlg.showNormal()
        dlg.resize(1020, 680)
        qapp.processEvents()

        dlg.btn_tool_text.click()
        assert dlg.canvas._active_tool == ImageAnnotationCanvas.TOOL_TEXT
        dlg.canvas.open_inline_text_editor(QRect(40, 40, 220, 60))
        assert dlg.canvas.is_inline_text_active() is True
        qapp.processEvents()

        # Sending 'P' and 'R' via eventFilter while inline editor is active must NOT switch tools
        for key, ch in ((Qt.Key_P, "P"), (Qt.Key_R, "R"), (Qt.Key_A, "A")):
            ev = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, ch)
            QApplication.sendEvent(dlg.canvas._inline_editor, ev)
        assert dlg.canvas._active_tool == ImageAnnotationCanvas.TOOL_TEXT
        assert dlg.canvas._inline_editor.toPlainText() == "PRA"

        assert dlg.canvas.commit_inline_text() is True
        assert dlg.canvas.is_inline_text_active() is False
        assert dlg.canvas.get_items()[-1].text == "PRA"
        assert dlg.canvas._active_tool == ImageAnnotationCanvas.TOOL_SELECT
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_crop_outward_expand_whole_transforms_and_padding(qapp):
    img = QImage(200, 100, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#334155"))
    # Asymmetric marker in top-left quadrant (20..60, 10..40) for D4 alignment check
    for y in range(10, 40):
        for x in range(20, 60):
            img.setPixelColor(x, y, QColor("#22c55e"))
    canvas = ImageAnnotationCanvas(img)
    canvas.resize(400, 300)

    marker_box = AnnotationItem(AnnotationItem.TYPE_RECTANGLE, QColor("#facc15"), rect=QRect(20, 10, 40, 30))
    canvas.get_items().append(marker_box)

    # Rotate whole image 90° CW -> dims swap 200x100 -> 100x200 and item stays aligned
    canvas.rotate_image_cw()
    assert canvas.get_annotated_image().width() == 100
    assert canvas.get_annotated_image().height() == 200
    assert canvas.get_items()[0].rect == QRect(60, 20, 30, 40)

    # Outward crop expands canvas with padding
    canvas.set_tool(ImageAnnotationCanvas.TOOL_CROP)
    canvas.set_crop_draft_rect(QRect(-20, -10, 140, 220))
    assert canvas.apply_crop() is True
    assert canvas.get_annotated_image().width() == 140
    assert canvas.get_annotated_image().height() == 220
    assert canvas.get_items()[0].rect == QRect(80, 30, 30, 40)

    # Framing padding & border
    canvas.set_padding_and_border(pad=10, pad_color="#0f172a", border_width=4, border_color="#38bdf8")
    assert canvas.get_annotated_image().width() == 160
    assert canvas.get_annotated_image().height() == 240
    assert canvas.get_annotated_image().pixelColor(0, 0) == QColor("#38bdf8")

    # Reset transforms restores original 200x100 base AND aligns annotation back to (20, 10, 40, 30)
    assert canvas.reset_transforms() is True
    assert canvas.get_annotated_image().width() == 200
    assert canvas.get_annotated_image().height() == 100
    assert canvas.get_items()[0].rect == QRect(20, 10, 40, 30)

    # D4 non-commutative check: Flip H -> Rotate 90° CW keeps marker pixel & annotation aligned
    canvas.flip_image_horizontal()
    canvas.rotate_image_cw()
    r = canvas.get_items()[0].rect
    assert canvas._base_image.pixelColor(r.center()) == QColor("#22c55e")
    # Reset brings BOTH pixel and annotation back to original (20, 10, 40, 30)
    assert canvas.reset_transforms() is True
    assert canvas.get_items()[0].rect == QRect(20, 10, 40, 30)
    assert canvas._base_image.pixelColor(QPoint(40, 25)) == QColor("#22c55e")


def test_multiselect_duplicate_zorder_layers_and_clipboard_overlay(qapp):
    img = QImage(400, 300, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#0f172a"))
    dlg = ResizeImageDialog(400, 300, 400, 300, image=img)
    try:
        dlg._skip_dirty_confirm = True
        r1 = AnnotationItem(AnnotationItem.TYPE_RECTANGLE, QColor("#ef4444"), rect=QRect(20, 20, 60, 50))
        r2 = AnnotationItem(AnnotationItem.TYPE_RECTANGLE, QColor("#22c55e"), rect=QRect(120, 20, 60, 50))
        dlg.canvas.get_items().extend([r1, r2])
        dlg.canvas._regenerate_current_image()
        dlg.canvas.items_changed.emit()

        # Multi-select & duplicate
        dlg.canvas.set_selected_items([r1, r2])
        dups = dlg.canvas.duplicate_selected_items()
        assert len(dups) == 2
        assert len(dlg.canvas.get_items()) == 4

        # Z-order send to back
        dlg.canvas.set_selected_items([r2])
        dlg.canvas.send_to_back()
        assert dlg.canvas.get_items()[0] is r2

        # Layers panel lock & visibility
        dlg.canvas.set_item_locked(r2.item_id, True)
        assert r2.locked is True
        assert r2 not in dlg.canvas.get_selected_items()
        dlg.canvas.set_item_visible(r2.item_id, False)
        assert r2.visible is False
        assert dlg.layers_panel.list_widget.count() == 4

        # Paste external clipboard image as overlay layer
        overlay = QImage(60, 40, QImage.Format_ARGB32_Premultiplied)
        overlay.fill(QColor("#f59e0b"))
        QApplication.clipboard().setImage(overlay)
        dlg.canvas._internal_clipboard.clear()
        assert dlg.canvas.paste_from_clipboard_or_internal() is True
        assert dlg.canvas.get_items()[-1].item_type == AnnotationItem.TYPE_IMAGE
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# 5. Layout, Zoom/Pan, Grid, Light Mode, Dirty Guard & Prefs Persistence
# ---------------------------------------------------------------------------

def test_layout_zoom_grid_light_mode_dirty_guard_and_prefs(qapp, tmp_path, monkeypatch):
    manager, _scratch_svc, _img_svc, _sess_svc, settings_svc = _make_services(tmp_path)
    try:
        img = QImage(800, 600, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor("#334155"))
        light_cfg = VisualEffectsConfig(theme_mode="light", image_editor_neon_enabled=True)

        dlg = ResizeImageDialog(
            800, 600, 800, 600,
            image=img,
            visual_effects_config=light_cfg,
            settings_service=settings_svc,
        )
        dlg.showNormal()
        dlg.resize(1020, 680)
        qapp.processEvents()

        # Both toolbar rows exist & fit cleanly inside 1020 px
        row1 = dlg.findChild(QFrame, "annotationToolbar")
        row2 = dlg.findChild(QFrame, "contextOptionsToolbar")
        assert row1 is not None and isinstance(row1.layout(), QHBoxLayout)
        assert row2 is not None and isinstance(row2.layout(), QHBoxLayout)
        row1.layout().activate()
        row2.layout().activate()
        qapp.processEvents()
        for btn in dlg._toolbar_text_buttons:
            assert btn.x() + btn.width() <= row1.width()

        # Blueprint grid defaults False and never bakes into export
        assert dlg.canvas.is_grid_visible() is False
        dlg.btn_toggle_grid.click()
        assert dlg.canvas.is_grid_visible() is True
        assert dlg.get_annotated_image().pixelColor(28, 28) == QColor("#334155")

        # Distinct Fit vs 1:1 actual pixels
        dlg.btn_zoom_actual.click()
        assert dlg.canvas.get_zoom_factor() != 1.0
        dlg.btn_zoom_fit.click()
        assert dlg.canvas.get_zoom_factor() == 1.0

        # Cursor-centered zoom up to 800%
        dlg.canvas.set_zoom_factor(8.0)
        assert dlg.canvas.get_zoom_factor() == 8.0
        dlg.canvas.reset_zoom()

        # Clean dialog closes without prompting
        assert dlg.canvas.has_unsaved_changes() is False

        # Dirty dialog prompts before discarding
        dlg.canvas.set_tool(ImageAnnotationCanvas.TOOL_STEP)
        _drag(dlg.canvas, QPoint(50, 50), QPoint(50, 50))
        assert dlg.canvas.has_unsaved_changes() is True
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Cancel)
        dlg.reject()
        assert dlg.result() != QDialog.Accepted

        # Accept saves tool prefs to SettingsService
        dlg.accept()
        persisted = settings_svc.get_image_editor_prefs()
        assert persisted.show_grid is True
        dlg.deleteLater()
        qapp.processEvents()
    finally:
        manager.close()


# ---------------------------------------------------------------------------
# 6. Detached Window Feature Parity & Layer Integrity AST Check
# ---------------------------------------------------------------------------

def test_detached_window_image_editor_parity(qapp, tmp_path):
    manager, scratch_svc, img_svc, sess_svc, settings_svc = _make_services(tmp_path)
    main_win = TechPadMainWindow(scratch_svc, img_svc, sess_svc, settings_service=settings_svc)
    try:
        main_ed = main_win.tab_widget.get_current_editor()
        img = QImage(300, 200, QImage.Format_RGB32)
        img.fill(QColor("#1e40af"))
        main_ed.insert_embedded_image(img)
        sid = main_ed.scratchpad_id
        main_win._execute_save(sid)

        # Detach via real production TicketPlacementManager flow
        detached = main_win.detach_active_ticket()
        qapp.processEvents()
        assert isinstance(detached, DetachedTicketWindow)
        det_ed = detached.get_active_editor()
        assert det_ed is not None
        info = det_ed._get_image_info_at_doc_pos(0)
        assert info is not None
        raw_name = info["name"].replace("image://local/", "").split("/")[-1]

        captured: dict[str, object] = {}

        class CapturingDialog:
            def __init__(self, *args, **kwargs):
                captured["kwargs"] = kwargs

            def exec(self):
                return QDialog.Accepted

            def was_image_annotated(self):
                return True

            def was_redactions_burned(self):
                return False

            def get_annotated_image(self):
                out = QImage(300, 200, QImage.Format_RGB32)
                out.fill(QColor("#059669"))
                return out

            def get_edit_state_json(self):
                return serialize_edit_state(ImageTransformState(flip_h=True), [], next_step_number=2)

            def get_dimensions(self):
                return (300, 200)

        import src.ui.components.editor as editor_mod
        orig = editor_mod.ResizeImageDialog
        editor_mod.ResizeImageDialog = CapturingDialog
        try:
            det_ed._open_resize_dialog(info)
        finally:
            editor_mod.ResizeImageDialog = orig

        assert "settings_service" in captured["kwargs"]
        assert raw_name in det_ed.in_memory_image_edits
        assert det_ed.in_memory_image_edits[raw_name]["original_image_data"]
        assert "flip_h" in det_ed.in_memory_image_edits[raw_name]["edit_state_json"]

        # End-to-end flush persists both original_image_data and edit_state_json in SQLite
        assert main_win.flush_all_saves() is True
        stored = img_svc.get_image_edit_state(sid, raw_name)
        assert stored is not None
        assert stored["original_image_data"]
        assert "flip_h" in stored["edit_state_json"]
    finally:
        try:
            if getattr(main_win, "_detached_window", None) is not None:
                main_win._detached_window.close()
            main_win.quit_application()
        finally:
            qapp.removeEventFilter(main_win)
            main_win.deleteLater()
            qapp.processEvents()
            manager.close()


def test_image_editor_layer_integrity_zero_sqlite_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    files = [
        root / "src" / "core" / "image_editor_prefs.py",
        root / "src" / "core" / "image_edit_model.py",
        root / "src" / "ui" / "dialogs" / "image_editor_items.py",
        root / "src" / "ui" / "dialogs" / "image_editor_canvas.py",
        root / "src" / "ui" / "dialogs" / "image_editor_layers.py",
        root / "src" / "ui" / "dialogs" / "image_editor_cyber_fx.py",
        root / "src" / "ui" / "dialogs" / "resize_image_dialog.py",
    ]
    import re
    sql_re = re.compile(
        r"\b(?:SELECT\s+(?:\*|\w+)\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|ALTER\s+TABLE|CREATE\s+TABLE)\b",
        re.IGNORECASE,
    )
    for path in files:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name != "sqlite3" for alias in node.names), path
            if isinstance(node, ast.ImportFrom):
                assert node.module != "sqlite3", path
        m = sql_re.search(src)
        assert m is None, f"Raw SQL pattern {m.group(0)!r} found in {path}"
