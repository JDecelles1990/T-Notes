"""Pure-Python HTML export and print-preparation service for active T-Notes tickets."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path
import re
from typing import Any, Mapping, Optional, Tuple
from urllib.parse import unquote

from src.config import DEFAULT_EXPORT_DIR
from src.core.constants import LOCAL_IMAGE_URL_PREFIX, LOG_BADGES
from src.services.scratchpad_service import ScratchpadService
from src.services.stopwatch_service import StopwatchService

_IMG_TAG_RE = re.compile(r'(<img\s+[^>]*src=["\'])([^"\']+)(["\'][^>]*>)', re.IGNORECASE)
_TASK_ANCHOR_RE = re.compile(
    r'<a\s+[^>]*href=["\']task://toggle["\'][^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_BODY_EXTRACT_RE = re.compile(r'<body\b[^>]*>(.*)</body>', re.IGNORECASE | re.DOTALL)
_STYLE_ATTR_RE = re.compile(r'(\sstyle=["\'])([^"\']*)(["\'])', re.IGNORECASE)
_BGCOLOR_ATTR_RE = re.compile(r'(\sbgcolor=["\'])([^"\']+)(["\'])', re.IGNORECASE)
_FONT_COLOR_ATTR_RE = re.compile(r'(<font\b[^>]*\bcolor=["\'])([^"\']+)(["\'])', re.IGNORECASE)
_TAG_STRIP_RE = re.compile(r'<[^>]+>')
_CSS_HEX_RE = re.compile(r'^#([0-9a-f]{3}|[0-9a-f]{6})$', re.IGNORECASE)
_CSS_RGB_RE = re.compile(r'^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*[\d.]+)?\s*\)$', re.IGNORECASE)
_IMG_WIDTH_RE = re.compile(r'\bwidth\s*=\s*["\']?(\d+)(?:px)?["\']?', re.IGNORECASE)
_IMG_HEIGHT_RE = re.compile(r'\s*\bheight\s*=\s*["\']?\d+(?:px)?["\']?', re.IGNORECASE)

_BADGE_HEX_COLORS: frozenset[str] = frozenset(
    color.lower()
    for badge in LOG_BADGES.values()
    for color in (
        badge.get("bg_color", ""),
        badge.get("text_color", ""),
        badge.get("border_color", ""),
    )
    if color
)

_DARK_TEXT_TARGET = "#1e293b"
_LIGHT_SURFACE_TARGET = "#f1f5f9"

_NAMED_LIGHT_NEUTRALS = frozenset({"white", "snow", "ivory", "whitesmoke", "gainsboro", "lightgrey", "lightgray", "silver"})
_NAMED_DARK_NEUTRALS = frozenset({"black", "dimgray", "dimgrey", "darkslategray", "darkslategrey"})


@dataclass(frozen=True)
class PaneExportInput:
    """Immutable snapshot of an open ticket pane prepared for HTML export or print."""

    scratchpad_id: int
    title: str
    content_html: str
    elapsed_seconds: int = 0
    in_memory_images: Optional[Mapping[str, bytes]] = None


def _parse_color_rgb(value: str) -> Optional[Tuple[int, int, int]]:
    """Parses #RGB, #RRGGBB, or rgb()/rgba() CSS color strings into an (r, g, b) tuple."""
    raw = value.strip().lower()
    hex_match = _CSS_HEX_RE.match(raw)
    if hex_match:
        h = hex_match.group(1)
        if len(h) == 3:
            return int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    rgb_match = _CSS_RGB_RE.match(raw)
    if rgb_match:
        r, g, b = (min(255, max(0, int(rgb_match.group(i)))) for i in (1, 2, 3))
        return r, g, b
    return None


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _relative_luminance(rgb: Tuple[int, int, int]) -> float:
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0


def _is_neutral_chroma(rgb: Tuple[int, int, int]) -> bool:
    """Returns True for grayscale and low-saturation slate/dark-theme neutral colors."""
    return (max(rgb) - min(rgb)) <= 70


def _is_badge_color(value: str) -> bool:
    raw = value.strip().lower()
    if raw in _BADGE_HEX_COLORS:
        return True
    rgb = _parse_color_rgb(raw)
    return bool(rgb and _rgb_to_hex(rgb) in _BADGE_HEX_COLORS)


