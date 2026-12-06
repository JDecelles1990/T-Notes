"""Debounced background scratchpad embedding indexer with backoff & pause control."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QObject, QTimer, Signal

from src.repositories.embedding_repository import EmbeddingRepository
from src.services.ai.ollama_bridge import OllamaQtBridge

BACKOFF_SCHEDULE_MS = (5000, 15000, 30000, 60000)
INDEX_DEBOUNCE_MS = 1500


class BackgroundEmbeddingIndexer(QObject):
    """Incrementally embeds pending notes via OllamaQtBridge + EmbeddingRepository."""

    batch_indexed = Signal(int, int)  # (indexed_count, remaining_pending)

    def __init__(
        self,
        embedding_repo: EmbeddingRepository,
        bridge: OllamaQtBridge,
        paused: bool = False,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.embedding_repo = embedding_repo
        self.bridge = bridge
        self._paused = paused
        self._stopped = False
        self._backoff_index = 0
        self._task_seq = 0
        self._in_flight_task_id: Optional[str] = None
        self._in_flight_model: Optional[str] = None
        self._in_flight_items: List[Tuple[int, str, str]] = []

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(INDEX_DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._run_next_batch)

        self._backoff_timer = QTimer(self)
        self._backoff_timer.setSingleShot(True)
        self._backoff_timer.timeout.connect(self._run_next_batch)

        self.bridge.result_ready.connect(self._on_bridge_result)
        self.bridge.error_occurred.connect(self._on_bridge_error)
        self.bridge.availability_changed.connect(self._on_availability_changed)

    @property
    def is_paused(self) -> bool:
        return self._paused

    def pending_count(self) -> int:
        """Returns number of notes still needing an embedding for the active embed model."""
        return self.embedding_repo.count_pending(self.bridge.config.embed_model)

    def set_paused(self, paused: bool) -> None:
        """Pauses or resumes background indexing without blocking the UI thread."""
        self._paused = bool(paused)
        if self._paused:
            self._debounce_timer.stop()
            self._backoff_timer.stop()
            if self._in_flight_task_id:
                self.bridge.cancel(self._in_flight_task_id)
                self._in_flight_task_id = None
                self._in_flight_items = []
        elif not self._stopped:
            self._backoff_index = 0
            self.schedule_index()

    def sync_config(self) -> None:
        """Re-evaluates pending work after a runtime profile / model switch."""
        if self._stopped or self._paused:
            return
        self._backoff_index = 0
        if self._in_flight_task_id:
            self.bridge.cancel(self._in_flight_task_id)
            self._in_flight_task_id = None
            self._in_flight_items = []
        self.schedule_index()

    def schedule_index(self) -> None:
        """Starts/restarts the 1.5s debounce timer before running the next batch."""
        if self._stopped or self._paused:
            return
        self._backoff_timer.stop()
        self._debounce_timer.start()

    def stop(self) -> None:
        """Stops timers and cancels any pending indexing task cleanly."""
        self._stopped = True
        self._debounce_timer.stop()
        self._backoff_timer.stop()
        if self._in_flight_task_id:
            self.bridge.cancel(self._in_flight_task_id)
            self._in_flight_task_id = None
            self._in_flight_items = []

    def _run_next_batch(self) -> None:
        if self._stopped or self._paused or self._in_flight_task_id is not None:
            return

        cfg = self.bridge.config
        pending = self.embedding_repo.fetch_pending(
            cfg.embed_model,
            limit=max(1, int(cfg.embed_batch_size)),
        )
        if not pending:
            self._backoff_index = 0
            return

        self._task_seq += 1
        task_id = f"embed_indexer_batch_{self._task_seq}"
        self._in_flight_task_id = task_id
        self._in_flight_model = cfg.embed_model
        self._in_flight_items = pending
        self.bridge.embed(task_id, [item[2] for item in pending])

    def _on_bridge_result(self, task_id: str, payload: object) -> None:
        if task_id != self._in_flight_task_id:
            return

        items = self._in_flight_items
        model = self._in_flight_model or self.bridge.config.embed_model
        self._in_flight_task_id = None
        self._in_flight_items = []
        self._in_flight_model = None

        if self._stopped:
            return

        vectors = payload if isinstance(payload, list) else []
        to_save = []
        for (scratchpad_id, content_hash, _text), vec in zip(items, vectors):
            to_save.append((scratchpad_id, content_hash, vec))

        saved = self.embedding_repo.save_embeddings_batch(model, to_save)
        self._backoff_index = 0
        remaining = self.embedding_repo.count_pending(self.bridge.config.embed_model)
        self.batch_indexed.emit(saved, remaining)

        if not self._paused and remaining > 0 and saved > 0:
            self._debounce_timer.start()

    def _on_bridge_error(self, task_id: str, _message: str) -> None:
        if task_id != self._in_flight_task_id:
            return

        self._in_flight_task_id = None
        self._in_flight_items = []
        self._in_flight_model = None
        if self._stopped or self._paused:
            return

        delay_ms = BACKOFF_SCHEDULE_MS[min(self._backoff_index, len(BACKOFF_SCHEDULE_MS) - 1)]
        self._backoff_index = min(self._backoff_index + 1, len(BACKOFF_SCHEDULE_MS) - 1)
        self._backoff_timer.start(delay_ms)

    def _on_availability_changed(self, available: bool) -> None:
        if available and not self._stopped and not self._paused:
            self._backoff_index = 0
            if self._in_flight_task_id is None and self.pending_count() > 0:
                self.schedule_index()
