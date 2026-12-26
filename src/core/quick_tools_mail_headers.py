"""Pure offline Outlook / M365 / Gmail email header analyzer and hop timeline builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.parser import HeaderParser
from email.utils import parseaddr, parsedate_to_datetime
import re
from typing import Optional

_AUTH_MECH_RE = re.compile(r"\b(spf|dkim|dmarc|arc|compauth)\s*=\s*([a-zA-Z0-9_-]+)", re.IGNORECASE)
_RECEIVED_FROM_RE = re.compile(r"\bfrom\s+([^\s;()]+)", re.IGNORECASE)
_RECEIVED_BY_RE = re.compile(r"\bby\s+([^\s;()]+)", re.IGNORECASE)
_RECEIVED_WITH_RE = re.compile(r"\bwith\s+([A-Za-z0-9._-]+)", re.IGNORECASE)
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_FOREFRONT_KV_RE = re.compile(r"([A-Za-z]+):([^;]+)")


@dataclass(frozen=True)
class AuthVerdict:
    """Authentication verdict extracted from Authentication-Results / ARC / Received-SPF."""

    mechanism: str
    status: str
    detail: str = ""


@dataclass(frozen=True)
class MailHop:
    """Single chronological SMTP Received hop."""

    index: int
    from_host: str
    by_host: str
    protocol_tls: str
    timestamp_utc: str
    delay_seconds: Optional[float]
    severity: str  # "ok" | "warn" | "critical"


@dataclass(frozen=True)
class MailHeaderReport:
    """Parsed email header forensic report."""

    from_addr: str
    to_addr: str
    subject: str
    date_str: str
    message_id: str
    return_path: str
    reply_to: str
    originating_ip: str
    sender_domain: str
    auth_verdicts: dict[str, AuthVerdict] = field(default_factory=dict)
    spoofing_warnings: tuple[str, ...] = ()
    antispam_fields: dict[str, str] = field(default_factory=dict)
    hops: tuple[MailHop, ...] = ()
    total_transit_seconds: Optional[float] = None


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def _extract_domain(addr_header: str) -> str:
    _, addr = parseaddr(addr_header or "")
    if "@" not in addr:
        return ""
    return addr.rsplit("@", 1)[1].strip("<> ").lower()


def _parse_received_dt(header_val: str) -> Optional[datetime]:
    if ";" not in header_val:
        return None
    date_part = header_val.rsplit(";", 1)[1].strip()
    try:
        dt = parsedate_to_datetime(date_part)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _parse_auth_verdicts(msg) -> dict[str, AuthVerdict]:
    verdicts: dict[str, AuthVerdict] = {}
    for hdr_name in ("Authentication-Results", "ARC-Authentication-Results"):
        for val in msg.get_all(hdr_name, []):
            flat = " ".join(str(val).split())
            for m in _AUTH_MECH_RE.finditer(flat):
                mech = m.group(1).upper()
                status = m.group(2).lower()
                # Prefer Authentication-Results over ARC if already present
                if mech in verdicts and hdr_name.startswith("ARC-"):
                    continue
                snippet = flat[max(0, m.start()) : min(len(flat), m.end() + 60)]
                verdicts[mech] = AuthVerdict(mechanism=mech, status=status, detail=snippet)

    if "SPF" not in verdicts:
        for val in msg.get_all("Received-SPF", []):
            flat = " ".join(str(val).split())
            first = flat.split(" ", 1)[0].strip().lower()
            if first:
                verdicts["SPF"] = AuthVerdict(mechanism="SPF", status=first, detail=flat[:80])
                break
    return verdicts


def _parse_antispam(msg) -> dict[str, str]:
    wanted = ("CIP", "CTRY", "SCL", "BCL", "SFV", "CAT", "IPV", "LANG")
    fields: dict[str, str] = {}
    for raw in msg.get_all("X-Forefront-Antispam-Report", []):
        flat = " ".join(str(raw).split())
        for key, val in _FOREFRONT_KV_RE.findall(flat):
            k_up = key.strip().upper()
            if k_up in wanted:
                fields[k_up] = val.strip()
    return fields


def _severity_for_delay(delay_s: Optional[float]) -> str:
    if delay_s is None:
        return "ok"
    if delay_s >= 60.0:
        return "critical"
    if delay_s >= 10.0:
        return "warn"
    return "ok"


def analyze_email_headers(raw_headers: str) -> MailHeaderReport:
    """Parse raw RFC-5322 email headers into verdicts, spoofing checks, and hop timeline."""
    text = (raw_headers or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("Paste raw email headers (e.g. from Outlook Message Properties).")

    msg = HeaderParser().parsestr(text, headersonly=True)

    from_addr = " ".join(str(msg.get("From", "")).split())
    to_addr = " ".join(str(msg.get("To", "")).split())
    subject = " ".join(str(msg.get("Subject", "")).split())
    date_str = " ".join(str(msg.get("Date", "")).split())
    message_id = " ".join(str(msg.get("Message-ID", "")).split())
    return_path = " ".join(str(msg.get("Return-Path", "")).split())
    reply_to = " ".join(str(msg.get("Reply-To", "")).split())

    from_dom = _extract_domain(from_addr)
    rp_dom = _extract_domain(return_path)
    rt_dom = _extract_domain(reply_to)

    spoofing: list[str] = []
    if from_dom and rp_dom and from_dom != rp_dom:
        if not rp_dom.endswith("." + from_dom) and not from_dom.endswith("." + rp_dom):
            spoofing.append(f"From ({from_dom}) != Return-Path ({rp_dom})")
    if from_dom and rt_dom and from_dom != rt_dom:
        spoofing.append(f"From ({from_dom}) != Reply-To ({rt_dom})")

    auth_verdicts = _parse_auth_verdicts(msg)
    antispam = _parse_antispam(msg)

    orig_ip = antispam.get("CIP", "").strip()
    if not orig_ip:
        x_orig = str(msg.get("X-Originating-IP", "")).strip("[] ")
        m_ip = _IPV4_RE.search(x_orig)
        if m_ip:
            orig_ip = m_ip.group(0)

    # Received headers are top-down (newest first) -> reverse for oldest-to-newest timeline
    raw_received = list(reversed(msg.get_all("Received", [])))
    hops: list[MailHop] = []
    prev_dt: Optional[datetime] = None
    first_dt: Optional[datetime] = None
    last_dt: Optional[datetime] = None

    for idx, hdr in enumerate(raw_received, start=1):
        flat = " ".join(str(hdr).split())
        m_from = _RECEIVED_FROM_RE.search(flat)
        m_by = _RECEIVED_BY_RE.search(flat)
        m_with = _RECEIVED_WITH_RE.search(flat)
        dt = _parse_received_dt(flat)
        delay_s: Optional[float] = None
        if dt is not None:
            if first_dt is None:
                first_dt = dt
            last_dt = dt
            if prev_dt is not None:
                delay_s = round((dt - prev_dt).total_seconds(), 1)
            prev_dt = dt
        hops.append(
            MailHop(
                index=idx,
                from_host=m_from.group(1) if m_from else "—",
                by_host=m_by.group(1) if m_by else "—",
                protocol_tls=m_with.group(1) if m_with else "—",
                timestamp_utc=dt.strftime("%Y-%m-%d %H:%M:%SZ") if dt else "—",
                delay_seconds=delay_s,
                severity=_severity_for_delay(delay_s),
            )
        )

    total_transit: Optional[float] = None
    if first_dt is not None and last_dt is not None:
        total_transit = round((last_dt - first_dt).total_seconds(), 1)

    return MailHeaderReport(
        from_addr=from_addr,
        to_addr=to_addr,
        subject=subject,
        date_str=date_str,
        message_id=message_id,
        return_path=return_path,
        reply_to=reply_to,
        originating_ip=orig_ip,
        sender_domain=from_dom or rp_dom,
        auth_verdicts=auth_verdicts,
        spoofing_warnings=tuple(spoofing),
        antispam_fields=antispam,
        hops=tuple(hops),
        total_transit_seconds=total_transit,
    )


def format_mail_header_summary(report: MailHeaderReport, *, language: str = "en") -> str:
    """Format a compact ticket-ready mail header triage summary in EN or FR-CA."""
    fr = _is_fr(language)
    verdict_parts = []
    for mech in ("SPF", "DKIM", "DMARC", "ARC", "COMPAUTH"):
        v = report.auth_verdicts.get(mech)
        label = "CompAuth" if mech == "COMPAUTH" else mech
        verdict_parts.append(f"{label}={v.status.upper() if v else 'NONE'}")

    lines = [
        "[Analyse d'en-têtes courriel]" if fr else "[Email Header Analysis]",
        f"{'De' if fr else 'From'}: {report.from_addr or '—'}",
        f"{'Objet' if fr else 'Subject'}: {report.subject or '—'}",
        f"Auth: {' | '.join(verdict_parts)}",
    ]
    if report.originating_ip:
        lines.append(f"{'IP origine' if fr else 'Originating IP'}: {report.originating_ip}")
    if report.antispam_fields:
        as_str = " ".join(f"{k}={v}" for k, v in report.antispam_fields.items())
        lines.append(f"M365 Antispam: {as_str}")
    if report.spoofing_warnings:
        warn_lbl = "Alertes d'usurpation" if fr else "Spoofing Warnings"
        lines.append(f"{warn_lbl}: " + "; ".join(report.spoofing_warnings))
    if report.hops:
        transit = f"{report.total_transit_seconds:.1f}s" if report.total_transit_seconds is not None else "—"
        hop_lbl = "Sauts" if fr else "Hops"
        transit_lbl = "Transit total" if fr else "Total transit"
        lines.append(f"{hop_lbl}: {len(report.hops)} | {transit_lbl}: {transit}")
        slow = [h for h in report.hops if h.delay_seconds is not None and h.delay_seconds >= 10.0]
        if slow:
            worst = max(slow, key=lambda h: h.delay_seconds or 0.0)
            lines.append(
                (f"Retard max : saut #{worst.index} ({worst.delay_seconds:.1f}s -> {worst.by_host})")
                if fr
                else (f"Max delay: hop #{worst.index} ({worst.delay_seconds:.1f}s -> {worst.by_host})")
            )
    return "\n".join(lines)
