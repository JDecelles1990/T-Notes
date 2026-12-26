"""Comprehensive offline tests for 7-Tab Tech Quick-Tools, Decoders, Network/DNS, Mail Headers, Error Lookup, Command Library, Help & Detached Parity."""

from __future__ import annotations

import ast
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import time

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit
import pytest

from src.core.quick_tools_command_library import (
    BUILTIN_READONLY_COMMANDS,
    CommandTemplate,
    filter_commands,
    format_command_learning_guide,
    parse_custom_commands_json,
    render_command_template,
    serialize_custom_commands_json,
)
from src.core.quick_tools_decoders import (
    auto_detect_and_decode,
    compute_hashes_text,
    convert_timestamp,
    decode_base64,
    decode_jwt,
    defang_ioc,
    encode_base64,
    refang_ioc,
    unwrap_safelink_or_redirect,
)
from src.core.quick_tools_dictionary import (
    BUILTIN_DICTIONARY,
    DICTIONARY_CATEGORIES,
    format_dictionary_example,
    format_dictionary_explanation,
    format_dictionary_note,
    get_dictionary_entry,
    search_dictionary,
)
from src.core.quick_tools_error_catalog import (
    BUILTIN_ERROR_CATALOG,
    format_error_entry_note,
    format_error_learning_guide,
    search_error_catalog,
)
from src.core.quick_tools_help import QUICK_TOOLS_HELP_TABS, build_quick_tools_help_html
from src.core.quick_tools_mail_headers import (
    analyze_email_headers,
    format_mail_header_summary,
)
from src.core.quick_tools_network import (
    calculate_ipv4_subnet,
    normalize_mac,
    parse_ping_output,
    validate_probe_host,
    validate_tcp_port,
)
from src.services.network_probe_service import NetworkProbeService
from src.services.tech_tools_service import TechToolsService
from src.ui.dialogs import quick_tools_tabs as qtt_mod
from src.ui.dialogs.quick_tools_dialog import QuickToolsDialog
from src.ui.dialogs.quick_tools_help_dialog import QuickToolsHelpDialog
from test_ui_integration import main_window  # noqa: F401


def _make_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()).decode().rstrip("=")
    bod = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"{hdr}.{bod}.c2lnbmF0dXJl"


