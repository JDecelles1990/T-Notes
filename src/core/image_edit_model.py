"""Pure-Python non-destructive Image Editor state model & geometry transforms.

Contains zero PySide6 and zero sqlite3 imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Optional

EDIT_STATE_SCHEMA_VERSION = 1

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        v = int(round(float(val)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _sanitize_hex(val: Any, default: str) -> str:
    if isinstance(val, str) and _HEX_COLOR_RE.match(val.strip()):
        return val.strip().lower()
    return default


@dataclass
class ImageTransformState:
    """Non-destructive whole-image transform, crop, padding, and framing border state."""

    rotate_steps: int = 0  # 0..3 representing clockwise 90° steps
    flip_h: bool = False
    flip_v: bool = False
    crop_rect: Optional[tuple[int, int, int, int]] = None  # (x, y, w, h) in oriented-base coords
    pad_top: int = 0
    pad_right: int = 0
    pad_bottom: int = 0
    pad_left: int = 0
    pad_color: str = "#0f172a"
    border_width: int = 0
    border_color: str = "#38bdf8"

    def is_identity(self) -> bool:
        return (
            (self.rotate_steps % 4) == 0
            and not self.flip_h
            and not self.flip_v
            and self.crop_rect is None
            and self.pad_top == 0
            and self.pad_right == 0
            and self.pad_bottom == 0
            and self.pad_left == 0
            and self.border_width == 0
        )

    def clone(self) -> "ImageTransformState":
        return ImageTransformState(
            rotate_steps=int(self.rotate_steps) % 4,
            flip_h=bool(self.flip_h),
            flip_v=bool(self.flip_v),
            crop_rect=tuple(self.crop_rect) if self.crop_rect is not None else None,
            pad_top=int(self.pad_top),
            pad_right=int(self.pad_right),
            pad_bottom=int(self.pad_bottom),
            pad_left=int(self.pad_left),
            pad_color=str(self.pad_color),
            border_width=int(self.border_width),
            border_color=str(self.border_color),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "rotate_steps": int(self.rotate_steps) % 4,
            "flip_h": bool(self.flip_h),
            "flip_v": bool(self.flip_v),
            "crop_rect": list(self.crop_rect) if self.crop_rect is not None else None,
            "pad_top": max(0, int(self.pad_top)),
            "pad_right": max(0, int(self.pad_right)),
            "pad_bottom": max(0, int(self.pad_bottom)),
            "pad_left": max(0, int(self.pad_left)),
            "pad_color": _sanitize_hex(self.pad_color, "#0f172a"),
            "border_width": _clamp_int(self.border_width, 0, 24, 0),
            "border_color": _sanitize_hex(self.border_color, "#38bdf8"),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ImageTransformState":
        if not isinstance(data, dict):
            return cls()
        raw_crop = data.get("crop_rect")
        crop_rect: Optional[tuple[int, int, int, int]] = None
        if isinstance(raw_crop, (list, tuple)) and len(raw_crop) == 4:
            try:
                cx, cy, cw, ch = (int(round(float(v))) for v in raw_crop)
                if cw > 0 and ch > 0:
                    crop_rect = (cx, cy, cw, ch)
            except (TypeError, ValueError):
                crop_rect = None
        return cls(
            rotate_steps=_clamp_int(data.get("rotate_steps", 0), 0, 3, 0) % 4,
            flip_h=bool(data.get("flip_h", False)),
            flip_v=bool(data.get("flip_v", False)),
            crop_rect=crop_rect,
            pad_top=_clamp_int(data.get("pad_top", 0), 0, 500, 0),
            pad_right=_clamp_int(data.get("pad_right", 0), 0, 500, 0),
            pad_bottom=_clamp_int(data.get("pad_bottom", 0), 0, 500, 0),
            pad_left=_clamp_int(data.get("pad_left", 0), 0, 500, 0),
            pad_color=_sanitize_hex(data.get("pad_color"), "#0f172a"),
            border_width=_clamp_int(data.get("border_width", 0), 0, 24, 0),
            border_color=_sanitize_hex(data.get("border_color"), "#38bdf8"),
        )


def transform_point_for_canvas(
    x: int,
    y: int,
    kind: str,
    w: int,
    h: int,
) -> tuple[int, int]:
    """Transforms a point (x, y) on a (w x h) canvas for rot_cw, rot_ccw, flip_h, or flip_v."""
    if kind == "rot_cw":
        return (h - y, x)
    if kind == "rot_ccw":
        return (y, w - x)
    if kind == "flip_h":
        return (w - x, y)
    if kind == "flip_v":
        return (x, h - y)
    return (x, y)


def transform_rect_for_canvas(
    rx: int,
    ry: int,
    rw: int,
    rh: int,
    kind: str,
    w: int,
    h: int,
) -> tuple[int, int, int, int]:
    """Transforms a rectangle (rx, ry, rw, rh) on a (w x h) canvas preserving positive size."""
    x1, y1 = transform_point_for_canvas(rx, ry, kind, w, h)
    x2, y2 = transform_point_for_canvas(rx + rw, ry + rh, kind, w, h)
    nx = min(x1, x2)
    ny = min(y1, y2)
    nw = max(1, abs(x2 - x1))
    nh = max(1, abs(y2 - y1))
    return (nx, ny, nw, nh)


def transform_rotation_for_canvas(angle_deg: float, kind: str) -> float:
    """Updates an item's local rotation angle when the whole canvas transforms."""
    ang = float(angle_deg) % 360.0
    if kind == "rot_cw":
        return (ang + 90.0) % 360.0
    if kind == "rot_ccw":
        return (ang - 90.0) % 360.0
    if kind in ("flip_h", "flip_v"):
        return (-ang) % 360.0
    return ang


