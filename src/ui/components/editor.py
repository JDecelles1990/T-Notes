"""Customized QTextEdit for rich text, screenshots, drag-drop, and clickable links."""

import base64
from dataclasses import replace as _dc_replace
import html as html_stdlib
import math
import uuid
from datetime import datetime
from pathlib import Path
import random
import re
import time
from typing import Dict, Optional, Tuple
from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QEvent,
    QIODevice,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSignalBlocker,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QKeyEvent,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QShortcut,
    QTextBlock,
    QTextBlockFormat,
    QTextBlockUserData,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextFrameFormat,
    QTextImageFormat,
    QTextLength,
    QTextTable,
    QTextTableCellFormat,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QMenu,
    QMessageBox,
    QTextEdit,
    QToolTip,
)
from src.core.constants import LOCAL_IMAGE_URL_PREFIX, LOG_BADGES
from src.ui.components.cyber_popup_chrome import pick_cyber_color
from src.core.bookmarks_and_column_ops import (
    ColumnTransformSpec,
    apply_column_transform,
    extract_bookmarked_text,
    find_next_bookmark_line,
)
from src.core.editor_performance import compute_telemetry_debounce_ms
from src.core.editor_power_ops import (
    EditorPowerOpsConfig,
    duplicate_selected_lines,
    find_occurrence_spans,
    move_selected_lines,
    normalize_highlight_needle,
    remove_duplicate_lines,
    remove_empty_lines,
    resolve_auto_wrap_pair,
    sanitize_editor_power_ops_config,
    sort_lines,
    trim_trailing_whitespace,
)
from src.core.notepadpp_features_config import (
    NotepadPPFeaturesConfig,
    sanitize_notepadpp_features_config,
)
from src.core.iridescent_fx import (
    KeystrokePulse,
    TypingSpark,
    VisualEffectsConfig,
    build_iridescent_gradient_stops,
    compute_caret_opacity,
    compute_pulse_state,
    compute_spark_state,
    compute_specular_position,
    get_fx_multipliers,
    sanitize_visual_effects_config,
    spawn_typing_sparks,
    step_typing_sparks,
)
from src.core.kaomoji_bank import format_kaomoji_line, random_single_kaomoji
from src.core.kaomoji_colorizer import colorize_kaomoji_line, normalize_kaomoji_color_mode
from src.core.smart_select import compute_next_select_all_action
from src.core.tts_reader_state import resolve_word_jump_target
from src.core.table_clipboard import (
    ParsedTable,
    build_empty_table,
    parse_and_sanitize_html_table,
    parse_plain_text_table,
    render_external_html_table,
    render_markdown_table,
    render_tnotes_table_html,
    render_tsv_table,
)
from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    EDITOR_SELECTION_AI_ACTION_IDS,
    ChecklistConversionResult,
    SelectionSnapshot,
    get_action_spec,
    is_selection_snapshot_valid,
    normalize_qt_text,
)
from src.core.autocomplete_engine import (
    BILINGUAL_IT_GLOSSARY,
    AutocompleteConfig,
    CustomDictionaryEntry,
    extract_word_prefix,
    fold_text,
    normalize_dictionary_candidate,
    parse_custom_dictionary,
    rank_suggestions,
    sanitize_autocomplete_config,
    tokenize_document_words,
)
from src.core.spellcheck_engine import (
    BilingualSpellChecker,
    SpellCheckConfig,
    extract_whitelist_tokens,
    get_shared_spellchecker,
    is_spellchecker_available,
    sanitize_spellcheck_config,
)
from src.services.image_service import ImageService
from src.services.ollama_action_service import (
    convert_selection_to_checklists,
    run_text_action,
)
from src.services.ollama_client import OllamaClient
from src.ui.components.aurora_tooltip import hide_aurora_tooltip, show_aurora_tooltip
from src.ui.components.autocomplete_popup import AutocompletePopup
from src.ui.components.document_map import DocumentMapWidget
from src.ui.components.line_number_gutter import LineNumberGutter
from src.ui.components.iridescent_glass_menu import (
    IridescentGlassMenu,
    is_global_glass_menu_enabled,
)
from src.ui.components.neon_scrollbar import (
    IridescentScrollBar,
    _is_offscreen_qt,
    get_global_visual_effects_config,
    install_iridescent_scrollbars,
    is_global_iridescent_fx_enabled,
)
from src.ui.components.ollama_context_menu import OllamaContextMenuController
from src.ui.dialogs.ai_selection_preview_dialog import AiSelectionPreviewDialog
from src.ui.dialogs.column_editor_dialog import ColumnEditorDialog
from src.ui.dialogs.resize_image_dialog import ResizeImageDialog
from src.ui.dialogs.screenshot_ocr_dialog import ScreenshotOcrDialog
from src.ui.components.find_replace_bar import FindReplaceBar
from src.ui.components.floating_tts_pill import FloatingTtsPill
from src.ui.components.selection_mini_bar import SelectionMiniBar


class _TicketBlockUserData(QTextBlockUserData):
    """Non-destructive per-block metadata attached inside QTextDocument (survives edits & detach/dock)."""

    def __init__(self, *, bookmarked: bool = False) -> None:
        super().__init__()
        self.bookmarked: bool = bool(bookmarked)