def _pump_until(predicate, timeout_sec: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    QCoreApplication.processEvents()
    assert predicate(), "Timed out waiting for async probe"


def test_decoders_core_all_modes() -> None:
    # Base64 & PowerShell UTF-16LE -EncodedCommand
    b64 = encode_base64("Hello T-Notes")
    assert decode_base64(b64) == "Hello T-Notes"
    assert decode_base64(b64.rstrip("=")) == "Hello T-Notes"

    ps_b64 = encode_base64("Get-Date", ps_utf16le=True)
    assert decode_base64(ps_b64, ps_utf16le=True) == "Get-Date"
    auto_ps = auto_detect_and_decode(ps_b64)
    assert "PowerShell" in auto_ps.detected_kind
    assert auto_ps.decoded_text == "Get-Date"

    # JWT valid & expired
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    future_exp = int((now + timedelta(hours=2)).timestamp())
    past_exp = int((now - timedelta(hours=2)).timestamp())
    tok_valid = _make_jwt(
        {
            "tid": "11111111-1111-4111-8111-111111111111",
            "oid": "22222222-2222-4222-8222-222222222222",
            "upn": "alice@contoso.com",
            "scp": "User.Read",
            "iat": int(now.timestamp()) - 60,
            "exp": future_exp,
        }
    )
    jwt_ok = decode_jwt(tok_valid, now_utc=now)
    assert jwt_ok.is_expired is False
    assert "VALID" in jwt_ok.expiry_badge
    assert jwt_ok.highlights["upn"] == "alice@contoso.com"

    tok_exp = _make_jwt({"exp": past_exp, "upn": "bob@contoso.com"})
    jwt_exp = decode_jwt(tok_exp, now_utc=now)
    assert jwt_exp.is_expired is True
    assert "EXPIRED" in jwt_exp.expiry_badge

    auto_jwt = auto_detect_and_decode(tok_valid, now_utc=now)
    assert "JWT" in auto_jwt.detected_kind

    # SafeLinks & Proofpoint unwrap + Defang/Refang
    sl = "https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.com%2Flogin%3Fa%3D1&data=05"
    uw = unwrap_safelink_or_redirect(sl)
    assert uw.was_wrapped is True
    assert uw.provider == "Outlook SafeLinks"
    assert uw.unwrapped_url == "https://example.com/login?a=1"

    pp = "https://urldefense.com/v3/__https://evil.example/path__;!!abc!"
    uw_pp = unwrap_safelink_or_redirect(pp)
    assert uw_pp.was_wrapped is True
    assert uw_pp.unwrapped_url == "https://evil.example/path"

    defanged = defang_ioc("https://phish.example/a?u=bob@example.com")
    assert "hxxps://" in defanged and "[.]" in defanged and "[@]" in defanged
    assert refang_ioc(defanged) == "https://phish.example/a?u=bob@example.com"

    # Timestamps: Unix s/ms, AD FILETIME, Never expires
    ts_s = convert_timestamp("1700000000")
    assert ts_s.utc_iso == "2023-11-14T22:13:20Z"
    assert convert_timestamp("1700000000000").utc_iso == "2023-11-14T22:13:20Z"
    ts_ft = convert_timestamp(str(ts_s.windows_filetime))
    assert ts_ft.utc_iso == "2023-11-14T22:13:20Z"
    assert convert_timestamp("9223372036854775807").utc_iso == "Never expires"
    assert convert_timestamp("0").utc_iso == "Never expires"

    # Hashes
    h = compute_hashes_text("abc")
    assert h["sha256"].startswith("ba7816bf8f01cfea")
    assert len(h["sha1"]) == 40
    assert len(h["md5"]) == 32


def test_network_math_validators_and_mocked_probes() -> None:
    s24 = calculate_ipv4_subnet("192.168.10.42/24")
    assert s24.network == "192.168.10.0"
    assert s24.broadcast == "192.168.10.255"
    assert s24.usable_hosts == 254
    assert "Private" in s24.scope

    s_mask = calculate_ipv4_subnet("10.0.0.5 255.255.252.0")
    assert s_mask.prefix_length == 22
    assert s_mask.usable_hosts == 1022

    s31 = calculate_ipv4_subnet("10.1.1.0/31")
    assert s31.usable_hosts == 2
    s32 = calculate_ipv4_subnet("8.8.8.8/32")
    assert s32.usable_hosts == 1
    assert "Public" in s32.scope

    cgnat = calculate_ipv4_subnet("100.64.10.5/24")
    assert "CGNAT" in cgnat.scope

    mac = normalize_mac("aabb.ccdd.eeff")
    assert mac.colon == "AA:BB:CC:DD:EE:FF"
    assert mac.hyphen == "AA-BB-CC-DD-EE-FF"
    assert mac.cisco_dot == "aabb.ccdd.eeff"
    assert mac.is_locally_administered is True
    assert mac.is_multicast is False

    # Validators reject injection
    assert validate_probe_host("https://portal.example.com/path") == "portal.example.com"
    assert validate_tcp_port("443") == 443
    with pytest.raises(ValueError):
        validate_probe_host("example.com; whoami")
    with pytest.raises(ValueError):
        validate_probe_host("bad host")
    with pytest.raises(ValueError):
        validate_tcp_port(70000)

    # Ping parser EN & FR
    en_ping = "Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),\nMinimum = 10ms, Maximum = 20ms, Average = 15ms"
    st_en = parse_ping_output(en_ping)
    assert st_en.sent == 4 and st_en.received == 4 and st_en.avg_ms == 15

    fr_ping = "Paquets : Envoyés = 4, Reçus = 3, Perdus = 1 (perte 25%),\nMinimum = 12ms, Maximum = 30ms, Moyenne = 18ms"
    st_fr = parse_ping_output(fr_ping)
    assert st_fr.sent == 4 and st_fr.received == 3 and st_fr.loss_percent == 25 and st_fr.avg_ms == 18

    # Mocked NetworkProbeService (zero live network traffic)
    calls: list[list[str]] = []

    def _fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if cmd[0] == "ping":
            return subprocess.CompletedProcess(cmd, 0, stdout=fr_ping, stderr="")
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout='Server: dns.local\nAddress: 1.1.1.1\ncontoso.com\ttext = "v=spf1 include:spf.protection.outlook.com -all"\n',
            stderr="",
        )

    class _DummySock:
        def close(self) -> None:
            pass

    svc = NetworkProbeService(
        subprocess_runner=_fake_run,
        socket_connector=lambda _addr, timeout=2.5: _DummySock(),
    )
    dns_res = svc.run_dns_lookup("contoso.com", "SPF")
    assert any("v=spf1" in r for r in dns_res.records)
    dmarc_res = svc.run_dns_lookup("contoso.com", "DMARC")
    assert dmarc_res.query_name == "_dmarc.contoso.com"
    dkim_res = svc.run_dns_lookup("contoso.com", "DKIM", dkim_selector="selector1")
    assert dkim_res.query_name == "selector1._domainkey.contoso.com"

    tcp_res = svc.check_tcp_port("contoso.com", 443)
    assert tcp_res.is_open is True
    ping_res = svc.run_ping("10.0.0.1", count=4)
    assert ping_res.reachable is True and ping_res.stats.avg_ms == 18
    assert all(c[0] in ("ping", "nslookup") for c in calls)


