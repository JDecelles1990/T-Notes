"""Reusable Neon Aurora animated scrollbar for split panels and ticket lists."""

from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QTimer,
    QVariantAnimation,
    Property,
    Qt,
)
from PySide6.QtGui import QColor, QEnterEvent, QLinearGradient, QMouseEvent, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractScrollArea, QScrollBar, QStyle, QStyleOptionSlider, QWidget


class NeonAnimatedScrollBar(QScrollBar):
    """QScrollBar with hover/press thickness & glow animation plus active shimmer."""

    IDLE_THICKNESS = 5.0
    HOVER_THICKNESS = 8.5
    PRESS_THICKNESS = 10.0
    TRACK_EXTENT = 12
    IDLE_TIMEOUT_MS = 650

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Vertical,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover, True)

        self._hover_progress: float = 0.0
        self._shimmer_phase: float = 0.0
        self._hovered: bool = False
        self._pressed: bool = False
        self._scrolling: bool = False

        self._hover_anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._shimmer_anim = QVariantAnimation(self)
        self._shimmer_anim.setStartValue(0.0)
        self._shimmer_anim.setEndValue(1.0)
        self._shimmer_anim.setDuration(1400)
        self._shimmer_anim.setLoopCount(-1)
        self._shimmer_anim.valueChanged.connect(self._on_shimmer_step)

        self._scroll_idle_timer = QTimer(self)
        self._scroll_idle_timer.setSingleShot(True)
        self._scroll_idle_timer.setInterval(self.IDLE_TIMEOUT_MS)
        self._scroll_idle_timer.timeout.connect(self._on_scroll_idle)

        self.valueChanged.connect(self._on_value_changed)

    def getHoverProgress(self) -> float:
        return self._hover_progress

    def setHoverProgress(self, value: float) -> None:
        val = max(0.0, min(1.25, float(value)))
        if abs(self._hover_progress - val) > 1e-4:
            self._hover_progress = val
            self.update()

    hoverProgress = Property(float, getHoverProgress, setHoverProgress)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        if self.orientation() == Qt.Vertical:
            return QSize(self.TRACK_EXTENT, max(24, base.height()))
        return QSize(max(24, base.width()), self.TRACK_EXTENT)

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _sync_shimmer_state(self) -> None:
        want_shimmer = (
            self.isVisible()
            and self.minimum() < self.maximum()
            and (self._hovered or self._pressed or self._scrolling)
        )
        if want_shimmer:
            if self._shimmer_anim.state() != QVariantAnimation.Running:
                self._shimmer_anim.start()
        else:
            if self._shimmer_anim.state() == QVariantAnimation.Running:
                self._shimmer_anim.stop()

    def _on_shimmer_step(self, value: object) -> None:
        self._shimmer_phase = float(value) if value is not None else 0.0
        self.update()

    def _on_value_changed(self, _value: int) -> None:
        if not self.isVisible():
            return
        self._scrolling = True
        self._scroll_idle_timer.start()
        self._sync_shimmer_state()

    def _on_scroll_idle(self) -> None:
        self._scrolling = False
        self._sync_shimmer_state()
        self.update()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        if not self._pressed:
            self._animate_hover(1.0)
        self._sync_shimmer_state()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        if not self._pressed:
            self._animate_hover(0.0)
        self._sync_shimmer_state()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self._animate_hover(1.25)
            self._sync_shimmer_state()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = False
            self._hovered = self.rect().contains(event.pos())
            self._animate_hover(1.0 if self._hovered else 0.0)
            self._sync_shimmer_state()
        super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:
        self.stop_animations()
        super().hideEvent(event)

    def stop_animations(self) -> None:
        """Stops all animations and idle timers immediately so hidden/idle CPU stays near 0%."""
        self._hovered = False
        self._pressed = False
        self._scrolling = False
        self._scroll_idle_timer.stop()
        self._hover_anim.stop()
        self._shimmer_anim.stop()
        self._hover_progress = 0.0

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(self.rect())
        # Subtle dark glass track
        track_color = QColor(15, 23, 42, int(90 + 45 * min(1.0, self._hover_progress)))
        painter.fillRect(rect, track_color)

        if self.minimum() >= self.maximum():
            return

        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        handle_rect = self.style().subControlRect(
            QStyle.CC_ScrollBar, opt, QStyle.SC_ScrollBarSlider, self
        )
        if not handle_rect.isValid() or handle_rect.isEmpty():
            return

        t = max(0.0, min(1.0, self._hover_progress))
        press_extra = max(0.0, self._hover_progress - 1.0) * 4.0
        thickness = self.IDLE_THICKNESS + (self.HOVER_THICKNESS - self.IDLE_THICKNESS) * t + press_extra * (
            self.PRESS_THICKNESS - self.HOVER_THICKNESS
        )

        if self.orientation() == Qt.Vertical:
            w = min(float(rect.width()) - 2.0, thickness)
            x = rect.center().x() - w / 2.0
            thumb = QRectF(x, float(handle_rect.top()) + 1.0, w, max(14.0, float(handle_rect.height()) - 2.0))
        else:
            h = min(float(rect.height()) - 2.0, thickness)
            y = rect.center().y() - h / 2.0
            thumb = QRectF(float(handle_rect.left()) + 1.0, y, max(14.0, float(handle_rect.width()) - 2.0), h)

        radius = min(thumb.width(), thumb.height()) / 2.0
        path = QPainterPath()
        path.addRoundedRect(thumb, radius, radius)

        alpha = int(145 + 100 * min(1.0, self._hover_progress))
        c1 = QColor(56, 189, 248, alpha)    # Neon cyan
        c2 = QColor(168, 85, 247, alpha)    # Aurora purple
        c3 = QColor(52, 211, 153, alpha)    # Emerald accent

        shift = (self._shimmer_phase * 0.55) if self._shimmer_anim.state() == QVariantAnimation.Running else 0.0
        if self.orientation() == Qt.Vertical:
            grad = QLinearGradient(thumb.topLeft(), thumb.bottomLeft())
        else:
            grad = QLinearGradient(thumb.topLeft(), thumb.topRight())

        grad.setColorAt(0.0, c1)
        grad.setColorAt(min(0.92, max(0.08, 0.35 + shift * 0.5)), c2)
        grad.setColorAt(1.0, c3)

        # Subtle outer glow when hovered or pressed
        if self._hover_progress > 0.05:
            glow_rect = thumb.adjusted(-1.0, -1.0, 1.0, 1.0)
            glow_path = QPainterPath()
            glow_path.addRoundedRect(glow_rect, radius + 1.0, radius + 1.0)
            painter.fillPath(glow_path, QColor(56, 189, 248, int(55 * min(1.25, self._hover_progress))))

        painter.fillPath(path, grad)


def install_neon_scrollbars(
    area: QAbstractScrollArea,
    *,
    horizontal_policy: Qt.ScrollBarPolicy = Qt.ScrollBarAsNeeded,
    vertical_policy: Qt.ScrollBarPolicy = Qt.ScrollBarAsNeeded,
) -> Tuple[NeonAnimatedScrollBar, NeonAnimatedScrollBar]:
    """Installs NeonAnimatedScrollBar on both vertical and horizontal bars of a scroll area."""
    vbar = NeonAnimatedScrollBar(Qt.Vertical, area)
    hbar = NeonAnimatedScrollBar(Qt.Horizontal, area)
    area.setVerticalScrollBar(vbar)
    area.setHorizontalScrollBar(hbar)
    area.setVerticalScrollBarPolicy(vertical_policy)
    area.setHorizontalScrollBarPolicy(horizontal_policy)
    return vbar, hbar
