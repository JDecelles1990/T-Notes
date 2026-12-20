"""Pure-Python state, offset mapping, language/voice resolution, and jump helpers for TTS Ticket Reader."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal, Optional

ReaderStatus = Literal["playing", "paused", "idle"]
ReaderMode = Literal["selection", "ticket"]
ReaderLanguage = Literal["EN", "FR"]

SPEED_STEPS: tuple[float, ...] = (0.85, 1.0, 1.25, 1.5)

_WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)
_DECORATIVE_DIVIDER_RE = re.compile(r"^[\s\-_=*~─━═•·]{3,}$")
_FRENCH_DIACRITICS = set("éèêëàâçôùûîïœæÉÈÊËÀÂÇÔÙÛÎÏŒÆ")
_FRENCH_TOKENS = frozenset(
    {
        "courriel",
        "billet",
        "poste",
        "bonjour",
        "bonsoir",
        "merci",
        "veuillez",
        "problème",
        "probleme",
        "connexion",
        "mot",
        "passe",
        "pour",
        "avec",
        "dans",
        "les",
        "des",
        "une",
        "est",
        "votre",
        "notre",
        "nous",
        "vous",
        "compte",
        "utilisateur",
        "réseau",
        "reseau",
        "résolu",
        "resolu",
        "erreur",
        "accès",
        "acces",
        "serveur",
        "écran",
        "ecran",
        "redémarrer",
        "redemarrer",
        "vérifier",
        "verifier",
        "mise",
        "jour",
        "dépannage",
        "depannage",
        "aucun",
        "aucune",
        "mais",
        "sans",
        "sur",
        "par",
        "que",
        "qui",
        "pas",
        "être",
        "etre",
    }
)
_ENGLISH_TOKENS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "have",
        "has",
        "was",
        "were",
        "will",
        "would",
        "please",
        "hello",
        "thanks",
        "thank",
        "ticket",
        "email",
        "password",
        "account",
        "user",
        "network",
        "server",
        "error",
        "issue",
        "resolved",
        "restart",
        "reboot",
        "check",
        "checked",
        "confirmed",
        "working",
        "access",
        "update",
        "updated",
        "troubleshooting",
        "unable",
        "login",
        "signin",
        "device",
    }
)

_PREFERRED_FR_CA_VOICES = ("caroline", "claude", "nathalie", "sylvie")
_PREFERRED_EN_CA_VOICES = ("linda", "richard", "clara", "liam")


@dataclass(frozen=True)
class WordSpan:
    """Maps a single spoken word between the sanitized TTS string and the original QTextDocument."""

    spoken_start: int
    spoken_end: int
    doc_start: int
    doc_end: int
    text: str


@dataclass(frozen=True)
class SpokenTextMap:
    """Sanitized text fed to TTS together with exact per-word QTextDocument offsets."""

    spoken_text: str
    words: list[WordSpan]
    range_start: int
    range_end: int


@dataclass
class TabReadState:
    """Persisted in-memory reading position and preferences for one ticket tab."""

    scratchpad_id: int | str
    mode: ReaderMode
    range_start: int
    range_end: int
    current_doc_pos: int
    current_word_len: int
    status: ReaderStatus
    speed_multiplier: float = 1.0
    language: ReaderLanguage = "EN"


def _normalize_doc_text(full_doc_text: str) -> str:
    return (full_doc_text or "").replace("\u2029", "\n")


def _is_decorative_divider_line(line_text: str) -> bool:
    stripped = line_text.strip()
    if not stripped:
        return False
    return bool(_DECORATIVE_DIVIDER_RE.fullmatch(stripped))


def build_spoken_text_map(
    full_doc_text: str,
    range_start: int,
    range_end: int,
) -> SpokenTextMap:
    """Normalizes a slice of document text for TTS while tracking exact document offsets per word."""
    norm_text = _normalize_doc_text(full_doc_text)
    doc_len = len(norm_text)
    clamped_start = max(0, min(int(range_start), doc_len))
    clamped_end = max(clamped_start, min(int(range_end), doc_len))

    if clamped_end <= clamped_start:
        return SpokenTextMap(spoken_text="", words=[], range_start=clamped_start, range_end=clamped_end)

    spoken_chars: list[str] = []
    doc_indices: list[int] = []

    pos = clamped_start
    while pos < clamped_end:
        nl_idx = norm_text.find("\n", pos, clamped_end)
        if nl_idx == -1:
            line_end = clamped_end
            has_newline = False
        else:
            line_end = nl_idx
            has_newline = True

        raw_line = norm_text[pos:line_end]
        if _is_decorative_divider_line(raw_line.replace("\ufffc", "")):
            # Replace divider line with a single separator space so surrounding words remain distinct
            if spoken_chars and spoken_chars[-1] not in (" ", "\n"):
                spoken_chars.append(" ")
                doc_indices.append(pos)
        else:
            for offset, ch in enumerate(raw_line):
                doc_idx = pos + offset
                if ch == "\ufffc":
                    # Skip embedded image placeholder without merging adjacent words
                    if spoken_chars and spoken_chars[-1] not in (" ", "\n", "\t"):
                        spoken_chars.append(" ")
                        doc_indices.append(doc_idx)
                    continue
                if ch == "\u2028":
                    spoken_chars.append("\n")
                    doc_indices.append(doc_idx)
                    continue
                spoken_chars.append(ch)
                doc_indices.append(doc_idx)
            if has_newline:
                spoken_chars.append("\n")
                doc_indices.append(line_end)

        pos = line_end + (1 if has_newline else 0)

    spoken_text = "".join(spoken_chars)
    words: list[WordSpan] = []
    for match in _WORD_RE.finditer(spoken_text):
        s_start, s_end = match.start(), match.end()
        if s_end <= s_start or s_start >= len(doc_indices):
            continue
        d_start = doc_indices[s_start]
        d_end = doc_indices[s_end - 1] + 1
        words.append(
            WordSpan(
                spoken_start=s_start,
                spoken_end=s_end,
                doc_start=d_start,
                doc_end=d_end,
                text=match.group(0),
            )
        )

    return SpokenTextMap(
        spoken_text=spoken_text,
        words=words,
        range_start=clamped_start,
        range_end=clamped_end,
    )


def resolve_word_span_at_spoken_offset(
    text_map: SpokenTextMap,
    spoken_offset: int,
    spoken_length: int = 0,
) -> Optional[WordSpan]:
    """Maps a TTS sayingWord (start, length) offset back to the exact WordSpan in the document."""
    words = text_map.words
    if not words:
        return None

    start = max(0, int(spoken_offset))
    end = start + max(0, int(spoken_length))
    if end == start:
        end = start + 1

    # Exact start match first
    for span in words:
        if span.spoken_start == start:
            return span

    # Overlapping match
    for span in words:
        if span.spoken_start < end and span.spoken_end > start:
            return span

    # Nearest word strictly at or after offset (handles leading whitespace/punctuation)
    for span in words:
        if span.spoken_start >= start:
            return span

    # Fallback: if offset is slightly past the last word within spoken_text length
    if start <= len(text_map.spoken_text) + 1:
        return words[-1]
    return None


def clamp_resume_position(full_doc_text: str, state: TabReadState) -> tuple[int, int]:
    """Clamps (current_doc_pos, range_end) to valid bounds and snaps to a clean word boundary."""
    norm_text = _normalize_doc_text(full_doc_text)
    doc_len = len(norm_text)
    if doc_len == 0:
        return 0, 0

    clamped_start = max(0, min(int(state.range_start), doc_len))
    if state.mode == "ticket":
        clamped_end = doc_len
    else:
        clamped_end = max(clamped_start, min(int(state.range_end), doc_len))

    text_map = build_spoken_text_map(norm_text, clamped_start, clamped_end)
    if not text_map.words:
        return clamped_start, clamped_end

    target_pos = max(clamped_start, min(int(state.current_doc_pos), clamped_end))
    for span in text_map.words:
        if span.doc_start <= target_pos < span.doc_end:
            return span.doc_start, clamped_end
        if span.doc_start >= target_pos:
            return span.doc_start, clamped_end

    return text_map.words[-1].doc_start, clamped_end


def compute_reading_progress_pct(text_map: SpokenTextMap, current_doc_pos: int) -> int:
    """Returns integer reading progress percentage (0..100) for current_doc_pos within text_map."""
    words = text_map.words
    if not words:
        return 0
    total = len(words)
    if current_doc_pos <= words[0].doc_start:
        return 0
    if current_doc_pos >= words[-1].doc_end:
        return 100

    idx = 0
    for i, span in enumerate(words):
        if span.doc_start <= current_doc_pos < span.doc_end:
            idx = i
            break
        if span.doc_start > current_doc_pos:
            idx = max(0, i - 1)
            break
        idx = i

    if total == 1:
        return 100
    pct = int(round(((idx + 1) / total) * 100))
    return max(0, min(100, pct))


def next_speed_multiplier(current: float) -> float:
    """Cycles cleanly through (0.85, 1.0, 1.25, 1.5)."""
    closest_idx = min(
        range(len(SPEED_STEPS)),
        key=lambda i: abs(SPEED_STEPS[i] - float(current)),
    )
    return SPEED_STEPS[(closest_idx + 1) % len(SPEED_STEPS)]


def resolve_reader_language(
    company: Optional[dict],
    text_sample: str,
    pref_default: str = "EN",
) -> ReaderLanguage:
    """Resolves 'EN' or 'FR' from Company Directory metadata, lightweight text detection, or default."""
    if isinstance(company, dict):
        lang_raw = str(company.get("language") or "").strip().upper()
        if lang_raw.startswith("FR"):
            return "FR"
        if lang_raw.startswith("EN"):
            return "EN"

    sample = text_sample or ""
    fr_score = 0
    en_score = 0

    diacritic_hits = sum(1 for ch in sample if ch in _FRENCH_DIACRITICS)
    fr_score += min(diacritic_hits * 2, 10)

    for match in _WORD_RE.finditer(sample.lower()):
        tok = match.group(0)
        if tok in _FRENCH_TOKENS:
            fr_score += 2
        if tok in _ENGLISH_TOKENS:
            en_score += 2

    if fr_score > en_score:
        return "FR"
    if en_score > fr_score:
        return "EN"

    return "FR" if (pref_default or "").strip().upper().startswith("FR") else "EN"


def select_best_voice_name(
    available_voices: list[tuple[str, str]],
    target_lang: ReaderLanguage,
) -> Optional[str]:
    """Ranks (voice_name, bcp47_locale) pairs by locale priority and Canadian Windows voice preference."""
    if not available_voices:
        return None

    lang = "FR" if str(target_lang).upper().startswith("FR") else "EN"
    if lang == "FR":
        locale_order = ("fr-ca", "fr-fr")
        prefix = "fr-"
        preferred_names = _PREFERRED_FR_CA_VOICES
    else:
        locale_order = ("en-ca", "en-us")
        prefix = "en-"
        preferred_names = _PREFERRED_EN_CA_VOICES

    candidates: list[tuple[int, int, str, str]] = []
    for raw_name, raw_locale in available_voices:
        name = (raw_name or "").strip()
        locale = (raw_locale or "").strip().lower().replace("_", "-")
        if not name or not locale:
            continue

        if locale == locale_order[0]:
            loc_rank = 0
        elif locale == locale_order[1]:
            loc_rank = 1
        elif locale.startswith(prefix) or locale == prefix[:-1]:
            loc_rank = 2
        else:
            continue

        lower_name = name.lower()
        name_rank = len(preferred_names)
        for idx, pref in enumerate(preferred_names):
            if pref in lower_name:
                name_rank = idx
                break

        candidates.append((loc_rank, name_rank, lower_name, name))

    if not candidates:
        return None

    candidates.sort()
    return candidates[0][3]


def resolve_word_jump_target(
    full_doc_text: str,
    clicked_doc_pos: int,
    state: TabReadState,
) -> Optional[tuple[int, int, ReaderMode, WordSpan]]:
    """Resolves a Ctrl+Click doc position into (range_start, range_end, mode, WordSpan) or None."""
    norm_text = _normalize_doc_text(full_doc_text)
    doc_len = len(norm_text)
    if doc_len == 0:
        return None

    click_pos = max(0, min(int(clicked_doc_pos), doc_len))

    # Reject direct clicks on embedded image placeholders
    if click_pos < doc_len and norm_text[click_pos] == "\ufffc":
        return None

    text_map = build_spoken_text_map(norm_text, 0, doc_len)
    if not text_map.words:
        return None

    chosen: Optional[WordSpan] = None
    for span in text_map.words:
        if span.doc_start <= click_pos < span.doc_end:
            chosen = span
            break

    if chosen is None:
        # Snap to nearest word on the same line within 2 characters without crossing \n or \ufffc
        best_dist = 3
        for span in text_map.words:
            if click_pos < span.doc_start:
                dist = span.doc_start - click_pos
                gap = norm_text[click_pos:span.doc_start]
            else:
                dist = click_pos - span.doc_end
                gap = norm_text[span.doc_end:click_pos]
            if dist <= 2 and dist < best_dist and "\n" not in gap and "\ufffc" not in gap:
                best_dist = dist
                chosen = span

    if chosen is None:
        return None

    if (
        state.mode == "selection"
        and state.range_start <= chosen.doc_start
        and chosen.doc_end <= state.range_end <= doc_len
    ):
        return chosen.doc_start, state.range_end, "selection", chosen

    return chosen.doc_start, doc_len, "ticket", chosen
