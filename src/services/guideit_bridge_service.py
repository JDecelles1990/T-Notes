"""Decoupled service layer for the GuideIT Master taxonomy sync & detached launcher bridge.

Reads only `taxonomy_seed.json` and the configured `taxonomy_export.json` read-only.
Never touches sibling SQLite databases and never issues raw SQL.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Literal, Sequence

from src.core.guideit_bridge import (
    DOMAIN_CHIP_LABELS,
    GUIDEIT_EXE_SETTING_KEY,
    GUIDEIT_TAXONOMY_SETTING_KEY,
    GuideITBridgeConfig,
    GuideITSubjectTag,
    PlatformTag,
    build_guideit_launch_command,
    merge_taxonomy_with_guideit,
    normalize_voip_text,
    parse_guideit_taxonomy_export,
)
from src.core.paths import resource_path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


@dataclass(frozen=True)
class LoadedTaxonomy:
    """Merged taxonomy bundle ready for UI selectors and auto-suggesters."""

    platform_tags: tuple[PlatformTag, ...]
    domain_tags: tuple[GuideITSubjectTag, ...]
    symptom_tags: tuple[dict[str, Any], ...]
    resolution_tags: tuple[dict[str, Any], ...]
    mode: Literal["live_guideit", "bundled"]
    taxonomy_export_path: str = ""
    seed_path: str = ""


def _default_exe_candidates() -> list[Path]:
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", "")
    candidates: list[Path] = []
    if local_app:
        candidates.extend(
            [
                Path(local_app) / "Programs" / "GuideIT_Master" / "GuideIT_Master.exe",
                Path(local_app) / "GuideIT_Master" / "GuideIT_Master.exe",
            ]
        )
    if prog_files:
        candidates.append(Path(prog_files) / "GuideIT_Master" / "GuideIT_Master.exe")
    candidates.extend(
        [
            Path(r"C:\Dev\GuideIT_Master\dist\GuideIT_Master\GuideIT_Master.exe"),
            Path(r"C:\Dev\GuideIT_Master\dist\GuideIT_Master.exe"),
        ]
    )
    return candidates


def _default_taxonomy_candidates() -> list[Path]:
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return []
    return [Path(local_app) / "GuideIT_Master" / "bridge" / "taxonomy_export.json"]


def resolve_taxonomy_seed_path() -> Path:
    """Resolve bundled `taxonomy_seed.json` safely in source and PyInstaller frozen builds."""
    bundled = resource_path("src", "database", "taxonomy_seed.json")
    if bundled.is_file():
        return bundled
    return Path(__file__).resolve().parent.parent / "database" / "taxonomy_seed.json"


class GuideITBridgeService:
    """Manages GuideIT Master settings, read-only taxonomy sync, and detached launch."""

    def __init__(
        self,
        settings_service: Any = None,
        *,
        seed_path: Path | None = None,
        auto_detect_exe_candidates: Sequence[Path] | None = None,
        auto_detect_taxonomy_candidates: Sequence[Path] | None = None,
    ) -> None:
        self.settings_service = settings_service
        self._seed_path = Path(seed_path) if seed_path is not None else None
        self._exe_candidates = list(auto_detect_exe_candidates) if auto_detect_exe_candidates is not None else None
        self._taxonomy_candidates = (
            list(auto_detect_taxonomy_candidates) if auto_detect_taxonomy_candidates is not None else None
        )
        self._cached_taxonomy: LoadedTaxonomy | None = None

    def get_config(self) -> GuideITBridgeConfig:
        """Read GuideIT Bridge paths from SettingsService."""
        if self.settings_service is None:
            return GuideITBridgeConfig()
        exe = str(self.settings_service.get_setting(GUIDEIT_EXE_SETTING_KEY, "") or "").strip()
        tax = str(self.settings_service.get_setting(GUIDEIT_TAXONOMY_SETTING_KEY, "") or "").strip()
        return GuideITBridgeConfig(executable_path=exe, taxonomy_export_path=tax)

    def save_config(self, config: GuideITBridgeConfig) -> GuideITBridgeConfig:
        """Persist GuideIT Bridge paths via SettingsService and clear taxonomy cache."""
        clean = GuideITBridgeConfig(
            executable_path=str(config.executable_path or "").strip(),
            taxonomy_export_path=str(config.taxonomy_export_path or "").strip(),
        )
        if self.settings_service is not None:
            self.settings_service.save_settings(
                {
                    GUIDEIT_EXE_SETTING_KEY: clean.executable_path,
                    GUIDEIT_TAXONOMY_SETTING_KEY: clean.taxonomy_export_path,
                }
            )
        self._cached_taxonomy = None
        return clean

    def auto_detect_paths(self) -> GuideITBridgeConfig:
        """Perform read-only `Path.is_file()` checks for GuideIT Master exe and taxonomy JSON."""
        exe_candidates = self._exe_candidates if self._exe_candidates is not None else _default_exe_candidates()
        tax_candidates = (
            self._taxonomy_candidates if self._taxonomy_candidates is not None else _default_taxonomy_candidates()
        )
        detected_exe = ""
        for cand in exe_candidates:
            try:
                if cand.is_file():
                    detected_exe = str(cand)
                    break
            except OSError:
                continue

        detected_tax = ""
        for cand in tax_candidates:
            try:
                if cand.is_file():
                    detected_tax = str(cand)
                    break
            except OSError:
                continue

        return GuideITBridgeConfig(executable_path=detected_exe, taxonomy_export_path=detected_tax)

    def _effective_taxonomy_path(self, explicit_path: str | None = None) -> str:
        if explicit_path is not None:
            return str(explicit_path).strip()
        cfg = self.get_config()
        if cfg.taxonomy_export_path:
            return cfg.taxonomy_export_path
        tax_candidates = (
            self._taxonomy_candidates if self._taxonomy_candidates is not None else _default_taxonomy_candidates()
        )
        for cand in tax_candidates:
            try:
                if cand.is_file():
                    return str(cand)
            except OSError:
                continue
        return ""

    def load_bundled_taxonomy(self) -> LoadedTaxonomy:
        """Load the bundled `taxonomy_seed.json` safely."""
        seed = self._seed_path if self._seed_path is not None else resolve_taxonomy_seed_path()
        raw: dict[str, Any] = {}
        try:
            with open(seed, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, ValueError):
            raw = {}

        platform_tags: list[PlatformTag] = []
        for entry in raw.get("platform") or []:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id", "")).strip()
            label = str(entry.get("label", "")).strip()
            if not pid or not label:
                continue
            kws = tuple(str(k).strip() for k in (entry.get("keywords") or []) if str(k).strip())
            platform_tags.append(PlatformTag(id=pid, label=label, keywords=kws))

        domain_tags: list[GuideITSubjectTag] = []
        for dom in raw.get("domains") or []:
            if not isinstance(dom, dict):
                continue
            dom_id = normalize_voip_text(str(dom.get("id", "")).strip())
            dom_code = str(dom.get("code", "")).strip()
            dom_label = normalize_voip_text(str(dom.get("label", "")).strip())
            for subj in dom.get("subjects") or []:
                if not isinstance(subj, dict):
                    continue
                sid = normalize_voip_text(str(subj.get("id", "")).strip())
                slabel = normalize_voip_text(str(subj.get("label", "")).strip())
                spill = normalize_voip_text(str(subj.get("pill_label") or slabel).strip())
                if not sid or not slabel:
                    continue
                domain_tags.append(
                    GuideITSubjectTag(
                        id=sid,
                        domain_id=dom_id,
                        domain_code=dom_code,
                        domain_label=dom_label,
                        label=slabel,
                        pill_label=spill,
                        keywords=tuple(
                            normalize_voip_text(str(k).strip())
                            for k in (subj.get("keywords") or [])
                            if str(k).strip()
                        ),
                        is_general_tag=bool(subj.get("is_general_tag", False)),
                        playbook_count=None,
                        legacy_aliases=tuple(
                            str(a).strip() for a in (subj.get("legacy_aliases") or []) if str(a).strip()
                        ),
                    )
                )

        symptom_tags: list[dict[str, Any]] = []
        resolution_tags: list[dict[str, Any]] = []
        for node in raw.get("nodes") or []:
            if not isinstance(node, dict):
                continue
            axis = str(node.get("axis", "")).strip()
            if axis == "symptom":
                symptom_tags.append(dict(node))
            elif axis == "resolution":
                resolution_tags.append(dict(node))

        return LoadedTaxonomy(
            platform_tags=tuple(platform_tags),
            domain_tags=tuple(domain_tags),
            symptom_tags=tuple(symptom_tags),
            resolution_tags=tuple(resolution_tags),
            mode="bundled",
            taxonomy_export_path="",
            seed_path=str(seed),
        )

    def load_taxonomy(
        self,
        *,
        taxonomy_export_path: str | None = None,
        use_cache: bool = False,
    ) -> LoadedTaxonomy:
        """Load bundled taxonomy and merge live `taxonomy_export.json` read-only if valid."""
        if use_cache and taxonomy_export_path is None and self._cached_taxonomy is not None:
            return self._cached_taxonomy

        bundled = self.load_bundled_taxonomy()
        export_path_str = self._effective_taxonomy_path(taxonomy_export_path)
        live_tags: list[GuideITSubjectTag] | None = None

        if export_path_str:
            p = Path(export_path_str)
            try:
                if p.is_file():
                    raw_text = p.read_text(encoding="utf-8")
                    live_tags = parse_guideit_taxonomy_export(raw_text)
            except (OSError, UnicodeDecodeError):
                live_tags = None

        merged_domains, mode = merge_taxonomy_with_guideit(bundled.domain_tags, live_tags)
        loaded = LoadedTaxonomy(
            platform_tags=bundled.platform_tags,
            domain_tags=tuple(merged_domains),
            symptom_tags=bundled.symptom_tags,
            resolution_tags=bundled.resolution_tags,
            mode=mode,
            taxonomy_export_path=export_path_str if mode == "live_guideit" else "",
            seed_path=bundled.seed_path,
        )
        if taxonomy_export_path is None:
            self._cached_taxonomy = loaded
        return loaded

    def get_status_summary(self, *, taxonomy_export_path: str | None = None) -> tuple[str, str]:
        """Return `(mode, human_label)` for Settings and dialog sync badges."""
        loaded = self.load_taxonomy(taxonomy_export_path=taxonomy_export_path)
        if loaded.mode == "live_guideit":
            return "live_guideit", f"Live GuideIT Sync ({len(loaded.domain_tags)} Tags)"
        return "bundled", f"Bundled {len(loaded.domain_tags)} Tags"

    def open_in_guideit(
        self,
        *,
        domain_id: str | None = None,
        search_query: str | None = None,
        exe_path: str | None = None,
    ) -> tuple[bool, str]:
        """Launch GuideIT Master as a detached process with zero shell injection."""
        resolved_exe = str(exe_path).strip() if exe_path is not None else self.get_config().executable_path
        if not resolved_exe:
            detected = self.auto_detect_paths()
            resolved_exe = detected.executable_path
        if not resolved_exe:
            return (
                False,
                "GuideIT Master is not configured yet. Set the executable path in Preferences → GuideIT Master Bridge.",
            )

        exe_file = Path(resolved_exe)
        try:
            exists = exe_file.is_file()
        except OSError:
            exists = False
        if not exists:
            return (
                False,
                f"GuideIT Master executable was not found at '{resolved_exe}'. Update Preferences → GuideIT Master Bridge.",
            )

        cmd = build_guideit_launch_command(str(exe_file), domain=domain_id, search=search_query)
        if not cmd:
            return False, "Could not build GuideIT Master launch command."

        creationflags = 0
        if sys.platform == "win32":
            creationflags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP

        try:
            subprocess.Popen(
                cmd,
                creationflags=creationflags,
                close_fds=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            return False, f"Failed to launch GuideIT Master: {exc}"

        return True, "Opened in GuideIT Master"

    @staticmethod
    def to_selector_nodes(
        loaded: LoadedTaxonomy,
        *,
        custom_nodes: Sequence[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Convert a `LoadedTaxonomy` bundle into unified node dicts for `TaxonomyPillSelector`."""
        nodes: list[dict[str, Any]] = []

        for idx, plat in enumerate(loaded.platform_tags):
            nodes.append(
                {
                    "slug": plat.id,
                    "axis": "platform",
                    "label": plat.label,
                    "pill_label": plat.label,
                    "parent_slug": None,
                    "aliases": list(plat.keywords),
                    "keywords": list(plat.keywords),
                    "sort_order": idx + 1,
                    "is_active": True,
                    "is_custom": False,
                }
            )

        for idx, subj in enumerate(loaded.domain_tags):
            chip = DOMAIN_CHIP_LABELS.get(subj.domain_id, subj.domain_label)
            nodes.append(
                {
                    "slug": subj.id,
                    "axis": "domain",
                    "label": subj.label,
                    "pill_label": subj.pill_label,
                    "parent_slug": subj.domain_id,
                    "domain_id": subj.domain_id,
                    "domain_code": subj.domain_code,
                    "domain_label": subj.domain_label,
                    "domain_chip_label": chip,
                    "is_general_tag": bool(subj.is_general_tag),
                    "playbook_count": subj.playbook_count,
                    "legacy_aliases": list(subj.legacy_aliases),
                    "aliases": list(subj.keywords) + list(subj.legacy_aliases),
                    "keywords": list(subj.keywords),
                    "sort_order": 100 + idx,
                    "is_active": True,
                    "is_custom": False,
                }
            )

        for sym in loaded.symptom_tags:
            nodes.append(dict(sym))
        for res in loaded.resolution_tags:
            nodes.append(dict(res))

        if custom_nodes:
            existing_slugs = {str(n.get("slug", "")) for n in nodes}
            for cn in custom_nodes:
                if bool(cn.get("is_custom")) and str(cn.get("slug", "")) not in existing_slugs:
                    nodes.append(dict(cn))
                    existing_slugs.add(str(cn.get("slug", "")))

        return nodes
