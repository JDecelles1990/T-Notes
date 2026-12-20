"""Pure-Python MSP CSV bulk importer, dry-run diff planner, and portable exporter."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import re
from typing import Any, Optional
from uuid import UUID

CANONICAL_EXPORT_COLUMNS: tuple[str, ...] = (
    "name",
    "shortcode",
    "language",
    "primary_domain",
    "onmicrosoft_domain",
    "tenant_id",
    "identity_mode",
    "is_vip",
    "ninja_org",
    "halopsa_id",
    "cipp_ref",
    "keeper_folder_ref",
    "vpn_info",
    "onprem_servers",
    "firewall_isp",
    "backup_platform",
    "licensing_summary",
    "defender_ca_notes",
    "contact_name",
    "contact_email",
    "contact_phone",
    "authorized_approvers",
    "vip_users",
    "escalation_rules",
    "notes",
)

CORE_COMPANY_FIELDS: tuple[str, ...] = (
    "name",
    "shortcode",
    "language",
    "primary_domain",
    "onmicrosoft_domain",
    "tenant_id",
    "identity_mode",
    "is_vip",
    "contact_name",
    "contact_email",
    "contact_phone",
    "notes",
)

METADATA_ONLY_FIELDS: tuple[str, ...] = (
    "ninja_org",
    "halopsa_id",
    "cipp_ref",
    "keeper_folder_ref",
    "vpn_info",
    "onprem_servers",
    "firewall_isp",
    "backup_platform",
    "licensing_summary",
    "defender_ca_notes",
    "authorized_approvers",
    "vip_users",
    "escalation_rules",
)

FIELD_LABELS: dict[str, str] = {
    "name": "Company Name *",
    "shortcode": "Shortcode",
    "language": "Language",
    "primary_domain": "Primary Domain",
    "onmicrosoft_domain": ".onmicrosoft.com",
    "tenant_id": "Tenant ID (M365)",
    "identity_mode": "Identity Model",
    "is_vip": "VIP Flag",
    "ninja_org": "NinjaRMM Org",
    "halopsa_id": "HaloPSA Client ID",
    "cipp_ref": "CIPP Reference",
    "keeper_folder_ref": "Keeper Folder Ref",
    "vpn_info": "VPN Info",
    "onprem_servers": "On-Prem Servers",
    "firewall_isp": "Firewall / ISP",
    "backup_platform": "Backup Platform",
    "licensing_summary": "Licensing Summary",
    "defender_ca_notes": "Defender / CA Notes",
    "contact_name": "Primary Contact",
    "contact_email": "Contact Email",
    "contact_phone": "Contact Phone",
    "authorized_approvers": "Authorized Approvers",
    "vip_users": "VIP Users",
    "escalation_rules": "Escalation Rules",
    "notes": "Support Notes",
}

_SECRET_TOKENS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "secrets",
        "token",
        "tokens",
        "mfa",
        "seed",
        "seeds",
        "credential",
        "credentials",
        "passphrase",
        "totp",
    }
)

_SECRET_SUBSTRINGS = (
    "password",
    "passwd",
    "secret",
    "token",
    "apikey",
    "privatekey",
    "mfaseed",
    "mfasecret",
    "credential",
    "passphrase",
    "accesskey",
    "authkey",
)

_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "name": (
        "name",
        "display_name",
        "displayname",
        "company",
        "company name",
        "company_name",
        "client",
        "client name",
        "client_name",
        "organization",
        "organization name",
        "organization_name",
        "customername",
        "customer name",
        "customer_name",
        "tenant name",
        "tenant_name",
    ),
    "shortcode": ("shortcode", "short code", "short_code", "code", "alias", "acronym", "key"),
    "language": ("language", "lang", "locale", "langue"),
    "primary_domain": (
        "primary_domain",
        "primary domain",
        "domain",
        "defaultdomainname",
        "email domain",
        "email_domain",
    ),
    "onmicrosoft_domain": (
        "onmicrosoft_domain",
        "onmicrosoft domain",
        "initialdomainname",
        "onmicrosoft",
    ),
    "tenant_id": (
        "tenant_id",
        "tenantid",
        "tenant id",
        "customerid",
        "customer_id",
        "azure tenant id",
        "entra tenant id",
    ),
    "identity_mode": ("identity_mode", "identity mode", "identity model", "identity_model"),
    "is_vip": ("is_vip", "vip", "priority"),
    "ninja_org": ("ninja_org", "ninja org", "ninjaone", "ninjarmm", "organization id", "organization_id"),
    "halopsa_id": ("halopsa_id", "halopsa id", "halo_id", "halo id", "client_id", "client id", "account_id", "account id"),
    "cipp_ref": ("cipp_ref", "cipp ref", "cipp"),
    "keeper_folder_ref": ("keeper_folder_ref", "keeper folder ref", "keeper_folder", "keeper ref"),
    "vpn_info": ("vpn_info", "vpn info", "vpn"),
    "onprem_servers": ("onprem_servers", "onprem servers", "on_prem_servers", "servers"),
    "firewall_isp": ("firewall_isp", "firewall isp", "firewall", "isp"),
    "backup_platform": ("backup_platform", "backup platform", "backup"),
    "licensing_summary": ("licensing_summary", "licensing summary", "licensing", "licenses"),
    "defender_ca_notes": ("defender_ca_notes", "defender ca notes", "defender notes", "ca notes"),
    "contact_name": ("contact_name", "contact name", "primary contact", "primary_contact", "contact"),
    "contact_email": ("contact_email", "contact email", "email", "e-mail"),
    "contact_phone": ("contact_phone", "contact phone", "phone", "telephone", "tel"),
    "authorized_approvers": ("authorized_approvers", "authorized approvers", "approvers"),
    "vip_users": ("vip_users", "vip users"),
    "escalation_rules": ("escalation_rules", "escalation rules", "escalation"),
    "notes": ("notes", "note", "comments", "comment", "description"),
}

_VALID_POLICIES = frozenset({"merge_non_empty", "skip_existing"})
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")


@dataclass(frozen=True)
class ParsedCsvData:
    """Decoded and parsed CSV content with secret headers scrubbed."""

    headers: tuple[str, ...]
    rows: tuple[dict[str, str], ...]
    encoding: str
    delimiter: str
    blocked_secret_columns: tuple[str, ...]
    suggested_mapping: dict[str, str]
    detected_preset: str


@dataclass(frozen=True)
class PlannedCompanyCreate:
    """Dry-run representation of a new company record to insert."""

    row_number: int
    display_name: str
    shortcode: str = ""
    language: str = "FR-CA"
    primary_domain: str = ""
    onmicrosoft_domain: str = ""
    tenant_id: str = ""
    identity_mode: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    notes: str = ""
    is_vip: bool = False
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PlannedCompanyUpdate:
    """Dry-run representation of non-empty field additions to an existing company."""

    row_number: int
    company_id: str
    display_name: str
    primary_domain: str
    tenant_id: str
    field_updates: dict[str, Any] = field(default_factory=dict)
    metadata_updates: dict[str, str] = field(default_factory=dict)
    updated_field_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlannedSkippedRow:
    """Dry-run representation of a skipped CSV row and explicit reason."""

    row_number: int
    display_name: str
    primary_domain: str
    tenant_id: str
    reason: str


@dataclass(frozen=True)
class CsvImportPlan:
    """Complete deterministic dry-run import plan ready for preview or atomic apply."""

    to_create: tuple[PlannedCompanyCreate, ...]
    to_update: tuple[PlannedCompanyUpdate, ...]
    skipped_rows: tuple[PlannedSkippedRow, ...]
    blocked_secret_columns: tuple[str, ...]
    detected_headers: tuple[str, ...]
    suggested_mapping: dict[str, str]
    policy: str
    encoding: str
    delimiter: str
    detected_preset: str


def _normalize_header_key(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (header or "").strip().lower()).strip("_")


def _compact_header_key(header: str) -> str:
    return _normalize_header_key(header).replace("_", "")


def is_secret_header(header: str) -> bool:
    """Return True if a CSV column name suggests credentials, tokens, passwords, or MFA secrets."""
    norm = _normalize_header_key(header)
    if not norm:
        return False
    tokens = set(norm.split("_"))
    if tokens & _SECRET_TOKENS:
        return True
    compact = norm.replace("_", "")
    return any(sub in compact for sub in _SECRET_SUBSTRINGS)


def _detect_preset(headers: list[str]) -> str:
    compacts = {_compact_header_key(h) for h in headers if (h or "").strip()}
    canonical_hits = sum(1 for col in CANONICAL_EXPORT_COLUMNS if _compact_header_key(col) in compacts)
    if canonical_hits >= 10:
        return "T-Notes"
    if compacts & {"defaultdomainname", "customerid", "initialdomainname"}:
        return "CIPP"
    if compacts & {"organizationname", "organizationid", "ninjarmm", "ninjaone"}:
        return "NinjaRMM"
    if compacts & {"halopsaid", "haloid", "clientid", "accountid"}:
        return "HaloPSA"
    if canonical_hits >= 5:
        return "T-Notes"
    return "Generic"


def suggest_column_mapping(headers: list[str]) -> tuple[dict[str, str], tuple[str, ...], str]:
    """Auto-map CSV headers to T-Notes canonical fields while excluding secret columns."""
    blocked: list[str] = []
    usable: list[str] = []
    for raw_header in headers:
        header = (raw_header or "").strip()
        if not header:
            continue
        if is_secret_header(header):
            blocked.append(header)
        else:
            usable.append(header)

    by_compact: dict[str, str] = {}
    for header in usable:
        compact = _compact_header_key(header)
        if compact and compact not in by_compact:
            by_compact[compact] = header

    mapping: dict[str, str] = {}
    used_headers: set[str] = set()
    for field_name in CANONICAL_EXPORT_COLUMNS:
        aliases = _FIELD_ALIASES.get(field_name, (field_name,))
        for alias in aliases:
            candidate = by_compact.get(_compact_header_key(alias))
            if candidate and candidate not in used_headers:
                mapping[field_name] = candidate
                used_headers.add(candidate)
                break

    return mapping, tuple(blocked), _detect_preset(usable)


def decode_csv_bytes(raw_bytes: bytes) -> tuple[str, str]:
    """Decode CSV bytes using utf-8-sig first, falling back cleanly to cp1252."""
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        try:
            return raw_bytes.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            pass
    try:
        return raw_bytes.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        try:
            return raw_bytes.decode("cp1252"), "cp1252"
        except UnicodeDecodeError:
            return raw_bytes.decode("latin-1"), "latin-1"


def detect_csv_delimiter(text: str) -> str:
    """Detect comma vs semicolon delimiter from CSV content with safe comma fallback."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ","
    sample = "\n".join(lines[:10])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;")
        if dialect.delimiter in (",", ";"):
            return dialect.delimiter
    except csv.Error:
        pass
    first_line = lines[0]
    if first_line.count(";") > first_line.count(","):
        return ";"
    return ","


