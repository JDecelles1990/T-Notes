"""Context-aware M365 diagnostic suggester powered by TicketContextBuilder (pure Python)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import json
import re
import unicodedata
from typing import Any, Optional

from src.services.ticket_context_builder import TicketContext

_NO_REPLY_PREFIXES = (
    "noreply@",
    "no-reply@",
    "donotreply@",
    "do-not-reply@",
    "mailer-daemon@",
    "postmaster@",
)

_PRIORITY_PILLS = frozenset({"FAIL", "BLOCKED", "WARN", "P1"})
_MIN_SCORE_THRESHOLD = 2.0


@dataclass(frozen=True)
class M365Suggestion:
    """Immutable diagnostic suggestion pointing to a real M365 operation or workflow."""

    item_id: str
    item_type: str  # "operation" | "workflow"
    title: str
    category: str
    reason: str
    suggested_target: str
    confidence: float
    engine: str  # "ollama" | "rules"


@dataclass(frozen=True)
class _CatalogEntry:
    item_id: str
    title: str
    category: str
    description: str
    search_text: str


@dataclass(frozen=True)
class _WorkflowEntry:
    item_id: str
    title: str
    description: str
    steps: tuple[str, ...]


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _normalize_text(text: str) -> str:
    return " ".join((text or "").casefold().split())


def _normalize_folded(text: str) -> str:
    return _strip_accents(_normalize_text(text))


def _keyword_in_text(keyword: str, raw_norm: str, folded_norm: str) -> bool:
    kw_raw = _normalize_text(keyword)
    kw_folded = _normalize_folded(keyword)
    if not kw_folded:
        return False
    if " " in kw_folded or "-" in kw_folded or "/" in kw_folded:
        return kw_raw in raw_norm or kw_folded in folded_norm
    if len(kw_folded) <= 5:
        pattern = r"\b" + re.escape(kw_folded) + r"\b"
        return bool(re.search(pattern, raw_norm) or re.search(pattern, folded_norm))
    return kw_raw in raw_norm or kw_folded in folded_norm


# Bilingual EN / FR-CA symptom keyword mappings across all 11 operation categories.
_CATEGORY_SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "entra-id": (
        "lockout", "locked out", "compte bloque", "compte verrouille", "verrouille",
        "bloque", "mfa", "2fa", "authenticator", "conditional access", "acces conditionnel",
        "sign-in", "signin", "connexion", "mot de passe", "password", "aadsts",
        "entra", "azure ad", "token", "jeton", "hybride", "hybrid sync",
    ),
    "exchange-online": (
        "shared mailbox", "boite partagee", "boite aux lettres", "mailbox",
        "courriel", "messagerie", "ndr", "bounce", "rebond", "message trace",
        "suivi de message", "distribution", "forwarding", "transfert", "auto-reply",
        "repondeur", "out of office", "absence", "quota", "plein", "full",
        "outlook", "smtp", "exo", "exchange", "archive", "litigation hold",
        "delegate", "delegation", "permission",
    ),
    "security": (
        "phishing", "hameconnage", "compromised", "compromis", "impossible travel",
        "voyage impossible", "risky", "risque", "inbox rule", "regle de boite",
        "suspicious", "suspect", "session", "revoke", "revoquer", "legacy auth",
        "breach", "piratage", "lockout", "brute force", "defender", "alerte securite",
    ),
    "onedrive": (
        "onedrive", "sync", "synchronisation", "synchronise", "syncing",
        "known folder", "stockage personnel", "storage", "stockage", "espace disque",
    ),
    "sharepoint": (
        "sharepoint", "site", "document library", "bibliotheque", "extranet",
        "guest", "invite", "b2b", "partage externe", "external sharing",
    ),
    "teams": (
        "teams", "channel", "canal", "meeting", "reunion", "voice", "voix",
        "appel", "calling", "clavardage", "chat", "statut teams",
    ),
    "licensing": (
        "license", "licence", "sku", "subscription", "abonnement", "service plan",
        "plan de service", "unlicensed", "sans licence", "assignation",
        "provisioning", "approvisionnement", "e3", "e5", "business premium",
    ),
    "intune": (
        "intune", "device", "poste", "ordinateur", "laptop", "portable",
        "enrollment", "enrolement", "compliance", "conformite", "company portal",
        "portail d'entreprise", "mdm", "autopilot", "windows", "macos", "ios",
    ),
    "general": (
        "onboarding", "offboarding", "depart", "nouvel employe", "new hire",
        "disabled", "desactive", "health", "sante", "overview", "apercu",
        "diagnostic complet", "readiness", "etat global",
    ),
    "reports": (
        "report", "rapport", "audit", "historique", "export", "compliance report",
        "acces historique", "audit log", "journal",
    ),
    "other": (
        "upn", "smtp alignment", "alias", "primary smtp", "suffix", "suffixe",
        "renommer", "rename", "mariage", "changement de nom",
    ),
}

# Targeted keyword boosts for individual operation IDs loaded from the catalog.
_OPERATION_SYMPTOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "M365.ENTRA.USER_IDENTITY": ("identity", "identite", "object id", "guid", "user profile", "upn"),
    "M365.ENTRA.USER_SIGNINS": ("sign-in", "signin", "connexion", "aadsts", "login", "failed login"),
    "M365.ENTRA.USER_MFA_AUDIT": ("mfa", "2fa", "authenticator", "verification", "conditional access", "acces conditionnel"),
    "M365.ENTRA.PASSWORD_AND_ACCOUNT_POSTURE": ("password", "mot de passe", "expired", "expire", "sync", "disabled", "desactive"),
    "M365.ENTRA.GROUP_AND_ROLE_MEMBERSHIP": ("group", "groupe", "role", "admin", "security group", "membership"),
    "M365.EXCHANGE.MAILBOX_SUMMARY": ("mailbox", "boite aux lettres", "boite partagee", "shared mailbox", "outlook", "exchange", "courriel"),
    "M365.EXCHANGE.MAILBOX_QUOTA_AND_HOLD": ("quota", "plein", "full", "storage", "stockage", "archive", "litigation", "hold"),
    "M365.EXCHANGE.FORWARDING_AND_AUTO_REPLY": ("forwarding", "transfert", "auto-reply", "repondeur", "oof", "out of office", "inbox rule"),
    "M365.EXCHANGE.MAILBOX_PERMISSIONS_AUDIT": ("shared mailbox", "boite partagee", "permission", "delegate", "delegation", "send as", "full access"),
    "M365.ENTRA.USER_LICENSES": ("license", "licence", "sku", "subscription", "abonnement", "e3", "e5"),
    "M365.LICENSING.SERVICE_PLAN_AUDIT": ("service plan", "plan de service", "provisioning", "approvisionnement", "disabled plan"),
    "M365.TEAMS.USER_READINESS": ("teams", "voice", "voix", "teams license", "licence teams", "readiness"),
    "M365.TEAMS.CLIENT_SIGNINS": ("teams", "client", "connexion teams", "teams desktop", "meeting", "reunion"),
    "M365.SHAREPOINT.ACCESS_DIAGNOSTIC": ("sharepoint", "site", "acces site", "bibliotheque", "document library"),
    "M365.SHAREPOINT.EXTERNAL_SHARING_AND_GUEST_POSTURE": ("external sharing", "partage externe", "guest", "invite", "b2b", "sharepoint"),
    "M365.ONEDRIVE.SYNC_AND_STORAGE_DIAGNOSTIC": ("onedrive", "sync", "synchronisation", "synchronise", "storage", "stockage"),
    "M365.ONEDRIVE.CLIENT_SYNC_SIGNINS": ("onedrive", "sync", "synchronisation", "client", "connexion onedrive"),
    "M365.INTUNE.COMPLIANCE_AND_ENROLLMENT": ("intune", "compliance", "conformite", "enrollment", "enrolement", "company portal"),
    "M365.INTUNE.DEVICE_INVENTORY_AND_OS_POSTURE": ("device", "poste", "intune", "inventory", "inventaire", "os", "windows"),
    "M365.SECURITY.RISKY_SIGNIN_AUDIT": ("phishing", "hameconnage", "compromised", "compromis", "risky", "risque", "impossible travel", "suspicious"),
    "M365.SECURITY.LEGACY_AUTH_AND_LOCKOUT_AUDIT": ("lockout", "locked out", "compte bloque", "verrouille", "legacy auth", "brute force", "pop", "imap"),
    "M365.REPORTS.USER_ACCESS_AUDIT_REPORT": ("report", "rapport", "audit", "access audit", "export"),
    "M365.OTHER.UPN_SMTP_ALIGNMENT": ("upn", "smtp", "alias", "mismatch", "alignement", "changement de nom"),
    "M365.GENERAL.TENANT_USER_OVERVIEW": ("overview", "apercu", "onboarding", "offboarding", "nouvel employe", "depart", "health"),
    "M365.GENERAL.SERVICE_READINESS_AUDIT": ("readiness", "provisioning", "approvisionnement", "onboarding", "new hire"),
}

# Bilingual keyword triggers and multi-category pairings for Guided Workflows.
_WORKFLOW_PROFILES: dict[str, dict[str, Any]] = {
    "lockout_and_auth_triage": {
        "category": "workflows",
        "categories": ("entra-id", "security"),
        "keywords": (
            "lockout", "locked out", "compte bloque", "compte verrouille", "verrouille",
            "bloque", "mfa", "2fa", "authenticator", "conditional access", "acces conditionnel",
            "password", "mot de passe", "aadsts", "sign-in", "connexion", "legacy auth",
        ),
        "description": "Account lockout, password posture, legacy auth, and MFA sign-in triage.",
    },
    "mailbox_delivery_triage": {
        "category": "workflows",
        "categories": ("exchange-online",),
        "keywords": (
            "shared mailbox", "boite partagee", "boite aux lettres", "mailbox",
            "ndr", "bounce", "rebond", "message trace", "suivi de message",
            "distribution", "forwarding", "transfert", "quota", "plein", "outlook", "smtp", "exo",
            "permission", "delegation",
        ),
        "description": "Mailbox summary, forwarding/auto-reply rules, and delegation permissions.",
    },
    "security_triage": {
        "category": "workflows",
        "categories": ("security", "entra-id"),
        "keywords": (
            "phishing", "hameconnage", "compromised", "compromis", "impossible travel",
            "voyage impossible", "risky", "risque", "inbox rule", "regle de boite",
            "suspicious", "suspect", "session", "revoke", "revoquer", "breach", "piratage",
        ),
        "description": "Compromised account, risky sign-ins, and MFA security incident triage.",
    },
    "collaboration_readiness": {
        "category": "workflows",
        "categories": ("teams", "sharepoint", "onedrive"),
        "keywords": (
            "onedrive", "sharepoint", "teams", "storage", "stockage", "sync",
            "synchronisation", "synchronise", "site", "channel", "canal",
        ),
        "description": "Teams readiness, SharePoint site access, and OneDrive sync diagnostics.",
    },
    "full_user_snapshot": {
        "category": "workflows",
        "categories": ("general", "entra-id", "licensing", "exchange-online"),
        "keywords": (
            "onboarding", "offboarding", "depart", "nouvel employe", "new hire",
            "license", "licence", "disabled", "desactive", "overview", "apercu",
            "full diagnostic", "diagnostic complet",
        ),
        "description": "4-step baseline snapshot covering identity, licenses, sign-ins, and mailbox.",
    },
}

_OLLAMA_SUGGESTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "item_type": {"type": "string", "enum": ["operation", "workflow"]},
                    "reason": {"type": "string"},
                    "suggested_target": {"type": "string"},
                },
                "required": ["item_id", "item_type", "reason", "suggested_target"],
            },
        }
    },
    "required": ["suggestions"],
}

_OLLAMA_SYSTEM_PROMPT = (
    "You are an MSP Microsoft 365 triage assistant supporting Canadian English and "
    "Canadian French IT tickets. Given a ticket summary and a shortlist of real M365 "
    "diagnostic operations and workflows, choose the 1 to 3 best-fit diagnostics ONLY "
    "from the provided candidate list. Never invent item_id values or target email/UPN "
    "addresses. Explain why each candidate fits in one short sentence matching the ticket "
    "language. Return strict JSON matching the schema."
)


class M365SuggesterService:
    """Recommends real M365 operations/workflows from TicketContext with offline rules + optional Ollama."""

    def __init__(
        self,
        catalog_entries: Any,
        workflows: Mapping[str, Mapping[str, Any]],
        ollama_client: Any = None,
    ) -> None:
        self._operations = self._load_operations(catalog_entries)
        self._workflows = self._load_workflows(workflows)
        self._ollama_client = ollama_client

    @staticmethod
    def _load_operations(catalog_entries: Any) -> dict[str, _CatalogEntry]:
        ops: dict[str, _CatalogEntry] = {}
        if catalog_entries is None:
            return ops

        items: list[Any] = []
        if hasattr(catalog_entries, "categories") and hasattr(catalog_entries, "operations"):
            seen: set[str] = set()
            for cat in catalog_entries.categories:
                if getattr(cat, "kind", "") != "operations":
                    continue
                for op in catalog_entries.operations(cat.id, "", "all", "all"):
                    if op.id not in seen:
                        seen.add(op.id)
                        items.append(op)
        elif isinstance(catalog_entries, Mapping):
            items = list(catalog_entries.values())
        elif isinstance(catalog_entries, Iterable):
            items = list(catalog_entries)

        for op in items:
            if isinstance(op, Mapping):
                op_id = str(op.get("id", "")).strip()
                title = str(op.get("title", "")).strip()
                desc = str(op.get("description", "")).strip()
                cat_ids = op.get("category_ids") or ()
                category = str(cat_ids[0]) if cat_ids else str(op.get("category", "other"))
                search_text = str(op.get("search_text", ""))
            else:
                op_id = str(getattr(op, "id", "")).strip()
                title = str(getattr(op, "title", "")).strip()
                desc = str(getattr(op, "description", "")).strip()
                cat_ids = getattr(op, "category_ids", ()) or ()
                category = str(cat_ids[0]) if cat_ids else "other"
                search_text = str(getattr(op, "search_text", ""))
            if not op_id:
                continue
            ops[op_id] = _CatalogEntry(
                item_id=op_id,
                title=title or op_id,
                category=category,
                description=desc,
                search_text=search_text or f"{op_id} {title} {desc} {category}".casefold(),
            )
        return ops

    @staticmethod
    def _load_workflows(workflows: Mapping[str, Mapping[str, Any]]) -> dict[str, _WorkflowEntry]:
        loaded: dict[str, _WorkflowEntry] = {}
        for wf_id, data in (workflows or {}).items():
            key = str(wf_id).strip()
            if not key or not isinstance(data, Mapping):
                continue
            title = str(data.get("title", key)).strip() or key
            steps = tuple(str(s) for s in (data.get("steps") or ()) if s)
            profile_desc = str(_WORKFLOW_PROFILES.get(key, {}).get("description", ""))
            desc = str(data.get("description", "")).strip() or profile_desc or ", ".join(steps)
            loaded[key] = _WorkflowEntry(
                item_id=key,
                title=title,
                description=desc,
                steps=steps,
            )
        return loaded

    @staticmethod
    def pick_best_target(context: TicketContext) -> str:
        """Select the best UPN/email (skipping no-reply senders when a real user exists) or GUID."""
        entities = context.entities or {}
        candidates: list[str] = []
        seen: set[str] = set()
        for key in ("upns", "emails"):
            for raw in entities.get(key, []):
                val = str(raw).strip()
                low = val.casefold()
                if val and low not in seen:
                    seen.add(low)
                    candidates.append(val)

        real_users = [
            addr for addr in candidates
            if not any(addr.casefold().startswith(prefix) for prefix in _NO_REPLY_PREFIXES)
        ]
        if real_users:
            return real_users[0]

        for raw in entities.get("guids", []):
            val = str(raw).strip()
            if val:
                return val

        return candidates[0] if candidates else ""

    def suggest(
        self,
        context: TicketContext,
        *,
        limit: int = 3,
        use_ollama: bool = True,
    ) -> list[M365Suggestion]:
        """Return up to `limit` M365 suggestions using Ollama when online or deterministic rules."""
        max_items = max(1, int(limit))
        combined = f"{context.title} {context.clean_text}".strip()
        if len(combined) < 10:
            return []

        scored_ops, scored_workflows = self._score_candidates(context)
        rule_suggestions = self._build_rule_suggestions(
            context,
            scored_ops,
            scored_workflows,
            limit=max_items,
        )

        if (
            not use_ollama
            or len(combined) < 15
            or not rule_suggestions
            or self._ollama_client is None
            or not self._safe_is_online()
        ):
            return rule_suggestions

        shortlist_ops = [entry for _, entry, _ in scored_ops[:8]]
        if not shortlist_ops and not self._workflows:
            return rule_suggestions

        ollama_results = self._rerank_with_ollama(
            context,
            shortlist_ops=shortlist_ops,
            limit=max_items,
        )
        return ollama_results if ollama_results else rule_suggestions

    def suggest_rules(self, context: TicketContext, *, limit: int = 3) -> list[M365Suggestion]:
        """Deterministic offline rule-only diagnostic recommendations."""
        combined = f"{context.title} {context.clean_text}".strip()
        if len(combined) < 10:
            return []
        scored_ops, scored_workflows = self._score_candidates(context)
        return self._build_rule_suggestions(
            context,
            scored_ops,
            scored_workflows,
            limit=max(1, int(limit)),
        )

    def _safe_is_online(self) -> bool:
        try:
            return bool(self._ollama_client.is_online())
        except Exception:
            return False

    def _score_candidates(
        self,
        context: TicketContext,
    ) -> tuple[
        list[tuple[float, _CatalogEntry, list[str]]],
        list[tuple[float, _WorkflowEntry, list[str]]],
    ]:
        title_raw = _normalize_text(context.title)
        title_folded = _normalize_folded(context.title)
        body_raw = _normalize_text(context.clean_text)
        body_folded = _normalize_folded(context.clean_text)
        checklist_text = " ".join(context.checklist_open)
        checklist_raw = _normalize_text(checklist_text)
        checklist_folded = _normalize_folded(checklist_text)

        full_raw = f"{title_raw} {body_raw} {checklist_raw}".strip()
        full_folded = f"{title_folded} {body_folded} {checklist_folded}".strip()

        has_priority_pill = any(pill in _PRIORITY_PILLS for pill in context.triage_pills)

        category_scores: dict[str, float] = {}
        category_hits: dict[str, list[str]] = {}
        for cat_id, keywords in _CATEGORY_SYMPTOM_KEYWORDS.items():
            hits: list[str] = []
            score = 0.0
            for kw in keywords:
                if _keyword_in_text(kw, full_raw, full_folded):
                    hits.append(kw)
                    score += 1.6
                    if _keyword_in_text(kw, title_raw, title_folded):
                        score += 1.2
                    if checklist_raw and _keyword_in_text(kw, checklist_raw, checklist_folded):
                        score += 0.6
            if hits:
                category_scores[cat_id] = score
                category_hits[cat_id] = hits

        scored_ops: list[tuple[float, _CatalogEntry, list[str]]] = []
        for entry in self._operations.values():
            score = category_scores.get(entry.category, 0.0) * 0.75
            hits: list[str] = list(category_hits.get(entry.category, []))

            op_keywords = _OPERATION_SYMPTOM_KEYWORDS.get(entry.item_id, ())
            for kw in op_keywords:
                if _keyword_in_text(kw, full_raw, full_folded):
                    if kw not in hits:
                        hits.append(kw)
                    score += 2.2
                    if _keyword_in_text(kw, title_raw, title_folded):
                        score += 1.4
                    if checklist_raw and _keyword_in_text(kw, checklist_raw, checklist_folded):
                        score += 0.8

            # Direct catalog title/ID token match in ticket title or body.
            title_tokens = [
                tok for tok in re.split(r"[^a-z0-9]+", _normalize_folded(entry.title))
                if len(tok) >= 4 and tok not in {"user", "audit", "posture", "summary", "client"}
            ]
            for tok in title_tokens:
                if _keyword_in_text(tok, title_raw, title_folded):
                    score += 1.5
                    if tok not in hits:
                        hits.append(tok)
                elif _keyword_in_text(tok, full_raw, full_folded):
                    score += 0.7
                    if tok not in hits:
                        hits.append(tok)

            if score > 0 and has_priority_pill:
                score += 0.75

            if score >= _MIN_SCORE_THRESHOLD:
                scored_ops.append((score, entry, hits[:4]))

        scored_ops.sort(key=lambda item: (-item[0], item[1].item_id))

        matched_categories = {cat for cat, s in category_scores.items() if s >= 1.5}
        scored_workflows: list[tuple[float, _WorkflowEntry, list[str]]] = []
        for wf_id, wf in self._workflows.items():
            profile = _WORKFLOW_PROFILES.get(wf_id, {})
            wf_keywords = tuple(profile.get("keywords", ()))
            wf_categories = tuple(profile.get("categories", ()))

            score = 0.0
            hits = []
            for kw in wf_keywords:
                if _keyword_in_text(kw, full_raw, full_folded):
                    hits.append(kw)
                    score += 1.8
                    if _keyword_in_text(kw, title_raw, title_folded):
                        score += 1.2

            overlap_cats = [cat for cat in wf_categories if cat in matched_categories]
            if len(overlap_cats) >= 2:
                score += 3.5 * len(overlap_cats)
            elif len(overlap_cats) == 1 and hits:
                score += 1.5
            if len(hits) >= 2:
                score += 3.0

            if score > 0 and has_priority_pill:
                score += 0.8

            if score >= _MIN_SCORE_THRESHOLD + 0.5:
                scored_workflows.append((score, wf, hits[:4]))

        scored_workflows.sort(key=lambda item: (-item[0], item[1].item_id))
        return scored_ops, scored_workflows

    def _build_rule_suggestions(
        self,
        context: TicketContext,
        scored_ops: list[tuple[float, _CatalogEntry, list[str]]],
        scored_workflows: list[tuple[float, _WorkflowEntry, list[str]]],
        *,
        limit: int,
    ) -> list[M365Suggestion]:
        target = self.pick_best_target(context)
        merged: list[tuple[float, M365Suggestion]] = []

        for score, wf, hits in scored_workflows:
            merged.append(
                (
                    score + 0.5,
                    M365Suggestion(
                        item_id=wf.item_id,
                        item_type="workflow",
                        title=wf.title,
                        category="workflows",
                        reason=self._format_rule_reason("workflow", hits, context.triage_pills),
                        suggested_target=target,
                        confidence=round(min(0.98, 0.45 + score * 0.06), 2),
                        engine="rules",
                    ),
                )
            )

        for score, op, hits in scored_ops:
            merged.append(
                (
                    score,
                    M365Suggestion(
                        item_id=op.item_id,
                        item_type="operation",
                        title=op.title,
                        category=op.category,
                        reason=self._format_rule_reason("operation", hits, context.triage_pills),
                        suggested_target=target,
                        confidence=round(min(0.95, 0.40 + score * 0.06), 2),
                        engine="rules",
                    ),
                )
            )

        merged.sort(key=lambda pair: (-pair[0], pair[1].item_id))
        return [item for _, item in merged[:limit]]

    @staticmethod
    def _format_rule_reason(
        kind: str,
        hits: list[str],
        triage_pills: tuple[str, ...],
    ) -> str:
        pill_note = ""
        urgent = [p for p in triage_pills if p in _PRIORITY_PILLS]
        if urgent:
            pill_note = f" [{', '.join(urgent[:2])}]"
        if hits:
            joined = ", ".join(hits[:3])
            label = "multi-step workflow" if kind == "workflow" else "diagnostic"
            return f"Matches ticket symptoms ({joined}){pill_note} — recommended {label}."
        return f"Matches ticket category context{pill_note}."

    def _rerank_with_ollama(
        self,
        context: TicketContext,
        *,
        shortlist_ops: list[_CatalogEntry],
        limit: int,
    ) -> list[M365Suggestion]:
        candidate_lines: list[str] = ["WORKFLOW CANDIDATES (item_type='workflow'):"]
        for wf in self._workflows.values():
            candidate_lines.append(
                f"- item_id={wf.item_id} | title={wf.title} | desc={wf.description}"
            )
        candidate_lines.append("\nOPERATION CANDIDATES (item_type='operation'):")
        for op in shortlist_ops:
            candidate_lines.append(
                f"- item_id={op.item_id} | category={op.category} | title={op.title} | desc={op.description}"
            )

        preserved = context.preserved_tokens()
        target_hint = self.pick_best_target(context)
        user_prompt = (
            f"Ticket Context:\n{context.to_summary_block(max_body_chars=1800)}\n\n"
            f"Valid Target Tokens: {', '.join(preserved[:10]) if preserved else 'none'}\n"
            f"Default Best Target: {target_hint or 'none'}\n"
            f"Max Suggestions: {limit}\n\n"
            + "\n".join(candidate_lines)
        )

        try:
            raw = self._ollama_client.chat(
                _OLLAMA_SYSTEM_PROMPT,
                user_prompt,
                json_schema=_OLLAMA_SUGGESTION_SCHEMA,
                num_ctx=4096,
                temperature=0.1,
                timeout=15.0,
            )
            parsed = json.loads(raw)
        except Exception:
            return []

        raw_items = parsed.get("suggestions") if isinstance(parsed, dict) else None
        if not isinstance(raw_items, list):
            return []

        preserved_lookup = {tok.casefold(): tok for tok in preserved}
        fallback_target = target_hint
        validated: list[M365Suggestion] = []
        seen_keys: set[tuple[str, str]] = set()

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("item_id", "")).strip()
            item_type = str(item.get("item_type", "")).strip().lower()
            reason = " ".join(str(item.get("reason", "")).split())[:180]
            raw_target = str(item.get("suggested_target", "")).strip()

            if (item_type, item_id) in seen_keys:
                continue

            if item_type == "operation" and item_id in self._operations:
                op = self._operations[item_id]
                title = op.title
                category = op.category
            elif item_type == "workflow" and item_id in self._workflows:
                wf = self._workflows[item_id]
                title = wf.title
                category = "workflows"
            else:
                # Reject any hallucinated item_id or item_type.
                continue

            # Reject hallucinated targets unless verbatim in context.preserved_tokens().
            resolved_target = preserved_lookup.get(raw_target.casefold(), fallback_target)
            if any(resolved_target.casefold().startswith(p) for p in _NO_REPLY_PREFIXES) and fallback_target:
                resolved_target = fallback_target

            seen_keys.add((item_type, item_id))
            validated.append(
                M365Suggestion(
                    item_id=item_id,
                    item_type=item_type,
                    title=title,
                    category=category,
                    reason=reason or "Matched by local Ollama ticket context analysis.",
                    suggested_target=resolved_target,
                    confidence=round(max(0.55, 0.94 - idx * 0.08), 2),
                    engine="ollama",
                )
            )
            if len(validated) >= limit:
                break

        return validated
