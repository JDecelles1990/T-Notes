"""Shared template dropdown menu with inline Edit buttons and live hover thumbnail preview."""

from __future__ import annotations

import base64
import math
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from src.core.constants import TICKET_SKELETONS
from src.ui.components.iridescent_glass_menu import (
    IridescentGlassMenu,
    is_global_glass_menu_enabled,
    paint_iridescent_glass_surface,
)

_DATA_URI_IMG_RE = re.compile(
    r'''src=["']data:image/([a-zA-Z0-9+]+);base64,([A-Za-z0-9+/=\s]+)["']''',
    re.IGNORECASE,
)


def _current_theme_mode() -> str:
    try:
        from src.ui.components.neon_scrollbar import get_global_visual_effects_config

        return str(get_global_visual_effects_config().theme_mode or "dark").strip().lower()
    except Exception:
        return "dark"


def extract_template_preview_text(content_html: str) -> str:
    """Extracts clean normalized plain text lines from template HTML for preview and accessibility."""
    if not content_html:
        return ""
    doc = QTextDocument()
    doc.setHtml(content_html)
    raw = doc.toPlainText().replace("\uFFFC", "[Image]")
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _build_thumbnail_document(
    content_html: str,
    *,
    doc_width: int,
    theme_mode: str,
) -> QTextDocument:
    """Constructs an offscreen QTextDocument with unpacked Base64 images and theme-matched CSS."""
    is_light = theme_mode == "light"
    doc = QTextDocument()
    doc.setDocumentMargin(10.0)

    font = QFont("Segoe UI", 10)
    font.setPointSizeF(9.5)
    doc.setDefaultFont(font)

    if is_light:
        css = """
            body { color: #1e293b; font-family: 'Segoe UI', sans-serif; font-size: 9.5pt; }
            h3 { color: #0284c7; font-size: 11pt; margin-top: 6px; margin-bottom: 3px; }
            h4 { color: #6d28d9; font-size: 10pt; margin-top: 5px; margin-bottom: 2px; }
            p { margin-top: 2px; margin-bottom: 4px; color: #1e293b; }
            ul, ol { margin-top: 2px; margin-bottom: 4px; }
            li { margin-bottom: 2px; color: #334155; }
            code, pre { font-family: Consolas, 'Courier New', monospace; color: #0f766e; background-color: #f1f5f9; }
            strong, b { color: #0f172a; }
        """
    else:
        css = """
            body { color: #e2e8f0; font-family: 'Segoe UI', sans-serif; font-size: 9.5pt; }
            h3 { color: #38bdf8; font-size: 11pt; margin-top: 6px; margin-bottom: 3px; }
            h4 { color: #c084fc; font-size: 10pt; margin-top: 5px; margin-bottom: 2px; }
            p { margin-top: 2px; margin-bottom: 4px; color: #e2e8f0; }
            ul, ol { margin-top: 2px; margin-bottom: 4px; }
            li { margin-bottom: 2px; color: #cbd5e1; }
            code, pre { font-family: Consolas, 'Courier New', monospace; color: #67e8f9; background-color: #1e293b; }
            strong, b { color: #f8fafc; }
        """
    doc.setDefaultStyleSheet(css)

    counter = 0
    max_img_w = max(80, doc_width - 28)

    def _repl(match: re.Match) -> str:
        nonlocal counter
        b64_str = match.group(2).replace("\n", "").replace("\r", "").strip()
        try:
            raw_bytes = base64.b64decode(b64_str)
            qimg = QImage()
            if not qimg.loadFromData(raw_bytes) or qimg.isNull():
                return match.group(0)
            if qimg.width() > max_img_w:
                qimg = qimg.scaledToWidth(max_img_w, Qt.TransformationMode.SmoothTransformation)
            counter += 1
            res_url = f"image://preview/{counter}"
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(res_url), qimg)
            return f'src="{res_url}"'
        except Exception:
            return match.group(0)

    processed_html = _DATA_URI_IMG_RE.sub(_repl, content_html or "")
    doc.setHtml(processed_html)
    doc.setTextWidth(float(doc_width))
    return doc


