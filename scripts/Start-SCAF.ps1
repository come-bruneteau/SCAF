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
    $PythonCommand = Get-Command $Python -CommandType Application -ErrorAction Stop |
    Select-Object -First 1

    $PythonExe = $PythonCommand.Source

    if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
        throw "Python executable not found: $PythonExe"
    }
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

# Full start. Do not silently run DCS without the intended layer.
Assert-File $DcsExe
Assert-File (Join-Path $OpenXRPath "openxr-api-layer.json")
Assert-File (Join-Path $OpenXRPath "XR_APILAYER_NOVENDOR_template.dll")

$Manifest = (Resolve-Path -LiteralPath (Join-Path $OpenXRPath "openxr-api-layer.json")).Path
$RegistryPath = "HKCU:\Software\Khronos\OpenXR\1\ApiLayers\Implicit"
$Layer = Get-ItemProperty -Path $RegistryPath -Name $Manifest -ErrorAction SilentlyContinue
$Enabled = if ($null -ne $Layer) {
    $Property = $Layer.PSObject.Properties[$Manifest]
    $null -ne $Property -and $Property.Value -eq 0
} else {
    $false
}
if (-not $Enabled) {
    throw "OpenXR layer is not enabled. Run Install-User.cmd from the installed layer folder first."
}

# Mission Hook is separate from Export.lua: without it, live mission binding
# cannot discover the .miz automatically.
$MissionHook = Join-Path $DcsSavedGames "Scripts\Hooks\SCAF_Mission_Hook.lua"
if (-not (Test-Path -LiteralPath $MissionHook -PathType Leaf)) {
    throw "Mission Validator hook missing: $MissionHook`nCopy core\dcs\lua\hooks\SCAF_Mission_Hook.lua there before running All."
}

New-Item -ItemType Directory -Force -Path $SessionsDir | Out-Null

Write-Host ""
Write-Host "==================================" -ForegroundColor Cyan
Write-Host "         SCAF LAUNCHER" -ForegroundColor Cyan
Write-Host "==================================" -ForegroundColor Cyan
Write-Host "Repository:  $RepoPath"
Write-Host "Python:      $PythonExe"
Write-Host "DCS:         $DcsExe"
Write-Host "OpenXR:      $OpenXRPath"
Write-Host "MissionHook: $MissionHook"
Write-Host "Events:      $MissionEvents"
Write-Host "Sessions:    $SessionsDir"
Write-Host ""

# Start independent PowerShell processes and preserve the current environment
# for each child (the custom paths above are passed as inherited variables).
$ScriptPath = $PSCommandPath
if (-not $ScriptPath) { throw "Launcher must be executed from a .ps1 file." }

function Start-SCAFComponent {
    param([string]$Name)
    $Arguments = '-NoExit -File "{0}" -Component {1}' -f $ScriptPath, $Name
    Start-Process -FilePath "powershell.exe" -WorkingDirectory $RepoPath -ArgumentList $Arguments
    Write-Host "[SCAF] Started $Name window."
}

Start-SCAFComponent "Core"
Start-Sleep -Seconds 2
Start-SCAFComponent "Bridge"
Start-Sleep -Seconds 2
Start-SCAFComponent "MissionValidator"
Start-Sleep -Seconds 2

Write-Host "[SCAF] Starting DCS World with OpenXR..."
Start-Process -FilePath $DcsExe -ArgumentList @("--force_enable_VR", "--force_OpenXR")

Write-Host ""
Write-Host "[SCAF] Startup commands sent." -ForegroundColor Green
Write-Host "[SCAF] Check Core, Bridge and MissionValidator windows for startup errors."
Write-Host "[SCAF] Flight PDFs are generated by Core when sessions close."
Write-Host "[SCAF] Mission binding runs after completed sessions are detected."
