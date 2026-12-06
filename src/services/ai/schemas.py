"""Pydantic v2 structured output schemas for local Ollama AI features."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field


class TicketHandoff(BaseModel):
    """Structured L2/L3 MSP technician ticket handoff summary."""

    symptom: str = Field(
        default="",
        description="Concise description of the reported symptom or error observed by the user.",
    )
    checks_done: List[str] = Field(
        default_factory=list,
        description="Bullet list of diagnostic checks, logs, and troubleshooting steps already performed.",
    )
    root_cause: str = Field(
        default="",
        description="Confirmed or suspected root cause, or 'Under investigation' if not yet isolated.",
    )
    next_steps: List[str] = Field(
        default_factory=list,
        description="Concrete ordered next actions recommended for escalation or follow-up.",
    )


class ScreenshotOcrResult(BaseModel):
    """Structured OCR and error-code extraction from a screenshot or dialog image."""

    extracted_text: str = Field(
        default="",
        description="Verbatim readable text, dialog messages, stack traces, or paths extracted from the image.",
    )
    error_codes: List[str] = Field(
        default_factory=list,
        description="Distinct error codes, hex HRESULTs, AADSTS codes, or exit codes found in the image.",
    )
    summary: str = Field(
        default="",
        description="One-line technical summary of what the screenshot shows.",
    )
