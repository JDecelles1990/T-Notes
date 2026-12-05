<#
.SYNOPSIS
    Pass 5 two-phase (Ollama Offline + Ollama Online) sandbox smoke test for compiled T-Notes.exe.
#>

[CmdletBinding()]
param(
    [ValidateSet("Both", "Offline", "Online")]
    [string]$Mode = "Both",

    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$ExeRelativePath = "dist\T-Notes\T-Notes.exe",
    [string]$OllamaUrl = "http://127.0.0.1:11434",
    [string[]]$RequiredModels = @("qwen3.5:4b", "qwen3-embedding:0.6b"),

    [switch]$CopyLiveDb,
    [switch]$SkipPytest,
    [switch]$SkipContractCheck,
    [switch]$KeepSandbox,
    [switch]$Offscreen
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Write-Step([string]$Message) {
    Write-Host "`n==> $Message" -ForegroundColor Cyan
}

function Write-Pass([string]$Message) {
    Write-Host "  [PASS] $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "  [WARN] $Message" -ForegroundColor Yellow
}

function Write-Fail([string]$Message) {
    Write-Host "  [FAIL] $Message" -ForegroundColor Red
}

function Resolve-PythonExe([string]$Root) {
    $venvPy = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { return $venvPy }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "Python executable not found in .venv or PATH."
}

function Get-FileHashOrNull([string]$Path) {
    if (-not (Test-Path $Path)) { return $null }
    try {
        $shareMode = [System.IO.FileShare]([System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete)
        $stream = [System.IO.File]::Open(
            $Path,
            [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::Read,
            $shareMode
        )
        try {
            return (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash
        } finally {
            $stream.Dispose()
        }
    } catch [System.IO.IOException] {
        Write-Warn "Could not hash '$Path' (exclusively locked by another process)."
        return "LOCKED"
    }
}

function Test-OllamaStatus([string]$BaseUrl) {
    $url = "$($BaseUrl.TrimEnd('/'))/api/tags"
    try {
        $resp = Invoke-RestMethod -Uri $url -Method Get -TimeoutSec 2
        $names = @()
        if ($resp -and $resp.models) {
            $names = @($resp.models | ForEach-Object { $_.name })
        }
        return [pscustomobject]@{ Online = $true; Models = $names }
    } catch {
        return [pscustomobject]@{ Online = $false; Models = @() }
    }
}

function Set-SandboxSetting([string]$PythonExe, [string]$DbPath, [string]$Key, [string]$Value) {
    if (-not (Test-Path $DbPath)) { return }
    $code = @'
import sqlite3, sys
db, key, val = sys.argv[1], sys.argv[2], sys.argv[3]
con = sqlite3.connect(db)
try:
    cur = con.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='app_settings'")
    if cur.fetchone():
        cur.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, val))
        con.commit()
finally:
    con.close()
'@
    & $PythonExe -c $code $DbPath $Key $Value
}

function Backup-SqliteOnline([string]$PythonExe, [string]$SourceDb, [string]$DestDb) {
    $code = @'
import sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
src_con = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=5.0)
dst_con = sqlite3.connect(dst)
try:
    src_con.backup(dst_con)
finally:
    dst_con.close()
    src_con.close()
'@
    & $PythonExe -c $code $SourceDb $DestDb
}

function Invoke-SandboxedExe(
    [string]$ExePath,
    [string]$SandboxAppData,
    [string]$SandboxLocalAppData,
    [string]$ArgosDir,
    [string]$PhaseLabel
) {
    Write-Host "`nLaunching T-Notes.exe for [$PhaseLabel]..." -ForegroundColor Magenta
    Write-Host "  Close T-Notes normally when finished verifying this phase." -ForegroundColor Gray

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ExePath
    $psi.WorkingDirectory = Split-Path -Parent $ExePath
    $psi.UseShellExecute = $false

    foreach ($entry in [System.Environment]::GetEnvironmentVariables().GetEnumerator()) {
        $psi.EnvironmentVariables[$entry.Key] = [string]$entry.Value
    }
    $psi.EnvironmentVariables["APPDATA"] = $SandboxAppData
    $psi.EnvironmentVariables["LOCALAPPDATA"] = $SandboxLocalAppData
    if ($ArgosDir -and (Test-Path $ArgosDir)) {
        $psi.EnvironmentVariables["ARGOS_PACKAGES_DIR"] = $ArgosDir
    }

    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.WaitForExit()
    return $proc.ExitCode
}

# ---------------------------------------------------------------------------
# 1. Pre-Flight Verification
# ---------------------------------------------------------------------------
$pythonExe = Resolve-PythonExe -Root $RepoRoot
$exePath = Join-Path $RepoRoot $ExeRelativePath
$distDir = Split-Path -Parent $exePath
$liveAppData = $env:APPDATA
$liveDbPath = Join-Path $liveAppData "T-Notes\techpad.db"
$liveArgosDir = Join-Path $liveAppData "T-Notes\models\argos"
$liveHashBefore = Get-FileHashOrNull -Path $liveDbPath

Write-Step "Pre-Flight Checks"
if (-not (Test-Path $exePath)) {
    Write-Fail "Compiled executable not found: $exePath (run .\build.ps1 first)."
    exit 1
}
Write-Pass "Found executable: $exePath"

$expectedPatterns = @(
    @{ Name = "taxonomy_seed.json"; Pattern = "taxonomy_seed.json" },
    @{ Name = "ctranslate2 binary"; Pattern = "*ctranslate2*" },
    @{ Name = "sentencepiece binary"; Pattern = "*sentencepiece*" }
)
foreach ($item in $expectedPatterns) {
    $found = Get-ChildItem -Path $distDir -Recurse -Filter $item.Pattern -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) {
        Write-Pass "Bundled asset present: $($item.Name)"
    } else {
        Write-Warn "Bundled asset missing in dist\T-Notes\: $($item.Name)"
    }
}

