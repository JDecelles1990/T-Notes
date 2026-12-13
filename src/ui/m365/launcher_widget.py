"""Adaptive M365 workspace shell with active ticket sidebar integration."""

from datetime import datetime
import json
import threading
from typing import Optional

from PySide6.QtCore import Qt, Signal, QEvent
from src.ui.components.active_ticket_sidebar import ActiveTicketSidebar, HoverToolButton
from src.ui.components.panel_transition import PanelWidthTransition
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QSplitter, QToolButton, QVBoxLayout, QWidget,
)

from src.services.m365_catalog_service import CatalogError, M365CatalogService
from src.services.m365_company_service import synthetic_directory
from src.services.m365_context_service import CompanyContextService
from src.services.m365_execution_service import (
    ExecutionOutcome,
    LIVE_PILOT_SCRIPT_IDS,
    M365ExecutionService,
    build_live_pilot_catalog_service,
    build_synthetic_catalog_service,
)
from src.services.m365_preflight_service import M365PreflightService
from src.ui.components.editor import TechPadEditor
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars
from src.ui.dialogs.m365_help_dialog import M365HelpDialog
from src.ui.m365.company_context_panel import CompanyContextPanel
from src.ui.m365.live_readiness_widgets import (
    M365AuthWorker,
    M365DeviceCodeDialog,
    M365LiveResolveWorker,
    M365PreflightDialog,
    run_directory_export,
    run_directory_merge,
)


CATEGORY_FUNCTION_PROFILES: dict[str, dict[str, str]] = {
    "dashboard": {
        "badge": "◫ Workspace Overview & Live Telemetry",
        "service": "Graph + ExchangeOnline",
        "focus": "Monitor tenant connection health, active target identity, catalog inventory, and session execution metrics.",
    },
    "companies": {
        "badge": "🏢 Tenant Directory & Context Verification",
        "service": "Graph + ExchangeOnline",
        "focus": "Manage client tenant profiles, verified domains, administrator accounts, and target user identity binding.",
    },
    "general": {
        "badge": "🧭 Cross-Service Health & Readiness",
        "service": "Graph",
        "focus": "Run reusable cross-service account health overviews and multi-workload service plan readiness audits.",
    },
    "entra-id": {
        "badge": "👤 Identity, MFA & Directory Access",
        "service": "Graph",
        "focus": "Inspect Entra ID user profiles, resolve canonical Object IDs, and audit interactive/MFA sign-in events.",
    },
    "exchange-online": {
        "badge": "✉ Mailboxes, Quotas, Archive & Hold",
        "service": "ExchangeOnline",
        "focus": "Inspect Exchange Online mailbox type, primary SMTP, storage quota usage, archive status, and litigation hold.",
    },
    "licensing": {
        "badge": "🔑 SKU Assignments & Service Plan Provisioning",
        "service": "Graph",
        "focus": "Audit assigned Microsoft 365 license SKUs and verify per-workload service plan provisioning status.",
    },
    "teams": {
        "badge": "👥 Microsoft Teams Voice, Policies & Sign-Ins",
        "service": "Graph",
        "focus": "Inspect Teams collaboration/voice service plans and recent Teams desktop/web/mobile client sign-ins.",
    },
    "sharepoint": {
        "badge": "🌐 SharePoint Online Site Access & Collaboration",
        "service": "Graph",
        "focus": "Analyze SharePoint Online site authentication events, permissions, and conditional access outcomes.",
    },
    "onedrive": {
        "badge": "☁ OneDrive for Business Provisioning & Sync",
        "service": "Graph",
        "focus": "Verify OneDrive for Business storage plan provisioning and backing SharePoint storage readiness.",
    },
    "intune": {
        "badge": "💻 Intune Device Management & Compliance",
        "service": "Graph",
        "focus": "Inspect Microsoft Intune enrollment, Company Portal access, and device compliance sign-in telemetry.",
    },
    "security": {
        "badge": "🛡 Defender, Risky Sign-Ins & MFA Posture",
        "service": "Graph",
        "focus": "Audit risky sign-in events, authentication failures, legacy auth blocks, and MFA enforcement.",
    },
    "reports": {
        "badge": "📊 Read-Only Access & Audit Reporting",
        "service": "Graph",
        "focus": "Generate read-only historical user access and sign-in audit summaries for ticket documentation.",
    },
    "workflows": {
        "badge": "⇄ Guided Multi-Step Diagnostic Orchestration",
        "service": "Graph + ExchangeOnline",
        "focus": "Run pre-built multi-step diagnostic sequences where each operation is individually validated.",
    },
    "other": {
        "badge": "🧰 Directory Utilities & UPN/SMTP Alignment",
        "service": "Graph",
        "focus": "Run specialized directory utilities such as UPN suffix and primary SMTP alignment checks.",
    },
}

WORKFLOW_DEFINITIONS: dict[str, dict[str, object]] = {
    "full_user_snapshot": {
        "title": "Full User Diagnostic Snapshot (4 Steps)",
        "steps": [
            "M365.ENTRA.USER_IDENTITY",
            "M365.ENTRA.USER_LICENSES",
            "M365.ENTRA.USER_SIGNINS",
            "M365.EXCHANGE.MAILBOX_SUMMARY",
        ],
    },
    "security_triage": {
        "title": "Security & Access Incident Triage (3 Steps)",
        "steps": [
            "M365.ENTRA.USER_IDENTITY",
            "M365.ENTRA.USER_MFA_AUDIT",
            "M365.SECURITY.RISKY_SIGNIN_AUDIT",
        ],
    },
    "collaboration_readiness": {
        "title": "Collaboration & Storage Readiness (4 Steps)",
        "steps": [
            "M365.ENTRA.USER_IDENTITY",
            "M365.TEAMS.USER_READINESS",
            "M365.SHAREPOINT.ACCESS_DIAGNOSTIC",
            "M365.ONEDRIVE.SYNC_AND_STORAGE_DIAGNOSTIC",
        ],
    },
    "mailbox_delivery_triage": {
        "title": "Mailbox & Delivery Triage (4 Steps)",
        "steps": [
            "M365.ENTRA.USER_IDENTITY",
            "M365.EXCHANGE.MAILBOX_SUMMARY",
            "M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY",
            "M365.EXCHANGE.MAILBOX_PERMISSIONS_AUDIT",
        ],
    },
    "lockout_and_auth_triage": {
        "title": "Account Lockout & Auth Triage (4 Steps)",
        "steps": [
            "M365.ENTRA.USER_IDENTITY",
            "M365.ENTRA.PASSWORD_AND_ACCOUNT_POSTURE",
            "M365.SECURITY.LEGACY_AUTH_AND_LOCKOUT_AUDIT",
            "M365.ENTRA.USER_MFA_AUDIT",
        ],
    },
}


