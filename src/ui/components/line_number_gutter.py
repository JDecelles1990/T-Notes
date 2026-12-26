"""QTextEdit-compatible left-side line number gutter with animated Cyber Neon gradient."""

from __future__ import annotations

from dataclasses import replace as _dc_replace
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPen,
    QPolygonF,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from src.core.iridescent_fx import (
    VisualEffectsConfig,
    build_iridescent_gradient_stops,
    get_fx_multipliers,
    sample_iridescent_rgb,
    sanitize_visual_effects_config,
)
from src.ui.components.neon_scrollbar import _is_offscreen_qt, get_global_visual_effects_config


class LineNumberGutter(QWidget):
    """Paints line numbers beside a QTextEdit using documentLayout().blockBoundingRect().

    Supports an optional animated iridescent gradient synchronized with VisualEffectsConfig
    and stops its timer cleanly whenever hidden, minimized, disabled, or offscreen.
    """

    ANIM_INTERVAL_MS: int = 55
    BASE_PHASE_STEP: float = 0.0085

    def __init__(self, editor: QTextEdit) -> None:
        super().__init__(editor)
        self._editor = editor
        self._enabled: bool = True
        self._fx_config: VisualEffectsConfig = sanitize_visual_effects_config(
            get_global_visual_effects_config()
        )
        self._fx_multipliers: dict[str, float] = get_fx_multipliers(self._fx_config)
        self._theme_mode: str = self._fx_config.theme_mode
        self._gradient_phase: float = 0.0
        self._gradient_enabled: bool = self._compute_gradient_enabled(self._fx_config)
        self._applied_margin_width: int = -1
        self._bound_document: Optional[QTextDocument] = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(self.ANIM_INTERVAL_MS)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self.setObjectName("lineNumberGutter")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        vbar = editor.verticalScrollBar()
        if vbar is not None:
            vbar.valueChanged.connect(self._schedule_repaint)
        editor.cursorPositionChanged.connect(self._schedule_repaint)
        if hasattr(editor, "bookmarks_changed"):
            editor.bookmarks_changed.connect(self._on_bookmarks_changed)

        self.rebind_document()
        self.update_width(force=True)
        self._sync_anim_timer()

    @staticmethod
    def _compute_gradient_enabled(config: VisualEffectsConfig) -> bool:
        return bool(
            config.aurora_glow_enabled
            or config.iridescent_caret_enabled
            or config.iridescent_scrollbars_enabled
        )

    @property
    def gradient_phase(self) -> float:
        return self._gradient_phase

    def is_gradient_animated(self) -> bool:
        return bool(self._gradient_enabled)

    def advance_gradient_phase(self, delta: Optional[float] = None) -> float:
        step = (
            float(delta)
            if delta is not None
            else self.BASE_PHASE_STEP * self._fx_multipliers.get("phase_speed_scale", 1.0)
        )
        self._gradient_phase = (self._gradient_phase + step) % 1.0
        if self._should_show_strip() and self.isVisible():
            self.update()
        return self._gradient_phase

    def stop_animation(self) -> None:
        self._anim_timer.stop()

    def resume_animation(self) -> None:
        self._sync_anim_timer()

    def _window_is_active_visible(self) -> bool:
        win = self.window()
        if win is None:
            return True
        return win.isVisible() and not win.isMinimized()

    def _sync_anim_timer(self) -> None:
        want = (
            self._gradient_enabled
            and self._enabled
            and self.isVisible()
            and self._editor.isVisible()
            and self._window_is_active_visible()
            and not _is_offscreen_qt()
        )
        if want:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            if self._anim_timer.isActive():
                self._anim_timer.stop()

    def _on_anim_tick(self) -> None:
        if not (
            self._gradient_enabled
            and self._enabled
            and self.isVisible()
            and self._editor.isVisible()
            and self._window_is_active_visible()
            and not _is_offscreen_qt()
        ):
            self._anim_timer.stop()
            return
        self.advance_gradient_phase()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_anim_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().closeEvent(event)

    def _bookmarks_enabled(self) -> bool:
        if hasattr(self._editor, "is_line_bookmarks_enabled"):
            return bool(self._editor.is_line_bookmarks_enabled())
        return True

    def _has_bookmarks(self) -> bool:
        if not self._bookmarks_enabled():
            return False
        if hasattr(self._editor, "get_bookmarked_lines"):
            return bool(self._editor.get_bookmarked_lines())
        return False

    def _should_show_strip(self) -> bool:
        return self._enabled or self._has_bookmarks()

    def _on_bookmarks_changed(self) -> None:
        self.setVisible(self._should_show_strip())
        self.update_width(force=True)
        if self._should_show_strip():
            self.update()

    def _schedule_repaint(self, *_args) -> None:
        if self._should_show_strip() and self.isVisible():
            self.update()

    def _on_block_count_changed(self, _count: int) -> None:
        self.update_width()
        if self._should_show_strip() and self.isVisible():
            self.update()

    def rebind_document(self) -> None:
        """Connects blockCountChanged and contentsChanged to the editor's current QTextDocument."""
        old_doc = self._bound_document
        if old_doc is not None:
            try:
                old_doc.blockCountChanged.disconnect(self._on_block_count_changed)
            except (RuntimeError, TypeError):
                pass
            try:
                old_doc.contentsChanged.disconnect(self._schedule_repaint)
            except (RuntimeError, TypeError):
                pass

        new_doc = self._editor.document()
        self._bound_document = new_doc
        if new_doc is not None:
            new_doc.blockCountChanged.connect(self._on_block_count_changed)
            new_doc.contentsChanged.connect(self._schedule_repaint)
        self.update_width()

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        sanitized = sanitize_visual_effects_config(config)
        self._fx_config = sanitized
        self._fx_multipliers = get_fx_multipliers(sanitized)
        self._theme_mode = sanitized.theme_mode
        self._gradient_enabled = self._compute_gradient_enabled(sanitized)
        self._sync_anim_timer()
        if self._should_show_strip() and self.isVisible():
            self.update()

    def apply_theme(self, theme_mode: str) -> None:
        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        self._fx_config = _dc_replace(self._fx_config, theme_mode=mode)
        if self._should_show_strip() and self.isVisible():
            self.update()

    def is_gutter_enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.setVisible(self._should_show_strip())
        self.update_width(force=True)
        self._sync_anim_timer()
        if self._should_show_strip():
            self.update()

    def _gutter_font(self) -> QFont:
        ed_font = self._editor.font()
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        size_pt = ed_font.pointSizeF()
        if size_pt > 0:
            font.setPointSizeF(max(7.5, size_pt - 1.0))
        else:
            px = ed_font.pixelSize()
            font.setPixelSize(max(10, px - 1) if px > 0 else 11)
        return font

    def compute_width(self) -> int:
        if not self._enabled:
            return 12 if self._has_bookmarks() else 0
        doc = self._editor.document()
        block_count = max(1, doc.blockCount() if doc is not None else 1)
        digits = max(2, len(str(block_count)))
        fm = QFontMetrics(self._gutter_font())
        return max(34, fm.horizontalAdvance("9" * digits) + 18)

    def update_geometry(self) -> None:
        if not self._should_show_strip():
            return
        cr = self._editor.contentsRect()
        w = self._applied_margin_width if self._applied_margin_width > 0 else self.compute_width()
        target = QRect(cr.left(), cr.top(), w, cr.height())
        if self.geometry() != target:
            self.setGeometry(target)

    def update_width(self, force: bool = False) -> None:
        margins = self._editor.viewportMargins()
        target_left = self.compute_width() if self._should_show_strip() else 0
        if not force and target_left == self._applied_margin_width and margins.left() == target_left:
            if target_left > 0:
                self.update_geometry()
            self._sync_anim_timer()
            return
        self._applied_margin_width = target_left
        self._editor.setViewportMargins(target_left, margins.top(), margins.right(), margins.bottom())
        self.setVisible(target_left > 0)
        if target_left > 0:
            self.update_geometry()
            self.raise_()
        self._sync_anim_timer()
        if hasattr(self._editor, "sync_document_width"):
            self._editor.sync_document_width()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._should_show_strip():
            return
        doc = self._editor.document()
        if doc is None:
            return
        layout = doc.documentLayout()
        if layout is None:
            return

        is_light = self._theme_mode == "light"
        bg_color = QColor(228, 234, 244, 225) if is_light else QColor(15, 21, 36, 184)
        sep_color = QColor(2, 132, 199, 55) if is_light else QColor(56, 249, 255, 42)
        num_color = QColor("#64748B")
        active_num_color = QColor("#0284C7") if is_light else QColor("#38F9FF")
        active_pill_color = QColor(2, 132, 199, 26) if is_light else QColor(56, 249, 255, 26)

        painter = QPainter(self)
        w = self.width()
        h = self.height()
        painter.fillRect(event.rect(), bg_color)

        use_grad = bool(self._gradient_enabled)
        grad_span_h = float(max(240, h))
        inactive_pen: QPen
        active_pen: QPen
        if use_grad:
            stops = build_iridescent_gradient_stops(
                self._gradient_phase, stop_count=7, theme=self._theme_mode
            )
            alpha_scale = self._fx_multipliers.get("alpha_scale", 1.0)
            inactive_alpha = (
                min(255, max(195, int(round(235 * alpha_scale))))
                if is_light
                else min(255, max(165, int(round(225 * alpha_scale))))
            )
            inactive_grad = QLinearGradient(0.0, 0.0, float(max(24, w)), grad_span_h)
            active_grad = QLinearGradient(0.0, 0.0, float(max(24, w)), grad_span_h)
            sep_grad = QLinearGradient(0.0, 0.0, 0.0, float(max(1, h)))
            sep_alpha = 78 if is_light else 72
            for pos, (r, g, b) in stops:
                inactive_grad.setColorAt(pos, QColor(r, g, b, inactive_alpha))
                if is_light:
                    active_grad.setColorAt(pos, QColor(r, g, b, 255))
                else:
                    br = min(255, int(round(r + (255 - r) * 0.26)))
                    bg = min(255, int(round(g + (255 - g) * 0.26)))
                    bb = min(255, int(round(b + (255 - b) * 0.26)))
                    active_grad.setColorAt(pos, QColor(br, bg, bb, 255))
                sep_grad.setColorAt(pos, QColor(r, g, b, sep_alpha))
            inactive_pen = QPen(QBrush(inactive_grad), 1.0)
            active_pen = QPen(QBrush(active_grad), 1.0)
            painter.setPen(QPen(QBrush(sep_grad), 1.0))
        else:
            inactive_pen = QPen(num_color)
            active_pen = QPen(active_num_color)
            painter.setPen(sep_color)

        painter.drawLine(w - 1, 0, w - 1, h)

        base_font = self._gutter_font()
        bold_font = QFont(base_font)
        bold_font.setBold(True)
        painter.setFont(base_font)
        fallback_line_h = float(max(12, QFontMetrics(base_font).height()))

        scroll_y = float(self._editor.verticalScrollBar().value())
        vp_h = float(self._editor.viewport().height())
        active_block_num = self._editor.textCursor().blockNumber()

        # Start efficiently near viewport top; step back 2 blocks for tall wrapped/image blocks
        block = self._editor.cursorForPosition(QPoint(0, 0)).block()
        for _ in range(2):
            prev_blk = block.previous()
            if prev_blk.isValid():
                block = prev_blk
            else:
                break

        last_drawn_y = -1e9
        while block.isValid():
            b_rect = layout.blockBoundingRect(block)
            top = b_rect.top() - scroll_y
            bottom = b_rect.bottom() - scroll_y

            cur = QTextCursor(block)
            in_table = cur.currentTable() is not None
            if in_table:
                cr = self._editor.cursorRect(cur)
                top = float(cr.top())
                line_h = float(max(12, cr.height())) if cr.height() > 0 else fallback_line_h
                bottom = top + line_h
                if abs(top - last_drawn_y) < line_h * 0.6:
                    block = block.next()
                    continue
            else:
                b_layout = block.layout()
                if b_layout is not None and b_layout.lineCount() > 0:
                    first_line_h = float(b_layout.lineAt(0).height())
                    line_h = first_line_h if first_line_h > 0 else fallback_line_h
                else:
                    line_h = fallback_line_h

            if top > vp_h + line_h:
                break

            if bottom >= -line_h:
                block_num = block.blockNumber()
                is_active = block_num == active_block_num
                if self._enabled:
                    top_i = int(round(top))
                    line_h_i = int(round(line_h))
                    draw_rect = QRect(0, top_i, max(0, w - 6), line_h_i)
                    line_label = str(block_num + 1)
                    text_flags = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    if is_active:
                        if use_grad:
                            row_t = (self._gradient_phase + (max(0.0, top) / grad_span_h)) % 1.0
                            ar, ag, ab = sample_iridescent_rgb(row_t, theme=self._theme_mode)
                            pill_color = QColor(ar, ag, ab, 34 if is_light else 38)
                            painter.fillRect(QRect(0, top_i, w - 1, line_h_i), pill_color)
                            painter.fillRect(
                                QRect(0, top_i + 1, 2, max(2, line_h_i - 2)),
                                QColor(ar, ag, ab, 230),
                            )
                        else:
                            painter.fillRect(QRect(0, top_i, w - 1, line_h_i), active_pill_color)
                        painter.setFont(bold_font)
                        if use_grad and not is_light:
                            painter.setPen(QColor(4, 8, 22, 140))
                            painter.drawText(draw_rect.translated(0, 1), text_flags, line_label)
                        painter.setPen(active_pen)
                    else:
                        painter.setFont(base_font)
                        if use_grad and not is_light:
                            painter.setPen(QColor(4, 8, 22, 115))
                            painter.drawText(draw_rect.translated(0, 1), text_flags, line_label)
                        painter.setPen(inactive_pen)

                    painter.drawText(draw_rect, text_flags, line_label)

                if (
                    self._bookmarks_enabled()
                    and hasattr(self._editor, "is_block_bookmarked")
                    and self._editor.is_block_bookmarked(block)
                ):
                    cy = top + line_h * 0.5
                    cx = 6.0
                    painter.save()
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(56, 249, 255, 95))
                    painter.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
                    diamond = QPolygonF(
                        [
                            QPointF(cx, cy - 3.6),
                            QPointF(cx + 3.6, cy),
                            QPointF(cx, cy + 3.6),
                            QPointF(cx - 3.6, cy),
                        ]
                    )
                    painter.setBrush(QColor("#F472B6"))
                    painter.drawPolygon(diamond)
                    painter.restore()
                last_drawn_y = top

            block = block.next()

        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        click_y = int(round(event.position().y()))
        target_block = self._editor.cursorForPosition(QPoint(0, click_y)).block()
        if not target_block.isValid():
            event.accept()
            return

        # Ctrl+Click toggles bookmark without losing normal plain-click line selection
        if (
            self._bookmarks_enabled()
            and bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            and hasattr(self._editor, "toggle_bookmark")
        ):
            self._editor.toggle_bookmark(target_block.blockNumber())
            self._editor.setFocus()
            event.accept()
            return

        cur = self._editor.textCursor()
        doc = self._editor.document()
        if bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier) and doc is not None:
            anchor_block = doc.findBlock(cur.anchor())
            if anchor_block.isValid():
                if target_block.blockNumber() >= anchor_block.blockNumber():
                    start_pos = anchor_block.position()
                    end_pos = target_block.position() + len(target_block.text())
                else:
                    start_pos = anchor_block.position() + len(anchor_block.text())
                    end_pos = target_block.position()
                cur.setPosition(start_pos)
                cur.setPosition(end_pos, QTextCursor.MoveMode.KeepAnchor)
                self._editor.setTextCursor(cur)
                self._editor.setFocus()
                event.accept()
                return

        cur.setPosition(target_block.position())
        cur.setPosition(
            target_block.position() + len(target_block.text()),
            QTextCursor.MoveMode.KeepAnchor,
        )
        self._editor.setTextCursor(cur)
        self._editor.setFocus()
        event.accept()
