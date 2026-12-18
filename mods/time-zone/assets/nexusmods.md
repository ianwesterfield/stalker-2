# Time Zone — Nexus Mods listing

Paste each block into its Nexus field as is. The description is BBCode; the changelog uses the
Nexus changelog editor's format. Images are the same as in [mod-io.md](mod-io.md).

**Version:** 1.2

**File:** `build\TimeZone-1.2.zip` (the `TimeZone` folder for `Stalker2\Content\Paks\~mods`).

## Description

```
[color=#bf9000][size=4][b]Description[/b][/size][/color]

The Zone has its own time, and you have yours. Time Zone puts the PDA and sky on your schedule - and keeps the daylight honest, too. If it's getting late where you are, it's getting late in the Zone. If it's December, the sun sets mid-afternoon the way it really does at Chornobyl. The anomalies, sadly, still don't care what time it is.

[color=#bf9000][size=4][b]New in 1.2[/b][/size][/color]

- [b]Built-in settings menu:[/b] Time Zone now has its own tab in the game's Options screen, right after Accessibility - on the title screen and in the pause menu. S2MM and other mods are no longer needed.
- [b]Finer latitude and longitude:[/b] Native sliders in 0.1° steps.
- [b]Settings stay on your PC:[/b] Your choices are saved in Time Zone's own settings file, not in your game saves.
- [b]Heads-up when upgrading:[/b] Values you set in S2MM don't carry over, so set your preferences again in the new tab.

[color=#bf9000][size=4][b]New in 1.1[/b][/size][/color]

- [b]Real dusk and dawn:[/b] The Zone now keeps the real season's hours. In December the sun sets mid-afternoon like it should; in June it lingers past 21:00. It's all real solar math, checked against US Naval Observatory data.
- [b]Real sun arc:[/b] The sun itself follows the season too - low winter arcs, high summer ones, rising and setting where it really does.
- [b]Year-round sky colors:[/b] The light, fog and sky colors now turn with the real sunrise and sunset, instead of sticking to the game's fixed summer hours.
- [b]Your latitude and longitude:[/b] Set your latitude and dusk and dawn land roughly when your own sky does. Add your longitude and the Zone runs on your true solar time, daylight saving included - the sun sets on your PDA within a few minutes of the one outside your window!
- [b]Link sun to time source:[/b] Keep the Zone authentic (default), or turn it off to run Kyiv time on the PDA with your own sky's light schedule.
- [b]Buttery clock:[/b] Time corrections now happen every frame instead of every second - no more PDA minute-flicker, and the sun and moon glide instead of hopping.

[color=#bf9000][size=4][b]Installation instructions[/b][/size][/color]

1. [b]In-game mod browser:[/b] If Time Zone is listed for your platform, install and enable it there. [b]Manual install on PC:[/b] Extract the `TimeZone` folder from the ZIP into `Stalker2\Content\Paks\~mods` inside your game folder. Create `~mods` if it isn't there yet. Use one method, not both. If you're upgrading, replace the old Time Zone instead of keeping both.
2. Load into the game. It'll pick up your device's local time automatically.
3. Open [b]Options > Time Zone[/b] (the tab after Accessibility) to change the time source, latitude, longitude or sun link.

Switch the time source to [b]Game[/b] before uninstalling.

[color=#bf9000][size=4][b]Main features[/b][/size][/color]

- [b]Local (default):[/b] The PDA and sky follow your device's local time, with dusk and dawn worked out for your latitude (the default is the Zone itself). Add your longitude and it follows your true solar time. Without one it assumes standard time in the middle of your time zone, so on daylight saving the sky runs about an hour early.
- [b]Chornobyl: [/b]Switch to Kyiv time, including daylight saving, with dusk and dawn at the Zone's real coordinates.
- [b]Game:[/b] Hand the clock, the sun and the sky colors back to the Zone (or to another time-of-day mod).

Only the PDA clock and sky sync. The game still keeps its own time behind the scenes, so NPC routines may not match what you see on the PDA. I've tested it on PC through sleep, anomalies, a walk from the Cordon to Zalissya, and a guide trip to Pripyat. Console is still untested.

[b][color=#bf9000][size=4]Roadmap[/size][/color][/b]

[b]    - True-to-life light color:[/b] The sun now sets when yours does, but the Zone's golden hour still shows up a little early - soon the color of the light will follow how high the sun really is!

[b][color=#bf9000][size=4]A note on latitude and longitude[/size][/color][/b]

Your latitude and longitude stay in Time Zone's settings file on your PC - they're not stored in your game saves, so sharing a save doesn't share them. You don't need to be exact! Whole degrees are plenty - that only moves your sunset by a few minutes. Rather not set them? Leave both at their defaults and the mod uses the Zone's latitude and the middle of your time zone.

[b][color=#bf9000][size=4]Sky colors and weather mods[/size][/color][/b]

On Local and Chornobyl, Time Zone points the game's weather at its own re-timed copies of the vanilla color curves, so a weather mod's changes to those curves get bypassed. Switch to [b]Game[/b] to hand the colors back. Time Zone doesn't replace any game files, so removing it gives you the vanilla sky again.

[b][color=#bf9000][size=4]Open source[/size][/color][/b]

Time Zone is completely open source under the MIT license, so tinker away! The whole Blueprint is there for the taking: [url=github.com/ianwesterfield/stalker-2]https://github.com/ianwesterfield/stalker-2/tree/main/mods/time-zone[/url]

- [b]Open the Blueprints yourself:[/b] Both Event Graphs (the mod and its settings tab) are generated as plain text you can paste right into Zone Kit. Then you can read them, poke at them, and build your own version.

- [b]Everything else, too:[/b] The settings tab, the build and packaging scripts, and the notes on how the game's clock actually works (learned the hard way).

[b][color=#bf9000][size=4]Known issue: mods that count game hours[/size][/color][/b]

Any mod that times things off the PDA clock (refills, schedules, stays, daily limits) will see a game hour last a real hour, so it runs about 24× slower. Look for settings in hours or days and shorten them, or switch them to real-time timers if the mod offers that.

[b]ZoneBrain[/b] is one I've hit. I adjusted with settings similar to these in `ZoneBrain.ini`:

[code]ZoneStyle=3,
RefillGameHours=0,
DeathsPerDay=2000,
BaseVisitHours=1,
ArtifactTradeHours=1,
HubReinforcementsPerHour=30[/code]
Its night rest now follows your real clock too. If you play at night and want the roads busy, set `DayNight=0`.

[b][color=#bf9000][size=4]Requirements[/size][/color][/b]

Just S.T.A.L.K.E.R. 2. The settings menu is built in - you don't need S2MM, UE4SS, DLLs, or config edits.

[color=#bf9000][size=4][b]Shout outs[/b][/size][/color]

Thanks to GSC for Zone Kit, and to the S2MM team, whose tools carried Time Zone's settings through 1.0 and 1.1. And to the folks making AI happen. For all its downsides (and I think largely mitigatable) my learning curve is drastically shortened while time with my family not so much!
```

