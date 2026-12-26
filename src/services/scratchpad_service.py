"""Business logic service for scratchpad operations and note formatting."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from src.config import DEFAULT_EXPORT_DIR
from typing import Any, Dict, List, Optional, Tuple
from src.core.constants import STATUS_ACTIVE, STATUS_ARCHIVED, TICKET_SKELETONS
from src.core.contacts_model import (
    ROLE_SUPERVISOR_PERMS,
    ROLE_SUPERVISOR_TECH,
    ROLE_VIP,
    CompanyContact,
    TicketContactRef,
    TicketContactsBundle,
)
from src.database.history_fts import HistorySearchResult, find_related_history as _find_related_history
from src.repositories.company_contact_repository import CompanyContactRepository
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository, _UNSET
from src.repositories.template_repository import TemplateRepository
from src.services.image_service import ImageService
from src.services.snippet_sanitizer import sanitize_preview_snippet
from src.services.stopwatch_service import StopwatchService


@dataclass(frozen=True)
class SaveReceipt:
    """Application acknowledgement; never an M365 wire envelope or approval.

    Errors raise before any saved receipt exists. Synchronous callers own the
    attempted editor revision and must reject an acknowledgement for older edits.
    """

    ticket_id: int
    attempted_revision: int
    persisted_revision: int | None
    status: str
    error_code: str | None = None


class ScratchpadService:
    """Orchestrates scratchpad creation, persistence, image synchronization, and note export."""

    def __init__(
        self,
        scratchpad_repo: ScratchpadRepository,
        image_service: ImageService,
        template_repo: Optional[TemplateRepository] = None,
    ):
        self.repo = scratchpad_repo
        self.image_service = image_service
        self.template_repo = template_repo or TemplateRepository(scratchpad_repo.db)
        self.contact_repo = CompanyContactRepository(scratchpad_repo.db)
        self._company_repo = M365CompanyRepository(scratchpad_repo.db)

    def create_ticket(
        self,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        content_html: str = "",
        tab_order: Optional[int] = None,
        elapsed_seconds: int = 0,
        company_id: Any = _UNSET,
    ) -> Dict[str, Any]:
        """Creates a new active ticket scratchpad."""
        active = self.repo.get_active()
        if tab_order is None:
            tab_order = len(active)

        if not ticket_number.strip():
            # Generate next default ticket number
            ticket_number = f"T-{len(active) + 101}"

        scratchpad_id = self.repo.create(
            ticket_number=ticket_number,
            client_name=client_name,
            title=title,
            content_html=content_html,
            status=STATUS_ACTIVE,
            tab_order=tab_order,
            elapsed_seconds=elapsed_seconds,
            company_id=company_id,
        )
        return self.repo.get_by_id(scratchpad_id) or {}

    def update_elapsed_time(self, scratchpad_id: int, elapsed_seconds: int) -> None:
        """Persists cumulative troubleshooting time in seconds."""
        self.repo.update_elapsed_time(scratchpad_id, elapsed_seconds)

    def get_ticket(self, scratchpad_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves ticket data by ID."""
        return self.repo.get_by_id(scratchpad_id)

    def get_tickets_by_client(self, client_name: str) -> List[Dict[str, Any]]:
        """Retrieves non-deleted tickets referencing the given client name."""
        return self.repo.get_by_client_name(client_name)

    def get_tickets_for_company(self, company_id: str = "", client_name: str = "") -> List[Dict[str, Any]]:
        """Retrieves non-deleted tickets linked by company_id or unlinked matching client_name."""
        return self.repo.get_by_company(company_id=company_id, client_name=client_name)

    def get_active_tickets(self) -> List[Dict[str, Any]]:
        """Retrieves all active tickets in tab order."""
        return self.repo.get_active()

    def get_archived_tickets(
        self,
        limit: int = 100,
        offset: int = 0,
        taxonomy_slug: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieves archived tickets, optionally filtered by taxonomy tag."""
        return self.repo.get_archived(limit=limit, offset=offset, taxonomy_slug=taxonomy_slug)

    def save_content(
        self,
        scratchpad_id: int,
        content_html: str,
        in_memory_images: Dict[str, bytes],
        expected_revision: int = 0,
        *,
        in_memory_image_edits: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> SaveReceipt:
        """Acknowledge the snapshot only after HTML and images commit together."""
        active = self.image_service.extract_referenced_image_names(content_html)
        if in_memory_image_edits:
            self.repo.save_content_with_images(
                scratchpad_id,
                content_html,
                dict(in_memory_images),
                active,
                image_edits=dict(in_memory_image_edits),
            )
        else:
            self.repo.save_content_with_images(scratchpad_id, content_html, dict(in_memory_images), active)
        return SaveReceipt(scratchpad_id, expected_revision, expected_revision, "saved")

    def update_metadata(
        self,
        scratchpad_id: int,
        ticket_number: str,
        client_name: str,
        title: str,
        company_id: Any = _UNSET,
    ) -> None:
        """Updates ticket metadata and optional linked company_id."""
        self.repo.update_metadata(
            scratchpad_id,
            ticket_number,
            client_name,
            title,
            company_id=company_id,
        )

    def _resolve_ticket_company_id(self, ticket: Dict[str, Any]) -> str:
        cid = str(ticket.get("company_id") or "").strip()
        if cid:
            return cid
        client_name = str(ticket.get("client_name") or "").strip()
        if not client_name:
            return ""
        try:
            comp = self._company_repo.get_company_by_name(client_name)
        except Exception:
            return ""
        return str(comp["company_id"]) if comp is not None else ""

    @staticmethod
    def _build_contact_ref(
        contact_id: Optional[int],
        snap_name: str,
        snap_email: str,
        snap_phone: str,
        contacts_by_id: Dict[int, CompanyContact],
        vip_emails: set[str],
    ) -> Optional[TicketContactRef]:
        live: Optional[CompanyContact] = None
        if contact_id is not None:
            live = contacts_by_id.get(int(contact_id))

        if live is not None:
            return TicketContactRef(
                contact_id=live.id,
                full_name=live.full_name,
                email=live.email,
                phone=live.phone,
                job_title=live.job_title,
                is_vip=live.is_vip,
            )

        clean_name = str(snap_name or "").strip()
        clean_email = str(snap_email or "").strip()
        clean_phone = str(snap_phone or "").strip()
        if not (clean_name or clean_email or clean_phone):
            return None
        is_vip = bool(clean_email and clean_email.casefold() in vip_emails)
        return TicketContactRef(
            contact_id=None,
            full_name=clean_name,
            email=clean_email,
            phone=clean_phone,
            job_title="",
            is_vip=is_vip,
        )

    def get_ticket_contacts_bundle(self, scratchpad_id: int) -> TicketContactsBundle:
        """Resolves per-ticket Main Contact / Creator plus auto-attached company escalation & VIP contacts."""
        ticket = self.repo.get_by_id(scratchpad_id)
        if not ticket:
            return TicketContactsBundle(
                main_contact=None,
                ticket_creator=None,
                creator_same_as_main=True,
            )

        cid = self._resolve_ticket_company_id(ticket)
        company_contacts = self.contact_repo.list_for_company(cid) if cid else []
        contacts_by_id: Dict[int, CompanyContact] = {
            c.id: c for c in company_contacts if c.id is not None
        }

        sup_tech = tuple(c for c in company_contacts if ROLE_SUPERVISOR_TECH in c.roles)
        sup_perms = tuple(c for c in company_contacts if ROLE_SUPERVISOR_PERMS in c.roles)
        vips = tuple(c for c in company_contacts if ROLE_VIP in c.roles)
        vip_emails = {
            c.email.strip().casefold() for c in vips if (c.email or "").strip()
        }

        raw_main_id = ticket.get("main_contact_id")
        main_id = int(raw_main_id) if raw_main_id is not None else None
        if main_id is not None and main_id not in contacts_by_id:
            external_main = self.contact_repo.get_by_id(main_id)
            if external_main is not None:
                contacts_by_id[main_id] = external_main
        main_ref = self._build_contact_ref(
            main_id,
            str(ticket.get("main_contact_name") or ""),
            str(ticket.get("main_contact_email") or ""),
            str(ticket.get("main_contact_phone") or ""),
            contacts_by_id,
            vip_emails,
        )

        creator_same = bool(ticket.get("creator_same_as_main"))
        if creator_same:
            creator_ref = main_ref
        else:
            raw_creator_id = ticket.get("creator_contact_id")
            creator_id = int(raw_creator_id) if raw_creator_id is not None else None
            if creator_id is not None and creator_id not in contacts_by_id:
                external_creator = self.contact_repo.get_by_id(creator_id)
                if external_creator is not None:
                    contacts_by_id[creator_id] = external_creator
            creator_ref = self._build_contact_ref(
                creator_id,
                str(ticket.get("creator_contact_name") or ""),
                str(ticket.get("creator_contact_email") or ""),
                str(ticket.get("creator_contact_phone") or ""),
                contacts_by_id,
                vip_emails,
            )

        return TicketContactsBundle(
            main_contact=main_ref,
            ticket_creator=creator_ref,
            creator_same_as_main=creator_same,
            supervisor_1_tech=sup_tech,
            supervisor_2_perms=sup_perms,
            vip_contacts=vips,
        )

    def save_ticket_contacts(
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
    ) -> TicketContactsBundle:
        """Persists per-ticket Main Contact & Ticket Creator with live-contact snapshot sync."""
        m_name = str(main_contact_name or "").strip()
        m_email = str(main_contact_email or "").strip().lower()
        m_phone = str(main_contact_phone or "").strip()
        m_id = int(main_contact_id) if main_contact_id is not None else None

        if m_id is not None:
            live_main = self.contact_repo.get_by_id(m_id)
            if live_main is not None:
                if not m_name:
                    m_name = live_main.full_name
                if not m_email:
                    m_email = live_main.email
                if not m_phone:
                    m_phone = live_main.phone
            else:
                m_id = None

        same_flag = bool(creator_same_as_main)
        if same_flag:
            c_id = None
            c_name = ""
            c_email = ""
            c_phone = ""
        else:
            c_name = str(creator_contact_name or "").strip()
            c_email = str(creator_contact_email or "").strip().lower()
            c_phone = str(creator_contact_phone or "").strip()
            c_id = int(creator_contact_id) if creator_contact_id is not None else None
            if c_id is not None:
                live_creator = self.contact_repo.get_by_id(c_id)
                if live_creator is not None:
                    if not c_name:
                        c_name = live_creator.full_name
                    if not c_email:
                        c_email = live_creator.email
                    if not c_phone:
                        c_phone = live_creator.phone
                else:
                    c_id = None

        self.repo.update_ticket_contacts(
            scratchpad_id,
            main_contact_id=m_id,
            main_contact_name=m_name,
            main_contact_email=m_email,
            main_contact_phone=m_phone,
            creator_same_as_main=same_flag,
            creator_contact_id=c_id,
            creator_contact_name=c_name,
            creator_contact_email=c_email,
            creator_contact_phone=c_phone,
        )
        return self.get_ticket_contacts_bundle(scratchpad_id)

    def is_ticket_vip_requester(self, scratchpad_id: int) -> bool:
        """Returns True if the ticket's Main Contact or Ticket Creator is flagged VIP."""
        if not scratchpad_id:
            return False
        return self.get_ticket_contacts_bundle(int(scratchpad_id)).has_vip_requester

    def update_tab_orders(self, orders: List[Tuple[int, int]]) -> None:
        """Updates tab ordering for active scratchpads."""
        self.repo.update_tab_orders(orders)

    def archive_ticket(self, scratchpad_id: int) -> Optional[Dict[str, Any]]:
        """
        Archives a ticket:
        1. Captures the creation time and archiving timestamp.
        2. Computes the total lifespan the tab was open (wall-clock duration).
        3. Appends a structured audit summary block to the ticket's HTML content.
        4. Updates status to 'archived' and records archived_at timestamp.
        """
        ticket = self.repo.get_by_id(scratchpad_id)
        if not ticket:
            return None

        now_dt = datetime.now(timezone.utc)
        archived_at_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        # Parse created_at and calculate total open duration
        created_str = str(ticket.get("created_at", ""))
        total_open_str = "N/A"
        if created_str:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                try:
                    created_dt = datetime.strptime(created_str.split(".")[0], fmt).replace(tzinfo=timezone.utc)
                    delta = now_dt - created_dt
                    total_secs = int(max(0, delta.total_seconds()))
                    hrs = total_secs // 3600
                    mins = (total_secs % 3600) // 60
                    secs = total_secs % 60
                    if hrs > 0:
                        total_open_str = f"{hrs}h {mins}m {secs}s"
                    elif mins > 0:
                        total_open_str = f"{mins}m {secs}s"
                    else:
                        total_open_str = f"{secs}s"
                    break
                except ValueError:
                    continue

        elapsed_seconds = ticket.get("elapsed_seconds", 0) or 0
        stopwatch_fmt = StopwatchService.format_time(elapsed_seconds)

        # Generate audit footer HTML
        audit_html = (
            f'<div class="ticket-archive-audit" style="margin-top: 20px; padding: 10px 14px; '
            f'background-color: #1e1e1e; border: 1px solid #3c3c3c; border-left: 4px solid #007acc; '
            f'border-radius: 4px; font-family: Consolas, monospace; font-size: 11px; color: #a0a0a0;">'
            f'<div style="font-weight: bold; color: #4fc1ff; margin-bottom: 6px;">📦 Ticket Archive Audit Summary</div>'
            f'<div>• <b>Tab Created:</b> {created_str} UTC</div>'
            f'<div>• <b>Tab Archived:</b> {archived_at_str} UTC</div>'
            f'<div>• <b>Total Tab Open Duration:</b> {total_open_str}</div>'
            f'<div>• <b>Active Troubleshooting Time:</b> {stopwatch_fmt.display} ({stopwatch_fmt.rounded_15m} billable)</div>'
            f'</div>'
        )

        current_html = ticket.get("content_html", "") or ""
        # Strip any existing audit block if re-archiving
        clean_html = re.sub(r'<div class="ticket-archive-audit".*?</div>\s*</div>', '', current_html, flags=re.DOTALL)
        updated_html = f"{clean_html.rstrip()}<br/>{audit_html}"

        self.repo.update_content(scratchpad_id, updated_html)
        self.repo.archive(scratchpad_id, archived_at=archived_at_str)
        return self.repo.get_by_id(scratchpad_id)

    def restore_ticket(self, scratchpad_id: int) -> Optional[Dict[str, Any]]:
        """Restores an archived ticket as the last active tab."""
        active = self.repo.get_active()
        next_order = len(active)
        self.repo.restore(scratchpad_id, next_order)
        return self.repo.get_by_id(scratchpad_id)

    def delete_ticket_permanently(self, scratchpad_id: int) -> None:
        """Permanently deletes a scratchpad and all its images."""
        self.repo.delete_permanently(scratchpad_id)

    def search_tickets(
        self,
        query: str,
        status: Optional[str] = None,
        taxonomy_slug: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Performs full-text search across tickets and optional taxonomy tag filter."""
        return self.repo.search(query=query, status=status, taxonomy_slug=taxonomy_slug)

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
        """Performs ranked FTS5 history search across archived tickets with snippets."""
        return self.repo.search_history(
            query=query,
            client=client,
            date_from=date_from,
            date_to=date_to,
            taxonomy_slugs=taxonomy_slugs,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )

    def list_archived_clients(self) -> List[str]:
        """Returns distinct client names across archived tickets for filtering."""
        return self.repo.list_archived_clients()

    def list_taxonomy_nodes(
        self,
        *,
        axis: Optional[str] = None,
        active_only: bool = True,
    ) -> List[Dict[str, Any]]:
        """Returns troubleshooting taxonomy nodes."""
        return self.repo.list_taxonomy_nodes(axis=axis, active_only=active_only)

    def persist_ticket_taxonomy(
        self,
        scratchpad_id: int,
        assignments: List[Dict[str, Any]] | Tuple[Dict[str, Any], ...],
        *,
        replace_existing: bool = True,
        extra_nodes: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Atomically persists taxonomy assignments (including live GuideIT subjects) with provenance."""
        return self.repo.persist_ticket_taxonomy(
            scratchpad_id,
            assignments,
            replace_existing=replace_existing,
            extra_nodes=extra_nodes,
        )

    def create_custom_taxonomy_node(self, *, axis: str, label: str) -> Dict[str, Any]:
        """Creates and persists a custom taxonomy tag under Domain, Symptom, or Resolution."""
        return self.repo.create_custom_taxonomy_node(axis=axis, label=label)

    def delete_custom_taxonomy_node(self, *, slug: str) -> bool:
        """Deletes a user-created custom taxonomy tag by slug."""
        return self.repo.delete_custom_taxonomy_node(slug=slug)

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
        return self.repo.assign_ticket_taxonomy(
            scratchpad_id,
            slugs,
            source=source,
            confidence=confidence,
            replace_existing=replace_existing,
        )

    def get_ticket_taxonomy(self, scratchpad_id: int) -> List[Dict[str, Any]]:
        """Returns taxonomy nodes assigned to a ticket."""
        return self.repo.get_ticket_taxonomy(scratchpad_id)

    def suggest_taxonomy_for_text(
        self,
        title: str = "",
        body: str = "",
        *,
        max_per_axis: int = 2,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Suggests bilingual taxonomy nodes per axis from ticket title and body."""
        return self.repo.suggest_taxonomy_for_text(
            title=title,
            body=body,
            max_per_axis=max_per_axis,
        )

    def get_image_ocr(
        self,
        image_uuid: str,
        scratchpad_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Reads stored Vision OCR caption/text metadata for an embedded image."""
        return self.image_service.get_image_ocr(image_uuid, scratchpad_id=scratchpad_id)

    def save_image_ocr(
        self,
        image_uuid: str,
        ocr_summary: str,
        ocr_text: str,
        ocr_model: str,
        ocr_updated_at: Optional[str] = None,
        *,
        scratchpad_id: Optional[int] = None,
    ) -> bool:
        """Persists Vision OCR metadata via ImageService."""
        return self.image_service.save_image_ocr(
            image_uuid,
            ocr_summary,
            ocr_text,
            ocr_model,
            ocr_updated_at,
            scratchpad_id=scratchpad_id,
        )

    def index_screenshot_ocr(
        self,
        image_uuid: str,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3.5:4b",
        *,
        scratchpad_id: Optional[int] = None,
        fallback_bytes: Optional[bytes] = None,
        timeout_s: float = 45.0,
        transport: Any = None,
        client: Any = None,
    ) -> Dict[str, Any]:
        """Runs on-demand Vision OCR via ImageService and persists into FTS5."""
        return self.image_service.index_screenshot_ocr(
            image_uuid,
            base_url=base_url,
            model=model,
            scratchpad_id=scratchpad_id,
            fallback_bytes=fallback_bytes,
            timeout_s=timeout_s,
            transport=transport,
            client=client,
        )

    def find_related_history(
        self,
        *,
        title: str = "",
        note_text: str = "",
        client: str = "",
        limit: int = 5,
    ) -> Tuple[List[HistorySearchResult], int, str]:
        """Finds related archived tickets matching Subject/note keywords with optional client boost."""
        return _find_related_history(
            self.repo.db.get_connection(),
            title=title,
            note_text=note_text,
            client=client,
            limit=limit,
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
        """Hybrid FTS5 + Vector RRF search with automatic Exact FTS5 fallback."""
        return self.repo.search_history_hybrid(
            query=query,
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
        """Finds top semantically similar archived tickets."""
        return self.repo.find_similar_tickets(
            text,
            provider,
            exclude_id=exclude_id,
            min_similarity=min_similarity,
            limit=limit,
        )

    def get_builtin_templates(self) -> List[Dict[str, Any]]:
        """Returns all built-in ticket skeleton templates in canonical order with overrides applied."""
        overrides = self.template_repo.get_all_builtin_overrides()
        result: List[Dict[str, Any]] = []
        for key, default_html in TICKET_SKELETONS.items():
            override = overrides.get(key)
            result.append(
                {
                    "builtin_key": key,
                    "title": override["title"] if override else key,
                    "content_html": override["content_html"] if override else default_html,
                    "is_builtin": True,
                    "is_customized": override is not None,
                }
            )
        return result

    def get_all_templates(self) -> List[Dict[str, Any]]:
        """Returns built-in templates followed by custom templates annotated with origin metadata."""
        all_items: List[Dict[str, Any]] = list(self.get_builtin_templates())
        for tmpl in self.template_repo.get_all():
            item = dict(tmpl)
            item["is_builtin"] = False
            item["builtin_key"] = None
            item["is_customized"] = False
            all_items.append(item)
        return all_items

    def save_builtin_template_override(self, builtin_key: str, title: str, content_html: str) -> None:
        """Validates and saves a user override for one of the built-in ticket skeleton templates."""
        if builtin_key not in TICKET_SKELETONS:
            raise ValueError(f"Unknown built-in template: {builtin_key}")
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Template title cannot be empty.")
        if not content_html or not content_html.strip():
            raise ValueError("Template content cannot be empty.")

        clean_lower = clean_title.lower()
        for other in self.get_builtin_templates():
            if other["builtin_key"] != builtin_key and other["title"].strip().lower() == clean_lower:
                raise ValueError(f"A template named '{clean_title}' already exists.")

        existing_custom = self.template_repo.get_by_title(clean_title)
        if existing_custom:
            raise ValueError(f"A template named '{clean_title}' already exists.")

        self.template_repo.upsert_builtin_override(builtin_key, clean_title, content_html)

    def reset_builtin_template(self, builtin_key: str) -> bool:
        """Removes a built-in template override so the factory default is restored."""
        if builtin_key not in TICKET_SKELETONS:
            raise ValueError(f"Unknown built-in template: {builtin_key}")
        return self.template_repo.delete_builtin_override(builtin_key)

    def get_skeleton_names(self) -> List[str]:
        """Returns the list of available ticket skeleton template names."""
        return [t["title"] for t in self.get_builtin_templates()]

    def get_skeleton_html(self, name: str) -> str:
        """Returns the HTML for the named template skeleton or custom template."""
        target = (name or "").strip()
        if not target:
            return ""
        target_lower = target.lower()
        builtins = self.get_builtin_templates()
        for bt in builtins:
            if bt["title"].strip().lower() == target_lower:
                return bt["content_html"]
        custom = self.template_repo.get_by_title(target)
        if custom:
            return custom.get("content_html", "")
        for bt in builtins:
            if bt["builtin_key"] == target:
                return bt["content_html"]
        return ""

    def get_custom_templates(self) -> List[Dict[str, Any]]:
        """Returns all custom user-defined templates."""
        return self.template_repo.get_all()

    def get_custom_template(self, template_id: int) -> Optional[Dict[str, Any]]:
        """Returns a single custom template by its ID."""
        return self.template_repo.get_by_id(template_id)

    def get_custom_template_titles(self) -> List[str]:
        """Returns titles of all custom user-defined templates."""
        return [t["title"] for t in self.template_repo.get_all()]

    def add_custom_template(self, title: str, content_html: str) -> int:
        """
        Validates and adds or updates a custom user template.
        Raises ValueError if title or content is empty, or conflicts with a built-in template.
        """
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Template title cannot be empty.")
        if not content_html or not content_html.strip():
            raise ValueError("Template content cannot be empty.")
        clean_lower = clean_title.lower()
        for bt in self.get_builtin_templates():
            if bt["title"].strip().lower() == clean_lower:
                raise ValueError(f"A template named '{clean_title}' already exists.")
        return self.template_repo.create(clean_title, content_html)

    def update_custom_template(self, template_id: int, title: str, content_html: str) -> bool:
        """
        Validates and updates an existing custom template.
        Raises ValueError if title or content is empty, or if title conflicts.
        """
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Template title cannot be empty.")
        if not content_html or not content_html.strip():
            raise ValueError("Template content cannot be empty.")

        clean_lower = clean_title.lower()
        for bt in self.get_builtin_templates():
            if bt["title"].strip().lower() == clean_lower:
                raise ValueError(f"A template named '{clean_title}' already exists.")

        existing = self.template_repo.get_by_title(clean_title)
        if existing and existing.get("id") != template_id:
            raise ValueError(f"A template named '{clean_title}' already exists.")

        return self.template_repo.update(template_id, clean_title, content_html)

    def delete_custom_template(self, template_id: int) -> bool:
        """Deletes a custom template by its ID."""
        return self.template_repo.delete(template_id)

    def delete_custom_template_by_title(self, title: str) -> bool:
        """Deletes a custom template by its title."""
        return self.template_repo.delete_by_title(title)

    def export_as_plain_ticket_note(self, scratchpad_id: int) -> str:
        """
        Strips rich HTML formatting into clean plain text / Markdown,
        formatted for pasting into ticketing systems (ServiceNow, Jira, HaloPSA).
        """
        ticket = self.repo.get_by_id(scratchpad_id)
        if not ticket:
            return ""

        header_lines = [
            f"=== TICKET: {ticket.get('ticket_number', '')} ===",
        ]
        if ticket.get("client_name"):
            header_lines.append(f"Client: {ticket['client_name']}")
        if ticket.get("title"):
            header_lines.append(f"Subject: {ticket['title']}")
        if ticket.get("elapsed_seconds"):
            hours = ticket["elapsed_seconds"] // 3600
            mins = (ticket["elapsed_seconds"] % 3600) // 60
            secs = ticket["elapsed_seconds"] % 60
            import math
            blocks = max(1, math.ceil(ticket["elapsed_seconds"] / 900))
            rounded = f"{blocks * 0.25:.2f}h"
            header_lines.append(f"Time Logged: {hours:02d}:{mins:02d}:{secs:02d} ({rounded} billable)")
        header_lines.append("=" * 30 + "\n")

        html = ticket.get("content_html", "") or ""
        body = self.convert_html_to_clean_text(html)
        return "\n".join(header_lines) + body

    @staticmethod
    def convert_html_to_clean_text(html: str) -> str:
        """Converts HTML markup to clean readable plain text / Markdown."""
        if not html:
            return ""

        text = html

        # Remove head and style blocks completely (Qt rich text CSS rules)
        text = re.sub(r'<head[^>]*>.*?</head>', '', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.IGNORECASE | re.DOTALL)

        # Replace line breaks and paragraphs
        text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h1>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h2>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h3>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h4>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h1>', '\n', text, flags=re.IGNORECASE)

        # Replace headings
        text = re.sub(r'<h1[^>]*>', '# ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h2[^>]*>', '## ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h3[^>]*>', '### ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h4[^>]*>', '#### ', text, flags=re.IGNORECASE)

        # Convert interactive checklists to Markdown task lists (- [ ] / - [x])
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\s*\[\s*\]\s*</a>\s*', '- [ ] ', text, flags=re.IGNORECASE)
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\s*\[(?:✔|x|X)\]\s*</a>\s*', '- [x] ', text, flags=re.IGNORECASE)

        # Format lists
        text = re.sub(r'<li[^>]*>', '• ', text, flags=re.IGNORECASE)
        text = re.sub(r'</li>', '\n', text, flags=re.IGNORECASE)

        # Format bold & italic
        text = re.sub(r'<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>', r'**\1**', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<(?:em|i)[^>]*>(.*?)</(?:em|i)>', r'*\1*', text, flags=re.IGNORECASE | re.DOTALL)

        # Replace image tags with a clean placeholder
        text = re.sub(r'<img[^>]*src=["\']image://local/([^"\'>]+)["\'][^>]*>', r'[Screenshot: \1]', text, flags=re.IGNORECASE)

        # Format code blocks / pre
        text = re.sub(r'<pre[^>]*>(.*?)</pre>', r'```\n\1\n```', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<code[^>]*>(.*?)</code>', r'`\1`', text, flags=re.IGNORECASE | re.DOTALL)

        # Remove remaining HTML tags
        text = re.sub(r'<[^>]+>', '', text)

        # Decode common HTML entities
        text = text.replace('&nbsp;', ' ')
        text = text.replace('&amp;', '&')
        text = text.replace('&lt;', '<')
        text = text.replace('&gt;', '>')
        text = text.replace('&quot;', '"')
        text = text.replace('&#39;', "'")

        # Normalize redundant empty lines
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    @staticmethod
    def format_preview_snippet(ticket: Dict[str, Any], max_len: int = 160) -> str:
        """Return a sanitized plain-text preview snippet for a ticket dict."""
        if not ticket:
            return ""
        content_text = ticket.get("content_text")
        raw = content_text if isinstance(content_text, str) and content_text.strip() else ticket.get("content_html", "")
        return sanitize_preview_snippet(str(raw or ""), max_len=max_len)

    @staticmethod
    def sanitize_filename_part(text: str) -> str:
        """Sanitizes text component for safe cross-platform filesystem filenames."""
        if not text:
            return ""
        # Remove characters forbidden on Windows/POSIX: \ / : * ? " < > | #
        cleaned = re.sub(r'[\\/*?:"<>|#]', '', text)
        # Replace whitespace runs with underscores
        cleaned = re.sub(r'[\s_]+', '_', cleaned.strip())
        return cleaned.strip('_-')

    @classmethod
    def generate_export_filename(cls, ticket: Dict[str, Any], now: Optional[datetime] = None) -> str:
        """
        Generates filename consisting of ticket name, client name (if exists), and a day/hour timestamp,
        assembled with underscores. If triggered multiple times in the same hour, yields identical filename
        so the file overwrites itself without cluttering the folder.
        """
        now = now or datetime.now()
        t_num = cls.sanitize_filename_part(ticket.get("ticket_number", ""))
        title = cls.sanitize_filename_part(ticket.get("title", ""))[:30]
        client = cls.sanitize_filename_part(ticket.get("client_name", ""))

        ticket_part = t_num or title or "Ticket"
        timestamp_part = now.strftime("%Y-%m-%d_%Hh")

        parts = [ticket_part]
        if client:
            parts.append(client)
        parts.append(timestamp_part)

        return f"{'_'.join(parts)}.txt"

    def export_ticket_to_file(
        self,
        scratchpad_id: Any,
        text_content: Optional[str] = None,
        export_dir: Optional[Path] = None,
        now: Optional[datetime] = None,
    ) -> Tuple[Path, str]:
        r"""
        Exports the raw unformatted text (no formatting, no images) of the active ticket to a file.
        Saves into a daily subfolder inside export_dir (default: C:\Dev\T-Notes\T-Notes\<YYYY-MM-DD>\).
        Returns (full_file_path, filename).
        """
        if isinstance(scratchpad_id, dict):
            ticket = scratchpad_id
            scratchpad_id = ticket.get("id")
        else:
            ticket = self.repo.get_by_id(scratchpad_id) or {}
        filename = self.generate_export_filename(ticket, now=now)
        now = now or datetime.now()
        base_dir = export_dir or DEFAULT_EXPORT_DIR
        day_folder_name = now.strftime("%Y-%m-%d")
        target_dir = base_dir / day_folder_name
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path = target_dir / filename

        if text_content is None:
            html = ticket.get("content_html", "") or ""
            raw = re.sub(r'<img[^>]*>', '', html, flags=re.IGNORECASE)
            raw = re.sub(r'<br\s*/?>', '\n', raw, flags=re.IGNORECASE)
            raw = re.sub(r'</p>', '\n', raw, flags=re.IGNORECASE)
            raw = re.sub(r'<[^>]+>', '', raw)
            raw = raw.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
            text_content = re.sub(r'\n{3,}', '\n\n', raw).strip()

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(text_content)

        return file_path, filename


