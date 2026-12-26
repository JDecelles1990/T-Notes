"""8-Tab Smart Entity Extractor, Decoders, Network/DNS, Mail Headers, Error Lookup, Command Library & Dictionary window."""

from __future__ import annotations

from typing import Any, Callable, Optional
from urllib.parse import urlparse

from PySide6.QtCore import QBuffer, QIODevice, QThread, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.core.ollama_actions import (
    ClipboardVisionTriageResult,
    EntityClassificationResult,
    SelectedEntityExplainResult,
    format_explain_note,
    format_vision_triage_note,
    merge_classified_entities,
    merge_vision_entities,
    normalize_qt_text,
)
from src.core.quick_tools_ai import (
    QuickDraftResult,
    extract_company_lookup_key,
    is_consumer_domain,
)
from src.core.quick_tools_decoders import is_safelink_or_redirect
from src.services.network_probe_service import NetworkProbeService
from src.services.ollama_action_service import load_verified_m365_catalog_hints
from src.services.ollama_client import OllamaClient
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.services.tech_tools_service import TechToolsService
from src.ui.components.cyber_popup_chrome import (
    install_animated_gradient_text_all,
    install_cyber_popup_chrome,
)
from src.ui.components.glow_effect import (
    apply_glow_to_buttons,
    apply_glow_to_inputs,
    pulse_widget_glow,
)
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars
from src.ui.components.ollama_worker import OllamaActionWorker, stop_ollama_worker
from src.ui.components.panel_transition import animate_dialog_show
from src.ui.dialogs.edit_ticket_dialog import QuickAddCompanyDialog
from src.ui.dialogs.quick_tools_help_dialog import QuickToolsHelpDialog
from src.ui.dialogs.quick_tools_tabs import (
    CommandLibraryTabWidget,
    DecodersTabWidget,
    DictionaryTabWidget,
    ErrorCatalogTabWidget,
    MailHeadersTabWidget,
    NetworkDnsTabWidget,
)

_ORPHAN_WORKERS: set[QThread] = set()
MAX_CLIPBOARD_IMAGE_EDGE = 1600


