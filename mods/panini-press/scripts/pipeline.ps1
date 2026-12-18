[CmdletBinding()]
param(
    [switch]$Setup,
    [switch]$SkipDeploy
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\..\..\shared\scripts\paths.ps1"

$plugin = 'PaniniPress'
$editorDir = Join-Path (Split-Path $PSScriptRoot -Parent) 'editor'
$out = Join-Path $BuildDir 'panini-press'
$zoneKit = 'C:\Program Files\Epic Games\STALKER2ZoneKit'
$project = Join-Path $zoneKit 'Stalker2'
$uproject = Join-Path $project 'Stalker2.uproject'
$editor = Join-Path $project 'Binaries\Win64\Stalker2ModEditor-Win64-Shipping-Cmd.exe'
$mods = Join-Path $project 'Mods'
$pluginDir = Join-Path $mods $plugin
$descriptor = Join-Path $pluginDir "$plugin.uplugin"
$content = Join-Path $pluginDir 'Content'
$graph = Join-Path $out 'BP_PaniniPress_EventGraph.t3d'
$optionsGraph = Join-Path $out 'WBP_PaniniPress_Options_EventGraph.t3d'

function Write-Descriptor([bool]$explicit) {
    [ordered]@{
        FileVersion = 3
        Version = 1
        VersionName = '1.0'
        FriendlyName = 'Panini Press'
        Description = 'Presses the stretch out of the edges of a wide view. Settings on its own tab in Options.'
        Category = 'Game Features'
        CreatedBy = 'Ian Westerfield'
        EnabledByDefault = $true
        CanContainContent = $true
        ExplicitlyLoaded = $explicit
        BuiltInInitialFeatureState = 'Registered'
        Mod = $true
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $descriptor -Encoding utf8NoBOM
}

function Invoke-EditorStage([string]$stage) {
    $PSNativeCommandUseErrorActionPreference = $false
    $mountRoot = Join-Path $project 'Plugins'
    $mountNames = $plugin, 'Test'
    $mounts = [System.Collections.Generic.List[string]]::new()
    $log = Join-Path $out "$($stage.ToLowerInvariant()).log"
    $scriptFile = Join-Path $editorDir 'zonekit.py'

    foreach ($name in $mountNames) {
        $mount = Join-Path $mountRoot $name

        if (Test-Path -LiteralPath $mount) {
            throw "Cannot mount ${name}: $mount already exists; left it untouched."
        }
    }

    try {
        # Commandlets only discover non-explicit plugins under Plugins, unlike the GUI.
        Write-Descriptor $false

        foreach ($name in $mountNames) {
            $mount = Join-Path $mountRoot $name
            $source = Join-Path $mods $name
            $mounts.Add($mount)

            if ($name -eq $plugin) {
                New-Item -ItemType Junction -Path $mount -Target $source | Out-Null
                continue
            }

            Copy-Item -LiteralPath $source -Destination $mount -Recurse
            $dependencyDescriptor = Join-Path $mount "$name.uplugin"
            (Get-Content -LiteralPath $dependencyDescriptor -Raw) -replace '("ExplicitlyLoaded"\s*:\s*)true', '${1}false' |
                Set-Content -LiteralPath $dependencyDescriptor -Encoding utf8NoBOM
        }

        $env:PANINI_PRESS_STAGE = $stage
        & $editor $uproject -run=pythonscript "-script=$scriptFile" -stdout -FullStdOutLogOutput -unattended -nopause -nosplash *> $log
    }
    finally {
        Write-Descriptor $true

        foreach ($mount in $mounts) {
            if (Test-Path -LiteralPath $mount) {
                if ($mount -eq (Join-Path $mountRoot $plugin)) {
                    [IO.Directory]::Delete($mount)
                }
                else {
                    Remove-Item -LiteralPath $mount -Recurse
                }
            }
        }
    }

    $errors = Select-String -LiteralPath $log -Pattern 'Python script executed with errors|LogPython: Error|LogBlueprint: Error|\[Compiler\].*Error'

    if ($errors -or -not (Select-String -LiteralPath $log -SimpleMatch "PANINI_PRESS $stage DONE" -Quiet)) {
        $errors | Select-Object -First 10 | ForEach-Object Line | Write-Host
        throw "Zone Kit $stage failed; see $log"
    }

    Write-Host "Zone Kit $stage passed ($log)"
}

if (Get-Process -Name 'Stalker2ModEditor-Win64-Shipping','Stalker2ModEditor-Win64-Shipping-Cmd' -ErrorAction SilentlyContinue) {
    throw 'Close Zone Kit before running the pipeline.'
}

if (-not (Test-Path -LiteralPath $editor)) {
    throw "Zone Kit commandlet not found: $editor"
}

if ($Setup) {
    New-Item -ItemType Directory -Path $content -Force | Out-Null
    python (Join-Path $editorDir 'build_graph.py') $graph $optionsGraph

    if ($LASTEXITCODE -ne 0) {
        throw 'Panini Press graph generation failed.'
    }

    Invoke-EditorStage 'SETUP'

    Write-Host "Copy window: $(Join-Path $PSScriptRoot 'copy_window.cmd')"
    Write-Host 'Open Zone Kit and select PaniniPress.'
    Write-Host 'Replace the Event Graph in WBP_PaniniPress_Options (Graph tab) and in BP_PaniniPress (copies 1 and 2).'
    # Package writes the subsystem registration in its first seconds; the cook it then starts is
    # one this pipeline repeats anyway, so it is only worth pressing when there is no registration.
    if (Get-ChildItem -LiteralPath $content -Filter '*_WorldSubsystemData.uasset') {
        Write-Host 'Compile and save each, close Zone Kit, then run pipeline.ps1 again. Package is not needed.'
    }
    else {
        Write-Host 'Compile and save each. Press Package once; you can cancel it once the progress bar appears.'
        Write-Host 'Close Zone Kit, then run pipeline.ps1 again.'
    }

    return
}

if (-not (Test-Path -LiteralPath $descriptor)) {
    throw 'Run pipeline.ps1 -Setup first.'
}

Invoke-EditorStage 'VERIFY'

$classifier = Join-Path $out 'classifier'
New-Item -ItemType Directory -Path $classifier -Force | Out-Null
$packages = Get-ChildItem -LiteralPath $content -Recurse -Filter *.uasset -File | ForEach-Object {
    "/$plugin/" + [IO.Path]::GetRelativePath($content, $_.FullName).Replace('\', '/') -replace '\.uasset$'
}
$registration = @($packages -like '*_WorldSubsystemData')

if ($registration.Count -ne 1) {
    throw 'Expected one _WorldSubsystemData asset. Select PaniniPress in Zone Kit and press Package.'
}

$packages -notlike '*_WorldSubsystemData' | Set-Content -LiteralPath (Join-Path $classifier 'NewPackages.txt')
$registration | Set-Content -LiteralPath (Join-Path $classifier 'OverridePackages.txt')
$cookLog = Join-Path $out 'cook.log'
$cookStart = Get-Date
$runUat = Join-Path $zoneKit 'Engine\Build\BatchFiles\RunUAT.bat'
& $runUat GSCCookMod "-Project=$uproject" "-PluginPath=$descriptor" "-PackageClassifierOutputDir=$classifier" `
    -TargetPlatform=Win64 -nocompile -nocompileuat "-unrealexe=$editor" *> $cookLog

if ($LASTEXITCODE -ne 0 -or (Select-String -LiteralPath $cookLog -Pattern 'LogBlueprint: Error|\[Compiler\].*Error' -Quiet)) {
    throw "Panini Press cook failed; see $cookLog"
}

$staging = Join-Path $project "SavedMods\Staged\$plugin\Windows"
$containers = @(Get-ChildItem -LiteralPath $staging -Recurse -File |
    Where-Object { $_.Extension -in '.pak', '.utoc', '.ucas' -and $_.LastWriteTime -ge $cookStart })
$expectedNames = @(foreach ($category in 'NewContent', 'OverrideContent') {
    foreach ($extension in 'pak', 'utoc', 'ucas') {
        "${plugin}Stalker2-Windows-${category}.${extension}"
    }
})

if ($containers.Count -ne $expectedNames.Count -or (Compare-Object $expectedNames @($containers.Name))) {
    throw "Expected fresh NewContent and OverrideContent container triplets under $staging."
}

# A pin that lost its link when a graph was pasted compiles without complaint, so the limits
# that keep the Panini pass off a narrow view are read back from the cooked subsystem itself.
$cookedContent = Join-Path $project "SavedMods\Cooked\$plugin\Windows\NewContent\Windows\Stalker2\Mods\$plugin\Content"
$cookedSubsystem = Get-Item -LiteralPath (Join-Path $cookedContent 'BP_PaniniPress.uexp') -ErrorAction SilentlyContinue

if (-not $cookedSubsystem -or $cookedSubsystem.LastWriteTime -lt $cookStart) {
    throw "No freshly cooked BP_PaniniPress under $cookedContent to check."
}

python (Join-Path $editorDir 'cooked_caps.py') $cookedContent

if ($LASTEXITCODE -ne 0) {
    throw 'The cooked subsystem does not hold every setting within its range; not deployed.'
}

if (-not $SkipDeploy) {
    if (Get-Process -Name 'Stalker2-Win64-Shipping' -ErrorAction SilentlyContinue) {
        throw 'Close S.T.A.L.K.E.R. 2 before deploying Panini Press.'
    }

    $destination = Join-Path $ModsDir $plugin
    New-Item -ItemType Directory -Path $destination -Force | Out-Null

    foreach ($container in $containers) {
        $installed = Join-Path $destination $container.Name
        Copy-Item -LiteralPath $container.FullName -Destination $installed -Force

        if ((Get-FileHash -LiteralPath $installed).Hash -ne (Get-FileHash -LiteralPath $container.FullName).Hash) {
            throw "Deployed container does not match the cook: $installed"
        }
    }

    Write-Host "Panini Press deployed to $destination"
}

Write-Host "Cooked Panini Press: $staging"