Push-Location $RepoRoot
try {
    if (-not $SkipContractCheck) {
        Write-Step "Running M365 Contract Audit"
        & $pythonExe -B "docs\contracts\m365\validation\validate_contract.py"
        if ($LASTEXITCODE -ne 0) {
            Write-Fail "M365 contract audit failed (exit $LASTEXITCODE)."
            exit $LASTEXITCODE
        }
        Write-Pass "M365 contract audit passed."
    }

    if (-not $SkipPytest) {
    Write-Step "Running pytest Suite"
    $prevPlatform = $env:QT_QPA_PLATFORM
    if ($Offscreen) { $env:QT_QPA_PLATFORM = "offscreen" } else { Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue }
    try {
        & $pythonExe -m pytest -q
        if ($LASTEXITCODE -ne 0) {
            Write-Fail "pytest failed (exit $LASTEXITCODE)."
            exit $LASTEXITCODE
        }
        Write-Pass "pytest passed."
    } finally {
        if ($null -ne $prevPlatform) { $env:QT_QPA_PLATFORM = $prevPlatform } else { Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue }
    }
}
} finally {
    Pop-Location
}

# ---------------------------------------------------------------------------
# 2. Prepare Isolated Sandbox
# ---------------------------------------------------------------------------
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$sandboxRoot = Join-Path $env:TEMP "T-Notes-Pass5-Sandbox-$stamp"
$sandboxAppData = Join-Path $sandboxRoot "AppData\Roaming"
$sandboxLocalAppData = Join-Path $sandboxRoot "AppData\Local"
$sandboxDataDir = Join-Path $sandboxAppData "T-Notes"
$sandboxDbPath = Join-Path $sandboxDataDir "techpad.db"

New-Item -ItemType Directory -Path $sandboxDataDir -Force | Out-Null
New-Item -ItemType Directory -Path $sandboxLocalAppData -Force | Out-Null

Write-Step "Sandbox Isolation"
Write-Pass "Sandbox root: $sandboxRoot"

if ($CopyLiveDb) {
    if (Test-Path $liveDbPath) {
        Backup-SqliteOnline -PythonExe $pythonExe -SourceDb $liveDbPath -DestDb $sandboxDbPath
        Write-Pass "Snapshotted live DB safely via SQLite online backup."
    } else {
        Write-Warn "Live DB not found at $liveDbPath; starting with a clean sandbox DB."
    }
} else {
    Write-Pass "Starting with a fresh empty sandbox DB."
}

if (Test-Path $liveArgosDir) {
    Write-Pass "Sharing read-only Argos models from: $liveArgosDir"
} else {
    Write-Warn "No pre-downloaded Argos FR->EN pack found at $liveArgosDir (download via Settings during test)."
}

# ---------------------------------------------------------------------------
# 3. Execute Smoke Phases
# ---------------------------------------------------------------------------
$failedPhases = @()

