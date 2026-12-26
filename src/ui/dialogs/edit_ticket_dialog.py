"""Modal dialogs for editing ticket metadata and quick-adding MSP companies."""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.contacts_model import (
    COMPANY_AUTO_SHOW_ROLES,
    ROLE_DISPLAY_LABELS,
    CompanyContact,
    TicketContactRef,
    TicketContactsBundle,
    format_non_empty_contact_fields,
)
from src.core.guideit_bridge import resolve_guideit_launch_hint
from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    TicketMetadataSuggestion,
)
from src.services.ollama_action_service import (
    DEFAULT_OLLAMA_BASE_URL,
    suggest_ticket_metadata,
)
from src.ui.components.cyber_popup_chrome import (
    install_cyber_popup_chrome,
    pick_cyber_color,
)
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.ollama_worker import OllamaActionWorker, stop_ollama_worker
from src.ui.components.tab_widget import TAB_COLOR_PALETTE
from src.ui.components.taxonomy_tag_picker import TaxonomyTagPickerWidget
from src.ui.dialogs.archive_taxonomy_dialog import (
    _build_combined_suggestions,
    _resolve_selector_nodes_and_mode,
)
from src.ui.dialogs.company_contact_dialog import (
    CompanyContactDialog,
    build_role_pill_stylesheet,
)

_NONE_OPTION_LABEL = "— None —"
_CUSTOM_CONTACT_LABEL = "Custom / One-off..."
_CUSTOM_CONTACT_SENTINEL = -1


class QuickAddCompanyDialog(QDialog):
    """Lightweight modal dialog for creating a company inline from Edit Ticket Metadata."""

    def __init__(
        self,
        company_service: Any,
        *,
        initial_name: str = "",
        initial_primary_domain: str = "",
        initial_tenant_id: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.company_service = company_service
        self.created_company: Optional[dict[str, Any]] = None
        self.setWindowTitle("Quick-Add Company")
        self.setMinimumWidth(420)
        self.setModal(True)

        self._setup_ui(
            initial_name,
            initial_primary_domain=initial_primary_domain,
            initial_tenant_id=initial_tenant_id,
        )

    def _setup_ui(
        self,
        initial_name: str,
        *,
        initial_primary_domain: str = "",
        initial_tenant_id: str = "",
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 18)

        form = QFormLayout()
        form.setSpacing(10)

        self.txt_name = QLineEdit(initial_name.strip())
        self.txt_name.setPlaceholderText("Required (e.g. Alpine Ski House)")

        self.txt_shortcode = QLineEdit()
        self.txt_shortcode.setPlaceholderText("Optional (e.g. ASH)")

        self.cmb_language = QComboBox()
        self.cmb_language.addItems(["FR-CA", "EN-CA", "Bilingual"])

        self.txt_primary_domain = QLineEdit(initial_primary_domain.strip())
        self.txt_primary_domain.setPlaceholderText("Optional (e.g. alpineski.com)")

        self.txt_tenant_id = QLineEdit(initial_tenant_id.strip())
        self.txt_tenant_id.setPlaceholderText("Optional Entra Tenant UUID")

        self.txt_contact_email = QLineEdit()
        self.txt_contact_email.setPlaceholderText("Optional primary contact email")

        self.txt_notes = QPlainTextEdit()
        self.txt_notes.setPlaceholderText("Optional VPN, firewall, RMM/PSA, or escalation notes...")
        self.txt_notes.setFixedHeight(78)

        form.addRow("Company Name *:", self.txt_name)
        form.addRow("Shortcode:", self.txt_shortcode)
        form.addRow("Language:", self.cmb_language)
        form.addRow("Primary Domain:", self.txt_primary_domain)
        form.addRow("Tenant ID:", self.txt_tenant_id)
        form.addRow("Contact Email:", self.txt_contact_email)
        form.addRow("Notes:", self.txt_notes)
        layout.addLayout(form)

        self.lbl_error = QLabel("")
        self.lbl_error.setStyleSheet("color: #fca5a5; font-weight: 600;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Create Company")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._on_save)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self, title="🏢 Quick-Add Company")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _on_save(self) -> None:
        if self.company_service is None:
            self.lbl_error.setText("Company service is unavailable.")
            self.lbl_error.setVisible(True)
            return
        try:
            self.created_company = self.company_service.create_company(
                self.txt_name.text(),
                shortcode=self.txt_shortcode.text(),
                language=self.cmb_language.currentText(),
                primary_domain=self.txt_primary_domain.text(),
                tenant_id=self.txt_tenant_id.text(),
                contact_email=self.txt_contact_email.text(),
                notes=self.txt_notes.toPlainText(),
            )
        except ValueError as exc:
            self.lbl_error.setText(str(exc))
            self.lbl_error.setVisible(True)
            return
        self.accept()


