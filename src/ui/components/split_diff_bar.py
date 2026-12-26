"""Compact Cyber Neon Split-View Diff (`Compare`) control bar and shared controller."""

from __future__ import annotations

from typing import Callable, Optional, Sequence

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QWidget,
)

from src.core.split_diff_engine import DiffHunk, SplitDiffResult, compute_split_diff


class SplitDiffBar(QFrame):
    """Single-row Compare control strip shown directly above Split View while Diff Mode is active."""

    prev_hunk_requested = Signal()
    next_hunk_requested = Signal()
    options_changed = Signal()
    sync_scroll_toggled = Signal(bool)
    close_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("splitDiffBar")
        self.setFixedHeight(32)
        self._theme_mode: str = "dark"
        self._setup_ui()
        self.apply_theme("dark")
        self.hide()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 3, 10, 3)
        layout.setSpacing(6)

        self.lbl_title = QLabel("⇄ Compare:", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #67e8f9;")
        layout.addWidget(self.lbl_title)

        self.lbl_added = QLabel("+0", self)
        self.lbl_added.setObjectName("diffPillAdded")
        layout.addWidget(self.lbl_added)

        self.lbl_removed = QLabel("-0", self)
        self.lbl_removed.setObjectName("diffPillRemoved")
        layout.addWidget(self.lbl_removed)

        self.lbl_changed = QLabel("~0", self)
        self.lbl_changed.setObjectName("diffPillChanged")
        layout.addWidget(self.lbl_changed)

        self.lbl_identical = QLabel("✓ Identical", self)
        self.lbl_identical.setObjectName("diffPillIdentical")
        self.lbl_identical.setVisible(False)
        layout.addWidget(self.lbl_identical)

        layout.addSpacing(6)

        self.btn_prev_hunk = QToolButton(self)
        self.btn_prev_hunk.setText("▲")
        self.btn_prev_hunk.setToolTip("Previous Difference")
        self.btn_prev_hunk.setFixedSize(24, 22)
        self.btn_prev_hunk.clicked.connect(self.prev_hunk_requested.emit)
        layout.addWidget(self.btn_prev_hunk)

        self.lbl_hunk_counter = QLabel("0 / 0", self)
        self.lbl_hunk_counter.setMinimumWidth(46)
        self.lbl_hunk_counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_hunk_counter)

        self.btn_next_hunk = QToolButton(self)
        self.btn_next_hunk.setText("▼")
        self.btn_next_hunk.setToolTip("Next Difference")
        self.btn_next_hunk.setFixedSize(24, 22)
        self.btn_next_hunk.clicked.connect(self.next_hunk_requested.emit)
        layout.addWidget(self.btn_next_hunk)

        layout.addStretch(1)

        self.btn_ignore_whitespace = QToolButton(self)
        self.btn_ignore_whitespace.setText("Space")
        self.btn_ignore_whitespace.setToolTip("Ignore Whitespace")
        self.btn_ignore_whitespace.setCheckable(True)
        self.btn_ignore_whitespace.toggled.connect(lambda _c: self.options_changed.emit())
        layout.addWidget(self.btn_ignore_whitespace)

        self.btn_ignore_case = QToolButton(self)
        self.btn_ignore_case.setText("Aa")
        self.btn_ignore_case.setToolTip("Ignore Case")
        self.btn_ignore_case.setCheckable(True)
        self.btn_ignore_case.toggled.connect(lambda _c: self.options_changed.emit())
        layout.addWidget(self.btn_ignore_case)

        self.btn_sync_scroll = QToolButton(self)
        self.btn_sync_scroll.setText("⇅ Sync")
        self.btn_sync_scroll.setToolTip("Synchronize Vertical Scrolling")
        self.btn_sync_scroll.setCheckable(True)
        self.btn_sync_scroll.setChecked(True)
        self.btn_sync_scroll.toggled.connect(self.sync_scroll_toggled.emit)
        layout.addWidget(self.btn_sync_scroll)

        self.btn_close = QToolButton(self)
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Close Diff Mode (Ctrl+Alt+Shift+D)")
        self.btn_close.setFixedSize(24, 22)
        self.btn_close.clicked.connect(self.close_requested.emit)
        layout.addWidget(self.btn_close)

    def apply_theme(self, theme_mode: str) -> None:
        is_light = str(theme_mode).strip().lower() == "light"
        self._theme_mode = "light" if is_light else "dark"
        if is_light:
            self.setStyleSheet(
                """
                QFrame#splitDiffBar {
                    background: #e4eaf4;
                    border-bottom: 1px solid rgba(2, 132, 199, 0.35);
                }
                QToolButton {
                    background: rgba(255, 255, 255, 0.85);
                    color: #0f172a;
                    border: 1px solid rgba(100, 116, 139, 0.35);
                    border-radius: 4px;
                    padding: 2px 6px;
                    font-size: 11px;
                }
                QToolButton:checked {
                    background: rgba(2, 132, 199, 0.18);
                    border: 1px solid #0284c7;
                    color: #0369a1;
                    font-weight: 700;
                }
                QLabel { color: #334155; font-size: 11px; }
                """
            )
            self.lbl_title.setStyleSheet("font-weight: 700; color: #0369a1;")
        else:
            self.setStyleSheet(
                """
                QFrame#splitDiffBar {
                    background: qlineargradient(
                        x1: 0, y1: 0, x2: 1, y2: 0,
                        stop: 0 rgba(15, 23, 42, 0.96),
                        stop: 1 rgba(23, 21, 46, 0.96)
                    );
                    border-bottom: 1px solid rgba(56, 249, 255, 0.28);
                }
                QToolButton {
                    background: rgba(30, 41, 59, 0.9);
                    color: #e2e8f0;
                    border: 1px solid rgba(100, 116, 139, 0.45);
                    border-radius: 4px;
                    padding: 2px 6px;
                    font-size: 11px;
                }
                QToolButton:hover {
                    border-color: #38f9ff;
                    color: #ffffff;
                }
                QToolButton:checked {
                    background: rgba(56, 249, 255, 0.22);
                    border: 1px solid #38f9ff;
                    color: #ffffff;
                    font-weight: 700;
                }
                QLabel { color: #cbd5e1; font-size: 11px; }
                """
            )
            self.lbl_title.setStyleSheet("font-weight: 700; color: #67e8f9;")

        pill_base = "border-radius: 4px; padding: 1px 6px; font-weight: 700; font-size: 11px;"
        self.lbl_added.setStyleSheet(
            f"background: rgba(52, 211, 153, 0.18); color: {'#047857' if is_light else '#34D399'}; "
            f"border: 1px solid rgba(52, 211, 153, 0.45); {pill_base}"
        )
        self.lbl_removed.setStyleSheet(
            f"background: rgba(251, 113, 133, 0.18); color: {'#be123c' if is_light else '#FB7185'}; "
            f"border: 1px solid rgba(251, 113, 133, 0.45); {pill_base}"
        )
        self.lbl_changed.setStyleSheet(
            f"background: rgba(251, 191, 36, 0.18); color: {'#b45309' if is_light else '#FBBF24'}; "
            f"border: 1px solid rgba(251, 191, 36, 0.45); {pill_base}"
        )
        self.lbl_identical.setStyleSheet(
            f"background: rgba(56, 249, 255, 0.16); color: {'#0369a1' if is_light else '#38F9FF'}; "
            f"border: 1px solid rgba(56, 249, 255, 0.45); {pill_base}"
        )

    @property
    def ignore_whitespace(self) -> bool:
        return self.btn_ignore_whitespace.isChecked()

    @property
    def ignore_case(self) -> bool:
        return self.btn_ignore_case.isChecked()

    @property
    def sync_scroll_enabled(self) -> bool:
        return self.btn_sync_scroll.isChecked()

    def update_summary(self, result: SplitDiffResult, active_hunk_index: int) -> None:
        self.lbl_added.setText(f"+{result.added_count}")
        self.lbl_removed.setText(f"-{result.removed_count}")
        self.lbl_changed.setText(f"~{result.changed_count}")

        is_id = bool(result.is_identical)
        self.lbl_added.setVisible(not is_id)
        self.lbl_removed.setVisible(not is_id)
        self.lbl_changed.setVisible(not is_id)
        self.lbl_identical.setVisible(is_id)

        total_hunks = len(result.hunks)
        if total_hunks == 0 or active_hunk_index < 0:
            self.lbl_hunk_counter.setText("0 / 0")
            self.btn_prev_hunk.setEnabled(False)
            self.btn_next_hunk.setEnabled(False)
        else:
            self.lbl_hunk_counter.setText(f"{active_hunk_index + 1} / {total_hunks}")
            self.btn_prev_hunk.setEnabled(True)
            self.btn_next_hunk.setEnabled(True)


