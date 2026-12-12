# AGENTS.md — Development Rules & Operating Standards

## 1. Architectural Boundaries
- **Layer Separation:** 
  - `ui/` components must never execute raw SQL statements.
  - `ui/` communicates strictly with `services/`.
  - `services/` contains business logic, validation, debouncing, and compression workflows.
  - `repositories/` owns database queries and transactions.
- **SQLite Concurrency & Integrity:**
  - Always enable WAL mode (`PRAGMA journal_mode = WAL;`) and enforce foreign keys (`PRAGMA foreign_keys = ON;`).
  - Use atomic transactions (`with connection:`) for operations spanning multiple tables.

## 2. Editor & Media Guidelines
- **Image Pipeline:**
  - Never save uncompressed raw BMP/PNG screenshots to the database.
  - Convert all clipboard image captures and dropped files to JPEG with a quality factor of 82–85.
  - Store image data in the `scratchpad_images` table as a `BLOB`.
  - Embed images into `QTextDocument` via `document().addResource(QTextDocument.ImageResource, QUrl("image://local/..."), qimage)`.
- **Formatting Tools:**
  - Provide inline formatting via standard `QTextCursor` manipulations to avoid corrupting HTML state.
  - Code block formatting must apply a distinct monospace font family (`Consolas`, `Courier New`) and a container style.

## 3. Auto-Saving & Session State
- **Debounced Writes:**
  - Implement auto-saving using a 1500ms `QTimer` (`setSingleShot(True)`).
  - Every keystroke or content change restarts the timer; persistence triggers only after user typing pauses.
  - Force an immediate sync to SQLite on tab switch or window close (`closeEvent`).
- **Session State:**
  - Store active tab IDs, tab indices (`tab_order`), and `is_selected` state in the `app_session` table.
  - On launch, restore tabs in order and set `setCurrentIndex()` to the saved active tab.

## 4. UI/UX & Styling
- **Theme:** Consistent dark mode using clean QSS. Avoid high-contrast bright backgrounds.
- **Micro-Controls:** Use compact emoji and concise text labels for toolbars to conserve screen space.
- **Non-Blocking UI:** Heavy exports or complex searches over massive datasets must run off the main event loop or use lightweight chunking.

---

## 5. Documentation Synchronization & Routing Protocol (Mandatory for AI Agents)

To prevent architectural drift and knowledge rot, agents must update the corresponding domain documentation in `docs/` whenever implementing, refactoring, or extending code. Never confine architectural decisions, schema changes, or feature updates exclusively to pull request summaries or commit logs.

### Routing Table

| If You Modify or Touch... | You Must Update... |
| :--- | :--- |
| Database schemas, queries, or tables | `docs/database/schema.md` |
| FTS5 indexing, search triggers, or queries | `docs/database/fts-and-search.md` |
| Image capture, compression, or caching | `docs/architecture/image-pipeline.md` |
| Layer interactions, threading, or app bootstrap | `docs/architecture/system-overview.md` |
| Tab widget behavior, session save/restore | `docs/features/tab-lifecycle.md` |
| `QTextEdit`, key bindings, or formatting | `docs/features/editor-and-formatting.md` |
| History drawer, archiving, or restore actions | `docs/features/history-and-archive.md` |
| Fundamental patterns or library adoptions | Add an ADR in `docs/decisions/XXXX-<title>.md` |

### Rules for Documentation Maintenance
1. **Atomic Documentation Commits:** Any code change that alters component behavior must include the corresponding documentation adjustment within the same task.
2. **Contract Preservation:** Keep data contracts, URI schemes (`image://local/<uuid>`), and database schemas in sync across code and documentation.
3. **No Redundant Summaries:** Update the specific topic file directly; do not bloat the root `README.md` or `AGENTS.md` with operational details.

## 6. Mandatory M365 PowerShell Contract

