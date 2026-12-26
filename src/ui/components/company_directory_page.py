"""Full-page 4-tab Cyber Neon MSP Company Directory workspace view."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.config import DEFAULT_EXPORT_DIR
from src.core.company_csv_importer import export_companies_to_csv
from src.core.contacts_model import (
    ALL_CONTACT_ROLES,
    ROLE_DISPLAY_LABELS,
    CompanyContact,
    format_non_empty_contact_fields,
    group_company_contacts_by_role,
)
from src.ui.components.active_ticket_sidebar import ActiveTicketSidebar
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.flow_layout import FlowLayout
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import IridescentGlassMenu
from src.ui.components.neon_scrollbar import install_neon_scrollbars
from src.ui.components.panel_transition import PanelWidthTransition
from src.ui.dialogs.company_contact_dialog import (
    CompanyContactDialog,
    build_role_pill_stylesheet,
)
from src.ui.dialogs.company_csv_import_dialog import CompanyCsvImportDialog


class CompanyDirectoryPage(QWidget):
    """Master-detail Company Directory workspace page styled in Cyber Neon Aurora Dark."""

    back_requested = Signal()
    assign_active_ticket_requested = Signal(str)
    open_m365_company_requested = Signal(str)
    focus_active_ticket_requested = Signal(int)
    restore_ticket_requested = Signal(int)
    split_restore_ticket_requested = Signal(int)
    status_message_requested = Signal(str, int)
    note_modified = Signal(int)
    save_requested = Signal(int)
    send_default_email_requested = Signal()
    edit_template_requested = Signal(object)
    send_contact_to_m365_requested = Signal(str, str)  # (company_id, email)

    def __init__(
        self,
        company_service: Optional[Any] = None,
        scratchpad_service: Optional[Any] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.company_service = company_service
        self.scratchpad_service = scratchpad_service
        self.image_service = None
        self._selected_company_id: Optional[str] = None
        self._creating_new: bool = False
        self._internal_mutating: bool = False
        self._active_ticket_client: str = ""
        self._filter_mode: str = "all"
        self._compact_mode: bool = False
        self._visible_companies: list[dict[str, Any]] = []
        self._current_contacts: list[CompanyContact] = []
        self._contact_cards: list[QFrame] = []

        self.setObjectName("companyDirectoryPage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self.apply_theme(get_global_visual_effects_config().theme_mode)

        self._setup_ui()
        self._bind_service_listener()
        self.refresh_list()
        self._apply_responsive_layout(self.width())

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles CompanyDirectoryPage and its ActiveTicketSidebar for 'dark' or 'light'."""
        from src.core.theme_tokens import get_theme_tokens
        from src.ui.styles.theme_qss import build_company_directory_stylesheet

        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        t = get_theme_tokens(mode)
        self.setStyleSheet(build_company_directory_stylesheet(mode))
        if hasattr(self, "lbl_count"):
            self.lbl_count.setStyleSheet(f"color: {t.text_secondary}; font-weight: 600;")
        if hasattr(self, "lbl_error"):
            self.lbl_error.setStyleSheet(f"color: {t.error_text}; font-weight: 600;")
        if hasattr(self, "lbl_tickets_header"):
            self.lbl_tickets_header.setStyleSheet(f"color: {t.text_heading}; font-weight: 700;")
        if hasattr(self, "ticket_sidebar") and self.ticket_sidebar is not None and hasattr(self.ticket_sidebar, "apply_theme"):
            self.ticket_sidebar.apply_theme(mode)

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top Bar (search, filter chips, portrait directory toggle, + New Company)
        header_card = QFrame(self)
        header_card.setObjectName("companyDirHeader")
        header_vbox = QVBoxLayout(header_card)
        header_vbox.setContentsMargins(10, 8, 10, 8)
        header_vbox.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self.btn_back = QPushButton("← Back to Notes", header_card)
        self.btn_back.setObjectName("btnBackToNotes")
        self.btn_back.setToolTip("Return to Notes workspace (Esc)")
        self.btn_back.clicked.connect(self.back_requested.emit)
        header_row.addWidget(self.btn_back)

        self.btn_toggle_directory = QPushButton("☰ Companies", header_card)
        self.btn_toggle_directory.setObjectName("btnToggleCompanyList")
        self.btn_toggle_directory.setCheckable(True)
        self.btn_toggle_directory.setToolTip("Show or hide company list")
        self.btn_toggle_directory.clicked.connect(self._on_toggle_directory_clicked)
        header_row.addWidget(self.btn_toggle_directory)

        self.lbl_title = QLabel("🏢 Company Directory", header_card)
        self.lbl_title.setObjectName("lblCompanyDirTitle")
        header_row.addWidget(self.lbl_title)

        self.txt_search = QLineEdit(header_card)
        self.txt_search.setPlaceholderText("Filter by name, shortcode, domain, tenant ID, or notes...")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(lambda _t: self.refresh_list())
        header_row.addWidget(self.txt_search, 1)

        self.btn_import_csv = QPushButton("📥 Import CSV", header_card)
        self.btn_import_csv.setObjectName("btnImportCompaniesCsv")
        self.btn_import_csv.setToolTip("Bulk import MSP companies from CSV with dry-run preview")
        self.btn_import_csv.clicked.connect(self.open_csv_import_dialog)
        header_row.addWidget(self.btn_import_csv)

        self.btn_export_csv = QPushButton("📤 Export CSV", header_card)
        self.btn_export_csv.setObjectName("btnExportCompaniesCsv")
        self.btn_export_csv.setToolTip("Export all or currently filtered companies to Excel-safe CSV")
        self.export_csv_menu = IridescentGlassMenu(parent=self)
        self.act_export_all = self.export_csv_menu.addAction("Export All Companies (0)")
        self.act_export_all.triggered.connect(lambda: self.export_all_companies_csv())
        self.act_export_filtered = self.export_csv_menu.addAction("Export Current Filtered View (0)")
        self.act_export_filtered.triggered.connect(lambda: self.export_filtered_companies_csv())
        self.export_csv_menu.aboutToShow.connect(self._update_export_menu_actions)
        self.btn_export_csv.setMenu(self.export_csv_menu)
        header_row.addWidget(self.btn_export_csv)

        self.btn_new_company = QPushButton("+ New Company", header_card)
        self.btn_new_company.setObjectName("btnNewCompany")
        self.btn_new_company.clicked.connect(self.start_new_company)
        header_row.addWidget(self.btn_new_company)
        header_vbox.addLayout(header_row)

        chip_row = QHBoxLayout()
        chip_row.setSpacing(6)
        lbl_filter = QLabel("Filter:", header_card)
        lbl_filter.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-weight: 600;")
        chip_row.addWidget(lbl_filter)

        self.btn_filter_all = QPushButton("All", header_card)
        self.btn_filter_vip = QPushButton("⭐ VIP", header_card)
        self.btn_filter_m365 = QPushButton("☁️ M365 Linked", header_card)
        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for btn, mode in (
            (self.btn_filter_all, "all"),
            (self.btn_filter_vip, "vip"),
            (self.btn_filter_m365, "m365"),
        ):
            btn.setObjectName("btnFilterChip")
            btn.setCheckable(True)
            self._filter_group.addButton(btn)
            btn.clicked.connect(lambda _checked, m=mode: self._set_filter_mode(m))
            chip_row.addWidget(btn)
        self.btn_filter_all.setChecked(True)
        chip_row.addStretch()
        header_vbox.addLayout(chip_row)
        root.addWidget(header_card)

        # Master-Detail Splitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)

        # Left Directory Pane (~270 px)
        self.left_pane = QFrame(self.splitter)
        self.left_pane.setObjectName("companyDirPane")
        self.left_pane.setMinimumWidth(240)
        left_layout = QVBoxLayout(self.left_pane)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(6)

        self.lbl_count = QLabel("Companies (0)", self.left_pane)
        self.lbl_count.setStyleSheet("color: #94a3b8; font-weight: 600;")
        left_layout.addWidget(self.lbl_count)

        self.list_companies = QListWidget(self.left_pane)
        self.list_companies.setObjectName("lstCompanies")
        self.list_companies.setWordWrap(False)
        self.list_companies.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list_companies.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_companies.customContextMenuRequested.connect(self._show_company_context_menu)
        install_neon_scrollbars(
            self.list_companies,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.list_companies.currentItemChanged.connect(self._on_selection_changed)
        left_layout.addWidget(self.list_companies, 1)
        self.splitter.addWidget(self.left_pane)

        # Right Company Workspace
        self.right_pane = QFrame(self.splitter)
        self.right_pane.setObjectName("companyDirPane")
        right_layout = QVBoxLayout(self.right_pane)
        right_layout.setContentsMargins(10, 10, 10, 10)
        right_layout.setSpacing(8)

        # Pinned Identity Header Strip
        id_header = QFrame(self.right_pane)
        id_header.setObjectName("companyIdentityHeader")
        id_vbox = QVBoxLayout(id_header)
        id_vbox.setContentsMargins(10, 8, 10, 8)
        id_vbox.setSpacing(6)

        id_top = QHBoxLayout()
        id_top.setSpacing(6)
        self.lbl_detail_heading = QLabel("Company Details", id_header)
        self.lbl_detail_heading.setObjectName("lblCompanyDetailsTitle")
        id_top.addWidget(self.lbl_detail_heading, 1)

        self.lbl_lang_badge = QLabel("FR-CA", id_header)
        self.lbl_lang_badge.setStyleSheet(
            "color: #c4b5fd; background: rgba(139,92,246,0.16); "
            "border: 1px solid rgba(167,139,250,0.40); border-radius: 8px; "
            "padding: 2px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        id_top.addWidget(self.lbl_lang_badge)

        self.lbl_m365_badge = QLabel("", id_header)
        self.lbl_m365_badge.setStyleSheet("font-size: 8.5pt; font-weight: 600; padding: 2px 8px; border-radius: 8px;")
        id_top.addWidget(self.lbl_m365_badge)

        self.chk_vip = QCheckBox("⭐ VIP", id_header)
        id_top.addWidget(self.chk_vip)
        id_vbox.addLayout(id_top)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.btn_assign_active = QPushButton("Assign to Active Ticket", id_header)
        self.btn_assign_active.clicked.connect(self._on_assign_active_clicked)
        btn_row.addWidget(self.btn_assign_active)

        self.btn_open_m365 = QPushButton("Open M365 ⚡", id_header)
        self.btn_open_m365.clicked.connect(self._on_open_m365_clicked)
        btn_row.addWidget(self.btn_open_m365)

        self.btn_save = QPushButton("Save", id_header)
        self.btn_save.setToolTip("Save changes (Ctrl+S)")
        self.btn_save.clicked.connect(self.save_current_company)
        btn_row.addWidget(self.btn_save)

        btn_row.addStretch()

        self.btn_delete = QPushButton("Delete", id_header)
        self.btn_delete.setObjectName("btnDanger")
        self.btn_delete.clicked.connect(self.delete_current_company)
        btn_row.addWidget(self.btn_delete)
        id_vbox.addLayout(btn_row)
        right_layout.addWidget(id_header)

        self.lbl_error = QLabel("", self.right_pane)
        self.lbl_error.setStyleSheet("color: #fca5a5; font-weight: 600;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        right_layout.addWidget(self.lbl_error)

        # 4-Tab QTabWidget
        self.detail_tabs = QTabWidget(self.right_pane)
        self.detail_tabs.setObjectName("companyDetailTabs")
        self._build_overview_tab()
        self._build_environment_tab()
        self._build_notes_tab()
        self._build_tickets_tab()
        right_layout.addWidget(self.detail_tabs, 1)

        self.splitter.addWidget(self.right_pane)

        # Hidden toggle button synchronized with top-bar 🗒️ Active Ticket toggle
        self.ticket_panel_toggle = QPushButton("Active Ticket", self)
        self.ticket_panel_toggle.setObjectName("btnSecondary")
        self.ticket_panel_toggle.setToolTip("Show or hide the Active Ticket right pane")
        self.ticket_panel_toggle.setAccessibleName("Toggle active ticket panel in Company Directory")
        self.ticket_panel_toggle.setFocusPolicy(Qt.StrongFocus)
        self.ticket_panel_toggle.setCheckable(True)
        self.ticket_panel_toggle.setChecked(False)
        self.ticket_panel_toggle.setVisible(False)
        self.ticket_panel_toggle.toggled.connect(self._on_ticket_panel_toggled)

        # Far-Right Pane: Shared Active Ticket Sidebar
        self.ticket_sidebar = ActiveTicketSidebar(
            parent=self.splitter,
            image_service=self.image_service,
            scratchpad_service=self.scratchpad_service,
            min_width=240,
            show_close_button=True,
            lazy_editor=True,
            header_card_style="""
                QWidget#ticketHeaderCard {
                    background-color: rgba(18, 27, 46, 0.68);
                    border: 1px solid rgba(56, 189, 248, 0.28);
                    border-radius: 4px;
                }
            """,
        )
        self.ticket_sidebar.close_requested.connect(lambda: self.ticket_panel_toggle.setChecked(False))
        self.ticket_sidebar.note_modified.connect(self.note_modified.emit)
        self.ticket_sidebar.save_requested.connect(self.save_requested.emit)
        self.ticket_sidebar.status_message_requested.connect(self.status_message_requested.emit)
        self.ticket_sidebar.send_default_email_requested.connect(self.send_default_email_requested.emit)
        self.ticket_sidebar.edit_template_requested.connect(self.edit_template_requested.emit)
        self._ticket_transition = PanelWidthTransition(self.ticket_sidebar, default_width=300)
        self.ticket_sidebar.hide()

        self.splitter.addWidget(self.ticket_sidebar)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([270, 680, 300])
        root.addWidget(self.splitter, 1)

        self._sc_save = QShortcut(QKeySequence("Ctrl+S"), self, self.save_current_company)
        self._sc_save.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._sc_esc = QShortcut(QKeySequence("Escape"), self, self.back_requested.emit)
        self._sc_esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

    def _wrap_scroll_tab(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea(self.detail_tabs)
        scroll.setObjectName("companyTabScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        install_neon_scrollbars(
            scroll,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        return scroll

    def _build_overview_tab(self) -> None:
        container = QWidget()
        container.setObjectName("companyTabScrollContent")
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(12, 10, 12, 12)
        vbox.setSpacing(8)

        lbl_core = QLabel("Core Identity & M365 Tenant", container)
        lbl_core.setObjectName("lblSectionHeading")
        vbox.addWidget(lbl_core)

        form = QFormLayout()
        form.setSpacing(7)

        self.txt_name = QLineEdit(container)
        self.txt_name.setPlaceholderText("Required company display name")

        self.txt_shortcode = QLineEdit(container)
        self.txt_shortcode.setPlaceholderText("e.g. CONTOSO / ASH")

        self.cmb_language = QComboBox(container)
        self.cmb_language.addItems(["FR-CA", "EN-CA", "Bilingual"])

        self.txt_primary_domain = QLineEdit(container)
        self.txt_primary_domain.setPlaceholderText("e.g. contoso.com (optional for ticket-only clients)")

        self.txt_onmicrosoft_domain = QLineEdit(container)
        self.txt_onmicrosoft_domain.setPlaceholderText("e.g. contoso.onmicrosoft.com")

        tenant_row = QHBoxLayout()
        tenant_row.setSpacing(6)
        self.txt_tenant_id = QLineEdit(container)
        self.txt_tenant_id.setPlaceholderText("Optional Microsoft Entra Tenant UUID")
        self.btn_copy_tenant = QPushButton("📋 Copy", container)
        self.btn_copy_tenant.setToolTip("Copy Tenant ID to clipboard")
        self.btn_copy_tenant.clicked.connect(self._copy_current_tenant_id)
        tenant_row.addWidget(self.txt_tenant_id, 1)
        tenant_row.addWidget(self.btn_copy_tenant)

        self.cmb_identity_mode = QComboBox(container)
        self.cmb_identity_mode.addItems(["", "Cloud-Only", "Hybrid AD Sync"])

        self.txt_licensing_summary = QLineEdit(container)
        self.txt_licensing_summary.setPlaceholderText("e.g. M365 Business Premium (42), E3 (5)")

        self.txt_defender_ca_notes = QPlainTextEdit(container)
        self.txt_defender_ca_notes.setPlaceholderText("Conditional Access policies, MFA exclusions, Defender posture...")
        self.txt_defender_ca_notes.setMinimumHeight(56)
        self.txt_defender_ca_notes.setMaximumHeight(82)
        install_neon_scrollbars(
            self.txt_defender_ca_notes,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )

        form.addRow("Company Name *:", self.txt_name)
        form.addRow("Shortcode:", self.txt_shortcode)
        form.addRow("Language:", self.cmb_language)
        form.addRow("Primary Domain:", self.txt_primary_domain)
        form.addRow(".onmicrosoft.com:", self.txt_onmicrosoft_domain)
        form.addRow("Tenant ID (M365):", tenant_row)
        form.addRow("Identity Model:", self.cmb_identity_mode)
        form.addRow("Licensing Summary:", self.txt_licensing_summary)
        form.addRow("Defender / CA Notes:", self.txt_defender_ca_notes)
        vbox.addLayout(form)

        # Normalized Multi-Role Key Contacts Section
        contacts_hdr_row = QHBoxLayout()
        contacts_hdr_row.setSpacing(8)
        lbl_key_contacts = QLabel("👥 Key Contacts", container)
        lbl_key_contacts.setObjectName("lblSectionHeading")
        contacts_hdr_row.addWidget(lbl_key_contacts, 1)

        self.btn_add_contact = QPushButton("+ Add Contact", container)
        self.btn_add_contact.setObjectName("btnAddCompanyContact")
        self.btn_add_contact.setToolTip("Add a multi-role contact to this company")
        self.btn_add_contact.setEnabled(False)
        self.btn_add_contact.clicked.connect(self.add_company_contact_dialog)
        contacts_hdr_row.addWidget(self.btn_add_contact)
        vbox.addLayout(contacts_hdr_row)

        self.contacts_role_summary_widget = QWidget(container)
        self.contacts_role_summary_layout = FlowLayout(
            self.contacts_role_summary_widget, margin=0, h_spacing=6, v_spacing=4
        )
        self.contacts_role_summary_widget.setVisible(False)
        vbox.addWidget(self.contacts_role_summary_widget)

        self.contacts_cards_container = QWidget(container)
        self.contacts_cards_container.setObjectName("companyContactsCardsContainer")
        self.contacts_cards_layout = QVBoxLayout(self.contacts_cards_container)
        self.contacts_cards_layout.setContentsMargins(0, 0, 0, 0)
        self.contacts_cards_layout.setSpacing(6)
        vbox.addWidget(self.contacts_cards_container)

        lbl_contacts = QLabel("Legacy Contact Fields & Escalation Rules", container)
        lbl_contacts.setObjectName("lblSectionHeading")
        vbox.addWidget(lbl_contacts)

        cform = QFormLayout()
        cform.setSpacing(7)

        self.txt_contact_name = QLineEdit(container)
        self.txt_contact_name.setPlaceholderText("Primary technical / escalation contact")

        self.txt_contact_email = QLineEdit(container)
        self.txt_contact_email.setPlaceholderText("contact@company.com")

        self.txt_contact_phone = QLineEdit(container)
        self.txt_contact_phone.setPlaceholderText("+1 (555) 010-9900")

        self.txt_authorized_approvers = QLineEdit(container)
        self.txt_authorized_approvers.setPlaceholderText("Names/emails authorized for purchases or access changes")

        self.txt_vip_users = QLineEdit(container)
        self.txt_vip_users.setPlaceholderText("C-suite or priority end-users")

        self.txt_escalation_rules = QPlainTextEdit(container)
        self.txt_escalation_rules.setPlaceholderText("After-hours SLA, preferred callback order, P1 escalation...")
        self.txt_escalation_rules.setMinimumHeight(54)
        self.txt_escalation_rules.setMaximumHeight(78)
        install_neon_scrollbars(
            self.txt_escalation_rules,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )

        cform.addRow("Primary Contact:", self.txt_contact_name)
        cform.addRow("Contact Email:", self.txt_contact_email)
        cform.addRow("Phone:", self.txt_contact_phone)
        cform.addRow("Authorized Approvers:", self.txt_authorized_approvers)
        cform.addRow("VIP Users:", self.txt_vip_users)
        cform.addRow("Escalation Rules:", self.txt_escalation_rules)
        vbox.addLayout(cform)
        vbox.addStretch()

        self.detail_tabs.addTab(self._wrap_scroll_tab(container), "Overview")

    def _build_environment_tab(self) -> None:
        container = QWidget()
        container.setObjectName("companyTabScrollContent")
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(12, 10, 12, 12)
        vbox.setSpacing(8)

        lbl_tools = QLabel("MSP Tooling & Non-Secret References", container)
        lbl_tools.setObjectName("lblSectionHeading")
        vbox.addWidget(lbl_tools)

        form = QFormLayout()
        form.setSpacing(7)

        self.txt_ninja_org = QLineEdit(container)
        self.txt_ninja_org.setPlaceholderText("NinjaRMM Organization name / ID")

        self.txt_halopsa_id = QLineEdit(container)
        self.txt_halopsa_id.setPlaceholderText("HaloPSA Client ID / reference")

        self.txt_cipp_ref = QLineEdit(container)
        self.txt_cipp_ref.setPlaceholderText("CIPP tenant slug / label")

        self.txt_keeper_folder_ref = QLineEdit(container)
        self.txt_keeper_folder_ref.setPlaceholderText("Non-secret Keeper folder label only (never store passwords)")

        self.txt_vpn_info = QLineEdit(container)
        self.txt_vpn_info.setPlaceholderText("VPN client & gateway hostname (e.g. FortiClient / vpn.client.com)")

        self.txt_onprem_servers = QLineEdit(container)
        self.txt_onprem_servers.setPlaceholderText("DC01, FS01, RDS01...")

        self.txt_firewall_isp = QLineEdit(container)
        self.txt_firewall_isp.setPlaceholderText("FortiGate 60F • Bell Fibre / Videotron backup")

        self.txt_backup_platform = QLineEdit(container)
        self.txt_backup_platform.setPlaceholderText("Veeam / Datto / Cove M365 Backup")

        form.addRow("NinjaRMM Org:", self.txt_ninja_org)
        form.addRow("HaloPSA Client ID:", self.txt_halopsa_id)
        form.addRow("CIPP Reference:", self.txt_cipp_ref)
        form.addRow("Keeper Folder Ref:", self.txt_keeper_folder_ref)
        form.addRow("VPN Client & Gateway:", self.txt_vpn_info)
        form.addRow("On-Prem Servers:", self.txt_onprem_servers)
        form.addRow("Firewall / ISP:", self.txt_firewall_isp)
        form.addRow("Backup Platform:", self.txt_backup_platform)
        vbox.addLayout(form)
        vbox.addStretch()

        self.detail_tabs.addTab(self._wrap_scroll_tab(container), "Environment")

    def _build_notes_tab(self) -> None:
        notes_tab = QWidget()
        notes_tab.setObjectName("companyTabScrollContent")
        vbox = QVBoxLayout(notes_tab)
        vbox.setContentsMargins(12, 10, 12, 12)
        vbox.setSpacing(6)

        lbl = QLabel("Support Notes & Environment Gotchas (Ctrl+S to save)", notes_tab)
        lbl.setObjectName("lblSectionHeading")
        vbox.addWidget(lbl)

        self.txt_notes = QPlainTextEdit(notes_tab)
        self.txt_notes.setPlaceholderText(
            "Document client quirks, printer IPs, MFA bypass rules, legacy apps, or escalation nuances..."
        )
        install_neon_scrollbars(
            self.txt_notes,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        vbox.addWidget(self.txt_notes, 1)
        self.detail_tabs.addTab(notes_tab, "Notes")

    def _build_tickets_tab(self) -> None:
        tickets_tab = QWidget()
        tickets_tab.setObjectName("companyTabScrollContent")
        vbox = QVBoxLayout(tickets_tab)
        vbox.setContentsMargins(12, 10, 12, 12)
        vbox.setSpacing(6)

        self.lbl_tickets_header = QLabel("Tickets Referencing Company (0)", tickets_tab)
        self.lbl_tickets_header.setStyleSheet("color: #9cdcfe; font-weight: 700;")
        vbox.addWidget(self.lbl_tickets_header)

        self.lbl_active_tickets_header = QLabel("Active Tabs (0) — double-click to focus", tickets_tab)
        self.lbl_active_tickets_header.setObjectName("lblSectionHeading")
        vbox.addWidget(self.lbl_active_tickets_header)

        self.list_active_tickets = QListWidget(tickets_tab)
        self.list_active_tickets.setObjectName("lstCompanyActiveTickets")
        self.list_active_tickets.itemDoubleClicked.connect(self._on_active_ticket_double_clicked)
        install_neon_scrollbars(
            self.list_active_tickets,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        vbox.addWidget(self.list_active_tickets, 1)
        # Preserve backwards-compatible alias for existing callers/tests
        self.list_tickets = self.list_active_tickets

        self.lbl_archived_tickets_header = QLabel(
            "Archived History (0) — double-click to Restore or Open in Split View (◫)",
            tickets_tab,
        )
        self.lbl_archived_tickets_header.setObjectName("lblSectionHeading")
        vbox.addWidget(self.lbl_archived_tickets_header)

        self.list_archived_tickets = QListWidget(tickets_tab)
        self.list_archived_tickets.setObjectName("lstCompanyArchivedTickets")
        self.list_archived_tickets.itemDoubleClicked.connect(self._on_archived_ticket_double_clicked)
        self.list_archived_tickets.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_archived_tickets.customContextMenuRequested.connect(self._show_archived_ticket_context_menu)
        install_neon_scrollbars(
            self.list_archived_tickets,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        vbox.addWidget(self.list_archived_tickets, 1)

        self.detail_tabs.addTab(tickets_tab, "Tickets")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout(event.size().width())

    def _apply_responsive_layout(self, width: int) -> None:
        if width <= 0:
            return
        is_compact = width < 750
        self.btn_toggle_directory.setVisible(is_compact)
        self.lbl_title.setVisible(not is_compact)
        if is_compact and not self._compact_mode:
            self._compact_mode = True
            self.left_pane.setVisible(False)
            self.btn_toggle_directory.setChecked(False)
        elif not is_compact and self._compact_mode:
            self._compact_mode = False
            self.left_pane.setVisible(True)
            self.btn_toggle_directory.setChecked(True)
        elif not is_compact:
            self.left_pane.setVisible(True)

    def _on_toggle_directory_clicked(self) -> None:
        show_list = not self.left_pane.isVisible()
        self.left_pane.setVisible(show_list)
        self.btn_toggle_directory.setChecked(show_list)

    @property
    def ticket_editor(self):
        return self.ticket_sidebar.ticket_editor

    @property
    def _active_editor(self):
        return self.ticket_sidebar._active_editor

    def _ensure_sidebar_splitter_width(self) -> None:
        sizes = self.splitter.sizes()
        if len(sizes) != 3 or sizes[2] >= 240:
            return
        total = max(600, sum(sizes) or self.splitter.width() or self.width())
        side_w = min(300, max(240, total // 3))
        if self.left_pane.isHidden():
            self.splitter.setSizes([0, max(200, total - side_w), side_w])
        else:
            rem = max(200, total - side_w)
            left_w = max(240, min(270, int(rem * 0.30)))
            self.splitter.setSizes([left_w, max(200, rem - left_w), side_w])

    def _on_ticket_panel_toggled(self, visible: bool) -> None:
        """Slides the Active Ticket right pane open/closed."""
        if visible:
            self.ticket_sidebar.ensure_ticket_editor()
            self._ticket_transition.show_panel(
                target_width=300,
                on_finished=self._ensure_sidebar_splitter_width,
            )
            self._ensure_sidebar_splitter_width()
        else:
            self._ticket_transition.hide_panel()

    def set_active_ticket(
        self,
        editor,
        ticket_data: Optional[dict] = None,
        scratchpad_service=None,
        image_service=None,
        stopwatch=None,
    ) -> None:
        """Binds the active ticket's content and stopwatch into the right sidebar."""
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        if image_service is not None:
            self.image_service = image_service
        self.ticket_sidebar.bind_ticket(
            editor=editor,
            ticket_data=ticket_data,
            scratchpad_service=scratchpad_service,
            image_service=image_service,
            stopwatch=stopwatch,
        )
        self.set_active_ticket_client((ticket_data or {}).get("client_name", ""))

    def refresh_active_ticket_metadata(self, ticket_data: Optional[dict]) -> None:
        """Updates sidebar header metadata without resetting editor text or cursor."""
        self.ticket_sidebar.refresh_metadata(ticket_data)
        if ticket_data is not None:
            self.set_active_ticket_client(ticket_data.get("client_name", ""))

    def unbind_active_ticket(self) -> None:
        """Detaches the sidebar from the active editor without mutating its QTextDocument."""
        self.ticket_sidebar.unbind_ticket()

    def update_templates_menu(
        self,
        custom_templates: Optional[list] = None,
        builtin_templates: Optional[list] = None,
    ) -> None:
        """Updates the Active Ticket sidebar template menu with built-in and custom templates."""
        self.ticket_sidebar.update_templates_menu(
            custom_templates,
            builtin_templates=builtin_templates,
        )

    def _set_filter_mode(self, mode: str) -> None:
        self._filter_mode = mode
        self.refresh_list(preserve_selection=True)

    def _bind_service_listener(self) -> None:
        if self.company_service is not None and hasattr(self.company_service, "add_listener"):
            self.company_service.add_listener(self._on_external_companies_changed)
            self.destroyed.connect(lambda *_args: self._unbind_service_listener())

    def _unbind_service_listener(self) -> None:
        if self.company_service is not None and hasattr(self.company_service, "remove_listener"):
            self.company_service.remove_listener(self._on_external_companies_changed)

    def set_services(self, company_service: Any, scratchpad_service: Any = None) -> None:
        """Attaches or replaces backend services (useful for lazy wiring)."""
        self._unbind_service_listener()
        self.company_service = company_service
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        self._bind_service_listener()
        self.refresh_list()

    def set_active_ticket_client(self, client_name: str) -> None:
        self._active_ticket_client = (client_name or "").strip()

    def _on_external_companies_changed(self) -> None:
        if not self._internal_mutating:
            self.refresh_list(preserve_selection=True)

    def refresh_and_focus(self) -> None:
        self.refresh_list(preserve_selection=True)
        self.txt_search.setFocus()

    def select_company_by_id(self, company_id: str) -> bool:
        """Selects and loads a company record by ID, clearing filters if necessary."""
        target = str(company_id or "").strip()
        if not target:
            return False
        self._filter_mode = "all"
        if hasattr(self, "btn_filter_all"):
            self.btn_filter_all.setChecked(True)
        if self.txt_search.text():
            self.txt_search.blockSignals(True)
            self.txt_search.clear()
            self.txt_search.blockSignals(False)
        self._selected_company_id = target
        self.refresh_list(preserve_selection=True)
        return self._selected_company_id == target

    def select_company_for_ticket(self, ticket_data: Optional[dict]) -> bool:
        """Selects the company linked to ticket_data (by company_id first, then display_name)."""
        if not ticket_data or self.company_service is None:
            return False
        target_id = str(ticket_data.get("company_id") or "").strip()
        if target_id and self.company_service.get_company(target_id) is not None:
            return self.select_company_by_id(target_id)
        client_name = str(ticket_data.get("client_name") or "").strip()
        if client_name:
            matched = self.company_service.get_company_by_name(client_name)
            if matched is not None:
                return self.select_company_by_id(str(matched["company_id"]))
        return False

    def refresh_list(self, preserve_selection: bool = True) -> None:
        target_id = self._selected_company_id if preserve_selection else None
        companies = (
            self.company_service.list_companies(
                self.txt_search.text(),
                vip_only=(self._filter_mode == "vip"),
                m365_only=(self._filter_mode == "m365"),
            )
            if self.company_service is not None
            else []
        )
        self._visible_companies = list(companies)
        self.lbl_count.setText(f"Companies ({len(companies)})")

        self.list_companies.blockSignals(True)
        self.list_companies.clear()
        selected_row = -1
        for idx, comp in enumerate(companies):
            badges: list[str] = []
            if comp.get("is_vip"):
                badges.append("⭐")
            if comp.get("tenant_id"):
                badges.append("☁️")
            lang = (comp.get("language") or "FR-CA").upper()
            if lang.startswith("FR"):
                badges.append("FR")
            elif lang.startswith("EN"):
                badges.append("EN")
            elif lang:
                badges.append("BI")

            shortcode = comp.get("shortcode", "")
            title_line = f"{comp['display_name']} ({shortcode})" if shortcode else comp["display_name"]
            sub_parts: list[str] = []
            if comp.get("primary_domain"):
                sub_parts.append(comp["primary_domain"])
            elif comp.get("tenant_id"):
                sub_parts.append(comp["tenant_id"][:8] + "…")
            else:
                sub_parts.append("Ticket Client")
            if badges:
                sub_parts.append(" ".join(badges))

            item = QListWidgetItem(f"{title_line}\n  {' • '.join(sub_parts)}")
            item.setData(Qt.ItemDataRole.UserRole, comp["company_id"])
            item.setData(Qt.ItemDataRole.UserRole + 1, comp["display_name"])
            item.setData(Qt.ItemDataRole.UserRole + 2, comp.get("tenant_id", ""))
            if comp.get("is_vip"):
                item.setForeground(QBrush(QColor("#fde047")))
            self.list_companies.addItem(item)
            if target_id and comp["company_id"] == target_id:
                selected_row = idx

        if selected_row >= 0:
            self.list_companies.setCurrentRow(selected_row)
            self.list_companies.blockSignals(False)
            self._load_company(target_id)
        elif companies and not self._creating_new:
            self.list_companies.setCurrentRow(0)
            self.list_companies.blockSignals(False)
            self._load_company(companies[0]["company_id"])
        else:
            self.list_companies.blockSignals(False)
            if not self._creating_new:
                self._clear_editor_for_new()
        self._update_export_menu_actions()

    def start_new_company(self) -> None:
        """Clears the detail editor to create a brand-new company profile."""
        self._creating_new = True
        self._selected_company_id = None
        self.list_companies.blockSignals(True)
        self.list_companies.clearSelection()
        self.list_companies.blockSignals(False)
        self._clear_editor_for_new()
        self.detail_tabs.setCurrentIndex(0)
        self.txt_name.setFocus()

    def _clear_editor_for_new(self) -> None:
        self._selected_company_id = None
        self.lbl_detail_heading.setText("New Company Profile")
        self.lbl_lang_badge.setText("FR-CA")
        self.lbl_m365_badge.setText("Draft")
        self.lbl_m365_badge.setStyleSheet(
            "color: #94a3b8; background: rgba(148,163,184,0.14); "
            "border: 1px solid rgba(148,163,184,0.35); border-radius: 8px; padding: 2px 8px;"
        )
        for field in (
            self.txt_name,
            self.txt_shortcode,
            self.txt_primary_domain,
            self.txt_onmicrosoft_domain,
            self.txt_tenant_id,
            self.txt_licensing_summary,
            self.txt_contact_name,
            self.txt_contact_email,
            self.txt_contact_phone,
            self.txt_authorized_approvers,
            self.txt_vip_users,
            self.txt_ninja_org,
            self.txt_halopsa_id,
            self.txt_cipp_ref,
            self.txt_keeper_folder_ref,
            self.txt_vpn_info,
            self.txt_onprem_servers,
            self.txt_firewall_isp,
            self.txt_backup_platform,
        ):
            field.clear()
        self.cmb_language.setCurrentText("FR-CA")
        self.cmb_identity_mode.setCurrentIndex(0)
        self.chk_vip.setChecked(False)
        for text_area in (self.txt_defender_ca_notes, self.txt_escalation_rules, self.txt_notes):
            text_area.clear()
        self._hide_error()
        self.btn_delete.setEnabled(False)
        self.btn_assign_active.setEnabled(False)
        self.btn_open_m365.setEnabled(False)
        if hasattr(self, "btn_add_contact"):
            self.btn_add_contact.setEnabled(False)
        self.refresh_company_contacts()
        self._refresh_referenced_tickets("")

    def _on_selection_changed(self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if current is None:
            return
        cid = current.data(Qt.ItemDataRole.UserRole)
        if cid:
            self._creating_new = False
            self._load_company(str(cid))

    def _load_company(self, company_id: Optional[str]) -> None:
        if not company_id or self.company_service is None:
            self._clear_editor_for_new()
            return
        comp = self.company_service.get_company(company_id)
        if comp is None:
            self._clear_editor_for_new()
            return

        self._creating_new = False
        self._selected_company_id = comp["company_id"]
        shortcode = comp.get("shortcode", "")
        heading = f"{comp['display_name']} ({shortcode})" if shortcode else comp["display_name"]
        self.lbl_detail_heading.setText(heading)

        lang = comp.get("language", "FR-CA") or "FR-CA"
        self.lbl_lang_badge.setText(lang)
        if self.cmb_language.findText(lang) >= 0:
            self.cmb_language.setCurrentText(lang)

        if comp.get("is_m365_ready"):
            self.lbl_m365_badge.setText("☁️ M365 Ready")
            self.lbl_m365_badge.setStyleSheet(
                "color: #4ade80; background: rgba(16,185,129,0.14); "
                "border: 1px solid rgba(74,222,128,0.45); border-radius: 8px; padding: 2px 8px;"
            )
        else:
            self.lbl_m365_badge.setText("Ticket Client Only")
            self.lbl_m365_badge.setStyleSheet(
                "color: #fde047; background: rgba(234,179,8,0.14); "
                "border: 1px solid rgba(250,204,21,0.45); border-radius: 8px; padding: 2px 8px;"
            )

        meta = comp.get("metadata") or {}
        self.txt_name.setText(comp["display_name"])
        self.txt_shortcode.setText(shortcode)
        self.txt_primary_domain.setText(comp.get("primary_domain", ""))
        self.txt_onmicrosoft_domain.setText(comp.get("onmicrosoft_domain", ""))
        self.txt_tenant_id.setText(comp.get("tenant_id", ""))
        id_mode = comp.get("identity_mode", "")
        if self.cmb_identity_mode.findText(id_mode) >= 0:
            self.cmb_identity_mode.setCurrentText(id_mode)
        else:
            self.cmb_identity_mode.setCurrentIndex(0)

        self.txt_licensing_summary.setText(meta.get("licensing_summary", ""))
        self.txt_defender_ca_notes.setPlainText(meta.get("defender_ca_notes", ""))
        self.txt_contact_name.setText(comp.get("contact_name", "") or meta.get("contact_name", ""))
        self.txt_contact_email.setText(comp.get("contact_email", "") or meta.get("contact_email", ""))
        self.txt_contact_phone.setText(comp.get("contact_phone", "") or meta.get("contact_phone", ""))
        self.txt_authorized_approvers.setText(meta.get("authorized_approvers", ""))
        self.txt_vip_users.setText(meta.get("vip_users", ""))
        self.txt_escalation_rules.setPlainText(meta.get("escalation_rules", ""))

        self.txt_ninja_org.setText(meta.get("ninja_org", ""))
        self.txt_halopsa_id.setText(meta.get("halopsa_id", ""))
        self.txt_cipp_ref.setText(meta.get("cipp_ref", ""))
        self.txt_keeper_folder_ref.setText(meta.get("keeper_folder_ref", ""))
        self.txt_vpn_info.setText(meta.get("vpn_info", ""))
        self.txt_onprem_servers.setText(meta.get("onprem_servers", ""))
        self.txt_firewall_isp.setText(meta.get("firewall_isp", ""))
        self.txt_backup_platform.setText(meta.get("backup_platform", ""))

        self.chk_vip.setChecked(bool(comp.get("is_vip", False)))
        self.txt_notes.setPlainText(comp.get("notes", ""))
        self._hide_error()
        self.btn_delete.setEnabled(True)
        self.btn_assign_active.setEnabled(True)
        self.btn_open_m365.setEnabled(True)
        if hasattr(self, "btn_add_contact"):
            self.btn_add_contact.setEnabled(True)
        self.refresh_company_contacts()
        self._refresh_referenced_tickets(comp["display_name"], company_id=comp["company_id"])

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                CompanyDirectoryPage._clear_layout(item.layout())

    def _copy_contact_email(self, email: str) -> None:
        clean = (email or "").strip()
        if not clean:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(clean)
        self.status_message_requested.emit(f"✓ Copied {clean}", 2500)

    def refresh_company_contacts(self) -> None:
        """Renders deduplicated multi-role contact cards hiding empty roles and empty fields."""
        if not hasattr(self, "contacts_cards_layout"):
            return
        self._clear_layout(self.contacts_role_summary_layout)
        self._clear_layout(self.contacts_cards_layout)
        self._contact_cards = []
        self._current_contacts = []

        if (
            not self._selected_company_id
            or self.company_service is None
            or not hasattr(self.company_service, "list_company_contacts")
        ):
            self.contacts_role_summary_widget.setVisible(False)
            self.contacts_cards_container.setVisible(False)
            return

        contacts = list(self.company_service.list_company_contacts(self._selected_company_id))
        self._current_contacts = contacts
        if not contacts:
            self.contacts_role_summary_widget.setVisible(False)
            self.contacts_cards_container.setVisible(False)
            return

        # Role summary pills (ONLY populated roles)
        grouped = group_company_contacts_by_role(contacts, include_empty=False)
        for role_id, members in grouped.items():
            badge = QLabel(f"{ROLE_DISPLAY_LABELS[role_id]} ({len(members)})", self.contacts_role_summary_widget)
            badge.setProperty("roleId", role_id)
            badge.setStyleSheet(build_role_pill_stylesheet(role_id))
            self.contacts_role_summary_layout.addWidget(badge)
        self.contacts_role_summary_widget.setVisible(bool(grouped))

        # Sort cards: VIPs first, then lowest canonical role index, then name/email
        role_rank = {r: i for i, r in enumerate(ALL_CONTACT_ROLES)}

        def _sort_key(c: CompanyContact) -> tuple[int, int, str]:
            vip_prio = 0 if c.is_vip else 1
            first_role = min((role_rank.get(r, 99) for r in c.roles), default=99)
            label = (c.full_name or c.email).casefold()
            return (vip_prio, first_role, label)

        sorted_contacts = sorted(contacts, key=_sort_key)
        company_id = str(self._selected_company_id)

        for contact in sorted_contacts:
            card = QFrame(self.contacts_cards_container)
            card.setObjectName("companyContactCard")
            border_color = "rgba(250, 204, 21, 0.50)" if contact.is_vip else "rgba(56, 189, 248, 0.30)"
            card.setStyleSheet(
                f"QFrame#companyContactCard {{ background: rgba(15, 23, 42, 0.72); "
                f"border: 1px solid {border_color}; border-radius: 8px; }}"
            )
            card_vbox = QVBoxLayout(card)
            card_vbox.setContentsMargins(10, 7, 10, 7)
            card_vbox.setSpacing(3)

            top_row = QHBoxLayout()
            top_row.setSpacing(6)
            display_title = contact.full_name.strip() or contact.email.strip()
            lbl_name = QLabel(display_title, card)
            lbl_name.setObjectName("lblContactCardName")
            lbl_name.setStyleSheet(
                f"font-weight: 700; font-size: 9.5pt; color: {'#fde047' if contact.is_vip else '#e2e8f0'}; "
                "background: transparent; border: none;"
            )
            top_row.addWidget(lbl_name)

            for role_id in contact.roles:
                pill = QLabel(ROLE_DISPLAY_LABELS[role_id], card)
                pill.setObjectName("lblContactRoleBadge")
                pill.setProperty("roleId", role_id)
                pill.setStyleSheet(build_role_pill_stylesheet(role_id))
                top_row.addWidget(pill)

            top_row.addStretch(1)

            btn_style = (
                "QPushButton { padding: 2px 6px; font-size: 8.5pt; border-radius: 5px; "
                "background: rgba(30, 41, 59, 0.85); border: 1px solid rgba(100, 116, 139, 0.45); color: #e2e8f0; }"
                "QPushButton:hover { border-color: #38bdf8; color: #ffffff; }"
            )

            email_val = (contact.email or "").strip()
            if email_val:
                btn_copy = QPushButton("📋", card)
                btn_copy.setObjectName("btnContactCopyEmail")
                btn_copy.setToolTip(f"Copy Email: {email_val}")
                btn_copy.setStyleSheet(btn_style)
                btn_copy.clicked.connect(lambda _c=False, e=email_val: self._copy_contact_email(e))
                top_row.addWidget(btn_copy)

                btn_m365 = QPushButton("⚡ M365", card)
                btn_m365.setObjectName("btnContactSendM365")
                btn_m365.setToolTip(f"Send {email_val} to M365 Launcher target")
                btn_m365.setStyleSheet(btn_style)
                btn_m365.clicked.connect(
                    lambda _c=False, cid=company_id, e=email_val: self.send_contact_to_m365_requested.emit(cid, e)
                )
                top_row.addWidget(btn_m365)

            btn_edit = QPushButton("✏️", card)
            btn_edit.setObjectName("btnContactEdit")
            btn_edit.setToolTip("Edit Contact")
            btn_edit.setStyleSheet(btn_style)
            btn_edit.clicked.connect(lambda _c=False, ct=contact: self.edit_company_contact_dialog(ct))
            top_row.addWidget(btn_edit)

            btn_del = QPushButton("🗑️", card)
            btn_del.setObjectName("btnContactDelete")
            btn_del.setToolTip("Delete Contact")
            btn_del.setStyleSheet(btn_style)
            btn_del.clicked.connect(lambda _c=False, ct=contact: self.delete_company_contact(ct))
            top_row.addWidget(btn_del)

            card_vbox.addLayout(top_row)

            # Strictly render ONLY non-empty fields (omitting Name already in card header)
            for label, value in format_non_empty_contact_fields(contact):
                if label == "Name":
                    continue
                lbl_field = QLabel(f"{label}: {value}", card)
                lbl_field.setObjectName(f"lblContactField_{label}")
                lbl_field.setWordWrap(True)
                lbl_field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                lbl_field.setStyleSheet(
                    "font-size: 8.5pt; color: #cbd5e1; background: transparent; border: none;"
                )
                card_vbox.addWidget(lbl_field)

            self.contacts_cards_layout.addWidget(card)
            self._contact_cards.append(card)

        self.contacts_cards_container.setVisible(True)

    def add_company_contact_dialog(self) -> Optional[CompanyContact]:
        """Opens CompanyContactDialog to add a new contact to the selected company."""
        if not self._selected_company_id or self.company_service is None:
            return None
        dlg = CompanyContactDialog(self._selected_company_id, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        contact = dlg.get_contact()
        self._internal_mutating = True
        try:
            saved = self.company_service.save_company_contact(contact)
        finally:
            self._internal_mutating = False
        self.refresh_company_contacts()
        self.status_message_requested.emit(
            f"✓ Added contact '{saved.full_name or saved.email}'", 3000
        )
        return saved

    def edit_company_contact_dialog(self, contact: CompanyContact) -> Optional[CompanyContact]:
        """Opens CompanyContactDialog to edit an existing company contact."""
        if self.company_service is None:
            return None
        dlg = CompanyContactDialog(str(contact.company_id), contact=contact, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        updated_input = dlg.get_contact()
        self._internal_mutating = True
        try:
            saved = self.company_service.save_company_contact(updated_input)
        finally:
            self._internal_mutating = False
        self.refresh_company_contacts()
        self.status_message_requested.emit(
            f"✓ Updated contact '{saved.full_name or saved.email}'", 3000
        )
        return saved

    def delete_company_contact(
        self,
        contact: CompanyContact,
        *,
        skip_confirm: bool = False,
    ) -> bool:
        """Deletes a company contact while preserving snapshotted details on tickets."""
        if self.company_service is None or contact.id is None:
            return False
        if not skip_confirm:
            label = contact.full_name or contact.email
            reply = QMessageBox.question(
                self,
                "Delete Contact",
                f"Delete contact '{label}'?\n\n"
                "Historical ticket contact snapshots will be preserved.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False
        self._internal_mutating = True
        try:
            deleted = self.company_service.delete_company_contact(contact.id)
        finally:
            self._internal_mutating = False
        if deleted:
            self.refresh_company_contacts()
            self.status_message_requested.emit(
                f"✓ Deleted contact '{contact.full_name or contact.email}'", 3000
            )
        return deleted

    def _collect_metadata_payload(self) -> dict[str, str]:
        return {
            "licensing_summary": self.txt_licensing_summary.text().strip(),
            "defender_ca_notes": self.txt_defender_ca_notes.toPlainText().strip(),
            "authorized_approvers": self.txt_authorized_approvers.text().strip(),
            "vip_users": self.txt_vip_users.text().strip(),
            "escalation_rules": self.txt_escalation_rules.toPlainText().strip(),
            "contact_name": self.txt_contact_name.text().strip(),
            "contact_email": self.txt_contact_email.text().strip(),
            "contact_phone": self.txt_contact_phone.text().strip(),
            "ninja_org": self.txt_ninja_org.text().strip(),
            "halopsa_id": self.txt_halopsa_id.text().strip(),
            "cipp_ref": self.txt_cipp_ref.text().strip(),
            "keeper_folder_ref": self.txt_keeper_folder_ref.text().strip(),
            "vpn_info": self.txt_vpn_info.text().strip(),
            "onprem_servers": self.txt_onprem_servers.text().strip(),
            "firewall_isp": self.txt_firewall_isp.text().strip(),
            "backup_platform": self.txt_backup_platform.text().strip(),
        }

    def _refresh_referenced_tickets(self, company_name: str, *, company_id: str = "") -> None:
        self.list_active_tickets.clear()
        self.list_archived_tickets.clear()
        if (not company_name and not company_id) or self.scratchpad_service is None:
            self.lbl_tickets_header.setText("Tickets Referencing Company (0)")
            self.lbl_active_tickets_header.setText("Active Tabs (0) — double-click to focus")
            self.lbl_archived_tickets_header.setText(
                "Archived History (0) — double-click to Restore or Open in Split View (◫)"
            )
            return

        if self.company_service is not None and hasattr(self.company_service, "list_tickets_for_company"):
            grouped = self.company_service.list_tickets_for_company(
                company_name,
                self.scratchpad_service,
                company_id=company_id,
            )
        elif hasattr(self.scratchpad_service, "get_tickets_for_company"):
            all_tickets = self.scratchpad_service.get_tickets_for_company(
                company_id=company_id,
                client_name=company_name,
            )
            grouped = {
                "active": [t for t in all_tickets if (t.get("status") or "active") != "archived"],
                "archived": [t for t in all_tickets if (t.get("status") or "") == "archived"],
            }
        else:
            all_tickets = self.scratchpad_service.get_tickets_by_client(company_name)
            grouped = {
                "active": [t for t in all_tickets if (t.get("status") or "active") != "archived"],
                "archived": [t for t in all_tickets if (t.get("status") or "") == "archived"],
            }

        active_tickets = grouped.get("active", [])
        archived_tickets = grouped.get("archived", [])
        total = len(active_tickets) + len(archived_tickets)
        self.lbl_tickets_header.setText(f"Tickets Referencing Company ({total})")
        self.lbl_active_tickets_header.setText(f"Active Tabs ({len(active_tickets)}) — double-click to focus")
        self.lbl_archived_tickets_header.setText(
            f"Archived History ({len(archived_tickets)}) — double-click to Restore or Open in Split View (◫)"
        )

        for t in active_tickets:
            t_num = t.get("ticket_number", "") or "No #"
            subject = t.get("title", "") or "Untitled"
            item = QListWidgetItem(f"🟢 {t_num} — {subject}")
            item.setData(Qt.ItemDataRole.UserRole, int(t["id"]))
            self.list_active_tickets.addItem(item)

        for t in archived_tickets:
            t_num = t.get("ticket_number", "") or "No #"
            subject = t.get("title", "") or "Untitled"
            item = QListWidgetItem(f"📦 {t_num} — {subject}")
            item.setData(Qt.ItemDataRole.UserRole, int(t["id"]))
            self.list_archived_tickets.addItem(item)

    def _on_active_ticket_double_clicked(self, item: QListWidgetItem) -> None:
        tid = item.data(Qt.ItemDataRole.UserRole)
        if tid is not None:
            self.focus_active_ticket_requested.emit(int(tid))

    def _on_archived_ticket_double_clicked(self, item: QListWidgetItem) -> None:
        tid = item.data(Qt.ItemDataRole.UserRole)
        if tid is None:
            return
        ticket_id = int(tid)
        box = QMessageBox(self)
        box.setWindowTitle("Archived Ticket")
        box.setText(f"Open archived ticket:\n{item.text()}")
        btn_restore = box.addButton("Restore Ticket", QMessageBox.ButtonRole.AcceptRole)
        btn_split = box.addButton("Open in Split View (◫)", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        install_cyber_popup_chrome(box, icon="🗂️", resizable=False)
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_restore:
            self.restore_ticket_requested.emit(ticket_id)
        elif clicked == btn_split:
            self.split_restore_ticket_requested.emit(ticket_id)

    def _show_archived_ticket_context_menu(self, pos) -> None:
        item = self.list_archived_tickets.itemAt(pos)
        if item is None:
            return
        tid = item.data(Qt.ItemDataRole.UserRole)
        if tid is None:
            return
        ticket_id = int(tid)
        menu = IridescentGlassMenu(parent=self)
        act_restore = menu.addAction("Restore Ticket")
        act_split = menu.addAction("Open in Split View (◫)")
        try:
            chosen = menu.exec(self.list_archived_tickets.mapToGlobal(pos))
        finally:
            menu.deleteLater()
        if chosen == act_restore:
            self.restore_ticket_requested.emit(ticket_id)
        elif chosen == act_split:
            self.split_restore_ticket_requested.emit(ticket_id)

    def _show_company_context_menu(self, pos) -> None:
        item = self.list_companies.itemAt(pos)
        if item is None:
            return
        cid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        cname = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
        tid = str(item.data(Qt.ItemDataRole.UserRole + 2) or "")
        menu = IridescentGlassMenu(parent=self)
        act_assign = menu.addAction("Assign to Active Ticket")
        act_m365 = menu.addAction("Open in M365 Launcher ⚡")
        act_copy_tid = menu.addAction("Copy Tenant ID")
        act_copy_tid.setEnabled(bool(tid))
        try:
            chosen = menu.exec(self.list_companies.mapToGlobal(pos))
        finally:
            menu.deleteLater()
        if chosen == act_assign and cname:
            self.assign_active_ticket_requested.emit(cname)
        elif chosen == act_m365 and cid:
            self.open_m365_company_requested.emit(cid)
        elif chosen == act_copy_tid and tid:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(tid)
            self.status_message_requested.emit("✓ Copied Tenant ID to clipboard", 2500)

    def _copy_current_tenant_id(self) -> None:
        tid = self.txt_tenant_id.text().strip()
        if not tid:
            self.status_message_requested.emit("No Tenant ID to copy", 2500)
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(tid)
        self.status_message_requested.emit("✓ Copied Tenant ID to clipboard", 2500)

    def _show_error(self, message: str) -> None:
        self.lbl_error.setText(message)
        self.lbl_error.setVisible(True)

    def _hide_error(self) -> None:
        self.lbl_error.setText("")
        self.lbl_error.setVisible(False)

    def save_current_company(self) -> Optional[dict[str, Any]]:
        """Validates and creates or updates the currently edited company."""
        if self.company_service is None:
            self._show_error("Company service is unavailable.")
            return None

        self._hide_error()
        metadata = self._collect_metadata_payload()
        self._internal_mutating = True
        try:
            if self._selected_company_id and not self._creating_new:
                saved = self.company_service.update_company(
                    self._selected_company_id,
                    name=self.txt_name.text(),
                    shortcode=self.txt_shortcode.text(),
                    language=self.cmb_language.currentText(),
                    primary_domain=self.txt_primary_domain.text(),
                    onmicrosoft_domain=self.txt_onmicrosoft_domain.text(),
                    tenant_id=self.txt_tenant_id.text(),
                    identity_mode=self.cmb_identity_mode.currentText(),
                    contact_name=self.txt_contact_name.text(),
                    contact_email=self.txt_contact_email.text(),
                    contact_phone=self.txt_contact_phone.text(),
                    notes=self.txt_notes.toPlainText(),
                    is_vip=self.chk_vip.isChecked(),
                    metadata=metadata,
                )
            else:
                saved = self.company_service.create_company(
                    self.txt_name.text(),
                    shortcode=self.txt_shortcode.text(),
                    language=self.cmb_language.currentText(),
                    primary_domain=self.txt_primary_domain.text(),
                    onmicrosoft_domain=self.txt_onmicrosoft_domain.text(),
                    tenant_id=self.txt_tenant_id.text(),
                    identity_mode=self.cmb_identity_mode.currentText(),
                    contact_name=self.txt_contact_name.text(),
                    contact_email=self.txt_contact_email.text(),
                    contact_phone=self.txt_contact_phone.text(),
                    notes=self.txt_notes.toPlainText(),
                    is_vip=self.chk_vip.isChecked(),
                    metadata=metadata,
                )
        except ValueError as exc:
            self._show_error(str(exc))
            return None
        finally:
            self._internal_mutating = False

        self._creating_new = False
        self._selected_company_id = saved["company_id"]
        self.refresh_list(preserve_selection=True)
        self.status_message_requested.emit(f"✓ Saved company '{saved['display_name']}'", 3500)
        return saved

    def delete_current_company(self, *, skip_confirm: bool = False) -> bool:
        """Deletes the selected company safely without deleting any tickets."""
        if not self._selected_company_id or self.company_service is None:
            return False
        comp = self.company_service.get_company(self._selected_company_id)
        if comp is None:
            return False

        if not skip_confirm:
            reply = QMessageBox.question(
                self,
                "Delete Company",
                f"Delete '{comp['display_name']}' from Company Directory?\n\n"
                "Existing ticket notes and client labels will NOT be deleted.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return False

        self._internal_mutating = True
        try:
            self.company_service.delete_company(comp["company_id"])
        except ValueError as exc:
            self._show_error(str(exc))
            return False
        finally:
            self._internal_mutating = False

        self._selected_company_id = None
        self._creating_new = False
        self.refresh_list(preserve_selection=False)
        self.status_message_requested.emit(f"✓ Deleted company '{comp['display_name']}'", 3500)
        return True

    def _on_assign_active_clicked(self) -> None:
        if not self._selected_company_id or self.company_service is None:
            return
        comp = self.company_service.get_company(self._selected_company_id)
        if comp is None:
            return
        self.assign_active_ticket_requested.emit(comp["display_name"])

    def _on_open_m365_clicked(self) -> None:
        if not self._selected_company_id:
            return
        self.open_m365_company_requested.emit(self._selected_company_id)

    def _is_filter_active(self) -> bool:
        return bool(self.txt_search.text().strip()) or self._filter_mode != "all"

    def _active_filter_slug(self) -> str:
        parts: list[str] = []
        if self._filter_mode == "vip":
            parts.append("VIP")
        elif self._filter_mode == "m365":
            parts.append("M365")
        if self.txt_search.text().strip():
            parts.append("Filtered")
        return "_".join(parts) if parts else "Filtered"

    def _update_export_menu_actions(self) -> None:
        total = len(self.company_service.list_companies()) if self.company_service is not None else 0
        visible = len(self._visible_companies)
        self.act_export_all.setText(f"Export All Companies ({total})")
        self.act_export_all.setEnabled(total > 0)
        self.act_export_filtered.setText(f"Export Current Filtered View ({visible})")
        self.act_export_filtered.setEnabled(self._is_filter_active() and visible > 0)

    def _default_export_directory(self) -> Path:
        if DEFAULT_EXPORT_DIR.exists():
            return DEFAULT_EXPORT_DIR
        docs = Path.home() / "Documents"
        return docs if docs.exists() else Path.home()

    def _prompt_and_export_csv(self, companies: list[dict[str, Any]], default_filename: str, destination: Optional[Path] = None) -> Optional[Path]:
        if not companies:
            self.status_message_requested.emit("No companies available to export.", 3000)
            return None
        if destination is None:
            suggested = str(self._default_export_directory() / default_filename)
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Export Companies to CSV",
                suggested,
                "CSV Files (*.csv);;All Files (*)",
            )
            if not chosen:
                return None
            dest = Path(chosen)
        else:
            dest = Path(destination)
        count = export_companies_to_csv(companies, dest)
        self.status_message_requested.emit(f"Exported {count} companies to {dest.name}", 4000)
        return dest

    def export_all_companies_csv(self, destination: Optional[Path] = None) -> Optional[Path]:
        """Exports all persisted companies via CompanyService to an Excel-safe CSV file."""
        if self.company_service is None:
            self.status_message_requested.emit("Company service is unavailable.", 3000)
            return None
        companies = self.company_service.list_companies()
        filename = f"T-Notes_Companies_{date.today().isoformat()}.csv"
        return self._prompt_and_export_csv(companies, filename, destination=destination)

    def export_filtered_companies_csv(self, destination: Optional[Path] = None) -> Optional[Path]:
        """Exports only the companies currently matching the active search/filter view."""
        if not self._is_filter_active() or not self._visible_companies:
            self.status_message_requested.emit("No filtered companies available to export.", 3000)
            return None
        slug = self._active_filter_slug()
        filename = f"T-Notes_Companies_{slug}_{date.today().isoformat()}.csv"
        return self._prompt_and_export_csv(list(self._visible_companies), filename, destination=destination)

    def open_csv_import_dialog(self) -> Optional[dict[str, int]]:
        """Opens the dry-run MSP CSV import dialog and refreshes the directory on confirm."""
        if self.company_service is None:
            self._show_error("Company service is unavailable.")
            return None
        dlg = CompanyCsvImportDialog(self.company_service, parent=self)
        if dlg.exec() != CompanyCsvImportDialog.DialogCode.Accepted:
            return None
        summary = dlg.import_summary or {"created": 0, "updated": 0, "skipped": 0}
        self._internal_mutating = True
        try:
            self.refresh_list(preserve_selection=True)
        finally:
            self._internal_mutating = False
        self.status_message_requested.emit(
            f"✓ CSV Import complete — Created: {summary['created']}, "
            f"Merged: {summary['updated']}, Skipped: {summary['skipped']}",
            4500,
        )
        return summary
