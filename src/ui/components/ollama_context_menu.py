"""Non-blocking Local Ollama right-click submenu worker and rich-text controller."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QBuffer, QIODevice, QObject, QThread, Signal
from PySide6.QtGui import QColor, QImage, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QApplication, QMenu, QTextEdit

from src.services.ollama_action_registry import (
    OLLAMA_RIGHT_CLICK_MODEL,
    OllamaActionSpec,
    execute_ollama_action,
    get_actions_for_context,
    normalize_qt_text,
)
from src.services.ollama_client import OllamaClient, OllamaClientError
from src.ui.dialogs.ollama_preview_dialog import OllamaPreviewDialog


@dataclass(frozen=True)
class EditorActionSnapshot:
    """Immutable editor selection/cursor snapshot captured when an AI action starts."""

    request_id: int
    action: OllamaActionSpec
    had_selection: bool
    sel_start: int
    sel_end: int
    original_text: str
    cursor_pos: int


class OllamaActionWorker(QThread):
    """Background worker executing a single Local Ollama context-menu action."""

    completed = Signal(object, str)  # (EditorActionSnapshot, output_text)
    failed = Signal(object, str)     # (EditorActionSnapshot, error_message)

    def __init__(
        self,
        snapshot: EditorActionSnapshot,
        *,
        text: str = "",
        image_bytes: Optional[bytes] = None,
        client: Optional[OllamaClient] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.snapshot = snapshot
        self._text = text
        self._image_bytes = image_bytes
        self._client = client

    def run(self) -> None:
        try:
            output = execute_ollama_action(
                self.snapshot.action,
                text=self._text,
                image_bytes=self._image_bytes,
                client=self._client,
            )
            if self.isInterruptionRequested():
                return
            self.completed.emit(self.snapshot, output)
        except OllamaClientError as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(self.snapshot, str(exc))
        except Exception as exc:  # pragma: no cover - defensive fallback
            if not self.isInterruptionRequested():
                self.failed.emit(self.snapshot, f"Unexpected Ollama error: {exc}")


class OllamaContextMenuController(QObject):
    """Coordinates editor context-menu Local Ollama actions safely without blocking UI."""

    status_changed = Signal(str, int)  # (message, timeout_ms)

    def __init__(
        self,
        editor: QTextEdit,
        *,
        client_factory: Optional[Callable[[], OllamaClient]] = None,
        preview_handler: Optional[
            Callable[[str, str, str, bool, bool], tuple[Optional[str], str]]
        ] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent or editor)
        self._editor = editor
        self._client_factory = client_factory
        self._preview_handler = preview_handler
        self._request_id: int = 0
        self._closing: bool = False
        self._active_worker: Optional[OllamaActionWorker] = None
        self._retired_workers: list[OllamaActionWorker] = []

    def _resolve_client(self) -> OllamaClient:
        if self._client_factory is not None:
            return self._client_factory()
        parent_win = self._editor.window()
        if parent_win is not None:
            if hasattr(parent_win, "_build_ollama_client") and callable(parent_win._build_ollama_client):
                return parent_win._build_ollama_client()
            handlers = getattr(parent_win, "_action_handlers", None)
            if isinstance(handlers, dict):
                builder = handlers.get("build_ollama_client")
                if callable(builder):
                    return builder()
        return OllamaClient(model=OLLAMA_RIGHT_CLICK_MODEL)

    @staticmethod
    def _has_clipboard_content() -> tuple[bool, bool]:
        cb = QApplication.clipboard()
        if cb is None:
            return False, False
        has_text = bool((cb.text() or "").strip())
        has_image = False
        md = cb.mimeData()
        if md is not None and md.hasImage():
            img: QImage = cb.image()
            has_image = bool(img is not None and not img.isNull())
        return has_text, has_image

    @staticmethod
    def _read_clipboard_image_bytes() -> Optional[bytes]:
        cb = QApplication.clipboard()
        if cb is None:
            return None
        img: QImage = cb.image()
        if img is None or img.isNull():
            return None
        ba = QBuffer()
        ba.open(QIODevice.OpenModeFlag.WriteOnly)
        try:
            if img.save(ba, "PNG"):
                raw_bytes = bytes(ba.data())
                if raw_bytes:
                    return raw_bytes
        finally:
            ba.close()
        return None

    def populate_ollama_menu(self, menu: QMenu) -> QMenu:
        """Populate the '✨ Local AI (Ollama)' submenu matching current selection/clipboard context."""
        cursor = self._editor.textCursor()
        has_selection = cursor.hasSelection() and bool(normalize_qt_text(cursor.selectedText()).strip())
        has_clip_text = False
        has_clip_image = False
        if not has_selection:
            has_clip_text, has_clip_image = self._has_clipboard_content()

        submenu = menu.addMenu("✨ Local AI (Ollama)")
        actions = get_actions_for_context(
            has_selection=has_selection,
            has_clipboard_text=has_clip_text,
            has_clipboard_image=has_clip_image,
        )
        for spec in actions:
            act = submenu.addAction(spec.label)
            act.setData(spec.action_id)
            act.triggered.connect(lambda checked=False, s=spec: self.trigger_action(s))
        return submenu

    def trigger_action(self, spec: OllamaActionSpec) -> Optional[int]:
        """Snapshot the editor and dispatch an asynchronous OllamaActionWorker."""
        if self._closing:
            return None

        cursor = self._editor.textCursor()
        had_selection = cursor.hasSelection()
        sel_start = cursor.selectionStart() if had_selection else cursor.position()
        sel_end = cursor.selectionEnd() if had_selection else cursor.position()
        original_text = cursor.selectedText() if had_selection else ""
        cursor_pos = cursor.position()

        input_text = ""
        image_bytes: Optional[bytes] = None
        if spec.scope == "selection":
            input_text = original_text
            if not normalize_qt_text(input_text).strip():
                self.status_changed.emit("Ollama: select text first.", 3000)
                return None
        elif spec.scope == "document":
            input_text = self._editor.toPlainText()
            if not normalize_qt_text(input_text).strip():
                self.status_changed.emit("Ollama: note is empty.", 3000)
                return None
        elif spec.scope == "clipboard_text":
            cb = QApplication.clipboard()
            clip_text = (cb.text() if cb is not None else "") or ""
            if not clip_text.strip():
                self.status_changed.emit("Ollama: clipboard has no text.", 3000)
                return None
            input_text = clip_text
        elif spec.scope == "clipboard_image":
            image_bytes = self._read_clipboard_image_bytes()
            if not image_bytes:
                self.status_changed.emit("Ollama: clipboard has no screenshot.", 3000)
                return None

        self._request_id += 1
        snapshot = EditorActionSnapshot(
            request_id=self._request_id,
            action=spec,
            had_selection=had_selection,
            sel_start=sel_start,
            sel_end=sel_end,
            original_text=original_text,
            cursor_pos=cursor_pos,
        )

        self._cancel_active_worker()
        worker = OllamaActionWorker(
            snapshot,
            text=input_text,
            image_bytes=image_bytes,
            client=self._resolve_client(),
            parent=self,
        )
        worker.completed.connect(self._on_worker_completed)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._active_worker = worker
        worker.start()

        self.status_changed.emit(f"Ollama: running '{spec.label}'...", 0)
        return snapshot.request_id

    def _cancel_active_worker(self) -> None:
        if self._active_worker is not None:
            old = self._active_worker
            self._active_worker = None
            old.requestInterruption()
            if old.isRunning():
                self._retired_workers.append(old)
            else:
                old.deleteLater()

    def _cleanup_worker(self, worker: OllamaActionWorker) -> None:
        if self._active_worker is worker:
            self._active_worker = None
        if worker in self._retired_workers:
            self._retired_workers.remove(worker)
        worker.deleteLater()

    def shutdown(self) -> None:
        """Invalidate in-flight requests and wait briefly for worker exit on close."""
        self._closing = True
        self._request_id += 1
        workers: list[OllamaActionWorker] = []
        if self._active_worker is not None:
            workers.append(self._active_worker)
            self._active_worker = None
        workers.extend(self._retired_workers)
        self._retired_workers.clear()

        for worker in workers:
            try:
                worker.completed.disconnect(self._on_worker_completed)
            except (RuntimeError, TypeError):
                pass
            try:
                worker.failed.disconnect(self._on_worker_failed)
            except (RuntimeError, TypeError):
                pass
            worker.requestInterruption()
            if worker.isRunning():
                worker.wait(500)

    def _is_selection_still_valid(self, snapshot: EditorActionSnapshot) -> bool:
        if not snapshot.had_selection:
            return False
        doc = self._editor.document()
        doc_end = max(0, doc.characterCount() - 1)
        if snapshot.sel_start < 0 or snapshot.sel_end < snapshot.sel_start or snapshot.sel_end > doc_end:
            return False
        probe = QTextCursor(doc)
        probe.setPosition(snapshot.sel_start)
        probe.setPosition(snapshot.sel_end, QTextCursor.MoveMode.KeepAnchor)
        return probe.selectedText() == snapshot.original_text

    @staticmethod
    def _contains_inline_object(text: str) -> bool:
        return "\ufffc" in (text or "")

    @staticmethod
    def _plain_insert_format() -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setAnchor(False)
        fmt.setAnchorHref("")
        fmt.setFontUnderline(False)
        fmt.clearForeground()
        fmt.setForeground(QColor("#cccccc"))
        return fmt

    def _replace_span(self, sel_start: int, sel_end: int, new_text: str) -> None:
        plain_fmt = self._plain_insert_format()
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        try:
            cursor.setPosition(sel_start)
            cursor.setPosition(sel_end, QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(plain_fmt)
            cursor.insertText(new_text, plain_fmt)
        finally:
            cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self._editor.setCurrentCharFormat(plain_fmt)

    def _insert_below_span(self, sel_end: int, new_text: str) -> None:
        plain_fmt = self._plain_insert_format()
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        try:
            cursor.setPosition(sel_end)
            cursor.setCharFormat(plain_fmt)
            cursor.insertText("\n", plain_fmt)
            cursor.setCharFormat(plain_fmt)
            cursor.insertText(new_text, plain_fmt)
        finally:
            cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self._editor.setCurrentCharFormat(plain_fmt)

    def _insert_at_position(self, pos: int, new_text: str) -> None:
        plain_fmt = self._plain_insert_format()
        doc_end = max(0, self._editor.document().characterCount() - 1)
        target_pos = max(0, min(pos, doc_end))
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        try:
            cursor.setPosition(target_pos)
            cursor.setCharFormat(plain_fmt)
            cursor.insertText(new_text, plain_fmt)
        finally:
            cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self._editor.setCurrentCharFormat(plain_fmt)

    def _show_preview(
        self,
        title: str,
        output_text: str,
        *,
        notice: str = "",
        allow_replace: bool = False,
        allow_insert: bool = True,
    ) -> tuple[Optional[str], str]:
        if self._preview_handler is not None:
            return self._preview_handler(title, output_text, notice, allow_replace, allow_insert)
        dlg = OllamaPreviewDialog(
            title,
            output_text,
            notice=notice,
            allow_replace=allow_replace,
            allow_insert=allow_insert,
            parent=self._editor.window() or self._editor,
        )
        if dlg.exec():
            return dlg.chosen_action, dlg.result_text()
        return None, dlg.result_text()

    def _on_worker_completed(self, snapshot: EditorActionSnapshot, output: str) -> None:
        if self._closing or snapshot.request_id != self._request_id:
            return

        action = snapshot.action
        read_only = self._editor.isReadOnly()
        sel_valid = self._is_selection_still_valid(snapshot)
        has_inline_obj = self._contains_inline_object(snapshot.original_text)

        if action.mode == "replace":
            if read_only:
                self._handle_preview_choice(
                    snapshot,
                    output,
                    notice="Editor is read-only. Review or copy the output below.",
                    allow_replace=False,
                    allow_insert=False,
                )
                return
            if not sel_valid or has_inline_obj:
                notice = (
                    "Selected text changed while Ollama was running; opened preview instead of overwriting."
                    if not sel_valid
                    else "Selection includes an inline image or object; opened preview to protect rich content."
                )
                self._handle_preview_choice(
                    snapshot,
                    output,
                    notice=notice,
                    allow_replace=False,
                    allow_insert=not read_only,
                )
                return
            self._replace_span(snapshot.sel_start, snapshot.sel_end, output)
            self.status_changed.emit(f"Ollama: '{action.label}' applied.", 3500)
            return

        if action.mode == "insert_below":
            if read_only or not sel_valid:
                notice = (
                    "Editor is read-only. Review or copy the output below."
                    if read_only
                    else "Selection changed while Ollama was running; opened preview instead of inserting inline."
                )
                self._handle_preview_choice(
                    snapshot,
                    output,
                    notice=notice,
                    allow_replace=False,
                    allow_insert=not read_only,
                )
                return
            self._insert_below_span(snapshot.sel_end, output)
            self.status_changed.emit(f"Ollama: '{action.label}' inserted below selection.", 3500)
            return

        if action.mode == "insert_at_cursor":
            if read_only:
                self._handle_preview_choice(
                    snapshot,
                    output,
                    notice="Editor is read-only. Review or copy the output below.",
                    allow_replace=False,
                    allow_insert=False,
                )
                return
            self._insert_at_position(snapshot.cursor_pos, output)
            self.status_changed.emit(f"Ollama: '{action.label}' pasted.", 3500)
            return

        # Default: preview mode
        self._handle_preview_choice(
            snapshot,
            output,
            notice="",
            allow_replace=sel_valid and not read_only and not has_inline_obj,
            allow_insert=not read_only,
        )

    def _handle_preview_choice(
        self,
        snapshot: EditorActionSnapshot,
        output: str,
        *,
        notice: str,
        allow_replace: bool,
        allow_insert: bool,
    ) -> None:
        choice, edited = self._show_preview(
            snapshot.action.label,
            output,
            notice=notice,
            allow_replace=allow_replace,
            allow_insert=allow_insert,
        )
        if choice == "replace":
            if not self._editor.isReadOnly() and self._is_selection_still_valid(snapshot):
                self._replace_span(snapshot.sel_start, snapshot.sel_end, edited)
                self.status_changed.emit(f"Ollama: '{snapshot.action.label}' replaced selection.", 3500)
            else:
                if cb := QApplication.clipboard():
                    cb.setText(edited)
                self.status_changed.emit(
                    "Selection changed before replacement; copied output to clipboard.",
                    4000,
                )
        elif choice == "insert":
            if not self._editor.isReadOnly():
                if snapshot.had_selection and self._is_selection_still_valid(snapshot):
                    self._insert_below_span(snapshot.sel_end, edited)
                else:
                    self._insert_at_position(snapshot.cursor_pos, edited)
                self.status_changed.emit(f"Ollama: '{snapshot.action.label}' inserted.", 3500)
        elif choice == "copy":
            self.status_changed.emit(f"Ollama: '{snapshot.action.label}' copied to clipboard.", 3000)
        else:
            self.status_changed.emit(f"Ollama: '{snapshot.action.label}' ready.", 2500)

    def _on_worker_failed(self, snapshot: EditorActionSnapshot, error_msg: str) -> None:
        if self._closing or snapshot.request_id != self._request_id:
            return
        self.status_changed.emit(f"Ollama unavailable: {error_msg}", 5000)
