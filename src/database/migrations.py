"""Database migration and initialization utilities."""

import sqlite3
from pathlib import Path
from src.core.paths import resource_path
from src.database.connection import DatabaseManager
from src.database.history_fts import migrate_history_fts
from src.database.semantic_search import migrate_semantic_embeddings


def init_database(db_manager: DatabaseManager) -> None:
    """Initializes the database schema, runs migrations, and ensures required rows exist."""
    schema_path = resource_path("src", "database", "schema.sql")
    if not schema_path.is_file():
        schema_path = Path(__file__).resolve().parent / "schema.sql"
    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = db_manager.get_connection()
    with conn:
        conn.executescript(schema_sql)

        # 1. Migration: Ensure window_opacity and split view session columns exist on older databases BEFORE inserting
        pragma_cols = [r[1] for r in conn.execute("PRAGMA table_info(app_session);").fetchall()]
        if "window_opacity" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN window_opacity INTEGER DEFAULT 100;")
        if "split_view_active" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN split_view_active INTEGER DEFAULT 0;")
        if "split_active_scratchpad_id" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN split_active_scratchpad_id INTEGER;")
        if "primary_scratchpad_ids" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN primary_scratchpad_ids TEXT DEFAULT '';")
        if "secondary_scratchpad_ids" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN secondary_scratchpad_ids TEXT DEFAULT '';")
        if "split_sizes" not in pragma_cols:
            conn.execute("ALTER TABLE app_session ADD COLUMN split_sizes TEXT DEFAULT '';")

        # 2. Migration: Ensure elapsed_seconds, archived_at, and tags columns exist on scratchpads
        scratchpad_cols = [r[1] for r in conn.execute("PRAGMA table_info(scratchpads);").fetchall()]
        if "elapsed_seconds" not in scratchpad_cols:
            conn.execute("ALTER TABLE scratchpads ADD COLUMN elapsed_seconds INTEGER DEFAULT 0;")
        if "archived_at" not in scratchpad_cols:
            conn.execute("ALTER TABLE scratchpads ADD COLUMN archived_at DATETIME;")
        if "tags" not in scratchpad_cols:
            conn.execute("ALTER TABLE scratchpads ADD COLUMN tags TEXT DEFAULT '';")

        # 3. Migration: Migrate legacy scratchpad_fts if it was created with old 'content_text' column
        fts_row = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'scratchpad_fts';").fetchone()
        if fts_row and "content_text" in fts_row[0]:
            conn.execute("DROP TRIGGER IF EXISTS scratchpads_ai;")
            conn.execute("DROP TRIGGER IF EXISTS scratchpads_ad;")
            conn.execute("DROP TRIGGER IF EXISTS scratchpads_au;")
            conn.execute("DROP TABLE IF EXISTS scratchpad_fts;")
            conn.execute("""
                CREATE VIRTUAL TABLE scratchpad_fts USING fts5(
                    ticket_number,
                    client_name,
                    title,
                    content_html,
                    content='scratchpads',
                    content_rowid='id'
                );
            """)
            conn.execute("""
                CREATE TRIGGER scratchpads_ai AFTER INSERT ON scratchpads BEGIN
                  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
                  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
                END;
            """)
            conn.execute("""
                CREATE TRIGGER scratchpads_ad AFTER DELETE ON scratchpads BEGIN
                  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
                  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
                END;
            """)
            conn.execute("""
                CREATE TRIGGER scratchpads_au AFTER UPDATE ON scratchpads BEGIN
                  INSERT INTO scratchpad_fts(scratchpad_fts, rowid, ticket_number, client_name, title, content_html)
                  VALUES('delete', old.id, old.ticket_number, coalesce(old.client_name, ''), coalesce(old.title, ''), coalesce(old.content_html, ''));
                  INSERT INTO scratchpad_fts(rowid, ticket_number, client_name, title, content_html)
                  VALUES (new.id, new.ticket_number, coalesce(new.client_name, ''), coalesce(new.title, ''), coalesce(new.content_html, ''));
                END;
            """)

        # 4. Ensure session singleton row exists
        conn.execute("""
            INSERT OR IGNORE INTO app_session (id, active_scratchpad_id, window_geometry, window_opacity, history_drawer_open)
            VALUES (1, NULL, '', 100, 0);
        """)

        # 5. Populate default settings in app_settings table
        default_settings = [
            ("auto_save_delay_ms", "1500"),
            ("jpeg_quality", "85"),
            ("ticket_prefix", "INC-"),
            ("close_tab_action", "prompt"),
            ("window_opacity", "100"),
            ("autostart_enabled", "true"),
            ("smart_restore_enabled", "true"),
            ("semantic_search_enabled", "false"),
            ("semantic_ollama_url", "http://127.0.0.1:11434"),
            ("semantic_embedding_model", "bge-m3"),
            ("semantic_search_mode", "exact"),
            ("ai_vram_profile", "gpu16k_cpu_embed"),
            ("ai_indexing_paused", "false"),
            ("iridescent_fx_enabled", "true"),
        ]
        for key, val in default_settings:
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?);",
                (key, val),
            )

        # 6. Synchronize FTS5 index with scratchpads table
        try:
            conn.execute("INSERT INTO scratchpad_fts(scratchpad_fts) VALUES('rebuild');")
        except sqlite3.OperationalError:
            pass

        # 7. Ensure custom_templates table exists
        conn.execute("""
            CREATE TABLE IF NOT EXISTS custom_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL UNIQUE,
                content_html TEXT NOT NULL DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # 8. Ensure M365 directory metadata singleton row exists
        conn.execute("""
            INSERT OR IGNORE INTO m365_directory_meta (id, revision, updated_at)
            VALUES (1, 1, datetime('now'));
        """)

    # 8b. Migrate m365_companies to allow optional tenant_id/primary_domain + MSP contact/VIP fields
    _migrate_m365_companies(conn)

    # 8c. Ensure scratchpads.company_id FK exists and backfill exact case-insensitive matches
    _migrate_scratchpads_company_link(conn)

    # 9. Apply versioned history FTS5 migration, sync triggers, and initial backfill
    migrate_history_fts(conn)
    with conn:
        tax_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(taxonomy_nodes);").fetchall()}
        if tax_cols and "is_custom" not in tax_cols:
            conn.execute("ALTER TABLE taxonomy_nodes ADD COLUMN is_custom INTEGER NOT NULL DEFAULT 0;")
    # 10. Apply versioned semantic embeddings migration (PRAGMA user_version = 4)
    migrate_semantic_embeddings(conn)
    # 11. Ensure scratchpad_embeddings table exists idempotently for Local AI Related Notes
    with conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scratchpad_embeddings (
                scratchpad_id INTEGER PRIMARY KEY REFERENCES scratchpads(id) ON DELETE CASCADE,
                model TEXT NOT NULL,
                dims INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                vector BLOB NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_scratchpad_embeddings_model ON scratchpad_embeddings(model);"
        )

    # 12. Ensure additive scratchpad_images Vision OCR columns & companion FTS5 index exist
    _migrate_screenshot_ocr_fts(conn)


def _migrate_screenshot_ocr_fts(conn: sqlite3.Connection) -> None:
    """Idempotently add Vision OCR columns to scratchpad_images and sync scratchpad_images_ocr_fts."""
    with conn:
        img_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpad_images);").fetchall()}
        if not img_cols:
            return
        for col in ("ocr_summary", "ocr_text", "ocr_model", "ocr_updated_at"):
            if col not in img_cols:
                conn.execute(f"ALTER TABLE scratchpad_images ADD COLUMN {col} TEXT NOT NULL DEFAULT '';")

        fts_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'scratchpad_images_ocr_fts';"
        ).fetchone() is not None

        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS scratchpad_images_ocr_fts USING fts5(
                ocr_summary,
                ocr_text,
                content='scratchpad_images',
                content_rowid='id',
                tokenize='unicode61 remove_diacritics 2',
                prefix='2 3'
            );
            """
        )

        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS scratchpad_images_ocr_ai
            AFTER INSERT ON scratchpad_images BEGIN
                INSERT INTO scratchpad_images_ocr_fts(rowid, ocr_summary, ocr_text)
                VALUES (new.id, coalesce(new.ocr_summary, ''), coalesce(new.ocr_text, ''));
            END;
            """
        )

        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS scratchpad_images_ocr_ad
            AFTER DELETE ON scratchpad_images BEGIN
                INSERT INTO scratchpad_images_ocr_fts(scratchpad_images_ocr_fts, rowid, ocr_summary, ocr_text)
                VALUES ('delete', old.id, coalesce(old.ocr_summary, ''), coalesce(old.ocr_text, ''));
            END;
            """
        )

        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS scratchpad_images_ocr_au
            AFTER UPDATE OF ocr_summary, ocr_text ON scratchpad_images BEGIN
                INSERT INTO scratchpad_images_ocr_fts(scratchpad_images_ocr_fts, rowid, ocr_summary, ocr_text)
                VALUES ('delete', old.id, coalesce(old.ocr_summary, ''), coalesce(old.ocr_text, ''));
                INSERT INTO scratchpad_images_ocr_fts(rowid, ocr_summary, ocr_text)
                VALUES (new.id, coalesce(new.ocr_summary, ''), coalesce(new.ocr_text, ''));
            END;
            """
        )

        if not fts_exists:
            conn.execute("INSERT INTO scratchpad_images_ocr_fts(scratchpad_images_ocr_fts) VALUES('rebuild');")


def _migrate_scratchpads_company_link(conn: sqlite3.Connection) -> None:
    """Idempotently adds scratchpads.company_id FK and backfills matching m365_companies links."""
    scratch_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpads);").fetchall()}
    if not scratch_cols:
        return

    with conn:
        if "company_id" not in scratch_cols:
            conn.execute(
                "ALTER TABLE scratchpads ADD COLUMN company_id TEXT DEFAULT NULL "
                "REFERENCES m365_companies(company_id) ON DELETE SET NULL;"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_scratchpads_company_id ON scratchpads(company_id);"
        )

        has_companies = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'm365_companies';"
            ).fetchone()
            is not None
        )
        if has_companies:
            conn.execute(
                """
                UPDATE scratchpads
                SET company_id = (
                    SELECT c.company_id FROM m365_companies c
                    WHERE c.display_name = scratchpads.client_name COLLATE NOCASE
                    LIMIT 1
                )
                WHERE (company_id IS NULL OR company_id = '')
                  AND trim(COALESCE(client_name, '')) != ''
                  AND EXISTS (
                      SELECT 1 FROM m365_companies c
                      WHERE c.display_name = scratchpads.client_name COLLATE NOCASE
                  );
                """
            )


def _migrate_m365_companies(conn: sqlite3.Connection) -> None:
    """Rebuilds legacy m365_companies once to allow empty tenant/domain and adds MSP fields."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'm365_companies';"
    ).fetchone()
    if row is None:
        return

    table_sql = str(row[0] or "")
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(m365_companies);").fetchall()}
    needs_rebuild = "tenant_id text not null unique" in table_sql.lower() or (
        "unique" in table_sql.lower().split("tenant_id")[1].split(",")[0]
        if "tenant_id" in table_sql.lower()
        else False
    )

    if needs_rebuild:
        c_shortcode = "COALESCE(shortcode, '')" if "shortcode" in cols else "''"
        c_language = "COALESCE(language, 'FR-CA')" if "language" in cols else "'FR-CA'"
        c_onmicrosoft = "COALESCE(onmicrosoft_domain, '')" if "onmicrosoft_domain" in cols else "''"
        c_identity = "COALESCE(identity_mode, '')" if "identity_mode" in cols else "''"
        c_name = "COALESCE(contact_name, '')" if "contact_name" in cols else "''"
        c_email = "COALESCE(contact_email, '')" if "contact_email" in cols else "''"
        c_phone = "COALESCE(contact_phone, '')" if "contact_phone" in cols else "''"
        c_metadata = "COALESCE(metadata_json, '{}')" if "metadata_json" in cols else "'{}'"
        c_vip = "COALESCE(is_vip, 0)" if "is_vip" in cols else "0"
        fk_was_on = bool(conn.execute("PRAGMA foreign_keys;").fetchone()[0])
        conn.execute("PRAGMA foreign_keys = OFF;")
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE m365_companies_new (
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
                    """
                )
                conn.execute(
                    f"""
                    INSERT INTO m365_companies_new (
                        company_id, display_name, shortcode, language, tenant_id, primary_domain,
                        onmicrosoft_domain, identity_mode,
                        additional_verified_domains_json, preferred_administrator_id,
                        preferred_cloud, contact_name, contact_email, contact_phone,
                        notes, metadata_json, is_vip, created_at, updated_at
                    )
                    SELECT
                        company_id, display_name, {c_shortcode}, {c_language}, COALESCE(tenant_id, ''), COALESCE(primary_domain, ''),
                        {c_onmicrosoft}, {c_identity},
                        COALESCE(additional_verified_domains_json, '[]'), preferred_administrator_id,
                        COALESCE(preferred_cloud, 'Global'), {c_name}, {c_email}, {c_phone},
                        COALESCE(notes, ''), {c_metadata}, {c_vip}, created_at, updated_at
                    FROM m365_companies;
                    """
                )
                conn.execute("DROP TABLE m365_companies;")
                conn.execute("ALTER TABLE m365_companies_new RENAME TO m365_companies;")
                conn.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_name_ci
                    ON m365_companies(display_name COLLATE NOCASE);
                    """
                )
                conn.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_tenant_nonempty
                    ON m365_companies(tenant_id) WHERE tenant_id != '';
                    """
                )
        finally:
            conn.execute(f"PRAGMA foreign_keys = {'ON' if fk_was_on else 'OFF'};")
        return

    with conn:
        if "shortcode" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN shortcode TEXT NOT NULL DEFAULT '';")
        if "language" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN language TEXT NOT NULL DEFAULT 'FR-CA';")
        if "onmicrosoft_domain" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN onmicrosoft_domain TEXT NOT NULL DEFAULT '';")
        if "identity_mode" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN identity_mode TEXT NOT NULL DEFAULT '';")
        if "contact_name" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN contact_name TEXT NOT NULL DEFAULT '';")
        if "contact_email" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN contact_email TEXT NOT NULL DEFAULT '';")
        if "contact_phone" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN contact_phone TEXT NOT NULL DEFAULT '';")
        if "metadata_json" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}';")
        if "is_vip" not in cols:
            conn.execute("ALTER TABLE m365_companies ADD COLUMN is_vip INTEGER NOT NULL DEFAULT 0;")
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_name_ci
            ON m365_companies(display_name COLLATE NOCASE);
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_m365_companies_tenant_nonempty
            ON m365_companies(tenant_id) WHERE tenant_id != '';
            """
        )
