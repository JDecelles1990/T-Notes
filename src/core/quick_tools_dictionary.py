"""Unified audited technical terms & abbreviations dictionary for Tech Quick-Tools."""

from __future__ import annotations

from typing import Optional

from src.core.quick_tools_dictionary_identity_mail import IDENTITY_AND_MAIL_ENTRIES
from src.core.quick_tools_dictionary_net_win_sec import NET_WIN_SEC_ENTRIES
from src.core.quick_tools_dictionary_types import DICTIONARY_CATEGORIES, DictionaryEntry

BUILTIN_DICTIONARY: tuple[DictionaryEntry, ...] = (
    *IDENTITY_AND_MAIL_ENTRIES,
    *NET_WIN_SEC_ENTRIES,
)

__all__ = [
    "DICTIONARY_CATEGORIES",
    "DictionaryEntry",
    "BUILTIN_DICTIONARY",
    "search_dictionary",
    "get_dictionary_entry",
    "format_dictionary_explanation",
    "format_dictionary_example",
    "format_dictionary_note",
]


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def search_dictionary(
    query: str = "",
    category: str = "All",
) -> list[DictionaryEntry]:
    """Search the audited dictionary, ranking exact term > prefix > exact tag > substring."""
    cat = (category or "All").strip()
    q = (query or "").strip().lower()
    pool = [
        entry
        for entry in BUILTIN_DICTIONARY
        if cat == "All" or entry.category == cat
    ]
    if not q:
        return pool

    exact_term: list[DictionaryEntry] = []
    prefix_term: list[DictionaryEntry] = []
    exact_tag: list[DictionaryEntry] = []
    partial: list[DictionaryEntry] = []

    for entry in pool:
        term_l = entry.term.lower()
        tags_l = [t.lower() for t in entry.tags]
        if term_l == q:
            exact_term.append(entry)
        elif term_l.startswith(q):
            prefix_term.append(entry)
        elif q in tags_l:
            exact_tag.append(entry)
        else:
            haystack = " ".join(
                (
                    entry.term,
                    entry.full_name,
                    entry.category,
                    entry.where_in_tool,
                    entry.plain_explanation,
                    entry.how_it_works,
                    entry.explained_example,
                    " ".join(entry.tags),
                    " ".join(entry.related_terms),
                )
            ).lower()
            if q in haystack:
                partial.append(entry)
    return exact_term + prefix_term + exact_tag + partial


def get_dictionary_entry(term: str) -> Optional[DictionaryEntry]:
    """Resolve a canonical dictionary entry by exact term (case-insensitive) or first match."""
    clean = (term or "").strip().lower()
    if not clean:
        return None
    for entry in BUILTIN_DICTIONARY:
        if entry.term.lower() == clean:
            return entry
    matches = search_dictionary(clean)
    return matches[0] if matches else None


def format_dictionary_explanation(entry: DictionaryEntry, *, language: str = "en") -> str:
    """Format the thorough explanation box text for a dictionary entry."""
    fr = _is_fr(language)
    where_lbl = "Où dans Quick-Tools" if fr else "Where Seen in Quick-Tools"
    what_lbl = "Explication détaillée" if fr else "In-Depth Explanation"
    how_lbl = "Fonctionnement & points clés" if fr else "How It Works & Key Gotchas"
    return (
        f"{entry.term} — {entry.full_name}  [{entry.category}]\n"
        f"{where_lbl}: {entry.where_in_tool}\n\n"
        f"{what_lbl}:\n{entry.plain_explanation}\n\n"
        f"{how_lbl}:\n{entry.how_it_works}"
    )


def format_dictionary_example(entry: DictionaryEntry, *, language: str = "en") -> str:
    """Format the explained real-world example box text for a dictionary entry."""
    fr = _is_fr(language)
    ex_lbl = "Exemple expliqué pas à pas" if fr else "Explained Real-World Example"
    return f"{ex_lbl}:\n{entry.explained_example}"


def format_dictionary_note(entry: DictionaryEntry, *, language: str = "en") -> str:
    """Format a complete copy/insert-ready reference note for a dictionary entry."""
    fr = _is_fr(language)
    rel = (
        f"\n\n{'Termes liés' if fr else 'Related Terms'}: {', '.join(entry.related_terms)}"
        if entry.related_terms
        else ""
    )
    return (
        f"[{entry.term} — {entry.full_name}]\n\n"
        f"{format_dictionary_explanation(entry, language=language)}\n\n"
        f"{format_dictionary_example(entry, language=language)}{rel}"
    )
