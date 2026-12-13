from dataclasses import dataclass, field
import re
from typing import Optional

IMAGE_URI_RE = re.compile(
    r"image://local/[0-9a-fA-F-]+(?:\.[a-zA-Z0-9]+)?",
    re.IGNORECASE,
)
TASK_LINK_RE = re.compile(r"task://toggle[^\s]*")
CHECKLIST_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?\[([ xX✓✔])\]\s+(.+)$", re.MULTILINE)
TRIAGE_PILL_RE = re.compile(
    r"\b(PASS|FAIL|WARN|INFO|RESOLVED|BLOCKED|WAITING|P1|VIP)\b"
)


@dataclass(frozen=True)
class TicketContextRequest:
    """Raw snapshot captured synchronously on the UI thread."""
    ticket_id: str
    title: str
    plain_text: str
    selection_text: str = ""
    selection_start: int = 0
    selection_end: int = 0
    elapsed_seconds: int = 0
    split_pane_title: str = ""
    split_pane_text: str = ""
    last_m365_summary: str = ""


@dataclass(frozen=True)
class TicketContext:
    """Normalized, sanitized context shared across T-Notes AI & offline services."""
    ticket_id: str
    title: str
    clean_text: str
    selection_text: str
    selection_start: int
    selection_end: int
    entities: dict[str, list[str]] = field(default_factory=dict)
    triage_pills: tuple[str, ...] = ()
    checklist_done: tuple[str, ...] = ()
    checklist_open: tuple[str, ...] = ()
    elapsed_minutes: int = 0
    split_pane_title: str = ""
    split_pane_clean_text: str = ""
    last_m365_summary: str = ""

    def preserved_tokens(self) -> list[str]:
        """Flat deduplicated list of technical literals that must stay verbatim."""
        ordered: list[str] = []
        seen: set[str] = set()
        for key in (
            "emails",
            "upns",
            "guids",
            "ips",
            "ipv4s",
            "tickets",
            "ticket_ids",
            "urls",
        ):
            for item in self.entities.get(key, []):
                if item not in seen:
                    seen.add(item)
                    ordered.append(item)
        return ordered

    def to_translation_window(self, radius: int = 800) -> str:
        """Compact surrounding window for fast FR->EN disambiguation."""
        if not self.clean_text:
            return f"Ticket: {self.title}" if self.title else ""
        before = self.clean_text[max(0, self.selection_start - radius) : self.selection_start]
        after = self.clean_text[
            self.selection_end : min(len(self.clean_text), self.selection_end + radius)
        ]
        parts = [f"Ticket: {self.title}"]
        if self.triage_pills:
            parts.append(f"Status Pills: {', '.join(self.triage_pills)}")
        parts.append(f"---\n{before}[SELECTED TEXT]{after}")
        return "\n".join(parts).strip()

    def to_summary_block(self, max_body_chars: int = 4500) -> str:
        """Structured ticket digest sized for local 4K-16K Ollama context."""
        body = self.clean_text
        if len(body) > max_body_chars:
            head = body[: max_body_chars // 2]
            tail = body[-(max_body_chars // 2) :]
            body = f"{head}\n...[truncated middle]...\n{tail}"

        lines = [
            f"Ticket Title: {self.title or 'Untitled'}",
            f"Billable Time: {self.elapsed_minutes} min",
        ]
        if self.triage_pills:
            lines.append(f"Triage Pills: {', '.join(self.triage_pills)}")
        if self.entities:
            flat_entities = ", ".join(self.preserved_tokens()[:20])
            if flat_entities:
                lines.append(f"Detected Entities: {flat_entities}")
        if self.checklist_done:
            lines.append("Completed Checklist Items:\n- " + "\n- ".join(self.checklist_done))
        if self.checklist_open:
            lines.append("Open Checklist Items:\n- " + "\n- ".join(self.checklist_open))
        if self.last_m365_summary:
            lines.append(f"Latest M365 Diagnostic:\n{self.last_m365_summary[:1000]}")
        lines.append(f"Ticket Notes:\n{body}")
        if self.split_pane_clean_text:
            lines.append(
                f"Reference Split Pane ({self.split_pane_title}):\n"
                f"{self.split_pane_clean_text[:1200]}"
            )
        return "\n\n".join(lines).strip()


class TicketContextBuilder:
    def __init__(self, tech_tools_service=None) -> None:
        self._tech_tools = tech_tools_service

    def build(self, req: TicketContextRequest) -> TicketContext:
        clean_text = self._sanitize(req.plain_text)
        clean_split = self._sanitize(req.split_pane_text)

        # Keep selection bounds aligned when text contains image:// URIs
        sel_start, sel_end = self._remap_selection(
            clean_text, req.selection_text, req.selection_start, req.selection_end
        )

        done: list[str] = []
        open_items: list[str] = []
        for mark, label in CHECKLIST_LINE_RE.findall(clean_text):
            cleaned_label = label.strip()
            if mark.strip():
                done.append(cleaned_label)
            else:
                open_items.append(cleaned_label)

        pills = tuple(dict.fromkeys(TRIAGE_PILL_RE.findall(clean_text)))
        entities = self._extract_entities(f"{req.title}\n{clean_text}")

        return TicketContext(
            ticket_id=req.ticket_id,
            title=req.title.strip(),
            clean_text=clean_text,
            selection_text=req.selection_text,
            selection_start=sel_start,
            selection_end=sel_end,
            entities=entities,
            triage_pills=pills,
            checklist_done=tuple(done),
            checklist_open=tuple(open_items),
            elapsed_minutes=max(0, round(req.elapsed_seconds / 60)),
            split_pane_title=req.split_pane_title.strip(),
            split_pane_clean_text=clean_split,
            last_m365_summary=req.last_m365_summary.strip(),
        )

    @staticmethod
    def _sanitize(text: str) -> str:
        if not text:
            return ""
        text = IMAGE_URI_RE.sub("[image]", text)
        text = TASK_LINK_RE.sub("", text)
        return text

    @staticmethod
    def _remap_selection(
        clean_text: str, selection: str, raw_start: int, raw_end: int
    ) -> tuple[int, int]:
        if not selection:
            return 0, 0
        idx = clean_text.find(selection, max(0, raw_start - 200))
        if idx == -1:
            idx = clean_text.find(selection)
        if idx != -1:
            return idx, idx + len(selection)
        return min(raw_start, len(clean_text)), min(raw_end, len(clean_text))

    def _extract_entities(self, text: str) -> dict[str, list[str]]:
        if self._tech_tools is not None and hasattr(self._tech_tools, "extract_entities"):
            return self._tech_tools.extract_entities(text)
        return {}