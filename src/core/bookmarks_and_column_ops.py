"""Pure-Python Line Bookmarks navigation/filtering & Column Editor transforms.

Contains zero PySide6 and zero sqlite3 imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Optional

NumberBase = Literal["dec", "hex", "HEX"]
NumberPosition = Literal["prefix", "suffix"]
ColumnMode = Literal["text", "number"]


def find_next_bookmark_line(
    bookmarked_lines: Iterable[int],
    current_line: int,
    *,
    reverse: bool = False,
) -> Optional[int]:
    """Returns the next bookmarked line with EOF/BOF wrap-around, or None if empty."""
    unique = sorted({int(ln) for ln in bookmarked_lines if int(ln) >= 0})
    if not unique:
        return None
    if len(unique) == 1:
        return unique[0]

    cur = int(current_line)
    if reverse:
        earlier = [ln for ln in unique if ln < cur]
        return earlier[-1] if earlier else unique[-1]

    later = [ln for ln in unique if ln > cur]
    return later[0] if later else unique[0]


def filter_lines_by_bookmarks(
    lines: list[str],
    bookmarked_lines: set[int],
    *,
    keep_bookmarked: bool,
) -> tuple[list[str], int]:
    """Filters lines keeping only bookmarked or only unbookmarked entries in original order."""
    kept: list[str] = []
    removed = 0
    for idx, line in enumerate(lines):
        is_bm = idx in bookmarked_lines
        if (keep_bookmarked and is_bm) or (not keep_bookmarked and not is_bm):
            kept.append(line)
        else:
            removed += 1
    return kept, removed


def extract_bookmarked_text(
    lines: list[str],
    bookmarked_lines: set[int],
    *,
    include_line_numbers: bool = False,
) -> tuple[str, int]:
    """Extracts bookmarked lines stripped of `\\ufffc` placeholders, optionally numbered."""
    out: list[str] = []
    for idx in sorted(bookmarked_lines):
        if 0 <= idx < len(lines):
            clean = lines[idx].replace("\ufffc", "")
            if include_line_numbers:
                out.append(f"L{idx + 1}: {clean}")
            else:
                out.append(clean)
    return ("\n".join(out), len(out))


@dataclass(frozen=True)
class ColumnTransformSpec:
    """Immutable specification for Column Editor text or sequential-number transforms."""

    mode: ColumnMode = "text"
    prefix: str = ""
    suffix: str = ""
    start_num: int = 1
    step: int = 1
    zero_pad: int = 0
    number_base: NumberBase = "dec"
    number_position: NumberPosition = "prefix"
    skip_empty_lines: bool = True
    trim_lines_first: bool = False
    strip_last_suffix_comma: bool = False
    wrap_block_prefix: str = ""
    wrap_block_suffix: str = ""


COLUMN_EDITOR_PRESETS: dict[str, ColumnTransformSpec] = {
    "ps_single_array": ColumnTransformSpec(
        mode="text",
        prefix="'",
        suffix="',",
        trim_lines_first=True,
        strip_last_suffix_comma=True,
        wrap_block_prefix="@(",
        wrap_block_suffix=")",
    ),
    "ps_double_array": ColumnTransformSpec(
        mode="text",
        prefix='"',
        suffix='",',
        trim_lines_first=True,
        strip_last_suffix_comma=True,
        wrap_block_prefix="@(",
        wrap_block_suffix=")",
    ),
    "csv_list": ColumnTransformSpec(
        mode="text",
        suffix=",",
        trim_lines_first=True,
        strip_last_suffix_comma=True,
    ),
    "bullet_list": ColumnTransformSpec(
        mode="text",
        prefix="- ",
        trim_lines_first=True,
    ),
    "numbered_steps": ColumnTransformSpec(
        mode="number",
        start_num=1,
        step=1,
        suffix=". ",
        number_position="prefix",
        trim_lines_first=True,
    ),
}


def _format_number(value: int, *, zero_pad: int, number_base: NumberBase) -> str:
    pad = max(0, min(10, int(zero_pad)))
    sign = "-" if value < 0 else ""
    mag = abs(int(value))
    if number_base == "hex":
        digits = format(mag, "x")
    elif number_base == "HEX":
        digits = format(mag, "X")
    else:
        digits = str(mag)
    if pad > 0:
        digits = digits.zfill(pad)
    return f"{sign}{digits}"


def apply_column_transform(
    lines: list[str],
    spec: ColumnTransformSpec,
    *,
    protected_indices: set[int] = frozenset(),
) -> tuple[list[str], int, int]:
    """Transforms lines according to spec while preserving protected/empty lines safely.

    Returns `(transformed_lines, transformed_count, skipped_protected_count)`.
    """
    out: list[str] = []
    transformed_indices: list[int] = []
    skipped_protected = 0
    counter = int(spec.start_num)
    step = int(spec.step)
    pad = max(0, min(10, int(spec.zero_pad)))

    for idx, raw_line in enumerate(lines):
        if idx in protected_indices:
            out.append(raw_line)
            skipped_protected += 1
            continue

        working = raw_line.strip() if spec.trim_lines_first else raw_line
        if spec.skip_empty_lines and working.strip() == "":
            out.append(raw_line)
            continue

        if spec.mode == "number":
            num_str = _format_number(counter, zero_pad=pad, number_base=spec.number_base)
            counter += step
            affix = f"{spec.prefix}{num_str}{spec.suffix}"
            if spec.number_position == "suffix":
                new_line = f"{working}{affix}"
            else:
                new_line = f"{affix}{working}"
        else:
            new_line = f"{spec.prefix}{working}{spec.suffix}"

        transformed_indices.append(len(out))
        out.append(new_line)

    if spec.strip_last_suffix_comma and transformed_indices:
        last_idx = transformed_indices[-1]
        if out[last_idx].endswith(","):
            out[last_idx] = out[last_idx][:-1]

    if spec.wrap_block_prefix:
        out = [spec.wrap_block_prefix, *out]
    if spec.wrap_block_suffix:
        out = [*out, spec.wrap_block_suffix]

    return out, len(transformed_indices), skipped_protected
