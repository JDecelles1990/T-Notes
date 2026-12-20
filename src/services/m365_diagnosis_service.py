"""Per-ticket M365 execution compaction and diagnosis note synthesis (pure Python)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
import json
import re
import threading
import time
from typing import Any, Optional

from src.services.ticket_context_builder import TicketContext

MAX_COMPACT_SUMMARY_CHARS = 1200

VALID_PILLS = frozenset({"PASS", "FAIL", "WARN", "INFO"})

_NOISE_KEYS = frozenset(
    {
        "@odata.context",
        "@odata.nextlink",
        "@odata.count",
        "@odata.id",
        "nextlink",
        "odata.metadata",
        "correlation_id",
        "session_generation",
        "manifest_sha256",
        "script_sha256",
    }
)

_HIGH_SIGNAL_KEYS = (
    "userprincipalname",
    "upn",
    "displayname",
    "mail",
    "primarysmtpaddress",
    "accountenabled",
    "signinrisk",
    "risklevel",
    "riskstate",
    "mailboxsize",
    "totalitemsize",
    "prohibitsendquota",
    "forwardingaddress",
    "forwardingsmtpaddress",
    "delivertomailboxandforward",
    "errorcode",
    "error_code",
    "status",
    "outcome",
    "operation_outcome",
    "compliancestate",
    "iscompliant",
    "mfamethods",
    "mfarequired",
    "licenses",
    "assignedlicenses",
    "skus",
    "skupartnumber",
    "passwordpolicies",
    "lastpasswordchangedatetime",
    "onpremisessyncenabled",
    "warnings",
    "errors",
    "message",
    "error_message",
)

_AADSTS_RE = re.compile(r"\bAADSTS\d{4,6}\b", re.IGNORECASE)
_HARD_ERROR_RE = re.compile(
    r"\b(?:AADSTS\d{4,6}|TARGET_NOT_FOUND|MAILBOX_NOT_FOUND|ACCESS_DENIED|TENANT_MISMATCH|"
    r"ACCOUNT_MISMATCH|AUTH_REQUIRED|MODULE_MISSING|LOCKED_OUT|BLOCKED|DISABLED|FAILED)\b",
    re.IGNORECASE,
)

_DIAGNOSIS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "suggested_pill": {
            "type": "string",
            "enum": ["PASS", "FAIL", "WARN", "INFO"],
        },
        "finding": {"type": "string"},
        "likely_cause": {"type": "string"},
        "recommended_next_step": {"type": "string"},
    },
    "required": [
        "suggested_pill",
        "finding",
        "likely_cause",
        "recommended_next_step",
    ],
}

_OLLAMA_DIAGNOSIS_SYSTEM_PROMPT = (
    "You are an MSP Tier 2/3 Microsoft 365 diagnostic analyst. Compare the active "
    "ticket context against the provided Graph/Exchange diagnostic output and produce "
    "a concise 3-part diagnosis in strict JSON. Respond in the primary language of the "
    "active ticket (Canadian English or Canadian French - Quebec). Preserve all UPNs, "
    "GUIDs, AADSTS error codes, and cmdlet/field names verbatim. Never invent settings, "
    "counts, or remediation outcomes absent from the M365 output. Keep finding, "
    "likely_cause, and recommended_next_step to one concise technician-grade sentence each."
)


@dataclass(frozen=True)
class M365ExecutionRecord:
    """Compact per-ticket record of the latest M365 operation or Guided Workflow run."""

    ticket_id: str
    operation_id: str
    operation_title: str
    target: str
    mode: str  # "live" | "synthetic"
    status: str  # "success" | "warning" | "error"
    executed_at: str
    compact_summary: str
    key_facts: tuple[str, ...]
    warnings_or_errors: tuple[str, ...]


@dataclass(frozen=True)
class DiagnosisNote:
    """Structured triage diagnosis ready for atomic insertion into Active Ticket Notes."""

    suggested_pill: str  # "PASS" | "FAIL" | "WARN" | "INFO"
    finding: str
    likely_cause: str
    recommended_next_step: str
    markdown_block: str
    engine: str  # "ollama" | "rules"
    elapsed_ms: int


def _truncate_str(value: str, limit: int = 180) -> str:
    compact = " ".join(value.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def _is_high_signal_key(key: str) -> bool:
    low = key.casefold()
    return any(tok in low for tok in _HIGH_SIGNAL_KEYS)


class M365DiagnosisService:
    """Summarizes M365 execution results per ticket_id and builds concise DiagnosisNotes."""

    def __init__(self, ollama_client: Any = None) -> None:
        self._ollama_client = ollama_client
        self._lock = threading.Lock()
        self._records: dict[str, M365ExecutionRecord] = {}

    def set_latest_record(self, record: M365ExecutionRecord) -> None:
        key = str(record.ticket_id or "").strip()
        if not key:
            return
        with self._lock:
            self._records[key] = record

    def get_latest_record(self, ticket_id: str) -> Optional[M365ExecutionRecord]:
        key = str(ticket_id or "").strip()
        if not key:
            return None
        with self._lock:
            return self._records.get(key)

    def get_latest_summary(self, ticket_id: str) -> str:
        record = self.get_latest_record(ticket_id)
        return record.compact_summary if record is not None else ""

    def clear_record(self, ticket_id: str) -> None:
        key = str(ticket_id or "").strip()
        if not key:
            return
        with self._lock:
            self._records.pop(key, None)

    def summarize_execution(
        self,
        ticket_id: str,
        operation_id: str,
        operation_title: str,
        target: str,
        mode: str,
        raw_result: Any,
        *,
        status: Optional[str] = None,
        executed_at: Optional[str] = None,
    ) -> M365ExecutionRecord:
        """Compact dict/list/text M365 output into a <=1200-char per-ticket M365ExecutionRecord."""
        resolved_mode = "live" if str(mode or "").strip().lower() == "live" else "synthetic"
        ts = (executed_at or "").strip() or datetime.now().strftime("%Y-%m-%d %H:%M")

        facts: list[str] = []
        warnings_or_errors: list[str] = []
        raw_statuses: list[str] = []

        self._extract_signals(
            raw_result,
            facts=facts,
            warnings_or_errors=warnings_or_errors,
            raw_statuses=raw_statuses,
        )

        dedup_facts = self._dedupe_preserve(facts)[:8]
        dedup_alerts = self._dedupe_preserve(warnings_or_errors)[:5]
        resolved_status = self._resolve_status(status, raw_statuses, dedup_alerts, dedup_facts)

        prefix = "[Synthetic] " if resolved_mode == "synthetic" else ""
        target_part = f" target={target.strip()}" if str(target or "").strip() else ""
        header = f"{prefix}{operation_title or operation_id} ({operation_id}){target_part} | status={resolved_status} | {ts}"

        lines: list[str] = [header]
        if dedup_alerts:
            lines.append("Alerts: " + "; ".join(dedup_alerts))
        if dedup_facts:
            lines.append("Facts: " + "; ".join(dedup_facts))

        compact = "\n".join(lines).strip()
        if len(compact) > MAX_COMPACT_SUMMARY_CHARS:
            compact = compact[: MAX_COMPACT_SUMMARY_CHARS - 1].rstrip() + "…"

        return M365ExecutionRecord(
            ticket_id=str(ticket_id or "").strip(),
            operation_id=str(operation_id or "").strip(),
            operation_title=str(operation_title or operation_id).strip(),
            target=str(target or "").strip(),
            mode=resolved_mode,
            status=resolved_status,
            executed_at=ts,
            compact_summary=compact,
            key_facts=tuple(dedup_facts),
            warnings_or_errors=tuple(dedup_alerts),
        )

    def build_diagnosis_note(
        self,
        context: TicketContext,
        record: M365ExecutionRecord,
        *,
        use_ollama: bool = True,
        ollama_client: Any = None,
    ) -> DiagnosisNote:
        """Build a structured DiagnosisNote via Ollama (when online) with silent Tier 1 rules fallback."""
        started = time.monotonic()
        rule_note = self._build_rules_note(record, elapsed_ms=0)

        client = ollama_client if ollama_client is not None else self._ollama_client
        if use_ollama and client is not None and self._safe_is_online(client):
            ollama_note = self._synthesize_with_ollama(
                client=client,
                context=context,
                record=record,
                fallback_pill=rule_note.suggested_pill,
                started=started,
            )
            if ollama_note is not None:
                return ollama_note

        elapsed_ms = max(1, int(round((time.monotonic() - started) * 1000)))
        return DiagnosisNote(
            suggested_pill=rule_note.suggested_pill,
            finding=rule_note.finding,
            likely_cause=rule_note.likely_cause,
            recommended_next_step=rule_note.recommended_next_step,
            markdown_block=rule_note.markdown_block,
            engine="rules",
            elapsed_ms=elapsed_ms,
        )

    @staticmethod
    def _safe_is_online(client: Any) -> bool:
        try:
            return bool(client.is_online())
        except Exception:
            return False

    @staticmethod
    def _dedupe_preserve(items: Sequence[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            cleaned = " ".join(str(item).split())
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key not in seen:
                seen.add(key)
                out.append(cleaned)
        return out

    def _extract_signals(
        self,
        node: Any,
        *,
        facts: list[str],
        warnings_or_errors: list[str],
        raw_statuses: list[str],
        prefix: str = "",
        depth: int = 0,
    ) -> None:
        if depth > 6 or node is None:
            return

        if isinstance(node, str):
            text = node.strip()
            if not text:
                return
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                if len(stripped) > 260 and not _AADSTS_RE.search(stripped):
                    # Drop raw base64 / verbose prose blobs while keeping AADSTS codes.
                    if " " not in stripped[:120]:
                        continue
                low = stripped.casefold()
                if _HARD_ERROR_RE.search(stripped) or low.startswith(("error", "warn", "[fail]", "[warn]")):
                    warnings_or_errors.append(_truncate_str(stripped, 180))
                else:
                    facts.append(_truncate_str(stripped, 160))
            return

        if isinstance(node, (bool, int, float)):
            if prefix:
                facts.append(f"{prefix}: {node}")
            return

        if isinstance(node, Mapping):
            for raw_k, raw_v in node.items():
                key = str(raw_k).strip()
                low = key.casefold()
                if low in _NOISE_KEYS or raw_v is None:
                    continue
                if isinstance(raw_v, str) and not raw_v.strip():
                    continue
                if isinstance(raw_v, (list, tuple, dict)) and len(raw_v) == 0:
                    continue

                if low in ("status", "outcome", "operation_outcome"):
                    raw_statuses.append(str(raw_v).strip().lower())
                    if str(raw_v).strip().lower() not in ("success", "succeeded", "ok"):
                        warnings_or_errors.append(f"{key}: {_truncate_str(str(raw_v), 120)}")
                    continue

                if low in ("warnings", "errors", "error", "error_message", "errorcode", "error_code"):
                    if isinstance(raw_v, (list, tuple)):
                        for entry in raw_v[:6]:
                            if isinstance(entry, Mapping):
                                code = entry.get("code") or entry.get("error_code") or ""
                                msg = entry.get("message") or entry.get("reason") or str(entry)
                                label = f"{code}: {msg}" if code else str(msg)
                                warnings_or_errors.append(_truncate_str(label, 180))
                            elif entry not in (None, ""):
                                warnings_or_errors.append(_truncate_str(str(entry), 180))
                    else:
                        warnings_or_errors.append(f"{key}: {_truncate_str(str(raw_v), 180)}")
                    continue

                next_prefix = key if not prefix else f"{prefix}.{key}"
                if isinstance(raw_v, (str, bool, int, float)):
                    val_str = str(raw_v).strip()
                    if len(val_str) > 240 and not _AADSTS_RE.search(val_str):
                        if " " not in val_str[:120]:
                            continue
                        val_str = _truncate_str(val_str, 180)
                    elif len(val_str) > 180:
                        val_str = _truncate_str(val_str, 180)

                    if _HARD_ERROR_RE.search(val_str):
                        warnings_or_errors.append(f"{key}: {val_str}")
                    elif _is_high_signal_key(key) or depth <= 2:
                        facts.append(f"{key}={val_str}")
                elif isinstance(raw_v, (list, tuple)):
                    if all(isinstance(x, (str, int, float, bool)) for x in raw_v):
                        joined = ", ".join(_truncate_str(str(x), 60) for x in raw_v[:6] if str(x).strip())
                        if joined:
                            if len(raw_v) > 6:
                                joined += f" (+{len(raw_v) - 6} more)"
                            facts.append(f"{key}=[{joined}]")
                    else:
                        for item in raw_v[:5]:
                            self._extract_signals(
                                item,
                                facts=facts,
                                warnings_or_errors=warnings_or_errors,
                                raw_statuses=raw_statuses,
                                prefix=key,
                                depth=depth + 1,
                            )
                elif isinstance(raw_v, Mapping):
                    self._extract_signals(
                        raw_v,
                        facts=facts,
                        warnings_or_errors=warnings_or_errors,
                        raw_statuses=raw_statuses,
                        prefix=next_prefix if depth >= 1 else "",
                        depth=depth + 1,
                    )
            return

        if isinstance(node, (list, tuple)):
            for item in node[:8]:
                self._extract_signals(
                    item,
                    facts=facts,
                    warnings_or_errors=warnings_or_errors,
                    raw_statuses=raw_statuses,
                    prefix=prefix,
                    depth=depth + 1,
                )

    @staticmethod
    def _resolve_status(
        explicit_status: Optional[str],
        raw_statuses: list[str],
        alerts: list[str],
        facts: list[str],
    ) -> str:
        cand = (explicit_status or "").strip().lower()
        if cand in ("failed", "error", "timeout", "cancelled"):
            return "error"
        if cand in ("partial", "warning", "warn"):
            return "warning"
        if cand in ("success", "succeeded", "ok"):
            return "warning" if alerts else "success"

        if any(s in ("failed", "error", "timeout") for s in raw_statuses):
            return "error"
        if any(_HARD_ERROR_RE.search(a) for a in alerts):
            return "error"
        if any(s in ("partial", "warning", "warn") for s in raw_statuses) or alerts:
            return "warning"
        if facts:
            return "success"
        return "warning"

    def _build_rules_note(
        self,
        record: M365ExecutionRecord,
        *,
        elapsed_ms: int,
    ) -> DiagnosisNote:
        has_hard_err = record.status == "error" or any(
            _HARD_ERROR_RE.search(item) for item in record.warnings_or_errors
        )
        if has_hard_err:
            pill = "FAIL"
        elif record.status == "warning" or record.warnings_or_errors:
            pill = "WARN"
        elif record.status == "success" and record.key_facts:
            pill = "PASS"
        else:
            pill = "INFO"

        mode_label = "Synthetic" if record.mode == "synthetic" else "Live"
        target_part = f" ({record.target})" if record.target else ""
        header = f"[{pill}] M365 Diagnostic: {record.operation_title}{target_part} [{mode_label}] — {record.executed_at}"

        bullets: list[str] = []
        for fact in record.key_facts[:5]:
            bullets.append(f"- {fact}")
        for alert in record.warnings_or_errors[:4]:
            bullets.append(f"- Alert: {alert}")
        if not bullets:
            bullets.append("- Diagnostic completed with no structured warnings or key fields.")

        finding = (
            record.warnings_or_errors[0]
            if record.warnings_or_errors
            else (record.key_facts[0] if record.key_facts else f"{record.operation_title} completed ({record.status}).")
        )
        likely_cause = (
            "Diagnostic flags or error codes detected in tenant telemetry."
            if pill in ("FAIL", "WARN")
            else "No blocking M365 errors or policy warnings observed in output."
        )
        recommended_next_step = (
            "Review flagged M365 alerts and remediate/escalate per tenant policy."
            if pill in ("FAIL", "WARN")
            else "Document verification results and proceed with ticket resolution."
        )
        markdown_block = "\n".join([header, *bullets])
        return DiagnosisNote(
            suggested_pill=pill,
            finding=finding,
            likely_cause=likely_cause,
            recommended_next_step=recommended_next_step,
            markdown_block=markdown_block,
            engine="rules",
            elapsed_ms=elapsed_ms,
        )

    def _synthesize_with_ollama(
        self,
        *,
        client: Any,
        context: TicketContext,
        record: M365ExecutionRecord,
        fallback_pill: str,
        started: float,
    ) -> Optional[DiagnosisNote]:
        user_prompt = (
            f"Active Ticket Context:\n{context.to_summary_block(max_body_chars=2500)}\n\n"
            f"Latest M365 Output ({record.operation_id}):\n{record.compact_summary}"
        )
        try:
            raw = client.chat(
                _OLLAMA_DIAGNOSIS_SYSTEM_PROMPT,
                user_prompt,
                json_schema=_DIAGNOSIS_JSON_SCHEMA,
                num_ctx=4096,
                temperature=0.1,
                timeout=20.0,
            )
            parsed = json.loads(raw)
        except Exception:
            return None

        if not isinstance(parsed, dict):
            return None

        raw_pill = str(parsed.get("suggested_pill", "")).strip().upper()
        pill = raw_pill if raw_pill in VALID_PILLS else fallback_pill

        finding = " ".join(str(parsed.get("finding", "")).split())
        likely_cause = " ".join(str(parsed.get("likely_cause", "")).split())
        next_step = " ".join(str(parsed.get("recommended_next_step", "")).split())
        if not (finding and likely_cause and next_step):
            return None

        mode_label = "Synthetic" if record.mode == "synthetic" else "Live"
        target_part = f" ({record.target})" if record.target else ""
        header = f"[{pill}] M365 Diagnostic: {record.operation_title}{target_part} [{mode_label}] — {record.executed_at}"
        markdown_block = "\n".join(
            [
                header,
                f"- Finding: {finding}",
                f"- Likely Cause: {likely_cause}",
                f"- Next Step: {next_step}",
            ]
        )
        elapsed_ms = max(1, int(round((time.monotonic() - started) * 1000)))
        return DiagnosisNote(
            suggested_pill=pill,
            finding=finding,
            likely_cause=likely_cause,
            recommended_next_step=next_step,
            markdown_block=markdown_block,
            engine="ollama",
            elapsed_ms=elapsed_ms,
        )
