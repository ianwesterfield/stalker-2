# MolotovFire Zone Kit build pipeline: graph T3D -> headless setup -> (paste) -> verify -> cook -> deploy.
# Usage:
#   .\pipeline.ps1 -Setup          create plugin, GameFeatureData, BP_MolotovFirePatch, BP_MolotovFire + variables;
#                                  put the Event Graph on the clipboard
#   .\pipeline.ps1 -Setup -Reset   same, but recreate BP_MolotovFire from scratch (to re-paste a changed graph)
#   (paste in Zone Kit following the steps -Setup prints; refresh all nodes; compile; save; press Package once, which writes the
#    ModWorldSubsystemDataAsset the game needs to start the subsystem; close Zone Kit)
#   .\pipeline.ps1                 verify the pasted graph compiles, cook, deploy to the game
# Commandlet exit codes are unreliable (boot noise), so every editor stage gates on log sentinels.
[CmdletBinding()]
param(
  [switch]$Setup,
  [switch]$Reset,
  [switch]$SkipVerify,
  [switch]$SkipCook,
  [switch]$SkipDeploy
)

$ErrorActionPreference = 'Stop'
$ModRoot = Split-Path $PSScriptRoot -Parent
$EditorDir = Join-Path $ModRoot 'editor'
$OutDir = Join-Path $ModRoot 'out'

$PluginName = 'MolotovFire'
$ZoneKit = 'C:\Program Files\Epic Games\STALKER2ZoneKit'
$Uproject = "$ZoneKit\Stalker2\Stalker2.uproject"
$EditorCmd = "$ZoneKit\Stalker2\Binaries\Win64\Stalker2ModEditor-Win64-Shipping-Cmd.exe"
$RunUAT = "$ZoneKit\Engine\Build\BatchFiles\RunUAT.bat"
$PluginDir = "$ZoneKit\Stalker2\Mods\$PluginName"
$PluginFile = "$PluginDir\$PluginName.uplugin"
$PluginMount = "$ZoneKit\Stalker2\Plugins\$PluginName"
$TemplateDir = "$ZoneKit\Stalker2\Mods\Test"
$TemplateMount = "$ZoneKit\Stalker2\Plugins\Test"
$GraphFile = Join-Path $OutDir 'BP_MolotovFire_EventGraph.t3d'
$SourceGraphDir = Join-Path (Join-Path $ModRoot 'source') 'graphs'
$StagedDir = "$ZoneKit\Stalker2\SavedMods\Staged\$PluginName\Windows"
$GamePaksDir = "C:\Program Files (x86)\Steam\steamapps\common\S.T.A.L.K.E.R. 2 Heart of Chornobyl\Stalker2\Content\Paks"
# The molotov's three pak sets share one game folder.
$GameModDir = "$GamePaksDir\~mods\MolotovCocktail"

function Write-Stage([string]$name) {
  Write-Host "`n=== $name ===" -ForegroundColor Cyan
}

function Stop-Pipeline([string]$message) {
  Write-Host "PIPELINE FAILED: $message" -ForegroundColor Red
  exit 1
}

function Remove-BakerAssets {
  $assetNames = @(
    'NS_MolotovRagBake',
    'NS_MolotovRagBake_BakedAtlas_Texture2D_0',
    'NS_MolotovRagFire_BakedAtlas_Texture2D_0',
    'SK_MolotovBottle_Bake'
  )

  foreach ($assetName in $assetNames) {
    foreach ($extension in '.uasset', '.uexp', '.ubulk') {
      $assetPath = Join-Path "$PluginDir\Content" "$assetName$extension"

      if (Test-Path -LiteralPath $assetPath) {
        Remove-Item -LiteralPath $assetPath -Force
        Write-Host "Removed bake-only asset $(Split-Path $assetPath -Leaf)"
      }
    }
  }
}

function Assert-EditorClosed {
  if (Get-Process -Name 'Stalker2ModEditor-Win64-Shipping' -ErrorAction SilentlyContinue) {
    Stop-Pipeline 'Zone Kit is open; save your work and close it first (headless runs and cooks read disk state)'
  }
}

