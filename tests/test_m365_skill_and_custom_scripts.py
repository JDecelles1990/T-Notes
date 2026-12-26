"""Tests for bundled M365 scripting skill, pure validator, version history, custom .ps1 scripts, and Main/Detached 1:1 parity."""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re
import shutil

import pytest
from PySide6.QtCore import Qt

from src.core.m365_custom_script_validator import (
    OFFICIAL_M365_OPERATION_CATEGORIES,
    compute_skill_unified_diff,
    slugify_script_id,
    validate_custom_m365_ps1,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.m365_custom_script_repository import M365CustomScriptRepository
from src.repositories.m365_skill_repository import M365SkillRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.image_service import ImageService
from src.services.m365_company_service import synthetic_directory
from src.services.m365_context_service import CompanyContextService
from src.services.m365_custom_script_service import M365CustomScriptService
from src.services.m365_execution_service import M365ExecutionService
from src.services.m365_skill_service import DEFAULT_BUNDLED_SKILL_PATH, M365SkillService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.m365.add_script_dialog import AddM365ScriptDialog
from src.ui.m365.skill_editor_dialog import M365SkillEditorDialog
from src.ui.main_window import TechPadMainWindow


def _extract_skill_templates(skill_text: str) -> list[str]:
    """Extract fenced ```powershell blocks containing ABI v1 param(...) blocks."""
    blocks = re.findall(r"```powershell\n(.*?)```", skill_text, re.DOTALL)
    return [b for b in blocks if "Set-StrictMode" in b and "operation_outcome" in b]


def _build_isolated_db(tmp_path: Path, name: str = "skill_test.db") -> DatabaseManager:
    db = DatabaseManager(tmp_path / name)
    init_database(db)
    return db


# ---------------------------------------------------------------------------
# 1. Bundled Skill Verification
# ---------------------------------------------------------------------------


def test_bundled_skill_frontmatter_contract_categories_and_templates():
    assert DEFAULT_BUNDLED_SKILL_PATH.is_file()
    raw = DEFAULT_BUNDLED_SKILL_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "SKILL.md must be UTF-8 without BOM"
    text = raw.decode("utf-8")
    assert "\r\n" not in text, "SKILL.md must use LF line endings"

    # YAML frontmatter check
    fm_match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert fm_match is not None, "SKILL.md must begin with YAML frontmatter"
    frontmatter = fm_match.group(1)
    assert "name: tnotes-m365-powershell-launcher" in frontmatter
    assert "description:" in frontmatter

    # Contract baseline & all 11 official category IDs
    assert "tnotes.m365 / 0.3.0" in text
    for cat_id, display_name, _icon in OFFICIAL_M365_OPERATION_CATEGORIES:
        assert f"`{cat_id}`" in text, f"Missing category ID '{cat_id}' in SKILL.md"
        assert display_name in text, f"Missing category name '{display_name}' in SKILL.md"

    # Both canonical copy-paste templates must pass validator with zero errors and zero warnings
    templates = _extract_skill_templates(text)
    assert len(templates) == 2, f"Expected 2 canonical templates (Graph + EXO), found {len(templates)}"
    graph_tpl, exo_tpl = templates

    graph_res = validate_custom_m365_ps1(graph_tpl, provider="graph")
    assert graph_res.is_valid, f"Graph template failed validation: {graph_res.issues}"
    assert graph_res.issues == [], f"Unexpected Graph template warnings: {graph_res.issues}"

    exo_res = validate_custom_m365_ps1(exo_tpl, provider="exo")
    assert exo_res.is_valid, f"EXO template failed validation: {exo_res.issues}"
    assert exo_res.issues == [], f"Unexpected EXO template warnings: {exo_res.issues}"


# ---------------------------------------------------------------------------
# 2. Pure Validator, Slug & Diff Helper Tests
# ---------------------------------------------------------------------------


def test_validator_accepts_clean_templates_with_deterministic_sha256():
    templates = _extract_skill_templates(DEFAULT_BUNDLED_SKILL_PATH.read_text(encoding="utf-8"))
    graph_tpl = templates[0]

    res1 = validate_custom_m365_ps1(graph_tpl, provider="graph")
    res2 = validate_custom_m365_ps1(graph_tpl.replace("\n", "\r\n"), provider="graph")
    assert res1.is_valid and res2.is_valid
    assert res1.sha256 == res2.sha256
    assert res1.sha256 == hashlib.sha256(graph_tpl.encode("utf-8")).hexdigest()


@pytest.mark.parametrize(
    "bad_line,expected_code",
    [
        ("Set-MgUser -UserId 'x'", "FORBIDDEN_MUTATING_CMDLET"),
        ("Remove-Mailbox -Identity 'x'", "FORBIDDEN_MUTATING_CMDLET"),
        ("New-Mailbox -Name 'x'", "FORBIDDEN_MUTATING_CMDLET"),
        ("Add-MailboxPermission -Identity 'x'", "FORBIDDEN_MUTATING_CMDLET"),
        ("Connect-MgGraph -Scopes 'User.Read.All'", "FORBIDDEN_AUTH_CMDLET"),
        ("Connect-ExchangeOnline", "FORBIDDEN_AUTH_CMDLET"),
        ("Disconnect-MgGraph", "FORBIDDEN_AUTH_CMDLET"),
        ("Read-Host 'Enter password'", "FORBIDDEN_INTERACTIVE_PROMPT"),
        ("Get-Credential", "FORBIDDEN_INTERACTIVE_PROMPT"),
        ("Invoke-Expression 'Get-Date'", "FORBIDDEN_EXECUTION_CMDLET"),
        ("iex 'Get-Date'", "FORBIDDEN_EXECUTION_CMDLET"),
        ("Invoke-MgGraphRequest -Method POST -Uri '/v1.0/users'", "FORBIDDEN_MUTATING_HTTP"),
        ("exit 1", "FORBIDDEN_EXIT"),
    ],
)
def test_validator_rejects_forbidden_constructs(bad_line, expected_code):
    templates = _extract_skill_templates(DEFAULT_BUNDLED_SKILL_PATH.read_text(encoding="utf-8"))
    mutated = templates[0] + f"\n{bad_line}\n"
    res = validate_custom_m365_ps1(mutated, provider="graph")
    assert not res.is_valid
    codes = {i.code for i in res.issues if i.severity == "error"}
    assert expected_code in codes, f"Expected {expected_code} in {res.issues}"


def test_validator_ignores_forbidden_words_inside_comments():
    templates = _extract_skill_templates(DEFAULT_BUNDLED_SKILL_PATH.read_text(encoding="utf-8"))
    commented = (
        "<#\n"
        "Never call Set-MgUser, Remove-Mailbox, Connect-MgGraph, Connect-ExchangeOnline,\n"
        "Read-Host, or Invoke-Expression inside T-Notes scripts.\n"
        "#>\n"
        + templates[0]
        + "\n# Commented out: Set-MgUser -UserId x; Remove-Mailbox; Connect-MgGraph; iex 'bad'\n"
    )
    res = validate_custom_m365_ps1(commented, provider="graph")
    assert res.is_valid, f"Comments caused false positives: {res.issues}"


def test_validator_rejects_missing_param_block_and_envelope_fields():
    res = validate_custom_m365_ps1("Get-MgUser -UserId 'test'", provider="graph")
    assert not res.is_valid
    codes = {i.code for i in res.issues if i.severity == "error"}
    assert "MISSING_PARAM_BLOCK" in codes
    assert "MISSING_CONTRACT_OUTPUT" in codes


def test_slugify_and_unified_diff_helpers():
    taken = {"check_guest_status", "check_guest_status_2"}
    assert slugify_script_id("Check Guest Status!", set()) == "check_guest_status"
    assert slugify_script_id("Check Guest Status!", taken) == "check_guest_status_3"
    assert slugify_script_id("123 Numeric", set()).startswith("s_")

    diff = compute_skill_unified_diff("line1\nold\n", "line1\nnew\n", "v1", "v2")
    assert "--- v1" in diff and "+++ v2" in diff
    assert "-old" in diff and "+new" in diff
    assert compute_skill_unified_diff("same\n", "same\n", "v1", "v2") == "(No differences)"


# ---------------------------------------------------------------------------
# 3. Skill Version History Tests
# ---------------------------------------------------------------------------


def test_skill_version_history_seed_save_diff_restore_reset_and_export(tmp_path):
    db = _build_isolated_db(tmp_path)
    svc = M365SkillService(M365SkillRepository(db))
    try:
        v1 = svc.get_active_skill()
        assert v1.version_number == 1
        assert v1.is_bundled_default is True
        assert v1.change_note == "Bundled Default Skill"

        # No-op if identical content
        assert svc.save_new_version(v1.content, "No change").version_number == 1

        v2 = svc.save_new_version(v1.content + "\n# Custom note v2\n", "Added custom note v2")
        assert v2.version_number == 2
        assert v2.is_bundled_default is False

        v3 = svc.save_new_version(v2.content + "\n# Custom note v3\n", "Added custom note v3")
        assert v3.version_number == 3

        diff_text = compute_skill_unified_diff(v1.content, v3.content, "v1", "v3")
        assert "+# Custom note v2" in diff_text
        assert "+# Custom note v3" in diff_text

        # Restore v1 -> creates v4 while preserving v2 and v3
        v4 = svc.restore_version(1)
        assert v4.version_number == 4
        assert v4.content == v1.content
        assert "Restored from v1" in v4.change_note
        assert [v.version_number for v in svc.list_versions()] == [4, 3, 2, 1]

        # Reset to bundled default -> creates v5
        v5 = svc.reset_to_bundled_default()
        assert v5.version_number == 5
        assert v5.is_bundled_default is True
        assert v5.content == svc.read_bundled_default()

        # Export atomically as UTF-8 without BOM
        dest = tmp_path / "exports" / "tnotes-m365-powershell-SKILL.md"
        exported = svc.export_skill_to_file(dest)
        assert exported == dest and dest.is_file()
        raw = dest.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert raw.decode("utf-8") == v5.content
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 4. Custom .ps1 Script Lifecycle, Integrity & Execution Tests
# ---------------------------------------------------------------------------


def test_custom_script_lifecycle_tamper_detection_and_execution(tmp_path):
    db = _build_isolated_db(tmp_path)
    scripts_root = tmp_path / "custom_m365_scripts"
    svc = M365CustomScriptService(M365CustomScriptRepository(db), custom_scripts_root=scripts_root)
    templates = _extract_skill_templates(DEFAULT_BUNDLED_SKILL_PATH.read_text(encoding="utf-8"))
    graph_tpl = templates[0]
    try:
        # Reject mutating script cleanly: zero files written, zero DB rows
        bad_meta, bad_res = svc.add_custom_script(
            display_name="Unsafe Setter",
            category_id="entra-id",
            provider="graph",
            target_type="user",
            description="Should fail",
            script_content=graph_tpl + "\nSet-MgUser -UserId 'bad'\n",
        )
        assert bad_meta is None and not bad_res.is_valid
        assert svc.list_scripts() == []
        assert not scripts_root.exists() or not any(scripts_root.rglob("*.ps1"))

        # Add valid script -> persists file + DB row under chosen category
        meta, ok_res = svc.add_custom_script(
            display_name="Custom User Check",
            category_id="security",
            provider="graph",
            target_type="user",
            description="Read-only custom user posture check",
            script_content=graph_tpl,
        )
        assert meta is not None and ok_res.is_valid
        script_path = Path(meta.file_path)
        assert script_path.is_file()
        assert script_path == (scripts_root / "security" / f"{meta.script_id}.ps1").resolve()
        assert [m.script_id for m in svc.list_scripts("security")] == [meta.script_id]
        assert svc.list_scripts("intune") == []

        # Integrity check passes before tampering
        ok_int, actual_sha = svc.verify_custom_script_integrity(meta.script_id)
        assert ok_int is True and actual_sha == meta.sha256

        # Execute in isolated offline synthetic worker if pwsh is installed
        ctx_svc = CompanyContextService(synthetic_directory())
        exec_svc = M365ExecutionService(ctx_svc)
        if shutil.which("pwsh") or exec_svc.pwsh_path.is_file():
            outcome = exec_svc.execute_custom_script(svc, meta.script_id)
            assert outcome.status == "success", f"Custom execution failed: {outcome.summary_text}"
            assert "Offline Synthetic Preview" in outcome.summary_text

        # Simulate on-disk tampering -> blocked by SHA-256 verification
        script_path.write_text(graph_tpl + "\n# tampered\n", encoding="utf-8")
        ok_after, reason = svc.verify_custom_script_integrity(meta.script_id)
        assert ok_after is False and "SHA-256 integrity mismatch" in reason

        blocked = exec_svc.execute_custom_script(svc, meta.script_id)
        assert blocked.status == "error"
        assert blocked.result_envelope["errors"][0]["code"] == "CONTRACT_VIOLATION"

        # Delete custom script removes DB row and file cleanly
        assert svc.delete_custom_script(meta.script_id) is True
        assert not script_path.exists()
        assert svc.list_scripts() == []
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 5. Native Qt & Detached Window 1:1 Parity Tests
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_main_window(qapp, tmp_path):
    db_file = tmp_path / "parity_m365.db"
    manager = DatabaseManager(db_file)
    init_database(manager)

    scratch_repo = ScratchpadRepository(manager)
    img_repo = ImageRepository(manager)
    session_repo = SessionRepository(manager)

    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
    )
    yield win, tmp_path
    try:
        if getattr(win, "_detached_window", None) is not None:
            win._detached_window.close()
        win.quit_application()
    finally:
        qapp.removeEventFilter(win)
        win.deleteLater()
        manager.close()


