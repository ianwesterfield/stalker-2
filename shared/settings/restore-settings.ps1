param(
    [string]$Snapshot = '2026-12-14-known-good',
    [switch]$Compare
)

$ErrorActionPreference = 'Stop'

$snapshotDir = Join-Path $PSScriptRoot $Snapshot
$configDir = Join-Path $env:LOCALAPPDATA 'Stalker2\Saved\Config\Windows'

if (-not (Test-Path $snapshotDir)) {
    throw "Snapshot not found: $snapshotDir"
}

$files = Get-ChildItem $snapshotDir -Filter '*.ini'

if ($Compare) {
    foreach ($file in $files) {
        $live = Join-Path $configDir $file.Name

        if (-not (Test-Path $live)) {
            Write-Host "$($file.Name): missing from the game config"
            continue
        }

        $diff = Compare-Object (Get-Content $file.FullName) (Get-Content $live)

        if ($diff) {
            Write-Host "$($file.Name): drifted (<= snapshot, => live)"
            $diff | ForEach-Object { Write-Host "  $($_.SideIndicator) $($_.InputObject)" }
        }
        else {
            Write-Host "$($file.Name): matches"
        }
    }

    return
}

if (Get-Process -Name 'Stalker2-Win64-Shipping' -ErrorAction SilentlyContinue) {
    throw 'Close the game first; it rewrites these files on exit.'
}

foreach ($file in $files) {
    Copy-Item $file.FullName (Join-Path $configDir $file.Name) -Force
    Write-Host "Restored $($file.Name)"
}
