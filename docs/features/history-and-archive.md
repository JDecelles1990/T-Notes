# History Drawer & Ticket Archival

## S001 history visibility during M365 navigation

The candidate hides the existing history dock while M365 is displayed and disables
its Notes toolbar/status/shortcut entry points. Back restores previous visibility
and enabled state; navigation neither refreshes nor replaces ticket history.
Archive/restore/delete behavior is unchanged. Close-to-tray or explicit Quit from
M365 persists the pre-navigation Notes drawer preference rather than its transient
hidden state. No execution-history store is introduced. Independent review and
integration remain pending.

## 1. Overview
The **History Drawer** is a collapsible side panel (`QDockWidget`) that stores completed or paused tickets. It combines SQLite FTS5 search with one-click tab restoration, allowing technicians to quickly reference past solutions without cluttering their active workspace.

---

## 2. Drawer Layout & Components

- **Dock Area:** Docked to the right side of the main window (`Qt.RightDockWidgetArea`), toggleable via `Alt+H`, the top toolbar compact button (`🕰️`), or the status bar button (`🕰️ History`).
- **Live Search Field (`QLineEdit`):** Positioned at the top of the drawer with clear button. Typing immediately filters tickets in real time.
- **Ticket List (`QListWidget`):** Displays archived tickets with:
  - Header: `#{ticket_number} — {client_name} ({title})`
  - Subtitle: `⏱️ {minutes}m | 📅 {YYYY-MM-DD} | {Snippet preview}` (time badge omitted if elapsed time is 0)
  - Detailed Tooltip: Surfaces comprehensive metadata on hover:
    - Ticket Number & Client Name
    - Title / Summary
    - Created timestamp (UTC)
    - Archived timestamp (UTC)
    - Total Active Troubleshooting duration in seconds
- **Two-Mode Drawer Switch (`🕰️ History` / `🧭 Similar`):** At the top of `HistoryDrawer`, a compact two-pill switch toggles between the chronological archive search view (`🕰️ History`) and the **Similar Solved Tickets** view (`🧭 Similar`, also opened directly via `Ctrl+Alt+S` or the editor context menu in both `TechPadMainWindow` and `DetachedTicketWindow`).
  - **Engine & Fallback (`src/services/similar_tickets_service.py`):** Builds a normalized `TicketContext` via `TicketContextBuilder`, skips short/empty notes (`< 12` meaningful chars), excludes the active `ticket_id`, runs Tier 1 offline FTS5 + deterministic entity-overlap (`Entity`) and `RESOLVED` boosts (`mode="offline_fts"`), and when Ollama is online (`qwen3-embedding:0.6b`, `num_ctx=2048`), fuses semantic hits via `search_history_hybrid` RRF (`mode="hybrid_rrf"`) with silent fallback to `offline_fts` on any timeout or error.
  - **Async Debounce & On-Demand `✨` Recap (`src/ui/components/similar_tickets_worker.py`):** When `HistoryDrawer` is visible in `🧭 Similar` mode, active tab changes and edits trigger a `1200 ms` debounced `SimilarTicketsWorker` lookup gated by `compute_signature()` and a monotonic `request_seq` guard (pausing automatically while hidden or in `🕰️ History` mode). Each Neon Glass card provides `◫` (**Open in Split View**) and an on-demand `✨` (**2-Bullet Fix Recap**) button running `ResolutionRecapWorker` (`qwen3.5:4b` with `think=False`, `num_ctx=4096`, `temperature=0.1` when online, or deterministic `[x]`/`RESOLVED` line extraction when offline).
- **Action Buttons:**
  - `Restore Tab`: Re-opens the selected ticket as an active tab.
  - `Delete`: Prompts for permanent deletion of the ticket and its images.
