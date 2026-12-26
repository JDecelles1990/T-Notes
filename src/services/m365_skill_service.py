"""Versioned M365 PowerShell scripting skill (SKILL.md) management service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import tempfile
from typing import Callable, Optional

from src.core.m365_custom_script_validator import normalize_script_content
from src.core.paths import resource_path
from src.repositories.m365_skill_repository import M365SkillRepository


DEFAULT_BUNDLED_SKILL_PATH = resource_path(
    "assets", "m365", "skills", "m365-powershell-launcher", "SKILL.md"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_text(text: str) -> str:
    normalized = normalize_script_content(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SkillVersion:
    id: int
    version_number: int
    content: str
    change_note: str
    sha256: str
    is_bundled_default: bool
    created_at: str


def _row_to_version(row: dict) -> SkillVersion:
    return SkillVersion(
        id=int(row["id"]),
        version_number=int(row["version_number"]),
        content=str(row["content"]),
        change_note=str(row.get("change_note") or ""),
        sha256=str(row["sha256"]),
        is_bundled_default=bool(row.get("is_bundled_default")),
        created_at=str(row["created_at"]),
    )


class M365SkillService:
    """Owns bundled default loading, immutable version history, and atomic SKILL.md export."""

    def __init__(
        self,
        repo: M365SkillRepository,
        *,
        bundled_skill_path: Optional[Path] = None,
    ) -> None:
        self.repo = repo
        self.bundled_skill_path = (
            Path(bundled_skill_path)
            if bundled_skill_path is not None
            else DEFAULT_BUNDLED_SKILL_PATH
        )
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, callback: Callable[[], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[], None]) -> None:
        try:
            self._listeners.remove(callback)
        except ValueError:
            pass

    def _notify_changed(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def read_bundled_default(self) -> str:
        """Read the bundled default SKILL.md content (LF-normalized UTF-8)."""
        if not self.bundled_skill_path.is_file():
            raise FileNotFoundError(
                f"Bundled M365 scripting skill not found: {self.bundled_skill_path}"
            )
        return normalize_script_content(
            self.bundled_skill_path.read_text(encoding="utf-8")
        )

    def _ensure_seeded(self) -> SkillVersion:
        latest = self.repo.get_latest()
        if latest is not None:
            return _row_to_version(latest)
        default_content = self.read_bundled_default()
        seeded = self.repo.insert_new_version(
            content=default_content,
            change_note="Bundled Default Skill",
            sha256=_sha256_text(default_content),
            is_bundled_default=True,
            created_at=_utc_now(),
        )
        return _row_to_version(seeded)

    def get_active_skill(self) -> SkillVersion:
        """Return the current head skill version (auto-seeding v1 on first access)."""
        return self._ensure_seeded()

    def list_versions(self) -> list[SkillVersion]:
        """Return all saved skill versions newest-first (auto-seeding v1 if empty)."""
        self._ensure_seeded()
        return [_row_to_version(row) for row in self.repo.list_versions()]

    def get_version(self, version_number: int) -> Optional[SkillVersion]:
        """Fetch a specific skill version by version number."""
        self._ensure_seeded()
        row = self.repo.get_by_version_number(version_number)
        return _row_to_version(row) if row is not None else None

    def save_new_version(
        self,
        content: str,
        change_note: str = "",
        *,
        force: bool = False,
    ) -> SkillVersion:
        """Append a new skill version unless content matches current head and ``force`` is False."""
        current = self._ensure_seeded()
        normalized = normalize_script_content(content)
        if not normalized.strip():
            raise ValueError("Skill content cannot be empty.")
        digest = _sha256_text(normalized)
        if not force and digest == current.sha256:
            return current
        row = self.repo.insert_new_version(
            content=normalized,
            change_note=change_note or "Updated skill",
            sha256=digest,
            is_bundled_default=False,
            created_at=_utc_now(),
        )
        version = _row_to_version(row)
        self._notify_changed()
        return version

    def restore_version(self, version_number: int) -> SkillVersion:
        """Restore an older version by appending a new head version (history is never deleted)."""
        self._ensure_seeded()
        target = self.repo.get_by_version_number(version_number)
        if target is None:
            raise ValueError(f"Skill version v{version_number} does not exist.")
        row = self.repo.insert_new_version(
            content=str(target["content"]),
            change_note=f"Restored from v{int(version_number)}",
            sha256=str(target["sha256"]),
            is_bundled_default=bool(target.get("is_bundled_default")),
            created_at=_utc_now(),
        )
        version = _row_to_version(row)
        self._notify_changed()
        return version

    def reset_to_bundled_default(self) -> SkillVersion:
        """Append a new head version matching the bundled default SKILL.md."""
        self._ensure_seeded()
        default_content = self.read_bundled_default()
        row = self.repo.insert_new_version(
            content=default_content,
            change_note="Reset to Bundled Default",
            sha256=_sha256_text(default_content),
            is_bundled_default=True,
            created_at=_utc_now(),
        )
        version = _row_to_version(row)
        self._notify_changed()
        return version

    def export_skill_to_file(
        self,
        dest_path: Path,
        version_number: Optional[int] = None,
    ) -> Path:
        """Atomically write the active or specified skill version to UTF-8 (no BOM) file."""
        if version_number is not None:
            version = self.get_version(version_number)
            if version is None:
                raise ValueError(f"Skill version v{version_number} does not exist.")
        else:
            version = self.get_active_skill()

        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = normalize_script_content(version.content).encode("utf-8")

        fd, tmp_name = tempfile.mkstemp(
            prefix=".tnotes_skill_",
            suffix=".tmp",
            dir=str(dest.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, dest)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return dest
