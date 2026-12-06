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
