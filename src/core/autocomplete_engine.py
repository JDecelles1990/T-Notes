"""Pure-Python Notepad++-style text auto-completion engine and bilingual EN/FR IT glossary.

Contains zero PySide6 and zero sqlite3 imports so it can be unit-tested and reused cleanly.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any, Iterable, Literal, Mapping, Optional
import unicodedata

# Persisted app_settings keys
AUTOCOMPLETE_ENABLED_KEY = "autocomplete_enabled"
AUTOCOMPLETE_MIN_CHARS_KEY = "autocomplete_min_chars"
AUTOCOMPLETE_ACCEPT_TAB_KEY = "autocomplete_accept_tab"
AUTOCOMPLETE_ACCEPT_ENTER_KEY = "autocomplete_accept_enter"
AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY = "autocomplete_include_open_tabs"
AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY = "autocomplete_include_it_glossary"
AUTOCOMPLETE_MAX_SUGGESTIONS_KEY = "autocomplete_max_suggestions"
AUTOCOMPLETE_INCLUDE_CUSTOM_KEY = "autocomplete_include_custom"
AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY = "autocomplete_custom_dictionary"

AUTOCOMPLETE_SETTING_KEYS: tuple[str, ...] = (
    AUTOCOMPLETE_ENABLED_KEY,
    AUTOCOMPLETE_MIN_CHARS_KEY,
    AUTOCOMPLETE_ACCEPT_TAB_KEY,
    AUTOCOMPLETE_ACCEPT_ENTER_KEY,
    AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY,
    AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY,
    AUTOCOMPLETE_MAX_SUGGESTIONS_KEY,
    AUTOCOMPLETE_INCLUDE_CUSTOM_KEY,
    AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY,
)

AutocompleteSource = Literal["custom", "ticket", "company", "tabs", "glossary"]
CustomDictAppendStatus = Literal["added", "duplicate", "invalid", "limit_reached"]

_INTERNAL_TOKEN_CHARS = ("-", "_", ".", "@")
_LEADING_TRIGGER_CHARS = (";", "/")
_LEADING_TRIGGER_BOUNDARIES = ("(", "[", "{", '"', "'")
_DIVIDER_LINE_RE = re.compile(r"^[-_=*]{3,}$")
_SUBTOKEN_SPLIT_RE = re.compile(r"[\s\-_.@/]+")
_WHITESPACE_RUN_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[^\W_]+(?:[-_.@][^\W_]+)*", re.UNICODE)

# Curated Bilingual EN/FR IT & MSP Glossary
BILINGUAL_IT_GLOSSARY: tuple[str, ...] = (
    # M365 / Entra / Exchange
    "Entra ID",
    "Exchange Online",
    "Exchange Online Protection",
    "Conditional Access",
    "Microsoft Defender",
    "SharePoint",
    "SharePoint Online",
    "OneDrive",
    "OneDrive for Business",
    "Intune",
    "Microsoft Purview",
    "Multi-Factor Authentication",
    "Microsoft Authenticator",
    "Distribution List",
    "Shared Mailbox",
    "UserPrincipalName",
    "Global Administrator",
    "Microsoft Teams",
    "Microsoft 365",
    "Security Defaults",
    "Single Sign-On",
    "App Registration",
    "Enterprise Application",
    "Audit Log",
    "Sign-In Logs",
    "Litigation Hold",
    "Auto-Reply",
    "Message Trace",
    "Quarantine",
    "SPF / DKIM / DMARC",
    "Hybrid Identity",
    # AD / Windows / Networking
    "Active Directory",
    "Group Policy",
    "Domain Controller",
    "BitLocker",
    "Sysinternals",
    "Event Viewer",
    "Resource Monitor",
    "Task Manager",
    "Device Manager",
    "Credential Manager",
    "Remote Desktop",
    "DNS",
    "DHCP",
    "VLAN",
    "Subnet",
    "Gateway",
    "AnyConnect",
    "WireGuard",
    "FortiClient",
    "OpenVPN",
    "HaloPSA",
    "NinjaRMM",
    "ServiceNow",
    "ConnectWise",
    "CIPP",
    "Keeper Security",
    "SentinelOne",
    "Windows Defender",
    "Windows Update",
    "PowerShell",
    "Local Administrator",
    # CLI / PowerShell
    "gpupdate /force",
    "gpresult /r",
    "ipconfig /flushdns",
    "ipconfig /all",
    "ipconfig /release",
    "ipconfig /renew",
    "nslookup",
    "Test-NetConnection",
    "Get-MgUser",
    "Get-MgAuditLogSignIn",
    "Get-Mailbox",
    "Get-MailboxPermission",
    "Get-MessageTrace",
    "Get-InboxRule",
    "Restart-Service",
    "Get-Service",
    "Get-EventLog",
    "Get-WinEvent",
    "sfc /scannow",
    "DISM /Online /Cleanup-Image /RestoreHealth",
    "chkdsk /f",
    "netstat -ano",
    "tracert",
    "whoami /all",
    "dsregcmd /status",
    "klist purge",
    "netsh winsock reset",
    # Quebec French IT / MSP
    "authentification",
    "boîte aux lettres",
    "boîte aux lettres partagée",
    "réinitialisation",
    "mot de passe",
    "connexion",
    "déconnexion",
    "courriel",
    "permissions",
    "licence",
    "escalade",
    "poste de travail",
    "imprimante",
    "redémarrage",
    "synchronisation",
    "vérification",
    "utilisateur",
    "serveur",
    "dépannage",
    "accès conditionnel",
    "partage",
    "sauvegarde",
    "pare-feu",
    "certificat",
    "billet",
    "résolution",
    "en attente",
    "verrouillage",
    "configuration",
    "autorisation",
    "redirection",
    "mise à jour",
    "réseau",
    "pilote",
    "session",
    "domaine",
    "approbation",
    "groupe de sécurité",
    "liste de distribution",
    "compte désactivé",
    "diagnostic",
    "incident",
)


@dataclass(frozen=True)
class AutocompleteConfig:
    """Immutable configuration for Notepad++-style editor auto-completion."""

    enabled: bool = True
    min_chars: int = 3
    accept_with_tab: bool = True
    accept_with_enter: bool = True
    include_open_tabs: bool = True
    include_it_glossary: bool = True
    max_suggestions: int = 8
    include_custom_dictionary: bool = True
    custom_dictionary_raw: str = ""


@dataclass(frozen=True)
class CustomDictionaryEntry:
    """Single parsed term or snippet entry from the user custom dictionary."""

    trigger: str
    insertion_text: str
    display_label: str
    is_snippet: bool


@dataclass(frozen=True)
class AutocompleteItem:
    """Ranked auto-completion suggestion rendered in AutocompletePopup."""

    text: str
    source: AutocompleteSource
    insertion_text: Optional[str] = None


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in ("true", "1", "yes", "on"):
            return True
        if norm in ("false", "0", "no", "off"):
            return False
    return default


def _parse_clamped_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return default
            parsed = int(text)
        elif isinstance(value, (int, float)):
            parsed = int(value)
        else:
            return default
    except (TypeError, ValueError):
        return default
    return max(low, min(high, parsed))


def _pick_value(raw: Mapping[str, Any], field_key: str, setting_key: str) -> tuple[bool, Any]:
    if setting_key in raw:
        return True, raw[setting_key]
    if field_key in raw:
        return True, raw[field_key]
    return False, None


def sanitize_autocomplete_config(raw: Mapping[str, Any] | AutocompleteConfig | None) -> AutocompleteConfig:
    """Normalizes invalid types and clamps integer bounds safely for AutocompleteConfig."""
    if isinstance(raw, AutocompleteConfig):
        return AutocompleteConfig(
            enabled=bool(raw.enabled),
            min_chars=_parse_clamped_int(raw.min_chars, 3, 2, 6),
            accept_with_tab=bool(raw.accept_with_tab),
            accept_with_enter=bool(raw.accept_with_enter),
            include_open_tabs=bool(raw.include_open_tabs),
            include_it_glossary=bool(raw.include_it_glossary),
            max_suggestions=_parse_clamped_int(raw.max_suggestions, 8, 4, 12),
            include_custom_dictionary=bool(raw.include_custom_dictionary),
            custom_dictionary_raw=raw.custom_dictionary_raw if isinstance(raw.custom_dictionary_raw, str) else "",
        )
    if not isinstance(raw, Mapping):
        return AutocompleteConfig()

    has_enabled, v_enabled = _pick_value(raw, "enabled", AUTOCOMPLETE_ENABLED_KEY)
    has_min, v_min = _pick_value(raw, "min_chars", AUTOCOMPLETE_MIN_CHARS_KEY)
    has_tab, v_tab = _pick_value(raw, "accept_with_tab", AUTOCOMPLETE_ACCEPT_TAB_KEY)
    has_enter, v_enter = _pick_value(raw, "accept_with_enter", AUTOCOMPLETE_ACCEPT_ENTER_KEY)
    has_tabs, v_tabs = _pick_value(raw, "include_open_tabs", AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY)
    has_glossary, v_glossary = _pick_value(raw, "include_it_glossary", AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY)
    has_max, v_max = _pick_value(raw, "max_suggestions", AUTOCOMPLETE_MAX_SUGGESTIONS_KEY)
    has_custom, v_custom = _pick_value(raw, "include_custom_dictionary", AUTOCOMPLETE_INCLUDE_CUSTOM_KEY)
    has_raw, v_raw = _pick_value(raw, "custom_dictionary_raw", AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY)

    custom_raw = v_raw if (has_raw and isinstance(v_raw, str)) else ""

    return AutocompleteConfig(
        enabled=_parse_bool(v_enabled, True) if has_enabled else True,
        min_chars=_parse_clamped_int(v_min, 3, 2, 6) if has_min else 3,
        accept_with_tab=_parse_bool(v_tab, True) if has_tab else True,
        accept_with_enter=_parse_bool(v_enter, True) if has_enter else True,
        include_open_tabs=_parse_bool(v_tabs, True) if has_tabs else True,
        include_it_glossary=_parse_bool(v_glossary, True) if has_glossary else True,
        max_suggestions=_parse_clamped_int(v_max, 8, 4, 12) if has_max else 8,
        include_custom_dictionary=_parse_bool(v_custom, True) if has_custom else True,
        custom_dictionary_raw=custom_raw,
    )


def autocomplete_config_to_settings(config: AutocompleteConfig) -> dict[str, str]:
    """Serializes a sanitized AutocompleteConfig into app_settings string pairs."""
    cfg = sanitize_autocomplete_config(config)
    return {
        AUTOCOMPLETE_ENABLED_KEY: "true" if cfg.enabled else "false",
        AUTOCOMPLETE_MIN_CHARS_KEY: str(cfg.min_chars),
        AUTOCOMPLETE_ACCEPT_TAB_KEY: "true" if cfg.accept_with_tab else "false",
        AUTOCOMPLETE_ACCEPT_ENTER_KEY: "true" if cfg.accept_with_enter else "false",
        AUTOCOMPLETE_INCLUDE_OPEN_TABS_KEY: "true" if cfg.include_open_tabs else "false",
        AUTOCOMPLETE_INCLUDE_IT_GLOSSARY_KEY: "true" if cfg.include_it_glossary else "false",
        AUTOCOMPLETE_MAX_SUGGESTIONS_KEY: str(cfg.max_suggestions),
        AUTOCOMPLETE_INCLUDE_CUSTOM_KEY: "true" if cfg.include_custom_dictionary else "false",
        AUTOCOMPLETE_CUSTOM_DICTIONARY_KEY: cfg.custom_dictionary_raw,
    }


def fold_text(value: str) -> str:
    """Case-folds and strips combining diacritics so accents match transparently."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFD", str(value))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.casefold()


