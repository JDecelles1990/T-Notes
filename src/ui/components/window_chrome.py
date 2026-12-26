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


def load_theme_stylesheet(theme_mode: str = "dark") -> str:
    """Loads the active application stylesheet for 'dark' or 'light' mode."""
    from src.ui.styles.theme_qss import build_app_stylesheet

    return build_app_stylesheet(theme_mode)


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
    theme_mode: Optional[str] = None,
) -> None:
    """Applies theme-aware styling to a status bar save-state pill."""
    from src.core.theme_tokens import get_theme_tokens

    if theme_mode is None:
        try:
            from src.ui.components.neon_scrollbar import get_global_visual_effects_config

            theme_mode = get_global_visual_effects_config().theme_mode
        except Exception:
            theme_mode = "dark"
    t = get_theme_tokens(theme_mode)
    prev_text = label.text()
    if is_saved:
        label.setText("● Saved")
        label.setStyleSheet(
            f"color: {t.success_text}; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            f"background-color: {t.success_bg}; "
            f"border: 1px solid {t.success_border}; border-radius: 9px;"
        )
        if pulse and prev_text != "● Saved":
            pulse_widget_glow(label, t.success_text, 650)
    elif "fail" in text.lower():
        label.setText(f"● {text}")
        label.setStyleSheet(
            f"color: {t.error_text}; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            f"background-color: {t.error_bg}; "
            f"border: 1px solid {t.error_border}; border-radius: 9px;"
        )
        if pulse:
            pulse_widget_glow(label, t.error_text, 750)
    else:
        label.setText("↻ Saving...")
        label.setStyleSheet(
            f"color: {t.warning_text}; font-weight: bold; padding: 2px 9px; margin-left: 6px; "
            f"background-color: {t.warning_bg}; "
            f"border: 1px solid {t.warning_border}; border-radius: 9px;"
        )


def apply_status_bar_pills_theme(
    lbl_save_status: QLabel,
    lbl_telemetry: QLabel,
    btn_related_history: QPushButton,
    lbl_active_info: QLabel,
    theme_mode: str = "dark",
) -> None:
    """Restyles all bottom status bar pills for the active theme mode."""
    from src.core.theme_tokens import get_theme_tokens

    t = get_theme_tokens(theme_mode)
    save_txt = lbl_save_status.text()
    is_saved = "Saved" in save_txt
    apply_save_status_pill_style(
        lbl_save_status,
        save_txt.lstrip("● ").strip(),
        is_saved=is_saved,
        pulse=False,
        theme_mode=theme_mode,
    )
    lbl_telemetry.setStyleSheet(
        f"color: {t.info_text}; font-weight: 600; padding: 2px 9px; margin-left: 6px; "
        f"background-color: {t.info_bg}; "
        f"border: 1px solid {t.info_border}; border-radius: 9px;"
    )
    btn_related_history.setStyleSheet(
        f"color: {t.warning_text}; font-weight: 600; padding: 2px 9px; margin-left: 6px; "
        f"background-color: {t.warning_bg}; "
        f"border: 1px solid {t.warning_border}; border-radius: 9px;"
    )
    lbl_active_info.setStyleSheet(f"color: {t.text_heading}; padding-left: 14px;")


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
    status_bar.addWidget(lbl_active_info)
    try:
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        theme_mode = get_global_visual_effects_config().theme_mode
    except Exception:
        theme_mode = "dark"
    apply_status_bar_pills_theme(lbl_save_status, lbl_telemetry, btn_related_history, lbl_active_info, theme_mode)

    return lbl_save_status, lbl_telemetry, btn_related_history, lbl_active_info


def build_vip_badge_pill(status_bar: QStatusBar) -> QLabel:
    """Creates and attaches a subtle gold ⭐ VIP status-bar badge (hidden by default)."""
    lbl = QLabel("⭐ VIP")
    lbl.setObjectName("lblVipBadge")
    lbl.setToolTip("VIP requester on the active ticket")
    lbl.setStyleSheet(
        "color: #fde047; font-weight: 700; font-size: 8.5pt; "
        "padding: 1px 7px; margin-left: 6px; "
        "background-color: rgba(234, 179, 8, 0.18); "
        "border: 1px solid rgba(250, 204, 21, 0.65); border-radius: 8px;"
    )
    lbl.setVisible(False)
    status_bar.addPermanentWidget(lbl)
    return lbl


def update_vip_badge_pill(label: Optional[QLabel], is_vip: bool) -> None:
    """Toggles visibility of the subtle gold ⭐ VIP status-bar pill."""
    if label is not None:
        label.setVisible(bool(is_vip))


def build_active_ticket_toggle_button(
    status_bar: QStatusBar,
    *,
    accessible_name: str = "Toggle active ticket panel",
    tooltip: str = "Show or hide the active ticket sidebar",
    checked: bool = False,
) -> QPushButton:
    """Creates and attaches a compact 👉 bottom-bar toggle button for the Active Ticket sidebar."""
    btn = QPushButton("👉")
    btn.setObjectName("btnSecondary")
    btn.setFlat(True)
    btn.setStyleSheet("padding: 2px 6px;")
    btn.setCheckable(True)
    btn.setChecked(bool(checked))
    btn.setToolTip(tooltip)
    btn.setAccessibleName(accessible_name)
    btn.setFocusPolicy(Qt.StrongFocus)
    btn.setVisible(False)
    status_bar.addWidget(btn)
    return btn
