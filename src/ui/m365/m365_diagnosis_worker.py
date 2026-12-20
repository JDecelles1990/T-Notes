"""Background QRunnable worker for M365 diagnosis note synthesis."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal

from src.services.m365_diagnosis_service import M365DiagnosisService, M365ExecutionRecord
from src.services.ticket_context_builder import TicketContext


class M365DiagnosisSignals(QObject):
    """Qt signals emitted by M365DiagnosisWorker back onto the UI thread."""

    finished = Signal(str, int, object)  # ticket_id, request_seq, DiagnosisNote
    failed = Signal(str, int, str)       # ticket_id, request_seq, error_message


class M365DiagnosisWorker(QRunnable):
    """QThreadPool worker running M365DiagnosisService.build_diagnosis_note off the UI thread."""

    def __init__(
        self,
        service: M365DiagnosisService,
        context: TicketContext,
        record: M365ExecutionRecord,
        *,
        request_seq: int,
        use_ollama: bool = True,
        ollama_client: Any = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = M365DiagnosisSignals()
        self._service = service
        self._context = context
        self._record = record
        self.ticket_id = str(record.ticket_id)
        self.request_seq = int(request_seq)
        self._use_ollama = bool(use_ollama)
        self._ollama_client = ollama_client

    def run(self) -> None:
        try:
            note = self._service.build_diagnosis_note(
                self._context,
                self._record,
                use_ollama=self._use_ollama,
                ollama_client=self._ollama_client,
            )
            self.signals.finished.emit(self.ticket_id, self.request_seq, note)
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.signals.failed.emit(
                self.ticket_id,
                self.request_seq,
                str(exc) or "Diagnosis generation failed",
            )
