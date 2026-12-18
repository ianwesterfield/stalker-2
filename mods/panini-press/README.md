# Panini Press

Press the stretch out of the edges of the Zone. Panini Press uses Unreal's Panini projection
to make a wide view look less stretched, without changing your field of view.

Its settings have their own **Panini Press** tab in the game's Options, after Accessibility, on
the title screen and in the pause menu. Changes apply within half a second of returning to
gameplay.

- **Enabled**: switches the whole mod on or off. Off puts the projection, hands distance and hands
  FOV back to the game's own, and keeps your values for when you turn it back on.
- **Panini weight**: `0` is off, `0.45` is the default, and `1` is full strength (it can look a
  bit fisheye).
- **Hands distance**: pushes your hands, watch and weapon away from the screen edges, where the
  projection squeezes them. `1` is the game's own; the default is `1.5`. It scales them by the
  same amount at any FOV.
- **Hands FOV**: a field of view for your hands, watch and weapon, separate from the world's.
  Wider than your view draws them smaller; narrower, larger. `0` leaves the game's own; the
  default is `110`, which was tuned on a view 125 degrees wide (an ultrawide screen at the
  game's widest FOV). On a narrower view, lower it or set it to `0`.

The weight follows the view. It is whole for a wide view, eases off as the view narrows below
50 degrees and is off at 35 and under. With the binoculars in your hands it also eases off as
you raise them and comes back as you lower them; holding them at the hip changes nothing. Hands
distance and hands FOV are not affected. Through the binoculars the projection would show next
to nothing anyway, and it must not run there: the engine's Panini pass divides by zero for a
narrow view on a wide screen, which crashes the game (see the
[crash notes](../../shared/docs/modding-notes.md#crash-when-raising-the-binoculars)).

Five more rows set how the weight eases off. Each stops at the limit that keeps clear of that
crash, and a fade set to start after it ends is a cut at the end:

- **FOV fade start** and **FOV fade end**: the view, in degrees, at which the weight starts to
  ease off (`50`) and at which it is off (`35`, which is also as low as it goes).
- **Binoculars fade start** and **Binoculars fade end**: how far through raising the
  binoculars the weight starts to ease off (`0`, as they start to come up) and is off (`0.8`,
  which is also as late as it goes; the game zooms in at `1`). The whole raise takes 0.43
  seconds.
- **Fade steps**: how many steps the weight takes from full to off (`10`). More is smoother.

The values are kept in the mod's own file, `%LOCALAPPDATA%\Stalker2\Saved\PaniniPress\settings.sav`,
not in your game saves, so they are the same for every save. Delete that file to go back to the
defaults. The mod doesn't change your upscaler, world FOV, or clock.

Panini Press is a standalone Zone Kit Blueprint mod. It doesn't need a mod manager, UE4SS, or an
ini edit. If `Engine.ini` or another mod sets `r.LensDistortion.Panini.D`, remove that so only one
thing controls the projection.

If you see ghost shadows around lamps, walls, or fences with TSR, switch anti-aliasing to
another method and back to clear it. DLSS DLAA at 100% with VSync on has been clean in testing.

Known limits:

- The tab's text is English in every language.
- Gamepad bumpers and console platforms are untested. So is aiming a scoped weapon, though the
  game's data suggests aiming narrows the camera's view by a fifth at most.
- A camera that cuts in one frame from a wide view to a very narrow one, other than the
  binoculars', would still meet the engine fault on that frame. None is known.
- The 35 degree limit clears the engine fault for a view up to 7,680 pixels wide. On a wider
  one, raise **FOV fade end**.
- It shares the Options screen with other mods that add a tab the same way, Time Zone 1.2
  among them. Tested with Time Zone and a probe tab, in both tab orders, with Q/E and the mouse.

## How it works

The Options screen is only open while the game is paused, and a mod's subsystem stops ticking
then. So the mod has two parts:

- `BP_PaniniPress`, the subsystem, applies the values in gameplay and keeps one
  `WBP_PaniniPress_Options` widget in the viewport.
- `WBP_PaniniPress_Options` is never seen and takes no clicks. A widget keeps ticking while
  paused, so four times a second, while a menu may be open, it looks for the Options screen,
  makes a heading and one of the game's own slider rows per setting, and adds the
  **Panini Press** tab. Every frame its tab is open it copies the rows' values into its
  variables, and it saves them when one changed. The subsystem reads those variables.

"A menu may be open" means the game is paused, the mouse cursor is shown, or there is no player
pawn (the title screen). The searches for the page and the tab walk every live widget in the
game, so they don't run during play.

### In gameplay

- **Panini weight** is the engine's `r.LensDistortion.Panini.D`. Every frame the subsystem
  compares the live value with the one it wants and sends a console command only when they
  differ, so a renderer reset is put right without a command every frame. The value it wants
  is the slider's times a fade from 1 to 0, in as many steps as **Fade steps**.
- **The fade** follows the camera's field of view: 1 at **FOV fade start** and wider, 0 at
  **FOV fade end** and narrower. That reaches the subsystem a frame late, and the binoculars
  cut to their zoom in a single frame at the end of a 0.43-second raise. So with the
  binoculars in hand the fade also follows the game's aim value, which climbs from 0 to 1
  through the raise: 1 up to **Binoculars fade start**, 0 from **Binoculars fade end**. At the
  defaults the weight eases off from the start of the raise and is off 0.09 seconds before the
  cut.
- **Every value is held within its row's range** before it is used, so a hand-edited settings
  file can't take one past a limit, and the start of each fade is also held to its end. The
  ends are the limits that matter: the pass is never on for a view under 35 degrees, nor
  from 0.8 of the binoculars' raise. The pipeline reads these limits back out of the cooked
  Blueprint before it deploys.
- **Hands distance** scales `MPC_FOV.TanFOV`, which the game's first-person materials read, so
  it follows your FOV setting. The game rewrites that value through aiming and item use, so
  the subsystem puts it back every frame. It tells its own value from a new one of the game's
  and takes the new one as the base, so the scale never compounds.
- **Hands FOV** is the player camera's own first-person field of view. It is set twice a
  second, when the subsystem reads the settings from the widget.

### The tab

The game builds its tabs and pages natively when Options opens and ignores any added later, and
a Blueprint can't build a page. So the tab borrows the Game page:

- A copy of the game's tab button, labelled **Panini Press**, is added after the last tab, so
  after Accessibility or after another mod's tab. It copies its text style ids from the game's
  tab, because the tab class's own defaults are misspelt and give a fallback font.
- While the tab is closed, the mod's heading and rows are detached from the Game page, so a
  native refresh cannot show them in **Game**.
- The game selects the tab itself, by a click or by Q/E, and draws its underline. The mod
  reads that selection from the tab's underline: one frame after the game selects
  **Panini Press**, the mod attaches its rows, collapses the Game page's own rows and focuses
  **Enabled**. As soon as the game selects another tab, it puts everything back. Waiting a frame
  lets another mod whose tab was just left restore the Game rows first.

When the game selects an added tab it asks for a page that doesn't exist and shows
Accessibility, so the mod shows the Game page instead. The mod binds no clicks or keys and
never touches any tab's underline, so other mods can follow the same selection.

For half a second after the tab opens, the widget takes its page and **Enabled**'s focus back
if native code moves them: the game can show Accessibility again, or return focus to the row
that had it when the tab last closed. Only a row under the pointer is left alone.

### The rows

Three things the game's slider row doesn't do for a mod, which the widget does itself:

- **Value text.** The row only ever draws a whole number or a percentage; the game's one decimal
  slider is a separate class with its own formatter. The widget keeps each row's `ValueText` and
  writes it every frame: the stepped value for a decimal, no fraction for a whole number.
- **A toggle.** The game's toggle row hides its state, and a Blueprint can read it but not set it,
  so a saved "off" could not be shown. **Enabled** is a slider with two positions whose value text
  reads Enabled or Disabled. The slider row styles its value text for numbers (larger, forced to
  upper case), so the widget copies the row's label style onto it, which is the style the game's
  toggle rows use for their value.
- **Descriptions.** The game keeps its own selected row, which the pointer and the arrow keys
  both move, and draws it with a different background texture. It doesn't tell a Blueprint, and
  Slate focus doesn't follow it, so the widget reads each row's background image and describes
  the row drawn as selected. The pointer entering a row also counts, in case that texture can't
  be read. A resting pointer doesn't mask the arrow keys, and crossing a gap keeps the last
  description. It starts with **Enabled** if there is no selection on opening.

The description panel is shared with the game's tabs, and the game writes to it too:

- The widget caches the panel's text widgets and writes their text every frame while its tab
  is open, because the game can write its own description without the mod's selection changing.
- The subsystem adds the options widget at ZOrder -1000 so it ticks before the Options menu
  draws. The game's rows still tick later in the same frame, so a second instance of the widget
  (the panel writer) sits last in the overlay that holds the Options pages. It writes the panel
  after the rows and before the panel draws, so no other text flashes up first. Slate sizes the
  panel before either widget ticks, so the writer then has the panel measured again; otherwise
  the title's outline keeps the previous title's size for a frame.

A drag leaves a row between steps, so the widget stores the stepped value and moves the bar onto it.

The page is rebuilt every time Options opens, so the rows are made again each time. The list
is found as the parent of the page's own Autosave row, and a row's label as the text widget
named `NameText` that the row owns; the game exposes neither directly. A row's background image
is the first child of the overlay around that label's box. Labels are written and the backgrounds
found after the rows are attached on every tab open, so a row doesn't keep its native template
label. The heading is `WBP_PaniniPress_Heading`, a child of the game's text widget carrying the
style of the page's own "Visualization options" heading.

See the [shared Blueprint workflow](../../shared/docs/modding-notes.md#reusing-the-blueprint-workflow)
for adapting this to another mod, or the
[hitch isolation checklist](../../shared/docs/modding-notes.md#investigating-gameplay-hitches)
to compare a mounted build against a session without Panini Press.

### Left for a later version

- One hands-size setting in place of **Hands distance** and **Hands FOV**. The two are the
  same lever, and Hands FOV's effect depends on how wide the view is (see
  [the notes](../../shared/docs/modding-notes.md#a-wider-view-without-stretch-2026-12-17-for-the-next-panini-press-version)).
- The pointer signal and the half-second focus hold may not be needed now that the selected
  row is read from its background. Taking either out needs a new paste and a retest.
- The options widget's Blueprint keeps one unused variable, `LastFocusedRow`, from an earlier
  revision.
- The tab's text in the game's other languages.

## Build and test

```powershell
cd mods\panini-press\scripts
.\pipeline.ps1 -Setup
```

Setup generates the two Event Graphs and creates the assets in the Zone Kit plugin. Then, in Zone
Kit, select `PaniniPress` and open [copy_window.cmd](scripts/copy_window.cmd) from the mod's
`scripts` folder. It reads the generated pastes from `build\panini-press`. For each copy, open the
asset's Event Graph (the **Graph** tab for the widget), select everything, delete it, and paste:

1. `WBP_PaniniPress_Options`
2. `BP_PaniniPress`

Compile and save each, close Zone Kit, and run `.\pipeline.ps1` to verify, cook, and deploy. Use
`-SkipDeploy` to only cook.

Between the cook and the deploy the pipeline runs [cooked_caps.py](editor/cooked_caps.py),
which reads the cooked subsystem's bytecode and refuses to deploy unless every setting goes
through a clamp with its row's range and each fade's start is held to its end. A pin that
loses its link when a graph is pasted compiles without complaint, and nothing else would
notice.

Change a graph's revision in [blueprint_spec.py](editor/blueprint_spec.py) whenever its
generator's output changes: the verify stage then refuses a Blueprint that still holds the old
paste. A setting's label, description, range and step are part of the graphs. Its default is a
class default: change it, run `.\pipeline.ps1 -Setup` and then `.\pipeline.ps1`, with no paste.
A default only reaches a player who has never moved that row, or who left it on the old default:
the settings file keeps only the values that differ from the defaults it was saved under.

Package is only needed when the plugin has no `Autogenerated_*_WorldSubsystemData` asset yet, or the
verify stage says it lists the wrong subsystems. It writes that asset in its first seconds, then
starts a cook the pipeline repeats anyway, so it can be cancelled once its progress bar appears.
The setup stage prints which case applies.

Tests for the two generated graphs. They run the subsystem's graph against a fake game, and
fail if a graph's output changes without a new revision:

```powershell
cd mods\panini-press\editor
python -m unittest test_build_graph
```

For the PC release ZIP, put the cooked `NewContent` and `OverrideContent` triplets (`.pak`,
`.ucas`, `.utoc`) under a single `PaniniPress` folder, to extract into
`Stalker2\Content\Paks\~mods`. Use all six files from the same cook.

For the in-game check:

1. On the title screen, open Options. A **Panini Press** tab should follow Accessibility, and
   Options > Game should show none of the mod's rows. Click **Panini Press**: only its heading
   and nine rows should show, spaced and styled like the game's own rows, with the underline
   under **Panini Press**. With no settings file yet they read Enabled, Panini weight `0.45`,
   Hands distance `1.5`, Hands FOV `110`, FOV fade start `50`, FOV fade end `35`, Binoculars
   fade start `0.0`, Binoculars fade end `0.8` and Fade steps `10`. **Enabled** should take
   focus and its description should replace the previous tab's without moving the mouse.
   Return to Accessibility and press **E** to enter Panini Press again and confirm that all
   nine labels still match their settings. Click Game and another tab, and check that native
   Q/E navigation still works in both directions, with the underline under each selected tab.
   Repeat from the pause menu, and beside another mod's tab (see the skill's
   `references/two-mods.md`, Testing it).
2. With the pointer away from the rows, move between them with the arrow keys, down to **Fade
   steps** and back: the panel on the right should show the name and description of the white
   row each time, and the list should scroll if the last rows are off the screen. Hover each
   row: the panel should follow, and the outline around the name should change size once,
   without a jump. Leave the pointer over a row and use the arrow keys again: the panel should
   follow the white row, not stay on the hovered one. Then hover a different row: the panel
   should follow the pointer again. Change each row with the mouse (arrows and dragging) and
   with the keyboard; a drag should land on a step, and no row should go past its range. Go
   Back and reopen Options. The rows should be back with the values you left.
3. Load a save in a spot with a clear object at the edge of the screen. Compare weights `0`,
   `0.45`, and `1` without moving the camera. Check the watch and a weapon at hands distance
   `1` and `1.5`, and hands FOV `0` and `110`, including while aiming. Each change is made in
   the pause menu's Options and should show within half a second of resuming. Set **Enabled**
   to Disabled: the view, hands and watch should go back to vanilla, and return when re-enabled.
4. With every setting on, take out the binoculars: nothing should change, in the view or the
   hands. Raise them: the edges of the view should ease out to the game's own stretch as they
   come up, before the view cuts to the zoom, and ease back as you lower them. Raise and lower
   them at least 15 times at full zoom (zoom in with the wheel first; the zoom level is
   remembered), lean while they are raised, and switch to a weapon while looking through them.
   The game should not crash. Aim a scoped weapon: the view should look as it always did.
   `Stalker2.log` should show `r.LensDistortion.Panini.D` stepping down to `"0"` on each raise
   and back up on each lower.
5. The fade rows. Set **Binoculars fade start** to `0.8`, the same as the end: the weight
   should cut off late in the raise, not ease. Set the start to `0` and the end to `0.3`: it
   should be off early in the raise. Set **Fade steps** to `2`, then `40`: the ease should be
   two visible jumps, then smooth. Set **FOV fade start** to `120` and **FOV fade end** to
   `100` and aim a weapon: if aiming narrows the view, the edges should ease toward the game's
   own stretch. Put them back, and repeat step 4's raises with the binoculars' rows at their
   most extreme (start `0.8`, end `0.8`, steps `40`): the game should not crash.
6. Quit, restart, and confirm the values stuck and `Saved\PaniniPress\settings.sav` exists.
