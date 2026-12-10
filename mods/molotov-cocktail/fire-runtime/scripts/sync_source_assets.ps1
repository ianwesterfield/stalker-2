[CmdletBinding()]
param(
  [Parameter(Mandatory)]
  [ValidateSet('MolotovBottle', 'MolotovFire')]
  [string]$PluginName
)

$ErrorActionPreference = 'Stop'
$ZoneKit = 'C:\Program Files\Epic Games\STALKER2ZoneKit'
$PluginDir = "$ZoneKit\Stalker2\Mods\$PluginName"
$SourceDir = Join-Path (Join-Path $PSScriptRoot '..\source') $PluginName
$PluginContent = Join-Path $PluginDir 'Content'
$SourceContent = Join-Path $SourceDir 'Content'
$ExcludedAssets = @(
  'NS_MolotovRagBake.uasset',
  'NS_MolotovRagBake_BakedAtlas_Texture2D_0.uasset',
  'NS_MolotovRagFire_BakedAtlas_Texture2D_0.uasset',
  'SK_MolotovBottle_Bake.uasset'
)

if (-not (Test-Path -LiteralPath "$PluginDir\$PluginName.uplugin" -PathType Leaf)) {
  throw "Zone Kit plugin descriptor missing: $PluginDir\$PluginName.uplugin"
}

New-Item -ItemType Directory -Path $SourceDir -Force | Out-Null
New-Item -ItemType Directory -Path $SourceContent -Force | Out-Null
Copy-Item -LiteralPath "$PluginDir\$PluginName.uplugin" -Destination $SourceDir -Force
$arguments = @(
  $PluginContent, $SourceContent,
  '/MIR', '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS',
  '/XF'
) + $ExcludedAssets
& robocopy @arguments

if ($LASTEXITCODE -ge 8) {
  throw "Could not sync $PluginName assets into source (robocopy exit $LASTEXITCODE)"
}

$excludedSourceAssets = @(
  "$SourceDir\Content\NS_MolotovRagBake.uasset",
  "$SourceDir\Content\NS_MolotovRagBake_BakedAtlas_Texture2D_0.uasset",
  "$SourceDir\Content\NS_MolotovRagFire_BakedAtlas_Texture2D_0.uasset",
  "$SourceDir\Content\SK_MolotovBottle_Bake.uasset"
)

foreach ($path in $excludedSourceAssets) {
  if (Test-Path -LiteralPath $path) {
    Remove-Item -LiteralPath $path -Recurse -Force
  }
}

$global:LASTEXITCODE = 0
Write-Host "SOURCE_ASSETS_SYNCED $PluginName -> $SourceDir"
