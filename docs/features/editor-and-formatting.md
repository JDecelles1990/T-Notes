# Rich-Text Editor & Technician Formatting Tools

## S001 workspace shortcut boundary

The S001 candidate suspends existing Notes QActions (including nested toolbar-menu
actions), Ctrl+S, Ctrl+F, Ctrl+H, Alt+H, Ctrl+comma and Alt+Z shortcuts while M365 is displayed.
Its application event filter bypasses ticket Ctrl+T/W/F4/Tab/PageUp/PageDown/number
handling there, preventing accidental edits, closing or reordering of hidden tabs.
Back restores exact prior enabled states, including previously disabled actions.
Notes shortcut behavior is unchanged. F8 remains global; Alt+T returns to Notes
before existing Mini-HUD behavior. Back and ticket-placeholder collapse controls
are keyboard-focusable; Space activates Back.

The original editor retains document, cursor/selection, undo and image resources.
The M365 page binds its Active Ticket sidebar directly to the focused note's document
using shared in-memory document architecture (`setDocument()`), providing full formatting,
stopwatch time tracking, image insertion, and rich note copying without architectural drift.

Alt+F8 is the window-scoped S001 workspace toggle. It remains enabled when
Notes-only shortcuts are suspended and works from editor, toolbar, Back or future
M365 form focus. Exactly one QShortcut owns it per window, with context set
explicitly to WindowShortcut and auto-repeat disabled (avoiding ambiguous shortcut
collisions between `TechPadMainWindow` and `DetachedTicketWindow`); eventFilter
does not also dispatch this combination. Both visible navigation buttons call the same shared guard.
Modal/shutdown/reentrant or hidden/minimized states suppress it. Plain F8 keeps
its existing window/global-hotkey behavior; Alt+T and Alt+Z retain their existing
HUD and Notes split-view rules. The button tooltips advertise Alt+F8. Window flag
transitions when toggling Mini-HUD trigger `_activate_and_focus()` to guarantee
native window activation and focused controls survive handle changes on Windows.

## 1. Overview
The note-taking canvas in T-Notes is built upon `TechPadEditor`, a customized `QTextEdit` component integrated with `TechPadToolBar`. It balances rich-text capabilities (bold, italics, colors, embedded images) with developer-grade controls (monospace CLI blocks, timestamping, triage badges, URL auto-detection, and clean markdown export).

---

## 2. Keyboard Shortcuts Reference

### Formatting & Editing Shortcuts
| Action | Shortcut | Description |
| :--- | :--- | :--- |
| **Find in Note** | `Ctrl+F` | Opens the floating in-editor search overlay bar. |
| **Replace in Note** | `Ctrl+H` | Opens the floating in-editor search and replace overlay bar. |
| **Bold** | `Ctrl+B` | Toggles bold font weight for selected text. |
| **Italic** | `Ctrl+I` | Toggles italic text style. |
| **Underline** | `Ctrl+U` | Toggles text underline. |
| **Monospace Code Block** | `Ctrl+Alt+C` | Formats selected text or inserts a dark monospace container block. |
| **Insert Rich Table** | `Ctrl+Alt+Shift+T` | Inserts a default `3 × 3` dark-themed data table with header row (`⊞` toolbar button opens an 8×8 grid picker). |
| **Table Cell Navigation / Auto-Row** | `Tab` / `Shift+Tab` | Moves between data-table cells; pressing `Tab` in the bottom-right cell appends a styled new row. |
| **Smart Select All (Box / Table)** | `Ctrl+A` | Inside Box (1×1 rounded callout, nested frame, or CLI code block): 1st press selects box text, 2nd press selects entire ticket (empty box or caret outside selects entire ticket immediately). Inside multi-cell data tables: 3-stage (`cell → table → ticket`). Full Main & Detached (single + Split View) parity via `src/core/smart_select.py`. |
| **Trigger Text Auto-Completion** | `Ctrl+Space` | Manually triggers Notepad++-style auto-completion at 1+ characters (including mid-word) without stealing editor focus. Auto-triggers at configured minimum length (default `3`). Full Main & Detached (single + Split View) parity. |
| **Duplicate Line(s)** | `Ctrl+D` | Duplicates the current line (or all lines spanned by selection) directly below in one `Ctrl+Z`-undoable step. |
| **Move Line(s) Up / Down** | `Ctrl+Shift+Up` / `Ctrl+Shift+Down` | Shifts the current line (or selected lines) up or down by one line while preserving caret/selection cleanly (skips rich images/tables safely). |
| **Toggle Split-View Diff (Compare)** | `Ctrl+Alt+Shift+D` | Shows/hides the compact Split-View Compare bar (`⇄`) with `+`/`-`/`~` counts, character-level inline diffs, `▲`/`▼` hunk navigation, and loop-guarded Sync Scroll (zero document mutation). |
| **Toggle Line Bookmark** | `Ctrl+F2` | Toggles a non-destructive bookmark on the current line (`QTextBlockUserData`, zero HTML/dirty mutation; survives edits and Detach/Dock). |
| **Next / Previous Bookmark** | `F2` / `Shift+F2` | Jumps between bookmarked lines with EOF/BOF wrap-around. |
| **Column Editor** | `Alt+C` | Opens the Column Editor dialog with prefix/suffix, block wrapper, sequential decimal/hex numbering, 5 MSP/PowerShell presets, and live preview. |
| **TTS Reader Word-Jump** | `Ctrl+Click` (while reader playing/paused) | Jumps ticket reader playback immediately to the clicked word while preserving `EN`/`FR` voice and speed (skips hyperlinks, `task://toggle` checklists, and embedded images). |
| **Plain-Text Paste (Bypass Tables)** | `Ctrl+Shift+V` | Pastes raw plain text directly, bypassing HTML/TSV/Markdown table conversion. |
| **Insert Checklist Item** | `Ctrl+Alt+L` | Inserts an interactive task checklist item (`[ ]`) at current line. |
| **Insert Colorized Kaomoji Line** | `Ctrl+Enter` | Inserts a curated UTF-8 multi-kaomoji divider line with per-character semantic or 3-stop neon gradient colors cleanly on its own paragraph (single `Ctrl+Z` undo, zero color bleed). |
| **Insert Single Random Kaomoji** | `Ctrl+Shift+Enter` | Inserts one random UTF-8 kaomoji inline at the cursor with reset body formatting. |
| **Word-Style Auto Horizontal Dividers** | `---`, `___`, `===`, `***` + `Enter` | Converts standalone 3+ character divider lines into thin, thick, double, or dotted full-width horizontal rules. |
| **Insert Timestamp** | `F5` | Injects current timestamp in format `[YYYY-MM-DD HH:MM:SS]`. |
| **Translate Selection (FR → EN)** | `Ctrl+Alt+T` | Translates highlighted French text via context-aware local Ollama (`qwen3.5:4b`) or offline Argos fallback (`Shift+Click` `🌐` appends `[EN]` below). |
| **Insert Image File** | `Ctrl+Alt+I` | Prompts file picker to insert screenshot or image. |
| **Ticket Skeletons** | `Ctrl+Alt+S` | Opens template skeleton menu. |
| **Copy for PSA Note** | `Ctrl+Alt+N` | Exports clean Markdown/plain-text stripped of HTML to clipboard. |
| **Export Note to File** | `Ctrl+Alt+E` | Exports clean plain-text active ticket note to daily folder in `T-Notes\`. |
| **Text Color** | `Ctrl+Alt+X` | Opens color picker for selected text. |
| **Highlight Background** | `Ctrl+Alt+H` | Opens highlight color picker for text background. |
| **Badge: 🟢 PASS** | `Alt+1` | Injects inline green PASS tag. |
| **Badge: 🔴 FAIL** | `Alt+2` | Injects inline red FAIL tag. |
| **Badge: 🟡 WARN** | `Alt+3` | Injects inline amber WARN tag. |
| **Badge: ℹ️ INFO** | `Alt+4` | Injects inline blue INFO tag. |
| **Quick Command Palette** | `Ctrl+K` | Opens searchable command palette across tabs, archive, templates, badges, and M365. |
| **Tech Quick-Tools & Extractor** | `Ctrl+Alt+Q` | Extracts UPNs, GUIDs, IPs, tickets & URLs and generates temp passwords / UUIDs. |
| **Open Preferences** | `Ctrl+,` | Launches the Preferences / Settings modal dialog. |
| **Toggle Split View** | `Alt+Z` | Toggles side-by-side dual ticket editing panes (50/50 draggable split). |
| **Slide Tab Left / Right** | `Ctrl+Shift+PgUp` / `PgDown` | Reorders current tab horizontally while typing (modifier-masked). |
| **Switch Next / Prev Tab** | `Ctrl+PgUp` / `PgDown` | Cycles active tab while typing in the editor. |
| **Global Quick-Launch / Toggle** | `F8` | System-wide hotkey: pops TechPad to front from any application, or minimizes it if active. |

---

## 3. URL Auto-Detection & Browser Launching

`TechPadEditor` automatically detects and formats web addresses (`https://...`, `http://...`, `www....`):
- **Typing Auto-Link:** When typing a URL and pressing `Space` or `Enter`, `_auto_link_preceding_word()` inspects only the immediately preceding token in the edited block (never crossing `\u2029` paragraph breaks or modifying existing anchors) and formats `[tok_start, tok_end]` in-place via a separate `QTextCursor` (`beginEditBlock()`/`endEditBlock()` + `mergeCharFormat()`) guarded by `_is_formatting` and `QSignalBlocker`, preserving rapid-`Enter` caret stability.
- **Full-Width Layout & HTML Sanitization:** `TechPadEditor` enforces `QTextEdit.LineWrapMode.WidgetWidth` and re-synchronizes `document().setTextWidth(viewport().width())` via `sync_document_width()` (short-circuiting within `1.0 px` tolerance and skipping unloaded lazy stubs) on show, resize, focus, paste, and when returning from M365, History Search (`Active Ticket` shared-document sidebar), or Mini-HUD. `sanitize_layout_html()` strips narrow `width`, `max-width`, `min-width`, `margin-right`, large `padding-right`, single-column wrapper `<table>` constraints, and redundant attribute-less `<span>` wrappers on both `load_content()` and rich-HTML `insertFromMimeData()` while preserving `image://local/` `<img>` dimensions, `task://toggle` checkboxes, `https://` links, `100%`-width horizontal divider rules, `100%`-width rounded callout boxes (`#38bdf8` border / `#1e293b` background), and monospace code blocks.
- **Word-Style Selection Mini Formatting Bar & Rounded Box:** Highlighting text surfaces `SelectionMiniBar` (`src/ui/components/selection_mini_bar.py`) above the selection without stealing editor focus, offering quick `B`, `I`, `U`, text color, highlight color, and **Rounded Box** / **Remove Box** controls (`wrap_selection_in_rounded_box()` / `remove_rounded_box_from_selection_or_block()`, single-step undo), and auto-hiding cleanly on selection clear, `Esc`, scroll, or focus loss.
- **Curated Context-Aware Right-Click Menu (`create_custom_context_menu`):** Preserves standard editing actions, conditional `Reset Zoom`, image resize/annotate/copy/save actions, and adds context-sensitive task toggle (`task://`), link open/copy, Wrap/Remove Rounded Box, bilingual Ticket Reader actions (`🔊 Read Selected Text`, `▶ Resume Reading Ticket`, `🔊 Read Whole Ticket`), and curated `➕ Insert` (including Kaomoji & Horizontal Dividers), `🧰 Ticket & Tools`, and `📤 View & Export` submenus wiring only implemented actions.
- **Right-Click Ticket Reader, Live Word Highlighting & Floating Pill (`src/core/tts_reader_state.py`, `src/ui/components/tts_reader_controller.py`, `src/ui/components/floating_tts_pill.py`):** Non-destructive `QTextToSpeech` reader sharing one process-wide `TtsReaderCoordinator` across `TechPadMainWindow` and `DetachedTicketWindow` (single + Split View). Highlights the active playing word in neon cyan (`rgba(56, 249, 255, 0.30)`) and remembered paused word in soft violet (`rgba(168, 85, 247, 0.26)`) via merged `ExtraSelection`s alongside Find/Replace without mutating `QTextDocument` or undo history. Displays a compact bottom-right `FloatingTtsPill` (`▶`/`⏸`, progress `%`, speed `0.85x–1.5x`, `EN`/`FR` voice switcher auto-matched from Company Directory, and `⏹` Stop), supports `Ctrl+Click` word-jump while playing/paused (link/checklist/image safe), auto-pauses with exact per-tab position memory across tab switches and Detach (`↗`) / Dock Back (`↩`) handoffs, and falls back gracefully if `sayingWord` boundaries or an `EN`/`FR` voice pack are unavailable.
- **Drag-Selection & Hover Cursor Hygiene:** `mouseMoveEvent()` bypasses `anchorAt()` and image hit-testing while a mouse button is held (`event.buttons() != Qt.NoButton`) so drag-selecting across large 2,000+ line documents avoids repeated layout walks, and caches hover cursor/tooltip values to prevent redundant Qt redraws.

### 3.1 Text Auto-Completion (Notepad++ Style)
`TechPadEditor` integrates a non-focus-stealing, Cyber Neon frosted glass completion popup (`src/ui/components/autocomplete_popup.py`) backed by the pure-Python engine (`src/core/autocomplete_engine.py`) with 1:1 parity across `TechPadMainWindow` and `DetachedTicketWindow` (single and Split View):
- **Zero Focus Steal & Debounced Indexing:** The popup uses `Qt.ToolTip | FramelessWindowHint | WindowDoesNotAcceptFocus` + `WA_ShowWithoutActivating` + `NoFocus` so typing continues smoothly with zero dropped characters and zero `Win+Tab` clutter. Current-ticket word indexing is debounced at `80 ms`.
- **Accent-Safe Prefix Extraction & Bilingual IT Glossary:** Matches case- and accent-folded prefixes (`reinit` → `réinitialisation`, `boite` → `boîte aux lettres`), supports IT token characters (`-`, `_`, `.`, `@`) for hostnames, cmdlets, and UPNs, and recognizes optional leading `;` or `/` snippet triggers (`;mfa`, `/flush`).
- **5-Tier Priority Ranking:** Ranks suggestions strictly in order: **`User`** (Custom Dictionary & `trigger => expansion` snippets, supporting `\n` multi-line expansions) > **`Note`** (current ticket words) > **`Org`** (linked Company Directory name, domains, contacts & notes via `CompanyService`) > **`Tab`** (other open active ticket tabs) > **`IT`** (curated bilingual EN/FR IT & MSP glossary).
- **Conflict-Free Key Handling:** Press **`Ctrl+Space`** to trigger manually at `1+` characters. When visible, `Up`/`Down` navigate, `Esc` dismisses without closing parent windows, `Tab`/`Enter` accept (configurable in Preferences) inside a single `Ctrl+Z`-undoable edit block preserving existing `QTextCharFormat`, and `Ctrl+Enter` still inserts Kaomoji lines. When hidden, data-table `Tab`/`Shift+Tab`, `---`/`===`/`***` dividers, `[] ` checklists, and smart `Ctrl+A` behave untouched.
- **Preferences, Import/Export & Right-Click Add:** Configure triggers, sources, and the monospace Custom Dictionary editor (with live entry count and UTF-8 `Import .txt` / `Export .txt`) in **⚙️ T-Notes Preferences**. Highlighting valid text (`2–200` chars, no `=>`, stripped of `\ufffc`) surfaces **`➕ Add to Custom Dictionary`** (or disabled **`✓ In Custom Dictionary`**) in the right-click context menu with immediate live sync across both Main and Detached windows.

