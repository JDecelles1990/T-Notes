"""Background QRunnable workers for Adaptive Next-Step Checklists and PII Scrubbing."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from src.services.next_steps_service import NextStepsService
from src.services.pii_scrubber_service import PiiScrubberService
from src.services.ticket_context_builder import TicketContext


class NextStepsSignals(QObject):
    """Signals emitted by NextStepsWorker back onto the UI thread."""

    finished = Signal(str, int, object)  # ticket_id, request_seq, NextStepsResult
    failed = Signal(str, int, str)       # ticket_id, request_seq, error_message


class NextStepsWorker(QRunnable):
    """Runs NextStepsService.generate_steps on QThreadPool."""

    def __init__(
        self,
        service: NextStepsService,
        context: TicketContext,
        *,
        request_seq: int,
        max_steps: int = 4,
        use_ollama: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = NextStepsSignals()
        self._service = service
        self._context = context
        self.ticket_id = str(context.ticket_id)
        self.request_seq = int(request_seq)
        self._max_steps = int(max_steps)
        self._use_ollama = bool(use_ollama)

    def run(self) -> None:
        try:
            result = self._service.generate_steps(
                self._context,
                max_steps=self._max_steps,
                use_ollama=self._use_ollama,
            )
            self.signals.finished.emit(self.ticket_id, self.request_seq, result)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.signals.failed.emit(
                self.ticket_id,
                self.request_seq,
                str(exc) or "Next-step generation failed",
            )


class PiiScrubberSignals(QObject):
    """Signals emitted by PiiScrubberWorker back onto the UI thread."""

    finished = Signal(int, object)  # request_seq, ScrubbedExport
    failed = Signal(int, str)       # request_seq, error_message


class PiiScrubberWorker(QRunnable):
    """Runs PiiScrubberService.scrub on QThreadPool (for optional Ollama KB polish)."""

    def __init__(
        self,
        service: PiiScrubberService,
        context: TicketContext,
        *,
        request_seq: int,
        custom_terms: tuple[str, ...] = (),
        format_as_kb: bool = False,
        use_ollama: bool = False,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = PiiScrubberSignals()
        self._service = service
        self._context = context
        self.request_seq = int(request_seq)
        self._custom_terms = tuple(custom_terms)
        self._format_as_kb = bool(format_as_kb)
        self._use_ollama = bool(use_ollama)

    def run(self) -> None:
        try:
            exported = self._service.scrub(
                self._context,
                custom_terms=self._custom_terms,
                format_as_kb=self._format_as_kb,
                use_ollama=self._use_ollama,
            )
            self.signals.finished.emit(self.request_seq, exported)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.signals.failed.emit(self.request_seq, str(exc) or "PII scrubbing failed")
