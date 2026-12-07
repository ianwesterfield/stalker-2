# HolsteredDetector build pipeline: graph T3D + S2MM settings -> headless setup -> (pastes) -> verify -> cook -> deploy.
# Usage:
#   .\pipeline.ps1 -Setup          create plugin, GameFeatureData, S2MM settings actor + starter, Blueprint + variables;
#                                  open the copy window with the three pastes
#   .\pipeline.ps1 -Setup -Reset   same, but recreate BP_HolsteredDetector from scratch (to re-paste a changed graph)
#   (paste in Zone Kit with the copy window, following the steps -Setup prints; save; press Package once, which
#    writes the ModWorldSubsystemDataAsset the game needs to start the subsystems; close Zone Kit)
#   .\pipeline.ps1                 verify the pasted graphs compile, cook, deploy to the game
# Needs S2MM's kit package in <Zone Kit>\Stalker2\Mods\S2MM (from the S2MM Modder Toolkit download, ZoneKit\Mods\S2MM).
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
$ToolkitDir = Join-Path $ModRoot 'vendor\s2mm-toolkit'

$PluginName = 'HolsteredDetector'
$ZoneKit = 'C:\Program Files\Epic Games\STALKER2ZoneKit'
$Uproject = "$ZoneKit\Stalker2\Stalker2.uproject"
$EditorCmd = "$ZoneKit\Stalker2\Binaries\Win64\Stalker2ModEditor-Win64-Shipping-Cmd.exe"
$RunUAT = "$ZoneKit\Engine\Build\BatchFiles\RunUAT.bat"
$PluginDir = "$ZoneKit\Stalker2\Mods\$PluginName"
$PluginFile = "$PluginDir\$PluginName.uplugin"
$PluginMount = "$ZoneKit\Stalker2\Plugins\$PluginName"
$TemplateDir = "$ZoneKit\Stalker2\Mods\Test"
$TemplateMount = "$ZoneKit\Stalker2\Plugins\Test"
$S2MMDir = "$ZoneKit\Stalker2\Mods\S2MM"
$S2MMMount = "$ZoneKit\Stalker2\Plugins\S2MM"
$S2MMOutDir = "$PluginDir\S2MM\out"
$SettingsFile = "$PluginDir\S2MM\s2mm_settings.json"
$GraphFile = Join-Path $OutDir 'BP_HolsteredDetector_EventGraph.t3d'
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
  if (Get-Process -Name 'Stalker2ModEditor-Win64-Shipping' -ErrorAction SilentlyContinue) {
    Stop-Pipeline 'Zone Kit is open; save your work and close it first (headless runs and cooks read disk state)'
  }
}

function Assert-S2MMKit {
  if (-not (Test-Path "$S2MMDir\Content\Core\BP_S2MM_Manager.uasset")) {
    Stop-Pipeline "S2MM's kit package is missing: copy ZoneKit\Mods\S2MM from the S2MM Modder Toolkit download to $S2MMDir"
  }
}

function Write-PluginDescriptor([bool]$isExplicitlyLoaded) {
  # Same descriptor Zone Kit writes for game-feature mods (see Mods\Test\Test.uplugin), plus the S2MM
  # dependency s2mm_make.py adds. S2MM is never packed into the mod; without it the mod runs on defaults.
  $descriptor = [ordered]@{
    FileVersion                = 3
    Version                    = 2
    VersionName                = '1.1'
    FriendlyName               = 'Holstered Detector'
    Description                = 'Stow the detector without closing it (Mouse 5, or hold D-pad Down while stowing) and it keeps beeping for artifacts. Settings in S2MM.'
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
    Plugins                    = @([ordered]@{ Name = 'S2MM'; Enabled = $true })
  }
  $descriptor | ConvertTo-Json -Depth 4 | Set-Content $PluginFile -Encoding utf8
}

function Mount-AsPlugin([string]$sourceDir, [string]$mountDir, [string]$pluginFileName) {
  Copy-Item $sourceDir $mountDir -Recurse
  (Get-Content "$mountDir\$pluginFileName" -Raw) -replace '"ExplicitlyLoaded": true', '"ExplicitlyLoaded": false' |
  Set-Content "$mountDir\$pluginFileName"
}

