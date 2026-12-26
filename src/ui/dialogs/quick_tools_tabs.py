"""Modular tab widgets for Decoders, Network/DNS, Email Headers, Error Lookup, and Command Library."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional
import uuid

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.core.quick_tools_command_library import (
    BUILTIN_READONLY_COMMANDS,
    COMMAND_CATEGORIES,
    COMMAND_SHELLS,
    CommandTemplate,
    filter_commands,
    format_command_insert,
    format_command_learning_guide,
    render_command_template,
)
from src.core.quick_tools_dictionary import (
    DICTIONARY_CATEGORIES,
    DictionaryEntry,
    format_dictionary_example,
    format_dictionary_explanation,
    format_dictionary_note,
    get_dictionary_entry,
    search_dictionary,
)
from src.core.quick_tools_decoders import (
    _format_jwt_text,
    auto_detect_and_decode,
    compute_hashes_bytes,
    compute_hashes_text,
    convert_timestamp,
    decode_base64,
    decode_jwt,
    defang_ioc,
    encode_base64,
    format_decoder_summary,
    format_timestamp_result,
    refang_ioc,
    unwrap_safelink_or_redirect,
)
from src.core.quick_tools_error_catalog import (
    ERROR_CATALOG_CATEGORIES,
    ErrorCatalogEntry,
    format_error_entry_note,
    format_error_learning_guide,
    search_error_catalog,
)
from src.core.quick_tools_mail_headers import (
    MailHeaderReport,
    analyze_email_headers,
    format_mail_header_summary,
)
from src.core.quick_tools_network import (
    VALID_DNS_RECORD_TYPES,
    calculate_ipv4_subnet,
    format_mac_text,
    format_network_summary,
    format_subnet_text,
    normalize_mac,
)
from src.services.network_probe_service import (
    DnsProbeResult,
    NetworkProbeService,
    PingProbeResult,
    TcpPortProbeResult,
)
from src.ui.components.cyber_popup_chrome import install_cyber_popup_chrome
from src.ui.components.glow_effect import apply_glow_to_buttons, apply_glow_to_inputs
from src.ui.components.neon_scrollbar import install_iridescent_scrollbars

_ORPHAN_PROBE_WORKERS: set[QThread] = set()
_PORT_PRESETS: tuple[int, ...] = (22, 25, 53, 80, 443, 445, 587, 3389, 5985)


def _mark_static(lbl: QLabel) -> QLabel:
    """Marks a QLabel so animated gradient passes preserve its semantic status color."""
    lbl.setProperty("cyberStaticText", True)
    return lbl


def _make_help_btn(parent: QWidget, tab_key: str, on_open_help: Callable[[str], None]) -> QPushButton:
    btn = QPushButton("❔ Help", parent)
    btn.setToolTip("Open help guide for this tab (F1)")
    btn.clicked.connect(lambda: on_open_help(tab_key))
    return btn


class _NetworkProbeWorker(QThread):
    completed = Signal(int, str, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        request_id: int,
        kind: str,
        fn: Callable[[], Any],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.request_id = request_id
        self.kind = kind
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
            if not self.isInterruptionRequested():
                self.completed.emit(self.request_id, self.kind, res)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(self.request_id, self.kind, str(exc))


# ---------------------------------------------------------------------------
# Tab 3: Decoders & Token Inspector (100% offline)
# ---------------------------------------------------------------------------


class DecodersTabWidget(QWidget):
    """Offline Smart Auto-Detect decoder, Base64/PS, JWT inspector, SafeLinks, Timestamps & Hashes."""

    tab_key = "decoders"

    def __init__(
        self,
        *,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_open_help: Callable[[str], None],
        on_feedback: Callable[[str, str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_open_help = on_open_help
        self._on_feedback = on_feedback
        self._language = language
        self._last_title = "Output"
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel("🔐 Offline Decoders, JWT Inspector, SafeLinks, Timestamps & Hashes", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)

        self.cmb_mode = QComboBox(self)
        self.cmb_mode.addItem("Smart Auto-Detect", "auto")
        self.cmb_mode.addItem("Base64 (UTF-8)", "b64")
        self.cmb_mode.addItem("PowerShell -EncodedCommand (UTF-16LE)", "ps_b64")
        self.cmb_mode.addItem("JWT / Entra Token Inspector", "jwt")
        self.cmb_mode.addItem("URL / SafeLinks Unwrapper", "safelink")
        self.cmb_mode.addItem("Timestamp (Epoch / AD FILETIME)", "timestamp")
        self.cmb_mode.addItem("Hashes (SHA-256 / SHA-1 / MD5)", "hash")
        top.addWidget(self.cmb_mode)

        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        top.addWidget(self.btn_help)
        layout.addLayout(top)

        self.txt_input = QPlainTextEdit(self)
        self.txt_input.setPlaceholderText(
            "Paste Base64, PowerShell -EncodedCommand, JWT token, Outlook SafeLink, "
            "Unix Epoch, 18-digit AD FILETIME, ISO-8601 date, or text to hash..."
        )
        self.txt_input.setStyleSheet("font-family: Consolas, monospace;")
        self.txt_input.setMaximumHeight(140)
        install_iridescent_scrollbars(self.txt_input)
        layout.addWidget(self.txt_input)

        act = QHBoxLayout()
        self.btn_decode = QPushButton("⚡ Decode / Run", self)
        self.btn_decode.clicked.connect(self.run_decode)
        self.btn_encode = QPushButton("🔒 Encode", self)
        self.btn_encode.clicked.connect(self.run_encode)
        self.btn_defang = QPushButton("🛡️ Defang", self)
        self.btn_defang.clicked.connect(self._on_defang)
        self.btn_refang = QPushButton("🔓 Refang", self)
        self.btn_refang.clicked.connect(self._on_refang)
        self.btn_hash_file = QPushButton("📂 Hash File…", self)
        self.btn_hash_file.clicked.connect(self._on_hash_file)
        self.btn_now = QPushButton("🕒 Now", self)
        self.btn_now.clicked.connect(self._on_now_timestamp)
        self.btn_paste = QPushButton("📋 Paste", self)
        self.btn_paste.clicked.connect(self._on_paste)
        self.btn_clear = QPushButton("🧹 Clear", self)
        self.btn_clear.clicked.connect(self._on_clear)

        for b in (
            self.btn_decode,
            self.btn_encode,
            self.btn_defang,
            self.btn_refang,
            self.btn_hash_file,
            self.btn_now,
            self.btn_paste,
            self.btn_clear,
        ):
            act.addWidget(b)
        act.addStretch()
        layout.addLayout(act)

        out_head = QHBoxLayout()
        self.lbl_detected_badge = _mark_static(QLabel("Ready — paste any token, link, or encoded text.", self))
        self.lbl_detected_badge.setStyleSheet(
            "color: #94a3b8; font-weight: 700; padding: 2px 8px; "
            "border: 1px solid rgba(148,163,184,0.35); border-radius: 8px;"
        )
        out_head.addWidget(self.lbl_detected_badge, 1)

        self.btn_copy_out = QPushButton("📋 Copy Output", self)
        self.btn_copy_out.clicked.connect(lambda: self._on_copy(self.txt_output.toPlainText(), self._last_title))
        self.btn_insert_out = QPushButton("📥 Insert Summary", self)
        self.btn_insert_out.setEnabled(self._on_insert is not None)
        self.btn_insert_out.clicked.connect(self._on_insert_output)
        out_head.addWidget(self.btn_copy_out)
        out_head.addWidget(self.btn_insert_out)
        layout.addLayout(out_head)

        self.txt_output = QPlainTextEdit(self)
        self.txt_output.setReadOnly(True)
        self.txt_output.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_output)
        layout.addWidget(self.txt_output, 1)

    def set_language(self, language: str) -> None:
        self._language = language

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        self.txt_input.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")
        self.txt_output.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")

    def _set_badge(self, text: str, fg: str = "#38bdf8") -> None:
        self.lbl_detected_badge.setText(text)
        self.lbl_detected_badge.setStyleSheet(
            f"color: {fg}; font-weight: 700; padding: 2px 8px; "
            f"border: 1px solid {fg}; border-radius: 8px;"
        )

    def load_input(self, value: str, mode: str = "auto") -> None:
        idx = self.cmb_mode.findData(mode)
        if idx >= 0:
            self.cmb_mode.setCurrentIndex(idx)
        self.txt_input.setPlainText(value or "")
        if (value or "").strip():
            self.run_decode()

    def run_decode(self) -> None:
        raw = self.txt_input.toPlainText().strip()
        mode = str(self.cmb_mode.currentData() or "auto")
        if not raw:
            self._on_feedback("Paste input first.", "#f59e0b")
            return
        try:
            if mode == "auto":
                res = auto_detect_and_decode(raw)
                self._last_title = res.detected_kind
                self.txt_output.setPlainText(res.decoded_text)
                fg = "#f87171" if res.details.get("is_expired") is True else "#34d399"
                self._set_badge(f"{res.detected_kind} — {res.summary}", fg)
            elif mode == "b64":
                decoded = decode_base64(raw, ps_utf16le=False)
                self._last_title = "Base64 Decode"
                self.txt_output.setPlainText(decoded)
                self._set_badge("Base64 (UTF-8) decoded", "#34d399")
            elif mode == "ps_b64":
                decoded = decode_base64(raw, ps_utf16le=True)
                self._last_title = "PowerShell -EncodedCommand"
                self.txt_output.setPlainText(decoded)
                self._set_badge("PowerShell UTF-16LE decoded", "#34d399")
            elif mode == "jwt":
                jwt_res = decode_jwt(raw)
                self._last_title = "JWT / Entra ID Token"
                self.txt_output.setPlainText(_format_jwt_text(jwt_res))
                self._set_badge(jwt_res.expiry_badge, "#f87171" if jwt_res.is_expired else "#34d399")
            elif mode == "safelink":
                uw = unwrap_safelink_or_redirect(raw)
                self._last_title = uw.provider
                self.txt_output.setPlainText(f"Provider: {uw.provider}\nTarget:   {uw.unwrapped_url}")
                self._set_badge(uw.provider, "#34d399" if uw.was_wrapped else "#94a3b8")
            elif mode == "timestamp":
                ts = convert_timestamp(raw)
                self._last_title = ts.source_kind
                self.txt_output.setPlainText(format_timestamp_result(ts))
                self._set_badge(f"{ts.source_kind} → {ts.utc_iso}", "#34d399")
            elif mode == "hash":
                hashes = compute_hashes_text(self.txt_input.toPlainText())
                self._last_title = "Text Hashes"
                self.txt_output.setPlainText(
                    f"SHA-256: {hashes['sha256']}\nSHA-1:   {hashes['sha1']}\nMD5:     {hashes['md5']}"
                )
                self._set_badge("SHA-256 / SHA-1 / MD5 computed", "#34d399")
            self._on_feedback(f"✓ {self._last_title} ready.", "#34d399")
        except Exception as exc:
            self._set_badge(f"Error: {exc}", "#f87171")
            self._on_feedback(str(exc), "#f87171")

    def run_encode(self) -> None:
        raw = self.txt_input.toPlainText()
        if not raw:
            self._on_feedback("Enter text to encode first.", "#f59e0b")
            return
        mode = str(self.cmb_mode.currentData() or "auto")
        if mode == "ps_b64":
            encoded = encode_base64(raw, ps_utf16le=True)
            self._last_title = "PowerShell -EncodedCommand"
            self.txt_output.setPlainText(f"powershell.exe -EncodedCommand {encoded}")
            self._set_badge("Encoded PowerShell UTF-16LE", "#38bdf8")
        else:
            encoded = encode_base64(raw, urlsafe=False, ps_utf16le=False)
            self._last_title = "Base64 Encode"
            self.txt_output.setPlainText(encoded)
            self._set_badge("Encoded Base64 (UTF-8)", "#38bdf8")
        self._on_feedback(f"✓ {self._last_title} ready.", "#34d399")

    def _on_defang(self) -> None:
        raw = self.txt_input.toPlainText().strip()
        if not raw:
            return
        self._last_title = "Defanged IOC"
        self.txt_output.setPlainText(defang_ioc(raw))
        self._set_badge("IOC Defanged (ticket-safe)", "#fbbf24")

    def _on_refang(self) -> None:
        raw = self.txt_input.toPlainText().strip()
        if not raw:
            return
        self._last_title = "Refanged IOC"
        self.txt_output.setPlainText(refang_ioc(raw))
        self._set_badge("IOC Refanged (raw)", "#38bdf8")

    def _on_hash_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(self, "Choose File to Hash", "", "All Files (*)")
        if not path_str:
            return
        try:
            data = Path(path_str).read_bytes()
            hashes = compute_hashes_bytes(data)
            self._last_title = f"File Hash ({Path(path_str).name})"
            self.txt_output.setPlainText(
                f"File:    {path_str}\nSize:    {len(data)} bytes\n"
                f"SHA-256: {hashes['sha256']}\nSHA-1:   {hashes['sha1']}\nMD5:     {hashes['md5']}"
            )
            self._set_badge(f"Hashed {Path(path_str).name}", "#34d399")
        except Exception as exc:
            self._set_badge(f"File hash failed: {exc}", "#f87171")

    def _on_now_timestamp(self) -> None:
        self.cmb_mode.setCurrentIndex(self.cmb_mode.findData("timestamp"))
        self.txt_input.setPlainText("now")
        self.run_decode()

    def _on_paste(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            self.txt_input.setPlainText(cb.text())
            self.run_decode()

    def _on_clear(self) -> None:
        self.txt_input.clear()
        self.txt_output.clear()
        self._set_badge("Ready — paste any token, link, or encoded text.", "#94a3b8")

    def _on_insert_output(self) -> None:
        body = self.txt_output.toPlainText().strip()
        if body and self._on_insert is not None:
            self._on_insert(format_decoder_summary(self._last_title, body, language=self._language))


# ---------------------------------------------------------------------------
# Tab 4: Network, Subnet & DNS (Offline Math + Live Read-Only Probes)
# ---------------------------------------------------------------------------


class NetworkDnsTabWidget(QWidget):
    """Offline IPv4/CIDR & MAC calculators plus non-blocking read-only DNS/Port/Ping probes."""

    tab_key = "network"

    def __init__(
        self,
        *,
        probe_service: Optional[NetworkProbeService] = None,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_open_help: Callable[[str], None],
        on_feedback: Callable[[str, str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._probe_service = probe_service or NetworkProbeService()
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_open_help = on_open_help
        self._on_feedback = on_feedback
        self._language = language
        self._request_id = 0
        self._probe_worker: Optional[_NetworkProbeWorker] = None
        self._last_probe_kind = "dns"
        self._closing = False
        self._setup_ui()
        self._recalc_subnet()
        self._recalc_mac()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel("🌐 Offline IPv4/CIDR & MAC Calculators + Live Read-Only DNS / Port / Ping", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)
        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        top.addWidget(self.btn_help)
        layout.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        layout.addWidget(split, 1)

        # Left Pane: Offline Math
        left = QWidget(split)
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.setSpacing(8)

        grp_sub = QGroupBox("IPv4 / CIDR Subnet Calculator (Offline)", left)
        sub_lay = QVBoxLayout(grp_sub)
        sub_row = QHBoxLayout()
        self.txt_cidr = QLineEdit("192.168.10.42/24", grp_sub)
        self.txt_cidr.setPlaceholderText("e.g. 192.168.10.42/24 or 10.0.0.5 255.255.252.0")
        self.txt_cidr.setStyleSheet("font-family: Consolas, monospace;")
        self.txt_cidr.textChanged.connect(lambda _: self._recalc_subnet())
        sub_row.addWidget(self.txt_cidr, 1)
        self.btn_copy_subnet = QPushButton("📋", grp_sub)
        self.btn_copy_subnet.clicked.connect(lambda: self._on_copy(self.txt_subnet_out.toPlainText(), "Subnet"))
        self.btn_insert_subnet = QPushButton("📥", grp_sub)
        self.btn_insert_subnet.setEnabled(self._on_insert is not None)
        self.btn_insert_subnet.clicked.connect(
            lambda: self._insert_net("subnet", self.txt_subnet_out.toPlainText())
        )
        sub_row.addWidget(self.btn_copy_subnet)
        sub_row.addWidget(self.btn_insert_subnet)
        sub_lay.addLayout(sub_row)

        self.txt_subnet_out = QPlainTextEdit(grp_sub)
        self.txt_subnet_out.setReadOnly(True)
        self.txt_subnet_out.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_subnet_out)
        sub_lay.addWidget(self.txt_subnet_out, 1)
        l_lay.addWidget(grp_sub, 3)

        grp_mac = QGroupBox("MAC Address Normalizer (Offline)", left)
        mac_lay = QVBoxLayout(grp_mac)
        mac_row = QHBoxLayout()
        self.txt_mac = QLineEdit("aa:bb:cc:dd:ee:ff", grp_mac)
        self.txt_mac.setPlaceholderText("aa:bb:cc:dd:ee:ff, AA-BB-CC-DD-EE-FF, or aabb.ccdd.eeff")
        self.txt_mac.setStyleSheet("font-family: Consolas, monospace;")
        self.txt_mac.textChanged.connect(lambda _: self._recalc_mac())
        mac_row.addWidget(self.txt_mac, 1)
        self.btn_copy_mac = QPushButton("📋", grp_mac)
        self.btn_copy_mac.clicked.connect(lambda: self._on_copy(self.txt_mac_out.toPlainText(), "MAC"))
        self.btn_insert_mac = QPushButton("📥", grp_mac)
        self.btn_insert_mac.setEnabled(self._on_insert is not None)
        self.btn_insert_mac.clicked.connect(
            lambda: self._insert_net("mac", self.txt_mac_out.toPlainText())
        )
        mac_row.addWidget(self.btn_copy_mac)
        mac_row.addWidget(self.btn_insert_mac)
        mac_lay.addLayout(mac_row)

        self.txt_mac_out = QPlainTextEdit(grp_mac)
        self.txt_mac_out.setReadOnly(True)
        self.txt_mac_out.setMaximumHeight(135)
        self.txt_mac_out.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_mac_out)
        mac_lay.addWidget(self.txt_mac_out)
        l_lay.addWidget(grp_mac, 2)
        split.addWidget(left)

        # Right Pane: Live Local Read-Only Probes
        grp_probe = QGroupBox("Live Local Read-Only Probes (Non-Blocking)", split)
        p_lay = QVBoxLayout(grp_probe)
        p_lay.setSpacing(6)

        host_row = QHBoxLayout()
        host_row.addWidget(QLabel("Host / Domain / IP:", grp_probe))
        self.txt_probe_host = QLineEdit(grp_probe)
        self.txt_probe_host.setPlaceholderText("e.g. contoso.com, outlook.office365.com, 8.8.8.8")
        self.txt_probe_host.setStyleSheet("font-family: Consolas, monospace;")
        host_row.addWidget(self.txt_probe_host, 1)
        p_lay.addLayout(host_row)

        dns_row = QHBoxLayout()
        dns_row.addWidget(QLabel("DNS Type:", grp_probe))
        self.cmb_dns_type = QComboBox(grp_probe)
        self.cmb_dns_type.addItems(list(VALID_DNS_RECORD_TYPES))
        self.cmb_dns_type.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_dns_type.setMinimumWidth(86)
        if self.cmb_dns_type.view() is not None:
            self.cmb_dns_type.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        dns_row.addWidget(self.cmb_dns_type)
        dns_row.addWidget(QLabel("DKIM Selector:", grp_probe))
        self.txt_dkim_selector = QLineEdit("selector1", grp_probe)
        self.txt_dkim_selector.setFixedWidth(100)
        dns_row.addWidget(self.txt_dkim_selector)
        dns_row.addWidget(QLabel("Port:", grp_probe))
        self.spin_port = QSpinBox(grp_probe)
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(443)
        self.spin_port.setFixedWidth(74)
        dns_row.addWidget(self.spin_port)
        p_lay.addLayout(dns_row)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Ports:", grp_probe))
        for port in _PORT_PRESETS:
            chip = QPushButton(str(port), grp_probe)
            chip.setFixedHeight(24)
            chip.clicked.connect(lambda _c=False, p=port: self.spin_port.setValue(p))
            preset_row.addWidget(chip)
        preset_row.addStretch()
        p_lay.addLayout(preset_row)

        btn_row = QHBoxLayout()
        self.btn_dns_lookup = QPushButton("🔍 DNS Lookup", grp_probe)
        self.btn_dns_lookup.clicked.connect(self.run_dns_probe)
        self.btn_port_check = QPushButton("🔌 Check Port", grp_probe)
        self.btn_port_check.clicked.connect(self.run_port_probe)
        self.btn_ping = QPushButton("📡 Ping (4x)", grp_probe)
        self.btn_ping.clicked.connect(self.run_ping_probe)
        self.btn_cancel_probe = QPushButton("⏹ Cancel", grp_probe)
        self.btn_cancel_probe.setEnabled(False)
        self.btn_cancel_probe.clicked.connect(self.cancel_probe)
        for b in (self.btn_dns_lookup, self.btn_port_check, self.btn_ping, self.btn_cancel_probe):
            btn_row.addWidget(b)
        btn_row.addStretch()
        p_lay.addLayout(btn_row)

        status_row = QHBoxLayout()
        self.lbl_probe_status = _mark_static(QLabel("Idle — ready for read-only DNS / TCP / Ping probe.", grp_probe))
        self.lbl_probe_status.setStyleSheet("color: #94a3b8; font-weight: 600;")
        status_row.addWidget(self.lbl_probe_status, 1)
        self.btn_copy_probe = QPushButton("📋 Copy", grp_probe)
        self.btn_copy_probe.clicked.connect(lambda: self._on_copy(self.txt_probe_out.toPlainText(), "Probe Result"))
        self.btn_insert_probe = QPushButton("📥 Insert Summary", grp_probe)
        self.btn_insert_probe.setEnabled(self._on_insert is not None)
        self.btn_insert_probe.clicked.connect(
            lambda: self._insert_net(self._last_probe_kind, self.txt_probe_out.toPlainText())
        )
        status_row.addWidget(self.btn_copy_probe)
        status_row.addWidget(self.btn_insert_probe)
        p_lay.addLayout(status_row)

        self.txt_probe_out = QPlainTextEdit(grp_probe)
        self.txt_probe_out.setReadOnly(True)
        self.txt_probe_out.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_probe_out)
        p_lay.addWidget(self.txt_probe_out, 1)

        split.addWidget(grp_probe)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 5)

    def set_language(self, language: str) -> None:
        self._language = language
        self._recalc_subnet()
        self._recalc_mac()

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        for w in (self.txt_cidr, self.txt_mac, self.txt_probe_host, self.txt_subnet_out, self.txt_mac_out, self.txt_probe_out):
            w.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")

    def prefill_target(self, host_or_ip: str = "", *, mac: str = "") -> None:
        if host_or_ip:
            self.txt_probe_host.setText(host_or_ip)
            try:
                calculate_ipv4_subnet(host_or_ip)
                self.txt_cidr.setText(host_or_ip)
            except ValueError:
                pass
        if mac:
            self.txt_mac.setText(mac)

    def _insert_net(self, kind: str, text: str) -> None:
        if text.strip() and self._on_insert is not None:
            self._on_insert(format_network_summary(kind, {"text": text}, language=self._language))

    def _recalc_subnet(self) -> None:
        raw = self.txt_cidr.text().strip()
        if not raw:
            self.txt_subnet_out.clear()
            return
        try:
            info = calculate_ipv4_subnet(raw)
            self.txt_subnet_out.setPlainText(format_subnet_text(info, language=self._language))
        except ValueError as exc:
            self.txt_subnet_out.setPlainText(str(exc))

    def _recalc_mac(self) -> None:
        raw = self.txt_mac.text().strip()
        if not raw:
            self.txt_mac_out.clear()
            return
        try:
            info = normalize_mac(raw)
            self.txt_mac_out.setPlainText(format_mac_text(info, language=self._language))
        except ValueError as exc:
            self.txt_mac_out.setPlainText(str(exc))

    def _set_probe_busy(self, busy: bool, message: str = "", color: str = "#7dd3fc") -> None:
        self.btn_dns_lookup.setEnabled(not busy)
        self.btn_port_check.setEnabled(not busy)
        self.btn_ping.setEnabled(not busy)
        self.btn_cancel_probe.setEnabled(busy)
        if message:
            self.lbl_probe_status.setText(message)
            self.lbl_probe_status.setStyleSheet(f"color: {color}; font-weight: 700;")

    def _dispatch_probe(self, kind: str, status_msg: str, fn: Callable[[], Any]) -> None:
        if self._closing:
            return
        self.cancel_probe()
        self._request_id += 1
        req_id = self._request_id
        self._last_probe_kind = kind
        self._set_probe_busy(True, status_msg, "#7dd3fc")
        worker = _NetworkProbeWorker(req_id, kind, fn, parent=self)
        worker.completed.connect(self._on_probe_completed)
        worker.failed.connect(self._on_probe_failed)
        worker.finished.connect(lambda w=worker: self._retire_probe_worker(w))
        self._probe_worker = worker
        worker.start()

    def run_dns_probe(self) -> None:
        host = self.txt_probe_host.text().strip()
        rtype = str(self.cmb_dns_type.currentText() or "A")
        sel = self.txt_dkim_selector.text().strip() or "selector1"
        svc = self._probe_service
        self._dispatch_probe(
            "dns",
            f"Running DNS {rtype} lookup for {host}...",
            lambda: svc.run_dns_lookup(host, rtype, dkim_selector=sel),
        )

    def run_port_probe(self) -> None:
        host = self.txt_probe_host.text().strip()
        port = self.spin_port.value()
        svc = self._probe_service
        self._dispatch_probe(
            "port",
            f"Checking TCP {host}:{port}...",
            lambda: svc.check_tcp_port(host, port),
        )

    def run_ping_probe(self) -> None:
        host = self.txt_probe_host.text().strip()
        svc = self._probe_service
        self._dispatch_probe(
            "ping",
            f"Pinging {host} (4 packets)...",
            lambda: svc.run_ping(host, count=4),
        )

    def _on_probe_completed(self, req_id: int, kind: str, result: Any) -> None:
        if self._closing or req_id != self._request_id:
            return
        if kind == "dns" and isinstance(result, DnsProbeResult):
            lines = [f"Query: {result.query_name} ({result.record_type})"]
            if result.error:
                lines.append(f"Error: {result.error}")
            if result.records:
                lines.append("\nRecords:")
                lines.extend(f"  {r}" for r in result.records)
            elif not result.error:
                lines.append("No matching records found.")
            if result.raw_output:
                lines.append("\nRaw Output:\n" + result.raw_output)
            self.txt_probe_out.setPlainText("\n".join(lines))
            ok = bool(result.records) and not result.error
            self._set_probe_busy(
                False,
                f"DNS {result.record_type}: {len(result.records)} record(s)" if not result.error else result.error,
                "#34d399" if ok else "#fbbf24",
            )
            return

        if kind == "port" and isinstance(result, TcpPortProbeResult):
            self.txt_probe_out.setPlainText(f"Target: {result.host}:{result.port}\nStatus: {result.detail}")
            self._set_probe_busy(
                False,
                f"TCP {result.host}:{result.port} — {result.detail}",
                "#34d399" if result.is_open else "#f87171",
            )
            return

        if kind == "ping" and isinstance(result, PingProbeResult):
            st = result.stats
            rtt = (
                f"min={st.min_ms}ms / avg={st.avg_ms}ms / max={st.max_ms}ms"
                if st.avg_ms is not None
                else "RTT unavailable"
            )
            summary = (
                f"Host: {result.host}\n"
                f"Sent={st.sent} Received={st.received} Lost={st.lost} ({st.loss_percent}% loss)\n"
                f"{rtt}\n\n{result.raw_output}"
            )
            self.txt_probe_out.setPlainText(summary)
            self._set_probe_busy(
                False,
                f"Ping {result.host}: {st.received}/{st.sent} replies ({st.loss_percent}% loss)",
                "#34d399" if result.reachable else "#f87171",
            )

    def _on_probe_failed(self, req_id: int, _kind: str, error_msg: str) -> None:
        if self._closing or req_id != self._request_id:
            return
        self.txt_probe_out.setPlainText(f"Error: {error_msg}")
        self._set_probe_busy(False, f"Probe error: {error_msg}", "#f87171")
        self._on_feedback(error_msg, "#f87171")

    def _retire_probe_worker(self, worker: QThread) -> None:
        if self._probe_worker is worker:
            self._probe_worker = None
        if not self._closing:
            worker.deleteLater()

    def cancel_probe(self) -> None:
        self._request_id += 1
        worker = self._probe_worker
        self._probe_worker = None
        if worker is not None:
            for sig in ("completed", "failed"):
                try:
                    getattr(worker, sig).disconnect()
                except (RuntimeError, TypeError):
                    pass
            worker.requestInterruption()
            if worker.isRunning():
                if not worker.wait(150):
                    worker.setParent(None)
                    _ORPHAN_PROBE_WORKERS.add(worker)
                    worker.finished.connect(
                        lambda w=worker: (_ORPHAN_PROBE_WORKERS.discard(w), w.deleteLater())
                    )
                    self._set_probe_busy(False, "Cancelled.", "#fbbf24")
                    return
            worker.deleteLater()
        self._set_probe_busy(False, "Idle — ready for read-only DNS / TCP / Ping probe.", "#94a3b8")

    def shutdown_workers(self) -> None:
        self._closing = True
        self.cancel_probe()


# ---------------------------------------------------------------------------
# Tab 5: Email Header Analyzer (100% offline)
# ---------------------------------------------------------------------------


class MailHeadersTabWidget(QWidget):
    """Offline Outlook/M365/Gmail email header forensic analyzer & hop timeline."""

    tab_key = "mail_headers"

    def __init__(
        self,
        *,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_send_to_network: Callable[[str], None],
        on_open_help: Callable[[str], None],
        on_feedback: Callable[[str, str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_send_to_network = on_send_to_network
        self._on_open_help = on_open_help
        self._on_feedback = on_feedback
        self._language = language
        self._last_report: Optional[MailHeaderReport] = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel("📧 Email Header & Mail-Flow Analyzer (100% Offline)", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)
        self.btn_paste = QPushButton("📋 Paste Clipboard", self)
        self.btn_paste.clicked.connect(self._on_paste)
        self.btn_analyze = QPushButton("🔍 Analyze Headers", self)
        self.btn_analyze.clicked.connect(self.analyze)
        self.btn_clear = QPushButton("🧹 Clear", self)
        self.btn_clear.clicked.connect(self._on_clear)
        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        for b in (self.btn_paste, self.btn_analyze, self.btn_clear, self.btn_help):
            top.addWidget(b)
        layout.addLayout(top)

        self.txt_raw_headers = QPlainTextEdit(self)
        self.txt_raw_headers.setPlaceholderText("Paste raw RFC-5322 email headers (Received, Authentication-Results, From, Return-Path, X-Forefront-Antispam-Report)...")
        self.txt_raw_headers.setStyleSheet("font-family: Consolas, monospace;")
        self.txt_raw_headers.setMaximumHeight(140)
        install_iridescent_scrollbars(self.txt_raw_headers)
        layout.addWidget(self.txt_raw_headers)

        verdict_row = QHBoxLayout()
        self.lbl_spf = self._make_pill("SPF: —")
        self.lbl_dkim = self._make_pill("DKIM: —")
        self.lbl_dmarc = self._make_pill("DMARC: —")
        self.lbl_arc = self._make_pill("ARC: —")
        self.lbl_compauth = self._make_pill("CompAuth: —")
        self.lbl_antispam = self._make_pill("SCL/BCL: —")
        for lbl in (self.lbl_spf, self.lbl_dkim, self.lbl_dmarc, self.lbl_arc, self.lbl_compauth, self.lbl_antispam):
            verdict_row.addWidget(lbl)
        verdict_row.addStretch()
        layout.addLayout(verdict_row)

        self.lbl_spoofing = _mark_static(QLabel("", self))
        self.lbl_spoofing.setWordWrap(True)
        self.lbl_spoofing.setVisible(False)
        layout.addWidget(self.lbl_spoofing)

        self.tbl_hops = QTableWidget(0, 6, self)
        self.tbl_hops.setHorizontalHeaderLabels(["#", "From", "By", "Protocol / TLS", "Timestamp (UTC)", "Delay Δ"])
        self.tbl_hops.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_hops.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_hops.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tbl_hops.horizontalHeader().setStretchLastSection(False)
        self.tbl_hops.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_hops.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_hops.setColumnWidth(0, 38)
        self.tbl_hops.setColumnWidth(3, 120)
        self.tbl_hops.setColumnWidth(4, 165)
        self.tbl_hops.setColumnWidth(5, 90)
        self.tbl_hops.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.tbl_hops)
        layout.addWidget(self.tbl_hops, 1)

        foot = QHBoxLayout()
        self.btn_copy_summary = QPushButton("📋 Copy Triage Summary", self)
        self.btn_copy_summary.clicked.connect(self._on_copy_summary)
        self.btn_insert_summary = QPushButton("📥 Insert Summary into Note", self)
        self.btn_insert_summary.setEnabled(self._on_insert is not None)
        self.btn_insert_summary.clicked.connect(self._on_insert_summary)
        self.btn_check_net = QPushButton("🌐 Check Sender / IP in Network Tab", self)
        self.btn_check_net.setEnabled(False)
        self.btn_check_net.clicked.connect(self._on_check_network)
        for b in (self.btn_copy_summary, self.btn_insert_summary, self.btn_check_net):
            foot.addWidget(b)
        foot.addStretch()
        layout.addLayout(foot)

    def _make_pill(self, text: str) -> QLabel:
        lbl = _mark_static(QLabel(text, self))
        lbl.setStyleSheet(
            "color: #94a3b8; background: rgba(15,23,42,0.55); "
            "border: 1px solid rgba(148,163,184,0.35); border-radius: 8px; "
            "padding: 3px 9px; font-weight: 700; font-size: 8.5pt;"
        )
        return lbl

    def _style_verdict_pill(self, lbl: QLabel, label: str, status: str) -> None:
        st = (status or "none").lower()
        if st in ("pass", "bestguesspass"):
            col = "#34d399"
        elif st in ("fail", "softfail", "hardfail", "permerror"):
            col = "#f87171"
        elif st in ("neutral", "none", "temperror"):
            col = "#fbbf24"
        else:
            col = "#94a3b8"
        lbl.setText(f"{label}: {st.upper()}")
        lbl.setStyleSheet(
            f"color: {col}; background: rgba(15,23,42,0.55); "
            f"border: 1px solid {col}; border-radius: 8px; "
            "padding: 3px 9px; font-weight: 700; font-size: 8.5pt;"
        )

    def set_language(self, language: str) -> None:
        self._language = language

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        self.txt_raw_headers.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")

    def analyze(self) -> None:
        raw = self.txt_raw_headers.toPlainText().strip()
        if not raw:
            self._on_feedback("Paste raw email headers first.", "#f59e0b")
            return
        try:
            rep = analyze_email_headers(raw)
        except ValueError as exc:
            self._on_feedback(str(exc), "#f87171")
            return
        self._last_report = rep

        mapping = (
            (self.lbl_spf, "SPF", "SPF"),
            (self.lbl_dkim, "DKIM", "DKIM"),
            (self.lbl_dmarc, "DMARC", "DMARC"),
            (self.lbl_arc, "ARC", "ARC"),
            (self.lbl_compauth, "CompAuth", "COMPAUTH"),
        )
        for lbl, label, key in mapping:
            v = rep.auth_verdicts.get(key)
            self._style_verdict_pill(lbl, label, v.status if v else "none")

        if rep.antispam_fields:
            scl = rep.antispam_fields.get("SCL", "—")
            bcl = rep.antispam_fields.get("BCL", "—")
            sfv = rep.antispam_fields.get("SFV", "—")
            cip = rep.antispam_fields.get("CIP", "")
            self.lbl_antispam.setText(f"SCL={scl} BCL={bcl} SFV={sfv}" + (f" CIP={cip}" if cip else ""))
        else:
            self.lbl_antispam.setText("SCL/BCL: —")

        if rep.spoofing_warnings:
            self.lbl_spoofing.setText("⚠️ Spoofing alert: " + " | ".join(rep.spoofing_warnings))
            self.lbl_spoofing.setStyleSheet(
                "color: #fbbf24; background: rgba(245,158,11,0.14); "
                "border: 1px solid #f59e0b; border-radius: 6px; padding: 4px 8px; font-weight: 700;"
            )
            self.lbl_spoofing.setVisible(True)
        else:
            self.lbl_spoofing.setVisible(False)

        self.tbl_hops.setRowCount(len(rep.hops))
        for row_idx, hop in enumerate(rep.hops):
            delay_txt = f"{hop.delay_seconds:+.1f}s" if hop.delay_seconds is not None else "—"
            vals = (str(hop.index), hop.from_host, hop.by_host, hop.protocol_tls, hop.timestamp_utc, delay_txt)
            bg: Optional[QColor] = None
            if hop.severity == "critical":
                bg = QColor(239, 68, 68, 68)
            elif hop.severity == "warn":
                bg = QColor(245, 158, 11, 58)
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                if bg is not None:
                    item.setBackground(bg)
                self.tbl_hops.setItem(row_idx, col_idx, item)

        self.btn_check_net.setEnabled(bool(rep.originating_ip or rep.sender_domain))
        self._on_feedback(f"✓ Analyzed {len(rep.hops)} Received hop(s).", "#34d399")

    def _on_paste(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            self.txt_raw_headers.setPlainText(cb.text())
            self.analyze()

    def _on_clear(self) -> None:
        self.txt_raw_headers.clear()
        self.tbl_hops.setRowCount(0)
        self.lbl_spoofing.setVisible(False)
        self._last_report = None
        self.btn_check_net.setEnabled(False)
        for lbl, name in (
            (self.lbl_spf, "SPF"),
            (self.lbl_dkim, "DKIM"),
            (self.lbl_dmarc, "DMARC"),
            (self.lbl_arc, "ARC"),
            (self.lbl_compauth, "CompAuth"),
        ):
            lbl.setText(f"{name}: —")
        self.lbl_antispam.setText("SCL/BCL: —")

    def _on_copy_summary(self) -> None:
        if self._last_report is not None:
            self._on_copy(format_mail_header_summary(self._last_report, language=self._language), "Mail Header Summary")

    def _on_insert_summary(self) -> None:
        if self._last_report is not None and self._on_insert is not None:
            self._on_insert(format_mail_header_summary(self._last_report, language=self._language))

    def _on_check_network(self) -> None:
        if self._last_report is None:
            return
        target = self._last_report.originating_ip or self._last_report.sender_domain
        if target:
            self._on_send_to_network(target)


# ---------------------------------------------------------------------------
# Tab 6: Offline Error & Event ID Lookup (+ Ollama Fallback)
# ---------------------------------------------------------------------------


class ErrorCatalogTabWidget(QWidget):
    """Searchable offline reference for AADSTS, HRESULT, SMTP NDR, Event ID, and HTTP codes."""

    tab_key = "error_codes"

    def __init__(
        self,
        *,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_ask_ollama: Callable[[str], None],
        on_open_help: Callable[[str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_ask_ollama = on_ask_ollama
        self._on_open_help = on_open_help
        self._language = language
        self._current_entry: Optional[ErrorCatalogEntry] = None
        self._ollama_available = False
        self._setup_ui()
        self._refresh_list()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel("📚 Offline Error Code & Windows Event ID Reference", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)
        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        top.addWidget(self.btn_help)
        layout.addLayout(top)

        filt = QHBoxLayout()
        self.txt_search = QLineEdit(self)
        self.txt_search.setPlaceholderText("Search code (AADSTS53003, 0x80070005, 5.2.2, 4625) or keyword (lockout, mfa, dmarc)...")
        self.txt_search.textChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.txt_search, 1)
        self.cmb_category = QComboBox(self)
        self.cmb_category.addItems(list(ERROR_CATALOG_CATEGORIES))
        self.cmb_category.currentTextChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.cmb_category)
        self.lbl_count = _mark_static(QLabel("", self))
        self.lbl_count.setStyleSheet("color: #34d399; font-weight: 700;")
        filt.addWidget(self.lbl_count)
        layout.addLayout(filt)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.list_results = QListWidget(split)
        self.list_results.currentItemChanged.connect(lambda *_: self._on_selection_changed())
        install_iridescent_scrollbars(self.list_results)
        split.addWidget(self.list_results)

        right = QWidget(split)
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)
        self.txt_detail = QPlainTextEdit(right)
        self.txt_detail.setReadOnly(True)
        self.txt_detail.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_detail)
        r_lay.addWidget(self.txt_detail, 1)

        btn_row = QHBoxLayout()
        self.btn_copy = QPushButton("📋 Copy", right)
        self.btn_copy.clicked.connect(lambda: self._on_copy(self.txt_detail.toPlainText(), self._current_entry.code if self._current_entry else "Error Note"))
        self.btn_insert = QPushButton("📥 Insert into Note", right)
        self.btn_insert.setEnabled(self._on_insert is not None)
        self.btn_insert.clicked.connect(self._on_insert_detail)
        self.btn_ask_ollama = QPushButton("✨ Ask Local Ollama", right)
        self.btn_ask_ollama.setEnabled(False)
        self.btn_ask_ollama.clicked.connect(self._on_ask_ollama_clicked)
        for b in (self.btn_copy, self.btn_insert, self.btn_ask_ollama):
            btn_row.addWidget(b)
        btn_row.addStretch()
        r_lay.addLayout(btn_row)

        self.grp_error_guide = QGroupBox("📖 When You'll See This & Real-World Example", right)
        eg_lay = QVBoxLayout(self.grp_error_guide)
        eg_lay.setContentsMargins(10, 8, 10, 8)
        self.txt_error_guide = QPlainTextEdit(self.grp_error_guide)
        self.txt_error_guide.setReadOnly(True)
        self.txt_error_guide.setStyleSheet("font-family: 'Segoe UI', sans-serif;")
        install_iridescent_scrollbars(self.txt_error_guide)
        eg_lay.addWidget(self.txt_error_guide)
        r_lay.addWidget(self.grp_error_guide, 1)

        split.addWidget(right)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 5)
        layout.addWidget(split, 1)

    def set_language(self, language: str) -> None:
        self._language = language
        if hasattr(self, "grp_error_guide"):
            is_fr = str(language or "en").strip().lower().startswith("fr")
            self.grp_error_guide.setTitle(
                "📖 Quand et où voir ce code & Exemple concret"
                if is_fr
                else "📖 When You'll See This & Real-World Example"
            )
        self._on_selection_changed()

    def set_ollama_available(self, available: bool) -> None:
        self._ollama_available = bool(available)
        self._sync_ollama_btn()

    def _sync_ollama_btn(self) -> None:
        code = self._current_entry.code if self._current_entry else self.txt_search.text().strip()
        self.btn_ask_ollama.setEnabled(self._ollama_available and bool(code))

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        self.txt_detail.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")
        if hasattr(self, "txt_error_guide"):
            self.txt_error_guide.setStyleSheet(f"font-family: 'Segoe UI', sans-serif; color: {t.text_primary};")

    def lookup_code(self, code: str) -> None:
        self.cmb_category.setCurrentIndex(0)
        self.txt_search.setText((code or "").strip())
        if self.list_results.count() > 0:
            self.list_results.setCurrentRow(0)

    def _refresh_list(self) -> None:
        matches = search_error_catalog(self.txt_search.text(), self.cmb_category.currentText())
        self.list_results.clear()
        for entry in matches:
            item = QListWidgetItem(f"{entry.code} — {entry.title}  [{entry.category}]")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.list_results.addItem(item)
        self.lbl_count.setText(f"{len(matches)} match(es)")
        if matches:
            self.list_results.setCurrentRow(0)
        else:
            self._current_entry = None
            self.txt_detail.setPlainText(
                f"No offline catalog entry found for '{self.txt_search.text().strip()}'.\n"
                "Click '✨ Ask Local Ollama' to analyze this code."
            )
            if hasattr(self, "txt_error_guide"):
                self.txt_error_guide.setPlainText(
                    "No offline guide available for this query. Click '✨ Ask Local Ollama' to get a context-aware explanation."
                )
            self._sync_ollama_btn()

    def _on_selection_changed(self) -> None:
        item = self.list_results.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(data, ErrorCatalogEntry):
            self._current_entry = data
            self.txt_detail.setPlainText(format_error_entry_note(data, language=self._language))
            if hasattr(self, "txt_error_guide"):
                self.txt_error_guide.setPlainText(
                    format_error_learning_guide(data, language=self._language)
                )
        self._sync_ollama_btn()

    def _on_insert_detail(self) -> None:
        text = self.txt_detail.toPlainText().strip()
        if text and self._on_insert is not None and self._current_entry is not None:
            self._on_insert(text)

    def _on_ask_ollama_clicked(self) -> None:
        code = self._current_entry.code if self._current_entry else self.txt_search.text().strip()
        if code:
            self._on_ask_ollama(code)


# ---------------------------------------------------------------------------
# Tab 7: Read-Only Command Library (+ Personal Custom Commands)
# ---------------------------------------------------------------------------


class CustomCommandEditorDialog(QDialog):
    """Compact cyber-styled modal to create or edit a personal read-only command template."""

    def __init__(
        self,
        existing: Optional[CommandTemplate] = None,
        *,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._existing_id = existing.id if existing else ""
        self._existing_example = existing.example if existing else ""
        self.setWindowTitle("✏️ Edit Custom Command" if existing else "➕ Add Custom Read-Only Command")
        self.setMinimumSize(560, 420)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        form = QFormLayout()
        self.txt_title = QLineEdit(existing.title if existing else "", self)
        self.txt_title.setPlaceholderText("e.g. Check User OneDrive Site Quota")
        form.addRow("Title:", self.txt_title)

        self.cmb_shell = QComboBox(self)
        self.cmb_shell.addItems(["PowerShell", "CMD", "KQL"])
        if existing:
            idx = self.cmb_shell.findText(existing.shell)
            if idx >= 0:
                self.cmb_shell.setCurrentIndex(idx)
        form.addRow("Shell:", self.cmb_shell)

        self.txt_desc = QLineEdit(existing.description if existing else "", self)
        self.txt_desc.setPlaceholderText("Short description of what this command checks")
        form.addRow("Description:", self.txt_desc)

        self.txt_when_to_use = QLineEdit(existing.when_to_use if existing else "", self)
        self.txt_when_to_use.setPlaceholderText("When to run this command & what red flags to check")
        form.addRow("When to Use:", self.txt_when_to_use)

        self.txt_template = QPlainTextEdit(existing.template if existing else "", self)
        self.txt_template.setPlaceholderText("Use placeholders: {UPN}, {GUID}, {IP}, {HOSTNAME}, {DOMAIN}")
        self.txt_template.setStyleSheet("font-family: Consolas, monospace;")
        form.addRow("Template:", self.txt_template)
        lay.addLayout(form, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton("Save Command", self)
        self.btn_save.clicked.connect(self._on_save)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_save)
        lay.addLayout(btns)

        install_cyber_popup_chrome(self, title=self.windowTitle(), resizable=True, show_min_max=False)
        apply_glow_to_buttons([self])
        apply_glow_to_inputs([self])

    def _on_save(self) -> None:
        if not self.txt_title.text().strip() or not self.txt_template.toPlainText().strip():
            QMessageBox.warning(self, "Missing Fields", "Title and command template are required.")
            return
        self.accept()

    def build_command(self) -> CommandTemplate:
        return CommandTemplate(
            id=self._existing_id or f"custom-{uuid.uuid4().hex[:8]}",
            title=self.txt_title.text().strip(),
            category="Custom",
            shell=self.cmb_shell.currentText(),
            template=self.txt_template.toPlainText().strip(),
            description=self.txt_desc.text().strip(),
            is_custom=True,
            when_to_use=self.txt_when_to_use.text().strip(),
            example=self._existing_example,
        )


class CommandLibraryTabWidget(QWidget):
    """Searchable read-only command library with live placeholders and persisted custom commands."""

    tab_key = "commands"

    def __init__(
        self,
        *,
        settings_service: Optional[Any] = None,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_open_help: Callable[[str], None],
        on_feedback: Callable[[str, str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._settings_service = settings_service
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_open_help = on_open_help
        self._on_feedback = on_feedback
        self._language = language
        self._custom_commands: list[CommandTemplate] = []
        self._current_cmd: Optional[CommandTemplate] = None
        self._user_edited_placeholders: set[str] = set()
        self._programmatic_fill = False
        self._load_custom_commands()
        self._setup_ui()
        self._refresh_list()

    def _load_custom_commands(self) -> None:
        if self._settings_service is not None and hasattr(self._settings_service, "get_quick_tools_custom_commands"):
            self._custom_commands = list(self._settings_service.get_quick_tools_custom_commands())
        else:
            self._custom_commands = []

    def _persist_custom_commands(self) -> None:
        if self._settings_service is not None and hasattr(self._settings_service, "save_quick_tools_custom_commands"):
            self._custom_commands = list(self._settings_service.save_quick_tools_custom_commands(self._custom_commands))

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel("💻 Instant Read-Only Command Library (Copy / Insert Only — Never Executed)", self)
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)
        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        top.addWidget(self.btn_help)
        layout.addLayout(top)

        # Live placeholder substitution bar
        ph_row = QHBoxLayout()
        self.txt_upn = self._make_ph_edit("UPN", "user@contoso.com", ph_row)
        self.txt_guid = self._make_ph_edit("GUID", "object-or-tenant-guid", ph_row)
        self.txt_ip = self._make_ph_edit("IP", "10.0.0.5", ph_row)
        self.txt_hostname = self._make_ph_edit("HOSTNAME", "SRV-01", ph_row)
        self.txt_domain = self._make_ph_edit("DOMAIN", "contoso.com", ph_row)
        layout.addLayout(ph_row)

        filt = QHBoxLayout()
        self.txt_search = QLineEdit(self)
        self.txt_search.setPlaceholderText("Search commands (mailbox, lockout, dmarc, 4625, kql)...")
        self.txt_search.textChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.txt_search, 1)
        self.cmb_category = QComboBox(self)
        self.cmb_category.addItems(list(COMMAND_CATEGORIES))
        self.cmb_category.currentTextChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.cmb_category)
        self.cmb_shell = QComboBox(self)
        self.cmb_shell.addItems(list(COMMAND_SHELLS))
        self.cmb_shell.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_shell.setMinimumWidth(96)
        if self.cmb_shell.view() is not None:
            self.cmb_shell.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.cmb_shell.currentTextChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.cmb_shell)
        self.lbl_count = _mark_static(QLabel("", self))
        self.lbl_count.setStyleSheet("color: #34d399; font-weight: 700;")
        filt.addWidget(self.lbl_count)
        layout.addLayout(filt)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.list_commands = QListWidget(split)
        self.list_commands.currentItemChanged.connect(lambda *_: self._on_selection_changed())
        install_iridescent_scrollbars(self.list_commands)
        split.addWidget(self.list_commands)

        right = QWidget(split)
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)
        self.lbl_cmd_meta = _mark_static(QLabel("", right))
        self.lbl_cmd_meta.setWordWrap(True)
        self.lbl_cmd_meta.setStyleSheet("color: #93c5fd; font-weight: 600;")
        r_lay.addWidget(self.lbl_cmd_meta)

        self.txt_cmd_rendered = QPlainTextEdit(right)
        self.txt_cmd_rendered.setReadOnly(True)
        self.txt_cmd_rendered.setStyleSheet("font-family: Consolas, monospace;")
        install_iridescent_scrollbars(self.txt_cmd_rendered)
        r_lay.addWidget(self.txt_cmd_rendered, 1)

        btn_row = QHBoxLayout()
        self.btn_copy_cmd = QPushButton("📋 Copy Command", right)
        self.btn_copy_cmd.clicked.connect(lambda: self._on_copy(self.txt_cmd_rendered.toPlainText(), self._current_cmd.title if self._current_cmd else "Command"))
        self.btn_insert_cmd = QPushButton("📥 Insert into Note", right)
        self.btn_insert_cmd.setEnabled(self._on_insert is not None)
        self.btn_insert_cmd.clicked.connect(self._on_insert_cmd)
        self.btn_add_custom = QPushButton("➕ Add Custom", right)
        self.btn_add_custom.clicked.connect(self.add_custom_command)
        self.btn_edit_custom = QPushButton("✏️ Edit Custom", right)
        self.btn_edit_custom.setEnabled(False)
        self.btn_edit_custom.clicked.connect(self.edit_custom_command)
        self.btn_del_custom = QPushButton("🗑️ Delete Custom", right)
        self.btn_del_custom.setEnabled(False)
        self.btn_del_custom.clicked.connect(self.delete_custom_command)
        for b in (self.btn_copy_cmd, self.btn_insert_cmd, self.btn_add_custom, self.btn_edit_custom, self.btn_del_custom):
            btn_row.addWidget(b)
        btn_row.addStretch()
        r_lay.addLayout(btn_row)

        self.grp_cmd_guide = QGroupBox("📖 When to Use & Real-World Example", right)
        cg_lay = QVBoxLayout(self.grp_cmd_guide)
        cg_lay.setContentsMargins(10, 8, 10, 8)
        self.txt_cmd_guide = QPlainTextEdit(self.grp_cmd_guide)
        self.txt_cmd_guide.setReadOnly(True)
        self.txt_cmd_guide.setStyleSheet("font-family: 'Segoe UI', sans-serif;")
        install_iridescent_scrollbars(self.txt_cmd_guide)
        cg_lay.addWidget(self.txt_cmd_guide)
        r_lay.addWidget(self.grp_cmd_guide, 1)

        split.addWidget(right)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 5)
        layout.addWidget(split, 1)

    def _make_ph_edit(self, key: str, placeholder: str, row: QHBoxLayout) -> QLineEdit:
        row.addWidget(QLabel(f"{{{key}}}:", self))
        le = QLineEdit(self)
        le.setPlaceholderText(placeholder)
        le.setStyleSheet("font-family: Consolas, monospace;")

        def _on_changed(_txt: str, k: str = key) -> None:
            if not self._programmatic_fill:
                self._user_edited_placeholders.add(k)
            self._render_current()

        le.textChanged.connect(_on_changed)
        row.addWidget(le, 1)
        return le

    def set_language(self, language: str) -> None:
        self._language = language
        if hasattr(self, "grp_cmd_guide"):
            is_fr = str(language or "en").strip().lower().startswith("fr")
            self.grp_cmd_guide.setTitle(
                "📖 Quand utiliser cette commande & Exemple concret"
                if is_fr
                else "📖 When to Use & Real-World Example"
            )
        self._render_current()

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        for w in (self.txt_upn, self.txt_guid, self.txt_ip, self.txt_hostname, self.txt_domain, self.txt_cmd_rendered):
            w.setStyleSheet(f"font-family: Consolas, monospace; color: {t.text_primary};")
        if hasattr(self, "txt_cmd_guide"):
            self.txt_cmd_guide.setStyleSheet(f"font-family: 'Segoe UI', sans-serif; color: {t.text_primary};")

    def set_placeholders(
        self,
        *,
        upn: str = "",
        guid: str = "",
        ip: str = "",
        hostname: str = "",
        domain: str = "",
        force: bool = False,
    ) -> None:
        mapping = (
            ("UPN", self.txt_upn, upn),
            ("GUID", self.txt_guid, guid),
            ("IP", self.txt_ip, ip),
            ("HOSTNAME", self.txt_hostname, hostname),
            ("DOMAIN", self.txt_domain, domain),
        )
        self._programmatic_fill = True
        try:
            for key, edit, val in mapping:
                if val and (force or key not in self._user_edited_placeholders):
                    edit.setText(val)
        finally:
            self._programmatic_fill = False
        self._render_current()

    def _placeholder_values(self) -> dict[str, str]:
        return {
            "UPN": self.txt_upn.text().strip(),
            "GUID": self.txt_guid.text().strip(),
            "IP": self.txt_ip.text().strip(),
            "HOSTNAME": self.txt_hostname.text().strip(),
            "DOMAIN": self.txt_domain.text().strip(),
        }

    def _all_commands(self) -> list[CommandTemplate]:
        return [*self._custom_commands, *BUILTIN_READONLY_COMMANDS]

    def _refresh_list(self, select_id: str = "") -> None:
        filtered = filter_commands(
            self._all_commands(),
            query=self.txt_search.text(),
            category=self.cmb_category.currentText(),
            shell=self.cmb_shell.currentText(),
        )
        self.list_commands.clear()
        restore_row = 0
        for idx, cmd in enumerate(filtered):
            star = "★ " if cmd.is_custom else ""
            item = QListWidgetItem(f"{star}[{cmd.shell}] {cmd.title}  ({cmd.category})")
            item.setData(Qt.ItemDataRole.UserRole, cmd)
            self.list_commands.addItem(item)
            if select_id and cmd.id == select_id:
                restore_row = idx
        self.lbl_count.setText(f"{len(filtered)} cmd(s)")
        if filtered:
            self.list_commands.setCurrentRow(restore_row)
        else:
            self._current_cmd = None
            self.lbl_cmd_meta.setText("No commands match the current filter.")
            self.txt_cmd_rendered.clear()
            if hasattr(self, "txt_cmd_guide"):
                self.txt_cmd_guide.clear()
            self.btn_edit_custom.setEnabled(False)
            self.btn_del_custom.setEnabled(False)

    def _on_selection_changed(self) -> None:
        item = self.list_commands.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(data, CommandTemplate):
            self._current_cmd = data
            self.btn_edit_custom.setEnabled(data.is_custom)
            self.btn_del_custom.setEnabled(data.is_custom)
            self._render_current()
        else:
            self._current_cmd = None
            self.btn_edit_custom.setEnabled(False)
            self.btn_del_custom.setEnabled(False)

    def _render_current(self) -> None:
        cmd = self._current_cmd
        if cmd is None:
            return
        self.lbl_cmd_meta.setText(f"{cmd.title} — {cmd.description}" if cmd.description else cmd.title)
        rendered = render_command_template(cmd.template, self._placeholder_values())
        self.txt_cmd_rendered.setPlainText(rendered)
        if hasattr(self, "txt_cmd_guide"):
            self.txt_cmd_guide.setPlainText(
                format_command_learning_guide(cmd, language=self._language)
            )

    def _on_insert_cmd(self) -> None:
        if self._current_cmd is None or self._on_insert is None:
            return
        rendered = self.txt_cmd_rendered.toPlainText().strip()
        if rendered:
            self._on_insert(format_command_insert(self._current_cmd, rendered, language=self._language))

    def add_custom_command(self) -> None:
        dlg = CustomCommandEditorDialog(parent=self)
        if dlg.exec():
            new_cmd = dlg.build_command()
            self._custom_commands.insert(0, new_cmd)
            self._persist_custom_commands()
            self._refresh_list(select_id=new_cmd.id)
            self._on_feedback(f"✓ Saved custom command '{new_cmd.title}'.", "#34d399")

    def edit_custom_command(self) -> None:
        if self._current_cmd is None or not self._current_cmd.is_custom:
            return
        dlg = CustomCommandEditorDialog(self._current_cmd, parent=self)
        if dlg.exec():
            updated = dlg.build_command()
            self._custom_commands = [
                updated if c.id == updated.id else c for c in self._custom_commands
            ]
            self._persist_custom_commands()
            self._refresh_list(select_id=updated.id)
            self._on_feedback(f"✓ Updated custom command '{updated.title}'.", "#34d399")

    def delete_custom_command(self) -> None:
        if self._current_cmd is None or not self._current_cmd.is_custom:
            return
        removed_title = self._current_cmd.title
        removed_id = self._current_cmd.id
        self._custom_commands = [c for c in self._custom_commands if c.id != removed_id]
        self._persist_custom_commands()
        self._refresh_list()
        self._on_feedback(f"Deleted custom command '{removed_title}'.", "#fbbf24")


# ---------------------------------------------------------------------------
# Tab 8: 📚Dictionary (Audited Technical Terms & Abbreviations)
# ---------------------------------------------------------------------------


class DictionaryTabWidget(QWidget):
    """Searchable in-depth technical terms & abbreviations dictionary audited across all Quick-Tools."""

    tab_key = "dictionary"

    def __init__(
        self,
        *,
        on_copy: Callable[[str, str], None],
        on_insert: Optional[Callable[[str], None]],
        on_open_help: Callable[[str], None],
        language: str = "en",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy = on_copy
        self._on_insert = on_insert
        self._on_open_help = on_open_help
        self._language = language
        self._current_entry: Optional[DictionaryEntry] = None
        self._related_buttons: list[QPushButton] = []
        self._setup_ui()
        self._refresh_list()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_title = QLabel(
            "📚 Technical Terms & Abbreviations Dictionary — Audited Across All Quick-Tools",
            self,
        )
        self.lbl_title.setStyleSheet("font-weight: 700; color: #7dd3fc;")
        top.addWidget(self.lbl_title, 1)
        self.btn_help = _make_help_btn(self, self.tab_key, self._on_open_help)
        top.addWidget(self.btn_help)
        layout.addLayout(top)

        filt = QHBoxLayout()
        self.txt_search = QLineEdit(self)
        self.txt_search.setPlaceholderText(
            "Search any term or abbreviation (SPF, CIDR, PRT, Kerberos, FILETIME, 4625, SCL, OUI, LAA)..."
        )
        self.txt_search.textChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.txt_search, 1)

        self.cmb_category = QComboBox(self)
        self.cmb_category.addItems(list(DICTIONARY_CATEGORIES))
        self.cmb_category.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cmb_category.setMinimumWidth(160)
        if self.cmb_category.view() is not None:
            self.cmb_category.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.cmb_category.currentTextChanged.connect(lambda _: self._refresh_list())
        filt.addWidget(self.cmb_category)

        self.lbl_count = _mark_static(QLabel("", self))
        self.lbl_count.setStyleSheet("color: #34d399; font-weight: 700;")
        filt.addWidget(self.lbl_count)
        layout.addLayout(filt)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        self.list_terms = QListWidget(split)
        self.list_terms.currentItemChanged.connect(lambda *_: self._on_selection_changed())
        install_iridescent_scrollbars(self.list_terms)
        split.addWidget(self.list_terms)

        right = QWidget(split)
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)
        r_lay.setSpacing(6)

        self.lbl_term_header = _mark_static(QLabel("", right))
        self.lbl_term_header.setWordWrap(True)
        self.lbl_term_header.setStyleSheet("font-size: 11pt; font-weight: 800; color: #67e8f9;")
        r_lay.addWidget(self.lbl_term_header)

        self.lbl_where_seen = _mark_static(QLabel("", right))
        self.lbl_where_seen.setWordWrap(True)
        self.lbl_where_seen.setStyleSheet("font-size: 8.8pt; color: #93c5fd; font-weight: 600;")
        r_lay.addWidget(self.lbl_where_seen)

        self.grp_explanation = QGroupBox("📖 In-Depth Explanation & How It Works", right)
        ex_lay = QVBoxLayout(self.grp_explanation)
        ex_lay.setContentsMargins(10, 8, 10, 8)
        self.txt_explanation = QPlainTextEdit(self.grp_explanation)
        self.txt_explanation.setReadOnly(True)
        self.txt_explanation.setStyleSheet("font-family: 'Segoe UI', sans-serif;")
        install_iridescent_scrollbars(self.txt_explanation)
        ex_lay.addWidget(self.txt_explanation)
        r_lay.addWidget(self.grp_explanation, 3)

        self.grp_example = QGroupBox("💡 Explained Real-World Example", right)
        eg_lay = QVBoxLayout(self.grp_example)
        eg_lay.setContentsMargins(10, 8, 10, 8)
        self.txt_example = QPlainTextEdit(self.grp_example)
        self.txt_example.setReadOnly(True)
        self.txt_example.setStyleSheet("font-family: Consolas, 'Segoe UI', monospace;")
        install_iridescent_scrollbars(self.txt_example)
        eg_lay.addWidget(self.txt_example)
        r_lay.addWidget(self.grp_example, 2)

        self.related_container = QWidget(right)
        self.related_layout = QHBoxLayout(self.related_container)
        self.related_layout.setContentsMargins(0, 0, 0, 0)
        self.related_layout.setSpacing(6)
        self.lbl_related = _mark_static(QLabel("Related:", self.related_container))
        self.lbl_related.setStyleSheet("color: #94a3b8; font-weight: 700;")
        self.related_layout.addWidget(self.lbl_related)
        self.related_layout.addStretch()
        r_lay.addWidget(self.related_container)

        btn_row = QHBoxLayout()
        self.btn_copy = QPushButton("📋 Copy Definition", right)
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        self.btn_insert = QPushButton("📥 Insert into Note", right)
        self.btn_insert.setEnabled(self._on_insert is not None)
        self.btn_insert.clicked.connect(self._on_insert_clicked)
        btn_row.addWidget(self.btn_copy)
        btn_row.addWidget(self.btn_insert)
        btn_row.addStretch()
        r_lay.addLayout(btn_row)

        split.addWidget(right)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 6)
        layout.addWidget(split, 1)

    def set_language(self, language: str) -> None:
        self._language = language
        is_fr = str(language or "en").strip().lower().startswith("fr")
        self.grp_explanation.setTitle(
            "📖 Explication détaillée & Fonctionnement"
            if is_fr
            else "📖 In-Depth Explanation & How It Works"
        )
        self.grp_example.setTitle(
            "💡 Exemple concret expliqué"
            if is_fr
            else "💡 Explained Real-World Example"
        )
        self.lbl_related.setText("Liés :" if is_fr else "Related:")
        self._on_selection_changed()

    def apply_theme(self, theme_mode: str) -> None:
        from src.core.theme_tokens import get_theme_tokens

        t = get_theme_tokens("light" if str(theme_mode).lower() == "light" else "dark")
        self.lbl_title.setStyleSheet(f"font-weight: 700; color: {t.text_heading};")
        self.lbl_term_header.setStyleSheet(f"font-size: 11pt; font-weight: 800; color: {t.text_accent};")
        self.lbl_where_seen.setStyleSheet(f"font-size: 8.8pt; color: {t.text_heading}; font-weight: 600;")
        self.txt_explanation.setStyleSheet(f"font-family: 'Segoe UI', sans-serif; color: {t.text_primary};")
        self.txt_example.setStyleSheet(f"font-family: Consolas, 'Segoe UI', monospace; color: {t.text_primary};")

    def lookup_term(self, term: str) -> None:
        """Jump straight to *term* (clearing category filter so cross-links always resolve)."""
        target = get_dictionary_entry(term)
        self.cmb_category.blockSignals(True)
        self.cmb_category.setCurrentIndex(0)
        self.cmb_category.blockSignals(False)
        self.txt_search.blockSignals(True)
        self.txt_search.setText(target.term if target is not None else (term or "").strip())
        self.txt_search.blockSignals(False)
        self._refresh_list(select_term=target.term if target is not None else "")

    def _refresh_list(self, select_term: str = "") -> None:
        matches = search_dictionary(self.txt_search.text(), self.cmb_category.currentText())
        self.list_terms.clear()
        restore_row = 0
        for idx, entry in enumerate(matches):
            item = QListWidgetItem(f"{entry.term} — {entry.full_name}  [{entry.category}]")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.list_terms.addItem(item)
            if select_term and entry.term.lower() == select_term.lower():
                restore_row = idx
        self.lbl_count.setText(f"{len(matches)} term(s)")
        if matches:
            self.list_terms.setCurrentRow(restore_row)
        else:
            self._current_entry = None
            self.lbl_term_header.setText("No matching term found")
            self.lbl_where_seen.setText("")
            self.txt_explanation.setPlainText(
                f"No dictionary entry matched '{self.txt_search.text().strip()}'. "
                "Try a broader keyword (e.g. DNS, token, lockout, mailbox, TLS, or KQL)."
            )
            self.txt_example.clear()
            self._rebuild_related_buttons(())

    def _rebuild_related_buttons(self, related_terms: tuple[str, ...]) -> None:
        for btn in self._related_buttons:
            self.related_layout.removeWidget(btn)
            btn.hide()
            btn.setParent(None)
            btn.deleteLater()
        self._related_buttons.clear()

        if not related_terms:
            self.related_container.setVisible(False)
            return

        # Insert before trailing stretch item
        insert_pos = 1
        for rel in related_terms:
            btn = QPushButton(rel, self.related_container)
            btn.setFixedHeight(26)
            btn.setToolTip(f"Jump to dictionary entry for '{rel}'")
            btn.clicked.connect(lambda _c=False, t=rel: self.lookup_term(t))
            self.related_layout.insertWidget(insert_pos, btn)
            self._related_buttons.append(btn)
            insert_pos += 1
        self.related_container.setVisible(True)

    def _on_selection_changed(self) -> None:
        item = self.list_terms.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(data, DictionaryEntry):
            self._current_entry = data
            is_fr = str(self._language or "en").strip().lower().startswith("fr")
            self.lbl_term_header.setText(f"{data.term} — {data.full_name}")
            where_prefix = "Où dans Quick-Tools : " if is_fr else "Where seen: "
            self.lbl_where_seen.setText(f"{where_prefix}{data.where_in_tool}")
            self.txt_explanation.setPlainText(
                format_dictionary_explanation(data, language=self._language)
            )
            self.txt_example.setPlainText(
                format_dictionary_example(data, language=self._language)
            )
            self._rebuild_related_buttons(data.related_terms)

    def _on_copy_clicked(self) -> None:
        if self._current_entry is not None:
            self._on_copy(
                format_dictionary_note(self._current_entry, language=self._language),
                self._current_entry.term,
            )

    def _on_insert_clicked(self) -> None:
        if self._current_entry is not None and self._on_insert is not None:
            self._on_insert(
                format_dictionary_note(self._current_entry, language=self._language)
            )
