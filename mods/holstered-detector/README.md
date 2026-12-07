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

## Settings (S2MM)

With [S2MM](https://www.nexusmods.com/stalker2heartofchornobyl/mods/3392) 1.3+ installed, the settings
are under **Esc > MODS > S2MM > Holstered Detector** and apply live. Without S2MM, the mod runs on the defaults.

| Setting               | Options                                                           | Default |
| --------------------- | ----------------------------------------------------------------- | ------- |
| Enabled               | on / off                                                          | on      |
| Leave-open key (PC)   | Mouse 5, Mouse 4, Middle mouse, Caps Lock, Left Alt, Off          | Mouse 5 |
| Gamepad stow modifier | D-pad Down/Up/Left/Right, Left bumper, Right bumper, Off          | D-pad Down |
| Beep volume           | 0-100 % (step 5)                                                  | 100     |

The keys are choices rather than a key picker because S2MM's picker cannot capture mouse or gamepad
buttons. S2MM stores a choice as its index, so new options are only ever appended.

- Normal stow (detector key, weapon swap, ...) closes it: no beeps.
- The configured PC key also draws a holstered detector, whether the last stow left it open or closed.
- Drawing it again keeps the mode; the **next** stow decides again.
- Drawing the detector is still required to *reveal* an artifact (the reveal radius is vanilla).
- A detector left open while holstered is still open after saving and loading. Any other state loads closed.

## How it works

`BP_HolsteredDetector` is a `ModWorldSubsystem` Blueprint whose `OnTick`:

0. **Settings** - copies Enabled / key choices / volume from the S2MM settings actor
   (`BP_HolsteredDetector_S2MM`) if it exists; otherwise the class defaults stay in effect.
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

Python cannot create Blueprint nodes, so the Event Graph is generated as T3D (copy/paste text) by
`editor/build_graph.py` and pasted once in the editor. The S2MM settings actor and its starter subsystem
come from the vendored [S2MM Modder Toolkit](vendor/s2mm-toolkit/) (MIT), driven by `setup_mod.py`.

Prerequisite: S2MM's kit package (`ZoneKit\Mods\S2MM` in the toolkit download) copied to
`<Zone Kit>\Stalker2\Mods\S2MM`. It is a dependency only and is never packed into this mod.

```powershell
cd mods\holstered-detector\scripts
.\pipeline.ps1 -Setup   # Zone Kit closed: plugin, GameFeatureData, S2MM actor + starter, Blueprint/variables;
                        # opens an always-on-top copy window with the three pastes and prints the steps
# Zone Kit, HolsteredDetector selected:
#   Ctrl+P BP_S2MM_Manager (loads S2MM so the pastes resolve)
#   paste 1 -> BP_HolsteredDetector_S2MM, 2 -> BP_HolsteredDetector_S2MMSubsystem,
#   3 -> BP_HolsteredDetector (Event Graph: Ctrl+A, Delete, Ctrl+V, Compile, Save)
#   File > Save All, press Package once, close Zone Kit
.\pipeline.ps1          # verify (compiles + saves, graphs present, defaults, data asset) -> GSCCookMod -> deploy
```

After changing the graph, rerun `.\pipeline.ps1 -Setup -Reset` (deletes and recreates the Blueprint),
paste again, then `.\pipeline.ps1`. Package is only needed again if a subsystem Blueprint is added or renamed.

For a local PC install, keep both cooked `.pak` / `.ucas` / `.utoc` sets together under
`Stalker2\Content\Paks\~mods\HolsteredDetector`. The New Content pak already contains the plugin
descriptor. Move any old `Stalker2\Mods\HolsteredDetector` test install out of the game directory.
For the settings menu, install the S2MM **main file**, not the Mod Author Toolkit, in the game.

Zone Kit quirks this build works around:

- Pasting T3D drops asset (`DefaultObject`) pin values. Detector sounds, curves and the artifact class
  are Blueprint variables whose class defaults `setup_mod.py` sets; the graph reads the variables.
  The danger RTPC is set by name.
- A GUI save can skip the compile, which leaves no `ExecuteUbergraph`. `verify_mod.py` compiles and
  saves headlessly. It also checks for the `holstereddetector` registration ID: the settings actor's
  original S2MM template graph can compile but won't add this mod to the menu. If this check fails,
  replace only the settings actor's Event Graph with Copy 1, then Compile and Save in that Blueprint window.
- `GSCCookMod` needs `-PackageClassifierOutputDir`; the pipeline writes `out/classifier/` itself.
- The game only starts `ModWorldSubsystem`s listed in a `ModWorldSubsystemDataAsset`
  (`Autogenerated_<n>_WorldSubsystemData`). Only the GUI's Package writes its list (the property is not
  reachable from Python or the console), so that one click is manual; `verify_mod.py` reads it back via T3D.
  The cook puts this asset in Override Content, matching Zone Kit; the Blueprints go in New Content.
- Pasted typed `false`/`0` pin defaults are dropped, so the graph feeds such pins from `Not(true)`.
- `MakeInstancedStruct` / `GetInstancedStructValue` paste only as `K2Node_InstancedStruct` nodes.
- The graph's comment box carries a revision string. `verify_mod.py` refuses a saved Blueprint that lacks
  the current revision string, so a stale paste is never cooked.

| File                      | Role                                                          |
| ------------------------- | ------------------------------------------------------------- |
| `editor/blueprint_spec.py` | Names, key tables, S2MM settings, timings, detector table, variables |
| `../../shared/zonekit/t3d.py` | T3D node/pin writer and graph vocabulary, shared with the Molotov Zone Kit port |
| `editor/build_graph.py`    | Event Graph generator -> `out/BP_HolsteredDetector_EventGraph.t3d` |
| `editor/build_settings.py` | S2MM `s2mm_settings.json` writer                              |
| `editor/setup_mod.py`      | Headless asset creation (editor Python) + `s2mm_make.py`      |
| `../../shared/zonekit/subsystem_data.py` | Finds and reads back the subsystem data asset (shared) |
| `editor/verify_mod.py`     | Headless compile + paste + data asset check                   |
| `scripts/pipeline.ps1`     | Setup / verify / cook / deploy                                |
| `vendor/s2mm-toolkit/`     | S2MM Modder Toolkit 1.3.0 scripts (MIT)                       |

## In-game test

1. Draw a detector near an anomaly field, press Mouse 5: it stows and keeps beeping, faster as you approach.
   Press Mouse 5 again: the detector draws. Press it again: it stows and resumes holstered beeping.
2. Draw it, stow normally: silence.
3. Gamepad: hold D-pad Down + detector button: beeping continues.
4. S2MM: change the key to Mouse 4 and the volume to 50, then repeat step 1; toggle Enabled off and the beeping stops.
5. Leave it holstered open, save, quit to menu and load: beeping resumes without drawing. Stow normally,
   save and load: silence.

## Known limits / open questions

- The holstered beep rate is the mod's own distance-based timing, not the native in-hand rate.
- D-pad Down may share a vanilla binding; pick another gamepad modifier in S2MM if so.
- Beep loudness/pitch scale of the Wwise RTPC is matched by curve, not by ear yet.
- PC behavior has been tested in-game. Controller and console behavior still need platform testing;
  console distribution also depends on GSC's publishing support and S2MM availability.
