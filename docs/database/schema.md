# Database Schema & Data Dictionary

## 1. Overview
T-Notes uses SQLite 3 with Write-Ahead Logging (`WAL`) mode enabled. The schema separates metadata, rich-text markup, and binary image attachments into dedicated tables to keep queries lightweight and fast.

---

## 2. Table Specifications

### 2.1 `scratchpads`
Stores active and archived ticket records.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Unique identifier for the scratchpad. |
| `ticket_number` | `TEXT` | `NOT NULL` | Ticket reference number (e.g., `INC-4092`, `#10293`). |
| `client_name` | `TEXT` | `DEFAULT ''` | Client, department, or organization display name (kept in sync with `m365_companies.display_name` when linked). |
| `company_id` | `TEXT` | `DEFAULT NULL`, `FOREIGN KEY REFERENCES m365_companies(company_id) ON DELETE SET NULL` | Relational link to the shared MSP company profile driving M365 Launcher auto-selection, Company Directory linking, and rename propagation. |
| `title` | `TEXT` | `DEFAULT ''` | Ticket subject or brief summary. |
| `tags` | `TEXT` | `DEFAULT ''` | Optional comma-separated search tags indexed by FTS5. |
| `content_html` | `TEXT` | `DEFAULT ''` | Full rich-text document HTML markup. |
| `status` | `TEXT` | `DEFAULT 'active' CHECK(status IN ('active', 'archived', 'deleted'))` | State of the ticket. |
| `tab_order` | `INTEGER` | `DEFAULT 0` | Display index in the active tab bar. |
| `elapsed_seconds` | `INTEGER` | `DEFAULT 0` | Cumulative troubleshooting time tracked by stopwatch. |
| `main_contact_id` | `INTEGER` | `DEFAULT NULL` | Optional link to `company_contacts.id` for the ticket's Main Contact. |
| `main_contact_name` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Main Contact display name (preserved if company contact is deleted). |
| `main_contact_email` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Main Contact email / UPN. |
| `main_contact_phone` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Main Contact phone / extension. |
| `creator_same_as_main` | `INTEGER` | `NOT NULL DEFAULT 0` | Boolean flag (`1` when Ticket Creator matches Main Contact). |
| `creator_contact_id` | `INTEGER` | `DEFAULT NULL` | Optional link to `company_contacts.id` for a distinct Ticket Creator. |
| `creator_contact_name` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Ticket Creator display name. |
| `creator_contact_email` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Ticket Creator email / UPN. |
| `creator_contact_phone` | `TEXT` | `NOT NULL DEFAULT ''` | Snapshotted Ticket Creator phone / extension. |
| `archived_at` | `DATETIME` | `DEFAULT NULL` | UTC timestamp when ticket was archived to history. |
| `created_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of ticket creation. |
| `updated_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of last content or metadata modification. |

**Indexes:**
```sql
CREATE INDEX IF NOT EXISTS idx_scratchpads_status_order ON scratchpads(status, tab_order);
CREATE INDEX IF NOT EXISTS idx_scratchpads_company_id ON scratchpads(company_id);
```

---

