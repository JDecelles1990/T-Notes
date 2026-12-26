"""Repository for versioned M365 PowerShell scripting skill (SKILL.md) storage."""

from __future__ import annotations

from typing import Any, Optional

from src.database.connection import DatabaseManager


class M365SkillRepository:
    """Manages atomic SQLite persistence for ``m365_skill_versions``."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    def list_versions(self) -> list[dict[str, Any]]:
        """Return all skill versions ordered newest-first."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT id, version_number, content, change_note, sha256,
                   is_bundled_default, created_at
            FROM m365_skill_versions
            ORDER BY version_number DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def get_latest(self) -> Optional[dict[str, Any]]:
        """Return the highest-numbered skill version, or None if empty."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT id, version_number, content, change_note, sha256,
                   is_bundled_default, created_at
            FROM m365_skill_versions
            ORDER BY version_number DESC
            LIMIT 1
            """
        ).fetchone()
        return dict(row) if row else None

    def get_by_version_number(self, version_number: int) -> Optional[dict[str, Any]]:
        """Return a specific skill version by its sequential version number."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT id, version_number, content, change_note, sha256,
                   is_bundled_default, created_at
            FROM m365_skill_versions
            WHERE version_number = ?
            """,
            (int(version_number),),
        ).fetchone()
        return dict(row) if row else None

    def insert_new_version(
        self,
        content: str,
        change_note: str,
        sha256: str,
        *,
        is_bundled_default: bool = False,
        created_at: str,
    ) -> dict[str, Any]:
        """Atomically allocate ``MAX(version_number) + 1`` and insert a new version row."""
        conn = self.db.get_connection()
        with conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version_number), 0) + 1 FROM m365_skill_versions"
            ).fetchone()
            next_num = int(row[0]) if row else 1
            cursor = conn.execute(
                """
                INSERT INTO m365_skill_versions (
                    version_number, content, change_note, sha256,
                    is_bundled_default, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    next_num,
                    content,
                    change_note.strip(),
                    sha256,
                    1 if is_bundled_default else 0,
                    created_at,
                ),
            )
            inserted_id = int(cursor.lastrowid)
        return {
            "id": inserted_id,
            "version_number": next_num,
            "content": content,
            "change_note": change_note.strip(),
            "sha256": sha256,
            "is_bundled_default": 1 if is_bundled_default else 0,
            "created_at": created_at,
        }
