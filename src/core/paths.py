"""Frozen-safe resource resolution and persistent writable user-data directories."""

from __future__ import annotations

import os
from pathlib import Path
import sys


def is_frozen() -> bool:
    """Returns True when running inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_bundle_root() -> Path:
    """Returns the read-only bundle directory (_MEIPASS when frozen, repo root in source mode)."""
    if is_frozen():
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parents[2]


def resource_path(*parts: str | os.PathLike[str]) -> Path:
    """Resolves an application resource path inside the active bundle or source root."""
    root = get_bundle_root()
    return root.joinpath(*parts) if parts else root


def get_app_data_dir() -> Path:
    """Returns the writable persistent user data directory (%APPDATA%\\T-Notes on Windows)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "T-Notes"
    return Path.home() / ".t-notes"


def get_legacy_app_data_dir() -> Path:
    """Returns the pre-packaging user data directory (%LOCALAPPDATA%\\TechPad on Windows)."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "TechPad"
    return Path.home() / ".techpad"
