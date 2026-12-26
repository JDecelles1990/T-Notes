"""Automated SQLite database snapshot backups and bulk notes ZIP export."""

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Set
import uuid
import zipfile

from src.config import DEFAULT_DB_PATH
from src.core.zip_export import (
    ZIP_CURRENT_FOLDER,
    ZIP_HISTORY_FOLDER,
    ZIP_IMAGES_FOLDER,
    build_categorized_note_zip_path,
    compute_relative_zip_asset_path,
    resolve_note_zip_dir,
    sanitize_zip_image_name,
)
from src.database.connection import DatabaseManager
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository


@dataclass(frozen=True)
class ZipExportSummary:
    """Summary metadata produced by BackupService.export_all_notes_to_zip()."""

    zip_path: Path
    current_count: int
    history_count: int
    total_count: int
    total_images: int
    history_company_count: int
    history_company_counts: Dict[str, int]

    def format_status_message(self) -> str:
        """Returns a concise human-readable export completion breakdown."""
        if self.history_count > 0:
            company_word = "company" if self.history_company_count == 1 else "companies"
            return (
                f"Exported {self.current_count} current and {self.history_count} history notes "
                f"({self.history_company_count} {company_word}) to {self.zip_path.name}"
            )
        return (
            f"Exported {self.current_count} current and 0 history notes "
            f"to {self.zip_path.name}"
        )


