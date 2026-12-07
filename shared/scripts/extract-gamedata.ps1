# Extract gameplay cfgs from the game paks and decode cfg.bin -> plain text.
# Usage: .\extract-gamedata.ps1 [-All]
#   default: just the prototype files the molotov mod needs
#   -All:    every GameData cfg/cfg.bin in pakchunk0
# Either way, every DLC's GameData (DLCGameData/<Edition>: items, weapon setups, ...) is unpacked
# from the chunk that ships it and decoded to extracted/decoded/DLCGameData.
param([switch]$All)

. "$PSScriptRoot\paths.ps1"

$pak = Join-Path $PaksDir "pakchunk0-Windows.pak"

$includes = @(
  "Stalker2/Content/GameLite/GameData/ItemPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/ExplosionPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/EffectPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/MeshPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/MeshGeneratorPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/ItemGeneratorPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/LocalizationPrototypes.cfg.bin",
  "Stalker2/Content/GameLite/GameData/CoreVariables.cfg.bin"
)

New-Item -ItemType Directory -Force -Path $VanillaDir, $DecodedDir | Out-Null

if ($All) {
  & $Repak unpack -o $VanillaDir -i "Stalker2/Content/GameLite/GameData/**" -f $pak
}
else {
  $args = $includes | ForEach-Object { @("-i", $_) }
  & $Repak unpack -o $VanillaDir @args -f $pak
}
if ($LASTEXITCODE -ne 0) { throw "repak unpack failed" }

$dlcPrefix = "Stalker2/Content/GameLite/DLCGameData/"

foreach ($chunk in Get-ChildItem $PaksDir -Filter *.pak) {
  $shipsDlcData = & $Repak list $chunk.FullName | Where-Object { $_.StartsWith($dlcPrefix) -and $_ -match '\.cfg(\.bin)?$' }

  if ($shipsDlcData) {
    & $Repak unpack -o $VanillaDir -i "$dlcPrefix**" -f $chunk.FullName

    if ($LASTEXITCODE -ne 0) { throw "repak unpack failed for $($chunk.Name)" }
  }
}

$content = Join-Path $VanillaDir "Stalker2\Content\GameLite"
$trees = @(
  @{ Source = Join-Path $content "GameData"; Destination = $DecodedDir },
  @{ Source = Join-Path $content "DLCGameData"; Destination = Join-Path $DecodedDir "DLCGameData" }
)

foreach ($tree in $trees) {
  $src = $tree.Source

  if (-not (Test-Path $src)) { continue }

  # Decode every cfg.bin into the destination (mirrors tree, drops .bin suffix)
  python $Bin2Cfg $src -o $tree.Destination
  if ($LASTEXITCODE -ne 0) { throw "bin2cfg failed" }

  # Plain .cfg files need no decode; copy them alongside
  Get-ChildItem $src -Recurse -Filter *.cfg | ForEach-Object {
    $rel = $_.FullName.Substring($src.Length + 1)
    $dest = Join-Path $tree.Destination $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
    Copy-Item $_.FullName $dest -Force
  }
}

Write-Host "Decoded cfgs in $DecodedDir"