class TechPadEditor(QTextEdit):
    """Custom editor with image clipboard/drop capture, clickable links, and auto-save signaling."""

    content_modified = Signal(int)     # Emits scratchpad_id
    image_inserted = Signal(str)       # Emits image_name
    move_tab_requested = Signal(int)   # Emits relative delta (-1 for left, +1 for right)
    switch_tab_requested = Signal(int) # Emits relative delta (-1 for previous, +1 for next)
    checklist_stats_changed = Signal(int, int, int)  # Emits scratchpad_id, completed, total
    editor_focused = Signal(int)                      # Emits scratchpad_id when focus enters editor
    drag_state_changed = Signal(bool)                 # Emits True while left-button drag selecting
    add_custom_dictionary_requested = Signal(str)     # Emits normalized selection text for custom dictionary
    spellcheck_word_ignored = Signal(str)             # Emits word ignored for the current session
    bookmarks_changed = Signal()                      # Emits when line bookmarks change on active document

    URL_PATTERN = re.compile(r'((?:https?://|www\.)[^\s<>"\'\)]+)', re.IGNORECASE)
    CHECKBOX_UNCHECKED_HTML = '<a href="task://toggle" style="color: #4ade80; text-decoration: none; font-family: Consolas, monospace; font-size: 13px; font-weight: bold;">[ ]</a>&nbsp;'
    CHECKBOX_CHECKED_HTML = '<a href="task://toggle" style="color: #4ade80; text-decoration: none; font-family: Consolas, monospace; font-size: 13px; font-weight: bold;">[✔]</a>&nbsp;'
    AUTO_DIVIDER_PATTERN = re.compile(r"^([-_=*])\1{2,}$")
    AUTO_DIVIDER_STYLES: Dict[str, str] = {
        "-": "1px solid #64748B",
        "_": "3px solid #38BDF8",
        "=": "3px double #818CF8",
        "*": "2px dotted #F472B6",
    }
    ROUNDED_BOX_BORDER_HEX: str = "#38bdf8"
    ROUNDED_BOX_BG_HEX: str = "#1e293b"
    DATA_TABLE_PROP: int = int(QTextFormat.Property.UserProperty) + 201
    DATA_TABLE_BG_HEX: str = "#111827"
    DATA_TABLE_HEADER_BG_HEX: str = "#1e293b"
    DATA_TABLE_BORDER_HEX: str = "#334155"
    DATA_TABLE_HEADER_BORDER_HEX: str = "#475569"
    CLI_CODE_BG_HEX: str = "#252526"

    MIN_ZOOM_LEVEL: int = -8
    MAX_ZOOM_LEVEL: int = 25
    MAX_TYPING_SPARKS: int = 18
    MAX_KEYSTROKE_PULSES: int = 4

    def __init__(self, scratchpad_id: int, image_service: ImageService, parent=None):
        super().__init__(parent)
        self.scratchpad_id = scratchpad_id
        self.image_service = image_service

        # In-memory dictionary holding unsaved image bytes {image_name: bytes}
        self.in_memory_images: Dict[str, bytes] = {}
        # Pending non-destructive edit metadata {image_name: {"original_image_data": bytes, "edit_state_json": str}}
        self.in_memory_image_edits: Dict[str, Dict[str, Any]] = {}
        self._pressed_anchor = ""
        self._pressed_pos: QPoint = QPoint()

        # Zoom level tracking (-8 to +25 steps relative to base font styling)
        self._zoom_level: int = 0
        self._is_formatting: bool = False
        self._content_loaded: bool = True
        self._loading_content: bool = False
        self._is_mouse_dragging: bool = False
        self._last_hover_cursor_shape: Optional[Qt.CursorShape] = None
        self._last_hover_tooltip: str = ""
        self._kaomoji_color_mode: Optional[str] = None
        self._last_ctrl_a_empty_cell: Optional[tuple[int, int, int]] = None

        # Coalesce checklist tab-badge scans off keystroke hot paths
        self._checklist_scan_timer = QTimer(self)
        self._checklist_scan_timer.setSingleShot(True)
        self._checklist_scan_timer.timeout.connect(self._emit_checklist_stats)

        # Floating Word-style mini formatting bar on text selection
        self._selection_mini_bar: Optional[SelectionMiniBar] = None
        self._mini_bar_timer = QTimer(self)
        self._mini_bar_timer.setSingleShot(True)
        self._mini_bar_timer.setInterval(120)
        self._mini_bar_timer.timeout.connect(self._on_selection_mini_bar_timeout)
        self.selectionChanged.connect(self._on_selection_changed_for_mini_bar)

        # Image selection & interactive resize tracking
        self._selected_image_pos: Optional[int] = None
        self._is_resizing_image: bool = False
        self._resize_start_pos: QPoint = QPoint()
        self._resize_orig_width: int = 0
        self._resize_orig_height: int = 0
        self._resize_current_width: int = 0
        self._resize_current_height: int = 0
        self._resize_aspect_ratio: float = 1.0

        self._user_hscroll_active: bool = False
        self._clamping_hscroll: bool = False
        self._bound_hbar = None
        self._bound_vbar = None
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        install_iridescent_scrollbars(
            self,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self._bind_horizontal_scrollbar(self.horizontalScrollBar())
        self._bind_vertical_scrollbar(self.verticalScrollBar())
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.viewport().installEventFilter(self)
        self.textChanged.connect(self._on_text_changed)
        self.cursorPositionChanged.connect(self._on_cursor_or_focus)

        # Iridescent Shining Caret state & dirty-rect animation timer
        self._caret_phase: float = 0.0
        self._last_caret_activity_ts: float = time.monotonic()
        self._last_caret_dirty_rect: QRect = QRect()
        self._typing_sparks: list[TypingSpark] = []
        self._keystroke_pulses: list[KeystrokePulse] = []
        self._last_spark_dirty_rect: QRect = QRect()
        self._iridescent_caret_enabled: bool = False
        self._typing_sparks_enabled: bool = True
        self._fx_config: VisualEffectsConfig = get_global_visual_effects_config()
        self._fx_multipliers: dict[str, float] = get_fx_multipliers(self._fx_config)
        self._caret_anim_timer = QTimer(self)
        self._caret_anim_timer.setInterval(33)
        self._caret_anim_timer.timeout.connect(self._on_caret_anim_tick)
        self.apply_visual_effects(self._fx_config)

        # In-Note Floating Find & Replace Bar
        self._find_in_progress: bool = False
        self._find_extra_selections: list = []
        self._tts_extra_selections: list = []
        self._tts_coordinator: Optional[Any] = None
        self._tts_pill: Optional[FloatingTtsPill] = None
        self._tts_user_scroll_pause_until: float = 0.0
        self._tts_ctrl_hover_active: bool = False
        self.find_replace_bar = FindReplaceBar(self)
        self._ollama_controller: Optional[OllamaContextMenuController] = None
        self._ollama_client_factory: Optional[Callable[[], OllamaClient]] = None
        self._active_ai_preview_dialog: Optional[AiSelectionPreviewDialog] = None
        self._active_screenshot_ocr_dialog: Optional[ScreenshotOcrDialog] = None

        # Notepad++-style Text Auto-Completion (debounced 80 ms word indexer, zero focus steal)
        self._autocomplete_config: AutocompleteConfig = AutocompleteConfig()
        self._custom_dictionary_entries: list[CustomDictionaryEntry] = []
        self._custom_dictionary_folded: set[str] = set()
        self._ticket_word_cache: list[str] = []
        self._completion_context_provider: Optional[Callable[[], tuple[list[str], list[str]]]] = None
        self._autocomplete_popup: Optional[AutocompletePopup] = None
        self._word_index_timer = QTimer(self)
        self._word_index_timer.setSingleShot(True)
        self._word_index_timer.setInterval(80)
        self._word_index_timer.timeout.connect(self._rebuild_ticket_word_cache)

        # Notepad++ Pass 1: Line Numbers Gutter, Smart Occurrence Highlighting, Line Ops & Auto-Wrap
        self._notepadpp_features_config: NotepadPPFeaturesConfig = NotepadPPFeaturesConfig()
        self._power_ops_config: EditorPowerOpsConfig = EditorPowerOpsConfig()
        self._bookmark_extra_selections: list = []
        self._diff_extra_selections: list = []
        self._spellcheck_config: SpellCheckConfig = SpellCheckConfig()
        self._spellchecker: BilingualSpellChecker = get_shared_spellchecker()
        self._spellcheck_selections: list = []
        self._spellcheck_active_spans: list[tuple[int, int, str]] = []
        self._spellcheck_custom_whitelist: set[str] = set()
        self._spellcheck_company_provider: Optional[Callable[[], list[str]]] = None
        self._spellcheck_company_cache: Optional[set[str]] = None
        self._spellcheck_timer = QTimer(self)
        self._spellcheck_timer.setSingleShot(True)
        self._spellcheck_timer.setInterval(400)
        self._spellcheck_timer.timeout.connect(self._run_spellcheck_pass)
        self._smart_highlight_selections: list = []
        self._smart_highlight_timer = QTimer(self)
        self._smart_highlight_timer.setSingleShot(True)
        self._smart_highlight_timer.setInterval(60)
        self._smart_highlight_timer.timeout.connect(self._update_smart_highlights)
        self.selectionChanged.connect(self._on_selection_changed_for_smart_highlight)
        self._line_number_gutter = LineNumberGutter(self)
        self._document_map = DocumentMapWidget(self)
        self.apply_notepadpp_features_config(self._notepadpp_features_config)

        # Keyboard Zoom Shortcuts (Ctrl++, Ctrl+=, Ctrl+-, Ctrl+0)
        QShortcut(QKeySequence("Ctrl++"), self, self.zoom_in, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+="), self, self.zoom_in, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+-"), self, self.zoom_out, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+0"), self, self.reset_zoom, context=Qt.WidgetWithChildrenShortcut)

    # -- Zoom & Navigation Controls --------------------------------------------
    def zoom_in(self, steps: int = 1) -> None:
        """Zooms into editor text by steps (up to MAX_ZOOM_LEVEL)."""
        if self._zoom_level < self.MAX_ZOOM_LEVEL:
            applied = min(steps, self.MAX_ZOOM_LEVEL - self._zoom_level)
            self.zoomIn(applied)
            self._zoom_level += applied
            if hasattr(self, "_line_number_gutter"):
                self._line_number_gutter.update_width(force=True)
            self._show_zoom_indicator()

    def zoom_out(self, steps: int = 1) -> None:
        """Zooms out of editor text by steps (down to MIN_ZOOM_LEVEL)."""
        if self._zoom_level > self.MIN_ZOOM_LEVEL:
            applied = min(steps, self._zoom_level - self.MIN_ZOOM_LEVEL)
            self.zoomOut(applied)
            self._zoom_level -= applied
            if hasattr(self, "_line_number_gutter"):
                self._line_number_gutter.update_width(force=True)
            self._show_zoom_indicator()

    def reset_zoom(self) -> None:
        """Resets editor zoom level back to 100% (default base styling)."""
        if self._zoom_level > 0:
            self.zoomOut(self._zoom_level)
        elif self._zoom_level < 0:
            self.zoomIn(-self._zoom_level)
        self._zoom_level = 0
        if hasattr(self, "_line_number_gutter"):
            self._line_number_gutter.update_width(force=True)
        self._show_zoom_indicator()

    def get_zoom_level(self) -> int:
        return self._zoom_level

    def get_zoom_percentage(self) -> int:
        return max(20, int(round(100 * (10 + self._zoom_level) / 10.0)))

    def _show_zoom_indicator(self) -> None:
        pct = self.get_zoom_percentage()
        msg = f"🔍 Editor Zoom: {pct}% (Ctrl+0 to reset • Shift+Wheel to zoom)"
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar"):
                parent_win.status_bar.showMessage(msg, 1500)

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Handles horizontal scrolling with Ctrl+Shift+Wheel, editor zoom with Shift+Wheel, and fast vertical scroll with Ctrl+Wheel."""
        mods = event.modifiers()
        has_ctrl = bool(mods & Qt.ControlModifier)
        has_shift = bool(mods & Qt.ShiftModifier)

        # 1. Horizontal scroll with Ctrl+Shift+Wheel
        if has_ctrl and has_shift:
            dy = event.angleDelta().y()
            dx = event.angleDelta().x()
            if dy != 0:
                # Vertical wheel rolled with Ctrl+Shift: Up -> Scroll Left, Down -> Scroll Right
                step_px = int(round(-dy * 0.5))
                if step_px == 0:
                    step_px = -1 if dy > 0 else 1
                hbar = self.horizontalScrollBar()
                self._user_hscroll_active = True
                hbar.setValue(hbar.value() + step_px)
                self._user_hscroll_active = hbar.value() > 0
            elif dx != 0:
                # Dedicated horizontal wheel/tilt: Right -> Scroll Right, Left -> Scroll Left
                step_px = int(round(dx * 0.5))
                if step_px == 0:
                    step_px = 1 if dx > 0 else -1
                hbar = self.horizontalScrollBar()
                self._user_hscroll_active = True
                hbar.setValue(hbar.value() + step_px)
                self._user_hscroll_active = hbar.value() > 0
            event.accept()
            return

        # 2. Zoom in / Zoom out with Shift+Wheel (without Ctrl)
        if has_shift and not has_ctrl:
            dy = event.angleDelta().y()
            if dy > 0:
                self.zoom_in()
            elif dy < 0:
                self.zoom_out()
            event.accept()
            return

        # 3. Ctrl+Wheel (without Shift) -> Fast vertical scroll (Qt page step)
        # 4. Standard Wheel (no modifiers) -> Normal vertical scroll
        if event.angleDelta().y() != 0:
            self._tts_user_scroll_pause_until = time.monotonic() + 2.5
        self.hide_autocomplete_popup()
        self.hide_selection_mini_bar()
        super().wheelEvent(event)

    # -- Iridescent Shining Caret Lifecycle & Dirty-Rect Repaint -----------------
    def is_iridescent_caret_enabled(self) -> bool:
        """Returns whether the custom animated iridescent caret is enabled."""
        return self._iridescent_caret_enabled

    def is_typing_sparks_enabled(self) -> bool:
        """Returns whether typing sparks and keystroke glow are enabled."""
        return bool(self._typing_sparks_enabled)

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        """Applies granular VisualEffectsConfig to caret, typing sparks, multipliers, and scrollbars."""
        sanitized = sanitize_visual_effects_config(config)
        self._fx_config = sanitized
        self._fx_multipliers = get_fx_multipliers(sanitized)
        caret_on = bool(sanitized.iridescent_caret_enabled) and not _is_offscreen_qt()
        self._typing_sparks_enabled = bool(sanitized.typing_sparks_enabled) and caret_on
        self.set_iridescent_caret_enabled(caret_on)
        if not self._typing_sparks_enabled:
            self.clear_typing_sparks()
        for sb in (self.verticalScrollBar(), self.horizontalScrollBar()):
            if isinstance(sb, IridescentScrollBar):
                sb.apply_visual_effects(sanitized)
        if getattr(self, "_tts_pill", None) is not None:
            self._tts_pill.apply_theme(sanitized.theme_mode)
        if getattr(self, "_autocomplete_popup", None) is not None:
            self._autocomplete_popup.apply_theme(sanitized.theme_mode)
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.apply_visual_effects(sanitized)
        if getattr(self, "_document_map", None) is not None:
            self._document_map.apply_theme(sanitized.theme_mode)
        if getattr(self, "_smart_highlight_selections", None):
            self._update_smart_highlights()

    def set_iridescent_caret_enabled(self, enabled: bool) -> None:
        """Toggles the custom iridescent caret and suppresses/restores native cursorWidth."""
        self._iridescent_caret_enabled = bool(enabled)
        self.setCursorWidth(0 if self._iridescent_caret_enabled else 2)
        if self._iridescent_caret_enabled:
            self._last_caret_activity_ts = time.monotonic()
            self._sync_caret_timer_state()
            self._request_caret_repaint()
        else:
            self.stop_caret_animation()

    def stop_caret_animation(self) -> None:
        """Stops the caret timer immediately, clears active sparks, and invalidates local dirty rect."""
        if hasattr(self, "_caret_anim_timer"):
            self._caret_anim_timer.stop()
        self.clear_typing_sparks()
        self._request_caret_repaint()

    def clear_typing_sparks(self) -> None:
        """Clears active typing sparks and keystroke pulses immediately."""
        if hasattr(self, "_typing_sparks"):
            self._typing_sparks.clear()
        if hasattr(self, "_keystroke_pulses"):
            self._keystroke_pulses.clear()
        prev_spark = getattr(self, "_last_spark_dirty_rect", QRect())
        if not prev_spark.isEmpty():
            self.viewport().update(prev_spark)
        self._last_spark_dirty_rect = QRect()

    @staticmethod
    def _is_spark_trigger_key(event: QKeyEvent) -> bool:
        """True only for actual text-editing keystrokes (ignores Ctrl/Alt/Meta shortcuts and arrows)."""
        mods = event.modifiers()
        if mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if event.key() in (
            Qt.Key_Return,
            Qt.Key_Enter,
            Qt.Key_Space,
            Qt.Key_Backspace,
            Qt.Key_Delete,
        ):
            return True
        text = event.text()
        return bool(text) and any(ch.isprintable() for ch in text)

    def _emit_typing_spark(self) -> None:
        """Spawns capped keystroke aura and prism micro-sparks around the current caret."""
        if (
            not getattr(self, "_iridescent_caret_enabled", False)
            or not getattr(self, "_typing_sparks_enabled", True)
            or self.isReadOnly()
            or _is_offscreen_qt()
        ):
            return
        cr = self.cursorRect()
        if cr.isNull() or cr.height() <= 0:
            return
        now = time.monotonic()
        self._typing_sparks, self._keystroke_pulses = step_typing_sparks(
            self._typing_sparks, self._keystroke_pulses, now
        )
        cx = float(cr.left()) + 1.25
        cy = float(cr.top()) + float(max(12, cr.height())) * 0.5
        spark_scale = self._fx_multipliers.get("spark_count_scale", 1.0)
        spark_count = max(1, int(round(3 * spark_scale)))
        pulse, sparks = spawn_typing_sparks(
            cx,
            cy,
            self._caret_phase,
            now,
            count=spark_count,
            theme=self._fx_config.theme_mode,
        )
        self._keystroke_pulses.append(pulse)
        self._typing_sparks.extend(sparks)
        if len(self._keystroke_pulses) > self.MAX_KEYSTROKE_PULSES:
            self._keystroke_pulses = self._keystroke_pulses[-self.MAX_KEYSTROKE_PULSES :]
        if len(self._typing_sparks) > self.MAX_TYPING_SPARKS:
            self._typing_sparks = self._typing_sparks[-self.MAX_TYPING_SPARKS :]
        self._request_caret_repaint()

    def setReadOnly(self, ro: bool) -> None:
        super().setReadOnly(ro)
        if hasattr(self, "_caret_anim_timer"):
            self._sync_caret_timer_state()

    def _compute_caret_dirty_rect(self) -> QRect:
        cr = self.cursorRect()
        if cr.isNull() or cr.height() <= 0:
            return QRect()
        return QRect(
            cr.left(),
            cr.top(),
            max(3, cr.width()),
            max(12, cr.height()),
        ).adjusted(-8, -8, 8, 8)

    def _compute_spark_dirty_rect(self, now: Optional[float] = None) -> QRect:
        sparks = getattr(self, "_typing_sparks", ())
        pulses = getattr(self, "_keystroke_pulses", ())
        if not sparks and not pulses:
            return QRect()
        ts = time.monotonic() if now is None else now
        bounds = QRectF()
        for pulse in pulses:
            rad, alpha = compute_pulse_state(pulse, ts)
            if alpha <= 0.0:
                continue
            r = QRectF(pulse.x - rad, pulse.y - rad, rad * 2.0, rad * 2.0)
            bounds = r if bounds.isEmpty() else bounds.united(r)
        for spark in sparks:
            sx, sy, dr, alpha = compute_spark_state(spark, ts)
            if alpha <= 0.0 or dr <= 0.0:
                continue
            pad = dr * 2.2
            r = QRectF(sx - pad, sy - pad, pad * 2.0, pad * 2.0)
            bounds = r if bounds.isEmpty() else bounds.united(r)
        if bounds.isEmpty():
            return QRect()
        return bounds.adjusted(-20.0, -20.0, 20.0, 20.0).toAlignedRect()

    def _request_caret_repaint(self) -> None:
        now = time.monotonic()
        cur_caret = self._compute_caret_dirty_rect()
        prev_caret = getattr(self, "_last_caret_dirty_rect", QRect())
        cur_spark = self._compute_spark_dirty_rect(now)
        prev_spark = getattr(self, "_last_spark_dirty_rect", QRect())

        dirty = QRect()
        for rect in (prev_caret, cur_caret, prev_spark, cur_spark):
            if not rect.isEmpty():
                dirty = rect if dirty.isEmpty() else dirty.united(rect)

        self._last_caret_dirty_rect = cur_caret
        self._last_spark_dirty_rect = cur_spark
        if not dirty.isEmpty():
            self.viewport().update(dirty)

    def _mark_caret_activity(self) -> None:
        self._last_caret_activity_ts = time.monotonic()
        if getattr(self, "_iridescent_caret_enabled", False):
            self._request_caret_repaint()

    def _sync_caret_timer_state(self) -> None:
        if not hasattr(self, "_caret_anim_timer"):
            return
        win = self.window()
        win_ok = win is None or (win.isVisible() and not win.isMinimized())
        want = (
            self._iridescent_caret_enabled
            and not self.isReadOnly()
            and self.hasFocus()
            and self.isVisible()
            and win_ok
            and not _is_offscreen_qt()
        )
        if want:
            if not self._caret_anim_timer.isActive():
                self._caret_anim_timer.start()
        else:
            if self._caret_anim_timer.isActive():
                self._caret_anim_timer.stop()

    def _on_caret_anim_tick(self) -> None:
        win = self.window()
        win_ok = win is None or (win.isVisible() and not win.isMinimized())
        if not (
            self._iridescent_caret_enabled
            and not self.isReadOnly()
            and self.hasFocus()
            and self.isVisible()
            and win_ok
            and not _is_offscreen_qt()
        ):
            self._caret_anim_timer.stop()
            return
        now = time.monotonic()
        self._typing_sparks, self._keystroke_pulses = step_typing_sparks(
            self._typing_sparks, self._keystroke_pulses, now
        )
        speed_mult = self._fx_multipliers.get("phase_speed_scale", 1.0)
        self._caret_phase = (self._caret_phase + 0.014 * speed_mult) % 1.0
        self._request_caret_repaint()

    def _paint_iridescent_caret(self, event) -> None:
        if (
            not getattr(self, "_iridescent_caret_enabled", False)
            or self.isReadOnly()
            or not self.hasFocus()
            or not self.isVisible()
            or self.textCursor().hasSelection()
        ):
            return

        cr = self.cursorRect()
        if cr.isNull() or cr.height() <= 0:
            return

        now = time.monotonic()
        self._typing_sparks, self._keystroke_pulses = step_typing_sparks(
            self._typing_sparks, self._keystroke_pulses, now
        )

        core_rect = QRectF(
            max(0.0, float(cr.left())),
            float(cr.top()),
            2.5,
            float(max(12, cr.height())),
        )
        bounds_rect = core_rect.adjusted(-8.0, -8.0, 8.0, 8.0).toAlignedRect()
        spark_rect = self._compute_spark_dirty_rect(now)
        paint_bounds = bounds_rect if spark_rect.isEmpty() else bounds_rect.united(spark_rect)
        if event is not None and not event.rect().isEmpty() and not event.rect().intersects(paint_bounds):
            return

        idle_s = max(0.0, now - self._last_caret_activity_ts)
        pulse_phase = ((idle_s - 0.45) / 1.4) % 1.0 if idle_s >= 0.45 else 0.0
        opacity = compute_caret_opacity(idle_s, pulse_phase)
        theme_mode = self._fx_config.theme_mode
        is_light = theme_mode == "light"
        stops = build_iridescent_gradient_stops(self._caret_phase, stop_count=5, theme=theme_mode)
        alpha_mult = self._fx_multipliers.get("alpha_scale", 1.0)
        halo_mult = self._fx_multipliers.get("halo_scale", 1.0)

        def _make_vert_grad(target: QRectF, alpha_scale: float) -> QLinearGradient:
            grad = QLinearGradient(target.topLeft(), target.bottomLeft())
            a = max(0, min(255, int(round(alpha_scale * opacity))))
            for pos, (r, g, b) in stops:
                grad.setColorAt(pos, QColor(r, g, b, a))
            return grad

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.NoPen)

        # Layer 0: Subtle Keystroke Aura & Prism Micro-Sparks underneath caret
        if getattr(self, "_typing_sparks_enabled", True):
            for pulse in self._keystroke_pulses:
                rad, p_alpha = compute_pulse_state(pulse, now)
                if p_alpha <= 0.005:
                    continue
                r, g, b = pulse.rgb
                center = QPointF(pulse.x, pulse.y)
                p_grad = QRadialGradient(center, rad)
                pulse_boost = 1.15 if is_light else 1.0
                p_grad.setColorAt(0.0, QColor(r, g, b, max(0, min(255, int(round(255.0 * p_alpha * alpha_mult * pulse_boost))))))
                p_grad.setColorAt(0.55, QColor(r, g, b, max(0, min(255, int(round(120.0 * p_alpha * alpha_mult * pulse_boost))))))
                p_grad.setColorAt(1.0, QColor(r, g, b, 0))
                painter.setBrush(p_grad)
                painter.drawEllipse(center, rad, rad)

            for spark in self._typing_sparks:
                sx, sy, dr, s_alpha = compute_spark_state(spark, now)
                if s_alpha <= 0.005 or dr <= 0.05:
                    continue
                r, g, b = spark.rgb
                center = QPointF(sx, sy)
                glow_r = dr * 2.2 * halo_mult
                s_grad = QRadialGradient(center, glow_r)
                s_grad.setColorAt(0.0, QColor(r, g, b, max(0, min(255, int(round((135.0 if is_light else 115.0) * s_alpha * alpha_mult))))))
                s_grad.setColorAt(1.0, QColor(r, g, b, 0))
                painter.setBrush(s_grad)
                painter.drawEllipse(center, glow_r, glow_r)

                painter.setBrush(QColor(r, g, b, max(0, min(255, int(round(235.0 * s_alpha * alpha_mult))))))
                painter.drawEllipse(center, dr, dr)

                glint_r = max(0.5, dr * 0.45)
                painter.setBrush(QColor(255, 255, 255, max(0, min(255, int(round(215.0 if is_light else 190.0 * s_alpha * alpha_mult))))))
                painter.drawEllipse(center, glint_r, glint_r)

        # Layer 1: Outer Halo (soft pastel bloom in light mode)
        hx = 3.0 * halo_mult
        hy = 2.0 * halo_mult
        halo_rect = core_rect.adjusted(-hx, -hy, hx, hy)
        halo_path = QPainterPath()
        halo_path.addRoundedRect(halo_rect, halo_rect.width() / 2.0, halo_rect.width() / 2.0)
        painter.fillPath(halo_path, _make_vert_grad(halo_rect, min(255.0, (56.0 if is_light else 42.0) * alpha_mult)))

        # Layer 2: Inner Glow
        glow_rect = core_rect.adjusted(-1.0, -1.0, 1.0, 1.0)
        glow_path = QPainterPath()
        glow_path.addRoundedRect(glow_rect, glow_rect.width() / 2.0, glow_rect.width() / 2.0)
        painter.fillPath(glow_path, _make_vert_grad(glow_rect, min(255.0, (132.0 if is_light else 110.0) * alpha_mult)))

        # Layer 3: Core Prism Beam
        core_path = QPainterPath()
        core_radius = core_rect.width() / 2.0
        core_path.addRoundedRect(core_rect, core_radius, core_radius)
        painter.fillPath(core_path, _make_vert_grad(core_rect, 255.0))

        # Layer 4: Travelling Specular Shine clipped to core pill
        painter.save()
        painter.setClipPath(core_path)
        spec_pos = compute_specular_position(self._caret_phase)
        spec_grad = QLinearGradient(core_rect.topLeft(), core_rect.bottomLeft())
        band = 0.20
        low = max(0.0, spec_pos - band)
        high = min(1.0, spec_pos + band)
        shine_alpha = max(0, min(255, int(round(215.0 * opacity * alpha_mult))))
        spec_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        if low > 0.0:
            spec_grad.setColorAt(low, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(spec_pos, QColor(255, 255, 255, shine_alpha))
        if high < 1.0:
            spec_grad.setColorAt(high, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(core_rect, spec_grad)
        painter.restore()

        painter.end()
        self._last_caret_dirty_rect = self._compute_caret_dirty_rect()
        self._last_spark_dirty_rect = self._compute_spark_dirty_rect(now)

    def _on_cursor_or_focus(self) -> None:
        self._mark_caret_activity()
        if self._is_at_anchor_right_boundary(self.textCursor()):
            self._reset_anchor_format()
        if getattr(self, "_find_in_progress", False):
            return
        if hasattr(self, "find_replace_bar") and self.find_replace_bar and self.find_replace_bar.isVisible():
            return
        if not self.hasFocus():
            self.setFocus()

    def _bind_horizontal_scrollbar(self, hbar) -> None:
        old_hbar = getattr(self, "_bound_hbar", None)
        if old_hbar is hbar:
            return
        if old_hbar is not None:
            try:
                old_hbar.valueChanged.disconnect(self._on_horizontal_scroll_changed)
            except (RuntimeError, TypeError):
                pass
        self._bound_hbar = hbar
        if hbar is not None:
            hbar.valueChanged.connect(self._on_horizontal_scroll_changed)

    def setHorizontalScrollBar(self, scrollbar) -> None:  # noqa: N802
        super().setHorizontalScrollBar(scrollbar)
        self._bind_horizontal_scrollbar(scrollbar)

    def _bind_vertical_scrollbar(self, vbar) -> None:
        old_vbar = getattr(self, "_bound_vbar", None)
        if old_vbar is vbar:
            return
        if old_vbar is not None:
            try:
                old_vbar.valueChanged.disconnect(self._on_vertical_scroll_for_spellcheck)
            except (RuntimeError, TypeError):
                pass
        self._bound_vbar = vbar
        if vbar is not None:
            vbar.valueChanged.connect(self._on_vertical_scroll_for_spellcheck)

    def setVerticalScrollBar(self, scrollbar) -> None:  # noqa: N802
        super().setVerticalScrollBar(scrollbar)
        self._bind_vertical_scrollbar(scrollbar)

    def _on_vertical_scroll_for_spellcheck(self, _value: int) -> None:
        if not getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled:
            return
        if not getattr(self, "_content_loaded", True):
            return
        timer = getattr(self, "_spellcheck_timer", None)
        if timer is not None and not timer.isActive():
            timer.start(150)

    def _on_horizontal_scroll_changed(self, value: int) -> None:
        if getattr(self, "_clamping_hscroll", False):
            return
        if value == 0:
            self._user_hscroll_active = False
            return
        if not getattr(self, "_user_hscroll_active", False):
            hbar = self.horizontalScrollBar()
            if hbar is not None:
                self._clamping_hscroll = True
                try:
                    hbar.setValue(0)
                finally:
                    self._clamping_hscroll = False
                vp = self.viewport()
                if vp is not None:
                    vp.update()

    def reset_horizontal_scroll(self) -> None:
        """Clears any unintended horizontal scroll offset so line 0 stays flush beside the gutter."""
        self._user_hscroll_active = False
        hbar = self.horizontalScrollBar()
        if hbar is not None and hbar.value() != 0:
            self._clamping_hscroll = True
            try:
                hbar.setValue(0)
            finally:
                self._clamping_hscroll = False
            vp = self.viewport()
            if vp is not None:
                vp.update()

    def sync_editor_overlays(self, *, force: bool = False) -> None:
        """Re-verifies gutter/minimap viewport margins, overlay geometry, and document wrap width."""
        gutter = getattr(self, "_line_number_gutter", None)
        if gutter is not None:
            gutter.update_width(force=force)
            gutter.update_geometry()
        doc_map = getattr(self, "_document_map", None)
        if doc_map is not None:
            doc_map.update_margin(force=force)
            doc_map.update_geometry()
        self.sync_document_width()

    def sync_document_width(self) -> None:
        """Ensures WidgetWidth wrapping and syncs textWidth only when visible and viewport width changes (> 1 px)."""
        if not getattr(self, "_content_loaded", True):
            return
        if self.lineWrapMode() != QTextEdit.LineWrapMode.WidgetWidth:
            self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        if self.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if not getattr(self, "_user_hscroll_active", False):
            hbar = self.horizontalScrollBar()
            if hbar is not None and hbar.value() != 0:
                self.reset_horizontal_scroll()
        if not self.isVisible():
            return
        vw = self.viewport().width()
        doc = self.document()
        if doc is None or vw <= 0:
            return
        target = float(max(1, vw))
        if abs(doc.textWidth() - target) <= 1.0:
            return
        doc.setTextWidth(target)

    def setDocument(self, document) -> None:
        if hasattr(self, "_spellcheck_timer"):
            self._spellcheck_timer.stop()
            self._spellcheck_company_cache = None
        if hasattr(self, "_spellcheck_selections"):
            self._spellcheck_selections = []
            self._spellcheck_active_spans = []
        if hasattr(self, "_smart_highlight_selections"):
            self._smart_highlight_selections = []
        if hasattr(self, "_diff_extra_selections"):
            self._diff_extra_selections = []
        if hasattr(self, "_find_extra_selections"):
            self._find_extra_selections = []
        if hasattr(self, "_tts_extra_selections"):
            self._tts_extra_selections = []
        if hasattr(self, "_bookmark_extra_selections"):
            self._bookmark_extra_selections = []
        # Clear Qt's internal extraSelections list while the previous QTextDocument is still alive
        # to avoid Qt C++ dereferencing dangling cursors after setDocument() replaces it.
        self.setExtraSelections([])
        super().setDocument(document)
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.rebind_document()
        if getattr(self, "_document_map", None) is not None:
            self._document_map.rebind_document()
        if hasattr(self, "_bookmark_extra_selections"):
            self._refresh_bookmark_highlights()
            self.bookmarks_changed.emit()
        if hasattr(self, "_spellcheck_timer"):
            if self._spellcheck_config.enabled and self.isVisible() and getattr(self, "_content_loaded", True):
                self._schedule_spellcheck(150)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.StyleChange,
            QEvent.Type.FontChange,
            QEvent.Type.Polish,
            QEvent.Type.PolishRequest,
        ):
            self.sync_editor_overlays(force=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.sync_editor_overlays()
        self.reset_horizontal_scroll()
        self._sync_caret_timer_state()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.resume_animation()
        if getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled and getattr(self, "_content_loaded", True):
            self._schedule_spellcheck(150)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync_editor_overlays()
        if not getattr(self, "_user_hscroll_active", False):
            self.reset_horizontal_scroll()
        if hasattr(self, "find_replace_bar") and self.find_replace_bar and self.find_replace_bar.isVisible():
            self.find_replace_bar.reposition()
        if getattr(self, "_tts_pill", None) is not None and self._tts_pill.isVisible():
            self._tts_pill.reposition()

    # -- TTS Ticket Reader Integration (Non-Destructive Highlighting & Pill) ----

    def set_tts_coordinator(self, coordinator: Any) -> None:
        self._tts_coordinator = coordinator

    def get_tts_coordinator(self) -> Any:
        if self._tts_coordinator is not None:
            return self._tts_coordinator
        win = self.window()
        if win is not None:
            return getattr(win, "tts_coordinator", None)
        return None

    def ensure_tts_pill(self) -> FloatingTtsPill:
        if self._tts_pill is None:
            pill = FloatingTtsPill(self)
            pill.apply_theme(self._fx_config.theme_mode)
            self._tts_pill = pill
        return self._tts_pill

    def reset_tts_scroll_pause(self) -> None:
        self._tts_user_scroll_pause_until = 0.0

    def _refresh_extra_selections(self) -> None:
        """Merges Bookmarks -> Split-View Diff -> Spell-Check -> Smart Occurrence -> Find/Replace -> TTS."""
        doc = self.document()
        raw = (
            list(getattr(self, "_bookmark_extra_selections", ()))
            + list(getattr(self, "_diff_extra_selections", ()))
            + list(getattr(self, "_spellcheck_selections", ()))
            + list(getattr(self, "_smart_highlight_selections", ()))
            + list(getattr(self, "_find_extra_selections", ()))
            + list(getattr(self, "_tts_extra_selections", ()))
        )
        if doc is not None:
            merged = [
                sel
                for sel in raw
                if not sel.cursor.isNull() and sel.cursor.document() is doc
            ]
        else:
            merged = raw
        self.setExtraSelections(merged)

    # -- Offline Bilingual (EN/FR) Spell-Checker (Non-Destructive ExtraSelection) --
    _SPELLCHECK_MONO_FAMILIES: tuple[str, ...] = (
        "consolas",
        "courier new",
        "courier",
        "monospace",
        "cascadia",
        "fira code",
        "jetbrains mono",
    )

    def get_spellcheck_config(self) -> SpellCheckConfig:
        return self._spellcheck_config

    def _clear_spellcheck_selections(self) -> None:
        had_items = bool(getattr(self, "_spellcheck_selections", None))
        self._spellcheck_selections = []
        self._spellcheck_active_spans = []
        if had_items:
            self._refresh_extra_selections()

    def _prune_stale_spellcheck_selections(self) -> None:
        """Drops collapsed or mismatched spell-check ExtraSelections immediately on edits."""
        sels = getattr(self, "_spellcheck_selections", None)
        spans = getattr(self, "_spellcheck_active_spans", None)
        if not sels or not spans:
            return
        kept_sels: list = []
        kept_spans: list[tuple[int, int, str]] = []
        changed = len(sels) != len(spans)
        for sel, span in zip(sels, spans):
            cur = sel.cursor
            if not cur.isNull() and cur.hasSelection() and cur.selectedText() == span[2]:
                kept_sels.append(sel)
                kept_spans.append(span)
            else:
                changed = True
        if changed:
            self._spellcheck_selections = kept_sels
            self._spellcheck_active_spans = kept_spans
            self._refresh_extra_selections()

    def _schedule_spellcheck(self, delay_ms: int = 400) -> None:
        if not getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled:
            return
        if not getattr(self, "_content_loaded", True) or not is_spellchecker_available():
            return
        timer = getattr(self, "_spellcheck_timer", None)
        if timer is not None:
            timer.start(max(1, int(delay_ms)))

    def apply_spellcheck_config(self, config: SpellCheckConfig) -> None:
        """Applies SpellCheckConfig live without mutating QTextDocument HTML or dirty state."""
        cfg = sanitize_spellcheck_config(config)
        self._spellcheck_config = cfg
        if not cfg.enabled or not is_spellchecker_available():
            if hasattr(self, "_spellcheck_timer"):
                self._spellcheck_timer.stop()
            self._clear_spellcheck_selections()
            return
        if getattr(self, "_content_loaded", True) and not getattr(self, "_loading_content", False):
            self.run_spellcheck_now()

    def set_spellcheck_company_provider(
        self,
        provider: Optional[Callable[[], list[str]]],
    ) -> None:
        """Installs a callback returning linked company/contact terms without SQL in the editor."""
        self._spellcheck_company_provider = provider
        self._spellcheck_company_cache = None

    def refresh_spellcheck_company_context(self) -> None:
        """Invalidates cached company/contact whitelist terms and re-checks if active."""
        self._spellcheck_company_cache = None
        if (
            getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled
            and getattr(self, "_content_loaded", True)
            and self.isVisible()
        ):
            self.run_spellcheck_now()

    def _get_spellcheck_company_whitelist(self) -> set[str]:
        if self._spellcheck_company_cache is not None:
            return self._spellcheck_company_cache
        provider = getattr(self, "_spellcheck_company_provider", None)
        if not callable(provider):
            self._spellcheck_company_cache = set()
            return self._spellcheck_company_cache
        try:
            raw_terms = provider() or ()
            self._spellcheck_company_cache = extract_whitelist_tokens(raw_terms)
        except Exception:
            self._spellcheck_company_cache = set()
        return self._spellcheck_company_cache

    def _is_spellcheck_skipped_block(self, block: QTextBlock) -> bool:
        """True for dividers, 1x1 CLI code blocks, #252526 code containers, and pure monospace code lines."""
        if not block.isValid():
            return True
        if self._is_divider_block(block):
            return True
        if self._find_cli_code_block_range(block) is not None:
            return True

        tbl = QTextCursor(block).currentTable()
        if tbl is not None and tbl.rows() == 1 and tbl.columns() == 1:
            tbl_fmt = tbl.format()
            tbl_bg = tbl_fmt.background().color().name().lower()
            cell_bg = tbl.cellAt(0, 0).format().background().color().name().lower()
            if self.CLI_CODE_BG_HEX in (tbl_bg, cell_bg):
                return True
            if self._find_rounded_box_on_table(tbl) is None and not self._is_data_table(tbl):
                return True

        # Skip pure monospace <pre>/<code> blocks (ignoring task://toggle anchors so checklists still get checked)
        has_alpha_non_anchor = False
        all_mono = True
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                txt = frag.text()
                cf = frag.charFormat()
                if not cf.isAnchor() and any(ch.isalpha() for ch in txt):
                    has_alpha_non_anchor = True
                    fam = str(cf.font().family() or "").lower()
                    is_mono = any(
                        m in fam for m in self._SPELLCHECK_MONO_FAMILIES
                    ) or bool(cf.fontFixedPitch())
                    if not is_mono:
                        all_mono = False
                        break
            it += 1
        return bool(has_alpha_non_anchor and all_mono)

    def _get_spellcheck_block_range(self, buffer_blocks: int = 25) -> tuple[int, int]:
        doc = self.document()
        if doc is None or doc.blockCount() <= 0:
            return (0, -1)
        last_doc_idx = doc.blockCount() - 1
        vp = self.viewport()
        if vp is None or not self.isVisible() or vp.height() <= 0:
            return (0, min(last_doc_idx, max(0, buffer_blocks * 2)))
        top_blk = self.cursorForPosition(QPoint(4, 2)).block()
        bot_blk = self.cursorForPosition(QPoint(4, max(2, vp.height() - 2))).block()
        first_idx = top_blk.blockNumber() if top_blk.isValid() else 0
        last_idx = bot_blk.blockNumber() if bot_blk.isValid() else last_doc_idx
        if last_idx < first_idx:
            first_idx, last_idx = last_idx, first_idx
        return (
            max(0, first_idx - buffer_blocks),
            min(last_doc_idx, last_idx + buffer_blocks),
        )

    def run_spellcheck_now(self) -> None:
        """Cancels any pending debounce timer and immediately runs viewport spell-checking."""
        timer = getattr(self, "_spellcheck_timer", None)
        if timer is not None:
            timer.stop()
        self._run_spellcheck_pass()

    def _run_spellcheck_pass(self) -> None:
        cfg = getattr(self, "_spellcheck_config", SpellCheckConfig())
        if (
            not cfg.enabled
            or not is_spellchecker_available()
            or not getattr(self, "_content_loaded", True)
            or getattr(self, "_loading_content", False)
        ):
            self._clear_spellcheck_selections()
            return

        doc = self.document()
        if doc is None or doc.blockCount() <= 0:
            self._clear_spellcheck_selections()
            return

        first_idx, last_idx = self._get_spellcheck_block_range(buffer_blocks=25)
        if last_idx < first_idx:
            self._clear_spellcheck_selections()
            return

        whitelist = self._spellcheck_custom_whitelist | self._get_spellcheck_company_whitelist()
        fmt = QTextCharFormat()
        fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SpellCheckUnderline)
        fmt.setUnderlineColor(QColor("#ff5370"))

        new_selections: list = []
        new_spans: list[tuple[int, int, str]] = []
        max_pos = max(0, doc.characterCount() - 1)

        blk = doc.findBlockByNumber(first_idx)
        while blk.isValid() and blk.blockNumber() <= last_idx:
            if not self._is_spellcheck_skipped_block(blk):
                blk_text = blk.text()
                if blk_text:
                    spans = self._spellchecker.find_misspellings(
                        blk_text,
                        language=cfg.language,
                        extra_whitelist=whitelist,
                    )
                    blk_pos = blk.position()
                    for span in spans:
                        doc_start = max(0, min(blk_pos + span.start, max_pos))
                        doc_end = max(doc_start, min(doc_start + span.length, max_pos))
                        if doc_end <= doc_start:
                            continue
                        cur = QTextCursor(doc)
                        cur.setPosition(doc_start)
                        cur.setPosition(doc_end, QTextCursor.MoveMode.KeepAnchor)
                        sel = QTextEdit.ExtraSelection()
                        sel.cursor = cur
                        sel.format = fmt
                        new_selections.append(sel)
                        new_spans.append((doc_start, doc_end, span.word))
            blk = blk.next()

        self._spellcheck_selections = new_selections
        self._spellcheck_active_spans = new_spans
        self._refresh_extra_selections()

    def _find_misspelled_span_at_pos(self, pos: QPoint) -> Optional[tuple[int, int, str]]:
        spans = getattr(self, "_spellcheck_active_spans", ())
        if not spans:
            return None
        click_pos = self.cursorForPosition(pos).position()
        for start, end, word in spans:
            if start <= click_pos < end:
                return (start, end, word)
        for start, end, word in spans:
            if click_pos == end:
                return (start, end, word)
        return None

    def _replace_misspelled_span(self, doc_start: int, doc_end: int, replacement: str) -> bool:
        """Replaces only [doc_start, doc_end] in one undo step while preserving character formatting."""
        if self.isReadOnly() or not replacement:
            return False
        doc = self.document()
        if doc is None:
            return False
        max_pos = max(0, doc.characterCount() - 1)
        start = max(0, min(int(doc_start), max_pos))
        end = max(start, min(int(doc_end), max_pos))
        if end <= start:
            return False

        # Probe char format from inside the misspelled word (not before it)
        probe = QTextCursor(doc)
        probe.setPosition(start)
        probe.setPosition(min(start + 1, end), QTextCursor.MoveMode.KeepAnchor)
        preserved_fmt = QTextCharFormat(probe.charFormat())

        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText(replacement, preserved_fmt)
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.run_spellcheck_now()
        return True

    def _ignore_spellcheck_word_for_session(self, word: str) -> None:
        if not word:
            return
        self._spellchecker.ignore_for_session(word)
        self.run_spellcheck_now()
        self.spellcheck_word_ignored.emit(word)

    def _apply_merged_extra_selections(self) -> None:
        self._refresh_extra_selections()

    def set_diff_highlights(self, line_highlights: list, inline_spans: list) -> None:
        """Applies non-destructive Split-View Diff line and inline ExtraSelections."""
        doc = self.document()
        if doc is None:
            return
        selections: list = []

        line_colors = {
            "removed": QColor(251, 113, 133, 43),   # rgba(251, 113, 133, 0.17)
            "added": QColor(52, 211, 153, 43),     # rgba(52, 211, 153, 0.17)
            "changed": QColor(251, 191, 36, 36),   # rgba(251, 191, 36, 0.14)
        }
        inline_colors = {
            "removed": QColor(251, 113, 133, 92),  # rgba(251, 113, 133, 0.36)
            "added": QColor(52, 211, 153, 92),     # rgba(52, 211, 153, 0.36)
        }

        for hl in line_highlights or ():
            blk = doc.findBlockByNumber(int(hl.line_index))
            if not blk.isValid():
                continue
            bg = line_colors.get(hl.kind)
            if bg is None:
                continue
            cur = QTextCursor(blk)
            cur.clearSelection()
            fmt = QTextCharFormat()
            fmt.setBackground(bg)
            fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
            sel = QTextEdit.ExtraSelection()
            sel.cursor = cur
            sel.format = fmt
            selections.append(sel)

        for sp in inline_spans or ():
            blk = doc.findBlockByNumber(int(sp.line_index))
            if not blk.isValid():
                continue
            bg = inline_colors.get(sp.kind)
            if bg is None:
                continue
            blk_len = len(blk.text())
            s_col = max(0, min(int(sp.start_col), blk_len))
            e_col = max(s_col, min(int(sp.end_col), blk_len))
            if e_col <= s_col:
                continue
            cur = QTextCursor(doc)
            cur.setPosition(blk.position() + s_col)
            cur.setPosition(blk.position() + e_col, QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setBackground(bg)
            sel = QTextEdit.ExtraSelection()
            sel.cursor = cur
            sel.format = fmt
            selections.append(sel)

        self._diff_extra_selections = selections
        self._refresh_extra_selections()

    def clear_diff_highlights(self) -> None:
        """Clears Split-View Diff ExtraSelections without mutating the document."""
        if getattr(self, "_diff_extra_selections", None):
            self._diff_extra_selections = []
            self._refresh_extra_selections()

    def scroll_to_line(self, line_index: int) -> None:
        """Scrolls viewport cleanly to line_index without altering document content or dirty state."""
        doc = self.document()
        if doc is None or doc.blockCount() <= 0:
            return
        clamped = max(0, min(int(line_index), doc.blockCount() - 1))
        blk = doc.findBlockByNumber(clamped)
        if not blk.isValid():
            return
        cur = QTextCursor(blk)
        rect = self.cursorRect(cur)
        vbar = self.verticalScrollBar()
        if vbar is None:
            return
        vp_h = self.viewport().height()
        target = vbar.value() + rect.top() - max(24, vp_h // 4)
        vbar.setValue(max(vbar.minimum(), min(vbar.maximum(), int(target))))

    def set_find_extra_selections(self, selections: list) -> None:
        self._find_extra_selections = list(selections or ())
        self._apply_merged_extra_selections()

    def set_tts_highlight(self, doc_start: int, doc_end: int, *, paused: bool = False) -> None:
        """Highlights a spoken word via ExtraSelection without mutating QTextDocument or undo stack."""
        doc = self.document()
        if doc is None:
            return
        max_pos = max(0, doc.characterCount() - 1)
        start = max(0, min(int(doc_start), max_pos))
        end = max(start, min(int(doc_end), max_pos))
        if end <= start:
            self.clear_tts_highlight()
            return

        temp_cur = QTextCursor(doc)
        temp_cur.setPosition(start)
        temp_cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)

        fmt = QTextCharFormat()
        if paused:
            fmt.setBackground(QColor(168, 85, 247, 66))  # rgba(168, 85, 247, 0.26)
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            fmt.setUnderlineColor(QColor("#C084FC"))
        else:
            fmt.setBackground(QColor(56, 249, 255, 77))  # rgba(56, 249, 255, 0.30)
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            fmt.setUnderlineColor(QColor("#38F9FF"))

        sel = QTextEdit.ExtraSelection()
        sel.cursor = temp_cur
        sel.format = fmt
        self._tts_extra_selections = [sel]
        self._apply_merged_extra_selections()

        if not paused and time.monotonic() >= self._tts_user_scroll_pause_until:
            self._scroll_cursor_into_view_non_destructively(temp_cur)

    def _scroll_cursor_into_view_non_destructively(self, cursor: QTextCursor) -> None:
        vbar = self.verticalScrollBar()
        if vbar is None or not self.isVisible():
            return
        vp = self.viewport()
        if vp is None or vp.height() <= 0:
            return
        rect = self.cursorRect(cursor)
        vp_h = vp.height()
        if rect.top() < 12:
            delta = rect.top() - 24
            vbar.setValue(max(vbar.minimum(), vbar.value() + delta))
        elif rect.bottom() > vp_h - 48:
            delta = rect.bottom() - (vp_h - 56)
            vbar.setValue(min(vbar.maximum(), vbar.value() + delta))

    def clear_tts_highlight(self) -> None:
        if getattr(self, "_tts_extra_selections", None):
            self._tts_extra_selections = []
            self._apply_merged_extra_selections()
        if getattr(self, "_tts_ctrl_hover_active", False):
            self._tts_ctrl_hover_active = False
            self._set_viewport_cursor_if_changed(Qt.IBeamCursor)
            self._set_tooltip_if_changed("")

    def _tts_read_selection_action(self) -> None:
        coord = self.get_tts_coordinator()
        if coord is None:
            return
        cur = self.textCursor()
        if cur.hasSelection():
            coord.read_selection(self.scratchpad_id, self, cur.selectionStart(), cur.selectionEnd())

    def _tts_resume_ticket_action(self) -> None:
        coord = self.get_tts_coordinator()
        if coord is None:
            return
        coord.read_whole_ticket(self.scratchpad_id, self, from_start=False)

    def _tts_read_whole_ticket_action(self) -> None:
        coord = self.get_tts_coordinator()
        if coord is None:
            return
        coord.read_whole_ticket(self.scratchpad_id, self, from_start=True)

    def show_find_replace(self, replace_mode: bool = False) -> None:
        selected = self.textCursor().selectedText()
        query = selected if (selected and "\u2029" not in selected and "\n" not in selected and len(selected) <= 60) else ""
        self.editor_focused.emit(self.scratchpad_id)
        self.find_replace_bar.show_bar(replace_mode=replace_mode, initial_query=query)

    def _on_text_changed(self) -> None:
        if self._is_formatting or getattr(self, "_loading_content", False):
            return
        if not getattr(self, "_content_loaded", True):
            return
        self.content_modified.emit(self.scratchpad_id)
        doc = self.document()
        char_count = doc.characterCount() if doc is not None else 0
        self._checklist_scan_timer.start(compute_telemetry_debounce_ms(char_count))
        if getattr(self, "_autocomplete_config", AutocompleteConfig()).enabled:
            self._word_index_timer.start(80)
        if getattr(self, "_bookmark_extra_selections", None):
            self._refresh_bookmark_highlights()
        self._prune_stale_spellcheck_selections()
        if getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled:
            self._schedule_spellcheck(400)

    _CONSTRAINED_STYLE_PROP_RE = re.compile(
        r"(?:^|;)\s*(?:width|max-width|min-width|margin-right|padding-right|margin-left|padding-left|float|position|table-layout)\s*:[^;]*",
        re.IGNORECASE,
    )
    _NOWRAP_STYLE_RE = re.compile(
        r"(?:^|;)\s*white-space\s*:\s*nowrap\b[^;]*",
        re.IGNORECASE,
    )
    _LAYOUT_TAG_RE = re.compile(
        r"<(?P<tag>body|div|p|span|section|article|main|table|tbody|thead|tfoot|tr|td|th|col|colgroup|ul|ol|li|blockquote|pre|h[1-6])\b(?P<attrs>[^>]*)>",
        re.IGNORECASE,
    )
    _ATTR_WIDTH_RE = re.compile(r'\s+width\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)', re.IGNORECASE)
    _NON_FULL_TABLE_WIDTH_RE = re.compile(
        r'\s+width\s*=\s*(?!"100%"|\'100%\'|100%(?=[\s>]))(?:"[^"]*"|\'[^\']*\'|[^\s>]+)',
        re.IGNORECASE,
    )
    _STYLE_ATTR_RE = re.compile(r'(\bstyle\s*=\s*)(["\'])(.*?)\2', re.IGNORECASE | re.DOTALL)

    _TABLE_BLOCK_RE = re.compile(r"<table\b[^>]*>(.*?)</table>", re.IGNORECASE | re.DOTALL)
    _TR_BLOCK_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.IGNORECASE | re.DOTALL)
    _CELL_BLOCK_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.IGNORECASE | re.DOTALL)

    @classmethod
    def _is_divider_table(cls, target) -> bool:
        """Returns True if target (HTML string, QTextTable, QTextBlock, or QTextCursor) is a horizontal divider rule."""
        if target is None:
            return False
        if isinstance(target, str):
            match = cls._TABLE_BLOCK_RE.fullmatch(target.strip())
            if not match:
                return False
            inner = match.group(1)
            if "<table" in inner.lower() or "border-bottom" not in inner.lower():
                return False
            rows = cls._TR_BLOCK_RE.findall(inner)
            if len(rows) != 1:
                return False
            cells = cls._CELL_BLOCK_RE.findall(rows[0])
            if len(cells) != 1:
                return False
            visible_text = re.sub(r"<[^>]+>", "", cells[0])
            visible_text = visible_text.replace("&nbsp;", "").replace("\xa0", "").strip()
            return visible_text == ""

        if isinstance(target, QTextCursor):
            tbl = target.currentTable()
        elif isinstance(target, QTextBlock):
            tbl = QTextCursor(target).currentTable() if target.isValid() else None
        elif isinstance(target, QTextTable):
            tbl = target
        else:
            return False

        if tbl is None or tbl.rows() != 1 or tbl.columns() != 1:
            return False
        if cls._find_rounded_box_on_table(tbl) is not None:
            return False

        cell = tbl.cellAt(0, 0)
        cell_fmt = cell.format().toTableCellFormat()
        if (
            cell_fmt.bottomBorder() <= 0
            or cell_fmt.bottomBorderStyle() == QTextFrameFormat.BorderStyle.BorderStyle_None
            or cell_fmt.topBorder() > 0
            or cell_fmt.leftBorder() > 0
            or cell_fmt.rightBorder() > 0
        ):
            return False

        blk = cell.firstCursorPosition().block()
        end_blk_num = cell.lastCursorPosition().block().blockNumber()
        parts: list[str] = []
        while blk.isValid() and blk.blockNumber() <= end_blk_num:
            parts.append(blk.text())
            blk = blk.next()
        visible_text = "".join(parts).replace("\xa0", "").strip()
        return visible_text == ""

    @classmethod
    def _is_divider_block(cls, block: QTextBlock) -> bool:
        """Returns True if block is a Word-style divider table or an <hr> horizontal ruler block."""
        if not block.isValid():
            return False
        if cls._is_divider_table(block):
            return True
        return block.blockFormat().hasProperty(
            QTextFormat.Property.BlockTrailingHorizontalRulerWidth
        )

    @staticmethod
    def _is_empty_root_block(block: QTextBlock) -> bool:
        """Returns True for an empty paragraph outside any QTextTable."""
        return (
            block.isValid()
            and QTextCursor(block).currentTable() is None
            and block.text() == ""
        )

    @staticmethod
    def _clear_divider_block_format(cursor: QTextCursor) -> None:
        """Clears any horizontal-ruler block format property from cursor's current block."""
        bf = cursor.blockFormat()
        if bf.hasProperty(QTextFormat.Property.BlockTrailingHorizontalRulerWidth):
            bf.clearProperty(QTextFormat.Property.BlockTrailingHorizontalRulerWidth)
            cursor.setBlockFormat(bf)

    @classmethod
    def _is_rounded_box_table(cls, table_html: str) -> bool:
        """Returns True if table_html represents a T-Notes rounded callout text box."""
        match = cls._TABLE_BLOCK_RE.fullmatch(table_html.strip())
        if not match:
            return False
        inner = match.group(1)
        lower_full = table_html.lower()
        if "<table" in inner.lower():
            return False
        if cls.ROUNDED_BOX_BORDER_HEX not in lower_full or cls.ROUNDED_BOX_BG_HEX not in lower_full:
            return False
        rows = cls._TR_BLOCK_RE.findall(inner)
        if len(rows) != 1:
            return False
        return len(cls._CELL_BLOCK_RE.findall(rows[0])) == 1

    @classmethod
    def _unwrap_single_column_tables(cls, html_content: str) -> str:
        """Unwraps single-column wrapper tables (Outlook/web pastes) into divs for full-width flow."""
        if "<table" not in html_content.lower():
            return html_content

        def _replace(match: re.Match) -> str:
            raw_tbl = match.group(0)
            if (
                cls._is_divider_table(raw_tbl)
                or cls._is_rounded_box_table(raw_tbl)
                or cls._is_data_table_html(raw_tbl)
                or cls.CLI_CODE_BG_HEX in raw_tbl.lower()
            ):
                return raw_tbl
            inner = match.group(1)
            if "<table" in inner.lower():
                return match.group(0)
            rows = cls._TR_BLOCK_RE.findall(inner)
            if not rows:
                return match.group(0)
            chunks: list[str] = []
            for row_html in rows:
                cells = cls._CELL_BLOCK_RE.findall(row_html)
                if len(cells) > 1:
                    return match.group(0)
                for cell_html in cells:
                    stripped = cell_html.strip()
                    if stripped:
                        chunks.append(f"<div>{stripped}</div>")
            return "\n".join(chunks) if chunks else ""

        cur = html_content
        for _ in range(4):
            nxt = cls._TABLE_BLOCK_RE.sub(_replace, cur)
            if nxt == cur:
                break
            cur = nxt
        return cur

    @classmethod
    def sanitize_layout_html(cls, html_content: str) -> str:
        """Strips fixed narrow column widths/margins from container tags while keeping images, links, dividers, and code blocks."""
        if not html_content:
            return ""

        unwrapped = cls._unwrap_single_column_tables(html_content)

        def _clean_tag(match: re.Match) -> str:
            tag = match.group("tag")
            attrs = match.group("attrs")
            if not attrs:
                return match.group(0)

            if tag.lower() == "table":
                cleaned_attrs = cls._NON_FULL_TABLE_WIDTH_RE.sub("", attrs)
            else:
                cleaned_attrs = cls._ATTR_WIDTH_RE.sub("", attrs)

            def _clean_style(style_match: re.Match) -> str:
                prefix = style_match.group(1)
                quote = style_match.group(2)
                style_val = style_match.group(3)
                style_val = cls._CONSTRAINED_STYLE_PROP_RE.sub("", style_val)
                style_val = cls._NOWRAP_STYLE_RE.sub("", style_val)
                style_val = re.sub(r"\s*;\s*;+", "; ", style_val).strip(" ;")
                if not style_val:
                    return ""
                return f"{prefix}{quote}{style_val}{quote}"

            cleaned_attrs = cls._STYLE_ATTR_RE.sub(_clean_style, cleaned_attrs)
            return f"<{tag}{cleaned_attrs}>"

        cleaned = cls._LAYOUT_TAG_RE.sub(_clean_tag, unwrapped)
        # Collapse empty <span></span> noise and plain-text attribute-less <span>...</span> wrappers safely
        if "<span" in cleaned.lower():
            for _ in range(3):
                collapsed = re.sub(r"<span>([^<]*)</span>", r"\1", cleaned, flags=re.IGNORECASE)
                collapsed = re.sub(r"<span(?:\s+style=['\"]['\"])?\s*>\s*</span>", "", collapsed, flags=re.IGNORECASE)
                if collapsed == cleaned:
                    break
                cleaned = collapsed
        return cleaned

    @staticmethod
    def _extract_html_body_fragment(raw_html: str) -> str:
        """Extracts inner HTML fragment from QTextDocumentFragment.toHtml()."""
        if not raw_html:
            return ""
        frag_match = re.search(r"<!--StartFragment-->(.*?)<!--EndFragment-->", raw_html, re.IGNORECASE | re.DOTALL)
        if frag_match:
            inner = frag_match.group(1)
        else:
            body_match = re.search(r"<body\b[^>]*>(.*?)</body>", raw_html, re.IGNORECASE | re.DOTALL)
            inner = body_match.group(1) if body_match else raw_html
        return inner.strip()

    @classmethod
    def _build_rounded_box_html(cls, inner_html: str) -> str:
        """Builds a Qt-safe 100%-width rounded callout box table preserving rich text inside."""
        content = inner_html.strip() or "&nbsp;"
        return (
            f'<table border="1" width="100%" cellspacing="0" cellpadding="8" '
            f'style="border-color: {cls.ROUNDED_BOX_BORDER_HEX}; border-style: solid; '
            f'border-radius: 8px; margin-top: 4px; margin-bottom: 4px;" '
            f'bgcolor="{cls.ROUNDED_BOX_BG_HEX}">'
            "<tr>"
            f'<td bgcolor="{cls.ROUNDED_BOX_BG_HEX}" '
            f'style="border: 1px solid {cls.ROUNDED_BOX_BORDER_HEX}; border-radius: 8px; padding: 8px;">'
            f"{content}"
            "</td>"
            "</tr>"
            "</table>"
        )

    @classmethod
    def _find_rounded_box_on_table(cls, tbl: Optional[QTextTable]) -> Optional[QTextTable]:
        if tbl is None or tbl.rows() != 1 or tbl.columns() != 1:
            return None
        tbl_fmt = tbl.format()
        border_hex = tbl_fmt.borderBrush().color().name().lower()
        bg_hex = tbl_fmt.background().color().name().lower()
        cell_bg_hex = tbl.cellAt(0, 0).format().background().color().name().lower()
        if border_hex == cls.ROUNDED_BOX_BORDER_HEX or cls.ROUNDED_BOX_BG_HEX in (bg_hex, cell_bg_hex):
            return tbl
        return None

    def _find_rounded_box_table(self, cursor: Optional[QTextCursor] = None) -> Optional[QTextTable]:
        """Returns the enclosing 1x1 rounded box QTextTable if cursor or selection is inside one."""
        cur = cursor or self.textCursor()
        if (tbl := self._find_rounded_box_on_table(cur.currentTable())) is not None:
            return tbl
        if cur.hasSelection():
            doc = self.document()
            for pos in (cur.selectionStart(), max(cur.selectionStart(), cur.selectionEnd() - 1)):
                probe = QTextCursor(doc)
                probe.setPosition(pos)
                if (tbl := self._find_rounded_box_on_table(probe.currentTable())) is not None:
                    return tbl
        return None

    def is_selection_or_cursor_in_rounded_box(self) -> bool:
        """Returns True if the current cursor or selection sits inside a rounded box."""
        return self._find_rounded_box_table() is not None

    def wrap_selection_in_rounded_box(self) -> bool:
        """Wraps currently selected text in a styled rounded box container in one undo step."""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return False
        if self._find_rounded_box_table(cursor) is not None:
            return False

        frag_html = self._extract_html_body_fragment(cursor.selection().toHtml())
        if not frag_html:
            frag_html = html_stdlib.escape(cursor.selectedText()).replace("\u2029", "<br>")

        box_html = self._build_rounded_box_html(frag_html)
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                cursor.insertHtml(box_html)
                # Keep caret inside cell (0, 0) so immediate Undo / Remove Box detects the box
                cursor.setPosition(max(0, cursor.position() - 2))
                cursor.endEditBlock()
            self.setTextCursor(cursor)
        finally:
            self._is_formatting = False

        self.hide_selection_mini_bar()
        self._on_text_changed()
        return True

    def remove_rounded_box_from_selection_or_block(self) -> bool:
        """Unwraps the active/selected rounded box while preserving inner text and rich formatting."""
        cursor = self.textCursor()
        tbl = self._find_rounded_box_table(cursor)
        if tbl is None:
            return False

        doc = self.document()
        cell = tbl.cellAt(0, 0)
        cell_cursor = QTextCursor(doc)
        cell_cursor.setPosition(cell.firstPosition())
        cell_cursor.setPosition(cell.lastPosition(), QTextCursor.KeepAnchor)
        inner_html = self._extract_html_body_fragment(cell_cursor.selection().toHtml())
        # Strip inherited box background shading while keeping user bold/italic/underline/colors/links
        inner_html = re.sub(
            r"background-color\s*:\s*#1e293b\s*;?",
            "",
            inner_html,
            flags=re.IGNORECASE,
        )
        inner_html = re.sub(r'\s+style\s*=\s*["\']\s*["\']', "", inner_html, flags=re.IGNORECASE)

        normal_fmt = self._default_body_char_format()
        start_pos = max(0, tbl.firstPosition() - 1)
        end_pos = min(max(0, doc.characterCount() - 1), tbl.lastPosition() + 1)

        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                cursor.setPosition(start_pos)
                cursor.setPosition(end_pos, QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                if inner_html:
                    cursor.insertHtml(inner_html)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False

        self.hide_selection_mini_bar()
        self._on_text_changed()
        return True

    @classmethod
    def _match_auto_divider_char(cls, line_text: str) -> Optional[str]:
        """Returns the divider trigger char ('-', '_', '=', '*') for a standalone 3+ char line."""
        match = cls.AUTO_DIVIDER_PATTERN.fullmatch((line_text or "").strip())
        return match.group(1) if match else None

    @classmethod
    def _build_auto_divider_html(cls, trigger_char: str) -> str:
        """Builds a Qt-safe 100%-width horizontal divider table preserving border-bottom styles."""
        border_style = cls.AUTO_DIVIDER_STYLES[trigger_char]
        return (
            '<table border="0" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin-top: 6px; margin-bottom: 6px; border-collapse: collapse;">'
            "<tr>"
            f'<td style="border-bottom: {border_style};">'
            '<p style="margin: 0;"><span style="font-size: 1px;">&nbsp;</span></p>'
            "</td>"
            "</tr>"
            "</table>"
        )

    @classmethod
    def linkify_text(cls, text: str) -> str:
        """Converts bare URLs in plain text to styled clickable neon-cyan HTML anchors."""
        def repl(match):
            url = match.group(0)
            href = url if url.lower().startswith(('http://', 'https://')) else f'http://{url}'
            return f'<a href="{href}" style="color: #38bdf8; text-decoration: underline;">{url}</a>'
        return cls.URL_PATTERN.sub(repl, text)

    @staticmethod
    def _plain_non_anchor_format() -> QTextCharFormat:
        """Returns a non-anchor character format restoring default editor foreground color."""
        fmt = QTextCharFormat()
        fmt.setAnchor(False)
        fmt.setAnchorHref("")
        fmt.setFontUnderline(False)
        fmt.clearForeground()
        return fmt

    @staticmethod
    def _is_at_anchor_right_boundary(cursor: QTextCursor) -> bool:
        """True when caret sits immediately after an anchor whose href does not continue right."""
        if cursor.hasSelection():
            return False
        cur_fmt = cursor.charFormat()
        if not cur_fmt.isAnchor():
            return False
        if cursor.atBlockEnd():
            return True
        probe = QTextCursor(cursor)
        if not probe.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1):
            return True
        return probe.charFormat().anchorHref() != cur_fmt.anchorHref()

    def _reset_anchor_format(self, cursor: Optional[QTextCursor] = None) -> QTextCharFormat:
        """Clears anchor/link styling on the given cursor and active typing char format."""
        plain_fmt = self._plain_non_anchor_format()
        target = cursor if cursor is not None else self.textCursor()
        if not target.hasSelection():
            target.setCharFormat(plain_fmt)
            self.setTextCursor(target)
        self.setCurrentCharFormat(plain_fmt)
        return plain_fmt

    @staticmethod
    def _count_checklist_in_text(text: str) -> tuple[int, int]:
        total = 0
        completed = 0
        for line in text.splitlines():
            trimmed = line.strip()
            if trimmed.startswith("[ ]") or trimmed.startswith("- [ ]"):
                total += 1
            elif any(trimmed.startswith(prefix) for prefix in ("[✔]", "[x]", "[X]", "- [x]", "- [X]", "- [✔]")):
                total += 1
                completed += 1
        return completed, total

    def get_checklist_stats(self) -> tuple[int, int]:
        """Calculates (completed_count, total_count) of checklist items in the document."""
        return self._count_checklist_in_text(self.toPlainText())

    def _emit_checklist_stats(self) -> None:
        """Emits checklist progress statistics for tab header updates."""
        if not getattr(self, "_content_loaded", True):
            return
        completed, total = self.get_checklist_stats()
        self.checklist_stats_changed.emit(self.scratchpad_id, completed, total)

    def get_document_telemetry(self) -> dict:
        """Returns compact live document metrics for the glowing status bar."""
        plain = self.toPlainText()
        image_count = plain.count("\ufffc")
        clean_text = plain.replace("\ufffc", " ")
        words = len(clean_text.split()) if clean_text.strip() else 0
        lines = self.document().blockCount()
        completed, total = self._count_checklist_in_text(plain)
        return {
            "words": words,
            "lines": lines,
            "images": image_count,
            "checklist_done": completed,
            "checklist_total": total,
        }

    def insert_checklist_item(self) -> None:
        """Inserts a new interactive checklist item at current cursor position."""
        cursor = self.textCursor()
        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            cursor.insertHtml(self.CHECKBOX_UNCHECKED_HTML)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            reset_fmt = QTextCharFormat()
            reset_fmt.setAnchor(False)
            reset_fmt.setAnchorHref("")
            reset_fmt.setFontUnderline(False)
            self.setCurrentCharFormat(reset_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()
        self._checklist_scan_timer.stop()
        self._emit_checklist_stats()

    def insert_checklist_items(self, steps: list[str] | tuple[str, ...]) -> int:
        """Appends a batch of interactive task://toggle checklist items in one undo block."""
        cleaned = [" ".join(str(s).split()).strip() for s in steps if str(s).strip()]
        if not cleaned:
            return 0
        cursor = self.textCursor()
        reset_fmt = QTextCharFormat()
        reset_fmt.setAnchor(False)
        reset_fmt.setAnchorHref("")
        reset_fmt.setFontUnderline(False)
        reset_fmt.setForeground(QColor("#cccccc"))

        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            cursor.movePosition(QTextCursor.End)
            doc_text = self.toPlainText()
            if doc_text.strip() and not doc_text.endswith("\n"):
                cursor.insertText("\n", reset_fmt)
            for idx, step in enumerate(cleaned):
                cursor.insertHtml(self.CHECKBOX_UNCHECKED_HTML)
                cursor.setCharFormat(reset_fmt)
                cursor.insertText(step, reset_fmt)
                if idx < len(cleaned) - 1:
                    cursor.insertText("\n", reset_fmt)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(reset_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()
        self._checklist_scan_timer.stop()
        self._emit_checklist_stats()
        return len(cleaned)

    def insert_triage_badge(self, tag_key: str) -> bool:
        """Inserts a LOG_BADGES pill at document top in one atomic undoable edit block."""
        normalized_key = (tag_key or "").strip().upper()
        info = LOG_BADGES.get(normalized_key)
        if not info:
            return False

        badge_html = (
            f'<span style="background-color: {info["bg_color"]}; color: {info["text_color"]}; '
            f'border: 1px solid {info["border_color"]}; border-radius: 5px; padding: 2px 8px; '
            f'font-weight: bold; font-size: 11px; letter-spacing: 0.3px;">{info["label"]}</span>&nbsp;'
        )
        reset_fmt = QTextCharFormat()
        reset_fmt.setAnchor(False)
        reset_fmt.setAnchorHref("")
        reset_fmt.setFontUnderline(False)
        reset_fmt.setForeground(QColor("#cccccc"))

        cursor = QTextCursor(self.document())
        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            cursor.movePosition(QTextCursor.Start)
            cursor.insertHtml(badge_html)
            cursor.setCharFormat(reset_fmt)
            if self.toPlainText().strip():
                cursor.insertText(" ", reset_fmt)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(reset_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()
        return True

    def _toggle_checkbox_at(self, pos: QPoint) -> None:
        """Toggles checklist checkbox [ ] <-> [✔] and updates strikethrough styling."""
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        block_text = block.text()

        # Position relative to block
        pos_in_block = cursor.position() - block.position()

        # Isolate line within soft breaks (\u2028)
        line_start = block_text.rfind('\u2028', 0, max(0, pos_in_block))
        line_start = 0 if line_start == -1 else line_start + 1
        line_end = block_text.find('\u2028', pos_in_block)
        line_end = len(block_text) if line_end == -1 else line_end
        line_text = block_text[line_start:line_end]

        self._is_formatting = True
        cursor.beginEditBlock()
        try:
            if "[ ]" in line_text:
                idx = line_text.find("[ ]")
                start = block.position() + line_start + idx
                end = start + 3
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                btn_fmt = QTextCharFormat()
                btn_fmt.setForeground(QColor("#4ade80"))
                btn_fmt.setFontWeight(QFont.Bold)
                btn_fmt.setFontFamilies(["Consolas"])
                btn_fmt.setAnchor(True)
                btn_fmt.setAnchorHref("task://toggle")
                cursor.insertText("[✔]", btn_fmt)
                # Apply strikethrough to text following the checkbox on this line
                text_start = end
                text_end = block.position() + line_end
                if text_end > text_start:
                    cursor.setPosition(text_start)
                    cursor.setPosition(text_end, QTextCursor.KeepAnchor)
                    fmt = QTextCharFormat()
                    fmt.setFontStrikeOut(True)
                    fmt.setForeground(QColor("#888888"))
                    cursor.mergeCharFormat(fmt)
            elif any(sym in line_text for sym in ("[✔]", "[x]", "[X]")):
                match_sym = "[✔]" if "[✔]" in line_text else ("[x]" if "[x]" in line_text else "[X]")
                idx = line_text.find(match_sym)
                start = block.position() + line_start + idx
                end = start + len(match_sym)
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                btn_fmt = QTextCharFormat()
                btn_fmt.setForeground(QColor("#38bdf8"))
                btn_fmt.setFontWeight(QFont.Bold)
                btn_fmt.setFontFamilies(["Consolas"])
                btn_fmt.setAnchor(True)
                btn_fmt.setAnchorHref("task://toggle")
                cursor.insertText("[ ]", btn_fmt)
                # Remove strikethrough from text following the checkbox on this line
                text_start = end
                text_end = block.position() + line_end
                if text_end > text_start:
                    cursor.setPosition(text_start)
                    cursor.setPosition(text_end, QTextCursor.KeepAnchor)
                    fmt = QTextCharFormat()
                    fmt.setFontStrikeOut(False)
                    fmt.setForeground(QColor("#cccccc"))
                    cursor.mergeCharFormat(fmt)
        finally:
            cursor.endEditBlock()
            self._is_formatting = False

        self._on_text_changed()
        self._checklist_scan_timer.stop()
        self._emit_checklist_stats()

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        """Enables paste if clipboard contains image or URLs or text."""
        if source.hasImage() or source.hasUrls() or source.hasText():
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Catches screenshots from clipboard (Win+Shift+S / Ctrl+V), files, and auto-linkifies text."""
        if source.hasImage():
            qimage = source.imageData()
            if isinstance(qimage, QImage) and not qimage.isNull():
                self.insert_embedded_image(qimage)
                return

        # Check for dropped/copied file URLs
        if source.hasUrls():
            urls = source.urls()
            for url in urls:
                if url.isLocalFile():
                    file_path = Path(url.toLocalFile())
                    if file_path.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
                        try:
                            with open(file_path, "rb") as f:
                                data = f.read()
                            self.insert_embedded_image(data)
                            return
                        except Exception as e:
                            QMessageBox.warning(self, "Image Load Error", f"Could not load image: {e}")

        # Convert inbound Excel / Word / Outlook / web HTML tables to Cyber Neon T-Notes tables
        if source.hasHtml() and "<table" in source.html().lower():
            parsed_html_tbl = parse_and_sanitize_html_table(source.html())
            if parsed_html_tbl is not None:
                self.insert_table(parsed=parsed_html_tbl, place_caret_in_first_cell=False)
                self.sync_document_width()
                return

        # Convert inbound plain-text TSV or Markdown pipe tables when no image is attached
        if (
            source.hasText()
            and not source.hasImage()
            and not (source.hasHtml() and "<img" in source.html().lower())
        ):
            parsed_txt_tbl = parse_plain_text_table(source.text())
            if parsed_txt_tbl is not None:
                self.insert_table(parsed=parsed_txt_tbl, place_caret_in_first_cell=False)
                self.sync_document_width()
                return

        # Sanitize rich HTML paste so narrow fixed-width containers cannot squeeze text
        if source.hasHtml():
            cleaned_html = self.sanitize_layout_html(source.html())
            sanitized_mime = QMimeData()
            sanitized_mime.setHtml(cleaned_html)
            if source.hasText():
                sanitized_mime.setText(source.text())
            super().insertFromMimeData(sanitized_mime)
            if self.textCursor().charFormat().isAnchor() or self.currentCharFormat().isAnchor():
                self._reset_anchor_format(self.textCursor())
            self.sync_document_width()
            return

        # Auto-detect URLs in plain-text paste and reset trailing format to prevent link-bleed
        if source.hasText():
            text = source.text()
            if self.URL_PATTERN.search(text):
                html = self.linkify_text(text).replace("\n", "<br>")
                cursor = self.textCursor()
                cursor.beginEditBlock()
                cursor.insertHtml(html)
                plain_fmt = self._plain_non_anchor_format()
                cursor.setCharFormat(plain_fmt)
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                self.setCurrentCharFormat(plain_fmt)
                return

        super().insertFromMimeData(source)

    def _enrich_html_with_base64_images(self, html: str) -> Tuple[str, Optional[QImage]]:
        """Converts internal 'image://local/...' URIs into embedded 'data:image/jpeg;base64,...' URIs.

        Guarantees full fidelity when pasting formatted text, colors, and screenshots into
        external applications (Microsoft Word, Outlook, Teams, Slack, Google Docs, Chrome, etc.).
        """
        img_pattern = re.compile(r'(<img\s+[^>]*src=["\'])([^"\']+)(["\'][^>]*>)', re.IGNORECASE)
        first_qimage: Optional[QImage] = None

        def repl(m: re.Match) -> str:
            nonlocal first_qimage
            prefix = m.group(1)
            src = m.group(2)
            suffix = m.group(3)

            # Skip if already a data URI or external web URL
            if src.startswith("data:") or src.startswith("http://") or src.startswith("https://"):
                return m.group(0)

            # Extract resource filename (e.g. from image://local/abc.jpg)
            raw_name = src.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]

            jpeg_bytes: Optional[bytes] = None

            # 1. Check in-memory cache
            if raw_name in self.in_memory_images:
                jpeg_bytes = self.in_memory_images[raw_name]

            # 2. Check database repository if available
            if not jpeg_bytes and self.image_service and getattr(self.image_service, "repo", None):
                try:
                    jpeg_bytes = self.image_service.get_image_bytes(self.scratchpad_id, raw_name)
                except Exception:
                    pass

            # 3. Retrieve QImage from QTextDocument resources
            res = self.document().resource(QTextDocument.ImageResource, QUrl(src))
            if not isinstance(res, QImage) or res.isNull():
                res = self.document().resource(QTextDocument.ImageResource, QUrl(f"{LOCAL_IMAGE_URL_PREFIX}{raw_name}"))
            if not isinstance(res, QImage) or res.isNull():
                res = self.document().resource(QTextDocument.ImageResource, QUrl(raw_name))

            if isinstance(res, QImage) and not res.isNull():
                if first_qimage is None:
                    first_qimage = res
                if not jpeg_bytes:
                    buffer = QBuffer()
                    buffer.open(QIODevice.WriteOnly)
                    res.save(buffer, "JPEG", 85)
                    jpeg_bytes = bytes(buffer.data())
                    buffer.close()
            elif jpeg_bytes and first_qimage is None:
                loaded_img = QImage()
                if loaded_img.loadFromData(jpeg_bytes, "JPEG"):
                    first_qimage = loaded_img

            if jpeg_bytes:
                b64 = base64.b64encode(jpeg_bytes).decode("ascii")
                data_uri = f"data:image/jpeg;base64,{b64}"
                return f"{prefix}{data_uri}{suffix}"

            return m.group(0)

        enriched_html = img_pattern.sub(repl, html)

        # Sanitize task://toggle anchors for external applications so they don't appear as dead links
        enriched_html = re.sub(
            r'<a\s+[^>]*href=["\']task://toggle["\'][^>]*>(.*?)</a>',
            r'<span style="font-family: Consolas, monospace; font-size: 13px; font-weight: bold; color: #4ade80;">\1</span>',
            enriched_html,
            flags=re.IGNORECASE | re.DOTALL,
        )

        return enriched_html, first_qimage

    def createMimeDataFromSelection(self) -> QMimeData:
        """Generates self-contained clipboard data preserving rich text, colors, and embedded images.

        When a data table (or multi-cell range) is selected, emits light-mode HTML for Word/Outlook/
        Teams/HaloPSA alongside true TSV text for Excel and Google Sheets.
        """
        extracted_tbl = self._extract_selected_data_table(self.textCursor())
        if extracted_tbl is not None:
            rows, html_rows, has_header = extracted_tbl
            mime_data = QMimeData()
            mime_data.setHtml(
                render_external_html_table(rows, has_header=has_header, html_rows=html_rows)
            )
            mime_data.setText(render_tsv_table(rows))
            return mime_data

        mime_data = super().createMimeDataFromSelection()
        if not mime_data:
            return mime_data

        if mime_data.hasHtml():
            html = mime_data.html()
            enriched_html, first_qimage = self._enrich_html_with_base64_images(html)
            mime_data.setHtml(enriched_html)

            # Always populate raw bitmap data if an image is part of the selection!
            # Enables pasting images into chat boxes (Antigravity, Slack, Teams, Discord),
            # web forms, Paint, and graphics software even when text is also highlighted.
            if first_qimage is not None and not first_qimage.isNull():
                mime_data.setImageData(first_qimage)

            # In plain text, replace Unicode object replacement character \uFFFC with [Screenshot]
            # and collapse excessive blank lines so terminal/text pastes are neat and clean.
            plain_text = mime_data.text()
            if "\uFFFC" in plain_text:
                plain_text = plain_text.replace("\uFFFC", " [Screenshot] ")
            plain_text = re.sub(r'\n{3,}', '\n\n', plain_text)
            mime_data.setText(plain_text)

        return mime_data

    def copy_formatted_note(self) -> None:
        """Copies the entire note with rich formatting, colors, and embedded Base64 images to clipboard."""
        full_html = self.toHtml()
        enriched_html, first_qimage = self._enrich_html_with_base64_images(full_html)

        clean_plain = self.toPlainText().replace("\uFFFC", " [Screenshot] ")
        clean_plain = re.sub(r'\n{3,}', '\n\n', clean_plain)

        mime_data = QMimeData()
        mime_data.setHtml(enriched_html)
        mime_data.setText(clean_plain)
        if first_qimage is not None and not first_qimage.isNull():
            mime_data.setImageData(first_qimage)

        QApplication.clipboard().setMimeData(mime_data)

    # -- Notepad++-Style Auto-Completion & Custom Dictionary -------------------
    def _ensure_autocomplete_popup(self) -> AutocompletePopup:
        if self._autocomplete_popup is None:
            popup = AutocompletePopup(self)
            popup.apply_theme(self._fx_config.theme_mode)
            popup.item_accepted.connect(self._accept_autocomplete_text)
            self._autocomplete_popup = popup
        return self._autocomplete_popup

    def is_autocomplete_visible(self) -> bool:
        popup = getattr(self, "_autocomplete_popup", None)
        return bool(popup is not None and popup.isVisible())

    def hide_autocomplete_popup(self) -> None:
        popup = getattr(self, "_autocomplete_popup", None)
        if popup is not None and popup.isVisible():
            popup.hide()

    def _rebuild_ticket_word_cache(self) -> None:
        if not getattr(self, "_content_loaded", True):
            return
        cfg = getattr(self, "_autocomplete_config", AutocompleteConfig())
        min_len = min(3, max(2, int(cfg.min_chars)))
        self._ticket_word_cache = tokenize_document_words(self.toPlainText(), min_len=min_len)

    def get_cached_ticket_words(self) -> list[str]:
        """Returns cached words for this ticket (rebuilding once if pending timer and empty)."""
        if not self._ticket_word_cache and self._word_index_timer.isActive():
            self._word_index_timer.stop()
            self._rebuild_ticket_word_cache()
        return list(self._ticket_word_cache)

    def set_completion_context_provider(
        self,
        provider: Optional[Callable[[], tuple[list[str], list[str]]]],
    ) -> None:
        """Installs a callback returning (open_tab_words, company_words) without SQL in the editor."""
        self._completion_context_provider = provider

    def get_autocomplete_config(self) -> AutocompleteConfig:
        return self._autocomplete_config

    def apply_autocomplete_config(self, config: AutocompleteConfig) -> None:
        """Applies updated Auto-Completion preferences and reparses the custom dictionary."""
        cfg = sanitize_autocomplete_config(config)
        self._autocomplete_config = cfg
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                autocomplete_enabled=cfg.enabled,
            )
        self._custom_dictionary_entries = parse_custom_dictionary(cfg.custom_dictionary_raw)
        self._custom_dictionary_folded = {
            fold_text(entry.trigger) for entry in self._custom_dictionary_entries
        }
        sc_terms: list[str] = []
        for entry in self._custom_dictionary_entries:
            sc_terms.append(entry.trigger)
            if not entry.is_snippet:
                sc_terms.append(entry.insertion_text)
        self._spellcheck_custom_whitelist = extract_whitelist_tokens(sc_terms)
        if not cfg.enabled:
            self._word_index_timer.stop()
            self.hide_autocomplete_popup()
        if (
            getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled
            and getattr(self, "_content_loaded", True)
            and not getattr(self, "_loading_content", False)
        ):
            self.run_spellcheck_now()

    def trigger_autocomplete(self, manual: bool = False) -> bool:
        """Evaluates the current caret prefix and displays/updates AutocompletePopup."""
        cfg = self._autocomplete_config
        if not cfg.enabled or self.isReadOnly():
            self.hide_autocomplete_popup()
            return False

        cursor = self.textCursor()
        if cursor.hasSelection():
            self.hide_autocomplete_popup()
            return False

        if not self._ticket_word_cache and self._word_index_timer.isActive():
            self._word_index_timer.stop()
            self._rebuild_ticket_word_cache()

        block = cursor.block()
        prefix, _start_col, _end_col = extract_word_prefix(
            block.text(),
            cursor.positionInBlock(),
            allow_mid_word=manual,
        )
        min_needed = 1 if manual else cfg.min_chars
        if len(prefix) < min_needed:
            self.hide_autocomplete_popup()
            return False

        open_tab_words: list[str] = []
        company_words: list[str] = []
        if cfg.include_open_tabs and callable(self._completion_context_provider):
            try:
                provided = self._completion_context_provider()
                if isinstance(provided, tuple) and len(provided) == 2:
                    open_tab_words = list(provided[0] or ())
                    company_words = list(provided[1] or ())
            except Exception:
                open_tab_words = []
                company_words = []

        glossary_words = BILINGUAL_IT_GLOSSARY if cfg.include_it_glossary else ()
        custom_entries = self._custom_dictionary_entries if cfg.include_custom_dictionary else ()

        suggestions = rank_suggestions(
            prefix,
            self._ticket_word_cache,
            open_tab_words=open_tab_words,
            company_words=company_words,
            glossary_words=glossary_words,
            max_results=cfg.max_suggestions,
            custom_entries=custom_entries,
        )
        if not suggestions:
            self.hide_autocomplete_popup()
            return False

        popup = self._ensure_autocomplete_popup()
        popup.show_at_cursor(self, suggestions)
        return True

    def _accept_autocomplete_suggestion(self) -> bool:
        popup = getattr(self, "_autocomplete_popup", None)
        if popup is None or not popup.isVisible():
            return False
        text = popup.current_text()
        popup.hide()
        if not text:
            return False
        return self._accept_autocomplete_text(text)

    def _accept_autocomplete_text(self, insertion_text: str) -> bool:
        if not insertion_text or self.isReadOnly():
            return False
        cursor = self.textCursor()
        block = cursor.block()
        _prefix, start_col, end_col = extract_word_prefix(
            block.text(),
            cursor.positionInBlock(),
            allow_mid_word=True,
        )
        doc_start = block.position() + start_col
        doc_end = block.position() + end_col

        fmt = QTextCharFormat(cursor.charFormat())
        if fmt.isAnchor():
            fmt = self._plain_non_anchor_format()

        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            cursor.setPosition(doc_start)
            cursor.setPosition(doc_end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(insertion_text, fmt)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(fmt)
        finally:
            self._is_formatting = False

        self._on_text_changed()
        return True

    # -- Notepad++ Unified Feature Toggles (All 10 features + zero data loss) --
    def get_notepadpp_features_config(self) -> NotepadPPFeaturesConfig:
        return self._notepadpp_features_config

    def is_line_bookmarks_enabled(self) -> bool:
        return bool(getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).line_bookmarks_enabled)

    def apply_notepadpp_features_config(self, config: NotepadPPFeaturesConfig) -> None:
        """Applies all 10 Notepad++ feature toggles live without mutating QTextDocument or user data."""
        cfg = sanitize_notepadpp_features_config(config)
        self._notepadpp_features_config = cfg

        po_cfg = EditorPowerOpsConfig(
            show_line_numbers=cfg.show_line_numbers,
            smart_highlight_enabled=cfg.smart_highlight_enabled,
            auto_wrap_pairs_enabled=cfg.auto_wrap_pairs_enabled,
        )
        self._power_ops_config = po_cfg
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.set_enabled(cfg.show_line_numbers)
        if not cfg.smart_highlight_enabled:
            self._smart_highlight_timer.stop()
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
        elif self.textCursor().hasSelection():
            self._update_smart_highlights()

        ac_cfg = _dc_replace(self._autocomplete_config, enabled=cfg.autocomplete_enabled)
        self._autocomplete_config = ac_cfg
        if not cfg.autocomplete_enabled:
            self._word_index_timer.stop()
            self.hide_autocomplete_popup()

        if getattr(self, "_document_map", None) is not None:
            self._document_map.set_enabled(cfg.show_document_map)

        find_bar = getattr(self, "find_replace_bar", None)
        if find_bar is not None and hasattr(find_bar, "set_regex_and_extract_enabled"):
            find_bar.set_regex_and_extract_enabled(cfg.regex_find_and_extract_enabled)

        self._refresh_bookmark_highlights()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter._on_bookmarks_changed()

    # -- Notepad++ Pass 1: Line Numbers, Smart Highlighting, Line Ops & Auto-Wrap
    def get_editor_power_ops_config(self) -> EditorPowerOpsConfig:
        return self._power_ops_config

    def apply_editor_power_ops_config(self, config: EditorPowerOpsConfig) -> None:
        """Applies Line Numbers, Smart Occurrence Highlighting, and Auto-Wrap live."""
        cfg = sanitize_editor_power_ops_config(config)
        self._power_ops_config = cfg
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                show_line_numbers=cfg.show_line_numbers,
                smart_highlight_enabled=cfg.smart_highlight_enabled,
                auto_wrap_pairs_enabled=cfg.auto_wrap_pairs_enabled,
            )
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.set_enabled(cfg.show_line_numbers)
        if not cfg.smart_highlight_enabled:
            self._smart_highlight_timer.stop()
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
        elif self.textCursor().hasSelection():
            self._update_smart_highlights()

    def _on_selection_changed_for_smart_highlight(self) -> None:
        cfg = getattr(self, "_power_ops_config", EditorPowerOpsConfig())
        if not cfg.smart_highlight_enabled:
            self._smart_highlight_timer.stop()
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return
        cur = self.textCursor()
        if not cur.hasSelection():
            self._smart_highlight_timer.stop()
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return
        self._smart_highlight_timer.start(60)

    def _update_smart_highlights(self) -> None:
        """Highlights matching occurrences via ExtraSelection without mutating QTextDocument."""
        cfg = getattr(self, "_power_ops_config", EditorPowerOpsConfig())
        if not cfg.smart_highlight_enabled:
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return
        cur = self.textCursor()
        if not cur.hasSelection():
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return

        needle = normalize_highlight_needle(cur.selectedText())
        if needle is None:
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return

        doc = self.document()
        if doc is None:
            return
        doc_text = self.toPlainText()
        spans = find_occurrence_spans(
            doc_text,
            needle,
            active_start=cur.selectionStart(),
            active_end=cur.selectionEnd(),
            case_sensitive=False,
            max_matches=250,
        )
        if not spans:
            if self._smart_highlight_selections:
                self._smart_highlight_selections = []
                self._refresh_extra_selections()
            return

        is_light = self._fx_config.theme_mode == "light"
        fmt = QTextCharFormat()
        if is_light:
            fmt.setBackground(QColor(16, 185, 129, 52))  # rgba(16, 185, 129, 0.20)
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            fmt.setUnderlineColor(QColor("#059669"))
        else:
            fmt.setBackground(QColor(52, 211, 153, 62))  # rgba(52, 211, 153, 0.24)
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            fmt.setUnderlineColor(QColor("#34D399"))

        max_pos = max(0, doc.characterCount() - 1)
        new_selections: list = []
        for s_pos, e_pos in spans:
            c = QTextCursor(doc)
            c.setPosition(max(0, min(s_pos, max_pos)))
            c.setPosition(max(0, min(e_pos, max_pos)), QTextCursor.MoveMode.KeepAnchor)
            sel = QTextEdit.ExtraSelection()
            sel.cursor = c
            sel.format = fmt
            new_selections.append(sel)

        self._smart_highlight_selections = new_selections
        self._refresh_extra_selections()

    def _show_line_op_status(self, message: str, timeout_ms: int = 3000) -> None:
        win = self.window()
        if win is not None and hasattr(win, "status_bar"):
            win.status_bar.showMessage(message, timeout_ms)

    def _get_block_range_for_line_op(self, *, whole_doc_if_no_multi_line: bool) -> tuple[int, int]:
        doc = self.document()
        if doc is None:
            return (0, 0)
        cur = self.textCursor()
        if not cur.hasSelection():
            if whole_doc_if_no_multi_line:
                return (0, max(0, doc.blockCount() - 1))
            bn = cur.blockNumber()
            return (bn, bn)

        s_blk = doc.findBlock(cur.selectionStart())
        e_blk = doc.findBlock(cur.selectionEnd())
        start_num = s_blk.blockNumber()
        end_num = e_blk.blockNumber()
        # Exclude trailing empty boundary when selection stops cleanly at col 0 of next block
        if end_num > start_num and cur.selectionEnd() == e_blk.position():
            end_num -= 1
        if whole_doc_if_no_multi_line and start_num == end_num:
            return (0, max(0, doc.blockCount() - 1))
        return (start_num, end_num)

    def _range_contains_rich_objects(self, start_idx: int, end_idx: int) -> bool:
        doc = self.document()
        if doc is None:
            return False
        blk = doc.findBlockByNumber(start_idx)
        while blk.isValid() and blk.blockNumber() <= end_idx:
            if "\ufffc" in blk.text() or QTextCursor(blk).currentTable() is not None:
                return True
            blk = blk.next()
        return False

    def _replace_block_range_lines(
        self,
        start_idx: int,
        end_idx: int,
        new_lines: list[str],
        *,
        select_range: Optional[tuple[int, int]] = None,
    ) -> bool:
        doc = self.document()
        if doc is None:
            return False
        start_blk = doc.findBlockByNumber(start_idx)
        end_blk = doc.findBlockByNumber(end_idx)
        if not start_blk.isValid() or not end_blk.isValid():
            return False

        range_start = start_blk.position()
        range_end = end_blk.position() + len(end_blk.text())
        fmt = QTextCharFormat(QTextCursor(start_blk).charFormat())
        if fmt.isAnchor():
            fmt = self._plain_non_anchor_format()

        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            cur.setPosition(range_start)
            cur.setPosition(range_end, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText("\n".join(new_lines), fmt)
        finally:
            cur.endEditBlock()

        if select_range is not None:
            sel_s_idx, sel_e_idx = select_range
            s_blk = doc.findBlockByNumber(sel_s_idx)
            e_blk = doc.findBlockByNumber(sel_e_idx)
            if s_blk.isValid() and e_blk.isValid():
                if sel_s_idx == sel_e_idx:
                    cur.setPosition(s_blk.position() + len(s_blk.text()))
                else:
                    cur.setPosition(s_blk.position())
                    cur.setPosition(
                        e_blk.position() + len(e_blk.text()),
                        QTextCursor.MoveMode.KeepAnchor,
                    )
        self.setTextCursor(cur)
        return True

    def _collect_block_lines(self, start_idx: int, end_idx: int) -> list[str]:
        doc = self.document()
        if doc is None:
            return []
        lines: list[str] = []
        blk = doc.findBlockByNumber(start_idx)
        while blk.isValid() and blk.blockNumber() <= end_idx:
            lines.append(blk.text())
            blk = blk.next()
        return lines

    def duplicate_current_line_or_selection(self) -> bool:
        """Duplicates the current line or all lines spanned by selection directly underneath."""
        if self.isReadOnly():
            return False
        doc = self.document()
        if doc is None:
            return False
        start_idx, end_idx = self._get_block_range_for_line_op(whole_doc_if_no_multi_line=False)
        if self._range_contains_rich_objects(start_idx, end_idx):
            self._show_line_op_status("Line operation skipped: range contains embedded images or tables.")
            return False
        all_lines = self._collect_block_lines(start_idx, end_idx)
        new_lines, rel_s, rel_e = duplicate_selected_lines(all_lines, 0, len(all_lines) - 1)
        return self._replace_block_range_lines(
            start_idx,
            end_idx,
            new_lines,
            select_range=(start_idx + rel_s, start_idx + rel_e),
        )

    def _move_lines_direction(self, direction: int) -> bool:
        if self.isReadOnly():
            return False
        doc = self.document()
        if doc is None:
            return False
        total_blocks = doc.blockCount()
        start_idx, end_idx = self._get_block_range_for_line_op(whole_doc_if_no_multi_line=False)
        swap_start = max(0, start_idx - 1) if direction == -1 else start_idx
        swap_end = end_idx if direction == -1 else min(total_blocks - 1, end_idx + 1)
        if swap_start == start_idx and swap_end == end_idx:
            return False
        if self._range_contains_rich_objects(swap_start, swap_end):
            self._show_line_op_status("Line operation skipped: range contains embedded images or tables.")
            return False

        slice_lines = self._collect_block_lines(swap_start, swap_end)
        rel_start = start_idx - swap_start
        rel_end = end_idx - swap_start
        new_lines, new_rel_s, new_rel_e, moved = move_selected_lines(
            slice_lines,
            rel_start,
            rel_end,
            -1 if direction == -1 else 1,
        )
        if not moved:
            return False
        return self._replace_block_range_lines(
            swap_start,
            swap_end,
            new_lines,
            select_range=(swap_start + new_rel_s, swap_start + new_rel_e),
        )

    def move_current_lines_up(self) -> bool:
        return self._move_lines_direction(-1)

    def move_current_lines_down(self) -> bool:
        return self._move_lines_direction(+1)

    def _apply_scope_line_transform(self, transform_fn) -> bool:
        if self.isReadOnly():
            return False
        start_idx, end_idx = self._get_block_range_for_line_op(whole_doc_if_no_multi_line=True)
        if self._range_contains_rich_objects(start_idx, end_idx):
            self._show_line_op_status("Line operation skipped: range contains embedded images or tables.")
            return False
        lines = self._collect_block_lines(start_idx, end_idx)
        new_lines = transform_fn(lines)
        if new_lines == lines:
            return False
        if not new_lines:
            new_lines = [""]
        return self._replace_block_range_lines(start_idx, end_idx, new_lines)

    def sort_lines_in_scope(self, *, descending: bool = False) -> bool:
        return self._apply_scope_line_transform(lambda ls: sort_lines(ls, descending=descending))

    def remove_duplicate_lines_in_scope(self) -> bool:
        return self._apply_scope_line_transform(lambda ls: remove_duplicate_lines(ls, preserve_order=True))

    def remove_empty_lines_in_scope(self) -> bool:
        return self._apply_scope_line_transform(lambda ls: remove_empty_lines(ls, strip_whitespace_only=True))

    def trim_trailing_whitespace_in_scope(self) -> bool:
        return self._apply_scope_line_transform(trim_trailing_whitespace)

    # -- Notepad++ Pass 3: Non-Destructive Line Bookmarks & Column Editor ------
    @staticmethod
    def is_block_bookmarked(block: QTextBlock) -> bool:
        if not block.isValid():
            return False
        data = block.userData()
        return bool(isinstance(data, _TicketBlockUserData) and data.bookmarked)

    def is_line_bookmarked(self, line_index: int) -> bool:
        doc = self.document()
        if doc is None:
            return False
        blk = doc.findBlockByNumber(int(line_index))
        return self.is_block_bookmarked(blk)

    def get_bookmarked_lines(self) -> list[int]:
        """Returns sorted 0-indexed line numbers currently bookmarked on this document."""
        doc = self.document()
        if doc is None:
            return []
        result: list[int] = []
        blk = doc.begin()
        while blk.isValid():
            if self.is_block_bookmarked(blk):
                result.append(blk.blockNumber())
            blk = blk.next()
        return result

    def _refresh_bookmark_highlights(self) -> None:
        if not self.is_line_bookmarks_enabled():
            if self._bookmark_extra_selections:
                self._bookmark_extra_selections = []
                self._refresh_extra_selections()
            return
        doc = self.document()
        if doc is None:
            self._bookmark_extra_selections = []
            self._refresh_extra_selections()
            return
        bg = QColor(244, 114, 182, 26)  # rgba(244, 114, 182, 0.10)
        selections: list = []
        blk = doc.begin()
        while blk.isValid():
            if self.is_block_bookmarked(blk):
                cur = QTextCursor(blk)
                cur.clearSelection()
                fmt = QTextCharFormat()
                fmt.setBackground(bg)
                fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
                sel = QTextEdit.ExtraSelection()
                sel.cursor = cur
                sel.format = fmt
                selections.append(sel)
            blk = blk.next()
        self._bookmark_extra_selections = selections
        self._refresh_extra_selections()

    def toggle_bookmark(self, line_index: Optional[int] = None) -> bool:
        """Toggles a bookmark on line_index (or caret block) without dirtying QTextDocument."""
        if not self.is_line_bookmarks_enabled():
            return False
        doc = self.document()
        if doc is None:
            return False
        target_idx = self.textCursor().blockNumber() if line_index is None else int(line_index)
        blk = doc.findBlockByNumber(target_idx)
        if not blk.isValid():
            return False
        data = blk.userData()
        if isinstance(data, _TicketBlockUserData):
            new_state = not data.bookmarked
            data.bookmarked = new_state
        else:
            new_state = True
            blk.setUserData(_TicketBlockUserData(bookmarked=True))
        self._refresh_bookmark_highlights()
        self.bookmarks_changed.emit()
        return new_state

    def jump_to_next_bookmark(self, reverse: bool = False) -> bool:
        """Jumps caret to col 0 of next/previous bookmarked line (wrapping at EOF/BOF)."""
        if not self.is_line_bookmarks_enabled():
            return False
        bookmarked = self.get_bookmarked_lines()
        target = find_next_bookmark_line(bookmarked, self.textCursor().blockNumber(), reverse=reverse)
        if target is None:
            return False
        doc = self.document()
        if doc is None:
            return False
        blk = doc.findBlockByNumber(target)
        if not blk.isValid():
            return False
        cur = self.textCursor()
        cur.setPosition(blk.position())
        self.setTextCursor(cur)
        self.ensureCursorVisible()
        return True

    def clear_all_bookmarks(self) -> int:
        """Clears all bookmarks on this document without modifying HTML or dirty state."""
        doc = self.document()
        if doc is None:
            return 0
        cleared = 0
        blk = doc.begin()
        while blk.isValid():
            data = blk.userData()
            if isinstance(data, _TicketBlockUserData) and data.bookmarked:
                data.bookmarked = False
                cleared += 1
            blk = blk.next()
        if cleared:
            self._refresh_bookmark_highlights()
            self.bookmarks_changed.emit()
        return cleared

    def copy_bookmarked_lines(self, *, include_line_numbers: bool = False) -> int:
        doc = self.document()
        if doc is None:
            return 0
        lines = self._collect_block_lines(0, max(0, doc.blockCount() - 1))
        bm_set = set(self.get_bookmarked_lines())
        text, count = extract_bookmarked_text(lines, bm_set, include_line_numbers=include_line_numbers)
        if count > 0:
            QApplication.clipboard().setText(text)
            self._show_line_op_status(f"Copied {count} bookmarked line{'s' if count != 1 else ''}")
        return count

    def remove_bookmarked_lines(self, *, keep_bookmarked: bool) -> tuple[int, int]:
        """Atomically removes bookmarked (or unbookmarked) non-protected blocks in one Ctrl+Z undo."""
        if self.isReadOnly():
            return (0, 0)
        doc = self.document()
        if doc is None:
            return (0, 0)
        bm_set = set(self.get_bookmarked_lines())
        if not bm_set:
            return (0, 0)

        remove_targets: list[int] = []
        skipped_protected = 0
        blk = doc.begin()
        while blk.isValid():
            idx = blk.blockNumber()
            is_bm = idx in bm_set
            should_remove = (not is_bm) if keep_bookmarked else is_bm
            if should_remove:
                if "\ufffc" in blk.text() or QTextCursor(blk).currentTable() is not None:
                    skipped_protected += 1
                else:
                    remove_targets.append(idx)
            blk = blk.next()

        if not remove_targets:
            if skipped_protected:
                self._show_line_op_status(
                    f"Preserved {skipped_protected} protected image/table line{'s' if skipped_protected != 1 else ''}."
                )
            return (0, skipped_protected)

        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            for idx in reversed(remove_targets):
                blk = doc.findBlockByNumber(idx)
                if not blk.isValid():
                    continue
                if doc.blockCount() == 1:
                    cur.setPosition(blk.position())
                    cur.setPosition(blk.position() + len(blk.text()), QTextCursor.MoveMode.KeepAnchor)
                    cur.removeSelectedText()
                    data = blk.userData()
                    if isinstance(data, _TicketBlockUserData):
                        data.bookmarked = False
                elif blk.next().isValid():
                    cur.setPosition(blk.position())
                    cur.setPosition(blk.next().position(), QTextCursor.MoveMode.KeepAnchor)
                    cur.removeSelectedText()
                elif blk.previous().isValid():
                    prev_end = blk.previous().position() + len(blk.previous().text())
                    cur.setPosition(prev_end)
                    cur.setPosition(blk.position() + len(blk.text()), QTextCursor.MoveMode.KeepAnchor)
                    cur.removeSelectedText()
        finally:
            cur.endEditBlock()

        self.setTextCursor(cur)
        self._refresh_bookmark_highlights()
        self.bookmarks_changed.emit()
        if skipped_protected:
            self._show_line_op_status(
                f"Removed {len(remove_targets)} line(s); preserved {skipped_protected} image/table line(s)."
            )
        return (len(remove_targets), skipped_protected)

    def cut_bookmarked_lines(self) -> int:
        count = self.copy_bookmarked_lines(include_line_numbers=False)
        if count > 0:
            self.remove_bookmarked_lines(keep_bookmarked=False)
        return count

    def extract_bookmarked_lines_to_new_tab(self) -> int:
        doc = self.document()
        if doc is None:
            return 0
        lines = self._collect_block_lines(0, max(0, doc.blockCount() - 1))
        bm_set = set(self.get_bookmarked_lines())
        text, count = extract_bookmarked_text(lines, bm_set, include_line_numbers=False)
        if count == 0:
            return 0
        win = self.window()
        title_label = f"#{self.scratchpad_id}"
        if win is not None and hasattr(win, "scratchpad_service") and win.scratchpad_service is not None:
            ticket = win.scratchpad_service.get_ticket(self.scratchpad_id)
            if isinstance(ticket, dict):
                title_label = str(ticket.get("title") or ticket.get("ticket_number") or title_label).strip()
        if win is not None and hasattr(win, "create_extracted_ticket_tab"):
            win.create_extracted_ticket_tab(f"Bookmarks: {title_label}"[:80], text)
        self._show_line_op_status(f"Extracted {count} bookmarked line{'s' if count != 1 else ''} to new tab")
        return count

    def get_column_editor_scope(self) -> tuple[int, int, list[str], set[int], bool]:
        """Returns (start_idx, end_idx, lines, protected_rel_indices, is_selection_scope)."""
        doc = self.document()
        if doc is None:
            return (0, 0, [""], set(), False)
        cur = self.textCursor()
        is_sel = False
        if cur.hasSelection():
            s_blk = doc.findBlock(cur.selectionStart())
            e_blk = doc.findBlock(cur.selectionEnd())
            start_idx = s_blk.blockNumber()
            end_idx = e_blk.blockNumber()
            if end_idx > start_idx and cur.selectionEnd() == e_blk.position():
                end_idx -= 1
            is_sel = end_idx > start_idx
        if not is_sel:
            start_idx = 0
            end_idx = max(0, doc.blockCount() - 1)

        lines: list[str] = []
        protected: set[int] = set()
        blk = doc.findBlockByNumber(start_idx)
        rel = 0
        while blk.isValid() and blk.blockNumber() <= end_idx:
            txt = blk.text()
            lines.append(txt)
            if "\ufffc" in txt or QTextCursor(blk).currentTable() is not None:
                protected.add(rel)
            rel += 1
            blk = blk.next()
        return (start_idx, end_idx, lines, protected, is_sel)

    def apply_column_transform_spec(self, spec: ColumnTransformSpec) -> tuple[int, int]:
        """Applies ColumnTransformSpec atomically in one Ctrl+Z step, skipping image/table lines."""
        if self.isReadOnly():
            return (0, 0)
        doc = self.document()
        if doc is None:
            return (0, 0)
        start_idx, end_idx, lines, protected_rel, _is_sel = self.get_column_editor_scope()
        transformed, t_count, s_count = apply_column_transform(
            lines,
            spec,
            protected_indices=protected_rel,
        )
        if not protected_rel:
            self._replace_block_range_lines(start_idx, end_idx, transformed)
            if s_count:
                self._show_line_op_status(f"Column Editor skipped {s_count} protected image/table line(s).")
            return (t_count, s_count)

        # In-place update for non-protected blocks so embedded images/tables survive intact
        inner_offset = 1 if spec.wrap_block_prefix else 0
        inner_transformed = transformed[inner_offset : inner_offset + len(lines)]
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            # Append closing wrapper first so earlier offsets stay valid
            if spec.wrap_block_suffix:
                end_blk = doc.findBlockByNumber(end_idx)
                if end_blk.isValid():
                    cur.setPosition(end_blk.position() + len(end_blk.text()))
                    cur.insertText(f"\n{spec.wrap_block_suffix}")
            for rel_i in range(len(lines) - 1, -1, -1):
                if rel_i in protected_rel:
                    continue
                new_line = inner_transformed[rel_i]
                if new_line == lines[rel_i]:
                    continue
                blk = doc.findBlockByNumber(start_idx + rel_i)
                if not blk.isValid():
                    continue
                fmt = QTextCharFormat(QTextCursor(blk).charFormat())
                if fmt.isAnchor():
                    fmt = self._plain_non_anchor_format()
                cur.setPosition(blk.position())
                cur.setPosition(blk.position() + len(blk.text()), QTextCursor.MoveMode.KeepAnchor)
                cur.insertText(new_line, fmt)
            if spec.wrap_block_prefix:
                start_blk = doc.findBlockByNumber(start_idx)
                if start_blk.isValid():
                    cur.setPosition(start_blk.position())
                    cur.insertText(f"{spec.wrap_block_prefix}\n")
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        if s_count:
            self._show_line_op_status(f"Column Editor preserved {s_count} protected image/table line(s).")
        return (t_count, s_count)

    def open_column_editor_dialog(self) -> bool:
        """Launches the modal ColumnEditorDialog for the active selection or entire ticket."""
        if self.isReadOnly() or not self._notepadpp_features_config.column_editor_enabled:
            return False
        _s, _e, lines, protected_rel, is_sel = self.get_column_editor_scope()
        dlg = ColumnEditorDialog(
            lines,
            protected_indices=protected_rel,
            is_selection_scope=is_sel,
            parent=self.window() or self,
        )
        if dlg.exec():
            self.apply_column_transform_spec(dlg.build_spec())
            return True
        return False

    def focusNextPrevChild(self, next: bool) -> bool:
        """Keep Tab / Shift+Tab inside autocomplete popup or data tables."""
        if self.is_autocomplete_visible():
            return False
        if not self.isReadOnly() and self._is_data_table(self.textCursor().currentTable()):
            return False
        return super().focusNextPrevChild(next)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handles browser-style tab shortcuts and auto-formats typed URLs."""
        self._last_caret_activity_ts = time.monotonic()
        should_spark = self._is_spark_trigger_key(event)
        mods = event.modifiers()
        has_ctrl = bool(mods & Qt.ControlModifier)
        has_shift = bool(mods & Qt.ShiftModifier)
        has_alt = bool(mods & Qt.AltModifier)
        has_meta = bool(mods & Qt.MetaModifier)
        key = event.key()

        # Manual auto-completion trigger: Ctrl+Space (without Alt/Shift)
        if has_ctrl and not has_alt and not has_shift and not has_meta and key == Qt.Key_Space and not self.isReadOnly():
            if self._autocomplete_config.enabled:
                self.trigger_autocomplete(manual=True)
                event.accept()
                return

        # Strict Key-Priority Matrix when AutocompletePopup is visible
        popup_was_visible = self.is_autocomplete_visible()
        if popup_was_visible:
            popup = self._autocomplete_popup
            if key == Qt.Key_Down and not (has_ctrl or has_alt or has_meta):
                if popup is not None:
                    popup.move_selection(+1)
                event.accept()
                return
            if key == Qt.Key_Up and not (has_ctrl or has_alt or has_meta):
                if popup is not None:
                    popup.move_selection(-1)
                event.accept()
                return
            if key == Qt.Key_Escape:
                self.hide_autocomplete_popup()
                self.hide_selection_mini_bar()
                event.accept()
                return
            if key == Qt.Key_Tab and not (has_ctrl or has_shift or has_alt or has_meta):
                if self._autocomplete_config.accept_with_tab:
                    self._accept_autocomplete_suggestion()
                    event.accept()
                    return
                self.hide_autocomplete_popup()
            elif key in (Qt.Key_Return, Qt.Key_Enter) and not (has_ctrl or has_shift or has_alt or has_meta):
                if self._autocomplete_config.accept_with_enter:
                    self._accept_autocomplete_suggestion()
                    event.accept()
                    return
                self.hide_autocomplete_popup()
            elif key in (Qt.Key_Return, Qt.Key_Enter) and has_ctrl:
                # Preserve Ctrl+Enter / Ctrl+Shift+Enter Kaomoji lines even when popup is open
                self.hide_autocomplete_popup()
            elif key in (
                Qt.Key_Left,
                Qt.Key_Right,
                Qt.Key_Home,
                Qt.Key_End,
                Qt.Key_PageUp,
                Qt.Key_PageDown,
                Qt.Key_Space,
                Qt.Key_Comma,
                Qt.Key_Colon,
                Qt.Key_Exclam,
                Qt.Key_Question,
                Qt.Key_ParenLeft,
                Qt.Key_ParenRight,
                Qt.Key_BracketLeft,
                Qt.Key_BracketRight,
            ):
                self.hide_autocomplete_popup()

        if key == Qt.Key_Escape:
            self.hide_selection_mini_bar()

        # Notepad++ Pass 3: Line Bookmarks (Ctrl+F2 / F2 / Shift+F2) & Column Editor (Alt+C)
        if self.is_line_bookmarks_enabled() and key == Qt.Key_F2 and not has_alt and not has_meta:
            if has_ctrl and not has_shift:
                self.toggle_bookmark()
                event.accept()
                return
            if not has_ctrl and not has_shift:
                self.jump_to_next_bookmark(reverse=False)
                event.accept()
                return
            if not has_ctrl and has_shift:
                self.jump_to_next_bookmark(reverse=True)
                event.accept()
                return
        if (
            self._notepadpp_features_config.column_editor_enabled
            and has_alt
            and not has_ctrl
            and not has_shift
            and not has_meta
            and key == Qt.Key_C
            and not self.isReadOnly()
        ):
            self.hide_autocomplete_popup()
            self.open_column_editor_dialog()
            event.accept()
            return

        # Notepad++ Line Operations: Ctrl+D, Ctrl+Shift+Up, Ctrl+Shift+Down
        if self._notepadpp_features_config.line_operations_enabled:
            if has_ctrl and not has_shift and not has_alt and not has_meta and key == Qt.Key_D and not self.isReadOnly():
                self.hide_autocomplete_popup()
                self.duplicate_current_line_or_selection()
                event.accept()
                return
            if has_ctrl and has_shift and not has_alt and not has_meta and key == Qt.Key_Up and not self.isReadOnly():
                self.hide_autocomplete_popup()
                self.move_current_lines_up()
                event.accept()
                return
            if has_ctrl and has_shift and not has_alt and not has_meta and key == Qt.Key_Down and not self.isReadOnly():
                self.hide_autocomplete_popup()
                self.move_current_lines_down()
                event.accept()
                return

        # Auto-Wrap Quotes & Brackets around active selection (single Ctrl+Z unwrap)
        if (
            self._power_ops_config.auto_wrap_pairs_enabled
            and not self.isReadOnly()
            and not has_ctrl
            and not has_alt
            and not has_meta
        ):
            pair = resolve_auto_wrap_pair(event.text(), self.textCursor().hasSelection())
            if pair is not None:
                open_ch, close_ch = pair
                self.hide_autocomplete_popup()
                self.hide_selection_mini_bar()
                cur = self.textCursor()
                sel_start = cur.selectionStart()
                sel_end = cur.selectionEnd()
                fmt = QTextCharFormat(cur.charFormat())
                if fmt.isAnchor():
                    fmt = self._plain_non_anchor_format()
                cur.beginEditBlock()
                cur.setPosition(sel_start)
                cur.insertText(open_ch, fmt)
                cur.setPosition(sel_end + len(open_ch))
                cur.insertText(close_ch, fmt)
                cur.setPosition(sel_start + len(open_ch))
                cur.setPosition(sel_end + len(open_ch), QTextCursor.MoveMode.KeepAnchor)
                cur.endEditBlock()
                self.setTextCursor(cur)
                if should_spark:
                    self._emit_typing_spark()
                event.accept()
                return

        # Plain-text paste bypass (Ctrl+Shift+V): skip HTML/TSV/Markdown table conversion
        if has_ctrl and has_shift and not has_alt and event.key() == Qt.Key_V and not self.isReadOnly():
            raw_text = QApplication.clipboard().text()
            if raw_text:
                normal_fmt = self._default_body_char_format()
                cur = self.textCursor()
                cur.beginEditBlock()
                cur.insertText(raw_text, normal_fmt)
                cur.setCharFormat(normal_fmt)
                cur.endEditBlock()
                self.setTextCursor(cur)
                self.setCurrentCharFormat(normal_fmt)
                if should_spark:
                    self._emit_typing_spark()
            event.accept()
            return

        # Default 3x3 Rich Table shortcut (Ctrl+Alt+Shift+T)
        if has_ctrl and has_shift and has_alt and event.key() == Qt.Key_T and not self.isReadOnly():
            self.insert_table(3, 3, has_header=True)
            event.accept()
            return

        # Smart Ctrl+A: 2-stage inside boxes/frames/CLI code blocks, 3-stage inside multi-cell data tables
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.smart_select_all()
            event.accept()
            return
        elif event.key() not in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            self._last_ctrl_a_empty_cell = None

        # Word-like data-table cell navigation (Tab, Shift+Tab / Backtab, Enter)
        if not self.isReadOnly() and not has_ctrl and not has_alt and not bool(mods & Qt.MetaModifier):
            tbl_cur = self.textCursor()
            active_tbl = tbl_cur.currentTable()
            if self._is_data_table(active_tbl):
                if event.key() == Qt.Key_Backtab or (event.key() == Qt.Key_Tab and has_shift):
                    self._move_table_cell(active_tbl, tbl_cur, forward=False)
                    event.accept()
                    return
                if event.key() == Qt.Key_Tab and not has_shift:
                    self._move_table_cell(active_tbl, tbl_cur, forward=True)
                    event.accept()
                    return
                if mods == Qt.NoModifier and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    super().keyPressEvent(event)
                    if should_spark:
                        self._emit_typing_spark()
                    event.accept()
                    return

        # Prevent link-bleed when typing immediately after an anchor boundary
        is_delimiter_or_printable = (
            event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab)
            or (bool(event.text()) and not has_ctrl and not bool(mods & Qt.AltModifier))
        )
        if is_delimiter_or_printable and (
            self.currentCharFormat().isAnchor() or self._is_at_anchor_right_boundary(self.textCursor())
        ):
            self._reset_anchor_format(self.textCursor())

        # Handle image deletion when an image is selected
        if self._selected_image_pos is not None:
            if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                c = self.textCursor()
                c.setPosition(self._selected_image_pos)
                c.setPosition(self._selected_image_pos + 1, QTextCursor.KeepAnchor)
                c.removeSelectedText()
                self._selected_image_pos = None
                self.viewport().update()
                if should_spark:
                    self._emit_typing_spark()
                event.accept()
                return
            elif not has_ctrl and not bool(mods & Qt.AltModifier):
                self._selected_image_pos = None
                self.viewport().update()

        # Handle Backspace / Delete removal of Word-style horizontal dividers and <hr> blocks
        if (
            event.key() in (Qt.Key_Backspace, Qt.Key_Delete)
            and not (mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
            and not self.isReadOnly()
        ):
            cur = self.textCursor()
            if cur.hasSelection():
                if self._remove_selection_touching_divider(cur):
                    if should_spark:
                        self._emit_typing_spark()
                    event.accept()
                    return
            else:
                handled = False
                if self._is_divider_block(cur.block()):
                    handled = self._remove_divider_block(
                        cur.block(),
                        prefer_next_caret=(event.key() == Qt.Key_Delete),
                    )
                elif event.key() == Qt.Key_Backspace and cur.atBlockStart():
                    target = self._find_divider_for_backspace(cur)
                    if target is not None:
                        handled = self._remove_divider_block(target, prefer_next_caret=True)
                elif event.key() == Qt.Key_Delete and cur.atBlockEnd():
                    target = self._find_divider_for_delete(cur)
                    if target is not None:
                        handled = self._remove_divider_block(target, prefer_next_caret=False)
                if handled:
                    if should_spark:
                        self._emit_typing_spark()
                    event.accept()
                    return

        # 0. In-Note Find / Replace: Ctrl+F (Find), Ctrl+H (Replace)
        if has_ctrl and not has_shift and not bool(mods & Qt.AltModifier):
            if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
                self.zoom_in()
                event.accept()
                return
            elif event.key() == Qt.Key_Minus:
                self.zoom_out()
                event.accept()
                return
            elif event.key() == Qt.Key_0:
                self.reset_zoom()
                event.accept()
                return
            elif event.key() == Qt.Key_F:
                if self.find_replace_bar.isVisible():
                    self.find_replace_bar.toggle_replace_mode()
                else:
                    self.show_find_replace(replace_mode=False)
                event.accept()
                return
            elif event.key() == Qt.Key_H:
                if self.find_replace_bar.isVisible() and self.find_replace_bar.replace_container.isVisible():
                    self.find_replace_bar.toggle_replace_mode()
                else:
                    self.show_find_replace(replace_mode=True)
                event.accept()
                return

        # 1. Slide / Move tab left or right: Ctrl+Shift+PageDown / PageUp
        if has_ctrl and has_shift:
            if event.key() == Qt.Key_C:
                self.copy_formatted_note()
                if parent_win := self.window():
                    if hasattr(parent_win, "status_bar"):
                        parent_win.status_bar.showMessage("✓ Copied formatted note (rich text & images) to clipboard!", 3500)
                event.accept()
                return
            elif event.key() == Qt.Key_PageDown:
                self.move_tab_requested.emit(+1)
                event.accept()
                return
            elif event.key() == Qt.Key_PageUp:
                self.move_tab_requested.emit(-1)
                event.accept()
                return

        # 2. Switch tab next or previous: Ctrl+PageDown / PageUp
        if has_ctrl and not has_shift:
            if event.key() == Qt.Key_PageDown:
                self.switch_tab_requested.emit(+1)
                event.accept()
                return
            elif event.key() == Qt.Key_PageUp:
                self.switch_tab_requested.emit(-1)
                event.accept()
                return

        # 3. Insert / Toggle Checklist Item: Ctrl+Alt+L
        if has_ctrl and bool(mods & Qt.AltModifier) and event.key() == Qt.Key_L:
            self.insert_checklist_item()
            event.accept()
            return

        # 3b. Insert Random Kaomoji Line (Ctrl+Enter) / Single Kaomoji (Ctrl+Shift+Enter)
        if has_ctrl and not bool(mods & Qt.AltModifier) and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.insert_random_kaomoji_line(single=has_shift)
            event.accept()
            return

        # 4a. Word-style Auto Horizontal Dividers (---, ___, ===, *** + plain Enter)
        if mods == Qt.NoModifier and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            cur_cursor = self.textCursor()
            if cur_cursor.currentTable() is None:
                trigger_char = self._match_auto_divider_char(cur_cursor.block().text())
                if trigger_char is not None:
                    self._insert_auto_divider(trigger_char)
                    if should_spark:
                        self._emit_typing_spark()
                    event.accept()
                    return

        # 4. Handle Enter continuation for checklists
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            cursor = self.textCursor()
            block = cursor.block()
            text = block.text().strip()
            if text in ("[ ]", "[✔]", "[x]", "[X]", "- [ ]", "- [x]"):
                # Empty checkbox line: clear only current block text without deleting preceding newline
                cursor.beginEditBlock()
                cursor.movePosition(QTextCursor.StartOfBlock)
                cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                cursor.endEditBlock()
                self.setTextCursor(cursor)
                if should_spark:
                    self._emit_typing_spark()
                event.accept()
                self._emit_checklist_stats()
                return
            elif text.startswith(("[ ]", "[✔]", "[x]", "[X]", "- [ ]", "- [x]")) and cursor.positionInBlock() > 0:
                # Checklist line with text: continue checklist on next line
                super().keyPressEvent(event)
                self.insert_checklist_item()
                if should_spark:
                    self._emit_typing_spark()
                event.accept()
                return

        super().keyPressEvent(event)

        # 5. Auto-convert [] or [ ] or - [ ] typed at line start when pressing space
        if event.key() == Qt.Key_Space:
            cursor = self.textCursor()
            block = cursor.block()
            text = block.text()
            trimmed = text.strip()
            if trimmed in ("[]", "[ ]", "- []", "- [ ]"):
                self._is_formatting = True
                try:
                    cursor.beginEditBlock()
                    cursor.setPosition(block.position())
                    cursor.setPosition(block.position() + len(text), QTextCursor.KeepAnchor)
                    cursor.insertHtml(self.CHECKBOX_UNCHECKED_HTML)
                    cursor.endEditBlock()
                    self.setTextCursor(cursor)
                finally:
                    self._is_formatting = False
                self._on_text_changed()
                if should_spark:
                    self._emit_typing_spark()
                return
            self._auto_link_preceding_word(on_enter=False)

        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._auto_link_preceding_word(on_enter=True)
        elif event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            cur = self.textCursor()
            if cur.block().text() == "" and (
                self.currentCharFormat().hasProperty(QTextCharFormat.ForegroundBrush)
                or cur.charFormat().hasProperty(QTextCharFormat.ForegroundBrush)
            ):
                normal_fmt = self._default_body_char_format()
                cur.setCharFormat(normal_fmt)
                self.setTextCursor(cur)
                self.setCurrentCharFormat(normal_fmt)

        if should_spark:
            self._emit_typing_spark()

        # Notepad++-style auto-completion refresh after character insertion / visible backspace
        if not self.isReadOnly() and not has_ctrl and not has_alt and not has_meta:
            ev_text = event.text()
            if key == Qt.Key_Backspace:
                if popup_was_visible:
                    self.trigger_autocomplete(manual=False)
            elif key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Delete):
                self.hide_autocomplete_popup()
            elif ev_text and ev_text.isprintable() and not ev_text.isspace():
                self.trigger_autocomplete(manual=False)

    def _auto_link_preceding_word(self, *, on_enter: bool = False) -> None:
        """Links a bare URL immediately preceding Space or Enter in-place without moving the active caret."""
        active_cursor = self.textCursor()
        active_block = active_cursor.block()

        if on_enter:
            if active_cursor.positionInBlock() != 0:
                return
            target_block = active_block.previous()
            if not target_block.isValid():
                return
            prefix_text = target_block.text()
        else:
            target_block = active_block
            pos_in_block = active_cursor.position() - target_block.position()
            if pos_in_block <= 1:
                return
            prefix_text = target_block.text()[: pos_in_block - 1]

        stripped = prefix_text.rstrip()
        if not stripped:
            return
        last_ws = max(stripped.rfind(" "), stripped.rfind("\t"), stripped.rfind("\u00a0"), stripped.rfind("\u2028"))
        token_start = last_ws + 1
        token_end = len(stripped)
        token = stripped[token_start:token_end]
        if not token or not self.URL_PATTERN.fullmatch(token):
            return

        doc_start = target_block.position() + token_start
        doc_end = target_block.position() + token_end
        link_cursor = QTextCursor(self.document())
        link_cursor.setPosition(doc_start)
        link_cursor.setPosition(doc_end, QTextCursor.KeepAnchor)
        if link_cursor.charFormat().isAnchor():
            return

        href = token if token.lower().startswith(("http://", "https://")) else f"http://{token}"
        link_fmt = QTextCharFormat()
        link_fmt.setAnchor(True)
        link_fmt.setAnchorHref(href)
        link_fmt.setForeground(QColor("#38bdf8"))
        link_fmt.setFontUnderline(True)

        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                link_cursor.beginEditBlock()
                link_cursor.mergeCharFormat(link_fmt)
                if not on_enter and doc_end < active_cursor.position():
                    plain_fmt = self._plain_non_anchor_format()
                    link_cursor.setPosition(doc_end)
                    link_cursor.setPosition(active_cursor.position(), QTextCursor.KeepAnchor)
                    link_cursor.setCharFormat(plain_fmt)
                link_cursor.endEditBlock()
                if self.currentCharFormat().isAnchor() or self._is_at_anchor_right_boundary(self.textCursor()):
                    self._reset_anchor_format(self.textCursor())
        finally:
            self._is_formatting = False

    @staticmethod
    def _default_body_char_format() -> QTextCharFormat:
        """Returns a clean default character format that clears anchors, bold, colors, and borders."""
        fmt = QTextCharFormat()
        fmt.setAnchor(False)
        fmt.setAnchorHref("")
        fmt.setFontWeight(QFont.Normal)
        fmt.setFontItalic(False)
        fmt.setFontUnderline(False)
        fmt.clearForeground()
        fmt.clearBackground()
        return fmt

    def set_kaomoji_color_mode(self, mode: Optional[str]) -> None:
        """Sets an explicit default Kaomoji color mode override for this editor."""
        self._kaomoji_color_mode = None if mode is None else normalize_kaomoji_color_mode(mode)

    def _resolve_kaomoji_color_mode(self, color_mode: Optional[str]) -> str:
        if color_mode is not None:
            return normalize_kaomoji_color_mode(color_mode)
        if self._kaomoji_color_mode is not None:
            return normalize_kaomoji_color_mode(self._kaomoji_color_mode)
        if (win := self.window()) is not None and hasattr(win, "get_kaomoji_color_mode"):
            return normalize_kaomoji_color_mode(win.get_kaomoji_color_mode())
        return normalize_kaomoji_color_mode(None)

    def insert_random_kaomoji_line(
        self,
        *,
        single: bool = False,
        color_mode: Optional[str] = None,
        rng: Optional[random.Random] = None,
    ) -> str:
        """Inserts a colorized random kaomoji line (or single kaomoji) safely in one undo step."""
        text = random_single_kaomoji(rng=rng) if single else format_kaomoji_line(rng=rng)
        resolved_mode = self._resolve_kaomoji_color_mode(color_mode)
        colored_html = colorize_kaomoji_line(
            text,
            mode=resolved_mode,
            rng=rng,
            theme=self._fx_config.theme_mode,
        )
        normal_fmt = self._default_body_char_format()
        cursor = self.textCursor()

        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                if cursor.hasSelection():
                    cursor.removeSelectedText()
                if not single and cursor.block().text().strip():
                    cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                cursor.setCharFormat(normal_fmt)
                cursor.insertHtml(colored_html)
                if not single and cursor.atBlockEnd():
                    cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                cursor.setCharFormat(normal_fmt)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False

        self.ensureCursorVisible()
        self._on_text_changed()
        return text

    def _insert_auto_divider(self, trigger_char: str) -> None:
        """Converts a standalone divider line (---, ___, ===, ***) into a horizontal rule in one undo step."""
        normal_fmt = self._default_body_char_format()
        divider_html = self._build_auto_divider_html(trigger_char)
        cursor = self.textCursor()
        block = cursor.block()

        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                cursor.setPosition(block.position())
                cursor.setPosition(block.position() + len(block.text()), QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                cursor.setBlockFormat(QTextBlockFormat())
                cursor.setCharFormat(normal_fmt)
                cursor.insertHtml(divider_html)

                tbl = cursor.currentTable()
                if tbl is not None:
                    last_pos = tbl.lastPosition()
                    if last_pos + 1 < self.document().characterCount():
                        cursor.setPosition(last_pos + 1)
                    else:
                        cursor.movePosition(QTextCursor.End)

                if cursor.currentTable() is not None or cursor.block().text().strip():
                    cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                else:
                    cursor.setBlockFormat(QTextBlockFormat())
                    cursor.setCharFormat(normal_fmt)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False

        self.ensureCursorVisible()
        self._on_text_changed()

    def _find_divider_for_backspace(self, cursor: QTextCursor) -> Optional[QTextBlock]:
        """Returns the divider block immediately preceding cursor when cursor is at column 0."""
        if not cursor.atBlockStart():
            return None
        prev = cursor.block().previous()
        if self._is_divider_block(prev):
            return prev
        if self._is_empty_root_block(prev) and self._is_divider_table(prev.previous()):
            return prev.previous()
        return None

    def _find_divider_for_delete(self, cursor: QTextCursor) -> Optional[QTextBlock]:
        """Returns the divider block immediately following cursor when cursor is at block end."""
        if not cursor.atBlockEnd():
            return None
        nxt = cursor.block().next()
        if self._is_divider_block(nxt):
            return nxt
        if self._is_empty_root_block(nxt) and self._is_divider_table(nxt.next()):
            return nxt.next()
        return None

    def _remove_divider_block(self, divider_block: QTextBlock, prefer_next_caret: bool = True) -> bool:
        """Removes a horizontal divider block/table atomically in one undoable edit block."""
        if not divider_block.isValid() or not self._is_divider_block(divider_block):
            return False

        doc = self.document()
        if doc is None:
            return False

        max_pos = max(0, doc.characterCount() - 1)
        normal_fmt = self._default_body_char_format()
        tbl = QTextCursor(divider_block).currentTable()

        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor = QTextCursor(doc)
                cursor.beginEditBlock()
                if tbl is not None and self._is_divider_table(tbl):
                    tbl_start_boundary = max(0, tbl.firstPosition() - 1)
                    tbl_end_boundary = min(max_pos, tbl.lastPosition() + 1)
                    before_blk = doc.findBlock(tbl_start_boundary)
                    after_blk = doc.findBlock(tbl_end_boundary)
                    before_is_empty = self._is_empty_root_block(before_blk)
                    after_is_empty = self._is_empty_root_block(after_blk)
                    prev_of_before = before_blk.previous()
                    next_of_after = after_blk.next()

                    if (
                        before_is_empty
                        and not prev_of_before.isValid()
                        and after_is_empty
                        and not next_of_after.isValid()
                    ):
                        # Divider is the only content in the document
                        cursor.setPosition(0)
                        cursor.setPosition(max_pos, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                        cursor.setBlockFormat(QTextBlockFormat())
                        cursor.setCharFormat(normal_fmt)
                    elif before_is_empty and not prev_of_before.isValid():
                        # Divider is at the very top of the document
                        del_end = (
                            next_of_after.position()
                            if (
                                after_is_empty
                                and next_of_after.isValid()
                                and not self._is_divider_block(next_of_after)
                            )
                            else tbl_end_boundary
                        )
                        cursor.setPosition(0)
                        cursor.setPosition(del_end, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                        cursor.setPosition(0)
                    elif after_is_empty and not next_of_after.isValid():
                        # Divider is at the very bottom of the document
                        del_start = (
                            prev_of_before.position() + len(prev_of_before.text())
                            if (
                                before_is_empty
                                and prev_of_before.isValid()
                                and not self._is_divider_block(prev_of_before)
                            )
                            else tbl_start_boundary
                        )
                        cursor.setPosition(del_start)
                        cursor.setPosition(max_pos, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                    else:
                        # Divider sits in the middle of the document
                        need_block_split = False
                        if before_is_empty and after_is_empty:
                            del_start = tbl_start_boundary
                            del_end = (
                                next_of_after.position()
                                if (
                                    next_of_after.isValid()
                                    and not self._is_divider_block(next_of_after)
                                )
                                else tbl_end_boundary
                            )
                        elif before_is_empty and not after_is_empty:
                            del_start = tbl_start_boundary
                            del_end = tbl_end_boundary
                        elif not before_is_empty and after_is_empty:
                            del_start = tbl_start_boundary
                            del_end = tbl_end_boundary
                        else:
                            del_start = tbl_start_boundary
                            del_end = tbl_end_boundary
                            need_block_split = True

                        cursor.setPosition(del_start)
                        cursor.setPosition(del_end, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        if need_block_split:
                            cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                        self._clear_divider_block_format(cursor)

                        if not before_is_empty and after_is_empty and prefer_next_caret:
                            nxt_surviving = cursor.block().next()
                            if nxt_surviving.isValid():
                                cursor.setPosition(nxt_surviving.position())
                        elif not prefer_next_caret:
                            prev_surviving = cursor.block().previous()
                            if prev_surviving.isValid() and not self._is_divider_block(prev_surviving):
                                cursor.setPosition(
                                    prev_surviving.position() + len(prev_surviving.text())
                                )
                                self._clear_divider_block_format(cursor)
                else:
                    # Block-level <hr> divider using BlockTrailingHorizontalRulerWidth
                    prev_blk = divider_block.previous()
                    next_blk = divider_block.next()
                    if not prev_blk.isValid() and not next_blk.isValid():
                        cursor.setPosition(0)
                        cursor.setPosition(max_pos, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        cursor.setBlockFormat(QTextBlockFormat())
                        cursor.setCharFormat(normal_fmt)
                    elif not prev_blk.isValid():
                        cursor.setPosition(0)
                        cursor.setPosition(next_blk.position(), QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                        cursor.setPosition(0)
                    elif not next_blk.isValid():
                        del_start = prev_blk.position() + len(prev_blk.text())
                        cursor.setPosition(del_start)
                        cursor.setPosition(max_pos, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                    else:
                        cursor.setPosition(divider_block.position())
                        cursor.setPosition(next_blk.position(), QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
                        self._clear_divider_block_format(cursor)
                        if not prefer_next_caret:
                            prev_surviving = cursor.block().previous()
                            if prev_surviving.isValid() and not self._is_divider_block(prev_surviving):
                                cursor.setPosition(
                                    prev_surviving.position() + len(prev_surviving.text())
                                )
                                self._clear_divider_block_format(cursor)

                if cursor.block().text() == "":
                    cursor.setCharFormat(normal_fmt)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False

        self.ensureCursorVisible()
        self._on_text_changed()
        return True

    def _remove_selection_touching_divider(self, cursor: QTextCursor) -> bool:
        """Removes a selection that spans or touches any divider cleanly without leaving ghost HR formatting."""
        if not cursor.hasSelection():
            return False
        doc = self.document()
        if doc is None:
            return False

        sel_start = cursor.selectionStart()
        sel_end = cursor.selectionEnd()
        start_blk = doc.findBlock(sel_start)
        end_blk = doc.findBlock(sel_end)

        touches_divider = False
        blk = start_blk
        end_num = end_blk.blockNumber() if end_blk.isValid() else doc.blockCount() - 1
        while blk.isValid() and blk.blockNumber() <= end_num:
            if self._is_divider_block(blk):
                touches_divider = True
                break
            blk = blk.next()
        if not touches_divider:
            return False

        max_pos = max(0, doc.characterCount() - 1)
        start_probe = QTextCursor(doc)
        start_probe.setPosition(sel_start)
        start_tbl = start_probe.currentTable()
        if start_tbl is not None and self._is_divider_table(start_tbl):
            sel_start = max(0, start_tbl.firstPosition() - 1)

        end_probe = QTextCursor(doc)
        end_probe.setPosition(sel_end)
        end_tbl = end_probe.currentTable()
        if end_tbl is not None and self._is_divider_table(end_tbl):
            sel_end = min(max_pos, end_tbl.lastPosition() + 1)

        normal_fmt = self._default_body_char_format()
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(doc)
                edit_cur.beginEditBlock()
                edit_cur.setPosition(sel_start)
                edit_cur.setPosition(sel_end, QTextCursor.KeepAnchor)
                edit_cur.removeSelectedText()
                self._clear_divider_block_format(edit_cur)
                if edit_cur.block().text() == "":
                    edit_cur.setCharFormat(normal_fmt)
                edit_cur.endEditBlock()
            self.setTextCursor(edit_cur)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False

        self.ensureCursorVisible()
        self._on_text_changed()
        return True

    def insert_embedded_image(self, source) -> None:
        """
        Compresses image to JPEG (85% quality), adds to document resources,
        caches bytes for auto-save, and inserts image into the cursor.
        """
        image_name, resource_url, jpeg_bytes, qimage = self.image_service.create_embedded_image(source)
        self.in_memory_images[image_name] = jpeg_bytes
        self.image_service.register_image_in_document(self.document(), image_name, qimage)

        cursor = self.textCursor()
        cursor.insertImage(resource_url)
        cursor.insertBlock()
        self.setTextCursor(cursor)
        self.image_inserted.emit(image_name)

    def insert_template_html(self, html: str) -> None:
        """
        Inserts structured or custom template HTML at the current cursor position, unpacking
        any embedded Base64 data URIs into local JPEG resources and updating in-memory caches.
        """
        data_uri_pattern = re.compile(
            r'''src=["']data:image/([a-zA-Z0-9]+);base64,([A-Za-z0-9+/=\s]+)["']''',
            re.IGNORECASE,
        )

        def repl(match: re.Match) -> str:
            b64_str = match.group(2).replace("\n", "").replace("\r", "").strip()
            try:
                raw_bytes = base64.b64decode(b64_str)
                if self.image_service:
                    image_name, resource_url, jpeg_bytes, qimage = self.image_service.create_embedded_image(raw_bytes)
                else:
                    image_name = f"{uuid.uuid4().hex}.jpg"
                    resource_url = f"{LOCAL_IMAGE_URL_PREFIX}{image_name}"
                    qimage = QImage()
                    qimage.loadFromData(raw_bytes)
                    jpeg_bytes = raw_bytes

                self.in_memory_images[image_name] = jpeg_bytes
                if self.image_service:
                    self.image_service.register_image_in_document(self.document(), image_name, qimage)
                else:
                    self.document().addResource(QTextDocument.ImageResource, QUrl(resource_url), qimage)
                return f'src="{resource_url}"'
            except Exception:
                return match.group(0)

        processed_html = data_uri_pattern.sub(repl, html)
        cursor = self.textCursor()
        cursor.insertHtml(processed_html)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        self._on_text_changed()

    def mark_as_lazy_stub(self) -> None:
        """Marks this editor as an unhydrated inactive stub without parsing HTML yet."""
        self._checklist_scan_timer.stop()
        self._content_loaded = False

    def load_content(self, html_content: str) -> None:
        """Populates document, normalizes legacy layout constraints, and loads SQLite images."""
        cleaned_html = self.sanitize_layout_html(html_content or "")
        self._checklist_scan_timer.stop()
        self._word_index_timer.stop()
        if hasattr(self, "_spellcheck_timer"):
            self._spellcheck_timer.stop()
            self._spellcheck_company_cache = None
            self._clear_spellcheck_selections()
        self._loading_content = True
        self._content_loaded = True
        self.blockSignals(True)
        try:
            if self.image_service is not None:
                self.image_service.load_scratchpad_images_into_document(self.scratchpad_id, self.document())
            self.setHtml(cleaned_html)
            self.sync_document_width()
        finally:
            self.blockSignals(False)
            self._loading_content = False
        self._rebuild_ticket_word_cache()
        self.reset_horizontal_scroll()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.update_width()
            self._line_number_gutter.update()
        self._emit_checklist_stats()
        if getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled and self.isVisible():
            self._schedule_spellcheck(150)

    def apply_synced_html(
        self,
        html_content: str,
        *,
        scratchpad_id: Optional[int] = None,
        in_memory_images: Optional[dict] = None,
        in_memory_image_edits: Optional[dict] = None,
    ) -> None:
        """Updates this editor's own QTextDocument from a peer pane without emitting content_modified or sharing documents."""
        if scratchpad_id is not None:
            self.scratchpad_id = scratchpad_id
        if in_memory_images is not None:
            self.in_memory_images = in_memory_images
        if in_memory_image_edits is not None:
            self.in_memory_image_edits = in_memory_image_edits
        cleaned_html = self.sanitize_layout_html(html_content or "")
        self._checklist_scan_timer.stop()
        self._word_index_timer.stop()
        if hasattr(self, "_spellcheck_timer"):
            self._spellcheck_timer.stop()
            self._spellcheck_company_cache = None
            self._clear_spellcheck_selections()
        self._loading_content = True
        self._content_loaded = True
        self.blockSignals(True)
        try:
            doc = self.document()
            if doc is not None:
                if self.image_service is not None and self.scratchpad_id:
                    self.image_service.load_scratchpad_images_into_document(self.scratchpad_id, doc)
                for uri, qimg in (self.in_memory_images or {}).items():
                    if isinstance(qimg, QImage) and not qimg.isNull():
                        doc.addResource(QTextDocument.ImageResource, QUrl(uri), qimg)
            self.setHtml(cleaned_html)
            self.sync_document_width()
        finally:
            self.blockSignals(False)
            self._loading_content = False
        self._rebuild_ticket_word_cache()
        self.reset_horizontal_scroll()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.update_width()
            self._line_number_gutter.update()
        self._emit_checklist_stats()
        if getattr(self, "_spellcheck_config", SpellCheckConfig()).enabled and self.isVisible():
            self._schedule_spellcheck(150)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            self.insertFromMimeData(event.mimeData())
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def _get_resize_handle_rect(self, rect: QRect) -> QRect:
        """Calculates bottom-right corner resize handle bounding box for an image."""
        handle_size = 9
        return QRect(rect.right() - handle_size + 1, rect.bottom() - handle_size + 1, handle_size, handle_size)

    def _get_image_info_at_doc_pos(self, doc_pos: int) -> Optional[dict]:
        """Returns geometry and metadata for the image at character index doc_pos."""
        if doc_pos < 0 or doc_pos >= self.document().characterCount():
            return None
        c = self.textCursor()
        c.setPosition(doc_pos)
        c.setPosition(doc_pos + 1, QTextCursor.KeepAnchor)
        fmt = c.charFormat()
        if not fmt.isImageFormat():
            return None
        img_fmt = fmt.toImageFormat()
        name = img_fmt.name()

        res = self.document().resource(QTextDocument.ImageResource, QUrl(name))
        if not isinstance(res, QImage) or res.isNull():
            raw_name = name.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            res = self.document().resource(QTextDocument.ImageResource, QUrl(f"{LOCAL_IMAGE_URL_PREFIX}{raw_name}"))
        if not isinstance(res, QImage) or res.isNull():
            raw_name = name.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            res = self.document().resource(QTextDocument.ImageResource, QUrl(raw_name))

        orig_w = res.width() if isinstance(res, QImage) and not res.isNull() else 100
        orig_h = res.height() if isinstance(res, QImage) and not res.isNull() else 100
        curr_w = int(img_fmt.width()) if img_fmt.width() > 0 else orig_w
        curr_h = int(img_fmt.height()) if img_fmt.height() > 0 else orig_h

        c0 = self.textCursor()
        c0.setPosition(doc_pos)
        c1 = self.textCursor()
        c1.setPosition(doc_pos + 1)
        r0 = self.cursorRect(c0)
        r1 = self.cursorRect(c1)
        w = r1.left() - r0.left()
        h = r0.height()
        rect = QRect(r0.left(), r0.top(), max(1, w if w > 0 else curr_w), max(1, h if h > 0 else curr_h))

        return {
            "pos": doc_pos,
            "name": name,
            "qimage": res,
            "current_width": curr_w,
            "current_height": curr_h,
            "original_width": orig_w,
            "original_height": orig_h,
            "rect": rect,
        }

    def _get_image_info_at_pos(self, pt: QPoint) -> Optional[dict]:
        """Checks if viewport position pt intersects an embedded image."""
        c = self.cursorForPosition(pt)
        pos = c.position()
        doc_len = self.document().characterCount()

        # Check candidate character positions around the hit point
        for candidate in (pos, pos - 1, pos + 1):
            if 0 <= candidate < doc_len:
                info = self._get_image_info_at_doc_pos(candidate)
                if info and info["rect"].adjusted(-3, -3, 3, 3).contains(pt):
                    return info

        return None

    def _get_image_at_pos(self, pos: QPoint) -> Optional[Tuple[str, QImage]]:
        """Checks if the given viewport position is over an embedded image (legacy/public API)."""
        info = self._get_image_info_at_pos(pos)
        if info and isinstance(info["qimage"], QImage) and not info["qimage"].isNull():
            return info["name"], info["qimage"]
        return None

    def _apply_image_size(self, pos: int, width: int, height: int) -> None:
        """Applies new width and height to the QTextImageFormat at character index pos."""
        if pos < 0 or pos >= self.document().characterCount():
            return
        c = self.textCursor()
        c.setPosition(pos)
        c.setPosition(pos + 1, QTextCursor.KeepAnchor)
        fmt = c.charFormat()
        if fmt.isImageFormat():
            img_fmt = fmt.toImageFormat()
            img_fmt.setWidth(float(width))
            img_fmt.setHeight(float(height))
            c.setCharFormat(img_fmt)
            self.viewport().update()

    def resize_image_at(self, pos: int, width: int, height: int) -> None:
        """Public API allowing programmatic proportional or custom image resizing."""
        self._apply_image_size(pos, width, height)

    def _quick_resize_image(self, info: dict, mode) -> None:
        """Resizes image via context menu preset or fits pane width."""
        pos = info["pos"]
        orig_w = info["original_width"]
        orig_h = info["original_height"]
        aspect = orig_w / max(1, orig_h)

        if mode == "fit":
            # Compute available width inside this editor pane (works in both normal and split views)
            avail_w = max(50, self.viewport().width() - 24)
            new_w = max(50, min(orig_w, avail_w))
            new_h = max(20, int(round(new_w / aspect)))
        else:
            pct = float(mode)
            new_w = max(20, int(round(orig_w * pct)))
            new_h = max(20, int(round(orig_h * pct)))

        self._apply_image_size(pos, new_w, new_h)
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar"):
                parent_win.status_bar.showMessage(f"✓ Resized image to {new_w} × {new_h} px", 3000)

    def _update_annotated_image(self, info: dict, new_qimage: QImage) -> None:
        """Updates the embedded image resource, in-memory cache, and document layout after annotation."""
        raw_name = info["name"].replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]

        # Compress the annotated QImage to JPEG (quality 82-85 per AGENTS.md)
        if self.image_service:
            jpeg_bytes = self.image_service.compress_qimage_to_jpeg(new_qimage)
        else:
            byte_array = QByteArray()
            buffer = QBuffer(byte_array)
            buffer.open(QIODevice.WriteOnly)
            new_qimage.save(buffer, "JPEG", 85)
            jpeg_bytes = bytes(byte_array.data())

        # Update in-memory images cache so auto-save writes the new blob to SQLite
        self.in_memory_images[raw_name] = jpeg_bytes

        # Update document resource cache under both image://local/<name> and <name>
        self.document().addResource(QTextDocument.ImageResource, QUrl(f"{LOCAL_IMAGE_URL_PREFIX}{raw_name}"), new_qimage)
        self.document().addResource(QTextDocument.ImageResource, QUrl(raw_name), new_qimage)

        # Update info dictionary with new image reference and dimensions
        info["qimage"] = new_qimage
        info["original_width"] = new_qimage.width()
        info["original_height"] = new_qimage.height()

        # Invalidate document layout for this position so the new image repaints immediately
        self.document().markContentsDirty(info["pos"], 1)

        # Mark modified so debounced auto-save triggers and syncs to database
        self.content_modified.emit(self.scratchpad_id)
        self.viewport().update()

    def _open_resize_dialog(self, info: dict) -> None:
        """Opens the ResizeImageDialog for custom dimensions, non-destructive markup, crop, and layers."""
        pos = info["pos"]
        avail_w = max(50, self.viewport().width() - 24)
        raw_name = info["name"].replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]

        # Resolve existing lazy non-destructive state (pending cache first, then repository)
        existing_orig_bytes: Optional[bytes] = None
        existing_edit_json: str = ""
        pending_edit = self.in_memory_image_edits.get(raw_name)
        if isinstance(pending_edit, dict):
            existing_orig_bytes = pending_edit.get("original_image_data")
            existing_edit_json = str(pending_edit.get("edit_state_json") or "")
        elif self.image_service is not None and hasattr(self.image_service, "get_image_edit_state"):
            stored_state = self.image_service.get_image_edit_state(self.scratchpad_id, raw_name)
            if isinstance(stored_state, dict):
                existing_orig_bytes = stored_state.get("original_image_data")
                existing_edit_json = str(stored_state.get("edit_state_json") or "")

        original_qimage: Optional[QImage] = None
        if existing_orig_bytes:
            loaded = QImage()
            if loaded.loadFromData(existing_orig_bytes):
                original_qimage = loaded

        parent_win = self.window()
        settings_svc = getattr(parent_win, "settings_service", None) if parent_win is not None else None

        dlg = ResizeImageDialog(
            current_width=info["current_width"],
            current_height=info["current_height"],
            original_width=original_qimage.width() if original_qimage is not None else info["original_width"],
            original_height=original_qimage.height() if original_qimage is not None else info["original_height"],
            max_pane_width=avail_w,
            image=info.get("qimage"),
            parent=self,
            visual_effects_config=self._fx_config,
            original_image=original_qimage,
            edit_state_json=existing_edit_json,
            settings_service=settings_svc,
        )
        if dlg.exec() == QDialog.Accepted:
            annotated = False
            if hasattr(dlg, "was_image_annotated") and dlg.was_image_annotated():
                annotated_img = dlg.get_annotated_image()
                if annotated_img and not annotated_img.isNull():
                    # Determine original_image_data without re-compressing existing stored bytes
                    burned = bool(hasattr(dlg, "was_redactions_burned") and dlg.was_redactions_burned())
                    if burned and hasattr(dlg, "get_original_image"):
                        burned_base = dlg.get_original_image()
                        if burned_base is not None and not burned_base.isNull():
                            if self.image_service:
                                orig_bytes_to_save: Optional[bytes] = self.image_service.compress_qimage_to_jpeg(burned_base)
                            else:
                                ba = QByteArray()
                                buf = QBuffer(ba)
                                buf.open(QIODevice.WriteOnly)
                                burned_base.save(buf, "JPEG", 85)
                                orig_bytes_to_save = bytes(ba.data())
                        else:
                            orig_bytes_to_save = None
                    elif existing_orig_bytes:
                        orig_bytes_to_save = existing_orig_bytes
                    else:
                        # First edit: snapshot pristine raw JPEG bytes lazily
                        orig_bytes_to_save = self.in_memory_images.get(raw_name)
                        if not orig_bytes_to_save and self.image_service is not None:
                            orig_bytes_to_save = self.image_service.get_image_bytes(self.scratchpad_id, raw_name)
                        if not orig_bytes_to_save and isinstance(info.get("qimage"), QImage) and not info["qimage"].isNull():
                            if self.image_service:
                                orig_bytes_to_save = self.image_service.compress_qimage_to_jpeg(info["qimage"])
                            else:
                                ba = QByteArray()
                                buf = QBuffer(ba)
                                buf.open(QIODevice.WriteOnly)
                                info["qimage"].save(buf, "JPEG", 85)
                                orig_bytes_to_save = bytes(ba.data())

                    edit_json = dlg.get_edit_state_json() if hasattr(dlg, "get_edit_state_json") else ""
                    if orig_bytes_to_save is not None or edit_json:
                        self.in_memory_image_edits[raw_name] = {
                            "original_image_data": orig_bytes_to_save,
                            "edit_state_json": edit_json,
                        }
                    self._update_annotated_image(info, annotated_img)
                    annotated = True
            new_w, new_h = dlg.get_dimensions()
            self._apply_image_size(pos, new_w, new_h)
            if parent_win := self.window():
                if hasattr(parent_win, "status_bar"):
                    if annotated:
                        parent_win.status_bar.showMessage(f"✓ Saved markup and resized image in Image Editor to {new_w} × {new_h} px", 3000)
                    else:
                        parent_win.status_bar.showMessage(f"✓ Resized image in Image Editor to {new_w} × {new_h} px", 3000)

    def _set_viewport_cursor_if_changed(self, shape: Qt.CursorShape) -> None:
        if self._last_hover_cursor_shape != shape:
            self._last_hover_cursor_shape = shape
            self.viewport().setCursor(shape)

    def _set_tooltip_if_changed(self, text: str) -> None:
        if self._last_hover_tooltip != text:
            self._last_hover_tooltip = text
            self.setToolTip(text)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        # 1. Active interactive resize dragging
        if getattr(self, "_is_resizing_image", False) and self._selected_image_pos is not None:
            dx = event.pos().x() - self._resize_start_pos.x()
            dy = event.pos().y() - self._resize_start_pos.y()
            if event.modifiers() & Qt.ShiftModifier:
                new_w = max(20, int(self._resize_orig_width + dx))
                new_h = max(20, int(self._resize_orig_height + dy))
            else:
                new_w = max(20, int(self._resize_orig_width + dx))
                new_h = max(20, int(round(new_w / self._resize_aspect_ratio)))
            self._resize_current_width = new_w
            self._resize_current_height = new_h
            self._set_viewport_cursor_if_changed(Qt.SizeFDiagCursor)
            self.viewport().update()
            show_aurora_tooltip(
                self.mapToGlobal(event.pos()),
                f"{new_w} × {new_h} px (Hold Shift to unconstrain)",
                owner=self,
                sticky=True,
            )
            event.accept()
            return

        # Skip anchor/image layout hit-testing completely while dragging/selecting text
        if event.buttons() != Qt.NoButton:
            self._set_viewport_cursor_if_changed(Qt.IBeamCursor)
            super().mouseMoveEvent(event)
            return

        pos_pt = event.position().toPoint()

        # 2. Check hover over corner resize handle of currently selected image
        if self._selected_image_pos is not None:
            info = self._get_image_info_at_doc_pos(self._selected_image_pos)
            if info:
                handle_rect = self._get_resize_handle_rect(info["rect"])
                if handle_rect.adjusted(-4, -4, 4, 4).contains(pos_pt):
                    self._set_viewport_cursor_if_changed(Qt.SizeFDiagCursor)
                    self._set_tooltip_if_changed("Drag to resize image (Hold Shift to unlock aspect ratio)")
                    super().mouseMoveEvent(event)
                    return

        # 3. Check hover over any image
        info = self._get_image_info_at_pos(pos_pt)
        if info:
            self._set_viewport_cursor_if_changed(Qt.PointingHandCursor)
            self._set_tooltip_if_changed("Click to select image • Double-click or Right-click to resize")
            super().mouseMoveEvent(event)
            return

        # 4. Standard link and checklist anchors (hover only)
        anchor = self.anchorAt(pos_pt)
        if anchor:
            if anchor.startswith("task://"):
                self._set_viewport_cursor_if_changed(Qt.PointingHandCursor)
                self._set_tooltip_if_changed("Click to toggle task completion")
            else:
                self._set_viewport_cursor_if_changed(Qt.PointingHandCursor)
                self._set_tooltip_if_changed(f"Open link: {anchor}")
        else:
            coord = self.get_tts_coordinator()
            if (
                coord is not None
                and coord.is_tab_reader_active(self.scratchpad_id)
                and bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            ):
                probe = self.cursorForPosition(pos_pt)
                state = coord.get_tab_state(self.scratchpad_id)
                if state is not None and resolve_word_jump_target(
                    self.toPlainText(), probe.position(), state
                ) is not None:
                    self._tts_ctrl_hover_active = True
                    self._set_viewport_cursor_if_changed(Qt.PointingHandCursor)
                    self._set_tooltip_if_changed("Ctrl+Click to jump reader to this word")
                    super().mouseMoveEvent(event)
                    return
            self._tts_ctrl_hover_active = False
            self._set_viewport_cursor_if_changed(Qt.IBeamCursor)
            self._set_tooltip_if_changed("")
        super().mouseMoveEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Control and getattr(self, "_tts_ctrl_hover_active", False):
            self._tts_ctrl_hover_active = False
            self._set_viewport_cursor_if_changed(Qt.IBeamCursor)
            self._set_tooltip_if_changed("")
        super().keyReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        if getattr(self, "_tts_ctrl_hover_active", False):
            self._tts_ctrl_hover_active = False
            self._set_viewport_cursor_if_changed(Qt.IBeamCursor)
            self._set_tooltip_if_changed("")
        super().leaveEvent(event)

    def eventFilter(self, watched, event):
        if watched == self.viewport() and event.type() in (QEvent.MouseButtonPress, QEvent.FocusIn):
            self.setFocus()
            self.editor_focused.emit(self.scratchpad_id)
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.hide_autocomplete_popup()
        self.setFocus()
        self._mark_caret_activity()
        self.editor_focused.emit(self.scratchpad_id)
        if event.button() == Qt.LeftButton:
            # 0. Ctrl+Click word-jump while TTS reader is active (strict anchor/checklist/image safety)
            if bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                coord = self.get_tts_coordinator()
                if coord is not None and coord.is_tab_reader_active(self.scratchpad_id):
                    click_pt = event.position().toPoint()
                    click_anchor = self.anchorAt(click_pt)
                    click_img = self._get_image_info_at_pos(click_pt)
                    click_cursor = self.cursorForPosition(click_pt)
                    plain_text = self.toPlainText()
                    c_pos = click_cursor.position()
                    is_img_char = 0 <= c_pos < len(plain_text) and plain_text[c_pos] == "\ufffc"
                    if not click_anchor and click_img is None and not is_img_char:
                        if coord.jump_to_doc_pos(self.scratchpad_id, self, c_pos):
                            event.accept()
                            return

            # 1. Check if clicking on the resize handle of an already selected image
            if self._selected_image_pos is not None:
                img_info = self._get_image_info_at_doc_pos(self._selected_image_pos)
                if img_info:
                    handle_rect = self._get_resize_handle_rect(img_info["rect"])
                    if handle_rect.adjusted(-4, -4, 4, 4).contains(event.pos()):
                        self._is_resizing_image = True
                        self._resize_start_pos = event.pos()
                        self._resize_orig_width = img_info["current_width"]
                        self._resize_orig_height = img_info["current_height"]
                        self._resize_current_width = img_info["current_width"]
                        self._resize_current_height = img_info["current_height"]
                        self._resize_aspect_ratio = img_info["original_width"] / max(1, img_info["original_height"])
                        event.accept()
                        return

            # 2. Check if clicking on an image to select it
            clicked_img = self._get_image_info_at_pos(event.position().toPoint())
            if clicked_img:
                self._selected_image_pos = clicked_img["pos"]
                self.viewport().update()
                c = self.textCursor()
                c.setPosition(clicked_img["pos"] + 1)
                self.setTextCursor(c)
                event.accept()
                return
            else:
                if self._selected_image_pos is not None:
                    self._selected_image_pos = None
                    self.viewport().update()

            self._pressed_anchor = self.anchorAt(event.position().toPoint())
            self._pressed_pos = event.position().toPoint()
            self._is_mouse_dragging = True
            self.hide_selection_mini_bar()
            self.drag_state_changed.emit(True)
        else:
            self._pressed_anchor = ""
            self._pressed_pos = QPoint()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Opens ResizeImageDialog if double-clicking an embedded image."""
        img_info = self._get_image_info_at_pos(event.pos())
        if img_info:
            self._open_resize_dialog(img_info)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Applies dragged resize dimensions, launches external links, or toggles task checkboxes."""
        if self._is_mouse_dragging:
            self._is_mouse_dragging = False
            self.drag_state_changed.emit(False)

        if getattr(self, "_is_resizing_image", False) and self._selected_image_pos is not None:
            self._is_resizing_image = False
            new_w = getattr(self, "_resize_current_width", 0)
            new_h = getattr(self, "_resize_current_height", 0)
            if new_w > 0 and new_h > 0:
                self._apply_image_size(self._selected_image_pos, new_w, new_h)
                if parent_win := self.window():
                    if hasattr(parent_win, "status_bar"):
                        parent_win.status_bar.showMessage(f"✓ Resized image to {new_w} × {new_h} px", 3000)
            self.viewport().setCursor(Qt.IBeamCursor)
            self.viewport().update()
            hide_aurora_tooltip()
            event.accept()
            return

        if event.button() == Qt.LeftButton:
            pos_pt = event.position().toPoint()
            anchor = self.anchorAt(pos_pt)
            click_distance = (pos_pt - self._pressed_pos).manhattanLength() if not self._pressed_pos.isNull() else 0
            # Do NOT open links if the user dragged to select text across a link
            if anchor and anchor == self._pressed_anchor and click_distance <= 6:
                if anchor.startswith("task://"):
                    self._toggle_checkbox_at(pos_pt)
                    event.accept()
                    return
                target_url = anchor if not anchor.startswith("www.") else f"http://{anchor}"
                QDesktopServices.openUrl(QUrl(target_url))
                event.accept()
                return

            # Direct click on bracket checkboxes even if anchor wasn't hit
            cursor = self.cursorForPosition(pos_pt)
            block = cursor.block()
            line_text = block.text()
            pos_in_block = cursor.position() - block.position()
            for sym in ("[ ]", "[✔]", "[x]", "[X]"):
                if sym in line_text:
                    idx = line_text.find(sym)
                    if abs(pos_in_block - idx) <= 4:
                        self._toggle_checkbox_at(pos_pt)
                        event.accept()
                        return
        super().mouseReleaseEvent(event)
        self.setFocus()
        self.editor_focused.emit(self.scratchpad_id)
        if self.textCursor().hasSelection():
            self.show_selection_mini_bar()
        else:
            self.hide_selection_mini_bar()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._selected_image_pos is not None:
            img_info = self._get_image_info_at_doc_pos(self._selected_image_pos)
            if img_info:
                rect = img_info["rect"]
                painter = QPainter(self.viewport())
                painter.setRenderHint(QPainter.Antialiasing)

                # Selection outline
                pen = QPen(QColor("#007acc"), 2, Qt.SolidLine)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawRect(rect)

                # Corner resize handle
                handle_rect = self._get_resize_handle_rect(rect)
                painter.setPen(QPen(QColor("#ffffff"), 1))
                painter.setBrush(QColor("#007acc"))
                painter.drawRect(handle_rect)

                # Rubber-band preview during drag resizing
                if getattr(self, "_is_resizing_image", False):
                    preview_w = getattr(self, "_resize_current_width", rect.width())
                    preview_h = getattr(self, "_resize_current_height", rect.height())
                    preview_rect = QRect(rect.left(), rect.top(), preview_w, preview_h)

                    preview_pen = QPen(QColor("#60a5fa"), 2, Qt.DashLine)
                    painter.setPen(preview_pen)
                    painter.setBrush(QColor(96, 165, 250, 35))
                    painter.drawRect(preview_rect)

                    dim_text = f" {preview_w} × {preview_h} px "
                    metrics = painter.fontMetrics()
                    text_w = metrics.horizontalAdvance(dim_text) + 8
                    text_h = metrics.height() + 4
                    badge_rect = QRect(preview_rect.right() - text_w, preview_rect.bottom() + 4, text_w, text_h)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(30, 30, 30, 220))
                    painter.drawRoundedRect(badge_rect, 3, 3)
                    painter.setPen(QColor("#ffffff"))
                    painter.drawText(badge_rect, Qt.AlignCenter, dim_text)

                painter.end()

        self._paint_iridescent_caret(event)

    def focusInEvent(self, event) -> None:
        """Notifies main window when this editor receives focus for active tracking."""
        super().focusInEvent(event)
        self.setFocus()
        self.sync_editor_overlays()
        self.reset_horizontal_scroll()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.resume_animation()
        self._last_caret_activity_ts = time.monotonic()
        self._sync_caret_timer_state()
        self._request_caret_repaint()
        self.editor_focused.emit(self.scratchpad_id)

    def focusOutEvent(self, event) -> None:
        self.hide_autocomplete_popup()
        self.hide_selection_mini_bar()
        self.stop_caret_animation()
        super().focusOutEvent(event)

    def hideEvent(self, event) -> None:
        self.hide_autocomplete_popup()
        self.hide_selection_mini_bar()
        self.stop_caret_animation()
        if hasattr(self, "_spellcheck_timer"):
            self._spellcheck_timer.stop()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.stop_animation()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self.hide_autocomplete_popup()
        self._word_index_timer.stop()
        if hasattr(self, "_spellcheck_timer"):
            self._spellcheck_timer.stop()
        self.hide_selection_mini_bar()
        self.stop_caret_animation()
        if getattr(self, "_line_number_gutter", None) is not None:
            self._line_number_gutter.stop_animation()
        if self._active_ai_preview_dialog is not None:
            try:
                self._active_ai_preview_dialog.close()
            except RuntimeError:
                pass
            self._active_ai_preview_dialog = None
        if self._active_screenshot_ocr_dialog is not None:
            try:
                self._active_screenshot_ocr_dialog.close()
            except RuntimeError:
                pass
            self._active_screenshot_ocr_dialog = None
        if self._ollama_controller is not None:
            self._ollama_controller.shutdown()
        super().closeEvent(event)

    def resolve_ollama_client(self) -> OllamaClient:
        """Resolve configured OllamaClient from editor factory or parent window without SQL."""
        if callable(self._ollama_client_factory):
            return self._ollama_client_factory()
        parent_win = self.window()
        if parent_win is not None:
            if hasattr(parent_win, "_build_ollama_client") and callable(parent_win._build_ollama_client):
                return parent_win._build_ollama_client()
            handlers = getattr(parent_win, "_action_handlers", None)
            if isinstance(handlers, dict):
                builder = handlers.get("build_ollama_client")
                if callable(builder):
                    return builder()
        return OllamaClient(model=DEFAULT_OLLAMA_CHAT_MODEL)

    @staticmethod
    def _plain_body_char_format() -> QTextCharFormat:
        plain_fmt = QTextCharFormat()
        plain_fmt.setAnchor(False)
        plain_fmt.setAnchorHref("")
        plain_fmt.setFontUnderline(False)
        plain_fmt.clearForeground()
        plain_fmt.setForeground(QColor("#cccccc"))
        return plain_fmt

    def _is_selection_snapshot_valid(self, snapshot: SelectionSnapshot) -> bool:
        max_pos = max(0, self.document().characterCount() - 1)
        if snapshot.start < 0 or snapshot.end > max_pos or snapshot.end < snapshot.start:
            return False
        probe = QTextCursor(self.document())
        probe.setPosition(snapshot.start)
        probe.setPosition(snapshot.end, QTextCursor.MoveMode.KeepAnchor)
        return is_selection_snapshot_valid(probe.selectedText(), snapshot)

    def _insert_checklist_batch_at_cursor(
        self,
        cursor: QTextCursor,
        items: list[str],
        plain_fmt: QTextCharFormat,
    ) -> None:
        cleaned = [" ".join(str(s).split()).strip() for s in items if str(s).strip()]
        for idx, step in enumerate(cleaned):
            cursor.insertHtml(self.CHECKBOX_UNCHECKED_HTML)
            cursor.setCharFormat(plain_fmt)
            cursor.insertText(step, plain_fmt)
            if idx < len(cleaned) - 1:
                cursor.insertText("\n", plain_fmt)

    def _apply_ai_replace_selection(self, snapshot: SelectionSnapshot, result: Any) -> bool:
        if not self._is_selection_snapshot_valid(snapshot):
            return False
        plain_fmt = self._plain_body_char_format()
        cursor = QTextCursor(self.document())
        cursor.setPosition(snapshot.start)
        cursor.setPosition(snapshot.end, QTextCursor.MoveMode.KeepAnchor)

        is_checklist = isinstance(result, ChecklistConversionResult)
        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            try:
                cursor.setCharFormat(plain_fmt)
                if is_checklist:
                    cursor.removeSelectedText()
                    self._insert_checklist_batch_at_cursor(cursor, result.items, plain_fmt)
                else:
                    cursor.insertText(str(result or "").strip(), plain_fmt)
            finally:
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(plain_fmt)
        finally:
            self._is_formatting = False

        self._on_text_changed()
        if is_checklist:
            self._checklist_scan_timer.stop()
            self._emit_checklist_stats()
        self.setFocus()
        return True

    def _apply_ai_insert_below(self, snapshot: SelectionSnapshot, result: Any) -> None:
        plain_fmt = self._plain_body_char_format()
        max_pos = max(0, self.document().characterCount() - 1)
        anchor_pos = min(max(0, snapshot.end), max_pos)
        cursor = QTextCursor(self.document())
        cursor.setPosition(anchor_pos)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)

        is_checklist = isinstance(result, ChecklistConversionResult)
        self._is_formatting = True
        try:
            cursor.beginEditBlock()
            try:
                cursor.setCharFormat(plain_fmt)
                cursor.insertText("\n", plain_fmt)
                if is_checklist:
                    self._insert_checklist_batch_at_cursor(cursor, result.items, plain_fmt)
                else:
                    cursor.insertText(str(result or "").strip(), plain_fmt)
            finally:
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(plain_fmt)
        finally:
            self._is_formatting = False

        self._on_text_changed()
        if is_checklist:
            self._checklist_scan_timer.stop()
            self._emit_checklist_stats()
        self.setFocus()

    def trigger_local_ai_selection_action(
        self,
        action_id: str,
        *,
        show_modal: bool = True,
    ) -> Optional[AiSelectionPreviewDialog]:
        """Snapshot the active selection and launch the non-blocking AI preview modal."""
        cursor = self.textCursor()
        selected_raw = cursor.selectedText() if cursor.hasSelection() else ""
        if not cursor.hasSelection() or not normalize_qt_text(selected_raw).strip():
            self._on_ollama_status_changed("Ollama: select text first.", 3000)
            return None

        snapshot = SelectionSnapshot(
            start=cursor.selectionStart(),
            end=cursor.selectionEnd(),
            original_text=selected_raw,
        )
        spec = get_action_spec(action_id)
        client = self.resolve_ollama_client()
        model_name = (client.model or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL

        if self._active_ai_preview_dialog is not None:
            try:
                self._active_ai_preview_dialog.close()
            except RuntimeError:
                pass
            self._active_ai_preview_dialog = None
        if self._active_screenshot_ocr_dialog is not None:
            try:
                self._active_screenshot_ocr_dialog.close()
            except RuntimeError:
                pass
            self._active_screenshot_ocr_dialog = None

        if action_id == "editor_selection_to_checklists":
            worker_fn = lambda: convert_selection_to_checklists(
                snapshot.original_text,
                base_url=client.base_url,
                model=model_name,
                client=client,
            )
        else:
            worker_fn = lambda: run_text_action(
                action_id,
                snapshot.original_text,
                base_url=client.base_url,
                model=model_name,
                client=client,
            )

        dlg = AiSelectionPreviewDialog(
            action_id,
            spec.label,
            snapshot,
            model_name=model_name,
            worker_fn=worker_fn,
            is_snapshot_still_valid=self._is_selection_snapshot_valid,
            on_replace=self._apply_ai_replace_selection,
            on_insert_below=self._apply_ai_insert_below,
            auto_start=True,
            parent=self.window() or self,
        )
        self._active_ai_preview_dialog = dlg
        if show_modal:
            dlg.exec()
        else:
            dlg.show()
        return dlg

    def get_ollama_controller(self) -> OllamaContextMenuController:
        """Return lazy-initialized Local Ollama context-menu controller for this editor."""
        if self._ollama_controller is None:
            ctrl = OllamaContextMenuController(self, parent=self)
            ctrl.status_changed.connect(self._on_ollama_status_changed)
            self._ollama_controller = ctrl
        return self._ollama_controller

    def _on_ollama_status_changed(self, message: str, timeout_ms: int = 3500) -> None:
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar") and parent_win.status_bar is not None:
                parent_win.status_bar.showMessage(message, timeout_ms)

    def _find_image_doc_pos(self, image_name: str, preferred_pos: int = -1) -> int:
        doc = self.document()
        if doc is None:
            return -1
        char_count = doc.characterCount()
        target_raw = image_name.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
        if 0 <= preferred_pos < char_count:
            c = self.textCursor()
            c.setPosition(preferred_pos)
            c.setPosition(preferred_pos + 1, QTextCursor.KeepAnchor)
            fmt = c.charFormat()
            if fmt.isImageFormat():
                cand = fmt.toImageFormat().name().replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
                if cand == target_raw:
                    return preferred_pos
        for pos in range(char_count):
            c = self.textCursor()
            c.setPosition(pos)
            c.setPosition(pos + 1, QTextCursor.KeepAnchor)
            fmt = c.charFormat()
            if fmt.isImageFormat():
                cand = fmt.toImageFormat().name().replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
                if cand == target_raw:
                    return pos
        return -1

    def insert_ocr_caption_below_image(
        self,
        image_pos: int,
        image_name: str,
        caption_text: str,
    ) -> bool:
        """Inserts a compact plain-text OCR caption directly below *image_name* in 1 undo step."""
        clean_caption = normalize_qt_text(caption_text or "").strip()
        if not clean_caption:
            return False
        doc = self.document()
        if doc is None:
            return False

        resolved_pos = self._find_image_doc_pos(image_name, preferred_pos=image_pos)
        insert_pos = min(max(0, resolved_pos + 1), max(0, doc.characterCount() - 1)) if resolved_pos >= 0 else self.textCursor().position()

        cursor = self.textCursor()
        cursor.setPosition(insert_pos)
        plain_fmt = self._plain_body_char_format()
        cursor.beginEditBlock()
        try:
            cursor.setCharFormat(plain_fmt)
            cursor.insertText(f"\n{clean_caption}\n", plain_fmt)
        finally:
            cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.setCurrentCharFormat(plain_fmt)
        return True

    def open_screenshot_ocr_dialog(
        self,
        img_info: dict,
        *,
        show_modal: bool = True,
        auto_start: bool = True,
    ) -> Optional[ScreenshotOcrDialog]:
        """Opens non-destructive Screenshot Vision OCR preview & FTS5 indexer for *img_info*."""
        if not self.image_service:
            self._on_ollama_status_changed("Image service unavailable for OCR.", 3000)
            return None

        img_url = str(img_info.get("name", "") or "")
        raw_name = img_url.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
        if not raw_name:
            return None
        image_pos = int(img_info.get("pos", -1))

        if self._active_screenshot_ocr_dialog is not None:
            try:
                self._active_screenshot_ocr_dialog.close()
            except RuntimeError:
                pass
            self._active_screenshot_ocr_dialog = None

        client = self.resolve_ollama_client()
        model_name = (client.model or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
        existing_ocr = self.image_service.get_image_ocr(raw_name, scratchpad_id=self.scratchpad_id)

        fallback_bytes = self.in_memory_images.get(raw_name)
        if not fallback_bytes:
            qimg = img_info.get("qimage")
            if isinstance(qimg, QImage) and not qimg.isNull():
                fallback_bytes = self.image_service.compress_qimage_to_jpeg(qimg)

        def _run_ocr_index() -> dict:
            return self.image_service.index_screenshot_ocr(
                raw_name,
                base_url=client.base_url,
                model=model_name,
                scratchpad_id=self.scratchpad_id,
                fallback_bytes=fallback_bytes,
                client=client,
            )

        def _on_indexed(sid: int, img_name: str) -> None:
            parent_win = self.window()
            if parent_win is not None and hasattr(parent_win, "_on_screenshot_ocr_indexed"):
                parent_win._on_screenshot_ocr_indexed(sid, img_name)

        dlg = ScreenshotOcrDialog(
            raw_name,
            self.scratchpad_id,
            existing_ocr=existing_ocr,
            model_name=model_name,
            scan_fn=_run_ocr_index,
            on_insert_caption=lambda text, p=image_pos, n=raw_name: self.insert_ocr_caption_below_image(p, n, text),
            auto_start=auto_start,
            parent=self.window() or self,
        )
        dlg.ocr_indexed.connect(_on_indexed)
        self._active_screenshot_ocr_dialog = dlg
        if show_modal:
            dlg.exec()
        else:
            dlg.show()
        return dlg

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self.hide_selection_mini_bar()
        super().scrollContentsBy(dx, dy)
        self._request_caret_repaint()

    @property
    def selection_mini_bar(self) -> SelectionMiniBar:
        return self._ensure_selection_mini_bar()

    def _ensure_selection_mini_bar(self) -> SelectionMiniBar:
        if self._selection_mini_bar is None:
            bar = SelectionMiniBar(self)
            bar.bold_toggled.connect(self._toggle_selection_bold)
            bar.italic_toggled.connect(self._toggle_selection_italic)
            bar.underline_toggled.connect(self._toggle_selection_underline)
            bar.text_color_requested.connect(self._pick_selection_text_color)
            bar.highlight_color_requested.connect(self._pick_selection_highlight_color)
            bar.box_action_requested.connect(self._toggle_selection_rounded_box)
            self._selection_mini_bar = bar
        return self._selection_mini_bar

    def _on_selection_changed_for_mini_bar(self) -> None:
        if getattr(self, "_find_in_progress", False) or (
            hasattr(self, "find_replace_bar") and self.find_replace_bar and self.find_replace_bar.isVisible()
        ):
            self.hide_selection_mini_bar()
            return
        if not self.textCursor().hasSelection():
            self.hide_selection_mini_bar()
        elif not self._is_mouse_dragging and self.hasFocus():
            self._mini_bar_timer.start()

    def _on_selection_mini_bar_timeout(self) -> None:
        if not self._is_mouse_dragging and self.hasFocus() and self.textCursor().hasSelection():
            self.show_selection_mini_bar()

    def show_selection_mini_bar(self) -> bool:
        """Positions and displays the floating mini formatting bar above the active selection."""
        cursor = self.textCursor()
        if not cursor.hasSelection() or not self.isVisible():
            self.hide_selection_mini_bar()
            return False

        bar = self._ensure_selection_mini_bar()
        fmt = cursor.charFormat()
        bar.sync_state(
            bold=(fmt.fontWeight() == QFont.Bold),
            italic=fmt.fontItalic(),
            underline=fmt.fontUnderline(),
            in_box=self.is_selection_or_cursor_in_rounded_box(),
        )

        end_cur = QTextCursor(self.document())
        end_cur.setPosition(cursor.selectionEnd())
        start_cur = QTextCursor(self.document())
        start_cur.setPosition(cursor.selectionStart())
        r_start = self.cursorRect(start_cur)
        r_end = self.cursorRect(end_cur)
        sel_rect = r_start.united(r_end)
        global_rect = QRect(
            self.viewport().mapToGlobal(sel_rect.topLeft()),
            self.viewport().mapToGlobal(sel_rect.bottomRight()),
        ).normalized()

        screen = self.screen() or QApplication.primaryScreen()
        screen_rect = screen.availableGeometry() if screen is not None else QRect()
        bar.show_above_rect(global_rect, screen_rect=screen_rect)
        return True

    def hide_selection_mini_bar(self) -> None:
        """Hides the floating mini formatting bar immediately without affecting editor focus."""
        if hasattr(self, "_mini_bar_timer"):
            self._mini_bar_timer.stop()
        if getattr(self, "_selection_mini_bar", None) is not None and self._selection_mini_bar.isVisible():
            self._selection_mini_bar.hide()

    def _apply_mini_bar_char_format(self, fmt: QTextCharFormat) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            cursor.mergeCharFormat(fmt)
            self.setTextCursor(cursor)
        self.mergeCurrentCharFormat(fmt)
        self.setFocus()
        if self.textCursor().hasSelection():
            self.show_selection_mini_bar()

    def _toggle_selection_bold(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if checked else QFont.Normal)
        self._apply_mini_bar_char_format(fmt)

    def _toggle_selection_italic(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(bool(checked))
        self._apply_mini_bar_char_format(fmt)

    def _toggle_selection_underline(self, checked: bool) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(bool(checked))
        self._apply_mini_bar_char_format(fmt)

    def _pick_selection_text_color(self) -> None:
        color = pick_cyber_color(Qt.white, self, "Select Text Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            self._apply_mini_bar_char_format(fmt)

    def _pick_selection_highlight_color(self) -> None:
        color = pick_cyber_color(QColor("#264f78"), self, "Select Highlight Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setBackground(color)
            self._apply_mini_bar_char_format(fmt)

    def _toggle_selection_rounded_box(self) -> None:
        if self.is_selection_or_cursor_in_rounded_box():
            self.remove_rounded_box_from_selection_or_block()
        else:
            self.wrap_selection_in_rounded_box()
        self.setFocus()

    def _copy_image_to_clipboard(self, qimage: QImage) -> None:
        """Copies image to system clipboard and notifies status bar."""
        QApplication.clipboard().setImage(qimage)
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar"):
                parent_win.status_bar.showMessage("✓ Copied image to clipboard!", 3000)

    def _save_image_to_file(self, image_url: str, qimage: QImage) -> None:
        """Prompts save dialog and exports the image to PNG or JPEG on disk."""
        base_name = image_url.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
        if not base_name.lower().endswith((".png", ".jpg", ".jpeg")):
            base_name = f"{base_name}.png"

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Image As",
            base_name,
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg);;All Files (*)",
        )
        if not file_path:
            return

        # Check if we have original JPEG bytes cached in memory or in SQLite
        raw_name = image_url.replace(LOCAL_IMAGE_URL_PREFIX, "")
        raw_bytes = self.in_memory_images.get(raw_name)
        if not raw_bytes and self.image_service:
            raw_bytes = self.image_service.repo.get_image(self.scratchpad_id, raw_name)

        if raw_bytes and (file_path.lower().endswith(".jpg") or file_path.lower().endswith(".jpeg")):
            with open(file_path, "wb") as f:
                f.write(raw_bytes)
        else:
            qimage.save(file_path)

        if parent_win := self.window():
            if hasattr(parent_win, "status_bar"):
                parent_win.status_bar.showMessage(f"✓ Saved image to {file_path}", 3500)

    def create_custom_context_menu(self, pos: QPoint) -> IridescentGlassMenu:
        """Constructs curated, context-aware context menu without dead actions."""
        self.hide_selection_mini_bar()
        img_info_full = self._get_image_info_at_pos(pos)
        menu = IridescentGlassMenu(parent=self, animated=is_global_glass_menu_enabled())
        cursor = self.textCursor()
        has_selection = cursor.hasSelection()
        in_rounded_box = self.is_selection_or_cursor_in_rounded_box()
        anchor = self.anchorAt(pos)
        parent_win = self.window()

        # 0. Spell-Check corrections section (prepended at top when enabled & over a misspelled word)
        spell_word_folded = ""
        sc_cfg = getattr(self, "_spellcheck_config", SpellCheckConfig())
        if (
            sc_cfg.enabled
            and is_spellchecker_available()
            and not self.isReadOnly()
            and img_info_full is None
        ):
            sc_timer = getattr(self, "_spellcheck_timer", None)
            if sc_timer is not None and sc_timer.isActive():
                self.run_spellcheck_now()
            matched_span = self._find_misspelled_span_at_pos(pos)
            if matched_span is not None:
                s_start, s_end, s_word = matched_span
                spell_word_folded = fold_text(s_word)
                suggestions = self._spellchecker.suggest_corrections(
                    s_word,
                    language=sc_cfg.language,
                    max_suggestions=5,
                )
                if suggestions:
                    for sug in suggestions:
                        act_sug = menu.addAction(f"✏️ {sug}")
                        act_sug.triggered.connect(
                            lambda checked=False, a=s_start, b=s_end, r=sug: self._replace_misspelled_span(a, b, r)
                        )
                else:
                    act_none = menu.addAction("(No spelling suggestions)")
                    act_none.setEnabled(False)

                if normalize_dictionary_candidate(s_word) is not None:
                    act_sc_add = menu.addAction(f'➕ Add "{s_word}" to Custom Dictionary')
                    act_sc_add.setToolTip(
                        f'Save "{s_word}" to the unified Custom Dictionary (shared with Auto-Completion)'
                    )
                    act_sc_add.triggered.connect(
                        lambda checked=False, w=s_word: self.add_custom_dictionary_requested.emit(w)
                    )

                act_sc_ignore = menu.addAction(f'🙈 Ignore "{s_word}" (Session)')
                act_sc_ignore.setToolTip("Ignore this word for the current app session across all editors")
                act_sc_ignore.triggered.connect(
                    lambda checked=False, w=s_word: self._ignore_spellcheck_word_for_session(w)
                )
                menu.addSeparator()

        # 1. Image Actions (if right-clicking an embedded screenshot/image)
        if img_info_full:
            self._selected_image_pos = img_info_full["pos"]
            self.viewport().update()
            img_url = img_info_full["name"]
            qimage = img_info_full["qimage"]

            menu_resize = menu.addMenu("📏 Quick Resize")
            menu_resize.setToolTip("Quickly scale image to preset percentage or fit pane")

            act_fit = menu_resize.addAction("Fit to Pane Width")
            act_fit.triggered.connect(lambda checked=False, i=img_info_full: self._quick_resize_image(i, "fit"))

            menu_resize.addSeparator()
            for label, factor in (("100% (Original Size)", 1.0), ("75%", 0.75), ("50%", 0.50), ("25%", 0.25)):
                act = menu_resize.addAction(label)
                act.triggered.connect(lambda checked=False, i=img_info_full, f=factor: self._quick_resize_image(i, f))

            act_dialog = menu.addAction("📐 Resize & Annotate Image...")
            act_dialog.setToolTip("Open dialog to resize, draw shapes, add text callouts, or annotate image")
            act_dialog.triggered.connect(lambda checked=False, i=img_info_full: self._open_resize_dialog(i))

            menu.addSeparator()

            act_copy_img = menu.addAction("📋 Copy Image")
            act_copy_img.setToolTip("Copies raw image data to clipboard")
            act_copy_img.triggered.connect(lambda: self._copy_image_to_clipboard(qimage))

            act_save_img = menu.addAction("💾 Save Image As...")
            act_save_img.setToolTip("Export image to PNG or JPEG file on disk")
            act_save_img.triggered.connect(lambda: self._save_image_to_file(img_url, qimage))

            if self.image_service is not None and (
                img_url.startswith(LOCAL_IMAGE_URL_PREFIX)
                or img_url.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            ):
                raw_img_name = img_url.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
                existing_ocr = self.image_service.get_image_ocr(
                    raw_img_name,
                    scratchpad_id=self.scratchpad_id,
                )
                has_ocr = bool(
                    existing_ocr
                    and (
                        str(existing_ocr.get("ocr_text", "") or "").strip()
                        or str(existing_ocr.get("ocr_summary", "") or "").strip()
                    )
                )
                ocr_label = (
                    "🔎 View / Re-Index Screenshot OCR"
                    if has_ocr
                    else "🔎 Index Screenshot Text (Ollama OCR)"
                )
                act_ocr = menu.addAction(ocr_label)
                act_ocr.setToolTip(
                    "Index visible text in this screenshot into FTS5 History Search using Local Ollama Vision"
                )
                act_ocr.triggered.connect(
                    lambda checked=False, i=img_info_full: self.open_screenshot_ocr_dialog(i)
                )

            menu.addSeparator()

        # 2. Context-sensitive anchor (task checkbox / link) and selection / box actions
        added_context_top = False
        if anchor:
            if anchor.startswith("task://"):
                act_toggle_task = menu.addAction("☑ Toggle Task Completion")
                act_toggle_task.triggered.connect(lambda checked=False, p=pos: self._toggle_checkbox_at(p))
                added_context_top = True
            else:
                target_url = anchor if not anchor.startswith("www.") else f"http://{anchor}"
                act_open_link = menu.addAction("🔗 Open Link in Browser")
                act_open_link.triggered.connect(lambda checked=False, u=target_url: QDesktopServices.openUrl(QUrl(u)))
                act_copy_link = menu.addAction("📋 Copy Link URL")
                act_copy_link.triggered.connect(lambda checked=False, u=target_url: QApplication.clipboard().setText(u))
                added_context_top = True

        if in_rounded_box:
            act_remove_box = menu.addAction("✕ Remove Rounded Box")
            act_remove_box.triggered.connect(self.remove_rounded_box_from_selection_or_block)
            added_context_top = True
        elif has_selection:
            act_wrap_box = menu.addAction("▭ Wrap Selection in Rounded Box")
            act_wrap_box.triggered.connect(self.wrap_selection_in_rounded_box)
            added_context_top = True

        if has_selection:
            dict_candidate = normalize_dictionary_candidate(cursor.selectedText())
            if dict_candidate is not None and fold_text(dict_candidate) != spell_word_folded:
                if fold_text(dict_candidate) in self._custom_dictionary_folded:
                    act_in_dict = menu.addAction("✓ In Custom Dictionary")
                    act_in_dict.setEnabled(False)
                else:
                    act_add_dict = menu.addAction("➕ Add to Custom Dictionary")
                    act_add_dict.setToolTip(
                        f'Save "{dict_candidate}" to Auto-Completion Custom Dictionary'
                    )
                    act_add_dict.triggered.connect(
                        lambda checked=False, t=dict_candidate: self.add_custom_dictionary_requested.emit(t)
                    )
                added_context_top = True

        if has_selection and parent_win is not None:
            if hasattr(parent_win, "_open_translation_dialog"):
                act_translate = menu.addAction("🌐 Translate Selection")
                act_translate.triggered.connect(parent_win._open_translation_dialog)
                added_context_top = True
            if hasattr(parent_win, "_scrub_pii_in_selection"):
                act_scrub = menu.addAction("🛡️ Scrub PII")
                act_scrub.triggered.connect(parent_win._scrub_pii_in_selection)
                added_context_top = True

        # TTS Ticket Reader context menu items (0 ms latency, EN/FR bilingual voice switcher on pill)
        tts_coord = self.get_tts_coordinator()
        if tts_coord is not None:
            has_selected_text = has_selection and bool(
                normalize_qt_text(cursor.selectedText()).replace("\ufffc", "").strip()
            )
            has_ticket_text = bool(self.toPlainText().replace("\ufffc", "").strip())
            is_paused = tts_coord.is_tab_paused(self.scratchpad_id)
            if has_selected_text:
                act_read_sel = menu.addAction("🔊 Read Selected Text")
                act_read_sel.triggered.connect(self._tts_read_selection_action)
                added_context_top = True
            if is_paused:
                act_resume_tts = menu.addAction("▶ Resume Reading Ticket")
                act_resume_tts.triggered.connect(self._tts_resume_ticket_action)
                added_context_top = True
            if has_ticket_text:
                act_read_all = menu.addAction("🔊 Read Whole Ticket")
                act_read_all.triggered.connect(self._tts_read_whole_ticket_action)
                added_context_top = True

        if added_context_top:
            menu.addSeparator()

        # 3. Standard text editing actions (Undo, Redo, Cut, Copy, Paste, Delete, Select All)
        standard_menu = self.createStandardContextMenu()
        menu.populate_from_standard_menu(standard_menu)

        if self._zoom_level != 0:
            menu.addSeparator()
            act_reset_zoom = menu.addAction(f"🔍 Reset Zoom to 100% (Currently {self.get_zoom_percentage()}%) (Ctrl+0)")
            act_reset_zoom.setToolTip("Reset editor text size back to 100%")
            act_reset_zoom.triggered.connect(self.reset_zoom)

        if has_selection and bool(normalize_qt_text(cursor.selectedText()).strip()):
            menu.addSeparator()
            ai_menu = menu.addMenu("✨ Local AI (Ollama)")
            for action_id in EDITOR_SELECTION_AI_ACTION_IDS:
                spec = get_action_spec(action_id)
                act = ai_menu.addAction(spec.label)
                act.setData(action_id)
                act.triggered.connect(
                    lambda checked=False, aid=action_id: self.trigger_local_ai_selection_action(aid)
                )
        menu.addSeparator()

        # 4. Curated submenus (only actually implemented actions)
        click_cur = self.cursorForPosition(pos)
        click_tbl = click_cur.currentTable()
        if self._is_data_table(click_tbl):
            ctx_tbl = click_tbl
            ctx_cell = click_tbl.cellAt(click_cur)
        elif self._is_data_table(cursor.currentTable()):
            ctx_tbl = cursor.currentTable()
            ctx_cell = ctx_tbl.cellAt(cursor)
        else:
            ctx_tbl = None
            ctx_cell = None

        if ctx_tbl is not None and ctx_cell is not None:
            r_idx = ctx_cell.row()
            c_idx = ctx_cell.column()
            table_menu = menu.addMenu("⊞ Table")
            act_row_above = table_menu.addAction("Insert Row Above")
            act_row_above.triggered.connect(
                lambda checked=False, t=ctx_tbl, r=r_idx: self._table_insert_row(t, r, below=False)
            )
            act_row_below = table_menu.addAction("Insert Row Below")
            act_row_below.triggered.connect(
                lambda checked=False, t=ctx_tbl, r=r_idx: self._table_insert_row(t, r, below=True)
            )
            act_col_left = table_menu.addAction("Insert Column Left")
            act_col_left.triggered.connect(
                lambda checked=False, t=ctx_tbl, c=c_idx: self._table_insert_column(t, c, right=False)
            )
            act_col_right = table_menu.addAction("Insert Column Right")
            act_col_right.triggered.connect(
                lambda checked=False, t=ctx_tbl, c=c_idx: self._table_insert_column(t, c, right=True)
            )
            table_menu.addSeparator()
            act_del_row = table_menu.addAction("Delete Row")
            act_del_row.triggered.connect(
                lambda checked=False, t=ctx_tbl, r=r_idx: self._table_delete_row(t, r)
            )
            act_del_col = table_menu.addAction("Delete Column")
            act_del_col.triggered.connect(
                lambda checked=False, t=ctx_tbl, c=c_idx: self._table_delete_column(t, c)
            )
            act_del_tbl = table_menu.addAction("Delete Table")
            act_del_tbl.triggered.connect(
                lambda checked=False, t=ctx_tbl: self._table_delete(t)
            )
            table_menu.addSeparator()
            act_copy_tbl = table_menu.addAction("Copy Table (Excel / Word)")
            act_copy_tbl.triggered.connect(
                lambda checked=False, t=ctx_tbl: self._copy_table_to_clipboard(t, as_markdown=False)
            )
            act_copy_md = table_menu.addAction("Copy Table as Markdown")
            act_copy_md.triggered.connect(
                lambda checked=False, t=ctx_tbl: self._copy_table_to_clipboard(t, as_markdown=True)
            )
            menu.addSeparator()

        npp_cfg = getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
        added_npp_menu = False
        if npp_cfg.line_operations_enabled:
            line_ops_menu = menu.addMenu("📝 Line Operations")
            act_dup = line_ops_menu.addAction("Duplicate Line(s) (Ctrl+D)")
            act_dup.triggered.connect(self.duplicate_current_line_or_selection)
            act_move_up = line_ops_menu.addAction("Move Line(s) Up (Ctrl+Shift+Up)")
            act_move_up.triggered.connect(self.move_current_lines_up)
            act_move_dn = line_ops_menu.addAction("Move Line(s) Down (Ctrl+Shift+Down)")
            act_move_dn.triggered.connect(self.move_current_lines_down)
            line_ops_menu.addSeparator()
            act_sort_az = line_ops_menu.addAction("Sort Lines A → Z")
            act_sort_az.triggered.connect(lambda: self.sort_lines_in_scope(descending=False))
            act_sort_za = line_ops_menu.addAction("Sort Lines Z → A")
            act_sort_za.triggered.connect(lambda: self.sort_lines_in_scope(descending=True))
            act_dedup = line_ops_menu.addAction("Remove Duplicate Lines")
            act_dedup.triggered.connect(self.remove_duplicate_lines_in_scope)
            act_rm_empty = line_ops_menu.addAction("Remove Empty Lines")
            act_rm_empty.triggered.connect(self.remove_empty_lines_in_scope)
            act_trim = line_ops_menu.addAction("Trim Trailing Whitespace")
            act_trim.triggered.connect(self.trim_trailing_whitespace_in_scope)
            if npp_cfg.column_editor_enabled:
                line_ops_menu.addSeparator()
                act_col_ed = line_ops_menu.addAction("Column Editor... (Alt+C)")
                act_col_ed.triggered.connect(self.open_column_editor_dialog)
            added_npp_menu = True
        elif npp_cfg.column_editor_enabled:
            act_col_ed = menu.addAction("🧱 Column Editor... (Alt+C)")
            act_col_ed.triggered.connect(self.open_column_editor_dialog)
            added_npp_menu = True

        if npp_cfg.line_bookmarks_enabled:
            has_bookmarks = bool(self.get_bookmarked_lines())
            bm_menu = menu.addMenu("🔖 Bookmarks")
            act_bm_toggle = bm_menu.addAction("Toggle Bookmark (Ctrl+F2)")
            act_bm_toggle.triggered.connect(lambda: self.toggle_bookmark())
            act_bm_next = bm_menu.addAction("Next Bookmark (F2)")
            act_bm_next.setEnabled(has_bookmarks)
            act_bm_next.triggered.connect(lambda: self.jump_to_next_bookmark(reverse=False))
            act_bm_prev = bm_menu.addAction("Previous Bookmark (Shift+F2)")
            act_bm_prev.setEnabled(has_bookmarks)
            act_bm_prev.triggered.connect(lambda: self.jump_to_next_bookmark(reverse=True))
            bm_menu.addSeparator()
            act_bm_copy = bm_menu.addAction("Copy Bookmarked Lines")
            act_bm_copy.setEnabled(has_bookmarks)
            act_bm_copy.triggered.connect(lambda: self.copy_bookmarked_lines(include_line_numbers=False))
            act_bm_cut = bm_menu.addAction("Cut Bookmarked Lines")
            act_bm_cut.setEnabled(has_bookmarks)
            act_bm_cut.triggered.connect(self.cut_bookmarked_lines)
            act_bm_extract = bm_menu.addAction("Extract Bookmarked Lines to New Tab")
            act_bm_extract.setEnabled(has_bookmarks)
            act_bm_extract.triggered.connect(self.extract_bookmarked_lines_to_new_tab)
            act_bm_rm = bm_menu.addAction("Remove Bookmarked Lines")
            act_bm_rm.setEnabled(has_bookmarks)
            act_bm_rm.triggered.connect(lambda: self.remove_bookmarked_lines(keep_bookmarked=False))
            act_bm_rm_un = bm_menu.addAction("Remove Unbookmarked Lines")
            act_bm_rm_un.setEnabled(has_bookmarks)
            act_bm_rm_un.triggered.connect(lambda: self.remove_bookmarked_lines(keep_bookmarked=True))
            bm_menu.addSeparator()
            act_bm_clear = bm_menu.addAction("Clear All Bookmarks")
            act_bm_clear.setEnabled(has_bookmarks)
            act_bm_clear.triggered.connect(self.clear_all_bookmarks)
            added_npp_menu = True

        if added_npp_menu:
            menu.addSeparator()

        insert_menu = menu.addMenu("➕ Insert")
        act_table_ins = insert_menu.addAction("⊞ Table (3×3) (Ctrl+Alt+Shift+T)")
        act_table_ins.triggered.connect(lambda: self.insert_table(3, 3, has_header=True))
        act_checklist = insert_menu.addAction("☑ Checklist Item (Ctrl+Alt+L)")
        act_checklist.triggered.connect(self.insert_checklist_item)
        act_timestamp = insert_menu.addAction("🕒 Timestamp (F5)")
        act_timestamp.triggered.connect(self._insert_timestamp)
        act_code = insert_menu.addAction("</> Code Block (Ctrl+Alt+C)")
        act_code.triggered.connect(self._insert_code_block)
        insert_menu.addSeparator()
        act_kaomoji_line = insert_menu.addAction("🎭 Random Kaomoji Line (Ctrl+Enter)")
        act_kaomoji_line.triggered.connect(lambda: self.insert_random_kaomoji_line(single=False))
        act_kaomoji_single = insert_menu.addAction("🎭 Single Kaomoji (Ctrl+Shift+Enter)")
        act_kaomoji_single.triggered.connect(lambda: self.insert_random_kaomoji_line(single=True))

        divider_menu = insert_menu.addMenu("➖ Horizontal Divider")
        for label, ch in (
            ("Thin Solid (---)", "-"),
            ("Thick Solid (___)", "_"),
            ("Double Line (===)", "="),
            ("Dotted Line (***)", "*"),
        ):
            act_div = divider_menu.addAction(label)
            act_div.triggered.connect(lambda checked=False, c=ch: self._insert_auto_divider(c))

        if parent_win is not None:
            ticket_menu = menu.addMenu("🧰 Ticket & Tools")
            ticket_items = (
                ("_open_summary_formatter_dialog", "✨ Format Ticket Summary...", None),
                ("_open_quick_tools", "⚡ Tech Quick-Tools (Ctrl+Alt+Q)", None),
                ("_open_command_palette", "🔍 Command Palette (Ctrl+K)", None),
                ("open_history_search_page", "🕰️ History Search", None),
                ("switch_workspace", "☁️ M365 Launcher (Alt+F8)", None),
                ("_open_similar_tickets", "🔎 Similar Tickets (Ctrl+Alt+S)", None),
            )
            added_ticket_count = 0
            for attr, label, _unused in ticket_items:
                if hasattr(parent_win, attr) and callable(getattr(parent_win, attr)):
                    act_t = ticket_menu.addAction(label)
                    act_t.triggered.connect(getattr(parent_win, attr))
                    added_ticket_count += 1
            if added_ticket_count == 0:
                menu.removeAction(ticket_menu.menuAction())

        export_menu = menu.addMenu("📤 View & Export")
        act_copy_note = export_menu.addAction("📋 Copy Entire Formatted Note (Ctrl+Shift+C)")
        act_copy_note.setToolTip("Copies all note text, formatting, colors, and embedded images to clipboard")
        act_copy_note.triggered.connect(self._copy_entire_formatted_note_action)
        if parent_win is not None:
            for attr, label in (
                ("_on_export_note", "📤 Copy Clean PSA Note (Ctrl+Alt+N)"),
                ("_on_export_active_ticket_file", "💾 Export Plain-Text Note (Ctrl+Alt+E)"),
                ("_on_send_active_ticket_to_default_email", "📧 Send Active Ticket to Default Email (Ctrl+Alt+M)"),
            ):
                if hasattr(parent_win, attr) and callable(getattr(parent_win, attr)):
                    act_e = export_menu.addAction(label)
                    act_e.triggered.connect(getattr(parent_win, attr))
            export_menu.addSeparator()
            for attr, label in (
                ("_toggle_split_view", "◫ Toggle Split View (Alt+Z)"),
                ("toggle_mini_hud_mode", "📌 Toggle Mini-HUD (Alt+T)"),
                ("_detach_active_tab", "↗ Detach Active Tab"),
                ("_print_active_note", "🖨️ Export / Print Note (Ctrl+P)"),
            ):
                if hasattr(parent_win, attr) and callable(getattr(parent_win, attr)):
                    act_v = export_menu.addAction(label)
                    act_v.triggered.connect(getattr(parent_win, attr))

        return menu

    def contextMenuEvent(self, event) -> None:
        """Surfaces the enhanced context menu at click location."""
        menu = self.create_custom_context_menu(event.pos())
        try:
            menu.exec(event.globalPos())
        finally:
            menu.deleteLater()

    def _copy_entire_formatted_note_action(self) -> None:
        """Copies the whole formatted note and surfaces a status bar message."""
        self.copy_formatted_note()
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar"):
                parent_win.status_bar.showMessage("✓ Copied formatted note (rich text & images) to clipboard!", 3500)

    def _insert_timestamp(self) -> None:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.textCursor().insertHtml(f"<strong>[{now_str}]</strong> ")

    def _insert_code_block(self) -> None:
        doc = self.document()
        if doc is None:
            return
        cursor = self.textCursor()
        had_selection = cursor.hasSelection()
        selected = cursor.selectedText()
        if selected:
            content = html_stdlib.escape(selected).replace("\u2029", "<br>")
        else:
            content = "# CLI / PowerShell Output"
        html = (
            f'<div style="background-color: {self.CLI_CODE_BG_HEX}; border: 1px solid #3c3c3c; '
            'border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;">'
            f"<code>{content}</code></div>"
        )
        normal_fmt = self._default_body_char_format()
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                if had_selection:
                    cursor.removeSelectedText()
                elif cursor.block().text().strip():
                    cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                start_blk_num = cursor.block().blockNumber()
                cursor.insertHtml(html)
                end_blk_num = cursor.block().blockNumber()
                blk = doc.findBlockByNumber(min(start_blk_num, end_blk_num))
                last_blk_num = max(start_blk_num, end_blk_num)
                while blk.isValid() and blk.blockNumber() <= last_blk_num:
                    blk_cur = QTextCursor(blk)
                    bf = blk_cur.blockFormat()
                    bf.setBackground(QColor(self.CLI_CODE_BG_HEX))
                    blk_cur.setBlockFormat(bf)
                    blk = blk.next()
                cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                cursor.setCharFormat(normal_fmt)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()

    # -- Rich Data Tables (⊞ Picker, Editing, Navigation, Smart Ctrl+A, Clipboard) --

    @classmethod
    def _is_data_table_html(cls, table_html: str) -> bool:
        """Returns True if HTML represents a T-Notes rich data table (including 1-column tables)."""
        if cls._is_divider_table(table_html) or cls._is_rounded_box_table(table_html):
            return False
        compact = re.sub(r"\s+", "", table_html.lower())
        return (
            "data-tnotes-table" in compact
            or f'bgcolor="{cls.DATA_TABLE_BG_HEX}"' in compact
            or f"background-color:{cls.DATA_TABLE_BG_HEX}" in compact
            or f"border-color:{cls.DATA_TABLE_BORDER_HEX}" in compact
        )

    @classmethod
    def _is_data_table(cls, table: Optional[QTextTable]) -> bool:
        """Distinguishes rich data tables from horizontal dividers and 1x1 rounded/CLI boxes."""
        if table is None:
            return False
        if cls._is_divider_table(table) or cls._find_rounded_box_on_table(table) is not None:
            return False
        tbl_fmt = table.format()
        if tbl_fmt.boolProperty(cls.DATA_TABLE_PROP):
            return True
        if table.rows() > 1 or table.columns() > 1:
            return True
        bg_hex = tbl_fmt.background().color().name().lower()
        border_hex = tbl_fmt.borderBrush().color().name().lower()
        return bg_hex == cls.DATA_TABLE_BG_HEX or border_hex == cls.DATA_TABLE_BORDER_HEX

    @classmethod
    def _is_header_row(cls, table: QTextTable, row_idx: int = 0) -> bool:
        """Returns True if row_idx carries T-Notes header styling (works before and after reload)."""
        if table.rows() <= row_idx or table.columns() <= 0:
            return False
        cell = table.cellAt(row_idx, 0)
        bg_hex = cell.format().background().color().name().lower()
        if bg_hex == cls.DATA_TABLE_HEADER_BG_HEX:
            return True
        blk = cell.firstCursorPosition().block()
        it = blk.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                cf = frag.charFormat()
                if cf.foreground().color().name().lower() == "#38f9ff":
                    return True
            it += 1
        return False

    @classmethod
    def _make_cell_format(cls, *, is_header: bool = False) -> QTextTableCellFormat:
        fmt = QTextTableCellFormat()
        border_hex = cls.DATA_TABLE_HEADER_BORDER_HEX if is_header else cls.DATA_TABLE_BORDER_HEX
        fmt.setTopBorder(1.0)
        fmt.setRightBorder(1.0)
        fmt.setBottomBorder(1.0)
        fmt.setLeftBorder(1.0)
        fmt.setTopBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        fmt.setRightBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        fmt.setBottomBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        fmt.setLeftBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        border_brush = QColor(border_hex)
        fmt.setTopBorderBrush(border_brush)
        fmt.setRightBorderBrush(border_brush)
        fmt.setBottomBorderBrush(border_brush)
        fmt.setLeftBorderBrush(border_brush)
        fmt.setTopPadding(6.0)
        fmt.setBottomPadding(6.0)
        fmt.setLeftPadding(10.0)
        fmt.setRightPadding(10.0)
        if is_header:
            fmt.setBackground(QColor(cls.DATA_TABLE_HEADER_BG_HEX))
        else:
            fmt.setBackground(QColor(cls.DATA_TABLE_BG_HEX))
        return fmt

    @classmethod
    def _table_body_char_format(cls, *, is_header: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setAnchor(False)
        fmt.setAnchorHref("")
        fmt.setFontUnderline(False)
        if is_header:
            fmt.setForeground(QColor("#38f9ff"))
            fmt.setFontWeight(QFont.Bold)
        else:
            fmt.setForeground(QColor("#f1f5f9"))
            fmt.setFontWeight(QFont.Normal)
        return fmt

    def _find_table_near_cursor(self, cursor: QTextCursor, *, search_start: int = 0) -> Optional[QTextTable]:
        if (tbl := cursor.currentTable()) is not None:
            return tbl
        doc = self.document()
        if doc is None:
            return None
        char_count = doc.characterCount()
        for delta in (-1, -2, -3, 1, 2):
            pos = cursor.position() + delta
            if 0 <= pos < char_count:
                probe = QTextCursor(doc)
                probe.setPosition(pos)
                if (tbl := probe.currentTable()) is not None:
                    return tbl
        # Fallback: scan blocks starting at search_start (handles Qt keeping cursor at start inside beginEditBlock)
        blk = doc.findBlock(max(0, min(search_start, max(0, char_count - 1))))
        while blk.isValid():
            probe = QTextCursor(blk)
            if (tbl := probe.currentTable()) is not None:
                return tbl
            blk = blk.next()
        return None

    def insert_table(
        self,
        rows: int = 3,
        cols: int = 3,
        *,
        has_header: bool = True,
        parsed: Optional[ParsedTable] = None,
        place_caret_in_first_cell: bool = True,
    ) -> Optional[QTextTable]:
        """Inserts a Cyber Neon dark-themed table atomically in one Ctrl+Z-undoable step."""
        table_model = parsed if parsed is not None else build_empty_table(rows, cols, has_header=has_header)
        table_html = render_tnotes_table_html(table_model)
        normal_fmt = self._default_body_char_format()
        doc = self.document()
        if doc is None:
            return None

        cursor = self.textCursor()
        insert_start = cursor.selectionStart()
        inserted_tbl: Optional[QTextTable] = None
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                cursor.beginEditBlock()
                if cursor.hasSelection():
                    cursor.removeSelectedText()
                cursor.insertHtml(table_html)
                # Qt defers QTextTable instantiation until endEditBlock(); close & join
                # so the entire insertion + property/trailing-paragraph fix stays 1 undo step.
                cursor.endEditBlock()

                cursor.joinPreviousEditBlock()
                inserted_tbl = self._find_table_near_cursor(cursor, search_start=insert_start)
                if inserted_tbl is not None:
                    tbl_fmt = inserted_tbl.format()
                    tbl_fmt.setProperty(self.DATA_TABLE_PROP, True)
                    inserted_tbl.setFormat(tbl_fmt)

                    # Ensure a clean editable paragraph exists immediately after the table
                    after_pos = inserted_tbl.lastPosition() + 1
                    needs_trailing_block = after_pos >= doc.characterCount()
                    if not needs_trailing_block:
                        after_probe = QTextCursor(doc)
                        after_probe.setPosition(after_pos)
                        if after_probe.currentTable() is not None:
                            needs_trailing_block = True
                    if needs_trailing_block:
                        cursor.setPosition(min(after_pos, max(0, doc.characterCount() - 1)))
                        cursor.insertBlock(QTextBlockFormat(), normal_fmt)
                    else:
                        cursor.setPosition(after_pos)
                        cursor.setCharFormat(normal_fmt)

                    if place_caret_in_first_cell:
                        cursor = inserted_tbl.cellAt(0, 0).firstCursorPosition()
                        cursor.setCharFormat(
                            self._table_body_char_format(is_header=table_model.has_header)
                        )
                    else:
                        # Reset cursor on the clean trailing paragraph so zero table styling bleeds
                        trailing_pos = inserted_tbl.lastPosition() + 1
                        cursor.setPosition(min(trailing_pos, max(0, doc.characterCount() - 1)))
                        cursor.setCharFormat(normal_fmt)
                cursor.endEditBlock()
            self.setTextCursor(cursor)
            self.setCurrentCharFormat(
                self._table_body_char_format(is_header=table_model.has_header)
                if (inserted_tbl is not None and place_caret_in_first_cell)
                else normal_fmt
            )
        finally:
            self._is_formatting = False

        self.ensureCursorVisible()
        self._on_text_changed()
        return inserted_tbl

    def _move_table_cell(self, tbl: QTextTable, cur: QTextCursor, *, forward: bool) -> None:
        cell = tbl.cellAt(cur)
        r, c = cell.row(), cell.column()
        rows, cols = tbl.rows(), tbl.columns()
        if forward:
            if c + 1 < cols:
                target_r, target_c = r, c + 1
            elif r + 1 < rows:
                target_r, target_c = r + 1, 0
            else:
                self._append_table_row_and_focus(tbl)
                return
        else:
            if c - 1 >= 0:
                target_r, target_c = r, c - 1
            elif r - 1 >= 0:
                target_r, target_c = r - 1, cols - 1
            else:
                target_r, target_c = 0, 0

        dest = tbl.cellAt(target_r, target_c).firstCursorPosition()
        is_hdr = target_r == 0 and self._is_header_row(tbl)
        self.setTextCursor(dest)
        self.setCurrentCharFormat(self._table_body_char_format(is_header=is_hdr))
        self.ensureCursorVisible()

    def _append_table_row_and_focus(self, tbl: QTextTable) -> None:
        """Appends one styled body row to tbl inside a single undo step and focuses its first cell."""
        new_row_idx = tbl.rows()
        body_cell_fmt = self._make_cell_format(is_header=False)
        body_char_fmt = self._table_body_char_format(is_header=False)
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(self.document())
                edit_cur.beginEditBlock()
                tbl.appendRows(1)
                for col in range(tbl.columns()):
                    cell = tbl.cellAt(new_row_idx, col)
                    cell.setFormat(body_cell_fmt)
                    cc = cell.firstCursorPosition()
                    cc.setCharFormat(body_char_fmt)
                edit_cur.endEditBlock()
            dest = tbl.cellAt(new_row_idx, 0).firstCursorPosition()
            self.setTextCursor(dest)
            self.setCurrentCharFormat(body_char_fmt)
        finally:
            self._is_formatting = False
        self.ensureCursorVisible()
        self._on_text_changed()

    def _table_insert_row(self, tbl: QTextTable, row_idx: int, *, below: bool) -> None:
        if not self._is_data_table(tbl):
            return
        insert_at = row_idx + 1 if below else max(0, row_idx)
        body_cell_fmt = self._make_cell_format(is_header=False)
        body_char_fmt = self._table_body_char_format(is_header=False)
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(self.document())
                edit_cur.beginEditBlock()
                tbl.insertRows(insert_at, 1)
                for col in range(tbl.columns()):
                    cell = tbl.cellAt(insert_at, col)
                    cell.setFormat(body_cell_fmt)
                    cc = cell.firstCursorPosition()
                    cc.setCharFormat(body_char_fmt)
                edit_cur.endEditBlock()
            self.setTextCursor(tbl.cellAt(insert_at, 0).firstCursorPosition())
            self.setCurrentCharFormat(body_char_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()

    def _table_insert_column(self, tbl: QTextTable, col_idx: int, *, right: bool) -> None:
        if not self._is_data_table(tbl):
            return
        insert_at = col_idx + 1 if right else max(0, col_idx)
        has_hdr = self._is_header_row(tbl)
        hdr_cell_fmt = self._make_cell_format(is_header=True)
        body_cell_fmt = self._make_cell_format(is_header=False)
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(self.document())
                edit_cur.beginEditBlock()
                tbl.insertColumns(insert_at, 1)
                for r in range(tbl.rows()):
                    is_hdr = has_hdr and r == 0
                    cell = tbl.cellAt(r, insert_at)
                    cell.setFormat(hdr_cell_fmt if is_hdr else body_cell_fmt)
                    cc = cell.firstCursorPosition()
                    cc.setCharFormat(self._table_body_char_format(is_header=is_hdr))
                edit_cur.endEditBlock()
            self.setTextCursor(tbl.cellAt(0, insert_at).firstCursorPosition())
            self.setCurrentCharFormat(self._table_body_char_format(is_header=has_hdr))
        finally:
            self._is_formatting = False
        self._on_text_changed()

    def _table_delete_row(self, tbl: QTextTable, row_idx: int) -> None:
        if not self._is_data_table(tbl):
            return
        if tbl.rows() <= 1:
            self._table_delete(tbl)
            return
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(self.document())
                edit_cur.beginEditBlock()
                tbl.removeRows(row_idx, 1)
                edit_cur.endEditBlock()
            safe_r = min(row_idx, tbl.rows() - 1)
            self.setTextCursor(tbl.cellAt(safe_r, 0).firstCursorPosition())
        finally:
            self._is_formatting = False
        self._on_text_changed()

    def _table_delete_column(self, tbl: QTextTable, col_idx: int) -> None:
        if not self._is_data_table(tbl):
            return
        if tbl.columns() <= 1:
            self._table_delete(tbl)
            return
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(self.document())
                edit_cur.beginEditBlock()
                tbl.removeColumns(col_idx, 1)
                edit_cur.endEditBlock()
            safe_c = min(col_idx, tbl.columns() - 1)
            self.setTextCursor(tbl.cellAt(0, safe_c).firstCursorPosition())
        finally:
            self._is_formatting = False
        self._on_text_changed()

    def _table_delete(self, tbl: QTextTable) -> None:
        doc = self.document()
        if doc is None or tbl is None:
            return
        max_pos = max(0, doc.characterCount() - 1)
        start_pos = max(0, tbl.firstPosition() - 1)
        end_pos = min(max_pos, tbl.lastPosition() + 1)
        normal_fmt = self._default_body_char_format()
        self._is_formatting = True
        try:
            with QSignalBlocker(self):
                edit_cur = QTextCursor(doc)
                edit_cur.beginEditBlock()
                edit_cur.setPosition(start_pos)
                edit_cur.setPosition(end_pos, QTextCursor.KeepAnchor)
                edit_cur.removeSelectedText()
                self._clear_divider_block_format(edit_cur)
                edit_cur.setCharFormat(normal_fmt)
                edit_cur.endEditBlock()
            self.setTextCursor(edit_cur)
            self.setCurrentCharFormat(normal_fmt)
        finally:
            self._is_formatting = False
        self._on_text_changed()

    def _extract_table_cells(
        self,
        tbl: QTextTable,
        *,
        row_start: int = 0,
        row_count: Optional[int] = None,
        col_start: int = 0,
        col_count: Optional[int] = None,
    ) -> tuple[list[list[str]], list[list[str]], bool]:
        doc = self.document()
        r_end = tbl.rows() if row_count is None else min(tbl.rows(), row_start + row_count)
        c_end = tbl.columns() if col_count is None else min(tbl.columns(), col_start + col_count)
        plain_rows: list[list[str]] = []
        html_rows: list[list[str]] = []
        for r in range(row_start, r_end):
            p_row: list[str] = []
            h_row: list[str] = []
            for c in range(col_start, c_end):
                cell = tbl.cellAt(r, c)
                sel = QTextCursor(doc)
                sel.setPosition(cell.firstPosition())
                sel.setPosition(cell.lastPosition(), QTextCursor.KeepAnchor)
                plain_txt = sel.selectedText().replace("\u2029", "\n").replace("\xa0", " ").strip()
                raw_frag = self._extract_html_body_fragment(sel.selection().toHtml()) if plain_txt else ""
                p_row.append(plain_txt)
                h_row.append(raw_frag)
            plain_rows.append(p_row)
            html_rows.append(h_row)
        has_header = row_start == 0 and self._is_header_row(tbl)
        return plain_rows, html_rows, has_header

    def _extract_selected_data_table(
        self,
        cur: QTextCursor,
    ) -> Optional[tuple[list[list[str]], list[list[str]], bool]]:
        if not cur.hasSelection():
            return None
        first_r, num_r, first_c, num_c = cur.selectedTableCells()
        if first_r >= 0 and num_r >= 1 and num_c >= 1:
            tbl = cur.currentTable()
            if self._is_data_table(tbl):
                return self._extract_table_cells(
                    tbl,
                    row_start=first_r,
                    row_count=num_r,
                    col_start=first_c,
                    col_count=num_c,
                )

        # Handle selection spanning [tbl.firstPosition()-1 .. tbl.lastPosition()+1]
        doc = self.document()
        if doc is None:
            return None
        sel_start = cur.selectionStart()
        sel_end = cur.selectionEnd()
        probe = QTextCursor(doc)
        start_blk = doc.findBlock(sel_start)
        end_blk = doc.findBlock(sel_end)
        found_tbl: Optional[QTextTable] = None
        blk = start_blk
        end_num = end_blk.blockNumber() if end_blk.isValid() else doc.blockCount() - 1
        while blk.isValid() and blk.blockNumber() <= end_num:
            probe.setPosition(blk.position())
            t = probe.currentTable()
            if t is not None and self._is_data_table(t):
                if found_tbl is None:
                    found_tbl = t
                elif t.firstPosition() != found_tbl.firstPosition():
                    return None  # Multiple distinct tables selected
            elif blk.text().replace("\xa0", "").strip() != "":
                return None  # Mixed prose + table selected
            blk = blk.next()

        if found_tbl is None:
            return None
        if sel_start <= found_tbl.firstPosition() and sel_end >= found_tbl.lastPosition():
            return self._extract_table_cells(found_tbl)
        return None

    def _copy_table_to_clipboard(self, tbl: QTextTable, *, as_markdown: bool = False) -> None:
        if tbl is None:
            return
        rows, html_rows, has_header = self._extract_table_cells(tbl)
        mime = QMimeData()
        if as_markdown:
            mime.setText(render_markdown_table(rows))
        else:
            mime.setHtml(render_external_html_table(rows, has_header=has_header, html_rows=html_rows))
            mime.setText(render_tsv_table(rows))
        QApplication.clipboard().setMimeData(mime)
        if parent_win := self.window():
            if hasattr(parent_win, "status_bar") and parent_win.status_bar is not None:
                label = "Markdown" if as_markdown else "Excel / Word (HTML + TSV)"
                parent_win.status_bar.showMessage(f"✓ Copied table as {label}", 2500)

    def _find_cli_code_block_range(self, block: QTextBlock) -> Optional[tuple[int, int]]:
        """Returns (start, end) range of a contiguous CLI code block (#252526 background)."""
        def _is_cli_block(blk: QTextBlock) -> bool:
            if not blk.isValid() or QTextCursor(blk).currentTable() is not None:
                return False
            bf = blk.blockFormat()
            if (
                bf.hasProperty(QTextFormat.Property.BackgroundBrush)
                and bf.background().color().name().lower() == self.CLI_CODE_BG_HEX
            ):
                return True
            it = blk.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    cf = frag.charFormat()
                    if (
                        cf.hasProperty(QTextFormat.Property.BackgroundBrush)
                        and cf.background().color().name().lower() == self.CLI_CODE_BG_HEX
                    ):
                        return True
                it += 1
            return False

        if not _is_cli_block(block):
            return None
        first_blk = block
        while _is_cli_block(first_blk.previous()):
            first_blk = first_blk.previous()
        last_blk = block
        while _is_cli_block(last_blk.next()):
            last_blk = last_blk.next()
        start = first_blk.position()
        end = last_blk.position() + len(last_blk.text())
        return start, end

    def _resolve_box_span_at_cursor(self, cursor: QTextCursor) -> Optional[tuple[int, int]]:
        """Resolves the (start, end) span of the box enclosing a single cursor position."""
        doc = self.document()
        if doc is None:
            return None
        tbl = cursor.currentTable()
        if tbl is not None:
            if self._is_divider_table(tbl):
                return None
            cell = tbl.cellAt(cursor)
            if cell.isValid():
                return cell.firstCursorPosition().position(), cell.lastCursorPosition().position()
            return None
        frame = cursor.currentFrame()
        if frame is not None and frame != doc.rootFrame():
            return frame.firstPosition(), frame.lastPosition()
        return self._find_cli_code_block_range(cursor.block())

    def _get_enclosing_box_span(self, cursor: QTextCursor) -> Optional[tuple[int, int]]:
        """Returns the enclosing box (start, end) span if cursor/selection stays strictly inside one box."""
        doc = self.document()
        if doc is None:
            return None
        if not cursor.hasSelection():
            return self._resolve_box_span_at_cursor(cursor)
        start_probe = QTextCursor(doc)
        start_probe.setPosition(cursor.selectionStart())
        end_probe = QTextCursor(doc)
        end_probe.setPosition(cursor.selectionEnd())
        start_span = self._resolve_box_span_at_cursor(start_probe)
        if start_span is None:
            return None
        end_span = self._resolve_box_span_at_cursor(end_probe)
        return start_span if end_span == start_span else None

    def smart_select_all(self) -> None:
        """2-stage Ctrl+A inside boxes/frames/CLI code blocks; 3-stage inside multi-cell data tables."""
        doc = self.document()
        if doc is None:
            return
        cur = self.textCursor()
        max_pos = max(0, doc.characterCount() - 1)
        if cur.hasSelection() and cur.selectionStart() == 0 and cur.selectionEnd() >= max_pos:
            self._last_ctrl_a_empty_cell = None
            return

        tbl = cur.currentTable()
        if tbl is not None and self._is_data_table(tbl) and (tbl.rows() > 1 or tbl.columns() > 1):
            if cur.hasSelection() and (
                cur.selectionStart() < tbl.firstPosition() or cur.selectionEnd() > tbl.lastPosition()
            ):
                self._last_ctrl_a_empty_cell = None
                self.selectAll()
                return

            first_r, num_r, first_c, num_c = cur.selectedTableCells()
            entire_table_selected = (
                (first_r == 0 and num_r == tbl.rows() and first_c == 0 and num_c == tbl.columns())
                or (cur.selectionStart() <= tbl.firstPosition() and cur.selectionEnd() >= tbl.lastPosition())
            )
            if entire_table_selected:
                # Stage 3 -> entire ticket
                self._last_ctrl_a_empty_cell = None
                self.selectAll()
                return

            cell = tbl.cellAt(cur)
            cell_start = cell.firstPosition()
            cell_end = cell.lastPosition()
            cell_key = (tbl.firstPosition(), cell.row(), cell.column())
            cell_already_selected = (
                cur.hasSelection()
                and cur.selectionStart() == cell_start
                and cur.selectionEnd() == cell_end
            ) or (cell_start == cell_end and self._last_ctrl_a_empty_cell == cell_key)
            if cell_already_selected:
                # Stage 2 -> entire table
                self._last_ctrl_a_empty_cell = None
                sel = QTextCursor(doc)
                sel.setPosition(tbl.firstPosition())
                sel.setPosition(tbl.lastPosition(), QTextCursor.KeepAnchor)
                self.setTextCursor(sel)
                return

            # Stage 1 -> active cell
            sel = QTextCursor(doc)
            sel.setPosition(cell_start)
            sel.setPosition(cell_end, QTextCursor.KeepAnchor)
            self.setTextCursor(sel)
            self._last_ctrl_a_empty_cell = cell_key if cell_start == cell_end else None
            return

        self._last_ctrl_a_empty_cell = None
        box_span = self._get_enclosing_box_span(cur)
        action = compute_next_select_all_action(cur.selectionStart(), cur.selectionEnd(), box_span)
        if action == "select_box" and box_span is not None:
            sel = QTextCursor(doc)
            sel.setPosition(box_span[0])
            sel.setPosition(box_span[1], QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(sel)
            return

        self.selectAll()