class EditTicketDialog(QDialog):
    """Dialog for modifying ticket metadata with searchable Company dropdown & quick-add."""

    company_list_changed = Signal()

    def __init__(
        self,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        parent: Optional[QWidget] = None,
        *,
        company_id: Optional[str] = None,
        company_service: Any = None,
        tab_color: str = "",
        note_text: str = "",
        ollama_client: Any = None,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        ticket_id: Optional[int] = None,
        scratchpad_service: Any = None,
        guideit_bridge_service: Optional[Any] = None,
        on_open_in_guideit: Optional[Callable[[Optional[str], Optional[str]], tuple[bool, str]]] = None,
        saved_tags: Optional[Sequence[dict[str, object] | str]] = None,
        contacts_bundle: Optional[TicketContactsBundle] = None,
        on_send_to_m365: Optional[Callable[[str, str], None]] = None,
        on_manage_company_contacts: Optional[Callable[[str], None]] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("✏️ Edit Ticket Metadata")
        self.setMinimumWidth(1000)
        self.setModal(True)

        self._ticket_id: Optional[int] = ticket_id
        self._ticket_number = ticket_number
        self._client_name = client_name
        self._initial_company_id: Optional[str] = (company_id or "").strip() or None
        self._title = title
        self._selected_tab_color: str = (tab_color or "").strip()
        self.company_service = company_service
        self.scratchpad_service = scratchpad_service
        self._guideit_bridge_service = guideit_bridge_service
        self._on_open_in_guideit = on_open_in_guideit
        self._on_send_to_m365 = on_send_to_m365
        self._on_manage_company_contacts = on_manage_company_contacts
        self._initial_saved_tags: Optional[list[dict[str, object] | str]] = (
            list(saved_tags) if saved_tags is not None else None
        )
        if contacts_bundle is None and ticket_id is not None and scratchpad_service is not None:
            if hasattr(scratchpad_service, "get_ticket_contacts_bundle"):
                try:
                    contacts_bundle = scratchpad_service.get_ticket_contacts_bundle(ticket_id)
                except Exception:
                    contacts_bundle = None
        self._initial_contacts_bundle: Optional[TicketContactsBundle] = contacts_bundle
        self._company_contacts: list[CompanyContact] = []
        self._company_contacts_by_id: dict[int, CompanyContact] = {}
        self._main_contact_id: Optional[int] = (
            contacts_bundle.main_contact.contact_id
            if contacts_bundle is not None and contacts_bundle.main_contact is not None
            else None
        )
        self._creator_contact_id: Optional[int] = (
            contacts_bundle.ticket_creator.contact_id
            if (
                contacts_bundle is not None
                and not contacts_bundle.creator_same_as_main
                and contacts_bundle.ticket_creator is not None
            )
            else None
        )
        self._syncing_contacts_ui: bool = False
        self._auto_contact_rows: list[QFrame] = []
        self._loaded_taxonomy: Any = None
        self._extra_selector_nodes: list[dict[str, object]] = []
        self._companies_by_id: dict[str, dict[str, Any]] = {}
        self._companies_by_name_ci: dict[str, dict[str, Any]] = {}
        self._note_text: str = note_text or ""
        self._ollama_client = ollama_client
        self._ollama_base_url: str = (
            (ollama_base_url or "").strip()
            or (getattr(ollama_client, "base_url", "") or "").strip()
            or DEFAULT_OLLAMA_BASE_URL
        )
        self._ollama_model: str = (
            (ollama_model or "").strip()
            or (getattr(ollama_client, "model", "") or "").strip()
            or DEFAULT_OLLAMA_CHAT_MODEL
        )
        self._suggest_worker: Optional[OllamaActionWorker] = None
        self._suggest_request_id: int = 0
        self._pending_suggestion: Optional[TicketMetadataSuggestion] = None
        self._applied_triage_pill: str = ""
        self.client_completer: Optional[QCompleter] = None
        self.color_swatch_buttons: list[QToolButton] = []

        self._setup_ui()
        self._reload_companies(
            selected_name=self._client_name,
            selected_company_id=self._initial_company_id,
        )
        self._init_contacts_from_bundle()
        self._update_preview()
        install_cyber_popup_chrome(self, title="✏️ Edit Ticket Metadata")

    @property
    def selected_tab_color(self) -> str:
        """Returns the chosen hex tab accent color (or empty string if unchanged)."""
        return self._selected_tab_color

    @property
    def triage_pill_to_insert(self) -> str:
        """Returns the opted-in triage pill name when checked, else empty string."""
        if (
            self._applied_triage_pill
            and hasattr(self, "chk_insert_triage_pill")
            and not self.chk_insert_triage_pill.isHidden()
            and self.chk_insert_triage_pill.isChecked()
        ):
            return self._applied_triage_pill
        return ""

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(14, 8, 14, 8)

        # Compact 2-column body: Left = Metadata, Contacts & Tab Color, Right = Categorize & Tag
        body_row = QHBoxLayout()
        body_row.setSpacing(12)

        left_col = QWidget(self)
        left_col.setObjectName("editTicketLeftCol")
        left_col.setMinimumWidth(440)
        left_layout = QVBoxLayout(left_col)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        meta_hdr_row = QHBoxLayout()
        meta_hdr_row.setContentsMargins(0, 0, 0, 0)
        meta_hdr_row.setSpacing(8)
        meta_hdr = QLabel("📋 Ticket Details", left_col)
        meta_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #7dd3fc;")
        meta_hdr_row.addWidget(meta_hdr)
        meta_hdr_row.addStretch(1)

        self.btn_suggest_metadata = QPushButton("✨ AI Suggest Details", left_col)
        self.btn_suggest_metadata.setObjectName("btnSuggestMetadata")
        self.btn_suggest_metadata.setProperty("cyberSkipColorButton", True)
        self.btn_suggest_metadata.setAutoDefault(False)
        self.btn_suggest_metadata.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suggest_metadata.setToolTip(
            "Use local AI (Ollama) to suggest Company, Subject, and Triage Badge from the note"
        )
        self.btn_suggest_metadata.setStyleSheet(
            "QPushButton { color: #fde68a; background-color: rgba(217, 119, 6, 0.25); "
            "border: 1px solid rgba(251, 191, 36, 0.55); border-radius: 6px; "
            "padding: 2px 8px; font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { background-color: rgba(217, 119, 6, 0.45); color: #ffffff; }"
            "QPushButton:disabled { color: #64748b; border-color: rgba(100, 116, 139, 0.35); "
            "background-color: rgba(30, 41, 59, 0.45); }"
        )
        self.btn_suggest_metadata.setEnabled(bool(self._note_text.strip()))
        self.btn_suggest_metadata.clicked.connect(self._on_suggest_from_note_clicked)
        meta_hdr_row.addWidget(self.btn_suggest_metadata)
        left_layout.addLayout(meta_hdr_row)

        # Form fields
        form = QFormLayout()
        form.setSpacing(5)

        self.txt_ticket = QLineEdit(self._ticket_number)
        self.txt_ticket.setPlaceholderText("e.g. INC-4092, #10293")
        self.txt_ticket.textChanged.connect(self._update_preview)

        # Searchable Company dropdown + compact '+' quick-add button
        client_row = QHBoxLayout()
        client_row.setSpacing(6)
        self.cmb_client = QComboBox(self)
        self.cmb_client.setObjectName("cmbTicketClient")
        self.cmb_client.setEditable(True)
        self.cmb_client.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_client.setMinimumWidth(220)
        self.cmb_company = self.cmb_client
        self.txt_client = self.cmb_client.lineEdit()
        self.txt_client.setPlaceholderText("Select or search a company (links M365 & Company page)...")
        self.cmb_client.currentTextChanged.connect(self._on_client_text_changed)
        self.cmb_client.activated.connect(self._on_client_activated)
        client_row.addWidget(self.cmb_client, 1)

        self.btn_add_company = QPushButton("+", self)
        self.btn_add_company.setObjectName("btnQuickAddCompany")
        self.btn_add_company.setFixedSize(28, 28)
        self.btn_add_company.setToolTip("Add New Company")
        self.btn_add_company.setAccessibleName("Add New Company")
        self.btn_add_company.setVisible(self.company_service is not None)
        self.btn_add_company.clicked.connect(self._on_quick_add_company)
        client_row.addWidget(self.btn_add_company)

        self.lbl_company_link_status = QLabel("", self)
        self.lbl_company_link_status.setObjectName("lblCompanyLinkStatus")
        self.lbl_company_link_status.setWordWrap(True)
        self.lbl_company_link_status.setStyleSheet("font-size: 8.5pt; color: #94a3b8; padding-left: 2px;")

        self.txt_title = QLineEdit(self._title)
        self.txt_title.setPlaceholderText("e.g. VPN Disconnect, DNS Resolution Issue")
        self.txt_title.textChanged.connect(self._update_preview)

        form.addRow("Ticket #:", self.txt_ticket)
        form.addRow("Company:", client_row)
        form.addRow("", self.lbl_company_link_status)
        form.addRow("Subject:", self.txt_title)

        # Shiny animated multicolor Tab Color swatch boxes + custom color picker
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(3)
        self.swatch_group = QButtonGroup(self)
        self.swatch_group.setExclusive(True)
        for hex_col in TAB_COLOR_PALETTE:
            sw = QToolButton(self)
            sw.setFixedSize(18, 18)
            sw.setCheckable(True)
            sw.setProperty("cyberColorBox", True)
            sw.setToolTip(f"Tab Color {hex_col}")
            sw.setStyleSheet(
                f"QToolButton {{ background-color: {hex_col}; border-radius: 5px; border: 1px solid rgba(255,255,255,0.35); }}"
            )
            if self._selected_tab_color and self._selected_tab_color.lower() == hex_col.lower():
                sw.setChecked(True)
            sw.clicked.connect(lambda _checked=False, c=hex_col: self._set_selected_tab_color(c))
            self.swatch_group.addButton(sw)
            self.color_swatch_buttons.append(sw)
            swatch_row.addWidget(sw)

        self.btn_custom_tab_color = QToolButton(self)
        self.btn_custom_tab_color.setText("🎨")
        self.btn_custom_tab_color.setFixedSize(24, 22)
        self.btn_custom_tab_color.setStyleSheet("QToolButton { padding: 0px; }")
        self.btn_custom_tab_color.setToolTip("Pick Custom Tab Color")
        self.btn_custom_tab_color.clicked.connect(self._on_pick_custom_tab_color)
        swatch_row.addWidget(self.btn_custom_tab_color)
        swatch_row.addStretch(1)
        form.addRow("Tab Color:", swatch_row)

        left_layout.addLayout(form)

        # Live tab title & color box preview card
        self.preview_card = QFrame(self)
        self.preview_card.setObjectName("ticketPreviewCard")
        self.preview_card.setStyleSheet(
            "QFrame#ticketPreviewCard { background: rgba(11, 16, 38, 0.78); border-radius: 8px; }"
        )
        preview_row = QHBoxLayout(self.preview_card)
        preview_row.setContentsMargins(10, 6, 10, 6)
        preview_row.setSpacing(8)

        self.color_preview_box = QLabel(self.preview_card)
        self.color_preview_box.setFixedSize(20, 20)
        self.color_preview_box.setProperty("cyberColorBox", True)
        preview_row.addWidget(self.color_preview_box)

        self.lbl_preview = QLabel(self.preview_card)
        self.lbl_preview.setStyleSheet("color: #9cdcfe; font-weight: 600; padding: 2px;")
        preview_row.addWidget(self.lbl_preview, 1)
        left_layout.addWidget(self.preview_card)

        # Compact Ticket Contacts card (1- Main Contact & 2- Ticket Creator)
        self._build_ticket_contacts_section(left_layout)

        # Collapsible non-destructive AI Suggestion Strip (hidden until Suggest from Note completes)
        self.suggestion_strip = QFrame(self)
        self.suggestion_strip.setObjectName("ticketSuggestionStrip")
        self.suggestion_strip.setStyleSheet(
            "QFrame#ticketSuggestionStrip { background: rgba(15, 23, 42, 0.88); "
            "border: 1px solid rgba(56, 189, 248, 0.45); border-radius: 8px; }"
        )
        self.suggestion_strip.setVisible(False)
        strip_layout = QVBoxLayout(self.suggestion_strip)
        strip_layout.setContentsMargins(10, 7, 10, 7)
        strip_layout.setSpacing(5)

        self.lbl_suggestion_summary = QLabel("", self.suggestion_strip)
        self.lbl_suggestion_summary.setWordWrap(True)
        self.lbl_suggestion_summary.setStyleSheet("color: #e2e8f0; font-size: 9pt;")
        strip_layout.addWidget(self.lbl_suggestion_summary)

        strip_actions = QHBoxLayout()
        strip_actions.setSpacing(8)
        self.btn_apply_suggestion = QPushButton("Apply Suggestion", self.suggestion_strip)
        self.btn_apply_suggestion.setObjectName("btnApplyMetadataSuggestion")
        self.btn_apply_suggestion.clicked.connect(self._on_apply_suggestion_clicked)
        strip_actions.addWidget(self.btn_apply_suggestion)
        strip_actions.addStretch(1)
        strip_layout.addLayout(strip_actions)

        self.chk_insert_triage_pill = QCheckBox("", self.suggestion_strip)
        self.chk_insert_triage_pill.setObjectName("chkInsertTriagePill")
        self.chk_insert_triage_pill.setChecked(False)
        self.chk_insert_triage_pill.setVisible(False)
        strip_layout.addWidget(self.chk_insert_triage_pill)
        left_layout.addWidget(self.suggestion_strip)
        left_layout.addStretch(1)

        body_row.addWidget(left_col, 4)

        v_divider = QFrame(self)
        v_divider.setFrameShape(QFrame.Shape.VLine)
        v_divider.setStyleSheet("color: rgba(56, 189, 248, 0.25);")
        body_row.addWidget(v_divider)

        # Right column: Categorize & Tag (Platform + 2-tier Domain + Symptom + Resolution)
        right_col = QWidget(self)
        right_col.setMinimumWidth(520)
        right_layout = QVBoxLayout(right_col)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)

        tag_hdr_row = QHBoxLayout()
        tag_hdr_row.setContentsMargins(0, 0, 0, 0)
        tag_hdr_row.setSpacing(8)
        tag_hdr = QLabel("🏷️ Categorize & Tag", right_col)
        tag_hdr.setStyleSheet("font-size: 11px; font-weight: 700; color: #7dd3fc;")
        tag_hdr_row.addWidget(tag_hdr)
        tag_hdr_row.addStretch(1)

        self.btn_suggest_tags = QPushButton("✦ Suggest Tags", right_col)
        self.btn_suggest_tags.setObjectName("btnSuggestTags")
        self.btn_suggest_tags.setProperty("cyberSkipColorButton", True)
        self.btn_suggest_tags.setAutoDefault(False)
        self.btn_suggest_tags.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suggest_tags.setToolTip(
            "Instantly auto-suggest Platform, Domain, Symptom, and Resolution tag pills from ticket text"
        )
        self.btn_suggest_tags.setStyleSheet(
            "QPushButton { color: #ddd6fe; background-color: rgba(124, 58, 237, 0.30); "
            "border: 1px solid rgba(167, 139, 250, 0.55); border-radius: 6px; "
            "padding: 2px 8px; font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { background-color: rgba(124, 58, 237, 0.50); color: #ffffff; }"
        )
        self.btn_suggest_tags.clicked.connect(self._on_suggest_tags_clicked)
        tag_hdr_row.addWidget(self.btn_suggest_tags)
        right_layout.addLayout(tag_hdr_row)

        resolved_nodes, tax_mode, loaded_tax = _resolve_selector_nodes_and_mode(
            nodes=None,
            conn=None,
            scratchpad_service=self.scratchpad_service,
            guideit_bridge_service=self._guideit_bridge_service,
        )
        self._loaded_taxonomy = loaded_tax
        if resolved_nodes is not None:
            self._extra_selector_nodes = list(resolved_nodes)

        self.tag_picker = TaxonomyTagPickerWidget(
            nodes=resolved_nodes,
            conn=None,
            taxonomy_mode=tax_mode,
            parent=right_col,
        )
        self.pill_selector = self.tag_picker
        initial_tags = self._initial_saved_tags
        if initial_tags is None and self._ticket_id is not None and self.scratchpad_service is not None:
            try:
                initial_tags = list(self.scratchpad_service.get_ticket_taxonomy(self._ticket_id))
            except Exception:
                initial_tags = []

        if initial_tags:
            saved_ids = [
                str(entry).strip() if isinstance(entry, str) else str(entry.get("slug", "")).strip()
                for entry in initial_tags
            ]
            saved_ids = [sid for sid in saved_ids if sid]
            self.tag_picker.set_initial_state(saved_ids, ())
        elif (self._title or self._note_text).strip():
            auto_sug = _build_combined_suggestions(
                title=self._title,
                body_text=self._note_text,
                conn=None,
                loaded_tax=self._loaded_taxonomy,
                max_per_axis=2,
            )
            suggested_ids: list[str] = []
            for axis_key in ("platform", "domain", "symptom", "resolution"):
                limit = 2 if axis_key == "platform" else 1
                for item in (auto_sug.get(axis_key) or ())[:limit]:
                    sid = str(item.get("slug", "")).strip()
                    if sid and sid not in suggested_ids:
                        suggested_ids.append(sid)
            self.tag_picker.set_initial_state((), suggested_ids)

        right_layout.addWidget(self.tag_picker, 1)

        self.lbl_guideit_feedback = QLabel("", right_col)
        self.lbl_guideit_feedback.setWordWrap(True)
        self.lbl_guideit_feedback.setStyleSheet("color: #fde68a; font-size: 10.5px;")
        self.lbl_guideit_feedback.setVisible(False)
        right_layout.addWidget(self.lbl_guideit_feedback)

        body_row.addWidget(right_col, 6)
        layout.addLayout(body_row, 1)

        h_divider = QFrame(self)
        h_divider.setFrameShape(QFrame.Shape.HLine)
        h_divider.setStyleSheet("color: rgba(56, 189, 248, 0.22);")
        layout.addWidget(h_divider)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.btn_guideit = QPushButton("📖 GuideIT", self)
        self.btn_guideit.setObjectName("btnGuideIT")
        self.btn_guideit.setAutoDefault(False)
        self.btn_guideit.setToolTip("Open GuideIT Master filtered to selected Domain / Platform")
        self.btn_guideit.clicked.connect(self._on_guideit_clicked)
        btn_layout.addWidget(self.btn_guideit)

        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Details", self)
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self.accept)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _on_suggest_from_note_clicked(self) -> None:
        if not self._note_text.strip():
            self.lbl_suggestion_summary.setText("Note is empty — type ticket details first.")
            self.lbl_suggestion_summary.setStyleSheet("color: #fbbf24; font-size: 9.5pt;")
            self.btn_apply_suggestion.setVisible(False)
            self.chk_insert_triage_pill.setVisible(False)
            self.suggestion_strip.setVisible(True)
            return

        stop_ollama_worker(self._suggest_worker)
        self._suggest_request_id += 1
        req_id = self._suggest_request_id
        self.btn_suggest_metadata.setEnabled(False)
        self.btn_suggest_metadata.setText("Suggesting...")

        companies = (
            self.company_service.list_companies()
            if self.company_service is not None and hasattr(self.company_service, "list_companies")
            else []
        )
        current_meta = self.get_data()
        note_copy = self._note_text
        base_url = self._ollama_base_url
        model = self._ollama_model
        client = self._ollama_client

        worker = OllamaActionWorker(
            req_id,
            lambda: suggest_ticket_metadata(
                note_copy,
                companies,
                current_meta,
                base_url=base_url,
                model=model,
                client=client,
            ),
            parent=self,
        )
        self._suggest_worker = worker
        worker.finished.connect(self._on_suggest_metadata_finished)
        worker.failed.connect(self._on_suggest_metadata_failed)
        worker.start()

    def _on_suggest_metadata_finished(self, request_id: int, result: object) -> None:
        if request_id != self._suggest_request_id:
            return
        self._suggest_worker = None
        self.btn_suggest_metadata.setText("✨ AI Suggest Details")
        self.btn_suggest_metadata.setEnabled(bool(self._note_text.strip()))
        if not isinstance(result, TicketMetadataSuggestion):
            return

        self._pending_suggestion = result
        parts: list[str] = []
        parts.append(f"Company: {result.company_name or '(no directory match)'}")
        parts.append(f"Subject: {result.subject or '(none)'}")
        if result.triage_pill:
            parts.append(f"Triage Pill: [{result.triage_pill}]")
        summary_line = "  |  ".join(parts)
        if result.missing_info_hint:
            summary_line += f"\nNote: {result.missing_info_hint}"

        self.lbl_suggestion_summary.setStyleSheet("color: #e2e8f0; font-size: 9.5pt;")
        self.lbl_suggestion_summary.setText(summary_line)
        has_applicable = bool(result.company_name or result.subject or result.triage_pill)
        self.btn_apply_suggestion.setVisible(has_applicable)
        self.btn_apply_suggestion.setEnabled(has_applicable)
        self.chk_insert_triage_pill.setVisible(False)
        self.chk_insert_triage_pill.setChecked(False)
        self._applied_triage_pill = ""
        self.suggestion_strip.setVisible(True)

    def _on_suggest_metadata_failed(self, request_id: int, error_msg: str) -> None:
        if request_id != self._suggest_request_id:
            return
        self._suggest_worker = None
        self.btn_suggest_metadata.setText("✨ AI Suggest Details")
        self.btn_suggest_metadata.setEnabled(bool(self._note_text.strip()))
        self.lbl_suggestion_summary.setStyleSheet("color: #fbbf24; font-size: 9.5pt;")
        self.lbl_suggestion_summary.setText(f"Ollama unavailable — {error_msg}")
        self.btn_apply_suggestion.setVisible(False)
        self.chk_insert_triage_pill.setVisible(False)
        self.suggestion_strip.setVisible(True)

    def _on_apply_suggestion_clicked(self) -> None:
        sugg = self._pending_suggestion
        if sugg is None:
            return
        if sugg.company_name:
            for i in range(1, self.cmb_client.count()):
                if self.cmb_client.itemText(i).casefold() == sugg.company_name.casefold():
                    self.cmb_client.setCurrentIndex(i)
                    break
        if sugg.subject:
            self.txt_title.setText(sugg.subject)
        if sugg.triage_pill:
            self._applied_triage_pill = sugg.triage_pill
            self.chk_insert_triage_pill.setText(
                f"Insert [{sugg.triage_pill}] triage badge into note on Save"
            )
            self.chk_insert_triage_pill.setVisible(True)
        self._update_preview()

    def _cleanup_suggest_worker(self) -> None:
        self._suggest_request_id += 1
        stop_ollama_worker(self._suggest_worker)
        self._suggest_worker = None

    def done(self, result: int) -> None:
        self._cleanup_suggest_worker()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cleanup_suggest_worker()
        super().closeEvent(event)

    def _reload_companies(
        self,
        selected_name: Optional[str] = None,
        selected_company_id: Optional[str] = None,
    ) -> None:
        target = (
            self._normalized_client_value()
            if selected_name is None
            else (selected_name or "").strip()
        )
        target_id = (selected_company_id or "").strip()
        names: list[str] = []
        self._companies_by_id = {}
        self._companies_by_name_ci = {}
        self.cmb_client.blockSignals(True)
        self.cmb_client.clear()
        self.cmb_client.addItem(_NONE_OPTION_LABEL, "")
        if self.company_service is not None:
            for comp in self.company_service.list_companies():
                cname = comp["display_name"]
                cid = str(comp["company_id"])
                self.cmb_client.addItem(cname, cid)
                self._companies_by_id[cid] = comp
                self._companies_by_name_ci[cname.casefold()] = comp
                names.append(cname)

        completer = QCompleter(names, self.cmb_client)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.cmb_client.setCompleter(completer)
        self.client_completer = completer

        matched_idx = -1
        if target_id:
            for i in range(1, self.cmb_client.count()):
                if str(self.cmb_client.itemData(i) or "") == target_id:
                    matched_idx = i
                    break
        if matched_idx < 0 and target:
            for i in range(1, self.cmb_client.count()):
                if self.cmb_client.itemText(i).casefold() == target.casefold():
                    matched_idx = i
                    break
        if matched_idx >= 0:
            self.cmb_client.setCurrentIndex(matched_idx)
        else:
            self.cmb_client.setCurrentIndex(0)
            self.cmb_client.setEditText(target)
        self.cmb_client.blockSignals(False)

    def _resolve_selected_company(self) -> Optional[dict[str, Any]]:
        raw_name = self._normalized_client_value()
        if not raw_name:
            return None
        cur_idx = self.cmb_client.currentIndex()
        if cur_idx > 0 and self.cmb_client.itemText(cur_idx).casefold() == raw_name.casefold():
            cid = str(self.cmb_client.itemData(cur_idx) or "").strip()
            if cid and cid in self._companies_by_id:
                return self._companies_by_id[cid]
        comp = self._companies_by_name_ci.get(raw_name.casefold())
        if comp is not None:
            return comp
        if self.company_service is not None and hasattr(self.company_service, "get_company_by_name"):
            return self.company_service.get_company_by_name(raw_name)
        return None

    def _resolve_selected_company_id(self) -> Optional[str]:
        comp = self._resolve_selected_company()
        if comp is not None:
            return str(comp.get("company_id") or "").strip() or None
        return None

    def _update_company_link_status(self) -> None:
        if not hasattr(self, "lbl_company_link_status"):
            return
        raw_name = self._normalized_client_value()
        matched = self._resolve_selected_company()
        if matched is not None:
            cname = matched["display_name"]
            if matched.get("is_m365_ready"):
                dom = matched.get("primary_domain", "")
                dom_suffix = f" ({dom})" if dom else ""
                self.lbl_company_link_status.setText(
                    f"🔗 Linked to {cname} • ☁️ M365 Ready{dom_suffix} — auto-selected in M365 Launcher"
                )
                self.lbl_company_link_status.setStyleSheet(
                    "font-size: 8.5pt; color: #4ade80; padding-left: 2px;"
                )
            else:
                self.lbl_company_link_status.setText(
                    f"🔗 Linked to {cname} • Company Directory (add Tenant ID/Domain in 🏢 for M365)"
                )
                self.lbl_company_link_status.setStyleSheet(
                    "font-size: 8.5pt; color: #67e8f9; padding-left: 2px;"
                )
        elif raw_name:
            self.lbl_company_link_status.setText(
                "⚠️ Unlinked client — pick a Company above or click + to add & link"
            )
            self.lbl_company_link_status.setStyleSheet(
                "font-size: 8.5pt; color: #fbbf24; padding-left: 2px;"
            )
        else:
            self.lbl_company_link_status.setText(
                "No company linked — select a Company to connect M365 Launcher & 🏢 Company page"
            )
            self.lbl_company_link_status.setStyleSheet(
                "font-size: 8.5pt; color: #94a3b8; padding-left: 2px;"
            )

    def _build_ticket_contacts_section(self, left_layout: QVBoxLayout) -> None:
        """Builds compact per-ticket Main/Creator inputs and auto-shown company contacts strip."""
        self.contacts_card = QFrame(self)
        self.contacts_card.setObjectName("ticketContactsCard")
        self.contacts_card.setStyleSheet(
            "QFrame#ticketContactsCard { background: rgba(11, 16, 38, 0.72); "
            "border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 7px; }"
        )
        c_vbox = QVBoxLayout(self.contacts_card)
        c_vbox.setContentsMargins(8, 6, 8, 6)
        c_vbox.setSpacing(4)

        mini_btn_style = (
            "QPushButton { padding: 1px 5px; font-size: 8pt; border-radius: 4px; "
            "background: rgba(30, 41, 59, 0.88); border: 1px solid rgba(100, 116, 139, 0.45); color: #e2e8f0; }"
            "QPushButton:hover { border-color: #38bdf8; color: #ffffff; }"
        )

        # --- 1. Main Contact ---
        main_hdr = QHBoxLayout()
        main_hdr.setSpacing(4)
        lbl_main = QLabel("1. Main Contact:", self.contacts_card)
        lbl_main.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #7dd3fc; border: none;")
        main_hdr.addWidget(lbl_main)

        self.cmb_main_contact = QComboBox(self.contacts_card)
        self.cmb_main_contact.setObjectName("cmbMainContact")
        self.cmb_main_contact.setMinimumWidth(140)
        self.cmb_main_contact.currentIndexChanged.connect(self._on_main_contact_combo_changed)
        main_hdr.addWidget(self.cmb_main_contact, 1)

        self.btn_main_copy_email = QPushButton("📋", self.contacts_card)
        self.btn_main_copy_email.setObjectName("btnMainCopyEmail")
        self.btn_main_copy_email.setToolTip("Copy Main Contact Email")
        self.btn_main_copy_email.setStyleSheet(mini_btn_style)
        self.btn_main_copy_email.setVisible(False)
        self.btn_main_copy_email.clicked.connect(
            lambda: self._copy_email_to_clipboard(self.txt_main_email.text())
        )
        main_hdr.addWidget(self.btn_main_copy_email)

        self.btn_main_m365 = QPushButton("⚡ M365", self.contacts_card)
        self.btn_main_m365.setObjectName("btnMainSendM365")
        self.btn_main_m365.setToolTip("Send Main Contact Email to M365 Launcher target")
        self.btn_main_m365.setStyleSheet(mini_btn_style)
        self.btn_main_m365.setVisible(False)
        self.btn_main_m365.clicked.connect(
            lambda: self._send_email_to_m365(self.txt_main_email.text())
        )
        main_hdr.addWidget(self.btn_main_m365)

        self.btn_main_save_to_company = QPushButton("➕ Save", self.contacts_card)
        self.btn_main_save_to_company.setObjectName("btnMainSaveToCompany")
        self.btn_main_save_to_company.setToolTip("Save this one-off Main Contact to the linked Company")
        self.btn_main_save_to_company.setStyleSheet(mini_btn_style)
        self.btn_main_save_to_company.setVisible(False)
        self.btn_main_save_to_company.clicked.connect(lambda: self._save_one_off_to_company("main"))
        main_hdr.addWidget(self.btn_main_save_to_company)
        c_vbox.addLayout(main_hdr)

        main_fields = QHBoxLayout()
        main_fields.setSpacing(4)
        self.txt_main_name = QLineEdit(self.contacts_card)
        self.txt_main_name.setObjectName("txtMainContactName")
        self.txt_main_name.setPlaceholderText("Name")
        self.txt_main_email = QLineEdit(self.contacts_card)
        self.txt_main_email.setObjectName("txtMainContactEmail")
        self.txt_main_email.setPlaceholderText("Email / UPN")
        self.txt_main_phone = QLineEdit(self.contacts_card)
        self.txt_main_phone.setObjectName("txtMainContactPhone")
        self.txt_main_phone.setPlaceholderText("Phone / Ext")
        for w in (self.txt_main_name, self.txt_main_email, self.txt_main_phone):
            w.textEdited.connect(self._on_main_contact_text_edited)
            w.textChanged.connect(self._on_contact_fields_changed)
        main_fields.addWidget(self.txt_main_name, 3)
        main_fields.addWidget(self.txt_main_email, 4)
        main_fields.addWidget(self.txt_main_phone, 2)
        c_vbox.addLayout(main_fields)

        # --- 2. Ticket Creator ---
        creator_toggle_row = QHBoxLayout()
        creator_toggle_row.setSpacing(6)
        lbl_creator = QLabel("2. Ticket Creator:", self.contacts_card)
        lbl_creator.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #c4b5fd; border: none;")
        creator_toggle_row.addWidget(lbl_creator)

        self.chk_creator_same_as_main = QCheckBox("Same as Main Contact", self.contacts_card)
        self.chk_creator_same_as_main.setObjectName("chkCreatorSameAsMain")
        self.chk_creator_same_as_main.setChecked(True)
        self.chk_creator_same_as_main.setStyleSheet("font-size: 8.5pt; color: #cbd5e1;")
        self.chk_creator_same_as_main.toggled.connect(self._on_creator_same_toggled)
        creator_toggle_row.addWidget(self.chk_creator_same_as_main)
        creator_toggle_row.addStretch(1)
        c_vbox.addLayout(creator_toggle_row)

        self.creator_fields_widget = QWidget(self.contacts_card)
        self.creator_fields_widget.setObjectName("creatorFieldsWidget")
        cr_vbox = QVBoxLayout(self.creator_fields_widget)
        cr_vbox.setContentsMargins(0, 0, 0, 0)
        cr_vbox.setSpacing(3)

        cr_hdr = QHBoxLayout()
        cr_hdr.setSpacing(4)
        self.cmb_creator_contact = QComboBox(self.creator_fields_widget)
        self.cmb_creator_contact.setObjectName("cmbCreatorContact")
        self.cmb_creator_contact.setMinimumWidth(140)
        self.cmb_creator_contact.currentIndexChanged.connect(self._on_creator_contact_combo_changed)
        cr_hdr.addWidget(self.cmb_creator_contact, 1)

        self.btn_creator_copy_email = QPushButton("📋", self.creator_fields_widget)
        self.btn_creator_copy_email.setObjectName("btnCreatorCopyEmail")
        self.btn_creator_copy_email.setToolTip("Copy Ticket Creator Email")
        self.btn_creator_copy_email.setStyleSheet(mini_btn_style)
        self.btn_creator_copy_email.setVisible(False)
        self.btn_creator_copy_email.clicked.connect(
            lambda: self._copy_email_to_clipboard(self.txt_creator_email.text())
        )
        cr_hdr.addWidget(self.btn_creator_copy_email)

        self.btn_creator_m365 = QPushButton("⚡ M365", self.creator_fields_widget)
        self.btn_creator_m365.setObjectName("btnCreatorSendM365")
        self.btn_creator_m365.setToolTip("Send Ticket Creator Email to M365 Launcher target")
        self.btn_creator_m365.setStyleSheet(mini_btn_style)
        self.btn_creator_m365.setVisible(False)
        self.btn_creator_m365.clicked.connect(
            lambda: self._send_email_to_m365(self.txt_creator_email.text())
        )
        cr_hdr.addWidget(self.btn_creator_m365)

        self.btn_creator_save_to_company = QPushButton("➕ Save", self.creator_fields_widget)
        self.btn_creator_save_to_company.setObjectName("btnCreatorSaveToCompany")
        self.btn_creator_save_to_company.setToolTip("Save this one-off Ticket Creator to the linked Company")
        self.btn_creator_save_to_company.setStyleSheet(mini_btn_style)
        self.btn_creator_save_to_company.setVisible(False)
        self.btn_creator_save_to_company.clicked.connect(lambda: self._save_one_off_to_company("creator"))
        cr_hdr.addWidget(self.btn_creator_save_to_company)
        cr_vbox.addLayout(cr_hdr)

        cr_fields = QHBoxLayout()
        cr_fields.setSpacing(4)
        self.txt_creator_name = QLineEdit(self.creator_fields_widget)
        self.txt_creator_name.setObjectName("txtCreatorContactName")
        self.txt_creator_name.setPlaceholderText("Name")
        self.txt_creator_email = QLineEdit(self.creator_fields_widget)
        self.txt_creator_email.setObjectName("txtCreatorContactEmail")
        self.txt_creator_email.setPlaceholderText("Email / UPN")
        self.txt_creator_phone = QLineEdit(self.creator_fields_widget)
        self.txt_creator_phone.setObjectName("txtCreatorContactPhone")
        self.txt_creator_phone.setPlaceholderText("Phone / Ext")
        for w in (self.txt_creator_name, self.txt_creator_email, self.txt_creator_phone):
            w.textEdited.connect(self._on_creator_contact_text_edited)
            w.textChanged.connect(self._on_contact_fields_changed)
        cr_fields.addWidget(self.txt_creator_name, 3)
        cr_fields.addWidget(self.txt_creator_email, 4)
        cr_fields.addWidget(self.txt_creator_phone, 2)
        cr_vbox.addLayout(cr_fields)

        self.creator_fields_widget.setVisible(False)
        c_vbox.addWidget(self.creator_fields_widget)

        self.lbl_contact_action_feedback = QLabel("", self.contacts_card)
        self.lbl_contact_action_feedback.setObjectName("lblContactActionFeedback")
        self.lbl_contact_action_feedback.setStyleSheet("font-size: 8pt; color: #6ee7b7; border: none;")
        self.lbl_contact_action_feedback.setVisible(False)
        c_vbox.addWidget(self.lbl_contact_action_feedback)

        left_layout.addWidget(self.contacts_card)

        # --- 3/4/5. Auto-Shown Company Escalation & VIP Contacts Strip (hide when empty) ---
        self.company_auto_contacts_card = QFrame(self)
        self.company_auto_contacts_card.setObjectName("companyAutoContactsCard")
        self.company_auto_contacts_card.setStyleSheet(
            "QFrame#companyAutoContactsCard { background: rgba(15, 23, 42, 0.78); "
            "border: 1px solid rgba(52, 211, 153, 0.32); border-radius: 7px; }"
        )
        auto_outer = QVBoxLayout(self.company_auto_contacts_card)
        auto_outer.setContentsMargins(8, 5, 8, 5)
        auto_outer.setSpacing(3)

        auto_hdr = QHBoxLayout()
        auto_hdr.setSpacing(6)
        lbl_auto_title = QLabel("Company Key Contacts", self.company_auto_contacts_card)
        lbl_auto_title.setStyleSheet("font-size: 8.2pt; font-weight: 700; color: #6ee7b7; border: none;")
        auto_hdr.addWidget(lbl_auto_title, 1)
        auto_outer.addLayout(auto_hdr)

        self.company_auto_contacts_scroll = QScrollArea(self.company_auto_contacts_card)
        self.company_auto_contacts_scroll.setWidgetResizable(True)
        self.company_auto_contacts_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.company_auto_contacts_scroll.setMaximumHeight(96)
        self.company_auto_contacts_scroll.setStyleSheet("background: transparent; border: none;")

        self.company_auto_contacts_container = QWidget(self.company_auto_contacts_scroll)
        self.company_auto_contacts_container.setStyleSheet("background: transparent;")
        self.company_auto_contacts_layout = QVBoxLayout(self.company_auto_contacts_container)
        self.company_auto_contacts_layout.setContentsMargins(0, 0, 0, 0)
        self.company_auto_contacts_layout.setSpacing(3)
        self.company_auto_contacts_scroll.setWidget(self.company_auto_contacts_container)
        auto_outer.addWidget(self.company_auto_contacts_scroll)

        self.company_auto_contacts_card.setVisible(False)
        left_layout.addWidget(self.company_auto_contacts_card)

        self.btn_manage_company_contacts = QPushButton("Manage Company Contacts…", self)
        self.btn_manage_company_contacts.setObjectName("btnManageCompanyContacts")
        self.btn_manage_company_contacts.setFlat(True)
        self.btn_manage_company_contacts.setStyleSheet(
            "QPushButton { color: #94a3b8; font-size: 8pt; text-align: left; padding: 1px 2px; border: none; }"
            "QPushButton:hover { color: #38bdf8; text-decoration: underline; }"
        )
        self.btn_manage_company_contacts.setVisible(False)
        self.btn_manage_company_contacts.clicked.connect(self._on_manage_company_contacts_clicked)
        left_layout.addWidget(self.btn_manage_company_contacts)

    def _clear_auto_contacts_layout(self) -> None:
        while self.company_auto_contacts_layout.count():
            item = self.company_auto_contacts_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._auto_contact_rows = []

    def _load_company_contacts_for_selected(self) -> list[CompanyContact]:
        comp = self._resolve_selected_company()
        if (
            comp is None
            or self.company_service is None
            or not hasattr(self.company_service, "list_company_contacts")
        ):
            return []
        cid = str(comp.get("company_id") or "").strip()
        if not cid:
            return []
        try:
            return list(self.company_service.list_company_contacts(cid))
        except Exception:
            return []

    @staticmethod
    def _contact_combo_label(c: CompanyContact) -> str:
        name = (c.full_name or "").strip()
        email = (c.email or "").strip()
        if name and email:
            base = f"{name} ({email})"
        else:
            base = name or email
        if c.is_vip:
            return f"{base} [⭐ VIP]"
        return base

    def _populate_contact_combo(
        self,
        combo: QComboBox,
        contacts: list[CompanyContact],
        selected_id: Optional[int],
        *,
        is_custom: bool,
        include_none: bool = True,
    ) -> None:
        combo.blockSignals(True)
        combo.clear()
        if include_none:
            combo.addItem(_NONE_OPTION_LABEL, None)
        matched_idx = -1
        for c in contacts:
            combo.addItem(self._contact_combo_label(c), c.id)
            if selected_id is not None and c.id == selected_id:
                matched_idx = combo.count() - 1
        combo.addItem(_CUSTOM_CONTACT_LABEL, _CUSTOM_CONTACT_SENTINEL)
        if selected_id is not None and matched_idx >= 0:
            combo.setCurrentIndex(matched_idx)
        elif is_custom or not include_none:
            combo.setCurrentIndex(combo.count() - 1)
        else:
            combo.setCurrentIndex(0)
        combo.blockSignals(False)

    def _refresh_company_contacts_ui(self) -> None:
        if not hasattr(self, "cmb_main_contact"):
            return
        contacts = self._load_company_contacts_for_selected()
        self._company_contacts = contacts
        self._company_contacts_by_id = {c.id: c for c in contacts if c.id is not None}

        if self._main_contact_id is not None and self._main_contact_id not in self._company_contacts_by_id:
            self._main_contact_id = None
        if self._creator_contact_id is not None and self._creator_contact_id not in self._company_contacts_by_id:
            self._creator_contact_id = None

        main_has_text = bool(
            self.txt_main_name.text().strip()
            or self.txt_main_email.text().strip()
            or self.txt_main_phone.text().strip()
        )
        creator_has_text = bool(
            self.txt_creator_name.text().strip()
            or self.txt_creator_email.text().strip()
            or self.txt_creator_phone.text().strip()
        )
        self._populate_contact_combo(
            self.cmb_main_contact,
            contacts,
            self._main_contact_id,
            is_custom=(self._main_contact_id is None and main_has_text),
        )
        self._populate_contact_combo(
            self.cmb_creator_contact,
            contacts,
            self._creator_contact_id,
            is_custom=(self._creator_contact_id is None and creator_has_text),
            include_none=False,
        )
        self._render_auto_shown_company_contacts(contacts)
        self._update_contact_quick_buttons()

    def _render_auto_shown_company_contacts(self, contacts: list[CompanyContact]) -> None:
        self._clear_auto_contacts_layout()
        comp = self._resolve_selected_company()
        auto_role_set = set(COMPANY_AUTO_SHOW_ROLES)
        shown_contacts = [c for c in contacts if any(r in auto_role_set for r in c.roles)]

        if not shown_contacts:
            self.company_auto_contacts_card.setVisible(False)
            self.btn_manage_company_contacts.setVisible(comp is not None)
            return

        self.btn_manage_company_contacts.setVisible(False)
        mini_btn_style = (
            "QPushButton { padding: 1px 4px; font-size: 7.8pt; border-radius: 4px; "
            "background: rgba(30, 41, 59, 0.88); border: 1px solid rgba(100, 116, 139, 0.45); color: #e2e8f0; }"
            "QPushButton:hover { border-color: #38bdf8; color: #ffffff; }"
        )
        # Sort VIPs first
        ordered = sorted(shown_contacts, key=lambda c: (0 if c.is_vip else 1, (c.full_name or c.email).casefold()))
        for contact in ordered:
            row_frame = QFrame(self.company_auto_contacts_container)
            row_frame.setObjectName("autoCompanyContactRow")
            border_c = "rgba(250, 204, 21, 0.40)" if contact.is_vip else "rgba(71, 85, 105, 0.45)"
            row_frame.setStyleSheet(
                f"QFrame#autoCompanyContactRow {{ background: rgba(30, 41, 59, 0.55); "
                f"border: 1px solid {border_c}; border-radius: 5px; }}"
            )
            r_vbox = QVBoxLayout(row_frame)
            r_vbox.setContentsMargins(6, 3, 6, 3)
            r_vbox.setSpacing(1)

            top = QHBoxLayout()
            top.setSpacing(4)
            disp_name = contact.full_name.strip() or contact.email.strip()
            lbl_n = QLabel(disp_name, row_frame)
            lbl_n.setStyleSheet(
                f"font-size: 8.2pt; font-weight: 700; color: {'#fde047' if contact.is_vip else '#e2e8f0'}; "
                "border: none; background: transparent;"
            )
            top.addWidget(lbl_n)

            for role_id in contact.roles:
                if role_id not in auto_role_set:
                    continue
                badge = QLabel(ROLE_DISPLAY_LABELS[role_id], row_frame)
                badge.setObjectName("lblAutoContactRoleBadge")
                badge.setProperty("roleId", role_id)
                badge.setStyleSheet(build_role_pill_stylesheet(role_id))
                top.addWidget(badge)

            top.addStretch(1)
            email_val = (contact.email or "").strip()
            if email_val:
                btn_cp = QPushButton("📋", row_frame)
                btn_cp.setObjectName("btnAutoContactCopyEmail")
                btn_cp.setToolTip(f"Copy Email: {email_val}")
                btn_cp.setStyleSheet(mini_btn_style)
                btn_cp.clicked.connect(lambda _c=False, e=email_val: self._copy_email_to_clipboard(e))
                top.addWidget(btn_cp)

                btn_m3 = QPushButton("⚡ M365", row_frame)
                btn_m3.setObjectName("btnAutoContactSendM365")
                btn_m3.setToolTip(f"Send {email_val} to M365 Launcher target")
                btn_m3.setStyleSheet(mini_btn_style)
                btn_m3.clicked.connect(lambda _c=False, e=email_val: self._send_email_to_m365(e))
                top.addWidget(btn_m3)

            r_vbox.addLayout(top)

            details = [
                f"{lbl}: {val}"
                for lbl, val in format_non_empty_contact_fields(contact)
                if lbl not in ("Name", "Notes")
            ]
            if details:
                lbl_d = QLabel(" • ".join(details), row_frame)
                lbl_d.setObjectName("lblAutoContactDetails")
                lbl_d.setStyleSheet(
                    "font-size: 7.8pt; color: #cbd5e1; border: none; background: transparent;"
                )
                lbl_d.setWordWrap(True)
                r_vbox.addWidget(lbl_d)

            self.company_auto_contacts_layout.addWidget(row_frame)
            self._auto_contact_rows.append(row_frame)

        self.company_auto_contacts_card.setVisible(True)

    def _init_contacts_from_bundle(self) -> None:
        if not hasattr(self, "txt_main_name"):
            return
        self._syncing_contacts_ui = True
        try:
            bundle = self._initial_contacts_bundle
            main_ref = bundle.main_contact if bundle is not None else None
            creator_ref = bundle.ticket_creator if bundle is not None else None

            if main_ref is not None:
                self._main_contact_id = main_ref.contact_id
                self.txt_main_name.setText(main_ref.full_name)
                self.txt_main_email.setText(main_ref.email)
                self.txt_main_phone.setText(main_ref.phone)
            else:
                self._main_contact_id = None
                self.txt_main_name.clear()
                self.txt_main_email.clear()
                self.txt_main_phone.clear()

            has_distinct_creator = (
                bundle is not None
                and not bundle.creator_same_as_main
                and creator_ref is not None
                and not creator_ref.is_empty
            )
            if has_distinct_creator and creator_ref is not None:
                self._creator_contact_id = creator_ref.contact_id
                self.txt_creator_name.setText(creator_ref.full_name)
                self.txt_creator_email.setText(creator_ref.email)
                self.txt_creator_phone.setText(creator_ref.phone)
                self.chk_creator_same_as_main.setChecked(False)
                self.creator_fields_widget.setVisible(True)
            else:
                self._creator_contact_id = None
                self.txt_creator_name.clear()
                self.txt_creator_email.clear()
                self.txt_creator_phone.clear()
                self.chk_creator_same_as_main.setChecked(True)
                self.creator_fields_widget.setVisible(False)
        finally:
            self._syncing_contacts_ui = False

        self._refresh_company_contacts_ui()

    def _on_main_contact_combo_changed(self, index: int) -> None:
        if self._syncing_contacts_ui or index < 0:
            return
        data = self.cmb_main_contact.itemData(index)
        self._syncing_contacts_ui = True
        try:
            if data is None:
                self._main_contact_id = None
                self.txt_main_name.clear()
                self.txt_main_email.clear()
                self.txt_main_phone.clear()
            elif data == _CUSTOM_CONTACT_SENTINEL:
                self._main_contact_id = None
            else:
                ct = self._company_contacts_by_id.get(int(data))
                if ct is not None:
                    self._main_contact_id = ct.id
                    self.txt_main_name.setText(ct.full_name)
                    self.txt_main_email.setText(ct.email)
                    self.txt_main_phone.setText(ct.phone)
        finally:
            self._syncing_contacts_ui = False
        self._update_contact_quick_buttons()
        self._update_preview_label_only()

    def _on_creator_contact_combo_changed(self, index: int) -> None:
        if self._syncing_contacts_ui or index < 0:
            return
        data = self.cmb_creator_contact.itemData(index)
        self._syncing_contacts_ui = True
        try:
            if data is None:
                self._creator_contact_id = None
                self.txt_creator_name.clear()
                self.txt_creator_email.clear()
                self.txt_creator_phone.clear()
            elif data == _CUSTOM_CONTACT_SENTINEL:
                self._creator_contact_id = None
            else:
                ct = self._company_contacts_by_id.get(int(data))
                if ct is not None:
                    self._creator_contact_id = ct.id
                    self.txt_creator_name.setText(ct.full_name)
                    self.txt_creator_email.setText(ct.email)
                    self.txt_creator_phone.setText(ct.phone)
        finally:
            self._syncing_contacts_ui = False
        self._update_contact_quick_buttons()
        self._update_preview_label_only()

    def _on_main_contact_text_edited(self, _text: str) -> None:
        if self._syncing_contacts_ui:
            return
        self._main_contact_id = None
        custom_idx = self.cmb_main_contact.findData(_CUSTOM_CONTACT_SENTINEL)
        if custom_idx >= 0 and self.cmb_main_contact.currentIndex() != custom_idx:
            self.cmb_main_contact.blockSignals(True)
            self.cmb_main_contact.setCurrentIndex(custom_idx)
            self.cmb_main_contact.blockSignals(False)

    def _on_creator_contact_text_edited(self, _text: str) -> None:
        if self._syncing_contacts_ui:
            return
        self._creator_contact_id = None
        custom_idx = self.cmb_creator_contact.findData(_CUSTOM_CONTACT_SENTINEL)
        if custom_idx >= 0 and self.cmb_creator_contact.currentIndex() != custom_idx:
            self.cmb_creator_contact.blockSignals(True)
            self.cmb_creator_contact.setCurrentIndex(custom_idx)
            self.cmb_creator_contact.blockSignals(False)

    def _on_contact_fields_changed(self, _text: str) -> None:
        if self._syncing_contacts_ui:
            return
        self._update_contact_quick_buttons()
        self._update_preview_label_only()

    def _on_creator_same_toggled(self, checked: bool) -> None:
        self.creator_fields_widget.setVisible(not checked)
        self._update_contact_quick_buttons()
        self._update_preview_label_only()

    def _update_contact_quick_buttons(self) -> None:
        if not hasattr(self, "btn_main_copy_email"):
            return
        has_company = self._resolve_selected_company() is not None
        main_email = self.txt_main_email.text().strip()
        main_has_identity = bool(self.txt_main_name.text().strip() or main_email)
        self.btn_main_copy_email.setVisible(bool(main_email))
        self.btn_main_m365.setVisible(bool(main_email))
        self.btn_main_save_to_company.setVisible(
            has_company and self._main_contact_id is None and main_has_identity
        )

        cr_email = self.txt_creator_email.text().strip()
        cr_has_identity = bool(self.txt_creator_name.text().strip() or cr_email)
        self.btn_creator_copy_email.setVisible(bool(cr_email))
        self.btn_creator_m365.setVisible(bool(cr_email))
        self.btn_creator_save_to_company.setVisible(
            has_company and self._creator_contact_id is None and cr_has_identity
        )

    def _show_contact_feedback(self, message: str, *, color: str = "#6ee7b7") -> None:
        self.lbl_contact_action_feedback.setStyleSheet(
            f"font-size: 8pt; color: {color}; border: none;"
        )
        self.lbl_contact_action_feedback.setText(message)
        self.lbl_contact_action_feedback.setVisible(bool(message))

    def _copy_email_to_clipboard(self, email: str) -> None:
        clean = (email or "").strip()
        if not clean:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(clean)
        self._show_contact_feedback(f"✓ Copied {clean}")

    def _send_email_to_m365(self, email: str) -> None:
        clean = (email or "").strip()
        if not clean:
            return
        cid = self._resolve_selected_company_id() or ""
        if self._on_send_to_m365 is not None:
            self._on_send_to_m365(cid, clean)
            self._show_contact_feedback(f"⚡ Sent {clean} to M365 target")
        else:
            self._show_contact_feedback("M365 handoff is unavailable here.", color="#fde68a")

    def _save_one_off_to_company(self, which: str) -> Optional[CompanyContact]:
        comp = self._resolve_selected_company()
        if (
            comp is None
            or self.company_service is None
            or not hasattr(self.company_service, "save_company_contact")
        ):
            return None
        cid = str(comp["company_id"])
        if which == "main":
            name = self.txt_main_name.text().strip()
            email = self.txt_main_email.text().strip()
            phone = self.txt_main_phone.text().strip()
        else:
            name = self.txt_creator_name.text().strip()
            email = self.txt_creator_email.text().strip()
            phone = self.txt_creator_phone.text().strip()

        dlg = CompanyContactDialog(
            cid,
            parent=self,
            initial_name=name,
            initial_email=email,
            initial_phone=phone,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        saved = self.company_service.save_company_contact(dlg.get_contact())
        if which == "main":
            self._main_contact_id = saved.id
            self._syncing_contacts_ui = True
            self.txt_main_name.setText(saved.full_name)
            self.txt_main_email.setText(saved.email)
            self.txt_main_phone.setText(saved.phone)
            self._syncing_contacts_ui = False
        else:
            self._creator_contact_id = saved.id
            self._syncing_contacts_ui = True
            self.txt_creator_name.setText(saved.full_name)
            self.txt_creator_email.setText(saved.email)
            self.txt_creator_phone.setText(saved.phone)
            self._syncing_contacts_ui = False
        self._refresh_company_contacts_ui()
        self._update_preview_label_only()
        self._show_contact_feedback(f"✓ Saved '{saved.full_name or saved.email}' to {comp['display_name']}")
        return saved

    def _on_manage_company_contacts_clicked(self) -> None:
        cid = self._resolve_selected_company_id()
        if not cid:
            return
        if self._on_manage_company_contacts is not None:
            self.reject()
            self._on_manage_company_contacts(cid)

    def _current_has_vip_requester(self) -> bool:
        if not hasattr(self, "txt_main_name"):
            return False
        vips = tuple(c for c in self._company_contacts if c.is_vip)
        main_ref = TicketContactRef(
            contact_id=self._main_contact_id,
            full_name=self.txt_main_name.text().strip(),
            email=self.txt_main_email.text().strip(),
            phone=self.txt_main_phone.text().strip(),
            is_vip=(
                self._main_contact_id in self._company_contacts_by_id
                and self._company_contacts_by_id[self._main_contact_id].is_vip
            ),
        )
        same = self.chk_creator_same_as_main.isChecked()
        creator_ref = main_ref if same else TicketContactRef(
            contact_id=self._creator_contact_id,
            full_name=self.txt_creator_name.text().strip(),
            email=self.txt_creator_email.text().strip(),
            phone=self.txt_creator_phone.text().strip(),
            is_vip=(
                self._creator_contact_id in self._company_contacts_by_id
                and self._company_contacts_by_id[self._creator_contact_id].is_vip
            ),
        )
        bundle = TicketContactsBundle(
            main_contact=main_ref if not main_ref.is_empty else None,
            ticket_creator=creator_ref if not creator_ref.is_empty else None,
            creator_same_as_main=same,
            vip_contacts=vips,
        )
        return bundle.has_vip_requester

    def _update_preview_label_only(self) -> None:
        ticket = self.txt_ticket.text().strip() or "Untitled"
        client = self._normalized_client_value()
        title = self.txt_title.text().strip()
        secondary = client or title or "Scratchpad"
        vip_tag = " ⭐ VIP" if self._current_has_vip_requester() else ""
        self.lbl_preview.setText(f"Tab Preview:  #{ticket}{vip_tag} — {secondary}")

    def _on_client_activated(self, index: int) -> None:
        if index == 0:
            self.cmb_client.setEditText("")
        self._refresh_company_contacts_ui()
        self._update_preview()

    def _on_client_text_changed(self, _text: str) -> None:
        self._refresh_company_contacts_ui()
        self._update_preview()

    def _on_quick_add_company(self) -> None:
        if self.company_service is None:
            return
        initial = self._normalized_client_value()
        dlg = QuickAddCompanyDialog(self.company_service, initial_name=initial, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_company is not None:
            new_name = dlg.created_company["display_name"]
            new_id = str(dlg.created_company.get("company_id") or "")
            self._reload_companies(selected_name=new_name, selected_company_id=new_id)
            self._refresh_company_contacts_ui()
            self._update_preview()
            self.company_list_changed.emit()

    def _normalized_client_value(self) -> str:
        raw = self.cmb_client.currentText().strip()
        if raw == _NONE_OPTION_LABEL:
            return ""
        return raw

    def _set_selected_tab_color(self, hex_color: str) -> None:
        self._selected_tab_color = (hex_color or "").strip()
        self._update_preview()

    def _on_pick_custom_tab_color(self) -> None:
        init_col = QColor(self._selected_tab_color) if self._selected_tab_color else QColor("#38bdf8")
        chosen = pick_cyber_color(init_col, self, "Select Custom Tab Color")
        if chosen.isValid():
            self._selected_tab_color = chosen.name()
            if self.swatch_group.checkedButton() is not None:
                self.swatch_group.setExclusive(False)
                self.swatch_group.checkedButton().setChecked(False)
                self.swatch_group.setExclusive(True)
            self._update_preview()

    def _update_preview(self) -> None:
        self._update_preview_label_only()
        self._update_company_link_status()
        swatch_hex = self._selected_tab_color or "#38bdf8"
        self.color_preview_box.setStyleSheet(
            f"QLabel {{ background-color: {swatch_hex}; border-radius: 5px; }}"
        )
        for sw in self.color_swatch_buttons:
            ov = getattr(sw, "_cyber_shiny_frame", None)
            if ov is not None:
                ov.overlay.update()

    def _on_suggest_tags_clicked(self) -> None:
        suggestions = _build_combined_suggestions(
            title=self.txt_title.text().strip(),
            body_text=self._note_text,
            conn=None,
            loaded_tax=self._loaded_taxonomy,
            max_per_axis=2,
        )
        self.pill_selector.set_auto_suggestions(suggestions, clear_existing=False, max_per_axis=1)

    def _on_guideit_clicked(self) -> tuple[bool, str]:
        dom_id, search_q = resolve_guideit_launch_hint(
            self.pill_selector.selected_domain_slugs(),
            self.pill_selector.selected_platform_slugs(),
            fallback_query=self.txt_title.text().strip(),
        )
        if self._on_open_in_guideit is not None:
            ok, msg = self._on_open_in_guideit(dom_id, search_q)
        elif self._guideit_bridge_service is not None:
            ok, msg = self._guideit_bridge_service.open_in_guideit(
                domain_id=dom_id,
                search_query=search_q,
            )
        else:
            ok, msg = (
                False,
                "GuideIT Master is not configured yet. Set the executable path in Preferences → GuideIT Master Bridge.",
            )
        self.lbl_guideit_feedback.setText(msg)
        self.lbl_guideit_feedback.setStyleSheet(
            "color: #6ee7b7; font-size: 10.5px;" if ok else "color: #fde68a; font-size: 10.5px;"
        )
        self.lbl_guideit_feedback.setVisible(bool(msg))
        return ok, msg

    def selected_tag_ids(self) -> list[str]:
        return self.tag_picker.selected_tag_ids()

    def selected_slugs(self) -> list[str]:
        return self.tag_picker.selected_tag_ids()

    def selected_assignments(self) -> list[dict[str, object]]:
        # Saving in Edit Ticket Metadata confirms all checked tags as technician-selected ('manual')
        return [
            {
                "slug": slug,
                "source": "manual",
                "confidence": 1.0,
            }
            for slug in self.tag_picker.selected_tag_ids()
        ]

    def extra_selector_nodes(self) -> list[dict[str, object]]:
        return list(self._extra_selector_nodes)

    def get_contacts_data(self) -> dict[str, Any]:
        """Returns edited per-ticket Main Contact & Ticket Creator payloads."""
        same = bool(self.chk_creator_same_as_main.isChecked()) if hasattr(self, "chk_creator_same_as_main") else True
        return {
            "main_contact_id": self._main_contact_id,
            "main_contact_name": self.txt_main_name.text().strip() if hasattr(self, "txt_main_name") else "",
            "main_contact_email": self.txt_main_email.text().strip().lower() if hasattr(self, "txt_main_email") else "",
            "main_contact_phone": self.txt_main_phone.text().strip() if hasattr(self, "txt_main_phone") else "",
            "creator_same_as_main": same,
            "creator_contact_id": None if same else self._creator_contact_id,
            "creator_contact_name": "" if same else (self.txt_creator_name.text().strip() if hasattr(self, "txt_creator_name") else ""),
            "creator_contact_email": "" if same else (self.txt_creator_email.text().strip().lower() if hasattr(self, "txt_creator_email") else ""),
            "creator_contact_phone": "" if same else (self.txt_creator_phone.text().strip() if hasattr(self, "txt_creator_phone") else ""),
        }

    def get_data(self) -> dict:
        """Returns the edited ticket details including canonical linked company_id."""
        matched = self._resolve_selected_company()
        client_name = (
            str(matched["display_name"])
            if matched is not None
            else self._normalized_client_value()
        )
        company_id = str(matched["company_id"]) if matched is not None else None
        return {
            "ticket_number": self.txt_ticket.text().strip(),
            "client_name": client_name,
            "company_id": company_id,
            "title": self.txt_title.text().strip(),
        }
