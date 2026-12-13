"""Repository for scratchpad CRUD and full-text search operations."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from src.database.connection import DatabaseManager
from src.database.history_fts import (
    HistorySearchResult,
    assign_ticket_taxonomy,
    create_custom_taxonomy_node,
    delete_custom_taxonomy_node,
    get_ticket_taxonomy,
    list_history_clients,
    list_taxonomy_nodes,
    sanitize_fts5_query,
    search_history,
    suggest_taxonomy_for_text,
)
from src.database.semantic_search import find_similar_tickets, search_history_hybrid


def _get_utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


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
    ) -> int:
        """Inserts a new scratchpad and returns its generated ID."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO scratchpads (ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ticket_number.strip(), client_name.strip(), title.strip(), content_html, status, tab_order, elapsed_seconds, now, now),
            )
            return cursor.lastrowid

    def get_by_id(self, scratchpad_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves a single scratchpad by ID."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT id, ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, archived_at, created_at, updated_at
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
            SELECT id, ticket_number, client_name, title, status, updated_at
            FROM scratchpads
            WHERE client_name = ? COLLATE NOCASE AND status != 'deleted'
            ORDER BY CASE WHEN status = 'active' THEN 0 ELSE 1 END, updated_at DESC, id DESC
            """,
            (cleaned,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_active(self) -> List[Dict[str, Any]]:
        """Returns all active scratchpads ordered by tab_order ASC."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT id, ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, archived_at, created_at, updated_at
            FROM scratchpads
            WHERE status = 'active'
            ORDER BY tab_order ASC, id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_archived(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """Returns archived scratchpads ordered by updated_at DESC."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT id, ticket_number, client_name, title, content_html, status, tab_order, elapsed_seconds, archived_at, created_at, updated_at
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

    def save_content_with_images(self, scratchpad_id, content_html, images, active_names):
        """One owned transaction; never call independently committing repositories.

        Reject an ambient transaction rather than accidentally commit someone else's
        work. Missing referenced images are an error, including on an existing note.
        """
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
            stored = conn.execute(
                "SELECT image_name FROM scratchpad_images WHERE scratchpad_id=?", (scratchpad_id,)
            ).fetchall()
            conn.executemany(
                "DELETE FROM scratchpad_images WHERE scratchpad_id=? AND image_name=?",
                [(scratchpad_id, row["image_name"]) for row in stored if row["image_name"] not in active_names],
            )

    def update_metadata(self, scratchpad_id: int, ticket_number: str, client_name: str, title: str) -> None:
        """Updates the ticket number, client, and summary title."""
        conn = self.db.get_connection()
        now = _get_utc_now_str()
        with conn:
            conn.execute(
                """
                UPDATE scratchpads
                SET ticket_number = ?, client_name = ?, title = ?, updated_at = ?
                WHERE id = ?
                """,
                (ticket_number.strip(), client_name.strip(), title.strip(), now, scratchpad_id),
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

    def search(self, query: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Performs full-text search using FTS5 with prefix matching.
        Falls back to LIKE queries if FTS encounters syntax issues.
        """
        clean_query = query.strip()
        if not clean_query:
            return self.get_archived() if status == "archived" else self.get_active()

        conn = self.db.get_connection()
        # Format query for FTS5 prefix matching
        # Replace non-alphanumeric chars with spaces to prevent FTS syntax errors
        sanitized = "".join(ch if ch.isalnum() else " " for ch in clean_query).strip()
        if not sanitized:
            return []

        tokens = sanitized.split()
        fts_query = " ".join(f'"{t}"*' for t in tokens)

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
                rows = conn.execute(sql, (fts_query, status)).fetchall()
            else:
                sql = """
                    SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html, s.status, s.tab_order, s.elapsed_seconds, s.archived_at, s.created_at, s.updated_at
                    FROM scratchpads s
                    JOIN scratchpad_fts f ON s.id = f.rowid
                    WHERE scratchpad_fts MATCH ?
                    ORDER BY s.updated_at DESC
                    LIMIT 100
                """
                rows = conn.execute(sql, (fts_query,)).fetchall()
            return [dict(r) for r in rows]
        except sqlite3.OperationalError:
            # Fallback to standard LIKE matching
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
            return [dict(r) for r in rows]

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

    def list_taxonomy_nodes(self, *, axis: Optional[str] = None) -> List[Dict[str, Any]]:
        """Returns active 3-axis troubleshooting taxonomy nodes."""
        return list_taxonomy_nodes(self.db.get_connection(), axis=axis)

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
