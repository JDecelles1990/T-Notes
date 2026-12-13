"""Modal dialogs for editing ticket metadata and quick-adding MSP companies."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_NONE_OPTION_LABEL = "— None —"


class QuickAddCompanyDialog(QDialog):
    """Lightweight modal dialog for creating a company inline from Edit Ticket Metadata."""

    def __init__(
        self,
        company_service: Any,
        *,
        initial_name: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.company_service = company_service
        self.created_company: Optional[dict[str, Any]] = None
        self.setWindowTitle("Quick-Add Company")
        self.setMinimumWidth(420)
        self.setModal(True)

        self._setup_ui(initial_name)

    def _setup_ui(self, initial_name: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 18)

        form = QFormLayout()
        form.setSpacing(10)

        self.txt_name = QLineEdit(initial_name.strip())
        self.txt_name.setPlaceholderText("Required (e.g. Alpine Ski House)")

        self.txt_shortcode = QLineEdit()
        self.txt_shortcode.setPlaceholderText("Optional (e.g. ASH)")

        self.cmb_language = QComboBox()
        self.cmb_language.addItems(["FR-CA", "EN-CA", "Bilingual"])

        self.txt_primary_domain = QLineEdit()
        self.txt_primary_domain.setPlaceholderText("Optional (e.g. alpineski.com)")

        self.txt_tenant_id = QLineEdit()
        self.txt_tenant_id.setPlaceholderText("Optional Entra Tenant UUID")

        self.txt_contact_email = QLineEdit()
        self.txt_contact_email.setPlaceholderText("Optional primary contact email")

        self.txt_notes = QPlainTextEdit()
        self.txt_notes.setPlaceholderText("Optional VPN, firewall, RMM/PSA, or escalation notes...")
        self.txt_notes.setFixedHeight(78)

        form.addRow("Company Name *:", self.txt_name)
        form.addRow("Shortcode:", self.txt_shortcode)
        form.addRow("Language:", self.cmb_language)
        form.addRow("Primary Domain:", self.txt_primary_domain)
        form.addRow("Tenant ID:", self.txt_tenant_id)
        form.addRow("Contact Email:", self.txt_contact_email)
        form.addRow("Notes:", self.txt_notes)
        layout.addLayout(form)

        self.lbl_error = QLabel("")
        self.lbl_error.setStyleSheet("color: #fca5a5; font-weight: 600;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Create Company")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._on_save)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _on_save(self) -> None:
        if self.company_service is None:
            self.lbl_error.setText("Company service is unavailable.")
            self.lbl_error.setVisible(True)
            return
        try:
            self.created_company = self.company_service.create_company(
                self.txt_name.text(),
                shortcode=self.txt_shortcode.text(),
                language=self.cmb_language.currentText(),
                primary_domain=self.txt_primary_domain.text(),
                tenant_id=self.txt_tenant_id.text(),
                contact_email=self.txt_contact_email.text(),
                notes=self.txt_notes.toPlainText(),
            )
        except ValueError as exc:
            self.lbl_error.setText(str(exc))
            self.lbl_error.setVisible(True)
            return
        self.accept()


class EditTicketDialog(QDialog):
    """Dialog for modifying ticket metadata with searchable Company dropdown & quick-add."""

    company_list_changed = Signal()

    def __init__(
        self,
        ticket_number: str = "",
        client_name: str = "",
        title: str = "",
        parent: Optional[QWidget] = None,
        *,
        company_service: Any = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Edit Ticket Metadata")
        self.setMinimumWidth(460)
        self.setModal(True)

        self._ticket_number = ticket_number
        self._client_name = client_name
        self._title = title
        self.company_service = company_service
        self.client_completer: Optional[QCompleter] = None

        self._setup_ui()
        self._reload_companies(selected_name=self._client_name)
        self._update_preview()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(18, 18, 18, 18)

        # Form fields
        form = QFormLayout()
        form.setSpacing(10)

        self.txt_ticket = QLineEdit(self._ticket_number)
        self.txt_ticket.setPlaceholderText("e.g. INC-4092, #10293")
        self.txt_ticket.textChanged.connect(self._update_preview)

        # Searchable Company dropdown + compact '+' quick-add button
        client_row = QHBoxLayout()
        client_row.setSpacing(6)
        self.cmb_client = QComboBox(self)
        self.cmb_client.setObjectName("cmbTicketClient")
        self.cmb_client.setEditable(True)
        self.cmb_client.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_client.setMinimumWidth(260)
        self.txt_client = self.cmb_client.lineEdit()
        self.txt_client.setPlaceholderText("Search or enter client / company...")
        self.cmb_client.currentTextChanged.connect(self._on_client_text_changed)
        self.cmb_client.activated.connect(self._on_client_activated)
        client_row.addWidget(self.cmb_client, 1)

        self.btn_add_company = QPushButton("+", self)
        self.btn_add_company.setObjectName("btnQuickAddCompany")
        self.btn_add_company.setFixedSize(28, 28)
        self.btn_add_company.setToolTip("Add New Company")
        self.btn_add_company.setAccessibleName("Add New Company")
        self.btn_add_company.setVisible(self.company_service is not None)
        self.btn_add_company.clicked.connect(self._on_quick_add_company)
        client_row.addWidget(self.btn_add_company)

        self.txt_title = QLineEdit(self._title)
        self.txt_title.setPlaceholderText("e.g. VPN Disconnect, DNS Resolution Issue")
        self.txt_title.textChanged.connect(self._update_preview)

        form.addRow("Ticket #:", self.txt_ticket)
        form.addRow("Client / Team:", client_row)
        form.addRow("Subject / Summary:", self.txt_title)
        layout.addLayout(form)

        # Live tab title preview
        self.lbl_preview = QLabel()
        self.lbl_preview.setStyleSheet("color: #9cdcfe; font-style: italic; padding: 4px;")
        layout.addWidget(self.lbl_preview)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Details")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self.accept)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show
            animate_dialog_show(self)

    def _reload_companies(self, selected_name: Optional[str] = None) -> None:
        target = (
            self._normalized_client_value()
            if selected_name is None
            else (selected_name or "").strip()
        )
        names: list[str] = []
        self.cmb_client.blockSignals(True)
        self.cmb_client.clear()
        self.cmb_client.addItem(_NONE_OPTION_LABEL, "")
        if self.company_service is not None:
            for comp in self.company_service.list_companies():
                cname = comp["display_name"]
                self.cmb_client.addItem(cname, comp["company_id"])
                names.append(cname)

        completer = QCompleter(names, self.cmb_client)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.cmb_client.setCompleter(completer)
        self.client_completer = completer

        matched_idx = -1
        if target:
            for i in range(1, self.cmb_client.count()):
                if self.cmb_client.itemText(i).casefold() == target.casefold():
                    matched_idx = i
                    break
        if matched_idx >= 0:
            self.cmb_client.setCurrentIndex(matched_idx)
        else:
            self.cmb_client.setCurrentIndex(0)
            self.cmb_client.setEditText(target)
        self.cmb_client.blockSignals(False)

    def _on_client_activated(self, index: int) -> None:
        if index == 0:
            self.cmb_client.setEditText("")
        self._update_preview()

    def _on_client_text_changed(self, _text: str) -> None:
        self._update_preview()

    def _on_quick_add_company(self) -> None:
        if self.company_service is None:
            return
        initial = self._normalized_client_value()
        dlg = QuickAddCompanyDialog(self.company_service, initial_name=initial, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_company is not None:
            new_name = dlg.created_company["display_name"]
            self._reload_companies(selected_name=new_name)
            self._update_preview()
            self.company_list_changed.emit()

    def _normalized_client_value(self) -> str:
        raw = self.cmb_client.currentText().strip()
        if raw == _NONE_OPTION_LABEL:
            return ""
        return raw

    def _update_preview(self) -> None:
        ticket = self.txt_ticket.text().strip() or "Untitled"
        client = self._normalized_client_value()
        title = self.txt_title.text().strip()

        secondary = client or title or "Scratchpad"
        self.lbl_preview.setText(f"Tab Preview:  #{ticket} — {secondary}")

    def get_data(self) -> dict:
        """Returns the edited ticket details."""
        return {
            "ticket_number": self.txt_ticket.text().strip(),
            "client_name": self._normalized_client_value(),
            "title": self.txt_title.text().strip(),
        }
