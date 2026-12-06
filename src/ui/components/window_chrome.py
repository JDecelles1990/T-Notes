"""Shared dark Cyber Neon Aurora window chrome, status pills, and frameless resize helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QWidget,
)

from src.core.paths import resource_path
from src.ui.components.glow_effect import pulse_widget_glow

_FALLBACK_DARK_QSS = (
    "QMainWindow { background-color: #0b101b; color: #e2e8f0; }\n"
    "QTextEdit { background-color: #0e1422; color: #e2e8f0; }\n"
)


class CompactLabel(QLabel):
    """QLabel whose minimumSizeHint width does not constrain narrow parent layouts."""

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())


def load_dark_theme_stylesheet() -> str:
    """Loads the Cyber Neon Aurora dark stylesheet (assets/styles/dark_theme.qss)."""
    qss_path: Path = resource_path("assets", "styles", "dark_theme.qss")
    if qss_path.exists():
        try:
            return qss_path.read_text(encoding="utf-8")
        except OSError:
            pass
    return _FALLBACK_DARK_QSS


class FramelessResizeFilter(QObject):
    """Edge hit-testing and native system resize helper for frameless QMainWindow instances."""

    def __init__(self, window: QMainWindow, border_width: int = 6) -> None:
        super().__init__(window)
        self._window = window
        self._border_width = border_width
        self._cursor_active = False

    def hit_test_edges(self, local_pos: QPoint) -> Qt.Edges:
        """Returns window resize edges hit by *local_pos*, or empty flags if interior/maximized."""
        if self._window.isMaximized():
            return Qt.Edges(0)
        m = self._border_width
        w = self._window.width()
        h = self._window.height()
        x = local_pos.x()
        y = local_pos.y()
        if x < 0 or y < 0 or x > w or y > h:
            return Qt.Edges(0)
        edges = Qt.Edges(0)
        if x <= m:
            edges |= Qt.LeftEdge
        elif x >= w - m:
            edges |= Qt.RightEdge
        if y <= m:
            edges |= Qt.TopEdge
        elif y >= h - m:
            edges |= Qt.BottomEdge
        return edges

    @staticmethod
    def cursor_for_edges(edges: Qt.Edges) -> Optional[Qt.CursorShape]:
        """Maps a combination of window edges to the appropriate resize cursor shape."""
        if edges in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            return Qt.SizeFDiagCursor
        if edges in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            return Qt.SizeBDiagCursor
        if edges in (Qt.LeftEdge, Qt.RightEdge):
            return Qt.SizeHorCursor
        if edges in (Qt.TopEdge, Qt.BottomEdge):
            return Qt.SizeVerCursor
        return None

    def handle_event(self, watched: object, event: QEvent) -> bool:
        """Updates resize cursors on border hover and starts native system resize on press."""
        if not isinstance(watched, QWidget) or watched.window() is not self._window:
            return False
        if (
            not self._window.isVisible()
            or self._window.isMaximized()
            or QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None
        ):
            if self._cursor_active:
                self._window.unsetCursor()
                self._cursor_active = False
            return False

        etype = event.type()
        if etype in (QEvent.MouseMove, QEvent.HoverMove):
            if hasattr(event, "buttons") and event.buttons() != Qt.NoButton:
                return False
            if hasattr(event, "globalPosition"):
                local_pos = self._window.mapFromGlobal(event.globalPosition().toPoint())
            else:
                return False
            edges = self.hit_test_edges(local_pos)
            cursor_shape = self.cursor_for_edges(edges)
            if cursor_shape is not None:
                self._window.setCursor(QCursor(cursor_shape))
                self._cursor_active = True
            elif self._cursor_active:
                self._window.unsetCursor()
                self._cursor_active = False
            return False

        if etype == QEvent.MouseButtonPress and hasattr(event, "button") and event.button() == Qt.LeftButton:
            if hasattr(event, "globalPosition"):
                local_pos = self._window.mapFromGlobal(event.globalPosition().toPoint())
                edges = self.hit_test_edges(local_pos)
                if edges != Qt.Edges(0):
                    wh = self._window.windowHandle()
                    if wh is not None and wh.startSystemResize(edges):
                        return True
        return False

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if event.type() in (QEvent.MouseMove, QEvent.HoverMove, QEvent.MouseButtonPress):
            if self.handle_event(watched, event):
                return True
        return super().eventFilter(watched, event)


def apply_save_status_pill_style(
    label: QLabel,
    text: str,
    is_saved: bool = True,
    *,
    pulse: bool = True,
) -> None:
    """Applies Neon Aurora Dark styling to a status bar save-state pill."""
    prev_text = label.text()
    if is_saved:
        label.setText("● Saved")
        label.setStyleSheet(
            "color: #4ade80; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            "background-color: rgba(16, 185, 129, 0.12); "
            "border: 1px solid rgba(74, 222, 128, 0.45); border-radius: 9px;"
        )
        if pulse and prev_text != "● Saved":
            pulse_widget_glow(label, "#22c55e", 650)
    elif "fail" in text.lower():
        label.setText(f"● {text}")
        label.setStyleSheet(
            "color: #fca5a5; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            "background-color: rgba(239, 68, 68, 0.16); "
            "border: 1px solid rgba(239, 68, 68, 0.65); border-radius: 9px;"
        )
        if pulse:
            pulse_widget_glow(label, "#ef4444", 750)
    else:
        label.setText("↻ Saving...")
        label.setStyleSheet(
            "color: #fde047; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            "background-color: rgba(234, 179, 8, 0.14); "
            "border: 1px solid rgba(250, 204, 21, 0.55); border-radius: 9px;"
        )


def format_telemetry_text(editor: Optional[object]) -> str:
    """Formats live word, line, checklist, and embedded image telemetry for the status pill."""
    if editor is None or not hasattr(editor, "get_document_telemetry"):
        return "📝 0w • 1L"
    stats = editor.get_document_telemetry()
    parts = [f"📝 {stats['words']}w • {stats['lines']}L"]
    if stats["checklist_total"] > 0:
        parts.append(f"☑ {stats['checklist_done']}/{stats['checklist_total']}")
    if stats["images"] > 0:
        parts.append(f"🖼️ {stats['images']}")
    return " • ".join(parts)


def format_active_ticket_text(ticket: Optional[dict]) -> str:
    """Formats the bottom status bar Active Ticket readout."""
    if not ticket:
        return ""
    t_num = ticket.get("ticket_number", "")
    client = ticket.get("client_name", "")
    title = ticket.get("title", "")
    return f"Active Ticket: #{t_num} | Client: {client or 'N/A'} | Subject: {title or 'N/A'}"


def build_status_bar_pills(
    status_bar: QStatusBar,
) -> tuple[QLabel, QLabel, QPushButton, CompactLabel]:
    """Creates and attaches the standard Neon Aurora save, telemetry, related, and active ticket pills."""
    lbl_save_status = QLabel("● Saved")
    apply_save_status_pill_style(lbl_save_status, "Saved", is_saved=True, pulse=False)
    status_bar.addWidget(lbl_save_status)

    lbl_telemetry = QLabel("📝 0w • 1L")
    lbl_telemetry.setToolTip("Live active note word, line, checklist, and embedded image metrics")
    lbl_telemetry.setStyleSheet(
        "color: #7dd3fc; font-weight: 600; padding: 2px 9px; margin-left: 6px; "
        "background-color: rgba(56, 189, 248, 0.12); "
        "border: 1px solid rgba(56, 189, 248, 0.40); border-radius: 9px;"
    )
    status_bar.addWidget(lbl_telemetry)

    btn_related_history = QPushButton("💡 0 Related")
    btn_related_history.setObjectName("btnSecondary")
    btn_related_history.setFlat(True)
    btn_related_history.setVisible(False)
    btn_related_history.setFocusPolicy(Qt.StrongFocus)
    btn_related_history.setAccessibleName("Open related past tickets")
    btn_related_history.setToolTip("Open related archived tickets in History Search")
    btn_related_history.setStyleSheet(
        "color: #fde047; font-weight: 600; padding: 2px 9px; margin-left: 6px; "
        "background-color: rgba(234, 179, 8, 0.14); "
        "border: 1px solid rgba(250, 204, 21, 0.45); border-radius: 9px;"
    )
    status_bar.addWidget(btn_related_history)

    lbl_active_info = CompactLabel("")
    lbl_active_info.setStyleSheet("color: #9cdcfe; padding-left: 14px;")
    status_bar.addWidget(lbl_active_info)

    return lbl_save_status, lbl_telemetry, btn_related_history, lbl_active_info
