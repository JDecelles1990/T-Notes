"""Vector annotation items, PII redaction filters, and spotlight compositing for the Image Editor."""

from __future__ import annotations

import base64
import io
import math
from typing import Any, Optional
import uuid

from PIL import Image, ImageFilter
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)

from src.core.image_edit_model import (
    transform_point_for_canvas,
    transform_rect_for_canvas,
    transform_rotation_for_canvas,
)


def _qimage_to_pil_rgba(img: QImage) -> Image.Image:
    """Converts a QImage ROI cleanly into a Pillow RGBA Image without disk I/O."""
    conv = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = conv.width(), conv.height()
    ptr = conv.constBits()
    raw = bytes(ptr[: conv.sizeInBytes()])
    stride = conv.bytesPerLine()
    return Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", stride, 1).copy()


def _pil_rgba_to_qimage(pil_img: Image.Image) -> QImage:
    """Converts a Pillow RGBA Image into a detached ARGB32_Premultiplied QImage."""
    rgba = pil_img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    w, h = rgba.size
    qimg = QImage(data, w, h, w * 4, QImage.Format_RGBA8888).copy()
    return qimg.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _encode_qimage_b64(img: QImage) -> tuple[str, str]:
    """Encodes an overlay QImage as compact base64 PNG (alpha) or JPEG 85%."""
    if img.isNull():
        return "png", ""
    use_png = img.hasAlphaChannel()
    fmt = "PNG" if use_png else "JPEG"
    qual = -1 if use_png else 85
    arr = QByteArray()
    buf = QBuffer(arr)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, fmt, qual)
    buf.close()
    return fmt.lower(), base64.b64encode(bytes(arr.data())).decode("ascii")


def _decode_qimage_b64(b64_data: str, fmt: str = "png") -> Optional[QImage]:
    if not b64_data:
        return None
    try:
        raw = base64.b64decode(b64_data.encode("ascii"))
    except (ValueError, TypeError):
        return None
    qimg = QImage()
    if not qimg.loadFromData(raw, fmt.upper()):
        if not qimg.loadFromData(raw):
            return None
    return qimg.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _contrast_text_color(bg: QColor) -> QColor:
    """Returns black or white for maximum contrast over a solid badge background."""
    lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
    return QColor("#0b1120") if lum > 155 else QColor("#ffffff")


