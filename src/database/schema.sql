-- TechPad SQLite Schema

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Main ticket scratchpad records
CREATE TABLE IF NOT EXISTS scratchpads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_number TEXT NOT NULL,
    client_name TEXT DEFAULT '',
    company_id TEXT DEFAULT NULL REFERENCES m365_companies(company_id) ON DELETE SET NULL,
    title TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    content_html TEXT DEFAULT '',
    status TEXT DEFAULT 'active' CHECK(status IN ('active', 'archived', 'deleted')),
    tab_order INTEGER DEFAULT 0,
    elapsed_seconds INTEGER DEFAULT 0,
    main_contact_id INTEGER DEFAULT NULL,
    main_contact_name TEXT NOT NULL DEFAULT '',
    main_contact_email TEXT NOT NULL DEFAULT '',
    main_contact_phone TEXT NOT NULL DEFAULT '',
    creator_same_as_main INTEGER NOT NULL DEFAULT 0,
    creator_contact_id INTEGER DEFAULT NULL,
    creator_contact_name TEXT NOT NULL DEFAULT '',
    creator_contact_email TEXT NOT NULL DEFAULT '',
    creator_contact_phone TEXT NOT NULL DEFAULT '',
    archived_at DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_scratchpads_status_order ON scratchpads(status, tab_order);

