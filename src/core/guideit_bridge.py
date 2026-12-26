"""Pure-Python GuideIT Master bridge contract parser, taxonomy merger, and launcher helpers.

Zero PySide6 imports, zero sqlite3 imports, and zero sibling database access.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Literal, Mapping, Sequence, TypeVar
import unicodedata

GUIDEIT_TAXONOMY_SCHEMA = "guideit.taxonomy.v1"
GUIDEIT_EXE_SETTING_KEY = "guideit_executable_path"
GUIDEIT_TAXONOMY_SETTING_KEY = "guideit_taxonomy_export_path"

MACOS_PLATFORM_ID = "platform::macos"
MACOS_SUBJECT_ID = "07_macOS_Mobile_MDM::macos"

DOMAIN_CHIP_LABELS: dict[str, str] = {
    "01_Identity_AD_Entra": "01 Identity",
    "02_M365_Email_Collab": "02 M365",
    "03_Windows_Endpoints": "03 Windows",
    "04_Network_VPN_VoIP": "04 Network/VoIP",
    "05_Printers_Devices": "05 Printers",
    "06_Security_Access": "06 Security",
    "07_macOS_Mobile_MDM": "07 macOS/MDM",
    "08_Servers_Cloud_Infra": "08 Servers/Cloud",
    "09_Apps_LOB": "09 Apps/LOB",
}

PLATFORM_TO_DOMAIN_FALLBACK: dict[str, tuple[str, str | None]] = {
    "platform::macos": ("07_macOS_Mobile_MDM", None),
    "platform::windows": ("03_Windows_Endpoints", None),
    "platform::cloud-m365": ("02_M365_Email_Collab", None),
    "platform::linux": ("08_Servers_Cloud_Infra", "Linux"),
    "platform::mobile": ("07_macOS_Mobile_MDM", None),
}

# Bidirectional mappings between legacy T-Notes slugs/labels and canonical GuideIT IDs
LEGACY_TO_CANONICAL_DOMAIN_SLUG: dict[str, str] = {
    "domain.identity": "01_Identity_AD_Entra",
    "domain.identity.entra_mfa": "01_Identity_AD_Entra::lockout-mfa-account-recovery",
    "domain.identity.ad_gpo": "01_Identity_AD_Entra::active-directory-gpo-hybrid-sync",
    "domain.m365": "02_M365_Email_Collab",
    "domain.m365.exchange": "02_M365_Email_Collab::outlook-exchange-mail-flow",
    "domain.m365.teams_sharepoint": "02_M365_Email_Collab::docs-onedrive-teams-collab",
    "domain.endpoint": "03_Windows_Endpoints",
    "domain.endpoint.windows_os": "03_Windows_Endpoints::bitlocker-bsod-performance",
    "domain.endpoint.intune_rmm": "07_macOS_Mobile_MDM::intune-enrollment-autopilot-compliance",
    "domain.network": "04_Network_VPN_VoIP",
    "domain.network.vpn_dns_wifi": "04_Network_VPN_VoIP::dns-dhcp-wifi-voip",
    "domain.hardware": "05_Printers_Devices",
    "domain.hardware.printers_peripherals": "05_Printers_Devices::printers-spooler-scan-to-email",
    "domain.security": "06_Security_Access",
    "domain.security.defender_phishing": "06_Security_Access::phishing-triage-risky-sign-in-containment",
}

CANONICAL_TO_LEGACY_DOMAIN_SLUGS: dict[str, tuple[str, ...]] = {}
for _legacy, _canonical in LEGACY_TO_CANONICAL_DOMAIN_SLUG.items():
    CANONICAL_TO_LEGACY_DOMAIN_SLUGS.setdefault(_canonical, ())
    CANONICAL_TO_LEGACY_DOMAIN_SLUGS[_canonical] = CANONICAL_TO_LEGACY_DOMAIN_SLUGS[_canonical] + (_legacy,)

LEGACY_LABEL_TO_CANONICAL_SLUG: dict[str, str] = {
    "Identity › Entra / MFA": "01_Identity_AD_Entra::lockout-mfa-account-recovery",
    "Identity › Active Directory / GPO": "01_Identity_AD_Entra::active-directory-gpo-hybrid-sync",
    "M365 › Exchange": "02_M365_Email_Collab::outlook-exchange-mail-flow",
    "M365 › Teams / SharePoint": "02_M365_Email_Collab::docs-onedrive-teams-collab",
    "Endpoint › Windows OS": "03_Windows_Endpoints::bitlocker-bsod-performance",
    "Endpoint › Intune / RMM": "07_macOS_Mobile_MDM::intune-enrollment-autopilot-compliance",
    "Network › VPN / DNS / Wi-Fi": "04_Network_VPN_VoIP::dns-dhcp-wifi-voip",
    "Hardware › Printers / Peripherals": "05_Printers_Devices::printers-spooler-scan-to-email",
    "Security › Defender / Phishing": "06_Security_Access::phishing-triage-risky-sign-in-containment",
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_MAX_SEARCH_LEN = 160

_T = TypeVar("_T")


@dataclass(frozen=True)
class GuideITBridgeConfig:
    """User-configured filesystem paths for the decoupled GuideIT Master bridge."""

    executable_path: str = ""
    taxonomy_export_path: str = ""


@dataclass(frozen=True)
class PlatformTag:
    """Canonical platform pill definition (`platform::*`)."""

    id: str
    label: str
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class GuideITSubjectTag:
    """Canonical GuideIT domain/subject taxonomy entry."""

    id: str
    domain_id: str
    domain_code: str
    domain_label: str
    label: str
    pill_label: str
    keywords: tuple[str, ...] = ()
    is_general_tag: bool = False
    playbook_count: int | None = None
    legacy_aliases: tuple[str, ...] = ()


def fold_text(text: str) -> str:
    """Return NFKD diacritic-stripped, case-folded text for EN/FR matching."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.casefold()


