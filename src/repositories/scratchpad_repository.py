"""Repository for scratchpad CRUD and full-text search operations."""

from datetime import datetime, timezone
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from src.core.guideit_bridge import expand_filter_slugs_for_history
from src.database.connection import DatabaseManager
from src.database.history_fts import (
    HistorySearchResult,
    assign_ticket_taxonomy,
    create_custom_taxonomy_node,
    delete_custom_taxonomy_node,
    ensure_taxonomy_nodes_registered,
    get_ticket_taxonomy,
    list_history_clients,
    list_taxonomy_nodes,
    persist_taxonomy_assignments,
    sanitize_fts5_query,
    search_history,
    suggest_taxonomy_for_text,
)
from src.database.semantic_search import find_similar_tickets, search_history_hybrid


_UNSET: Any = object()


def _get_utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _resolve_company_id(
    conn: sqlite3.Connection,
    client_name: str,
    company_id: Any,
) -> Optional[str]:
    """Resolves a valid m365_companies.company_id or None (never violates FK)."""
    has_companies = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'm365_companies';"
        ).fetchone()
        is not None
    )
    if not has_companies:
        return None

    if company_id is _UNSET:
        cleaned_name = (client_name or "").strip()
        if not cleaned_name:
            return None
        row = conn.execute(
            "SELECT company_id FROM m365_companies WHERE display_name = ? COLLATE NOCASE LIMIT 1",
            (cleaned_name,),
        ).fetchone()
        return str(row["company_id"]) if row else None

    if company_id is None:
        return None
    cleaned_id = str(company_id).strip()
    if not cleaned_id:
        return None
    row = conn.execute(
        "SELECT company_id FROM m365_companies WHERE company_id = ? LIMIT 1",
        (cleaned_id,),
    ).fetchone()
    return str(row["company_id"]) if row else None


