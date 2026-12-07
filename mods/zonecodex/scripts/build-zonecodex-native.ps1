# Build ZoneCodexSave.asi, the optional save reader behind ZoneCodex's stash and blueprint
# counts. Runs the parser tests first. SaveExtractTool.exe is a developer check that decodes a save
# offline: SaveExtractTool.exe <Stalker2-Win64-Shipping.exe> <slot.sav> [CampaignsSave.sav]
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'

. "$PSScriptRoot\..\..\..\shared\scripts\paths.ps1"

$sourceDir = Join-Path $RepoRoot 'mods\zonecodex\native'
$outputDir = Join-Path $BuildDir 'zonecodex-native'
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"

if (-not (Test-Path $vswhere)) {
    throw 'Visual Studio C++ build tools are required.'
}

$visualStudioDir = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath

if (-not $visualStudioDir) {
    throw 'Install the Visual Studio x64 C++ tools.'
}

$vcvars = Join-Path $visualStudioDir 'VC\Auxiliary\Build\vcvars64.bat'
$compile = 'cl /nologo /std:c++20 /W4 /WX /O2 /MT /EHsc'
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null

# The compiler environment must remain in the same cmd.exe process as the build.
$commands = @(
    "call `"$vcvars`" >nul",
    "cd /d `"$outputDir`"",
    "$compile `"$sourceDir\SaveExtractTests.cpp`" /Fe:SaveExtractTests.exe",
    'SaveExtractTests.exe',
    "$compile `"$sourceDir\SaveExtractTool.cpp`" /Fe:SaveExtractTool.exe",
    "$compile /LD `"$sourceDir\ZoneCodexSave.cpp`" /link /OUT:ZoneCodexSave.asi"
)
& $env:ComSpec /d /c ($commands -join ' && ')

if ($LASTEXITCODE -ne 0) {
    throw 'ZoneCodexSave build or tests failed.'
}

Write-Host "Built $outputDir\ZoneCodexSave.asi. Install with .\deploy-zonecodex.ps1 (needs an ASI loader such as winhttp.dll)."
