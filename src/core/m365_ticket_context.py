"""Pure-Python resolver for Ticket -> Company / Target M365 context hints.

Zero PySide6, zero sqlite3, and zero service imports so rules stay trivially
testable and deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable, Literal, Mapping, Optional, Sequence

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


@dataclass(frozen=True)
class TargetCandidate:
    kind: Literal["upn", "object_id"]
    value: str
    matches_company_domain: bool = False


@dataclass(frozen=True)
class TargetResolution:
    auto_upn: str = ""
    auto_object_id: str = ""
    candidates: tuple[TargetCandidate, ...] = ()
    reason: str = "none"


@dataclass(frozen=True)
class CompanySuggestion:
    company_id: str
    display_name: str
    is_m365_ready: bool
    matched_by: Literal["tenant_id", "domain"]
    matched_value: str


def _extract_emails_and_guids(text: str) -> tuple[list[str], list[str]]:
    if not text:
        return [], []
    normalized = text.replace("\u2029", "\n")

    seen_emails: set[str] = set()
    emails: list[str] = []
    for email in _EMAIL_RE.findall(normalized):
        key = email.lower()
        if key not in seen_emails:
            seen_emails.add(key)
            emails.append(email)

    seen_guids: set[str] = set()
    guids: list[str] = []
    for guid_val in _GUID_RE.findall(normalized):
        key = guid_val.lower()
        if key not in seen_guids:
            seen_guids.add(key)
            guids.append(key)

    return emails, guids


def resolve_target_from_ticket_text(
    note_text: str,
    *,
    company_domains: Iterable[str] = (),
    admin_upns: Iterable[str] = (),
    company_tenant_id: str = "",
) -> TargetResolution:
    """Resolve an unambiguous target UPN or Entra Object ID from ticket text.

    Ignores saved administrator UPNs and the company's own tenant_id GUID.
    Never guesses when 2+ candidates remain; returns them for Quick-Pick UI.
    """
    emails, guids = _extract_emails_and_guids(note_text)
    admin_set = {u.strip().lower() for u in admin_upns if u and u.strip()}
    domain_set = {d.strip().lower().rstrip(".") for d in company_domains if d and d.strip()}
    tenant_guid = (company_tenant_id or "").strip().lower()

    user_emails = [e for e in emails if e.lower() not in admin_set]
    user_guids = [g for g in guids if g.lower() != tenant_guid]
    domain_emails = [
        e for e in user_emails if domain_set and e.rsplit("@", 1)[1].lower() in domain_set
    ]

    if len(domain_emails) == 1:
        return TargetResolution(
            auto_upn=domain_emails[0],
            candidates=(TargetCandidate("upn", domain_emails[0], True),),
            reason="matched_single_domain_upn",
        )
    if len(domain_emails) > 1:
        return TargetResolution(
            candidates=tuple(TargetCandidate("upn", e, True) for e in domain_emails),
            reason="multiple_domain_upns",
        )
    if len(user_emails) == 1:
        return TargetResolution(
            auto_upn=user_emails[0],
            candidates=(TargetCandidate("upn", user_emails[0], False),),
            reason="single_upn",
        )
    if len(user_emails) > 1:
        return TargetResolution(
            candidates=tuple(TargetCandidate("upn", e, False) for e in user_emails),
            reason="multiple_upns",
        )
    if len(user_guids) == 1:
        return TargetResolution(
            auto_object_id=user_guids[0],
            candidates=(TargetCandidate("object_id", user_guids[0], False),),
            reason="single_object_id",
        )
    if len(user_guids) > 1:
        return TargetResolution(
            candidates=tuple(TargetCandidate("object_id", g, False) for g in user_guids),
            reason="multiple_object_ids",
        )
    return TargetResolution(reason="none")


def suggest_company_from_ticket_text(
    note_text: str,
    companies: Sequence[Mapping[str, Any]],
) -> Optional[CompanySuggestion]:
    """Suggest an unambiguous company match from note Tenant GUIDs or email domains."""
    if not note_text or not companies:
        return None
    emails, guids = _extract_emails_and_guids(note_text)
    if not emails and not guids:
        return None

    # Priority 1: Tenant GUID match
    tenant_map: dict[str, Mapping[str, Any]] = {}
    for comp in companies:
        tid = str(comp.get("tenant_id") or "").strip().lower()
        if tid:
            tenant_map[tid] = comp

    matched_by_tenant: dict[str, tuple[Mapping[str, Any], str]] = {}
    for g in guids:
        comp = tenant_map.get(g.lower())
        if comp is not None:
            cid = str(comp.get("company_id") or "")
            if cid and cid not in matched_by_tenant:
                matched_by_tenant[cid] = (comp, g.lower())

    if len(matched_by_tenant) == 1:
        comp, matched_guid = next(iter(matched_by_tenant.values()))
        return CompanySuggestion(
            company_id=str(comp["company_id"]),
            display_name=str(comp["display_name"]),
            is_m365_ready=bool(comp.get("is_m365_ready")),
            matched_by="tenant_id",
            matched_value=matched_guid,
        )
    if len(matched_by_tenant) > 1:
        return None

    # Priority 2: Email domain match
    domain_map: dict[str, list[Mapping[str, Any]]] = {}
    for comp in companies:
        raw_domains: list[str] = []
        for key in ("primary_domain", "onmicrosoft_domain"):
            val = comp.get(key)
            if isinstance(val, str) and val.strip():
                raw_domains.append(val)
        extras = comp.get("additional_verified_domains") or ()
        if isinstance(extras, (list, tuple, set)):
            for extra in extras:
                if isinstance(extra, str) and extra.strip():
                    raw_domains.append(extra)
        seen_for_comp: set[str] = set()
        for raw_d in raw_domains:
            norm_d = raw_d.strip().lower().rstrip(".")
            if norm_d and norm_d not in seen_for_comp:
                seen_for_comp.add(norm_d)
                domain_map.setdefault(norm_d, []).append(comp)

    matched_by_domain: dict[str, tuple[Mapping[str, Any], str]] = {}
    for email in emails:
        dom = email.rsplit("@", 1)[1].lower().rstrip(".")
        owners = domain_map.get(dom, ())
        for comp in owners:
            cid = str(comp.get("company_id") or "")
            if cid and cid not in matched_by_domain:
                matched_by_domain[cid] = (comp, dom)

    if len(matched_by_domain) == 1:
        comp, matched_dom = next(iter(matched_by_domain.values()))
        return CompanySuggestion(
            company_id=str(comp["company_id"]),
            display_name=str(comp["display_name"]),
            is_m365_ready=bool(comp.get("is_m365_ready")),
            matched_by="domain",
            matched_value=matched_dom,
        )
    return None
