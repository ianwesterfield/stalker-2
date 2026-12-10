# Packs pak/ (the RealToGameTimeCoef = 1 CoreVariables patch) into TimeZoneTimeRate_P.pak and deploys it
# beside the TimeZone plugin. Kept out of pipeline.ps1 so the clock-rate experiment can be removed alone.
# Usage:
#   .\pack-time-rate.ps1           pack and deploy
#   .\pack-time-rate.ps1 -Remove   delete the deployed pak (vanilla 24x clock rate on the next launch)
[CmdletBinding()]
param(
  [switch]$Remove
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\..\..\shared\scripts\paths.ps1"

$PakName = 'TimeZoneTimeRate_P.pak'
$PayloadDir = Join-Path (Split-Path $PSScriptRoot -Parent) 'pak'
$BuiltPak = Join-Path $BuildDir $PakName
$DeployedPak = Join-Path $ModsDir "TimeZone\$PakName"

if ($Remove) {
  Remove-Item $DeployedPak -ErrorAction SilentlyContinue
  Write-Host "Removed $DeployedPak"
  exit 0
}

if (-not (Test-Path (Join-Path $PayloadDir 'Stalker2'))) {
  throw "pak payload tree missing under $PayloadDir"
}

New-Item -ItemType Directory -Force -Path $BuildDir, (Split-Path $DeployedPak) | Out-Null
Remove-Item $BuiltPak -ErrorAction SilentlyContinue

& $Repak pack --version V11 --mount-point '../../../' $PayloadDir $BuiltPak
if ($LASTEXITCODE -ne 0) { throw 'repak pack failed' }

$entries = & $Repak list $BuiltPak
if ($entries -notcontains 'Stalker2/Content/GameLite/GameData/CoreVariables.cfg_patch_TimeZone') {
  throw "unexpected pak contents: $($entries -join ', ')"
}

Copy-Item $BuiltPak $DeployedPak -Force
Write-Host "Deployed $DeployedPak ($($entries -join ', '))" -ForegroundColor Green
