
# SCAF — Windows launcher
# Starts SCAF Core, OpenXR Bridge and DCS World.
# Machine-specific settings are read from environment variables.

param(
    [ValidateSet("All", "Core", "Bridge")]
    [string]$Component = "All"
)

$ErrorActionPreference = "Stop"

# Configuration
$RepoPath = if ($env:SCAF_REPO_PATH) {
    $env:SCAF_REPO_PATH
} else {
    (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

$Python = if ($env:SCAF_PYTHON) {
    $env:SCAF_PYTHON
} else {
    "python"
}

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

function Assert-File {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Missing file: $Path"
    }
}

# Check SCAF
Assert-File (Join-Path $RepoPath "core\networking\receiver.py")
Assert-File (Join-Path $RepoPath "plugins\vr_hud\openxr\bridge.py")

$PythonCommand = Get-Command $Python -ErrorAction Stop
$PythonExe = $PythonCommand.Source

if ($Component -eq "Core") {
    Set-Location -LiteralPath $RepoPath

    Write-Host "[SCAF] Starting Core..." -ForegroundColor Cyan
    & $PythonExe -m core.networking.receiver
    exit $LASTEXITCODE
}

if ($Component -eq "Bridge") {
    Set-Location -LiteralPath $RepoPath

    Write-Host "[SCAF] Starting OpenXR Bridge..." -ForegroundColor Cyan
    & $PythonExe -m plugins.vr_hud.openxr.bridge
    exit $LASTEXITCODE
}

# Full startup
Assert-File $DcsExe
Assert-File (Join-Path $OpenXRPath "openxr-api-layer.json")
Assert-File (Join-Path $OpenXRPath "XR_APILAYER_NOVENDOR_template.dll")

$Manifest = (Resolve-Path (
    Join-Path $OpenXRPath "openxr-api-layer.json"
)).Path

$RegistryPath = "HKCU:\Software\Khronos\OpenXR\1\ApiLayers\Implicit"
$Layer = Get-ItemProperty `
    -Path $RegistryPath `
    -Name $Manifest `
    -ErrorAction SilentlyContinue

if (-not $Layer -or $Layer.$Manifest -ne 0) {
    throw "OpenXR layer is not enabled. Run Install-User.cmd first."
}

Write-Host ""
Write-Host "==================================" -ForegroundColor Cyan
Write-Host "         SCAF LAUNCHER" -ForegroundColor Cyan
Write-Host "==================================" -ForegroundColor Cyan

Write-Host "Repository: $RepoPath"
Write-Host "Python:     $PythonExe"
Write-Host "DCS:        $DcsExe"
Write-Host "OpenXR:     $OpenXRPath"
Write-Host ""

# Start Core in an independent PowerShell window.
$ScriptPath = $PSCommandPath

Start-Process -FilePath "powershell.exe" `
    -WorkingDirectory $RepoPath `
    -ArgumentList "-NoExit -File `"$ScriptPath`" -Component Core"

Start-Sleep -Seconds 2

# Start Bridge in another independent window.
Start-Process -FilePath "powershell.exe" `
    -WorkingDirectory $RepoPath `
    -ArgumentList "-NoExit -File `"$ScriptPath`" -Component Bridge"

Start-Sleep -Seconds 2

# Start DCS using the OpenXR runtime.
Write-Host "[SCAF] Starting DCS World with OpenXR..."

Start-Process -FilePath $DcsExe `
    -ArgumentList @("--force_enable_VR", "--force_OpenXR")

Write-Host ""
Write-Host "[SCAF] Startup commands sent." -ForegroundColor Green
Write-Host "[SCAF] Check Core and Bridge windows for errors."
Write-Host "[SCAF] Automatic flight reports are enabled by default."
