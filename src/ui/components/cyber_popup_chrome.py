"""Unified Cyber Neon Aurora Pop-Up Chrome for all T-Notes modal & non-modal dialogs.

Delivers across every pop-up window (zero ``sqlite3`` imports, zero raw SQL):
- Frameless emoji menu/title bar (:class:`CustomTitleBar` with ``➖``, ``⬜``/``❐``, ``❌``)
  and modal-safe 8-edge/corner drag-resizing.
- Colorful animated aurora background + mouse-hover dynamic prism gradient +
  multi-ring chromatic click ripples (:class:`ChromodynamicBackdropRipplePainter`).
- Animated flowing rainbow text color gradients on pop-up titles & section headers.
- Dynamic color-shifting neon borders with smooth hover/focus transitions on inputs,
  combo boxes, spin boxes, lists, and tables.
- Gradient color-changing buttons with smooth hover/press transitions and glossy
  prism sweep + starburst click ripple effects.
- Shiny animated glowing multicolor frames around the pop-up perimeter, inner cards,
  and all color swatch / color picker boxes.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QStyle,
    QStyleOption,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionFrame,
    QStyleOptionGroupBox,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QWidget,
)

from src.ui.components.backdrop_ripple_painter import (
    CHROMODYNAMIC_STOPS,
    ChromodynamicBackdropRipplePainter,
    sample_chromodynamic_color,
)
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.dialogs.image_editor_cyber_fx import (
    CyberClickShineEffect,
    CyberNeonClock,
    CyberNeonLine,
)

# Capture original unpatched QColorDialog.getColor at import time so unit tests
# monkeypatching QColorDialog.getColor continue to intercept color picks cleanly.
_ORIGINAL_QCOLORDIALOG_GETCOLOR = QColorDialog.getColor


# Base translucent dark cyber-glass QSS layered onto redesigned pop-up windows
_CYBER_POPUP_BASE_QSS = """
QDialog {
    background: transparent;
    color: #f1f5f9;
}
QLabel {
    background: transparent;
    color: #e2e8f0;
}
QGroupBox {
    background: rgba(11, 15, 36, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.24);
    border-radius: 10px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    color: #7dd3fc;
    font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0px 6px;
    color: #67e8f9;
    background: rgba(9, 13, 32, 0.90);
    border-radius: 4px;
}
QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox {
    background: rgba(10, 14, 34, 0.80);
    color: #f8fafc;
    border: 1.5px solid transparent;
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: #ff007f;
    selection-color: #ffffff;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
    background: transparent;
}
QComboBox QLineEdit {
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px 2px;
    margin: 0px;
}
QComboBox QAbstractItemView {
    background-color: #0b0f26;
    color: #f1f5f9;
    border: 1.5px solid #00f0ff;
    selection-background-color: rgba(255, 0, 127, 0.42);
    selection-color: #ffffff;
}
QListWidget, QTableWidget, QTreeWidget {
    background: rgba(9, 13, 32, 0.76);
    color: #f1f5f9;
    border: 1.5px solid transparent;
    border-radius: 8px;
    alternate-background-color: rgba(19, 27, 58, 0.52);
    selection-background-color: rgba(0, 240, 255, 0.24);
    selection-color: #ffffff;
}
QHeaderView::section {
    background: rgba(16, 23, 52, 0.90);
    color: #7dd3fc;
    border: none;
    border-bottom: 1px solid rgba(0, 240, 255, 0.35);
    padding: 5px 8px;
    font-weight: 700;
}
QTabWidget::pane {
    background: rgba(10, 14, 34, 0.72);
    border: 1.5px solid rgba(0, 240, 255, 0.28);
    border-radius: 9px;
    top: -1px;
}
QTabBar::tab {
    background: rgba(15, 22, 48, 0.78);
    color: #94a3b8;
    border: 1px solid rgba(99, 102, 241, 0.32);
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 6px 13px;
    margin-right: 3px;
    font-weight: 700;
}
QTabBar::tab:hover {
    color: #ffffff;
    background: rgba(30, 41, 82, 0.88);
    border-color: #00f0ff;
}
QTabBar::tab:selected {
    color: #ffffff;
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 rgba(255, 0, 127, 0.42),
        stop: 0.5 rgba(99, 102, 241, 0.45),
        stop: 1 rgba(0, 240, 255, 0.42)
    );
    border-color: #00f0ff;
}
QCheckBox, QRadioButton {
    color: #e2e8f0;
    background: transparent;
    spacing: 7px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #00f0ff;
    background: rgba(12, 16, 38, 0.88);
}
QCheckBox::indicator:hover {
    border-color: #ff00e5;
}
QCheckBox::indicator:checked {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #ff007f,
        stop: 0.5 #8b5cf6,
        stop: 1 #00f0ff
    );
    border-color: #ffffff;
}
QScrollArea {
    background: transparent;
    border: none;
}
QToolTip {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #090d24,
        stop: 0.5 #190d36,
        stop: 1 #082233
    );
    color: #f0f9ff;
    border: 1.5px solid #00f0ff;
    border-radius: 8px;
    padding: 5px 9px;
}
"""


def _paint_shiny_multicolor_border(
    painter: QPainter,
    rect: QRectF,
    phase: float,
    *,
    radius: float = 10.0,
    tube_width: float = 2.0,
    bloom_width: float = 5.0,
    bloom_opacity: float = 0.34,
    tube_opacity: float = 0.96,
    specular: bool = True,
    corner_ticks: bool = False,
) -> None:
    """Paints a shiny rotating 360-degree multicolor neon frame with orbiting white sheen."""
    if rect.width() <= 3.0 or rect.height() <= 3.0:
        return

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)

    angle = -(phase % 1.0) * 360.0
    conical = QConicalGradient(rect.center(), angle)
    n = len(CHROMODYNAMIC_STOPS)
    for idx, hex_col in enumerate(CHROMODYNAMIC_STOPS):
        conical.setColorAt(idx / float(n), QColor(hex_col))
    conical.setColorAt(1.0, QColor(CHROMODYNAMIC_STOPS[0]))

    # 1. Soft outer neon bloom
    if bloom_width > 0.0 and bloom_opacity > 0.0:
        painter.setOpacity(bloom_opacity)
        painter.setPen(
            QPen(
                QBrush(conical),
                bloom_width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    # 2. Vivid multicolor neon tube border
    painter.setOpacity(tube_opacity)
    painter.setPen(
        QPen(
            QBrush(conical),
            tube_width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    # 3. Orbiting white-hot specular metallic gleam
    if specular:
        sheen = QConicalGradient(rect.center(), (phase * 360.0 * 1.35) % 360.0)
        sheen.setColorAt(0.00, QColor(255, 255, 255, 230))
        sheen.setColorAt(0.06, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.44, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.50, QColor(255, 255, 255, 210))
        sheen.setColorAt(0.56, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.94, QColor(255, 255, 255, 0))
        sheen.setColorAt(1.00, QColor(255, 255, 255, 230))
        painter.setOpacity(0.82)
        painter.setPen(
            QPen(
                QBrush(sheen),
                max(1.2, tube_width * 0.85),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawPath(path)

    # 4. Crisp cyber corner reticles
    if corner_ticks and rect.width() > 64.0 and rect.height() > 40.0:
        tick = 10.0
        c_a = sample_chromodynamic_color(phase + 0.55, 240)
        c_b = sample_chromodynamic_color(phase + 0.05, 240)
        painter.setOpacity(0.95)
        painter.setPen(QPen(c_a, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(rect.left() + 2.0, rect.top() + tick), QPointF(rect.left() + 2.0, rect.top() + 2.0))
        painter.drawLine(QPointF(rect.left() + 2.0, rect.top() + 2.0), QPointF(rect.left() + tick, rect.top() + 2.0))
        painter.drawLine(
            QPointF(rect.right() - tick, rect.bottom() - 2.0),
            QPointF(rect.right() - 2.0, rect.bottom() - 2.0),
        )
        painter.drawLine(
            QPointF(rect.right() - 2.0, rect.bottom() - tick),
            QPointF(rect.right() - 2.0, rect.bottom() - 2.0),
        )

        painter.setPen(QPen(c_b, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(rect.right() - tick, rect.top() + 2.0), QPointF(rect.right() - 2.0, rect.top() + 2.0))
        painter.drawLine(QPointF(rect.right() - 2.0, rect.top() + 2.0), QPointF(rect.right() - 2.0, rect.top() + tick))
        painter.drawLine(
            QPointF(rect.left() + 2.0, rect.bottom() - tick),
            QPointF(rect.left() + 2.0, rect.bottom() - 2.0),
        )
        painter.drawLine(
            QPointF(rect.left() + 2.0, rect.bottom() - 2.0),
            QPointF(rect.left() + tick, rect.bottom() - 2.0),
        )

    painter.restore()


class PopupFramelessResizeFilter(QObject):
    """Modal-safe 8-edge/corner drag-resizer for frameless pop-up dialogs."""

    MARGIN: int = 6

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._manual_edges: Qt.Edge = Qt.Edge(0)
        self._press_global: Optional[QPoint] = None
        self._start_geom: Optional[QRect] = None
        self._cursor_overridden: bool = False

    def _hit_edges(self, local_pos: QPoint) -> Qt.Edge:
        w, h = self._window.width(), self._window.height()
        m = self.MARGIN
        edges = Qt.Edge(0)
        if 0 <= local_pos.x() <= m:
            edges |= Qt.Edge.LeftEdge
        elif w - m <= local_pos.x() <= w:
            edges |= Qt.Edge.RightEdge
        if 0 <= local_pos.y() <= m:
            edges |= Qt.Edge.TopEdge
        elif h - m <= local_pos.y() <= h:
            edges |= Qt.Edge.BottomEdge
        return edges

    @staticmethod
    def _cursor_for_edges(edges: Qt.Edge) -> Optional[Qt.CursorShape]:
        top_left = Qt.Edge.TopEdge | Qt.Edge.LeftEdge
        bottom_right = Qt.Edge.BottomEdge | Qt.Edge.RightEdge
        top_right = Qt.Edge.TopEdge | Qt.Edge.RightEdge
        bottom_left = Qt.Edge.BottomEdge | Qt.Edge.LeftEdge
        if edges in (top_left, bottom_right):
            return Qt.CursorShape.SizeFDiagCursor
        if edges in (top_right, bottom_left):
            return Qt.CursorShape.SizeBDiagCursor
        if edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            return Qt.CursorShape.SizeHorCursor
        if edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            return Qt.CursorShape.SizeVerCursor
        return None

    def handle_event(self, watched: QObject, event: QEvent) -> bool:
        try:
            if not isinstance(watched, QWidget):
                return False
            if not self._window.isVisible() or self._window.isMaximized():
                if self._cursor_overridden:
                    self._window.unsetCursor()
                    self._cursor_overridden = False
                return False
            active_modal = QApplication.activeModalWidget()
            if active_modal is not None and active_modal is not self._window:
                return False
            if watched is not self._window and not self._window.isAncestorOf(watched):
                return False
        except RuntimeError:
            return False

        etype = event.type()
        if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            global_pt = event.globalPosition().toPoint()
            if self._manual_edges and self._press_global is not None and self._start_geom is not None:
                self._apply_manual_resize(global_pt)
                return True
            if event.buttons() == Qt.MouseButton.NoButton:
                local_pt = self._window.mapFromGlobal(global_pt)
                shape = self._cursor_for_edges(self._hit_edges(local_pt))
                if shape is not None:
                    self._window.setCursor(shape)
                    self._cursor_overridden = True
                elif self._cursor_overridden:
                    self._window.unsetCursor()
                    self._cursor_overridden = False
            return False

        if etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                global_pt = event.globalPosition().toPoint()
                local_pt = self._window.mapFromGlobal(global_pt)
                edges = self._hit_edges(local_pt)
                if edges:
                    wh = self._window.windowHandle()
                    if wh is not None and wh.startSystemResize(edges):
                        return True
                    self._manual_edges = edges
                    self._press_global = global_pt
                    self._start_geom = QRect(self._window.geometry())
                    return True
            return False

        if etype == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if self._manual_edges and event.button() == Qt.MouseButton.LeftButton:
                self._manual_edges = Qt.Edge(0)
                self._press_global = None
                self._start_geom = None
                return True
        return False

    def _apply_manual_resize(self, global_pt: QPoint) -> None:
        if self._press_global is None or self._start_geom is None:
            return
        delta = global_pt - self._press_global
        geom = QRect(self._start_geom)
        min_w = max(240, self._window.minimumWidth())
        min_h = max(140, self._window.minimumHeight())

        if self._manual_edges & Qt.Edge.LeftEdge:
            geom.setLeft(min(geom.right() - min_w + 1, geom.left() + delta.x()))
        elif self._manual_edges & Qt.Edge.RightEdge:
            geom.setRight(max(geom.left() + min_w - 1, geom.right() + delta.x()))
        if self._manual_edges & Qt.Edge.TopEdge:
            geom.setTop(min(geom.bottom() - min_h + 1, geom.top() + delta.y()))
        elif self._manual_edges & Qt.Edge.BottomEdge:
            geom.setBottom(max(geom.top() + min_h - 1, geom.bottom() + delta.y()))
        self._window.setGeometry(geom)


_LIGHT_GRADIENT_TEXT_STOPS: tuple[str, ...] = (
    "#db2777",
    "#ea580c",
    "#059669",
    "#0284c7",
    "#4f46e5",
    "#7c3aed",
    "#c026d3",
)


def _sample_light_text_stop(phase: float) -> QColor:
    n = len(_LIGHT_GRADIENT_TEXT_STOPS)
    pos = (phase % 1.0) * n
    idx = int(pos) % n
    frac = pos - int(pos)
    c1 = QColor(_LIGHT_GRADIENT_TEXT_STOPS[idx])
    c2 = QColor(_LIGHT_GRADIENT_TEXT_STOPS[(idx + 1) % n])
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * frac),
        int(c1.green() + (c2.green() - c1.green()) * frac),
        int(c1.blue() + (c2.blue() - c1.blue()) * frac),
        255,
    )


def _build_animated_text_gradient(
    rect: QRectF,
    phase: float,
    *,
    theme_mode: str = "dark",
    alpha: int = 255,
) -> QLinearGradient:
    """Builds a smooth horizontal animated gradient brush for text painting."""
    is_light = str(theme_mode).strip().lower() == "light"
    span_w = max(140.0, rect.width())
    grad = QLinearGradient(rect.left(), rect.top(), rect.left() + span_w, rect.top() + rect.height() * 0.35)
    steps = 6
    a = max(0, min(255, int(alpha)))
    for i in range(steps + 1):
        t = i / float(steps)
        if is_light:
            col = _sample_light_text_stop(phase + t * 0.88)
            col.setAlpha(a)
            grad.setColorAt(t, col)
        else:
            col = sample_chromodynamic_color(phase + t * 0.88, 255)
            bright = QColor(
                min(255, int(col.red() * 0.84 + 42)),
                min(255, int(col.green() * 0.84 + 42)),
                min(255, int(col.blue() * 0.84 + 42)),
                a,
            )
            grad.setColorAt(t, bright)
    return grad


def _paint_animated_gradient_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    phase: float,
    flags: int,
    *,
    theme_mode: str = "dark",
    enabled: bool = True,
    shadow: bool = True,
    alpha: int = 255,
) -> None:
    """Draws *text* inside *rect* with an animated color gradient (muted when disabled)."""
    if not text:
        return
    is_light = str(theme_mode).strip().lower() == "light"
    if not enabled:
        painter.setPen(QColor("#94a3b8" if is_light else "#64748b"))
        painter.drawText(rect, flags, text)
        return
    if shadow and not is_light:
        painter.setPen(QColor(4, 6, 20, min(210, int(alpha * 0.85))))
        painter.drawText(rect.translated(1.0, 1.1), flags, text)
    grad = _build_animated_text_gradient(rect, phase, theme_mode=theme_mode, alpha=alpha)
    painter.setPen(QPen(QBrush(grad), 1.0))
    painter.drawText(rect, flags, text)


class CyberAnimatedTextGradientEffect(QObject):
    """Renders flowing animated rainbow prism gradient text on a QLabel without altering .text()."""

    def __init__(
        self,
        label: QLabel,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        theme_mode: str = "dark",
    ) -> None:
        super().__init__(label)
        self._label = label
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        label.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            self._label.update()
        except RuntimeError:
            pass

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._label.isVisible():
                self._label.update()
        except RuntimeError:
            pass

    @staticmethod
    def _is_rich_html(text: str) -> bool:
        if "<" not in text or ">" not in text:
            return False
        lowered = text.lower()
        return any(tag in lowered for tag in ("<b", "<i", "<span", "<div", "<p", "<br", "<a ", "<code", "<html"))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            if watched is self._label and event.type() == QEvent.Type.Paint:
                if not self._clock.is_enabled:
                    return False
                text = self._label.text()
                if not text or not text.strip():
                    return False
                if self._label.pixmap() is not None and not self._label.pixmap().isNull():
                    return False
                if self._label.textFormat() == Qt.TextFormat.RichText or self._is_rich_html(text):
                    return False

                rect = QRectF(self._label.contentsRect())
                margin = float(max(0, self._label.margin()))
                if margin > 0:
                    rect = rect.adjusted(margin, margin, -margin, -margin)
                if rect.width() <= 2.0 or rect.height() <= 2.0:
                    return False

                painter = QPainter(self._label)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                # Preserve styled pill backgrounds/borders (e.g. lblPresetNppCustom)
                qss = (self._label.styleSheet() or "").lower()
                if "background" in qss and "background: transparent" not in qss and "background-color: transparent" not in qss or "border:" in qss or "border-width" in qss:
                    opt = QStyleOption()
                    opt.initFrom(self._label)
                    self._label.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, painter, self._label)

                painter.setFont(self._label.font())
                flags = int(self._label.alignment())
                if self._label.wordWrap():
                    flags |= int(Qt.TextFlag.TextWordWrap)

                phase = (self._clock.phase + self._phase_offset) % 1.0
                _paint_animated_gradient_text(
                    painter,
                    rect,
                    text,
                    phase,
                    flags,
                    theme_mode=self._theme_mode,
                    enabled=self._label.isEnabled(),
                    shadow=True,
                )
                painter.end()
                return True
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


def _groupbox_title_geometry(box: QGroupBox) -> tuple[QRectF, QRectF, float]:
    """Returns ``(text_rect, pill_rect, pill_radius)`` for a QGroupBox header capsule."""
    title = box.title()
    if not title or not title.strip():
        return QRectF(), QRectF(), 0.0
    opt = QStyleOptionGroupBox()
    box.initStyleOption(opt)
    label_rect = box.style().subControlRect(
        QStyle.ComplexControl.CC_GroupBox,
        opt,
        QStyle.SubControl.SC_GroupBoxLabel,
        box,
    )
    if not label_rect.isValid() or label_rect.width() <= 0 or label_rect.height() <= 0:
        return QRectF(), QRectF(), 0.0

    pill_rect = QRectF(label_rect).adjusted(-7.0, -2.2, 7.0, 2.2)
    if pill_rect.top() < 1.8:
        pill_rect.moveTop(1.8)
    if pill_rect.left() < 4.0:
        pill_rect.moveLeft(4.0)
    max_right = max(pill_rect.left() + 8.0, float(box.width()) - 4.0)
    if pill_rect.right() > max_right:
        pill_rect.setRight(max_right)
    max_bottom = max(pill_rect.top() + 8.0, float(box.height()) - 2.0)
    if pill_rect.bottom() > max_bottom:
        pill_rect.setBottom(max_bottom)

    pill_radius = min(9.5, pill_rect.height() * 0.48)
    text_rect = QRectF(label_rect)
    text_rect.moveCenter(QPointF(text_rect.center().x(), pill_rect.center().y()))
    inner_rect = pill_rect.adjusted(5.0, 0.0, -5.0, 0.0)
    if text_rect.left() < inner_rect.left():
        text_rect.setLeft(inner_rect.left())
    if text_rect.right() > inner_rect.right():
        text_rect.setRight(inner_rect.right())
    return text_rect, pill_rect, pill_radius


class CyberAnimatedGroupBoxTitleEffect(QObject):
    """Paints a QGroupBox normally while rendering its header title with an animated gradient."""

    def __init__(
        self,
        box: QGroupBox,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        theme_mode: str = "dark",
    ) -> None:
        super().__init__(box)
        self._box = box
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        box.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            self._box.update()
        except RuntimeError:
            pass

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._box.isVisible():
                self._box.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            if watched is self._box and event.type() == QEvent.Type.Paint:
                if not self._clock.is_enabled:
                    return False
                title = self._box.title()
                if not title or not title.strip():
                    return False
                text_rect, pill_rect, pill_radius = _groupbox_title_geometry(self._box)
                if not pill_rect.isValid():
                    return False
                painter = QPainter(self._box)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                opt = QStyleOptionGroupBox()
                self._box.initStyleOption(opt)
                opt.text = ""
                self._box.style().drawComplexControl(
                    QStyle.ComplexControl.CC_GroupBox,
                    opt,
                    painter,
                    self._box,
                )

                is_light = self._theme_mode == "light"
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(248, 250, 252, 242) if is_light else QColor(9, 13, 32, 240))
                painter.drawRoundedRect(pill_rect, pill_radius, pill_radius)

                painter.setFont(self._box.font())
                phase = (self._clock.phase + self._phase_offset) % 1.0
                _paint_animated_gradient_text(
                    painter,
                    text_rect,
                    title,
                    phase,
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                    theme_mode=self._theme_mode,
                    enabled=self._box.isEnabled(),
                    shadow=True,
                )
                painter.end()
                return True
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


class CyberAnimatedToggleTextEffect(QObject):
    """Paints QCheckBox / QRadioButton indicators normally with animated gradient label text."""

    def __init__(
        self,
        button: QAbstractButton,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        theme_mode: str = "dark",
    ) -> None:
        super().__init__(button)
        self._button = button
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        button.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            self._button.update()
        except RuntimeError:
            pass

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._button.isVisible():
                self._button.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            if watched is self._button and event.type() == QEvent.Type.Paint:
                if not self._clock.is_enabled:
                    return False
                text = self._button.text()
                if not text or not text.strip():
                    return False
                painter = QPainter(self._button)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                opt = QStyleOptionButton()
                self._button.initStyleOption(opt)
                is_chk = isinstance(self._button, QCheckBox)
                se = QStyle.SubElement.SE_CheckBoxContents if is_chk else QStyle.SubElement.SE_RadioButtonContents
                ce = QStyle.ControlElement.CE_CheckBox if is_chk else QStyle.ControlElement.CE_RadioButton
                text_rect = self._button.style().subElementRect(se, opt, self._button)
                opt.text = ""
                self._button.style().drawControl(ce, opt, painter, self._button)

                painter.setFont(self._button.font())
                phase = (self._clock.phase + self._phase_offset) % 1.0
                _paint_animated_gradient_text(
                    painter,
                    QRectF(text_rect),
                    text,
                    phase,
                    int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextShowMnemonic),
                    theme_mode=self._theme_mode,
                    enabled=self._button.isEnabled(),
                    shadow=True,
                )
                painter.end()
                return True
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


class CyberAnimatedComboTextEffect(QObject):
    """Paints non-editable QComboBox chrome normally with animated gradient current item text."""

    def __init__(
        self,
        combo: QComboBox,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        theme_mode: str = "dark",
    ) -> None:
        super().__init__(combo)
        self._combo = combo
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            view = combo.view()
            if view is not None:
                view.setTextElideMode(Qt.TextElideMode.ElideNone)
        except RuntimeError:
            pass
        combo.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            self._combo.update()
        except RuntimeError:
            pass

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._combo.isVisible():
                self._combo.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            if watched is self._combo and event.type() == QEvent.Type.Paint:
                if not self._clock.is_enabled or self._combo.isEditable():
                    return False
                painter = QPainter(self._combo)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                opt = QStyleOptionComboBox()
                self._combo.initStyleOption(opt)
                edit_rect = self._combo.style().subControlRect(
                    QStyle.ComplexControl.CC_ComboBox,
                    opt,
                    QStyle.SubControl.SC_ComboBoxEditField,
                    self._combo,
                )
                text = opt.currentText or self._combo.currentText()
                opt.currentText = ""
                self._combo.style().drawComplexControl(
                    QStyle.ComplexControl.CC_ComboBox,
                    opt,
                    painter,
                    self._combo,
                )

                if text:
                    arrow_rect = self._combo.style().subControlRect(
                        QStyle.ComplexControl.CC_ComboBox,
                        opt,
                        QStyle.SubControl.SC_ComboBoxArrow,
                        self._combo,
                    )
                    tr = QRectF(edit_rect).adjusted(3.0, 0.0, -3.0, 0.0)
                    if (
                        arrow_rect.isValid()
                        and arrow_rect.left() > tr.left()
                        and tr.right() > float(arrow_rect.left()) - 2.0
                    ):
                        tr.setRight(float(arrow_rect.left()) - 2.0)
                    painter.setFont(self._combo.font())
                    elided = painter.fontMetrics().elidedText(
                        text,
                        Qt.TextElideMode.ElideRight,
                        max(10, int(tr.width())),
                    )
                    phase = (self._clock.phase + self._phase_offset) % 1.0
                    _paint_animated_gradient_text(
                        painter,
                        tr,
                        elided,
                        phase,
                        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                        theme_mode=self._theme_mode,
                        enabled=self._combo.isEnabled(),
                        shadow=True,
                    )
                painter.end()
                return True
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


class CyberAnimatedInputTextEffect(QObject):
    """Animated gradient letters on QLineEdit / QSpinBox.lineEdit() and palette wave on QPlainTextEdit."""

    def __init__(
        self,
        widget: QWidget,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        theme_mode: str = "dark",
    ) -> None:
        super().__init__(widget)
        self._widget = widget
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        widget.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        try:
            self._apply_palette_color()
            self._widget.update()
        except RuntimeError:
            pass

    def _apply_palette_color(self) -> None:
        if not self._clock.is_enabled or not self._widget.isEnabled():
            return
        phase = (self._clock.phase + self._phase_offset) % 1.0
        if self._theme_mode == "light":
            col = _sample_light_text_stop(phase)
        else:
            raw = sample_chromodynamic_color(phase, 255)
            col = QColor(
                min(255, int(raw.red() * 0.84 + 42)),
                min(255, int(raw.green() * 0.84 + 42)),
                min(255, int(raw.blue() * 0.84 + 42)),
                255,
            )
        pal = self._widget.palette()
        pal.setColor(QPalette.ColorRole.Text, col)
        self._widget.setPalette(pal)

    def _on_tick(self, _phase: float) -> None:
        try:
            if not self._widget.isVisible():
                return
            if isinstance(self._widget, QPlainTextEdit) or self._widget.hasFocus():
                self._apply_palette_color()
            self._widget.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            if watched is self._widget and isinstance(self._widget, QLineEdit) and event.type() == QEvent.Type.Paint:
                if not self._clock.is_enabled:
                    return False
                le = self._widget
                if le.hasFocus() or le.hasSelectedText():
                    return False
                painter = QPainter(le)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                in_spinbox = isinstance(le.parentWidget(), QAbstractSpinBox)
                if not in_spinbox:
                    opt = QStyleOptionFrame()
                    le.initStyleOption(opt)
                    le.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, opt, painter, le)

                raw_text = le.text()
                is_placeholder = False
                if not raw_text:
                    raw_text = le.placeholderText()
                    is_placeholder = bool(raw_text)
                if raw_text:
                    if le.echoMode() == QLineEdit.EchoMode.Password and not is_placeholder:
                        raw_text = "●" * len(raw_text)
                    tr = QRectF(le.contentsRect()).adjusted(4.0 if in_spinbox else 6.0, 0.0, -4.0, 0.0)
                    painter.setFont(le.font())
                    elided = painter.fontMetrics().elidedText(
                        raw_text,
                        Qt.TextElideMode.ElideRight,
                        max(10, int(tr.width())),
                    )
                    phase = (self._clock.phase + self._phase_offset) % 1.0
                    _paint_animated_gradient_text(
                        painter,
                        tr,
                        elided,
                        phase,
                        int(le.alignment() | Qt.AlignmentFlag.AlignVCenter),
                        theme_mode=self._theme_mode,
                        enabled=le.isEnabled(),
                        shadow=not is_placeholder,
                        alpha=165 if is_placeholder else 255,
                    )
                painter.end()
                return True
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


def install_animated_gradient_text(
    label: QLabel,
    clock: CyberNeonClock,
    *,
    phase_offset: float = 0.0,
    theme_mode: str = "dark",
) -> CyberAnimatedTextGradientEffect:
    """Attaches :class:`CyberAnimatedTextGradientEffect` idempotently to *label*."""
    existing = getattr(label, "_cyber_text_grad_fx", None)
    if isinstance(existing, CyberAnimatedTextGradientEffect):
        existing.set_theme_mode(theme_mode)
        return existing
    fx = CyberAnimatedTextGradientEffect(label, clock, phase_offset=phase_offset, theme_mode=theme_mode)
    label._cyber_text_grad_fx = fx  # type: ignore[attr-defined]
    return fx


def install_animated_gradient_text_all(
    dialog: QDialog,
    clock: CyberNeonClock,
    *,
    theme_mode: str = "dark",
    include_inputs: bool = True,
) -> int:
    """Attaches animated color-gradient letter effects to text widgets inside *dialog*."""
    mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
    count = 0
    for idx, w in enumerate(dialog.findChildren(QWidget)):
        phase_off = (idx * 0.045) % 1.0
        if isinstance(w, QLabel):
            if bool(w.property("cyberColorBox")) or bool(w.property("cyberStaticText")):
                continue
            install_animated_gradient_text(w, clock, phase_offset=phase_off, theme_mode=mode)
            count += 1
        elif isinstance(w, QGroupBox):
            existing = getattr(w, "_cyber_group_text_fx", None)
            if isinstance(existing, CyberAnimatedGroupBoxTitleEffect):
                existing.set_theme_mode(mode)
            else:
                w._cyber_group_text_fx = CyberAnimatedGroupBoxTitleEffect(  # type: ignore[attr-defined]
                    w, clock, phase_offset=phase_off, theme_mode=mode
                )
            count += 1
        elif isinstance(w, (QCheckBox, QRadioButton)):
            existing = getattr(w, "_cyber_toggle_text_fx", None)
            if isinstance(existing, CyberAnimatedToggleTextEffect):
                existing.set_theme_mode(mode)
            else:
                w._cyber_toggle_text_fx = CyberAnimatedToggleTextEffect(  # type: ignore[attr-defined]
                    w, clock, phase_offset=phase_off, theme_mode=mode
                )
            count += 1
        elif isinstance(w, QComboBox):
            if not w.isEditable():
                existing = getattr(w, "_cyber_combo_text_fx", None)
                if isinstance(existing, CyberAnimatedComboTextEffect):
                    existing.set_theme_mode(mode)
                else:
                    w._cyber_combo_text_fx = CyberAnimatedComboTextEffect(  # type: ignore[attr-defined]
                        w, clock, phase_offset=phase_off, theme_mode=mode
                    )
                count += 1
        elif include_inputs and isinstance(w, (QLineEdit, QPlainTextEdit)):
            if isinstance(w, QLineEdit) and isinstance(w.parentWidget(), QComboBox):
                continue
            existing = getattr(w, "_cyber_input_text_fx", None)
            if isinstance(existing, CyberAnimatedInputTextEffect):
                existing.set_theme_mode(mode)
            else:
                w._cyber_input_text_fx = CyberAnimatedInputTextEffect(  # type: ignore[attr-defined]
                    w, clock, phase_offset=phase_off, theme_mode=mode
                )
            count += 1
        elif isinstance(w, QPushButton):
            bfx = getattr(w, "_cyber_color_btn_fx", None)
            if isinstance(bfx, CyberColorChangingButtonEffect):
                bfx.set_theme_mode(mode)
                bfx.set_animated_text_gradient(True)
                count += 1
    return count


class _DynamicNeonBorderOverlay(QWidget):
    """Mouse-transparent animated neon contour around inputs, combos, lists, and tables."""

    def __init__(
        self,
        target: QWidget,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        radius: float = 7.0,
    ) -> None:
        super().__init__(target)
        self._target = target
        self._clock = clock
        self._phase_offset = float(phase_offset)
        self._radius = float(radius)
        self._boost: float = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(target.rect())
        self.show()
        self.raise_()

    @property
    def boost(self) -> float:
        return self._boost

    def set_boost(self, value: float) -> None:
        self._boost = max(0.0, min(1.0, float(value)))
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if rect.width() <= 4.0 or rect.height() <= 4.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        phase = (self._clock.phase + self._phase_offset) % 1.0

        if not self._target.isEnabled():
            painter.setPen(QPen(QColor(71, 85, 105, 110), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, self._radius, self._radius)
            painter.end()
            return

        _paint_shiny_multicolor_border(
            painter,
            rect,
            phase,
            radius=self._radius,
            tube_width=1.45 + 0.75 * self._boost,
            bloom_width=2.8 + 3.0 * self._boost,
            bloom_opacity=0.22 + 0.36 * self._boost,
            tube_opacity=0.84 + 0.16 * self._boost,
            specular=self._boost > 0.15,
            corner_ticks=False,
        )

        # Draw crisp glowing chevron on QComboBox
        if isinstance(self._target, QComboBox):
            cx = float(self.width()) - 12.0
            cy = float(self.height()) * 0.50
            chev_col = sample_chromodynamic_color(phase + 0.25, 240)
            painter.setPen(QPen(chev_col, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(QPointF(cx - 4.0, cy - 1.8), QPointF(cx, cy + 2.4))
            painter.drawLine(QPointF(cx, cy + 2.4), QPointF(cx + 4.0, cy - 1.8))
        elif isinstance(self._target, QAbstractSpinBox):
            w_r, h_r = float(self.width()), float(self.height())
            cx = w_r - 10.5
            up_y = h_r * 0.30
            dn_y = h_r * 0.70
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sample_chromodynamic_color(phase + 0.4, 245))
            up_tri = QPainterPath()
            up_tri.moveTo(cx, up_y - 2.5)
            up_tri.lineTo(cx - 3.4, up_y + 2.0)
            up_tri.lineTo(cx + 3.4, up_y + 2.0)
            up_tri.closeSubpath()
            painter.drawPath(up_tri)

            dn_tri = QPainterPath()
            dn_tri.moveTo(cx, dn_y + 2.5)
            dn_tri.lineTo(cx - 3.4, dn_y - 2.0)
            dn_tri.lineTo(cx + 3.4, dn_y - 2.0)
            dn_tri.closeSubpath()
            painter.drawPath(dn_tri)

        painter.end()


class CyberDynamicNeonBorder(QObject):
    """Dynamic color-shifting neon border with smooth hover/focus transition animation."""

    def __init__(
        self,
        widget: QWidget,
        clock: CyberNeonClock,
        *,
        phase_offset: float = 0.0,
        radius: float = 7.0,
    ) -> None:
        super().__init__(widget)
        self._widget = widget
        self._clock = clock
        self._hovered = False
        self._focused = widget.hasFocus()
        self._overlay = _DynamicNeonBorderOverlay(widget, clock, phase_offset=phase_offset, radius=radius)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)

        widget.installEventFilter(self)
        if isinstance(widget, QAbstractSpinBox) and widget.lineEdit() is not None:
            widget.lineEdit().installEventFilter(self)
        if isinstance(widget, QComboBox) and widget.lineEdit() is not None:
            widget.lineEdit().installEventFilter(self)
        self._clock.tick.connect(self._on_tick)
        self._overlay.set_boost(1.0 if self._focused else 0.0)

    @property
    def overlay(self) -> QWidget:
        return self._overlay

    def _animate_to(self, target_boost: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._overlay.boost)
        self._anim.setEndValue(float(target_boost))
        self._anim.start()

    def _sync_state(self) -> None:
        target = 1.0 if self._focused else (0.55 if self._hovered else 0.0)
        self._animate_to(target)

    def _on_anim_value(self, val: object) -> None:
        try:
            self._overlay.set_boost(float(val))
        except RuntimeError:
            self._anim.stop()

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._widget.isVisible():
                self._overlay.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if watched is self._widget and etype in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            try:
                self._overlay.setGeometry(self._widget.rect())
                self._overlay.raise_()
            except RuntimeError:
                pass
        elif etype in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            self._hovered = True
            self._sync_state()
        elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            if watched is self._widget:
                self._hovered = False
                self._sync_state()
        elif etype == QEvent.Type.FocusIn:
            self._focused = True
            self._sync_state()
        elif etype == QEvent.Type.FocusOut:
            try:
                still = self._widget.hasFocus()
                if not still and isinstance(self._widget, QAbstractSpinBox) and self._widget.lineEdit():
                    still = self._widget.lineEdit().hasFocus()
            except RuntimeError:
                still = False
            self._focused = bool(still)
            self._sync_state()
        return super().eventFilter(watched, event)


# Hue anchors (0..1 around CHROMODYNAMIC_STOPS) for semantic color-changing buttons
_BUTTON_FAMILY_ANCHORS: dict[str, tuple[float, float]] = {
    "aurora": (0.48, 0.24),   # Cyber Mint -> Electric Cyan -> Plasma Blue -> Ultraviolet
    "prism": (0.00, 0.45),    # Full Hyper Magenta -> Gold -> Mint -> Cyan -> Violet sweep
    "emerald": (0.40, 0.20),  # Cyber Mint -> Electric Cyan -> Emerald
    "crimson": (0.94, 0.18),  # Neon Fuchsia -> Hyper Magenta -> Solar Orange
    "solar": (0.18, 0.22),    # Solar Orange -> Volt Gold -> Hyper Magenta
    "indigo": (0.62, 0.22),   # Plasma Blue -> Ultraviolet -> Electric Cyan
}


def _infer_button_family(button: QAbstractButton) -> str:
    explicit = button.property("cyberTheme")
    if isinstance(explicit, str) and explicit in _BUTTON_FAMILY_ANCHORS:
        return explicit
    label = f"{button.objectName()} {button.text()}".lower()
    if any(k in label for k in ("cancel", "delete", "remove", "reject", "clear", "dismiss", "close", "✕")):
        return "crimson"
    if any(k in label for k in ("✨", "📸", "ai ", "ollama", "classify", "scan", "explain", "semantic", "scrub")):
        return "prism"
    if any(k in label for k in ("save", "apply", "ok", "accept", "import", "export", "insert", "replace", "connect", "sign in")):
        return "aurora"
    if any(k in label for k in ("copy", "test", "index", "print", "preview", "send")):
        return "emerald"
    return "indigo"


class CyberColorChangingButtonEffect(QObject):
    """Animated gradient color-changing button painter with hover transition and click ripple."""

    def __init__(
        self,
        button: QAbstractButton,
        clock: CyberNeonClock,
        *,
        family: Optional[str] = None,
        phase_offset: float = 0.0,
    ) -> None:
        super().__init__(button)
        self._button = button
        self._clock = clock
        self._family = family or _infer_button_family(button)
        self._phase_offset = float(phase_offset)
        self._hover_t: float = 0.0
        self._click_t: float = 0.0
        self._animated_text_gradient: bool = False
        self._theme_mode: str = "dark"
        self._click_origin = QPointF(button.width() * 0.5, button.height() * 0.5)
        self._pressed_recently = False

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_step)

        self._click_anim = QVariantAnimation(self)
        self._click_anim.setStartValue(0.0)
        self._click_anim.setEndValue(1.0)
        self._click_anim.setDuration(360)
        self._click_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._click_anim.valueChanged.connect(self._on_click_step)
        self._click_anim.finished.connect(self._on_click_finished)

        button.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)

        # Ensure crisp white label and comfortable padding for push buttons
        if isinstance(button, QPushButton):
            pal = button.palette()
            pal.setColor(QPalette.ColorRole.ButtonText, QColor("#ffffff"))
            button.setPalette(pal)
            if not button.styleSheet():
                button.setStyleSheet(
                    "QPushButton { color: #ffffff; font-weight: 700; padding: 6px 14px; border-radius: 7px; border: 1px solid transparent; background: transparent; }"
                    "QPushButton:disabled { color: #64748b; }"
                )
        else:
            # QToolButton keeps native tool rendering + receives translucent prism overlay
            self._tool_overlay = _ToolButtonPrismOverlay(button, self)

        button.installEventFilter(self)
        button.clicked.connect(self._on_button_clicked)
        self._clock.tick.connect(self._on_tick)

    @property
    def hover_progress(self) -> float:
        return self._hover_t

    @property
    def click_progress(self) -> float:
        return self._click_t

    def set_animated_text_gradient(self, enabled: bool) -> None:
        self._animated_text_gradient = bool(enabled)
        self._repaint_target()

    def set_theme_mode(self, theme_mode: str) -> None:
        self._theme_mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._repaint_target()

    def sample_fill_colors(self, phase: Optional[float] = None) -> tuple[QColor, QColor, QColor]:
        """Returns the live 3-stop animated gradient colors for this button (testable hook)."""
        p = self._clock.phase if phase is None else float(phase)
        anchor, span = _BUTTON_FAMILY_ANCHORS.get(self._family, _BUTTON_FAMILY_ANCHORS["indigo"])
        drift = 0.16 * math.sin((p + self._phase_offset) * math.tau)
        base_p = (anchor + drift) % 1.0
        c0 = sample_chromodynamic_color(base_p, 255)
        c1 = sample_chromodynamic_color(base_p + span * 0.55, 255)
        c2 = sample_chromodynamic_color(base_p + span, 255)

        # Blend with rich deep jewel tone so #ffffff text always passes high-contrast legibility
        lift = 0.44 + 0.24 * self._hover_t
        if self._button.isDown() or self._button.isChecked():
            lift = min(0.80, lift + 0.14)

        def _jewel(c: QColor, dark_bias: int = 18) -> QColor:
            return QColor(
                min(245, int(dark_bias + c.red() * lift)),
                min(245, int(dark_bias + c.green() * lift)),
                min(250, int(dark_bias + 10 + c.blue() * lift)),
                238,
            )

        return _jewel(c0, 20), _jewel(c1, 14), _jewel(c2, 22)

    def trigger_click_effect(self, origin: Optional[QPointF] = None) -> None:
        self._click_origin = (
            QPointF(origin)
            if origin is not None
            else QPointF(self._button.width() * 0.5, self._button.height() * 0.5)
        )
        self._click_anim.stop()
        self._click_t = 0.02
        self._click_anim.start()
        self._repaint_target()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(float(target))
        self._hover_anim.start()

    def _on_hover_step(self, val: object) -> None:
        self._hover_t = max(0.0, min(1.0, float(val)))
        self._repaint_target()

    def _on_click_step(self, val: object) -> None:
        self._click_t = max(0.0, min(1.0, float(val)))
        self._repaint_target()

    def _on_click_finished(self) -> None:
        self._click_t = 0.0
        self._repaint_target()

    def _on_button_clicked(self) -> None:
        if self._pressed_recently:
            self._pressed_recently = False
            return
        self.trigger_click_effect(None)

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._button.isVisible():
                self._repaint_target()
        except RuntimeError:
            pass

    def _repaint_target(self) -> None:
        try:
            self._button.update()
            tool_ov = getattr(self, "_tool_overlay", None)
            if tool_ov is not None:
                tool_ov.update()
        except RuntimeError:
            pass

    def paint_click_sweep(self, painter: QPainter, rect: QRectF, radius: float = 7.0) -> None:
        p = self._click_t
        if p <= 0.0 or p >= 1.0:
            return
        w, h = rect.width(), rect.height()
        if w <= 2.0 or h <= 2.0:
            return

        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip)

        fade = math.sin(p * math.pi)
        phase = (self._clock.phase + self._phase_offset) % 1.0

        # Diagonal glossy prismatic sweep
        sweep_x = rect.left() - w * 0.45 + p * (w * 2.0)
        band = max(18.0, w * 0.40)
        sweep = QLinearGradient(sweep_x - band, rect.top(), sweep_x + band, rect.bottom())
        sweep.setColorAt(0.0, QColor(255, 255, 255, 0))
        sweep.setColorAt(0.28, sample_chromodynamic_color(phase + p * 0.5, int(175 * fade)))
        sweep.setColorAt(0.50, QColor(255, 255, 255, int(230 * fade)))
        sweep.setColorAt(0.72, sample_chromodynamic_color(phase + 0.35 + p * 0.5, int(175 * fade)))
        sweep.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(rect, QBrush(sweep))

        # Expanding starburst click ripple
        max_r = math.hypot(w, h) * 0.85
        rip_r = max(3.0, p * max_r)
        ring_col = sample_chromodynamic_color(phase + 0.22 + p * 0.7, int(235 * (1.0 - p)))
        painter.setPen(QPen(ring_col, 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(self._click_origin, rip_r, rip_r)

        if p < 0.45:
            spark_alpha = int(225 * (1.0 - p / 0.45))
            spark_r = max(8.0, rip_r * 0.6)
            spark = QRadialGradient(self._click_origin, spark_r)
            spark.setColorAt(0.0, QColor(255, 255, 255, spark_alpha))
            spark.setColorAt(0.55, sample_chromodynamic_color(phase + 0.5, int(spark_alpha * 0.65)))
            spark.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(spark))
            painter.drawEllipse(self._click_origin, spark_r, spark_r)

        painter.restore()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._button:
            etype = event.type()
            if etype in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
                if self._button.isEnabled():
                    self._animate_hover(1.0)
            elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                self._animate_hover(0.0)
            elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton and self._button.isEnabled():
                    self._pressed_recently = True
                    pos = event.position() if hasattr(event, "position") else QPointF(event.pos())
                    self.trigger_click_effect(pos)
            elif etype == QEvent.Type.Resize:
                tool_ov = getattr(self, "_tool_overlay", None)
                if tool_ov is not None:
                    tool_ov.setGeometry(self._button.rect())
            elif etype == QEvent.Type.Paint and isinstance(self._button, QPushButton):
                self._paint_push_button(self._button)
                return True
        return super().eventFilter(watched, event)

    def _paint_push_button(self, btn: QPushButton) -> None:
        rect = QRectF(btn.rect()).adjusted(1.2, 1.2, -1.2, -1.2)
        if rect.width() <= 3.0 or rect.height() <= 3.0:
            return
        radius = 7.0
        painter = QPainter(btn)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        if not btn.isEnabled():
            painter.fillPath(path, QColor(18, 22, 46, 185))
            painter.setPen(QPen(QColor(71, 85, 105, 130), 1.2))
            painter.drawPath(path)
        else:
            c0, c1, c2 = self.sample_fill_colors()
            fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
            fill.setColorAt(0.0, c0)
            fill.setColorAt(0.52, c1)
            fill.setColorAt(1.0, c2)
            painter.fillPath(path, QBrush(fill))

            # Top glossy glass specular cap (intensifies smoothly on hover)
            cap_rect = QRectF(rect.left() + 1.0, rect.top() + 1.0, rect.width() - 2.0, rect.height() * 0.46)
            cap_path = QPainterPath()
            cap_path.addRoundedRect(cap_rect, max(2.0, radius - 1.0), max(2.0, radius - 1.0))
            cap_grad = QLinearGradient(cap_rect.topLeft(), cap_rect.bottomLeft())
            cap_grad.setColorAt(0.0, QColor(255, 255, 255, int(34 + 38 * self._hover_t)))
            cap_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillPath(cap_path, QBrush(cap_grad))

            # Shiny rotating multicolor neon border around button
            phase = (self._clock.phase + self._phase_offset) % 1.0
            _paint_shiny_multicolor_border(
                painter,
                rect,
                phase,
                radius=radius,
                tube_width=1.4 + 0.8 * self._hover_t,
                bloom_width=2.4 + 2.6 * self._hover_t,
                bloom_opacity=0.22 + 0.34 * self._hover_t,
                tube_opacity=0.88 + 0.12 * self._hover_t,
                specular=True,
                corner_ticks=False,
            )

        # Native Qt label + icon drawing (or animated gradient letters when opted in)
        opt = QStyleOptionButton()
        btn.initStyleOption(opt)
        if btn.isDown():
            opt.rect = opt.rect.translated(0, 1)
        if self._animated_text_gradient and self._clock.is_enabled and btn.isEnabled() and btn.text():
            label_rect = btn.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, opt, btn)
            if not opt.icon.isNull():
                opt.text = ""
                btn.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel, opt, painter, btn)
            painter.setFont(btn.font())
            phase = (self._clock.phase + self._phase_offset) % 1.0
            _paint_animated_gradient_text(
                painter,
                QRectF(label_rect),
                btn.text().replace("&&", "&"),
                phase,
                int(Qt.AlignmentFlag.AlignCenter),
                theme_mode="dark",
                enabled=True,
                shadow=True,
            )
        else:
            opt.palette.setColor(
                QPalette.ColorRole.ButtonText,
                QColor("#ffffff") if btn.isEnabled() else QColor("#64748b"),
            )
            btn.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel, opt, painter, btn)

        # Click sweep & ripple over top
        self.paint_click_sweep(painter, rect, radius=radius)
        painter.end()


class _ToolButtonPrismOverlay(QWidget):
    """Mouse-transparent animated gradient tint, neon border, and click sweep for QToolButtons."""

    def __init__(self, button: QAbstractButton, fx: CyberColorChangingButtonEffect) -> None:
        super().__init__(button)
        self._button = button
        self._fx = fx
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(button.rect())
        self.show()
        self.raise_()

    def paintEvent(self, _event: QPaintEvent) -> None:
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if rect.width() <= 3.0 or rect.height() <= 3.0 or not self._button.isEnabled():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c0, c1, c2 = self._fx.sample_fill_colors()
        wash_alpha = int(32 + 44 * self._fx.hover_progress)
        wash = QLinearGradient(rect.topLeft(), rect.bottomRight())
        wash.setColorAt(0.0, QColor(c0.red(), c0.green(), c0.blue(), wash_alpha))
        wash.setColorAt(0.5, QColor(c1.red(), c1.green(), c1.blue(), wash_alpha))
        wash.setColorAt(1.0, QColor(c2.red(), c2.green(), c2.blue(), wash_alpha))
        path = QPainterPath()
        path.addRoundedRect(rect, 6.0, 6.0)
        painter.fillPath(path, QBrush(wash))

        phase = (self._fx._clock.phase + self._fx._phase_offset) % 1.0
        _paint_shiny_multicolor_border(
            painter,
            rect,
            phase,
            radius=6.0,
            tube_width=1.35 + 0.7 * self._fx.hover_progress,
            bloom_width=2.0 + 2.2 * self._fx.hover_progress,
            bloom_opacity=0.20 + 0.30 * self._fx.hover_progress,
            tube_opacity=0.86 + 0.14 * self._fx.hover_progress,
            specular=True,
        )
        self._fx.paint_click_sweep(painter, rect, radius=6.0)
        painter.end()


class _ShinyOverlayWidget(QWidget):
    """Mouse-transparent shiny animated multicolor frame for color boxes or cards."""

    def __init__(
        self,
        target: QWidget,
        clock: CyberNeonClock,
        *,
        radius: float = 8.0,
        phase_offset: float = 0.0,
        is_color_box: bool = False,
        corner_ticks: bool = False,
    ) -> None:
        super().__init__(target)
        self._target = target
        self._clock = clock
        self._radius = float(radius)
        self._phase_offset = float(phase_offset)
        self._is_color_box = bool(is_color_box)
        self._corner_ticks = bool(corner_ticks)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(target.rect())
        self.show()
        self.raise_()

    def paintEvent(self, _event: QPaintEvent) -> None:
        inset = 1.0 if self._is_color_box else 1.2
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        if rect.width() <= 3.0 or rect.height() <= 3.0:
            return
        pill_rect = QRectF()
        pill_radius = 0.0
        if isinstance(self._target, QGroupBox) and self._target.title().strip():
            _text_rect, pill_rect, pill_radius = _groupbox_title_geometry(self._target)
            if pill_rect.isValid() and pill_rect.width() > 4.0 and pill_rect.height() > 4.0:
                top_y = max(inset + 7.0, pill_rect.center().y())
                rect = QRectF(
                    inset,
                    top_y,
                    float(self.width()) - 2.0 * inset,
                    float(self.height()) - top_y - inset,
                )
            else:
                rect = rect.adjusted(0.0, 7.0, 0.0, 0.0)
                pill_rect = QRectF()
        if rect.width() <= 3.0 or rect.height() <= 3.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        phase = (self._clock.phase + self._phase_offset) % 1.0

        if self._is_color_box:
            # Polished glass gem highlight across top-left of the color box
            gem = QPainterPath()
            gem.addRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -rect.height() * 0.45), max(2.0, self._radius - 1.5), max(2.0, self._radius - 1.5))
            gem_grad = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.center().y()))
            gem_grad.setColorAt(0.0, QColor(255, 255, 255, 85))
            gem_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillPath(gem, QBrush(gem_grad))

        if pill_rect.isValid():
            outer_clip = QPainterPath()
            outer_clip.addRect(QRectF(self.rect()))
            pill_cutout = QPainterPath()
            pill_cutout.addRoundedRect(pill_rect, pill_radius, pill_radius)
            painter.save()
            painter.setClipPath(outer_clip.subtracted(pill_cutout))
            _paint_shiny_multicolor_border(
                painter,
                rect,
                phase,
                radius=self._radius,
                tube_width=2.1 if self._is_color_box else 1.55,
                bloom_width=4.4 if self._is_color_box else 3.4,
                bloom_opacity=0.44 if self._is_color_box else 0.24,
                tube_opacity=0.98 if self._is_color_box else 0.85,
                specular=True,
                corner_ticks=self._corner_ticks,
            )
            painter.restore()
            _paint_shiny_multicolor_border(
                painter,
                pill_rect,
                phase,
                radius=pill_radius,
                tube_width=1.45,
                bloom_width=2.8,
                bloom_opacity=0.28,
                tube_opacity=0.94,
                specular=True,
                corner_ticks=False,
            )
        else:
            _paint_shiny_multicolor_border(
                painter,
                rect,
                phase,
                radius=self._radius,
                tube_width=2.1 if self._is_color_box else 1.55,
                bloom_width=4.4 if self._is_color_box else 3.4,
                bloom_opacity=0.44 if self._is_color_box else 0.24,
                tube_opacity=0.98 if self._is_color_box else 0.85,
                specular=True,
                corner_ticks=self._corner_ticks,
            )

        # Extra bright inner ring if a color swatch button is selected/checked
        if self._is_color_box:
            checked = (
                isinstance(self._target, QAbstractButton)
                and self._target.isCheckable()
                and self._target.isChecked()
            ) or bool(self._target.property("selectedSwatch"))
            if checked and rect.width() > 8.0 and rect.height() > 8.0:
                painter.setPen(QPen(QColor(255, 255, 255, 245), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(
                    rect.adjusted(2.2, 2.2, -2.2, -2.2),
                    max(2.0, self._radius - 2.0),
                    max(2.0, self._radius - 2.0),
                )

        painter.end()


class CyberShinyFrameAttachment(QObject):
    """Keeps a :class:`_ShinyOverlayWidget` aligned and animated over a color box or card."""

    def __init__(
        self,
        widget: QWidget,
        clock: CyberNeonClock,
        *,
        radius: float = 8.0,
        phase_offset: float = 0.0,
        is_color_box: bool = False,
        corner_ticks: bool = False,
    ) -> None:
        super().__init__(widget)
        self._widget = widget
        self._clock = clock
        self._overlay = _ShinyOverlayWidget(
            widget,
            clock,
            radius=radius,
            phase_offset=phase_offset,
            is_color_box=is_color_box,
            corner_ticks=corner_ticks,
        )
        widget.installEventFilter(self)
        self._clock.tick.connect(self._on_tick)

    @property
    def overlay(self) -> QWidget:
        return self._overlay

    def _on_tick(self, _phase: float) -> None:
        try:
            if self._widget.isVisible():
                self._overlay.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._widget and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.LayoutRequest,
        ):
            try:
                self._overlay.setGeometry(self._widget.rect())
                self._overlay.raise_()
            except RuntimeError:
                pass
        return super().eventFilter(watched, event)


def install_shiny_color_box_frame(
    widget: QWidget,
    clock: CyberNeonClock,
    *,
    radius: float = 7.0,
    phase_offset: float = 0.0,
) -> CyberShinyFrameAttachment:
    """Marks *widget* as a color box and attaches a shiny animated glowing multicolor frame."""
    widget.setProperty("cyberColorBox", True)
    existing = getattr(widget, "_cyber_shiny_frame", None)
    if isinstance(existing, CyberShinyFrameAttachment):
        return existing
    att = CyberShinyFrameAttachment(
        widget,
        clock,
        radius=radius,
        phase_offset=phase_offset,
        is_color_box=True,
        corner_ticks=False,
    )
    widget._cyber_shiny_frame = att  # type: ignore[attr-defined]
    if isinstance(widget, QAbstractButton) and getattr(widget, "_cyber_click_shine", None) is None:
        widget._cyber_click_shine = CyberClickShineEffect(widget)  # type: ignore[attr-defined]
    return att


def install_shiny_card_frame(
    widget: QWidget,
    clock: CyberNeonClock,
    *,
    radius: float = 9.0,
    phase_offset: float = 0.0,
    corner_ticks: bool = True,
) -> CyberShinyFrameAttachment:
    """Attaches a shiny animated glowing multicolor perimeter frame around an inner card/box."""
    existing = getattr(widget, "_cyber_shiny_frame", None)
    if isinstance(existing, CyberShinyFrameAttachment):
        return existing
    att = CyberShinyFrameAttachment(
        widget,
        clock,
        radius=radius,
        phase_offset=phase_offset,
        is_color_box=False,
        corner_ticks=corner_ticks,
    )
    widget._cyber_shiny_frame = att  # type: ignore[attr-defined]
    return att


class _PopupBackdropUnderlay(QWidget):
    """Z-bottom full-dialog underlay painting colorful animated backdrop + dynamic hover gradient."""

    def __init__(self, dialog: QWidget, painter_engine: ChromodynamicBackdropRipplePainter) -> None:
        super().__init__(dialog)
        self._engine = painter_engine
        self.setObjectName("cyberPopupBackdropUnderlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setGeometry(dialog.rect())
        self.lower()
        self.show()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        self._engine.paint_underlay(painter, self.rect())
        painter.end()


class _PopupTopFrameAndRippleOverlay(QWidget):
    """Z-top mouse-transparent overlay painting outer shiny multicolor frame + click ripples."""

    def __init__(
        self,
        dialog: QWidget,
        clock: CyberNeonClock,
        painter_engine: ChromodynamicBackdropRipplePainter,
    ) -> None:
        super().__init__(dialog)
        self._dialog = dialog
        self._clock = clock
        self._engine = painter_engine
        self.setObjectName("cyberPopupOuterFrameOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setGeometry(dialog.rect())
        self.show()
        self.raise_()

    def paintEvent(self, _event: QPaintEvent) -> None:
        w, h = self.width(), self.height()
        if w <= 4 or h <= 4:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Click ripples across the whole pop-up
        self._engine.paint_ripples(painter, self.rect())

        # 2. Outer shiny animated glowing multicolor pop-up frame
        radius = 0.0 if self._dialog.isMaximized() else 10.0
        frame_rect = QRectF(self.rect()).adjusted(1.6, 1.6, -1.6, -1.6)
        _paint_shiny_multicolor_border(
            painter,
            frame_rect,
            self._clock.phase,
            radius=radius,
            tube_width=2.3,
            bloom_width=6.0,
            bloom_opacity=0.40,
            tube_opacity=0.98,
            specular=True,
            corner_ticks=not self._dialog.isMaximized(),
        )
        painter.end()


class CyberPopupChromeController(QObject):
    """Master controller coordinating emoji title bar, backdrop, ripples, borders, buttons, and frames."""

    TITLE_BAR_HEIGHT: int = 36
    DIVIDER_HEIGHT: int = 4
    CHROME_TOP_RESERVE: int = 42

    def __init__(
        self,
        dialog: QDialog,
        *,
        title: Optional[str] = None,
        icon: str = "",
        resizable: bool = True,
        show_min_max: bool = True,
        use_underlay: bool = True,
        independent_window: bool = False,
    ) -> None:
        super().__init__(dialog)
        self._dialog = dialog
        self._resizable = bool(resizable)
        self._tracked_widgets: set[int] = set()
        self.resize_filter: Optional[PopupFramelessResizeFilter] = None
        self.underlay: Optional[_PopupBackdropUnderlay] = None
        self.top_overlay: Optional[_PopupTopFrameAndRippleOverlay] = None

        # Reuse existing CyberNeonClock if dialog already created one (e.g., ResizeImageDialog)
        existing_clock = getattr(dialog, "_cyber_clock", None)
        if isinstance(existing_clock, CyberNeonClock):
            self.clock = existing_clock
        else:
            self.clock = CyberNeonClock(dialog, interval_ms=45, cycle_ms=3400)
            dialog._cyber_clock = self.clock  # type: ignore[attr-defined]

        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self._theme_mode = get_global_visual_effects_config().theme_mode
        self.backdrop_engine = ChromodynamicBackdropRipplePainter(theme_mode=self._theme_mode)

        # 1. Frameless window flags (true independent Window or standard Dialog modality)
        was_visible = dialog.isVisible()
        if independent_window:
            flags = (
                (dialog.windowFlags() & ~Qt.WindowType.WindowType_Mask)
                | Qt.WindowType.Window
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowMinMaxButtonsHint
                | Qt.WindowType.WindowSystemMenuHint
            )
        else:
            flags = dialog.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog
        dialog.setWindowFlags(flags)

        # 2. Layer translucent cyber-glass stylesheet without breaking custom object selectors
        self._base_user_qss = dialog.styleSheet() or ""
        self._apply_translucent_dialog_qss(dialog, theme_mode=self._theme_mode)

        # 3. Underlay (animated aurora + dynamic hover gradient)
        self.underlay: Optional[_PopupBackdropUnderlay] = (
            _PopupBackdropUnderlay(dialog, self.backdrop_engine) if use_underlay else None
        )

        # 4. Emoji CustomTitleBar + glowing rainbow laser divider
        raw_title = (title if title is not None else dialog.windowTitle()).strip() or "T-Notes"
        if icon and not self._starts_with_symbol_or_emoji(raw_title):
            resolved_title = f"{icon} {raw_title}"
        else:
            resolved_title = raw_title

        self.title_bar = CustomTitleBar(parent=dialog, title=resolved_title, target_window=dialog)
        self.title_bar.btn_close.setToolTip("Close (Esc)")
        if not show_min_max:
            self.title_bar.btn_minimize.hide()
            self.title_bar.btn_maximize.hide()
        if not resizable:
            self.title_bar.btn_maximize.setEnabled(False)

        # Animated rainbow gradient text on the pop-up title bar + click shine on emoji buttons
        install_animated_gradient_text(self.title_bar.title_label, self.clock, phase_offset=0.0)
        for tbtn in (self.title_bar.btn_minimize, self.title_bar.btn_maximize, self.title_bar.btn_close):
            if getattr(tbtn, "_cyber_click_shine", None) is None:
                tbtn._cyber_click_shine = CyberClickShineEffect(tbtn)  # type: ignore[attr-defined]

        dialog.windowTitleChanged.connect(self._on_window_title_changed)
        self._icon_prefix = icon

        self.title_divider = CyberNeonLine(self.clock, Qt.Orientation.Horizontal, thickness=2, phase_offset=0.15, parent=dialog)

        # Reserve top space in dialog layout so content sits cleanly beneath the emoji title bar
        self._reserve_top_chrome_space(dialog)

        # 5. Top outer shiny multicolor pop-up frame + click ripple overlay
        self.top_overlay = _PopupTopFrameAndRippleOverlay(dialog, self.clock, self.backdrop_engine)

        # 6. Modal-safe 8-edge resize filter
        self.resize_filter: Optional[PopupFramelessResizeFilter] = (
            PopupFramelessResizeFilter(dialog) if resizable else None
        )

        # 7. Decorate all child headers, inputs, buttons, cards, and color boxes
        self.refresh_controls()
        self._sync_chrome_geometry()

        dialog.setMouseTracking(True)
        dialog.installEventFilter(self)
        self.clock.tick.connect(self._on_clock_tick)

        if was_visible:
            dialog.show()

    @staticmethod
    def _starts_with_symbol_or_emoji(text: str) -> bool:
        if not text:
            return False
        ch = text[0]
        return ord(ch) > 0x2000

    def _on_window_title_changed(self, new_title: str) -> None:
        cleaned = (new_title or "").strip() or "T-Notes"
        if self._icon_prefix and not self._starts_with_symbol_or_emoji(cleaned):
            cleaned = f"{self._icon_prefix} {cleaned}"
        self.title_bar.set_title(cleaned)
        self.title_bar.title_label.update()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles pop-up chrome, title bar, backdrop painter, and base QSS for 'dark' or 'light'."""
        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        self.backdrop_engine.theme_mode = mode
        self.title_bar.apply_theme(mode)
        self._apply_translucent_dialog_qss(self._dialog, theme_mode=mode, raw_override=getattr(self, "_base_user_qss", ""))
        for w in [self._dialog] + self._dialog.findChildren(QWidget):
            for attr in (
                "_cyber_text_grad_fx",
                "_cyber_group_text_fx",
                "_cyber_toggle_text_fx",
                "_cyber_combo_text_fx",
                "_cyber_input_text_fx",
                "_cyber_color_btn_fx",
            ):
                fx = getattr(w, attr, None)
                if fx is not None and hasattr(fx, "set_theme_mode"):
                    fx.set_theme_mode(mode)
        if self.underlay is not None:
            self.underlay.update()
        if self.top_overlay is not None:
            self.top_overlay.update()

    @staticmethod
    def _apply_translucent_dialog_qss(
        dialog: QDialog,
        *,
        theme_mode: str = "dark",
        raw_override: Optional[str] = None,
    ) -> None:
        from src.ui.styles.theme_qss import build_popup_chrome_base_qss

        existing = dialog.styleSheet() or "" if raw_override is None else raw_override
        base_qss = build_popup_chrome_base_qss(theme_mode)
        is_light = str(theme_mode).strip().lower() == "light"
        if is_light:
            override = (
                "\nQDialog { background: transparent; background-color: transparent; }\n"
                "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }\n"
            )
            dialog.setStyleSheet(base_qss + "\n" + override)
            return
        # Soften solid opaque dark panel hexes into rich translucent dark cyber-glass so
        # the animated aurora ribbons and mouse-hover dynamic gradient glow through panels.
        glass_replacements = (
            ("#0b0f19", "rgba(9, 13, 30, 0.72)"),
            ("#0d1117", "rgba(10, 14, 32, 0.72)"),
            ("#0e111a", "rgba(11, 15, 34, 0.70)"),
            ("#0f172a", "rgba(12, 18, 40, 0.72)"),
            ("#111827", "rgba(14, 20, 44, 0.72)"),
            ("#131826", "rgba(15, 20, 46, 0.72)"),
            ("#161b2a", "rgba(17, 23, 50, 0.74)"),
            ("#1a1f33", "rgba(20, 26, 56, 0.74)"),
            ("#1e293b", "rgba(22, 32, 62, 0.72)"),
        )
        tuned = existing
        for solid_hex, glass_rgba in glass_replacements:
            tuned = tuned.replace(solid_hex, glass_rgba).replace(solid_hex.upper(), glass_rgba)
        override = (
            "\nQDialog { background: transparent; background-color: transparent; }\n"
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }\n"
        )
        dialog.setStyleSheet(base_qss + "\n" + tuned + override)

    def _reserve_top_chrome_space(self, dialog: QDialog) -> None:
        layout = dialog.layout()
        if layout is not None:
            m = layout.contentsMargins()
            layout.setContentsMargins(
                max(10, m.left()),
                m.top() + self.CHROME_TOP_RESERVE,
                max(10, m.right()),
                0 if m.bottom() == 0 else max(10, m.bottom()),
            )
        if not dialog.isMaximized():
            if dialog.testAttribute(Qt.WidgetAttribute.WA_Resized):
                curr_h = dialog.height()
                curr_w = dialog.width()
                if curr_h > 0 and curr_w > 0:
                    dialog.resize(curr_w, curr_h + self.CHROME_TOP_RESERVE)
            min_h = dialog.minimumHeight()
            if min_h > 0:
                dialog.setMinimumHeight(min_h + self.CHROME_TOP_RESERVE)

    def _sync_chrome_geometry(self) -> None:
        w, h = self._dialog.width(), self._dialog.height()
        if self.underlay is not None:
            self.underlay.setGeometry(0, 0, w, h)
            self.underlay.lower()

        inset = 2 if not self._dialog.isMaximized() else 0
        bar_w = max(40, w - inset * 2)
        self.title_bar.setGeometry(inset, inset, bar_w, self.TITLE_BAR_HEIGHT)
        self.title_divider.setGeometry(inset, inset + self.TITLE_BAR_HEIGHT, bar_w, self.DIVIDER_HEIGHT)
        self.title_bar.sync_window_state(self._dialog.isMaximized())
        self.title_bar.raise_()
        self.title_divider.raise_()

        self.top_overlay.setGeometry(0, 0, w, h)
        self.top_overlay.raise_()

    def refresh_controls(self) -> None:
        """Idempotently upgrades newly added inputs, buttons, headers, cards, and color boxes."""
        internal_roots = {
            id(w)
            for w in (self.underlay, self.top_overlay, self.title_bar, self.title_divider)
            if w is not None
        }

        all_widgets = self._dialog.findChildren(QWidget)

        # 1. Track mouse hover & click ripples across dialog chrome
        self._install_pointer_tracking([self._dialog] + all_widgets)

        # 2. Animated gradient header/section QLabels
        header_idx = 0
        for lbl in self._dialog.findChildren(QLabel):
            if self.title_bar.isAncestorOf(lbl) or bool(lbl.property("cyberColorBox")):
                continue
            if self._should_animate_header_label(lbl):
                install_animated_gradient_text(lbl, self.clock, phase_offset=(0.12 + header_idx * 0.17) % 1.0)
                header_idx += 1

        # 3. Dynamic neon borders on inputs, combos, spinboxes, lists, and tables
        input_types = (
            QLineEdit,
            QPlainTextEdit,
            QTextEdit,
            QAbstractSpinBox,
            QComboBox,
            QAbstractItemView,
        )
        border_idx = 0
        for w in all_widgets:
            if id(w) in internal_roots or self.title_bar.isAncestorOf(w):
                continue
            if not isinstance(w, input_types):
                continue
            parent = w.parentWidget()
            if isinstance(w, QLineEdit) and isinstance(parent, (QAbstractSpinBox, QComboBox)):
                continue
            # Skip internal QComboBox dropdown popup list views
            if isinstance(w, QAbstractItemView) and isinstance(parent, QComboBox):
                continue
            # Skip widgets that already have image_editor_cyber_fx halo
            if getattr(w, "_cyber_input_halo", None) is not None or getattr(w, "_cyber_dynamic_border", None) is not None:
                continue
            w._cyber_dynamic_border = CyberDynamicNeonBorder(  # type: ignore[attr-defined]
                w,
                self.clock,
                phase_offset=(border_idx * 0.14) % 1.0,
                radius=7.0,
            )
            border_idx += 1

        # 4. Shiny animated glowing multicolor frames on color boxes, group boxes, tabs & cards
        card_idx = 0
        for w in all_widgets:
            if id(w) in internal_roots or self.title_bar.isAncestorOf(w):
                continue
            if self._is_color_box_widget(w):
                install_shiny_color_box_frame(w, self.clock, radius=7.0, phase_offset=(card_idx * 0.13) % 1.0)
                card_idx += 1
            elif self._is_card_container_widget(w):
                install_shiny_card_frame(
                    w,
                    self.clock,
                    radius=9.0,
                    phase_offset=(card_idx * 0.19) % 1.0,
                    corner_ticks=isinstance(w, (QGroupBox, QTabWidget)),
                )
                card_idx += 1

        # 5. Gradient color-changing buttons with hover transition & click ripple
        btn_idx = 0
        for btn in self._dialog.findChildren(QAbstractButton):
            if self.title_bar.isAncestorOf(btn):
                continue
            if not isinstance(btn, (QPushButton, QToolButton)):
                continue
            if bool(btn.property("cyberColorBox")):
                continue
            if bool(btn.property("cyberSkipColorButton")):
                continue
            if getattr(btn, "_cyber_color_btn_fx", None) is not None:
                continue
            btn._cyber_color_btn_fx = CyberColorChangingButtonEffect(  # type: ignore[attr-defined]
                btn,
                self.clock,
                phase_offset=(btn_idx * 0.15) % 1.0,
            )
            btn_idx += 1

    @staticmethod
    def _should_animate_header_label(lbl: QLabel) -> bool:
        if bool(lbl.property("cyberGradientText")):
            return True
        obj = lbl.objectName() or ""
        low_obj = obj.lower()
        if any(skip in low_obj for skip in ("status", "error", "hint", "badge", "count", "preview", "ollama")):
            return False
        if obj in {"HeaderTitle", "AiPreviewTitle", "lblCsvSection", "DialogSectionTitle"} or low_obj.startswith("hdr"):
            return True
        qss = (lbl.styleSheet() or "").lower()
        font: QFont = lbl.font()
        is_bold = font.bold() or "font-weight: 700" in qss or "font-weight: 800" in qss or "font-weight: bold" in qss
        is_heading_size = (
            font.pointSizeF() >= 11.0
            or any(sz in qss for sz in ("11pt", "11.5pt", "12pt", "13pt", "14pt", "15pt", "16px", "18px"))
        )
        text = lbl.text().strip()
        return bool(is_bold and is_heading_size and 2 <= len(text) <= 90)

    @staticmethod
    def _is_color_box_widget(w: QWidget) -> bool:
        if bool(w.property("cyberColorBox")):
            return True
        cls_name = w.metaObject().className()
        # Internal Qt non-native QColorDialog swatch / preview widgets
        if cls_name in ("QColorShowLabel", "QWellArray", "QColorLuminancePicker"):
            return True
        # Small square color swatch buttons (e.g., 16..34 px palette swatches with empty text)
        if isinstance(w, (QToolButton, QPushButton)) and not w.text().strip() and w.icon().isNull():
            sz = w.size()
            min_sz = w.minimumSize()
            max_sz = w.maximumSize()
            for cand in (sz, min_sz, max_sz):
                if 14 <= cand.width() <= 38 and 14 <= cand.height() <= 38:
                    qss = (w.styleSheet() or "").lower()
                    if "background" in qss or "#" in (w.toolTip() or ""):
                        return True
        return False

    @staticmethod
    def _is_card_container_widget(w: QWidget) -> bool:
        if bool(w.property("cyberShinyCard")):
            return True
        if isinstance(w, (QGroupBox, QTabWidget)):
            return True
        if isinstance(w, QFrame) and not isinstance(
            w, (QLabel, QAbstractItemView, QTextEdit, QPlainTextEdit, QAbstractSpinBox)
        ):
            obj = (w.objectName() or "").lower()
            if any(
                token in obj
                for token in (
                    "card",
                    "panel",
                    "strip",
                    "badge",
                    "banner",
                    "callout",
                    "previewframe",
                    "airesult",
                    "statusbox",
                )
            ):
                return True
        return False

    def _install_pointer_tracking(self, widgets: Iterable[QWidget]) -> None:
        for w in widgets:
            if w is None:
                continue
            # Do not intercept drawing canvas mouse strokes in ResizeImageDialog
            if w.metaObject().className() == "ImageAnnotationCanvas":
                continue
            wid = id(w)
            if wid in self._tracked_widgets:
                continue
            self._tracked_widgets.add(wid)
            try:
                w.setMouseTracking(True)
                w.installEventFilter(self)
            except RuntimeError:
                pass

    def _on_clock_tick(self, phase: float) -> None:
        try:
            if not self._dialog.isVisible():
                return
            self.backdrop_engine.sync_phase(phase)
            if self.underlay is not None:
                self.underlay.update()
            self.top_overlay.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        try:
            rf = getattr(self, "resize_filter", None)
            if rf is not None and rf.handle_event(watched, event):
                return True

            dlg = getattr(self, "_dialog", None)
            if dlg is None:
                return False

            etype = event.type()
            if watched is dlg:
                if etype in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.WindowStateChange):
                    self._sync_chrome_geometry()
                elif etype == QEvent.Type.ChildAdded:
                    # Keep underlay at bottom and outer frame/ripple overlay on top
                    self._sync_chrome_geometry()
                elif etype == QEvent.Type.Leave:
                    self.backdrop_engine.clear_cursor()
                    if self.underlay is not None:
                        self.underlay.update()
                elif etype in (QEvent.Type.Hide, QEvent.Type.Close):
                    self.clock.stop()

            if isinstance(watched, QWidget) and self.top_overlay is not None and self.clock.is_enabled:
                if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                    local_pt = event.position() if hasattr(event, "position") else QPointF(event.pos())
                    mapped = watched.mapTo(dlg, local_pt.toPoint())
                    self.backdrop_engine.set_cursor_pos(QPointF(mapped))
                    if self.underlay is not None and dlg.isVisible():
                        self.underlay.update()
                elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                    if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
                        local_pt = event.position() if hasattr(event, "position") else QPointF(event.pos())
                        mapped = watched.mapTo(dlg, local_pt.toPoint())
                        self.backdrop_engine.set_cursor_pos(QPointF(mapped))
                        self.backdrop_engine.spawn_ripple(QPointF(mapped))
                        self.top_overlay.raise_()
                        self.top_overlay.update()
        except RuntimeError:
            return False

        try:
            return super().eventFilter(watched, event)
        except RuntimeError:
            return False


