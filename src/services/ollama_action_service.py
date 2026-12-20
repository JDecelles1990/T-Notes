"""Headless service executing registered OllamaActionSpec prompts via native Ollama."""

from __future__ import annotations

import base64
import io
import json
from typing import Any, Callable, Optional, TypeVar
import urllib.error
import urllib.request

from PIL import Image
from pydantic import BaseModel, ValidationError

from src.core.ollama_actions import (
    DEFAULT_OLLAMA_CHAT_MODEL,
    ChecklistConversionResult,
    ClipboardVisionTriageResult,
    EntityClassificationResult,
    MspFormattedOutput,
    MspSummaryPreset,
    ScreenshotOcrResult,
    SelectedEntityExplainResult,
    SummaryLanguageCode,
    TicketMetadataSuggestion,
    build_offline_msp_preset,
    clean_plain_llm_output,
    extract_surrounding_context,
    format_company_directory_hints,
    get_action_spec,
    normalize_qt_text,
    strip_markdown_fences,
)
from src.services.ollama_client import (
    OllamaClient,
    OllamaClientError,
    normalize_ollama_base_url,
    open_ollama_request,
)

TModel = TypeVar("TModel", bound=BaseModel)

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
MAX_CLASSIFY_NOTE_CHARS = 16000
_CACHED_M365_HINTS: Optional[list[str]] = None


def load_verified_m365_catalog_hints(
    catalog_service: Any = None,
    *,
    max_items: int = 30,
) -> list[str]:
    """Return compact read-only M365 operation hints ('script_id: title') without touching scripts."""
    global _CACHED_M365_HINTS

    def _extract_from_catalog(cat_svc: Any) -> list[str]:
        if cat_svc is None:
            return []
        ops_map = getattr(cat_svc, "_operations", None)
        hints: list[str] = []
        seen: set[str] = set()
        if isinstance(ops_map, dict) and ops_map:
            for op in sorted(ops_map.values(), key=lambda o: str(getattr(o, "id", ""))):
                if getattr(op, "risk", "") != "read_only":
                    continue
                op_id = str(getattr(op, "id", "")).strip()
                title = str(getattr(op, "title", "")).strip()
                if op_id and title and op_id not in seen:
                    seen.add(op_id)
                    hints.append(f"{op_id}: {title}")
                    if len(hints) >= max_items:
                        break
        elif hasattr(cat_svc, "categories") and hasattr(cat_svc, "operations"):
            for cat in getattr(cat_svc, "categories", ()):
                if getattr(cat, "kind", "") != "operations":
                    continue
                for op in cat_svc.operations(cat.id, "", "read_only", "current"):
                    op_id = str(getattr(op, "id", "")).strip()
                    title = str(getattr(op, "title", "")).strip()
                    if op_id and title and op_id not in seen:
                        seen.add(op_id)
                        hints.append(f"{op_id}: {title}")
                        if len(hints) >= max_items:
                            return hints
        return hints

    direct = _extract_from_catalog(catalog_service)
    if direct:
        return direct[:max_items]
    if _CACHED_M365_HINTS is not None:
        return list(_CACHED_M365_HINTS[:max_items])

    try:
        from src.services.m365_execution_service import (
            build_live_pilot_catalog_service,
            build_synthetic_catalog_service,
        )

        loaded = _extract_from_catalog(build_live_pilot_catalog_service())
        if not loaded:
            loaded = _extract_from_catalog(build_synthetic_catalog_service())
        _CACHED_M365_HINTS = loaded
        return list(loaded[:max_items])
    except Exception:
        return []


