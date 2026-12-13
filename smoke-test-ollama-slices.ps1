<#
.SYNOPSIS
    Automated Pre-Flight, Live DB Integrity, and Ollama VRAM Smoke-Test for T-Notes.
.DESCRIPTION
    1. Snapshots the SHA-256 hash of %APPDATA%\T-Notes\techpad.db (read-only).
    2. Runs native Qt pytest (clearing QT_QPA_PLATFORM safely and restoring it in finally)
       and the M365 read-only contract audit (validate_contract.py).
    3. Probes local Ollama (/api/tags), optionally warms up qwen3.5:4b (16K GPU, think=false)
       and qwen3-embedding:0.6b (CPU num_gpu=0), and asserts VRAM/context rules via /api/ps.
    4. Optionally pauses (-WaitForManualChecks) while you test Main + Detached windows, then
       re-verifies VRAM stability and confirms techpad.db SHA-256 is unchanged.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = "",
    [string]$OllamaUrl = "http://127.0.0.1:11434",
    [string]$ChatModel = "qwen3.5:4b",
    [string]$EmbedModel = "qwen3-embedding:0.6b",
    [int]$ExpectedNumCtx = 16384,
    [switch]$SkipPytest,
    [switch]$SkipWarmup,
    [switch]$WaitForManualChecks
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    if (-not [string]::IsNullOrWhiteSpace($PSScriptRoot)) {
        $RepoRoot = $PSScriptRoot
    }
    else {
        $RepoRoot = (Get-Location).Path
    }
}

$script:Results = New-Object System.Collections.Generic.List[object]
$script:HasFailure = $false

function Add-CheckResult {
    param(
        [string]$Check,
        [ValidateSet("PASS", "FAIL", "WARN", "SKIP")]
        [string]$Status,
        [string]$Detail
    )
    if ($Status -eq "FAIL") {
        $script:HasFailure = $true
    }
    $script:Results.Add([pscustomobject]@{
            Check  = $Check
            Status = $Status
            Detail = $Detail
        })

    $color = switch ($Status) {
        "PASS" { "Green" }
        "FAIL" { "Red" }
        "WARN" { "Yellow" }
        default { "DarkGray" }
    }
    Write-Host ("[{0}] {1}: {2}" -f $Status, $Check, $Detail) -ForegroundColor $color
}

function Get-FileSha256Safe {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return $null
    }
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash
}

function Test-OllamaVramState {
    param(
        [string]$BaseUrl,
        [string]$ExpectedChat,
        [string]$ExpectedEmbed,
        [int]$NumCtx
    )

    try {
        $ps = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/ps" -TimeoutSec 5 -ErrorAction Stop
    }
    catch {
        Add-CheckResult "Ollama /api/ps" "FAIL" "Could not query /api/ps: $($_.Exception.Message)"
        return
    }

    $running = @()
    if ($null -ne $ps -and $null -ne $ps.models) {
        $running = @($ps.models)
    }

    if ($running.Count -eq 0) {
        Add-CheckResult "Ollama VRAM State" "WARN" "No models currently loaded in memory (run without -SkipWarmup or trigger an AI action first)."
        return
    }

    $chatEntry = $running | Where-Object { $_.name -eq $ExpectedChat } | Select-Object -First 1
    if ($null -eq $chatEntry) {
        Add-CheckResult "Chat Model GPU Residency" "FAIL" "'$ExpectedChat' is not loaded in /api/ps (possible eviction)."
    }
    else {
        $vramBytes = [int64]$chatEntry.size_vram
        $totalBytes = [int64]$chatEntry.size
        $ctxProp = $chatEntry.PSObject.Properties["context_length"]
        $actualCtx = if ($null -ne $ctxProp) { [int]$ctxProp.Value } else { -1 }

        if ($vramBytes -le 0) {
            Add-CheckResult "Chat Model GPU Residency" "FAIL" "'$ExpectedChat' has size_vram=0 (running on CPU instead of GPU)."
        }
        elseif ($actualCtx -gt 0 -and $actualCtx -ne $NumCtx) {
            Add-CheckResult "Chat Model Context Size" "FAIL" "'$ExpectedChat' loaded with context_length=$actualCtx (expected $NumCtx; check for mismatched num_ctx)."
        }
        else {
            $gpuPct = if ($totalBytes -gt 0) { [math]::Round(($vramBytes / $totalBytes) * 100, 1) } else { 100 }
            $ctxText = if ($actualCtx -gt 0) { "ctx=$actualCtx" } else { "ctx=n/a" }
            Add-CheckResult "Chat Model GPU Residency" "PASS" "'$ExpectedChat' on GPU ($gpuPct% VRAM, $ctxText)."
        }
    }

    $embedEntry = $running | Where-Object { $_.name -eq $ExpectedEmbed } | Select-Object -First 1
    if ($null -ne $embedEntry) {
        $embedVram = [int64]$embedEntry.size_vram
        if ($embedVram -eq 0) {
            Add-CheckResult "Embedding Model CPU Pin" "PASS" "'$ExpectedEmbed' pinned to CPU (size_vram=0, zero GPU eviction)."
        }
        else {
            Add-CheckResult "Embedding Model CPU Pin" "FAIL" "'$ExpectedEmbed' using GPU VRAM (size_vram=$embedVram). Ensure options.num_gpu=0."
        }
    }
    else {
        Add-CheckResult "Embedding Model CPU Pin" "WARN" "'$ExpectedEmbed' not currently loaded in /api/ps."
    }

    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        Write-Host "`n--- ollama ps ---" -ForegroundColor Cyan
        & ollama ps
        Write-Host "-----------------" -ForegroundColor Cyan
    }
}

