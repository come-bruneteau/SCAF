# SCAF Windows setup - PowerShell 5.1+
# Run from the repository root: .\scripts\Install-SCAF.ps1
# Re-runnable; never silently overwrite existing DCS customizations.
[CmdletBinding()]
param(
    [string]$RepoPath = '',
    [string]$DcsProfile = '',
    [string]$DcsExe = '',
    [string]$OpenXRPath = '',
    [string]$Python = '',
    [switch]$ReplaceExport,
    [switch]$ReplaceHook,
    [switch]$InstallOpenXR,
    [switch]$SkipDependencies,
    [switch]$SkipTests,
    [switch]$Start
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Say([string]$Message) { Write-Host "[SCAF] $Message" -ForegroundColor Cyan }
function Warn([string]$Message) { Write-Warning "[SCAF] $Message" }
function Fail([string]$Message) { throw "[SCAF] $Message" }
function Required([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { Fail "Fichier manquant : $Path" }
}
function Absolute([string]$Path) {
    return [System.IO.Path]::GetFullPath($Path)
}
function Find-SavedGames {
    $base = Join-Path $env:USERPROFILE 'Saved Games'
    foreach ($name in @('DCS', 'DCS.openbeta')) {
        $candidate = Join-Path $base $name
        if (Test-Path -LiteralPath $candidate -PathType Container) { return $candidate }
    }
    Fail "Profil DCS introuvable dans $base. Utiliser -DcsProfile 'C:\chemin\Saved Games\DCS'."
}
function Install-DcsScript {
    param([string]$Source, [string]$Destination, [bool]$Replace, [string]$Label)
    Required $Source
    $parent = Split-Path -Parent $Destination
    if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    if (Test-Path -LiteralPath $Destination -PathType Leaf) {
        $old = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash
        $new = (Get-FileHash -LiteralPath $Source -Algorithm SHA256).Hash
        if ($old -eq $new) { Say "$Label : deja installe, identique."; return $true }
        if (-not $Replace) {
            Warn "$Label different : $Destination"
            Warn "Aucune modification effectuee. Comparer les callbacks et utiliser $([char]45)Replace$Label seulement si le remplacement est sur."
            return $false
        }
        $date = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
        $backup = "$Destination.scaf-backup-$date"
        Copy-Item -LiteralPath $Destination -Destination $backup -ErrorAction Stop
        Say "$Label : sauvegarde vers $backup"
    }
    Copy-Item -LiteralPath $Source -Destination $Destination -Force
    Say "$Label : installe dans $Destination"
    return $true
}

# Resolve repository, launcher, dependencies.
if (-not $RepoPath) {
    if ($env:SCAF_REPO_PATH) { $RepoPath = $env:SCAF_REPO_PATH }
    else { $RepoPath = Join-Path $PSScriptRoot '..' }
}
$RepoPath = Absolute $RepoPath
if (-not (Test-Path -LiteralPath $RepoPath -PathType Container)) { Fail "Depot introuvable : $RepoPath" }
foreach ($file in @('core\networking\receiver.py','core\dcs\lua\Export.lua',
                    'core\dcs\lua\hooks\SCAF_Mission_Hook.lua',
                    'plugins\mission_validator\mission_binding.py',
                    'plugins\vr_hud\openxr\bridge.py',
                    'scripts\Start-SCAF.ps1')) {
    Required (Join-Path $RepoPath $file)
}
Say "Depot : $RepoPath"

if (-not $DcsProfile) {
    if ($env:SCAF_DCS_SAVED_GAMES) { $DcsProfile = $env:SCAF_DCS_SAVED_GAMES }
    else { $DcsProfile = Find-SavedGames }
}
$DcsProfile = Absolute $DcsProfile
if (-not (Test-Path -LiteralPath $DcsProfile -PathType Container)) { Fail "Profil DCS introuvable : $DcsProfile" }

if (-not $DcsExe) {
    if ($env:SCAF_DCS_EXE) { $DcsExe = $env:SCAF_DCS_EXE }
    else {
        $candidateExe = @( 
            (Join-Path $env:ProgramFiles 'Eagle Dynamics\DCS World\bin\DCS.exe'),
            (Join-Path $env:ProgramFiles 'Eagle Dynamics\DCS World\bin-mt\DCS.exe')
        )
        $found = $candidateExe | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
        if (-not $found) {
            $detect = Join-Path $RepoPath 'scripts\Find-SCAF-DCS.ps1'
            if (Test-Path -LiteralPath $detect -PathType Leaf) {
                $found = & $detect
            }
        }
        if ($found) { $DcsExe = @($found)[0] }
    }
}
if ($DcsExe) { $DcsExe = Absolute $DcsExe; Required $DcsExe }
else { Warn 'DCS.exe non trouve au chemin habituel ; fournir -DcsExe avant le lancement complet.' }

if (-not $OpenXRPath) {
    if ($env:SCAF_OPENXR_PATH) { $OpenXRPath = $env:SCAF_OPENXR_PATH }
    else { $OpenXRPath = Join-Path $env:USERPROFILE 'Documents\SCAF-OpenXR' }
}
$OpenXRPath = Absolute $OpenXRPath

# Prepare a dedicated Python venv; do not install packages in the system Python.
$VenvPython = Join-Path $RepoPath '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
    $basePython = if ($Python) { $Python } elseif ($env:SCAF_PYTHON) { $env:SCAF_PYTHON } else { 'python' }
    $baseExecutable = if (Test-Path -LiteralPath $basePython -PathType Leaf) {
        (Resolve-Path -LiteralPath $basePython).Path
    } else {
        $cmd = Get-Command $basePython -CommandType Application -ErrorAction Stop |
            Select-Object -First 1
        if ($null -eq $cmd -or -not (Test-Path -LiteralPath $cmd.Source -PathType Leaf)) {
            throw "No usable Python executable found for: $basePython"
        }
        $cmd.Source
    }
    Say 'Creation environnement Python .venv...'
    & $baseExecutable -m venv (Join-Path $RepoPath '.venv')
    if ($LASTEXITCODE -ne 0) { Fail 'Echec creation .venv' }
}
Required $VenvPython
& $VenvPython --version
if ($LASTEXITCODE -ne 0) { Fail 'Python .venv ne demarre pas' }

if (-not $SkipDependencies) {
    foreach ($req in @('core\networking\requirements.txt',
                        'plugins\flight_report\requirements.txt',
                        'plugins\vr_hud\requirements.txt')) {
        $reqFile = Join-Path $RepoPath $req
        Required $reqFile
        Say "Installation dependances : $req"
        & $VenvPython -m pip install -r $reqFile
        if ($LASTEXITCODE -ne 0) { Fail "pip a echoue : $req" }
    }
} else { Warn 'Installation des dependances ignoree (-SkipDependencies).' }

$ExportTarget = Join-Path $DcsProfile 'Scripts\Export.lua'
$HookTarget = Join-Path $DcsProfile 'Scripts\Hooks\SCAF_Mission_Hook.lua'
 $ExportInstalled = Install-DcsScript -Source (Join-Path $RepoPath 'core\dcs\lua\Export.lua') `
    -Destination $ExportTarget -Replace ([bool]$ReplaceExport) -Label 'Export'
 $HookInstalled = Install-DcsScript -Source (Join-Path $RepoPath 'core\dcs\lua\hooks\SCAF_Mission_Hook.lua') `
    -Destination $HookTarget -Replace ([bool]$ReplaceHook) -Label 'Hook'

$SessionsDir = Join-Path $RepoPath 'data\sessions'
New-Item -ItemType Directory -Force -Path $SessionsDir | Out-Null
Say "Sessions : $SessionsDir"

$Manifest = Join-Path $OpenXRPath 'openxr-api-layer.json'
$Dll = Join-Path $OpenXRPath 'XR_APILAYER_NOVENDOR_template.dll'
$OpenXRReady = (Test-Path -LiteralPath $Manifest -PathType Leaf) -and
               (Test-Path -LiteralPath $Dll -PathType Leaf)
if (-not $OpenXRReady) {
    Warn "Couche OpenXR non installee : $OpenXRPath"
    Warn 'Installer le package OpenXR Windows qualifie avant de lancer SCAF All.'
} else {
    if ($InstallOpenXR) {
        $installer = Join-Path $OpenXRPath 'Install-User.cmd'
        Required $installer
        Say 'Execution explicite de Install-User.cmd (registre HKCU)'
        & $installer
        if ($LASTEXITCODE -ne 0) { Fail "Install-User.cmd a echoue ($LASTEXITCODE)" }
    }
    $manifestPath = (Resolve-Path -LiteralPath $Manifest).Path
    $registry = 'HKCU:\Software\Khronos\OpenXR\1\ApiLayers\Implicit'
    $props = Get-ItemProperty -Path $registry -ErrorAction SilentlyContinue
    $entry = if ($null -ne $props) { $props.PSObject.Properties[$manifestPath] } else { $null }
    if ($null -eq $entry -or $entry.Value -ne 0) {
        Warn 'Couche OpenXR presente mais non active dans HKCU.'
        Warn "Executer : & '$($OpenXRPath)\Install-User.cmd' (ou relancer avec -InstallOpenXR)"
    } else { Say 'Couche OpenXR : activee pour cet utilisateur.' }
}

if (-not $SkipTests) {
    Push-Location $RepoPath
    try {
        Say 'Tests SCAF Python...'
        & $VenvPython -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { Fail 'Echec des tests SCAF' }
        Say 'Tests OpenXR Python...'
        & $VenvPython -m unittest discover -s plugins/vr_hud/openxr/tests -v
        if ($LASTEXITCODE -ne 0) { Fail 'Echec des tests OpenXR' }
    } finally { Pop-Location }
} else { Warn 'Tests ignores (-SkipTests).' }

# Environment for optional launcher startup, and helpful one-liner for this shell.
$env:SCAF_REPO_PATH = $RepoPath
$env:SCAF_PYTHON = $VenvPython
$env:SCAF_DCS_SAVED_GAMES = $DcsProfile
$env:SCAF_OPENXR_PATH = $OpenXRPath
$env:SCAF_SESSIONS_DIR = $SessionsDir
if ($DcsExe) { $env:SCAF_DCS_EXE = $DcsExe }
Say 'Preparation terminee. Variables chargees pour ce processus et ses enfants.'
Say "Pour demarrer plus tard : .\scripts\Start-SCAF.ps1 (depuis $RepoPath)"
if ($Start) {
    if (-not $ExportInstalled -or -not $HookInstalled) { Fail 'Scripts DCS non synchronises ; fusionner les callbacks ou autoriser le remplacement avant -Start.' }
    if (-not $DcsExe) { Fail 'Impossible de demarrer sans DCS.exe (-DcsExe).' }
    Say 'Lancement de SCAF...'
    & (Join-Path $RepoPath 'scripts\Start-SCAF.ps1')
    if ($LASTEXITCODE -ne 0) { Fail "Le lanceur s'est termine avec code $LASTEXITCODE" }
}
