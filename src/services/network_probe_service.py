"""Injectable read-only local network probe service (DNS, TCP Port, ICMP Ping)."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
import socket
import subprocess
import sys
import time
from typing import Callable, Optional

from src.core.quick_tools_network import (
    PingStats,
    parse_ping_output,
    validate_dns_record_type,
    validate_probe_host,
    validate_tcp_port,
)

_DKIM_SELECTOR_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,61}[A-Za-z0-9])?$")


@dataclass(frozen=True)
class TcpPortProbeResult:
    """Outcome of a single bounded TCP connect check."""

    host: str
    port: int
    is_open: bool
    latency_ms: Optional[float]
    detail: str


@dataclass(frozen=True)
class PingProbeResult:
    """Outcome of a bounded ICMP ping probe."""

    host: str
    reachable: bool
    stats: PingStats
    raw_output: str


@dataclass(frozen=True)
class DnsProbeResult:
    """Outcome of a read-only DNS record lookup."""

    target: str
    query_name: str
    record_type: str
    records: tuple[str, ...]
    raw_output: str
    error: str = ""


def _creation_flags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


class NetworkProbeService:
    """Safe, strictly validated, read-only local network probe service."""

    def __init__(
        self,
        *,
        subprocess_runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
        socket_connector: Optional[Callable[..., object]] = None,
        dns_resolver: Optional[Callable[[str, str], list[str]]] = None,
    ) -> None:
        self._run_subprocess = subprocess_runner or subprocess.run
        self._connect_socket = socket_connector or socket.create_connection
        self._dns_resolver = dns_resolver

    def check_tcp_port(
        self,
        host: str,
        port: int | str,
        *,
        timeout_s: float = 2.5,
    ) -> TcpPortProbeResult:
        """Attempt a bounded read-only TCP handshake to host:port."""
        valid_host = validate_probe_host(host)
        valid_port = validate_tcp_port(port)
        bounded_timeout = max(0.3, min(10.0, float(timeout_s)))

        t0 = time.monotonic()
        try:
            conn = self._connect_socket((valid_host, valid_port), timeout=bounded_timeout)
            latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
            close_fn = getattr(conn, "close", None)
            if callable(close_fn):
                close_fn()
            return TcpPortProbeResult(
                host=valid_host,
                port=valid_port,
                is_open=True,
                latency_ms=latency_ms,
                detail=f"OPEN ({latency_ms:.1f} ms)",
            )
        except Exception as exc:
            return TcpPortProbeResult(
                host=valid_host,
                port=valid_port,
                is_open=False,
                latency_ms=None,
                detail=f"CLOSED / UNREACHABLE ({exc})",
            )

    def run_ping(
        self,
        host: str,
        *,
        count: int = 4,
        timeout_ms: int = 1500,
    ) -> PingProbeResult:
        """Run a bounded ICMP ping probe (shell=False, no console window)."""
        valid_host = validate_probe_host(host)
        bounded_count = max(1, min(6, int(count)))
        bounded_wait = max(300, min(5000, int(timeout_ms)))
        cmd = (
            ["ping", "-n", str(bounded_count), "-w", str(bounded_wait), valid_host]
            if sys.platform == "win32"
            else ["ping", "-c", str(bounded_count), "-W", str(max(1, bounded_wait // 1000)), valid_host]
        )
        timeout_s = min(12.0, bounded_count * (bounded_wait / 1000.0) + 4.0)
        try:
            proc = self._run_subprocess(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                timeout=timeout_s,
                creationflags=_creation_flags(),
            )
            raw = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            stats = parse_ping_output(raw)
            reachable = stats.received > 0 or (proc.returncode == 0 and stats.sent == 0)
            return PingProbeResult(host=valid_host, reachable=reachable, stats=stats, raw_output=raw)
        except subprocess.TimeoutExpired:
            empty = PingStats(sent=bounded_count, received=0, lost=bounded_count, loss_percent=100, min_ms=None, max_ms=None, avg_ms=None)
            return PingProbeResult(host=valid_host, reachable=False, stats=empty, raw_output="Ping timed out.")
        except Exception as exc:
            empty = PingStats(sent=0, received=0, lost=0, loss_percent=100, min_ms=None, max_ms=None, avg_ms=None)
            return PingProbeResult(host=valid_host, reachable=False, stats=empty, raw_output=f"Ping failed: {exc}")

    def run_dns_lookup(
        self,
        target: str,
        record_type: str = "A",
        *,
        dkim_selector: str = "selector1",
        timeout_s: float = 6.0,
    ) -> DnsProbeResult:
        """Perform a validated read-only DNS lookup via nslookup with socket fallback for A/AAAA/PTR."""
        valid_host = validate_probe_host(target)
        rtype = validate_dns_record_type(record_type)

        query_name = valid_host
        ns_type = rtype
        if rtype == "SPF":
            ns_type = "TXT"
        elif rtype == "DMARC":
            query_name = valid_host if valid_host.startswith("_dmarc.") else f"_dmarc.{valid_host}"
            ns_type = "TXT"
        elif rtype == "DKIM":
            sel = (dkim_selector or "selector1").strip()
            if not _DKIM_SELECTOR_RE.match(sel):
                raise ValueError("Invalid DKIM selector.")
            query_name = f"{sel}._domainkey.{valid_host}"
            ns_type = "CNAME"

        if self._dns_resolver is not None:
            recs = tuple(self._dns_resolver(query_name, rtype))
            return DnsProbeResult(
                target=valid_host,
                query_name=query_name,
                record_type=rtype,
                records=recs,
                raw_output="\n".join(recs) if recs else "No matching records found.",
            )

        bounded_timeout = max(1.0, min(10.0, float(timeout_s)))
        try:
            proc = self._run_subprocess(
                ["nslookup", f"-type={ns_type}", query_name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                timeout=bounded_timeout,
                creationflags=_creation_flags(),
            )
            raw = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            records = self._extract_nslookup_records(raw, rtype, query_name)
            if not records and rtype in ("A", "AAAA", "PTR"):
                records = self._socket_fallback(valid_host, rtype)
            return DnsProbeResult(
                target=valid_host,
                query_name=query_name,
                record_type=rtype,
                records=tuple(records),
                raw_output=raw or "\n".join(records),
            )
        except subprocess.TimeoutExpired:
            return DnsProbeResult(
                target=valid_host,
                query_name=query_name,
                record_type=rtype,
                records=(),
                raw_output="",
                error="DNS query timed out.",
            )
        except Exception as exc:
            fallback = self._socket_fallback(valid_host, rtype) if rtype in ("A", "AAAA", "PTR") else []
            return DnsProbeResult(
                target=valid_host,
                query_name=query_name,
                record_type=rtype,
                records=tuple(fallback),
                raw_output="\n".join(fallback),
                error="" if fallback else f"DNS lookup failed: {exc}",
            )

    @staticmethod
    def _extract_nslookup_records(raw: str, rtype: str, query_name: str) -> list[str]:
        lines = [ln.strip() for ln in (raw or "").splitlines() if ln.strip()]
        if rtype == "SPF":
            spf_lines = [ln for ln in lines if "v=spf1" in ln.lower()]
            if spf_lines:
                return spf_lines
        if rtype == "DMARC":
            dmarc_lines = [ln for ln in lines if "v=dmarc1" in ln.lower()]
            if dmarc_lines:
                return dmarc_lines

        keywords = (
            "address:",
            "addresses:",
            "mail exchanger",
            "canonical name",
            "nameserver",
            "text =",
            "name =",
            "v=spf1",
            "v=dmarc1",
        )
        matched: list[str] = []
        skip_first_server_addr = True
        for ln in lines:
            low = ln.lower()
            if skip_first_server_addr and low.startswith("address:") and query_name.lower() not in low:
                skip_first_server_addr = False
                continue
            if any(k in low for k in keywords):
                matched.append(ln)
        return matched

    @staticmethod
    def _socket_fallback(target: str, rtype: str) -> list[str]:
        try:
            if rtype == "PTR":
                ipaddress.ip_address(target)
                host, aliases, _ = socket.gethostbyaddr(target)
                return [host, *aliases]
            family = socket.AF_INET6 if rtype == "AAAA" else socket.AF_INET
            infos = socket.getaddrinfo(target, None, family=family, type=socket.SOCK_STREAM)
            return sorted({str(info[4][0]) for info in infos})
        except Exception:
            return []
