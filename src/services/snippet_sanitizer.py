"""Pure-Python HTML snippet sanitization for History cards and drawer previews."""

from __future__ import annotations

import html
import re

_SNIPPET_START_DEFAULT = "\x01"
_SNIPPET_END_DEFAULT = "\x02"

_ARCHIVE_AUDIT_FULL_RE = re.compile(
    r'<div\s+class=["\']ticket-archive-audit["\'].*?</div>\s*</div>',
    re.IGNORECASE | re.DOTALL,
)
_ARCHIVE_AUDIT_TRUNC_RE = re.compile(
    r'<div\s+class=["\']ticket-archive-audit["\'].*$',
    re.IGNORECASE | re.DOTALL,
)
_HEAD_STYLE_SCRIPT_FULL_RE = re.compile(
    r"<(?:head|style|script)\b[^>]*>.*?</(?:head|style|script)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_LEADING_ORPHAN_CLOSE_BLOCK_RE = re.compile(
    r"^.*?</(?:head|style|script)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_TRAILING_UNCLOSED_BLOCK_RE = re.compile(
    r"<(?:head|style|script)\b.*$",
    re.IGNORECASE | re.DOTALL,
)
_HTML_COMMENT_FULL_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_HTML_COMMENT_TRUNC_RE = re.compile(r"<!--.*$", re.DOTALL)
_DOCTYPE_RE = re.compile(r"<!DOCTYPE[^>]*>?", re.IGNORECASE)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*(?:>|$)", re.IGNORECASE)
_TASK_LINK_RE = re.compile(
    r'<a\b[^>]*href=["\']?task://toggle[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_TASK_LINK_OPEN_TRUNC_RE = re.compile(
    r'<a\b[^>]*href=["\']?task://toggle[^>]*(?:>|$)',
    re.IGNORECASE,
)
_BLOCK_BREAK_TAG_RE = re.compile(
    r"</?(?:p|div|br|hr|li|tr|td|th|h[1-6]|ul|ol|table|thead|tbody|blockquote|pre)\b[^>]*>",
    re.IGNORECASE,
)
_LEADING_ATTR_FRAGMENT_RE = re.compile(
    r'^[^<]{0,240}?(?:style|href|src|class|margin-top|margin-bottom|-qt-block-indent|text-indent|font-family|font-size|white-space)\s*[:=][^<]*?>',
    re.IGNORECASE,
)
_KNOWN_HTML_TAG_RE = re.compile(
    r"</?(?:html|head|meta|style|script|body|p|div|span|br|hr|ul|ol|li|h[1-6]|table|thead|tbody|tr|td|th|img|a|strong|b|em|i|u|s|code|pre|font|blockquote|label|input|section|article|header|footer|nav|mark)\b[^>]*>",
    re.IGNORECASE,
)
_XML_NS_TAG_RE = re.compile(r"</?[a-z]+:[a-z]+\b[^>]*>", re.IGNORECASE)
_TRAILING_UNCLOSED_HTML_TAG_RE = re.compile(
    r"</?(?:html|head|meta|style|script|body|p|div|span|br|hr|ul|ol|li|h[1-6]|table|thead|tbody|tr|td|th|img|a|strong|b|em|i|u|s|code|pre|font|blockquote|label|input|section|article|header|footer|nav|mark|!DOCTYPE)\b[^>]*$",
    re.IGNORECASE,
)
_TRAILING_GENERIC_UNCLOSED_TAG_RE = re.compile(
    r"</?[a-zA-Z!][a-zA-Z0-9:_-]*(?:\s[^>]*)?$"
)


