"""Tests for categorized ZIP export (current/ & history/<Company>/), Downloads default, and Main/Detached parity."""

from __future__ import annotations

import ast
from datetime import datetime
import json
from pathlib import Path
import posixpath
import re
import zipfile

import pytest
from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog, QMessageBox

from src.core.zip_export import (
    ZIP_CURRENT_FOLDER,
    ZIP_HISTORY_FOLDER,
    ZIP_UNASSIGNED_COMPANY_FOLDER,
    build_categorized_note_zip_path,
    build_default_zip_filename,
    compute_relative_zip_asset_path,
    resolve_default_zip_export_path,
    resolve_history_company_folder,
    resolve_note_zip_dir,
    resolve_note_zip_folder,
    sanitize_company_folder_name,
)
from src.database.connection import DatabaseManager
from src.database.migrations import init_database
from src.repositories.image_repository import ImageRepository
from src.repositories.scratchpad_repository import ScratchpadRepository
from src.repositories.session_repository import SessionRepository
from src.services.backup_service import BackupService
from src.services.image_service import ImageService
from src.services.scratchpad_service import ScratchpadService
from src.services.session_service import SessionService
from src.ui.dialogs.settings_dialog import SettingsDialog
from src.ui.main_window import TechPadMainWindow


def _build_env(tmp_path: Path):
    db_file = tmp_path / "zip_cat_test.db"
    db_manager = DatabaseManager(db_file)
    init_database(db_manager)
    scratch_repo = ScratchpadRepository(db_manager)
    img_repo = ImageRepository(db_manager)
    session_repo = SessionRepository(db_manager)
    img_service = ImageService(img_repo)
    scratch_service = ScratchpadService(scratch_repo, img_service)
    session_service = SessionService(session_repo, scratch_service)
    backup_service = BackupService(
        db_manager=db_manager,
        scratchpad_repo=scratch_repo,
        image_repo=img_repo,
        backup_dir=tmp_path / "backups",
    )
    return db_manager, scratch_repo, img_repo, scratch_service, img_service, session_service, backup_service


def _extract_md_image_targets(md_text: str) -> list[str]:
    return re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md_text)


def _resolve_zip_member(note_zip_path: str, rel_target: str) -> str:
    return posixpath.normpath(posixpath.join(posixpath.dirname(note_zip_path), rel_target))


# ---------------------------------------------------------------------------
# 1. Pure-Python helper unit tests
# ---------------------------------------------------------------------------


def test_resolve_note_zip_folder_and_dir():
    assert resolve_note_zip_folder(False) == ZIP_CURRENT_FOLDER
    assert resolve_note_zip_folder(True) == ZIP_HISTORY_FOLDER

    canonical: dict[str, str] = {}
    # Active note stays strictly flat under current/ regardless of client_name
    assert resolve_note_zip_dir(False, "Acme Corp", canonical) == "current"
    assert resolve_note_zip_dir(False, "", canonical) == "current"
    assert canonical == {}

    # History notes nest under sanitized, case-folded company folders
    assert resolve_note_zip_dir(True, "Acme Corp", canonical) == "history/Acme Corp"
    assert resolve_note_zip_dir(True, "acme corp", canonical) == "history/Acme Corp"
    assert resolve_note_zip_dir(True, "", canonical) == f"history/{ZIP_UNASSIGNED_COMPANY_FOLDER}"
    assert resolve_note_zip_dir(True, None, canonical) == f"history/{ZIP_UNASSIGNED_COMPANY_FOLDER}"


def test_sanitize_company_folder_name_rules():
    assert sanitize_company_folder_name(None) == "Unassigned"
    assert sanitize_company_folder_name("") == "Unassigned"
    assert sanitize_company_folder_name("   \t  ") == "Unassigned"
    assert sanitize_company_folder_name("A/B:C*D?E<F>G|H\"I\\J") == "A B C D E F G H I J"
    assert sanitize_company_folder_name("Corp...") == "Corp"
    assert sanitize_company_folder_name("...Leading Dot") == "Leading Dot"
    assert sanitize_company_folder_name("...") == "Unassigned"
    assert sanitize_company_folder_name("CON") == "CON_client"
    assert sanitize_company_folder_name("nul") == "nul_client"
    assert sanitize_company_folder_name("COM1.txt") == "COM1.txt_client"

    long_name = "X" * 120
    capped = sanitize_company_folder_name(long_name)
    assert len(capped) == 80


