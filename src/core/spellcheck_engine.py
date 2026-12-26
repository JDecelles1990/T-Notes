"""Pure-Python offline bilingual (EN/FR) IT-safe spell-check engine.

Contains zero PySide6 and zero sqlite3 imports so it can be unit-tested and
reused independently of the GUI layer.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
import threading
from typing import Any, Iterable, Literal, Mapping, Optional

from src.core.autocomplete_engine import BILINGUAL_IT_GLOSSARY

logger = logging.getLogger(__name__)

# Persisted app_settings keys (kept separate from the 10-toggle NotepadPPFeaturesConfig)
SPELLCHECK_ENABLED_KEY = "editor_spellcheck_enabled"
SPELLCHECK_LANGUAGE_KEY = "editor_spellcheck_language"

SPELLCHECK_SETTING_KEYS: tuple[str, ...] = (
    SPELLCHECK_ENABLED_KEY,
    SPELLCHECK_LANGUAGE_KEY,
)

SpellCheckLanguage = Literal["bilingual", "en", "fr"]
_VALID_LANGUAGES: tuple[SpellCheckLanguage, ...] = ("bilingual", "en", "fr")

MAX_CHECKABLE_LINE_LENGTH = 500
MIN_CHECKABLE_WORD_LENGTH = 3
MAX_CHECKABLE_WORD_LENGTH = 45

# First entry of the French section inside BILINGUAL_IT_GLOSSARY
_FRENCH_GLOSSARY_MARKER = "authentification"

# French elision prefixes ordered longest-first (apostrophes normalized to straight ')
_FRENCH_ELISION_PREFIXES: tuple[str, ...] = (
    "jusqu'",
    "lorsqu'",
    "puisqu'",
    "quoiqu'",
    "presqu'",
    "qu'",
    "l'",
    "d'",
    "n'",
    "s'",
    "j'",
    "c'",
    "m'",
    "t'",
)

# Supplemental English/French IT words absent from the default pyspellchecker frequency blobs
_EXTRA_EN_SEED_WORDS: tuple[str, ...] = (
    "inbox",
    "screenshot",
    "screenshots",
)
_EXTRA_FR_SEED_WORDS: tuple[str, ...] = (
    "courriel",
    "aujourd'hui",
    "quelqu'un",
    "réinitialisation",
)

# Compound IT token masks (replaced 1-for-1 with spaces to preserve exact column offsets)
_COMPOUND_MASK_PATTERNS: tuple[re.Pattern[str], ...] = (
    # URLs
    re.compile(r"(?:https?|ftp|file)://[^\s<>\"')\]};,]+|mailto:[^\s<>\"')\]};,]+|\bwww\.[^\s<>\"')\]};,]+", re.IGNORECASE),
    # Emails / UPNs
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    # Registry hives
    re.compile(r"\b(?:HKLM|HKCU|HKCR|HKU|HKCC|HKEY_[A-Z_]+)\\[^\s<>\"')\],;]*", re.IGNORECASE),
    # Windows drive paths
    re.compile(r"\b[A-Za-z]:\\[^\s<>\"')\],;]*"),
    # UNC paths
    re.compile(r"\\\\[A-Za-z0-9._-]+(?:\\[^\s<>\"')\],;]*)*"),
    # Unix paths and CLI switches starting with '/' at a boundary
    re.compile(r"(?:(?<=^)|(?<=[\s(\[\"'=:,]))/[A-Za-z0-9._/-]+"),
    # GUIDs
    re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    # Hex literals
    re.compile(r"\b0[xX][0-9a-fA-F]+\b"),
    # MAC addresses
    re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b"),
    # IPv4 (+ optional CIDR or port)
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2}|:\d{1,5})?\b"),
    # IPv6 addresses
    re.compile(r"(?<![A-Za-z0-9])(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{0,4}(?![A-Za-z0-9])|(?<![A-Za-z0-9])::[0-9a-fA-F:]+"),
    # Ticket IDs (INC-40291, REQ-102, #456)
    re.compile(r"\b[A-Za-z]{2,8}-\d+\b|#\d+\b"),
    # PowerShell Verb-Noun cmdlets (Get-Mailbox, Set-ADUser, Test-NetConnection)
    re.compile(r"\b[A-Z][a-z]+-[A-Z][A-Za-z0-9]*\b"),
    # Underscore code/config identifiers
    re.compile(r"\b[A-Za-z0-9]+_[A-Za-z0-9_]+\b"),
)

_WORD_TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_WHITELIST_SPLIT_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


@dataclass(frozen=True)
class SpellCheckConfig:
    """Immutable configuration for offline bilingual (EN/FR) spell-checking."""

    enabled: bool = True
    language: SpellCheckLanguage = "bilingual"


@dataclass(frozen=True)
class MisspelledSpan:
    """Character span of a misspelled word relative to the scanned text."""

    start: int
    length: int
    word: str

    @property
    def end(self) -> int:
        return self.start + self.length


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value in (0, 1):
            return bool(value)
        return default
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in ("true", "1", "yes", "on"):
            return True
        if norm in ("false", "0", "no", "off"):
            return False
    return default


def _normalize_language(value: Any, default: SpellCheckLanguage = "bilingual") -> SpellCheckLanguage:
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in _VALID_LANGUAGES:
            return norm  # type: ignore[return-value]
    return default


def sanitize_spellcheck_config(
    raw: Mapping[str, Any] | SpellCheckConfig | None,
) -> SpellCheckConfig:
    """Normalizes a SpellCheckConfig or mapping keyed by app_settings keys or field names."""
    if isinstance(raw, SpellCheckConfig):
        return SpellCheckConfig(
            enabled=_parse_bool(raw.enabled, True),
            language=_normalize_language(raw.language, "bilingual"),
        )
    if not isinstance(raw, Mapping):
        return SpellCheckConfig()

    if SPELLCHECK_ENABLED_KEY in raw:
        enabled = _parse_bool(raw.get(SPELLCHECK_ENABLED_KEY), True)
    elif "enabled" in raw:
        enabled = _parse_bool(raw.get("enabled"), True)
    else:
        enabled = True

    if SPELLCHECK_LANGUAGE_KEY in raw:
        language = _normalize_language(raw.get(SPELLCHECK_LANGUAGE_KEY), "bilingual")
    elif "language" in raw:
        language = _normalize_language(raw.get("language"), "bilingual")
    else:
        language = "bilingual"

    return SpellCheckConfig(enabled=enabled, language=language)


def spellcheck_config_to_settings(config: SpellCheckConfig) -> dict[str, str]:
    """Serializes a sanitized SpellCheckConfig into app_settings string pairs."""
    cfg = sanitize_spellcheck_config(config)
    return {
        SPELLCHECK_ENABLED_KEY: "true" if cfg.enabled else "false",
        SPELLCHECK_LANGUAGE_KEY: cfg.language,
    }


def _normalize_word(word: str) -> str:
    return word.replace("’", "'").casefold()


def _strip_french_elision(token: str) -> tuple[int, str]:
    norm = _normalize_word(token)
    for prefix in _FRENCH_ELISION_PREFIXES:
        if norm.startswith(prefix) and len(token) > len(prefix):
            return len(prefix), token[len(prefix) :]
    return 0, token


def _mask_compound_tokens(line_text: str) -> str:
    # Preserve exact 1-for-1 character indices when skipping embedded image chars
    buf = line_text.replace("\ufffc", " ")

    def _spaces(match: re.Match[str]) -> str:
        return " " * (match.end() - match.start())

    for pattern in _COMPOUND_MASK_PATTERNS:
        buf = pattern.sub(_spaces, buf)
    return buf


def _should_skip_word(word: str) -> bool:
    if len(word) < MIN_CHECKABLE_WORD_LENGTH or len(word) > MAX_CHECKABLE_WORD_LENGTH:
        return True
    has_alpha = False
    for ch in word:
        if ch.isdigit():
            return True
        if ch.isalpha():
            has_alpha = True
    if not has_alpha:
        return True

    # ALL_CAPS acronyms of length >= 2 (MFA, GPO, DNS, DHCP, UPN, VLAN, BSOD, SSO, RMM, VIP, AD)
    letters = [ch for ch in word if ch.isalpha()]
    if len(letters) >= 2 and all(ch.isupper() for ch in letters):
        return True

    # camelCase or PascalCase identifiers (OneDrive, SharePoint, BitLocker, PowerShell, FileVault)
    if any(ch.isupper() for ch in word[1:]) and any(ch.islower() for ch in word):
        return True

    return False


def extract_checkable_words(line_text: str) -> list[tuple[int, int, str]]:
    """Extracts IT-safe checkable alphabetic words with exact (start_col, length, word) spans."""
    if not line_text or len(line_text) > MAX_CHECKABLE_LINE_LENGTH:
        return []

    masked = _mask_compound_tokens(line_text)
    results: list[tuple[int, int, str]] = []

    for match in _WORD_TOKEN_RE.finditer(masked):
        raw_word = match.group(0)
        raw_start = match.start()
        offset, word = _strip_french_elision(raw_word)
        start = raw_start + offset

        # Trim trailing apostrophes if any slipped through
        while word and word[-1] in ("'", "’"):
            word = word[:-1]
        if _should_skip_word(word):
            continue
        results.append((start, len(word), word))

    return results


def match_word_casing(original: str, replacement: str) -> str:
    """Applies the original word's casing pattern to a suggested replacement."""
    if not replacement:
        return ""
    if not original:
        return replacement

    orig_letters = [ch for ch in original if ch.isalpha()]
    if orig_letters and all(ch.isupper() for ch in orig_letters):
        return replacement.upper()

    if original[0].isupper() and (len(original) == 1 or original[1:].islower()):
        return replacement[0].upper() + replacement[1:]

    return replacement.lower()