def test_main_and_detached_window_1to1_parity_for_skill_and_custom_scripts(
    isolated_main_window, qapp
):
    win, tmp_path = isolated_main_window
    win.resize(1100, 760)
    win.show()
    qapp.processEvents()

    # Keep Ticket 1 in Main; detach Ticket 2 into DetachedTicketWindow
    win.create_new_tab()
    qapp.processEvents()
    detached = win.detach_active_ticket()
    qapp.processEvents()
    assert detached is not None

    assert win.show_m365_workspace() is True
    assert detached.show_m365_workspace() is True
    qapp.processEvents()

    main_m365 = win.m365_workspace
    det_m365 = detached.m365_workspace
    assert main_m365 is not None and det_m365 is not None

    # All 3 buttons present & wired with identical text in both windows
    for widget in (main_m365, det_m365):
        assert widget.btn_download_skill.text() == "⬇️ Skill"
        assert widget.btn_edit_skill.text() == "📝 Edit Skill"
        assert widget.btn_add_custom_script.text() == "➕ Add .ps1"
        assert widget.skill_service is win.m365_skill_service
        assert widget.custom_script_service is win.m365_custom_script_service

    # Edit & save a new skill version in DetachedTicketWindow -> Main Skill Editor sees it immediately
    main_editor = M365SkillEditorDialog(main_m365.skill_service, parent=main_m365)
    det_editor = M365SkillEditorDialog(det_m365.skill_service, parent=det_m365)
    try:
        main_editor.show()
        det_editor.show()
        qapp.processEvents()
        assert "v1" in main_editor.lbl_active_version.text()

        det_editor.editor.setPlainText(det_editor.editor.toPlainText() + "\n# Detached edit v2\n")
        det_editor.change_note_input.setText("Edited from Detached")
        saved = det_editor.save_new_version()
        qapp.processEvents()
        assert saved is not None and saved.version_number == 2

        assert "v2" in main_editor.lbl_active_version.text()
        assert "Edited from Detached" in main_editor.version_list.item(0).text()
    finally:
        det_editor.close()
        main_editor.close()
        qapp.processEvents()

    # Add a custom .ps1 script in Main via AddM365ScriptDialog -> appears under same Category in BOTH windows
    templates = _extract_skill_templates(DEFAULT_BUNDLED_SKILL_PATH.read_text(encoding="utf-8"))
    graph_tpl = templates[0]

    main_m365._select_navigation_category("entra-id")
    det_m365._select_navigation_category("entra-id")
    qapp.processEvents()

    add_dlg = AddM365ScriptDialog(
        main_m365.custom_script_service,
        parent=main_m365,
        initial_category_id="entra-id",
    )
    try:
        assert add_dlg.category_combo.currentData() == "entra-id"
        add_dlg.display_name_input.setText("Parity Identity Audit")
        add_dlg.description_input.setText("Shared custom script test")
        add_dlg.script_editor.setPlainText(graph_tpl)
        assert add_dlg.btn_save.isEnabled() is False

        val_res = add_dlg.validate_current_script()
        assert val_res.is_valid is True
        assert add_dlg.btn_save.isEnabled() is True

        saved_meta = add_dlg.save_script()
        qapp.processEvents()
        assert saved_meta is not None
        assert Path(saved_meta.file_path).is_relative_to(tmp_path.resolve())
    finally:
        add_dlg.close()

    # Verify custom script appears in BOTH Main and Detached under entra-id
    for widget in (main_m365, det_m365):
        labels = [widget.operation_list.item(i).text() for i in range(widget.operation_list.count())]
        assert any("Parity Identity Audit [Custom]" in lbl for lbl in labels), labels
        assert widget.btn_remove_custom_script.isVisible() is True

    # Built-in script selection MUST hide Remove Custom Script button
    main_m365.enable_synthetic_catalog()
    qapp.processEvents()
    for i in range(main_m365.operation_list.count()):
        item = main_m365.operation_list.item(i)
        if not str(item.data(Qt.UserRole)).startswith("custom:"):
            main_m365.operation_list.setCurrentRow(i)
            break
    qapp.processEvents()
    assert main_m365.btn_remove_custom_script.isVisible() is False

    # Confirm deleting custom script from Detached removes it in Main as well
    assert det_m365.remove_selected_custom_script(f"custom:{saved_meta.script_id}", confirm=False) is True
    qapp.processEvents()
    for widget in (main_m365, det_m365):
        labels = [widget.operation_list.item(i).text() for i in range(widget.operation_list.count())]
        assert not any("Parity Identity Audit [Custom]" in lbl for lbl in labels)


