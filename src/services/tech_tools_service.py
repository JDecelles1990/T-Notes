"""Pure utility service for technician entity extraction and cryptographically safe generators."""

from __future__ import annotations

import ipaddress
import re
import secrets
import string
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional


class TechToolsService:
    """Stateless extraction and generator helpers for IT technician workflows."""

    _EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _GUID_RE = re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    )
    _IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    _URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
    _TICKET_RE = re.compile(
        r"\b(?:INC|SR|CHG|PRB|TASK|REQ|RITM|TKT|CASE)-?\d{3,10}\b",
        re.IGNORECASE,
    )
    _AADSTS_RE = re.compile(r"\bAADSTS\d{4,6}\b", re.IGNORECASE)
    _HRESULT_RE = re.compile(r"\b0x[0-9a-fA-F]{8}\b")
    _SMTP_NDR_RE = re.compile(r"(?<![\d.])(?:[45]\.\d{1,3}\.\d{1,3})(?![\d.])")
    _EVENT_ID_RE = re.compile(r"\bEvent\s*(?:ID|#)\s*[:#-]?\s*(\d{2,5})\b", re.IGNORECASE)
    _MAC_RE = re.compile(
        r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b|\b(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4}\b"
    )
    _JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")

    _SYMBOLS = "@#$%!&*?"
    _LOWER = "abcdefghjkmnpqrstuvwxyz"
    _UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    _DIGITS = "23456789"

    @classmethod
    def extract_entities(cls, text: str) -> Dict[str, List[str]]:
        """Extract deduplicated technical indicators from ticket note text."""
        if not text:
            return {
                "emails": [],
                "guids": [],
                "ips": [],
                "urls": [],
                "tickets": [],
                "error_codes": [],
                "event_ids": [],
                "macs": [],
                "jwts": [],
            }

        def _dedupe(items: List[str], normalizer=lambda s: s) -> List[str]:
            seen: set[str] = set()
            result: List[str] = []
            for item in items:
                key = normalizer(item)
                if key not in seen:
                    seen.add(key)
                    result.append(item)
            return result

        emails = _dedupe(cls._EMAIL_RE.findall(text), lambda s: s.lower())
        guids = _dedupe([g.lower() for g in cls._GUID_RE.findall(text)])

        valid_ips: List[str] = []
        for candidate in cls._IPV4_RE.findall(text):
            try:
                ipaddress.IPv4Address(candidate)
                valid_ips.append(candidate)
            except ValueError:
                continue
        ips = _dedupe(valid_ips)

        raw_urls = [u.rstrip(".,;:)>\"'") for u in cls._URL_RE.findall(text)]
        urls = _dedupe([u for u in raw_urls if len(u) > 8])

        tickets = _dedupe([t.upper() for t in cls._TICKET_RE.findall(text)])

        err_candidates = [m.upper() for m in cls._AADSTS_RE.findall(text)]
        err_candidates.extend("0x" + m[2:].upper() for m in cls._HRESULT_RE.findall(text))
        err_candidates.extend(cls._SMTP_NDR_RE.findall(text))
        error_codes = _dedupe(err_candidates, lambda s: s.lower())

        event_ids = _dedupe(cls._EVENT_ID_RE.findall(text))
        macs = _dedupe([m.upper() for m in cls._MAC_RE.findall(text)], lambda s: re.sub(r"[:\-.]", "", s).lower())
        jwts = _dedupe(cls._JWT_RE.findall(text))

        return {
            "emails": emails,
            "guids": guids,
            "ips": ips,
            "urls": urls,
            "tickets": tickets,
            "error_codes": error_codes,
            "event_ids": event_ids,
            "macs": macs,
            "jwts": jwts,
        }

    @staticmethod
    def generate_uuid() -> str:
        """Return a canonical lowercase UUID v4 string."""
        return str(uuid.uuid4())

    @classmethod
    def generate_temp_password(cls, length: int = 16) -> str:
        """Generate a cryptographically random temporary password.

        Guarantees at least one lowercase letter, uppercase letter, digit, and
        special character while avoiding visually ambiguous characters (0/O, 1/l/I).
        """
        target_len = max(8, min(64, int(length)))
        pool = cls._LOWER + cls._UPPER + cls._DIGITS + cls._SYMBOLS

        chars = [
            secrets.choice(cls._LOWER),
            secrets.choice(cls._UPPER),
            secrets.choice(cls._DIGITS),
            secrets.choice(cls._SYMBOLS),
        ]
        while len(chars) < target_len:
            chars.append(secrets.choice(pool))

        # Unbiased Fisher-Yates shuffle using secrets.randbelow
        for i in range(len(chars) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            chars[i], chars[j] = chars[j], chars[i]
        return "".join(chars)

    @staticmethod
    def format_iso_timestamp(dt: Optional[datetime] = None) -> Dict[str, str]:
        """Return formatted Local, UTC, and combined diagnostic timestamp strings."""
        now_local = dt if dt is not None else datetime.now().astimezone()
        if now_local.tzinfo is None:
            now_local = now_local.astimezone()
        now_utc = now_local.astimezone(timezone.utc)

        local_str = now_local.strftime("%Y-%m-%d %H:%M:%S %Z").strip()
        utc_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "local": local_str,
            "utc": utc_str,
            "combined": f"Local: {local_str} | UTC: {utc_str}",
        }
