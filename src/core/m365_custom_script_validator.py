"""Pure-Python contract validator, slug generator, and diff helpers for custom M365 scripts.

Strictly stdlib-only: zero PySide6, zero sqlite3, zero subprocess or network imports.
Mirrors the safety and Callable ABI v1 rules of ``tnotes.m365 / 0.3.0``.
"""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import hashlib
import re
from typing import Literal, Optional


# Exact 11 official operation categories from assets/m365/categories.json
OFFICIAL_M365_OPERATION_CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("general", "General", "🧭"),
    ("entra-id", "Entra ID", "👤"),
    ("exchange-online", "Exchange Online", "✉"),
    ("licensing", "Licensing", "🔑"),
    ("teams", "Teams", "👥"),
    ("sharepoint", "SharePoint", "🌐"),
    ("onedrive", "OneDrive", "☁"),
    ("intune", "Intune", "💻"),
    ("security", "Security", "🛡"),
    ("reports", "Reports", "📊"),
    ("other", "Other", "🧰"),
)

VALID_CATEGORY_IDS: frozenset[str] = frozenset(cid for cid, _, _ in OFFICIAL_M365_OPERATION_CATEGORIES)
VALID_PROVIDERS: frozenset[str] = frozenset({"graph", "exo"})

PROVIDER_LABELS: dict[str, str] = {
    "graph": "Microsoft Graph",
    "exo": "Exchange Online",
}

VALID_TARGET_TYPES: tuple[tuple[str, str], ...] = (
    ("user", "User / UPN"),
    ("tenant", "Tenant"),
    ("mailbox", "Mailbox"),
    ("group", "Group"),
    ("device", "Device"),
)

_ALLOWED_LOCAL_NEW_HELPERS: frozenset[str] = frozenset(
    {"new-operationreturn", "new-erroritem", "new-warningitem"}
)

_AUTH_CMDLET_RE = re.compile(
    r"\b(?:Connect-MgGraph|Connect-ExchangeOnline|Connect-AzAccount|"
    r"Connect-MicrosoftTeams|Connect-SPOService|Connect-PnPOnline|"
    r"Disconnect-MgGraph|Disconnect-ExchangeOnline|Disconnect-AzAccount)\b",
    re.IGNORECASE,
)

_PROMPT_CMDLET_RE = re.compile(
    r"\b(?:Read-Host|Get-Credential|PromptForCredential|Out-GridView)\b",
    re.IGNORECASE,
)

_EXEC_CMDLET_RE = re.compile(
    r"\b(?:Invoke-Expression|Start-Process|Stop-Process|Invoke-Command|Enter-PSSession)\b",
    re.IGNORECASE,
)

_IEX_CMD_RE = re.compile(r"(?:^|[;|&\(\{])\s*iex\b", re.IGNORECASE)

_EXIT_CMD_RE = re.compile(r"(?:^|[;|&])\s*exit\b", re.IGNORECASE)

_MUTATING_CMDLET_RE = re.compile(
    r"\b(Set|New|Remove|Disable|Enable|Revoke|Reset|Update|Clear|Add)-([A-Za-z][A-Za-z0-9]*)\b",
    re.IGNORECASE,
)

_MUTATING_HTTP_RE = re.compile(
    r"\b(?:Invoke-WebRequest|Invoke-RestMethod|Invoke-MgGraphRequest)\b[^;\r\n]*?"
    r"-Method\s+['\"]?(POST|PUT|PATCH|DELETE)\b",
    re.IGNORECASE,
)

_LOCAL_FUNC_DEF_RE = re.compile(
    r"(?im)^\s*function\s+([A-Za-z][A-Za-z0-9_-]*)\b"
)

_REQUIRED_ENVELOPE_KEYS: tuple[str, ...] = (
    "status",
    "operation_outcome",
    "data",
    "warnings",
    "errors",
)


@dataclass(frozen=True)
class ContractValidationIssue:
    severity: Literal["error", "warning"]
    code: str
    message: str
    line_number: Optional[int] = None