def parse_company_csv_bytes(raw_bytes: bytes) -> ParsedCsvData:
    """Parse raw CSV bytes into normalized rows with secret columns scrubbed."""
    text, encoding = decode_csv_bytes(raw_bytes)
    delimiter = detect_csv_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)

    raw_headers: list[str] = []
    raw_data_rows: list[list[str]] = []
    for row in reader:
        if not any((cell or "").strip() for cell in row):
            continue
        if not raw_headers:
            raw_headers = [(cell or "").strip() for cell in row]
        else:
            raw_data_rows.append(row)

    # Disambiguate rare duplicate header names deterministically while keeping originals readable
    seen_header_counts: dict[str, int] = {}
    headers: list[str] = []
    for idx, h in enumerate(raw_headers):
        base = h or f"column_{idx + 1}"
        count = seen_header_counts.get(base, 0) + 1
        seen_header_counts[base] = count
        headers.append(base if count == 1 else f"{base}_{count}")

    suggested_mapping, blocked_secrets, preset = suggest_column_mapping(headers)
    blocked_set = set(blocked_secrets)

    parsed_rows: list[dict[str, str]] = []
    for row_vals in raw_data_rows:
        row_dict: dict[str, str] = {}
        for idx, header in enumerate(headers):
            if header in blocked_set or is_secret_header(header):
                continue
            val = row_vals[idx].strip() if idx < len(row_vals) else ""
            row_dict[header] = val
        parsed_rows.append(row_dict)

    return ParsedCsvData(
        headers=tuple(headers),
        rows=tuple(parsed_rows),
        encoding=encoding,
        delimiter=delimiter,
        blocked_secret_columns=blocked_secrets,
        suggested_mapping=suggested_mapping,
        detected_preset=preset,
    )