def test_mail_headers_error_catalog_and_command_library() -> None:
    raw_headers = (
        "Received: from edge2.outlook.com by mbx.contoso.com with ESMTPS; Mon, 01 Jun 2026 12:01:30 +0000\n"
        "Received: from mail.sender.example by edge1.outlook.com with ESMTPS; Mon, 01 Jun 2026 12:00:00 +0000\n"
        "Authentication-Results: spf=pass dkim=fail dmarc=fail compauth=fail arc=none\n"
        "X-Forefront-Antispam-Report: CIP:203.0.113.10;CTRY:US;SCL:5;BCL:0;SFV:SPM\n"
        "From: CEO <ceo@contoso.com>\n"
        "Return-Path: <bounce@spoof.example>\n"
        "Reply-To: attacker@evil.example\n"
        "Subject: Urgent Wire\n"
    )
    rep = analyze_email_headers(raw_headers)
    assert rep.auth_verdicts["SPF"].status == "pass"
    assert rep.auth_verdicts["DKIM"].status == "fail"
    assert rep.auth_verdicts["DMARC"].status == "fail"
    assert rep.antispam_fields["SCL"] == "5"
    assert rep.originating_ip == "203.0.113.10"
    assert len(rep.spoofing_warnings) == 2
    assert len(rep.hops) == 2
    assert rep.hops[1].delay_seconds == 90.0
    assert rep.hops[1].severity == "critical"
    assert "Analyse d'en-têtes" in format_mail_header_summary(rep, language="fr")
    assert "Email Header Analysis" in format_mail_header_summary(rep, language="en")

    # Error catalog
    assert len(BUILTIN_ERROR_CATALOG) >= 60
    for entry in BUILTIN_ERROR_CATALOG:
        assert len(entry.when_seen.strip()) >= 20, f"Missing when_seen for {entry.code}"
        assert len(entry.example.strip()) >= 20, f"Missing example for {entry.code}"
    exact = search_error_catalog("AADSTS53003")
    assert exact and exact[0].code == "AADSTS53003"
    assert "Signification" in format_error_entry_note(exact[0], language="fr")
    assert "When & Where" in format_error_learning_guide(exact[0], language="en")
    assert "Quand et où" in format_error_learning_guide(exact[0], language="fr")
    assert search_error_catalog("lockout", category="Event ID")

    # Command library: read-only, learning guides, placeholder render, custom JSON round-trip
    assert len(BUILTIN_READONLY_COMMANDS) >= 60
    for cmd in BUILTIN_READONLY_COMMANDS:
        assert len(cmd.when_to_use.strip()) >= 20, f"Missing when_to_use for {cmd.id}"
        assert len(cmd.example.strip()) >= 20, f"Missing example for {cmd.id}"
    assert "When to Use" in format_command_learning_guide(BUILTIN_READONLY_COMMANDS[0], language="en")
    assert "Quand utiliser" in format_command_learning_guide(BUILTIN_READONLY_COMMANDS[0], language="fr")
    rendered = render_command_template(
        "Get-MgUser -UserId '{UPN}'",
        {"UPN": "alice@contoso.com"},
    )
    assert rendered == "Get-MgUser -UserId 'alice@contoso.com'"
    custom = [
        CommandTemplate(
            "c1",
            "Custom Quota",
            "Custom",
            "PowerShell",
            "Get-SPOUser '{UPN}'",
            "Check SPO",
            is_custom=True,
            when_to_use="Use when a user hits OneDrive storage warnings.",
            example="Get-SPOUser 'alice@contoso.com'",
        )
    ]
    raw_json = serialize_custom_commands_json(custom)
    loaded_custom = parse_custom_commands_json(raw_json)
    assert loaded_custom[0].title == "Custom Quota"
    assert loaded_custom[0].when_to_use == "Use when a user hits OneDrive storage warnings."
    assert loaded_custom[0].example == "Get-SPOUser 'alice@contoso.com'"
    assert parse_custom_commands_json("{bad json") == []
    assert filter_commands(custom, category="Custom", shell="PowerShell") == loaded_custom

    # Help HTML for all 8 tabs in EN/FR & dark/light (rich content + examples + shortcuts)
    assert len(QUICK_TOOLS_HELP_TABS) == 8
    for key, _, _ in QUICK_TOOLS_HELP_TABS:
        for lang in ("en", "fr"):
            for mode in ("dark", "light"):
                html = build_quick_tools_help_html(key, language=lang, theme_mode=mode)
                assert len(html) > 900, f"Help too short: {key}/{lang}/{mode}"
                assert "<code>" in html and "<pre>" in html, f"Missing examples: {key}/{lang}/{mode}"
                assert "Ctrl+1" in html and "Ctrl+8" in html and "F11" in html, f"Missing shortcuts: {key}/{lang}/{mode}"


