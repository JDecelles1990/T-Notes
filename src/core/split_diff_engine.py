"""Pure-Python Split-View Diff engine for side-by-side ticket/log comparison.

Contains zero PySide6 and zero sqlite3 imports (stdlib `difflib` only).
"""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import re
from typing import Literal

DiffLineKind = Literal["added", "removed", "changed"]
DiffInlineKind = Literal["added", "removed"]

_WS_RUN_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class DiffLineHighlight:
    """Line-level highlight mapped 1:1 to QTextDocument block numbers."""

    line_index: int
    kind: DiffLineKind


@dataclass(frozen=True)
class DiffInlineSpan:
    """Character-level inline diff span inside a paired changed line."""

    line_index: int
    start_col: int
    end_col: int
    kind: DiffInlineKind


@dataclass(frozen=True)
class DiffHunk:
    """Jump target representing a contiguous differing region between panes."""

    index: int
    left_line: int
    right_line: int
    kind: DiffLineKind


@dataclass(frozen=True)
class SplitDiffResult:
    """Full structured result for non-destructive Split-View Diff rendering."""

    left_lines: list[DiffLineHighlight]
    right_lines: list[DiffLineHighlight]
    left_inline: list[DiffInlineSpan]
    right_inline: list[DiffInlineSpan]
    hunks: list[DiffHunk]
    added_count: int
    removed_count: int
    changed_count: int
    is_identical: bool


def _normalize_line_key(
    line: str,
    *,
    ignore_whitespace: bool,
    ignore_case: bool,
) -> str:
    key = line.replace("\ufffc", "")
    if ignore_whitespace:
        key = _WS_RUN_RE.sub(" ", key).strip()
    if ignore_case:
        key = key.casefold()
    return key


def _compute_inline_spans(
    left_line: str,
    left_idx: int,
    right_line: str,
    right_idx: int,
) -> tuple[list[DiffInlineSpan], list[DiffInlineSpan]]:
    left_spans: list[DiffInlineSpan] = []
    right_spans: list[DiffInlineSpan] = []
    matcher = difflib.SequenceMatcher(None, left_line, right_line, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("delete", "replace") and i2 > i1:
            slice_l = left_line[i1:i2]
            if slice_l and slice_l != "\ufffc":
                left_spans.append(DiffInlineSpan(line_index=left_idx, start_col=i1, end_col=i2, kind="removed"))
        if tag in ("insert", "replace") and j2 > j1:
            slice_r = right_line[j1:j2]
            if slice_r and slice_r != "\ufffc":
                right_spans.append(DiffInlineSpan(line_index=right_idx, start_col=j1, end_col=j2, kind="added"))
    return left_spans, right_spans


def compute_split_diff(
    left_text: str,
    right_text: str,
    *,
    ignore_whitespace: bool = False,
    ignore_case: bool = False,
) -> SplitDiffResult:
    """Computes line- and character-level diffs mapped 1:1 to QTextDocument block indices."""
    left_raw = (left_text or "").replace("\u2029", "\n").split("\n")
    right_raw = (right_text or "").replace("\u2029", "\n").split("\n")

    left_keys = [
        _normalize_line_key(line, ignore_whitespace=ignore_whitespace, ignore_case=ignore_case)
        for line in left_raw
    ]
    right_keys = [
        _normalize_line_key(line, ignore_whitespace=ignore_whitespace, ignore_case=ignore_case)
        for line in right_raw
    ]

    if left_keys == right_keys:
        return SplitDiffResult(
            left_lines=[],
            right_lines=[],
            left_inline=[],
            right_inline=[],
            hunks=[],
            added_count=0,
            removed_count=0,
            changed_count=0,
            is_identical=True,
        )

    left_lines: list[DiffLineHighlight] = []
    right_lines: list[DiffLineHighlight] = []
    left_inline: list[DiffInlineSpan] = []
    right_inline: list[DiffInlineSpan] = []
    hunks: list[DiffHunk] = []
    added_count = 0
    removed_count = 0
    changed_count = 0

    max_left_idx = max(0, len(left_raw) - 1)
    max_right_idx = max(0, len(right_raw) - 1)

    matcher = difflib.SequenceMatcher(None, left_keys, right_keys, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue

        if tag == "delete":
            for l_idx in range(i1, i2):
                left_lines.append(DiffLineHighlight(line_index=l_idx, kind="removed"))
                removed_count += 1
            hunks.append(
                DiffHunk(
                    index=len(hunks),
                    left_line=min(i1, max_left_idx),
                    right_line=min(j1, max_right_idx),
                    kind="removed",
                )
            )
        elif tag == "insert":
            for r_idx in range(j1, j2):
                right_lines.append(DiffLineHighlight(line_index=r_idx, kind="added"))
                added_count += 1
            hunks.append(
                DiffHunk(
                    index=len(hunks),
                    left_line=min(i1, max_left_idx),
                    right_line=min(j1, max_right_idx),
                    kind="added",
                )
            )
        elif tag == "replace":
            pair_count = min(i2 - i1, j2 - j1)
            for k in range(pair_count):
                l_idx = i1 + k
                r_idx = j1 + k
                left_lines.append(DiffLineHighlight(line_index=l_idx, kind="changed"))
                right_lines.append(DiffLineHighlight(line_index=r_idx, kind="changed"))
                changed_count += 1
                sp_l, sp_r = _compute_inline_spans(left_raw[l_idx], l_idx, right_raw[r_idx], r_idx)
                left_inline.extend(sp_l)
                right_inline.extend(sp_r)

            for l_idx in range(i1 + pair_count, i2):
                left_lines.append(DiffLineHighlight(line_index=l_idx, kind="removed"))
                removed_count += 1
            for r_idx in range(j1 + pair_count, j2):
                right_lines.append(DiffLineHighlight(line_index=r_idx, kind="added"))
                added_count += 1

            hunks.append(
                DiffHunk(
                    index=len(hunks),
                    left_line=min(i1, max_left_idx),
                    right_line=min(j1, max_right_idx),
                    kind="changed",
                )
            )

    is_identical = added_count == 0 and removed_count == 0 and changed_count == 0
    return SplitDiffResult(
        left_lines=left_lines,
        right_lines=right_lines,
        left_inline=left_inline,
        right_inline=right_inline,
        hunks=hunks,
        added_count=added_count,
        removed_count=removed_count,
        changed_count=changed_count,
        is_identical=is_identical,
    )
