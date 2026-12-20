"""Floating in-editor search and replace bar for TechPad note editors."""

from typing import List, Optional, Tuple
from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from src.ui.components.glow_effect import apply_glow_to_buttons


class FindReplaceBar(QFrame):
    """
    Floating VS Code-style top-right search & replace bar docked over TechPadEditor.
    Supports search-as-you-type, match highlighting, next/prev navigation,
    case matching, and single/all replacement.
    """

    def __init__(self, editor: QTextEdit, parent: Optional[QWidget] = None):
        super().__init__(parent or editor)
        self.editor = editor
        self._matches: List[Tuple[int, int]] = []
        self._current_match_index: int = -1
        self._case_sensitive: bool = False

        self.setObjectName("findReplaceBar")
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("""
            #findReplaceBar {
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 rgba(21, 31, 52, 0.96),
                    stop: 1 rgba(13, 19, 34, 0.96)
                );
                border: 1px solid #38bdf8;
                border-radius: 8px;
            }
            QLineEdit {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #3c3c3c;
                border-radius: 3px;
                padding: 4px 6px;
                font-size: 11px;
                selection-background-color: #264f78;
            }
            QLineEdit:focus {
                border: 1px solid #007acc;
            }
            QToolButton, QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 3px;
                color: #cccccc;
                font-size: 11px;
                padding: 3px 6px;
            }
            QToolButton:hover, QPushButton:hover {
                background-color: #383838;
                border-color: #007acc;
                color: #ffffff;
            }
            QToolButton:checked {
                background-color: #0e639c;
                border-color: #1177bb;
                color: #ffffff;
            }
            QLabel {
                color: #858585;
                font-size: 11px;
            }
        """)

        self._setup_ui()
        self.hide()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles FindReplaceBar for 'dark' or 'light' mode."""
        from src.ui.styles.theme_qss import build_find_replace_stylesheet

        self.setStyleSheet(build_find_replace_stylesheet(theme_mode))

    def _setup_ui(self) -> None:
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(6, 6, 6, 6)
        self.main_layout.setSpacing(4)

        # Row 1: Find Row
        find_row = QHBoxLayout()
        find_row.setSpacing(4)

        self.btn_toggle_replace = QToolButton()
        self.btn_toggle_replace.setText("▶")
        self.btn_toggle_replace.setToolTip("Toggle Replace (Ctrl+H)")
        self.btn_toggle_replace.setFixedSize(20, 22)
        self.btn_toggle_replace.clicked.connect(self.toggle_replace_mode)
        find_row.addWidget(self.btn_toggle_replace)

        self.txt_find = QLineEdit()
        self.txt_find.setPlaceholderText("Find...")
        self.txt_find.setMinimumWidth(160)
        self.txt_find.textChanged.connect(self._on_find_text_changed)
        find_row.addWidget(self.txt_find)

        self.lbl_matches = QLabel("No results")
        self.lbl_matches.setMinimumWidth(65)
        self.lbl_matches.setAlignment(Qt.AlignCenter)
        find_row.addWidget(self.lbl_matches)

        self.btn_case = QToolButton()
        self.btn_case.setText("Aa")
        self.btn_case.setCheckable(True)
        self.btn_case.setToolTip("Match Case (Alt+C)")
        self.btn_case.setFixedSize(26, 22)
        self.btn_case.toggled.connect(self._on_case_toggled)
        find_row.addWidget(self.btn_case)

        self.btn_prev = QToolButton()
        self.btn_prev.setText("▲")
        self.btn_prev.setToolTip("Previous Match (Shift+Enter)")
        self.btn_prev.setFixedSize(22, 22)
        self.btn_prev.clicked.connect(self.find_prev)
        find_row.addWidget(self.btn_prev)

        self.btn_next = QToolButton()
        self.btn_next.setText("▼")
        self.btn_next.setToolTip("Next Match (Enter)")
        self.btn_next.setFixedSize(22, 22)
        self.btn_next.clicked.connect(self.find_next)
        find_row.addWidget(self.btn_next)

        self.btn_close = QToolButton()
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Close (Esc)")
        self.btn_close.setFixedSize(20, 22)
        self.btn_close.clicked.connect(self.hide_bar)
        find_row.addWidget(self.btn_close)

        self.main_layout.addLayout(find_row)

        # Row 2: Replace Row (hidden by default)
        self.replace_container = QWidget()
        replace_row = QHBoxLayout(self.replace_container)
        replace_row.setContentsMargins(0, 0, 0, 0)
        replace_row.setSpacing(4)

        spacer_dummy = QWidget()
        spacer_dummy.setFixedSize(20, 22)
        replace_row.addWidget(spacer_dummy)

        self.txt_replace = QLineEdit()
        self.txt_replace.setPlaceholderText("Replace...")
        self.txt_replace.setMinimumWidth(160)
        replace_row.addWidget(self.txt_replace)

        self.btn_replace = QToolButton()
        self.btn_replace.setText("Replace")
        self.btn_replace.setToolTip("Replace Selected Match")
        self.btn_replace.clicked.connect(self.replace_current)
        replace_row.addWidget(self.btn_replace)

        self.btn_replace_all = QToolButton()
        self.btn_replace_all.setText("Replace All")
        self.btn_replace_all.setToolTip("Replace All Matches")
        self.btn_replace_all.clicked.connect(self.replace_all)
        replace_row.addWidget(self.btn_replace_all)

        self.replace_container.setVisible(False)
        self.main_layout.addWidget(self.replace_container)

        from src.ui.components.glow_effect import apply_glow_to_inputs
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

        self.txt_find.installEventFilter(self)
        self.txt_replace.installEventFilter(self)

    def show_bar(self, replace_mode: bool = False, initial_query: str = "") -> None:
        """Opens the find/replace bar, prefilling query if provided without losing input focus."""
        if initial_query and initial_query != self.txt_find.text():
            self.txt_find.setText(initial_query)

        self.set_replace_mode(replace_mode)
        self.show()
        self.raise_()
        self.reposition()
        from src.ui.components.panel_transition import animate_bar_show
        animate_bar_show(self, self.pos())

        target_input = self.txt_replace if (replace_mode and self.txt_find.text()) else self.txt_find
        target_input.setFocus(Qt.ShortcutFocusReason)
        if target_input is self.txt_find and self.txt_find.text():
            self.txt_find.selectAll()

        self._on_find_text_changed(self.txt_find.text())
        if QApplication.focusWidget() is not target_input:
            target_input.setFocus(Qt.ShortcutFocusReason)

    def hide_bar(self) -> None:
        """Hides the bar, clears extra selections, and restores focus to editor."""
        self.hide()
        self._clear_highlights()
        self.editor.setFocus()

    def set_replace_mode(self, enabled: bool) -> None:
        """Shows or hides the replace row."""
        self.replace_container.setVisible(enabled)
        self.btn_toggle_replace.setText("▼" if enabled else "▶")
        self.adjustSize()
        self.reposition()

    def toggle_replace_mode(self) -> None:
        """Toggles between Find and Replace modes."""
        new_state = not self.replace_container.isVisible()
        self.set_replace_mode(new_state)
        if new_state:
            self.txt_replace.setFocus()

    def reposition(self) -> None:
        """Positions the floating bar in the top-right corner of the editor viewport."""
        if not self.editor:
            return
        w = self.sizeHint().width()
        margin = 18
        x = max(10, self.editor.width() - w - margin)
        y = 8
        self.move(QPoint(x, y))

    def _on_case_toggled(self, checked: bool) -> None:
        self._case_sensitive = checked
        self._on_find_text_changed(self.txt_find.text())

    def _on_find_text_changed(self, text: str) -> None:
        """Re-scans document for matches using QTextDocument.find and highlights matches."""
        query = text
        if not query:
            self._matches = []
            self._current_match_index = -1
            self.lbl_matches.setText("No results")
            self.lbl_matches.setStyleSheet("color: #858585;")
            self._clear_highlights()
            return

        doc = self.editor.document()
        flags = QTextDocument.FindFlag(0)
        if self._case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively

        self._matches = []
        search_cursor = QTextCursor(doc)
        search_cursor.movePosition(QTextCursor.MoveOperation.Start)
        while True:
            found = doc.find(query, search_cursor, flags)
            if found.isNull():
                break
            start_pos = found.selectionStart()
            end_pos = found.selectionEnd()
            if end_pos <= start_pos:
                break
            self._matches.append((start_pos, end_pos))
            search_cursor = found

        total = len(self._matches)
        if total == 0:
            self._current_match_index = -1
            self.lbl_matches.setText("0 of 0")
            self.lbl_matches.setStyleSheet("color: #f87171;")
            self._clear_highlights()
        else:
            # Pick closest match forward from current editor anchor/start so incremental typing stays put
            cursor_pos = self.editor.textCursor().selectionStart()
            found_idx = 0
            for i, (start, _) in enumerate(self._matches):
                if start >= cursor_pos:
                    found_idx = i
                    break
            self._current_match_index = found_idx
            self._update_selection_and_counter()

    def find_next(self) -> None:
        """Jumps to next match in document."""
        if not self._matches:
            return
        self._current_match_index = (self._current_match_index + 1) % len(self._matches)
        self._update_selection_and_counter()

    def find_prev(self) -> None:
        """Jumps to previous match in document."""
        if not self._matches:
            return
        self._current_match_index = (self._current_match_index - 1 + len(self._matches)) % len(self._matches)
        self._update_selection_and_counter()

    def _update_selection_and_counter(self) -> None:
        """Applies high-contrast match highlighting and scrolls without stealing input focus."""
        total = len(self._matches)
        if total == 0 or self._current_match_index < 0:
            self.lbl_matches.setText("0 of 0")
            self.lbl_matches.setStyleSheet("color: #f87171;")
            self._clear_highlights()
            return

        prev_focus = QApplication.focusWidget()
        self.lbl_matches.setText(f"{self._current_match_index + 1} of {total}")
        self.lbl_matches.setStyleSheet("color: #4ade80;")

        # Prepare high-contrast extra selections
        extra_selections = []

        other_fmt = QTextCharFormat()
        other_fmt.setBackground(QColor(180, 120, 0, 175))
        other_fmt.setForeground(QColor(255, 255, 255))

        curr_fmt = QTextCharFormat()
        curr_fmt.setBackground(QColor(14, 165, 233, 235))
        curr_fmt.setForeground(QColor(255, 255, 255))

        for i, (start, end) in enumerate(self._matches):
            sel = QTextEdit.ExtraSelection()
            cursor = self.editor.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            sel.cursor = cursor
            sel.format = curr_fmt if i == self._current_match_index else other_fmt
            extra_selections.append(sel)

        if hasattr(self.editor, "set_find_extra_selections"):
            self.editor.set_find_extra_selections(extra_selections)
        else:
            self.editor.setExtraSelections(extra_selections)
        self.editor.viewport().update()

        # Move editor cursor and scroll into view without stealing focus from Find/Replace inputs
        active_start, active_end = self._matches[self._current_match_index]
        active_cursor = self.editor.textCursor()
        active_cursor.setPosition(active_start)
        active_cursor.setPosition(active_end, QTextCursor.KeepAnchor)
        setattr(self.editor, "_find_in_progress", True)
        try:
            self.editor.setTextCursor(active_cursor)
            self.editor.ensureCursorVisible()
        finally:
            setattr(self.editor, "_find_in_progress", False)

        if prev_focus is not None and (prev_focus is self or self.isAncestorOf(prev_focus)):
            if QApplication.focusWidget() is not prev_focus:
                prev_focus.setFocus(Qt.OtherFocusReason)

    def _clear_highlights(self) -> None:
        if hasattr(self.editor, "set_find_extra_selections"):
            self.editor.set_find_extra_selections([])
        else:
            self.editor.setExtraSelections([])
        self.editor.viewport().update()

    def replace_current(self) -> None:
        """Replaces the active match with replacement text and moves to next match."""
        if not self._matches or self._current_match_index < 0:
            return

        prev_focus = QApplication.focusWidget()
        replacement = self.txt_replace.text()
        start, end = self._matches[self._current_match_index]

        cursor = self.editor.textCursor()
        setattr(self.editor, "_find_in_progress", True)
        try:
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            cursor.insertText(replacement)
            self.editor.setTextCursor(cursor)
        finally:
            setattr(self.editor, "_find_in_progress", False)

        # Re-run search to update match indices
        self._on_find_text_changed(self.txt_find.text())
        if prev_focus is not None and (prev_focus is self or self.isAncestorOf(prev_focus)):
            prev_focus.setFocus(Qt.OtherFocusReason)

    def replace_all(self) -> None:
        """Replaces all matches across document atomically."""
        if not self._matches:
            return

        prev_focus = QApplication.focusWidget()
        replacement = self.txt_replace.text()
        cursor = self.editor.textCursor()
        setattr(self.editor, "_find_in_progress", True)
        try:
            cursor.beginEditBlock()
            # Iterate in reverse order so positions don't shift
            for start, end in reversed(self._matches):
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                cursor.insertText(replacement)
            cursor.endEditBlock()
        finally:
            setattr(self.editor, "_find_in_progress", False)

        self._on_find_text_changed(self.txt_find.text())
        if prev_focus is not None and (prev_focus is self or self.isAncestorOf(prev_focus)):
            prev_focus.setFocus(Qt.OtherFocusReason)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.KeyPress:
            txt_find = getattr(self, "txt_find", None)
            txt_replace = getattr(self, "txt_replace", None)
            if watched is txt_find or watched is txt_replace:
                key = event.key()
                mods = event.modifiers()
                if key == Qt.Key_Escape:
                    self.hide_bar()
                    return True
                if key in (Qt.Key_Return, Qt.Key_Enter):
                    if watched is txt_find:
                        if mods & Qt.ShiftModifier:
                            self.find_prev()
                        else:
                            self.find_next()
                    else:
                        self.replace_current()
                    return True
                if key == Qt.Key_C and (mods & Qt.AltModifier):
                    self.btn_case.toggle()
                    return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide_bar()
            event.accept()
            return
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.txt_find.hasFocus():
                if event.modifiers() & Qt.ShiftModifier:
                    self.find_prev()
                else:
                    self.find_next()
                event.accept()
                return
            elif self.txt_replace.hasFocus():
                self.replace_current()
                event.accept()
                return
        super().keyPressEvent(event)