def compose_orientation(
    rotate_steps: int,
    flip_h: bool,
    flip_v: bool,
    kind: str,
) -> tuple[int, bool, bool]:
    """Composes an orientation transform onto canonical (rotate_steps, flip_h, False) in D4.

    Matches forward pixel application: rotate 90° CW `rotate_steps` times, then flip_h if True.
    """
    r = int(rotate_steps) % 4
    fh = bool(flip_h)
    if flip_v:
        r = (r + 2) % 4
        fh = not fh

    if kind == "flip_h":
        return (r, not fh, False)
    if kind == "flip_v":
        return ((r + 2) % 4, not fh, False)
    if kind == "rot_cw":
        return (((r - 1) % 4 if fh else (r + 1) % 4), fh, False)
    if kind == "rot_ccw":
        return (((r + 1) % 4 if fh else (r - 1) % 4), fh, False)
    return (r, fh, False)


def inverse_orientation_steps(
    rotate_steps: int,
    flip_h: bool,
    flip_v: bool,
) -> list[str]:
    """Returns ordered canvas transform kinds that invert (rotate_steps, flip_h, flip_v)."""
    r = int(rotate_steps) % 4
    fh = bool(flip_h)
    if flip_v:
        r = (r + 2) % 4
        fh = not fh

    steps: list[str] = []
    if fh:
        steps.append("flip_h")
    for _ in range((4 - r) % 4):
        steps.append("rot_cw")
    return steps


def serialize_edit_state(
    transforms: ImageTransformState,
    items: list[dict[str, Any]],
    *,
    next_step_number: int = 1,
) -> str:
    """Serializes non-destructive Image Editor transforms and vector layers to versioned JSON."""
    payload = {
        "schema_version": EDIT_STATE_SCHEMA_VERSION,
        "transforms": transforms.to_dict(),
        "next_step_number": max(1, int(next_step_number)),
        "items": list(items),
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def deserialize_edit_state(
    raw_json: str,
) -> tuple[ImageTransformState, list[dict[str, Any]], int]:
    """Parses edit_state_json safely; returns identity transforms and empty items on bad input."""
    if not raw_json or not isinstance(raw_json, str):
        return ImageTransformState(), [], 1
    try:
        data = json.loads(raw_json)
    except (ValueError, TypeError):
        return ImageTransformState(), [], 1
    if not isinstance(data, dict):
        return ImageTransformState(), [], 1
    transforms = ImageTransformState.from_dict(data.get("transforms"))
    raw_items = data.get("items")
    items = [item for item in raw_items if isinstance(item, dict)] if isinstance(raw_items, list) else []
    next_step = _clamp_int(data.get("next_step_number", 1), 1, 999, 1)
    return transforms, items, next_step