def extract_whitelist_tokens(items: Iterable[str]) -> set[str]:
    """Case-folds whitelist entries and splits multi-word phrases/elisions into tokens."""
    tokens: set[str] = set()
    for raw in items or ():
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        tokens.add(_normalize_word(cleaned))
        for match in _WHITELIST_SPLIT_RE.finditer(cleaned):
            part = match.group(0)
            norm_part = _normalize_word(part)
            if norm_part:
                tokens.add(norm_part)
            _off, trimmed = _strip_french_elision(part)
            norm_trim = _normalize_word(trimmed)
            if norm_trim:
                tokens.add(norm_trim)
    return tokens


def collect_company_contact_terms(
    ticket: Optional[Mapping[str, Any]] = None,
    company: Optional[Mapping[str, Any]] = None,
    company_contacts: Iterable[Any] = (),
    contacts_bundle: Optional[Any] = None,
) -> list[str]:
    """Collects linked company and contact names for spell-check whitelisting."""
    terms: list[str] = []

    def _add(value: Any) -> None:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                terms.append(cleaned)

    if isinstance(ticket, Mapping):
        _add(ticket.get("client_name"))
        _add(ticket.get("main_contact_name"))
        _add(ticket.get("ticket_creator_name"))

    if isinstance(company, Mapping):
        for field in ("display_name", "shortcode", "contact_name"):
            _add(company.get(field))
        metadata = company.get("metadata")
        if isinstance(metadata, Mapping):
            for meta_key in ("contact_name", "vip_users", "authorized_approvers", "ninja_org"):
                _add(metadata.get(meta_key))

    for contact in company_contacts or ():
        _add(getattr(contact, "full_name", None))

    if contacts_bundle is not None:
        for ref_attr in ("main_contact", "ticket_creator"):
            ref = getattr(contacts_bundle, ref_attr, None)
            if ref is not None:
                _add(getattr(ref, "full_name", None))
        for group_attr in ("supervisor_1_tech", "supervisor_2_perms", "vip_contacts"):
            for contact in getattr(contacts_bundle, group_attr, ()) or ():
                _add(getattr(contact, "full_name", None))

    return terms


