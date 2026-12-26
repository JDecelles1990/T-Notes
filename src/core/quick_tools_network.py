"""Pure offline IPv4/CIDR subnet math, MAC normalization, probe validators, and ping parser."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
from typing import Any, Optional
from urllib.parse import urlparse

VALID_DNS_RECORD_TYPES: tuple[str, ...] = (
    "A",
    "AAAA",
    "MX",
    "TXT",
    "SPF",
    "DMARC",
    "DKIM",
    "CNAME",
    "NS",
    "PTR",
)

_HOSTNAME_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_BAD_HOST_CHARS_RE = re.compile(r"[\s;&|`$<>\"'\\(){}\[\]*?]")
_MAC_HEX_RE = re.compile(r"^[0-9A-Fa-f]{12}$")

_PING_STATS_EN_RE = re.compile(
    r"Sent\s*=\s*(\d+),\s*Received\s*=\s*(\d+),\s*Lost\s*=\s*(\d+)\s*\((\d+)%",
    re.IGNORECASE,
)
_PING_STATS_FR_RE = re.compile(
    r"Envoy[ée]s\s*=\s*(\d+),\s*Re[çc]us\s*=\s*(\d+),\s*Perdus\s*=\s*(\d+)\s*\(.*?(\d+)\s*%",
    re.IGNORECASE,
)
_PING_RTT_EN_RE = re.compile(
    r"Minimum\s*=\s*(\d+)\s*ms,\s*Maximum\s*=\s*(\d+)\s*ms,\s*Average\s*=\s*(\d+)\s*ms",
    re.IGNORECASE,
)
_PING_RTT_FR_RE = re.compile(
    r"Minimum\s*=\s*(\d+)\s*ms,\s*Maximum\s*=\s*(\d+)\s*ms,\s*Moyenne\s*=\s*(\d+)\s*ms",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SubnetInfo:
    """Calculated IPv4/CIDR subnet properties."""

    input_spec: str
    cidr: str
    network: str
    broadcast: str
    subnet_mask: str
    wildcard_mask: str
    prefix_length: int
    first_usable: str
    last_usable: str
    usable_hosts: int
    total_addresses: int
    ip_class: str
    scope: str
    binary_mask: str


@dataclass(frozen=True)
class MacInfo:
    """Normalized MAC address formats and IEEE bit flags."""

    colon: str
    hyphen: str
    cisco_dot: str
    bare: str
    oui: str
    is_multicast: bool
    is_locally_administered: bool


@dataclass(frozen=True)
class PingStats:
    """Parsed Windows ICMP ping statistics (English and French locales)."""

    sent: int
    received: int
    lost: int
    loss_percent: int
    min_ms: Optional[int]
    max_ms: Optional[int]
    avg_ms: Optional[int]


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def _ipv4_class(addr: ipaddress.IPv4Address) -> str:
    first = int(str(addr).split(".")[0])
    if first <= 127:
        return "A"
    if first <= 191:
        return "B"
    if first <= 223:
        return "C"
    if first <= 239:
        return "D (Multicast)"
    return "E (Reserved)"


def _ipv4_scope(net: ipaddress.IPv4Network) -> str:
    cgnat = ipaddress.IPv4Network("100.64.0.0/10")
    if net.is_loopback:
        return "Loopback (RFC 1122)"
    if net.is_link_local:
        return "Link-Local / APIPA (RFC 3927)"
    if net.subnet_of(cgnat):
        return "CGNAT / Shared Address (RFC 6598)"
    if net.is_private:
        return "Private (RFC 1918)"
    if net.is_multicast:
        return "Multicast"
    if net.is_reserved:
        return "Reserved"
    return "Public / Routable"


def calculate_ipv4_subnet(spec: str, mask_override: str = "") -> SubnetInfo:
    """Calculate IPv4 subnet parameters from CIDR, 'IP MASK', or bare IPv4 (defaults /24)."""
    raw = (spec or "").strip()
    if not raw:
        raise ValueError("Enter an IPv4 address or CIDR block (e.g. 192.168.10.42/24).")

    mask_ov = (mask_override or "").strip()
    if mask_ov:
        target = f"{raw.split('/')[0].strip()}/{mask_ov}"
    elif " " in raw:
        parts = [p for p in raw.split() if p]
        if len(parts) != 2:
            raise ValueError("Invalid subnet format. Use '10.0.0.5/24' or '10.0.0.5 255.255.252.0'.")
        target = f"{parts[0]}/{parts[1]}"
    elif "/" not in raw:
        target = f"{raw}/24"
    else:
        target = raw

    try:
        net = ipaddress.IPv4Network(target, strict=False)
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4/CIDR specification: {raw}") from exc

    total = int(net.num_addresses)
    if net.prefixlen == 32:
        usable = 1
        first_usable = str(net.network_address)
        last_usable = str(net.network_address)
    elif net.prefixlen == 31:
        # RFC 3021 point-to-point link
        usable = 2
        first_usable = str(net.network_address)
        last_usable = str(net.broadcast_address)
    else:
        usable = max(0, total - 2)
        first_usable = str(net.network_address + 1)
        last_usable = str(net.broadcast_address - 1)

    mask_octets = [int(o) for o in str(net.netmask).split(".")]
    binary_mask = ".".join(f"{o:08b}" for o in mask_octets)

    return SubnetInfo(
        input_spec=raw,
        cidr=str(net),
        network=str(net.network_address),
        broadcast=str(net.broadcast_address),
        subnet_mask=str(net.netmask),
        wildcard_mask=str(net.hostmask),
        prefix_length=net.prefixlen,
        first_usable=first_usable,
        last_usable=last_usable,
        usable_hosts=usable,
        total_addresses=total,
        ip_class=_ipv4_class(net.network_address),
        scope=_ipv4_scope(net),
        binary_mask=binary_mask,
    )


def normalize_mac(raw_mac: str) -> MacInfo:
    """Normalize a MAC address across colon, hyphen, Cisco dotted, and bare formats."""
    cleaned = re.sub(r"[:\-\.\s]", "", (raw_mac or "").strip())
    if not _MAC_HEX_RE.match(cleaned):
        raise ValueError("Invalid MAC address (expected 12 hex characters).")
    upper = cleaned.upper()
    pairs = [upper[i : i + 2] for i in range(0, 12, 2)]
    first_octet = int(pairs[0], 16)
    return MacInfo(
        colon=":".join(pairs),
        hyphen="-".join(pairs),
        cisco_dot=".".join(upper[i : i + 4].lower() for i in range(0, 12, 4)),
        bare=upper,
        oui=":".join(pairs[:3]),
        is_multicast=bool(first_octet & 0x01),
        is_locally_administered=bool(first_octet & 0x02),
    )


def validate_probe_host(raw: str) -> str:
    """Strictly validate an IPv4, IPv6, or RFC-1123 hostname (extracting host if URL is pasted)."""
    candidate = (raw or "").strip()
    if not candidate:
        raise ValueError("Enter a hostname, domain, or IP address.")
    if candidate.lower().startswith(("http://", "https://")):
        parsed = urlparse(candidate)
        candidate = (parsed.hostname or "").strip()
    candidate = candidate.rstrip(".")
    if not candidate or len(candidate) > 253 or _BAD_HOST_CHARS_RE.search(candidate):
        raise ValueError("Invalid hostname or IP address (unsafe or illegal characters).")

    try:
        ipaddress.ip_address(candidate)
        return candidate
    except ValueError:
        pass

    labels = candidate.split(".")
    if any(not _HOSTNAME_LABEL_RE.match(lbl) for lbl in labels):
        raise ValueError("Invalid RFC-1123 hostname.")
    return candidate.lower()


def validate_dns_record_type(rtype: str) -> str:
    """Validate and normalize DNS record type for read-only lookup."""
    norm = (rtype or "A").strip().upper()
    if norm not in VALID_DNS_RECORD_TYPES:
        raise ValueError(f"Unsupported DNS record type: {rtype}")
    return norm


def validate_tcp_port(port: int | str) -> int:
    """Validate TCP port strictly within 1..65535."""
    try:
        value = int(str(port).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("TCP port must be an integer between 1 and 65535.") from exc
    if not (1 <= value <= 65535):
        raise ValueError("TCP port must be between 1 and 65535.")
    return value


def parse_ping_output(stdout: str) -> PingStats:
    """Parse English or French Windows `ping` command output into PingStats."""
    text = stdout or ""
    m_stats = _PING_STATS_EN_RE.search(text) or _PING_STATS_FR_RE.search(text)
    if m_stats:
        sent, received, lost, loss_pct = (int(g) for g in m_stats.groups())
    else:
        sent, received, lost, loss_pct = 0, 0, 0, 100

    m_rtt = _PING_RTT_EN_RE.search(text) or _PING_RTT_FR_RE.search(text)
    if m_rtt:
        min_ms, max_ms, avg_ms = (int(g) for g in m_rtt.groups())
    else:
        min_ms = max_ms = avg_ms = None

    return PingStats(
        sent=sent,
        received=received,
        lost=lost,
        loss_percent=loss_pct,
        min_ms=min_ms,
        max_ms=max_ms,
        avg_ms=avg_ms,
    )


def format_subnet_text(info: SubnetInfo, *, language: str = "en") -> str:
    fr = _is_fr(language)
    if fr:
        return (
            f"CIDR :          {info.cidr}\n"
            f"Réseau :        {info.network}\n"
            f"Diffusion :     {info.broadcast}\n"
            f"Masque :        {info.subnet_mask} (/{info.prefix_length})\n"
            f"Masque gén. :   {info.wildcard_mask}\n"
            f"Plage utile :   {info.first_usable} - {info.last_usable} ({info.usable_hosts} hôtes / {info.total_addresses} total)\n"
            f"Classe / Portée:{info.ip_class} | {info.scope}\n"
            f"Binaire :       {info.binary_mask}"
        )
    return (
        f"CIDR:           {info.cidr}\n"
        f"Network:        {info.network}\n"
        f"Broadcast:      {info.broadcast}\n"
        f"Subnet Mask:    {info.subnet_mask} (/{info.prefix_length})\n"
        f"Wildcard Mask:  {info.wildcard_mask}\n"
        f"Usable Range:   {info.first_usable} - {info.last_usable} ({info.usable_hosts} hosts / {info.total_addresses} total)\n"
        f"Class / Scope:  {info.ip_class} | {info.scope}\n"
        f"Binary Mask:    {info.binary_mask}"
    )


def format_mac_text(info: MacInfo, *, language: str = "en") -> str:
    fr = _is_fr(language)
    cast = ("Multidiffusion" if info.is_multicast else "Unidiffusion") if fr else ("Multicast" if info.is_multicast else "Unicast")
    admin = ("Locale (LAA)" if info.is_locally_administered else "Universelle (UAA)") if fr else ("Locally Administered (LAA)" if info.is_locally_administered else "Universally Administered (UAA)")
    if fr:
        return (
            f"Deux-points : {info.colon}\n"
            f"Tiret :       {info.hyphen}\n"
            f"Cisco :       {info.cisco_dot}\n"
            f"Brut :        {info.bare}\n"
            f"OUI :         {info.oui}\n"
            f"Drapeaux :    {cast}, {admin}"
        )
    return (
        f"Colon:        {info.colon}\n"
        f"Hyphen:       {info.hyphen}\n"
        f"Cisco Dot:    {info.cisco_dot}\n"
        f"Bare:         {info.bare}\n"
        f"OUI:          {info.oui}\n"
        f"Flags:        {cast}, {admin}"
    )


def format_network_summary(kind: str, payload: dict[str, Any], *, language: str = "en") -> str:
    """Format subnet, MAC, DNS, port, or ping output for ticket insertion."""
    fr = _is_fr(language)
    title_map = {
        "subnet": "Sous-réseau IPv4" if fr else "IPv4 Subnet",
        "mac": "Adresse MAC" if fr else "MAC Address",
        "dns": "Requête DNS" if fr else "DNS Lookup",
        "port": "Test Port TCP" if fr else "TCP Port Check",
        "ping": "Test Ping ICMP" if fr else "ICMP Ping",
    }
    heading = title_map.get(kind, kind.upper())
    text = str(payload.get("text") or "").strip()
    return f"[{heading}]\n{text}".strip()