@dataclass(frozen=True)
class ContractValidationResult:
    is_valid: bool
    issues: list[ContractValidationIssue]
    sha256: str


@dataclass(frozen=True)
class CustomM365ScriptMeta:
    script_id: str
    display_name: str
    category_id: str
    provider: Literal["graph", "exo"]
    target_type: str
    description: str
    file_path: str
    sha256: str
    created_at: str
    updated_at: str


def _strip_ps_comments_and_strings(text: str) -> tuple[str, str]:
    """Strip PowerShell ``#`` and ``<# ... #>`` comments while preserving line numbers.

    Returns ``(code_no_comments, code_no_comments_or_strings)`` where both strings
    contain the exact same number of newline characters as ``text``.
    """
    no_comments: list[str] = []
    no_strings: list[str] = []
    n = len(text)
    i = 0

    in_block_comment = False
    in_line_comment = False
    in_single = False
    in_double = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_block_comment:
            if ch == "#" and nxt == ">":
                no_comments.append("  ")
                no_strings.append("  ")
                i += 2
                in_block_comment = False
                continue
            if ch == "\n":
                no_comments.append("\n")
                no_strings.append("\n")
            else:
                no_comments.append(" ")
                no_strings.append(" ")
            i += 1
            continue

        if in_line_comment:
            if ch == "\n":
                no_comments.append("\n")
                no_strings.append("\n")
                in_line_comment = False
            else:
                no_comments.append(" ")
                no_strings.append(" ")
            i += 1
            continue

        if in_single:
            no_comments.append(ch)
            if ch == "'" and nxt == "'":
                no_comments.append(nxt)
                no_strings.append("  ")
                i += 2
                continue
            if ch == "'":
                no_strings.append("'")
                in_single = False
            elif ch == "\n":
                no_strings.append("\n")
            else:
                no_strings.append(" ")
            i += 1
            continue

        if in_double:
            no_comments.append(ch)
            if ch == "`" and nxt:
                no_comments.append(nxt)
                no_strings.append("\n" if nxt == "\n" else "  ")
                i += 2
                continue
            if ch == '"':
                no_strings.append('"')
                in_double = False
            elif ch == "\n":
                no_strings.append("\n")
            else:
                no_strings.append(" ")
            i += 1
            continue

        # Normal code state
        if ch == "<" and nxt == "#":
            no_comments.append("  ")
            no_strings.append("  ")
            i += 2
            in_block_comment = True
            continue
        if ch == "#":
            no_comments.append(" ")
            no_strings.append(" ")
            i += 1
            in_line_comment = True
            continue
        if ch == "'":
            no_comments.append(ch)
            no_strings.append(ch)
            i += 1
            in_single = True
            continue
        if ch == '"':
            no_comments.append(ch)
            no_strings.append(ch)
            i += 1
            in_double = True
            continue

        no_comments.append(ch)
        no_strings.append(ch)
        i += 1

    return "".join(no_comments), "".join(no_strings)


