# Time Zone — mod.io listing

Logo: [logo.png](logo.png) (1536×864, 16:9). Header: [header-1300x372.png](header-1300x372.png).
Gallery: [gallery-1920x1080.png](gallery-1920x1080.png). Key art is built by
`shared/tools/key_art.py` from [source/key-art.png](source/key-art.png).

**Name:** Time Zone

**Version string:** 1.2

**Changelog:**

- 1.2
  - **Built-in settings menu:** Time Zone now has its own tab in the vanilla Options screen. S2MM
    and other mods are not required.
  - Choose Local, Game or Chornobyl time; adjust latitude and longitude in 0.1° slider steps;
    and choose whether Chornobyl's sun follows the Zone or your latitude.
  - Settings now use Time Zone's own settings file. Values previously stored by S2MM do not
    transfer; set your preferences again after upgrading.
- 1.1
  - **Real dusk and dawn:** The Zone now keeps the real season's hours. In December the sun sets
    mid-afternoon like it should at Chornobyl; in June it lingers past 21:00. Computed from real
    solar math, checked against US Naval Observatory data.
  - **Real sun arc:** The sun itself follows the season too — low winter arcs, high summer ones,
    rising and setting where it really does over Pripyat.
  - **Latitude customization:** Set your latitude and dusk and dawn land roughly when
    your own sky does.
  - **Longitude:** Add your longitude and the Local sky runs on your true solar time,
    daylight saving included, so the sun sets on your PDA when it sets outside.
  - **Link sun to time source:** Keep the Zone authentic (default), or uncheck it to run Kyiv
    time on the PDA with your own sky's light schedule.
  - **Buttery clock:** time corrections now happen every frame instead of every second — no more
    PDA minute-flicker, and the sun and moon glide instead of hopping.
  - **Year-round sky colors:** The light, fog and sky colors now turn with the real sunrise and
    sunset too, for any date and latitude, instead of following the game's fixed summer hours.
- 1.0 — Initial release.

**Release check:** Tested in game on PC without S2MM, beside Panini Press, with Q/E and the
mouse; settings persisted. Before uploading, smoke-test a clean install from the 1.2 ZIP.
Console is untested.

## Summary (≤ 250 characters)

Put the Zone on your schedule! Your PDA and sky follow your local time, and dusk and dawn follow
the real season. Use the built-in Options tab to switch to Kyiv time, adjust your daylight, or
return to the vanilla clock.

## Description

The Zone has its own time, and you have yours. Time Zone puts the PDA and sky on your schedule —
and keeps the daylight honest, too. If it's getting late where you are, it's getting late in the
Zone; if it's December, the sun sets mid-afternoon the way it really does at Chornobyl. The
anomalies, sadly, still don't care what time it is.

## Installation instructions

1. **In-game mod browser:** If Time Zone is listed for your platform, install and enable it there.
   **Manual install on PC:** Extract the `TimeZone` folder from the ZIP into
   `Stalker2\Content\Paks\~mods` inside your game folder. Create `~mods` if it isn't there yet.
   Use one method, not both. When upgrading, replace the previous Time Zone installation
   rather than keeping both versions.
2. Load into the game. It'll pick up your device's local time automatically.
3. Open **Options > Time Zone** (the tab after Accessibility) to change the time source, latitude, longitude or sun link.

## Main features

- **Local (default):** The PDA and sky follow your device's local time, with dusk and dawn
  computed for your latitude (the default is the Zone itself). Add your
  longitude and it follows your true solar time; without one it assumes standard time on your
  time zone's meridian, so on daylight saving the sky runs about an hour early.
- **Chornobyl:** Switch to Kyiv time, including daylight saving, with dusk and dawn at the
  Zone's real coordinates.
- **Game:** Hand the clock, the vanilla sun schedule and the vanilla sky colors back to the
  Zone (or to another time-of-day mod).
- **Real seasons:** sunrise, sunset and civil twilight come from real solar math — in winter the
  Zone goes dark in step with the real Chornobyl (or your own window).

Only the PDA clock and sky sync. The game still keeps its own time behind the scenes, so NPC
routines may not match what you see on the PDA. I've tested it on PC through sleep, anomalies,
a walk from the Cordon to Zalissya, and a guide trip to Prypiat. Console is still untested.

## Open source

Time Zone is completely open source under the MIT license, so tinker away! The whole Blueprint
is there for the taking:
[github.com/ianwesterfield/stalker-2](https://github.com/ianwesterfield/stalker-2/tree/main/mods/time-zone).

- **Open the Blueprints yourself:** both Event Graphs are generated as plain text you can paste
  into Zone Kit. Then you can read them, poke at them, and build your own version.
- **Everything else, too:** the native settings menu, build and packaging scripts, and notes on
  how the game's clock actually works (learned the hard way).

## Privacy: your latitude and longitude

Latitude and longitude are saved locally in Time Zone's own settings slot, not in game saves.
The sliders use 0.1° steps. You don't need precise values: whole degrees shift sunset by only a
few minutes. Leave both at their defaults to use the Zone's latitude and your time-zone meridian.

## Sky colors and weather mods

The light, fog and sky colors follow the same sunrise and sunset as the sun, to within about
15 minutes. On Local and Chornobyl, Time Zone points the game's weather presets at its own
re-timed copies of the vanilla color curves, so a weather mod's changes to those curves are
bypassed while either source is active. Switch to Game to hand the colors back. Time Zone
replaces no game files: removing it restores the vanilla sky.

## Known issue: mods that count game hours

Any mod that times things off the PDA clock (refills, schedules, stays, daily limits) will see a
game hour last a real hour, so it runs about 24× slower. Look for settings in hours or days and
shorten them, or switch them to real-time timers if the mod offers that.

**ZoneBrain** is one I've hit. With the game closed, set these in `ZoneBrain.ini`:

`ZoneStyle=3`, `RefillGameHours=0`, `DeathsPerDay=2000`, `BaseVisitHours=1`,
`ArtifactTradeHours=1`, `HubReinforcementsPerHour=30`

Its night rest now follows your real clock too. If you play at night and want the roads busy,
set `DayNight=0`.

## Requirements

Just S.T.A.L.K.E.R. 2. The settings menu is included; you don't need S2MM, UE4SS, DLLs, or
config edits.

## Shout outs

Thanks to GSC for Zone Kit, and to everyone who helped test the mod and its native Options menu.
