"""Modal Cyber Neon Studio Image Editor dialog for non-destructive annotation, crop, layers, and resizing."""

from __future__ import annotations

from typing import Any, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.image_editor_prefs import ImageEditorPrefs
from src.core.iridescent_fx import (
    VisualEffectsConfig,
    get_fx_multipliers,
    sanitize_visual_effects_config,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome, pick_cyber_color
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.neon_scrollbar import get_global_visual_effects_config
from src.ui.components.panel_transition import animate_dialog_show
from src.ui.dialogs.image_editor_canvas import ImageAnnotationCanvas
from src.ui.dialogs.image_editor_cyber_fx import (
    CyberGlassBackdropController,
    CyberNeonClock,
    CyberNeonLine,
    CyberNeonSplitter,
    CyberRainbowBorderFrame,
    NeonRainbowEdgeBar,
    _paint_cyber_rainbow_frame,
    apply_cyber_click_shine,
    install_cyber_input_halos,
    style_cyber_button,
)
from src.ui.dialogs.image_editor_items import AnnotationItem
from src.ui.dialogs.image_editor_layers import LayersPanelWidget

__all__ = [
    "AnnotationItem",
    "ImageAnnotationCanvas",
    "TextAnnotationDialog",
    "ResizeImageDialog",
    "ImageEditorDialog",
]


class DoubleClickableFrame(QFrame):
    """Refined glass toolbar frame emitting double_clicked on empty-area double-clicks."""

    double_clicked = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        cyber_clock: Optional[CyberNeonClock] = None,
    ) -> None:
        super().__init__(parent)
        self._cyber_clock = cyber_clock
        self._theme_mode = "dark"
        if self._cyber_clock is not None:
            self._cyber_clock.tick.connect(self._on_neon_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self.update()

    def _on_neon_tick(self, _phase: float) -> None:
        try:
            if self.isVisible():
                self.update()
        except RuntimeError:
            pass

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._cyber_clock is not None and self._cyber_clock.is_enabled:
            _paint_cyber_rainbow_frame(
                self,
                self._cyber_clock.phase,
                radius=8.0,
                phase_offset=0.0,
                bg_top="#12172b",
                bg_bottom="#0b0f1e",
                corner_ticks=False,
                theme_mode=self._theme_mode,
            )
            return
        if self._cyber_clock is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            is_light = self._theme_mode == "light"
            p.setBrush(QColor("#f8fafc") if is_light else QColor("#0e1324"))
            p.setPen(QColor("#cbd5e1") if is_light else QColor("#26304d"))
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
            p.end()
            return
        super().paintEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class TextAnnotationDialog(QDialog):
    """Backward-compatible dialog allowing text entry, font size, and border options."""

    def __init__(
        self,
        rect: QRect,
        font_size: int = 18,
        color: QColor = QColor("#ff3b30"),
        parent: Optional[QWidget] = None,
        visual_effects_config: Optional[VisualEffectsConfig] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Add Text to Image")
        self.resize(420, 290)
        self.setModal(True)
        fx_cfg = sanitize_visual_effects_config(
            visual_effects_config if visual_effects_config is not None else get_global_visual_effects_config()
        )
        mult = get_fx_multipliers(fx_cfg)
        self._fx_config = fx_cfg
        self._cyber_clock = CyberNeonClock(
            self,
            enabled=bool(fx_cfg.image_editor_neon_enabled),
            speed_scale=mult["phase_speed_scale"],
        )
        self._glass_backdrop = CyberGlassBackdropController(self, self._cyber_clock)
        self._shown_once = False
        self._setup_ui(rect, font_size, color)
        self.apply_visual_effects(fx_cfg)

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        sanitized = sanitize_visual_effects_config(config)
        mult = get_fx_multipliers(sanitized)
        self._fx_config = sanitized
        neon_on = bool(sanitized.image_editor_neon_enabled)
        self._cyber_clock.set_speed_scale(mult["phase_speed_scale"])
        self._cyber_clock.set_enabled(neon_on)
        self._glass_backdrop.apply_visual_effects(sanitized)
        for child in self.findChildren(QWidget):
            shine = getattr(child, "_cyber_click_shine", None)
            if shine is not None and hasattr(shine, "set_enabled"):
                shine.set_enabled(neon_on)
            for anim_attr in ("_glow_animator", "_input_glow_animator"):
                anim = getattr(child, anim_attr, None)
                if anim is not None and hasattr(anim, "apply_visual_effects"):
                    anim.apply_visual_effects(sanitized)
        self.apply_theme(sanitized.theme_mode)
        self.update()

    def apply_theme(self, theme_mode: str) -> None:
        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._glass_backdrop._theme_mode = mode
        for child in self.findChildren(QWidget):
            if hasattr(child, "set_theme_mode"):
                child.set_theme_mode(mode)
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        self._glass_backdrop.paint_backdrop(painter, self.rect())
        painter.end()

    def closeEvent(self, event) -> None:
        self._cyber_clock.stop()
        super().closeEvent(event)

    def hideEvent(self, event) -> None:
        self._cyber_clock.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            animate_dialog_show(self)

    def _setup_ui(self, rect: QRect, font_size: int, color: QColor) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(14, 12, 14, 0)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        hdr = QLabel("⚡ TEXT OVERLAY")
        hdr.setStyleSheet("font-weight: 800; font-size: 10.5pt; letter-spacing: 1.0px; color: #38bdf8;")
        top_row.addWidget(hdr)
        top_row.addStretch()

        self.btn_ok = QPushButton("OK")
        self.btn_ok.setToolTip("Apply Text Annotation (Ctrl+Enter)")
        self.btn_ok.clicked.connect(self.accept)
        style_cyber_button(self.btn_ok, "emerald", compact=True, radius=6)
        top_row.addWidget(self.btn_ok)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setToolTip("Cancel (Esc)")
        self.btn_cancel.clicked.connect(self.reject)
        style_cyber_button(self.btn_cancel, "crimson", compact=True, radius=6)
        top_row.addWidget(self.btn_cancel)
        layout.addLayout(top_row)

        info_lbl = QLabel(f"Text Box: <b>{rect.width()} × {rect.height()} px</b> at ({rect.x()}, {rect.y()})")
        info_lbl.setStyleSheet("color: #f472b6; font-size: 8.5pt; font-weight: 600;")
        layout.addWidget(info_lbl)

        layout.addWidget(CyberNeonLine(self._cyber_clock, Qt.Horizontal, thickness=2, phase_offset=0.1))

        self.text_edit = QTextEdit()
        self.text_edit.setPlaceholderText("Type text to place inside rectangle (multi-line supported)...")
        self.text_edit.setAcceptRichText(False)
        self.text_edit.setStyleSheet(
            "QTextEdit { background: #0f172a; color: #f8fafc; border: 1px solid #334155; "
            "border-radius: 6px; padding: 8px; font-family: 'Segoe UI', Arial, sans-serif; "
            "font-size: 10.5pt; font-weight: 600; }"
        )
        layout.addWidget(self.text_edit, 1)

        opts_frame = CyberRainbowBorderFrame(self._cyber_clock, radius=8.0, phase_offset=0.45, corner_ticks=False)
        opts_row = QHBoxLayout(opts_frame)
        opts_row.setContentsMargins(10, 7, 10, 7)
        opts_row.setSpacing(10)

        lbl_size = QLabel("Font Size:")
        lbl_size.setStyleSheet("color: #34d399; font-weight: 700;")
        opts_row.addWidget(lbl_size)

        self.spin_size = QSpinBox()
        self.spin_size.setRange(8, 96)
        self.spin_size.setValue(font_size)
        self.spin_size.setSuffix(" pt")
        self.spin_size.setMinimumWidth(94)
        opts_row.addWidget(self.spin_size)

        self.chk_border = QCheckBox("🔲 Draw Callout Box")
        self.chk_border.setChecked(False)
        self.chk_border.setToolTip("Draw rounded border box and dark background behind text")
        opts_row.addWidget(self.chk_border)
        opts_row.addStretch()
        layout.addWidget(opts_frame)

        self.bottom_edge_bar = NeonRainbowEdgeBar(self._cyber_clock, thickness=3, phase_offset=0.25, parent=self)
        layout.addWidget(self.bottom_edge_bar)

        QShortcut(QKeySequence("Ctrl+Return"), self, self.accept, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+Enter"), self, self.accept, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Escape"), self, self.reject, context=Qt.WidgetWithChildrenShortcut)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        install_cyber_input_halos([self], self._cyber_clock)
        apply_cyber_click_shine([self])
        self._glass_backdrop.install_chrome_tracking([self], exclude=[self.text_edit])
        install_cyber_popup_chrome(self, icon="🔤", use_underlay=False)

    def get_text(self) -> str:
        return self.text_edit.toPlainText().strip()

    def get_font_size(self) -> int:
        return self.spin_size.value()

    def should_draw_border(self) -> bool:
        return self.chk_border.isChecked()


class ResizeImageDialog(QDialog):
    """Refined Cyber Neon Studio Image Editor with two-row toolbar, layers, crop, redactions, and inline text."""

    _TOOL_HUD_LABELS: dict[str, tuple[str, str]] = {
        ImageAnnotationCanvas.TOOL_SELECT: ("↖️ SELECT", "#38bdf8"),
        ImageAnnotationCanvas.TOOL_PEN: ("✏️ NEON PEN", "#f472b6"),
        ImageAnnotationCanvas.TOOL_HIGHLIGHTER: ("🖍️ HIGHLIGHTER", "#fbbf24"),
        ImageAnnotationCanvas.TOOL_LINE: ("📏 LINE", "#f59e0b"),
        ImageAnnotationCanvas.TOOL_ARROW: ("➡️ ARROW", "#fb923c"),
        ImageAnnotationCanvas.TOOL_CIRCLE: ("⭕ CIRCLE", "#c084fc"),
        ImageAnnotationCanvas.TOOL_RECTANGLE: ("🔲 CYBER RECT", "#34d399"),
        ImageAnnotationCanvas.TOOL_TEXT: ("🔤 TEXT", "#38bdf8"),
        ImageAnnotationCanvas.TOOL_STEP: ("① STEP", "#facc15"),
        ImageAnnotationCanvas.TOOL_REDACT: ("🕶️ REDACT", "#f87171"),
        ImageAnnotationCanvas.TOOL_SPOTLIGHT: ("🔦 SPOTLIGHT", "#60a5fa"),
        ImageAnnotationCanvas.TOOL_CROP: ("✂️ CROP", "#2dd4bf"),
        ImageAnnotationCanvas.TOOL_EYEDROPPER: ("🧪 PICK", "#e879f9"),
    }

    _SINGLE_KEY_TOOLS: dict[int, str] = {
        Qt.Key_V: ImageAnnotationCanvas.TOOL_SELECT,
        Qt.Key_P: ImageAnnotationCanvas.TOOL_PEN,
        Qt.Key_H: ImageAnnotationCanvas.TOOL_HIGHLIGHTER,
        Qt.Key_L: ImageAnnotationCanvas.TOOL_LINE,
        Qt.Key_A: ImageAnnotationCanvas.TOOL_ARROW,
        Qt.Key_C: ImageAnnotationCanvas.TOOL_CIRCLE,
        Qt.Key_R: ImageAnnotationCanvas.TOOL_RECTANGLE,
        Qt.Key_T: ImageAnnotationCanvas.TOOL_TEXT,
        Qt.Key_N: ImageAnnotationCanvas.TOOL_STEP,
        Qt.Key_X: ImageAnnotationCanvas.TOOL_REDACT,
        Qt.Key_S: ImageAnnotationCanvas.TOOL_SPOTLIGHT,
        Qt.Key_K: ImageAnnotationCanvas.TOOL_CROP,
        Qt.Key_I: ImageAnnotationCanvas.TOOL_EYEDROPPER,
    }

    def __init__(
        self,
        current_width: int,
        current_height: int,
        original_width: int,
        original_height: int,
        max_pane_width: int = 800,
        image: Optional[QImage] = None,
        parent: Optional[QWidget] = None,
        visual_effects_config: Optional[VisualEffectsConfig] = None,
        *,
        original_image: Optional[QImage] = None,
        edit_state_json: str = "",
        settings_service: Any = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Image Editor")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMinMaxButtonsHint)

        self._source_image = original_image if (original_image is not None and not original_image.isNull()) else image
        self._image = self._source_image
        self._edit_state_json = edit_state_json or ""
        self._settings_service = settings_service
        self._prefs = self._load_prefs()

        self._orig_w = max(1, original_width)
        self._orig_h = max(1, original_height)
        self._curr_w = max(1, current_width)
        self._curr_h = max(1, current_height)
        self._max_pane_w = max(50, max_pane_width)
        self._aspect_ratio = self._orig_w / self._orig_h

        self._updating = False
        self._has_shown = False
        self._accepted_close = False
        self._skip_dirty_confirm = False
        self._cursor_xy: Optional[tuple[int, int]] = None
        self._transient_toast: str = ""
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._clear_toast)

        self.canvas: Optional[ImageAnnotationCanvas] = None
        self.layers_panel: Optional[LayersPanelWidget] = None
        self._toolbar_text_buttons: list[QWidget] = []
        self._row2_tool_buttons: dict[str, list[QWidget]] = {}

        fx_cfg = sanitize_visual_effects_config(
            visual_effects_config if visual_effects_config is not None else get_global_visual_effects_config()
        )
        mult = get_fx_multipliers(fx_cfg)
        self._fx_config = fx_cfg
        self._theme_mode = "light" if fx_cfg.theme_mode == "light" else "dark"
        self._cyber_clock = CyberNeonClock(
            self,
            enabled=bool(fx_cfg.image_editor_neon_enabled),
            speed_scale=mult["phase_speed_scale"],
        )
        self._glass_backdrop = CyberGlassBackdropController(self, self._cyber_clock)

        if self._image and not self._image.isNull():
            self.resize(1020, 680)
            self.setMinimumSize(820, 520)
            self.setWindowState(self.windowState() | Qt.WindowMaximized)
        else:
            self.setMinimumWidth(420)

        self._setup_ui()
        self._apply_styling()
        install_cyber_popup_chrome(self, icon="🖼️", use_underlay=False)
        for btn in self._toolbar_text_buttons:
            btn.setMinimumWidth(btn.sizeHint().width())
        self.apply_visual_effects(fx_cfg)

        if self.canvas is not None:
            self._update_context_bar_visibility(self.canvas._active_tool)
            self._sync_layers_panel()
            self._sync_burn_button_state()
            if self._prefs.inspector_collapsed and hasattr(self, "side_panel"):
                self.side_panel.hide()
                if hasattr(self, "btn_toggle_inspector"):
                    self.btn_toggle_inspector.setChecked(False)

    def _load_prefs(self) -> ImageEditorPrefs:
        svc = self._settings_service
        if svc is not None and hasattr(svc, "get_image_editor_prefs"):
            try:
                return svc.get_image_editor_prefs()
            except Exception:
                pass
        return ImageEditorPrefs()

    def _collect_prefs(self) -> ImageEditorPrefs:
        c = self.canvas
        if c is None:
            return self._prefs
        return ImageEditorPrefs(
            color=c._current_color.name(QColor.HexRgb),
            stroke_width=int(c._stroke_width),
            font_size=int(c._font_size),
            font_family=c._font_family,
            redact_mode=c._redact_mode,
            redact_strength=int(c._redact_strength),
            show_grid=bool(c.is_grid_visible()),
            inspector_collapsed=bool(hasattr(self, "side_panel") and self.side_panel.isHidden()),
            shape_fill_mode=c._fill_mode,
            opacity=float(c._opacity),
            stroke_style=c._stroke_style,
            corner_radius=int(c._corner_radius),
            arrow_style=c._arrow_style,
            spotlight_dim=float(c._spotlight_dim),
        )

    def _persist_prefs(self) -> None:
        svc = self._settings_service
        if svc is not None and hasattr(svc, "save_image_editor_prefs"):
            try:
                svc.save_image_editor_prefs(self._collect_prefs())
            except Exception:
                pass

    # -- Theme & Visual FX -----------------------------------------------------
    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        sanitized = sanitize_visual_effects_config(config)
        mult = get_fx_multipliers(sanitized)
        self._fx_config = sanitized
        neon_on = bool(sanitized.image_editor_neon_enabled)
        self._cyber_clock.set_speed_scale(mult["phase_speed_scale"])
        self._cyber_clock.set_enabled(neon_on)
        self._glass_backdrop.apply_visual_effects(sanitized)
        for child in self.findChildren(QWidget):
            shine = getattr(child, "_cyber_click_shine", None)
            if shine is not None and hasattr(shine, "set_enabled"):
                shine.set_enabled(neon_on)
            for anim_attr in ("_glow_animator", "_input_glow_animator"):
                anim = getattr(child, anim_attr, None)
                if anim is not None and hasattr(anim, "apply_visual_effects"):
                    anim.apply_visual_effects(sanitized)
        self.apply_theme(sanitized.theme_mode)
        self.update()

    def apply_theme(self, theme_mode: str) -> None:
        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        self._glass_backdrop._theme_mode = mode
        self._apply_styling(mode)
        for child in self.findChildren(QWidget):
            if hasattr(child, "set_theme_mode"):
                child.set_theme_mode(mode)
            theme_key = child.property("cyberTheme")
            if theme_key and isinstance(child, (QPushButton, QToolButton)):
                compact_flag = child.property("cyberCompact")
                is_compact = True if compact_flag is None else bool(compact_flag)
                style_cyber_button(child, str(theme_key), compact=is_compact, radius=6, theme_mode=mode)
        if self.layers_panel is not None:
            self.layers_panel.apply_theme(mode)
        if hasattr(self, "lbl_zoom_val"):
            is_light = mode == "light"
            self.lbl_zoom_val.setStyleSheet(
                f"color: {'#4f46e5' if is_light else '#38bdf8'}; "
                "font-family: Consolas, monospace; font-weight: 700; font-size: 8.5pt; "
                f"min-width: 34px; padding: 2px 4px; background: {'#f1f5f9' if is_light else '#11162a'}; "
                f"border: 1px solid {'#cbd5e1' if is_light else '#2d3756'}; border-radius: 5px; qproperty-alignment: AlignCenter;"
            )
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)
        for btn in self._toolbar_text_buttons:
            btn.setMinimumWidth(btn.sizeHint().width())
        self._update_cyber_hud_status()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        self._glass_backdrop.paint_backdrop(painter, self.rect())
        painter.end()

    # -- Safe close / dirty guard ----------------------------------------------
    def accept(self) -> None:
        if self.canvas is not None and self.canvas.is_inline_text_active():
            self.canvas.commit_inline_text()
        if self.canvas is not None and self.canvas._active_tool == ImageAnnotationCanvas.TOOL_CROP:
            self.canvas.apply_crop()
        self._persist_prefs()
        self._accepted_close = True
        self._cyber_clock.stop()
        super().accept()

    def _confirm_discard_if_dirty(self) -> bool:
        if self._accepted_close or self._skip_dirty_confirm:
            return True
        if self.canvas is None or not self.canvas.has_unsaved_changes():
            return True
        res = QMessageBox.question(
            self,
            "Discard Unsaved Edits?",
            "You have unsaved image edits. Discard them and close?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return res == QMessageBox.StandardButton.Discard

    def reject(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        self._cyber_clock.stop()
        super().reject()

    def closeEvent(self, event) -> None:
        if not self._accepted_close and not self._confirm_discard_if_dirty():
            event.ignore()
            return
        self._cyber_clock.stop()
        super().closeEvent(event)

    def hideEvent(self, event) -> None:
        self._cyber_clock.stop()
        super().hideEvent(event)

    # -- Focus-safe single-letter keyboard shortcuts ---------------------------
    @staticmethod
    def _is_text_input_focused() -> bool:
        fw = QApplication.focusWidget()
        return isinstance(fw, (QPlainTextEdit, QTextEdit, QLineEdit, QAbstractSpinBox, QComboBox))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        mods = event.modifiers()
        key = event.key()
        if not (mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            if self.canvas is not None and not self._is_text_input_focused() and not self.canvas.is_inline_text_active():
                if key in self._SINGLE_KEY_TOOLS:
                    self._trigger_tool_by_name(self._SINGLE_KEY_TOOLS[key])
                    event.accept()
                    return
                if key == Qt.Key_G:
                    if hasattr(self, "btn_toggle_grid"):
                        self.btn_toggle_grid.click()
                    event.accept()
                    return
        super().keyPressEvent(event)

    def _trigger_tool_by_name(self, tool_name: str) -> None:
        btn_map = {
            ImageAnnotationCanvas.TOOL_SELECT: getattr(self, "btn_tool_select", None),
            ImageAnnotationCanvas.TOOL_PEN: getattr(self, "btn_tool_pen", None),
            ImageAnnotationCanvas.TOOL_HIGHLIGHTER: getattr(self, "btn_tool_highlighter", None),
            ImageAnnotationCanvas.TOOL_LINE: getattr(self, "btn_tool_line", None),
            ImageAnnotationCanvas.TOOL_ARROW: getattr(self, "btn_tool_arrow", None),
            ImageAnnotationCanvas.TOOL_CIRCLE: getattr(self, "btn_tool_circle", None),
            ImageAnnotationCanvas.TOOL_RECTANGLE: getattr(self, "btn_tool_rect", None),
            ImageAnnotationCanvas.TOOL_TEXT: getattr(self, "btn_tool_text", None),
            ImageAnnotationCanvas.TOOL_STEP: getattr(self, "btn_tool_step", None),
            ImageAnnotationCanvas.TOOL_REDACT: getattr(self, "btn_tool_redact", None),
            ImageAnnotationCanvas.TOOL_SPOTLIGHT: getattr(self, "btn_tool_spotlight", None),
            ImageAnnotationCanvas.TOOL_CROP: getattr(self, "btn_tool_crop", None),
            ImageAnnotationCanvas.TOOL_EYEDROPPER: getattr(self, "btn_tool_eyedropper", None),
        }
        btn = btn_map.get(tool_name)
        if btn is not None:
            btn.click()

    # -- UI Setup --------------------------------------------------------------
    def _mk_tool_btn(self, text: str, tip: str, tool_name: str, theme: str, checked: bool = False) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setToolTip(tip)
        btn.clicked.connect(lambda: self._set_canvas_tool(tool_name))
        style_cyber_button(btn, theme, compact=True, radius=6, theme_mode=self._theme_mode)
        self.tool_group.addButton(btn)
        return btn

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(5)
        main_layout.setContentsMargins(8, 6, 8, 0)

        if self._image and not self._image.isNull():
            self._setup_top_row_1(main_layout)
            self._setup_top_row_2(main_layout)
            self._setup_studio_body(main_layout)
            self._setup_shortcuts()
        else:
            self._setup_dimensions_only_ui(main_layout)

        self.bottom_edge_bar = NeonRainbowEdgeBar(self._cyber_clock, thickness=3, phase_offset=0.55, parent=self)
        main_layout.addWidget(self.bottom_edge_bar)

        QShortcut(QKeySequence("Ctrl+Return"), self, self.accept, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+Enter"), self, self.accept, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Escape"), self, self._on_escape_pressed, context=Qt.WidgetWithChildrenShortcut)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        install_cyber_input_halos([self], self._cyber_clock)
        apply_cyber_click_shine([self])
        exclude = [self.canvas] if self.canvas is not None else []
        self._glass_backdrop.install_chrome_tracking([self], exclude=exclude)

    def _setup_top_row_1(self, main_layout: QVBoxLayout) -> None:
        toolbar_box = DoubleClickableFrame(cyber_clock=self._cyber_clock)
        toolbar_box.setObjectName("annotationToolbar")
        toolbar_box.double_clicked.connect(self._toggle_maximize)
        toolbar_box.setToolTip("Double-click top bar to toggle full screen")

        tb = QHBoxLayout(toolbar_box)
        tb.setContentsMargins(4, 3, 4, 3)
        tb.setSpacing(2)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        self.btn_tool_select = self._mk_tool_btn("↖️", "Select / Move (V) — Multi-select, marquee, move, resize, rotate", ImageAnnotationCanvas.TOOL_SELECT, "cyan")
        self.btn_tool_pen = self._mk_tool_btn("✏️", "Draw Pen (P) — Freehand drawing", ImageAnnotationCanvas.TOOL_PEN, "magenta", checked=True)
        self.btn_tool_highlighter = self._mk_tool_btn("🖍️", "Highlighter (H) — Translucent marker (Shift for straight)", ImageAnnotationCanvas.TOOL_HIGHLIGHTER, "solar")
        self.btn_tool_line = self._mk_tool_btn("📏", "Line (L) — Straight line (Shift snaps 45°)", ImageAnnotationCanvas.TOOL_LINE, "solar")
        self.btn_tool_arrow = self._mk_tool_btn("➡️", "Arrow (A) — Single/double-head arrow (Shift snaps 45°)", ImageAnnotationCanvas.TOOL_ARROW, "sunset")
        self.btn_tool_circle = self._mk_tool_btn("⭕", "Circle (C) — Ellipse callout (Shift for circle)", ImageAnnotationCanvas.TOOL_CIRCLE, "violet")
        self.btn_tool_rect = self._mk_tool_btn("🔲", "Rectangle (R) — Box callout (Shift for square)", ImageAnnotationCanvas.TOOL_RECTANGLE, "emerald")
        self.btn_tool_text = self._mk_tool_btn("🔤", "Text (T) — Inline on-canvas text box", ImageAnnotationCanvas.TOOL_TEXT, "cyan")
        self.btn_tool_step = self._mk_tool_btn("①", "Numbered Step (N) — Auto-incrementing badge", ImageAnnotationCanvas.TOOL_STEP, "solar")
        self.btn_tool_redact = self._mk_tool_btn("🕶️", "PII Redact (X) — Blur, Pixelate, or Blackout", ImageAnnotationCanvas.TOOL_REDACT, "crimson")
        self.btn_tool_spotlight = self._mk_tool_btn("🔦", "Spotlight (S) — Dim screenshot outside focus area", ImageAnnotationCanvas.TOOL_SPOTLIGHT, "indigo")
        self.btn_tool_crop = self._mk_tool_btn("✂️", "Crop / Expand Canvas (K)", ImageAnnotationCanvas.TOOL_CROP, "emerald")
        self.btn_tool_eyedropper = self._mk_tool_btn("🧪", "Eyedropper (I) — Pick color from screenshot", ImageAnnotationCanvas.TOOL_EYEDROPPER, "prism")

        for b in (
            self.btn_tool_select,
            self.btn_tool_pen,
            self.btn_tool_highlighter,
            self.btn_tool_line,
            self.btn_tool_arrow,
            self.btn_tool_circle,
            self.btn_tool_rect,
            self.btn_tool_text,
            self.btn_tool_step,
            self.btn_tool_redact,
            self.btn_tool_spotlight,
            self.btn_tool_crop,
            self.btn_tool_eyedropper,
        ):
            tb.addWidget(b)

        tb.addWidget(CyberNeonLine(self._cyber_clock, Qt.Vertical, thickness=2, phase_offset=0.1))

        self.btn_rotate_90 = QToolButton()
        self.btn_rotate_90.setText("⟳")
        self.btn_rotate_90.setToolTip("Rotate selected item 90° CW (Ctrl+R)")
        self.btn_rotate_90.clicked.connect(self._on_rotate_90)
        style_cyber_button(self.btn_rotate_90, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_rotate_90)

        tb.addStretch()

        self.btn_undo = QPushButton("↺")
        self.btn_undo.setToolTip("Undo (Ctrl+Z)")
        self.btn_undo.clicked.connect(self._on_undo)
        style_cyber_button(self.btn_undo, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_undo)

        self.btn_redo = QPushButton("↻")
        self.btn_redo.setToolTip("Redo (Ctrl+Y)")
        self.btn_redo.clicked.connect(self._on_redo)
        style_cyber_button(self.btn_redo, "violet", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_redo)

        self.btn_reset = QPushButton("🔄")
        self.btn_reset.setToolTip("Reset all annotations & transforms")
        self.btn_reset.clicked.connect(self._on_reset)
        style_cyber_button(self.btn_reset, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_reset)

        self.btn_burn_redactions = QPushButton("🔥")
        self.btn_burn_redactions.setToolTip("Burn-in Redactions — Permanently bake redactions and discard unredacted pixels")
        self.btn_burn_redactions.clicked.connect(self._on_burn_redactions)
        style_cyber_button(self.btn_burn_redactions, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
        self.btn_burn_redactions.setVisible(False)
        tb.addWidget(self.btn_burn_redactions)

        tb.addWidget(CyberNeonLine(self._cyber_clock, Qt.Vertical, thickness=2, phase_offset=0.4))

        self.btn_copy_image = QPushButton("📋")
        self.btn_copy_image.setToolTip("Copy edited image to clipboard (Ctrl+Shift+C)")
        self.btn_copy_image.clicked.connect(self._on_copy_image)
        style_cyber_button(self.btn_copy_image, "cyan", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_copy_image)

        self.btn_save_image = QPushButton("💾")
        self.btn_save_image.setToolTip("Save edited image as PNG/JPEG (Ctrl+Shift+S)")
        self.btn_save_image.clicked.connect(self._on_save_image_as)
        style_cyber_button(self.btn_save_image, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_save_image)

        tb.addWidget(CyberNeonLine(self._cyber_clock, Qt.Vertical, thickness=2, phase_offset=0.65))

        init_max = bool(self.windowState() & Qt.WindowMaximized)
        self.btn_maximize = QPushButton("❐" if init_max else "⛶")
        self.btn_maximize.setToolTip("Toggle full screen (F11 or double-click top bar)")
        self.btn_maximize.clicked.connect(self._toggle_maximize)
        style_cyber_button(self.btn_maximize, "aurora", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_maximize)

        self.btn_toggle_inspector = QPushButton("◧")
        self.btn_toggle_inspector.setCheckable(True)
        self.btn_toggle_inspector.setChecked(True)
        self.btn_toggle_inspector.setToolTip("Toggle Inspector Sidebar (F9)")
        self.btn_toggle_inspector.clicked.connect(self._toggle_inspector)
        style_cyber_button(self.btn_toggle_inspector, "violet", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_toggle_inspector)

        tb.addWidget(CyberNeonLine(self._cyber_clock, Qt.Vertical, thickness=2, phase_offset=0.85))

        self.btn_ok = QPushButton("OK")
        self.btn_ok.setToolTip("Save & Apply Changes (Ctrl+Enter)")
        self.btn_ok.clicked.connect(self.accept)
        style_cyber_button(self.btn_ok, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_ok)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setToolTip("Cancel (Esc)")
        self.btn_cancel.clicked.connect(self.reject)
        style_cyber_button(self.btn_cancel, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
        tb.addWidget(self.btn_cancel)

        self._toolbar_text_buttons = [
            self.btn_tool_select,
            self.btn_tool_pen,
            self.btn_tool_highlighter,
            self.btn_tool_line,
            self.btn_tool_arrow,
            self.btn_tool_circle,
            self.btn_tool_rect,
            self.btn_tool_text,
            self.btn_tool_step,
            self.btn_tool_redact,
            self.btn_tool_spotlight,
            self.btn_tool_crop,
            self.btn_tool_eyedropper,
            self.btn_rotate_90,
            self.btn_undo,
            self.btn_redo,
            self.btn_reset,
            self.btn_copy_image,
            self.btn_save_image,
            self.btn_maximize,
            self.btn_toggle_inspector,
            self.btn_ok,
            self.btn_cancel,
        ]
        main_layout.addWidget(toolbar_box)

    def _setup_top_row_2(self, main_layout: QVBoxLayout) -> None:
        ctx_box = DoubleClickableFrame(cyber_clock=self._cyber_clock)
        ctx_box.setObjectName("contextOptionsToolbar")
        ctx = QHBoxLayout(ctx_box)
        ctx.setContentsMargins(6, 3, 6, 3)
        ctx.setSpacing(4)

        # Always-visible color swatches + custom picker
        self.color_group = QButtonGroup(self)
        self.color_group.setExclusive(True)
        for hex_color, name in ImageAnnotationCanvas.COLOR_PALETTE:
            btn_c = QToolButton()
            btn_c.setFixedSize(19, 19)
            btn_c.setCheckable(True)
            btn_c.setProperty("cyberColorBox", True)
            btn_c.setToolTip(f"{name} ({hex_color})")
            btn_c.setStyleSheet(
                f"QToolButton {{ background: {hex_color}; border: 1.5px solid #64748b; border-radius: 9px; padding: 0; }}"
                "QToolButton:hover { border: 2px solid #38bdf8; }"
                "QToolButton:checked { border: 2px solid #ffffff; }"
            )
            if hex_color.lower() == self._prefs.color.lower():
                btn_c.setChecked(True)
            btn_c.clicked.connect(lambda checked=False, col=hex_color: self._set_canvas_color(QColor(col)))
            self.color_group.addButton(btn_c)
            ctx.addWidget(btn_c)

        self.btn_custom_color = QToolButton()
        self.btn_custom_color.setText("🎨")
        self.btn_custom_color.setToolTip("Choose custom color")
        self.btn_custom_color.clicked.connect(self._choose_custom_color)
        style_cyber_button(self.btn_custom_color, "prism", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_custom_color)

        ctx.addWidget(CyberNeonLine(self._cyber_clock, Qt.Vertical, thickness=2, phase_offset=0.25))

        # Group: Stroke widths + dashed + opacity
        self.grp_stroke = QWidget()
        sl = QHBoxLayout(self.grp_stroke)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(2)
        self.stroke_grp = QButtonGroup(self)
        self.btn_stroke_thin = QToolButton(); self.btn_stroke_thin.setText("2px")
        self.btn_stroke_med = QToolButton(); self.btn_stroke_med.setText("4px")
        self.btn_stroke_thick = QToolButton(); self.btn_stroke_thick.setText("8px")
        self.btn_stroke_xthick = QToolButton(); self.btn_stroke_xthick.setText("12px")
        for btn, wv, tk in (
            (self.btn_stroke_thin, 2, "cyan"),
            (self.btn_stroke_med, 4, "emerald"),
            (self.btn_stroke_thick, 8, "solar"),
            (self.btn_stroke_xthick, 12, "magenta"),
        ):
            btn.setCheckable(True)
            btn.setChecked(self._prefs.stroke_width == wv)
            btn.setToolTip(f"Line width: {wv}px")
            btn.clicked.connect(lambda _=False, w=wv: self._set_stroke_width(w))
            style_cyber_button(btn, tk, compact=True, radius=6, theme_mode=self._theme_mode)
            self.stroke_grp.addButton(btn)
            sl.addWidget(btn)

        self.btn_dash_toggle = QToolButton()
        self.btn_dash_toggle.setText("╌")
        self.btn_dash_toggle.setCheckable(True)
        self.btn_dash_toggle.setChecked(self._prefs.stroke_style == "dashed")
        self.btn_dash_toggle.setToolTip("Toggle dashed stroke")
        self.btn_dash_toggle.clicked.connect(self._on_dash_toggled)
        style_cyber_button(self.btn_dash_toggle, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        sl.addWidget(self.btn_dash_toggle)

        self.slider_opacity = QSlider(Qt.Horizontal)
        self.slider_opacity.setRange(10, 100)
        self.slider_opacity.setValue(int(round(self._prefs.opacity * 100)))
        self.slider_opacity.setFixedWidth(64)
        self.slider_opacity.setToolTip("Opacity (10%–100%)")
        self.slider_opacity.valueChanged.connect(lambda v: self.canvas and self.canvas.set_opacity(v / 100.0))
        sl.addWidget(self.slider_opacity)
        ctx.addWidget(self.grp_stroke)

        # Group: Arrow style
        self.grp_arrow = QWidget()
        al = QHBoxLayout(self.grp_arrow)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(2)
        self.btn_arrow_double = QToolButton()
        self.btn_arrow_double.setText("↔")
        self.btn_arrow_double.setCheckable(True)
        self.btn_arrow_double.setChecked(self._prefs.arrow_style == "double")
        self.btn_arrow_double.setToolTip("Toggle double-headed arrow")
        self.btn_arrow_double.clicked.connect(
            lambda checked: self.canvas and self.canvas.set_arrow_style("double" if checked else "single")
        )
        style_cyber_button(self.btn_arrow_double, "sunset", compact=True, radius=6, theme_mode=self._theme_mode)
        al.addWidget(self.btn_arrow_double)
        ctx.addWidget(self.grp_arrow)

        # Group: Shape fill + corner radius
        self.grp_shape = QWidget()
        shl = QHBoxLayout(self.grp_shape)
        shl.setContentsMargins(0, 0, 0, 0)
        shl.setSpacing(3)
        self.combo_fill_mode = QComboBox()
        self.combo_fill_mode.addItem("Outline", "none")
        self.combo_fill_mode.addItem("Soft Fill", "translucent")
        self.combo_fill_mode.addItem("Solid Fill", "solid")
        idx = self.combo_fill_mode.findData(self._prefs.shape_fill_mode)
        if idx >= 0:
            self.combo_fill_mode.setCurrentIndex(idx)
        self.combo_fill_mode.currentIndexChanged.connect(
            lambda: self.canvas and self.canvas.set_fill_mode(str(self.combo_fill_mode.currentData()))
        )
        shl.addWidget(self.combo_fill_mode)

        self.spin_corner_radius = QSpinBox()
        self.spin_corner_radius.setRange(0, 40)
        self.spin_corner_radius.setSuffix(" r")
        self.spin_corner_radius.setValue(self._prefs.corner_radius)
        self.spin_corner_radius.setMinimumWidth(62)
        self.spin_corner_radius.setToolTip("Rectangle corner radius (0–40 px)")
        self.spin_corner_radius.valueChanged.connect(lambda v: self.canvas and self.canvas.set_corner_radius(v))
        shl.addWidget(self.spin_corner_radius)
        ctx.addWidget(self.grp_shape)

        # Group: Text options (spin_font_size kept accessible on dialog)
        self.grp_text = QWidget()
        tl = QHBoxLayout(self.grp_text)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(3)
        self.spin_font_size = QSpinBox()
        self.spin_font_size.setRange(8, 96)
        self.spin_font_size.setValue(self._prefs.font_size)
        self.spin_font_size.setSuffix(" pt")
        self.spin_font_size.setMinimumWidth(68)
        self.spin_font_size.setMaximumWidth(78)
        self.spin_font_size.setToolTip("Font size for text overlay (8 to 96 pt)")
        self.spin_font_size.valueChanged.connect(self._on_font_size_changed)
        tl.addWidget(self.spin_font_size)

        self.btn_text_mono = QToolButton()
        self.btn_text_mono.setText("Mono")
        self.btn_text_mono.setCheckable(True)
        self.btn_text_mono.setChecked(self._prefs.font_family == "mono")
        self.btn_text_mono.setToolTip("Toggle Monospace (Consolas) vs Sans font")
        self.btn_text_mono.clicked.connect(lambda c: self.canvas and self.canvas.set_font_family("mono" if c else "sans"))
        style_cyber_button(self.btn_text_mono, "cyan", compact=True, radius=6, theme_mode=self._theme_mode)
        tl.addWidget(self.btn_text_mono)

        self.btn_text_bold = QToolButton()
        self.btn_text_bold.setText("B")
        self.btn_text_bold.setCheckable(True)
        self.btn_text_bold.setChecked(True)
        self.btn_text_bold.setToolTip("Toggle bold text")
        self.btn_text_bold.clicked.connect(lambda c: self.canvas and self.canvas.set_text_bold(c))
        style_cyber_button(self.btn_text_bold, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        tl.addWidget(self.btn_text_bold)

        self.btn_text_box = QToolButton()
        self.btn_text_box.setText("Box")
        self.btn_text_box.setCheckable(True)
        self.btn_text_box.setToolTip("Toggle callout border box")
        self.btn_text_box.clicked.connect(lambda c: self.canvas and self.canvas.set_text_draw_border(c))
        style_cyber_button(self.btn_text_box, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        tl.addWidget(self.btn_text_box)

        self.btn_text_bg = QToolButton()
        self.btn_text_bg.setText("BG")
        self.btn_text_bg.setCheckable(True)
        self.btn_text_bg.setToolTip("Toggle dark text background fill")
        self.btn_text_bg.clicked.connect(lambda c: self.canvas and self.canvas.set_text_bg_fill(c))
        style_cyber_button(self.btn_text_bg, "violet", compact=True, radius=6, theme_mode=self._theme_mode)
        tl.addWidget(self.btn_text_bg)
        ctx.addWidget(self.grp_text)

        # Group: Step counter
        self.grp_step = QWidget()
        stl = QHBoxLayout(self.grp_step)
        stl.setContentsMargins(0, 0, 0, 0)
        stl.setSpacing(3)
        stl.addWidget(QLabel("Step #:"))
        self.spin_step_num = QSpinBox()
        self.spin_step_num.setRange(1, 999)
        self.spin_step_num.setValue(1)
        self.spin_step_num.setMinimumWidth(62)
        self.spin_step_num.valueChanged.connect(lambda v: self.canvas and self.canvas.set_next_step_number(v))
        stl.addWidget(self.spin_step_num)
        self.btn_step_reset = QToolButton()
        self.btn_step_reset.setText("↺1")
        self.btn_step_reset.setToolTip("Reset step counter to 1")
        self.btn_step_reset.clicked.connect(lambda: self.spin_step_num.setValue(1))
        style_cyber_button(self.btn_step_reset, "solar", compact=True, radius=6, theme_mode=self._theme_mode)
        stl.addWidget(self.btn_step_reset)
        ctx.addWidget(self.grp_step)

        # Group: Redact mode & strength
        self.grp_redact = QWidget()
        rl = QHBoxLayout(self.grp_redact)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(2)
        self.redact_mode_grp = QButtonGroup(self)
        self.btn_redact_blur = QToolButton(); self.btn_redact_blur.setText("Blur")
        self.btn_redact_pixel = QToolButton(); self.btn_redact_pixel.setText("Pixel")
        self.btn_redact_solid = QToolButton(); self.btn_redact_solid.setText("Solid")
        for b, mode_key in (
            (self.btn_redact_blur, "blur"),
            (self.btn_redact_pixel, "pixelate"),
            (self.btn_redact_solid, "blackout"),
        ):
            b.setCheckable(True)
            b.setChecked(self._prefs.redact_mode == mode_key)
            b.clicked.connect(lambda _=False, m=mode_key: self.canvas and self.canvas.set_redact_mode(m))
            style_cyber_button(b, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
            self.redact_mode_grp.addButton(b)
            rl.addWidget(b)
        self.slider_redact_strength = QSlider(Qt.Horizontal)
        self.slider_redact_strength.setRange(4, 40)
        self.slider_redact_strength.setValue(self._prefs.redact_strength)
        self.slider_redact_strength.setFixedWidth(72)
        self.slider_redact_strength.setToolTip("Redaction blur/mosaic strength")
        self.slider_redact_strength.valueChanged.connect(lambda v: self.canvas and self.canvas.set_redact_strength(v))
        rl.addWidget(self.slider_redact_strength)
        ctx.addWidget(self.grp_redact)

        # Group: Spotlight shape & dim
        self.grp_spotlight = QWidget()
        spl = QHBoxLayout(self.grp_spotlight)
        spl.setContentsMargins(0, 0, 0, 0)
        spl.setSpacing(3)
        self.combo_spotlight_shape = QComboBox()
        self.combo_spotlight_shape.addItem("Rect", "rect")
        self.combo_spotlight_shape.addItem("Ellipse", "ellipse")
        self.combo_spotlight_shape.currentIndexChanged.connect(
            lambda: self.canvas and self.canvas.set_spotlight_shape(str(self.combo_spotlight_shape.currentData()))
        )
        spl.addWidget(self.combo_spotlight_shape)
        self.slider_spotlight_dim = QSlider(Qt.Horizontal)
        self.slider_spotlight_dim.setRange(20, 90)
        self.slider_spotlight_dim.setValue(int(round(self._prefs.spotlight_dim * 100)))
        self.slider_spotlight_dim.setFixedWidth(72)
        self.slider_spotlight_dim.setToolTip("Background dim opacity (20%–90%)")
        self.slider_spotlight_dim.valueChanged.connect(lambda v: self.canvas and self.canvas.set_spotlight_dim(v / 100.0))
        spl.addWidget(self.slider_spotlight_dim)
        ctx.addWidget(self.grp_spotlight)

        # Group: Crop aspect & apply/cancel
        self.grp_crop = QWidget()
        cl = QHBoxLayout(self.grp_crop)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        for lbl, key in (("Free", "free"), ("16:9", "16:9"), ("4:3", "4:3"), ("1:1", "1:1")):
            cb = QToolButton()
            cb.setText(lbl)
            cb.clicked.connect(lambda _=False, k=key: self.canvas and self.canvas.set_crop_aspect(k))
            style_cyber_button(cb, "cyan", compact=True, radius=6, theme_mode=self._theme_mode)
            cl.addWidget(cb)
        self.btn_crop_apply = QPushButton("✓ Apply")
        self.btn_crop_apply.clicked.connect(lambda: self.canvas and self.canvas.apply_crop())
        style_cyber_button(self.btn_crop_apply, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        cl.addWidget(self.btn_crop_apply)
        self.btn_crop_cancel = QPushButton("✕")
        self.btn_crop_cancel.setToolTip("Cancel crop (Esc)")
        self.btn_crop_cancel.clicked.connect(lambda: self.canvas and self.canvas.cancel_crop())
        style_cyber_button(self.btn_crop_cancel, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
        cl.addWidget(self.btn_crop_cancel)
        ctx.addWidget(self.grp_crop)

        ctx.addStretch()

        # Right-aligned Zoom & Grid cluster
        self.btn_zoom_out = QToolButton()
        self.btn_zoom_out.setText("➖")
        self.btn_zoom_out.setToolTip("Zoom out (Ctrl+- or Ctrl+Wheel Down)")
        self.btn_zoom_out.clicked.connect(self._on_zoom_out)
        style_cyber_button(self.btn_zoom_out, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_zoom_out)

        self.lbl_zoom_val = QLabel("100%")
        self.lbl_zoom_val.setToolTip("Current zoom level")
        ctx.addWidget(self.lbl_zoom_val)

        self.btn_zoom_in = QToolButton()
        self.btn_zoom_in.setText("➕")
        self.btn_zoom_in.setToolTip("Zoom in (Ctrl++ or Ctrl+Wheel Up)")
        self.btn_zoom_in.clicked.connect(self._on_zoom_in)
        style_cyber_button(self.btn_zoom_in, "cyan", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_zoom_in)

        self.btn_zoom_fit = QToolButton()
        self.btn_zoom_fit.setText("Fit")
        self.btn_zoom_fit.setToolTip("Fit image to canvas (Ctrl+0)")
        self.btn_zoom_fit.clicked.connect(self._on_zoom_reset)
        style_cyber_button(self.btn_zoom_fit, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_zoom_fit)
        self.btn_zoom_reset = self.btn_zoom_fit

        self.btn_zoom_actual = QToolButton()
        self.btn_zoom_actual.setText("1:1")
        self.btn_zoom_actual.setToolTip("Actual pixels 1:1 (Ctrl+1)")
        self.btn_zoom_actual.clicked.connect(self._on_zoom_actual)
        style_cyber_button(self.btn_zoom_actual, "violet", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_zoom_actual)

        self.btn_toggle_grid = QToolButton()
        self.btn_toggle_grid.setText("⊞")
        self.btn_toggle_grid.setCheckable(True)
        self.btn_toggle_grid.setChecked(self._prefs.show_grid)
        self.btn_toggle_grid.setToolTip("Toggle Blueprint Grid (G) — never baked into export")
        self.btn_toggle_grid.clicked.connect(self._on_grid_toggled)
        style_cyber_button(self.btn_toggle_grid, "indigo", compact=True, radius=6, theme_mode=self._theme_mode)
        ctx.addWidget(self.btn_toggle_grid)

        main_layout.addWidget(ctx_box)

    def _setup_studio_body(self, main_layout: QVBoxLayout) -> None:
        body_splitter = CyberNeonSplitter(Qt.Horizontal, self._cyber_clock)
        body_splitter.set_theme_mode(self._theme_mode)

        self.canvas = ImageAnnotationCanvas(
            self._image,
            self,
            cyber_clock=self._cyber_clock,
            edit_state_json=self._edit_state_json,
            prefs=self._prefs,
        )
        self.canvas.set_theme_mode(self._theme_mode)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.tool_changed.connect(self._sync_toolbar_tool_buttons)
        self.canvas.selection_changed.connect(self._on_canvas_selection_changed)
        self.canvas.items_changed.connect(self._on_canvas_items_changed)
        self.canvas.cursor_image_pos_changed.connect(self._on_cursor_pos_changed)
        self.canvas.color_sampled.connect(lambda c: self._show_toast(f"Sampled {c.name(QColor.HexRgb)}"))
        self.canvas.image_dimensions_changed.connect(self._on_canvas_dims_changed)
        self.canvas.toast_requested.connect(self._show_toast)
        body_splitter.addWidget(self.canvas)

        # Collapsible Right Inspector
        self.side_panel = QFrame()
        self.side_panel.setObjectName("cyberInspectorPanel")
        self.side_panel.setFixedWidth(276)
        sl = QVBoxLayout(self.side_panel)
        sl.setContentsMargins(6, 0, 0, 0)
        sl.setSpacing(6)

        hud_card = CyberRainbowBorderFrame(self._cyber_clock, radius=8.0, phase_offset=0.15)
        hl = QVBoxLayout(hud_card)
        hl.setContentsMargins(8, 6, 8, 6)
        hl.setSpacing(3)
        self.lbl_cyber_hud_status = QLabel("✏️ NEON PEN  •  100%")
        self.lbl_cyber_hud_status.setStyleSheet(
            "font-family: Consolas, monospace; font-size: 8.5pt; font-weight: 700; color: #38bdf8;"
        )
        hl.addWidget(self.lbl_cyber_hud_status)
        sl.addWidget(hud_card)

        self.inspector_tabs = QTabWidget()
        self.inspector_tabs.setObjectName("inspectorTabs")

        # Tab 1: Layers
        layers_tab = QWidget()
        ltl = QVBoxLayout(layers_tab)
        ltl.setContentsMargins(4, 4, 4, 4)
        self.layers_panel = LayersPanelWidget(layers_tab)
        self.layers_panel.apply_theme(self._theme_mode)
        self.layers_panel.selection_changed.connect(lambda ids: self.canvas and self.canvas.select_items_by_ids(ids))
        self.layers_panel.order_changed.connect(lambda ids: self.canvas and self.canvas.reorder_items_by_id(ids))
        self.layers_panel.visibility_toggled.connect(lambda iid, v: self.canvas and self.canvas.set_item_visible(iid, v))
        self.layers_panel.lock_toggled.connect(lambda iid, lk: self.canvas and self.canvas.set_item_locked(iid, lk))
        self.layers_panel.z_action_requested.connect(self._on_z_action)
        self.layers_panel.delete_requested.connect(lambda: self.canvas and self.canvas.delete_selected_item())
        ltl.addWidget(self.layers_panel, 1)
        self.inspector_tabs.addTab(layers_tab, "Layers")

        # Tab 2: Image & Resize
        img_tab = QWidget()
        itl = QVBoxLayout(img_tab)
        itl.setContentsMargins(4, 4, 4, 4)
        itl.setSpacing(6)

        # Transforms card
        tr_card = CyberRainbowBorderFrame(self._cyber_clock, radius=8.0, phase_offset=0.35)
        trl = QVBoxLayout(tr_card)
        trl.setContentsMargins(8, 6, 8, 6)
        trl.setSpacing(5)
        trl.addWidget(QLabel("<b>🔄 Transforms</b>"))
        tr_row = QHBoxLayout()
        tr_row.setSpacing(3)
        self.btn_img_rot_ccw = QPushButton("↶90°"); self.btn_img_rot_ccw.clicked.connect(lambda: self.canvas and self.canvas.rotate_image_ccw())
        self.btn_img_rot_cw = QPushButton("↷90°"); self.btn_img_rot_cw.clicked.connect(lambda: self.canvas and self.canvas.rotate_image_cw())
        self.btn_img_flip_h = QPushButton("⇄H"); self.btn_img_flip_h.clicked.connect(lambda: self.canvas and self.canvas.flip_image_horizontal())
        self.btn_img_flip_v = QPushButton("⇅V"); self.btn_img_flip_v.clicked.connect(lambda: self.canvas and self.canvas.flip_image_vertical())
        for b in (self.btn_img_rot_ccw, self.btn_img_rot_cw, self.btn_img_flip_h, self.btn_img_flip_v):
            style_cyber_button(b, "indigo", compact=True, radius=5, theme_mode=self._theme_mode)
            tr_row.addWidget(b)
        trl.addLayout(tr_row)
        rst_row = QHBoxLayout()
        rst_row.setSpacing(4)
        self.btn_reset_crop = QPushButton("Reset Crop"); self.btn_reset_crop.clicked.connect(lambda: self.canvas and self.canvas.reset_crop())
        self.btn_reset_transforms = QPushButton("Reset All"); self.btn_reset_transforms.clicked.connect(lambda: self.canvas and self.canvas.reset_transforms())
        for b in (self.btn_reset_crop, self.btn_reset_transforms):
            style_cyber_button(b, "crimson", compact=True, radius=5, theme_mode=self._theme_mode)
            rst_row.addWidget(b)
        trl.addLayout(rst_row)
        itl.addWidget(tr_card)

        # Padding & Border card
        pad_card = CyberRainbowBorderFrame(self._cyber_clock, radius=8.0, phase_offset=0.55)
        pl = QFormLayout(pad_card)
        pl.setContentsMargins(8, 6, 8, 6)
        pl.setSpacing(4)
        self.spin_padding = QSpinBox(); self.spin_padding.setRange(0, 200); self.spin_padding.setSuffix(" px")
        self.spin_padding.valueChanged.connect(lambda v: self.canvas and self.canvas.set_padding_and_border(pad=v))
        self.btn_pad_color = QPushButton("Color")
        self.btn_pad_color.clicked.connect(self._pick_pad_color)
        style_cyber_button(self.btn_pad_color, "cyan", compact=True, radius=5, theme_mode=self._theme_mode)
        pad_row = QHBoxLayout(); pad_row.addWidget(self.spin_padding, 1); pad_row.addWidget(self.btn_pad_color)
        pl.addRow("Padding:", pad_row)

        self.spin_border_w = QSpinBox(); self.spin_border_w.setRange(0, 24); self.spin_border_w.setSuffix(" px")
        self.spin_border_w.valueChanged.connect(lambda v: self.canvas and self.canvas.set_padding_and_border(border_width=v))
        self.btn_border_color = QPushButton("Color")
        self.btn_border_color.clicked.connect(self._pick_border_color)
        style_cyber_button(self.btn_border_color, "violet", compact=True, radius=5, theme_mode=self._theme_mode)
        brd_row = QHBoxLayout(); brd_row.addWidget(self.spin_border_w, 1); brd_row.addWidget(self.btn_border_color)
        pl.addRow("Border:", brd_row)
        itl.addWidget(pad_card)

        # Dimensions card
        dim_card = CyberRainbowBorderFrame(self._cyber_clock, radius=8.0, phase_offset=0.75)
        dl = QVBoxLayout(dim_card)
        dl.setContentsMargins(8, 6, 8, 6)
        dl.setSpacing(5)
        self.lbl_info = QLabel(f"Original: <b>{self._orig_w} × {self._orig_h} px</b>")
        self.lbl_info.setStyleSheet("font-size: 8.5pt;")
        dl.addWidget(self.lbl_info)
        form = QFormLayout()
        form.setSpacing(4)
        self.spin_width = QSpinBox(); self.spin_width.setRange(20, 5000); self.spin_width.setSingleStep(10); self.spin_width.setSuffix(" px"); self.spin_width.setValue(self._curr_w)
        self.spin_width.valueChanged.connect(self._on_width_changed)
        self.spin_height = QSpinBox(); self.spin_height.setRange(20, 5000); self.spin_height.setSingleStep(10); self.spin_height.setSuffix(" px"); self.spin_height.setValue(self._curr_h)
        self.spin_height.valueChanged.connect(self._on_height_changed)
        form.addRow("Width:", self.spin_width)
        form.addRow("Height:", self.spin_height)
        dl.addLayout(form)
        self.chk_lock_aspect = QCheckBox("🔗 Lock aspect ratio")
        self.chk_lock_aspect.setChecked(True)
        dl.addWidget(self.chk_lock_aspect)

        pr_row = QHBoxLayout(); pr_row.setSpacing(3)
        for (lbl, pct), tk in zip([("25%", 0.25), ("50%", 0.50), ("75%", 0.75), ("100%", 1.0)], ["cyan", "emerald", "sunset", "magenta"]):
            pb = QPushButton(lbl)
            pb.setFixedHeight(24)
            style_cyber_button(pb, tk, compact=True, radius=5, theme_mode=self._theme_mode)
            pb.clicked.connect(lambda _=False, p=pct: self._apply_preset_percentage(p))
            pr_row.addWidget(pb)
        dl.addLayout(pr_row)

        self.btn_fit_pane = QPushButton("Fit to Pane Width")
        self.btn_fit_pane.setFixedHeight(26)
        style_cyber_button(self.btn_fit_pane, "aurora", compact=False, radius=6, theme_mode=self._theme_mode)
        self.btn_fit_pane.clicked.connect(self._apply_preset_fit_pane)
        dl.addWidget(self.btn_fit_pane)
        itl.addWidget(dim_card)
        itl.addStretch()
        self.inspector_tabs.addTab(img_tab, "Image & Resize")
        sl.addWidget(self.inspector_tabs, 1)

        # Collapsible shortcuts legend (collapsed by default)
        self.btn_toggle_keys = QPushButton("▸ ⌨️ Shortcuts")
        self.btn_toggle_keys.setCheckable(True)
        self.btn_toggle_keys.clicked.connect(self._toggle_shortcuts_card)
        style_cyber_button(self.btn_toggle_keys, "indigo", compact=True, radius=5, theme_mode=self._theme_mode)
        sl.addWidget(self.btn_toggle_keys)

        self.lbl_keys_body = QLabel(
            "<b>V</b> Select • <b>P</b> Pen • <b>H</b> Highlight • <b>L</b> Line • <b>A</b> Arrow<br>"
            "<b>C</b> Circle • <b>R</b> Rect • <b>T</b> Text • <b>N</b> Step • <b>X</b> Redact<br>"
            "<b>S</b> Spot • <b>K</b> Crop • <b>I</b> Pick • <b>G</b> Grid • <b>F9</b> Panel<br>"
            "<b>Ctrl+D</b> Dup • <b>Ctrl+]/[</b> Z-Order • <b>Space+Drag</b> Pan"
        )
        self.lbl_keys_body.setStyleSheet("font-size: 7.5pt; padding: 4px 6px;")
        self.lbl_keys_body.hide()
        sl.addWidget(self.lbl_keys_body)

        body_splitter.addWidget(self.side_panel)
        body_splitter.setSizes([720, 276])
        main_layout.addWidget(body_splitter, 1)

    def _setup_dimensions_only_ui(self, main_layout: QVBoxLayout) -> None:
        header_frame = CyberRainbowBorderFrame(self._cyber_clock, radius=10.0, phase_offset=0.1)
        hl = QVBoxLayout(header_frame)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(4)
        top = QHBoxLayout()
        lbl_title = QLabel("📐 IMAGE RESIZER")
        lbl_title.setStyleSheet("font-weight: 800; font-size: 11pt; color: #38bdf8;")
        top.addWidget(lbl_title)
        top.addStretch()
        self.btn_ok = QPushButton("OK"); self.btn_ok.clicked.connect(self.accept)
        style_cyber_button(self.btn_ok, "emerald", compact=True, radius=6, theme_mode=self._theme_mode)
        top.addWidget(self.btn_ok)
        self.btn_cancel = QPushButton("Cancel"); self.btn_cancel.clicked.connect(self.reject)
        style_cyber_button(self.btn_cancel, "crimson", compact=True, radius=6, theme_mode=self._theme_mode)
        top.addWidget(self.btn_cancel)
        hl.addLayout(top)
        self.lbl_info = QLabel(f"Original: <b>{self._orig_w} × {self._orig_h} px</b> | Current: <b>{self._curr_w} × {self._curr_h} px</b>")
        hl.addWidget(self.lbl_info)
        main_layout.addWidget(header_frame)

        main_layout.addWidget(CyberNeonLine(self._cyber_clock, Qt.Horizontal, thickness=2, phase_offset=0.35))

        form_card = CyberRainbowBorderFrame(self._cyber_clock, radius=10.0, phase_offset=0.5)
        fcl = QVBoxLayout(form_card)
        fcl.setContentsMargins(12, 10, 12, 10)
        form = QFormLayout()
        self.spin_width = QSpinBox(); self.spin_width.setRange(20, 5000); self.spin_width.setSingleStep(10); self.spin_width.setSuffix(" px"); self.spin_width.setValue(self._curr_w)
        self.spin_width.valueChanged.connect(self._on_width_changed)
        self.spin_height = QSpinBox(); self.spin_height.setRange(20, 5000); self.spin_height.setSingleStep(10); self.spin_height.setSuffix(" px"); self.spin_height.setValue(self._curr_h)
        self.spin_height.valueChanged.connect(self._on_height_changed)
        form.addRow("Width:", self.spin_width)
        form.addRow("Height:", self.spin_height)
        fcl.addLayout(form)
        self.chk_lock_aspect = QCheckBox("🔗 Lock aspect ratio")
        self.chk_lock_aspect.setChecked(True)
        fcl.addWidget(self.chk_lock_aspect)
        main_layout.addWidget(form_card)

        preset_box = CyberRainbowBorderFrame(self._cyber_clock, radius=10.0, phase_offset=0.8)
        pl = QHBoxLayout(preset_box)
        pl.setContentsMargins(12, 10, 12, 10)
        for (label, pct), tk in zip([("25%", 0.25), ("50%", 0.50), ("75%", 0.75), ("100%", 1.0)], ["cyan", "emerald", "sunset", "magenta"]):
            b = QPushButton(label); b.setFixedHeight(28)
            style_cyber_button(b, tk, compact=True, radius=6, theme_mode=self._theme_mode)
            b.clicked.connect(lambda _=False, p=pct: self._apply_preset_percentage(p))
            pl.addWidget(b)
        self.btn_fit_pane = QPushButton("Fit to Pane Width"); self.btn_fit_pane.setFixedHeight(28)
        style_cyber_button(self.btn_fit_pane, "aurora", compact=True, radius=6, theme_mode=self._theme_mode)
        self.btn_fit_pane.clicked.connect(self._apply_preset_fit_pane)
        pl.addWidget(self.btn_fit_pane)
        main_layout.addWidget(preset_box)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+R"), self, self._on_rotate_90)
        QShortcut(QKeySequence("Ctrl+Z"), self, self._on_undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, self._on_redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self._on_redo)
        QShortcut(QKeySequence("Ctrl+C"), self, lambda: self.canvas and not self._is_text_input_focused() and self.canvas.copy_selected_items())
        QShortcut(QKeySequence("Ctrl+V"), self, lambda: self.canvas and not self._is_text_input_focused() and self.canvas.paste_from_clipboard_or_internal())
        QShortcut(QKeySequence("Ctrl+D"), self, lambda: self.canvas and self.canvas.duplicate_selected_items())
        QShortcut(QKeySequence("Ctrl+]"), self, lambda: self.canvas and self.canvas.bring_forward())
        QShortcut(QKeySequence("Ctrl+["), self, lambda: self.canvas and self.canvas.send_backward())
        QShortcut(QKeySequence("Ctrl+Shift+]"), self, lambda: self.canvas and self.canvas.bring_to_front())
        QShortcut(QKeySequence("Ctrl+Shift+["), self, lambda: self.canvas and self.canvas.send_to_back())
        QShortcut(QKeySequence("Ctrl++"), self, self._on_zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, self._on_zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, self._on_zoom_out)
        QShortcut(QKeySequence("Ctrl+0"), self, self._on_zoom_reset)
        QShortcut(QKeySequence("Ctrl+1"), self, self._on_zoom_actual)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self, self._on_copy_image)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self, self._on_save_image_as)
        QShortcut(QKeySequence("F9"), self, self._toggle_inspector)
        QShortcut(QKeySequence("F11"), self, self._toggle_maximize)

    def _on_escape_pressed(self) -> None:
        if self.canvas is not None:
            if self.canvas.is_inline_text_active():
                self.canvas.cancel_inline_text()
                return
            if self.canvas._active_tool == ImageAnnotationCanvas.TOOL_CROP:
                self.canvas.cancel_crop()
                return
            if self.canvas.get_selected_items():
                self.canvas.set_selected_items([])
                return
        self.reject()

    # -- Dynamic Row 2 context bar ---------------------------------------------
    def _update_context_bar_visibility(self, tool_name: str) -> None:
        if not hasattr(self, "grp_stroke"):
            return
        t = tool_name
        sel_types = {it.item_type for it in (self.canvas.get_selected_items() if self.canvas else [])}
        show_stroke = t in (
            ImageAnnotationCanvas.TOOL_PEN,
            ImageAnnotationCanvas.TOOL_HIGHLIGHTER,
            ImageAnnotationCanvas.TOOL_LINE,
            ImageAnnotationCanvas.TOOL_ARROW,
            ImageAnnotationCanvas.TOOL_CIRCLE,
            ImageAnnotationCanvas.TOOL_RECTANGLE,
        ) or bool(sel_types & {AnnotationItem.TYPE_PEN, AnnotationItem.TYPE_LINE, AnnotationItem.TYPE_ARROW, AnnotationItem.TYPE_CIRCLE, AnnotationItem.TYPE_RECTANGLE})
        show_arrow = t == ImageAnnotationCanvas.TOOL_ARROW or AnnotationItem.TYPE_ARROW in sel_types
        show_shape = t in (ImageAnnotationCanvas.TOOL_RECTANGLE, ImageAnnotationCanvas.TOOL_CIRCLE) or bool(sel_types & {AnnotationItem.TYPE_RECTANGLE, AnnotationItem.TYPE_CIRCLE})
        show_text = t == ImageAnnotationCanvas.TOOL_TEXT or AnnotationItem.TYPE_TEXT in sel_types
        show_step = t == ImageAnnotationCanvas.TOOL_STEP or AnnotationItem.TYPE_STEP in sel_types
        show_redact = t == ImageAnnotationCanvas.TOOL_REDACT or AnnotationItem.TYPE_REDACT in sel_types
        show_spot = t == ImageAnnotationCanvas.TOOL_SPOTLIGHT or AnnotationItem.TYPE_SPOTLIGHT in sel_types
        show_crop = t == ImageAnnotationCanvas.TOOL_CROP

        self.grp_stroke.setVisible(show_stroke and not show_crop)
        self.grp_arrow.setVisible(show_arrow and not show_crop)
        self.grp_shape.setVisible(show_shape and not show_crop)
        self.spin_corner_radius.setVisible(t == ImageAnnotationCanvas.TOOL_RECTANGLE or AnnotationItem.TYPE_RECTANGLE in sel_types)
        self.grp_text.setVisible(show_text and not show_crop)
        self.grp_step.setVisible(show_step and not show_crop)
        self.grp_redact.setVisible(show_redact and not show_crop)
        self.grp_spotlight.setVisible(show_spot and not show_crop)
        self.grp_crop.setVisible(show_crop)

    # -- Slots & Helpers -------------------------------------------------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._has_shown:
            self._has_shown = True
            if self._image and not self._image.isNull():
                self.setWindowState(self.windowState() | Qt.WindowMaximized)
                if hasattr(self, "btn_maximize"):
                    self.btn_maximize.setText("❐")
            animate_dialog_show(self)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if hasattr(self, "btn_maximize"):
            is_max = self.isMaximized() or bool(self.windowState() & Qt.WindowMaximized)
            self.btn_maximize.setText("❐" if is_max else "⛶")

    def _toggle_maximize(self) -> None:
        if self.isMaximized() or bool(self.windowState() & Qt.WindowMaximized):
            self.setWindowState(self.windowState() & ~Qt.WindowMaximized)
            if self.isVisible():
                self.showNormal()
            if hasattr(self, "btn_maximize"):
                self.btn_maximize.setText("⛶")
        else:
            self.setWindowState(self.windowState() | Qt.WindowMaximized)
            if self.isVisible():
                self.showMaximized()
            if hasattr(self, "btn_maximize"):
                self.btn_maximize.setText("❐")

    def _toggle_inspector(self) -> None:
        if not hasattr(self, "side_panel"):
            return
        vis = self.side_panel.isHidden()
        self.side_panel.setVisible(vis)
        if hasattr(self, "btn_toggle_inspector"):
            self.btn_toggle_inspector.setChecked(vis)
        self._persist_prefs()

    def _toggle_shortcuts_card(self) -> None:
        vis = self.lbl_keys_body.isHidden()
        self.lbl_keys_body.setVisible(vis)
        self.btn_toggle_keys.setText(("▾ " if vis else "▸ ") + "⌨️ Shortcuts")

    def _set_canvas_tool(self, tool_name: str) -> None:
        if self.canvas:
            self.canvas.set_tool(tool_name)

    def _set_canvas_color(self, color: QColor) -> None:
        if self.canvas:
            self.canvas.set_color(color)

    def _choose_custom_color(self) -> None:
        if not self.canvas:
            return
        chosen = pick_cyber_color(self.canvas._current_color, self, "Choose Custom Annotation Color")
        if chosen.isValid():
            self._set_canvas_color(chosen)

    def _set_stroke_width(self, width: int) -> None:
        if self.canvas:
            self.canvas.set_stroke_width(width)

    def _on_dash_toggled(self, checked: bool) -> None:
        if self.canvas:
            self.canvas.set_stroke_style("dashed" if checked else "solid")

    def _on_font_size_changed(self, size: int) -> None:
        if self.canvas:
            self.canvas.set_font_size(size)

    def _on_grid_toggled(self, checked: bool) -> None:
        if self.canvas:
            self.canvas.set_show_grid(checked)
        self._persist_prefs()

    def _on_zoom_in(self) -> None:
        if self.canvas:
            self.canvas.zoom_in()

    def _on_zoom_out(self) -> None:
        if self.canvas:
            self.canvas.zoom_out()

    def _on_zoom_reset(self) -> None:
        if self.canvas:
            self.canvas.reset_zoom()

    def _on_zoom_actual(self) -> None:
        if self.canvas:
            self.canvas.zoom_to_actual_pixels()

    def _on_zoom_changed(self, factor: float) -> None:
        if hasattr(self, "lbl_zoom_val"):
            self.lbl_zoom_val.setText(f"{int(round(factor * 100))}%")
        self._update_cyber_hud_status()

    def _on_undo(self) -> None:
        if self.canvas:
            self.canvas.undo()
            self._update_cyber_hud_status()

    def _on_redo(self) -> None:
        if self.canvas:
            self.canvas.redo()
            self._update_cyber_hud_status()

    def _on_reset(self) -> None:
        if self.canvas:
            self.canvas.reset_image()
            self._update_cyber_hud_status()

    def _on_rotate_90(self) -> None:
        if self.canvas:
            self.canvas.rotate_selected_item(90.0)

    def _on_z_action(self, action: str) -> None:
        if not self.canvas:
            return
        if action == "front":
            self.canvas.bring_to_front()
        elif action == "up":
            self.canvas.bring_forward()
        elif action == "down":
            self.canvas.send_backward()
        elif action == "back":
            self.canvas.send_to_back()

    def _on_burn_redactions(self) -> None:
        if not self.canvas or not self.canvas.has_unburned_redactions():
            return
        res = QMessageBox.warning(
            self,
            "Burn-in Redactions Permanently?",
            "This permanently bakes Blur / Pixelate / Blackout regions into the base image "
            "and clears Undo history so unredacted pixels cannot be recovered.\n\n"
            "Non-redaction layers (arrows, shapes, text) stay editable.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.canvas.burn_in_redactions()
            self._sync_burn_button_state()

    def _on_copy_image(self) -> None:
        if not self.canvas:
            return
        img = self.canvas.get_annotated_image()
        if not img.isNull():
            QApplication.clipboard().setImage(img)
            self._show_toast("📋 Copied edited image")

    def _on_save_image_as(self) -> None:
        if not self.canvas:
            return
        img = self.canvas.get_annotated_image()
        if img.isNull():
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Edited Image As",
            "screenshot.png",
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg)",
        )
        if path:
            fmt = "JPEG" if path.lower().endswith((".jpg", ".jpeg")) else "PNG"
            img.save(path, fmt, 85 if fmt == "JPEG" else -1)
            self._show_toast("💾 Saved image")

    def _pick_pad_color(self) -> None:
        if not self.canvas:
            return
        col = pick_cyber_color(QColor(self.canvas.get_transforms().pad_color), self, "Canvas Padding Color")
        if col.isValid():
            self.canvas.set_padding_and_border(pad_color=col.name(QColor.HexRgb))

    def _pick_border_color(self) -> None:
        if not self.canvas:
            return
        col = pick_cyber_color(QColor(self.canvas.get_transforms().border_color), self, "Framing Border Color")
        if col.isValid():
            self.canvas.set_padding_and_border(border_color=col.name(QColor.HexRgb))

    def _on_canvas_selection_changed(self) -> None:
        if self.canvas is None:
            return
        self._update_context_bar_visibility(self.canvas._active_tool)
        self._sync_layers_panel()

    def _on_canvas_items_changed(self) -> None:
        self._sync_layers_panel()
        self._sync_burn_button_state()
        if self.canvas is not None and hasattr(self, "spin_step_num"):
            self.spin_step_num.blockSignals(True)
            self.spin_step_num.setValue(self.canvas.get_next_step_number())
            self.spin_step_num.blockSignals(False)

    def _on_cursor_pos_changed(self, x: int, y: int) -> None:
        self._cursor_xy = (x, y)
        if not self._transient_toast:
            self._update_cyber_hud_status()

    def _on_canvas_dims_changed(self, new_w: int, new_h: int) -> None:
        if new_w > 0 and new_h > 0:
            self._orig_w = new_w
            self._orig_h = new_h
            self._aspect_ratio = new_w / new_h
            if hasattr(self, "lbl_info"):
                self.lbl_info.setText(f"Original: <b>{new_w} × {new_h} px</b>")
            self._updating = True
            try:
                self.spin_width.setValue(new_w)
                self.spin_height.setValue(new_h)
            finally:
                self._updating = False

    def _sync_layers_panel(self) -> None:
        if self.layers_panel is not None and self.canvas is not None:
            self.layers_panel.sync_from_canvas(self.canvas.get_items(), self.canvas.get_selected_items())

    def _sync_burn_button_state(self) -> None:
        if hasattr(self, "btn_burn_redactions") and self.canvas is not None:
            has_red = self.canvas.has_unburned_redactions()
            self.btn_burn_redactions.setVisible(has_red)
            self.btn_burn_redactions.setEnabled(has_red)

    def _show_toast(self, msg: str) -> None:
        self._transient_toast = msg
        self._toast_timer.start(2600)
        self._update_cyber_hud_status()

    def _clear_toast(self) -> None:
        self._transient_toast = ""
        self._update_cyber_hud_status()

    def _update_cyber_hud_status(self, tool_name: Optional[str] = None) -> None:
        if not hasattr(self, "lbl_cyber_hud_status"):
            return
        if self._transient_toast:
            self.lbl_cyber_hud_status.setText(self._transient_toast)
            return
        active_tool = tool_name or (self.canvas._active_tool if self.canvas else ImageAnnotationCanvas.TOOL_PEN)
        label, accent = self._TOOL_HUD_LABELS.get(active_tool, ("✏️ NEON PEN", "#f472b6"))
        zoom_pct = int(round(self.canvas.get_zoom_factor() * 100)) if self.canvas else 100
        xy_txt = f"  ({self._cursor_xy[0]},{self._cursor_xy[1]})" if self._cursor_xy else ""
        self.lbl_cyber_hud_status.setText(f"{label}  •  {zoom_pct}%{xy_txt}")
        fg = "#0f172a" if self._theme_mode == "light" else accent
        self.lbl_cyber_hud_status.setStyleSheet(
            f"font-family: Consolas, monospace; font-size: 8.2pt; font-weight: 700; color: {fg}; background: transparent;"
        )

    def _sync_toolbar_tool_buttons(self, tool_name: str) -> None:
        if not hasattr(self, "btn_tool_select"):
            return
        mapping = {
            ImageAnnotationCanvas.TOOL_SELECT: self.btn_tool_select,
            ImageAnnotationCanvas.TOOL_PEN: self.btn_tool_pen,
            ImageAnnotationCanvas.TOOL_HIGHLIGHTER: self.btn_tool_highlighter,
            ImageAnnotationCanvas.TOOL_LINE: self.btn_tool_line,
            ImageAnnotationCanvas.TOOL_ARROW: self.btn_tool_arrow,
            ImageAnnotationCanvas.TOOL_CIRCLE: self.btn_tool_circle,
            ImageAnnotationCanvas.TOOL_RECTANGLE: self.btn_tool_rect,
            ImageAnnotationCanvas.TOOL_TEXT: self.btn_tool_text,
            ImageAnnotationCanvas.TOOL_STEP: self.btn_tool_step,
            ImageAnnotationCanvas.TOOL_REDACT: self.btn_tool_redact,
            ImageAnnotationCanvas.TOOL_SPOTLIGHT: self.btn_tool_spotlight,
            ImageAnnotationCanvas.TOOL_CROP: self.btn_tool_crop,
            ImageAnnotationCanvas.TOOL_EYEDROPPER: self.btn_tool_eyedropper,
        }
        btn = mapping.get(tool_name)
        if btn is not None:
            btn.setChecked(True)
        self._update_context_bar_visibility(tool_name)
        self._update_cyber_hud_status(tool_name)

    def _apply_styling(self, theme_mode: Optional[str] = None) -> None:
        from src.ui.styles.theme_qss import build_resize_image_dialog_stylesheet

        mode = theme_mode if theme_mode is not None else getattr(getattr(self, "_fx_config", None), "theme_mode", "dark")
        self.setStyleSheet(build_resize_image_dialog_stylesheet(mode))
        for btn in self._toolbar_text_buttons:
            btn.setMinimumWidth(btn.sizeHint().width())

    def _on_width_changed(self, new_w: int) -> None:
        if self._updating or not self.chk_lock_aspect.isChecked():
            return
        self._updating = True
        try:
            self.spin_height.setValue(max(20, int(round(new_w / self._aspect_ratio))))
        finally:
            self._updating = False

    def _on_height_changed(self, new_h: int) -> None:
        if self._updating or not self.chk_lock_aspect.isChecked():
            return
        self._updating = True
        try:
            self.spin_width.setValue(max(20, int(round(new_h * self._aspect_ratio))))
        finally:
            self._updating = False

    def _apply_preset_percentage(self, pct: float) -> None:
        self._updating = True
        try:
            self.spin_width.setValue(max(20, int(round(self._orig_w * pct))))
            self.spin_height.setValue(max(20, int(round(self._orig_h * pct))))
        finally:
            self._updating = False

    def _apply_preset_fit_pane(self) -> None:
        self._updating = True
        try:
            target_w = max(50, min(self._orig_w, self._max_pane_w))
            self.spin_width.setValue(target_w)
            self.spin_height.setValue(max(20, int(round(target_w / self._aspect_ratio))))
        finally:
            self._updating = False

    # -- Public Result APIs ----------------------------------------------------
    def get_dimensions(self) -> Tuple[int, int]:
        return self.spin_width.value(), self.spin_height.value()

    def was_image_annotated(self) -> bool:
        return self.canvas.was_annotated() if self.canvas else False

    def get_annotated_image(self) -> Optional[QImage]:
        return self.canvas.get_annotated_image() if self.canvas else None

    def get_edit_state_json(self) -> str:
        return self.canvas.export_edit_state_json() if self.canvas else ""

    def get_original_image(self) -> Optional[QImage]:
        return self.canvas.get_original_image() if self.canvas else None

    def was_redactions_burned(self) -> bool:
        return self.canvas.was_redactions_burned() if self.canvas else False


# Backward-compatible alias
ImageEditorDialog = ResizeImageDialog