def _extract_param_block(code_no_comments: str) -> Optional[str]:
    """Return the top-level ``param(...)`` block body, or None if missing."""
    match = re.search(r"\bparam\s*\(", code_no_comments, re.IGNORECASE)
    if match is None:
        return None
    start = match.end()
    depth = 1
    i = start
    n = len(code_no_comments)
    while i < n and depth > 0:
        ch = code_no_comments[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        i += 1
    if depth != 0:
        return None
    return code_no_comments[start : i - 1]


def normalize_script_content(script_content: str) -> str:
    """Normalize line endings to LF for deterministic hashing and storage."""
    return script_content.replace("\r\n", "\n").replace("\r", "\n")


def compute_script_sha256(script_content: str) -> str:
    """Compute lowercase SHA-256 hex digest of UTF-8 normalized script content."""
    normalized = normalize_script_content(script_content)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def validate_custom_m365_ps1(
    script_content: str,
    *,
    provider: Literal["graph", "exo"],
) -> ContractValidationResult:
    """Validate a custom M365 PowerShell 7 script against T-Notes' read-only contract."""
    issues: list[ContractValidationIssue] = []

    if not isinstance(script_content, str):
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="INVALID_ENCODING",
                message="Script content must be valid UTF-8 text.",
            )
        )
        return ContractValidationResult(is_valid=False, issues=issues, sha256="")

    if script_content.startswith("\ufeff"):
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="UTF8_BOM_FORBIDDEN",
                message="UTF-8 BOM is forbidden by tnotes.m365 / 0.3.0; save as UTF-8 without BOM.",
                line_number=1,
            )
        )

    try:
        normalized = normalize_script_content(script_content)
        encoded = normalized.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="INVALID_ENCODING",
                message="Script contains invalid UTF-8 surrogate characters.",
            )
        )
        return ContractValidationResult(is_valid=False, issues=issues, sha256="")

    if "\x00" in normalized:
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="INVALID_ENCODING",
                message="Script contains forbidden NUL bytes.",
            )
        )

    sha256 = hashlib.sha256(encoded).hexdigest()

    if not normalized.strip():
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="EMPTY_SCRIPT",
                message="Script content cannot be empty.",
            )
        )
        return ContractValidationResult(is_valid=False, issues=issues, sha256=sha256)

    if provider not in VALID_PROVIDERS:
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="INVALID_PROVIDER",
                message=f"Unsupported provider '{provider}'. Expected 'graph' or 'exo'.",
            )
        )

    code_no_comments, code_no_strings = _strip_ps_comments_and_strings(normalized)

    local_funcs = {m.group(1).casefold() for m in _LOCAL_FUNC_DEF_RE.finditer(code_no_comments)}
    allowed_new_helpers = local_funcs & _ALLOWED_LOCAL_NEW_HELPERS

    # Line-by-line forbidden command scan (comments and string literals ignored)
    for line_idx, line in enumerate(code_no_strings.splitlines(), start=1):
        if not line.strip():
            continue

        for match in _AUTH_CMDLET_RE.finditer(line):
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_AUTH_CMDLET",
                    message=f"Host-owned auth cmdlet '{match.group(0)}' is forbidden inside scripts.",
                    line_number=line_idx,
                )
            )

        for match in _PROMPT_CMDLET_RE.finditer(line):
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_INTERACTIVE_PROMPT",
                    message=f"Interactive prompt cmdlet '{match.group(0)}' is forbidden in isolated worker scripts.",
                    line_number=line_idx,
                )
            )

        for match in _EXEC_CMDLET_RE.finditer(line):
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_EXECUTION_CMDLET",
                    message=f"Forbidden execution/process cmdlet '{match.group(0)}' detected.",
                    line_number=line_idx,
                )
            )

        if _IEX_CMD_RE.search(line):
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_EXECUTION_CMDLET",
                    message="Alias 'iex' (Invoke-Expression) is forbidden.",
                    line_number=line_idx,
                )
            )

        if _EXIT_CMD_RE.search(line):
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_EXIT",
                    message="Direct 'exit' calls are forbidden; return an operation_return object instead.",
                    line_number=line_idx,
                )
            )

        for match in _MUTATING_CMDLET_RE.finditer(line):
            full_name = match.group(0)
            lowered = full_name.casefold()
            if lowered == "set-strictmode":
                continue
            if lowered in allowed_new_helpers:
                continue
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_MUTATING_CMDLET",
                    message=f"Mutating or disallowed cmdlet '{full_name}' violates read_only contract.",
                    line_number=line_idx,
                )
            )

    # Scan comments-stripped (strings kept so -Method "POST" is caught) for mutating HTTP/Graph calls
    for line_idx, line in enumerate(code_no_comments.splitlines(), start=1):
        match = _MUTATING_HTTP_RE.search(line)
        if match:
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="FORBIDDEN_MUTATING_HTTP",
                    message=f"Mutating HTTP method '{match.group(1).upper()}' violates read_only contract.",
                    line_number=line_idx,
                )
            )

    # Structural ABI v1 checks
    param_body = _extract_param_block(code_no_comments)
    if param_body is None:
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="MISSING_PARAM_BLOCK",
                message="Script must declare a top-level param(...) block matching Callable ABI v1.",
            )
        )
    else:
        missing_params = [
            p for p in ("$Context", "$Parameters", "$CancellationToken")
            if not re.search(rf"\{p}\b", param_body, re.IGNORECASE)
        ]
        if missing_params:
            issues.append(
                ContractValidationIssue(
                    severity="error",
                    code="MISSING_ABI_PARAMS",
                    message=(
                        "param(...) block is missing required Callable ABI v1 parameter(s): "
                        + ", ".join(missing_params)
                    ),
                )
            )

    has_pscustomobject = bool(re.search(r"\[\s*pscustomobject\s*\]", code_no_comments, re.IGNORECASE))
    missing_keys = [
        key for key in _REQUIRED_ENVELOPE_KEYS
        if not re.search(rf"\b{re.escape(key)}\b", code_no_comments, re.IGNORECASE)
    ]
    if not has_pscustomobject or missing_keys:
        detail_parts: list[str] = []
        if not has_pscustomobject:
            detail_parts.append("missing [pscustomobject] return")
        if missing_keys:
            detail_parts.append("missing field(s): " + ", ".join(missing_keys))
        issues.append(
            ContractValidationIssue(
                severity="error",
                code="MISSING_CONTRACT_OUTPUT",
                message=(
                    "Script must emit a 5-field operation_return [pscustomobject] "
                    f"({'; '.join(detail_parts)})."
                ),
            )
        )

    # Non-blocking best-practice warnings
    if not re.search(r"\$ErrorActionPreference\s*=\s*['\"]Stop['\"]", code_no_comments, re.IGNORECASE):
        issues.append(
            ContractValidationIssue(
                severity="warning",
                code="MISSING_ERROR_ACTION_PREFERENCE",
                message="Recommended: set $ErrorActionPreference = 'Stop' at top of script.",
            )
        )

    if not (
        re.search(r"\btry\s*\{", code_no_comments, re.IGNORECASE)
        and re.search(r"\bcatch\b", code_no_comments, re.IGNORECASE)
    ):
        issues.append(
            ContractValidationIssue(
                severity="warning",
                code="MISSING_TRY_CATCH",
                message="Recommended: wrap provider calls in try/catch to emit structured errors.",
            )
        )

    if re.search(r"\bConvertTo-Json\b", code_no_strings, re.IGNORECASE):
        issues.append(
            ContractValidationIssue(
                severity="warning",
                code="DIRECT_JSON_SERIALIZATION",
                message="Host adapter owns JSON serialization; return a typed [pscustomobject] instead of calling ConvertTo-Json.",
            )
        )

    is_valid = not any(issue.severity == "error" for issue in issues)
    return ContractValidationResult(is_valid=is_valid, issues=issues, sha256=sha256)


def slugify_script_id(name: str, existing_ids: set[str]) -> str:
    """Produce a safe, lowercase ASCII ``[a-z0-9_]`` script ID that does not collide."""
    raw = (name or "").strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    if not raw:
        raw = "custom_script"
    if raw[0].isdigit():
        raw = f"s_{raw}"
    base = raw[:48].rstrip("_") or "custom_script"

    existing_folded = {eid.casefold() for eid in existing_ids}
    if base.casefold() not in existing_folded:
        return base

    suffix = 2
    while True:
        tail = f"_{suffix}"
        candidate = f"{base[: 48 - len(tail)].rstrip('_')}{tail}"
        if candidate.casefold() not in existing_folded:
            return candidate
        suffix += 1


def compute_skill_unified_diff(
    old_text: str,
    new_text: str,
    old_label: str,
    new_label: str,
) -> str:
    """Return a pure unified diff between two skill markdown versions."""
    old_lines = normalize_script_content(old_text).splitlines(keepends=True)
    new_lines = normalize_script_content(new_text).splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=old_label,
            tofile=new_label,
            lineterm="\n",
        )
    )
    if not diff_lines:
        return "(No differences)"
    return "".join(diff_lines)