def encode_clipboard_image_png(
    img: Optional[QImage],
    max_edge: int = MAX_CLIPBOARD_IMAGE_EDGE,
) -> bytes:
    """Downscale oversized clipboard QImages to <= max_edge and encode as PNG bytes."""
    if img is None or img.isNull():
        return b""
    target = img
    longest = max(img.width(), img.height())
    if max_edge > 0 and longest > max_edge:
        target = img.scaled(
            max_edge,
            max_edge,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    ba = QBuffer()
    ba.open(QIODevice.OpenModeFlag.WriteOnly)
    try:
        ok = target.save(ba, "PNG")
        return bytes(ba.data()) if ok else b""
    finally:
        ba.close()


class QuickToolsHealthWorker(QThread):
    """Non-blocking startup probe against GET /api/tags."""

    completed = Signal(int, bool, str)

    def __init__(
        self,
        request_id: int,
        ai_service: QuickToolsAiService,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.request_id = request_id
        self._ai_service = ai_service

    def run(self) -> None:
        try:
            online, message = self._ai_service.check_health(timeout_s=2.0)
        except Exception:
            online, message = False, "Ollama offline — instant regex & generators remain active"
        if not self.isInterruptionRequested():
            self.completed.emit(self.request_id, online, message)


class QuickToolsAiWorker(QThread):
    """Non-blocking QThread runner for Tab 1 & Tab 2 Local Ollama actions."""

    completed = Signal(int, str, object)  # (request_id, task_kind, pydantic_result)
    failed = Signal(int, str, str)        # (request_id, task_kind, error_message)

    def __init__(
        self,
        request_id: int,
        task_kind: str,
        fn: Callable[[], Any],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.request_id = request_id
        self.task_kind = task_kind
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
            if not self.isInterruptionRequested():
                self.completed.emit(self.request_id, self.task_kind, result)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(self.request_id, self.task_kind, str(exc))


class QuickToolsDialog(QDialog):
    """7-tab technician workbench combining entity extraction, generators, decoders, network/DNS, mail headers, errors & commands."""

    _TAB_KEYS: tuple[str, ...] = (
        "entities",
        "generators",
        "decoders",
        "network",
        "mail_headers",
        "error_codes",
        "commands",
        "dictionary",
    )

    _CATEGORY_LABELS = (
        ("emails", "👤 Emails / UPNs"),
        ("guids", "🆔 GUIDs / Object IDs"),
        ("ips", "🌐 IPv4 Addresses"),
        ("macs", "🔌 MAC Addresses"),
        ("tickets", "🎫 Ticket IDs"),
        ("urls", "🔗 URLs"),
        ("jwts", "🔑 JWT Tokens"),
        ("error_codes", "⚠️ Error Codes"),
        ("event_ids", "📋 Event IDs"),
        ("hostnames", "🖥️ Hostnames"),
    )

    _AI_CATEGORY_TO_KEY = {
        "UPN/Email": "emails",
        "GUID": "guids",
        "IPv4": "ips",
        "Ticket ID": "tickets",
        "URL": "urls",
        "Error Code": "error_codes",
        "Event ID": "event_ids",
        "Hostname": "hostnames",
    }

    _KEY_TO_AI_CATEGORY = {
        "emails": "UPN/Email",
        "guids": "GUID",
        "ips": "IPv4",
        "tickets": "Ticket ID",
        "urls": "URL",
        "error_codes": "Error Code",
        "event_ids": "Event ID",
        "hostnames": "Hostname",
    }

    def __init__(
        self,
        note_text: str = "",
        on_insert_text: Optional[Callable[[str], None]] = None,
        on_send_to_m365: Optional[Callable[[str, str], None]] = None,
        *,
        ai_service: Optional[QuickToolsAiService] = None,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        m365_catalog_hints: Optional[list[str]] = None,
        company_service: Optional[Any] = None,
        on_assign_company: Optional[Callable[[str], None]] = None,
        on_open_company_directory: Optional[Callable[[str], None]] = None,
        on_open_m365_company: Optional[Callable[[str], None]] = None,
        settings_service: Optional[Any] = None,
        default_language: Optional[str] = None,
        network_probe_service: Optional[NetworkProbeService] = None,
        note_provider: Optional[Callable[[], str]] = None,
        auto_probe_ollama: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(None)
        self._owner_window = parent
        self._note_provider = note_provider
        self._help_dialog: Optional[QuickToolsHelpDialog] = None
        self.setWindowTitle("⚡ Tech Quick-Tools & Smart Entity Extractor")
        self.setMinimumSize(820, 620)
        self.resize(1040, 720)
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)

        self._note_text = normalize_qt_text(note_text or "")
        self._on_insert_text = on_insert_text
        self._on_send_to_m365 = on_send_to_m365
        if ai_service is None and ollama_base_url:
            model_name = (ollama_model or "qwen3.5:4b").strip() or "qwen3.5:4b"
            ai_service = QuickToolsAiService(
                OllamaClient(base_url=ollama_base_url, model=model_name),
                model=model_name,
            )
        self._ai_service = ai_service
        self._m365_catalog_hints = list(m365_catalog_hints) if m365_catalog_hints is not None else None
        self._company_service = company_service
        self._on_assign_company = on_assign_company
        self._on_open_company_directory = on_open_company_directory
        self._on_open_m365_company = on_open_m365_company
        self._settings_service = settings_service
        self._network_probe_service = network_probe_service
        self._auto_probe_ollama = bool(auto_probe_ollama)

        resolved_lang = default_language
        if not resolved_lang and settings_service is not None and hasattr(settings_service, "get_setting"):
            try:
                resolved_lang = str(settings_service.get_setting("summary_default_language", "en") or "en")
            except Exception:
                resolved_lang = "en"
        self._insert_language = "fr" if str(resolved_lang or "en").strip().lower().startswith("fr") else "en"

        self._entities = TechToolsService.extract_entities(self._note_text)
        self._entity_roles: dict[tuple[str, str], str] = {}
        self._shown_once = False
        self._closing = False
        self._request_id = 0
        self._health_request_id = 0
        self._ai_request_id = 0
        self._ai_in_flight = False
        self._health_worker: Optional[OllamaActionWorker] = None
        self._ai_worker: Optional[OllamaActionWorker] = None
        self._ollama_online: Optional[bool] = None
        self._active_workers: list[QThread] = []
        self._matched_company: Optional[dict[str, Any]] = None
        self._unmatched_lookup: tuple[Optional[str], Optional[str]] = (None, None)

        self._setup_ui()
        self._populate_entities()
        self._seed_cross_tab_defaults()
        self._refresh_timestamp()
        self._generate_password()
        self._generate_uuid()
        chrome = install_cyber_popup_chrome(
            self,
            title="⚡ Tech Quick-Tools & Smart Entity Extractor",
            independent_window=True,
        )
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        self._theme_mode = get_global_visual_effects_config().theme_mode
        install_animated_gradient_text_all(
            self,
            self._cyber_clock,
            theme_mode=self._theme_mode,
            include_inputs=False,
        )
        self.apply_theme(self._theme_mode)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        chrome._sync_chrome_geometry()
        QShortcut(QKeySequence("F11"), self, chrome.title_bar.toggle_maximize_restore)
        QShortcut(QKeySequence("F1"), self, self._open_current_tab_help)
        for tab_idx in range(len(self._TAB_KEYS)):
            QShortcut(
                QKeySequence(f"Ctrl+{tab_idx + 1}"),
                self,
                lambda i=tab_idx: self.tabs.setCurrentIndex(i),
            )

        if self._ai_service is None:
            self._apply_ollama_health(
                False,
                "Ollama Offline — Instant regex active",
            )
        elif self._auto_probe_ollama:
            self.refresh_ollama_status()
        else:
            self._apply_ollama_health(True, f"Ollama Ready ({self._ai_service.model})")

    @property
    def _classify_request_id(self) -> int:
        return self._ai_request_id

    @_classify_request_id.setter
    def _classify_request_id(self, value: int) -> None:
        self._ai_request_id = int(value)

    @property
    def _classify_in_flight(self) -> bool:
        return self._ai_in_flight

    @_classify_in_flight.setter
    def _classify_in_flight(self, value: bool) -> None:
        self._ai_in_flight = bool(value)

    @property
    def _classify_worker(self) -> Optional[OllamaActionWorker]:
        return self._ai_worker

    @_classify_worker.setter
    def _classify_worker(self, value: Optional[OllamaActionWorker]) -> None:
        self._ai_worker = value

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles QuickToolsDialog labels, strips, and generator boxes for 'dark' or 'light'."""
        from src.core.theme_tokens import get_theme_tokens

        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        self._theme_mode = mode
        t = get_theme_tokens(mode)
        if hasattr(self, "header_label"):
            self.header_label.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {t.text_heading};")
        if hasattr(self, "lbl_entity_count"):
            self.lbl_entity_count.setStyleSheet(f"color: {t.success_text}; font-weight: bold;")
        if hasattr(self, "company_strip"):
            self.company_strip.setStyleSheet(
                f"QFrame {{ background-color: {t.card_bg_hex}; border: 1px solid {t.border}; border-radius: 6px; padding: 4px 8px; }}"
            )
        if hasattr(self, "lbl_company_match"):
            self.lbl_company_match.setStyleSheet(f"color: {t.text_primary}; font-weight: 600;")
        if hasattr(self, "lbl_ai_result_title"):
            self.lbl_ai_result_title.setStyleSheet(f"color: {t.text_accent}; font-weight: 700;")
        if hasattr(self, "txt_ai_result"):
            self.txt_ai_result.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")
        if hasattr(self, "txt_password"):
            self.txt_password.setStyleSheet(f"font-family: Consolas, monospace; color: {t.success_text};")
        if hasattr(self, "txt_uuid"):
            self.txt_uuid.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_heading};")
        if hasattr(self, "txt_timestamp"):
            self.txt_timestamp.setStyleSheet(f"font-family: Consolas, monospace; color: {t.accent_secondary};")
        if hasattr(self, "txt_cmd_preview"):
            self.txt_cmd_preview.setStyleSheet(f"font-family: Consolas, monospace; color: {t.info_text};")
        if hasattr(self, "lbl_feedback"):
            self.lbl_feedback.setStyleSheet(f"color: {t.text_secondary}; padding: 2px 6px;")
        if hasattr(self, "lbl_ollama_status"):
            if self._ollama_online is True:
                self.lbl_ollama_status.setStyleSheet(
                    f"color: {t.success_text}; background: {t.success_bg}; "
                    f"border: 1px solid {t.success_border}; border-radius: 10px; "
                    "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
                )
            elif self._ollama_online is False:
                self.lbl_ollama_status.setStyleSheet(
                    f"color: {t.warning_text}; background: {t.warning_bg}; "
                    f"border: 1px solid {t.warning_border}; border-radius: 10px; "
                    "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
                )
            else:
                self.lbl_ollama_status.setStyleSheet(
                    f"color: {t.text_secondary}; background: {t.card_bg_hex}; "
                    f"border: 1px solid {t.border}; border-radius: 10px; "
                    "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
                )
        for tab_attr in ("tab_decoders", "tab_network", "tab_mail_headers", "tab_error_catalog", "tab_commands", "tab_dictionary"):
            tab_w = getattr(self, tab_attr, None)
            if tab_w is not None and hasattr(tab_w, "apply_theme"):
                tab_w.apply_theme(mode)
        if self._help_dialog is not None:
            try:
                self._help_dialog.apply_theme(mode)
            except RuntimeError:
                self._help_dialog = None
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Header Row + Insert Language + Ollama Status Pill
        header_row = QHBoxLayout()
        self.header_label = QLabel("⚡ Smart Note Extractor & IT Quick-Tools Workbench", self)
        self.header_label.setObjectName("HeaderTitle")
        self.header_label.setStyleSheet("font-size: 13pt; font-weight: 800; color: #7dd3fc;")
        header_row.addWidget(self.header_label, 1)

        lang_lbl = QLabel("Insert:", self)
        header_row.addWidget(lang_lbl)
        self.cmb_insert_lang = QComboBox(self)
        self.cmb_insert_lang.addItem("EN", "en")
        self.cmb_insert_lang.addItem("FR-CA", "fr")
        self.cmb_insert_lang.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_insert_lang.setMinimumWidth(96)
        if self.cmb_insert_lang.view() is not None:
            self.cmb_insert_lang.view().setMinimumWidth(96)
            self.cmb_insert_lang.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.cmb_insert_lang.setCurrentIndex(1 if self._insert_language == "fr" else 0)
        self.cmb_insert_lang.setToolTip("Language for summary headings inserted into your active ticket note")
        self.cmb_insert_lang.currentIndexChanged.connect(self._on_insert_language_changed)
        header_row.addWidget(self.cmb_insert_lang)

        self.lbl_ollama_status = QLabel("Checking Ollama...", self)
        self.lbl_ollama_status.setObjectName("lblOllamaStatus")
        self.lbl_ollama_status.setProperty("cyberStaticText", True)
        self.lbl_ollama_status.setStyleSheet(
            "color: #94a3b8; background: rgba(15, 23, 42, 0.8); "
            "border: 1px solid rgba(148, 163, 184, 0.35); border-radius: 10px; "
            "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
        )
        header_row.addWidget(self.lbl_ollama_status)
        layout.addLayout(header_row)

        # 7-Tab Workspace
        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("quickToolsTabs")
        layout.addWidget(self.tabs, 1)

        # ------------------------------------------------------------------
        # Tab 1: Entities & AI Extract
        # ------------------------------------------------------------------
        self.tab_entities = QWidget(self.tabs)
        tab1_layout = QVBoxLayout(self.tab_entities)
        tab1_layout.setContentsMargins(10, 10, 10, 10)
        tab1_layout.setSpacing(8)

        filter_row = QHBoxLayout()
        self.txt_filter = QLineEdit(self.tab_entities)
        self.txt_filter.setPlaceholderText(
            "Filter extracted emails, GUIDs, IPs, URLs, error codes, hostnames, or tickets..."
        )
        self.txt_filter.textChanged.connect(self._populate_entities)
        filter_row.addWidget(self.txt_filter, 1)

        self.lbl_entity_count = QLabel("", self.tab_entities)
        self.lbl_entity_count.setProperty("cyberStaticText", True)
        self.lbl_entity_count.setStyleSheet("color: #34d399; font-weight: bold;")
        filter_row.addWidget(self.lbl_entity_count)

        self.btn_refresh_note = QPushButton("🔄 Refresh Note", self.tab_entities)
        self.btn_refresh_note.setToolTip("Re-scan the active T-Notes ticket editor for newly typed or pasted entities")
        self.btn_refresh_note.setVisible(self._note_provider is not None)
        self.btn_refresh_note.setEnabled(self._note_provider is not None)
        self.btn_refresh_note.clicked.connect(self._on_refresh_note_clicked)
        filter_row.addWidget(self.btn_refresh_note)

        self.btn_help_entities = QPushButton("❔ Help", self.tab_entities)
        self.btn_help_entities.setToolTip("Open help guide for Entities & AI Extract (F1)")
        self.btn_help_entities.clicked.connect(lambda: self._open_tab_help("entities"))
        filter_row.addWidget(self.btn_help_entities)
        tab1_layout.addLayout(filter_row)

        self.entity_list = QListWidget(self.tab_entities)
        self.entity_list.setMinimumHeight(145)
        self.entity_list.itemDoubleClicked.connect(lambda _: self._copy_selected_entity())
        self.entity_list.currentItemChanged.connect(lambda *_: self._on_entity_selection_changed())
        install_iridescent_scrollbars(
            self.entity_list,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        tab1_layout.addWidget(self.entity_list, 1)

        # Inline Company Match Strip (Instant, 0 Ollama latency)
        self.company_strip = QFrame(self.tab_entities)
        self.company_strip.setObjectName("companyMatchStrip")
        self.company_strip.setStyleSheet(
            """
            QFrame#companyMatchStrip {
                background-color: rgba(15, 23, 42, 0.88);
                border: 1px solid rgba(56, 189, 248, 0.42);
                border-radius: 7px;
            }
            """
        )
        strip_row = QHBoxLayout(self.company_strip)
        strip_row.setContentsMargins(10, 6, 10, 6)
        strip_row.setSpacing(6)

        self.lbl_company_match = QLabel("", self.company_strip)
        self.lbl_company_match.setProperty("cyberStaticText", True)
        self.lbl_company_match.setStyleSheet("color: #e2e8f0; font-weight: 600;")
        strip_row.addWidget(self.lbl_company_match, 1)

        self.btn_assign_company = QPushButton("Assign to Ticket", self.company_strip)
        self.btn_assign_company.setToolTip("Assign matched company to active ticket")
        self.btn_assign_company.clicked.connect(self._on_assign_company_clicked)
        strip_row.addWidget(self.btn_assign_company)

        self.btn_open_company = QPushButton("Open 🏢", self.company_strip)
        self.btn_open_company.setToolTip("Open Company Directory pre-selected to this company")
        self.btn_open_company.clicked.connect(self._on_open_company_clicked)
        strip_row.addWidget(self.btn_open_company)

        self.btn_open_company_m365 = QPushButton("M365 ⚡", self.company_strip)
        self.btn_open_company_m365.setToolTip("Open M365 Launcher with this company selected")
        self.btn_open_company_m365.clicked.connect(self._on_open_company_m365_clicked)
        strip_row.addWidget(self.btn_open_company_m365)

        self.btn_add_company = QPushButton("+ Add Company", self.company_strip)
        self.btn_add_company.setToolTip("Create a Company Directory entry pre-filled with this domain or tenant ID")
        self.btn_add_company.clicked.connect(self._on_add_company_clicked)
        strip_row.addWidget(self.btn_add_company)

        self.company_strip.setVisible(False)
        tab1_layout.addWidget(self.company_strip)

        # Standard Entity Action Buttons
        entity_btn_row = QHBoxLayout()
        self.btn_copy_entity = QPushButton("📋 Copy Selected", self.tab_entities)
        self.btn_copy_entity.clicked.connect(self._copy_selected_entity)
        entity_btn_row.addWidget(self.btn_copy_entity)

        self.btn_insert_entity = QPushButton("📥 Insert into Note", self.tab_entities)
        self.btn_insert_entity.clicked.connect(self._insert_selected_entity)
        entity_btn_row.addWidget(self.btn_insert_entity)

        self.btn_send_m365 = QPushButton("☁️ Send UPN/GUID to M365 Target", self.tab_entities)
        self.btn_send_m365.setObjectName("btnPrimary")
        self.btn_send_m365.clicked.connect(self._send_to_m365_clicked)
        entity_btn_row.addWidget(self.btn_send_m365)

        self.btn_route_entity = QPushButton("Open in Tab →", self.tab_entities)
        self.btn_route_entity.setToolTip("Open the selected entity directly in Decoders, Network/DNS, Error Lookup, or Command Library")
        self.btn_route_entity.clicked.connect(self._route_selected_entity_to_tab)
        entity_btn_row.addWidget(self.btn_route_entity)
        entity_btn_row.addStretch()
        tab1_layout.addLayout(entity_btn_row)

        # Compact AI Action Strip (Tab 1)
        ai_btn_row = QHBoxLayout()
        self.btn_ai_classify = QPushButton("✨ AI Classify", self.tab_entities)
        self.btn_ai_classify.setToolTip(
            "Use Local Ollama to assign entity roles and extract Error Codes, Event IDs, and Hostnames"
        )
        self.btn_ai_classify.clicked.connect(self._on_ai_classify_clicked)
        ai_btn_row.addWidget(self.btn_ai_classify)

        self.btn_scan_clipboard = QPushButton("📸 Scan Clipboard", self.tab_entities)
        self.btn_scan_clipboard.setToolTip(
            "Extract errors, UPNs, and triage summary from a clipboard screenshot via local Ollama"
        )
        self.btn_scan_clipboard.clicked.connect(self._on_scan_clipboard_clicked)
        ai_btn_row.addWidget(self.btn_scan_clipboard)

        self.btn_explain_selected = QPushButton("🔍 Explain Selected", self.tab_entities)
        self.btn_explain_selected.setToolTip(
            "Decode the selected error code, Event ID, NDR, or entity using local Ollama"
        )
        self.btn_explain_selected.clicked.connect(self._on_explain_selected_clicked)
        ai_btn_row.addWidget(self.btn_explain_selected)
        ai_btn_row.addStretch()
        tab1_layout.addLayout(ai_btn_row)

        # Collapsible AI Result Card
        self.ai_result_panel = QGroupBox("✨ Local AI Result", self.tab_entities)
        result_layout = QVBoxLayout(self.ai_result_panel)
        result_layout.setContentsMargins(10, 8, 10, 8)
        result_layout.setSpacing(6)

        res_head = QHBoxLayout()
        self.lbl_ai_result_title = QLabel("AI Result", self.ai_result_panel)
        self.lbl_ai_result_title.setStyleSheet("color: #67e8f9; font-weight: 700;")
        res_head.addWidget(self.lbl_ai_result_title, 1)

        self.btn_copy_ai_result = QPushButton("📋 Copy Result", self.ai_result_panel)
        self.btn_copy_ai_result.clicked.connect(
            lambda: self._copy_text(self.txt_ai_result.toPlainText(), "AI Result")
        )
        res_head.addWidget(self.btn_copy_ai_result)

        self.btn_insert_ai_result = QPushButton("📥 Insert into Note", self.ai_result_panel)
        self.btn_insert_ai_result.clicked.connect(
            lambda: self._insert_text(self.txt_ai_result.toPlainText())
        )
        res_head.addWidget(self.btn_insert_ai_result)

        self.btn_hide_ai_result = QPushButton("✕", self.ai_result_panel)
        self.btn_hide_ai_result.setFixedWidth(28)
        self.btn_hide_ai_result.setToolTip("Collapse AI Result Card")
        self.btn_hide_ai_result.clicked.connect(lambda: self.ai_result_panel.setVisible(False))
        res_head.addWidget(self.btn_hide_ai_result)
        result_layout.addLayout(res_head)

        self.txt_ai_result = QPlainTextEdit(self.ai_result_panel)
        self.txt_ai_result.setReadOnly(True)
        self.txt_ai_result.setMaximumHeight(150)
        self.txt_ai_result.setStyleSheet("font-family: Consolas, monospace; color: #e2e8f0;")
        install_iridescent_scrollbars(
            self.txt_ai_result,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        result_layout.addWidget(self.txt_ai_result)

        self.ai_result_panel.setVisible(False)
        tab1_layout.addWidget(self.ai_result_panel)

        self.tabs.addTab(self.tab_entities, "🔎 Entities & AI Extract")

        # ------------------------------------------------------------------
        # Tab 2: IT Generators
        # ------------------------------------------------------------------
        self.tab_generators = QWidget(self.tabs)
        tab2_layout = QVBoxLayout(self.tab_generators)
        tab2_layout.setContentsMargins(10, 10, 10, 10)
        tab2_layout.setSpacing(10)

        gen_top_row = QHBoxLayout()
        gen_top_lbl = QLabel("⚙️ Cryptographically Safe Generators & Local Ollama Drafts", self.tab_generators)
        gen_top_lbl.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        gen_top_row.addWidget(gen_top_lbl, 1)
        self.btn_help_generators = QPushButton("❔ Help", self.tab_generators)
        self.btn_help_generators.setToolTip("Open help guide for IT Generators (F1)")
        self.btn_help_generators.clicked.connect(lambda: self._open_tab_help("generators"))
        gen_top_row.addWidget(self.btn_help_generators)
        tab2_layout.addLayout(gen_top_row)

        gen_group = QGroupBox("Instant IT Generators", self.tab_generators)
        gen_layout = QVBoxLayout(gen_group)
        gen_layout.setSpacing(8)

        # Password Row
        pw_row = QHBoxLayout()
        pw_lbl = QLabel("Temp Password:")
        pw_lbl.setFixedWidth(105)
        self.spin_pw_len = QSpinBox()
        self.spin_pw_len.setRange(8, 64)
        self.spin_pw_len.setValue(16)
        self.spin_pw_len.setFixedWidth(60)
        self.spin_pw_len.setToolTip("Temporary password character length (8-64)")

        self.txt_password = QLineEdit()
        self.txt_password.setReadOnly(True)
        self.txt_password.setStyleSheet("font-family: Consolas, monospace; color: #4ade80;")

        self.btn_gen_pw = QPushButton("🔐 New")
        self.btn_gen_pw.clicked.connect(self._generate_password)
        self.btn_copy_pw = QPushButton("📋")
        self.btn_copy_pw.setToolTip("Copy Temporary Password")
        self.btn_copy_pw.clicked.connect(lambda: self._copy_text(self.txt_password.text(), "Temp Password"))
        self.btn_insert_pw = QPushButton("📥")
        self.btn_insert_pw.setToolTip("Insert Temporary Password into Note")
        self.btn_insert_pw.clicked.connect(lambda: self._insert_text(self.txt_password.text()))

        for w in (pw_lbl, self.spin_pw_len, self.txt_password, self.btn_gen_pw, self.btn_copy_pw, self.btn_insert_pw):
            pw_row.addWidget(w)
        gen_layout.addLayout(pw_row)

        # UUID Row
        uuid_row = QHBoxLayout()
        uuid_lbl = QLabel("UUID v4:")
        uuid_lbl.setFixedWidth(105)
        self.txt_uuid = QLineEdit()
        self.txt_uuid.setReadOnly(True)
        self.txt_uuid.setStyleSheet("font-family: Consolas, monospace; color: #7dd3fc;")

        self.btn_gen_uuid = QPushButton("🆔 New")
        self.btn_gen_uuid.clicked.connect(self._generate_uuid)
        self.btn_copy_uuid = QPushButton("📋")
        self.btn_copy_uuid.setToolTip("Copy UUID v4")
        self.btn_copy_uuid.clicked.connect(lambda: self._copy_text(self.txt_uuid.text(), "UUID v4"))
        self.btn_insert_uuid = QPushButton("📥")
        self.btn_insert_uuid.setToolTip("Insert UUID v4 into Note")
        self.btn_insert_uuid.clicked.connect(lambda: self._insert_text(self.txt_uuid.text()))

        for w in (uuid_lbl, self.txt_uuid, self.btn_gen_uuid, self.btn_copy_uuid, self.btn_insert_uuid):
            uuid_row.addWidget(w)
        gen_layout.addLayout(uuid_row)

        # Timestamp Row
        ts_row = QHBoxLayout()
        ts_lbl = QLabel("Local + UTC:")
        ts_lbl.setFixedWidth(105)
        self.txt_timestamp = QLineEdit()
        self.txt_timestamp.setReadOnly(True)
        self.txt_timestamp.setStyleSheet("font-family: Consolas, monospace; color: #c4b5fd;")

        self.btn_gen_ts = QPushButton("🕒 Now")
        self.btn_gen_ts.clicked.connect(self._refresh_timestamp)
        self.btn_copy_ts = QPushButton("📋")
        self.btn_copy_ts.setToolTip("Copy Local + UTC Timestamp")
        self.btn_copy_ts.clicked.connect(lambda: self._copy_text(self.txt_timestamp.text(), "Local/UTC Timestamp"))
        self.btn_insert_ts = QPushButton("📥")
        self.btn_insert_ts.setToolTip("Insert Local + UTC Timestamp into Note")
        self.btn_insert_ts.clicked.connect(lambda: self._insert_text(self.txt_timestamp.text()))

        for w in (ts_lbl, self.txt_timestamp, self.btn_gen_ts, self.btn_copy_ts, self.btn_insert_ts):
            ts_row.addWidget(w)
        gen_layout.addLayout(ts_row)
        tab2_layout.addWidget(gen_group)

        # AI Quick Drafts (Local Ollama)
        ai_drafts_group = QGroupBox("AI Quick Drafts (Local Ollama)", self.tab_generators)
        drafts_layout = QVBoxLayout(ai_drafts_group)
        drafts_layout.setSpacing(8)

        # 1. Read-Only Command / KQL
        cmd_header_row = QHBoxLayout()
        cmd_lbl = QLabel("Read-Only Command / KQL:", ai_drafts_group)
        cmd_lbl.setStyleSheet("color: #7dd3fc; font-weight: 600;")
        cmd_header_row.addWidget(cmd_lbl)

        self.cmb_cmd_target = QComboBox(ai_drafts_group)
        self.cmb_cmd_target.addItems(["PowerShell", "CMD", "KQL"])
        cmd_header_row.addWidget(self.cmb_cmd_target)

        self.lbl_cmd_entity_chip = QLabel("Entity: none", ai_drafts_group)
        self.lbl_cmd_entity_chip.setStyleSheet(
            "color: #a5f3fc; background: rgba(56, 189, 248, 0.12); "
            "border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 8px; "
            "padding: 2px 8px; font-size: 8.5pt;"
        )
        cmd_header_row.addWidget(self.lbl_cmd_entity_chip)
        cmd_header_row.addStretch()
        drafts_layout.addLayout(cmd_header_row)

        cmd_input_row = QHBoxLayout()
        self.txt_cmd_goal = QLineEdit(ai_drafts_group)
        self.txt_cmd_goal.setPlaceholderText(
            "Goal (e.g., check sign-in failures last 24h, inspect mailbox forwarding rules...)"
        )
        cmd_input_row.addWidget(self.txt_cmd_goal, 1)

        self.btn_gen_cmd = QPushButton("💻 Generate", ai_drafts_group)
        self.btn_gen_cmd.clicked.connect(self._on_generate_command_clicked)
        cmd_input_row.addWidget(self.btn_gen_cmd)

        self.btn_copy_cmd = QPushButton("📋 Copy", ai_drafts_group)
        self.btn_copy_cmd.clicked.connect(
            lambda: self._copy_text(self.txt_cmd_preview.toPlainText(), "Read-Only Command")
        )
        cmd_input_row.addWidget(self.btn_copy_cmd)

        self.btn_insert_cmd = QPushButton("📥 Insert", ai_drafts_group)
        self.btn_insert_cmd.clicked.connect(
            lambda: self._insert_text(self.txt_cmd_preview.toPlainText())
        )
        cmd_input_row.addWidget(self.btn_insert_cmd)
        drafts_layout.addLayout(cmd_input_row)

        self.txt_cmd_preview = QPlainTextEdit(ai_drafts_group)
        self.txt_cmd_preview.setReadOnly(True)
        self.txt_cmd_preview.setMaximumHeight(78)
        self.txt_cmd_preview.setStyleSheet("font-family: Consolas, monospace; color: #93c5fd;")
        install_iridescent_scrollbars(
            self.txt_cmd_preview,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        drafts_layout.addWidget(self.txt_cmd_preview)

        # 2. Missing-Info Follow-Up
        fu_row = QHBoxLayout()
        fu_lbl = QLabel("Missing-Info Follow-Up:", ai_drafts_group)
        fu_lbl.setStyleSheet("color: #7dd3fc; font-weight: 600;")
        fu_row.addWidget(fu_lbl)

        self.cmb_followup_lang = QComboBox(ai_drafts_group)
        self.cmb_followup_lang.addItems(["EN", "FR-CA"])
        self.cmb_followup_lang.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_followup_lang.setMinimumWidth(96)
        if self.cmb_followup_lang.view() is not None:
            self.cmb_followup_lang.view().setMinimumWidth(96)
            self.cmb_followup_lang.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        fu_row.addWidget(self.cmb_followup_lang)

        self.btn_gen_followup = QPushButton("💬 Draft Follow-Up", ai_drafts_group)
        self.btn_gen_followup.clicked.connect(self._on_generate_followup_clicked)
        fu_row.addWidget(self.btn_gen_followup)

        self.btn_copy_followup = QPushButton("📋 Copy", ai_drafts_group)
        self.btn_copy_followup.clicked.connect(
            lambda: self._copy_text(self.txt_followup_preview.toPlainText(), "Follow-Up Message")
        )
        fu_row.addWidget(self.btn_copy_followup)

        self.btn_insert_followup = QPushButton("📥 Insert", ai_drafts_group)
        self.btn_insert_followup.clicked.connect(
            lambda: self._insert_text(self.txt_followup_preview.toPlainText())
        )
        fu_row.addWidget(self.btn_insert_followup)
        fu_row.addStretch()
        drafts_layout.addLayout(fu_row)

        self.txt_followup_preview = QPlainTextEdit(ai_drafts_group)
        self.txt_followup_preview.setReadOnly(True)
        self.txt_followup_preview.setMaximumHeight(78)
        install_iridescent_scrollbars(
            self.txt_followup_preview,
            horizontal_policy=Qt.ScrollBarAsNeeded,
            vertical_policy=Qt.ScrollBarAsNeeded,
        )
        drafts_layout.addWidget(self.txt_followup_preview)

        tab2_layout.addWidget(ai_drafts_group, 1)
        self.tabs.addTab(self.tab_generators, "⚙️ IT Generators")

        # ------------------------------------------------------------------
        # Tab 3: Decoders & Token Inspector
        # ------------------------------------------------------------------
        self.tab_decoders = DecodersTabWidget(
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_open_help=self._open_tab_help,
            on_feedback=self._set_feedback,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_decoders, "🔐 Decoders & Token Inspector")

        # ------------------------------------------------------------------
        # Tab 4: Network, Subnet & DNS
        # ------------------------------------------------------------------
        self.tab_network = NetworkDnsTabWidget(
            probe_service=self._network_probe_service,
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_open_help=self._open_tab_help,
            on_feedback=self._set_feedback,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_network, "🌐 Network, Subnet & DNS")

        # ------------------------------------------------------------------
        # Tab 5: Email Header Analyzer
        # ------------------------------------------------------------------
        self.tab_mail_headers = MailHeadersTabWidget(
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_send_to_network=self._send_target_to_network_tab,
            on_open_help=self._open_tab_help,
            on_feedback=self._set_feedback,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_mail_headers, "📧 Email Header Analyzer")

        # ------------------------------------------------------------------
        # Tab 6: Error & Event Lookup
        # ------------------------------------------------------------------
        self.tab_error_catalog = ErrorCatalogTabWidget(
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_ask_ollama=self._ask_ollama_for_error_code,
            on_open_help=self._open_tab_help,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_error_catalog, "📚 Error & Event Lookup")

        # ------------------------------------------------------------------
        # Tab 7: Read-Only Command Library
        # ------------------------------------------------------------------
        self.tab_commands = CommandLibraryTabWidget(
            settings_service=self._settings_service,
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_open_help=self._open_tab_help,
            on_feedback=self._set_feedback,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_commands, "💻 Read-Only Command Library")

        # ------------------------------------------------------------------
        # Tab 8: 📚Dictionary (Last Tab)
        # ------------------------------------------------------------------
        self.tab_dictionary = DictionaryTabWidget(
            on_copy=self._copy_text,
            on_insert=self._insert_text if self._on_insert_text is not None else None,
            on_open_help=self._open_tab_help,
            language=self._insert_language,
            parent=self.tabs,
        )
        self.tabs.addTab(self.tab_dictionary, "📚Dictionary")

        # Bottom Status & Close row
        bottom = QHBoxLayout()
        self.lbl_feedback = QLabel("Ready — double-click any extracted entity to copy.", self)
        self.lbl_feedback.setProperty("cyberStaticText", True)
        self.lbl_feedback.setStyleSheet("color: #94a3b8; padding: 2px 6px;")
        bottom.addWidget(self.lbl_feedback, 1)

        self.btn_close = QPushButton("Close", self)
        self.btn_close.setObjectName("btnCancel")
        self.btn_close.clicked.connect(self.accept)
        bottom.addWidget(self.btn_close)
        layout.addLayout(bottom)

        QShortcut(QKeySequence("Escape"), self, self.reject)
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        self._sync_draft_insert_buttons()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
            chrome = getattr(self, "_cyber_popup_chrome", None)
            if chrome is not None:
                chrome._sync_chrome_geometry()
            animate_dialog_show(self)

    def closeEvent(self, event) -> None:
        self._shutdown_workers()
        super().closeEvent(event)

    def accept(self) -> None:
        self._shutdown_workers()
        super().accept()

    def reject(self) -> None:
        self._shutdown_workers()
        super().reject()

    def _shutdown_workers(self) -> None:
        self._closing = True
        self._request_id += 1
        self._health_request_id += 1
        self._ai_request_id += 1
        self._ai_in_flight = False
        stop_ollama_worker(self._health_worker)
        self._health_worker = None
        stop_ollama_worker(self._ai_worker)
        self._ai_worker = None
        if self._help_dialog is not None:
            help_dlg = self._help_dialog
            self._help_dialog = None
            try:
                help_dlg.close()
                help_dlg.deleteLater()
            except RuntimeError:
                pass
        if hasattr(self, "tab_network"):
            self.tab_network.shutdown_workers()

        workers = list(self._active_workers)
        self._active_workers.clear()
        for worker in workers:
            for sig in ("completed", "failed"):
                if hasattr(worker, sig):
                    try:
                        getattr(worker, sig).disconnect()
                    except (RuntimeError, TypeError):
                        pass
            worker.requestInterruption()
            if worker.isRunning():
                if not worker.wait(200):
                    # Detach parent so QDialog teardown never crashes on still-running OS thread
                    worker.setParent(None)
                    _ORPHAN_WORKERS.add(worker)
                    worker.finished.connect(lambda w=worker: (_ORPHAN_WORKERS.discard(w), w.deleteLater()))
                    continue
            worker.deleteLater()

    # ------------------------------------------------------------------
    # Ollama Health & Async Worker Dispatch
    # ------------------------------------------------------------------

    def refresh_ollama_status(self) -> None:
        """Probe GET /api/tags asynchronously without blocking UI."""
        if self._ai_service is None or self._closing:
            return
        stop_ollama_worker(self._health_worker)
        self._health_request_id += 1
        req_id = self._health_request_id
        worker = OllamaActionWorker(
            req_id,
            lambda svc=self._ai_service: svc.check_health(timeout_s=2.0),
            parent=self,
        )
        worker.finished.connect(self._on_health_worker_finished)
        worker.failed.connect(self._on_health_worker_failed)
        self._health_worker = worker
        worker.start()

    def _on_health_worker_finished(self, request_id: int, result: Any) -> None:
        if self._closing or request_id != self._health_request_id:
            return
        online, message = result if isinstance(result, tuple) and len(result) == 2 else (False, "Ollama Offline — Instant regex active")
        self._apply_ollama_health(bool(online), str(message))

    def _on_health_worker_failed(self, request_id: int, _error_msg: str) -> None:
        if self._closing or request_id != self._health_request_id:
            return
        self._apply_ollama_health(False, "Ollama Offline — Instant regex active")

    def _on_health_probe_completed(self, request_id: int, online: bool, message: str) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._apply_ollama_health(online, message)

    def _apply_ollama_health(self, online: bool, message: str) -> None:
        self._ollama_online = bool(online)
        if online:
            self.lbl_ollama_status.setText(f"● {message}")
            self.lbl_ollama_status.setToolTip(message)
            self.lbl_ollama_status.setStyleSheet(
                "color: #34d399; background: rgba(16, 185, 129, 0.14); "
                "border: 1px solid rgba(52, 211, 153, 0.45); border-radius: 10px; "
                "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
            )
        else:
            self.lbl_ollama_status.setText("○ Ollama Offline — Instant regex active")
            self.lbl_ollama_status.setToolTip(message)
            self.lbl_ollama_status.setStyleSheet(
                "color: #fbbf24; background: rgba(245, 158, 11, 0.12); "
                "border: 1px solid rgba(245, 158, 11, 0.40); border-radius: 10px; "
                "padding: 3px 10px; font-size: 8.5pt; font-weight: 600;"
            )
        self._sync_ai_buttons()

    def _sync_ai_buttons(self) -> None:
        enabled = self._ai_service is not None and self._ollama_online is not False
        _, sel_val = self._selected_entity()
        can_run = enabled and not self._ai_in_flight
        self.btn_ai_classify.setEnabled(can_run)
        self.btn_scan_clipboard.setEnabled(can_run)
        self.btn_explain_selected.setEnabled(can_run and bool(sel_val))
        self.btn_gen_cmd.setEnabled(enabled)
        self.btn_gen_followup.setEnabled(enabled)
        if hasattr(self, "tab_error_catalog"):
            self.tab_error_catalog.set_ollama_available(enabled)

    def _restore_ai_action_buttons(self) -> None:
        self._ai_in_flight = False
        self.btn_ai_classify.setText("✨ AI Classify")
        self.btn_scan_clipboard.setText("📸 Scan Clipboard")
        self.btn_explain_selected.setText("🔍 Explain Selected")

    def _retire_worker(self, worker: QThread) -> None:
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        if not self._closing:
            worker.deleteLater()

    def _run_ai_task(self, task_kind: str, status_msg: str, fn: Callable[[], Any]) -> Optional[int]:
        if self._closing or self._ai_service is None:
            return None
        self._request_id += 1
        req_id = self._request_id
        self._set_feedback(status_msg, "#7dd3fc")
        worker = QuickToolsAiWorker(req_id, task_kind, fn, parent=self)
        worker.completed.connect(self._on_ai_completed)
        worker.failed.connect(self._on_ai_failed)
        worker.finished.connect(lambda w=worker: self._retire_worker(w))
        self._active_workers.append(worker)
        worker.start()
        return req_id

    # ------------------------------------------------------------------
    # Tab 1: Entity Population, Selection & Inline Company Lookup
    # ------------------------------------------------------------------

    def _populate_entities(self) -> None:
        query = self.txt_filter.text().strip().lower()
        _, prev_val = self._selected_entity()
        self.entity_list.clear()
        total = 0
        restore_row = 0
        for key, label in self._CATEGORY_LABELS:
            values = self._entities.get(key, [])
            for val in values:
                role = self._entity_roles.get((key, val), "")
                if (
                    query
                    and query not in val.lower()
                    and query not in label.lower()
                    and query not in role.lower()
                ):
                    continue
                role_suffix = f"  [{role}]" if role else ""
                item = QListWidgetItem(f"{label}:  {val}{role_suffix}")
                item.setData(Qt.UserRole, (key, val))
                self.entity_list.addItem(item)
                if prev_val and val == prev_val:
                    restore_row = total
                total += 1
        self.lbl_entity_count.setText(f"{total} found")
        if total > 0:
            self.entity_list.setCurrentRow(restore_row)
        else:
            empty = QListWidgetItem("No matching technical entities detected in the current note.")
            empty.setFlags(Qt.NoItemFlags)
            self.entity_list.addItem(empty)
        self._on_entity_selection_changed()

    def _selected_entity(self) -> tuple[str, str]:
        item = self.entity_list.currentItem()
        if not item:
            return "", ""
        data = item.data(Qt.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            return str(data[0]), str(data[1])
        return "", ""

    def _on_entity_selection_changed(self) -> None:
        self._sync_entity_buttons()
        self._sync_ai_buttons()
        self._sync_cmd_entity_chip()
        self._refresh_company_match_strip()
        self._sync_route_button_and_placeholders()

    def _on_insert_language_changed(self, _idx: int) -> None:
        self._insert_language = str(self.cmb_insert_lang.currentData() or "en")
        for attr in ("tab_decoders", "tab_network", "tab_mail_headers", "tab_error_catalog", "tab_commands", "tab_dictionary"):
            tab_w = getattr(self, attr, None)
            if tab_w is not None and hasattr(tab_w, "set_language"):
                tab_w.set_language(self._insert_language)
        if self._help_dialog is not None:
            try:
                self._help_dialog.select_tab(
                    self._help_dialog._tab_key,
                    language=self._insert_language,
                    theme_mode=getattr(self, "_theme_mode", "dark"),
                )
            except RuntimeError:
                self._help_dialog = None

    def _on_refresh_note_clicked(self) -> None:
        if self._note_provider is None:
            return
        fresh = self._note_provider()
        self.refresh_from_note(fresh)
        self._set_feedback("✓ Refreshed entities from active ticket note.", "#34d399")

    def refresh_from_note(self, note_text: str) -> None:
        """Updates note snapshot, re-runs instant regex extraction, and refreshes cross-tab defaults."""
        self._note_text = normalize_qt_text(note_text or "")
        self._entities = TechToolsService.extract_entities(self._note_text)
        self._populate_entities()
        self._seed_cross_tab_defaults()

    def _clear_help_dialog_ref(self, *_args) -> None:
        self._help_dialog = None

    def _open_tab_help(self, tab_key: str) -> QuickToolsHelpDialog:
        existing = self._help_dialog
        if existing is not None:
            try:
                existing.select_tab(
                    tab_key,
                    language=self._insert_language,
                    theme_mode=getattr(self, "_theme_mode", "dark"),
                )
                if existing.isMinimized():
                    existing.showNormal()
                existing.show()
                existing.raise_()
                existing.activateWindow()
                return existing
            except RuntimeError:
                self._help_dialog = None

        dlg = QuickToolsHelpDialog(
            tab_key=tab_key,
            language=self._insert_language,
            theme_mode=getattr(self, "_theme_mode", "dark"),
            parent=self,
        )
        dlg.finished.connect(self._clear_help_dialog_ref)
        dlg.destroyed.connect(self._clear_help_dialog_ref)
        self._help_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _open_current_tab_help(self) -> None:
        idx = self.tabs.currentIndex()
        key = self._TAB_KEYS[idx] if 0 <= idx < len(self._TAB_KEYS) else "entities"
        self._open_tab_help(key)

    def _seed_cross_tab_defaults(self) -> None:
        emails = self._entities.get("emails") or []
        guids = self._entities.get("guids") or []
        ips = self._entities.get("ips") or []
        hosts = self._entities.get("hostnames") or []
        macs = self._entities.get("macs") or []
        domain = emails[0].rsplit("@", 1)[1] if emails and "@" in emails[0] else ""
        if hasattr(self, "tab_commands"):
            self.tab_commands.set_placeholders(
                upn=emails[0] if emails else "",
                guid=guids[0] if guids else "",
                ip=ips[0] if ips else "",
                hostname=hosts[0] if hosts else "",
                domain=domain,
            )
        if hasattr(self, "tab_network"):
            self.tab_network.prefill_target(ips[0] if ips else domain, mac=macs[0] if macs else "")

    def _sync_route_button_and_placeholders(self) -> None:
        if not hasattr(self, "btn_route_entity"):
            return
        key, val = self._selected_entity()
        if not val:
            self.btn_route_entity.setEnabled(False)
            self.btn_route_entity.setText("Open in Tab →")
            return
        self.btn_route_entity.setEnabled(True)
        if key in ("error_codes", "event_ids"):
            self.btn_route_entity.setText("Open in Errors →")
        elif key in ("ips", "macs"):
            self.btn_route_entity.setText("Open in Network →")
        elif key == "jwts" or (key == "urls" and is_safelink_or_redirect(val)):
            self.btn_route_entity.setText("Open in Decoders →")
        elif key == "urls":
            self.btn_route_entity.setText("Open in Network →")
        elif key in ("emails", "guids", "hostnames"):
            self.btn_route_entity.setText("Open in Commands →")
        else:
            self.btn_route_entity.setText("Open in Decoders →")

    def _route_selected_entity_to_tab(self) -> None:
        key, val = self._selected_entity()
        if not val:
            return
        if key in ("error_codes", "event_ids"):
            self.tab_error_catalog.lookup_code(val)
            self.tabs.setCurrentIndex(5)
        elif key == "ips":
            self.tab_network.prefill_target(val)
            self.tabs.setCurrentIndex(3)
        elif key == "macs":
            self.tab_network.prefill_target(mac=val)
            self.tabs.setCurrentIndex(3)
        elif key == "jwts":
            self.tab_decoders.load_input(val, mode="jwt")
            self.tabs.setCurrentIndex(2)
        elif key == "urls" and is_safelink_or_redirect(val):
            self.tab_decoders.load_input(val, mode="safelink")
            self.tabs.setCurrentIndex(2)
        elif key == "urls":
            host = (urlparse(val).hostname or "").strip()
            self.tab_network.prefill_target(host or val)
            self.tabs.setCurrentIndex(3)
        elif key == "emails":
            dom = val.rsplit("@", 1)[1] if "@" in val else ""
            self.tab_commands.set_placeholders(upn=val, domain=dom, force=True)
            self.tabs.setCurrentIndex(6)
        elif key == "guids":
            self.tab_commands.set_placeholders(guid=val, force=True)
            self.tabs.setCurrentIndex(6)
        elif key == "hostnames":
            self.tab_commands.set_placeholders(hostname=val, force=True)
            self.tabs.setCurrentIndex(6)
        else:
            self.tab_decoders.load_input(val, mode="auto")
            self.tabs.setCurrentIndex(2)

    def _send_target_to_network_tab(self, target: str) -> None:
        self.tab_network.prefill_target(target)
        self.tabs.setCurrentIndex(3)

    def _ask_ollama_for_error_code(self, code: str) -> None:
        clean = (code or "").strip()
        if not clean:
            return
        self._append_entity_dedup("error_codes", clean)
        self._populate_entities()
        for row in range(self.entity_list.count()):
            data = self.entity_list.item(row).data(Qt.UserRole)
            if isinstance(data, tuple) and len(data) == 2 and str(data[1]).lower() == clean.lower():
                self.entity_list.setCurrentRow(row)
                break
        self.tabs.setCurrentIndex(0)
        self._on_explain_selected_clicked()

    def _sync_entity_buttons(self) -> None:
        key, val = self._selected_entity()
        has_sel = bool(val)
        self.btn_copy_entity.setEnabled(has_sel)
        self.btn_insert_entity.setEnabled(has_sel and self._on_insert_text is not None)

        has_upn = bool(self._entities.get("emails"))
        has_guid = bool(self._entities.get("guids"))
        can_send = self._on_send_to_m365 is not None and (
            key in ("emails", "guids") or has_upn or has_guid
        )
        self.btn_send_m365.setEnabled(can_send)

    def _sync_cmd_entity_chip(self) -> None:
        _, val = self._selected_entity()
        if val:
            short = val if len(val) <= 32 else val[:29] + "..."
            self.lbl_cmd_entity_chip.setText(f"Target: {short}")
            self.lbl_cmd_entity_chip.setToolTip(f"Selected entity injected into command request: {val}")
        else:
            self.lbl_cmd_entity_chip.setText("Entity: none")
            self.lbl_cmd_entity_chip.setToolTip("Select an entity on Tab 1 to inject it automatically")

    def _sync_draft_insert_buttons(self) -> None:
        can_insert = self._on_insert_text is not None
        self.btn_insert_ai_result.setEnabled(can_insert and bool(self.txt_ai_result.toPlainText().strip()))
        self.btn_insert_cmd.setEnabled(can_insert and bool(self.txt_cmd_preview.toPlainText().strip()))
        self.btn_insert_followup.setEnabled(
            can_insert and bool(self.txt_followup_preview.toPlainText().strip())
        )

    def _refresh_company_match_strip(self) -> None:
        self._matched_company = None
        self._unmatched_lookup = (None, None)

        _, val = self._selected_entity()
        if not val or self._company_service is None:
            self.company_strip.setVisible(False)
            return

        key_type, lookup_val = extract_company_lookup_key(val)
        if not key_type or not lookup_val:
            self.company_strip.setVisible(False)
            return

        if key_type == "domain" and is_consumer_domain(lookup_val):
            self.lbl_company_match.setText(
                f"🏢 Personal/generic domain ({lookup_val}) — skipped for Company lookup"
            )
            self.lbl_company_match.setStyleSheet("color: #94a3b8; font-style: italic;")
            for btn in (
                self.btn_assign_company,
                self.btn_open_company,
                self.btn_open_company_m365,
                self.btn_add_company,
            ):
                btn.setVisible(False)
            self.company_strip.setVisible(True)
            return

        company = self._company_service.find_company_by_lookup_key(key_type, lookup_val)
        if company is not None:
            self._matched_company = company
            vip_tag = " [⭐ VIP]" if company.get("is_vip") else ""
            badge = company.get("primary_domain") or company.get("tenant_id") or lookup_val
            self.lbl_company_match.setText(
                f"🏢 Matched: {company.get('display_name', '')}{vip_tag} ({badge})"
            )
            self.lbl_company_match.setStyleSheet("color: #34d399; font-weight: 700;")
            self.btn_assign_company.setVisible(True)
            self.btn_assign_company.setEnabled(self._on_assign_company is not None)
            self.btn_open_company.setVisible(True)
            self.btn_open_company.setEnabled(self._on_open_company_directory is not None)
            self.btn_open_company_m365.setVisible(True)
            self.btn_open_company_m365.setEnabled(self._on_open_m365_company is not None)
            self.btn_add_company.setVisible(False)
            self.company_strip.setVisible(True)
            return

        self._unmatched_lookup = (key_type, lookup_val)
        self.lbl_company_match.setText(f"🏢 Not in Directory: {lookup_val}")
        self.lbl_company_match.setStyleSheet("color: #fbbf24; font-weight: 600;")
        self.btn_assign_company.setVisible(False)
        self.btn_open_company.setVisible(False)
        self.btn_open_company_m365.setVisible(False)
        self.btn_add_company.setVisible(True)
        self.btn_add_company.setEnabled(True)
        self.company_strip.setVisible(True)

    # ------------------------------------------------------------------
    # Company Strip Actions
    # ------------------------------------------------------------------

    def _on_assign_company_clicked(self) -> None:
        if self._matched_company is None or self._on_assign_company is None:
            return
        name = str(self._matched_company.get("display_name") or "").strip()
        if not name:
            return
        self._on_assign_company(name)
        self._set_feedback(f"✓ Assigned '{name}' to active ticket.", "#34d399")

    def _on_open_company_clicked(self) -> None:
        if self._matched_company is None or self._on_open_company_directory is None:
            return
        cid = str(self._matched_company.get("company_id") or "").strip()
        if not cid:
            return
        self._on_open_company_directory(cid)
        self.accept()

    def _on_open_company_m365_clicked(self) -> None:
        if self._matched_company is None or self._on_open_m365_company is None:
            return
        cid = str(self._matched_company.get("company_id") or "").strip()
        if not cid:
            return
        self._on_open_m365_company(cid)
        self.accept()

    def _on_add_company_clicked(self) -> None:
        if self._company_service is None:
            return
        key_type, lookup_val = self._unmatched_lookup
        dlg = QuickAddCompanyDialog(
            self._company_service,
            initial_primary_domain=lookup_val or "" if key_type == "domain" else "",
            initial_tenant_id=lookup_val or "" if key_type == "tenant_id" else "",
            parent=self,
        )
        if dlg.exec() and dlg.created_company is not None:
            self._refresh_company_match_strip()
            self._set_feedback(
                f"✓ Added '{dlg.created_company.get('display_name', '')}' to Directory!",
                "#34d399",
            )

    # ------------------------------------------------------------------
    # Tab 1 & Tab 2 AI Actions
    # ------------------------------------------------------------------

    def _append_entity_dedup(self, key: str, value: str, *, role: str = "") -> None:
        clean_val = (value or "").strip()
        if not clean_val:
            return
        bucket = self._entities.setdefault(key, [])
        existing_by_lower = {item.lower(): item for item in bucket}
        canonical = existing_by_lower.get(clean_val.lower())
        if canonical is None:
            bucket.append(clean_val)
            canonical = clean_val
        if role:
            self._entity_roles[(key, canonical)] = role

    def _build_regex_entity_payload(self) -> list[dict[str, str]]:
        return [
            {"category": self._KEY_TO_AI_CATEGORY.get(k, k), "value": v}
            for k, vals in self._entities.items()
            for v in vals
        ]

    def _apply_merged_entities(self, merged: list[dict[str, Any]]) -> None:
        for item in merged:
            mapped_key = self._AI_CATEGORY_TO_KEY.get(str(item.get("category", "")), "hostnames")
            self._append_entity_dedup(
                mapped_key,
                str(item.get("value", "")),
                role=str(item.get("role", "")),
            )
        self._populate_entities()

    def _dispatch_tab1_ai_action(
        self,
        task_kind: str,
        busy_button: QPushButton,
        busy_text: str,
        status_msg: str,
        fn: Callable[[], Any],
    ) -> Optional[int]:
        if (
            self._closing
            or self._ai_service is None
            or self._ollama_online is False
            or self._ai_in_flight
        ):
            return None
        stop_ollama_worker(self._ai_worker)
        self._ai_request_id += 1
        req_id = self._ai_request_id
        self._ai_in_flight = True
        busy_button.setText(busy_text)
        self._sync_ai_buttons()
        self._set_feedback(status_msg, "#7dd3fc")

        worker = OllamaActionWorker(req_id, fn, parent=self)
        if task_kind == "classify":
            worker.finished.connect(self._on_classify_completed)
            worker.failed.connect(self._on_classify_failed)
        elif task_kind == "scan_clipboard":
            worker.finished.connect(self._on_scan_clipboard_completed)
            worker.failed.connect(self._on_tab1_ai_failed)
        elif task_kind == "explain":
            worker.finished.connect(self._on_explain_completed)
            worker.failed.connect(self._on_tab1_ai_failed)
        self._ai_worker = worker
        worker.start()
        return req_id

    def _on_ai_classify_clicked(self) -> None:
        if self._ai_service is None:
            return
        regex_payload = self._build_regex_entity_payload()
        note = normalize_qt_text(self._note_text)
        svc = self._ai_service
        self._dispatch_tab1_ai_action(
            "classify",
            self.btn_ai_classify,
            "Classifying...",
            "Ollama: classifying entities & extracting indicators...",
            lambda: svc.classify_note_entities(note, regex_payload),
        )

    def _on_classify_completed(self, request_id: int, result: Any) -> None:
        if self._closing or request_id != self._ai_request_id:
            return
        self._restore_ai_action_buttons()
        model_name = self._ai_service.model if self._ai_service is not None else "qwen3.5:4b"
        self._apply_ollama_health(True, f"Ollama Ready ({model_name})")

        if not isinstance(result, EntityClassificationResult):
            self._set_feedback("Unexpected classification payload from Ollama.", "#f87171")
            return

        merged = merge_classified_entities(self._build_regex_entity_payload(), result)
        self._apply_merged_entities(merged)

        hint = (result.missing_info_hint or "").strip()
        if hint:
            self._show_ai_result_panel("AI Classification Notes", hint)
            self._set_feedback(f"✓ Classified — {hint}", "#34d399")
        else:
            self._set_feedback("✓ Entities classified via Ollama.", "#34d399")

    def _on_classify_failed(self, request_id: int, error_msg: str) -> None:
        self._on_tab1_ai_failed(request_id, error_msg)

    def _on_tab1_ai_failed(self, request_id: int, error_msg: str) -> None:
        if self._closing or request_id != self._ai_request_id:
            return
        self._restore_ai_action_buttons()
        lowered = (error_msg or "").lower()
        if "unreachable" in lowered or "offline" in lowered or "timed out" in lowered or "refused" in lowered:
            self._apply_ollama_health(False, "Ollama Offline — Instant regex active")
        else:
            self._sync_ai_buttons()
        self._set_feedback(f"Ollama offline/error: {error_msg}", "#f87171")

    def _on_scan_clipboard_clicked(self) -> None:
        if self._closing or self._ai_service is None or self._ollama_online is False or self._ai_in_flight:
            return
        cb = QApplication.clipboard()
        img: QImage = cb.image() if cb is not None else QImage()
        if img is None or img.isNull():
            self._set_feedback(
                "No image found in clipboard — take a snip with Win+Shift+S first",
                "#f59e0b",
            )
            return
        img_bytes = encode_clipboard_image_png(img, max_edge=MAX_CLIPBOARD_IMAGE_EDGE)
        if not img_bytes:
            self._set_feedback(
                "No image found in clipboard — take a snip with Win+Shift+S first",
                "#f59e0b",
            )
            return
        svc = self._ai_service
        self._dispatch_tab1_ai_action(
            "scan_clipboard",
            self.btn_scan_clipboard,
            "Scanning...",
            "Scanning clipboard image...",
            lambda: svc.scan_clipboard_image(img_bytes),
        )

    def _on_scan_clipboard_completed(self, request_id: int, result: Any) -> None:
        if self._closing or request_id != self._ai_request_id:
            return
        self._restore_ai_action_buttons()
        model_name = self._ai_service.model if self._ai_service is not None else "qwen3.5:4b"
        self._apply_ollama_health(True, f"Ollama Ready ({model_name})")

        if not isinstance(result, ClipboardVisionTriageResult):
            self._set_feedback("Unexpected clipboard vision payload from Ollama.", "#f87171")
            return

        merged = merge_vision_entities(self._build_regex_entity_payload(), result)
        self._apply_merged_entities(merged)
        self._show_ai_result_panel(
            "📸 Clipboard Vision Triage",
            format_vision_triage_note(result),
        )
        self._set_feedback("✓ Clipboard screenshot analyzed via Ollama.", "#34d399")

    def _on_explain_selected_clicked(self) -> None:
        if self._closing or self._ai_service is None or self._ollama_online is False or self._ai_in_flight:
            return
        _, val = self._selected_entity()
        if not val:
            self._set_feedback("Select an entity first.", "#f59e0b")
            return
        note = normalize_qt_text(self._note_text)
        hints = (
            self._m365_catalog_hints
            if self._m365_catalog_hints is not None
            else load_verified_m365_catalog_hints()
        )
        svc = self._ai_service
        self._dispatch_tab1_ai_action(
            "explain",
            self.btn_explain_selected,
            "Explaining...",
            "Explaining selected item...",
            lambda: svc.explain_selected_item(val, note, m365_catalog_hints=hints),
        )

    def _on_explain_completed(self, request_id: int, result: Any) -> None:
        if self._closing or request_id != self._ai_request_id:
            return
        self._restore_ai_action_buttons()
        model_name = self._ai_service.model if self._ai_service is not None else "qwen3.5:4b"
        self._apply_ollama_health(True, f"Ollama Ready ({model_name})")

        if not isinstance(result, SelectedEntityExplainResult):
            self._set_feedback("Unexpected explanation payload from Ollama.", "#f87171")
            return

        self._show_ai_result_panel(
            f"🔍 Explain: {result.item}",
            format_explain_note(result),
        )
        self._set_feedback("✓ Explanation ready.", "#34d399")

    def _on_generate_command_clicked(self) -> None:
        if self._ai_service is None:
            return
        goal = self.txt_cmd_goal.text().strip()
        if not goal:
            self._set_feedback("Enter a diagnostic command goal first.", "#f59e0b")
            return
        target_kind = self.cmb_cmd_target.currentText() or "PowerShell"
        _, sel_val = self._selected_entity()
        self._run_ai_task(
            "command",
            f"Ollama: drafting read-only {target_kind} command...",
            lambda: self._ai_service.generate_readonly_command(
                goal,
                selected_entity=sel_val,
                target_kind=target_kind,  # type: ignore[arg-type]
            ),
        )

    def _on_generate_followup_clicked(self) -> None:
        if self._ai_service is None:
            return
        lang = self.cmb_followup_lang.currentText() or "EN"
        note = self._note_text
        self._run_ai_task(
            "followup",
            f"Ollama: drafting {lang} missing-info follow-up...",
            lambda: self._ai_service.generate_missing_info_followup(
                note,
                language=lang,  # type: ignore[arg-type]
            ),
        )

    def _on_ai_completed(self, request_id: int, task_kind: str, result: Any) -> None:
        if self._closing or request_id != self._request_id:
            return
        self._apply_ollama_health(True, f"Ollama Ready ({result.__class__.__name__})")
        self.lbl_ollama_status.setText("● Ollama Ready (qwen3.5:4b)")

        if task_kind == "command" and isinstance(result, QuickDraftResult):
            text = result.output_text.strip()
            if result.safety_note.strip():
                text = f"{text}\n# {result.safety_note.strip()}" if text else result.safety_note.strip()
            self.txt_cmd_preview.setPlainText(text)
            self._sync_draft_insert_buttons()
            self._set_feedback("✓ Read-only command draft ready.", "#34d399")
            return

        if task_kind == "followup" and isinstance(result, QuickDraftResult):
            self.txt_followup_preview.setPlainText(result.output_text.strip())
            self._sync_draft_insert_buttons()
            self._set_feedback("✓ Follow-up draft ready.", "#34d399")

    def _on_ai_failed(self, request_id: int, _task_kind: str, error_msg: str) -> None:
        if self._closing or request_id != self._request_id:
            return
        lowered = error_msg.lower()
        if "unreachable" in lowered or "offline" in lowered or "timed out" in lowered:
            self._apply_ollama_health(False, error_msg)
        self._set_feedback(f"Ollama offline/error: {error_msg}", "#f87171")

    def _show_ai_result_panel(self, title: str, content: str) -> None:
        self.lbl_ai_result_title.setText(title)
        self.txt_ai_result.setPlainText(content)
        self.ai_result_panel.setVisible(True)
        self._sync_draft_insert_buttons()

    # ------------------------------------------------------------------
    # Existing Instant Copy, Insert, M365 Routing & Generators
    # ------------------------------------------------------------------

    def _set_feedback(self, msg: str, color: str = "#34d399") -> None:
        self.lbl_feedback.setText(msg)
        self.lbl_feedback.setStyleSheet(f"color: {color}; font-weight: bold; padding: 2px 6px;")
        pulse_widget_glow(self.lbl_feedback, color, 650)

    def _copy_text(self, text: str, label: str = "Value") -> None:
        if not text:
            return
        QApplication.clipboard().setText(text)
        self._set_feedback(f"✓ Copied {label} to clipboard!")

    def _insert_text(self, text: str) -> None:
        if not text or not self._on_insert_text:
            return
        self._on_insert_text(text)
        self._set_feedback("📥 Inserted into active note editor!", "#38bdf8")

    def _copy_selected_entity(self) -> None:
        _, val = self._selected_entity()
        if val:
            self._copy_text(val, val)

    def _insert_selected_entity(self) -> None:
        _, val = self._selected_entity()
        if val:
            self._insert_text(val)

    def _send_to_m365_clicked(self) -> None:
        if not self._on_send_to_m365:
            return
        key, val = self._selected_entity()
        upn = val if key == "emails" else (self._entities["emails"][0] if self._entities.get("emails") else "")
        guid = val if key == "guids" else (self._entities["guids"][0] if self._entities.get("guids") else "")
        if not upn and not guid:
            return
        self._on_send_to_m365(upn, guid)
        self.accept()

    def _generate_password(self) -> None:
        self.txt_password.setText(TechToolsService.generate_temp_password(self.spin_pw_len.value()))

    def _generate_uuid(self) -> None:
        self.txt_uuid.setText(TechToolsService.generate_uuid())

    def _refresh_timestamp(self) -> None:
        self.txt_timestamp.setText(TechToolsService.format_iso_timestamp()["combined"])


TechQuickToolsDialog = QuickToolsDialog
