"""Modal dialogs for editing ticket metadata and quick-adding MSP companies."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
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
    QToolButton,
    QVBoxLayout,
    QWidget,
)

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

_NONE_OPTION_LABEL = "— None —"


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
    ):
        super().__init__(parent)
        self.setWindowTitle("✏️ Edit Ticket Metadata")
        self.setMinimumWidth(510)
        self.setModal(True)

        self._ticket_number = ticket_number
        self._client_name = client_name
        self._initial_company_id: Optional[str] = (company_id or "").strip() or None
        self._title = title
        self._selected_tab_color: str = (tab_color or "").strip()
        self.company_service = company_service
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
        layout.setSpacing(14)
        layout.setContentsMargins(18, 18, 18, 18)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        hdr = QLabel("✏️ Edit Ticket Metadata", self)
        hdr.setObjectName("HeaderTitle")
        hdr.setStyleSheet("font-size: 12pt; font-weight: 800; color: #67e8f9;")
        hdr_row.addWidget(hdr, 1)

        self.btn_suggest_metadata = QPushButton("🏷️ Suggest from Note", self)
        self.btn_suggest_metadata.setObjectName("btnSuggestMetadata")
        self.btn_suggest_metadata.setToolTip(
            "Analyze note text via local Ollama to suggest Company, Subject, and Triage Pill"
        )
        self.btn_suggest_metadata.setEnabled(bool(self._note_text.strip()))
        self.btn_suggest_metadata.clicked.connect(self._on_suggest_from_note_clicked)
        hdr_row.addWidget(self.btn_suggest_metadata)
        layout.addLayout(hdr_row)

        # Form fields
        form = QFormLayout()
        form.setSpacing(10)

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
        self.cmb_client.setMinimumWidth(260)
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
        form.addRow("Subject / Summary:", self.txt_title)

        # Shiny animated multicolor Tab Color swatch boxes + custom color picker
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(5)
        self.swatch_group = QButtonGroup(self)
        self.swatch_group.setExclusive(True)
        for hex_col in TAB_COLOR_PALETTE:
            sw = QToolButton(self)
            sw.setFixedSize(21, 21)
            sw.setCheckable(True)
            sw.setProperty("cyberColorBox", True)
            sw.setToolTip(f"Tab Color {hex_col}")
            sw.setStyleSheet(
                f"QToolButton {{ background-color: {hex_col}; border-radius: 6px; border: 1px solid rgba(255,255,255,0.35); }}"
            )
            if self._selected_tab_color and self._selected_tab_color.lower() == hex_col.lower():
                sw.setChecked(True)
            sw.clicked.connect(lambda _checked=False, c=hex_col: self._set_selected_tab_color(c))
            self.swatch_group.addButton(sw)
            self.color_swatch_buttons.append(sw)
            swatch_row.addWidget(sw)

        self.btn_custom_tab_color = QToolButton(self)
        self.btn_custom_tab_color.setText("🎨")
        self.btn_custom_tab_color.setFixedSize(26, 23)
        self.btn_custom_tab_color.setToolTip("Pick Custom Tab Color")
        self.btn_custom_tab_color.clicked.connect(self._on_pick_custom_tab_color)
        swatch_row.addWidget(self.btn_custom_tab_color)
        swatch_row.addStretch(1)
        form.addRow("Tab Color:", swatch_row)

        layout.addLayout(form)

        # Live tab title & color box preview card
        self.preview_card = QFrame(self)
        self.preview_card.setObjectName("ticketPreviewCard")
        self.preview_card.setStyleSheet(
            "QFrame#ticketPreviewCard { background: rgba(11, 16, 38, 0.78); border-radius: 8px; }"
        )
        preview_row = QHBoxLayout(self.preview_card)
        preview_row.setContentsMargins(10, 7, 10, 7)
        preview_row.setSpacing(8)

        self.color_preview_box = QLabel(self.preview_card)
        self.color_preview_box.setFixedSize(20, 20)
        self.color_preview_box.setProperty("cyberColorBox", True)
        preview_row.addWidget(self.color_preview_box)

        self.lbl_preview = QLabel(self.preview_card)
        self.lbl_preview.setStyleSheet("color: #9cdcfe; font-weight: 600; padding: 2px;")
        preview_row.addWidget(self.lbl_preview, 1)
        layout.addWidget(self.preview_card)

        # Collapsible non-destructive AI Suggestion Strip (hidden until Suggest from Note completes)
        self.suggestion_strip = QFrame(self)
        self.suggestion_strip.setObjectName("ticketSuggestionStrip")
        self.suggestion_strip.setStyleSheet(
            "QFrame#ticketSuggestionStrip { background: rgba(15, 23, 42, 0.88); "
            "border: 1px solid rgba(56, 189, 248, 0.45); border-radius: 8px; }"
        )
        self.suggestion_strip.setVisible(False)
        strip_layout = QVBoxLayout(self.suggestion_strip)
        strip_layout.setContentsMargins(10, 8, 10, 8)
        strip_layout.setSpacing(6)

        self.lbl_suggestion_summary = QLabel("", self.suggestion_strip)
        self.lbl_suggestion_summary.setWordWrap(True)
        self.lbl_suggestion_summary.setStyleSheet("color: #e2e8f0; font-size: 9.5pt;")
        strip_layout.addWidget(self.lbl_suggestion_summary)

        strip_actions = QHBoxLayout()
        strip_actions.setSpacing(8)
        self.btn_apply_suggestion = QPushButton("Apply Suggestion", self.suggestion_strip)
        self.btn_apply_suggestion.setObjectName("btnApplyMetadataSuggestion")
        self.btn_apply_suggestion.clicked.connect(self._on_apply_suggestion_clicked)
        strip_actions.addWidget(self.btn_apply_suggestion)

        self.chk_insert_triage_pill = QCheckBox("", self.suggestion_strip)
        self.chk_insert_triage_pill.setObjectName("chkInsertTriagePill")
        self.chk_insert_triage_pill.setChecked(False)
        self.chk_insert_triage_pill.setVisible(False)
        strip_actions.addWidget(self.chk_insert_triage_pill, 1)
        strip_actions.addStretch()
        strip_layout.addLayout(strip_actions)
        layout.addWidget(self.suggestion_strip)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Details")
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
        self.btn_suggest_metadata.setText("🏷️ Suggest from Note")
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
        self.btn_suggest_metadata.setText("🏷️ Suggest from Note")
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

    def _on_client_activated(self, index: int) -> None:
        if index == 0:
            self.cmb_client.setEditText("")
        self._update_preview()

    def _on_client_text_changed(self, _text: str) -> None:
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
        ticket = self.txt_ticket.text().strip() or "Untitled"
        client = self._normalized_client_value()
        title = self.txt_title.text().strip()

        secondary = client or title or "Scratchpad"
        self.lbl_preview.setText(f"Tab Preview:  #{ticket} — {secondary}")
        self._update_company_link_status()
        swatch_hex = self._selected_tab_color or "#38bdf8"
        self.color_preview_box.setStyleSheet(
            f"QLabel {{ background-color: {swatch_hex}; border-radius: 5px; }}"
        )
        for sw in self.color_swatch_buttons:
            ov = getattr(sw, "_cyber_shiny_frame", None)
            if ov is not None:
                ov.overlay.update()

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