def install_cyber_popup_chrome(
    dialog: QDialog,
    *,
    title: Optional[str] = None,
    icon: str = "",
    resizable: bool = True,
    show_min_max: bool = True,
    use_underlay: bool = True,
    independent_window: bool = False,
) -> CyberPopupChromeController:
    """Idempotently upgrades *dialog* with the full Cyber Neon Aurora pop-up chrome."""
    existing = getattr(dialog, "_cyber_popup_chrome", None)
    if isinstance(existing, CyberPopupChromeController):
        if title is not None:
            existing._on_window_title_changed(title)
        existing.refresh_controls()
        existing._sync_chrome_geometry()
        return existing

    controller = CyberPopupChromeController(
        dialog,
        title=title,
        icon=icon,
        resizable=resizable,
        show_min_max=show_min_max,
        use_underlay=use_underlay,
        independent_window=independent_window,
    )
    dialog._cyber_popup_chrome = controller  # type: ignore[attr-defined]
    return controller


def pick_cyber_color(
    initial: QColor | Qt.GlobalColor = Qt.GlobalColor.white,
    parent: Optional[QWidget] = None,
    title: str = "Select Color",
) -> QColor:
    """Opens a non-native Cyber Neon QColorDialog with shiny multicolor color boxes.

    Automatically delegates to ``QColorDialog.getColor`` if monkeypatched in unit tests.
    """
    if QColorDialog.getColor is not _ORIGINAL_QCOLORDIALOG_GETCOLOR:
        return QColorDialog.getColor(initial, parent, title)

    dlg = QColorDialog(QColor(initial), parent)
    dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
    clean_title = title if title.strip().startswith("🎨") else f"🎨 {title}"
    dlg.setWindowTitle(clean_title)
    install_cyber_popup_chrome(dlg, title=clean_title, resizable=True)
    if dlg.exec() == int(QDialog.DialogCode.Accepted):
        return dlg.selectedColor()
    return QColor()