- **Resizable Splitter & Ergonomic Dimensions:**
  - **Draggable Splitter Handle:** Styled via `QMainWindow::separator` (6px width, `#2d2d2d` dark background, `#007acc` blue highlight on hover) making the resize boundary between the central editor and History Drawer immediately visible and easy to grab.
  - **Default Width (`sizeHint`):** Defaults to `380px` (via `sizeHint(QSize(380, 600))` and `resizeDocks([self.history_drawer], [380], Qt.Horizontal)`), providing ample room for full ticket headers, time tags, dates, and preview snippets without horizontal truncation.
  - **Minimum Width Boundary:** Constrained to a minimum of `280px` (`setMinimumWidth(280)`) to prevent collapsing into an unreadable state while still granting full flexibility to resize wider on high-resolution displays.

---

## 3. Workflow & State Transitions

```mermaid
stateDiagram-v2
    [*] --> ActiveTab: Tab Created (Ctrl+T)
    ActiveTab --> ActiveTab: Debounced Auto-Save (1500ms)
    ActiveTab --> Archived: Tab Closed -> "Archive to History"
    ActiveTab --> Deleted: Tab Closed -> "Delete Permanently"
    Archived --> ActiveTab: Drawer -> "Restore Tab"
    Archived --> Deleted: Drawer -> "Delete"
    Deleted --> [*]
```

### 3.1 Archiving a Ticket & Appended Audit Trail
When a tab is closed via `✕`, `Ctrl+W`, or right-click **Archive to History**:
1. Active stopwatch elapsed seconds and debounced edits are flushed synchronously to SQLite.
2. `ScratchpadService.archive_ticket(scratchpad_id)` performs automated audit calculation:
   - **Tab Created:** Original creation timestamp (`created_at` in UTC).
   - **Tab Archived:** Instantaneous archive timestamp (`archived_at` in UTC).
   - **Total Tab Open Duration:** Complete wall-clock lifespan the scratchpad tab was active (e.g. `1h 45m 20s`).
   - **Active Troubleshooting Time:** Cumulative billable stopwatch time (e.g. `00:35:10` / `0.75h billable`).
3. An audit summary box is automatically formatted and appended to the ticket's `content_html`:
   ```html
   <div class="ticket-archive-audit" style="...">
       <div>📦 Ticket Archive Audit Summary</div>
       <div>• Tab Created: 2026-11-01 20:10:00 UTC</div>
       <div>• Tab Archived: 2026-11-01 20:55:00 UTC</div>
       <div>• Total Tab Open Duration: 45m 0s</div>
       <div>• Active Troubleshooting Time: 00:15:00 (0.25h billable)</div>
   </div>
   ```
4. `scratchpads.status` is set to `'archived'`, and `archived_at` is recorded in SQLite.
5. The tab is removed from the central tab widget and immediately appears in the History Drawer list with time tags and hover tooltips.

### 3.2 Real-Time FTS5 Search Filtering
1. The technician types a search query (e.g. `VPN timeout Cisco`).
2. `HistoryDrawer._on_search_changed()` delegates to `ScratchpadService.search_tickets(query, status='archived')`.
3. SQLite FTS5 searches indexed ticket numbers, client names, and note contents.
4. Results are ranked and displayed within milliseconds.

### 3.3 Restoring an Archived Ticket
1. The technician selects an archived ticket in the list and clicks **Restore Tab** (or double-clicks the item).
2. Alternatively, pressing `Ctrl+Shift+T` at any time restores the most recently archived ticket immediately without opening the drawer.
3. If the ticket is already open in an active tab, the tab widget immediately focuses that tab.
4. If not open:
   - `ScratchpadService.restore_ticket(scratchpad_id)` sets `status = 'active'` and calculates the next `tab_order`.
   - A new tab is instantiated with its saved HTML and images loaded from SQLite.
   - The drawer list refreshes, removing the item from archive.

### 3.4 Restoring into Side-by-Side Split View
1. Right-clicking any ticket item in the History Drawer list displays a context menu featuring:
   - **Restore Tab:** Re-opens the ticket in the primary tab bar.
   - **◫ Open in Side-by-Side Split:** Restores the archived ticket directly into the secondary pane of Split View.
   - **Delete Permanently:** Prompts for permanent removal.
