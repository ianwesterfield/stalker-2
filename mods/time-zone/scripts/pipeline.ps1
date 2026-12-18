# Time Zone build pipeline: graph T3D -> headless setup -> (pastes) -> verify -> cook -> deploy.
# Usage:
#   .\pipeline.ps1 -Setup          create the plugin, Time Zone menu assets, and Blueprints; open the copy window
#   .\pipeline.ps1 -Setup -Reset   same, but recreate BP_TimeZone from scratch (required for the S2MM cutover)
#   (paste both graphs in Zone Kit; save; press Package once to update subsystem registration)
#   .\pipeline.ps1                 verify the pasted graphs compile, cook, deploy to the game
#   .\pipeline.ps1 -Curves         re-import only the sun curves and palette sets; Blueprints stay untouched
# Commandlet exit codes are unreliable (boot noise), so every editor stage gates on log sentinels.
[CmdletBinding()]
param(
  [switch]$Setup,
  [switch]$Reset,
  [switch]$Curves,
  [switch]$SkipVerify,
  [switch]$SkipCook,
  [switch]$SkipDeploy
)

$ErrorActionPreference = 'Stop'
$ModRoot = Split-Path $PSScriptRoot -Parent
$EditorDir = Join-Path $ModRoot 'editor'
$OutDir = Join-Path $ModRoot 'out'

$PluginName = 'TimeZone'
$ZoneKit = 'C:\Program Files\Epic Games\STALKER2ZoneKit'
$Uproject = "$ZoneKit\Stalker2\Stalker2.uproject"
$EditorCmd = "$ZoneKit\Stalker2\Binaries\Win64\Stalker2ModEditor-Win64-Shipping-Cmd.exe"
$RunUAT = "$ZoneKit\Engine\Build\BatchFiles\RunUAT.bat"
$PluginDir = "$ZoneKit\Stalker2\Mods\$PluginName"
$PluginFile = "$PluginDir\$PluginName.uplugin"
$PluginMount = "$ZoneKit\Stalker2\Plugins\$PluginName"
$TemplateDir = "$ZoneKit\Stalker2\Mods\Test"
$TemplateMount = "$ZoneKit\Stalker2\Plugins\Test"
$GraphFile = Join-Path $OutDir 'BP_TimeZone_EventGraph.t3d'
$OptionsGraphFile = Join-Path $OutDir 'WBP_TimeZone_Options_EventGraph.t3d'
$StagedDir = "$ZoneKit\Stalker2\SavedMods\Staged\$PluginName\Windows"
$GamePaksDir = "C:\Program Files (x86)\Steam\steamapps\common\S.T.A.L.K.E.R. 2 Heart of Chornobyl\Stalker2\Content\Paks"
$GameModDir = "$GamePaksDir\~mods\$PluginName"

function Write-Stage([string]$name) {
  Write-Host "`n=== $name ===" -ForegroundColor Cyan
}

function Stop-Pipeline([string]$message) {
  Write-Host "PIPELINE FAILED: $message" -ForegroundColor Red
  exit 1
}

function Assert-EditorClosed {
  if (Get-Process -Name 'Stalker2ModEditor-Win64-Shipping','Stalker2ModEditor-Win64-Shipping-Cmd' -ErrorAction SilentlyContinue) {
    Stop-Pipeline 'Zone Kit is open; save your work and close it first (headless runs and cooks read disk state)'
  }
}