class SplitDiffController(QObject):
    """Shared live Split-View Diff coordinator for TechPadMainWindow and DetachedTicketWindow."""

    active_changed = Signal(bool)

    def __init__(
        self,
        diff_bar: SplitDiffBar,
        get_pane_editors: Callable[[], tuple[Optional[object], Optional[object]]],
        *,
        on_status: Optional[Callable[[str, int], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.diff_bar = diff_bar
        self._get_pane_editors = get_pane_editors
        self._on_status = on_status

        self._active: bool = False
        self._left_editor: Optional[object] = None
        self._right_editor: Optional[object] = None
        self._scroll_connected: bool = False
        self._syncing_diff_scroll: bool = False
        self._last_result: Optional[SplitDiffResult] = None
        self._hunks: Sequence[DiffHunk] = ()
        self._current_hunk_index: int = -1

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(150)
        self._debounce_timer.timeout.connect(self.recompute_now)

        self.diff_bar.prev_hunk_requested.connect(self.jump_prev_hunk)
        self.diff_bar.next_hunk_requested.connect(self.jump_next_hunk)
        self.diff_bar.options_changed.connect(self.recompute_now)
        self.diff_bar.sync_scroll_toggled.connect(self._on_sync_scroll_toggled)
        self.diff_bar.close_requested.connect(self.deactivate)

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def last_result(self) -> Optional[SplitDiffResult]:
        return self._last_result

    @property
    def current_hunk_index(self) -> int:
        return self._current_hunk_index

    def _emit_status(self, message: str, timeout_ms: int = 3000) -> None:
        if callable(self._on_status):
            self._on_status(message, timeout_ms)

    def _disconnect_editors(self) -> None:
        self._disconnect_scroll()
        for ed in (self._left_editor, self._right_editor):
            if ed is None:
                continue
            try:
                ed.textChanged.disconnect(self._schedule_recompute)
            except (RuntimeError, TypeError):
                pass
            if hasattr(ed, "clear_diff_highlights"):
                try:
                    ed.clear_diff_highlights()
                except RuntimeError:
                    pass
        self._left_editor = None
        self._right_editor = None

    def _connect_scroll(self) -> None:
        if self._scroll_connected or not self.diff_bar.sync_scroll_enabled:
            return
        if self._left_editor is None or self._right_editor is None:
            return
        try:
            self._left_editor.verticalScrollBar().valueChanged.connect(self._on_left_scrolled)
            self._right_editor.verticalScrollBar().valueChanged.connect(self._on_right_scrolled)
            self._scroll_connected = True
        except (RuntimeError, TypeError, AttributeError):
            self._scroll_connected = False

    def _disconnect_scroll(self) -> None:
        if not self._scroll_connected:
            return
        if self._left_editor is not None:
            try:
                self._left_editor.verticalScrollBar().valueChanged.disconnect(self._on_left_scrolled)
            except (RuntimeError, TypeError, AttributeError):
                pass
        if self._right_editor is not None:
            try:
                self._right_editor.verticalScrollBar().valueChanged.disconnect(self._on_right_scrolled)
            except (RuntimeError, TypeError, AttributeError):
                pass
        self._scroll_connected = False

    def _on_sync_scroll_toggled(self, enabled: bool) -> None:
        if self._active and enabled:
            self._connect_scroll()
        else:
            self._disconnect_scroll()

    def _mirror_scroll(self, source_ed: object, target_ed: object, value: int) -> None:
        if self._syncing_diff_scroll or not self._active or not self.diff_bar.sync_scroll_enabled:
            return
        self._syncing_diff_scroll = True
        try:
            src_bar = source_ed.verticalScrollBar()
            dst_bar = target_ed.verticalScrollBar()
            src_max = max(0, src_bar.maximum())
            dst_max = max(0, dst_bar.maximum())
            if dst_max == 0:
                dst_bar.setValue(0)
            elif src_max == 0:
                dst_bar.setValue(0)
            else:
                ratio = max(0.0, min(1.0, float(value) / float(src_max)))
                dst_bar.setValue(int(round(ratio * dst_max)))
        finally:
            self._syncing_diff_scroll = False

    def _on_left_scrolled(self, value: int) -> None:
        if self._left_editor is not None and self._right_editor is not None:
            self._mirror_scroll(self._left_editor, self._right_editor, value)

    def _on_right_scrolled(self, value: int) -> None:
        if self._left_editor is not None and self._right_editor is not None:
            self._mirror_scroll(self._right_editor, self._left_editor, value)

    def _bind_current_editors(self) -> bool:
        left_ed, right_ed = self._get_pane_editors()
        if left_ed is None or right_ed is None or left_ed is right_ed:
            return False
        if left_ed is self._left_editor and right_ed is self._right_editor:
            return True
        self._disconnect_editors()
        self._left_editor = left_ed
        self._right_editor = right_ed
        self._left_editor.textChanged.connect(self._schedule_recompute)
        self._right_editor.textChanged.connect(self._schedule_recompute)
        self._connect_scroll()
        return True

    def _schedule_recompute(self) -> None:
        if self._active:
            self._debounce_timer.start(150)

    def activate(self) -> bool:
        if not self._bind_current_editors():
            self.deactivate()
            self._emit_status("Open Split View (◫) with 2 tickets to compare.")
            return False
        self._active = True
        self.diff_bar.show()
        self.recompute_now()
        self.active_changed.emit(True)
        return True

    def deactivate(self) -> None:
        self._debounce_timer.stop()
        was_active = self._active
        self._active = False
        self._last_result = None
        self._hunks = ()
        self._current_hunk_index = -1
        self._disconnect_editors()
        self.diff_bar.hide()
        if was_active:
            self.active_changed.emit(False)

    def toggle(self) -> bool:
        if self._active:
            self.deactivate()
            return False
        return self.activate()

    def on_panes_changed(self) -> None:
        """Rebinds and refreshes diff highlights when tabs swap or split state changes."""
        if not self._active:
            return
        if not self._bind_current_editors():
            self.deactivate()
            return
        self.recompute_now()

    def recompute_now(self) -> Optional[SplitDiffResult]:
        if not self._active:
            return None
        if self._left_editor is None or self._right_editor is None:
            if not self._bind_current_editors():
                self.deactivate()
                return None

        result = compute_split_diff(
            self._left_editor.toPlainText(),
            self._right_editor.toPlainText(),
            ignore_whitespace=self.diff_bar.ignore_whitespace,
            ignore_case=self.diff_bar.ignore_case,
        )
        self._last_result = result
        self._hunks = result.hunks
        if not self._hunks:
            self._current_hunk_index = -1
        elif self._current_hunk_index < 0 or self._current_hunk_index >= len(self._hunks):
            self._current_hunk_index = 0

        self._left_editor.set_diff_highlights(result.left_lines, result.left_inline)
        self._right_editor.set_diff_highlights(result.right_lines, result.right_inline)
        self.diff_bar.update_summary(result, self._current_hunk_index)
        return result

    def _jump_to_hunk(self, index: int) -> None:
        if not self._hunks or self._left_editor is None or self._right_editor is None:
            return
        self._current_hunk_index = index % len(self._hunks)
        hunk = self._hunks[self._current_hunk_index]
        self._syncing_diff_scroll = True
        try:
            if hasattr(self._left_editor, "scroll_to_line"):
                self._left_editor.scroll_to_line(hunk.left_line)
            if hasattr(self._right_editor, "scroll_to_line"):
                self._right_editor.scroll_to_line(hunk.right_line)
        finally:
            self._syncing_diff_scroll = False
        if self._last_result is not None:
            self.diff_bar.update_summary(self._last_result, self._current_hunk_index)

    def jump_next_hunk(self) -> None:
        if self._hunks:
            self._jump_to_hunk(self._current_hunk_index + 1)

    def jump_prev_hunk(self) -> None:
        if self._hunks:
            self._jump_to_hunk(self._current_hunk_index - 1)