def extract_word_prefix(
    block_text: str,
    col_in_block: int,
    *,
    allow_mid_word: bool = False,
) -> tuple[str, int, int]:
    """Extracts the active IT/prose word prefix immediately before col_in_block.

    Supports French accented letters, internal IT characters (`-`, `_`, `.`, `@`)
    attached to alphanumeric characters, and an optional single leading `;` or `/`
    snippet trigger character when starting a token.
    """
    if not block_text:
        return ("", 0, 0)
    col = max(0, min(int(col_in_block), len(block_text)))
    if col == 0:
        return ("", col, col)

    # Avoid mid-word popup spam unless manually triggered via Ctrl+Space
    if not allow_mid_word and col < len(block_text) and block_text[col].isalnum():
        return ("", col, col)

    # Caret must sit immediately after an alphanumeric character
    if not block_text[col - 1].isalnum():
        return ("", col, col)

    start = col
    while start > 0:
        ch = block_text[start - 1]
        if ch.isalnum():
            start -= 1
        elif ch in _INTERNAL_TOKEN_CHARS and start >= 2 and block_text[start - 2].isalnum():
            start -= 1
        else:
            break

    # Optional single leading snippet trigger (';mfa', '/flush') when at a token boundary
    if start > 0 and block_text[start - 1] in _LEADING_TRIGGER_CHARS:
        trig_idx = start - 1
        if (
            trig_idx == 0
            or block_text[trig_idx - 1].isspace()
            or block_text[trig_idx - 1] in _LEADING_TRIGGER_BOUNDARIES
        ):
            start = trig_idx

    return (block_text[start:col], start, col)


