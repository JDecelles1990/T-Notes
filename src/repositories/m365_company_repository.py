"""Repository for non-secret M365 customer tenant profiles and admin UPN hints."""

from datetime import datetime, timezone
import json
from typing import Any, Optional

from src.database.connection import DatabaseManager


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class M365CompanyRepository:
    """Owns SQLite persistence for M365 company profiles and administrator hints."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def get_revision(self) -> int:
        """Return the current optimistic concurrency revision of the directory."""
        conn = self.db.get_connection()
        row = conn.execute("SELECT revision FROM m365_directory_meta WHERE id = 1").fetchone()
        return int(row["revision"]) if row else 1

    def has_companies(self) -> bool:
        """Return True if at least one real company profile is stored in SQLite."""
        conn = self.db.get_connection()
        row = conn.execute("SELECT 1 FROM m365_companies LIMIT 1").fetchone()
        return row is not None

    def load_all(self) -> tuple[int, list[dict[str, Any]]]:
        """Load the stored revision and all persisted non-secret company records."""
        conn = self.db.get_connection()
        rev_row = conn.execute("SELECT revision FROM m365_directory_meta WHERE id = 1").fetchone()
        revision = int(rev_row["revision"]) if rev_row else 1

        comp_rows = conn.execute(
            """
            SELECT company_id, display_name, tenant_id, primary_domain,
                   additional_verified_domains_json, preferred_administrator_id,
                   preferred_cloud, contact_name, contact_email, contact_phone,
                   notes, is_vip, created_at, updated_at
            FROM m365_companies
            ORDER BY display_name COLLATE NOCASE ASC, company_id ASC
            """
        ).fetchall()

        admin_rows = conn.execute(
            """
            SELECT administrator_id, company_id, upn, display_label
            FROM m365_administrators
            ORDER BY upn COLLATE NOCASE ASC, administrator_id ASC
            """
        ).fetchall()

        admins_by_company: dict[str, list[dict[str, str]]] = {}
        for row in admin_rows:
            admins_by_company.setdefault(row["company_id"], []).append(
                {
                    "administrator_id": row["administrator_id"],
                    "upn": row["upn"],
                    "display_label": row["display_label"] or "",
                }
            )

        companies: list[dict[str, Any]] = []
        for row in comp_rows:
            try:
                domains = json.loads(row["additional_verified_domains_json"] or "[]")
            except ValueError:
                domains = []
            companies.append(
                {
                    "company_id": row["company_id"],
                    "display_name": row["display_name"],
                    "tenant_id": row["tenant_id"],
                    "primary_domain": row["primary_domain"],
                    "additional_verified_domains": tuple(domains),
                    "administrators": admins_by_company.get(row["company_id"], []),
                    "preferred_administrator_id": row["preferred_administrator_id"],
                    "preferred_cloud": row["preferred_cloud"],
                    "contact_name": row["contact_name"] or "",
                    "contact_email": row["contact_email"] or "",
                    "contact_phone": row["contact_phone"] or "",
                    "notes": row["notes"] or "",
                    "is_vip": bool(row["is_vip"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            )
        return revision, companies

    def _bump_revision(self, conn, expected_revision: Optional[int]) -> int:
        row = conn.execute("SELECT revision FROM m365_directory_meta WHERE id = 1").fetchone()
        current_rev = int(row["revision"]) if row else 1
        if expected_revision is not None and current_rev != expected_revision:
            raise ValueError("Company directory changed concurrently; reload before saving.")
        new_rev = current_rev + 1
        now = _utc_now()
        conn.execute(
            """
            INSERT INTO m365_directory_meta (id, revision, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                revision = excluded.revision,
                updated_at = excluded.updated_at
            """,
            (new_rev, now),
        )
        return new_rev

    def upsert_company(self, company_data: dict[str, Any], *, expected_revision: Optional[int] = None) -> int:
        """Atomically save one company profile and synchronize its administrator rows."""
        conn = self.db.get_connection()
        domains_json = json.dumps(list(company_data.get("additional_verified_domains", ())), ensure_ascii=False)
        admins = list(company_data.get("administrators", ()))
        with conn:
            new_rev = self._bump_revision(conn, expected_revision)
            existing_msp = conn.execute(
                """
                SELECT shortcode, language, onmicrosoft_domain, identity_mode,
                       contact_name, contact_email, contact_phone, metadata_json, is_vip
                FROM m365_companies
                WHERE company_id = ?
                """,
                (company_data["company_id"],),
            ).fetchone()
            shortcode = (
                company_data["shortcode"]
                if "shortcode" in company_data
                else (existing_msp["shortcode"] if existing_msp else "")
            )
            language = (
                company_data["language"]
                if "language" in company_data
                else (existing_msp["language"] if existing_msp else "FR-CA")
            )
            onmicrosoft_domain = (
                company_data["onmicrosoft_domain"]
                if "onmicrosoft_domain" in company_data
                else (existing_msp["onmicrosoft_domain"] if existing_msp else "")
            )
            identity_mode = (
                company_data["identity_mode"]
                if "identity_mode" in company_data
                else (existing_msp["identity_mode"] if existing_msp else "")
            )
            contact_name = (
                company_data["contact_name"]
                if "contact_name" in company_data
                else (existing_msp["contact_name"] if existing_msp else "")
            )
            contact_email = (
                company_data["contact_email"]
                if "contact_email" in company_data
                else (existing_msp["contact_email"] if existing_msp else "")
            )
            contact_phone = (
                company_data["contact_phone"]
                if "contact_phone" in company_data
                else (existing_msp["contact_phone"] if existing_msp else "")
            )
            metadata_json = (
                company_data["metadata_json"]
                if "metadata_json" in company_data
                else (existing_msp["metadata_json"] if existing_msp else "{}")
            )
            is_vip = (
                (1 if company_data["is_vip"] else 0)
                if "is_vip" in company_data
                else (int(existing_msp["is_vip"]) if existing_msp else 0)
            )
            conn.execute(
                """
                INSERT INTO m365_companies (
                    company_id, display_name, shortcode, language, tenant_id, primary_domain,
                    onmicrosoft_domain, identity_mode,
                    additional_verified_domains_json, preferred_administrator_id,
                    preferred_cloud, contact_name, contact_email, contact_phone,
                    notes, metadata_json, is_vip, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(company_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    shortcode = excluded.shortcode,
                    language = excluded.language,
                    tenant_id = excluded.tenant_id,
                    primary_domain = excluded.primary_domain,
                    onmicrosoft_domain = excluded.onmicrosoft_domain,
                    identity_mode = excluded.identity_mode,
                    additional_verified_domains_json = excluded.additional_verified_domains_json,
                    preferred_administrator_id = excluded.preferred_administrator_id,
                    preferred_cloud = excluded.preferred_cloud,
                    contact_name = excluded.contact_name,
                    contact_email = excluded.contact_email,
                    contact_phone = excluded.contact_phone,
                    notes = excluded.notes,
                    metadata_json = excluded.metadata_json,
                    is_vip = excluded.is_vip,
                    updated_at = excluded.updated_at
                """,
                (
                    company_data["company_id"],
                    company_data["display_name"],
                    shortcode,
                    language,
                    company_data["tenant_id"],
                    company_data["primary_domain"],
                    onmicrosoft_domain,
                    identity_mode,
                    domains_json,
                    company_data.get("preferred_administrator_id"),
                    company_data.get("preferred_cloud", "Global"),
                    contact_name,
                    contact_email,
                    contact_phone,
                    company_data.get("notes", ""),
                    metadata_json,
                    is_vip,
                    company_data["created_at"],
                    company_data["updated_at"],
                ),
            )
            conn.execute("DELETE FROM m365_administrators WHERE company_id = ?", (company_data["company_id"],))
            if admins:
                conn.executemany(
                    """
                    INSERT INTO m365_administrators (administrator_id, company_id, upn, display_label)
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        (
                            a["administrator_id"],
                            company_data["company_id"],
                            a["upn"],
                            a.get("display_label", ""),
                        )
                        for a in admins
                    ],
                )
        return new_rev

    @staticmethod
    def _has_scratchpads_company_id(conn: sqlite3.Connection) -> bool:
        exists = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'scratchpads';"
            ).fetchone()
            is not None
        )
        if not exists:
            return False
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpads);").fetchall()}
        return "company_id" in cols

    def delete_company(self, company_id: str, *, expected_revision: Optional[int] = None) -> int:
        """Atomically delete a company profile and cascade-delete its administrators while preserving tickets."""
        conn = self.db.get_connection()
        with conn:
            new_rev = self._bump_revision(conn, expected_revision)
            if self._has_scratchpads_company_id(conn):
                conn.execute("UPDATE scratchpads SET company_id = NULL WHERE company_id = ?", (company_id,))
            conn.execute("DELETE FROM m365_companies WHERE company_id = ?", (company_id,))
        return new_rev

    @staticmethod
    def _parse_metadata(raw_json: Optional[str]) -> dict[str, Any]:
        if not raw_json:
            return {}
        try:
            parsed = json.loads(raw_json)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}

    _MSP_SELECT_COLS = """
        company_id, display_name, shortcode, language, tenant_id, primary_domain,
        onmicrosoft_domain, identity_mode, preferred_cloud,
        contact_name, contact_email, contact_phone,
        notes, metadata_json, is_vip, created_at, updated_at
    """

    @staticmethod
    def _row_to_msp_dict(row) -> dict[str, Any]:
        tenant_id = (row["tenant_id"] or "").strip()
        primary_domain = (row["primary_domain"] or "").strip()
        metadata_json = row["metadata_json"] or "{}"
        return {
            "company_id": row["company_id"],
            "id": row["company_id"],
            "name": row["display_name"],
            "display_name": row["display_name"],
            "shortcode": (row["shortcode"] or "").strip(),
            "language": (row["language"] or "FR-CA").strip() or "FR-CA",
            "tenant_id": tenant_id,
            "primary_domain": primary_domain,
            "onmicrosoft_domain": (row["onmicrosoft_domain"] or "").strip(),
            "identity_mode": (row["identity_mode"] or "").strip(),
            "contact_name": row["contact_name"] or "",
            "contact_email": row["contact_email"] or "",
            "contact_phone": row["contact_phone"] or "",
            "notes": row["notes"] or "",
            "metadata_json": metadata_json,
            "metadata": M365CompanyRepository._parse_metadata(metadata_json),
            "is_vip": bool(row["is_vip"]),
            "is_m365_ready": bool(tenant_id and primary_domain),
            "preferred_cloud": row["preferred_cloud"] or "Global",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_companies(
        self,
        search_query: str = "",
        *,
        vip_only: bool = False,
        m365_only: bool = False,
    ) -> list[dict[str, Any]]:
        """Lists persisted companies ordered alphabetically, filtered by query, VIP, and M365 link."""
        conn = self.db.get_connection()
        clauses: list[str] = []
        params: list[Any] = []
        q = (search_query or "").strip()
        if q:
            like = f"%{q}%"
            clauses.append(
                "("
                "display_name LIKE ? COLLATE NOCASE "
                "OR shortcode LIKE ? COLLATE NOCASE "
                "OR primary_domain LIKE ? COLLATE NOCASE "
                "OR onmicrosoft_domain LIKE ? COLLATE NOCASE "
                "OR tenant_id LIKE ? COLLATE NOCASE "
                "OR contact_name LIKE ? COLLATE NOCASE "
                "OR contact_email LIKE ? COLLATE NOCASE "
                "OR notes LIKE ? COLLATE NOCASE "
                "OR metadata_json LIKE ? COLLATE NOCASE"
                ")"
            )
            params.extend([like] * 9)
        if vip_only:
            clauses.append("is_vip = 1")
        if m365_only:
            clauses.append("tenant_id != ''")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT {self._MSP_SELECT_COLS}
            FROM m365_companies
            {where_sql}
            ORDER BY display_name COLLATE NOCASE ASC, company_id ASC
            """,
            params,
        ).fetchall()
        return [self._row_to_msp_dict(r) for r in rows]

    def get_company(self, company_id: str) -> Optional[dict[str, Any]]:
        """Retrieves a single company record by primary key."""
        conn = self.db.get_connection()
        row = conn.execute(
            f"""
            SELECT {self._MSP_SELECT_COLS}
            FROM m365_companies
            WHERE company_id = ?
            """,
            (company_id,),
        ).fetchone()
        return self._row_to_msp_dict(row) if row else None

    def get_company_by_name(self, name: str) -> Optional[dict[str, Any]]:
        """Retrieves a single company record by case-insensitive exact name."""
        cleaned = (name or "").strip()
        if not cleaned:
            return None
        conn = self.db.get_connection()
        row = conn.execute(
            f"""
            SELECT {self._MSP_SELECT_COLS}
            FROM m365_companies
            WHERE display_name = ? COLLATE NOCASE
            """,
            (cleaned,),
        ).fetchone()
        return self._row_to_msp_dict(row) if row else None

    def get_company_by_tenant_id(self, tenant_id: str) -> Optional[dict[str, Any]]:
        """Retrieves a single company record by non-empty tenant ID."""
        cleaned = (tenant_id or "").strip()
        if not cleaned:
            return None
        conn = self.db.get_connection()
        row = conn.execute(
            f"""
            SELECT {self._MSP_SELECT_COLS}
            FROM m365_companies
            WHERE tenant_id = ? COLLATE NOCASE AND tenant_id != ''
            """,
            (cleaned,),
        ).fetchone()
        return self._row_to_msp_dict(row) if row else None

    def find_company_by_domain(self, domain: str) -> Optional[dict[str, Any]]:
        """Retrieves a single company matching exact domain or subdomain of primary/onmicrosoft/verified domain."""
        cleaned = (domain or "").strip().lower().rstrip(".")
        if not cleaned:
            return None
        conn = self.db.get_connection()
        rows = conn.execute(
            f"""
            SELECT {self._MSP_SELECT_COLS}
            FROM m365_companies
            ORDER BY display_name COLLATE NOCASE ASC, company_id ASC
            """
        ).fetchall()
        companies = [self._row_to_msp_dict(r) for r in rows]

        def _all_domains(comp: dict[str, Any]) -> list[str]:
            vals: list[str] = []
            for field in (comp.get("primary_domain", ""), comp.get("onmicrosoft_domain", "")):
                dom = str(field or "").strip().lower().rstrip(".")
                if dom:
                    vals.append(dom)
            for extra in comp.get("additional_verified_domains", ()) or ():
                dom = str(extra or "").strip().lower().rstrip(".")
                if dom:
                    vals.append(dom)
            return vals

        for comp in companies:
            if cleaned in _all_domains(comp):
                return comp

        for comp in companies:
            for stored in _all_domains(comp):
                if cleaned.endswith(f".{stored}"):
                    return comp

        return None

    def upsert_msp_company(self, company_data: dict[str, Any]) -> dict[str, Any]:
        """Atomically creates or updates an MSP company row without disturbing admins."""
        conn = self.db.get_connection()
        cid = company_data["company_id"]
        with conn:
            self._bump_revision(conn, expected_revision=None)
            conn.execute(
                """
                INSERT INTO m365_companies (
                    company_id, display_name, shortcode, language, tenant_id, primary_domain,
                    onmicrosoft_domain, identity_mode,
                    additional_verified_domains_json, preferred_administrator_id,
                    preferred_cloud, contact_name, contact_email, contact_phone,
                    notes, metadata_json, is_vip, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, '[]', NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(company_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    shortcode = excluded.shortcode,
                    language = excluded.language,
                    tenant_id = excluded.tenant_id,
                    primary_domain = excluded.primary_domain,
                    onmicrosoft_domain = excluded.onmicrosoft_domain,
                    identity_mode = excluded.identity_mode,
                    contact_name = excluded.contact_name,
                    contact_email = excluded.contact_email,
                    contact_phone = excluded.contact_phone,
                    notes = excluded.notes,
                    metadata_json = excluded.metadata_json,
                    is_vip = excluded.is_vip,
                    updated_at = excluded.updated_at
                """,
                (
                    cid,
                    company_data["display_name"],
                    company_data.get("shortcode", ""),
                    company_data.get("language", "FR-CA"),
                    company_data.get("tenant_id", ""),
                    company_data.get("primary_domain", ""),
                    company_data.get("onmicrosoft_domain", ""),
                    company_data.get("identity_mode", ""),
                    company_data.get("preferred_cloud", "Global"),
                    company_data.get("contact_name", ""),
                    company_data.get("contact_email", ""),
                    company_data.get("contact_phone", ""),
                    company_data.get("notes", ""),
                    company_data.get("metadata_json", "{}"),
                    1 if company_data.get("is_vip") else 0,
                    company_data["created_at"],
                    company_data["updated_at"],
                ),
            )
            if self._has_scratchpads_company_id(conn):
                display_name = company_data["display_name"]
                conn.execute(
                    "UPDATE scratchpads SET client_name = ? WHERE company_id = ? AND client_name != ?",
                    (display_name, cid, display_name),
                )
                conn.execute(
                    "UPDATE scratchpads SET company_id = ? "
                    "WHERE (company_id IS NULL OR company_id = '') AND client_name = ? COLLATE NOCASE",
                    (cid, display_name),
                )
        saved = self.get_company(cid)
        assert saved is not None
        return saved

    def batch_upsert_msp_companies(self, companies_data: list[dict[str, Any]]) -> int:
        """Atomically create or update multiple MSP company rows in a single transaction."""
        if not companies_data:
            return 0
        conn = self.db.get_connection()
        sql = """
            INSERT INTO m365_companies (
                company_id, display_name, shortcode, language, tenant_id, primary_domain,
                onmicrosoft_domain, identity_mode,
                additional_verified_domains_json, preferred_administrator_id,
                preferred_cloud, contact_name, contact_email, contact_phone,
                notes, metadata_json, is_vip, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, '[]', NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(company_id) DO UPDATE SET
                display_name = excluded.display_name,
                shortcode = excluded.shortcode,
                language = excluded.language,
                tenant_id = excluded.tenant_id,
                primary_domain = excluded.primary_domain,
                onmicrosoft_domain = excluded.onmicrosoft_domain,
                identity_mode = excluded.identity_mode,
                contact_name = excluded.contact_name,
                contact_email = excluded.contact_email,
                contact_phone = excluded.contact_phone,
                notes = excluded.notes,
                metadata_json = excluded.metadata_json,
                is_vip = excluded.is_vip,
                updated_at = excluded.updated_at
        """
        with conn:
            self._bump_revision(conn, expected_revision=None)
            conn.executemany(
                sql,
                [
                    (
                        company_data["company_id"],
                        company_data["display_name"],
                        company_data.get("shortcode", ""),
                        company_data.get("language", "FR-CA"),
                        company_data.get("tenant_id", ""),
                        company_data.get("primary_domain", ""),
                        company_data.get("onmicrosoft_domain", ""),
                        company_data.get("identity_mode", ""),
                        company_data.get("preferred_cloud", "Global"),
                        company_data.get("contact_name", ""),
                        company_data.get("contact_email", ""),
                        company_data.get("contact_phone", ""),
                        company_data.get("notes", ""),
                        company_data.get("metadata_json", "{}"),
                        1 if company_data.get("is_vip") else 0,
                        company_data["created_at"],
                        company_data["updated_at"],
                    )
                    for company_data in companies_data
                ],
            )
        return len(companies_data)

    def replace_all(self, companies_data: list[dict[str, Any]], *, expected_revision: Optional[int] = None) -> int:
        """Atomically replace stored directory rows (used for validated merge/restore commits)."""
        conn = self.db.get_connection()
        with conn:
            new_rev = self._bump_revision(conn, expected_revision)
            existing_rows = conn.execute(
                """
                SELECT company_id, shortcode, language, onmicrosoft_domain, identity_mode,
                       contact_name, contact_email, contact_phone, metadata_json, is_vip
                FROM m365_companies
                """
            ).fetchall()
            preserved = {r["company_id"]: r for r in existing_rows}
            has_contacts = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'company_contacts';"
                ).fetchone()
                is not None
            )
            saved_contacts = (
                conn.execute(
                    """
                    SELECT id, company_id, full_name, email, phone, job_title, notes,
                           roles_json, created_at, updated_at
                    FROM company_contacts
                    """
                ).fetchall()
                if has_contacts
                else []
            )
            surviving_ids = {c["company_id"] for c in companies_data}
            conn.execute("DELETE FROM m365_administrators")
            conn.execute("DELETE FROM m365_companies")
            for company_data in companies_data:
                domains_json = json.dumps(list(company_data.get("additional_verified_domains", ())), ensure_ascii=False)
                prev = preserved.get(company_data["company_id"])
                conn.execute(
                    """
                    INSERT INTO m365_companies (
                        company_id, display_name, shortcode, language, tenant_id, primary_domain,
                        onmicrosoft_domain, identity_mode,
                        additional_verified_domains_json, preferred_administrator_id,
                        preferred_cloud, contact_name, contact_email, contact_phone,
                        notes, metadata_json, is_vip, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        company_data["company_id"],
                        company_data["display_name"],
                        company_data.get("shortcode", prev["shortcode"] if prev else ""),
                        company_data.get("language", prev["language"] if prev else "FR-CA"),
                        company_data["tenant_id"],
                        company_data["primary_domain"],
                        company_data.get("onmicrosoft_domain", prev["onmicrosoft_domain"] if prev else ""),
                        company_data.get("identity_mode", prev["identity_mode"] if prev else ""),
                        domains_json,
                        company_data.get("preferred_administrator_id"),
                        company_data.get("preferred_cloud", "Global"),
                        company_data.get("contact_name", prev["contact_name"] if prev else ""),
                        company_data.get("contact_email", prev["contact_email"] if prev else ""),
                        company_data.get("contact_phone", prev["contact_phone"] if prev else ""),
                        company_data.get("notes", ""),
                        company_data.get("metadata_json", prev["metadata_json"] if prev else "{}"),
                        (1 if company_data["is_vip"] else 0)
                        if "is_vip" in company_data
                        else (int(prev["is_vip"]) if prev else 0),
                        company_data["created_at"],
                        company_data["updated_at"],
                    ),
                )
                admins = list(company_data.get("administrators", ()))
                if admins:
                    conn.executemany(
                        """
                        INSERT INTO m365_administrators (administrator_id, company_id, upn, display_label)
                        VALUES (?, ?, ?, ?)
                        """,
                        [
                            (
                                a["administrator_id"],
                                company_data["company_id"],
                                a["upn"],
                                a.get("display_label", ""),
                            )
                            for a in admins
                        ],
                    )
            if has_contacts and saved_contacts:
                to_restore = [
                    (
                        c["id"],
                        c["company_id"],
                        c["full_name"],
                        c["email"],
                        c["phone"],
                        c["job_title"],
                        c["notes"],
                        c["roles_json"],
                        c["created_at"],
                        c["updated_at"],
                    )
                    for c in saved_contacts
                    if c["company_id"] in surviving_ids
                ]
                if to_restore:
                    conn.executemany(
                        """
                        INSERT INTO company_contacts (
                            id, company_id, full_name, email, phone, job_title, notes,
                            roles_json, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        to_restore,
                    )
        return new_rev