def _levenshtein_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


# Process-level lazy dictionary cache
_INIT_LOCK = threading.RLock()
_SPELLCHECKER_AVAILABLE: Optional[bool] = None
_MISSING_WARNED: bool = False
_EN_CHECKER: Any = None
_FR_CHECKER: Any = None
_NEUTRAL_IT_GLOSSARY: frozenset[str] = frozenset()
_EN_GLOSSARY_WORDS: frozenset[str] = frozenset()
_FR_GLOSSARY_WORDS: frozenset[str] = frozenset()


def is_spellchecker_available() -> bool:
    """Returns True if pyspellchecker is importable; logs once and degrades gracefully if absent."""
    global _SPELLCHECKER_AVAILABLE, _MISSING_WARNED
    if _SPELLCHECKER_AVAILABLE is not None:
        return _SPELLCHECKER_AVAILABLE
    with _INIT_LOCK:
        if _SPELLCHECKER_AVAILABLE is not None:
            return _SPELLCHECKER_AVAILABLE
        try:
            import spellchecker  # noqa: F401

            _SPELLCHECKER_AVAILABLE = True
        except Exception as exc:
            _SPELLCHECKER_AVAILABLE = False
            if not _MISSING_WARNED:
                _MISSING_WARNED = True
                logger.warning(
                    "Offline spell-checker disabled because 'pyspellchecker' is unavailable: %s",
                    exc,
                )
        return _SPELLCHECKER_AVAILABLE


