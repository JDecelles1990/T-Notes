"""Pure-Python Regex Find, Log-Line Extraction & Safe Replacement engine.

Contains zero PySide6 and zero sqlite3 imports (stdlib `re` only).
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional


@dataclass(frozen=True)
class FindOptions:
    """Immutable search configuration for FindReplaceBar and line extraction."""

    query: str
    use_regex: bool = False
    case_sensitive: bool = False
    whole_word: bool = False


@dataclass(frozen=True)
class MatchSpan:
    """Single non-zero-length match offset aligned 1:1 with QTextDocument indices."""

    start: int
    end: int
    line_index: int


@dataclass(frozen=True)
class FindResult:
    """Result envelope returned by find_all_matches()."""

    spans: list[MatchSpan]
    error: Optional[str] = None
    truncated: bool = False


def compile_find_pattern(options: FindOptions) -> tuple[Optional[re.Pattern[str]], Optional[str]]:
    """Compiles FindOptions into a safe regex pattern, returning (None, error) on invalid syntax."""
    query = options.query
    if not query:
        return (None, None)

    if options.use_regex:
        body = query
        if options.whole_word:
            body = rf"\b(?:{body})\b"
    else:
        escaped = re.escape(query)
        if options.whole_word:
            left_is_word = query[0].isalnum() or query[0] == "_"
            right_is_word = query[-1].isalnum() or query[-1] == "_"
            left_bound = r"\b" if left_is_word else r"(?<!\w)"
            right_bound = r"\b" if right_is_word else r"(?!\w)"
            body = f"{left_bound}{escaped}{right_bound}"
        else:
            body = escaped

    flags = re.MULTILINE
    if not options.case_sensitive:
        flags |= re.IGNORECASE

    try:
        return (re.compile(body, flags=flags), None)
    except re.error as exc:
        return (None, str(exc))


def find_all_matches(
    doc_text: str,
    options: FindOptions,
    *,
    max_matches: int = 2000,
) -> FindResult:
    """Finds all matching non-zero-length spans without crossing `\ufffc` image placeholders."""
    pattern, err = compile_find_pattern(options)
    if err is not None:
        return FindResult(spans=[], error=err, truncated=False)
    if pattern is None or not doc_text or max_matches <= 0:
        return FindResult(spans=[], error=None, truncated=False)

    # Preserve 1:1 character offsets with QTextDocument by replacing \u2029 with \n
    search_text = doc_text.replace("\u2029", "\n")

    spans: list[MatchSpan] = []
    truncated = False
    line_index = 0
    cursor_pos = 0

    for match in pattern.finditer(search_text):
        start, end = match.start(), match.end()
        if end <= start:
            continue
        if "\ufffc" in search_text[start:end]:
            continue
        if len(spans) >= max_matches:
            truncated = True
            break
        line_index += search_text.count("\n", cursor_pos, start)
        cursor_pos = start
        spans.append(MatchSpan(start=start, end=end, line_index=line_index))

    return FindResult(spans=spans, error=None, truncated=truncated)


def extract_matching_lines(
    doc_text: str,
    options: FindOptions,
    *,
    invert: bool = False,
    include_line_numbers: bool = False,
) -> tuple[str, int, Optional[str]]:
    """Extracts lines matching (or not matching, when invert=True) the compiled pattern."""
    pattern, err = compile_find_pattern(options)
    if err is not None:
        return ("", 0, err)
    if pattern is None:
        return ("", 0, None)

    normalized = (doc_text or "").replace("\u2029", "\n")
    raw_lines = normalized.split("\n")
    kept: list[str] = []

    for idx, raw_line in enumerate(raw_lines):
        clean_line = raw_line.replace("\ufffc", "")
        matched = bool(pattern.search(clean_line))
        if (not invert and matched) or (invert and not matched and clean_line.strip() != ""):
            if include_line_numbers:
                kept.append(f"L{idx + 1}: {clean_line}")
            else:
                kept.append(clean_line)

    return ("\n".join(kept), len(kept), None)


def evaluate_replacement(
    match: re.Match[str],
    replacement: str,
    *,
    use_regex: bool,
) -> tuple[str, Optional[str]]:
    """Evaluates literal or regex replacement text (supporting \\1, \\g<1>, \\n, \\t)."""
    if not use_regex:
        return (replacement, None)
    try:
        return (match.expand(replacement), None)
    except (re.error, IndexError) as exc:
        return ("", str(exc))
