# Dev-only sky and gameplay probes

Never shipped. To use a Lua probe, create `ue4ss\Mods\<Name>\Scripts\main.lua` from the file, then add
`<Name> : 1` to `ue4ss\Mods\mods.txt`, or put an empty `enabled.txt` in the mod's folder, which
leaves the Vortex-managed `mods.txt` alone. Remove them afterwards. The live A/B probe is
[../probe-fp-fov.lua](../probe-fp-fov.lua) (v9 A/B).

| File | Purpose |
| --- | --- |
| `sky-sun-v4-windows.lua` … `sky-sun-v8-palette.lua` | Time Zone sun/window/palette investigation (SkySunProbe v4–v8) |
| [sky-sun-v9-live-palette.lua](sky-sun-v9-live-palette.lua) | Time Zone: swap one live horizon curve and restore it |
| [palette-access-graph.py](palette-access-graph.py) | Time Zone: paste-ready Zone Kit compile test for the same per-preset curve write |
| [sky-palette-selector-assets.py](sky-palette-selector-assets.py), [sky-palette-selector-graph.py](sky-palette-selector-graph.py) | Time Zone: Zone Kit sky material selector driven by a Blueprint, no UE4SS (passed) |
| [preset-curve-probe-assets.py](preset-curve-probe-assets.py), [preset-curve-probe-graph.py](preset-curve-probe-graph.py) | Time Zone: retarget preset curves with the `set` console command, no UE4SS |
| `fp-fov-v9-dump.lua` | Read-only MPC_FOV + camera dump |
| `fp-fov-v10-trace.lua` | Read-only per-frame trace of TanFOV/FOV values; Ctrl+Alt+7 drops a marker |
| [binocular-fov-trace.lua](binocular-fov-trace.lua) | Read-only per-tick trace of a binocular or scope zoom: aim state, camera and manager FOV, `MPC_FOV` values and the Panini weight, for the [binocular crash](../../docs/modding-notes.md#crash-when-raising-the-binoculars) |
| `zone-clock-probe.lua` | Clock command experiments (writes the clock; quit without saving) |
| [mod-menu-probe.lua](mod-menu-probe.lua) | Mod settings without S2MM: test rows in Options > Game, pause menu dump, settings-file tests |
| [options-tab-probe.lua](options-tab-probe.lua) | Native Q/E selection with two extra Options tabs: watches every tab, label and owner property for the signal |

## Two-tab navigation probe

Install as `OptionsTabProbe\Scripts\main.lua` with an empty `OptionsTabProbe\enabled.txt`.
Use title-screen Options first; no save or settings changes are needed.

1. Open **Options**, then press **Shift+F7**. The probe adds **Probe** tabs until the strip
   has slots 7 and 8 (only slot 8 when Panini Press is there), logs a full snapshot, and then
   logs whatever changes until Options closes. **F7** alone starts the same watch without
   adding tabs.
2. From **Accessibility**, press **E** slowly, one second apart, all the way round to **Game**,
   then **Q** back round. Then click each added tab, then Accessibility.
3. Back out of Options to discard the temporary tabs. Remove the probe with the game closed.

`[OptionsTabProbe]` in `UE4SS.log` records the native page, each tab's underline, and every
reflected scalar property on each tab, its label and the screens that own the strip, logged
only when it changes. The line that changes with each press and names the slot native code
landed on is the selection signal a mod can read. The added tabs do not provide pages.
## Mod settings probe

Groundwork for putting each mod's settings in the game's own **Options > Game** tab, with no
S2MM and no shared manager, and keeping them in the mod's own file rather than in game saves.

What the game files and the Zone Kit editor already show (2026-12-15):

- The pause menu has no vanilla **MODS** entry. S2MM replaces
  `View/MenuButtonModel/PauseRootButtonData` (a native `MenuButtonModel`) with a copy that adds a
  `GotoViewAction` to its own page, and only one mod can win that asset. The main menu's vanilla
  Mods entry (`OpenModBrowser`) is the mod.io browser.
- Options > Game is `W_GameSettings` (native `GameSettingsWidget` : `SettingsPage`). Its rows sit
  in the `OptionsContainer` scroll box and are bound by the page's native code, not by data, so
  there is no config to patch; rows have to be added at runtime.
- Rows are `SettingElement` widgets. On the slider row (`W_SettingElementPercent`, native
  `SettingsElementPercent`) `Value`, `MinValue`, `MaxValue`, `Step`, `bShowAsInteger`,
  `bShowPercentSign` and `SetValue` are Blueprint read/write. On the toggle and choice rows
  (`SettingElementOnOff`, `SettingElementSwitcher`) the value is not Blueprint-visible.
- `NameLocSID` and `DescriptionLocSID` are edit-time only, so a row's label has to be set as a
  default on a child widget Blueprint (editor Python can write it) or on the row's text widget.
- `SettingElement:OnLeftButtonClicked` and `OnRightButtonClicked` take no parameters, so the
  [timer trick](../../docs/modding-notes.md#calling-hidden-native-functions-from-blueprints) can
  call them.
- File access from a Blueprint is narrow. `SaveGameToSlot` writes a binary slot file (S2MM's
  `Saved\SaveGames\S2MM_Settings.sav` is one). `VictoryBPFunctionLibrary:SaveConfigToFile` is the
  only Blueprint-callable text writer, and it writes key bindings. Nothing reads a text file
  except the console's `exec` and the game's `XExecuteFromFile`.

Install the probe as `ModMenuProbe\Scripts\main.lua` with an empty `ModMenuProbe\enabled.txt`.
Use a disposable save and quit without saving.

1. Load a save, press **Esc**, and tap **F7** on the pause menu. This dump is read-only: the
   level, the pause state, any live mod subsystems, the menu's widget tree, the root button
   models, and Blueprint visibility.
2. Open **Options > Game** and tap **F7**. The probe dumps the page and adds a heading and two
   rows at the bottom, a slider and a toggle. Check each with mouse, keyboard and gamepad: does
   the label show, does the value change, does the description panel follow the hover, and does
   the list scroll to them. Steps 2 to 6 also work from the title screen without loading a save.
3. Change both rows and tap **F7** again. The readout shows each row's value and what its
   label, value text and bar display.
4. Tap **Shift+F7** to add an unconfigured choice row, then **F7** to read it. Do this after
   step 3: a choice row with no values is the likeliest to crash the game.
5. Leave Options with Back, reopen it, and note whether the rows are gone and whether the game
   asked to save or reset anything.
6. Tap **Ctrl+F7** anywhere in game. It tests three save-slot names (plain, subfolder, and a
   path out of `SaveGames`), whether `exec` and `XExecuteFromFile` run a text file, and what
   `SaveConfigToFile` writes. The test files are deleted again; empty `ModMenuProbe` folders
   under `Saved` and `Saved\SaveGames` may remain. It restores `CustomizeControls.cfg` if the
   config writer touches it.
7. Remove the probe folder with the game closed when finished.

Everything is logged to `UE4SS.log` under `[ModMenuProbe]`. The added rows are never saved.

Result (2026-12-15, title screen only, first build of the probe):

- All three rows drew as native rows at the bottom of Options > Game, with hover highlight.
- Labels: `NameText` is a `W_Text_C` (native `TextWidget`), whose `SetText` and `GetText` are
  Blueprint-callable. Writing the label directly worked, so no localization entry is needed.
- Slider: the value followed the mouse and read back (`0.8`, then `0.847` after a drag, so a
  drag ignores `Step`). The row's bar shows the same number. It displayed `0` because
  `bShowAsInteger` defaults to true; the probe now turns that off.
- Toggle: shows `Enabled` with its bar at `1.0`, the same as the game's own Autosave row, and
  it flipped between Enabled and Disabled on its arrows (Ian). Both log readouts were taken
  while it was Enabled, so the bar value for Disabled is not yet on record.
- Choice row with no values: no crash. It shows `None`, is disabled, and reads `Value=0`.
- The title screen reports the game as paused, so a Blueprint that waits on game time or
  timers would not run there.
- `exec <file>` and `XExecuteFromFile <file>` had no effect on the title screen, while the same
  console command sent directly worked.
- `SaveConfigToFile` with no bindings created an empty file at the absolute path it was given.
  A bare file name lands beside the game's exe in `Binaries\Win64`. It left
  `CustomizeControls.cfg` alone.
- The save-slot test failed in the probe itself: it asked for the abstract `SaveGame` class.
  Fixed to use a concrete class.

Second run (2026-12-15, title screen, then a loaded save):

- Mod Blueprints exist on the title screen: 21 `ModWorldSubsystem` objects were live on
  `MainMenuMap`, among them `BP_PaniniPress_C`, `BP_TimeZone_C`, `BP_HolsteredDetector_C` and
  `BP_MolotovFire_C`, and the same 21 again on `WorldMap_WP`. Whether their graphs keep running
  while the game reports paused (it does on the title screen and in the pause menu) is not
  shown by this probe.
- The rows behaved the same in Options opened from the pause menu.
- Rows added to the page are gone when Options is reopened, from either menu (Ian), so a mod
  has to add its rows each time the page is built.
- Save slots (run on the title screen): all three names saved, loaded and were found by the
  game. `ModMenuProbe/settings` wrote `Saved\SaveGames\ModMenuProbe\settings.sav` and
  `../ModMenuProbe/settings` wrote `Saved\ModMenuProbe\settings.sav`, so a mod can keep its
  slot file in its own folder under `Saved`.
- `exec` and `XExecuteFromFile` again had no effect, and `SaveConfigToFile` again wrote an
  empty file. The file tests were not run in a loaded save.

Still open: the toggle's bar value when Disabled, keyboard and gamepad reach, whether Back
prompts about the added rows, and the file tests in a loaded save.

Third pass, to match what a Blueprint can do: in those two runs the probe read
`SettingsPage.OptionsContainer` and `SettingElement.NameText` as properties and copied
`SettingElement.Settings` from a native row onto each new one. None of the three is
Blueprint-visible. A first attempt used `GetWidgetFromName`, which this game does not have;
`UserWidget` exposes neither it nor `GetRootWidget`. The run that hit that error did record one
thing: on the title screen `BP_PaniniPress_C.CheckElapsed` read `0.4836` twice, 300 ms apart,
so a mod subsystem's `OnTick` stops once the game pauses.

The probe now uses the route a Blueprint has: list the widgets of a class, keep the one that
`VictoryBPFunctionLibrary:WidgetGetParentOfClass` places inside the wanted user widget, and
walk up with `GetParent` (a native row's parent is the row container; a toggle's bar is a
sibling of its value text). It sets no owner, adds a plain `W_Text_C` heading above its rows,
and logs `FALLBACK` wherever that route fails and it had to use a hidden property. A run with
no `FALLBACK` lines means a cooked Blueprint has everything it needs for these rows.

Result (2026-12-15, title screen): no `FALLBACK` lines.

- The row container was found through the native Autosave row, and both labels and the
  toggle's value text through `WidgetGetParentOfClass`.
- Rows with no `Settings` owner drew, took the selection highlight, and changed value.
- The toggle read `Disabled` with its bar at `0.0`, against `Enabled` at `1.0`.
- `OnTick` stood still again (`CheckElapsed` read `0.2333` twice).
- A fresh `W_Text_C` heading has none of the game's styling: it draws in a pink default font
  with no space above it. The added rows also sit flush against each other, where the game's
  own rows have a gap, so the slot padding has to be set.
- Backing out of Options did not ask to save or apply anything (Ian).
- After Options was reopened, **F7** printed a readout instead of adding rows. The rows from
  the closed screen were still alive and still attached to their old container, and the probe
  only checked that they had a parent. Fixed: it now compares that parent with the container on
  screen. A mod has to make the same comparison.

The probe was removed from the game afterward.
## Live palette A/B/A

The local UE4SS object dump exposes `WeatherController.SourcePreset` and `TargetPreset`.
The probe changes only the active preset's `WeatherState.SkySphere.HorizonColor.Curve`
reference, borrowing its zenith curve for contrast. It issues no console commands and
doesn't change the clock, time speed, weather schedule, or Time Zone files.

On the current UE4SS build, install it as `SkyPaletteProbe\Scripts\main.lua` with an empty
`SkyPaletteProbe\enabled.txt`; no `mods.txt` entry is needed. Remove that probe folder with
the game closed when finished.

1. Load a disposable save and stand outdoors with a clear view of the horizon. Keep the
   camera still. If possible, start near dusk or dawn. Time Zone's time source can stay as is.
2. Tap **F7** once. Look for an A → B → A change in the horizon over 15 seconds. The
   original reference is restored automatically; tap **F7** again only to restore early.
3. Check `UE4SS.log` for `[SkyPaletteProbe]`: the reference should remain swapped at +2,
   +8 and +14 seconds; the live RGB should move toward the borrowed curve at the same
   clock hour, then back toward the original. If another preset is loaded, its horizon
   reference should stay unchanged. Screenshots of the same view in A, B and restored A
   are the rendered check; a successful reference write alone is not a pass.
4. Repeat in a different stable weather type. A weather transition during a run cancels
   the trial; one tested without a second loaded preset doesn't prove isolation. Quit
   without saving, then remove the probe.

The [Zone Kit compile test](palette-access-graph.py) confirmed that the direct Blueprint
write is blocked: the preset fields are not Blueprint-visible, the nested structs cannot
be broken with generic nodes, and `WeatherState` is not Blueprint-writable. The successful
UE4SS swap does not prove a Blueprint-only path.

## Zone Kit palette selector (no UE4SS)

The [asset builder](sky-palette-selector-assets.py) runs in Zone Kit Python with the
[scratch plugin](SkyPaletteSelectorProbe.uplugin) and `Test` mounted. It copies the sky
material locally and changes only the test material's emissive output. A dedicated
material parameter collection selects the unchanged sky (`0`), magenta (`1`), or
green (`2`). The mirrored `light/Clouds/Materials/MI_SkySphere` instance must cook as
OverrideContent; the copied parent and collection belong in NewContent. Do not copy
these assets into Time Zone or ship the probe.

1. Generate the paste with `python sky-palette-selector-graph.py <output.t3d>`. Paste it
   into the Event Graph of `BP_SkyPaletteSelectorProbe` in the scratch plugin. Compile
   and save. Check that the **Palette Collection** class default points to
   `MPC_SkyPaletteSelectorProbe`.
2. Package **SkyPaletteSelectorProbe**, not **TimeZone**. Wait for packaging to finish
   with `BUILD SUCCESSFUL`. Verify that the mirrored material instance and generated
   subsystem registration were classified as overrides. With the game closed, copy both
   staged `.pak`/`.ucas`/`.utoc` sets into their own `~mods\SkyPaletteSelectorProbe` folder.
   Keep the existing Time Zone install unchanged, and do not activate the UE4SS sky
   probe during this test.
3. Load a disposable outdoor save and hold the camera still for 30 seconds. No keybind
   is needed. The test should cycle through baseline, magenta and green on an approximately
   25-second loop independent of the visible weather clock. Check that the PDA clock and
   sun motion are unaffected. Exit without saving and remove the test package afterward.

A pass proves that a cooked Blueprint can select what the active sky material renders.
It does not prove weather-aware recoloring, the other lighting curves, or console support.

Result (2026-12-15): passed. The sky cycled through normal, magenta and green in game. The
probe was removed from `~mods` afterward, and its scratch Zone Kit plugin was deleted before
the 1.1 release; the scripts rebuild it.
The dome turned out to be the wrong lever: its color curves are nearly flat all day.

## Preset curve retarget (no UE4SS)

The engine's `set` console command can repoint one curve reference inside one weather
preset: `set DA_<Weather>Preset WeatherState (<nested field>=(Curve=<asset path>))`. Time Zone
already sends `set WeatherController ...` in the cooked game. The
[asset builder](preset-curve-probe-assets.py) creates the scratch
[PresetCurveProbe plugin](PresetCurveProbe.uplugin) content: two constant color curves and an
empty subsystem Blueprint. The [graph generator](preset-curve-probe-graph.py) writes the
paste. Once a second the Blueprint sends one phase of a 60-second loop to all ten presets'
sun and sky light color fields: the original curves (20 s), magenta by preset name (10 s),
green for the whole preset class (20 s), then magenta again (10 s).

1. Paste the graph into `BP_PresetCurveProbe`, compile, save, and package
   **PresetCurveProbe**. Copy both staged container sets into `~mods\PresetCurveProbe`
   with the game closed.
2. Load a disposable outdoor save in daylight and watch the light on the ground for two
   minutes. No keybind is needed.
3. Magenta light means the per-preset command works in the cooked game. Green without
   magenta means only the class-wide form works. Green that never clears means the
   by-name restore failed; quitting the game resets it, since nothing is saved.
4. Remove the probe folder afterward.

Result (2026-12-15): passed with Clearly active. Every phase showed and the light returned
to normal. The log also explains a hitch Ian saw: the probe addressed all ten presets every
second, nine were not loaded, and each failed lookup cost about 25 ms (200 ms per second).
The probe was removed from `~mods` afterward, and its scratch Zone Kit plugin was deleted
before the 1.1 release. Time Zone r13 ships this mechanism: see
[palette_sets.py](../../../mods/time-zone/editor/palette_sets.py).