$originalQtPlatform = $env:QT_QPA_PLATFORM
$pushedLocation = $false
$liveDbPath = Join-Path $env:APPDATA "T-Notes\techpad.db"
$beforeDbHash = $null
$normalizedUrl = $OllamaUrl.Trim().TrimEnd("/")

try {
    if (-not (Test-Path -LiteralPath $RepoRoot)) {
        throw "RepoRoot not found: $RepoRoot"
    }

    Push-Location -LiteralPath $RepoRoot -ErrorAction Stop
    $pushedLocation = $true

    # Locate Python (.venv preferred)
    $venvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $venvPython) {
        $pythonExe = $venvPython
    }
    else {
        $cmdPy = Get-Command python -ErrorAction Stop
        $pythonExe = $cmdPy.Source
    }
    Add-CheckResult "Python Runtime" "PASS" $pythonExe

    # 1. Snapshot live production DB hash (read-only)
    $beforeDbHash = Get-FileSha256Safe -Path $liveDbPath
    if ($null -eq $beforeDbHash) {
        Add-CheckResult "Live DB Snapshot" "WARN" "No existing DB found at $liveDbPath"
    }
    else {
        Add-CheckResult "Live DB Snapshot" "PASS" "SHA-256 before: $beforeDbHash"
    }

    # 2. Optional Argos offline fallback check
    try {
        & $pythonExe -c "import argostranslate.package" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Add-CheckResult "Argos Offline Pack Lib" "PASS" "argostranslate importable in active Python env"
        }
        else {
            Add-CheckResult "Argos Offline Pack Lib" "WARN" "argostranslate not installed (Ollama FR->EN still works; install via pip for offline fallback)"
        }
    }
    catch {
        Add-CheckResult "Argos Offline Pack Lib" "WARN" "Could not verify argostranslate: $($_.Exception.Message)"
    }

    # 3. Native Qt Pytest suite
    if ($SkipPytest) {
        Add-CheckResult "Native Pytest Suite" "SKIP" "Skipped via -SkipPytest"
    }
    else {
        Write-Host "`nRunning native pytest (keep mouse/keyboard idle)..." -ForegroundColor Cyan
        Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
        & $pythonExe -m pytest -q --ignore=tests/test_translation_service.py
        if ($LASTEXITCODE -eq 0) {
            Add-CheckResult "Native Pytest Suite" "PASS" "pytest exited 0"
        }
        else {
            Add-CheckResult "Native Pytest Suite" "FAIL" "pytest exited with code $LASTEXITCODE"
        }
    }

    # 4. M365 25/25 Read-Only Contract Audit
    $validatorPath = Join-Path $RepoRoot "docs\contracts\m365\validation\validate_contract.py"
    if (Test-Path -LiteralPath $validatorPath) {
        & $pythonExe -B $validatorPath
        if ($LASTEXITCODE -eq 0) {
            Add-CheckResult "M365 Contract Audit" "PASS" "validate_contract.py exited 0"
        }
        else {
            Add-CheckResult "M365 Contract Audit" "FAIL" "validate_contract.py exited with code $LASTEXITCODE"
        }
    }
    else {
        Add-CheckResult "M365 Contract Audit" "WARN" "Validator not found at $validatorPath"
    }

    # 5. Ollama /api/tags Reachability & Installed Models
    $ollamaOnline = $false
    try {
        $tags = Invoke-RestMethod -Method Get -Uri "$normalizedUrl/api/tags" -TimeoutSec 3 -ErrorAction Stop
        $installed = @()
        if ($null -ne $tags -and $null -ne $tags.models) {
            $installed = @($tags.models | ForEach-Object { $_.name })
        }
        $hasChat = $installed -contains $ChatModel
        $hasEmbed = $installed -contains $EmbedModel

        if ($hasChat -and $hasEmbed) {
            $ollamaOnline = $true
            Add-CheckResult "Ollama /api/tags" "PASS" "Online at $normalizedUrl ($($installed -join ', '))"
        }
        else {
            $missing = @()
            if (-not $hasChat) { $missing += $ChatModel }
            if (-not $hasEmbed) { $missing += $EmbedModel }
            Add-CheckResult "Ollama /api/tags" "FAIL" "Online, but missing required model(s): $($missing -join ', ')"
        }
    }
    catch {
        Add-CheckResult "Ollama /api/tags" "FAIL" "Offline or unreachable at $normalizedUrl ($($_.Exception.Message))"
    }

    # 6. Warm-Up Contract Probe (16K GPU chat + CPU-pinned embed)
    if ($ollamaOnline -and -not $SkipWarmup) {
        try {
            $chatBody = @{
                model    = $ChatModel
                think    = $false
                stream   = $false
                options  = @{ num_ctx = $ExpectedNumCtx; temperature = 0.0 }
                messages = @(
                    @{ role = "system"; content = "Return ONLY the word OK." }
                    @{ role = "user"; content = "Ping" }
                )
            } | ConvertTo-Json -Depth 5

            $chatResp = Invoke-RestMethod -Method Post -Uri "$normalizedUrl/api/chat" `
                -ContentType "application/json" -Body $chatBody -TimeoutSec 45 -ErrorAction Stop
            $reply = if ($null -ne $chatResp.message) { [string]$chatResp.message.content } else { "" }
            Add-CheckResult "Chat Warm-Up ($ChatModel)" "PASS" "Replied '$($reply.Trim())' with num_ctx=$ExpectedNumCtx, think=false"
        }
        catch {
            Add-CheckResult "Chat Warm-Up ($ChatModel)" "FAIL" "Chat probe failed: $($_.Exception.Message)"
        }

        try {
            $embedBody = @{
                model   = $EmbedModel
                input   = "T-Notes VRAM CPU-pin smoke probe"
                options = @{ num_gpu = 0; num_ctx = 2048 }
            } | ConvertTo-Json -Depth 4

            $embedResp = Invoke-RestMethod -Method Post -Uri "$normalizedUrl/api/embed" `
                -ContentType "application/json" -Body $embedBody -TimeoutSec 30 -ErrorAction Stop
            $dims = if ($null -ne $embedResp.embeddings -and $embedResp.embeddings.Count -gt 0) {
                $embedResp.embeddings[0].Count
            }
            else { 0 }

            if ($dims -gt 0) {
                Add-CheckResult "Embed Warm-Up ($EmbedModel)" "PASS" "Returned $dims-dim vector on CPU (num_gpu=0)"
            }
            else {
                Add-CheckResult "Embed Warm-Up ($EmbedModel)" "FAIL" "Embed probe returned empty vector"
            }
        }
        catch {
            Add-CheckResult "Embed Warm-Up ($EmbedModel)" "FAIL" "Embed probe failed: $($_.Exception.Message)"
        }
    }

    # 7. Optional pause for manual Main + Detached window smoke checks
    if ($WaitForManualChecks) {
        Write-Host "`nManual Check Pause: Run your Main + Detached T-Notes slice checks now (against a test ticket/sandbox)." -ForegroundColor Yellow
        [void](Read-Host "Press Enter when finished to re-verify Ollama VRAM and live techpad.db SHA-256")
    }

    # 8. Assert /api/ps VRAM + Context Residency
    if ($ollamaOnline) {
        Test-OllamaVramState -BaseUrl $normalizedUrl -ExpectedChat $ChatModel -ExpectedEmbed $EmbedModel -NumCtx $ExpectedNumCtx
    }

    # 9. Verify Live DB SHA-256 Unchanged
    if ($null -ne $beforeDbHash) {
        $afterDbHash = Get-FileSha256Safe -Path $liveDbPath
        if ($afterDbHash -eq $beforeDbHash) {
            Add-CheckResult "Live DB Integrity" "PASS" "techpad.db SHA-256 unchanged ($afterDbHash)"
        }
        else {
            Add-CheckResult "Live DB Integrity" "FAIL" "techpad.db changed! Before=$beforeDbHash After=$afterDbHash"
        }
    }
}
catch {
    Add-CheckResult "Unhandled Exception" "FAIL" $_.Exception.Message
}
finally {
    if ($null -eq $originalQtPlatform) {
        Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    }
    else {
        $env:QT_QPA_PLATFORM = $originalQtPlatform
    }
    if ($pushedLocation) {
        Pop-Location
    }
}

Write-Host "`n=== T-Notes Ollama Slices Smoke-Test Report ===" -ForegroundColor Cyan
$script:Results | Format-Table -AutoSize

if ($script:HasFailure) {
    exit 1
}
exit 0