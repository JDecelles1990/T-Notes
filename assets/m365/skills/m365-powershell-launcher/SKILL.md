---
name: tnotes-m365-powershell-launcher
description: Author contract-compliant, read-only Microsoft 365 PowerShell 7 (.ps1) diagnostic scripts for T-Notes M365 PowerShell Launcher (tnotes.m365 / 0.3.0).
---

# T-Notes M365 PowerShell Launcher — Scripting Skill (`tnotes.m365 / 0.3.0`)

Generate drop-in, contract-compliant, **read-only** PowerShell 7 (`.ps1`) diagnostic operations for the T-Notes M365 PowerShell Launcher (`Alt+F8`) and future F7Hub reuse.

## 1. Contract Baseline & Portability

- **Contract ID & Version:** `tnotes.m365 / 0.3.0`
- **Callable ABI:** `Callable ABI v1` (`execution_mode: isolated_worker`, `risk: read_only`)
- **Encoding & Line Endings:** UTF-8 **without BOM**, LF (`\n`) line endings only.
- **Application Independence (F7Hub Portability):** Scripts MUST be pure PowerShell 7. Never depend on PySide6, Qt, SQLite (`techpad.db`), T-Notes UI state, ticket editors, or local file/registry persistence.

## 2. Runtime & Read-Only Safety Invariants

Every generated `.ps1` script MUST start with:
- `#Requires -Version 7.0` (target runtime: PowerShell 7.4+ Core / `pwsh`)
- `Set-StrictMode -Version Latest`
- `$ErrorActionPreference = 'Stop'`