# ---------------------------------------------------------------------------
# 6. Layer Integrity AST Check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/core/m365_custom_script_validator.py",
        "src/ui/m365/skill_editor_dialog.py",
        "src/ui/m365/add_script_dialog.py",
        "src/ui/m365/launcher_widget.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
    ],
)
def test_layer_integrity_zero_sqlite3_or_raw_sql(rel_path):
    root = Path(__file__).resolve().parent.parent
    source = (root / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=rel_path)
    raw_sql_re = re.compile(
        r"\bSELECT\s+[\w\*,\s.]+\s+FROM\s+[a-z_]\w*\b"
        r"|\bINSERT\s+INTO\s+[a-z_]\w*\s*(?:\(|VALUES\b)"
        r"|\bUPDATE\s+[a-z_]\w*\s+SET\s+[a-z_]\w*\s*="
        r"|\bDELETE\s+FROM\s+[a-z_]\w*\b"
        r"|\bCREATE\s+(?:VIRTUAL\s+)?TABLE\b"
        r"|\bPRAGMA\s+\w+\s*=",
        re.IGNORECASE | re.DOTALL,
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.ImportFrom):
            assert node.module != "sqlite3", f"sqlite3 imported in {rel_path}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not raw_sql_re.search(node.value), (
                f"Raw SQL string in {rel_path}: {node.value[:80]!r}"
            )
