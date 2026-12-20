"""Deterministic PII scrubber and Clean KB Exporter (pure Python)."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
import time
from typing import Any

from src.services.ticket_context_builder import IMAGE_URI_RE, TASK_LINK_RE, TicketContext

_SECRET_LINE_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|mdp|mot\s+de\s+passe|temp\s+pass(?:word)?|"
    r"secret|token|bearer|api[_-]?key|access[_-]?key|key)\b"
    r"(\s*(?:[:=]|is|est)\s*)([^\s,;]+)"
)
_SHAREPOINT_URL_RE = re.compile(
    r"https?://[A-Za-z0-9.-]+\.sharepoint\.com(?:/[^\s<>\"'\]\)]*)?",
    re.IGNORECASE,
)
_ONMICROSOFT_DOMAIN_RE = re.compile(
    r"\b[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.onmicrosoft\.com\b",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_TICKET_RE = re.compile(
    r"(?:\b(?:INC|SR|CHG|PRB|TASK|REQ|RITM|TKT|CASE)-?\d{3,10}\b|#[1-9]\d{4,9}\b)",
    re.IGNORECASE,
)
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_IPV6_RE = re.compile(
    r"(?<![A-Za-z0-9:])(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}(?![A-Za-z0-9:])"
)
_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}(?!\w)"
)
_WIN_USER_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\)([^\\\s/:*?\"<>|]+)", re.IGNORECASE)
_TASK_ANCHOR_TEXT_RE = re.compile(r"task://toggle[^\s]*")
_INLINE_PASS_THROUGH_LOOPBACK = frozenset({"127.0.0.1", "0.0.0.0"})

_KB_POLISH_SYSTEM_PROMPT = (
    "You convert already-sanitized IT support ticket notes into a concise, copy-paste-ready "
    "Knowledge Base article using Markdown sections: ## Symptom, ## Root Cause, ## Resolution, "
    "and ## Verification. Respond in the primary language of the input notes (English or "
    "Canadian French). Preserve every bracketed redaction placeholder (such as [USER_1], "
    "[IP_1], [SECRET_1], [CLIENT_1], [GUID_1]) and all error codes (AADSTS..., 0x800...) "
    "and PowerShell cmdlets verbatim. Never invent facts or remediation steps not in the notes."
)


@dataclass(frozen=True)
class ScrubbedExport:
    """Sanitized ticket text plus deterministic redaction telemetry."""

    scrubbed_text: str
    redaction_counts: dict[str, int]
    total_redactions: int
    kb_formatted: bool
    engine: str  # "regex" | "regex+ollama"
    elapsed_ms: int


class _PlaceholderRegistry:
    """Assigns stable numbered placeholders per unique value and counts category hits."""

    def __init__(self) -> None:
        self._value_map: dict[tuple[str, str], str] = {}
        self._type_counters: dict[str, int] = {}
        self.counts: dict[str, int] = {}
        self.raw_values: list[str] = []

    def replace(self, prefix: str, category: str, raw_value: str) -> str:
        norm = raw_value.casefold()
        key = (prefix, norm)
        placeholder = self._value_map.get(key)
        if placeholder is None:
            idx = self._type_counters.get(prefix, 0) + 1
            self._type_counters[prefix] = idx
            placeholder = f"[{prefix}_{idx}]"
            self._value_map[key] = placeholder
            self.raw_values.append(raw_value)
        self.counts[category] = self.counts.get(category, 0) + 1
        return placeholder


class PiiScrubberService:
    """Deterministically scrubs client PII before optional KB Markdown polishing."""

    def __init__(self, ollama_client: Any = None) -> None:
        self._ollama_client = ollama_client

    def scrub(
        self,
        context: TicketContext,
        *,
        custom_terms: tuple[str, ...] = (),
        format_as_kb: bool = False,
        use_ollama: bool = False,
    ) -> ScrubbedExport:
        """Scrub all PII from TicketContext; only scrubbed text may ever reach Ollama."""
        started = time.monotonic()
        registry = _PlaceholderRegistry()

        raw_parts: list[str] = []
        if context.title.strip():
            raw_parts.append(context.title.strip())
        if context.clean_text.strip():
            raw_parts.append(context.clean_text.strip())
        text = "\n\n".join(raw_parts)

        # Remove internal T-Notes URI artifacts cleanly.
        text = IMAGE_URI_RE.sub("", text)
        text = TASK_LINK_RE.sub("", text)
        text = _TASK_ANCHOR_TEXT_RE.sub("", text)

        # 1. Custom terms (longest first, case-insensitive, word-boundary safe).
        cleaned_terms = sorted(
            {t.strip() for t in custom_terms if isinstance(t, str) and t.strip()},
            key=len,
            reverse=True,
        )
        for term in cleaned_terms:
            pattern = re.compile(
                r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])",
                re.IGNORECASE,
            )
            text = pattern.sub(
                lambda m: registry.replace("CLIENT", "Client", m.group(0)),
                text,
            )

        # 2. Passwords, secrets, bearer/API tokens following markers.
        text = _SECRET_LINE_RE.sub(
            lambda m: f"{m.group(1)}{m.group(2)}{registry.replace('SECRET', 'Secret', m.group(3))}",
            text,
        )

        # 3. SharePoint URLs and *.onmicrosoft.com tenant domains.
        text = _SHAREPOINT_URL_RE.sub(
            lambda m: registry.replace("TENANT_URL", "Tenant", m.group(0)),
            text,
        )
        text = _ONMICROSOFT_DOMAIN_RE.sub(
            lambda m: registry.replace("TENANT_DOMAIN", "Tenant", m.group(0)),
            text,
        )

        # 4. Emails / UPNs (combine regex with context.entities).
        text = _EMAIL_RE.sub(
            lambda m: registry.replace("USER", "UPN/Email", m.group(0)),
            text,
        )
        for entity_key in ("upns", "emails"):
            for ent in context.entities.get(entity_key, []):
                val = str(ent).strip()
                if val and val in text:
                    text = text.replace(val, registry.replace("USER", "UPN/Email", val))

        # 5. GUIDs / UUIDs.
        text = _GUID_RE.sub(
            lambda m: registry.replace("GUID", "GUID", m.group(0)),
            text,
        )

        # 6. Ticket / Incident IDs.
        text = _TICKET_RE.sub(
            lambda m: registry.replace("TICKET", "Ticket ID", m.group(0)),
            text,
        )

        # 7. IPv4 (preserving loopback) & IPv6 addresses.
        def _sub_ipv4(match: re.Match[str]) -> str:
            cand = match.group(0)
            if cand in _INLINE_PASS_THROUGH_LOOPBACK:
                return cand
            try:
                ipaddress.IPv4Address(cand)
            except ValueError:
                return cand
            return registry.replace("IP", "IPv4", cand)

        text = _IPV4_RE.sub(_sub_ipv4, text)

        def _sub_ipv6(match: re.Match[str]) -> str:
            cand = match.group(0)
            try:
                ipaddress.IPv6Address(cand)
            except ValueError:
                return cand
            return registry.replace("IP", "IPv6", cand)

        text = _IPV6_RE.sub(_sub_ipv6, text)

        # 8. MAC addresses.
        text = _MAC_RE.sub(
            lambda m: registry.replace("MAC", "MAC", m.group(0)),
            text,
        )

        # 9. North American phone numbers.
        text = _PHONE_RE.sub(
            lambda m: registry.replace("PHONE", "Phone", m.group(0)),
            text,
        )

        # 10. Windows user profile paths (C:\Users\<username>\...).
        text = _WIN_USER_PATH_RE.sub(
            lambda m: f"{m.group(1)}{registry.replace('USERNAME', 'User Path', m.group(2))}",
            text,
        )

        scrubbed = re.sub(r"\n{3,}", "\n\n", text).strip()
        engine = "regex"

        if format_as_kb and scrubbed:
            offline_kb = self._format_offline_kb(scrubbed)
            if use_ollama and self._ollama_client is not None and self._safe_is_online():
                polished = self._polish_kb_with_ollama(
                    scrubbed_text=scrubbed,
                    redacted_raw_values=registry.raw_values,
                )
                if polished is not None:
                    scrubbed = polished
                    engine = "regex+ollama"
                else:
                    scrubbed = offline_kb
            else:
                scrubbed = offline_kb

        total = sum(registry.counts.values())
        elapsed_ms = max(1, int(round((time.monotonic() - started) * 1000)))
        return ScrubbedExport(
            scrubbed_text=scrubbed,
            redaction_counts=dict(registry.counts),
            total_redactions=total,
            kb_formatted=bool(format_as_kb),
            engine=engine,
            elapsed_ms=elapsed_ms,
        )

    def _safe_is_online(self) -> bool:
        try:
            return bool(self._ollama_client.is_online())
        except Exception:
            return False

    @staticmethod
    def _format_offline_kb(scrubbed_text: str) -> str:
        lines = [ln.strip() for ln in scrubbed_text.splitlines() if ln.strip()]
        if not lines:
            return ""
        symptom = lines[0]
        checks: list[str] = []
        notes: list[str] = []
        for ln in lines[1:]:
            if ln.startswith(("[ ]", "[✔]", "[✓]", "- [ ]", "- [x]")):
                checks.append(ln)
            else:
                notes.append(ln)

        sections = [f"## Symptom\n{symptom}"]
        sections.append(
            "## Checks Performed\n"
            + ("\n".join(checks) if checks else "- Reviewed ticket diagnostics and logs.")
        )
        sections.append(
            "## Resolution / Notes\n"
            + ("\n".join(notes) if notes else symptom)
        )
        return "\n\n".join(sections)

    def _polish_kb_with_ollama(
        self,
        *,
        scrubbed_text: str,
        redacted_raw_values: list[str],
    ) -> str | None:
        # Privacy invariant: ONLY scrubbed_text is ever passed to Ollama.
        user_prompt = f"Sanitized Ticket Notes:\n{scrubbed_text}"
        try:
            polished = self._ollama_client.chat(
                _KB_POLISH_SYSTEM_PROMPT,
                user_prompt,
                num_ctx=4096,
                temperature=0.15,
                timeout=20.0,
            )
        except Exception:
            return None

        cleaned = str(polished or "").strip()
        if not cleaned:
            return None

        # Post-check safety net: ensure no previously redacted raw value leaked back.
        lowered = cleaned.casefold()
        for raw_val in redacted_raw_values:
            if len(raw_val) >= 4 and raw_val.casefold() in lowered:
                return None

        return cleaned
