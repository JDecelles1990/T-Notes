"""Dark Cyber Neon Aurora modal dialog for creating or editing a multi-role company contact."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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

from src.core.contacts_model import (
    ALL_CONTACT_ROLES,
    ROLE_DESCRIPTIONS,
    ROLE_DISPLAY_LABELS,
    ROLE_MAIN_CONTACT,
    ROLE_SUPERVISOR_PERMS,
    ROLE_SUPERVISOR_TECH,
    ROLE_TICKET_CREATOR,
    ROLE_VIP,
    CompanyContact,
    sanitize_contact_fields,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.flow_layout import FlowLayout
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.iridescent_glass_menu import apply_glass_popups_to_window

ROLE_BADGE_COLORS: dict[str, tuple[str, str, str]] = {
    ROLE_MAIN_CONTACT: ("#38bdf8", "rgba(56, 189, 248, 0.16)", "rgba(56, 189, 248, 0.55)"),
    ROLE_TICKET_CREATOR: ("#c4b5fd", "rgba(139, 92, 246, 0.16)", "rgba(167, 139, 250, 0.55)"),
    ROLE_SUPERVISOR_TECH: ("#34d399", "rgba(16, 185, 129, 0.16)", "rgba(52, 211, 153, 0.55)"),
    ROLE_SUPERVISOR_PERMS: ("#fb923c", "rgba(249, 115, 22, 0.16)", "rgba(251, 146, 60, 0.55)"),
    ROLE_VIP: ("#fde047", "rgba(234, 179, 8, 0.20)", "rgba(250, 204, 21, 0.70)"),
}


def build_role_pill_stylesheet(role_id: str, *, checkable: bool = False) -> str:
    fg, bg, border = ROLE_BADGE_COLORS.get(
        role_id, ("#94a3b8", "rgba(148, 163, 184, 0.14)", "rgba(148, 163, 184, 0.40)")
    )
    if not checkable:
        return (
            f"color: {fg}; background-color: {bg}; border: 1px solid {border}; "
            "border-radius: 8px; padding: 1px 7px; font-size: 8pt; font-weight: 700;"
        )
    return (
        "QPushButton {"
        "  color: #94a3b8; background-color: rgba(15, 23, 42, 0.72);"
        "  border: 1px solid rgba(100, 116, 139, 0.45); border-radius: 10px;"
        "  padding: 4px 10px; font-size: 8.5pt; font-weight: 600;"
        "}"
        "QPushButton:hover {"
        f"  color: {fg}; border-color: {border};"
        "}"
        "QPushButton:checked {"
        f"  color: {fg}; background-color: {bg}; border: 1px solid {border}; font-weight: 700;"
        "}"
    )


class CompanyContactDialog(QDialog):
    """Modal dialog to create or edit one multi-role CompanyContact record."""

    def __init__(
        self,
        company_id: str,
        contact: Optional[CompanyContact] = None,
        parent: Optional[QWidget] = None,
        *,
        initial_name: str = "",
        initial_email: str = "",
        initial_phone: str = "",
    ) -> None:
        super().__init__(parent)
        self._company_id = str(company_id)
        self._existing = contact
        self._saved_contact: Optional[CompanyContact] = None
        self.role_buttons: dict[str, QPushButton] = {}

        is_edit = contact is not None
        self.setWindowTitle("Edit Company Contact" if is_edit else "Add Company Contact")
        self.setMinimumWidth(470)
        self.setModal(True)

        self._setup_ui(
            initial_name=contact.full_name if contact is not None else initial_name,
            initial_email=contact.email if contact is not None else initial_email,
            initial_phone=contact.phone if contact is not None else initial_phone,
            initial_title=contact.job_title if contact is not None else "",
            initial_notes=contact.notes if contact is not None else "",
            initial_roles=contact.roles if contact is not None else (),
        )
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])
        apply_glass_popups_to_window(self)
        install_cyber_popup_chrome(
            self, title="👤 Edit Contact" if is_edit else "👤 Add Company Contact"
        )

    def _setup_ui(
        self,
        *,
        initial_name: str,
        initial_email: str,
        initial_phone: str,
        initial_title: str,
        initial_notes: str,
        initial_roles: tuple[str, ...],
    ) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.txt_full_name = QLineEdit(initial_name, self)
        self.txt_full_name.setPlaceholderText("Full name (e.g. Marie Tremblay)")

        self.txt_email = QLineEdit(initial_email, self)
        self.txt_email.setPlaceholderText("Email / UPN (e.g. marie@company.com)")

        self.txt_phone = QLineEdit(initial_phone, self)
        self.txt_phone.setPlaceholderText("Phone / Ext (optional)")

        self.txt_job_title = QLineEdit(initial_title, self)
        self.txt_job_title.setPlaceholderText("Job title / department (optional)")

        self.txt_notes = QPlainTextEdit(self)
        self.txt_notes.setPlainText(initial_notes)
        self.txt_notes.setPlaceholderText("Availability, escalation notes, preferred language (optional)")
        self.txt_notes.setFixedHeight(64)

        form.addRow("Full Name:", self.txt_full_name)
        form.addRow("Email / UPN:", self.txt_email)
        form.addRow("Phone / Ext:", self.txt_phone)
        form.addRow("Job Title:", self.txt_job_title)
        form.addRow("Notes:", self.txt_notes)
        layout.addLayout(form)

        lbl_roles = QLabel("Roles (select one or more):", self)
        lbl_roles.setStyleSheet("color: #7dd3fc; font-size: 9pt; font-weight: 700;")
        layout.addWidget(lbl_roles)

        roles_host = QWidget(self)
        roles_flow = FlowLayout(roles_host, margin=0, h_spacing=6, v_spacing=6)
        initial_role_set = set(initial_roles)
        for role_id in ALL_CONTACT_ROLES:
            btn = QPushButton(ROLE_DISPLAY_LABELS[role_id], roles_host)
            btn.setCheckable(True)
            btn.setChecked(role_id in initial_role_set)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(ROLE_DESCRIPTIONS[role_id])
            btn.setProperty("cyberSkipColorButton", True)
            btn.setStyleSheet(build_role_pill_stylesheet(role_id, checkable=True))
            self.role_buttons[role_id] = btn
            roles_flow.addWidget(btn)
        layout.addWidget(roles_host)

        self.lbl_error = QLabel("", self)
        self.lbl_error.setStyleSheet("color: #fca5a5; font-weight: 600; font-size: 8.5pt;")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        layout.addWidget(self.lbl_error)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save Contact", self)
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(self.btn_save)
        layout.addLayout(btn_row)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_shown_once", False):
            self._shown_once = True
            from src.ui.components.panel_transition import animate_dialog_show

            animate_dialog_show(self)

    def _selected_roles(self) -> tuple[str, ...]:
        return tuple(
            role_id
            for role_id in ALL_CONTACT_ROLES
            if self.role_buttons[role_id].isChecked()
        )

    def _on_save(self) -> None:
        try:
            cleaned = sanitize_contact_fields(
                full_name=self.txt_full_name.text(),
                email=self.txt_email.text(),
                phone=self.txt_phone.text(),
                job_title=self.txt_job_title.text(),
                notes=self.txt_notes.toPlainText(),
                roles=self._selected_roles(),
            )
        except ValueError as exc:
            self.lbl_error.setText(str(exc))
            self.lbl_error.setVisible(True)
            return

        self.lbl_error.setVisible(False)
        self._saved_contact = CompanyContact(
            id=self._existing.id if self._existing is not None else None,
            company_id=self._company_id,
            full_name=cleaned["full_name"],
            email=cleaned["email"],
            phone=cleaned["phone"],
            job_title=cleaned["job_title"],
            notes=cleaned["notes"],
            roles=cleaned["roles"],
            created_at=self._existing.created_at if self._existing is not None else "",
            updated_at=self._existing.updated_at if self._existing is not None else "",
        )
        self.accept()

    def get_contact(self) -> CompanyContact:
        """Returns the validated CompanyContact dataclass."""
        if self._saved_contact is not None:
            return self._saved_contact
        cleaned = sanitize_contact_fields(
            full_name=self.txt_full_name.text(),
            email=self.txt_email.text(),
            phone=self.txt_phone.text(),
            job_title=self.txt_job_title.text(),
            notes=self.txt_notes.toPlainText(),
            roles=self._selected_roles(),
        )
        return CompanyContact(
            id=self._existing.id if self._existing is not None else None,
            company_id=self._company_id,
            full_name=cleaned["full_name"],
            email=cleaned["email"],
            phone=cleaned["phone"],
            job_title=cleaned["job_title"],
            notes=cleaned["notes"],
            roles=cleaned["roles"],
            created_at=self._existing.created_at if self._existing is not None else "",
            updated_at=self._existing.updated_at if self._existing is not None else "",
        )
