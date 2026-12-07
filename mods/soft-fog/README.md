# SoftFog

A local UE4SS companion for PointOfNoReturn - Fog of War. It forces the mod's
existing soft mode and adjusts its `FogBrightness` and `FogDesaturate` material
parameters, without MCM or a keybinding. Brightness starts at `1.0` (material default
`0.35`); desaturation starts at `0.1` (material default `0.8`). These are material controls,
not opacity percentages. Less desaturation is intended to retain more map color
under the fog mask; test the result in-game.

It does not enable disabled fog, change reveal radius, clear exploration, edit
MCM settings, or overwrite the original mod. The mod's overlay uses a masked
material rather than conventional alpha transparency; adjusting its existing
tint is not the same as adding an opacity slider.

## Install and remove

Close the game, then run from the repository root:

```powershell
.\mods\soft-fog\scripts\deploy-soft-fog.ps1
```

Launch the game, load a save, and open the PDA map. No MCM interaction is needed.
Look for `[SoftFog] FogBrightness applied` in the installed UE4SS log.

## Adjust while playing

Edit `Stalker2\Binaries\Win64\ue4ss\Mods\SoftFog\fog-brightness.txt` or
`fog-desaturate.txt` in the game installation. Enter a number from `0` to `1`, or
`original` to restore that material parameter's initial value. Save the file;
SoftFog checks it once per second and verifies the live value. Higher brightness
and lower desaturation are intended to make the fog layer less heavy. The deploy
script preserves existing settings.

`fog-tint.txt` controls the original mod setting. Its default is `original`
(normally `0.3`); setting a number forces that custom tint. The regular soft
mode can be restored by setting the file to `original`.

The controller is checked on the game thread once per second. A lost controller
is rediscovered at most once every five seconds. A native post-hook applies
brightness after `K2_CopyMaterialInstanceParameters` copies settings onto the
fog overlay. It ignores other materials and disabled fog. Material baselines
are tracked by native address, not the identity of temporary Lua wrappers.
Look for `material-copy post-hook registered` and, when a reset is corrected,
`material-copy fog correction active` in the UE4SS log.

If another setting reapplies solid fog, the companion reapplies soft mode.
An invalid or unreadable settings
file is logged and leaves the current fog state intact until corrected. A failed
material update restores the previous controller settings and stops the
companion; a failed rollback is also logged.

To undo, close the game and run:

```powershell
.\mods\soft-fog\scripts\deploy-soft-fog.ps1 -Remove
```

Removal deletes the SoftFog folder, including all setting files. The original
mod controls its fog mode and material again on the next launch.

Requires the original Fog of War mod and the existing UE4SS runtime.
Mock regression tests cover live changes, restoration, disabled fog, invalid
settings, controller replacement, native material identity, map-sync resets,
material readback, and failure rollback. The in-game visual effect of reduced
desaturation still needs confirmation.
