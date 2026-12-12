# SCAF: discover DCS World Steam / standalone installations (Windows PowerShell 5.1+).
# Discovery only: does not modify the registry, Steam or DCS.
[CmdletBinding()]
param([switch]$All)
$ErrorActionPreference = 'Stop'
$roots = New-Object System.Collections.Generic.List[string]
function Add-Root([string]$Root) {
    if (-not [string]::IsNullOrWhiteSpace($Root)) {
        $Root = [Environment]::ExpandEnvironmentVariables($Root)
        # Join-Path throws on non-existent drives in Windows PowerShell.
        # Only register roots on a drive that currently exists.
        $qualifier = Split-Path -Path $Root -Qualifier -ErrorAction SilentlyContinue
        if ($qualifier -and -not (Test-Path -LiteralPath ($qualifier + '\') -PathType Container)) { return }
        if (-not $roots.Contains($Root)) { $roots.Add($Root) }
    }
}
$pf = [Environment]::GetFolderPath('ProgramFiles')
$pf86 = [Environment]::GetFolderPath('ProgramFilesX86')
Add-Root (Join-Path $pf 'Eagle Dynamics\DCS World')
Add-Root (Join-Path $pf 'Eagle Dynamics\DCS World OpenBeta')
foreach ($base in @($pf86,$pf,'C:\','D:\','E:\','F:\')) {
    if ($base -and (Test-Path -LiteralPath $base -PathType Container)) {
        Add-Root (Join-Path $base 'Steam\steamapps\common\DCSWorld')
    }
}
foreach ($drive in @('C:','D:','E:','F:')) {
    if (-not (Test-Path -LiteralPath ($drive + '\') -PathType Container)) { continue }
    Add-Root "$drive\Steam\steamapps\common\DCSWorld"
    Add-Root "$drive\SteamLibrary\steamapps\common\DCSWorld"
    Add-Root "$drive\SteamLibrary\steamapps\common\DCS World"
}
$steamDirs = @()
foreach ($key in @('HKCU:\Software\Valve\Steam', 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam')) {
    $reg = Get-ItemProperty $key -ErrorAction SilentlyContinue
    if ($reg) {
        foreach ($prop in @('SteamPath','InstallPath')) {
            $property = $reg.PSObject.Properties[$prop]
            if ($null -ne $property -and -not [string]::IsNullOrWhiteSpace([string]$property.Value)) {
                $steamDirs += [string]$property.Value
            }
        }
    }
}
foreach ($key in @('HKCU:\Software\Eagle Dynamics\DCS World', 'HKLM:\Software\Eagle Dynamics\DCS World', 'HKLM:\Software\WOW6432Node\Eagle Dynamics\DCS World')) {
    $reg = Get-ItemProperty $key -ErrorAction SilentlyContinue
    if ($reg) {
        foreach ($prop in @('Path','InstallPath','Install_Dir')) {
            $property = $reg.PSObject.Properties[$prop]
            if ($null -ne $property -and -not [string]::IsNullOrWhiteSpace([string]$property.Value)) {
                Add-Root ([string]$property.Value)
            }
        }
    }
}
foreach ($steam in ($steamDirs | Select-Object -Unique)) {
    if (-not $steam) { continue }
    Add-Root (Join-Path $steam 'steamapps\common\DCSWorld')
    $vdf = Join-Path $steam 'steamapps\libraryfolders.vdf'
    if (Test-Path -LiteralPath $vdf -PathType Leaf) {
        $raw = [IO.File]::ReadAllText($vdf)
        # Supports both modern and legacy Steam libraryfolders.vdf path entries.
        foreach ($match in [regex]::Matches($raw, '"(?:path|\d+)"\s*"((?:\\.|[^"\\])*)"')) {
            $library = $match.Groups[1].Value.Replace('\\','\')
            if ($library -match '^[A-Za-z]:\\') {
                Add-Root (Join-Path $library 'steamapps\common\DCSWorld')
                Add-Root (Join-Path $library 'steamapps\common\DCS World')
            }
        }
    }
}
$found = @()
foreach ($root in $roots) {
    foreach ($sub in @('bin-mt\DCS.exe','bin\DCS.exe')) {
        $candidate = Join-Path $root $sub
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $found += (Resolve-Path -LiteralPath $candidate).Path
        }
    }
}
# Deduplicate case-insensitively (Windows paths are usually case-insensitive).
$unique = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$found = @($found | Where-Object { $unique.Add($_) })
if ($All) { $found } elseif ($found.Count -gt 0) { $found[0] }
