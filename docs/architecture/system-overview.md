# System Overview & Architecture

## Offline M365 return validation boundary

The isolated S1 engine checks native PowerShell return types before JSON conversion,
then independently validates the return and selected payload schemas. The P2 and
array-ETS corrections reject unsupported native objects, cycles and executable ETS
properties on both objects and arrays without changing production authentication.
See the [S1 engine topic](../features/m365-s1-engine.md#native-return-validation-correction)
and the [S2 & S3 offline synthetic launcher specification](../features/m365-s2-s3-launcher.md).

## M365 company and identity preview

The launcher delegates session-only company/admin metadata and synthetic identity/
target context to Qt-independent services. CompanyContextPanel owns presentation
only; it has no Notes database or PowerShell capability. Graph and Exchange remain
separate fixture states and eligibility is always false. Production profile storage,
runtime authentication and engine integration remain gated. See the
[company directory](../features/m365-company-directory.md) and
[ADR 0010](../decisions/0010-m365-company-context-boundary.md).

## M365 workspace foundation and category catalog

S001 is merged into main. The category/catalog extension is an implementation
candidate pending independent review. The existing Notes workspace remains the
startup page.

During initial UI construction MainWindow adds its existing Notes QSplitter and
both original tab panes as page 0 of `workspace_stack` (QStackedWidget), then adds
one M365LauncherWidget as page 1 before installing the stack as central widget.
No existing central widget is deleted after installation. Editors, documents,
image caches, timers, services and database are not recreated or duplicated.

The accessible M365 Launcher button is positioned on the left side of the bottom status bar, placed 2nd between the HUD button and the Split button in both normal workspace mode and HUD mode. While viewing the M365 Launcher module, this button transforms into a 'T-Notes' button (`btn_m365`), remaining enabled to provide seamless bidirectional workspace toggling in normal mode as well as in HUD mode. While in the M365 Launcher workspace, the bottom bar hides `Split` (`◫`) and shows **`🕰️`** History Search (`btn_toggle_drawer`), **`🏢`** Company Directory (`btn_companies`), **`↗`** Detach (`btn_detach_ticket`; **`↩`** `btn_dock_back` in `DetachedTicketWindow`), and **`👉`** Active Ticket (`btn_m365_active_ticket`) next to `btn_m365` (with no bottom-bar Categories button; `☰ Categories` stays on the launcher control bar). While in the full-page History Search workspace (`HistorySearchPage`) or Company Directory (`CompanyDirectoryPage`), the top toolbar `🕰️` slot swaps to a checkable `🗒️` Active Ticket toggle (`set_history_button_mode("active_ticket")`) controlling the shared `ActiveTicketSidebar` (`src/ui/components/active_ticket_sidebar.py`, reused by M365 Launcher, History Search, and Company Directory across both `TechPadMainWindow` and `DetachedTicketWindow`), while History also swaps bottom `Split` for `Active Ticket` (`btn_history_active_ticket`) and leaves the bottom-bar `🕰️` History button untouched. On the Company Directory page, the bottom status bar also shows the checkable **`👉`** Active Ticket toggle (`btn_company_active_ticket`, built via `build_active_ticket_toggle_button`) synchronized with top-bar `🗒️` and the sidebar corner `✕` close button across both `TechPadMainWindow` and `DetachedTicketWindow`. Navigation
saves pending/dirty tickets by calling the existing `_execute_save` service path
directly: Qt signal callback exceptions cannot be relied upon to propagate through
the existing debounce flush. Dirty IDs clear only after successful content/image
persistence. Failure refuses navigation and retains the editor/cache for explicit
retry, even when the failed autosave's timer is already inactive.

Notes toolbars/history are hidden and note actions/shortcuts suspended during M365
display; Back restores their exact prior states. Page-only focus changes do not
pause/reload/restart the ticket stopwatch. F8 remains window-wide; Alt+T toggles Always-on-Top Mini-HUD mode across both Notes and M365 workspaces, and workspace switching preserves the active mode (normal or HUD). See tab-lifecycle.md and ADR 0008.


M365LauncherWidget exposes `back_requested`, `back_button`, `navigation`,
`content_layout`, `workspace_splitter`, `ticket_sidebar` and `ticket_panel_toggle`
for future expansion after independent review/approval. Fourteen flat categories
now come from an application-owned JSON registry through M365CatalogService.
The service provides schema-checked, unavailable-operation metadata snapshots;
the shipped production catalog is empty. Search, risk/lifecycle filters and
read-only plain-text details stay inside the existing scrollable shell. The
remaining execution/parameter/result placeholders remain unimplemented, while the
right ticket sidebar integrates the focused active ticket note from T-Notes using
shared document architecture (see [Active Ticket Sidebar](../features/editor-and-formatting.md#95-m365-active-ticket-right-sidebar--zero-lag-shared-document-architecture)).
No company persistence, credentials, worker/network dispatch, result parsing or
note insertion exists. The corrected proposed contract schemas are compatibility
inputs only, hash-bound for review and loaded only for nonempty catalogs. No
contract or offline engine is approved or integrated. See
[M365 catalog](../features/m365-catalog.md) and [ADR 0009](../decisions/0009-m365-metadata-catalog.md).

Alt+F8 is part of S001: one `workspace_shortcut` uses explicit
`Qt.ApplicationShortcut` context and disables auto-repeat. It has no parallel
Alt+F8 event-filter branch and no system-wide hotkey registration. The shortcut,
M365 Launcher signal and Back signal all call `switch_workspace()`, which chooses
the existing destination methods and their save/restoration paths. Modal dialogs,
shutdown, hidden/minimized windows and reentrant transitions refuse switching.
Editor-focus notifications during this shared transition cannot reload the timer.
When invoked from Mini-HUD, normal geometry/flags/visibility are restored before
showing M365. Existing F8, Alt+T and Alt+Z paths remain separate and unchanged.

## 1. Architectural Blueprint

T-Notes is engineered using a clean, layered architecture separating user interface presentation, business workflows, data access, and database storage.

```mermaid
flowchart TD
    subgraph Presentation ["Presentation Layer (src/ui/)"]
        MW["MainWindow"]
        STACK["QStackedWidget — S001 candidate"]
        M365["M365LauncherWidget — GUI skeleton"]
        SPLIT["Existing Notes QSplitter (Horizontal)"]
        TW["Primary TechPadTabWidget (Left)"]
        TW2["Secondary TechPadTabWidget (Right — Split View)"]
        ED["TechPadEditor (Custom QTextEdit)"]
        TB["TechPadToolBar (Two Rows)"]
        HD["HistoryDrawer (QDockWidget)"]
        ETD["EditTicketDialog"]
        SWW["TicketStopwatchWidget"]
        SD["SettingsDialog"]
        TRY["TechPadSystemTray (QSystemTrayIcon)"]
    end

    subgraph NativeOS ["Operating System Integration"]
        W32["Win32 APIs (user32.dll)<br/>• GetLastInputInfo<br/>• OpenInputDesktop<br/>• RegisterHotKey (F8)<br/>• SetForegroundWindow"]
    end

    subgraph Core ["Core Infrastructure (src/core/)"]
        GHM["GlobalHotkeyManager<br/>• NativeEventFilter (WM_HOTKEY)"]
        DBT["DebounceTimer<br/>• 1500ms QTimer debounce"]
    end

    subgraph Services ["Service Layer (src/services/)"]
        SPS["ScratchpadService<br/>• Auto-save orchestration<br/>• Note export & audit summary<br/>• Skeleton formatting"]
        SWS["StopwatchService<br/>• Decimal & 15m rounded blocks<br/>• Wall-clock duration math"]
        IMS["ImageService<br/>• JPEG 85% compression<br/>• Resource URI mapping<br/>• Orphan image pruning"]
        SES["SessionService<br/>• Workspace state restoration<br/>• Tab order serialization"]
    end

    subgraph Repositories ["Repository Layer (src/repositories/)"]
        SPR["ScratchpadRepository"]
        IMR["ImageRepository"]
        SER["SessionRepository"]
        SETR["SettingsRepository"]
    end

    subgraph Database ["Storage Layer (src/database/)"]
        DBM["DatabaseManager<br/>• WAL Mode<br/>• Foreign Keys Enforced"]
        T_PADS[("scratchpads")]
        T_IMGS[("scratchpad_images")]
        T_SESS[("app_session")]
        T_SETT[("app_settings")]
        T_FTS[("scratchpad_fts (FTS5)")]
    end

    MW --> STACK
    STACK --> SPLIT
    STACK --> M365
    SPLIT --> TW
    SPLIT --> TW2
    TW --> ED
    TW2 --> ED
    MW --> TB
    MW --> HD
    MW --> ETD
    TB --> SWW
    MW --> SD
    MW --> TRY
    MW --> GHM

    GHM -.-> W32
    SWW -.-> W32
    SWW --> SWS
    TW --> SPS
    TW2 --> SPS
    ED --> IMS
    ED --> DBT
    DBT --> SPS
    MW --> SES
    MW --> SETR
    HD --> SPS

    SPS --> SPR
    IMS --> IMR
    SES --> SER
    SD --> SETR

    SPR --> T_PADS
    SPR --> T_FTS
    IMR --> T_IMGS
    SER --> T_SESS
    SETR --> T_SETT
```

---

## 2. Layer Boundaries & Responsibilities

### Presentation Layer (`src/ui/`)
- **Role:** Handles user input, window layouts, rendering, shortcuts, and event handling.
- **Rule:** UI components must **never** execute raw SQL queries. All data operations are delegated exclusively to `src/services/` or `src/repositories/`.
- **Components:**
  - `MainWindow`: Orchestrates application lifecycle, dock panels, opacity slider, settings modal, status bar, and central `QSplitter` hosting primary and secondary `TechPadTabWidget` instances for Split View. Houses application-wide `eventFilter` on `QApplication.instance()` to handle keyboard shortcuts across physical hardware modifier variations.
  - `TechPadTabWidget`: Movable, closable tabs with persistent ticket color ownership (12-color palette), live running minutes, dynamic task checklist progress badges (`☑️2/5`, `✅5/5`), rich tooltips, Split View pane migration, and context menu operations.
  - `TechPadEditor`: Subclass of `QTextEdit` intercepting clipboard images, drag-and-drop, clickable URLs, and interactive task checklists (`task://toggle` URI anchors with click toggling and smart Enter continuation).
  - `TechPadToolBar`: Reorganized two-row command ribbon: Row 1 for formatting, markup, and `☑ Checkbox`; Row 2 for stopwatch, templates, note copy, opacity, and preferences without artificial whitespace gaps.
  - `TicketStopwatchWidget`: Toolbar component managing per-tab active troubleshooting duration, play/pause toggles, and MSP billing copy menus.
  - `HistoryDrawer`: Collapsible side drawer with real-time FTS5 search, ticket lifespan metadata, and tab restoration.
  - `SettingsDialog`: User configuration modal for ticket prefixes, auto-save debounce delay, JPEG quality, tab closure behavior, and default window opacity.
  - `TechPadSystemTray`: System tray icon (`QSystemTrayIcon`) managing background execution, balloon notifications, and quick-action context menu.

### Core Infrastructure Layer (`src/core/`)
- **Components:**
  - `GlobalHotkeyManager`: Registers and unregisters system-wide global hotkeys via Windows API (`RegisterHotKey` / `UnregisterHotKey`) and routes `WM_HOTKEY` events through a `QAbstractNativeEventFilter`.
  - `DebounceTimer`: QTimer-based 1500ms debounce helper for responsive typing and persistence.

### Service Layer (`src/services/`)
- **Role:** Encapsulates business logic, data formatting, debounced auto-saving, media compression, session reconciliation, and billing math.
- **Components:**
  - `ScratchpadService`: Ticket CRUD, note conversion for PSA tools ("Copy for Ticket Note" with Markdown checklist conversion), skeleton templates, and automated audit summaries.
  - `StopwatchService`: Calculates human-readable time strings (`HH:MM:SS`), decimal billing hours (`0.25h`), and 15-minute rounded MSP billing increments (`0.50h`).
  - `ImageService`: Image conversion, JPEG 85% compression, resource URL management, and synchronization/pruning.
  - `SessionService`: Loads and saves workspace session (active tabs, active index, window geometry, window opacity).

### Repository Layer (`src/repositories/`)
- **Role:** Manages SQL transactions, query parameterization, and row-to-dictionary mapping.
- **Rule:** Uses atomic transactions (`with connection:`) for all modifying operations.
- **Components:**
  - `ScratchpadRepository`: CRUD operations and FTS5 search queries.
  - `ImageRepository`: BLOB storage and cascading garbage collection.
  - `SessionRepository`: Singleton session row management.
  - `SettingsRepository`: Key-value storage for application preferences in `app_settings`.

### Database Layer (`src/database/`)
- **Role:** SQLite connection lifecycle, PRAGMA configuration, schema initialization, and migration execution.
- **PRAGMAs Enforced:**
  - `PRAGMA journal_mode = WAL;` (Write-Ahead Logging for high-concurrency read/write)
  - `PRAGMA foreign_keys = ON;` (Referential integrity and cascade deletion)
  - `PRAGMA busy_timeout = 5000;` (Graceful handling of locked databases)

---

## 3. Threading Model & System Event Interception

T-Notes operates within the standard PySide6 / Qt Event Loop:
1. **Main GUI Event Loop:** Handles keyboard strokes, mouse interactions, clipboard paste interception, cursor positioning, and UI rendering.
2. **Debounced Non-Blocking Writes:** Rather than writing to SQLite on every keystroke, user input triggers a 1500ms `DebounceTimer` (`QTimer.setSingleShot(True)`). The database transaction executes only after user typing pauses, ensuring the UI remains ultra-responsive.
3. **Synchronous Boundary Flushes:** To guarantee data safety, synchronous flushes are triggered upon:
   - Switching between tabs (`currentChanged`).
   - Closing an active tab (`tabCloseRequested`).
   - Window closing (`closeEvent`).
4. **Lightweight Transactions:** Because images are pre-compressed to compact JPEGs (typically 100–300 KB) and SQLite runs in WAL mode, database operations execute in milliseconds without freezing the main thread.
5. **Native Win32 Workstation Lock & Inactivity Auto-Pause:**
   A low-overhead 1-second pulse timer invokes Windows native APIs:
   - `user32.dll:GetLastInputInfo`: Measures idle milliseconds since last user keyboard or mouse input.
   - `user32.dll:OpenInputDesktop`: Verifies if the desktop is locked (`Win + L` or secure screensaver).
   If idle exceeds 300 seconds (5 minutes) or the session locks, active stopwatches pause automatically to prevent technician billing overages.
6. **Centralized Application Event Filter:**
   To guarantee shortcut execution regardless of which widget holds focus (e.g., inside `TechPadEditor` or `TechPadTabBar`), `MainWindow.eventFilter` is registered on `QApplication.instance()`. Modifiers are parsed with bitwise masks (`mods & Qt.ControlModifier`, `mods & Qt.ShiftModifier`), isolating hotkeys from keyboard driver flags such as `Qt.KeypadModifier`.

7. **System-Wide F8 Global Hotkey Interception:**
   `GlobalHotkeyManager` invokes Windows `user32.dll:RegisterHotKey` for virtual key `VK_F8 (0x77)` with `MOD_NOREPEAT`. When pressed anywhere across the OS, `WinNativeHotkeyFilter` intercepts the `WM_HOTKEY` (0x0312) message and invokes `MainWindow.toggle_window_visibility()`, seamlessly popping the window to the foreground or minimizing it out of the way.

---

## 4. Application Lifecycle & Background Tray Execution

### Bootstrap & Workspace Restoration Sequence
When `src/main.py` is executed:
1. `QApplication` is initialized with high-DPI scaling enabled and `app.setQuitOnLastWindowClosed(False)` so closing the window keeps the tray icon active.
2. When frozen via PyInstaller (`src/core/paths.py`), `QCoreApplication.addLibraryPath(resource_path("PySide6", "plugins"))` registers bundled Qt plugins (`imageformats`, `platforms`, `styles`) and the working directory stays next to `sys.executable` rather than inside `_MEIPASS`.
3. `migrate_legacy_user_data()` checks `%LOCALAPPDATA%\TechPad\techpad.db` and, if `%APPDATA%\T-Notes\techpad.db` does not yet exist, performs a non-destructive online SQLite backup migration (plus backup snapshots) so existing notes and embedded images survive updates cleanly.
4. Clean technician dark theme (`assets/styles/dark_theme.qss`) and custom app icon (`assets/icons/app_icon.png`) are loaded via `resource_path()`.
5. `DatabaseManager` opens `%APPDATA%\T-Notes\techpad.db`, activates WAL mode, and verifies table schemas loaded from `resource_path("src", "database", "schema.sql")` via `init_database()`.
6. `MainWindow` initializes the two-row toolbar, system tray icon, and registers the global `F8` hotkey.
7. `SessionService.restore_workspace()` and Split View restoration runs:
   - Queries `scratchpads` for all records with `status = 'active'` ordered by `tab_order ASC`.
   - If no active scratchpads exist, an initial scratchpad (`INC-1001`) is automatically generated.
   - Restores window geometry, window opacity, and History Drawer visibility from `app_session`.
   - In single-pane mode, populates the primary tab bar in exact saved tab order and selects the active tab.
   - In Split View mode (`split_view_active = 1`), allocates tickets between the primary and secondary tab widgets according to `primary_scratchpad_ids` and `secondary_scratchpad_ids` in their exact respective orders, restores the active tab in both panes, sets focus to the logical active editor, and applies saved horizontal splitter dimensions (`split_sizes`).

### Close to Tray Workflow
When the technician clicks the window close button (`✕`):
1. `MainWindow.closeEvent` intercepts closure.
2. `MainWindow.flush_all_saves()` immediately executes all pending debounced timers.
3. Current tab order and active session state are serialized and stored to SQLite.
4. If the system tray icon is active and `_force_quit` is False:
   - `event.ignore()` cancels termination.
   - The main window hides (`self.hide()`) and continues running in the system tray.
   - A one-time balloon tip notifies the technician: *"TechPad Running in Background — Press F8 anytime to show or hide."*

### Explicit Teardown & Exit Sequence
When the user selects **✕ Quit TechPad** from the system tray context menu or invokes `quit_application()`:
1. `_force_quit` flag is set to True.
2. `GlobalHotkeyManager.unregister()` unregisters the `F8` hotkey from Windows.
3. Active stopwatch timers are paused and final elapsed durations persisted to SQLite.
4. Tray icon is hidden, window is closed, and `QApplication.quit()` terminates cleanly.

### Save Barrier & Data-Loss Protection
- Before switching workspaces (`show_m365_workspace()`) or terminating the application (`closeEvent()`), `flush_all_saves()` collects all active debounce timers and dirty tickets.
- If persistence fails or dirty tickets remain, the status indicator updates to `● Save Failed` (bold red), workspace switching is refused, and `closeEvent` ignores the close event (`event.ignore()`) to keep the window open and preserve all in-memory drafts and images.
- Logical active ticket identity is tracked continuously via `_logical_active_scratchpad_id` across tab switches, pane changes, and editor focus events, ensuring closing the application while in the M365 workspace correctly persists the active ticket across sessions.

---

## 5. Viewport Constraints & Responsive Desktop Geometry

### Workspace Minimum Sizing Boundaries
- **Notes Workspace:** `660x400` logical pixels. Tailored for portrait monitors (e.g. physical resolution 1050x1680 at 150% Windows scaling, providing ~700px viewport) without clipping toolbars or editors.
- **Mini-HUD Mode:** `340x200` minimum logical pixels. Dynamically docks as an elongated right sidebar (`440px` width) pinned always-on-top. Keeps both Row 1 and Row 2 T-Notes toolbars (`self.toolbar` and `self.toolbar.secondary_toolbar`) visible in compact mode whenever T-Notes is active (hiding them only in the M365 Launcher workspace), while hiding the history drawer to maximize note space. If the window was maximized prior to toggling HUD, it is normalized to restore native border resizing handles, and the maximized state is restored upon exiting HUD. Resolves the active screen via `_get_hud_screen()` (evaluating title bar top-center before window center) to seamlessly support multi-monitor setups with disparate coordinates (e.g. upper portrait monitors with negative Y bounds). Compensates for native window frame decorations (`title_h` and `extra_h`) to bound height to `avail.height() - extra_h`. Window position is completely unconstrained during user drags (`moveEvent` updates `maximumHeight` for the active screen without touching `x` or `y`, preventing drag loop fighting and flashing), while `resizeEvent` cleanly clamps height against the taskbar (`_clamp_hud_height_to_taskbar`) if resized downwards into the taskbar area. Suppresses responsive history and split auto-expansion while in HUD mode. Features a left-side bottom bar cluster at the same left emplacement as normal mode (in T-Notes: `HUD`, `M365 Launcher`, `Split`, `History`; in M365: `HUD`, `T-Notes`, `Categories`, `Active Ticket`), ensuring immediate 1-click workspace restoration and bidirectional panel toggling without manual resizing.

### Desktop Work-Area Clamping (`_clamp_geometry_to_screen`)
- Window geometry is bounded using `screen.availableGeometry()` on startup, HUD exit, and resize events.
- Coordinates are clamped:
  - `max_x = avail.x() + avail.width() - new_w`
  - `max_y = avail.y() + avail.height() - new_h`
  - `new_x = max(avail.x(), min(geo.x(), max_x))`
  - `new_y = max(avail.y(), min(geo.y(), max_y))`
- This ensures the application never spawns or restores off-screen when moving across multi-monitor setups with disparate scaling factors or resolutions.

### Status Bar Contraction (`CompactLabel`)
- The active ticket information label in the status bar subclasses `CompactLabel(QLabel)` with a horizontal `minimumSizeHint` width of 0.
- This relaxes the status bar's minimum size from >800px down to ~380px, eliminating right-edge clipping on narrow monitors.


## 6. Button Glow Animations (src/ui/components/glow_effect.py)

- T-Notes toolbar, status-bar, History drawer and tab-corner buttons (QPushButton / QToolButton) are decorated once at the end of TechPadMainWindow._setup_ui() via pply_glow_to_buttons(). M365 workspace widgets are intentionally not decorated.
- Each button owns a `GlowAnimator` (event filter + `QGraphicsDropShadowEffect`) with colors cycled from a 12-color accent palette.
  - **Hover:** glow fades in (180ms) and slowly cycles through the hue wheel (3.6s loop).
  - **Click (left press):** glow flares brighter and wider (level 1.7, 90ms) and settles back to hover level on release, or fades out if the cursor has left.
  - **Idle / disabled / hidden:** the effect is disabled (`setEnabled(False)`) so resting buttons render crisp text with no per-frame cost.
- Animations run on the Qt event loop (`QVariantAnimation`); nothing blocks the UI thread. `install_glow()` is idempotent.

### 6.1 M365 Launcher buttons

`TechPadMainWindow._setup_ui()` also passes `self.m365_workspace` to `apply_glow_to_buttons()`, so every `QPushButton` / `QToolButton` in the M365 PowerShell Launcher (Back, Help, category/ticket toggles, Run/Cancel/Clear, results actions, company/auth/target controls, ticket header tools, sidebar stopwatch) uses the same hover/click glow. The M365 help dialog's Close button is decorated via `install_glow()`.

### 6.2 Ticket tab glow (`TechPadTabBar`)

Tabs are painted by `TechPadTabBar.paintEvent()`, so they use a painted glow instead of a graphics effect:
- The bar enables mouse tracking and tracks the hovered / pressed tab index (`_set_glow_hover`, `_set_glow_press`). A 16ms `QTimer` eases per-tab levels (`glow_level(i)`: 0 idle, 1 hover, 1.7 pressed) and cycles the hue; it stops itself once all tabs are idle.
- `_paint_tab_glow()` draws a hue-cycling tint, concentric inward glow rings and a bright top stripe over the tab's owned color; a click press widens and brightens the rings.
- `paintEvent()` also overlays a top-half glossy glass sheen (`QLinearGradient`), while `TechPadTabWidget._update_active_pane_glow()` aligns the pane's top accent border with the active tab color.
- Glow is suppressed while a tab is being dragged, and resets on `tabInserted`, `tabRemoved`, `tabMoved` and mouse leave. Color-ownership, drag placeholder and reorder behavior are unchanged.

### 6.3 Neon Aurora Glass Dark theme, Input Glow, Shimmer Bars & Status Pulses

- **`assets/styles/dark_theme.qss` (Neon Aurora Glass Dark):** Uses deep obsidian/slate surfaces with glossy multi-stop `qlineargradient` toolbars, tab bar, dock titles, status bar, buttons, neon-bordered list selections, and glowing slider/scrollbar tracks while maintaining dark-mode contrast rules.
- **Input field glow (`InputGlowAnimator`, `apply_glow_to_inputs`):** Decorates `QLineEdit`, `QComboBox`, `QAbstractSpinBox`, and `QPlainTextEdit` inputs across drawers, find/replace, M365 workspace panels, and dialogs with hover/focus neon halos while skipping internal child line edits inside spin/combo controls and disabling its `QGraphicsDropShadowEffect` when idle.
- **Shimmer strips (`AuroraAccentBar`):** Pin-attached 2px gradient accent strips mounted along the bottom edge of `secondary_toolbar` and top edge of `status_bar` (`WA_TransparentForMouseEvents`), tracking resize/show/hide events without perturbing toolbar layout geometry, and automatically pausing their repaint timer while dragging or editing large documents (`>= 25,000` characters via `src/core/editor_performance.py`).
- **Feedback pulse (`pulse_widget_glow`):** Flashes a fading glow halo around status-bar telemetry/save pills on save completion or clipboard exports.

### 6.4 Global Neon Aurora Hover Tooltips (`src/ui/components/aurora_tooltip.py`)

- `install_aurora_tooltips(app)` (idempotently invoked in `src/main.py` and `TechPadMainWindow.__init__`) registers `AuroraToolTipManager` as a single application-level event filter on `QApplication` without modifying any buttons, button stylesheets, or `GlowAnimator` instances.
- **Universal Tooltip Resolution:** Intercepts `QEvent.ToolTip` (`QHelpEvent`) across standard widgets (`QPushButton`, `QToolButton` + `defaultAction`, `QLineEdit`, `QSlider`, `QSpinBox`, etc.), `QTabBar` per-tab tooltips (`TechPadTabBar`), `QAbstractItemView` viewports (`Qt.ToolTipRole` in `HistoryDrawer` and M365 lists), `QMenu` actions, and `QAbstractScrollArea` viewports (`TechPadEditor`). Live inline image drag-resize feedback in `TechPadEditor` also routes through `show_aurora_tooltip(..., sticky=True)` and `hide_aurora_tooltip()`.
- **Custom Translucent Rendering (`AuroraToolTipWidget`):** Frameless `Qt.ToolTip` overlay (`WA_TranslucentBackground`, `WA_ShowWithoutActivating`, `WindowTransparentForInput`) painting:
  - Multi-layer outer iridescent neon glow halo inside a `11px` transparent perimeter margin (`GLOW_MARGIN`) so outer glow never clips.
  - Deep jewel-tone aurora glass background (midnight sapphire, royal amethyst, emerald-teal) with drifting radial aurora light pools, a glossy top reflection, and an animated diagonal sheen sweep.
  - Rotating iridescent rainbow `QConicalGradient` neon perimeter border with an inner specular chrome rim and orbiting starlight border glints.
  - Dynamic flowing rainbow text rendered via DPR-aware alpha masking (`QTextLayout` + `CompositionMode_SourceIn`) over a crisp dark contrast drop-shadow, supporting multi-line wrapping and basic rich-text normalization.
- **Transitions & CPU Hygiene:** Smoothly animates `windowOpacity` + subtle vertical glide on appear (`175ms`, `OutCubic`) and disappear (`135ms`, `InCubic`), honoring `panel_transition.TRANSITIONS_ENABLED` for deterministic synchronous unit tests. Clamps strictly within the active monitor's `availableGeometry()` across multi-monitor layouts. Its `~33ms` effect timer runs strictly while visible and stops immediately upon hiding (0% idle CPU).

### 6.5 Dynamic App Gradient Backdrop & Interactive Mouse-Hover Glass Effect (`src/ui/components/glass_backdrop.py`)

- `install_glass_backdrop(window)` (invoked at the end of `TechPadMainWindow._setup_ui()`) attaches `AuroraGlassBackdrop` and its mouse-transparent `AuroraGlassOverlay` (`Qt.WA_TransparentForMouseEvents`, `Qt.WA_TranslucentBackground`, `Qt.NoFocus`) across the main window.
- **Cached Slow Full-Spectrum Rainbow Backdrop:** `TechPadMainWindow.paintEvent()` draws a compact `96 × 54` offscreen `QImage` buffer (`_backdrop_cache`) smoothly upscaled with `SmoothPixmapTransform`, refreshed every `3` ticks (~10 Hz) as `phase` cycles slowly across 360° (~30s cycle, HSV-interpolated across `DARK_RAINBOW_BACKDROP_PALETTE` and `RAINBOW_LIGHT_PALETTE`) without concentric Mach-banding or full-window mouse-move repaints.
- **Zero-Lag Interactive Mouse-Hover Glass Effect:** An application-level non-consuming event filter tracks pointer motion and wheel scrolling `1:1` (`SPOTLIGHT_SMOOTHING = 1.0`), issuing targeted dirty-rectangle updates on `AuroraGlassOverlay` for the rainbow spotlight lens and live ancestor/scroll-viewport-clipped colorful panel border rims + top specular edge highlights.
- **Zero Idle CPU:** The animation timer runs strictly while `window.isVisible() and not window.isMinimized()`, stopping immediately upon hide/minimize/close.

### 6.6 Iridescent Shining Caret, Unified Scrollbars & Preferences Sync (`src/core/iridescent_fx.py`, `src/ui/components/neon_scrollbar.py`)

- **Pure Prism Math (`src/core/iridescent_fx.py`):** Qt-free palette interpolation, specular highlight positioning, and caret breathing opacity shared by `TechPadEditor` and `IridescentScrollBar` (aliased as `NeonAnimatedScrollBar`).
- **1:1 Main & Detached Window Parity:** Every ticket editor, `HistoryDrawer`, `HistorySearchPage`, `InlineTicketPickerPanel`, `CompanyDirectoryPage`, and `M365LauncherWidget` scroll area across both `TechPadMainWindow` and `DetachedTicketWindow` shares `IridescentScrollBar` and the dirty-rect animated iridescent caret (`cursorWidth(0)` when active, timers stopped on focus-out/hide/minimize/close/offscreen).
- **Live Preferences Sync (`SettingsService` & `VisualEffectsConfig`):** `src/core/theme_tokens.py` defines pure-Python `ThemeTokens` (`dark` Cyber Neon Aurora / `light` Prism Glass), `LIGHT_LOG_BADGES`, and WCAG contrast helpers; `src/core/iridescent_fx.py` defines the pure-Python immutable `VisualEffectsConfig`, dual-theme prism stops (`DARK_IRIDESCENT_STOPS` / `LIGHT_IRIDESCENT_STOPS`), bounded `get_fx_multipliers()`, `sanitize_visual_effects_config()`, and preset builders (`preset_full_prism`, `preset_calm_screenshare`, `preset_minimal_classic`); and `src/ui/styles/theme_qss.py` generates complete application and component QSS dynamically. `SettingsService` (`src/services/settings_service.py`) exposes `get_visual_effects_config()` / `save_visual_effects_config()`. Saving Preferences in `SettingsDialog` broadcasts `apply_theme_and_effects()` live across `TechPadMainWindow`, `DetachedTicketWindow`, Mini-HUD, Split View, workspace pages, pop-ups, and Cyber Neon Studio without restarting or rewriting saved ticket HTML.

### 6.7 Unified Cyber Neon Aurora Pop-Up Chrome (`src/ui/components/backdrop_ripple_painter.py`, `src/ui/components/cyber_popup_chrome.py`)

- **Universal Frameless Emoji Title Bar & Modal Edge Resizing:** `install_cyber_popup_chrome(dialog)` equips every pop-up window across T-Notes (`SettingsDialog`, `QPrintPreviewDialog`, `CommandPaletteDialog`, `QuickToolsDialog`, `PiiScrubberDialog`, `EditTicketDialog`, `QuickAddCompanyDialog`, `AddTemplateDialog`, `SummaryFormatterDialog`, `CompanyCsvImportDialog`, `ArchiveTaxonomyDialog`, `EditTicketTaxonomyDialog`, `AiSelectionPreviewDialog`, `OllamaPreviewDialog`, `ResizeImageDialog`, `TextAnnotationDialog`, `pick_cyber_color` `QColorDialog`, and custom `QMessageBox` prompts), M365 PowerShell Launcher (`ProfileDialog`, `AdministratorDialog`, `M365HelpDialog`, `M365DeviceCodeDialog`, `M365PreflightDialog`), and History (`SemanticSettingsDialog`) with `CustomTitleBar` (`➖`, `⬜`/`❐`, `❌` emoji buttons, drag strip, double-click maximize/restore) and `PopupFramelessResizeFilter` (8-edge/corner drag-resizing safe while `activeModalWidget() is dialog`).
- **Chromodynamic Animated Backdrop, Hover Dynamic Gradient & Click Ripples (`ChromodynamicBackdropRipplePainter`):** Paints a z-bottom animated dark-aurora underlay (3 orbiting nebula clouds, flowing Bezier rainbow plasma ribbons, diagonal glass sheen, and a cursor-following dynamic prism radial spotlight whose hue shifts with both pointer XY and clock phase) paired with a z-top mouse-transparent (`Qt.WA_TransparentForMouseEvents`) multi-ring chromatic click ripple and shiny rotating 360° `QConicalGradient` outer pop-up frame.
- **Animated Gradient Text, Dynamic Neon Borders, Color-Changing Buttons & Shiny Color Boxes:**
  - `CyberAnimatedTextGradientEffect` paints flowing rainbow prism gradient text on pop-up titles and section headers without altering `QLabel.text()`.
  - `CyberDynamicNeonBorder` wraps inputs, combo boxes, spin boxes, lists, and tables with animated neon borders and smooth `180 ms` hover/focus `QVariantAnimation` transitions.
  - `CyberColorChangingButtonEffect` paints semantic animated gradient fills (`aurora`, `prism`, `emerald`, `crimson`, `indigo`) with smooth hover transitions and diagonal prism sweep + starburst click ripples.
  - `install_shiny_color_box_frame()` and `install_shiny_card_frame()` frame all color swatch boxes (including `EditTicketDialog` tab color boxes, `ResizeImageDialog` annotation swatches, `PiiScrubberDialog` redaction badges, and `pick_cyber_color` `QColorDialog` wells) and inner `QGroupBox` / `QTabWidget` cards with rotating shiny multicolor neon frames.
  - Shared per-dialog `CyberNeonClock` (`45 ms`) stops immediately on `Hide` / `Close` (`0%` idle CPU when pop-ups close), and `TechPadMainWindow._resolve_popup_parent()` parents pop-ups to whichever top-level window (`TechPadMainWindow` or `DetachedTicketWindow`) is active.

## 7. Side-Pane Slide Transitions (`src/ui/components/panel_transition.py`)

`PanelWidthTransition` animates a pane's width (220ms, InOutCubic `QVariantAnimation` driving `setFixedWidth`) when it is toggled. It is used by:

| Module | Pane | Owner |
| :--- | :--- | :--- |
| T-Notes | Split sidebar (left, `secondary_tab_widget`) | `TechPadMainWindow._split_transition` (`open_split_view` / `close_split_view`) |
| T-Notes | History drawer (right dock) | `TechPadMainWindow._history_transition` (`_toggle_history_drawer`) |
| M365 Launcher | Categories (left, `navigation`) | `M365LauncherWidget._nav_transition` |
| M365 Launcher | Active Ticket (right, `ticket_sidebar`) | `M365LauncherWidget._ticket_transition` |
| History Search | Active Ticket (right, `ticket_sidebar`) | `HistorySearchPage._ticket_transition` |
| Company Directory | Active Ticket (right, `ticket_sidebar`) | `CompanyDirectoryPage._ticket_transition` |

- **Open:** the pane is shown at ~1px and slides out to its target width (remembered width, saved splitter size or default), then the original min/max width limits are restored and exact splitter/dock sizes are applied.
- **Close:** the pane slides in and is hidden only when the animation finishes; limits are restored and the previous splitter sizes are re-applied so a later show restores the old width.
- **Safe fallbacks:** if the parent is not visible (startup, other workspace page, tray, Mini-HUD/compact single-pane Split) or `TRANSITIONS_ENABLED` is `False`, panes show/hide immediately with identical final state. Reversing a toggle mid-animation continues from the current width. `_save_session_state` does not record splitter sizes while the Split transition is running.
- Tests set `panel_transition.TRANSITIONS_ENABLED = False` (autouse fixture in `tests/conftest.py`); `tests/test_panel_transition.py` opts back in.
- **Workspace, Tab, Overlay Bar & Dialog Transitions:**
  - `WidgetFadeTransition` / `fade_in_widget()`: Temporary opacity fade-in (`160ms`) on `workspace_stack` and primary `TechPadEditor` tab switches; clears `setGraphicsEffect(None)` on completion/cancellation so child button/input glow halos never remain clipped.
  - `SlideFadeBarTransition` / `animate_bar_show()`: Smooth vertical slide + fade entrance (`180ms`) for `FindReplaceBar`.
  - `animate_dialog_show()`: Fades dialogs in (`165ms`) via `windowOpacity` without attaching parent `QGraphicsOpacityEffect` instances.
  - All transitions honor `panel_transition.TRANSITIONS_ENABLED` for deterministic synchronous test behavior.

## 8. Backup & Autostart Infrastructure

### 8.1 Online SQLite Snapshots & Bulk Notes Export (`src/services/backup_service.py`)
- **Online SQLite Backup API:** Leverages `sqlite3.Connection.backup()` to create consistent point-in-time snapshots of `techpad.db` without locking the active database or interrupting concurrent WAL operations.
- **Daily Automated Snapshots:** Automatically triggers on application startup or background save, writing snapshots to `~/.techpad/backups/techpad_YYYY-MM-DD.db.bak`.
- **Rolling 7-Day Retention:** Snapshots older than 7 calendar days are automatically pruned, preserving disk storage.
- **Bulk Notes ZIP Export (`export_all_notes_to_zip`):** Atomically packages all active and archived notes (via `.zip.tmp` + `os.replace`, pure-Python helpers in `src/core/zip_export.py`) into a portable categorized `.zip` archive (defaulting to the OS Downloads folder as `T-Notes_Export_YYYY-MM-DD_HHMM.zip`) containing:
  - `current/`: Flat `.md` files for active notes with YAML frontmatter and `../images/<file>.jpg` links.
  - `history/<Company>/` (and `history/Unassigned/`): Archived `.md` files grouped by case-folded, Windows-safe company folder name with `../../images/<file>.jpg` links.
  - `images/`: Embedded JPEG images referenced via depth-aware relative paths.
  - `manifest.json`: Machine-readable index with `current_count`, `history_count`, `total_count`, `history_company_count`, `history_company_counts`, and per-note `path` / `category` / `company_folder`.

### 8.2 Windows Autostart & Smart Recovery (`src/services/autostart_service.py`)
- **HKCU Run Registry Management:** Reads and writes to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\TNotes` without requiring administrator privileges or UAC elevation.
- **Enabled by Default with Safe Working-Directory Bootstrap:** `init_database()` sets `autostart_enabled = "true"` by default and `src/main.py` prepends the repository root to `sys.path` / sets working directory on launch so Windows login invocations starting in `System32` import `src.*` cleanly and keep the `Run` entry synchronized while respecting user opt-out in `SettingsDialog`.
- **Silent Boot via `pythonw.exe`:** Configures GUI-mode execution passing `--tray` to prevent terminal console flashing on workstation boot (or invokes `"T-Notes.exe" --tray` directly when running frozen).
- **Smart Restore:** Restores either desktop window presentation or silent system tray residency based on the technician's previous session state.

### 8.3 Standalone Windows Packaging (`T-Notes.spec` & `build.ps1`)
- **Frozen Resource Resolution (`src/core/paths.py`):** `is_frozen()`, `get_bundle_root()`, and `resource_path(*parts)` resolve read-only UI assets (`assets/`), database schema (`src/database/schema.sql`), M365 contract schemas (`docs/contracts/m365/schemas/`), protocol helpers, and PowerShell scripts (`scripts/m365/`) from `sys._MEIPASS` when packaged via PyInstaller `--onedir` (`T-Notes.spec`), and from the repository root in source mode.
- **Persistent User Storage:** All mutable state—`techpad.db`, embedded JPEG BLOBs, WAL journals, daily backups, frozen synthetic metadata cache (`cache/m365_synthetic`), and frozen plain-text exports (`exports/`)—writes strictly under `%APPDATA%\T-Notes` on Windows (never inside `_MEIPASS`), surviving `--onedir` rebuilds and upgrades.
- **Zero-Console PowerShell 7 Invocations (`src/core/powershell_utils.py`):** Host worker (`M365WorkerHost.ps1`), synthetic operation runner (`M365SyntheticRunner.ps1`), and preflight probe (`M365PreflightProbe.ps1`) execute through `build_powershell_file_command()` (`-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File <script>`) and `hidden_subprocess_kwargs()` (`CREATE_NO_WINDOW` + `STARTUPINFO` `SW_HIDE`).
- **Qt Media Plugins & Build Automation:** `T-Notes.spec` explicitly allowlists required PySide6 plugins (`imageformats` without `qpdf.dll`, `platforms/qwindows.dll` + `qoffscreen.dll`, `styles/qmodernwindowsstyle.dll`, `iconengines/qsvgicon.dll`), excludes unused heavy Qt modules (`QtWebEngine*`, `QtPdf*`, `QtQuick*`, `QtQml*`, `QtMultimedia*`, etc.), and bundles `jsonschema_specifications` metaschemas. `build.ps1` strictly uses `.venv\Scripts\python.exe` by default (unless `-PythonExe` is passed), verifies required runtime files and absence of bloated Qt DLLs inside `dist\T-Notes\`, and packages `dist\T-Notes-v<APP_VERSION>-win64.zip` (skip with `-SkipZip`).
- **Isolated Synthetic Sandbox Override (`TNOTES_DB_PATH`) & Frozen Self-Test:** When `TNOTES_DB_PATH` is set in the environment, `src/config.py` resolves `DEFAULT_DB_PATH` to that isolated SQLite file and `src/main.py` skips legacy `%APPDATA%` migration, Windows autostart registration, and daily backup side effects so `scripts/create_synthetic_sandbox.py` and `scripts/smoke-test-exe.ps1` can run isolated QA sessions cleanly against `%TEMP%`. Passing `--smoke-self-test` (gated strictly on `TNOTES_DB_PATH`) runs a headless end-to-end frozen verification pass inside `T-Notes.exe`.