def tokenize_document_words(text: str, *, min_len: int = 3) -> list[str]:
    """Extracts unique IT/prose tokens from note text, preserving most-frequent/recent casing."""
    if not text:
        return []
    cleaned = text.replace("\ufffc", " ")
    threshold = max(1, int(min_len))

    casing_counts: dict[str, Counter[str]] = {}
    last_seen: dict[tuple[str, str], int] = {}
    first_order: dict[str, int] = {}
    seq = 0

    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped or _DIVIDER_LINE_RE.fullmatch(stripped):
            continue
        for match in _TOKEN_RE.finditer(stripped):
            tok = match.group(0)
            if len(tok) < threshold:
                continue
            if not any(ch.isalpha() for ch in tok):
                continue
            folded = fold_text(tok)
            if not folded:
                continue
            seq += 1
            if folded not in casing_counts:
                casing_counts[folded] = Counter()
                first_order[folded] = seq
            casing_counts[folded][tok] += 1
            last_seen[(folded, tok)] = seq

    results: list[str] = []
    for folded in first_order:
        counts = casing_counts[folded]
        best_tok = max(counts.keys(), key=lambda t: (counts[t], last_seen[(folded, t)]))
        results.append(best_tok)
    return results


def _build_snippet_preview(trigger: str, body: str, max_len: int = 48) -> str:
    single_line = _WHITESPACE_RUN_RE.sub(" ", body).strip()
    label = f"{trigger} → {single_line}"
    if len(label) > max_len:
        return label[: max_len - 1].rstrip() + "…"
    return label


