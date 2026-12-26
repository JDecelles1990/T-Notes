"""Reusable Active Ticket right-side pane shared across M365, History, and Company Directory."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.constants import LOG_BADGES, TICKET_SKELETONS
from src.ui.components.cyber_popup_chrome import pick_cyber_color
from src.ui.components.editor import TechPadEditor
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.components.template_menu import build_templates_menu


class HoverToolButton(QToolButton):
    """QToolButton that displays its popup menu on hover or click."""

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        menu = self.menu()
        if menu and not menu.isVisible() and self.isEnabled():
            menu.popup(self.mapToGlobal(QPoint(0, self.height())))


class ActiveTicketSidebar(QGroupBox):
    """Shared Active Ticket Notes sidebar with live bidirectional document sync."""

    note_modified = Signal(int)                  # Emits scratchpad_id
    save_requested = Signal(int)                 # Emits scratchpad_id
    status_message_requested = Signal(str, int)  # Emits (message, timeout_ms)
    send_default_email_requested = Signal()      # Emits to open default email client
    edit_template_requested = Signal(object)     # Emits template ref dict when inline ✏️ is clicked
    close_requested = Signal()                   # Emits when optional corner close button is clicked

    _DEFAULT_HEADER_CARD_STYLE = """
        QWidget#ticketHeaderCard {
            background-color: #21262d;
            border: 1px solid #30363d;
            border-radius: 4px;
        }
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        image_service=None,
        scratchpad_service=None,
        min_width: int = 240,
        show_close_button: bool = False,
        header_card_style: Optional[str] = None,
        lazy_editor: bool = False,
    ) -> None:
        super().__init__("Active Ticket Notes", parent)
        self.image_service = image_service
        self.scratchpad_service = scratchpad_service
        self._active_editor: Optional[TechPadEditor] = None
        self._synced_source_editor: Optional[TechPadEditor] = None
        self._syncing_active_editor: bool = False
        self._stopwatch = None
        self._current_ticket_number: str = ""
        self._ticket_editor: Optional[TechPadEditor] = None

        self.setMinimumWidth(min_width)
        sidebar_layout = QVBoxLayout(self)
        self._sidebar_layout = sidebar_layout
        sidebar_layout.setContentsMargins(6, 10, 6, 6)
        sidebar_layout.setSpacing(4)

        # 1. Header Card (Ticket metadata, quick actions, stopwatch)
        self.ticket_header_card = QWidget(self)
        self.ticket_header_card.setObjectName("ticketHeaderCard")
        self.ticket_header_card.setStyleSheet(header_card_style or self._DEFAULT_HEADER_CARD_STYLE)
        header_card_layout = QVBoxLayout(self.ticket_header_card)
        header_card_layout.setContentsMargins(6, 6, 6, 6)
        header_card_layout.setSpacing(4)

        id_client_row = QHBoxLayout()
        id_client_row.setContentsMargins(0, 0, 0, 0)
        id_client_row.setSpacing(4)

        self.lbl_ticket_id = QLabel("#INC-000", self.ticket_header_card)
        self.lbl_ticket_id.setStyleSheet(
            "font-weight: bold; font-size: 11px; color: #58a6ff; "
            "background-color: #161b22; border: 1px solid #30363d; "
            "border-radius: 3px; padding: 1px 5px;"
        )
        id_client_row.addWidget(self.lbl_ticket_id)

        self.lbl_vip_badge = QLabel("⭐ VIP", self.ticket_header_card)
        self.lbl_vip_badge.setObjectName("lblSidebarVipBadge")
        self.lbl_vip_badge.setToolTip("VIP requester on this ticket")
        self.lbl_vip_badge.setStyleSheet(
            "font-weight: 700; font-size: 9.5px; color: #fde047; "
            "background-color: rgba(234, 179, 8, 0.18); "
            "border: 1px solid rgba(250, 204, 21, 0.65); "
            "border-radius: 6px; padding: 1px 5px;"
        )
        self.lbl_vip_badge.setVisible(False)
        id_client_row.addWidget(self.lbl_vip_badge)

        self.lbl_ticket_client = QLabel("Client: N/A", self.ticket_header_card)
        self.lbl_ticket_client.setStyleSheet("color: #8b949e; font-size: 11px;")
        id_client_row.addWidget(self.lbl_ticket_client)
        id_client_row.addStretch(1)

        corner_btn_style = """
            QToolButton {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;
                color: #c9d1d9; font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', Consolas, sans-serif;
                font-size: 11px; font-weight: bold; padding: 1px 2px;
            }
            QToolButton:hover { background-color: #30363d; border-color: #58a6ff; color: #ffffff; }
            QToolButton:pressed { background-color: #1f6feb; color: #ffffff; }
            QToolButton::menu-indicator { image: none; width: 0px; }
        """

        self.btn_template = QToolButton(self.ticket_header_card)
        self.btn_template.setText("🗒️")
        self.btn_template.setFixedSize(26, 22)
        self.btn_template.setPopupMode(QToolButton.InstantPopup)
        self.btn_template.setToolTip("Insert Structured Ticket Template (Ctrl+Alt+S)")
        self.btn_template.setStyleSheet(corner_btn_style)
        self.update_templates_menu()
        id_client_row.addWidget(self.btn_template)

        self.btn_copy_note = QToolButton(self.ticket_header_card)
        self.btn_copy_note.setText("📋")
        self.btn_copy_note.setFixedSize(26, 22)
        self.btn_copy_note.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_copy_note.setToolTip(
            "Copy Note: Click to copy rich note (Ctrl+Shift+C), or open menu for clean PSA export (Ctrl+Alt+N)"
        )
        self.btn_copy_note.setStyleSheet(corner_btn_style)
        copy_menu = IridescentGlassMenu(parent=self.btn_copy_note)
        act_copy_rich = copy_menu.addAction("📋 Copy Formatted Note (Rich Text & Images)")
        act_copy_rich.triggered.connect(self._copy_formatted_note)
        act_copy_clean = copy_menu.addAction("📤 Copy Clean Note for Ticket Tool")
        act_copy_clean.triggered.connect(self._copy_clean_note)
        act_export_file = copy_menu.addAction("💾 Export Note (T-Notes Folder)")
        act_export_file.triggered.connect(self._export_active_ticket_file)
        copy_menu.addSeparator()
        act_send_email = copy_menu.addAction("📧 Send Active Ticket to Default Email")
        act_send_email.triggered.connect(self.send_default_email_requested.emit)
        self.btn_copy_note.setMenu(copy_menu)
        self.btn_copy_note.clicked.connect(self._copy_formatted_note)
        id_client_row.addWidget(self.btn_copy_note)

        self.btn_more = HoverToolButton(self.ticket_header_card)
        self.btn_more.setText("...")
        self.btn_more.setFixedSize(26, 22)
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        self.btn_more.setToolTip("Text Features & Formatting (Click or Hover)")
        self.btn_more.setStyleSheet(corner_btn_style)
        self.menu_text_features = IridescentGlassMenu(parent=self.btn_more)
        self.btn_more.setMenu(self.menu_text_features)
        id_client_row.addWidget(self.btn_more)

        self.btn_close: Optional[QToolButton] = None
        if show_close_button:
            self.btn_close = QToolButton(self.ticket_header_card)
            self.btn_close.setText("✕")
            self.btn_close.setFixedSize(22, 22)
            self.btn_close.setToolTip("Hide Active Ticket Pane")
            self.btn_close.setAccessibleName("Hide Active Ticket Pane")
            self.btn_close.setStyleSheet(corner_btn_style)
            self.btn_close.clicked.connect(self.close_requested.emit)
            id_client_row.addWidget(self.btn_close)

        # Actions inside self.menu_text_features
        self.act_bold = self.menu_text_features.addAction("B  Bold (Ctrl+B)")
        self.act_bold.setCheckable(True)
        self.act_bold.triggered.connect(self._toggle_bold)

        self.act_italic = self.menu_text_features.addAction("I   Italic (Ctrl+I)")
        self.act_italic.setCheckable(True)
        self.act_italic.triggered.connect(self._toggle_italic)

        self.act_underline = self.menu_text_features.addAction("U  Underline (Ctrl+U)")
        self.act_underline.setCheckable(True)
        self.act_underline.triggered.connect(self._toggle_underline)

        self.menu_text_features.addSeparator()

        self.act_color = self.menu_text_features.addAction("🎨 Text Color... (Ctrl+Alt+X)")
        self.act_color.triggered.connect(self._pick_text_color)

        self.act_highlight = self.menu_text_features.addAction("🖍️ Highlight Color... (Ctrl+Alt+H)")
        self.act_highlight.triggered.connect(self._pick_highlight_color)

        self.act_code = self.menu_text_features.addAction("</> Monospace Code Block (Ctrl+Alt+C)")
        self.act_code.triggered.connect(self._insert_code_block)

        self.menu_text_features.addSeparator()

        self.menu_badge = self.menu_text_features.addMenu("🏷️ Log Badges")
        for tag_key, info in LOG_BADGES.items():
            b_act = self.menu_badge.addAction(info["label"])
            b_act.triggered.connect(lambda checked=False, k=tag_key: self._insert_badge(k))

        self.menu_text_features.addSeparator()

        self.act_checklist = self.menu_text_features.addAction("☑ Checkbox (Ctrl+Alt+L)")
        self.act_checklist.triggered.connect(self._insert_checklist)

        self.act_timestamp = self.menu_text_features.addAction("🕒 Current Timestamp (F5)")
        self.act_timestamp.triggered.connect(self._insert_timestamp)

        self.act_image = self.menu_text_features.addAction("🖼️ Insert Image File... (Ctrl+Alt+I)")
        self.act_image.triggered.connect(self._insert_image)

        # Backward compatibility aliases for existing tests/references
        for act in (
            self.act_bold,
            self.act_italic,
            self.act_underline,
            self.act_color,
            self.act_highlight,
            self.act_code,
            self.act_checklist,
            self.act_timestamp,
            self.act_image,
        ):
            act.click = act.trigger  # type: ignore[attr-defined]

        self.btn_bold = self.act_bold
        self.btn_italic = self.act_italic
        self.btn_underline = self.act_underline
        self.btn_color = self.act_color
        self.btn_highlight = self.act_highlight
        self.btn_code = self.act_code
        self.btn_checklist = self.act_checklist
        self.btn_timestamp = self.act_timestamp
        self.btn_image = self.act_image
        self.btn_badge = self.menu_badge
        self.btn_badge.menu = lambda: self.menu_badge  # type: ignore[attr-defined]

        header_card_layout.addLayout(id_client_row)

        self.lbl_ticket_subject = QLabel("Subject: N/A", self.ticket_header_card)
        self.lbl_ticket_subject.setStyleSheet("color: #c9d1d9; font-size: 11px;")
        self.lbl_ticket_subject.setWordWrap(True)
        header_card_layout.addWidget(self.lbl_ticket_subject)

        stopwatch_row = QHBoxLayout()
        stopwatch_row.setContentsMargins(0, 0, 0, 0)
        stopwatch_row.setSpacing(4)

        self.lbl_sidebar_stopwatch = QLabel("⏱️ 00:00:00", self.ticket_header_card)
        self.lbl_sidebar_stopwatch.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace; font-size: 12px; "
            "font-weight: bold; color: #58a6ff; padding: 2px 4px; "
            "background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;"
        )
        self.lbl_sidebar_stopwatch.setToolTip("Active ticket troubleshooting stopwatch")
        stopwatch_row.addWidget(self.lbl_sidebar_stopwatch, 1)

        self.btn_sidebar_stopwatch_toggle = QToolButton(self.ticket_header_card)
        self.btn_sidebar_stopwatch_toggle.setText("▶")
        self.btn_sidebar_stopwatch_toggle.setFixedSize(26, 22)
        self.btn_sidebar_stopwatch_toggle.setToolTip("Start / Pause Stopwatch")
        self.btn_sidebar_stopwatch_toggle.setStyleSheet("""
            QToolButton {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;
                font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', sans-serif;
                font-size: 11px; color: #58a6ff; font-weight: bold;
            }
            QToolButton:hover { background-color: #30363d; border-color: #58a6ff; color: #79c0ff; }
        """)
        self.btn_sidebar_stopwatch_toggle.clicked.connect(self._toggle_stopwatch)
        stopwatch_row.addWidget(self.btn_sidebar_stopwatch_toggle)

        self.btn_sidebar_stopwatch_reset = QToolButton(self.ticket_header_card)
        self.btn_sidebar_stopwatch_reset.setText("↺")
        self.btn_sidebar_stopwatch_reset.setFixedSize(26, 22)
        self.btn_sidebar_stopwatch_reset.setToolTip("Reset Timer to 00:00:00")
        self.btn_sidebar_stopwatch_reset.setStyleSheet("""
            QToolButton {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;
                font-family: 'Segoe UI Symbol', 'Segoe UI Emoji', sans-serif;
                font-size: 12px; color: #8b949e; font-weight: bold;
            }
            QToolButton:hover { background-color: #30363d; border-color: #f85149; color: #f85149; }
        """)
        self.btn_sidebar_stopwatch_reset.clicked.connect(self._reset_stopwatch)
        stopwatch_row.addWidget(self.btn_sidebar_stopwatch_reset)

        header_card_layout.addLayout(stopwatch_row)
        sidebar_layout.addWidget(self.ticket_header_card)

        if not lazy_editor:
            self.ensure_ticket_editor()

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles ActiveTicketSidebar header card, labels, buttons, and stopwatch for theme."""
        from src.ui.styles.theme_qss import build_active_ticket_sidebar_stylesheets

        styles = build_active_ticket_sidebar_stylesheets(theme_mode)
        if hasattr(self, "ticket_header_card"):
            self.ticket_header_card.setStyleSheet(styles["header_card"])
        if hasattr(self, "lbl_ticket_id"):
            self.lbl_ticket_id.setStyleSheet(styles["ticket_id"])
        if hasattr(self, "lbl_ticket_client"):
            self.lbl_ticket_client.setStyleSheet(styles["ticket_client"])
        if hasattr(self, "lbl_ticket_subject"):
            self.lbl_ticket_subject.setStyleSheet(styles["ticket_subject"])
        if hasattr(self, "lbl_sidebar_stopwatch"):
            self.lbl_sidebar_stopwatch.setStyleSheet(styles["stopwatch_lbl"])
        if hasattr(self, "btn_sidebar_stopwatch_toggle"):
            self.btn_sidebar_stopwatch_toggle.setStyleSheet(styles["btn_sw_toggle"])
        if hasattr(self, "btn_sidebar_stopwatch_reset"):
            self.btn_sidebar_stopwatch_reset.setStyleSheet(styles["btn_sw_reset"])
        for attr in ("btn_template", "btn_copy_note", "btn_more", "btn_close"):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.setStyleSheet(styles["corner_btn"])

    @property
    def ticket_editor(self) -> Optional[TechPadEditor]:
        return self._ticket_editor

    def ensure_ticket_editor(self) -> TechPadEditor:
        """Lazily creates and adds the shared sidebar TechPadEditor on first use."""
        if self._ticket_editor is None:
            ed = TechPadEditor(
                scratchpad_id=0,
                image_service=self.image_service,
                parent=self,
            )
            ed.setProperty("_is_secondary_sidebar_editor", True)
            ed.setLineWrapMode(TechPadEditor.LineWrapMode.WidgetWidth)
            ed.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            ed.setPlaceholderText("Ticket notes...")
            ed.currentCharFormatChanged.connect(self._update_format_states)
            ed.content_modified.connect(self._on_editor_content_modified)
            self._sidebar_layout.addWidget(ed, 1)
            self._ticket_editor = ed
        return self._ticket_editor

    def bind_ticket(
        self,
        editor: Optional[TechPadEditor],
        ticket_data: Optional[dict] = None,
        scratchpad_service=None,
        image_service=None,
        stopwatch=None,
    ) -> None:
        """Binds an active ticket editor and metadata into this sidebar."""
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        ticket_ed = self.ensure_ticket_editor()
        if image_service is not None:
            self.image_service = image_service
            ticket_ed.image_service = image_service

        if self._stopwatch is not None:
            try:
                self._stopwatch.time_updated.disconnect(self._on_stopwatch_tick)
            except (RuntimeError, TypeError):
                pass
        self._stopwatch = stopwatch
        if self._stopwatch is not None:
            self._stopwatch.time_updated.connect(self._on_stopwatch_tick)
            self._update_stopwatch_ui()

        self._disconnect_active_editor_sync()
        self._active_editor = editor
        if editor is None:
            self._current_ticket_number = ""
            self.lbl_ticket_id.setText("No Ticket")
            self.lbl_vip_badge.setVisible(False)
            self.lbl_ticket_client.setText("Client: N/A")
            self.lbl_ticket_subject.setText("No active ticket open")
            self.btn_template.setEnabled(False)
            self.btn_copy_note.setEnabled(False)
            self.btn_more.setEnabled(False)
            ticket_ed.blockSignals(True)
            try:
                ticket_ed.setDocument(QTextDocument(ticket_ed))
                ticket_ed.setReadOnly(True)
                ticket_ed.setEnabled(False)
                ticket_ed.setPlaceholderText("No active ticket open")
                ticket_ed.setPlainText("")
            finally:
                ticket_ed.blockSignals(False)
            return

        self.btn_template.setEnabled(True)
        self.btn_copy_note.setEnabled(True)
        self.btn_more.setEnabled(True)
        ticket_ed.setReadOnly(False)
        ticket_ed.setEnabled(True)
        ticket_ed.setPlaceholderText("Ticket notes...")
        if ticket_ed.document() is editor.document():
            ticket_ed.setDocument(QTextDocument(ticket_ed))
        win = self.window()
        if not ticket_ed.property("_ac_dict_wired") and win is not None and hasattr(win, "_on_add_custom_dictionary_term"):
            ticket_ed.setProperty("_ac_dict_wired", True)
            ticket_ed.add_custom_dictionary_requested.connect(win._on_add_custom_dictionary_term)
        if not ticket_ed.property("_sc_ignore_wired") and win is not None and hasattr(win, "_on_spellcheck_word_ignored"):
            ticket_ed.setProperty("_sc_ignore_wired", True)
            ticket_ed.spellcheck_word_ignored.connect(win._on_spellcheck_word_ignored)
        if hasattr(editor, "get_autocomplete_config"):
            ticket_ed.apply_autocomplete_config(editor.get_autocomplete_config())
        if hasattr(editor, "_spellcheck_company_provider"):
            ticket_ed.set_spellcheck_company_provider(editor._spellcheck_company_provider)
        if hasattr(editor, "get_spellcheck_config"):
            ticket_ed.apply_spellcheck_config(editor.get_spellcheck_config())
        ticket_ed.apply_synced_html(
            editor.toHtml(),
            scratchpad_id=editor.scratchpad_id,
            in_memory_images=editor.in_memory_images,
            in_memory_image_edits=getattr(editor, "in_memory_image_edits", None),
        )
        editor.content_modified.connect(self._sync_from_active_editor)
        self._synced_source_editor = editor

        ticket = ticket_data or (
            self.scratchpad_service.get_ticket(editor.scratchpad_id) if self.scratchpad_service else None
        ) or {}
        self.refresh_metadata(ticket)

    set_active_ticket = bind_ticket

    def refresh_metadata(
        self,
        ticket_data: Optional[dict],
        *,
        is_vip_requester: Optional[bool] = None,
    ) -> None:
        """Updates badge, VIP pill, client, and subject labels without resetting editor text or cursor."""
        ticket = ticket_data or {}
        t_num = ticket.get("ticket_number", "")
        self._current_ticket_number = t_num
        client = ticket.get("client_name", "") or "N/A"
        title = ticket.get("title", "") or "N/A"

        self.lbl_ticket_id.setText(f"#{t_num}" if t_num else "Ticket")
        self.lbl_ticket_client.setText(f"Client: {client}")
        self.lbl_ticket_subject.setText(f"Subject: {title}")

        vip_flag = is_vip_requester
        if vip_flag is None:
            tid = ticket.get("id")
            if tid and self.scratchpad_service is not None and hasattr(self.scratchpad_service, "is_ticket_vip_requester"):
                try:
                    vip_flag = bool(self.scratchpad_service.is_ticket_vip_requester(int(tid)))
                except Exception:
                    vip_flag = False
            else:
                vip_flag = bool(ticket.get("is_vip_requester", False))
        self.lbl_vip_badge.setVisible(bool(vip_flag))

    def unbind_ticket(self) -> None:
        """Detaches safely without mutating or destroying the source editor's QTextDocument."""
        self._disconnect_active_editor_sync()
        self._active_editor = None
        if self._ticket_editor is not None:
            self._ticket_editor.blockSignals(True)
            try:
                self._ticket_editor.setDocument(QTextDocument(self._ticket_editor))
                self._ticket_editor.setReadOnly(True)
                self._ticket_editor.setEnabled(False)
            finally:
                self._ticket_editor.blockSignals(False)

    unbind_active_ticket = unbind_ticket

    def _disconnect_active_editor_sync(self) -> None:
        if self._synced_source_editor is not None:
            try:
                self._synced_source_editor.content_modified.disconnect(self._sync_from_active_editor)
            except (RuntimeError, TypeError):
                pass
            self._synced_source_editor = None

    def _sync_from_active_editor(self, scratchpad_id: int) -> None:
        if self._syncing_active_editor or self._active_editor is None or self._ticket_editor is None:
            return
        if self._active_editor.scratchpad_id != scratchpad_id:
            return
        self._syncing_active_editor = True
        try:
            self._ticket_editor.apply_synced_html(
                self._active_editor.toHtml(),
                scratchpad_id=scratchpad_id,
                in_memory_images=self._active_editor.in_memory_images,
                in_memory_image_edits=getattr(self._active_editor, "in_memory_image_edits", None),
            )
        finally:
            self._syncing_active_editor = False

    def _on_editor_content_modified(self, scratchpad_id: int) -> None:
        if (
            not self._syncing_active_editor
            and self._active_editor is not None
            and self._ticket_editor is not None
            and self._active_editor.scratchpad_id == scratchpad_id
        ):
            self._syncing_active_editor = True
            try:
                self._active_editor.apply_synced_html(
                    self._ticket_editor.toHtml(),
                    scratchpad_id=scratchpad_id,
                    in_memory_images=self._ticket_editor.in_memory_images,
                    in_memory_image_edits=getattr(self._ticket_editor, "in_memory_image_edits", None),
                )
            finally:
                self._syncing_active_editor = False
        self.note_modified.emit(scratchpad_id)

    def _on_stopwatch_tick(self, _sid: int, _elapsed_seconds: int) -> None:
        self._update_stopwatch_ui()

    def _update_stopwatch_ui(self) -> None:
        if self._stopwatch:
            self.lbl_sidebar_stopwatch.setText(self._stopwatch.lbl_time.text())
            self.btn_sidebar_stopwatch_toggle.setText(self._stopwatch.btn_toggle.text())

    def _toggle_stopwatch(self) -> None:
        if self._stopwatch:
            self._stopwatch.toggle_timer()
            self._update_stopwatch_ui()

    def _reset_stopwatch(self) -> None:
        if self._stopwatch:
            self._stopwatch.reset_timer()
            self._update_stopwatch_ui()

    def _update_format_states(self, fmt: QTextCharFormat) -> None:
        self.act_bold.setChecked(fmt.fontWeight() == QFont.Bold)
        self.act_italic.setChecked(fmt.fontItalic())
        self.act_underline.setChecked(fmt.fontUnderline())

    @staticmethod
    def _apply_char_format(ed: TechPadEditor, cursor: QTextCursor, fmt: QTextCharFormat) -> None:
        if cursor.hasSelection():
            cursor.mergeCharFormat(fmt)
            ed.setTextCursor(cursor)
        ed.mergeCurrentCharFormat(fmt)
        ed.setFocus()

    def _toggle_bold(self) -> None:
        ed = self.ensure_ticket_editor()
        cursor = ed.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if self.act_bold.isChecked() else QFont.Normal)
        self._apply_char_format(ed, cursor, fmt)

    def _toggle_italic(self) -> None:
        ed = self.ensure_ticket_editor()
        cursor = ed.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontItalic(self.act_italic.isChecked())
        self._apply_char_format(ed, cursor, fmt)

    def _toggle_underline(self) -> None:
        ed = self.ensure_ticket_editor()
        cursor = ed.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontUnderline(self.act_underline.isChecked())
        self._apply_char_format(ed, cursor, fmt)

    def _pick_text_color(self) -> None:
        ed = self.ensure_ticket_editor()
        cursor = ed.textCursor()
        color = pick_cyber_color(Qt.white, self, "Select Text Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            self._apply_char_format(ed, cursor, fmt)
        else:
            ed.setFocus()

    def _pick_highlight_color(self) -> None:
        ed = self.ensure_ticket_editor()
        cursor = ed.textCursor()
        color = pick_cyber_color(QColor("#264f78"), self, "Select Highlight Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setBackground(color)
            self._apply_char_format(ed, cursor, fmt)
        else:
            ed.setFocus()

    def _insert_code_block(self) -> None:
        ed = self.ensure_ticket_editor()
        ed._insert_code_block()
        ed.setFocus()

    def _insert_badge(self, tag_key: str) -> None:
        ed = self.ensure_ticket_editor()
        info = LOG_BADGES.get(tag_key)
        if not info:
            return
        badge_html = (
            f'&nbsp;<span style="background-color: {info["bg_color"]}; color: {info["text_color"]}; '
            f'border: 1px solid {info["border_color"]}; border-radius: 3px; padding: 2px 6px; '
            f'font-weight: bold; font-size: 11px;">{info["label"]}</span>&nbsp;'
        )
        ed.textCursor().insertHtml(badge_html)
        ed.setFocus()

    def _insert_checklist(self) -> None:
        ed = self.ensure_ticket_editor()
        ed.insert_checklist_item()
        ed.setFocus()

    def _insert_timestamp(self) -> None:
        ed = self.ensure_ticket_editor()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ed.textCursor().insertHtml(f"<strong>[{now_str}]</strong> ")
        ed.setFocus()

    def _insert_image(self) -> None:
        ed = self.ensure_ticket_editor()
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Screenshot or Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if file_path:
            with open(file_path, "rb") as f:
                data = f.read()
            ed.insert_embedded_image(data)
        ed.setFocus()

    def _insert_template(self, skeleton_name: str) -> None:
        ed = self.ensure_ticket_editor()
        if self.scratchpad_service:
            snippet = self.scratchpad_service.get_skeleton_html(skeleton_name)
        else:
            snippet = TICKET_SKELETONS.get(skeleton_name, "")
        if snippet:
            if hasattr(ed, "insert_template_html"):
                ed.insert_template_html(snippet)
            else:
                ed.textCursor().insertHtml(snippet)
        ed.setFocus()

    def update_templates_menu(
        self,
        custom_templates: Optional[list] = None,
        builtin_templates: Optional[list] = None,
    ) -> None:
        """Updates the sidebar template menu with built-in and custom templates, Edit buttons, and previews."""
        if not hasattr(self, "btn_template"):
            return
        template_menu = build_templates_menu(
            self.btn_template,
            builtin_templates=builtin_templates,
            custom_templates=custom_templates,
            on_insert=self._insert_template,
            on_edit=self.edit_template_requested.emit,
            on_add_new=None,
        )
        self.btn_template.setMenu(template_menu)

    def _copy_formatted_note(self) -> None:
        ed = self.ensure_ticket_editor()
        if self._active_editor:
            self.save_requested.emit(ed.scratchpad_id)
            ed.copy_formatted_note()
            t_label = f"#{self._current_ticket_number}".strip() if self._current_ticket_number else ""
            msg = (
                f"✓ Copied formatted note ({t_label}) with rich text & images to clipboard!"
                if t_label
                else "✓ Copied formatted note with rich text & images to clipboard!"
            )
            self.status_message_requested.emit(msg, 3500)

    def _copy_clean_note(self) -> None:
        ed = self.ensure_ticket_editor()
        if self._active_editor:
            self.save_requested.emit(ed.scratchpad_id)
            if self.scratchpad_service:
                clean_text = self.scratchpad_service.export_as_plain_ticket_note(ed.scratchpad_id)
            else:
                clean_text = ed.toPlainText()
            QApplication.clipboard().setText(clean_text)
            t_label = f"#{self._current_ticket_number}".strip() if self._current_ticket_number else ""
            msg = (
                f"✓ Copied clean note ({t_label}) for ticketing system to clipboard!"
                if t_label
                else "✓ Copied clean note for ticketing system to clipboard!"
            )
            self.status_message_requested.emit(msg, 3500)

    def _export_active_ticket_file(self) -> None:
        ed = self.ensure_ticket_editor()
        if self._active_editor:
            self.save_requested.emit(ed.scratchpad_id)
            clean_text = ed.toPlainText().replace("\uFFFC", "")
            clean_text = re.sub(r"\n{3,}", "\n\n", clean_text).strip()
            if self.scratchpad_service:
                try:
                    file_path, filename = self.scratchpad_service.export_ticket_to_file(
                        scratchpad_id=ed.scratchpad_id,
                        text_content=clean_text,
                    )
                    t_label = f"#{self._current_ticket_number}".strip() if self._current_ticket_number else ""
                    rel_path = f"{file_path.parent.name}/{filename}"
                    msg = (
                        f"✓ Exported note ({t_label}) to T-Notes/{rel_path}"
                        if t_label
                        else f"✓ Exported note to T-Notes/{rel_path}"
                    )
                    self.status_message_requested.emit(msg, 4000)
                except Exception as e:
                    self.status_message_requested.emit(f"Export Failed: {e}", 4000)
