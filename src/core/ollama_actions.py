"""Pure-Python OllamaActionSpec registry, Pydantic v2 schemas, and entity merge helpers."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

DEFAULT_OLLAMA_CHAT_MODEL = "qwen3.5:4b"
DEFAULT_OLLAMA_NUM_CTX = 16384

AI_DISCOVERY_CATEGORIES: frozenset[str] = frozenset(
    {"Error Code", "Event ID", "Hostname"}
)

EntityCategory = Literal[
    "UPN/Email",
    "GUID",
    "IPv4",
    "Error Code",
    "Event ID",
    "Hostname",
    "Ticket ID",
    "URL",
]

EntityRole = Literal[
    "Affected User",
    "Requester",
    "Suspicious Sender",
    "Admin",
    "Test/Loopback",
    "Device",
    "Error",
    "Reference",
]

EntityConfidence = Literal["high", "medium", "low"]

ActionMode = Literal["preview", "enrich_list", "replace", "insert_below", "clipboard"]

TriagePillName = Literal[
    "",
    "PASS",
    "FAIL",
    "WARN",
    "INFO",
    "RESOLVED",
    "BLOCKED",
    "WAITING",
    "P1",
    "VIP",
]

MspSummaryPreset = Literal["halopsa_internal", "l2_escalation", "client_update"]

SummaryLanguageCode = Literal["EN", "FR-CA"]

_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_FENCE_START_RE = re.compile(r"^\s*```(?:[A-Za-z0-9_-]+)?\s*\r?\n?")
_FENCE_END_RE = re.compile(r"\r?\n?\s*```\s*$")


@dataclass(frozen=True)
class OllamaActionSpec:
    """Immutable specification for a single Local Ollama action."""

    id: str
    label: str
    system_prompt: str
    mode: ActionMode
    temperature: float = 0.0
    num_ctx: int = DEFAULT_OLLAMA_NUM_CTX
    schema_name: str | None = None


class ClassifiedEntity(BaseModel):
    """Single technical indicator classified or deep-extracted by Local Ollama."""

    value: str = Field(..., min_length=1)
    category: EntityCategory
    role: EntityRole
    confidence: EntityConfidence


class EntityClassificationResult(BaseModel):
    """Structured result schema for Quick-Tools entity classification and deep extraction."""

    entities: list[ClassifiedEntity] = Field(default_factory=list)
    missing_info_hint: str = ""


class ClipboardVisionTriageResult(BaseModel):
    """Structured result schema for multimodal clipboard screenshot OCR triage."""

    summary: str
    error_codes: list[str] = Field(default_factory=list)
    upns_or_emails: list[str] = Field(default_factory=list)
    hostnames: list[str] = Field(default_factory=list)
    probable_cause: str = ""
    next_checks: list[str] = Field(default_factory=list)


class SelectedEntityExplainResult(BaseModel):
    """Structured result schema for contextual explanation of a selected indicator."""

    item: str
    meaning: str
    likely_causes: list[str] = Field(default_factory=list)
    suggested_m365_checks: list[str] = Field(default_factory=list)
    missing_info_hint: str = ""


class ChecklistConversionResult(BaseModel):
    """Structured result schema for converting highlighted text into actionable tasks."""

    items: list[str] = Field(default_factory=list)
    missing_info_hint: str = ""

    @field_validator("items", mode="after")
    @classmethod
    def _clean_and_cap_items(cls, raw_items: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in raw_items:
            text = " ".join(str(raw or "").split()).strip()
            if not text:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(text)
            if len(cleaned) >= 15:
                break
        return cleaned


class ScreenshotOcrResult(BaseModel):
    """Structured result schema for on-demand Vision OCR indexing of saved screenshots."""

    caption: str
    extracted_text: str = ""
    error_codes: list[str] = Field(default_factory=list)
    upns_or_emails: list[str] = Field(default_factory=list)
    hostnames: list[str] = Field(default_factory=list)


class TicketMetadataSuggestion(BaseModel):
    """Structured result schema for AI ticket metadata suggestion."""

    subject: str = ""
    company_name: str = ""
    triage_pill: TriagePillName = ""
    missing_info_hint: str = ""

    @field_validator("subject", "company_name", "missing_info_hint", mode="before")
    @classmethod
    def _strip_text_fields(cls, value: Any) -> str:
        return " ".join(str(value or "").split()).strip()

    @field_validator("triage_pill", mode="before")
    @classmethod
    def _normalize_triage_pill(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip().upper()


class MspFormattedOutput(BaseModel):
    """Structured result schema for MSP Summary Formatter presets."""

    formatted_text: str
    missing_info_warnings: list[str] = Field(default_factory=list)

    @field_validator("formatted_text", mode="before")
    @classmethod
    def _clean_formatted_text(cls, value: Any) -> str:
        return normalize_qt_text(str(value or "")).strip()

    @field_validator("missing_info_warnings", mode="after")
    @classmethod
    def _dedupe_warnings(cls, raw_items: list[str]) -> list[str]:
        return _dedupe_clean_tokens(raw_items)


@dataclass(frozen=True)
class SelectionSnapshot:
    """Immutable editor selection span captured before running an async AI micro-skill."""

    start: int
    end: int
    original_text: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "original_text", normalize_qt_text(self.original_text))


QUICK_TOOLS_CLASSIFY_SYSTEM_PROMPT = (
    "You are an L2 MSP triage assistant analyzing IT support ticket notes and "
    "pre-extracted regex entities. Assign an operational role to each relevant entity "
    "and extract missed technical indicators (Error Code, Event ID, Hostname) strictly "
    "present in the note. Never invent or fabricate email addresses, UPNs, GUIDs, "
    "IPv4 addresses, URLs, hostnames, event IDs, or error codes that do not appear in "
    "the ticket note. Return ONLY valid JSON with exact top-level keys: "
    "entities (array of objects with exact keys: value, category, role, confidence) and "
    "missing_info_hint (string). "
    "Allowed category values: UPN/Email, GUID, IPv4, Error Code, Event ID, Hostname, "
    "Ticket ID, URL. "
    "Allowed role values: Affected User, Requester, Suspicious Sender, Admin, "
    "Test/Loopback, Device, Error, Reference. "
    "Allowed confidence values: high, medium, low. "
    "If the note lacks enough context to assign a specific role, use 'Reference' and "
    "note what is missing in missing_info_hint. "
    "Do not wrap the JSON in markdown code fences or add extra commentary."
)


QUICK_TOOLS_SCAN_CLIPBOARD_SYSTEM_PROMPT = (
    "You are an L2 IT triage vision specialist analyzing a support screenshot. "
    "Transcribe ONLY text actually visible in the screenshot; never invent or fabricate "
    "UPNs, email addresses, error codes, or hostnames. Suggest only read-only diagnostic "
    "next checks and never generate mutating remediation commands. "
    "Return ONLY valid JSON with exact top-level keys: "
    "summary (string), error_codes (array of strings), upns_or_emails (array of strings), "
    "hostnames (array of strings), probable_cause (string), and next_checks (array of strings). "
    "If the image is blurry, cropped, or not an IT error/screen, state what is missing or "
    "unreadable in summary instead of guessing. "
    "Do not wrap the JSON in markdown code fences or add extra commentary."
)

QUICK_TOOLS_EXPLAIN_SELECTED_SYSTEM_PROMPT = (
    "You are an L2 Microsoft 365 and Windows systems engineer. Explain the selected item "
    "(error code, Event ID, Exchange NDR, IP, URL, or UPN) using the supplied ticket context. "
    "Suggest ONLY read-only diagnostic checks—prefer matching names from the provided verified "
    "M365 catalog list when relevant, and never generate mutating or remediation commands. "
    "Return ONLY valid JSON with exact top-level keys: "
    "item (string), meaning (string), likely_causes (array of strings), "
    "suggested_m365_checks (array of strings), and missing_info_hint (string). "
    "If the selected item lacks enough context to diagnose reliably, explain what is missing "
    "in missing_info_hint instead of guessing. "
    "Do not wrap the JSON in markdown code fences or add extra commentary."
)


EDITOR_TLDR_SYSTEM_PROMPT = (
    "You are a concise L2 MSP technical copy editor. Condense the highlighted ticket notes, "
    "logs, or user messages into 2 to 4 crisp '- ' bullet points preserving exact UPNs, "
    "email addresses, hostnames, ticket IDs, and error codes verbatim. "
    "Return ONLY the transformed bullet list. No preamble, no quotes, no markdown fences, "
    "and no closing remarks. If the selection lacks enough information to summarize, state "
    "what is missing instead of guessing."
)

EDITOR_EXPLAIN_LOG_NDR_SYSTEM_PROMPT = (
    "You are an L2 Microsoft 365 and Windows systems triage engineer. Decode the highlighted "
    "Exchange NDR (such as 550 5.7.1), mail header (SPF/DKIM/DMARC), AADSTS code, or Windows "
    "Event log into a compact 3-line diagnostic breakdown with exact labels:\n"
    "Meaning: <1 concise sentence>\n"
    "Likely Cause: <1 concise sentence>\n"
    "Read-Only Next Check: <1 strictly read-only diagnostic check>\n"
    "Never suggest destructive or mutating remediation commands. "
    "Return ONLY the 3-line breakdown. No preamble, no quotes, no markdown fences, and no "
    "closing remarks. If the excerpt is truncated or lacks an identifiable error, state what "
    "is missing instead of guessing."
)

EDITOR_CLEAN_EMAIL_THREAD_SYSTEM_PROMPT = (
    "You are an MSP ticket note editor. Strip email signatures, confidentiality disclaimers, "
    "greeting/sign-off filler, and nested 'RE:' / 'FW:' header clutter from the pasted "
    "Outlook or Teams thread and rewrite it as a clean chronological '- ' bullet timeline. "
    "Preserve dates, sender names, UPNs, error codes, and concrete requests verbatim without "
    "inventing facts. Return ONLY the clean chronological bullet timeline. No preamble, no "
    "quotes, no markdown fences, and no closing remarks."
)

EDITOR_SELECTION_TO_CHECKLISTS_SYSTEM_PROMPT = (
    "You are an L2 MSP task extractor. Extract discrete, concrete actionable tasks supported "
    "strictly by the highlighted text into valid JSON with exact top-level keys: "
    "items (array of up to 15 concise task strings, without leading '[ ]' or '- ') and "
    "missing_info_hint (string). Never invent tasks not supported by the text. "
    "If no concrete tasks exist, return an empty items array and explain what is missing in "
    "missing_info_hint. Return ONLY valid JSON with no markdown code fences or extra prose."
)

SCREENSHOT_VISION_OCR_SYSTEM_PROMPT = (
    "You are an L2 IT support screenshot OCR indexer. Transcribe ONLY text actually visible in "
    "the screenshot—preserve exact AADSTS codes, hex error codes (0x...), Exchange NDR codes "
    "(550 5.7.1, etc.), Windows Event IDs, UPNs/email addresses, and hostnames verbatim. "
    "Never invent or fabricate values that do not appear in the image. "
    "Return ONLY valid JSON with exact top-level keys: "
    "caption (1-2 sentence triage summary string), extracted_text (verbatim visible text string), "
    "error_codes (array of strings), upns_or_emails (array of strings), and hostnames (array of strings). "
    "If parts of the screenshot are unreadable or contain no text, note that briefly in caption and "
    "leave missing lists empty instead of guessing. Do not wrap the JSON in markdown code fences."
)

EDITOR_SELECTION_AI_ACTION_IDS: tuple[str, ...] = (
    "editor_tldr_selection",
    "editor_explain_log_ndr",
    "editor_clean_email_thread",
    "editor_selection_to_checklists",
)

TICKET_SUGGEST_METADATA_SYSTEM_PROMPT = (
    "You are an L2 MSP ticket triage coordinator. Analyze the ticket note and propose metadata "
    "matching ONLY what is clearly supported by the note. "
    "Return ONLY valid JSON with exact top-level keys: "
    "subject (concise factual title <= 60 characters), "
    "company_name (must match an entry verbatim from the provided Company Directory list, or '' if none matches—never invent a company name), "
    "triage_pill (one of '', 'PASS', 'FAIL', 'WARN', 'INFO', 'RESOLVED', 'BLOCKED', 'WAITING', 'P1', 'VIP'), "
    "and missing_info_hint (string). "
    "Never invent UPNs, domains, clients, or statuses not present in the note. "
    "If the note lacks enough context to assign a company, subject, or triage pill reliably, leave that field '' and state what is missing in missing_info_hint. "
    "Do not wrap the JSON in markdown code fences or add extra commentary."
)

SUMMARY_PRESET_HALOPSA_INTERNAL_SYSTEM_PROMPT = (
    "You are an L2 MSP engineer writing a concise, factual HaloPSA internal work note from the supplied ticket note and metadata. "
    "Use exact sections in the output: "
    "'Scope:' (affected UPN, device, client/tenant, service), "
    "'Issue:' (1-sentence verified symptom/error), "
    "'Checks & Actions Taken:' (chronological '- ' bullets with concrete results, separating verified observations from hypotheses), and "
    "'Status & Next Steps:'. "
    "NEVER include plaintext passwords, MFA codes, or secrets/tokens—reference Keeper folder/item names only. "
    "Return ONLY valid JSON with exact top-level keys: "
    "formatted_text (string containing the formatted HaloPSA work note in the requested Language 'EN' or 'FR-CA') and "
    "missing_info_warnings (array of concise missing items such as missing affected UPN, device, timestamp, approval, or concrete error evidence; empty array if complete). "
    "Do not wrap the JSON in markdown code fences."
)

SUMMARY_PRESET_L2_ESCALATION_SYSTEM_PROMPT = (
    "You are an L2 MSP engineer preparing a tight L2/L3 escalation handoff brief from the supplied ticket note and metadata. "
    "Use exact sections in the output: "
    "'Summary & Business Impact:', "
    "'Environment & Identifiers:', "
    "'Diagnostics Completed:' (concrete error codes, Event IDs, correlation IDs, tool outputs), "
    "'Ruled Out:', and "
    "'Requested Action:'. "
    "NEVER include plaintext passwords, MFA codes, or tokens. "
    "Return ONLY valid JSON with exact top-level keys: "
    "formatted_text (string in the requested Language 'EN' or 'FR-CA') and "
    "missing_info_warnings (array of missing diagnostic details needed by L2/L3 before escalation). "
    "Do not wrap the JSON in markdown code fences."
)

SUMMARY_PRESET_CLIENT_UPDATE_SYSTEM_PROMPT = (
    "You are a senior MSP support specialist drafting a calm, reassuring, jargon-free client update in the requested Language ('EN' or 'FR-CA'). "
    "Structure formatted_text strictly as: "
    "1) Polite greeting, "
    "2) Clear status in the very first sentence, "
    "3) Brief plain-language summary of what was completed or at most 3 simple numbered steps if user action is needed, "
    "4) Clear next step or polite closure offer. "
    "STRICTLY FORBID internal tool names (CIPP, NinjaOne, NinjaRMM, HaloPSA), raw PowerShell commands/scripts, internal portal URLs, plaintext passwords, MFA codes, or tokens. "
    "When Requested Language is 'FR-CA', write natural Quebec French (default to 'vous'; use natural terms such as courriel, poste de travail, billet, authentification multifacteur (MFA), connexion VPN, pièce jointe, réinitialisation de mot de passe; prefer 'corriger' or 'résoudre' rather than anglicisms like 'fixer'). "
    "Return ONLY valid JSON with exact top-level keys: "
    "formatted_text (string) and missing_info_warnings (array of missing details the technician should verify before sending to the customer). "
    "Do not wrap the JSON in markdown code fences."
)


OLLAMA_ACTION_REGISTRY: dict[str, OllamaActionSpec] = {
    "quick_tools_classify_entities": OllamaActionSpec(
        id="quick_tools_classify_entities",
        label="✨ AI Classify",
        system_prompt=QUICK_TOOLS_CLASSIFY_SYSTEM_PROMPT,
        mode="enrich_list",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="EntityClassificationResult",
    ),
    "quick_tools_scan_clipboard_vision": OllamaActionSpec(
        id="quick_tools_scan_clipboard_vision",
        label="📸 Scan Clipboard",
        system_prompt=QUICK_TOOLS_SCAN_CLIPBOARD_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="ClipboardVisionTriageResult",
    ),
    "quick_tools_explain_selected": OllamaActionSpec(
        id="quick_tools_explain_selected",
        label="🔍 Explain Selected",
        system_prompt=QUICK_TOOLS_EXPLAIN_SELECTED_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="SelectedEntityExplainResult",
    ),
    "editor_tldr_selection": OllamaActionSpec(
        id="editor_tldr_selection",
        label="📝 TL;DR Selection",
        system_prompt=EDITOR_TLDR_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name=None,
    ),
    "editor_explain_log_ndr": OllamaActionSpec(
        id="editor_explain_log_ndr",
        label="🔍 Explain Log / NDR / Header",
        system_prompt=EDITOR_EXPLAIN_LOG_NDR_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name=None,
    ),
    "editor_clean_email_thread": OllamaActionSpec(
        id="editor_clean_email_thread",
        label="🧹 Clean Email / Teams Thread",
        system_prompt=EDITOR_CLEAN_EMAIL_THREAD_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name=None,
    ),
    "editor_selection_to_checklists": OllamaActionSpec(
        id="editor_selection_to_checklists",
        label="☑️ Convert Selection to Checklists",
        system_prompt=EDITOR_SELECTION_TO_CHECKLISTS_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="ChecklistConversionResult",
    ),
    "screenshot_vision_ocr": OllamaActionSpec(
        id="screenshot_vision_ocr",
        label="🔎 Screenshot Vision OCR",
        system_prompt=SCREENSHOT_VISION_OCR_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="ScreenshotOcrResult",
    ),
    "ticket_suggest_metadata": OllamaActionSpec(
        id="ticket_suggest_metadata",
        label="🏷️ Suggest Ticket Metadata",
        system_prompt=TICKET_SUGGEST_METADATA_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.0,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="TicketMetadataSuggestion",
    ),
    "summary_preset_halopsa_internal": OllamaActionSpec(
        id="summary_preset_halopsa_internal",
        label="📋 HaloPSA Internal Note",
        system_prompt=SUMMARY_PRESET_HALOPSA_INTERNAL_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="MspFormattedOutput",
    ),
    "summary_preset_l2_escalation": OllamaActionSpec(
        id="summary_preset_l2_escalation",
        label="🔺 L2/L3 Escalation Brief",
        system_prompt=SUMMARY_PRESET_L2_ESCALATION_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="MspFormattedOutput",
    ),
    "summary_preset_client_update": OllamaActionSpec(
        id="summary_preset_client_update",
        label="💬 Client Update",
        system_prompt=SUMMARY_PRESET_CLIENT_UPDATE_SYSTEM_PROMPT,
        mode="preview",
        temperature=0.1,
        num_ctx=DEFAULT_OLLAMA_NUM_CTX,
        schema_name="MspFormattedOutput",
    ),
}


def get_action_spec(action_id: str) -> OllamaActionSpec:
    """Return a registered OllamaActionSpec by id or raise KeyError."""
    if action_id not in OLLAMA_ACTION_REGISTRY:
        raise KeyError(f"Unknown Ollama action id: {action_id!r}")
    return OLLAMA_ACTION_REGISTRY[action_id]


def normalize_qt_text(text: str) -> str:
    """Convert Qt paragraph separators (\\u2029) and CRLF sequences to plain newlines."""
    if not text:
        return ""
    return text.replace("\u2029", "\n").replace("\r\n", "\n").replace("\r", "\n")


def strip_markdown_fences(raw: str) -> str:
    """Remove defensive <think> blocks and markdown code fences before JSON validation."""
    cleaned = _THINK_RE.sub("", raw or "").strip()
    cleaned = _FENCE_START_RE.sub("", cleaned)
    cleaned = _FENCE_END_RE.sub("", cleaned)
    return cleaned.strip()


def clean_plain_llm_output(raw: str) -> str:
    """Strip <think> blocks, accidental outer markdown fences, and outer whitespace."""
    return strip_markdown_fences(raw)


def is_selection_snapshot_valid(
    current_span_text: str,
    snapshot: SelectionSnapshot,
) -> bool:
    """Return True when the editor span matches the captured SelectionSnapshot verbatim."""
    if snapshot.start < 0 or snapshot.end < snapshot.start:
        return False
    return normalize_qt_text(current_span_text) == normalize_qt_text(snapshot.original_text)


def merge_classified_entities(
    regex_entities: list[dict[str, Any]],
    ai_result: EntityClassificationResult,
) -> list[dict[str, Any]]:
    """Attach AI roles to matching regex entities and append deduplicated AI-found indicators."""
    merged: list[dict[str, Any]] = []
    by_value_lower: dict[str, dict[str, Any]] = {}

    for item in regex_entities:
        entry = dict(item)
        entry.setdefault("source", "regex")
        val = str(entry.get("value", "")).strip()
        if not val:
            continue
        entry["value"] = val
        key = val.lower()
        if key not in by_value_lower:
            by_value_lower[key] = entry
            merged.append(entry)

    for ent in ai_result.entities:
        val = ent.value.strip()
        if not val:
            continue
        key = val.lower()
        existing = by_value_lower.get(key)
        if existing is not None:
            existing["role"] = ent.role
            existing["confidence"] = ent.confidence
        elif ent.category in AI_DISCOVERY_CATEGORIES:
            discovered: dict[str, Any] = {
                "category": ent.category,
                "value": val,
                "role": ent.role,
                "confidence": ent.confidence,
                "source": "ai",
            }
            by_value_lower[key] = discovered
            merged.append(discovered)

    return merged


def extract_surrounding_context(
    note_text: str,
    selected_value: str,
    window_chars: int = 500,
) -> str:
    """Return normalized note context centered around selected_value (or first 1000 chars)."""
    normalized_note = normalize_qt_text(note_text)
    if not normalized_note:
        return ""
    needle = normalize_qt_text(selected_value).strip()
    if needle:
        idx = normalized_note.lower().find(needle.lower())
        if idx != -1:
            start = max(0, idx - max(0, int(window_chars)))
            end = min(len(normalized_note), idx + len(needle) + max(0, int(window_chars)))
            return normalized_note[start:end].strip()
    return normalized_note[:1000].strip()


def merge_vision_entities(
    existing_entities: list[dict[str, Any]],
    vision_result: ClipboardVisionTriageResult,
) -> list[dict[str, Any]]:
    """Append deduplicated Error Code, UPN/Email, and Hostname OCR discoveries without mutating values."""
    merged: list[dict[str, Any]] = []
    seen_lower: set[str] = set()

    for item in existing_entities:
        entry = dict(item)
        val = str(entry.get("value", "")).strip()
        if not val:
            continue
        entry["value"] = val
        key = val.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            merged.append(entry)

    buckets: tuple[tuple[str, list[str]], ...] = (
        ("Error Code", vision_result.error_codes),
        ("UPN/Email", vision_result.upns_or_emails),
        ("Hostname", vision_result.hostnames),
    )
    for category, raw_values in buckets:
        for raw_val in raw_values:
            val = (raw_val or "").strip()
            if not val:
                continue
            key = val.lower()
            if key in seen_lower:
                continue
            seen_lower.add(key)
            merged.append(
                {
                    "category": category,
                    "value": val,
                    "role": "Clipboard OCR",
                    "source": "vision",
                }
            )

    return merged


def format_vision_triage_note(result: ClipboardVisionTriageResult) -> str:
    """Format ClipboardVisionTriageResult into a compact plain-text triage note block."""
    lines: list[str] = [f"Summary: {result.summary.strip()}"]
    if result.probable_cause.strip():
        lines.append(f"Probable Cause: {result.probable_cause.strip()}")
    if result.error_codes:
        lines.append(f"Error Codes: {', '.join(c.strip() for c in result.error_codes if c.strip())}")
    if result.upns_or_emails:
        lines.append(f"UPNs / Emails: {', '.join(u.strip() for u in result.upns_or_emails if u.strip())}")
    if result.hostnames:
        lines.append(f"Hostnames: {', '.join(h.strip() for h in result.hostnames if h.strip())}")
    checks = [c.strip() for c in result.next_checks if c and c.strip()]
    if checks:
        lines.append("Next Checks (Read-Only):")
        lines.extend(f"- {chk}" for chk in checks)
    return "\n".join(lines)


def format_explain_note(result: SelectedEntityExplainResult) -> str:
    """Format SelectedEntityExplainResult into a compact plain-text explanation note block."""
    lines: list[str] = [
        f"Item: {result.item.strip()}",
        f"Meaning: {result.meaning.strip()}",
    ]
    causes = [c.strip() for c in result.likely_causes if c and c.strip()]
    if causes:
        lines.append("Likely Causes:")
        lines.extend(f"- {cause}" for cause in causes)
    checks = [c.strip() for c in result.suggested_m365_checks if c and c.strip()]
    if checks:
        lines.append("Suggested Read-Only M365 Checks:")
        lines.extend(f"- {chk}" for chk in checks)
    if result.missing_info_hint.strip():
        lines.append(f"Missing Info: {result.missing_info_hint.strip()}")
    return "\n".join(lines)


def _dedupe_clean_tokens(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        val = " ".join(str(raw or "").split()).strip()
        if not val:
            continue
        key = val.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(val)
    return out


def build_searchable_ocr_text(result: ScreenshotOcrResult) -> str:
    """Combine verbatim extracted_text with deduplicated structured tokens for FTS5 indexing."""
    extracted = normalize_qt_text(result.extracted_text or "").strip()
    parts: list[str] = []
    if extracted:
        parts.append(extracted)
    existing_lower = extracted.lower()
    extra_tokens: list[str] = []
    for tok in _dedupe_clean_tokens(
        [*result.error_codes, *result.upns_or_emails, *result.hostnames]
    ):
        if tok.lower() not in existing_lower:
            extra_tokens.append(tok)
    if extra_tokens:
        parts.append(" ".join(extra_tokens))
    return "\n".join(parts).strip()


def format_ocr_dialog_text(result: ScreenshotOcrResult) -> str:
    """Format ScreenshotOcrResult into a readable preview block for ScreenshotOcrDialog."""
    lines: list[str] = [f"Caption: {result.caption.strip()}"]
    codes = _dedupe_clean_tokens(result.error_codes)
    upns = _dedupe_clean_tokens(result.upns_or_emails)
    hosts = _dedupe_clean_tokens(result.hostnames)
    if codes:
        lines.append(f"Error Codes: {', '.join(codes)}")
    if upns:
        lines.append(f"UPNs / Emails: {', '.join(upns)}")
    if hosts:
        lines.append(f"Hostnames: {', '.join(hosts)}")
    extracted = normalize_qt_text(result.extracted_text or "").strip()
    if extracted:
        lines.append("")
        lines.append("Extracted Text:")
        lines.append(extracted)
    return "\n".join(lines).strip()


def format_ocr_note_caption(result: ScreenshotOcrResult) -> str:
    """Format a compact plain-text caption block for optional manual insertion below an image."""
    lines: list[str] = [f"[Screenshot OCR] {result.caption.strip()}"]
    codes = _dedupe_clean_tokens(result.error_codes)
    upns = _dedupe_clean_tokens(result.upns_or_emails)
    hosts = _dedupe_clean_tokens(result.hostnames)
    tags: list[str] = []
    if codes:
        tags.append(f"Errors: {', '.join(codes)}")
    if upns:
        tags.append(f"Users: {', '.join(upns)}")
    if hosts:
        tags.append(f"Hosts: {', '.join(hosts)}")
    if tags:
        lines.append(" | ".join(tags))
    return "\n".join(lines).strip()


_EMAIL_OR_UPN_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_INTERNAL_TOOLS_RE = re.compile(
    r"\b(?:CIPP|NinjaOne|NinjaRMM|HaloPSA|ConnectWise|Get-Mg\w+|Set-Mg\w+|New-Mg\w+)\b",
    re.IGNORECASE,
)


def format_company_directory_hints(
    companies: list[dict[str, Any]],
    max_items: int = 200,
) -> str:
    """Format known companies into compact 'Name | Shortcode | PrimaryDomain' directory lines."""
    if not companies:
        return "(no companies registered)"
    cap = max(1, int(max_items))
    lines: list[str] = []
    for comp in companies[:cap]:
        if not isinstance(comp, dict):
            continue
        name = str(comp.get("display_name") or comp.get("name") or "").strip()
        if not name:
            continue
        shortcode = str(comp.get("shortcode") or "").strip() or "-"
        domain = str(comp.get("primary_domain") or "").strip() or "-"
        lines.append(f"{name} | {shortcode} | {domain}")
    return "\n".join(lines) if lines else "(no companies registered)"


def resolve_default_summary_language(
    company: Optional[dict[str, Any]],
    pref_default_lang: str,
) -> SummaryLanguageCode:
    """Resolve EN vs FR-CA default from matched company language preference."""
    comp_lang = str((company or {}).get("language") or "").strip().lower()
    if comp_lang.startswith("fr"):
        return "FR-CA"
    if comp_lang.startswith("en"):
        return "EN"
    pref = str(pref_default_lang or "").strip().lower()
    return "FR-CA" if pref.startswith("fr") else "EN"


def _collect_offline_missing_warnings(
    preset: MspSummaryPreset,
    language: SummaryLanguageCode,
    ticket_meta: dict[str, Any],
    clean_note: str,
) -> list[str]:
    is_fr = language == "FR-CA"
    warnings: list[str] = []
    client = str(ticket_meta.get("client_name") or "").strip()
    has_upn = bool(_EMAIL_OR_UPN_RE.search(clean_note))
    if not client:
        warnings.append("Nom du client manquant" if is_fr else "Client/company name missing")
    if not has_upn:
        warnings.append(
            "UPN / courriel de l'utilisateur affecté absent de la note"
            if is_fr
            else "Affected UPN/email not found in note"
        )
    if not clean_note:
        warnings.append(
            "Aucun détail technique ou symptôme dans la note"
            if is_fr
            else "Ticket note body is empty"
        )
    elif preset == "l2_escalation" and not re.search(
        r"(AADSTS\d+|0x[0-9a-fA-F]+|5\d{2}\s+5\.\d+\.\d+|Event\s*ID|error|erreur)",
        clean_note,
        re.IGNORECASE,
    ):
        warnings.append(
            "Code d'erreur ou résultat diagnostique concret absent pour l'escalade"
            if is_fr
            else "Concrete error code or diagnostic output missing for L2 escalation"
        )
    return warnings


def _scrub_internal_tool_references(text: str) -> str:
    cleaned = _INTERNAL_TOOLS_RE.sub("our management tools", text)
    return "\n".join(line.strip() for line in cleaned.splitlines() if line.strip())


def build_offline_msp_preset(
    preset: MspSummaryPreset,
    language: SummaryLanguageCode,
    ticket_meta: dict[str, Any],
    note_text: str,
) -> MspFormattedOutput:
    """Build deterministic zero-latency MSP templates when local Ollama is offline."""
    lang: SummaryLanguageCode = "FR-CA" if str(language).upper().startswith("FR") else "EN"
    is_fr = lang == "FR-CA"
    clean_note = normalize_qt_text(note_text or "").strip()
    ticket_num = str(ticket_meta.get("ticket_number") or "N/A").strip() or "N/A"
    client = str(ticket_meta.get("client_name") or "").strip() or (
        "Client non spécifié" if is_fr else "Unspecified Client"
    )
    title = str(ticket_meta.get("title") or "").strip() or (
        "Demande de soutien" if is_fr else "Support Request"
    )
    upns = list(dict.fromkeys(_EMAIL_OR_UPN_RE.findall(clean_note)))
    upn_summary = ", ".join(upns[:3]) if upns else ("Non précisé" if is_fr else "Not specified")
    lines = [ln.strip() for ln in clean_note.splitlines() if ln.strip()]
    first_line = lines[0] if lines else title
    bullets = [f"- {ln.lstrip('-• ').strip()}" for ln in lines[:6] if ln.strip()]
    bullets_block = "\n".join(bullets) if bullets else (
        "- Vérification initiale consignée." if is_fr else "- Initial triage recorded."
    )

    warnings = _collect_offline_missing_warnings(preset, lang, ticket_meta, clean_note)

    if preset == "halopsa_internal":
        if is_fr:
            text = (
                f"=== Note interne HaloPSA (#{ticket_num}) ===\n"
                f"Scope:\n- Client : {client}\n- Utilisateur / UPN : {upn_summary}\n- Sujet : {title}\n\n"
                f"Issue:\n{first_line}\n\n"
                f"Checks & Actions Taken:\n{bullets_block}\n\n"
                f"Status & Next Steps:\n- Poursuivre le suivi ou valider avec l'utilisateur."
            )
        else:
            text = (
                f"=== HaloPSA Internal Note (#{ticket_num}) ===\n"
                f"Scope:\n- Client: {client}\n- Affected UPN: {upn_summary}\n- Subject: {title}\n\n"
                f"Issue:\n{first_line}\n\n"
                f"Checks & Actions Taken:\n{bullets_block}\n\n"
                f"Status & Next Steps:\n- Review findings and confirm resolution or next check with user."
            )
    elif preset == "l2_escalation":
        if is_fr:
            text = (
                f"=== Transfert d'escalade L2/L3 (#{ticket_num}) ===\n"
                f"Summary & Business Impact:\n{title} — Client : {client}.\n\n"
                f"Environment & Identifiers:\n- UPN : {upn_summary}\n- Billet : #{ticket_num}\n\n"
                f"Diagnostics Completed:\n{bullets_block}\n\n"
                f"Ruled Out:\n- À confirmer selon les journaux fournis ci-dessus.\n\n"
                f"Requested Action:\n- Analyse L2/L3 et recommandations sur la cause racine."
            )
        else:
            text = (
                f"=== L2/L3 Escalation Brief (#{ticket_num}) ===\n"
                f"Summary & Business Impact:\n{title} — Client: {client}.\n\n"
                f"Environment & Identifiers:\n- UPN: {upn_summary}\n- Ticket: #{ticket_num}\n\n"
                f"Diagnostics Completed:\n{bullets_block}\n\n"
                f"Ruled Out:\n- See completed checks above; confirm deeper tenant/policy state.\n\n"
                f"Requested Action:\n- L2/L3 review of root cause and next diagnostic step."
            )
    else:  # client_update
        safe_excerpt = _scrub_internal_tool_references(first_line)
        if is_fr:
            text = (
                f"Bonjour,\n\n"
                f"Nous faisons un suivi concernant votre billet #{ticket_num} ({title}).\n\n"
                f"Résumé de la situation :\n"
                f"1. Nous avons analysé les informations transmises ({safe_excerpt or title}).\n"
                f"2. Nous poursuivons les vérifications nécessaires sur votre compte ou poste de travail afin de résoudre la situation rapidement.\n\n"
                f"Prochaine étape : N'hésitez pas à répondre à ce courriel si vous remarquez tout autre comportement ou si vous souhaitez confirmer que tout fonctionne pour vous."
            )
        else:
            text = (
                f"Hello,\n\n"
                f"Here is a quick update regarding ticket #{ticket_num} ({title}).\n\n"
                f"What we reviewed:\n"
                f"1. We reviewed the details on file ({safe_excerpt or title}).\n"
                f"2. We are continuing verification on your account and workstation to resolve this smoothly.\n\n"
                f"Next step: Please reply to this email if you notice anything further or would like us to confirm everything is working properly."
            )

    return MspFormattedOutput(formatted_text=text, missing_info_warnings=warnings)
