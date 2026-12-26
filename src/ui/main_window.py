"""Main application window for TechPad."""

import ctypes
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Optional, Sequence
from PySide6.QtCore import QEvent, QMarginsF, QMimeData, QPoint, QRectF, QSignalBlocker, QSize, QSizeF, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QColor, QDesktopServices, QFont, QGuiApplication, QKeySequence, QMoveEvent, QPageLayout, QPainter, QResizeEvent, QScreen, QShortcut, QShowEvent, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from src.core.constants import (
    APP_NAME,
    APP_VERSION,
    AUTO_SAVE_DEBOUNCE_MS,
    LOG_BADGES,
    TICKET_SKELETONS,
)
from src.core.debouncer import DebounceTimer
from src.core.editor_performance import (
    compute_autosave_debounce_ms,
    compute_telemetry_debounce_ms,
    should_pause_decorative_animations,
)
from src.core.global_hotkey import GlobalHotkeyManager
from src.core.global_shortcuts import match_global_shortcut
from dataclasses import replace as _dc_replace
from src.core.iridescent_fx import (
    VisualEffectsConfig,
    sanitize_visual_effects_config,
)
from src.core.kaomoji_colorizer import (
    KAOMOJI_COLOR_MODE_SEMANTIC,
    normalize_kaomoji_color_mode,
    opposite_kaomoji_color_mode,
)
from src.core.m365_execution_guard import M365ExecutionCoordinator, OWNER_MAIN
from src.core.ticket_placement import (
    DETACHED_LEFT,
    DETACHED_SPLIT,
    MAIN_LEFT,
    MAIN_SPLIT,
    TicketLocationEntry,
    TicketPlacementManager,
)
from src.services.image_service import ImageService
from src.services.active_export_service import ActiveExportService
import html as html_stdlib
from src.services.html_export_service import HtmlExportService, PaneExportInput
from src.repositories.embedding_repository import EmbeddingRepository
from src.services.ai import (
    BackgroundEmbeddingIndexer,
    OllamaQtBridge,
    OllamaRuntimeConfig,
    PROFILE_GPU16K_CPU_EMBED,
    ScreenshotOcrResult,
)
from src.core.autocomplete_engine import (
    AutocompleteConfig,
    append_to_custom_dictionary,
    autocomplete_config_to_settings,
    sanitize_autocomplete_config,
    tokenize_document_words,
)
from src.core.editor_power_ops import (
    EditorPowerOpsConfig,
    sanitize_editor_power_ops_config,
)
from src.core.notepadpp_features_config import (
    NotepadPPFeaturesConfig,
    sanitize_notepadpp_features_config,
)
from src.core.spellcheck_engine import (
    SpellCheckConfig,
    collect_company_contact_terms,
    sanitize_spellcheck_config,
)
from src.services.ollama_action_service import load_verified_m365_catalog_hints
from src.services.ollama_client import OllamaClient
from src.services.quick_tools_ai_service import QuickToolsAiService
from src.services.m365_diagnosis_service import M365DiagnosisService
from src.services.next_steps_service import NextStepsResult, NextStepsService
from src.services.pii_scrubber_service import PiiScrubberService
from src.services.similar_tickets_service import SimilarTicketsService
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import (
    TicketContext,
    TicketContextBuilder,
    TicketContextRequest,
)
from src.services.translation_service import TranslationResult, TranslationService
from src.services.m365_company_store import PersistentCompanyDirectory
from src.services.company_service import CompanyService
from src.repositories.m365_company_repository import M365CompanyRepository
from src.services.scratchpad_service import ScratchpadService
from src.core.guideit_bridge import resolve_guideit_launch_hint
from src.services.guideit_bridge_service import GuideITBridgeService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.ui.components.context_tools_workers import NextStepsWorker
from src.ui.dialogs.pii_scrubber_dialog import PiiScrubberDialog
from src.ui.components.company_directory_page import CompanyDirectoryPage
from src.ui.components.custom_title_bar import CustomTitleBar
from src.ui.components.editor import TechPadEditor
from src.ui.components.split_diff_bar import SplitDiffBar, SplitDiffController
from src.ui.components.tts_reader_controller import TtsReaderCoordinator
from src.ui.components.glow_effect import (
    AuroraAccentBar,
    apply_glow_to_buttons,
    apply_glow_to_inputs,
    pulse_widget_glow,
)
from src.ui.components.glass_backdrop import install_glass_backdrop
from src.ui.components.iridescent_glass_menu import (
    IridescentGlassMenu,
    apply_glass_popups_to_window,
    is_global_glass_menu_enabled,
    set_global_glass_menu_enabled,
)
from src.ui.components.neon_scrollbar import (
    apply_iridescent_fx_to_window,
    apply_visual_effects_to_window,
    set_global_iridescent_fx_enabled,
    set_global_visual_effects_config,
    stop_iridescent_fx_in_window,
)
from src.ui.components.panel_transition import PanelWidthTransition, fade_in_widget
from src.ui.dialogs.command_palette_dialog import CommandPaletteDialog, PaletteEntry
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog
from src.ui.components.history_drawer import HistoryDrawer
from src.ui.components.history_search_page import HistorySearchPage
from src.ui.components.similar_tickets_worker import (
    ResolutionRecapWorker,
    SimilarTicketsWorker,
)
from src.ui.components.system_tray import TechPadSystemTray, get_or_create_app_icon
from src.ui.components.tab_widget import TechPadTabWidget
from src.ui.components.toolbar import TechPadToolBar
from src.ui.components.zip_export_helper import prompt_and_export_all_notes_zip
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.translation_worker import TranslationWorker
from src.ui.components.window_chrome import (
    CompactLabel,
    FramelessResizeFilter,
    apply_save_status_pill_style,
    build_active_ticket_toggle_button,
    build_status_bar_pills,
    build_vip_badge_pill,
    format_active_ticket_text,
    format_telemetry_text,
    update_vip_badge_pill,
)
from src.core.contacts_model import format_contacts_tooltip_lines
from src.ui.detached_window import DetachedTicketWindow
from src.database.history_fts import suggest_taxonomy_for_text
from src.ui.components.taxonomy_pill_selector import (
    TaxonomyPillSelector,
    persist_taxonomy_assignments,
)
from src.ui.dialogs.add_template_dialog import AddTemplateDialog
from src.ui.dialogs.archive_taxonomy_dialog import ArchiveTaxonomyDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog
from src.services.summary_formatter_service import SummaryFormatterService
from src.repositories.m365_custom_script_repository import M365CustomScriptRepository
from src.repositories.m365_skill_repository import M365SkillRepository
from src.services.m365_custom_script_service import M365CustomScriptService
from src.services.m365_skill_service import M365SkillService
from src.ui.m365.launcher_widget import M365LauncherWidget