try {
    if ($Mode -in @("Both", "Offline")) {
        Write-Step "Phase A: Ollama Offline Verification"
        $status = Test-OllamaStatus -BaseUrl $OllamaUrl
        if ($status.Online) {
            Write-Warn "Ollama is currently RUNNING at $OllamaUrl."
            if (Test-Path $sandboxDbPath) {
                Set-SandboxSetting -PythonExe $pythonExe -DbPath $sandboxDbPath -Key "ollama_base_url" -Value "http://127.0.0.1:19999"
                Write-Pass "Simulated offline mode in sandbox DB (ollama_base_url -> http://127.0.0.1:19999)."
            } else {
                Write-Warn "Fresh DB has no app_settings yet: stop Ollama (or set URL to http://127.0.0.1:19999 in Settings) to force offline fallback."
            }
        } else {
            Write-Pass "Confirmed Ollama is offline at $OllamaUrl."
        }

        Write-Host @"
  Manual checks for Phase A (Offline):
   1. Highlight French text -> click 🌐 (Ctrl+Alt+T): verify Argos (offline) + 1-step Ctrl+Z + Shift+Click [EN].
   2. Press Ctrl+Alt+M: verify Offline Template EN/FR summary + mailto: draft.
   3. Press Ctrl+Alt+S: verify Offline FTS5 results, ◫ Split View restore, and ✨ offline recap.
   4. Press Ctrl+Alt+D: select suggested M365 op, run Offline Synthetic, click 🩺 to insert [Synthetic] diagnosis.
   5. Press Ctrl+Alt+Shift+L (☑️) and Ctrl+Alt+P (🛡️): verify native checklist undo & regex PII redaction.
"@ -ForegroundColor DarkGray

        $exitCode = Invoke-SandboxedExe -ExePath $exePath -SandboxAppData $sandboxAppData -SandboxLocalAppData $sandboxLocalAppData -ArgosDir $liveArgosDir -PhaseLabel "Phase A - Offline"
        if ($exitCode -ne 0) {
            Write-Fail "Phase A exited with code $exitCode."
            $failedPhases += "Offline"
        } else {
            Write-Pass "Phase A exited cleanly (code 0)."
        }
    }

    if ($Mode -in @("Both", "Online")) {
        Write-Step "Phase B: Ollama Online Verification"
        $status = Test-OllamaStatus -BaseUrl $OllamaUrl
        if (-not $status.Online) {
            Write-Warn "Ollama is NOT reachable at $OllamaUrl. Start Ollama now, then press Enter to re-check..."
            Read-Host | Out-Null
            $status = Test-OllamaStatus -BaseUrl $OllamaUrl
        }

        if (-not $status.Online) {
            Write-Fail "Ollama is still unreachable at $OllamaUrl; skipping Phase B."
            $failedPhases += "Online (unreachable)"
        } else {
            Write-Pass "Ollama is ONLINE at $OllamaUrl."
            foreach ($reqModel in $RequiredModels) {
                $matched = $status.Models | Where-Object { $_ -eq $reqModel -or $_ -like "$reqModel*" } | Select-Object -First 1
                if ($matched) {
                    Write-Pass "Model available: $matched"
                } else {
                    Write-Warn "Model '$reqModel' not listed in /api/tags. Run: ollama pull $reqModel"
                }
            }

            Set-SandboxSetting -PythonExe $pythonExe -DbPath $sandboxDbPath -Key "ollama_base_url" -Value $OllamaUrl

            Write-Host @"
  Manual checks for Phase B (Online):
   1. Highlight French text -> click 🌐 (Ctrl+Alt+T): verify Ollama (context) badge & verbatim UPN preservation.
   2. Press Ctrl+Alt+M: verify Ollama structured bilingual summary incorporates linked M365 diagnosis.
   3. Press Ctrl+Alt+S: verify Hybrid RRF badge and ✨ 2-bullet cause/fix recap.
   4. Press Ctrl+Alt+D & 🩺: verify Ollama reranker + root-cause diagnosis note.
   5. Press Ctrl+Alt+Shift+L (☑️) & Ctrl+Alt+P (🛡️ + Ollama KB polish): confirm [USER_1]/[IP_1] placeholders stay intact.
"@ -ForegroundColor DarkGray

            $exitCode = Invoke-SandboxedExe -ExePath $exePath -SandboxAppData $sandboxAppData -SandboxLocalAppData $sandboxLocalAppData -ArgosDir $liveArgosDir -PhaseLabel "Phase B - Online"
            if ($exitCode -ne 0) {
                Write-Fail "Phase B exited with code $exitCode."
                $failedPhases += "Online"
            } else {
                Write-Pass "Phase B exited cleanly (code 0)."
            }
        }
    }
} finally {
    # -----------------------------------------------------------------------
    # 4. Live DB Integrity Check & Cleanup
    # -----------------------------------------------------------------------
    Write-Step "Production Safety Audit"
    $liveRunning = Get-Process -Name "T-Notes" -ErrorAction SilentlyContinue
    $liveHashAfter = Get-FileHashOrNull -Path $liveDbPath

    if ($liveHashBefore -eq "LOCKED" -or $liveHashAfter -eq "LOCKED") {
        Write-Warn "Skipped strict SHA-256 comparison because live techpad.db was exclusively locked."
    } elseif ($liveHashBefore -eq $liveHashAfter) {
        Write-Pass "Live production techpad.db is 100% untouched (SHA-256 unchanged)."
    } elseif ($liveRunning) {
        Write-Warn "Live techpad.db changed while another T-Notes.exe instance was running (exit tray T-Notes for a strict immutability check)."
    } else {
        Write-Fail "WARNING: Live production techpad.db hash changed during smoke test!"
        $failedPhases += "LiveDBIntegrity"
    }

    if ($KeepSandbox) {
        Write-Warn "Keeping sandbox for inspection: $sandboxRoot"
    } else {
        Remove-Item -Path $sandboxRoot -Recurse -Force -ErrorAction SilentlyContinue
        Write-Pass "Cleaned up temporary sandbox directory."
    }
}

Write-Step "Pass 5 Smoke-Test Summary"
if ($failedPhases.Count -eq 0) {
    Write-Pass "All executed smoke-test phases succeeded."
    exit 0
} else {
    Write-Fail "Issues detected in: $($failedPhases -join ', ')"
    exit 1
}