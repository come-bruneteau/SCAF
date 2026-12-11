# SCAF — Windows launcher
# Starts SCAF Core, OpenXR Bridge, Mission Validator watcher, and DCS World.
# Machine-specific settings come from environment variables.
# Run from a PowerShell session: .\scripts\Start-SCAF.ps1

param(
    [ValidateSet("All", "Core", "Bridge", "MissionValidator")]
    [string]$Component = "All"
)

$ErrorActionPreference = "Stop"

$RepoPath = if ($env:SCAF_REPO_PATH) {
    $env:SCAF_REPO_PATH
} else {
    (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

$Python = if ($env:SCAF_PYTHON) { $env:SCAF_PYTHON } else { "python" }

$DcsExe = if ($env:SCAF_DCS_EXE) {
    $env:SCAF_DCS_EXE
} else {
    Join-Path $env:ProgramFiles "Eagle Dynamics\DCS World\bin\DCS.exe"
}

$OpenXRPath = if ($env:SCAF_OPENXR_PATH) {
    $env:SCAF_OPENXR_PATH
} else {
    Join-Path $env:USERPROFILE "Documents\SCAF-OpenXR"
}

# DCS profiles may differ, e.g. "DCS" or "DCS.openbeta".
# Override with SCAF_DCS_SAVED_GAMES if needed.
$DcsSavedGames = if ($env:SCAF_DCS_SAVED_GAMES) {
    $env:SCAF_DCS_SAVED_GAMES
} else {
    Join-Path $env:USERPROFILE "Saved Games\DCS"
}

$MissionEvents = if ($env:SCAF_MISSION_EVENTS) {
    $env:SCAF_MISSION_EVENTS
} else {
    Join-Path $DcsSavedGames "Scripts\SCAF_mission_events.tsv"
}

$SessionsDir = if ($env:SCAF_SESSIONS_DIR) {
    $env:SCAF_SESSIONS_DIR
} else {
    Join-Path $RepoPath "data\sessions"
}

function Assert-File {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Missing file: $Path"
    }
}

# Check source files regardless of selected component.
Assert-File (Join-Path $RepoPath "core\networking\receiver.py")
Assert-File (Join-Path $RepoPath "plugins\vr_hud\openxr\bridge.py")
Assert-File (Join-Path $RepoPath "plugins\mission_validator\mission_binding.py")

# Get-Command supports the usual PATH lookup. When a full Python executable path
# is provided, resolve it without passing untrusted text to the shell.
if (Test-Path -LiteralPath $Python -PathType Leaf) {
    $PythonExe = (Resolve-Path -LiteralPath $Python).Path
} else {
    $PythonCommand = Get-Command $Python -CommandType Application -ErrorAction Stop
    $PythonExe = $PythonCommand.Source
}

if ($Component -ne "All") {
    Set-Location -LiteralPath $RepoPath
    switch ($Component) {
        "Core" {
            Write-Host "[SCAF] Starting Core..." -ForegroundColor Cyan
            & $PythonExe -m core.networking.receiver --sessions-dir $SessionsDir
        }
        "Bridge" {
            Write-Host "[SCAF] Starting OpenXR Bridge..." -ForegroundColor Cyan
            & $PythonExe -m plugins.vr_hud.openxr.bridge
        }
        "MissionValidator" {
            Write-Host "[SCAF] Starting Mission Validator watcher..." -ForegroundColor Cyan
            Write-Host "[SCAF] Events: $MissionEvents"
            Write-Host "[SCAF] Sessions: $SessionsDir"
            # The journal need not exist until the first DCS mission launch.
            & $PythonExe -m plugins.mission_validator.mission_binding watch `
                --events $MissionEvents --sessions-dir $SessionsDir --interval 1
        }
    }
    exit $LASTEXITCODE
}
