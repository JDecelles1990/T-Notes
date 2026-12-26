"""Interactive Image Editor canvas with non-destructive transforms, inline text, crop, layers, and multi-select."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from src.core.image_edit_model import (
    ImageTransformState,
    compose_orientation,
    deserialize_edit_state,
    inverse_orientation_steps,
    serialize_edit_state,
)
from src.core.image_editor_prefs import ImageEditorPrefs
from src.ui.dialogs.image_editor_cyber_fx import CyberNeonClock, sample_cyber_rainbow
from src.ui.dialogs.image_editor_items import (
    AnnotationItem,
    apply_redaction_region,
    render_spotlights,
)


def _compute_transformed_base(pristine: QImage, tr: ImageTransformState) -> QImage:
    """Computes the working base image from pristine pixels + non-destructive transforms."""
    if pristine.isNull():
        return pristine
    img = pristine.copy().convertToFormat(QImage.Format_ARGB32_Premultiplied)

    # 1. Whole-image orientation (rotate 90° CW steps + flips)
    steps = int(tr.rotate_steps) % 4
    if steps:
        img = img.transformed(QTransform().rotate(90 * steps), Qt.SmoothTransformation)
    if tr.flip_h:
        img = img.transformed(QTransform().scale(-1, 1))
    if tr.flip_v:
        img = img.transformed(QTransform().scale(1, -1))

    # 2. Non-destructive crop (supports outward expansion with pad_color)
    pad_col = QColor(tr.pad_color if tr.pad_color else "#0f172a")
    if tr.crop_rect is not None:
        cx, cy, cw, ch = tr.crop_rect
        cw = max(16, int(cw))
        ch = max(16, int(ch))
        cropped = QImage(cw, ch, QImage.Format_ARGB32_Premultiplied)
        cropped.fill(pad_col)
        p = QPainter(cropped)
        p.drawImage(-int(cx), -int(cy), img)
        p.end()
        img = cropped

    # 3. Framing padding
    pt = max(0, int(tr.pad_top))
    pr = max(0, int(tr.pad_right))
    pb = max(0, int(tr.pad_bottom))
    pl = max(0, int(tr.pad_left))
    if pt or pr or pb or pl:
        framed = QImage(img.width() + pl + pr, img.height() + pt + pb, QImage.Format_ARGB32_Premultiplied)
        framed.fill(pad_col)
        p = QPainter(framed)
        p.drawImage(pl, pt, img)
        p.end()
        img = framed

    # 4. Framing border
    bw = max(0, min(24, int(tr.border_width)))
    if bw > 0:
        bcol = QColor(tr.border_color if tr.border_color else "#38bdf8")
        p = QPainter(img)
        p.setPen(QPen(bcol, float(bw), Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.setBrush(Qt.NoBrush)
        half = bw / 2.0
        p.drawRect(QRectF(half, half, max(1.0, img.width() - bw), max(1.0, img.height() - bw)))
        p.end()

    return img


class _InlineTextOverlay(QPlainTextEdit):
    """On-canvas WYSIWYG inline text editor positioned over a target annotation rect."""

    commit_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setPlaceholderText("Type annotation… (Ctrl+Enter to place)")
        self.setWordWrapMode(self.wordWrapMode())
        self.textChanged.connect(self._auto_grow)

    def _auto_grow(self) -> None:
        doc = self.document()
        doc.setTextWidth(max(40, self.width() - 8))
        needed_h = int(math.ceil(doc.size().height())) + 14
        if needed_h > self.height():
            max_h = max(self.height(), self.parentWidget().height() - self.y() - 6) if self.parentWidget() else needed_h
            self.resize(self.width(), min(needed_h, max_h))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.cancel_requested.emit()
            event.accept()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and (event.modifiers() & Qt.ControlModifier):
            self.commit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ImageAnnotationCanvas(QWidget):
    """Interactive canvas supporting 13 tools, non-destructive transforms, inline text, layers, and multi-select."""

    zoom_changed = Signal(float)
    tool_changed = Signal(str)
    selection_changed = Signal()
    items_changed = Signal()
    cursor_image_pos_changed = Signal(int, int)
    color_sampled = Signal(QColor)
    image_dimensions_changed = Signal(int, int)
    dirty_changed = Signal(bool)
    toast_requested = Signal(str)

    TOOL_SELECT = "select"
    TOOL_PEN = "pen"
    TOOL_HIGHLIGHTER = "highlighter"
    TOOL_LINE = "line"
    TOOL_ARROW = "arrow"
    TOOL_CIRCLE = "circle"
    TOOL_RECTANGLE = "rectangle"
    TOOL_TEXT = "text"
    TOOL_REDACT = "redact"
    TOOL_STEP = "step"
    TOOL_SPOTLIGHT = "spotlight"
    TOOL_CROP = "crop"
    TOOL_EYEDROPPER = "eyedropper"

    AUTO_SELECT_TOOLS = (
        TOOL_LINE,
        TOOL_ARROW,
        TOOL_CIRCLE,
        TOOL_RECTANGLE,
        TOOL_TEXT,
        TOOL_SPOTLIGHT,
    )
    STAY_ACTIVE_TOOLS = (
        TOOL_PEN,
        TOOL_HIGHLIGHTER,
        TOOL_REDACT,
        TOOL_STEP,
    )

    HANDLE_NONE = 0
    HANDLE_ROTATE = 1
    HANDLE_CORNER_TL = 2
    HANDLE_CORNER_TR = 3
    HANDLE_CORNER_BR = 4
    HANDLE_CORNER_BL = 5
    HANDLE_EDGE_TOP = 6
    HANDLE_EDGE_BOTTOM = 7
    HANDLE_EDGE_LEFT = 8
    HANDLE_EDGE_RIGHT = 9
    HANDLE_BODY = 10
    HANDLE_SIDE_TOP = 11
    HANDLE_SIDE_BOTTOM = 12
    HANDLE_SIDE_LEFT = 13
    HANDLE_SIDE_RIGHT = 14

    RESIZE_HANDLES = (
        HANDLE_CORNER_TL,
        HANDLE_CORNER_TR,
        HANDLE_CORNER_BR,
        HANDLE_CORNER_BL,
        HANDLE_SIDE_TOP,
        HANDLE_SIDE_BOTTOM,
        HANDLE_SIDE_LEFT,
        HANDLE_SIDE_RIGHT,
    )

    ACTION_NONE = 0
    ACTION_PAN = 1
    ACTION_DRAW = 2
    ACTION_MOVE = 3
    ACTION_ROTATE = 4
    ACTION_RESIZE = 5
    ACTION_MARQUEE = 6
    ACTION_CROP_DRAG = 7

    COLOR_PALETTE = [
        ("#ff3b30", "Red"),
        ("#ffcc00", "Yellow"),
        ("#34c759", "Green"),
        ("#00e5ff", "Cyan"),
        ("#ffffff", "White"),
        ("#000000", "Black"),
    ]

    ASPECT_RATIOS: dict[str, Optional[float]] = {
        "free": None,
        "16:9": 16.0 / 9.0,
        "4:3": 4.0 / 3.0,
        "1:1": 1.0,
    }

    def __init__(
        self,
        image: QImage,
        parent: Optional[QWidget] = None,
        cyber_clock: Optional[CyberNeonClock] = None,
        *,
        edit_state_json: str = "",
        prefs: Optional[ImageEditorPrefs] = None,
    ):
        super().__init__(parent)
        self.setMinimumSize(420, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self._cyber_clock = cyber_clock
        if self._cyber_clock is not None:
            self._cyber_clock.tick.connect(self._on_neon_tick)

        self._theme_mode: str = "dark"
        self._show_grid: bool = bool(prefs.show_grid) if prefs is not None else False

        # Non-destructive source pixels + transforms
        self._pristine_image: QImage = image.copy().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        self._transforms: ImageTransformState = ImageTransformState()
        self._base_image: QImage = self._pristine_image.copy()
        self._current_image: QImage = self._base_image.copy()

        # Vector/image annotation items & multi-selection
        self._items: list[AnnotationItem] = []
        self._selected_items: list[AnnotationItem] = []
        self._next_step_number: int = 1
        self._internal_clipboard: list[AnnotationItem] = []
        self._last_internal_copy_cache_key: Optional[int] = None

        # Restore persisted non-destructive edit state when provided
        self._redactions_burned: bool = False
        if edit_state_json:
            tr, raw_items, next_step = deserialize_edit_state(edit_state_json)
            self._transforms = tr
            self._items = [AnnotationItem.from_dict(d) for d in raw_items]
            self._next_step_number = max(1, next_step)
            self._rebuild_base_image(emit_dim=False)
        else:
            self._regenerate_current_image()

        self._initial_state_snapshot: str = self.export_edit_state_json()

        # Interactive manipulation state
        self._action_mode: int = self.ACTION_NONE
        self._is_moving_item: bool = False
        self._is_rotating: bool = False
        self._is_resizing: bool = False
        self._shift_pressed: bool = False
        self._space_held: bool = False

        self._move_item_start: QPoint = QPoint()
        self._move_item_prev: QPoint = QPoint()
        self._marquee_start: Optional[QPoint] = None
        self._marquee_current: Optional[QPoint] = None

        self._rotate_start_angle: float = 0.0
        self._rotate_initial_angle: float = 0.0

        self._resize_handle: int = self.HANDLE_NONE
        self._resize_initial_item: Optional[AnnotationItem] = None
        self._resize_initial_rect: QRect = QRect()
        self._resize_initial_pos: QPoint = QPoint()
        self._resize_initial_center: QPointF = QPointF()

        # Interactive crop draft state
        self._crop_draft_rect: Optional[QRect] = None
        self._crop_aspect_key: str = "free"
        self._crop_handle: int = self.HANDLE_NONE
        self._crop_drag_start: QPoint = QPoint()
        self._crop_initial_rect: QRect = QRect()

        # Inline text overlay state
        self._inline_editor: Optional[_InlineTextOverlay] = None
        self._inline_target_rect: QRect = QRect()
        self._inline_editing_item: Optional[AnnotationItem] = None

        # Undo / Redo history stacks (items, transforms, next_step)
        self._undo_stack: list[tuple[list[AnnotationItem], ImageTransformState, int]] = []
        self._redo_stack: list[tuple[list[AnnotationItem], ImageTransformState, int]] = []

        # Tool & style defaults (from persisted prefs when available)
        p = prefs or ImageEditorPrefs()
        self._active_tool: str = self.TOOL_PEN
        self._prev_tool: str = self.TOOL_PEN
        self._current_color: QColor = QColor(p.color)
        self._stroke_width: int = int(p.stroke_width)
        self._opacity: float = float(p.opacity)
        self._fill_mode: str = p.shape_fill_mode
        self._stroke_style: str = p.stroke_style
        self._corner_radius: int = int(p.corner_radius)
        self._arrow_style: str = p.arrow_style
        self._redact_mode: str = p.redact_mode
        self._redact_strength: int = int(p.redact_strength)
        self._spotlight_shape: str = "rect"
        self._spotlight_dim: float = float(p.spotlight_dim)
        self._font_size: int = int(p.font_size)
        self._font_family: str = p.font_family
        self._text_bold: bool = True
        self._text_shadow: bool = True
        self._text_draw_border: bool = False
        self._text_bg_fill: bool = False

        # Zoom & Pan state
        self._zoom_factor: float = 1.0  # Range 0.25 to 8.0
        self._pan_offset: QPoint = QPoint(0, 0)
        self._is_panning: bool = False
        self._pan_start: QPoint = QPoint()

        # Drawing state
        self._is_drawing: bool = False
        self._drag_start: Optional[QPoint] = None
        self._drag_current: Optional[QPoint] = None
        self._freehand_points: list[QPoint] = []
        self._was_annotated: bool = bool(self._items or not self._transforms.is_identity())

    # -- Backward-compatible single-item selection property --------------------
    @property
    def _selected_item(self) -> Optional[AnnotationItem]:
        return self._selected_items[-1] if self._selected_items else None

    @_selected_item.setter
    def _selected_item(self, item: Optional[AnnotationItem]) -> None:
        self._selected_items = [item] if item is not None else []
        self.selection_changed.emit()

    # -- Theme & Grid ----------------------------------------------------------
    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self.update()

    def set_show_grid(self, enabled: bool) -> None:
        self._show_grid = bool(enabled)
        self.update()

    def is_grid_visible(self) -> bool:
        return self._show_grid

    # -- Non-destructive export / dirty state ----------------------------------
    def get_transforms(self) -> ImageTransformState:
        return self._transforms.clone()

    def get_original_image(self) -> QImage:
        return self._pristine_image

    def was_redactions_burned(self) -> bool:
        return self._redactions_burned

    def has_unburned_redactions(self) -> bool:
        return any(it.item_type == AnnotationItem.TYPE_REDACT for it in self._items)

    def export_edit_state_json(self) -> str:
        return serialize_edit_state(
            self._transforms,
            [it.to_dict() for it in self._items],
            next_step_number=self._next_step_number,
        )

    def has_unsaved_changes(self) -> bool:
        if self._redactions_burned:
            return True
        if self.is_inline_text_active():
            return True
        return self.export_edit_state_json() != self._initial_state_snapshot

    def _emit_dirty(self) -> None:
        self.dirty_changed.emit(self.has_unsaved_changes())

    def _rebuild_base_image(self, *, emit_dim: bool = True) -> None:
        prev_size = (self._base_image.width(), self._base_image.height())
        self._base_image = _compute_transformed_base(self._pristine_image, self._transforms)
        self._regenerate_current_image()
        new_size = (self._base_image.width(), self._base_image.height())
        if emit_dim and new_size != prev_size:
            self.image_dimensions_changed.emit(new_size[0], new_size[1])

    # -- Coordinate Mapping & Zoom ---------------------------------------------
    def get_image_display_rect(self) -> QRect:
        """Calculates scaled image bounding box centered in the canvas with zoom and pan applied."""
        if self._current_image.isNull():
            return QRect()
        canvas_w = self.width()
        canvas_h = self.height()
        img_w = self._current_image.width()
        img_h = self._current_image.height()
        if img_w <= 0 or img_h <= 0 or canvas_w <= 0 or canvas_h <= 0:
            return QRect()

        fit_scale = min(canvas_w / img_w, canvas_h / img_h)
        scale = fit_scale * self._zoom_factor
        scaled_w = max(1, int(img_w * scale))
        scaled_h = max(1, int(img_h * scale))
        x = (canvas_w - scaled_w) // 2 + self._pan_offset.x()
        y = (canvas_h - scaled_h) // 2 + self._pan_offset.y()
        return QRect(x, y, scaled_w, scaled_h)

    def viewport_to_image_coords(self, pt: QPoint, clamp: bool = False) -> Optional[QPoint]:
        """Translates canvas viewport point to working image pixel coordinates."""
        rect = self.get_image_display_rect()
        if not rect.isValid() or rect.width() <= 0 or rect.height() <= 0:
            return None
        if not clamp and not rect.contains(pt):
            return None
        img_w = self._current_image.width()
        img_h = self._current_image.height()
        x = int((pt.x() - rect.x()) * (img_w / rect.width()))
        y = int((pt.y() - rect.y()) * (img_h / rect.height()))
        if clamp:
            return QPoint(max(0, min(img_w - 1, x)), max(0, min(img_h - 1, y)))
        return QPoint(x, y)

    def viewport_to_image_coords_unclamped(self, pt: QPoint) -> Optional[QPoint]:
        """Translates viewport point to image coordinates without clamping (used by Crop outward expand)."""
        rect = self.get_image_display_rect()
        if not rect.isValid() or rect.width() <= 0 or rect.height() <= 0:
            return None
        img_w = self._current_image.width()
        img_h = self._current_image.height()
        x = int(round((pt.x() - rect.x()) * (img_w / rect.width())))
        y = int(round((pt.y() - rect.y()) * (img_h / rect.height())))
        return QPoint(x, y)

    def image_rect_to_viewport(self, img_rect: QRect) -> QRect:
        rect = self.get_image_display_rect()
        if not rect.isValid() or self._current_image.isNull():
            return QRect()
        sx = rect.width() / max(1, self._current_image.width())
        sy = rect.height() / max(1, self._current_image.height())
        nr = img_rect.normalized()
        return QRect(
            int(round(rect.x() + nr.x() * sx)),
            int(round(rect.y() + nr.y() * sy)),
            max(1, int(round(nr.width() * sx))),
            max(1, int(round(nr.height() * sy))),
        )

    # -- Zoom Controls ---------------------------------------------------------
    def zoom_in(self, anchor_vp: Optional[QPointF] = None) -> None:
        self.set_zoom_factor(self._zoom_factor * 1.25, anchor_vp=anchor_vp)

    def zoom_out(self, anchor_vp: Optional[QPointF] = None) -> None:
        self.set_zoom_factor(self._zoom_factor / 1.25, anchor_vp=anchor_vp)

    def reset_zoom(self) -> None:
        """Fits image cleanly to viewport (100% Fit mode) and recenters pan."""
        self._zoom_factor = 1.0
        self._pan_offset = QPoint(0, 0)
        self.zoom_changed.emit(self._zoom_factor)
        self.update()

    def zoom_to_actual_pixels(self) -> None:
        """Zooms to true 1:1 image pixels centered in viewport."""
        if self._current_image.isNull():
            return
        cw, ch = max(1, self.width()), max(1, self.height())
        iw, ih = max(1, self._current_image.width()), max(1, self._current_image.height())
        fit_scale = min(cw / iw, ch / ih)
        target_factor = max(0.25, min(8.0, 1.0 / max(0.01, fit_scale)))
        self._zoom_factor = target_factor
        self._pan_offset = QPoint(0, 0)
        self.zoom_changed.emit(self._zoom_factor)
        self.update()

    def set_zoom_factor(self, factor: float, *, anchor_vp: Optional[QPointF] = None) -> None:
        """Sets clamped zoom factor (0.25 to 8.0) keeping *anchor_vp* fixed when provided."""
        new_factor = max(0.25, min(8.0, float(factor)))
        if abs(new_factor - self._zoom_factor) <= 0.001:
            return
        if anchor_vp is not None and not self._current_image.isNull():
            old_rect = self.get_image_display_rect()
            if old_rect.isValid() and old_rect.width() > 0 and old_rect.height() > 0:
                rel_x = (anchor_vp.x() - old_rect.x()) / old_rect.width()
                rel_y = (anchor_vp.y() - old_rect.y()) / old_rect.height()
                self._zoom_factor = new_factor
                new_base = self.get_image_display_rect()
                target_x = anchor_vp.x() - rel_x * new_base.width()
                target_y = anchor_vp.y() - rel_y * new_base.height()
                self._pan_offset += QPoint(int(round(target_x - new_base.x())), int(round(target_y - new_base.y())))
                if self._zoom_factor <= 1.0:
                    self._pan_offset = QPoint(0, 0)
                self.zoom_changed.emit(self._zoom_factor)
                self.update()
                return

        self._zoom_factor = new_factor
        if self._zoom_factor <= 1.0:
            self._pan_offset = QPoint(0, 0)
        self.zoom_changed.emit(self._zoom_factor)
        self.update()

    def get_zoom_factor(self) -> float:
        return self._zoom_factor

    # -- History & State Management --------------------------------------------
    def _save_undo_state(self) -> None:
        self._undo_stack.append(
            ([it.clone() for it in self._items], self._transforms.clone(), int(self._next_step_number))
        )
        self._redo_stack.clear()
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)

    def _restore_snapshot(self, snap: tuple[list[AnnotationItem], ImageTransformState, int]) -> None:
        items_snap, tr_snap, next_step = snap
        self._items = items_snap
        self._transforms = tr_snap
        self._next_step_number = next_step
        self._selected_items = []
        self._was_annotated = len(self._items) > 0 or len(self._undo_stack) > 0 or not self._transforms.is_identity()
        self._rebuild_base_image(emit_dim=True)
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def undo(self) -> None:
        if self.is_inline_text_active():
            self.cancel_inline_text()
            return
        if self._undo_stack:
            self._redo_stack.append(
                ([it.clone() for it in self._items], self._transforms.clone(), int(self._next_step_number))
            )
            self._restore_snapshot(self._undo_stack.pop())

    def redo(self) -> None:
        if self._redo_stack:
            self._undo_stack.append(
                ([it.clone() for it in self._items], self._transforms.clone(), int(self._next_step_number))
            )
            self._restore_snapshot(self._redo_stack.pop())

    def reset_image(self) -> None:
        if self.is_inline_text_active():
            self.cancel_inline_text()
        self._save_undo_state()
        self._items.clear()
        self._selected_items = []
        self._transforms = ImageTransformState()
        self._next_step_number = 1
        self._was_annotated = False
        self._rebuild_base_image(emit_dim=True)
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def can_undo(self) -> bool:
        return len(self._undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self._redo_stack) > 0

    def was_annotated(self) -> bool:
        return self._was_annotated or self._redactions_burned or len(self._items) > 0 or not self._transforms.is_identity()

    def get_annotated_image(self) -> QImage:
        return self._current_image

    def _regenerate_current_image(self) -> None:
        """Composites base -> redactions -> unified spotlight scrim -> all other items in z-order."""
        baked = self._base_image.copy()
        painter = QPainter(baked)
        painter.setRenderHint(QPainter.Antialiasing)

        # Pass 1: redact items sample live underlying pixels (before spotlights dim them)
        for item in self._items:
            if item.visible and item.item_type == AnnotationItem.TYPE_REDACT:
                snapshot = baked.copy() if item.redact_mode != "blackout" else None
                item.render(painter, source_image=snapshot)

        # Pass 2: unified spotlight dimming scrim (prevents double-darkening overlaps)
        render_spotlights(painter, baked.width(), baked.height(), self._items)

        # Pass 3: all other visible layers in exact z-order so callouts stay crisp above dimming
        for item in self._items:
            if item.visible and item.item_type not in (AnnotationItem.TYPE_REDACT, AnnotationItem.TYPE_SPOTLIGHT):
                item.render(painter, source_image=None)

        painter.end()
        self._current_image = baked

    # -- Tool & Style Setters --------------------------------------------------
    def set_tool(self, tool_name: str) -> None:
        if self.is_inline_text_active() and tool_name != self.TOOL_TEXT:
            self.commit_inline_text()
        if self._active_tool == self.TOOL_CROP and tool_name != self.TOOL_CROP:
            self._crop_draft_rect = None
        if tool_name == self.TOOL_EYEDROPPER and self._active_tool != self.TOOL_EYEDROPPER:
            self._prev_tool = self._active_tool
        self._active_tool = tool_name
        if tool_name == self.TOOL_CROP:
            self._selected_items = []
            self._crop_draft_rect = QRect(0, 0, self._current_image.width(), self._current_image.height())
            self.selection_changed.emit()
        elif tool_name != self.TOOL_SELECT:
            self._selected_items = []
            self.selection_changed.emit()
        self._update_cursor()
        self.tool_changed.emit(tool_name)
        self.update()

    def _update_cursor(self) -> None:
        if self._is_panning:
            self.setCursor(Qt.ClosedHandCursor)
        elif self._space_held:
            self.setCursor(Qt.OpenHandCursor)
        elif self._is_moving_item:
            self.setCursor(Qt.SizeAllCursor)
        elif self._active_tool == self.TOOL_SELECT:
            self.setCursor(Qt.ArrowCursor)
        elif self._active_tool == self.TOOL_TEXT:
            self.setCursor(Qt.IBeamCursor)
        elif self._active_tool == self.TOOL_EYEDROPPER:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.CrossCursor)

    def _apply_to_selected(self, predicate, mutator) -> bool:
        targets = [it for it in self._selected_items if not it.locked and predicate(it)]
        if not targets:
            return False
        self._save_undo_state()
        for it in targets:
            mutator(it)
        self._was_annotated = True
        self._regenerate_current_image()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()
        return True

    def set_color(self, color: QColor) -> None:
        self._current_color = QColor(color)
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self._apply_to_selected(lambda _it: True, lambda it: setattr(it, "color", QColor(color)))

    def set_stroke_width(self, width: int) -> None:
        self._stroke_width = max(1, int(width))
        self._apply_to_selected(
            lambda it: it.item_type not in (AnnotationItem.TYPE_TEXT, AnnotationItem.TYPE_IMAGE, AnnotationItem.TYPE_REDACT),
            lambda it: setattr(it, "stroke_width", self._stroke_width),
        )

    def set_opacity(self, opacity: float) -> None:
        self._opacity = max(0.1, min(1.0, float(opacity)))
        self._apply_to_selected(lambda _it: True, lambda it: setattr(it, "opacity", self._opacity))

    def set_fill_mode(self, mode: str) -> None:
        if mode in ("none", "translucent", "solid"):
            self._fill_mode = mode
            self._apply_to_selected(
                lambda it: it.item_type in (AnnotationItem.TYPE_RECTANGLE, AnnotationItem.TYPE_CIRCLE),
                lambda it: setattr(it, "fill_mode", mode),
            )

    def set_stroke_style(self, style: str) -> None:
        if style in ("solid", "dashed"):
            self._stroke_style = style
            self._apply_to_selected(
                lambda it: it.item_type in (
                    AnnotationItem.TYPE_PEN,
                    AnnotationItem.TYPE_LINE,
                    AnnotationItem.TYPE_ARROW,
                    AnnotationItem.TYPE_RECTANGLE,
                    AnnotationItem.TYPE_CIRCLE,
                ),
                lambda it: setattr(it, "stroke_style", style),
            )

    def set_corner_radius(self, radius: int) -> None:
        self._corner_radius = max(0, min(40, int(radius)))
        self._apply_to_selected(
            lambda it: it.item_type in (AnnotationItem.TYPE_RECTANGLE, AnnotationItem.TYPE_SPOTLIGHT),
            lambda it: setattr(it, "corner_radius", self._corner_radius),
        )

    def set_arrow_style(self, style: str) -> None:
        if style in ("single", "double"):
            self._arrow_style = style
            self._apply_to_selected(
                lambda it: it.item_type == AnnotationItem.TYPE_ARROW,
                lambda it: setattr(it, "arrow_style", style),
            )

    def set_redact_mode(self, mode: str) -> None:
        if mode in ("blur", "pixelate", "blackout"):
            self._redact_mode = mode
            self._apply_to_selected(
                lambda it: it.item_type == AnnotationItem.TYPE_REDACT,
                lambda it: setattr(it, "redact_mode", mode),
            )

    def set_redact_strength(self, strength: int) -> None:
        self._redact_strength = max(4, min(40, int(strength)))
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_REDACT,
            lambda it: setattr(it, "redact_strength", self._redact_strength),
        )

    def set_next_step_number(self, num: int) -> None:
        self._next_step_number = max(1, min(999, int(num)))

    def get_next_step_number(self) -> int:
        return self._next_step_number

    def set_spotlight_shape(self, shape: str) -> None:
        if shape in ("rect", "ellipse"):
            self._spotlight_shape = shape
            self._apply_to_selected(
                lambda it: it.item_type == AnnotationItem.TYPE_SPOTLIGHT,
                lambda it: setattr(it, "spotlight_shape", shape),
            )

    def set_spotlight_dim(self, dim: float) -> None:
        self._spotlight_dim = max(0.2, min(0.9, float(dim)))
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_SPOTLIGHT,
            lambda it: setattr(it, "spotlight_dim", self._spotlight_dim),
        )

    def set_font_size(self, size: int) -> None:
        self._font_size = max(8, min(96, int(size)))
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
            lambda it: setattr(it, "font_size", self._font_size),
        )

    def get_font_size(self) -> int:
        return self._font_size

    def set_font_family(self, family: str) -> None:
        if family in ("sans", "mono"):
            self._font_family = family
            if self._inline_editor is not None:
                self._sync_inline_editor_style()
            self._apply_to_selected(
                lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
                lambda it: setattr(it, "font_family", family),
            )

    def set_text_bold(self, enabled: bool) -> None:
        self._text_bold = bool(enabled)
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
            lambda it: setattr(it, "text_bold", self._text_bold),
        )

    def set_text_shadow(self, enabled: bool) -> None:
        self._text_shadow = bool(enabled)
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
            lambda it: setattr(it, "text_shadow", self._text_shadow),
        )

    def set_text_draw_border(self, enabled: bool) -> None:
        self._text_draw_border = bool(enabled)
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
            lambda it: setattr(it, "draw_border", self._text_draw_border),
        )

    def set_text_bg_fill(self, enabled: bool) -> None:
        self._text_bg_fill = bool(enabled)
        if self._inline_editor is not None:
            self._sync_inline_editor_style()
        self._apply_to_selected(
            lambda it: it.item_type == AnnotationItem.TYPE_TEXT,
            lambda it: setattr(it, "text_bg_fill", self._text_bg_fill),
        )

    # -- Selection, Layers, Copy/Paste & Duplicate -----------------------------
    def get_items(self) -> list[AnnotationItem]:
        return self._items

    def get_selected_item(self) -> Optional[AnnotationItem]:
        return self._selected_item

    def get_selected_items(self) -> list[AnnotationItem]:
        return list(self._selected_items)

    def set_selected_items(self, items: list[AnnotationItem]) -> None:
        self._selected_items = [it for it in items if it in self._items and not it.locked and it.visible]
        self.selection_changed.emit()
        self.update()

    def select_item_at(self, img_pt: QPoint, *, toggle: bool = False) -> Optional[AnnotationItem]:
        for item in reversed(self._items):
            if not item.visible or item.locked:
                continue
            if item.contains_point(img_pt):
                if toggle:
                    if item in self._selected_items:
                        self._selected_items.remove(item)
                    else:
                        self._selected_items.append(item)
                else:
                    self._selected_items = [item]
                self.selection_changed.emit()
                self.update()
                return item
        if not toggle:
            self._selected_items = []
            self.selection_changed.emit()
            self.update()
        return None

    def delete_selected_item(self) -> bool:
        targets = [it for it in self._selected_items if it in self._items and not it.locked]
        if not targets:
            return False
        self._save_undo_state()
        for it in targets:
            if it in self._items:
                self._items.remove(it)
        self._selected_items = []
        self._was_annotated = bool(self._items or not self._transforms.is_identity() or self._redactions_burned)
        self._regenerate_current_image()
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()
        return True

    def move_selected_item(self, dx: int, dy: int) -> bool:
        targets = [it for it in self._selected_items if not it.locked]
        if not targets:
            return False
        self._save_undo_state()
        for it in targets:
            it.translate(dx, dy)
        self._was_annotated = True
        self._regenerate_current_image()
        self._emit_dirty()
        self.update()
        return True

    def rotate_selected_item(self, angle: float = 90.0) -> bool:
        targets = [it for it in self._selected_items if not it.locked]
        if not targets and self._items:
            candidate = self._items[-1]
            if not candidate.locked and candidate.visible:
                targets = [candidate]
                self._selected_items = [candidate]
                self.selection_changed.emit()
        if not targets:
            return False
        self._save_undo_state()
        for it in targets:
            it.rotate(angle)
        self._was_annotated = True
        self._regenerate_current_image()
        self._emit_dirty()
        self.update()
        return True

    def duplicate_selected_items(self) -> list[AnnotationItem]:
        targets = [it for it in self._selected_items if it in self._items]
        if not targets:
            return []
        self._save_undo_state()
        clones: list[AnnotationItem] = []
        for it in targets:
            next_num = None
            if it.item_type == AnnotationItem.TYPE_STEP:
                next_num = self._next_step_number
                self._next_step_number += 1
            dup = it.duplicate(16, 16, next_step_number=next_num)
            self._items.append(dup)
            clones.append(dup)
        self._selected_items = clones
        self._was_annotated = True
        self._regenerate_current_image()
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.toast_requested.emit(f"Duplicated {len(clones)} layer(s)")
        self.update()
        return clones

    def copy_selected_items(self) -> bool:
        if not self._selected_items:
            return False
        self._internal_clipboard = [it.clone() for it in self._selected_items]
        clip = QApplication.clipboard()
        clip_img = clip.image() if clip is not None else QImage()
        self._last_internal_copy_cache_key = clip_img.cacheKey() if not clip_img.isNull() else None
        self.toast_requested.emit(f"Copied {len(self._internal_clipboard)} layer(s)")
        return True

    def paste_overlay_image(self, overlay_img: QImage) -> Optional[AnnotationItem]:
        if overlay_img.isNull():
            return None
        self._save_undo_state()
        cw = max(32, self._current_image.width())
        ch = max(32, self._current_image.height())
        ow, oh = overlay_img.width(), overlay_img.height()
        max_w = max(40, int(cw * 0.65))
        max_h = max(40, int(ch * 0.65))
        scale = min(1.0, max_w / max(1, ow), max_h / max(1, oh))
        tw = max(16, int(round(ow * scale)))
        th = max(16, int(round(oh * scale)))
        x = (cw - tw) // 2
        y = (ch - th) // 2
        item = AnnotationItem(
            AnnotationItem.TYPE_IMAGE,
            QColor("#ffffff"),
            stroke_width=1,
            rect=QRect(x, y, tw, th),
            overlay_image=overlay_img,
        )
        self._items.append(item)
        self._selected_items = [item]
        self._was_annotated = True
        self._regenerate_current_image()
        self.set_tool(self.TOOL_SELECT)
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.toast_requested.emit("🖼️ Pasted image as overlay layer")
        self.update()
        return item

    def paste_from_clipboard_or_internal(self) -> bool:
        """Pastes external clipboard image as overlay layer OR internal copied vector items."""
        clip = QApplication.clipboard()
        clip_img = clip.image() if clip is not None else QImage()
        has_new_external_img = (
            not clip_img.isNull()
            and (
                not self._internal_clipboard
                or clip_img.cacheKey() != self._last_internal_copy_cache_key
            )
        )
        if has_new_external_img:
            return self.paste_overlay_image(clip_img) is not None
        if self._internal_clipboard:
            self._save_undo_state()
            pasted: list[AnnotationItem] = []
            for src in self._internal_clipboard:
                next_num = None
                if src.item_type == AnnotationItem.TYPE_STEP:
                    next_num = self._next_step_number
                    self._next_step_number += 1
                dup = src.duplicate(18, 18, next_step_number=next_num)
                self._items.append(dup)
                pasted.append(dup)
            self._selected_items = pasted
            self._was_annotated = True
            self._regenerate_current_image()
            self.set_tool(self.TOOL_SELECT)
            self.selection_changed.emit()
            self.items_changed.emit()
            self._emit_dirty()
            self.toast_requested.emit(f"Pasted {len(pasted)} layer(s)")
            self.update()
            return True
        return False

    # -- Z-order & Layer flags -------------------------------------------------
    def _move_z(self, mode: str) -> bool:
        if not self._selected_items:
            return False
        indices = sorted(i for i, it in enumerate(self._items) if it in self._selected_items)
        if not indices:
            return False
        self._save_undo_state()
        if mode == "front":
            moving = [it for it in self._items if it in self._selected_items]
            rest = [it for it in self._items if it not in self._selected_items]
            self._items = rest + moving
        elif mode == "back":
            moving = [it for it in self._items if it in self._selected_items]
            rest = [it for it in self._items if it not in self._selected_items]
            self._items = moving + rest
        elif mode == "up":
            for i in range(len(self._items) - 2, -1, -1):
                if self._items[i] in self._selected_items and self._items[i + 1] not in self._selected_items:
                    self._items[i], self._items[i + 1] = self._items[i + 1], self._items[i]
        elif mode == "down":
            for i in range(1, len(self._items)):
                if self._items[i] in self._selected_items and self._items[i - 1] not in self._selected_items:
                    self._items[i], self._items[i - 1] = self._items[i - 1], self._items[i]
        self._was_annotated = True
        self._regenerate_current_image()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()
        return True

    def bring_to_front(self) -> bool:
        return self._move_z("front")

    def send_to_back(self) -> bool:
        return self._move_z("back")

    def bring_forward(self) -> bool:
        return self._move_z("up")

    def send_backward(self) -> bool:
        return self._move_z("down")

    def reorder_items_by_id(self, bottom_to_top_ids: list[str]) -> None:
        id_map = {it.item_id: it for it in self._items}
        reordered = [id_map[iid] for iid in bottom_to_top_ids if iid in id_map]
        if len(reordered) != len(self._items) or reordered == self._items:
            return
        self._save_undo_state()
        self._items = reordered
        self._was_annotated = True
        self._regenerate_current_image()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def set_item_visible(self, item_id: str, visible: bool) -> None:
        for it in self._items:
            if it.item_id == item_id:
                if it.visible == bool(visible):
                    return
                self._save_undo_state()
                it.visible = bool(visible)
                if not it.visible and it in self._selected_items:
                    self._selected_items.remove(it)
                    self.selection_changed.emit()
                self._was_annotated = True
                self._regenerate_current_image()
                self.items_changed.emit()
                self._emit_dirty()
                self.update()
                return

    def set_item_locked(self, item_id: str, locked: bool) -> None:
        for it in self._items:
            if it.item_id == item_id:
                if it.locked == bool(locked):
                    return
                self._save_undo_state()
                it.locked = bool(locked)
                if it.locked and it in self._selected_items:
                    self._selected_items.remove(it)
                    self.selection_changed.emit()
                self.items_changed.emit()
                self._emit_dirty()
                self.update()
                return

    def select_items_by_ids(self, item_ids: list[str]) -> None:
        id_set = set(item_ids)
        self._selected_items = [it for it in self._items if it.item_id in id_set and it.visible and not it.locked]
        self.selection_changed.emit()
        self.update()

    # -- Whole-Image Transforms, Crop, Padding & Burn-in Redactions ------------
    def _apply_whole_canvas_transform(self, kind: str) -> None:
        if self.is_inline_text_active():
            self.commit_inline_text()
        self._save_undo_state()
        w = self._base_image.width()
        h = self._base_image.height()
        tr = self._transforms
        # Apply transform to stored crop_rect / padding symmetrically
        # Bake orientation cleanly via pixel coordinate tracking
        if tr.crop_rect is not None or tr.pad_top or tr.pad_right or tr.pad_bottom or tr.pad_left:
            # Materialize current transformed pixel coords onto clean oriented base via QTransform remap
            # by applying transform directly to items & updating crop/pad carefully:
            if kind == "rot_cw":
                tr.pad_top, tr.pad_right, tr.pad_bottom, tr.pad_left = (
                    tr.pad_left,
                    tr.pad_top,
                    tr.pad_right,
                    tr.pad_bottom,
                )
            elif kind == "rot_ccw":
                tr.pad_top, tr.pad_right, tr.pad_bottom, tr.pad_left = (
                    tr.pad_right,
                    tr.pad_bottom,
                    tr.pad_left,
                    tr.pad_top,
                )
            elif kind == "flip_h":
                tr.pad_left, tr.pad_right = tr.pad_right, tr.pad_left
            elif kind == "flip_v":
                tr.pad_top, tr.pad_bottom = tr.pad_bottom, tr.pad_top

            if tr.crop_rect is not None:
                ow, oh = self._oriented_base_size()
                cx, cy, cw, ch = tr.crop_rect
                from src.core.image_edit_model import transform_rect_for_canvas
                tr.crop_rect = transform_rect_for_canvas(cx, cy, cw, ch, kind, ow, oh)

        tr.rotate_steps, tr.flip_h, tr.flip_v = compose_orientation(
            tr.rotate_steps, tr.flip_h, tr.flip_v, kind
        )

        for it in self._items:
            it.apply_canvas_transform(kind, w, h)

        self._was_annotated = True
        self._rebuild_base_image(emit_dim=True)
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def _oriented_base_size(self) -> tuple[int, int]:
        pw, ph = self._pristine_image.width(), self._pristine_image.height()
        if (self._transforms.rotate_steps % 4) in (1, 3):
            return (ph, pw)
        return (pw, ph)

    def rotate_image_cw(self) -> None:
        self._apply_whole_canvas_transform("rot_cw")

    def rotate_image_ccw(self) -> None:
        self._apply_whole_canvas_transform("rot_ccw")

    def flip_image_horizontal(self) -> None:
        self._apply_whole_canvas_transform("flip_h")

    def flip_image_vertical(self) -> None:
        self._apply_whole_canvas_transform("flip_v")

    def set_crop_aspect(self, aspect_key: str) -> None:
        if aspect_key not in self.ASPECT_RATIOS:
            return
        self._crop_aspect_key = aspect_key
        ratio = self.ASPECT_RATIOS[aspect_key]
        if ratio is not None and self._crop_draft_rect is not None and self._crop_draft_rect.isValid():
            r = self._crop_draft_rect.normalized()
            cx, cy = r.center().x(), r.center().y()
            w, h = r.width(), r.height()
            if w / max(1, h) > ratio:
                w = max(16, int(round(h * ratio)))
            else:
                h = max(16, int(round(w / ratio)))
            self._crop_draft_rect = QRect(cx - w // 2, cy - h // 2, w, h)
            self.update()

    def get_crop_draft_rect(self) -> Optional[QRect]:
        return QRect(self._crop_draft_rect) if self._crop_draft_rect is not None else None

    def set_crop_draft_rect(self, rect: QRect) -> None:
        self._crop_draft_rect = rect.normalized()
        self.update()

    def apply_crop(self) -> bool:
        if self._crop_draft_rect is None or not self._crop_draft_rect.isValid():
            return False
        cr = self._crop_draft_rect.normalized()
        if cr.width() < 16 or cr.height() < 16:
            return False
        self._save_undo_state()
        tr = self._transforms
        ow, oh = self._oriented_base_size()
        # Offset between current working base and oriented pristine base
        if tr.crop_rect is not None:
            base_ox, base_oy = tr.crop_rect[0] - tr.pad_left, tr.crop_rect[1] - tr.pad_top
        else:
            base_ox, base_oy = -tr.pad_left, -tr.pad_top
        new_crop = (base_ox + cr.x(), base_oy + cr.y(), cr.width(), cr.height())
        tr.pad_top = tr.pad_right = tr.pad_bottom = tr.pad_left = 0
        tr.crop_rect = new_crop
        for it in self._items:
            it.translate(-cr.x(), -cr.y())
        self._crop_draft_rect = None
        self._was_annotated = True
        self._rebuild_base_image(emit_dim=True)
        self.set_tool(self.TOOL_SELECT)
        self.items_changed.emit()
        self._emit_dirty()
        self.toast_requested.emit(f"✂️ Cropped to {cr.width()} × {cr.height()} px")
        self.update()
        return True

    def cancel_crop(self) -> None:
        self._crop_draft_rect = None
        if self._active_tool == self.TOOL_CROP:
            self.set_tool(self.TOOL_SELECT)
        self.update()

    def reset_crop(self) -> bool:
        tr = self._transforms
        if tr.crop_rect is None:
            return False
        self._save_undo_state()
        dx = tr.crop_rect[0]
        dy = tr.crop_rect[1]
        tr.crop_rect = None
        for it in self._items:
            it.translate(dx, dy)
        self._was_annotated = bool(self._items or not tr.is_identity())
        self._rebuild_base_image(emit_dim=True)
        self.items_changed.emit()
        self._emit_dirty()
        self.update()
        return True

    def reset_transforms(self) -> bool:
        if self._transforms.is_identity():
            return False
        self._save_undo_state()
        old_tr = self._transforms.clone()
        old_crop = old_tr.crop_rect
        old_pl, old_pt = old_tr.pad_left, old_tr.pad_top
        dx = (old_crop[0] if old_crop else 0) - old_pl
        dy = (old_crop[1] if old_crop else 0) - old_pt
        if dx or dy:
            for it in self._items:
                it.translate(dx, dy)

        cur_w, cur_h = self._oriented_base_size()
        for step_kind in inverse_orientation_steps(old_tr.rotate_steps, old_tr.flip_h, old_tr.flip_v):
            for it in self._items:
                it.apply_canvas_transform(step_kind, cur_w, cur_h)
            if step_kind in ("rot_cw", "rot_ccw"):
                cur_w, cur_h = cur_h, cur_w

        self._transforms = ImageTransformState()
        self._was_annotated = bool(self._items)
        self._rebuild_base_image(emit_dim=True)
        self.items_changed.emit()
        self._emit_dirty()
        self.update()
        return True

    def set_padding_and_border(
        self,
        *,
        pad: Optional[int] = None,
        pad_color: Optional[str] = None,
        border_width: Optional[int] = None,
        border_color: Optional[str] = None,
    ) -> None:
        self._save_undo_state()
        tr = self._transforms
        old_pl, old_pt = tr.pad_left, tr.pad_top
        if pad is not None:
            pv = max(0, min(200, int(pad)))
            tr.pad_top = tr.pad_right = tr.pad_bottom = tr.pad_left = pv
        if pad_color is not None:
            tr.pad_color = str(pad_color)
        if border_width is not None:
            tr.border_width = max(0, min(24, int(border_width)))
        if border_color is not None:
            tr.border_color = str(border_color)
        dx = tr.pad_left - old_pl
        dy = tr.pad_top - old_pt
        if dx or dy:
            for it in self._items:
                it.translate(dx, dy)
        self._was_annotated = True
        self._rebuild_base_image(emit_dim=True)
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def burn_in_redactions(self) -> bool:
        """Permanently bakes base + redactions into pristine image and discards undo history."""
        if not self.has_unburned_redactions():
            return False
        burned = self._base_image.copy()
        p = QPainter(burned)
        p.setRenderHint(QPainter.Antialiasing)
        for it in self._items:
            if it.visible and it.item_type == AnnotationItem.TYPE_REDACT:
                snap = burned.copy() if it.redact_mode != "blackout" else None
                it.render(p, source_image=snap)
        p.end()

        self._pristine_image = burned
        self._transforms = ImageTransformState()
        self._items = [it for it in self._items if it.item_type != AnnotationItem.TYPE_REDACT]
        self._selected_items = [it for it in self._selected_items if it in self._items]
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._redactions_burned = True
        self._was_annotated = True
        self._rebuild_base_image(emit_dim=True)
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.toast_requested.emit("🔥 Redactions permanently burned in")
        self.update()
        return True

    # -- Inline On-Canvas Text Editing -----------------------------------------
    def is_inline_text_active(self) -> bool:
        return self._inline_editor is not None

    def open_inline_text_editor(
        self,
        img_rect: QRect,
        *,
        editing_item: Optional[AnnotationItem] = None,
    ) -> None:
        if self._inline_editor is not None:
            self.commit_inline_text()
        self._inline_editing_item = editing_item
        self._inline_target_rect = img_rect.normalized()
        if editing_item is not None:
            self._current_color = QColor(editing_item.color)
            self._font_size = editing_item.font_size
            self._font_family = editing_item.font_family
            self._text_bold = editing_item.text_bold
            self._text_shadow = editing_item.text_shadow
            self._text_draw_border = editing_item.draw_border
            self._text_bg_fill = editing_item.text_bg_fill

        vp_rect = self.image_rect_to_viewport(self._inline_target_rect)
        min_w = max(130, vp_rect.width())
        min_h = max(44, vp_rect.height())
        ov = _InlineTextOverlay(self)
        ov.setGeometry(vp_rect.x(), vp_rect.y(), min_w, min_h)
        if editing_item is not None:
            ov.setPlainText(editing_item.text)
            ov.selectAll()
        ov.commit_requested.connect(self.commit_inline_text)
        ov.cancel_requested.connect(self.cancel_inline_text)
        self._inline_editor = ov
        self._sync_inline_editor_style()
        ov.show()
        ov.setFocus(Qt.OtherFocusReason)
        self.update()

    def _sync_inline_editor_style(self) -> None:
        ov = self._inline_editor
        if ov is None:
            return
        disp = self.get_image_display_rect()
        scale = disp.width() / max(1, self._current_image.width()) if disp.isValid() else 1.0
        px_size = max(10, int(round(self._font_size * scale)))
        family = "Consolas" if self._font_family == "mono" else "Arial"
        weight = "700" if self._text_bold else "400"
        bg = "rgba(0, 0, 0, 175)" if (self._text_bg_fill or self._text_draw_border) else "rgba(15, 23, 42, 110)"
        border_col = self._current_color.name(QColor.HexRgb) if self._text_draw_border else "#38bdf8"
        ov.setStyleSheet(
            f"QPlainTextEdit {{"
            f"  background: {bg};"
            f"  color: {self._current_color.name(QColor.HexRgb)};"
            f"  font-family: '{family}';"
            f"  font-size: {px_size}px;"
            f"  font-weight: {weight};"
            f"  border: 1.5px dashed {border_col};"
            f"  border-radius: 4px;"
            f"  padding: 4px;"
            f"}}"
        )

    def commit_inline_text(self) -> bool:
        ov = self._inline_editor
        if ov is None:
            return False
        text = ov.toPlainText().strip()
        target_rect = QRect(self._inline_target_rect)
        editing_item = self._inline_editing_item
        self._inline_editor = None
        self._inline_editing_item = None
        ov.hide()
        ov.deleteLater()

        if editing_item is not None:
            if text:
                self._save_undo_state()
                editing_item.text = text
                editing_item.color = QColor(self._current_color)
                editing_item.font_size = self._font_size
                editing_item.font_family = self._font_family
                editing_item.text_bold = self._text_bold
                editing_item.text_shadow = self._text_shadow
                editing_item.draw_border = self._text_draw_border
                editing_item.text_bg_fill = self._text_bg_fill
                self._was_annotated = True
                self._regenerate_current_image()
                self.items_changed.emit()
                self._emit_dirty()
            self.setFocus()
            self.update()
            return bool(text)

        if text:
            self.add_text_in_rect(
                target_rect,
                text,
                font_size=self._font_size,
                draw_border=self._text_draw_border,
                font_family=self._font_family,
                text_bold=self._text_bold,
                text_shadow=self._text_shadow,
                text_bg_fill=self._text_bg_fill,
            )
            self.setFocus()
            return True
        self.setFocus()
        self.update()
        return False

    def cancel_inline_text(self) -> None:
        ov = self._inline_editor
        if ov is None:
            return
        self._inline_editor = None
        self._inline_editing_item = None
        ov.hide()
        ov.deleteLater()
        self.setFocus()
        self.update()

    # -- Geometry Helpers ------------------------------------------------------
    @staticmethod
    def _unrotate_pt(pt: QPoint, center: QPointF, angle_degrees: float) -> QPointF:
        rad = math.radians(-angle_degrees)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        dx = pt.x() - center.x()
        dy = pt.y() - center.y()
        return QPointF(
            center.x() + dx * cos_a - dy * sin_a,
            center.y() + dx * sin_a + dy * cos_a,
        )

    @staticmethod
    def snap_to_straight_line(p1: QPoint, p2: QPoint) -> QPoint:
        """Snaps p2 relative to p1 to nearest horizontal, vertical, or 45-degree diagonal."""
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        if dx == 0 and dy == 0:
            return p2
        angle = math.degrees(math.atan2(dy, dx))
        snapped_angle = round(angle / 45.0) * 45.0
        dist = math.hypot(dx, dy)
        snapped_rad = math.radians(snapped_angle)
        return QPoint(
            p1.x() + int(round(dist * math.cos(snapped_rad))),
            p1.y() + int(round(dist * math.sin(snapped_rad))),
        )

    @staticmethod
    def constrain_square(p1: QPoint, p2: QPoint) -> QPoint:
        """Constrains drag endpoint p2 so |dx| == |dy| (perfect square / circle)."""
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        side = max(abs(dx), abs(dy))
        sx = 1 if dx >= 0 else -1
        sy = 1 if dy >= 0 else -1
        return QPoint(p1.x() + sx * side, p1.y() + sy * side)

    @classmethod
    def _cursor_for_handle(cls, handle: int):
        if handle == cls.HANDLE_ROTATE:
            return Qt.PointingHandCursor
        if handle in (cls.HANDLE_CORNER_TL, cls.HANDLE_CORNER_BR):
            return Qt.SizeFDiagCursor
        if handle in (cls.HANDLE_CORNER_TR, cls.HANDLE_CORNER_BL):
            return Qt.SizeBDiagCursor
        if handle in (cls.HANDLE_SIDE_TOP, cls.HANDLE_SIDE_BOTTOM):
            return Qt.SizeVerCursor
        if handle in (cls.HANDLE_SIDE_LEFT, cls.HANDLE_SIDE_RIGHT):
            return Qt.SizeHorCursor
        if handle in (
            cls.HANDLE_EDGE_TOP,
            cls.HANDLE_EDGE_BOTTOM,
            cls.HANDLE_EDGE_LEFT,
            cls.HANDLE_EDGE_RIGHT,
            cls.HANDLE_BODY,
        ):
            return Qt.SizeAllCursor
        return Qt.ArrowCursor

    def _hit_test_rect_handles(self, vp_pos: QPoint, vp_rect: QRectF, *, allow_rotate: bool = False) -> int:
        if allow_rotate:
            rot_y = vp_rect.top() - 24.0
            if math.hypot(vp_pos.x() - vp_rect.center().x(), vp_pos.y() - rot_y) <= 12.0:
                return self.HANDLE_ROTATE
        cx, cy = vp_rect.center().x(), vp_rect.center().y()
        if math.hypot(vp_pos.x() - vp_rect.left(), vp_pos.y() - vp_rect.top()) <= 10.0:
            return self.HANDLE_CORNER_TL
        if math.hypot(vp_pos.x() - vp_rect.right(), vp_pos.y() - vp_rect.top()) <= 10.0:
            return self.HANDLE_CORNER_TR
        if math.hypot(vp_pos.x() - vp_rect.right(), vp_pos.y() - vp_rect.bottom()) <= 10.0:
            return self.HANDLE_CORNER_BR
        if math.hypot(vp_pos.x() - vp_rect.left(), vp_pos.y() - vp_rect.bottom()) <= 10.0:
            return self.HANDLE_CORNER_BL
        if math.hypot(vp_pos.x() - cx, vp_pos.y() - vp_rect.top()) <= 9.0:
            return self.HANDLE_SIDE_TOP
        if math.hypot(vp_pos.x() - cx, vp_pos.y() - vp_rect.bottom()) <= 9.0:
            return self.HANDLE_SIDE_BOTTOM
        if math.hypot(vp_pos.x() - vp_rect.left(), vp_pos.y() - cy) <= 9.0:
            return self.HANDLE_SIDE_LEFT
        if math.hypot(vp_pos.x() - vp_rect.right(), vp_pos.y() - cy) <= 9.0:
            return self.HANDLE_SIDE_RIGHT
        if vp_rect.contains(QPointF(vp_pos)):
            return self.HANDLE_BODY
        return self.HANDLE_NONE

    def get_selection_handle_at(self, vp_pos: QPoint) -> tuple[int, Optional[AnnotationItem]]:
        target = self._selected_item
        if not target or not target.visible or target.locked:
            return (self.HANDLE_NONE, None)
        rect = self.get_image_display_rect()
        if not rect.isValid() or self._current_image.isNull() or self._current_image.width() <= 0 or self._current_image.height() <= 0:
            return (self.HANDLE_NONE, None)
        scale_x = rect.width() / self._current_image.width()
        scale_y = rect.height() / self._current_image.height()
        b_rect = target.get_bounding_rect()
        if not b_rect.isValid():
            return (self.HANDLE_NONE, None)

        center_x = rect.x() + b_rect.center().x() * scale_x
        center_y = rect.y() + b_rect.center().y() * scale_y
        vp_w = max(16.0, b_rect.width() * scale_x)
        vp_h = max(16.0, b_rect.height() * scale_y)
        local_box = QRectF(-vp_w / 2.0 - 4.0, -vp_h / 2.0 - 4.0, vp_w + 8.0, vp_h + 8.0)

        dx = vp_pos.x() - center_x
        dy = vp_pos.y() - center_y
        rad = math.radians(-target.rotation)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        lx = dx * cos_a - dy * sin_a
        ly = dx * sin_a + dy * cos_a

        if math.hypot(lx, ly - (local_box.top() - 24.0)) <= 12.0:
            return (self.HANDLE_ROTATE, target)
        if math.hypot(lx - local_box.left(), ly - local_box.top()) <= 10.0:
            return (self.HANDLE_CORNER_TL, target)
        if math.hypot(lx - local_box.right(), ly - local_box.top()) <= 10.0:
            return (self.HANDLE_CORNER_TR, target)
        if math.hypot(lx - local_box.right(), ly - local_box.bottom()) <= 10.0:
            return (self.HANDLE_CORNER_BR, target)
        if math.hypot(lx - local_box.left(), ly - local_box.bottom()) <= 10.0:
            return (self.HANDLE_CORNER_BL, target)
        if math.hypot(lx, ly - local_box.top()) <= 9.0:
            return (self.HANDLE_SIDE_TOP, target)
        if math.hypot(lx, ly - local_box.bottom()) <= 9.0:
            return (self.HANDLE_SIDE_BOTTOM, target)
        if math.hypot(lx - local_box.left(), ly) <= 9.0:
            return (self.HANDLE_SIDE_LEFT, target)
        if math.hypot(lx - local_box.right(), ly) <= 9.0:
            return (self.HANDLE_SIDE_RIGHT, target)

        margin = 8.0
        if abs(ly - local_box.top()) <= margin and (local_box.left() - margin <= lx <= local_box.right() + margin):
            return (self.HANDLE_EDGE_TOP, target)
        if abs(ly - local_box.bottom()) <= margin and (local_box.left() - margin <= lx <= local_box.right() + margin):
            return (self.HANDLE_EDGE_BOTTOM, target)
        if abs(lx - local_box.left()) <= margin and (local_box.top() - margin <= ly <= local_box.bottom() + margin):
            return (self.HANDLE_EDGE_LEFT, target)
        if abs(lx - local_box.right()) <= margin and (local_box.top() - margin <= ly <= local_box.bottom() + margin):
            return (self.HANDLE_EDGE_RIGHT, target)
        if local_box.contains(lx, ly):
            return (self.HANDLE_BODY, target)
        return (self.HANDLE_NONE, None)

    def _on_neon_tick(self, _phase: float) -> None:
        try:
            if self.isVisible():
                self.update()
        except RuntimeError:
            pass

    # -- Painting --------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        phase = self._cyber_clock.phase if self._cyber_clock is not None else 0.0
        neon_on = self._cyber_clock.is_enabled if self._cyber_clock is not None else False
        is_light = self._theme_mode == "light"
        w, h = float(self.width()), float(self.height())

        # 0. Clean Neutral Studio Backdrop (Refined Dark/Light)
        bg_col = QColor("#e2e8f0") if is_light else QColor("#0b0f1c")
        painter.fillRect(self.rect(), bg_col)

        # Toggleable Blueprint Grid (OFF by default, viewport-only — never baked into image)
        if self._show_grid:
            grid_step = 28
            grid_col = QColor(15, 23, 42, 22) if is_light else QColor(148, 163, 184, 24)
            painter.setPen(QPen(grid_col, 1.0))
            for gx in range(0, self.width(), grid_step):
                painter.drawLine(gx, 0, gx, self.height())
            for gy in range(0, self.height(), grid_step):
                painter.drawLine(0, gy, self.width(), gy)

        # Subtle studio outer border
        rim_col = QColor("#cbd5e1") if is_light else QColor("#1e293b")
        painter.setPen(QPen(rim_col, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0)), 6.0, 6.0)

        rect = self.get_image_display_rect()
        if not rect.isValid() or self._current_image.isNull():
            painter.end()
            return

        # Drop shadow & crisp frame around screenshot
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(15, 23, 42, 42 if is_light else 110))
        painter.drawRect(rect.adjusted(3, 4, 5, 6))
        painter.restore()

        painter.drawImage(rect, self._current_image)

        border_col = QColor("#94a3b8") if is_light else (
            sample_cyber_rainbow(phase + 0.5, 130) if neon_on else QColor("#334155")
        )
        painter.setPen(QPen(border_col, 1.2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)

        scale_x = rect.width() / max(1, self._current_image.width())
        scale_y = rect.height() / max(1, self._current_image.height())

        # Selection outlines & handles
        if self._selected_items and self._active_tool != self.TOOL_CROP:
            accent = QColor("#7c3aed") if is_light else (
                sample_cyber_rainbow(phase + 0.55, 240) if neon_on else QColor("#38bdf8")
            )
            for item in self._selected_items:
                if not item.visible:
                    continue
                b_rect = item.get_bounding_rect()
                center_x = rect.x() + b_rect.center().x() * scale_x
                center_y = rect.y() + b_rect.center().y() * scale_y
                vp_w = max(16.0, b_rect.width() * scale_x)
                vp_h = max(16.0, b_rect.height() * scale_y)
                local_box = QRectF(-vp_w / 2.0 - 4.0, -vp_h / 2.0 - 4.0, vp_w + 8.0, vp_h + 8.0)

                painter.save()
                painter.translate(center_x, center_y)
                painter.rotate(item.rotation)
                painter.setPen(QPen(accent, 1.8, Qt.DashLine))
                painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 22))
                painter.drawRect(local_box)

                if item is self._selected_item and len(self._selected_items) == 1:
                    stem_top = local_box.top() - 24.0
                    painter.setPen(QPen(accent, 1.6, Qt.SolidLine))
                    painter.drawLine(QPointF(0.0, local_box.top()), QPointF(0.0, stem_top))
                    orb = QRadialGradient(QPointF(0.0, stem_top), 6.5)
                    orb.setColorAt(0.0, QColor("#ffffff"))
                    orb.setColorAt(1.0, accent)
                    painter.setBrush(QBrush(orb))
                    painter.setPen(QPen(QColor("#ffffff"), 1.2))
                    painter.drawEllipse(QPointF(0.0, stem_top), 5.5, 5.5)

                    painter.setBrush(QColor("#ffffff") if is_light else QColor("#0f172a"))
                    painter.setPen(QPen(accent, 1.8))
                    for hx, hy in (
                        (local_box.left(), local_box.top()),
                        (local_box.right(), local_box.top()),
                        (local_box.left(), local_box.bottom()),
                        (local_box.right(), local_box.bottom()),
                    ):
                        painter.drawRoundedRect(QRectF(hx - 4.0, hy - 4.0, 8.0, 8.0), 2.0, 2.0)
                    for hx, hy in (
                        (0.0, local_box.top()),
                        (0.0, local_box.bottom()),
                        (local_box.left(), 0.0),
                        (local_box.right(), 0.0),
                    ):
                        painter.drawRoundedRect(QRectF(hx - 3.5, hy - 3.5, 7.0, 7.0), 2.0, 2.0)
                painter.restore()

                if (self._is_rotating or self._is_resizing) and item is self._selected_item:
                    if self._is_rotating:
                        badge_text = f"⟳ {int(round(item.rotation)) % 360}°" + (" (15°)" if self._shift_pressed else "")
                    else:
                        badge_text = f"📐 {b_rect.width()} × {b_rect.height()} px"
                    self._paint_badge(painter, center_x, center_y - vp_h / 2.0 - 52.0, badge_text, accent)

        # Rubber-band marquee preview
        if self._action_mode == self.ACTION_MARQUEE and self._marquee_start and self._marquee_current:
            mq = QRect(self._marquee_start, self._marquee_current).normalized()
            painter.setPen(QPen(QColor("#38bdf8"), 1.5, Qt.DashLine))
            painter.setBrush(QColor(56, 189, 248, 38))
            painter.drawRect(mq)

        # Crop overlay & guides
        if self._active_tool == self.TOOL_CROP and self._crop_draft_rect is not None:
            vp_crop = QRectF(self.image_rect_to_viewport(self._crop_draft_rect))
            outer = QPainterPath()
            outer.addRect(QRectF(self.rect()))
            inner = QPainterPath()
            inner.addRect(vp_crop)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 128))
            painter.drawPath(outer.subtracted(inner))

            painter.setPen(QPen(QColor("#38bdf8"), 2.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(vp_crop)

            # Rule-of-thirds guides
            painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0, Qt.DashLine))
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                tx = vp_crop.left() + vp_crop.width() * frac
                ty = vp_crop.top() + vp_crop.height() * frac
                painter.drawLine(QPointF(tx, vp_crop.top()), QPointF(tx, vp_crop.bottom()))
                painter.drawLine(QPointF(vp_crop.left(), ty), QPointF(vp_crop.right(), ty))

            # 8 crop handles
            painter.setBrush(QColor("#ffffff"))
            painter.setPen(QPen(QColor("#0284c7"), 1.8))
            for hx, hy in (
                (vp_crop.left(), vp_crop.top()),
                (vp_crop.right(), vp_crop.top()),
                (vp_crop.left(), vp_crop.bottom()),
                (vp_crop.right(), vp_crop.bottom()),
                (vp_crop.center().x(), vp_crop.top()),
                (vp_crop.center().x(), vp_crop.bottom()),
                (vp_crop.left(), vp_crop.center().y()),
                (vp_crop.right(), vp_crop.center().y()),
            ):
                painter.drawRect(QRectF(hx - 4.5, hy - 4.5, 9.0, 9.0))

            cr_n = self._crop_draft_rect.normalized()
            self._paint_badge(
                painter,
                vp_crop.center().x(),
                max(20.0, vp_crop.top() - 22.0),
                f"✂️ {cr_n.width()} × {cr_n.height()} px",
                QColor("#38bdf8"),
            )

        # Live draw preview overlay
        if self._is_drawing and self._drag_start and self._drag_current:
            self._paint_draw_preview(painter, rect, scale_x, scale_y)

        painter.end()

    def _paint_badge(self, painter: QPainter, cx: float, cy: float, text: str, border_col: QColor) -> None:
        painter.save()
        painter.setFont(QFont("Segoe UI", 9, QFont.Bold))
        fm = QFontMetrics(painter.font())
        tw = fm.horizontalAdvance(text) + 16
        th = fm.height() + 8
        br = QRectF(cx - tw / 2.0, cy - th / 2.0, tw, th)
        painter.setBrush(QColor(15, 23, 42, 230))
        painter.setPen(QPen(border_col, 1.4))
        painter.drawRoundedRect(br, 5.0, 5.0)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(br, Qt.AlignCenter, text)
        painter.restore()

    def _paint_draw_preview(self, painter: QPainter, rect: QRect, scale_x: float, scale_y: float) -> None:
        vp_start = QPoint(int(rect.x() + self._drag_start.x() * scale_x), int(rect.y() + self._drag_start.y() * scale_y))
        vp_curr = QPoint(int(rect.x() + self._drag_current.x() * scale_x), int(rect.y() + self._drag_current.y() * scale_y))
        pr = QRect(vp_start, vp_curr).normalized()
        stroke_px = max(1, int(self._stroke_width * scale_x))
        pen_style = Qt.DashLine if self._stroke_style == "dashed" else Qt.SolidLine

        painter.save()
        painter.setOpacity(self._opacity)

        if self._active_tool == self.TOOL_HIGHLIGHTER and self._freehand_points:
            hl_col = QColor(self._current_color)
            hl_col.setAlpha(95)
            hl_w = max(6, int(max(14, self._stroke_width * 4) * scale_x))
            vp_path = QPainterPath()
            p0 = self._freehand_points[0]
            vp_path.moveTo(rect.x() + p0.x() * scale_x, rect.y() + p0.y() * scale_y)
            for pt in self._freehand_points[1:]:
                vp_path.lineTo(rect.x() + pt.x() * scale_x, rect.y() + pt.y() * scale_y)
            if len(self._freehand_points) == 1:
                vp_path.lineTo(rect.x() + p0.x() * scale_x + 0.1, rect.y() + p0.y() * scale_y)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(hl_col, hl_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(vp_path)
        elif self._active_tool == self.TOOL_LINE:
            painter.setPen(QPen(self._current_color, stroke_px, pen_style, Qt.RoundCap, Qt.RoundJoin))
            painter.drawLine(vp_start, vp_curr)
        elif self._active_tool == self.TOOL_ARROW:
            tmp = AnnotationItem(
                AnnotationItem.TYPE_ARROW,
                self._current_color,
                stroke_width=max(1, stroke_px),
                points=[vp_start, vp_curr],
                arrow_style=self._arrow_style,
                stroke_style=self._stroke_style,
            )
            tmp.render(painter)
        elif self._active_tool in (self.TOOL_RECTANGLE, self.TOOL_CIRCLE):
            brush = (
                QColor(self._current_color)
                if self._fill_mode == "solid"
                else (
                    QColor(self._current_color.red(), self._current_color.green(), self._current_color.blue(), 72)
                    if self._fill_mode == "translucent"
                    else Qt.NoBrush
                )
            )
            painter.setBrush(brush)
            painter.setPen(QPen(self._current_color, stroke_px, pen_style))
            if self._active_tool == self.TOOL_RECTANGLE:
                if self._corner_radius > 0:
                    painter.drawRoundedRect(pr, self._corner_radius * scale_x, self._corner_radius * scale_y)
                else:
                    painter.drawRect(pr)
            else:
                painter.drawEllipse(pr)
        elif self._active_tool == self.TOOL_REDACT:
            painter.setPen(QPen(QColor("#f59e0b"), 1.6, Qt.DashLine))
            painter.setBrush(QColor(245, 158, 11, 45))
            painter.drawRect(pr)
            self._paint_badge(painter, pr.center().x(), max(16.0, pr.top() - 14.0), f"🕶️ {self._redact_mode.title()}", QColor("#f59e0b"))
        elif self._active_tool == self.TOOL_SPOTLIGHT:
            painter.setPen(QPen(QColor("#38bdf8"), 2.0, Qt.DashLine))
            painter.setBrush(QColor(56, 189, 248, 35))
            if self._spotlight_shape == "ellipse":
                painter.drawEllipse(pr)
            else:
                painter.drawRect(pr)
        elif self._active_tool == self.TOOL_TEXT:
            painter.setPen(QPen(self._current_color, 1.8, Qt.DashLine))
            painter.setBrush(QColor(self._current_color.red(), self._current_color.green(), self._current_color.blue(), 30))
            painter.drawRect(pr)
            painter.setPen(self._current_color)
            painter.setFont(QFont("Consolas" if self._font_family == "mono" else "Arial", max(9, int(self._font_size * scale_x)), QFont.Bold))
            painter.drawText(pr.adjusted(4, 4, -4, -4), Qt.AlignLeft | Qt.AlignTop, "Text…")
        painter.restore()

    # -- Mouse & Wheel Handlers ------------------------------------------------
    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            anchor = event.position() if hasattr(event, "position") else QPointF(event.pos())
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_in(anchor_vp=anchor)
            elif delta < 0:
                self.zoom_out(anchor_vp=anchor)
            event.accept()
        elif self._zoom_factor > 1.0:
            self._pan_offset += QPoint(event.angleDelta().x() // 8, event.angleDelta().y() // 8)
            self.update()
            event.accept()
        else:
            super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()

        # Clicking outside inline text overlay commits it
        if self._inline_editor is not None and not self._inline_editor.geometry().contains(pos):
            self.commit_inline_text()

        # Pan via Middle-click, Right-click, or Space+Left-click
        if event.button() in (Qt.MiddleButton, Qt.RightButton) or (event.button() == Qt.LeftButton and self._space_held):
            self._action_mode = self.ACTION_PAN
            self._is_panning = True
            self._pan_start = pos - self._pan_offset
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return

        if event.button() != Qt.LeftButton:
            return

        # Eyedropper samples exact color from rendered screenshot and restores previous tool
        if self._active_tool == self.TOOL_EYEDROPPER:
            pt = self.viewport_to_image_coords(pos)
            if pt is not None and not self._current_image.isNull():
                sampled = self._current_image.pixelColor(pt)
                self._current_color = QColor(sampled)
                self.color_sampled.emit(sampled)
                self.toast_requested.emit(f"Sampled {sampled.name(QColor.HexRgb)}")
                self.set_tool(self._prev_tool or self.TOOL_SELECT)
            event.accept()
            return

        # Interactive Crop mode
        if self._active_tool == self.TOOL_CROP:
            pt_u = self.viewport_to_image_coords_unclamped(pos)
            if pt_u is None:
                return
            if self._crop_draft_rect is not None:
                vp_crop = QRectF(self.image_rect_to_viewport(self._crop_draft_rect))
                h = self._hit_test_rect_handles(pos, vp_crop, allow_rotate=False)
                self._crop_handle = h
                self._crop_drag_start = pt_u
                self._crop_initial_rect = QRect(self._crop_draft_rect.normalized())
                self._action_mode = self.ACTION_CROP_DRAG
            event.accept()
            return

        clamped_pt = self.viewport_to_image_coords(pos, clamp=True)
        shift_held = bool(event.modifiers() & Qt.ShiftModifier)

        # In SELECT mode: check active handles, item hit-testing, or marquee start
        if self._active_tool == self.TOOL_SELECT:
            if len(self._selected_items) == 1:
                handle, item = self.get_selection_handle_at(pos)
                if item and handle != self.HANDLE_NONE and clamped_pt is not None:
                    if handle == self.HANDLE_ROTATE:
                        self._save_undo_state()
                        self._action_mode = self.ACTION_ROTATE
                        self._is_rotating = True
                        rect = self.get_image_display_rect()
                        sx = rect.width() / self._current_image.width()
                        sy = rect.height() / self._current_image.height()
                        br = item.get_bounding_rect()
                        cx = rect.x() + br.center().x() * sx
                        cy = rect.y() + br.center().y() * sy
                        self._rotate_start_angle = math.degrees(math.atan2(pos.y() - cy, pos.x() - cx))
                        self._rotate_initial_angle = item.rotation
                        self.setCursor(self._cursor_for_handle(handle))
                        event.accept()
                        return
                    if handle in self.RESIZE_HANDLES:
                        self._save_undo_state()
                        self._action_mode = self.ACTION_RESIZE
                        self._is_resizing = True
                        self._resize_handle = handle
                        self._resize_initial_item = item.clone()
                        self._resize_initial_rect = QRect(item.get_bounding_rect())
                        self._resize_initial_pos = clamped_pt
                        self._resize_initial_center = QPointF(self._resize_initial_rect.center())
                        self.setCursor(self._cursor_for_handle(handle))
                        event.accept()
                        return
                    if handle in (
                        self.HANDLE_EDGE_TOP,
                        self.HANDLE_EDGE_BOTTOM,
                        self.HANDLE_EDGE_LEFT,
                        self.HANDLE_EDGE_RIGHT,
                        self.HANDLE_BODY,
                    ):
                        self._save_undo_state()
                        self._action_mode = self.ACTION_MOVE
                        self._is_moving_item = True
                        self._move_item_start = clamped_pt
                        self._move_item_prev = clamped_pt
                        self.setCursor(Qt.SizeAllCursor)
                        event.accept()
                        return

            img_pt = self.viewport_to_image_coords(pos)
            if img_pt is not None:
                # Clicking inside an already multi-selected item moves the whole group
                if not shift_held and len(self._selected_items) > 1 and any(it.contains_point(img_pt) for it in self._selected_items):
                    self._save_undo_state()
                    self._action_mode = self.ACTION_MOVE
                    self._is_moving_item = True
                    self._move_item_start = img_pt
                    self._move_item_prev = img_pt
                    self.setCursor(Qt.SizeAllCursor)
                    event.accept()
                    return
                hit = self.select_item_at(img_pt, toggle=shift_held)
                if hit is not None and not shift_held:
                    self._save_undo_state()
                    self._action_mode = self.ACTION_MOVE
                    self._is_moving_item = True
                    self._move_item_start = img_pt
                    self._move_item_prev = img_pt
                    self.setCursor(Qt.SizeAllCursor)
                    event.accept()
                    return
                if hit is None:
                    self._action_mode = self.ACTION_MARQUEE
                    self._marquee_start = pos
                    self._marquee_current = pos
                    event.accept()
                    return
            return

        # Drawing tools ALWAYS draw freely over existing shapes (never drag background items)
        img_pt = self.viewport_to_image_coords(pos)
        if img_pt is None:
            return

        # Step badge places immediately on click
        if self._active_tool == self.TOOL_STEP:
            self._save_undo_state()
            sz = max(28, min(64, 24 + self._stroke_width * 3))
            item = AnnotationItem(
                AnnotationItem.TYPE_STEP,
                self._current_color,
                stroke_width=self._stroke_width,
                rect=QRect(img_pt.x() - sz // 2, img_pt.y() - sz // 2, sz, sz),
                step_number=self._next_step_number,
                opacity=self._opacity,
            )
            self._next_step_number += 1
            self._items.append(item)
            self._selected_items = [item]
            self._was_annotated = True
            self._regenerate_current_image()
            self.selection_changed.emit()
            self.items_changed.emit()
            self._emit_dirty()
            self.update()
            event.accept()
            return

        self._selected_items = []
        self.selection_changed.emit()
        self._save_undo_state()
        self._action_mode = self.ACTION_DRAW
        self._is_drawing = True
        self._drag_start = img_pt
        self._drag_current = img_pt
        self._freehand_points = [img_pt]
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        self._shift_pressed = bool(event.modifiers() & Qt.ShiftModifier)

        hov_pt = self.viewport_to_image_coords(pos)
        if hov_pt is not None:
            self.cursor_image_pos_changed.emit(hov_pt.x(), hov_pt.y())

        if self._action_mode == self.ACTION_PAN and self._is_panning:
            self._pan_offset = pos - self._pan_start
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_MARQUEE and self._marquee_start is not None:
            self._marquee_current = pos
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_CROP_DRAG and self._crop_draft_rect is not None:
            pt_u = self.viewport_to_image_coords_unclamped(pos)
            if pt_u is not None:
                dx = pt_u.x() - self._crop_drag_start.x()
                dy = pt_u.y() - self._crop_drag_start.y()
                r = QRect(self._crop_initial_rect)
                left, top, right, bottom = r.left(), r.top(), r.left() + r.width(), r.top() + r.height()
                if self._crop_handle == self.HANDLE_BODY:
                    r.translate(dx, dy)
                elif self._crop_handle == self.HANDLE_NONE:
                    r = QRect(self._crop_drag_start, pt_u).normalized()
                else:
                    if self._crop_handle in (self.HANDLE_CORNER_TL, self.HANDLE_CORNER_BL, self.HANDLE_SIDE_LEFT):
                        left = min(right - 16, left + dx)
                    if self._crop_handle in (self.HANDLE_CORNER_TR, self.HANDLE_CORNER_BR, self.HANDLE_SIDE_RIGHT):
                        right = max(left + 16, right + dx)
                    if self._crop_handle in (self.HANDLE_CORNER_TL, self.HANDLE_CORNER_TR, self.HANDLE_SIDE_TOP):
                        top = min(bottom - 16, top + dy)
                    if self._crop_handle in (self.HANDLE_CORNER_BL, self.HANDLE_CORNER_BR, self.HANDLE_SIDE_BOTTOM):
                        bottom = max(top + 16, bottom + dy)
                    r = QRect(left, top, right - left, bottom - top)
                ratio = self.ASPECT_RATIOS.get(self._crop_aspect_key)
                if ratio is not None and self._crop_handle != self.HANDLE_BODY:
                    nw = max(16, r.width())
                    nh = max(16, int(round(nw / ratio)))
                    r.setHeight(nh)
                self._crop_draft_rect = r
                self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_ROTATE and self._selected_item:
            rect = self.get_image_display_rect()
            if rect.isValid() and not self._current_image.isNull():
                sx = rect.width() / self._current_image.width()
                sy = rect.height() / self._current_image.height()
                br = self._selected_item.get_bounding_rect()
                cx = rect.x() + br.center().x() * sx
                cy = rect.y() + br.center().y() * sy
                curr_angle = math.degrees(math.atan2(pos.y() - cy, pos.x() - cx))
                new_angle = (self._rotate_initial_angle + (curr_angle - self._rotate_start_angle)) % 360.0
                if self._shift_pressed:
                    new_angle = round(new_angle / 15.0) * 15.0
                self._selected_item.rotation = new_angle
                self._regenerate_current_image()
                self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_RESIZE and self._selected_item and self._resize_initial_item:
            img_pt = self.viewport_to_image_coords(pos, clamp=True)
            if img_pt:
                center = self._resize_initial_center
                rot = self._selected_item.rotation
                p_curr = self._unrotate_pt(img_pt, center, rot)
                p_start = self._unrotate_pt(self._resize_initial_pos, center, rot)
                dx = int(round(p_curr.x() - p_start.x()))
                dy = int(round(p_curr.y() - p_start.y()))
                ir = self._resize_initial_rect
                left, top, right, bottom = ir.left(), ir.top(), ir.left() + ir.width(), ir.top() + ir.height()
                min_s = 16
                if self._resize_handle in (self.HANDLE_CORNER_TL, self.HANDLE_CORNER_BL, self.HANDLE_SIDE_LEFT):
                    left = min(right - min_s, left + dx)
                if self._resize_handle in (self.HANDLE_CORNER_TR, self.HANDLE_CORNER_BR, self.HANDLE_SIDE_RIGHT):
                    right = max(left + min_s, right + dx)
                if self._resize_handle in (self.HANDLE_CORNER_TL, self.HANDLE_CORNER_TR, self.HANDLE_SIDE_TOP):
                    top = min(bottom - min_s, top + dy)
                if self._resize_handle in (self.HANDLE_CORNER_BL, self.HANDLE_CORNER_BR, self.HANDLE_SIDE_BOTTOM):
                    bottom = max(top + min_s, bottom + dy)
                self._selected_item.resize_to_bounding_rect(
                    QRect(left, top, right - left, bottom - top),
                    self._resize_initial_item,
                )
                self._was_annotated = True
                self._regenerate_current_image()
                self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_MOVE and self._selected_items:
            img_pt = self.viewport_to_image_coords(pos, clamp=True)
            if img_pt:
                dx = img_pt.x() - self._move_item_prev.x()
                dy = img_pt.y() - self._move_item_prev.y()
                if dx or dy:
                    for it in self._selected_items:
                        if not it.locked:
                            it.translate(dx, dy)
                    self._move_item_prev = img_pt
                    self._regenerate_current_image()
                    self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_DRAW and self._is_drawing:
            img_pt = self.viewport_to_image_coords(pos, clamp=True)
            if img_pt and self._drag_start:
                if self._active_tool in (self.TOOL_LINE, self.TOOL_ARROW) and self._shift_pressed:
                    self._drag_current = self.snap_to_straight_line(self._drag_start, img_pt)
                elif self._active_tool in (self.TOOL_RECTANGLE, self.TOOL_CIRCLE, self.TOOL_SPOTLIGHT) and self._shift_pressed:
                    self._drag_current = self.constrain_square(self._drag_start, img_pt)
                else:
                    self._drag_current = img_pt

                if self._active_tool == self.TOOL_PEN:
                    prev_pt = self._freehand_points[-1]
                    painter = QPainter(self._current_image)
                    painter.setRenderHint(QPainter.Antialiasing)
                    painter.setOpacity(self._opacity)
                    painter.setPen(QPen(self._current_color, self._stroke_width, Qt.DashLine if self._stroke_style == "dashed" else Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    painter.drawLine(prev_pt, img_pt)
                    painter.end()
                    self._freehand_points.append(img_pt)
                    self._was_annotated = True
                elif self._active_tool == self.TOOL_HIGHLIGHTER:
                    if self._shift_pressed:
                        self._freehand_points = [self._drag_start, self.snap_to_straight_line(self._drag_start, img_pt)]
                    else:
                        self._freehand_points.append(img_pt)
                    self._was_annotated = True
                self.update()
            return

        # Hover cursors
        if self._space_held:
            self.setCursor(Qt.OpenHandCursor)
            return
        if self._active_tool == self.TOOL_CROP and self._crop_draft_rect is not None:
            h = self._hit_test_rect_handles(pos, QRectF(self.image_rect_to_viewport(self._crop_draft_rect)), allow_rotate=False)
            self.setCursor(self._cursor_for_handle(h) if h != self.HANDLE_NONE else Qt.CrossCursor)
            return
        if self._active_tool == self.TOOL_SELECT:
            if len(self._selected_items) == 1:
                h, item = self.get_selection_handle_at(pos)
                if item and h != self.HANDLE_NONE:
                    self.setCursor(self._cursor_for_handle(h))
                    return
            if hov_pt and any(it.visible and not it.locked and it.contains_point(hov_pt) for it in self._items):
                self.setCursor(Qt.SizeAllCursor)
                return
        self._update_cursor()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._action_mode == self.ACTION_PAN:
            self._action_mode = self.ACTION_NONE
            self._is_panning = False
            self._update_cursor()
            event.accept()
            return

        if self._action_mode == self.ACTION_CROP_DRAG:
            self._action_mode = self.ACTION_NONE
            self._crop_handle = self.HANDLE_NONE
            if self._crop_draft_rect is not None:
                self._crop_draft_rect = self._crop_draft_rect.normalized()
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_MARQUEE:
            self._action_mode = self.ACTION_NONE
            if self._marquee_start and self._marquee_current:
                vp_mq = QRect(self._marquee_start, self._marquee_current).normalized()
                if vp_mq.width() > 4 or vp_mq.height() > 4:
                    selected = [
                        it for it in self._items
                        if it.visible and not it.locked and vp_mq.intersects(self.image_rect_to_viewport(it.get_bounding_rect()))
                    ]
                    self._selected_items = selected
                    self.selection_changed.emit()
            self._marquee_start = None
            self._marquee_current = None
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_ROTATE:
            self._action_mode = self.ACTION_NONE
            self._is_rotating = False
            if self._selected_item and abs(self._selected_item.rotation - self._rotate_initial_angle) < 0.01 and self._undo_stack:
                self._undo_stack.pop()
            else:
                self._was_annotated = True
                self._emit_dirty()
            self._regenerate_current_image()
            self._update_cursor()
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_RESIZE:
            self._action_mode = self.ACTION_NONE
            self._is_resizing = False
            if self._selected_item and self._selected_item.get_bounding_rect() == self._resize_initial_rect and self._undo_stack:
                self._undo_stack.pop()
            else:
                self._was_annotated = True
                self._emit_dirty()
            self._resize_initial_item = None
            self._regenerate_current_image()
            self._update_cursor()
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_MOVE:
            self._action_mode = self.ACTION_NONE
            self._is_moving_item = False
            if self._move_item_prev == self._move_item_start and self._undo_stack:
                self._undo_stack.pop()
            else:
                self._was_annotated = True
                self._emit_dirty()
            self._regenerate_current_image()
            self._update_cursor()
            self.update()
            event.accept()
            return

        if self._action_mode == self.ACTION_DRAW:
            self._action_mode = self.ACTION_NONE
            self._is_drawing = False
            created: Optional[AnnotationItem] = None
            pop_undo = False

            if self._active_tool == self.TOOL_TEXT and self._drag_start and self._drag_current:
                # Undo snapshot saved on press isn't needed until user commits text
                if self._undo_stack:
                    self._undo_stack.pop()
                shape_rect = QRect(self._drag_start, self._drag_current).normalized()
                if shape_rect.width() < 24 or shape_rect.height() < 20:
                    shape_rect = QRect(self._drag_start.x(), self._drag_start.y(), 240, max(44, self._font_size * 3))
                shape_rect = shape_rect.intersected(QRect(0, 0, self._current_image.width(), self._current_image.height()))
                self.open_inline_text_editor(shape_rect)

            elif self._active_tool == self.TOOL_PEN and len(self._freehand_points) >= 1:
                created = AnnotationItem(
                    AnnotationItem.TYPE_PEN,
                    self._current_color,
                    self._stroke_width,
                    points=self._freehand_points,
                    opacity=self._opacity,
                    stroke_style=self._stroke_style,
                )

            elif self._active_tool == self.TOOL_HIGHLIGHTER and len(self._freehand_points) >= 1:
                created = AnnotationItem(
                    AnnotationItem.TYPE_HIGHLIGHTER,
                    self._current_color,
                    self._stroke_width,
                    points=self._freehand_points,
                    opacity=self._opacity,
                )

            elif self._active_tool in (self.TOOL_LINE, self.TOOL_ARROW) and self._drag_start and self._drag_current:
                end_pt = self._drag_current
                if (event.modifiers() & Qt.ShiftModifier) or self._shift_pressed:
                    end_pt = self.snap_to_straight_line(self._drag_start, end_pt)
                if math.hypot(end_pt.x() - self._drag_start.x(), end_pt.y() - self._drag_start.y()) >= 3:
                    created = AnnotationItem(
                        AnnotationItem.TYPE_ARROW if self._active_tool == self.TOOL_ARROW else AnnotationItem.TYPE_LINE,
                        self._current_color,
                        self._stroke_width,
                        points=[self._drag_start, end_pt],
                        opacity=self._opacity,
                        stroke_style=self._stroke_style,
                        arrow_style=self._arrow_style,
                    )
                else:
                    pop_undo = True

            elif self._active_tool in (self.TOOL_RECTANGLE, self.TOOL_CIRCLE) and self._drag_start and self._drag_current:
                shape_rect = QRect(self._drag_start, self._drag_current).normalized()
                if shape_rect.width() > 2 or shape_rect.height() > 2:
                    created = AnnotationItem(
                        AnnotationItem.TYPE_RECTANGLE if self._active_tool == self.TOOL_RECTANGLE else AnnotationItem.TYPE_CIRCLE,
                        self._current_color,
                        self._stroke_width,
                        rect=shape_rect,
                        opacity=self._opacity,
                        fill_mode=self._fill_mode,
                        stroke_style=self._stroke_style,
                        corner_radius=self._corner_radius,
                    )
                else:
                    pop_undo = True

            elif self._active_tool == self.TOOL_REDACT and self._drag_start and self._drag_current:
                shape_rect = QRect(self._drag_start, self._drag_current).normalized()
                if shape_rect.width() > 4 and shape_rect.height() > 4:
                    col = QColor("#000000") if self._redact_mode == "blackout" and self._current_color == QColor("#ff3b30") else QColor(self._current_color)
                    created = AnnotationItem(
                        AnnotationItem.TYPE_REDACT,
                        col,
                        stroke_width=1,
                        rect=shape_rect,
                        redact_mode=self._redact_mode,
                        redact_strength=self._redact_strength,
                        opacity=self._opacity,
                    )
                else:
                    pop_undo = True

            elif self._active_tool == self.TOOL_SPOTLIGHT and self._drag_start and self._drag_current:
                shape_rect = QRect(self._drag_start, self._drag_current).normalized()
                if shape_rect.width() > 6 and shape_rect.height() > 6:
                    created = AnnotationItem(
                        AnnotationItem.TYPE_SPOTLIGHT,
                        self._current_color,
                        stroke_width=max(2, self._stroke_width),
                        rect=shape_rect,
                        spotlight_shape=self._spotlight_shape,
                        spotlight_dim=self._spotlight_dim,
                        corner_radius=self._corner_radius,
                        opacity=self._opacity,
                    )
                else:
                    pop_undo = True

            if pop_undo and self._undo_stack:
                self._undo_stack.pop()
            if created is not None:
                self._items.append(created)
                self._selected_items = [created]
                self._was_annotated = True
                self._regenerate_current_image()
                self.selection_changed.emit()
                self.items_changed.emit()
                self._emit_dirty()
                if self._active_tool in self.AUTO_SELECT_TOOLS:
                    self.set_tool(self.TOOL_SELECT)

            self._drag_start = None
            self._drag_current = None
            self._freehand_points.clear()
            self._update_cursor()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            img_pt = self.viewport_to_image_coords(pos)
            if img_pt:
                for item in reversed(self._items):
                    if item.visible and not item.locked and item.contains_point(img_pt):
                        self._selected_items = [item]
                        self.selection_changed.emit()
                        if item.item_type == AnnotationItem.TYPE_TEXT:
                            self.open_inline_text_editor(item.rect, editing_item=item)
                        self.update()
                        event.accept()
                        return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        if self.is_inline_text_active():
            super().keyPressEvent(event)
            return

        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self._update_cursor()
            event.accept()
            return

        if self._active_tool == self.TOOL_CROP:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.apply_crop()
                event.accept()
                return
            if event.key() == Qt.Key_Escape:
                self.cancel_crop()
                event.accept()
                return

        if not self._selected_items and self._items and event.key() in (
            Qt.Key_BracketLeft,
            Qt.Key_BracketRight,
            Qt.Key_Left,
            Qt.Key_Right,
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Delete,
            Qt.Key_Backspace,
        ):
            top = next((it for it in reversed(self._items) if it.visible and not it.locked), None)
            if top is not None:
                self._selected_items = [top]
                self.selection_changed.emit()
                self.update()

        if self._selected_items:
            if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                self.delete_selected_item()
                event.accept()
                return
            if event.key() == Qt.Key_BracketLeft and not (event.modifiers() & Qt.ControlModifier):
                self.rotate_selected_item(-15.0)
                event.accept()
                return
            if event.key() == Qt.Key_BracketRight and not (event.modifiers() & Qt.ControlModifier):
                self.rotate_selected_item(15.0)
                event.accept()
                return

            step = 10 if event.modifiers() & Qt.ShiftModifier else 1
            dx, dy = 0, 0
            if event.key() == Qt.Key_Left:
                dx = -step
            elif event.key() == Qt.Key_Right:
                dx = step
            elif event.key() == Qt.Key_Up:
                dy = -step
            elif event.key() == Qt.Key_Down:
                dy = step
            if dx or dy:
                self.move_selected_item(dx, dy)
                event.accept()
                return

            if event.key() == Qt.Key_Escape:
                self._selected_items = []
                self.selection_changed.emit()
                self.update()
                event.accept()
                return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._update_cursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    # -- Programmatic Text Helpers (backward compatible) -----------------------
    def add_text_in_rect(
        self,
        rect: QRect,
        text: str,
        font_size: Optional[int] = None,
        draw_border: bool = False,
        *,
        font_family: Optional[str] = None,
        text_bold: Optional[bool] = None,
        text_shadow: Optional[bool] = None,
        text_bg_fill: Optional[bool] = None,
    ) -> None:
        if not text.strip():
            return
        self._save_undo_state()
        item = AnnotationItem(
            item_type=AnnotationItem.TYPE_TEXT,
            color=self._current_color,
            stroke_width=self._stroke_width,
            rect=rect,
            text=text.strip(),
            font_size=font_size if font_size is not None else self._font_size,
            draw_border=draw_border,
            opacity=self._opacity,
            font_family=font_family if font_family is not None else self._font_family,
            text_bold=text_bold if text_bold is not None else self._text_bold,
            text_shadow=text_shadow if text_shadow is not None else self._text_shadow,
            text_bg_fill=text_bg_fill if text_bg_fill is not None else self._text_bg_fill,
        )
        self._items.append(item)
        self._selected_items = [item]
        self._was_annotated = True
        self._regenerate_current_image()
        self.set_tool(self.TOOL_SELECT)
        self.selection_changed.emit()
        self.items_changed.emit()
        self._emit_dirty()
        self.update()

    def add_text_at(self, img_pt: QPoint, text: str) -> None:
        if not text.strip():
            return
        rect = QRect(img_pt.x(), img_pt.y(), 300, max(60, self._font_size * 3))
        self.add_text_in_rect(rect, text, self._font_size, draw_border=False)