### 2.2 `scratchpad_images`
Dedicated binary storage for inline and attached screenshot JPEGs.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Unique identifier for the image record. |
| `scratchpad_id` | `INTEGER` | `NOT NULL`, `FOREIGN KEY REFERENCES scratchpads(id) ON DELETE CASCADE` | Parent scratchpad ID. |
| `image_name` | `TEXT` | `NOT NULL` | Unique file name referenced in HTML (e.g. `550e8400.jpg`). |
| `image_data` | `BLOB` | `NOT NULL` | Compressed JPEG binary bytes (quality factor 85). |
| `mime_type` | `TEXT` | `DEFAULT 'image/jpeg'` | MIME type of the stored image. |
| `original_image_data` | `BLOB` | `DEFAULT NULL` | Lazy pristine JPEG source stored on first Image Editor edit for non-destructive re-editing (discarded and replaced on explicit Burn-in Redactions). |
| `edit_state_json` | `TEXT` | `NOT NULL DEFAULT ''` | Versioned JSON (`schema_version = 1`) holding non-destructive transforms (crop, rotate/flip, padding/border) and vector/image annotation layers (visibility, lock, z-order). |
| `ocr_summary` | `TEXT` | `NOT NULL DEFAULT ''` | 1–2 sentence on-demand Vision OCR triage caption (`qwen3.5:4b`). |
| `ocr_text` | `TEXT` | `NOT NULL DEFAULT ''` | Verbatim Vision OCR extracted text, error codes, UPNs, and hostnames. |
| `ocr_model` | `TEXT` | `NOT NULL DEFAULT ''` | Local Ollama model name used for OCR indexing (e.g. `qwen3.5:4b`). |
| `ocr_updated_at` | `TEXT` | `NOT NULL DEFAULT ''` | ISO-8601 UTC timestamp of the last OCR scan. |
| `created_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of image ingestion. |

**Indexes:**
```sql
CREATE UNIQUE INDEX IF NOT EXISTS idx_scratchpad_images_name 
ON scratchpad_images(scratchpad_id, image_name);
```

**Cascade Policy:**
When a scratchpad is deleted via `DELETE FROM scratchpads WHERE id = ?`, SQLite's foreign key engine automatically deletes all corresponding image rows in `scratchpad_images`.

---

### 2.3 `app_session`
Stores workspace state across application restarts as a singleton row (`id = 1`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY CHECK (id = 1)` | Singleton identifier. |
| `active_scratchpad_id` | `INTEGER` | `FOREIGN KEY REFERENCES scratchpads(id) ON DELETE SET NULL` | ID of the focused tab when the app closed. |
| `window_geometry` | `TEXT` | `DEFAULT ''` | Hex-encoded Qt window geometry and position. |
| `window_opacity` | `INTEGER` | `DEFAULT 100` | Window opacity level from 60% to 100%. |
| `history_drawer_open` | `INTEGER` | `DEFAULT 0` | Boolean flag (0 or 1) indicating if the History Drawer was visible. |
| `split_view_active` | `INTEGER` | `DEFAULT 0` | Boolean flag (0 or 1) indicating if Split View mode was active. |
| `split_active_scratchpad_id` | `INTEGER` | `FOREIGN KEY REFERENCES scratchpads(id) ON DELETE SET NULL` | ID of the active/focused tab in the secondary split pane. |
| `primary_scratchpad_ids` | `TEXT` | `DEFAULT ''` | JSON string array of scratchpad IDs in display order for the primary pane. |
| `secondary_scratchpad_ids` | `TEXT` | `DEFAULT ''` | JSON string array of scratchpad IDs in display order for the secondary split pane. |
| `split_sizes` | `TEXT` | `DEFAULT ''` | JSON string array of pixel dimensions for the workspace horizontal splitter (`[width_left, width_right]`). |
| `updated_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of last session sync. |

---

### 2.4 `app_settings`
Stores persistent user preferences as key-value pairs.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `key` | `TEXT` | `PRIMARY KEY` | Configuration key (e.g. `ticket_prefix`, `auto_save_delay_ms`). |
| `value` | `TEXT` | `NOT NULL` | String representation of the setting value. |

**Standard Keys:**
- `ticket_prefix`: Default ticket prefix for new tabs (default: `INC-`).
- `auto_save_delay_ms`: Debounced write delay in milliseconds (default: `1500`).
- `jpeg_quality`: Screenshot JPEG compression factor (default: `85`).
- `close_tab_action`: Close button workflow (`prompt` vs `archive`).
- `window_opacity`: Saved default opacity level (default: `100`).
- `autostart_enabled`: Whether T-Notes registers in Windows HKCU Startup (default: `true`).
- `smart_restore_enabled`: Whether Smart Restore restores previous window/tray state on boot (default: `true`).
- `iridescent_fx_enabled`: Whether the animated iridescent caret and matching scrollbars are active (default: `true`).
- `guideit_executable_path`: Optional path to `GuideIT_Master.exe` for detached `📖 Open in GuideIT` launches.
- `guideit_taxonomy_export_path`: Optional read-only path to GuideIT Master's `taxonomy_export.json` (`guideit.taxonomy.v1`) for live taxonomy sync.
- `img_editor_*`: Persisted Image Editor Studio defaults (`img_editor_color`, `img_editor_stroke_width`, `img_editor_font_size`, `img_editor_font_family`, `img_editor_redact_mode`, `img_editor_redact_strength`, `img_editor_show_grid`, `img_editor_inspector_collapsed`, `img_editor_shape_fill_mode`, `img_editor_opacity`, `img_editor_stroke_style`, `img_editor_corner_radius`, `img_editor_arrow_style`, `img_editor_spotlight_dim`).

---

### 2.5 `custom_templates`
Stores user-defined rich-text note templates with embedded formatting and images.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Unique identifier for the custom template. |
| `title` | `TEXT` | `NOT NULL UNIQUE` | Unique title shown in the Template dropdown menu. |
| `content_html` | `TEXT` | `NOT NULL DEFAULT ''` | Self-contained rich-text HTML markup with embedded Base64 JPEG images. |
| `created_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of template creation. |
| `updated_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of last template edit. |

### 2.5b `builtin_template_overrides`
Stores optional user edits for the 3 built-in ticket skeleton templates (`Standard Incident Triage`, `Quick Triage / Quick Fix`, `Maintenance & Change Plan`) without mutating `custom_templates` or losing factory defaults.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `builtin_key` | `TEXT` | `PRIMARY KEY` | Canonical built-in skeleton key in `TICKET_SKELETONS`. |
| `title` | `TEXT` | `NOT NULL` | Customized display title shown in the Template menu and Command Palette. |
| `content_html` | `TEXT` | `NOT NULL DEFAULT ''` | Self-contained rich-text HTML override with embedded Base64 JPEG images. |
| `updated_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | UTC timestamp of last override edit. |