def render_template_thumbnail_pixmap(
    content_html: str,
    *,
    doc_width: int = 460,
    thumb_width: int = 284,
    max_thumb_height: int = 205,
    theme_mode: str = "dark",
    dpr: float = 1.0,
) -> Tuple[QPixmap, bool]:
    """Renders a miniature HiDPI QPixmap preview of template HTML.

    Returns ``(pixmap, was_clipped)``.
    """
    is_light = theme_mode == "light"
    page_bg = QColor("#f8fafc") if is_light else QColor("#0f172a")
    safe_dpr = max(1.0, float(dpr))

    doc = _build_thumbnail_document(content_html, doc_width=doc_width, theme_mode=theme_mode)
    content_h = max(48.0, float(doc.size().height()))
    scale = float(thumb_width) / float(max(1, doc_width))
    ideal_thumb_h = max(56, int(math.ceil(content_h * scale)))
    was_clipped = ideal_thumb_h > max_thumb_height
    final_h = min(max_thumb_height, ideal_thumb_h)

    px_w = max(1, int(math.ceil(thumb_width * safe_dpr)))
    px_h = max(1, int(math.ceil(final_h * safe_dpr)))
    pixmap = QPixmap(px_w, px_h)
    pixmap.setDevicePixelRatio(safe_dpr)
    pixmap.fill(page_bg)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    painter.save()
    painter.scale(scale, scale)
    clip_doc_h = float(final_h) / max(scale, 0.01)
    doc.drawContents(painter, QRectF(0.0, 0.0, float(doc_width), clip_doc_h))
    painter.restore()

    if was_clipped:
        fade_h = min(38.0, final_h * 0.28)
        fade = QLinearGradient(0.0, float(final_h) - fade_h, 0.0, float(final_h))
        transparent_bg = QColor(page_bg)
        transparent_bg.setAlpha(0)
        fade.setColorAt(0.0, transparent_bg)
        fade.setColorAt(0.75, QColor(page_bg.red(), page_bg.green(), page_bg.blue(), 220))
        fade.setColorAt(1.0, page_bg)
        painter.fillRect(QRectF(0.0, float(final_h) - fade_h, float(thumb_width), fade_h), QBrush(fade))

    painter.end()
    return pixmap, was_clipped


def _normalize_template_item(item: Any, *, is_builtin: bool) -> Optional[Dict[str, Any]]:
    if isinstance(item, dict):
        title = str(item.get("title") or "").strip()
        if not title:
            return None
        builtin_key = item.get("builtin_key") if is_builtin else None
        if is_builtin and not builtin_key:
            builtin_key = title
        return {
            "id": item.get("id") if not is_builtin else None,
            "builtin_key": builtin_key,
            "title": title,
            "content_html": str(item.get("content_html") or ""),
            "is_builtin": bool(is_builtin),
            "is_customized": bool(item.get("is_customized", False)) if is_builtin else False,
        }
    title = str(item or "").strip()
    if not title:
        return None
    content_html = TICKET_SKELETONS.get(title, "") if is_builtin else ""
    return {
        "id": None,
        "builtin_key": title if is_builtin else None,
        "title": title,
        "content_html": content_html,
        "is_builtin": bool(is_builtin),
        "is_customized": False,
    }


def _default_builtin_items() -> List[Dict[str, Any]]:
    return [
        {
            "id": None,
            "builtin_key": key,
            "title": key,
            "content_html": html,
            "is_builtin": True,
            "is_customized": False,
        }
        for key, html in TICKET_SKELETONS.items()
    ]