def test_resolve_history_company_folder_case_folding():
    canonical: dict[str, str] = {}
    first = resolve_history_company_folder("Acme Corp", canonical)
    second = resolve_history_company_folder("acme corp", canonical)
    third = resolve_history_company_folder("ACME CORP", canonical)
    assert first == second == third == "Acme Corp"
    assert len(canonical) == 1


def test_build_categorized_note_zip_path_dedupe_and_traversal():
    used: set[str] = set()
    p1 = build_categorized_note_zip_path("current", "../INC-100:Bad*Title?", "md", used)
    assert p1.startswith("current/")
    assert ".." not in p1
    assert "\\" not in p1
    assert p1.endswith(".md")

    # Duplicate in same folder gets _2, _3 deterministically
    p2 = build_categorized_note_zip_path("current", "../INC-100:Bad*Title?", "md", used)
    p3 = build_categorized_note_zip_path("current", "../INC-100:Bad*Title?", "md", used)
    assert p2 == p1.replace(".md", "_2.md")
    assert p3 == p1.replace(".md", "_3.md")

    # Same filename in different leaf folders does NOT collide
    h1 = build_categorized_note_zip_path("history/Alpine Ski House", "../INC-100:Bad*Title?", "md", used)
    h2 = build_categorized_note_zip_path("history/Contoso", "../INC-100:Bad*Title?", "md", used)
    assert h1.startswith("history/Alpine Ski House/") and not h1.endswith("_2.md")
    assert h2.startswith("history/Contoso/") and not h2.endswith("_2.md")

    # Case-insensitive duplicate within the same folder still deduplicates safely
    h1_dup = build_categorized_note_zip_path("history/Alpine Ski House", "inc-100_bad_title", "md", used)
    assert h1_dup.endswith("_2.md")


def test_compute_relative_zip_asset_path():
    assert (
        compute_relative_zip_asset_path("current/INC-101_Note.md", "images/shot1.jpg")
        == "../images/shot1.jpg"
    )
    assert (
        compute_relative_zip_asset_path("history/Acme Corp/INC-102_Note.md", "images/shot2.jpg")
        == "../../images/shot2.jpg"
    )
    assert (
        compute_relative_zip_asset_path("history/Unassigned/INC-103_Note.md", "images/shot3.jpg")
        == "../../images/shot3.jpg"
    )


def test_resolve_default_zip_export_path(tmp_path: Path):
    now = datetime(2026, 12, 24, 22, 45)
    expected_name = "T-Notes_Export_2026-12-24_2245.zip"
    assert build_default_zip_filename(now) == expected_name

    # 1. Existing downloads_dir wins first
    custom_dl = tmp_path / "CustomDownloads"
    custom_dl.mkdir()
    fake_home = tmp_path / "FakeHome"
    home_dl = fake_home / "Downloads"
    home_dl.mkdir(parents=True)
    assert (
        resolve_default_zip_export_path(custom_dl, fallback_home=fake_home, now=now)
        == custom_dl / expected_name
    )

    # 2. Blank or missing downloads_dir falls back to fallback_home / "Downloads"
    assert (
        resolve_default_zip_export_path("", fallback_home=fake_home, now=now)
        == home_dl / expected_name
    )
    assert (
        resolve_default_zip_export_path(tmp_path / "DoesNotExist", fallback_home=fake_home, now=now)
        == home_dl / expected_name
    )

    # 3. Neither Downloads exists -> falls back cleanly to fallback_home
    bare_home = tmp_path / "BareHome"
    bare_home.mkdir()
    assert (
        resolve_default_zip_export_path(None, fallback_home=bare_home, now=now)
        == bare_home / expected_name
    )


# ---------------------------------------------------------------------------
# 2. Categorized ZIP integration, depth-aware images, collisions & edge cases
# ---------------------------------------------------------------------------


