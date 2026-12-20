"""Floating Cyber Neon Aurora Play/Pause pill overlay for the Ticket TTS Reader."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTextEdit,
    QToolButton,
    QWidget,
)


DEFAULT_LANG_TOOLTIP = (
    "Switch Reader Voice (EN-CA / FR-CA) — auto-matched from Company Directory"
)


class FloatingTtsPill(QFrame):
    """Compact bottom-right overlay pill controlling TTS playback inside a TechPadEditor."""

    play_pause_clicked = Signal()
    speed_clicked = Signal()
    language_clicked = Signal()
    stop_clicked = Signal()

    def __init__(self, editor: QTextEdit, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent or editor)
        self.editor = editor
        self._theme_mode: str = "dark"
        self._status: str = "idle"
        self._language: str = "EN"
        self._voice_notice: str = ""

        self.setObjectName("floatingTtsPill")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._setup_ui()
        self.apply_theme("dark")
        self.hide()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        self.btn_play_pause = QToolButton(self)
        self.btn_play_pause.setObjectName("ttsPlayPauseBtn")
        self.btn_play_pause.setText("⏸")
        self.btn_play_pause.setToolTip("Pause Reading")
        self.btn_play_pause.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play_pause.setFixedSize(26, 24)
        self.btn_play_pause.clicked.connect(self.play_pause_clicked.emit)
        layout.addWidget(self.btn_play_pause)

        self.lbl_status = QLabel("Reading 0%", self)
        self.lbl_status.setObjectName("ttsStatusLabel")
        self.lbl_status.setMinimumWidth(78)
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_status)

        self.btn_speed = QToolButton(self)
        self.btn_speed.setObjectName("ttsSpeedBtn")
        self.btn_speed.setText("1.0x")
        self.btn_speed.setToolTip("Cycle Reading Speed (0.85x → 1.0x → 1.25x → 1.5x)")
        self.btn_speed.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_speed.setFixedHeight(24)
        self.btn_speed.clicked.connect(self.speed_clicked.emit)
        layout.addWidget(self.btn_speed)

        self.btn_language = QToolButton(self)
        self.btn_language.setObjectName("ttsLangBtn")
        self.btn_language.setText("EN")
        self.btn_language.setToolTip(DEFAULT_LANG_TOOLTIP)
        self.btn_language.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_language.setFixedHeight(24)
        self.btn_language.clicked.connect(self.language_clicked.emit)
        layout.addWidget(self.btn_language)

        self.btn_stop = QToolButton(self)
        self.btn_stop.setObjectName("ttsStopBtn")
        self.btn_stop.setText("⏹")
        self.btn_stop.setToolTip("Stop Reading")
        self.btn_stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_stop.setFixedSize(24, 24)
        self.btn_stop.clicked.connect(self.stop_clicked.emit)
        layout.addWidget(self.btn_stop)

    def apply_theme(self, theme_mode: str = "dark") -> None:
        """Restyles the floating pill for dark (Cyber Neon Aurora) or light (Prism Glass) theme."""
        self._theme_mode = "light" if str(theme_mode).lower() == "light" else "dark"
        is_paused = self._status == "paused"
        is_fr = self._language == "FR"

        if self._theme_mode == "light":
            bg_css = (
                "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                "stop:0 rgba(248, 250, 252, 0.96), stop:1 rgba(226, 232, 240, 0.96))"
            )
            border_color = "#7C3AED" if is_paused else "#0284C7"
            status_color = "#6D28D9" if is_paused else "#0369A1"
            btn_bg = "rgba(255, 255, 255, 0.90)"
            btn_fg = "#0F172A"
            btn_border = "rgba(100, 116, 139, 0.45)"
            btn_hover_border = "#0284C7"
            lang_fg = "#6D28D9" if is_fr else "#0369A1"
            lang_border = "#7C3AED" if is_fr else "#0284C7"
        else:
            bg_css = (
                "qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                "stop:0 rgba(17, 24, 39, 0.95), stop:1 rgba(30, 27, 75, 0.95))"
            )
            border_color = "#C084FC" if is_paused else "#38F9FF"
            status_color = "#D8B4FE" if is_paused else "#67E8F9"
            btn_bg = "rgba(15, 23, 42, 0.85)"
            btn_fg = "#F8FAFC"
            btn_border = "rgba(148, 163, 184, 0.35)"
            btn_hover_border = "#38F9FF"
            lang_fg = "#E879F9" if is_fr else "#38F9FF"
            lang_border = "#A855F7" if is_fr else "#38BDF8"

        self.setStyleSheet(
            f"""
            QFrame#floatingTtsPill {{
                background: {bg_css};
                border: 1.5px solid {border_color};
                border-radius: 14px;
            }}
            QLabel#ttsStatusLabel {{
                color: {status_color};
                font-size: 11px;
                font-weight: 600;
                background: transparent;
                border: none;
                padding: 0 2px;
            }}
            QToolButton {{
                background-color: {btn_bg};
                color: {btn_fg};
                border: 1px solid {btn_border};
                border-radius: 9px;
                font-size: 11px;
                font-weight: 600;
                padding: 1px 6px;
            }}
            QToolButton:hover {{
                border-color: {btn_hover_border};
            }}
            QToolButton#ttsLangBtn {{
                color: {lang_fg};
                border-color: {lang_border};
                padding: 1px 7px;
            }}
            QToolButton#ttsStopBtn:hover {{
                border-color: #F43F5E;
                color: #FB7185;
            }}
            """
        )

    @staticmethod
    def _format_speed(speed_multiplier: float) -> str:
        val = float(speed_multiplier)
        if abs(val - round(val, 1)) < 0.01:
            return f"{val:.1f}x"
        return f"{val:.2f}x"

    def update_state(
        self,
        *,
        status: str,
        progress_pct: int,
        speed_multiplier: float,
        language: str,
        voice_notice: str = "",
    ) -> None:
        """Synchronizes controls, theme accents, tooltips, visibility, and position."""
        norm_status = status if status in ("playing", "paused", "idle") else "idle"
        norm_lang = "FR" if str(language).upper().startswith("FR") else "EN"
        pct = max(0, min(100, int(progress_pct)))

        self._status = norm_status
        self._language = norm_lang
        self._voice_notice = (voice_notice or "").strip()

        if norm_status == "idle":
            self.hide()
            return

        if norm_status == "playing":
            self.btn_play_pause.setText("⏸")
            self.btn_play_pause.setToolTip("Pause Reading")
            self.lbl_status.setText(f"Reading {pct}%")
        else:
            self.btn_play_pause.setText("▶")
            self.btn_play_pause.setToolTip("Resume Reading")
            self.lbl_status.setText(f"Paused {pct}%")

        self.btn_speed.setText(self._format_speed(speed_multiplier))
        self.btn_language.setText(norm_lang)
        self.btn_language.setToolTip(self._voice_notice or DEFAULT_LANG_TOOLTIP)

        self.apply_theme(self._theme_mode)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()

    def reposition(self) -> None:
        """Anchors the pill in the bottom-right corner of the editor viewport clear of scrollbars."""
        if not self.editor:
            return
        hint = self.sizeHint()
        w = max(hint.width(), self.width())
        h = max(hint.height(), self.height())

        pad = 14
        vbar = self.editor.verticalScrollBar()
        hbar = self.editor.horizontalScrollBar()
        vbar_w = vbar.width() if (vbar is not None and vbar.isVisible()) else 0
        hbar_h = hbar.height() if (hbar is not None and hbar.isVisible()) else 0

        x = max(8, self.editor.width() - w - vbar_w - pad)
        y = max(8, self.editor.height() - h - hbar_h - pad)
        self.move(QPoint(x, y))