class TemplatePreviewPopup(QWidget):
    """Frameless translucent hover thumbnail card shown next to the open Template menu."""

    CARD_WIDTH = 312
    THUMB_WIDTH = 284
    MAX_THUMB_HEIGHT = 205
    MARGIN = 4

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setObjectName("templatePreviewPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._thumb_cache: Dict[Tuple[str, bool, int, str, float], Tuple[QPixmap, bool]] = {}
        self._current_title: str = ""
        self._current_badge: str = ""
        self._preview_plain_text: str = ""
        self._current_pixmap: QPixmap = QPixmap()
        self._theme_mode: str = _current_theme_mode()

        self.setFixedWidth(self.CARD_WIDTH)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.lbl_title = QLabel("", self)
        self.lbl_title.setObjectName("templatePreviewTitle")
        self.lbl_title.setMaximumWidth(190)
        header.addWidget(self.lbl_title, 1)

        self.lbl_badge = QLabel("", self)
        self.lbl_badge.setObjectName("templatePreviewBadge")
        header.addWidget(self.lbl_badge, 0, Qt.AlignmentFlag.AlignRight)
        root.addLayout(header)

        self.thumb_frame = QFrame(self)
        self.thumb_frame.setObjectName("templatePreviewThumbFrame")
        thumb_layout = QVBoxLayout(self.thumb_frame)
        thumb_layout.setContentsMargins(1, 1, 1, 1)
        thumb_layout.setSpacing(0)

        self.lbl_thumb = QLabel(self.thumb_frame)
        self.lbl_thumb.setObjectName("templatePreviewThumb")
        self.lbl_thumb.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        thumb_layout.addWidget(self.lbl_thumb)
        root.addWidget(self.thumb_frame)

        self.lbl_hint = QLabel("Click to insert  •  ✏️ to edit", self)
        self.lbl_hint.setObjectName("templatePreviewHint")
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignLeft)
        root.addWidget(self.lbl_hint)

        self._apply_palette_styles(self._theme_mode)

    @property
    def current_title(self) -> str:
        return self._current_title

    @property
    def current_badge(self) -> str:
        return self._current_badge

    @property
    def preview_plain_text(self) -> str:
        return self._preview_plain_text

    @property
    def thumbnail_pixmap(self) -> QPixmap:
        return self._current_pixmap

    def _apply_palette_styles(self, theme_mode: str) -> None:
        is_light = theme_mode == "light"
        if is_light:
            self.lbl_title.setStyleSheet(
                "color: #0f172a; font-size: 9.5pt; font-weight: 700; background: transparent;"
            )
            self.thumb_frame.setStyleSheet(
                "QFrame#templatePreviewThumbFrame { "
                "background-color: #f8fafc; border: 1px solid rgba(2, 132, 199, 0.35); border-radius: 7px; }"
            )
            self.lbl_hint.setStyleSheet(
                "color: #475569; font-size: 8pt; font-weight: 500; background: transparent;"
            )
        else:
            self.lbl_title.setStyleSheet(
                "color: #f8fafc; font-size: 9.5pt; font-weight: 700; background: transparent;"
            )
            self.thumb_frame.setStyleSheet(
                "QFrame#templatePreviewThumbFrame { "
                "background-color: #0f172a; border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 7px; }"
            )
            self.lbl_hint.setStyleSheet(
                "color: #94a3b8; font-size: 8pt; font-weight: 500; background: transparent;"
            )

    def _apply_badge_style(self, badge_text: str, is_light: bool) -> None:
        if "Edited" in badge_text:
            style = (
                "color: #92400e; background-color: rgba(251, 191, 36, 0.25); "
                "border: 1px solid rgba(217, 119, 6, 0.55); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
                if is_light
                else "color: #fbbf24; background-color: rgba(245, 158, 11, 0.16); "
                "border: 1px solid rgba(245, 158, 11, 0.55); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
            )
        elif badge_text == "Built-in":
            style = (
                "color: #0369a1; background-color: rgba(56, 189, 248, 0.18); "
                "border: 1px solid rgba(2, 132, 199, 0.45); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
                if is_light
                else "color: #38bdf8; background-color: rgba(56, 189, 248, 0.14); "
                "border: 1px solid rgba(56, 189, 248, 0.48); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
            )
        else:
            style = (
                "color: #6d28d9; background-color: rgba(168, 85, 247, 0.16); "
                "border: 1px solid rgba(124, 58, 237, 0.45); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
                if is_light
                else "color: #c084fc; background-color: rgba(168, 85, 247, 0.16); "
                "border: 1px solid rgba(168, 85, 247, 0.52); border-radius: 5px; "
                "padding: 1px 6px; font-size: 7.5pt; font-weight: 700;"
            )
        self.lbl_badge.setStyleSheet(style)

    def show_for_item(
        self,
        menu: QMenu,
        anchor_widget: QWidget,
        item: Dict[str, Any],
        *,
        editable: bool,
    ) -> None:
        """Populates and positions the thumbnail preview beside the open Template menu."""
        theme_mode = _current_theme_mode()
        is_light = theme_mode == "light"
        if theme_mode != self._theme_mode:
            self._theme_mode = theme_mode
            self._apply_palette_styles(theme_mode)

        title = str(item.get("title") or "")
        content_html = str(item.get("content_html") or "")
        is_builtin = bool(item.get("is_builtin"))
        is_customized = bool(item.get("is_customized"))

        if is_builtin:
            badge_text = "Built-in • Edited" if is_customized else "Built-in"
        else:
            badge_text = "Custom"

        self._current_title = title
        self._current_badge = badge_text
        self._preview_plain_text = extract_template_preview_text(content_html)

        elided = self.lbl_title.fontMetrics().elidedText(
            title, Qt.TextElideMode.ElideRight, 185
        )
        self.lbl_title.setText(elided)
        self.lbl_badge.setText(badge_text)
        self._apply_badge_style(badge_text, is_light)
        self.lbl_hint.setText("Click to insert  •  ✏️ to edit" if editable else "Click to insert")

        dpr = max(1.0, float(self.devicePixelRatioF()))
        cache_key = (title, is_customized, hash(content_html), theme_mode, dpr)
        cached = self._thumb_cache.get(cache_key)
        if cached is None:
            pixmap, was_clipped = render_template_thumbnail_pixmap(
                content_html,
                thumb_width=self.THUMB_WIDTH,
                max_thumb_height=self.MAX_THUMB_HEIGHT,
                theme_mode=theme_mode,
                dpr=dpr,
            )
            cached = (pixmap, was_clipped)
            self._thumb_cache[cache_key] = cached

        pixmap, _was_clipped = cached
        self._current_pixmap = pixmap
        logical_h = max(48, int(round(pixmap.height() / max(1.0, pixmap.devicePixelRatio()))))
        self.lbl_thumb.setPixmap(pixmap)
        self.lbl_thumb.setFixedSize(self.THUMB_WIDTH, logical_h)
        self.thumb_frame.setFixedSize(self.THUMB_WIDTH + 2, logical_h + 2)

        self.layout().activate()
        self.adjustSize()
        size = self.sizeHint()
        popup_w = max(self.CARD_WIDTH, size.width())
        popup_h = size.height()
        self.resize(popup_w, popup_h)

        # Anchor horizontally beside the menu, flipping left if near screen edge
        menu_tl = menu.mapToGlobal(QPoint(0, 0))
        row_tl = anchor_widget.mapToGlobal(QPoint(0, 0))
        screen = QGuiApplication.screenAt(menu_tl) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)

        x = menu_tl.x() + menu.width() + 8
        if x + popup_w > avail.right() + 1:
            left_x = menu_tl.x() - popup_w - 8
            if left_x >= avail.left():
                x = left_x
            else:
                x = max(avail.left(), avail.right() - popup_w + 1)

        y = row_tl.y() - 10
        y = max(avail.top(), min(y, avail.bottom() - popup_h + 1))

        self.move(int(x), int(y))
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        rect = QRectF(self.rect())
        if rect.width() > 8.0 and rect.height() > 8.0:
            painter = QPainter(self)
            paint_iridescent_glass_surface(
                painter,
                rect,
                phase=0.22,
                animated=is_global_glass_menu_enabled(),
                radius=12.0,
                inset=2.0,
                theme_mode=self._theme_mode,
            )
            painter.end()
        super().paintEvent(event)


