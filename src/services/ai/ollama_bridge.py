"""Persistent QThread event-loop bridge dispatching async OllamaHelper operations."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import Future
from typing import Any, Callable, Coroutine, Optional, Sequence, Type

from PySide6.QtCore import QObject, QThread, Signal
from pydantic import BaseModel

from src.services.ai.ollama_helper import (
    OllamaHelper,
    OllamaRuntimeConfig,
    PROFILE_GPU16K_CPU_EMBED,
)
from src.services.ai.schemas import ScreenshotOcrResult


class _AsyncLoopThread(QThread):
    """Dedicated daemon-style QThread running one persistent asyncio event loop."""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._ready = threading.Event()

    def run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            finally:
                loop.close()
                self._loop = None

    def ensure_loop(self) -> asyncio.AbstractEventLoop:
        self._ready.wait(timeout=5.0)
        if self._loop is None:
            raise RuntimeError("Async loop thread failed to start.")
        return self._loop

    def submit_coro(self, coro: Coroutine[Any, Any, Any]) -> Future:
        loop = self.ensure_loop()
        return asyncio.run_coroutine_threadsafe(coro, loop)

    def stop_loop(self) -> None:
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(loop.stop)


class OllamaQtBridge(QObject):
    """Qt signal/slot bridge managing non-blocking OllamaHelper calls and lifecycle."""

    availability_changed = Signal(bool)
    result_ready = Signal(str, object)
    error_occurred = Signal(str, str)

    def __init__(
        self,
        config: Optional[OllamaRuntimeConfig] = None,
        helper: Optional[OllamaHelper] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._config = config or OllamaRuntimeConfig.from_profile(PROFILE_GPU16K_CPU_EMBED)
        self._helper = helper or OllamaHelper(self._config)
        self._loop_thread: Optional[_AsyncLoopThread] = None
        self._active_futures: dict[str, Future] = {}
        self._cancelled_tasks: set[str] = set()
        self._shutting_down = False
        self._last_available: Optional[bool] = None
        self._lock = threading.Lock()

    @property
    def config(self) -> OllamaRuntimeConfig:
        return self._config

    @property
    def last_available(self) -> Optional[bool]:
        return self._last_available

    def _ensure_thread(self) -> _AsyncLoopThread:
        if self._shutting_down:
            raise RuntimeError("OllamaQtBridge has been shut down.")
        if self._loop_thread is None:
            self._loop_thread = _AsyncLoopThread(self)
            self._loop_thread.start()
        elif not self._loop_thread.isRunning():
            self._loop_thread.start()
        self._loop_thread.ensure_loop()
        return self._loop_thread

    def _emit_availability(self, available: bool) -> None:
        if self._shutting_down:
            return
        if self._last_available != available:
            self._last_available = available
            self.availability_changed.emit(available)

    def _submit_task(self, task_id: str, coro_factory: Callable[[], Coroutine[Any, Any, Any]]) -> str:
        thread = self._ensure_thread()
        with self._lock:
            self._cancelled_tasks.discard(task_id)
            prev = self._active_futures.pop(task_id, None)
            if prev is not None and not prev.done():
                prev.cancel()

        async def _runner() -> Any:
            return await coro_factory()

        fut = thread.submit_coro(_runner())
        with self._lock:
            self._active_futures[task_id] = fut

        def _on_done(completed: Future) -> None:
            with self._lock:
                if self._active_futures.get(task_id) is completed:
                    self._active_futures.pop(task_id, None)
                cancelled = task_id in self._cancelled_tasks or completed.cancelled()
                self._cancelled_tasks.discard(task_id)

            if self._shutting_down or cancelled:
                return
            try:
                value = completed.result()
            except Exception as exc:
                self._emit_availability(False)
                self.error_occurred.emit(task_id, str(exc) or exc.__class__.__name__)
                return

            if task_id == "__availability__":
                self._emit_availability(bool(value))
            else:
                self._emit_availability(True)
                self.result_ready.emit(task_id, value)

        fut.add_done_callback(_on_done)
        return task_id

    def check_availability(self) -> str:
        """Dispatches an async liveness probe; emits availability_changed on change."""
        return self._submit_task("__availability__", self._helper.is_available)

    def extract(
        self,
        task_id: str,
        prompt: str,
        schema: Type[BaseModel],
        system_prompt: str = "",
    ) -> str:
        """Dispatches a structured Pydantic chat extraction task."""
        return self._submit_task(
            task_id,
            lambda: self._helper.extract(prompt=prompt, schema=schema, system_prompt=system_prompt),
        )

    def extract_from_image(
        self,
        task_id: str,
        image_bytes: bytes,
        schema: Type[BaseModel] = ScreenshotOcrResult,
        prompt: Optional[str] = None,
    ) -> str:
        """Dispatches an async screenshot OCR extraction task."""
        if prompt is None:
            return self._submit_task(
                task_id,
                lambda: self._helper.extract_from_image(image_bytes=image_bytes, schema=schema),
            )
        return self._submit_task(
            task_id,
            lambda: self._helper.extract_from_image(
                image_bytes=image_bytes,
                schema=schema,
                prompt=prompt,
            ),
        )

    def embed(self, task_id: str, texts: Sequence[str]) -> str:
        """Dispatches an async embedding batch task."""
        payload = list(texts)
        return self._submit_task(task_id, lambda: self._helper.embed(payload))

    def cancel(self, task_id: str) -> None:
        """Cancels an in-flight task by id so its result is discarded."""
        with self._lock:
            self._cancelled_tasks.add(task_id)
            fut = self._active_futures.pop(task_id, None)
        if fut is not None and not fut.done():
            fut.cancel()

    def reconfigure(self, new_config: OllamaRuntimeConfig) -> None:
        """Updates the helper runtime profile/host cleanly for future tasks."""
        self._config = new_config
        self._helper.reconfigure(new_config)

    def shutdown(self) -> None:
        """Cancels active work, stops the persistent asyncio thread, and waits for exit."""
        if self._shutting_down:
            return
        self._shutting_down = True
        with self._lock:
            futures = list(self._active_futures.values())
            self._active_futures.clear()
        for fut in futures:
            if not fut.done():
                fut.cancel()

        if self._loop_thread is not None:
            self._loop_thread.stop_loop()
            if self._loop_thread.isRunning():
                self._loop_thread.wait(3000)
            self._loop_thread = None