-- Binary storage for inline and attached images
CREATE TABLE IF NOT EXISTS scratchpad_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scratchpad_id INTEGER NOT NULL,
    image_name TEXT NOT NULL,
    image_data BLOB NOT NULL,
    mime_type TEXT DEFAULT 'image/jpeg',
    original_image_data BLOB DEFAULT NULL,
    edit_state_json TEXT NOT NULL DEFAULT '',
    ocr_summary TEXT NOT NULL DEFAULT '',
    ocr_text TEXT NOT NULL DEFAULT '',
    ocr_model TEXT NOT NULL DEFAULT '',
    ocr_updated_at TEXT NOT NULL DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(scratchpad_id) REFERENCES scratchpads(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_scratchpad_images_name 
ON scratchpad_images(scratchpad_id, image_name);

-- Application session persistence
CREATE TABLE IF NOT EXISTS app_session (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    active_scratchpad_id INTEGER,
    window_geometry TEXT DEFAULT '',
    window_opacity INTEGER DEFAULT 100,
    history_drawer_open INTEGER DEFAULT 0,
    split_view_active INTEGER DEFAULT 0,
    split_active_scratchpad_id INTEGER,
    primary_scratchpad_ids TEXT DEFAULT '',
    secondary_scratchpad_ids TEXT DEFAULT '',
    split_sizes TEXT DEFAULT '',
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(active_scratchpad_id) REFERENCES scratchpads(id) ON DELETE SET NULL,
    FOREIGN KEY(split_active_scratchpad_id) REFERENCES scratchpads(id) ON DELETE SET NULL
);

-- Application user preferences & settings
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Full-Text Search virtual table for instant search across all tickets
CREATE VIRTUAL TABLE IF NOT EXISTS scratchpad_fts USING fts5(
    ticket_number,
    client_name,
    title,
    content_html,
    content='scratchpads',
    content_rowid='id'
);

-- Triggers for FTS5 synchronization
CREATE TRIGGER IF NOT EXISTS scratchpads_ai AFTER INSERT ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
END;

CREATE TRIGGER IF NOT EXISTS scratchpads_ad AFTER DELETE ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
END;

CREATE TRIGGER IF NOT EXISTS scratchpads_au AFTER UPDATE ON scratchpads BEGIN
  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
END;

-- Custom user templates
CREATE TABLE IF NOT EXISTS custom_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL UNIQUE,
    content_html TEXT NOT NULL DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- User overrides for built-in ticket skeleton templates
CREATE TABLE IF NOT EXISTS builtin_template_overrides (
    builtin_key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content_html TEXT NOT NULL DEFAULT '',
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Non-secret M365 customer tenant profiles (zero credentials/tokens)
CREATE TABLE IF NOT EXISTS m365_directory_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    revision INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS m365_companies (
    company_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    shortcode TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'FR-CA',
    tenant_id TEXT NOT NULL DEFAULT '',
    primary_domain TEXT NOT NULL DEFAULT '',
    onmicrosoft_domain TEXT NOT NULL DEFAULT '',
    identity_mode TEXT NOT NULL DEFAULT '',
    additional_verified_domains_json TEXT NOT NULL DEFAULT '[]',
    preferred_administrator_id TEXT,
    preferred_cloud TEXT NOT NULL DEFAULT 'Global',
    contact_name TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    contact_phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    is_vip INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_name_ci
ON m365_companies(display_name COLLATE NOCASE);

CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_tenant_nonempty
ON m365_companies(tenant_id) WHERE tenant_id != '';

CREATE TABLE IF NOT EXISTS m365_administrators (
    administrator_id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL,
    upn TEXT NOT NULL,
    display_label TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(company_id) REFERENCES m365_companies(company_id) ON DELETE CASCADE,
    UNIQUE(company_id, upn COLLATE NOCASE)
);

-- Multi-role contacts belonging to a company (non-secret)
CREATE TABLE IF NOT EXISTS company_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id TEXT NOT NULL REFERENCES m365_companies(company_id) ON DELETE CASCADE,
    full_name TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    job_title TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    roles_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_company_contacts_company_id
ON company_contacts(company_id);

-- 3-Axis Technical Troubleshooting Taxonomy
CREATE TABLE IF NOT EXISTS taxonomy_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    axis TEXT NOT NULL CHECK(axis IN ('domain', 'symptom', 'resolution')),
    label TEXT NOT NULL,
    parent_slug TEXT,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(parent_slug) REFERENCES taxonomy_nodes(slug) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_taxonomy_nodes_axis ON taxonomy_nodes(axis, sort_order);

CREATE TABLE IF NOT EXISTS ticket_taxonomy (
    ticket_id INTEGER NOT NULL,
    node_id INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    confidence REAL NOT NULL DEFAULT 1.0,
    assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(ticket_id, node_id),
    FOREIGN KEY(ticket_id) REFERENCES scratchpads(id) ON DELETE CASCADE,
    FOREIGN KEY(node_id) REFERENCES taxonomy_nodes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_ticket_taxonomy_node ON ticket_taxonomy(node_id, ticket_id);

-- Optional local semantic embeddings for Hybrid FTS5 + Vector RRF search
CREATE TABLE IF NOT EXISTS ticket_embeddings (
    ticket_id INTEGER PRIMARY KEY REFERENCES scratchpads(id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ticket_embeddings_model_id ON ticket_embeddings(model_id);

-- Local AI background embeddings for Related Past Notes cosine similarity
CREATE TABLE IF NOT EXISTS scratchpad_embeddings (
    scratchpad_id INTEGER PRIMARY KEY REFERENCES scratchpads(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    dims INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_scratchpad_embeddings_model ON scratchpad_embeddings(model);

-- Versioned M365 PowerShell scripting skill history (SKILL.md)
CREATE TABLE IF NOT EXISTS m365_skill_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_number INTEGER NOT NULL UNIQUE,
    content TEXT NOT NULL,
    change_note TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL,
    is_bundled_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_m365_skill_versions_num
ON m365_skill_versions(version_number DESC);

-- User-added contract-validated custom M365 PowerShell scripts
CREATE TABLE IF NOT EXISTS m365_custom_scripts (
    script_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    category_id TEXT NOT NULL,
    provider TEXT NOT NULL CHECK(provider IN ('graph', 'exo')),
    target_type TEXT NOT NULL DEFAULT 'user',
    description TEXT NOT NULL DEFAULT '',
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_m365_custom_scripts_category
ON m365_custom_scripts(category_id, display_name COLLATE NOCASE);
