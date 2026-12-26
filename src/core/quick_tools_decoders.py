"""Pure offline decoders, token inspectors, SafeLinks unwrapper, timestamp converter, and hash utilities."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
FILETIME_NEVER_EXPIRES = 9223372036854775807

_JWT_RE = re.compile(r"^[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*$")
_B64_CHARS_RE = re.compile(r"^[A-Za-z0-9+/=_-]+$")
_PROOFPOINT_V3_RE = re.compile(r"https?://urldefense\.com/v3/__(.+?)__;([^/\"'\s]*)", re.IGNORECASE)
_DIGITS_ONLY_RE = re.compile(r"^-?\d+$")
_ENTRA_CLAIM_KEYS = (
    "tid",
    "oid",
    "upn",
    "preferred_username",
    "unique_name",
    "appid",
    "azp",
    "aud",
    "iss",
    "scp",
    "roles",
    "amr",
)


@dataclass(frozen=True)
class AutoDecodeResult:
    """Result from Smart Auto-Detect decoding."""

    detected_kind: str
    summary: str
    decoded_text: str
    details: dict[str, Any]


@dataclass(frozen=True)
class JwtInspectionResult:
    """Decoded header, payload, and expiry analysis for a JWT / Entra ID token."""

    header: dict[str, Any]
    payload: dict[str, Any]
    issued_at_str: str
    not_before_str: str
    expires_at_str: str
    is_expired: Optional[bool]
    expiry_badge: str
    highlights: dict[str, Any]


@dataclass(frozen=True)
class UnwrapResult:
    """Result of unwrapping Outlook SafeLinks, Proofpoint, Mimecast, or Google redirect URLs."""

    provider: str
    original_url: str
    unwrapped_url: str
    was_wrapped: bool


@dataclass(frozen=True)
class TimestampConversionResult:
    """Converted timestamp across Local/UTC ISO-8601, Unix Epoch, and Windows AD FILETIME."""

    source_kind: str
    local_iso: str
    utc_iso: str
    unix_seconds: Optional[int]
    unix_millis: Optional[int]
    windows_filetime: Optional[int]
    note: str = ""


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def _pad_b64(value: str) -> str:
    clean = re.sub(r"\s+", "", value or "")
    rem = len(clean) % 4
    if rem:
        clean += "=" * (4 - rem)
    return clean


def _decode_b64_bytes(text: str) -> bytes:
    cleaned = _pad_b64(text)
    if not cleaned:
        raise ValueError("Input is empty.")
    try:
        return base64.b64decode(cleaned, validate=True)
    except Exception:
        normalized = cleaned.replace("-", "+").replace("_", "/")
        return base64.b64decode(normalized, validate=False)


def encode_base64(text: str, *, urlsafe: bool = False, ps_utf16le: bool = False) -> str:
    """Encode text as standard Base64, Base64URL, or PowerShell UTF-16LE -EncodedCommand."""
    encoding = "utf-16-le" if ps_utf16le else "utf-8"
    raw = (text or "").encode(encoding)
    if urlsafe and not ps_utf16le:
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return base64.b64encode(raw).decode("ascii")


def decode_base64(text: str, *, ps_utf16le: bool = False) -> str:
    """Decode standard/URL-safe Base64 or PowerShell UTF-16LE -EncodedCommand payload."""
    raw = _decode_b64_bytes(text)
    if ps_utf16le:
        if len(raw) % 2 != 0:
            raise ValueError("PowerShell UTF-16LE payload must have an even byte length.")
        return raw.decode("utf-16-le")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _format_epoch_pair(ts_value: Any) -> tuple[str, Optional[datetime]]:
    if not isinstance(ts_value, (int, float)):
        return "—", None
    try:
        dt_utc = datetime.fromtimestamp(float(ts_value), tz=timezone.utc)
        dt_local = dt_utc.astimezone()
        return (
            f"Local: {dt_local.strftime('%Y-%m-%d %H:%M:%S %Z').strip()} | "
            f"UTC: {dt_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}",
            dt_utc,
        )
    except (OverflowError, OSError, ValueError):
        return "—", None


def _format_duration(seconds: float) -> str:
    secs = abs(int(round(seconds)))
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    if hours > 0:
        return f"{hours}h {mins}m"
    if mins > 0:
        return f"{mins}m {secs}s"
    return f"{secs}s"


def decode_jwt(token: str, *, now_utc: Optional[datetime] = None) -> JwtInspectionResult:
    """Decode JWT / Entra ID token header and payload without signature verification."""
    clean = (token or "").strip()
    if clean.lower().startswith("bearer "):
        clean = clean[7:].strip()
    parts = clean.split(".")
    if len(parts) < 2 or len(parts) > 3:
        raise ValueError("Invalid JWT format (expected header.payload.signature).")
    try:
        header = json.loads(_decode_b64_bytes(parts[0]).decode("utf-8"))
        payload = json.loads(_decode_b64_bytes(parts[1]).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Could not decode JWT JSON segments: {exc}") from exc
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise ValueError("JWT header and payload must be JSON objects.")

    iat_str, _ = _format_epoch_pair(payload.get("iat"))
    nbf_str, _ = _format_epoch_pair(payload.get("nbf"))
    exp_str, exp_dt = _format_epoch_pair(payload.get("exp"))

    now = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    if exp_dt is not None:
        delta = (exp_dt - now).total_seconds()
        if delta >= 0:
            is_expired: Optional[bool] = False
            expiry_badge = f"VALID (expires in {_format_duration(delta)})"
        else:
            is_expired = True
            expiry_badge = f"EXPIRED ({_format_duration(delta)} ago)"
    else:
        is_expired = None
        expiry_badge = "NO EXP CLAIM"

    highlights = {k: payload[k] for k in _ENTRA_CLAIM_KEYS if k in payload}
    return JwtInspectionResult(
        header=header,
        payload=payload,
        issued_at_str=iat_str,
        not_before_str=nbf_str,
        expires_at_str=exp_str,
        is_expired=is_expired,
        expiry_badge=expiry_badge,
        highlights=highlights,
    )


def _decode_proofpoint_v3_url(encoded: str) -> str:
    # Proofpoint v3 replaces '-' with '%' and '_' with '/' in some segments.
    # For standard wrapped URLs, unquote after restoring '*' escape markers when present.
    cleaned = encoded.replace("*", "%")
    return unquote(cleaned)


def _decode_proofpoint_v2_url(raw: str) -> str:
    # Proofpoint v2 substitutes ':'->'%3A', '/'->'%2F', etc. with '-' for '%' and '_' for '/'.
    step1 = raw.replace("-", "%").replace("_", "/")
    return unquote(step1)


def is_safelink_or_redirect(url: str) -> bool:
    """Return True if *url* looks like an Outlook SafeLink, Proofpoint, Mimecast, or Google redirect."""
    clean = (url or "").strip()
    if not clean:
        return False
    lower = clean.lower()
    if "safelinks.protection.outlook.com" in lower:
        return True
    if "urldefense.com/v3/" in lower or "urldefense.proofpoint.com" in lower:
        return True
    if "mimecast.com" in lower and "protect-" in lower:
        return True
    if "google.com/url?" in lower:
        return True
    return False


def unwrap_safelink_or_redirect(url: str) -> UnwrapResult:
    """Unwrap known email security link wrappers to their original target URL."""
    orig = (url or "").strip()
    if not orig:
        return UnwrapResult("None", "", "", False)

    m_v3 = _PROOFPOINT_V3_RE.match(orig)
    if m_v3:
        target = _decode_proofpoint_v3_url(m_v3.group(1))
        return UnwrapResult("Proofpoint URL Defense v3", orig, target, True)

    parsed = urlparse(orig)
    host = (parsed.netloc or "").lower()
    qs = parse_qs(parsed.query)

    if "safelinks.protection.outlook.com" in host:
        for param in ("url", "u"):
            if qs.get(param):
                return UnwrapResult("Outlook SafeLinks", orig, unquote(qs[param][0]), True)

    if "urldefense.proofpoint.com" in host:
        if qs.get("u"):
            return UnwrapResult("Proofpoint URL Defense v2", orig, _decode_proofpoint_v2_url(qs["u"][0]), True)

    if "mimecast.com" in host and "protect-" in host:
        for param in ("url", "u"):
            if qs.get(param):
                return UnwrapResult("Mimecast URL Protect", orig, unquote(qs[param][0]), True)

    if host.endswith("google.com") and parsed.path == "/url":
        for param in ("q", "url"):
            if qs.get(param):
                return UnwrapResult("Google Redirect", orig, unquote(qs[param][0]), True)

    decoded = unquote(orig)
    if decoded != orig:
        return UnwrapResult("URL Percent-Encoding", orig, decoded, True)
    return UnwrapResult("Direct URL", orig, orig, False)


def defang_ioc(text: str) -> str:
    """Defang URLs, domains, IPs, and emails for safe sharing in tickets."""
    out = text or ""
    out = re.sub(r"https://", "hxxps://", out, flags=re.IGNORECASE)
    out = re.sub(r"http://", "hxxp://", out, flags=re.IGNORECASE)
    out = out.replace(".", "[.]").replace("@", "[@]")
    return out


def refang_ioc(text: str) -> str:
    """Restore defanged URLs, domains, IPs, and emails back to their raw form."""
    out = text or ""
    out = re.sub(r"hxxps://", "https://", out, flags=re.IGNORECASE)
    out = re.sub(r"hxxp://", "http://", out, flags=re.IGNORECASE)
    out = out.replace("hxxps[:]//", "https://").replace("hxxp[:]//", "http://")
    out = out.replace("[.]", ".").replace("(.)", ".").replace("[@]", "@").replace("(@)", "@")
    return out


def _result_from_utc_dt(source_kind: str, dt_utc: datetime, *, note: str = "") -> TimestampConversionResult:
    dt_utc = dt_utc.astimezone(timezone.utc)
    dt_local = dt_utc.astimezone()
    unix_sec = int(dt_utc.timestamp())
    unix_ms = int(round(dt_utc.timestamp() * 1000))
    filetime = int((dt_utc - FILETIME_EPOCH).total_seconds() * 10_000_000)
    return TimestampConversionResult(
        source_kind=source_kind,
        local_iso=dt_local.strftime("%Y-%m-%d %H:%M:%S %Z").strip(),
        utc_iso=dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        unix_seconds=unix_sec,
        unix_millis=unix_ms,
        windows_filetime=filetime,
        note=note,
    )


def convert_timestamp(raw: str, *, now_utc: Optional[datetime] = None) -> TimestampConversionResult:
    """Convert Unix Epoch (sec/ms), 18-digit Windows AD FILETIME, ISO-8601, or 'now'."""
    text = (raw or "").strip()
    if not text or text.lower() == "now":
        now = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
        return _result_from_utc_dt("Current Time", now)

    if _DIGITS_ONLY_RE.match(text):
        val = int(text)
        if val in (0, FILETIME_NEVER_EXPIRES):
            return TimestampConversionResult(
                source_kind="Windows AD FILETIME",
                local_iso="Never expires",
                utc_iso="Never expires",
                unix_seconds=None,
                unix_millis=None,
                windows_filetime=val,
                note="AD sentinel value: account/password never expires (or not yet set for 0).",
            )
        abs_val = abs(val)
        if abs_val >= 10**16:
            dt_utc = FILETIME_EPOCH + timedelta(microseconds=val / 10.0)
            return _result_from_utc_dt("Windows AD FILETIME (100ns)", dt_utc)
        if abs_val >= 10**12:
            dt_utc = datetime.fromtimestamp(val / 1000.0, tz=timezone.utc)
            return _result_from_utc_dt("Unix Epoch (milliseconds)", dt_utc)
        dt_utc = datetime.fromtimestamp(float(val), tz=timezone.utc)
        return _result_from_utc_dt("Unix Epoch (seconds)", dt_utc)

    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        raise ValueError(
            "Unrecognized timestamp. Use Unix epoch (10/13 digits), AD FILETIME (18 digits), ISO-8601, or 'now'."
        ) from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return _result_from_utc_dt("ISO-8601", dt.astimezone(timezone.utc))


def compute_hashes_bytes(data: bytes) -> dict[str, str]:
    """Compute lowercase MD5, SHA-1, and SHA-256 hex digests for *data*."""
    return {
        "md5": hashlib.md5(data).hexdigest(),
        "sha1": hashlib.sha1(data).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def compute_hashes_text(text: str) -> dict[str, str]:
    """Compute lowercase MD5, SHA-1, and SHA-256 hex digests for UTF-8 *text*."""
    return compute_hashes_bytes((text or "").encode("utf-8"))


def _looks_like_utf16le_base64(raw: bytes) -> bool:
    if len(raw) < 4 or len(raw) % 2 != 0:
        return False
    zero_odds = sum(1 for i in range(1, len(raw), 2) if raw[i] == 0)
    return zero_odds / (len(raw) / 2) >= 0.45


def _format_jwt_text(res: JwtInspectionResult) -> str:
    lines = [
        f"Status: {res.expiry_badge}",
        f"Issued (iat): {res.issued_at_str}",
        f"Not Before (nbf): {res.not_before_str}",
        f"Expires (exp): {res.expires_at_str}",
    ]
    if res.highlights:
        lines.append("\nKey Entra / Identity Claims:")
        for key, val in res.highlights.items():
            lines.append(f"  {key}: {json.dumps(val, ensure_ascii=False)}")
    lines.append("\nHeader:")
    lines.append(json.dumps(res.header, indent=2, ensure_ascii=False))
    lines.append("\nPayload:")
    lines.append(json.dumps(res.payload, indent=2, ensure_ascii=False))
    return "\n".join(lines)


def format_timestamp_result(res: TimestampConversionResult) -> str:
    """Format a TimestampConversionResult as readable multi-line text."""
    lines = [
        f"Source: {res.source_kind}",
        f"Local:  {res.local_iso}",
        f"UTC:    {res.utc_iso}",
    ]
    if res.unix_seconds is not None:
        lines.append(f"Unix (s):  {res.unix_seconds}")
    if res.unix_millis is not None:
        lines.append(f"Unix (ms): {res.unix_millis}")
    if res.windows_filetime is not None:
        lines.append(f"AD FILETIME: {res.windows_filetime}")
    if res.note:
        lines.append(f"Note: {res.note}")
    return "\n".join(lines)


def auto_detect_and_decode(
    raw_text: str,
    *,
    now_utc: Optional[datetime] = None,
) -> AutoDecodeResult:
    """Automatically detect JWT, SafeLink/URL, timestamp, PowerShell Base64, or Base64."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Paste a JWT, SafeLink, Base64 string, PowerShell -EncodedCommand, Epoch, or AD FILETIME.")

    # 1. JWT / Entra ID Token
    candidate_jwt = text[7:].strip() if text.lower().startswith("bearer ") else text
    if _JWT_RE.match(candidate_jwt):
        res = decode_jwt(candidate_jwt, now_utc=now_utc)
        return AutoDecodeResult(
            detected_kind="JWT / Entra ID Token",
            summary=res.expiry_badge,
            decoded_text=_format_jwt_text(res),
            details={"is_expired": res.is_expired, "highlights": res.highlights},
        )

    # 2. SafeLinks / Proofpoint / Mimecast / Redirect URL
    if is_safelink_or_redirect(text):
        unwrapped = unwrap_safelink_or_redirect(text)
        return AutoDecodeResult(
            detected_kind=unwrapped.provider,
            summary=f"Unwrapped {unwrapped.provider}",
            decoded_text=f"Provider: {unwrapped.provider}\nTarget:   {unwrapped.unwrapped_url}",
            details={"unwrapped_url": unwrapped.unwrapped_url},
        )

    # 3. Numeric Epoch / Windows AD FILETIME
    if _DIGITS_ONLY_RE.match(text) and (len(text.lstrip("-")) >= 9 or text in ("0",)):
        ts_res = convert_timestamp(text, now_utc=now_utc)
        return AutoDecodeResult(
            detected_kind=ts_res.source_kind,
            summary=ts_res.utc_iso,
            decoded_text=format_timestamp_result(ts_res),
            details={"utc_iso": ts_res.utc_iso},
        )

    # 4. Base64 / PowerShell -EncodedCommand (UTF-16LE)
    compact = re.sub(r"\s+", "", text)
    if len(compact) >= 8 and _B64_CHARS_RE.match(compact):
        try:
            raw_bytes = _decode_b64_bytes(compact)
            if _looks_like_utf16le_base64(raw_bytes):
                ps_text = raw_bytes.decode("utf-16-le")
                return AutoDecodeResult(
                    detected_kind="PowerShell -EncodedCommand (UTF-16LE Base64)",
                    summary=f"Decoded {len(ps_text)} chars",
                    decoded_text=ps_text,
                    details={"byte_length": len(raw_bytes)},
                )
            utf8_text = raw_bytes.decode("utf-8")
            if utf8_text and all(ch.isprintable() or ch in "\r\n\t" for ch in utf8_text):
                return AutoDecodeResult(
                    detected_kind="Base64 (UTF-8)",
                    summary=f"Decoded {len(utf8_text)} chars",
                    decoded_text=utf8_text,
                    details={"byte_length": len(raw_bytes)},
                )
        except Exception:
            pass

    # 5. Percent-encoded URL/text
    if "%" in text:
        unquoted = unquote(text)
        if unquoted != text:
            return AutoDecodeResult(
                detected_kind="URL Percent-Encoding",
                summary="Decoded percent-encoding",
                decoded_text=unquoted,
                details={},
            )

    # 6. ISO-8601 timestamp fallback
    try:
        ts_res = convert_timestamp(text, now_utc=now_utc)
        return AutoDecodeResult(
            detected_kind=ts_res.source_kind,
            summary=ts_res.utc_iso,
            decoded_text=format_timestamp_result(ts_res),
            details={"utc_iso": ts_res.utc_iso},
        )
    except ValueError:
        pass

    # 7. Plain text -> compute hashes as helpful fallback
    hashes = compute_hashes_text(text)
    return AutoDecodeResult(
        detected_kind="Plain Text (Hashes Computed)",
        summary="SHA-256 / SHA-1 / MD5",
        decoded_text=(
            f"SHA-256: {hashes['sha256']}\n"
            f"SHA-1:   {hashes['sha1']}\n"
            f"MD5:     {hashes['md5']}"
        ),
        details=hashes,
    )


def format_decoder_summary(title: str, body: str, *, language: str = "en") -> str:
    """Format decoder/inspector output for one-click insertion into a ticket note."""
    fr = _is_fr(language)
    heading = f"[Décodeur — {title}]" if fr else f"[Decoder — {title}]"
    return f"{heading}\n{(body or '').strip()}".strip()