def normalize_voip_text(text: str) -> str:
    """Normalize common OCR/typo `VolP` to `VoIP`."""
    if not text:
        return ""
    return text.replace("VolP", "VoIP").replace("volp", "VoIP")


def _normalize_match_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold_text(normalize_voip_text(text))).strip()


def _extract_keyword_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        val = normalize_voip_text(str(item).strip())
        key = val.casefold()
        if val and key not in seen:
            seen.add(key)
            out.append(val)
    return tuple(out)


def _extract_playbook_count(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        count = int(raw)
        return count if count >= 0 else None
    except (TypeError, ValueError):
        return None


def parse_guideit_taxonomy_export(raw_json: str | dict[str, Any]) -> list[GuideITSubjectTag] | None:
    """Strictly validate and parse a `guideit.taxonomy.v1` JSON payload.

    Returns `None` safely on missing, malformed, or unsupported schemas without raising.
    """
    payload: Any
    if isinstance(raw_json, dict):
        payload = raw_json
    elif isinstance(raw_json, str):
        text = raw_json.strip()
        if not text:
            return None
        try:
            payload = json.loads(text)
        except (ValueError, TypeError):
            return None
    else:
        return None

    if not isinstance(payload, dict):
        return None
    if payload.get("schema") != GUIDEIT_TAXONOMY_SCHEMA:
        return None

    domains = payload.get("domains")
    if not isinstance(domains, list):
        return None

    parsed: list[GuideITSubjectTag] = []
    seen_ids: set[str] = set()

    for dom in domains:
        if not isinstance(dom, dict):
            return None
        domain_id = normalize_voip_text(str(dom.get("id", "")).strip())
        domain_code = str(dom.get("code", "")).strip()
        domain_label = normalize_voip_text(str(dom.get("label", "")).strip())
        subjects = dom.get("subjects")
        if not domain_id or not domain_label or not isinstance(subjects, list):
            return None
        if not domain_code and "_" in domain_id:
            domain_code = domain_id.split("_", 1)[0]

        for subj in subjects:
            if not isinstance(subj, dict):
                return None
            subj_id = normalize_voip_text(str(subj.get("id", "")).strip())
            label = normalize_voip_text(str(subj.get("label", "")).strip())
            pill_label = normalize_voip_text(str(subj.get("pill_label") or label).strip())
            if not subj_id or not label or "::" not in subj_id:
                return None
            if subj_id in seen_ids:
                continue
            seen_ids.add(subj_id)

            is_general = bool(subj.get("is_general_tag", False))
            if subj_id == MACOS_SUBJECT_ID:
                is_general = True

            parsed.append(
                GuideITSubjectTag(
                    id=subj_id,
                    domain_id=domain_id,
                    domain_code=domain_code,
                    domain_label=domain_label,
                    label=label,
                    pill_label=pill_label,
                    keywords=_extract_keyword_tuple(subj.get("keywords")),
                    is_general_tag=is_general,
                    playbook_count=_extract_playbook_count(subj.get("playbook_count")),
                    legacy_aliases=_extract_keyword_tuple(subj.get("legacy_aliases")),
                )
            )

    return parsed


def _merge_keywords(*groups: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for grp in groups:
        for kw in grp:
            clean = normalize_voip_text(str(kw).strip())
            key = fold_text(clean)
            if clean and key not in seen:
                seen.add(key)
                out.append(clean)
    return tuple(out)


def _sort_domain_subjects(tags: Sequence[GuideITSubjectTag]) -> list[GuideITSubjectTag]:
    """Keep subjects ordered by domain code, with `07_macOS_Mobile_MDM::macos` first inside Domain 07."""
    # Preserve relative order within each domain while floating general tags (and macOS) to the top.
    by_domain: dict[str, list[GuideITSubjectTag]] = {}
    domain_order: list[str] = []
    for tag in tags:
        if tag.domain_id not in by_domain:
            by_domain[tag.domain_id] = []
            domain_order.append(tag.domain_id)
        by_domain[tag.domain_id].append(tag)

    ordered: list[GuideITSubjectTag] = []
    for dom_id in sorted(domain_order, key=lambda d: (next((t.domain_code for t in by_domain[d] if t.domain_code), d), d)):
        items = by_domain[dom_id]
        generals = [t for t in items if t.is_general_tag or t.id == MACOS_SUBJECT_ID]
        specifics = [t for t in items if t not in generals]
        # Ensure exact macOS tag is first among general tags in Domain 07
        generals.sort(key=lambda t: (0 if t.id == MACOS_SUBJECT_ID else 1))
        ordered.extend(generals)
        ordered.extend(specifics)
    return ordered


def merge_taxonomy_with_guideit(
    bundled_tags: Sequence[GuideITSubjectTag],
    live_tags: Sequence[GuideITSubjectTag] | None,
) -> tuple[list[GuideITSubjectTag], Literal["live_guideit", "bundled"]]:
    """Merge live GuideIT subjects onto the bundled 28-tag baseline by canonical ID.

    Preserves T-Notes `legacy_aliases` and guarantees `07_macOS_Mobile_MDM::macos` stays present.
    Never modifies or drops `Platform` tags (handled separately by the caller).
    """
    if not live_tags:
        return _sort_domain_subjects(list(bundled_tags)), "bundled"

    bundled_by_id: dict[str, GuideITSubjectTag] = {t.id: t for t in bundled_tags}
    merged_by_id: dict[str, GuideITSubjectTag] = dict(bundled_by_id)
    order: list[str] = [t.id for t in bundled_tags]

    for live in live_tags:
        existing = bundled_by_id.get(live.id)
        if existing is not None:
            merged_by_id[live.id] = GuideITSubjectTag(
                id=existing.id,
                domain_id=live.domain_id or existing.domain_id,
                domain_code=live.domain_code or existing.domain_code,
                domain_label=normalize_voip_text(live.domain_label or existing.domain_label),
                label=normalize_voip_text(live.label or existing.label),
                pill_label=normalize_voip_text(live.pill_label or existing.pill_label),
                keywords=_merge_keywords(existing.keywords, live.keywords),
                is_general_tag=bool(existing.is_general_tag or live.is_general_tag or existing.id == MACOS_SUBJECT_ID),
                playbook_count=live.playbook_count if live.playbook_count is not None else existing.playbook_count,
                legacy_aliases=_merge_keywords(existing.legacy_aliases, live.legacy_aliases),
            )
        else:
            merged_by_id[live.id] = GuideITSubjectTag(
                id=live.id,
                domain_id=live.domain_id,
                domain_code=live.domain_code,
                domain_label=normalize_voip_text(live.domain_label),
                label=normalize_voip_text(live.label),
                pill_label=normalize_voip_text(live.pill_label or live.label),
                keywords=live.keywords,
                is_general_tag=bool(live.is_general_tag or live.id == MACOS_SUBJECT_ID),
                playbook_count=live.playbook_count,
                legacy_aliases=live.legacy_aliases,
            )
            order.append(live.id)

    merged_list = [merged_by_id[tid] for tid in order]
    # Guarantee 07_macOS_Mobile_MDM::macos is always present if bundled had it
    if MACOS_SUBJECT_ID in bundled_by_id and not any(t.id == MACOS_SUBJECT_ID for t in merged_list):
        merged_list.append(bundled_by_id[MACOS_SUBJECT_ID])

    return _sort_domain_subjects(merged_list), "live_guideit"


def _tag_search_haystack(tag: Any) -> str:
    parts: list[str] = []
    if isinstance(tag, Mapping):
        for key in ("id", "slug", "label", "pill_label", "domain_label", "domain_id"):
            val = tag.get(key)
            if val:
                parts.append(str(val))
        for seq_key in ("keywords", "aliases", "legacy_aliases"):
            seq = tag.get(seq_key)
            if isinstance(seq, (list, tuple)):
                parts.extend(str(item) for item in seq if item)
    else:
        for attr in ("id", "slug", "label", "pill_label", "domain_label", "domain_id"):
            val = getattr(tag, attr, None)
            if val:
                parts.append(str(val))
        for seq_attr in ("keywords", "aliases", "legacy_aliases"):
            seq = getattr(tag, seq_attr, None)
            if isinstance(seq, (list, tuple)):
                parts.extend(str(item) for item in seq if item)
    return fold_text(normalize_voip_text(" ".join(parts)))


def filter_tags_by_query(tags: Sequence[_T], query: str) -> list[_T]:
    """Filter tags with accent-folded case-insensitive multi-token matching."""
    q = fold_text(normalize_voip_text(query or "")).strip()
    if not q:
        return list(tags)
    tokens = [tok for tok in q.split() if tok]
    if not tokens:
        return list(tags)
    matched: list[_T] = []
    for tag in tags:
        haystack = _tag_search_haystack(tag)
        if all(tok in haystack for tok in tokens):
            matched.append(tag)
    return matched


def _score_keywords_against_text(norm_text: str, words: set[str], keywords: Sequence[str]) -> tuple[float, int]:
    if not norm_text:
        return 0.0, 0
    padded = f" {norm_text} "
    score = 0.0
    hits = 0
    seen_kw_norms: set[str] = set()
    for kw in keywords:
        kw_norm = _normalize_match_text(kw)
        if not kw_norm or kw_norm in seen_kw_norms:
            continue
        seen_kw_norms.add(kw_norm)
        kw_words = kw_norm.split()
        if len(kw_words) == 1:
            if kw_norm in words:
                score += 2.0
                hits += 1
        else:
            if f" {kw_norm} " in padded:
                score += 2.8
                hits += 1
    return score, hits


def suggest_platform_tags(
    ticket_text: str,
    platform_tags: Sequence[PlatformTag],
    *,
    max_results: int = 2,
) -> list[str]:
    """Suggest up to `max_results` canonical `platform::*` IDs from ticket text."""
    norm_text = _normalize_match_text(ticket_text or "")
    if not norm_text:
        return []
    words = set(norm_text.split())
    scored: list[tuple[float, int, str]] = []
    for tag in platform_tags:
        score, hits = _score_keywords_against_text(norm_text, words, tag.keywords)
        if score > 0.0:
            scored.append((score, hits, tag.id))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [item[2] for item in scored[: max(1, int(max_results))]]


def suggest_domain_tags(
    ticket_text: str,
    domain_tags: Sequence[GuideITSubjectTag],
    *,
    max_results: int = 4,
) -> list[str]:
    """Suggest up to `max_results` canonical GuideIT domain/subject IDs from EN/FR text."""
    norm_text = _normalize_match_text(ticket_text or "")
    if not norm_text:
        return []
    words = set(norm_text.split())
    scored: list[tuple[float, int, int, str]] = []
    for tag in domain_tags:
        kw_list = list(tag.keywords) + list(tag.legacy_aliases)
        score, hits = _score_keywords_against_text(norm_text, words, kw_list)
        if score > 0.0:
            # Prefer general macOS tag slightly on ties when macOS terms are present so it surfaces clearly.
            general_tiebreak = 0 if tag.id == MACOS_SUBJECT_ID else 1
            scored.append((score, hits, -general_tiebreak, tag.id))
    scored.sort(key=lambda item: (-item[0], -item[1], -item[2], item[3]))
    return [item[3] for item in scored[: max(1, int(max_results))]]


def resolve_guideit_launch_hint(
    selected_domain_ids: Sequence[str],
    selected_platform_ids: Sequence[str],
    fallback_query: str = "",
) -> tuple[str | None, str | None]:
    """Resolve `(domain_id, search_query)` launch hints for GuideIT Master.

    Uses the first selected/suggested domain tag's `domain_id` when available, otherwise
    maps selected `platform::*` tags through `PLATFORM_TO_DOMAIN_FALLBACK`.
    """
    clean_fallback = _sanitize_search_arg(fallback_query)

    for raw_dom in selected_domain_ids:
        dom = str(raw_dom or "").strip()
        if not dom:
            continue
        # Handle legacy slugs gracefully
        if dom in LEGACY_TO_CANONICAL_DOMAIN_SLUG:
            dom = LEGACY_TO_CANONICAL_DOMAIN_SLUG[dom]
        domain_id = dom.split("::", 1)[0] if "::" in dom else dom
        if domain_id in DOMAIN_CHIP_LABELS or "_" in domain_id:
            return domain_id, clean_fallback

    for raw_plat in selected_platform_ids:
        plat = str(raw_plat or "").strip()
        if plat in PLATFORM_TO_DOMAIN_FALLBACK:
            mapped_domain, mapped_search = PLATFORM_TO_DOMAIN_FALLBACK[plat]
            return mapped_domain, mapped_search if mapped_search is not None else clean_fallback

    return None, clean_fallback


def _sanitize_search_arg(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = _CONTROL_CHARS_RE.sub(" ", str(value))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None
    return cleaned[:_MAX_SEARCH_LEN]


def build_guideit_launch_command(
    exe_path: str,
    *,
    domain: str | None = None,
    search: str | None = None,
) -> list[str] | None:
    """Build a sanitized argv list for detached `subprocess.Popen` (never `shell=True`)."""
    exe = _CONTROL_CHARS_RE.sub("", str(exe_path or "")).strip()
    if not exe:
        return None
    cmd = [exe]
    clean_domain = _CONTROL_CHARS_RE.sub("", str(domain or "")).strip()
    if clean_domain:
        cmd.extend(["--domain", clean_domain[:120]])
    clean_search = _sanitize_search_arg(search)
    if clean_search:
        cmd.extend(["--search", clean_search])
    return cmd


def expand_filter_slugs_for_history(slug: str) -> list[str]:
    """Expand a filter slug/label into equivalent slugs for History Search & Drawer queries.

    - Filtering by `macOS` (`platform::macos` or `07_macOS_Mobile_MDM::macos`) matches both.
    - Legacy `domain.*` slugs/labels map bidirectionally to canonical GuideIT IDs.
    """
    raw = str(slug or "").strip()
    if not raw:
        return []

    resolved: list[str] = []

    def _add(val: str) -> None:
        v = str(val or "").strip()
        if v and v not in resolved:
            resolved.append(v)

    _add(raw)

    # Support legacy display labels (e.g. "M365 › Exchange")
    if raw in LEGACY_LABEL_TO_CANONICAL_SLUG:
        _add(LEGACY_LABEL_TO_CANONICAL_SLUG[raw])

    # Expand macOS cross-axis convenience match
    if raw in (MACOS_PLATFORM_ID, MACOS_SUBJECT_ID):
        _add(MACOS_PLATFORM_ID)
        _add(MACOS_SUBJECT_ID)

    # Legacy -> Canonical
    if raw in LEGACY_TO_CANONICAL_DOMAIN_SLUG:
        _add(LEGACY_TO_CANONICAL_DOMAIN_SLUG[raw])

    # Canonical -> Legacy
    for entry in list(resolved):
        for leg in CANONICAL_TO_LEGACY_DOMAIN_SLUGS.get(entry, ()):
            _add(leg)

    # If a parent GuideIT domain is selected (e.g. 02_M365_Email_Collab), also include its legacy parent
    # and any legacy child slugs mapped into its subjects.
    if "::" not in raw and raw in DOMAIN_CHIP_LABELS:
        for leg, canon in LEGACY_TO_CANONICAL_DOMAIN_SLUG.items():
            if canon == raw or canon.startswith(f"{raw}::"):
                _add(leg)

    return resolved