class M365LauncherWidget(QWidget):
    """Adaptive M365 workspace shell with responsive reflow and active ticket sidebar."""

    back_requested = Signal()
    note_modified = Signal(int)                  # Emits scratchpad_id
    save_requested = Signal(int)                  # Emits scratchpad_id
    status_message_requested = Signal(str, int)  # Emits (message, timeout_ms)
    operation_finished = Signal(object)          # Emits ExecutionOutcome
    send_default_email_requested = Signal()      # Emits to open default email client for active ticket

    def __init__(
        self,
        parent=None,
        *,
        catalog_service=None,
        company_directory=None,
        company_service=None,
        scratchpad_service=None,
        image_service=None,
        execution_service=None,
        synthetic_mode: bool = False,
        execution_coordinator=None,
        execution_owner: str = "main",
    ):
        super().__init__(parent)
        self.company_service = company_service
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service
        self._execution_coordinator = execution_coordinator
        self._execution_owner = execution_owner or "main"
        self._pending_ticket_company_id: Optional[str] = None
        self._pending_ticket_company_name: str = ""
        self._active_editor = None
        self._current_ticket_number = ""
        self._parameter_widgets: dict[str, tuple[str, QWidget]] = {}
        self._current_outcome: Optional[ExecutionOutcome] = None
        self._showing_raw_json = False
        self.help_dialog: Optional[M365HelpDialog] = None
        self.setObjectName("m365LauncherWorkspace")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            QWidget#m365LauncherWorkspace, QWidget#m365CatalogContent,
            QWidget#m365LauncherWorkspace QScrollArea { background-color: #1e1e1e; }
            QWidget#m365LauncherWorkspace QGroupBox {
                background-color: #252526; border: 1px solid #444444;
                border-radius: 4px; margin-top: 9px; color: #cccccc;
            }
            QWidget#m365LauncherWorkspace QGroupBox::title {
                subcontrol-origin: margin; left: 8px; padding: 0 3px;
            }
            QWidget#m365LauncherWorkspace QComboBox,
            QWidget#m365LauncherWorkspace QPlainTextEdit,
            QWidget#m365LauncherWorkspace QSpinBox {
                background-color: #2d2d30; color: #cccccc;
                border: 1px solid #444444; border-radius: 3px; padding: 4px;
            }
            QWidget#m365LauncherWorkspace QComboBox QAbstractItemView {
                background-color: #2d2d30; color: #cccccc;
                selection-background-color: #094771;
            }
        """)
        self._current_columns = 2
        try:
            if catalog_service is not None:
                self.catalog_service = catalog_service
            elif synthetic_mode:
                self.catalog_service = build_synthetic_catalog_service()
            else:
                self.catalog_service = M365CatalogService()
        except (CatalogError, OSError, ImportError):
            # A catalog failure must not prevent startup or access to the Notes workspace.
            self.catalog_service = None
            layout = QVBoxLayout(self)
            notice = QLabel("M365 catalog unavailable. Review the local registry and schema dependencies.", self)
            notice.setWordWrap(True)
            layout.addWidget(notice)
            self.back_button = QPushButton("Back to T-Notes", self)
            self.back_button.setAccessibleName("Back to T-Notes")
            self.back_button.setToolTip("Return to the existing ticket notes workspace (Alt+F8)")
            self.back_button.clicked.connect(self.back_requested.emit)
            layout.addWidget(self.back_button)
            layout.addStretch()
            return

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Header Row: Title, Help ('?') & Back Button
        header = QHBoxLayout()
        title = QVBoxLayout()
        lbl_title = QLabel("M365 PowerShell Launcher", self)
        lbl_title.setStyleSheet("font-weight: bold; font-size: 11pt; color: #ffffff;")
        lbl_sub = QLabel("Microsoft 365 Administration & Troubleshooting", self)
        lbl_sub.setStyleSheet("color: #888888; font-size: 9pt;")
        title.addWidget(lbl_title)
        title.addWidget(lbl_sub)
        header.addLayout(title, 1)

        self.btn_help = QToolButton(self)
        self.btn_help.setText("?")
        self.btn_help.setObjectName("btnM365Help")
        self.btn_help.setAccessibleName("M365 PowerShell Launcher Help")
        self.btn_help.setToolTip("How to use the M365 PowerShell Launcher workspace")
        self.btn_help.setFocusPolicy(Qt.StrongFocus)
        self.btn_help.setFixedSize(28, 26)
        self.btn_help.setStyleSheet("""
            QToolButton#btnM365Help {
                background-color: #21262d; border: 1px solid #30363d; border-radius: 4px;
                color: #58a6ff; font-weight: bold; font-size: 11pt;
            }
            QToolButton#btnM365Help:hover {
                background-color: #30363d; border-color: #58a6ff; color: #ffffff;
            }
            QToolButton#btnM365Help:pressed {
                background-color: #1f6feb; color: #ffffff;
            }
        """)
        self.btn_help.clicked.connect(self.show_help_dialog)
        header.addWidget(self.btn_help)

        self.back_button = QPushButton("Back to T-Notes", self)
        self.back_button.setObjectName("btnBackToNotes")
        self.back_button.setAccessibleName("Back to T-Notes")
        self.back_button.setToolTip("Return to the existing ticket notes workspace (Alt+F8)")
        self.back_button.setFocusPolicy(Qt.StrongFocus)
        self.back_button.clicked.connect(self.back_requested.emit)
        header.addWidget(self.back_button)
        layout.addLayout(header)

        # Control & Notice Bar
        control_bar = QHBoxLayout()
        control_bar.setSpacing(8)

        self.nav_toggle = QToolButton(self)
        self.nav_toggle.setText("☰ Categories")
        self.nav_toggle.setToolTip("Show or hide the category navigation sidebar")
        self.nav_toggle.setAccessibleName("Toggle category navigation panel")
        self.nav_toggle.setFocusPolicy(Qt.StrongFocus)
        self.nav_toggle.setCheckable(True)
        self.nav_toggle.setChecked(True)
        control_bar.addWidget(self.nav_toggle)

        self.notice_label = QLabel("Catalog preview — no Microsoft 365 connection or execution.", self)
        self.notice_label.setStyleSheet("color: #9cdcfe; font-size: 9pt;")
        self.notice_label.setWordWrap(True)
        control_bar.addWidget(self.notice_label, 1)

        self.btn_load_synthetic_catalog = QToolButton(self)
        self.btn_load_synthetic_catalog.setText("🧪 Load Synthetic Snapshot")
        self.btn_load_synthetic_catalog.setAccessibleName("Load offline synthetic snapshot catalog")
        self.btn_load_synthetic_catalog.setToolTip("Load the 4 offline synthetic User Snapshot operations (S2/S3)")
        self.btn_load_synthetic_catalog.setFocusPolicy(Qt.StrongFocus)
        self.btn_load_synthetic_catalog.clicked.connect(self.enable_synthetic_catalog)
        control_bar.addWidget(self.btn_load_synthetic_catalog)

        self.btn_enable_live_pilot = HoverToolButton(self)
        self.btn_enable_live_pilot.setText("🌐 Live Tenant")
        self.btn_enable_live_pilot.setAccessibleName("Enable Live Tenant mode")
        self.btn_enable_live_pilot.setToolTip("Switch to 25 read-only Live Tenant operations (hover or arrow for Readiness, Auth mode & JSON tools)")
        self.btn_enable_live_pilot.setFocusPolicy(Qt.StrongFocus)
        self.btn_enable_live_pilot.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_enable_live_pilot.clicked.connect(self.enable_live_pilot_mode)
        control_bar.addWidget(self.btn_enable_live_pilot)

        self.ticket_panel_toggle = QToolButton(self)
        self.ticket_panel_toggle.setText("Active Ticket")
        self.ticket_panel_toggle.setToolTip("Show or hide the active ticket sidebar placeholder")
        self.ticket_panel_toggle.setAccessibleName("Show active ticket notes panel")
        self.ticket_panel_toggle.setFocusPolicy(Qt.StrongFocus)
        self.ticket_panel_toggle.setCheckable(True)
        self.ticket_panel_toggle.setChecked(True)
        control_bar.addWidget(self.ticket_panel_toggle)
        layout.addLayout(control_bar)

        # Active Ticket Company Context / Live Mismatch Warning Banner
        self.ticket_company_banner = QFrame(self)
        self.ticket_company_banner.setObjectName("m365TicketCompanyBanner")
        banner_row = QHBoxLayout(self.ticket_company_banner)
        banner_row.setContentsMargins(10, 5, 10, 5)
        banner_row.setSpacing(8)
        self.lbl_ticket_company_notice = QLabel("", self.ticket_company_banner)
        self.lbl_ticket_company_notice.setWordWrap(True)
        banner_row.addWidget(self.lbl_ticket_company_notice, 1)
        self.btn_switch_company_context = QToolButton(self.ticket_company_banner)
        self.btn_switch_company_context.setText("Switch Context")
        self.btn_switch_company_context.setVisible(False)
        self.btn_switch_company_context.clicked.connect(self._on_switch_company_context_clicked)
        banner_row.addWidget(self.btn_switch_company_context)
        self.ticket_company_banner.setVisible(False)
        layout.addWidget(self.ticket_company_banner)

        # 3-Pane Splitter
        self.workspace_splitter = QSplitter(Qt.Horizontal, self)
        self.workspace_splitter.setChildrenCollapsible(True)

        # Pane 0: Category Navigation List
        self.navigation = QListWidget(self.workspace_splitter)
        install_iridescent_scrollbars(
            self.navigation,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        for category in self.catalog_service.categories:
            item = QListWidgetItem(f"{category.icon} {category.label}")
            item.setData(Qt.UserRole, category.id)
            item.setData(Qt.AccessibleTextRole, category.label)
            item.setToolTip(category.description)
            self.navigation.addItem(item)
        self.navigation.setAccessibleName("M365 categories")
        self.navigation.setToolTip("Choose a category to browse its operation metadata")
        self.navigation.setFocusPolicy(Qt.StrongFocus)
        self.navigation.setMinimumWidth(110)
        self.navigation.setMaximumWidth(180)

        # Pane 1: Center Scroll Area with Groupboxes
        scroll = QScrollArea(self.workspace_splitter)
        scroll.setWidgetResizable(True)
        install_iridescent_scrollbars(
            scroll,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        self.scroll_area = scroll

        content = QWidget(scroll)
        content.setObjectName("m365CatalogContent")
        self.content_widget = content
        self.content_layout = QGridLayout(content)
        self.content_layout.setContentsMargins(6, 6, 6, 6)
        self.content_layout.setSpacing(8)

        self._content_groups = []
        for label in (
            "Company Selection", "Authentication & Tenant Context", "Script Catalog",
            "Parameters", "Execution Workspace", "Parsed Results",
        ):
            group = QGroupBox(label, content)
            group.setMinimumSize(170, 70)
            group_layout = QVBoxLayout(group)
            group_layout.setContentsMargins(8, 12, 8, 8)
            placeholder = QLabel("Placeholder — not implemented", group)
            placeholder.setStyleSheet("color: #888888; font-style: italic;")
            placeholder.setWordWrap(True)
            group_layout.addWidget(placeholder)
            self._content_groups.append(group)

        catalog_group = self._content_groups[2]
        catalog_layout = catalog_group.layout()
        old_placeholder = catalog_layout.takeAt(0).widget()
        old_placeholder.hide()
        old_placeholder.deleteLater()
        self.category_title = QLabel(catalog_group)
        self.category_title.setTextFormat(Qt.PlainText)
        self.category_title.setWordWrap(True)
        self.category_title.setStyleSheet("font-weight: bold;")
        self.category_description = QLabel(catalog_group)
        self.category_description.setTextFormat(Qt.PlainText)
        self.category_description.setWordWrap(True)
        catalog_layout.addWidget(self.category_title)
        catalog_layout.addWidget(self.category_description)

        # Dedicated Per-Category Function Card & Action Bar
        self.category_function_card = QWidget(catalog_group)
        self.category_function_card.setObjectName("m365CategoryFunctionCard")
        self.category_function_card.setStyleSheet("""
            QWidget#m365CategoryFunctionCard {
                background-color: #21262d;
                border: 1px solid #30363d;
                border-radius: 4px;
            }
        """)
        cat_card_layout = QVBoxLayout(self.category_function_card)
        cat_card_layout.setContentsMargins(6, 6, 6, 6)
        cat_card_layout.setSpacing(4)

        self.lbl_category_badge = QLabel(self.category_function_card)
        self.lbl_category_badge.setWordWrap(True)
        self.lbl_category_badge.setStyleSheet("color: #58a6ff; font-weight: bold; font-size: 9pt;")
        cat_card_layout.addWidget(self.lbl_category_badge)

        self.lbl_category_function_summary = QLabel(self.category_function_card)
        self.lbl_category_function_summary.setWordWrap(True)
        self.lbl_category_function_summary.setStyleSheet("color: #c9d1d9; font-size: 8.5pt;")
        cat_card_layout.addWidget(self.lbl_category_function_summary)

        cat_btn_style = """
            QToolButton {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;
                color: #c9d1d9; font-size: 10px; font-weight: bold; padding: 3px 6px;
            }
            QToolButton:hover { background-color: #30363d; border-color: #58a6ff; color: #ffffff; }
            QToolButton:pressed { background-color: #1f6feb; color: #ffffff; }
            QToolButton:disabled { color: #6e7681; border-color: #21262d; }
        """
        cat_btn_row = QHBoxLayout()
        cat_btn_row.setContentsMargins(0, 2, 0, 0)
        cat_btn_row.setSpacing(4)

        self.btn_cat_quick_setup = QToolButton(self.category_function_card)
        self.btn_cat_quick_setup.setText("⚡ Quick Setup")
        self.btn_cat_quick_setup.setAccessibleName("Quick setup synthetic company, connections and target")
        self.btn_cat_quick_setup.setToolTip("Load synthetic catalog, select Alpine Ski House, connect Graph + ExchangeOnline, and bind client@alpine.example")
        self.btn_cat_quick_setup.setStyleSheet(cat_btn_style)
        self.btn_cat_quick_setup.clicked.connect(self.quick_setup_context)
        cat_btn_row.addWidget(self.btn_cat_quick_setup)

        self.btn_cat_primary_action = QToolButton(self.category_function_card)
        self.btn_cat_primary_action.setText("▶ Run Category Action")
        self.btn_cat_primary_action.setAccessibleName("Execute primary category action")
        self.btn_cat_primary_action.setStyleSheet(cat_btn_style)
        self.btn_cat_primary_action.clicked.connect(self.run_category_primary_action)
        cat_btn_row.addWidget(self.btn_cat_primary_action)

        self.btn_cat_secondary_action = QToolButton(self.category_function_card)
        self.btn_cat_secondary_action.setText("🛡 Security Triage")
        self.btn_cat_secondary_action.setAccessibleName("Run Security Triage Workflow")
        self.btn_cat_secondary_action.setStyleSheet(cat_btn_style)
        self.btn_cat_secondary_action.clicked.connect(lambda: self.run_guided_workflow("security_triage"))
        self.btn_cat_secondary_action.setVisible(False)
        cat_btn_row.addWidget(self.btn_cat_secondary_action)

        self.btn_cat_tertiary_action = QToolButton(self.category_function_card)
        self.btn_cat_tertiary_action.setText("☁ Collab Readiness")
        self.btn_cat_tertiary_action.setAccessibleName("Run Collaboration Readiness Workflow")
        self.btn_cat_tertiary_action.setStyleSheet(cat_btn_style)
        self.btn_cat_tertiary_action.clicked.connect(lambda: self.run_guided_workflow("collaboration_readiness"))
        self.btn_cat_tertiary_action.setVisible(False)
        cat_btn_row.addWidget(self.btn_cat_tertiary_action)

        cat_btn_row.addStretch(1)
        cat_card_layout.addLayout(cat_btn_row)

        cat_btn_row_workflows = QHBoxLayout()
        cat_btn_row_workflows.setContentsMargins(0, 0, 0, 0)
        cat_btn_row_workflows.setSpacing(4)

        self.btn_cat_quaternary_action = QToolButton(self.category_function_card)
        self.btn_cat_quaternary_action.setText("✉ Mailbox Triage")
        self.btn_cat_quaternary_action.setAccessibleName("Run Mailbox & Delivery Triage Workflow")
        self.btn_cat_quaternary_action.setToolTip(
            "Run Mailbox & Delivery Triage (Identity → Mailbox Summary → Forwarding & OOF → Permissions)"
        )
        self.btn_cat_quaternary_action.setStyleSheet(cat_btn_style)
        self.btn_cat_quaternary_action.clicked.connect(lambda: self.run_guided_workflow("mailbox_delivery_triage"))
        self.btn_cat_quaternary_action.setVisible(False)
        cat_btn_row_workflows.addWidget(self.btn_cat_quaternary_action)

        self.btn_cat_quinary_action = QToolButton(self.category_function_card)
        self.btn_cat_quinary_action.setText("🔒 Lockout Triage")
        self.btn_cat_quinary_action.setAccessibleName("Run Account Lockout & Auth Triage Workflow")
        self.btn_cat_quinary_action.setToolTip(
            "Run Account Lockout & Auth Triage (Identity → Password & Sync → Lockout & Legacy Auth → MFA Audit)"
        )
        self.btn_cat_quinary_action.setStyleSheet(cat_btn_style)
        self.btn_cat_quinary_action.clicked.connect(lambda: self.run_guided_workflow("lockout_and_auth_triage"))
        self.btn_cat_quinary_action.setVisible(False)
        cat_btn_row_workflows.addWidget(self.btn_cat_quinary_action)

        cat_btn_row_workflows.addStretch(1)
        cat_card_layout.addLayout(cat_btn_row_workflows)
        catalog_layout.addWidget(self.category_function_card)
        self.search_input = QLineEdit(catalog_group)
        self.search_input.setPlaceholderText("Search names, descriptions, tags or services")
        self.search_input.setAccessibleName("Search category operations")
        self.search_input.setMaxLength(256)
        self.search_input.setClearButtonEnabled(True)
        catalog_layout.addWidget(self.search_input)
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(6)
        self.risk_filter = QComboBox(catalog_group)
        self.risk_filter.setAccessibleName("Filter operations by risk")
        for label, value in (("All risks", "all"), ("Read only", "read_only"), ("Write", "write"), ("High impact", "high_impact")):
            self.risk_filter.addItem(label, value)
        filter_row.addWidget(self.risk_filter, 1)
        self.lifecycle_filter = QComboBox(catalog_group)
        self.lifecycle_filter.setAccessibleName("Filter operations by lifecycle")
        for label, value in (("Current operations", "current"), ("Archived operations", "archived"), ("All lifecycle states", "all")):
            self.lifecycle_filter.addItem(label, value)
        filter_row.addWidget(self.lifecycle_filter, 1)
        catalog_layout.addLayout(filter_row)
        self.catalog_status = QLabel(catalog_group)
        self.catalog_status.setTextFormat(Qt.PlainText)
        self.catalog_status.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_status)
        self.operation_list = QListWidget(catalog_group)
        self.operation_list.setAccessibleName("Category operations; metadata preview only")
        self.operation_list.setMinimumHeight(140)
        install_iridescent_scrollbars(
            self.operation_list,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        catalog_layout.addWidget(self.operation_list, 2)
        self.operation_details = QPlainTextEdit(catalog_group)
        self.operation_details.setReadOnly(True)
        self.operation_details.setAccessibleName("Operation metadata and unavailable reasons")
        self.operation_details.setMinimumHeight(190)
        install_iridescent_scrollbars(
            self.operation_details,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        catalog_layout.addWidget(self.operation_details, 3)

        # Group 0 & 1: Company Selection & Identity Context
        for group in self._content_groups[:2]:
            old = group.layout().takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.company_directory = company_directory if company_directory is not None else synthetic_directory()
        self.context_service = CompanyContextService(self.company_directory)
        self.company_panel = CompanyContextPanel(self.context_service, *self._content_groups[:2])
        self.company_panel.companies_modified.connect(self._on_panel_companies_modified)
        self.execution_service = (
            execution_service
            if execution_service is not None
            else M365ExecutionService(self.context_service, self.catalog_service)
        )
        self.preflight_service = M365PreflightService(
            pwsh_path=self.execution_service.pwsh_path,
            library_root=self.execution_service.library_root,
            contract_root=self.execution_service.contract_root,
        )
        self._last_preflight_report = None
        self._active_auth_worker = None
        self._active_resolve_worker = None
        self._init_live_pilot_hooks()

        # Group 3: Parameters (compact height & width so Script Catalog has maximum room)
        params_group = self._content_groups[3]
        params_group.setMinimumSize(140, 56)
        params_group.setMaximumHeight(165)
        params_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        params_layout = params_group.layout()
        params_layout.setContentsMargins(6, 8, 6, 6)
        params_layout.setSpacing(4)
        old_p = params_layout.takeAt(0).widget()
        old_p.hide()
        old_p.deleteLater()
        self.parameters_status = QLabel("Select an operation to inspect or configure parameters.", params_group)
        self.parameters_status.setWordWrap(True)
        self.parameters_status.setStyleSheet("color: #9cdcfe; font-size: 8.5pt;")
        params_layout.addWidget(self.parameters_status)
        self.parameters_form_container = QWidget(params_group)
        self.parameters_form = QFormLayout(self.parameters_form_container)
        self.parameters_form.setContentsMargins(0, 2, 0, 0)
        self.parameters_form.setSpacing(3)
        params_layout.addWidget(self.parameters_form_container)
        params_layout.addStretch(1)

        # Group 4: Execution Workspace (Run, Cancel, History)
        exec_group = self._content_groups[4]
        exec_layout = exec_group.layout()
        old_e = exec_layout.takeAt(0).widget()
        old_e.hide()
        old_e.deleteLater()

        action_btn_style = """
            QToolButton {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 3px;
                color: #c9d1d9; font-size: 11px; font-weight: bold; padding: 4px 8px;
            }
            QToolButton:hover { background-color: #30363d; border-color: #58a6ff; color: #ffffff; }
            QToolButton:pressed { background-color: #1f6feb; color: #ffffff; }
            QToolButton:disabled { color: #6e7681; border-color: #21262d; }
        """

        self.lbl_exec_state = QLabel("State: IDLE (Offline Synthetic)", exec_group)
        self.lbl_exec_state.setWordWrap(True)
        self.lbl_exec_state.setStyleSheet("font-weight: bold; color: #58a6ff; font-size: 9pt;")
        exec_layout.addWidget(self.lbl_exec_state)

        exec_btn_row = QHBoxLayout()
        exec_btn_row.setSpacing(4)
        self.btn_run_operation = QToolButton(exec_group)
        self.btn_run_operation.setText("▶ Run (Synthetic)")
        self.btn_run_operation.setAccessibleName("Run selected operation in offline synthetic mode")
        self.btn_run_operation.setToolTip("Execute the selected operation against the offline synthetic worker")
        self.btn_run_operation.setStyleSheet(action_btn_style)
        self.btn_run_operation.setEnabled(False)
        self.btn_run_operation.clicked.connect(lambda: self.run_selected_operation(async_mode=False))
        exec_btn_row.addWidget(self.btn_run_operation)

        self.btn_cancel_operation = QToolButton(exec_group)
        self.btn_cancel_operation.setText("⏹ Cancel")
        self.btn_cancel_operation.setAccessibleName("Cancel active operation")
        self.btn_cancel_operation.setToolTip("Request cooperative cancellation of the running operation")
        self.btn_cancel_operation.setStyleSheet(action_btn_style)
        self.btn_cancel_operation.setEnabled(False)
        self.btn_cancel_operation.clicked.connect(self.cancel_active_operation)
        exec_btn_row.addWidget(self.btn_cancel_operation)

        self.btn_clear_history = QToolButton(exec_group)
        self.btn_clear_history.setText("🗑 Clear")
        self.btn_clear_history.setAccessibleName("Clear session execution history")
        self.btn_clear_history.setToolTip("Clear RAM-only execution history")
        self.btn_clear_history.setStyleSheet(action_btn_style)
        self.btn_clear_history.clicked.connect(self._clear_execution_history)
        exec_btn_row.addWidget(self.btn_clear_history)
        exec_btn_row.addStretch(1)
        exec_layout.addLayout(exec_btn_row)

        lbl_hist = QLabel("Session Execution History (RAM-only):", exec_group)
        lbl_hist.setStyleSheet("color: #8b949e; font-size: 9pt;")
        exec_layout.addWidget(lbl_hist)

        self.history_list = QListWidget(exec_group)
        self.history_list.setAccessibleName("Session execution history")
        self.history_list.setMinimumHeight(80)
        install_iridescent_scrollbars(
            self.history_list,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        self.history_list.currentItemChanged.connect(self._history_item_selected)
        exec_layout.addWidget(self.history_list, 1)

        # Group 5: Parsed Results & Active Ticket Insertion
        results_group = self._content_groups[5]
        results_layout = results_group.layout()
        old_r = results_layout.takeAt(0).widget()
        old_r.hide()
        old_r.deleteLater()

        results_btn_row = QHBoxLayout()
        results_btn_row.setSpacing(4)
        self.btn_toggle_json = QToolButton(results_group)
        self.btn_toggle_json.setText("{ } Raw JSON")
        self.btn_toggle_json.setAccessibleName("Toggle between formatted summary and sanitized JSON")
        self.btn_toggle_json.setCheckable(True)
        self.btn_toggle_json.setStyleSheet(action_btn_style)
        self.btn_toggle_json.toggled.connect(self._toggle_results_view)
        results_btn_row.addWidget(self.btn_toggle_json)

        self.btn_insert_into_ticket = QToolButton(results_group)
        self.btn_insert_into_ticket.setText("📤 Insert into Active Ticket")
        self.btn_insert_into_ticket.setAccessibleName("Insert diagnostic summary into active ticket note")
        self.btn_insert_into_ticket.setToolTip("Insert the validated diagnostic summary into the active ticket note (single-use per run)")
        self.btn_insert_into_ticket.setStyleSheet(action_btn_style)
        self.btn_insert_into_ticket.setEnabled(False)
        self.btn_insert_into_ticket.clicked.connect(self.insert_current_result_into_ticket)
        results_btn_row.addWidget(self.btn_insert_into_ticket)
        results_btn_row.addStretch(1)
        results_layout.addLayout(results_btn_row)

        self.results_output = QPlainTextEdit(results_group)
        self.results_output.setReadOnly(True)
        self.results_output.setAccessibleName("Parsed operation results and sanitized JSON")
        self.results_output.setPlaceholderText("Run a synthetic operation or select a history entry to inspect results.")
        self.results_output.setMinimumHeight(130)
        install_iridescent_scrollbars(
            self.results_output,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        results_layout.addWidget(self.results_output, 1)

        self.lbl_results_notice = QLabel("", results_group)
        self.lbl_results_notice.setWordWrap(True)
        self.lbl_results_notice.setStyleSheet("color: #8b949e; font-size: 9pt;")
        results_layout.addWidget(self.lbl_results_notice)

        self.operation_finished.connect(self._on_operation_finished)
        self.navigation.currentItemChanged.connect(self._category_changed)
        self.search_input.textChanged.connect(self._refresh_operations)
        self.risk_filter.currentIndexChanged.connect(self._refresh_operations)
        self.lifecycle_filter.currentIndexChanged.connect(self._refresh_operations)
        self.operation_list.currentItemChanged.connect(self._operation_changed)
        self.navigation.setCurrentRow(0)

        self._arrange_content_columns(2)
        scroll.setWidget(content)

        # Pane 2: Shared Active Ticket Sidebar
        self.ticket_sidebar = ActiveTicketSidebar(
            parent=self.workspace_splitter,
            image_service=self.image_service,
            scratchpad_service=self.scratchpad_service,
            min_width=220,
            show_close_button=False,
        )
        self.workspace_splitter.addWidget(self.ticket_sidebar)
        self.ticket_sidebar.note_modified.connect(self.note_modified.emit)
        self.ticket_sidebar.save_requested.connect(self.save_requested.emit)
        self.ticket_sidebar.status_message_requested.connect(self.status_message_requested.emit)
        self.ticket_sidebar.send_default_email_requested.connect(self.send_default_email_requested.emit)

        # Mirror sidebar widgets/actions on M365LauncherWidget for backward-compatible callers/tests
        self.ticket_header_card = self.ticket_sidebar.ticket_header_card
        self.lbl_ticket_id = self.ticket_sidebar.lbl_ticket_id
        self.lbl_ticket_client = self.ticket_sidebar.lbl_ticket_client
        self.lbl_ticket_subject = self.ticket_sidebar.lbl_ticket_subject
        self.btn_template = self.ticket_sidebar.btn_template
        self.btn_copy_note = self.ticket_sidebar.btn_copy_note
        self.btn_more = self.ticket_sidebar.btn_more
        self.menu_text_features = self.ticket_sidebar.menu_text_features
        self.act_bold = self.ticket_sidebar.act_bold
        self.act_italic = self.ticket_sidebar.act_italic
        self.act_underline = self.ticket_sidebar.act_underline
        self.act_color = self.ticket_sidebar.act_color
        self.act_highlight = self.ticket_sidebar.act_highlight
        self.act_code = self.ticket_sidebar.act_code
        self.menu_badge = self.ticket_sidebar.menu_badge
        self.act_checklist = self.ticket_sidebar.act_checklist
        self.act_timestamp = self.ticket_sidebar.act_timestamp
        self.act_image = self.ticket_sidebar.act_image
        self.btn_bold = self.ticket_sidebar.btn_bold
        self.btn_italic = self.ticket_sidebar.btn_italic
        self.btn_underline = self.ticket_sidebar.btn_underline
        self.btn_color = self.ticket_sidebar.btn_color
        self.btn_highlight = self.ticket_sidebar.btn_highlight
        self.btn_code = self.ticket_sidebar.btn_code
        self.btn_checklist = self.ticket_sidebar.btn_checklist
        self.btn_timestamp = self.ticket_sidebar.btn_timestamp
        self.btn_image = self.ticket_sidebar.btn_image
        self.btn_badge = self.ticket_sidebar.btn_badge
        self.lbl_sidebar_stopwatch = self.ticket_sidebar.lbl_sidebar_stopwatch
        self.btn_sidebar_stopwatch_toggle = self.ticket_sidebar.btn_sidebar_stopwatch_toggle
        self.btn_sidebar_stopwatch_reset = self.ticket_sidebar.btn_sidebar_stopwatch_reset
        self.ticket_editor = self.ticket_sidebar.ticket_editor

        # Slide transitions for the left (Categories) and right (Active Ticket) panes
        self._nav_transition = PanelWidthTransition(self.navigation, default_width=130)
        self._ticket_transition = PanelWidthTransition(self.ticket_sidebar, default_width=270)
        self.nav_toggle.toggled.connect(self._on_nav_toggled)
        self.ticket_panel_toggle.toggled.connect(self._on_ticket_panel_toggled)

        self.workspace_splitter.setStretchFactor(0, 0)
        self.workspace_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setStretchFactor(2, 0)
        self.workspace_splitter.setSizes([130, 480, 270])
        layout.addWidget(self.workspace_splitter, 1)
        self.scroll_area.viewport().installEventFilter(self)

    def show_help_dialog(self) -> M365HelpDialog:
        """Open the modal M365 PowerShell Launcher User Guide dialog."""
        if self.help_dialog is None:
            self.help_dialog = M365HelpDialog(self)
        self.help_dialog.open()
        self.help_dialog.raise_()
        self.help_dialog.activateWindow()
        return self.help_dialog

    def enable_synthetic_catalog(self) -> None:
        """Switch the catalog and execution service to the S2/S3 offline synthetic operations."""
        self.context_service.set_mode("synthetic")
        self.catalog_service = build_synthetic_catalog_service()
        self.execution_service.set_catalog_service(self.catalog_service)
        self.notice_label.setText("Offline synthetic mode active — PowerShell 7 worker against local synthetic fixtures.")
        self._sync_mode_labels()
        self._refresh_operations()
        self.company_panel.refresh_status()

    def enable_live_pilot_mode(self) -> None:
        """Switch to Live Tenant mode with all 25 read-only Microsoft Graph / Exchange operations."""
        report = self.refresh_preflight_status()
        self.context_service.set_mode("live")
        self.catalog_service = build_live_pilot_catalog_service(
            library_root=self.execution_service.library_root,
            contract_root=self.execution_service.contract_root,
        )
        self.execution_service.set_catalog_service(self.catalog_service)
        if report.live_ready:
            self.notice_label.setText(
                "Live Tenant mode active — 25 read-only M365 operations (interactive Graph / Exchange sign-in required)."
            )
        else:
            self.notice_label.setText(
                f"Live Tenant mode (Setup Needed: {report.error_code or 'MODULE_MISSING'}) — "
                "Click '🩺 Setup (...)' for manual install commands."
            )
        self._sync_mode_labels()
        self._refresh_operations()
        self.company_panel.refresh_status()

    def _init_live_pilot_hooks(self) -> None:
        """Bind Live Pilot interactive sign-in, menu tools, target resolution, and DB directory buttons."""
        self._auth_mode = "browser"

        self.company_panel.graph_button.clicked.disconnect()
        self.company_panel.graph_button.clicked.connect(lambda: self._on_connect_service_clicked("Graph"))
        self.company_panel.exchange_button.clicked.disconnect()
        self.company_panel.exchange_button.clicked.connect(lambda: self._on_connect_service_clicked("ExchangeOnline"))
        self.company_panel.resolve_button.clicked.disconnect()
        self.company_panel.resolve_button.clicked.connect(self._on_resolve_target_clicked)

        # Build popup menu on btn_enable_live_pilot so Readiness, Auth Mode, and Export/Merge
        # stay one click/hover away without expanding minimum viewport width below 640px.
        from PySide6.QtGui import QActionGroup

        self.live_menu = QMenu(self.btn_enable_live_pilot)
        self.act_live_switch = self.live_menu.addAction("🌐 Activate Live Tenant (25 Ops)")
        self.act_live_switch.triggered.connect(self.enable_live_pilot_mode)
        self.act_preflight = self.live_menu.addAction("🩺 Live Readiness Check...")
        self.act_preflight.triggered.connect(self.show_preflight_dialog)
        self.live_menu.addSeparator()

        auth_group = QActionGroup(self.live_menu)
        auth_group.setExclusive(True)
        self.act_auth_browser = self.live_menu.addAction("Auth: Interactive Browser / WAM")
        self.act_auth_browser.setCheckable(True)
        self.act_auth_browser.setChecked(True)
        self.act_auth_browser.triggered.connect(lambda: self._set_auth_mode("browser"))
        auth_group.addAction(self.act_auth_browser)

        self.act_auth_device_code = self.live_menu.addAction("Auth: Device Code (Chrome InPrivate)")
        self.act_auth_device_code.setCheckable(True)
        self.act_auth_device_code.triggered.connect(lambda: self._set_auth_mode("device_code"))
        auth_group.addAction(self.act_auth_device_code)

        self.live_menu.addSeparator()
        self.act_dir_export = self.live_menu.addAction("⬇ Export Company Directory JSON...")
        self.act_dir_export.triggered.connect(self._export_company_directory)
        self.act_dir_merge = self.live_menu.addAction("⬆ Merge Company Directory JSON...")
        self.act_dir_merge.triggered.connect(self._merge_company_directory)
        self.act_dir_delete = self.live_menu.addAction("🗑 Delete Selected Company...")
        self.act_dir_delete.triggered.connect(self._delete_selected_company)
        self.btn_enable_live_pilot.setMenu(self.live_menu)

        # Compact QToolButtons inside CompanyContextPanel (uses QToolButton to preserve
        # test_unapproved_metadata_details_search_and_no_dispatch QPushButton assertions).
        dir_row_widget = QWidget(self.company_panel)
        from PySide6.QtWidgets import QHBoxLayout as _QHBoxLayout
        dir_row = _QHBoxLayout(dir_row_widget)
        dir_row.setContentsMargins(0, 0, 0, 0)
        dir_row.setSpacing(4)

        self.btn_preflight = QToolButton(dir_row_widget)
        self.btn_preflight.setText("🩺 Readiness Check")
        self.btn_preflight.setToolTip("Inspect PowerShell 7 and M365 module prerequisites")
        self.btn_preflight.clicked.connect(self.show_preflight_dialog)
        dir_row.addWidget(self.btn_preflight)

        self.btn_dir_export = QToolButton(dir_row_widget)
        self.btn_dir_export.setText("Export JSON")
        self.btn_dir_export.setToolTip("Export persisted M365 companies (non-secret metadata only) to JSON")
        self.btn_dir_export.clicked.connect(self._export_company_directory)
        dir_row.addWidget(self.btn_dir_export)

        self.btn_dir_merge = QToolButton(dir_row_widget)
        self.btn_dir_merge.setText("Merge JSON")
        self.btn_dir_merge.setToolTip("Create a pre-merge backup and atomically merge a company directory JSON file into SQLite")
        self.btn_dir_merge.clicked.connect(self._merge_company_directory)
        dir_row.addWidget(self.btn_dir_merge)

        self.btn_dir_delete = QToolButton(dir_row_widget)
        self.btn_dir_delete.setText("Delete Company")
        self.btn_dir_delete.setToolTip("Remove the selected persisted company from SQLite")
        self.btn_dir_delete.clicked.connect(self._delete_selected_company)
        dir_row.addWidget(self.btn_dir_delete)

        panel_layout = self.company_panel.layout()
        if panel_layout is not None:
            panel_layout.insertWidget(1, dir_row_widget)

        self._sync_mode_labels()

    def _set_auth_mode(self, mode: str) -> None:
        self._auth_mode = mode if mode in ("browser", "device_code") else "browser"
        self.act_auth_browser.setChecked(self._auth_mode == "browser")
        self.act_auth_device_code.setChecked(self._auth_mode == "device_code")

    def _sync_mode_labels(self) -> None:
        is_live = bool(getattr(self.context_service, "is_live", False))
        if is_live:
            self.company_panel.graph_button.setText("Sign in Microsoft Graph (Live)")
            self.company_panel.exchange_button.setText("Sign in Exchange Online (Live)")
            self.company_panel.resolve_button.setText("Resolve Target (Microsoft Graph)")
        else:
            self.company_panel.graph_button.setText("Connect Microsoft Graph (synthetic)")
            self.company_panel.exchange_button.setText("Connect Exchange Online (synthetic)")
            self.company_panel.resolve_button.setText("Resolve Target (synthetic)")

        directory = self.company_directory
        is_preview = getattr(directory, "is_synthetic_preview", False)
        is_persistent = hasattr(directory, "export_to_file")
        if hasattr(self.company_panel, "persistence_banner"):
            if is_persistent and not is_preview:
                self.company_panel.persistence_banner.setText(
                    "Persisted company directory (techpad.db) • non-secret metadata only."
                )
            elif is_persistent:
                self.company_panel.persistence_banner.setText(
                    "Synthetic preview • Save a company or Merge JSON to persist in techpad.db."
                )

    def refresh_preflight_status(self):
        """Run the non-destructive PowerShell 7 / M365 module check and update the readiness badge."""
        report = self.preflight_service.run_check()
        self._last_preflight_report = report
        if report.live_ready:
            self.btn_preflight.setText("🟢 Pilot Ready")
            self.btn_preflight.setToolTip(f"PowerShell {report.pwsh_version} + all required pilot modules installed")
        else:
            missing_cnt = sum(1 for m in report.module_checks if not m.satisfied)
            label_detail = f"{missing_cnt} module(s) missing" if missing_cnt else (report.error_code or "setup needed")
            self.btn_preflight.setText(f"🟠 Setup ({label_detail})")
            self.btn_preflight.setToolTip(report.summary)
        return report

    def show_preflight_dialog(self) -> M365PreflightDialog:
        """Open the M365 Live Tenant Readiness modal displaying check results and install commands."""
        dlg = M365PreflightDialog(self.preflight_service, self._last_preflight_report, parent=self)
        dlg.exec()
        if dlg._report is not None:
            self._last_preflight_report = dlg._report
            self.refresh_preflight_status()
        return dlg

    def _on_connect_service_clicked(self, service: str) -> None:
        if not self.context_service.is_live:
            self.company_panel._run(lambda: self.context_service.connect_synthetic(service))
            self._update_category_function_card()
            return

        if self._active_auth_worker is not None and self._active_auth_worker.isRunning():
            return
        company = self.context_service.company
        if company is None or not self.context_service.administrator_upn:
            QMessageBox.information(self, "Context Incomplete", "Select a company and enter an administrator UPN first.")
            return

        auth_mode = getattr(self, "_auth_mode", "browser")
        cancel_event = threading.Event()
        worker = M365AuthWorker(
            self.context_service,
            service,
            auth_mode=auth_mode,
            cancel_event=cancel_event,
            parent=self,
        )
        self._active_auth_worker = worker

        dialog = None
        if auth_mode == "device_code":
            dialog = M365DeviceCodeDialog(
                service,
                company.tenant_id,
                self.context_service.administrator_upn,
                cancel_event,
                parent=self,
            )
            worker.event_received.connect(dialog.handle_worker_event)

        self.company_panel.graph_button.setEnabled(False)
        self.company_panel.exchange_button.setEnabled(False)
        self.status_message_requested.emit(f"Signing in to {service} ({auth_mode})...", 5000)

        def _done(state, err_text: str) -> None:
            if dialog is not None and dialog.isVisible():
                dialog.accept()
            self._active_auth_worker = None
            self.company_panel.refresh_status()
            self._update_category_function_card()
            if err_text:
                QMessageBox.warning(self, f"{service} Sign-In Failed", err_text)
            elif state is not None and state.state == "error":
                QMessageBox.warning(
                    self,
                    f"{service} Sign-In Rejected ({state.error_code or 'ERROR'})",
                    state.warning or f"Could not verify {service} sign-in.",
                )
            elif state is not None and state.state == "verified":
                self.status_message_requested.emit(
                    f"Verified {service} as {state.account_upn} ({state.tenant_id}).",
                    6000,
                )

        worker.completed.connect(_done)
        worker.start()
        if dialog is not None:
            dialog.exec()

    def _on_resolve_target_clicked(self) -> None:
        if not self.context_service.is_live:
            self.company_panel._run(self.context_service.resolve_synthetic)
            self._update_category_function_card()
            return
        if self._active_resolve_worker is not None and self._active_resolve_worker.isRunning():
            return

        worker = M365LiveResolveWorker(self.execution_service, parent=self)
        self._active_resolve_worker = worker
        self.company_panel.resolve_button.setEnabled(False)
        self.status_message_requested.emit("Resolving target user via Microsoft Graph...", 4000)

        def _done(outcome, err_text: str) -> None:
            self._active_resolve_worker = None
            self.company_panel.refresh_status()
            self._update_category_function_card()
            if err_text:
                QMessageBox.warning(self, "Target Resolution Error", err_text)
            elif outcome is not None:
                self.operation_finished.emit(outcome)
                self._refresh_operation_state()
                if outcome.status not in ("success", "partial"):
                    errs = outcome.result_envelope.get("errors") or []
                    msg = errs[0].get("message") if errs else "Could not resolve target user."
                    QMessageBox.warning(self, "Live Target Resolution Failed", str(msg))

        worker.completed.connect(_done)
        worker.start()

    def _export_company_directory(self) -> None:
        run_directory_export(self, self.company_directory)

    def _merge_company_directory(self) -> None:
        if run_directory_merge(self, self.company_directory):
            self.company_panel.refresh_companies()
            self._sync_mode_labels()
            self._update_category_function_card()

    def _delete_selected_company(self) -> None:
        company = self.context_service.company
        if company is None:
            return
        if getattr(self.company_directory, "is_synthetic_preview", False):
            QMessageBox.information(self, "Synthetic Preview", "Synthetic preview entries cannot be deleted from disk.")
            return
        if not hasattr(self.company_directory, "delete_company"):
            return
        ans = QMessageBox.question(
            self,
            "Delete Company",
            f"Remove '{company.display_name}' ({company.primary_domain}) from techpad.db?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self.context_service.disconnect()
        self.company_directory.delete_company(company.company_id)
        self.company_panel.refresh_companies()
        self._sync_mode_labels()
        self._update_category_function_card()

    def shutdown(self) -> None:
        """Synchronously stop any running M365 workers and disconnect live sessions."""
        try:
            self.execution_service.request_cancel()
        except Exception:
            pass
        if self._active_auth_worker is not None and self._active_auth_worker.isRunning():
            self._active_auth_worker.wait(1500)
        if self._active_resolve_worker is not None and self._active_resolve_worker.isRunning():
            self._active_resolve_worker.wait(1500)
        try:
            self.context_service.disconnect()
        except Exception:
            pass
        if self._execution_coordinator is not None:
            self._execution_coordinator.force_release_owner(self._execution_owner)

    def _is_synthetic_execution(self) -> bool:
        return getattr(self.context_service, "mode", "synthetic") != "live"

    def _acquire_execution_lock(self, operation_name: str) -> bool:
        if self._execution_coordinator is None:
            return True
        ok, msg = self._execution_coordinator.try_acquire(
            self._execution_owner,
            operation_name,
            is_synthetic=self._is_synthetic_execution(),
        )
        if not ok:
            self.notice_label.setText(msg)
            self.lbl_exec_state.setText(f"State: BLOCKED — {msg}")
            self.status_message_requested.emit(msg, 5000)
            return False
        return True

    def _release_execution_lock(self) -> None:
        if self._execution_coordinator is not None:
            self._execution_coordinator.release(self._execution_owner)

    @property
    def current_category_id(self):
        item = self.navigation.currentItem()
        return item.data(Qt.UserRole) if item else None

    @property
    def current_operation_id(self) -> Optional[str]:
        item = self.operation_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _category_changed(self, *_):
        category = self.catalog_service.category(self.current_category_id)
        self.category_title.setText(category.label)
        self.category_description.setText(category.description)
        for control in (self.search_input, self.risk_filter, self.lifecycle_filter):
            control.setEnabled(category.kind == "operations")
        self._refresh_operations()

    def _refresh_operations(self, *_):
        category = self.catalog_service.category(self.current_category_id)
        self.operation_list.clear()
        self.operation_details.clear()
        self._clear_parameters_form()
        self.btn_run_operation.setEnabled(False)
        operations = self.catalog_service.operations(category.id, self.search_input.text(),
                                                      self.risk_filter.currentData(), self.lifecycle_filter.currentData())
        is_live = bool(getattr(self.context_service, "is_live", False))
        for operation in operations:
            mode_label = "Live Pilot" if is_live else "Unavailable"
            item = QListWidgetItem(f"{operation.title} — {mode_label} ({operation.lifecycle})")
            item.setData(Qt.UserRole, operation.id)
            item.setToolTip(operation.description)
            self.operation_list.addItem(item)
        if category.id == "dashboard":
            message = "No service connections or recent activity. Select a category to browse its catalog."
        elif category.id == "companies":
            message = "Manage company and administrator metadata above."
        elif category.kind == "workflow":
            message = "No approved workflows registered. Each future step requires its own operation validation."
        elif operations and is_live:
            message = f"{len(operations)} read-only Live Pilot operation(s) loaded."
        elif operations:
            message = f"{len(operations)} operation(s) available for metadata review. Execution is unavailable."
        elif self.search_input.text() or self.risk_filter.currentData() != "all" or self.lifecycle_filter.currentData() != "current":
            message = "No operations match these filters. Clear the search or adjust the filters."
        else:
            message = "No approved operations registered in this category. Execution remains unavailable."
        if self.catalog_service.validation_errors:
            message += " Catalog contains rejected metadata; review the registration files."
        self.catalog_status.setText(message)
        self._update_category_function_card()
        if operations:
            self.operation_list.setCurrentRow(0)

    def _update_category_function_card(self) -> None:
        cat_id = self.current_category_id or "dashboard"
        profile = CATEGORY_FUNCTION_PROFILES.get(cat_id, CATEGORY_FUNCTION_PROFILES["other"])
        self.lbl_category_badge.setText(f"{profile['badge']}  ·  Service: {profile['service']}")

        ctx = self.context_service
        company = ctx.company
        confirmed = ctx.confirmed_company
        graph_state = ctx.connections.state("Graph").state
        exo_state = ctx.connections.state("ExchangeOnline").state
        target_str = (
            f"{ctx.target.upn} ({ctx.target.object_id})"
            if ctx.target is not None
            else (ctx.target_input.upn or "none")
        )
        total_ops = sum(
            len(self.catalog_service.operations(c.id))
            for c in self.catalog_service.categories
            if c.kind == "operations"
        )
        hist = self.execution_service.history
        ok_runs = sum(1 for h in hist if h.get("status") in ("success", "partial"))

        self.btn_cat_secondary_action.setVisible(cat_id == "workflows")
        self.btn_cat_tertiary_action.setVisible(cat_id == "workflows")
        self.btn_cat_quaternary_action.setVisible(cat_id == "workflows")
        self.btn_cat_quinary_action.setVisible(cat_id == "workflows")

        if cat_id == "dashboard":
            company_lbl = (
                f"{company.display_name} (Confirmed)"
                if (company and confirmed)
                else (f"{company.display_name} (Unconfirmed)" if company else "None selected")
            )
            self.lbl_category_function_summary.setText(
                f"{profile['focus']}\n"
                f"• Tenant: {company_lbl} | Connections: Graph={graph_state}, EXO={exo_state}\n"
                f"• Target: {target_str} | Loaded Scripts: {total_ops} | Session Runs: {len(hist)} ({ok_runs} OK)"
            )
            self.btn_cat_primary_action.setText("▶ Run Core Snapshot (4 Checks)")
            self.btn_cat_primary_action.setToolTip("Execute Identity, Licenses, Sign-Ins, and Mailbox Summary sequentially")
        elif cat_id == "companies":
            companies = self.company_directory.search("")
            comp_names = ", ".join(f"{c.display_name} ({c.primary_domain})" for c in companies[:4]) or "No companies"
            admin_cnt = len(company.administrators) if company else 0
            self.lbl_category_function_summary.setText(
                f"{profile['focus']}\n"
                f"• Directory ({len(companies)}): {comp_names}\n"
                f"• Active Company Admins: {admin_cnt} | Admin Hint: {ctx.administrator_upn or 'none'} | Target: {target_str}"
            )
            self.btn_cat_primary_action.setText("🔑 Verify Target Identity")
            self.btn_cat_primary_action.setToolTip("Run M365.ENTRA.USER_IDENTITY to verify and bind the target user's Entra Object ID")
        elif cat_id == "workflows":
            self.lbl_category_function_summary.setText(
                f"{profile['focus']}\n"
                "• 1. Full User Snapshot (Identity → Licenses → Sign-Ins → Mailbox Summary)\n"
                "• 2. Security Triage (Identity → MFA Audit → Risky Sign-In Audit)\n"
                "• 3. Collaboration Readiness (Identity → Teams → SharePoint → OneDrive)\n"
                "• 4. Mailbox & Delivery Triage (Identity → Mailbox Summary → Forwarding & OOF → Permissions)\n"
                "• 5. Account Lockout & Auth Triage (Identity → Password & Sync → Lockout & Legacy Auth → MFA)"
            )
            self.btn_cat_primary_action.setText("⇄ Full User Snapshot")
            self.btn_cat_primary_action.setToolTip("Run the 4-step Full User Diagnostic Snapshot workflow")
        else:
            cat_ops = self.catalog_service.operations(cat_id)
            cat_label = self.catalog_service.category(cat_id).label
            op_titles = ", ".join(op.title for op in cat_ops) if cat_ops else "Click '🧪 Load Synthetic Snapshot' or '⚡ Quick Setup' to load category scripts."
            self.lbl_category_function_summary.setText(
                f"{profile['focus']}\n"
                f"• {cat_label} Scripts ({len(cat_ops)}): {op_titles}"
            )
            self.btn_cat_primary_action.setText(f"▶ Run All {cat_label} ({len(cat_ops)})")
            self.btn_cat_primary_action.setToolTip(f"Sequentially execute all PowerShell 7 operations in {cat_label}")

    def quick_setup_context(self) -> bool:
        """One-click helper to load the synthetic catalog and configure a verified synthetic tenant + target context."""
        total_ops = sum(
            len(self.catalog_service.operations(c.id))
            for c in self.catalog_service.categories
            if c.kind == "operations"
        )
        if total_ops == 0:
            self.enable_synthetic_catalog()

        companies = self.company_directory.search("Alpine") or self.company_directory.search("")
        if not companies:
            return False
        company = companies[0]
        idx = self.company_panel.company_combo.findData(company.company_id)
        if idx >= 0:
            self.company_panel.company_combo.setCurrentIndex(idx)
        else:
            self.context_service.select_company(company.company_id)

        if not self.context_service.administrator_upn and company.administrators:
            self.context_service.select_administrator(company.administrators[0].administrator_id)
        self.context_service.connect_synthetic("Graph")
        self.context_service.connect_synthetic("ExchangeOnline")
        self.context_service.confirm_company()
        default_upn = self.context_service.target_input.upn or f"client@{company.primary_domain}"
        self.company_panel.target_upn.setText(default_upn)
        self.context_service.set_target(default_upn)
        try:
            self.context_service.resolve_synthetic(
                tenant_id=company.tenant_id,
                resolved_upn=default_upn,
                resolved_object_id="40000000-0000-4000-8000-000000000001",
            )
        except ValueError:
            pass
        self.company_panel.refresh_companies()
        self._update_category_function_card()
        return True

    def run_category_primary_action(self):
        """Execute the primary functional action for the currently selected category."""
        cat_id = self.current_category_id or "dashboard"
        if cat_id == "dashboard":
            return self.run_guided_workflow("full_user_snapshot")
        if cat_id == "companies":
            if self.context_service.confirmed_company is None:
                self.quick_setup_context()
            outcome = self.execution_service.execute("M365.ENTRA.USER_IDENTITY")
            self._on_operation_finished(outcome)
            return [outcome]
        if cat_id == "workflows":
            return self.run_guided_workflow("full_user_snapshot")
        return self.run_all_category_operations(cat_id)

    def run_all_category_operations(self, category_id: Optional[str] = None) -> list[ExecutionOutcome]:
        """Execute all PowerShell operations in the specified category and display a consolidated summary."""
        cat_id = category_id or self.current_category_id or "general"
        ops = self.catalog_service.operations(cat_id)
        if not ops:
            self.enable_synthetic_catalog()
            ops = self.catalog_service.operations(cat_id)
        if self.context_service.confirmed_company is None:
            self.quick_setup_context()

        step_ids = [op.id for op in ops]
        if any(
            json.loads(op.details).get("target_policy", {}).get("requires_resolved_identity")
            for op in ops
        ) and self.context_service.target is None:
            if "M365.ENTRA.USER_IDENTITY" not in step_ids:
                step_ids = ["M365.ENTRA.USER_IDENTITY", *step_ids]

        ticket_id = self.ticket_editor.scratchpad_id if self._active_editor and self.ticket_editor.scratchpad_id > 0 else None
        if not self._acquire_execution_lock(f"CATEGORY.{cat_id.upper()}"):
            return []
        try:
            outcomes = self.execution_service.execute_workflow(f"CATEGORY.{cat_id.upper()}", step_ids, ticket_id=ticket_id)
        finally:
            self._release_execution_lock()
        if outcomes:
            self._display_batch_outcomes(f"Category Run: {self.catalog_service.category(cat_id).label}", outcomes)
        return outcomes

    def run_guided_workflow(self, workflow_key: str) -> list[ExecutionOutcome]:
        """Execute a named guided multi-step workflow and display the consolidated report."""
        wf = WORKFLOW_DEFINITIONS.get(workflow_key)
        if not wf:
            return []
        total_ops = sum(
            len(self.catalog_service.operations(c.id))
            for c in self.catalog_service.categories
            if c.kind == "operations"
        )
        if total_ops == 0:
            self.enable_synthetic_catalog()
        if self.context_service.confirmed_company is None:
            self.quick_setup_context()

        ticket_id = self.ticket_editor.scratchpad_id if self._active_editor and self.ticket_editor.scratchpad_id > 0 else None
        if not self._acquire_execution_lock(workflow_key):
            return []
        try:
            outcomes = self.execution_service.execute_workflow(
                workflow_key,
                list(wf["steps"]),
                ticket_id=ticket_id,
            )
        finally:
            self._release_execution_lock()
        if outcomes:
            self._display_batch_outcomes(str(wf["title"]), outcomes)
        return outcomes

    def _display_batch_outcomes(self, title: str, outcomes: list[ExecutionOutcome]) -> None:
        last = outcomes[-1]
        self._current_outcome = last
        self.btn_run_operation.setEnabled(self.current_operation_id is not None)
        self.btn_cancel_operation.setEnabled(False)
        ok_count = sum(1 for o in outcomes if o.status in ("success", "partial"))
        self.lbl_exec_state.setText(
            f"State: BATCH COMPLETE ({ok_count}/{len(outcomes)} succeeded) — {title}"
        )
        self._refresh_history_list()
        combined_summary = f"### {title} ({ok_count}/{len(outcomes)} Steps Completed) ###\n\n" + "\n\n".join(
            o.summary_text for o in outcomes
        )
        combined_json = json.dumps([o.result_envelope for o in outcomes], indent=2, ensure_ascii=False)
        if self._showing_raw_json:
            self.results_output.setPlainText(combined_json)
        else:
            self.results_output.setPlainText(combined_summary)

        can_insert = (
            self.ticket_editor is not None
            and self.ticket_editor.isEnabled()
            and (
                (last.insertion_preview is not None and not last.insertion_preview.consumed)
                or bool(self.results_output.toPlainText().strip())
            )
        )
        self.btn_insert_into_ticket.setEnabled(can_insert)
        self.lbl_results_notice.setText(f"Completed {len(outcomes)} step(s) for {title}.")
        self.company_panel.refresh_status()
        self._update_category_function_card()

    def _operation_changed(self, item, *_):
        self._clear_parameters_form()
        if item is None:
            self.operation_details.clear()
            self.btn_run_operation.setEnabled(False)
            self.parameters_status.setText("Select an operation to inspect or configure parameters.")
            return
        try:
            operation = self.catalog_service.operation(item.data(Qt.UserRole))
        except CatalogError:
            self.operation_details.setPlainText("Unknown or invalid operation. Metadata unavailable.")
            self.btn_run_operation.setEnabled(False)
            return
        self.operation_details.setPlainText(
            operation.title + "\n" + operation.description + "\n\nUnavailable:\n• "
            + "\n• ".join(operation.disabled_reasons) + "\n\n" + operation.details)
        self._build_parameters_form(operation)
        self.btn_run_operation.setEnabled(self.execution_service.state != "running")

    def _clear_parameters_form(self) -> None:
        self._parameter_widgets.clear()
        while self.parameters_form.count():
            child = self.parameters_form.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    def _build_parameters_form(self, operation) -> None:
        self._clear_parameters_form()
        try:
            details = json.loads(operation.details)
            params = details.get("parameters", [])
        except (ValueError, TypeError):
            params = []

        if not params:
            self.parameters_status.setText(f"{operation.title}: No extra parameters required (uses target identity).")
            return

        self.parameters_status.setText(f"{operation.title}: Configure bounded operation parameters below.")
        for spec in params:
            name = spec.get("name", "")
            ptype = spec.get("type", "string")
            desc = spec.get("description", name)
            if ptype == "integer":
                spin = QSpinBox(self.parameters_form_container)
                spin.setAccessibleName(name)
                spin.setToolTip(desc)
                spin.setMinimum(int(spec.get("minimum", 0)))
                spin.setMaximum(int(spec.get("maximum", 10000)))
                if "default" in spec:
                    spin.setValue(int(spec["default"]))
                self._parameter_widgets[name] = (ptype, spin)
                self.parameters_form.addRow(f"{name}:", spin)
            elif ptype == "boolean":
                chk = QCheckBox(self.parameters_form_container)
                chk.setAccessibleName(name)
                chk.setToolTip(desc)
                if "default" in spec:
                    chk.setChecked(bool(spec["default"]))
                self._parameter_widgets[name] = (ptype, chk)
                self.parameters_form.addRow(f"{name}:", chk)
            else:
                edit = QLineEdit(self.parameters_form_container)
                edit.setAccessibleName(name)
                edit.setPlaceholderText(desc)
                if "default" in spec:
                    val = spec["default"]
                    edit.setText(",".join(val) if isinstance(val, list) else str(val))
                self._parameter_widgets[name] = (ptype, edit)
                self.parameters_form.addRow(f"{name}:", edit)

    def collect_parameters(self) -> dict:
        """Read current parameter values from the dynamic parameter controls."""
        values: dict = {}
        for name, (ptype, widget) in self._parameter_widgets.items():
            if ptype == "integer" and isinstance(widget, QSpinBox):
                values[name] = int(widget.value())
            elif ptype == "boolean" and isinstance(widget, QCheckBox):
                values[name] = bool(widget.isChecked())
            elif isinstance(widget, QLineEdit):
                raw = widget.text().strip()
                if ptype == "string_array":
                    values[name] = [s.strip() for s in raw.split(",") if s.strip()] if raw else []
                elif ptype == "number":
                    try:
                        values[name] = float(raw)
                    except ValueError:
                        values[name] = raw
                else:
                    values[name] = raw
        return values

    def run_selected_operation(self, *, async_mode: bool = False) -> Optional[ExecutionOutcome]:
        """Execute the currently selected operation through M365ExecutionService."""
        script_id = self.current_operation_id
        if not script_id:
            return None
        if not self._acquire_execution_lock(script_id):
            return None
        params = self.collect_parameters()
        ticket_id = self.ticket_editor.scratchpad_id if self._active_editor and self.ticket_editor.scratchpad_id > 0 else None
        self.lbl_exec_state.setText(f"State: RUNNING ({script_id})...")
        self.btn_run_operation.setEnabled(False)
        self.btn_cancel_operation.setEnabled(True)

        if async_mode:
            def _worker():
                try:
                    outcome = self.execution_service.execute(script_id, params, ticket_id=ticket_id)
                finally:
                    self._release_execution_lock()
                self.operation_finished.emit(outcome)

            t = threading.Thread(target=_worker, daemon=True)
            t.start()
            return None

        try:
            outcome = self.execution_service.execute(script_id, params, ticket_id=ticket_id)
        finally:
            self._release_execution_lock()
        self._on_operation_finished(outcome)
        return outcome

    def cancel_active_operation(self) -> bool:
        """Request cooperative cancellation of the active operation."""
        cancelled = self.execution_service.request_cancel()
        if cancelled:
            self.lbl_exec_state.setText("State: CANCELLING...")
        return cancelled

    def _on_operation_finished(self, outcome: ExecutionOutcome) -> None:
        self._current_outcome = outcome
        self.btn_run_operation.setEnabled(self.current_operation_id is not None)
        self.btn_cancel_operation.setEnabled(False)
        self.lbl_exec_state.setText(
            f"State: {outcome.status.upper()} ({outcome.operation_outcome}) — {outcome.script_id}"
        )
        self._refresh_history_list()
        self._display_outcome(outcome)
        self.company_panel.refresh_status()
        self._update_category_function_card()

    def _refresh_history_list(self) -> None:
        self.history_list.blockSignals(True)
        self.history_list.clear()
        for rec in self.execution_service.history:
            dur = f"{rec['duration_ms']}ms" if rec.get("duration_ms") is not None else "0ms"
            label_txt = f"[{rec['status'].upper()}] {rec['script_id']} ({dur}) · {rec['completed_at']}"
            item = QListWidgetItem(label_txt)
            item.setData(Qt.UserRole, rec["correlation_id"])
            self.history_list.addItem(item)
        if self.history_list.count() > 0:
            self.history_list.setCurrentRow(0)
        self.history_list.blockSignals(False)

    def _history_item_selected(self, item: Optional[QListWidgetItem], *_) -> None:
        if item is None:
            return
        cid = item.data(Qt.UserRole)
        outcome = self.execution_service.get_outcome(cid)
        if outcome is not None:
            self._current_outcome = outcome
            self._display_outcome(outcome)

    def _display_outcome(self, outcome: ExecutionOutcome) -> None:
        if self._showing_raw_json:
            self.results_output.setPlainText(outcome.sanitized_json)
        else:
            self.results_output.setPlainText(outcome.summary_text)
        if outcome.insertion_preview is not None:
            can_insert = (not outcome.insertion_preview.consumed) and (self.ticket_editor is not None and self.ticket_editor.isEnabled())
        else:
            can_insert = (self.ticket_editor is not None and self.ticket_editor.isEnabled()) and bool(self.results_output.toPlainText().strip())
        self.btn_insert_into_ticket.setEnabled(can_insert)
        if outcome.insertion_preview is not None and outcome.insertion_preview.consumed:
            self.lbl_results_notice.setText("Note insertion complete for this correlation ID.")
        elif outcome.status in ("success", "partial"):
            self.lbl_results_notice.setText("Ready to insert validated summary into Active Ticket Notes.")
        else:
            self.lbl_results_notice.setText(f"Run ended with status '{outcome.status}'; note insertion unavailable.")

    def _toggle_results_view(self, checked: bool) -> None:
        self._showing_raw_json = checked
        self.btn_toggle_json.setText("📋 Summary View" if checked else "{ } Raw JSON")
        if self._current_outcome is not None:
            self._display_outcome(self._current_outcome)

    def _clear_execution_history(self) -> None:
        self.execution_service.clear_history()
        self.history_list.clear()
        self._current_outcome = None
        self.results_output.clear()
        self.btn_insert_into_ticket.setEnabled(False)
        self.lbl_results_notice.setText("Session history cleared.")
        self.lbl_exec_state.setText("State: IDLE (Offline Synthetic)")

    def insert_current_result_into_ticket(self) -> bool:
        """Insert the current outcome or results preview into the active ticket editor inside a formatted monospace container."""
        if not hasattr(self, "ticket_editor") or self.ticket_editor is None or not self.ticket_editor.isEnabled():
            self.lbl_results_notice.setText("No active ticket editor is available for note insertion.")
            return False

        if self._current_outcome is not None and self._current_outcome.insertion_preview is not None:
            if self._current_outcome.insertion_preview.consumed:
                self.lbl_results_notice.setText("This result preview has already been inserted into the ticket.")
                self.btn_insert_into_ticket.setEnabled(False)
                return False
            token = self._current_outcome.insertion_preview.token
            try:
                self.execution_service.insert_into_active_ticket(token, self.ticket_editor)
                self._display_outcome(self._current_outcome)
                self.status_message_requested.emit("✓ Inserted M365 diagnostic summary into Active Ticket note!", 3500)
                return True
            except ValueError as exc:
                self.lbl_results_notice.setText(str(exc))
                self.btn_insert_into_ticket.setEnabled(False)
                return False

        # Fallback: format and insert current results output in styled monospace block
        output_text = self.results_output.toPlainText().strip()
        if not output_text:
            self.lbl_results_notice.setText("No output available to insert.")
            return False

        script_id = (self._current_outcome.script_id if self._current_outcome else None) or self.current_operation_id or "M365 PowerShell"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        import html
        escaped_text = html.escape(output_text)
        formatted_html = (
            f'<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 8px; font-family: Consolas, monospace; color: #9cdcfe;">'
            f'<div style="color: #4fc1ff; font-weight: bold; margin-bottom: 4px;">=== M365 Output: {script_id} ({timestamp}) ===</div>'
            f'<pre style="margin: 0; white-space: pre-wrap; font-family: Consolas, monospace; color: #cccccc;"><code>{escaped_text}</code></pre>'
            f'</div><br>'
        )

        cursor = self.ticket_editor.textCursor()
        cursor.insertHtml(formatted_html)
        self.ticket_editor.setTextCursor(cursor)
        self.ticket_editor.ensureCursorVisible()

        self.status_message_requested.emit(f"✓ Inserted M365 output ({script_id}) into Active Ticket note!", 3500)
        self.lbl_results_notice.setText(f"✓ Inserted into Active Ticket at {timestamp}.")
        return True

    def _on_nav_toggled(self, visible: bool) -> None:
        """Slides the Categories pane open/closed (instant when animation is unavailable)."""
        self._nav_transition.set_open(visible)

    def _on_ticket_panel_toggled(self, visible: bool) -> None:
        """Slides the Active Ticket pane open/closed (instant when animation is unavailable)."""
        self._ticket_transition.set_open(visible)

    def set_active_ticket(
        self,
        editor: Optional[TechPadEditor],
        ticket_data: Optional[dict] = None,
        scratchpad_service=None,
        image_service=None,
        stopwatch=None,
    ) -> None:
        """Loads and binds the active ticket from T-Notes into the shared sidebar."""
        if scratchpad_service is not None:
            self.scratchpad_service = scratchpad_service
        if image_service is not None:
            self.image_service = image_service
        self._active_editor = editor
        self.ticket_sidebar.bind_ticket(
            editor=editor,
            ticket_data=ticket_data,
            scratchpad_service=scratchpad_service,
            image_service=image_service,
            stopwatch=stopwatch,
        )
        self._current_ticket_number = self.ticket_sidebar._current_ticket_number
        if editor is None:
            self.lbl_ticket_subject.setText("Open a ticket in T-Notes to view and edit notes.")
            if ticket_data is not None:
                self.sync_company_from_active_ticket(ticket_data)
            else:
                self._hide_ticket_company_banner()
            if self._current_outcome is not None:
                self._display_outcome(self._current_outcome)
            return

        ticket = ticket_data or (
            self.scratchpad_service.get_ticket(editor.scratchpad_id) if self.scratchpad_service else None
        ) or {}
        self.sync_company_from_active_ticket(ticket)
        if self._current_outcome is not None:
            self._display_outcome(self._current_outcome)

    def _show_ticket_company_banner(
        self,
        message: str,
        *,
        warning: bool = False,
        switch_label: str = "",
    ) -> None:
        if not hasattr(self, "ticket_company_banner"):
            return
        if warning:
            self.ticket_company_banner.setStyleSheet(
                "QFrame#m365TicketCompanyBanner { "
                "background-color: rgba(245, 158, 11, 0.16); "
                "border: 1px solid rgba(251, 191, 36, 0.65); border-radius: 5px; }"
            )
            self.lbl_ticket_company_notice.setStyleSheet("color: #fde68a; font-weight: 600; background: transparent;")
        else:
            self.ticket_company_banner.setStyleSheet(
                "QFrame#m365TicketCompanyBanner { "
                "background-color: rgba(56, 189, 248, 0.12); "
                "border: 1px solid rgba(56, 189, 248, 0.40); border-radius: 5px; }"
            )
            self.lbl_ticket_company_notice.setStyleSheet("color: #bae6fd; background: transparent;")
        self.lbl_ticket_company_notice.setText(message)
        if switch_label:
            self.btn_switch_company_context.setText(switch_label)
            self.btn_switch_company_context.setVisible(True)
        else:
            self.btn_switch_company_context.setVisible(False)
        self.ticket_company_banner.setVisible(True)

    def _hide_ticket_company_banner(self) -> None:
        self._pending_ticket_company_id = None
        self._pending_ticket_company_name = ""
        if hasattr(self, "ticket_company_banner"):
            self.btn_switch_company_context.setVisible(False)
            self.ticket_company_banner.setVisible(False)

    def _has_active_live_connection(self) -> tuple[bool, str, str]:
        """Returns (is_connected, connected_company_name, connected_tenant_id) for Live mode."""
        if not getattr(self.context_service, "is_live", False):
            return False, "", ""
        connections = self.context_service.connections
        for svc in ("Graph", "ExchangeOnline"):
            st = connections.state(svc)
            if getattr(st, "state", "disconnected") in ("verified", "connecting"):
                comp = self.context_service.company
                cname = comp.display_name if comp is not None else (getattr(st, "tenant_id", "") or "Active Tenant")
                ctid = (getattr(st, "tenant_id", None) or (comp.tenant_id if comp is not None else "") or "")
                return True, cname, ctid
        return False, "", ""

    def _select_company_in_panel(self, company_id: str) -> None:
        if hasattr(self.company_panel, "company_search") and self.company_panel.company_search.text():
            self.company_panel.company_search.blockSignals(True)
            self.company_panel.company_search.clear()
            self.company_panel.company_search.blockSignals(False)
        self.company_panel.refresh_companies()
        idx = self.company_panel.company_combo.findData(company_id)
        if idx >= 0:
            self.company_panel.company_combo.setCurrentIndex(idx)
        else:
            self.context_service.select_company(company_id)
            self.company_panel.refresh_administrators()
            self.company_panel._sync_inputs()
            self.company_panel.refresh_status()

    def _on_switch_company_context_clicked(self) -> None:
        target_id = self._pending_ticket_company_id
        if not target_id:
            return
        self._select_company_in_panel(target_id)
        self._hide_ticket_company_banner()
        self._update_category_function_card()

    def _on_panel_companies_modified(self) -> None:
        if self.company_service is not None and hasattr(self.company_service, "notify_changed"):
            self.company_service.notify_changed()

    def refresh_company_directory(self) -> None:
        """Refreshes the company dropdown without dropping an active live tenant connection."""
        if not hasattr(self, "company_panel"):
            return
        live_active, _, _ = self._has_active_live_connection()
        if live_active and self.context_service.company_id:
            if self.company_directory.get(self.context_service.company_id) is not None:
                self.context_service._directory_revision = self.company_directory.revision
        self.company_panel.refresh_companies()
        self._sync_mode_labels()

    def _apply_company_selection_with_guard(
        self,
        target_id: str,
        target_name: str,
        target_tenant: str,
        is_m365_ready: bool,
    ) -> None:
        if not is_m365_ready:
            self._show_ticket_company_banner(
                f"Company '{target_name}' has no M365 Tenant ID / Primary Domain yet — add them in 🏢 Company Directory for live runs.",
                warning=False,
            )
            return

        live_active, connected_name, connected_tenant = self._has_active_live_connection()
        if live_active:
            cur_comp_id = self.context_service.company_id
            different_company = cur_comp_id != target_id
            different_tenant = bool(
                connected_tenant and target_tenant and connected_tenant.lower() != target_tenant.lower()
            )
            if different_company or different_tenant:
                self._pending_ticket_company_id = target_id
                self._pending_ticket_company_name = target_name
                self._show_ticket_company_banner(
                    f"Ticket client is '{target_name}', but Live M365 session is connected to '{connected_name}'. "
                    "Switch context and reconnect before running live operations.",
                    warning=True,
                    switch_label=f"Switch Context to {target_name}",
                )
                return

        self._hide_ticket_company_banner()
        if self.context_service.company_id != target_id:
            self._select_company_in_panel(target_id)
            self._update_category_function_card()

    def select_company_by_id(self, company_id: str, company_service: Any = None) -> None:
        """Selects a company by ID while enforcing the Live-tenant safety guard."""
        if not hasattr(self, "company_panel") or not hasattr(self, "context_service"):
            return
        cid = (company_id or "").strip()
        if not cid:
            return
        svc = company_service if company_service is not None else self.company_service
        matched = svc.get_company(cid) if svc is not None else None
        if matched is not None:
            self._apply_company_selection_with_guard(
                matched["company_id"],
                matched["display_name"],
                matched.get("tenant_id", ""),
                bool(matched.get("is_m365_ready")),
            )
            return
        if self.company_directory is not None:
            comp = self.company_directory.get(cid)
            if comp is not None:
                self._apply_company_selection_with_guard(
                    comp.company_id,
                    comp.display_name,
                    comp.tenant_id,
                    True,
                )

    def sync_company_from_active_ticket(
        self,
        ticket_data: Optional[dict],
        company_service: Any = None,
    ) -> None:
        """Auto-preselects the active ticket's company or warns on Live tenant mismatch."""
        if not hasattr(self, "company_panel") or not hasattr(self, "context_service"):
            return
        svc = company_service if company_service is not None else self.company_service
        client_name = str((ticket_data or {}).get("client_name", "") or "").strip()
        if not client_name:
            self._show_ticket_company_banner(
                "No linked company on active ticket — select manually or add via 🏢",
                warning=False,
            )
            return

        matched_dict = svc.get_company_by_name(client_name) if svc is not None else None
        target_id: Optional[str] = None
        target_name: str = client_name
        target_tenant: str = ""
        is_m365_ready: bool = False

        if matched_dict is not None:
            target_id = matched_dict["company_id"]
            target_name = matched_dict["display_name"]
            target_tenant = matched_dict.get("tenant_id", "")
            is_m365_ready = bool(matched_dict.get("is_m365_ready"))
        elif self.company_directory is not None:
            for comp in self.company_directory.search():
                if comp.display_name.casefold() == client_name.casefold():
                    target_id = comp.company_id
                    target_name = comp.display_name
                    target_tenant = comp.tenant_id
                    is_m365_ready = True
                    break

        if target_id is None:
            self._show_ticket_company_banner(
                "No linked company on active ticket — select manually or add via 🏢",
                warning=False,
            )
            return

        self._apply_company_selection_with_guard(target_id, target_name, target_tenant, is_m365_ready)

    def unbind_active_ticket(self) -> None:
        """Detaches ticket_editor from any active editor sync while M365 workspace is inactive."""
        self._active_editor = None
        self.ticket_sidebar.unbind_ticket()

    def update_templates_menu(self, custom_templates: Optional[list] = None) -> None:
        """Updates the sidebar template menu with built-in and custom templates."""
        if hasattr(self, "ticket_sidebar"):
            self.ticket_sidebar.update_templates_menu(custom_templates)

    def _arrange_content_columns(self, num_columns: int) -> None:
        """Arranges existing groupboxes into 1 or 2 columns without recreation."""
        for group in self._content_groups:
            self.content_layout.removeWidget(group)

        if not hasattr(self, "_left_col_container"):
            self._left_col_container = QWidget(self.content_widget)
            self._left_col_layout = QVBoxLayout(self._left_col_container)
            self._left_col_layout.setContentsMargins(0, 0, 0, 0)
            self._left_col_layout.setSpacing(8)

            self._right_col_container = QWidget(self.content_widget)
            self._right_col_layout = QVBoxLayout(self._right_col_container)
            self._right_col_layout.setContentsMargins(0, 0, 0, 0)
            self._right_col_layout.setSpacing(8)

        for group in self._content_groups:
            self._left_col_layout.removeWidget(group)
            self._right_col_layout.removeWidget(group)
        self.content_layout.removeWidget(self._left_col_container)
        self.content_layout.removeWidget(self._right_col_container)

        for col in range(2):
            self.content_layout.setColumnStretch(col, 0)
        for row in range(6):
            self.content_layout.setRowStretch(row, 0)

        self._current_columns = num_columns
        if num_columns == 1:
            self._left_col_container.hide()
            self._right_col_container.hide()
            for index, group in enumerate(self._content_groups):
                group.setParent(self.content_widget)
                group.show()
                self.content_layout.addWidget(group, index, 0)
            self.content_layout.setColumnStretch(0, 1)
            self.content_layout.setRowStretch(2, 4)  # Script Catalog (larger)
            self.content_layout.setRowStretch(3, 0)  # Parameters (compact, no vertical stretch)
            self.content_layout.setRowStretch(4, 2)  # Execution Workspace
            self.content_layout.setRowStretch(5, 3)  # Parsed Results
            self.content_widget.setMinimumSize(220, 6 * 75)
        else:
            self._left_col_container.show()
            self._right_col_container.show()
            # Left Column (60% width): Company Selection (compact) + Script Catalog (expands to fill height) + Execution Workspace
            self._left_col_layout.addWidget(self._content_groups[0], 0)
            self._left_col_layout.addWidget(self._content_groups[2], 4)
            self._left_col_layout.addWidget(self._content_groups[4], 2)
            # Right Column (40% width): Authentication & Tenant Context + Parameters (compact, zero dead space) + Parsed Results (expands)
            self._right_col_layout.addWidget(self._content_groups[1], 0)
            self._right_col_layout.addWidget(self._content_groups[3], 0)
            self._right_col_layout.addWidget(self._content_groups[5], 3)
            for group in self._content_groups:
                group.show()
            self.content_layout.addWidget(self._left_col_container, 0, 0)
            self.content_layout.addWidget(self._right_col_container, 0, 1)
            self.content_layout.setColumnStretch(0, 3)
            self.content_layout.setColumnStretch(1, 2)
            self.content_layout.setRowStretch(0, 1)
            self.content_widget.setMinimumSize(360, 3 * 75)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_content()

    def eventFilter(self, watched, event):
        if watched is self.scroll_area.viewport() and event.type() == QEvent.Resize:
            self._reflow_content()
        return super().eventFilter(watched, event)

    def _reflow_content(self):
        if not hasattr(self, "scroll_area"):
            return
        center_w = self.scroll_area.viewport().width()
        if center_w < 500 and self._current_columns != 1:
            self._arrange_content_columns(1)
        elif center_w >= 500 and self._current_columns != 2:
            self._arrange_content_columns(2)
