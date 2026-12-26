"""Packaged-EXE-safe service for contract-validated custom M365 PowerShell scripts."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
from typing import Callable, Literal, Optional

from src.core.m365_custom_script_validator import (
    ContractValidationIssue,
    ContractValidationResult,
    CustomM365ScriptMeta,
    VALID_CATEGORY_IDS,
    VALID_PROVIDERS,
    normalize_script_content,
    slugify_script_id,
    validate_custom_m365_ps1,
)
from src.core.paths import get_app_data_dir
from src.repositories.m365_custom_script_repository import M365CustomScriptRepository


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class M365CustomScriptService:
    """Stores user-added read-only `.ps1` scripts under writable user data + SQLite."""

    def __init__(
        self,
        repo: M365CustomScriptRepository,
        *,
        custom_scripts_root: Optional[Path] = None,
    ) -> None:
        self.repo = repo
        self.custom_scripts_root = (
            Path(custom_scripts_root)
            if custom_scripts_root is not None
            else (get_app_data_dir() / "custom_m365_scripts")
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

    def _resolve_contained_path(self, relative_path: str) -> Path:
        """Strictly ensure ``relative_path`` resolves inside ``custom_scripts_root``."""
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or "\\" in relative_path
            or ":" in relative_path
            or relative_path.startswith("/")
        ):
            raise ValueError("Invalid custom script relative path.")
        pure = PurePosixPath(relative_path)
        if pure.is_absolute() or any(part in ("", ".", "..") for part in pure.parts):
            raise ValueError("Path traversal detected in custom script relative path.")

        root_resolved = self.custom_scripts_root.resolve()
        candidate = self.custom_scripts_root.joinpath(*pure.parts)
        for path in (candidate, *candidate.parents):
            if path == self.custom_scripts_root.parent:
                break
            if path.exists():
                try:
                    info = path.lstat()
                    if stat.S_ISLNK(info.st_mode) or (
                        getattr(info, "st_file_attributes", 0) & 0x400
                    ):
                        raise ValueError("Symlink or reparse point forbidden in custom scripts path.")
                except OSError:
                    pass

        resolved = candidate.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise ValueError("Custom script path escapes allowed root directory.")
        return resolved

    def _row_to_meta(self, row: dict) -> CustomM365ScriptMeta:
        rel_path = str(row["relative_path"])
        try:
            full_path = str(self._resolve_contained_path(rel_path))
        except ValueError:
            full_path = ""
        provider = str(row["provider"])
        typed_provider: Literal["graph", "exo"] = "exo" if provider == "exo" else "graph"
        return CustomM365ScriptMeta(
            script_id=str(row["script_id"]),
            display_name=str(row["display_name"]),
            category_id=str(row["category_id"]),
            provider=typed_provider,
            target_type=str(row.get("target_type") or "user"),
            description=str(row.get("description") or ""),
            file_path=full_path,
            sha256=str(row["sha256"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def list_scripts(self, category_id: Optional[str] = None) -> list[CustomM365ScriptMeta]:
        rows = (
            self.repo.list_by_category(category_id)
            if category_id is not None
            else self.repo.list_all()
        )
        return [self._row_to_meta(row) for row in rows]

    def get_script(self, script_id: str) -> Optional[CustomM365ScriptMeta]:
        row = self.repo.get_by_id(script_id)
        return self._row_to_meta(row) if row is not None else None

    def read_script_content(self, script_id: str) -> str:
        row = self.repo.get_by_id(script_id)
        if row is None:
            raise FileNotFoundError(f"Custom script '{script_id}' not found.")
        target = self._resolve_contained_path(str(row["relative_path"]))
        return target.read_text(encoding="utf-8")

    def add_custom_script(
        self,
        display_name: str,
        category_id: str,
        provider: Literal["graph", "exo"],
        target_type: str,
        description: str,
        script_content: str,
        *,
        script_id: Optional[str] = None,
        reserved_ids: Optional[set[str]] = None,
    ) -> tuple[Optional[CustomM365ScriptMeta], ContractValidationResult]:
        """Validate, atomically write `.ps1`, and record metadata in SQLite."""
        result = validate_custom_m365_ps1(script_content, provider=provider)
        extra_issues = list(result.issues)

        clean_name = (display_name or "").strip()
        if not clean_name:
            extra_issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="MISSING_DISPLAY_NAME",
                    message="Display Name is required.",
                )
            )
        if category_id not in VALID_CATEGORY_IDS:
            extra_issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="INVALID_CATEGORY",
                    message=f"Category '{category_id}' is not an official M365 Launcher operation category.",
                )
            )
        if provider not in VALID_PROVIDERS:
            extra_issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="INVALID_PROVIDER",
                    message=f"Provider '{provider}' must be 'graph' or 'exo'.",
                )
            )

        is_valid = not any(i.severity == "error" for i in extra_issues)
        final_result = ContractValidationResult(
            is_valid=is_valid,
            issues=extra_issues,
            sha256=result.sha256,
        )
        if not is_valid:
            return None, final_result

        existing_ids = {r["script_id"] for r in self.repo.list_all()}
        if reserved_ids:
            existing_ids |= set(reserved_ids)

        if script_id is not None and script_id.strip():
            candidate = script_id.strip().lower()
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", candidate):
                final_id = slugify_script_id(candidate, existing_ids)
            elif candidate.casefold() in {eid.casefold() for eid in existing_ids}:
                final_id = slugify_script_id(candidate, existing_ids)
            else:
                final_id = candidate
        else:
            final_id = slugify_script_id(clean_name, existing_ids)

        relative_path = f"{category_id}/{final_id}.ps1"
        dest_path = self._resolve_contained_path(relative_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        normalized = normalize_script_content(script_content)
        encoded = normalized.encode("utf-8")
        digest = _sha256_bytes(encoded)

        fd, tmp_name = tempfile.mkstemp(
            prefix=".tnotes_custom_",
            suffix=".tmp",
            dir=str(dest_path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, dest_path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        now = _utc_now()
        row = self.repo.upsert(
            script_id=final_id,
            display_name=clean_name,
            category_id=category_id,
            provider=provider,
            target_type=(target_type or "user").strip() or "user",
            description=(description or "").strip(),
            relative_path=relative_path,
            sha256=digest,
            created_at=now,
            updated_at=now,
        )
        meta = self._row_to_meta(row)
        self._notify_changed()
        return meta, ContractValidationResult(is_valid=True, issues=extra_issues, sha256=digest)

    def delete_custom_script(self, script_id: str) -> bool:
        """Delete the DB record and `.ps1` file strictly inside ``custom_scripts_root``."""
        row = self.repo.get_by_id(script_id)
        if row is None:
            return False
        rel_path = str(row["relative_path"])
        target_path = self._resolve_contained_path(rel_path)

        deleted = self.repo.delete(script_id)
        if target_path.exists():
            try:
                target_path.unlink()
            except OSError:
                pass
        if deleted:
            self._notify_changed()
        return deleted

    def verify_custom_script_integrity(self, script_id: str) -> tuple[bool, str]:
        """Re-hash the `.ps1` on disk against stored SHA-256 before execution."""
        row = self.repo.get_by_id(script_id)
        if row is None:
            return False, f"Custom script '{script_id}' is not registered."
        try:
            target_path = self._resolve_contained_path(str(row["relative_path"]))
        except ValueError as exc:
            return False, str(exc)
        if not target_path.is_file():
            return False, f"Custom script file missing on disk: {target_path.name}"
        raw = target_path.read_bytes()
        actual_sha = _sha256_bytes(raw)
        expected_sha = str(row["sha256"]).lower()
        if actual_sha.lower() != expected_sha:
            return (
                False,
                f"SHA-256 integrity mismatch (expected {expected_sha[:12]}…, got {actual_sha[:12]}…).",
            )
        return True, actual_sha
