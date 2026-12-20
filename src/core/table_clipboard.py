"""Pure-Python table HTML sanitizer, TSV/Markdown parser, and clipboard exporters."""

from __future__ import annotations

from dataclasses import dataclass
import html
from html.parser import HTMLParser
import re
from typing import Optional

_START_END_FRAGMENT_RE = re.compile(
    r"<!--StartFragment-->(.*?)<!--EndFragment-->",
    re.IGNORECASE | re.DOTALL,
)
_MD_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")
_SAFE_HREF_RE = re.compile(r"^https?://", re.IGNORECASE)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_BLOCK_SEP_TAGS = frozenset({"p", "div"})
_IGNORED_SUBTREE_TAGS = frozenset({"style", "script", "colgroup"})
_ALLOWED_INLINE_TAGS = frozenset({"b", "strong", "i", "em", "u", "code"})
_INLINE_TAG_MAP = {"strong": "b", "em": "i"}


@dataclass(frozen=True)
class ParsedTable:
    """Normalized table structure ready for T-Notes dark HTML rendering."""

    rows: list[list[str]]
    html_rows: list[list[str]]
    has_header: bool
    col_count: int


def build_empty_table(
    rows: int,
    cols: int,
    *,
    has_header: bool = True,
) -> ParsedTable:
    """Creates a uniform empty ParsedTable with clamped dimensions (>= 1x1)."""
    r_count = max(1, int(rows))
    c_count = max(1, int(cols))
    plain_rows = [["" for _ in range(c_count)] for _ in range(r_count)]
    html_rows = [["" for _ in range(c_count)] for _ in range(r_count)]
    return ParsedTable(
        rows=plain_rows,
        html_rows=html_rows,
        has_header=bool(has_header),
        col_count=c_count,
    )