def apply_redaction_region(
    source_image: QImage,
    rect: QRect,
    *,
    mode: str = "pixelate",
    strength: int = 14,
    color: Optional[QColor] = None,
) -> Optional[QImage]:
    """Computes a redacted QImage patch for *rect* from *source_image*."""
    if source_image.isNull():
        return None
    norm = rect.normalized()
    bounds = QRect(0, 0, source_image.width(), source_image.height())
    clipped = norm.intersected(bounds)
    if clipped.width() <= 0 or clipped.height() <= 0:
        return None

    m = str(mode or "pixelate").strip().lower()
    s = max(4, min(40, int(strength)))

    if m == "blackout":
        patch = QImage(clipped.size(), QImage.Format_ARGB32_Premultiplied)
        patch.fill(color if color is not None and color.isValid() else QColor("#000000"))
        return patch

    if m == "blur":
        pad = max(8, int(round(s * 1.4)))
        padded = clipped.adjusted(-pad, -pad, pad, pad).intersected(bounds)
        roi = source_image.copy(padded)
        pil_roi = _qimage_to_pil_rgba(roi)
        radius = max(2.0, s * 0.65)
        blurred = pil_roi.filter(ImageFilter.GaussianBlur(radius=radius))
        ox = clipped.left() - padded.left()
        oy = clipped.top() - padded.top()
        cropped = blurred.crop((ox, oy, ox + clipped.width(), oy + clipped.height()))
        return _pil_rgba_to_qimage(cropped)

    # Default: pixelate / mosaic
    roi = source_image.copy(clipped)
    pil_roi = _qimage_to_pil_rgba(roi)
    rw, rh = pil_roi.size
    sw = max(1, rw // s)
    sh = max(1, rh // s)
    small = pil_roi.resize((sw, sh), resample=Image.Resampling.BILINEAR)
    mosaic = small.resize((rw, rh), resample=Image.Resampling.NEAREST)
    return _pil_rgba_to_qimage(mosaic)


class AnnotationItem:
    """Movable, rotatable, resizable, serializable vector/image annotation object."""

    TYPE_PEN = "pen"
    TYPE_HIGHLIGHTER = "highlighter"
    TYPE_LINE = "line"
    TYPE_ARROW = "arrow"
    TYPE_CIRCLE = "circle"
    TYPE_RECTANGLE = "rectangle"
    TYPE_TEXT = "text"
    TYPE_REDACT = "redact"
    TYPE_STEP = "step"
    TYPE_SPOTLIGHT = "spotlight"
    TYPE_IMAGE = "image"

    RECT_TYPES = (
        TYPE_RECTANGLE,
        TYPE_CIRCLE,
        TYPE_TEXT,
        TYPE_REDACT,
        TYPE_STEP,
        TYPE_SPOTLIGHT,
        TYPE_IMAGE,
    )
    POINT_TYPES = (TYPE_PEN, TYPE_HIGHLIGHTER, TYPE_LINE, TYPE_ARROW)

    TYPE_ICONS: dict[str, str] = {
        TYPE_PEN: "✏️",
        TYPE_HIGHLIGHTER: "🖍️",
        TYPE_LINE: "📏",
        TYPE_ARROW: "➡️",
        TYPE_CIRCLE: "⭕",
        TYPE_RECTANGLE: "🔲",
        TYPE_TEXT: "🔤",
        TYPE_REDACT: "🕶️",
        TYPE_STEP: "①",
        TYPE_SPOTLIGHT: "🔦",
        TYPE_IMAGE: "🖼️",
    }

    def __init__(
        self,
        item_type: str,
        color: QColor,
        stroke_width: int = 4,
        rect: Optional[QRect] = None,
        points: Optional[list[QPoint]] = None,
        text: str = "",
        font_size: int = 18,
        draw_border: bool = False,
        rotation: float = 0.0,
        *,
        item_id: str = "",
        opacity: float = 1.0,
        fill_mode: str = "none",
        stroke_style: str = "solid",
        corner_radius: int = 0,
        arrow_style: str = "single",
        redact_mode: str = "pixelate",
        redact_strength: int = 14,
        step_number: int = 1,
        spotlight_shape: str = "rect",
        spotlight_dim: float = 0.58,
        font_family: str = "sans",
        text_bold: bool = True,
        text_shadow: bool = True,
        text_bg_fill: bool = False,
        overlay_image: Optional[QImage] = None,
        visible: bool = True,
        locked: bool = False,
        label: str = "",
    ):
        self.item_id = item_id or uuid.uuid4().hex[:12]
        self.item_type = item_type
        self.color = QColor(color)
        self.stroke_width = max(1, int(stroke_width))
        self.rect = QRect(rect) if rect else QRect()
        self.points = [QPoint(p) for p in points] if points else []
        self.text = text
        self.font_size = max(8, min(96, int(font_size)))
        self.draw_border = bool(draw_border)
        self.rotation = float(rotation) % 360.0

        self.opacity = max(0.1, min(1.0, float(opacity)))
        self.fill_mode = fill_mode if fill_mode in ("none", "translucent", "solid") else "none"
        self.stroke_style = stroke_style if stroke_style in ("solid", "dashed") else "solid"
        self.corner_radius = max(0, min(40, int(corner_radius)))
        self.arrow_style = arrow_style if arrow_style in ("single", "double") else "single"
        self.redact_mode = redact_mode if redact_mode in ("blur", "pixelate", "blackout") else "pixelate"
        self.redact_strength = max(4, min(40, int(redact_strength)))
        self.step_number = max(1, min(999, int(step_number)))
        self.spotlight_shape = spotlight_shape if spotlight_shape in ("rect", "ellipse") else "rect"
        self.spotlight_dim = max(0.2, min(0.9, float(spotlight_dim)))
        self.font_family = font_family if font_family in ("sans", "mono") else "sans"
        self.text_bold = bool(text_bold)
        self.text_shadow = bool(text_shadow)
        self.text_bg_fill = bool(text_bg_fill)
        self.overlay_image: Optional[QImage] = (
            overlay_image.copy() if overlay_image is not None and not overlay_image.isNull() else None
        )
        self.visible = bool(visible)
        self.locked = bool(locked)
        self.label = str(label or "")

    def clone(self) -> "AnnotationItem":
        return AnnotationItem(
            item_type=self.item_type,
            color=QColor(self.color),
            stroke_width=self.stroke_width,
            rect=QRect(self.rect) if self.rect.isValid() else None,
            points=[QPoint(p) for p in self.points],
            text=self.text,
            font_size=self.font_size,
            draw_border=self.draw_border,
            rotation=self.rotation,
            item_id=self.item_id,
            opacity=self.opacity,
            fill_mode=self.fill_mode,
            stroke_style=self.stroke_style,
            corner_radius=self.corner_radius,
            arrow_style=self.arrow_style,
            redact_mode=self.redact_mode,
            redact_strength=self.redact_strength,
            step_number=self.step_number,
            spotlight_shape=self.spotlight_shape,
            spotlight_dim=self.spotlight_dim,
            font_family=self.font_family,
            text_bold=self.text_bold,
            text_shadow=self.text_shadow,
            text_bg_fill=self.text_bg_fill,
            overlay_image=self.overlay_image,
            visible=self.visible,
            locked=self.locked,
            label=self.label,
        )

    def duplicate(self, offset_x: int = 16, offset_y: int = 16, *, next_step_number: Optional[int] = None) -> "AnnotationItem":
        dup = self.clone()
        dup.item_id = uuid.uuid4().hex[:12]
        dup.locked = False
        if dup.item_type == self.TYPE_STEP and next_step_number is not None:
            dup.step_number = max(1, min(999, int(next_step_number)))
        dup.translate(offset_x, offset_y)
        return dup

    def display_label(self) -> str:
        """Human-readable label for the Layers panel."""
        if self.label:
            return self.label
        icon = self.TYPE_ICONS.get(self.item_type, "◆")
        if self.item_type == self.TYPE_TEXT:
            snippet = " ".join(self.text.split())
            if len(snippet) > 16:
                snippet = snippet[:15] + "…"
            return f'{icon} "{snippet}"' if snippet else f"{icon} Text"
        if self.item_type == self.TYPE_REDACT:
            mode_lbl = {"blur": "Blur", "pixelate": "Pixelate", "blackout": "Blackout"}.get(self.redact_mode, "Redact")
            return f"{icon} {mode_lbl}"
        if self.item_type == self.TYPE_STEP:
            return f"{icon} Step {self.step_number}"
        if self.item_type == self.TYPE_SPOTLIGHT:
            return f"{icon} Spotlight"
        if self.item_type == self.TYPE_ARROW:
            return f"{icon} Arrow"
        if self.item_type == self.TYPE_IMAGE:
            return f"{icon} Image Overlay"
        names = {
            self.TYPE_PEN: "Pen",
            self.TYPE_HIGHLIGHTER: "Highlighter",
            self.TYPE_LINE: "Line",
            self.TYPE_CIRCLE: "Circle",
            self.TYPE_RECTANGLE: "Rectangle",
        }
        return f"{icon} {names.get(self.item_type, self.item_type.title())}"

    def rotate(self, angle_degrees: float) -> None:
        """Rotates this item clockwise by angle_degrees."""
        self.rotation = (self.rotation + angle_degrees) % 360.0

    def _effective_stroke_width(self) -> int:
        if self.item_type == self.TYPE_HIGHLIGHTER:
            return max(14, self.stroke_width * 4)
        return self.stroke_width

    def get_bounding_rect(self) -> QRect:
        """Returns the bounding box of this item in image pixel coordinates."""
        if self.item_type in self.RECT_TYPES:
            return self.rect.normalized()
        if self.item_type in self.POINT_TYPES and self.points:
            xs = [p.x() for p in self.points]
            ys = [p.y() for p in self.points]
            extra = max(10, int(self.stroke_width * 2.2)) if self.item_type == self.TYPE_ARROW else 0
            margin = max(6, self._effective_stroke_width() // 2 + 4 + extra // 2)
            return QRect(
                min(xs) - margin,
                min(ys) - margin,
                max(xs) - min(xs) + margin * 2,
                max(ys) - min(ys) + margin * 2,
            ).normalized()
        return QRect()

    def contains_point(self, pt: QPoint) -> bool:
        """Hit test checking whether point pt intersects this item for selection."""
        b_rect = self.get_bounding_rect()
        if not b_rect.isValid():
            return False

        check_pt = pt
        if abs(self.rotation) > 0.001:
            center = b_rect.center()
            rad = math.radians(-self.rotation)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)
            dx = pt.x() - center.x()
            dy = pt.y() - center.y()
            check_pt = QPoint(
                int(round(center.x() + dx * cos_a - dy * sin_a)),
                int(round(center.y() + dx * sin_a + dy * cos_a)),
            )

        if not b_rect.adjusted(-8, -8, 8, 8).contains(check_pt):
            return False

        if self.item_type in self.RECT_TYPES:
            return b_rect.adjusted(-4, -4, 4, 4).contains(check_pt)

        if self.item_type in self.POINT_TYPES:
            margin = max(6, self._effective_stroke_width() + 4)
            if self.item_type == self.TYPE_ARROW:
                margin = max(margin, int(self.stroke_width * 2.5) + 4)
            for p in self.points:
                if (p.x() - check_pt.x()) ** 2 + (p.y() - check_pt.y()) ** 2 <= margin ** 2:
                    return True
            for i in range(len(self.points) - 1):
                if self._dist_to_segment(check_pt, self.points[i], self.points[i + 1]) <= margin:
                    return True
            return False
        return False

    @staticmethod
    def _dist_to_segment(p: QPoint, p1: QPoint, p2: QPoint) -> float:
        l2 = (p1.x() - p2.x()) ** 2 + (p1.y() - p2.y()) ** 2
        if l2 == 0:
            return math.hypot(p.x() - p1.x(), p.y() - p1.y())
        t = max(0.0, min(1.0, ((p.x() - p1.x()) * (p2.x() - p1.x()) + (p.y() - p1.y()) * (p2.y() - p1.y())) / l2))
        proj_x = p1.x() + t * (p2.x() - p1.x())
        proj_y = p1.y() + t * (p2.y() - p1.y())
        return math.hypot(p.x() - proj_x, p.y() - proj_y)

    def translate(self, dx: int, dy: int) -> None:
        if self.rect.isValid():
            self.rect.translate(dx, dy)
        if self.points:
            for p in self.points:
                p.setX(p.x() + dx)
                p.setY(p.y() + dy)

    def apply_canvas_transform(self, kind: str, canvas_w: int, canvas_h: int) -> None:
        """Transforms this annotation so it stays pixel-aligned during whole-image rotate/flip."""
        if self.item_type in self.RECT_TYPES and self.rect.isValid():
            nr = self.rect.normalized()
            nx, ny, nw, nh = transform_rect_for_canvas(nr.x(), nr.y(), nr.width(), nr.height(), kind, canvas_w, canvas_h)
            self.rect = QRect(nx, ny, nw, nh)
            self.rotation = transform_rotation_for_canvas(self.rotation, kind)
            if self.item_type == self.TYPE_IMAGE and self.overlay_image is not None and not self.overlay_image.isNull():
                if kind == "rot_cw":
                    self.overlay_image = self.overlay_image.transformed(QTransform().rotate(90), Qt.SmoothTransformation)
                elif kind == "rot_ccw":
                    self.overlay_image = self.overlay_image.transformed(QTransform().rotate(-90), Qt.SmoothTransformation)
                elif kind == "flip_h":
                    self.overlay_image = self.overlay_image.transformed(QTransform().scale(-1, 1))
                elif kind == "flip_v":
                    self.overlay_image = self.overlay_image.transformed(QTransform().scale(1, -1))
        elif self.item_type in self.POINT_TYPES and self.points:
            transformed: list[QPoint] = []
            for p in self.points:
                nx, ny = transform_point_for_canvas(p.x(), p.y(), kind, canvas_w, canvas_h)
                transformed.append(QPoint(nx, ny))
            self.points = transformed
            self.rotation = transform_rotation_for_canvas(self.rotation, kind)

    def resize_to_bounding_rect(self, new_bounds: QRect, initial_item: "AnnotationItem") -> None:
        norm_bounds = new_bounds.normalized()
        if self.item_type in self.RECT_TYPES:
            self.rect = QRect(norm_bounds)
        elif self.item_type in self.POINT_TYPES and initial_item.points:
            extra = max(10, int(self.stroke_width * 2.2)) if self.item_type == self.TYPE_ARROW else 0
            margin = max(6, self._effective_stroke_width() // 2 + 4 + extra // 2)
            init_xs = [p.x() for p in initial_item.points]
            init_ys = [p.y() for p in initial_item.points]
            min_x, max_x = min(init_xs), max(init_xs)
            min_y, max_y = min(init_ys), max(init_ys)
            old_span_x = max_x - min_x
            old_span_y = max_y - min_y

            target_left = norm_bounds.left() + margin
            target_top = norm_bounds.top() + margin
            target_span_x = max(2, norm_bounds.width() - 2 * margin)
            target_span_y = max(2, norm_bounds.height() - 2 * margin)

            new_points: list[QPoint] = []
            for p in initial_item.points:
                nx = (
                    int(round(target_left + (p.x() - min_x) * (target_span_x / old_span_x)))
                    if old_span_x > 0
                    else norm_bounds.center().x()
                )
                ny = (
                    int(round(target_top + (p.y() - min_y) * (target_span_y / old_span_y)))
                    if old_span_y > 0
                    else norm_bounds.center().y()
                )
                new_points.append(QPoint(nx, ny))
            self.points = new_points

    def _pen_style(self) -> Qt.PenStyle:
        return Qt.DashLine if self.stroke_style == "dashed" else Qt.SolidLine

    def _shape_brush(self) -> QColor | Qt.BrushStyle:
        if self.fill_mode == "solid":
            return QColor(self.color)
        if self.fill_mode == "translucent":
            c = QColor(self.color)
            c.setAlpha(72)
            return c
        return Qt.NoBrush

    @staticmethod
    def _arrow_head_polygon(tip: QPointF, tail: QPointF, head_len: float, head_half_w: float) -> QPolygonF:
        dx = tip.x() - tail.x()
        dy = tip.y() - tail.y()
        dist = math.hypot(dx, dy)
        if dist < 1e-3:
            return QPolygonF()
        ux, uy = dx / dist, dy / dist
        px, py = -uy, ux
        base_x = tip.x() - ux * head_len
        base_y = tip.y() - uy * head_len
        return QPolygonF([
            tip,
            QPointF(base_x + px * head_half_w, base_y + py * head_half_w),
            QPointF(base_x - px * head_half_w, base_y - py * head_half_w),
        ])

    def build_spotlight_path(self) -> QPainterPath:
        """Returns the transformed cutout QPainterPath for a TYPE_SPOTLIGHT item."""
        r = QRectF(self.rect.normalized())
        path = QPainterPath()
        if not r.isValid() or r.width() <= 0 or r.height() <= 0:
            return path
        if self.spotlight_shape == "ellipse":
            path.addEllipse(r)
        elif self.corner_radius > 0:
            path.addRoundedRect(r, float(self.corner_radius), float(self.corner_radius))
        else:
            path.addRect(r)
        if abs(self.rotation) > 0.001:
            c = r.center()
            tr = QTransform().translate(c.x(), c.y()).rotate(self.rotation).translate(-c.x(), -c.y())
            path = tr.map(path)
        return path

    def render(self, painter: QPainter, source_image: Optional[QImage] = None) -> None:
        """Renders this item onto a QPainter at image coordinates."""
        if not self.visible:
            return
        if self.item_type == self.TYPE_SPOTLIGHT:
            # Rendered in unified scrim pass via render_spotlights()
            return

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(painter.opacity() * self.opacity)

        b_rect = self.get_bounding_rect()
        if not b_rect.isValid():
            painter.restore()
            return

        center = b_rect.center()
        if abs(self.rotation) > 0.001:
            painter.translate(center.x(), center.y())
            painter.rotate(self.rotation)
            painter.translate(-center.x(), -center.y())

        if self.item_type == self.TYPE_PEN and len(self.points) > 0:
            painter.setPen(QPen(self.color, self.stroke_width, self._pen_style(), Qt.RoundCap, Qt.RoundJoin))
            if len(self.points) == 1:
                painter.drawPoint(self.points[0])
            else:
                for i in range(len(self.points) - 1):
                    painter.drawLine(self.points[i], self.points[i + 1])

        elif self.item_type == self.TYPE_HIGHLIGHTER and len(self.points) > 0:
            hl_color = QColor(self.color)
            hl_color.setAlpha(95)
            hl_width = self._effective_stroke_width()
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(hl_color, hl_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            hl_path = QPainterPath()
            hl_path.moveTo(QPointF(self.points[0]))
            if len(self.points) == 1:
                hl_path.lineTo(QPointF(self.points[0].x() + 0.1, float(self.points[0].y())))
            else:
                for pt in self.points[1:]:
                    hl_path.lineTo(QPointF(pt))
            painter.drawPath(hl_path)

        elif self.item_type == self.TYPE_LINE and len(self.points) >= 2:
            painter.setPen(QPen(self.color, self.stroke_width, self._pen_style(), Qt.RoundCap, Qt.RoundJoin))
            painter.drawLine(self.points[0], self.points[1])

        elif self.item_type == self.TYPE_ARROW and len(self.points) >= 2:
            p0 = QPointF(self.points[0])
            p1 = QPointF(self.points[1])
            dx, dy = p1.x() - p0.x(), p1.y() - p0.y()
            dist = math.hypot(dx, dy)
            head_len = max(12.0, self.stroke_width * 3.5)
            head_len = min(head_len, dist * 0.45) if dist > 1 else head_len
            head_hw = head_len * 0.56
            ux, uy = (dx / dist, dy / dist) if dist > 1e-3 else (1.0, 0.0)
            shaft_start = QPointF(p0.x() + ux * (head_len * 0.72), p0.y() + uy * (head_len * 0.72)) if self.arrow_style == "double" else p0
            shaft_end = QPointF(p1.x() - ux * (head_len * 0.72), p1.y() - uy * (head_len * 0.72))
            if dist > 1:
                painter.setPen(QPen(self.color, self.stroke_width, self._pen_style(), Qt.RoundCap, Qt.RoundJoin))
                painter.drawLine(shaft_start, shaft_end)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.color)
            poly_end = self._arrow_head_polygon(p1, p0, head_len, head_hw)
            if not poly_end.isEmpty():
                painter.drawPolygon(poly_end)
            if self.arrow_style == "double":
                poly_start = self._arrow_head_polygon(p0, p1, head_len, head_hw)
                if not poly_start.isEmpty():
                    painter.drawPolygon(poly_start)

        elif self.item_type == self.TYPE_RECTANGLE:
            painter.setPen(QPen(self.color, self.stroke_width, self._pen_style(), Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(self._shape_brush())
            r = self.rect.normalized()
            if self.corner_radius > 0:
                painter.drawRoundedRect(r, float(self.corner_radius), float(self.corner_radius))
            else:
                painter.drawRect(r)

        elif self.item_type == self.TYPE_CIRCLE:
            painter.setPen(QPen(self.color, self.stroke_width, self._pen_style(), Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(self._shape_brush())
            painter.drawEllipse(self.rect.normalized())

        elif self.item_type == self.TYPE_REDACT:
            r = self.rect.normalized()
            if r.width() > 0 and r.height() > 0:
                if self.redact_mode == "blackout" or source_image is None or source_image.isNull():
                    fill_col = self.color if self.redact_mode == "blackout" else QColor("#1e293b")
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(fill_col)
                    painter.drawRect(r)
                else:
                    patch = apply_redaction_region(
                        source_image,
                        r,
                        mode=self.redact_mode,
                        strength=self.redact_strength,
                        color=self.color,
                    )
                    if patch is not None and not patch.isNull():
                        target = r.intersected(QRect(0, 0, source_image.width(), source_image.height()))
                        if target.isValid():
                            painter.drawImage(target, patch)

        elif self.item_type == self.TYPE_STEP:
            r = self.rect.normalized()
            diameter = max(16, min(r.width(), r.height()))
            cx, cy = r.center().x(), r.center().y()
            circle_r = QRectF(cx - diameter / 2.0, cy - diameter / 2.0, diameter, diameter)
            painter.setPen(QPen(QColor("#ffffff"), max(2.0, diameter * 0.08)))
            painter.setBrush(self.color)
            painter.drawEllipse(circle_r)
            txt_col = _contrast_text_color(self.color)
            label_str = str(self.step_number)
            pt_scale = 0.48 if len(label_str) <= 1 else (0.40 if len(label_str) == 2 else 0.32)
            font = QFont("Segoe UI", max(8, int(round(diameter * pt_scale))), QFont.Bold)
            painter.setFont(font)
            painter.setPen(txt_col)
            painter.drawText(circle_r, Qt.AlignCenter, label_str)

        elif self.item_type == self.TYPE_IMAGE and self.overlay_image is not None and not self.overlay_image.isNull():
            painter.drawImage(self.rect.normalized(), self.overlay_image)

        elif self.item_type == self.TYPE_TEXT and self.text:
            r = self.rect.normalized()
            if self.text_bg_fill or self.draw_border:
                painter.setBrush(QColor(0, 0, 0, 170))
                if self.draw_border:
                    painter.setPen(QPen(self.color, max(1, self.stroke_width // 2), self._pen_style()))
                else:
                    painter.setPen(Qt.NoPen)
                painter.drawRoundedRect(r, 4, 4)

            family = "Consolas" if self.font_family == "mono" else "Arial"
            weight = QFont.Bold if self.text_bold else QFont.Normal
            font = QFont(family, self.font_size, weight)
            painter.setFont(font)
            text_rect = r.adjusted(6, 6, -6, -6) if (self.draw_border or self.text_bg_fill) else r

            if self.text_shadow:
                painter.setPen(QColor(0, 0, 0, 230))
                for dx, dy in ((-2, -2), (-2, 2), (2, -2), (2, 2), (0, 2), (2, 0), (0, -2), (-2, 0), (-1, -1), (1, 1)):
                    painter.drawText(
                        text_rect.translated(dx, dy),
                        Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop,
                        self.text,
                    )

            painter.setPen(self.color)
            painter.drawText(text_rect, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, self.text)

        painter.restore()

    def to_dict(self) -> dict[str, Any]:
        """Serializes this item to a JSON-safe dictionary."""
        data: dict[str, Any] = {
            "id": self.item_id,
            "type": self.item_type,
            "color": self.color.name(QColor.HexRgb),
            "stroke_width": int(self.stroke_width),
            "rect": [self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()] if self.rect.isValid() else None,
            "points": [[p.x(), p.y()] for p in self.points],
            "text": self.text,
            "font_size": int(self.font_size),
            "draw_border": bool(self.draw_border),
            "rotation": round(float(self.rotation), 3),
            "opacity": round(float(self.opacity), 3),
            "fill_mode": self.fill_mode,
            "stroke_style": self.stroke_style,
            "corner_radius": int(self.corner_radius),
            "arrow_style": self.arrow_style,
            "redact_mode": self.redact_mode,
            "redact_strength": int(self.redact_strength),
            "step_number": int(self.step_number),
            "spotlight_shape": self.spotlight_shape,
            "spotlight_dim": round(float(self.spotlight_dim), 3),
            "font_family": self.font_family,
            "text_bold": bool(self.text_bold),
            "text_shadow": bool(self.text_shadow),
            "text_bg_fill": bool(self.text_bg_fill),
            "visible": bool(self.visible),
            "locked": bool(self.locked),
            "label": self.label,
        }
        if self.item_type == self.TYPE_IMAGE and self.overlay_image is not None and not self.overlay_image.isNull():
            fmt, b64 = _encode_qimage_b64(self.overlay_image)
            data["overlay_fmt"] = fmt
            data["overlay_b64"] = b64
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnnotationItem":
        raw_rect = data.get("rect")
        rect = None
        if isinstance(raw_rect, (list, tuple)) and len(raw_rect) == 4:
            rect = QRect(int(raw_rect[0]), int(raw_rect[1]), int(raw_rect[2]), int(raw_rect[3]))
        raw_pts = data.get("points") or []
        points = [QPoint(int(p[0]), int(p[1])) for p in raw_pts if isinstance(p, (list, tuple)) and len(p) >= 2]
        overlay = None
        if data.get("type") == cls.TYPE_IMAGE and data.get("overlay_b64"):
            overlay = _decode_qimage_b64(str(data["overlay_b64"]), str(data.get("overlay_fmt", "png")))
        return cls(
            item_type=str(data.get("type", cls.TYPE_PEN)),
            color=QColor(str(data.get("color", "#ff3b30"))),
            stroke_width=int(data.get("stroke_width", 4)),
            rect=rect,
            points=points,
            text=str(data.get("text", "")),
            font_size=int(data.get("font_size", 18)),
            draw_border=bool(data.get("draw_border", False)),
            rotation=float(data.get("rotation", 0.0)),
            item_id=str(data.get("id", "")),
            opacity=float(data.get("opacity", 1.0)),
            fill_mode=str(data.get("fill_mode", "none")),
            stroke_style=str(data.get("stroke_style", "solid")),
            corner_radius=int(data.get("corner_radius", 0)),
            arrow_style=str(data.get("arrow_style", "single")),
            redact_mode=str(data.get("redact_mode", "pixelate")),
            redact_strength=int(data.get("redact_strength", 14)),
            step_number=int(data.get("step_number", 1)),
            spotlight_shape=str(data.get("spotlight_shape", "rect")),
            spotlight_dim=float(data.get("spotlight_dim", 0.58)),
            font_family=str(data.get("font_family", "sans")),
            text_bold=bool(data.get("text_bold", True)),
            text_shadow=bool(data.get("text_shadow", True)),
            text_bg_fill=bool(data.get("text_bg_fill", False)),
            overlay_image=overlay,
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            label=str(data.get("label", "")),
        )


def render_spotlights(
    painter: QPainter,
    canvas_w: int,
    canvas_h: int,
    items: list[AnnotationItem],
) -> None:
    """Renders one unified dimming scrim leaving all visible spotlight cutouts crisp (no double-darken)."""
    spots = [it for it in items if it.visible and it.item_type == AnnotationItem.TYPE_SPOTLIGHT]
    if not spots or canvas_w <= 0 or canvas_h <= 0:
        return

    full = QPainterPath()
    full.addRect(QRectF(0.0, 0.0, float(canvas_w), float(canvas_h)))
    cutout_paths: list[tuple[QPainterPath, AnnotationItem]] = []
    for sp in spots:
        cp = sp.build_spotlight_path()
        if not cp.isEmpty():
            full = full.subtracted(cp)
            cutout_paths.append((cp, sp))
    if not cutout_paths:
        return

    dim_strength = max(sp.spotlight_dim for sp in spots)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(0, 0, 0, int(round(max(0.2, min(0.9, dim_strength)) * 255))))
    painter.drawPath(full)

    for cp, sp in cutout_paths:
        painter.setBrush(Qt.NoBrush)
        ring_col = QColor(sp.color)
        ring_col.setAlpha(int(round(210 * sp.opacity)))
        painter.setPen(QPen(ring_col, max(1.5, float(sp.stroke_width) * 0.6), Qt.SolidLine))
        painter.drawPath(cp)
    painter.restore()
