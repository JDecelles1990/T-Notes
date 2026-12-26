"""Shared UI save-dialog helper for categorized ZIP exports (Main + Detached + Settings)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from src.core.zip_export import resolve_default_zip_export_path


def prompt_and_export_all_notes_zip(
    parent: QWidget,
    backup_service: Any,
    *,
    flush_callback: Optional[Callable[[], Any]] = None,
    status_callback: Optional[Callable[[str, int], None]] = None,
    show_success_dialog: bool = False,
) -> Optional[Path]:
    """Prompts for a ZIP path defaulting to Downloads and exports all notes via BackupService."""
    if backup_service is None:
        QMessageBox.information(
            parent,
            "Export All Notes (ZIP)",
            "Backup service is not available.",
        )
        return None

    downloads_dir = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation
    )
    default_path = resolve_default_zip_export_path(downloads_dir)

    dest_path, _ = QFileDialog.getSaveFileName(
        parent,
        "Export All Notes (ZIP)",
        str(default_path),
        "ZIP Archives (*.zip)",
    )
    if not dest_path:
        return None

    try:
        if flush_callback is not None:
            flush_callback()
        exported_path = Path(backup_service.export_all_notes_to_zip(Path(dest_path)))
        summary = getattr(backup_service, "last_export_summary", None)
        if summary is not None and hasattr(summary, "format_status_message"):
            msg = summary.format_status_message()
        else:
            msg = f"Exported all notes to {exported_path.name}"

        if status_callback is not None:
            status_callback(f"✓ {msg}", 5000)
        if show_success_dialog:
            QMessageBox.information(
                parent,
                "Export Complete",
                f"{msg}\n\n{exported_path}",
            )
        return exported_path
    except Exception as exc:
        QMessageBox.warning(
            parent,
            "Export Failed",
            f"Failed to export notes: {exc}",
        )
        return None