def _partition_it_glossary(en_checker: Any, fr_checker: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Partitions BILINGUAL_IT_GLOSSARY tokens so EN-only/FR-only modes never mask cross-language typos."""
    neutral: set[str] = set()
    en_only: set[str] = set()
    fr_only: set[str] = set()

    in_french_section = False
    for entry in BILINGUAL_IT_GLOSSARY:
        if _normalize_word(entry) == _FRENCH_GLOSSARY_MARKER:
            in_french_section = True
        for match in _WHITELIST_SPLIT_RE.finditer(entry):
            _off, word = _strip_french_elision(match.group(0))
            norm = _normalize_word(word)
            if len(norm) < MIN_CHECKABLE_WORD_LENGTH or any(ch.isdigit() for ch in norm):
                continue
            if in_french_section:
                fr_only.add(norm)
                continue
            in_en = norm in en_checker
            in_fr = norm in fr_checker
            if in_en and not in_fr:
                en_only.add(norm)
            elif in_fr and not in_en:
                fr_only.add(norm)
            elif not in_en and not in_fr:
                neutral.add(norm)

    return frozenset(neutral), frozenset(en_only), frozenset(fr_only)


def _ensure_dictionaries() -> tuple[Any, Any]:
    """Lazily loads EN and FR SpellChecker frequency dictionaries once per process."""
    global _EN_CHECKER, _FR_CHECKER
    global _NEUTRAL_IT_GLOSSARY, _EN_GLOSSARY_WORDS, _FR_GLOSSARY_WORDS
    global _SPELLCHECKER_AVAILABLE, _MISSING_WARNED

    if _EN_CHECKER is not None and _FR_CHECKER is not None:
        return _EN_CHECKER, _FR_CHECKER

    with _INIT_LOCK:
        if _EN_CHECKER is not None and _FR_CHECKER is not None:
            return _EN_CHECKER, _FR_CHECKER
        if not is_spellchecker_available():
            return None, None
        try:
            from spellchecker import SpellChecker

            en_checker = SpellChecker(language="en")
            fr_checker = SpellChecker(language="fr")

            missing_en = [w for w in _EXTRA_EN_SEED_WORDS if w not in en_checker]
            if missing_en:
                en_checker.word_frequency.load_words(missing_en)
            missing_fr = [w for w in _EXTRA_FR_SEED_WORDS if w not in fr_checker]
            if missing_fr:
                fr_checker.word_frequency.load_words(missing_fr)

            neutral, en_gl, fr_gl = _partition_it_glossary(en_checker, fr_checker)
            _EN_CHECKER = en_checker
            _FR_CHECKER = fr_checker
            _NEUTRAL_IT_GLOSSARY = neutral
            _EN_GLOSSARY_WORDS = en_gl
            _FR_GLOSSARY_WORDS = fr_gl
            return _EN_CHECKER, _FR_CHECKER
        except Exception as exc:
            _SPELLCHECKER_AVAILABLE = False
            if not _MISSING_WARNED:
                _MISSING_WARNED = True
                logger.warning("Offline spell-checker dictionaries failed to load: %s", exc)
            return None, None


class BilingualSpellChecker:
    """Thread-safe offline bilingual (EN/FR) spell-checker with IT-safe skipping and whitelisting."""

    def __init__(self) -> None:
        self._session_ignored: set[str] = set()
        self._lock = threading.Lock()

    def ignore_for_session(self, word: str) -> None:
        norm = _normalize_word(str(word or "").strip())
        if not norm:
            return
        with self._lock:
            self._session_ignored.add(norm)

    def is_ignored_for_session(self, word: str) -> bool:
        norm = _normalize_word(str(word or "").strip())
        if not norm:
            return False
        with self._lock:
            return norm in self._session_ignored

    def clear_session_ignored(self) -> None:
        with self._lock:
            self._session_ignored.clear()

    def get_session_ignored(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._session_ignored)

    @staticmethod
    def _is_known_word(
        norm_word: str,
        lang: SpellCheckLanguage,
        en_checker: Any,
        fr_checker: Any,
        whitelist: set[str],
        session_ignored: frozenset[str],
    ) -> bool:
        if norm_word in whitelist or norm_word in session_ignored or norm_word in _NEUTRAL_IT_GLOSSARY:
            return True

        check_en = lang in ("bilingual", "en")
        check_fr = lang in ("bilingual", "fr")

        if check_en and (norm_word in _EN_GLOSSARY_WORDS or norm_word in en_checker):
            return True
        if check_fr and (norm_word in _FR_GLOSSARY_WORDS or norm_word in fr_checker):
            return True

        # Accept English possessives (e.g., "user's", "client's") when base word is valid
        if check_en and norm_word.endswith("'s") and len(norm_word) > 3:
            base = norm_word[:-2]
            if (
                base in whitelist
                or base in session_ignored
                or base in _NEUTRAL_IT_GLOSSARY
                or base in _EN_GLOSSARY_WORDS
                or base in en_checker
            ):
                return True

        return False

    def find_misspellings(
        self,
        text: str,
        language: SpellCheckLanguage = "bilingual",
        extra_whitelist: Iterable[str] = (),
    ) -> list[MisspelledSpan]:
        """Returns MisspelledSpan entries for all unknown IT-safe words in text."""
        if not text:
            return []
        en_checker, fr_checker = _ensure_dictionaries()
        if en_checker is None or fr_checker is None:
            return []

        lang = _normalize_language(language, "bilingual")
        whitelist = extract_whitelist_tokens(extra_whitelist)
        session_ignored = self.get_session_ignored()
        spans: list[MisspelledSpan] = []

        offset = 0
        for segment in text.splitlines(keepends=True):
            line = segment.rstrip("\r\n")
            for col, length, word in extract_checkable_words(line):
                norm = _normalize_word(word)
                if not self._is_known_word(
                    norm,
                    lang,
                    en_checker,
                    fr_checker,
                    whitelist,
                    session_ignored,
                ):
                    spans.append(MisspelledSpan(start=offset + col, length=length, word=word))
            offset += len(segment)

        return spans

    def suggest_corrections(
        self,
        word: str,
        language: SpellCheckLanguage = "bilingual",
        max_suggestions: int = 5,
    ) -> list[str]:
        """Returns up to max_suggestions ranked corrections matching the original word casing."""
        cleaned = str(word or "").strip()
        limit = max(0, int(max_suggestions))
        if not cleaned or len(cleaned) > MAX_CHECKABLE_WORD_LENGTH or limit == 0:
            return []

        en_checker, fr_checker = _ensure_dictionaries()
        if en_checker is None or fr_checker is None:
            return []

        lang = _normalize_language(language, "bilingual")
        norm = _normalize_word(cleaned)
        active_checkers = []
        if lang in ("bilingual", "en"):
            active_checkers.append(en_checker)
        if lang in ("bilingual", "fr"):
            active_checkers.append(fr_checker)

        candidate_scores: dict[str, tuple[int, float]] = {}
        for checker in active_checkers:
            raw_candidates = checker.candidates(norm) or ()
            for cand in raw_candidates:
                if not isinstance(cand, str):
                    continue
                cand_norm = _normalize_word(cand)
                if not cand_norm or cand_norm == norm:
                    continue
                prob = float(checker.word_usage_frequency(cand_norm) or 0.0)
                dist = _levenshtein_distance(norm, cand_norm)
                prev = candidate_scores.get(cand_norm)
                if prev is None or (dist, -prob) < prev:
                    candidate_scores[cand_norm] = (dist, -prob)

        ranked = sorted(candidate_scores.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[0]))
        results: list[str] = []
        seen_out: set[str] = set()
        for cand_norm, _score in ranked:
            formatted = match_word_casing(cleaned, cand_norm)
            if not formatted or formatted in seen_out:
                continue
            seen_out.add(formatted)
            results.append(formatted)
            if len(results) >= limit:
                break
        return results


_SHARED_SPELLCHECKER = BilingualSpellChecker()


def get_shared_spellchecker() -> BilingualSpellChecker:
    """Returns the process-wide shared BilingualSpellChecker instance."""
    return _SHARED_SPELLCHECKER


def clear_session_ignored() -> None:
    """Clears the shared session-ignored word list (used primarily by tests)."""
    _SHARED_SPELLCHECKER.clear_session_ignored()