def _normalize_cell_plain(text: str) -> str:
    """Normalizes non-breaking spaces and CRLF while preserving meaningful line breaks."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    # Collapse accidental triple+ blank lines from Word/Outlook <p> wrappers
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _normalize_cell_html(fragment: str) -> str:
    """Trims leading/trailing <br> and whitespace from sanitized cell HTML."""
    cleaned = fragment.replace("\xa0", " ").strip()
    cleaned = re.sub(r"^(?:\s*<br\s*/?>\s*)+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:\s*<br\s*/?>\s*)+$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:<br\s*/?>\s*){3,}", "<br><br>", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _normalize_rows(
    plain_rows: list[list[str]],
    html_rows: list[list[str]],
) -> tuple[list[list[str]], list[list[str]], int]:
    """Pads ragged rows so every row matches the maximum column count."""
    col_count = max((len(r) for r in plain_rows), default=0)
    if col_count == 0:
        return [], [], 0
    norm_plain: list[list[str]] = []
    norm_html: list[list[str]] = []
    for p_row, h_row in zip(plain_rows, html_rows):
        padded_p = list(p_row) + [""] * (col_count - len(p_row))
        padded_h = list(h_row) + [""] * (col_count - len(h_row))
        norm_plain.append(padded_p)
        norm_html.append(padded_h)
    return norm_plain, norm_html, col_count


class _InlineCellSanitizer(HTMLParser):
    """Strips unsafe tags, mso-* styles, and dark/light colors while keeping basic inline markup."""

    def __init__(self, *, for_external: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self._for_external = for_external
        self._skip_depth = 0
        self._parts: list[str] = []
        self._open_tags: list[str] = []
        self._anchor_stack: list[bool] = []

    def get_html(self) -> str:
        # Close any unclosed allowed tags cleanly
        while self._open_tags:
            self._parts.append(f"</{self._open_tags.pop()}>")
        return _normalize_cell_html("".join(self._parts))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in _IGNORED_SUBTREE_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "br":
            self._parts.append("<br>")
            return
        if t in _BLOCK_SEP_TAGS:
            if self._parts and not self._parts[-1].endswith("<br>"):
                self._parts.append("<br>")
            return
        if t in _ALLOWED_INLINE_TAGS:
            out_tag = _INLINE_TAG_MAP.get(t, t)
            self._parts.append(f"<{out_tag}>")
            self._open_tags.append(out_tag)
            return
        if t == "a":
            attr_map = {k.lower(): (v or "").strip() for k, v in attrs}
            href = attr_map.get("href", "")
            if href and _SAFE_HREF_RE.match(href):
                safe_href = html.escape(href, quote=True)
                if self._for_external:
                    self._parts.append(f'<a href="{safe_href}">')
                else:
                    self._parts.append(
                        f'<a href="{safe_href}" style="color:#38bdf8; text-decoration:underline;">'
                    )
                self._open_tags.append("a")
                self._anchor_stack.append(True)
            else:
                self._anchor_stack.append(False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "br" and self._skip_depth == 0:
            self._parts.append("<br>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _IGNORED_SUBTREE_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in _BLOCK_SEP_TAGS:
            if self._parts and not self._parts[-1].endswith("<br>"):
                self._parts.append("<br>")
            return
        if t == "a":
            if self._anchor_stack:
                opened = self._anchor_stack.pop()
                if opened and "a" in self._open_tags:
                    self._close_until("a")
            return
        if t in _ALLOWED_INLINE_TAGS:
            out_tag = _INLINE_TAG_MAP.get(t, t)
            if out_tag in self._open_tags:
                self._close_until(out_tag)

    def _close_until(self, target: str) -> None:
        while self._open_tags:
            top = self._open_tags.pop()
            self._parts.append(f"</{top}>")
            if top == target:
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        self._parts.append(html.escape(data, quote=False))


def _sanitize_inline_cell_html(raw_cell_html: str, *, for_external: bool = False) -> str:
    if not raw_cell_html:
        return ""
    parser = _InlineCellSanitizer(for_external=for_external)
    parser.feed(raw_cell_html)
    parser.close()
    return parser.get_html()


class _FirstTableParser(HTMLParser):
    """Parses only the first top-level <table> from HTML/CF_HTML fragments."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.done: bool = False
        self.found_table: bool = False
        self.is_tnotes_tagged: bool = False
        self.table_depth: int = 0
        self.in_thead: bool = False
        self.skip_depth: int = 0
        self.in_row: bool = False
        self.in_cell: bool = False
        self.cell_colspan: int = 1
        self.cell_is_th: bool = False
        self.cell_plain_parts: list[str] = []
        self.cell_html_parts: list[str] = []
        self.cell_tag_stack: list[str] = []
        self.cell_anchor_stack: list[bool] = []
        self.cur_plain_row: list[str] = []
        self.cur_html_row: list[str] = []
        self.cur_row_has_header: bool = False
        self.plain_rows: list[list[str]] = []
        self.html_rows: list[list[str]] = []
        self.row_header_flags: list[bool] = []

    def _emit_cell_sep(self) -> None:
        if self.cell_plain_parts and not self.cell_plain_parts[-1].endswith("\n"):
            self.cell_plain_parts.append("\n")
        if self.cell_html_parts and not self.cell_html_parts[-1].endswith("<br>"):
            self.cell_html_parts.append("<br>")

    def _flush_cell(self) -> None:
        if not self.in_cell:
            return
        while self.cell_tag_stack:
            self.cell_html_parts.append(f"</{self.cell_tag_stack.pop()}>")
        plain = _normalize_cell_plain("".join(self.cell_plain_parts))
        cell_html = _normalize_cell_html("".join(self.cell_html_parts))
        self.cur_plain_row.append(plain)
        self.cur_html_row.append(cell_html)
        if self.cell_colspan > 1:
            for _ in range(self.cell_colspan - 1):
                self.cur_plain_row.append("")
                self.cur_html_row.append("")
        if self.cell_is_th or self.in_thead:
            self.cur_row_has_header = True
        self.in_cell = False
        self.cell_plain_parts = []
        self.cell_html_parts = []
        self.cell_tag_stack = []
        self.cell_anchor_stack = []
        self.cell_colspan = 1
        self.cell_is_th = False

    def _flush_row(self) -> None:
        if not self.in_row:
            return
        if self.in_cell:
            self._flush_cell()
        if self.cur_plain_row:
            self.plain_rows.append(self.cur_plain_row)
            self.html_rows.append(self.cur_html_row)
            self.row_header_flags.append(self.cur_row_has_header)
        self.in_row = False
        self.cur_plain_row = []
        self.cur_html_row = []
        self.cur_row_has_header = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self.done:
            return
        t = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}

        if t == "table":
            if not self.found_table:
                self.found_table = True
                self.table_depth = 1
                self.is_tnotes_tagged = "data-tnotes-table" in attr_map
            else:
                self.table_depth += 1
            return

        if not self.found_table or self.table_depth != 1:
            return

        if t in _IGNORED_SUBTREE_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return

        if t == "thead":
            self.in_thead = True
            return
        if t == "tr":
            if self.in_row:
                self._flush_row()
            self.in_row = True
            self.cur_plain_row = []
            self.cur_html_row = []
            self.cur_row_has_header = self.in_thead
            return
        if t in ("td", "th"):
            if not self.in_row:
                self.in_row = True
                self.cur_plain_row = []
                self.cur_html_row = []
                self.cur_row_has_header = self.in_thead
            if self.in_cell:
                self._flush_cell()
            self.in_cell = True
            self.cell_is_th = t == "th"
            try:
                span = int(attr_map.get("colspan", "1") or "1")
            except ValueError:
                span = 1
            self.cell_colspan = max(1, min(50, span))
            self.cell_plain_parts = []
            self.cell_html_parts = []
            self.cell_tag_stack = []
            self.cell_anchor_stack = []
            return

        if not self.in_cell:
            return

        if t == "br":
            self.cell_plain_parts.append("\n")
            self.cell_html_parts.append("<br>")
            return
        if t in _BLOCK_SEP_TAGS:
            self._emit_cell_sep()
            return
        if t in _ALLOWED_INLINE_TAGS:
            out_tag = _INLINE_TAG_MAP.get(t, t)
            self.cell_html_parts.append(f"<{out_tag}>")
            self.cell_tag_stack.append(out_tag)
            return
        if t == "a":
            href = attr_map.get("href", "")
            if href and _SAFE_HREF_RE.match(href):
                safe_href = html.escape(href, quote=True)
                self.cell_html_parts.append(
                    f'<a href="{safe_href}" style="color:#38bdf8; text-decoration:underline;">'
                )
                self.cell_tag_stack.append("a")
                self.cell_anchor_stack.append(True)
            else:
                self.cell_anchor_stack.append(False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if self.done or not self.found_table or self.table_depth != 1 or self.skip_depth > 0:
            return
        t = tag.lower()
        if t in ("td", "th"):
            self.handle_starttag(tag, attrs)
            self._flush_cell()
            return
        if t == "br" and self.in_cell:
            self.cell_plain_parts.append("\n")
            self.cell_html_parts.append("<br>")

    def handle_endtag(self, tag: str) -> None:
        if self.done or not self.found_table:
            return
        t = tag.lower()
        if t == "table":
            if self.table_depth == 1:
                self._flush_row()
                self.table_depth = 0
                self.done = True
            elif self.table_depth > 1:
                self.table_depth -= 1
            return

        if self.table_depth != 1:
            return
        if t in _IGNORED_SUBTREE_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        if t == "thead":
            self.in_thead = False
            return
        if t in ("td", "th"):
            self._flush_cell()
            return
        if t == "tr":
            self._flush_row()
            return
        if not self.in_cell:
            return
        if t in _BLOCK_SEP_TAGS:
            self._emit_cell_sep()
            return
        if t == "a":
            if self.cell_anchor_stack:
                opened = self.cell_anchor_stack.pop()
                if opened and "a" in self.cell_tag_stack:
                    self._close_cell_tag("a")
            return
        if t in _ALLOWED_INLINE_TAGS:
            out_tag = _INLINE_TAG_MAP.get(t, t)
            if out_tag in self.cell_tag_stack:
                self._close_cell_tag(out_tag)

    def _close_cell_tag(self, target: str) -> None:
        while self.cell_tag_stack:
            top = self.cell_tag_stack.pop()
            self.cell_html_parts.append(f"</{top}>")
            if top == target:
                break

    def handle_data(self, data: str) -> None:
        if (
            self.done
            or not self.found_table
            or self.table_depth != 1
            or self.skip_depth > 0
            or not self.in_cell
            or not data
        ):
            return
        self.cell_plain_parts.append(data)
        self.cell_html_parts.append(html.escape(data, quote=False))


def parse_and_sanitize_html_table(raw_html: str) -> Optional[ParsedTable]:
    """Parses and sanitizes the first top-level HTML <table> from Excel/Word/Outlook/web clipboard."""
    if not raw_html or "<table" not in raw_html.lower():
        return None

    frag_match = _START_END_FRAGMENT_RE.search(raw_html)
    source = frag_match.group(1) if frag_match else raw_html

    parser = _FirstTableParser()
    parser.feed(source)
    parser.close()
    if parser.in_row:
        parser._flush_row()

    if not parser.found_table or not parser.plain_rows:
        return None

    plain_rows, html_rows, col_count = _normalize_rows(parser.plain_rows, parser.html_rows)
    if not plain_rows or col_count == 0:
        return None

    total_cells = sum(len(r) for r in plain_rows)
    if total_cells < 2 and not parser.is_tnotes_tagged:
        return None

    has_header = bool(parser.row_header_flags[0]) if parser.row_header_flags else False
    return ParsedTable(
        rows=plain_rows,
        html_rows=html_rows,
        has_header=has_header,
        col_count=col_count,
    )


def _split_markdown_row(line: str) -> list[str]:
    """Splits a Markdown pipe table row while honoring escaped \\| pipes."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]

    cells: list[str] = []
    cur: list[str] = []
    i = 0
    length = len(stripped)
    while i < length:
        ch = stripped[i]
        if ch == "\\" and i + 1 < length and stripped[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def _is_markdown_separator_line(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped:
        return False
    has_outer_pipes = stripped.startswith("|") or stripped.endswith("|")
    cells = _split_markdown_row(stripped)
    if not cells:
        return False
    if not has_outer_pipes and len(cells) < 2:
        return False
    return all(bool(_MD_SEP_CELL_RE.fullmatch(cell.replace(" ", ""))) for cell in cells)


def _parse_markdown_pipe_table(lines: list[str]) -> Optional[ParsedTable]:
    if len(lines) < 2:
        return None
    if "|" not in lines[0] or not _is_markdown_separator_line(lines[1]):
        return None

    raw_rows = [_split_markdown_row(lines[0])]
    for line in lines[2:]:
        if "|" not in line:
            return None
        raw_rows.append(_split_markdown_row(line))

    col_count = max(len(r) for r in raw_rows)
    if len(raw_rows) < 2 and col_count < 2:
        return None

    html_rows = [[html.escape(cell) for cell in row] for row in raw_rows]
    norm_plain, norm_html, norm_cols = _normalize_rows(raw_rows, html_rows)
    if not norm_plain or norm_cols == 0:
        return None
    return ParsedTable(
        rows=norm_plain,
        html_rows=norm_html,
        has_header=True,
        col_count=norm_cols,
    )


def _parse_tsv_table(lines: list[str]) -> Optional[ParsedTable]:
    if len(lines) < 2:
        return None

    # Reject indented code blocks (tabs only at line start)
    lines_with_tab = [ln for ln in lines if "\t" in ln]
    if len(lines_with_tab) < 2:
        return None
    internal_tab_lines = [ln for ln in lines_with_tab if "\t" in ln.lstrip("\t")]
    if len(internal_tab_lines) < 2:
        return None

    # Require most non-empty lines to be tab-delimited so prose with a stray tab is never hijacked
    if len(lines_with_tab) < max(2, len(lines) - 0):
        return None

    split_rows = [[cell.strip() for cell in ln.split("\t")] for ln in lines]
    col_counts: dict[int, int] = {}
    for row in split_rows:
        if len(row) >= 2:
            col_counts[len(row)] = col_counts.get(len(row), 0) + 1
    if not col_counts or max(col_counts.values()) < 2:
        return None

    html_rows = [[html.escape(cell) for cell in row] for row in split_rows]
    norm_plain, norm_html, norm_cols = _normalize_rows(split_rows, html_rows)
    if not norm_plain or norm_cols < 2:
        return None
    return ParsedTable(
        rows=norm_plain,
        html_rows=norm_html,
        has_header=False,
        col_count=norm_cols,
    )


def parse_plain_text_table(raw_text: str) -> Optional[ParsedTable]:
    """Parses a Markdown pipe table or TSV block into a ParsedTable; returns None for prose."""
    if not raw_text:
        return None
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln for ln in normalized.split("\n") if ln.strip() != ""]
    if len(lines) < 2:
        return None

    md_table = _parse_markdown_pipe_table(lines)
    if md_table is not None:
        return md_table
    return _parse_tsv_table(lines)


def _format_cell_inner_html(plain: str, sanitized_html: str) -> str:
    if sanitized_html:
        return sanitized_html
    if plain:
        return html.escape(plain).replace("\n", "<br>")
    return "&nbsp;"


def render_tnotes_table_html(table: ParsedTable) -> str:
    """Renders a ParsedTable using T-Notes Cyber Neon Aurora dark-mode HTML."""
    parts: list[str] = [
        '<table data-tnotes-table="1" cellspacing="0" cellpadding="6" '
        'style="border-collapse:collapse; border:1px solid #334155; '
        'background-color:#111827; color:#F1F5F9; margin:6px 0;">'
    ]
    for r_idx, row in enumerate(table.rows):
        h_row = table.html_rows[r_idx] if r_idx < len(table.html_rows) else [""] * len(row)
        is_hdr = table.has_header and r_idx == 0
        parts.append("<tr>")
        for c_idx in range(table.col_count):
            plain = row[c_idx] if c_idx < len(row) else ""
            raw_h = h_row[c_idx] if c_idx < len(h_row) else ""
            inner = _format_cell_inner_html(plain, raw_h)
            if is_hdr:
                parts.append(
                    '<th style="background-color:#1E293B; color:#38F9FF; font-weight:bold; '
                    'border:1px solid #475569; padding:6px 10px;">'
                    f"{inner}</th>"
                )
            else:
                parts.append(
                    '<td style="border:1px solid #334155; padding:6px 10px;">'
                    f"{inner}</td>"
                )
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def render_external_html_table(
    rows: list[list[str]],
    *,
    has_header: bool = True,
    html_rows: Optional[list[list[str]]] = None,
) -> str:
    """Renders light-mode-safe HTML suitable for pasting into Word, Outlook, Teams, or PSA tools."""
    if not rows:
        return ""
    col_count = max((len(r) for r in rows), default=0)
    if col_count == 0:
        return ""

    parts: list[str] = [
        '<table cellspacing="0" cellpadding="6" '
        'style="border-collapse:collapse; border:1px solid #CBD5E1; '
        'background-color:#FFFFFF; color:#1E293B;">'
    ]
    for r_idx, row in enumerate(rows):
        h_row = html_rows[r_idx] if (html_rows is not None and r_idx < len(html_rows)) else None
        is_hdr = has_header and r_idx == 0
        parts.append("<tr>")
        for c_idx in range(col_count):
            plain = row[c_idx] if c_idx < len(row) else ""
            sanitized_inline = ""
            if h_row is not None and c_idx < len(h_row) and h_row[c_idx]:
                sanitized_inline = _sanitize_inline_cell_html(h_row[c_idx], for_external=True)
            inner = _format_cell_inner_html(plain, sanitized_inline)
            if is_hdr:
                parts.append(
                    '<th style="background-color:#F1F5F9; color:#1E293B; font-weight:bold; '
                    'border:1px solid #CBD5E1; padding:6px 10px; text-align:left;">'
                    f"{inner}</th>"
                )
            else:
                parts.append(
                    '<td style="background-color:#FFFFFF; color:#1E293B; '
                    'border:1px solid #CBD5E1; padding:6px 10px;">'
                    f"{inner}</td>"
                )
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def render_tsv_table(rows: list[list[str]]) -> str:
    """Renders rows as tab-separated values for clean 1:1 Excel and Google Sheets paste."""
    if not rows:
        return ""
    col_count = max((len(r) for r in rows), default=0)
    out_lines: list[str] = []
    for row in rows:
        cells: list[str] = []
        for c_idx in range(col_count):
            val = row[c_idx] if c_idx < len(row) else ""
            flat = val.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
            flat = re.sub(r" {2,}", " ", flat).strip()
            cells.append(flat)
        out_lines.append("\t".join(cells))
    return "\n".join(out_lines)


def render_markdown_table(rows: list[list[str]]) -> str:
    """Renders rows as a GitHub-flavored Markdown pipe table."""
    if not rows:
        return ""
    col_count = max((len(r) for r in rows), default=0)
    if col_count == 0:
        return ""

    def _fmt_md_cell(val: str) -> str:
        clean = val.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").strip()
        clean = clean.replace("|", r"\|").replace("\n", "<br>")
        return clean

    header = [_fmt_md_cell(rows[0][c] if c < len(rows[0]) else "") for c in range(col_count)]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in range(col_count)) + " |",
    ]
    for row in rows[1:]:
        vals = [_fmt_md_cell(row[c] if c < len(row) else "") for c in range(col_count)]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)
