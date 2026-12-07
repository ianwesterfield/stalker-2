# Install ZoneCodex into an existing UE4SS: the Lua mod plus the generated codex_data.lua, and
# ZoneCodexSave.asi (stash and blueprint counts) when it is built and an ASI loader is present.
# Only ue4ss\Mods\ZoneCodex and ZoneCodexSave.asi are touched - UE4SS, its signatures, the ASI
# loader, and other mods are not.
# Usage: .\deploy-zonecodex.ps1 [-Remove]
param([switch]$Remove)
$ErrorActionPreference = 'Stop'

. "$PSScriptRoot\..\..\..\shared\scripts\paths.ps1"

$win64 = Join-Path $GameDir 'Stalker2\Binaries\Win64'
$ue4ssMods = Join-Path $win64 'ue4ss\Mods'
$target = Join-Path $ue4ssMods 'ZoneCodex'
$plugin = Join-Path $win64 'ZoneCodexSave.asi'

if (Get-Process -Name 'Stalker2-Win64-Shipping' -ErrorAction SilentlyContinue) {
  throw 'Close the game first - a running UE4SS keeps the old ZoneCodex scripts loaded.'
}

if ($Remove) {
  if (Test-Path $target) { Remove-Item $target -Recurse -Force; Write-Host "Removed $target" }
  if (Test-Path $plugin) { Remove-Item -LiteralPath $plugin; Write-Host "Removed $plugin" }
  return
}

if (-not (Test-Path $ue4ssMods)) {
  throw "UE4SS is not installed at $ue4ssMods - run shared\scripts\deploy-ue4ss.ps1 (or install it via Vortex) first"
}

$data = Join-Path $BuildDir 'zonecodex\codex_data.lua'
if (-not (Test-Path $data)) { throw "No $data - run .\build-zonecodex.ps1 first" }

$source = Join-Path $RepoRoot 'mods\zonecodex\ue4ss\ZoneCodex'
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item "$source\*" $target -Recurse -Force
Copy-Item $data (Join-Path $target 'Scripts\codex_data.lua') -Force
Set-Content (Join-Path $target 'enabled.txt') ''
Write-Host "Deployed ZoneCodex -> $target"

# The save reader is optional: without it ZoneCodex counts only what Skif carries.
$builtPlugin = Join-Path $BuildDir 'zonecodex-native\ZoneCodexSave.asi'

if (-not (Test-Path $builtPlugin)) {
  Write-Host 'ZoneCodexSave.asi not built; run .\build-zonecodex-native.ps1 for stash and blueprint counts.'
}
elseif (-not (Test-Path (Join-Path $win64 'winhttp.dll'))) {
  Write-Warning 'No ASI loader (winhttp.dll) beside the game; ZoneCodexSave.asi not installed. See README (ZoneCodex save reader).'
}
else {
  Copy-Item -LiteralPath $builtPlugin -Destination $plugin -Force
  if ((Get-FileHash $builtPlugin).Hash -ne (Get-FileHash $plugin).Hash) { throw 'Installed ZoneCodexSave.asi does not match the build.' }
  Write-Host "Deployed ZoneCodexSave.asi -> $plugin (log: ZoneCodexSave.log beside the game executable)"
}
Write-Host 'Lua mods load at game start. Open the PDA and use Q/E (or click) to reach the Archive tab; check ue4ss\UE4SS.log for [ZoneCodex] lines.'