function Invoke-EditorPython([string]$scriptName, [string]$logName, [string[]]$requiredSentinels) {
  # The commandlet only mounts non-explicit plugins under Plugins\, so mount the mod, S2MM and the GSC
  # template (for the GameFeatureData) there as ordinary plugins for the duration of the run.
  $log = Join-Path $OutDir $logName
  Write-PluginDescriptor $false
  New-Item -ItemType Junction -Path $PluginMount -Target $PluginDir | Out-Null
  Mount-AsPlugin $TemplateDir $TemplateMount 'Test.uplugin'
  Mount-AsPlugin $S2MMDir $S2MMMount 'S2MM.uplugin'
  $env:S2MM_SETTINGS = $SettingsFile
  $env:S2MM_TOOLKIT = $ToolkitDir

  try {
    & $EditorCmd $Uproject -run=pythonscript -script="$($EditorDir.Replace('\', '/'))/$scriptName" -stdout -FullStdOutLogOutput `
      -unattended -nopause -nosplash *> $log
  }
  finally {
    cmd /c rmdir $PluginMount
    Remove-Item $TemplateMount, $S2MMMount -Recurse -Force
    Write-PluginDescriptor $true
  }

  Select-String -Path $log -Pattern 'SETUP |VERIFY |\[S2MM make\]|LogBlueprint: (Error|Warning)|\[Compiler\]' | ForEach-Object Line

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

Write-Stage 'GRAPH T3D + S2MM SETTINGS'
python "$EditorDir\build_graph.py" $GraphFile
if ($LASTEXITCODE -ne 0) { Stop-Pipeline 'build_graph.py failed' }
python "$EditorDir\build_settings.py" $SettingsFile
if ($LASTEXITCODE -ne 0) { Stop-Pipeline 'build_settings.py failed' }
python "$ToolkitDir\lib\s2mm_settings.py" check $SettingsFile
if ($LASTEXITCODE -ne 0) { Stop-Pipeline 'S2MM settings check failed' }

if ($Setup) {
  Write-Stage 'HEADLESS SETUP'
  Assert-EditorClosed
  Assert-S2MMKit
  New-Item -ItemType Directory -Path "$PluginDir\Content" -Force | Out-Null

  if ($Reset) {
    Remove-Item "$PluginDir\Content\BP_HolsteredDetector.uasset" -ErrorAction SilentlyContinue
    Write-Host 'Removed BP_HolsteredDetector for a clean re-create.'
  }

  Invoke-EditorPython 'setup_mod.py' 'setup.log' @('SETUP S2MM_MADE', 'SETUP TICK_ENABLED True', 'SETUP SAVE_DATA_ENABLED True', 'SETUP DEFAULTS_SET', 'SETUP DONE')

  # The toolkit's copy window offers its two pastes; add BP_HolsteredDetector's graph as the third.
  Copy-Item $GraphFile "$S2MMOutDir\paste_detector.txt" -Force
  $copyWindow = "$S2MMOutDir\copy_window.ps1"
  $detectorItem = '    @("3  Detector         BP_HolsteredDetector > Event Graph", "paste_detector.txt", "Event On Tick + Sequence")'
  (Get-Content $copyWindow -Raw) -replace '(start ticking"\))', "`$1,`r`n$detectorItem" | Set-Content $copyWindow -Encoding utf8
  Start-Process "$S2MMOutDir\copy_window.cmd"

  Write-Host "`nCopy window opened (always on top). In Zone Kit, with the $PluginName mod selected:" -ForegroundColor Yellow
  Write-Host '  1. Ctrl+P > BP_S2MM_Manager (loads S2MM so the pastes resolve; leave it open, do not change it).' -ForegroundColor Yellow
  Write-Host '  2. Ctrl+P > BP_HolsteredDetector_S2MM > Event Graph: Ctrl+A, Delete, Copy 1, Ctrl+V, Compile, Save.' -ForegroundColor Yellow
  Write-Host '  3. Ctrl+P > BP_HolsteredDetector_S2MMSubsystem > Event Graph: Ctrl+A, Delete, Copy 2, Ctrl+V, Compile, Save.' -ForegroundColor Yellow
  Write-Host '  4. Ctrl+P > BP_HolsteredDetector > Event Graph: Ctrl+A, Delete, Copy 3, Ctrl+V, Compile, Save.' -ForegroundColor Yellow
  Write-Host '  5. File > Save All, then press Package once (it writes the data asset that makes the game start the' -ForegroundColor Yellow
  Write-Host '     subsystems; only needed again if a subsystem Blueprint is added or renamed).' -ForegroundColor Yellow
  Write-Host '  6. Close Zone Kit, then run .\pipeline.ps1 to verify, cook and deploy.' -ForegroundColor Yellow
  exit 0
}

if (-not $SkipVerify) {
  Write-Stage 'VERIFY BLUEPRINTS'
  Assert-EditorClosed
  Assert-S2MMKit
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

  $packages -notlike '*_WorldSubsystemData' | Set-Content "$classifierDir\NewPackages.txt"
  $registrationPackages | Set-Content "$classifierDir\OverridePackages.txt"
  & $RunUAT GSCCookMod "-Project=$Uproject" "-PluginPath=$PluginFile" "-PackageClassifierOutputDir=$classifierDir" `
    -TargetPlatform=Win64 -nocompile -nocompileuat "-unrealexe=$EditorCmd" *> $cookLog
  if ($LASTEXITCODE -ne 0) { Stop-Pipeline "cook exit $LASTEXITCODE (see $cookLog)" }

  $cookErrors = Select-String -Path $cookLog -Pattern 'LogBlueprint: Error|Error: .*BP_HolsteredDetector'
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