function Write-PluginDescriptor([bool]$isExplicitlyLoaded) {
  # Same descriptor Zone Kit writes for game-feature mods (see Mods\Test\Test.uplugin).
  $descriptor = [ordered]@{
    FileVersion                = 3
    Version                    = 2
    VersionName                = '1.1'
    FriendlyName               = 'Time Zone'
    Description                = 'Syncs the Zone clock to real time and follows seasonal daylight. Settings on its own tab in Options.'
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

function Mount-AsPlugin([string]$sourceDir, [string]$mountDir, [string]$pluginFileName) {
  Copy-Item $sourceDir $mountDir -Recurse
  (Get-Content "$mountDir\$pluginFileName" -Raw) -replace '"ExplicitlyLoaded": true', '"ExplicitlyLoaded": false' |
  Set-Content "$mountDir\$pluginFileName"
}

function Invoke-EditorPython([string]$scriptName, [string]$logName, [string[]]$requiredSentinels) {
  # The commandlet only mounts non-explicit plugins under Plugins\, so mount the mod and GSC template
  # (for the GameFeatureData) there as ordinary plugins for the duration of the run.
  $log = Join-Path $OutDir $logName
  Write-PluginDescriptor $false
  New-Item -ItemType Junction -Path $PluginMount -Target $PluginDir | Out-Null
  Mount-AsPlugin $TemplateDir $TemplateMount 'Test.uplugin'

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

  foreach ($sentinel in $requiredSentinels) {
    if (-not (Select-String -Path $log -Pattern $sentinel -SimpleMatch -Quiet)) {
      Stop-Pipeline "missing '$sentinel' (see $log)"
    }
  }
}

New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

Write-Stage 'GRAPH T3D'
python "$EditorDir\build_graph.py" $GraphFile $OptionsGraphFile
if ($LASTEXITCODE -ne 0) { Stop-Pipeline 'build_graph.py failed' }

if ($Setup) {
  Write-Stage 'HEADLESS SETUP'

  $legacyAssets = @(Get-ChildItem "$PluginDir\Content\S2MM" -Recurse -Filter *.uasset -File -ErrorAction SilentlyContinue)

  if (-not $Reset -and $legacyAssets.Count -gt 0) {
    Stop-Pipeline 'Legacy S2MM assets are present; run .\pipeline.ps1 -Setup -Reset to recreate the runtime Blueprint cleanly'
  }

  Assert-EditorClosed
  New-Item -ItemType Directory -Path "$PluginDir\Content" -Force | Out-Null

  if ($Reset) {
    Remove-Item "$PluginDir\Content\BP_TimeZone.uasset" -ErrorAction SilentlyContinue
    Write-Host 'Removed BP_TimeZone for a clean re-create.'
  }

  Invoke-EditorPython 'setup_mod.py' 'setup.log' @('SETUP LEGACY_S2MM_ASSETS_REMOVED', 'SETUP SUN_CURVES', 'SETUP PALETTE ', 'SETUP TICK_ENABLED True', 'SETUP DEFAULTS_SET', 'SETUP DONE')
  Start-Process (Join-Path $PSScriptRoot 'copy_window.cmd')

  Write-Host "`nCopy window opened (always on top). In Zone Kit, with the $PluginName mod selected:" -ForegroundColor Yellow
  Write-Host '  1. Open WBP_TimeZone_Options and paste Copy 1 into its Graph tab; compile and save.' -ForegroundColor Yellow
  Write-Host '  2. Open BP_TimeZone and paste Copy 2 into its Event Graph; compile and save.' -ForegroundColor Yellow
  Write-Host '  3. File > Save All, then press Package once to update subsystem registration.' -ForegroundColor Yellow
  Write-Host '  4. Close Zone Kit, then run .\pipeline.ps1 to verify, cook and deploy.' -ForegroundColor Yellow
  exit 0
}

if ($Curves) {
  Write-Stage 'RE-IMPORT CURVES'
  Assert-EditorClosed
  $env:TIMEZONE_SETUP_SCOPE = 'curves'
  Invoke-EditorPython 'setup_mod.py' 'curves.log' @('SETUP SUN_CURVES', 'SETUP PALETTE ', 'SETUP CURVES_DONE')
  Remove-Item Env:TIMEZONE_SETUP_SCOPE
}

if (-not $SkipVerify) {
  Write-Stage 'VERIFY BLUEPRINTS'
  Assert-EditorClosed
  Invoke-EditorPython 'verify_mod.py' 'verify.log' @('VERIFY COMPILED_CLEAN', 'VERIFY DONE')
}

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

  # The palette sets and sun curves are ordinary new content: nothing overrides a vanilla asset.
  $overridePackages = @($packages | Where-Object { $_ -like '*_WorldSubsystemData' })
  $packages | Where-Object { $_ -notin $overridePackages } | Set-Content "$classifierDir\NewPackages.txt"
  $overridePackages | Set-Content "$classifierDir\OverridePackages.txt"
  & $RunUAT GSCCookMod "-Project=$Uproject" "-PluginPath=$PluginFile" "-PackageClassifierOutputDir=$classifierDir" `
    -TargetPlatform=Win64 -nocompile -nocompileuat "-unrealexe=$EditorCmd" *> $cookLog
  if ($LASTEXITCODE -ne 0) { Stop-Pipeline "cook exit $LASTEXITCODE (see $cookLog)" }

  $cookErrors = Select-String -Path $cookLog -Pattern 'LogBlueprint: Error|Error: .*BP_TimeZone'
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