def test_categorized_export_depth_aware_images_and_manifest(tmp_path: Path):
    db_manager, scratch_repo, img_repo, _, _, _, backup_service = _build_env(tmp_path)
    try:
        # Active notes (including duplicate title and a company name that must NOT nest)
        a1 = scratch_repo.create(
            ticket_number="INC-100",
            client_name="Contoso",
            title="VPN Timeout",
            content_html="<p>Active screenshot: <img src='image://local/active_img.jpg'></p>",
        )
        img_repo.save_image(a1, "active_img.jpg", b"ACTIVE_JPEG_BYTES")
        a2 = scratch_repo.create(
            ticket_number="INC-100",
            client_name="Contoso",
            title="VPN Timeout",
            content_html="<p>Duplicate active note</p>",
        )

        # Archived note with company + embedded JPEG
        h1 = scratch_repo.create(
            ticket_number="INC-200",
            client_name="Acme Corp",
            title="Mailbox Full",
            content_html="<p>Company shot: <img src='image://local/hist_co.jpg'></p>",
        )
        img_repo.save_image(h1, "hist_co.jpg", b"HIST_CO_JPEG_BYTES")
        scratch_repo.archive(h1)

        # Archived note with blank client_name + embedded JPEG
        h2 = scratch_repo.create(
            ticket_number="INC-201",
            client_name="",
            title="Printer Jam",
            content_html="<p>Unassigned shot: <img src='image://local/hist_un.jpg'></p>",
        )
        img_repo.save_image(h2, "hist_un.jpg", b"HIST_UN_JPEG_BYTES")
        scratch_repo.archive(h2)

        # Deleted note must never appear in exported ZIP
        scratch_repo.create(
            ticket_number="INC-999",
            client_name="Deleted Co",
            title="Should Not Export",
            content_html="<p>Deleted body</p>",
            status="deleted",
        )

        zip_path = tmp_path / "categorized.zip"
        backup_service.export_all_notes_to_zip(zip_path)
        assert zip_path.is_file()

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
            assert "current/" in names
            assert "history/" in names
            assert not any(n.startswith("tickets/") for n in names)
            assert not any("/" not in n and n.endswith(".md") for n in names)
            assert not any("INC-999" in n for n in names)

            current_mds = sorted(n for n in names if n.startswith("current/") and n.endswith(".md"))
            # Strictly flat under current/ (no company subfolder)
            assert len(current_mds) == 2
            assert all(n.count("/") == 1 for n in current_mds)
            assert current_mds[0].endswith("INC-100_VPN_Timeout.md")
            assert current_mds[1].endswith("INC-100_VPN_Timeout_2.md")

            # Active note links image at ../images/active_img.jpg and resolves to real member
            active_md = zf.read(current_mds[0]).decode("utf-8")
            active_imgs = _extract_md_image_targets(active_md)
            assert active_imgs == ["../images/active_img.jpg"]
            assert _resolve_zip_member(current_mds[0], active_imgs[0]) in names
            assert zf.read("images/active_img.jpg") == b"ACTIVE_JPEG_BYTES"

            # Archived company note under history/Acme Corp/ with ../../images/...
            acme_mds = [n for n in names if n.startswith("history/Acme Corp/") and n.endswith(".md")]
            assert len(acme_mds) == 1
            acme_md = zf.read(acme_mds[0]).decode("utf-8")
            acme_imgs = _extract_md_image_targets(acme_md)
            assert acme_imgs == ["../../images/hist_co.jpg"]
            assert _resolve_zip_member(acme_mds[0], acme_imgs[0]) in names
            assert zf.read("images/hist_co.jpg") == b"HIST_CO_JPEG_BYTES"

            # Archived unassigned note under history/Unassigned/ with ../../images/...
            un_mds = [n for n in names if n.startswith("history/Unassigned/") and n.endswith(".md")]
            assert len(un_mds) == 1
            un_md = zf.read(un_mds[0]).decode("utf-8")
            un_imgs = _extract_md_image_targets(un_md)
            assert un_imgs == ["../../images/hist_un.jpg"]
            assert _resolve_zip_member(un_mds[0], un_imgs[0]) in names
            assert zf.read("images/hist_un.jpg") == b"HIST_UN_JPEG_BYTES"

            # Verify manifest metadata matches archive
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["current_count"] == 2
            assert manifest["history_count"] == 2
            assert manifest["total_count"] == 4
            assert manifest["total_tickets"] == 4
            assert manifest["total_images"] == 3
            assert manifest["history_company_count"] == 2
            assert manifest["history_company_counts"] == {"Acme Corp": 1, "Unassigned": 1}

            by_id = {entry["id"]: entry for entry in manifest["tickets"]}
            assert by_id[a1]["category"] == "current"
            assert by_id[a1]["company_folder"] is None
            assert by_id[a1]["path"] == current_mds[0]
            assert by_id[a2]["category"] == "current"
            assert by_id[a2]["path"] == current_mds[1]
            assert by_id[h1]["category"] == "history"
            assert by_id[h1]["company_folder"] == "Acme Corp"
            assert by_id[h1]["path"] == acme_mds[0]
            assert by_id[h2]["category"] == "history"
            assert by_id[h2]["company_folder"] == "Unassigned"
            assert by_id[h2]["path"] == un_mds[0]
    finally:
        db_manager.close()


