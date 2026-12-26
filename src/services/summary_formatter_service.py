"""Bilingual Client & PSA Ticket Summary Formatter Service (English & Français).

Parses raw ticket notes, detects structured sections in both English and French,
and formats them into client-ready resolution emails, standardized PSA notes,
and escalation handovers with billable time calculations.
"""

from dataclasses import dataclass, field
import html
import json
import math
import re
import time
from typing import Any, Optional
import urllib.error
import urllib.parse

from src.services.ollama_client import OllamaClient
from src.services.ticket_context_builder import TicketContext

SUMMARY_AUDIENCES = (
    "internal_psa",
    "escalation_l2",
    "client_en",
    "client_fr",
    "client_bilingual",
)

SUMMARY_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["subject", "body_en", "body_fr", "next_steps"],
    "properties": {
        "subject": {"type": "string"},
        "body_en": {"type": "string"},
        "body_fr": {"type": "string"},
        "next_steps": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
}

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass(frozen=True)
class FormattedSummary:
    """Structured EN/FR ticket summary returned by SummaryFormatterService."""

    subject: str
    body_en: str
    body_fr: str
    next_steps: tuple[str, ...]
    engine: str
    elapsed_ms: int

    @staticmethod
    def _append_steps(body: str, heading: str, steps: tuple[str, ...]) -> str:
        clean_body = (body or "").strip()
        if not steps:
            return clean_body
        bullets = "\n".join(f"- {step}" for step in steps if step.strip())
        if not bullets:
            return clean_body
        if clean_body:
            return f"{clean_body}\n\n{heading}\n{bullets}"
        return f"{heading}\n{bullets}"

    def combined_text(self, audience: str) -> str:
        """Renders formatted plain-text summary tailored to the target audience."""
        aud = (audience or "internal_psa").strip().lower()
        if aud == "client_en":
            primary = self.body_en.strip() or self.body_fr.strip()
            return self._append_steps(primary, "Next Steps:", self.next_steps)
        if aud == "client_fr":
            primary = self.body_fr.strip() or self.body_en.strip()
            return self._append_steps(primary, "Prochaines étapes :", self.next_steps)
        if aud == "client_bilingual":
            parts: list[str] = []
            if self.body_en.strip():
                parts.append(f"--- ENGLISH ---\n{self.body_en.strip()}")
            if self.body_fr.strip():
                parts.append(f"--- FRANÇAIS ---\n{self.body_fr.strip()}")
            if self.next_steps:
                bullets = "\n".join(f"- {s}" for s in self.next_steps if s.strip())
                if bullets:
                    parts.append(f"Next Steps / Prochaines étapes:\n{bullets}")
            return "\n\n".join(parts).strip()

        # internal_psa or escalation_l2
        primary = self.body_en.strip() or self.body_fr.strip()
        body = self._append_steps(primary, "Next Steps:", self.next_steps)
        if self.subject.strip():
            return f"Subject: {self.subject.strip()}\n\n{body}".strip()
        return body


@dataclass
class ParsedTicketSections:
    """Structured fields extracted from a ticket note."""
    ticket_number: str = ""
    client_name: str = ""
    title: str = ""
    elapsed_seconds: int = 0
    issue: str = ""
    work_performed: str = ""
    resolution: str = ""
    root_cause: str = ""
    next_steps: str = ""
    technician_name: str = ""
    technician_email: str = ""