def parse_custom_dictionary(raw_text: str, *, max_entries: int = 500) -> list[CustomDictionaryEntry]:
    """Parses plain terms and `trigger => expansion` snippets from raw UTF-8 text."""
    if not raw_text or max_entries <= 0:
        return []

    entries: list[CustomDictionaryEntry] = []
    seen_triggers: set[str] = set()

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if len(line) > 1000:
            line = line[:1000].strip()
        if not line:
            continue

        if "=>" in line:
            raw_trigger, raw_body = line.split("=>", 1)
            trigger = raw_trigger.strip()
            body = raw_body.strip()
            if not trigger or not body:
                continue
            insertion = body.replace("\\n", "\n")
            folded_trig = fold_text(trigger)
            if not folded_trig or folded_trig in seen_triggers:
                continue
            seen_triggers.add(folded_trig)
            entries.append(
                CustomDictionaryEntry(
                    trigger=trigger,
                    insertion_text=insertion,
                    display_label=_build_snippet_preview(trigger, insertion),
                    is_snippet=True,
                )
            )
        else:
            folded_term = fold_text(line)
            if not folded_term or folded_term in seen_triggers:
                continue
            seen_triggers.add(folded_term)
            entries.append(
                CustomDictionaryEntry(
                    trigger=line,
                    insertion_text=line,
                    display_label=line,
                    is_snippet=False,
                )
            )

        if len(entries) >= max_entries:
            break

    return entries


def normalize_dictionary_candidate(selection: str, *, max_len: int = 200) -> Optional[str]:
    """Normalizes highlighted editor text into a safe custom dictionary term, or None if invalid."""
    if not isinstance(selection, str):
        return None
    cleaned = selection.replace("\ufffc", "")
    cleaned = cleaned.replace("\u2029", " ").replace("\u2028", " ")
    cleaned = _WHITESPACE_RUN_RE.sub(" ", cleaned).strip()
    if len(cleaned) < 2 or len(cleaned) > max_len:
        return None
    if "=>" in cleaned:
        return None
    return cleaned