### 3.2 Line Numbers Gutter, Smart Occurrence Highlighting, Line Operations & Auto-Wrap
`TechPadEditor` provides Notepad++-style editing power tools (`src/core/editor_power_ops.py` & `src/ui/components/line_number_gutter.py`) with 1:1 parity across `TechPadMainWindow` and `DetachedTicketWindow` (single and Split View):
- **Left-Side Line Numbers Gutter (`LineNumberGutter`):** `QTextEdit`-compatible gutter computed from `documentLayout().blockBoundingRect()`, dynamically adjusting viewport left margins from 2 to 4+ digits (`Consolas`), supporting wrapped lines/images/`QTextTable`s, and click / `Shift+Click` line selection. Renders flowing animated iridescent gradient line numbers (and a luminous active-line pill/left bar with a subtle vertical prism separator) synchronized with `VisualEffectsConfig` (Dark & Light palettes, intensity/speed scales, static fallback in `Minimal / Classic`, and stopped cleanly when hidden/minimized/offscreen for 0% idle CPU). Both `LineNumberGutter` and `DocumentMapWidget` verify live `viewportMargins()` to prevent stale margin caches, and `TechPadEditor` clamps unintended Qt horizontal auto-scrolls caused by wide embedded images or tables (while preserving explicit `Ctrl+Shift+Wheel` horizontal scrolling) so ticket text never shifts behind the gutter. `DocumentMapWidget` maps actual `QTextDocumentLayout` coordinates (`blockBoundingRect`, wrapped `QTextLine`s, embedded image frames, CLI code blocks, dividers, and bookmarks) 1:1 with the viewport slider on both portrait and landscape monitors using a HiDPI offscreen `QPixmap` cache invalidated only on layout/content/bookmark/theme/resize changes.
- **Smart Occurrence Highlighting:** Debounced (`60 ms`) non-destructive `ExtraSelection` layer (merged underneath Find/Replace and TTS word highlights) matching repeated words, IPs, and UPNs with smart boundary checks (capped at `250` matches) without altering `QTextDocument` HTML or dirty state.
- **Line Operations (`Ctrl+D`, `Ctrl+Shift+Up/Down`, `📝 Line Operations`):** Duplicate lines, move lines up/down, sort (`A → Z` / `Z → A`), remove duplicates (order-preserving), remove empty lines, and trim trailing whitespace—all single-`Ctrl+Z` atomic and refusing destructive reorders when a range contains embedded `\ufffc` screenshots or `QTextTable`s.
- **Auto-Wrap Quotes & Brackets:** Typing `"`, `'`, `(`, `[`, `{`, or `` ` `` over an active selection wraps it cleanly inside one undo step while keeping the inner text selected.
- **Live Preferences Sync:** Toggle `Show Left-Side Line Numbers`, `Smart Occurrence Highlighting`, and `Auto-Wrap Selected Text with Quotes & Brackets` in **⚙️ T-Notes Preferences** (`editor_show_line_numbers`, `editor_smart_highlight_enabled`, `editor_auto_wrap_pairs_enabled`) to update Main and Detached windows immediately.

### 3.3 Regex Find/Replace, Extract Matching Lines & Split-View Diff (`Compare`)
- **Regex Find/Replace & Log Extraction (`src/core/regex_find_engine.py`, `src/ui/components/find_replace_bar.py`):**
  - Compact toggle chips beside the Find input: **`Aa`** (Match Case), **`W`** (Match Whole Word), and **`.*`** (Regular Expression with safe `re.MULTILINE` compilation, zero-length/`\ufffc` guards, non-blocking inline coral error state, and `2000+` truncation badge).
  - **`📋` Extract Matching Lines** menu copies matching lines, copies non-matching lines (Invert), copies with `L<n>:` prefixes, or extracts matching lines into a **new ticket tab** via `ScratchpadService` without altering the source ticket.
  - Supports regex backreferences (`\1`, `\g<1>`, `\n`, `\t`) with single-`Ctrl+Z` atomic **Replace All** and safe invalid-backreference handling.
- **Split-View Diff (`Compare`) (`src/core/split_diff_engine.py`, `src/ui/components/split_diff_bar.py`):**
  - Toggle via **`⇄`** in the top toolbar Row 2 (next to Split `◫`) or **`Ctrl+Alt+Shift+D`** across both `TechPadMainWindow` and `DetachedTicketWindow` (1:1 parity).
  - Renders non-destructive `ExtraSelection` line (`FullWidthSelection`) and character-level inline diffs (bottom layer beneath Smart Occurrence, Find/Replace, and TTS highlights) with zero HTML mutation or dirty state.
  - Displays `+N` / `-N` / `~N` or `✓ Identical` summary pills, `▲`/`▼` hunk navigation, `Space` (Ignore Whitespace), `Aa` (Ignore Case), loop-guarded `⇅ Sync` scroll, live `150 ms` debounced updates, and instant recomputation on tab swap or Detached split picker changes.

### 3.4 Line Bookmarks & Column Editor (`Alt+C`)
- **Non-Destructive Line Bookmarks (`src/core/bookmarks_and_column_ops.py`, `src/ui/components/line_number_gutter.py`):**
  - Stored on `QTextBlockUserData` inside the shared `QTextDocument` so inserting/deleting lines shifts bookmarks automatically, `toHtml()` / `isModified()` stay untouched, and bookmarks survive Detach (`↗`) / Dock Back (`↩`).
  - Displays a glowing diamond marker (`#F472B6` / `#38F9FF`) inside `LineNumberGutter` (collapsing to a slim `12 px` strip when line numbers are off and bookmarks exist; `0 px` when empty) and a subtle full-width line tint underneath Diff/Smart/Find/TTS highlights.
  - **`Ctrl+F2`** toggles, **`F2`** / **`Shift+F2`** jump with wrap-around, **`Ctrl+Click`** on the gutter toggles (plain click still selects line), and right-click **`🔖 Bookmarks`** provides Copy, Cut, Extract to New Tab (`Bookmarks: <ticket>`), Remove Bookmarked, Remove Unbookmarked (single-`Ctrl+Z`, preserving `\ufffc`/tables), and Clear All.
- **Column Editor (`Alt+C`, `src/ui/dialogs/column_editor_dialog.py`):**
  - Scope-aware modal targeting the multi-line selection or whole ticket (preserving `\ufffc` screenshot and `QTextTable` lines untouched) with live 10-line monospace preview and 5 one-click MSP/PowerShell presets: `PS '...' Array`, `PS "..." Array`, `CSV ,`, `- Bullets`, and `1. Steps`.
  - Accessible via **`Alt+C`**, right-click **`📝 Line Operations` → `Column Editor... (Alt+C)`**, and Command Palette (`Ctrl+K`) across both `TechPadMainWindow` and `DetachedTicketWindow`.

### 3.5 Offline Bilingual (EN/FR) Spell-Checker
`TechPadEditor` includes a non-destructive offline bilingual (English + French) spell-checker (`src/core/spellcheck_engine.py`, powered by `pyspellchecker` with graceful no-crash degradation when unavailable) with 1:1 parity across `TechPadMainWindow`, `DetachedTicketWindow` (single + Split View), and `ActiveTicketSidebar`:
- **Non-Destructive Wavy Red Underlines & Layer Order:** Renders `QTextCharFormat.UnderlineStyle.SpellCheckUnderline` (`#ff5370`) strictly via `ExtraSelection` without altering `QTextDocument` HTML, dirty `isModified()`, or undo history. Merges inside `_refresh_extra_selections()` in strict order: `Bookmarks → Split-View Diff → Spell-Check → Smart Occurrence → Find/Replace → TTS Active Word`.
- **Viewport-Windowed Performance & Code-Block Skipping:** Debounced at `400 ms` (stopped immediately when disabled or hidden for `0%` idle CPU), scans only visible viewport blocks plus `±25` buffer blocks, skips `1×1` CLI code blocks / `#252526` code containers / pure monospace `<pre>`/`<code>` lines (without skipping `task://toggle` checklist prose), and masks `\ufffc` embedded images 1-for-1 without skipping surrounding prose.
- **IT-Safe Skip Rules & French Elisions:** Automatically splits French elision prefixes (`l'`, `d'`, `n'`, `s'`, `j'`, `qu'`, `c'`, `jusqu'`, etc.) so `l'ordinater` flags only `ordinater`, and skips lines `> 500` chars, words `< 3` or `> 45` chars, URLs (`http://`, `https://`, `www.`), emails/UPNs, Windows/UNC/Unix paths & CLI switches, registry hives (`HKLM\...`), PowerShell `Verb-Noun` cmdlets, GUIDs, IPv4/IPv6/MAC addresses, hex literals (`0x...`), ticket IDs (`INC-1234`, `#456`), tokens containing digits (`Win11`, `M365`, `O365`, `SHA256`, `kb5034441`), `ALL_CAPS` acronyms (`MFA`, `GPO`, `DNS`, `DHCP`, `UPN`, `VLAN`, `BSOD`, `SSO`, `RMM`, `VIP`, `AD`), and `camelCase`/`PascalCase` identifiers (`OneDrive`, `SharePoint`, `BitLocker`, `PowerShell`, `FileVault`, `PySide6`).
- **Unified Whitelist (Zero Duplicate Dictionaries):** Reuses the existing Auto-Completion Custom Dictionary & snippet triggers (`SettingsService` `autocomplete_custom_dictionary`), language-aware partitions of the built-in EN/FR IT Glossary (`BILINGUAL_IT_GLOSSARY`), the active ticket's linked Company & Contact names (refreshed on metadata/company changes), and a process-wide in-memory session ignore set.
- **Right-Click Fixes (`IridescentGlassMenu`):** Right-clicking any active misspelled span prepends up to 5 ranked casing-matched suggestions (`✏️ <Suggestion>`, replacing only that exact span in one `Ctrl+Z`-undoable step while preserving character formatting) or disabled `(No spelling suggestions)`, plus **`➕ Add "<word>" to Custom Dictionary`** and **`🙈 Ignore "<word>" (Session)`** synced immediately across both Main and Detached windows.
- **Preferences & Live Sync:** Configured in **⚙️ T-Notes Preferences** under **Spell-Check (Text Correction)** (`editor_spellcheck_enabled`, default `True`; `editor_spellcheck_language`, default `"bilingual"` supporting `Bilingual (EN + FR)`, `English Only`, and `Français Only`), kept separate from the 10-toggle `NotepadPPFeaturesConfig` presets. Toggling OFF clears underlines, stops timers, and omits right-click spell-check items immediately without restarting.
- **Pasting Auto-Link & Link-Bleed Prevention:** Pasting plain URLs or rich HTML anchors (`<a href="https://...">`) styles them with neon-cyan (`#38bdf8`) + underline and immediately resets both `cursor.setCharFormat()` and `setCurrentCharFormat()` to a non-anchor format (`setAnchor(False)`, `setAnchorHref("")`, `setFontUnderline(False)`, cleared foreground). `keyPressEvent()` and `cursorPositionChanged` (`_is_at_anchor_right_boundary()`) also guard anchor boundaries so typing immediately after a link never bleeds anchor formatting into subsequent text.
- **Pointing Hand Cursor:** Hovering the mouse over any link changes the cursor to `Qt.PointingHandCursor` and displays a tooltip previewing the target URL.
- **Click to Launch vs. Drag-Select:** Single left-clicking an `https://` / `http://` anchor (`<= 6 px` movement) launches the URL via `QDesktopServices.openUrl()`, while dragging across a link preserves normal text selection without launching a browser; `task://toggle` anchors continue routing exclusively to interactive checklist toggling.

---

## 4. Two-Row Top Header Architecture & Micro-Controls

The top header is structured into two dedicated rows to prevent button truncation and completely eliminate the 3-dots (`...`) toolbar overflow menu on standard display resolutions:

### 4.1 Row 1: Note Formatting, Styling & Markup Ribbon
Dedicated strictly to rich-text authoring, colors, and content markup:
- **Text Styling:** Bold (`B`), Italic (`I`), Underline (`U`)
- **Colors:** Text Color picker (`🎨`), Text Highlight background picker (`🖍️`)
- **Developer Markup:** Monospace CLI container (`</>`), Rich Table 8×8 grid picker (`⊞` / `Ctrl+Alt+Shift+T`), Log Badges dropdown (`🏷️ Tag` for `PASS`, `FAIL`, `WARN`, `INFO`, `RESOLVED`, `BLOCKED`, `WAITING`, `P1`, `VIP`)
- **Checklists:** Dedicated Interactive Checkbox button (`☑ Checkbox` / `Ctrl+Alt+L`)
- **Injections & Translation:** Current timestamp injection (`🕒`), Screenshot/Image file insertion (`🖼️`), and FR-to-EN selection translator (`🌐` / `Ctrl+Alt+T`, supporting `Shift+Click` to append `[EN]` below).