Every future M365 PowerShell operation must use the official
[M365 contract](docs/contracts/m365/CONTRACT.md) and its complete local schema
package as the mandatory implementation reference. The required baseline is
`tnotes.m365 / 0.3.0`, with status `APPROVED — IMPLEMENTATION CONTRACT` and a
verifiable effective approval record. Read the [contract index](docs/contracts/m365/README.md)
for the applicable architecture, security requirements and validation instructions.

Before implementing or modifying an operation, verify the exact contract version,
source revision and hashes, callable ABI, manifest validity, host-owned authentication
boundary, execution trust requirements, permissions/RBAC, operation-specific tests
and independent approval requirements. Missing approval evidence or incompatible
versions/hashes block implementation; never silently substitute a planning draft
or treat a proposed contract as official. Existing proposed-version consumers need
explicit migration and compatibility tests.

Keep reusable operations independent of T-Notes GUI state, PySide6, SQLite and
ticket editors for eventual F7Hub reuse. Contract approval authorizes development
against the specification; live authentication, tenant execution, executable
registration and production integration require separate authorization and release
approval.

# Task: Add Mandatory Detached Window Feature Parity Rule to `AGENTS.md` and `GEMINI.md`

## 0. Mandatory Recon & Boundaries
Before editing, read `AGENTS.md` and `GEMINI.md` in full so you preserve all existing rules and avoid duplicating parent/global rules.

Strict scope:
- **Writable root:** `C:\Dev\T-Notes\` ONLY (`AGENTS.md` and `GEMINI.md` only—do NOT modify Python code, tests, `scripts/m365/`, `assets/m365/`, or `docs/contracts/m365/`).
- **Read-only boundary:** All sibling directories under `C:\Dev\` and live user data (`%APPDATA%\T-Notes\techpad.db`) are strictly read-only for both edits and shell commands.
- **Keep rules short, scannable, and verifiable:** Do not add generic coding platitudes or duplicate long paragraphs across both files. Put the canonical rule in `AGENTS.md` and add a concise matching pointer/check in `GEMINI.md`.

---

## 1. Update `AGENTS.md` (Canonical Parity Rule)
Add a concise **Detached Window Feature Parity** section (or integrate it directly into the Architecture & Coding Conventions section) containing these exact observable invariants:

```markdown
## Detached Window Feature Parity (Mandatory)

- **1:1 Implementation Rule:** Every UI control, toolbar/bottom-bar button, editor action, right-click context menu item, workspace page (History, M365 Launcher, Company Directory), dialog trigger, or local keyboard shortcut added or modified in `TechPadMainWindow` (`src/ui/main_window.py`) MUST also be implemented in `DetachedTicketWindow` (`src/ui/detached_window.py`) in the same pass. Prefer shared builder helpers and services over duplicated UI logic.
- **Visual Parity:** `DetachedTicketWindow` must use the same dark Cyber Neon Aurora theme, frameless custom title bar, Row 1 formatting toolbar, Row 2 secondary toolbar, and bottom status bar (same buttons in the same positions) as Main T-Notes.
- **Allowed Differences (Exhaustive):**
  1. Single-process top-level `QMainWindow(parent=None)` with standard window flags (never `Qt.Tool` or `Qt.Popup`) so Windows 11 `Win+Tab` can move it to Desktop 2.
  2. Main T-Notes exclusively owns the Win32 global `F8` hotkey and `QSystemTrayIcon` (never register duplicates in `DetachedTicketWindow`).
  3. Bottom-left `↗` (Detach) slot becomes `↩` (Dock Back) in `DetachedTicketWindow`.
  4. Clicking Split (`◫`) in single-ticket mode opens the inline left-pane active-ticket picker (no modal pop-up, excluding archived History tickets).
  5. Closing a tab (`X`) or closing `DetachedTicketWindow` (`X`) flushes dirty saves and docks tickets back via `TicketPlacementManager` (never archiving or deleting).
- **Layer & Test Gate:** Keep zero `sqlite3` imports and zero raw SQL in `src/ui/` and `src/core/`. Any PR/pass touching UI, shortcuts, toolbars, context menus, or workspace views must add or update `pytest` assertions verifying `DetachedTicketWindow` parity.