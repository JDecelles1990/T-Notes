"""Background QRunnable worker for M365 diagnostic suggestion scoring and Ollama reranking."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from src.services.m365_suggester_service import M365SuggesterService
from src.services.ticket_context_builder import TicketContext


class M365SuggesterSignals(QObject):
    """Qt signals emitted by M365SuggesterWorker back onto the UI thread."""

    finished = Signal(int, list)
    failed = Signal(int, str)


class M365SuggesterWorker(QRunnable):
    """QThreadPool runnable executing M365SuggesterService.suggest off the UI thread."""

    def __init__(
        self,
        service: M365SuggesterService,
        context: TicketContext,
        *,
        request_seq: int,
        limit: int = 3,
        use_ollama: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = M365SuggesterSignals()
        self._service = service
        self._context = context
        self.request_seq = int(request_seq)
        self._limit = int(limit)
        self._use_ollama = bool(use_ollama)

    def run(self) -> None:
        try:
            suggestions = self._service.suggest(
                self._context,
                limit=self._limit,
                use_ollama=self._use_ollama,
            )
            self.signals.finished.emit(self.request_seq, list(suggestions))
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.signals.failed.emit(self.request_seq, str(exc) or "Suggester failed")