### 4.2 Row 2: Ticket Workflow, Skeletons & Utilities Ribbon
Dedicated to ticket-level actions, troubleshooting duration, translucency, and preferences:
- **Ticket Stopwatch (`⏱️`):** Live Consolas monospace counter (`⏱️ HH:MM:SS`), crisp Unicode Play/Pause (`▶`/`⏸`), and Reset (`↺`).
- **Ticket Templates (`📋 Template`):** Structured Skeleton templates (Incident Triage, Quick Fix, Maintenance) plus customizable user templates via `🔳 Add a new template`.
- **Formatted Note Copy (`📋 Copy Note` / `Ctrl+Shift+C`):** Copies all text formatting (colors, bold, monospace code containers, checklist states) and embedded images (converted to Base64 data URIs) of the **Active Ticket note** (the pane/tab where the text cursor is currently placed, in either Split View side panel or main window) into the Windows Clipboard. Also provides dropdown actions for clean plain Markdown exports (`📤 Copy Clean Note for Ticket Tool` / `Ctrl+Alt+N`), direct plain-text file export (`💾 Export Note (T-Notes Folder)` / `Ctrl+Alt+E`), and launching the system default email client pre-addressed to your configured Default Email (`📧 Send Active Ticket to Default Email` / `Ctrl+Alt+M`).
- **Window Opacity Slider (`👁️ 100%`):** Translucency control from 60% to 100% located in the top custom title bar immediately to the left of the Minimize (`➖`) button across both `TechPadMainWindow` and `DetachedTicketWindow` (compacts automatically on narrow/Mini-HUD widths).
- **Split View (`◫` / `Alt+Z`) & Compare Split Panes (`⇄` / `Ctrl+Alt+Shift+D`):** Instant side-by-side dual ticket editing with draggable 6px divider and one-click live diff comparison.
- **History Drawer Toggle (`🕰️`):** Quick 1-click toggle for the History & Archival drawer.
- **Settings Gear (`⚙️`):** Launches the scrollable preferences modal (`SettingsDialog`) for defaults, delays, compression, and the **`Appearance & Visual Effects`** control center (theme switcher, quick presets, granular FX toggles, Intensity, Speed, and Kaomoji Line Colors). Changes apply live across both Main and Detached windows without restart.

### 4.2b Appearance, Light Mode (Prism Glass), and Visual Effects Controls
- **Dual Themes (`src/core/theme_tokens.py`, `src/ui/styles/theme_qss.py`):**
  - **🌙 Cyber Neon Aurora (Dark):** Default dark obsidian theme preserving `assets/styles/dark_theme.qss`, neon cyan/purple/pink prism stops, and existing dark Kaomoji and triage badge palettes verbatim.
  - **☀️ Prism Glass (Light):** High-contrast light canvas (`#EEF2F8`), frosted toolbar/title surfaces (`#E4EAF4`), crisp white paper editor (`#FFFFFF`), dark slate text (`#0F172A`), Vivid Violet (`#7C3AED`) and Sapphire Cyan (`#0284C7`) accents, jewel-toned prism caret/sparks/scrollbars (`LIGHT_IRIDESCENT_STOPS`), light-mode Kaomoji semantic/gradient palettes (`colorize_kaomoji_line(..., theme="light")`), and WCAG AA triage pill tints (`LIGHT_LOG_BADGES`).
- **Live Sync & Startup Restore:** Selecting a theme in `SettingsDialog` persists `theme_mode` via `SettingsService` and invokes `apply_theme_and_effects()` live across `TechPadMainWindow`, `DetachedTicketWindow`, Mini-HUD, Split View, History Search/Drawer, Company Directory, M365 Launcher, Quick-Tools, Summary Formatter, Command Palette, Screenshot OCR, AI Selection Preview, and Cyber Neon Studio without restart or mutating saved ticket HTML in SQLite. On launch, `src/main.py` applies the saved stylesheet before constructing `TechPadMainWindow` to avoid a dark-flash glitch.
- **Quick Presets & Granular Controls:** `✨ Full Prism`, `🌊 Calm (Screen-Share)`, and `⚡ Minimal / Classic` configure caret, typing sparks (auto-unchecked/disabled when caret is off), scrollbars, aurora borders/glow, image editor neon trails/ripples, glass context menus, Effect Intensity (`Subtle` / `Normal` / `Vivid`), Animation Speed (`Slow` / `Normal` / `Fast`), and Kaomoji Line Colors (`Semantic Per-Character` / `Random 3-Color Neon Gradient`).
- **Command Palette (`🔍` / `Ctrl+K`) & Tech Quick-Tools (`⚡` / `Ctrl+Alt+Q`):** Compact micro-controls opening the keyboard-first Command Palette and Smart Entity Extractor / Quick Generators dialog.
- **Colorized Kaomoji Line (`🎭` / `Ctrl+Enter`):** Compact toolbar button inserting an 8-kaomoji celebratory/divider line colored using the persisted `Kaomoji Line Colors` preference (`Semantic Per-Character` default or `Random 3-Color Neon Gradient`). `Shift+Click` on `🎭` inserts using the alternate color mode without altering the saved preference (`Ctrl+Shift+Enter` inserts a single random kaomoji). Also supports Word-style auto horizontal dividers when typing a standalone line of `---` (thin solid), `___` (thick solid), `===` (double), or `***` (dotted) followed by plain `Enter` (single `Ctrl+Z` reverts to raw characters). Pressing `Backspace` at column 0 below a divider, `Delete` at the end of the line above a divider, or `Backspace`/`Delete` directly on or across a divider (including reloaded HTML dividers and `<hr>` blocks) atomically removes the divider in one `Ctrl+Z`-undoable step without leaking divider formatting onto neighboring paragraphs.
- **Zero Whitespace & Responsive Overflow (`More ▾` & `⋯`):** Both rows feature balanced, compact grouping without artificial `QSizePolicy.Expanding` gaps. At default `1100 px` width all buttons remain flat; at narrower viewports, Row 1 collapses low-priority tools into `More ▾` (`< 775 px`, restoring at `>= 800 px`) and Row 2 dynamically folds overflowing tail tools (`🛡️`, `☑️`, `🎭`, `⚡`, `🔍`, `⚙️`) into the `⋯` (`btn_row2_more`) overflow menu so zero controls clip or overflow at `700 px`–`900 px` in both `TechPadMainWindow` and `DetachedTicketWindow`.
- **Auto-Pause on Lock or 5-Minute Inactivity:**
  - Uses Windows system APIs (`user32.dll:GetLastInputInfo` and `user32.dll:OpenInputDesktop`).
  - If the technician locks their screen (`Win + L`) or leaves the workstation idle for more than 5 minutes (300 seconds), the stopwatch automatically pauses to prevent accidental billing overages.
  - Clicking `▶️` or switching tabs clears the auto-pause state and resumes active tracking.

### 4.3 System Tray Lifecycle & F8 Global Hotkey
TechPad stays resident in the Windows system tray (`QSystemTrayIcon`) to ensure instantaneous access without cold reboots:
- **Minimize to Tray on Close:** Clicking `✕` closes the main window to the system tray rather than terminating the process. Unsaved note edits and active session states are synchronously flushed to SQLite before hiding. A toast notification confirms background execution.
- **System-Wide `F8` Hotkey:**
  - Registered via Win32 `RegisterHotKey` (`VK_F8 = 0x77`).
  - **When hidden, minimized, or inactive:** Pressing `F8` immediately restores the window (`SW_RESTORE`), brings it to the foreground (`SetForegroundWindow`), and sets keyboard focus directly to the active note editor.
  - **When active on the screen:** Pressing `F8` minimizes the window, allowing the technician to instantly return to their terminal, browser, or remote session.
- **Tray Context Menu:**
  - `Show / Hide TechPad (F8)`: Toggles window visibility.
  - `➕ New Ticket Tab (Ctrl+T)`: Unhides window and spawns a fresh ticket scratchpad.
  - `✕ Quit TechPad`: Performs complete teardown, unregisters global hotkeys, and cleanly terminates the process.

---

## 5. Technician Micro-Controls

### 5.1 Monospace Code Block (`</>`)
Inserts a container designed for CLI commands, event logs, and IP tables:
```html
<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;">
    <code># CLI / PowerShell Output</code>
</div>
```

### 5.1b Rich Tables & Two-Way Copy/Paste (`⊞` / `Ctrl+Alt+Shift+T`)
`TechPadEditor` supports Cyber Neon Aurora data tables with full parity across Main T-Notes and `DetachedTicketWindow` (single and Split View):
- **Insertion:** Click **`⊞`** on Row 1 to open the frameless **8×8 `TableGridPickerPopup`** (with live dimension label and default-checked **Header Row** toggle), or press **`Ctrl+Alt+Shift+T`** to insert a default `3 × 3` table atomically in one `Ctrl+Z`-undoable step with a guaranteed editable paragraph below.
- **Navigation & Editing:** `Tab` advances cell-by-cell and appends a styled row from the bottom-right cell; `Shift+Tab` moves backward (stopping at `(0, 0)`); `Enter` inserts a break inside the cell. Right-clicking inside a data table opens the **`⊞ Table`** submenu (`Insert Row Above/Below`, `Insert Column Left/Right`, `Delete Row/Column`, `Delete Table`, `Copy Table (Excel / Word)`, `Copy Table as Markdown`).
- **Smart `Ctrl+A`:** 2-stage inside boxes (`1×1` rounded callout boxes, nested `QTextFrame` boxes, and `#252526` CLI code blocks: 1st press selects box text, 2nd press selects entire ticket; empty boxes or carets outside select the entire ticket immediately via `src/core/smart_select.py`), and 3-stage inside multi-cell data tables (`active cell → entire table → entire ticket`). Full parity across Main and Detached windows (single + Split View) and `ActiveTicketSidebar`.
- **Two-Way Clipboard Interop (`src/core/table_clipboard.py`):** Inbound pastes sanitize Excel/Word/Outlook `CF_HTML` tables (stripping `mso-*` styles, white backgrounds, and black text while preserving `<b>`, `<i>`, `<u>`, `<code>`, `<br>`, and safe `http(s)://` links) and parse TSV or Markdown pipe tables (`Ctrl+Shift+V` pastes raw plain text). Outbound copies of selected tables emit light-mode-safe HTML (`#FFFFFF` / `#F1F5F9` / `#1E293B`) plus true `\t`-delimited TSV text (or GFM Markdown from the context menu).

### 5.2 Log Triage Color Badges
One-click badges highlight critical event states inline:
- `🟢 PASS`: Green background (`#1b4d24`), text (`#4ade80`), border (`#22c55e`).
- `🔴 FAIL`: Red background (`#521616`), text (`#f87171`), border (`#ef4444`).
- `🟡 WARN`: Amber background (`#543810`), text (`#facc15`), border (`#eab308`).
- `ℹ️ INFO`: Blue background (`#1e3a5f`), text (`#60a5fa`), border (`#3b82f6`).

### 5.3 Structured Ticket Skeletons (`📋`), Inline Edit & Hover Thumbnail Preview
A shared `TemplateMenu` (`src/ui/components/template_menu.py`) across `TechPadMainWindow`, `DetachedTicketWindow`, and all `ActiveTicketSidebar` workspaces (M365, History, Company Directory) provides instant structured outlines, inline editing, live hover previews, and full custom template lifecycle controls:
- **3 Editable Built-In Templates:** `Standard Incident Triage`, `Quick Triage / Quick Fix`, and `Maintenance & Change Plan`. Edits are stored in `builtin_template_overrides` so factory defaults remain intact and `custom_templates` stays strictly user-defined.
- **Inline Edit Button (`✏️`):** Every built-in and custom template row displays a compact `✏️` edit button beside its name. Clicking the row name inserts the template at the active cursor position (`&` characters like `"Maintenance & Change Plan"` are escaped in button labels); clicking `✏️` opens `AddTemplateDialog` directly on that template without inserting it.
- **Live Hover Thumbnail Preview (`TemplatePreviewPopup`):** Hovering or keyboard-navigating any template row opens a translucent, non-activating Cyber Neon Aurora / Prism Glass preview card beside the dropdown showing the template title, origin pill (`Built-in`, `Built-in • Edited`, or `Custom`), a miniature rendered HiDPI thumbnail of the rich HTML (including embedded Base64 images and bottom fade when clipped), and action hint (`Click to insert  •  ✏️ to edit`). Hiding or closing the menu dismisses the preview immediately.
- **Built-In Reset & Custom Template Management (`🔳 Add a new template`):** Launching `AddTemplateDialog` supports creating, modifying, and deleting custom templates plus editing any of the 3 built-in templates:
  - **Template Selector & Mode Switcher:** Top row dropdown lists `➕ [Create New Template]`, custom templates (`📋 <title>`), and the 3 built-in templates (`📌 <title>` / `📌 <title> (Edited)`). Clicking `➕ New Template` resets back to create mode.
  - **Mode Badge Indicator:** Shows `Mode: Create New` (blue), `Mode: Modify (#<id>)` (emerald), `Mode: Built-In` (cyan), or `Mode: Built-In (Edited)` (amber).
  - **Modify & Reset Built-In Templates:** Built-in edit mode hides `🗑️ Delete Template` and reveals `↺ Reset to Default`, which prompts for confirmation and removes the row from `builtin_template_overrides` to restore the original default title and content.
  - **Embedded Image Round-Trip:** `TemplateEditor.load_template_html()` unpacks Base64 data URIs into local document resources when loading existing templates so screenshots display accurately and round-trip cleanly on save.
  - **Cross-Window Synchronization:** Saving, editing, resetting, or deleting any template immediately refreshes menus in `TechPadMainWindow`, `DetachedTicketWindow`, and all active workspace sidebars (M365, History, Company Directory), plus the Command Palette (`Ctrl+K`).
  - **Vibrant Glowing Button Animations:** All interactive dialog buttons are wrapped with `apply_glow_to_buttons` to match the active theme.

### 5.4 "Copy Note" Dual Workflows (`📋` / `📤`)
The ribbon toolbar provides a dual-action popup button (`QToolButton.MenuButtonPopup`):
- **Click Button Directly or `Ctrl+Shift+C`:** Copies the entire active note with **Rich Text & Images** (see Section 8). Full HTML formatting, colors, bold/italics, code blocks, and embedded Base64 images are copied for pasting into Microsoft Word, Outlook, Teams, Slack, and Google Docs.
- **Dropdown Menu or `Ctrl+Alt+N` ("Copy Clean Note for Ticket Tool"):** Invokes `ScratchpadService.export_as_plain_ticket_note()`:
  1. Generates a clean ticket header (`=== TICKET: INC-4092 ===`).
  2. Converts HTML headings (`<h3>`) into Markdown headers (`###`).
  3. Formats bullet points (`• `) and bold items (`**...**`).
  4. Converts monospace blocks into markdown fences (```...```).
  5. Replaces internal image URIs with clean placeholders (`[Screenshot: <uuid>.jpg]`).
  6. Converts interactive task anchors (`task://toggle`) into standard Markdown checkboxes (`- [ ] ` and `- [x] `).
  7. Strips all remaining tags and copies clean plain text to the clipboard with status bar confirmation.