## Changelog

```
- ### Version 1.2

- - Built-in settings menu: Time Zone now has its own tab in the game's Options screen, right after Accessibility, on the title screen and in the pause menu
- - S2MM is no longer needed: the mod works on its own, with no other mods required
- - All settings carry over to the new tab: Time source, Latitude, Longitude and Link sun to time source
- - Finer control: latitude and longitude are native sliders in 0.1° steps
- - Settings stay on your PC: they're saved in Time Zone's own settings file, not in your game saves
- - Upgrading: values you set in S2MM don't carry over, so set your preferences again in the new tab
- ### Version 1.1

- - Real dusk and dawn: the Zone now keeps the real season's hours - mid-afternoon sunsets in December, light past 21:00 in June
- - Real sun arc: the sun follows the season too, with low winter arcs and high summer ones
- - Year-round sky colors: the light, fog and sky colors now turn with the real sunrise and sunset instead of the game's fixed summer hours
- - New S2MM setting - Latitude: dusk and dawn land roughly when your own sky does (the default is the Zone itself)
- - New S2MM setting - Longitude: the Zone runs on your true solar time, daylight saving included
- - New S2MM setting - Link sun to time source: keep the Zone authentic, or run Kyiv time on the PDA with your own sky's light schedule
- - Buttery clock: time corrections now happen every frame instead of every second - no more PDA minute-flicker, and the sun and moon glide instead of hopping
- - Game source now hands the sun schedule and sky colors back to the Zone, not just the clock
- - Bigger download (about 26 MB): the seasonal sun and sky curves are baked into the mod
- ### Version 1

- Initial release
```
