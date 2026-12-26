"""Shared types and categories for the Tech Quick-Tools audited technical dictionary."""

from __future__ import annotations

from dataclasses import dataclass

DICTIONARY_CATEGORIES: tuple[str, ...] = (
    "All",
    "Identity & Entra / M365",
    "Email, Exchange & Security",
    "Networking & DNS",
    "Active Directory & Windows",
    "Endpoint, Intune & Cloud",
    "Encoding, Crypto & Security Ops",
)


@dataclass(frozen=True)
class DictionaryEntry:
    """In-depth reference entry for a single technical term or abbreviation."""

    term: str
    full_name: str
    category: str
    where_in_tool: str
    plain_explanation: str
    how_it_works: str
    explained_example: str
    related_terms: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
