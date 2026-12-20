"""Non-blocking QThreadPool workers for Similar Solved Tickets search and 2-bullet fix recap."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from src.services.similar_tickets_service import SimilarTicketsService
from src.services.ticket_context_builder import TicketContext


class SimilarTicketsSignals(QObject):
    """Qt signals emitted when background similar-ticket lookup finishes or fails."""

    finished = Signal(int, str, list)   # request_seq, signature, list[SimilarTicketMatch]
    failed = Signal(int, str, str)      # request_seq, signature, error_message


class SimilarTicketsWorker(QRunnable):
    """Executes SimilarTicketsService.find_similar() off the Qt UI thread."""

    def __init__(
        self,
        service: SimilarTicketsService,
        context: TicketContext,
        *,
        request_seq: int,
        signature: str,
        limit: int = 5,
        use_semantic: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = SimilarTicketsSignals()
        self._service = service
        self._context = context
        self._request_seq = int(request_seq)
        self._signature = signature
        self._limit = int(limit)
        self._use_semantic = bool(use_semantic)

    def run(self) -> None:
        try:
            matches = self._service.find_similar(
                self._context,
                limit=self._limit,
                use_semantic=self._use_semantic,
            )
            self.signals.finished.emit(self._request_seq, self._signature, matches)
        except Exception as exc:
            self.signals.failed.emit(self._request_seq, self._signature, str(exc))


class ResolutionRecapSignals(QObject):
    """Qt signals emitted when on-demand 2-bullet fix recap finishes or fails."""

    finished = Signal(str, str, str)  # ticket_id, summary_text, engine
    failed = Signal(str, str)         # ticket_id, error_message


class ResolutionRecapWorker(QRunnable):
    """Executes SimilarTicketsService.summarize_resolution() off the Qt UI thread."""

    def __init__(
        self,
        service: SimilarTicketsService,
        active_context: TicketContext,
        *,
        ticket_id: str,
        past_title: str,
        past_plain_text: str,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = ResolutionRecapSignals()
        self._service = service
        self._active_context = active_context
        self._ticket_id = str(ticket_id)
        self._past_title = past_title
        self._past_plain_text = past_plain_text

    def run(self) -> None:
        try:
            summary, engine = self._service.summarize_resolution(
                self._active_context,
                self._past_title,
                self._past_plain_text,
            )
            self.signals.finished.emit(self._ticket_id, summary, engine)
        except Exception as exc:
            self.signals.failed.emit(self._ticket_id, str(exc))
