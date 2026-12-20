"""Reusable QThread-backed worker for non-blocking Local Ollama actions."""

from __future__ import annotations

from typing import Any, Callable, Optional
import warnings

from PySide6.QtCore import QObject, QThread, Signal

_ORPHAN_THREADS: set[QThread] = set()


class _CallableThread(QThread):
    """Background QThread executing a single callable and emitting internal signals."""

    _succeeded = Signal(object)
    _errored = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            if not self.isInterruptionRequested():
                self._errored.emit(str(exc) or exc.__class__.__name__)
            return
        if not self.isInterruptionRequested():
            self._succeeded.emit(result)


class OllamaActionWorker(QObject):
    """Non-blocking QThread runner carrying a monotonic request_id and safe teardown."""

    finished = Signal(int, object)  # (request_id, result)
    failed = Signal(int, str)       # (request_id, error_msg)

    def __init__(
        self,
        request_id: int,
        fn: Callable[[], Any],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.request_id = int(request_id)
        self._cancelled = False
        self._thread = _CallableThread(fn, parent=self)
        self._thread._succeeded.connect(self._on_thread_succeeded)
        self._thread._errored.connect(self._on_thread_errored)

    def start(self) -> None:
        """Start background execution on the underlying QThread."""
        if self._cancelled:
            return
        self._thread.start()

    def isRunning(self) -> bool:
        """Return True while the underlying QThread is active."""
        return self._thread.isRunning()

    def wait(self, msecs: int = 3000) -> bool:
        """Wait for thread completion up to msecs milliseconds."""
        return self._thread.wait(msecs)

    def _on_thread_succeeded(self, result: Any) -> None:
        if self._cancelled:
            return
        self.finished.emit(self.request_id, result)

    def _on_thread_errored(self, error_msg: str) -> None:
        if self._cancelled:
            return
        self.failed.emit(self.request_id, error_msg)

    def cancel(self, wait_ms: int = 200) -> None:
        """Discard late signals and safely stop or detach the worker thread."""
        self._cancelled = True
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for sig in (self.finished, self.failed):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
            for sig in (self._thread._succeeded, self._thread._errored):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
        self._thread.requestInterruption()
        if self._thread.isRunning():
            if not self._thread.wait(wait_ms):
                thread = self._thread
                thread.setParent(None)
                _ORPHAN_THREADS.add(thread)
                thread.finished.connect(
                    lambda t=thread: (_ORPHAN_THREADS.discard(t), t.deleteLater())
                )
                return
        self._thread.deleteLater()


def stop_ollama_worker(
    worker: Optional[OllamaActionWorker],
    wait_ms: int = 200,
) -> None:
    """Safely cancel and retire an optional OllamaActionWorker."""
    if worker is not None:
        worker.cancel(wait_ms=wait_ms)
