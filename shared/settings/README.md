# Graphics settings snapshots

Copies of the game's graphics config files from
`%LOCALAPPDATA%\Stalker2\Saved\Config\Windows`. Use them if the settings drift after a game update
or a mod change.

## 2026-12-14-known-good

Tested with Panini Press at weight 0.5 on a 3440×1440 monitor at 60 Hz with no variable refresh.
There was no tearing, no Panini ghosting, and the image was sharp without jaggies.

| Setting | Value |
|---|---|
| Upscaler / AA | DLSS, DLAA, 100%, sharpness 0, ray reconstruction off |
| Frame generation | Off |
| Low latency | Reflex On (not Boost) |
| Display mode | Fullscreen (exclusive), 3440×1440 |
| VSync | On |
| Frame rate limit | 60 |
| Quality presets | All 3 (Epic) |

Known crash (2026-12-14, once, about 6 minutes in, leaning with binoculars raised): `Attempt to
create zero-sized buffer 'VirtualTexture_FeedbackBuffer'`. It's an engine render-thread assert.
If it repeats with binoculars, retest with Panini weight 0 to rule the mod in or out.

It repeated six times on 2026-12-17, each time with the binoculars. It is not these settings:
with the Panini weight on, the engine divides by zero for a view as narrow as the binoculars'
zoom on a screen this wide. Panini Press now eases the weight off before the view gets narrow.
See [the crash notes](../docs/modding-notes.md#crash-when-raising-the-binoculars).

Restoring the snapshot does not change the display mode: the game keeps that itself and rewrites
`FullscreenMode` on launch, so set it in the game's display options.

## Check or restore

```powershell
# Show what drifted
.\restore-settings.ps1 -Compare

# Restore (close the game first)
.\restore-settings.ps1
```
