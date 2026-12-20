"""Repository for local Ollama scratchpad embeddings and cosine similarity search."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

import numpy as np

from src.database.connection import DatabaseManager

_STYLE_SCRIPT_RE = re.compile(r"<(?:style|script)\b[^>]*>.*?</(?:style|script)>", re.IGNORECASE | re.DOTALL)
_BLOCK_BREAK_RE = re.compile(r"</(?:p|div|li|tr|h[1-6])>|<br\s*/?>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"[ \t\r\f\v]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")

MAX_EMBED_CHARS = 6000


@dataclass(frozen=True)
class RelatedScratchpadHit:
    """Represents a semantically similar scratchpad matched via cosine dot product."""

    scratchpad_id: int
    ticket_number: str
    client_name: str
    title: str
    status: str
    score: float


def html_to_plain_text(content_html: str) -> str:
    """Extracts clean normalized plain text from rich editor HTML without PySide6."""
    if not content_html:
        return ""
    cleaned = _STYLE_SCRIPT_RE.sub(" ", content_html)
    cleaned = _BLOCK_BREAK_RE.sub("\n", cleaned)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned).replace("\u00a0", " ")
    cleaned = _WHITESPACE_RE.sub(" ", cleaned)
    lines = [line.strip() for line in cleaned.splitlines()]
    text = "\n".join(line for line in lines if line)
    return _MULTI_NL_RE.sub("\n\n", text).strip()


def _compose_embed_text(
    title: str,
    plain_text: str,
    ticket_number: str = "",
    client_name: str = "",
) -> str:
    header_parts = [p.strip() for p in (ticket_number, client_name, title) if p and p.strip()]
    header = " — ".join(header_parts)
    body = (plain_text or "").strip()
    if header and body:
        return f"{header}\n{body}"
    return header or body


def compute_content_hash(title: str, plain_text: str) -> str:
    """Computes a deterministic 16-byte blake2b hex digest over title + plain text."""
    payload = f"{(title or '').strip()}\n{(plain_text or '').strip()}".encode("utf-8")
    return hashlib.blake2b(payload, digest_size=16).hexdigest()


class EmbeddingRepository:
    """Manages SQLite BLOB vector persistence and similarity lookup in scratchpad_embeddings."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    @staticmethod
    def _load_ocr_map(conn) -> dict[int, str]:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(scratchpad_images)").fetchall()}
        if "ocr_summary" not in cols or "ocr_text" not in cols:
            return {}
        rows = conn.execute(
            """
            SELECT scratchpad_id, COALESCE(ocr_summary, '') AS ocr_summary, COALESCE(ocr_text, '') AS ocr_text
            FROM scratchpad_images
            WHERE trim(COALESCE(ocr_summary, '')) != '' OR trim(COALESCE(ocr_text, '')) != ''
            ORDER BY id ASC
            """
        ).fetchall()
        grouped: dict[int, list[str]] = {}
        for row in rows:
            seg = " ".join(p.strip() for p in (row["ocr_summary"], row["ocr_text"]) if p and p.strip())
            if seg:
                grouped.setdefault(int(row["scratchpad_id"]), []).append(seg)
        return {sid: "\n".join(parts) for sid, parts in grouped.items()}

    def count_pending(self, embed_model: str) -> int:
        """Counts non-deleted scratchpads missing an up-to-date embedding for embed_model."""
        conn = self.db.get_connection()
        ocr_map = self._load_ocr_map(conn)
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.content_html,
                   e.model AS emb_model, e.content_hash AS emb_hash
            FROM scratchpads s
            LEFT JOIN scratchpad_embeddings e ON e.scratchpad_id = s.id
            WHERE s.status != 'deleted'
            """,
        ).fetchall()

        pending = 0
        for row in rows:
            sid = int(row["id"])
            plain = html_to_plain_text(row["content_html"] or "")
            ocr_extra = ocr_map.get(sid, "")
            if ocr_extra:
                plain = f"{plain}\n{ocr_extra}".strip() if plain else ocr_extra
            title = row["title"] or ""
            if not (title.strip() or plain.strip()):
                continue
            expected_hash = compute_content_hash(title, plain)
            if row["emb_model"] != embed_model or row["emb_hash"] != expected_hash:
                pending += 1
        return pending

    def fetch_pending(self, embed_model: str, limit: int = 8) -> List[Tuple[int, str, str]]:
        """Fetches up to `limit` pending (scratchpad_id, content_hash, text[:6000]) items."""
        if limit <= 0:
            return []
        conn = self.db.get_connection()
        ocr_map = self._load_ocr_map(conn)
        rows = conn.execute(
            """
            SELECT s.id, s.ticket_number, s.client_name, s.title, s.content_html,
                   e.model AS emb_model, e.content_hash AS emb_hash
            FROM scratchpads s
            LEFT JOIN scratchpad_embeddings e ON e.scratchpad_id = s.id
            WHERE s.status != 'deleted'
            ORDER BY s.updated_at DESC, s.id DESC
            """,
        ).fetchall()

        pending: List[Tuple[int, str, str]] = []
        for row in rows:
            sid = int(row["id"])
            plain = html_to_plain_text(row["content_html"] or "")
            ocr_extra = ocr_map.get(sid, "")
            if ocr_extra:
                plain = f"{plain}\n{ocr_extra}".strip() if plain else ocr_extra
            title = row["title"] or ""
            if not (title.strip() or plain.strip()):
                continue
            expected_hash = compute_content_hash(title, plain)
            if row["emb_model"] != embed_model or row["emb_hash"] != expected_hash:
                text = _compose_embed_text(
                    title,
                    plain,
                    ticket_number=row["ticket_number"] or "",
                    client_name=row["client_name"] or "",
                )[:MAX_EMBED_CHARS]
                pending.append((sid, expected_hash, text))
                if len(pending) >= limit:
                    break
        return pending

    def save_embeddings_batch(
        self,
        embed_model: str,
        items: Sequence[Tuple[int, str, Sequence[float]]],
    ) -> int:
        """Atomically stores unit-normalized float32 embeddings, skipping stale hashes."""
        if not items:
            return 0

        conn = self.db.get_connection()
        saved = 0
        with conn:
            for scratchpad_id, content_hash, raw_vec in items:
                row = conn.execute(
                    """
                    SELECT title, content_html, status
                    FROM scratchpads
                    WHERE id = ?
                    """,
                    (scratchpad_id,),
                ).fetchone()
                if not row or row["status"] == "deleted":
                    continue

                plain = html_to_plain_text(row["content_html"] or "")
                ocr_map = self._load_ocr_map(conn)
                ocr_extra = ocr_map.get(int(scratchpad_id), "")
                if ocr_extra:
                    plain = f"{plain}\n{ocr_extra}".strip() if plain else ocr_extra
                current_hash = compute_content_hash(row["title"] or "", plain)
                if current_hash != content_hash:
                    # Note changed while async embedding ran; skip stale write.
                    continue

                vec = np.asarray(raw_vec, dtype=np.float32).reshape(-1)
                if vec.size == 0 or not np.all(np.isfinite(vec)):
                    continue
                norm = float(np.linalg.norm(vec))
                if norm <= 0.0:
                    continue
                unit_vec = (vec / norm).astype(np.float32, copy=False)

                conn.execute(
                    """
                    INSERT INTO scratchpad_embeddings
                        (scratchpad_id, model, dims, content_hash, vector, updated_at)
                    VALUES (?, ?, ?, ?, ?, datetime('now', 'localtime'))
                    ON CONFLICT(scratchpad_id) DO UPDATE SET
                        model = excluded.model,
                        dims = excluded.dims,
                        content_hash = excluded.content_hash,
                        vector = excluded.vector,
                        updated_at = excluded.updated_at
                    """,
                    (
                        int(scratchpad_id),
                        embed_model,
                        int(unit_vec.size),
                        content_hash,
                        unit_vec.tobytes(),
                    ),
                )
                saved += 1
        return saved

    def find_related(
        self,
        scratchpad_id: int,
        embed_model: str,
        limit: int = 5,
        min_score: float = 0.25,
    ) -> List[RelatedScratchpadHit]:
        """Ranks semantically similar non-deleted scratchpads using stored float32 vectors."""
        if limit <= 0:
            return []

        conn = self.db.get_connection()
        target_row = conn.execute(
            """
            SELECT dims, vector
            FROM scratchpad_embeddings
            WHERE scratchpad_id = ? AND model = ?
            """,
            (scratchpad_id, embed_model),
        ).fetchone()
        if not target_row or not target_row["vector"]:
            return []

        target_dims = int(target_row["dims"])
        target_vec = np.frombuffer(target_row["vector"], dtype=np.float32)
        if target_dims <= 0 or target_vec.size != target_dims:
            return []

        candidate_rows = conn.execute(
            """
            SELECT s.id, s.ticket_number, s.client_name, s.title, s.status,
                   e.dims, e.vector
            FROM scratchpad_embeddings e
            JOIN scratchpads s ON s.id = e.scratchpad_id
            WHERE e.scratchpad_id != ?
              AND e.model = ?
              AND e.dims = ?
              AND s.status != 'deleted'
            """,
            (scratchpad_id, embed_model, target_dims),
        ).fetchall()

        hits: List[RelatedScratchpadHit] = []
        for row in candidate_rows:
            blob = row["vector"]
            if not blob:
                continue
            cand_vec = np.frombuffer(blob, dtype=np.float32)
            if cand_vec.size != target_dims:
                continue
            score = float(np.dot(target_vec, cand_vec))
            if score >= min_score:
                hits.append(
                    RelatedScratchpadHit(
                        scratchpad_id=int(row["id"]),
                        ticket_number=row["ticket_number"] or "",
                        client_name=row["client_name"] or "",
                        title=row["title"] or "",
                        status=row["status"] or "active",
                        score=score,
                    )
                )

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]
