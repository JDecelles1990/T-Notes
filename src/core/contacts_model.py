"""Pure-Python multi-role contact models, normalization, and visibility helpers.

Strictly zero PySide6 and zero sqlite3 imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable, Optional

ROLE_MAIN_CONTACT = "main_contact"
ROLE_TICKET_CREATOR = "ticket_creator"
ROLE_SUPERVISOR_TECH = "supervisor_1_tech"
ROLE_SUPERVISOR_PERMS = "supervisor_2_perms"
ROLE_VIP = "vip"

ALL_CONTACT_ROLES: tuple[str, ...] = (
    ROLE_MAIN_CONTACT,
    ROLE_TICKET_CREATOR,
    ROLE_SUPERVISOR_TECH,
    ROLE_SUPERVISOR_PERMS,
    ROLE_VIP,
)

COMPANY_AUTO_SHOW_ROLES: tuple[str, ...] = (
    ROLE_SUPERVISOR_TECH,
    ROLE_SUPERVISOR_PERMS,
    ROLE_VIP,
)

ROLE_DISPLAY_LABELS: dict[str, str] = {
    ROLE_MAIN_CONTACT: "Main Contact",
    ROLE_TICKET_CREATOR: "Ticket Creator",
    ROLE_SUPERVISOR_TECH: "Supervisor 1 (Tech)",
    ROLE_SUPERVISOR_PERMS: "Supervisor 2 (Permissions)",
    ROLE_VIP: "VIP ⭐",
}

ROLE_DESCRIPTIONS: dict[str, str] = {
    ROLE_MAIN_CONTACT: "Person with the issue needing troubleshooting",
    ROLE_TICKET_CREATOR: "Person who submitted the ticket",
    ROLE_SUPERVISOR_TECH: "Technical escalation and questions contact",
    ROLE_SUPERVISOR_PERMS: "Approvals and permissions contact",
    ROLE_VIP: "Executive / CEO / high-priority contact",
}

_VALID_ROLE_SET = frozenset(ALL_CONTACT_ROLES)
_EMAIL_ANGLE_RE = re.compile(r"^\s*(.*?)\s*<\s*([^<>\s]+@[^<>\s]+)\s*>\s*$")
_EMAIL_PAREN_RE = re.compile(r"^\s*(.*?)\s*\(\s*([^()\s]+@[^()\s]+)\s*\)\s*$")
_EMAIL_ONLY_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_roles(roles: Iterable[str]) -> tuple[str, ...]:
    """Filters to canonical role IDs, deduplicates, and returns in 1-5 order."""
    seen: set[str] = set()
    for raw in roles or ():
        rid = str(raw or "").strip().lower()
        if rid in _VALID_ROLE_SET:
            seen.add(rid)
    return tuple(r for r in ALL_CONTACT_ROLES if r in seen)


@dataclass(frozen=True)
class CompanyContact:
    """Persistent multi-role contact record belonging to a company."""

    id: int | None
    company_id: str | int
    full_name: str
    email: str = ""
    phone: str = ""
    job_title: str = ""
    notes: str = ""
    roles: tuple[str, ...] = ()
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "roles", normalize_roles(self.roles))

    @property
    def is_vip(self) -> bool:
        return ROLE_VIP in self.roles


@dataclass(frozen=True)
class TicketContactRef:
    """Snapshot or linked contact reference stored on a ticket."""

    contact_id: int | None = None
    full_name: str = ""
    email: str = ""
    phone: str = ""
    job_title: str = ""
    is_vip: bool = False

    @property
    def is_empty(self) -> bool:
        return (
            self.contact_id is None
            and not (self.full_name or "").strip()
            and not (self.email or "").strip()
            and not (self.phone or "").strip()
            and not (self.job_title or "").strip()
        )


@dataclass(frozen=True)
class TicketContactsBundle:
    """Resolved per-ticket contacts plus auto-attached company escalation/VIP contacts."""

    main_contact: TicketContactRef | None
    ticket_creator: TicketContactRef | None
    creator_same_as_main: bool
    supervisor_1_tech: tuple[CompanyContact, ...] = ()
    supervisor_2_perms: tuple[CompanyContact, ...] = ()
    vip_contacts: tuple[CompanyContact, ...] = ()

    @property
    def has_vip_requester(self) -> bool:
        """True if main_contact or ticket_creator is VIP directly or matches a company VIP."""
        vip_ids = {c.id for c in self.vip_contacts if c.id is not None}
        vip_emails = {
            c.email.strip().casefold()
            for c in self.vip_contacts
            if (c.email or "").strip()
        }
        for ref in (self.main_contact, self.ticket_creator):
            if ref is None or ref.is_empty:
                continue
            if ref.is_vip:
                return True
            if ref.contact_id is not None and ref.contact_id in vip_ids:
                return True
            email_cf = (ref.email or "").strip().casefold()
            if email_cf and email_cf in vip_emails:
                return True
        return False


def format_non_empty_contact_fields(
    contact: CompanyContact | TicketContactRef,
) -> list[tuple[str, str]]:
    """Returns ONLY populated (label, value) pairs; omits every empty field."""
    candidates: list[tuple[str, str]] = [
        ("Name", getattr(contact, "full_name", "")),
        ("Title", getattr(contact, "job_title", "")),
        ("Email", getattr(contact, "email", "")),
        ("Phone", getattr(contact, "phone", "")),
    ]
    if hasattr(contact, "notes"):
        candidates.append(("Notes", getattr(contact, "notes", "")))

    result: list[tuple[str, str]] = []
    for label, raw_value in candidates:
        cleaned = str(raw_value or "").strip()
        if cleaned:
            result.append((label, cleaned))
    return result


def group_company_contacts_by_role(
    contacts: Iterable[CompanyContact],
    *,
    include_empty: bool = False,
) -> dict[str, list[CompanyContact]]:
    """Groups contacts under each role they hold in canonical 1-5 order.

    A person holding multiple roles appears under each group without duplicating
    their underlying record. Empty role buckets are omitted by default.
    """
    buckets: dict[str, list[CompanyContact]] = {role: [] for role in ALL_CONTACT_ROLES}
    for contact in contacts or ():
        for role in normalize_roles(contact.roles):
            buckets[role].append(contact)
    if include_empty:
        return buckets
    return {role: items for role, items in buckets.items() if items}


def resolve_summary_mailto_recipients(
    bundle: Optional[TicketContactsBundle],
) -> tuple[str, str]:
    """Resolves (to_email, cc_email) for Summary Formatter mailto drafts."""
    if bundle is None:
        return ("", "")

    main_email = (
        bundle.main_contact.email.strip()
        if bundle.main_contact is not None and (bundle.main_contact.email or "").strip()
        else ""
    )
    creator_email = (
        bundle.ticket_creator.email.strip()
        if (
            not bundle.creator_same_as_main
            and bundle.ticket_creator is not None
            and (bundle.ticket_creator.email or "").strip()
        )
        else ""
    )

    if main_email:
        cc_email = (
            creator_email
            if (creator_email and creator_email.casefold() != main_email.casefold())
            else ""
        )
        return (main_email, cc_email)
    if creator_email:
        return (creator_email, "")
    return ("", "")


def _format_contact_summary(contact: CompanyContact | TicketContactRef) -> str:
    """Formats a single contact into a compact single-line summary omitting empty fields."""
    name = str(getattr(contact, "full_name", "") or "").strip()
    email = str(getattr(contact, "email", "") or "").strip()
    phone = str(getattr(contact, "phone", "") or "").strip()
    job_title = str(getattr(contact, "job_title", "") or "").strip()

    primary = name or email or phone
    if not primary:
        return ""

    extras: list[str] = []
    if job_title:
        extras.append(job_title)
    if email and email != primary:
        extras.append(email)
    if phone and phone != primary:
        extras.append(phone)

    if extras:
        return f"{primary} ({' • '.join(extras)})"
    return primary


def _is_ref_vip(
    ref: TicketContactRef,
    vip_ids: set[int],
    vip_emails: set[str],
) -> bool:
    if ref.is_vip:
        return True
    if ref.contact_id is not None and ref.contact_id in vip_ids:
        return True
    email_cf = (ref.email or "").strip().casefold()
    return bool(email_cf and email_cf in vip_emails)


def format_contacts_tooltip_lines(bundle: Optional[TicketContactsBundle]) -> list[str]:
    """Formats all existing ticket metadata contacts into compact tooltip lines.

    Returns ``[]`` when no contacts are present. Omits empty fields and
    deduplicates multi-role company contacts (VIPs first).
    """
    if bundle is None:
        return []

    vip_ids = {c.id for c in bundle.vip_contacts if c.id is not None}
    vip_emails = {
        c.email.strip().casefold()
        for c in bundle.vip_contacts
        if (c.email or "").strip()
    }

    entries: list[str] = []

    if bundle.main_contact is not None and not bundle.main_contact.is_empty:
        summary = _format_contact_summary(bundle.main_contact)
        if summary:
            vip_suffix = " [⭐ VIP]" if _is_ref_vip(bundle.main_contact, vip_ids, vip_emails) else ""
            entries.append(f"Main Contact: {summary}{vip_suffix}")

    if (
        not bundle.creator_same_as_main
        and bundle.ticket_creator is not None
        and not bundle.ticket_creator.is_empty
    ):
        summary = _format_contact_summary(bundle.ticket_creator)
        if summary:
            vip_suffix = " [⭐ VIP]" if _is_ref_vip(bundle.ticket_creator, vip_ids, vip_emails) else ""
            entries.append(f"Ticket Creator: {summary}{vip_suffix}")

    auto_role_set = set(COMPANY_AUTO_SHOW_ROLES)
    deduped_company: dict[Any, CompanyContact] = {}
    for contact in (*bundle.vip_contacts, *bundle.supervisor_1_tech, *bundle.supervisor_2_perms):
        key: Any = (
            ("id", contact.id)
            if contact.id is not None
            else (
                "txt",
                (contact.full_name or "").strip().casefold(),
                (contact.email or "").strip().casefold(),
                (contact.phone or "").strip(),
            )
        )
        if key not in deduped_company:
            deduped_company[key] = contact

    ordered_company = sorted(
        deduped_company.values(),
        key=lambda c: (0 if c.is_vip else 1, (c.full_name or c.email).casefold()),
    )
    for contact in ordered_company:
        summary = _format_contact_summary(contact)
        if not summary:
            continue
        role_labels = [
            ROLE_DISPLAY_LABELS[r]
            for r in normalize_roles(contact.roles)
            if r in auto_role_set
        ]
        if not role_labels:
            continue
        entries.append(f"{', '.join(role_labels)}: {summary}")

    if not entries:
        return []
    return ["Contacts:", *(f"  • {line}" for line in entries)]


def sanitize_contact_fields(
    full_name: str = "",
    email: str = "",
    phone: str = "",
    job_title: str = "",
    notes: str = "",
    roles: Iterable[str] = (),
) -> dict[str, Any]:
    """Trims outer whitespace, lowercases email, normalizes roles, and validates non-emptiness."""
    clean_name = str(full_name or "").strip()
    clean_email = str(email or "").strip().lower()
    clean_phone = str(phone or "").strip()
    clean_title = str(job_title or "").strip()
    clean_notes = str(notes or "").strip()
    clean_roles = normalize_roles(roles)

    if not clean_name and not clean_email:
        raise ValueError("Contact must include at least a Full Name or Email.")

    return {
        "full_name": clean_name,
        "email": clean_email,
        "phone": clean_phone,
        "job_title": clean_title,
        "notes": clean_notes,
        "roles": clean_roles,
    }


def parse_legacy_contact_entries(raw: str) -> list[tuple[str, str]]:
    """Splits legacy free-text contact strings into (full_name, email) tuples."""
    text = str(raw or "").strip()
    if not text:
        return []

    parts = re.split(r"[,;\r\n]+", text)
    entries: list[tuple[str, str]] = []
    for part in parts:
        token = part.strip()
        if not token:
            continue
        m_angle = _EMAIL_ANGLE_RE.match(token)
        if m_angle:
            entries.append((m_angle.group(1).strip(), m_angle.group(2).strip().lower()))
            continue
        m_paren = _EMAIL_PAREN_RE.match(token)
        if m_paren:
            entries.append((m_paren.group(1).strip(), m_paren.group(2).strip().lower()))
            continue
        if _EMAIL_ONLY_RE.match(token):
            entries.append(("", token.lower()))
            continue
        entries.append((token, ""))
    return entries
