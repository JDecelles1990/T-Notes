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
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from src.core.constants import APP_NAME
from src.core.iridescent_fx import (
    VisualEffectsConfig,
    preset_calm_screenshare,
    preset_full_prism,
    preset_minimal_classic,
    sanitize_visual_effects_config,
    visual_effects_config_to_settings,
)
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
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars
from src.services.translation_service import TranslationService
from src.ui.components.glow_effect import apply_glow_to_buttons
from src.ui.components.translation_worker import ArgosInstallWorker


class _LegacyIridescentToggleProxy:
    """Backward-compatible proxy mimicking QCheckBox for legacy chk_iridescent_fx callers."""

    def __init__(self, dialog: "SettingsDialog") -> None:
        self._dialog = dialog

    def isChecked(self) -> bool:
        return bool(
            self._dialog.chk_fx_caret.isChecked()
            or self._dialog.chk_fx_scrollbars.isChecked()
        )

    def setChecked(self, checked: bool) -> None:
        flag = bool(checked)
        self._dialog.chk_fx_caret.setChecked(flag)
        self._dialog.chk_fx_sparks.setChecked(flag)
        self._dialog.chk_fx_scrollbars.setChecked(flag)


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
        self.setMinimumSize(500, 480)
        self.resize(560, 660)
        self.setModal(True)

        self._settings = current_settings
        init_fx = sanitize_visual_effects_config(self._settings)
        self._theme_mode = init_fx.theme_mode
        self._legacy_iridescent_proxy = _LegacyIridescentToggleProxy(self)
        self.autostart_service = autostart_service
        self.backup_service = backup_service
        self._ai_status_text = ai_status_text
        self._setup_ui()
        self.apply_theme(self._theme_mode)
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self, title=f"⚙️ {APP_NAME} Preferences")

    @property
    def chk_iridescent_fx(self) -> _LegacyIridescentToggleProxy:
        """Backward-compatible proxy reflecting combined caret/scrollbar toggle state."""
        return self._legacy_iridescent_proxy

    def _setup_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setSpacing(10)
        outer_layout.setContentsMargins(16, 12, 16, 14)

        self.hdr_label = QLabel(f"⚙️ {APP_NAME} Preferences", self)
        self.hdr_label.setObjectName("HeaderTitle")
        self.hdr_label.setStyleSheet("font-size: 12.5pt; font-weight: 800; color: #67e8f9;")
        outer_layout.addWidget(self.hdr_label)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("preferencesScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet(
            "QScrollArea#preferencesScrollArea { background: transparent; border: none; }"
            "QWidget#preferencesScrollContent { background: transparent; }"
        )
        install_iridescent_scrollbars(
            self.scroll_area,
            horizontal_policy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            vertical_policy=Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )

        content_widget = QWidget(self.scroll_area)
        content_widget.setObjectName("preferencesScrollContent")
        layout = QVBoxLayout(content_widget)
        layout.setSpacing(10)
        layout.setContentsMargins(2, 2, 6, 2)
        self.scroll_area.setWidget(content_widget)
        outer_layout.addWidget(self.scroll_area, 1)

        general_group = QGroupBox("General & Workspace", content_widget)
        form = QFormLayout(general_group)
        form.setSpacing(8)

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

        layout.addWidget(general_group)

        # Appearance & Visual Effects Group (Granular Control Center)
        self.appearance_group = QGroupBox("Appearance & Visual Effects", content_widget)
        self.appearance_group.setObjectName("appearanceEffectsGroup")
        self.appearance_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 10px;
            }
        """)
        fx_layout = QVBoxLayout(self.appearance_group)
        fx_layout.setSpacing(6)

        # Theme Mode Selector (top of Appearance & Visual Effects)
        theme_row = QFormLayout()
        theme_row.setSpacing(6)
        self.combo_theme_mode = QComboBox(self.appearance_group)
        self.combo_theme_mode.setObjectName("comboThemeMode")
        self.combo_theme_mode.addItem("🌙 Cyber Neon Aurora (Dark)", "dark")
        self.combo_theme_mode.addItem("☀️ Prism Glass (Light)", "light")
        self.combo_theme_mode.currentIndexChanged.connect(self._on_theme_combo_changed)
        theme_row.addRow("Theme:", self.combo_theme_mode)
        fx_layout.addLayout(theme_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.btn_preset_full_prism = QPushButton("✨ Full Prism", self.appearance_group)
        self.btn_preset_full_prism.setToolTip("Enable all visual effects at normal intensity and speed")
        self.btn_preset_full_prism.clicked.connect(
            lambda: self._apply_visual_effects_to_controls(preset_full_prism(self._theme_mode))
        )

        self.btn_preset_calm = QPushButton("🌊 Calm (Screen-Share)", self.appearance_group)
        self.btn_preset_calm.setToolTip("Subtle, slow caret & scrollbars only; disable sparks, aurora glow & image neon")
        self.btn_preset_calm.clicked.connect(
            lambda: self._apply_visual_effects_to_controls(preset_calm_screenshare(self._theme_mode))
        )

        self.btn_preset_minimal = QPushButton("⚡ Minimal / Classic", self.appearance_group)
        self.btn_preset_minimal.setToolTip("Disable all animated visual effects (native caret & clean static scrollbars)")
        self.btn_preset_minimal.clicked.connect(
            lambda: self._apply_visual_effects_to_controls(preset_minimal_classic(self._theme_mode))
        )

        preset_row.addWidget(self.btn_preset_full_prism)
        preset_row.addWidget(self.btn_preset_calm)
        preset_row.addWidget(self.btn_preset_minimal)
        fx_layout.addLayout(preset_row)

        self.chk_fx_caret = QCheckBox("Animated Iridescent Caret", self.appearance_group)
        self.chk_fx_sparks = QCheckBox("Typing Sparks & Keystroke Glow", self.appearance_group)
        self.chk_fx_scrollbars = QCheckBox("Animated Iridescent Scrollbars", self.appearance_group)
        self.chk_fx_aurora_glow = QCheckBox("Aurora Borders & Glow Accents", self.appearance_group)
        self.chk_fx_image_editor_neon = QCheckBox("Image Editor Neon Trails & Ripples", self.appearance_group)
        self.chk_glass_context_menu = QCheckBox("Animated Translucent Glass Context Menu", self.appearance_group)

        self.chk_fx_caret.toggled.connect(self._sync_sparks_checkbox_state)

        for chk in (
            self.chk_fx_caret,
            self.chk_fx_sparks,
            self.chk_fx_scrollbars,
            self.chk_fx_aurora_glow,
            self.chk_fx_image_editor_neon,
            self.chk_glass_context_menu,
        ):
            fx_layout.addWidget(chk)

        fx_form = QFormLayout()
        fx_form.setSpacing(6)

        self.combo_fx_intensity = QComboBox(self.appearance_group)
        self.combo_fx_intensity.addItem("Subtle", "subtle")
        self.combo_fx_intensity.addItem("Normal", "normal")
        self.combo_fx_intensity.addItem("Vivid", "vivid")
        fx_form.addRow("Effect Intensity:", self.combo_fx_intensity)

        self.combo_fx_speed = QComboBox(self.appearance_group)
        self.combo_fx_speed.addItem("Slow", "slow")
        self.combo_fx_speed.addItem("Normal", "normal")
        self.combo_fx_speed.addItem("Fast", "fast")
        fx_form.addRow("Animation Speed:", self.combo_fx_speed)

        self.combo_kaomoji_color_mode = QComboBox(self.appearance_group)
        self.combo_kaomoji_color_mode.addItem("Semantic Per-Character (Default)", KAOMOJI_COLOR_MODE_SEMANTIC)
        self.combo_kaomoji_color_mode.addItem("Random 3-Color Neon Gradient", KAOMOJI_COLOR_MODE_GRADIENT)
        fx_form.addRow("Kaomoji Line Colors:", self.combo_kaomoji_color_mode)

        fx_layout.addLayout(fx_form)
        layout.addWidget(self.appearance_group)

        # Initialize all visual effect controls from sanitized persisted settings
        self._apply_visual_effects_to_controls(sanitize_visual_effects_config(self._settings))
        glass_menu_raw = self._settings.get("fx_glass_context_menu_enabled", "true").strip().lower()
        self.chk_glass_context_menu.setChecked(glass_menu_raw in ("true", "1", "yes"))

        # Translation (FR -> EN) Group
        self.translation_group = QGroupBox("Translation (FR → EN)")
        translation_group = self.translation_group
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
        self.ai_group = QGroupBox("Local AI (Ollama)")
        ai_group = self.ai_group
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
        self.backup_group = QGroupBox("Data Safety & Notes Export")
        backup_group = self.backup_group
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

        # Dialog Buttons (pinned beneath scroll area)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Preferences", self)
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._on_save_clicked)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        outer_layout.addLayout(btn_layout)

        apply_glow_to_buttons([self])
        from src.ui.components.glow_effect import apply_glow_to_inputs
        apply_glow_to_inputs([self])

    def _on_theme_combo_changed(self, _index: int) -> None:
        val = str(self.combo_theme_mode.currentData() or "dark").strip().lower()
        self._theme_mode = "light" if val == "light" else "dark"
        self.apply_theme(self._theme_mode)

    def apply_theme(self, theme_mode: str) -> None:
        """Restyles Preferences labels and group boxes for 'dark' or 'light' mode."""
        from src.core.theme_tokens import get_theme_tokens

        mode = "light" if str(theme_mode).strip().lower() == "light" else "dark"
        t = get_theme_tokens(mode)
        if hasattr(self, "hdr_label"):
            self.hdr_label.setStyleSheet(f"font-size: 12.5pt; font-weight: 800; color: {t.text_accent};")
        gb_qss = (
            f"QGroupBox {{ color: {t.text_heading}; font-weight: bold; "
            f"border: 1px solid {t.border_hex}; border-radius: 4px; "
            f"margin-top: 10px; padding-top: 12px; }}"
        )
        for attr in ("appearance_group", "translation_group", "ai_group", "backup_group"):
            grp = getattr(self, attr, None)
            if grp is not None:
                grp.setStyleSheet(gb_qss)
        for lbl_attr in ("lbl_argos_status", "lbl_ai_status"):
            lbl = getattr(self, lbl_attr, None)
            if lbl is not None:
                lbl.setStyleSheet(f"color: {t.text_heading}; font-size: 9pt;")
        if hasattr(self, "merge_status"):
            self.merge_status.setStyleSheet(f"color: {t.text_secondary}; font-size: 9pt;")
        chrome = getattr(self, "_cyber_popup_chrome", None)
        if chrome is not None and hasattr(chrome, "apply_theme"):
            chrome.apply_theme(mode)

    def _sync_sparks_checkbox_state(self, caret_checked: bool) -> None:
        """Auto-unchecks and disables Typing Sparks when Iridescent Caret is unchecked."""
        if not caret_checked:
            self.chk_fx_sparks.setChecked(False)
            self.chk_fx_sparks.setEnabled(False)
        else:
            self.chk_fx_sparks.setEnabled(True)

    @staticmethod
    def _set_combo_by_data(combo: QComboBox, value: str) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _apply_visual_effects_to_controls(self, config: VisualEffectsConfig) -> None:
        """Updates all Appearance & Visual Effects controls immediately from config."""
        cfg = sanitize_visual_effects_config(config)
        self._theme_mode = cfg.theme_mode
        if hasattr(self, "combo_theme_mode"):
            self.combo_theme_mode.blockSignals(True)
            self._set_combo_by_data(self.combo_theme_mode, cfg.theme_mode)
            self.combo_theme_mode.blockSignals(False)
        self.chk_fx_caret.setChecked(bool(cfg.iridescent_caret_enabled))
        self.chk_fx_sparks.setEnabled(bool(cfg.iridescent_caret_enabled))
        self.chk_fx_sparks.setChecked(bool(cfg.typing_sparks_enabled))
        self.chk_fx_scrollbars.setChecked(bool(cfg.iridescent_scrollbars_enabled))
        self.chk_fx_aurora_glow.setChecked(bool(cfg.aurora_glow_enabled))
        self.chk_fx_image_editor_neon.setChecked(bool(cfg.image_editor_neon_enabled))
        self._set_combo_by_data(self.combo_fx_intensity, cfg.intensity)
        self._set_combo_by_data(self.combo_fx_speed, cfg.speed)
        self._set_combo_by_data(self.combo_kaomoji_color_mode, cfg.kaomoji_color_mode)

    def get_visual_effects_config(self) -> VisualEffectsConfig:
        """Builds a sanitized VisualEffectsConfig from the current Preferences controls."""
        caret_on = self.chk_fx_caret.isChecked()
        sparks_on = self.chk_fx_sparks.isChecked() if caret_on else False
        selected_theme = (
            str(self.combo_theme_mode.currentData() or self._theme_mode)
            if hasattr(self, "combo_theme_mode")
            else self._theme_mode
        )
        return sanitize_visual_effects_config(
            VisualEffectsConfig(
                theme_mode=selected_theme,  # type: ignore[arg-type]
                iridescent_caret_enabled=caret_on,
                typing_sparks_enabled=sparks_on,
                iridescent_scrollbars_enabled=self.chk_fx_scrollbars.isChecked(),
                aurora_glow_enabled=self.chk_fx_aurora_glow.isChecked(),
                image_editor_neon_enabled=self.chk_fx_image_editor_neon.isChecked(),
                kaomoji_color_mode=normalize_kaomoji_color_mode(
                    self.combo_kaomoji_color_mode.currentData()
                ),
                intensity=str(self.combo_fx_intensity.currentData() or "normal"),  # type: ignore[arg-type]
                speed=str(self.combo_fx_speed.currentData() or "normal"),  # type: ignore[arg-type]
            )
        )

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
        fx_cfg = self.get_visual_effects_config()
        result: Dict[str, str] = {
            "ticket_prefix": self.txt_prefix.text().strip() or "INC-",
            "auto_save_delay_ms": str(self.spin_debounce.value()),
            "jpeg_quality": str(self.spin_quality.value()),
            "close_tab_action": self.combo_close_action.currentData(),
            "window_opacity": str(self.spin_opacity.value()),
            "autostart_enabled": "true" if self.chk_autostart.isChecked() else "false",
            "smart_restore_enabled": "true" if self.chk_smart_restore.isChecked() else "false",
            "fx_glass_context_menu_enabled": "true" if self.chk_glass_context_menu.isChecked() else "false",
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
        result.update(visual_effects_config_to_settings(fx_cfg))
        return result