class TechPadMainWindow(QMainWindow):
    """Main window integrating tabs, rich-text editor, toolbar, auto-save, and history drawer."""

    def __init__(
        self,
        scratchpad_service: ScratchpadService,
        image_service: ImageService,
        session_service: SessionService,
        autostart_service: Optional[Any] = None,
        backup_service: Optional[Any] = None,
        settings_service: Optional[SettingsService] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service
        self.session_service = session_service
        self.settings_service = settings_service or (
            getattr(session_service, "settings_service", None) if session_service is not None else None
        )
        self.guideit_bridge_service = GuideITBridgeService(settings_service=self.settings_service)
        self.active_export_service = ActiveExportService(scratchpad_service, image_service)
        self.html_export_service = HtmlExportService(image_service=self.image_service)
        self.autostart_service = autostart_service
        self.backup_service = backup_service

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} — Technician Scratchpad")
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.setMouseTracking(True)
        self._resize_border_width: int = 6
        self._resize_cursor_active: bool = False
        self._frameless_resize_filter = FramelessResizeFilter(self, border_width=self._resize_border_width)
        self._clamping_geometry: bool = False
        self.resize(1100, 750)
        self.setMinimumSize(660, 400)

        # Pending saves tracking: {scratchpad_id: DebounceTimer}
        self._debounce_timers: dict[int, DebounceTimer] = {}
        self._force_quit: bool = False
        self._shutdown_accepted = False
        self._note_revisions: dict[int, int] = {}
        self._first_minimize_to_tray: bool = True
        self._notes_visibility = {}
        self._notes_enabled = {}
        self._workspace_restore_ticket = None
        self._dirty_scratchpad_ids: set[int] = set()
        self._workspace_switching = False
        self._user_history_drawer_open: bool = False
        self._history_auto_collapsed: bool = False
        self._user_split_view_active: bool = False
        self._split_auto_single_pane: bool = False
        self._compact_active_pane: int = 0
        self._saved_splitter_sizes: list[int] = []
        self._logical_active_scratchpad_id = None
        self._restoring_workspace: bool = False
        self.placement_manager = TicketPlacementManager()
        self.m365_execution_coordinator = M365ExecutionCoordinator()
        self.tts_coordinator = TtsReaderCoordinator(
            scratchpad_service=self.scratchpad_service,
            settings_service=self.settings_service,
            parent=self,
        )
        self._last_primary_tab_id: Optional[int] = None
        self._last_secondary_tab_id: Optional[int] = None
        self._detached_window: Optional[DetachedTicketWindow] = None
        self._translation_in_flight: bool = False
        self._active_translation_worker: Optional[TranslationWorker] = None
        self._ocr_seq: int = 0
        self._ocr_tasks: dict[str, tuple[Any, TechPadEditor, int]] = {}
        self._similar_request_seq: int = 0
        self._similar_last_signature: str = ""
        self._similar_context_builder = TicketContextBuilder(TechToolsService)
        self._similar_debounce_timer = QTimer(self)
        self._similar_debounce_timer.setSingleShot(True)
        self._similar_debounce_timer.setInterval(1200)
        self._similar_debounce_timer.timeout.connect(self._run_similar_tickets_search)

        # Local AI Bridge & Debounced Background Embedding Indexer
        db_mgr = getattr(getattr(self.scratchpad_service, "repo", None), "db", None)
        ai_settings = self.session_service.get_settings() if self.session_service else {}
        ai_profile = ai_settings.get("ai_vram_profile", PROFILE_GPU16K_CPU_EMBED)
        ai_host = ai_settings.get("ollama_base_url", "http://127.0.0.1:11434")
        ai_paused = ai_settings.get("ai_indexing_paused", "false").strip().lower() == "true"
        self.embedding_repo = EmbeddingRepository(db_mgr) if db_mgr is not None else None
        self.ai_bridge = OllamaQtBridge(
            config=OllamaRuntimeConfig.from_profile(ai_profile, host=ai_host),
            parent=self,
        )
        self.ai_bridge.result_ready.connect(self._on_ai_bridge_result)
        self.ai_bridge.error_occurred.connect(self._on_ai_bridge_error)
        self.embedding_indexer = (
            BackgroundEmbeddingIndexer(
                self.embedding_repo,
                self.ai_bridge,
                paused=ai_paused,
                parent=self,
            )
            if self.embedding_repo is not None
            else None
        )
        if self.embedding_indexer is not None:
            self.embedding_indexer.batch_indexed.connect(self._on_embeddings_batch_indexed)

        # Coalesced UI timers to avoid blocking drag/keystroke paths on large docs
        self._toolbar_sync_timer = QTimer(self)
        self._toolbar_sync_timer.setSingleShot(True)
        self._toolbar_sync_timer.setInterval(75)
        self._toolbar_sync_timer.timeout.connect(self._flush_toolbar_format_sync)

        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setSingleShot(True)
        self._telemetry_timer.timeout.connect(self._flush_telemetry_update)
        self._pending_telemetry_editor: Optional[TechPadEditor] = None

        self.setWindowIcon(get_or_create_app_icon())

        self._setup_ui()
        self._setup_shortcuts()
        self._setup_tray_and_hotkey()
        self._restore_workspace()
        self._visual_effects_config: VisualEffectsConfig = (
            self.settings_service.get_visual_effects_config()
            if self.settings_service is not None
            else sanitize_visual_effects_config(self.session_service.get_settings())
        )
        self._autocomplete_config: AutocompleteConfig = (
            self.settings_service.get_autocomplete_config()
            if self.settings_service is not None
            else sanitize_autocomplete_config(self.session_service.get_settings())
        )
        self._editor_power_ops_config: EditorPowerOpsConfig = (
            self.settings_service.get_editor_power_ops_config()
            if self.settings_service is not None
            else sanitize_editor_power_ops_config(self.session_service.get_settings())
        )
        self._notepadpp_features_config: NotepadPPFeaturesConfig = (
            self.settings_service.get_notepadpp_features_config()
            if self.settings_service is not None
            else sanitize_notepadpp_features_config(self.session_service.get_settings())
        )
        self._spellcheck_config: SpellCheckConfig = (
            self.settings_service.get_spellcheck_config()
            if self.settings_service is not None
            else sanitize_spellcheck_config(self.session_service.get_settings())
        )
        self.apply_autocomplete_config(self._autocomplete_config)
        self.apply_editor_power_ops_config(self._editor_power_ops_config)
        self.apply_notepadpp_features_config(self._notepadpp_features_config)
        self.apply_spellcheck_config(self._spellcheck_config)
        self.apply_visual_effects(self._visual_effects_config)
        self._glass_context_menu_enabled = (
            self.settings_service.is_glass_context_menu_enabled()
            if self.settings_service is not None
            else True
        )
        self.apply_glass_context_menu_setting(self._glass_context_menu_enabled)
        if self.settings_service is not None:
            self.settings_service.add_listener(self._on_setting_changed)
        if getattr(self, "embedding_indexer", None) is not None:
            if not self.embedding_indexer.is_paused and self.embedding_indexer.pending_count() > 0:
                self.embedding_indexer.schedule_index()
        self._refresh_template_menus()

        # Install application-level event filters for global shortcuts and Aurora tooltips
        if app := QApplication.instance():
            app.installEventFilter(self)
            from src.ui.components.aurora_tooltip import install_aurora_tooltips
            install_aurora_tooltips(app)

    def eventFilter(self, watched, event) -> bool:
        """Application-level event filter intercepting tab shortcuts across all widgets.

        Ensures browser-style tab shortcuts (including Ctrl+Shift+PageUp/PageDown)
        work reliably regardless of which child widget has focus, and handles
        hardware keyboard modifiers (such as Qt.KeypadModifier on Windows).
        """
        if event.type() in (QEvent.MouseMove, QEvent.HoverMove, QEvent.MouseButtonPress):
            if self._handle_frameless_resize_event(watched, event):
                return True

        if event.type() == QEvent.KeyPress:
            if QApplication.activeModalWidget() is not None:
                return super().eventFilter(watched, event)

            mods = event.modifiers()
            has_ctrl = bool(mods & Qt.ControlModifier)
            has_shift = bool(mods & Qt.ShiftModifier)
            has_alt = bool(mods & Qt.AltModifier)
            key = event.key()

            # F8 toggle window visibility (minimize if active, pop if minimized/inactive)
            if key == Qt.Key_F8 and not has_ctrl and not has_alt and not has_shift:
                self.toggle_window_visibility()
                return True

            # Let DetachedTicketWindow own its own window-scoped shortcuts
            if (
                isinstance(watched, QWidget)
                and self._detached_window is not None
                and watched.window() is self._detached_window
            ):
                return super().eventFilter(watched, event)

            # Alt+T remains global; it returns to Notes before entering HUD.
            if key == Qt.Key_T and has_alt and not has_ctrl and not has_shift:
                self.toggle_mini_hud_mode()
                return True

            shortcut_action = match_global_shortcut(
                key,
                has_ctrl=has_ctrl,
                has_shift=has_shift,
                has_alt=has_alt,
            )
            if shortcut_action == "translate_selection":
                self._on_translate_selection(False)
                return True
            if shortcut_action == "open_similar_tickets":
                self._open_similar_tickets()
                return True
            if shortcut_action == "suggest_m365_diagnostics":
                self._open_m365_suggester()
                return True
            if shortcut_action == "suggest_next_steps":
                self._on_suggest_next_steps(False)
                return True
            if shortcut_action == "open_pii_scrubber":
                self._on_pii_scrubber_requested(False)
                return True
            if shortcut_action == "insert_default_table":
                self._on_insert_table(3, 3, True)
                return True
            if shortcut_action == "toggle_split_diff":
                self.toggle_split_diff()
                return True

            if self.is_m365_workspace:
                return super().eventFilter(watched, event)

            if key == Qt.Key_F5 and not has_ctrl and not has_alt and not has_shift:
                if hasattr(self, "toolbar"):
                    self.toolbar._insert_timestamp()
                return True

            if key == Qt.Key_Z and has_alt and has_shift and not has_ctrl:
                self.switch_compact_split_pane()
                return True

            if key == Qt.Key_Z and has_alt and not has_ctrl and not has_shift:
                self._toggle_split_view()
                return True

            if has_ctrl and not has_alt:
                print_action = match_global_shortcut(
                    key,
                    has_ctrl=has_ctrl,
                    has_shift=has_shift,
                    has_alt=has_alt,
                )
                if print_action == "print_split":
                    self._on_print_split_view()
                    return True
                if print_action == "print_active":
                    self._on_print_active_ticket()
                    return True
                if print_action == "detach_active_ticket":
                    self.detach_active_ticket()
                    return True
                # 1. Tab Reordering (Slide Left / Right): Ctrl + Shift + PageDown / PageUp
                if has_shift:
                    if key == Qt.Key_PageDown:
                        self._move_active_tab_relative(+1)
                        return True
                    elif key == Qt.Key_PageUp:
                        self._move_active_tab_relative(-1)
                        return True
                    elif key in (Qt.Key_Backtab, Qt.Key_Tab):
                        self._switch_tab_relative(-1)
                        return True
                    elif key == Qt.Key_T:
                        self._restore_last_closed_tab()
                        return True

                # 2. Tab Navigation & Management: Ctrl + PageDown / PageUp / Tab / W / T / 1..9
                else:
                    if key == Qt.Key_PageDown:
                        self._switch_tab_relative(+1)
                        return True
                    elif key == Qt.Key_PageUp:
                        self._switch_tab_relative(-1)
                        return True
                    elif key == Qt.Key_Tab:
                        self._switch_tab_relative(+1)
                        return True
                    elif key in (Qt.Key_W, Qt.Key_F4):
                        self._close_current_tab()
                        return True
                    elif key == Qt.Key_T:
                        self.create_new_tab()
                        return True
                    elif Qt.Key_1 <= key <= Qt.Key_8:
                        self._select_tab_index(key - Qt.Key_1)
                        return True
                    elif key == Qt.Key_9:
                        self._select_tab_index(self.tab_widget.count() - 1)
                        return True

        return super().eventFilter(watched, event)

    def _hit_test_resize_edges(self, local_pos: QPoint) -> Qt.Edges:
        """Returns window resize edges hit by *local_pos*, or empty flags if interior/maximized."""
        return self._frameless_resize_filter.hit_test_edges(local_pos)

    @staticmethod
    def _cursor_for_resize_edges(edges: Qt.Edges) -> Optional[Qt.CursorShape]:
        """Maps a combination of window edges to the appropriate resize cursor shape."""
        return FramelessResizeFilter.cursor_for_edges(edges)

    def _handle_frameless_resize_event(self, watched: object, event: QEvent) -> bool:
        """Updates resize cursors on border hover and starts native system resize on press."""
        return self._frameless_resize_filter.handle_event(watched, event)

    def _setup_ui(self) -> None:
        # Custom Neon Aurora Glass Title Bar (replaces native OS title bar & QMenuBar)
        self.title_bar = CustomTitleBar(
            self,
            title=f"📝 {APP_NAME}",
            target_window=self,
            show_opacity_controls=True,
        )
        self.setMenuWidget(self.title_bar)
        # Central Horizontal Splitter with Primary & Secondary Tab Panes
        self.workspace_splitter = QSplitter(Qt.Horizontal, self)
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.splitterMoved.connect(lambda pos, idx: self._save_session_state())

        # Secondary Tab Widget (Left Pane — Split View Sidebar)
        self.secondary_tab_widget = TechPadTabWidget(self)
        self.secondary_tab_widget.set_neon_scrollbars_enabled(True)
        self.secondary_tab_widget.tabBar().tabBarClicked.connect(
            lambda idx: self._on_tab_header_clicked(self.secondary_tab_widget, idx)
        )
        self.secondary_tab_widget.new_tab_requested.connect(self._create_new_secondary_tab)
        self.secondary_tab_widget.tab_edit_requested.connect(self._on_secondary_tab_double_clicked)
        self.secondary_tab_widget.tab_context_menu_requested.connect(self._on_secondary_tab_context_menu)
        self.secondary_tab_widget.tab_close_prompted.connect(self._on_secondary_tab_close_requested)
        self.secondary_tab_widget.tab_reordered.connect(self._on_tabs_reordered)
        self.secondary_tab_widget.currentChanged.connect(self._on_secondary_tab_changed)
        self.secondary_tab_widget.tab_cross_drop_requested.connect(
            lambda idx, gpos: self._handle_tab_cross_drop(self.secondary_tab_widget, idx, gpos)
        )
        self.secondary_tab_widget.tab_cross_drag_moved.connect(
            lambda idx, gpos: self._handle_tab_cross_drag_move(self.secondary_tab_widget, idx, gpos)
        )
        self.secondary_tab_widget.hide()
        self.workspace_splitter.addWidget(self.secondary_tab_widget)

        # Primary Tab Widget (Right Pane — Main Window)
        self.tab_widget = TechPadTabWidget(self)
        self.tab_widget.tabBar().tabBarClicked.connect(
            lambda idx: self._on_tab_header_clicked(self.tab_widget, idx)
        )
        self.tab_widget.new_tab_requested.connect(self.create_new_tab)
        self.tab_widget.tab_edit_requested.connect(self._on_tab_double_clicked)
        self.tab_widget.tab_context_menu_requested.connect(self._on_tab_context_menu)
        self.tab_widget.tab_close_prompted.connect(self._on_tab_close_requested)
        self.tab_widget.tab_reordered.connect(self._on_tabs_reordered)
        self.tab_widget.currentChanged.connect(self._on_current_tab_changed)
        self.tab_widget.tab_cross_drop_requested.connect(
            lambda idx, gpos: self._handle_tab_cross_drop(self.tab_widget, idx, gpos)
        )
        self.tab_widget.tab_cross_drag_moved.connect(
            lambda idx, gpos: self._handle_tab_cross_drag_move(self.tab_widget, idx, gpos)
        )
        self.workspace_splitter.addWidget(self.tab_widget)
        self._split_transition = PanelWidthTransition(self.secondary_tab_widget, default_width=300)
        self.workspace_stack = QStackedWidget(self)
        self.workspace_stack.addWidget(self.workspace_splitter)
        db_manager = getattr(getattr(self.scratchpad_service, "repo", None), "db", None)
        if db_manager is not None:
            company_repo = M365CompanyRepository(db_manager)
            self.m365_company_directory = PersistentCompanyDirectory(company_repo, fallback_to_synthetic=True)
            self.company_service = CompanyService(company_repo, m365_directory=self.m365_company_directory)
            self.company_service.add_listener(self._on_companies_changed)
            if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
                self.tts_coordinator.set_services(company_service=self.company_service)
            skill_repo = M365SkillRepository(db_manager)
            custom_script_repo = M365CustomScriptRepository(db_manager)
            custom_scripts_root = db_manager.db_path.resolve().parent / "custom_m365_scripts"
            self.m365_skill_service = M365SkillService(skill_repo)
            self.m365_custom_script_service = M365CustomScriptService(
                custom_script_repo,
                custom_scripts_root=custom_scripts_root,
            )
        else:
            self.m365_company_directory = None
            self.company_service = None
            self.m365_skill_service = None
            self.m365_custom_script_service = None
        self.m365_diagnosis_service = M365DiagnosisService()
        self.m365_workspace = M365LauncherWidget(
            self.workspace_stack,
            company_directory=self.m365_company_directory,
            company_service=self.company_service,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            execution_coordinator=self.m365_execution_coordinator,
            execution_owner=OWNER_MAIN,
            ollama_client_factory=self._build_ollama_client,
            diagnosis_service=self.m365_diagnosis_service,
            skill_service=self.m365_skill_service,
            custom_script_service=self.m365_custom_script_service,
        )
        self.workspace_stack.addWidget(self.m365_workspace)
        self.setMinimumSize(660, 400)
        self.workspace_stack.setCurrentWidget(self.workspace_splitter)
        self._update_module_status_bar_buttons(is_m365=False)
        self.m365_workspace.back_requested.connect(self.switch_workspace)
        self.m365_workspace.note_modified.connect(self._on_editor_modified)
        self.m365_workspace.save_requested.connect(self._execute_save)
        self.m365_workspace.send_default_email_requested.connect(self._on_send_active_ticket_to_default_email)
        self.m365_workspace.edit_template_requested.connect(self._on_edit_template)
        self.m365_workspace.link_company_to_active_ticket_requested.connect(
            self._on_m365_link_company_to_active_ticket
        )
        self.m365_workspace.open_company_directory_requested.connect(
            self._open_company_directory_for_company
        )

        # Wrap existing workspace_stack + full-page HistorySearchPage + CompanyDirectoryPage inside main_stack
        self.main_stack = QStackedWidget(self)
        self.main_stack.addWidget(self.workspace_stack)
        self.history_search_page = HistorySearchPage(
            get_conn=self._get_history_db_conn,
            parent=self,
            guideit_bridge_service=self.guideit_bridge_service,
        )
        self.main_stack.addWidget(self.history_search_page)
        self.company_directory_page = CompanyDirectoryPage(
            company_service=self.company_service,
            scratchpad_service=self.scratchpad_service,
            parent=self,
        )
        self.main_stack.addWidget(self.company_directory_page)
        self.main_stack.setCurrentWidget(self.workspace_stack)
        self.active_workspace_widget = self.workspace_stack
        self.history_search_page.back_requested.connect(self.close_history_search_page)
        self.history_search_page.restore_requested.connect(self.restore_ticket_from_history)
        self.history_search_page.clone_requested.connect(self.clone_ticket_from_history)
        self.history_search_page.note_modified.connect(self._on_editor_modified)
        self.history_search_page.save_requested.connect(self._execute_save)
        self.history_search_page.send_default_email_requested.connect(self._on_send_active_ticket_to_default_email)
        self.history_search_page.edit_template_requested.connect(self._on_edit_template)
        self.company_directory_page.back_requested.connect(self.close_company_directory_page)
        self.company_directory_page.assign_active_ticket_requested.connect(self._assign_company_to_active_ticket)
        self.company_directory_page.open_m365_company_requested.connect(self._open_m365_for_company)
        self.company_directory_page.focus_active_ticket_requested.connect(self._focus_ticket_from_company_directory)
        self.company_directory_page.restore_ticket_requested.connect(self._restore_ticket_from_company_directory)
        self.company_directory_page.split_restore_ticket_requested.connect(
            self._split_restore_ticket_from_company_directory
        )
        self.company_directory_page.note_modified.connect(self._on_editor_modified)
        self.company_directory_page.save_requested.connect(self._execute_save)
        self.company_directory_page.send_default_email_requested.connect(self._on_send_active_ticket_to_default_email)
        self.company_directory_page.edit_template_requested.connect(self._on_edit_template)
        self.company_directory_page.send_contact_to_m365_requested.connect(self._send_contact_email_to_m365)

        central_shell = QWidget(self)
        central_layout = QVBoxLayout(central_shell)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.split_diff_bar = SplitDiffBar(central_shell)
        central_layout.addWidget(self.split_diff_bar)
        central_layout.addWidget(self.main_stack, 1)
        self.setCentralWidget(central_shell)
        self.split_diff_controller = SplitDiffController(
            self.split_diff_bar,
            self._get_split_diff_editors,
            on_status=lambda msg, ms=3000: self.status_bar.showMessage(msg, ms)
            if hasattr(self, "status_bar")
            else None,
            parent=self,
        )
        self.split_diff_controller.active_changed.connect(self._on_split_diff_active_changed)

        # Formatting & System Toolbars (Two-Row Header)
        self.toolbar = TechPadToolBar(self)
        self.toolbar.image_requested.connect(self._on_insert_image_file)
        self.toolbar.skeleton_selected.connect(self._on_skeleton_selected)
        self.toolbar.add_template_requested.connect(self._on_add_new_template)
        self.toolbar.edit_template_requested.connect(self._on_edit_template)
        self.toolbar.table_requested.connect(self._on_insert_table)
        self.toolbar.checklist_requested.connect(self._on_insert_checklist)
        self.toolbar.copy_formatted_requested.connect(self._on_copy_formatted_note)
        self.toolbar.export_note_requested.connect(self._on_export_note)
        self.toolbar.export_file_requested.connect(self._on_export_active_ticket_file)
        self.toolbar.export_two_panes_requested.connect(self._on_export_active_two_panes)
        self.toolbar.export_all_active_requested.connect(self._on_export_all_active_tickets)
        self.toolbar.export_all_zip_requested.connect(self._export_notes_to_zip)
        self.toolbar.export_active_html_requested.connect(self._on_export_active_html)
        self.toolbar.print_active_requested.connect(self._on_print_active_ticket)
        self.toolbar.export_split_html_requested.connect(self._on_export_split_view_html)
        self.toolbar.print_split_requested.connect(self._on_print_split_view)
        self.toolbar.set_split_export_actions_enabled(False)
        self.toolbar.copy_client_email_requested.connect(self._on_copy_client_email)
        self.toolbar.copy_psa_note_requested.connect(self._on_copy_psa_note)
        self.toolbar.send_default_email_requested.connect(self._on_send_active_ticket_to_default_email)
        self.toolbar.summary_dialog_requested.connect(self._open_summary_formatter_dialog)
        self.toolbar.split_view_requested.connect(self._toggle_split_view)
        self.toolbar.compare_split_requested.connect(self.toggle_split_diff)
        self.toolbar.mini_hud_requested.connect(self.toggle_mini_hud_mode)
        self.toolbar.bind_opacity_title_bar(self.title_bar)
        self.toolbar.opacity_changed.connect(self._on_opacity_changed)
        self.btn_compare_split = self.toolbar.btn_compare_split
        self.toolbar.history_requested.connect(self._on_toolbar_history_button_clicked)
        self.toolbar.settings_requested.connect(self._open_settings_dialog)
        self.toolbar.m365_requested.connect(self.switch_workspace)
        self.toolbar.command_palette_requested.connect(self._open_command_palette)
        self.toolbar.quick_tools_requested.connect(self._open_quick_tools)
        self.toolbar.translate_requested.connect(self._on_translate_selection)
        self.toolbar.ocr_requested.connect(self._on_screenshot_ocr_requested)
        self.toolbar.kaomoji_requested.connect(self._on_insert_kaomoji)
        self.toolbar.next_steps_requested.connect(self._on_suggest_next_steps)
        self.toolbar.pii_scrubber_requested.connect(self._on_pii_scrubber_requested)
        self.toolbar.guideit_requested.connect(lambda: self._open_in_guideit())
        self.toolbar.stopwatch.time_updated.connect(self._on_stopwatch_time_updated)
        # StatusBar wiring is below; connect status messages from HistorySearchPage once status_bar exists

        # Row 1: Formatting Actions
        self.addToolBar(Qt.TopToolBarArea, self.toolbar)
        # Line break between toolbar rows
        self.addToolBarBreak(Qt.TopToolBarArea)
        # Row 2: Ticket Workflow, Stopwatch, Opacity & Preferences
        self.addToolBar(Qt.TopToolBarArea, self.toolbar.secondary_toolbar)
        # Prevent Qt's dock/toolbar context menu from toggling toolbars off
        self.setContextMenuPolicy(Qt.NoContextMenu)
        for tb in (self.toolbar, self.toolbar.secondary_toolbar):
            toggle_act = tb.toggleViewAction()
            toggle_act.setVisible(False)
            toggle_act.setEnabled(False)

        # History / Archive Side Drawer (kept intact for top toolbar 🕰️ button & Alt+H)
        self.history_drawer = HistoryDrawer(self.scratchpad_service, self)
        self.right_history_pane = self.history_drawer
        self.history_drawer.restore_requested.connect(self._on_restore_ticket)
        self.history_drawer.split_restore_requested.connect(self._on_history_split_restore)
        self.history_drawer.delete_requested.connect(self._on_delete_ticket)
        self.history_drawer.similar_mode_activated.connect(
            lambda: self._schedule_similar_tickets_refresh(force=True)
        )
        self.history_drawer.similar_refresh_requested.connect(
            lambda: self._schedule_similar_tickets_refresh(force=True)
        )
        self.history_drawer.recap_requested.connect(self._on_similar_recap_requested)
        self.addDockWidget(Qt.RightDockWidgetArea, self.history_drawer)
        self.resizeDocks([self.history_drawer], [380], Qt.Horizontal)
        self._history_transition = PanelWidthTransition(self.history_drawer, default_width=380)
        # Status Bar
        self.status_bar = QStatusBar(self)
        self.setStatusBar(self.status_bar)
        self.toolbar.stopwatch.status_message_requested.connect(self.status_bar.showMessage)
        self.m365_workspace.status_message_requested.connect(self.status_bar.showMessage)
        self.history_search_page.status_message_requested.connect(self.status_bar.showMessage)
        self.company_directory_page.status_message_requested.connect(self.status_bar.showMessage)

        # 1. Toggle Always-on-Top Mini-HUD button in status bar (down-left corner for 1-click restore in HUD mode)
        self.btn_status_hud = QPushButton("📌")
        self.btn_status_hud.setObjectName("btnSecondary")
        self.btn_status_hud.setFlat(True)
        self.btn_status_hud.setStyleSheet("padding: 2px 6px;")
        self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
        self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
        self.btn_status_hud.clicked.connect(self.toggle_mini_hud_mode)
        self.status_bar.addWidget(self.btn_status_hud)

        # 2. M365 Launcher button in status bar (2nd place from left, between HUD and Split)
        self.btn_m365 = QPushButton("🪟")
        self.btn_m365.setObjectName("btnSecondary")
        self.btn_m365.setFlat(True)
        self.btn_m365.setStyleSheet("padding: 2px 6px;")
        self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
        self.btn_m365.setAccessibleName("M365 Launcher")
        self.btn_m365.setFocusPolicy(Qt.StrongFocus)
        self.btn_m365.clicked.connect(self.switch_workspace)
        self.status_bar.addWidget(self.btn_m365)
        self.toolbar.btn_m365 = self.btn_m365

        # 3. Toggle split view button in status bar (on the right side of M365 Launcher button, left side of bottom bar)
        self.btn_toggle_split = QPushButton("◫")
        self.btn_toggle_split.setObjectName("btnSecondary")
        self.btn_toggle_split.setFlat(True)
        self.btn_toggle_split.setStyleSheet("padding: 2px 6px;")
        self.btn_toggle_split.setAccessibleName("Toggle Split View")
        self.btn_toggle_split.setToolTip("Toggle Split View (Alt+Z)")
        self.btn_toggle_split.clicked.connect(self._toggle_split_view)
        self.status_bar.addWidget(self.btn_toggle_split)

        self.btn_switch_split_pane = QPushButton("⇋ Switch Pane (Alt+Shift+Z)")
        self.btn_switch_split_pane.setObjectName("btnSecondary")
        self.btn_switch_split_pane.setFlat(True)
        self.btn_switch_split_pane.setToolTip("Switch between primary and secondary split panes in compact mode (Alt+Shift+Z)")
        self.btn_switch_split_pane.clicked.connect(self.switch_compact_split_pane)
        self.btn_switch_split_pane.setVisible(False)
        self.status_bar.addWidget(self.btn_switch_split_pane)

        # 3b. Active Ticket sidebar toggle replacing Split when viewing the History module
        self.btn_history_active_ticket = QPushButton("Active Ticket")
        self.btn_history_active_ticket.setObjectName("btnSecondary")
        self.btn_history_active_ticket.setFlat(True)
        self.btn_history_active_ticket.setCheckable(True)
        self.btn_history_active_ticket.setChecked(self.history_search_page.ticket_panel_toggle.isChecked())
        self.btn_history_active_ticket.setToolTip("Show or hide the Active Ticket right pane")
        self.btn_history_active_ticket.setAccessibleName("Toggle active ticket panel in History")
        self.btn_history_active_ticket.setFocusPolicy(Qt.StrongFocus)
        self.btn_history_active_ticket.clicked.connect(self._toggle_history_active_ticket)
        self.btn_history_active_ticket.setVisible(False)
        self.status_bar.addWidget(self.btn_history_active_ticket)
        self.history_search_page.ticket_panel_toggle.toggled.connect(self.btn_history_active_ticket.setChecked)
        self.history_search_page.ticket_panel_toggle.toggled.connect(self._on_history_ticket_panel_toggled)
        self.history_search_page.btn_active_ticket = self.btn_history_active_ticket
        self.company_directory_page.ticket_panel_toggle.toggled.connect(self._on_company_ticket_panel_toggled)

        # 4. Full-page History Search button in status bar (rewired; top 🕰️ button keeps toggling drawer)
        self.btn_toggle_drawer = QPushButton("🕰️")
        self.bottom_history_btn = self.btn_toggle_drawer
        self.btn_toggle_drawer.setObjectName("btnSecondary")
        self.btn_toggle_drawer.setFlat(True)
        self.btn_toggle_drawer.setStyleSheet("padding: 2px 6px;")
        self.btn_toggle_drawer.setCheckable(True)
        self.btn_toggle_drawer.setAccessibleName("History Search")
        self.btn_toggle_drawer.setToolTip("History Search (Ctrl+Shift+F)")
        self.btn_toggle_drawer.clicked.connect(self.toggle_history_search_page)
        self.status_bar.addWidget(self.btn_toggle_drawer)

        # 4a. Company Directory button in status bar (immediately right of 🕰️)
        self.btn_companies = QPushButton("🏢")
        self.btn_companies.setObjectName("btnSecondary")
        self.btn_companies.setFlat(True)
        self.btn_companies.setStyleSheet("padding: 2px 6px;")
        self.btn_companies.setCheckable(True)
        self.btn_companies.setAccessibleName("Company Directory")
        self.btn_companies.setToolTip("Company Directory")
        self.btn_companies.clicked.connect(self.toggle_company_directory_page)
        self.status_bar.addWidget(self.btn_companies)

        # 4b. Compact Detach Active Ticket to Separate Window button (↗ / Ctrl+Shift+N)
        self.btn_detach_ticket = QPushButton("↗")
        self.btn_detach_ticket.setObjectName("btnSecondary")
        self.btn_detach_ticket.setFlat(True)
        self.btn_detach_ticket.setStyleSheet("padding: 2px 6px;")
        self.btn_detach_ticket.setToolTip("Detach Active Ticket to Separate Window (Ctrl+Shift+N — Desktop 2 Ready)")
        self.btn_detach_ticket.setAccessibleName("Detach active ticket to separate window")
        self.btn_detach_ticket.clicked.connect(lambda: self.detach_active_ticket())
        self.status_bar.addWidget(self.btn_detach_ticket)

        # 5. M365 Launcher module sidebar button: 👉 Active Ticket toggle (replacing Split & History in M365 mode)
        self.btn_m365_active_ticket = build_active_ticket_toggle_button(
            self.status_bar,
            accessible_name="Toggle active ticket panel",
            tooltip="Show or hide the active ticket sidebar",
            checked=self.m365_workspace.ticket_panel_toggle.isChecked(),
        )
        self.btn_m365_active_ticket.clicked.connect(self._toggle_m365_active_ticket)

        # Bidirectional synchronization with M365LauncherWidget Active Ticket toggle
        self.m365_workspace.ticket_panel_toggle.toggled.connect(self.btn_m365_active_ticket.setChecked)
        self.m365_workspace.btn_active_ticket = self.btn_m365_active_ticket

        # 5b. Company Directory sidebar button: 👉 Active Ticket toggle
        self.btn_company_active_ticket = build_active_ticket_toggle_button(
            self.status_bar,
            accessible_name="Toggle active ticket panel in Company Directory",
            tooltip="Show or hide the active ticket sidebar",
            checked=self.company_directory_page.ticket_panel_toggle.isChecked(),
        )
        self.btn_company_active_ticket.clicked.connect(self._toggle_company_active_ticket)
        self.company_directory_page.ticket_panel_toggle.toggled.connect(
            self.btn_company_active_ticket.setChecked
        )
        self.company_directory_page.btn_active_ticket = self.btn_company_active_ticket

        # Ensure HUD, M365 Launcher / T-Notes, and module-specific buttons remain visible on the left even during status messages
        self.status_bar.messageChanged.connect(self._keep_status_buttons_visible)

        # 6. Save status indicator, glowing telemetry pill, and active ticket details
        (
            self.lbl_save_status,
            self.lbl_telemetry,
            self.btn_related_history,
            self.lbl_active_info,
        ) = build_status_bar_pills(self.status_bar)
        self.lbl_vip_badge = build_vip_badge_pill(self.status_bar)
        self.btn_related_history.clicked.connect(self._on_related_history_pill_clicked)
        self._related_history_state: tuple[str, str, int] = ("", "", 0)

        # 6b. Neon Aurora gradient shimmer accent strips (layout-non-intrusive overlays)
        self._toolbar_aurora_bar = AuroraAccentBar(height=2).attach_to(
            self.toolbar.secondary_toolbar, edge="bottom"
        )
        self._statusbar_aurora_bar = AuroraAccentBar(height=2).attach_to(
            self.status_bar, edge="top"
        )

        # 7. Colorful hover / click glow animations on T-Notes and M365 Launcher buttons & inputs
        glow_roots = [
            self.toolbar,
            self.toolbar.secondary_toolbar,
            self.status_bar,
            self.history_drawer,
            self.tab_widget,
            self.secondary_tab_widget,
            self.m365_workspace,
            self.history_search_page,
            self.company_directory_page,
        ]
        apply_glow_to_buttons(glow_roots)
        apply_glow_to_inputs([self.history_drawer, self.m365_workspace, self.history_search_page, self.company_directory_page])

        # 8. Dynamic app gradient backdrop & interactive mouse-hover glass overlay
        self.glass_backdrop = install_glass_backdrop(self)

    def _toggle_m365_active_ticket(self) -> None:
        """Toggles the M365 active ticket sidebar."""
        if hasattr(self, "m365_workspace") and hasattr(self.m365_workspace, "ticket_panel_toggle"):
            self.m365_workspace.ticket_panel_toggle.setChecked(self.btn_m365_active_ticket.isChecked())

    def _on_toolbar_history_button_clicked(self) -> None:
        """Top-bar button: toggles 🗒️ Active Ticket pane on History/Company pages, else 🕰️ History drawer."""
        if self.is_history_search_page:
            self.history_search_page.ticket_panel_toggle.setChecked(self.toolbar.btn_history.isChecked())
        elif self.is_company_directory_page:
            self.company_directory_page.ticket_panel_toggle.setChecked(self.toolbar.btn_history.isChecked())
        else:
            self._toggle_history_drawer()

    def _on_history_ticket_panel_toggled(self, checked: bool) -> None:
        if self.is_history_search_page:
            self.toolbar.set_active_ticket_pane_checked(checked)

    def _on_company_ticket_panel_toggled(self, checked: bool) -> None:
        if self.is_company_directory_page:
            self.toolbar.set_active_ticket_pane_checked(checked)

    def _toggle_history_active_ticket(self) -> None:
        """Toggles the Active Ticket right pane inside the History Search workspace."""
        if hasattr(self, "history_search_page") and hasattr(self.history_search_page, "ticket_panel_toggle"):
            self.history_search_page.ticket_panel_toggle.setChecked(self.btn_history_active_ticket.isChecked())

    def _toggle_company_active_ticket(self) -> None:
        """Toggles the Active Ticket right sidebar inside the Company Directory workspace."""
        if hasattr(self, "company_directory_page") and hasattr(self.company_directory_page, "ticket_panel_toggle"):
            self.company_directory_page.ticket_panel_toggle.setChecked(self.btn_company_active_ticket.isChecked())

    def _update_module_status_bar_buttons(self, is_m365: Optional[bool] = None) -> None:
        """Updates visibility of module-specific buttons on the bottom status bar."""
        if is_m365 is None:
            is_m365 = self.is_m365_workspace
        if is_m365:
            if hasattr(self, "btn_toggle_split"):
                self.btn_toggle_split.setVisible(False)
            if hasattr(self, "toolbar"):
                self.toolbar.set_compare_split_visible(False)
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(False)
            if hasattr(self, "btn_history_active_ticket"):
                self.btn_history_active_ticket.setVisible(False)
            if hasattr(self, "btn_toggle_drawer"):
                self.btn_toggle_drawer.setText("🕰️")
                self.btn_toggle_drawer.setToolTip("History Search (Ctrl+Shift+F)")
                self.btn_toggle_drawer.setAccessibleName("History Search")
                self.btn_toggle_drawer.setChecked(False)
                self.btn_toggle_drawer.setEnabled(True)
                self.btn_toggle_drawer.setVisible(True)
            if hasattr(self, "btn_companies"):
                self.btn_companies.setChecked(False)
                self.btn_companies.setVisible(True)
            if hasattr(self, "btn_detach_ticket"):
                self.btn_detach_ticket.setEnabled(True)
                self.btn_detach_ticket.setVisible(True)
            if hasattr(self, "btn_m365_active_ticket"):
                self.btn_m365_active_ticket.setVisible(True)
            if hasattr(self, "btn_company_active_ticket"):
                self.btn_company_active_ticket.setVisible(False)
            if hasattr(self, "btn_related_history"):
                self.btn_related_history.setVisible(False)
        elif self.is_history_search_page:
            if hasattr(self, "btn_toggle_split"):
                self.btn_toggle_split.setVisible(False)
            if hasattr(self, "toolbar"):
                self.toolbar.set_compare_split_visible(False)
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(False)
            if hasattr(self, "btn_history_active_ticket"):
                self.btn_history_active_ticket.setVisible(True)
            if hasattr(self, "btn_toggle_drawer"):
                self.btn_toggle_drawer.setText("📝")
                self.btn_toggle_drawer.setToolTip("Return to T-Notes workspace (Ctrl+Shift+F)")
                self.btn_toggle_drawer.setAccessibleName("T-Notes")
                self.btn_toggle_drawer.setVisible(True)
            if hasattr(self, "btn_companies"):
                self.btn_companies.setVisible(True)
                self.btn_companies.setChecked(False)
            if hasattr(self, "btn_detach_ticket"):
                self.btn_detach_ticket.setVisible(False)
            if hasattr(self, "btn_m365_active_ticket"):
                self.btn_m365_active_ticket.setVisible(False)
            if hasattr(self, "btn_company_active_ticket"):
                self.btn_company_active_ticket.setVisible(False)
            if hasattr(self, "btn_related_history"):
                self.btn_related_history.setVisible(False)
        elif self.is_company_directory_page:
            if hasattr(self, "btn_toggle_split"):
                self.btn_toggle_split.setVisible(False)
            if hasattr(self, "toolbar"):
                self.toolbar.set_compare_split_visible(False)
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(False)
            if hasattr(self, "btn_history_active_ticket"):
                self.btn_history_active_ticket.setVisible(False)
            if hasattr(self, "btn_toggle_drawer"):
                self.btn_toggle_drawer.setText("🕰️")
                self.btn_toggle_drawer.setToolTip("History Search (Ctrl+Shift+F)")
                self.btn_toggle_drawer.setAccessibleName("History Search")
                self.btn_toggle_drawer.setVisible(True)
                self.btn_toggle_drawer.setChecked(False)
            if hasattr(self, "btn_companies"):
                self.btn_companies.setVisible(True)
                self.btn_companies.setChecked(True)
            if hasattr(self, "btn_detach_ticket"):
                self.btn_detach_ticket.setVisible(False)
            if hasattr(self, "btn_m365_active_ticket"):
                self.btn_m365_active_ticket.setVisible(False)
            if hasattr(self, "btn_company_active_ticket"):
                self.btn_company_active_ticket.setVisible(True)
            if hasattr(self, "btn_related_history"):
                self.btn_related_history.setVisible(False)
        else:
            if hasattr(self, "btn_toggle_split"):
                self.btn_toggle_split.setVisible(True)
            if hasattr(self, "toolbar"):
                npp_cfg = getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
                self.toolbar.set_compare_split_visible(bool(npp_cfg.split_diff_enabled))
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(getattr(self, "_split_auto_single_pane", False))
            if hasattr(self, "btn_history_active_ticket"):
                self.btn_history_active_ticket.setVisible(False)
            if hasattr(self, "btn_toggle_drawer"):
                self.btn_toggle_drawer.setText("🕰️")
                self.btn_toggle_drawer.setToolTip("History Search (Ctrl+Shift+F)")
                self.btn_toggle_drawer.setAccessibleName("History Search")
                self.btn_toggle_drawer.setVisible(True)
            if hasattr(self, "btn_companies"):
                self.btn_companies.setVisible(True)
                self.btn_companies.setChecked(False)
            if hasattr(self, "btn_detach_ticket"):
                self.btn_detach_ticket.setVisible(True)
            if hasattr(self, "btn_m365_active_ticket"):
                self.btn_m365_active_ticket.setVisible(False)
            if hasattr(self, "btn_company_active_ticket"):
                self.btn_company_active_ticket.setVisible(False)
            if hasattr(self, "btn_related_history"):
                self.btn_related_history.setVisible(getattr(self, "_related_history_state", ("", "", 0))[2] > 0)

    def _keep_status_buttons_visible(self, _msg: str = "") -> None:
        """Keeps HUD, M365 Launcher / T-Notes, and module-specific buttons visible on the left even during temporary status messages."""
        if hasattr(self, "btn_status_hud"):
            self.btn_status_hud.setVisible(True)
        if hasattr(self, "btn_m365"):
            self.btn_m365.setVisible(True)
        self._update_module_status_bar_buttons()

    def _setup_shortcuts(self) -> None:
        """Configures application-wide shortcuts for saving, drawer toggle, and settings.

        Note: Browser-style tab shortcuts (Ctrl+T, Ctrl+W, Ctrl+PgUp/PgDown,
        Ctrl+Shift+PgUp/PgDown, Ctrl+1..9) are intercepted centrally in eventFilter()
        to guarantee reliable dispatch across all focused child widgets and
        hardware modifier states.
        """
        self._notes_shortcuts = [
            QShortcut(QKeySequence("Ctrl+S"), self, self.flush_all_saves, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Ctrl+F"), self, self._on_find_requested, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Ctrl+H"), self, self._on_replace_requested, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Alt+H"), self, self._toggle_history_drawer, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Ctrl+,"), self, self._open_settings_dialog, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Alt+Z"), self, self._toggle_split_view, context=Qt.ApplicationShortcut),
            QShortcut(QKeySequence("Alt+Shift+Z"), self, self.switch_compact_split_pane, context=Qt.ApplicationShortcut),
        ]
        QShortcut(QKeySequence("Alt+T"), self, self.toggle_mini_hud_mode, context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence("F8"), self, self.toggle_window_visibility, context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence("Ctrl+K"), self, self._open_command_palette, context=Qt.ApplicationShortcut)
        QShortcut(QKeySequence("Ctrl+Alt+Q"), self, self._open_quick_tools, context=Qt.WindowShortcut)
        self.translate_shortcut = QShortcut(
            QKeySequence("Ctrl+Alt+T"), self, lambda: self._on_translate_selection(False), context=Qt.ApplicationShortcut
        )
        self.history_search_shortcut = QShortcut(
            QKeySequence("Ctrl+Shift+F"), self, self.open_history_search_page, context=Qt.ApplicationShortcut
        )
        # One Qt shortcut owns Alt+F8; WindowShortcut avoids ambiguous collisions with DetachedTicketWindow.
        self.workspace_shortcut = QShortcut(
            QKeySequence("Alt+F8"), self, self.switch_workspace
        )
        self.workspace_shortcut.setContext(Qt.WindowShortcut)
        self.workspace_shortcut.setAutoRepeat(False)

    @property
    def is_m365_workspace(self) -> bool:
        return self.workspace_stack.currentWidget() is self.m365_workspace

    @property
    def history_auto_collapsed(self) -> bool:
        """Returns True if the History drawer was automatically collapsed by responsive layout."""
        return getattr(self, "_history_auto_collapsed", False)

    @history_auto_collapsed.setter
    def history_auto_collapsed(self, val: bool) -> None:
        self._history_auto_collapsed = bool(val)

    @property
    def split_auto_single_pane(self) -> bool:
        """Returns True if Split View is temporarily displaying a single pane due to narrow width."""
        return getattr(self, "_split_auto_single_pane", False)

    @property
    def is_split_view_active(self) -> bool:
        """Returns True if Split View is currently active and open."""
        return getattr(self, "_user_split_view_active", False) and (
            not self.secondary_tab_widget.isHidden()
            or getattr(self, "_split_auto_single_pane", False)
            or (getattr(self, "is_mini_hud", False) and getattr(self, "_saved_split_active", False))
            or (getattr(self, "is_m365_workspace", False) and getattr(self, "_notes_split_active", False))
        )

    def switch_workspace(self) -> bool:
        """Shared button/Alt+F8 route; refuse modal, shutdown or reentrant input."""
        if (
            QApplication.activeModalWidget() is not None
            or self._force_quit
            or self._workspace_switching
            or not self.isVisible()
            or self.isMinimized()
        ):
            return False
        self._workspace_switching = True
        try:
            if self.is_m365_workspace:
                self.show_notes_workspace()
                return True
            return self.show_m365_workspace()
        finally:
            self._workspace_switching = False

    def _activate_and_focus(self, target_widget: Optional[QWidget] = None) -> None:
        """Activate the window and direct keyboard focus to the target widget."""
        if not self.isVisible() or self.isMinimized():
            return
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
            except Exception:
                pass
        if target_widget is not None:
            target_widget.setFocus()

    def show_m365_workspace(self) -> bool:
        """Flush notes, then select the existing M365 page without rebuilding notes."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_history_search_page:
            self.close_history_search_page()
        if self.is_company_directory_page:
            self.close_company_directory_page()
        if self.is_m365_workspace:
            return True
        pending = {sid for sid, timer in self._debounce_timers.items() if timer.is_active()}
        pending.update(self._dirty_scratchpad_ids)
        try:
            # Call the existing saver directly: exceptions raised inside a Qt
            # signal callback do not propagate through DebounceTimer.flush().
            for sid in sorted(pending):
                if timer := self._debounce_timers.get(sid):
                    timer.cancel()
                self._execute_save(sid)
        except Exception:
            # Dirty IDs survive failed autosaves and stopped timers, allowing
            # an explicit navigation retry without treating an idle timer as saved.
            self.status_bar.showMessage("Notes could not be saved. Stay in T-Notes and retry.", 6000)
            return False
        editor = self._get_underlying_tab_editor()
        self.ensure_editor_loaded(editor)
        self._workspace_restore_ticket = editor.scratchpad_id if editor else None
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if editor else None
        self.m365_workspace.set_active_ticket(
            editor=editor,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        self._notes_split_active = getattr(self, "_saved_split_active", False) if self.is_mini_hud else self.is_split_view_active
        self._notes_visibility[self.history_drawer] = not self.history_drawer.isHidden()
        self.toolbar.hide()
        self.toolbar.secondary_toolbar.hide()
        self.history_drawer.hide()
        self._notes_visibility[self.secondary_tab_widget] = (
            getattr(self, "_saved_split_visible", False) if self.is_mini_hud else (self._user_split_view_active and not self.secondary_tab_widget.isHidden())
        )
        if not self.history_auto_collapsed:
            self._user_history_drawer_open = self._notes_visibility[self.history_drawer]
        actions = set(self.toolbar.findChildren(QAction) + self.toolbar.secondary_toolbar.findChildren(QAction))
        for control in (*actions, *self._notes_shortcuts, self.btn_toggle_split):
            self._notes_enabled[control] = control.isEnabled()
            control.setEnabled(False)

        # Transform M365 Launcher button into T-Notes button on bottom bar
        self.btn_m365.setText("📝")
        self.btn_m365.setToolTip("Return to T-Notes (Alt+F8)")
        self.btn_m365.setAccessibleName("T-Notes")
        self.btn_m365.setEnabled(True)
        self.btn_m365.setVisible(True)
        self._update_module_status_bar_buttons()

        if self.is_mini_hud:
            if hasattr(self, "tab_widget"):
                self.tab_widget.set_hud_nav_arrows_visible(False)
            self.setWindowTitle(f"📌 [HUD] {APP_NAME} — M365 Launcher")
            if hasattr(self, "btn_status_hud"):
                self.btn_status_hud.setText("📌")
                self.btn_status_hud.setToolTip("Exit Always-on-Top Mini-HUD (Alt+T)")
                self.btn_status_hud.setAccessibleName("Exit Mini-HUD")
                self.btn_status_hud.setVisible(True)
        else:
            self.setMinimumSize(640, 380)
            if hasattr(self, "btn_status_hud"):
                self.btn_status_hud.setText("📌")
                self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
                self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
                self.btn_status_hud.setVisible(True)

        self.workspace_stack.setCurrentWidget(self.m365_workspace)
        fade_in_widget(self.workspace_stack)
        self._update_module_status_bar_buttons(is_m365=True)
        self._activate_and_focus(self.m365_workspace.back_button)
        self.m365_workspace.schedule_suggestions_refresh(force=False)
        return True

    def show_notes_workspace(self) -> None:
        """Restore the same Notes page and its pre-navigation controls."""
        if not self.is_m365_workspace:
            return

        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()

        # Transform T-Notes button back into M365 Launcher button on bottom bar
        self.btn_m365.setText("🪟")
        self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
        self.btn_m365.setAccessibleName("M365 Launcher")
        self.btn_m365.setEnabled(True)
        self.btn_m365.setVisible(True)
        self._update_module_status_bar_buttons()

        if self.is_mini_hud:
            self.setMinimumSize(340, 200)
            if hasattr(self, "tab_widget"):
                self.tab_widget.set_hud_nav_arrows_visible(True)
            editor = self._get_underlying_tab_editor()
            t_label = ""
            if editor:
                ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id)
                if ticket:
                    t_num = ticket.get("ticket_number", "")
                    client = ticket.get("client_name", "")
                    t_label = f" — #{t_num}" + (f" ({client})" if client else "")
            self.setWindowTitle(f"📌 [HUD] {APP_NAME}{t_label}")
            if hasattr(self, "btn_status_hud"):
                self.btn_status_hud.setText("📌")
                self.btn_status_hud.setToolTip("Exit Always-on-Top Mini-HUD (Alt+T)")
                self.btn_status_hud.setAccessibleName("Exit Mini-HUD")
                self.btn_status_hud.setVisible(True)
        else:
            self.setMinimumSize(660, 400)
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} — Technician Scratchpad")
            if hasattr(self, "btn_status_hud"):
                self.btn_status_hud.setText("📌")
                self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
                self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
                self.btn_status_hud.setVisible(True)

        self.workspace_stack.setCurrentWidget(self.workspace_splitter)
        fade_in_widget(self.workspace_stack)
        self._update_module_status_bar_buttons(is_m365=False)
        self.toolbar.show()
        self.toolbar.secondary_toolbar.show()
        self.toolbar.check_responsive_mode(self.width())
        split_was_visible = self._notes_visibility.get(self.secondary_tab_widget, False)
        if not self.is_mini_hud:
            for widget, visible in self._notes_visibility.items():
                if widget not in (self.toolbar, self.toolbar.secondary_toolbar):
                    widget.setVisible(visible)
            if split_was_visible:
                self._user_split_view_active = True
                if hasattr(self, "toolbar") and hasattr(self.toolbar, "btn_split"):
                    self.toolbar.btn_split.setChecked(True)
                if hasattr(self, "btn_toggle_split"):
                    self.btn_toggle_split.setText("▭")
                    self.btn_toggle_split.setAccessibleName("Single View")
                if self.width() >= 750:
                    self.secondary_tab_widget.show()
                    self.tab_widget.show()
        else:
            self._saved_split_active = getattr(self, "_notes_split_active", False)
            self._saved_split_visible = split_was_visible
        for control, enabled in self._notes_enabled.items():
            control.setEnabled(enabled)
        self.toolbar.set_split_export_actions_enabled(self.is_split_view_active)
        self._notes_visibility.clear()
        self._notes_enabled.clear()
        if not self.is_mini_hud:
            self._clamp_geometry_to_screen()
            self._check_responsive_layout(self.width())
        active_ed = self._get_active_editor()
        for pane_ed in (
            self.tab_widget.get_current_editor() if hasattr(self, "tab_widget") else None,
            self.secondary_tab_widget.get_current_editor() if hasattr(self, "secondary_tab_widget") else None,
        ):
            if pane_ed is not None and hasattr(pane_ed, "sync_document_width"):
                pane_ed.sync_document_width()
        self._activate_and_focus(active_ed)

    def _setup_tray_and_hotkey(self) -> None:
        """Configures the system tray icon and system-wide F8 global hotkey."""
        # System Tray Icon
        self.tray_icon = TechPadSystemTray(self)
        self.tray_icon.toggle_requested.connect(self.toggle_window_visibility)
        self.tray_icon.new_tab_requested.connect(self._create_new_tab_and_show)
        self.tray_icon.hud_requested.connect(self.toggle_mini_hud_mode)
        self.tray_icon.export_zip_requested.connect(self._export_notes_to_zip)
        self.tray_icon.quit_requested.connect(self.quit_application)
        self.tray_icon.show()

        # Global System-Wide F8 Hotkey (managed via Win32 RegisterHotKey)
        self.global_hotkey = GlobalHotkeyManager(parent=self)
        self.global_hotkey.activated.connect(self.toggle_window_visibility)
        self.global_hotkey.register()

    def toggle_window_visibility(self) -> None:
        """Toggles window visibility: pops to front if minimized/hidden/inactive, or minimizes if active."""
        is_active = self.isVisible() and not self.isMinimized() and self.isActiveWindow()

        if is_active:
            # App is open on screen and active in foreground -> minimize it
            self.showMinimized()
        else:
            # App is minimized, hidden in tray, or behind other windows -> make it pop!
            self.showNormal()
            self.raise_()
            self.activateWindow()
            if sys.platform == "win32":
                try:
                    user32 = ctypes.windll.user32
                    hwnd = int(self.winId())
                    user32.ShowWindow(hwnd, 9)  # 9 = SW_RESTORE
                    user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
            if self.is_m365_workspace:
                self._activate_and_focus(self.m365_workspace.back_button)
            elif editor := self._get_active_editor():
                editor.setFocus()

    def _create_new_tab_and_show(self) -> None:
        """Restores window from tray and creates a new ticket tab."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.show_notes_workspace()
        self.create_new_tab()

    def quit_application(self) -> None:
        """Performs full synchronous flush, docks detached tickets, unregisters hotkeys, and cleanly exits."""
        self._force_quit = True
        self._shutdown_accepted = False
        if (qt_dlg := getattr(self, "_quick_tools_dialog", None)) is not None:
            self._quick_tools_dialog = None
            try:
                qt_dlg.close()
                qt_dlg.deleteLater()
            except RuntimeError:
                pass
        if self._detached_window is not None:
            self._detached_window.shutdown_embedded_workspaces()
            if self._detached_window.get_detached_ids():
                self.dock_all_detached_tickets()
        self.close()  # closeEvent owns persistence and all teardown.
        if self._shutdown_accepted:
            if self._detached_window is not None:
                self._detached_window.close()
                self._detached_window.deleteLater()
                self._detached_window = None
            if app := QApplication.instance():
                app.quit()

    def _save_session_state(self) -> None:
        """Persists workspace session state including tab orders, split view, and window layout."""
        if getattr(self, "_restoring_workspace", False):
            return

        # 1. Tab IDs in order for primary and secondary panes
        primary_ids = []
        for i in range(self.tab_widget.count()):
            ed = self.tab_widget.get_editor_at(i)
            if ed:
                primary_ids.append(ed.scratchpad_id)

        secondary_ids = []
        for i in range(self.secondary_tab_widget.count()):
            ed = self.secondary_tab_widget.get_editor_at(i)
            if ed:
                secondary_ids.append(ed.scratchpad_id)

        # 2. Active tickets in each pane
        prim_cur = self.tab_widget.get_current_editor()
        prim_active_id = prim_cur.scratchpad_id if prim_cur else None

        sec_cur = self.secondary_tab_widget.get_current_editor()
        sec_active_id = sec_cur.scratchpad_id if sec_cur else None

        # Overall active scratchpad
        if self.is_m365_workspace and getattr(self, "_workspace_restore_ticket", None):
            focused_id = self._workspace_restore_ticket
        elif getattr(self, "_logical_active_scratchpad_id", None):
            focused_id = self._logical_active_scratchpad_id
        elif self.secondary_tab_widget.isVisible() and self.secondary_tab_widget.hasFocus() and sec_active_id:
            focused_id = sec_active_id
        else:
            focused_id = prim_active_id or sec_active_id

        # 3. Split view active state
        if self.is_mini_hud:
            split_active = getattr(self, "_saved_split_active", False) and (len(secondary_ids) > 0)
        elif self.is_m365_workspace:
            split_active = getattr(self, "_notes_split_active", False) and (len(secondary_ids) > 0)
        else:
            split_active = self.is_split_view_active and (len(secondary_ids) > 0)

        # 4. Split sizes: preserve valid splitter sizes and avoid saving collapsed 0-width panes
        sizes = self.workspace_splitter.sizes() if hasattr(self, "workspace_splitter") else []
        split_transition = getattr(self, "_split_transition", None)
        if sizes and len(sizes) == 2 and all(s >= 50 for s in sizes) and not (split_transition and split_transition.running):
            self._saved_splitter_sizes = sizes
        saved_sizes = getattr(self, "_saved_splitter_sizes", None)
        split_sizes_str = json.dumps(saved_sizes if saved_sizes else sizes) if (saved_sizes or sizes) else ""

        # 5. Window geometry and opacity
        geometry_hex = self.saveGeometry().toHex().data().decode("utf-8") if hasattr(self, "saveGeometry") else ""
        opacity_val = int(round(self.windowOpacity() * 100)) if hasattr(self, "windowOpacity") else 100

        # 6. Drawer open state
        if self.is_m365_workspace:
            drawer_open = self._user_history_drawer_open if self.history_auto_collapsed else self._notes_visibility.get(self.history_drawer, False)
        elif self.is_history_search_page:
            drawer_open = getattr(self, "_right_pane_was_visible", False)
        else:
            drawer_open = self._user_history_drawer_open if self.history_auto_collapsed else (self.history_drawer.isVisible() if hasattr(self, "history_drawer") else False)

        self.session_service.persist_workspace(
            active_scratchpad_id=focused_id,
            window_geometry=geometry_hex,
            window_opacity=opacity_val,
            history_drawer_open=drawer_open,
            split_view_active=split_active,
            split_active_scratchpad_id=sec_active_id,
            primary_scratchpad_ids=json.dumps(primary_ids),
            secondary_scratchpad_ids=json.dumps(secondary_ids),
            split_sizes=split_sizes_str,
        )

    def _restore_workspace(self) -> None:
        """Restores tabs and focused tab from SQLite session, supporting single-pane and Split View."""
        self._restoring_workspace = True
        try:
            active_tickets, focused_id, window_geometry, window_opacity, drawer_open = self.session_service.restore_workspace()

            if window_geometry:
                try:
                    self.restoreGeometry(bytes.fromhex(window_geometry))
                except Exception:
                    pass

            # Apply saved opacity (60% to 100%)
            opacity_clamped = max(60, min(100, window_opacity))
            self.setWindowOpacity(opacity_clamped / 100.0)
            self.toolbar.set_opacity_value(opacity_clamped)

            self._user_history_drawer_open = bool(drawer_open)
            if self.width() < 850 and drawer_open:
                self._history_auto_collapsed = True
                self.history_drawer.setVisible(False)
            else:
                self._history_auto_collapsed = False
                self.history_drawer.setVisible(bool(drawer_open))

            split_info = self.session_service.get_split_view_session()
            split_active = split_info.get("split_view_active", False)
            split_active_id = split_info.get("split_active_scratchpad_id")
            primary_ids_raw = split_info.get("primary_scratchpad_ids", "")
            secondary_ids_raw = split_info.get("secondary_scratchpad_ids", "")
            split_sizes_raw = split_info.get("split_sizes", "")

            try:
                primary_ids = json.loads(primary_ids_raw) if primary_ids_raw else []
            except Exception:
                primary_ids = []

            try:
                secondary_ids = json.loads(secondary_ids_raw) if secondary_ids_raw else []
            except Exception:
                secondary_ids = []

            ticket_map = {t["id"]: t for t in active_tickets}

            sec_tickets = []
            if secondary_ids:
                sec_tickets = [ticket_map[sid] for sid in secondary_ids if sid in ticket_map]

            sec_id_set = {t["id"] for t in sec_tickets}

            prim_tickets = []
            if primary_ids:
                prim_tickets = [ticket_map[sid] for sid in primary_ids if sid in ticket_map and sid not in sec_id_set]

            accounted = {t["id"] for t in prim_tickets} | sec_id_set
            for t in active_tickets:
                if t["id"] not in accounted:
                    prim_tickets.append(t)

            if not prim_tickets and sec_tickets:
                prim_tickets.append(sec_tickets.pop(0))

            # Populate primary tab widget (eagerly load only the active tab; stubs hydrate on demand)
            prim_focus_idx = 0
            if focused_id is not None:
                for i, ticket in enumerate(prim_tickets):
                    if ticket["id"] == focused_id:
                        prim_focus_idx = i
                        break

            with QSignalBlocker(self.tab_widget):
                for i, ticket in enumerate(prim_tickets):
                    editor = self._create_editor(
                        ticket["id"],
                        ticket.get("content_html", ""),
                        lazy_load=(i != prim_focus_idx),
                    )
                    self.tab_widget.add_ticket_tab(
                        ticket,
                        editor,
                        is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                        contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
                    )
                    self.placement_manager.set_slot(ticket["id"], MAIN_LEFT)

                if self.tab_widget.count() > 0:
                    self.tab_widget.setCurrentIndex(prim_focus_idx)

            # Populate secondary_tab_widget (eagerly load only when split view starts visible)
            sec_focus_idx = 0
            if split_active_id is not None:
                for i, ticket in enumerate(sec_tickets):
                    if ticket["id"] == split_active_id:
                        sec_focus_idx = i
                        break

            split_will_be_visible = bool(split_active and sec_tickets)
            with QSignalBlocker(self.secondary_tab_widget):
                for i, ticket in enumerate(sec_tickets):
                    editor = self._create_editor(
                        ticket["id"],
                        ticket.get("content_html", ""),
                        lazy_load=(not split_will_be_visible or i != sec_focus_idx),
                    )
                    self.secondary_tab_widget.add_ticket_tab(
                        ticket,
                        editor,
                        is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                        contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
                    )
                    self.placement_manager.set_slot(ticket["id"], MAIN_SPLIT)

                if self.secondary_tab_widget.count() > 0:
                    self.secondary_tab_widget.setCurrentIndex(sec_focus_idx)

            if split_active and sec_tickets:
                self._user_split_view_active = True
                self.toolbar.btn_split.setChecked(True)
                self.btn_toggle_split.setText("▭")
                self.btn_toggle_split.setAccessibleName("Single View")

                # Parse and apply splitter sizes
                split_sizes = []
                if split_sizes_raw:
                    try:
                        split_sizes = json.loads(split_sizes_raw)
                    except Exception:
                        split_sizes = []

                if self.width() < 750:
                    self._split_auto_single_pane = True
                    if focused_id in {t["id"] for t in sec_tickets}:
                        self._compact_active_pane = 1
                        self.tab_widget.hide()
                        self.secondary_tab_widget.show()
                        self.btn_switch_split_pane.setText("⇋ Pane 2/2 (Alt+Shift+Z)")
                    else:
                        self._compact_active_pane = 0
                        self.secondary_tab_widget.hide()
                        self.tab_widget.show()
                        self.btn_switch_split_pane.setText("⇋ Pane 1/2 (Alt+Shift+Z)")
                    self.btn_switch_split_pane.setVisible(True)
                else:
                    self._split_auto_single_pane = False
                    self.tab_widget.show()
                    self.secondary_tab_widget.show()
                    self.btn_switch_split_pane.setVisible(False)
                    if split_sizes and len(split_sizes) == 2 and all(s >= 100 for s in split_sizes):
                        self.workspace_splitter.setSizes(split_sizes)
                        self._saved_splitter_sizes = split_sizes
                    else:
                        total_w = self.workspace_splitter.width() or self.width() or 1000
                        half = max(200, total_w // 2)
                        self.workspace_splitter.setSizes([half, half])
                        self._saved_splitter_sizes = [half, half]

                if focused_id in {t["id"] for t in sec_tickets}:
                    sec_ed = self.secondary_tab_widget.get_current_editor()
                    if sec_ed:
                        self._on_editor_focused(sec_ed.scratchpad_id)
                else:
                    prim_ed = self.tab_widget.get_current_editor()
                    if prim_ed:
                        self._on_editor_focused(prim_ed.scratchpad_id)
                self.toolbar.set_split_export_actions_enabled(True)
            else:
                self._user_split_view_active = False
                self._split_auto_single_pane = False
                self.toolbar.btn_split.setChecked(False)
                self.toolbar.set_split_export_actions_enabled(False)
                self.btn_toggle_split.setText("◫")
                self.btn_toggle_split.setAccessibleName("Toggle Split View")
                self.btn_switch_split_pane.setVisible(False)
                self.tab_widget.show()
                self.secondary_tab_widget.hide()
                if split_sizes_raw:
                    try:
                        split_sizes = json.loads(split_sizes_raw)
                        if split_sizes and len(split_sizes) == 2 and all(s >= 100 for s in split_sizes):
                            self._saved_splitter_sizes = split_sizes
                    except Exception:
                        pass
                self._on_current_tab_changed(self.tab_widget.currentIndex())

            if focused_id:
                self._logical_active_scratchpad_id = focused_id
        finally:
            self._restoring_workspace = False

    def ensure_editor_loaded(self, editor: Optional[TechPadEditor]) -> bool:
        """Hydrates an inactive lazy-stub editor from SQLite via ScratchpadService without marking dirty."""
        if editor is None or getattr(editor, "_content_loaded", True):
            return False
        sid = editor.scratchpad_id
        was_dirty = sid in self._dirty_scratchpad_ids
        ticket = self.scratchpad_service.get_ticket(sid) or {}
        editor.load_content(ticket.get("content_html", "") or "")
        if not was_dirty:
            self._dirty_scratchpad_ids.discard(sid)
            if timer := self._debounce_timers.get(sid):
                timer.cancel()
        return True

    def _schedule_toolbar_format_sync(self, *_args) -> None:
        """Coalesces toolbar formatting updates during rapid selection drags."""
        if hasattr(self, "_toolbar_sync_timer"):
            self._toolbar_sync_timer.start(75)

    def _flush_toolbar_format_sync(self) -> None:
        editor = self._get_active_editor()
        if editor is not None and getattr(editor, "_content_loaded", True):
            self.toolbar.update_format_states(editor.currentCharFormat())

    def _schedule_telemetry_update(self, editor: Optional[TechPadEditor] = None) -> None:
        """Coalesces status-bar word/line/checklist telemetry scans off keystroke hot paths."""
        target = editor or self._get_active_editor()
        self._pending_telemetry_editor = target
        char_count = (
            target.document().characterCount()
            if (target is not None and target.document() is not None and getattr(target, "_content_loaded", True))
            else 0
        )
        self._telemetry_timer.start(compute_telemetry_debounce_ms(char_count))

    def _flush_telemetry_update(self) -> None:
        target = self._pending_telemetry_editor or self._get_active_editor()
        self._pending_telemetry_editor = None
        if target is not None and not getattr(target, "_content_loaded", True):
            return
        self._update_telemetry(target)

    def _sync_decorative_animations(self, is_dragging: bool = False) -> None:
        """Pauses aurora accent shimmer timers while dragging or viewing large notes (>= 25K chars)."""
        active = self._get_active_editor()
        char_count = (
            active.document().characterCount()
            if (active is not None and active.document() is not None and getattr(active, "_content_loaded", True))
            else 0
        )
        dragging = bool(is_dragging or (active is not None and getattr(active, "_is_mouse_dragging", False)))
        paused = should_pause_decorative_animations(char_count, dragging)
        for bar_attr in ("_toolbar_aurora_bar", "_statusbar_aurora_bar"):
            bar = getattr(self, bar_attr, None)
            if bar is not None and hasattr(bar, "set_paused"):
                bar.set_paused(paused)

    def _create_editor(self, scratchpad_id: int, initial_html: str, *, lazy_load: bool = False) -> TechPadEditor:
        """Instantiates and configures a TechPadEditor for a ticket."""
        editor = TechPadEditor(scratchpad_id, self.image_service, self)
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            editor.set_tts_coordinator(self.tts_coordinator)
        if hasattr(self, "_visual_effects_config"):
            editor.apply_visual_effects(self._visual_effects_config)
        if hasattr(self, "_editor_power_ops_config"):
            editor.apply_editor_power_ops_config(self._editor_power_ops_config)
        if hasattr(self, "_notepadpp_features_config"):
            editor.apply_notepadpp_features_config(self._notepadpp_features_config)
        self._wire_editor_autocomplete(editor)
        if lazy_load:
            editor.mark_as_lazy_stub()
        else:
            editor.load_content(initial_html)
        editor.content_modified.connect(self._on_editor_modified)
        editor.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
        editor.selectionChanged.connect(self._schedule_toolbar_format_sync)
        editor.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
        editor.drag_state_changed.connect(self._sync_decorative_animations)
        editor.move_tab_requested.connect(self._move_active_tab_relative)
        editor.switch_tab_requested.connect(self._switch_tab_relative)
        editor.checklist_stats_changed.connect(self._on_checklist_stats_changed)
        editor.editor_focused.connect(self._on_editor_focused)

        # Create debouncer using configured delay
        delay_ms = int(self.session_service.get_setting("auto_save_delay_ms", str(AUTO_SAVE_DEBOUNCE_MS)))
        debouncer = DebounceTimer(
            delay_ms=delay_ms,
            callback=lambda sid=scratchpad_id: self._execute_save(sid),
            parent=self,
        )
        self._debounce_timers[scratchpad_id] = debouncer
        return editor

    def _on_tab_header_clicked(self, tw: TechPadTabWidget, idx: int) -> None:
        """Focuses the clicked tab's editor and sets it as the Active Ticket note."""
        if 0 <= idx < tw.count():
            editor = tw.get_editor_at(idx)
            if editor:
                self.ensure_editor_loaded(editor)
                editor.setFocus()
                self._on_editor_focused(editor.scratchpad_id)

    def _get_underlying_tab_editor(self) -> Optional[TechPadEditor]:
        """Returns the currently active editor strictly across primary and secondary tab panes."""
        focus_w = QApplication.focusWidget()
        m365_ed = getattr(self.m365_workspace, "ticket_editor", None) if hasattr(self, "m365_workspace") else None
        hist_ed = getattr(self.history_search_page, "ticket_editor", None) if hasattr(self, "history_search_page") else None
        comp_ed = getattr(self.company_directory_page, "ticket_editor", None) if hasattr(self, "company_directory_page") else None
        sidebar_editors = (m365_ed, hist_ed, comp_ed)
        if isinstance(focus_w, TechPadEditor) and focus_w not in sidebar_editors:
            self._logical_active_scratchpad_id = focus_w.scratchpad_id
            return focus_w
        if focus_w and isinstance(focus_w.parent(), TechPadEditor) and focus_w.parent() not in sidebar_editors:
            self._logical_active_scratchpad_id = focus_w.parent().scratchpad_id
            return focus_w.parent()

        # 2. Check which visible pane's editor currently has focus or cursor focus
        sec_ed = self.secondary_tab_widget.get_current_editor() if not self.secondary_tab_widget.isHidden() else None
        prim_ed = self.tab_widget.get_current_editor()

        if sec_ed and (sec_ed.hasFocus() or (sec_ed.viewport() and sec_ed.viewport().hasFocus())):
            self._logical_active_scratchpad_id = sec_ed.scratchpad_id
            return sec_ed
        if prim_ed and (prim_ed.hasFocus() or (prim_ed.viewport() and prim_ed.viewport().hasFocus())):
            self._logical_active_scratchpad_id = prim_ed.scratchpad_id
            return prim_ed

        # 3. Check tracked logical active scratchpad ID (strictly inside Main panes)
        if getattr(self, "_logical_active_scratchpad_id", None):
            ed, tw, idx = self._find_editor_by_id(self._logical_active_scratchpad_id)
            if ed and tw in (self.tab_widget, self.secondary_tab_widget) and (ed.isVisible() or (tw and not tw.isHidden())):
                return ed

        # 4. Check toolbar's current editor reference (strictly inside Main panes)
        if hasattr(self, "toolbar") and self.toolbar._current_editor:
            tb_ed = self.toolbar._current_editor
            if tb_ed not in sidebar_editors:
                _, tw, _ = self._find_editor_by_id(tb_ed.scratchpad_id)
                if tw in (self.tab_widget, self.secondary_tab_widget) and (tb_ed.isVisible() or (tw and not tw.isHidden())):
                    return tb_ed

        # 5. Default fallback
        return prim_ed or sec_ed

    def _get_active_editor(self) -> Optional[TechPadEditor]:
        """Returns the currently active editor (History/Company Active Ticket editor when on those pages, else tab pane editor)."""
        if self.is_history_search_page:
            hist_ed = getattr(self.history_search_page, "ticket_editor", None)
            if hist_ed is not None and getattr(self.history_search_page, "_active_editor", None) is not None:
                return hist_ed
        if self.is_company_directory_page:
            comp_ed = getattr(self.company_directory_page, "ticket_editor", None)
            if comp_ed is not None and getattr(self.company_directory_page, "_active_editor", None) is not None:
                return comp_ed
        return self._get_underlying_tab_editor()

    def _find_editor_by_id(self, scratchpad_id: int):
        """Finds editor, its parent tab widget, and index by scratchpad ID."""
        tab_widgets = [self.tab_widget, self.secondary_tab_widget]
        if getattr(self, "_detached_window", None) is not None:
            tab_widgets.extend([self._detached_window.tab_widget, self._detached_window.secondary_tab_widget])
        for tw in tab_widgets:
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed and ed.scratchpad_id == scratchpad_id:
                    return ed, tw, i
        return None, None, -1

    def get_four_pane_directory(self) -> dict[str, list[TicketLocationEntry]]:
        """Builds an ordered, non-archived snapshot across Main Left, Main Split, Detached Left, Detached Split."""
        active_tickets = self.scratchpad_service.get_active_tickets()
        main_left_ids = [
            sid
            for i in range(self.tab_widget.count())
            if (sid := self.tab_widget.get_scratchpad_id_at(i)) is not None
        ]
        main_left_active = (
            self.tab_widget.get_current_editor().scratchpad_id
            if self.tab_widget.get_current_editor() is not None
            else None
        )
        main_split_ids = [
            sid
            for i in range(self.secondary_tab_widget.count())
            if (sid := self.secondary_tab_widget.get_scratchpad_id_at(i)) is not None
        ]
        main_split_active = (
            self.secondary_tab_widget.get_current_editor().scratchpad_id
            if self.secondary_tab_widget.get_current_editor() is not None
            else None
        )

        detached_win = getattr(self, "_detached_window", None)
        if detached_win is not None:
            det_left_ids = detached_win.get_detached_left_ids()
            det_left_cur = detached_win.tab_widget.get_current_editor()
            det_left_active = det_left_cur.scratchpad_id if det_left_cur is not None else None
            det_split_ids = detached_win.get_detached_split_ids()
            det_split_cur = detached_win.secondary_tab_widget.get_current_editor()
            det_split_active = det_split_cur.scratchpad_id if det_split_cur is not None else None
        else:
            det_left_ids, det_left_active = [], None
            det_split_ids, det_split_active = [], None

        return self.placement_manager.build_four_pane_directory(
            active_scratchpads=active_tickets,
            main_left_ids=main_left_ids,
            main_left_active_id=main_left_active,
            main_split_ids=main_split_ids,
            main_split_active_id=main_split_active,
            main_split_open=self.is_split_view_active,
            detached_left_ids=det_left_ids,
            detached_left_active_id=det_left_active,
            detached_split_ids=det_split_ids,
            detached_split_active_id=det_split_active,
            dirty_ids=set(self._dirty_scratchpad_ids),
        )

    def _build_detached_action_handlers(self) -> dict[str, Callable[..., Any]]:
        """Builds callbacks delegating DetachedTicketWindow toolbar actions to Main services."""
        return {
            "insert_image": lambda ed: self._on_insert_image_file(target_editor=ed),
            "skeleton_selected": lambda ed, name: self._on_skeleton_selected(name, target_editor=ed),
            "add_template": lambda: self._on_add_new_template(),
            "edit_template": lambda ref: self._on_edit_template(ref),
            "copy_formatted": lambda ed: self._on_copy_formatted_note(target_editor=ed),
            "export_note": lambda ed: self._on_export_note(target_editor=ed),
            "export_file": lambda ed: self._on_export_active_ticket_file(target_editor=ed),
            "export_two_panes": lambda: self._on_export_active_two_panes(),
            "export_all_active": lambda: self._on_export_all_active_tickets(),
            "export_all_zip": lambda win=None: self._export_notes_to_zip(
                parent_window=win or self._detached_window
            ),
            "export_active_html": lambda ed: self._on_export_active_html(target_editor=ed),
            "print_active": lambda ed: self._on_print_active_ticket(target_editor=ed),
            "export_split_html": lambda: self._on_export_split_view_html(editor_pair=self._get_detached_split_pair()),
            "print_split": lambda: self._on_print_split_view(editor_pair=self._get_detached_split_pair()),
            "copy_client_email": lambda ed, lang: self._on_copy_client_email(lang, target_editor=ed),
            "copy_psa_note": lambda ed, lang: self._on_copy_psa_note(lang, target_editor=ed),
            "send_default_email": lambda ed: self._on_send_active_ticket_to_default_email(target_editor=ed),
            "summary_dialog": lambda ed: self._open_summary_formatter_dialog(target_editor=ed),
            "settings": lambda: self._open_settings_dialog(),
            "command_palette": lambda: self._open_command_palette(),
            "quick_tools": lambda ed: (
                self._detached_window._open_quick_tools(target_editor=ed)
                if self._detached_window is not None
                else self._open_quick_tools(target_editor=ed)
            ),
            "translate": lambda ed, append_below: self._on_translate_selection(append_below, target_editor=ed),
            "ocr": lambda ed: self._on_screenshot_ocr_requested(target_editor=ed),
            "kaomoji": lambda ed, alternate_mode: self._on_insert_kaomoji(alternate_mode, target_editor=ed),
            "suggest_next_steps": lambda ed, offline_only=False: self._on_suggest_next_steps(offline_only, target_editor=ed),
            "pii_scrubber": lambda ed, instant_copy=False: self._on_pii_scrubber_requested(instant_copy, target_editor=ed),
            "open_in_guideit": lambda ed=None, domain_id=None, search_query=None: self._open_in_guideit(
                target_editor=ed,
                domain_id=domain_id,
                search_query=search_query,
            ),
            "archive_detached_ticket": lambda sid, assignments, extra_nodes=None: self._archive_detached_ticket_from_window(
                sid,
                assignments,
                extra_nodes=extra_nodes,
            ),
            "duplicate_tab": lambda ed, pane_slot=None: self._duplicate_detached_editor(ed, pane_slot=pane_slot),
            "move_detached_pane": lambda sid, target_slot: self._move_detached_ticket_between_panes(sid, target_slot),
            "add_custom_dictionary": self._on_add_custom_dictionary_term,
            "spellcheck_word_ignored": self._on_spellcheck_word_ignored,
            "create_extracted_tab": self._create_extracted_ticket_record,
            "build_ollama_client": self._build_ollama_client,
            "schedule_embedding_index": self._schedule_embedding_index,
            "m365_diagnosis_service": self.m365_diagnosis_service,
            "m365_skill_service": self.m365_skill_service,
            "m365_custom_script_service": self.m365_custom_script_service,
            "get_embed_model": lambda: (
                self.session_service.get_setting("ollama_embed_model", "") if self.session_service else ""
            ) or "qwen3-embedding:0.6b",
        }

    def _get_or_create_detached_window(self) -> DetachedTicketWindow:
        handlers = self._build_detached_action_handlers()
        if self._detached_window is None:
            win = DetachedTicketWindow(
                directory_provider=self.get_four_pane_directory,
                origin_provider=self.placement_manager.get_origin,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                company_directory=getattr(self, "m365_company_directory", None),
                company_service=getattr(self, "company_service", None),
                execution_coordinator=self.m365_execution_coordinator,
                get_history_conn=self._get_history_db_conn,
                action_handlers=handlers,
                tts_coordinator=self.tts_coordinator,
                guideit_bridge_service=self.guideit_bridge_service,
                backup_service=self.backup_service,
                settings_service=self.settings_service,
            )
            win.dock_ticket_requested.connect(self.dock_ticket_back)
            win.dock_all_requested.connect(self.dock_all_detached_tickets)
            win.save_requested.connect(self._execute_save)
            win.move_ticket_to_detached_split_requested.connect(self.move_ticket_to_detached_split)
            win.close_detached_split_requested.connect(self.close_detached_split_pane)
            win.restore_ticket_requested.connect(self.restore_ticket_into_detached)
            win.split_restore_ticket_requested.connect(self.split_restore_into_detached)
            win.focus_ticket_requested.connect(self._focus_existing_tab_in_main)
            win.note_modified.connect(self._on_editor_modified)
            if self.scratchpad_service:
                custom_templates = self.scratchpad_service.get_custom_templates()
                builtin_templates = self.scratchpad_service.get_builtin_templates()
                win.toolbar.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
                if getattr(win, "m365_workspace", None) is not None:
                    win.m365_workspace.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
                if getattr(win, "history_search_page", None) is not None:
                    win.history_search_page.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
                if getattr(win, "company_directory_page", None) is not None:
                    win.company_directory_page.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
            win.apply_visual_effects(getattr(self, "_visual_effects_config", VisualEffectsConfig()))
            win.apply_glass_context_menu_setting(getattr(self, "_glass_context_menu_enabled", True))
            win.apply_autocomplete_config(getattr(self, "_autocomplete_config", AutocompleteConfig()))
            win.apply_editor_power_ops_config(
                getattr(self, "_editor_power_ops_config", EditorPowerOpsConfig())
            )
            win.apply_notepadpp_features_config(
                getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
            )
            win.apply_spellcheck_config(getattr(self, "_spellcheck_config", SpellCheckConfig()))
            opacity_pct = max(60, min(100, int(round(self.windowOpacity() * 100))))
            win.setWindowOpacity(opacity_pct / 100.0)
            win.toolbar.set_opacity_value(opacity_pct)
            self._detached_window = win
        else:
            self._detached_window.set_providers(
                directory_provider=self.get_four_pane_directory,
                origin_provider=self.placement_manager.get_origin,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                company_directory=getattr(self, "m365_company_directory", None),
                company_service=getattr(self, "company_service", None),
                execution_coordinator=self.m365_execution_coordinator,
                get_history_conn=self._get_history_db_conn,
                action_handlers=handlers,
                tts_coordinator=self.tts_coordinator,
                guideit_bridge_service=self.guideit_bridge_service,
                backup_service=self.backup_service,
                settings_service=self.settings_service,
            )
            self._detached_window.apply_autocomplete_config(
                getattr(self, "_autocomplete_config", AutocompleteConfig())
            )
            self._detached_window.apply_editor_power_ops_config(
                getattr(self, "_editor_power_ops_config", EditorPowerOpsConfig())
            )
            self._detached_window.apply_notepadpp_features_config(
                getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
            )
            self._detached_window.apply_spellcheck_config(
                getattr(self, "_spellcheck_config", SpellCheckConfig())
            )
        return self._detached_window

    def restore_ticket_into_detached(self, scratchpad_id: int) -> bool:
        """Restores an archived ticket directly into DetachedTicketWindow with single-owner & origin tracking."""
        detached_win = self._get_or_create_detached_window()
        ticket = self.scratchpad_service.restore_ticket(scratchpad_id)
        if not ticket:
            return False

        # Single-owner check across all 4 live panes
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if editor is not None and tw in (detached_win.tab_widget, detached_win.secondary_tab_widget):
            detached_win.show_notes_workspace()
            tw.setCurrentIndex(idx)
            detached_win._on_pane_activated(
                DETACHED_SPLIT if tw is detached_win.secondary_tab_widget else DETACHED_LEFT
            )
            editor.sync_document_width()
            editor.setFocus()
            return True

        if editor is not None and tw in (self.tab_widget, self.secondary_tab_widget):
            if detached_win.active_pane == DETACHED_SPLIT:
                moved = self.move_ticket_to_detached_split(scratchpad_id)
            else:
                self.detach_active_ticket(scratchpad_id)
                moved = True
            detached_win.show_notes_workspace()
            if hasattr(self, "history_drawer"):
                self.history_drawer.refresh_list()
            if hasattr(self, "history_search_page"):
                self.history_search_page._reload_clients()
                self.history_search_page._run_fresh_search()
            return moved

        new_editor = self._create_editor(scratchpad_id, ticket.get("content_html", "") or "")
        prim_ids = [
            sid
            for i in range(self.tab_widget.count())
            if (sid := self.tab_widget.get_scratchpad_id_at(i)) is not None
        ]
        target_slot = DETACHED_SPLIT if detached_win.active_pane == DETACHED_SPLIT else DETACHED_LEFT
        self.placement_manager.record_detachment(
            scratchpad_id,
            MAIN_LEFT,
            prim_ids,
            target_slot=target_slot,
        )
        if target_slot == DETACHED_SPLIT:
            detached_win.add_detached_split_editor(ticket, new_editor)
        else:
            detached_win.add_detached_editor(ticket, new_editor)
        detached_win.show_notes_workspace()
        detached_win.show()
        detached_win.raise_()
        detached_win.activateWindow()
        self._on_tabs_reordered()
        if hasattr(self, "history_drawer"):
            self.history_drawer.refresh_list()
        if hasattr(self, "history_search_page"):
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()
        return True

    def split_restore_into_detached(self, scratchpad_id: int) -> bool:
        """Restores an archived ticket directly into DetachedTicketWindow's Split Pane."""
        ticket = self.scratchpad_service.restore_ticket(scratchpad_id)
        if not ticket:
            return False
        moved = self.move_ticket_to_detached_split(scratchpad_id)
        if self._detached_window is not None:
            self._detached_window.close_company_directory_page()
        if hasattr(self, "history_drawer"):
            self.history_drawer.refresh_list()
        if hasattr(self, "history_search_page"):
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()
        self._update_related_history_pill()
        return moved

    def _focus_existing_tab_in_main(self, scratchpad_id: int) -> None:
        """Focuses an active tab owned by Main T-Notes and brings Main to the foreground."""
        if self.is_company_directory_page:
            self.close_company_directory_page()
        if self.is_history_search_page:
            self.close_history_search_page()
        if self.is_m365_workspace:
            self.show_notes_workspace()
        ed, tw, idx = self._find_editor_by_id(scratchpad_id)
        if ed is not None and tw in (self.tab_widget, self.secondary_tab_widget) and idx >= 0:
            if tw is self.secondary_tab_widget and self.secondary_tab_widget.isHidden():
                self.open_split_view(target_scratchpad_id=scratchpad_id)
            else:
                tw.setCurrentIndex(idx)
                ed.sync_document_width()
                ed.setFocus()
                self._on_editor_focused(scratchpad_id)
            self._activate_and_focus(ed)

    def move_ticket_to_detached_split(self, scratchpad_id: int) -> bool:
        """Moves any non-archived ticket cleanly into DetachedTicketWindow's Split Pane (single-owner)."""
        detached_win = self._get_or_create_detached_window()
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)

        if editor is not None and tw is detached_win.secondary_tab_widget:
            detached_win.secondary_tab_widget.setCurrentIndex(idx)
            detached_win._on_pane_activated(DETACHED_SPLIT)
            editor.sync_document_width()
            editor.setFocus()
            return True

        if editor is not None and tw is detached_win.tab_widget:
            if detached_win.tab_widget.count() <= 1:
                detached_win.tab_widget.setCurrentIndex(idx)
                detached_win._on_pane_activated(DETACHED_LEFT)
                editor.setFocus()
                return True
            self._execute_save(scratchpad_id)
            detached_win.tab_widget.removeTab(idx)
            ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {"id": scratchpad_id}
            self.placement_manager.set_slot(scratchpad_id, DETACHED_SPLIT)
            detached_win.add_detached_split_editor(ticket, editor)
            detached_win.show()
            detached_win.raise_()
            detached_win.activateWindow()
            return True

        if editor is not None and tw in (self.tab_widget, self.secondary_tab_widget):
            origin_pane = MAIN_SPLIT if tw is self.secondary_tab_widget else MAIN_LEFT
            ordered_ids = [
                sid
                for i in range(tw.count())
                if (sid := tw.get_scratchpad_id_at(i)) is not None
            ]
            self.ensure_editor_loaded(editor)
            self._execute_save(scratchpad_id)
            self.placement_manager.record_detachment(
                scratchpad_id,
                origin_pane,
                ordered_ids,
                target_slot=DETACHED_SPLIT,
            )
            ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {"id": scratchpad_id}
            if self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
                elapsed = self.toolbar.stopwatch.elapsed_seconds
                self.toolbar.stopwatch.save_current_state()
                self.toolbar.stopwatch.pause_timer()
                self.scratchpad_service.update_elapsed_time(scratchpad_id, elapsed)
                ticket["elapsed_seconds"] = elapsed

            tw.removeTab(idx)
            if origin_pane == MAIN_LEFT and self.tab_widget.count() == 0:
                self.create_new_tab()
            elif origin_pane == MAIN_SPLIT and self.secondary_tab_widget.count() == 0:
                self.close_split_view()
            self._refresh_main_active_ticket_ui(transferred_id=scratchpad_id)

            detached_win.add_detached_split_editor(ticket, editor)
            detached_win.show()
            detached_win.raise_()
            detached_win.activateWindow()
            self._on_tabs_reordered()
            return True

        # Unassigned active ticket in SQLite
        ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        if not ticket or ticket.get("status") == "archived":
            return False
        new_editor = self._create_editor(scratchpad_id, ticket.get("content_html", "") or "")
        prim_ids = [
            sid
            for i in range(self.tab_widget.count())
            if (sid := self.tab_widget.get_scratchpad_id_at(i)) is not None
        ]
        self.placement_manager.record_detachment(
            scratchpad_id,
            MAIN_LEFT,
            prim_ids,
            target_slot=DETACHED_SPLIT,
        )
        detached_win.add_detached_split_editor(ticket, new_editor)
        detached_win.show()
        detached_win.raise_()
        detached_win.activateWindow()
        self._on_tabs_reordered()
        return True

    def close_detached_split_pane(self) -> None:
        """Docks all tickets held in Detached Split back into Main T-Notes cleanly."""
        if self._detached_window is None:
            return
        for sid in reversed(self._detached_window.get_detached_split_ids()):
            self.dock_ticket_back(sid)

    def detach_active_ticket(self, scratchpad_id: Optional[int] = None) -> Optional[DetachedTicketWindow]:
        """Moves the active (or specified) ticket editor into the single-process DetachedTicketWindow."""
        if scratchpad_id is not None:
            editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        else:
            editor = self._get_underlying_tab_editor()
            if editor is None:
                return None
            _, tw, idx = self._find_editor_by_id(editor.scratchpad_id)

        if editor is None or tw is None or idx < 0:
            return None

        if tw not in (self.tab_widget, self.secondary_tab_widget):
            if self._detached_window is not None:
                self._detached_window.show()
                self._detached_window.raise_()
                self._detached_window.activateWindow()
            return self._detached_window

        sid = editor.scratchpad_id
        origin_pane = MAIN_SPLIT if tw is self.secondary_tab_widget else MAIN_LEFT
        ordered_ids = [
            tw.get_scratchpad_id_at(i)
            for i in range(tw.count())
            if tw.get_scratchpad_id_at(i) is not None
        ]

        self.ensure_editor_loaded(editor)
        self._execute_save(sid)
        self._hide_all_autocomplete_popups()
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            self.tts_coordinator.on_tab_deactivated(sid, editor)
        self.placement_manager.record_detachment(sid, origin_pane, ordered_ids, target_slot=DETACHED_LEFT)

        ticket = self.scratchpad_service.get_ticket(sid) or {"id": sid}
        if self.toolbar.stopwatch.current_scratchpad_id == sid:
            elapsed = self.toolbar.stopwatch.elapsed_seconds
            self.toolbar.stopwatch.save_current_state()
            self.toolbar.stopwatch.pause_timer()
            self.scratchpad_service.update_elapsed_time(sid, elapsed)
            ticket["elapsed_seconds"] = elapsed

        tw.removeTab(idx)

        # Guarantee Main T-Notes always retains at least 1 tab open
        if origin_pane == MAIN_LEFT and self.tab_widget.count() == 0:
            self.create_new_tab()
        elif origin_pane == MAIN_SPLIT and self.secondary_tab_widget.count() == 0:
            self.close_split_view()
        self._refresh_main_active_ticket_ui(transferred_id=sid)

        detached_win = self._get_or_create_detached_window()
        detached_win.add_detached_editor(ticket, editor)
        self._sync_ticket_tag_badges(sid)
        detached_win.show()
        detached_win.raise_()
        detached_win.activateWindow()
        self._on_tabs_reordered()
        return detached_win

    def _refresh_main_active_ticket_ui(self, *, transferred_id: Optional[int] = None) -> None:
        """Immediately re-binds Main T-Notes' bottom Active Ticket bar, telemetry, and stopwatch."""
        if transferred_id is not None and self._logical_active_scratchpad_id == transferred_id:
            self._logical_active_scratchpad_id = None
        if transferred_id is not None and getattr(self.toolbar, "_current_editor", None) is not None:
            if self.toolbar._current_editor.scratchpad_id == transferred_id:
                self.toolbar.set_active_editor(None)
        remaining = self.tab_widget.get_current_editor()
        if remaining is None and self.is_split_view_active:
            remaining = self.secondary_tab_widget.get_current_editor()
        if remaining is not None:
            self._logical_active_scratchpad_id = remaining.scratchpad_id
            if self.is_m365_workspace and hasattr(self, "m365_workspace"):
                self.ensure_editor_loaded(remaining)
                rem_ticket = self.scratchpad_service.get_ticket(remaining.scratchpad_id)
                self.m365_workspace.set_active_ticket(
                    editor=remaining,
                    ticket_data=rem_ticket,
                    scratchpad_service=self.scratchpad_service,
                    image_service=self.image_service,
                    stopwatch=self.toolbar.stopwatch,
                )
                self.lbl_active_info.setText(format_active_ticket_text(rem_ticket or {}))
                self._update_telemetry(remaining)
            else:
                self._on_editor_focused(remaining.scratchpad_id)
                self._update_telemetry(remaining)
        else:
            self.toolbar.set_active_editor(None)
            self.lbl_active_info.setText("")
            self._update_telemetry(None)
            self.toolbar.stopwatch.pause_timer()
            if self.is_m365_workspace and hasattr(self, "m365_workspace"):
                self.m365_workspace.unbind_active_ticket()
            elif self.is_history_search_page or self.is_company_directory_page:
                self._sync_open_page_active_ticket(None)

    _detach_active_tab = detach_active_ticket

    def dock_ticket_back(self, scratchpad_id: int) -> bool:
        """Flushes saves and returns a detached ticket editor cleanly to its neighbor-anchored main pane."""
        if self._detached_window is None:
            return False

        self._execute_save(scratchpad_id)
        self._hide_all_autocomplete_popups()
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            self.tts_coordinator.on_tab_deactivated(scratchpad_id)
        self._detached_window.flush_stopwatch_for(scratchpad_id)
        editor = self._detached_window.take_editor(scratchpad_id)
        if editor is None:
            return False

        prim_ids = [
            self.tab_widget.get_scratchpad_id_at(i)
            for i in range(self.tab_widget.count())
            if self.tab_widget.get_scratchpad_id_at(i) is not None
        ]
        sec_ids = [
            self.secondary_tab_widget.get_scratchpad_id_at(i)
            for i in range(self.secondary_tab_widget.count())
            if self.secondary_tab_widget.get_scratchpad_id_at(i) is not None
        ]
        target_pane, insert_idx = self.placement_manager.resolve_return_target(
            scratchpad_id,
            current_main_left_ids=prim_ids,
            current_main_split_ids=sec_ids,
            is_split_open=self.is_split_view_active,
        )
        target_tw = self.secondary_tab_widget if target_pane == MAIN_SPLIT else self.tab_widget

        ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {"id": scratchpad_id}
        new_idx = target_tw.insert_ticket_tab(
            insert_idx,
            ticket,
            editor,
            is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self.placement_manager.record_dock(scratchpad_id, target_pane)
        target_tw.setCurrentIndex(new_idx)
        self._sync_ticket_tag_badges(scratchpad_id, tw=target_tw)
        editor.sync_document_width()
        editor.setFocus()
        self._on_editor_focused(scratchpad_id)
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            self.tts_coordinator.on_tab_activated(scratchpad_id, editor)
        self._on_tabs_reordered()

        if not self._detached_window.get_detached_ids():
            self._detached_window.hide()
        elif self._detached_window.tab_widget.count() == 0 and self._detached_window.secondary_tab_widget.count() > 0:
            # Promote split tabs to detached_left cleanly so the window stays usable
            while self._detached_window.secondary_tab_widget.count() > 0:
                rem = self._detached_window.secondary_tab_widget.get_editor_at(0)
                if rem is None:
                    break
                rem_ticket = self.scratchpad_service.get_ticket(rem.scratchpad_id) or {"id": rem.scratchpad_id}
                self._detached_window.secondary_tab_widget.removeTab(0)
                self._detached_window.add_detached_editor(rem_ticket, rem)
                if self.placement_manager.get_slot(rem.scratchpad_id) == DETACHED_SPLIT:
                    self.placement_manager.set_slot(rem.scratchpad_id, DETACHED_LEFT)
            self._detached_window.left_pane_stack.hide()
            self._detached_window.update_header_for_current()
        return True

    def dock_all_detached_tickets(self) -> None:
        """Flushes and docks all open detached tickets back in reverse order to preserve neighbor order."""
        if self._detached_window is None:
            return
        for sid in reversed(self._detached_window.get_detached_ids()):
            self.dock_ticket_back(sid)

    def _create_extracted_ticket_record(self, title_hint: str, extracted_text: str) -> dict:
        prefix = self.session_service.get_setting("ticket_prefix", "INC-") if self.session_service else "INC-"
        active = self.scratchpad_service.get_active_tickets()
        ticket = self.scratchpad_service.create_ticket(
            ticket_number=f"{prefix}{len(active) + 101}",
            title=(title_hint or "Extracted Lines")[:80],
        )
        safe_html = f"<pre>{html_stdlib.escape(extracted_text or '')}</pre>" if extracted_text else ""
        if hasattr(self.scratchpad_service, "save_content"):
            self.scratchpad_service.save_content(ticket["id"], safe_html, {})
        elif hasattr(self.scratchpad_service, "update_content"):
            self.scratchpad_service.update_content(ticket["id"], safe_html)
        ticket["content_html"] = safe_html
        return ticket

    def create_extracted_ticket_tab(self, title_hint: str, extracted_text: str) -> Optional[TechPadEditor]:
        """Creates a new ticket tab populated with extracted matching lines (source untouched)."""
        ticket = self._create_extracted_ticket_record(title_hint, extracted_text)
        editor = self._create_editor(ticket["id"], ticket.get("content_html", ""))
        editor.setPlainText(extracted_text or "")
        idx = self.tab_widget.add_ticket_tab(
            ticket,
            editor,
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self.tab_widget.setCurrentIndex(idx)
        editor.setFocus()
        self._on_editor_focused(ticket["id"])
        self._on_tabs_reordered()
        self._execute_save(ticket["id"])
        return editor

    def _get_split_diff_editors(self) -> tuple[Optional[TechPadEditor], Optional[TechPadEditor]]:
        if not self.is_split_view_active:
            return (None, None)
        return (self.secondary_tab_widget.get_current_editor(), self.tab_widget.get_current_editor())

    def _on_split_diff_active_changed(self, active: bool) -> None:
        if hasattr(self, "btn_compare_split"):
            self.btn_compare_split.blockSignals(True)
            self.btn_compare_split.setChecked(bool(active))
            self.btn_compare_split.blockSignals(False)

    def toggle_split_diff(self) -> bool:
        """Toggles Split-View Diff (Compare) mode between secondary (left) and primary (right) panes."""
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).split_diff_enabled:
            if hasattr(self, "btn_compare_split"):
                self.btn_compare_split.setChecked(False)
            return False
        if self.is_m365_workspace or self.is_history_search_page or self.is_company_directory_page:
            return False
        if self.split_diff_controller.is_active:
            self.split_diff_controller.deactivate()
            return False
        if not self.is_split_view_active:
            total_tabs = self.tab_widget.count() + self.secondary_tab_widget.count()
            if total_tabs < 2:
                self.status_bar.showMessage("Open Split View (◫) with 2 tickets to compare.", 3000)
                if hasattr(self, "btn_compare_split"):
                    self.btn_compare_split.setChecked(False)
                return False
            self.open_split_view()
        return self.split_diff_controller.activate()

    def create_new_tab(self) -> None:
        """Creates a new ticket scratchpad and opens it in a new tab."""
        prefix = self.session_service.get_setting("ticket_prefix", "INC-")
        active = self.scratchpad_service.get_active_tickets()
        ticket = self.scratchpad_service.create_ticket(ticket_number=f"{prefix}{len(active) + 101}")
        editor = self._create_editor(ticket["id"], "")
        idx = self.tab_widget.add_ticket_tab(
            ticket,
            editor,
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self.tab_widget.setCurrentIndex(idx)
        editor.setFocus()
        self._on_editor_focused(ticket["id"])
        self.set_save_status("Saved", is_saved=True)
        self._on_tabs_reordered()

    def _create_new_secondary_tab(self) -> None:
        """Creates a new ticket scratchpad and opens it in the secondary (split) tab pane."""
        prefix = self.session_service.get_setting("ticket_prefix", "INC-")
        active = self.scratchpad_service.get_active_tickets()
        ticket = self.scratchpad_service.create_ticket(ticket_number=f"{prefix}{len(active) + 101}")
        editor = self._create_editor(ticket["id"], "")
        idx = self.secondary_tab_widget.add_ticket_tab(
            ticket,
            editor,
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self.secondary_tab_widget.setCurrentIndex(idx)
        editor.setFocus()
        self._on_editor_focused(ticket["id"])
        self.set_save_status("Saved", is_saved=True)
        self._on_tabs_reordered()

    def _on_editor_modified(self, scratchpad_id: int) -> None:
        """Triggered whenever typing occurs in an editor."""
        editor, _, _ = self._find_editor_by_id(scratchpad_id)
        if editor is not None and (
            not getattr(editor, "_content_loaded", True)
            or getattr(editor, "_loading_content", False)
        ):
            return
        self._dirty_scratchpad_ids.add(scratchpad_id)
        self._note_revisions[scratchpad_id] = self._note_revisions.get(scratchpad_id, 0) + 1
        self.set_save_status("Saving...", is_saved=False)
        active = self._get_active_editor()
        if active and active.scratchpad_id == scratchpad_id:
            self._schedule_telemetry_update(active)
            self._sync_decorative_animations(False)
            self._schedule_similar_tickets_refresh()
        if getattr(self, "_detached_window", None) is not None:
            det_active = self._detached_window.get_active_editor()
            if det_active is not None and det_active.scratchpad_id == scratchpad_id:
                self._detached_window._schedule_telemetry_update(det_active)
        debouncer = self._debounce_timers.get(scratchpad_id)
        if debouncer:
            char_count = (
                editor.document().characterCount()
                if (editor is not None and editor.document() is not None)
                else 0
            )
            adaptive_ms = compute_autosave_debounce_ms(char_count, base_ms=debouncer.delay_ms)
            debouncer.trigger(delay_ms=adaptive_ms)

    def _execute_save(self, scratchpad_id: int) -> None:
        """Saves editor content and synchronizes images with SQLite across primary and secondary panes."""
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if editor is not None and not getattr(editor, "_content_loaded", True):
            # Hard zero-data-loss guard: never overwrite DB with an unloaded lazy stub
            if timer := self._debounce_timers.get(scratchpad_id):
                timer.cancel()
            self._dirty_scratchpad_ids.discard(scratchpad_id)
            return
        try:
            if editor is None:
                if scratchpad_id in self._dirty_scratchpad_ids:
                    raise RuntimeError("Dirty ticket editor unavailable; recover editor and Retry (Ctrl+S)")
                return
            if timer := self._debounce_timers.get(scratchpad_id):
                timer.cancel()
            revision = self._note_revisions.get(scratchpad_id, 0)
            pending_edits = dict(getattr(editor, "in_memory_image_edits", {}) or {})
            receipt = self.scratchpad_service.save_content(
                scratchpad_id=scratchpad_id,
                content_html=editor.toHtml(),
                in_memory_images=dict(editor.in_memory_images),
                expected_revision=revision,
                in_memory_image_edits=pending_edits or None,
            )
            if (receipt.status != "saved" or receipt.ticket_id != scratchpad_id
                    or receipt.attempted_revision != revision or receipt.persisted_revision != revision
                    or self._note_revisions.get(scratchpad_id, 0) != revision):
                raise RuntimeError("Save did not acknowledge current editor revision")
        except Exception:
            self._dirty_scratchpad_ids.add(scratchpad_id)
            self.set_save_status("Save Failed", is_saved=False)
            self.status_bar.showMessage("Save Failed — unsaved changes retained. Retry with Ctrl+S.", 10000)
            raise
        editor.in_memory_images.clear()
        if hasattr(editor, "in_memory_image_edits"):
            editor.in_memory_image_edits.clear()
        self._dirty_scratchpad_ids.discard(scratchpad_id)

        # Check if any other saves are pending or dirty
        any_dirty = bool(self._dirty_scratchpad_ids)
        any_timer_active = any(d.is_active() for d in self._debounce_timers.values())
        if not any_dirty and not any_timer_active:
            self.set_save_status("Saved", is_saved=True)
        elif any_dirty and not any_timer_active:
            self.set_save_status("Save Failed", is_saved=False)

        active = self._get_underlying_tab_editor()
        if active and active.scratchpad_id == scratchpad_id:
            self._update_related_history_pill(active)
        if getattr(self, "embedding_indexer", None) is not None:
            self.embedding_indexer.schedule_index()

    def flush_all_saves(self) -> bool:
        """Forces all debounced saves and dirty tickets to execute immediately."""
        pending = {sid for sid, timer in self._debounce_timers.items() if timer.is_active()}
        pending.update(self._dirty_scratchpad_ids)
        all_ok = True
        for sid in sorted(pending):
            if timer := self._debounce_timers.get(sid):
                timer.cancel()
            try:
                self._execute_save(sid)
            except Exception:
                all_ok = False
        if self._dirty_scratchpad_ids or not all_ok:
            self.set_save_status("Save Failed", is_saved=False)
            return False
        self.set_save_status("Saved", is_saved=True)
        return True

    def set_save_status(self, text: str, is_saved: bool = True) -> None:
        """Updates the status bar indicator with a glowing pill badge."""
        if is_saved and self._dirty_scratchpad_ids:
            is_saved = False
            text = "Saving..." if any(t.is_active() for t in self._debounce_timers.values()) else "Save Failed"
        apply_save_status_pill_style(self.lbl_save_status, text, is_saved=is_saved, pulse=True)
        if getattr(self, "_detached_window", None) is not None:
            self._detached_window.set_save_status(text, is_saved=is_saved)

    def _on_stopwatch_time_updated(self, scratchpad_id: int, elapsed_seconds: int) -> None:
        """Persists stopwatch elapsed seconds and updates the active tab's running minutes display."""
        self.scratchpad_service.update_elapsed_time(scratchpad_id, elapsed_seconds)

        # Update tab title with running minutes tag (e.g. '#4092 (14m) — ACME')
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if editor and tw:
            ticket = self.scratchpad_service.get_ticket(scratchpad_id)
            if ticket:
                tw.update_tab_title(
                    index=idx,
                    ticket_number=ticket.get("ticket_number", ""),
                    client_name=ticket.get("client_name", ""),
                    title=ticket.get("title", ""),
                    elapsed_seconds=elapsed_seconds,
                )

    def _on_checklist_stats_changed(self, scratchpad_id: int, completed: int, total: int) -> None:
        """Updates the tab badge and tooltip whenever checklist items are added, removed, or toggled."""
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if editor and tw:
            ticket = self.scratchpad_service.get_ticket(scratchpad_id)
            if ticket:
                elapsed = ticket.get("elapsed_seconds", 0) or 0
                if self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
                    elapsed = self.toolbar.stopwatch.elapsed_seconds
                elif (
                    getattr(self, "_detached_window", None) is not None
                    and self._detached_window.toolbar.stopwatch.current_scratchpad_id == scratchpad_id
                ):
                    elapsed = self._detached_window.toolbar.stopwatch.elapsed_seconds
                tw.update_tab_title(
                    index=idx,
                    ticket_number=ticket.get("ticket_number", ""),
                    client_name=ticket.get("client_name", ""),
                    title=ticket.get("title", ""),
                    elapsed_seconds=elapsed,
                    checklist_progress=(completed, total),
                )
        active = self._get_active_editor()
        if active and active.scratchpad_id == scratchpad_id:
            self._update_telemetry(active)
        if getattr(self, "_detached_window", None) is not None:
            det_active = self._detached_window.get_active_editor()
            if det_active is not None and det_active.scratchpad_id == scratchpad_id:
                self._detached_window.update_telemetry(det_active)

    def _on_editor_focused(self, scratchpad_id: int) -> None:
        """Updates active editor in toolbar, synchronizes stopwatch, and updates status info when focus enters editor."""
        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if not editor or tw not in (self.tab_widget, self.secondary_tab_widget):
            return

        if self.is_m365_workspace or self._workspace_switching:
            return

        was_stub = self.ensure_editor_loaded(editor)
        already_focused = (
            not was_stub
            and self._logical_active_scratchpad_id == scratchpad_id
            and self.toolbar._current_editor is editor
            and self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id
        )

        self._logical_active_scratchpad_id = scratchpad_id
        if self.is_history_search_page or self.is_company_directory_page:
            active_page = self.history_search_page if self.is_history_search_page else self.company_directory_page
            if getattr(active_page, "_active_editor", None) is not editor:
                self._sync_open_page_active_ticket(editor)
            page_ed = getattr(active_page, "ticket_editor", None)
            if page_ed is not None and getattr(active_page, "_active_editor", None) is not None:
                self.toolbar.set_active_editor(page_ed)
                if not already_focused:
                    self._update_telemetry(page_ed)
                self._sync_decorative_animations(getattr(page_ed, "_is_mouse_dragging", False))
                if self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
                    return
            else:
                self.toolbar.set_active_editor(editor)
                if not already_focused:
                    self._update_telemetry(editor)
                self._sync_decorative_animations(getattr(editor, "_is_mouse_dragging", False))
        else:
            self.toolbar.set_active_editor(editor)
            if not already_focused:
                self._update_telemetry(editor)
            self._sync_decorative_animations(getattr(editor, "_is_mouse_dragging", False))

        if already_focused:
            return

        restore_ticket = self._workspace_restore_ticket
        self._workspace_restore_ticket = None
        if restore_ticket == scratchpad_id and self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
            return
        ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        if ticket:
            self.lbl_active_info.setText(format_active_ticket_text(ticket))
            update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), self._is_ticket_vip(scratchpad_id))
            elapsed = ticket.get("elapsed_seconds", 0) or 0
            self.toolbar.stopwatch.load_scratchpad(
                scratchpad_id=scratchpad_id,
                elapsed_seconds=elapsed,
                auto_start=True,
            )
        self._update_related_history_pill(editor)
        self._schedule_similar_tickets_refresh()

    def _on_current_tab_changed(self, index: int) -> None:
        """Updates active editor in toolbar and synchronizes stopwatch on primary tab change."""
        self.flush_all_saves()
        self._hide_all_autocomplete_popups()
        self.m365_workspace.unbind_active_ticket()
        if not getattr(self, "_restoring_workspace", False):
            self._save_session_state()
        editor = self.tab_widget.get_editor_at(index)
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()
        prev_tab_id = getattr(self, "_last_primary_tab_id", None)
        new_tab_id = editor.scratchpad_id if editor else None
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            if prev_tab_id is not None and prev_tab_id != new_tab_id:
                self.tts_coordinator.on_tab_deactivated(prev_tab_id)
        self._last_primary_tab_id = new_tab_id
        if editor:
            self.ensure_editor_loaded(editor)
            editor.setFocus()
            fade_in_widget(editor)
            self._on_editor_focused(editor.scratchpad_id)
            self._update_telemetry(editor)
            self._sync_decorative_animations(False)
            if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
                self.tts_coordinator.on_tab_activated(editor.scratchpad_id, editor)
        else:
            self.toolbar.set_active_editor(None)
            self.lbl_active_info.setText("")
            self._update_telemetry(None)
            self.toolbar.stopwatch.pause_timer()
            if self.is_history_search_page or self.is_company_directory_page:
                self._sync_open_page_active_ticket(None)

        if getattr(self, "is_mini_hud", False):
            t_label = ""
            if editor:
                ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id)
                if ticket:
                    t_num = ticket.get("ticket_number", "")
                    client = ticket.get("client_name", "")
                    t_label = f" — #{t_num}" + (f" ({client})" if client else "")
            self.setWindowTitle(f"📌 [HUD] {APP_NAME}{t_label}")

    def _schedule_embedding_index(self) -> None:
        if getattr(self, "embedding_indexer", None) is not None:
            self.embedding_indexer.schedule_index()

    def _on_screenshot_ocr_indexed(self, scratchpad_id: int, image_name: str) -> None:
        """Schedules optional CPU embedding refresh and notifies technician after OCR indexing."""
        self._schedule_embedding_index()
        if getattr(self, "status_bar", None) is not None:
            self.status_bar.showMessage(
                "Saved screenshot OCR to FTS5 History Search (Ctrl+Shift+F & Alt+H)",
                4000,
            )

    def _resolve_popup_parent(self, target_editor: Optional[TechPadEditor] = None) -> QWidget:
        """Returns the originating top-level window (Main or Detached) so pop-ups center properly."""
        if target_editor is not None and target_editor.window() is not None:
            return target_editor.window()
        det = getattr(self, "_detached_window", None)
        if det is not None and det.isVisible() and QApplication.activeWindow() is det:
            return det
        return self

    def _edit_tab_metadata(self, tw: TechPadTabWidget, index: int) -> None:
        """Opens EditTicketDialog for a tab in either pane and refreshes tab + status readout."""
        editor = tw.get_editor_at(index)
        if not editor:
            return

        self.ensure_editor_loaded(editor)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        dlg = EditTicketDialog(
            ticket_number=ticket.get("ticket_number", ""),
            client_name=ticket.get("client_name", ""),
            title=ticket.get("title", ""),
            parent=self,
            company_id=ticket.get("company_id"),
            company_service=getattr(self, "company_service", None),
            tab_color=tw.get_tab_color(index).name(),
            note_text=editor.toPlainText(),
            ollama_client=self._build_ollama_client(),
            ticket_id=editor.scratchpad_id,
            scratchpad_service=self.scratchpad_service,
            guideit_bridge_service=self.guideit_bridge_service,
            on_open_in_guideit=lambda dom, q: self._open_in_guideit(
                target_editor=editor,
                domain_id=dom,
                search_query=q,
            ),
            on_send_to_m365=self._send_contact_email_to_m365,
            on_manage_company_contacts=self._open_company_directory_for_company,
        )
        self._last_edit_ticket_dialog = dlg
        if dlg.exec():
            data = dlg.get_data()
            if dlg.selected_tab_color:
                tw.set_tab_color(editor.scratchpad_id, dlg.selected_tab_color)
            if dlg.triage_pill_to_insert:
                editor.insert_triage_badge(dlg.triage_pill_to_insert)
            self.scratchpad_service.update_metadata(
                scratchpad_id=editor.scratchpad_id,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
                company_id=data.get("company_id"),
            )
            if hasattr(dlg, "get_contacts_data") and hasattr(self.scratchpad_service, "save_ticket_contacts"):
                self.scratchpad_service.save_ticket_contacts(
                    editor.scratchpad_id,
                    **dlg.get_contacts_data(),
                )
            if hasattr(dlg, "selected_assignments") and hasattr(self.scratchpad_service, "persist_ticket_taxonomy"):
                try:
                    self.scratchpad_service.persist_ticket_taxonomy(
                        editor.scratchpad_id,
                        dlg.selected_assignments(),
                        replace_existing=True,
                        extra_nodes=dlg.extra_selector_nodes(),
                    )
                except Exception:
                    pass
            self._sync_ticket_tag_badges(editor.scratchpad_id, tw=tw)

            if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id:
                elapsed = self.toolbar.stopwatch.elapsed_seconds
            else:
                elapsed = ticket.get("elapsed_seconds", 0) or 0

            is_vip = self._is_ticket_vip(editor.scratchpad_id)
            tw.update_tab_title(
                index=index,
                ticket_number=data["ticket_number"],
                client_name=data["client_name"],
                title=data["title"],
                elapsed_seconds=elapsed,
                is_vip_requester=is_vip,
                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
            )
            updated_ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {
                "ticket_number": data["ticket_number"],
                "client_name": data["client_name"],
                "title": data["title"],
            }
            if self._logical_active_scratchpad_id == editor.scratchpad_id or tw.currentIndex() == index:
                self.lbl_active_info.setText(format_active_ticket_text(updated_ticket))
                update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), is_vip)
            if hasattr(self, "company_directory_page"):
                self.company_directory_page.refresh_active_ticket_metadata(updated_ticket)
                if self.is_company_directory_page:
                    self.company_directory_page.refresh_list(preserve_selection=True)
            if (
                hasattr(self, "m365_workspace")
                and getattr(self.m365_workspace, "_active_editor", None) is editor
            ):
                self.m365_workspace.sync_company_from_active_ticket(updated_ticket)
            editor.refresh_spellcheck_company_context()
            if tw is self.secondary_tab_widget:
                self._on_secondary_tab_changed(index)
            else:
                self._on_current_tab_changed(index)
            if self.is_history_search_page or self.is_company_directory_page:
                self._sync_open_page_active_ticket(editor)

    def _sync_ticket_tag_badges(
        self,
        scratchpad_id: int,
        *,
        tw: Optional[TechPadTabWidget] = None,
    ) -> list[str]:
        """Refreshes saved taxonomy tag labels on tab tooltips & active ticket readout across Main & Detached."""
        labels: list[str] = []
        try:
            rows = self.scratchpad_service.get_ticket_taxonomy(scratchpad_id)
            labels = [str(r.get("label", "")).strip() for r in rows if r.get("label")]
        except Exception:
            labels = []

        target_widgets: list[TechPadTabWidget] = []
        if tw is not None:
            target_widgets.append(tw)
        else:
            target_widgets.extend([self.tab_widget, self.secondary_tab_widget])
        for widget in target_widgets:
            widget.set_tab_tag_labels(scratchpad_id, labels)

        if self._logical_active_scratchpad_id == scratchpad_id and hasattr(self, "lbl_active_info"):
            base_tip = f"Tags: {' · '.join(labels)}" if labels else ""
            self.lbl_active_info.setToolTip(base_tip)

        detached = getattr(self, "_detached_window", None)
        if detached is not None:
            detached.sync_ticket_tag_badges(scratchpad_id, labels=labels)
        return labels

    def _on_tab_double_clicked(self, index: int) -> None:
        """Opens modal dialog to edit ticket metadata."""
        self._edit_tab_metadata(self.tab_widget, index)

    def _close_current_tab(self) -> None:
        """Closes the current active tab in whichever pane currently has focus."""
        active_editor = self._get_active_editor()
        if active_editor:
            _, tw, idx = self._find_editor_by_id(active_editor.scratchpad_id)
            if tw is self.secondary_tab_widget and idx >= 0:
                self._on_secondary_tab_close_requested(idx)
                return
            elif tw is self.tab_widget and idx >= 0:
                self._on_tab_close_requested(idx)
                return

        if not self.secondary_tab_widget.isHidden() and self.secondary_tab_widget.hasFocus():
            idx = self.secondary_tab_widget.currentIndex()
            if idx >= 0:
                self._on_secondary_tab_close_requested(idx)
                return

        idx = self.tab_widget.currentIndex()
        if idx >= 0:
            self._on_tab_close_requested(idx)

    def _on_tab_close_requested(self, index: int) -> None:
        """Handles tab closure by checking user preference (prompt vs direct archive)."""
        editor = self.tab_widget.get_editor_at(index)
        if not editor:
            return

        close_pref = self.session_service.get_setting("close_tab_action", "prompt")
        if close_pref == "archive":
            self._archive_tab(index)
            return

        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_label = f"#{ticket.get('ticket_number', '')} {ticket.get('client_name', '')}"

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Close Ticket Scratchpad")
        msg_box.setText(f"How would you like to handle ticket {t_label}?")
        btn_archive = msg_box.addButton("Archive to History", QMessageBox.AcceptRole)
        btn_delete = msg_box.addButton("Delete Permanently", QMessageBox.DestructiveRole)
        btn_cancel = msg_box.addButton("Cancel", QMessageBox.RejectRole)
        msg_box.setDefaultButton(btn_archive)
        install_cyber_popup_chrome(msg_box, icon="🗂️", resizable=False)

        msg_box.exec()
        clicked = msg_box.clickedButton()

        if clicked == btn_archive:
            self._archive_tab(index)
        elif clicked == btn_delete:
            self.scratchpad_service.delete_ticket_permanently(editor.scratchpad_id)
            self._remove_tab(index, editor.scratchpad_id)
            self.history_drawer.refresh_list()

    def _switch_tab_relative(self, delta: int) -> None:
        """Switches active tab to next or previous (Ctrl+Tab / Ctrl+PageDown)."""
        active_editor = self._get_active_editor()
        tw = self.tab_widget
        if active_editor:
            _, found_tw, _ = self._find_editor_by_id(active_editor.scratchpad_id)
            if found_tw:
                tw = found_tw
        elif self.secondary_tab_widget.isVisible() and self.secondary_tab_widget.hasFocus():
            tw = self.secondary_tab_widget

        count = tw.count()
        if count > 1:
            new_idx = (tw.currentIndex() + delta) % count
            tw.setCurrentIndex(new_idx)
            editor = tw.get_current_editor()
            if editor:
                editor.setFocus()

    def _move_active_tab_relative(self, delta: int) -> None:
        """Slides / moves the active tab left or right (Ctrl+Shift+PageDown / PageUp)."""
        active_editor = self._get_active_editor()
        tw = self.tab_widget
        if active_editor:
            _, found_tw, _ = self._find_editor_by_id(active_editor.scratchpad_id)
            if found_tw:
                tw = found_tw
        elif self.secondary_tab_widget.isVisible() and self.secondary_tab_widget.hasFocus():
            tw = self.secondary_tab_widget

        current = tw.currentIndex()
        target = current + delta
        if 0 <= target < tw.count():
            tw.tabBar().moveTab(current, target)
            tw.setCurrentIndex(target)
            editor = tw.get_current_editor()
            if editor:
                editor.setFocus()
            self._on_tabs_reordered()

    def _select_tab_index(self, index: int) -> None:
        """Selects a tab by direct index (Ctrl+1..Ctrl+9) in active pane."""
        active_editor = self._get_active_editor()
        tw = self.tab_widget
        if active_editor:
            _, found_tw, _ = self._find_editor_by_id(active_editor.scratchpad_id)
            if found_tw is self.secondary_tab_widget:
                tw = self.secondary_tab_widget
        elif not self.secondary_tab_widget.isHidden() and self.secondary_tab_widget.hasFocus():
            tw = self.secondary_tab_widget

        if 0 <= index < tw.count():
            tw.setCurrentIndex(index)
            editor = tw.get_current_editor()
            if editor:
                editor.setFocus()

    def _restore_last_closed_tab(self) -> None:
        """Restores the most recently archived ticket (Ctrl+Shift+T)."""
        archived = self.scratchpad_service.get_archived_tickets(limit=1)
        if archived:
            self._on_restore_ticket(archived[0]["id"])
            self.status_bar.showMessage(f"✓ Restored ticket #{archived[0].get('ticket_number')}", 3000)
        else:
            self.status_bar.showMessage("No archived tickets available to restore", 2500)

    def _on_opacity_changed(self, value: int) -> None:
        """Updates window opacity in real time from slider (60% to 100%)."""
        clamped = max(60, min(100, value))
        self.setWindowOpacity(clamped / 100.0)

    def _export_notes_to_zip(self, parent_window: Optional[QWidget] = None) -> Optional[Path]:
        """Exports all current and history notes into a categorized ZIP archive (Downloads default)."""
        target_win = parent_window or self._resolve_popup_parent()
        target_status_bar = getattr(target_win, "status_bar", None) or self.status_bar
        return prompt_and_export_all_notes_zip(
            target_win,
            self.backup_service,
            flush_callback=self.flush_all_saves,
            status_callback=target_status_bar.showMessage,
            show_success_dialog=False,
        )

    def _format_ai_status_text(self) -> str:
        """Builds a concise status/queue summary for the Settings dialog Local AI panel."""
        avail = self.ai_bridge.last_available if hasattr(self, "ai_bridge") else None
        if avail is True:
            conn_label = "Online"
        elif avail is False:
            conn_label = "Offline"
        else:
            conn_label = "Idle"
        pending = self.embedding_indexer.pending_count() if getattr(self, "embedding_indexer", None) else 0
        paused = (
            " (Paused)"
            if getattr(self, "embedding_indexer", None) and self.embedding_indexer.is_paused
            else ""
        )
        return f"Status: {conn_label}{paused} • Pending embeddings: {pending}"

    def _apply_ai_settings(self, new_settings: dict[str, str]) -> None:
        """Applies updated Local AI VRAM profile and indexing pause state cleanly."""
        if getattr(self, "ai_bridge", None) is None:
            return
        profile = new_settings.get("ai_vram_profile", PROFILE_GPU16K_CPU_EMBED)
        host = new_settings.get("ollama_base_url", "http://127.0.0.1:11434")
        paused = new_settings.get("ai_indexing_paused", "false").strip().lower() == "true"
        self.ai_bridge.reconfigure(OllamaRuntimeConfig.from_profile(profile, host=host))
        if getattr(self, "embedding_indexer", None) is not None:
            self.embedding_indexer.set_paused(paused)
            if not paused:
                self.embedding_indexer.sync_config()

    def _hide_all_autocomplete_popups(self) -> None:
        """Dismisses any open auto-completion popups across Main and Detached windows."""
        for ed in self.findChildren(TechPadEditor):
            ed.hide_autocomplete_popup()
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "_hide_all_autocomplete_popups"):
            det._hide_all_autocomplete_popups()

    def _wire_editor_autocomplete(self, editor: TechPadEditor) -> None:
        """Binds autocomplete, spell-check, context providers, and dictionary/ignore signals."""
        editor.apply_autocomplete_config(getattr(self, "_autocomplete_config", AutocompleteConfig()))
        editor.set_completion_context_provider(
            lambda ed=editor: self._get_completion_context_for_editor(ed)
        )
        editor.set_spellcheck_company_provider(
            lambda ed=editor: self._extract_spellcheck_company_words(ed.scratchpad_id)
        )
        editor.apply_spellcheck_config(getattr(self, "_spellcheck_config", SpellCheckConfig()))
        if not editor.property("_ac_dict_wired"):
            editor.setProperty("_ac_dict_wired", True)
            editor.add_custom_dictionary_requested.connect(self._on_add_custom_dictionary_term)
        if not editor.property("_sc_ignore_wired"):
            editor.setProperty("_sc_ignore_wired", True)
            editor.spellcheck_word_ignored.connect(self._on_spellcheck_word_ignored)

    def _extract_spellcheck_company_words(self, scratchpad_id: int) -> list[str]:
        """Collects linked company & contact names for spell-check whitelisting without SQL."""
        if self.scratchpad_service is None or not scratchpad_id:
            return []
        ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        if not ticket:
            return []
        client_name = str(ticket.get("client_name") or "").strip()
        company = None
        company_contacts = ()
        if getattr(self, "company_service", None) is not None and client_name:
            company = self.company_service.get_company_by_name(client_name)
            if isinstance(company, dict) and company.get("company_id"):
                try:
                    company_contacts = self.company_service.list_company_contacts(
                        str(company["company_id"])
                    )
                except Exception:
                    company_contacts = ()
        bundle = None
        if hasattr(self.scratchpad_service, "get_ticket_contacts_bundle"):
            try:
                bundle = self.scratchpad_service.get_ticket_contacts_bundle(scratchpad_id)
            except Exception:
                bundle = None
        return collect_company_contact_terms(
            ticket=ticket,
            company=company,
            company_contacts=company_contacts,
            contacts_bundle=bundle,
        )

    def get_spellcheck_config(self) -> SpellCheckConfig:
        return getattr(self, "_spellcheck_config", SpellCheckConfig())

    def apply_spellcheck_config(self, config: SpellCheckConfig) -> None:
        """Broadcasts SpellCheckConfig live to all editors in Main and Detached windows."""
        sanitized = sanitize_spellcheck_config(config)
        self._spellcheck_config = sanitized
        for ed in self.findChildren(TechPadEditor):
            ed.apply_spellcheck_config(sanitized)
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "apply_spellcheck_config"):
            det.apply_spellcheck_config(sanitized)

    def _refresh_all_editors_spellcheck(self, *, invalidate_company_cache: bool = False) -> None:
        """Re-evaluates visible spell-check underlines across Main and Detached windows."""
        for ed in self.findChildren(TechPadEditor):
            if invalidate_company_cache:
                ed.refresh_spellcheck_company_context()
            elif ed.get_spellcheck_config().enabled:
                ed.run_spellcheck_now()
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "refresh_all_editors_spellcheck"):
            det.refresh_all_editors_spellcheck(invalidate_company_cache=invalidate_company_cache)

    def _on_spellcheck_word_ignored(self, word: str) -> None:
        """Clears session-ignored word underlines across all open Main and Detached editors."""
        self._refresh_all_editors_spellcheck(invalidate_company_cache=False)
        msg = f'Ignored "{word}" for this session'
        sender_ed = self.sender() if isinstance(self.sender(), TechPadEditor) else None
        det = getattr(self, "_detached_window", None)
        if sender_ed is not None and det is not None and sender_ed.window() is det:
            det.status_bar.showMessage(msg, 3000)
        else:
            self.status_bar.showMessage(msg, 3000)

    def _extract_company_words_for_ticket(self, scratchpad_id: int) -> list[str]:
        """Collects linked company directory name, domains, contacts, and notes via CompanyService."""
        if self.scratchpad_service is None:
            return []
        ticket = self.scratchpad_service.get_ticket(scratchpad_id)
        if not ticket:
            return []
        client_name = str(ticket.get("client_name") or "").strip()
        if not client_name:
            return []
        words: list[str] = [client_name]
        words.extend(tokenize_document_words(client_name, min_len=2))
        if getattr(self, "company_service", None) is None:
            return words
        company = self.company_service.get_company_by_name(client_name)
        if not isinstance(company, dict):
            return words
        for field in (
            "display_name",
            "shortcode",
            "primary_domain",
            "onmicrosoft_domain",
            "contact_name",
            "contact_email",
        ):
            val = str(company.get(field) or "").strip()
            if val:
                words.append(val)
        notes = str(company.get("notes") or "")
        if notes:
            words.extend(tokenize_document_words(notes, min_len=3))
        metadata = company.get("metadata")
        if isinstance(metadata, dict):
            for meta_key in (
                "vip_users",
                "authorized_approvers",
                "onprem_servers",
                "vpn_info",
                "ninja_org",
                "firewall_isp",
                "backup_platform",
                "contact_name",
                "contact_email",
            ):
                m_val = str(metadata.get(meta_key) or "").strip()
                if m_val:
                    words.extend(tokenize_document_words(m_val, min_len=3))
        return words

    def _get_completion_context_for_editor(self, editor: TechPadEditor) -> tuple[list[str], list[str]]:
        """Returns (open_tab_words, company_words) for editor without executing raw SQL."""
        open_tab_words: list[str] = []
        tab_widgets = [self.tab_widget, self.secondary_tab_widget]
        det = getattr(self, "_detached_window", None)
        if det is not None:
            tab_widgets.extend([det.tab_widget, det.secondary_tab_widget])
        seen_ids: set[int] = {editor.scratchpad_id}
        for tw in tab_widgets:
            for i in range(tw.count()):
                other = tw.get_editor_at(i)
                if other is None or other is editor or other.scratchpad_id in seen_ids:
                    continue
                seen_ids.add(other.scratchpad_id)
                open_tab_words.extend(other.get_cached_ticket_words())

        company_words = self._extract_company_words_for_ticket(editor.scratchpad_id)
        return (open_tab_words, company_words)

    def get_notepadpp_features_config(self) -> NotepadPPFeaturesConfig:
        return getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())

    def apply_notepadpp_features_config(self, config: NotepadPPFeaturesConfig) -> None:
        """Broadcasts all 10 Notepad++ feature toggles live across Main and Detached windows."""
        sanitized = sanitize_notepadpp_features_config(config)
        self._notepadpp_features_config = sanitized
        self._editor_power_ops_config = EditorPowerOpsConfig(
            show_line_numbers=sanitized.show_line_numbers,
            smart_highlight_enabled=sanitized.smart_highlight_enabled,
            auto_wrap_pairs_enabled=sanitized.auto_wrap_pairs_enabled,
        )
        if hasattr(self, "_autocomplete_config"):
            self._autocomplete_config = _dc_replace(
                self._autocomplete_config,
                enabled=sanitized.autocomplete_enabled,
            )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_notepadpp_features_config(sanitized)
        if not sanitized.split_diff_enabled:
            if hasattr(self, "split_diff_controller") and self.split_diff_controller.is_active:
                self.split_diff_controller.deactivate()
            if hasattr(self, "btn_compare_split"):
                self.btn_compare_split.blockSignals(True)
                self.btn_compare_split.setChecked(False)
                self.btn_compare_split.blockSignals(False)
            if hasattr(self, "toolbar"):
                self.toolbar.set_compare_split_visible(False)
        self._update_module_status_bar_buttons()
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "apply_notepadpp_features_config"):
            det.apply_notepadpp_features_config(sanitized)

    def apply_editor_power_ops_config(self, config: EditorPowerOpsConfig) -> None:
        """Broadcasts EditorPowerOpsConfig live to all editors in Main and Detached windows."""
        sanitized = sanitize_editor_power_ops_config(config)
        self._editor_power_ops_config = sanitized
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                show_line_numbers=sanitized.show_line_numbers,
                smart_highlight_enabled=sanitized.smart_highlight_enabled,
                auto_wrap_pairs_enabled=sanitized.auto_wrap_pairs_enabled,
            )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_editor_power_ops_config(sanitized)
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "apply_editor_power_ops_config"):
            det.apply_editor_power_ops_config(sanitized)

    def apply_autocomplete_config(self, config: AutocompleteConfig) -> None:
        """Broadcasts AutocompleteConfig live to all editors in Main and Detached windows."""
        sanitized = sanitize_autocomplete_config(config)
        self._autocomplete_config = sanitized
        if hasattr(self, "_notepadpp_features_config"):
            self._notepadpp_features_config = _dc_replace(
                self._notepadpp_features_config,
                autocomplete_enabled=sanitized.enabled,
            )
        for ed in self.findChildren(TechPadEditor):
            ed.apply_autocomplete_config(sanitized)
        det = getattr(self, "_detached_window", None)
        if det is not None and hasattr(det, "apply_autocomplete_config"):
            det.apply_autocomplete_config(sanitized)

    def _on_add_custom_dictionary_term(self, term: str) -> None:
        """Persists a right-clicked selection to the Custom Dictionary and broadcasts live."""
        sender_ed = self.sender() if isinstance(self.sender(), TechPadEditor) else None
        if self.settings_service is not None:
            updated_cfg, status = self.settings_service.add_custom_dictionary_term(term)
        else:
            current = getattr(self, "_autocomplete_config", AutocompleteConfig())
            updated_raw, status = append_to_custom_dictionary(current.custom_dictionary_raw, term)
            if status != "added":
                return
            updated_cfg = sanitize_autocomplete_config(
                _dc_replace(current, custom_dictionary_raw=updated_raw)
            )
            if self.session_service is not None:
                self.session_service.save_settings(autocomplete_config_to_settings(updated_cfg))

        if status == "added":
            self.apply_autocomplete_config(updated_cfg)
            msg = f'Added "{term}" to Custom Dictionary'
            det = getattr(self, "_detached_window", None)
            if sender_ed is not None and det is not None and sender_ed.window() is det:
                det.status_bar.showMessage(msg, 3500)
            else:
                self.status_bar.showMessage(msg, 3500)
        elif status == "limit_reached":
            self.status_bar.showMessage("Custom Dictionary entry limit reached (500 entries).", 3500)

    def _on_setting_changed(self, key: str, value: str) -> None:
        """Handles live setting updates pushed through SettingsService."""
        if key in SettingsService.VISUAL_EFFECTS_KEYS:
            if self.settings_service is not None:
                new_cfg = self.settings_service.get_visual_effects_config()
                if (
                    new_cfg == getattr(self, "_visual_effects_config", None)
                    and getattr(self, "_applied_theme_mode", None) == new_cfg.theme_mode
                ):
                    return
                self.apply_theme_and_effects(new_cfg)
            elif key == SettingsService.IRIDESCENT_FX_KEY:
                enabled = str(value).strip().lower() in ("true", "1", "yes")
                self.apply_iridescent_fx_setting(enabled)
            elif key == SettingsService.KAOMOJI_COLOR_MODE_KEY:
                self.apply_kaomoji_color_mode_setting(value)
        elif key in SettingsService.NOTEPADPP_FEATURE_KEYS:
            if self.settings_service is not None:
                if key == SettingsService.AUTOCOMPLETE_ENABLED_KEY:
                    new_ac = self.settings_service.get_autocomplete_config()
                    if new_ac != getattr(self, "_autocomplete_config", None):
                        self.apply_autocomplete_config(new_ac)
                new_npp = self.settings_service.get_notepadpp_features_config()
                if new_npp != getattr(self, "_notepadpp_features_config", None):
                    self.apply_notepadpp_features_config(new_npp)
        elif key in SettingsService.AUTOCOMPLETE_KEYS:
            if self.settings_service is not None:
                new_ac = self.settings_service.get_autocomplete_config()
                if new_ac != getattr(self, "_autocomplete_config", None):
                    self.apply_autocomplete_config(new_ac)
        elif key in SettingsService.EDITOR_POWER_OPS_KEYS:
            if self.settings_service is not None:
                new_po = self.settings_service.get_editor_power_ops_config()
                if new_po != getattr(self, "_editor_power_ops_config", None):
                    self.apply_editor_power_ops_config(new_po)
        elif key in SettingsService.SPELLCHECK_KEYS:
            if self.settings_service is not None:
                new_sc = self.settings_service.get_spellcheck_config()
                if new_sc != getattr(self, "_spellcheck_config", None):
                    self.apply_spellcheck_config(new_sc)
        elif key == SettingsService.GLASS_CONTEXT_MENU_KEY:
            enabled = str(value).strip().lower() in ("true", "1", "yes")
            self.apply_glass_context_menu_setting(enabled)

    def get_visual_effects_config(self) -> VisualEffectsConfig:
        """Returns the active VisualEffectsConfig for Main and Detached windows."""
        return getattr(self, "_visual_effects_config", VisualEffectsConfig())

    def apply_theme_and_effects(self, config: VisualEffectsConfig) -> None:
        """Broadcasts theme stylesheet and VisualEffectsConfig live across Main, Detached, Mini-HUD, and open dialogs."""
        if getattr(self, "_applying_theme_and_effects", False):
            return
        self._applying_theme_and_effects = True
        try:
            from src.ui.components.window_chrome import apply_status_bar_pills_theme
            from src.ui.styles.theme_qss import build_app_stylesheet

            sanitized = sanitize_visual_effects_config(config)
            prev_applied_theme = getattr(self, "_applied_theme_mode", None)
            theme_changed = prev_applied_theme != sanitized.theme_mode

            self._visual_effects_config = sanitized
            self._theme_mode = sanitized.theme_mode
            self._iridescent_fx_enabled = bool(
                sanitized.iridescent_caret_enabled or sanitized.iridescent_scrollbars_enabled
            )
            self._kaomoji_color_mode = sanitized.kaomoji_color_mode
            set_global_visual_effects_config(sanitized)

            app = QApplication.instance()
            need_app_qss = (
                app is not None
                and bool(app.styleSheet())
                and app.property("_tnotes_theme_mode") != sanitized.theme_mode
            )
            need_self_qss = theme_changed or not self.styleSheet()
            if need_app_qss or need_self_qss:
                qss = build_app_stylesheet(sanitized.theme_mode)
                if need_app_qss and app is not None:
                    app.setStyleSheet(qss)
                    app.setProperty("_tnotes_theme_mode", sanitized.theme_mode)
                if need_self_qss:
                    self.setStyleSheet(qss)

            self._applied_theme_mode = sanitized.theme_mode

            apply_visual_effects_to_window(self, sanitized, apply_theme=theme_changed)

            if theme_changed and all(
                hasattr(self, attr)
                for attr in ("lbl_save_status", "lbl_telemetry", "btn_related_history", "lbl_active_info")
            ):
                apply_status_bar_pills_theme(
                    self.lbl_save_status,
                    self.lbl_telemetry,
                    self.btn_related_history,
                    self.lbl_active_info,
                    sanitized.theme_mode,
                )

            if theme_changed and hasattr(self, "split_diff_bar") and self.split_diff_bar is not None:
                self.split_diff_bar.apply_theme(sanitized.theme_mode)

            if getattr(self, "_detached_window", None) is not None:
                self._detached_window.apply_theme_and_effects(sanitized)

            # Update any open top-level dialogs (e.g., Preferences, Quick-Tools, Image Editor)
            if app is not None:
                for top in app.topLevelWidgets():
                    if top is self or top is getattr(self, "_detached_window", None):
                        continue
                    if isinstance(top, QDialog):
                        if hasattr(top, "apply_visual_effects"):
                            top.apply_visual_effects(sanitized)
                        elif theme_changed and hasattr(top, "apply_theme"):
                            top.apply_theme(sanitized.theme_mode)
                        if theme_changed:
                            chrome = getattr(top, "_cyber_popup_chrome", None)
                            if chrome is not None and hasattr(chrome, "apply_theme"):
                                chrome.apply_theme(sanitized.theme_mode)
        finally:
            self._applying_theme_and_effects = False

    def apply_visual_effects(self, config: VisualEffectsConfig) -> None:
        """Broadcasts VisualEffectsConfig live to Main (single + Split + HUD) and Detached windows."""
        self.apply_theme_and_effects(config)

    def get_kaomoji_color_mode(self) -> str:
        """Returns the active persisted Kaomoji color mode ('semantic' or 'gradient')."""
        if self.settings_service is not None:
            return self.settings_service.get_kaomoji_color_mode()
        return normalize_kaomoji_color_mode(getattr(self, "_kaomoji_color_mode", KAOMOJI_COLOR_MODE_SEMANTIC))

    def apply_kaomoji_color_mode_setting(self, mode: str) -> None:
        """Applies Kaomoji color mode preference across Main and Detached windows."""
        normalized = normalize_kaomoji_color_mode(mode)
        self._kaomoji_color_mode = normalized
        curr_cfg = getattr(self, "_visual_effects_config", VisualEffectsConfig())
        self.apply_visual_effects(_dc_replace(curr_cfg, kaomoji_color_mode=normalized))

    def apply_iridescent_fx_setting(self, enabled: bool) -> None:
        """Applies iridescent caret, sparks & scrollbar preference across Main and Detached windows."""
        flag = bool(enabled)
        curr_cfg = getattr(self, "_visual_effects_config", VisualEffectsConfig())
        self.apply_visual_effects(
            _dc_replace(
                curr_cfg,
                iridescent_caret_enabled=flag,
                typing_sparks_enabled=flag,
                iridescent_scrollbars_enabled=flag,
            )
        )

    def apply_glass_context_menu_setting(self, enabled: bool) -> None:
        """Applies animated translucent glass context menu preference across Main and Detached windows."""
        self._glass_context_menu_enabled = bool(enabled)
        set_global_glass_menu_enabled(self._glass_context_menu_enabled)
        apply_glass_popups_to_window(self)
        if getattr(self, "_detached_window", None) is not None:
            self._detached_window.apply_glass_context_menu_setting(self._glass_context_menu_enabled)

    def _open_settings_dialog(self) -> None:
        """Opens preferences dialog and applies updated settings."""
        current_settings = (
            self.settings_service.get_all_settings()
            if self.settings_service is not None
            else self.session_service.get_settings()
        )
        dlg = SettingsDialog(
            current_settings,
            parent=self._resolve_popup_parent(),
            autostart_service=self.autostart_service,
            backup_service=self.backup_service,
            ai_status_text=self._format_ai_status_text(),
            guideit_bridge_service=self.guideit_bridge_service,
        )
        if dlg.exec():
            new_settings = dlg.get_settings()
            new_fx_cfg = dlg.get_visual_effects_config()
            if self.settings_service is not None:
                self.settings_service.save_settings(new_settings)
            else:
                self.session_service.save_settings(new_settings)
                if SettingsService.GLASS_CONTEXT_MENU_KEY in new_settings:
                    self.apply_glass_context_menu_setting(
                        new_settings[SettingsService.GLASS_CONTEXT_MENU_KEY].strip().lower() in ("true", "1", "yes")
                    )
            self._reload_guideit_bridge_views()
            self.apply_theme_and_effects(new_fx_cfg)
            self.apply_autocomplete_config(dlg.get_autocomplete_config())
            self.apply_editor_power_ops_config(dlg.get_editor_power_ops_config())
            self.apply_notepadpp_features_config(dlg.get_notepadpp_features_config())
            self.apply_spellcheck_config(dlg.get_spellcheck_config())
            if "window_opacity" in new_settings:
                val = int(new_settings["window_opacity"])
                self.setWindowOpacity(val / 100.0)
                self.toolbar.set_opacity_value(val)
                det = getattr(self, "_detached_window", None)
                if det is not None:
                    det.setWindowOpacity(val / 100.0)
                    det.toolbar.set_opacity_value(val)
            if "auto_save_delay_ms" in new_settings:
                new_delay = int(new_settings["auto_save_delay_ms"])
                for debouncer in self._debounce_timers.values():
                    debouncer.delay_ms = new_delay
            self._apply_ai_settings(new_settings)
            self.status_bar.showMessage("✓ Preferences saved", 3000)

    def _remove_tab(self, index: int, scratchpad_id: int) -> None:
        if self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
            self.toolbar.stopwatch.pause_timer()

        if scratchpad_id in self._debounce_timers:
            self._debounce_timers[scratchpad_id].cancel()
            del self._debounce_timers[scratchpad_id]

        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            self.tts_coordinator.stop(scratchpad_id, self.tab_widget.get_editor_at(index))

        self.placement_manager.remove_ticket(scratchpad_id)
        self.tab_widget.removeTab(index)

        # Update remaining tab orders
        self._on_tabs_reordered()

        # If all tabs are closed, create a fresh scratchpad
        if self.tab_widget.count() == 0:
            self.create_new_tab()

    def _on_tabs_reordered(self) -> None:
        """Persists new tab order after drag and drop across primary and secondary panes."""
        orders = []
        order_idx = 0
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                editor = tw.get_editor_at(i)
                if editor:
                    orders.append((editor.scratchpad_id, order_idx))
                    order_idx += 1
        if orders:
            self.scratchpad_service.update_tab_orders(orders)
        self._save_session_state()

    def _on_restore_ticket(self, scratchpad_id: int) -> None:
        """Restores an archived ticket as an active tab in the primary pane."""
        # Check if already open in primary or secondary
        ed, tw, idx = self._find_editor_by_id(scratchpad_id)
        if tw and idx >= 0:
            if tw is self.secondary_tab_widget and self.secondary_tab_widget.isHidden():
                self.open_split_view(target_scratchpad_id=scratchpad_id)
            else:
                tw.setCurrentIndex(idx)
                if ed:
                    ed.setFocus()
            return

        ticket = self.scratchpad_service.restore_ticket(scratchpad_id)
        if ticket:
            editor = self._create_editor(ticket["id"], ticket.get("content_html", ""))
            idx = self.tab_widget.add_ticket_tab(
                ticket,
                editor,
                is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
            )
            self.tab_widget.setCurrentIndex(idx)
            editor.setFocus()
            self._on_tabs_reordered()
            self.history_drawer.refresh_list()
            self._update_related_history_pill(editor)
            self._schedule_similar_tickets_refresh()

    def _on_history_split_restore(self, scratchpad_id: int) -> None:
        """Restores an archived ticket directly into the secondary pane in Split View."""
        self.open_split_view(target_scratchpad_id=scratchpad_id)
        self.history_drawer.refresh_list()

    def _on_delete_ticket(self, scratchpad_id: int) -> None:
        """Permanently deletes a ticket from history."""
        self.scratchpad_service.delete_ticket_permanently(scratchpad_id)
        self.history_drawer.refresh_list()

    def _on_insert_image_file(self, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Prompts for an image file and inserts it into current focused editor."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Screenshot or Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if file_path:
            with open(file_path, "rb") as f:
                data = f.read()
            editor.insert_embedded_image(data)

    def _refresh_template_menus(self) -> None:
        """Refreshes the template dropdown menus with current built-in and custom templates."""
        custom_templates = []
        builtin_templates = None
        if hasattr(self, "scratchpad_service") and self.scratchpad_service:
            custom_templates = self.scratchpad_service.get_custom_templates()
            builtin_templates = self.scratchpad_service.get_builtin_templates()
        if hasattr(self, "toolbar") and self.toolbar:
            self.toolbar.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
        if hasattr(self, "m365_workspace") and hasattr(self.m365_workspace, "update_templates_menu"):
            self.m365_workspace.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
        if hasattr(self, "history_search_page") and hasattr(self.history_search_page, "update_templates_menu"):
            self.history_search_page.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
        if hasattr(self, "company_directory_page") and hasattr(self.company_directory_page, "update_templates_menu"):
            self.company_directory_page.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
        if getattr(self, "_detached_window", None) is not None:
            self._detached_window.toolbar.update_templates_menu(custom_templates, builtin_templates=builtin_templates)
            if getattr(self._detached_window, "m365_workspace", None) is not None:
                self._detached_window.m365_workspace.update_templates_menu(
                    custom_templates,
                    builtin_templates=builtin_templates,
                )
            if getattr(self._detached_window, "history_search_page", None) is not None:
                self._detached_window.history_search_page.update_templates_menu(
                    custom_templates,
                    builtin_templates=builtin_templates,
                )
            if getattr(self._detached_window, "company_directory_page", None) is not None:
                self._detached_window.company_directory_page.update_templates_menu(
                    custom_templates,
                    builtin_templates=builtin_templates,
                )

    def _on_edit_template(self, template_ref: dict) -> None:
        """Opens Template Manager preselected on the requested built-in or custom template."""
        if not isinstance(template_ref, dict):
            self._on_add_new_template()
            return
        if template_ref.get("is_builtin") and template_ref.get("builtin_key"):
            self._on_add_new_template(initial_builtin_key=str(template_ref["builtin_key"]))
        elif template_ref.get("template_id") is not None:
            self._on_add_new_template(initial_template_id=int(template_ref["template_id"]))
        else:
            self._on_add_new_template()

    def _on_add_new_template(
        self,
        *,
        initial_template_id: Optional[int] = None,
        initial_builtin_key: Optional[str] = None,
    ) -> None:
        """Opens dialog to manage (create, modify, reset, delete) built-in and custom templates."""
        dialog = AddTemplateDialog(
            self._resolve_popup_parent(),
            image_service=self.image_service,
            scratchpad_service=self.scratchpad_service,
            initial_template_id=initial_template_id,
            initial_builtin_key=initial_builtin_key,
        )
        if dialog.exec() == QDialog.Accepted:
            title, content_html = dialog.get_template_data()
            mode = dialog.get_action_mode()
            if not dialog.was_saved_internally():
                try:
                    if mode == "update_builtin" and dialog.get_target_builtin_key():
                        self.scratchpad_service.save_builtin_template_override(
                            dialog.get_target_builtin_key(),
                            title,
                            content_html,
                        )
                    elif mode == "update" and dialog.get_target_template_id() is not None:
                        self.scratchpad_service.update_custom_template(dialog.get_target_template_id(), title, content_html)
                    elif mode not in ("delete", "reset_builtin"):
                        self.scratchpad_service.add_custom_template(title, content_html)
                except Exception as e:
                    QMessageBox.warning(self, "Error Saving Template", f"Failed to save template: {e}")
                    return

            self._refresh_template_menus()
            if mode == "update_builtin":
                self.status_bar.showMessage(f"✓ Updated built-in template '{title}'", 3500)
            elif mode == "reset_builtin":
                self.status_bar.showMessage("✓ Reset built-in template to default", 3500)
            elif mode == "update":
                self.status_bar.showMessage(f"✓ Updated template '{title}'", 3500)
            elif mode == "delete":
                self.status_bar.showMessage(f"✓ Deleted template", 3500)
            else:
                self.status_bar.showMessage(f"✓ Saved template '{title}'", 3500)
        elif dialog.was_modified():
            self._refresh_template_menus()
            self.status_bar.showMessage("✓ Templates updated", 3500)

    def _on_skeleton_selected(self, skeleton_name: str, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Inserts selected ticket template into active focused editor."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return
        html = self.scratchpad_service.get_skeleton_html(skeleton_name)
        if html:
            if hasattr(editor, "insert_template_html"):
                editor.insert_template_html(html)
            else:
                editor.textCursor().insertHtml(html)

    def _on_insert_checklist(self) -> None:
        """Inserts an interactive checklist item in the active focused editor."""
        editor = self._get_active_editor()
        if editor:
            editor.insert_checklist_item()

    def _on_insert_table(
        self,
        rows: int = 3,
        cols: int = 3,
        has_header: bool = True,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> None:
        """Inserts a dark-themed data table into the active focused editor."""
        editor = target_editor or self._get_active_editor()
        if editor is not None:
            editor.insert_table(rows, cols, has_header=has_header)
            editor.setFocus()

    def _on_copy_formatted_note(self, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Copies the entire active note with rich formatting, colors, and embedded images to clipboard."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return

        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        editor.copy_formatted_note()
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_label = f"#{ticket.get('ticket_number', '')}".strip()
        msg = f"✓ Copied formatted note ({t_label}) with rich text & images to clipboard!" if t_label != "#" else "✓ Copied formatted note with rich text & images to clipboard!"
        pulse_widget_glow(self.lbl_telemetry, "#38bdf8", 700)
        self.status_bar.showMessage(msg, 3500)

    def _on_export_note(self, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Copies clean plain text / Markdown note from active editor to clipboard for ticketing tool."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return

        # Ensure loaded and active changes are saved first
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)

        clean_text = self.scratchpad_service.export_as_plain_ticket_note(editor.scratchpad_id)
        QApplication.clipboard().setText(clean_text)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_label = f"#{ticket.get('ticket_number', '')}".strip()
        msg = f"✓ Copied clean note ({t_label}) for ticketing system to clipboard!" if t_label != "#" else "✓ Copied clean note for ticketing system to clipboard!"
        pulse_widget_glow(self.lbl_telemetry, "#38bdf8", 700)
        self.status_bar.showMessage(msg, 3500)

    def _on_export_active_ticket_file(self, *, target_editor: Optional[TechPadEditor] = None) -> None:
        r"""Exports the Active Ticket unformatted plain-text note to C:\Dev\T-Notes\T-Notes folder."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return

        # Ensure loaded and active changes are saved first
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)

        clean_text = editor.toPlainText().replace('\uFFFC', '')
        clean_text = re.sub(r'\n{3,}', '\n\n', clean_text).strip()

        try:
            file_path, filename = self.scratchpad_service.export_ticket_to_file(
                scratchpad_id=editor.scratchpad_id,
                text_content=clean_text,
            )
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
            t_label = f"#{ticket.get('ticket_number', '')}".strip()
            rel_path = f"{file_path.parent.name}/{filename}"
            msg = f"✓ Exported note ({t_label}) to T-Notes/{rel_path}" if t_label != "#" else f"✓ Exported note to T-Notes/{rel_path}"
            self.status_bar.showMessage(msg, 4000)
        except Exception as e:
            QMessageBox.warning(self, "Export Failed", f"Could not export note to file: {e}")

    def _collect_pane_scratchpad_ids(self) -> tuple[list[int], list[int]]:
        """Collects scratchpad IDs currently open in the primary and split panes."""
        primary_ids: list[int] = []
        for i in range(self.tab_widget.count()):
            ed = self.tab_widget.get_editor_at(i)
            if ed is not None:
                primary_ids.append(ed.scratchpad_id)

        split_ids: list[int] = []
        if self.secondary_tab_widget.count() > 0 and (
            getattr(self, "_user_split_view_active", False) or self.secondary_tab_widget.isVisible()
        ):
            for i in range(self.secondary_tab_widget.count()):
                ed = self.secondary_tab_widget.get_editor_at(i)
                if ed is not None:
                    split_ids.append(ed.scratchpad_id)
        return primary_ids, split_ids

    def _on_export_active_two_panes(self) -> None:
        """Exports open active tickets into 1_Active_Pane and 2_Split_Pane subfolders."""
        dest = QFileDialog.getExistingDirectory(
            self,
            "Select Folder for Active Notes (2 Pane Folders)",
            str(Path.home()),
        )
        if not dest:
            return
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()
        primary_ids, split_ids = self._collect_pane_scratchpad_ids()
        try:
            summary = self.active_export_service.export_two_pane_folders(
                Path(dest),
                primary_ids,
                split_ids,
            )
            self.status_bar.showMessage(
                f"✓ Exported {summary.primary_count} Active + {summary.split_count} Split notes to 2 pane folders",
                5000,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", f"Could not export active pane folders: {exc}")

    def _on_export_all_active_tickets(self) -> None:
        """Exports every open active ticket across both panes into one deduplicated folder."""
        dest = QFileDialog.getExistingDirectory(
            self,
            "Select Folder for All Active Tickets (Both Panes)",
            str(Path.home()),
        )
        if not dest:
            return
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()
        primary_ids, split_ids = self._collect_pane_scratchpad_ids()
        try:
            summary = self.active_export_service.export_all_active_flat(
                Path(dest),
                primary_ids,
                split_ids,
            )
            self.status_bar.showMessage(
                f"✓ Exported {summary.exported_count} open active tickets into {Path(dest).name}",
                5000,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", f"Could not export active tickets: {exc}")

    def _build_pane_export_input(self, editor: TechPadEditor) -> PaneExportInput:
        """Captures an open editor's saved state and cached images for HTML export or print."""
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_num = str(ticket.get("ticket_number") or "").strip()
        raw_title = str(ticket.get("title") or "").strip()
        if t_num and raw_title:
            display_title = f"#{t_num} — {raw_title}"
        elif t_num:
            display_title = f"#{t_num}"
        elif raw_title:
            display_title = raw_title
        else:
            display_title = f"Ticket #{editor.scratchpad_id}"

        return PaneExportInput(
            scratchpad_id=editor.scratchpad_id,
            title=display_title,
            content_html=editor.toHtml(),
            elapsed_seconds=int(ticket.get("elapsed_seconds", 0) or 0),
            in_memory_images=dict(getattr(editor, "in_memory_images", {}) or {}),
        )

    def _resolve_split_view_editors(self) -> Optional[tuple[TechPadEditor, TechPadEditor]]:
        """Returns (primary_editor, split_editor) strictly from open workspace panes when Split View is active."""
        if not self.is_split_view_active:
            return None
        primary_ed = self.tab_widget.get_current_editor()
        split_ed = self.secondary_tab_widget.get_current_editor()
        if primary_ed is None or split_ed is None:
            return None
        return primary_ed, split_ed

    DEFAULT_PRINT_MARGIN_MM: float = 1.13

    @staticmethod
    def render_print_html_to_printer(print_html: str, printer: QPrinter) -> None:
        """Renders CSS2.1 print HTML to a QPrinter via a temporary off-screen QTextDocument.

        In FullPageMode (used for exact 1.13 mm margins on native drivers that clamp
        StandardMode margins), paginates explicitly into ``fullRect - margins`` using
        Qt's screen-to-printer DPI scaling so content size matches ``QTextDocument.print_()``.
        """
        print_doc = QTextDocument()
        print_doc.setHtml(print_html)
        if not printer.fullPage():
            print_doc.print_(printer)
            return

        src_dev = print_doc.documentLayout().paintDevice()
        src_dpi_x = float(src_dev.logicalDpiX()) if src_dev is not None and src_dev.logicalDpiX() > 0 else 96.0
        src_dpi_y = float(src_dev.logicalDpiY()) if src_dev is not None and src_dev.logicalDpiY() > 0 else 96.0
        scale_x = float(printer.logicalDpiX()) / src_dpi_x
        scale_y = float(printer.logicalDpiY()) / src_dpi_y
        dpi = printer.resolution()
        full_px = printer.pageLayout().fullRectPixels(dpi)
        m_px = printer.pageLayout().marginsPixels(dpi)
        inner_w = max(1.0, (float(full_px.width()) - float(m_px.left()) - float(m_px.right())) / scale_x)
        inner_h = max(1.0, (float(full_px.height()) - float(m_px.top()) - float(m_px.bottom())) / scale_y)
        print_doc.setDocumentMargin(0.0)
        print_doc.setPageSize(QSizeF(inner_w, inner_h))

        painter = QPainter()
        if not painter.begin(printer):
            return
        try:
            for page_idx in range(max(1, print_doc.pageCount())):
                if page_idx > 0:
                    printer.newPage()
                painter.save()
                painter.translate(float(m_px.left()), float(m_px.top()))
                painter.scale(scale_x, scale_y)
                painter.translate(0.0, -page_idx * inner_h)
                clip = QRectF(0.0, page_idx * inner_h, inner_w, inner_h)
                print_doc.drawContents(painter, clip)
                painter.restore()
        finally:
            painter.end()

    def _open_print_preview(
        self,
        print_html: str,
        orientation: QPageLayout.Orientation,
        dialog_title: str,
    ) -> QPrintPreviewDialog:
        """Opens Cyber Neon frameless QPrintPreviewDialog configured with Portrait or Landscape orientation."""
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageOrientation(orientation)
        printer.setFullPage(True)
        printer.setPageMargins(
            QMarginsF(
                self.DEFAULT_PRINT_MARGIN_MM,
                self.DEFAULT_PRINT_MARGIN_MM,
                self.DEFAULT_PRINT_MARGIN_MM,
                self.DEFAULT_PRINT_MARGIN_MM,
            ),
            QPageLayout.Unit.Millimeter,
        )
        preview = QPrintPreviewDialog(printer, self._resolve_popup_parent())
        preview._printer = printer  # type: ignore[attr-defined]  # prevent GC dangling pointer
        preview.setWindowTitle(dialog_title)
        preview.resize(980, 740)
        preview.paintRequested.connect(lambda p, html=print_html: self.render_print_html_to_printer(html, p))
        install_cyber_popup_chrome(preview, title=f"🖨️ {dialog_title}")
        preview.setStyleSheet(
            preview.styleSheet()
            + "\n"
            + """
QToolBar QLineEdit {
    padding: 2px 4px;
    min-height: 24px;
}
QToolBar QComboBox {
    padding: 2px 6px;
    min-height: 24px;
    min-width: 100px;
}
QComboBox QLineEdit {
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px 2px;
    margin: 0px;
    min-height: 0px;
}
"""
        )
        preview.exec()
        return preview

    def _on_export_active_html(
        self,
        target_path: Optional[Path] = None,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> Optional[Path]:
        """Exports the active ticket to a standalone light-mode HTML5 file."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            self.status_bar.showMessage("No active ticket to export", 3000)
            return None

        pane = self._build_pane_export_input(editor)
        chosen_path = target_path
        if chosen_path is None:
            now = datetime.now()
            stem = self.html_export_service.sanitize_ticket_filename(
                pane.title, fallback=f"Ticket_{pane.scratchpad_id}"
            )
            suggested_dir = self.html_export_service.default_export_dir / now.strftime("%Y-%m-%d")
            suggested_dir.mkdir(parents=True, exist_ok=True)
            suggested = suggested_dir / f"{stem}.html"
            selected, _ = QFileDialog.getSaveFileName(
                self,
                "Export Active Ticket (HTML)",
                str(suggested),
                "HTML Files (*.html)",
            )
            if not selected:
                return None
            chosen_path = Path(selected)

        try:
            saved_path, filename = self.html_export_service.save_active_ticket_html(
                pane, output_path=chosen_path
            )
            self.status_bar.showMessage(f"✓ Exported HTML to {filename}", 4000)
            return saved_path
        except Exception as exc:
            QMessageBox.warning(self, "HTML Export Failed", f"Could not export active ticket HTML: {exc}")
            return None

    def _on_print_active_ticket(self, *, target_editor: Optional[TechPadEditor] = None) -> Optional[QPrintPreviewDialog]:
        """Launches Portrait native Print Preview for the active ticket."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            self.status_bar.showMessage("No active ticket to print", 3000)
            return None

        pane = self._build_pane_export_input(editor)
        print_html = self.html_export_service.build_active_ticket_print_html(pane)
        return self._open_print_preview(
            print_html,
            QPageLayout.Orientation.Portrait,
            f"Print Preview — {pane.title}",
        )

    def _get_detached_split_pair(self) -> Optional[tuple[TechPadEditor, TechPadEditor]]:
        """Returns (detached_left_editor, detached_split_editor) when Detached Split is open."""
        det = getattr(self, "_detached_window", None)
        if det is None or not det.is_split_open:
            return None
        left_ed = det.tab_widget.get_current_editor()
        split_ed = det.secondary_tab_widget.get_current_editor()
        if left_ed is None or split_ed is None:
            return None
        return left_ed, split_ed

    def _on_export_split_view_html(
        self,
        target_path: Optional[Path] = None,
        *,
        editor_pair: Optional[tuple[TechPadEditor, TechPadEditor]] = None,
    ) -> Optional[Path]:
        """Exports active Primary and Split View panes side by side to a landscape HTML5 file."""
        pair = editor_pair if editor_pair is not None else self._resolve_split_view_editors()
        if pair is None:
            self.status_bar.showMessage("Split View is not active", 3000)
            return None

        primary_pane = self._build_pane_export_input(pair[0])
        split_pane = self._build_pane_export_input(pair[1])
        chosen_path = target_path
        if chosen_path is None:
            now = datetime.now()
            p1_stem = self.html_export_service.sanitize_ticket_filename(
                primary_pane.title, fallback="Pane1", max_len=50
            )
            p2_stem = self.html_export_service.sanitize_ticket_filename(
                split_pane.title, fallback="Pane2", max_len=50
            )
            suggested_dir = self.html_export_service.default_export_dir / now.strftime("%Y-%m-%d")
            suggested_dir.mkdir(parents=True, exist_ok=True)
            suggested = suggested_dir / f"SplitView_{p1_stem}_and_{p2_stem}.html"
            selected, _ = QFileDialog.getSaveFileName(
                self,
                "Export Split View (HTML)",
                str(suggested),
                "HTML Files (*.html)",
            )
            if not selected:
                return None
            chosen_path = Path(selected)

        try:
            saved_path, filename = self.html_export_service.save_split_view_html(
                primary_pane, split_pane, output_path=chosen_path
            )
            self.status_bar.showMessage(f"✓ Exported Split View HTML to {filename}", 4000)
            return saved_path
        except Exception as exc:
            QMessageBox.warning(self, "Split View Export Failed", f"Could not export Split View HTML: {exc}")
            return None

    def _on_print_split_view(
        self,
        *,
        editor_pair: Optional[tuple[TechPadEditor, TechPadEditor]] = None,
    ) -> Optional[QPrintPreviewDialog]:
        """Launches Landscape native Print Preview comparing Primary and Split View panes."""
        pair = editor_pair if editor_pair is not None else self._resolve_split_view_editors()
        if pair is None:
            self.status_bar.showMessage("Split View is not active", 3000)
            return None

        primary_pane = self._build_pane_export_input(pair[0])
        split_pane = self._build_pane_export_input(pair[1])
        print_html = self.html_export_service.build_split_view_print_html(primary_pane, split_pane)
        return self._open_print_preview(
            print_html,
            QPageLayout.Orientation.Landscape,
            f"Print Preview (Split View) — {primary_pane.title} | {split_pane.title}",
        )

    def _on_copy_client_email(self, lang: str = "en", *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Copies formatted client resolution email to clipboard in requested language."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        tech_name = self.session_service.get_setting("technician_name", "") if self.session_service else ""
        tech_email = self.session_service.get_setting("technician_email", "") if self.session_service else ""
        sections = SummaryFormatterService.parse_ticket(
            ticket,
            technician_name=tech_name,
            technician_email=tech_email,
        )
        plain, rich_html = SummaryFormatterService.format_client_email(sections, lang=lang, include_time=False)

        mime = QMimeData()
        mime.setHtml(rich_html)
        mime.setText(plain)
        QApplication.clipboard().setMimeData(mime)

        t_label = f"#{ticket.get('ticket_number', '')}".strip()
        if lang == "fr":
            msg = f"✓ Courriel de résolution client copié ({t_label}) !" if t_label != "#" else "✓ Courriel de résolution client copié !"
        else:
            msg = f"✓ Copied client resolution email ({t_label}) to clipboard!" if t_label != "#" else "✓ Copied client resolution email to clipboard!"
        pulse_widget_glow(self.lbl_telemetry, "#a78bfa", 700)
        self.status_bar.showMessage(msg, 3500)

    def _on_copy_psa_note(self, lang: str = "en", *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Copies structured internal PSA ticket work note to clipboard in requested language."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        tech_name = self.session_service.get_setting("technician_name", "") if self.session_service else ""
        tech_email = self.session_service.get_setting("technician_email", "") if self.session_service else ""
        sections = SummaryFormatterService.parse_ticket(
            ticket,
            technician_name=tech_name,
            technician_email=tech_email,
        )
        plain, rich_html = SummaryFormatterService.format_psa_note(sections, lang=lang, include_time=True)

        mime = QMimeData()
        mime.setHtml(rich_html)
        mime.setText(plain)
        QApplication.clipboard().setMimeData(mime)

        t_label = f"#{ticket.get('ticket_number', '')}".strip()
        if lang == "fr":
            msg = f"✓ Note interne PSA copiée ({t_label}) !" if t_label != "#" else "✓ Note interne PSA copiée !"
        else:
            msg = f"✓ Copied internal PSA note ({t_label}) to clipboard!" if t_label != "#" else "✓ Copied internal PSA note to clipboard!"
        pulse_widget_glow(self.lbl_telemetry, "#a78bfa", 700)
        self.status_bar.showMessage(msg, 3500)

    def _on_send_active_ticket_to_default_email(
        self,
        open_url_fn: Optional[Callable[[QUrl], Any]] = None,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> bool:
        """Copies active ticket rich note and launches the default email client addressed to Default Email."""
        editor = target_editor
        if editor is None:
            if self.is_m365_workspace and getattr(self.m365_workspace, "_active_editor", None):
                editor = self.m365_workspace._active_editor
            elif self.is_history_search_page and getattr(self.history_search_page, "_active_editor", None):
                editor = self.history_search_page._active_editor
            elif self.is_company_directory_page and getattr(self.company_directory_page, "_active_editor", None):
                editor = self.company_directory_page._active_editor
        if not editor:
            editor = self._get_active_editor()
        if not editor:
            return False

        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}

        tech_email = (
            self.session_service.get_setting("technician_email", "") if self.session_service else ""
        ).strip()
        if not tech_email:
            entered, ok = QInputDialog.getText(
                self,
                "Default Email Address",
                "Enter your Default Email address (saved in Preferences):",
            )
            tech_email = entered.strip() if ok else ""
            if not tech_email:
                self.status_bar.showMessage("Default Email is required to open email composer.", 3500)
                return False
            if self.session_service:
                self.session_service.save_settings({"technician_email": tech_email})

        editor.copy_formatted_note()
        tech_name = (
            self.session_service.get_setting("technician_name", "") if self.session_service else ""
        ).strip()
        lang = (
            self.session_service.get_setting("summary_default_language", "en")
            if self.session_service
            else "en"
        )
        subject, plain, _ = SummaryFormatterService.format_active_ticket_email(
            ticket,
            technician_name=tech_name,
            technician_email=tech_email,
            lang=lang,
        )
        mailto_url = SummaryFormatterService.build_mailto_url(tech_email, subject, plain)
        opener = open_url_fn or QDesktopServices.openUrl
        opened = opener(QUrl(mailto_url))
        if opened is False:
            self.status_bar.showMessage(
                "Could not launch default email client (rich note copied to clipboard).", 4000
            )
            return False

        t_num = ticket.get("ticket_number", "")
        t_label = f"#{t_num}" if t_num else "active ticket"
        self.status_bar.showMessage(
            f"✓ Opened email to {tech_email} for {t_label} (rich note also copied to clipboard)!",
            4500,
        )
        return True

    def _open_summary_formatter_dialog(
        self,
        auto_trigger_handoff: bool = False,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> None:
        """Opens interactive bilingual ticket summary formatter dialog with AI Handoff support."""
        editor = target_editor or self._get_active_editor()
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}

        def _append_handoff(block_text: str) -> None:
            if not block_text.strip() or editor is None:
                return
            doc = editor.document()
            cursor = QTextCursor(doc)
            cursor.beginEditBlock()
            cursor.movePosition(QTextCursor.End)
            if doc.toPlainText().strip():
                cursor.insertText(f"\n\n{block_text.strip()}")
            else:
                cursor.insertText(block_text.strip())
            cursor.endEditBlock()
            editor.setTextCursor(cursor)

        req = self.capture_active_ticket_request(target_editor=editor)
        ticket_context = TicketContextBuilder(TechToolsService).build(req) if req is not None else None
        dlg = SummaryFormatterDialog(
            ticket=ticket,
            session_service=self.session_service,
            parent=self._resolve_popup_parent(editor),
            ai_bridge=getattr(self, "ai_bridge", None),
            append_to_note_callback=_append_handoff,
            ticket_context=ticket_context,
            ollama_client=self._build_ollama_client(),
            company_service=getattr(self, "company_service", None),
            scratchpad_service=self.scratchpad_service,
            note_text=editor.toPlainText(),
        )
        self._last_summary_formatter_dialog = dlg
        if auto_trigger_handoff:
            QTimer.singleShot(0, dlg.trigger_ai_handoff)
        dlg.exec()

    def _update_telemetry(self, editor: Optional[TechPadEditor] = None) -> None:
        """Refreshes the glowing status-bar word, line, checklist, and image pill."""
        target = editor or self._get_active_editor()
        self.lbl_telemetry.setText(format_telemetry_text(target))

    def _refresh_related_past_notes(self, editor: Optional[TechPadEditor] = None) -> None:
        """Updates the History drawer's Related Past Notes list via stored vector cosine similarity."""
        if not hasattr(self, "history_drawer") or getattr(self, "embedding_repo", None) is None:
            return
        target = editor or self._get_underlying_tab_editor()
        if target is None:
            self.history_drawer.set_related_notes([])
            return
        hits = self.embedding_repo.find_related(
            target.scratchpad_id,
            self.ai_bridge.config.embed_model,
            limit=5,
        )
        self.history_drawer.set_related_notes(hits)

    def _on_embeddings_batch_indexed(self, _saved: int, _remaining: int) -> None:
        self._refresh_related_past_notes()

    def _update_related_history_pill(self, editor: Optional[TechPadEditor] = None) -> None:
        """Updates the status-bar '💡 N Related' pill and History drawer semantic matches."""
        self._refresh_related_past_notes(editor)
        if not hasattr(self, "btn_related_history"):
            return
        target = editor or self._get_underlying_tab_editor()
        if target is None:
            self._related_history_state = ("", "", 0)
            self.btn_related_history.setVisible(False)
            return
        ticket = self.scratchpad_service.get_ticket(target.scratchpad_id) or {}
        title = ticket.get("title", "") or ""
        client = ticket.get("client_name", "") or ""
        note_text = target.toPlainText()
        results, total, query = self.scratchpad_service.find_related_history(
            title=title,
            note_text=note_text,
            client=client,
            limit=5,
        )
        self._related_history_state = (query, client, total)
        if total <= 0:
            self.btn_related_history.setVisible(False)
            self.btn_related_history.setToolTip("No related archived tickets found")
            return
        self.btn_related_history.setText(f"💡 {total} Related")
        preview_lines = [
            f"• #{r.ticket_number}"
            + (f" ({r.client})" if r.client else "")
            + (f" — {r.title}" if r.title else "")
            for r in results[:4]
        ]
        self.btn_related_history.setToolTip(
            "Related past tickets (click to open side-by-side):\n" + "\n".join(preview_lines)
        )
        self.btn_related_history.setVisible(
            (not self.is_m365_workspace) and (not self.is_history_search_page)
        )

    def _on_related_history_pill_clicked(self) -> None:
        """Opens History Search filtered to related matches with the Active Ticket pane open."""
        query, client, total = getattr(self, "_related_history_state", ("", "", 0))
        if total <= 0:
            self._update_related_history_pill()
            query, client, total = getattr(self, "_related_history_state", ("", "", 0))
        self.open_history_search_page(refresh_default=False)
        self.history_search_page.open_with_related_query(
            query=query,
            client=client or None,
            open_active_ticket_pane=True,
        )

    def _on_insert_kaomoji(self, alternate_mode: bool = False, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Inserts a colorized random kaomoji line into the active editor (Shift+Click flips mode)."""
        editor = target_editor or self._get_active_editor()
        if editor is not None:
            saved_mode = self.get_kaomoji_color_mode()
            mode = opposite_kaomoji_color_mode(saved_mode) if alternate_mode else saved_mode
            editor.insert_random_kaomoji_line(single=False, color_mode=mode)
            editor.setFocus()

    def _build_ollama_client(self) -> OllamaClient:
        """Builds a configured OllamaClient from persisted app_settings."""
        ollama_url = (
            self.session_service.get_setting("ollama_base_url", "")
            or self.session_service.get_setting("semantic_ollama_url", "http://127.0.0.1:11434")
        )
        ollama_model = (
            self.session_service.get_setting("ollama_chat_model", "")
            or self.session_service.get_setting("ollama_model", "qwen3.5:4b")
        )
        return OllamaClient(base_url=ollama_url, model=ollama_model)

    def _build_translation_service(self) -> TranslationService:
        """Builds TranslationService configured from persisted app_settings."""
        return TranslationService(ollama=self._build_ollama_client())

    def capture_active_ticket_request(
        self,
        target_editor: Optional[TechPadEditor] = None,
    ) -> Optional[TicketContextRequest]:
        """Snapshots the currently focused editor, split pane, stopwatch, and M365 output on the UI thread."""
        editor = target_editor or self._resolve_translation_target_editor()
        if editor is None:
            return None
        self.ensure_editor_loaded(editor)
        doc = editor.document()
        plain_text = doc.toPlainText()
        cursor = editor.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        selection_text = plain_text[start:end] if end > start else ""

        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        title = " — ".join(
            part
            for part in (
                str(ticket.get("ticket_number", "") or "").strip(),
                str(ticket.get("client_name", "") or "").strip(),
                str(ticket.get("title", "") or "").strip(),
            )
            if part
        )

        elapsed_seconds = int(ticket.get("elapsed_seconds") or 0)
        if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id:
            elapsed_seconds = max(elapsed_seconds, int(self.toolbar.stopwatch.elapsed_seconds))
        elif (
            self._detached_window is not None
            and self._detached_window.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
        ):
            elapsed_seconds = max(
                elapsed_seconds, int(self._detached_window.toolbar.stopwatch.elapsed_seconds)
            )

        split_pane_title = ""
        split_pane_text = ""
        split_ed: Optional[TechPadEditor] = None
        if (
            self._detached_window is not None
            and editor.window() is self._detached_window
            and bool(
                getattr(
                    self._detached_window,
                    "is_split_open",
                    getattr(self._detached_window, "is_split_view_active", False),
                )
            )
        ):
            if self._detached_window.secondary_tab_widget.indexOf(editor) != -1:
                split_ed = self._detached_window.tab_widget.get_current_editor()
            else:
                split_ed = self._detached_window.secondary_tab_widget.get_current_editor()
        elif self.is_split_view_active:
            if self.secondary_tab_widget.indexOf(editor) != -1:
                split_ed = self.tab_widget.get_current_editor()
            else:
                split_ed = self.secondary_tab_widget.get_current_editor()

        if split_ed is not None and split_ed is not editor:
            self.ensure_editor_loaded(split_ed)
            split_ticket = self.scratchpad_service.get_ticket(split_ed.scratchpad_id) or {}
            split_pane_title = " — ".join(
                part
                for part in (
                    str(split_ticket.get("ticket_number", "") or "").strip(),
                    str(split_ticket.get("client_name", "") or "").strip(),
                    str(split_ticket.get("title", "") or "").strip(),
                )
                if part
            )
            split_pane_text = split_ed.document().toPlainText()

        ticket_id_str = str(ticket.get("id", "") or editor.scratchpad_id)
        last_m365_summary = self.m365_diagnosis_service.get_latest_summary(ticket_id_str)

        return TicketContextRequest(
            ticket_id=ticket_id_str,
            title=title,
            plain_text=plain_text,
            selection_text=selection_text,
            selection_start=start,
            selection_end=end,
            elapsed_seconds=elapsed_seconds,
            split_pane_title=split_pane_title,
            split_pane_text=split_pane_text,
            last_m365_summary=last_m365_summary,
        )

    def _set_translating_ui_state(self, active: bool) -> None:
        self.toolbar.set_translating_state(active)
        if self._detached_window is not None:
            self._detached_window.toolbar.set_translating_state(active)

    def _show_translation_status(self, message: str, timeout_ms: int = 4000, editor: Optional[TechPadEditor] = None) -> None:
        self.status_bar.showMessage(message, timeout_ms)
        if self._detached_window is not None and (
            self._detached_window.isActiveWindow()
            or (editor is not None and editor.window() is self._detached_window)
        ):
            self._detached_window.status_bar.showMessage(message, timeout_ms)

    def _resolve_translation_target_editor(self) -> Optional[TechPadEditor]:
        """Resolves whichever editor currently holds focus (Notes, Split, HUD, M365, History, or Detached)."""
        focus_w = QApplication.focusWidget()
        if isinstance(focus_w, TechPadEditor):
            return focus_w
        if focus_w is not None and isinstance(focus_w.parent(), TechPadEditor):
            return focus_w.parent()
        if self.is_m365_workspace and getattr(self.m365_workspace, "ticket_editor", None) is not None:
            return self.m365_workspace.ticket_editor
        if self.is_history_search_page and getattr(self.history_search_page, "ticket_editor", None) is not None:
            return self.history_search_page.ticket_editor
        if self.is_company_directory_page and getattr(self.company_directory_page, "ticket_editor", None) is not None:
            return self.company_directory_page.ticket_editor
        if self._detached_window is not None and self._detached_window.isActiveWindow():
            det_ed = self._detached_window.get_active_editor()
            if det_ed is not None:
                return det_ed
        return self._get_active_editor()

    def _open_translation_dialog(self) -> None:
        """Context-menu entry point delegating to FR-to-EN selection translation."""
        self._on_translate_selection(False)

    def _on_translate_selection(
        self,
        append_below: bool = False,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> None:
        """Dispatches async FR->EN translation for highlighted text in the focused editor."""
        if self._translation_in_flight:
            return
        editor = target_editor or self._resolve_translation_target_editor()
        if editor is None:
            return
        req = self.capture_active_ticket_request(target_editor=editor)
        if req is None or not req.selection_text.strip():
            self._show_translation_status("Highlight French text to translate", 3000, editor=editor)
            return

        doc = editor.document()
        use_context = self.session_service.get_setting("translation_use_context", "true").lower() == "true"
        ticket_context = TicketContextBuilder(TechToolsService).build(req)

        self._translation_in_flight = True
        self._set_translating_ui_state(True)
        pulse_widget_glow(self.toolbar.btn_translate, "#38bdf8", 700)
        if self._detached_window is not None and editor.window() is self._detached_window:
            pulse_widget_glow(self._detached_window.toolbar.btn_translate, "#38bdf8", 700)
        self._show_translation_status("🌐 Translating selection (FR → EN)...", 4000, editor=editor)

        service = self._build_translation_service()
        worker = TranslationWorker(
            service=service,
            selected_text_or_context=ticket_context,
            start=req.selection_start,
            end=req.selection_end,
            use_context=use_context,
        )
        self._active_translation_worker = worker
        worker.signals.finished.connect(
            lambda res, s, e, orig, d=doc, ed=editor, app=append_below: self._on_translation_finished(
                d, ed, app, res, s, e, orig
            )
        )
        worker.signals.failed.connect(
            lambda err, ed=editor: self._on_translation_failed(err, editor=ed)
        )
        QThreadPool.globalInstance().start(worker)

    def _on_translation_finished(
        self,
        doc,
        editor: TechPadEditor,
        append_below: bool,
        result: TranslationResult,
        start: int,
        end: int,
        original: str,
    ) -> None:
        self._translation_in_flight = False
        self._active_translation_worker = None
        self._set_translating_ui_state(False)

        if result.engine == "none":
            self._show_translation_status("Highlight French text to translate", 3000, editor=editor)
            return

        # Stale-edit guard: never overwrite text modified while translation ran
        current_text = doc.toPlainText()
        if current_text[start:end] != original:
            QApplication.clipboard().setText(result.translated_text)
            self._show_translation_status(
                "Selection changed; translation copied to clipboard", 5000, editor=editor
            )
            return

        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        if append_below:
            cursor.setPosition(end)
            cursor.insertText(f"\n[EN] {result.translated_text}")
        else:
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(result.translated_text)
        cursor.endEditBlock()
        if editor is not None and editor.document() is doc:
            editor.setTextCursor(cursor)

        if result.engine == "ollama":
            label = "Ollama (context)" if result.used_context else "Ollama"
        else:
            label = "Argos (offline)"
        self._show_translation_status(
            f"✓ Translated via {label} • {result.elapsed_ms} ms", 5000, editor=editor
        )

    def _on_translation_failed(
        self,
        error_msg: str,
        *,
        editor: Optional[TechPadEditor] = None,
    ) -> None:
        self._translation_in_flight = False
        self._active_translation_worker = None
        self._set_translating_ui_state(False)
        self._show_translation_status(
            f"Translation unavailable: {error_msg}", 6000, editor=editor
        )

    def _resolve_ocr_image_bytes(self, editor: TechPadEditor) -> Optional[bytes]:
        """Reads clipboard image bytes or falls back to the active tab's most recent screenshot."""
        clip_img = QApplication.clipboard().image()
        if not clip_img.isNull():
            return self.image_service.compress_qimage_to_jpeg(clip_img)

        if editor.in_memory_images:
            last_val = list(editor.in_memory_images.values())[-1]
            if isinstance(last_val, (bytes, bytearray)):
                return bytes(last_val)

        stored = self.image_service.repo.get_images_for_scratchpad(editor.scratchpad_id)
        if stored:
            # Prefer the last referenced image name in the current document HTML
            referenced = self.image_service.IMG_SRC_PATTERN.findall(editor.toHtml())
            for name in reversed(referenced):
                if name in stored:
                    return stored[name]
            return list(stored.values())[-1]
        return None

    def _on_screenshot_ocr_requested(self, *, target_editor: Optional[TechPadEditor] = None) -> None:
        """Extracts text and error codes from clipboard/tab screenshot via local Ollama vision."""
        editor = target_editor or self._resolve_translation_target_editor()
        if editor is None:
            return
        self.ensure_editor_loaded(editor)
        img_bytes = self._resolve_ocr_image_bytes(editor)
        if not img_bytes:
            self.status_bar.showMessage(
                "No clipboard image or embedded screenshot found in active tab", 4000
            )
            return

        self._ocr_seq += 1
        task_id = f"ocr_{self._ocr_seq}"
        cursor = editor.textCursor()
        insert_pos = cursor.selectionEnd() if cursor.hasSelection() else cursor.position()
        self._ocr_tasks[task_id] = (editor.document(), editor, insert_pos)
        self.toolbar.set_ocr_busy_state(True)
        pulse_widget_glow(self.toolbar.btn_ocr, "#38bdf8", 700)
        self.status_bar.showMessage("📷 Running local Screenshot OCR...", 4000)
        self.ai_bridge.extract_from_image(task_id, img_bytes, schema=ScreenshotOcrResult)

    def _on_ai_bridge_result(self, task_id: str, payload: object) -> None:
        if task_id not in self._ocr_tasks:
            return
        doc, editor, insert_pos = self._ocr_tasks.pop(task_id)
        self.toolbar.set_ocr_busy_state(False)
        if not isinstance(payload, ScreenshotOcrResult):
            return

        lines = ["[Screenshot OCR]"]
        if payload.summary.strip():
            lines.append(f"Summary: {payload.summary.strip()}")
        codes = [c.strip() for c in payload.error_codes if c and c.strip()]
        if codes:
            lines.append(f"Error Codes: {', '.join(codes)}")
        if payload.extracted_text.strip():
            lines.append("Extracted Text:")
            lines.append(payload.extracted_text.strip())
        block_text = "\n".join(lines)

        try:
            doc_len = doc.characterCount() - 1
            safe_pos = max(0, min(insert_pos, max(0, doc_len)))
            cursor = QTextCursor(doc)
            cursor.beginEditBlock()
            cursor.setPosition(safe_pos)
            prefix = "\n" if safe_pos > 0 else ""
            cursor.insertText(f"{prefix}{block_text}\n")
            cursor.endEditBlock()
            if editor is not None and editor.document() is doc:
                editor.setTextCursor(cursor)
            self.status_bar.showMessage("✓ Screenshot OCR inserted", 4000)
        except Exception as exc:
            QApplication.clipboard().setText(block_text)
            self.status_bar.showMessage(f"OCR copied to clipboard ({exc})", 5000)

    def _on_ai_bridge_error(self, task_id: str, error_msg: str) -> None:
        if task_id not in self._ocr_tasks:
            return
        self._ocr_tasks.pop(task_id, None)
        self.toolbar.set_ocr_busy_state(False)
        self.status_bar.showMessage(f"Local AI OCR unavailable: {error_msg}", 5000)

    def _resolve_quick_tools_editor(
        self,
        target_editor: Optional[TechPadEditor] = None,
    ) -> Optional[TechPadEditor]:
        if target_editor is not None:
            return target_editor
        focus_w = QApplication.focusWidget()
        if isinstance(focus_w, TechPadEditor) and focus_w.window() is self:
            return focus_w
        if focus_w is not None and isinstance(focus_w.parent(), TechPadEditor) and focus_w.window() is self:
            return focus_w.parent()
        if self.is_m365_workspace and getattr(self.m365_workspace, "ticket_editor", None) is not None:
            return self.m365_workspace.ticket_editor
        if self.is_history_search_page and getattr(self.history_search_page, "ticket_editor", None) is not None:
            return self.history_search_page.ticket_editor
        if self.is_company_directory_page and getattr(self.company_directory_page, "ticket_editor", None) is not None:
            return self.company_directory_page.ticket_editor
        return self._get_active_editor()

    def _open_company_directory_for_company(self, company_id: str) -> None:
        """Opens Main T-Notes' Company Directory page pre-selected to company_id."""
        self.open_company_directory_page()
        if hasattr(self, "company_directory_page") and self.company_directory_page is not None:
            self.company_directory_page.select_company_by_id(company_id)

    def _open_quick_tools(
        self,
        *,
        target_editor: Optional[TechPadEditor] = None,
        show_modal: bool = False,
    ) -> QuickToolsDialog:
        """Opens independent non-modal 8-Tab Smart Entity Extractor & Tech Quick-Tools (Ctrl+Alt+Q)."""
        editor = self._resolve_quick_tools_editor(target_editor)
        self.ensure_editor_loaded(editor)
        text = editor.toPlainText().replace("\u2029", "\n") if editor else ""

        existing = getattr(self, "_quick_tools_dialog", None)
        if existing is not None and not show_modal and target_editor is None:
            try:
                if existing.isVisible():
                    existing.refresh_from_note(text)
                    if existing.isMinimized():
                        existing.showNormal()
                    existing.show()
                    existing.raise_()
                    existing.activateWindow()
                    return existing
            except RuntimeError:
                self._quick_tools_dialog = None

        def _read_current_note() -> str:
            active = self._resolve_quick_tools_editor(target_editor) or editor
            if active is None:
                return ""
            self.ensure_editor_loaded(active)
            return active.toPlainText().replace("\u2029", "\n")

        def _insert_into_note(value: str) -> None:
            active = self._resolve_quick_tools_editor(target_editor) or editor
            if active is None:
                return
            plain_fmt = QTextCharFormat()
            plain_fmt.setAnchor(False)
            plain_fmt.setAnchorHref("")
            plain_fmt.setFontUnderline(False)
            plain_fmt.clearForeground()
            plain_fmt.setForeground(QColor("#cccccc"))
            cursor = active.textCursor()
            cursor.beginEditBlock()
            try:
                cursor.setCharFormat(plain_fmt)
                cursor.insertText(value, plain_fmt)
            finally:
                cursor.endEditBlock()
            active.setTextCursor(cursor)
            active.setCurrentCharFormat(plain_fmt)
            active.setFocus()
            active.reset_horizontal_scroll()
            active.sync_editor_overlays()

        ollama = self._build_ollama_client()
        m365_hints = load_verified_m365_catalog_hints(
            getattr(getattr(self, "m365_workspace", None), "catalog_service", None)
        )
        dlg = QuickToolsDialog(
            note_text=text,
            on_insert_text=_insert_into_note if editor is not None else None,
            on_send_to_m365=self._send_extracted_entity_to_m365,
            ai_service=QuickToolsAiService(ollama, model=ollama.model),
            m365_catalog_hints=m365_hints,
            company_service=self.company_service,
            on_assign_company=self._assign_company_to_active_ticket,
            on_open_company_directory=self._open_company_directory_for_company,
            on_open_m365_company=self._open_m365_for_company,
            settings_service=self.settings_service,
            note_provider=_read_current_note if editor is not None else None,
            parent=self,
        )

        def _clear_qt_ref(*_args) -> None:
            if getattr(self, "_quick_tools_dialog", None) is dlg:
                self._quick_tools_dialog = None

        dlg.finished.connect(_clear_qt_ref)
        dlg.destroyed.connect(_clear_qt_ref)
        self._quick_tools_dialog = dlg
        if show_modal:
            dlg.exec()
        else:
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        return dlg

    def _send_extracted_entity_to_m365(self, upn: str = "", object_id: str = "") -> None:
        """Populates M365 Workspace target UPN/GUID from extracted note entities."""
        if not self.is_m365_workspace:
            self.show_m365_workspace()
        panel = self.m365_workspace.company_panel
        if upn:
            panel.target_upn.setText(upn)
        if object_id:
            panel.target_object_id.setText(object_id)
        self.m365_workspace.context_service.set_target(
            panel.target_upn.text(),
            panel.target_object_id.text(),
        )
        summary = upn or object_id
        if summary:
            self.status_bar.showMessage(f"☁️ Sent M365 target '{summary}' to workspace.", 3500)

    def _activate_tab_in_pane(self, tw: TechPadTabWidget, idx: int) -> None:
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if tw is self.secondary_tab_widget and not self.is_split_view_active:
            self._toggle_split_view()
        if 0 <= idx < tw.count():
            tw.setCurrentIndex(idx)
            ed = tw.get_editor_at(idx)
            if ed:
                ed.setFocus()

    def _select_m365_operation(self, category_id: str, operation_id: str) -> None:
        if not self.is_m365_workspace:
            self.show_m365_workspace()
        nav = getattr(self.m365_workspace, "navigation", None)
        if nav is not None:
            for row in range(nav.count()):
                item = nav.item(row)
                if item and item.data(Qt.UserRole) == category_id:
                    nav.setCurrentRow(row)
                    break
        op_list = getattr(self.m365_workspace, "operation_list", None)
        if op_list is not None:
            for row in range(op_list.count()):
                item = op_list.item(row)
                if item and item.data(Qt.UserRole) == operation_id:
                    op_list.setCurrentRow(row)
                    break

    def _build_command_palette_entries(self) -> list[PaletteEntry]:
        """Collects unified Command Palette entries via services and workspaces (no raw SQL)."""
        entries: list[PaletteEntry] = []

        # 1. Open Tabs
        for pane_label, tw in (("Primary", self.tab_widget), ("Split", self.secondary_tab_widget)):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                tab_title = tw.tabText(i)
                detail = f"{pane_label} Pane"
                if ed:
                    ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id)
                    if ticket and ticket.get("title"):
                        detail = f"{pane_label} — {ticket.get('title', '')}"
                entries.append(
                    PaletteEntry(
                        category="Open Tab",
                        label=tab_title,
                        detail=detail,
                        keywords=f"tab focus {tab_title} {detail}",
                        callback=lambda _tw=tw, _idx=i: self._activate_tab_in_pane(_tw, _idx),
                    )
                )

        # 2. Quick Actions & Layout
        npp_cfg = getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig())
        actions = [
            ("New Ticket Tab", "Create a new scratchpad tab (Ctrl+T)", self.create_new_tab),
            ("Toggle Split View", "Show or hide dual-pane split workspace (Alt+Z)", self._toggle_split_view),
        ]
        if npp_cfg.column_editor_enabled:
            actions.append(
                ("🧱 Column Editor... (Alt+C)", "Open Notepad++-style Column Editor with MSP/PowerShell presets", self._open_column_editor_for_active_window)
            )
        if npp_cfg.line_bookmarks_enabled:
            actions.extend(
                [
                    ("🔖 Toggle Line Bookmark (Ctrl+F2)", "Toggle non-destructive bookmark on current line", self._toggle_bookmark_for_active_window),
                    ("🔖 Clear All Bookmarks", "Remove all line bookmarks from the active ticket", self._clear_bookmarks_for_active_window),
                ]
            )
        actions.extend([
            ("Toggle Always-on-Top Mini-HUD", "Switch compact HUD window mode (Alt+T)", self.toggle_mini_hud_mode),
            ("Toggle History & Archive Drawer", "Open or close archive drawer (Alt+H)", self._toggle_history_drawer),
            ("Switch Notes / M365 Workspace", "Toggle between T-Notes and M365 Launcher (Alt+F8)", self.switch_workspace),
            ("M365: Suggest Diagnostics for Active Ticket", "Open M365 Launcher and suggest matching diagnostics from active ticket (Ctrl+Alt+D)", self._open_m365_suggester),
            ("Tech Quick-Tools & Extractor", "Extract UPNs/GUIDs/IPs & generate passwords/UUIDs (Ctrl+Alt+Q)", self._open_quick_tools),
            ("Ticket Summary Formatter", "Open bilingual client/PSA summary formatter", self._open_summary_formatter_dialog),
            ("📷 Screenshot OCR (Local AI)", "Extract text & error codes from clipboard or tab image", self._on_screenshot_ocr_requested),
            ("🩺 Structured Ticket Handoff (Local AI)", "Generate L2/L3 symptom/checks/root cause/next steps via Ollama", lambda: self._open_summary_formatter_dialog(auto_trigger_handoff=True)),
            ("Insert Interactive Checklist", "Insert [ ] checkbox line (Ctrl+Shift+C)", self._on_insert_checklist),
            ("Checklist: Suggest Next Troubleshooting Steps", "Generate adaptive non-redundant troubleshooting checklist items (Ctrl+Alt+Shift+L)", lambda: self._on_suggest_next_steps(False)),
            ("Privacy: Scrub PII & Export Clean KB Note", "Redact client PII and copy clean KB Markdown (Ctrl+Alt+P)", lambda: self._on_pii_scrubber_requested(False)),
            ("📖 Open in GuideIT", "Launch GuideIT Master filtered to active ticket context", lambda: self._open_in_guideit()),
            ("Insert Current Timestamp", "Stamp YYYY-MM-DD HH:MM:SS (F5)", self.toolbar._insert_timestamp),
            ("Copy Formatted Note", "Copy active note with rich HTML & images", self._on_copy_formatted_note),
            ("Copy Clean Ticket Note", "Copy plain/Markdown ticket note", self._on_export_note),
            ("Export Active Ticket (HTML)", "Save active ticket as self-contained light-mode HTML5 file", self._on_export_active_html),
            ("Export All Notes (ZIP)...", "Export all current and history notes into a categorized ZIP archive", self._export_notes_to_zip),
            ("Print Active Ticket", "Open Portrait Print Preview for active ticket (Ctrl+P)", self._on_print_active_ticket),
            ("Preferences & Settings", "Open settings and backup tools (Ctrl+,)", self._open_settings_dialog),
        ])
        active_ed = self._get_underlying_tab_editor()
        if active_ed is not None and self.m365_diagnosis_service.get_latest_record(str(active_ed.scratchpad_id)) is not None:
            actions.append(
                (
                    "M365: Insert Diagnosis Note into Active Ticket",
                    "Synthesize and insert structured PASS/FAIL/WARN diagnosis from linked M365 output",
                    self._insert_m365_diagnosis_note,
                )
            )
        if self.is_split_view_active:
            actions.extend(
                [
                    (
                        "Export Split View (HTML)",
                        "Save Primary and Split panes side by side into a landscape HTML5 file",
                        self._on_export_split_view_html,
                    ),
                    (
                        "Print Split View",
                        "Open Landscape Print Preview comparing Primary and Split panes (Ctrl+Shift+P)",
                        self._on_print_split_view,
                    ),
                ]
            )
        for label, detail, cb in actions:
            entries.append(
                PaletteEntry(
                    category="Action",
                    label=label,
                    detail=detail,
                    keywords=f"action command {label} {detail}",
                    callback=cb,
                )
            )

        # 3. Status Badges
        def _insert_badge_in_notes(key: str) -> None:
            if self.is_m365_workspace:
                self.show_notes_workspace()
            self.toolbar._insert_badge(key)

        for tag_key, info in LOG_BADGES.items():
            entries.append(
                PaletteEntry(
                    category="Badge",
                    label=f"Insert Badge {info['label']}",
                    detail=f"Triage status pill ({tag_key})",
                    keywords=f"badge pill status {tag_key} {info['label']}",
                    callback=lambda k=tag_key: _insert_badge_in_notes(k),
                )
            )

        # 4. Templates (built-in + custom)
        def _insert_template_in_notes(name: str) -> None:
            if self.is_m365_workspace:
                self.show_notes_workspace()
            self._on_skeleton_selected(name)

        for bt in self.scratchpad_service.get_builtin_templates():
            skel_name = bt.get("title", "")
            if not skel_name:
                continue
            detail = (
                "Built-in ticket structure skeleton (edited)"
                if bt.get("is_customized")
                else "Built-in ticket structure skeleton"
            )
            entries.append(
                PaletteEntry(
                    category="Template",
                    label=skel_name,
                    detail=detail,
                    keywords=f"template skeleton {skel_name} {bt.get('builtin_key', '')}",
                    callback=lambda n=skel_name: _insert_template_in_notes(n),
                )
            )
        for tmpl in self.scratchpad_service.get_custom_templates():
            title = tmpl.get("title", "")
            if title:
                entries.append(
                    PaletteEntry(
                        category="Template",
                        label=title,
                        detail="Custom saved technician template",
                        keywords=f"template custom {title}",
                        callback=lambda n=title: _insert_template_in_notes(n),
                    )
                )

        # 5. Archived Tickets
        for arch in self.scratchpad_service.get_archived_tickets(limit=30):
            tid = arch.get("id")
            if tid is None:
                continue
            t_num = arch.get("ticket_number", "")
            client = arch.get("client_name", "")
            subj = arch.get("title", "")
            label = f"#{t_num}" + (f" — {client}" if client else "")
            detail = subj or "Restore archived ticket"
            entries.append(
                PaletteEntry(
                    category="Archive",
                    label=label,
                    detail=detail,
                    keywords=f"archive restore ticket {t_num} {client} {subj}",
                    callback=lambda _tid=tid: (
                        self.show_notes_workspace() if self.is_m365_workspace else None,
                        self._on_restore_ticket(_tid),
                    ),
                )
            )

        # 6. M365 Catalog Operations
        catalog = getattr(self.m365_workspace, "catalog_service", None)
        if catalog is not None:
            for category in getattr(catalog, "categories", []):
                if getattr(category, "kind", "") != "operations":
                    continue
                for op in catalog.operations(category.id):
                    entries.append(
                        PaletteEntry(
                            category="M365",
                            label=op.title,
                            detail=f"{category.label} — {op.description}",
                            keywords=f"m365 powershell {category.label} {op.id} {op.title} {op.description}",
                            callback=lambda cid=category.id, oid=op.id: self._select_m365_operation(cid, oid),
                        )
                    )

        return entries

    def _open_column_editor_for_active_window(self) -> bool:
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).column_editor_enabled:
            return False
        det = getattr(self, "_detached_window", None)
        if det is not None and det.isActiveWindow():
            ed = det.get_active_editor()
        else:
            ed = self._get_active_editor()
        return ed.open_column_editor_dialog() if ed is not None else False

    def _toggle_bookmark_for_active_window(self) -> bool:
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).line_bookmarks_enabled:
            return False
        det = getattr(self, "_detached_window", None)
        if det is not None and det.isActiveWindow():
            ed = det.get_active_editor()
        else:
            ed = self._get_active_editor()
        return ed.toggle_bookmark() if ed is not None else False

    def _clear_bookmarks_for_active_window(self) -> int:
        if not getattr(self, "_notepadpp_features_config", NotepadPPFeaturesConfig()).line_bookmarks_enabled:
            return 0
        det = getattr(self, "_detached_window", None)
        if det is not None and det.isActiveWindow():
            ed = det.get_active_editor()
        else:
            ed = self._get_active_editor()
        return ed.clear_all_bookmarks() if ed is not None else 0

    def _open_command_palette(self) -> CommandPaletteDialog:
        """Opens the Neon Aurora Quick Command Palette (Ctrl+K)."""
        entries = self._build_command_palette_entries()
        dlg = CommandPaletteDialog(entries, parent=self._resolve_popup_parent())
        dlg.exec()
        return dlg

    def _on_tab_context_menu(self, index: int, global_pos: QPoint) -> None:
        """Displays rich context menu on right-clicking a tab or the primary tab bar."""
        menu = IridescentGlassMenu(parent=self, animated=is_global_glass_menu_enabled())

        if index >= 0:
            editor = self.tab_widget.get_editor_at(index)
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if editor else None
            t_num = ticket.get("ticket_number", "") if ticket else ""

            # Rename / Edit Ticket Metadata
            act_rename = menu.addAction(f"✏️ Rename Ticket #{t_num}...")
            act_rename.triggered.connect(lambda: self._on_tab_double_clicked(index))

            # Duplicate Note
            act_duplicate = menu.addAction("📋 Duplicate Ticket Note")
            act_duplicate.triggered.connect(lambda: self._duplicate_tab(index))

            # Copy Formatted Note (Rich Text & Images)
            act_copy_rich = menu.addAction("📋 Copy Formatted Note (Rich Text & Images)")
            act_copy_rich.triggered.connect(lambda: self._copy_tab_formatted_note_from(self.tab_widget, index))

            # Copy Clean Note for Ticketing Tool
            act_copy = menu.addAction("📤 Copy Clean Note for Ticket Tool")
            act_copy.triggered.connect(lambda: self._copy_tab_note(index))

            menu.addSeparator()

            # Split view toggle / move action
            if self.secondary_tab_widget.isVisible():
                act_move = menu.addAction("◫ Move to Split Sidebar (Left Pane)")
                act_move.triggered.connect(lambda: self._move_tab_between_panes(self.tab_widget, self.secondary_tab_widget, index))
            else:
                act_split = menu.addAction("◫ Open in Split Sidebar (Alt+Z)")
                act_split.triggered.connect(lambda: self._open_tab_in_split_view(index))

            act_detach = menu.addAction("↗ Detach Ticket to Window (Ctrl+Shift+N)")
            act_detach.triggered.connect(lambda checked=False, e=editor: e and self.detach_active_ticket(e.scratchpad_id))

            act_guideit = menu.addAction("📖 Open in GuideIT")
            act_guideit.triggered.connect(lambda checked=False, e=editor: self._open_in_guideit(target_editor=e))

            menu.addSeparator()

            # Archive Ticket
            act_archive = menu.addAction("📦 Archive to History")
            act_archive.triggered.connect(lambda: self._archive_tab(index))

            # Close Tab
            act_close = menu.addAction("✕ Close Tab")
            act_close.triggered.connect(lambda: self._on_tab_close_requested(index))

            if self.tab_widget.count() > 1:
                act_close_others = menu.addAction("Close Other Tabs")
                act_close_others.triggered.connect(lambda: self._close_other_tabs(index))

            menu.addSeparator()

        # Always offer quick tab creation
        act_new = menu.addAction("➕ New Ticket Tab (Ctrl+T)")
        act_new.triggered.connect(self.create_new_tab)

        try:
            menu.exec(global_pos)
        finally:
            menu.deleteLater()

    def _open_tab_in_split_view(self, index: int) -> None:
        """Opens the specified primary tab in the secondary pane of split view."""
        editor = self.tab_widget.get_editor_at(index)
        if not editor:
            return
        self.open_split_view(target_scratchpad_id=editor.scratchpad_id)

    def _on_secondary_tab_context_menu(self, index: int, global_pos: QPoint) -> None:
        """Displays context menu for tabs in secondary (split) pane."""
        menu = IridescentGlassMenu(parent=self, animated=is_global_glass_menu_enabled())

        if index >= 0:
            editor = self.secondary_tab_widget.get_editor_at(index)
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if editor else None
            t_num = ticket.get("ticket_number", "") if ticket else ""

            act_rename = menu.addAction(f"✏️ Rename Ticket #{t_num}...")
            act_rename.triggered.connect(lambda: self._on_secondary_tab_double_clicked(index))

            act_move = menu.addAction("◫ Move to Main Window (Right Pane)")
            act_move.triggered.connect(lambda: self._move_tab_between_panes(self.secondary_tab_widget, self.tab_widget, index))

            act_detach = menu.addAction("↗ Detach Ticket to Window (Ctrl+Shift+N)")
            act_detach.triggered.connect(lambda checked=False, e=editor: e and self.detach_active_ticket(e.scratchpad_id))

            act_guideit = menu.addAction("📖 Open in GuideIT")
            act_guideit.triggered.connect(lambda checked=False, e=editor: self._open_in_guideit(target_editor=e))

            # Copy Formatted Note (Rich Text & Images)
            act_copy_rich = menu.addAction("📋 Copy Formatted Note (Rich Text & Images)")
            act_copy_rich.triggered.connect(lambda: self._copy_tab_formatted_note_from(self.secondary_tab_widget, index))

            act_copy = menu.addAction("📤 Copy Clean Note for Ticket Tool")
            act_copy.triggered.connect(lambda: self._copy_tab_note_from(self.secondary_tab_widget, index))

            menu.addSeparator()

            act_archive = menu.addAction("📦 Archive to History")
            act_archive.triggered.connect(lambda: self._archive_secondary_tab(index))

            act_close = menu.addAction("✕ Close Tab")
            act_close.triggered.connect(lambda: self._on_secondary_tab_close_requested(index))

            menu.addSeparator()

        act_new = menu.addAction("➕ New Ticket Tab")
        act_new.triggered.connect(self._create_new_secondary_tab)

        act_close_split = menu.addAction("◫ Close Split Sidebar (Alt+Z)")
        act_close_split.triggered.connect(self.close_split_view)

        try:
            menu.exec(global_pos)
        finally:
            menu.deleteLater()

    def _on_secondary_tab_double_clicked(self, index: int) -> None:
        """Opens modal dialog to edit ticket metadata in secondary pane."""
        self._edit_tab_metadata(self.secondary_tab_widget, index)

    def _on_secondary_tab_changed(self, index: int) -> None:
        """Updates active editor in toolbar and synchronizes stopwatch on secondary tab change."""
        self.flush_all_saves()
        self._hide_all_autocomplete_popups()
        self.m365_workspace.unbind_active_ticket()
        if not getattr(self, "_restoring_workspace", False):
            self._save_session_state()
        editor = self.secondary_tab_widget.get_editor_at(index)
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()
        prev_sec_id = getattr(self, "_last_secondary_tab_id", None)
        new_sec_id = editor.scratchpad_id if editor else None
        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            if prev_sec_id is not None and prev_sec_id != new_sec_id:
                self.tts_coordinator.on_tab_deactivated(prev_sec_id)
        self._last_secondary_tab_id = new_sec_id
        if editor:
            self.ensure_editor_loaded(editor)
            if hasattr(editor, "sync_document_width"):
                editor.sync_document_width()
            editor.setFocus()
            self._on_editor_focused(editor.scratchpad_id)
            self._sync_decorative_animations(False)
            if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
                self.tts_coordinator.on_tab_activated(editor.scratchpad_id, editor)

    def _on_secondary_tab_close_requested(self, index: int) -> None:
        """Handles closing a tab from the secondary pane."""
        editor = self.secondary_tab_widget.get_editor_at(index)
        if not editor:
            return

        close_pref = self.session_service.get_setting("close_tab_action", "prompt")
        if close_pref == "archive":
            self._archive_secondary_tab(index)
            return

        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_label = f"#{ticket.get('ticket_number', '')} {ticket.get('client_name', '')}"

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Close Ticket Scratchpad")
        msg_box.setText(f"How would you like to handle ticket {t_label}?")
        btn_archive = msg_box.addButton("Archive to History", QMessageBox.AcceptRole)
        btn_delete = msg_box.addButton("Delete Permanently", QMessageBox.DestructiveRole)
        btn_cancel = msg_box.addButton("Cancel", QMessageBox.RejectRole)
        msg_box.setDefaultButton(btn_archive)
        install_cyber_popup_chrome(msg_box, icon="🗂️", resizable=False)

        msg_box.exec()
        clicked = msg_box.clickedButton()

        if clicked == btn_archive:
            self._archive_secondary_tab(index)
        elif clicked == btn_delete:
            self.scratchpad_service.delete_ticket_permanently(editor.scratchpad_id)
            self._remove_secondary_tab(index, editor.scratchpad_id)
            self.history_drawer.refresh_list()

    def _archive_secondary_tab(self, index: int, *, prompt_taxonomy: Optional[bool] = None) -> bool:
        """Archives a secondary tab, prompting for taxonomy pills during interactive UI use."""
        editor = self.secondary_tab_widget.get_editor_at(index)
        if not editor:
            return False
        self.ensure_editor_loaded(editor)
        assignments = self._prompt_archive_taxonomy_assignments(editor, prompt_taxonomy=prompt_taxonomy)
        if assignments is None:
            return False
        if not self._save_before_archive(editor.scratchpad_id):
            return False
        self._finalize_archived_taxonomy(editor.scratchpad_id, assignments)
        self._remove_secondary_tab(index, editor.scratchpad_id)
        self.history_drawer.refresh_list()
        self._refresh_history_search_after_archive()
        self._update_related_history_pill()
        self.status_bar.showMessage("✓ Ticket archived to History Drawer", 3000)
        return True

    def _remove_secondary_tab(self, index: int, scratchpad_id: int) -> None:
        """Removes a tab from the secondary pane and collapses split view if empty."""
        if self.toolbar.stopwatch.current_scratchpad_id == scratchpad_id:
            self.toolbar.stopwatch.pause_timer()

        if scratchpad_id in self._debounce_timers:
            self._debounce_timers[scratchpad_id].cancel()
            del self._debounce_timers[scratchpad_id]

        if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
            self.tts_coordinator.stop(scratchpad_id, self.secondary_tab_widget.get_editor_at(index))

        self.placement_manager.remove_ticket(scratchpad_id)
        self.secondary_tab_widget.removeTab(index)
        self._on_tabs_reordered()

        if self.secondary_tab_widget.count() == 0:
            self.close_split_view()

    def _move_tab_between_panes(
        self,
        from_tw: TechPadTabWidget,
        to_tw: TechPadTabWidget,
        index: int,
        target_index: Optional[int] = None,
    ) -> None:
        """Moves a tab from one pane to another without losing state or content."""
        if index < 0 or index >= from_tw.count():
            return
        editor = from_tw.get_editor_at(index)
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        sid = editor.scratchpad_id
        ticket = self.scratchpad_service.get_ticket(sid) or {"id": sid}
        if self.toolbar.stopwatch.current_scratchpad_id == sid:
            ticket["elapsed_seconds"] = self.toolbar.stopwatch.elapsed_seconds

        from_tw.removeTab(index)
        if target_index is not None and 0 <= target_index <= to_tw.count():
            new_idx = to_tw.insert_ticket_tab(
                target_index,
                ticket,
                editor,
                is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
            )
        else:
            new_idx = to_tw.add_ticket_tab(
                ticket,
                editor,
                is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
            )

        to_tw.setCurrentIndex(new_idx)
        editor.setFocus()
        self._on_editor_focused(sid)
        self._on_tabs_reordered()

        # If primary became empty, create a new tab; if secondary became empty, close split view
        if from_tw == self.tab_widget and self.tab_widget.count() == 0:
            self.create_new_tab()
        elif from_tw == self.secondary_tab_widget and self.secondary_tab_widget.count() == 0:
            self.close_split_view()

    def _handle_tab_cross_drag_move(self, from_tw: TechPadTabWidget, source_idx: int, global_pos: QPoint) -> None:
        """Auto-scrolls the destination tab bar when hovering near its edges during cross-pane drag exchange."""
        if not self.secondary_tab_widget.isVisible():
            return

        to_tw = self.tab_widget if from_tw == self.secondary_tab_widget else self.secondary_tab_widget
        to_bar = to_tw.tabBar()

        pos_in_tw = to_tw.mapFromGlobal(global_pos)
        # Check if cursor is roughly within the destination tab bar / header row height
        if -25 <= pos_in_tw.y() <= 45:
            scroll_margin = 85
            if -25 <= pos_in_tw.x() <= scroll_margin:
                to_bar._start_auto_scroll(-1, is_cross_drag=True)
            elif to_tw.width() - scroll_margin <= pos_in_tw.x() <= to_tw.width() + 25:
                to_bar._start_auto_scroll(1, is_cross_drag=True)
            else:
                to_bar._stop_auto_scroll()
        else:
            to_bar._stop_auto_scroll()

    def _handle_tab_cross_drop(self, from_tw: TechPadTabWidget, source_idx: int, global_pos: QPoint) -> None:
        """Handles dropping a dragged tab into the other split view pane or triggering split view."""
        self.tab_widget.tabBar()._stop_auto_scroll()
        self.secondary_tab_widget.tabBar()._stop_auto_scroll()
        if source_idx < 0 or source_idx >= from_tw.count():
            return

        # 1. First resolve destination pane geometrically using global coordinates
        to_tw = None
        if self.secondary_tab_widget.isVisible():
            sec_tl = self.secondary_tab_widget.mapToGlobal(QPoint(0, 0))
            if (
                sec_tl.x() - 10 <= global_pos.x() <= sec_tl.x() + self.secondary_tab_widget.width() + 5
                and sec_tl.y() - 25 <= global_pos.y() <= sec_tl.y() + self.secondary_tab_widget.height() + 25
            ):
                to_tw = self.secondary_tab_widget

        if to_tw is None and self.tab_widget.isVisible():
            tab_tl = self.tab_widget.mapToGlobal(QPoint(0, 0))
            if (
                tab_tl.x() - 5 <= global_pos.x() <= tab_tl.x() + self.tab_widget.width() + 10
                and tab_tl.y() - 25 <= global_pos.y() <= tab_tl.y() + self.tab_widget.height() + 25
            ):
                to_tw = self.tab_widget

        # 2. Fallback to widgetAt parent hierarchy check
        if to_tw is None:
            target_widget = QApplication.widgetAt(global_pos)
            curr = target_widget
            while curr:
                if curr == self.tab_widget:
                    to_tw = self.tab_widget
                    break
                elif curr == self.secondary_tab_widget:
                    to_tw = self.secondary_tab_widget
                    break
                curr = curr.parent()

        # If Split View is not open, check if user dragged tab to the workspace splitter area to open Split View
        if not self.secondary_tab_widget.isVisible():
            splitter_global = self.workspace_splitter.mapToGlobal(QPoint(0, 0))
            splitter_rect = self.workspace_splitter.rect()
            if (
                splitter_global.x() <= global_pos.x() <= splitter_global.x() + splitter_rect.width()
                and splitter_global.y() <= global_pos.y() <= splitter_global.y() + splitter_rect.height()
            ):
                editor = from_tw.get_editor_at(source_idx)
                if editor:
                    self.open_split_view(target_scratchpad_id=editor.scratchpad_id)
            return

        # If dropped over the other tab widget pane:
        if to_tw and to_tw != from_tw:
            target_index = self._calculate_tab_insert_index(to_tw, global_pos)
            self._move_tab_between_panes(from_tw, to_tw, source_idx, target_index=target_index)

    def _calculate_tab_insert_index(self, target_tw: TechPadTabWidget, global_pos: QPoint) -> int:
        """Determines the target insert index in the destination tab widget based on drop coordinates."""
        bar = target_tw.tabBar()
        pos_in_bar = bar.mapFromGlobal(global_pos)
        pos_in_tw = target_tw.mapFromGlobal(global_pos)

        # Check if cursor is roughly within tab bar vertical bounds (+/- 35px)
        if -25 <= pos_in_bar.y() <= bar.height() + 35 or -25 <= pos_in_tw.y() <= 45:
            idx = bar.tabAt(pos_in_bar)
            if idx >= 0:
                rect = bar.tabRect(idx)
                if pos_in_bar.x() > rect.center().x():
                    return idx + 1
                return idx
            for i in range(target_tw.count()):
                r = bar.tabRect(i)
                if r.left() <= pos_in_bar.x() <= r.right():
                    if pos_in_bar.x() > r.center().x():
                        return i + 1
                    return i
            # If to the left of all tabs in the bar or over left arrow
            if pos_in_bar.x() <= 0 or pos_in_tw.x() <= 40:
                return 0
            # If to the right of all tabs in the bar
            if pos_in_bar.x() > 0 or pos_in_tw.x() >= target_tw.width() - 40:
                return target_tw.count()

        # Dropped into the editor area: insert as active tab at the end
        return target_tw.count()

    def _toggle_split_view(self) -> None:
        """Toggles side-by-side split view mode."""
        active_ed = self._get_underlying_tab_editor()
        if active_ed is not None and self.m365_diagnosis_service.get_latest_record(str(active_ed.scratchpad_id)) is not None:
            actions.append(
                (
                    "M365: Insert Diagnosis Note into Active Ticket",
                    "Synthesize and insert structured PASS/FAIL/WARN diagnosis from linked M365 output",
                    self._insert_m365_diagnosis_note,
                )
            )
        if self.is_split_view_active:
            self.close_split_view()
        else:
            self.open_split_view()

    def open_split_view(self, target_scratchpad_id: Optional[int] = None) -> None:
        """Enables split view mode and restores the Split sidebar."""
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()
        self._user_split_view_active = True

        if self.secondary_tab_widget.count() > 0:
            if target_scratchpad_id is not None:
                for i in range(self.secondary_tab_widget.count()):
                    ed = self.secondary_tab_widget.get_editor_at(i)
                    if ed and ed.scratchpad_id == target_scratchpad_id:
                        self.secondary_tab_widget.setCurrentIndex(i)
                        break
                else:
                    for i in range(self.tab_widget.count()):
                        ed = self.tab_widget.get_editor_at(i)
                        if ed and ed.scratchpad_id == target_scratchpad_id:
                            self._move_tab_between_panes(self.tab_widget, self.secondary_tab_widget, i)
                            break
                    else:
                        ticket = self.scratchpad_service.get_ticket(target_scratchpad_id)
                        if ticket:
                            if ticket.get("status") == "archived":
                                ticket = self.scratchpad_service.restore_ticket(target_scratchpad_id)
                            editor = self._create_editor(ticket["id"], ticket.get("content_html", ""))
                            idx = self.secondary_tab_widget.add_ticket_tab(
                                ticket,
                                editor,
                                is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                                contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
                            )
                            self.secondary_tab_widget.setCurrentIndex(idx)
        else:
            if target_scratchpad_id is not None:
                moved = False
                for i in range(self.tab_widget.count()):
                    ed = self.tab_widget.get_editor_at(i)
                    if ed and ed.scratchpad_id == target_scratchpad_id:
                        self._move_tab_between_panes(self.tab_widget, self.secondary_tab_widget, i)
                        moved = True
                        break
                if not moved:
                    ticket = self.scratchpad_service.get_ticket(target_scratchpad_id)
                    if ticket:
                        if ticket.get("status") == "archived":
                            ticket = self.scratchpad_service.restore_ticket(target_scratchpad_id)
                        editor = self._create_editor(ticket["id"], ticket.get("content_html", ""))
                        self.secondary_tab_widget.add_ticket_tab(
                            ticket,
                            editor,
                            is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
                            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
                        )
            elif self.tab_widget.count() > 1:
                curr_idx = self.tab_widget.currentIndex()
                move_idx = curr_idx + 1 if curr_idx + 1 < self.tab_widget.count() else curr_idx - 1
                self._move_tab_between_panes(self.tab_widget, self.secondary_tab_widget, move_idx)
            else:
                self._create_new_secondary_tab()

        if self.width() < 750:
            self._split_auto_single_pane = True
            self._compact_active_pane = 0
            self.secondary_tab_widget.show()
            self.tab_widget.hide()
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(True)
                self.btn_switch_split_pane.setText("⇋ Pane 1/2 (Alt+Shift+Z)")
        else:
            self._split_auto_single_pane = False
            self.tab_widget.show()
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(False)
            total_w = self.workspace_splitter.width() or self.width() or 1000
            saved_sizes = getattr(self, "_saved_splitter_sizes", None)
            if saved_sizes and len(saved_sizes) == 2 and all(s >= 100 for s in saved_sizes):
                final_sizes = list(saved_sizes)
            else:
                sidebar_w = min(400, max(250, total_w // 3))
                final_sizes = [sidebar_w, total_w - sidebar_w]

            def _apply_final_sizes(sizes=final_sizes) -> None:
                self.workspace_splitter.setSizes(sizes)

            if self.secondary_tab_widget.isHidden() and self._split_transition.animation_allowed():
                # Slide the Split sidebar out; exact proportions are applied when it settles
                self._split_transition.show_panel(target_width=final_sizes[0], on_finished=_apply_final_sizes)
            else:
                self._split_transition.cancel()
                self.secondary_tab_widget.show()
                _apply_final_sizes()

        self.toolbar.btn_split.setChecked(True)
        self.toolbar.set_split_export_actions_enabled(True)
        self.btn_toggle_split.setText("▭")
        self.btn_toggle_split.setAccessibleName("Single View")

        sec_editor = self.secondary_tab_widget.get_current_editor()
        if sec_editor:
            self.ensure_editor_loaded(sec_editor)
            sec_editor.setFocus()
            self._on_editor_focused(sec_editor.scratchpad_id)

        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.on_panes_changed()
        self._on_tabs_reordered()

    def close_split_view(self) -> None:
        """Hides secondary (split) pane without moving or evicting its tabs."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()
        was_single_pane = self._split_auto_single_pane
        self._user_split_view_active = False
        self._split_auto_single_pane = False
        self._compact_active_pane = 0
        if hasattr(self, "btn_switch_split_pane"):
            self.btn_switch_split_pane.setVisible(False)

        # Do NOT move or consolidate secondary tabs into primary tab widget!
        # Secondary tabs remain safely in secondary_tab_widget so their placement is preserved.
        if (
            not was_single_pane
            and not self.is_mini_hud
            and self.secondary_tab_widget.isVisible()
            and self._split_transition.animation_allowed()
        ):
            # Slide the Split sidebar closed, then restore its remembered splitter size
            before = self.workspace_splitter.sizes()
            if len(before) == 2 and all(s >= 50 for s in before):
                self._saved_splitter_sizes = list(before)
            self._split_transition.hide_panel(
                on_finished=lambda sizes=list(before): (
                    self.workspace_splitter.setSizes(sizes) if all(s > 0 for s in sizes) else None
                )
            )
        else:
            self._split_transition.cancel()
            self.secondary_tab_widget.hide()
        self.tab_widget.show()

        if hasattr(self, "toolbar") and hasattr(self.toolbar, "btn_split"):
            self.toolbar.btn_split.setChecked(False)
        if hasattr(self, "toolbar") and hasattr(self.toolbar, "set_split_export_actions_enabled"):
            self.toolbar.set_split_export_actions_enabled(False)
        if hasattr(self, "btn_toggle_split"):
            self.btn_toggle_split.setText("◫")
            self.btn_toggle_split.setAccessibleName("Toggle Split View")

        prim_editor = self.tab_widget.get_current_editor()
        if prim_editor:
            prim_editor.setFocus()
            self._on_editor_focused(prim_editor.scratchpad_id)

        self._save_session_state()

    @property
    def is_mini_hud(self) -> bool:
        """Returns True if the application is currently in Always-on-Top Mini-HUD mode."""
        return getattr(self, "_is_mini_hud", False)

    def toggle_mini_hud_mode(self) -> None:
        """Toggles between normal workspace and Always-on-Top Mini-HUD mode."""
        if self.is_mini_hud:
            self._disable_mini_hud()
        else:
            self._enable_mini_hud()

    def _enable_mini_hud(self) -> None:
        """Enables Always-on-Top Mini-HUD mode: compact floating HUD pinned to top."""
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()

        # 1. Preserve normal workspace state
        self._saved_normal_geometry = self.saveGeometry()
        self._saved_was_maximized = self.isMaximized()
        self._saved_drawer_visible = self.history_drawer.isVisible()
        self._saved_split_visible = not self.secondary_tab_widget.isHidden()

        if self._saved_was_maximized:
            self.showNormal()

        self._is_mini_hud = True

        # 2. Keep both T-Notes toolbars visible in HUD mode; hide drawer/M365-only clutter
        if self.is_m365_workspace:
            self.toolbar.hide()
            self.toolbar.secondary_toolbar.hide()
        else:
            self.toolbar.show()
            self.toolbar.secondary_toolbar.show()
        if self._saved_drawer_visible:
            self.history_drawer.hide()

        # 3. Ensure an editor pane remains visible in Mini-HUD
        if self.is_m365_workspace:
            self._saved_split_active = getattr(self, "_notes_split_active", False)
            self._saved_split_visible = self._notes_visibility.get(self.secondary_tab_widget, False)
        else:
            self._saved_split_active = self.is_split_view_active
            self._saved_split_visible = not self.secondary_tab_widget.isHidden()
        self._saved_compact_pane = getattr(self, "_compact_active_pane", 0)
        self.secondary_tab_widget.hide()
        self.tab_widget.show()
        hud_editor = self.tab_widget.get_current_editor()

        # 4. Ensure left-side status bar buttons (HUD, M365 Launcher / T-Notes, Split, History) remain visible at same left emplacement
        if hasattr(self, "btn_status_hud"):
            self.btn_status_hud.setText("📌")
            self.btn_status_hud.setToolTip("Exit Always-on-Top Mini-HUD (Alt+T)")
            self.btn_status_hud.setAccessibleName("Exit Mini-HUD")
            self.btn_status_hud.setVisible(True)
        if hasattr(self, "btn_m365"):
            if self.is_m365_workspace:
                self.btn_m365.setText("📝")
                self.btn_m365.setToolTip("Return to T-Notes (Alt+F8)")
                self.btn_m365.setAccessibleName("T-Notes")
            else:
                self.btn_m365.setText("🪟")
                self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
                self.btn_m365.setAccessibleName("M365 Launcher")
            self.btn_m365.setEnabled(True)
            self.btn_m365.setVisible(True)
        self._update_module_status_bar_buttons()

        # 5. Show HUD tab navigation arrows on tabs bar if in Notes workspace
        if hasattr(self, "tab_widget"):
            self.tab_widget.set_hud_nav_arrows_visible(not self.is_m365_workspace)

        # 6. Enable Always-on-Top and position as right sidebar with longer height
        self.setMinimumSize(340, 200)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.show()

        screen = self._get_hud_screen()
        if screen:
            avail = screen.availableGeometry()
            frame = self.frameGeometry()
            geo = self.geometry()
            extra_h = max(0, frame.height() - geo.height())
            title_h = max(0, geo.y() - frame.y())
            if title_h == 0 and extra_h > 0:
                title_h = extra_h

            sidebar_width = min(440, avail.width())
            sidebar_height = max(200, avail.height() - extra_h)
            sidebar_x = avail.x() + avail.width() - sidebar_width
            sidebar_y = avail.y() + title_h
            self.setMaximumHeight(avail.height() - extra_h)
            self.setGeometry(sidebar_x, sidebar_y, sidebar_width, sidebar_height)
        else:
            self.resize(440, 700)

        if not self.is_m365_workspace:
            self.toolbar.check_responsive_mode(self.width())

        # 7. Update HUD window title with active ticket info or M365
        if self.is_m365_workspace:
            self.setWindowTitle(f"📌 [HUD] {APP_NAME} — M365 Launcher")
        else:
            t_label = ""
            if hud_editor:
                ticket = self.scratchpad_service.get_ticket(hud_editor.scratchpad_id)
                if ticket:
                    t_num = ticket.get("ticket_number", "")
                    client = ticket.get("client_name", "")
                    t_label = f" — #{t_num}" + (f" ({client})" if client else "")
            self.setWindowTitle(f"📌 [HUD] {APP_NAME}{t_label}")

        # 8. Update UI controls & status bar feedback
        self.toolbar.set_mini_hud_state(True)
        if hasattr(self, "btn_status_hud"):
            self.btn_status_hud.setText("📌")
            self.btn_status_hud.setToolTip("Exit Always-on-Top Mini-HUD (Alt+T)")
            self.btn_status_hud.setAccessibleName("Exit Mini-HUD")
            self.btn_status_hud.show()
        self.status_bar.showMessage("📌 Mini-HUD Mode Active (Always-on-Top) — Press Alt+T to restore", 3500)

        self.show()
        if self.is_m365_workspace:
            self._activate_and_focus(self.m365_workspace.back_button)
        else:
            self._activate_and_focus(hud_editor)

    def _disable_mini_hud(self) -> None:
        """Disables Mini-HUD mode and restores standard full workspace geometry."""
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()

        self._is_mini_hud = False

        # 1. Disable Always-on-Top and restore workspace-specific minimum size
        self.setWindowFlag(Qt.WindowStaysOnTopHint, False)
        self.setMaximumHeight(16777215)
        if self.is_m365_workspace:
            self.setMinimumSize(640, 380)
        else:
            self.setMinimumSize(660, 400)

        # 2. Restore previous window geometry within available screen bounds
        if getattr(self, "_saved_was_maximized", False):
            self.showMaximized()
        elif getattr(self, "_saved_normal_geometry", None):
            self.restoreGeometry(self._saved_normal_geometry)
            self._clamp_geometry_to_screen()

        # 3. Restore visibility of toolbar, drawer, and split view
        if not self.is_m365_workspace:
            self.toolbar.show()
            self.toolbar.secondary_toolbar.show()
            if getattr(self, "_saved_drawer_visible", False):
                if not self.history_auto_collapsed:
                    self.history_drawer.show()

        # Ensure left-side status bar buttons remain visible in normal mode
        if hasattr(self, "btn_status_hud"):
            self.btn_status_hud.setText("📌")
            self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
            self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
            self.btn_status_hud.setVisible(True)
        if hasattr(self, "btn_m365"):
            if self.is_m365_workspace:
                self.btn_m365.setText("📝")
                self.btn_m365.setToolTip("Return to T-Notes (Alt+F8)")
                self.btn_m365.setAccessibleName("T-Notes")
            else:
                self.btn_m365.setText("🪟")
                self.btn_m365.setToolTip("M365 Launcher (Alt+F8)")
                self.btn_m365.setAccessibleName("M365 Launcher")
            self.btn_m365.setEnabled(True)
            self.btn_m365.setVisible(True)
        self._update_module_status_bar_buttons()

        # Hide HUD tab navigation arrows on tabs bar
        if hasattr(self, "tab_widget"):
            self.tab_widget.set_hud_nav_arrows_visible(False)

        if not self.is_m365_workspace:
            # Restore Split View
            if getattr(self, "_saved_split_active", False) or getattr(self, "_saved_split_visible", False):
                self._user_split_view_active = True
                if self.width() < 750:
                    self._split_auto_single_pane = True
                    if getattr(self, "_saved_compact_pane", 0) == 1:
                        self.tab_widget.hide()
                        self.secondary_tab_widget.show()
                        self._compact_active_pane = 1
                    else:
                        self.secondary_tab_widget.hide()
                        self.tab_widget.show()
                        self._compact_active_pane = 0
                    if hasattr(self, "btn_switch_split_pane"):
                        self.btn_switch_split_pane.setVisible(True)
                        self.btn_switch_split_pane.setText(f"⇋ Pane {self._compact_active_pane + 1}/2 (Alt+Shift+Z)")
                else:
                    self._split_auto_single_pane = False
                    self.tab_widget.show()
                    self.secondary_tab_widget.show()
                    if hasattr(self, "btn_switch_split_pane"):
                        self.btn_switch_split_pane.setVisible(False)
            else:
                self._user_split_view_active = False
                self._split_auto_single_pane = False
                self.tab_widget.show()
                self.secondary_tab_widget.hide()
                if hasattr(self, "btn_switch_split_pane"):
                    self.btn_switch_split_pane.setVisible(False)
            self._check_responsive_layout(self.width())
        self.toolbar.set_split_export_actions_enabled(self.is_split_view_active)

        # 4. Restore window title and UI controls
        if not self.is_m365_workspace:
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} — Technician Scratchpad")
        else:
            self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} — M365 Launcher")
        self.toolbar.set_mini_hud_state(False)
        if hasattr(self, "btn_status_hud"):
            self.btn_status_hud.setText("📌")
            self.btn_status_hud.setToolTip("Always-on-Top Mini-HUD (Alt+T)")
            self.btn_status_hud.setAccessibleName("Always-on-Top Mini-HUD")
            self.btn_status_hud.show()
        self.status_bar.showMessage("✓ Restored Normal Workspace", 3000)

        self.show()
        self._activate_and_focus(self._get_active_editor())

    def _duplicate_detached_editor(
        self,
        editor: Optional[TechPadEditor],
        *,
        pane_slot: Optional[str] = None,
    ) -> Optional[dict]:
        """Duplicates a detached ticket (including images) directly into the same detached pane."""
        if editor is None:
            return None
        detached_win = self._detached_window
        if detached_win is None:
            return None

        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        new_ticket = self.scratchpad_service.create_ticket(
            ticket_number=f"{ticket.get('ticket_number', 'T-100')}-COPY",
            client_name=ticket.get("client_name", ""),
            title=f"Copy of {ticket.get('title', '')}" if ticket.get("title") else "Copied Ticket",
            content_html=editor.toHtml(),
        )
        images = self.image_service.repo.get_images_for_scratchpad(editor.scratchpad_id)
        for img_name, img_data in images.items():
            self.image_service.repo.save_image(new_ticket["id"], img_name, img_data)

        target_slot = DETACHED_SPLIT if pane_slot == DETACHED_SPLIT else DETACHED_LEFT
        prim_ids = [
            sid
            for i in range(self.tab_widget.count())
            if (sid := self.tab_widget.get_scratchpad_id_at(i)) is not None
        ]
        self.placement_manager.record_detachment(
            new_ticket["id"],
            MAIN_LEFT,
            prim_ids,
            target_slot=target_slot,
        )
        new_editor = self._create_editor(new_ticket["id"], new_ticket.get("content_html", ""))
        if target_slot == DETACHED_SPLIT:
            detached_win.add_detached_split_editor(new_ticket, new_editor)
        else:
            detached_win.add_detached_editor(new_ticket, new_editor)
        self._on_tabs_reordered()
        detached_win.status_bar.showMessage(f"✓ Duplicated ticket as #{new_ticket['ticket_number']}", 3000)
        return new_ticket

    def _move_detached_ticket_between_panes(self, scratchpad_id: int, target_slot: str) -> bool:
        """Transfers an already-detached ticket between DETACHED_LEFT and DETACHED_SPLIT."""
        detached_win = self._detached_window
        if detached_win is None:
            return False
        if target_slot == DETACHED_SPLIT:
            return self.move_ticket_to_detached_split(scratchpad_id)
        if target_slot != DETACHED_LEFT:
            return False

        editor, tw, idx = self._find_editor_by_id(scratchpad_id)
        if editor is None or tw is not detached_win.secondary_tab_widget:
            return False
        self._execute_save(scratchpad_id)
        detached_win.secondary_tab_widget.removeTab(idx)
        if detached_win.secondary_tab_widget.count() == 0:
            detached_win.left_pane_stack.hide()
            detached_win._active_pane = DETACHED_LEFT
        ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {"id": scratchpad_id}
        self.placement_manager.set_slot(scratchpad_id, DETACHED_LEFT)
        detached_win.add_detached_editor(ticket, editor)
        self._on_tabs_reordered()
        return True

    def _duplicate_tab(self, index: int) -> None:
        """Duplicates a ticket scratchpad and its embedded images."""
        editor = self.tab_widget.get_editor_at(index)
        if not editor:
            return

        self._execute_save(editor.scratchpad_id)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        new_ticket = self.scratchpad_service.create_ticket(
            ticket_number=f"{ticket.get('ticket_number', 'T-100')}-COPY",
            client_name=ticket.get("client_name", ""),
            title=f"Copy of {ticket.get('title', '')}" if ticket.get("title") else "Copied Ticket",
            content_html=editor.toHtml(),
        )

        # Duplicate associated image BLOBs
        images = self.image_service.repo.get_images_for_scratchpad(editor.scratchpad_id)
        for img_name, img_data in images.items():
            self.image_service.repo.save_image(new_ticket["id"], img_name, img_data)

        new_editor = self._create_editor(new_ticket["id"], new_ticket.get("content_html", ""))
        idx = self.tab_widget.add_ticket_tab(
            new_ticket,
            new_editor,
            is_vip_requester=self._is_ticket_vip(new_editor.scratchpad_id),
            contact_lines=self._get_ticket_contact_tooltip_lines(new_editor.scratchpad_id),
        )
        self.tab_widget.setCurrentIndex(idx)
        self._on_tabs_reordered()
        self.status_bar.showMessage(f"✓ Duplicated ticket as #{new_ticket['ticket_number']}", 3000)

    def _save_before_archive(self, scratchpad_id: int) -> bool:
        """Archive only after the live snapshot commits, including idle dirty tickets."""
        try:
            self._execute_save(scratchpad_id)
            if scratchpad_id in self._dirty_scratchpad_ids:
                raise RuntimeError("Ticket remains dirty")
            self.scratchpad_service.archive_ticket(scratchpad_id)
        except Exception:
            self.set_save_status("Save Failed", is_saved=False)
            self.status_bar.showMessage("Save Failed — archive cancelled; note retained. Retry with Ctrl+S, then Archive.", 10000)
            return False
        return True

    def _should_prompt_archive_taxonomy(self, prompt_taxonomy: Optional[bool] = None) -> bool:
        if prompt_taxonomy is not None:
            return bool(prompt_taxonomy)
        if self.isVisible():
            return True
        return ArchiveTaxonomyDialog.exec is not QDialog.exec

    def _reload_guideit_bridge_views(self) -> None:
        """Reload GuideIT taxonomy & History filters across both Main and Detached windows."""
        if getattr(self, "guideit_bridge_service", None) is not None:
            self.guideit_bridge_service.load_taxonomy(use_cache=False)
        if getattr(self, "history_search_page", None) is not None:
            self.history_search_page._reload_taxonomy_filters()
            self.history_search_page._run_fresh_search()
        if getattr(self, "history_drawer", None) is not None:
            self.history_drawer.reload_tag_filter()
            self.history_drawer.refresh_list()
        detached = getattr(self, "_detached_window", None)
        if detached is not None:
            detached.reload_guideit_bridge_views()

    def _open_in_guideit(
        self,
        *,
        target_editor: Optional[TechPadEditor] = None,
        domain_id: Optional[str] = None,
        search_query: Optional[str] = None,
    ) -> tuple[bool, str]:
        """Launch GuideIT Master decoupled via detached subprocess.Popen."""
        ed = target_editor or self._get_active_editor()
        resolved_dom = domain_id
        resolved_search = search_query
        if resolved_dom is None and ed is not None and hasattr(ed, "scratchpad_id"):
            ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id) or {}
            title = str(ticket.get("title", "") or "")
            saved_tax = []
            try:
                saved_tax = list(self.scratchpad_service.get_ticket_taxonomy(ed.scratchpad_id))
            except Exception:
                saved_tax = []
            if saved_tax:
                dom_ids = [str(r["slug"]) for r in saved_tax if r.get("axis") == "domain" and r.get("slug")]
                plat_ids = [str(r["slug"]) for r in saved_tax if r.get("axis") == "platform" and r.get("slug")]
            else:
                sug = suggest_taxonomy_for_text(
                    title=title,
                    body=ed.toPlainText(),
                    conn=self._get_history_db_conn(),
                    max_per_axis=2,
                )
                dom_ids = [str(item["slug"]) for item in sug.get("domain", ()) if item.get("slug")]
                plat_ids = [str(item["slug"]) for item in sug.get("platform", ()) if item.get("slug")]
            resolved_dom, resolved_search = resolve_guideit_launch_hint(
                dom_ids,
                plat_ids,
                fallback_query=resolved_search if resolved_search is not None else title,
            )
        ok, msg = self.guideit_bridge_service.open_in_guideit(
            domain_id=resolved_dom,
            search_query=resolved_search,
        )
        if hasattr(self, "status_bar") and self.status_bar is not None:
            self.status_bar.showMessage(msg, 4500)
        return ok, msg

    def _archive_detached_ticket_from_window(
        self,
        scratchpad_id: int,
        assignments: Sequence[dict[str, object]],
        *,
        extra_nodes: Optional[Sequence[dict[str, object]]] = None,
    ) -> bool:
        """Archive a ticket currently living in DetachedTicketWindow using Main's save barrier."""
        if not self._save_before_archive(scratchpad_id):
            return False
        self._finalize_archived_taxonomy(
            scratchpad_id,
            assignments,
            extra_nodes=extra_nodes,
        )
        self.placement_manager.remove_ticket(scratchpad_id)
        if getattr(self, "history_drawer", None) is not None:
            self.history_drawer.refresh_list()
        self._refresh_history_search_after_archive()
        self._update_related_history_pill()
        return True

    def _collect_auto_taxonomy_assignments(
        self,
        scratchpad_id: int,
        *,
        body_text: str = "",
        min_score: float = 1.5,
    ) -> list[dict[str, object]]:
        ticket = self.scratchpad_service.get_ticket(scratchpad_id) or {}
        title = str(ticket.get("title", "") or "")
        conn = self._get_history_db_conn()
        existing_saved: list[dict[str, object]] = []
        try:
            existing_saved = list(self.scratchpad_service.get_ticket_taxonomy(scratchpad_id))
        except Exception:
            existing_saved = []
        covered_axes = {str(r.get("axis", "")).strip() for r in existing_saved if r.get("axis")}
        assignments: list[dict[str, object]] = [
            {
                "slug": str(r["slug"]),
                "source": str(r.get("source", "manual")),
                "confidence": float(r.get("confidence", 1.0)),
            }
            for r in existing_saved
            if r.get("slug")
        ]
        suggestions = suggest_taxonomy_for_text(title=title, body=body_text, conn=conn, max_per_axis=2)
        for axis in ("platform", "domain", "symptom", "resolution"):
            if axis in covered_axes:
                continue
            limit = 2 if axis == "platform" else 1
            added = 0
            for item in suggestions.get(axis, ()):
                # Prefer concrete leaf domain nodes over parent-only containers when both match
                if axis == "domain" and item.get("parent_slug") is None:
                    continue
                if float(item.get("score", 0.0)) >= min_score:
                    assignments.append(
                        {
                            "slug": str(item["slug"]),
                            "source": "auto",
                            "confidence": float(item.get("confidence", 0.7)),
                        }
                    )
                    added += 1
                    if added >= limit:
                        break
        return assignments

    def _prompt_archive_taxonomy_assignments(
        self,
        editor: TechPadEditor,
        *,
        prompt_taxonomy: Optional[bool] = None,
    ) -> Optional[list[dict[str, object]]]:
        """Return selected taxonomy assignments, or None if the user cancels archiving."""
        if not self._should_prompt_archive_taxonomy(prompt_taxonomy):
            return self._collect_auto_taxonomy_assignments(
                editor.scratchpad_id,
                body_text=editor.toPlainText(),
            )
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        saved_tax = []
        try:
            saved_tax = list(self.scratchpad_service.get_ticket_taxonomy(editor.scratchpad_id))
        except Exception:
            saved_tax = []
        dlg = ArchiveTaxonomyDialog(
            ticket_id=editor.scratchpad_id,
            ticket_number=str(ticket.get("ticket_number", "") or ""),
            client_name=str(ticket.get("client_name", "") or ""),
            title=str(ticket.get("title", "") or ""),
            body_text=editor.toPlainText(),
            conn=self._get_history_db_conn(),
            scratchpad_service=self.scratchpad_service,
            guideit_bridge_service=self.guideit_bridge_service,
            saved_tags=saved_tax,
            parent=self._resolve_popup_parent(),
        )
        self._last_archive_taxonomy_dialog = dlg
        result = dlg.exec()
        if result != QDialog.DialogCode.Accepted or dlg.outcome == ArchiveTaxonomyDialog.OUTCOME_CANCEL:
            return None
        if dlg.outcome == ArchiveTaxonomyDialog.OUTCOME_ARCHIVE_WITHOUT_TAGS:
            return []
        self._last_archive_extra_nodes = dlg.extra_selector_nodes()
        return dlg.selected_assignments()

    def _finalize_archived_taxonomy(
        self,
        scratchpad_id: int,
        assignments: Sequence[dict[str, object]],
        *,
        replace_existing: bool = True,
        extra_nodes: Optional[Sequence[dict[str, object]]] = None,
    ) -> None:
        try:
            if assignments or replace_existing:
                persist_taxonomy_assignments(
                    self._get_history_db_conn(),
                    scratchpad_id,
                    assignments,
                    replace_existing=replace_existing,
                    extra_nodes=extra_nodes or getattr(self, "_last_archive_extra_nodes", None),
                )
        except Exception:
            pass
        finally:
            self._last_archive_extra_nodes = None

    def _refresh_history_search_after_archive(self) -> None:
        if hasattr(self, "history_search_page"):
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()
            self.history_search_page.start_background_indexing()

    def _archive_tab(self, index: int, *, prompt_taxonomy: Optional[bool] = None) -> bool:
        """Archives a primary tab, prompting for taxonomy pills during interactive UI use."""
        editor = self.tab_widget.get_editor_at(index)
        if not editor:
            return False
        self.ensure_editor_loaded(editor)
        assignments = self._prompt_archive_taxonomy_assignments(editor, prompt_taxonomy=prompt_taxonomy)
        if assignments is None:
            return False
        if not self._save_before_archive(editor.scratchpad_id):
            return False
        self._finalize_archived_taxonomy(editor.scratchpad_id, assignments)
        self._remove_tab(index, editor.scratchpad_id)
        self.history_drawer.refresh_list()
        self._refresh_history_search_after_archive()
        self._update_related_history_pill()
        self.status_bar.showMessage("✓ Ticket archived to History Drawer", 3000)
        return True

    def _copy_tab_formatted_note_from(self, tab_widget: TechPadTabWidget, index: int) -> None:
        """Copies the entire note of a specific tab with rich formatting, colors, and embedded images."""
        editor = tab_widget.get_editor_at(index)
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        editor.copy_formatted_note()
        self.status_bar.showMessage("✓ Copied formatted note (rich text & images) to clipboard!", 3500)

    def _copy_tab_note(self, index: int) -> None:
        """Copies formatted plain text / Markdown note of a primary tab to clipboard."""
        self._copy_tab_note_from(self.tab_widget, index)

    def _copy_tab_note_from(self, tab_widget: TechPadTabWidget, index: int) -> None:
        """Copies formatted plain text / Markdown note of a specific tab to clipboard."""
        editor = tab_widget.get_editor_at(index)
        if not editor:
            return
        self.ensure_editor_loaded(editor)
        self._execute_save(editor.scratchpad_id)
        clean_text = self.scratchpad_service.export_as_plain_ticket_note(editor.scratchpad_id)
        QApplication.clipboard().setText(clean_text)
        self.status_bar.showMessage("✓ Copied note to clipboard!", 3500)

    def _close_other_tabs(self, keep_index: int) -> None:
        """Bulk-archives all open tabs except keep_index without per-tab modal prompts."""
        keep_editor = self.tab_widget.get_editor_at(keep_index)
        if not keep_editor:
            return
        keep_id = keep_editor.scratchpad_id

        for i in range(self.tab_widget.count() - 1, -1, -1):
            editor = self.tab_widget.get_editor_at(i)
            if editor and editor.scratchpad_id != keep_id:
                self.ensure_editor_loaded(editor)
                body_text = editor.toPlainText()
                if not self._save_before_archive(editor.scratchpad_id):
                    self.history_drawer.refresh_list()
                    return
                auto_assignments = self._collect_auto_taxonomy_assignments(
                    editor.scratchpad_id,
                    body_text=body_text,
                )
                self._finalize_archived_taxonomy(
                    editor.scratchpad_id,
                    auto_assignments,
                    replace_existing=False,
                )
                self._remove_tab(i, editor.scratchpad_id)

        self.history_drawer.refresh_list()
        self._refresh_history_search_after_archive()
        self._update_related_history_pill()
        self.status_bar.showMessage("✓ Closed and archived other tabs", 3000)
        self.status_bar.showMessage("✓ Closed and archived other tabs", 3000)

    def _on_find_requested(self) -> None:
        """Opens in-editor find bar on active/focused editor."""
        editor = self._resolve_translation_target_editor() or self._get_active_editor()
        if editor and hasattr(editor, "show_find_replace"):
            self.ensure_editor_loaded(editor)
            editor.show_find_replace(replace_mode=False)

    def _on_replace_requested(self) -> None:
        """Opens in-editor find and replace bar in replace mode on active/focused editor."""
        editor = self._resolve_translation_target_editor() or self._get_active_editor()
        if editor and hasattr(editor, "show_find_replace"):
            self.ensure_editor_loaded(editor)
            editor.show_find_replace(replace_mode=True)

    def _get_history_db_conn(self):
        return self.scratchpad_service.repo.db.get_connection()

    @property
    def is_history_search_page(self) -> bool:
        return (
            hasattr(self, "main_stack")
            and hasattr(self, "history_search_page")
            and self.main_stack.currentWidget() is self.history_search_page
        )

    def toggle_history_search_page(self) -> None:
        if self.is_history_search_page:
            self.close_history_search_page()
        else:
            self.open_history_search_page()

    def open_history_search_page(self, refresh_default: bool = True) -> None:
        """Open full-page History Search workspace and tuck away right drawer until closed."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if self.is_company_directory_page:
            self.close_company_directory_page()
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()

        editor = self._get_underlying_tab_editor()
        self.ensure_editor_loaded(editor)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if editor else None
        self.history_search_page.set_active_ticket(
            editor=editor,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        ticket_ed = self.history_search_page.ticket_editor
        if ticket_ed is not None and not getattr(self, "_history_ticket_editor_wired", False):
            ticket_ed.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.selectionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.editor_focused.connect(self._on_editor_focused)
            self._history_ticket_editor_wired = True

        if not self.is_history_search_page:
            if hasattr(self, "_history_transition") and self._history_transition.running:
                was_open = bool(self._history_transition.is_open)
                self._history_transition.cancel()
            elif hasattr(self, "right_history_pane"):
                was_open = (
                    self.right_history_pane.isVisible()
                    if self.isVisible()
                    else (not self.right_history_pane.isHidden())
                )
            else:
                was_open = False
            self._right_pane_was_visible = was_open
            if self._right_pane_was_visible or not self.right_history_pane.isHidden():
                self.right_history_pane.hide()

        self.main_stack.setCurrentWidget(self.history_search_page)
        self.toolbar.set_active_editor(ticket_ed if editor is not None else None)
        if editor is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self._update_telemetry(ticket_ed)
        self.bottom_history_btn.setChecked(True)
        self.toolbar.set_history_button_mode(
            "active_ticket",
            checked=self.history_search_page.ticket_panel_toggle.isChecked(),
        )
        self._update_module_status_bar_buttons(is_m365=False)
        if refresh_default:
            self.history_search_page.refresh_and_focus()

    def close_history_search_page(self) -> None:
        """Return from full-page History Search to the active workspace and restore drawer state."""
        if not self.is_history_search_page:
            self.bottom_history_btn.setChecked(False)
            if not self.is_company_directory_page:
                self.toolbar.set_history_button_mode("history")
            self._update_module_status_bar_buttons(is_m365=self.is_m365_workspace)
            return
        self.main_stack.setCurrentWidget(self.active_workspace_widget)
        self.history_search_page.unbind_active_ticket()
        self.bottom_history_btn.setChecked(False)
        self.toolbar.set_history_button_mode("history")
        editor = self._get_underlying_tab_editor()
        self.toolbar.set_active_editor(editor)
        for pane_ed in (
            self.tab_widget.get_current_editor() if hasattr(self, "tab_widget") else None,
            self.secondary_tab_widget.get_current_editor() if hasattr(self, "secondary_tab_widget") else None,
        ):
            if pane_ed is not None and hasattr(pane_ed, "sync_document_width"):
                pane_ed.sync_document_width()
        if editor:
            self.toolbar.update_format_states(editor.currentCharFormat())
            self._update_telemetry(editor)
            self._update_related_history_pill(editor)
            self._schedule_similar_tickets_refresh()
            editor.setFocus()
        self._update_module_status_bar_buttons(is_m365=False)
        if getattr(self, "_right_pane_was_visible", False):
            self.right_history_pane.show()
            self._right_pane_was_visible = False

    def _is_ticket_vip(self, scratchpad_id: Optional[int]) -> bool:
        if not scratchpad_id or self.scratchpad_service is None:
            return False
        if not hasattr(self.scratchpad_service, "is_ticket_vip_requester"):
            return False
        try:
            return bool(self.scratchpad_service.is_ticket_vip_requester(int(scratchpad_id)))
        except Exception:
            return False

    def _get_ticket_contact_tooltip_lines(self, scratchpad_id: Optional[int]) -> list[str]:
        if not scratchpad_id or self.scratchpad_service is None:
            return []
        if not hasattr(self.scratchpad_service, "get_ticket_contacts_bundle"):
            return []
        try:
            bundle = self.scratchpad_service.get_ticket_contacts_bundle(int(scratchpad_id))
            return format_contacts_tooltip_lines(bundle)
        except Exception:
            return []

    def _send_contact_email_to_m365(self, company_id: str = "", email: str = "") -> None:
        """Populates M365 Launcher target UPN from a contact email without breaking live tenant sessions."""
        clean_email = (email or "").strip()
        if not clean_email:
            return
        if hasattr(self, "m365_workspace") and self.m365_workspace is not None:
            ws = self.m365_workspace
            if company_id and hasattr(ws, "select_company_by_id") and not getattr(ws, "_is_live_connected", False):
                try:
                    ws.select_company_by_id(company_id, self.company_service)
                except Exception:
                    pass
            panel = getattr(ws, "company_panel", None)
            if panel is not None and hasattr(panel, "set_target_values_programmatically"):
                panel.set_target_values_programmatically(upn_value=clean_email)
            elif panel is not None and hasattr(panel, "target_upn"):
                panel.target_upn.setText(clean_email)
                if hasattr(ws, "context_service"):
                    ws.context_service.set_target(clean_email, panel.target_object_id.text())
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(f"⚡ M365 target set to {clean_email}", 3500)

    def _refresh_open_ticket_metadata_from_db(self) -> None:
        """Refreshes open tab titles, VIP badges, and active-ticket status bar after company/contact changes."""
        for tw in (self.tab_widget, self.secondary_tab_widget):
            for i in range(tw.count()):
                ed = tw.get_editor_at(i)
                if ed is None:
                    continue
                ticket = self.scratchpad_service.get_ticket(ed.scratchpad_id)
                if not ticket:
                    continue
                elapsed = (
                    self.toolbar.stopwatch.elapsed_seconds
                    if self.toolbar.stopwatch.current_scratchpad_id == ed.scratchpad_id
                    else (ticket.get("elapsed_seconds", 0) or 0)
                )
                is_vip = self._is_ticket_vip(ed.scratchpad_id)
                tw.update_tab_title(
                    index=i,
                    ticket_number=ticket.get("ticket_number", ""),
                    client_name=ticket.get("client_name", ""),
                    title=ticket.get("title", ""),
                    elapsed_seconds=elapsed,
                    is_vip_requester=is_vip,
                    contact_lines=self._get_ticket_contact_tooltip_lines(ed.scratchpad_id),
                )
                if self._logical_active_scratchpad_id == ed.scratchpad_id:
                    self.lbl_active_info.setText(format_active_ticket_text(ticket))
                    update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), is_vip)

    def _on_companies_changed(self) -> None:
        """Keeps M365 Launcher company selectors and open ticket tabs synced across Main and Detached."""
        self._refresh_open_ticket_metadata_from_db()
        if hasattr(self, "m365_workspace") and hasattr(self.m365_workspace, "refresh_company_directory"):
            self.m365_workspace.refresh_company_directory()
        det = getattr(self, "_detached_window", None)
        if det is not None:
            if hasattr(det, "_refresh_open_ticket_metadata_from_db"):
                det._refresh_open_ticket_metadata_from_db()
            if det.m365_workspace is not None:
                det.m365_workspace.refresh_company_directory()
        self._refresh_all_editors_spellcheck(invalidate_company_cache=True)

    @property
    def is_company_directory_page(self) -> bool:
        return (
            hasattr(self, "main_stack")
            and hasattr(self, "company_directory_page")
            and self.main_stack.currentWidget() is self.company_directory_page
        )

    def toggle_company_directory_page(self) -> None:
        if self.is_company_directory_page:
            self.close_company_directory_page()
        else:
            self.open_company_directory_page()

    def open_company_directory_page(self) -> None:
        """Opens full-page Company Directory workspace cleanly."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if self.is_history_search_page:
            self.close_history_search_page()
        self.flush_all_saves()
        self.m365_workspace.unbind_active_ticket()

        editor = self._get_underlying_tab_editor()
        self.ensure_editor_loaded(editor)
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if editor else None
        self.company_directory_page.set_active_ticket(
            editor=editor,
            ticket_data=ticket,
            scratchpad_service=self.scratchpad_service,
            image_service=self.image_service,
            stopwatch=self.toolbar.stopwatch,
        )
        ticket_ed = self.company_directory_page.ticket_editor
        if ticket_ed is not None and not getattr(self, "_company_ticket_editor_wired", False):
            ticket_ed.currentCharFormatChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.selectionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.cursorPositionChanged.connect(self._schedule_toolbar_format_sync)
            ticket_ed.editor_focused.connect(self._on_editor_focused)
            self._company_ticket_editor_wired = True

        if not self.is_company_directory_page:
            if hasattr(self, "_history_transition") and self._history_transition.running:
                was_open = bool(self._history_transition.is_open)
                self._history_transition.cancel()
            elif hasattr(self, "right_history_pane"):
                was_open = (
                    self.right_history_pane.isVisible()
                    if self.isVisible()
                    else (not self.right_history_pane.isHidden())
                )
            else:
                was_open = False
            self._right_pane_was_visible = was_open
            if self._right_pane_was_visible or (hasattr(self, "right_history_pane") and not self.right_history_pane.isHidden()):
                self.right_history_pane.hide()

        self.main_stack.setCurrentWidget(self.company_directory_page)
        self.toolbar.set_active_editor(ticket_ed if editor is not None else None)
        if editor is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self._update_telemetry(ticket_ed)
        self.btn_companies.setChecked(True)
        self.toolbar.set_history_button_mode(
            "active_ticket",
            checked=self.company_directory_page.ticket_panel_toggle.isChecked(),
        )
        self._update_module_status_bar_buttons(is_m365=False)
        self.company_directory_page.refresh_and_focus()
        if ticket:
            self.company_directory_page.select_company_for_ticket(ticket)

    def close_company_directory_page(self) -> None:
        """Returns from Company Directory to Notes and restores editor textWidth()."""
        if not self.is_company_directory_page:
            if hasattr(self, "btn_companies"):
                self.btn_companies.setChecked(False)
            if not self.is_history_search_page:
                self.toolbar.set_history_button_mode("history")
            self._update_module_status_bar_buttons(is_m365=self.is_m365_workspace)
            return
        self.main_stack.setCurrentWidget(self.active_workspace_widget)
        self.company_directory_page.unbind_active_ticket()
        self.btn_companies.setChecked(False)
        self.toolbar.set_history_button_mode("history")
        editor = self._get_underlying_tab_editor()
        self.toolbar.set_active_editor(editor)
        for pane_ed in (
            self.tab_widget.get_current_editor() if hasattr(self, "tab_widget") else None,
            self.secondary_tab_widget.get_current_editor() if hasattr(self, "secondary_tab_widget") else None,
        ):
            if pane_ed is not None and hasattr(pane_ed, "sync_document_width"):
                pane_ed.sync_document_width()
        if editor:
            self.toolbar.update_format_states(editor.currentCharFormat())
            self._update_telemetry(editor)
            self._update_related_history_pill(editor)
            self._schedule_similar_tickets_refresh()
            editor.setFocus()
        self._update_module_status_bar_buttons(is_m365=False)
        if getattr(self, "_right_pane_was_visible", False):
            self.right_history_pane.show()
            self._right_pane_was_visible = False

    def _on_m365_link_company_to_active_ticket(self, company_id: str, company_name: str) -> None:
        """Links a company selected/suggested inside M365 Launcher to Main T-Notes' active ticket."""
        self._assign_company_to_active_ticket(company_name, company_id=company_id or None)

    def _assign_company_to_active_ticket(
        self,
        company_name: str,
        *,
        company_id: Optional[str] = None,
    ) -> None:
        """Assigns selected Company Directory client to Main T-Notes' active ticket."""
        editor = self._get_underlying_tab_editor()
        if editor is None:
            return
        _, tw, idx = self._find_editor_by_id(editor.scratchpad_id)
        if tw not in (self.tab_widget, self.secondary_tab_widget) or idx < 0:
            return
        ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {}
        t_num = ticket.get("ticket_number", "")
        title = ticket.get("title", "")
        matched = None
        if getattr(self, "company_service", None) is not None:
            if company_id:
                matched = self.company_service.get_company(company_id)
            if matched is None and company_name:
                matched = self.company_service.get_company_by_name(company_name)
        canonical_name = matched["display_name"] if matched is not None else company_name
        self.scratchpad_service.update_metadata(
            scratchpad_id=editor.scratchpad_id,
            ticket_number=t_num,
            client_name=canonical_name,
            title=title,
            company_id=matched["company_id"] if matched is not None else None,
        )
        elapsed = (
            self.toolbar.stopwatch.elapsed_seconds
            if self.toolbar.stopwatch.current_scratchpad_id == editor.scratchpad_id
            else (ticket.get("elapsed_seconds", 0) or 0)
        )
        is_vip = self._is_ticket_vip(editor.scratchpad_id)
        tw.update_tab_title(
            index=idx,
            ticket_number=t_num,
            client_name=canonical_name,
            title=title,
            elapsed_seconds=elapsed,
            is_vip_requester=is_vip,
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        updated_ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) or {
            "id": editor.scratchpad_id,
            "ticket_number": t_num,
            "client_name": canonical_name,
            "title": title,
            "company_id": matched["company_id"] if matched is not None else None,
        }
        self.lbl_active_info.setText(format_active_ticket_text(updated_ticket))
        update_vip_badge_pill(getattr(self, "lbl_vip_badge", None), is_vip)
        if hasattr(self, "company_directory_page"):
            self.company_directory_page.refresh_active_ticket_metadata(updated_ticket)
            self.company_directory_page.refresh_list(preserve_selection=True)
        if hasattr(self, "history_search_page") and self.is_history_search_page:
            self.history_search_page.refresh_active_ticket_metadata(updated_ticket)
        if hasattr(self, "m365_workspace") and self.is_m365_workspace:
            if hasattr(self.m365_workspace, "ticket_sidebar"):
                self.m365_workspace.ticket_sidebar.refresh_metadata(updated_ticket)
            self.m365_workspace.sync_company_from_active_ticket(updated_ticket)
        editor.refresh_spellcheck_company_context()
        self.status_bar.showMessage(f"✓ Set active ticket client to '{canonical_name}'", 3500)

    def _sync_open_page_active_ticket(self, editor: Optional[TechPadEditor] = None) -> None:
        """Keeps an open History or Company Directory sidebar bound to Main T-Notes' active ticket."""
        if not (self.is_history_search_page or self.is_company_directory_page):
            return
        if editor is None:
            editor = self._get_underlying_tab_editor()
        if editor is not None:
            self.ensure_editor_loaded(editor)
            ticket = self.scratchpad_service.get_ticket(editor.scratchpad_id) if self.scratchpad_service else None
        else:
            ticket = None
        page = self.history_search_page if self.is_history_search_page else self.company_directory_page
        if getattr(page, "_active_editor", None) is editor:
            page.refresh_active_ticket_metadata(ticket)
        else:
            page.set_active_ticket(
                editor=editor,
                ticket_data=ticket,
                scratchpad_service=self.scratchpad_service,
                image_service=self.image_service,
                stopwatch=self.toolbar.stopwatch,
            )
        ticket_ed = getattr(page, "ticket_editor", None)
        self.toolbar.set_active_editor(ticket_ed if editor is not None else None)
        if editor is not None and ticket_ed is not None:
            self.toolbar.update_format_states(ticket_ed.currentCharFormat())
            self._update_telemetry(ticket_ed)

    def _open_m365_for_company(self, company_id: str) -> None:
        """Navigates from Company Directory to M365 Launcher with the selected company pre-selected."""
        self.close_company_directory_page()
        if self.show_m365_workspace():
            self.m365_workspace.select_company_by_id(company_id, self.company_service)

    def _focus_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Company Directory and focuses the chosen active tab in Main or Detached."""
        self.close_company_directory_page()
        ed, tw, idx = self._find_editor_by_id(scratchpad_id)
        if ed is None or idx < 0:
            return
        if tw in (self.tab_widget, self.secondary_tab_widget):
            if tw is self.secondary_tab_widget and self.secondary_tab_widget.isHidden():
                self.open_split_view(target_scratchpad_id=scratchpad_id)
            else:
                tw.setCurrentIndex(idx)
                ed.sync_document_width()
                ed.setFocus()
                self._on_editor_focused(scratchpad_id)
            return
        if self._detached_window is not None and tw in (
            self._detached_window.tab_widget,
            self._detached_window.secondary_tab_widget,
        ):
            self._detached_window._focus_ticket_from_company_directory(scratchpad_id)
            self._detached_window.raise_()
            self._detached_window.activateWindow()

    def _restore_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Company Directory and restores an archived ticket into Main Notes."""
        self.close_company_directory_page()
        self._on_restore_ticket(scratchpad_id)
        if hasattr(self, "history_search_page"):
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()

    def _split_restore_ticket_from_company_directory(self, scratchpad_id: int) -> None:
        """Closes Company Directory and opens an archived ticket in Main Split View."""
        self.close_company_directory_page()
        self._on_history_split_restore(scratchpad_id)
        if hasattr(self, "history_search_page"):
            self.history_search_page._reload_clients()
            self.history_search_page._run_fresh_search()

    def restore_ticket_from_history(self, scratchpad_id: int) -> None:
        """Restore an archived ticket from HistorySearchPage into active tabs."""
        self.close_history_search_page()
        self._on_restore_ticket(scratchpad_id)
        self.history_search_page._reload_clients()
        self.history_search_page._run_fresh_search()
        self._update_related_history_pill()
        self.status_bar.showMessage("✓ Restored ticket to active workspace", 3000)

    def clone_ticket_from_history(self, scratchpad_id: int) -> None:
        """Create a new active ticket cloned from an archived ticket's metadata, note, and images."""
        source = self.scratchpad_service.get_ticket(scratchpad_id)
        if not source:
            return
        raw_html = source.get("content_html", "") or ""
        cleaned_html = re.sub(
            r'<div class="ticket-archive-audit".*?</div>\s*</div>',
            "",
            raw_html,
            flags=re.DOTALL,
        )
        prefix = self.session_service.get_setting("ticket_prefix", "INC-")
        active = self.scratchpad_service.get_active_tickets()
        new_ticket = self.scratchpad_service.create_ticket(
            ticket_number=f"{prefix}{len(active) + 101}",
            client_name=source.get("client_name", ""),
            title=source.get("title", ""),
            content_html=cleaned_html,
        )
        if getattr(self, "image_service", None) and getattr(self.image_service, "repo", None):
            images = self.image_service.repo.get_images_for_scratchpad(scratchpad_id)
            for img_name, img_bytes in images.items():
                self.image_service.repo.save_image(new_ticket["id"], img_name, img_bytes)

        self.close_history_search_page()
        editor = self._create_editor(new_ticket["id"], cleaned_html)
        idx = self.tab_widget.add_ticket_tab(
            new_ticket,
            editor,
            is_vip_requester=self._is_ticket_vip(editor.scratchpad_id),
            contact_lines=self._get_ticket_contact_tooltip_lines(editor.scratchpad_id),
        )
        self.tab_widget.setCurrentIndex(idx)
        editor.setFocus()
        self._on_editor_focused(new_ticket["id"])
        self._on_tabs_reordered()
        self.history_search_page._run_fresh_search()
        self._update_related_history_pill()
        self.status_bar.showMessage(
            f"✓ Cloned #{source.get('ticket_number', '')} to #{new_ticket.get('ticket_number', '')}",
            3500,
        )

    def _toggle_history_drawer(self) -> None:
        if self.is_history_search_page:
            was_visible_before_search = getattr(self, "_right_pane_was_visible", False)
            self._right_pane_was_visible = False
            self.close_history_search_page()
            if was_visible_before_search:
                self._user_history_drawer_open = False
                self.history_auto_collapsed = False
                self._history_transition.cancel()
                self.history_drawer.hide()
                return
        if self.is_company_directory_page:
            was_visible_before_dir = getattr(self, "_right_pane_was_visible", False)
            self._right_pane_was_visible = False
            self.close_company_directory_page()
            if was_visible_before_dir:
                self._user_history_drawer_open = False
                self.history_auto_collapsed = False
                self._history_transition.cancel()
                self.history_drawer.hide()
                return
        if self._history_transition.is_open:
            self._user_history_drawer_open = False
            self.history_auto_collapsed = False
            self._similar_debounce_timer.stop()
            self._history_transition.hide_panel()
        else:
            self._user_history_drawer_open = True
            self.history_auto_collapsed = False
            current_w = self.history_drawer.width()
            remembered_w = self._history_transition.last_width
            target = current_w if current_w >= 320 else (remembered_w if remembered_w >= 320 else 380)
            self._history_transition.show_panel(
                target_width=target,
                on_finished=lambda: self.resizeDocks([self.history_drawer], [target], Qt.Horizontal),
            )
            if self.history_drawer.is_similar_mode:
                self._schedule_similar_tickets_refresh(force=True)

    def _on_suggest_next_steps(
        self,
        offline_only: bool = False,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> None:
        """Generates adaptive non-redundant checklist steps for the active ticket."""
        editor = target_editor or self._resolve_translation_target_editor()
        if editor is None:
            return
        req = self.capture_active_ticket_request(target_editor=editor)
        if req is None:
            return
        ctx = TicketContextBuilder(TechToolsService).build(req)
        seq = getattr(self, "_next_steps_seq", 0) + 1
        self._next_steps_seq = seq
        self._next_steps_target_editor = editor

        self.toolbar.set_next_steps_busy_state(True)
        if self._detached_window is not None and hasattr(self._detached_window, "toolbar"):
            self._detached_window.toolbar.set_next_steps_busy_state(True)

        ollama = None if offline_only else self._build_ollama_client()
        svc = NextStepsService(ollama_client=ollama)
        worker = NextStepsWorker(
            svc,
            ctx,
            request_seq=seq,
            max_steps=4,
            use_ollama=not offline_only,
        )
        worker.signals.finished.connect(self._on_next_steps_ready)
        worker.signals.failed.connect(self._on_next_steps_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_next_steps_ready(self, ticket_id: str, request_seq: int, result_obj: object) -> None:
        self.toolbar.set_next_steps_busy_state(False)
        if self._detached_window is not None and hasattr(self._detached_window, "toolbar"):
            self._detached_window.toolbar.set_next_steps_busy_state(False)
        if request_seq != getattr(self, "_next_steps_seq", 0):
            return
        if not isinstance(result_obj, NextStepsResult) or not result_obj.steps:
            self.status_bar.showMessage("No additional troubleshooting steps suggested.", 3000)
            return

        target_editor = getattr(self, "_next_steps_target_editor", None)
        current_editor = self._resolve_translation_target_editor()
        active_tid = str(current_editor.scratchpad_id) if current_editor is not None else ""
        if target_editor is None or active_tid != str(ticket_id):
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText("\n".join(f"- [ ] {step}" for step in result_obj.steps))
            self._show_translation_status(
                "Active ticket changed — copied suggested checklist steps to clipboard.",
                4000,
                editor=current_editor,
            )
            return

        inserted = target_editor.insert_checklist_items(result_obj.steps)
        engine_label = "Ollama" if result_obj.engine == "ollama" else "Offline Playbook"
        self._show_translation_status(
            f"Added {inserted} next steps via {engine_label} • {result_obj.elapsed_ms} ms",
            4000,
            editor=target_editor,
        )

    def _on_next_steps_failed(self, _ticket_id: str, request_seq: int, error: str) -> None:
        self.toolbar.set_next_steps_busy_state(False)
        if self._detached_window is not None and hasattr(self._detached_window, "toolbar"):
            self._detached_window.toolbar.set_next_steps_busy_state(False)
        if request_seq != getattr(self, "_next_steps_seq", 0):
            return
        self.status_bar.showMessage(f"Checklist generator error: {error}", 4000)

    def _on_pii_scrubber_requested(
        self,
        instant_copy: bool = False,
        *,
        target_editor: Optional[TechPadEditor] = None,
    ) -> Optional[PiiScrubberDialog]:
        """Scrubs PII from active ticket (Shift+Click instant copy, else modal preview)."""
        editor = target_editor or self._resolve_translation_target_editor()
        if editor is None:
            return None
        req = self.capture_active_ticket_request(target_editor=editor)
        if req is None:
            return None
        ctx = TicketContextBuilder(TechToolsService).build(req)

        if instant_copy:
            svc = PiiScrubberService()
            exported = svc.scrub(ctx, format_as_kb=False, use_ollama=False)
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(exported.scrubbed_text)
            self._show_translation_status(
                f"Copied clean note — {exported.total_redactions} PII items redacted",
                4000,
                editor=editor,
            )
            return None

        ollama = self._build_ollama_client()
        svc = PiiScrubberService(ollama_client=ollama)
        dlg = PiiScrubberDialog(
            ctx,
            svc,
            ollama_online=ollama.is_online(),
            parent=editor.window() if editor.window() is not None else self,
        )
        dlg.copied_to_clipboard.connect(
            lambda exp, ed=editor: self._show_translation_status(
                f"Copied clean note — {exp.total_redactions} PII items redacted",
                4000,
                editor=ed,
            )
        )
        dlg.exec()
        return dlg

    def _insert_m365_diagnosis_note(self) -> None:
        """Triggers 1-click M365 Diagnosis Note insertion for the active ticket."""
        editor = self._get_underlying_tab_editor()
        req = self.capture_active_ticket_request(target_editor=editor)
        if req is None:
            return
        if self.m365_diagnosis_service.get_latest_record(req.ticket_id) is None:
            self.status_bar.showMessage("No linked M365 diagnostic output for Active Ticket.", 3000)
            return
        if not self.show_m365_workspace():
            return
        self.m365_workspace.trigger_insert_diagnosis_note(use_ollama=True, ticket_request=req)

    def _open_m365_suggester(self) -> None:
        """Snapshot active ticket, open M365 Launcher, and run context-aware diagnostic suggestions."""
        editor = self._get_underlying_tab_editor()
        req = self.capture_active_ticket_request(target_editor=editor)
        if not self.show_m365_workspace():
            return
        self.m365_workspace.trigger_suggestions_for_request(req, force=True)

    def _build_similar_tickets_service(self) -> SimilarTicketsService:
        """Constructs SimilarTicketsService using persisted Ollama and FTS5 services."""
        embed_model = (
            self.session_service.get_setting("ollama_embed_model", "") if self.session_service else ""
        ) or "qwen3-embedding:0.6b"
        return SimilarTicketsService(
            self.scratchpad_service,
            self._build_ollama_client(),
            embed_model=embed_model,
        )

    def _open_similar_tickets(self) -> None:
        """Opens the right-side History drawer directly to the 🧭 Similar Solved Tickets view."""
        if self.is_m365_workspace:
            self.show_notes_workspace()
        if self.is_history_search_page:
            self.close_history_search_page()
        if self.is_company_directory_page:
            self.close_company_directory_page()
        self._right_pane_was_visible = False
        if not self._history_transition.is_open:
            self._user_history_drawer_open = True
            self.history_auto_collapsed = False
            current_w = self.history_drawer.width()
            remembered_w = self._history_transition.last_width
            target = current_w if current_w >= 320 else (remembered_w if remembered_w >= 320 else 380)
            self._history_transition.show_panel(
                target_width=target,
                on_finished=lambda: self.resizeDocks([self.history_drawer], [target], Qt.Horizontal),
            )
        self.history_drawer.set_mode("similar")
        self._schedule_similar_tickets_refresh(force=True)

    def _schedule_similar_tickets_refresh(self, *, force: bool = False) -> None:
        """Triggers or debounces background similar-ticket lookup when 🧭 Similar is visible."""
        if (
            not hasattr(self, "history_drawer")
            or not self.history_drawer.isVisible()
            or not self.history_drawer.is_similar_mode
        ):
            self._similar_debounce_timer.stop()
            return
        if force:
            self._similar_debounce_timer.stop()
            self._run_similar_tickets_search(force=True)
        else:
            self._similar_debounce_timer.start(1200)

    def _run_similar_tickets_search(self, *, force: bool = False) -> None:
        if (
            not hasattr(self, "history_drawer")
            or not self.history_drawer.isVisible()
            or not self.history_drawer.is_similar_mode
        ):
            return
        editor = self._get_underlying_tab_editor()
        req = self.capture_active_ticket_request(target_editor=editor)
        if req is None:
            self._similar_request_seq += 1
            self._similar_last_signature = ""
            self.history_drawer.render_similar_matches([])
            return
        ctx = self._similar_context_builder.build(req)
        svc = self._build_similar_tickets_service()
        sig = svc.compute_signature(ctx)
        if not force and sig == self._similar_last_signature:
            return
        self._similar_request_seq += 1
        seq = self._similar_request_seq
        self._similar_last_signature = sig
        self.history_drawer.set_similar_loading(True)
        worker = SimilarTicketsWorker(svc, ctx, request_seq=seq, signature=sig, limit=5, use_semantic=True)
        worker.signals.finished.connect(self._on_similar_tickets_ready)
        worker.signals.failed.connect(self._on_similar_tickets_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_similar_tickets_ready(self, request_seq: int, _signature: str, matches: list) -> None:
        if request_seq != self._similar_request_seq:
            return
        if hasattr(self, "history_drawer"):
            self.history_drawer.render_similar_matches(matches)

    def _on_similar_tickets_failed(self, request_seq: int, _signature: str, _err: str) -> None:
        if request_seq != self._similar_request_seq:
            return
        if hasattr(self, "history_drawer"):
            self.history_drawer.render_similar_matches([])

    def _on_similar_recap_requested(self, ticket_id: str, past_title: str) -> None:
        try:
            tid_int = int(ticket_id)
        except (TypeError, ValueError):
            return
        ticket = self.scratchpad_service.get_ticket(tid_int) if self.scratchpad_service else None
        if not ticket:
            self.history_drawer.set_card_recap(ticket_id, "Ticket body unavailable.", "offline_extract")
            return
        doc = QTextDocument()
        doc.setHtml(ticket.get("content_html", "") or "")
        past_plain_text = doc.toPlainText()

        req = self.capture_active_ticket_request(target_editor=self._get_underlying_tab_editor())
        if req is not None:
            ctx = self._similar_context_builder.build(req)
        else:
            ctx = TicketContext(
                ticket_id="",
                title="",
                clean_text="",
                selection_text="",
                selection_start=0,
                selection_end=0,
            )
        worker = ResolutionRecapWorker(
            self._build_similar_tickets_service(),
            ctx,
            ticket_id=ticket_id,
            past_title=past_title or ticket.get("title", ""),
            past_plain_text=past_plain_text,
        )
        worker.signals.finished.connect(self._on_similar_recap_ready)
        worker.signals.failed.connect(self._on_similar_recap_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_similar_recap_ready(self, ticket_id: str, summary_text: str, engine: str) -> None:
        if hasattr(self, "history_drawer"):
            self.history_drawer.set_card_recap(ticket_id, summary_text, engine)

    def _on_similar_recap_failed(self, ticket_id: str, err: str) -> None:
        if hasattr(self, "history_drawer"):
            self.history_drawer.set_card_recap(ticket_id, f"Recap unavailable: {err}", "offline_extract")

    def closeEvent(self, event: QCloseEvent) -> None:
        """Minimizes to system tray if tray icon is active, preserving saves and session state."""
        if getattr(self, "split_diff_controller", None) is not None:
            self.split_diff_controller.deactivate()
        if self._force_quit or not (getattr(self, "tray_icon", None) and self.tray_icon.isVisible()):
            if getattr(self, "_detached_window", None) is not None:
                self._detached_window.shutdown_embedded_workspaces()
                if self._detached_window.get_detached_ids():
                    self.dock_all_detached_tickets()
        self._shutdown_accepted = False
        try:
            self.toolbar.stopwatch.save_current_state()
            save_ok = self.flush_all_saves()
        except Exception:
            save_ok = False
        if not save_ok or self._dirty_scratchpad_ids:
            self.status_bar.showMessage("Error: Notes could not be saved. Application remains open to prevent data loss.", 6000)
            self.set_save_status("Save Failed", is_saved=False)
            self._force_quit = False
            event.ignore()
            self.show_notes_workspace()
            self.showNormal()
            self._activate_and_focus(self._get_active_editor())
            self.status_bar.showMessage("Save Failed — application remains open. Retry with Ctrl+S, then Quit.", 10000)
            return

        try:
            if self._force_quit or not (getattr(self, "tray_icon", None) and self.tray_icon.isVisible()):
                self.toolbar.stopwatch.pause_timer()
            # Update tab orders and persist full session state across all panes
            self._on_tabs_reordered()

        except Exception:
            self._force_quit = False
            self.set_save_status("Save Failed", is_saved=False)
            event.ignore()
            self.show_notes_workspace()
            self.showNormal()
            self._activate_and_focus(self._get_active_editor())
            self.status_bar.showMessage("Save Failed — session could not be saved. Retry Ctrl+S, then Quit.", 10000)
            return

        # If system tray is active and not forcing quit, minimize to tray
        if getattr(self, "tray_icon", None) and self.tray_icon.isVisible() and not getattr(self, "_force_quit", False):
            stop_iridescent_fx_in_window(self)
            if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
                self.tts_coordinator.pause_all()
            if hasattr(self, "session_service") and self.session_service:
                self.session_service.save_settings({"last_window_state": "tray"})
            event.ignore()
            self.hide()
            if getattr(self, "_first_minimize_to_tray", True):
                self._first_minimize_to_tray = False
                self.tray_icon.showMessage(
                    f"{APP_NAME} Running in Background",
                    f"{APP_NAME} minimized to system tray.\nPress F8 anytime to show or hide.",
                    QSystemTrayIcon.Information,
                    2500,
                )
        else:
            stop_iridescent_fx_in_window(self)
            if hasattr(self, "tts_coordinator") and self.tts_coordinator is not None:
                self.tts_coordinator.shutdown()
            if getattr(self, "embedding_indexer", None) is not None:
                self.embedding_indexer.stop()
            if getattr(self, "ai_bridge", None) is not None:
                self.ai_bridge.shutdown()
            if getattr(self, "history_search_page", None) is not None:
                self.history_search_page.stop_background_indexing()
            if getattr(self, "m365_workspace", None) is not None:
                self.m365_workspace.shutdown()
            if getattr(self, "_detached_window", None) is not None:
                stop_iridescent_fx_in_window(self._detached_window)
                self._detached_window.cleanup_event_filters()
                self._detached_window.deleteLater()
            if hasattr(self, "global_hotkey") and self.global_hotkey:
                self.global_hotkey.unregister()
            if getattr(self, "tray_icon", None):
                self.tray_icon.hide()
            self._shutdown_accepted = True
            event.accept()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if hasattr(self, "glass_backdrop") and self.glass_backdrop is not None:
            painter = QPainter(self)
            self.glass_backdrop.paint_backdrop(painter, self.rect())
            painter.end()

    def _resume_visible_gutter_animations(self) -> None:
        for editor in self.findChildren(TechPadEditor):
            if editor.isVisible() and getattr(editor, "_line_number_gutter", None) is not None:
                editor._line_number_gutter.resume_animation()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            if hasattr(self, "title_bar"):
                self.title_bar.sync_window_state(self.isMaximized())
            if self.isMinimized():
                stop_iridescent_fx_in_window(self)
            else:
                self._resume_visible_gutter_animations()

    def hideEvent(self, event) -> None:
        stop_iridescent_fx_in_window(self)
        super().hideEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if hasattr(self, "session_service") and self.session_service:
            self.session_service.save_settings({"last_window_state": "visible"})
        self._clamp_geometry_to_screen()
        self._check_responsive_layout(self.width())
        self._resume_visible_gutter_animations()

    def _get_hud_screen(self) -> Optional[QScreen]:
        """Resolves the screen where the HUD window (or its title bar) is currently located."""
        geo = self.geometry()
        top_center = QPoint(geo.x() + geo.width() // 2, geo.y() + 15)
        return (
            QGuiApplication.screenAt(top_center)
            or QGuiApplication.screenAt(geo.center())
            or self.screen()
            or QGuiApplication.primaryScreen()
        )

    def _update_hud_max_height(self) -> None:
        """Updates maximum window height based on the active screen's available height without modifying position."""
        if not self.is_mini_hud:
            return
        screen = self._get_hud_screen()
        if not screen:
            return
        avail = screen.availableGeometry()
        frame = self.frameGeometry()
        geo = self.geometry()
        extra_h = max(0, frame.height() - geo.height())
        max_client_h = max(self.minimumHeight(), avail.height() - extra_h)
        if self.maximumHeight() != max_client_h:
            self.setMaximumHeight(max_client_h)

    def _clamp_hud_height_to_taskbar(self) -> None:
        """When resizing in HUD mode, ensures the bottom bar does not submerge behind the taskbar."""
        if not self.is_mini_hud:
            return
        screen = self._get_hud_screen()
        if not screen:
            return
        avail = screen.availableGeometry()
        frame = self.frameGeometry()
        geo = self.geometry()
        extra_h = max(0, frame.height() - geo.height())

        # If window frame extends into the taskbar area on this screen while the window is on-screen
        if frame.bottom() > avail.bottom() and frame.y() <= avail.bottom():
            max_frame_h = avail.bottom() - frame.y() + 1
            allowed_h = max(self.minimumHeight(), max_frame_h - extra_h)
            if geo.height() > allowed_h:
                self.resize(geo.width(), allowed_h)

    def _clamp_hud_geometry(self) -> None:
        """Compatibility wrapper: updates maximum height and clamps height to taskbar if needed."""
        self._update_hud_max_height()
        self._clamp_hud_height_to_taskbar()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.is_mini_hud:
            self._update_hud_max_height()
            self._clamp_hud_height_to_taskbar()
        self._check_responsive_layout(self.width())

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        if self.is_mini_hud:
            self._update_hud_max_height()
    def switch_compact_split_pane(self) -> None:
        """Toggles displayed pane in compact single-pane Split View mode."""
        if not self.is_split_view_active or not self.split_auto_single_pane:
            return
        if self._compact_active_pane == 0:
            self._compact_active_pane = 1
            self.tab_widget.hide()
            self.secondary_tab_widget.show()
            ed = self.secondary_tab_widget.get_current_editor()
            if ed:
                ed.setFocus()
                self._on_editor_focused(ed.scratchpad_id)
        else:
            self._compact_active_pane = 0
            self.secondary_tab_widget.hide()
            self.tab_widget.show()
            ed = self.tab_widget.get_current_editor()
            if ed:
                ed.setFocus()
                self._on_editor_focused(ed.scratchpad_id)
        self.btn_switch_split_pane.setText(f"⇋ Pane {self._compact_active_pane + 1}/2 (Alt+Shift+Z)")

    def _clamp_geometry_to_screen(self) -> None:
        """Clamps the window geometry to fit within the active screen's available geometry."""
        if self.isMaximized() or getattr(self, "_clamping_geometry", False):
            return
        screen = QGuiApplication.screenAt(self.geometry().center()) or self.screen() or QGuiApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        geo = self.geometry()
        new_w = min(geo.width(), avail.width())
        new_h = min(geo.height(), avail.height())
        max_x = avail.x() + avail.width() - new_w
        max_y = avail.y() + avail.height() - new_h
        new_x = max(avail.x(), min(geo.x(), max_x))
        new_y = max(avail.y(), min(geo.y(), max_y))
        if (new_x, new_y, new_w, new_h) != (geo.x(), geo.y(), geo.width(), geo.height()):
            self._clamping_geometry = True
            try:
                self.setGeometry(new_x, new_y, new_w, new_h)
            finally:
                self._clamping_geometry = False

    def _check_responsive_layout(self, current_width: int) -> None:
        """Coordinates responsive toolbar, history drawer, and split view layout."""
        if self.is_m365_workspace:
            return
        if hasattr(self, "toolbar"):
            self.toolbar.check_responsive_mode(current_width)
        if self.is_mini_hud:
            return
        self._check_responsive_history(current_width)
        self._check_responsive_split(current_width)

    def _check_responsive_history(self, current_width: int) -> None:
        """Temporarily collapses History drawer on narrow viewports to prioritize editor."""
        if self.is_m365_workspace:
            return
        if current_width < 850:
            if self._user_history_drawer_open and not self.history_auto_collapsed:
                self.history_auto_collapsed = True
                self.history_drawer.hide()
        elif current_width >= 900:
            if self.history_auto_collapsed:
                self.history_auto_collapsed = False
                if self._user_history_drawer_open and not self.is_m365_workspace:
                    self.history_drawer.show()
                    if self.history_drawer.width() < 320:
                        self.resizeDocks([self.history_drawer], [380], Qt.Horizontal)

    def _check_responsive_split(self, current_width: int) -> None:
        """Switches between side-by-side and compact single-pane Split View."""
        if not self.is_split_view_active:
            if hasattr(self, "btn_switch_split_pane"):
                self.btn_switch_split_pane.setVisible(False)
            return
        if current_width < 750 and not self.split_auto_single_pane:
            sizes = self.workspace_splitter.sizes()
            if sizes and len(sizes) == 2 and all(s >= 50 for s in sizes):
                self._saved_splitter_sizes = sizes
            self._split_auto_single_pane = True
            ed = self._get_active_editor()
            if ed and self.secondary_tab_widget.indexOf(ed) != -1:
                self._compact_active_pane = 1
                self.tab_widget.hide()
                self.secondary_tab_widget.show()
            else:
                self._compact_active_pane = 0
                self.secondary_tab_widget.hide()
                self.tab_widget.show()
            self.btn_switch_split_pane.setVisible(True)
            self.btn_switch_split_pane.setText(f"⇋ Pane {self._compact_active_pane + 1}/2 (Alt+Shift+Z)")
        elif current_width >= 780 and self.split_auto_single_pane:
            self._split_auto_single_pane = False
            self.tab_widget.show()
            self.secondary_tab_widget.show()
            self.btn_switch_split_pane.setVisible(False)
            saved = getattr(self, "_saved_splitter_sizes", None)
            if saved and len(saved) == 2 and all(s >= 100 for s in saved):
                self.workspace_splitter.setSizes(saved)
            else:
                half = max(200, self.workspace_splitter.width() // 2)
                self.workspace_splitter.setSizes([half, half])