class SummaryFormatterService:
    """Service providing smart bilingual section parsing and formatting for ticket summaries."""

    def __init__(self, ollama: Optional[OllamaClient] = None) -> None:
        self._ollama = ollama

    def format_summary(
        self,
        context: TicketContext,
        audience: str = "internal_psa",
        *,
        prefer_ollama: bool = True,
        technician_name: str = "",
        technician_email: str = "",
    ) -> FormattedSummary:
        """Generates a structured EN/FR summary for the given TicketContext and audience."""
        return self.format_with_context(
            context,
            audience=audience,
            ollama=self._ollama,
            prefer_ollama=prefer_ollama,
            technician_name=technician_name,
            technician_email=technician_email,
        )

    @classmethod
    def format_with_context(
        cls,
        context: TicketContext,
        audience: str = "internal_psa",
        *,
        ollama: Optional[OllamaClient] = None,
        prefer_ollama: bool = True,
        technician_name: str = "",
        technician_email: str = "",
    ) -> FormattedSummary:
        """Formats a TicketContext via local Ollama (structured JSON) or offline template."""
        aud = (audience or "internal_psa").strip().lower()
        if aud not in SUMMARY_AUDIENCES:
            raise ValueError(f"Unsupported summary audience: {audience!r}")

        t0 = time.monotonic()
        if prefer_ollama and ollama is not None and ollama.is_online():
            try:
                return cls._format_with_ollama(context, aud, ollama, t0)
            except (urllib.error.URLError, TimeoutError, OSError):
                ollama.mark_offline()
            except (ValueError, TypeError, json.JSONDecodeError, KeyError):
                pass

        return cls._format_with_template(
            context,
            aud,
            t0,
            technician_name=technician_name,
            technician_email=technician_email,
        )

    @classmethod
    def _format_with_ollama(
        cls,
        context: TicketContext,
        audience: str,
        ollama: OllamaClient,
        t0: float,
    ) -> FormattedSummary:
        audience_guidance = {
            "internal_psa": (
                "Write a concise, factual internal PSA worklog note summarizing reported issue, "
                "actions completed, diagnostics, root cause if known, and time context."
            ),
            "escalation_l2": (
                "Write a technical L2/L3 escalation handover highlighting current impact, "
                "verified checks and ruled-out causes, M365 diagnostic findings, and clear next actions."
            ),
            "client_en": (
                "Write a clear, polite client-facing resolution/status update in English suitable for email."
            ),
            "client_fr": (
                "Write a clear, polite client-facing resolution/status update in natural Canadian French (Quebec)."
            ),
            "client_bilingual": (
                "Write natural, parallel client-facing updates in English (body_en) and Canadian French "
                "(Quebec) (body_fr) suitable for a bilingual client email."
            ),
        }[audience]

        system_prompt = (
            "You are a bilingual IT helpdesk and Microsoft 365 technical writer. "
            f"Target audience: {audience}. {audience_guidance} "
            "Strictly base every statement ONLY on the provided ticket context. "
            "NEVER invent, fabricate, or assume troubleshooting steps, root causes, commands, "
            "or diagnostic results that are not explicitly in the ticket notes. "
            "Preserve all UPNs, email addresses, GUIDs, IPv4 addresses, ticket IDs, URLs, "
            "PowerShell cmdlets, and error codes verbatim. "
            "Return strictly valid JSON matching the schema with subject, body_en (clear technical English), "
            "body_fr (natural Canadian French / Quebec), and next_steps (array of concrete strings)."
        )

        preserved = context.preserved_tokens()
        user_parts = [context.to_summary_block(max_body_chars=4500)]
        if preserved:
            user_parts.append("Verbatim Technical Literals:\n" + "\n".join(preserved))
        user_prompt = "\n\n".join(user_parts)

        raw = ollama.chat(
            system_prompt,
            user_prompt,
            json_schema=SUMMARY_JSON_SCHEMA,
            num_ctx=8192,
            temperature=0.2,
            timeout=30.0,
        )
        cleaned_raw = _JSON_FENCE_RE.sub("", raw.strip()).strip()
        payload = json.loads(cleaned_raw)
        if not isinstance(payload, dict):
            raise ValueError("Ollama summary response must be a JSON object")

        subject = str(payload.get("subject") or "").strip()
        body_en = str(payload.get("body_en") or "").strip()
        body_fr = str(payload.get("body_fr") or "").strip()
        raw_steps = payload.get("next_steps")
        if not isinstance(raw_steps, list):
            raise ValueError("Ollama summary 'next_steps' must be an array")
        next_steps = tuple(str(s).strip() for s in raw_steps if str(s).strip())

        if not subject:
            subject = context.title or (f"Ticket {context.ticket_id}" if context.ticket_id else "Ticket Summary")
        if not body_en and not body_fr:
            raise ValueError("Ollama summary returned empty body_en and body_fr")

        elapsed_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return FormattedSummary(
            subject=subject,
            body_en=body_en or body_fr,
            body_fr=body_fr or body_en,
            next_steps=next_steps,
            engine="ollama",
            elapsed_ms=elapsed_ms,
        )

    @classmethod
    def _format_with_template(
        cls,
        context: TicketContext,
        audience: str,
        t0: float,
        *,
        technician_name: str = "",
        technician_email: str = "",
    ) -> FormattedSummary:
        title = context.title or "Untitled Ticket"
        t_ref = f"#{context.ticket_id}" if context.ticket_id else ""
        subject = f"[{t_ref}] {title}".strip() if t_ref else title

        pills_str = ", ".join(context.triage_pills) if context.triage_pills else ""
        body_excerpt = context.clean_text.strip()
        if len(body_excerpt) > 1800:
            body_excerpt = body_excerpt[:1800].rstrip() + "\n..."

        done_en = "\n".join(f"- [x] {item}" for item in context.checklist_done)
        open_en = "\n".join(f"- [ ] {item}" for item in context.checklist_open)

        en_lines = [f"Ticket: {subject}"]
        if context.elapsed_minutes > 0:
            en_lines.append(f"Time Logged: {context.elapsed_minutes} min")
        if pills_str:
            en_lines.append(f"Status Tags: {pills_str}")
        if audience == "escalation_l2":
            en_lines.append("Handover Tier: L2/L3 Escalation")
        if done_en:
            en_lines.extend(["", "Completed Actions:", done_en])
        if context.last_m365_summary:
            en_lines.extend(["", "M365 Diagnostics:", context.last_m365_summary[:800]])
        if body_excerpt:
            en_lines.extend(["", "Notes Summary:", body_excerpt])
        if context.split_pane_clean_text:
            split_hdr = context.split_pane_title or "Split Reference"
            en_lines.extend(["", f"Reference ({split_hdr}):", context.split_pane_clean_text[:600]])
        if technician_name or technician_email:
            sig = " ".join(p for p in (technician_name.strip(), f"<{technician_email.strip()}>" if technician_email.strip() else "") if p)
            en_lines.extend(["", f"Technician: {sig}"])

        fr_lines = [f"Billet : {subject}"]
        if context.elapsed_minutes > 0:
            fr_lines.append(f"Temps consigné : {context.elapsed_minutes} min")
        if pills_str:
            fr_lines.append(f"Étiquettes : {pills_str}")
        if audience == "escalation_l2":
            fr_lines.append("Niveau de transfert : Escalade N2/N3")
        if done_en:
            fr_lines.extend(["", "Actions effectuées :", done_en])
        if context.last_m365_summary:
            fr_lines.extend(["", "Diagnostics M365 :", context.last_m365_summary[:800]])
        if body_excerpt:
            fr_lines.extend(["", "Résumé des notes :", body_excerpt])
        if context.split_pane_clean_text:
            split_hdr = context.split_pane_title or "Référence scindée"
            fr_lines.extend(["", f"Référence ({split_hdr}) :", context.split_pane_clean_text[:600]])
        if technician_name or technician_email:
            sig = " ".join(p for p in (technician_name.strip(), f"<{technician_email.strip()}>" if technician_email.strip() else "") if p)
            fr_lines.extend(["", f"Technicien : {sig}"])

        next_steps = tuple(context.checklist_open)
        elapsed_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return FormattedSummary(
            subject=subject,
            body_en="\n".join(en_lines).strip(),
            body_fr="\n".join(fr_lines).strip(),
            next_steps=next_steps,
            engine="template",
            elapsed_ms=elapsed_ms,
        )

    # Bilingual heading regex patterns
    RE_ISSUE = re.compile(
        r"^(?:#+\s*)?(?:issue|problem|symptoms?|reported(?:\s+issue)?|probl[èe]me|sympt[ôo]mes?|incident(?:\s+signal[ée])?|description)\s*[:\-\—]?",
        re.IGNORECASE,
    )
    RE_WORK = re.compile(
        r"^(?:#+\s*)?(?:troubleshooting|actions?(?:\s+taken)?|work(?:\s+performed)?|steps?(?:\s+taken)?|investigation|d[ée]pannage|actions?(?:\s+effectu[ée]es)?|travail(?:\s+effectu[ée])?|[ée]tapes?(?:\s+r[ée]alis[ée]es)?)\s*[:\-\—]?",
        re.IGNORECASE,
    )
    RE_RESOLUTION = re.compile(
        r"^(?:#+\s*)?(?:resolution|solution|fix|outcome|resolved|r[ée]solution|solution(?:\s+apport[ée]e)?|correctif|r[ée]solu)\s*[:\-\—]?",
        re.IGNORECASE,
    )
    RE_ROOT_CAUSE = re.compile(
        r"^(?:#+\s*)?(?:root(?:\s+cause)?|findings|cause(?:\s+racine|\s+premi[èe]re)?|constats?)\s*[:\-\—]?",
        re.IGNORECASE,
    )
    RE_NEXT_STEPS = re.compile(
        r"^(?:#+\s*)?(?:next(?:\s+steps)?|instructions|recommendations?|prochaines?(?:\s+[ée]tapes)?|recommandations?(?:\s+pour\s+l[\'’]usager)?)\s*[:\-\—]?",
        re.IGNORECASE,
    )

    @classmethod
    def calculate_billable_hours(cls, elapsed_seconds: int) -> float:
        """Calculates billable hours rounded up to nearest 15-minute block (0.25h)."""
        if elapsed_seconds <= 0:
            return 0.0
        blocks = max(1, math.ceil(elapsed_seconds / 900))
        return blocks * 0.25

    @classmethod
    def format_time_logged(cls, elapsed_seconds: int, lang: str = "en") -> str:
        """Formats elapsed time and billable duration in English or French."""
        if elapsed_seconds <= 0:
            return "0m" if lang == "en" else "0 min"

        hours = elapsed_seconds // 3600
        mins = (elapsed_seconds % 3600) // 60
        secs = elapsed_seconds % 60
        billable = cls.calculate_billable_hours(elapsed_seconds)

        if lang == "fr":
            billable_str = f"{billable:.2f}".replace(".", ",")
            return f"{hours:02d}:{mins:02d}:{secs:02d} ({billable_str} h facturable)"
        else:
            return f"{hours:02d}:{mins:02d}:{secs:02d} ({billable:.2f}h billable)"

    @classmethod
    def clean_html_to_markdown(cls, raw_html: str) -> str:
        """Converts HTML markup to clean readable plain text / Markdown."""
        if not raw_html:
            return ""

        text = raw_html

        # Remove head and style blocks completely (Qt rich text CSS rules)
        text = re.sub(r'<head[^>]*>.*?</head>', '', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.IGNORECASE | re.DOTALL)

        # Replace line breaks and paragraphs
        text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</p>', '\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h1>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h2>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h3>', '\n\n', text, flags=re.IGNORECASE)
        text = re.sub(r'</h4>', '\n\n', text, flags=re.IGNORECASE)

        # Replace headings
        text = re.sub(r'<h1[^>]*>', '# ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h2[^>]*>', '## ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h3[^>]*>', '### ', text, flags=re.IGNORECASE)
        text = re.sub(r'<h4[^>]*>', '#### ', text, flags=re.IGNORECASE)

        # Convert interactive checklists to Markdown task lists (- [ ] / - [x])
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\s*\[\s*\]\s*</a>\s*', '- [ ] ', text, flags=re.IGNORECASE)
        text = re.sub(r'<a[^>]*href=["\']task://toggle["\'][^>]*>\s*\[(?:✔|x|X)\]\s*</a>\s*', '- [x] ', text, flags=re.IGNORECASE)

        # Format lists
        text = re.sub(r'<li[^>]*>', '• ', text, flags=re.IGNORECASE)
        text = re.sub(r'</li>', '\n', text, flags=re.IGNORECASE)

        # Format bold & italic
        text = re.sub(r'<(?:strong|b)[^>]*>(.*?)</(?:strong|b)>', r'**\1**', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<(?:em|i)[^>]*>(.*?)</(?:em|i)>', r'*\1*', text, flags=re.IGNORECASE | re.DOTALL)

        # Replace image tags with a clean placeholder
        text = re.sub(r'<img[^>]*src=["\']image://local/([^"\'>]+)["\'][^>]*>', r'[Screenshot: \1]', text, flags=re.IGNORECASE)

        # Format code blocks / pre
        text = re.sub(r'<pre[^>]*>(.*?)</pre>', r'```\n\1\n```', text, flags=re.IGNORECASE | re.DOTALL)
        text = re.sub(r'<code[^>]*>(.*?)</code>', r'`\1`', text, flags=re.IGNORECASE | re.DOTALL)

        # Remove remaining HTML tags
        text = re.sub(r'<[^>]+>', '', text)

        # Decode common HTML entities
        text = html.unescape(text)
        text = text.replace('\xa0', ' ')
        # Clean up excess whitespace
        text = re.sub(r'\n{3,}', '\n\n', text)
        return text.strip()

    @classmethod
    def parse_ticket(
        cls,
        ticket: dict,
        technician_name: str = "",
        technician_email: str = "",
    ) -> ParsedTicketSections:
        """Parses ticket dictionary and returns structured ParsedTicketSections."""
        ticket_number = (ticket.get("ticket_number") or "").strip()
        client_name = (ticket.get("client_name") or "").strip()
        title = (ticket.get("title") or "").strip()
        elapsed_seconds = int(ticket.get("elapsed_seconds") or 0)

        raw_html = ticket.get("content_html") or ""
        text = cls.clean_html_to_markdown(raw_html)

        sections = ParsedTicketSections(
            ticket_number=ticket_number,
            client_name=client_name,
            title=title,
            elapsed_seconds=elapsed_seconds,
            technician_name=technician_name.strip(),
            technician_email=technician_email.strip(),
        )

        if not text:
            return sections

        lines = text.split("\n")
        current_section = None
        buckets: dict[str, list[str]] = {
            "issue": [],
            "work": [],
            "resolution": [],
            "root_cause": [],
            "next_steps": [],
            "unassigned": [],
        }

        checked_tasks: list[str] = []

        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                if current_section:
                    buckets[current_section].append("")
                continue

            # Skip stray Qt CSS stylesheet definitions if any
            if re.search(r'(?:white-space\s*:|border-width\s*:|::marker|\bhr\s*\{|\bp,\s*li\s*\{)', line):
                continue

            # Check if this line is a completed or pending task
            if line.startswith(("- [x]", "- [✔]", "[x]", "[✔]")):
                checked_tasks.append(line)

            # Check if line matches section headers
            if cls.RE_ISSUE.match(line):
                current_section = "issue"
                # Strip header keyword if header line contains content
                remainder = cls.RE_ISSUE.sub("", line).strip()
                if remainder:
                    buckets["issue"].append(remainder)
            elif cls.RE_WORK.match(line):
                current_section = "work"
                remainder = cls.RE_WORK.sub("", line).strip()
                if remainder:
                    buckets["work"].append(remainder)
            elif cls.RE_RESOLUTION.match(line):
                current_section = "resolution"
                remainder = cls.RE_RESOLUTION.sub("", line).strip()
                if remainder:
                    buckets["resolution"].append(remainder)
            elif cls.RE_ROOT_CAUSE.match(line):
                current_section = "root_cause"
                remainder = cls.RE_ROOT_CAUSE.sub("", line).strip()
                if remainder:
                    buckets["root_cause"].append(remainder)
            elif cls.RE_NEXT_STEPS.match(line):
                current_section = "next_steps"
                remainder = cls.RE_NEXT_STEPS.sub("", line).strip()
                if remainder:
                    buckets["next_steps"].append(remainder)
            else:
                if current_section:
                    buckets[current_section].append(line)
                else:
                    buckets["unassigned"].append(line)

        # Assemble string representations
        sections.issue = "\n".join(buckets["issue"]).strip()
        sections.work_performed = "\n".join(buckets["work"]).strip()
        sections.resolution = "\n".join(buckets["resolution"]).strip()
        sections.root_cause = "\n".join(buckets["root_cause"]).strip()
        sections.next_steps = "\n".join(buckets["next_steps"]).strip()

        unassigned_str = "\n".join(buckets["unassigned"]).strip()

        # If no explicit sections were found, smart-allocate unassigned content
        if not sections.work_performed and not sections.issue and not sections.resolution:
            # Entire note is unstructured
            if checked_tasks:
                sections.work_performed = "\n".join(checked_tasks)
                remaining = [l for l in buckets["unassigned"] if l not in checked_tasks]
                sections.issue = "\n".join(remaining).strip() or title
            else:
                sections.work_performed = unassigned_str
        elif unassigned_str:
            if not sections.issue:
                sections.issue = unassigned_str
            elif not sections.work_performed:
                sections.work_performed = unassigned_str
            else:
                sections.work_performed = f"{sections.work_performed}\n\n{unassigned_str}".strip()

        # If resolution is missing but work contains resolved items, fallback smoothly
        if not sections.issue and title:
            sections.issue = title

        return sections

    @classmethod
    def format_client_email(
        cls,
        sections: ParsedTicketSections,
        lang: str = "en",
        include_time: bool = False,
    ) -> tuple[str, str]:
        """Formats client-facing resolution email. Returns (plain_text, rich_html)."""
        client = sections.client_name or ("Client" if lang == "en" else "Client")
        t_ref = f"#{sections.ticket_number}" if sections.ticket_number else ""
        t_title = f" — {sections.title}" if sections.title else ""
        ticket_header = f"{t_ref}{t_title}".strip()
        if not ticket_header:
            ticket_header = "Service Request" if lang == "en" else "Demande de service"

        # Technician name and email signature
        sig_lines = []
        if sections.technician_name:
            sig_lines.append(sections.technician_name)
        if sections.technician_email:
            sig_lines.append(sections.technician_email)
        tech_title = "Support informatique" if lang == "fr" else "IT Support"
        if not sections.technician_name and not sections.technician_email:
            sig_lines.append("Équipe du support informatique" if lang == "fr" else "IT Support Team")
        else:
            sig_lines.append(tech_title)
        sig_block = "\n".join(sig_lines)

        time_info = cls.format_time_logged(sections.elapsed_seconds, lang) if include_time and sections.elapsed_seconds > 0 else ""

        # Main body content
        actions_or_res = sections.resolution or sections.work_performed or (
            "The reported issue has been diagnosed and resolved."
            if lang == "en"
            else "Le problème signalé a été diagnostiqué et résolu avec succès."
        )

        issue_text = sections.issue or sections.title or (
            "Service request assistance" if lang == "en" else "Assistance pour votre demande de service"
        )

        if lang == "fr":
            lines = [
                f"Bonjour {client},",
                "",
                f"Concernant le billet {ticket_header} :",
                "",
                "Description du problème :",
                f"{issue_text}",
                "",
                "Actions effectuées et résolution :",
                f"{actions_or_res}",
            ]
            if sections.next_steps:
                lines.extend([
                    "",
                    "Prochaines étapes pour vous :",
                    f"{sections.next_steps}",
                ])
            if time_info:
                lines.extend([
                    "",
                    f"Temps consacré : {time_info}",
                ])
            lines.extend([
                "",
                "Nous vous invitons à vérifier le bon fonctionnement de votre côté. Pour toute question ou si vous avez besoin d'assistance supplémentaire, n'hésitez pas à répondre directement à ce message.",
                "",
                "Cordialement,",
                sig_block,
            ])
        else:
            lines = [
                f"Hello {client},",
                "",
                f"Regarding Ticket {ticket_header}:",
                "",
                "Summary of Issue:",
                f"{issue_text}",
                "",
                "Actions Taken & Resolution:",
                f"{actions_or_res}",
            ]
            if sections.next_steps:
                lines.extend([
                    "",
                    "Next Steps for You:",
                    f"{sections.next_steps}",
                ])
            if time_info:
                lines.extend([
                    "",
                    f"Time Logged: {time_info}",
                ])
            lines.extend([
                "",
                "Please verify on your end to ensure everything is working as expected. If you have any questions or require further assistance, simply reply directly to this ticket.",
                "",
                "Best regards,",
                sig_block,
            ])

        plain = "\n".join(lines)
        html_body = cls._text_to_rich_html(plain, title=f"Resolution: {ticket_header}")
        return plain, html_body

    @classmethod
    def format_psa_note(
        cls,
        sections: ParsedTicketSections,
        lang: str = "en",
        include_time: bool = True,
    ) -> tuple[str, str]:
        """Formats standardized internal PSA ticket note. Returns (plain_text, rich_html)."""
        t_ref = f"#{sections.ticket_number}" if sections.ticket_number else "N/A"
        client = sections.client_name or "N/A"
        subject = sections.title or "N/A"
        time_info = cls.format_time_logged(sections.elapsed_seconds, lang) if include_time and sections.elapsed_seconds > 0 else None

        tech_parts = []
        if sections.technician_name:
            tech_parts.append(sections.technician_name)
        if sections.technician_email:
            tech_parts.append(f"<{sections.technician_email}>")
        tech_full = " ".join(tech_parts)

        if lang == "fr":
            header_title = f"=== BILLET : {t_ref} | Client : {client} ==="
            lines = [
                header_title,
                f"Objet : {subject}",
            ]
            if tech_full:
                lines.append(f"Technicien : {tech_full}")
            if time_info:
                lines.append(f"Temps consigné : {time_info}")
            lines.extend([
                "=" * len(header_title),
                "",
                "PROBLÈME SIGNALÉ :",
                sections.issue or "Aucune description fournie.",
                "",
                "DÉPANNAGE / TRAVAIL EFFECTUÉ :",
                sections.work_performed or "Travaux effectués selon les notes de dépannage.",
                "",
                "CAUSE RACINE :",
                sections.root_cause or "S/O",
                "",
                "RÉSOLUTION :",
                sections.resolution or sections.work_performed or "Billet résolu avec succès.",
            ])
            if sections.next_steps:
                lines.extend([
                    "",
                    "PROCHAINES ÉTAPES :",
                    sections.next_steps,
                ])
            if tech_full:
                lines.extend([
                    "",
                    f"TECHNICIEN : {tech_full}",
                ])
            lines.append("=" * len(header_title))
        else:
            header_title = f"=== TICKET: {t_ref} | Client: {client} ==="
            lines = [
                header_title,
                f"Subject: {subject}",
            ]
            if tech_full:
                lines.append(f"Technician: {tech_full}")
            if time_info:
                lines.append(f"Time Logged: {time_info}")
            lines.extend([
                "=" * len(header_title),
                "",
                "ISSUE REPORTED:",
                sections.issue or "No description provided.",
                "",
                "WORK PERFORMED / TROUBLESHOOTING:",
                sections.work_performed or "Actions taken per troubleshooting notes.",
                "",
                "ROOT CAUSE:",
                sections.root_cause or "N/A",
                "",
                "RESOLUTION:",
                sections.resolution or sections.work_performed or "Resolved successfully.",
            ])
            if sections.next_steps:
                lines.extend([
                    "",
                    "NEXT STEPS:",
                    sections.next_steps,
                ])
            if tech_full:
                lines.extend([
                    "",
                    f"TECHNICIAN: {tech_full}",
                ])
            lines.append("=" * len(header_title))

        plain = "\n".join(lines)
        html_body = cls._text_to_rich_html(plain, title=header_title)
        return plain, html_body

    @classmethod
    def format_escalation_handover(
        cls,
        sections: ParsedTicketSections,
        lang: str = "en",
        include_time: bool = True,
    ) -> tuple[str, str]:
        """Formats Tier 2/3 escalation handover summary. Returns (plain_text, rich_html)."""
        t_ref = f"#{sections.ticket_number}" if sections.ticket_number else "N/A"
        client = sections.client_name or "N/A"
        subject = sections.title or "N/A"
        time_info = cls.format_time_logged(sections.elapsed_seconds, lang) if include_time and sections.elapsed_seconds > 0 else None

        tech_parts = []
        if sections.technician_name:
            tech_parts.append(sections.technician_name)
        if sections.technician_email:
            tech_parts.append(f"<{sections.technician_email}>")
        tech_full = " ".join(tech_parts)

        if lang == "fr":
            header_title = f"=== TRANSFERT D'ESCALADE : {t_ref} ==="
            lines = [
                header_title,
                f"Client : {client} | Objet : {subject}",
            ]
            if tech_full:
                lines.append(f"Transféré par : {tech_full}")
            if time_info:
                lines.append(f"Temps consacré à ce jour : {time_info}")
            lines.extend([
                "=" * len(header_title),
                "",
                "SITUATION ACTUELLE ET IMPACT :",
                sections.issue or "Détails non spécifiés.",
                "",
                "DÉPANNAGE RÉALISÉ ET PISTES ÉCARTÉES :",
                sections.work_performed or "Dépannage de premier niveau complété.",
                "",
                "CONSTATS ET RECHERCHE DE CAUSE :",
                sections.root_cause or "Non identifiée à ce stade.",
                "",
                "PROCHAINES ACTIONS RECOMMANDÉES :",
                sections.next_steps or sections.resolution or "Prise en charge par le palier supérieur.",
            ])
            if tech_full:
                lines.extend([
                    "",
                    f"TRANSFÉRÉ PAR : {tech_full}",
                ])
            lines.append("=" * len(header_title))
        else:
            header_title = f"=== ESCALATION HANDOVER: {t_ref} ==="
            lines = [
                header_title,
                f"Client: {client} | Subject: {subject}",
            ]
            if tech_full:
                lines.append(f"Escalated by: {tech_full}")
            if time_info:
                lines.append(f"Time Spent So Far: {time_info}")
            lines.extend([
                "=" * len(header_title),
                "",
                "CURRENT SITUATION & IMPACT:",
                sections.issue or "Details not specified.",
                "",
                "TROUBLESHOOTING COMPLETED & RULED OUT:",
                sections.work_performed or "First-level troubleshooting completed.",
                "",
                "FINDINGS & ROOT CAUSE INVESTIGATION:",
                sections.root_cause or "Unidentified at current tier.",
                "",
                "RECOMMENDED NEXT ACTIONS:",
                sections.next_steps or sections.resolution or "Awaiting Tier 2/3 engagement.",
            ])
            if tech_full:
                lines.extend([
                    "",
                    f"ESCALATED BY: {tech_full}",
                ])
            lines.append("=" * len(header_title))

        plain = "\n".join(lines)
        html_body = cls._text_to_rich_html(plain, title=header_title)
        return plain, html_body

    @classmethod
    def build_email_subject(cls, sections: ParsedTicketSections, lang: str = "en") -> str:
        """Builds a concise email subject line from parsed ticket metadata."""
        t_ref = f"#{sections.ticket_number}" if sections.ticket_number else ""
        client = sections.client_name.strip()
        title = sections.title.strip()
        prefix = f"Billet {t_ref}".strip() if lang == "fr" else f"Ticket {t_ref}".strip()
        details = " — ".join(part for part in (client, title) if part)
        if t_ref and details:
            return f"[{prefix}] {details}"
        if t_ref:
            return f"[{prefix}]"
        if details:
            return details
        return "Résumé de billet T-Notes" if lang == "fr" else "T-Notes Ticket Summary"

    @classmethod
    def build_mailto_url(
        cls,
        recipient: str,
        subject: str,
        body: str,
        max_body_chars: int = 1800,
        *,
        cc: str = "",
    ) -> str:
        """Builds a URL-encoded mailto URI bounded for Windows ShellExecuteW limits."""
        clean_recipient = (recipient or "").strip()
        clean_cc = (cc or "").strip()
        norm_body = (body or "").replace("\r\n", "\n").replace("\r", "\n")
        if max_body_chars > 0 and len(norm_body) > max_body_chars:
            suffix = "\n\n[... Full note copied to clipboard - press Ctrl+V to paste ...]"
            cut = max(0, max_body_chars - len(suffix))
            norm_body = norm_body[:cut].rstrip() + suffix
        crlf_body = norm_body.replace("\n", "\r\n")
        enc_recipient = urllib.parse.quote(clean_recipient, safe="@._+-")
        enc_subject = urllib.parse.quote((subject or "").strip(), safe="")
        enc_body = urllib.parse.quote(crlf_body, safe="")
        if clean_cc:
            enc_cc = urllib.parse.quote(clean_cc, safe="@._+-;,")
            return f"mailto:{enc_recipient}?cc={enc_cc}&subject={enc_subject}&body={enc_body}"
        return f"mailto:{enc_recipient}?subject={enc_subject}&body={enc_body}"

    @classmethod
    def format_active_ticket_email(
        cls,
        ticket: dict,
        technician_name: str = "",
        technician_email: str = "",
        lang: str = "en",
    ) -> tuple[str, str, str]:
        """Parses an active ticket into (subject, plain_body, rich_html) ready for email dispatch."""
        sections = cls.parse_ticket(
            ticket,
            technician_name=technician_name,
            technician_email=technician_email,
        )
        subject = cls.build_email_subject(sections, lang=lang)
        plain, rich_html = cls.format_psa_note(sections, lang=lang, include_time=True)
        return subject, plain, rich_html

    @classmethod
    def _text_to_rich_html(cls, plain_text: str, title: str = "") -> str:
        """Converts formatted summary plain text into clean, styled HTML with readable styling."""
        escaped = html.escape(plain_text)
        # Convert section headers (uppercase lines ending with colon or starting with ===)
        lines = escaped.split("\n")
        formatted_lines = []
        in_pre = False

        for line in lines:
            if line.startswith("===") and line.endswith("==="):
                formatted_lines.append(f'<div style="font-weight: bold; color: #007acc; font-size: 13px; margin: 8px 0;">{line}</div>')
            elif line.isupper() and line.endswith(":") and len(line) > 3:
                formatted_lines.append(f'<div style="font-weight: bold; color: #4ec9b0; margin-top: 10px; margin-bottom: 2px;">{line}</div>')
            elif line.startswith("- [x]") or line.startswith("- [✔]"):
                formatted_lines.append(f'<div style="color: #4ec9b0; padding-left: 12px;">☑ {line[5:].strip()}</div>')
            elif line.startswith("- [ ]"):
                formatted_lines.append(f'<div style="color: #dcdcaa; padding-left: 12px;">☐ {line[5:].strip()}</div>')
            elif line.startswith("• "):
                formatted_lines.append(f'<div style="padding-left: 12px;">• {line[2:].strip()}</div>')
            elif line.strip() == "":
                formatted_lines.append('<div style="height: 6px;"></div>')
            else:
                formatted_lines.append(f'<div>{line}</div>')

        content = "\n".join(formatted_lines)
        return f'<div style="font-family: -apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Consolas, sans-serif; font-size: 12px; line-height: 1.4; color: #cccccc;">{content}</div>'