def test_history_company_collision_and_case_folding(tmp_path: Path):
    db_manager, scratch_repo, _, _, _, _, backup_service = _build_env(tmp_path)
    try:
        id1 = scratch_repo.create("INC-501", "Alpine/Ski:House", "MFA Reset", "<p>Note 1</p>")
        id2 = scratch_repo.create("INC-502", "alpine/ski:house", "MFA Reset", "<p>Note 2</p>")
        scratch_repo.archive(id1)
        scratch_repo.archive(id2)

        zip_path = tmp_path / "casefold.zip"
        backup_service.export_all_notes_to_zip(zip_path)

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            hist_subdirs = {
                n.split("/", 2)[1]
                for n in names
                if n.startswith("history/") and n.count("/") >= 2 and n.split("/", 2)[1]
            }
            assert hist_subdirs == {"Alpine Ski House"}
            mds = [n for n in names if n.startswith("history/Alpine Ski House/") and n.endswith(".md")]
            assert len(mds) == 2
            assert all(".." not in n for n in mds)
    finally:
        db_manager.close()


def test_empty_category_edge_cases(tmp_path: Path):
    # Case 1: Only current notes (0 history)
    db1, repo1, _, _, _, _, svc1 = _build_env(tmp_path / "only_current")
    try:
        repo1.create("INC-1", "Alpha", "Active Only", "<p>hello</p>")
        zip1 = tmp_path / "only_current.zip"
        svc1.export_all_notes_to_zip(zip1)
        with zipfile.ZipFile(zip1, "r") as zf:
            names = zf.namelist()
            assert "current/" in names
            assert "history/" in names
            assert len([n for n in names if n.startswith("current/") and n.endswith(".md")]) == 1
            assert [n for n in names if n.startswith("history/") and n != "history/"] == []
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["current_count"] == 1
            assert manifest["history_count"] == 0
            assert manifest["history_company_count"] == 0
    finally:
        db1.close()

    # Case 2: Only history notes (0 current)
    db2, repo2, _, _, _, _, svc2 = _build_env(tmp_path / "only_history")
    try:
        hid = repo2.create("INC-2", "Beta Corp", "Archived Only", "<p>bye</p>")
        repo2.archive(hid)
        zip2 = tmp_path / "only_history.zip"
        svc2.export_all_notes_to_zip(zip2)
        with zipfile.ZipFile(zip2, "r") as zf:
            names = zf.namelist()
            assert "current/" in names
            assert "history/" in names
            assert [n for n in names if n.startswith("current/") and n != "current/"] == []
            assert len([n for n in names if n.startswith("history/Beta Corp/") and n.endswith(".md")]) == 1
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["current_count"] == 0
            assert manifest["history_count"] == 1
            assert manifest["history_company_count"] == 1
    finally:
        db2.close()


