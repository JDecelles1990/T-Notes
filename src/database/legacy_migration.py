"""Legacy TechPad SQLite user-data migration helper."""

from __future__ import annotations

from pathlib import Path
import shutil
import sqlite3

from src.core.paths import get_app_data_dir, get_legacy_app_data_dir


def migrate_legacy_user_data(
    target_dir: Path | None = None,
    legacy_dir: Path | None = None,
) -> bool:
    """Non-destructively migrates legacy TechPad SQLite data and backups into T-Notes AppData.

    Uses SQLite's online backup API so WAL journals are cleanly checkpointed into
    ``target_dir / "techpad.db"`` without modifying or removing the legacy files.
    Returns ``True`` if a migration was performed, or ``False`` otherwise.
    """
    dst_dir = Path(target_dir) if target_dir is not None else get_app_data_dir()
    src_dir = Path(legacy_dir) if legacy_dir is not None else get_legacy_app_data_dir()
    dst_dir.mkdir(parents=True, exist_ok=True)

    target_db = dst_dir / "techpad.db"
    legacy_db = src_dir / "techpad.db"

    try:
        same_dir = dst_dir.resolve() == src_dir.resolve()
    except OSError:
        same_dir = dst_dir == src_dir

    if same_dir or target_db.exists() or not legacy_db.is_file():
        return False

    tmp_target_db = dst_dir / "techpad.db.migrating"
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(legacy_db), timeout=5.0)
        dst_conn = sqlite3.connect(str(tmp_target_db))
        src_conn.backup(dst_conn)
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()

    tmp_target_db.replace(target_db)

    legacy_backups = src_dir / "backups"
    target_backups = dst_dir / "backups"
    if legacy_backups.is_dir():
        for src_item in legacy_backups.rglob("*"):
            if not src_item.is_file():
                continue
            rel = src_item.relative_to(legacy_backups)
            dst_item = target_backups / rel
            if dst_item.exists():
                continue
            try:
                dst_item.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_item, dst_item)
            except OSError:
                pass

    return True
