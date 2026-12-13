"""Bilingual Summary Formatter Dialog for Ticket Resolution & PSA Export."""

from typing import Any, Callable, Dict, Optional
from PySide6.QtCore import Qt, QMimeData, QThreadPool, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from src.core.constants import APP_NAME
from src.repositories.embedding_repository import html_to_plain_text
from src.services.ai.schemas import TicketHandoff
from src.services.ollama_client import OllamaClient
from src.services.summary_formatter_service import (
    FormattedSummary,
    SummaryFormatterService,
    ParsedTicketSections,
)
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContext,
    TicketContextBuilder,
    TicketContextRequest,
)
from src.ui.components.glow_effect import apply_glow_to_buttons
from src.ui.components.translation_worker import SummaryWorker


class SummaryFormatterDialog(QDialog):
    """Interactive dialog for reviewing, editing, and copying formatted summaries in English or French."""

    PRESET_EMAIL = 0
    PRESET_PSA = 1
    PRESET_ESCALATION = 2

    def __init__(
        self,
        ticket: Dict[str, Any],
        session_service: Optional[Any] = None,
        default_lang: Optional[str] = None,
        parent: Optional[QWidget] = None,
        ai_bridge: Optional[Any] = None,
        append_to_note_callback: Optional[Callable[[str], None]] = None,
        ticket_context: Optional[TicketContext] = None,
        ollama_client: Optional[OllamaClient] = None,
    ):
        super().__init__(parent)
        self.ticket = ticket
        self.session_service = session_service
        self.ai_bridge = ai_bridge
        self._append_to_note_callback = append_to_note_callback
        self._ticket_context = ticket_context
        self._ai_task_seq = 0
        self._active_ai_task_id: Optional[str] = None
        self._active_summary_worker: Optional[SummaryWorker] = None
        self._current_subject: str = ""
        if self.ai_bridge is not None:
            self.ai_bridge.result_ready.connect(self._on_ai_result_ready)
            self.ai_bridge.error_occurred.connect(self._on_ai_error)

        # Read saved settings
        saved_settings = self.session_service.get_settings() if self.session_service else {}
        self.current_lang = default_lang or saved_settings.get("summary_default_language", "en")
        self.technician_name = saved_settings.get("technician_name", "")
        self.technician_email = saved_settings.get("technician_email", "")
        self._prefer_ollama = (
            saved_settings.get("summary_prefer_ollama", "true").strip().lower() == "true"
        )
        if ollama_client is not None:
            self._ollama_client: Optional[OllamaClient] = ollama_client
        elif self.session_service is not None:
            self._ollama_client = OllamaClient(
                base_url=saved_settings.get("ollama_base_url", "http://127.0.0.1:11434"),
                model=(
                    saved_settings.get("ollama_chat_model")
                    or saved_settings.get("ollama_model")
                    or "qwen3.5:4b"
                ),
            )
        else:
            self._ollama_client = None

        # Parse sections from ticket
        self.sections: ParsedTicketSections = SummaryFormatterService.parse_ticket(
            self.ticket,
            technician_name=self.technician_name,
            technician_email=self.technician_email,
        )

        self.setWindowTitle(f"Ticket Summary Formatter — {APP_NAME}")
        self.resize(980, 680)
        self.setMinimumSize(820, 520)

        self._setup_ui()
        self._populate_fields()
        self._update_language_ui()
        self._refresh_preview()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(10)

        # Header bar: Ticket info + Language toggle + Preset combo
        header_layout = QHBoxLayout()
        header_layout.setSpacing(12)

        # Ticket title badge
        t_num = f"#{self.sections.ticket_number}" if self.sections.ticket_number else ""
        c_name = f" — {self.sections.client_name}" if self.sections.client_name else ""
        self.lbl_ticket_info = QLabel(f"<b>Ticket:</b> {t_num}{c_name}")
        self.lbl_ticket_info.setStyleSheet("color: #4fc1ff; font-size: 13px;")
        header_layout.addWidget(self.lbl_ticket_info, 1)

        # Preset Selector
        self.lbl_preset = QLabel("Preset:")
        self.lbl_preset.setStyleSheet("font-weight: bold; color: #dcdcaa;")
        header_layout.addWidget(self.lbl_preset)

        self.combo_preset = QComboBox()
        self.combo_preset.setMinimumWidth(210)
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)
        header_layout.addWidget(self.combo_preset)

        # Language Toggle (Radio Group)
        lang_layout = QHBoxLayout()
        lang_layout.setSpacing(6)
        self.lbl_lang = QLabel("Language:")
        self.lbl_lang.setStyleSheet("font-weight: bold; color: #9cdcfe;")
        lang_layout.addWidget(self.lbl_lang)

        self.btn_lang_en = QRadioButton("🇬🇧 English")
        self.btn_lang_fr = QRadioButton("🇫🇷 Français")
        self.btn_lang_group = QButtonGroup(self)
        self.btn_lang_group.addButton(self.btn_lang_en, 0)
        self.btn_lang_group.addButton(self.btn_lang_fr, 1)

        if self.current_lang == "fr":
            self.btn_lang_fr.setChecked(True)
        else:
            self.btn_lang_en.setChecked(True)

        self.btn_lang_en.toggled.connect(self._on_language_toggled)
        lang_layout.addWidget(self.btn_lang_en)
        lang_layout.addWidget(self.btn_lang_fr)
        header_layout.addLayout(lang_layout)

        main_layout.addLayout(header_layout)

        # Audience & Ollama Enhancement Bar
        ai_bar_layout = QHBoxLayout()
        ai_bar_layout.setSpacing(10)

        self.lbl_audience = QLabel("Audience:")
        self.lbl_audience.setStyleSheet("font-weight: bold; color: #c084fc;")
        ai_bar_layout.addWidget(self.lbl_audience)

        self.combo_audience = QComboBox()
        self.combo_audience.setMinimumWidth(190)
        self.combo_audience.addItem("🏢 Internal PSA", "internal_psa")
        self.combo_audience.addItem("🚀 L2/L3 Escalation", "escalation_l2")
        self.combo_audience.addItem("✉️ Client EN", "client_en")
        self.combo_audience.addItem("✉️ Client FR", "client_fr")
        self.combo_audience.addItem("🌐 Client Bilingual", "client_bilingual")
        self.combo_audience.currentIndexChanged.connect(self._on_audience_changed)
        ai_bar_layout.addWidget(self.combo_audience)

        self.chk_prefer_ollama = QCheckBox("Enhance with Ollama")
        self.chk_prefer_ollama.setChecked(self._prefer_ollama)
        self.chk_prefer_ollama.setToolTip(
            "Use local Ollama model to synthesize structured EN/FR summaries (auto-falls back offline)"
        )
        self.chk_prefer_ollama.toggled.connect(self._on_prefer_ollama_toggled)
        ai_bar_layout.addWidget(self.chk_prefer_ollama)

        self.btn_generate_summary = QPushButton("✨ Generate Summary")
        self.btn_generate_summary.setObjectName("btnSecondary")
        self.btn_generate_summary.setToolTip(
            "Generate an audience-tailored summary using Ollama or offline template fallback"
        )
        self.btn_generate_summary.clicked.connect(self.generate_context_summary)
        ai_bar_layout.addWidget(self.btn_generate_summary)

        ai_bar_layout.addStretch()

        self.lbl_engine_badge = QLabel("📄 Template (ready)")
        self.lbl_engine_badge.setStyleSheet(
            "color: #9cdcfe; background-color: #1b2436; border: 1px solid #2e3d59; "
            "border-radius: 4px; padding: 2px 8px; font-size: 9pt;"
        )
        ai_bar_layout.addWidget(self.lbl_engine_badge)

        main_layout.addLayout(ai_bar_layout)

        # Splitter: Left (Inputs) | Right (Preview)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet("QSplitter::handle { background-color: #333333; width: 4px; }")

        # Left Widget: Structured Input Fields
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(8)

        # Issue
        self.lbl_issue = QLabel("Issue / Reported Problem:")
        self.lbl_issue.setStyleSheet("font-weight: bold; color: #4ec9b0;")
        left_layout.addWidget(self.lbl_issue)
        self.txt_issue = QPlainTextEdit()
        self.txt_issue.setMaximumHeight(85)
        self.txt_issue.textChanged.connect(self._on_field_edited)
        left_layout.addWidget(self.txt_issue)

        # Work Performed
        self.lbl_work = QLabel("Troubleshooting / Actions Taken:")
        self.lbl_work.setStyleSheet("font-weight: bold; color: #4ec9b0;")
        left_layout.addWidget(self.lbl_work)
        self.txt_work = QPlainTextEdit()
        self.txt_work.setMaximumHeight(110)
        self.txt_work.textChanged.connect(self._on_field_edited)
        left_layout.addWidget(self.txt_work)

        # Resolution
        self.lbl_resolution = QLabel("Resolution / Solution:")
        self.lbl_resolution.setStyleSheet("font-weight: bold; color: #4ec9b0;")
        left_layout.addWidget(self.lbl_resolution)
        self.txt_resolution = QPlainTextEdit()
        self.txt_resolution.setMaximumHeight(85)
        self.txt_resolution.textChanged.connect(self._on_field_edited)
        left_layout.addWidget(self.txt_resolution)

        # Root Cause
        self.lbl_root_cause = QLabel("Root Cause (optional):")
        self.lbl_root_cause.setStyleSheet("color: #858585;")
        left_layout.addWidget(self.lbl_root_cause)
        self.txt_root_cause = QPlainTextEdit()
        self.txt_root_cause.setMaximumHeight(65)
        self.txt_root_cause.textChanged.connect(self._on_field_edited)
        left_layout.addWidget(self.txt_root_cause)

        # Next Steps
        self.lbl_next_steps = QLabel("Next Steps / User Instructions (optional):")
        self.lbl_next_steps.setStyleSheet("color: #858585;")
        left_layout.addWidget(self.lbl_next_steps)
        self.txt_next_steps = QPlainTextEdit()
        self.txt_next_steps.setMaximumHeight(65)
        self.txt_next_steps.textChanged.connect(self._on_field_edited)
        left_layout.addWidget(self.txt_next_steps)

        # Technician Name & Email Row
        tech_row = QHBoxLayout()
        tech_row.setSpacing(8)

        self.lbl_tech = QLabel("Name:")
        self.lbl_tech.setStyleSheet("color: #9cdcfe; font-weight: bold;")
        tech_row.addWidget(self.lbl_tech)
        self.txt_tech = QLineEdit(self.technician_name)
        self.txt_tech.setPlaceholderText("e.g. Jonathan Decelles")
        self.txt_tech.textChanged.connect(self._on_tech_name_changed)
        tech_row.addWidget(self.txt_tech, 1)

        self.lbl_email = QLabel("Email:")
        self.lbl_email.setStyleSheet("color: #9cdcfe; font-weight: bold;")
        tech_row.addWidget(self.lbl_email)
        self.txt_email = QLineEdit(self.technician_email)
        self.txt_email.setPlaceholderText("e.g. Jonathan_Decelles1990@hotmail.com")
        self.txt_email.textChanged.connect(self._on_tech_email_changed)
        tech_row.addWidget(self.txt_email, 1)
        left_layout.addLayout(tech_row)

        # Time Checkbox row
        time_row = QHBoxLayout()
        self.chk_include_time = QCheckBox("Include Logged Time")
        self.chk_include_time.setChecked(True)
        self.chk_include_time.toggled.connect(self._refresh_preview)
        time_row.addWidget(self.chk_include_time)
        left_layout.addLayout(time_row)

        splitter.addWidget(left_widget)

        # Right Widget: Live Output Preview
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(6)

        preview_header = QHBoxLayout()
        self.lbl_preview_title = QLabel("Live Output Preview:")
        self.lbl_preview_title.setStyleSheet("font-weight: bold; color: #9cdcfe; font-size: 12px;")
        preview_header.addWidget(self.lbl_preview_title)

        preview_header.addStretch()
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #4ec9b0; font-weight: bold;")
        preview_header.addWidget(self.lbl_status)
        right_layout.addLayout(preview_header)

        self.preview_edit = QTextEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setFont(QFont("Consolas", 10))
        self.preview_edit.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 8px;
            }
        """)
        right_layout.addWidget(self.preview_edit, 1)

        splitter.addWidget(right_widget)
        splitter.setSizes([440, 520])
        main_layout.addWidget(splitter, 1)

        # Bottom Action Bar
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(10)

        self.btn_copy_plain = QPushButton("📋 Copy Plain Text")
        self.btn_copy_plain.setObjectName("btnPrimary")
        self.btn_copy_plain.setToolTip("Copies summary as plain text (best for ticketing systems and chat)")
        self.btn_copy_plain.clicked.connect(self._copy_plain_text)
        btn_bar.addWidget(self.btn_copy_plain)

        self.btn_copy_rich = QPushButton("📋 Copy Rich Text")
        self.btn_copy_rich.setObjectName("btnPrimary")
        self.btn_copy_rich.setToolTip("Copies summary with rich text formatting (best for Outlook emails)")
        self.btn_copy_rich.clicked.connect(self._copy_rich_text)
        btn_bar.addWidget(self.btn_copy_rich)

        self.btn_send_email = QPushButton("📧 Send to Default Email")
        self.btn_send_email.setObjectName("btnPrimary")
        self.btn_send_email.setToolTip(
            "Opens your default email client addressed to your Default Email with this summary (also copies summary to clipboard)"
        )
        self.btn_send_email.clicked.connect(lambda: self._send_to_default_email())
        btn_bar.addWidget(self.btn_send_email)

        self.btn_ai_handoff = QPushButton("🩺 AI Handoff")
        self.btn_ai_handoff.setObjectName("btnSecondary")
        self.btn_ai_handoff.setToolTip("Generate structured L2/L3 handoff fields using local Ollama AI")
        self.btn_ai_handoff.setEnabled(self.ai_bridge is not None)
        self.btn_ai_handoff.clicked.connect(self.trigger_ai_handoff)
        btn_bar.addWidget(self.btn_ai_handoff)

        self.btn_append_note = QPushButton("➕ Append to Note")
        self.btn_append_note.setObjectName("btnSecondary")
        self.btn_append_note.setToolTip("Append the formatted handoff block to the active scratchpad")
        self.btn_append_note.setEnabled(self._append_to_note_callback is not None)
        self.btn_append_note.clicked.connect(self._append_to_note)
        btn_bar.addWidget(self.btn_append_note)

        btn_bar.addStretch()

        self.btn_close = QPushButton("Close")
        self.btn_close.setObjectName("btnCancel")
        self.btn_close.clicked.connect(self.reject)
        btn_bar.addWidget(self.btn_close)

        main_layout.addLayout(btn_bar)

        # Keyboard shortcuts: Esc to close
        QShortcut(QKeySequence("Escape"), self, self.reject)

        apply_glow_to_buttons([self])
        from src.ui.components.glow_effect import apply_glow_to_inputs
        apply_glow_to_inputs([self])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _populate_fields(self) -> None:
        """Fills input text areas from parsed sections."""
        self._is_populating = True
        self.txt_issue.setPlainText(self.sections.issue)
        self.txt_work.setPlainText(self.sections.work_performed)
        self.txt_resolution.setPlainText(self.sections.resolution)
        self.txt_root_cause.setPlainText(self.sections.root_cause)
        self.txt_next_steps.setPlainText(self.sections.next_steps)
        self._is_populating = False

    def _update_language_ui(self) -> None:
        """Updates UI labels and combo items to match current_lang."""
        is_fr = self.current_lang == "fr"

        self.lbl_preset.setText("Préréglage :" if is_fr else "Preset:")
        self.lbl_lang.setText("Langue :" if is_fr else "Language:")
        self.lbl_issue.setText("Problème / Symptômes :" if is_fr else "Issue / Reported Problem:")
        self.lbl_work.setText("Dépannage / Actions effectuées :" if is_fr else "Troubleshooting / Actions Taken:")
        self.lbl_resolution.setText("Résolution / Solution :" if is_fr else "Resolution / Solution:")
        self.lbl_root_cause.setText("Cause racine (optionnel) :" if is_fr else "Root Cause (optional):")
        self.lbl_next_steps.setText("Prochaines étapes (optionnel) :" if is_fr else "Next Steps / User Instructions (optional):")
        self.lbl_tech.setText("Nom :" if is_fr else "Name:")
        self.lbl_email.setText("Courriel :" if is_fr else "Email:")
        self.chk_include_time.setText("Inclure le temps consigné" if is_fr else "Include Logged Time")
        self.lbl_preview_title.setText("Aperçu du texte généré :" if is_fr else "Live Output Preview:")

        self.btn_copy_plain.setText("📋 Copier texte brut" if is_fr else "📋 Copy Plain Text")
        self.btn_copy_rich.setText("📋 Copier texte enrichi" if is_fr else "📋 Copy Rich Text")
        self.btn_send_email.setText("📧 Envoyer au courriel par défaut" if is_fr else "📧 Send to Default Email")
        self.btn_send_email.setToolTip(
            "Ouvre votre client de messagerie vers votre courriel par défaut avec ce résumé (copie aussi le résumé dans le presse-papiers)"
            if is_fr
            else "Opens your default email client addressed to your Default Email with this summary (also copies summary to clipboard)"
        )
        self.btn_close.setText("Fermer" if is_fr else "Close")

        # Update presets combo items
        curr_idx = self.combo_preset.currentIndex()
        if curr_idx < 0:
            curr_idx = self.PRESET_EMAIL

        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        if is_fr:
            self.combo_preset.addItem("✉️ Courriel de résolution client", self.PRESET_EMAIL)
            self.combo_preset.addItem("🏢 Note interne PSA", self.PRESET_PSA)
            self.combo_preset.addItem("🚀 Transfert d'escalade", self.PRESET_ESCALATION)
        else:
            self.combo_preset.addItem("✉️ Client Resolution Email", self.PRESET_EMAIL)
            self.combo_preset.addItem("🏢 Internal PSA Note", self.PRESET_PSA)
            self.combo_preset.addItem("🚀 Escalation Handover", self.PRESET_ESCALATION)
        self.combo_preset.setCurrentIndex(curr_idx)
        self.combo_preset.blockSignals(False)

    def _on_language_toggled(self) -> None:
        self.current_lang = "fr" if self.btn_lang_fr.isChecked() else "en"
        self._update_language_ui()
        self._refresh_preview()
        if self.session_service:
            self.session_service.save_settings({"summary_default_language": self.current_lang})

    def _on_preset_changed(self) -> None:
        self._refresh_preview()

    def _on_tech_name_changed(self, text: str) -> None:
        self.technician_name = text.strip()
        self.sections.technician_name = self.technician_name
        self._refresh_preview()
        if self.session_service:
            self.session_service.save_settings({"technician_name": self.technician_name})

    def _on_tech_email_changed(self, text: str) -> None:
        self.technician_email = text.strip()
        self.sections.technician_email = self.technician_email
        self._refresh_preview()
        if self.session_service:
            self.session_service.save_settings({"technician_email": self.technician_email})

    def _on_field_edited(self) -> None:
        """Syncs modified fields into sections dataclass and refreshes preview."""
        if getattr(self, "_is_populating", False):
            return
        self.sections.issue = self.txt_issue.toPlainText().strip()
        self.sections.work_performed = self.txt_work.toPlainText().strip()
        self.sections.resolution = self.txt_resolution.toPlainText().strip()
        self.sections.root_cause = self.txt_root_cause.toPlainText().strip()
        self.sections.next_steps = self.txt_next_steps.toPlainText().strip()
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        """Renders live summary preview according to active preset and language."""
        preset = self.combo_preset.currentData()
        include_time = self.chk_include_time.isChecked()

        if preset == self.PRESET_PSA:
            plain, rich_html = SummaryFormatterService.format_psa_note(
                self.sections,
                lang=self.current_lang,
                include_time=include_time,
            )
        elif preset == self.PRESET_ESCALATION:
            plain, rich_html = SummaryFormatterService.format_escalation_handover(
                self.sections,
                lang=self.current_lang,
                include_time=include_time,
            )
        else:  # PRESET_EMAIL
            plain, rich_html = SummaryFormatterService.format_client_email(
                self.sections,
                lang=self.current_lang,
                include_time=include_time,
            )

        self._current_plain = plain
        self._current_rich = rich_html
        self._current_subject = ""
        self.preview_edit.setPlainText(plain)

    def _build_ticket_context(self) -> TicketContext:
        """Returns injected TicketContext or builds one from the current ticket dictionary."""
        if self._ticket_context is not None:
            return self._ticket_context
        t_num = str(self.ticket.get("ticket_number", "") or "").strip()
        c_name = str(self.ticket.get("client_name", "") or "").strip()
        t_title = str(self.ticket.get("title", "") or "").strip()
        full_title = " — ".join(p for p in (t_num, c_name, t_title) if p)
        plain_body = html_to_plain_text(self.ticket.get("content_html", "") or "")
        req = TicketContextRequest(
            ticket_id=str(self.ticket.get("id", "") or t_num),
            title=full_title,
            plain_text=plain_body,
            elapsed_seconds=int(self.ticket.get("elapsed_seconds") or 0),
        )
        return TicketContextBuilder(TechToolsService).build(req)

    def _on_audience_changed(self) -> None:
        self.generate_context_summary()

    def _on_prefer_ollama_toggled(self, checked: bool) -> None:
        self._prefer_ollama = bool(checked)
        if self.session_service:
            self.session_service.save_settings(
                {"summary_prefer_ollama": "true" if self._prefer_ollama else "false"}
            )

    def generate_context_summary(self) -> None:
        """Generates an audience-tailored summary asynchronously on QThreadPool."""
        context = self._build_ticket_context()
        audience = self.combo_audience.currentData() or "internal_psa"
        prefer_ollama = self.chk_prefer_ollama.isChecked()
        self.btn_generate_summary.setEnabled(False)
        self.lbl_engine_badge.setText("⏳ Ollama..." if prefer_ollama else "📄 Template...")
        worker = SummaryWorker(
            context,
            audience=audience,
            ollama=self._ollama_client,
            prefer_ollama=prefer_ollama,
            technician_name=self.technician_name,
            technician_email=self.technician_email,
        )
        self._active_summary_worker = worker
        worker.signals.finished.connect(self._on_context_summary_ready)
        worker.signals.failed.connect(self._on_context_summary_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_context_summary_ready(self, summary: FormattedSummary) -> None:
        self._active_summary_worker = None
        self.btn_generate_summary.setEnabled(True)
        audience = self.combo_audience.currentData() or "internal_psa"
        plain = summary.combined_text(audience)
        self._current_plain = plain
        self._current_rich = SummaryFormatterService._text_to_rich_html(plain, title=summary.subject)
        self._current_subject = summary.subject
        self.preview_edit.setPlainText(plain)
        if summary.engine == "ollama":
            self.lbl_engine_badge.setText(f"⚡ Ollama • {summary.elapsed_ms} ms")
        else:
            self.lbl_engine_badge.setText(f"📄 Template (offline) • {summary.elapsed_ms} ms")
        self.lbl_status.setText("✓ Summary ready")

    def _on_context_summary_failed(self, err: str) -> None:
        self._active_summary_worker = None
        self.btn_generate_summary.setEnabled(True)
        self._refresh_preview()
        self.lbl_engine_badge.setText("📄 Template (fallback)")
        self.lbl_status.setText(f"Summary fallback: {err[:45]}")

    def _copy_plain_text(self) -> None:
        """Copies generated plain text summary to clipboard."""
        QApplication.clipboard().setText(self._current_plain)
        msg = "✓ Texte copié !" if self.current_lang == "fr" else "✓ Copied Plain Text!"
        self.lbl_status.setText(msg)

    def _copy_rich_text(self) -> None:
        """Copies generated rich HTML summary to clipboard."""
        mime = QMimeData()
        mime.setHtml(self._current_rich)
        mime.setText(self._current_plain)
        QApplication.clipboard().setMimeData(mime)
        msg = "✓ Texte enrichi copié !" if self.current_lang == "fr" else "✓ Copied Rich Text!"
        self.lbl_status.setText(msg)

    def _send_to_default_email(self, open_url_fn: Optional[Callable[[QUrl], Any]] = None) -> bool:
        """Copies formatted summary and launches the system default email client via mailto."""
        is_fr = self.current_lang == "fr"
        recipient = self.txt_email.text().strip() or self.technician_email.strip()
        if not recipient:
            title = "Courriel par défaut" if is_fr else "Default Email Address"
            prompt = (
                "Entrez votre adresse courriel par défaut (enregistrée dans les préférences) :"
                if is_fr
                else "Enter your Default Email address (saved in Preferences):"
            )
            entered, ok = QInputDialog.getText(self, title, prompt)
            recipient = entered.strip() if ok else ""
            if not recipient:
                self.lbl_status.setText(
                    "Courriel par défaut requis." if is_fr else "Default Email is required to send."
                )
                return False
            self.txt_email.setText(recipient)

        self._copy_rich_text()
        subject = self._current_subject or SummaryFormatterService.build_email_subject(
            self.sections, lang=self.current_lang
        )
        mailto_url = SummaryFormatterService.build_mailto_url(recipient, subject, self._current_plain)
        opener = open_url_fn or QDesktopServices.openUrl
        opened = opener(QUrl(mailto_url))
        if opened is False:
            self.lbl_status.setText(
                "Impossible d'ouvrir le client courriel (résumé copié)."
                if is_fr
                else "Could not launch email client (summary copied to clipboard)."
            )
            return False

        self.lbl_status.setText(
            f"✓ Courriel ouvert ({recipient}) !" if is_fr else f"✓ Opened Email ({recipient})!"
        )
        return True

    def trigger_ai_handoff(self) -> None:
        """Dispatches async TicketHandoff JSON extraction via the local OllamaQtBridge."""
        if self.ai_bridge is None:
            self.lbl_status.setText("Local AI unavailable")
            return

        plain_body = html_to_plain_text(self.ticket.get("content_html", "") or "")
        if not plain_body.strip():
            self.lbl_status.setText("Note has no text to analyze.")
            return

        t_num = str(self.ticket.get("ticket_number", "") or "").strip()
        client = str(self.ticket.get("client_name", "") or "").strip()
        title = str(self.ticket.get("title", "") or "").strip()
        header = " — ".join(p for p in (t_num, client, title) if p)
        prompt = f"Ticket: {header}\n\nNotes:\n{plain_body[:12000]}"

        self._ai_task_seq += 1
        self._active_ai_task_id = f"handoff_{id(self)}_{self._ai_task_seq}"
        self.btn_ai_handoff.setEnabled(False)
        self.lbl_status.setText("🩺 Generating AI Handoff...")
        self.ai_bridge.extract(
            self._active_ai_task_id,
            prompt=prompt,
            schema=TicketHandoff,
            system_prompt=(
                "You are an L2/L3 MSP escalation engineer. Summarize the ticket into concise "
                "symptom, checks_done, root_cause, and next_steps matching the JSON schema."
            ),
        )

    def _on_ai_result_ready(self, task_id: str, result: object) -> None:
        if task_id != self._active_ai_task_id:
            return
        self._active_ai_task_id = None
        self.btn_ai_handoff.setEnabled(self.ai_bridge is not None)
        if not isinstance(result, TicketHandoff):
            return

        self._is_populating = True
        if result.symptom:
            self.txt_issue.setPlainText(result.symptom.strip())
        if result.checks_done:
            self.txt_work.setPlainText("\n".join(f"- {item.strip()}" for item in result.checks_done if item.strip()))
        if result.root_cause:
            self.txt_root_cause.setPlainText(result.root_cause.strip())
        if result.next_steps:
            self.txt_next_steps.setPlainText("\n".join(f"- {item.strip()}" for item in result.next_steps if item.strip()))
        self._is_populating = False
        self._on_field_edited()
        self.lbl_status.setText("✓ AI Handoff ready")

    def _on_ai_error(self, task_id: str, message: str) -> None:
        if task_id != self._active_ai_task_id:
            return
        self._active_ai_task_id = None
        self.btn_ai_handoff.setEnabled(self.ai_bridge is not None)
        self.lbl_status.setText(f"AI offline/unavailable ({message[:40]})")

    def _append_to_note(self) -> None:
        """Appends the live handoff/summary block to the active ticket note."""
        if self._append_to_note_callback is None:
            return
        text = (self._current_plain or self.preview_edit.toPlainText()).strip()
        if not text:
            return
        self._append_to_note_callback(text)
        self.lbl_status.setText("✓ Appended to note")

    def done(self, result: int) -> None:
        self._cleanup_ai_bridge()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cleanup_ai_bridge()
        super().closeEvent(event)

    def _cleanup_ai_bridge(self) -> None:
        if self.ai_bridge is not None:
            if self._active_ai_task_id:
                self.ai_bridge.cancel(self._active_ai_task_id)
                self._active_ai_task_id = None
            try:
                self.ai_bridge.result_ready.disconnect(self._on_ai_result_ready)
            except (RuntimeError, TypeError):
                pass
            try:
                self.ai_bridge.error_occurred.disconnect(self._on_ai_error)
            except (RuntimeError, TypeError):
                pass