def test_atomic_zip_write_preserves_existing_file_on_failure(tmp_path: Path, monkeypatch):
    db_manager, scratch_repo, _, _, _, _, backup_service = _build_env(tmp_path)
    try:
        tid = scratch_repo.create("INC-777", "Acme", "Crash Test", "<p>Body</p>")
        zip_path = tmp_path / "existing.zip"
        zip_path.write_bytes(b"ORIGINAL_VALID_ARCHIVE")

        def _boom(_tid):
            raise RuntimeError("simulated image read failure")

        monkeypatch.setattr(backup_service.image_repo, "get_images_for_scratchpad", _boom)

        with pytest.raises(RuntimeError, match="simulated image read failure"):
            backup_service.export_all_notes_to_zip(zip_path)

        assert zip_path.read_bytes() == b"ORIGINAL_VALID_ARCHIVE"
        assert list(tmp_path.glob("*.zip.tmp")) == []
        assert tid > 0
    finally:
        db_manager.close()


# ---------------------------------------------------------------------------
# 3. Native Qt dialog default (Downloads) & Main / Detached 1:1 parity tests
# ---------------------------------------------------------------------------


def test_main_detached_settings_and_palette_zip_export_parity(qapp, tmp_path: Path, monkeypatch):
    db_manager, scratch_repo, img_repo, scratch_service, img_service, session_service, backup_service = _build_env(
        tmp_path
    )
    fake_downloads = tmp_path / "Downloads"
    fake_downloads.mkdir()

    # Seed two active notes so detaching one keeps Main non-empty without spawning a placeholder tab
    t_active = scratch_repo.create(
        "INC-301",
        "Contoso",
        "Active Parity Note",
        "<p>Active body <img src='image://local/par_act.jpg'></p>",
    )
    img_repo.save_image(t_active, "par_act.jpg", b"PAR_ACT_BYTES")
    scratch_repo.create(
        "INC-303",
        "Contoso",
        "Main Companion Note",
        "<p>Stays in main</p>",
    )

    t_hist = scratch_repo.create(
        "INC-302",
        "Fabrikam",
        "History Parity Note",
        "<p>History body <img src='image://local/par_hist.jpg'></p>",
    )
    img_repo.save_image(t_hist, "par_hist.jpg", b"PAR_HIST_BYTES")
    scratch_repo.archive(t_hist)

    monkeypatch.setattr(
        QStandardPaths,
        "writableLocation",
        lambda loc: str(fake_downloads)
        if loc == QStandardPaths.StandardLocation.DownloadLocation
        else str(tmp_path),
    )

    recorded_calls: list[tuple[str, str, str]] = []
    next_output_path: list[Path] = []

    def _fake_get_save_file_name(parent, caption, initial_dir, file_filter):
        recorded_calls.append((caption, initial_dir, file_filter))
        return str(next_output_path[0]), file_filter

    monkeypatch.setattr(QFileDialog, "getSaveFileName", _fake_get_save_file_name)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    win = TechPadMainWindow(
        scratchpad_service=scratch_service,
        image_service=img_service,
        session_service=session_service,
        backup_service=backup_service,
    )
    try:
        # 1. Main Window toolbar action
        main_zip = tmp_path / "out_main.zip"
        next_output_path[:] = [main_zip]
        win.toolbar.act_export_all_zip.trigger()
        qapp.processEvents()
        assert "2 current and 1 history notes (1 company)" in win.status_bar.currentMessage()

        # 2. DetachedTicketWindow toolbar action
        detached = win.detach_active_ticket(t_active)
        assert detached is not None
        det_zip = tmp_path / "out_detached.zip"
        next_output_path[:] = [det_zip]
        detached.toolbar.act_export_all_zip.trigger()
        qapp.processEvents()
        assert "2 current and 1 history notes (1 company)" in detached.status_bar.currentMessage()

        # 3. Command Palette entry
        palette_entries = win._build_command_palette_entries()
        zip_entries = [e for e in palette_entries if e.label == "Export All Notes (ZIP)..."]
        assert len(zip_entries) == 1
        pal_zip = tmp_path / "out_palette.zip"
        next_output_path[:] = [pal_zip]
        zip_entries[0].callback()
        qapp.processEvents()

        # 4. SettingsDialog button
        dlg = SettingsDialog(current_settings={}, backup_service=backup_service)
        set_zip = tmp_path / "out_settings.zip"
        next_output_path[:] = [set_zip]
        try:
            dlg.btn_export_zip.click()
            qapp.processEvents()
        finally:
            dlg.close()

        # All 4 entry points pre-selected tmp_path/Downloads/T-Notes_Export_YYYY-MM-DD_HHMM.zip
        assert len(recorded_calls) == 4
        for caption, initial_dir, file_filter in recorded_calls:
            assert caption == "Export All Notes (ZIP)"
            assert "ZIP Archives (*.zip)" in file_filter
            init_path = Path(initial_dir)
            assert init_path.parent == fake_downloads
            assert re.fullmatch(r"T-Notes_Export_\d{4}-\d{2}-\d{2}_\d{4}\.zip", init_path.name)

        # Status bars on both Main and Detached show breakdown with company count
        assert "2 current and 1 history notes (1 company)" in win.status_bar.currentMessage()
        assert "2 current and 1 history notes (1 company)" in detached.status_bar.currentMessage()

        # Main, Detached, Palette, and Settings archives have identical member trees & contents
        def _snapshot_zip(path: Path) -> dict[str, bytes]:
            with zipfile.ZipFile(path, "r") as zf:
                data = {}
                for name in sorted(zf.namelist()):
                    if name == "manifest.json":
                        manifest = json.loads(zf.read(name).decode("utf-8"))
                        manifest.pop("export_date", None)
                        data[name] = json.dumps(manifest, sort_keys=True).encode("utf-8")
                    elif name.endswith(".md"):
                        md = zf.read(name).decode("utf-8")
                        md = re.sub(r'^updated_at: ".*"$', 'updated_at: "<ts>"', md, flags=re.MULTILINE)
                        md = re.sub(r'^duration_seconds: \d+$', 'duration_seconds: <n>', md, flags=re.MULTILINE)
                        data[name] = md.encode("utf-8")
                    else:
                        data[name] = zf.read(name)
                return data

        snap_main = _snapshot_zip(main_zip)
        assert snap_main == _snapshot_zip(det_zip)
        assert snap_main == _snapshot_zip(pal_zip)
        assert snap_main == _snapshot_zip(set_zip)
        assert any(k.startswith("current/") and k.endswith(".md") for k in snap_main)
        assert any(k.startswith("history/Fabrikam/") and k.endswith(".md") for k in snap_main)
    finally:
        try:
            if getattr(win, "_detached_window", None) is not None:
                win._detached_window.close()
            win.quit_application()
        finally:
            qapp.removeEventFilter(win)
            win.deleteLater()
            db_manager.close()


