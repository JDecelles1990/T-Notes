"""Pure-Python declarative AI specs, Pydantic v2 schemas, and Company lookup helpers for Quick-Tools."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field

OLLAMA_QUICK_TOOLS_MODEL = "qwen3.5:4b"
OLLAMA_QUICK_TOOLS_NUM_CTX = 16384
OLLAMA_QUICK_TOOLS_MAX_NOTE_CHARS = 16000

GENERIC_CONSUMER_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "yahoo.com",
        "icloud.com",
        "proton.me",
        "example.com",
    }
)

_GUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$")
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_FENCE_START_RE = re.compile(r"^\s*```(?:json|JSON)?\s*\r?\n?")
_FENCE_END_RE = re.compile(r"\r?\n?\s*```\s*$")
_COMMON_WEB_PREFIXES = (
    "www.",
    "mail.",
    "portal.",
    "webmail.",
    "outlook.",
    "login.",
    "autodiscover.",
    "vpn.",
)


@dataclass(frozen=True)
class OllamaActionSpec:
    """Immutable specification for a Quick-Tools Local Ollama action."""

    id: str
    label: str
    system_prompt: str
    temperature: float
    schema_name: str


class ClassifiedEntity(BaseModel):
    """Single entity classified or deep-extracted by Local Ollama."""

    value: str = Field(..., min_length=1)
    category: Literal[
        "UPN/Email",
        "GUID",
        "IPv4",
        "Error Code",
        "Event ID",
        "Hostname",
        "Ticket ID",
        "URL",
    ]
    role: str = Field(..., min_length=1)
    confidence: Literal["high", "medium", "low"]


class EntityDeepExtractResult(BaseModel):
    """Result schema for AI Classify & Deep Extract."""

    entities: list[ClassifiedEntity] = Field(default_factory=list)
    missing_info_hint: str = ""


class ClipboardVisionTriageResult(BaseModel):
    """Result schema for multimodal clipboard screenshot triage."""

    summary: str
    error_codes: list[str] = Field(default_factory=list)
    upns_or_emails: list[str] = Field(default_factory=list)
    hostnames: list[str] = Field(default_factory=list)
    probable_cause: str = ""
    next_checks: list[str] = Field(default_factory=list)


class ErrorExplainResult(BaseModel):
    """Result schema for Explain Selected entity/error/event diagnostics."""

    item: str
    meaning: str
    likely_causes: list[str] = Field(default_factory=list)
    suggested_m365_check: str = ""


class QuickDraftResult(BaseModel):
    """Result schema for Read-Only Command/KQL or Missing-Info Follow-Up drafts."""

    output_text: str
    safety_note: str = ""


ACTION_CLASSIFY_EXTRACT = OllamaActionSpec(
    id="classify_deep_extract",
    label="AI Classify & Deep Extract",
    temperature=0.0,
    schema_name="EntityDeepExtractResult",
    system_prompt=(
        "You are an L2 MSP triage assistant. Review the ticket note and pre-extracted regex entities. "
        "Assign roles to each relevant entity (such as Affected User, Requester, Suspicious Sender, "
        "Admin, Test/Loopback, Device, Error, or Reference) and extract missed technical indicators "
        "(Error Code, Event ID, Hostname). Return ONLY valid JSON with exact keys: "
        "entities (array of {value, category, role, confidence}) and missing_info_hint (string). "
        "Allowed category values: UPN/Email, GUID, IPv4, Error Code, Event ID, Hostname, Ticket ID, URL. "
        "Allowed confidence values: high, medium, low. "
        "If the input lacks enough information, state what is missing instead of guessing."
    ),
)

ACTION_SCAN_CLIPBOARD = OllamaActionSpec(
    id="scan_clipboard_image",
    label="Scan Clipboard",
    temperature=0.0,
    schema_name="ClipboardVisionTriageResult",
    system_prompt=(
        "You are an L2 IT triage vision specialist analyzing a support screenshot. "
        "Return ONLY valid JSON with exact keys: summary (string), error_codes (array of strings), "
        "upns_or_emails (array of strings), hostnames (array of strings), probable_cause (string), "
        "and next_checks (array of concise diagnostic check strings). Extract identifiers verbatim. "
        "If the input lacks enough information, state what is missing instead of guessing."
    ),
)

ACTION_EXPLAIN_ITEM = OllamaActionSpec(
    id="explain_selected_item",
    label="Explain Selected",
    temperature=0.0,
    schema_name="ErrorExplainResult",
    system_prompt=(
        "You are an L2 Microsoft 365 and Windows systems engineer. Explain the selected item "
        "(error code, NDR, Event ID, IP, UPN, or URL) in the context of the surrounding ticket note. "
        "Suggest only read-only diagnostic verification steps—never state unverified fixes. "
        "Return ONLY valid JSON with exact keys: item (string), meaning (string), "
        "likely_causes (array of strings), and suggested_m365_check (string). "
        "If the input lacks enough information, state what is missing instead of guessing."
    ),
)

ACTION_READONLY_COMMAND = OllamaActionSpec(
    id="generate_readonly_command",
    label="Read-Only Command / KQL",
    temperature=0.1,
    schema_name="QuickDraftResult",
    system_prompt=(
        "You are a senior MSP systems engineer generating strictly READ-ONLY diagnostic queries "
        "(PowerShell Get-*/Test-*/Resolve-*/Select-*, CMD read-only lookup tools, or Microsoft "
        "Defender/Entra KQL queries). Strictly forbid destructive or mutating commands including "
        "Remove-*, Set-*, New-*, Disable-*, Enable-*, Clear-*, del, erase, rmdir, rm, format, or "
        "diskpart. Return ONLY valid JSON with exact keys: output_text (string containing only the "
        "ready-to-review command/query without markdown fences) and safety_note (string). "
        "If the input lacks enough information, state what is missing instead of guessing."
    ),
)

ACTION_MISSING_INFO_FOLLOWUP = OllamaActionSpec(
    id="generate_missing_info_followup",
    label="Missing-Info Follow-Up",
    temperature=0.1,
    schema_name="QuickDraftResult",
    system_prompt=(
        "You are an MSP service desk technician drafting a polite, concise 2-sentence follow-up "
        "message asking the client ONLY for missing triage details needed to progress the ticket "
        "(match requested language: English EN or Canadian French fr-CA). Omit internal hostnames "
        "and raw logs. Return ONLY valid JSON with exact keys: output_text (string containing ONLY "
        "the 2-sentence message with no preamble or quotes) and safety_note (string). "
        "If the input lacks enough information, state what is missing instead of guessing."
    ),
)

ALL_QUICK_TOOLS_ACTIONS: tuple[OllamaActionSpec, ...] = (
    ACTION_CLASSIFY_EXTRACT,
    ACTION_SCAN_CLIPBOARD,
    ACTION_EXPLAIN_ITEM,
    ACTION_READONLY_COMMAND,
    ACTION_MISSING_INFO_FOLLOWUP,
)


def normalize_quick_tools_text(text: str) -> str:
    """Normalize Qt paragraph separators and CRLF line endings."""
    if not text:
        return ""
    return text.replace("\u2029", "\n").replace("\r\n", "\n").replace("\r", "\n")


def strip_markdown_fences(raw: str) -> str:
    """Remove optional <think> blocks and markdown code fences around JSON output."""
    cleaned = _THINK_RE.sub("", raw or "").strip()
    cleaned = _FENCE_START_RE.sub("", cleaned)
    cleaned = _FENCE_END_RE.sub("", cleaned)
    return cleaned.strip()


def is_consumer_domain(domain: str) -> bool:
    """Return True when domain is a generic consumer or placeholder email domain."""
    cleaned = (domain or "").strip().lower().rstrip(".")
    return cleaned in GENERIC_CONSUMER_DOMAINS


def extract_company_lookup_key(entity_value: str) -> tuple[Optional[str], Optional[str]]:
    """Derive ('domain' | 'tenant_id', normalized_value) from a selected entity, or (None, None)."""
    val = (entity_value or "").strip()
    if not val:
        return None, None

    if _GUID_RE.match(val):
        return "tenant_id", val.lower()

    email_match = _EMAIL_RE.match(val)
    if email_match:
        return "domain", email_match.group(1).lower().rstrip(".")

    if val.lower().startswith(("http://", "https://")):
        parsed = urlparse(val)
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if not host or "." not in host:
            return None, None
        # Keep IPv4 hosts as non-domain entities
        if re.match(r"^(?:\d{1,3}\.){3}\d{1,3}$", host):
            return None, None
        for prefix in _COMMON_WEB_PREFIXES:
            if host.startswith(prefix):
                candidate = host[len(prefix) :]
                if "." in candidate:
                    host = candidate
                break
        return "domain", host

    return None, None
