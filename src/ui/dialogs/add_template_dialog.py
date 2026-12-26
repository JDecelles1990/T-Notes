"""Modal dialog to create and save rich-text custom ticket templates."""

import base64
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, Qt, QUrl
from PySide6.QtGui import (
    QAction,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QKeySequence,
    QTextCharFormat,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
    QTextListFormat,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.core.constants import JPEG_COMPRESSION_QUALITY, LOCAL_IMAGE_URL_PREFIX, TICKET_SKELETONS
from src.services.image_service import ImageService
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome, pick_cyber_color
from src.ui.components.glow_effect import apply_glow_to_buttons
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window


class TemplateEditor(QTextEdit):
    """Rich text editor supporting inline images, formatting, drag-and-drop, and full clipboard fidelity."""

    def __init__(self, image_service: Optional[ImageService] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.image_service = image_service
        self.in_memory_images: Dict[str, bytes] = {}
        self.setAcceptDrops(True)
        self.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                color: #cccccc;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 8px;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
                font-size: 10pt;
                selection-background-color: #264f78;
                selection-color: #ffffff;
            }
            QTextEdit:focus {
                border: 1px solid #007acc;
            }
        """)

    def compress_image_to_jpeg(self, source) -> Tuple[str, bytes, QImage]:
        """Compresses source image (bytes or QImage) to JPEG quality 82-85 and returns (image_name, jpeg_bytes, qimage)."""
        image_name = f"{uuid.uuid4().hex}.jpg"
        if self.image_service:
            name, _, jpeg_bytes, qimg = self.image_service.create_embedded_image(source)
            return name, jpeg_bytes, qimg

        # Fallback if image_service is not supplied
        if isinstance(source, QImage):
            qimg = source
        else:
            qimg = QImage()
            qimg.loadFromData(source)

        if qimg.hasAlphaChannel():
            converted = QImage(qimg.size(), QImage.Format_RGB32)
            converted.fill(0xFFFFFF)
            from PySide6.QtGui import QPainter
            painter = QPainter(converted)
            painter.drawImage(0, 0, qimg)
            painter.end()
            qimg = converted
        else:
            qimg = qimg.convertToFormat(QImage.Format_RGB32)

        byte_arr = QByteArray()
        buffer = QBuffer(byte_arr)
        buffer.open(QIODevice.WriteOnly)
        qimg.save(buffer, "JPEG", JPEG_COMPRESSION_QUALITY)
        jpeg_bytes = bytes(byte_arr.data())
        return image_name, jpeg_bytes, qimg

    def insert_image(self, source) -> None:
        """Compresses, caches, registers, and inserts image into the document."""
        try:
            image_name, jpeg_bytes, qimg = self.compress_image_to_jpeg(source)
            self.in_memory_images[image_name] = jpeg_bytes
            resource_url = f"{LOCAL_IMAGE_URL_PREFIX}{image_name}"
            self.document().addResource(QTextDocument.ImageResource, QUrl(resource_url), qimg)

            cursor = self.textCursor()
            cursor.insertImage(resource_url)
            cursor.insertBlock()
            self.setTextCursor(cursor)
        except Exception as e:
            QMessageBox.warning(self, "Image Error", f"Failed to insert image: {e}")

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if source.hasImage() or source.hasUrls() or source.hasText() or source.hasHtml():
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Handles pasting screenshots (Win+Shift+S / Ctrl+V) or image files with automatic compression."""
        if source.hasImage():
            qimage = source.imageData()
            if isinstance(qimage, QImage) and not qimage.isNull():
                self.insert_image(qimage)
                return

        if source.hasUrls():
            for url in source.urls():
                if url.isLocalFile():
                    path = Path(url.toLocalFile())
                    if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
                        try:
                            with open(path, "rb") as f:
                                self.insert_image(f.read())
                            return
                        except Exception as e:
                            QMessageBox.warning(self, "Image Load Error", f"Could not load image: {e}")

        super().insertFromMimeData(source)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            self.insertFromMimeData(event.mimeData())
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def createMimeDataFromSelection(self) -> QMimeData:
        """Preserves formatting and converts internal local image URLs to self-contained Base64 URIs on copy."""
        mime = super().createMimeDataFromSelection()
        if not mime or not mime.hasHtml():
            return mime

        html = mime.html()
        img_pattern = re.compile(r'(<img\s+[^>]*src=["\'])([^"\']+)(["\'][^>]*>)', re.IGNORECASE)

        def repl(m: re.Match) -> str:
            prefix = m.group(1)
            src = m.group(2)
            suffix = m.group(3)
            if src.startswith("data:") or src.startswith("http"):
                return m.group(0)
            raw_name = src.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            jpeg_bytes = self.in_memory_images.get(raw_name)
            if not jpeg_bytes:
                # Try getting from document resource
                res = self.document().resource(QTextDocument.ImageResource, QUrl(src))
                if isinstance(res, QImage) and not res.isNull():
                    _, jpeg_bytes, _ = self.compress_image_to_jpeg(res)
            if jpeg_bytes:
                b64 = base64.b64encode(jpeg_bytes).decode("ascii")
                return f'{prefix}data:image/jpeg;base64,{b64}{suffix}'
            return m.group(0)

        enriched_html = img_pattern.sub(repl, html)
        mime.setHtml(enriched_html)
        return mime

    def get_self_contained_html(self) -> str:
        """Returns the document HTML with all local image URIs converted to Base64 data URIs."""
        html = self.toHtml()
        img_pattern = re.compile(r'(<img\s+[^>]*src=["\'])([^"\']+)(["\'][^>]*>)', re.IGNORECASE)

        def repl(m: re.Match) -> str:
            prefix = m.group(1)
            src = m.group(2)
            suffix = m.group(3)
            if src.startswith("data:") or src.startswith("http"):
                return m.group(0)
            raw_name = src.replace(LOCAL_IMAGE_URL_PREFIX, "").split("/")[-1]
            jpeg_bytes = self.in_memory_images.get(raw_name)
            if not jpeg_bytes:
                res = self.document().resource(QTextDocument.ImageResource, QUrl(src))
                if isinstance(res, QImage) and not res.isNull():
                    _, jpeg_bytes, _ = self.compress_image_to_jpeg(res)
            if jpeg_bytes:
                b64 = base64.b64encode(jpeg_bytes).decode("ascii")
                return f'{prefix}data:image/jpeg;base64,{b64}{suffix}'
            return m.group(0)

        return img_pattern.sub(repl, html)

    def load_template_html(self, html: str) -> None:
        """Loads template HTML, unpacking embedded Base64 images into local resources."""
        self.in_memory_images.clear()
        data_uri_pattern = re.compile(
            r'''src=["']data:image/([a-zA-Z0-9+]+);base64,([A-Za-z0-9+/=\s]+)["']''',
            re.IGNORECASE,
        )

        def repl(match: re.Match) -> str:
            b64_str = match.group(2).replace("\n", "").replace("\r", "").strip()
            try:
                raw_bytes = base64.b64decode(b64_str)
                image_name, jpeg_bytes, qimg = self.compress_image_to_jpeg(raw_bytes)
                self.in_memory_images[image_name] = jpeg_bytes
                resource_url = f"{LOCAL_IMAGE_URL_PREFIX}{image_name}"
                self.document().addResource(QTextDocument.ImageResource, QUrl(resource_url), qimg)
                return f'src="{resource_url}"'
            except Exception:
                return match.group(0)

        processed_html = data_uri_pattern.sub(repl, html or "")
        self.setHtml(processed_html)


class AddTemplateDialog(QDialog):
    """
    Dialog for managing technician templates: creating new templates, modifying existing
    templates, deleting templates, and rich-text editing with inline formatting,
    clipboard image compression, and dark-theme glowing controls.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        image_service: Optional[ImageService] = None,
        scratchpad_service: Optional[Any] = None,
        initial_title: str = "",
        initial_content: str = "",
        custom_templates: Optional[List[Dict[str, Any]]] = None,
        initial_template_id: Optional[int] = None,
        initial_builtin_key: Optional[str] = None,
    ):
        super().__init__(parent)
        self.image_service = image_service
        self.scratchpad_service = scratchpad_service
        self._initial_custom_templates = list(custom_templates) if custom_templates is not None else None
        self._cached_templates: List[Dict[str, Any]] = []
        self._cached_builtin_templates: List[Dict[str, Any]] = []
        self._current_template_id: Optional[int] = None
        self._current_builtin_key: Optional[str] = None
        self._action_mode: str = "create"  # "create", "update", "delete", "update_builtin", "reset_builtin"
        self._was_saved_internally: bool = False
        self._was_modified: bool = False
        self._is_initializing: bool = True

        self.setWindowTitle("Template Manager — New Template")
        self.setModal(True)
        self.setMinimumSize(640, 540)
        self.resize(700, 580)

        self._setup_ui(initial_title, initial_content)
        self.reload_templates(
            select_id=initial_template_id,
            select_builtin_key=initial_builtin_key,
        )
        if initial_template_id is None and initial_builtin_key is None:
            if initial_title:
                self.txt_title.setText(initial_title)
            if initial_content:
                self.editor.load_template_html(initial_content)
        self._is_initializing = False

    def _setup_ui(self, initial_title: str, initial_content: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        # 1. Top Section: Template Selector & Mode
        selector_layout = QHBoxLayout()
        selector_layout.setSpacing(8)

        lbl_select = QLabel("Template:")
        lbl_select.setStyleSheet("font-weight: bold; color: #9cdcfe; font-size: 10pt;")
        selector_layout.addWidget(lbl_select)

        self.combo_templates = QComboBox()
        self.combo_templates.setStyleSheet("""
            QComboBox {
                background-color: #252526;
                color: #ffffff;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 5px 10px;
                font-size: 10pt;
                min-width: 260px;
            }
            QComboBox:hover {
                border: 1px solid #007acc;
            }
            QComboBox QAbstractItemView {
                background-color: #1e1e1e;
                color: #ffffff;
                selection-background-color: #007acc;
                border: 1px solid #3c3c3c;
            }
        """)
        self.combo_templates.currentIndexChanged.connect(self._on_template_selected)
        selector_layout.addWidget(self.combo_templates, 1)

        self.btn_new_template = QPushButton("➕ New Template")
        self.btn_new_template.setToolTip("Switch to creating a brand new template")
        self.btn_new_template.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 5px 12px;
                color: #9cdcfe;
                font-weight: 500;
                font-size: 10pt;
            }
            QPushButton:hover {
                background-color: #383838;
                border: 1px solid #007acc;
                color: #ffffff;
            }
        """)
        self.btn_new_template.clicked.connect(self._on_new_template_clicked)
        selector_layout.addWidget(self.btn_new_template)

        self.lbl_mode_badge = QLabel("Mode: Create New")
        self.lbl_mode_badge.setProperty("cyberColorBox", True)
        self.lbl_mode_badge.setStyleSheet("""
            background-color: #1e3a5f;
            color: #60a5fa;
            border: 1px solid #2563eb;
            border-radius: 5px;
            padding: 3px 9px;
            font-size: 9pt;
            font-weight: bold;
        """)
        selector_layout.addWidget(self.lbl_mode_badge)

        layout.addLayout(selector_layout)

        # 2. Section: Title
        lbl_title = QLabel("Title")
        lbl_title.setProperty("cyberGradientText", True)
        lbl_title.setStyleSheet("font-weight: bold; color: #9cdcfe; font-size: 11pt;")
        layout.addWidget(lbl_title)

        self.txt_title = QLineEdit(initial_title)
        self.txt_title.setPlaceholderText("Enter template title (e.g. Standard Incident Triage, Firewall Rules Review)")
        self.txt_title.setStyleSheet("""
            QLineEdit {
                background-color: #252526;
                color: #ffffff;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 10pt;
            }
            QLineEdit:focus {
                border: 1px solid #007acc;
            }
        """)
        layout.addWidget(self.txt_title)

        # 3. Formatting Mini-Toolbar
        toolbar_container = QWidget()
        toolbar_layout = QHBoxLayout(toolbar_container)
        toolbar_layout.setContentsMargins(0, 4, 0, 4)
        toolbar_layout.setSpacing(4)

        btn_style = """
            QToolButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 3px;
                padding: 4px 8px;
                color: #d4d4d4;
                font-weight: 500;
                font-size: 11px;
            }
            QToolButton:hover {
                background-color: #383838;
                border: 1px solid #007acc;
                color: #ffffff;
            }
            QToolButton:pressed, QToolButton:checked {
                background-color: #0e639c;
                border: 1px solid #1177bb;
                color: #ffffff;
            }
        """

        # Font styles: Bold, Italic, Underline, Strikethrough
        self.btn_bold = QToolButton()
        self.btn_bold.setText("B")
        self.btn_bold.setCheckable(True)
        self.btn_bold.setToolTip("Bold (Ctrl+B)")
        self.btn_bold.setShortcut(QKeySequence("Ctrl+B"))
        self.btn_bold.setStyleSheet(btn_style + "font-weight: bold;")
        self.btn_bold.clicked.connect(self._toggle_bold)
        toolbar_layout.addWidget(self.btn_bold)

        self.btn_italic = QToolButton()
        self.btn_italic.setText("I")
        self.btn_italic.setCheckable(True)
        self.btn_italic.setToolTip("Italic (Ctrl+I)")
        self.btn_italic.setShortcut(QKeySequence("Ctrl+I"))
        self.btn_italic.setStyleSheet(btn_style + "font-style: italic;")
        self.btn_italic.clicked.connect(self._toggle_italic)
        toolbar_layout.addWidget(self.btn_italic)

        self.btn_underline = QToolButton()
        self.btn_underline.setText("U")
        self.btn_underline.setCheckable(True)
        self.btn_underline.setToolTip("Underline (Ctrl+U)")
        self.btn_underline.setShortcut(QKeySequence("Ctrl+U"))
        self.btn_underline.setStyleSheet(btn_style + "text-decoration: underline;")
        self.btn_underline.clicked.connect(self._toggle_underline)
        toolbar_layout.addWidget(self.btn_underline)

        self.btn_strike = QToolButton()
        self.btn_strike.setText("S")
        self.btn_strike.setCheckable(True)
        self.btn_strike.setToolTip("Strikethrough")
        self.btn_strike.setStyleSheet(btn_style + "text-decoration: line-through;")
        self.btn_strike.clicked.connect(self._toggle_strikethrough)
        toolbar_layout.addWidget(self.btn_strike)

        # Separator
        toolbar_layout.addWidget(self._create_separator())

        # Colors: Text Color & Highlight Color
        self.btn_color = QToolButton()
        self.btn_color.setText("🎨")
        self.btn_color.setToolTip("Text Color")
        self.btn_color.setStyleSheet(btn_style)
        self.btn_color.clicked.connect(self._pick_text_color)
        toolbar_layout.addWidget(self.btn_color)

        self.btn_highlight = QToolButton()
        self.btn_highlight.setText("🖍️")
        self.btn_highlight.setToolTip("Highlighted Text Background Color")
        self.btn_highlight.setStyleSheet(btn_style)
        self.btn_highlight.clicked.connect(self._pick_highlight_color)
        toolbar_layout.addWidget(self.btn_highlight)

        # Separator
        toolbar_layout.addWidget(self._create_separator())

        # Headings selector
        self.combo_heading = QComboBox()
        self.combo_heading.addItems(["Normal Text", "Heading 1", "Heading 2", "Heading 3"])
        self.combo_heading.setStyleSheet("""
            QComboBox {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 3px;
                padding: 3px 8px;
                color: #cccccc;
                font-size: 11px;
            }
            QComboBox:hover {
                border: 1px solid #007acc;
            }
            QComboBox QAbstractItemView {
                background-color: #252526;
                color: #cccccc;
                selection-background-color: #007acc;
            }
        """)
        self.combo_heading.currentIndexChanged.connect(self._apply_heading)
        toolbar_layout.addWidget(self.combo_heading)

        # Lists: Bullet & Numbered
        self.btn_bullet_list = QToolButton()
        self.btn_bullet_list.setText("• List")
        self.btn_bullet_list.setToolTip("Bullet List")
        self.btn_bullet_list.setStyleSheet(btn_style)
        self.btn_bullet_list.clicked.connect(self._insert_bullet_list)
        toolbar_layout.addWidget(self.btn_bullet_list)

        self.btn_num_list = QToolButton()
        self.btn_num_list.setText("1. List")
        self.btn_num_list.setToolTip("Numbered List")
        self.btn_num_list.setStyleSheet(btn_style)
        self.btn_num_list.clicked.connect(self._insert_numbered_list)
        toolbar_layout.addWidget(self.btn_num_list)

        # Code Block
        self.btn_code = QToolButton()
        self.btn_code.setText("</>")
        self.btn_code.setToolTip("Monospace Code Block")
        self.btn_code.setStyleSheet(btn_style)
        self.btn_code.clicked.connect(self._insert_code_block)
        toolbar_layout.addWidget(self.btn_code)

        # Separator
        toolbar_layout.addWidget(self._create_separator())

        # Image Button
        self.btn_image = QToolButton()
        self.btn_image.setText("🖼️ Image")
        self.btn_image.setToolTip("Insert Image (PNG, JPG, JPEG, BMP, WEBP, GIF)")
        self.btn_image.setStyleSheet(btn_style + "padding: 4px 10px; font-weight: bold; color: #60a5fa;")
        self.btn_image.clicked.connect(self._pick_image)
        toolbar_layout.addWidget(self.btn_image)

        toolbar_layout.addStretch()
        layout.addWidget(toolbar_container)

        # 4. Down Section: Template Text Editor
        lbl_template = QLabel("Template Content")
        lbl_template.setProperty("cyberGradientText", True)
        lbl_template.setStyleSheet("font-weight: bold; color: #9cdcfe; font-size: 11pt;")
        layout.addWidget(lbl_template)

        self.editor = TemplateEditor(image_service=self.image_service)
        if initial_content:
            self.editor.setHtml(initial_content)
        self.editor.cursorPositionChanged.connect(self._update_format_buttons)
        layout.addWidget(self.editor)

        # 5. Bottom Action Buttons
        bottom_layout = QHBoxLayout()

        self.btn_delete = QPushButton("🗑️ Delete Template")
        self.btn_delete.setToolTip("Permanently delete this custom template")
        self.btn_delete.setStyleSheet("""
            QPushButton {
                background-color: #7f1d1d;
                border: 1px solid #991b1b;
                border-radius: 4px;
                padding: 6px 14px;
                color: #fecaca;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #991b1b;
                border-color: #ef4444;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #b91c1c;
            }
        """)
        self.btn_delete.setVisible(False)
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        bottom_layout.addWidget(self.btn_delete)

        self.btn_reset_default = QPushButton("↺ Reset to Default")
        self.btn_reset_default.setToolTip("Restore this built-in template to its original default title and content")
        self.btn_reset_default.setStyleSheet("""
            QPushButton {
                background-color: #422006;
                border: 1px solid #b45309;
                border-radius: 4px;
                padding: 6px 14px;
                color: #fde68a;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #78350f;
                border-color: #f59e0b;
                color: #ffffff;
            }
            QPushButton:pressed {
                background-color: #92400e;
            }
        """)
        self.btn_reset_default.setVisible(False)
        self.btn_reset_default.clicked.connect(self._on_reset_default_clicked)
        bottom_layout.addWidget(self.btn_reset_default)

        bottom_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 4px;
                padding: 6px 16px;
                color: #cccccc;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Template")
        self.btn_save.setDefault(True)
        self.btn_save.setStyleSheet("""
            QPushButton {
                background-color: #007acc;
                border: 1px solid #0098ff;
                border-radius: 4px;
                padding: 6px 18px;
                color: #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #0098ff;
            }
            QPushButton:pressed {
                background-color: #005a9e;
            }
        """)
        self.btn_save.clicked.connect(self._on_save_clicked)

        bottom_layout.addWidget(self.btn_cancel)
        bottom_layout.addWidget(self.btn_save)
        layout.addLayout(bottom_layout)

        # Apply colorful glowing hover and click animations to all dialog buttons
        apply_glow_to_buttons([self])
        from src.ui.components.glow_effect import apply_glow_to_inputs
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(self, icon="📋")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def reload_templates(
        self,
        select_id: Optional[int] = None,
        select_builtin_key: Optional[str] = None,
    ) -> None:
        """Populates the template dropdown with create option, custom templates, and built-in templates."""
        self.combo_templates.blockSignals(True)
        self.combo_templates.clear()
        self.combo_templates.addItem("➕ [Create New Template]", None)

        if self.scratchpad_service is not None:
            templates = self.scratchpad_service.get_custom_templates()
            builtin_templates = self.scratchpad_service.get_builtin_templates()
        else:
            templates = self._initial_custom_templates if self._initial_custom_templates is not None else []
            builtin_templates = [
                {
                    "builtin_key": key,
                    "title": key,
                    "content_html": html,
                    "is_builtin": True,
                    "is_customized": False,
                }
                for key, html in TICKET_SKELETONS.items()
            ]

        self._cached_templates = list(templates)
        self._cached_builtin_templates = list(builtin_templates)
        target_index = 0
        for tmpl in templates:
            idx = self.combo_templates.count()
            self.combo_templates.addItem(f"📋 {tmpl['title']}", tmpl["id"])
            if select_builtin_key is None and select_id is not None and tmpl.get("id") == select_id:
                target_index = idx

        for bt in builtin_templates:
            idx = self.combo_templates.count()
            key = bt.get("builtin_key", "")
            label = f"📌 {bt['title']} (Edited)" if bt.get("is_customized") else f"📌 {bt['title']}"
            self.combo_templates.addItem(label, f"builtin:{key}")
            if select_builtin_key is not None and key == select_builtin_key:
                target_index = idx

        self.combo_templates.setCurrentIndex(target_index)
        self.combo_templates.blockSignals(False)
        self._on_template_selected(target_index)

    def _on_template_selected(self, index: int) -> None:
        data = self.combo_templates.itemData(index)
        if data is None:
            # Create new template mode
            self._current_template_id = None
            self._current_builtin_key = None
            self._action_mode = "create"
            self.setWindowTitle("Template Manager — New Template")
            self.btn_save.setText("Save Template")
            self.btn_delete.setVisible(False)
            self.btn_reset_default.setVisible(False)
            self.lbl_mode_badge.setText("Mode: Create New")
            self.lbl_mode_badge.setStyleSheet("""
                background-color: #1e3a5f;
                color: #60a5fa;
                border: 1px solid #2563eb;
                border-radius: 3px;
                padding: 3px 8px;
                font-size: 9pt;
                font-weight: bold;
            """)
            if not getattr(self, "_is_initializing", False):
                self.txt_title.clear()
                self.editor.in_memory_images.clear()
                self.editor.clear()
        elif isinstance(data, str) and data.startswith("builtin:"):
            # Built-in template edit mode
            builtin_key = data.split("builtin:", 1)[1]
            self._current_template_id = None
            self._current_builtin_key = builtin_key
            self._action_mode = "update_builtin"
            bt = next((t for t in self._cached_builtin_templates if t.get("builtin_key") == builtin_key), None)
            if bt:
                self.setWindowTitle(f"Edit Built-In Template — {bt['title']}")
                self.txt_title.setText(bt.get("title", ""))
                self.editor.load_template_html(bt.get("content_html", ""))
                self.btn_save.setText("Update Template")
                self.btn_delete.setVisible(False)
                self.btn_reset_default.setVisible(True)
                if bt.get("is_customized"):
                    self.lbl_mode_badge.setText("Mode: Built-In (Edited)")
                    self.lbl_mode_badge.setStyleSheet("""
                        background-color: #451a03;
                        color: #fbbf24;
                        border: 1px solid #d97706;
                        border-radius: 3px;
                        padding: 3px 8px;
                        font-size: 9pt;
                        font-weight: bold;
                    """)
                else:
                    self.lbl_mode_badge.setText("Mode: Built-In")
                    self.lbl_mode_badge.setStyleSheet("""
                        background-color: #0f3b4a;
                        color: #38bdf8;
                        border: 1px solid #0284c7;
                        border-radius: 3px;
                        padding: 3px 8px;
                        font-size: 9pt;
                        font-weight: bold;
                    """)
        else:
            # Modify existing custom template mode
            template_id = data
            self._current_template_id = template_id
            self._current_builtin_key = None
            self._action_mode = "update"
            tmpl = next((t for t in self._cached_templates if t.get("id") == template_id), None)
            if tmpl:
                self.setWindowTitle(f"Modify Template — {tmpl['title']}")
                self.txt_title.setText(tmpl.get("title", ""))
                self.editor.load_template_html(tmpl.get("content_html", ""))
                self.btn_save.setText("Update Template")
                self.btn_delete.setVisible(True)
                self.btn_reset_default.setVisible(False)
                self.lbl_mode_badge.setText(f"Mode: Modify (#{template_id})")
                self.lbl_mode_badge.setStyleSheet("""
                    background-color: #064e3b;
                    color: #34d399;
                    border: 1px solid #059669;
                    border-radius: 3px;
                    padding: 3px 8px;
                    font-size: 9pt;
                    font-weight: bold;
                """)

    def _on_new_template_clicked(self) -> None:
        self.combo_templates.setCurrentIndex(0)
        self.txt_title.clear()
        self.editor.in_memory_images.clear()
        self.editor.clear()
        self.txt_title.setFocus()

    def _on_reset_default_clicked(self) -> None:
        if not self._current_builtin_key:
            return

        builtin_key = self._current_builtin_key
        title = self.txt_title.text().strip() or builtin_key
        reply = QMessageBox.question(
            self,
            "Reset Built-In Template",
            f"Reset '{title}' back to its default title and content?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        if self.scratchpad_service is not None:
            try:
                self.scratchpad_service.reset_builtin_template(builtin_key)
            except Exception as e:
                QMessageBox.warning(self, "Error Resetting Template", f"Failed to reset template: {e}")
                return

        self._was_modified = True

        QMessageBox.information(
            self,
            "Template Reset",
            f"Built-in template '{builtin_key}' has been restored to default.",
        )

        self.reload_templates(select_builtin_key=builtin_key)
        self._action_mode = "reset_builtin"
        self.editor.setFocus()

    def _on_delete_clicked(self) -> None:
        if self._current_template_id is None:
            return

        title = self.txt_title.text().strip() or "Untitled Template"
        reply = QMessageBox.question(
            self,
            "Delete Template",
            f"Are you sure you want to delete template '{title}'?\n\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        deleted_id = self._current_template_id
        if self.scratchpad_service is not None:
            try:
                self.scratchpad_service.delete_custom_template(deleted_id)
            except Exception as e:
                QMessageBox.warning(self, "Error Deleting Template", f"Failed to delete template: {e}")
                return
        elif self._initial_custom_templates is not None:
            self._initial_custom_templates = [
                t for t in self._initial_custom_templates if t.get("id") != deleted_id
            ]

        self._was_modified = True
        self._action_mode = "delete"

        QMessageBox.information(
            self,
            "Template Deleted",
            f"Template '{title}' has been successfully deleted.",
        )

        self.reload_templates(select_id=None)
        self.txt_title.clear()
        self.editor.clear()
        self.txt_title.setFocus()

    def _create_separator(self) -> QWidget:
        sep = QWidget()
        sep.setFixedWidth(1)
        sep.setStyleSheet("background-color: #3c3c3c; margin: 4px 2px;")
        return sep

    def _toggle_bold(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if self.btn_bold.isChecked() else QFont.Normal)
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _toggle_italic(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(self.btn_italic.isChecked())
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _toggle_underline(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(self.btn_underline.isChecked())
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _toggle_strikethrough(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontStrikeOut(self.btn_strike.isChecked())
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _pick_text_color(self) -> None:
        color = pick_cyber_color(Qt.white, self, "Select Text Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _pick_highlight_color(self) -> None:
        color = pick_cyber_color(QColor("#264f78"), self, "Select Highlight Color")
        if color.isValid():
            fmt = QTextCharFormat()
            fmt.setBackground(color)
            self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _apply_heading(self, index: int) -> None:
        cursor = self.editor.textCursor()
        fmt = QTextCharFormat()
        if index == 1:
            fmt.setFontPointSize(16)
            fmt.setFontWeight(QFont.Bold)
            fmt.setForeground(QColor("#4fc1ff"))
        elif index == 2:
            fmt.setFontPointSize(14)
            fmt.setFontWeight(QFont.Bold)
            fmt.setForeground(QColor("#9cdcfe"))
        elif index == 3:
            fmt.setFontPointSize(12)
            fmt.setFontWeight(QFont.Bold)
            fmt.setForeground(QColor("#dcdcaa"))
        else:
            fmt.setFontPointSize(10)
            fmt.setFontWeight(QFont.Normal)
            fmt.setForeground(QColor("#cccccc"))
        cursor.mergeCharFormat(fmt)
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _insert_bullet_list(self) -> None:
        cursor = self.editor.textCursor()
        cursor.createList(QTextListFormat.ListDisc)
        self.editor.setFocus()

    def _insert_numbered_list(self) -> None:
        cursor = self.editor.textCursor()
        cursor.createList(QTextListFormat.ListDecimal)
        self.editor.setFocus()

    def _insert_code_block(self) -> None:
        cursor = self.editor.textCursor()
        selected = cursor.selectedText()
        if selected:
            html = f'<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;"><code>{selected}</code></div><br>'
        else:
            html = '<div style="background-color: #252526; border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; font-family: Consolas, monospace; color: #9cdcfe;"><code># Script / Command / Output</code></div><br>'
        cursor.insertHtml(html)
        self.editor.setFocus()

    def _pick_image(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Insert Image into Template",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;All Files (*)",
        )
        if file_path:
            try:
                with open(file_path, "rb") as f:
                    data = f.read()
                self.editor.insert_image(data)
            except Exception as e:
                QMessageBox.warning(self, "Image Error", f"Could not load image: {e}")
        self.editor.setFocus()

    def _update_format_buttons(self) -> None:
        fmt = self.editor.currentCharFormat()
        self.btn_bold.blockSignals(True)
        self.btn_italic.blockSignals(True)
        self.btn_underline.blockSignals(True)
        self.btn_strike.blockSignals(True)

        self.btn_bold.setChecked(fmt.fontWeight() == QFont.Bold)
        self.btn_italic.setChecked(fmt.fontItalic())
        self.btn_underline.setChecked(fmt.fontUnderline())
        self.btn_strike.setChecked(fmt.fontStrikeOut())

        self.btn_bold.blockSignals(False)
        self.btn_italic.blockSignals(False)
        self.btn_underline.blockSignals(False)
        self.btn_strike.blockSignals(False)

    def _on_save_clicked(self) -> None:
        title = self.txt_title.text().strip()
        if not title:
            QMessageBox.warning(self, "Missing Title", "Please enter a title for the template.")
            self.txt_title.setFocus()
            return

        plain_text = self.editor.toPlainText().strip()
        if not plain_text and not self.editor.in_memory_images:
            QMessageBox.warning(self, "Missing Content", "Please enter template text or add an image.")
            self.editor.setFocus()
            return

        content_html = self.editor.get_self_contained_html()

        if self.scratchpad_service is not None:
            try:
                if self._current_builtin_key is not None:
                    self.scratchpad_service.save_builtin_template_override(
                        self._current_builtin_key,
                        title,
                        content_html,
                    )
                    self._action_mode = "update_builtin"
                elif self._current_template_id is None:
                    self.scratchpad_service.add_custom_template(title, content_html)
                    self._action_mode = "create"
                else:
                    self.scratchpad_service.update_custom_template(self._current_template_id, title, content_html)
                    self._action_mode = "update"
                self._was_saved_internally = True
                self._was_modified = True
            except Exception as e:
                action_word = "saving" if (self._current_template_id is None and self._current_builtin_key is None) else "updating"
                QMessageBox.warning(self, f"Error {action_word.capitalize()} Template", f"Failed to {action_word} template: {e}")
                return
        else:
            if self._current_builtin_key is not None:
                self._action_mode = "update_builtin"
            else:
                self._action_mode = "create" if self._current_template_id is None else "update"
            self._was_saved_internally = False
            self._was_modified = True

        self.accept()

    def get_template_data(self) -> Tuple[str, str]:
        """Returns (title, content_html) with all images bundled as Base64 data URIs."""
        title = self.txt_title.text().strip()
        content_html = self.editor.get_self_contained_html()
        return title, content_html

    def get_action_mode(self) -> str:
        """Returns the action mode: 'create', 'update', or 'delete'."""
        return self._action_mode

    def get_target_template_id(self) -> Optional[int]:
        """Returns the database ID of the template being updated/deleted, or None for newly created."""
        return self._current_template_id

    def get_target_builtin_key(self) -> Optional[str]:
        """Returns the canonical key of the built-in template being edited, or None otherwise."""
        return self._current_builtin_key

    def was_saved_internally(self) -> bool:
        """Returns True if the dialog saved/updated the template directly via scratchpad_service."""
        return self._was_saved_internally

    def was_modified(self) -> bool:
        """Returns True if any template was created, modified, or deleted during this dialog session."""
        return self._was_modified