2. Selecting **◫ Open in Side-by-Side Split** allows technicians to compare or extract information from an archived ticket alongside their active ticket without navigating away or losing context.



## Save-before-archive barrier

Direct primary/secondary Archive, both prompted Archive choices, and Close Other
Tabs use `_save_before_archive`. It snapshots and saves the live editor directly,
including dirty tickets whose 1500ms debounce timer stopped after an earlier
failure. It archives and removes an editor only after a current-revision committed
save acknowledgement. Missing dirty editors and persistence errors refuse archive,
retain HTML/undo/images and show Save Failed with Ctrl+S Retry guidance. Retrying
Archive itself also retries persistence without another edit. Close Other Tabs
stops at the first failure; earlier individually successful archives remain.
Archive audit metadata remains a subsequent operation; a failure there retains
the editor for recovery. There is no batch-wide archive transaction.

### History drawer slide transition

Toggling the History drawer (`Alt+H`, ribbon, status bar) slides the dock open/closed (~220ms) via `PanelWidthTransition`. The drawer remains visible until the close animation ends; the last width (min 320px, default 380px) is remembered and re-applied with `resizeDocks`. Responsive auto-collapse and restore paths stay instant. See `docs/architecture/system-overview.md` section 7.

---

## 4. Full-Page History Search Workspace (`HistorySearchPage`, `Ctrl+Shift+F`)

`src/ui/components/history_search_page.py` provides a read-first master-detail FTS5 workspace (`HistorySearchPage`) hosted alongside `workspace_stack` inside `TechPadMainWindow.main_stack`:

- **Clean Control Separation & Top-Bar `🗒️` Swap:** On the Notes workspace, the top toolbar **`🕰️`** button and **`Alt+H`** shortcut continue toggling the right-side quick `HistoryDrawer`, while the bottom status-bar **`🕰️ History`** button (`btn_toggle_drawer` / `bottom_history_btn`) and **`Ctrl+Shift+F`** toggle `HistorySearchPage` (temporarily hiding `HistoryDrawer` if open and restoring it when returning). When viewing either `HistorySearchPage` or `CompanyDirectoryPage`, the top toolbar **`🕰️`** slot swaps to a checkable **`🗒️`** button (`set_history_button_mode("active_ticket")`) that toggles the shared `ActiveTicketSidebar` right pane (`src/ui/components/active_ticket_sidebar.py`) bound strictly to that window's active ticket, while the bottom-bar **`🕰️`** History navigation button stays untouched (transforming into **`📝` / `T-Notes`** only when inside History). Pressing **`Alt+H`** while on History or Company Directory closes the page and toggles `HistoryDrawer` so two right-side drawers never collide.
- **Shared `ActiveTicketSidebar` & Bottom Bar Swap (`Split` -> `Active Ticket`):** Inside the History module, the bottom bar's `Split` button is replaced by a checkable **`Active Ticket`** button (`btn_history_active_ticket`) synchronized with the top-bar **`🗒️`** button and the sidebar's corner `✕` close button, sliding `HistorySearchPage.ticket_sidebar` (an `ActiveTicketSidebar` instance) open/closed via `PanelWidthTransition` (`300px`). Both `HistorySearchPage` and `CompanyDirectoryPage` share `ActiveTicketSidebar` with `M365LauncherWidget` (synced bidirectionally with the window's active ticket via `apply_synced_html`, preserving `QTextDocument` ownership on unbind/hide/close, formatting tools, and stopwatch) in both `TechPadMainWindow` and `DetachedTicketWindow`. Entering either page binds `TechPadToolBar` and `_get_active_editor()` to `page.ticket_editor` (cleanly rebinding back to the tab editor on return), and both the toolbar and the sidebar `...` color/highlight actions apply `QTextCharFormat` directly to captured `QTextCursor` selections across color-picker focus transitions.
- **2-Row Responsive Filter Header & Auto-Width Dropdowns:** `HistorySearchPage.filter_header` splits controls into **Row 1** (`← Active Tickets`, expanding `search_input`, **Search Mode** (`Exact` / `Smart`), **`⚙ Semantic`**, and live match counter) and **Row 2** (a wrapping `FlowLayout` in `src/ui/components/flow_layout.py` holding **Client / Company**, **Date Range**, **Domain**, **Symptom**, **Resolution**, and **Sort**). Every filter dropdown uses `AutoWidthComboBox` (`src/ui/components/auto_width_combo.py`), which computes popup width from `view().fontMetrics().horizontalAdvance(...) + padding`, disables item elision (`Qt.TextElideMode.ElideNone`), clamps popup geometry to the active monitor's `availableGeometry()`, and keeps each combo's `toolTip()` synchronized with the full selected label.
- **Sanitized Card & Drawer Snippets (`src/services/snippet_sanitizer.py`):** All History search result snippets (both empty-query previews and FTS5 `snippet()` windows) and `HistoryDrawer` previews pass through `sanitize_preview_snippet` / `sanitize_snippet_html` (and `ScratchpadService.format_preview_snippet`) so `<style>`/`<head>` blocks, `task://toggle` anchors, `<img>` tags (`[Image]`), HTML entities, and mid-tag truncated HTML fragments are stripped cleanly while preserving literal angle brackets (e.g. `<user@domain>`) and `<b>...</b>` match highlights.
- **Custom Dark Cards & Pagination:** `HistoryItemDelegate` renders lightweight rich-text cards displaying assigned taxonomy badges, `Hybrid`/`Semantic` match pills when applicable, and FTS5 `<b>...</b>` snippet highlights (`LIMIT 100` with incremental **Load More**).
- **Accent-Insensitive Preview & Actions:** The read-only preview header displays full ticket metadata plus assigned taxonomy labels, converts stored HTML cleanly while preserving literal angle brackets, highlights query terms via `QTextEdit.ExtraSelection` using diacritic-insensitive offset mapping (`_strip_accents_with_map`), and exposes **Copy All**, **Copy Body**, **Edit Tags** (`EditTicketTaxonomyDialog` with live **✦ Suggest Tags** and instant badge/header refresh preserving scroll & selection and queueing background re-indexing when semantic search is enabled), **Restore to Active** (`restore_ticket_from_history`, which also refreshes `HistorySearchPage` results), and **Clone to New** (`clone_ticket_from_history`, stripping any previous archive audit footer, cloning embedded images, and refreshing `HistorySearchPage` results).
- **Local-First Semantic Search & Clean Teardown:** When opted in via `SemanticSettingsDialog` (`http://127.0.0.1:11434`, `bge-m3`), `QueryEmbeddingWorker` keeps typing non-blocking while `EmbeddingIndexWorker` indexes pending archived tickets on a separate WAL SQLite connection; `TechPadMainWindow.closeEvent` calls `stop_background_indexing()` before exit. Offline or unconfigured endpoints transparently fall back to Exact FTS5 search without modals or freezes.
- **Categorize & Tag in `Edit Ticket Metadata` (`EditTicketDialog`) + Pre-Filled Archive Pop-Up (`ArchiveTaxonomyDialog` & Shared `TaxonomyTagPickerWidget`):**
  - Both dialogs share a single **`TaxonomyTagPickerWidget`** (`src/ui/components/taxonomy_tag_picker.py`, zero `QGraphicsBlurEffect`, zero `sqlite3`/raw SQL) exposing `set_initial_state(saved_tag_ids, suggested_tag_ids)`, `selected_tag_ids()`, and `clear_selection()`.
  - Double-clicking a tab opens `EditTicketDialog` (`✏️ Edit Ticket Metadata`), which embeds the compact 2-column **`🏷️ Categorize & Tag`** picker and **`📖 GuideIT`** button alongside Ticket #, Company, Subject, and Tab Color so technicians can categorize and jump straight to GuideIT Master playbooks while actively troubleshooting:
    - Compact **`Filter tags…`** accent-folded live filter input, sync status badge (`GuideIT Sync` or `Built-in`), **`✦ Suggest Tags`**, and **`Clear All`**.
    - Single-row **`Platform`** group with 5 canonical namespaced IDs (`platform::windows`, `platform::macos`, `platform::linux`, `platform::mobile`, `platform::cloud-m365`), strictly separate from `07_macOS_Mobile_MDM::macos`.
    - 2-tier **`Domain`** picker backed by all **9 GuideIT domains / 28 subject tags** (27 sub-subjects + general **`07_macOS_Mobile_MDM::macos`** listed first inside `07 macOS/MDM`), with a pinned `✨`/`✓` active-suggestions strip, 9 compact domain chips showing selection counts, and sub-subject pills underneath (filtering searches directly across all domains).
    - Existing **Symptom** (7) and **Resolution** (8) groups and legacy alias mappings (so archived tickets carrying `M365 › Exchange`, `Endpoint › Windows OS`, etc. remain readable and searchable without orphaning).
  - **Start-to-Close Tag Lifecycle Sync:** Saving in `EditTicketDialog` persists confirmed tags (`source='manual'`) immediately on the active ticket without archiving and refreshes rich tab tooltips, active-ticket readout tooltips, and History Drawer tooltips across both windows (including across `↗` Detach and `↩` Dock Back). Re-opening `EditTicketDialog` restores all saved tags as `✓ Selected`.
  - Archiving any active ticket via tab close, `Ctrl+W`/`Ctrl+F4`, or the tab context menu (**Archive to History**) opens the compact `1280×720`-friendly (`sizeHint().height() <= 680` px) **`Archive Ticket — Categorize & Tag`** confirmation modal (`ArchiveTaxonomyDialog`, **without** `📖 GuideIT`), **pre-filled with every saved tag as `✓ Selected`** and running EN/FR auto-suggestion only for **uncovered** axes (e.g., newly written `Resolution` / `Symptom` clues at close time) as `✦ Auto-suggested` without overwriting saved tags (`Archive Ticket` saves the combined set; `Archive Without Tags` clears tags and archives untagged; `Cancel` leaves the ticket active with its previously saved tags untouched).
  - **Decoupled GuideIT Master Bridge (`src/core/guideit_bridge.py`, `src/services/guideit_bridge_service.py`):** Reads `taxonomy_export.json` (`guideit.taxonomy.v1`) strictly read-only via `Path.is_file()` and merges live subjects over the bundled baseline while preserving all 5 `Platform` tags and `07_macOS_Mobile_MDM::macos`; launches `GuideIT_Master.exe` via detached `subprocess.Popen` (`CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`, never `shell=True`, zero sibling DB reads). Configured under **Preferences → GuideIT Master Bridge** with `Browse…`, `Auto-Detect`, and live sync status.
  - **Main & Detached Window 1:1 Parity:** `EditTicketDialog` (`Categorize & Tag` + `📖 GuideIT`), pre-filled `ArchiveTaxonomyDialog`, Settings GuideIT Bridge reload, History Search (`platform_combo` + `domain_combo`) / History Drawer (`combo_tag_filter`) filtering (including cross-axis `macOS` matching `platform::macos` OR `07_macOS_Mobile_MDM::macos` and legacy alias expansion), toolbar **`📖`** button, tab context menu **`📖 Open in GuideIT`**, and Command Palette **`📖 Open in GuideIT`** behave identically across `TechPadMainWindow` and `DetachedTicketWindow`. Clicking tab `✕` or window `✕` on `DetachedTicketWindow` continues to dock tickets back (never archiving).
- **Live Related Past Tickets Pill (`💡 N Related`):** While working on an active ticket, `TechPadMainWindow._update_related_history_pill()` extracts hybrid Subject and live note technical keywords (with `OR` matching and same-client BM25 boost via `ScratchpadService.find_related_history()`). When matches exist (`N > 0`), a glowing **`💡 N Related`** status-bar pill appears beside the telemetry pill with an Aurora hover tooltip listing the top past tickets (auto-hidden when 0 matches or outside T-Notes); clicking it opens `HistorySearchPage` pre-filtered to those matches (`All Clients` when keyword matches exist), auto-selects the top match, and opens the **Active Ticket** right pane for side-by-side reference.
- **Detached Window History Search & Restore (`🕰️` / local `Ctrl+Shift+F`):** Inside `DetachedTicketWindow`, clicking `🕰️` opens `HistorySearchPage` bound to the detached window's active editor. Clicking **Restore to Active** invokes `TechPadMainWindow.restore_ticket_into_detached()` via `ScratchpadService.restore_ticket()`, enforcing single-owner placement across all 4 workspace panes and registering `origin_pane="main_left"` so later closing `DetachedTicketWindow` docks the restored ticket cleanly back into Main T-Notes.

---

## 5. Categorized Bulk Notes ZIP Export (`Export All Notes (ZIP)...`)

`BackupService.export_all_notes_to_zip()` (`src/services/backup_service.py`) uses pure-Python helpers in `src/core/zip_export.py` to produce a portable, categorized `.zip` archive with atomic `.zip.tmp` → `os.replace` writes:

```text
T-Notes_Export_YYYY-MM-DD_HHMM.zip
├── current/
│   └── <note>.md                 # Active notes (flat — no company subfolder nesting)
├── history/
│   ├── <Company>/
│   │   └── <note>.md             # Archived notes grouped by sanitized company folder
│   └── Unassigned/
│       └── <note>.md             # Archived notes with blank/null client_name
├── images/
│   └── <image_file>.jpg          # Embedded JPEG screenshots
└── manifest.json                 # Category/company counts and per-note metadata
```

- **Always-Present Category Folders:** Explicit `current/` and `history/` directory entries are emitted even when one category has `0` notes. `history/<Company>/` subdirectories are created only for companies that have archived notes.
- **NTFS & Collision Safety:** `sanitize_company_folder_name()` replaces Windows-illegal characters (`< > : " / \ | ? *` and control chars) with spaces, collapses whitespace, strips leading/trailing dots/spaces, caps length (`<= 80`), maps blanks to `Unassigned`, and appends `_client` to reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`). `resolve_history_company_folder()` folds folder names case-insensitively per export (`"Acme Corp"` and `"acme corp"` share one folder). Note filenames deduplicate deterministically (`_2`, `_3`, …) strictly within each leaf folder.
- **Depth-Aware Image Links & Manifest:** `compute_relative_zip_asset_path()` rewrites `image://local/<uuid>` links relative to each note's exact depth (`../images/<file>.jpg` from `current/`, `../../images/<file>.jpg` from `history/<Company>/`). `manifest.json` records `current_count`, `history_count`, `total_count`, `total_tickets`, `total_images`, `history_company_count`, `history_company_counts`, and per-note `path`, `file`, `category`, and `company_folder`. Deleted tickets (`status = 'deleted'`) are excluded.
- **Default Save Target (Downloads):** All UI triggers route through `prompt_and_export_all_notes_zip()` (`src/ui/components/zip_export_helper.py`), which resolves the OS Downloads directory via `QStandardPaths.StandardLocation.DownloadLocation` (falling back to `~/Downloads`, then `~`) and pre-fills `T-Notes_Export_YYYY-MM-DD_HHMM.zip` every time (users can browse to another folder manually).
- **Main & Detached Window 1:1 Parity:** `Export All Notes (ZIP)...` is available from the toolbar **Copy/Export** menu, Command Palette (`Ctrl+K`), **Settings → Backup & Export**, and System Tray across both `TechPadMainWindow` and `DetachedTicketWindow`, displaying the export breakdown in the active window's status bar (e.g., `Exported 4 current and 19 history notes (3 companies) to T-Notes_Export_2026-12-24_2245.zip`).
