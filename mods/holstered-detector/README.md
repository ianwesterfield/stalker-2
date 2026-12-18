# Holstered Detector

Put the artifact detector away **without closing it** and it keeps scanning: the detector's signal beeps
(audio only) speed up and rise in pitch as you get closer to a loose artifact, whatever is in your hands.
Put it away normally and it closes and turns off exactly like vanilla.

Built with **Zone Kit** (GSC's official mod editor) as a pure Blueprint mod, so it ships through the
editor's mod publishing (Steam Workshop / mod.io; console availability depends on GSC's Blueprint-mod support).

## Controls

| Platform | Leave detector open (defaults)                                            |
| -------- | ------------------------------------------------------------------------- |
| PC       | **Mouse 5** (`ThumbMouseButton2`) toggles draw / leave-open stow          |
| Gamepad  | Hold **D-pad Down** while pressing the vanilla detector button to stow it |

## Settings

Open **Options > Holstered Detector**, the tab after Accessibility, on the title screen or in the
pause menu. The rows are the game's own and apply within half a second. The tab needs no other mod.

| Setting                       | Options                                                  | Default    |
| ----------------------------- | -------------------------------------------------------- | ---------- |
| Enabled                       | Enabled / Disabled                                       | Enabled    |
| Leave-open stow (PC)          | Mouse 5, Mouse 4, Middle mouse, Caps Lock, Left Alt, Off | Mouse 5    |
| Leave-open modifier (gamepad) | D-pad Down/Up/Left/Right, Left bumper, Right bumper, Off | D-pad Down |
| Holstered beep volume         | 0-100 % (step 5)                                         | 100        |

The keys are choices rather than a key picker: the game has no key-binding row a mod can add.
A choice is saved as its position, so new options are only ever appended.

Settings are saved in Holstered Detector's own file
(`%LOCALAPPDATA%\Stalker2\Saved\HolsteredDetector\settings.sav`), not in game saves.
**Upgrading from the S2MM version:** values set in S2MM do not carry over, so set your preferences
again on the new tab. The defaults are unchanged.

- Normal stow (detector key, weapon swap, ...) closes it: no beeps.
- The configured PC key also draws a holstered detector, whether the last stow left it open or closed.
- Drawing it again keeps the mode; the **next** stow decides again.
- Drawing the detector is still required to *reveal* an artifact (the reveal radius is vanilla).
- A detector left open while holstered is still open after saving and loading. Any other state loads closed.

## How it works

`BP_HolsteredDetector` is a `ModWorldSubsystem` Blueprint. On every tick it keeps one
`WBP_HolsteredDetector_Options` widget in the viewport, including on the title screen. That widget is
never seen and takes no clicks; it ticks while the game is paused, so it adds the tab and its rows
to the Options screen, holds the values and saves them (the shared generators in
`shared/zonekit`, as in Panini Press and Time Zone). With a player in a level, `OnTick` then runs:

0. **Settings** - copies Enabled / key choices / volume from the options widget, each held within
   its row's range (the settings file can hold anything) and rounded to a whole choice or percent.
1. **Stow tracking** - while the detector is in hand it remembers the equipped detector SID; the
   leave-open key requests a stow via `EquipDetector` (falling back to `EquipLastHeldItem` after 1.5 s).
   The same key draws the detector when holstered. When the detector leaves the hands, "left open" =
   the key requested it, or the gamepad modifier is held.
2. **Scan** (every 0.25 s while left open and holstered) - nearest non-attached `Artifact` actor within
   the detector's work radius (Echo/Bear 50 m, Veles 60 m, Gilka 100 m).
3. **Beep** - the detector's own `SFX_Detector<Sid>_Signal` Wwise event and pitch curve from
   `ItemPrototypes.cfg`, posted on an Ak component that follows the player at the chosen bus volume.
   The interval is the mod's own: 0.5 s at the edge of the work radius, shrinking linearly with
   distance to 0.1 s on top of the artifact.
4. **Save** - `OnSaveDataRequested` stores the holstered-open detector's SID (empty otherwise) in an
   engine `DirectoryPath` struct; `OnSaveDataLoaded` restores it. Saves still load without the mod.

The drawn detector's beep timing is native code with no Blueprint API (its frequency curve is mostly
flat at 0.5 Hz until very close), so the holstered beeper uses its own distance-based interval rather
than emulating it. Pitch still follows the detector's curve with input 1 - distance / work radius.

The close animation cannot be skipped: the only public skip-animation API (`ChangeMainHandWeapon`) is
main-hand only, and the detector is a support-hand item.

## Build

Python cannot create Blueprint nodes, so both Event Graphs are generated as T3D (copy/paste text) by
`editor/build_graph.py` and pasted in the editor: the options widget's from the shared
`shared/zonekit/options_graph.py`, the subsystem's from `build_graph.py` itself.

```powershell
cd mods\holstered-detector\scripts
.\pipeline.ps1 -Setup -Reset # Zone Kit closed. -Reset is needed once for the S2MM cutover: it recreates
                             # BP_HolsteredDetector without stale S2MM nodes. Removes the S2MM assets,
                             # creates the Options tab assets, and opens an always-on-top copy window.
# Zone Kit, HolsteredDetector selected (Ctrl+A, Delete, Ctrl+V in each graph, then Compile and Save):
#   Copy 1 -> WBP_HolsteredDetector_Options, Graph tab ("Do Nothing" if asked to fix self context)
#   Copy 2 -> BP_HolsteredDetector, Event Graph
#   File > Save All, press Package once (the S2MM starter subsystem is gone), close Zone Kit
.\pipeline.ps1                # verify (compiles + saves, revisions and texts, defaults, data asset) -> cook -> deploy
```

