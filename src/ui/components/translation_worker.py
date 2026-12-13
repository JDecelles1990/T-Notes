"""Non-blocking QThreadPool workers for FR-to-EN translation, summaries, and Argos downloads."""

from typing import Optional, Union

from PySide6.QtCore import QObject, QRunnable, Signal

from src.services.ollama_client import OllamaClient
from src.services.summary_formatter_service import SummaryFormatterService
from src.services.ticket_context_builder import (
    TicketContext,
    TicketContextBuilder,
    TicketContextRequest,
)
from src.services.translation_service import TranslationService


class TranslationSignals(QObject):
    """Qt signals emitted when background translation completes or fails."""

    finished = Signal(object, int, int, str)  # TranslationResult, start, end, original_text
    failed = Signal(str)


class TranslationWorker(QRunnable):
    """Executes TranslationService.translate_fr_to_en() off the UI event loop."""

    def __init__(
        self,
        service: TranslationService,
        selected_text_or_context: Union[TicketContext, str],
        start: int = 0,
        end: int = 0,
        ticket_title: str = "",
        ticket_full_text: str = "",
        use_context: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = TranslationSignals()
        self._service = service
        if isinstance(selected_text_or_context, TicketContext):
            self._context: Optional[TicketContext] = selected_text_or_context
            self._selected_text = selected_text_or_context.selection_text
            self._start = int(start if end > start else selected_text_or_context.selection_start)
            self._end = int(end if end > start else selected_text_or_context.selection_end)
        else:
            self._context = None
            self._selected_text = selected_text_or_context
            self._start = int(start)
            self._end = int(end)
        self._ticket_title = ticket_title
        self._ticket_full_text = ticket_full_text
        self._use_context = bool(use_context)

    def run(self) -> None:
        try:
            if self._context is not None:
                result = self._service.translate_fr_to_en(
                    self._context,
                    use_context=self._use_context,
                )
            else:
                result = self._service.translate_fr_to_en(
                    selected_text=self._selected_text,
                    ticket_title=self._ticket_title,
                    ticket_full_text=self._ticket_full_text,
                    selection_start=self._start,
                    selection_end=self._end,
                    use_context=self._use_context,
                )
            self.signals.finished.emit(result, self._start, self._end, self._selected_text)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class SummarySignals(QObject):
    """Qt signals emitted when background summary formatting completes or fails."""

    finished = Signal(object)  # FormattedSummary
    failed = Signal(str)


class SummaryWorker(QRunnable):
    """Executes SummaryFormatterService.format_with_context() off the UI event loop."""

    def __init__(
        self,
        context: TicketContext,
        audience: str = "internal_psa",
        *,
        ollama: Optional[OllamaClient] = None,
        prefer_ollama: bool = True,
        technician_name: str = "",
        technician_email: str = "",
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = SummarySignals()
        self._context = context
        self._audience = audience
        self._ollama = ollama
        self._prefer_ollama = bool(prefer_ollama)
        self._technician_name = technician_name
        self._technician_email = technician_email

    def run(self) -> None:
        try:
            summary = SummaryFormatterService.format_with_context(
                self._context,
                audience=self._audience,
                ollama=self._ollama,
                prefer_ollama=self._prefer_ollama,
                technician_name=self._technician_name,
                technician_email=self._technician_email,
            )
            self.signals.finished.emit(summary)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class ArgosInstallSignals(QObject):
    """Qt signals emitted when offline FR->EN Argos model download completes or fails."""

    finished = Signal(bool)
    failed = Signal(str)


class ArgosInstallWorker(QRunnable):
    """Downloads/installs the offline Argos FR->EN package on a background worker thread."""

    def __init__(self, service: TranslationService) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = ArgosInstallSignals()
        self._service = service

    def run(self) -> None:
        try:
            ok = self._service.ensure_argos_fr_en_installed()
            self.signals.finished.emit(bool(ok))
        except Exception as exc:
            self.signals.failed.emit(str(exc))