class ScratchpadRepository:
    """Manages database transactions for the scratchpads table."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def create(
        self,
        ticket_number: str,
        client_name: str = "",
        title: str = "",
        content_html: str = "",
        status: str = "active",
        tab_order: int = 0,
        elapsed_seconds: int = 0,
        company_id: Any = _UNSET,
    ) -> int:
        """Inserts a new scratchpad and returns its generated ID."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            resolved_company_id = _resolve_company_id(conn, client_name, company_id)
            cursor = conn.execute(
                """
                INSERT INTO scratchpads (ticket_number, client_name, company_id, title, content_html, status, tab_order, elapsed_seconds, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ticket_number.strip(), client_name.strip(), resolved_company_id, title.strip(), content_html, status, tab_order, elapsed_seconds, now, now),
            )
            return cursor.lastrowid

    def get_by_id(self, scratchpad_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves a single scratchpad by ID."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT id, ticket_number, client_name, company_id, title, content_html, status, tab_order, elapsed_seconds,
                   main_contact_id, main_contact_name, main_contact_email, main_contact_phone,
                   creator_same_as_main, creator_contact_id, creator_contact_name, creator_contact_email, creator_contact_phone,
                   archived_at, created_at, updated_at
            FROM scratchpads
            WHERE id = ?
            """,
            (scratchpad_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_by_client_name(self, client_name: str) -> List[Dict[str, Any]]:
        """Returns active and archived tickets matching client_name (case-insensitive)."""
        cleaned = (client_name or "").strip()
        if not cleaned:
            return []
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT id, ticket_number, client_name, company_id, title, status, updated_at
            FROM scratchpads
            WHERE client_name = ? COLLATE NOCASE AND status != 'deleted'
            ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, updated_at DESC, id DESC
            """,
            (cleaned,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_by_company(self, company_id: str = "", client_name: str = "") -> List[Dict[str, Any]]:
        """Returns active and archived tickets linked by company_id or unlinked matching client_name."""
        cid = (company_id or "").strip()
        cname = (client_name or "").strip()
        if not cid and not cname:
            return []
        conn = self.db.get_connection()
        if cid and cname:
            rows = conn.execute(
                """
                SELECT id, ticket_number, client_name, company_id, title, status, updated_at
                FROM scratchpads
                WHERE status != 'deleted'
                  AND (
                      company_id = ?
                      OR (COALESCE(company_id, '') = '' AND client_name = ? COLLATE NOCASE)
                  )
                ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, updated_at DESC, id DESC
                """,
                (cid, cname),
            ).fetchall()
        elif cid:
            rows = conn.execute(
                """
                SELECT id, ticket_number, client_name, company_id, title, status, updated_at
                FROM scratchpads
                WHERE status != 'deleted' AND company_id = ?
                ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, updated_at DESC, id DESC
                """,
                (cid,),
            ).fetchall()
        else:
            return self.get_by_client_name(cname)
        return [dict(r) for r in rows]

    def get_active(self) -> List[Dict[str, Any]]:
        """Returns all active scratchpads ordered by tab_order ASC."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT id, ticket_number, client_name, company_id, title, content_html, status, tab_order, elapsed_seconds,
                   main_contact_id, main_contact_name, main_contact_email, main_contact_phone,
                   creator_same_as_main, creator_contact_id, creator_contact_name, creator_contact_email, creator_contact_phone,
                   archived_at, created_at, updated_at
            FROM scratchpads
            WHERE status = 'active'
            ORDER BY tab_order ASC, id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_archived(
        self,
        limit: int = 100,
        offset: int = 0,
        taxonomy_slug: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Returns archived scratchpads ordered by updated_at DESC, optionally filtered by taxonomy tag."""
        conn = self.db.get_connection()
        slug_clean = (taxonomy_slug or "").strip()
        if slug_clean:
            expanded = expand_filter_slugs_for_history(slug_clean)
            if expanded:
                ph = ",".join("?" for _ in expanded)
                rows = conn.execute(
                    f"""
                    SELECT s.id, s.ticket_number, s.client_name, s.company_id, s.title, s.content_html,
                           s.status, s.tab_order, s.elapsed_seconds,
                           s.main_contact_id, s.main_contact_name, s.main_contact_email, s.main_contact_phone,
                           s.creator_same_as_main, s.creator_contact_id, s.creator_contact_name, s.creator_contact_email, s.creator_contact_phone,
                           s.archived_at, s.created_at, s.updated_at
                    FROM scratchpads s
                    WHERE s.status = 'archived'
                      AND EXISTS (
                          SELECT 1
                          FROM ticket_taxonomy tt
                          JOIN taxonomy_nodes tn ON tn.id = tt.node_id
                          WHERE tt.ticket_id = s.id AND (tn.slug IN ({ph}) OR tn.parent_slug IN ({ph}))
                      )
                    ORDER BY s.updated_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    [*expanded, *expanded, limit, offset],
                ).fetchall()
                return [dict(r) for r in rows]
        rows = conn.execute(
            """
            SELECT id, ticket_number, client_name, company_id, title, content_html, status, tab_order, elapsed_seconds,
                   main_contact_id, main_contact_name, main_contact_email, main_contact_phone,
                   creator_same_as_main, creator_contact_id, creator_contact_name, creator_contact_email, creator_contact_phone,
                   archived_at, created_at, updated_at
            FROM scratchpads
            WHERE status = 'archived'
            ORDER BY updated_at DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_content(self, scratchpad_id: int, content_html: str) -> None:
        """Updates the HTML content and updated_at timestamp."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET content_html = ?, updated_at = ?
                WHERE id = ?
                """,
                (content_html, now, scratchpad_id),
            )

    def save_content_with_images(
        self,
        scratchpad_id,
        content_html,
        images,
        active_names,
        image_edits=None,
    ):
        """One owned transaction; never call independently committing repositories.

        Reject an ambient transaction rather than accidentally commit someone else's
        work. Missing referenced images are an error, including on an existing note.
        """
        edits_map = image_edits if isinstance(image_edits, dict) else {}
        conn = self.db.get_connection()
        if conn.in_transaction:
            raise RuntimeError("Note save requires its own transaction")
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "UPDATE scratchpads SET content_html=?, updated_at=? WHERE id=?",
                (content_html, _get_utc_now_str(), scratchpad_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Ticket no longer exists")
            for name in sorted(active_names):
                if name in images:
                    edit_payload = edits_map.get(name)
                    if isinstance(edit_payload, dict):
                        conn.execute(
                            "INSERT INTO scratchpad_images "
                            "(scratchpad_id,image_name,image_data,mime_type,original_image_data,edit_state_json) "
                            "VALUES (?,?,?,'image/jpeg',?,?) ON CONFLICT(scratchpad_id,image_name) "
                            "DO UPDATE SET image_data=excluded.image_data, mime_type=excluded.mime_type, "
                            "original_image_data=excluded.original_image_data, "
                            "edit_state_json=excluded.edit_state_json",
                            (
                                scratchpad_id,
                                name,
                                images[name],
                                edit_payload.get("original_image_data"),
                                str(edit_payload.get("edit_state_json") or ""),
                            ),
                        )
                    else:
                        conn.execute(
                            "INSERT INTO scratchpad_images (scratchpad_id,image_name,image_data,mime_type) "
                            "VALUES (?,?,?,'image/jpeg') ON CONFLICT(scratchpad_id,image_name) "
                            "DO UPDATE SET image_data=excluded.image_data, mime_type=excluded.mime_type",
                            (scratchpad_id, name, images[name]),
                        )
                elif conn.execute(
                    "SELECT 1 FROM scratchpad_images WHERE scratchpad_id=? AND image_name=?",
                    (scratchpad_id, name),
                ).fetchone() is None:
                    raise ValueError("Referenced image is unavailable; unsaved note retained")
                elif name in edits_map and isinstance(edits_map[name], dict):
                    edit_payload = edits_map[name]
                    conn.execute(
                        "UPDATE scratchpad_images SET original_image_data=?, edit_state_json=? "
                        "WHERE scratchpad_id=? AND image_name=?",
                        (
                            edit_payload.get("original_image_data"),
                            str(edit_payload.get("edit_state_json") or ""),
                            scratchpad_id,
                            name,
                        ),
                    )
            stored = conn.execute(
                "SELECT image_name FROM scratchpad_images WHERE scratchpad_id=?", (scratchpad_id,)
            ).fetchall()
            conn.executemany(
                "DELETE FROM scratchpad_images WHERE scratchpad_id=? AND image_name=?",
                [(scratchpad_id, row["image_name"]) for row in stored if row["image_name"] not in active_names],
            )

    def update_metadata(
        self,
        scratchpad_id: int,
        ticket_number: str,
        client_name: str,
        title: str,
        company_id: Any = _UNSET,
    ) -> None:
        """Updates the ticket number, client, linked company_id, and summary title."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            resolved_company_id = _resolve_company_id(conn, client_name, company_id)
            conn.execute(
                """
                UPDATE scratchpads
                SET ticket_number = ?, client_name = ?, company_id = ?, title = ?, updated_at = ?
                WHERE id = ?
                """,
                (ticket_number.strip(), client_name.strip(), resolved_company_id, title.strip(), now, scratchpad_id),
            )

    def update_ticket_contacts(
        self,
        scratchpad_id: int,
        *,
        main_contact_id: Optional[int] = None,
        main_contact_name: str = "",
        main_contact_email: str = "",
        main_contact_phone: str = "",
        creator_same_as_main: bool = False,
        creator_contact_id: Optional[int] = None,
        creator_contact_name: str = "",
        creator_contact_email: str = "",
        creator_contact_phone: str = "",
    ) -> None:
        """Atomically updates per-ticket Main Contact and Ticket Creator links/snapshots."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET main_contact_id = ?,
                    main_contact_name = ?,
                    main_contact_email = ?,
                    main_contact_phone = ?,
                    creator_same_as_main = ?,
                    creator_contact_id = ?,
                    creator_contact_name = ?,
                    creator_contact_email = ?,
                    creator_contact_phone = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    int(main_contact_id) if main_contact_id is not None else None,
                    str(main_contact_name or "").strip(),
                    str(main_contact_email or "").strip().lower(),
                    str(main_contact_phone or "").strip(),
                    1 if creator_same_as_main else 0,
                    int(creator_contact_id) if creator_contact_id is not None else None,
                    str(creator_contact_name or "").strip(),
                    str(creator_contact_email or "").strip().lower(),
                    str(creator_contact_phone or "").strip(),
                    now,
                    scratchpad_id,
                ),
            )

    def update_tab_orders(self, orders: List[Tuple[int, int]]) -> None:
        """Batch updates tab_order for a list of (scratchpad_id, order_index) tuples."""
        conn = self.db.get_connection()
        with conn:
            conn.executemany(
                """
                UPDATE scratchpads
                SET tab_order = ?
                WHERE id = ?
                """,
                [(order, sid) for sid, order in orders],
            )

    def archive(self, scratchpad_id: int, archived_at: Optional[str] = None) -> None:
        """Marks a scratchpad as archived and records archived_at timestamp."""
        conn = self.db.get_connection()
        now = archived_at or _get_utc_now_str()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET status = 'archived', archived_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, scratchpad_id),
            )

    def restore(self, scratchpad_id: int, next_tab_order: int) -> None:
        """Restores an archived scratchpad back to active status."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET status = 'active', tab_order = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_tab_order, now, scratchpad_id),
            )

    def update_elapsed_time(self, scratchpad_id: int, elapsed_seconds: int) -> None:
        """Updates cumulative troubleshooting time in seconds."""
        conn = self.db.get_connection()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET elapsed_seconds = ?
                WHERE id = ?
                """,
                (elapsed_seconds, scratchpad_id),
            )

    def delete_permanently(self, scratchpad_id: int) -> None:
        """Permanently deletes a scratchpad and its associated images (cascades)."""
        conn = self.db.get_connection()
        with conn:
            conn.execute(
                "DELETE FROM scratchpads WHERE id = ?",
                (scratchpad_id,),
            )

    def search(
        self,
        query: str,
        status: Optional[str] = None,
        taxonomy_slug: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Performs full-text search across tickets, assigned taxonomy labels/aliases,
        AND indexed screenshot Vision OCR text.
        Falls back to LIKE queries if FTS encounters syntax issues.
        """
        clean_query = query.strip()
        slug_clean = (taxonomy_slug or "").strip()
        if not clean_query:
            return (
                self.get_archived(taxonomy_slug=slug_clean or None)
                if status == "archived"
                else self.get_active()
            )

        conn = self.db.get_connection()
        fts_expr = sanitize_fts5_query(clean_query)
        sanitized = "".join(ch if ch.isalnum() else " " for ch in clean_query).strip()
        if not sanitized and fts_expr is None:
            return []

        tokens = sanitized.split() if sanitized else []
        legacy_fts_query = " ".join(f'"{t}"*' for t in tokens) if tokens else (fts_expr or "")
        ocr_fts_query = fts_expr or legacy_fts_query

        results_by_id: Dict[int, Dict[str, Any]] = {}
        try:
            if status:
                sql = """
                    SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status, s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at
                    FROM scratchpads s
                    JOIN scratchpad_fts f ON s.id = f.rowid
                    WHERE scratchpad_fts MATCH ? AND s.status = ?
                    ORDER BY s.updated_at DESC
                    LIMIT 100
                """
                rows = conn.execute(sql, (legacy_fts_query, status)).fetchall()
            else:
                sql = """
                    SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status, s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at
                    FROM scratchpads s
                    JOIN scratchpad_fts f ON s.id = f.rowid
                    WHERE scratchpad_fts MATCH ?
                    ORDER BY s.updated_at DESC
                    LIMIT 100
                """
                rows = conn.execute(sql, (legacy_fts_query,)).fetchall()
            for r in rows:
                d = dict(r)
                d["matched_in_screenshot"] = False
                d["ocr_snippet"] = ""
                results_by_id[int(d["id"])] = d
        except sqlite3.OperationalError:
            pattern = f"%{clean_query}%"
            if status:
                sql = """
                    SELECT id, ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, archived_at, created_at, updated_at
                    FROM scratchpads
                    WHERE status = ? AND (ticket_number LIKE ? OR client_name LIKE ? OR title LIKE ? OR content_html LIKE ?)
                    ORDER BY updated_at DESC
                    LIMIT 100
                """
                rows = conn.execute(sql, (status, pattern, pattern, pattern, pattern)).fetchall()
            else:
                sql = """
                    SELECT id, ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, archived_at, created_at, updated_at
                    FROM scratchpads
                    WHERE ticket_number LIKE ? OR client_name LIKE ? OR title LIKE ? OR content_html LIKE ?
                    ORDER BY updated_at DESC
                    LIMIT 100
                """
                rows = conn.execute(sql, (pattern, pattern, pattern, pattern)).fetchall()
            for r in rows:
                d = dict(r)
                d["matched_in_screenshot"] = False
                d["ocr_snippet"] = ""
                results_by_id[int(d["id"])] = d

        # Search indexed Vision OCR screenshots in scratchpad_images_ocr_fts
        has_ocr_fts = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'scratchpad_images_ocr_fts';"
        ).fetchone() is not None
        if has_ocr_fts:
            ocr_rows: list[Any] = []
            try:
                status_sql = "AND s.status = ?" if status else "AND s.status != 'deleted'"
                params: list[Any] = [ocr_fts_query]
                if status:
                    params.append(status)
                ocr_rows = conn.execute(
                    f"""
                    SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status,
                           s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at,
                           snippet(scratchpad_images_ocr_fts, -1, '', '', ' ... ', 14) AS ocr_snip,
                           COALESCE(si.ocr_summary, '') AS ocr_summary,
                           COALESCE(si.ocr_text, '') AS ocr_text
                    FROM scratchpad_images_ocr_fts
                    JOIN scratchpad_images si ON si.id = scratchpad_images_ocr_fts.rowid
                    JOIN scratchpads s ON s.id = si.scratchpad_id
                    WHERE scratchpad_images_ocr_fts MATCH ? {status_sql}
                    ORDER BY s.updated_at DESC
                    LIMIT 100
                    """,
                    params,
                ).fetchall()
            except sqlite3.OperationalError:
                ocr_rows = []

            clean_single = clean_query.strip('"').strip()
            if len(clean_single) >= 4 and clean_single.isalnum():
                status_sql = "AND s.status = ?" if status else "AND s.status != 'deleted'"
                sub_params: list[Any] = [clean_single]
                if status:
                    sub_params.append(status)
                sub_rows = conn.execute(
                    f"""
                    SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status,
                           s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at,
                           '' AS ocr_snip,
                           COALESCE(si.ocr_summary, '') AS ocr_summary,
                           COALESCE(si.ocr_text, '') AS ocr_text
                    FROM scratchpad_images si
                    JOIN scratchpads s ON s.id = si.scratchpad_id
                    WHERE (COALESCE(si.ocr_text, '') != '' OR COALESCE(si.ocr_summary, '') != '')
                      AND instr(lower(COALESCE(si.ocr_summary, '') || ' ' || COALESCE(si.ocr_text, '')), lower(?)) > 0
                      {status_sql}
                    ORDER BY s.updated_at DESC
                    LIMIT 100
                    """,
                    sub_params,
                ).fetchall()
                ocr_rows = list(ocr_rows) + list(sub_rows)

            for r in ocr_rows:
                d = dict(r)
                tid = int(d["id"])
                raw_snip = str(d.pop("ocr_snip", "") or "").strip()
                summary = str(d.pop("ocr_summary", "") or "").strip()
                ocr_text = str(d.pop("ocr_text", "") or "").strip()
                snip = raw_snip or re.sub(r"\s+", " ", f"{summary} {ocr_text}".strip())[:120]
                if tid in results_by_id:
                    results_by_id[tid]["matched_in_screenshot"] = True
                    if not results_by_id[tid].get("ocr_snippet"):
                        results_by_id[tid]["ocr_snippet"] = snip
                else:
                    d["matched_in_screenshot"] = True
                    d["ocr_snippet"] = snip
                    results_by_id[tid] = d

        # Match tickets whose assigned taxonomy label/aliases/slug match the query text
        has_tax_tables = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ticket_taxonomy';"
        ).fetchone() is not None
        if has_tax_tables and clean_query:
            like_pat = f"%{clean_query}%"
            expanded_q = expand_filter_slugs_for_history(clean_query)
            ph_q = ",".join("?" for _ in expanded_q) if expanded_q else ""
            status_clause = "AND s.status = ?" if status else "AND s.status != 'deleted'"
            tax_params: list[Any] = [like_pat, like_pat, like_pat]
            slug_or = ""
            if ph_q:
                slug_or = f" OR tn.slug IN ({ph_q})"
                tax_params.extend(expanded_q)
            if status:
                tax_params.append(status)
            tax_rows = conn.execute(
                f"""
                SELECT DISTINCT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status,
                       s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at
                FROM scratchpads s
                JOIN ticket_taxonomy tt ON tt.ticket_id = s.id
                JOIN taxonomy_nodes tn ON tn.id = tt.node_id
                WHERE (tn.label LIKE ? COLLATE NOCASE
                       OR tn.slug LIKE ? COLLATE NOCASE
                       OR tn.aliases_json LIKE ? COLLATE NOCASE
                       {slug_or})
                  {status_clause}
                ORDER BY s.updated_at DESC
                LIMIT 100
                """,
                tax_params,
            ).fetchall()
            for r in tax_rows:
                d = dict(r)
                tid = int(d["id"])
                if tid not in results_by_id:
                    d["matched_in_screenshot"] = False
                    d["ocr_snippet"] = ""
                    results_by_id[tid] = d

        merged = list(results_by_id.values())
        if slug_clean and has_tax_tables:
            expanded_filter = expand_filter_slugs_for_history(slug_clean)
            if expanded_filter:
                ph_f = ",".join("?" for _ in expanded_filter)
                allowed_ids = {
                    int(r[0])
                    for r in conn.execute(
                        f"""
                        SELECT DISTINCT tt.ticket_id
                        FROM ticket_taxonomy tt
                        JOIN taxonomy_nodes tn ON tn.id = tt.node_id
                        WHERE tn.slug IN ({ph_f}) OR tn.parent_slug IN ({ph_f})
                        """,
                        [*expanded_filter, *expanded_filter],
                    ).fetchall()
                }
                merged = [item for item in merged if int(item.get("id") or 0) in allowed_ids]
        merged.sort(key=lambda item: (str(item.get("updated_at") or ""), int(item.get("id") or 0)), reverse=True)
        return merged[:100]

    def search_history(
        self,
        query: str = "",
        *,
        client: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        taxonomy_slugs: Optional[List[str] | Tuple[str, ...] | str] = None,
        sort_by: str = "relevance",
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[HistorySearchResult], int]:
        """Searches archived tickets using weighted FTS5 BM25 ranking, taxonomy facets, and snippets."""
        return search_history(
            self.db.get_connection(),
            query,
            client=client,
            date_from=date_from,
            date_to=date_to,
            taxonomy_slugs=taxonomy_slugs,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )

    def list_archived_clients(self) -> List[str]:
        """Returns distinct non-empty client names across archived tickets."""
        return list_history_clients(self.db.get_connection())

    def list_taxonomy_nodes(
        self,
        *,
        axis: Optional[str] = None,
        active_only: bool = True,
    ) -> List[Dict[str, Any]]:
        """Returns troubleshooting taxonomy nodes."""
        return list_taxonomy_nodes(self.db.get_connection(), axis=axis, active_only=active_only)

    def ensure_taxonomy_nodes_registered(self, nodes: List[Dict[str, Any]]) -> None:
        """Idempotently registers live GuideIT taxonomy subjects before assignment."""
        ensure_taxonomy_nodes_registered(self.db.get_connection(), nodes)

    def persist_ticket_taxonomy(
        self,
        scratchpad_id: int,
        assignments: List[Dict[str, Any]] | Tuple[Dict[str, Any], ...],
        *,
        replace_existing: bool = True,
        extra_nodes: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Atomically persists taxonomy assignments with per-tag provenance."""
        return persist_taxonomy_assignments(
            self.db.get_connection(),
            scratchpad_id,
            assignments,
            replace_existing=replace_existing,
            extra_nodes=extra_nodes,
        )

    def create_custom_taxonomy_node(self, *, axis: str, label: str) -> Dict[str, Any]:
        """Persists a new user-created custom taxonomy tag."""
        return create_custom_taxonomy_node(self.db.get_connection(), axis=axis, label=label)

    def delete_custom_taxonomy_node(self, *, slug: str) -> bool:
        """Deletes a user-created custom taxonomy tag by slug."""
        return delete_custom_taxonomy_node(self.db.get_connection(), slug=slug)

    def assign_ticket_taxonomy(
        self,
        scratchpad_id: int,
        slugs: List[str] | Tuple[str, ...],
        *,
        source: str = "manual",
        confidence: float = 1.0,
        replace_existing: bool = False,
    ) -> List[Dict[str, Any]]:
        """Assigns taxonomy slugs to a ticket."""
        return assign_ticket_taxonomy(
            self.db.get_connection(),
            scratchpad_id,
            slugs,
            source=source,
            confidence=confidence,
            replace_existing=replace_existing,
        )

    def get_ticket_taxonomy(self, scratchpad_id: int) -> List[Dict[str, Any]]:
        """Returns taxonomy nodes assigned to a ticket."""
        return get_ticket_taxonomy(self.db.get_connection(), scratchpad_id)

    def suggest_taxonomy_for_text(
        self,
        title: str = "",
        body: str = "",
        *,
        max_per_axis: int = 2,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Suggests bilingual taxonomy nodes per axis from ticket title and body."""
        return suggest_taxonomy_for_text(
            title=title,
            body=body,
            conn=self.db.get_connection(),
            max_per_axis=max_per_axis,
        )

    def search_history_hybrid(
        self,
        query: str = "",
        *,
        mode: str = "exact",
        provider: Any = None,
        query_vector: Any = None,
        model_id: Optional[str] = None,
        min_similarity: float = 0.25,
        client: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        taxonomy_slugs: Optional[List[str] | Tuple[str, ...] | str] = None,
        sort_by: str = "relevance",
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[HistorySearchResult], int]:
        """Hybrid FTS5 + Vector RRF history search with automatic Exact FTS5 fallback."""
        return search_history_hybrid(
            self.db.get_connection(),
            query,
            mode=mode,
            provider=provider,
            query_vector=query_vector,
            model_id=model_id,
            min_similarity=min_similarity,
            client=client,
            date_from=date_from,
            date_to=date_to,
            taxonomy_slugs=taxonomy_slugs,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )

    def find_similar_tickets(
        self,
        text: str,
        provider: Any,
        *,
        exclude_id: Optional[int] = None,
        min_similarity: float = 0.25,
        limit: int = 5,
    ) -> List[HistorySearchResult]:
        """Returns top semantically similar archived tickets for live recommendation panels."""
        return find_similar_tickets(
            self.db.get_connection(),
            text,
            provider,
            exclude_id=exclude_id,
            min_similarity=min_similarity,
            limit=limit,
        )
