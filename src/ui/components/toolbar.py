"""Formatting micro-toolbar for technician rich-text editing with shortcuts, opacity slider, and settings."""

from datetime import datetime
from typing import Callable, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QKeySequence, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QToolBar,
    QToolButton,
    QWidget,
)
from src.core.constants import LOG_BADGES, TICKET_SKELETONS
from src.ui.components.cyber_popup_chrome import pick_cyber_color
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.components.stopwatch_widget import TicketStopwatchWidget
from src.ui.components.table_grid_picker import TableGridPickerPopup
from src.ui.components.template_menu import build_templates_menu


class TechPadToolBar(QToolBar):
    """Two-row technician formatting and system toolbar with zero overflow button."""

    image_requested = Signal()
    timestamp_requested = Signal()
    skeleton_selected = Signal(str)
    add_template_requested = Signal()   # Emits when '🔳 Add a new template' is clicked
    edit_template_requested = Signal(object)  # Emits template ref dict when inline ✏️ is clicked
    copy_formatted_requested = Signal() # Emits when rich formatted copy requested
    export_note_requested = Signal()
    export_file_requested = Signal()     # Emits when 'Export Note' to file is clicked
    export_two_panes_requested = Signal()    # Emits when 'Export Active Notes (2 Pane Folders)' clicked
    export_all_active_requested = Signal()   # Emits when 'Export All Active Tickets (Both Panes)' clicked
    export_all_zip_requested = Signal()      # Emits when 'Export All Notes (ZIP)...' clicked
    export_active_html_requested = Signal()  # Emits when 'Export Active Ticket (HTML)' clicked
    print_active_requested = Signal()        # Emits when 'Print Active Ticket (Ctrl+P)' clicked
    export_split_html_requested = Signal()   # Emits when 'Export Split View (HTML)' clicked
    print_split_requested = Signal()         # Emits when 'Print Split View (Ctrl+Shift+P)' clicked
    copy_client_email_requested = Signal(str)  # Emits language ('en' or 'fr')
    copy_psa_note_requested = Signal(str)      # Emits language ('en' or 'fr')
    send_default_email_requested = Signal()    # Emits to open default email client for active ticket
    summary_dialog_requested = Signal()        # Emits to open interactive summary dialog
    code_block_requested = Signal()
    table_requested = Signal(int, int, bool)  # Emits (rows, cols, has_header)
    checklist_requested = Signal()      # Emits when checklist button clicked
    split_view_requested = Signal()     # Emits when split view toggle clicked
    compare_split_requested = Signal()  # Emits when Compare Split Panes (⇄) toggle clicked
    mini_hud_requested = Signal()       # Emits when Always-on-Top Mini-HUD toggle clicked
    opacity_changed = Signal(int)       # Emits opacity value (60 to 100)
    history_requested = Signal()        # Emits when history button clicked
    settings_requested = Signal()       # Emits when gear icon clicked
    m365_requested = Signal()           # Workspace navigation only
    command_palette_requested = Signal() # Emits when 🔍 palette button clicked
    quick_tools_requested = Signal()     # Emits when ⚡ quick-tools button clicked
    translate_requested = Signal(bool)   # Emits append_below flag (True on Shift+Click)
    ocr_requested = Signal()             # Emits when 📷 Screenshot OCR is clicked
    kaomoji_requested = Signal(bool)     # Emits alternate_mode flag (True on Shift+Click for opposite color mode)
    next_steps_requested = Signal(bool)  # Emits offline_only flag (True on Shift+Click)
    pii_scrubber_requested = Signal(bool) # Emits instant_copy flag (True on Shift+Click)
    guideit_requested = Signal()         # Emits when 📖 GuideIT button clicked

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("Formatting", parent)
        self.setMovable(False)
        self.setFloatable(False)
        self._current_editor = None
        self._is_compact: bool = False
        self._history_button_mode: str = "history"
        self._opacity_title_bar = None
        self._table_picker_popup: Optional[TableGridPickerPopup] = None
        self._last_custom_templates: Optional[list] = None
        self._last_builtin_templates: Optional[list] = None

        # Row 2 Toolbar: Ticket Workflow, Stopwatch & System Tools
        self.secondary_toolbar = QToolBar("Workflow & Tools", parent)
        self.secondary_toolbar.setMovable(False)
        self.secondary_toolbar.setFloatable(False)

        self._setup_actions()
        self._suppress_extension_buttons()

    def set_active_editor(self, editor) -> None:
        """Binds toolbar formatting actions to the currently active editor."""
        self._current_editor = editor

    def update_templates_menu(
        self,
        custom_templates: Optional[list] = None,
        builtin_templates: Optional[list] = None,
    ) -> None:
        """Populates the Template dropdown menu with built-in skeletons, custom templates, Edit buttons, and previews."""
        self._last_custom_templates = list(custom_templates) if custom_templates is not None else None
        self._last_builtin_templates = list(builtin_templates) if builtin_templates is not None else None
        menu = build_templates_menu(
            self.btn_skeleton,
            builtin_templates=builtin_templates,
            custom_templates=custom_templates,
            on_insert=self.skeleton_selected.emit,
            on_edit=self.edit_template_requested.emit,
            on_add_new=self.add_template_requested.emit,
        )
        self.btn_skeleton.setMenu(menu)

    def _suppress_extension_buttons(self) -> None:
        """Suppresses the 3-dots overflow extension button across both toolbars."""
        for tb in (self, getattr(self, "secondary_toolbar", None)):
            if tb is not None:
                ext = tb.findChild(QToolButton, "qt_toolbar_ext_button")
                if ext:
                    ext.setVisible(False)
                    ext.setMaximumSize(0, 0)
                    ext.resize(0, 0)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._suppress_extension_buttons()
        self.check_responsive_mode(self.width())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._suppress_extension_buttons()
        self.check_responsive_mode(self.width())

    def apply_theme(self, theme_mode: str) -> None:
        """Updates stopwatch and template menu styling for 'dark' or 'light' mode."""
        if hasattr(self, "stopwatch") and self.stopwatch is not None and hasattr(self.stopwatch, "apply_theme"):
            self.stopwatch.apply_theme(theme_mode)
        if hasattr(self, "btn_skeleton"):
            self.update_templates_menu(
                self._last_custom_templates,
                builtin_templates=self._last_builtin_templates,
            )

    def _setup_actions(self) -> None:
        # Standard formatting: Bold, Italic, Underline
        self.act_bold = self.addAction("B")
        self.act_bold.setToolTip("Bold (Ctrl+B)")
        self.act_bold.setShortcut(QKeySequence("Ctrl+B"))
        self.act_bold.setCheckable(True)
        self.act_bold.triggered.connect(self._toggle_bold)

        self.act_italic = self.addAction("I")
        self.act_italic.setToolTip("Italic (Ctrl+I)")
        self.act_italic.setShortcut(QKeySequence("Ctrl+I"))
        self.act_italic.setCheckable(True)
        self.act_italic.triggered.connect(self._toggle_italic)

        self.act_underline = self.addAction("U")
        self.act_underline.setToolTip("Underline (Ctrl+U)")
        self.act_underline.setShortcut(QKeySequence("Ctrl+U"))
        self.act_underline.setCheckable(True)
        self.act_underline.triggered.connect(self._toggle_underline)

        self.addSeparator()

        # Text & Highlight Colors (Ctrl+Alt+X / Ctrl+Alt+H)
        self.act_color = self.addAction("🎨")
        self.act_color.setToolTip("Text Color (Ctrl+Alt+X)")
        self.act_color.setShortcut(QKeySequence("Ctrl+Alt+X"))
        self.act_color.triggered.connect(self._pick_text_color)

        self.act_highlight = self.addAction("🖍️")
        self.act_highlight.setToolTip("Highlight Background Color (Ctrl+Alt+H)")
        self.act_highlight.setShortcut(QKeySequence("Ctrl+Alt+H"))
        self.act_highlight.triggered.connect(self._pick_highlight_color)

        self.addSeparator()

        # Monospace Code Block (Ctrl+Alt+C)
        self.act_code = self.addAction("</>")
        self.act_code.setToolTip("Monospace Code Block (Ctrl+Alt+C)")
        self.act_code.setShortcut(QKeySequence("Ctrl+Alt+C"))
        self.act_code.triggered.connect(self._insert_or_toggle_code_block)

        for _act in (
            self.act_bold,
            self.act_italic,
            self.act_underline,
            self.act_color,
            self.act_highlight,
            self.act_code,
        ):
            _w = self.widgetForAction(_act)
            if _w is not None:
                _w.setStyleSheet("padding: 2px 4px;")

        # Insert Rich Table Grid Picker Button (⊞ / Ctrl+Alt+Shift+T)
        self.btn_table = QToolButton(self)
        self.btn_table.setText("⊞")
        self.btn_table.setToolTip("Insert Table (Ctrl+Alt+Shift+T)")
        self.btn_table.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_table.clicked.connect(self._open_table_picker)
        self.act_table_btn = self.addWidget(self.btn_table)

        # Log Triage Badges Menu / Quick Buttons
        self.sep_badge = self.addSeparator()
        self.btn_badge = QToolButton(self)
        self.btn_badge.setText("🏷️ Tag")
        self.btn_badge.setPopupMode(QToolButton.InstantPopup)
        self.btn_badge.setToolTip("Insert Log Triage Badge (Alt+1..4)")
        self.badge_menu = IridescentGlassMenu(parent=self.btn_badge)

        badge_shortcuts = {
            "PASS": "Alt+1",
            "FAIL": "Alt+2",
            "WARN": "Alt+3",
            "INFO": "Alt+4",
        }

        for tag_key, info in LOG_BADGES.items():
            sc = badge_shortcuts.get(tag_key, "")
            label = f"{info['label']} ({sc})" if sc else info["label"]
            act = self.badge_menu.addAction(label)
            if sc:
                act.setShortcut(QKeySequence(sc))
            act.triggered.connect(lambda checked=False, k=tag_key: self._insert_badge(k))
        self.btn_badge.setMenu(self.badge_menu)
        self.act_badge = self.addWidget(self.btn_badge)

        self.sep_checklist = self.addSeparator()

        # Interactive Task / Checkbox Button (Ctrl+Alt+L)
        self.act_checklist = self.addAction("☑ Checkbox")
        self.act_checklist.setToolTip("Insert Interactive Checkbox Item (Ctrl+Alt+L)")
        self.act_checklist.setShortcut(QKeySequence("Ctrl+Alt+L"))
        self.act_checklist.triggered.connect(self.checklist_requested.emit)

        self.sep_media = self.addSeparator()

        # Timestamp Action & Toolbar Button (F5)
        self.act_timestamp = QAction("🕒", self)
        self.act_timestamp.setToolTip("Insert Current Timestamp (F5)")
        self.act_timestamp.setShortcut(QKeySequence("F5"))
        self.act_timestamp.triggered.connect(self._insert_timestamp)

        self.btn_timestamp = QToolButton(self)
        self.btn_timestamp.setDefaultAction(self.act_timestamp)
        self.btn_timestamp.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.act_timestamp_btn = self.addWidget(self.btn_timestamp)

        # Media Action & Toolbar Button (Ctrl+Alt+I)
        self.act_image = QAction("🖼️", self)
        self.act_image.setToolTip("Insert Image File... (Ctrl+Alt+I)")
        self.act_image.setShortcut(QKeySequence("Ctrl+Alt+I"))
        self.act_image.triggered.connect(self.image_requested.emit)

        self.btn_image = QToolButton(self)
        self.btn_image.setDefaultAction(self.act_image)
        self.btn_image.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.act_image_btn = self.addWidget(self.btn_image)

        # Translate Highlighted Selection FR -> EN Button (🌐 / Ctrl+Alt+T)
        self.btn_translate = QToolButton(self)
        self.btn_translate.setText("🌐")
        self.btn_translate.setToolTip("Translate Selection (FR → EN) — Ctrl+Alt+T | Shift+Click to append below")
        self.btn_translate.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.btn_translate.clicked.connect(self._on_translate_clicked)
        self.act_translate_btn = self.addWidget(self.btn_translate)

        # Local AI Screenshot OCR Button (📷)
        self.btn_ocr = QToolButton(self)
        self.btn_ocr.setText("📷")
        self.btn_ocr.setToolTip("Screenshot OCR — Extract text & error codes from clipboard or tab image (Local AI)")
        self.btn_ocr.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.btn_ocr.clicked.connect(self.ocr_requested.emit)
        self.act_ocr_btn = self.addWidget(self.btn_ocr)

        # Print / Print Preview Button (🖨️ / Ctrl+P)
        self.btn_print = QToolButton(self)
        self.btn_print.setText("🖨️")
        self.btn_print.setToolTip("Print Active Ticket / Print Preview (Ctrl+P)")
        self.btn_print.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.btn_print.clicked.connect(self.print_active_requested.emit)
        self.act_print_btn = self.addWidget(self.btn_print)

        # Open in GuideIT Master Button (📖) — placed on Row 1 to keep Row 2 compact at 700–800 px
        self.btn_guideit = QToolButton(self)
        self.btn_guideit.setText("📖")
        self.btn_guideit.setToolTip("Open in GuideIT Master")
        self.btn_guideit.setAccessibleName("Open in GuideIT")
        self.btn_guideit.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.btn_guideit.clicked.connect(self.guideit_requested.emit)
        self.act_guideit_btn = self.addWidget(self.btn_guideit)

        # Responsive More Tools overflow menu button for compact viewports
        self.btn_more = QToolButton(self)
        self.btn_more.setText("More ▾")
        self.btn_more.setObjectName("btnToolbarMore")
        self.btn_more.setToolTip("Additional formatting and insertion tools")
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        self.menu_more = IridescentGlassMenu(parent=self.btn_more)

        badge_sub = self.menu_more.addMenu("🏷️ Log Badges")
        for tag_key, info in LOG_BADGES.items():
            sc = badge_shortcuts.get(tag_key, "")
            label = f"{info['label']} ({sc})" if sc else info["label"]
            act = badge_sub.addAction(label)
            if sc:
                act.setShortcut(QKeySequence(sc))
            act.triggered.connect(lambda checked=False, k=tag_key: self._insert_badge(k))

        self.menu_more.addSeparator()
        act_more_table = self.menu_more.addAction("⊞ Insert Table (3×3) (Ctrl+Alt+Shift+T)")
        act_more_table.triggered.connect(lambda: self.table_requested.emit(3, 3, True))
        self.menu_more.addAction(self.act_timestamp)
        self.menu_more.addAction(self.act_image)
        self.menu_more.addSeparator()
        act_more_palette = self.menu_more.addAction("🔍 Command Palette (Ctrl+K)")
        act_more_palette.triggered.connect(self.command_palette_requested.emit)
        act_more_tools = self.menu_more.addAction("⚡ Tech Quick-Tools (Ctrl+Alt+Q)")
        act_more_tools.triggered.connect(self.quick_tools_requested.emit)
        self.btn_more.setMenu(self.menu_more)
        self.act_more = self.addWidget(self.btn_more)
        self.act_more.setVisible(False)

        # M365 Launcher button moved to bottom bar (status bar) between HUD and Split buttons
        self._btn_m365 = None

        # -------------------------------------------------------------
        # Row 2: Workflow, Templates, Stopwatch & Utilities
        # -------------------------------------------------------------

        # 1. Stopwatch Widget for tracking ticket troubleshooting time
        self.stopwatch = TicketStopwatchWidget(parent=self.secondary_toolbar)
        self.secondary_toolbar.addWidget(self.stopwatch)

        self.secondary_toolbar.addSeparator()

        # 2. Ticket Skeletons Dropdown (Ctrl+Alt+S)
        self.btn_skeleton = QToolButton(self.secondary_toolbar)
        self.btn_skeleton.setText("📋 Template")
        self.btn_skeleton.setPopupMode(QToolButton.InstantPopup)
        self.btn_skeleton.setToolTip("Insert Structured Ticket Skeleton or Custom Template (Ctrl+Alt+S)")
        self.update_templates_menu()
        self.secondary_toolbar.addWidget(self.btn_skeleton)

        self.secondary_toolbar.addSeparator()

        # 3. Copy Note: Formatted (Rich Text & Images) or Clean PSA (Markdown)
        self.btn_copy_note = QToolButton(self.secondary_toolbar)
        self.btn_copy_note.setText("📋 Copy Note")
        self.btn_copy_note.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_copy_note.setToolTip("Copy Note: Click to copy rich formatted note with images & colors (Ctrl+Shift+C), or open menu for clean PSA export (Ctrl+Alt+N)")
        self.btn_copy_note.setStyleSheet("padding: 2px 6px;")

        copy_menu = IridescentGlassMenu(parent=self.btn_copy_note)

        self.act_copy_formatted = QAction("📋 Copy Formatted Note (Rich Text & Images)", self.secondary_toolbar)
        self.act_copy_formatted.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.act_copy_formatted.setToolTip("Preserves colors, headings, code blocks, and embedded images")
        self.act_copy_formatted.triggered.connect(self.copy_formatted_requested.emit)
        copy_menu.addAction(self.act_copy_formatted)

        self.act_export = QAction("📤 Copy Clean Note for Ticket Tool", self.secondary_toolbar)
        self.act_export.setShortcut(QKeySequence("Ctrl+Alt+N"))
        self.act_export.setToolTip("Stripped clean markdown/plain-text for PSA ticket systems (ServiceNow, Jira)")
        self.act_export.triggered.connect(self.export_note_requested.emit)
        copy_menu.addAction(self.act_export)

        self.act_export_file = QAction("💾 Export Note (T-Notes Folder)", self.secondary_toolbar)
        self.act_export_file.setShortcut(QKeySequence("Ctrl+Alt+E"))
        self.act_export_file.setToolTip("Export plain text note to T-Notes folder without formatting or images (overwrites within same hour)")
        self.act_export_file.triggered.connect(self.export_file_requested.emit)
        copy_menu.addAction(self.act_export_file)

        self.act_export_two_panes = QAction("📁 Export Active Notes (2 Pane Folders)...", self.secondary_toolbar)
        self.act_export_two_panes.setToolTip(
            "Export open active tickets from both panes into 1_Active_Pane and 2_Split_Pane subfolders"
        )
        self.act_export_two_panes.triggered.connect(self.export_two_panes_requested.emit)
        copy_menu.addAction(self.act_export_two_panes)

        self.act_export_all_active = QAction("📂 Export All Active Tickets (Both Panes)...", self.secondary_toolbar)
        self.act_export_all_active.setToolTip(
            "Export all open active tickets from both panes into a single folder (deduplicated)"
        )
        self.act_export_all_active.triggered.connect(self.export_all_active_requested.emit)
        copy_menu.addAction(self.act_export_all_active)

        self.act_export_all_zip = QAction("📦 Export All Notes (ZIP)...", self.secondary_toolbar)
        self.act_export_all_zip.setToolTip(
            "Export all current and history notes (grouped by company in history/) with images into a ZIP archive"
        )
        self.act_export_all_zip.triggered.connect(self.export_all_zip_requested.emit)
        copy_menu.addAction(self.act_export_all_zip)

        copy_menu.addSeparator()

        self.act_export_html = QAction("🌐 Export Active Ticket (HTML)...", self.secondary_toolbar)
        self.act_export_html.setToolTip(
            "Export the active ticket as a self-contained light-mode HTML file with embedded images"
        )
        self.act_export_html.triggered.connect(self.export_active_html_requested.emit)
        copy_menu.addAction(self.act_export_html)

        self.act_print_active = QAction("🖨️ Print Active Ticket (Ctrl+P)...", self.secondary_toolbar)
        self.act_print_active.setToolTip("Open native print preview for the active ticket (Ctrl+P)")
        self.act_print_active.triggered.connect(self.print_active_requested.emit)
        copy_menu.addAction(self.act_print_active)

        self.act_export_split_html = QAction("▤ Export Split View (HTML)...", self.secondary_toolbar)
        self.act_export_split_html.setToolTip(
            "Export both side-by-side Split View panes as a landscape HTML file with embedded images"
        )
        self.act_export_split_html.triggered.connect(self.export_split_html_requested.emit)
        self.act_export_split_html.setEnabled(False)
        copy_menu.addAction(self.act_export_split_html)

        self.act_print_split = QAction("🖨️ Print Split View (Ctrl+Shift+P)...", self.secondary_toolbar)
        self.act_print_split.setToolTip(
            "Open landscape native print preview comparing both Split View panes (Ctrl+Shift+P)"
        )
        self.act_print_split.triggered.connect(self.print_split_requested.emit)
        self.act_print_split.setEnabled(False)
        copy_menu.addAction(self.act_print_split)

        copy_menu.addSeparator()

        self.act_copy_email_en = QAction("✉️ Copy Client Email (EN)", self.secondary_toolbar)
        self.act_copy_email_en.setToolTip("Generates polite client resolution email in English")
        self.act_copy_email_en.triggered.connect(lambda: self.copy_client_email_requested.emit("en"))
        copy_menu.addAction(self.act_copy_email_en)

        self.act_copy_email_fr = QAction("✉️ Copier le courriel client (FR)", self.secondary_toolbar)
        self.act_copy_email_fr.setToolTip("Génère un courriel de résolution poli en français pour le client")
        self.act_copy_email_fr.triggered.connect(lambda: self.copy_client_email_requested.emit("fr"))
        copy_menu.addAction(self.act_copy_email_fr)

        self.act_copy_psa_en = QAction("🏢 Copy PSA Note (EN)", self.secondary_toolbar)
        self.act_copy_psa_en.setToolTip("Generates structured internal PSA work note in English with logged time")
        self.act_copy_psa_en.triggered.connect(lambda: self.copy_psa_note_requested.emit("en"))
        copy_menu.addAction(self.act_copy_psa_en)

        self.act_copy_psa_fr = QAction("🏢 Copier la note PSA (FR)", self.secondary_toolbar)
        self.act_copy_psa_fr.setToolTip("Génère une note interne PSA structurée en français avec temps consigné")
        self.act_copy_psa_fr.triggered.connect(lambda: self.copy_psa_note_requested.emit("fr"))
        copy_menu.addAction(self.act_copy_psa_fr)

        copy_menu.addSeparator()

        self.act_send_default_email = QAction("📧 Send Active Ticket to Default Email", self.secondary_toolbar)
        self.act_send_default_email.setShortcut(QKeySequence("Ctrl+Alt+M"))
        self.act_send_default_email.setToolTip(
            "Open default email client addressed to your Default Email with the active ticket (also copies rich note to clipboard)"
        )
        self.act_send_default_email.triggered.connect(self.send_default_email_requested.emit)
        copy_menu.addAction(self.act_send_default_email)

        self.act_summary_dialog = QAction("✨ Format Ticket Summary... / Résumé...", self.secondary_toolbar)
        self.act_summary_dialog.setToolTip("Open interactive bilingual summary formatter dialog")
        self.act_summary_dialog.triggered.connect(self.summary_dialog_requested.emit)
        copy_menu.addAction(self.act_summary_dialog)

        self.btn_copy_note.setMenu(copy_menu)
        self.btn_copy_note.clicked.connect(self.copy_formatted_requested.emit)
        self.secondary_toolbar.addWidget(self.btn_copy_note)

        self.stopwatch.psa_export_requested.connect(self.export_note_requested.emit)

        self.secondary_toolbar.addSeparator()

        # 4. Split View Toggle Button (◫ / Alt+Z)
        self.btn_split = QToolButton(self.secondary_toolbar)
        self.btn_split.setText("◫")
        self.btn_split.setToolTip("Toggle Split View (Alt+Z)")
        self.btn_split.setCheckable(True)
        self.btn_split.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_split.clicked.connect(self.split_view_requested.emit)
        self.secondary_toolbar.addWidget(self.btn_split)
        self.act_split = self.btn_split

        # 5. Compare Split Panes Button (⇄ / Ctrl+Alt+Shift+D)
        self.btn_compare_split = QToolButton(self.secondary_toolbar)
        self.btn_compare_split.setText("⇄")
        self.btn_compare_split.setAccessibleName("Compare Split Panes")
        self.btn_compare_split.setToolTip("Compare Split Panes (Ctrl+Alt+Shift+D)")
        self.btn_compare_split.setCheckable(True)
        self.btn_compare_split.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_compare_split.clicked.connect(self.compare_split_requested.emit)
        self.act_compare_split_btn = self.secondary_toolbar.addWidget(self.btn_compare_split)

        # 6. Always-on-Top Mini-HUD Toggle Button (📌 / Alt+T)
        self.btn_pin = QToolButton(self.secondary_toolbar)
        self.btn_pin.setText("📌")
        self.btn_pin.setToolTip("Always-on-Top Mini-HUD Mode (Alt+T)")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setStyleSheet("font-size: 13px; padding: 2px 3px;")
        self.btn_pin.clicked.connect(self.mini_hud_requested.emit)
        self.secondary_toolbar.addWidget(self.btn_pin)

        # 7. History Section Toggle Button (🕰️)
        self.btn_history = QToolButton(self.secondary_toolbar)
        self.btn_history.setText("🕰️")
        self.btn_history.setToolTip("Ticket History & Archive (Alt+H)")
        self.btn_history.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_history.clicked.connect(self.history_requested.emit)
        self.secondary_toolbar.addWidget(self.btn_history)

        # 7. Settings Gear Icon Button (⚙️)
        self.btn_settings = QToolButton(self.secondary_toolbar)
        self.btn_settings.setText("⚙️")
        self.btn_settings.setToolTip("Preferences & Settings (Ctrl+,)")
        self.btn_settings.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_settings.clicked.connect(self.settings_requested.emit)
        self.act_settings_btn = self.secondary_toolbar.addWidget(self.btn_settings)

        # 8. Quick Command Palette Button (🔍 / Ctrl+K)
        self.btn_palette = QToolButton(self.secondary_toolbar)
        self.btn_palette.setText("🔍")
        self.btn_palette.setToolTip("Quick Command Palette (Ctrl+K)")
        self.btn_palette.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_palette.clicked.connect(self.command_palette_requested.emit)
        self.act_palette_btn = self.secondary_toolbar.addWidget(self.btn_palette)

        # 9. Smart Tech Quick-Tools & Extractor Button (⚡ / Ctrl+Alt+Q)
        self.btn_quick_tools = QToolButton(self.secondary_toolbar)
        self.btn_quick_tools.setText("⚡")
        self.btn_quick_tools.setToolTip("Tech Quick-Tools & Smart Extractor (Ctrl+Alt+Q)")
        self.btn_quick_tools.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_quick_tools.clicked.connect(self.quick_tools_requested.emit)
        self.act_quick_tools_btn = self.secondary_toolbar.addWidget(self.btn_quick_tools)

        # 10. Colorized Kaomoji Line Button (🎭 / Ctrl+Enter | Shift+Click for alternate color mode)
        self.btn_kaomoji = QToolButton(self.secondary_toolbar)
        self.btn_kaomoji.setText("🎭")
        self.btn_kaomoji.setToolTip(
            "Insert Colorized Kaomoji Line (Ctrl+Enter) — Shift+Click for alternate color mode"
        )
        self.btn_kaomoji.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_kaomoji.clicked.connect(self._on_kaomoji_clicked)
        self.act_kaomoji_btn = self.secondary_toolbar.addWidget(self.btn_kaomoji)

        # 11. Adaptive Next-Step Checklist Generator Button (☑️ / Ctrl+Alt+Shift+L)
        self.btn_next_steps = QToolButton(self.secondary_toolbar)
        self.btn_next_steps.setText("☑️")
        self.btn_next_steps.setToolTip(
            "Suggest Next Checklist Steps — Ctrl+Alt+Shift+L | Shift+Click for Offline Playbook"
        )
        self.btn_next_steps.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_next_steps.clicked.connect(self._on_next_steps_clicked)
        self.act_next_steps_btn = self.secondary_toolbar.addWidget(self.btn_next_steps)

        # 12. PII Scrubber & Clean KB Exporter Button (🛡️ / Ctrl+Alt+P)
        self.btn_pii_scrubber = QToolButton(self.secondary_toolbar)
        self.btn_pii_scrubber.setText("🛡️")
        self.btn_pii_scrubber.setToolTip(
            "Scrub PII & Copy Clean KB Note — Ctrl+Alt+P | Click for Preview, Shift+Click for Instant Scrub & Copy"
        )
        self.btn_pii_scrubber.setStyleSheet("font-size: 14px; padding: 2px 3px;")
        self.btn_pii_scrubber.clicked.connect(self._on_pii_scrubber_clicked)
        self.act_pii_scrubber_btn = self.secondary_toolbar.addWidget(self.btn_pii_scrubber)

        # Row 2 Responsive Overflow Menu (⋯) shown only when viewport cannot fit all tail tools
        self.btn_row2_more = QToolButton(self.secondary_toolbar)
        self.btn_row2_more.setText("⋯")
        self.btn_row2_more.setObjectName("btnRow2More")
        self.btn_row2_more.setToolTip("More Workflow Tools")
        self.btn_row2_more.setPopupMode(QToolButton.InstantPopup)
        self.btn_row2_more.setStyleSheet("font-size: 13px; padding: 2px 4px;")
        self.menu_row2_more = IridescentGlassMenu(parent=self.btn_row2_more)

        self.act_row2_settings = self.menu_row2_more.addAction("⚙️ Preferences & Settings (Ctrl+,)")
        self.act_row2_settings.triggered.connect(self.settings_requested.emit)
        self.act_row2_palette = self.menu_row2_more.addAction("🔍 Quick Command Palette (Ctrl+K)")
        self.act_row2_palette.triggered.connect(self.command_palette_requested.emit)
        self.act_row2_quick_tools = self.menu_row2_more.addAction("⚡ Tech Quick-Tools (Ctrl+Alt+Q)")
        self.act_row2_quick_tools.triggered.connect(self.quick_tools_requested.emit)
        self.act_row2_kaomoji = self.menu_row2_more.addAction("🎭 Insert Colorized Kaomoji (Ctrl+Enter)")
        self.act_row2_kaomoji.triggered.connect(self._on_kaomoji_clicked)
        self.act_row2_next_steps = self.menu_row2_more.addAction("☑️ Suggest Next Checklist Steps (Ctrl+Alt+Shift+L)")
        self.act_row2_next_steps.triggered.connect(self._on_next_steps_clicked)
        self.act_row2_pii_scrubber = self.menu_row2_more.addAction("🛡️ Scrub PII & Copy Clean KB Note (Ctrl+Alt+P)")
        self.act_row2_pii_scrubber.triggered.connect(self._on_pii_scrubber_clicked)

        self._row2_overflow_pairs = [
            (self.act_pii_scrubber_btn, self.act_row2_pii_scrubber),
            (self.act_next_steps_btn, self.act_row2_next_steps),
            (self.act_kaomoji_btn, self.act_row2_kaomoji),
            (self.act_quick_tools_btn, self.act_row2_quick_tools),
            (self.act_palette_btn, self.act_row2_palette),
            (self.act_settings_btn, self.act_row2_settings),
        ]
        self.btn_row2_more.setMenu(self.menu_row2_more)
        self.act_row2_more = self.secondary_toolbar.addWidget(self.btn_row2_more)
        self.act_row2_more.setVisible(False)

    @property
    def is_compact(self) -> bool:
        """Returns True if the toolbar is currently displayed in compact mode."""
        return getattr(self, "_is_compact", False)

    def set_compact_mode(self, compact: bool) -> None:
        """Toggles between normal and compact layout modes."""
        if getattr(self, "_is_compact", None) == compact:
            return
        self._is_compact = compact

        # Row 1: Move low-priority tools to 'More ▾' menu
        if hasattr(self, "act_badge"):
            self.act_badge.setVisible(not compact)
        if hasattr(self, "sep_badge"):
            self.sep_badge.setVisible(not compact)
        if hasattr(self, "act_timestamp_btn"):
            self.act_timestamp_btn.setVisible(not compact)
        if hasattr(self, "act_image_btn"):
            self.act_image_btn.setVisible(not compact)
        if hasattr(self, "sep_media"):
            self.sep_media.setVisible(not compact)
        if hasattr(self, "act_more"):
            self.act_more.setVisible(compact)

        # Row 2: Compact controls sizing
        if compact:
            for row1_btn in (
                getattr(self, "btn_table", None),
                getattr(self, "btn_timestamp", None),
                getattr(self, "btn_image", None),
                getattr(self, "btn_translate", None),
                getattr(self, "btn_ocr", None),
                getattr(self, "btn_print", None),
                getattr(self, "btn_guideit", None),
            ):
                if row1_btn is not None:
                    row1_btn.setStyleSheet("font-size: 12px; padding: 2px 2px;")
            self.btn_copy_note.setText("📋 Copy")
            self.btn_skeleton.setText("Template")
            title_bar = self._resolve_opacity_title_bar()
            if title_bar is not None and hasattr(title_bar, "set_compact_opacity"):
                title_bar.set_compact_opacity(True)
            for btn in (
                self.btn_split,
                self.btn_compare_split,
                self.btn_pin,
                self.btn_history,
                self.btn_settings,
                self.btn_palette,
                self.btn_quick_tools,
                self.btn_kaomoji,
                self.btn_next_steps,
                self.btn_pii_scrubber,
            ):
                btn.setStyleSheet("font-size: 12px; padding: 2px 2px;")

        else:
            if hasattr(self, "btn_table"):
                self.btn_table.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            for row1_btn in (
                getattr(self, "btn_timestamp", None),
                getattr(self, "btn_image", None),
                getattr(self, "btn_translate", None),
                getattr(self, "btn_ocr", None),
                getattr(self, "btn_print", None),
                getattr(self, "btn_guideit", None),
            ):
                if row1_btn is not None:
                    row1_btn.setStyleSheet("font-size: 13px; padding: 2px 3px;")
            self.btn_copy_note.setText("📋 Copy Note")
            self.btn_skeleton.setText("📋 Template")
            title_bar = self._resolve_opacity_title_bar()
            if title_bar is not None and hasattr(title_bar, "set_compact_opacity"):
                title_bar.set_compact_opacity(False)
            self.btn_split.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_compare_split.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_pin.setStyleSheet("font-size: 13px; padding: 2px 3px;")
            self.btn_history.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_settings.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_palette.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_quick_tools.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_kaomoji.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_next_steps.setStyleSheet("font-size: 14px; padding: 2px 3px;")
            self.btn_pii_scrubber.setStyleSheet("font-size: 14px; padding: 2px 3px;")

        self._update_row2_overflow(self.secondary_toolbar.width() or self.width())

    def _update_row2_overflow(self, available_width: int) -> None:
        """Folds overflowing Row 2 tail buttons into the ⋯ menu without altering Row 1 compact state."""
        pairs = getattr(self, "_row2_overflow_pairs", None)
        if not pairs or not hasattr(self, "act_row2_more"):
            return

        for btn_act, menu_act in pairs:
            btn_act.setVisible(True)
            menu_act.setVisible(False)
        self.act_row2_more.setVisible(False)

        if available_width <= 0:
            return
        if self.secondary_toolbar.sizeHint().width() <= available_width:
            return

        self.act_row2_more.setVisible(True)
        for btn_act, menu_act in pairs:
            btn_act.setVisible(False)
            menu_act.setVisible(True)
            if self.secondary_toolbar.sizeHint().width() <= available_width:
                break

    def check_responsive_mode(self, available_width: int) -> None:
        """Applies responsive compact mode using actual measured width with hysteresis."""
        if available_width < 775 and not self.is_compact:
            self.set_compact_mode(True)
        elif available_width >= 800 and self.is_compact:
            self.set_compact_mode(False)
        self._update_row2_overflow(available_width)

    def bind_opacity_title_bar(self, title_bar) -> None:
        """Links opacity controls hosted in CustomTitleBar and forwards opacity_changed."""
        if self._opacity_title_bar is title_bar:
            return
        if self._opacity_title_bar is not None:
            try:
                self._opacity_title_bar.opacity_changed.disconnect(self.opacity_changed.emit)
            except (RuntimeError, TypeError):
                pass
        self._opacity_title_bar = title_bar
        if title_bar is not None and hasattr(title_bar, "opacity_changed"):
            title_bar.opacity_changed.connect(self.opacity_changed.emit)

    def _resolve_opacity_title_bar(self):
        if self._opacity_title_bar is not None:
            return self._opacity_title_bar
        parent = self.parent()
        if parent is not None and hasattr(parent, "title_bar"):
            return parent.title_bar
        return None

    @property
    def slider_opacity(self):
        tb = self._resolve_opacity_title_bar()
        return getattr(tb, "slider_opacity", None) if tb is not None else None

    @property
    def lbl_opacity(self):
        tb = self._resolve_opacity_title_bar()
        return getattr(tb, "lbl_opacity", None) if tb is not None else None

    def set_compare_split_visible(self, visible: bool) -> None:
        """Shows or hides the Row 2 Compare Split Panes (⇄) toolbar button cleanly."""
        flag = bool(visible)
        if hasattr(self, "act_compare_split_btn"):
            self.act_compare_split_btn.setVisible(flag)
        if hasattr(self, "btn_compare_split"):
            self.btn_compare_split.setVisible(flag)
        self._update_row2_overflow(self.secondary_toolbar.width() or self.width())

    def set_opacity_value(self, val: int) -> None:
        """Sets the title bar opacity slider value without emitting signals."""
        tb = self._resolve_opacity_title_bar()
        if tb is not None and hasattr(tb, "set_opacity_value"):
            tb.set_opacity_value(val)

    @property
    def btn_m365(self):
        if self._btn_m365 is not None:
            return self._btn_m365
        parent = self.parent()
        if parent and hasattr(parent, "btn_m365"):
            return parent.btn_m365
        return None

    @btn_m365.setter
    def btn_m365(self, value):
        self._btn_m365 = value

    def set_mini_hud_state(self, active: bool) -> None:
        """Updates the pin button state to reflect Mini-HUD status."""
        self.btn_pin.blockSignals(True)
        self.btn_pin.setChecked(active)
        self.btn_pin.blockSignals(False)

    def set_history_button_mode(self, mode: str, *, checked: bool = False) -> None:
        """Switches top-bar 🕰️ History button between 'history' and 'active_ticket' (🗒️) modes."""
        self._history_button_mode = mode
        self.btn_history.blockSignals(True)
        try:
            if mode == "active_ticket":
                self.btn_history.setCheckable(True)
                self.btn_history.setChecked(bool(checked))
                self.btn_history.setText("🗒️")
                self.btn_history.setToolTip("Toggle Active Ticket Right Pane")
                self.btn_history.setAccessibleName("Toggle Active Ticket Right Pane")
            else:
                self.btn_history.setChecked(False)
                self.btn_history.setCheckable(False)
                self.btn_history.setText("🕰️")
                self.btn_history.setToolTip("Ticket History & Archive (Alt+H)")
                self.btn_history.setAccessibleName("Ticket History & Archive")
        finally:
            self.btn_history.blockSignals(False)

    def set_active_ticket_pane_checked(self, checked: bool) -> None:
        """Syncs the top-bar 🗒️ checked state with the sidebar visibility when in active_ticket mode."""
        if self._history_button_mode != "active_ticket":
            return
        self.btn_history.blockSignals(True)
        try:
            self.btn_history.setChecked(bool(checked))
        finally:
            self.btn_history.blockSignals(False)

    def _on_kaomoji_clicked(self) -> None:
        alternate_mode = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.kaomoji_requested.emit(alternate_mode)

    def _on_translate_clicked(self) -> None:
        append_below = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        self.translate_requested.emit(append_below)

    def set_translating_state(self, active: bool) -> None:
        """Disables the 🌐 button while an async translation job is in flight."""
        if hasattr(self, "btn_translate"):
            self.btn_translate.setEnabled(not active)

    def set_ocr_busy_state(self, active: bool) -> None:
        """Disables the 📷 OCR button while an async vision job is in flight."""
        if hasattr(self, "btn_ocr"):
            self.btn_ocr.setEnabled(not active)

    def _on_next_steps_clicked(self) -> None:
        offline_only = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.next_steps_requested.emit(offline_only)

    def set_next_steps_busy_state(self, active: bool) -> None:
        """Disables the ☑️ button while an async next-steps job is in flight."""
        if hasattr(self, "btn_next_steps"):
            self.btn_next_steps.setEnabled(not active)

    def _on_pii_scrubber_clicked(self) -> None:
        instant_copy = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.pii_scrubber_requested.emit(instant_copy)

    def _on_opacity_changed(self, value: int) -> None:
        tb = self._resolve_opacity_title_bar()
        if tb is not None and hasattr(tb, "set_opacity_value"):
            tb.set_opacity_value(value)
        self.opacity_changed.emit(value)

    @staticmethod
    def _apply_char_format(ed, cursor: QTextCursor, fmt: QTextCharFormat) -> None:
        if cursor.hasSelection():
            cursor.mergeCharFormat(fmt)
            ed.setTextCursor(cursor)
        ed.mergeCurrentCharFormat(fmt)

    def _toggle_bold(self) -> None:
        if self._current_editor:
            ed = self._current_editor
            cursor = ed.textCursor()
            fmt = QTextCharFormat()
            fmt.setFontWeight(QFont.Bold if self.act_bold.isChecked() else QFont.Normal)
            self._apply_char_format(ed, cursor, fmt)

    def _toggle_italic(self) -> None:
        if self._current_editor:
            ed = self._current_editor
            cursor = ed.textCursor()
            fmt = QTextCharFormat()
            fmt.setFontItalic(self.act_italic.isChecked())
            self._apply_char_format(ed, cursor, fmt)

    def _toggle_underline(self) -> None:
        if self._current_editor:
            ed = self._current_editor
            cursor = ed.textCursor()
            fmt = QTextCharFormat()
            fmt.setFontUnderline(self.act_underline.isChecked())
            self._apply_char_format(ed, cursor, fmt)

    def _pick_text_color(self) -> None:
        if not self._current_editor:
            return
        ed = self._current_editor
        cursor = ed.textCursor()
        color = pick_cyber_color(Qt.white, self, "Select Text Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            self._apply_char_format(ed, cursor, fmt)
            ed.setFocus()

    def _pick_highlight_color(self) -> None:
        if not self._current_editor:
            return
        ed = self._current_editor
        cursor = ed.textCursor()
        color = pick_cyber_color(QColor("#264f78"), self, "Select Highlight Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setBackground(color)
            self._apply_char_format(ed, cursor, fmt)
            ed.setFocus()

    def _open_table_picker(self) -> None:
        """Opens the frameless 8x8 neon grid picker anchored below the ⊞ toolbar button."""
        popup = TableGridPickerPopup(self)
        popup.table_configured.connect(self.table_requested.emit)
        self._table_picker_popup = popup
        popup.show_below(self.btn_table)

    def _insert_or_toggle_code_block(self) -> None:
        if not self._current_editor:
            return
        if hasattr(self._current_editor, "_insert_code_block"):
            self._current_editor._insert_code_block()
            self._current_editor.setFocus()
            return
        cursor = self._current_editor.textCursor()
        selected = cursor.selectedText()
        if selected:
            html = f'<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;"><code>{selected}</code></div><br>'
            cursor.insertHtml(html)
        else:
            html = '<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;"><code># CLI / PowerShell Output</code></div><br>'
            cursor.insertHtml(html)

    def _insert_badge(self, tag_key: str) -> None:
        if not self._current_editor:
            return
        info = LOG_BADGES.get(tag_key)
        if not info:
            return
        badge_html = (
            f'&nbsp;<span style="background-color: {info["bg_color"]}; color: {info["text_color"]}; '
            f'border: 1px solid {info["border_color"]}; border-radius: 5px; padding: 2px 8px; '
            f'font-weight: bold; font-size: 11px; letter-spacing: 0.3px;">{info["label"]}</span>&nbsp;'
        )
        cursor = self._current_editor.textCursor()
        cursor.insertHtml(badge_html)
        self._current_editor.setFocus()

    def _insert_timestamp(self) -> None:
        if not self._current_editor:
            return
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        tag = f'<strong>[{now_str}]</strong> '
        cursor = self._current_editor.textCursor()
        cursor.insertHtml(tag)
        self._current_editor.setFocus()

    def set_split_export_actions_enabled(self, enabled: bool) -> None:
        """Enables or disables Split View HTML export and print actions."""
        if hasattr(self, "act_export_split_html"):
            self.act_export_split_html.setEnabled(bool(enabled))
        if hasattr(self, "act_print_split"):
            self.act_print_split.setEnabled(bool(enabled))

    def update_format_states(self, format: QTextCharFormat) -> None:
        """Updates bold/italic/underline action states based on current cursor position."""
        self.act_bold.setChecked(format.fontWeight() == QFont.Bold)
        self.act_italic.setChecked(format.fontItalic())
        self.act_underline.setChecked(format.fontUnderline())
