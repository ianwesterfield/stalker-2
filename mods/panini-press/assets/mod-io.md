# Panini Press — mod.io listing

Logo: [logo.png](logo.png) (1536×864, 16:9). Header: [header-1300x372.png](header-1300x372.png).
Gallery: [gallery-1920x1080.png](gallery-1920x1080.png),
[edge comparison](edge-comparison/panini-press-edge-comparison.png),
[pan sequence](pan-sequence/panini-press-pan-sequence.png) and [mod.mp4](mod.mp4). All the
images are built by `shared/tools/key_art.py`; the key art from [source/key-art.png](source/key-art.png).

**Name:** Panini Press

**Version string:** 1.0

**Changelog:**

- 1.0 — Initial release.
  - Unreal's Panini projection for wide views, with its own tab in the vanilla Options screen.
    No mod manager is needed.
  - Panini weight, hands distance and hands FOV, plus the FOV and binoculars fades, are all
    adjustable. Each is limited to a range that keeps the game from crashing.
  - Works alongside other mods that add their own Options tab the same way, such as Time Zone.

**Release check:** Smoke-test a clean PC install from the 1.0 ZIP: the tab after Accessibility
on the title screen and in the pause menu, beside Time Zone in both tab orders, and settings
persistence. Console is untested.

## Summary (≤ 250 characters)

Press the ultrawide stretch out of the Zone. Panini Press uses Unreal's Panini projection so
the edges of a wide view stop ballooning, with its own Options tab to dial in the strength and
your hands.

## Description

Wide screens and wide FOVs stretch the edges of the view: a stalker at the side of the screen
looks bigger and closer than he is. Panini Press turns on Unreal's Panini projection so the edges
keep their natural size, without changing your field of view. Your hands, watch and weapon get
their own distance and FOV so the projection doesn't squeeze them.

## Installation instructions

1. **In-game mod browser:** If Panini Press is listed for your platform, install and enable it
   there. **Manual install on PC:** Extract the `PaniniPress` folder from the ZIP into
   `Stalker2\Content\Paks\~mods` inside your game folder. Create `~mods` if it isn't there yet.
   Use one method, not both.
2. Load into the game.
3. Open **Options > Panini Press** to adjust it.

## Settings

- **Enabled:** switches the whole mod on or off and keeps your values.
- **Panini weight:** `0` is off, `0.45` is the default and `1` is full strength.
- **Hands distance:** pushes your hands and weapon away from the screen edges (`1.5`).
- **Hands FOV:** a separate field of view for your hands and weapon (`110`, tuned for a
  125-degree view). Lower it on a narrower view, or set `0` for the game's own.
- **FOV fade start / end, Binoculars fade start / end, Fade steps:** how the projection eases
  off as the view narrows and as you raise the binoculars. Each row stops at the limit that keeps
  clear of an engine crash on very narrow views.

Settings are kept in `%LOCALAPPDATA%\Stalker2\Saved\PaniniPress\settings.sav`, not in your game
saves. Delete it to return to the defaults.

## Known issues

- If you see ghost shadows around lamps, walls or fences with TSR, switch anti-aliasing to
  another method and back. DLSS DLAA at 100% with VSync on has been clean in testing.
- If `Engine.ini` or another mod sets `r.LensDistortion.Panini.D`, remove it so only one thing
  controls the projection.
- The tab's text is English in every language. Gamepad bumpers and consoles are untested.

## Open source

Panini Press is open source under the MIT license:
[github.com/ianwesterfield/stalker-2](https://github.com/ianwesterfield/stalker-2/tree/main/mods/panini-press).
Both Event Graphs are generated as plain text you can paste into Zone Kit, and the README
explains how a Blueprint mod can add its own Options tab.

## Requirements

Just S.T.A.L.K.E.R. 2. No S2MM, UE4SS, DLLs or config edits.
