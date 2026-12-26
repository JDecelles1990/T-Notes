"""Capture 7 showcase screenshots of T-Notes into docs/screenshots/ using an isolated synthetic sandbox.

Usage:
    .venv\\Scripts\\python.exe scripts\\capture_screenshots.py

Guardrails:
- Redirects TNOTES_DB_PATH, APPDATA, and LOCALAPPDATA to a fresh TemporaryDirectory BEFORE
  importing any src.* module so live user databases and GuideIT Master files are never touched.
- Seeds purely fictional MSP data exclusively through src/services/ (zero raw sqlite3 imports).
- Runs M365 PowerShell Launcher strictly in Offline Synthetic mode (never live tenant auth).
- Uses real desktop Qt rendering (never sets QT_QPA_PLATFORM=offscreen).
- Installs a 30s QTimer failsafe and disables global F8 hotkey / tray / idle lock polling.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

# Remove offscreen override so real desktop Cyber Neon Aurora rendering is captured.
os.environ.pop("QT_QPA_PLATFORM", None)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# ---------------------------------------------------------------------------
# 1. Isolate sandbox directories BEFORE importing any src.* module.
# ---------------------------------------------------------------------------
_TEMP_DIR = tempfile.TemporaryDirectory(prefix="tnotes_screenshots_")
_TEMP_ROOT = Path(_TEMP_DIR.name).resolve()
_TEMP_APPDATA = _TEMP_ROOT / "appdata"
_TEMP_LOCALAPPDATA = _TEMP_ROOT / "localappdata"
_TEMP_DB_PATH = _TEMP_ROOT / "techpad.db"
_TEMP_APPDATA.mkdir(parents=True, exist_ok=True)
_TEMP_LOCALAPPDATA.mkdir(parents=True, exist_ok=True)

os.environ["TNOTES_DB_PATH"] = str(_TEMP_DB_PATH)
os.environ["APPDATA"] = str(_TEMP_APPDATA)
os.environ["LOCALAPPDATA"] = str(_TEMP_LOCALAPPDATA)

# ---------------------------------------------------------------------------
# 2. Import Qt + Pillow + T-Notes layers after sandbox redirection.
# ---------------------------------------------------------------------------
from PIL import Image, ImageStat
from PySide6.QtCore import QEventLoop, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from src.config import DEFAULT_DB_PATH, DEFAULT_QSS_PATH
from src.core.constants import APP_NAME, LOG_BADGES
from src.core.contacts_model import (
    ROLE_MAIN_CONTACT,
    ROLE_SUPERVISOR_PERMS,
    ROLE_SUPERVISOR_TECH,
    ROLE_TICKET_CREATOR,
    ROLE_VIP,
    CompanyContact,
)
from src.core.notepadpp_features_config import NotepadPPFeaturesConfig
from src.core.spellcheck_engine import SpellCheckConfig
from src.core.table_clipboard import ParsedTable, render_tnotes_table_html
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services import guideit_bridge_service as _guideit_mod
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.settings_service import SettingsService
from src.services.stopwatch_service import StopwatchService
from src.ui.components import panel_transition as _panel_transition
from src.ui.components.editor import TechPadEditor
from src.ui.components.system_tray import TechPadSystemTray, get_or_create_app_icon
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog
from src.ui.dialogs.image_editor_items import AnnotationItem
from src.ui.dialogs.resize_image_dialog import ResizeImageDialog
from src.ui.main_window import TechPadMainWindow

# Strict safety check: confirm DEFAULT_DB_PATH resolved inside our temp directory.
if _TEMP_ROOT not in DEFAULT_DB_PATH.resolve().parents:
    raise RuntimeError(f"Sandbox DB redirection failed: {DEFAULT_DB_PATH}")

# Strict GuideIT decoupling: rely exclusively on bundled taxonomy_seed.json.
_guideit_mod._default_exe_candidates = lambda: []
_guideit_mod._default_taxonomy_candidates = lambda: []

# Disable slide/fade transitions for deterministic, crisp captures.
_panel_transition.TRANSITIONS_ENABLED = False

# Disable global Win32 F8 hotkey, tray icon display, and idle/lock auto-pause polling.
from src.core.global_hotkey import GlobalHotkeyManager

GlobalHotkeyManager.register = lambda self: True  # type: ignore[method-assign]
GlobalHotkeyManager.unregister = lambda self: None  # type: ignore[method-assign]
TechPadSystemTray.show = lambda self: None  # type: ignore[method-assign]
StopwatchService.should_auto_pause = staticmethod(lambda _thr=300: False)  # type: ignore[method-assign]

SCREENSHOTS_DIR = REPO_ROOT / "docs" / "screenshots"

# Fictional Alpine / Contoso identifiers (never real client records).
ALPINE_TENANT_ID = "20000000-0000-4000-8000-000000000001"
CONTOSO_TENANT_ID = "20000000-0000-4000-8000-000000000002"
SYNTHETIC_CLIENT_OID = "40000000-0000-4000-8000-000000000001"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def wait_ms(ms: int = 550) -> None:
    """Pump Qt events cleanly for `ms` milliseconds so layouts and painters settle."""
    QApplication.processEvents()
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    QApplication.processEvents()


def clamp_and_size(widget: QWidget, width: int = 1280, height: int = 720) -> None:
    """Size a widget to width x height clamped inside the primary screen's availableGeometry."""
    screen = QGuiApplication.primaryScreen()
    avail = screen.availableGeometry() if screen is not None else QRect(0, 0, width, height)
    w = min(width, avail.width())
    h = min(height, avail.height())
    x = avail.x() + max(0, (avail.width() - w) // 2)
    y = avail.y() + max(0, (avail.height() - h) // 2)
    if widget.windowState() & Qt.WindowMaximized:
        widget.setWindowState(Qt.WindowNoState)
    widget.setGeometry(x, y, w, h)
    widget.resize(w, h)


def _is_pixmap_blank(pixmap) -> bool:
    """Return True if a QPixmap is null or visually uniform / blank."""
    if pixmap is None or pixmap.isNull() or pixmap.width() < 20 or pixmap.height() < 20:
        return True
    img = pixmap.toImage().convertToFormat(QImage.Format_RGB32)
    # Sample a fast grid of pixels to detect solid fills without heavy cost.
    samples = set()
    step_x = max(1, img.width() // 24)
    step_y = max(1, img.height() // 24)
    for y in range(0, img.height(), step_y):
        for x in range(0, img.width(), step_x):
            samples.add(img.pixel(x, y))
            if len(samples) > 8:
                return False
    return True


def validate_png(path: Path) -> tuple[int, int, float, float]:
    """Assert PNG exists, size > 10 KB, and non-zero pixel variance. Returns (w, h, kb, max_var)."""
    if not path.is_file():
        raise RuntimeError(f"Screenshot missing: {path}")
    size_bytes = path.stat().st_size
    if size_bytes <= 10_240:
        raise RuntimeError(f"Screenshot too small ({size_bytes} bytes <= 10 KB): {path}")
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        stat = ImageStat.Stat(rgb)
        max_var = max(stat.var)
    if max_var <= 10.0:
        raise RuntimeError(f"Screenshot appears blank/solid (max variance={max_var:.2f}): {path}")
    kb = size_bytes / 1024.0
    print(f"  [OK] {path.name:<26} {w}x{h}  {kb:6.1f} KB  var={max_var:7.1f}")
    return w, h, kb, max_var


def capture_widget(widget: QWidget, filename: str) -> Path:
    """Capture a visible widget to docs/screenshots/<filename> with grabWindow fallback."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SCREENSHOTS_DIR / filename

    widget.raise_()
    widget.activateWindow()
    widget.repaint()
    wait_ms(550)

    pixmap = widget.grab()
    if _is_pixmap_blank(pixmap):
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            pixmap = screen.grabWindow(int(widget.winId()))

    if pixmap.isNull():
        raise RuntimeError(f"Failed to grab pixmap for {filename}")

    if not pixmap.save(str(out_path), "PNG"):
        raise RuntimeError(f"Failed to save PNG: {out_path}")

    # Double-check saved image; if frameless alpha chrome produced low variance, retry via grabWindow.
    try:
        validate_png(out_path)
    except RuntimeError:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            raise
        fallback = screen.grabWindow(int(widget.winId()))
        if fallback.isNull() or not fallback.save(str(out_path), "PNG"):
            raise
        validate_png(out_path)
    return out_path


def focus_ticket(window: TechPadMainWindow, scratchpad_id: int) -> None:
    """Select and load a ticket tab in MainWindow without assuming a private helper name."""
    ed, tw, idx = window._find_editor_by_id(scratchpad_id)
    if ed is not None and tw is not None and idx >= 0:
        tw.setCurrentIndex(idx)
        window.ensure_editor_loaded(ed)
        ed.setFocus()


def pause_all_stopwatches(window: TechPadMainWindow, detached=None) -> None:
    """Freeze stopwatch timers so timestamps stay crisp and deterministic."""
    if hasattr(window, "toolbar") and hasattr(window.toolbar, "stopwatch"):
        window.toolbar.stopwatch.pause_timer()
    if detached is not None and hasattr(detached, "toolbar") and hasattr(detached.toolbar, "stopwatch"):
        detached.toolbar.stopwatch.pause_timer()


# ---------------------------------------------------------------------------
# HTML Builders (native T-Notes styling)
# ---------------------------------------------------------------------------
def _badge_html(key: str) -> str:
    info = LOG_BADGES[key]
    return (
        f'<span style="background-color: {info["bg_color"]}; color: {info["text_color"]}; '
        f'border: 1px solid {info["border_color"]}; border-radius: 4px; '
        f'padding: 1px 6px; font-weight: 700; font-size: 11px;">{info["label"]}</span>'
    )


def _cli_block_html(lines: list[str]) -> str:
    body = "<br>".join(
        line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") for line in lines
    )
    return (
        f'<div style="background-color: {TechPadEditor.CLI_CODE_BG_HEX}; '
        'border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px; '
        'font-family: Consolas, monospace; color: #9cdcfe;">'
        f"<code>{body}</code></div>"
    )


def _checklist_line(text: str, *, checked: bool = False) -> str:
    box = TechPadEditor.CHECKBOX_CHECKED_HTML if checked else TechPadEditor.CHECKBOX_UNCHECKED_HTML
    if checked:
        return f'<p>{box}<span style="text-decoration: line-through; color: #94a3b8;">{text}</span></p>'
    return f"<p>{box}{text}</p>"


def _rich_table_html(headers: list[str], rows: list[list[str]]) -> str:
    all_rows = [headers] + rows
    table = ParsedTable(rows=all_rows, html_rows=all_rows, has_header=True, col_count=len(headers))
    return render_tnotes_table_html(table)


# ---------------------------------------------------------------------------
# Synthetic 960x540 Diagnostic Image Generator
# ---------------------------------------------------------------------------
def build_synthetic_diagnostic_qimage() -> QImage:
    """Create a crisp 960x540 dark-themed mock MSP diagnostic card for Cyber Neon Studio."""
    w, h = 960, 540
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor("#0a1020"))

    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)

    # Background gradient
    bg = QLinearGradient(0, 0, w, h)
    bg.setColorAt(0.0, QColor("#0b1224"))
    bg.setColorAt(0.5, QColor("#0f172e"))
    bg.setColorAt(1.0, QColor("#11152c"))
    p.fillRect(0, 0, w, h, bg)

    # Header bar
    hdr = QRectF(28, 24, w - 56, 66)
    p.setBrush(QColor("#131d36"))
    p.setPen(QPen(QColor("#38bdf8"), 1.5))
    p.drawRoundedRect(hdr, 10, 10)

    p.setFont(QFont("Segoe UI", 16, QFont.Bold))
    p.setPen(QColor("#e2e8f0"))
    p.drawText(QRectF(48, 34, 620, 28), Qt.AlignLeft | Qt.AlignVCenter, "Entra ID Sign-In & Outlook Autodiscover Diagnostics")

    p.setFont(QFont("Consolas", 10))
    p.setPen(QColor("#7dd3fc"))
    p.drawText(
        QRectF(48, 62, 680, 22),
        Qt.AlignLeft | Qt.AlignVCenter,
        "Tenant: Alpine Ski House  |  Host: ASH-LT-042  |  IP: 192.0.2.24  |  Ticket: INC-4092",
    )

    # Status pills inside header
    pills = [
        (724, 42, 68, "PASS", "#1b4d24", "#4ade80", "#22c55e"),
        (800, 42, 68, "WARN", "#543810", "#facc15", "#eab308"),
        (876, 42, 56, "INFO", "#1e3a5f", "#60a5fa", "#3b82f6"),
    ]
    p.setFont(QFont("Segoe UI", 9, QFont.Bold))
    for px, py, pw, lbl, bg_c, fg_c, bd_c in pills:
        p.setBrush(QColor(bg_c))
        p.setPen(QPen(QColor(bd_c), 1.2))
        p.drawRoundedRect(QRectF(px, py, pw, 26), 6, 6)
        p.setPen(QColor(fg_c))
        p.drawText(QRectF(px, py, pw, 26), Qt.AlignCenter, lbl)

    # Warning Alert Panel (target for Rectangle + Arrow annotations)
    alert = QRectF(28, 112, 560, 128)
    p.setBrush(QColor("#1e1b2e"))
    p.setPen(QPen(QColor("#f59e0b"), 1.5))
    p.drawRoundedRect(alert, 10, 10)
    p.setFont(QFont("Segoe UI", 12, QFont.Bold))
    p.setPen(QColor("#fbbf24"))
    p.drawText(QRectF(46, 126, 520, 26), Qt.AlignLeft | Qt.AlignVCenter, "⚠  Authentication Loop Detected — AADSTS50076")
    p.setFont(QFont("Consolas", 10))
    p.setPen(QColor("#e2e8f0"))
    p.drawText(QRectF(46, 158, 520, 22), Qt.AlignLeft, "User UPN      : client@alpine.example")
    p.drawText(QRectF(46, 180, 520, 22), Qt.AlignLeft, "ConditionalCA : CA-014 (Exec MFA Enforcement)")
    p.drawText(QRectF(46, 202, 520, 22), Qt.AlignLeft, "Broker State  : Stale WAM PRT cached (age: 42d)")

    # Right summary card
    right_card = QRectF(612, 112, 320, 128)
    p.setBrush(QColor("#111b32"))
    p.setPen(QPen(QColor("#334155"), 1.2))
    p.drawRoundedRect(right_card, 10, 10)
    p.setFont(QFont("Segoe UI", 11, QFont.Bold))
    p.setPen(QColor("#7dd3fc"))
    p.drawText(QRectF(630, 126, 280, 24), Qt.AlignLeft, "Endpoint Telemetry")
    p.setFont(QFont("Consolas", 9.5))
    p.setPen(QColor("#cbd5e1"))
    p.drawText(QRectF(630, 156, 280, 20), Qt.AlignLeft, "OS Build      : Win11 24H2")
    p.drawText(QRectF(630, 178, 280, 20), Qt.AlignLeft, "Outlook Ver   : 16.0.18129")
    p.drawText(QRectF(630, 200, 280, 20), Qt.AlignLeft, "Autodiscover  : 200 OK (18 ms)")

    # Telemetry Table panel
    tbl = QRectF(28, 260, w - 56, 200)
    p.setBrush(QColor("#0f172a"))
    p.setPen(QPen(QColor("#2c3a59"), 1.2))
    p.drawRoundedRect(tbl, 10, 10)

    # Table Header
    p.setBrush(QColor("#172542"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(30, 262, w - 60, 34), 8, 8)
    p.setFont(QFont("Segoe UI", 10, QFont.Bold))
    p.setPen(QColor("#38bdf8"))
    cols = [(48, "Check"), (260, "Target Endpoint"), (540, "Result"), (720, "Latency / Age")]
    for cx, lbl in cols:
        p.drawText(QRectF(cx, 264, 200, 30), Qt.AlignLeft | Qt.AlignVCenter, lbl)

    rows = [
        ("DNS Resolution", "autodiscover.alpine.example", "192.0.2.24 (A)", "12 ms", "#4ade80"),
        ("HTTPS TLS 1.3", "outlook.office365.com:443", "Verified", "24 ms", "#4ade80"),
        ("Entra MFA Token", "client@alpine.example", "AADSTS50076 (Retry)", "42d stale PRT", "#facc15"),
        ("Exchange Mailbox", "Primary SMTP / Archive", "Active (18.4 / 50 GB)", "Healthy", "#4ade80"),
    ]
    p.setFont(QFont("Consolas", 10))
    for i, (chk, tgt, res, extra, res_col) in enumerate(rows):
        ry = 304 + i * 38
        if i % 2 == 1:
            p.fillRect(QRectF(30, ry - 4, w - 60, 34), QColor("#131e36"))
        p.setPen(QColor("#e2e8f0"))
        p.drawText(QRectF(48, ry, 200, 26), Qt.AlignLeft | Qt.AlignVCenter, chk)
        p.setPen(QColor("#94a3b8"))
        p.drawText(QRectF(260, ry, 265, 26), Qt.AlignLeft | Qt.AlignVCenter, tgt)
        p.setPen(QColor(res_col))
        p.drawText(QRectF(540, ry, 175, 26), Qt.AlignLeft | Qt.AlignVCenter, res)
        p.setPen(QColor("#cbd5e1"))
        p.drawText(QRectF(720, ry, 190, 26), Qt.AlignLeft | Qt.AlignVCenter, extra)

    # Bottom footer line
    p.setFont(QFont("Segoe UI", 9))
    p.setPen(QColor("#64748b"))
    p.drawText(
        QRectF(32, 480, 540, 28),
        Qt.AlignLeft | Qt.AlignVCenter,
        "Synthetic MSP Snapshot  •  T-Notes JPEG-85 pipeline",
    )
    p.end()
    return img


# ---------------------------------------------------------------------------
# Data Seeding (strictly through src/services/)
# ---------------------------------------------------------------------------
def seed_demo_data(
    settings_service: SettingsService,
    company_service: CompanyService,
    scratchpad_service: ScratchpadService,
    image_service: ImageService,
) -> dict:
    """Seed fictional MSP companies, contacts, active tickets, archived tickets, and diagnostic image."""
    # 1. Settings: enable LineNumberGutter + DocumentMapWidget + Dark Theme + Bilingual Spell-Check
    settings_service.save_notepadpp_features_config(
        NotepadPPFeaturesConfig(
            show_line_numbers=True,
            show_document_map=True,
            autocomplete_enabled=True,
            smart_highlight_enabled=True,
            line_operations_enabled=True,
            auto_wrap_pairs_enabled=True,
            regex_find_and_extract_enabled=True,
            split_diff_enabled=True,
            line_bookmarks_enabled=True,
            column_editor_enabled=True,
        )
    )
    settings_service.save_spellcheck_config(SpellCheckConfig(enabled=True, language="bilingual"))

    # 2. Companies & Multi-Role Contacts
    alpine = company_service.create_company(
        "Alpine Ski House",
        shortcode="ASH",
        language="Bilingual",
        primary_domain="alpine.example",
        onmicrosoft_domain="alpineskihouse.onmicrosoft.com",
        tenant_id=ALPINE_TENANT_ID,
        identity_mode="Hybrid AD Sync",
        contact_name="Claire Tremblay",
        contact_email="client@alpine.example",
        contact_phone="555-0142",
        notes="VIP executive ski resort group. 15-min SLA on auth/mail incidents. VPN gateway 192.0.2.10.",
        is_vip=True,
        metadata={
            "licensing_summary": "M365 Business Premium (68), E5 Security (8)",
            "defender_ca_notes": "CA-014 enforces phishing-resistant MFA for executives; legacy auth blocked.",
            "ninja_org": "ASH-HQ-PROD",
            "halopsa_id": "CLIENT-409",
            "vpn_info": "FortiGate SSL-VPN (vpn.alpine.example / 192.0.2.10)",
            "firewall_isp": "FortiGate 100F — Fiber 1 Gbps Primary",
            "backup_platform": "Veeam + M365 Immutable Cloud",
        },
    )
    alpine_id = str(alpine["company_id"])

    claire = company_service.save_company_contact(
        CompanyContact(
            id=None,
            company_id=alpine_id,
            full_name="Claire Tremblay",
            email="client@alpine.example",
            phone="555-0142",
            job_title="Chief Operations Officer",
            notes="Prefers concise bilingual FR/EN status updates.",
            roles=(ROLE_MAIN_CONTACT, ROLE_VIP),
        )
    )
    marc = company_service.save_company_contact(
        CompanyContact(
            id=None,
            company_id=alpine_id,
            full_name="Marc-Antoine Gagnon",
            email="mgagnon@alpine.example",
            phone="555-0148",
            job_title="Operations Coordinator",
            roles=(ROLE_TICKET_CREATOR,),
        )
    )
    company_service.save_company_contact(
        CompanyContact(
            id=None,
            company_id=alpine_id,
            full_name="David Chen",
            email="dchen@alpine.example",
            phone="555-0155",
            job_title="Senior Systems Lead",
            notes="Primary escalation point for hybrid AD & FortiGate changes.",
            roles=(ROLE_SUPERVISOR_TECH,),
        )
    )
    # Intentionally leave phone, job_title, and notes empty to showcase clean hide-when-empty rendering.
    company_service.save_company_contact(
        CompanyContact(
            id=None,
            company_id=alpine_id,
            full_name="Sophie Laurent",
            email="slaurent@alpine.example",
            phone="",
            job_title="",
            notes="",
            roles=(ROLE_SUPERVISOR_PERMS,),
        )
    )

    contoso = company_service.create_company(
        "Contoso North",
        shortcode="CNW",
        language="EN-CA",
        primary_domain="contosonorth.example",
        onmicrosoft_domain="contosonorth.onmicrosoft.com",
        tenant_id=CONTOSO_TENANT_ID,
        identity_mode="Cloud-Only",
        contact_name="Elena Vance",
        contact_email="evance@contosonorth.example",
        contact_phone="555-0191",
        notes="Regional logistics branch; cloud-only Entra ID + Intune Autopilot.",
        is_vip=False,
        metadata={
            "licensing_summary": "M365 Business Standard (34), Intune Plan 1 (34)",
            "ninja_org": "CNW-REGIONAL",
            "vpn_info": "FortiClient IPsec (192.0.2.53 DNS forwarder)",
        },
    )
    contoso_id = str(contoso["company_id"])
    company_service.save_company_contact(
        CompanyContact(
            id=None,
            company_id=contoso_id,
            full_name="Elena Vance",
            email="evance@contosonorth.example",
            phone="555-0191",
            job_title="IT Manager",
            roles=(ROLE_MAIN_CONTACT, ROLE_SUPERVISOR_TECH, ROLE_SUPERVISOR_PERMS),
        )
    )

    # 3. Synthetic diagnostic image compressed through ImageService (85% JPEG)
    raw_diag_qimg = build_synthetic_diagnostic_qimage()
    diag_img_name, _diag_url, diag_jpeg_bytes, diag_qimg = image_service.create_embedded_image(
        raw_diag_qimg, quality=85
    )
    assert diag_jpeg_bytes and not diag_qimg.isNull(), "Synthetic JPEG compression failed."

    # 4. Active Tickets
    inc4092_html = (
        f"<p>{_badge_html('VIP')} &nbsp;{_badge_html('PASS')} &nbsp;{_badge_html('WARN')} &nbsp;{_badge_html('INFO')}</p>"
        "<p><b>User:</b> client@alpine.example (Claire Tremblay) &nbsp;|&nbsp; <b>Host:</b> ASH-LT-042 &nbsp;|&nbsp; <b>IP:</b> 192.0.2.24</p>"
        "<p><b>Symptom:</b> Outlook desktop prompts repeatedly for Modern Auth / MFA (<code>AADSTS50076</code>) after conditional access policy update.</p>"
        "<h4>Troubleshooting Checklist</h4>"
        + _checklist_line("Verified Entra ID MFA sign-in telemetry (AADSTS50076)", checked=True)
        + _checklist_line("Cleared stale WAM token broker cache on ASH-LT-042", checked=True)
        + _checklist_line("Confirm Outlook desktop Modern Auth sign-in with Claire Tremblay", checked=False)
        + "<h4>Diagnostic Commands</h4>"
        + _cli_block_html(
            [
                "dsregcmd /status | Select-String 'AzureAdJoined|PRT'",
                "Test-NetConnection autodiscover.alpine.example -Port 443",
                "Get-M365UserMfaAudit -UserPrincipalName client@alpine.example",
            ]
        )
        + "<h4>Verification Matrix</h4>"
        + _rich_table_html(
            ["Check", "Target", "Status"],
            [
                ["Entra PRT", "ASH-LT-042", "Valid"],
                ["MFA Token", "client@alpine.example", "Re-issued"],
                ["Autodiscover", "192.0.2.24", "200 OK"],
            ],
        )
        + "<p><b>Next Step:</b> Place brief callback at 555-0142 to verify Outlook stays connected overnight. "
        "Fallback escalation: David Chen (Supervisor 1 Tech) if CA-014 exception is needed.</p>"
        + "<p><b>Bilingual Note:</b> Le poste ASH-LT-042 est prêt pour la vérification finale avec la cliente.</p>"
        + "<p><b>Audit Log:</b> Revoked legacy session tokens at 09:42 EST; Exchange Online mailbox health confirmed green "
        "(18.4 / 50 GB quota used, archive healthy, no litigation hold delays).</p>"
    )

    t1 = scratchpad_service.create_ticket(
        ticket_number="INC-4092",
        client_name="Alpine Ski House",
        title="Outlook Auth & MFA Loop",
        content_html=inc4092_html,
        elapsed_seconds=1125,
        company_id=alpine_id,
    )
    inc4092_id = int(t1["id"])
    scratchpad_service.save_content(inc4092_id, inc4092_html, {})
    scratchpad_service.save_ticket_contacts(
        inc4092_id,
        main_contact_id=claire.id,
        creator_same_as_main=False,
        creator_contact_id=marc.id,
    )
    scratchpad_service.assign_ticket_taxonomy(
        inc4092_id,
        [
            "platform::windows",
            "platform::cloud-m365",
            "01_Identity_AD_Entra::lockout-mfa-account-recovery",
            "02_M365_Email_Collab::outlook-exchange-mail-flow",
            "symptom.auth_signin",
        ],
        source="manual",
    )

    inc4105_html = (
        f"<p>{_badge_html('INFO')} &nbsp;{_badge_html('WARN')}</p>"
        "<p><b>Client:</b> Contoso North &nbsp;|&nbsp; <b>Caller:</b> evance@contosonorth.example</p>"
        "<p><b>Issue:</b> Remote laptops resolve internal SMB shares slowly when connected to FortiClient split-tunnel VPN.</p>"
        "<h4>Quick Checks</h4>"
        + _checklist_line("Tested internal DNS forwarder 192.0.2.53 over tunnel", checked=True)
        + _checklist_line("Validated split-DNS suffix list (contosonorth.example)", checked=True)
        + _checklist_line("Push updated FortiClient DNS profile to pilot group", checked=False)
        + "<h4>PowerShell Probe</h4>"
        + _cli_block_html(
            [
                "Resolve-DnsName filesrv01.contosonorth.example -Server 192.0.2.53",
                "Test-NetConnection 192.0.2.53 -Port 53",
            ]
        )
        + "<p><b>Finding:</b> Primary Wi-Fi adapter DNS metric outranked virtual SSL-VPN adapter metric on Windows 11 24H2.</p>"
    )
    t2 = scratchpad_service.create_ticket(
        ticket_number="INC-4105",
        client_name="Contoso North",
        title="VPN Split-Tunnel DNS Check",
        content_html=inc4105_html,
        elapsed_seconds=540,
        company_id=contoso_id,
    )
    inc4105_id = int(t2["id"])
    scratchpad_service.save_content(inc4105_id, inc4105_html, {})
    scratchpad_service.assign_ticket_taxonomy(
        inc4105_id,
        [
            "platform::windows",
            "04_Network_VPN_VoIP::dns-dhcp-wifi-voip",
            "symptom.connectivity",
        ],
        source="manual",
    )

    t3 = scratchpad_service.create_ticket(
        ticket_number="INC-4118",
        client_name="Alpine Ski House",
        title="SharePoint Library Sync Drift",
        content_html=f"<p>{_badge_html('INFO')}</p><p>Investigating OneDrive sync client delta conflict in Operations library.</p>",
        elapsed_seconds=310,
        company_id=alpine_id,
    )
    t4 = scratchpad_service.create_ticket(
        ticket_number="INC-4122",
        client_name="Contoso North",
        title="Intune Autopilot Compliance Audit",
        content_html=f"<p>{_badge_html('PASS')}</p><p>All 34 Windows 11 endpoints checked in with BitLocker escrow verified.</p>",
        elapsed_seconds=185,
        company_id=contoso_id,
    )

    # 5. Archived Tickets (for rich FTS5 History Search results)
    archived_specs = [
        (
            "INC-3984",
            "Alpine Ski House",
            alpine_id,
            "Outlook Modern Auth MFA Token Loop",
            "<p>User reported repeated Outlook MFA prompts (AADSTS50076) on Win11 laptop. "
            "Revoked stale Entra ID sessions, cleared WAM broker cache, and re-registered Authenticator app. "
            "Verified clean Outlook Modern Auth login and mail flow.</p>",
            1440,
            [
                "platform::windows",
                "platform::cloud-m365",
                "01_Identity_AD_Entra::lockout-mfa-account-recovery",
                "02_M365_Email_Collab::outlook-exchange-mail-flow",
                "symptom.auth_signin",
                "resolution.token_mfa_reset",
            ],
        ),
        (
            "INC-3991",
            "Contoso North",
            contoso_id,
            "FortiClient VPN Split-Tunnel DNS Timeout",
            "<p>VPN users hit DNS timeout resolving internal SMB shares after ISP failover. "
            "Updated FortiClient split-tunnel DNS forwarder to 192.0.2.53 and ran ipconfig /flushdns. "
            "Confirmed instant SMB resolution across branch laptops.</p>",
            960,
            [
                "platform::windows",
                "04_Network_VPN_VoIP::dns-dhcp-wifi-voip",
                "symptom.connectivity",
                "resolution.dns_network_fix",
            ],
        ),
        (
            "INC-4012",
            "Alpine Ski House",
            alpine_id,
            "Outlook Shared Mailbox Automapping Stuck",
            "<p>Shared mailbox finance@alpine.example stopped syncing in Outlook desktop. "
            "Removed and re-granted Full Access permission with Automapping enabled via Exchange Online, "
            "then rebuilt OST cache cleanly.</p>",
            1100,
            [
                "platform::cloud-m365",
                "02_M365_Email_Collab::outlook-exchange-mail-flow",
                "symptom.mail_flow_sync",
                "resolution.permissions_updated",
            ],
        ),
        (
            "INC-4037",
            "Contoso North",
            contoso_id,
            "Windows 11 BitLocker Recovery After BIOS Update",
            "<p>Endpoint prompted for BitLocker recovery key following scheduled UEFI firmware patch. "
            "Retrieved escrow key from Intune, suspended BitLocker for 1 reboot, and updated GPO BIOS pre-check policy.</p>",
            780,
            [
                "platform::windows",
                "03_Windows_Endpoints::bitlocker-bsod-performance",
                "symptom.performance_crash",
                "resolution.policy_license_fix",
            ],
        ),
        (
            "INC-4051",
            "Alpine Ski House",
            alpine_id,
            "Teams & Outlook Cache Corruption After Upgrade",
            "<p>Following New Teams rollout, Outlook presence and Teams meetings froze intermittently. "
            "Cleared %LOCALAPPDATA%\\Packages Teams cache and rebuilt Outlook profile. Confirmed smooth audio/video calls.</p>",
            840,
            [
                "platform::windows",
                "02_M365_Email_Collab::docs-onedrive-teams-collab",
                "symptom.mail_flow_sync",
                "resolution.profile_cache_rebuild",
            ],
        ),
    ]
    for num, cname, cid, title, html_body, secs, slugs in archived_specs:
        rec = scratchpad_service.create_ticket(
            ticket_number=num,
            client_name=cname,
            title=title,
            content_html=html_body,
            elapsed_seconds=secs,
            company_id=cid,
        )
        tid = int(rec["id"])
        scratchpad_service.assign_ticket_taxonomy(tid, slugs, source="manual")
        scratchpad_service.archive_ticket(tid)

    return {
        "alpine": alpine,
        "contoso": contoso,
        "inc4092_id": inc4092_id,
        "inc4105_id": inc4105_id,
        "inc4118_id": int(t3["id"]),
        "inc4122_id": int(t4["id"]),
        "diag_img_name": diag_img_name,
        "diag_jpeg_bytes": diag_jpeg_bytes,
        "diag_qimg": diag_qimg,
    }


# ---------------------------------------------------------------------------
# Main Capture Sequence
# ---------------------------------------------------------------------------
def main() -> int:
    print(f"T-Notes Screenshot Capture -> {SCREENSHOTS_DIR}")
    print(f"Isolated Sandbox DB        -> {DEFAULT_DB_PATH}")

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setFont(QFont("Segoe UI", 10))
    app.setWindowIcon(get_or_create_app_icon())
    if DEFAULT_QSS_PATH.is_file():
        app.setStyleSheet(DEFAULT_QSS_PATH.read_text(encoding="utf-8"))

    # Hard 30-second failsafe so the script always terminates cleanly.
    failsafe_timer = QTimer()
    failsafe_timer.setSingleShot(True)
    failsafe_timer.timeout.connect(lambda: (print("ERROR: 30s failsafe triggered."), app.exit(2)))
    failsafe_timer.start(30_000)

    db_manager = DatabaseManager(DEFAULT_DB_PATH)
    window: TechPadMainWindow | None = None
    detached = None
    try:
        init_database(db_manager)

        scratchpad_repo = ScratchpadRepository(db_manager)
        image_repo = ImageRepository(db_manager)
        session_repo = SessionRepository(db_manager)
        template_repo = TemplateRepository(db_manager)
        company_repo = M365CompanyRepository(db_manager)

        image_service = ImageService(image_repo)
        scratchpad_service = ScratchpadService(scratchpad_repo, image_service, template_repo)
        settings_service = SettingsService(session_repo)
        session_service = SessionService(session_repo, scratchpad_service)
        company_service = CompanyService(company_repo)

        demo = seed_demo_data(settings_service, company_service, scratchpad_service, image_service)
        alpine = demo["alpine"]
        inc4092_id = demo["inc4092_id"]
        inc4105_id = demo["inc4105_id"]
        inc4118_id = demo["inc4118_id"]
        inc4122_id = demo["inc4122_id"]
        diag_qimg = demo["diag_qimg"]

        window = TechPadMainWindow(
            scratchpad_service=scratchpad_service,
            image_service=image_service,
            session_service=session_service,
            settings_service=settings_service,
        )
        # Ensure strict GuideIT decoupling on the live window instance.
        window.guideit_bridge_service._exe_candidates = []
        window.guideit_bridge_service._taxonomy_candidates = []
        window.guideit_bridge_service._cached_taxonomy = None

        # Assign distinct Cyber Neon tab accent colors.
        for tid, hex_col in (
            (inc4092_id, "#38bdf8"),
            (inc4105_id, "#a855f7"),
            (inc4118_id, "#34d399"),
            (inc4122_id, "#f59e0b"),
        ):
            window.tab_widget.set_tab_color(tid, hex_col)

        clamp_and_size(window, 1280, 720)
        window.show()
        window.raise_()
        window.activateWindow()
        wait_ms(600)

        # Ensure INC-4092 is focused in primary pane with Line Numbers & Document Map active.
        focus_ticket(window, inc4092_id)
        pause_all_stopwatches(window)
        wait_ms(450)

        # ------------------------------------------------------------------
        # 1. hero.png — Main Workspace in Split View (Alt+Z)
        # ------------------------------------------------------------------
        print("Capturing 1/7: hero.png ...")
        focus_ticket(window, inc4105_id)
        window.open_split_view(target_scratchpad_id=inc4092_id)
        pause_all_stopwatches(window)
        # Keep INC-4092 (VIP ticket) focused on the LEFT pane and scrolled to top.
        ed_left, _tw, _idx = window._find_editor_by_id(inc4092_id)
        if ed_left is not None:
            cur = ed_left.textCursor()
            cur.movePosition(cur.MoveOperation.Start)
            ed_left.setTextCursor(cur)
            ed_left.verticalScrollBar().setValue(0)
            ed_left.setFocus()
        ed_right, _tw2, _idx2 = window._find_editor_by_id(inc4105_id)
        if ed_right is not None:
            ed_right.verticalScrollBar().setValue(0)
        if hasattr(window, "workspace_splitter"):
            window.workspace_splitter.setSizes([740, 520])
        capture_widget(window, "hero.png")

        # ------------------------------------------------------------------
        # 2. m365_launcher.png — M365 PowerShell 7 Launcher (Offline Synthetic)
        # ------------------------------------------------------------------
        print("Capturing 2/7: m365_launcher.png ...")
        if getattr(window, "is_split_view", False):
            window.close_split_view()
        focus_ticket(window, inc4092_id)
        window.show_m365_workspace()
        pause_all_stopwatches(window)

        m365 = window.m365_workspace
        m365.ticket_panel_toggle.setChecked(True)
        m365.enable_synthetic_catalog()

        # Select Alpine Ski House in Offline Synthetic mode & bind client@alpine.example.
        synth_companies = m365.company_directory.search("Alpine") or m365.company_directory.search("")
        if not synth_companies:
            raise RuntimeError("No synthetic Alpine company found in M365LauncherWidget.")
        s_comp = synth_companies[0]
        c_idx = m365.company_panel.company_combo.findData(s_comp.company_id)
        if c_idx >= 0:
            m365.company_panel.company_combo.setCurrentIndex(c_idx)
        else:
            m365.context_service.select_company(s_comp.company_id)
        if not m365.context_service.administrator_upn:
            if s_comp.administrators:
                m365.context_service.select_administrator(s_comp.administrators[0].administrator_id)
            else:
                m365.context_service.set_administrator_upn("admin@alpine.example")
        m365.context_service.connect_synthetic("Graph")
        m365.context_service.connect_synthetic("ExchangeOnline")
        m365.context_service.confirm_company()
        m365.company_panel.target_upn.setText("client@alpine.example")
        m365.context_service.set_target("client@alpine.example")
        m365.context_service.resolve_synthetic(
            tenant_id=s_comp.tenant_id,
            resolved_upn="client@alpine.example",
            resolved_object_id=SYNTHETIC_CLIENT_OID,
        )
        m365.company_panel.refresh_status()

        # Pick entra-id category & execute deterministic offline synthetic operation.
        for i in range(m365.navigation.count()):
            it = m365.navigation.item(i)
            if it and it.data(Qt.UserRole) == "entra-id":
                m365.navigation.setCurrentRow(i)
                break
        wait_ms(200)
        for preferred_id in ("M365.ENTRA.USER_MFA_AUDIT", "M365.ENTRA.USER_IDENTITY"):
            matched_row = -1
            for r in range(m365.operation_list.count()):
                item = m365.operation_list.item(r)
                if item and item.data(Qt.UserRole) == preferred_id:
                    matched_row = r
                    break
            if matched_row >= 0:
                m365.operation_list.setCurrentRow(matched_row)
                break
        wait_ms(150)
        outcome = m365.run_selected_operation(async_mode=False)
        if outcome is None or outcome.status not in ("success", "partial"):
            raise RuntimeError(f"Offline synthetic M365 execution failed: {outcome}")
        if not m365.results_output.toPlainText().strip():
            raise RuntimeError("Offline synthetic M365 results_output is empty.")

        # Balance 3-pane splitter & switch center workbench to 1-column so Parsed Results buttons never clip.
        m365.workspace_splitter.setSizes([140, 770, 350])
        if hasattr(m365, "_arrange_content_columns"):
            m365._arrange_content_columns(1)
        wait_ms(250)
        if hasattr(m365, "scroll_area") and m365.scroll_area is not None:
            m365.scroll_area.ensureWidgetVisible(m365._content_groups[5], 12, 24)
            m365.scroll_area.verticalScrollBar().setValue(m365.scroll_area.verticalScrollBar().maximum())
        capture_widget(window, "m365_launcher.png")

        # ------------------------------------------------------------------
        # 3. cyber_neon_studio.png — Cyber Neon Studio (ResizeImageDialog)
        # ------------------------------------------------------------------
        print("Capturing 3/7: cyber_neon_studio.png ...")
        studio = ResizeImageDialog(
            960,
            540,
            960,
            540,
            image=diag_qimg,
            parent=window,
            settings_service=settings_service,
        )
        studio.setModal(False)
        studio.show()
        wait_ms(150)
        studio.setWindowState(Qt.WindowNoState)
        clamp_and_size(studio, 1280, 720)
        wait_ms(200)

        canvas = studio.canvas
        assert canvas is not None
        sample_items = [
            AnnotationItem(
                item_type=AnnotationItem.TYPE_RECTANGLE,
                color=QColor("#00e5ff"),
                stroke_width=3,
                rect=QRect(26, 110, 564, 132),
                corner_radius=10,
                label="Highlight AADSTS50076",
            ),
            AnnotationItem(
                item_type=AnnotationItem.TYPE_HIGHLIGHTER,
                color=QColor("#ffcc00"),
                stroke_width=4,
                points=[QPoint(536, 392), QPoint(712, 392)],
                label="Highlight MFA Warning",
            ),
            AnnotationItem(
                item_type=AnnotationItem.TYPE_ARROW,
                color=QColor("#ff5f6d"),
                stroke_width=4,
                points=[QPoint(685, 466), QPoint(625, 412)],
                arrow_style="single",
                label="Point to MFA Loop",
            ),
            AnnotationItem(
                item_type=AnnotationItem.TYPE_TEXT,
                color=QColor("#38bdf8"),
                stroke_width=2,
                rect=QRect(590, 468, 346, 56),
                text="Root Cause: Stale WAM PRT (42d)\nReset MFA & clear broker cache",
                font_size=12,
                draw_border=True,
                text_bg_fill=True,
                label="Callout Note",
            ),
        ]
        canvas._items.extend(sample_items)
        canvas._selected_items = [sample_items[0]]
        canvas._was_annotated = True
        canvas._regenerate_current_image()
        canvas.items_changed.emit()
        if hasattr(studio, "side_panel") and studio.side_panel.isHidden():
            studio.side_panel.show()
            if hasattr(studio, "btn_toggle_inspector"):
                studio.btn_toggle_inspector.setChecked(True)
        studio._sync_layers_panel()
        canvas.reset_zoom()
        canvas.update()
        capture_widget(studio, "cyber_neon_studio.png")
        studio._skip_dirty_confirm = True
        studio.close()
        wait_ms(200)

        # ------------------------------------------------------------------
        # 4. company_directory.png — Company Directory Overview
        # ------------------------------------------------------------------
        print("Capturing 4/7: company_directory.png ...")
        window.open_company_directory_page()
        pause_all_stopwatches(window)
        cdp = window.company_directory_page
        cdp.select_company_by_id(str(alpine["company_id"]))
        cdp.detail_tabs.setCurrentIndex(0)
        wait_ms(300)
        # Scroll Overview tab cleanly so the Key Contacts role summary & multi-role cards fill the viewport.
        overview_tab = cdp.detail_tabs.widget(0)
        if isinstance(overview_tab, QScrollArea) and overview_tab.widget() is not None:
            anchor_y = cdp.contacts_role_summary_widget.mapTo(overview_tab.widget(), QPoint(0, 0)).y()
            overview_tab.verticalScrollBar().setValue(max(0, anchor_y - 38))
        capture_widget(window, "company_directory.png")

        # ------------------------------------------------------------------
        # 5. taxonomy_metadata.png — Edit Ticket Metadata & 2-Tier Taxonomy Picker
        # ------------------------------------------------------------------
        print("Capturing 5/7: taxonomy_metadata.png ...")
        window.close_company_directory_page()
        focus_ticket(window, inc4092_id)
        wait_ms(200)
        t_data = scratchpad_service.get_ticket(inc4092_id) or {}
        edit_dlg = EditTicketDialog(
            ticket_number=str(t_data.get("ticket_number", "INC-4092")),
            client_name=str(t_data.get("client_name", "Alpine Ski House")),
            title=str(t_data.get("title", "Outlook Auth & MFA Loop")),
            parent=window,
            company_id=str(t_data.get("company_id", "") or ""),
            company_service=company_service,
            tab_color="#38bdf8",
            note_text="Outlook desktop MFA loop AADSTS50076 on Win11 ASH-LT-042",
            ticket_id=inc4092_id,
            scratchpad_service=scratchpad_service,
            guideit_bridge_service=window.guideit_bridge_service,
            contacts_bundle=scratchpad_service.get_ticket_contacts_bundle(inc4092_id),
        )
        edit_dlg.setModal(False)
        edit_dlg.tag_picker.select_domain_chip("01_Identity_AD_Entra")
        clamp_and_size(edit_dlg, 1240, 700)
        edit_dlg.show()
        capture_widget(edit_dlg, "taxonomy_metadata.png")
        edit_dlg.close()
        wait_ms(200)

        # ------------------------------------------------------------------
        # 6. history_fts5.png — FTS5 History Search (Ctrl+Shift+F)
        # ------------------------------------------------------------------
        print("Capturing 6/7: history_fts5.png ...")
        window.open_history_search_page(refresh_default=False)
        pause_all_stopwatches(window)
        hsp = window.history_search_page
        hsp.search_input.setText("Outlook OR VPN")
        hsp._run_fresh_search()
        wait_ms(300)
        if hsp.results_list.count() > 0:
            hsp.results_list.setCurrentRow(0)
        capture_widget(window, "history_fts5.png")

        # ------------------------------------------------------------------
        # 7. detached_window.png — Detached Ticket Window (Ctrl+Shift+N)
        # ------------------------------------------------------------------
        print("Capturing 7/7: detached_window.png ...")
        window.close_history_search_page()
        focus_ticket(window, inc4092_id)
        wait_ms(200)
        detached = window.detach_active_ticket(inc4092_id)
        if detached is None:
            raise RuntimeError("Failed to create DetachedTicketWindow.")
        detached._on_picker_ticket_selected(inc4105_id)
        pause_all_stopwatches(window, detached)
        clamp_and_size(detached, 1280, 720)
        detached.show()
        detached.raise_()
        detached.activateWindow()
        # Scroll primary detached pane to top for crisp framing.
        d_ed, _dtw, _didx = detached._find_editor_by_id(inc4092_id) if hasattr(detached, "_find_editor_by_id") else (None, None, -1)
        if d_ed is not None:
            d_ed.verticalScrollBar().setValue(0)
        capture_widget(detached, "detached_window.png")

        print("\nAll 7 screenshots captured and validated successfully.")
        return 0
    finally:
        failsafe_timer.stop()
        if detached is not None:
            try:
                detached.close()
            except Exception:
                pass
        if window is not None:
            try:
                window._force_quit = True
                window.quit_application()
            except Exception:
                pass
        try:
            db_manager.close()
        except Exception:
            pass
        try:
            _TEMP_DIR.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
