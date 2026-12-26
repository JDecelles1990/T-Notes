"""Pure-Python ZIP export path, folder sanitization, and default save-path helpers."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import posixpath
import re
from typing import Dict, Optional, Set, Union

ZIP_CURRENT_FOLDER = "current"
ZIP_HISTORY_FOLDER = "history"
ZIP_IMAGES_FOLDER = "images"
ZIP_UNASSIGNED_COMPANY_FOLDER = "Unassigned"

WINDOWS_RESERVED_DEVICE_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_WINDOWS_ILLEGAL_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WINDOWS_ILLEGAL_RUN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_MULTI_WHITESPACE_RE = re.compile(r"\s+")
_MULTI_UNDERSCORE_RE = re.compile(r"_+")


def resolve_note_zip_folder(is_archived: bool) -> str:
    """Returns the top-level ZIP category folder ('history' or 'current')."""
    return ZIP_HISTORY_FOLDER if bool(is_archived) else ZIP_CURRENT_FOLDER


def _is_windows_reserved_name(name: str) -> bool:
    base = name.split(".", 1)[0].strip().upper()
    return base in WINDOWS_RESERVED_DEVICE_NAMES


def _cap_with_suffix(stem: str, suffix: str, max_length: int) -> str:
    if max_length <= len(suffix):
        return suffix[:max_length]
    trimmed = stem[: max_length - len(suffix)].rstrip(". _")
    return f"{trimmed}{suffix}" if trimmed else suffix.lstrip("_") or "note"


def sanitize_company_folder_name(
    client_name: Optional[str],
    max_length: int = 80,
) -> str:
    """Sanitizes a company/client display name into a Windows-safe ZIP folder name."""
    if client_name is None:
        return ZIP_UNASSIGNED_COMPANY_FOLDER
    raw = str(client_name).strip()
    if not raw:
        return ZIP_UNASSIGNED_COMPANY_FOLDER

    cleaned = _WINDOWS_ILLEGAL_CHARS_RE.sub(" ", raw)
    cleaned = _MULTI_WHITESPACE_RE.sub(" ", cleaned).strip(". ")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". ")

    if not cleaned:
        return ZIP_UNASSIGNED_COMPANY_FOLDER

    if _is_windows_reserved_name(cleaned):
        return _cap_with_suffix(cleaned, "_client", max_length)

    return cleaned


def resolve_history_company_folder(
    client_name: Optional[str],
    canonical_folders: Dict[str, str],
) -> str:
    """Maps a client name to a case-insensitively canonical folder name under history/."""
    sanitized = sanitize_company_folder_name(client_name)
    key = sanitized.casefold()
    existing = canonical_folders.get(key)
    if existing is not None:
        return existing
    canonical_folders[key] = sanitized
    return sanitized


def resolve_note_zip_dir(
    is_archived: bool,
    client_name: Optional[str],
    canonical_folders: Dict[str, str],
) -> str:
    """Returns 'current' (flat) for active notes or 'history/<Company>' for archived notes."""
    if not bool(is_archived):
        return ZIP_CURRENT_FOLDER
    company_folder = resolve_history_company_folder(client_name, canonical_folders)
    return f"{ZIP_HISTORY_FOLDER}/{company_folder}"


def _sanitize_folder_segments(folder: str) -> str:
    raw_parts = re.split(r"[/\\]+", str(folder or ""))
    safe_parts = []
    for part in raw_parts:
        stripped = part.strip()
        if not stripped or stripped in (".", ".."):
            continue
        cleaned = _WINDOWS_ILLEGAL_CHARS_RE.sub(" ", stripped)
        cleaned = _MULTI_WHITESPACE_RE.sub(" ", cleaned).strip(". ")
        if not cleaned or cleaned in (".", ".."):
            continue
        if _is_windows_reserved_name(cleaned):
            cleaned = _cap_with_suffix(cleaned, "_client", 80)
        safe_parts.append(cleaned)
    return "/".join(safe_parts)


def _sanitize_note_stem(base_filename: str, max_length: int = 100) -> str:
    raw = str(base_filename or "").replace("..", "_")
    cleaned = _WINDOWS_ILLEGAL_RUN_RE.sub("_", raw)
    cleaned = _MULTI_UNDERSCORE_RE.sub("_", cleaned)
    cleaned = cleaned.strip(". _\t\r\n")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". _")
    if not cleaned:
        return "note"
    if _is_windows_reserved_name(cleaned):
        return _cap_with_suffix(cleaned, "_note", max_length)
    return cleaned


def build_categorized_note_zip_path(
    folder: str,
    base_filename: str,
    extension: str,
    used_paths: Set[str],
) -> str:
    """Builds a safe POSIX ZIP path with deterministic case-insensitive per-folder dedupe."""
    clean_folder = _sanitize_folder_segments(folder)
    stem = _sanitize_note_stem(base_filename)

    raw_ext = str(extension or "").strip().lstrip(".")
    clean_ext = re.sub(r"[^a-zA-Z0-9]", "", raw_ext) or "md"

    used_lower = {p.casefold() for p in used_paths}

    def _join(name: str) -> str:
        return f"{clean_folder}/{name}.{clean_ext}" if clean_folder else f"{name}.{clean_ext}"

    candidate = _join(stem)
    if candidate.casefold() in used_lower:
        counter = 2
        while True:
            next_candidate = _join(f"{stem}_{counter}")
            if next_candidate.casefold() not in used_lower:
                candidate = next_candidate
                break
            counter += 1

    used_paths.add(candidate)
    return candidate


def sanitize_zip_image_name(image_name: str) -> str:
    """Extracts a safe leaf image filename suitable for ZIP storage under images/."""
    normalized = str(image_name or "").replace("\\", "/")
    leaf = posixpath.basename(normalized).strip()
    if not leaf or leaf in (".", ".."):
        return ""
    leaf = _WINDOWS_ILLEGAL_RUN_RE.sub("_", leaf).strip(" ")
    if not leaf or leaf in (".", ".."):
        return ""
    return leaf


def compute_relative_zip_asset_path(note_zip_path: str, asset_zip_path: str) -> str:
    """Computes a depth-aware POSIX relative path from a note inside the ZIP to an asset."""
    norm_note = str(note_zip_path or "").replace("\\", "/").lstrip("/")
    norm_asset = str(asset_zip_path or "").replace("\\", "/").lstrip("/")
    note_dir = posixpath.dirname(norm_note) or "."
    return posixpath.relpath(norm_asset, note_dir).replace("\\", "/")


def build_default_zip_filename(now: Optional[datetime] = None) -> str:
    """Returns the default timestamped ZIP export filename."""
    dt = now or datetime.now()
    return f"T-Notes_Export_{dt.strftime('%Y-%m-%d_%H%M')}.zip"


def resolve_default_zip_export_path(
    downloads_dir: Union[str, Path, None],
    *,
    fallback_home: Optional[Path] = None,
    now: Optional[datetime] = None,
) -> Path:
    """Resolves the default save path for ZIP exports (Downloads first, then safe fallbacks)."""
    target_dir: Optional[Path] = None

    if downloads_dir is not None:
        raw = str(downloads_dir).strip()
        if raw:
            candidate = Path(raw)
            if candidate.is_dir():
                target_dir = candidate

    if target_dir is None:
        home = Path(fallback_home) if fallback_home is not None else Path.home()
        home_downloads = home / "Downloads"
        if home_downloads.is_dir():
            target_dir = home_downloads
        else:
            target_dir = home

    return target_dir / build_default_zip_filename(now)
