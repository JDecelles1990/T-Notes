"""Floating in-editor Regex Find, Replace & Log-Line Extraction bar for TechPad note editors."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.regex_find_engine import (
    FindOptions,
    compile_find_pattern,
    evaluate_replacement,
    extract_matching_lines,
    find_all_matches,
)
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import (
    IridescentGlassMenu,
    is_global_glass_menu_enabled,
)


class FindReplaceBar(QFrame):
    """Floating VS Code / Notepad++-style search, regex replace, and log extraction bar."""

    extract_to_new_tab_requested = Signal(str, str)  # (title_hint, extracted_text)

    _FIND_INPUT_NORMAL_QSS = ""
    _FIND_INPUT_ERROR_QSS = (
        "QLineEdit { border: 1px solid #fb7185; background-color: rgba(251, 113, 133, 0.14); }"
    )

    def __init__(self, editor: QTextEdit, parent: Optional[QWidget] = None):
        super().__init__(parent or editor)
        self.editor = editor
        self._matches: List[Tuple[int, int]] = []
        self._current_match_index: int = -1
        self._case_sensitive: bool = False
        self._whole_word: bool = False
        self._use_regex: bool = False
        self._regex_and_extract_enabled: bool = True
        self._truncated: bool = False
        self._regex_error: Optional[str] = None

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
            QToolButton:disabled {
                color: #64748b;
                border-color: #2c2c2c;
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
        self.txt_find.setMinimumWidth(155)
        self.txt_find.textChanged.connect(self._on_find_text_changed)
        find_row.addWidget(self.txt_find)

        self.lbl_matches = QLabel("No results")
        self.lbl_matches.setMinimumWidth(62)
        self.lbl_matches.setAlignment(Qt.AlignCenter)
        find_row.addWidget(self.lbl_matches)

        self.btn_case = QToolButton()
        self.btn_case.setText("Aa")
        self.btn_case.setCheckable(True)
        self.btn_case.setToolTip("Match Case")
        self.btn_case.setFixedSize(26, 22)
        self.btn_case.toggled.connect(self._on_case_toggled)
        find_row.addWidget(self.btn_case)

        self.btn_whole_word = QToolButton()
        self.btn_whole_word.setText("W")
        self.btn_whole_word.setCheckable(True)
        self.btn_whole_word.setToolTip("Match Whole Word")
        self.btn_whole_word.setFixedSize(24, 22)
        self.btn_whole_word.toggled.connect(self._on_whole_word_toggled)
        find_row.addWidget(self.btn_whole_word)

        self.btn_regex = QToolButton()
        self.btn_regex.setText(".*")
        self.btn_regex.setCheckable(True)
        self.btn_regex.setToolTip("Regular Expression (Regex)")
        self.btn_regex.setFixedSize(26, 22)
        self.btn_regex.toggled.connect(self._on_regex_toggled)
        find_row.addWidget(self.btn_regex)

        self.btn_extract = QToolButton()
        self.btn_extract.setText("📋")
        self.btn_extract.setToolTip("Extract Matching Lines")
        self.btn_extract.setFixedSize(24, 22)
        self.btn_extract.setEnabled(False)
        self.btn_extract.clicked.connect(self._open_extract_menu)
        find_row.addWidget(self.btn_extract)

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
        self.txt_replace.setPlaceholderText("Replace... (supports \\1 in Regex mode)")
        self.txt_replace.setMinimumWidth(160)
        replace_row.addWidget(self.txt_replace)

        self.btn_replace = QToolButton()
        self.btn_replace.setText("Replace")
        self.btn_replace.setToolTip("Replace Selected Match")
        self.btn_replace.clicked.connect(self.replace_current)
        replace_row.addWidget(self.btn_replace)

        self.btn_replace_all = QToolButton()
        self.btn_replace_all.setText("Replace All")
        self.btn_replace_all.setToolTip("Replace All Matches (Single Ctrl+Z Undo)")
        self.btn_replace_all.clicked.connect(self.replace_all)
        replace_row.addWidget(self.btn_replace_all)

        self.replace_container.setVisible(False)
        self.main_layout.addWidget(self.replace_container)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

        self.txt_find.installEventFilter(self)
        self.txt_replace.installEventFilter(self)

    def is_regex_and_extract_enabled(self) -> bool:
        return self._regex_and_extract_enabled

    def set_regex_and_extract_enabled(self, enabled: bool) -> None:
        """Shows/hides Regex, Whole Word, and Extract controls; falls back to literal find when OFF."""
        target = bool(enabled)
        self._regex_and_extract_enabled = target
        self.btn_regex.setVisible(target)
        self.btn_whole_word.setVisible(target)
        self.btn_extract.setVisible(target)
        if not target:
            self.btn_regex.blockSignals(True)
            self.btn_regex.setChecked(False)
            self.btn_regex.blockSignals(False)
            self.btn_whole_word.blockSignals(True)
            self.btn_whole_word.setChecked(False)
            self.btn_whole_word.blockSignals(False)
            self._use_regex = False
            self._whole_word = False
            self.txt_replace.setPlaceholderText("Replace...")
            self._set_find_error_state(None)
            if self.isVisible() or self.txt_find.text():
                self._on_find_text_changed(self.txt_find.text())
        else:
            self.txt_replace.setPlaceholderText("Replace... (supports \\1 in Regex mode)")
            self.btn_extract.setEnabled(bool(self.txt_find.text()) and self._regex_error is None)
        self.adjustSize()
        self.reposition()

    def get_find_options(self) -> FindOptions:
        return FindOptions(
            query=self.txt_find.text(),
            use_regex=(self._use_regex and self._regex_and_extract_enabled),
            case_sensitive=self._case_sensitive,
            whole_word=(self._whole_word and self._regex_and_extract_enabled),
        )

    def _show_status(self, message: str, timeout_ms: int = 3500) -> None:
        win = self.editor.window() if self.editor is not None else None
        if win is not None and hasattr(win, "status_bar"):
            win.status_bar.showMessage(message, timeout_ms)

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
        self._case_sensitive = bool(checked)
        self._on_find_text_changed(self.txt_find.text())

    def _on_whole_word_toggled(self, checked: bool) -> None:
        self._whole_word = bool(checked)
        self._on_find_text_changed(self.txt_find.text())

    def _on_regex_toggled(self, checked: bool) -> None:
        self._use_regex = bool(checked)
        self._on_find_text_changed(self.txt_find.text())

    def _set_find_error_state(self, error: Optional[str]) -> None:
        self._regex_error = error
        if error:
            self.txt_find.setStyleSheet(self._FIND_INPUT_ERROR_QSS)
            self.txt_find.setToolTip(f"Invalid regex: {error}")
            self.lbl_matches.setText("Invalid")
            self.lbl_matches.setStyleSheet("color: #fb7185;")
            self.btn_extract.setEnabled(False)
        else:
            self.txt_find.setStyleSheet(self._FIND_INPUT_NORMAL_QSS)
            self.txt_find.setToolTip("")
            self.btn_extract.setEnabled(bool(self.txt_find.text()))

    def _on_find_text_changed(self, text: str) -> None:
        """Re-scans document via regex_find_engine and updates non-destructive highlights."""
        if not text:
            self._matches = []
            self._current_match_index = -1
            self._truncated = False
            self._set_find_error_state(None)
            self.btn_extract.setEnabled(False)
            self.lbl_matches.setText("No results")
            self.lbl_matches.setStyleSheet("color: #858585;")
            self._clear_highlights()
            return

        result = find_all_matches(
            self.editor.toPlainText(),
            self.get_find_options(),
            max_matches=2000,
        )
        if result.error is not None:
            self._matches = []
            self._current_match_index = -1
            self._truncated = False
            self._set_find_error_state(result.error)
            self._clear_highlights()
            return

        self._set_find_error_state(None)
        self._truncated = bool(result.truncated)
        self._matches = [(sp.start, sp.end) for sp in result.spans]

        total = len(self._matches)
        if total == 0:
            self._current_match_index = -1
            self.lbl_matches.setText("0 of 0")
            self.lbl_matches.setStyleSheet("color: #f87171;")
            self._clear_highlights()
        else:
            cursor_pos = self.editor.textCursor().selectionStart()
            found_idx = 0
            for i, (start, _) in enumerate(self._matches):
                if start >= cursor_pos:
                    found_idx = i
                    break
            self._current_match_index = found_idx
            self._update_selection_and_counter()

    def _open_extract_menu(self) -> None:
        menu = IridescentGlassMenu(parent=self, animated=is_global_glass_menu_enabled())
        can_extract = bool(self.txt_find.text()) and self._regex_error is None

        act_copy = menu.addAction("Copy Matching Lines")
        act_copy.setEnabled(can_extract)
        act_copy.triggered.connect(self.extract_copy_matching)

        act_new_tab = menu.addAction("Extract Matching Lines to New Tab")
        act_new_tab.setEnabled(can_extract)
        act_new_tab.triggered.connect(self.extract_to_new_tab)

        menu.addSeparator()

        act_invert = menu.addAction("Copy Non-Matching Lines (Invert)")
        act_invert.setEnabled(can_extract)
        act_invert.triggered.connect(self.extract_copy_inverted)

        act_linenums = menu.addAction("Copy Matching Lines (With Line Numbers)")
        act_linenums.setEnabled(can_extract)
        act_linenums.triggered.connect(self.extract_copy_with_line_numbers)

        pos = self.btn_extract.mapToGlobal(QPoint(0, self.btn_extract.height() + 2))
        try:
            menu.exec(pos)
        finally:
            menu.deleteLater()

    def _run_extract(self, *, invert: bool = False, include_line_numbers: bool = False) -> tuple[str, int, Optional[str]]:
        return extract_matching_lines(
            self.editor.toPlainText(),
            self.get_find_options(),
            invert=invert,
            include_line_numbers=include_line_numbers,
        )

    def extract_copy_matching(self) -> int:
        text, count, err = self._run_extract(invert=False, include_line_numbers=False)
        if err is not None:
            self._show_status(f"Invalid regex: {err}")
            return 0
        QApplication.clipboard().setText(text)
        noun = "line" if count == 1 else "lines"
        self._show_status(f"Copied {count} matching {noun}")
        return count

    def extract_copy_inverted(self) -> int:
        text, count, err = self._run_extract(invert=True, include_line_numbers=False)
        if err is not None:
            self._show_status(f"Invalid regex: {err}")
            return 0
        QApplication.clipboard().setText(text)
        noun = "line" if count == 1 else "lines"
        self._show_status(f"Copied {count} non-matching {noun}")
        return count

    def extract_copy_with_line_numbers(self) -> int:
        text, count, err = self._run_extract(invert=False, include_line_numbers=True)
        if err is not None:
            self._show_status(f"Invalid regex: {err}")
            return 0
        QApplication.clipboard().setText(text)
        noun = "line" if count == 1 else "lines"
        self._show_status(f"Copied {count} matching {noun} with line numbers")
        return count

    def extract_to_new_tab(self) -> int:
        text, count, err = self._run_extract(invert=False, include_line_numbers=False)
        if err is not None:
            self._show_status(f"Invalid regex: {err}")
            return 0
        title_hint = f"Extract: {self.txt_find.text().strip()[:32]}"
        self.extract_to_new_tab_requested.emit(title_hint, text)
        win = self.editor.window() if self.editor is not None else None
        if win is not None and hasattr(win, "create_extracted_ticket_tab"):
            win.create_extracted_ticket_tab(title_hint, text)
        noun = "line" if count == 1 else "lines"
        self._show_status(f"Extracted {count} matching {noun} to new tab")
        return count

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
        suffix = "+" if self._truncated else ""
        self.lbl_matches.setText(f"{self._current_match_index + 1} of {total}{suffix}")
        self.lbl_matches.setStyleSheet("color: #4ade80;")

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

    def _set_replace_error(self, error: Optional[str]) -> None:
        if error:
            self.txt_replace.setStyleSheet(self._FIND_INPUT_ERROR_QSS)
            self.txt_replace.setToolTip(f"Invalid replacement: {error}")
            self._show_status(f"Invalid replacement: {error}")
        else:
            self.txt_replace.setStyleSheet(self._FIND_INPUT_NORMAL_QSS)
            self.txt_replace.setToolTip("")

    def replace_current(self) -> None:
        """Replaces the active match using evaluate_replacement() and moves to next match."""
        if not self._matches or self._current_match_index < 0:
            return

        pattern, err = compile_find_pattern(self.get_find_options())
        if err is not None or pattern is None:
            self._set_find_error_state(err)
            return

        prev_focus = QApplication.focusWidget()
        replacement_template = self.txt_replace.text()
        start, end = self._matches[self._current_match_index]
        doc_text = self.editor.toPlainText().replace("\u2029", "\n")
        slice_text = doc_text[start:end]
        if "\ufffc" in slice_text:
            return

        if self._use_regex:
            match_obj = pattern.search(doc_text, start, end)
            if match_obj is None:
                return
            replaced_text, r_err = evaluate_replacement(match_obj, replacement_template, use_regex=True)
            if r_err is not None:
                self._set_replace_error(r_err)
                return
        else:
            replaced_text = replacement_template

        self._set_replace_error(None)
        cursor = self.editor.textCursor()
        setattr(self.editor, "_find_in_progress", True)
        try:
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            cursor.insertText(replaced_text)
            self.editor.setTextCursor(cursor)
        finally:
            setattr(self.editor, "_find_in_progress", False)

        self._on_find_text_changed(self.txt_find.text())
        if prev_focus is not None and (prev_focus is self or self.isAncestorOf(prev_focus)):
            prev_focus.setFocus(Qt.OtherFocusReason)

    def replace_all(self) -> None:
        """Replaces all matches atomically in a single Ctrl+Z undo step."""
        if not self._matches:
            return

        pattern, err = compile_find_pattern(self.get_find_options())
        if err is not None or pattern is None:
            self._set_find_error_state(err)
            return

        prev_focus = QApplication.focusWidget()
        replacement_template = self.txt_replace.text()
        doc_text = self.editor.toPlainText().replace("\u2029", "\n")

        # Pre-evaluate all replacements so an invalid backreference aborts cleanly before editing
        edits: List[Tuple[int, int, str]] = []
        for start, end in self._matches:
            if "\ufffc" in doc_text[start:end]:
                continue
            if self._use_regex:
                match_obj = pattern.search(doc_text, start, end)
                if match_obj is None:
                    continue
                repl_val, r_err = evaluate_replacement(match_obj, replacement_template, use_regex=True)
                if r_err is not None:
                    self._set_replace_error(r_err)
                    return
            else:
                repl_val = replacement_template
            edits.append((start, end, repl_val))

        if not edits:
            return

        self._set_replace_error(None)
        cursor = self.editor.textCursor()
        setattr(self.editor, "_find_in_progress", True)
        try:
            cursor.beginEditBlock()
            for start, end, repl_val in reversed(edits):
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                cursor.insertText(repl_val)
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
                if key == Qt.Key_W and (mods & Qt.AltModifier):
                    self.btn_whole_word.toggle()
                    return True
                if key == Qt.Key_R and (mods & Qt.AltModifier):
                    self.btn_regex.toggle()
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


FindBar = FindReplaceBar
