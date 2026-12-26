"""Tests for ChromodynamicBackdropRipplePainter, CyberPopupChromeController, and Detached Window pop-up parity."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sqlite3
import threading

import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter
from PySide6.QtWidgets import QApplication, QColorDialog, QWidget

from src.core.ollama_actions import SelectionSnapshot
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_company_repository import M365CompanyRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.repositories.template_repository import TemplateRepository
from src.services.company_service import CompanyService
from src.services.image_service import ImageService
from src.services.m365_company_service import synthetic_directory
from src.services.m365_preflight_service import M365PreflightService, PreflightReport
from src.services.pii_scrubber_service import PiiScrubberService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.services.tech_tools_service import TechToolsService
from src.services.ticket_context_builder import TicketContextBuilder, TicketContextRequest
from src.ui.components.backdrop_ripple_painter import (
    ChromodynamicBackdropRipplePainter,
    sample_chromodynamic_color,
)
from src.ui.components.cyber_popup_chrome import (
    CyberAnimatedTextGradientEffect,
    CyberColorChangingButtonEffect,
    CyberPopupChromeController,
    CyberShinyFrameAttachment,
    install_cyber_popup_chrome,
    pick_cyber_color,
)
from src.ui.dialogs.add_template_dialog import AddTemplateDialog
from src.ui.dialogs.ai_selection_preview_dialog import AiSelectionPreviewDialog
from src.ui.dialogs.archive_taxonomy_dialog import (
    ArchiveTaxonomyDialog,
    EditTicketTaxonomyDialog,
)
from src.ui.dialogs.command_palette_dialog import CommandPaletteDialog, PaletteEntry
from src.ui.dialogs.company_csv_import_dialog import CompanyCsvImportDialog
from src.ui.dialogs.edit_ticket_dialog import EditTicketDialog, QuickAddCompanyDialog
from src.ui.dialogs.m365_help_dialog import M365HelpDialog
from src.ui.dialogs.ollama_preview_dialog import OllamaPreviewDialog
from src.ui.dialogs.pii_scrubber_dialog import PiiScrubberDialog
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog
from src.ui.dialogs.resize_image_dialog import ResizeImageDialog, TextAnnotationDialog
from src.ui.dialogs.semantic_settings_dialog import SemanticSettingsDialog
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.dialogs.summary_formatter_dialog import SummaryFormatterDialog
from src.ui.m365.company_context_panel import AdministratorDialog, ProfileDialog
from src.ui.m365.live_readiness_widgets import M365DeviceCodeDialog, M365PreflightDialog
from src.ui.main_window import TechPadMainWindow


def _assert_cyber_chrome(dlg: QWidget) -> CyberPopupChromeController:
    """Asserts frameless emoji title bar, animated gradient title, and shiny outer multicolor frame."""
    chrome = getattr(dlg, "_cyber_popup_chrome", None)
    assert isinstance(chrome, CyberPopupChromeController), f"{type(dlg).__name__} missing _cyber_popup_chrome"
    assert bool(dlg.windowFlags() & Qt.WindowType.FramelessWindowHint)

    tb = chrome.title_bar
    assert tb.btn_minimize.text() == "➖"
    assert tb.btn_maximize.text() in ("⬜", "❐")
    assert tb.btn_close.text() == "❌"
    assert isinstance(
        getattr(tb.title_label, "_cyber_text_grad_fx", None),
        CyberAnimatedTextGradientEffect,
    )
    assert chrome.top_overlay.objectName() == "cyberPopupOuterFrameOverlay"
    return chrome


def test_chromodynamic_backdrop_hover_gradient_and_ripples(qapp):
    engine = ChromodynamicBackdropRipplePainter()
    canvas_a = QImage(320, 200, QImage.Format.Format_ARGB32_Premultiplied)
    canvas_a.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas_a)
    engine.paint_underlay(p, canvas_a.rect())
    p.end()

    # Hover spotlight + phase advance visibly alters rendered pixels
    engine.set_cursor_pos(QPointF(160.0, 100.0))
    engine.advance(0.32)
    assert engine.hover_intensity > 0.4

    canvas_b = QImage(320, 200, QImage.Format.Format_ARGB32_Premultiplied)
    canvas_b.fill(Qt.GlobalColor.transparent)
    p2 = QPainter(canvas_b)
    engine.paint_underlay(p2, canvas_b.rect())
    p2.end()
    assert canvas_a.pixelColor(160, 100) != canvas_b.pixelColor(160, 100)

    # Spawning click ripples caps cleanly at MAX_RIPPLES and decays to 0 after completion
    for i in range(9):
        engine.spawn_ripple(QPointF(50.0 + i * 10.0, 80.0))
    assert len(engine.active_ripples) == ChromodynamicBackdropRipplePainter.MAX_RIPPLES

    ripple_img = QImage(320, 200, QImage.Format.Format_ARGB32_Premultiplied)
    ripple_img.fill(Qt.GlobalColor.transparent)
    pr = QPainter(ripple_img)
    engine.paint_ripples(pr, ripple_img.rect())
    pr.end()
    # Non-zero alpha along ripple ring
    non_empty = any(ripple_img.pixelColor(x, 80).alpha() > 0 for x in range(10, 300, 4))
    assert non_empty

    for _ in range(25):
        engine.advance(0.02, ripple_step=0.10)
    assert engine.active_ripples == []

    # Leaving cursor decays hover intensity back to 0.0
    engine.clear_cursor()
    for _ in range(15):
        engine.advance(0.01)
    assert engine.hover_intensity == 0.0
    assert sample_chromodynamic_color(0.0).isValid()


def test_all_tnotes_m365_and_history_popups_have_cyber_emoji_chrome(qapp, tmp_path: Path):
    # 1. T-Notes Preferences
    settings_dlg = SettingsDialog({"ticket_prefix": "INC-"})
    c_settings = _assert_cyber_chrome(settings_dlg)
    c0_a = settings_dlg.btn_save._cyber_color_btn_fx.sample_fill_colors(0.0)
    c0_b = settings_dlg.btn_save._cyber_color_btn_fx.sample_fill_colors(0.28)
    assert c0_a != c0_b

    # 2. Print Preview
    printer = QPrinter(QPrinter.PrinterMode.ScreenResolution)
    preview_dlg = QPrintPreviewDialog(printer)
    install_cyber_popup_chrome(preview_dlg, title="🖨️ Print Preview — INC-1001")
    _assert_cyber_chrome(preview_dlg)

    # 3. Quick Command Palette
    palette_dlg = CommandPaletteDialog(
        [PaletteEntry("Tab", "INC-1001", "Active Ticket", "inc", lambda: None)]
    )
    _assert_cyber_chrome(palette_dlg)

    # 4. Tech Quick-Tools & Smart Entity Extractor
    qt_dlg = QuickToolsDialog("User alice@contoso.com hit 0x80070005", auto_probe_ollama=False)
    _assert_cyber_chrome(qt_dlg)
    assert isinstance(getattr(qt_dlg.company_strip, "_cyber_shiny_frame", None), CyberShinyFrameAttachment)
    assert isinstance(getattr(qt_dlg.ai_result_panel, "_cyber_shiny_frame", None), CyberShinyFrameAttachment)

    # 5. PII Scrubber & Clean KB Exporter (including shiny multicolor redaction badges)
    ctx = TicketContextBuilder(TechToolsService).build(
        TicketContextRequest(
            ticket_id="1",
            title="INC-1",
            plain_text="Contact alice@contoso.com at 10.20.30.40",
            selection_text="",
            selection_start=0,
            selection_end=0,
        )
    )
    pii_dlg = PiiScrubberDialog(ctx, PiiScrubberService(), ollama_online=False)
    _assert_cyber_chrome(pii_dlg)
    assert len(pii_dlg._badge_labels) >= 1
    assert isinstance(getattr(pii_dlg._badge_labels[0], "_cyber_shiny_frame", None), CyberShinyFrameAttachment)

    # 6. Edit Ticket Metadata (including shiny multicolor Tab Color swatch boxes) & Quick-Add Company
    db_mgr = DatabaseManager(tmp_path / "popups.db")
    init_database(db_mgr)
    comp_svc = CompanyService(M365CompanyRepository(db_mgr))
    edit_dlg = EditTicketDialog("INC-42", "Contoso", "VPN Drop", company_service=comp_svc, tab_color="#34d399")
    _assert_cyber_chrome(edit_dlg)
    assert len(edit_dlg.color_swatch_buttons) >= 12
    assert isinstance(
        getattr(edit_dlg.color_swatch_buttons[0], "_cyber_shiny_frame", None),
        CyberShinyFrameAttachment,
    )
    assert isinstance(
        getattr(edit_dlg.color_preview_box, "_cyber_shiny_frame", None),
        CyberShinyFrameAttachment,
    )
    edit_dlg.color_swatch_buttons[2].click()
    assert edit_dlg.selected_tab_color == "#a855f7"

    quick_comp_dlg = QuickAddCompanyDialog(comp_svc, initial_name="Fabrikam")
    _assert_cyber_chrome(quick_comp_dlg)

    # 7. Additional T-Notes dialogs
    tmpl_dlg = AddTemplateDialog()
    _assert_cyber_chrome(tmpl_dlg)

    sum_dlg = SummaryFormatterDialog({"ticket_number": "INC-9", "content_html": "<p>Fixed DNS</p>"})
    _assert_cyber_chrome(sum_dlg)

    csv_dlg = CompanyCsvImportDialog(comp_svc)
    _assert_cyber_chrome(csv_dlg)

    arch_dlg = ArchiveTaxonomyDialog(ticket_number="INC-9", nodes=[], suggestions={})
    _assert_cyber_chrome(arch_dlg)

    tax_edit_dlg = EditTicketTaxonomyDialog(ticket_id=1, ticket_number="INC-9", nodes=[], saved_tags=[])
    _assert_cyber_chrome(tax_edit_dlg)

    ai_prev_dlg = AiSelectionPreviewDialog(
        "editor_tldr_selection",
        "📝 TL;DR Selection",
        SelectionSnapshot(0, 5, "hello"),
        worker_fn=lambda: "- bullet",
        is_snapshot_still_valid=lambda _s: True,
        on_replace=lambda _s, _r: True,
        on_insert_below=lambda _s, _r: None,
        auto_start=False,
    )
    _assert_cyber_chrome(ai_prev_dlg)

    ollama_prev_dlg = OllamaPreviewDialog("Translated Selection", "Clean English text")
    _assert_cyber_chrome(ollama_prev_dlg)

    sample_img = QImage(120, 90, QImage.Format.Format_RGB32)
    sample_img.fill(QColor("#1e293b"))
    resize_dlg = ResizeImageDialog(120, 90, 120, 90, image=sample_img)
    _assert_cyber_chrome(resize_dlg)

    txt_ann_dlg = TextAnnotationDialog(QRect(10, 10, 100, 40))
    _assert_cyber_chrome(txt_ann_dlg)

    # 8. M365 PowerShell Launcher dialogs: Add Company (session only), Admin, Help, Device Code, Preflight
    m365_dir = synthetic_directory()
    prof_dlg = ProfileDialog(m365_dir)
    assert "Add Company — session only" in prof_dlg.windowTitle()
    _assert_cyber_chrome(prof_dlg)

    companies = m365_dir.search()
    comp_id = companies[0].company_id if companies else "00000000-0000-0000-0000-000000000001"
    admin_dlg = AdministratorDialog(m365_dir, comp_id)
    _assert_cyber_chrome(admin_dlg)

    m365_help_dlg = M365HelpDialog()
    _assert_cyber_chrome(m365_help_dlg)

    dev_code_dlg = M365DeviceCodeDialog("Graph", "00000000-0000-0000-0000-000000000001", "admin@contoso.com", threading.Event())
    _assert_cyber_chrome(dev_code_dlg)

    fake_report = PreflightReport(
        checked_at="2026-12-13T10:00:00Z",
        live_ready=True,
        pwsh_ok=True,
        pwsh_path="pwsh",
        pwsh_version="7.4.0",
        pwsh_edition="Core",
        schemas_ok=True,
        schema_errors=(),
        module_checks=(),
        modules_ok=True,
        remediation_commands=(),
        error_code="",
        summary="Ready",
    )
    preflight_dlg = M365PreflightDialog(M365PreflightService(), report=fake_report)
    _assert_cyber_chrome(preflight_dlg)

    # 9. History: Semantic Search Settings (Local Ollama)
    sem_dlg = SemanticSettingsDialog(db_mgr.get_connection)
    _assert_cyber_chrome(sem_dlg)

    # 10. Verify timer hygiene (0% idle CPU once dialog hides/closes) & mouse press ripple trigger
    settings_dlg.show()
    qapp.processEvents()
    assert c_settings.clock.is_running

    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(80.0, 80.0),
        QPointF(80.0, 80.0),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(settings_dlg, press)
    assert len(c_settings.backdrop_engine.active_ripples) >= 1

    # Render full chromed dialog to QImage to verify clean paint cycle
    rendered = settings_dlg.grab().toImage()
    assert not rendered.isNull()

    settings_dlg.close()
    qapp.processEvents()
    assert not c_settings.clock.is_running

    for dlg in (
        settings_dlg,
        preview_dlg,
        palette_dlg,
        qt_dlg,
        pii_dlg,
        edit_dlg,
        quick_comp_dlg,
        tmpl_dlg,
        sum_dlg,
        csv_dlg,
        arch_dlg,
        tax_edit_dlg,
        ai_prev_dlg,
        ollama_prev_dlg,
        resize_dlg,
        txt_ann_dlg,
        prof_dlg,
        admin_dlg,
        m365_help_dlg,
        dev_code_dlg,
        preflight_dlg,
        sem_dlg,
    ):
        dlg.close()
        dlg.deleteLater()
    db_mgr.close()


def test_pick_cyber_color_respects_monkeypatch_and_detached_window_tab_color_parity(
    qapp, tmp_path: Path, monkeypatch
):
    # Verify monkeypatch compatibility for existing unit tests
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **kw: QColor("#00ff9d")))
    picked = pick_cyber_color(Qt.GlobalColor.white, None, "Select Text Color")
    assert picked.name() == "#00ff9d"

    # Verify Main + Detached Window 1:1 parity for EditTicketDialog tab color boxes & Quick-Tools chrome
    db_mgr = DatabaseManager(tmp_path / "detached_popup_parity.db")
    init_database(db_mgr)
    scratch_repo = ScratchpadRepository(db_mgr)
    img_svc = ImageService(ImageRepository(db_mgr))
    sp_svc = ScratchpadService(scratch_repo, img_svc, TemplateRepository(db_mgr))
    sess_svc = SessionService(SessionRepository(db_mgr), sp_svc)

    win = TechPadMainWindow(sp_svc, img_svc, sess_svc)
    win.show()
    qapp.processEvents()
    try:
        win.create_new_tab()
        det_ed = win._get_active_editor()
        assert det_ed is not None
        det = win.detach_active_ticket(det_ed.scratchpad_id)
        assert det is not None
        det.show()
        qapp.processEvents()

        # Verify QuickToolsDialog launched from DetachedTicketWindow has full Cyber Pop-Up Chrome
        qt_det = det._open_quick_tools(show_modal=False)
        assert qt_det is not None
        _assert_cyber_chrome(qt_det)
        qt_det.close()

        # Verify EditTicketDialog tab color box selection updates DetachedTicketWindow's tab color
        # without mutating Main T-Notes' active tab color
        main_idx = win.tab_widget.currentIndex()
        main_before_color = win.tab_widget.get_tab_color(main_idx).name()

        def _fake_exec(self_dlg: EditTicketDialog) -> int:
            _assert_cyber_chrome(self_dlg)
            self_dlg._set_selected_tab_color("#f43f5e")
            return 1

        monkeypatch.setattr(EditTicketDialog, "exec", _fake_exec)
        det._edit_tab_metadata(det.tab_widget, 0)
        qapp.processEvents()

        assert det.tab_widget.get_tab_color(0).name() == "#f43f5e"
        assert win.tab_widget.get_tab_color(main_idx).name() == main_before_color
    finally:
        win.quit_application()
        QApplication.instance().removeEventFilter(win)
        win.deleteLater()
        qapp.processEvents()
        db_mgr.close()


def _avg_interior_luminance(btn: QWidget) -> float:
    """Average perceived luminance of interior pixels (inset to skip border halo) for contrast checks."""
    img = btn.grab().toImage()
    assert not img.isNull()
    w, h = img.width(), img.height()
    assert w > 8 and h > 8
    total = 0.0
    count = 0
    for y in range(3, h - 3):
        for x in range(4, w - 4):
            c = img.pixelColor(x, y)
            total += 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()
            count += 1
    assert count > 0
    return total / count


def test_taxonomy_pills_skip_rainbow_button_fx_and_have_high_selected_contrast(qapp):
    sample_nodes = [
        {"slug": "domain.m365.exchange", "axis": "domain", "label": "M365 › Exchange"},
        {"slug": "domain.endpoint.windows", "axis": "domain", "label": "Endpoint › Windows OS"},
        {"slug": "symptom.connectivity", "axis": "symptom", "label": "Connectivity"},
        {"slug": "resolution.dns_fix", "axis": "resolution", "label": "DNS / Network Fix"},
    ]
    arch_dlg = ArchiveTaxonomyDialog(
        ticket_number="INC-4242",
        client_name="Contoso",
        title="Mail flow stall",
        nodes=sample_nodes,
        suggestions={"domain": [{"slug": "domain.m365.exchange", "confidence": 0.92}]},
    )
    edit_dlg = EditTicketTaxonomyDialog(
        ticket_id=42,
        ticket_number="INC-4242",
        client_name="Contoso",
        title="Mail flow stall",
        nodes=sample_nodes,
        saved_tags=[{"slug": "symptom.connectivity", "source": "manual", "confidence": 1.0}],
    )
    try:
        arch_dlg.show()
        edit_dlg.show()
        qapp.processEvents()

        # Dialog chrome and primary action buttons stay Cyber Neon styled
        _assert_cyber_chrome(arch_dlg)
        _assert_cyber_chrome(edit_dlg)
        assert isinstance(getattr(arch_dlg.archive_btn, "_cyber_color_btn_fx", None), CyberColorChangingButtonEffect)
        assert isinstance(getattr(edit_dlg.save_btn, "_cyber_color_btn_fx", None), CyberColorChangingButtonEffect)

        for dlg in (arch_dlg, edit_dlg):
            assert dlg.pill_selector.clear_all_btn.property("cyberSkipColorButton") is True
            assert getattr(dlg.pill_selector.clear_all_btn, "_cyber_color_btn_fx", None) is None
            for pill in dlg.pill_selector.pill_buttons.values():
                assert pill.property("cyberSkipColorButton") is True
                assert getattr(pill, "_cyber_color_btn_fx", None) is None

        # Verify auto-suggested prefix and manual toggle ✓ prefix
        auto_btn = arch_dlg.pill_selector.pill_buttons["domain.m365.exchange"]
        unselected_btn = arch_dlg.pill_selector.pill_buttons["domain.endpoint.windows"]
        manual_btn = arch_dlg.pill_selector.pill_buttons["symptom.connectivity"]

        assert auto_btn.property("pillState") == "auto"
        assert auto_btn.text().startswith("✦ ")
        assert unselected_btn.property("pillState") == "unselected"
        assert not unselected_btn.text().startswith("✓ ")

        # Capture unselected luminance before toggling
        lum_unselected = _avg_interior_luminance(unselected_btn)
        lum_auto = _avg_interior_luminance(auto_btn)

        # Toggle manual pill on -> bright cyan + ✓ prefix
        manual_btn.click()
        qapp.processEvents()
        assert manual_btn.property("pillState") == "manual"
        assert manual_btn.text().startswith("✓ ")
        lum_manual = _avg_interior_luminance(manual_btn)

        assert lum_auto - lum_unselected >= 45.0, (
            f"Expected auto pill luminance ({lum_auto:.1f}) >= unselected ({lum_unselected:.1f}) + 45"
        )
        assert lum_manual - lum_unselected >= 45.0, (
            f"Expected manual pill luminance ({lum_manual:.1f}) >= unselected ({lum_unselected:.1f}) + 45"
        )

        # Toggling off reverts to plain label and unselected state
        manual_btn.click()
        qapp.processEvents()
        assert manual_btn.property("pillState") == "unselected"
        assert manual_btn.text() == "Connectivity"

        # EditTicketTaxonomyDialog saved manual pill also carries ✓ prefix
        saved_btn = edit_dlg.pill_selector.pill_buttons["symptom.connectivity"]
        assert saved_btn.property("pillState") == "manual"
        assert saved_btn.text() == "✓ Connectivity"
    finally:
        arch_dlg.close()
        arch_dlg.deleteLater()
        edit_dlg.close()
        edit_dlg.deleteLater()
        qapp.processEvents()


def test_ast_zero_sqlite_and_zero_raw_sql_in_popup_chrome_modules():
    repo_root = Path(__file__).resolve().parents[1]
    targets = [
        repo_root / "src" / "ui" / "components" / "backdrop_ripple_painter.py",
        repo_root / "src" / "ui" / "components" / "cyber_popup_chrome.py",
        repo_root / "src" / "ui" / "dialogs" / "settings_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "command_palette_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "quick_tools_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "pii_scrubber_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "edit_ticket_dialog.py",
        repo_root / "src" / "ui" / "dialogs" / "m365_help_dialog.py",
        repo_root / "src" / "ui" / "m365" / "company_context_panel.py",
        repo_root / "src" / "ui" / "m365" / "live_readiness_widgets.py",
    ]
    raw_sql_re = re.compile(
        r"\b(?:SELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+|INSERT\s+INTO\s+\w+\s*\(|UPDATE\s+\w+\s+SET|DELETE\s+FROM\s+\w+|CREATE\s+TABLE)\b",
        re.IGNORECASE,
    )

    for path in targets:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "") != "sqlite3", f"Forbidden sqlite3 import in {path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL string found in {path}: {node.value!r}"