class BackupService:
    """Manages online daily database snapshots with 7-day retention and bulk ZIP exports."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        scratchpad_repo: Optional[ScratchpadRepository] = None,
        image_repo: Optional[ImageRepository] = None,
        backup_dir: Optional[Path] = None,
    ):
        self.db_manager = db_manager
        self.scratchpad_repo = scratchpad_repo or ScratchpadRepository(db_manager)
        self.image_repo = image_repo or ImageRepository(db_manager)
        self.backup_dir = backup_dir or (DEFAULT_DB_PATH.parent / "backups")
        self.last_export_summary: Optional[ZipExportSummary] = None

    def create_backup_snapshot(self, custom_path: Optional[Path] = None, retention_days: int = 7) -> Path:
        """
        Creates a consistent, online SQLite database snapshot using SQLite's backup API.
        Guarantees zero database locking, WAL consistency, and prunes snapshots older than retention_days.
        """
        today_str = datetime.now().strftime("%Y-%m-%d")
        target_path = custom_path or (self.backup_dir / f"techpad_{today_str}.db.bak")
        target_path.parent.mkdir(parents=True, exist_ok=True)

        source_conn = self.db_manager.get_connection()
        dest_conn = sqlite3.connect(str(target_path))
        try:
            source_conn.backup(dest_conn)
        finally:
            dest_conn.close()

        self.purge_old_backups(retention_days=retention_days)
        return target_path

    def maybe_run_daily_backup(self, retention_days: int = 7) -> Optional[Path]:
        """Runs the daily snapshot if none exists for today."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        expected_file = self.backup_dir / f"techpad_{today_str}.db.bak"
        if not expected_file.exists():
            return self.create_backup_snapshot(expected_file, retention_days=retention_days)
        return None

    def purge_old_backups(self, retention_days: int = 7) -> int:
        """Deletes database snapshots older than retention_days."""
        if not self.backup_dir.is_dir():
            return 0
        cutoff = datetime.now() - timedelta(days=retention_days)
        purged = 0
        for item in self.backup_dir.glob("techpad_*.db.bak"):
            try:
                mtime = datetime.fromtimestamp(item.stat().st_mtime)
                if mtime < cutoff:
                    item.unlink(missing_ok=True)
                    purged += 1
            except Exception:
                pass
        return purged

    def list_backups(self) -> List[Dict[str, Any]]:
        """Lists available backup snapshots sorted newest first."""
        if not self.backup_dir.is_dir():
            return []
        results = []
        for item in sorted(self.backup_dir.glob("techpad_*.db.bak"), reverse=True):
            try:
                stat = item.stat()
                results.append({
                    "filename": item.name,
                    "path": str(item),
                    "size_bytes": stat.st_size,
                    "created_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })
            except Exception:
                pass
        return results

    def export_all_notes_to_zip(self, zip_path: Path) -> Path:
        """
        Exports all active and archived tickets into a self-contained categorized ZIP archive:
        - current/<note>.md (active notes, flat)
        - history/<Company>/<note>.md (archived notes grouped by sanitized company folder)
        - images/<img_file>.jpg (embedded screenshots linked with depth-aware relative paths)
        - manifest.json (machine-readable index and summary counts)
        """
        zip_path = Path(zip_path)
        zip_path.parent.mkdir(parents=True, exist_ok=True)

        active_tickets = self.scratchpad_repo.get_active()
        archived_tickets = self.scratchpad_repo.get_archived(limit=999999)
        categorized_tickets = [(t, False) for t in active_tickets] + [
            (t, True) for t in archived_tickets
        ]

        manifest_entries: List[Dict[str, Any]] = []
        collected_images: Dict[str, bytes] = {}
        used_paths: Set[str] = set()
        canonical_folders: Dict[str, str] = {}
        emitted_dirs: Set[str] = {f"{ZIP_CURRENT_FOLDER}/", f"{ZIP_HISTORY_FOLDER}/"}
        history_company_counts: Dict[str, int] = {}
        current_count = 0
        history_count = 0

        tmp_path = zip_path.parent / (
            f"{zip_path.stem}_{os.getpid()}_{uuid.uuid4().hex[:8]}.zip.tmp"
        )

        try:
            with zipfile.ZipFile(str(tmp_path), "w", zipfile.ZIP_DEFLATED) as zf:
                # Always emit explicit top-level category directories even when empty
                zf.writestr(f"{ZIP_CURRENT_FOLDER}/", b"")
                zf.writestr(f"{ZIP_HISTORY_FOLDER}/", b"")

                for ticket, is_hist in categorized_tickets:
                    tid = ticket["id"]
                    raw_status = str(ticket.get("status") or ("archived" if is_hist else "active")).lower()
                    is_archived = bool(is_hist or raw_status == "archived")
                    category = ZIP_HISTORY_FOLDER if is_archived else ZIP_CURRENT_FOLDER
                    client_name = ticket.get("client_name") or ""

                    target_dir = resolve_note_zip_dir(
                        is_archived,
                        client_name,
                        canonical_folders,
                    )
                    company_folder: Optional[str] = None
                    if is_archived:
                        company_folder = target_dir.split("/", 1)[1]
                        history_count += 1
                        history_company_counts[company_folder] = (
                            history_company_counts.get(company_folder, 0) + 1
                        )
                        dir_entry = f"{target_dir}/"
                        if dir_entry not in emitted_dirs:
                            zf.writestr(dir_entry, b"")
                            emitted_dirs.add(dir_entry)
                    else:
                        current_count += 1

                    ticket_num = ticket.get("ticket_number") or f"TICK-{tid}"
                    clean_num = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(ticket_num)).strip("_")
                    title = ticket.get("title") or "Untitled"
                    clean_title = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(title))[:40].strip("_")
                    if clean_num and clean_title:
                        base_name = f"{clean_num}_{clean_title}"
                    else:
                        base_name = clean_num or clean_title or f"TICK-{tid}"

                    note_zip_path = build_categorized_note_zip_path(
                        target_dir,
                        base_name,
                        "md",
                        used_paths,
                    )

                    # Fetch images for this ticket
                    images = self.image_repo.get_images_for_scratchpad(tid)
                    for img_name, img_bytes in images.items():
                        safe_img_name = sanitize_zip_image_name(img_name)
                        if safe_img_name:
                            collected_images[safe_img_name] = img_bytes

                    # Format markdown content with depth-aware relative image links
                    html = ticket.get("content_html") or ""
                    md_content = self._html_to_clean_markdown(html, note_zip_path=note_zip_path)

                    duration_seconds = ticket.get(
                        "elapsed_seconds",
                        ticket.get("duration_seconds", 0),
                    ) or 0
                    frontmatter = (
                        f"---\n"
                        f"id: {tid}\n"
                        f"ticket_number: \"{ticket_num}\"\n"
                        f"client_name: \"{client_name}\"\n"
                        f"title: \"{title}\"\n"
                        f"status: \"{raw_status}\"\n"
                        f"category: \"{category}\"\n"
                        f"created_at: \"{ticket.get('created_at', '')}\"\n"
                        f"updated_at: \"{ticket.get('updated_at', '')}\"\n"
                        f"duration_seconds: {duration_seconds}\n"
                        f"---\n\n"
                        f"# {ticket_num}: {title}\n\n"
                        f"{md_content}\n"
                    )

                    zf.writestr(note_zip_path, frontmatter.encode("utf-8"))

                    manifest_entries.append({
                        "id": tid,
                        "ticket_number": ticket_num,
                        "title": title,
                        "client_name": client_name,
                        "status": raw_status,
                        "category": category,
                        "company_folder": company_folder,
                        "path": note_zip_path,
                        "file": note_zip_path,
                        "image_count": len(images),
                    })

                # Write collected images
                for img_name, img_bytes in collected_images.items():
                    zf.writestr(f"{ZIP_IMAGES_FOLDER}/{img_name}", img_bytes)

                sorted_company_counts = dict(sorted(history_company_counts.items()))
                total_count = current_count + history_count

                # Write manifest.json
                manifest_data = {
                    "export_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "current_count": current_count,
                    "history_count": history_count,
                    "total_count": total_count,
                    "total_tickets": total_count,
                    "total_images": len(collected_images),
                    "history_company_count": len(sorted_company_counts),
                    "history_company_counts": sorted_company_counts,
                    "tickets": manifest_entries,
                }
                zf.writestr("manifest.json", json.dumps(manifest_data, indent=2).encode("utf-8"))

            os.replace(str(tmp_path), str(zip_path))
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        self.last_export_summary = ZipExportSummary(
            zip_path=zip_path,
            current_count=current_count,
            history_count=history_count,
            total_count=current_count + history_count,
            total_images=len(collected_images),
            history_company_count=len(history_company_counts),
            history_company_counts=dict(sorted(history_company_counts.items())),
        )
        return zip_path

    @staticmethod
    def _html_to_clean_markdown(html: str, note_zip_path: Optional[str] = None) -> str:
        """Converts HTML markup into readable Markdown with image and checklist formatting."""
        if not html:
            return ""

        text = html
        # Strip non-body document metadata/styles serialized by QTextDocument.toHtml()
        text = re.sub(r"<head\b[^>]*>.*?</head>", "", text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r"<style\b[^>]*>.*?</style>", "", text, flags=re.IGNORECASE | re.DOTALL)

        def _replace_img(match: re.Match[str]) -> str:
            raw_src = match.group(1).strip()
            lower_src = raw_src.lower()
            if lower_src.startswith(("http://", "https://", "data:")):
                return f"![Screenshot]({raw_src})"
            stripped = re.sub(r"^image://local/", "", raw_src, flags=re.IGNORECASE)
            leaf = sanitize_zip_image_name(stripped) or stripped
            if note_zip_path:
                rel = compute_relative_zip_asset_path(
                    note_zip_path,
                    f"{ZIP_IMAGES_FOLDER}/{leaf}",
                )
            else:
                rel = f"../{ZIP_IMAGES_FOLDER}/{leaf}"
            return f"![Screenshot]({rel})"

        # Convert images: image://local/<uuid>.jpg -> ![Screenshot](<relative_path>)
        text = re.sub(
            r'<img[^>]*src=["\']([^"\']+)["\'][^>]*>',
            _replace_img,
            text,
            flags=re.IGNORECASE,
        )

        # Convert checklists
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\[\s*\]</a>', '- [ ]', text, flags=re.IGNORECASE)
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\[[✔xX]\]</a>', '- [x]', text, flags=re.IGNORECASE)

        # Convert headings
        text = re.sub(r'<h1[^>]*>(.*?)</h1>', r'# \1\n\n', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<h2[^>]*>(.*?)</h2>', r'## \1\n\n', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<h3[^>]*>(.*?)</h3>', r'### \1\n\n', text, flags=re.IGNORECASE | re.DOTALL)

        # Convert code blocks
        text = re.sub(r'<div[^>]*font-family:\s*Consolas[^>]*>.*?<code>(.*?)</code>.*?</div>', r'```\n\1\n```\n\n', text, flags=re.IGNORECASE | re.DOTALL)

        # Convert simple tags
        text = re.sub(r'<strong[^>]*>(.*?)</strong>', r'**\1**', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<b[^>]*>(.*?)</b>', r'**\1**', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<em[^>]*>(.*?)</em>', r'*\1*', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<i[^>]*>(.*?)</i>', r'*\1*', text, flags=re.IGNORECASE | re.DOTALL)

        # Line breaks and paragraphs
        text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>', '\n\n', text, flags=re.IGNORECASE)

        # Strip remaining tags
        text = re.sub(r'<[^>]+>', '', text)

        # Unescape HTML entities
        text = (
            text.replace('&nbsp;', ' ')
            .replace('&amp;', '&')
            .replace('&lt;', '<')
            .replace('&gt;', '>')
            .replace('&quot;', '"')
            .replace('&#39;', "'")
        )

        # Clean excess blank lines
        return re.sub(r'\n{3,}', '\n\n', text).strip()

