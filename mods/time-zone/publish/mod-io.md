# Time Zone — mod.io listing

Logo: [logo.png](logo.png) (1536×864, 16:9)

**Name:** Time Zone

**Version string:** 1.0

**Changelog:** Initial release.

**Visibility:** Hidden/private for the first upload; make public after an in-game install test.

## Summary (≤ 250 characters)

Put the Zone on your schedule! Your PDA and sky follow your local time by default. With S2MM,
you can switch to Kyiv time or go back to the vanilla clock.

## Description

The Zone has its own time, and you have yours. Time Zone puts the PDA and sky on your schedule.
If it's getting late where you are, it's getting late in the Zone, too. The anomalies, sadly,
still don't care what time it is.

## Installation instructions

1. **In-game mod browser:** If Time Zone is listed for your platform, install and enable it there.
   **Manual install on PC:** Extract the `TimeZone` folder from the ZIP into
   `Stalker2\Content\Paks\~mods` inside your game folder. Create `~mods` if it isn't there yet.
   Use one method, not both.
2. Load into the game. It'll pick up your device's local time automatically.
3. If you have S2MM, open **Time Zone → Time source** to change it.

If you're using S2MM, switch to **Game** before uninstalling.

## Main features

- **Local (default):** The PDA and sky follow your device's local time.
- **Chornobyl:** Switch to Kyiv time, including daylight saving.
- **Game:** Hand the clock back to the Zone (or to another time-of-day mod).

Only the PDA clock and sky sync. The game still keeps its own time behind the scenes, so NPC
routines may not match what you see on the PDA. I've tested it on PC through sleep, anomalies,
a walk from the Cordon to Zalissya, and a guide trip to Prypiat. Console is still untested.

## Open source

Time Zone is completely open source under the MIT license, so tinker away! The whole Blueprint
is there for the taking:
[github.com/ianwesterfield/stalker-2](https://github.com/ianwesterfield/stalker-2/tree/main/mods/time-zone).

- **Open the Blueprint yourself:** the Event Graph is generated as plain text you can paste right
  into Zone Kit. Then you can read it, poke at it, and build your own version.
- **Everything else, too:** the S2MM settings, the build and packaging scripts, and the notes on
  how the game's clock actually works (learned the hard way).

## Requirements

Just S.T.A.L.K.E.R. 2 for Local time. **S2MM is optional** and adds the three choices above on
platforms where it works. There's no extra time zone picker, and you don't need UE4SS, DLLs, or
config edits.

## Shout outs

Thanks to GSC for Zone Kit and to the S2MM team for the tools that made the settings menu possible. And to the folks making AI happen. For all its downsides (and I think largely mitigatable) my learning curve is drastically shortened while time with my family not so much!