Deleting a row from `builtin_template_overrides` restores that built-in template to its original default title and content.

**Repository Access:**
Managed via `TemplateRepository` (`src/repositories/template_repository.py`) adhering to atomic transaction boundaries (`with connection:`).

---

### 2.6 `m365_directory_meta`
Tracks optimistic concurrency revision and update timestamp for the persistent M365 customer company directory (`id = 1` singleton).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY CHECK (id = 1)` | Singleton identifier. |
| `revision` | `INTEGER` | `NOT NULL DEFAULT 1` | Monotonic directory revision incremented on persisted changes. |
| `updated_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 timestamp of last directory commit. |

---

### 2.7 `m365_companies`
Stores shared MSP company profiles and non-secret M365 customer tenant metadata (`company_id`, shortcode, language, tenant GUID, verified domains, contact details, non-secret environment references in `metadata_json`, VIP flag). Name-only ticket clients leave `tenant_id` and `primary_domain` empty (`''`). **Never stores credentials, passwords, MFA seeds, or OAuth/MSAL tokens** (`keeper_folder_ref` stores a non-secret pointer label only).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `company_id` | `TEXT` | `PRIMARY KEY` | Stable UUIDv4 identifier for the company profile. |
| `display_name` | `TEXT` | `NOT NULL` | Customer organization name (`idx_m365_companies_name_ci` unique `COLLATE NOCASE`). |
| `shortcode` | `TEXT` | `NOT NULL DEFAULT ''` | Short customer mnemonic/code (e.g. `CONTOSO`). |
| `language` | `TEXT` | `NOT NULL DEFAULT 'FR-CA'` | Primary service language (`FR-CA`, `EN-CA`, or `Bilingual`). |
| `tenant_id` | `TEXT` | `NOT NULL DEFAULT ''` | Optional Microsoft Entra tenant GUID (`idx_m365_companies_tenant_nonempty` unique when non-empty). |
| `primary_domain` | `TEXT` | `NOT NULL DEFAULT ''` | Optional primary verified domain (synthetic `.example`/`.invalid` domains excluded from DB). |
| `onmicrosoft_domain` | `TEXT` | `NOT NULL DEFAULT ''` | Optional default `<tenant>.onmicrosoft.com` domain. |
| `identity_mode` | `TEXT` | `NOT NULL DEFAULT ''` | Directory identity model (`Cloud-Only`, `Hybrid AD Sync`, or empty). |
| `additional_verified_domains_json` | `TEXT` | `NOT NULL DEFAULT '[]'` | JSON array of secondary verified domains. |
| `preferred_administrator_id` | `TEXT` | `NULL` | Optional default administrator record UUID. |
| `preferred_cloud` | `TEXT` | `NOT NULL DEFAULT 'Global'` | Cloud environment name. |
| `contact_name` | `TEXT` | `NOT NULL DEFAULT ''` | Primary MSP technical or escalation contact name. |
| `contact_email` | `TEXT` | `NOT NULL DEFAULT ''` | Primary contact email address. |
| `contact_phone` | `TEXT` | `NOT NULL DEFAULT ''` | Primary contact phone number. |
| `notes` | `TEXT` | `NOT NULL DEFAULT ''` | Non-secret support notes and environment gotchas. |
| `metadata_json` | `TEXT` | `NOT NULL DEFAULT '{}'` | JSON object holding non-secret MSP overview/environment fields (`licensing_summary`, `defender_ca_notes`, `authorized_approvers`, `vip_users`, `escalation_rules`, `ninja_org`, `halopsa_id`, `cipp_ref`, `keeper_folder_ref`, `vpn_info`, `onprem_servers`, `firewall_isp`, `backup_platform`, plus mirrored contact fields). |
| `is_vip` | `INTEGER` | `NOT NULL DEFAULT 0` | Boolean VIP priority flag (`0` or `1`). |
| `created_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 creation timestamp. |
| `updated_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 modification timestamp. |

