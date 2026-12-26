# T-Notes

> Desktop IT technician scratchpad, screenshot annotation studio, and read-only **Microsoft 365 / PowerShell 7** diagnostic workspace built with **PySide6**, **SQLite (WAL + FTS5)**, and **JPEG** media storage.

<p align="center">
  <img src="docs/screenshots/hero.png" alt="T-Notes Split View Workspace — VIP Ticket, Triage Pills, Checklist, CLI Block, Rich Table, Line Numbers & Document Map" width="100%" />
</p>

---

## Table of Contents

1. [Overview](#overview)
2. [Screenshots](#screenshots)
3. [How T-Notes Works (Features & Daily Workflow)](#how-t-notes-works-features--daily-workflow)
4. [How to Use the M365 PowerShell Launcher (`Alt+F8`)](#how-to-use-the-m365-powershell-launcher-altf8)
5. [M365 PowerShell Scripts Audit (All 25 Scripts)](#m365-powershell-scripts-audit-all-25-scripts)
6. [Keyboard Shortcuts](#keyboard-shortcuts)
7. [Prerequisites](#prerequisites)
8. [Installation & Running](#installation--running)
9. [Local Data Locations](#local-data-locations)
10. [Testing & Verification](#testing--verification)
11. [Architecture & Project Structure](#architecture--project-structure)

---

## Overview

**T-Notes** (TechPad) is designed for IT helpdesk technicians, systems administrators, and MSP engineers handling multiple concurrent troubleshooting tickets. Rather than juggling scattered plain text files, external paint apps, browser consoles, and standalone PowerShell windows, T-Notes unifies:

- A **Neon Aurora Glass Dark** rich-text multi-tab scratchpad with live telemetry, SQLite WAL + FTS5 persistence, auto-save debouncing, and Windows System Tray quick-summon (`F8`).
- Built-in technician workflow helpers including **Split View** (`Alt+Z`), an always-on-top **Mini-HUD** (`Alt+T`), a **Quick Command Palette** (`Ctrl+K`), a **Smart Entity Extractor & Tech Quick-Tools** (`Ctrl+Alt+Q`), a billable **Ticket Stopwatch**, and **Bilingual (EN/FR) Client & PSA Summary Formatters**.
- A full-screen **Cyber Neon Studio Image Editor** with non-destructive vector callouts, a translucent neon **Highlighter** (`H`), Paint-style text boxes, rotation/resize handles, zoom/pan, and undo/redo.
- An isolated **M365 PowerShell Launcher** (`Alt+F8`) running **25 contract-validated, read-only PowerShell 7 operations** across 11 Microsoft 365 workloads plus **5 guided multi-step triage workflows** against either **Offline Synthetic** fixtures or **Live Tenants**.

---

## Screenshots

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/m365_launcher.png" alt="M365 PowerShell 7 Launcher in Offline Synthetic Mode" width="100%" /><br />
      <strong>M365 PowerShell 7 Launcher (Offline Synthetic Mode)</strong>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/cyber_neon_studio.png" alt="Cyber Neon Studio Image Editor with vector annotations and layers" width="100%" /><br />
      <strong>Cyber Neon Studio Image Editor</strong>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/company_directory.png" alt="Company Directory with multi-role contacts and quick actions" width="100%" /><br />
      <strong>Company Directory &amp; Multi-Role Contacts</strong>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/taxonomy_metadata.png" alt="Edit Ticket Metadata dialog with 2-tier taxonomy picker" width="100%" /><br />
      <strong>Edit Ticket Metadata &amp; 2-Tier Taxonomy Picker</strong>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/history_fts5.png" alt="Full-page FTS5 History Search with highlighted snippets" width="100%" /><br />
      <strong>Full-Page FTS5 History Search</strong>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/screenshots/detached_window.png" alt="Detached Ticket Window showing 1:1 Dark Cyber Neon Aurora parity" width="100%" /><br />
      <strong>Detached Ticket Window (1:1 Parity)</strong>
    </td>
  </tr>
</table>

---

## How T-Notes Works (Features & Daily Workflow)

### 1. T-Notes Scratchpad Workspace & Visual Motion
- **Multi-Tab Ticket Scratchpads:** Open multiple concurrent tickets across reorderable colored tabs with rainbow hover/press tab glows and matching top-border accents (`Ctrl+T` new tab, double-click tab header to edit ticket number/client/summary). Tab order, active selection, and closed-tab undo (`Ctrl+Shift+T`) are preserved across restarts in SQLite.
- **Side-by-Side Split View (`Alt+Z`):** Edit two ticket scratchpads simultaneously across a draggable horizontal splitter (`Alt+Shift+Z` flips active panes when compressed into compact single-pane mode below 750 px). Drag a tab to the left/right edges to cross-move tickets between panes.
- **Always-on-Top Mini-HUD (`Alt+T`):** Docks T-Notes as a compact `440 px`-wide right-hand overlay pinned above other windows while keeping both top formatting/workflow toolbars visible in responsive compact mode.
- **Background System Tray & Instant Summon (`F8`):** Closing to the tray keeps T-Notes running silently in the background; press `F8` system-wide on Windows to pop it immediately to focus or hide it back.
- **Live Status Bar & Telemetry:** Displays glowing status pills for save state (`● Saved` / `↻ Saving...`), active ticket word/line/checklist/image counts (`lbl_telemetry`), and quick module toggles (`HUD`, `M365 Launcher`/`T-Notes`, `Split`/`Categories`, `History`/`Active Ticket`).
- **Neon Aurora Glass Dark UI:** Glossy multi-stop dark glass toolbars and inputs, preserved rainbow glow around buttons and tabs, animated `2 px` aurora shimmer accent bars, input hover/focus halos, smooth workspace/tab fades, and animated modal entrances.

### 2. Rich-Text Editor, Checklists, Triage Badges & Ticket Stopwatch
- **Formatting & Code Blocks:** Apply Bold/Italic/Underline, text/highlight colors, interactive bullet checklists (`[] ` + `Space`, `Ctrl+Alt+L`, auto-continuing on `Enter`), URL auto-linking (clickable hyperlinks on `Space`/`Enter`), and monospaced dark CLI/PowerShell containers (`Ctrl+Alt+C`).
- **9 Triage Status Pills:** Inject color-coded inline badges via **🏷️ Tag** or `Alt+1`–`Alt+4` (`PASS`, `FAIL`, `WARN`, `INFO`), plus extended workflow pills (`RESOLVED`, `BLOCKED`, `WAITING`, `P1`, `VIP`) searchable via the toolbar menu or Command Palette.
- **In-Note Find & Replace (`Ctrl+F` / `Ctrl+H`):** Floating glass overlay bar with match counter, whole-word/case options, and single/bulk replacement.
- **Built-In Skeletons & Custom Rich Templates:** Insert standard triage structures (**📋 Template**) or create portable rich-text templates with embedded images using `AddTemplateDialog`.
- **Billable Ticket Stopwatch (`⏱️`):** Tracks per-ticket troubleshooting duration in SQLite and displays live minutes right in the tab title (`#INC-101 (14m)`). Uses Win32 `GetLastInputInfo` / `OpenInputDesktop` to auto-pause after workstation lock or 5 minutes of inactivity.

### 3. Technician Productivity Tools (`Ctrl+K` & `Ctrl+Alt+Q`)
- **Quick Command Palette (`Ctrl+K` or `🔍`):** Opens a keyboard-first fuzzy search modal indexing:
  - All open tabs (Primary & Split panes)
  - Core layout & editor actions (New Tab, Split View, HUD, History Drawer, Workspace switch, Summary Formatter)
  - All 9 triage badges and all built-in + custom templates
  - Archived tickets (instant non-destructive restore)
  - Registered M365 operations (switches directly to M365 Launcher and selects the target category & script)
- **Tech Quick-Tools & Smart Entity Extractor (`Ctrl+Alt+Q` or `⚡`):**
  - 2-tab dialog (**Entities & AI Extract** + **IT Generators**) with Main and Detached Window 1:1 parity:
    - Scans the active ticket note for deduplicated **Emails / UPNs**, **GUIDs / Entra Object IDs**, **IPv4 addresses**, **Ticket IDs** (`INC-`, `SR-`, `CHG-`, `PRB-`, `TASK-`, `RITM-`, `TKT-`, `CASE-`), and **URLs**, with 1-click **Copy**, **Insert into Note** (single-step `Ctrl+Z` undo), and **`☁️ Send UPN/GUID to M365 Target`**.
    - Includes an instant offline **`🏢 Company Match Strip`** (auto-matching domains and Tenant GUIDs against the Company Directory with **Assign to Ticket**, **Open 🏢**, **M365 ⚡**, and pre-filled **+ Add Company**), plus optional Local Ollama (`qwen3.5:4b`) actions (`AI Classify & Deep Extract`, `Scan Clipboard` screenshot triage, `Explain Selected`, read-only `PowerShell`/`CMD`/`KQL` drafts, and `EN`/`FR-CA` missing-info follow-ups).
    - Includes instant generators for **cryptographically random Temp Passwords** (`8–64` chars via `secrets`), **UUID v4** strings, and **Local + UTC ISO Timestamps**.

### 4. Image Pipeline & Cyber Neon Studio Image Editor
- **Efficient JPEG Storage (`image://local/<uuid>`):** Pasting screenshots (`Win+Shift+S` / `Ctrl+V`) or dropping image files automatically compresses media to JPEG (quality `85`) stored in SQLite `scratchpad_images` BLOBs—never raw BMP/PNG bloat.
- **Inline Image Manipulation:** Click an image in the note editor to resize via bottom-right corner drag handle or press `Delete`/`Backspace` to remove it; double-click (or right-click → **🖼️ Image Editor**) to launch the full editor.
- **Refined Cyber Neon Studio Image Editor (`ResizeImageDialog`):**
  - Pops up maximized full-screen by default (double-click top bar or `F11` toggles normal `1020×680` mode) with Refined Cyber Neon Aurora dark/light parity: calm dark/light glass surfaces at rest that illuminate on hover/active, clean neutral studio canvas with toggleable blueprint grid (`G`, off by default), and collapsible tabbed right inspector (`F9`).
  - **Two-Row Adaptive Toolbar:**
    - **Row 1 (Tools & Actions):** **↖️ Select (`V`)**, **✏️ Pen (`P`)**, **🖍️ Highlighter (`H`)**, **📏 Line (`L`)**, **➡️ Arrow (`A`)**, **⭕ Circle (`C`)**, **🔲 Rectangle (`R`)**, **🔤 Inline Text (`T`)**, **① Numbered Steps (`N`)**, **🕶️ PII Redact (`X` — Blur / Pixelate / Solid Blackout)**, **🔦 Spotlight (`S`)**, **✂️ Crop / Expand (`K`)**, **🧪 Eyedropper (`I`)**, **🔥 Burn-in Redactions**, **📋 Copy Image (`Ctrl+Shift+C`)**, **💾 Save As (`Ctrl+Shift+S`)**, **◧ Inspector (`F9`)**, **OK** (`Ctrl+Enter`), and **Cancel** (`Esc`).
    - **Row 2 (Context Options & Zoom):** Color swatches + custom picker (`🎨`), active-tool options (stroke width/dashed/opacity, arrow single/double, shape fill/corner radius, inline text font/mono/bold/callout box/bg, step counter, redaction strength, spotlight shape/dim, crop aspect/apply), and **Zoom (`Ctrl+Wheel` cursor-centered 25%–800%, `Fit` `Ctrl+0`, `1:1` `Ctrl+1`, Grid `⊞`)**.
  - **Non-Destructive Re-Editing, Layers & Power Editing:** Lazily stores pristine `original_image_data` + `edit_state_json` in SQLite on first edit (with explicit **🔥 Burn-in Redactions** to permanently remove unredacted pixels). Includes a top-to-bottom **Layers Panel** (visibility eye, lock, drag reorder, z-order), **Shift+Click & Marquee Multi-Select**, **`Ctrl+D` Duplicate**, smart **`Ctrl+V`** overlay image / layer paste, whole-image **Rotate 90° CW/CCW & Flip H/V**, **Padding & Border** controls, layered `Esc` + dirty-close confirmation, and persisted tool defaults.

### 5. Export, Bilingual Summary Formatter & Email
- **Copy Formatted Note (`Ctrl+Shift+C`):** Copies rich HTML with Base64-inlined images and preserved formatting/checklists to the clipboard.
- **Clean PSA / Ticket Export (`Ctrl+Alt+N` & `Ctrl+Alt+E`):** Exports stripped clean Markdown/plain text to the clipboard (`Ctrl+Alt+N`) or writes dated `.txt` notes into `T-Notes/<YYYY-MM-DD>/` (`Ctrl+Alt+E`).
- **Bilingual EN/FR Summary Formatter & Email (`Ctrl+Alt+M`):** Automatically extracts *Issue*, *Troubleshooting*, *Resolution*, *Root Cause*, and *Next Steps* sections in English or French (`SummaryFormatterDialog`) for Client Resolution Emails, Internal PSA Work Notes (with rounded 15-minute billable time), or Escalation Handovers, or launches a pre-filled `mailto:` draft (`Ctrl+Alt+M`).

### 6. History, FTS5 Search, Automated Backups & Startup
- **Full-Text History Drawer (`Alt+H`):** Instant SQLite FTS5 prefix/token search across active and archived tickets, with non-destructive restore to Primary or Split panes.
- **Rolling Online SQLite Backups & ZIP Export:** Daily automated `sqlite3.Connection.backup()` snapshots (7-day retention) under `%LOCALAPPDATA%\TechPad\backups\` and bulk portable ZIP exports (`tickets/*.md` + `images/` + `manifest.json`) via **Settings (`Ctrl+,`)**.
- **Windows Startup (`HKCU`):** Optional silent `--tray` boot configurable in Preferences.

---

## How to Use the M365 PowerShell Launcher (`Alt+F8`)

Switch between **T-Notes** and the **M365 PowerShell Launcher** at any time by clicking **`🪟`** / **`📝`** in the compact bottom-left status bar (`📌` HUD · `🪟` M365 · `◫`/`▭` Split · `🕰️` History Search) or pressing **`Alt+F8`**. Switching automatically saves dirty notes and keeps the current focus ticket open in the right-hand **Active Ticket Sidebar** (using the same live `QTextDocument`, formatting bar, and stopwatch—zero sync lag).

### Workspace Layout (3 Panes)
1. **Left Pane — Category Navigation:** Switch between **📊 Dashboard**, **🏢 Companies & Context**, **11 M365 Operation Categories**, and **⇄ Guided Workflows**.
2. **Center Pane — Operations Workbench:** Contains **Company Selection**, **Authentication & Tenant Context**, **Script Catalog** (with search, risk, and lifecycle filters), typed **Parameters**, **Execution Workspace**, and **Parsed Results**.
3. **Right Pane — Active Ticket Sidebar:** Full live view of the currently focused ticket note where you can click **Insert Result into Ticket** to document diagnostic output immediately.

### Mode A: Offline Synthetic Mode (Safe Local Testing — No Live Tenant Needed)
1. Open the M365 workspace (`Alt+F8`).
2. Click **`🧪 Load Synthetic Snapshot`** (or use **Quick Setup Context** in the Dashboard/Companies card) to load all 25 operations bound to deterministic synthetic fixtures for *Alpine Ski House* (`client@alpine.example`).
3. Browse any category, adjust parameters (e.g., `DaysBack`, `RiskLevel`), click **Run Selected Operation** or **Run Workflow**, and inspect structured JSON/Summary output in **Parsed Results**.

### Mode B: Live Tenant Read-Only Diagnostics (Host-Owned Authentication)
1. **Check Environment Prerequisites:** Ensure **PowerShell 7** (`pwsh` 7.4+) and the read-only Graph/Exchange modules are installed, then switch the top toggle to **Live Pilot** and run **Preflight** to verify module availability.
2. **Select Company & Administrator Profile:** Choose or add a tenant profile (domain, tenant ID, admin UPN) and click **Confirm Company**.
3. **Connect Services via Host-Owned Auth:** Click **Connect Graph** and/or **Connect Exchange Online**. Authentication is owned strictly by the persistent host worker (`pwsh`); individual script files never contain login prompts, credentials, or token storage.
4. **Bind Target User / Object ID:** Type the client email/UPN or Entra Object GUID directly—or while reading a ticket note in T-Notes, press **`Ctrl+Alt+Q`** (`⚡ Tech Quick-Tools`) and click **`☁️ Send UPN/GUID to M365 Target`** to transfer the user's UPN/GUID automatically. Click **Resolve Target** to verify canonical tenant/user identity.
5. **Run Scripts or Guided Workflows:** Execute any individual operation or launch one of the **5 Guided Workflows**; cancel long runs cleanly via **Cancel**, or click **Insert Result into Ticket** to paste formatted findings directly into your active note.

### Guided Multi-Step Workflows (`WORKFLOW_DEFINITIONS`)
| Workflow | Steps Executed in Sequence |
| :--- | :--- |
| **Full User Diagnostic Snapshot (4 Steps)** | `M365.ENTRA.USER_IDENTITY` → `M365.ENTRA.USER_LICENSES` → `M365.ENTRA.USER_SIGNINS` → `M365.EXCHANGE.MAILBOX_SUMMARY` |
| **Security & Access Incident Triage (3 Steps)** | `M365.ENTRA.USER_IDENTITY` → `M365.ENTRA.USER_MFA_AUDIT` → `M365.SECURITY.RISKY_SIGNIN_AUDIT` |
| **Collaboration & Storage Readiness (4 Steps)** | `M365.ENTRA.USER_IDENTITY` → `M365.TEAMS.USER_READINESS` → `M365.SHAREPOINT.ACCESS_DIAGNOSTIC` → `M365.ONEDRIVE.SYNC_AND_STORAGE_DIAGNOSTIC` |
| **Mailbox & Delivery Triage (4 Steps)** | `M365.ENTRA.USER_IDENTITY` → `M365.EXCHANGE.MAILBOX_SUMMARY` → `M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY` → `M365.EXCHANGE.MAILBOX_PERMISSIONS_AUDIT` |
| **Account Lockout & Auth Triage (4 Steps)** | `M365.ENTRA.USER_IDENTITY` → `M365.ENTRA.PASSWORD_AND_ACCOUNT_POSTURE` → `M365.SECURITY.LEGACY_AUTH_AND_LOCKOUT_AUDIT` → `M365.ENTRA.USER_MFA_AUDIT` |

---

## M365 PowerShell Scripts Audit (All 25 Scripts)

Every script under `scripts/m365/` conforms to contract baseline **`tnotes.m365 / 0.3.0`** (`APPROVED — IMPLEMENTATION CONTRACT`), uses typed parameters and host-owned authentication boundaries, enforces Win32 Job Object worker isolation, passes SHA-256 manifest verification (`25 / 25` hashes matched), and runs strictly **`read_only`**:

- **Total Standalone Operations:** `25` across `11` categories (`21` Microsoft Graph, `4` Exchange Online)
- **Risk Profile:** `25 / 25` strictly `read_only` (zero tenant write/mutation scripts)
- **Contract Validation:** `450 / 450` contract package checks pass (`python -B docs/contracts/m365/validation/validate_contract.py`)
- **Manifest Integrity:** `25 / 25` `script_sha256` manifest digests match on-disk `.ps1` files

| Category | Script ID | Title | Service | Graph Scopes / Auth | Risk | Script Path |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `entra-id` | `M365.ENTRA.GROUP_AND_ROLE_MEMBERSHIP` | Audit Entra Group & Directory Role Memberships | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/entra-id/group-role-membership/Get-GroupAndRoleMembership.ps1` |
| `entra-id` | `M365.ENTRA.PASSWORD_AND_ACCOUNT_POSTURE` | Audit Password Age, Policy & Hybrid Sync Posture | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/entra-id/password-account-posture/Get-PasswordAndAccountPosture.ps1` |
| `entra-id` | `M365.ENTRA.USER_IDENTITY` | Get-UserIdentity | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/entra-id/user-identity/Get-UserIdentity.ps1` |
| `entra-id` | `M365.ENTRA.USER_MFA_AUDIT` | Inspect User MFA & Conditional Access Sign-Ins | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/entra-id/user-mfa-audit/Get-UserMfaAudit.ps1` |
| `entra-id` | `M365.ENTRA.USER_SIGNINS` | Get-UserSignIns | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/entra-id/user-signins/Get-UserSignIns.ps1` |
| `exchange-online` | `M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY` | Audit Mailbox Forwarding & Auto-Reply Posture | `ExchangeOnline` | EXO Read-Only RBAC | `read_only` | `scripts/m365/exchange-online/forwarding-auto-reply/Get-MailboxForwardingAndAutoReply.ps1` |
| `exchange-online` | `M365.EXCHANGE.MAILBOX_PERMISSIONS_AUDIT` | Audit Mailbox Delegation & Permissions | `ExchangeOnline` | EXO Read-Only RBAC | `read_only` | `scripts/m365/exchange-online/mailbox-permissions/Get-MailboxPermissionsAudit.ps1` |
| `exchange-online` | `M365.EXCHANGE.MAILBOX_QUOTA_AND_HOLD` | Inspect Mailbox Quota, Archive & Litigation Hold | `ExchangeOnline` | EXO Read-Only RBAC | `read_only` | `scripts/m365/exchange-online/mailbox-quota-hold/Get-MailboxQuotaAndHold.ps1` |
| `exchange-online` | `M365.EXCHANGE.MAILBOX_SUMMARY` | Get-MailboxSummary | `ExchangeOnline` | EXO Read-Only RBAC | `read_only` | `scripts/m365/exchange-online/mailbox-summary/Get-MailboxSummary.ps1` |
| `general` | `M365.GENERAL.SERVICE_READINESS_AUDIT` | Cross-Service Provisioning & Readiness Audit | `Graph` | `LicenseAssignment.Read.All`, `User.Read.All` | `read_only` | `scripts/m365/general/service-readiness/Get-ServiceReadinessAudit.ps1` |
| `general` | `M365.GENERAL.TENANT_USER_OVERVIEW` | Cross-Service User & Tenant Health Overview | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/general/tenant-user-overview/Get-TenantUserOverview.ps1` |
| `intune` | `M365.INTUNE.COMPLIANCE_AND_ENROLLMENT` | Inspect Intune Device Management & Compliance Sign-Ins | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/intune/compliance-enrollment/Get-IntuneComplianceDiagnostic.ps1` |
| `intune` | `M365.INTUNE.DEVICE_INVENTORY_AND_OS_POSTURE` | Inventory Endpoint Devices & OS Posture | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/intune/device-inventory/Get-IntuneDeviceInventory.ps1` |
| `licensing` | `M365.LICENSING.SERVICE_PLAN_AUDIT` | Audit Assigned SKUs & Provisioning Service Plans | `Graph` | `LicenseAssignment.Read.All`, `User.Read.All` | `read_only` | `scripts/m365/licensing/service-plan-audit/Get-ServicePlanAudit.ps1` |
| `licensing` | `M365.ENTRA.USER_LICENSES` | Get-UserLicenses | `Graph` | `LicenseAssignment.Read.All` | `read_only` | `scripts/m365/licensing/user-licenses/Get-UserLicenses.ps1` |
| `onedrive` | `M365.ONEDRIVE.CLIENT_SYNC_SIGNINS` | Audit OneDrive Client Sync Sign-Ins | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/onedrive/client-sync-signins/Get-OneDriveClientSyncSignIns.ps1` |
| `onedrive` | `M365.ONEDRIVE.SYNC_AND_STORAGE_DIAGNOSTIC` | Inspect OneDrive Service Plans & Sync Readiness | `Graph` | `LicenseAssignment.Read.All`, `User.Read.All` | `read_only` | `scripts/m365/onedrive/sync-diagnostic/Get-OneDriveSyncDiagnostic.ps1` |
| `other` | `M365.OTHER.UPN_SMTP_ALIGNMENT` | Verify User UPN & Directory Profile Alignment | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/other/upn-smtp-alignment/Get-UpnSmtpAlignment.ps1` |
| `reports` | `M365.REPORTS.USER_ACCESS_AUDIT_REPORT` | Generate Read-Only User Access & Sign-In Audit Report | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/reports/user-access-audit/Get-UserAccessAuditReport.ps1` |
| `security` | `M365.SECURITY.LEGACY_AUTH_AND_LOCKOUT_AUDIT` | Audit Account Lockouts & Legacy Auth Sign-Ins | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/security/legacy-auth-lockout/Get-LegacyAuthAndLockoutAudit.ps1` |
| `security` | `M365.SECURITY.RISKY_SIGNIN_AUDIT` | Audit Risky Sign-Ins & Authentication Failures | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/security/risky-signins/Get-SecurityRiskySignIns.ps1` |
| `sharepoint` | `M365.SHAREPOINT.ACCESS_DIAGNOSTIC` | Inspect SharePoint Online Access & Sign-In Events | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/sharepoint/access-diagnostic/Get-SharePointAccessDiagnostic.ps1` |
| `sharepoint` | `M365.SHAREPOINT.EXTERNAL_SHARING_AND_GUEST_POSTURE` | Audit External Sharing & Guest B2B Posture | `Graph` | `User.Read.All` | `read_only` | `scripts/m365/sharepoint/external-guest-posture/Get-ExternalSharingAndGuestPosture.ps1` |
| `teams` | `M365.TEAMS.CLIENT_SIGNINS` | Inspect Microsoft Teams Client Sign-In Activity | `Graph` | `AuditLog.Read.All` | `read_only` | `scripts/m365/teams/client-signins/Get-TeamsClientSignIns.ps1` |
| `teams` | `M365.TEAMS.USER_READINESS` | Inspect Teams Licensing & Voice Service Plans | `Graph` | `LicenseAssignment.Read.All`, `User.Read.All` | `read_only` | `scripts/m365/teams/user-readiness/Get-TeamsUserReadiness.ps1` |

---

## Keyboard Shortcuts

All keyboard shortcuts implemented across **T-Notes**, **M365 Launcher**, **Find & Replace**, **Image Editor**, **Command Palette**, **Quick-Tools**, and **Dialogs** are cataloged below. *(Per [`GEMINI.md`](GEMINI.md), every newly assigned or changed shortcut must be kept synchronized here.)*

### Global, Workspace & Window Management
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `F8` | System-Wide (Win32) & App | Summon T-Notes to foreground / toggle window visibility to tray |
| `Alt+F8` | Application-Wide (Main / Detached) | Toggle between active window's ticket scratchpad and its **M365 Launcher** workspace |
| `Alt+T` | Application-Wide | Toggle Always-on-Top **Mini-HUD** docked right-sidebar mode |
| `Alt+Z` | T-Notes Workspace | Toggle side-by-side **Split View** (or compact single-pane switch below 750 px) |
| `Ctrl+Alt+Shift+D` | T-Notes Workspace (Main & Detached Split View) | Toggle **Split-View Diff (`Compare`)** bar (`⇄`), live inline hunk highlights & sync scroll |
| `Ctrl+Shift+N` | T-Notes Workspace & Tab Menu | Detach active ticket into single-process top-level **Detached Ticket Window** |
| `Ctrl+\` / `Alt+Z` | Detached Ticket Window | Toggle inline left-pane ticket picker (`◫ Split`) to mount a ticket into Detached Split |
| `Alt+Shift+Z` | T-Notes (Compact Split) | Switch active editor pane (`Pane 1/2` ↔ `Pane 2/2`) when Split View is narrow |
| `Alt+H` | T-Notes Workspace | Toggle History & FTS5 Archive Side Drawer |
| `Ctrl+Shift+F` | Application-Wide | Open full-page **History Search** workspace and focus search bar |
| `Enter` (in History Search bar) | History Search Page | Run immediate FTS5 search without waiting for debounce |
| `↓` (in History Search bar) | History Search Page | Jump keyboard focus into matching results list |
| `Esc` | History Search Page | Clear active search text, or return to active ticket tabs |
| `Ctrl+K` | Application-Wide (Main & Detached) | Open **Quick Command Palette** (tabs, archive, templates, badges, M365) |
| `Ctrl+Alt+Q` | Application-Wide | Open independent non-modal 8-Tab **Tech Quick-Tools & Smart Entity Extractor** (movable across monitors; maximized by default; `F11` toggles full-screen/`1040×720`) |
| `Ctrl+1` – `Ctrl+8` | Tech Quick-Tools | Switch directly between the 8 Quick-Tools tabs (`Entities`, `Generators`, `Decoders`, `Network/DNS`, `Mail Headers`, `Errors`, `Commands`, `📚Dictionary`) |
| `F1` | Tech Quick-Tools | Open independent non-modal bilingual (`EN`/`FR-CA`) **❔ Help** guide for the active Quick-Tools tab (reuses open Help window) |
| `F11` | Tech Quick-Tools / Help / Preferences | Toggle maximize ↔ normal window size |
| `Esc` | Tech Quick-Tools / Help | Close the active Quick-Tools or Help window |
| `Ctrl+S` | T-Notes Workspace | Force immediate SQLite flush/save of all pending and dirty notes |
| `Ctrl+,` | Application-Wide (Main & Detached) | Open Preferences & Backup Settings dialog (maximized by default; `F11` toggles full-screen/normal) |

### Tab Navigation & Management
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `Ctrl+T` | T-Notes Workspace | Create a new ticket scratchpad tab |
| `Ctrl+Shift+T` | T-Notes Workspace | Re-open / restore the most recently closed (archived) ticket tab |
| `Ctrl+W` / `Ctrl+F4` | T-Notes Workspace | Close (archive) the active ticket tab in the focused pane |
| `Ctrl+Tab` / `Ctrl+PageDown` | T-Notes Workspace | Switch to the next tab in the active pane (wraps around) |
| `Ctrl+Shift+Tab` / `Ctrl+PageUp` | T-Notes Workspace | Switch to the previous tab in the active pane (wraps around) |
| `Ctrl+Shift+PageDown` | T-Notes Workspace | Reorder / slide active tab one slot right |
| `Ctrl+Shift+PageUp` | T-Notes Workspace | Reorder / slide active tab one slot left |
| `Ctrl+1` – `Ctrl+8` | T-Notes Workspace | Jump directly to tab `1`–`8` |
| `Ctrl+9` | T-Notes Workspace | Jump to the last tab in the primary pane |
| `Esc` | Tab Bar Drag | Cancel active tab drag/cross-pane move |

### Rich-Text Editor, Formatting, Checklists & Badges
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `Ctrl+B` | Note & Template Editors | Toggle **Bold** formatting |
| `Ctrl+I` | Note & Template Editors | Toggle *Italic* formatting |
| `Ctrl+U` | Note & Template Editors | Toggle <u>Underline</u> formatting |
| `Ctrl+Alt+X` | Toolbar / Editor | Pick foreground text color |
| `Ctrl+Alt+H` | Toolbar / Editor | Pick text highlight background color |
| `Ctrl+Alt+C` | Toolbar / Editor | Insert or format dark monospace CLI / PowerShell code block |
| `Ctrl+Alt+Shift+T` | Toolbar (`⊞`) / Main & Detached Focused Editor | Insert default `3 × 3` dark-themed rich table with header row (`⊞` opens 8×8 picker) |
| `Tab` / `Shift+Tab` | Editor (Inside Data Table) | Move to next/previous table cell (`Tab` at bottom-right cell appends a styled new row) |
| `Ctrl+A` | Editor (Main & Detached, Single + Split View) | Inside Box (rounded callout, nested frame, or CLI code block): selects box text on 1st press, entire ticket on 2nd press (empty box or outside caret selects entire ticket immediately). Multi-cell data tables keep 3-stage select (`cell → table → ticket`). |
| `Ctrl+Space` | Editor (Main & Detached, Single + Split View) | Trigger Text Auto-Completion (Notepad++-style popup with `User`, `Note`, `Org`, `Tab`, and bilingual EN/FR `IT` suggestions; accepts via `Tab`/`Enter`, `Esc` dismisses) |
| `Ctrl+D` | Editor (Main & Detached, Single + Split View) | Duplicate current line (or all lines spanned by selection) directly below (single `Ctrl+Z` undo) |
| `Ctrl+Shift+Up` / `Ctrl+Shift+Down` | Editor (Main & Detached, Single + Split View) | Move current line (or selected lines) up or down by one line while preserving selection (single `Ctrl+Z` undo) |
| `Ctrl+F2` | Editor (Main & Detached, Single + Split View) | Toggle non-destructive line bookmark (`Ctrl+Click` gutter also toggles; survives Detach/Dock) |
| `F2` / `Shift+F2` | Editor (Main & Detached, Single + Split View) | Jump to next / previous bookmarked line (wraps at EOF/BOF) |
| `Alt+C` | Editor & Command Palette (Main & Detached) | Open **Column Editor** dialog (prefix/suffix, sequential numbering & MSP/PowerShell presets) |
| `Ctrl+Click` | Editor (while TTS Reader playing or paused) | Jump ticket reader playback directly to clicked word (preserves `EN`/`FR` voice & speed; skips hyperlinks, checklists, and images) |
| `Ctrl+Shift+V` | Editor | Paste plain text directly, bypassing HTML/TSV/Markdown table conversion |
| `Ctrl+Alt+L` | Editor & Toolbar | Insert interactive checklist item (`[ ]`) at cursor |
| `[] ` or `- [ ] ` + `Space` | Editor Typing | Auto-convert typed bracket prefix into interactive clickable checkbox |
| `Enter` (on checklist line) | Editor Typing | Continue checklist on next line (or exit checklist when line is empty) |
| `Ctrl+Enter` | Editor / Main & Split Panes | Insert random multi-kaomoji divider line on its own paragraph |
| `Ctrl+Shift+Enter` | Editor / Main & Split Panes | Insert single random kaomoji inline at cursor |
| `---` / `___` / `===` / `***` + `Enter` | Editor Typing (Standalone Line) | Auto-convert into thin solid, thick solid, double, or dotted full-width horizontal divider |
| `F5` | T-Notes Workspace | Insert `[YYYY-MM-DD HH:MM:SS]` current timestamp |
| `Ctrl+Alt+T` | Application-Wide (Main & Detached Focused Editor / Sidebar) | Translate highlighted French text to technical English (Ollama context-aware or offline Argos fallback; `Shift+Click` `🌐` appends below) |
| `Ctrl+Alt+I` | Toolbar / Editor | Open file picker to insert JPEG-compressed image |
| `Alt+1` | Toolbar / Editor | Insert **🟢 PASS** badge |
| `Alt+2` | Toolbar / Editor | Insert **🔴 FAIL** badge |
| `Alt+3` | Toolbar / Editor | Insert **🟡 WARN** badge |
| `Alt+4` | Toolbar / Editor | Insert **ℹ️ INFO** badge |
| `Ctrl++` / `Ctrl+=` / `Shift+Wheel Up` | Editor | Zoom editor text/viewport in |
| `Ctrl+-` / `Shift+Wheel Down` | Editor | Zoom editor text/viewport out |
| `Ctrl+0` | Editor | Reset editor zoom to default |
| `Ctrl+Shift+Wheel` | Editor | Horizontal scrollbar scroll |
| `Delete` / `Backspace` (selected image) | Editor | Remove currently selected embedded image |

### In-Note Find & Replace
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `Ctrl+F` | Editor / Main Window | Open Find bar (or toggle Replace row if already open) |
| `Ctrl+H` | Editor / Main Window | Open Find & Replace bar |
| `Enter` (in Find field) | Find & Replace Bar | Jump to next match |
| `Shift+Enter` (in Find field) | Find & Replace Bar | Jump to previous match |
| `Enter` (in Replace field) | Find & Replace Bar | Replace current match and advance |
| `Esc` | Find & Replace Bar | Close Find & Replace bar and return focus to editor |

### Copy, Export & Email
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `Ctrl+Shift+C` | Toolbar / Editor | Copy formatted rich note + Base64 images of the active note to clipboard |
| `Ctrl+Alt+N` | Toolbar | Copy clean plain-text / Markdown PSA ticket note to clipboard |
| `Ctrl+Alt+E` | Toolbar | Export plain-text active ticket note to `T-Notes/<YYYY-MM-DD>/` |
| `Ctrl+Alt+M` | Toolbar (Main & Detached) | Launch OS default email client draft pre-addressed to your configured Default Email |
| `Ctrl+P` | Application-Wide (`TechPadMainWindow`) & Toolbar (`🖨️`) | Open native **Portrait Print Preview** for the active ticket |
| `Ctrl+Shift+P` | Application-Wide (`TechPadMainWindow`) | Open native **Landscape Print Preview** comparing Primary and Split View panes (status toast if Split View is inactive) |

### Image Editor (Cyber Neon Studio)
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `V` | Image Editor | Activate **Select / Move & Multi-Select** tool |
| `P` | Image Editor | Activate **Neon Pen** freehand tool |
| `H` | Image Editor | Activate **Highlighter** translucent marker tool |
| `L` | Image Editor | Activate **Straight Line** tool |
| `A` | Image Editor | Activate **Arrow** tool (single/double-head) |
| `C` | Image Editor | Activate **Circle / Ellipse** tool |
| `R` | Image Editor | Activate **Rectangle** tool |
| `T` | Image Editor | Activate **Inline On-Canvas Text** tool |
| `N` | Image Editor | Activate **Numbered Step** badge tool (`1`, `2`, `3`…) |
| `X` | Image Editor | Activate **PII Redact** tool (Blur / Pixelate / Solid Blackout) |
| `S` | Image Editor | Activate **Spotlight / Focus Dim** tool |
| `K` | Image Editor | Activate **Interactive Crop / Expand Canvas** tool (`Enter` applies, `Esc` cancels) |
| `I` | Image Editor | Activate **Eyedropper** color picker tool |
| `G` | Image Editor | Toggle viewport **Blueprint Grid** overlay |
| `F9` | Image Editor | Toggle collapsible right **Inspector Sidebar** (Layers / Image & Resize) |
| `Shift+Drag` | Line, Arrow & Highlighter | Snap stroke to horizontal, vertical, or 45° diagonal angle |
| `Shift+Drag` | Rectangle, Circle & Spotlight | Constrain shape to perfect square or circle |
| `Ctrl+R` | Image Editor | Rotate selected annotation (or last item) 90° clockwise |
| `[` / `]` | Image Editor (Selected Item) | Rotate selected item `-15°` counter-clockwise / `+15°` clockwise |
| `Ctrl+]` / `Ctrl+[` | Image Editor (Selected Item) | Bring layer **Forward** / send **Backward** |
| `Ctrl+Shift+]` / `Ctrl+Shift+[` | Image Editor (Selected Item) | Bring layer to **Front** / send to **Back** |
| `Ctrl+D` | Image Editor (Selected Item) | Duplicate selected layer(s) |
| `Ctrl+C` / `Ctrl+V` | Image Editor | Copy selected layer(s); paste external clipboard image as overlay layer or internal layers |
| `Ctrl+Shift+C` | Image Editor | Copy edited image directly to system clipboard |
| `Ctrl+Shift+S` | Image Editor | Save edited image as PNG or JPEG |
| `Ctrl+Enter` (Inline Text) | Image Editor Inline Text | Commit inline text box (`Esc` cancels) |
| `Shift+Drag` (Rotation Handle) | Image Editor (Selected Item) | Snap rotation to 15° increments |
| `Arrow Keys` / `Shift+Arrow Keys` | Image Editor (Selected Item) | Nudge selected annotation(s) by `1 px` / `10 px` |
| `Delete` / `Backspace` | Image Editor (Selected Item) | Remove selected annotation item(s) |
| `Esc` | Image Editor | Layered cancel: inline text → crop → selection → close (with unsaved-edit confirmation) |
| `Ctrl+Z` | Image Editor | Undo last step (up to 40 steps; cleared on Burn-in Redactions) |
| `Ctrl+Y` / `Ctrl+Shift+Z` | Image Editor | Redo undone step |
| `Ctrl++` / `Ctrl+=` / `Ctrl+Wheel Up` | Image Editor | Cursor-centered zoom in (up to 800%) |
| `Ctrl+-` / `Ctrl+Wheel Down` | Image Editor | Cursor-centered zoom out (down to 25%) |
| `Ctrl+0` | Image Editor | **Fit** image to canvas and recenter pan |
| `Ctrl+1` | Image Editor | Zoom to true **`1:1` actual pixels** |
| `Space+Drag` / Middle or Right-Drag | Image Editor | Pan canvas smoothly |
| `F11` (or Double-Click Top Bar) | Image Editor | Toggle maximized full-screen vs. `1020×680` window |

### Command Palette & Modal Dialogs
| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| `↑` / `↓` | Command Palette Search Box | Navigate matching results without leaving search input |
| `Enter` | Command Palette Search Box | Execute highlighted result and close palette |
| `Esc` | Command Palette, Quick-Tools, Summary Formatter | Dismiss / cancel dialog |

| `Ctrl+Alt+T` | Application-Wide (Main & Detached) | Translate highlighted French text to English (`🌐`; `Shift+Click` appends `[EN]` below) |
| `Ctrl+Alt+S` | Application-Wide (Main & Detached) | Open right-side History drawer directly to **Similar Solved Tickets** (`🧭 Similar`) |
| `Ctrl+Alt+D` | Application-Wide (Main & Detached) | Open M365 Launcher (`Alt+F8`) and suggest matching diagnostics for Active Ticket (`⚡`) |
| `Ctrl+Alt+Shift+L` | Application-Wide (Main & Detached) | Append adaptive non-redundant troubleshooting checklist steps (`☑️`) |
| `Ctrl+Alt+P` | Application-Wide (Main & Detached) | Open PII Scrubber & Clean KB Exporter (`🛡️`; `Shift+Click` copies scrubbed note directly) |

---

## Prerequisites

- **Python:** `>= 3.10` (developed and tested on Python 3.14 on Windows)
- **Python Packages:** See [`requirements.txt`](requirements.txt)
  - `PySide6>=6.6.0`
  - `Pillow>=10.0.0`
  - `jsonschema>=4.23,<5`
  - `referencing>=0.35.0`
  - `pytest>=8.0.0` (test suite)
- **Optional — Microsoft 365 Live Tenant Execution:**
  - **PowerShell 7** (`pwsh` 7.4+)
  - Modules (read-only scopes only):
    - `Microsoft.Graph.Authentication >= 2.0.0`
    - `Microsoft.Graph.Users >= 2.0.0`
    - `Microsoft.Graph.Reports >= 2.0.0`
    - `ExchangeOnlineManagement >= 3.4.0`

---

## Installation & Running

```bash
git clone https://github.com/JDecelles1990/T-Notes.git
cd T-Notes
python -m pip install -r requirements.txt
```

Launch the desktop application:

```bash
python -m src.main
```

Alternative launch options:

```bash
python src/main.py          # Direct script launch
python -m src.main --tray   # Start silently / evaluate tray smart-restore
pythonw src/main.py --tray  # Windows GUI-only tray launch (no console window)
```

Launch detached from Antigravity IDE / terminal (Windows — stays open when the IDE closes):

```powershell
.\scripts\launch_tnotes.ps1        # GUI window, detached via pythonw.exe
.\scripts\launch_tnotes.ps1 -Tray  # Silent / tray smart-restore, detached
```

---

## Local Data Locations

- **SQLite Database & Daily Backups:**
  - Windows: `%APPDATA%\T-Notes\techpad.db` (snapshots in `%APPDATA%\T-Notes\backups\`; existing `%LOCALAPPDATA%\TechPad\techpad.db` databases are automatically migrated non-destructively on first launch)
  - macOS / Linux: `~/.t-notes/techpad.db`
- **Plain-Text Ticket Exports (`Ctrl+Alt+E`):** `%APPDATA%\T-Notes\exports\<YYYY-MM-DD>\` in packaged builds, or `T-Notes/<YYYY-MM-DD>/` inside the repository folder when run from source

---

## Building a Standalone Windows Executable

Package T-Notes into a clean `--onedir` windowed bundle (`dist\T-Notes\T-Notes.exe`) with bundled QSS/icon assets, Qt JPEG/PNG plugins, and PowerShell 7 host/operation scripts:

```powershell
.\build.ps1 -InstallPyInstaller
```

Subsequent builds (once PyInstaller is installed):

```powershell
.\build.ps1
```

---

## Testing & Verification

Run the Python unit, contract, and UI integration test suite:

```bash
python -m pytest -q
```

Validate the M365 PowerShell contract package:

```bash
python -B docs/contracts/m365/validation/validate_contract.py
```

---

## Architecture & Project Structure

T-Notes enforces strict separation of concerns across UI (`src/ui/`), Services (`src/services/`), Repositories (`src/repositories/`), and Database (`src/database/`): UI components never issue raw SQL queries, SQLite always runs in WAL mode with foreign keys enforced, and M365 PowerShell operations remain decoupled from PySide6 and SQLite.

```text
T-Notes/
├── assets/
│   ├── icons/                # Application icons
│   ├── m365/                 # Contract pins, empty production catalog, synthetic catalog (25 ops)
│   └── styles/               # Neon Aurora Glass Dark theme QSS stylesheet
├── docs/                     # Architecture specs, DB schema, feature docs, ADRs, M365 contracts
├── prototypes/               # Official M365 PowerShell protocol engine helpers
├── scripts/
│   └── m365/                 # 25 read-only PowerShell 7 operations & persistent worker host
├── src/
│   ├── config.py             # Application data & export paths
│   ├── main.py               # Entry point, DB init, autostart, daily backup, GUI launch
│   ├── core/                 # Constants (triage badges/skeletons), debouncers, Win32 global hotkey
│   ├── database/             # SQLite WAL connection manager, schema, migrations
│   ├── repositories/         # Data access & atomic SQL transactions
│   ├── services/             # Scratchpad, images, sessions, summary formatter, M365, TechToolsService
│   └── ui/
│       ├── main_window.py    # Main shell, workspace switcher, HUD, split view, telemetry bar
│       ├── components/       # Editor, Toolbars, TabWidget, Glow/Aurora effects, Transitions, Find bar
│       ├── dialogs/          # Image Editor + CyberNeonFX, Command Palette, Quick-Tools, Settings, Summary
│       └── m365/             # M365 Launcher workspace, Company/Auth context panel, results viewer
├── tests/                    # Pytest unit, service, contract, Image Editor, and UI integration suites
├── AGENTS.md                 # Architectural boundaries & documentation maintenance rules
├── ARCHITECTURE.md           # High-level layered architecture overview
├── GEMINI.md                 # Agent instructions (contract loading & README shortcut sync rules)
├── pyproject.toml            # Project metadata & pytest configuration
├── README.md                 # App guide, M365 launcher manual, script audit & shortcuts reference
└── requirements.txt          # Python runtime & test dependencies
```

For detailed architecture specifications, database schemas, and ADRs, see [`docs/index.md`](docs/index.md) and [`ARCHITECTURE.md`](ARCHITECTURE.md).
