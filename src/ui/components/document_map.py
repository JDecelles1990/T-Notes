"""Lightweight, event-driven, layout-accurate right-edge Document Map minimap for QTextEdit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap, QTextDocument
from PySide6.QtWidgets import QTextEdit, QWidget


@dataclass(frozen=True)
class DocumentMapMetrics:
    """Shared vertical coordinate mapping between document space and minimap pixels."""

    total_height: float
    scale: float
    slider_y: float
    slider_height: float


def compute_document_map_metrics(
    map_height: float,
    viewport_height: float,
    doc_height: float,
    vbar_min: int,
    vbar_max: int,
    vbar_page_step: int,
    vbar_value: int,
) -> DocumentMapMetrics:
    """Computes unified layout-space scaling and slider geometry for DocumentMapWidget."""
    mh = max(1.0, float(map_height))
    vh = max(0.0, float(viewport_height))
    dh = max(0.0, float(doc_height))
    page = max(1.0, float(vbar_page_step))
    scroll_range = max(0.0, float(vbar_max - vbar_min))

    total_height = max(1.0, dh, vh, scroll_range + page)
    scale = mh / total_height

    slider_height = max(16.0, min(mh, (page / total_height) * mh))
    if vbar_max <= vbar_min:
        slider_y = 0.0
    else:
        frac = max(0.0, min(1.0, float(vbar_value - vbar_min) / scroll_range))
        slider_y = frac * max(0.0, mh - slider_height)

    return DocumentMapMetrics(
        total_height=total_height,
        scale=scale,
        slider_y=slider_y,
        slider_height=slider_height,
    )


class DocumentMapWidget(QWidget):
    """Read-only right-edge minimap docked beside a QTextEdit vertical scrollbar.

    Uses actual QTextDocumentLayout coordinates (blockBoundingRect, wrapped QTextLines,
    embedded screenshot frames, CLI code blocks, dividers, and bookmarks) cached into
    a HiDPI offscreen QPixmap so scrolling only blits the cache and draws the viewport box.
    """

    MAP_WIDTH = 72
    _FULL_SCAN_BLOCK_LIMIT = 400

    def __init__(self, editor: QTextEdit) -> None:
        super().__init__(editor)
        self._editor = editor
        self._enabled: bool = False
        self._theme_mode: str = "dark"
        self._applied_margin_width: int = -1
        self._bound_document: Optional[QTextDocument] = None
        self._bound_doc_layout = None
        self._listeners_connected: bool = False
        self._dragging: bool = False
        self._drag_grab_offset: Optional[float] = None
        self._content_cache: Optional[QPixmap] = None
        self._cache_key: Optional[tuple[int, int, float, str, float]] = None

        self.setObjectName("documentMapWidget")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.hide()

        self.update_margin(force=True)

    def _invalidate_cache(self, *_args) -> None:
        self._content_cache = None
        self._cache_key = None
        if self._enabled and self.isVisible():
            self.update()

    def _schedule_repaint(self, *_args) -> None:
        if self._enabled and self.isVisible():
            self.update()

    def _connect_listeners(self) -> None:
        if self._listeners_connected:
            return
        vbar = self._editor.verticalScrollBar()
        if vbar is not None:
            vbar.valueChanged.connect(self._schedule_repaint)
            vbar.rangeChanged.connect(self._on_scrollbar_range_changed)
        if hasattr(self._editor, "bookmarks_changed"):
            self._editor.bookmarks_changed.connect(self._invalidate_cache)
        self._connect_document_signals(self._editor.document())
        self._listeners_connected = True

    def _disconnect_listeners(self) -> None:
        if not self._listeners_connected:
            return
        vbar = self._editor.verticalScrollBar()
        if vbar is not None:
            try:
                vbar.valueChanged.disconnect(self._schedule_repaint)
            except (RuntimeError, TypeError):
                pass
            try:
                vbar.rangeChanged.disconnect(self._on_scrollbar_range_changed)
            except (RuntimeError, TypeError):
                pass
        if hasattr(self._editor, "bookmarks_changed"):
            try:
                self._editor.bookmarks_changed.disconnect(self._invalidate_cache)
            except (RuntimeError, TypeError):
                pass
        self._disconnect_document_signals()
        self._listeners_connected = False

    def _connect_document_signals(self, doc: Optional[QTextDocument]) -> None:
        if self._bound_document is doc:
            return
        self._disconnect_document_signals()
        self._bound_document = doc
        if doc is not None:
            doc.contentsChanged.connect(self._invalidate_cache)
            doc.blockCountChanged.connect(self._invalidate_cache)
            doc_layout = doc.documentLayout()
            if doc_layout is not None:
                self._bound_doc_layout = doc_layout
                doc_layout.documentSizeChanged.connect(self._invalidate_cache)

    def _disconnect_document_signals(self) -> None:
        old_layout = self._bound_doc_layout
        if old_layout is not None:
            try:
                old_layout.documentSizeChanged.disconnect(self._invalidate_cache)
            except (RuntimeError, TypeError):
                pass
        self._bound_doc_layout = None

        old_doc = self._bound_document
        if old_doc is not None:
            try:
                old_doc.contentsChanged.disconnect(self._invalidate_cache)
            except (RuntimeError, TypeError):
                pass
            try:
                old_doc.blockCountChanged.disconnect(self._invalidate_cache)
            except (RuntimeError, TypeError):
                pass
        self._bound_document = None

    def _on_scrollbar_range_changed(self, _min: int, _max: int) -> None:
        if self._enabled and self.isVisible():
            self.update_geometry()
            self._invalidate_cache()

    def rebind_document(self) -> None:
        """Rebinds document listeners when editor.setDocument() swaps the QTextDocument."""
        self._content_cache = None
        self._cache_key = None
        if self._enabled:
            self._connect_document_signals(self._editor.document())
            self.update()
        else:
            self._disconnect_document_signals()

    def apply_theme(self, theme_mode: str) -> None:
        new_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        if new_mode != self._theme_mode:
            self._theme_mode = new_mode
            self._invalidate_cache()

    def is_map_enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        target = bool(enabled)
        if target == self._enabled and self._applied_margin_width == (self.MAP_WIDTH if target else 0):
            return
        self._enabled = target
        if self._enabled:
            self._connect_listeners()
        else:
            self._dragging = False
            self._drag_grab_offset = None
            self._content_cache = None
            self._cache_key = None
            self._disconnect_listeners()
        self.update_margin(force=True)
        if self._enabled:
            self._invalidate_cache()

    def update_geometry(self) -> None:
        if not self._enabled:
            return
        cr = self._editor.contentsRect()
        vbar = self._editor.verticalScrollBar()
        vbar_w = vbar.width() if (vbar is not None and vbar.isVisible()) else 0
        x = max(cr.left(), cr.right() - vbar_w - self.MAP_WIDTH + 1)
        target = QRect(x, cr.top(), self.MAP_WIDTH, cr.height())
        if self.geometry() != target:
            self.setGeometry(target)
            self._content_cache = None
            self._cache_key = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._content_cache = None
        self._cache_key = None

    def update_margin(self, force: bool = False) -> None:
        margins = self._editor.viewportMargins()
        target_right = self.MAP_WIDTH if self._enabled else 0
        if not force and target_right == self._applied_margin_width and margins.right() == target_right:
            if self._enabled:
                self.update_geometry()
            return
        self._applied_margin_width = target_right
        self._editor.setViewportMargins(margins.left(), margins.top(), target_right, margins.bottom())
        self.setVisible(self._enabled)
        if self._enabled:
            self.update_geometry()
            self.raise_()
        if hasattr(self._editor, "sync_document_width"):
            self._editor.sync_document_width()

    def compute_metrics(self, height: Optional[int] = None) -> DocumentMapMetrics:
        """Returns unified document-to-minimap metrics matching the scrollbar and layout height."""
        map_h = self.height() if height is None else int(height)
        vp = self._editor.viewport()
        vp_h = float(vp.height()) if vp is not None else float(map_h)
        doc = self._editor.document()
        doc_h = 0.0
        if doc is not None:
            doc_layout = doc.documentLayout()
            if doc_layout is not None:
                doc_h = float(doc_layout.documentSize().height())
        vbar = self._editor.verticalScrollBar()
        if vbar is None:
            return compute_document_map_metrics(map_h, vp_h, doc_h, 0, 0, max(1, int(vp_h)), 0)
        return compute_document_map_metrics(
            map_height=map_h,
            viewport_height=vp_h,
            doc_height=doc_h,
            vbar_min=vbar.minimum(),
            vbar_max=vbar.maximum(),
            vbar_page_step=vbar.pageStep(),
            vbar_value=vbar.value(),
        )

    def map_doc_y(self, doc_y: float) -> float:
        """Maps a document-layout Y coordinate (px) into minimap widget Y coordinates (px)."""
        return float(doc_y) * self.compute_metrics().scale

    def _slider_rect(self, height: int) -> QRectF:
        metrics = self.compute_metrics(height)
        return QRectF(
            1.0,
            metrics.slider_y,
            max(1.0, float(self.width() - 2)),
            metrics.slider_height,
        )

    def _ensure_content_cache(self, w: int, h: int, dpr: float, doc: QTextDocument) -> QPixmap:
        metrics = self.compute_metrics(h)
        key = (w, h, round(dpr, 2), self._theme_mode, round(metrics.total_height, 1))
        if self._content_cache is not None and self._cache_key == key:
            return self._content_cache

        pixmap = QPixmap(max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)

        is_light = self._theme_mode == "light"
        bg_color = QColor(228, 234, 244, 225) if is_light else QColor(15, 21, 36, 184)
        sep_color = QColor(2, 132, 199, 55) if is_light else QColor(56, 249, 255, 42)
        bar_color = QColor(71, 85, 105, 155) if is_light else QColor(148, 163, 184, 132)
        bar_accent_color = QColor(2, 132, 199, 175) if is_light else QColor(56, 249, 255, 130)
        divider_color = QColor(124, 58, 237, 130) if is_light else QColor(129, 140, 248, 135)
        code_bg_color = QColor(203, 213, 225, 145) if is_light else QColor(37, 37, 38, 195)
        img_fill_color = QColor(2, 132, 199, 48) if is_light else QColor(56, 189, 248, 44)
        img_border_color = QColor(2, 132, 199, 135) if is_light else QColor(56, 189, 248, 118)
        bookmark_tick_color = QColor("#DB2777") if is_light else QColor("#F472B6")

        painter = QPainter(pixmap)
        try:
            painter.fillRect(QRectF(0.0, 0.0, float(w), float(h)), bg_color)
            painter.setPen(sep_color)
            painter.drawLine(0, 0, 0, h)

            doc_layout = doc.documentLayout()
            if doc_layout is None:
                return pixmap

            vp = self._editor.viewport()
            doc_w = max(1.0, float(doc.textWidth() if doc.textWidth() > 0 else (vp.width() if vp is not None else 600)))
            scale = metrics.scale
            usable_w = max(8.0, float(w - 10))
            block_count = max(1, doc.blockCount())

            bookmarked_set: set[int] = set()
            if (
                hasattr(self._editor, "is_line_bookmarks_enabled")
                and self._editor.is_line_bookmarks_enabled()
                and hasattr(self._editor, "get_bookmarked_lines")
            ):
                bookmarked_set = set(self._editor.get_bookmarked_lines())

            has_divider_helper = hasattr(self._editor, "_is_divider_block")
            has_cli_helper = hasattr(self._editor, "_find_cli_code_block_range")

            if block_count <= self._FULL_SCAN_BLOCK_LIMIT:
                blocks_to_draw = []
                blk = doc.begin()
                while blk.isValid():
                    blocks_to_draw.append(blk)
                    blk = blk.next()
            else:
                max_samples = max(250, min(block_count, int(max(1, h // 2))))
                step = float(block_count) / float(max_samples)
                chosen_indices = {min(block_count - 1, int(i * step)) for i in range(max_samples)}
                chosen_indices.update(idx for idx in bookmarked_set if 0 <= idx < block_count)
                blocks_to_draw = [
                    b for idx in sorted(chosen_indices) if (b := doc.findBlockByNumber(idx)).isValid()
                ]

            for block in blocks_to_draw:
                blk_idx = block.blockNumber()
                blk_rect = doc_layout.blockBoundingRect(block)
                map_y = blk_rect.top() * scale
                if map_y > h:
                    continue
                map_bh = max(1.0, blk_rect.height() * scale)

                if blk_idx in bookmarked_set:
                    painter.fillRect(QRectF(2.0, map_y, 3.0, max(2.0, min(4.0, map_bh))), bookmark_tick_color)

                # Horizontal divider block
                if has_divider_helper and self._editor._is_divider_block(block):
                    dy = map_y + map_bh * 0.5
                    painter.setPen(divider_color)
                    painter.drawLine(int(round(6.0)), int(round(dy)), int(round(6.0 + usable_w)), int(round(dy)))
                    continue

                # Subtle tint behind CLI code blocks
                if has_cli_helper and self._editor._find_cli_code_block_range(block) is not None:
                    painter.fillRect(QRectF(5.0, map_y, usable_w + 2.0, max(2.0, map_bh)), code_bg_color)

                raw_text = block.text()
                # Embedded screenshot / image card
                if "\ufffc" in raw_text:
                    card_h = max(4.0, map_bh - 1.0)
                    card_x = 6.0 + max(0.0, min(usable_w - 10.0, (blk_rect.left() / doc_w) * usable_w))
                    card_w = max(10.0, min(usable_w - (card_x - 6.0), usable_w * 0.82))
                    card_rect = QRectF(card_x, map_y, card_w, card_h)
                    painter.fillRect(card_rect, img_fill_color)
                    painter.setPen(img_border_color)
                    painter.drawRect(card_rect)

                stripped = raw_text.replace("\ufffc", "").strip()
                if not stripped:
                    continue

                color = bar_accent_color if (stripped.startswith("#") or stripped.startswith("==")) else bar_color
                blk_layout = block.layout()
                line_count = blk_layout.lineCount() if blk_layout is not None else 0

                if line_count >= 1 and map_bh >= 2.0:
                    for li in range(line_count):
                        tline = blk_layout.lineAt(li)
                        if not tline.isValid():
                            continue
                        ly = (blk_rect.top() + tline.y()) * scale
                        if ly > h:
                            break
                        lh = max(1.5, min(3.5, tline.height() * scale * 0.52))
                        nat = tline.naturalTextRect()
                        left_frac = max(0.0, min(0.92, (blk_rect.left() + nat.left()) / doc_w))
                        width_frac = max(0.06, min(1.0 - left_frac, nat.width() / doc_w))
                        bx = 6.0 + left_frac * usable_w
                        bw = max(2.0, width_frac * usable_w)
                        painter.fillRect(QRectF(bx, ly, bw, lh), color)
                else:
                    leading_ws = len(raw_text) - len(raw_text.lstrip(" \t"))
                    indent_frac = min(0.4, float(leading_ws) / 40.0)
                    len_frac = min(1.0 - indent_frac, max(0.08, float(len(stripped)) / 80.0))
                    bx = 6.0 + indent_frac * usable_w
                    bw = max(2.0, len_frac * usable_w)
                    painter.fillRect(QRectF(bx, map_y, bw, max(1.5, min(3.0, map_bh))), color)
        finally:
            painter.end()

        self._content_cache = pixmap
        self._cache_key = key
        return pixmap

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._enabled:
            return
        doc = self._editor.document()
        if doc is None:
            return

        w = self.width()
        h = self.height()
        if w <= 0 or h <= 0:
            return

        dpr = float(self.devicePixelRatioF() or 1.0)
        cache = self._ensure_content_cache(w, h, dpr, doc)

        is_light = self._theme_mode == "light"
        slider_fill = QColor(2, 132, 199, 40) if is_light else QColor(56, 249, 255, 38)
        slider_border = QColor("#0284C7") if is_light else QColor("#38F9FF")

        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, cache)
            slider = self._slider_rect(h)
            painter.fillRect(slider, slider_fill)
            painter.setPen(slider_border)
            painter.drawRect(slider)
        finally:
            painter.end()

    def _scroll_to_y(self, y_pos: float, *, grab_offset: Optional[float] = None) -> None:
        vbar = self._editor.verticalScrollBar()
        if vbar is None:
            return
        vmin = vbar.minimum()
        vmax = vbar.maximum()
        if vmax <= vmin:
            return
        h = max(1.0, float(self.height()))
        slider_h = self._slider_rect(self.height()).height()
        offset = (slider_h / 2.0) if grab_offset is None else grab_offset
        travel = max(1.0, h - slider_h)
        frac = max(0.0, min(1.0, (y_pos - offset) / travel))
        target = int(round(vmin + frac * (vmax - vmin)))
        vbar.setValue(max(vmin, min(vmax, target)))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._enabled:
            y_pos = float(event.position().y())
            slider = self._slider_rect(self.height())
            self._dragging = True
            if slider.top() <= y_pos <= slider.bottom():
                # Grabbed inside viewport slider: preserve offset so scrolling does not jump
                self._drag_grab_offset = y_pos - slider.top()
            else:
                # Clicked outside slider: jump-center viewport to clicked position
                self._drag_grab_offset = slider.height() / 2.0
                self._scroll_to_y(y_pos, grab_offset=self._drag_grab_offset)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging and self._enabled:
            self._scroll_to_y(float(event.position().y()), grab_offset=self._drag_grab_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._drag_grab_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)
