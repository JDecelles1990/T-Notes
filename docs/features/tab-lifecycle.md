# Tab Lifecycle & Workspace Management

## S001 Notes/M365 workspace navigation candidate

Notes remains the default startup workspace on page 0 of MainWindow.workspace_stack;
the original splitter and both tab panes remain intact. Page 1 is the separate
M365LauncherWidget skeleton. M365 Launcher and Back switch pages in the same window
without editor copies, editor transfer, document reconstruction, schema changes or
a second application database. The right sidebar binds the active ticket determined by cursor focus in T-Notes (see [Active Ticket Sidebar in M365](editor-and-formatting.md#95-m365-active-ticket-right-sidebar--zero-lag-shared-document-architecture)).

Before leaving Notes, cancel pending debounce timers and call the existing saver
directly for pending/dirty IDs. Successful persistence clears dirty tracking and
image caches. A failure keeps Notes active, retains unsaved state, and displays a
safe status message. A later explicit navigation attempt retries dirty IDs; an
idle failed timer does not count as saved. Ordinary 1500ms debounce behavior remains.

Switching preserves active ticket/pane, selection/cursor/undo, document/editor
identity, image resources, split membership, opacity, and stopwatch running/paused
state. Back restores prior Notes toolbars, history visibility and enabled controls.
Split/history controls are unavailable on M365. F8 restores the current page.
Alt+T from M365 returns to Notes before entering Mini-HUD; leaving HUD stays on
Notes. Opening M365 from HUD first exits through the existing HUD restoration path.
Tray New Ticket intentionally returns to Notes before creating a ticket.

Close-to-tray saves notes and session state and keeps the current page in RAM;
F8 reopens that page. A new MainWindow restores existing tickets and defaults to
Notes. History preference uses its saved Notes visibility rather than temporary
M365 hiding. No M365 state is added to SQLite. Existing combined tab-order/session
semantics and their split-pane restoration limits remain unchanged. This candidate
is uncommitted and pending independent review/integration.

### S001 Alt+F8 addendum

Alt+F8 toggles Notes and M365 from focus inside either workspace. The visible
M365 Launcher and Back buttons use the same `switch_workspace()` entry point,
including the pending/dirty save barrier and failure refusal. Repeated keys reuse
the same pages, tabs and editors. Auto-repeat is disabled to prevent held-key
page cycling. This is a window-scoped shortcut (`Qt.WindowShortcut`) per window
so `TechPadMainWindow` and `DetachedTicketWindow` never collide, not a Windows
global hotkey.

An application-modal dialog, shutdown, hidden/minimized window or already-active
transition suppresses this route. From Mini-HUD it restores the saved normal
window geometry, topmost flag and control visibility before opening M365; Back
then shows the original normal Notes view. Focus changes during the transition
cannot reload/start/pause the selected ticket's timer. Active ticket, draft edits,
split state and stopwatch state remain preserved. No workspace persistence,
database field or PowerShell functionality is added by this addendum.

## 1. Overview
The multi-tab architecture in T-Notes organizes concurrent troubleshooting sessions into dedicated scratchpads. Each tab maps 1-to-1 with an active ticket record in SQLite.

---

## 2. Tab Bar Features (`TechPadTabWidget`)

### Dynamic Tab Title Formatting with Live Running Minutes & Task Badges
Tabs display concise metadata, real-time troubleshooting elapsed minutes, and live task checklist completion progress:
```text
#{ticket_number} ({minutes}m) {progress_tag} — {client_name | title}
```
- **In-Progress Tasks:** `#INC-4092 (14m) ☑️3/5 — Acme Corp`
- **100% Completed Tasks:** `#INC-4092 (14m) ✅5/5 — Acme Corp`
- **Without Tasks (Standard):** `#INC-4092 (14m) — Acme Corp`
- **When elapsed time is under 1 minute or at 0:** `#{ticket_number} ☑️1/3 — {secondary}`
- Titles longer than 24 characters are truncated cleanly with an ellipsis (`...`) while preserving full tooltips on hover.
- Tab titles update dynamically every minute as the technician works, and instantly whenever checklist tasks are added, removed, or clicked.
- Switching tabs seamlessly pauses the outgoing tab's stopwatch, persists elapsed seconds to SQLite, and loads/starts the incoming tab's stopwatch.

### Rich Tab Hover Tooltips
Hovering over any tab header (in both `TechPadMainWindow` and `DetachedTicketWindow`) displays an instant summary of ticket details, task completion breakdown, accumulated troubleshooting time, all existing ticket metadata contacts (omitting empty fields and deduplicating multi-role company contacts), and assigned tags:
```text
Ticket: INC-4092
Client: Acme Corp
Title: Server Migration
Requester: ⭐ VIP
Tasks: 3/5 completed (60%)
Troubleshooting Time: 14m
Contacts:
  • Main Contact: Jane Doe (jane@acme.com • 555-0100) [⭐ VIP]
  • Ticket Creator: Paul Smith (paul@acme.com)
  • Supervisor 1 (Tech), VIP ⭐: Alex Martin (CTO • alex@acme.com)
```
Contacts refresh live whenever ticket metadata, company links, or company contact records change, and persist across stopwatch ticks and tag updates.

### Automatic Tab Color Ownership (Unique Color per Ticket)
To prevent disorientation across concurrent support sessions, each tab automatically and permanently owns a distinct, vibrant accent color from a curated 12-color technician palette:
- **Curated Palette:** Sky Blue (`#38bdf8`), Emerald (`#34d399`), Purple (`#a855f7`), Amber (`#fbbf24`), Rose (`#f43f5e`), Cyan (`#06b6d4`), Orange (`#fb923c`), Indigo (`#818cf8`), Lime (`#a3e635`), Pink (`#ec4899`), Teal (`#2dd4bf`), and Lavender (`#c084fc`).
- **Visual Presentation:**
  - **Top Accent Line:** Rendered in `TechPadTabBar.paintEvent()` directly atop each tab (3px thick on active tab, 2px on background tabs).
  - **Ambient Background Tint:** A subtle 12%–14% ambient tint (32% when selected) overlays the dark tab background.
- **Persistent Ownership by Ticket ID:** Colors map deterministically to each ticket's `scratchpad_id`. Dragging/reordering tabs, switching between tickets, or restoring archived tickets guarantees that each ticket retains its exact color identity without requiring manual user configuration.

### Slide-Reorganizing, Movable Tabs & Animated Drag-and-Drop
- **Fluid Horizontal Reordering:** Tabs can be clicked and slid horizontally to reorganize their order in real time (`setMovable(True)` and `setDocumentMode(True)`).
- **Midpoint Insertion Mechanics:** Dragging a tab over another tab dynamically evaluates mouse position relative to the hovered tab's center midpoint (`_check_reorder_at`). If hovering before the midpoint, the tab inserts to the left; if hovering past the midpoint, it inserts to the right. This guarantees responsive positioning and prevents snap-back to the original position on click release.
- **Floating Drag Preview Animation (`TabDragPreview`):** When dragging a tab, a semi-transparent floating ghost preview (85% opacity, rounded corners, glowing cyan border `#007acc`, top color accent) tracks the mouse cursor continuously across panes. In the tab bar, the source tab slot renders as a subtle dimmed placeholder slot with a cyan outline.
- **Controllable Auto-Scrolling:** When a dragged tab rests near either edge of the tab strip (`0 <= pos.x() <= 35` on the left or `width - 35 <= pos.x() <= width` on the right), a 220ms timer (`_auto_scroll_timer`) scrolls tabs at a calm, human-controllable speed. Moving outside the tab bar immediately pauses auto-scrolling.
- **Cross-Pane Detachment & Edge Auto-Scrolling:** Pulling a tab vertically out of the tab bar (`pos.y() < -20px` or `pos.y() > height + 25px` into the editor area) or laterally across into an open split pane (`pos.x() < -15px` or `pos.x() > width + 15px`) triggers cross-pane detachment (`_is_dragging_out = True`). While hovering near the left arrow (`btn_prev` at `Qt.TopLeftCorner`) or either edge of the destination tab bar, the destination tab bar automatically scrolls in that direction (`scroll_left_step()` / `scroll_right_step()`) at 220ms intervals, allowing technicians to reveal hidden tabs and place the dragged ticket tab at any desired position in the destination pane.
- **Persistence:** Reorganizing tabs emits `tabMoved` and `tab_reordered`, which immediately updates the session state and persists the new `tab_order` sequence into SQLite.
- **Overflow Navigation:** `setUsesScrollButtons(True)` automatically renders dark-themed scroll navigation arrows when numerous tabs overflow the window width.
### Closable Tabs & Corner Widget
- `setTabsClosable(True)` renders a close button (`✕`) on every tab.
- A persistent `+` button in the top-right corner allows instantaneous tab creation without reaching for the keyboard, backed by the global shortcut `Ctrl+T`.

### HUD Mode Tabs Bar Navigation Arrows (`◀` and `▶`)
- **HUD Mode Visibility:** When Always-on-Top Mini-HUD mode (`Alt+T`) is active, dedicated navigation arrow buttons appear directly on the tabs bar to provide effortless tab cycling within the compact 380px sidebar without requiring manual window resizing.
- **Left Arrow (`◀`):** Positioned at `Qt.TopLeftCorner` (`btn_prev`), cycling focus to the previous ticket tab (`Ctrl+PgUp`).
- **Right Arrow (`▶`):** Positioned at `Qt.TopRightCorner` (`btn_next`) alongside the persistent `+` tab creation button, cycling focus to the next ticket tab (`Ctrl+PgDown`).
- **Dynamic State Management:**
  - Navigation arrows are automatically hidden in standard workspace mode.
  - In HUD mode, the arrows dynamically enable when `count > 1` and disable when only a single ticket tab is open.
  - Clicking either arrow cycles tabs with wrap-around, focuses the active editor immediately, and updates the HUD window title (`📌 [HUD] TechPad — #INC-...`).

### Active Ticket & Cursor Placement Resolution Across Dual Panes (Reconnaissance Protocol)

In both single-window and side-by-side Split View modes, the **Active Ticket** (or Active Note) is deterministically governed by cursor placement and user focus across both panes:

#### 1. Reconnaissance Mechanics & Event Interception
- **Viewport & Mouse Event Filtering:**
  - `TechPadEditor` installs an event filter directly on its `viewport()` (`viewport().installEventFilter(self)`). Any `MouseButtonPress` or `FocusIn` event triggers immediate `self.setFocus()` and emits `editor_focused.emit(self.scratchpad_id)`.
  - In `TechPadEditor.mousePressEvent()` and `mouseReleaseEvent()`, `self.setFocus()` is invoked explicitly to ensure Qt's keyboard focus moves to the clicked editor immediately, even during text selection.
  - Every cursor move (`cursorPositionChanged`) and keystroke in either pane guarantees that the editor claims focus and signals `editor_focused`.
- **Tab Header & Switch Recognition:**
  - Clicking any tab header in the Split View side panel (`secondary_tab_widget.tabBar().tabBarClicked`) or main window (`tab_widget.tabBar().tabBarClicked`) executes `_on_tab_header_clicked()`, calling `editor.setFocus()` and `_on_editor_focused(editor.scratchpad_id)`.
  - Switching tabs via keyboard (`Ctrl+Tab`, `Ctrl+PageDown`, `Ctrl+1..9`) or code triggers `_on_secondary_tab_changed` / `_on_current_tab_changed`, transferring focus and synchronizing the active ticket.
  - Creating a new tab in either pane (`create_new_tab` or `_create_new_secondary_tab`) immediately focuses and activates the newly created ticket.

#### 2. Deterministic Focus Resolution (`_get_active_editor()`)
Because toolbar buttons (`QToolButton`) use `Qt.NoFocus` to prevent stealing keyboard focus during toolbar interactions, clicking toolbar buttons (such as `Copy Note` or `Export Note`) preserves the existing focus state. `TechPadMainWindow._get_active_editor()` resolves the active editor using the following tiered priority:
1. **Direct Keyboard Focus:** Checks `QApplication.focusWidget()`. If a `TechPadEditor` (or its viewport) has keyboard focus, it is returned and updates `_logical_active_scratchpad_id`.
2. **Visible Pane Focus:** Checks whether the current editor in `secondary_tab_widget` (if visible / not hidden) or `tab_widget` has focus.
3. **Tracked Logical Active ID:** Evaluates `_logical_active_scratchpad_id`. If it belongs to an open tab in either pane whose container is not hidden (`not tw.isHidden()`), that editor is returned.
4. **Toolbar Current Editor:** Checks `self.toolbar._current_editor` if its containing tab widget is visible.
5. **Default Fallback:** Falls back to the primary pane's current editor (`prim_ed or sec_ed`).

#### 3. Unified State Synchronization
When focus shifts between the Split View side panel and the main window:
- **Status Bar:** Bottom bar reflects active ticket metadata: `Active Ticket: #<num> | Client: ... | Subject: ...`.
- **Toolbar Ribbon:** Top bar formatting tools, color swatches, font size dropdown, and checklist indicators re-bind to the active editor.
- **Troubleshooting Stopwatch:** Time tracking automatically updates and logs against the active ticket.
- **Copy Note & Markdown Export:** `📋 Copy Note` (`Ctrl+Shift+C`) and `📤 Copy Clean Note for Ticket Tool` (`Ctrl+Alt+N`) operate strictly on the active ticket.
- **Plain-Text & Active-Only Multi-Pane Exports:** `💾 Export Note (T-Notes Folder)` (`Ctrl+Alt+E`) writes the unformatted plain text of the active ticket into the daily timestamped directory; `📁 Export Active Notes (2 Pane Folders)...` (`1_Active_Pane` / `2_Split_Pane`) and `📂 Export All Active Tickets (Both Panes)...` export open active tabs cleanly while excluding archived History tickets.
- **Compact Bottom-Left Controls:** The status bar displays compact emoji-only buttons (`📌`, `🪟`/`📝`, `◫`/`▭`, `🕰️`) with descriptive shortcut tooltips so they never overlap even at `440px` Mini-HUD width.

### Browser-Style Keyboard Shortcuts

All tab shortcuts are intercepted centrally at the `QApplication` level via `TechPadMainWindow.eventFilter()`. This prevents focused widgets (such as `TechPadEditor` or `TechPadTabBar`) from swallowing navigation events and ensures reliable operation on physical Windows keyboards where hardware drivers attach `Qt.KeypadModifier` to extended navigation keys (`PageDown`/`PageUp`).

| Shortcut | Action | Description |
| :--- | :--- | :--- |
| `Ctrl+T` | New Tab | Opens a fresh ticket scratchpad. |
| `Ctrl+W` / `Ctrl+F4` | Close / Archive Tab | Closes active tab (prompts or directly archives based on preferences). |
| `Ctrl+Tab` / `Ctrl+PageDown` | Next Tab | Cycles focus to the adjacent tab on the right. |
| `Ctrl+Shift+Tab` / `Ctrl+PageUp` | Previous Tab | Cycles focus to the adjacent tab on the left. |
| `Ctrl+Shift+PageDown` | Slide Tab Right | Moves/slides the active tab one position to the right. |
| `Ctrl+Shift+PageUp` | Slide Tab Left | Moves/slides the active tab one position to the left. |
| `Ctrl+1` .. `Ctrl+8` | Select Tab 1–8 | Directly jumps to tab indices 1 through 8. |
| `Ctrl+9` | Select Last Tab | Jumps directly to the last open tab. |
| `Ctrl+Shift+T` | Re-open Closed Tab | Restores the most recently archived ticket from the History Drawer. |

#### Architectural Note on Modifier Handling:
Standard `QShortcut` registrations fail on Windows when keys emit `Qt.KeypadModifier` alongside `Qt.ControlModifier` and `Qt.ShiftModifier`. The application event filter uses bitwise checking:
```python
mods = event.modifiers()
has_ctrl = bool(mods & Qt.ControlModifier)
has_shift = bool(mods & Qt.ShiftModifier)
```
This isolates the key logic from hardware driver flags, guaranteeing that `Ctrl+Shift+PageUp` and `Ctrl+Shift+PageDown` slide tabs regardless of keyboard manufacturer or focus state. Immediately following each tab slide or selection change, focus is automatically returned to the active `TechPadEditor`.

---

## 3. Right-Click Context Menu & Tab Operations

Right-clicking any tab header (or empty space on the tab bar) triggers `TechPadTabBar.contextMenuEvent()`, surfacing a technician-focused context menu:

| Context Action | Icon / Label | Behavior |
| :--- | :--- | :--- |
| **Rename / Edit Metadata** | `✏️ Rename Ticket #<id>...` | Opens the `EditTicketDialog` modal to update ticket number, client, and summary. |
| **Duplicate Note** | `📋 Duplicate Ticket Note` | Clones the note body, ticket metadata, and all embedded screenshot BLOBs into a fresh tab (`<ticket>-COPY`). |
| **Copy for PSA** | `📤 Copy Note for Ticket Tool` | Exports clean Markdown/plain-text stripped of HTML directly to the clipboard. |
| **Split View / Move** | `◫ Open in Side-by-Side Split (Alt+Z)` / `◫ Move to Right/Left Pane` | Toggles dual side-by-side editing panes or transfers tabs between primary and secondary panes. |
| **Archive Ticket** | `📦 Archive to History` | Flushes pending edits and archives the ticket directly into the History Drawer. |
| **Close Tab** | `✕ Close Tab` | Prompts to archive or permanently delete the tab. |
| **Close Other Tabs** | `Close Other Tabs` | Archives all other tabs, keeping only the targeted tab open. |
| **New Ticket Tab** | `➕ New Ticket Tab (Ctrl+T)` | Instantiates a fresh ticket scratchpad. |

> **Detached Window Parity (`DetachedTicketWindow`):** Right-clicking any detached tab exposes matching `Rename`, `Duplicate Ticket Note` (cloning ticket metadata and embedded image BLOBs directly into the same detached pane via `TicketPlacementManager`), `Copy Formatted Note`, `Copy Clean Note`, `Move to Split Pane (Left)` / `Move to Right Pane` (or `Open in Split Sidebar (Alt+Z)` when only one tab is open in `Detached Left`), `Open in GuideIT`, `Dock Back to Main T-Notes`, and `Archive to History`. Window-scoped `Alt+F8`, `Ctrl+,`, and `Ctrl+K` match `TechPadMainWindow` with zero ambiguous shortcut collisions (`workspace_shortcut` uses `Qt.WindowShortcut` on both windows).

---

## 4. Tab Operations & State Transitions

### 4.1 Creation (`Ctrl+T` or `+`)
1. User clicks `+`, presses `Ctrl+T`, or selects `New Ticket Tab` from the tab context menu.
2. `ScratchpadService.create_ticket()` generates a new ticket record with a default identifier (e.g. `T-102`).
3. A new `TechPadEditor` is instantiated, bound to the `scratchpad_id`, and added to `TechPadTabWidget`.
4. The newly created tab receives immediate focus.

### 4.2 Renaming & Searchable Company Assignment (Double-Click or Right-Click Context Menu)
1. Double-clicking any tab header (in Main or Detached windows) or selecting **✏️ Rename Ticket** from the right-click menu opens `EditTicketDialog`.
2. The dialog loads the current Ticket Number, Client / Company (via an editable `QComboBox` backed by `CompanyService` and a `Qt.MatchContains` case-insensitive `QCompleter`), and Subject / Summary. Legacy free-text client names remain preserved cleanly.
3. Clicking the compact `+` button next to the Company dropdown opens `QuickAddCompanyDialog` (with required Name plus optional Shortcode, Language, Primary Domain, Tenant ID, Contact Email, and Notes) to create a company inline via `CompanyService.create_company(...)`, reloads and auto-selects the new company, and notifies the M365 Launcher and Company Directory.
4. **`🏷️ Suggest from Note` (`ticket_suggest_metadata`, Main & Detached 1:1 Parity):** Reads the ticket note via `OllamaActionWorker` (`qwen3.5:4b`, `num_ctx=16384`, `temperature=0.0`, `think=False`) against `CompanyService.list_companies()`, surfaces a non-destructive Suggestion Strip with canonical company matching (rejecting hallucinated companies not in the directory) and an opt-in checkbox (`Insert [<pill>] triage badge into note on Save` using single-step `Ctrl+Z` undo via `TechPadEditor.insert_triage_badge()`). Nothing modifies ticket fields or note HTML until **Apply Suggestion** and **Save Details** are clicked.
5. A live preview demonstrates the formatted tab header as the technician types.
6. On `Save Details`, `ScratchpadService.update_metadata()` updates SQLite and immediately updates the tab header text, tooltip, and bottom `Active Ticket:` readout in the originating window (`TechPadMainWindow` or `DetachedTicketWindow`).
7. **Multi-Role Contacts, Auto-Shown Escalation Strip & Live `⭐ VIP` Badges (1:1 Main & Detached Parity):**
   - `CompanyDirectoryPage` (`Overview` tab) renders deduplicated multi-role `company_contacts` cards (`Main Contact`, `Ticket Creator`, `Supervisor 1 (Tech)`, `Supervisor 2 (Permissions)`, `VIP ⭐`) hiding empty roles and empty fields completely, with inline `📋 Copy Email` and `⚡ M365` target handoff buttons visible only when an email is populated, plus `✏️` Edit and `🗑️` Delete.
   - `EditTicketDialog` provides compact per-ticket `Main Contact` and `Ticket Creator` pickers (with `Same as Main Contact` collapsible checkbox, one-off entry, and `➕ Save` to Company) and an auto-shown read-only Company Key Contacts strip (`Supervisor 1 (Tech)`, `Supervisor 2 (Permissions)`, `VIP ⭐`) that omits empty roles and empty fields.
   - Whenever `TicketContactsBundle.has_vip_requester` is `True`, a subtle gold **`⭐ VIP`** pill renders on the ticket tab label/tooltip, bottom status bar (`lbl_vip_badge`), and `ActiveTicketSidebar` header in both `TechPadMainWindow` and `DetachedTicketWindow`, clearing immediately when changed to a non-VIP.
   - `SummaryFormatterDialog` (`Ctrl+Alt+M`) pre-fills editable `To:` and `CC:` `mailto:` fields from `resolve_summary_mailto_recipients(bundle)`.

### 4.2b Company Directory Page (`🏢`) & M365 Active-Ticket Auto-Preselect
- **Bottom-Left `🏢` Button (`Company Directory`):** Placed immediately to the right of `🕰️` in both `TechPadMainWindow` (`📌`, `◫`, `🪟`, `🕰️`, `🏢`, `↗`) and `DetachedTicketWindow` (`📌`, `◫`, `🪟`, `🕰️`, `🏢`, `↩`). Toggles the full-page Cyber Neon `CompanyDirectoryPage` (4-tab workspace: `Overview`, `Environment`, `Notes`, and `Tickets` grouped into Active Tabs and Archived History, with `All` / `⭐ VIP` / `☁️ M365 Linked` filter chips, right-click row context menu, collapsible list below `750 px`, direct `Open M365 ⚡` launch, safe delete without removing tickets, and double-click navigation to Active Tabs or Archived History restore/split-view), restoring `editor.sync_document_width()` on return.
- **Dry-Run MSP CSV Bulk Import (`📥 Import CSV`) & Portable CSV Backup (`📤 Export CSV`):**
  - `📥 Import CSV` opens `CompanyCsvImportDialog` (`src/ui/dialogs/company_csv_import_dialog.py`) backed by the pure-Python `src/core/company_csv_importer.py` parser/planner. Automatically decodes `utf-8-sig` and Quebec French `cp1252` exports, sniffs `,` vs `;` delimiters, auto-maps CIPP / NinjaRMM / HaloPSA / T-Notes headers, automatically excludes secret-like columns (`password`, `passwd`, `secret`, `token`, `api_key`, `mfa`, `seed`, `credential`, `private_key`) with a visible security notice, previews `+ Create` / `↻ Merge` / `⊘ Skip` actions under `merge_non_empty` (preserving existing non-empty `notes` and Environment metadata) or `skip_existing`, and commits via a single atomic `CompanyService.apply_csv_import_plan(...)` -> `M365CompanyRepository.batch_upsert_msp_companies(...)` transaction that synchronizes `CompanyDirectoryPage`, `M365LauncherWidget`, and `EditTicketDialog` across Main and Detached windows.
  - `📤 Export CSV` opens a menu with **Export All Companies** and **Export Current Filtered View** (dynamically enabled when a search query or VIP/M365 filter chip is active), writing a UTF-8 BOM (`utf-8-sig`) Excel-safe CSV (`CANONICAL_EXPORT_COLUMNS`, zero secret columns) that round-trips cleanly back through `📥 Import CSV`.
- **M365 Launcher Auto-Preselect (`Alt+F8`):** Opening `M365LauncherWidget` in either window resolves the active ticket's `client_name` through `CompanyService.get_company_by_name(...)` and pre-selects that company in `CompanyContextPanel`. In Live mode, if a live PowerShell session is already connected to a different tenant, M365 Launcher keeps the existing connection intact, displays an amber tenant-mismatch warning banner (`"Switch context and reconnect before running live operations."`), and offers an explicit 1-click **Switch Context** button instead of silently disconnecting or running PowerShell.

### 4.3 Closing & Archiving (`Ctrl+W` or `✕`)
When a tab is closed:
1. Any unsaved debounced edits are flushed synchronously to SQLite.
2. A confirmation dialog presents three choices:
   - **Archive to History:** Sets `status = 'archived'` in `scratchpads`. The tab is removed from the active tab bar and immediately appears in the History Drawer.
   - **Delete Permanently:** Deletes the record from `scratchpads` (cascading all associated images) and removes the tab.
   - **Cancel:** Aborts closure and leaves the tab open.
3. If the user closes the final active tab, the application automatically generates a fresh scratchpad (`INC-1001`) so the technician is never left with an empty workspace.

### 4.4 Session Persistence on Reboot & Tab Layout Memorization
Tab layout and arrangement are continuously synchronized and reliably persisted:
1. **Immediate Tab Reordering Persistence:**
   - Moving tabs via drag-and-drop or browser shortcuts (`Ctrl+Shift+PageUp` / `Ctrl+Shift+PageDown`) immediately updates `tab_order` in `scratchpads` and commits the session layout.
   - Creating new tabs (`Ctrl+T`), duplicating tabs, or restoring archived tickets immediately synchronizes the new tab sequence.
2. **Normal Single-Pane Mode:**
   - The exact order of tickets on the tab bar is stored in `primary_scratchpad_ids` (and ordered by `tab_order` in `scratchpads`).
   - On reboot, tabs are reconstructed in the exact visual sequence, and the active tab selection is restored.
3. **Split View Mode:**
   - When Split View is active, the application persists:
     - `split_view_active = 1`: Indicates Split View was open.
     - `primary_scratchpad_ids`: Ordered array of ticket IDs residing in the primary (main/left) pane.
     - `secondary_scratchpad_ids`: Ordered array of ticket IDs residing in the secondary (split/right) pane.
     - `active_scratchpad_id`: Currently selected ticket in the primary pane (or overall active ticket).
     - `split_active_scratchpad_id`: Currently selected ticket in the secondary pane.
     - `split_sizes`: Exact horizontal splitter dimensions (e.g. `[420, 580]`).
   - On reboot, Split View automatically opens with the exact tickets in their respective panes, the exact tab orders within both panes, both tab selections, and the saved splitter proportions.
   - **Never-Drop Guarantee for Secondary Tabs:** Even if Split View was closed prior to exiting or if the window was minimized to the system tray during exit, `_restore_workspace()` always instantiates and populates `secondary_tab_widget` with all secondary tickets (`sec_tickets`). Secondary tickets are never discarded, evicted, or purged from SQLite session state.
   - **Safe Splitter Proportions:** Splitter dimensions are validated with `all(s >= 100 for s in split_sizes)` (and `s >= 50` on save). If a pane was collapsed to 0px (e.g. during workspace switching or single-pane HUD), the app safely resets to a 50/50 split rather than restoring an invisible 0-width pane.
   - **Focus-Targeted Tab Closure (`Ctrl+W` / `Ctrl+F4`):** Tab closure commands automatically resolve focus via `_get_active_editor()` to target the tab in whichever pane currently has keyboard focus, preventing accidental closure of tickets in the inactive pane.
   - **History & Search Restore to Hidden Secondary Pane:** Restoring a ticket that currently resides inside a hidden `secondary_tab_widget` automatically reopens Split View (`open_split_view()`) so the ticket is immediately visible and focused.
   - **Multi-Ticket Secondary Restore:** Restoring an archived ticket to Split View when tickets are already open in the secondary pane appends the restored ticket to the secondary pane.

---

## 5. Side-by-Side Split View (`Alt+Z` or Ribbon `◫`)

### 5.1 Architecture & Pane Division
T-Notes supports dual concurrent ticket editing via a horizontal `QSplitter` containing two independent `TechPadTabWidget` instances:
- **Split Sidebar Pane (Left):** Collapsible split view sidebar (`secondary_tab_widget`) that toggles on demand, outfitted with animated neon-aurora vertical & horizontal scrollbars (`NeonAnimatedScrollBar` in `src/ui/components/neon_scrollbar.py`) across split editors, picker lists, and history panels (smooth hover/press thickness & glow animation plus active-scroll shimmer that stops cleanly when idle or hidden for ~0% idle CPU; horizontal scrolling enabled for long titles/badges).
- **Main Window Pane (Right):** Houses main ticket tabs (`tab_widget`) and expands to full 100% width when the Split sidebar is closed.
- **Draggable Handle (6px):** 6-pixel wide splitter divider (`#2d2d2d`, highlighting to `#007acc` on hover) allowing fluid 30/70, 50/50, or custom spatial partitioning. `setChildrenCollapsible(False)` prevents either pane from accidentally vanishing when dragged.

### 5.2 Opening & Tab Migration
- **Triggered via `Alt+Z`, Ribbon `◫`, Status Bar `◫ Split`, or Tab/History Context Menus.**
- When opened:
  - If the Split sidebar already contains tickets, it simply opens and displays those exact tickets in their preserved tab order.
  - If the Split sidebar is empty and 2+ tabs are open in the main window, an adjacent tab moves into the Split sidebar.
  - If only 1 tab is open, a new ticket scratchpad is created in the Split sidebar.
  - If opened from the History Drawer (*"◫ Open in Side-by-Side Split"*), the archived ticket is restored directly into the Split sidebar without displacing active tabs.
- Technicians can freely migrate tickets between panes using the right-click context menu (*"◫ Move to Split Sidebar (Left Pane)"* / *"◫ Move to Main Window (Right Pane)"*) or natural drag-and-drop.

### 5.3 Focus-Aware Routing
- Clicking inside either editor immediately routes:
  1. **Toolbar Actions:** Bold, Italic, Code block, Checklists, Badges format the focused editor.
  2. **Billing Stopwatch:** Automatically synchronizes to track troubleshooting time for the focused ticket.
  3. **Status Bar Metadata:** Displays active ticket number, client, and subject for the focused editor.

### 5.4 Closing & Tab Preservation
- Closing the Split sidebar via `Alt+Z`, Ribbon `◫`, or status bar `◫ Split`:
  1. Flushes all debounced auto-saves synchronously.
  2. Hides the secondary Split sidebar (`secondary_tab_widget.hide()`) and expands the main window to 100% width.
  3. **Preserves Tab Placement:** Secondary tabs are NOT merged or evicted into the main window tab bar. They remain securely in the Split sidebar so that when the Split sidebar is reopened, all ticket tabs are restored in their exact placement and order.

### 5.5 Cross-Pane Tab Drag-and-Drop
Technicians can seamlessly migrate tickets between split view panes using natural drag-and-drop:
1. **Click and Drag:** Left-clicking and holding any tab header in either pane initiates tab movement with the floating `TabDragPreview` animation following the cursor.
2. **Vertical Drag-Out Detachment:** Pulling the tab down out of the tab bar into the editor area triggers cross-pane detachment (`_is_dragging_out = True`), transforming the cursor to `Qt.DragMoveCursor` while the floating drag ghost tracks the cursor across panes.
3. **Cross-Pane Target Auto-Scrolling:** While hovering a detached tab over the destination pane's tab bar, the destination tab bar dynamically auto-scrolls when nearing its left or right edges (`_handle_tab_cross_drag_move`). This allows technicians to move tickets to any position across overflowing tab strips in both panes.
4. **Drop and Insert:** Releasing the tab over the opposite pane transfers the ticket instantly using deterministic global coordinate bounds:
   - **Target Tab Bar:** Dropping on the opposite tab bar computes the exact insertion index (`target_index`) based on drop coordinates, placing the ticket between existing tabs, at index 0, or at the end.
   - **Editor Area:** Dropping anywhere over the opposite note editor body appends the ticket as the active tab.
5. **Opening Split View via Drag:** Dragging a tab from the primary pane into the workspace splitter area when Split View is closed automatically triggers Split View mode and places the dragged ticket in the secondary pane.
6. **State Preservation:** Transferring tabs preserves all embedded image BLOBs, checklist progress badges, ticket color identity, and active billing stopwatch seconds.



## Failed close and Quit recovery

All window-close and explicit/tray Quit requests pass through `closeEvent` before
teardown. Dirty snapshots save even with inactive timers; an unavailable dirty
editor blocks completion. Save or session-persistence failure cancels shutdown,
restores Notes visibly, requests focus and retains the F8/tray controls. Ctrl+S
retries without another edit. F8 unregistration, tray hiding and QApplication quit
follow accepted shutdown only. Ordinary successful close-to-tray retains the
existing background behavior. Synthetic tests cover visible/hidden failures and
retry; physical desktop acceptance is separate.

### Tab hover / click glow

Ticket tabs in both panes glow with a colorful, slowly hue-cycling neon halo on mouse hover and flare brighter while pressed (see `docs/architecture/system-overview.md` section 6.2). The effect is purely visual: it is suppressed during drag/reorder and never changes tab order, selection or persistence.

### Split sidebar slide transition

Opening or closing the Split sidebar (`Alt+Z`, ribbon `◫`, status bar, context menus) slides the pane in/out over ~220ms instead of snapping. On close the pane stays visible until the slide finishes, but `is_split_view_active` flips immediately and tabs are never moved. Compact single-pane mode and Mini-HUD switch instantly. See `docs/architecture/system-overview.md` section 7.

## 6. Lazy Tab Hydration & Zero-Data-Loss Stub Guard

On startup workspace restoration (`_restore_workspace()`), only the active tab in the primary pane (plus the active tab in the Split sidebar if Split View starts visible) eagerly parses HTML into its `QTextDocument`. All other inactive tabs initialize as lightweight stub editors (`_content_loaded = False`):
- **Transparent On-Demand Loading (`ensure_editor_loaded`):** Inactive stub tabs hydrate synchronously through `ScratchpadService` when clicked/switched to, moved between panes, opened in Split View or M365/History sidebars, searched via Find/Replace, copied/exported, or archived, with `_loading_content = True` preventing false dirty flags.
- **Hard Zero-Data-Loss Guard on Stubs:** `_save_session_state()` records all primary and secondary tab IDs in exact order regardless of hydration state. `_execute_save()` and `flush_all_saves()` skip any editor with `_content_loaded == False`, guaranteeing an unloaded stub never overwrites saved SQLite content.

### Single-Process Detached Ticket Window (`↗` / `Ctrl+Shift+N`)
- **Independent Top-Level Window (`DetachedTicketWindow`):** Instantiated in the same running process (`parent=None`, standard `Qt.Window` flags with frameless custom title bar and `WindowSystemMenuHint | WindowMinimizeButtonHint | WindowMaximizeButtonHint`—no `Qt.Tool` or `Qt.Popup`, no duplicate `F8` hotkey or tray icon) so Windows 11 Task View (`Win+Tab`) and the taskbar allow moving detached tickets independently across Virtual Desktops.
- **Full Dark Cyber Neon Aurora Parity:** Uses the exact `assets/styles/dark_theme.qss` theme, `AuroraGlassBackdrop`, `CustomTitleBar`, Row 1 formatting toolbar (`TechPadToolBar`), Row 2 workflow toolbar (with live per-ticket `TicketStopwatchWidget` synchronized with tab elapsed minutes, `Template`, `Copy Note`, opacity slider, `◫` Split, `📌` Mini-HUD, `🕰️` History Drawer, `⚙️` Settings, `🔍` Command Palette, `⚡` Quick-Tools, `🎭` Kaomoji), and bottom `QStatusBar` (`📌`, `🪟`, `◫`, `🕰️`, `↩` Dock Back, `● Saved`, telemetry pill, `💡 Related` pill, and `Active Ticket:` readout driven strictly by the detached window's focused ticket). Shared chrome helpers live in `src/ui/components/window_chrome.py`.
- **Neighbor-Anchored Return (`src/core/ticket_placement.py`):** `TicketPlacementManager` tracks single-owner 4-slot placement (`main_left`, `main_split`, `detached_left`, `detached_split`) and records `left_neighbor_id`, `right_neighbor_id`, and `origin_index` so docking a ticket back lands cleanly at its neighbor anchor (falling back safely to `main_left` if Split View was closed while detached, and clamping safely if neighbors closed).
- **Inline Left-Pane Split Picker (`◫` / `Ctrl+\` / `Alt+Z`):** Clicking `◫` in single-ticket mode inside `DetachedTicketWindow` opens `InlineTicketPickerPanel` **directly inside the left pane** (`left_pane_stack`) while the right pane stays live and editable. It displays all non-archived (`archived == 0`) tickets grouped via `build_four_pane_directory` across `Main Window — Left Pane`, `Main Window — Split Pane` (highlighting each active ticket), `Other Active Tickets`, and a non-duplicating `Already Open in Detached Window` section, with live filtering and `✕` Cancel. Selecting a ticket flushes pending saves, records `DetachmentOrigin`, moves the tab out of Main T-Notes (immediately updating Main's `Active Ticket:` bar and stopwatch), and replaces the picker inside `left_pane_stack` with `secondary_tab_widget` holding the live editor. Closing that tab (`✕`) or toggling `◫` docks the split ticket back and collapses the left pane cleanly.
- **Detached M365 Launcher (`🪟` / local `Alt+F8`) & History Search (`🕰️` / local `Ctrl+Shift+F`):** `DetachedTicketWindow` embeds its own `M365LauncherWidget` (bound strictly to the detached active ticket's document and coordinated across windows via `src/core/m365_execution_guard.py:M365ExecutionCoordinator`) and `HistorySearchPage` (routing restored tickets directly into the detached window with `origin_pane="main_left"` so closing later docks them cleanly back into Main T-Notes). Returning from either workspace calls `sync_document_width()` across all detached editors.
- **Zero-Data-Loss Close & Quit Behavior:** Closing a tab (`✕`) in either detached pane or closing `DetachedTicketWindow` (`✕`) never archives or deletes a ticket—it flushes stopwatch state, cancels/shuts down detached M365/History workers cleanly, switches back to Notes, flushes saves via `ScratchpadService`, and docks every ticket back to Main T-Notes. `quit_application()` and teardown `closeEvent()` dock all detached tickets back before persisting `app_session`.

---

## 7. Windows Autostart & Smart Restore Lifecycle
TechPad integrates with Windows startup to ensure technician notes and global hotkeys are immediately available upon workstation login:
- **Registry Management (`AutostartService`):**
  - Manages the user-level registry run key `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\TNotes`.
  - Configures `pythonw.exe <main_path> --tray` (GUI mode) so no command prompt or terminal window flashes during Windows boot.
  - Requires zero administrator or UAC elevation.
- **Smart Session State Recovery:**
  - `TechPadMainWindow` continuously records its presentation state (`"visible"` vs. `"tray"`) in the `app_settings` key-value table.
  - When Windows boots with `--tray`:
    - If `smart_restore_enabled` is active and the window was visible when the session ended, the main window is immediately restored to the desktop.
    - If the window was minimized or in the system tray, the app boots silently into the tray and presents a brief toast notification (*T-Notes is active in the background. Press F8 to open.*).
