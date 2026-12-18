# Panini Press — Nexus Mods listing

**Published page:** https://www.nexusmods.com/stalker2heartofchornobyl/mods/3575

Paste each block into its Nexus field as is. The description is BBCode; the changelog uses the
Nexus changelog editor's format. Images and video are the same as in [mod-io.md](mod-io.md).

**Version:** 1.0

**File:** `build\PaniniPress-1.0.zip` (the `PaniniPress` folder for `Stalker2\Content\Paks\~mods`).

## Description

```
[color=#bf9000][size=4][b]Description[/b][/size][/color]

Press the ultrawide stretch out of the Zone. Wide screens and wide FOVs stretch the edges of the view: a stalker at the side of the screen looks bigger and closer than he is. Panini Press turns on Unreal's Panini projection so the edges keep their natural size, without changing your field of view. Your hands, watch and weapon get their own distance and FOV so the projection doesn't squeeze them.

[color=#bf9000][size=4][b]Installation instructions[/b][/size][/color]

1. [b]In-game mod browser:[/b] If Panini Press is listed for your platform, install and enable it there. [b]Manual install on PC:[/b] Extract the `PaniniPress` folder from the ZIP into `Stalker2\Content\Paks\~mods` inside your game folder. Create `~mods` if it isn't there yet. Use one method, not both.
2. Load into the game.
3. Open [b]Options > Panini Press[/b] (the tab after Accessibility) to adjust it - on the title screen or in the pause menu.

[color=#bf9000][size=4][b]Settings[/b][/size][/color]

- [b]Enabled:[/b] Switches the whole mod on or off and keeps your values.
- [b]Panini weight:[/b] 0 is off, 0.45 is the default and 1 is full strength.
- [b]Hands distance:[/b] Pushes your hands and weapon away from the screen edges (default 1.5).
- [b]Hands FOV:[/b] A separate field of view for your hands and weapon (default 110, tuned for a 125-degree view). Lower it on a narrower view, or set 0 for the game's own.
- [b]FOV fade start / end, Binoculars fade start / end, Fade steps:[/b] How the projection eases off as the view narrows and as you raise the binoculars. Each row stops at the limit that keeps clear of an engine crash on very narrow views.

Your settings are kept in `%LOCALAPPDATA%\Stalker2\Saved\PaniniPress\settings.sav`, not in your game saves. Delete it to go back to the defaults.

[b][color=#bf9000][size=4]Known issues[/size][/color][/b]

- If you see ghost shadows around lamps, walls or fences with TSR, switch anti-aliasing to another method and back. DLSS DLAA at 100% with VSync on has been clean in my testing.
- If `Engine.ini` or another mod sets `r.LensDistortion.Panini.D`, remove it so only one thing controls the projection.
- The tab's text is English in every language. Gamepad bumpers and console are still untested.

[b][color=#bf9000][size=4]Plays nice with other mods[/size][/color][/b]

Panini Press doesn't replace any game files, and its tab sits happily beside other mods that add their own Options tab the same way, such as [b]Time Zone[/b].

[b][color=#bf9000][size=4]Open source[/size][/color][/b]

Panini Press is completely open source under the MIT license, so tinker away! [url=github.com/ianwesterfield/stalker-2]https://github.com/ianwesterfield/stalker-2/tree/main/mods/panini-press[/url]

- [b]Open the Blueprints yourself:[/b] Both Event Graphs (the mod and its settings tab) are generated as plain text you can paste right into Zone Kit. Then you can read them, poke at them, and build your own version.

- [b]Add a tab to your own mod:[/b] The README explains how a Blueprint mod can add its own tab to the game's Options screen - no mod manager needed.

[b][color=#bf9000][size=4]Requirements[/size][/color][/b]

Just S.T.A.L.K.E.R. 2. The settings menu is built in - you don't need S2MM, UE4SS, DLLs, or config edits.

[color=#bf9000][size=4][b]Shout outs[/b][/size][/color]

Thanks to GSC for Zone Kit. And to the folks making AI happen. For all its downsides (and I think largely mitigatable) my learning curve is drastically shortened while time with my family not so much!
```

## Changelog

```
- ### Version 1.0

- - Initial release
- - Unreal's Panini projection for wide views, with its own tab in the game's Options screen - no mod manager needed
- - Adjustable Panini weight, hands distance and hands FOV, plus the FOV and binoculars fades, each limited to a range that keeps the game from crashing
- - Works alongside other mods that add their own Options tab the same way, such as Time Zone
```
