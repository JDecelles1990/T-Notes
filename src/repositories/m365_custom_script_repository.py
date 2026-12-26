"""Repository for user-added contract-validated custom M365 PowerShell scripts."""

from __future__ import annotations

from typing import Any, Optional

from src.database.connection import DatabaseManager


class M365CustomScriptRepository:
    """Manages atomic SQLite persistence for ``m365_custom_scripts``."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    def list_all(self) -> list[dict[str, Any]]:
        """Return all custom scripts ordered by category and display name."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT script_id, display_name, category_id, provider, target_type,
                   description, relative_path, sha256, created_at, updated_at
            FROM m365_custom_scripts
            ORDER BY category_id ASC, display_name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def list_by_category(self, category_id: str) -> list[dict[str, Any]]:
        """Return custom scripts belonging to a specific M365 Launcher category."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT script_id, display_name, category_id, provider, target_type,
                   description, relative_path, sha256, created_at, updated_at
            FROM m365_custom_scripts
            WHERE category_id = ?
            ORDER BY display_name COLLATE NOCASE ASC
            """,
            (category_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_by_id(self, script_id: str) -> Optional[dict[str, Any]]:
        """Return a single custom script record by ID, or None if not found."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT script_id, display_name, category_id, provider, target_type,
                   description, relative_path, sha256, created_at, updated_at
            FROM m365_custom_scripts
            WHERE script_id = ?
            """,
            (script_id,),
        ).fetchone()
        return dict(row) if row else None

    def upsert(
        self,
        *,
        script_id: str,
        display_name: str,
        category_id: str,
        provider: str,
        target_type: str,
        description: str,
        relative_path: str,
        sha256: str,
        created_at: str,
        updated_at: str,
    ) -> dict[str, Any]:
        """Atomically insert or update a custom script metadata record."""
        conn = self.db.get_connection()
        with conn:
            conn.execute(
                """
                INSERT INTO m365_custom_scripts (
                    script_id, display_name, category_id, provider, target_type,
                    description, relative_path, sha256, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(script_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    category_id = excluded.category_id,
                    provider = excluded.provider,
                    target_type = excluded.target_type,
                    description = excluded.description,
                    relative_path = excluded.relative_path,
                    sha256 = excluded.sha256,
                    updated_at = excluded.updated_at
                """,
                (
                    script_id,
                    display_name.strip(),
                    category_id,
                    provider,
                    target_type,
                    description.strip(),
                    relative_path,
                    sha256,
                    created_at,
                    updated_at,
                ),
            )
        row = self.get_by_id(script_id)
        return row or {
            "script_id": script_id,
            "display_name": display_name.strip(),
            "category_id": category_id,
            "provider": provider,
            "target_type": target_type,
            "description": description.strip(),
            "relative_path": relative_path,
            "sha256": sha256,
            "created_at": created_at,
            "updated_at": updated_at,
        }

    def delete(self, script_id: str) -> bool:
        """Delete a custom script metadata record by ID."""
        conn = self.db.get_connection()
        with conn:
            cursor = conn.execute(
                "DELETE FROM m365_custom_scripts WHERE script_id = ?",
                (script_id,),
            )
            return cursor.rowcount > 0