def _strip_html_to_plain_core(raw_text: str) -> str:
    """Strip Qt/ticket HTML markup and truncated tag fragments while keeping non-HTML angle literals."""
    if not raw_text:
        return ""

    cleaned = _ARCHIVE_AUDIT_FULL_RE.sub(" ", raw_text)
    cleaned = _ARCHIVE_AUDIT_TRUNC_RE.sub(" ", cleaned)
    cleaned = _HEAD_STYLE_SCRIPT_FULL_RE.sub(" ", cleaned)
    cleaned = _LEADING_ORPHAN_CLOSE_BLOCK_RE.sub(" ", cleaned)
    cleaned = _TRAILING_UNCLOSED_BLOCK_RE.sub(" ", cleaned)
    cleaned = _HTML_COMMENT_FULL_RE.sub(" ", cleaned)
    cleaned = _HTML_COMMENT_TRUNC_RE.sub(" ", cleaned)
    cleaned = _DOCTYPE_RE.sub(" ", cleaned)
    cleaned = _IMG_TAG_RE.sub(" [Image] ", cleaned)
    cleaned = _TASK_LINK_RE.sub(r"\1", cleaned)
    cleaned = _TASK_LINK_OPEN_TRUNC_RE.sub(" ", cleaned)
    cleaned = _LEADING_ATTR_FRAGMENT_RE.sub(" ", cleaned)
    cleaned = _BLOCK_BREAK_TAG_RE.sub(" ", cleaned)
    cleaned = _KNOWN_HTML_TAG_RE.sub("", cleaned)
    cleaned = _XML_NS_TAG_RE.sub("", cleaned)
    cleaned = _TRAILING_UNCLOSED_HTML_TAG_RE.sub("", cleaned)
    cleaned = _TRAILING_GENERIC_UNCLOSED_TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = cleaned.replace("\xa0", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _truncate_word_boundary(text: str, max_len: int) -> str:
    """Truncate text cleanly at a word boundary and append ellipsis."""
    if max_len <= 0 or len(text) <= max_len:
        return text
    if max_len == 1:
        return "…"
    limit = max_len - 1
    slice_part = text[:limit]
    last_space = slice_part.rfind(" ")
    if last_space >= max(1, limit // 2):
        slice_part = slice_part[:last_space]
    slice_part = slice_part.rstrip(" ,;:-")
    if not slice_part:
        slice_part = text[:limit].rstrip()
    return f"{slice_part}…"


def sanitize_preview_snippet(text: str, max_len: int = 160) -> str:
    """Sanitize rich HTML or plain text into a clean single-line preview snippet."""
    if not text:
        return ""
    cleaned = text.replace(_SNIPPET_START_DEFAULT, "").replace(_SNIPPET_END_DEFAULT, "")
    cleaned = _strip_html_to_plain_core(cleaned)
    if not cleaned:
        return ""
    if max_len is not None and max_len > 0:
        cleaned = _truncate_word_boundary(cleaned, max_len)
    return cleaned


def sanitize_snippet_html(
    raw_snippet: str,
    *,
    start_marker: str = _SNIPPET_START_DEFAULT,
    end_marker: str = _SNIPPET_END_DEFAULT,
    max_len: int | None = None,
) -> str:
    """Sanitize an FTS5 snippet while preserving highlight markers and escaping plain angle literals."""
    if not raw_snippet:
        return ""

    # Preserve sentinels across HTML stripping by ensuring they don't break tag regexes.
    cleaned = _strip_html_to_plain_core(raw_snippet)
    if not cleaned:
        return ""

    if max_len is not None and max_len > 0 and len(cleaned) > max_len:
        # Strip sentinels if truncation would split inside a marker pair, or truncate safely.
        plain_len = len(cleaned.replace(start_marker, "").replace(end_marker, ""))
        if plain_len > max_len:
            truncated = _truncate_word_boundary(
                cleaned.replace(start_marker, "").replace(end_marker, ""),
                max_len,
            )
            return html.escape(truncated)

    # Balance orphaned highlight markers if FTS snippet window sliced mid-match
    if start_marker and end_marker:
        starts = cleaned.count(start_marker)
        ends = cleaned.count(end_marker)
        if starts > ends:
            cleaned = cleaned + (end_marker * (starts - ends))
        elif ends > starts:
            cleaned = (start_marker * (ends - starts)) + cleaned

    escaped = html.escape(cleaned)
    if start_marker and end_marker:
        escaped = escaped.replace(start_marker, "<b>").replace(end_marker, "</b>")
    return escaped
