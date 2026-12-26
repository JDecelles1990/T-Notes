"""Settings configuration dialog for user preferences, Windows autostart, and backup exports."""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from src.core.autocomplete_engine import (
    AutocompleteConfig,
    autocomplete_config_to_settings,
    parse_custom_dictionary,
    sanitize_autocomplete_config,
)
from src.core.constants import APP_NAME
from src.core.editor_power_ops import (
    EditorPowerOpsConfig,
    editor_power_ops_config_to_settings,
    sanitize_editor_power_ops_config,
)
from src.core.notepadpp_features_config import (
    NOTEPADPP_FEATURE_PRESETS,
    NotepadPPFeaturesConfig,
    detect_active_notepadpp_preset,
    notepadpp_features_config_to_settings,
    sanitize_notepadpp_features_config,
)
from src.core.spellcheck_engine import (
    SpellCheckConfig,
    sanitize_spellcheck_config,
    spellcheck_config_to_settings,
)
from src.core.guideit_bridge import (
    GUIDEIT_EXE_SETTING_KEY,
    GUIDEIT_TAXONOMY_SETTING_KEY,
)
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
from src.ui.components.cyber_popup_chrome import (
    install_animated_gradient_text_all,
    install_cyber_popup_chrome,
)
from src.ui.components.zip_export_helper import prompt_and_export_all_notes_zip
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
        guideit_bridge_service: Optional[Any] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} Preferences")
        self.setMinimumSize(640, 480)
        self.resize(960, 680)
        self.setModal(True)

        self._settings = current_settings
        init_fx = sanitize_visual_effects_config(self._settings)
        self._theme_mode = init_fx.theme_mode
        self._legacy_iridescent_proxy = _LegacyIridescentToggleProxy(self)
        self.autostart_service = autostart_service
        self.backup_service = backup_service
        self.guideit_bridge_service = guideit_bridge_service
        self._ai_status_text = ai_status_text
        self._setup_ui()
        self.apply_theme(self._theme_mode)
        apply_glass_popups_to_window(self)
        chrome = install_cyber_popup_chrome(self, title=f"⚙️ {APP_NAME} Preferences")
        install_animated_gradient_text_all(self, self._cyber_clock, theme_mode=self._theme_mode)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        chrome._sync_chrome_geometry()
        QShortcut(QKeySequence("F11"), self, chrome.title_bar.toggle_maximize_restore)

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

        self.general_group = QGroupBox("General & Workspace", content_widget)
        general_group = self.general_group
        form = QFormLayout(general_group)
        form.setSpacing(8)

        # 1. Auto-Save Delay (ms)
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

        # Auto-Completion (Notepad++ Style) Group
        init_ac = sanitize_autocomplete_config(self._settings)
        init_npp = sanitize_notepadpp_features_config(self._settings)
        self._init_autocomplete_max_suggestions = init_ac.max_suggestions

        # Unified Notepad++ Editor Features Group (10 individual toggles + 1-click presets)
        self.notepadpp_features_group = QGroupBox("Notepad++ Editor Features", content_widget)
        self.notepadpp_features_group.setObjectName("notepadppFeaturesGroup")
        self.editor_power_ops_group = self.notepadpp_features_group
        self.notepadpp_features_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 10px;
            }
        """)
        npp_layout = QVBoxLayout(self.notepadpp_features_group)
        npp_layout.setSpacing(6)

        npp_preset_row = QHBoxLayout()
        npp_preset_row.setSpacing(6)
        self.btn_preset_npp_full = QPushButton("⚡ Full Notepad++", self.notepadpp_features_group)
        self.btn_preset_npp_full.setObjectName("btnPresetNppFull")
        self.btn_preset_npp_full.setCheckable(True)
        self.btn_preset_npp_full.setToolTip("Enable all 10 Notepad++ visual guides and editing tools")
        self.btn_preset_npp_full.clicked.connect(lambda: self._apply_notepadpp_preset("full"))

        self.btn_preset_npp_log_triage = QPushButton("🔍 Log Triage", self.notepadpp_features_group)
        self.btn_preset_npp_log_triage.setObjectName("btnPresetNppLogTriage")
        self.btn_preset_npp_log_triage.setCheckable(True)
        self.btn_preset_npp_log_triage.setToolTip(
            "Line numbers, Document Map, Smart Highlight, Line Ops, Regex Extract, Split Diff, "
            "Bookmarks & Column Editor; pauses Auto-Completion & Auto-Wrap"
        )
        self.btn_preset_npp_log_triage.clicked.connect(lambda: self._apply_notepadpp_preset("log_triage"))

        self.btn_preset_npp_minimalist = QPushButton("🧘 Minimalist", self.notepadpp_features_group)
        self.btn_preset_npp_minimalist.setObjectName("btnPresetNppMinimalist")
        self.btn_preset_npp_minimalist.setCheckable(True)
        self.btn_preset_npp_minimalist.setToolTip(
            "Disable all Notepad++ chrome and shortcuts for a clean scratchpad (preserves saved dictionary)"
        )
        self.btn_preset_npp_minimalist.clicked.connect(lambda: self._apply_notepadpp_preset("minimalist"))

        self.lbl_preset_npp_custom = QLabel("Custom", self.notepadpp_features_group)
        self.lbl_preset_npp_custom.setObjectName("lblPresetNppCustom")
        self.lbl_preset_npp_custom.setAlignment(Qt.AlignmentFlag.AlignCenter)

        npp_preset_row.addWidget(self.btn_preset_npp_full)
        npp_preset_row.addWidget(self.btn_preset_npp_log_triage)
        npp_preset_row.addWidget(self.btn_preset_npp_minimalist)
        npp_preset_row.addStretch(1)
        npp_preset_row.addWidget(self.lbl_preset_npp_custom)
        npp_layout.addLayout(npp_preset_row)

        npp_grid = QGridLayout()
        npp_grid.setHorizontalSpacing(14)
        npp_grid.setVerticalSpacing(5)

        lbl_col_guides = QLabel("Visual Guides", self.notepadpp_features_group)
        lbl_col_guides.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-weight: bold;")
        lbl_col_tools = QLabel("Editing & Triage Tools", self.notepadpp_features_group)
        lbl_col_tools.setStyleSheet("color: #94a3b8; font-size: 8.5pt; font-weight: bold;")
        npp_grid.addWidget(lbl_col_guides, 0, 0)
        npp_grid.addWidget(lbl_col_tools, 0, 1)

        self.chk_show_line_numbers = QCheckBox("Show Left-Side Line Numbers", self.notepadpp_features_group)
        self.chk_show_line_numbers.setToolTip("Display the monospaced left-side line number gutter in note editors")
        self.chk_show_line_numbers.setChecked(init_npp.show_line_numbers)

        self.chk_show_document_map = QCheckBox("Show Document Map (Minimap)", self.notepadpp_features_group)
        self.chk_show_document_map.setToolTip("Display a compact right-edge minimap for quick click/drag scrolling")
        self.chk_show_document_map.setChecked(init_npp.show_document_map)

        self.chk_smart_highlight = QCheckBox("Smart Occurrence Highlighting", self.notepadpp_features_group)
        self.chk_smart_highlight.setToolTip("Highlight matching words/tokens across the note when text is selected")
        self.chk_smart_highlight.setChecked(init_npp.smart_highlight_enabled)

        self.chk_line_bookmarks = QCheckBox("Line Bookmarks (Ctrl+F2 / F2)", self.notepadpp_features_group)
        self.chk_line_bookmarks.setToolTip(
            "Enable non-destructive line bookmarks (Ctrl+F2, F2, Shift+F2) and Bookmarks context menu"
        )
        self.chk_line_bookmarks.setChecked(init_npp.line_bookmarks_enabled)

        self.chk_autocomplete_enabled = QCheckBox(
            "Text Auto-Completion (Ctrl+Space)", self.notepadpp_features_group
        )
        self.chk_autocomplete_enabled.setToolTip(
            "Enable debounced Notepad++-style word & snippet auto-completion (Ctrl+Space)"
        )
        self.chk_autocomplete_enabled.setChecked(init_npp.autocomplete_enabled)

        self.chk_line_operations = QCheckBox(
            "Line Operations (Ctrl+D, Sort, Deduplicate)", self.notepadpp_features_group
        )
        self.chk_line_operations.setToolTip(
            "Enable Ctrl+D, Ctrl+Shift+Up/Down, and the Line Operations context menu"
        )
        self.chk_line_operations.setChecked(init_npp.line_operations_enabled)

        self.chk_auto_wrap_pairs = QCheckBox(
            "Auto-Wrap Quotes & Brackets", self.notepadpp_features_group
        )
        self.chk_auto_wrap_pairs.setToolTip(
            "Wrap selected text in quotes, parentheses, brackets, braces, or backticks when typed"
        )
        self.chk_auto_wrap_pairs.setChecked(init_npp.auto_wrap_pairs_enabled)

        self.chk_regex_find_extract = QCheckBox(
            "Regex Find/Replace & Extract Matching Lines", self.notepadpp_features_group
        )
        self.chk_regex_find_extract.setToolTip(
            "Show Regex (.*), Whole Word (W), and Extract Matching Lines controls in the Find bar (Ctrl+F)"
        )
        self.chk_regex_find_extract.setChecked(init_npp.regex_find_and_extract_enabled)

        self.chk_split_diff = QCheckBox(
            "Split-View Diff / Compare (Ctrl+Alt+Shift+D)", self.notepadpp_features_group
        )
        self.chk_split_diff.setToolTip(
            "Show the Compare Split Panes (⇄) button and enable Ctrl+Alt+Shift+D diff mode"
        )
        self.chk_split_diff.setChecked(init_npp.split_diff_enabled)

        self.chk_column_editor = QCheckBox("Column Editor (Alt+C)", self.notepadpp_features_group)
        self.chk_column_editor.setToolTip(
            "Enable the Column Editor dialog (Alt+C) with MSP/PowerShell presets"
        )
        self.chk_column_editor.setChecked(init_npp.column_editor_enabled)

        npp_grid.addWidget(self.chk_show_line_numbers, 1, 0)
        npp_grid.addWidget(self.chk_show_document_map, 2, 0)
        npp_grid.addWidget(self.chk_smart_highlight, 3, 0)
        npp_grid.addWidget(self.chk_line_bookmarks, 4, 0)

        npp_grid.addWidget(self.chk_autocomplete_enabled, 1, 1)
        npp_grid.addWidget(self.chk_line_operations, 2, 1)
        npp_grid.addWidget(self.chk_auto_wrap_pairs, 3, 1)
        npp_grid.addWidget(self.chk_regex_find_extract, 4, 1)
        npp_grid.addWidget(self.chk_split_diff, 5, 1)
        npp_grid.addWidget(self.chk_column_editor, 6, 1)
        npp_layout.addLayout(npp_grid)

        layout.addWidget(self.notepadpp_features_group)

        # Spell-Check (Text Correction) Group (separate from the 10-toggle Notepad++ preset contract)
        init_sc = sanitize_spellcheck_config(self._settings)
        self.spellcheck_group = QGroupBox("Spell-Check (Text Correction)", content_widget)
        self.spellcheck_group.setObjectName("spellcheckSettingsGroup")
        sc_layout = QHBoxLayout(self.spellcheck_group)
        sc_layout.setSpacing(10)

        self.chk_spellcheck_enabled = QCheckBox(
            "Enable Bilingual Spell-Check (Red Underline)",
            self.spellcheck_group,
        )
        self.chk_spellcheck_enabled.setObjectName("chkSpellcheckEnabled")
        self.chk_spellcheck_enabled.setToolTip(
            "Highlights possible typos with a wavy coral-red underline (offline, IT-safe, non-destructive)"
        )
        self.chk_spellcheck_enabled.setChecked(init_sc.enabled)

        self.lbl_spellcheck_language = QLabel("Language:", self.spellcheck_group)
        self.combo_spellcheck_language = QComboBox(self.spellcheck_group)
        self.combo_spellcheck_language.setObjectName("comboSpellcheckLanguage")
        self.combo_spellcheck_language.addItem("Bilingual (EN + FR)", "bilingual")
        self.combo_spellcheck_language.addItem("English Only", "en")
        self.combo_spellcheck_language.addItem("Français Only", "fr")
        self._set_combo_by_data(self.combo_spellcheck_language, init_sc.language)
        self.combo_spellcheck_language.setEnabled(init_sc.enabled)
        self.chk_spellcheck_enabled.toggled.connect(self.combo_spellcheck_language.setEnabled)

        sc_layout.addWidget(self.chk_spellcheck_enabled)
        sc_layout.addStretch(1)
        sc_layout.addWidget(self.lbl_spellcheck_language)
        sc_layout.addWidget(self.combo_spellcheck_language)
        layout.addWidget(self.spellcheck_group)

        self.autocomplete_group = QGroupBox("Auto-Completion (Notepad++ Style)", content_widget)
        self.autocomplete_group.setObjectName("autocompleteSettingsGroup")
        self.autocomplete_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 10px;
            }
        """)
        ac_layout = QVBoxLayout(self.autocomplete_group)
        ac_layout.setSpacing(6)

        ac_form = QFormLayout()
        ac_form.setSpacing(6)
        self.spin_autocomplete_min_chars = QSpinBox(self.autocomplete_group)
        self.spin_autocomplete_min_chars.setRange(2, 6)
        self.spin_autocomplete_min_chars.setValue(init_ac.min_chars)
        ac_form.addRow("Min Characters to Trigger:", self.spin_autocomplete_min_chars)
        ac_layout.addLayout(ac_form)

        self.chk_autocomplete_accept_tab = QCheckBox("Accept Suggestion with Tab", self.autocomplete_group)
        self.chk_autocomplete_accept_tab.setChecked(init_ac.accept_with_tab)
        self.chk_autocomplete_accept_enter = QCheckBox("Accept Suggestion with Enter", self.autocomplete_group)
        self.chk_autocomplete_accept_enter.setChecked(init_ac.accept_with_enter)
        self.chk_autocomplete_include_open_tabs = QCheckBox(
            "Include Open Tabs & Company Context", self.autocomplete_group
        )
        self.chk_autocomplete_include_open_tabs.setChecked(init_ac.include_open_tabs)
        self.chk_autocomplete_include_it_glossary = QCheckBox(
            "Include Bilingual EN/FR IT Glossary", self.autocomplete_group
        )
        self.chk_autocomplete_include_it_glossary.setChecked(init_ac.include_it_glossary)
        self.chk_autocomplete_include_custom = QCheckBox(
            "Include Custom User Dictionary & Snippets", self.autocomplete_group
        )
        self.chk_autocomplete_include_custom.setChecked(init_ac.include_custom_dictionary)

        for chk in (
            self.chk_autocomplete_accept_tab,
            self.chk_autocomplete_accept_enter,
            self.chk_autocomplete_include_open_tabs,
            self.chk_autocomplete_include_it_glossary,
            self.chk_autocomplete_include_custom,
        ):
            ac_layout.addWidget(chk)

        self.txt_custom_dictionary = QPlainTextEdit(self.autocomplete_group)
        self.txt_custom_dictionary.setObjectName("txtCustomDictionary")
        mono_font = QFont("Consolas")
        mono_font.setStyleHint(QFont.StyleHint.Monospace)
        mono_font.setPointSize(9)
        self.txt_custom_dictionary.setFont(mono_font)
        self.txt_custom_dictionary.setFixedHeight(105)
        self.txt_custom_dictionary.setPlaceholderText(
            "One term per line, or trigger => expansion (use \\n for line breaks)\n"
            "# Lines starting with # are comments\n"
            "gpuf => gpupdate /force\n"
            ";mfa => Please approve the Microsoft Authenticator prompt."
        )
        self.txt_custom_dictionary.setPlainText(init_ac.custom_dictionary_raw)
        ac_layout.addWidget(self.txt_custom_dictionary)

        dict_footer = QHBoxLayout()
        dict_footer.setSpacing(6)
        self.lbl_custom_dict_count = QLabel("", self.autocomplete_group)
        self.lbl_custom_dict_count.setStyleSheet("color: #9cdcfe; font-size: 8.5pt;")
        dict_footer.addWidget(self.lbl_custom_dict_count, 1)

        self.btn_import_custom_dict = QPushButton("Import .txt", self.autocomplete_group)
        self.btn_import_custom_dict.setToolTip("Load UTF-8 custom dictionary entries from a .txt file")
        self.btn_import_custom_dict.clicked.connect(self._on_import_custom_dict_clicked)
        dict_footer.addWidget(self.btn_import_custom_dict)

        self.btn_export_custom_dict = QPushButton("Export .txt", self.autocomplete_group)
        self.btn_export_custom_dict.setToolTip("Save custom dictionary entries to a UTF-8 .txt file")
        self.btn_export_custom_dict.clicked.connect(self._on_export_custom_dict_clicked)
        dict_footer.addWidget(self.btn_export_custom_dict)
        ac_layout.addLayout(dict_footer)

        self.txt_custom_dictionary.textChanged.connect(self._update_custom_dict_count_label)
        self._update_custom_dict_count_label()
        layout.addWidget(self.autocomplete_group)

        self._notepadpp_checkboxes = (
            self.chk_show_line_numbers,
            self.chk_show_document_map,
            self.chk_autocomplete_enabled,
            self.chk_smart_highlight,
            self.chk_line_operations,
            self.chk_auto_wrap_pairs,
            self.chk_regex_find_extract,
            self.chk_split_diff,
            self.chk_line_bookmarks,
            self.chk_column_editor,
        )
        for chk in self._notepadpp_checkboxes:
            chk.toggled.connect(self._refresh_notepadpp_preset_pills)
        self.chk_autocomplete_enabled.toggled.connect(self._sync_autocomplete_subcontrols_enabled)
        self._sync_autocomplete_subcontrols_enabled(init_npp.autocomplete_enabled)
        self._refresh_notepadpp_preset_pills()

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

        # GuideIT Master Bridge Group (read-only taxonomy sync + detached launcher)
        self.guideit_group = QGroupBox("GuideIT Master Bridge", content_widget)
        self.guideit_group.setObjectName("guideitBridgeGroup")
        self.guideit_group.setStyleSheet("""
            QGroupBox {
                color: #9cdcfe;
                font-weight: bold;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                margin-top: 10px;
                padding-top: 12px;
            }
        """)
        gi_form = QFormLayout(self.guideit_group)
        gi_form.setSpacing(8)

        exe_row = QHBoxLayout()
        exe_row.setSpacing(6)
        self.txt_guideit_exe = QLineEdit(self._settings.get(GUIDEIT_EXE_SETTING_KEY, ""), self.guideit_group)
        self.txt_guideit_exe.setPlaceholderText("Path to GuideIT_Master.exe")
        self.btn_browse_guideit_exe = QPushButton("Browse…", self.guideit_group)
        self.btn_browse_guideit_exe.clicked.connect(self._on_browse_guideit_exe)
        exe_row.addWidget(self.txt_guideit_exe, 1)
        exe_row.addWidget(self.btn_browse_guideit_exe)
        gi_form.addRow("Executable Path:", exe_row)

        tax_row = QHBoxLayout()
        tax_row.setSpacing(6)
        self.txt_guideit_taxonomy = QLineEdit(self._settings.get(GUIDEIT_TAXONOMY_SETTING_KEY, ""), self.guideit_group)
        self.txt_guideit_taxonomy.setPlaceholderText(r"%LOCALAPPDATA%\GuideIT_Master\bridge\taxonomy_export.json")
        self.txt_guideit_taxonomy.textChanged.connect(lambda _t: self._refresh_guideit_status_label())
        self.btn_browse_guideit_taxonomy = QPushButton("Browse…", self.guideit_group)
        self.btn_browse_guideit_taxonomy.clicked.connect(self._on_browse_guideit_taxonomy)
        tax_row.addWidget(self.txt_guideit_taxonomy, 1)
        tax_row.addWidget(self.btn_browse_guideit_taxonomy)
        gi_form.addRow("Taxonomy Export JSON:", tax_row)

        gi_status_row = QHBoxLayout()
        gi_status_row.setSpacing(8)
        self.btn_guideit_autodetect = QPushButton("🔍 Auto-Detect", self.guideit_group)
        self.btn_guideit_autodetect.clicked.connect(self._on_autodetect_guideit)
        self.lbl_guideit_status = QLabel("Bundled 28 Tags", self.guideit_group)
        self.lbl_guideit_status.setStyleSheet("color: #9cdcfe; font-size: 9pt;")
        gi_status_row.addWidget(self.btn_guideit_autodetect)
        gi_status_row.addWidget(self.lbl_guideit_status, 1)
        gi_form.addRow("Bridge Status:", gi_status_row)
        layout.addWidget(self.guideit_group)
        self._refresh_guideit_status_label()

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

        self.btn_export_zip = QPushButton("📦 Export All Notes (ZIP)...")
        self.btn_export_zip.setToolTip(
            "Exports all current and history notes (grouped by company in history/) and embedded screenshots into a ZIP archive"
        )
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
        gb_bg = "rgba(248, 250, 252, 0.88)" if mode == "light" else "rgba(11, 15, 36, 0.72)"
        gb_qss = (
            f"QGroupBox {{ background: {gb_bg}; color: {t.text_heading}; font-weight: bold; "
            f"border: 1px solid transparent; border-radius: 10px; "
            f"margin-top: 13px; padding: 14px 10px 10px 10px; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; "
            f"left: 16px; top: 2px; padding: 2px 8px; }}"
        )
        for attr in (
            "general_group",
            "appearance_group",
            "notepadpp_features_group",
            "spellcheck_group",
            "autocomplete_group",
            "translation_group",
            "ai_group",
            "guideit_group",
            "backup_group",
        ):
            grp = getattr(self, attr, None)
            if grp is not None:
                grp.setStyleSheet(gb_qss)
        for lbl_attr in ("lbl_argos_status", "lbl_ai_status", "lbl_guideit_status", "lbl_custom_dict_count"):
            lbl = getattr(self, lbl_attr, None)
            if lbl is not None:
                lbl.setStyleSheet(f"color: {t.text_heading}; font-size: 9pt;")
        if hasattr(self, "merge_status"):
            self.merge_status.setStyleSheet(f"color: {t.text_secondary}; font-size: 9pt;")
        if hasattr(self, "lbl_preset_npp_custom"):
            self._refresh_notepadpp_preset_pills()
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

    def _update_custom_dict_count_label(self) -> None:
        if not hasattr(self, "lbl_custom_dict_count") or not hasattr(self, "txt_custom_dictionary"):
            return
        count = len(parse_custom_dictionary(self.txt_custom_dictionary.toPlainText()))
        noun = "entry" if count == 1 else "entries"
        self.lbl_custom_dict_count.setText(f"{count} {noun}")

    def import_custom_dictionary_from_file(self, file_path: str | Path) -> int:
        """Loads a UTF-8 .txt custom dictionary into the editor preview before Save."""
        raw = Path(file_path).read_text(encoding="utf-8")
        self.txt_custom_dictionary.setPlainText(raw)
        self._update_custom_dict_count_label()
        return len(parse_custom_dictionary(raw))

    def export_custom_dictionary_to_file(self, file_path: str | Path) -> int:
        """Writes the current custom dictionary editor text to a UTF-8 .txt file."""
        raw = self.txt_custom_dictionary.toPlainText()
        Path(file_path).write_text(raw, encoding="utf-8")
        return len(parse_custom_dictionary(raw))

    def _on_import_custom_dict_clicked(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Import Custom Dictionary (.txt)",
            "",
            "Text Files (*.txt);;All Files (*)",
        )
        if not chosen:
            return
        try:
            self.import_custom_dictionary_from_file(chosen)
        except Exception as exc:
            QMessageBox.warning(self, "Import Error", f"Could not import custom dictionary: {exc}")

    def _on_export_custom_dict_clicked(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Export Custom Dictionary (.txt)",
            "tnotes_custom_dictionary.txt",
            "Text Files (*.txt);;All Files (*)",
        )
        if not chosen:
            return
        try:
            self.export_custom_dictionary_to_file(chosen)
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", f"Could not export custom dictionary: {exc}")

    def get_autocomplete_config(self) -> AutocompleteConfig:
        """Builds a sanitized AutocompleteConfig from the current Preferences controls."""
        return sanitize_autocomplete_config(
            AutocompleteConfig(
                enabled=self.chk_autocomplete_enabled.isChecked(),
                min_chars=self.spin_autocomplete_min_chars.value(),
                accept_with_tab=self.chk_autocomplete_accept_tab.isChecked(),
                accept_with_enter=self.chk_autocomplete_accept_enter.isChecked(),
                include_open_tabs=self.chk_autocomplete_include_open_tabs.isChecked(),
                include_it_glossary=self.chk_autocomplete_include_it_glossary.isChecked(),
                max_suggestions=getattr(self, "_init_autocomplete_max_suggestions", 8),
                include_custom_dictionary=self.chk_autocomplete_include_custom.isChecked(),
                custom_dictionary_raw=self.txt_custom_dictionary.toPlainText(),
            )
        )

    def _sync_autocomplete_subcontrols_enabled(self, enabled: bool) -> None:
        """Enables/disables Auto-Completion sub-options without altering saved dictionary text."""
        on = bool(enabled)
        for attr in (
            "spin_autocomplete_min_chars",
            "chk_autocomplete_accept_tab",
            "chk_autocomplete_accept_enter",
            "chk_autocomplete_include_open_tabs",
            "chk_autocomplete_include_it_glossary",
            "chk_autocomplete_include_custom",
            "txt_custom_dictionary",
            "btn_import_custom_dict",
            "btn_export_custom_dict",
        ):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setEnabled(on)

    def _apply_notepadpp_preset(self, preset_key: str) -> None:
        """Applies a one-click Notepad++ feature preset to dialog checkboxes without persisting."""
        preset = NOTEPADPP_FEATURE_PRESETS.get(preset_key)
        if preset is None:
            return
        mapping = (
            (self.chk_show_line_numbers, preset.show_line_numbers),
            (self.chk_show_document_map, preset.show_document_map),
            (self.chk_autocomplete_enabled, preset.autocomplete_enabled),
            (self.chk_smart_highlight, preset.smart_highlight_enabled),
            (self.chk_line_operations, preset.line_operations_enabled),
            (self.chk_auto_wrap_pairs, preset.auto_wrap_pairs_enabled),
            (self.chk_regex_find_extract, preset.regex_find_and_extract_enabled),
            (self.chk_split_diff, preset.split_diff_enabled),
            (self.chk_line_bookmarks, preset.line_bookmarks_enabled),
            (self.chk_column_editor, preset.column_editor_enabled),
        )
        for chk, val in mapping:
            chk.blockSignals(True)
            chk.setChecked(bool(val))
            chk.blockSignals(False)
        self._sync_autocomplete_subcontrols_enabled(preset.autocomplete_enabled)
        self._refresh_notepadpp_preset_pills()

    def _refresh_notepadpp_preset_pills(self, *_args) -> None:
        """Highlights the active preset button or Custom pill based on current checkbox states."""
        if not hasattr(self, "lbl_preset_npp_custom"):
            return
        active = detect_active_notepadpp_preset(self.get_notepadpp_features_config())
        is_light = str(getattr(self, "_theme_mode", "dark")).strip().lower() == "light"
        btn_map = (
            (self.btn_preset_npp_full, active == "full"),
            (self.btn_preset_npp_log_triage, active == "log_triage"),
            (self.btn_preset_npp_minimalist, active == "minimalist"),
        )
        for btn, is_active in btn_map:
            btn.blockSignals(True)
            btn.setChecked(is_active)
            btn.blockSignals(False)
            if is_active:
                accent = "#0284c7" if is_light else "#38f9ff"
                bg = "rgba(2, 132, 199, 0.18)" if is_light else "rgba(56, 249, 255, 0.18)"
                fg = "#0f172a" if is_light else "#e0f2fe"
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {bg}; border: 1px solid {accent}; "
                    f"color: {fg}; font-weight: bold; border-radius: 10px; padding: 3px 10px; }}"
                )
            else:
                border = "#cbd5e1" if is_light else "#3c3c3c"
                bg = "rgba(241, 245, 249, 0.85)" if is_light else "rgba(30, 41, 59, 0.72)"
                fg = "#475569" if is_light else "#cbd5e1"
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {bg}; border: 1px solid {border}; "
                    f"color: {fg}; border-radius: 10px; padding: 3px 10px; }}"
                )
        if active == "custom":
            self.lbl_preset_npp_custom.setStyleSheet(
                "QLabel { background-color: rgba(251, 191, 36, 0.20); color: #fbbf24; "
                "border: 1px solid #fbbf24; border-radius: 10px; padding: 2px 8px; "
                "font-size: 8.5pt; font-weight: bold; }"
                if not is_light
                else "QLabel { background-color: rgba(217, 119, 6, 0.14); color: #b45309; "
                "border: 1px solid #d97706; border-radius: 10px; padding: 2px 8px; "
                "font-size: 8.5pt; font-weight: bold; }"
            )
        else:
            self.lbl_preset_npp_custom.setStyleSheet(
                "QLabel { background-color: transparent; color: #64748b; "
                "border: 1px solid #334155; border-radius: 10px; padding: 2px 8px; "
                "font-size: 8.5pt; }"
                if not is_light
                else "QLabel { background-color: transparent; color: #94a3b8; "
                "border: 1px solid #cbd5e1; border-radius: 10px; padding: 2px 8px; "
                "font-size: 8.5pt; }"
            )

    def get_notepadpp_features_config(self) -> NotepadPPFeaturesConfig:
        """Builds a sanitized NotepadPPFeaturesConfig from the current Preferences controls."""
        return sanitize_notepadpp_features_config(
            NotepadPPFeaturesConfig(
                show_line_numbers=self.chk_show_line_numbers.isChecked(),
                show_document_map=self.chk_show_document_map.isChecked(),
                autocomplete_enabled=self.chk_autocomplete_enabled.isChecked(),
                smart_highlight_enabled=self.chk_smart_highlight.isChecked(),
                line_operations_enabled=self.chk_line_operations.isChecked(),
                auto_wrap_pairs_enabled=self.chk_auto_wrap_pairs.isChecked(),
                regex_find_and_extract_enabled=self.chk_regex_find_extract.isChecked(),
                split_diff_enabled=self.chk_split_diff.isChecked(),
                line_bookmarks_enabled=self.chk_line_bookmarks.isChecked(),
                column_editor_enabled=self.chk_column_editor.isChecked(),
            )
        )

    def get_editor_power_ops_config(self) -> EditorPowerOpsConfig:
        """Builds a sanitized EditorPowerOpsConfig from the current Preferences controls."""
        return sanitize_editor_power_ops_config(
            EditorPowerOpsConfig(
                show_line_numbers=self.chk_show_line_numbers.isChecked(),
                smart_highlight_enabled=self.chk_smart_highlight.isChecked(),
                auto_wrap_pairs_enabled=self.chk_auto_wrap_pairs.isChecked(),
            )
        )

    def get_spellcheck_config(self) -> SpellCheckConfig:
        """Builds a sanitized SpellCheckConfig from the current Preferences controls."""
        return sanitize_spellcheck_config(
            SpellCheckConfig(
                enabled=self.chk_spellcheck_enabled.isChecked(),
                language=str(self.combo_spellcheck_language.currentData() or "bilingual"),  # type: ignore[arg-type]
            )
        )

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
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
            chrome = getattr(self, "_cyber_popup_chrome", None)
            if chrome is not None:
                chrome._sync_chrome_geometry()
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
        """Prompts destination (defaulting to Downloads) and exports categorized notes ZIP archive."""
        prompt_and_export_all_notes_zip(
            self,
            self.backup_service,
            show_success_dialog=True,
        )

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

    def _on_browse_guideit_exe(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select GuideIT Master Executable",
            self.txt_guideit_exe.text().strip(),
            "Executables (*.exe);;All Files (*)",
        )
        if chosen:
            self.txt_guideit_exe.setText(chosen)

    def _on_browse_guideit_taxonomy(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select GuideIT taxonomy_export.json",
            self.txt_guideit_taxonomy.text().strip(),
            "JSON Files (*.json);;All Files (*)",
        )
        if chosen:
            self.txt_guideit_taxonomy.setText(chosen)
            self._refresh_guideit_status_label()

    def _on_autodetect_guideit(self) -> None:
        if self.guideit_bridge_service is None:
            from src.services.guideit_bridge_service import GuideITBridgeService
            svc = GuideITBridgeService()
        else:
            svc = self.guideit_bridge_service
        detected = svc.auto_detect_paths()
        if detected.executable_path:
            self.txt_guideit_exe.setText(detected.executable_path)
        if detected.taxonomy_export_path:
            self.txt_guideit_taxonomy.setText(detected.taxonomy_export_path)
        self._refresh_guideit_status_label()

    def _refresh_guideit_status_label(self) -> None:
        if not hasattr(self, "lbl_guideit_status"):
            return
        if self.guideit_bridge_service is not None:
            svc = self.guideit_bridge_service
        else:
            from src.services.guideit_bridge_service import GuideITBridgeService
            svc = GuideITBridgeService()
        mode, summary = svc.get_status_summary(
            taxonomy_export_path=self.txt_guideit_taxonomy.text().strip()
        )
        if mode == "live_guideit":
            self.lbl_guideit_status.setText("Live GuideIT Sync")
        else:
            self.lbl_guideit_status.setText("Bundled 28 Tags")
        self.lbl_guideit_status.setToolTip(summary)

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
            GUIDEIT_EXE_SETTING_KEY: self.txt_guideit_exe.text().strip(),
            GUIDEIT_TAXONOMY_SETTING_KEY: self.txt_guideit_taxonomy.text().strip(),
        }
        result.update(visual_effects_config_to_settings(fx_cfg))
        result.update(autocomplete_config_to_settings(self.get_autocomplete_config()))
        result.update(editor_power_ops_config_to_settings(self.get_editor_power_ops_config()))
        result.update(notepadpp_features_config_to_settings(self.get_notepadpp_features_config()))
        result.update(spellcheck_config_to_settings(self.get_spellcheck_config()))
        return result