def parse_company_csv_file(path: Path | str) -> ParsedCsvData:
    """Read and parse a CSV file from disk."""
    raw_bytes = Path(path).read_bytes()
    return parse_company_csv_bytes(raw_bytes)


def normalize_language(raw: str) -> str:
    """Normalize incoming language strings to FR-CA, EN-CA, or Bilingual (empty if blank)."""
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return ""
    if cleaned in {"fr", "fr-ca", "fr_ca", "french", "français", "francais"} or cleaned.startswith("fr-"):
        return "FR-CA"
    if cleaned in {"en", "en-ca", "en_ca", "en-us", "en_us", "english", "anglais"} or cleaned.startswith("en-"):
        return "EN-CA"
    if cleaned in {"bilingual", "bilingue", "bi", "fr/en", "en/fr"}:
        return "Bilingual"
    return (raw or "").strip()


def parse_bool_flag(raw: str) -> Optional[bool]:
    """Parse boolean CSV strings (true/1/yes/oui -> True, false/0/no/non -> False, blank -> None)."""
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return None
    if cleaned in {"true", "1", "yes", "oui", "y", "o", "vip"}:
        return True
    if cleaned in {"false", "0", "no", "non", "n"}:
        return False
    return None


def normalize_domain(raw: str) -> tuple[str, Optional[str]]:
    """Normalize and validate an optional DNS domain string."""
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return "", None
    for prefix in ("https://", "http://"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
    cleaned = cleaned.split("/", 1)[0].strip().rstrip(".")
    if len(cleaned) > 253 or len(cleaned.split(".")) < 2:
        return cleaned, f"Invalid domain '{raw.strip()}'"
    if any(not _DOMAIN_LABEL_RE.fullmatch(label) for label in cleaned.split(".")):
        return cleaned, f"Invalid domain '{raw.strip()}'"
    return cleaned, None


def normalize_tenant_id(raw: str) -> tuple[str, Optional[str]]:
    """Normalize and validate an optional Microsoft Entra tenant UUID."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "", None
    if not _UUID_RE.fullmatch(cleaned):
        return cleaned, f"Invalid Tenant ID UUID '{cleaned}'"
    return str(UUID(cleaned)), None


def _has_control_chars(value: str) -> bool:
    return any(ord(c) < 32 and c not in ("\n", "\r", "\t") or ord(c) == 127 for c in value)


def _sanitized_single_line(value: str, limit: int) -> str:
    cleaned = " ".join((value or "").replace("\r", " ").replace("\n", " ").split()).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].strip()
    return "".join(ch for ch in cleaned if ord(ch) >= 32 and ord(ch) != 127)


def _sanitized_multiline(value: str, limit: int) -> str:
    cleaned = (value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].strip()
    return "".join(ch for ch in cleaned if (ord(ch) >= 32 or ch in ("\n", "\t")) and ord(ch) != 127)


def _existing_field_value(company: dict[str, Any], field_name: str) -> Any:
    if field_name in METADATA_ONLY_FIELDS:
        meta = company.get("metadata") or {}
        if not isinstance(meta, dict):
            return ""
        return str(meta.get(field_name) or "").strip()
    if field_name == "name":
        return str(company.get("display_name") or company.get("name") or "").strip()
    if field_name == "is_vip":
        return bool(company.get("is_vip", False))
    if field_name in ("contact_name", "contact_email", "contact_phone"):
        direct = str(company.get(field_name) or "").strip()
        if direct:
            return direct
        meta = company.get("metadata") or {}
        return str((meta.get(field_name) if isinstance(meta, dict) else "") or "").strip()
    return str(company.get(field_name) or "").strip()


def plan_company_csv_import(
    parsed: ParsedCsvData,
    existing_companies: list[dict[str, Any]],
    *,
    mapping: Optional[dict[str, str]] = None,
    policy: str = "merge_non_empty",
) -> CsvImportPlan:
    """Compute a deterministic dry-run import plan against existing directory rows."""
    if policy not in _VALID_POLICIES:
        raise ValueError(f"Unsupported import policy: {policy!r}")

    raw_mapping = mapping if mapping is not None else parsed.suggested_mapping
    active_mapping: dict[str, str] = {}
    for target_field, csv_col in raw_mapping.items():
        if target_field not in CANONICAL_EXPORT_COLUMNS:
            continue
        col_name = (csv_col or "").strip()
        if not col_name or is_secret_header(col_name):
            continue
        active_mapping[target_field] = col_name

    by_tenant: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    for comp in existing_companies:
        cid = str(comp.get("company_id") or "")
        tid = str(comp.get("tenant_id") or "").strip().lower()
        name_key = str(comp.get("display_name") or comp.get("name") or "").strip().casefold()
        if tid and cid:
            by_tenant[tid] = comp
        if name_key and cid:
            by_name[name_key] = comp

    seen_names: set[str] = set()
    seen_tenants: set[str] = set()

    to_create: list[PlannedCompanyCreate] = []
    to_update: list[PlannedCompanyUpdate] = []
    skipped_rows: list[PlannedSkippedRow] = []

    def _cell(row: dict[str, str], field_name: str) -> str:
        col = active_mapping.get(field_name)
        if not col or is_secret_header(col):
            return ""
        return (row.get(col) or "").strip()

    for idx, row in enumerate(parsed.rows, start=1):
        raw_name = _cell(row, "name")
        clean_name = _sanitized_single_line(raw_name, 128)
        raw_domain = _cell(row, "primary_domain")
        raw_onms = _cell(row, "onmicrosoft_domain")
        raw_tenant = _cell(row, "tenant_id")

        if not clean_name:
            skipped_rows.append(
                PlannedSkippedRow(
                    row_number=idx,
                    display_name="",
                    primary_domain=raw_domain,
                    tenant_id=raw_tenant,
                    reason="Missing company name",
                )
            )
            continue

        clean_tenant, tenant_err = normalize_tenant_id(raw_tenant)
        if tenant_err:
            skipped_rows.append(
                PlannedSkippedRow(
                    row_number=idx,
                    display_name=clean_name,
                    primary_domain=raw_domain,
                    tenant_id=raw_tenant,
                    reason=tenant_err,
                )
            )
            continue

        clean_domain, dom_err = normalize_domain(raw_domain)
        if dom_err:
            skipped_rows.append(
                PlannedSkippedRow(
                    row_number=idx,
                    display_name=clean_name,
                    primary_domain=raw_domain,
                    tenant_id=clean_tenant,
                    reason=dom_err,
                )
            )
            continue

        clean_onms, onms_err = normalize_domain(raw_onms)
        if onms_err:
            skipped_rows.append(
                PlannedSkippedRow(
                    row_number=idx,
                    display_name=clean_name,
                    primary_domain=clean_domain,
                    tenant_id=clean_tenant,
                    reason=f".onmicrosoft.com: {onms_err}",
                )
            )
            continue

        name_key = clean_name.casefold()
        tenant_key = clean_tenant.lower()
        if name_key in seen_names or (tenant_key and tenant_key in seen_tenants):
            skipped_rows.append(
                PlannedSkippedRow(
                    row_number=idx,
                    display_name=clean_name,
                    primary_domain=clean_domain,
                    tenant_id=clean_tenant,
                    reason="Duplicate row in CSV",
                )
            )
            continue

        seen_names.add(name_key)
        if tenant_key:
            seen_tenants.add(tenant_key)

        matched: Optional[dict[str, Any]] = None
        if tenant_key and tenant_key in by_tenant:
            matched = by_tenant[tenant_key]
        elif name_key in by_name:
            matched = by_name[name_key]

        if matched is not None:
            if policy == "skip_existing":
                skipped_rows.append(
                    PlannedSkippedRow(
                        row_number=idx,
                        display_name=str(matched.get("display_name") or clean_name),
                        primary_domain=clean_domain or str(matched.get("primary_domain") or ""),
                        tenant_id=clean_tenant or str(matched.get("tenant_id") or ""),
                        reason="Already exists (skipped by policy)",
                    )
                )
                continue

            # Ensure supplied tenant_id doesn't belong to a different existing company
            if tenant_key and tenant_key in by_tenant and by_tenant[tenant_key]["company_id"] != matched["company_id"]:
                other = by_tenant[tenant_key]
                skipped_rows.append(
                    PlannedSkippedRow(
                        row_number=idx,
                        display_name=clean_name,
                        primary_domain=clean_domain,
                        tenant_id=clean_tenant,
                        reason=f"Tenant ID conflict with '{other.get('display_name', '')}'",
                    )
                )
                continue

            field_updates: dict[str, Any] = {}
            metadata_updates: dict[str, str] = {}
            updated_names: list[str] = []

            candidate_core: dict[str, Any] = {
                "shortcode": _sanitized_single_line(_cell(row, "shortcode"), 64),
                "language": normalize_language(_cell(row, "language")),
                "primary_domain": clean_domain,
                "onmicrosoft_domain": clean_onms,
                "tenant_id": clean_tenant,
                "identity_mode": _sanitized_single_line(_cell(row, "identity_mode"), 64),
                "contact_name": _sanitized_single_line(_cell(row, "contact_name"), 128),
                "contact_email": _sanitized_single_line(_cell(row, "contact_email"), 254),
                "contact_phone": _sanitized_single_line(_cell(row, "contact_phone"), 64),
                "notes": _sanitized_multiline(_cell(row, "notes"), 1024),
            }
            for fkey, new_val in candidate_core.items():
                if not new_val:
                    continue
                if not _existing_field_value(matched, fkey):
                    field_updates[fkey] = new_val
                    updated_names.append(fkey)

            vip_parsed = parse_bool_flag(_cell(row, "is_vip"))
            if vip_parsed is True and not bool(matched.get("is_vip", False)):
                field_updates["is_vip"] = True
                updated_names.append("is_vip")

            for mkey in METADATA_ONLY_FIELDS:
                raw_mval = _cell(row, mkey)
                if not raw_mval:
                    continue
                clean_mval = (
                    _sanitized_multiline(raw_mval, 1024)
                    if mkey in ("defender_ca_notes", "escalation_rules")
                    else _sanitized_single_line(raw_mval, 512)
                )
                if clean_mval and not _existing_field_value(matched, mkey):
                    metadata_updates[mkey] = clean_mval
                    updated_names.append(mkey)

            if not updated_names:
                skipped_rows.append(
                    PlannedSkippedRow(
                        row_number=idx,
                        display_name=str(matched.get("display_name") or clean_name),
                        primary_domain=str(matched.get("primary_domain") or clean_domain),
                        tenant_id=str(matched.get("tenant_id") or clean_tenant),
                        reason="No missing fields to update",
                    )
                )
                continue

            to_update.append(
                PlannedCompanyUpdate(
                    row_number=idx,
                    company_id=str(matched["company_id"]),
                    display_name=str(matched.get("display_name") or clean_name),
                    primary_domain=field_updates.get("primary_domain") or str(matched.get("primary_domain") or ""),
                    tenant_id=field_updates.get("tenant_id") or str(matched.get("tenant_id") or ""),
                    field_updates=field_updates,
                    metadata_updates=metadata_updates,
                    updated_field_names=tuple(updated_names),
                )
            )
            continue

        # New company creation
        metadata: dict[str, str] = {}
        for mkey in METADATA_ONLY_FIELDS:
            raw_mval = _cell(row, mkey)
            if not raw_mval:
                continue
            clean_mval = (
                _sanitized_multiline(raw_mval, 1024)
                if mkey in ("defender_ca_notes", "escalation_rules")
                else _sanitized_single_line(raw_mval, 512)
            )
            if clean_mval:
                metadata[mkey] = clean_mval

        lang_val = normalize_language(_cell(row, "language")) or "FR-CA"
        vip_val = bool(parse_bool_flag(_cell(row, "is_vip")))
        to_create.append(
            PlannedCompanyCreate(
                row_number=idx,
                display_name=clean_name,
                shortcode=_sanitized_single_line(_cell(row, "shortcode"), 64),
                language=lang_val,
                primary_domain=clean_domain,
                onmicrosoft_domain=clean_onms,
                tenant_id=clean_tenant,
                identity_mode=_sanitized_single_line(_cell(row, "identity_mode"), 64),
                contact_name=_sanitized_single_line(_cell(row, "contact_name"), 128),
                contact_email=_sanitized_single_line(_cell(row, "contact_email"), 254),
                contact_phone=_sanitized_single_line(_cell(row, "contact_phone"), 64),
                notes=_sanitized_multiline(_cell(row, "notes"), 1024),
                is_vip=vip_val,
                metadata=metadata,
            )
        )

    return CsvImportPlan(
        to_create=tuple(to_create),
        to_update=tuple(to_update),
        skipped_rows=tuple(skipped_rows),
        blocked_secret_columns=parsed.blocked_secret_columns,
        detected_headers=parsed.headers,
        suggested_mapping=active_mapping,
        policy=policy,
        encoding=parsed.encoding,
        delimiter=parsed.delimiter,
        detected_preset=parsed.detected_preset,
    )


def _extract_metadata_dict(company: dict[str, Any]) -> dict[str, Any]:
    meta = company.get("metadata")
    if isinstance(meta, dict):
        return meta
    raw_json = company.get("metadata_json")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {}


def export_companies_to_csv(companies: list[dict[str, Any]], destination: Path | str) -> int:
    """Export non-secret company profiles to a UTF-8 BOM CSV file compatible with Excel & T-Notes."""
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    export_cols = [col for col in CANONICAL_EXPORT_COLUMNS if not is_secret_header(col)]

    with dest.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=export_cols, extrasaction="ignore")
        writer.writeheader()
        written = 0
        for comp in companies:
            meta = _extract_metadata_dict(comp)
            row: dict[str, str] = {}
            for col in export_cols:
                if col == "name":
                    row[col] = str(comp.get("display_name") or comp.get("name") or "").strip()
                elif col == "is_vip":
                    row[col] = "true" if bool(comp.get("is_vip", False)) else "false"
                elif col in METADATA_ONLY_FIELDS:
                    row[col] = str(meta.get(col) or "").strip()
                elif col in ("contact_name", "contact_email", "contact_phone"):
                    row[col] = str(comp.get(col) or meta.get(col) or "").strip()
                else:
                    row[col] = str(comp.get(col) or "").strip()
            writer.writerow(row)
            written += 1
    return written
