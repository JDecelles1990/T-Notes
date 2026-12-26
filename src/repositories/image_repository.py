"""Repository for scratchpad image binary storage."""

from typing import Any, Dict, Optional, Set
from src.core.constants import LOCAL_IMAGE_URL_PREFIX
from src.database.connection import DatabaseManager


def _normalize_image_name(image_uuid: str) -> str:
    raw = str(image_uuid or "").strip()
    if raw.startswith(LOCAL_IMAGE_URL_PREFIX):
        raw = raw[len(LOCAL_IMAGE_URL_PREFIX):]
    return raw.strip("/")


class ImageRepository:
    """Manages SQLite BLOB operations for embedded scratchpad images."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def save_image(
        self,
        scratchpad_id: int,
        image_name: str,
        image_data: bytes,
        mime_type: str = "image/jpeg",
        *,
        original_image_data: Optional[bytes] = None,
        edit_state_json: Optional[str] = None,
    ) -> int:
        """Stores or replaces a JPEG image BLOB associated with a scratchpad.

        When original_image_data or edit_state_json are omitted (None), existing
        stored values are preserved on conflict.
        """
        conn = self.db.get_connection()
        with conn:
            if original_image_data is None and edit_state_json is None:
                cursor = conn.execute(
                    """
                    INSERT INTO scratchpad_images (scratchpad_id, image_name, image_data, mime_type)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(scratchpad_id, image_name) DO UPDATE SET
                        image_data = excluded.image_data,
                        mime_type = excluded.mime_type
                    """,
                    (scratchpad_id, image_name, image_data, mime_type),
                )
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO scratchpad_images (
                        scratchpad_id, image_name, image_data, mime_type,
                        original_image_data, edit_state_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(scratchpad_id, image_name) DO UPDATE SET
                        image_data = excluded.image_data,
                        mime_type = excluded.mime_type,
                        original_image_data = CASE
                            WHEN ? THEN excluded.original_image_data
                            ELSE scratchpad_images.original_image_data
                        END,
                        edit_state_json = CASE
                            WHEN ? THEN excluded.edit_state_json
                            ELSE scratchpad_images.edit_state_json
                        END
                    """,
                    (
                        scratchpad_id,
                        image_name,
                        image_data,
                        mime_type,
                        original_image_data,
                        edit_state_json if edit_state_json is not None else "",
                        1 if original_image_data is not None else 0,
                        1 if edit_state_json is not None else 0,
                    ),
                )
            return cursor.lastrowid

    def get_image_edit_state(
        self,
        scratchpad_id: int,
        image_name: str,
    ) -> Optional[Dict[str, Any]]:
        """Retrieves baked image bytes plus optional lazy original & edit_state_json."""
        clean_name = _normalize_image_name(image_name)
        if not clean_name:
            return None
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT image_data, original_image_data, COALESCE(edit_state_json, '') AS edit_state_json
            FROM scratchpad_images
            WHERE scratchpad_id = ? AND image_name = ?
            """,
            (int(scratchpad_id), clean_name),
        ).fetchone()
        if row is None:
            row = conn.execute(
                """
                SELECT image_data, original_image_data, COALESCE(edit_state_json, '') AS edit_state_json
                FROM scratchpad_images
                WHERE image_name = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (clean_name,),
            ).fetchone()
        if row is None:
            return None
        return {
            "image_data": row["image_data"],
            "original_image_data": row["original_image_data"],
            "edit_state_json": row["edit_state_json"] or "",
        }

    def save_image_edit_state(
        self,
        scratchpad_id: int,
        image_name: str,
        image_data: bytes,
        original_image_data: Optional[bytes],
        edit_state_json: str,
        mime_type: str = "image/jpeg",
    ) -> int:
        """Explicitly replaces baked JPEG, original_image_data, and edit_state_json."""
        clean_name = _normalize_image_name(image_name)
        conn = self.db.get_connection()
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO scratchpad_images (
                    scratchpad_id, image_name, image_data, mime_type,
                    original_image_data, edit_state_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(scratchpad_id, image_name) DO UPDATE SET
                    image_data = excluded.image_data,
                    mime_type = excluded.mime_type,
                    original_image_data = excluded.original_image_data,
                    edit_state_json = excluded.edit_state_json
                """,
                (
                    int(scratchpad_id),
                    clean_name,
                    image_data,
                    mime_type,
                    original_image_data,
                    edit_state_json or "",
                ),
            )
            return cursor.lastrowid

    def get_images_for_scratchpad(self, scratchpad_id: int) -> Dict[str, bytes]:
        """Returns a mapping of {image_name: image_bytes} for the given scratchpad."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT image_name, image_data
            FROM scratchpad_images
            WHERE scratchpad_id = ?
            """,
            (scratchpad_id,),
        ).fetchall()
        return {row["image_name"]: row["image_data"] for row in rows}

    def get_image(self, scratchpad_id: int, image_name: str) -> Optional[bytes]:
        """Retrieves raw image bytes for a single image."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT image_data
            FROM scratchpad_images
            WHERE scratchpad_id = ? AND image_name = ?
            """,
            (scratchpad_id, image_name),
        ).fetchone()
        return row["image_data"] if row else None

    def get_image_by_name(self, image_name: str) -> Optional[bytes]:
        """Retrieves raw image bytes matching image_name across scratchpads."""
        conn = self.db.get_connection()
        row = conn.execute(
            """
            SELECT image_data
            FROM scratchpad_images
            WHERE image_name = ?
            """,
            (image_name,),
        ).fetchone()
        return row["image_data"] if row else None

    def get_image_blob(
        self,
        image_uuid: str,
        scratchpad_id: Optional[int] = None,
    ) -> Optional[bytes]:
        """Retrieves stored JPEG binary bytes for *image_uuid* (normalized local name)."""
        clean_name = _normalize_image_name(image_uuid)
        if not clean_name:
            return None
        if scratchpad_id is not None:
            blob = self.get_image(int(scratchpad_id), clean_name)
            if blob is not None:
                return blob
        return self.get_image_by_name(clean_name)

    def get_image_ocr(
        self,
        image_uuid: str,
        scratchpad_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Returns stored OCR fields for *image_uuid* or None if image row does not exist."""
        clean_name = _normalize_image_name(image_uuid)
        if not clean_name:
            return None
        conn = self.db.get_connection()
        row = None
        if scratchpad_id is not None:
            row = conn.execute(
                """
                SELECT id, scratchpad_id, image_name,
                       COALESCE(ocr_summary, '') AS ocr_summary,
                       COALESCE(ocr_text, '') AS ocr_text,
                       COALESCE(ocr_model, '') AS ocr_model,
                       COALESCE(ocr_updated_at, '') AS ocr_updated_at
                FROM scratchpad_images
                WHERE scratchpad_id = ? AND image_name = ?
                """,
                (int(scratchpad_id), clean_name),
            ).fetchone()
        if row is None:
            row = conn.execute(
                """
                SELECT id, scratchpad_id, image_name,
                       COALESCE(ocr_summary, '') AS ocr_summary,
                       COALESCE(ocr_text, '') AS ocr_text,
                       COALESCE(ocr_model, '') AS ocr_model,
                       COALESCE(ocr_updated_at, '') AS ocr_updated_at
                FROM scratchpad_images
                WHERE image_name = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (clean_name,),
            ).fetchone()
        return dict(row) if row is not None else None

    def update_image_ocr(
        self,
        image_uuid: str,
        ocr_summary: str,
        ocr_text: str,
        ocr_model: str,
        ocr_updated_at: str,
        *,
        scratchpad_id: Optional[int] = None,
    ) -> bool:
        """Atomically stores Vision OCR text and metadata on scratchpad_images (triggers FTS5 sync)."""
        clean_name = _normalize_image_name(image_uuid)
        if not clean_name:
            return False
        conn = self.db.get_connection()
        with conn:
            if scratchpad_id is not None:
                cursor = conn.execute(
                    """
                    UPDATE scratchpad_images
                    SET ocr_summary = ?, ocr_text = ?, ocr_model = ?, ocr_updated_at = ?
                    WHERE scratchpad_id = ? AND image_name = ?
                    """,
                    (
                        ocr_summary or "",
                        ocr_text or "",
                        ocr_model or "",
                        ocr_updated_at or "",
                        int(scratchpad_id),
                        clean_name,
                    ),
                )
                if cursor.rowcount > 0:
                    return True
            cursor = conn.execute(
                """
                UPDATE scratchpad_images
                SET ocr_summary = ?, ocr_text = ?, ocr_model = ?, ocr_updated_at = ?
                WHERE image_name = ?
                """,
                (
                    ocr_summary or "",
                    ocr_text or "",
                    ocr_model or "",
                    ocr_updated_at or "",
                    clean_name,
                ),
            )
            return cursor.rowcount > 0

    def get_ocr_text_for_scratchpad(self, scratchpad_id: int) -> str:
        """Returns combined searchable Vision OCR text across all screenshots of a ticket."""
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT COALESCE(ocr_summary, '') AS ocr_summary,
                   COALESCE(ocr_text, '') AS ocr_text
            FROM scratchpad_images
            WHERE scratchpad_id = ?
              AND (trim(COALESCE(ocr_summary, '')) != '' OR trim(COALESCE(ocr_text, '')) != '')
            ORDER BY id ASC
            """,
            (int(scratchpad_id),),
        ).fetchall()
        parts: list[str] = []
        for row in rows:
            seg = " ".join(p.strip() for p in (row["ocr_summary"], row["ocr_text"]) if p and p.strip())
            if seg:
                parts.append(seg)
        return "\n".join(parts)

    def delete_unreferenced_images(self, scratchpad_id: int, active_image_names: Set[str]) -> int:
        """
        Removes image BLOBs belonging to scratchpad_id whose image_name is no longer
        present in active_image_names. Keeps the database lean.
        """
        conn = self.db.get_connection()
        with conn:
            if not active_image_names:
                cursor = conn.execute(
                    "DELETE FROM scratchpad_images WHERE scratchpad_id = ?",
                    (scratchpad_id,),
                )
            else:
                placeholders = ",".join("?" for _ in active_image_names)
                sql = f"""
                    DELETE FROM scratchpad_images
                    WHERE scratchpad_id = ? AND image_name NOT IN ({placeholders})
                """
                params = [scratchpad_id] + list(active_image_names)
                cursor = conn.execute(sql, params)
            return cursor.rowcount

    def delete_images_for_scratchpad(self, scratchpad_id: int) -> None:
        """Deletes all images associated with a scratchpad."""
        conn = self.db.get_connection()
        with conn:
            conn.execute(
                "DELETE FROM scratchpad_images WHERE scratchpad_id = ?",
                (scratchpad_id,),
            )