def _should_remap_text_to_dark(value: str) -> bool:
    raw = value.strip().lower()
    if raw == "#38f9ff":
        return True
    if _is_badge_color(raw):
        return False
    if raw in _NAMED_LIGHT_NEUTRALS:
        return True
    rgb = _parse_color_rgb(raw)
    if rgb is None:
        return False
    return _is_neutral_chroma(rgb) and _relative_luminance(rgb) >= 0.45


def _should_remap_bg_to_light(value: str) -> bool:
    raw = value.strip().lower()
    if _is_badge_color(raw):
        return False
    if raw in _NAMED_DARK_NEUTRALS:
        return True
    rgb = _parse_color_rgb(raw)
    if rgb is None:
        return False
    return _is_neutral_chroma(rgb) and _relative_luminance(rgb) <= 0.30


class HtmlExportService:
    """Builds self-contained light-mode HTML5 and CSS2.1 print documents for active tickets."""

    def __init__(
        self,
        image_service: Optional[Any] = None,
        default_export_dir: Optional[Path] = None,
    ) -> None:
        self.image_service = image_service
        self.default_export_dir = default_export_dir or DEFAULT_EXPORT_DIR

    def resolve_images_to_base64(
        self,
        html: str,
        scratchpad_id: Optional[int] = None,
        in_memory_images: Optional[Mapping[str, bytes]] = None,
    ) -> str:
        """Replaces internal image://local/... URIs with embedded data:image/jpeg;base64,... URIs."""
        if not html:
            return ""
        mem_cache = in_memory_images or {}

        def _replace(match: re.Match[str]) -> str:
            prefix, src, suffix = match.group(1), match.group(2), match.group(3)
            lower_src = src.lower()
            if lower_src.startswith(("data:", "http://", "https://")):
                return match.group(0)

            raw_name = src.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            decoded_name = unquote(raw_name)

            jpeg_bytes: Optional[bytes] = None
            for key in (raw_name, decoded_name, src):
                if key in mem_cache and mem_cache[key]:
                    jpeg_bytes = mem_cache[key]
                    break

            if not jpeg_bytes and self.image_service is not None and scratchpad_id is not None:
                repo = getattr(self.image_service, "repo", None)
                for key in (raw_name, decoded_name):
                    try:
                        if repo is not None and hasattr(repo, "get_image"):
                            fetched = repo.get_image(scratchpad_id, key)
                        else:
                            fetched = self.image_service.get_image_bytes(scratchpad_id, key)
                    except Exception:
                        fetched = None
                    if fetched:
                        jpeg_bytes = fetched
                        break

            if not jpeg_bytes:
                return match.group(0)

            b64 = base64.b64encode(jpeg_bytes).decode("ascii")
            return f"{prefix}data:image/jpeg;base64,{b64}{suffix}"

        return _IMG_TAG_RE.sub(_replace, html)

    @staticmethod
    def _extract_body_fragment(html: str) -> str:
        if not html:
            return ""
        body_match = _BODY_EXTRACT_RE.search(html)
        if body_match:
            return body_match.group(1).strip()
        return html.strip()

    @staticmethod
    def _unwrap_task_toggles(html: str) -> str:
        def _repl(match: re.Match[str]) -> str:
            inner_text = _TAG_STRIP_RE.sub("", match.group(1)).strip() or "☐"
            return (
                '<span class="task-checkbox" '
                f'style="font-family: Consolas, monospace; font-weight: bold; color: {_DARK_TEXT_TARGET};">'
                f"{escape(inner_text)}</span>"
            )

        return _TASK_ANCHOR_RE.sub(_repl, html)

    @staticmethod
    def _sanitize_inline_style(style_text: str) -> str:
        declarations = [part.strip() for part in style_text.split(";") if part.strip()]
        if not declarations:
            return style_text

        parsed: list[tuple[str, str]] = []
        has_badge_style = False
        for decl in declarations:
            if ":" not in decl:
                continue
            prop, val = decl.split(":", 1)
            prop_clean = prop.strip().lower()
            val_clean = val.strip()
            if prop_clean in ("color", "background-color", "background", "border-color") and _is_badge_color(val_clean):
                has_badge_style = True
            parsed.append((prop_clean, val_clean))

        if has_badge_style:
            return style_text

        rewritten: list[str] = []
        for prop_clean, val_clean in parsed:
            if prop_clean == "color" and _should_remap_text_to_dark(val_clean):
                rewritten.append(f"color: {_DARK_TEXT_TARGET}")
            elif prop_clean in ("background-color", "background") and _should_remap_bg_to_light(val_clean):
                rewritten.append(f"{prop_clean}: {_LIGHT_SURFACE_TARGET}")
            else:
                rewritten.append(f"{prop_clean}: {val_clean}")
        return "; ".join(rewritten) + ";"

    @classmethod
    def sanitize_html_for_light_mode(cls, html: str) -> str:
        """Converts dark-mode QTextDocument HTML into crisp light-mode body markup."""
        fragment = cls._extract_body_fragment(html)
        if not fragment:
            return ""

        fragment = cls._unwrap_task_toggles(fragment)
        fragment = _STYLE_ATTR_RE.sub(
            lambda m: f"{m.group(1)}{cls._sanitize_inline_style(m.group(2))}{m.group(3)}",
            fragment,
        )
        fragment = _BGCOLOR_ATTR_RE.sub(
            lambda m: (
                f"{m.group(1)}#ffffff{m.group(3)}"
                if m.group(2).strip().lower() == "#111827"
                else (
                    f"{m.group(1)}{_LIGHT_SURFACE_TARGET}{m.group(3)}"
                    if _should_remap_bg_to_light(m.group(2))
                    else m.group(0)
                )
            ),
            fragment,
        )
        fragment = _FONT_COLOR_ATTR_RE.sub(
            lambda m: (
                f"{m.group(1)}{_DARK_TEXT_TARGET}{m.group(3)}"
                if _should_remap_text_to_dark(m.group(2))
                else m.group(0)
            ),
            fragment,
        )
        return fragment

    def _prepare_pane_body(self, pane: PaneExportInput) -> str:
        resolved = self.resolve_images_to_base64(
            pane.content_html,
            scratchpad_id=pane.scratchpad_id,
            in_memory_images=pane.in_memory_images,
        )
        return self.sanitize_html_for_light_mode(resolved)

    @staticmethod
    def _format_duration_badge(elapsed_seconds: int) -> Optional[str]:
        if elapsed_seconds <= 0:
            return None
        return StopwatchService.format_time(elapsed_seconds).display

    @staticmethod
    def _constrain_print_images(html: str, max_width_px: int) -> str:
        """Applies CSS2.1-safe explicit pixel width caps on <img> tags for QTextDocument."""

        def _repl(match: re.Match[str]) -> str:
            tag = match.group(0)
            width_match = _IMG_WIDTH_RE.search(tag)
            if width_match:
                existing_w = int(width_match.group(1))
                if existing_w <= max_width_px:
                    return tag
                tag_no_h = _IMG_HEIGHT_RE.sub("", tag)
                return _IMG_WIDTH_RE.sub(f'width="{max_width_px}"', tag_no_h, count=1)

            tag_no_h = _IMG_HEIGHT_RE.sub("", tag)
            return re.sub(r'^<img\b', f'<img width="{max_width_px}"', tag_no_h, count=1, flags=re.IGNORECASE)

        return _IMG_TAG_RE.sub(_repl, html)

    @classmethod
    def _build_pane_header_html5(
        cls,
        pane: PaneExportInput,
        exported_at: datetime,
        pane_label: Optional[str] = None,
    ) -> str:
        title_safe = escape(pane.title.strip() or f"Ticket #{pane.scratchpad_id}")
        ts_str = exported_at.strftime("%Y-%m-%d %H:%M")
        duration = cls._format_duration_badge(pane.elapsed_seconds)
        label_html = f'<div class="pane-kicker">{escape(pane_label)}</div>' if pane_label else ""
        duration_html = (
            f' <span class="meta-sep">•</span> <span class="meta-duration">⏱ {escape(duration)}</span>'
            if duration
            else ""
        )
        return (
            '<header class="ticket-header">'
            f"{label_html}"
            f'<h1 class="ticket-title">{title_safe}</h1>'
            f'<div class="ticket-meta">Exported: {escape(ts_str)}{duration_html}</div>'
            "</header>"
        )

    @classmethod
    def _build_pane_header_print(
        cls,
        pane: PaneExportInput,
        exported_at: datetime,
        pane_label: Optional[str] = None,
    ) -> str:
        title_safe = escape(pane.title.strip() or f"Ticket #{pane.scratchpad_id}")
        ts_str = exported_at.strftime("%Y-%m-%d %H:%M")
        duration = cls._format_duration_badge(pane.elapsed_seconds)
        duration_html = f" &bull; Duration: <strong>{escape(duration)}</strong>" if duration else ""
        kicker_html = (
            f'<div style="font-size: 9pt; font-weight: bold; color: #475569; text-transform: uppercase;">'
            f"{escape(pane_label)}</div>"
            if pane_label
            else ""
        )
        return (
            '<div style="border-bottom: 1px solid #cbd5e1; padding-bottom: 6px; margin-bottom: 10px;">'
            f"{kicker_html}"
            f'<h2 style="margin: 2px 0 4px 0; font-size: 14pt; color: #0f172a;">{title_safe}</h2>'
            f'<div style="font-size: 9pt; color: #475569;">Exported: {escape(ts_str)}{duration_html}</div>'
            "</div>"
        )

    def build_active_ticket_html(
        self,
        pane: PaneExportInput,
        exported_at: Optional[datetime] = None,
    ) -> str:
        """Builds a standalone light-mode HTML5 document for the Active Ticket."""
        now = exported_at or datetime.now()
        title_safe = escape(pane.title.strip() or f"Ticket #{pane.scratchpad_id}")
        body_html = self._prepare_pane_body(pane)
        header_html = self._build_pane_header_html5(pane, now)

        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            f"  <title>{title_safe}</title>\n"
            "  <style>\n"
            "    :root { color-scheme: light; }\n"
            "    * { box-sizing: border-box; }\n"
            "    body {\n"
            "      margin: 0 auto;\n"
            "      padding: 28px 32px;\n"
            "      max-width: 900px;\n"
            '      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;\n'
            "      font-size: 14px;\n"
            "      line-height: 1.55;\n"
            "      color: #1e293b;\n"
            "      background: #ffffff;\n"
            "    }\n"
            "    .ticket-header {\n"
            "      border-bottom: 2px solid #cbd5e1;\n"
            "      padding-bottom: 12px;\n"
            "      margin-bottom: 20px;\n"
            "    }\n"
            "    .ticket-title {\n"
            "      margin: 0 0 6px 0;\n"
            "      font-size: 20px;\n"
            "      font-weight: 700;\n"
            "      color: #0f172a;\n"
            "    }\n"
            "    .ticket-meta {\n"
            "      font-size: 12px;\n"
            "      color: #475569;\n"
            "    }\n"
            "    .meta-duration { font-weight: 600; color: #0f172a; }\n"
            "    .ticket-body img {\n"
            "      max-width: 100%;\n"
            "      height: auto;\n"
            "      border-radius: 4px;\n"
            "      margin: 8px 0;\n"
            "    }\n"
            "    pre, code {\n"
            '      font-family: Consolas, "Courier New", monospace;\n'
            "      background: #f1f5f9;\n"
            "      color: #1e293b;\n"
            "      border-radius: 4px;\n"
            "    }\n"
            "    pre { padding: 10px 12px; overflow-x: auto; }\n"
            "    a { color: #0369a1; text-decoration: underline; }\n"
            "    @media print {\n"
            "      @page { size: portrait; margin: 12mm; }\n"
            "      body { padding: 0; max-width: none; background: #ffffff; color: #1e293b; }\n"
            "      .ticket-header, img, pre, blockquote, table { break-inside: avoid; page-break-inside: avoid; }\n"
            "      img { max-width: 100%; height: auto; }\n"
            "    }\n"
            "  </style>\n"
            "</head>\n"
            "<body>\n"
            f"  {header_html}\n"
            f'  <main class="ticket-body">{body_html}</main>\n'
            "</body>\n"
            "</html>\n"
        )

    def build_active_ticket_print_html(
        self,
        pane: PaneExportInput,
        exported_at: Optional[datetime] = None,
        printable_width_px: int = 640,
    ) -> str:
        """Builds CSS2.1-safe print HTML for Qt QTextDocument Portrait printing."""
        now = exported_at or datetime.now()
        body_html = self._constrain_print_images(self._prepare_pane_body(pane), max_width_px=printable_width_px)
        header_html = self._build_pane_header_print(pane, now)

        return (
            "<html><head><meta charset=\"utf-8\">"
            "<style>"
            'body { font-family: "Segoe UI", sans-serif; font-size: 10.5pt; color: #1e293b; background-color: #ffffff; }'
            'pre, code { font-family: Consolas, "Courier New", monospace; background-color: #f1f5f9; color: #1e293b; }'
            "a { color: #0369a1; text-decoration: underline; }"
            "</style></head>"
            f'<body style="color: #1e293b; background-color: #ffffff;">{header_html}{body_html}</body></html>'
        )

    def build_split_view_html(
        self,
        primary: PaneExportInput,
        split: PaneExportInput,
        exported_at: Optional[datetime] = None,
    ) -> str:
        """Builds a standalone landscape two-column HTML5 document comparing Primary and Split panes."""
        now = exported_at or datetime.now()
        p1_title = escape(primary.title.strip() or f"Ticket #{primary.scratchpad_id}")
        p2_title = escape(split.title.strip() or f"Ticket #{split.scratchpad_id}")

        p1_body = self._prepare_pane_body(primary)
        p2_body = self._prepare_pane_body(split)
        p1_header = self._build_pane_header_html5(primary, now, pane_label="Pane 1 — Primary")
        p2_header = self._build_pane_header_html5(split, now, pane_label="Pane 2 — Split")

        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            f"  <title>Split View: {p1_title} | {p2_title}</title>\n"
            "  <style>\n"
            "    :root { color-scheme: light; }\n"
            "    * { box-sizing: border-box; }\n"
            "    body {\n"
            "      margin: 0 auto;\n"
            "      padding: 20px 24px;\n"
            "      max-width: 1400px;\n"
            '      font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;\n'
            "      font-size: 13.5px;\n"
            "      line-height: 1.5;\n"
            "      color: #1e293b;\n"
            "      background: #ffffff;\n"
            "    }\n"
            "    .split-grid {\n"
            "      display: grid;\n"
            "      grid-template-columns: 1fr 1fr;\n"
            "      gap: 20px;\n"
            "      align-items: start;\n"
            "    }\n"
            "    .split-pane {\n"
            "      border: 1px solid #cbd5e1;\n"
            "      border-radius: 6px;\n"
            "      padding: 16px 18px;\n"
            "      background: #ffffff;\n"
            "      min-width: 0;\n"
            "    }\n"
            "    .pane-kicker {\n"
            "      font-size: 11px;\n"
            "      font-weight: 700;\n"
            "      text-transform: uppercase;\n"
            "      letter-spacing: 0.04em;\n"
            "      color: #475569;\n"
            "      margin-bottom: 4px;\n"
            "    }\n"
            "    .ticket-header {\n"
            "      border-bottom: 2px solid #cbd5e1;\n"
            "      padding-bottom: 10px;\n"
            "      margin-bottom: 14px;\n"
            "    }\n"
            "    .ticket-title { margin: 0 0 4px 0; font-size: 18px; font-weight: 700; color: #0f172a; }\n"
            "    .ticket-meta { font-size: 12px; color: #475569; }\n"
            "    .meta-duration { font-weight: 600; color: #0f172a; }\n"
            "    .ticket-body img { max-width: 100%; height: auto; border-radius: 4px; margin: 6px 0; }\n"
            '    pre, code { font-family: Consolas, "Courier New", monospace; background: #f1f5f9; color: #1e293b; border-radius: 4px; }\n'
            "    pre { padding: 8px 10px; overflow-x: auto; }\n"
            "    a { color: #0369a1; text-decoration: underline; }\n"
            "    @media print {\n"
            "      @page { size: landscape; margin: 10mm; }\n"
            "      body { padding: 0; max-width: none; }\n"
            "      .split-grid { grid-template-columns: 1fr 1fr; gap: 16px; }\n"
            "      .split-pane, .ticket-header, img, pre, blockquote, table { break-inside: avoid; page-break-inside: avoid; }\n"
            "      img { max-width: 100%; height: auto; }\n"
            "    }\n"
            "  </style>\n"
            "</head>\n"
            "<body>\n"
            '  <div class="split-grid">\n'
            '    <section class="split-pane" data-pane="primary">\n'
            f"      {p1_header}\n"
            f'      <div class="ticket-body">{p1_body}</div>\n'
            "    </section>\n"
            '    <section class="split-pane" data-pane="split">\n'
            f"      {p2_header}\n"
            f'      <div class="ticket-body">{p2_body}</div>\n'
            "    </section>\n"
            "  </div>\n"
            "</body>\n"
            "</html>\n"
        )

    def build_split_view_print_html(
        self,
        primary: PaneExportInput,
        split: PaneExportInput,
        exported_at: Optional[datetime] = None,
        printable_width_px: int = 960,
    ) -> str:
        """Builds CSS2.1-safe 2-column table print HTML for Qt QTextDocument Landscape printing."""
        now = exported_at or datetime.now()
        column_img_max = max(240, int(printable_width_px * 0.48))

        p1_body = self._constrain_print_images(self._prepare_pane_body(primary), max_width_px=column_img_max)
        p2_body = self._constrain_print_images(self._prepare_pane_body(split), max_width_px=column_img_max)
        p1_header = self._build_pane_header_print(primary, now, pane_label="Pane 1 — Primary")
        p2_header = self._build_pane_header_print(split, now, pane_label="Pane 2 — Split")

        return (
            "<html><head><meta charset=\"utf-8\">"
            "<style>"
            'body { font-family: "Segoe UI", sans-serif; font-size: 10pt; color: #1e293b; background-color: #ffffff; }'
            'pre, code { font-family: Consolas, "Courier New", monospace; background-color: #f1f5f9; color: #1e293b; }'
            "a { color: #0369a1; text-decoration: underline; }"
            "</style></head>"
            '<body style="color: #1e293b; background-color: #ffffff;">'
            '<table width="100%" cellspacing="0" cellpadding="8">'
            "<tr>"
            f'<td width="50%" valign="top" style="border-right: 1px solid #cbd5e1;">{p1_header}{p1_body}</td>'
            f'<td width="50%" valign="top">{p2_header}{p2_body}</td>'
            "</tr>"
            "</table>"
            "</body></html>"
        )

    @staticmethod
    def sanitize_ticket_filename(title: str, fallback: str = "Ticket", max_len: int = 80) -> str:
        """Produces a safe filesystem filename stem from a ticket title."""
        cleaned = ScratchpadService.sanitize_filename_part(title or "")
        if not cleaned:
            cleaned = fallback
        return cleaned[:max_len].strip("_-") or fallback

    def save_active_ticket_html(
        self,
        pane: PaneExportInput,
        export_dir: Optional[Path] = None,
        now: Optional[datetime] = None,
        output_path: Optional[Path] = None,
    ) -> Tuple[Path, str]:
        """Writes a standalone HTML5 export for the active ticket and returns (path, filename)."""
        ts = now or datetime.now()
        html_doc = self.build_active_ticket_html(pane, exported_at=ts)

        if output_path is not None:
            target_path = Path(output_path)
            target_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            stem = self.sanitize_ticket_filename(pane.title, fallback=f"Ticket_{pane.scratchpad_id}")
            filename = f"{stem}.html"
            base_dir = export_dir or self.default_export_dir
            target_dir = base_dir / ts.strftime("%Y-%m-%d")
            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / filename

        target_path.write_text(html_doc, encoding="utf-8")
        return target_path, target_path.name

    def save_split_view_html(
        self,
        primary: PaneExportInput,
        split: PaneExportInput,
        export_dir: Optional[Path] = None,
        now: Optional[datetime] = None,
        output_path: Optional[Path] = None,
    ) -> Tuple[Path, str]:
        """Writes a standalone 2-column HTML5 export for Split View and returns (path, filename)."""
        ts = now or datetime.now()
        html_doc = self.build_split_view_html(primary, split, exported_at=ts)

        if output_path is not None:
            target_path = Path(output_path)
            target_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            p1_stem = self.sanitize_ticket_filename(primary.title, fallback="Pane1", max_len=50)
            p2_stem = self.sanitize_ticket_filename(split.title, fallback="Pane2", max_len=50)
            filename = f"SplitView_{p1_stem}_and_{p2_stem}.html"
            base_dir = export_dir or self.default_export_dir
            target_dir = base_dir / ts.strftime("%Y-%m-%d")
            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / filename

        target_path.write_text(html_doc, encoding="utf-8")
        return target_path, target_path.name
