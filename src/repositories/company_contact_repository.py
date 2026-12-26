"""Repository for normalized multi-role company contacts in SQLite."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Optional

from src.core.contacts_model import (
    CompanyContact,
    normalize_roles,
    sanitize_contact_fields,
)
from src.database.connection import DatabaseManager


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CompanyContactRepository:
    """Atomic CRUD for company_contacts with safe ticket snapshot preservation on delete."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    @staticmethod
    def _has_table(conn: sqlite3.Connection, table_name: str) -> bool:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?;",
                (table_name,),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _row_to_contact(row) -> CompanyContact:
        raw_roles = row["roles_json"] or "[]"
        try:
            parsed = json.loads(raw_roles)
            roles = normalize_roles(parsed if isinstance(parsed, list) else ())
        except (ValueError, TypeError):
            roles = ()
        return CompanyContact(
            id=int(row["id"]),
            company_id=str(row["company_id"]),
            full_name=str(row["full_name"] or ""),
            email=str(row["email"] or ""),
            phone=str(row["phone"] or ""),
            job_title=str(row["job_title"] or ""),
            notes=str(row["notes"] or ""),
            roles=roles,
            created_at=str(row["created_at"] or ""),
            updated_at=str(row["updated_at"] or ""),
        )

    def list_for_company(self, company_id: str) -> list[CompanyContact]:
        """Lists all contacts for a company ordered alphabetically by name (then email)."""
        cid = str(company_id or "").strip()
        if not cid:
            return []
        conn = self.db.get_connection()
        if not self._has_table(conn, "company_contacts"):
            return []
        rows = conn.execute(
            """
            SELECT id, company_id, full_name, email, phone, job_title, notes,
                   roles_json, created_at, updated_at
            FROM company_contacts
            WHERE company_id = ?
            ORDER BY CASE WHEN trim(full_name) != '' THEN full_name ELSE email END COLLATE NOCASE ASC, id ASC
            """,
            (cid,),
        ).fetchall()
        return [self._row_to_contact(r) for r in rows]

    def get_by_id(self, contact_id: int) -> Optional[CompanyContact]:
        """Retrieves a single contact by primary key."""
        if contact_id is None:
            return None
        conn = self.db.get_connection()
        if not self._has_table(conn, "company_contacts"):
            return None
        row = conn.execute(
            """
            SELECT id, company_id, full_name, email, phone, job_title, notes,
                   roles_json, created_at, updated_at
            FROM company_contacts
            WHERE id = ?
            """,
            (int(contact_id),),
        ).fetchone()
        return self._row_to_contact(row) if row else None

    def upsert(self, contact: CompanyContact) -> CompanyContact:
        """Validates and atomically inserts or updates a company_contacts record."""
        cid = str(contact.company_id or "").strip()
        if not cid:
            raise ValueError("Company ID is required for a contact.")

        cleaned = sanitize_contact_fields(
            full_name=contact.full_name,
            email=contact.email,
            phone=contact.phone,
            job_title=contact.job_title,
            notes=contact.notes,
            roles=contact.roles,
        )
        roles_json = json.dumps(list(cleaned["roles"]), ensure_ascii=False)
        now = _utc_now()
        conn = self.db.get_connection()

        with conn:
            if contact.id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO company_contacts (
                        company_id, full_name, email, phone, job_title, notes,
                        roles_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cid,
                        cleaned["full_name"],
                        cleaned["email"],
                        cleaned["phone"],
                        cleaned["job_title"],
                        cleaned["notes"],
                        roles_json,
                        contact.created_at or now,
                        now,
                    ),
                )
                saved_id = int(cursor.lastrowid)
            else:
                saved_id = int(contact.id)
                cur = conn.execute(
                    """
                    UPDATE company_contacts
                    SET company_id = ?,
                        full_name = ?,
                        email = ?,
                        phone = ?,
                        job_title = ?,
                        notes = ?,
                        roles_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        cid,
                        cleaned["full_name"],
                        cleaned["email"],
                        cleaned["phone"],
                        cleaned["job_title"],
                        cleaned["notes"],
                        roles_json,
                        now,
                        saved_id,
                    ),
                )
                if cur.rowcount == 0:
                    raise ValueError(f"Contact ID {saved_id} not found.")

        saved = self.get_by_id(saved_id)
        assert saved is not None
        return saved

    def delete(self, contact_id: int) -> bool:
        """Atomically deletes a contact while preserving snapshotted details on tickets."""
        if contact_id is None:
            return False
        cid = int(contact_id)
        conn = self.db.get_connection()
        if not self._has_table(conn, "company_contacts"):
            return False

        with conn:
            row = conn.execute(
                "SELECT id, full_name, email, phone FROM company_contacts WHERE id = ?",
                (cid,),
            ).fetchone()
            if row is None:
                return False

            snap_name = str(row["full_name"] or "")
            snap_email = str(row["email"] or "")
            snap_phone = str(row["phone"] or "")

            if self._has_table(conn, "scratchpads"):
                scols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpads);").fetchall()}
                if {"main_contact_id", "main_contact_name", "main_contact_email", "main_contact_phone"}.issubset(scols):
                    conn.execute(
                        """
                        UPDATE scratchpads
                        SET main_contact_name = CASE WHEN trim(main_contact_name) = '' THEN ? ELSE main_contact_name END,
                            main_contact_email = CASE WHEN trim(main_contact_email) = '' THEN ? ELSE main_contact_email END,
                            main_contact_phone = CASE WHEN trim(main_contact_phone) = '' THEN ? ELSE main_contact_phone END,
                            main_contact_id = NULL
                        WHERE main_contact_id = ?
                        """,
                        (snap_name, snap_email, snap_phone, cid),
                    )
                if {"creator_contact_id", "creator_contact_name", "creator_contact_email", "creator_contact_phone"}.issubset(scols):
                    conn.execute(
                        """
                        UPDATE scratchpads
                        SET creator_contact_name = CASE WHEN trim(creator_contact_name) = '' THEN ? ELSE creator_contact_name END,
                            creator_contact_email = CASE WHEN trim(creator_contact_email) = '' THEN ? ELSE creator_contact_email END,
                            creator_contact_phone = CASE WHEN trim(creator_contact_phone) = '' THEN ? ELSE creator_contact_phone END,
                            creator_contact_id = NULL
                        WHERE creator_contact_id = ?
                        """,
                        (snap_name, snap_email, snap_phone, cid),
                    )

            conn.execute("DELETE FROM company_contacts WHERE id = ?", (cid,))
        return True
