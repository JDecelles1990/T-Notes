"""Declarative registry and execution service for right-click Local Ollama editor actions."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
from typing import Optional
import urllib.error

from src.services.ollama_client import OllamaClient, OllamaClientError

OLLAMA_RIGHT_CLICK_MODEL = "qwen3.5:4b"
OLLAMA_RIGHT_CLICK_NUM_CTX = 16384
OLLAMA_DOCUMENT_MAX_CHARS = 24000

FINAL_TEXT_ONLY_SUFFIX = (
    "Return ONLY the final text. No preamble, no quotes, no markdown code fences, "
    "and no closing remarks."
)


@dataclass(frozen=True)
class OllamaActionSpec:
    """Immutable specification for a single context-menu Ollama action."""

    action_id: str
    label: str
    scope: str  # "selection" | "document" | "clipboard_text" | "clipboard_image"
    mode: str   # "replace" | "insert_below" | "insert_at_cursor" | "preview"
    temperature: float
    system_prompt: str
    max_input_chars: int = OLLAMA_DOCUMENT_MAX_CHARS


SELECTION_ACTIONS: tuple[OllamaActionSpec, ...] = (
    OllamaActionSpec(
        action_id="fix_grammar_clarity",
        label="Fix Grammar & Clarity",
        scope="selection",
        mode="replace",
        temperature=0.0,
        system_prompt=(
            "You are a technical copy editor for MSP support engineers. "
            "Fix spelling, punctuation, capitalization, and grammar for clarity while preserving the "
            "original language (English or Canadian French fr-CA), technical terms, identifiers, error "
            "codes, URLs, and line formatting. Do not invent facts. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="translate_en_fr_ca",
        label="Translate (EN ⇄ FR-CA)",
        scope="selection",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "You are a bilingual IT support translator (English and Canadian French fr-CA, never fr-FR). "
            "Auto-detect whether the user text is English or French and translate naturally into the other "
            "language. Preserve technical identifiers, UPNs, hostnames, GUIDs, error codes, and URLs "
            "verbatim. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="summarize_to_bullets",
        label="Summarize to Bullets",
        scope="selection",
        mode="insert_below",
        temperature=0.1,
        system_prompt=(
            "Summarize the selected technician note into 3 to 5 concise '- ' bullet points in the same "
            "language as the input (English or Canadian French fr-CA). Preserve exact IDs, hostnames, "
            "and error codes without inventing facts. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="polish_client_reply",
        label="Polish for Client Reply",
        scope="selection",
        mode="preview",
        temperature=0.2,
        system_prompt=(
            "Rewrite these rough technician notes into a polite, clear, jargon-free client update in the "
            "same language as the input (English or Canadian French fr-CA). Omit internal-only notes if "
            "flagged and never invent facts or completed actions not stated in the input. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="explain_error_log",
        label="Explain Error / Log",
        scope="selection",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "You are an L2 IT systems triage specialist. Analyze the error message or log snippet and "
            "provide: (1) a 1-sentence likely root cause, followed by (2) up to 3 concrete diagnostic checks "
            "as '- ' bullets. If context is insufficient, state explicitly what log or command output is "
            "missing. Match the input language (English or Canadian French fr-CA). "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="redact_sensitive_info",
        label="Redact Sensitive Info",
        scope="selection",
        mode="replace",
        temperature=0.0,
        system_prompt=(
            "Sanitize the user text by replacing all sensitive values with uppercase placeholders: "
            "[REDACTED_EMAIL], [REDACTED_PHONE], [REDACTED_NAME], [REDACTED_IP], "
            "[REDACTED_PASSWORD], and [REDACTED_TOKEN]. Preserve surrounding technical notes, "
            "cmdlets, and error codes intact. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
)

NO_SELECTION_ACTIONS: tuple[OllamaActionSpec, ...] = (
    OllamaActionSpec(
        action_id="summarize_full_note",
        label="Summarize Full Note",
        scope="document",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "Summarize the full ticket note in its primary language (English or Canadian French fr-CA): "
            "start with a 1-2 sentence overview followed by up to 5 '- ' bullets covering key facts, "
            "current status, and blockers. Do not invent details. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="extract_action_items",
        label="Extract Action Items",
        scope="document",
        mode="preview",
        temperature=0.0,
        system_prompt=(
            "Extract concrete remaining action items or follow-up tasks from the ticket note as '- [ ] ' "
            "checklist lines in the note's language (English or Canadian French fr-CA). If no open "
            "action items exist, return exactly: None found. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="draft_client_update_full",
        label="Draft Client Update (Full Note)",
        scope="document",
        mode="preview",
        temperature=0.2,
        system_prompt=(
            "Draft a polite, client-facing status update based strictly on the ticket note in its primary "
            "language (English or Canadian French fr-CA). Omit internal hostnames, credentials, tokens, "
            "and raw debug logs, and never invent unverified actions. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="clean_paste_clipboard",
        label="Clean & Paste Clipboard",
        scope="clipboard_text",
        mode="insert_at_cursor",
        temperature=0.0,
        system_prompt=(
            "Clean the pasted clipboard text for an IT ticket note: remove email signatures, legal "
            "disclaimers, broken line wraps, and formatting noise while keeping the core message, "
            "technical identifiers, and original language (English or Canadian French fr-CA) intact. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
    OllamaActionSpec(
        action_id="triage_clipboard_screenshot",
        label="Triage Clipboard Screenshot",
        scope="clipboard_image",
        mode="preview",
        temperature=0.1,
        system_prompt=(
            "You are an L2 IT triage assistant analyzing a support screenshot. Extract visible error "
            "codes, dialog titles, and key messages verbatim, explain the likely issue concisely, and "
            "list up to 3 concrete diagnostic checks. If the image is unreadable or lacks text, state so "
            "clearly. "
            + FINAL_TEXT_ONLY_SUFFIX
        ),
    ),
)


def normalize_qt_text(text: str) -> str:
    """Convert QTextDocument paragraph separators and CRLF sequences to plain newlines."""
    if not text:
        return ""
    return text.replace("\u2029", "\n").replace("\r\n", "\n").replace("\r", "\n")


def get_actions_for_context(
    *,
    has_selection: bool,
    has_clipboard_text: bool = False,
    has_clipboard_image: bool = False,
) -> tuple[OllamaActionSpec, ...]:
    """Return declarative OllamaActionSpec entries applicable to the current editor context."""
    if has_selection:
        return SELECTION_ACTIONS

    items: list[OllamaActionSpec] = []
    for spec in NO_SELECTION_ACTIONS:
        if spec.scope == "clipboard_text" and not has_clipboard_text:
            continue
        if spec.scope == "clipboard_image" and not has_clipboard_image:
            continue
        items.append(spec)
    return tuple(items)


def _cap_input_text(text: str, max_chars: int) -> str:
    normalized = normalize_qt_text(text).strip()
    if max_chars > 0 and len(normalized) > max_chars:
        return normalized[:max_chars]
    return normalized


def execute_ollama_action(
    action: OllamaActionSpec,
    *,
    text: str = "",
    image_bytes: Optional[bytes] = None,
    client: Optional[OllamaClient] = None,
    timeout: float = 45.0,
) -> str:
    """Execute a right-click Ollama action against the native /api/chat contract."""
    active_client = client if client is not None else OllamaClient(model=OLLAMA_RIGHT_CLICK_MODEL)

    images_b64: Optional[list[str]] = None
    if action.scope == "clipboard_image":
        if not image_bytes:
            raise OllamaClientError("Clipboard does not contain a readable image.")
        images_b64 = [base64.b64encode(image_bytes).decode("ascii")]
        user_prompt = "Triage the attached clipboard screenshot."
    else:
        user_prompt = _cap_input_text(text, action.max_input_chars)
        if not user_prompt:
            raise OllamaClientError("No text available for the selected Ollama action.")

    try:
        return active_client.chat(
            action.system_prompt,
            user_prompt,
            images=images_b64,
            model=OLLAMA_RIGHT_CLICK_MODEL,
            num_ctx=OLLAMA_RIGHT_CLICK_NUM_CTX,
            temperature=action.temperature,
            timeout=timeout,
        )
    except OllamaClientError:
        raise
    except urllib.error.HTTPError as exc:
        raise OllamaClientError(
            f"Local Ollama returned HTTP {exc.code} for model '{OLLAMA_RIGHT_CLICK_MODEL}'."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OllamaClientError(
            f"Local Ollama is unreachable at {active_client.base_url} ({exc})."
        ) from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise OllamaClientError(
            f"Local Ollama returned an invalid or empty response ({exc})."
        ) from exc
