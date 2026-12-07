param([switch]$Remove)
$ErrorActionPreference = 'Stop'

. "$PSScriptRoot\..\..\..\shared\scripts\paths.ps1"

$runtime = Join-Path $GameDir 'Stalker2\Binaries\Win64\ue4ss'
$destination = Join-Path $runtime 'Mods\SoftFog'
$source = Join-Path $PSScriptRoot '..\ue4ss\SoftFog'

if (Get-Process -Name 'Stalker2-Win64-Shipping' -ErrorAction SilentlyContinue) {
    throw 'Close S.T.A.L.K.E.R. 2 before installing or removing SoftFog.'
}

if ($Remove) {
    if (Test-Path -LiteralPath $destination) {
        Remove-Item -LiteralPath $destination -Recurse -Force
    }

    Write-Host 'SoftFog removed. The original mod controls its fog mode on the next launch.'
    return
}

if (-not (Test-Path -LiteralPath (Join-Path $runtime 'UE4SS.dll'))) {
    throw 'UE4SS is not installed. SoftFog requires the existing UE4SS runtime.'
}

New-Item -ItemType Directory -Path (Join-Path $destination 'Scripts') -Force | Out-Null
Copy-Item -Path (Join-Path $source 'Scripts\*') -Destination (Join-Path $destination 'Scripts') -Recurse -Force
$settings = Join-Path $destination 'fog-tint.txt'
if (-not (Test-Path -LiteralPath $settings)) {
    Copy-Item -LiteralPath (Join-Path $source 'fog-tint.txt') -Destination $settings
}
$brightness = Join-Path $destination 'fog-brightness.txt'
if (-not (Test-Path -LiteralPath $brightness)) {
    Copy-Item -LiteralPath (Join-Path $source 'fog-brightness.txt') -Destination $brightness
}
$desaturate = Join-Path $destination 'fog-desaturate.txt'
if (-not (Test-Path -LiteralPath $desaturate)) {
    Copy-Item -LiteralPath (Join-Path $source 'fog-desaturate.txt') -Destination $desaturate
}
Set-Content -LiteralPath (Join-Path $destination 'enabled.txt') -Value '' -Encoding ascii

Write-Host "SoftFog installed. Adjust $brightness and $desaturate while playing; no MCM or hotkey is needed."
Write-Host "Check $(Join-Path $runtime 'UE4SS.log') for [SoftFog] messages."