class TemplateMenuRowWidget(QFrame):
    """Single interactive template menu row: click name to insert, click ✏️ to edit."""

    def __init__(
        self,
        item: Dict[str, Any],
        menu: "TemplateMenu",
        action: QWidgetAction,
        *,
        on_edit: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        super().__init__(menu)
        self.item = item
        self._menu = menu
        self._action = action
        self._on_edit = on_edit
        self._highlighted = False

        self.setObjectName("templateMenuRow")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        self.setMinimumWidth(252)
        self.setFixedHeight(30)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 4, 2)
        layout.setSpacing(6)

        title = str(item.get("title") or "")
        # Escape '&' so Qt does not turn it into a mnemonic (e.g. "Maintenance & Change Plan")
        self.btn_insert = QPushButton(title.replace("&", "&&"), self)
        self.btn_insert.setObjectName("templateRowInsertBtn")
        self.btn_insert.setFlat(True)
        self.btn_insert.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_insert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert.setMouseTracking(True)
        # Deliberately no Qt toolTip() on btn_insert so AuroraToolTipManager does not collide with thumbnail preview
        self.btn_insert.clicked.connect(self._on_insert_clicked)
        self.btn_insert.installEventFilter(self)
        layout.addWidget(self.btn_insert, 1)

        self.btn_edit: Optional[QToolButton] = None
        if on_edit is not None:
            self.btn_edit = QToolButton(self)
            self.btn_edit.setObjectName("templateRowEditBtn")
            self.btn_edit.setText("✏️")
            self.btn_edit.setFixedSize(24, 22)
            self.btn_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_edit.setToolTip(f"Edit '{title}'")
            self.btn_edit.clicked.connect(self._on_edit_clicked)
            self.btn_edit.installEventFilter(self)
            layout.addWidget(self.btn_edit, 0, Qt.AlignmentFlag.AlignRight)

        self._apply_row_style()

    def _apply_row_style(self) -> None:
        is_light = _current_theme_mode() == "light"
        if self._highlighted:
            if is_light:
                frame_css = (
                    "QFrame#templateMenuRow { background-color: rgba(2, 132, 199, 0.14); "
                    "border: 1px solid rgba(124, 58, 237, 0.45); border-radius: 6px; margin: 1px 2px; }"
                )
                text_color = "#0f172a"
            else:
                frame_css = (
                    "QFrame#templateMenuRow { background-color: rgba(56, 249, 255, 0.16); "
                    "border: 1px solid rgba(168, 85, 247, 0.55); border-radius: 6px; margin: 1px 2px; }"
                )
                text_color = "#ffffff"
        else:
            frame_css = (
                "QFrame#templateMenuRow { background: transparent; "
                "border: 1px solid transparent; border-radius: 6px; margin: 1px 2px; }"
            )
            text_color = "#0f172a" if is_light else "#f1f5f9"

        edit_hover_bg = "rgba(2, 132, 199, 0.20)" if is_light else "rgba(56, 249, 255, 0.22)"
        edit_border = "rgba(2, 132, 199, 0.45)" if is_light else "rgba(56, 189, 248, 0.55)"

        self.setStyleSheet(frame_css)
        self.btn_insert.setStyleSheet(
            f"QPushButton#templateRowInsertBtn {{ "
            f"background: transparent; border: none; text-align: left; "
            f"color: {text_color}; font-size: 9.5pt; padding: 2px 4px; }}"
        )
        if self.btn_edit is not None:
            self.btn_edit.setStyleSheet(
                f"QToolButton#templateRowEditBtn {{ "
                f"background: transparent; border: 1px solid transparent; border-radius: 4px; "
                f"padding: 1px; font-size: 10pt; color: {text_color}; }}"
                f"QToolButton#templateRowEditBtn:hover {{ "
                f"background-color: {edit_hover_bg}; border: 1px solid {edit_border}; }}"
            )

    def set_row_highlighted(self, highlighted: bool) -> None:
        if self._highlighted != highlighted:
            self._highlighted = highlighted
            self._apply_row_style()

    def build_edit_payload(self) -> Dict[str, Any]:
        return {
            "is_builtin": bool(self.item.get("is_builtin")),
            "builtin_key": self.item.get("builtin_key"),
            "template_id": self.item.get("id"),
            "title": str(self.item.get("title") or ""),
        }

    def _on_insert_clicked(self) -> None:
        self._menu.hide_preview()
        self._menu.close()
        self._action.trigger()

    def _on_edit_clicked(self) -> None:
        self._menu.hide_preview()
        self._menu.close()
        if self._on_edit is not None:
            self._on_edit(self.build_edit_payload())

    def enterEvent(self, event) -> None:  # noqa: N802
        self._menu.notify_row_hovered(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._menu.schedule_preview_hide(self)
        super().leaveEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        etype = event.type()
        if etype in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            self._menu.notify_row_hovered(self)
        elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            self._menu.schedule_preview_hide(self)
        return super().eventFilter(watched, event)


class TemplateMenu(IridescentGlassMenu):
    """IridescentGlassMenu hosting template row widgets and a single shared hover preview card."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("", parent)
        self.setObjectName("templateMenu")
        self.preview_popup = TemplatePreviewPopup(self)
        self._rows: List[TemplateMenuRowWidget] = []
        self._row_by_action: Dict[QWidgetAction, TemplateMenuRowWidget] = {}
        self._active_row: Optional[TemplateMenuRowWidget] = None
        self._pending_leave_row: Optional[TemplateMenuRowWidget] = None
        self._editable: bool = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(60)
        self._hide_timer.timeout.connect(self._on_leave_timeout)

        self.hovered.connect(self._on_menu_action_hovered)
        self.aboutToHide.connect(self.hide_preview)

    def register_row(
        self,
        action: QWidgetAction,
        row: TemplateMenuRowWidget,
        *,
        editable: bool,
    ) -> None:
        self._rows.append(row)
        self._row_by_action[action] = row
        if editable:
            self._editable = True

    def get_row_widgets(self) -> List[TemplateMenuRowWidget]:
        return list(self._rows)

    def get_row_widget(self, title: str) -> Optional[TemplateMenuRowWidget]:
        target = (title or "").strip().lower()
        for row in self._rows:
            if str(row.item.get("title") or "").strip().lower() == target:
                return row
        return None

    def notify_row_hovered(self, row: TemplateMenuRowWidget) -> None:
        self._hide_timer.stop()
        self._pending_leave_row = None
        if self._active_row is not None and self._active_row is not row:
            self._active_row.set_row_highlighted(False)
        self._active_row = row
        row.set_row_highlighted(True)
        self.preview_popup.show_for_item(self, row, row.item, editable=self._editable)

    def schedule_preview_hide(self, row: TemplateMenuRowWidget) -> None:
        self._pending_leave_row = row
        self._hide_timer.start()

    def _on_leave_timeout(self) -> None:
        pending = self._pending_leave_row
        self._pending_leave_row = None
        if pending is None or pending is not self._active_row:
            return
        if not pending.underMouse():
            self.hide_preview()

    def _on_menu_action_hovered(self, action) -> None:
        row = self._row_by_action.get(action)
        if row is not None:
            self.notify_row_hovered(row)
        else:
            self.hide_preview()

    def hide_preview(self) -> None:
        self._hide_timer.stop()
        self._pending_leave_row = None
        if self._active_row is not None:
            try:
                self._active_row.set_row_highlighted(False)
            except RuntimeError:
                pass
            self._active_row = None
        try:
            if self.preview_popup is not None:
                self.preview_popup.hide()
        except RuntimeError:
            pass

    def _cleanup_preview(self) -> None:
        try:
            if self.preview_popup is not None:
                self.preview_popup.hide()
                self.preview_popup.deleteLater()
        except RuntimeError:
            pass

    def hideEvent(self, event) -> None:  # noqa: N802
        self.hide_preview()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.hide_preview()
        super().closeEvent(event)


def build_templates_menu(
    parent: Optional[QWidget],
    *,
    builtin_templates: Optional[list] = None,
    custom_templates: Optional[list] = None,
    on_insert: Callable[[str], None],
    on_edit: Optional[Callable[[Dict[str, Any]], None]] = None,
    on_add_new: Optional[Callable[[], None]] = None,
) -> TemplateMenu:
    """Builds a TemplateMenu with built-in templates, custom templates, Edit buttons, and hover previews."""
    menu = TemplateMenu(parent=parent)

    builtins: List[Dict[str, Any]] = []
    if builtin_templates is None:
        builtins = _default_builtin_items()
    else:
        for raw in builtin_templates:
            norm = _normalize_template_item(raw, is_builtin=True)
            if norm is not None:
                builtins.append(norm)

    def _append_row(item: Dict[str, Any]) -> None:
        title = item["title"]
        act = QWidgetAction(menu)
        act.setText(title)
        act.triggered.connect(lambda checked=False, t=title: on_insert(t))
        row = TemplateMenuRowWidget(item, menu, act, on_edit=on_edit)
        act.setDefaultWidget(row)
        menu.addAction(act)
        menu.register_row(act, row, editable=on_edit is not None)

    for item in builtins:
        _append_row(item)

    customs: List[Dict[str, Any]] = []
    if custom_templates:
        for raw in custom_templates:
            norm = _normalize_template_item(raw, is_builtin=False)
            if norm is not None:
                customs.append(norm)

    if customs:
        menu.addSeparator()
        for item in customs:
            _append_row(item)

    if on_add_new is not None:
        menu.addSeparator()
        act_add = menu.addAction("🔳 Add a new template")
        act_add.triggered.connect(on_add_new)

    return menu