function Write-PluginDescriptor([bool]$isExplicitlyLoaded) {
  # Same descriptor Zone Kit writes for game-feature mods (see Mods\Test\Test.uplugin).
  $descriptor = [ordered]@{
    FileVersion                = 3
    Version                    = 1
    VersionName                = '1.0'
    FriendlyName               = 'Molotov Fire'
    Description                = 'Thrown molotovs burst on impact into a pool of fire that sets NPCs alight.'
    Category                   = 'Game Features'
    CreatedBy                  = 'Ian Westerfield'
    CreatedByURL               = ''
    DocsURL                    = ''
    MarketplaceURL             = ''
    SupportURL                 = ''
    EnabledByDefault           = $true
    CanContainContent          = $true
    IsBetaVersion              = $false
    IsExperimentalVersion      = $false
    Installed                  = $false
    ExplicitlyLoaded           = $isExplicitlyLoaded
    BuiltInInitialFeatureState = 'Registered'
    Mod                        = $true
  }
  $descriptor | ConvertTo-Json -Depth 4 | Set-Content $PluginFile -Encoding utf8
}

function Invoke-EditorPython([string]$scriptName, [string]$logName, [string[]]$requiredSentinels) {
  # The commandlet only mounts non-explicit plugins under Plugins\, so mount the mod and the GSC
  # template (for the GameFeatureData) there as ordinary plugins for the duration of the run.
  $log = Join-Path $OutDir $logName
  Write-PluginDescriptor $false
  New-Item -ItemType Junction -Path $PluginMount -Target $PluginDir | Out-Null
  Copy-Item $TemplateDir $TemplateMount -Recurse
  (Get-Content "$TemplateMount\Test.uplugin" -Raw) -replace '"ExplicitlyLoaded": true', '"ExplicitlyLoaded": false' |
  Set-Content "$TemplateMount\Test.uplugin"

  try {
    & $EditorCmd $Uproject -run=pythonscript -script="$($EditorDir.Replace('\', '/'))/$scriptName" -stdout -FullStdOutLogOutput `
      -unattended -nopause -nosplash *> $log
  }
  finally {
    cmd /c rmdir $PluginMount
    Remove-Item $TemplateMount -Recurse -Force
    Write-PluginDescriptor $true
  }

  Select-String -Path $log -Pattern 'SETUP |VERIFY |LogBlueprint: (Error|Warning)|\[Compiler\]' | ForEach-Object Line

  if (Select-String -Path $log -Pattern 'Python script executed with errors|LogPython: Error' -Quiet) {
    Stop-Pipeline "editor python errored (see $log)"
  }

  if (Select-String -Path $log -Pattern 'LogBlueprint: Error|\[Compiler\].*Error' -Quiet) {
    Stop-Pipeline "Blueprint compiler errors (see $log)"
  }

  if (Select-String -Path $log -Pattern 'was pruned because its Exec pin is not connected' -Quiet) {
    Stop-Pipeline "Blueprint nodes were pruned because they never execute (see $log)"
  }

  foreach ($sentinel in $requiredSentinels) {
    if (-not (Select-String -Path $log -Pattern $sentinel -SimpleMatch -Quiet)) {
      Stop-Pipeline "missing '$sentinel' (see $log)"
    }
  }
}

New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

Write-Stage 'GRAPH T3D'
python "$EditorDir\build_graph.py" $GraphFile
if ($LASTEXITCODE -ne 0) { Stop-Pipeline 'build_graph.py failed' }
New-Item -ItemType Directory -Path $SourceGraphDir -Force | Out-Null
Copy-Item -LiteralPath $GraphFile -Destination (Join-Path $SourceGraphDir 'BP_MolotovFire_EventGraph.t3d') -Force

if ($Setup) {
  Write-Stage 'HEADLESS SETUP'
  Assert-EditorClosed
  New-Item -ItemType Directory -Path "$PluginDir\Content" -Force | Out-Null

  if ($Reset) {
    Remove-Item "$PluginDir\Content\BP_MolotovFire.uasset" -ErrorAction SilentlyContinue
    Write-Host 'Removed BP_MolotovFire for a clean re-create.'
  }

  # setup_mod.py rebuilds the rag fire copies from the vanilla assets every run.
  foreach ($ragFireAsset in 'NS_MolotovRagFire', 'M_MolotovRagFire') {
    Remove-Item "$PluginDir\Content\$ragFireAsset.uasset" -ErrorAction SilentlyContinue
  }

  Invoke-EditorPython 'setup_mod.py' 'setup.log' @('SETUP PATCH_EFFECTS', 'SETUP PATCH_FLAMES /Game', 'SETUP RAG_SAMPLER', 'SETUP RAG_FIRE', 'SETUP CRAFT_WIDGET saved', 'SETUP TICK_ENABLED True', 'SETUP DEFAULTS_SET', 'SETUP DONE')
  & "$PSScriptRoot\sync_source_assets.ps1" -PluginName MolotovFire

  Get-Content $GraphFile -Raw | Set-Clipboard
  Write-Host "`nThe Event Graph is on the clipboard ($GraphFile). In Zone Kit, with the $PluginName mod selected:" -ForegroundColor Yellow
  Write-Host '  1. Ctrl+P > BP_MolotovFire > Event Graph: Ctrl+A, Delete, Ctrl+V, Compile.' -ForegroundColor Yellow
  Write-Host '     File > Refresh All Nodes, then Compile again and Save (resolves pasted custom-event calls).' -ForegroundColor Yellow
  Write-Host '  2. File > Save All, then press Package once (it writes the data asset that makes the game start the' -ForegroundColor Yellow
  Write-Host '     subsystem; only needed again if a subsystem Blueprint is added or renamed).' -ForegroundColor Yellow
  Write-Host '  3. Close Zone Kit, then run .\pipeline.ps1 to verify, cook and deploy.' -ForegroundColor Yellow
  exit 0
}

if (-not $SkipVerify) {
  Write-Stage 'VERIFY BLUEPRINTS'
  Assert-EditorClosed
  Invoke-EditorPython 'verify_mod.py' 'verify.log' @('VERIFY COMPILED_CLEAN', 'VERIFY DONE')
}

Remove-BakerAssets
& "$PSScriptRoot\sync_source_assets.ps1" -PluginName MolotovFire

if (-not $SkipCook) {
  Write-Stage 'COOK'
  Assert-EditorClosed
  $cookLog = Join-Path $OutDir 'cook.log'
  $cookStart = Get-Date
  # Zone Kit classifies *_WorldSubsystemData as Override Content even without a vanilla counterpart.
  $classifierDir = Join-Path $OutDir 'classifier'
  New-Item -ItemType Directory -Path $classifierDir -Force | Out-Null
  $packages = Get-ChildItem "$PluginDir\Content" -Recurse -Filter *.uasset -File | ForEach-Object {
    "/$PluginName/" + $_.FullName.Substring("$PluginDir\Content\".Length).Replace('\', '/') -replace '\.uasset$'
  }
  $registrationPackages = @($packages -like '*_WorldSubsystemData')

  if ($registrationPackages.Count -ne 1) {
    Stop-Pipeline 'expected one world subsystem registration asset; select the mod and press Package in Zone Kit'
  }

  $packages -notlike '*_WorldSubsystemData' | Set-Content "$classifierDir\NewPackages.txt"
  $registrationPackages | Set-Content "$classifierDir\OverridePackages.txt"
  & $RunUAT GSCCookMod "-Project=$Uproject" "-PluginPath=$PluginFile" "-PackageClassifierOutputDir=$classifierDir" `
    -TargetPlatform=Win64 -nocompile -nocompileuat "-unrealexe=$EditorCmd" *> $cookLog
  if ($LASTEXITCODE -ne 0) { Stop-Pipeline "cook exit $LASTEXITCODE (see $cookLog)" }

  $cookErrors = Select-String -Path $cookLog -Pattern 'LogBlueprint: Error|Error: .*BP_Molotov'
  if ($cookErrors) {
    $cookErrors | Select-Object -First 5 | ForEach-Object Line
    Stop-Pipeline 'cook reported Blueprint errors'
  }

  $freshContainers = Get-ChildItem $StagedDir -Recurse -Include *.utoc, *.ucas, *.pak -ErrorAction SilentlyContinue |
  Where-Object LastWriteTime -ge $cookStart
  if (@($freshContainers).Count -ne 6) {
    Stop-Pipeline "cook did not stage both fresh container triplets under $StagedDir"
  }

  $freshContainers | Select-Object Name, Length, LastWriteTime | Format-Table | Out-String | Write-Host
}

if (-not $SkipDeploy) {
  Write-Stage 'DEPLOY'
  # The game consumes cooked containers; the matching source .uassets are snapshotted under fire-runtime\source.
  $freshContainers = Get-ChildItem $StagedDir -Recurse -Include *.utoc, *.ucas, *.pak -ErrorAction SilentlyContinue |
  Where-Object LastWriteTime -gt (Get-Date).AddHours(-1)
  if (@($freshContainers).Count -ne 6) {
    Stop-Pipeline 'expected both freshly staged container triplets (run the cook)'
  }

  New-Item -ItemType Directory -Path $GameModDir -Force | Out-Null
  $freshContainers | Copy-Item -Destination $GameModDir -Force
  Get-ChildItem $GameModDir | Select-Object Name, Length, LastWriteTime | Format-Table | Out-String | Write-Host
}

Write-Host "`nPIPELINE OK" -ForegroundColor Green
