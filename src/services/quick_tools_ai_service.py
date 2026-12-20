"""Headless Local Ollama orchestration service for Tech Quick-Tools."""

from __future__ import annotations

import base64
import json
from typing import Any, Literal, Optional
import urllib.error
import urllib.request

from pydantic import BaseModel, ValidationError

from src.core.ollama_actions import (
    ClipboardVisionTriageResult,
    EntityClassificationResult,
    SelectedEntityExplainResult,
)
from src.core.quick_tools_ai import (
    ACTION_MISSING_INFO_FOLLOWUP,
    ACTION_READONLY_COMMAND,
    OLLAMA_QUICK_TOOLS_MAX_NOTE_CHARS,
    OLLAMA_QUICK_TOOLS_MODEL,
    OLLAMA_QUICK_TOOLS_NUM_CTX,
    OllamaActionSpec,
    QuickDraftResult,
    normalize_quick_tools_text,
    strip_markdown_fences,
)
from src.services.ollama_action_service import (
    check_action_runtime,
    classify_note_entities as run_classify_note_entities,
    explain_selected_entity as run_explain_selected_entity,
    scan_clipboard_image as run_scan_clipboard_image,
)
from src.services.ollama_client import OllamaClient, OllamaClientError


class QuickToolsAiService:
    """Runs Local Ollama Quick-Tools inference cleanly off the UI layer."""

    def __init__(
        self,
        ollama_client: Optional[OllamaClient] = None,
        *,
        model: Optional[str] = None,
    ) -> None:
        self._model = (model or OLLAMA_QUICK_TOOLS_MODEL).strip() or OLLAMA_QUICK_TOOLS_MODEL
        self._client = ollama_client or OllamaClient(model=self._model)

    @property
    def client(self) -> OllamaClient:
        return self._client

    @property
    def model(self) -> str:
        return self._model

    def check_health(self, timeout_s: float = 2.0) -> tuple[bool, str]:
        """Probe GET /api/tags with a bounded timeout and return status text."""
        return check_action_runtime(
            self._client.base_url,
            model=self._model,
            timeout_s=timeout_s,
            transport=self._client._transport,
        )

    def _run_structured(
        self,
        spec: OllamaActionSpec,
        user_prompt: str,
        model_cls: type[BaseModel],
        *,
        images: Optional[list[str]] = None,
        timeout: float = 45.0,
    ) -> Any:
        try:
            raw = self._client.chat(
                spec.system_prompt,
                user_prompt,
                images=images,
                model=self._model,
                json_schema=model_cls.model_json_schema(),
                num_ctx=OLLAMA_QUICK_TOOLS_NUM_CTX,
                temperature=spec.temperature,
                timeout=timeout,
            )
            cleaned = strip_markdown_fences(raw)
            return model_cls.model_validate_json(cleaned)
        except OllamaClientError:
            raise
        except urllib.error.HTTPError as exc:
            raise OllamaClientError(
                f"Ollama HTTP {exc.code} for '{spec.label}'."
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OllamaClientError(
                f"Local Ollama unreachable at {self._client.base_url} ({exc})."
            ) from exc
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            raise OllamaClientError(
                f"Invalid JSON structure returned for '{spec.label}': {exc}"
            ) from exc

    def classify_and_deep_extract(
        self,
        note_text: str,
        regex_entities: list[dict[str, Any]],
    ) -> EntityClassificationResult:
        """Assign roles to regex entities and deep-extract error codes, event IDs, and hostnames."""
        return run_classify_note_entities(
            note_text,
            regex_entities,
            base_url=self._client.base_url,
            model=self._model,
            client=self._client,
        )

    classify_note_entities = classify_and_deep_extract

    def scan_clipboard_image(self, image_bytes: bytes) -> ClipboardVisionTriageResult:
        """Analyze clipboard screenshot bytes and extract structured triage findings."""
        if not image_bytes:
            raise OllamaClientError("No image bytes provided for clipboard triage.")
        return run_scan_clipboard_image(
            image_bytes,
            base_url=self._client.base_url,
            model=self._model,
            client=self._client,
        )

    def explain_selected_item(
        self,
        selected_value: str,
        surrounding_context: str,
        *,
        m365_catalog_hints: Optional[list[str]] = None,
    ) -> SelectedEntityExplainResult:
        """Explain an extracted entity, error code, NDR, or Event ID using ticket context."""
        return run_explain_selected_entity(
            selected_value,
            surrounding_context,
            base_url=self._client.base_url,
            model=self._model,
            m365_catalog_hints=m365_catalog_hints,
            client=self._client,
        )

    explain_selected_entity = explain_selected_item

    def generate_readonly_command(
        self,
        prompt_goal: str,
        selected_entity: str = "",
        target_kind: Literal["PowerShell", "CMD", "KQL"] = "PowerShell",
    ) -> QuickDraftResult:
        """Draft a read-only PowerShell, CMD, or KQL diagnostic command."""
        goal = normalize_quick_tools_text(prompt_goal).strip()
        if not goal:
            raise OllamaClientError("Describe what read-only diagnostic command you need.")
        entity = normalize_quick_tools_text(selected_entity).strip()
        entity_line = f"Target entity: {entity}\n" if entity else "Target entity: (none)\n"
        user_prompt = f"Target syntax: {target_kind}\n{entity_line}Goal: {goal}"
        return self._run_structured(
            ACTION_READONLY_COMMAND,
            user_prompt,
            QuickDraftResult,
        )

    def generate_missing_info_followup(
        self,
        note_text: str,
        language: Literal["EN", "FR-CA"] = "EN",
    ) -> QuickDraftResult:
        """Draft a concise 2-sentence client message asking only for missing triage details."""
        capped = normalize_quick_tools_text(note_text).strip()[:OLLAMA_QUICK_TOOLS_MAX_NOTE_CHARS]
        if not capped:
            raise OllamaClientError("Ticket note is empty.")
        lang_label = "Canadian French (fr-CA)" if language == "FR-CA" else "English (EN)"
        user_prompt = f"Requested language: {lang_label}\n\nTicket note:\n{capped}"
        return self._run_structured(
            ACTION_MISSING_INFO_FOLLOWUP,
            user_prompt,
            QuickDraftResult,
        )
