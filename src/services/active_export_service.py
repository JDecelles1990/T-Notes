"""Active-only multi-pane export service for T-Notes workspace tabs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from src.services.backup_service import BackupService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService


@dataclass(frozen=True)
class ActiveExportSummary:
    """Summary returned after exporting open active tickets from workspace panes."""

    exported_count: int
    primary_count: int
    split_count: int
    exported_files: List[Path]
    skipped_non_active: int


class ActiveExportService:
    """Exports only currently open active tickets cleanly into folders without archived history."""

    def __init__(
        self,
        scratchpad_service: ScratchpadService,
        image_service: Optional[ImageService] = None,
    ) -> None:
        self.scratchpad_service = scratchpad_service
        self.image_service = image_service or getattr(scratchpad_service, "image_service", None)

    @staticmethod
    def _dedupe_ids(ids: Sequence[int]) -> List[int]:
        seen: Set[int] = set()
        ordered: List[int] = []
        for sid in ids:
            if sid is None:
                continue
            sid_int = int(sid)
            if sid_int not in seen:
                seen.add(sid_int)
                ordered.append(sid_int)
        return ordered

    @staticmethod
    def _sanitize_unique_filename(ticket: Dict[str, object], used_names: Set[str]) -> str:
        t_num = ScratchpadService.sanitize_filename_part(str(ticket.get("ticket_number") or ""))
        client = ScratchpadService.sanitize_filename_part(str(ticket.get("client_name") or ""))
        title = ScratchpadService.sanitize_filename_part(str(ticket.get("title") or ""))[:40].strip("_")

        parts = [p for p in (t_num or f"Ticket_{ticket.get('id', 'note')}", client, title) if p]
        base = "_".join(parts) or "Ticket"

        candidate = f"{base}.md"
        counter = 2
        while candidate.lower() in used_names:
            candidate = f"{base}_{counter}.md"
            counter += 1
        used_names.add(candidate.lower())
        return candidate

    def _export_ticket_into_dir(
        self,
        ticket: Dict[str, object],
        target_dir: Path,
        used_names: Set[str],
    ) -> Path:
        tid = int(ticket["id"])
        filename = self._sanitize_unique_filename(ticket, used_names)
        dest_file = target_dir / filename

        ticket_num = str(ticket.get("ticket_number") or f"TICK-{tid}")
        client = str(ticket.get("client_name") or "").strip()
        title = str(ticket.get("title") or "").strip()

        header_parts = [f"#{ticket_num}"]
        if client:
            header_parts.append(client)
        if title:
            header_parts.append(title)
        header = " — ".join(header_parts)

        html = str(ticket.get("content_html") or "")
        body_md = BackupService._html_to_clean_markdown(html)
        if not body_md:
            body_md = ScratchpadService.convert_html_to_clean_text(html)

        images: Dict[str, bytes] = {}
        if self.image_service is not None and getattr(self.image_service, "repo", None) is not None:
            images = self.image_service.repo.get_images_for_scratchpad(tid)
        if images:
            img_dir = target_dir / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            for img_name, img_bytes in images.items():
                safe_img_name = Path(img_name).name
                if safe_img_name:
                    (img_dir / safe_img_name).write_bytes(img_bytes)

        content = f"# {header}\n\n{body_md}\n" if body_md else f"# {header}\n"
        dest_file.write_text(content, encoding="utf-8")
        return dest_file

    def _load_active_tickets(self, ids: Sequence[int]) -> tuple[List[Dict[str, object]], int]:
        active: List[Dict[str, object]] = []
        skipped = 0
        for sid in self._dedupe_ids(ids):
            ticket = self.scratchpad_service.get_ticket(sid)
            if not ticket or ticket.get("status") != "active":
                skipped += 1
                continue
            active.append(ticket)
        return active, skipped

    def export_two_pane_folders(
        self,
        destination_dir: Path,
        primary_ids: Sequence[int],
        split_ids: Sequence[int],
    ) -> ActiveExportSummary:
        """Exports open active tickets into 1_Active_Pane and 2_Split_Pane subfolders."""
        root = Path(destination_dir)
        active_dir = root / "1_Active_Pane"
        split_dir = root / "2_Split_Pane"
        active_dir.mkdir(parents=True, exist_ok=True)
        split_dir.mkdir(parents=True, exist_ok=True)

        exported_files: List[Path] = []
        primary_tickets, skipped_primary = self._load_active_tickets(primary_ids)
        split_tickets, skipped_split = self._load_active_tickets(split_ids)

        used_primary: Set[str] = set()
        for ticket in primary_tickets:
            exported_files.append(self._export_ticket_into_dir(ticket, active_dir, used_primary))

        used_split: Set[str] = set()
        for ticket in split_tickets:
            exported_files.append(self._export_ticket_into_dir(ticket, split_dir, used_split))

        return ActiveExportSummary(
            exported_count=len(exported_files),
            primary_count=len(primary_tickets),
            split_count=len(split_tickets),
            exported_files=exported_files,
            skipped_non_active=skipped_primary + skipped_split,
        )

    def export_all_active_flat(
        self,
        destination_dir: Path,
        primary_ids: Sequence[int],
        split_ids: Sequence[int],
    ) -> ActiveExportSummary:
        """Exports all deduplicated open active tickets across both panes into one folder."""
        root = Path(destination_dir)
        root.mkdir(parents=True, exist_ok=True)

        combined_ids = list(primary_ids) + list(split_ids)
        active_tickets, skipped = self._load_active_tickets(combined_ids)

        exported_files: List[Path] = []
        used_names: Set[str] = set()
        for ticket in active_tickets:
            exported_files.append(self._export_ticket_into_dir(ticket, root, used_names))

        primary_set = {int(t["id"]) for t in active_tickets if int(t["id"]) in set(self._dedupe_ids(primary_ids))}
        split_set = {int(t["id"]) for t in active_tickets if int(t["id"]) in set(self._dedupe_ids(split_ids))}

        return ActiveExportSummary(
            exported_count=len(exported_files),
            primary_count=len(primary_set),
            split_count=len(split_set),
            exported_files=exported_files,
            skipped_non_active=skipped,
        )