def append_to_custom_dictionary(
    raw_text: str,
    selection: str,
    *,
    max_entries: int = 500,
) -> tuple[str, CustomDictAppendStatus]:
    """Appends a validated selection term to raw dictionary text while preserving comments/order."""
    base_raw = raw_text if isinstance(raw_text, str) else ""
    candidate = normalize_dictionary_candidate(selection)
    if candidate is None:
        return base_raw, "invalid"

    existing = parse_custom_dictionary(base_raw, max_entries=max_entries)
    folded_candidate = fold_text(candidate)
    if any(fold_text(entry.trigger) == folded_candidate for entry in existing):
        return base_raw, "duplicate"

    if len(existing) >= max_entries:
        return base_raw, "limit_reached"

    if not base_raw:
        return candidate, "added"
    separator = "" if base_raw.endswith("\n") else "\n"
    return f"{base_raw}{separator}{candidate}", "added"


def _match_score(folded_prefix: str, candidate: str, *, allow_substring: bool) -> Optional[int]:
    folded_cand = fold_text(candidate)
    if not folded_cand:
        return None
    if folded_cand.startswith(folded_prefix):
        return 0
    for part in _SUBTOKEN_SPLIT_RE.split(folded_cand):
        if part and part.startswith(folded_prefix):
            return 1
    if allow_substring and len(folded_prefix) >= 3 and folded_prefix in folded_cand:
        return 2
    return None


def rank_suggestions(
    prefix: str,
    active_ticket_words: Iterable[str],
    open_tab_words: Iterable[str] = (),
    company_words: Iterable[str] = (),
    glossary_words: Iterable[str] = (),
    max_results: int = 8,
    *,
    custom_entries: Iterable[CustomDictionaryEntry] = (),
) -> list[AutocompleteItem]:
    """Ranks auto-completion suggestions across strict priority tiers:
    custom > ticket > company > tabs > glossary.
    """
    folded_prefix = fold_text(prefix)
    limit = max(0, int(max_results))
    if not folded_prefix or limit == 0:
        return []

    results: list[AutocompleteItem] = []
    seen: set[str] = set()

    # Tier 1: Custom user dictionary & snippets
    custom_matches: list[tuple[int, int, str, AutocompleteItem]] = []
    for entry in custom_entries:
        if not isinstance(entry, CustomDictionaryEntry):
            continue
        folded_trig = fold_text(entry.trigger)
        if not folded_trig:
            continue
        if entry.is_snippet:
            # Allow exact trigger match so users can expand ';mfa' or 'gpuf'
            if fold_text(entry.insertion_text) == folded_prefix:
                continue
        else:
            if folded_trig == folded_prefix:
                continue

        score = _match_score(folded_prefix, entry.trigger, allow_substring=False)
        if score is None:
            continue
        item = AutocompleteItem(
            text=entry.display_label,
            source="custom",
            insertion_text=entry.insertion_text,
        )
        custom_matches.append((score, len(entry.trigger), folded_trig, item))

    custom_matches.sort(key=lambda row: (row[0], row[1], row[2]))
    for _score, _length, folded_trig, item in custom_matches:
        if folded_trig in seen:
            continue
        seen.add(folded_trig)
        results.append(item)
        if len(results) >= limit:
            return results

    # Tiers 2–5: ticket > company > tabs > glossary
    tiers: tuple[tuple[AutocompleteSource, Iterable[str], bool], ...] = (
        ("ticket", active_ticket_words, True),
        ("company", company_words, False),
        ("tabs", open_tab_words, False),
        ("glossary", glossary_words, False),
    )

    for source, candidates, allow_sub in tiers:
        tier_matches: list[tuple[int, int, str, str]] = []
        tier_seen: set[str] = set()
        for raw_cand in candidates:
            if not isinstance(raw_cand, str):
                continue
            cand = raw_cand.strip()
            if not cand:
                continue
            folded_cand = fold_text(cand)
            if not folded_cand or folded_cand == folded_prefix or folded_cand in seen or folded_cand in tier_seen:
                continue
            score = _match_score(folded_prefix, cand, allow_substring=allow_sub)
            if score is None:
                continue
            tier_seen.add(folded_cand)
            tier_matches.append((score, len(cand), folded_cand, cand))

        tier_matches.sort(key=lambda row: (row[0], row[1], row[2]))
        for _score, _length, folded_cand, cand in tier_matches:
            seen.add(folded_cand)
            results.append(AutocompleteItem(text=cand, source=source))
            if len(results) >= limit:
                return results

    return results