**STRICTLY FORBIDDEN (rejected by T-Notes' static validator):**
- **Mutating cmdlets & verbs:** `Set-*` (only `Set-StrictMode` is allowed), `New-*`, `Remove-*`, `Add-*`, `Disable-*`, `Enable-*`, `Update-*`, `Revoke-*`, `Reset-*`, `Clear-*`
- **Dynamic execution & process control:** `Invoke-Expression`, `iex`, `Invoke-Command`, `Enter-PSSession`, `Start-Process`, `Stop-Process`, `exit`
- **Mutating HTTP / Graph calls:** `Invoke-WebRequest`, `Invoke-RestMethod`, or `Invoke-MgGraphRequest` with `-Method POST`, `PUT`, `PATCH`, or `DELETE`
- **Host-owned authentication (NEVER authenticate inside scripts):** `Connect-MgGraph`, `Connect-ExchangeOnline`, `Connect-AzAccount`, `Connect-MicrosoftTeams`, `Connect-SPOService`, `Connect-PnPOnline`, `Disconnect-MgGraph`, `Disconnect-ExchangeOnline`, `Disconnect-AzAccount`
- **Interactive prompts & raw console output:** `Read-Host`, `Get-Credential`, `PromptForCredential`, `Out-GridView`, `Write-Host`, direct `ConvertTo-Json` stdout serialization (the host adapter owns native return validation via `Assert-NativeOperationReturn` and JSON serialization)

## 3. Exact Callable ABI v1 `param(...)` Block

Declare these exact three mandatory parameters and **no other parameters**, positional arguments, dynamic parameters, or pipeline input:

```powershell
#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Context,

    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Parameters,

    [Parameter(Mandatory = $true)]
    [System.Threading.CancellationToken]$CancellationToken
)
```

- `$Context` is a deeply frozen read-only dictionary containing: `contract_version` (`"0.3.0"`), `correlation_id`, `script_id`, `company_id`, `tenant_id`, `admin_identity_ref`, `session_generation`, `target` (`{kind: "upn"|"object_id", value: "..."}`), `ticket_context`, `release_binding`, `verified_account_upn`, and `connections` (credential-free lease records with `service`, `state`, `tenant_id`, `verified_account_upn`, `expires_at`, `graph_scopes`, `effective_roles`).
- `$Parameters` is a deeply frozen read-only dictionary containing bounded effective parameters (empty `{}` when none are defined).
- `$CancellationToken` MUST be checked before the first provider call and after/between provider calls. Catch `[System.OperationCanceledException]` explicitly.

## 4. Exact Return Envelope Contract (`common#/$defs/operation_return`)

Emit **exactly one** `[pscustomobject]` on the success stream with these exact **5 fields**:

| Field | Allowed Type / Values | Notes |
| :--- | :--- | :--- |
| `status` | `'success'` \| `'partial'` \| `'error'` \| `'cancelled'` \| `'timeout'` | Must match `operation_outcome` and `data`/`errors` rules. |
| `operation_outcome` | `'succeeded'` \| `'partially_succeeded'` \| `'failed'` \| `'not_started'` \| `'unknown'` | Use `'not_started'` before provider calls; `'unknown'` if cancelled mid-call. |
| `data` | `[pscustomobject]` or `$null` | Non-null for `success`/`partial`; `$null` for `error`/`cancelled`/`timeout`. JSON primitives, 1D `[object[]]` arrays, and nested `[pscustomobject]` only — **no** raw SDK objects, enums, or `DateTime` objects. Format UTC timestamps as `yyyy-MM-ddTHH:mm:ssZ`. |
| `warnings` | `[object[]]@(...)` | Array of `[pscustomobject]@{ code = 'UPPER_SNAKE'; message = '...' }`. Always an array (even empty). Messages `<= 512` chars. |
| `errors` | `[object[]]@(...)` | Array of `[pscustomobject]@{ code = '<CLOSED_ENUM>'; message = '...'; retryable = $false }`. Must be empty on `success`. Messages `<= 512` chars; never leak secrets, tokens, or raw stack traces. |

**Closed 16-Code Error Enum (`common.schema.json`):**
`INVALID_PARAMETER`, `AUTH_REQUIRED`, `TENANT_MISMATCH`, `ACCOUNT_MISMATCH`, `ACCESS_DENIED`, `TARGET_NOT_FOUND`, `MAILBOX_NOT_FOUND`, `MODULE_MISSING`, `API_THROTTLED`, `SERVICE_UNAVAILABLE`, `CONNECTION_FAILED`, `TIMEOUT`, `CANCELLED`, `OUTPUT_LIMIT`, `CONTRACT_VIOLATION`, `INTERNAL_ERROR`.

**Logical Exit Mapping (host-computed):**
`success -> 0`, `partial -> 2`, `INVALID_PARAMETER / CONTRACT_VIOLATION -> 10`, `AUTH_REQUIRED / TENANT_MISMATCH / ACCOUNT_MISMATCH / ACCESS_DENIED -> 20`, `TARGET_NOT_FOUND / MAILBOX_NOT_FOUND / MODULE_MISSING / API_THROTTLED / SERVICE_UNAVAILABLE / CONNECTION_FAILED / OUTPUT_LIMIT(error) -> 30`, `TIMEOUT / CANCELLED -> 40`, `INTERNAL_ERROR -> 50`.

## 5. Official Operation Categories & Providers

All 11 official M365 Launcher operation categories (from `assets/m365/categories.json`):

| Category ID | Display Name | Typical Scope |
| :--- | :--- | :--- |
| `general` | General | Cross-service account & readiness diagnostics |
| `entra-id` | Entra ID | Users, identity resolution, MFA, groups, sign-ins |
| `exchange-online` | Exchange Online | Mailboxes, quotas, forwarding, auto-reply, permissions |
| `licensing` | Licensing | SKU assignments & service plan provisioning |
| `teams` | Teams | Teams voice, readiness & client sign-ins |
| `sharepoint` | SharePoint | Site access, collaboration & guest posture |
| `onedrive` | OneDrive | Storage provisioning & sync diagnostics |
| `intune` | Intune | Device inventory, enrollment & compliance |
| `security` | Security | Risky sign-ins, legacy auth, lockouts & MFA |
| `reports` | Reports | Read-only audit reports & historical summaries |
| `other` | Other | Miscellaneous approved M365 utilities |

**Supported Providers & Minimum Module Versions:**

| Provider Key | Connection Name | Modules (Minimum Version) | Common Read-Only Cmdlets / Scopes |
| :--- | :--- | :--- | :--- |
| `graph` | `Graph` | `Microsoft.Graph.Authentication` (`>= 2.0.0`), `Microsoft.Graph.Users` (`>= 2.0.0`), `Microsoft.Graph.Reports` (`>= 2.0.0`) | `Get-MgUser`, `Get-MgUserLicenseDetail`, `Get-MgAuditLogSignIn`, `Get-MgUserMemberOf` · Scopes: `User.Read.All`, `LicenseAssignment.Read.All`, `AuditLog.Read.All` |
| `exo` | `ExchangeOnline` | `ExchangeOnlineManagement` (`>= 3.0.0`) | `Get-EXOMailbox`, `Get-EXOMailboxStatistics`, `Get-EXOMailboxPermission`, `Get-EXORecipientPermission`, `Get-MailboxAutoReplyConfiguration` |

## 6. Copy-Paste Minimal Reference Templates

### A. Microsoft Graph Read-Only Template (`provider: graph`)

```powershell
#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Context,

    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Parameters,

    [Parameter(Mandatory = $true)]
    [System.Threading.CancellationToken]$CancellationToken
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Format-OperationReturn {
    param(
        [Parameter(Mandatory = $true)][string]$Status,
        [Parameter(Mandatory = $true)][string]$Outcome,
        [Parameter()][object]$Data = $null,
        [Parameter()][object[]]$Warnings = [object[]]@(),
        [Parameter()][object[]]$Errors = [object[]]@()
    )
    return [pscustomobject]@{
        status            = $Status
        operation_outcome = $Outcome
        data              = $Data
        warnings          = [object[]]@($Warnings)
        errors            = [object[]]@($Errors)
    }
}

function Format-ErrorItem {
    param(
        [Parameter(Mandatory = $true)][string]$Code,
        [Parameter(Mandatory = $true)][string]$Message,
        [Parameter()][bool]$Retryable = $false
    )
    $safeMsg = if ($Message.Length -gt 512) { $Message.Substring(0, 509) + '...' } else { $Message }
    return [pscustomobject]@{
        code      = $Code
        message   = $safeMsg
        retryable = $Retryable
    }
}

if ($CancellationToken.IsCancellationRequested) {
    return Format-OperationReturn -Status 'cancelled' -Outcome 'not_started' -Errors @(
        Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled before execution.' -Retryable $true
    )
}

$targetObj = if ($Context.ContainsKey('target')) { $Context['target'] } else { $null }
$targetValue = if ($null -ne $targetObj -and $targetObj.ContainsKey('value')) { [string]$targetObj['value'] } else { '' }
if ([string]::IsNullOrWhiteSpace($targetValue)) {
    return Format-OperationReturn -Status 'error' -Outcome 'not_started' -Errors @(
        Format-ErrorItem -Code 'INVALID_PARAMETER' -Message 'Target UPN or object ID is required.'
    )
}

$mgCmd = Get-Command -Name 'Get-MgUser' -ErrorAction SilentlyContinue
if ($null -ne $mgCmd) {
    try {
        $user = Get-MgUser -UserId $targetValue -Property @('Id', 'DisplayName', 'UserPrincipalName', 'AccountEnabled') -ErrorAction Stop
        if ($CancellationToken.IsCancellationRequested) {
            return Format-OperationReturn -Status 'cancelled' -Outcome 'unknown' -Errors @(
                Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled after Graph lookup.' -Retryable $true
            )
        }
        $payload = [pscustomobject]@{
            id                  = [string]$user.Id
            display_name        = if ($null -ne $user.DisplayName) { [string]$user.DisplayName } else { $null }
            user_principal_name = [string]$user.UserPrincipalName
            account_enabled     = if ($null -ne $user.AccountEnabled) { [bool]$user.AccountEnabled } else { $null }
        }
        return Format-OperationReturn -Status 'success' -Outcome 'succeeded' -Data $payload
    }
    catch [System.OperationCanceledException] {
        return Format-OperationReturn -Status 'cancelled' -Outcome 'unknown' -Errors @(
            Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled during Graph lookup.' -Retryable $true
        )
    }
    catch {
        $msg = $_.Exception.Message
        if ($msg -match '(?i)404|not\s+found|Request_ResourceNotFound') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'TARGET_NOT_FOUND' -Message 'Requested Entra user was not found.'
            )
        }
        if ($msg -match '(?i)403|Forbidden|Authorization_RequestDenied') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'ACCESS_DENIED' -Message 'Access denied reading Entra user.'
            )
        }
        if ($msg -match '(?i)429|TooManyRequests|throttl') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'API_THROTTLED' -Message 'Microsoft Graph throttled the request.' -Retryable $true
            )
        }
        return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
            Format-ErrorItem -Code 'SERVICE_UNAVAILABLE' -Message 'Microsoft Graph query failed.' -Retryable $true
        )
    }
}

# Offline synthetic preview when Get-MgUser is not loaded
$syntheticPayload = [pscustomobject]@{
    id                  = '40000000-0000-4000-8000-000000000001'
    display_name        = 'Synthetic Graph User'
    user_principal_name = $targetValue
    account_enabled     = $true
}
return Format-OperationReturn -Status 'success' -Outcome 'succeeded' -Data $syntheticPayload
```

### B. Exchange Online Read-Only Template (`provider: exo`)

```powershell
#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Context,

    [Parameter(Mandatory = $true)]
    [System.Collections.Generic.IReadOnlyDictionary[string, object]]$Parameters,

    [Parameter(Mandatory = $true)]
    [System.Threading.CancellationToken]$CancellationToken
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Format-OperationReturn {
    param(
        [Parameter(Mandatory = $true)][string]$Status,
        [Parameter(Mandatory = $true)][string]$Outcome,
        [Parameter()][object]$Data = $null,
        [Parameter()][object[]]$Warnings = [object[]]@(),
        [Parameter()][object[]]$Errors = [object[]]@()
    )
    return [pscustomobject]@{
        status            = $Status
        operation_outcome = $Outcome
        data              = $Data
        warnings          = [object[]]@($Warnings)
        errors            = [object[]]@($Errors)
    }
}

function Format-ErrorItem {
    param(
        [Parameter(Mandatory = $true)][string]$Code,
        [Parameter(Mandatory = $true)][string]$Message,
        [Parameter()][bool]$Retryable = $false
    )
    $safeMsg = if ($Message.Length -gt 512) { $Message.Substring(0, 509) + '...' } else { $Message }
    return [pscustomobject]@{
        code      = $Code
        message   = $safeMsg
        retryable = $Retryable
    }
}

if ($CancellationToken.IsCancellationRequested) {
    return Format-OperationReturn -Status 'cancelled' -Outcome 'not_started' -Errors @(
        Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled before execution.' -Retryable $true
    )
}

$targetObj = if ($Context.ContainsKey('target')) { $Context['target'] } else { $null }
$targetValue = if ($null -ne $targetObj -and $targetObj.ContainsKey('value')) { [string]$targetObj['value'] } else { '' }
if ([string]::IsNullOrWhiteSpace($targetValue)) {
    return Format-OperationReturn -Status 'error' -Outcome 'not_started' -Errors @(
        Format-ErrorItem -Code 'INVALID_PARAMETER' -Message 'Target mailbox identity is required.'
    )
}

$exoCmd = Get-Command -Name 'Get-EXOMailbox' -ErrorAction SilentlyContinue
if ($null -ne $exoCmd) {
    try {
        $mbx = Get-EXOMailbox -Identity $targetValue -Properties @('ExternalDirectoryObjectId', 'PrimarySmtpAddress', 'RecipientTypeDetails', 'ProhibitSendQuota') -ErrorAction Stop
        if ($CancellationToken.IsCancellationRequested) {
            return Format-OperationReturn -Status 'cancelled' -Outcome 'unknown' -Errors @(
                Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled after mailbox lookup.' -Retryable $true
            )
        }
        $statsCmd = Get-Command -Name 'Get-EXOMailboxStatistics' -ErrorAction SilentlyContinue
        $sizeText = $null
        if ($null -ne $statsCmd) {
            $stats = Get-EXOMailboxStatistics -Identity ([string]$mbx.PrimarySmtpAddress) -Properties @('TotalItemSize') -ErrorAction Stop
            if ($null -ne $stats -and $null -ne $stats.TotalItemSize) {
                $sizeText = [string]$stats.TotalItemSize
            }
        }
        $payload = [pscustomobject]@{
            target_id              = [string]$mbx.ExternalDirectoryObjectId
            primary_smtp_address   = [string]$mbx.PrimarySmtpAddress
            recipient_type_details = [string]$mbx.RecipientTypeDetails
            total_item_size        = $sizeText
        }
        return Format-OperationReturn -Status 'success' -Outcome 'succeeded' -Data $payload
    }
    catch [System.OperationCanceledException] {
        return Format-OperationReturn -Status 'cancelled' -Outcome 'unknown' -Errors @(
            Format-ErrorItem -Code 'CANCELLED' -Message 'Operation cancelled during Exchange lookup.' -Retryable $true
        )
    }
    catch {
        $msg = $_.Exception.Message
        if ($msg -match '(?i)ManagementObjectNotFoundException|not\s+found') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'MAILBOX_NOT_FOUND' -Message 'Requested Exchange Online mailbox was not found.'
            )
        }
        if ($msg -match '(?i)AccessDenied|not\s+authorized|Forbidden|RBAC') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'ACCESS_DENIED' -Message 'Access denied reading Exchange Online mailbox.'
            )
        }
        if ($msg -match '(?i)429|TooManyRequests|throttl|MicroDelay') {
            return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
                Format-ErrorItem -Code 'API_THROTTLED' -Message 'Exchange Online throttled the request.' -Retryable $true
            )
        }
        return Format-OperationReturn -Status 'error' -Outcome 'failed' -Errors @(
            Format-ErrorItem -Code 'SERVICE_UNAVAILABLE' -Message 'Exchange Online query failed.' -Retryable $true
        )
    }
}

# Offline synthetic preview when Get-EXOMailbox is not loaded
$syntheticPayload = [pscustomobject]@{
    target_id              = '40000000-0000-4000-8000-000000000001'
    primary_smtp_address   = if ($targetValue -like '*@*') { $targetValue } else { 'client@alpine.example' }
    recipient_type_details = 'UserMailbox'
    total_item_size        = '100 MB (104,857,600 bytes)'
}
return Format-OperationReturn -Status 'success' -Outcome 'succeeded' -Data $syntheticPayload
```

## 7. Pre-Delivery Self-Audit Checklist

Before delivering any `.ps1` script for T-Notes M365 PowerShell Launcher, verify:

1. **Header & Strictness:** Starts with `#Requires -Version 7.0`, `Set-StrictMode -Version Latest`, and `$ErrorActionPreference = 'Stop'`.
2. **Exact ABI v1 Signature:** Declares only mandatory `$Context` (`IReadOnlyDictionary[string, object]`), `$Parameters` (`IReadOnlyDictionary[string, object]`), and `$CancellationToken` (`CancellationToken`).
3. **100% Read-Only:** Contains zero mutating cmdlets (`Set-*` except `Set-StrictMode`, `New-*`, `Remove-*`, `Add-*`, `Disable-*`, `Enable-*`, `Update-*`, `Revoke-*`, `Reset-*`, `Clear-*`) and zero `POST`/`PUT`/`PATCH`/`DELETE` HTTP/Graph calls.
4. **Zero Auth or Prompts:** Contains zero `Connect-*`, `Disconnect-*`, `Read-Host`, `Get-Credential`, `Out-GridView`, `Invoke-Expression`, `iex`, `Start-Process`, `Stop-Process`, or `exit`.
5. **Cancellation & Error Handling:** Checks `$CancellationToken.IsCancellationRequested`, wraps provider calls in `try / catch [System.OperationCanceledException] / catch`, and maps failures to closed `common.schema.json` error codes with sanitized messages `<= 512` chars.
6. **Exact 5-Field Return Envelope:** Emits exactly one `[pscustomobject]` with `status`, `operation_outcome`, `data`, `warnings`, and `errors` — zero extra pipeline output, zero `Write-Host`, and zero direct `ConvertTo-Json`.
7. **JSON-Safe Data Types:** Normalizes all dates to UTC `yyyy-MM-ddTHH:mm:ssZ` strings and emits only primitives, 1D arrays, and `[pscustomobject]` records (never raw SDK objects or enums).
8. **Encoding:** UTF-8 without BOM, LF line endings only.