**Indexes:**
```sql
CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_name_ci
ON m365_companies(display_name COLLATE NOCASE);

CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_tenant_nonempty
ON m365_companies(tenant_id) WHERE tenant_id != '';
```

**Repository & Service Access:**
Managed atomically via `M365CompanyRepository` (`src/repositories/m365_company_repository.py`) and exposed to Notes/UI via `CompanyService` (`src/services/company_service.py`) and to M365 tenant workflows via `PersistentCompanyDirectory` (`src/services/m365_company_store.py`).

---

### 2.8 `m365_administrators`
Stores saved administrator UPNs and optional display labels belonging to a company (`ON DELETE CASCADE`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `administrator_id` | `TEXT` | `PRIMARY KEY` | Stable UUIDv4 identifier for the administrator record. |
| `company_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY REFERENCES m365_companies(company_id) ON DELETE CASCADE` | Owning company ID. |
| `upn` | `TEXT` | `NOT NULL` | Administrator UPN (`UNIQUE(company_id, upn COLLATE NOCASE)`). |
| `display_label` | `TEXT` | `NOT NULL DEFAULT ''` | Optional display label (informational only; grants no RBAC). |

**Repository Access:**
Managed atomically via `M365CompanyRepository` (`src/repositories/m365_company_repository.py`) and bridged cleanly into UI/services via `PersistentCompanyDirectory` (`src/services/m365_company_store.py`).

### 2.9 `taxonomy_nodes` & `ticket_taxonomy`
Stores the editable 4-axis troubleshooting taxonomy (`platform`, `domain`, `symptom`, `resolution`) seeded from `src/database/taxonomy_seed.json` (version 2: 5 `platform::*` tags, 9 GuideIT domains / 28 subject tags including `07_macOS_Mobile_MDM::macos`, 7 symptoms, 8 resolutions, plus 15 inactive `legacy_nodes` preserving historical assignments) and links archived/active tickets to taxonomy nodes (`ON DELETE CASCADE`).

- `taxonomy_nodes`: `id`, `slug` (`UNIQUE`), `axis` (`platform` | `domain` | `symptom` | `resolution`), `label`, `parent_slug` (`FOREIGN KEY -> taxonomy_nodes(slug) ON DELETE SET NULL`), `aliases_json`, `sort_order`, `is_active`, `is_custom` (`0` = seeded, `1` = user-created custom tag, idempotently migrated in `init_database()`), `created_at`, `updated_at`. Indexed via `idx_taxonomy_nodes_axis`. Legacy databases missing `'platform'` in `CHECK(axis IN (...))` are safely rebuilt in `_ensure_taxonomy_platform_axis()` preserving primary-key `id` values.
- `ticket_taxonomy`: `(ticket_id, node_id)` composite `PRIMARY KEY` referencing `scratchpads(id) ON DELETE CASCADE` and `taxonomy_nodes(id) ON DELETE CASCADE`, with `source`, `confidence`, and `assigned_at`. Indexed via `idx_ticket_taxonomy_node`.

---

### 2.10 `scratchpad_embeddings`
Stores unit-normalized `float32` semantic embedding vectors generated by the local background Ollama indexer (`qwen3-embedding:0.6b`) for **Related Past Notes** cosine dot-product lookup (`ON DELETE CASCADE`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `scratchpad_id` | `INTEGER` | `PRIMARY KEY REFERENCES scratchpads(id) ON DELETE CASCADE` | Owning scratchpad ID. |
| `model` | `TEXT` | `NOT NULL` | Embedding model identifier (e.g., `qwen3-embedding:0.6b`). |
| `dims` | `INTEGER` | `NOT NULL` | Vector dimension count. |
| `content_hash` | `TEXT` | `NOT NULL` | Deterministic 16-byte `blake2b` digest of title + plain text for stale-write prevention. |
| `vector` | `BLOB` | `NOT NULL` | L2-normalized IEEE-754 little-endian `float32` vector bytes. |
| `updated_at` | `TEXT` | `NOT NULL DEFAULT (datetime('now', 'localtime'))` | Local timestamp when the vector was stored. |

Indexed via `idx_scratchpad_embeddings_model` on `(model)` and managed strictly via `EmbeddingRepository` (`src/repositories/embedding_repository.py`).

---

### 2.11 `company_contacts`
Stores normalized multi-role non-secret contact records linked to `m365_companies` (`ON DELETE CASCADE`). One person may hold 0–5 roles simultaneously in `roles_json` (`main_contact`, `ticket_creator`, `supervisor_1_tech`, `supervisor_2_perms`, `vip`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Unique contact identifier. |
| `company_id` | `TEXT` | `NOT NULL`, `FOREIGN KEY REFERENCES m365_companies(company_id) ON DELETE CASCADE` | Owning company UUID. |
| `full_name` | `TEXT` | `NOT NULL DEFAULT ''` | Contact full name. |
| `email` | `TEXT` | `NOT NULL DEFAULT ''` | Lowercased email / UPN (used for `Copy Email`, `⚡ M365` target handoff, and Summary `mailto:` pre-fill). |
| `phone` | `TEXT` | `NOT NULL DEFAULT ''` | Optional phone / extension. |
| `job_title` | `TEXT` | `NOT NULL DEFAULT ''` | Optional job title / department. |
| `notes` | `TEXT` | `NOT NULL DEFAULT ''` | Optional non-secret contact notes / availability. |
| `roles_json` | `TEXT` | `NOT NULL DEFAULT '[]'` | JSON array of canonical role IDs from `src/core/contacts_model.py`. |
| `created_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 creation timestamp. |
| `updated_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 modification timestamp. |

Indexed via `idx_company_contacts_company_id` on `(company_id)` and managed strictly via `CompanyContactRepository` (`src/repositories/company_contact_repository.py`). Deleting a contact clears dangling `main_contact_id` / `creator_contact_id` references on `scratchpads` while preserving snapshotted `*_name`, `*_email`, and `*_phone` values on historical tickets.

---

### 2.12 `m365_skill_versions`
Stores immutable version history for the editable M365 PowerShell Launcher scripting skill (`SKILL.md`). Version `1` is auto-seeded from the bundled default at `assets/m365/skills/m365-powershell-launcher/SKILL.md`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Row identifier. |
| `version_number` | `INTEGER` | `NOT NULL UNIQUE` | Strictly increasing sequential version number (`1`, `2`, `3`, ...). |
| `content` | `TEXT` | `NOT NULL` | LF-normalized UTF-8 Markdown content of `SKILL.md`. |
| `change_note` | `TEXT` | `NOT NULL DEFAULT ''` | Optional user note describing the revision or restore origin. |
| `sha256` | `TEXT` | `NOT NULL` | Lowercase SHA-256 hex digest of UTF-8 normalized `content`. |
| `is_bundled_default` | `INTEGER` | `NOT NULL DEFAULT 0` | `1` for rows seeded or reset from the bundled default skill. |
| `created_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 creation timestamp (`Z`). |

Indexed via `idx_m365_skill_versions_num` on `(version_number DESC)` and managed via `M365SkillRepository` (`src/repositories/m365_skill_repository.py`).

---

### 2.13 `m365_custom_scripts`
Stores metadata and SHA-256 integrity pins for user-added, contract-validated read-only PowerShell 7 (`.ps1`) scripts saved under `%APPDATA%\T-Notes\custom_m365_scripts\` (never inside `scripts/m365/` or `_MEIPASS`).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `script_id` | `TEXT` | `PRIMARY KEY` | Filename-safe ASCII lowercase slug (`[a-z0-9_]`). |
| `display_name` | `TEXT` | `NOT NULL` | Human-readable label shown in the M365 Launcher list. |
| `category_id` | `TEXT` | `NOT NULL` | One of the 11 official M365 Launcher operation category IDs. |
| `provider` | `TEXT` | `NOT NULL CHECK(provider IN ('graph', 'exo'))` | Required service provider (`graph` or `exo`). |
| `target_type` | `TEXT` | `NOT NULL DEFAULT 'user'` | Expected target kind (`user`, `tenant`, `mailbox`, `group`, `device`). |
| `description` | `TEXT` | `NOT NULL DEFAULT ''` | Optional technician description and tooltip. |
| `relative_path` | `TEXT` | `NOT NULL` | Relative POSIX path under `custom_m365_scripts/` (`<category_id>/<script_id>.ps1`). |
| `sha256` | `TEXT` | `NOT NULL` | Lowercase SHA-256 hex digest verified before every execution. |
| `created_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 creation timestamp (`Z`). |
| `updated_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 modification timestamp (`Z`). |

Indexed via `idx_m365_custom_scripts_category` on `(category_id, display_name COLLATE NOCASE)` and managed via `M365CustomScriptRepository` (`src/repositories/m365_custom_script_repository.py`).

---

## 3. SQLite PRAGMA Configuration

Every connection initialized by `DatabaseManager` runs the following PRAGMAs:

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

- **WAL Mode (`PRAGMA journal_mode = WAL;`):** Reads and writes do not block each other, preventing UI micro-stutters during debounced background saves.
- **Foreign Keys (`PRAGMA foreign_keys = ON;`):** Enforces referential integrity and activates `ON DELETE CASCADE`.
- **Busy Timeout (`PRAGMA busy_timeout = 5000;`):** Pauses for up to 5 seconds if the database is busy instead of throwing an immediate `sqlite3.OperationalError: database is locked`.

---

## 4. Migration Strategy & Version History

Database migrations are managed idempotently in `src/database/migrations.py`. On startup, `init_database(db_manager)` executes `schema.sql` and checks existing table pragmas to safely upgrade existing installations without data loss:

### 4.1 Implemented Migrations

1. **`app_session` Column Migration (`window_opacity`)**:
   - *Problem:* In earlier versions, `app_session` lacked `window_opacity`. Inserting the singleton row on older databases raised `sqlite3.OperationalError: table app_session has no column named window_opacity`.
   - *Resolution:* Before executing the singleton `INSERT OR IGNORE`, `init_database` inspects `PRAGMA table_info(app_session)`. If missing, it executes:
     ```sql
     ALTER TABLE app_session ADD COLUMN window_opacity INTEGER DEFAULT 100;
     ```

2. **`scratchpads` Time Tracking Columns (`elapsed_seconds`, `archived_at`)**:
   - *Problem:* The stopwatch and audit log system requires persistent tracking of active troubleshooting seconds and archival timestamps.
   - *Resolution:* Inspects `PRAGMA table_info(scratchpads)` and conditionally applies:
     ```sql
     ALTER TABLE scratchpads ADD COLUMN elapsed_seconds INTEGER DEFAULT 0;
     ALTER TABLE scratchpads ADD COLUMN archived_at DATETIME;
     ```

3. **`scratchpad_fts` External Content Rebuild**:
   - *Problem:* Early iterations of the FTS schema indexed a legacy column `content_text`. When updated to `content_html`, calling FTS index rebuild commands resulted in `no such column: T.content_text`.
   - *Resolution:* Inspects `SELECT sql FROM sqlite_master WHERE name = 'scratchpad_fts'`. If `content_text` is detected:
     - Drops existing triggers `scratchpads_ai`, `scratchpads_ad`, `scratchpads_au`.
     - Drops legacy virtual table `scratchpad_fts`.
     - Recreates `scratchpad_fts` referencing `content_html`.
     - Recreates synchronization triggers.
     - Runs `INSERT INTO scratchpad_fts(scratchpad_fts) VALUES('rebuild');`.

4. **Settings Singleton & Defaults**:
   - Populates missing keys into `app_settings` via `INSERT OR IGNORE` (`auto_save_delay_ms=1500`, `jpeg_quality=85`, `ticket_prefix=INC-`, `close_tab_action=prompt`, `window_opacity=100`).

5. **M365 Directory Metadata Singleton (`m365_directory_meta`)**:
   - Ensures the `m365_companies`, `m365_administrators`, and `m365_directory_meta` tables exist idempotently and initializes row `id = 1` in `m365_directory_meta` via `INSERT OR IGNORE`.

6. **Versioned History FTS5 & Taxonomy Migration (`PRAGMA user_version = 3`, `history_tickets_fts`, `taxonomy_nodes`, `ticket_taxonomy`)**:
   - Invokes `migrate_history_fts(conn)` (`src/database/history_fts.py`) which creates a timestamped `*.pre_fts_migration.bak` backup before upgrading non-empty file DBs, runs inside `BEGIN IMMEDIATE ... COMMIT` (full `ROLLBACK` on error), adds missing `tags` / `archived_at` columns, backfills blank `archived_at` timestamps on archived tickets, creates `history_tickets_fts` (`tokenize='unicode61 remove_diacritics 2'`, `prefix='2 3'`) backed by `scratchpads` with `history_tickets_ai` / `history_tickets_ad` / `history_tickets_au` triggers (verified free of nested base-table `UPDATE` triggers), runs `rebuild`, creates/upserts the 3-axis taxonomy tables from `taxonomy_seed.json` without wiping user assignments, and sets `PRAGMA user_version = 3`.

7. **Optional Local Semantic Embeddings Migration (`PRAGMA user_version = 4`, `ticket_embeddings`)**:
   - Invokes `migrate_semantic_embeddings(conn)` (`src/database/semantic_search.py`), creating a one-time `*.pre_embeddings_migration.bak` backup on non-empty file DBs, enabling `WAL` + `busy_timeout=5000`, creating `ticket_embeddings` (`ticket_id PRIMARY KEY REFERENCES scratchpads(id) ON DELETE CASCADE`, `model_id`, `dim`, `content_hash`, `vector` IEEE-754 little-endian `float32` BLOB, `updated_at`) with index `idx_ticket_embeddings_model_id`, seeding `semantic_*` defaults in `app_settings`, and setting `PRAGMA user_version = 4`.

8. **Local AI Scratchpad Embeddings (`scratchpad_embeddings` & `app_settings`)**:
   - Idempotently creates `scratchpad_embeddings` and `idx_scratchpad_embeddings_model` inside `init_database()` (`src/database/migrations.py`) and seeds `ai_vram_profile = 'gpu16k_cpu_embed'` and `ai_indexing_paused = 'false'` in `app_settings` via `INSERT OR IGNORE`, preserving all existing tables (including `ticket_embeddings`).

9. **On-Demand Screenshot Vision OCR (`scratchpad_images` & `scratchpad_images_ocr_fts`)**:
   - `_migrate_screenshot_ocr_fts()` in `src/database/migrations.py` inspects `PRAGMA table_info(scratchpad_images)` and adds missing `ocr_summary`, `ocr_text`, `ocr_model`, and `ocr_updated_at` columns (`TEXT NOT NULL DEFAULT ''`), creates `scratchpad_images_ocr_fts` (`unicode61 remove_diacritics 2`, `prefix='2 3'`) plus `scratchpad_images_ocr_ai` / `ad` / `au` triggers, and rebuilds the FTS index on creation.

10. **Multi-Role Company & Per-Ticket Contacts (`company_contacts` & `scratchpads` additive columns)**:
    - `_migrate_company_and_ticket_contacts()` in `src/database/migrations.py` creates `company_contacts` (`idx_company_contacts_company_id`), adds the 9 nullable/defaulted per-ticket contact columns to `scratchpads` via `PRAGMA table_info(scratchpads)`, and idempotently backfills non-empty legacy `m365_companies` contact fields (`contact_name`/`email`/`phone`, `metadata_json.authorized_approvers`, `metadata_json.vip_users`) into `company_contacts` without modifying or dropping any legacy columns.

11. **M365 Skill Version History & Custom `.ps1` Scripts (`m365_skill_versions`, `m365_custom_scripts`)**:
    - `_migrate_m365_skills_and_custom_scripts()` in `src/database/migrations.py` idempotently creates `m365_skill_versions` (`idx_m365_skill_versions_num`) and `m365_custom_scripts` (`idx_m365_custom_scripts_category`) for versioned `SKILL.md` editing and user-added contract-validated `.ps1` scripts.

---

## 5. Adding Future Migrations

If new tables or columns are introduced:
1. Add standard DDL to `src/database/schema.sql`.
2. Add safe `PRAGMA table_info` checks and `ALTER TABLE ... ADD COLUMN` statements in `src/database/migrations.py`.
3. Wrap all migration steps inside the atomic transaction block (`with conn:`).
4. Validate with automated migration tests in `tests/test_database.py`.


## Atomic note persistence (data-integrity candidate)

No schema migration is required. `ScratchpadRepository.save_content_with_images`
owns one `BEGIN IMMEDIATE` transaction for the ticket HTML/timestamp, referenced
JPEG upserts and removal of unreferenced images for that ticket. It rejects an
ambient transaction and missing ticket/image references. The connection context
commits once or rolls everything back, including FTS trigger effects. Existing
WAL, foreign keys and busy timeout remain enabled. Independent repository CRUD
methods must not be called inside this unit of work because they commit separately.
Synthetic fault tests cover HTML, image insert, cleanup and commit denial. SQLite
online backup/restore tests check integrity, foreign keys and HTML/BLOB consistency;
no production database is opened, migrated or copied by this task.