def test_expanded_entity_extraction_preserves_existing_counts() -> None:
    assert sum(len(v) for v in TechToolsService.extract_entities("User user@contoso.com on 10.2.3.4").values()) == 2
    assert sum(len(v) for v in TechToolsService.extract_entities("bob@contoso.com").values()) == 1

    tok = _make_jwt({"upn": "alice@contoso.com", "tid": "11111111-1111-4111-8111-111111111111"})
    sample = (
        f"Error AADSTS53003 HRESULT 0x80070005 NDR 5.7.1 Event ID 4625 "
        f"IP 10.5.1.1 MAC aa:bb:cc:dd:ee:ff JWT {tok}"
    )
    ent = TechToolsService.extract_entities(sample)
    assert "AADSTS53003" in ent["error_codes"]
    assert "0x80070005" in ent["error_codes"]
    assert "5.7.1" in ent["error_codes"]
    assert "5.1.1" not in ent["error_codes"]  # must NOT false-match inside IPv4 10.5.1.1
    assert ent["event_ids"] == ["4625"]
    assert ent["macs"] == ["AA:BB:CC:DD:EE:FF"]
    assert ent["jwts"] == [tok]
    assert ent["ips"] == ["10.5.1.1"]


def test_quick_tools_7_tabs_help_routing_themes_and_detached_parity(
    main_window,
    qapp: QApplication,
    monkeypatch,
) -> None:
    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    tok = _make_jwt({"upn": "alice@contoso.com", "exp": 4102444800})
    main_ed.setPlainText(
        f"Ticket for alice@contoso.com AADSTS53003 192.168.10.25 {tok}"
    )

    dlg = main_window._open_quick_tools(show_modal=False)
    try:
        assert dlg.tabs.count() == 8
        assert dlg.tabs.tabText(7) == "📚Dictionary"
        assert bool(dlg.windowState() & Qt.WindowState.WindowMaximized)

        # Animated gradient text installed on labels/buttons, NOT on monospace inputs/outputs
        assert getattr(dlg.tab_decoders.txt_input, "_cyber_input_text_fx", None) is None
        assert getattr(dlg.tab_decoders.txt_output, "_cyber_input_text_fx", None) is None
        assert getattr(dlg.tab_commands.txt_cmd_rendered, "_cyber_input_text_fx", None) is None
        assert all(
            getattr(w, "_cyber_input_text_fx", None) is None
            for w in dlg.findChildren(QLineEdit) + dlg.findChildren(QPlainTextEdit)
        )

        # All 7 tabs expose a visible Help button & HelpDialog renders all 7 tabs EN/FR
        for idx, btn in enumerate(
            (
                dlg.btn_help_entities,
                dlg.btn_help_generators,
                dlg.tab_decoders.btn_help,
                dlg.tab_network.btn_help,
                dlg.tab_mail_headers.btn_help,
                dlg.tab_error_catalog.btn_help,
                dlg.tab_commands.btn_help,
                dlg.tab_dictionary.btn_help,
            )
        ):
            dlg.tabs.setCurrentIndex(idx)
            QCoreApplication.processEvents()
            assert btn.isVisibleTo(dlg)

        help_dlg = QuickToolsHelpDialog("network", language="fr", theme_mode="dark", parent=dlg)
        try:
            assert "Réseau" in help_dlg.help_browser.toPlainText()
            help_dlg.apply_theme("light")
            assert len(help_dlg.help_browser.toPlainText()) > 80
        finally:
            help_dlg.close()
            help_dlg.deleteLater()

        # Cross-tab routing from Tab 1
        dlg.tabs.setCurrentIndex(0)
        for row in range(dlg.entity_list.count()):
            if "AADSTS53003" in dlg.entity_list.item(row).text():
                dlg.entity_list.setCurrentRow(row)
                break
        dlg.btn_route_entity.click()
        assert dlg.tabs.currentIndex() == 5
        assert "AADSTS53003" in dlg.tab_error_catalog.txt_detail.toPlainText()

        dlg.tabs.setCurrentIndex(0)
        for row in range(dlg.entity_list.count()):
            if "192.168.10.25" in dlg.entity_list.item(row).text():
                dlg.entity_list.setCurrentRow(row)
                break
        dlg.btn_route_entity.click()
        assert dlg.tabs.currentIndex() == 3
        assert dlg.tab_network.txt_probe_host.text() == "192.168.10.25"

        dlg.tabs.setCurrentIndex(0)
        for row in range(dlg.entity_list.count()):
            if tok[:16] in dlg.entity_list.item(row).text():
                dlg.entity_list.setCurrentRow(row)
                break
        dlg.btn_route_entity.click()
        assert dlg.tabs.currentIndex() == 2
        assert "VALID" in dlg.tab_decoders.lbl_detected_badge.text()

        # Insert FR-CA summary + single-step undo + non-elided language combo check
        orig_text = main_ed.toPlainText()
        dlg.cmb_insert_lang.setCurrentIndex(1)  # FR-CA
        QCoreApplication.processEvents()
        assert dlg.cmb_insert_lang.width() >= 90
        assert dlg.cmb_insert_lang.view().textElideMode() == Qt.TextElideMode.ElideNone
        from PySide6.QtWidgets import QStyle, QStyleOptionComboBox
        opt = QStyleOptionComboBox()
        dlg.cmb_insert_lang.initStyleOption(opt)
        edit_rect = dlg.cmb_insert_lang.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxEditField, dlg.cmb_insert_lang
        )
        arrow_rect = dlg.cmb_insert_lang.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxArrow, dlg.cmb_insert_lang
        )
        avail_w = (arrow_rect.left() - 2 if arrow_rect.isValid() and arrow_rect.left() > edit_rect.left() else edit_rect.right() - 3) - (edit_rect.left() + 3)
        assert dlg.cmb_insert_lang.fontMetrics().elidedText("FR-CA", Qt.TextElideMode.ElideRight, max(10, avail_w)) == "FR-CA"
        dlg.tab_decoders.btn_insert_out.click()
        QCoreApplication.processEvents()
        assert "[Décodeur —" in main_ed.toPlainText()
        main_ed.undo()
        QCoreApplication.processEvents()
        assert main_ed.toPlainText() == orig_text

        # Tab 6 & Tab 7 learning boxes update live with language & selection
        dlg.tabs.setCurrentIndex(5)
        dlg.tab_error_catalog.lookup_code("AADSTS53003")
        assert "Quand et où" in dlg.tab_error_catalog.txt_error_guide.toPlainText()
        assert "Conditional Access" in dlg.tab_error_catalog.txt_error_guide.toPlainText()
        dlg.cmb_insert_lang.setCurrentIndex(0)  # EN
        QCoreApplication.processEvents()
        assert "When & Where" in dlg.tab_error_catalog.txt_error_guide.toPlainText()

        dlg.tabs.setCurrentIndex(6)
        assert "When to Use This Command:" in dlg.tab_commands.txt_cmd_guide.toPlainText()
        assert len(dlg.tab_commands.txt_cmd_guide.toPlainText()) > 60
        dlg.cmb_insert_lang.setCurrentIndex(1)  # FR-CA
        QCoreApplication.processEvents()
        assert "Quand utiliser cette commande" in dlg.tab_commands.txt_cmd_guide.toPlainText()

        # Custom Command Add/Persist via SettingsService (including when_to_use)
        def _fake_add_exec(self_editor):
            self_editor.txt_title.setText("My Saved Read-Only Check")
            self_editor.txt_when_to_use.setText("Use when verifying user OneDrive quotas.")
            self_editor.txt_template.setPlainText("Get-MgUser -UserId '{UPN}'")
            return 1

        monkeypatch.setattr(qtt_mod.CustomCommandEditorDialog, "exec", _fake_add_exec)
        dlg.tabs.setCurrentIndex(6)
        dlg.tab_commands.add_custom_command()
        saved_custom = main_window.settings_service.get_quick_tools_custom_commands()
        assert any(
            c.title == "My Saved Read-Only Check"
            and c.when_to_use == "Use when verifying user OneDrive quotas."
            for c in saved_custom
        )

        # Tab 8: 📚Dictionary live lookup, related-term jump, EN/FR switch & 1-step undo
        dlg.tabs.setCurrentIndex(7)
        dlg.tab_dictionary.lookup_term("SPF")
        assert "Sender Policy Framework" in dlg.tab_dictionary.lbl_term_header.text()
        assert "v=spf1" in dlg.tab_dictionary.txt_example.toPlainText()
        assert "Explication détaillée" in dlg.tab_dictionary.txt_explanation.toPlainText()
        dlg.cmb_insert_lang.setCurrentIndex(0)  # EN
        QCoreApplication.processEvents()
        assert "In-Depth Explanation" in dlg.tab_dictionary.txt_explanation.toPlainText()
        assert len(dlg.tab_dictionary._related_buttons) >= 2
        dlg.tab_dictionary._related_buttons[0].click()
        assert "DKIM" in dlg.tab_dictionary.lbl_term_header.text()
        pre_dict_text = main_ed.toPlainText()
        dlg.tab_dictionary.btn_insert.click()
        QCoreApplication.processEvents()
        assert "[DKIM —" in main_ed.toPlainText()
        main_ed.undo()
        QCoreApplication.processEvents()
        assert main_ed.toPlainText() == pre_dict_text
        dlg.cmb_insert_lang.setCurrentIndex(1)  # Restore FR-CA

        # Light theme smoke
        dlg.apply_theme("light")
        assert dlg.tab_decoders is not None
        assert dlg.tab_dictionary is not None
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()

    # Detached Window 1:1 parity sees persisted custom command & all 7 tabs
    main_window.create_new_tab()
    det_ed = main_window._get_active_editor()
    det_ed.setPlainText("Detached host 10.10.20.30")
    det_win = main_window.detach_active_ticket(det_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()

    det_dlg = det_win._open_quick_tools(show_modal=False)
    try:
        assert det_dlg.tabs.count() == 8
        assert det_dlg.tabs.tabText(7) == "📚Dictionary"
        assert any(c.title == "My Saved Read-Only Check" for c in det_dlg.tab_commands._custom_commands)
        # Delete custom command from Detached persists back to SettingsService
        det_dlg.tab_commands.cmb_category.setCurrentText("Custom")
        det_dlg.tab_commands.delete_custom_command()
        assert main_window.settings_service.get_quick_tools_custom_commands() == []
    finally:
        det_dlg.close()
        det_dlg.deleteLater()
        QCoreApplication.processEvents()


def test_independent_nonmodal_3_window_interaction_and_copy_paste(
    main_window,
    qapp: QApplication,
) -> None:
    main_window.show()
    QCoreApplication.processEvents()
    main_ed = main_window._get_active_editor()
    main_ed.setPlainText("Initial user alice@contoso.com")

    # Default _open_quick_tools() is now NON-MODAL and returns immediately
    dlg = main_window._open_quick_tools()
    try:
        assert dlg.isModal() is False
        assert dlg.windowModality() == Qt.WindowModality.NonModal
        assert dlg.parent() is None
        assert dlg.windowType() == Qt.WindowType.Window
        assert (dlg.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Window
        assert dlg.btn_refresh_note.isVisibleTo(dlg)

        # Clicking Help opens an independent non-modal Help window
        dlg.btn_help_entities.click()
        QCoreApplication.processEvents()
        help_dlg = dlg._help_dialog
        assert help_dlg is not None
        assert help_dlg.isVisible()
        assert help_dlg.isModal() is False
        assert help_dlg.windowModality() == Qt.WindowModality.NonModal
        assert help_dlg.parent() is None
        assert help_dlg.windowType() == Qt.WindowType.Window
        assert (help_dlg.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Window

        # Clicking Help on another tab reuses the SAME open Help window
        dlg.tabs.setCurrentIndex(3)
        dlg.tab_network.btn_help.click()
        QCoreApplication.processEvents()
        assert dlg._help_dialog is help_dlg
        assert "Network" in help_dlg.help_browser.toPlainText()

        # Copy from Help -> Paste into Quick-Tools Decoders input
        cb = QApplication.clipboard()
        assert cb is not None
        cursor = help_dlg.help_browser.textCursor()
        cursor.movePosition(cursor.MoveOperation.Start)
        cursor.movePosition(cursor.MoveOperation.EndOfWord, cursor.MoveMode.KeepAnchor)
        help_dlg.help_browser.setTextCursor(cursor)
        help_dlg.help_browser.copy()
        copied = cb.text()
        assert copied

        dlg.tabs.setCurrentIndex(2)
        dlg.tab_decoders.txt_input.clear()
        dlg.tab_decoders.txt_input.paste()
        assert dlg.tab_decoders.txt_input.toPlainText() == copied

        # Edit T-Notes directly while BOTH Quick-Tools and Help stay open
        main_ed.setPlainText("Updated ticket AADSTS53003 bob@fabrikam.example")
        dlg.tabs.setCurrentIndex(0)
        dlg.btn_refresh_note.click()
        QCoreApplication.processEvents()
        rows = [dlg.entity_list.item(i).text() for i in range(dlg.entity_list.count())]
        assert any("AADSTS53003" in r for r in rows)
        assert any("bob@fabrikam.example" in r for r in rows)

        # Switch to a second ticket tab in T-Notes and insert from Quick-Tools -> lands in active tab
        main_window.create_new_tab()
        second_ed = main_window._get_active_editor()
        second_ed.setPlainText("SECOND TAB: ")
        dlg.tab_decoders.txt_output.setPlainText("DECODED_VALUE")
        dlg.tab_decoders.btn_insert_out.click()
        QCoreApplication.processEvents()
        assert "DECODED_VALUE" in second_ed.toPlainText()
        assert "DECODED_VALUE" not in main_ed.toPlainText()

        # Closing Quick-Tools cleanly closes & disposes its Help window too
        dlg.close()
        QCoreApplication.processEvents()
        assert dlg._help_dialog is None
        try:
            assert not help_dlg.isVisible()
        except RuntimeError:
            pass  # Already deleted via deleteLater()
    finally:
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.processEvents()

    # Detached Window 1:1 parity: independent non-modal Quick-Tools + Help
    det_win = main_window.detach_active_ticket(second_ed.scratchpad_id)
    assert det_win is not None
    det_win.show()
    QCoreApplication.processEvents()
    det_dlg = det_win._open_quick_tools()
    try:
        assert det_dlg.isModal() is False
        assert det_dlg.parent() is None
        assert bool(det_dlg.windowFlags() & Qt.WindowType.Window)
        det_dlg.btn_help_entities.click()
        QCoreApplication.processEvents()
        assert det_dlg._help_dialog is not None
        assert det_dlg._help_dialog.isModal() is False
        assert det_dlg._help_dialog.parent() is None
    finally:
        det_dlg.close()
        det_dlg.deleteLater()
        QCoreApplication.processEvents()


def test_audited_dictionary_depth_uniqueness_and_coverage() -> None:
    assert len(BUILTIN_DICTIONARY) >= 120
    seen_terms: set[str] = set()
    valid_cats = set(DICTIONARY_CATEGORIES[1:])

    for entry in BUILTIN_DICTIONARY:
        key = entry.term.lower()
        assert key not in seen_terms, f"Duplicate dictionary term: {entry.term}"
        seen_terms.add(key)
        assert entry.category in valid_cats, f"Invalid category on {entry.term}: {entry.category}"
        assert entry.where_in_tool.strip(), f"Missing where_in_tool: {entry.term}"
        assert len(entry.plain_explanation.strip()) >= 80, f"Shallow explanation: {entry.term}"
        assert len(entry.how_it_works.strip()) >= 60, f"Shallow how_it_works: {entry.term}"
        assert len(entry.explained_example.strip()) >= 80, f"Shallow example: {entry.term}"
        assert "In-Depth Explanation" in format_dictionary_explanation(entry, language="en")
        assert "Explication détaillée" in format_dictionary_explanation(entry, language="fr")
        assert "Explained Real-World Example" in format_dictionary_example(entry, language="en")
        assert "Exemple expliqué" in format_dictionary_example(entry, language="fr")
        assert entry.term in format_dictionary_note(entry, language="en")
        for rel in entry.related_terms:
            assert get_dictionary_entry(rel) is not None, f"Unresolved related term '{rel}' in '{entry.term}'"

    must_exist = (
        "UPN", "GUID", "JWT", "SPF", "DKIM", "DMARC", "ARC", "CompAuth", "SCL", "BCL",
        "SFV", "CIP", "DBEB", "NDR", "CIDR", "OUI", "LAA", "CGNAT", "APIPA", "PTR",
        "RTT", "FILETIME", "CSPRNG", "UTF-16LE", "AADSTS", "HRESULT", "NTSTATUS", "PRT",
        "PHS", "Kerberos", "TGT", "SPN", "NTLM", "SYSVOL", "GPO", "TPM", "BitLocker",
        "KQL", "IOC", "Defang", "BEC", "WAF", "WinHTTP", "WinRM",
    )
    for token in must_exist:
        assert search_dictionary(token), f"Missing dictionary search hit for audited term '{token}'"


def test_ast_layer_boundaries_extended_quick_tools() -> None:
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\s+(?:\*|[\w.,`\"\[\]\s]+)\s+FROM\s+[\w`\"\[\]]+"
        r"|\bINSERT\s+INTO\s+\w+\s*(?:\(|VALUES|SELECT)"
        r"|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b",
        re.IGNORECASE | re.DOTALL,
    )
    core_and_svc = (
        "src/core/quick_tools_decoders.py",
        "src/core/quick_tools_network.py",
        "src/core/quick_tools_mail_headers.py",
        "src/core/quick_tools_error_catalog.py",
        "src/core/quick_tools_command_library.py",
        "src/core/quick_tools_dictionary_types.py",
        "src/core/quick_tools_dictionary_identity_mail.py",
        "src/core/quick_tools_dictionary_net_win_sec.py",
        "src/core/quick_tools_dictionary.py",
        "src/core/quick_tools_help.py",
        "src/services/network_probe_service.py",
        "src/services/tech_tools_service.py",
    )
    ui_files = (
        "src/ui/dialogs/quick_tools_dialog.py",
        "src/ui/dialogs/quick_tools_tabs.py",
        "src/ui/dialogs/quick_tools_help_dialog.py",
    )
    for rel in core_and_svc + ui_files:
        src = (root / rel).read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", rel
                    if rel in core_and_svc:
                        assert not alias.name.startswith("PySide6"), rel
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("sqlite3"), rel
                if rel in core_and_svc:
                    assert not node.module.startswith("PySide6"), rel
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL in {rel}: {node.value!r}"
