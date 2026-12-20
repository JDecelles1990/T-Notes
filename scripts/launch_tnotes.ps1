<#
.SYNOPSIS
    Launches T-Notes from source using pythonw.exe completely detached from
    Antigravity IDE (or any calling terminal).

.DESCRIPTION
    Spawns T-Notes via Win32_Process.Create so the running process is not tied
    to the caller's console, ConPTY, or IDE Job Object and stays open when
    Antigravity IDE closes.

.PARAMETER Tray
    Pass --tray to src/main.py (matches Windows Startup smart-restore behavior).

.PARAMETER AllowMultiple
    Launch even if another T-Notes source instance appears to be running.

.PARAMETER PythonExe
    Optional path to python.exe or pythonw.exe. Defaults to pythonw.exe beside
    the active `python` on PATH, then .venv\Scripts\pythonw.exe.
#>
[CmdletBinding()]
param(
    [switch]$Tray,
    [switch]$AllowMultiple,
    [string]$PythonExe = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$mainScript = Join-Path $repoRoot "src\main.py"
if (-not (Test-Path -LiteralPath $mainScript)) {
    throw "T-Notes entry point not found: $mainScript"
}

if (-not $AllowMultiple) {
    $escapedRoot = [regex]::Escape($repoRoot) -replace '\\\\', '[\\/]+'
    $scriptPattern = "(?i)$escapedRoot[\\/]+src[\\/]+main\.py"
    $existing = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        ($_.Name -in @("python.exe", "pythonw.exe")) -and
        $_.CommandLine -and (
            ($_.CommandLine -match $scriptPattern) -or
            (
                $_.CommandLine -match '(?i)-m\s+src\.main\b' -and
                ($_.ExecutablePath -notmatch '(?i)[\\/]Dev[\\/](?!T-Notes[\\/])')
            )
        )
    }
    if ($existing) {
        $pids = ($existing | ForEach-Object { $_.ProcessId }) -join ", "
        Write-Warning "T-Notes is already running (PID: $pids). Close it first or pass -AllowMultiple."
        exit 0
    }
}

function Resolve-PythonW {
    param([string]$Requested, [string]$Root)

    if ($Requested) {
        if (-not (Test-Path -LiteralPath $Requested)) {
            throw "Requested Python executable not found: $Requested"
        }
        $reqItem = Get-Item -LiteralPath $Requested
        if ($reqItem.Name -ieq "python.exe") {
            $sibling = Join-Path $reqItem.DirectoryName "pythonw.exe"
            if (Test-Path -LiteralPath $sibling) { return $sibling }
        }
        return $reqItem.FullName
    }

    $candidates = @()
    $pathPy = Get-Command python -ErrorAction SilentlyContinue
    if ($pathPy -and $pathPy.Source) {
        $candidates += Join-Path (Split-Path -Parent $pathPy.Source) "pythonw.exe"
    }
    $candidates += Join-Path $Root ".venv\Scripts\pythonw.exe"
    $pathPyW = Get-Command pythonw -ErrorAction SilentlyContinue
    if ($pathPyW -and $pathPyW.Source) {
        $candidates += $pathPyW.Source
    }

    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) {
            return (Resolve-Path -LiteralPath $c).Path
        }
    }
    throw "Could not locate pythonw.exe. Pass -PythonExe explicitly."
}

$pythonW = Resolve-PythonW -Requested $PythonExe -Root $repoRoot
$argList = @("`"$mainScript`"")
if ($Tray) {
    $argList += "--tray"
}
$cmdLine = "`"$pythonW`" " + ($argList -join " ")

$result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine      = $cmdLine
    CurrentDirectory = $repoRoot
} -ErrorAction SilentlyContinue

if ($result -and $result.ReturnValue -eq 0 -and $result.ProcessId) {
    Write-Output "Launched T-Notes detached (PID $($result.ProcessId)) using: $cmdLine"
    exit 0
}

# Fallback if WMI/CIM process creation is unavailable.
$code = if ($result) { $result.ReturnValue } else { "unavailable" }
Write-Warning "Win32_Process.Create returned '$code'; falling back to Start-Process."
$proc = Start-Process -FilePath $pythonW -ArgumentList $argList -WorkingDirectory $repoRoot -PassThru
Write-Output "Launched T-Notes (PID $($proc.Id)) using Start-Process."
