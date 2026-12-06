"""Non-blocking QThreadPool workers for FR-to-EN translation and Argos model downloads."""

from PySide6.QtCore import QObject, QRunnable, Signal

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
        selected_text: str,
        start: int,
        end: int,
        ticket_title: str = "",
        ticket_full_text: str = "",
        use_context: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = TranslationSignals()
        self._service = service
        self._selected_text = selected_text
        self._start = int(start)
        self._end = int(end)
        self._ticket_title = ticket_title
        self._ticket_full_text = ticket_full_text
        self._use_context = bool(use_context)

    def run(self) -> None:
        try:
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