# ---------------------------------------------------------------------------
# 4. Layer integrity AST check
# ---------------------------------------------------------------------------


def test_zip_export_layer_boundaries_no_sqlite3_or_raw_sql():
    root = Path(__file__).resolve().parent.parent
    raw_sql_re = re.compile(
        r"\bSELECT\b.+\bFROM\b|\bINSERT\s+INTO\b|\bUPDATE\s+\w+\s+SET\b|\bDELETE\s+FROM\b|\bPRAGMA\s+\w+",
        re.IGNORECASE | re.DOTALL,
    )
    checked_files = (
        "src/core/zip_export.py",
        "src/ui/components/zip_export_helper.py",
        "src/ui/components/toolbar.py",
        "src/ui/main_window.py",
        "src/ui/detached_window.py",
        "src/ui/dialogs/settings_dialog.py",
    )
    for rel_path in checked_files:
        source = (root / rel_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "sqlite3", f"sqlite3 imported in {rel_path}"
                    if rel_path.startswith("src/core/"):
                        assert not alias.name.startswith("PySide6"), f"PySide6 imported in {rel_path}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod != "sqlite3", f"sqlite3 imported in {rel_path}"
                if rel_path.startswith("src/core/"):
                    assert not mod.startswith("PySide6"), f"PySide6 imported in {rel_path}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not raw_sql_re.search(node.value), f"Raw SQL string in {rel_path}: {node.value[:80]!r}"