def check_action_runtime(
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 2.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
) -> tuple[bool, str]:
    """Probe native GET /api/tags with loopback proxy bypass and bounded timeout."""
    normalized_url = normalize_ollama_base_url(base_url)
    model_name = (model or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
    req = urllib.request.Request(f"{normalized_url}/api/tags", method="GET")
    try:
        ctx = (
            transport(req, timeout_s)
            if transport is not None
            else open_ollama_request(req, timeout=timeout_s)
        )
        with ctx as resp:
            if getattr(resp, "status", 200) == 200:
                return True, f"Ollama Ready ({model_name})"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        pass
    return False, "Ollama Offline — Instant regex active"


def run_structured_action(
    action_id: str,
    user_payload: str,
    schema_cls: type[TModel],
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    *,
    images: Optional[list[str]] = None,
    timeout_s: float = 45.0,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> TModel:
    """Execute a registered OllamaActionSpec against /api/chat and validate JSON output."""
    spec = get_action_spec(action_id)
    model_name = (model or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
    normalized_url = normalize_ollama_base_url(
        client.base_url if client is not None else base_url
    )
    active_client = (
        client
        if client is not None
        else OllamaClient(
            base_url=normalized_url,
            model=model_name,
            transport=transport,
        )
    )

    try:
        raw = active_client.chat(
            spec.system_prompt,
            user_payload,
            images=images,
            model=model_name,
            json_schema=schema_cls.model_json_schema(),
            num_ctx=spec.num_ctx,
            temperature=spec.temperature,
            timeout=timeout_s,
        )
        cleaned = strip_markdown_fences(raw)
        return schema_cls.model_validate_json(cleaned)
    except OllamaClientError:
        raise
    except urllib.error.HTTPError as exc:
        raise OllamaClientError(
            f"Ollama HTTP {exc.code} for '{spec.label}'."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OllamaClientError(
            f"Local Ollama unreachable at {active_client.base_url} ({exc})."
        ) from exc
    except (ValidationError, json.JSONDecodeError, ValueError) as exc:
        raise OllamaClientError(
            f"Invalid JSON structure returned for '{spec.label}': {exc}"
        ) from exc


def classify_note_entities(
    note_text: str,
    regex_entities: list[dict[str, Any]],
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    *,
    timeout_s: float = 45.0,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> EntityClassificationResult:
    """Classify pre-extracted regex entities and discover missing indicators via Ollama."""
    normalized = normalize_qt_text(note_text).strip()
    if not normalized and not regex_entities:
        return EntityClassificationResult(
            entities=[],
            missing_info_hint="Ticket note is empty.",
        )

    capped = normalized[:MAX_CLASSIFY_NOTE_CHARS]
    entities_json = json.dumps(regex_entities, ensure_ascii=False)
    user_payload = (
        f"Pre-extracted regex entities:\n{entities_json}\n\n"
        f"Ticket note:\n{capped}"
    )
    return run_structured_action(
        "quick_tools_classify_entities",
        user_payload,
        EntityClassificationResult,
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )


def scan_clipboard_image(
    image_bytes: bytes,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 45.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> ClipboardVisionTriageResult:
    """Analyze clipboard screenshot bytes via multimodal Ollama vision OCR."""
    if not image_bytes:
        raise ValueError("Clipboard image bytes must not be empty.")
    b64_image = base64.b64encode(image_bytes).decode("ascii")
    return run_structured_action(
        "quick_tools_scan_clipboard_vision",
        "Extract visible IT errors, UPNs/emails, hostnames, probable cause, and read-only next checks from this screenshot.",
        ClipboardVisionTriageResult,
        base_url=base_url,
        model=model,
        images=[b64_image],
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )


def explain_selected_entity(
    selected_value: str,
    note_text: str,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    m365_catalog_hints: Optional[list[str]] = None,
    timeout_s: float = 30.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> SelectedEntityExplainResult:
    """Explain an extracted entity or error code using surrounding ticket context and read-only M365 hints."""
    item = normalize_qt_text(selected_value).strip()
    if not item:
        raise OllamaClientError("Select an entity or indicator to explain.")
    context = extract_surrounding_context(note_text, item, window_chars=500)
    parts = [
        f"Selected item: {item}",
        f"Surrounding note context:\n{context}" if context else "Surrounding note context: (none)",
    ]
    clean_hints = [str(h).strip() for h in (m365_catalog_hints or []) if str(h).strip()]
    if clean_hints:
        hints_block = "\n".join(f"- {h}" for h in clean_hints[:30])
        parts.append(f"Verified read-only M365 diagnostic checks:\n{hints_block}")
    user_payload = "\n\n".join(parts)
    return run_structured_action(
        "quick_tools_explain_selected",
        user_payload,
        SelectedEntityExplainResult,
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )


def run_text_action(
    action_id: str,
    selected_text: str,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 35.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> str:
    """Execute a registered plain-text OllamaActionSpec on normalized selected_text."""
    spec = get_action_spec(action_id)
    cleaned_input = normalize_qt_text(selected_text).strip()
    if not cleaned_input:
        raise ValueError("Selected text must not be empty.")

    model_name = (model or DEFAULT_OLLAMA_CHAT_MODEL).strip() or DEFAULT_OLLAMA_CHAT_MODEL
    normalized_url = normalize_ollama_base_url(
        client.base_url if client is not None else base_url
    )
    active_client = (
        client
        if client is not None
        else OllamaClient(
            base_url=normalized_url,
            model=model_name,
            transport=transport,
        )
    )

    try:
        raw = active_client.chat(
            spec.system_prompt,
            cleaned_input,
            model=model_name,
            num_ctx=spec.num_ctx,
            temperature=spec.temperature,
            timeout=timeout_s,
        )
        cleaned = clean_plain_llm_output(raw)
        if not cleaned:
            raise OllamaClientError(
                f"Local Ollama returned an empty response for '{spec.label}'."
            )
        return cleaned
    except OllamaClientError:
        raise
    except urllib.error.HTTPError as exc:
        raise OllamaClientError(
            f"Ollama HTTP {exc.code} for '{spec.label}'."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OllamaClientError(
            f"Local Ollama unreachable at {active_client.base_url} ({exc})."
        ) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise OllamaClientError(
            f"Local Ollama returned an invalid response for '{spec.label}': {exc}"
        ) from exc


def convert_selection_to_checklists(
    selected_text: str,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 35.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> ChecklistConversionResult:
    """Extract discrete actionable checklist items from highlighted text via strict JSON schema."""
    cleaned_input = normalize_qt_text(selected_text).strip()
    if not cleaned_input:
        raise ValueError("Selected text must not be empty.")

    return run_structured_action(
        "editor_selection_to_checklists",
        cleaned_input,
        ChecklistConversionResult,
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )


def downscale_image_bytes_for_vision(
    image_bytes: bytes,
    *,
    max_edge: int = 1600,
) -> bytes:
    """In-memory Pillow downscaling so longest edge <= max_edge without touching stored DB JPEG."""
    if not image_bytes:
        raise ValueError("Screenshot image bytes must not be empty.")
    cap = max(64, int(max_edge))
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            w, h = img.size
            if max(w, h) <= cap:
                return image_bytes
            scale = cap / float(max(w, h))
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            if resized.mode != "RGB":
                resized = resized.convert("RGB")
            buf = io.BytesIO()
            resized.save(buf, format="JPEG", quality=85, optimize=True)
            return buf.getvalue()
    except Exception:
        # Non-image test payloads or unreadable containers pass through untouched.
        return image_bytes


def extract_screenshot_ocr(
    image_bytes: bytes,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 45.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> ScreenshotOcrResult:
    """Extract searchable caption, verbatim text, and indicators from screenshot bytes via Ollama Vision."""
    if not image_bytes:
        raise ValueError("Screenshot image bytes must not be empty.")
    prepared_bytes = downscale_image_bytes_for_vision(image_bytes, max_edge=1600)
    b64_image = base64.b64encode(prepared_bytes).decode("ascii")
    return run_structured_action(
        "screenshot_vision_ocr",
        (
            "Transcribe all visible text, error codes, UPNs/emails, and hostnames in this "
            "support screenshot and summarize it in 1-2 sentences."
        ),
        ScreenshotOcrResult,
        base_url=base_url,
        model=model,
        images=[b64_image],
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )


def _match_canonical_company_name(
    candidate: str,
    companies: list[dict[str, Any]],
) -> str:
    """Resolve an AI-returned company label to canonical CompanyService display_name or ''."""
    cleaned = " ".join(str(candidate or "").split()).strip()
    if not cleaned or not companies:
        return ""
    lower_candidate = cleaned.casefold()
    by_display: dict[str, str] = {}
    by_shortcode: dict[str, str] = {}
    for comp in companies:
        if not isinstance(comp, dict):
            continue
        disp = " ".join(str(comp.get("display_name") or comp.get("name") or "").split()).strip()
        if not disp:
            continue
        by_display.setdefault(disp.casefold(), disp)
        sc = " ".join(str(comp.get("shortcode") or "").split()).strip()
        if sc:
            by_shortcode.setdefault(sc.casefold(), disp)
    if lower_candidate in by_display:
        return by_display[lower_candidate]
    if lower_candidate in by_shortcode:
        return by_shortcode[lower_candidate]
    return ""


def suggest_ticket_metadata(
    note_text: str,
    companies: list[dict[str, Any]],
    current_meta: dict[str, Any],
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 25.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> TicketMetadataSuggestion:
    """Suggest ticket subject, canonical known company, and triage pill from note text."""
    normalized_note = normalize_qt_text(note_text).strip()
    if not normalized_note:
        raise ValueError("Note text is empty.")

    capped_note = normalized_note[:MAX_CLASSIFY_NOTE_CHARS]
    company_hints = format_company_directory_hints(companies or [])
    cur_ticket = str((current_meta or {}).get("ticket_number") or "").strip()
    cur_client = str((current_meta or {}).get("client_name") or "").strip()
    cur_title = str((current_meta or {}).get("title") or "").strip()

    user_payload = (
        f"Current Metadata:\n"
        f"- Ticket #: {cur_ticket or '(empty)'}\n"
        f"- Client / Company: {cur_client or '(empty)'}\n"
        f"- Subject: {cur_title or '(empty)'}\n\n"
        f"Known Company Directory (Name | Shortcode | PrimaryDomain):\n"
        f"{company_hints}\n\n"
        f"Ticket Note:\n{capped_note}"
    )
    raw_result = run_structured_action(
        "ticket_suggest_metadata",
        user_payload,
        TicketMetadataSuggestion,
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        transport=transport,
        client=client,
    )
    canonical_company = _match_canonical_company_name(raw_result.company_name, companies or [])
    hint = raw_result.missing_info_hint
    if raw_result.company_name and not canonical_company:
        extra = f"Suggested company '{raw_result.company_name}' is not in Company Directory."
        hint = f"{hint} {extra}".strip() if hint else extra
    subject = raw_result.subject[:80].strip() if len(raw_result.subject) > 80 else raw_result.subject
    return TicketMetadataSuggestion(
        subject=subject,
        company_name=canonical_company,
        triage_pill=raw_result.triage_pill,
        missing_info_hint=hint,
    )


_MSP_PRESET_ACTION_MAP: dict[str, str] = {
    "halopsa_internal": "summary_preset_halopsa_internal",
    "l2_escalation": "summary_preset_l2_escalation",
    "client_update": "summary_preset_client_update",
}


def generate_msp_summary_preset(
    preset: MspSummaryPreset,
    language: SummaryLanguageCode,
    ticket_meta: dict[str, Any],
    note_text: str,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    model: str = DEFAULT_OLLAMA_CHAT_MODEL,
    timeout_s: float = 35.0,
    *,
    transport: Optional[Callable[[urllib.request.Request, float], Any]] = None,
    client: Optional[OllamaClient] = None,
) -> tuple[MspFormattedOutput, bool]:
    """Generate an MSP preset summary via Ollama with deterministic offline template fallback."""
    if preset not in _MSP_PRESET_ACTION_MAP:
        raise ValueError(f"Unsupported MSP summary preset: {preset!r}")
    normalized_lang: SummaryLanguageCode = (
        "FR-CA" if str(language or "").strip().upper().startswith("FR") else "EN"
    )
    normalized_note = normalize_qt_text(note_text).strip()
    meta = dict(ticket_meta or {})

    ticket_num = str(meta.get("ticket_number") or "").strip() or "(unassigned)"
    client_name = str(meta.get("client_name") or "").strip() or "(unassigned)"
    title = str(meta.get("title") or "").strip() or "(untitled)"
    elapsed_seconds = int(meta.get("elapsed_seconds") or 0)

    user_payload = (
        f"Requested Language: {normalized_lang}\n"
        f"Ticket Metadata:\n"
        f"- Ticket #: {ticket_num}\n"
        f"- Client / Company: {client_name}\n"
        f"- Subject: {title}\n"
        f"- Logged Seconds: {elapsed_seconds}\n\n"
        f"Ticket Note:\n{normalized_note[:MAX_CLASSIFY_NOTE_CHARS]}"
    )

    try:
        result = run_structured_action(
            _MSP_PRESET_ACTION_MAP[preset],
            user_payload,
            MspFormattedOutput,
            base_url=base_url,
            model=model,
            timeout_s=timeout_s,
            transport=transport,
            client=client,
        )
        if result.formatted_text.strip():
            return result, True
    except (
        OllamaClientError,
        ValidationError,
        ValueError,
        urllib.error.URLError,
        TimeoutError,
        OSError,
    ):
        pass

    return build_offline_msp_preset(preset, normalized_lang, meta, normalized_note), False
