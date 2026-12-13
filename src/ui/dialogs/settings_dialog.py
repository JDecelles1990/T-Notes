"""Settings configuration dialog for user preferences, Windows autostart, and backup exports."""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from src.core.constants import APP_NAME
from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_GRADIENT,
    KAOMOJI_COLOR_MODE_SEMANTIC,
    normalize_kaomoji_color_mode,
)
from src.services.ai.ollama_helper import (
    PROFILE_DUAL_GPU_8K,
    PROFILE_GPU16K_CPU_EMBED,
)
from src.services.ollama_client import OllamaClient
from src.services.translation_service import TranslationService
from src.ui.components.glow_effect import apply_glow_to_buttons
from src.ui.components.translation_worker import ArgosInstallWorker


class SettingsDialog(QDialog):
    """Modal dialog for customizing application preferences, startup behavior, and backups."""

    def __init__(
        self,
        current_settings: Dict[str, str],
        parent: Optional[QWidget] = None,
        autostart_service: Optional[Any] = None,
        backup_service: Optional[Any] = None,
        ai_status_text: str = "",
    ):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} Preferences")
        self.setMinimumWidth(480)
        self.setModal(True)

        self._settings = current_settings
        self.autostart_service = autostart_service
        self.backup_service = backup_service
        self._ai_status_text = ai_status_text
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        form = QFormLayout()
        form.setSpacing(12)

        # 1. Ticket Prefix
        self.txt_prefix = QLineEdit(self._settings.get("ticket_prefix", "INC-"))
        self.txt_prefix.setPlaceholderText("e.g. INC-, REQ-, T-")
        form.addRow("Default Ticket Prefix:", self.txt_prefix)

        # 2. Auto-Save Delay (ms)
        self.spin_debounce = QSpinBox()
        self.spin_debounce.setRange(500, 5000)
        self.spin_debounce.setSingleStep(250)
        self.spin_debounce.setSuffix(" ms")
        self.spin_debounce.setValue(int(self._settings.get("auto_save_delay_ms", "1500")))
        form.addRow("Auto-Save Delay:", self.spin_debounce)

        # 3. JPEG Compression Quality (%)
        self.spin_quality = QSpinBox()
        self.spin_quality.setRange(50, 100)
        self.spin_quality.setSingleStep(5)
        self.spin_quality.setSuffix("%")
        self.spin_quality.setValue(int(self._settings.get("jpeg_quality", "85")))
        form.addRow("Screenshot JPEG Quality:", self.spin_quality)

        # 4. Close Tab Action
        self.combo_close_action = QComboBox()
        self.combo_close_action.addItem("Prompt (Archive or Delete)", "prompt")
        self.combo_close_action.addItem("Archive Directly to History", "archive")
        current_close = self._settings.get("close_tab_action", "prompt")
        idx = 1 if current_close == "archive" else 0
        self.combo_close_action.setCurrentIndex(idx)
        form.addRow("Tab Close Action:", self.combo_close_action)

        # 5. Default Opacity (%)
        self.spin_opacity = QSpinBox()
        self.spin_opacity.setRange(60, 100)
        self.spin_opacity.setSingleStep(5)
        self.spin_opacity.setSuffix("%")
        self.spin_opacity.setValue(int(self._settings.get("window_opacity", "100")))
        form.addRow("Default Window Opacity:", self.spin_opacity)

        # 6. Windows Startup
        self.chk_autostart = QCheckBox("Start T-Notes automatically when Windows starts")
        if self.autostart_service:
            self.chk_autostart.setChecked(self.autostart_service.is_enabled())
        else:
            self.chk_autostart.setChecked(self._settings.get("autostart_enabled", "true") == "true")
        form.addRow("Windows Startup:", self.chk_autostart)

        # 7. Smart Restore
        self.chk_smart_restore = QCheckBox("Smart Restore (restore previous window / tray state on login)")
        self.chk_smart_restore.setChecked(self._settings.get("smart_restore_enabled", "true") == "true")
        form.addRow("Session Recovery:", self.chk_smart_restore)

        # 7b. Animated Iridescent Caret & Scrollbars
        self.chk_iridescent_fx = QCheckBox("Animated Iridescent Caret & Scrollbars")
        iridescent_raw = self._settings.get("iridescent_fx_enabled", "true").strip().lower()
        self.chk_iridescent_fx.setChecked(iridescent_raw in ("true", "1", "yes"))
        form.addRow("Visual Effects:", self.chk_iridescent_fx)

        # 7c. Kaomoji Line Colors
        self.combo_kaomoji_color_mode = QComboBox()
        self.combo_kaomoji_color_mode.addItem("Semantic Per-Character (Default)", KAOMOJI_COLOR_MODE_SEMANTIC)
        self.combo_kaomoji_color_mode.addItem("Random 3-Color Neon Gradient", KAOMOJI_COLOR_MODE_GRADIENT)
        curr_kaomoji_mode = normalize_kaomoji_color_mode(
            self._settings.get("kaomoji_color_mode", KAOMOJI_COLOR_MODE_SEMANTIC)
        )
        self.combo_kaomoji_color_mode.setCurrentIndex(
            1 if curr_kaomoji_mode == KAOMOJI_COLOR_MODE_GRADIENT else 0
        )
        form.addRow("Kaomoji Line Colors:", self.combo_kaomoji_color_mode)

        # 8. Technician Name & Email (for summaries & sign-offs)
        self.txt_technician_name = QLineEdit(self._settings.get("technician_name", ""))
        self.txt_technician_name.setPlaceholderText("e.g. Jonathan Decelles")
        form.addRow("Default Name:", self.txt_technician_name)

        self.txt_technician_email = QLineEdit(self._settings.get("technician_email", ""))
        self.txt_technician_email.setPlaceholderText("e.g. Jonathan_Decelles1990@hotmail.com")
        form.addRow("Default Email:", self.txt_technician_email)

        # 9. Default Summary Language
        self.combo_default_language = QComboBox()
        self.combo_default_language.addItem("English (EN)", "en")
        self.combo_default_language.addItem("Français (FR)", "fr")
        curr_lang = self._settings.get("summary_default_language", "en")
        self.combo_default_language.setCurrentIndex(1 if curr_lang == "fr" else 0)
        form.addRow("Default Summary Language:", self.combo_default_language)

        layout.addLayout(form)

        # Translation (FR -> EN) Group
        translation_group = QGroupBox("Translation (FR → EN)")
        translation_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 10px;
                padding-top: 12px;
            }
        """)
        trans_form = QFormLayout(translation_group)
        trans_form.setSpacing(8)

        self.txt_ollama_url = QLineEdit(self._settings.get("ollama_base_url", "http://127.0.0.1:11434"))
        self.txt_ollama_url.setPlaceholderText("http://127.0.0.1:11434")
        trans_form.addRow("Ollama Base URL:", self.txt_ollama_url)

        saved_chat_model = (
            self._settings.get("ollama_chat_model")
            or self._settings.get("ollama_model")
            or "qwen3.5:4b"
        )
        self.txt_ollama_model = QLineEdit(saved_chat_model)
        self.txt_ollama_model.setPlaceholderText("qwen3.5:4b")
        trans_form.addRow("Ollama Chat Model:", self.txt_ollama_model)

        self.chk_translation_context = QCheckBox("Use surrounding ticket context around selection (±800 chars)")
        self.chk_translation_context.setChecked(self._settings.get("translation_use_context", "true") == "true")
        trans_form.addRow("Context Window:", self.chk_translation_context)

        self.chk_summary_prefer_ollama = QCheckBox(
            "Enhance ticket summaries with local Ollama (auto-fallback offline)"
        )
        self.chk_summary_prefer_ollama.setChecked(
            self._settings.get("summary_prefer_ollama", "true").strip().lower() == "true"
        )
        trans_form.addRow("Summary Formatter:", self.chk_summary_prefer_ollama)

        pack_row = QHBoxLayout()
        self.btn_download_argos = QPushButton("📥 Download Offline FR→EN Pack")
        self.btn_download_argos.setToolTip("Downloads Argos Translate French-to-English offline model into local app data")
        self.btn_download_argos.clicked.connect(self._on_download_argos_clicked)
        self.lbl_argos_status = QLabel("")
        self.lbl_argos_status.setStyleSheet("color: #9cdcfe; font-size: 9pt;")
        pack_row.addWidget(self.btn_download_argos)
        pack_row.addWidget(self.lbl_argos_status, 1)
        trans_form.addRow("Offline Fallback:", pack_row)

        self._argos_worker: Optional[ArgosInstallWorker] = None
        layout.addWidget(translation_group)

        # Local AI (Ollama) Group
        ai_group = QGroupBox("Local AI (Ollama)")
        ai_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 10px;
                padding-top: 12px;
            }
        """)
        ai_form = QFormLayout(ai_group)
        ai_form.setSpacing(8)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(12)
        self.rb_ai_gpu16k = QRadioButton("16K GPU + CPU Embed")
        self.rb_ai_dual8k = QRadioButton("8K Dual GPU")
        self.ai_profile_group = QButtonGroup(self)
        self.ai_profile_group.addButton(self.rb_ai_gpu16k)
        self.ai_profile_group.addButton(self.rb_ai_dual8k)

        saved_profile = (
            self._settings.get("ai_vram_profile", PROFILE_GPU16K_CPU_EMBED).strip().lower()
        )
        if saved_profile == PROFILE_DUAL_GPU_8K:
            self.rb_ai_dual8k.setChecked(True)
        else:
            self.rb_ai_gpu16k.setChecked(True)

        self.rb_ai_gpu16k.setToolTip(
            "qwen3.5:4b on GPU at 16K context + qwen3-embedding:0.6b on CPU (recommended)"
        )
        self.rb_ai_dual8k.setToolTip(
            "qwen3.5:4b on GPU at 8K context + qwen3-embedding:0.6b on GPU"
        )
        profile_row.addWidget(self.rb_ai_gpu16k)
        profile_row.addWidget(self.rb_ai_dual8k)
        profile_row.addStretch()
        ai_form.addRow("VRAM Profile:", profile_row)

        self.chk_ai_pause_indexing = QCheckBox("Pause background indexing")
        self.chk_ai_pause_indexing.setChecked(
            self._settings.get("ai_indexing_paused", "false").strip().lower() == "true"
        )
        ai_form.addRow("Embeddings:", self.chk_ai_pause_indexing)

        self.lbl_ai_status = QLabel(self._ai_status_text or "Status: Idle (checked on first AI task)")
        self.lbl_ai_status.setStyleSheet("color: #9cdcfe; font-size: 9pt;")
        ai_form.addRow("Status / Queue:", self.lbl_ai_status)

        layout.addWidget(ai_group)

        # Backup & Export Group
        backup_group = QGroupBox("Data Safety & Notes Export")
        backup_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 10px;
                padding-top: 12px;
            }
        """)
        backup_layout = QHBoxLayout(backup_group)
        backup_layout.setSpacing(10)

        self.btn_backup_now = QPushButton("💾 Create Backup Snapshot Now")
        self.btn_backup_now.setToolTip("Creates an immediate SQLite database snapshot (.bak)")
        self.btn_backup_now.clicked.connect(self._on_backup_now_clicked)
        backup_layout.addWidget(self.btn_backup_now)

        self.btn_export_zip = QPushButton("📦 Export All Notes as ZIP...")
        self.btn_export_zip.setToolTip("Exports all tickets and embedded screenshots into a self-contained ZIP archive")
        self.btn_export_zip.clicked.connect(self._on_export_zip_clicked)
        backup_layout.addWidget(self.btn_export_zip)

        layout.addWidget(backup_group)

        # Company Directory Notice
        self.btn_merge = QPushButton("Merge", self)
        self.btn_merge.setAccessibleName("Merge company directory")
        self.btn_merge.setEnabled(False)
        self.btn_merge.setToolTip("Company Directory Merge is unavailable pending contract and storage approval.")
        layout.addWidget(self.btn_merge)

        self.merge_status = QLabel(
            "Company Directory Merge is unavailable. Profiles are session-only; "
            "contract, storage and backup approval are required.", self
        )
        self.merge_status.setStyleSheet("color: #858585; font-size: 9pt;")
        self.merge_status.setWordWrap(True)
        layout.addWidget(self.merge_status)

        # Dialog Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Preferences")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._on_save_clicked)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        apply_glow_to_buttons([self])
        from src.ui.components.glow_effect import apply_glow_to_inputs
        apply_glow_to_inputs([self])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _on_backup_now_clicked(self) -> None:
        """Triggers manual database backup snapshot."""
        if not self.backup_service:
            QMessageBox.information(self, "Backup Snapshot", "Backup service is not available in standalone mode.")
            return

        try:
            path = self.backup_service.create_backup_snapshot()
            QMessageBox.information(
                self,
                "Backup Created",
                f"Successfully created database backup snapshot:\n\n{path}",
            )
        except Exception as e:
            QMessageBox.warning(self, "Backup Error", f"Failed to create backup snapshot: {e}")

    def _on_export_zip_clicked(self) -> None:
        """Prompts destination and exports notes archive."""
        if not self.backup_service:
            QMessageBox.information(self, "Notes Export", "Export service is not available in standalone mode.")
            return

        default_name = f"tnotes_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        dest_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export All Notes as ZIP",
            default_name,
            "ZIP Archives (*.zip);;All Files (*)",
        )
        if not dest_path:
            return

        try:
            self.backup_service.export_all_notes_to_zip(Path(dest_path))
            QMessageBox.information(
                self,
                "Export Complete",
                f"Successfully exported all notes and media to:\n\n{dest_path}",
            )
        except Exception as e:
            QMessageBox.warning(self, "Export Error", f"Failed to export notes: {e}")

    def _on_download_argos_clicked(self) -> None:
        """Downloads/installs the offline Argos FR->EN language pack on a background worker."""
        self.btn_download_argos.setEnabled(False)
        self.lbl_argos_status.setText("Downloading FR→EN pack...")
        client = OllamaClient(
            base_url=self.txt_ollama_url.text().strip() or "http://127.0.0.1:11434",
            model=self.txt_ollama_model.text().strip() or "qwen3.5:4b",
        )
        svc = TranslationService(ollama=client)
        worker = ArgosInstallWorker(svc)
        self._argos_worker = worker
        worker.signals.finished.connect(self._on_argos_download_finished)
        worker.signals.failed.connect(self._on_argos_download_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_argos_download_finished(self, _ok: bool) -> None:
        self._argos_worker = None
        self.btn_download_argos.setEnabled(True)
        self.lbl_argos_status.setText("✓ Offline FR→EN pack ready")

    def _on_argos_download_failed(self, err: str) -> None:
        self._argos_worker = None
        self.btn_download_argos.setEnabled(True)
        self.lbl_argos_status.setText(f"Download failed: {err}")

    def _on_save_clicked(self) -> None:
        """Applies autostart registry configuration and accepts dialog."""
        if self.autostart_service:
            try:
                self.autostart_service.set_enabled(self.chk_autostart.isChecked())
            except Exception as e:
                QMessageBox.warning(self, "Autostart Error", f"Could not update Windows startup registry: {e}")

        self.accept()

    def get_settings(self) -> Dict[str, str]:
        """Returns the dictionary of configured settings."""
        return {
            "ticket_prefix": self.txt_prefix.text().strip() or "INC-",
            "auto_save_delay_ms": str(self.spin_debounce.value()),
            "jpeg_quality": str(self.spin_quality.value()),
            "close_tab_action": self.combo_close_action.currentData(),
            "window_opacity": str(self.spin_opacity.value()),
            "autostart_enabled": "true" if self.chk_autostart.isChecked() else "false",
            "smart_restore_enabled": "true" if self.chk_smart_restore.isChecked() else "false",
            "iridescent_fx_enabled": "true" if self.chk_iridescent_fx.isChecked() else "false",
            "kaomoji_color_mode": normalize_kaomoji_color_mode(self.combo_kaomoji_color_mode.currentData()),
            "technician_name": self.txt_technician_name.text().strip(),
            "technician_email": self.txt_technician_email.text().strip(),
            "summary_default_language": self.combo_default_language.currentData() or "en",
            "ollama_base_url": self.txt_ollama_url.text().strip() or "http://127.0.0.1:11434",
            "ollama_chat_model": self.txt_ollama_model.text().strip() or "qwen3.5:4b",
            "ollama_model": self.txt_ollama_model.text().strip() or "qwen3.5:4b",
            "translation_use_context": "true" if self.chk_translation_context.isChecked() else "false",
            "summary_prefer_ollama": "true" if self.chk_summary_prefer_ollama.isChecked() else "false",
            "ai_vram_profile": (
                PROFILE_DUAL_GPU_8K if self.rb_ai_dual8k.isChecked() else PROFILE_GPU16K_CPU_EMBED
            ),
            "ai_indexing_paused": "true" if self.chk_ai_pause_indexing.isChecked() else "false",
        }