On the cutover run, `-Setup -Reset` can stop with compiler errors from the S2MM subsystem it has just
deleted (it stays loaded for that session). The assets are gone by then, so run `.\pipeline.ps1 -Setup` again.

After changing a generator, give its graph a new revision in `editor/blueprint_spec.py`, record the
fingerprint `build_graph.py` prints in `PasteTests`, rerun `.\pipeline.ps1 -Setup`, paste the changed
graph again, then `.\pipeline.ps1`. Package is only needed again if a subsystem Blueprint is added or
removed. Tests (from `editor`): `python -m unittest test_build_graph` and `python -m ruff check .`.

For a local PC install, keep both cooked `.pak` / `.ucas` / `.utoc` sets together under
`Stalker2\Content\Paks\~mods\HolsteredDetector`. The New Content pak already contains the plugin
descriptor. Move any old `Stalker2\Mods\HolsteredDetector` test install out of the game directory.

Zone Kit quirks this build works around:

- Pasting T3D drops asset (`DefaultObject`) pin values. Detector sounds, curves and the artifact class
  are Blueprint variables whose class defaults `setup_mod.py` sets; the graph reads the variables.
  The danger RTPC is set by name.
- A GUI save can skip the compile, which leaves no `ExecuteUbergraph`. `verify_mod.py` compiles and
  saves headlessly.
- `GSCCookMod` needs `-PackageClassifierOutputDir`; the pipeline writes `out/classifier/` itself.
- The game only starts `ModWorldSubsystem`s listed in a `ModWorldSubsystemDataAsset`
  (`Autogenerated_<n>_WorldSubsystemData`). Only the GUI's Package writes its list (the property is not
  reachable from Python or the console), so that one click is manual; `verify_mod.py` reads it back via T3D.
  The cook puts this asset in Override Content, matching Zone Kit; the Blueprints go in New Content.
- Pasted typed `false`/`0` pin defaults are dropped, so the graph feeds such pins from `Not(true)`.
- `MakeInstancedStruct` / `GetInstancedStructValue` paste only as `K2Node_InstancedStruct` nodes.
- Each graph's comment box carries a revision string. `verify_mod.py` refuses a saved Blueprint that lacks
  the current revision string, or the options widget if a label, description or choice text is missing,
  so a stale paste is never cooked.
- Create Widget's return pin is rebuilt from `OptionsClass` (a `UserWidget` class), so the graph casts
  it to the options class before storing it.

| File                                     | Role                                                                    |
| ---------------------------------------- | ----------------------------------------------------------------------- |
| `editor/blueprint_spec.py`               | Names, key tables, settings, revisions, timings, detector table, variables |
| `../../shared/zonekit/t3d.py`            | T3D node/pin writer and graph vocabulary (shared)                       |
| `../../shared/zonekit/options_graph.py`, `options_tab.py`, `widget_graph.py` | The Options tab and rows (shared with Panini Press and Time Zone) |
| `editor/build_graph.py`                  | Writes `out/BP_HolsteredDetector_EventGraph.t3d` and `out/WBP_HolsteredDetector_Options_EventGraph.t3d` |
| `editor/test_build_graph.py`             | Graph tests, including settings held in range and paste fingerprints    |
| `editor/setup_mod.py`                    | Headless asset creation (editor Python); removes the S2MM assets        |
| `../../shared/zonekit/subsystem_data.py` | Finds and reads back the subsystem data asset (shared)                  |
| `editor/verify_mod.py`                   | Headless compile + paste + defaults + data asset check                  |
| `scripts/pipeline.ps1`                   | Setup / verify / cook / deploy                                          |
| `scripts/copy_window.cmd`                | Always-on-top window that copies each paste                             |

## In-game test

1. Draw a detector near an anomaly field, press Mouse 5: it stows and keeps beeping, faster as you approach.
   Press Mouse 5 again: the detector draws. Press it again: it stows and resumes holstered beeping.
2. Draw it, stow normally: silence.
3. Gamepad: hold D-pad Down + detector button: beeping continues.
4. Options tab: on the title screen, open Options. A **Holstered Detector** tab should follow
   Accessibility (and Panini Press or Time Zone, if installed), with its heading and four rows styled
   like the game's own. They read Enabled, Mouse 5, D-pad Down and 100. Select it with a click and
   with Q/E in both directions, then check the other tabs still work. Move between the rows with the
   arrow keys and the mouse: the panel on the right should show each row's name and description.
   In the pause menu, change the key to Mouse 4 and the volume to 50, then repeat step 1; set Enabled
   to Disabled and the beeping stops. Quit, restart, and confirm the values stuck and
   `Saved\HolsteredDetector\settings.sav` exists.
5. Leave it holstered open, save, quit to menu and load: beeping resumes without drawing. Stow normally,
   save and load: silence.

## Known limits / open questions

- The holstered beep rate is the mod's own distance-based timing, not the native in-hand rate.
- D-pad Down may share a vanilla binding; pick another gamepad modifier on the Options tab if so.
- Beep loudness/pitch scale of the Wwise RTPC is matched by curve, not by ear yet.
- PC behavior has been tested in-game. Controller and console behavior still need platform testing;
  console distribution also depends on GSC's publishing support.