### 5.5 Active Ticket Plain-Text File Export (`💾 Export Note` / `Ctrl+Alt+E`)
The `Copy Note` dropdown menu features `💾 Export Note (T-Notes Folder)` (shortcut `Ctrl+Alt+E`), which exports the active ticket unformatted plain-text note directly into the project repository folder:
- **Active Ticket Reconnaissance & Split View Scope:** Automatically resolves whichever ticket editor currently holds cursor placement or focus, across the primary tab editor, secondary Split View sidebar pane, or M365 Launcher right sidebar. When typing or clicking in a Split View side-panel ticket tab, the application immediately recognizes that tab as the Active Ticket, ensuring `Export Note` writes the Split panel note rather than defaulting to the main window's tab.
- **Pure Plain Text:** Strips all HTML markup, formatting tags, image binaries, and embedded image placeholders (`\uFFFC`).
- **Save Location:** Saved into a daily subfolder inside `C:\Dev\T-Notes\T-Notes\`:
  `C:\Dev\T-Notes\T-Notes\<YYYY-MM-DD>\` (e.g. `C:\Dev\T-Notes\T-Notes\2026-11-04\`). The subfolder is automatically created if it does not exist.
- **Filename Assembly:** Built by sanitizing components and joining them with underscores:
  - If client name is present: `{ticket_name}_{client_name}_{YYYY-MM-DD_HHh}.txt` (e.g. `INC-2020_Wayne_Enterprises_2026-11-04_14h.txt`).
  - If client name is absent: `{ticket_name}_{YYYY-MM-DD_HHh}.txt`.
- **Same-Hour Overwrite:** If triggered multiple times within the same hour, the file cleanly overwrites itself within the day's folder, allowing technicians to save frequently without folder clutter.
- **Status Bar Feedback:** Confirms successful export with relative path notification (e.g. `✓ Exported note (#INC-2020) to T-Notes/2026-11-04/INC-2020_Wayne_Enterprises_2026-11-04_14h.txt`).
- **Active-Only Multi-Pane Exports (`ActiveExportService`):** The `Copy Note` dropdown also provides two workspace-pane exports strictly excluding archived/deleted History tickets:
  - `📁 Export Active Notes (2 Pane Folders)...`: Creates `1_Active_Pane` and `2_Split_Pane` subfolders inside the chosen folder and writes sanitized `.md` files (plus `images/` when screenshots exist) for open active tabs in each pane.
  - `📂 Export All Active Tickets (Both Panes)...`: Exports every deduplicated open active ticket from both panes into a single chosen destination folder.

### 5.5b Standalone HTML5 Export & Native Print Preview (`Ctrl+P` / `Ctrl+Shift+P`)
`HtmlExportService` (`src/services/html_export_service.py`) provides self-contained light-mode HTML5 archival/sharing exports and CSS2.1-safe Qt print documents routed through `TechPadMainWindow` (`src/core/global_shortcuts.py`):
- **Base64 Image Embedding & Per-Pane Isolation:** Resolves `image://local/<uuid>` references independently per pane from `in_memory_images` and `ImageService.get_image_bytes(scratchpad_id, name)` into `src="data:image/jpeg;base64,..."` with zero cross-pane image bleed.
- **Light-Mode Sanitization & Triage Pill Preservation:** Converts dark-mode `QTextDocument.toHtml()` neutral text colors to charcoal (`#1e293b`) on white paper (`#ffffff`) and dark neutral code/surface containers to `#f1f5f9`, while preserving all `LOG_BADGES` semantic pill colors (`PASS`, `FAIL`, `WARN`, `INFO`, `RESOLVED`, `BLOCKED`, `WAITING`, `P1`, `VIP`) and unwrapping `task://toggle` anchors into non-underlined `☐` / `☑` `<span>` glyphs.
- **Active Ticket HTML & Portrait Print Preview (`Ctrl+P` / Row-1 `🖨️` button):**
  - `🌐 Export Active Ticket (HTML)...` (also in Command Palette `Ctrl+K`) saves `<sanitized_ticket_title>.html` into `<export_dir>/<YYYY-MM-DD>/` or a user-selected destination, including ticket title, export timestamp, and stopwatch duration (`elapsed_seconds > 0`).
  - `Ctrl+P` / `🖨️ Print Active Ticket` renders CSS2.1-safe print HTML (with page-width-constrained images) via a temporary `QTextDocument` into a native `QPrintPreviewDialog` using `QPrinter` (`Portrait`, default `1.13 mm` left/right/top/bottom margins via `FullPageMode` DPI-scaled pagination so native printer drivers do not clamp margins wider). Editable `QComboBox QLineEdit` padding is stripped across Dark, Light, and pop-up chrome themes so the zoom percentage (`100,0%` / `66,0%`) renders unclipped.
- **Split View 2-Column HTML & Landscape Print Preview (`Ctrl+Shift+P`):**
  - `▤ Export Split View (HTML)...` and `🖨️ Print Split View (Ctrl+Shift+P)` are dynamically enabled in the `Copy Note` menu and Command Palette (`Ctrl+K`) only while Split View is active, and strictly exclude History drawer/search content.
  - `build_split_view_html()` outputs a responsive 2-column CSS Grid (`grid-template-columns: 1fr 1fr`) with `@page { size: landscape; }`, distinct Pane 1 / Pane 2 metadata headers, and `@media print` page-break protection, saved by default as `SplitView_<pane1>_and_<pane2>.html`.
  - `Ctrl+Shift+P` (`build_split_view_print_html()`) formats a CSS2.1-compatible `<table width="100%">` two-column `50% / 50%` layout constraining embedded screenshots to ~48% of landscape printable width and launches `QPrintPreviewDialog` with `QPageLayout.Orientation.Landscape`. Invoking `Ctrl+Shift+P` when Split View is inactive displays a non-blocking `"Split View is not active"` status toast.

---

### 5.6 Interactive Image Resizing & Split-View Fitting
`TechPadEditor` allows embedded screenshots and images to be resized interactively in both standard/normal editor views and side-by-side Split View sidebar panes:
- **Interactive Corner Dragging:**
  - Clicking any embedded image reveals an accent selection outline (`#007acc`) and bottom-right corner resize handle.
  - Hovering over the handle displays a diagonal resize cursor (`Qt.SizeFDiagCursor`).
  - Dragging the handle resizes the image with a live dashed bounding box and dimension pill (e.g. `450 × 225 px`).
  - Aspect ratio is locked by default for proportional scaling; holding `Shift` unlocks independent width/height resizing.
- **Context Menu Quick Resize (`📏 Quick Resize`):**
  - Right-clicking an image reveals quick scaling presets: `Fit to Pane Width`, `100% (Original Size)`, `75%`, `50%`, `25%`.
  - `Fit to Pane Width` automatically computes available editor space (`viewport().width() - 24`), perfectly fitting large images into the narrower Split View side panel without horizontal scrolling.
- **Custom Dimension Modal (`📐 Custom Resize...` / Double-Click):**
  - Double-clicking an image launches `ResizeImageDialog` with Width and Height spinboxes, aspect ratio locking, and one-click percentage presets.

---

### 5.7 In-Note Search & Replace Overlay (`Ctrl+F` / `Ctrl+H`)
`TechPadEditor` integrates a floating, VS Code-style search & replace overlay bar (`FindReplaceBar`) positioned at the top-right of the editor canvas:
- **Instant Search-as-You-Type & Focus Stability:** Typing into `Find...` scans the `QTextDocument` via `QTextDocument.find()` without stealing keyboard focus back to the editor (`_find_in_progress` + `FindReplaceBar.isVisible()` guard `_on_cursor_or_focus` and the Selection Mini-Bar), keeping focus inside the search/replace input across every keystroke.
- **Match Highlighting:** Leverages `QTextEdit.ExtraSelection` and `viewport().update()` to provide non-destructive visual highlighting:
  - All matching occurrences across the document are tinted in amber (`rgba(180, 120, 0, 175)` with white text).
  - The current active match is highlighted in bright cyan-blue (`rgba(14, 165, 233, 235)` with white text).
  - Automatically scrolls the editor viewport to ensure the active match is visible (`ensureCursorVisible()`) while preserving focus in the active input box.
- **Match Navigation:** Navigate forward (`Enter` or `▼`) and backward (`Shift+Enter` or `▲`). Pressing `Ctrl+F` while the bar is open toggles between Find and Replace modes.
- **Match Case Toggle (`Aa`):** Toggles case-sensitive string matching.
- **In-Place Text Replacement:** Clicking `▶` expands the Replace row:
  - `Replace`: Replaces the current active match and jumps immediately to the next match.
  - `Replace All`: Atomically replaces all occurrences in reverse document order within a single edit block (`beginEditBlock()`), preserving undo stack integrity.
- **Quick Dismissal:** Pressing `Esc` or clicking `✕` closes the overlay, removes all highlights, and restores text cursor focus directly to the editor.

---

### 5.8 M365 PowerShell Diagnostic Output Bridge
The M365 Launcher features a direct one-click `📤 Insert into Active Ticket` action:
- **Monospace Container Formatting:** Wraps raw PowerShell script outputs and JSON summaries inside an isolated dark container block:
  ```html
  <div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 8px; font-family: Consolas, monospace; color: #9cdcfe;">
    <div style="color: #4fc1ff; font-weight: bold; margin-bottom: 4px;">=== M365 Output: <script_id> (<timestamp>) ===</div>
    <pre style="margin: 0; white-space: pre-wrap; font-family: Consolas, monospace; color: #cccccc;"><code>...</code></pre>
  </div><br>
  ```
- **Active Ticket Scope:** Injects directly into the focused note editor across either primary, secondary (Split View), or M365 sidebar panels, with status bar notification.
- **Keyboard Deletion:**
  - Pressing `Delete` or `Backspace` while an image is selected immediately deletes the image from the note.

---

### 5.9 Note Navigation, Horizontal Scrolling & Precision Zoom
`TechPadEditor` in the **T-Notes** module provides multi-axis navigation and viewport font scaling:
- **Horizontal Scroll with `Ctrl+Shift+Mouse Wheel`:**
  - Rolling the mouse wheel while holding `Ctrl+Shift` scrolls the editor viewport horizontally across wide code blocks, tables, long URLs, and oversized images.
  - Rolling wheel upward / forward scrolls left (toward the beginning of the line).
  - Rolling wheel downward / backward scrolls right (toward the end of the line).
  - Dedicated horizontal tilt wheels and trackpad horizontal scroll gestures (`dx != 0`) are also supported natively.
- **Precision Zoom with `Shift+Mouse Wheel`:**
  - Rolling the mouse wheel forward while holding `Shift` (without `Ctrl`) zooms into note text (+10% font scaling per notch, up to +250%).
  - Rolling the mouse wheel backward while holding `Shift` (without `Ctrl`) zooms out of note text (-10% font scaling per notch, down to 20%).
  - A real-time status bar notification reflects the current zoom percentage (e.g. `🔍 Editor Zoom: 120% (Ctrl+0 to reset • Shift+Wheel to zoom)`).
- **Fast Vertical Scroll with `Ctrl+Mouse Wheel`:**
  - Rolling the mouse wheel while holding `Ctrl` (without `Shift`) accelerates vertical scrolling by full page steps, allowing technicians to rapidly navigate long tickets, PowerShell logs, and lengthy diagnostic histories.
- **Keyboard Zoom Shortcuts:**
  - `Ctrl++` / `Ctrl+=`: Zoom in
  - `Ctrl+-`: Zoom out
  - `Ctrl+0`: Reset zoom back to 100%
- **Context Menu Reset Action:**
  - Right-clicking anywhere in the note editor when zoomed reveals `🔍 Reset Zoom to 100% (Currently X%) (Ctrl+0)` to instantly restore standard font sizing.

---

## 6. Interactive Task Checklists & Action Items

To streamline multi-step incident troubleshooting, server maintenance checklists, and ticket resolution procedures, `TechPadEditor` features native, clickable task lists with live tab status badges:

### 6.1 Checkbox Architecture & URI Scheme (`task://toggle`)
Checklist items utilize custom HTML anchor tags that map directly into Qt's `QTextDocument` resource tree:
- **Unchecked Item:**
  ```html
  <a href="task://toggle" style="text-decoration:none; color:#007acc; font-weight:bold; font-family:Consolas, monospace;">[ ]</a> Task Description
  ```
- **Completed Item:**
  ```html
  <a href="task://toggle" style="text-decoration:none; color:#4ade80; font-weight:bold; font-family:Consolas, monospace;">[✔]</a> <span style="text-decoration: line-through; color: #888888;">Task Description</span>
  ```

### 6.2 1-Click Interactive Toggling
- **Mouse Hover:** Hovering over any `[ ]` or `[✔]` anchor changes the cursor to `Qt.PointingHandCursor` and renders a tooltip: *"Click to toggle task completion"*.
- **Click Routing:** `mouseReleaseEvent()` intercepts clicks on `task://toggle` anchors (as well as direct clicks within bracket bounds). It immediately toggles the symbol between `[ ]` (accent blue `#007acc`) and `[✔]` (success green `#4ade80`), and toggles strikethrough styling (`#888888`) across the remaining line text without launching an external browser.
- **Real-Time Signal Dispatch:** Toggling emits `checklist_stats_changed(scratchpad_id, completed, total)`, immediately updating the active tab title badge.

### 6.3 Smart Typing Auto-Conversions
- **Markdown Typing Trigger:** Typing `[] `, `[ ] `, or `- [ ] ` at the start of any line followed by `Space` automatically transforms the typed text in-place into an interactive checklist anchor.
- **Enter Key List Continuation:**
  - Pressing `Enter` on a non-empty checklist line automatically starts a new unchecked task (`[ ] `) on the subsequent line.
  - Pressing `Enter` on an empty checklist line erases the empty checkbox and converts the line into a normal blank paragraph, smoothly exiting checklist authoring mode.

### 6.4 Micro-Controls & Access Points
1. **Toolbar Button:** Dedicated `☑ Task` button on Row 1 formatting toolbar.
2. **Keyboard Shortcut:** `Ctrl+Alt+L` instantly inserts an interactive checklist item at current cursor position.
3. **Context Menu:** Right-clicking anywhere in the editor offers `☑ Insert Checklist Item (Ctrl+Alt+L)`.

### 6.5 Clean Ticketing System Export (PSA / Markdown)
When exporting notes via **📤 Copy Note** (`Ctrl+Alt+N`) or copying note text with elapsed billable time:
- `ScratchpadService.convert_html_to_clean_text()` automatically converts `<a href="task://toggle">[ ]</a>` into standard Markdown `- [ ] `.
- Automatically converts `<a href="task://toggle">[✔]</a>` into standard Markdown `- [x] `.
- This ensures notes copied into PSA ticket portals (ConnectWise, ServiceNow, Jira, GitHub Issues) render clean, native markdown checkboxes with zero proprietary HTML tags.

---

## 7. Image Editor: Visual Markup, Paint-Style Text Boxes, Precision Zoom & Fullscreen

Double-clicking any embedded screenshot or image (or choosing **🖼️ Image Editor (Resize & Markup)...** from the right-click context menu) launches the modal `Image Editor` window (`ResizeImageDialog` / `ImageEditorDialog`), which automatically pops up maximized at full-screen size by default for immediate high-resolution inspection and markup.

### 7.1 Interactive Visual Annotation Canvas (`ImageAnnotationCanvas`)
Technicians can annotate, call out, and mark up screenshots directly within T-Notes without needing an external image editor, using a single-line icon/emoji top bar designed for full-screen editing (with descriptive hover tooltips on every control):
- **↖️ Select / Move & Rotate Tool (`TOOL_SELECT` / `V`):**
  - **Click to Select:** Click any drawn shape (rectangle, circle, straight line, freehand line) or text box to select it. The selected item displays an accent dashed border (`#007acc`) with corner grab handles, edge grab handles, and an overhead rotation handle.
  - **Edge-Drag Repositioning (Paint-Style Move):** Clicking and dragging directly on any of the 4 perimeter edges of the bounding box (or anywhere inside) immediately repositions the shape or text box in real time with `SizeAllCursor` (`✥`).
  - **Overhead Rotation Handle (Free Rotation):** Drag the cyan circular handle positioned above the top edge to rotate the shape or text box smoothly around its center. A real-time badge (`⟳ 45°`) indicates the angle. Holding `Shift` snaps rotation to 15° increments (0°, 15°, 30°, 45°, 90°, etc.).
  - **Quick 90° Rotate Button & Shortcut (`Ctrl+R`):** Click the toolbar button `⟳` or press `Ctrl+R` to rotate the selected item 90° clockwise.
  - **Keyboard Step Rotation (`[` and `]`):** Press `[` to rotate -15° (counter-clockwise) or `]` to rotate +15° (clockwise).
  - **Corner & Edge Resize Handles:** Drag any corner or side midpoint handle to resize the bounding box of rectangles, circles, text boxes, lines, and freehand drawings.
  - **Keyboard Nudging:** Press `Up`, `Down`, `Left`, `Right` arrow keys to nudge the item by 1 pixel (or by 10 pixels when holding `Shift`).
  - **Delete Item:** Press `Delete` or `Backspace` to remove the selected form, line, or text box.
  - **In-Place Re-Editing:** Double-clicking any placed text box in Select mode re-opens the `TextAnnotationDialog` to update its text content, font size, or callout border.
  - **Escape:** Press `Esc` to deselect the active item.
- **✏️ Freehand Pen (`TOOL_PEN` / `P`):** Freeform pen drawing with anti-aliasing and smooth joint caps for circling anomalous log lines or diagram components.
- **🖍️ Highlighter (`TOOL_HIGHLIGHTER` / `H`):** Translucent wide-band neon marker (`TYPE_HIGHLIGHTER`) for highlighting log lines, screenshots, and UI fields without obscuring underlying text (hold `Shift` while dragging to snap a straight horizontal, vertical, or 45° highlight). Fully selectable, movable, resizable, rotatable, and undoable.
- **📏 Straight Line Tool (`TOOL_LINE` / `L`):**
  - **Vector Line Drawing:** Click and drag to create crisp two-point callout lines and pointers with anti-aliasing, rounded end caps, and custom stroke thickness.
  - **Paint-Style Shift Straight-Snapping:** Holding `Shift` while dragging automatically snaps the line angle to perfectly straight horizontal ($0^\circ, 180^\circ$), vertical ($90^\circ, 270^\circ$), or $45^\circ$ diagonal angles ($45^\circ, 135^\circ, 225^\circ, 315^\circ$), exactly replicating Microsoft Paint.
  - **Full Select, Move & Rotate Support:** Lines are interactive vector items (`AnnotationItem.TYPE_LINE`) that can be selected, moved by dragging their bounding box edges or body, rotated via the overhead handle or `Ctrl+R`, nudged with arrow keys, and reversed with Undo/Redo.
- **⭕ Circle / Ellipse Callout (`TOOL_CIRCLE` / `C`):** Interactive click-and-drag ellipse tool with real-time drag preview for highlighting buttons, badges, or error messages.
- **🔲 Rectangle Callout Box (`TOOL_RECTANGLE` / `R`):** Interactive click-and-drag rectangle box with real-time drag preview for bounding text blocks or IP configurations.
- **🔤 Paint-Style Text Box Tool (`TOOL_TEXT` / `T`):**
  - **Drag Bounding Rectangle:** Click and drag directly on the image to draw a dashed bounding box defining the text boundary, identical to MS Paint.
  - **Font Size Selection:** Adjust font size from the toolbar (`[ 18 ] pt`, 8–96 pt) or customize it in the prompt dialog.
  - **Multi-Line Text & Alignment:** Prompts with `TextAnnotationDialog` allowing single-line or multi-line diagnostics. Text wraps automatically inside the bounding rectangle.
  - **Optional Callout Border Box:** Checkbox `🔲 Draw Callout Box` renders a rounded border outline and dark background behind the text for maximum emphasis.
  - **High-Contrast 8-Way Shadow:** Automated black perimeter outline ensures 100% legibility over dark terminal consoles or bright white backgrounds.
- **🎨 Color Palette & Custom Color Picker:** Instant selection of high-visibility callout colors:
  - 🔴 Red (`#ff3b30`)
  - 🟡 Yellow (`#ffcc00`)
  - 🟢 Green (`#34c759`)
  - 🔵 Cyan (`#00e5ff`)
  - ⚪ White (`#ffffff`)
  - ⚫ Black (`#000000`)
  - Dedicated **🎨** button opening `QColorDialog` for full 24-bit custom color selection.
- **Line Stroke Width Selector:** Switch line thickness between `2px` (fine detail), `4px` (standard callout, default), `8px` (bold highlight), and `12px` (extra-bold highlight).

### 7.2 Precision Zoom & Panning (Ctrl + Wheel & +/- Controls)
- **Ctrl + Mouse Wheel:** Scroll up to zoom in (up to 500%), scroll down to zoom out (down to 25%).
- **Toolbar Zoom Buttons:** Click `➕` to zoom in (+25%), `➖` to zoom out (-20%), and `1:1` to reset zoom back to 100% fit.
- **Keyboard Shortcuts:** `Ctrl++` / `Ctrl+=` (Zoom In), `Ctrl+-` (Zoom Out), `Ctrl+0` (Reset to 100%).
- **Panning:** When zoomed in, Middle-click drag, Right-click drag, or scrolling the mouse wheel smoothly pans the image.

### 7.3 Default Full-Screen Pop-up & Maximization Controls
- **Default Full Screen:** The Image Editor automatically pops up maximized at full-screen size upon opening, ensuring technicians have maximal visual workspace for high-DPI screenshots, callouts, and detailed inspection.
- **Double-Click Top Bar:** Double-clicking either the OS window title bar or the in-dialog top toolbar frame immediately toggles the Image Editor between full screen and normal restored window geometry (1020 × 680 px).
- **Dedicated Maximize / Restore Button:** Click `❐` / `⛶` in the top-right toolbar.
- **F11 Keyboard Shortcut:** Press `F11` to toggle full screen at any time.

### 7.4 Reversible History Stack (Undo, Redo & Reset)
All markup actions (drawing, adding shapes, adding/moving/editing/deleting text and forms) can be completely reversed:
- **↺ Undo (`Ctrl+Z`):** Steps backward through the 40-level annotation snapshot stack, reverting item positions, edits, or removals.
- **↻ Redo (`Ctrl+Y` / `Ctrl+Shift+Z`):** Re-applies undone operations.
- **🔄 Reset Image:** Restores the image back to its pristine base state when the dialog opened, while still recording an undo snapshot in case the reset was accidental.
- **Cancel:** Dismissing the dialog with `Cancel` or `Esc` discards all in-progress markup without touching the document.

### 7.5 Proportional Resizing & Aspect Ratio Lock
The right side panel integrates dimension controls:
- **Spinboxes:** Direct numerical width and height adjustments in pixels.
- **🔗 Lock Aspect Ratio:** Preserves proportional scaling when enabled (default). Unchecking allows independent horizontal/vertical resizing.
- **Quick Presets:** Instant scaling buttons for `25%`, `50%`, `75%`, and `100%` (original size).
- **Fit to Pane Width:** Automatically scales the image to the editor's current pane width (respecting split-view side pane boundaries).

### 7.6 Auto-Save & Storage Pipeline Integration
When the dialog is accepted (`OK`):
1. The modified `QImage` is compressed to JPEG (quality 85 per `AGENTS.md`) using `ImageService.compress_qimage_to_jpeg()`.
2. The JPEG bytes are stored in the editor's `in_memory_images` cache under the image UUID key.
3. The `QTextDocument` resource cache is refreshed (`addResource`) so the document repaints instantaneously.
4. Auto-save signal `content_modified(scratchpad_id)` is emitted, scheduling SQLite persistence to the `scratchpad_images` table during the debounced write cycle.

### 7.7 Cyber Neon Studio Theme (`src/ui/dialogs/image_editor_cyber_fx.py`)
Scoped exclusively to the Image Editor window (`ResizeImageDialog` and its child `TextAnnotationDialog`) without affecting the rest of T-Notes:
- **Shared Rainbow Clock (`CyberNeonClock`):** One lightweight per-dialog timer (`45ms`, auto-stopped when hidden) synchronizes all color-changing rainbow borders, laser divider lines, canvas reticles, and splitter glow without idle overhead.
- **Colorful Gradient Buttons + Shiny Click-Sweep (`style_cyber_button`, `CyberClickShineEffect`):** Every tool, stroke-width pill, zoom button, history button, scale preset, and dialog action carries a distinct multi-stop cyber-neon gradient (`cyan`, `magenta`, `solar`, `violet`, `emerald`, `sunset`, `prism`, `indigo`, `crimson`, `aurora`). Clicking any button fires a diagonal glossy prism sweep and expanding neon ripple starburst layered seamlessly over `GlowAnimator`'s hover/press rainbow halo.
- **Colorful Gradient Inputs & Animated Rainbow Borders (`CyberNeonInputHalo`):** Spinboxes (`spin_font_size`, `spin_width`, `spin_height`, `TextAnnotationDialog.spin_size`) and the multi-line text box (`TextAnnotationDialog.text_edit`) feature multi-stop gradient interiors, vector `▲`/`▼` spinbox arrows, and continuously shifting rainbow perimeter borders that intensify on hover and focus.
- **Neon Lines, Cards & Holographic Canvas:** Vertical and horizontal `CyberNeonLine` laser dividers, `CyberRainbowBorderFrame` cards with HUD corner reticles, `CyberNeonSplitter` plasma handle, live `⚡ CYBER NEON STUDIO` active-tool/zoom readout, and a viewport-only holographic grid & rainbow image frame (never baked into exported `QImage` pixels).

### 7.7 Image Context Menu: Copy & Save As...

When right-clicking on any embedded screenshot or image in `TechPadEditor`:
- **🖼️ Image Editor (Resize & Markup)...:** Launches the full Image Editor modal window.
- **📏 Quick Resize Submenu:** Offers one-click presets (`Fit to Pane Width`, `100%`, `75%`, `50%`, `25%`).
- **📋 Copy Image:** Copies the full-resolution bitmap directly into the system clipboard (`QApplication.clipboard().setImage`), ready to paste (`Ctrl+V`) into external applications such as Slack, Microsoft Teams, Outlook, Word, or Jira.
- **💾 Save Image As...:** Opens a file dialog allowing export to `.png` (lossless) or `.jpg` (raw original bytes without recompression artifacts).
- All actions display instantaneous feedback in the window status bar (`✓ Copied image to clipboard!` / `✓ Saved image to <path>`).

---

## 8. Rich Text, Color & Image Clipboard Pipeline

When copying highlighted selections or copying the entire note for use in other applications:

### 8.1 Base64 Data URI Image Embedding
- **Automatic Translation:** Overrides `TechPadEditor.createMimeDataFromSelection()`. Any embedded image referencing `image://local/<uuid>.jpg` is automatically retrieved from memory cache (`in_memory_images`) or the database repository, converted into JPEG bytes, Base64-encoded, and embedded inline as `data:image/jpeg;base64,...` in the `text/html` clipboard fragment.
- **External Compatibility:** Microsoft Word, Microsoft Outlook, Microsoft Teams, Slack, Google Docs, Gmail, Chrome, Edge, and Confluence natively parse `data:image/jpeg;base64,...` inside incoming `CF_HTML` clipboard data, rendering text formatting, custom colors, bold/italics, code blocks, and images together with zero broken links.
- **Standalone Image Handling:** If a user selects only an image (with no accompanying text), `mime_data.setImageData(first_qimage)` is populated to support image-only target apps (e.g. MS Paint, photo editors).
- **Clean Plain-Text Fallback:** In the plain-text clipboard representation (`text/plain`), the Unicode object replacement character `\uFFFC` is automatically replaced with `[Screenshot]` to avoid broken box characters when pasting into text terminals or Notepad.

### 8.2 Access Points & Shortcuts
1. **Highlight & Copy:** Select any text and images using mouse or `Ctrl+A`, then press `Ctrl+C` or right-click `Copy`.
2. **Copy Note Button (`📋 Copy Note`):** Click the ribbon button directly or press `Ctrl+Shift+C` to copy the entire active note formatted with rich text and images.
3. **Tab Context Menu:** Right-click any primary or secondary tab header and choose `📋 Copy Formatted Note (Rich Text & Images)`.
4. **Editor Context Menu:** Right-click anywhere inside the editor and choose `📋 Copy Entire Formatted Note (Ctrl+Shift+C)`.



---

## 9. M365 Adaptive & High-DPI Viewport Layout

To support compact displays and Windows high-DPI scaling (125% and 150% scaling on 1280x720 and 1600x900 screens):

### 9.1 Responsive Column Reflow (1-Column vs 2-Column)
- **Viewport Width Detection:** `M365LauncherWidget` dynamically measures center viewport width in `resizeEvent`.
- **Adaptive Stacking:** When available center width is `< 500px`, the 6 administrative sections automatically reflow into a single vertical column (`index, 0`), ensuring titles like `"Authentication & Tenant Context"` have ample horizontal space without clipping or truncation.
- **2-Column Mode:** When center width is `>= 500px`, sections arrange in a balanced `3x2` grid.
- **Instance Preservation:** Rearrangement retains identical widget instances without recreating or re-instantiating widgets during resizing.

### 9.2 Collapsible Navigation & Active Ticket Sidebars
- **Collapsible Splitter:** `workspace_splitter.setChildrenCollapsible(True)` allows both sidebars to collapse down cleanly.
- **Category Navigation Toggle:** A compact `☰ Categories` toggle button (`nav_toggle`) allows collapsing the left list to reclaim 130px+ of horizontal space on narrow screens.
- **Active Ticket Notes Toggle:** The `Active Ticket` toggle button (`ticket_panel_toggle`, synchronized with the bottom status bar `👉` button `btn_m365_active_ticket` in both Main and Detached windows) allows hiding or showing the right sidebar to prioritize administrative workspace or ticket notes.
- **State Preservation:** Navigation selection, scroll position, and panel collapsed/expanded states survive across Alt+F8 workspace switches.

### 9.3 Workspace-Specific Minimum Dimensions & Bounds Clamping
- **M365 Minimum Size:** Set to `640x380` on entering M365 workspace, allowing the window to fit comfortably within 720p displays at 150% scaling without pushing bottom content off-screen.
- **Notes Minimum Size:** Restored to `660x400` when returning to Notes, preserving the two-row formatting ribbon, tabs, and editor on portrait monitors down to 700 logical pixels.
- **Geometry Clamping:** Restoring normal geometry from Mini-HUD clamps window boundaries to the active monitor's available desktop work area (`screen.availableGeometry()`), preventing off-screen window drift.

### 9.4 Save Barrier & Data Integrity on Workspace Switch and Exit
- **Atomic Save Barrier (`flush_all_saves() -> bool`):** Before switching to the M365 Launcher or closing the application, all active debounce timers and dirty scratchpad IDs are immediately flushed and saved to SQLite.
- **Save Status Accuracy:** If any ticket fails to persist or dirty notes remain, the status bar displays `● Save Failed` in bold red (never falsely showing `● Saved`).
- **Guarded Navigation & Refused Exit:** Failed saves immediately abort workspace switching (`show_m365_workspace()` returns `False`), and `closeEvent()` calls `event.ignore()` with a status bar alert to keep the window open and preserve all in-memory drafts and images. Subsequent user actions cleanly retry the stopped timers without data loss.

### 9.5 M365 Active Ticket Right Sidebar & Zero-Lag Shared Document Architecture
- **Active Ticket Resolution:** When entering the M365 Launcher module, `show_m365_workspace()` resolves the Active Ticket directly from `_get_active_editor()` (the ticket tab where the cursor/keyboard focus was placed in T-Notes, across either Split View side panel or Main Window).
- **Shared In-Memory Document (`QTextDocument`):** The sidebar's embedded `TechPadEditor` calls `setDocument(active_editor.document())` and references `active_editor.in_memory_images`. This provides instantaneous, zero-lag bidirectional synchronization: edits, character formatting, pasted screenshots, and checklists typed in the M365 sidebar immediately reflect in the underlying document.
- **Ticket Header Card:** Displays ticket identification pill (`#INC-xxx`), client name, and subject/title alongside synchronized troubleshooting stopwatch controls (`⏱️ HH:MM:SS`, `▶`/`⏸` play/pause, `↺` reset) directly wired to the ticket's active stopwatch state.
- **Top-Right Corner Micro-Controls (`id_client_row`):** To maximize editor height, dedicated toolbar rows are eliminated in favor of three compact corner controls (26x22px) anchored at the top right of the header card:
  - `btn_template` (`"🗒️"`): Structured ticket template dropdown (`InstantPopup` mode) inserting pre-configured diagnostic skeletons or custom user templates via `🔳 Add a new template`.
  - `btn_copy_note` (`"📋"`): Formatted note copy (`Ctrl+Shift+C`) on click, packaging rich HTML with Base64 embedded images to the Windows Clipboard; dropdown actions for clean Markdown export (`📤 Copy Clean Note for Ticket Tool` / `Ctrl+Alt+N`), direct plain-text file export (`💾 Export Note (T-Notes Folder)` / `Ctrl+Alt+E`) to daily timestamped subfolders in `T-Notes\`, and `📧 Send Active Ticket to Default Email`.
  - `btn_more` (`"..."`, `HoverToolButton`): Opens the comprehensive text formatting and insert menu on hover or click.
- **Hover & Click Text Features Menu (`menu_text_features`):** Features instantaneous popup access to all text styling tools:
  - Checkable formatting toggles: `B Bold (Ctrl+B)`, `I Italic (Ctrl+I)`, `U Underline (Ctrl+U)` with real-time format state reflection.
  - Formatting pickers: `🎨 Text Color... (Ctrl+Alt+X)`, `🖍️ Highlight Color... (Ctrl+Alt+H)`, `</> Monospace Code Block (Ctrl+Alt+C)`.
  - Submenu: `🏷️ Log Badges` (PASS, FAIL, WARN, INFO triage labels).
  - Insertion utilities: `☑ Checkbox (Ctrl+Alt+L)`, `🕒 Current Timestamp (F5)`, `🖼️ Insert Image File... (Ctrl+Alt+I)`.
- **Maximized Vertical Note Canvas:** Eliminating the previous two horizontal toolbar rows recovers approximately 60 vertical pixels, allocating 100% of the reclaimed vertical space directly to `self.ticket_editor` (`TechPadEditor`).
- **Autosave Persistence:** Modifying the sidebar editor emits `note_modified(scratchpad_id)`, restarting the 1500ms debounced autosave timer in SQLite. Switching workspaces or clicking Copy Note forces immediate synchronous persistence.

---

## 10. Responsive Formatting Toolbar, History Drawer & Split View

To support portrait monitors (e.g. 1050x1680 at 150% scaling yielding a 700-logical-pixel viewport) and constrained screen widths:

### 10.1 Responsive Formatting Toolbar (`TechPadToolBar`)
- **Normal Mode (width >= 800px):** All primary formatting tools, log triage badge selector, timestamp, and screenshot buttons are displayed directly inline on row 1. Overflow action button `More ▾` is hidden.
- **Compact Mode (width < 775px):** Secondary tools (`act_badge`, `act_timestamp`, `act_image`) automatically move their toolbar representations into the compact `More ▾` popup menu (`btn_more` / `menu_more`). Dedicated toolbar button widgets (`act_timestamp_btn`, `act_image_btn`) are hidden from the toolbar row, while their underlying `QAction` objects remain active and visible in the `More ▾` menu. All keyboard shortcuts (`Alt+1..4`, `F5`/`Ctrl+Alt+T`, `Ctrl+Alt+I`) remain fully operational with 100% action parity. Triggering any action from the `More ▾` menu restores keyboard focus to the active `TechPadEditor`.
- **Hysteresis:** Thresholds (compact < 775px, normal >= 800px) prevent resize flickering or oscillating layouts during window dragging.
- **Secondary Micro-Toolbar Adaptations:** Under compact mode, `Copy Note` shortens to `Copy`, `Template` shortens, and opacity slider width contracts from 85px to 50px, ensuring row 2 controls never clip or overflow.
- **M365 Launcher Button (`🪟` / `📝`):** Positioned 2nd on the left side of the bottom status bar with compact emoji-only styling, accessible across all window widths and `440px` Mini-HUD mode. While in the M365 PowerShell Launcher module, it toggles to `📝` (*Return to T-Notes (Alt+F8)*).

### 10.2 Responsive History Drawer Auto-Collapse
- **Automatic Collapse:** When horizontal workspace width falls below 850px, the History drawer automatically hides (`history_auto_collapsed = True`) to prioritize the active ticket editor canvas.
- **Automatic Restoration:** When width expands to 900px or greater, the History drawer automatically reopens (`history_auto_collapsed = False`).
- **User Intent Preservation:** The user's explicit visibility preference (`_user_history_drawer_open`) is tracked separately from responsive overrides. If the user explicitly toggles the drawer (via `Alt+H` or toolbar button) while in narrow mode, their explicit choice takes precedence and clears the auto-collapse flag.
- **Session Persistence Safety:** Saving workspace state on window close records the user's explicit preference, ensuring an auto-collapsed drawer is never permanently marked as closed in persistent session storage.

### 10.3 Responsive Compact Split View (Single-Pane Mode)
- **Automatic Single-Pane Transition:** When Split View is active and window width falls below 750px, the workspace automatically collapses to display only one editor pane (`split_auto_single_pane = True`).
- **Active Pane Retention:** The currently focused ticket editor remains visible, while the inactive split pane is hidden.
- **Pane Switcher Control:** A status bar button (`⇋ Switch Pane (Alt+Shift+Z)`) appears dynamically in compact mode, allowing technicians to toggle between primary and secondary panes.
- **Data & Identity Integrity:** Both `TechPadTabWidget` instances, `TechPadEditor` widgets, `QTextDocument` structures, undo stacks, in-memory images, and scratchpad IDs remain alive and unmodified. Auto-save continues flushing modifications in either pane without data loss.
- **Side-by-Side Restoration:** When window width expands to 780px or greater, two-pane side-by-side editing is restored with previously saved splitter proportions.

### 10.4 Right-Sidebar Mini-HUD Mode & Down-Left Status Control
- **Right-Sidebar Docking & Elongated Height:** Mini-HUD mode (`Alt+T`) docks TechPad as an always-on-top right sidebar (`Qt.WindowStaysOnTopHint`) positioned along the right edge of the monitor's available screen geometry (`sidebar_x = avail.x() + avail.width() - sidebar_width`, `sidebar_width = min(440, avail.width())`).
- **Taskbar Boundary Clamping & Frame Metric Compensation:** To prevent the bottom status bar from submerging behind the Windows taskbar, HUD mode calculates native window frame decorations (`extra_h = frameGeometry().height() - geometry().height()`, `title_h = max(0, geometry().y() - frameGeometry().y())`). Client height is bounded to `avail.height() - extra_h` and client Y is set to `avail.y() + title_h`. Furthermore, `setMaximumHeight(avail.height() - extra_h)` and dynamic clamping in `resizeEvent` and `moveEvent` (`_clamp_hud_geometry()`) ensure manual window resizing or moving never extends the window frame past `screen.availableGeometry().bottom()`. Exiting HUD mode cleanly resets `maximumHeight` to restore standard unconstrained window resizing.
- **Left-Side Bottom Bar Module Clusters:** The bottom bar provides compact emoji-only, module-aware controls positioned at the exact same left emplacement in both standard workspace mode and `440px` HUD mode:
  - **T-Notes Module:** Features `📌` (*Always-on-Top Mini-HUD (Alt+T)*) -> `🪟` (*M365 Launcher (Alt+F8)*) -> `◫` / `▭` (*Toggle Split View (Alt+Z)*) -> `🕰️` (*History Search (Ctrl+Shift+F)*). The Split and History Search buttons belong strictly to T-Notes.
  - **M365 PowerShell Launcher Module:** When viewing M365 Launcher, Split and History Search are hidden and replaced with `Categories` and `Active Ticket`: `📌` -> `📝` -> `Categories` -> `Active Ticket`. Both buttons synchronize bidirectionally with the launcher's sidebar toggles (`nav_toggle` and `ticket_panel_toggle`).
- **Tabs Bar Navigation Arrows (`◀` and `▶`):** In HUD mode, left (`btn_prev` at `Qt.TopLeftCorner`) and right (`btn_next` at `Qt.TopRightCorner`) arrow buttons are displayed on the tabs bar, allowing technicians to quickly cycle through open ticket tabs in the narrow sidebar with automatic wrap-around, active editor focus, and title updates.
- **Persistent Visibility During Status Messages:** Connected to `status_bar.messageChanged` to ensure the left-side bottom bar buttons (`📌`, `🪟`/`📝`, `◫`/`▭`, `🕰️`) remain persistently visible without horizontal overlap even at `440px` Mini-HUD width.
- **Compact Sidebar Layout:** Both top formatting/workflow toolbars remain visible in compact mode in T-Notes during both Normal and HUD mode (hidden only when viewing the M365 Launcher workspace), while the history drawer is collapsed in HUD mode and core window controls remain accessible along the bottom bar.


## Revision-bound save acknowledgement

Each live ticket has a monotonic in-session revision incremented by content/image
changes. Saving snapshots HTML, pending JPEG bytes and that revision synchronously.
`SaveReceipt(ticket_id, attempted_revision, persisted_revision, status, error_code)`
acknowledges `saved` only after the repository transaction commits. Exceptions
produce no saved receipt and retain dirty IDs, undo state, document and images.
The coordinator rejects stale/mismatched acknowledgements and keeps newer edits
dirty. Ctrl+S retries the latest snapshot, including when no debounce timer remains
active. Creating a new ticket cannot display Saved while another ticket is dirty.
This is an application persistence receipt, not a PowerShell wire schema, approved
M365 adapter or contract release.


---

## 11. Custom Ticket Templates & Add Template Dialog

### 11.1 Overview & Menu Integration
In addition to built-in structured triage skeletons (`Standard Incident Triage`, `Quick Triage / Quick Fix`, `Maintenance & Change Plan`), technicians can create and persist user-defined templates via the `📋 Template` dropdown menu:
- **Menu Hierarchy:** Built-in skeletons -> separator -> user-defined custom templates -> separator -> `🔳 Add a new template`.
- **Action Trigger:** Clicking `🔳 Add a new template` opens the `AddTemplateDialog` modal.

### 11.2 Add Template Dialog (`AddTemplateDialog`)
The template creation dialog provides a self-contained rich-text authoring environment:
- **Top Labeled Textbox (`Title`):** A `QLineEdit` for naming the template (e.g., `Firewall Ticket Triage`, `VPN Onboarding Checklist`). Validates that the title is non-empty before saving.
- **Formatting Ribbon:**
  - **Font Styles:** Bold (`B`, `Ctrl+B`), Italic (`I`, `Ctrl+I`), Underline (`U`, `Ctrl+U`), and Strikethrough (`S`).
  - **Color Pickers:** Foreground text color (`🎨`, `QColorDialog`) and highlighted text background color (`🖍️`, `QColorDialog`).
  - **Headings & Structure:** Headings selector (`Heading 1`, `Heading 2`, `Heading 3`, `Normal Text`), Bullet List (`• List`), and Numbered List (`1. List`).
  - **Code Blocks:** Monospace container formatting (`</>`) applying `Consolas` monospace font and dark container styling.
  - **Image Button:** `🖼️ Image` button invoking `QFileDialog` to select image files (`PNG`, `JPG`, `JPEG`, `BMP`, `WEBP`, `GIF`).
- **Down Labeled Textbox (`Template`):** Built upon `TemplateEditor` (`QTextEdit`), providing full clipboard fidelity:
  - Copy and paste of formatted rich text, HTML, and images.
  - Clipboard screenshot pasting (`Win+Shift+S` / `Ctrl+V`).
  - Drag-and-drop of image files from Windows Explorer.
  - Automatic JPEG compression at quality factor 85 per AGENTS.md media guidelines.
  - Self-contained HTML export: Local `image://local/...` references are converted to embedded `data:image/jpeg;base64,...` URIs upon saving, ensuring templates remain fully portable.

### 11.3 Active Ticket Cursor Insertion Workflow
When a template is selected from the `📋 Template` dropdown menu:
1. `_on_skeleton_selected(name)` retrieves the template's markup from `ScratchpadService.get_skeleton_html(name)`.
2. The active focused ticket's `TechPadEditor` receives the markup via `insert_template_html(html)`.
3. Any embedded Base64 image data URIs are automatically unpacked into unique JPEG resources (`image://local/<uuid>.jpg`), registered in the `QTextDocument` resource cache, and added to the editor's `in_memory_images`.
4. The rich content is inserted directly at the active cursor position (`cursor.insertHtml(...)`), preserving existing ticket context.
5. Auto-save is triggered via `content_modified(scratchpad_id)`, persisting all newly unpacked images to `scratchpad_images` in SQLite.

---

## 12. Bilingual Client & PSA Summary Formatter (English & Français)

The `📋 Copy Note` tool button on the secondary toolbar integrates a comprehensive bilingual summary formatting suite:

### 12.1 One-Click Toolbar Actions
Under the `📋 Copy Note` dropdown menu, technicians can instantly generate and copy clean, targeted summaries:
- **`✉️ Copy Client Email (EN)`**: Generates a polite, clear client resolution email in English with greetings, issue description, actions taken, next steps, and sign-off.
- **`✉️ Copier le courriel client (FR)`**: Generates an equivalent client resolution email in French with standardized courteous phrasing (`Bonjour...`, `Actions effectuées et résolution...`, `Cordialement...`).
- **`🏢 Copy PSA Note (EN)`**: Formats an internal ticketing work note (ConnectWise, ServiceNow, Jira, HaloPSA) with ticket header, billable time (rounded up to 15-minute / 0.25h increments), issue, chronological troubleshooting, root cause, and resolution.
- **`🏢 Copier la note PSA (FR)`**: Formats an internal French PSA work note with standard French headings (`BILLET`, `PROBLÈME SIGNALÉ`, `DÉPANNAGE / TRAVAIL EFFECTUÉ`, `CAUSE RACINE`, `RÉSOLUTION`).
- **`📧 Send Active Ticket to Default Email` (`Ctrl+Alt+M`)**: Copies the Active Ticket's rich formatted note to the clipboard and opens a `mailto:` draft in the OS default email client pre-addressed to the configured `technician_email` (prompting once if not yet set) with subject and bounded summary body.

### 12.2 Interactive Summary Formatter Dialog (`SummaryFormatterDialog`)
Clicking **`✨ Format Ticket Summary... / Résumé...`** opens a two-column modal workspace:
- **Language Switcher**: Instant `🇬🇧 English` | `🇫🇷 Français` toggle dynamically updates all dialog field labels, preset options, and live preview text in real time.
- **Target Presets**:
  1. *Client Resolution Email / Courriel de résolution client*: Customer-facing message omitting internal-only diagnostics.
  2. *Internal PSA Note / Note interne PSA*: Standardized engineering work note with logged billable time.
  3. *Escalation Handover / Transfert d'escalade*: Technical handover summary for Tier 2/3 and Engineering escalation.
- **Smart Bilingual Section Detection**: Automatically extracts content by parsing note HTML and markdown across English and French keywords (`Issue` / `Problème`, `Troubleshooting` / `Dépannage`, `Resolution` / `Résolution`, `Root Cause` / `Cause racine`, `Next Steps` / `Prochaines étapes`) and interactive checklist items (`- [x]`).
- **Output & Email Actions**: Single-click buttons for copying plain text, copying rich HTML formatting, or opening a `mailto:` email draft addressed to Default Email (`📧 Send to Default Email` / `📧 Envoyer au courriel par défaut`).
- **Preferences Persistence**: Default Name (e.g., `Jonathan Decelles`), Default Email (e.g., `Jonathan_Decelles1990@hotmail.com`), and preferred default summary language (`en` or `fr`) are persisted in `app_settings` via `SessionService` and configurable in both `SettingsDialog` and `SummaryFormatterDialog`. These fields automatically populate the technician signature block at the end of client emails and PSA ticket notes.

---

## 13. Command Palette, Smart Extractor & Live Status Telemetry

- **Quick Command Palette (`Ctrl+K` / `🔍`):** Modal search overlay (`CommandPaletteDialog`) built with `PaletteEntry` items populated exclusively through existing services (`scratchpad_service`, `m365_workspace.catalog_service`). Supports real-time multi-token filtering, arrow-key navigation, and instant jump/execution across open tabs, layout toggles, all 9 triage badges (`LOG_BADGES`), built-in/custom templates, archived tickets, and M365 operations.
- **Smart Entity Extractor, Company Lookup & 2-Tab Quick-Tools (`Ctrl+Alt+Q` / `⚡`, Main + Detached 1:1 Parity):** `TechToolsService` extracts deduplicated Emails/UPNs, Entra GUIDs, valid IPv4 addresses, ticket IDs (`INC-`/`SR-`/`CHG-`), and URLs from active note text. The upgraded 2-tab `QuickToolsDialog` (`Entities & AI Extract` + `IT Generators`) adds:
  - **Inline `🏢 Company Match Strip` (Tab 1, 100% Offline):** `extract_company_lookup_key()` + `CompanyService.find_company_by_lookup_key()` auto-match selected UPNs, `.onmicrosoft.com` addresses, URLs, and Tenant GUIDs (skipping generic consumer domains like `gmail.com`/`outlook.com`) with 1-click **Assign to Ticket**, **Open 🏢**, **M365 ⚡**, or pre-filled **+ Add Company** (`QuickAddCompanyDialog`) strictly scoped to the originating window (`TechPadMainWindow` or `DetachedTicketWindow`).
  - **Local Ollama Actions (`QuickToolsAiService` & `src/services/ollama_action_service.py` — `qwen3.5:4b`, native `/api/chat`, `think=False`, `num_ctx=16384`, loopback `localhost` -> `127.0.0.1` with proxy bypass):** Shared `OllamaActionSpec` registry (`src/core/ollama_actions.py`) and reusable `OllamaActionWorker` (`src/ui/components/ollama_worker.py`) drive `✨ AI Classify` (assigning operational roles via `merge_classified_entities()` while keeping raw Copy/Insert/M365 Target values clean without `[Role]` brackets), `📸 Scan Clipboard` (auto-downscaling oversized clipboard screenshots to `<= 1600 px` longest edge, merging deduplicated `[Clipboard OCR]` error codes/UPNs/hostnames into the list, and populating the collapsible **AI Result Card** via `format_vision_triage_note()`), `🔍 Explain Selected` (sending raw indicator value + `±500`-char normalized surrounding context + verified read-only M365 catalog hints into the **AI Result Card** via `format_explain_note()`), Tab 2 read-only `PowerShell`/`CMD`/`KQL` command drafts with live selected-entity injection, and `EN`/`FR-CA` missing-info follow-up drafts. When Ollama is offline (`/api/tags` probe fails), only AI buttons disable (`○ Ollama Offline — Instant regex active`) while instant regex, Company Lookup, and generators (`secrets` temp passwords, UUID v4, Local+UTC timestamps) remain 100% active. All **Insert into Note** edits use single-step `beginEditBlock()`/`endEditBlock()` `Ctrl+Z` undo.
- **Live Telemetry, Debounced Scans & Save Status Pills:** `TechPadEditor.get_document_telemetry()` extracts plain text once per scan to supply live word count, block/line count, checklist completion ratio, and image count to `lbl_telemetry` (`📝 <w>w • <L>L`). Toolbar formatting sync (`75 ms`), telemetry updates (`400 ms` normal / `750 ms` for `>= 25K` chars), checklist tab-badge scans, and adaptive auto-save debounce (`src/core/editor_performance.py`: `base_ms` normal, `1800 ms` at `>= 25K` chars, `2800 ms` at `>= 60K` chars) are coalesced via single-shot timers to keep editing and drag-selection responsive on heavy notes.

---

## 14. Animated Iridescent Shining Caret & Matching Scrollbars (Main + Detached 1:1 Parity)

- **Shared Prism Math Engine (`src/core/iridescent_fx.py`):** Pure-Python helpers (`IRIDESCENT_STOPS`, `sample_iridescent_rgb`, `build_iridescent_gradient_stops`, `compute_specular_position`, `compute_caret_opacity`) drive both the editor caret and scrollbars with the same seamless 5-stop Cyber Neon prism palette (`#38F9FF → #A855F7 → #F472B6 → #FDE047 → #34D399 → #38F9FF`).
- **3-Layer Shining Caret (`TechPadEditor`):**
  - When enabled (`set_iridescent_caret_enabled(True)`), native caret width is suppressed (`setCursorWidth(0)`) and restored (`setCursorWidth(2)`) when disabled.
  - `paintEvent()` renders an outer halo, inner glow, crisp `2.5 px` core prism pill, and clipped travelling white specular shine band, while skipping read-only, unfocused, or active text-selection states (`textCursor().hasSelection()`).
  - Repaints strictly the united previous + current caret dirty rect (`±8 px`) at `~33 ms` while focused/visible, snapping opacity to `1.0` for `0.45 s` on keystrokes/cursor moves before breathing smoothly (`0.38..1.0`), and stopping its timer immediately on `focusOutEvent`, `hideEvent`, `closeEvent`, window minimize/tray hide, or `offscreen` execution.
- **Fast-Fading Typing Sparks & Keystroke Aura (`TypingSpark`, `KeystrokePulse`):**
  - Printable text input, `Space`, `Enter`, `Backspace`, and `Delete` (excluding `Ctrl`/`Alt`/`Meta` shortcuts and navigation keys) emit 1 soft radial keystroke aura (`4 → 15 px`, `0.24 s` TTL) and up to 3 tiny prism micro-sparks (`1.2–2.4 px`, `0.22–0.32 s` TTL) painted underneath the caret core beam across both Main and Detached editors.
  - Active pools are strictly capped (`MAX_TYPING_SPARKS = 18`, `MAX_KEYSTROKE_PULSES = 4`), united into the local dirty-rect repaint (`+20 px`), and cleared immediately on `focusOutEvent`, `hideEvent`, `closeEvent`, or when `iridescent_fx_enabled` is turned off.
- **Unified `IridescentScrollBar` (`src/ui/components/neon_scrollbar.py`):**
  - Replaces duplicated scrollbar styling across ticket editors (single & Split View), History Drawer/Search lists, `InlineTicketPickerPanel`, `CompanyDirectoryPage`, and `M365LauncherWidget` in both `TechPadMainWindow` and `DetachedTicketWindow` (`NeonAnimatedScrollBar` and `install_neon_scrollbars` preserved as aliases).
  - Renders a translucent dark glass track (`10 px`), outer neon glow, axis-aligned flowing iridescent gradient, gliding specular sheen, and `1 px` highlight rim for both vertical and horizontal orientations, pausing its smart timer (`45 ms` idle / `25 ms` hover-drag) immediately when hidden, minimized, or `maximum() == minimum()`.
- **Preferences Toggle (`SettingsDialog` & `SettingsService`):** `iridescent_fx_enabled` (default `"true"`) exposes **`Animated Iridescent Caret & Scrollbars`** in `⚙️ T-Notes Preferences`, updating all open editors and scrollbars across both `TechPadMainWindow` and `DetachedTicketWindow` immediately without restart.

---

## 15. Shared `OllamaClient`, `TicketContextBuilder`, FR → EN Translation & Enhanced Summary Formatter

- **Shared `OllamaClient` (`src/services/ollama_client.py`):** Pure-Python stdlib `urllib.request` client defaulting to `http://127.0.0.1:11434` and `qwen3.5:4b`. `is_online()` probes `GET /api/tags` with a `0.8s` timeout and `10s` TTL cache; `mark_offline()` invalidates the cache immediately on any transport/timeout failure. `chat()` sends `"stream": False`, `"think": False`, optional JSON schema `"format"`, and strips any defensive `<think>...</think>` blocks.
- **Shared `TicketContextBuilder` (`src/services/ticket_context_builder.py`):** Pure-Python immutable context normalizer (`TicketContextRequest` -> `TicketContext`). Replaces `image://local/...` URIs with `[image]`, strips `task://toggle` artifacts, remaps selection offsets onto `clean_text`, splits completed vs. open checklists, extracts all 9 triage pills (`PASS`, `FAIL`, `WARN`, `INFO`, `RESOLVED`, `BLOCKED`, `WAITING`, `P1`, `VIP`), and preserves verbatim technical literals (`emails`, `upns`, `guids`, `ips`, `tickets`, `urls`) via `TechToolsService`. Exposes `to_translation_window(radius=800)` and `to_summary_block(max_body_chars=4500)`.
- **Context-Aware FR → EN Translation (`🌐` / `Ctrl+Alt+T`, Main & Detached):**
  - `TechPadMainWindow.capture_active_ticket_request()` snapshots the focused editor (Main Scratchpad, Split View, Mini-HUD, M365 sidebar, History sidebar, or `DetachedTicketWindow`) synchronously on the UI thread and dispatches `TranslationWorker` on `QThreadPool.globalInstance()`.
  - **Tier 1 (Ollama online):** Calls `OllamaClient.chat()` (`num_ctx=4096`, `temperature=0.1`) translating only `<selection>` using `<context>` (`±800` chars) and `<preserved_tokens>` verbatim locks.
  - **Tier 2 (Offline Argos fallback):** Falls back seamlessly to `argostranslate` (`%APPDATA%\T-Notes\models\argos`, downloadable from `⚙️ Settings → Download Offline FR→EN Pack`).
  - Wraps replacement in `cursor.beginEditBlock()` / `endEditBlock()` for single-step `Ctrl+Z` undo (`Shift+Click` `🌐` appends `\n[EN] ...` below), and guards against stale in-flight edits by copying the result to clipboard if the original selection changed.
- **Ollama-Enhanced Bilingual Summary Formatter & 3 MSP Output Presets (`SummaryFormatterService`, `SummaryFormatterDialog` — Main & Detached 1:1 Parity):**
  - Supports legacy audience rendering (`internal_psa`, `escalation_l2`, `client_en`, `client_fr`, `client_bilingual`) plus 3 segmented 1-click MSP output presets backed by `OLLAMA_ACTION_REGISTRY` (`summary_preset_halopsa_internal`, `summary_preset_l2_escalation`, `summary_preset_client_update` in EN & natural Quebec French `FR-CA` `"vous"` phrasing with zero internal tool names or secrets) and `OllamaActionWorker` (`num_ctx=16384`, `temperature=0.1`, `think=False`).
  - Automatically pre-selects `EN` or `FR-CA` from the ticket's `CompanyService` profile (`resolve_default_summary_language()`) when `default_lang` is unspecified, pre-fills editable `To:` and `CC:` `mailto:` fields from `resolve_summary_mailto_recipients()` (Main Contact email as `To`, distinct Ticket Creator email as `CC`, keeping manual override intact), renders `missing_info_warnings` in a non-blocking amber **Missing-Info Gatekeeper Banner**, falls back seamlessly to deterministic `build_offline_msp_preset()` templates (`⚡ Offline Template`) when Ollama is offline, and guards `mailto:` drafts when an internal/escalation preset is active.
  - When **`Enhance with Ollama`** (`summary_prefer_ollama`, persisted alongside `ollama_base_url`, `ollama_chat_model`, and `translation_use_context` in `app_settings`) is enabled and Ollama is online, `SummaryWorker` requests strict JSON (`num_ctx=8192`, `temperature=0.2`, `timeout=30.0`) grounded strictly in `TicketContext`; otherwise or on failure it falls back cleanly to the deterministic offline `template` engine while keeping 1-click Copy and `mailto:` drafts identical.

---

## 16. Adaptive Next-Step Checklist Generator (`☑️`) & PII Scrubber / Clean KB Exporter (`🛡️`)

- **Adaptive Next-Step Checklist (`NextStepsService` — `☑️` / `Ctrl+Alt+Shift+L`, Main & Detached):**
  - Pure-Python `NextStepsService` deduplicates against `TicketContext.checklist_done`, `checklist_open`, and note lines (`>= 0.6` token overlap) and supports bilingual EN / FR-CA **Tier 1** offline MSP playbooks (`Exchange / Mailbox`, `Entra ID / Auth`, `Intune / Endpoint`, `Network / VPN`, `Active Directory`, `General Triage`) plus **Tier 2** optional Ollama `qwen3.5:4b` synthesis (`Shift+Click` `☑️` forces offline playbooks).
  - `NextStepsWorker` runs asynchronously with monotonic `request_seq` and `ticket_id` guards (copying lines to clipboard if the active tab changed mid-flight). Confirmed steps append via `TechPadEditor.insert_checklist_items()` as native clickable `task://toggle` checkboxes inside one `beginEditBlock()` / `endEditBlock()` for single-step `Ctrl+Z` undo and immediate tab progress badge updates.
- **PII Scrubber & Clean KB Exporter (`PiiScrubberService` & `PiiScrubberDialog` — `🛡️` / `Ctrl+Alt+P`, Main & Detached):**
  - Runs deterministic regex/entity scrubbing **first** with stable numbered placeholders (`[CLIENT_1]`, `[SECRET_1]`, `[TENANT_URL_1]`, `[TENANT_DOMAIN_1]`, `[USER_1]`, `[GUID_1]`, `[TICKET_1]`, `[IP_1]`, `[MAC_1]`, `[PHONE_1]`, `C:\Users\[USERNAME_1]\...`) while preserving `AADSTS...`, `0x800...`, and PowerShell cmdlets verbatim.
  - `Shift+Click` `🛡️` performs 1-click scrub & clipboard copy; normal click or `Ctrl+Alt+P` opens `PiiScrubberDialog` with live custom-term redaction, redaction count badges, and optional KB formatting (`Format as KB Article` + optional `Polish with Ollama` that receives **only** the already-scrubbed text). Both features are registered in `Ctrl+K` Command Palette (`"Checklist: Suggest Next Troubleshooting Steps"` and `"Privacy: Scrub PII & Export Clean KB Note"`).

---

## 17. Semi-Transparent Animated `IridescentGlassMenu`, Dropdowns & `SelectionMiniBar` (Main + Detached 1:1 Parity)

- **Pure-Python Aurora Backdrop Math (`src/core/glass_menu_fx.py`):** Computes 3 slow-drifting Lissajous aurora orbs (`compute_glass_menu_orbs()`, capped `alpha <= 0.22`) and a continuous neon rim rotation angle (`compute_glass_menu_rim_angle()`) using `DARK_GLASS_MENU_STOPS` with a custom `palette` hook for future themes.
- **Shared Zero-Blur Translucent Glass Surface (`src/ui/components/iridescent_glass_menu.py`):** `paint_iridescent_glass_surface()` paints a frosted dark-glass fill (`rgba(13, 18, 32, 218)`), radial aurora orbs, top-edge sheen, and a `QConicalGradient` neon rim—never `QGraphicsBlurEffect`. `IridescentGlassMenu` uses `WA_TranslucentBackground` and `Popup | FramelessWindowHint | NoDropShadowWindowHint`, overrides `addMenu()` so nested submenus inherit identical styling, detaches/reparents transplanted `QAction` objects in `populate_from_standard_menu()` without embedding temporary `QMenu` widgets, and runs its `33 ms` timer strictly between `showEvent` and `hideEvent`/`closeEvent` (skipped on `offscreen`).
- **Unified Coverage Across Menus, Dropdowns & Popovers:** `IridescentGlassMenu` styles editor/tab/workspace/tray context menus and all toolbar/sidebar/M365 dropdown menus; `GlassComboPopupFilter` (`install_glass_combobox_popup()` / `apply_glass_popups_to_window()`) extends the translucent animated backdrop to `QComboBox` dropdown popups (including `AutoWidthComboBox`); and `SelectionMiniBar` (`src/ui/components/selection_mini_bar.py`) shares the exact same non-focus-stealing translucent glass backdrop and timer lifecycle.
- **Preferences Toggle (`SettingsService` & `SettingsDialog`):** `fx_glass_context_menu_enabled` (default `true`, checkbox **`Animated Translucent Glass Context Menu`**) syncs live across context menus, persistent dropdown menus, `QComboBox` popups, and `SelectionMiniBar` in both `TechPadMainWindow` and `DetachedTicketWindow`.

---

## 18. Local Ollama Right-Click Selection Micro-Skills (`✨ Local AI (Ollama)`)

- **Shared Registry & Native Runtime Contract (`src/core/ollama_actions.py`, `src/services/ollama_action_service.py` & `src/services/ollama_client.py`):**
  - All context-menu actions target native Ollama `POST /api/chat` (`model="qwen3.5:4b"`, `think=False`, `stream=False`, fixed `num_ctx=16384`, loopback `localhost` -> `127.0.0.1` proxy bypass) with static `role: "system"` prompts and typed `OllamaClientError` offline fallbacks.
  - **Selection-Gated Right-Click Submenu (`TechPadEditor.create_custom_context_menu()`):** Appears with **zero** network probe latency only when non-whitespace text is selected across Main Editor, Split View panes, and `DetachedTicketWindow` (single & Split View):
    1. `📝 TL;DR Selection` (`editor_tldr_selection`, `temperature=0.1`): 2–4 crisp `- ` bullets preserving UPNs, hostnames, ticket IDs, and error codes verbatim.
    2. `🔍 Explain Log / NDR / Header` (`editor_explain_log_ndr`, `temperature=0.1`): 3-line `Meaning:` / `Likely Cause:` / `Read-Only Next Check:` breakdown.
    3. `🧹 Clean Email / Teams Thread` (`editor_clean_email_thread`, `temperature=0.1`): strips signatures, disclaimers, and `RE: FW:` clutter into a clean chronological timeline.
    4. `☑️ Convert Selection to Checklists` (`editor_selection_to_checklists`, `temperature=0.0`, `ChecklistConversionResult` JSON schema, max 15 items): inserts native clickable `task://toggle` checkboxes and updates tab progress badges immediately.
- **Undo-Safe Preview Popover & Guardrails (`src/ui/dialogs/ai_selection_preview_dialog.py` & `src/ui/components/ollama_worker.py`):**
  - Every micro-skill runs asynchronously via `OllamaActionWorker` (`request_id` guarded) and renders inside `AiSelectionPreviewDialog` (**Replace Selection**, **Insert Below**, **📋 Copy**, **Cancel**), never auto-mutating the note.
  - Captures `SelectionSnapshot(start, end, original_text)` (`\u2029` -> `\n` normalized) and blocks **Replace Selection** with an amber warning banner if the note changed mid-flight (`is_selection_snapshot_valid()`), while wrapping all applied edits and checklist batches in single-step `beginEditBlock()` / `endEditBlock()` for atomic `Ctrl+Z` undo and resetting `QTextCharFormat` so `https://` anchors never bleed.

---

## 19. Unified Cyber Neon Aurora Pop-Up Chrome, Tab Color Swatch Boxes & `pick_cyber_color`

- **Redesigned Frameless Pop-Up Chrome (`src/ui/components/cyber_popup_chrome.py` & `src/ui/components/backdrop_ripple_painter.py`):**
  - Replaces native OS window title bars on all T-Notes, M365 Launcher, Company Directory, Print Preview (`QPrintPreviewDialog`), and History pop-ups with T-Notes' frameless `CustomTitleBar` (`➖`, `⬜`/`❐`, `❌` emoji buttons) and modal-safe 8-edge/corner drag-resizing.
  - Combines a colorful animated aurora background, cursor-tracking dynamic prism hover gradient, multi-ring chromatic click ripples, animated rainbow gradient title/header text, dynamic neon input borders, semantic color-changing gradient buttons with hover transitions and prism click sweeps, and shiny rotating 360° multicolor frames around the pop-up perimeter, inner cards, and color boxes.
- **Tab Color Boxes in `✏️ Edit Ticket Metadata` (`EditTicketDialog`):** Includes clickable `TAB_COLOR_PALETTE` color swatch boxes + `🎨` Custom Color picker framed in shiny animated glowing multicolor borders with a live tab preview box, updating `TechPadTabWidget.set_tab_color()` identically in both `TechPadMainWindow` and `DetachedTicketWindow`.
- **Cyber Color Picker (`pick_cyber_color`):** Wraps non-native `QColorDialog` (`DontUseNativeDialog`) in full Cyber Neon pop-up chrome with shiny multicolor color wells across toolbar, selection mini-bar, Active Ticket sidebar, template editor, ticket tab colors, and image annotation tools while preserving `QColorDialog.getColor` monkeypatch hooks in unit tests.


---

## 20. Individual Notepad++ Feature Toggles, Document Map & One-Click Presets (Main + Detached 1:1 Parity)

- **Unified Feature Config (`src/core/notepadpp_features_config.py`):** All 10 Notepad++-style editor features are individually toggleable in **⚙️ T-Notes Preferences → `Notepad++ Editor Features`** and persisted in `app_settings` via `SettingsService.get_notepadpp_features_config()` / `save_notepadpp_features_config()` (preserving existing keys `editor_show_line_numbers`, `editor_smart_highlight_enabled`, `editor_auto_wrap_pairs_enabled`, and `autocomplete_enabled`):
  - **Visual Guides:** `Show Left-Side Line Numbers`, `Show Document Map (Minimap)` (right-edge non-destructive `DocumentMapWidget` docked beside the scrollbar, default OFF, click/drag scroll jump, zero idle CPU when disabled), `Smart Occurrence Highlighting`, `Line Bookmarks (Ctrl+F2 / F2)`.
  - **Editing & Triage Tools:** `Text Auto-Completion (Ctrl+Space)` (single source of truth that enables/disables sub-controls in the Auto-Completion group without clearing the saved Custom Dictionary), `Line Operations (Ctrl+D, Sort, Deduplicate)`, `Auto-Wrap Quotes & Brackets`, `Regex Find/Replace & Extract Matching Lines` (hides `.*`, `W`, and `📋 Extract` and falls back to literal find when OFF), `Split-View Diff / Compare (Ctrl+Alt+Shift+D)` (deactivates active diff and hides `⇄` when OFF), and `Column Editor (Alt+C)` (gates shortcut, context menu, and Command Palette entry).
- **One-Click Presets:** Three preset pill buttons (**`⚡ Full Notepad++`**, **`🔍 Log Triage`**, **`🧘 Minimalist`**) plus an automatic non-clickable **`Custom`** status pill update all 10 checkboxes live before Save (canceling leaves persisted settings unchanged).
- **Live Sync & Zero Data Loss:** Saving applies `apply_notepadpp_features_config()` live with zero restart across **both** `TechPadMainWindow` and `DetachedTicketWindow` (single + Split View). Disabling any feature never modifies `QTextDocument` HTML, marks tickets dirty, wipes saved Custom Auto-Completion Dictionary entries, or deletes in-memory `QTextBlockUserData` bookmarks (toggling bookmarks back ON restores them intact).
