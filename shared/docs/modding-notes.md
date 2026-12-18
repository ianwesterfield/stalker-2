# S.T.A.L.K.E.R. 2 modding notes — everything we learned the hard way

Reference distilled from the molotov build (2026-10). The README covers _what_ the mod is;
this is the _how_ and the traps. Game version 2.0.x, UE 5.5, Zone Kit SDK, UE4SS 3.0.1-experimental.

## Personal-stash quest-item prototype

- Audited Steam 2.1.0 image SHA-256:
  `2bd3f115b959a8eee7e5c4b42b0142dd0025bd437e1014f92dfc60b9afee5479`.
  Offsets below are RVAs/field offsets for this image only, not portable signatures.
- Public [Send to Stash](https://github.com/tinbtb/stalker2-send-to-stash) research
  identified native transfer functions and the menu ABI. That mod intentionally retains
  quest-item restrictions; it is not installed or used as our implementation.
  Local disassembly and read-only live checks established this prototype's inventory scope.
- `InventoryNew`'s vtable at RVA `0x8CE7BE0`, slot `0x628`, calls native menu-permission
  builder `0x59D71A`. The inline model is at inventory `+0xB70`, with a `0x20` header
  and 27 rows of `0x38` bytes. Each row begins with visibility/enabled bytes; action
  enum is at row `+0x18`. Model-builder `0x31839E2` fills it before
  menu-show `0x3183CEE` refuses to show a menu with no enabled visible actions.
- Live personal-stash comparison: quest item `0x300030DF` had all 27 rows hidden;
  ordinary item `0x30004500` had actions 17/18 (deposit/stack) and 19/20 (drop/stack).
  Container at inventory `+0x6E0` had UID `0x38000001`, matching manager `+0x80`.
  Inventory `+0x6B8` and item owner UID both identified backpack `0x38000000`.
  These observed UIDs are examples, not hardcoded identities.
- Manager pointer RVA is `0xA2C85F8`; item pool begins at `0xA74B120`.
  Native UID lookup uses the low 27 bits, linked chunks of 4096 entries, `0x10`
  chunk header, and `0x88` item stride. Verify item `+8` equals the requested UID.
  Owner pointer is `+0x20`; owner UID is `+8`; quantity is item `+0x44`.
  Permission builder tests bit `0x200` in the item flags at `+0x40` to block actions;
  bit `4` denotes equipped state. Live protected/unprotected flags were `0xD301`/`0x9101`.
- Prototype calls the original builder first and exposes only native deposit rows 17/18,
  or retrieval rows 1/2, when open-container UID equals the actual personal stash UID
  and item ownership matches backpack/stash. Other menu bytes and item flags stay unchanged.
  The existing native action handler at `0x3405B48` performs the transfer. No item cloning,
  global de-questing, or native instruction patching. Only one verified vtable slot changes.
- Policy/memory-fixture tests and unsupported-host rejection pass. On 2026-11-06
  Ian successfully deposited and retrieved quest items, including storing Skif's
  pistol. The log confirms native activation and deposit/retrieval menu overrides; the
  supplied storage screenshot retains the pistol's protection icon. Persistence,
  other-container negative cases, and quest progression remain live-test requirements.
  Right-click is the explicit prototype interface;
  drag/drop, double-click, and take-all are not unlocked.

## Game data layer

- Gameplay cfgs ship **binarized** (`.cfg.bin` v2 = string pool + index tree) in
  `pakchunk0-Windows.pak` (unencrypted, V11, Oodle). Decode with [shared/tools/bin2cfg.py](../tools/bin2cfg.py).
- Engine reads loose plain-text `.cfg` and mod paks as an **overlay**; new files under
  `GameData/**` are auto-registered. Cross-file inheritance:
  `Name : struct.begin {refurl=../ItemPrototypes.cfg;refkey=GrenadeRGD5}` — DLC paks are the
  ground truth for the syntax.
- `{bpatch}` merges by struct name **at root level only** — nested `{bpatch}` silently does
  nothing (tested v1–v7 on ItemGeneratorPrototypes).
- **New entries need `{refurl}`, not just `{bpatch}`.** A mod cfg in a `GameData/<Collection>/`
  subdir only registers its NEW root structs if the file binds to the vanilla collection via
  `{refurl=../<Collection>.cfg;refkey=<existing sibling SID>}`. `{bpatch}` edits an existing
  entry by name but does **not** bind the file, so plain new entries beside it are dropped in
  silence. Cost ~6 game restarts to isolate: a node that worked kept working only because an
  unrelated `refurl` entry sat in the same file; deleting that entry killed the others while
  the `{bpatch}` in the same file carried on working.
- Items resolve to their `refkey` parent when the child prototype is missing — purchased
  molotovs in a save transmuted to RGD-5s when the mod was disabled. Permanent; rebuy.
- Stale pak gotcha: UE mounts **any** pak under `Content\Paks` — renaming `~mods` does not
  disable it. A duplicate pak double-registered locres and broke item names.
- cfgs have **no comment syntax** — no `--`, `//` or `#`. A comment header fails the parse.
- cfgs can reference plugin assets: `Texture2D'/MolotovBottle/T_MolotovIcon...'` resolves
  the same way the mesh prototypes already point at `/MolotovBottle/SK_MolotovBottle`.

## Quest scripting (the only inventory-removal verb)

- There is **no native item-removal API** — all 42 `CustomConsoleManager*` classes were
  enumerated; `XCreateItemInInventoryByID` adds, and a negative count silently no-ops.
  `EQuestNodeType::ItemRemove` is the only way to take an item off the player.
- Lua drives it: `CustomConsoleManagerAA:XStartQuestNodeBySID("<node>")` fires a node directly,
  even when its host quest was never started.
- Firing a node **starts its host quest**, which then runs that quest's own
  `LaunchOnQuestStart` chain — hosting on `Bossfight_EquipTEST` dumped its whole dev loadout on
  every craft. Host on a vanilla quest with **zero nodes** (only 13 exist;
  `AnomalyTestMapSpawnOnStart` is the one in use) so there is nothing to cascade.
- **New quests never register** — only new _nodes_ do. Don't ship a `QuestPrototypes` file.
- Node fields are `ItemSID` / `ItemsCount`. The names `ItemPrototypeSID` / `ItemsCount` appear
  only _inside_ `Conditions`, where values are wrapped as
  `struct.begin VariableType=... VariableValue=... struct.end`.
- Nodes chain through `Launchers[N].Connections[N].SID` — these are **incoming** links (each
  node declares what launches it); `If` branches are picked by `Name = True` / `Name = False`.
- `refkey` also inherits the parent's `Launchers`. Override with an explicit empty
  `Launchers : struct.begin / struct.end` on any node that should only fire manually.
- **An `If` node fired directly does NOT evaluate its Conditions** — it runs the True branch
  regardless (a craft fired with an empty pack still crafted). Gate in Lua instead.
- `PlaySound` takes an `AKEventPath` Wwise asset plus a `SoundLocation`; `0,0,0` is what
  vanilla uses for music, i.e. non-positional 2D.

## Grenade system

- Quick-slot cycling keys off the **`EGrenadeType` enum**, not item SID. The exe already
  defines `::Molotov` and `::Dynamite` (cut content) — claim the native value and the item
  gets its own cycle slot. Enum found via ASCII regex scan of the exe
  (a one-off exe string scan, not kept).
- No impact-detonation cfg property exists (grenades are timer-only). Runtime solution:
  native `/Script/Stalker2.Grenade` has `OnHit` + `Explode()` UFunctions and a live
  `TimeToExplosion` float. Hook `OnHit`, set a flag, detonate from a tracker loop.
- **Never** unwrap the `FHitResult` hook param or call `Explode()` inside the physics
  dispatch — access violation at the landing moment. Hook body sets a flag only.
- Manual `Explode()` **bypasses** the engine wrapper that applies cfg
  `ConcussionEffects`/`NPCConcussionEffects` — NPCs flinch but never ignite. Fix: sweep
  `FindAllOf("Obj")` in radius, `CppMediator:GetGUID(npc)` →
  `RK:XApplyEffectOnNPCByUID("MolotovBurning", uid)`.
- `TimeToExplode` counts from **release** (no cook-off while held).
- `ExplosionPrototype` has separate ground / **InAir** / Underwater VFX slots — override
  ground _and_ in-air, short fuses airburst.
- Raw-spawning anomaly BPs (`BP_ClassicFireAnomaly_C`) = native AV that `pcall` cannot catch
  (they need spawner-system context). `BP_BonFire_C` and friends are self-contained and safe.

## Calling hidden native functions from Blueprints

Zone Kit Blueprints can call native game functions that aren't marked as Blueprint-callable,
as long as the function takes **no parameters**. Use **Set Timer by Function Name** (`K2_SetTimer`):
- Wire the target object to `Object` and enter the native function name.
- Use a short positive `Time` such as `0.01`. Zero or less clears the timer instead of firing it.

The timer binds a weak dynamic delegate by name and calls the function through `ProcessEvent`.
That path doesn't check whether the function was marked for Blueprint use. If the target object
is destroyed before the timer fires, the call is skipped.

Rejected cases:
- `K2_SetTimer` rejects a function that takes parameters.
- Hidden native functions with parameters remain unreachable this way.

Proven in game in MolotovFire r29: crafting calls `InventoryNew:UpdateInputDependent` on the open
backpack, and its counts update immediately. Check that the widget is valid and `IsRendered`
before scheduling the call. The legacy Lua notes record crashes when this function ran on a
closed backpack.

To find candidates, use the UE4SS object dump (`ue4ss\UE4SS_ObjectDump.txt`). A `Function` line
with no following `...:<Function>:<Param>` property lines takes no parameters.

## Reaching hidden sub-objects from Blueprints by object path

A property that isn't Blueprint-visible can't be read, but the object it points to can still be
resolved by its **object path** when that path is predictable:
- Build the path as a string, starting from **Get Path Name** on a reachable object.
- Convert it with **Make Soft Object Path** → `Conv_SoftObjPathToSoftObjRef` → **Resolve Soft
  Reference** (`K2Node_ConvertAsset`), then cast. Soft references resolve any live object, not
  only assets, and a path that doesn't exist resolves to nothing.
- Don't call `Conv_SoftObjectReferenceToObject` directly. It is internal-use-only, and pasting
  silently drops call nodes for such functions, leaving their consumers unconnected.

Widget children live at `<user widget path>.WidgetTree_<number>.<child name>`. The tree number
isn't readable, but trees take descending numbers as a widget initializes its children, so a
child widget's tree sits a small fixed offset below its parent's. The parent tree's name comes
from **Get Outer Object** on the child widget; scan a range of offsets until one resolves.

Proven in game in MolotovFire r40: `ImageWidget.ImageObj` is hidden, so the craft menu filter
resolves `<slot ItemImage>.WidgetTree_<n>.ImageObj` (offset 4 for inventory slots), reads the
image brush's dynamic material, and matches its `Icon` texture name. The slot's and the image
widget's own `IconSettings.Brush` hold shared base materials, not the item's icon.

The UE4SS object dump shows live paths; use it to learn the names and typical offsets.

## Driving the game clock from Blueprints (Time Zone, formerly Zone Clock)

`TimeManager` exposes no reflected functions, so Time Zone drives the clock through console
commands via `KismetSystemLibrary::ExecuteConsoleCommand` (null `SpecificPlayer` routes through the
first player controller; X-commands and the engine's `set` both work in shipping). The mechanics
below were measured live with a temporary UE4SS Lua probe:

- **The visible HUD/PDA clock and the sky run on TimeManager's weather time.**
  `XSetWeatherTime H M S` snaps them persistently — this is the only command that moves the
  visible clock. Verified: night turned to afternoon daylight instantly.
- `XSetGameTime H M S` sets only the internal counter `GameTimeSecondsDouble`
  (visible seconds = counter × `RealToGameTimeCoef`, epoch `StartDate` in `CoreVariables.cfg`).
  The display never re-derives after a jump (per-tick increments only), so this command alone
  looks like it does nothing.
- `GameHours`/`GameMinutes` are per-tick reflections: writing them snaps the display for one tick,
  then it reverts. `CurrentDate` is a plain FDateTime that drives nothing visible, and the `set`
  command can't import FDateTime anyway.
- Direct Lua writes of `TimeManager.SpeedFactor = 0.0416667` measured 1.00 s/s visible clock and
  1.0000 world dilation, but that did not establish safety for all gameplay systems. In the later
  r5 playtest, walking inside a whirlwind anomaly became intermittent while aiming/camera stayed
  normal. Switching to Game immediately recovered walking. r6 removes the reduced-rate command
  and corrects absolute time every second at normal rates. In the r6 playtest, walking was normal,
  but anomaly escape failed and HP refilled immediately after reaching zero; Game mode allowed
  normal death. r7 removes `XSetGameTime` entirely, leaving internal gameplay time running normally
  and syncing only weather time. In the r7 playtest the PDA stayed synced to local time, whirlwinds
  damaged the player and could be escaped, and a gravitational anomaly behaved normally. Avoid
  per-anomaly `SpeedFactor` exceptions: other gameplay systems likely depend on the same timer.
- Do not infer success of a `set` console command from a direct Lua property write or a "sent"
  log entry; those are different paths.
- `XSetTimeSpeed <multiplier>` (what quests use, e.g. `10` during emissions) resets `SpeedFactor`
  **and dilates the whole game**: Zone Clock r2 sent `0.0416667` and movement went unplayably
  slow-motion, with MCM's tab vanishing from S2MM until `XSetTimeSpeed 1` restored it. Only ever
  send `1`.
- Vanilla quests set absolute time through a native quest node (`EQuestNodeType::SetTime`,
  `InGameHours`/`InGameMinutes` — Faust bossfight, Benchmark), not through any console command.
- The S2MM settings actor appears ~25 s after level load; a mod reading settings each tick picks
  them up late but reliably.

Kyiv time is computed in Blueprint math from `UtcNow`: UTC+2, or UTC+3 between 01:00 UTC on the last
Sunday of March and of October. The last Sunday is day 31 minus
`((ToUnixTimestamp(day 31) / 86400) + 4) % 7` days, using Int64 math.

### Sky-only time offset probes (2026-12-11)

Goal: advance the sky by one hour without offsetting the PDA's selected Time Zone source.
Two temporary UE4SS probes ran with Time Zone active; neither sent clock commands.

- `WeatherController.SolarTime` is in hours and follows the visible time. Direct Lua writes
  and `set WeatherController SolarTime <hours+1>` both accepted the value immediately, but
  it was overwritten before the next 250 ms sample. Neither advanced the observed sun.
- `StartSunRiseTime`, `EndSunRiseTime`, `StartSunSetTime`, and `EndSunSetTime` were
  `4.5`, `5.5`, `20.5`, and `21.5`. Shifting all four one hour earlier persisted for
  11 seconds, but did not change the observed sky colours or sun trajectory around 22:20.
  This was already nighttime; an effect during twilight remains untested.
- `SunPositionCurve` is a `CurveLinearColor`, not a `CurveVector`. Its sampled values change
  between the current hour and hour+1, but a changed curve sample alone is not a rendered result.
- Hooks on `CurveLinearColor.GetLinearColorValue` and `CurveFloat.GetFloatValue` registered
  successfully, then observed zero calls over the 18-second probe. That reflected-hook route
  did not intercept this live weather-rendering path. Both hooks were removed afterward.
- The PDA can alternate between adjacent minutes near a minute boundary under the existing
  one-second sync. This is consistent with its vanilla-speed advance between corrections;
  the probes did not introduce a one-hour PDA offset.

- `WeatherController.EnvironmentMPC` is `/Game/_Stalker_2/Materials/MPC/MPC_Environment`; its
  `WEATHER_TimeOfDay` scalar matches `SolarTime` in hours (22.826 at 22:49). A UE4SS hook on
  `/TimeZone/BP_TimeZone.BP_TimeZone_C:OnTick` registered but fired zero times, so the +1 h
  and +12 h writes were never applied. That run is inconclusive, not evidence the MPC is ignored.

No sky-only setting is shipped. A curve-asset or lower-level rendering approach would need
separate investigation and visual validation; these negative probes do not establish impossibility.
The temporary probe was removed from the game, and Time Zone's Blueprint was left unchanged.

### Sunset-window probes (2026-12-12): the sky-only lever exists

`SkySunProbe` (UE4SS, game `Mods` dir, disabled after the runs) finished the two loose ends above
with Time Zone's source set to Game. Confirmed in play, with visual observation:

- **The sunset window drives the rendered sky.** With `StartSunSetTime`/`EndSunSetTime` pinned to
  23.0/23.5 by direct Lua writes every 250 ms, the sky stayed day-bright at 21:00 and 21:20
  (vanilla sunset is 20.5–21.5), and the sunset happened at 23:10 instead. Restoring 20.5/21.5
  brought normal sunset back at 21:00 immediately. The 2026-12-11 "no effect" result was an
  artifact of testing at night; something does overwrite the values (~11 s), so they must be held.
- **The MPC route is dead at runtime.** `KismetMaterialLibrary.SetScalarParameterValue` on
  `MPC_Environment` `WEATHER_TimeOfDay` applied cleanly (readback 2.0), but pre-read checks showed
  the engine rewrote the scalar on 149/150 cycles — WeatherController reasserts it every frame.
  No polling loop can win; only a per-frame post-controller hook could, and that is not worth it.
  A "went dark at noon" observation during this phase is unreliable (99% of frames showed the
  engine's value; full-moon nights also confound "dark").
- Full `MPC_Environment` scalar dump captured in UE4SS.log (18:34 run): includes `MW_Winter`,
  `MW_SnowMultiplier`/`MW_SnowPower`/`MW_SnowHeight`, `LIGHT_MoonLatitude`/`LIGHT_MoonLongitude`,
  `LIGHT_SunShadowAmount`, sun/moon halo params. `/Game/light/MPC/MPC_SkyandMoon` exists in the
  asset registry but was not loaded (`StaticFindObject` returned nothing in-level).
- **S2MM settings reload from the save.** Loading an older save restored the Time Zone source
  stored in it (Local), silently overriding the value chosen since. Any probe or playtest must
  re-set the source after loading; the probe self-arms by pinning weather time and waiting for
  the pin to hold.
- **The engine's `set` console command works for these properties.** A holder sending
  `set WeatherController StartSunSetTime 23.00` / `EndSunSetTime 23.50` every 250 ms held the
  values on 99/99 read-back cycles (zero reverts) with the same visual result as the Lua-write
  run: day-bright at 21:00, sunset at 23:10, clean restore. A Blueprint-only Time Zone can
  therefore hold seasonal sunrise/sunset windows itself via `ExecuteConsoleCommand`; no UE4SS
  component is needed (r9 design).

### Sun-position curve findings (2026-12-13, Time Zone r10–r12)

- **`SunPositionCurve` channels** (corrected 2026-12-14 from an EzExport of the vanilla asset;
  the SkySunProbe v5 decode mislabeled R as B, which left the light on the horizon all day):
  R = light pitch (negative elevation; vanilla noon −29.6); G = light azimuth as world yaw
  (compass + 90; noon = 270), unwrapped with G(24) = G(0) + 360; B = moon elevation (= −R at
  night, 0 by day); A = anti-light azimuth (G − 180) at night, 0 by day. One curve drives sun
  *and* moon: the vanilla moon arc peaks ~37° with a hand-off (frozen G) inside the sunrise
  window; the vanilla data has seams of its own at midnight and pre-dawn. EzExport filter
  gotcha: the path includes `.uasset`, so use `(?i)light/SunPosition`, not an anchored `$`.
- **`set` also works for object-reference properties.** `set WeatherController SunPositionCurve
  /TimeZone/Sun/<name>.<name>` repointed the property at cooked plugin curves (SkySunProbe v7
  read back the live property); the curves were resolvable at runtime without any explicit
  loading or hard references.
- Curve keys import via `CSVImportFactory` (`ECSV_CURVE_LINEAR_COLOR`) in headless Zone Kit;
  set `import_curve_interp_mode` explicitly.
- **Once-a-second clock corrections ghost under TAA.** At vanilla 24× the weather clock gains
  ~24 s between one-second syncs; the snap-back moves the sun/moon ~0.1°, which TAA renders as a
  fan of ghost copies (very visible on the moon through binoculars) and which also caused the
  long-documented PDA minute flicker. Fix (r12): send `XSetWeatherTime` every tick — the
  correction drops to ~0.4 s of game time (~0.002° of sky motion), sub-pixel. Window/curve/speed
  commands stay on a one-second gate.
- **The sky's color palette is keyed to the raw clock hour, not the windows** (SkySunProbe v8,
  an hour sweep with winter windows and curve held): the western horizon glowed warm at 19:00
  and 20:00, faded through 21:00 and was fully dark by 23:00 — vanilla's own evening schedule,
  regardless of the windows' 16:52 civil dusk. The per-weather color curve families
  (`/Game/light/Curves/<Weather>/*HorizonColor`, `ZenithColor`, `LightColor`, ...) run on
  vanilla's 24-hour script; the windows drive day/night state and the sunset *event*, the hour
  drives the *palette*. Fixed in Time Zone by re-timing the 924 hour-keyed curves (of 970; the
  rest are non-hour transfer functions, FModel-exported once to a repo vault) onto the season's
  real schedule and cooking them as OverrideContent at mirrored /TimeZone/light/Curves paths —
  plugin OverrideContent redirects work fine for small data-only assets. Twilight decay is
  pinned at an absolute ~1.33 h from the window edges so long nights don't stretch it.
- **Live horizon color follows a preset curve swap** (SkyPaletteProbe v9, 2026-12-15):
  initial Cloudy and Clearly trials held the write through +2 s but stopped before measuring
  the swapped color because the original curve was no longer findable. After adding a reload
  by path during sampling, a full Clearly trial matched the borrowed zenith RGB at +2, +8,
  and +14 s, then returned to the original RGB after the automatic restore. The loaded Cloudy
  control preset's horizon reference stayed unchanged at all three samples. A visual change
  was reported tentatively; no screenshots were captured. A second trial with Cloudy active
  also matched the borrowed zenith RGB at +2, +8, and +14 s, then returned to its original
  horizon RGB after restore. Per-preset isolation is verified when Cloudy was loaded as a
  control during the Clearly trial.
- **Zone Kit blocks the direct Blueprint write** (compile probe, 2026-12-15): editor Python
  could see the nested fields, but the Blueprint compiler reported that `SourcePreset` and
  `WeatherState` are not Blueprint-visible, the nested structs cannot be broken with generic
  nodes, and `WeatherState` is not Blueprint-writable. The missing pins are a consequence
  of those access restrictions, not a bad paste. The UE4SS result still stands; the baked
  palette remains the working path for Time Zone without UE4SS.
- **A cooked Blueprint can drive the rendered sky through its material, no UE4SS**
  (SkyPaletteSelectorProbe, 2026-12-15). A scratch plugin mirrored
  `/Game/light/Clouds/Materials/MI_SkySphere` and re-parented it to a plugin copy of
  `M_SkySphere` whose emissive output blends toward a flat color by a scalar in the plugin's
  own material parameter collection. A `ModWorldSubsystem` Blueprint wrote that scalar from
  `OnTick` with `SetScalarParameterValue`. Zone Kit classified the mirrored instance as an
  OverridePackage by itself, and its GUI **Package** ran the whole cook and staged both
  container triplets, not only the subsystem registration. In game the sky cycled through
  normal, magenta and green with no keybind (reported by Ian; no screenshots, and the clock
  and sun were not checked separately). This proves the selector only: flat test colors on
  the sky dome. The sun light, fog and other palette curves never pass through this material.
  The material receives the controller's `Zenith Color` and `Horizon color` already sampled at
  the clock hour, and the object dump shows no reflected function that returns the current
  weather, so a Blueprint cannot simply look up the right preset's colors at another hour.
- **The sky dome is the wrong lever for day/night timing** (vault analysis, 2026-12-15). The
  per-weather `ZenithColor` and `HorizonColor` curves are close to flat placeholders: zenith
  stays near (0.077, 0.095, 0.156) at every hour in Clearly, Cloudy and Rainy, and horizon is
  constant in Rainy. Of the 970 vault curves, 671 vary by under 1% over the day. The timing
  lives in about 300 curves the controller applies to components: sun `Intensity`
  (0.1 to 60000), sky light, atmosphere scattering, fog and clouds.
- **`set` retargets one curve inside one preset, by object name** (Zone Kit editor,
  2026-12-15). This command changed exactly one field on the Clearly preset:
  `set DA_ClearlyPreset WeatherState (DirLight=(Light=(LightColor=(Curve=<asset path>))))`.
  The other 96 curve references and the Cloudy preset stayed identical,
  because struct import text assigns only the named fields. With the class name
  (`set WeatherPresetDataAsset WeatherState (...)`) the same text lands on every preset.
  Several fields can share one command, comma-separated. Unquoted asset paths resolve, as
  they do for `SunPositionCurve`. All ten presets keep their 97 curves at
  `/Game/light/Curves/<Weather>/<Weather><Field>`. PresetCurveProbe's 21 exact commands were
  executed in the editor and checked against every preset's exported state, including a
  clean restore.
- **The per-preset `set` works in the cooked game** (PresetCurveProbe, 2026-12-15). With
  Clearly active, Ian saw every phase of the loop: normal light, magenta by preset name,
  green by class, magenta again, and a clean return to normal. The plugin's curves were
  never loaded beforehand; the command's import text loaded them on demand, as it does for
  `SunPositionCurve`. The log shows the limits. A preset is only found while it is loaded:
  during the loading screen `DA_ClearlyPreset` was "Unrecognized class or object" four times
  and the class form found "No objects"; the other nine presets were never found. Neither
  form loads a preset (editor check). **Each failed by-name lookup cost about 25 ms**: nine
  per second made a 200 ms hitch in one frame, 44 times, which Ian noticed. The successful
  Clearly command added no measurable time. The full object path also works as the target
  (editor check), but its failure cost in game is unmeasured. A shipping design should hold
  the ten presets loaded and send commands on change, not every second.
- **`set` can rewrite a float curve's keys, but only the red channel of a color curve**
  (Zone Kit editor, 2026-12-15). `set ClearlyIntensity FloatCurve (Keys=((Time=0.0,Value=7.0),
  (Time=24.0,Value=9.0)))` replaced the keys and the curve sampled 7, 8 and 9 at hours 0, 12
  and 24. On a `CurveLinearColor`, `FloatCurves` is a fixed array of four and the command
  reaches element 0 only; `[1]`, `(2)` and tuple forms changed nothing. Of the 924 hour-keyed
  curves, 297 vary by more than 1% over the day: 192 floats and 105 colors. Runtime re-timing
  with no baked assets is therefore possible for the floats only; colors need baked variants.
  Untested in the cooked game.
- **A CSV header row becomes a zero key at hour 0** (2026-12-15). The curve importer keys
  every CSV row, and `Time,R,G,B,A` parses as time 0 with zero values. Sampled from the
  staged Time Zone assets: `ClearlyIntensity` reads 0 at 00:00, 0.54 at 01:00 and reaches its
  intended 3.0 only at the first key after midnight (05:33 in the December bake);
  `Sun_22_12_1` sweeps its yaw from 0 to 456 degrees over 00:00 to 00:15. Every sun and
  palette curve in the first 1.1 candidate carried this. A header-free CSV imports correctly,
  and the generators now write none. The 1.1 package was rebuilt the same day with
  `pipeline.ps1 -Curves`: the rebuilt `ClearlyIntensity` reads 3.0 from 00:00 through 01:00 and
  the sun curve's yaw moves smoothly from 452 to 456 degrees over the first 15 minutes. Setup
  now reads back each curve's first key after import. Not yet seen in game after midnight.
  `GetLinearColorValue` is no check for sun curves: it round-trips
  through HSV and mangles negative channels.
- **Year-round palette sets in Time Zone r13** (2026-12-15, working in game). The override
  bake is retired. The 297 hour-keyed curves that move more than 1%
  ship re-timed in 82 sets under `/TimeZone/Palette/P<code>`: the 672 sun-curve periods
  collapse to 82 solar schedules when dawn, sunrise, sunset and dusk must each agree within
  20 minutes (120 sets at 15 minutes, 48 at 30). The Blueprint looks its period's set code up
  in a class-default string and sends nine `set DA_<Weather>Preset WeatherState (...)`
  commands of up to 3.8 KB each, once a second, with the set folder substituted. In the
  editor those commands changed exactly the moving curve references on every preset and the
  vanilla folder restored them. Headless import of the 24,354 curves took 2.6 minutes, the
  cook about 3.5; the mod grew from 1 MB to 16 MB (8.4 MB zipped). Holding the nine presets in
  a Blueprint array variable is meant to keep them loaded so no lookup misses. In game on the
  Local source at 14:05 in December, setting Latitude to 70 turned the world to full night
  with the moon up (screenshot from Ian): the polar-night set, where the old bake kept
  daylight colors. That four-minute session's log has no `Unrecognized class or object`, no
  `No objects found with class` and no errors, so every command found its preset from the
  first sync on. Latitude −60 gave a bright day with the sun high overhead, the southern
  midsummer set. Not yet reported: the Game source round trip and whether any hitch remains.
- **Local ignored daylight saving and longitude; r14 adds a Longitude setting** (2026-12-15,
  in-game check pending). Local placed solar noon at 12:00 minus the equation of time all
  year: an hour early on DST, and off by the player's distance from the zone meridian. Solar
  noon is now `(Now − UtcNow) − longitude / 15` after 12:00, so DST comes for free. Neither
  curve family can slide in time at runtime, and each needed its own answer:
  - Sun curves are baked per noon shift, 22 buckets of 10 minutes from −1 h to +2.5 h:
    `Sun_<index>_<month>_<half>_<shift>`, 14,280 assets. The Kyiv set keeps one bucket.
  - Baking palette sets per shift would need 250 to 600 sets (40 to 100 MB). Instead every set
    is a day symmetric about 12:00, keyed by daylight per side and twilight length, and the
    Blueprint uses one set before 12:00 (matching today's dawn and sunrise) and another after
    (matching sunset and dusk). The warp maps 12:00 to vanilla noon and puts midnight at the
    middle of the stretched dark segment, so every set agrees at both switch hours; a test
    checks this on every moving curve. 95 sets cover latitudes −62.5 to 72.5 with any shift in
    range, at 30-minute buckets. The palette now follows the exact daily windows instead of the
    sun curve's half-month band. Cost: the night's darkest point sits at clock midnight, not
    solar midnight, and a polar day that ends before 12:00 jumps at the switch.
  - Editor housekeeping: `delete_asset` and `delete_directory` cost about 30 ms per asset,
    so replacing the 24,354 old palette curves took most of the setup run; and the commandlet
    took 4.5 minutes to boot with the plugin holding that many assets.
- **Calibration point for physically based light color** (Ian, 2026-12-15, about 44.3° N,
  clear enough to judge). Outside, the light was only faintly warm at 15:02 (sun 10.9° up,
  air mass 5.1) and red tones set in noticeably at 15:51 (sun 4.6°, air mass 10.9), about 38
  minutes before sunset. The game's re-timed palette already showed a rich golden hour at
  15:02: it scales vanilla's long stylized evening into the afternoon in proportion, so
  warmth follows the fraction of the afternoon elapsed, not the sun's height. A future
  version could drive the sun's `Intensity` and `Temperature` curves from air mass. Ian's
  western horizon is mountains, so the real sun leaves his view before the flat-horizon
  sunset the mod computes; compare sky color and twilight timing with him, not the disc.

### MCM from a Zone Kit mod (not used)

- The Zone Kit Python API can add functions and variables but not function parameters, and it can't
  create K2 nodes. An MCM stub Blueprint therefore can't be generated headlessly.
- S2MM 1.3.1's `S2MMCompat` is a cooked Blueprint plugin that declares a `ModConfigurationMenu`
  dependency and calls MCM, which shows that a separate MCM bridge plugin works.
- `E_MCM_SettingType` order: Bool 0, Int 1, Float 2, String 3, Transform 4, Vector 5, Rot 6,
  ComboBox 7, Keybind 8, Button 9.

### Mod settings in the vanilla Options > Game tab (no S2MM)

Probed 2026-12-15 with [mod-menu-probe.lua](../tools/probes/mod-menu-probe.lua); details and the
open questions are in the [probes README](../tools/probes/README.md#mod-settings-probe). Panini
Press r6 then did it from a cooked Blueprint: a heading and three slider rows appeared in Options
> Game on the title screen, styled and spaced like the game's own, added by a widget ticking while
the game was paused (Ian, 2026-12-15). The current build adds a toggle and verifies that changed
settings are written to the mod's own slot. Keyboard navigation is confirmed in game
(2026-12-17); gamepad navigation is untested.
From options r4 the rows only show under the mod's own tab; see
[Promoting a mod to a top-level Options tab](#promoting-a-mod-to-a-top-level-options-tab).
See [options_graph.py](../../mods/panini-press/editor/options_graph.py) for the working graph.

- The pause menu's **MODS** entry is S2MM's, not vanilla: S2MM overrides
  `View/MenuButtonModel/PauseRootButtonData`, and only one mod can win that asset.
- Options > Game is `W_GameSettings_C` (`GameSettingsWidget` : `SettingsPage`). Rows are
  children of its `OptionsContainer` scroll box; a section heading is a plain `W_Text_C` child.
  The page is rebuilt when Options opens, so added rows don't persist.
- A row created with **Create Widget** and added with `AddChild` draws and behaves as a native
  row, on the title screen and in the pause menu, with no `Settings` owner set.
- `UserWidget` here has no `GetWidgetFromName` or `GetRootWidget`, and `OptionsContainer`,
  `NameText` and `Settings` are hidden, so reach a widget's parts the long way: list widgets by
  class with `VictoryBPFunctionLibrary.GetAllWidgetsOfClass` (`TopLevelOnly=false`, controller
  for world context). Two `GetOuterObject` calls find the owning user widget of a widget-tree
  child. Use `GetParent` for panel membership: the rendered native `AutoSave` row's parent is
  the target container. A row's label is the `W_Text_C` named `NameText` inside it.
- Rows from a closed Options screen stay alive and attached to their old container. Decide
  whether rows are present by comparing their parent with the container on screen.
- A fresh `W_Text_C` heading is unstyled (pink default font) and added rows have no gap
  between them; the heading style and slot padding have to be copied from the game's.
- A mod subsystem's `OnTick` stops while the game is paused (`BP_PaniniPress_C.CheckElapsed`
  stood still on the title screen), so anything that must react inside a menu needs another
  driver.
- `W_SettingElementPercent_C`: `Value`, `MinValue`, `MaxValue`, `Step`, `bShowAsInteger`,
  `bShowPercentSign` and `SetValue` are Blueprint read/write. A mouse drag ignores `Step`.
- That row never draws a decimal: with `bShowAsInteger` off, `0.5` still showed `0` and `1.6`
  showed `1` (Panini Press, cooked Blueprint). Every such row in the game is a whole number or a
  percentage of its range; the only decimal slider, `AimAssistSnappingTime`, is a
  `SnappingTimeSettingsElement` with its own `TenthsDecimalFormatter`. To show a decimal, find the
  row's `ValueText` and write it yourself, every frame, as Panini Press r7 does. Ian reported r7
  working as expected in game apart from the capitals below (2026-12-16); he did not list each
  feature, so treat the decimals and the hover descriptions as reported working, not itemised.
- The slider row's `ValueText` has `TextSettings.TextTransformPolicy = ToUpper` and font size 18;
  on the toggle and choice rows, and on every row's `NameText`, it is `None` and 16. Words written
  into a slider row's value text therefore come out in capitals ("ENABLED"). `TextSettings` is
  Blueprint read/write, so copy the row's `NameText` settings onto its `ValueText`. Whether that
  takes effect on a live widget or only before the row is built is not yet known.
- A hovered mod row fills the panel by writing `SettingName` and `SettingDescription` once, when
  the hovered row changes (Panini Press r7).
- `SaveGameToSlot` only writes properties that differ from the save class's defaults, so a slot
  file holding one changed value lists just that one; the rest load as the defaults.
- The panel beside the list is `SettingName` and `SettingDescription`, two `W_Text_C` in
  `W_SettingsView`. Rows added by a mod don't fill it; the game's text stays from the last native
  row.
- `W_SettingsElementOnOff_C` and `W_SettingsElementSwitcher_C` keep their value out of
  Blueprint. The toggle shows it on its `ProgressBar` (`1.0` Enabled, `0.0` Disabled), a sibling
  of its `ValueText`, so it can be read through that text's parent.
  A switcher with no `AvailableValues` is disabled and shows `None`; its values and
  `NameLocSID` are edit-time only, so set them as defaults on a child widget Blueprint.
- Row text is a `W_Text_C` (`TextWidget`); `SetText` and `GetText` are Blueprint-callable.
- Mod subsystems are alive on `MainMenuMap`, and the game reports paused there and in the
  pause menu.
- Storage: `SaveGameToSlot` with slot `../<Mod>/settings` writes `Saved\<Mod>\settings.sav`.
  The abstract `SaveGame` class can't be instantiated; use a subclass. No text file can be
  read: `exec` and `XExecuteFromFile` did nothing on the title screen.
  `VictoryBPFunctionLibrary:SaveConfigToFile` writes a file at any path (a bare name lands in
  `Binaries\Win64`), empty when given no bindings.

#### Reusing the Blueprint workflow

These steps, the game-widget facts and the pitfalls are also packaged as an agent skill,
`stalker2-options-menu`, versioned beside this repo in
`..\unreal-engine\skills\stalker2-options-menu` and linked into
`%USERPROFILE%\.agents\skills` (see the [repo README](../../README.md#agent-skills)).

1. Keep setting IDs, defaults, ranges, steps, off values, display text and asset names in one
   [spec](../../mods/panini-press/editor/blueprint_spec.py). Treat saved property names as a
   compatibility contract. The viewport widget owns the editable values and slot I/O;
   the [runtime subsystem](../../mods/panini-press/editor/build_graph.py) consumes the values
   and applies the effect. Each mod owns its own widget, save class and slot, and no mod may
   depend on another: every asset a mod uses ships under its own plugin name. Generator code
   shared at build time goes in [shared/zonekit](../zonekit); a mod's generator never imports
   from another mod's folder. The toggle is
   implemented with a two-step slider; disabling the effect does not unload either Blueprint.
2. Load the slot when constructing the widget; the save-class defaults cover a fresh install.
   Snap the native slider's raw input before storing it and mark dirty only on change. Do not
   write on every tick: the current implementation attempts a synchronous save on the next
   quarter-second scan if dirty. For a new implementation, handle a failed slot write
   explicitly; the first Panini graph does not check the save call's return value.
3. Generate separate clipboard graphs for presentation and gameplay via the shared
   [T3D writer](../zonekit/t3d.py). Keep emitter functions focused on an operation, use
   descriptive names and typed pins, and leave blank lines between logical blocks. Name
   helpers for intent rather than node plumbing; share stable graph primitives, not
   game-specific menu heuristics. Keep the graph's execution order explicit, and bump its
   revision marker when the paste changes: `Graph.fingerprint()` is the same each time the same
   graph is generated, and Panini Press's `PasteTests` fail when a generator's output changes
   under the same revision. Panini Press splits the widget generator into
   [widget_graph.py](../../mods/panini-press/editor/widget_graph.py) (calls, widget lookups by
   class, name, parent, owner and children, visibility and text writes),
   [options_graph.py](../../mods/panini-press/editor/options_graph.py) (rows, sync, save) and
   [options_tab.py](../../mods/panini-press/editor/options_tab.py) (the tab). Each emitter
   returns the node to continue from, and tests in `test_build_graph.py` walk the generated
   graph's links rather than its text. Run `python -m unittest test_build_graph` and `ruff check`
   in `editor\` before setup. The style rules themselves are in
   `Standards\conventions\coding\shared.md`.
4. Run [pipeline setup](../../mods/panini-press/scripts/pipeline.ps1) to generate the pastes and
   prepare assets. [Editor setup](../../mods/panini-press/editor/zonekit.py) verifies native
   function names and sets class/asset references as Blueprint defaults rather than pasted
   object pin literals, which do not survive paste. Zone Kit Python prepares assets but does
   not import the graph: paste into the named Event Graphs, compile, save and close the editor.
   Use GUI Package to generate subsystem registration when absent or when the registered
   subsystem list changes; it is not needed for a graph-only edit.
5. Run the pipeline again to check the saved graph revisions, defaults, references and
   subsystem registration before cooking. Verify fresh NewContent and OverrideContent
   container triplets and compare deployed hashes against the staged files. Smoke-test both
   title and pause Options, close/reopen the page, then restart to test persistence. Cook
   success does not prove navigation, text styling or frame pacing in game.

#### Investigating gameplay hitches

Ian reported a subtle hitch on every movement (2026-12-16) that persisted with his Nexus mods
disabled and with Panini Press switched off in its own settings. Switching the effect off
doesn't stop the options widget, so that test couldn't clear it.

- **Prime suspect, now gated (options r4):** before r4 the widget called
  `VictoryBPFunctionLibrary.GetAllWidgetsOfClass` every 0.25 seconds during play, to look for the
  `AutoSave` row. That call walks every live user widget, and the HUD and the closed menus keep
  many alive. r4 only runs its scans when a menu may be open: `IsGamePaused`, the player
  controller's `bShowMouseCursor`, or no valid `GetPlayerPawn(0)` (the title screen). Saving the
  slot stays outside the gate. Whether r4 cures the hitch is not yet confirmed in game.
- The row sync and descriptions run every frame but only while the mod's tab is open and its first
  row is rendered; outside Options that is two cheap checks. The game writes the panel when a row is hovered, so
  the options widget is added at ZOrder -1000 (graph r8): it ticks before the menu draws, so its
  rewrite is what gets drawn (untested in game).
- The r14 capture showed the mod's own Enabled description returning between hovers even
  though another mod row stayed white. In r15, unchanged keyboard focus no longer replaces
  the last hovered description when the pointer leaves a row. A new keyboard-focused row
  can still update the panel.
- In the r15 capture, every game tab kept showing **HANDS FOV** after the mod's tab closed. The
  game wrote its own description for one frame, then the mod's text returned. `IsRendered`
  checks only the widget's own visibility and opacity, not the switcher page or scroll view
  around it, and the mod rows sit at the bottom of the Game page's list. So the row follow ran on
  the game's tabs and rewrote the shared panel each frame. Since r16, rows are followed only
  while `IsTabOpen` is set, as well as being valid and rendered.
- The gameplay subsystem reads `TanFOV` every frame, writes it only when it isn't the value
  wanted (so not at all while the game leaves it alone), and calls the camera FOV setters every
  0.5 seconds, even when disabled. They are cheap engine calls, not a likely stall.
- Any Blueprint that searches widgets by class or name should gate the search on a menu being
  open; a quarter-second interval alone is not enough.
- 2026-12-17: Ian sees a faint stutter when looking around with the mouse but not when walking.
  The one graphics setting that has drifted from the
  [known-good snapshot](../settings/README.md) is the display mode: `FullscreenMode` and
  `PreferredFullscreenMode` went from `0` (exclusive fullscreen) to `1` (borderless). Borderless
  with VSync and the 60 fps cap can pace frames unevenly, and a pan shows that first. Not yet
  tested; the 2026-12-16 hitch that survived disabling mods may be the same thing. Restoring
  the snapshot's `GameUserSettings.ini` did not stick: the game rewrote both lines to `1`
  18 seconds after launch, so it keeps the display mode itself and it has to be changed in the
  game's display options.
  Later that day Ian reported the stutter gone. The game was still borderless: the config reads
  `1`, and all five of that day's crash reports record `WindowMode` `1` (the 2026-12-14 one
  records `0`). So the display mode didn't cure it and the cause is unknown. Untested suspect
  if it returns: the HeadBob Begone plugin (`HeadBobBegone.asi`, files dated 2026-12-15 22:53,
  the night before the first hitch report). It hooks the camera's view every frame. It was
  loaded in every session that day, including the ones where the stutter was gone, so it is a
  weak suspect. Ian had it switched off at 12:47 that day by renaming the file to
  `HeadBobBegone.asi.disabled`, which the ASI loader's `*.asi` search no longer matches. It
  stayed unloaded: the 13:03 crash dump's module list has `QuestStash.asi` and
  `ZoneCodexSave.asi` but not it, and its log was not written again. It was then uninstalled
  by its page's steps (Nexus mod 3252: delete the asi, the ini and the log from `Win64`); the
  three files are in `build\attic\removed-game-plugins\2026-12-17`, and renaming the asi back
  into `Win64` restores it. `dsound.dll` was a second copy of the Ultimate ASI Loader that came
  with the plugin, identical to `winhttp.dll`. The same dump shows the game loaded both
  copies, and the repo's own plugins are installed against `winhttp.dll`, so it was moved to
  the same attic folder that evening on Ian's say-so. Neither plugin's page lists it for
  removal; if `QuestStash.log` stops being rewritten at launch, put it back. If the stutter
  returns now, the plugin is ruled out.
- If a hitch persists, isolate the mod: fully exit the game, move all six Panini Press containers
  out of the game's `Paks` tree (leave the settings slot, other mods, graphics options and save
  alone), restart, warm up the same route, and compare turning in place and walking it. `stat
  unitgraph` shows whether the spikes are on the game thread.

#### Crash when raising the binoculars

`Fatal error: RHICommandList.cpp line 2204: Attempt to create zero-sized buffer
'VirtualTexture_FeedbackBuffer'`, call-stack hash `ED1B47BB4E8C9B3B129D6939F2BC66502752EB44`.
The renderer sizes that buffer from the view being drawn. It happened seven times in Ian's game
between 2026-12-14 and 2026-12-17, always with the binoculars raised and Panini Press on, on
about one raise in two or three.

**Cause (2026-12-17, read from the dumps and the executable): an engine bug in the Panini pass
at narrow fields of view.** It needs the weight on, a wide screen and a view about 14 degrees
across, which is the binoculars zoomed in.

1. Every dump holds the projection of the view being drawn, and it is a sound one: 14.387 to
   14.397 degrees across with the display's aspect. The view rectangle made from it is 2^30 by
   2^30 pixels.
2. With `r.LensDistortion.Panini.D` above `0.01` the engine builds Panini lookup tables for
   each perspective view and, with them, a "resolution screen percentage": how much the pass
   magnifies the middle. It finds that by pushing a point `10 / width` off-centre back through
   the Panini formula in single precision. For a narrow view on a wide screen that point's angle
   is so small that `1 - cos^2` comes out exactly `0`. The point lands on the centre and the
   division that follows gives infinity.
3. The view's render scale is multiplied by `(that - 1) x r.LensDistortion.AffectScreenPercentage
   + 1`. The cvar is `0`, its default, and nothing in Ian's config sets it; infinity times zero
   is not a number. The size becomes `0x80000000`, which the rounding halves and negates to
   2^30, and the sizes worked out from that overflow to zero. The feedback buffer is the first
   buffer made from them.
4. Replaying the compiled maths in single precision gives infinity for all seven projections
   and a cliff at 14.39 to 14.40 degrees for a 3440-wide view at weight `0.5`. Wider than that
   the result is finite and harmless; at or below it, the renderer dies. The cliff moves with
   the width and the weight:

   | View | Weight `0.25` | `0.5` | `0.75` | `1` |
   | --- | --- | --- | --- | --- |
   | 1920 x 1080 | 6.7 | 8.1 | 7.7 | 7.6 |
   | 2560 x 1440 | 8.9 | 10.7 | 10.2 | 10.1 |
   | 3440 x 1440 | 12.0 | 14.4 | 13.7 | 13.6 |
   | 3840 x 2160 | 13.4 | 16.1 | 15.3 | 15.2 |
   | 5120 x 1440 | 17.8 | 21.4 | 20.4 | 20.2 |

5. Why one raise in two or three, from a per-frame trace of the binoculars
   ([binocular-fov-trace.lua](../tools/probes/binocular-fov-trace.lua), 2026-12-17):
   - The view does not ease into the zoom. It stays at 125 degrees through the whole raise
     while the game's aim value (`Obj.GetAimAlpha`) climbs from 0 to 1 at about 2.3 a second,
     and cuts to the zoom in the one frame the aim reaches 1.
   - Full zoom is 14.523 degrees, and it is the starting level. The wheel steps out to 29.045
     in six levels, each eased over about 0.15 s, and the level is remembered between raises.
   - For about 0.4 s after the cut the camera manager's field of view rings around the zoom by
     up to 0.13 degrees (the camera component's own value stays put). At full zoom the first
     dip lands near 14.40: 14.409 in the traced raise, 14.387 to 14.397 in the seven crashes.
     Whether a raise crashes is where that dip falls against the 14.40 cliff.
   - Lowering: the zoom is kept for about three frames, until the aim is back near 0.85, and
     then cuts to 125.
   - `MPC_FOV.CurrentFOV` follows the camera; `MPC_FOV.AimAlpha` stays 0 for the binoculars.
     The game moves `TanFOV` from 1.128 to 1.344 (the aspect factor, a 90 degree hands lens)
     over the first half of the raise.

What follows from it:

- Hands distance and hands FOV play no part. The whole chain is the weight, the view's width
  and its field of view.
- It is not only the binoculars. Any view narrower than the cliff does it if the weight is on
  at the time; a long-lens cutscene shot would.
- Scoped weapons should be clear of it, by the game's data and not yet by a test. Every
  scope's `ZoomCoefficients` is `1.0` and a weapon's `AimingFOVModifier` is `0.8` to `0.95`
  (`ItemPrototypes.cfg`, `WeaponGeneralSetupPrototypes.cfg`), so aiming narrows the camera's
  view by a fifth at most and the scope's magnification is not the camera's. The binoculars
  are the items with `AimingTime = 0.43` and a `ZoomType`.

In the December 2026 executable: the tables and the scale are built at `0x4d4fffe` (the scale
is written to the result's `+0x10`, kept in the view at `+0xe1a8`), called from `0x40b6c4` for
each perspective view; the scale is applied at `0x40d154` and `0x40e4d2`. The weight's value is
read through the pointer at `0xa1873c0`, `AffectScreenPercentage` through `0xa19f690`. Found
with [xrefs.py](../tools/crash/xrefs.py) from the cvar names;
[panini_resolution_scale.py](../tools/crash/panini_resolution_scale.py) is the replay and
[crash_projections.py](../tools/crash/crash_projections.py) reads the projections.

**Fix (Panini Press, working in game since graph r12): the weight follows the view.** The
weight the subsystem asks for is the slider's value times a fade, worked out every frame. The
numbers below are the defaults; from graph r13 each is a row on the mod's tab:

- By the view: 1 at 50 degrees and wider, falling to 0 at 35 (`PlayerCameraManager.GetFOVAngle`).
  At 50 degrees the pass changes the picture by 3.5 percent at weight `0.5` and 5 percent at
  `1`, so the fade should not show. The worst cliff for any weight is 31.8 degrees on a
  7680-wide view, so 35 clears it.
- By the aim, while the binoculars are in hand: 1 at an aim of 0, falling to 0 at 0.8, which
  is the first 0.35 s of the raise. The field of view a Blueprint reads is taken to be a frame
  old when the subsystem ticks (the engine ticks tickable objects before it updates the
  camera; not checked in this build), which is too late for a view that cuts in one frame.
  The aim is off 0.09 s before the cut on the way up. On the way down the view term keeps the
  weight off until the view is wide again, and the aim term then brings it back as the
  binoculars drop. Even read a frame late, the aim would have to jump from under 0.8 to 1 in
  one frame, a frame of 90 ms, to be missed; and on a 3440-wide view the frame of the cut
  itself (14.523 degrees) is above the cliff, so only wider screens are exposed to that.
- The product is snapped to tenths (**Fade steps** `10`), so a fade is at most ten console
  commands.

The rows are **FOV fade start** and **FOV fade end**, **Binoculars fade start** and
**Binoculars fade end**, and **Fade steps**. The graph holds each value within its row's range
before using it, whatever the settings file says, and holds the start of each fade to its end.
The two ends are the limits that matter: **FOV fade end** can't go under 35 and **Binoculars
fade end** can't go over 0.8. With start and end equal, `MapRangeClamped` cuts at that value
(the engine treats a range that is a point as before-or-after); the generator's tests run the
graph with settings far outside every range and check the weight is off under 35 degrees and
from 0.8 of the raise. Those tests run the graph the generator wrote, not the one pasted and
cooked, so the pipeline also reads the limits back out of the cooked subsystem's bytecode
before it deploys ([cooked_caps.py](../../mods/panini-press/editor/cooked_caps.py)): every
setting read straight into a clamp with its row's range, and each fade's start bounded by the
result of its end's clamp. In a cooked `.uexp` a native call is `68` and the function's
index, a member variable is `01` and a field path (count, name index, name number, owner), a
temporary holding another node's result is `00` and a field path, a double literal is `37`,
and `16` ends the parameters. The r13 cook reads back as intended.

Hands distance and hands FOV do not change with the binoculars, and nothing changes while
they are only held at the hip. Replaying the engine's sum with the settings at their least
protective (the pass on from exactly 35 degrees) for eight screen sizes from 1920 to 7680
wide, every weight the cvar can take and every field of view from 35 to 170 degrees finds no
case where the sum fails (1,655,744 cases). Not covered: a view other than the binoculars'
that cuts to under the cliff in a single frame, on the frame of the cut; the next frame is.
Nor a view wider than 7,680 pixels, where the cliff passes 35 degrees: raise **FOV fade end**.

In game (Ian, 2026-12-17): 37 raises in one session with the weight stepping to `0` on every
one and no crash, then a longer session he called very stable. The fade then ran over an aim
of 0.2 to 0.8, which he found a little sudden; from 0 is the longest the margin allows. Graph
r13's rows and the fade from 0 are not yet seen in game.

How the fix got there, and what misled it:

- Graph r9 suspended only hands distance and hands FOV while the binoculars were in hand,
  after a bisect pointed at hands distance. It crashed again. The bisect was two short
  samples of a one-in-three event, with the weight on in both; the dumps would have settled
  it on the first day.
- Graph r10 switched every setting off while `Obj.IsBinocularsInHands`, checked every frame.
  It held, but the view lost its projection the moment the binoculars came out.
- Graph r11 made the weight follow the view and, for the binoculars, the aim from 0.1 to 0.4.
  It held; the ramp took 0.12 s of a 0.43 s raise and finished before the arms had moved far.
  r12 moved the two aim values into class defaults, and r13 made them and the view's two
  bounds rows on the tab.
- An early reading of the dumps took the infinite scale for a broken camera projection. The
  projection is fine; the scale is the engine's own arithmetic.

Reading a crash like this one:

- The scripts are in [tools/crash](../tools/crash). The stack has no symbols, so each frame's
  function is found in the executable's exception table and named by the string literals it
  refers to: the viewport's draw command (`DrawSceneCommand_StartDelay`), then
  `FDeferredShadingSceneRenderer::Render` (`DeferredShadingRenderer.cpp`, `RenderLighting`), then
  a 424-byte function that copies each view's rectangle into an array and calls the one that
  creates `VirtualTexture_FeedbackBuffer`. That 424-byte function keeps the array on its stack,
  and the minidump holds the crashing thread's stack, so the rectangles are there to read: one
  view, `(0, 0, 1073741824, 1073741824)`, and a buffer description whose size is `(0, 0)`. The
  scene-capture path isn't on the stack, so it is the main view and not a capture the binoculars
  make. The frame offsets are for the December 2026 game build.
- After a crash, the next launch can show the crash reporter again for the previous crash
  without a new crash folder or log. Check the folder times before treating it as a new crash.

Found on the way:

- `IsBinocularsInHands` is a pure const function on `/Script/Stalker2.Obj` (`PC > Obj >
  ModelCharacter > Character`), visible to Blueprints in Zone Kit and called on the `AsPC` pin of
  the subsystem's player cast. `Obj` also offers `IsAiming`, `GetAimAlpha` and
  `GetMainHandEquipType`, and the events `OnBinocularsEnabled_BP` and `OnBinocularsDisabled_BP`.
  In the executable it is three steps: the object at `Obj+0x650`, that object's item at
  `+0x678`, and whether the item's type byte is `7`. It doesn't look at aiming, so it holds
  from the moment the binoculars are the item in hand until they are not, raised or lowered.
- The game renders something of its own for the binoculars, which the crash is not in. The
  executable holds `UPlayerBinocularsComponent::PostUpdateTick`, `TriggerBinocularsDepthCapture`,
  `BinocularDepthTarget` and `FBinocularsCopyCenterPixelDepthParameters`, and the component has
  a `DepthTexture`. It also scales magnification and identification range with the NPC
  streaming distance (`BinocularsStreamingMagnificationAtMaxDistance`,
  `gsc.Binoculars.Tweaks.Enabled`, `gsc.Binoculars.ZoomMultiplier.*`).
- A flaw in hands distance, fixed in r9: `TanFOVWritten` was only updated when the subsystem
  wrote. With the multiplier at `1` (disabled, or the slider at `1`) the last value it wrote is
  the game's resting value. When the game moved away and came back to it, the subsystem took
  that for its own write, kept the last value it had seen on the way as the base, and wrote that
  back once. If the game changes `TanFOV` in small steps, that leaves the hands a step short of
  the resting value; if it jumps straight back, it leaves them at the aimed scale. This was
  found by reading the graph and reproduced in the generator's tests, not seen in game.
  `TanFOVWritten` now also takes each value the subsystem finds and leaves in place.

#### Promoting a mod to a top-level Options tab

Panini Press options r4 gives the mod its own tab after Accessibility, from Blueprint alone. See
[options_tab.py](../../mods/panini-press/editor/options_tab.py). Zone Kit reflection
(2026-12-16) shaped the design:

- `W_SettingsView` holds a `NavigationPanel` whose `SlotContainer` (a horizontal box) has seven
  `SettingsNavPanelSlot_C` tabs: Game, Interface, Video, Display, Audio, Contorls (sic),
  Accessibility, with `ButtonIndex` 0 to 6. Its `CategorySwitcher` (a `WidgetSwitcher`) holds
  the seven pages at the same indices. The gamepad and keyboard-binding panels use the same tab
  class with other names, and the first-run settings view's strip is collapsed, so a rendered
  tab named `Accessibility` uniquely marks the main strip. `SlotContainer`, `CategorySwitcher`,
  the native `Buttons` array and the tab's parts are all hidden from Blueprint.
- Blueprint-visible on the tab: `DisplayText`, `bEnableLocalisation` and `ButtonIndex`
  (`SettingsNavigationButton`) and the `OnButtonClicked(InButtonId: Name)` multicast delegate
  (`ButtonBase`). The tab's tree is `SizeBox_0 > Overlay_27 > ButtonText` (a `W_Text_C`),
  `SelectLine` (the underline image), `Button`, `NewPoint`. It has no widget animations.
- There is no API to register a category, and a Blueprint can't build a page (no widget-tree
  editing, no `GetWidgetFromName`). So the tab borrows the Game page: the mod's heading and rows
  are attached only while the mod's tab is open (r19; previously they stayed attached, collapsed).
- Opening: a bound custom event (`OnModTabClicked`) sets the switcher to the Game page with
  `SetActiveWidget`, collapses every visible row outside the mod's heading-to-last-row index range
  (by `GetChildIndex`) into a `HiddenRows` array, shows the mod's rows, scrolls to the top, and
  sets the underlines: the mod tab's `SelectLine` shown at opacity 1, the others at opacity 0.
- Closing: every other tab in the strip is bound to `OnOtherTabClicked`. Bind Event uses
  `AddUnique`, so rebinding each scan is cheap and also covers other mods' tabs. That event shows
  the hovered game tab's page by its `ButtonIndex` (native code ignores a click on the tab it
  thinks is open), then `CloseModTab` restores `HiddenRows`, detaches the mod's rows and resets
  the underlines. Each scan also closes the tab if its page is no longer the active one or the
  tab is no longer rendered, which covers Q/E, Back and closing Options.
- In r16, Q/E exit worked but clicking a vanilla tab from a selected Panini row could still
  leave the panel showing Panini text. r17 also binds the vanilla tabs' inner mouse buttons so
  a click on Game closes Panini even if the switcher stays on the borrowed Game page. On exit,
  it restores the original panel text only where the widget still contains Panini's text,
  leaving any description the game already wrote alone. As a backstop that needs no click
  event, each scan also closes the tab if any game row in `HiddenRows` is visible again, since
  the mod keeps those rows collapsed only while its tab is open. Confirmed in game.
- r18, the brief flash: after r17 the panel still flickered for one frame on hovering or focusing
  a Panini row. UE5 Slate ticks each widget as it paints it. In `W_SettingsView`,
  `HorizontalBox_172` holds `NestingSwitcher` (whose `Settings` overlay holds `CategorySwitcher`
  and its pages) and then `VerticalBox_0` (the description panel). So the game's rows tick after
  the options widget (viewport, ZOrder -1000) and can rewrite the panel in between. The fix is a
  "panel writer": a second instance of the options widget (`IsPanelWriter`) that the main one
  adds as the last child of the `Settings` overlay (the parent of `CategorySwitcher`), stretched
  to fill so it isn't culled. Each frame the main widget describes a row, it copies the cached
  panel widgets and texts to the writer and sets `IsDescribing`. The writer's Tick then writes
  the panel after the rows and before the panel paints. `AddChild` moves the writer to each new
  Options screen's overlay. Untested in game. If the flash persists, the fallback is to hide the
  native panel texts while the tab is open and draw the mod's own.
- r19, rows leaking into Game: Panini sliders appeared below native Game settings despite the
  collapsed-state design. `CloseModTab` now removes the heading and sliders from the list.
  Opening Panini reattaches the same widgets in order, restoring scroll-slot padding and slider
  values. The remembered Game list, not the parent of a mod row, identifies when to rebuild.
- r20, slider labels: in r19 all four rows could show the native template label after attachment,
  even though their values and descriptions were correct. Prepare the rows without attaching them,
  then find each row's `NameText` and `ValueText` after attachment on every open. Write the label
  and cache the value widget on that path, not in the periodic scan that creates the rows.
- r21, after r20 (Ian, 2026-12-16): the vanilla tabs were fine, and the r18 writer kept the
  description text steady, but the yellow outline around the panel title (`SettingName`, a direct
  child of `VerticalBox_0`) still jumped on each Panini selection. Slate's layout prepass runs
  before paint, and widgets tick during paint, so text written in a tick is drawn inside a box
  measured for the previous text. The game writes its own rows' text from input events, before
  the prepass, so vanilla doesn't show this. The writer now calls `ForceLayoutPrepass` on the
  title's parent after writing, before the panel paints (untested in game).
  Ian also found the panel stuck on **Enabled** with keyboard focus on Hands FOV after mixing
  mouse and keyboard. A focus change made while a row was hovered was recorded as already seen,
  so the hovered row's description stayed after the pointer left. Hover is now checked first,
  and a focus change stays pending until no row is hovered.
- r22: r21 stopped the outline jitter in game, but keyboard navigation no longer updated the
  panel, even with the pointer away from the rows (Ian: the highlight moved, the text didn't).
  r21 let any row reporting `IsHovered` override focus every frame. The likely cause, unconfirmed,
  is that a row's Slate hover state can outlive the pointer, for example after the cursor hides
  for keyboard input. Track pointer entry and focus changes
  independently. A new hover wins when both change on the same tick; unchanged hover doesn't
  override later keyboard focus. The existing panel writer and layout prepass are unchanged.
- r23: r22 still left the details on the last mouse hover (or Enabled) while the keyboard
  highlight moved. The selector also checked `HasAnyUserFocus` on the row, besides keyboard focus
  and focused descendants. In game it made no difference (Ian, 2026-12-17).
- r24, the selected row is not the focused row. Through r21 to r23 the arrow keys moved the white
  bar between Panini rows while `HasKeyboardFocus`, `HasFocusedDescendants` and `HasAnyUserFocus`
  never reported a new row, so the white bar is not Slate focus. What reflection shows
  (2026-12-17, Zone Kit and the UE4SS object dump):
  - `SettingElement` has `Background` (an `Image`) with `HoveredBackground` and
    `UnhoveredBackground` textures: `T_Setting_Element_Background1` and
    `T_Setting_Element_Background`. The designer brush is the unhovered one. Exported, both are
    1600x120 with the same torn-edge shape; the hovered one is off-white (235, 233, 227) and the
    unhovered near-black (9, 7, 4), which are the selected and unselected bars in Ian's
    screenshots.
  - The slider row's tree is `Overlay_174 > Overlay_0 > Background, SizeBox_63 > NameText,
    HorizontalBox_34 > Overlay_486 > TapZone, Overlay_54 > LeftButtonImage, ProgressBar,
    ValueText, RightButtonImage, RightButton, LeftButton`. Nothing in the stock row is focusable.
  - `SettingElement`, `SettingsPage` and `SettingsView` have no reflected hover, selection or
    navigation function or delegate, so a Blueprint can't be told about the selection.
  - `Image.Brush` is Blueprint-readable, and `WidgetBlueprintLibrary.GetBrushResource` and
    `PanelWidget.GetChildAt` exist in Zone Kit.

  So the working theory: the game keeps its own selected row, moves it
  for the pointer and for the arrow keys, and shows it by swapping the `Background` texture. The
  bar staying on the last hovered row after the pointer leaves (r15 clip) fits that. r24 caches
  each row's `Background` on open (the first child of the overlay around `NameText`'s box) and
  describes the row whose brush shows the hovered texture. It keeps the pointer-entry check in
  case the brush can't be read that way, and samples the highlight last so it wins a tie. Setup
  and verify fail if the game moves the image or renames the texture. The focus checks are gone
  from the selector; the half-second focus hold after opening is unchanged.

  r24 also carried a temporary trace, removed in r25. On each quarter-second scan while the tab
  was open it ran the console command `PaniniPressTrace row:<described row> backgrounds:<texture
  of each row>`. It is not a command, so the game logs `Command not recognized: PaniniPressTrace
  ...` in `Stalker2.log`, beside the console's echoes of cvar changes. An unknown console
  command is therefore a usable way to get a Blueprint's state into the game log. Read it with
  `rg` on the newest game log; Zone Kit runs rotate the same folder, and each crash report keeps
  its own copy.

  First in-game session (2026-12-17, log kept in crash report `10FE1BAB`): the trace does reach
  the log, and the swap is readable. Of 256 samples, 204 had one row drawn as selected with the
  description on that row, and 44 had no row selected (the description stayed on Enabled or on
  the last row). Four had the description one row behind for a single sample while the selection
  moved fast: the trace runs before the description step in the same tick, so it reads the
  previous frame's row. Four consecutive samples had two rows drawn as selected at once (Enabled
  and Hands distance, for about a second), so the game does not always clear the old row; the
  description stayed on Enabled. The log can't tell the pointer from the arrow keys; Ian
  confirmed the same day that the description follows the arrow keys.
- Native Q/E counts the tabs again on each press, so it treats the added tab as slot 7. It
  styles that tab as selected and asks `CategorySwitcher` for page 7, which doesn't exist, so the
  switcher clamps to Accessibility (`GetActiveWidgetIndex` returns 6). Seen in Ian's r9 clip:
  native order stays Accessibility → mod tab → Game on E and the reverse on Q, but the mod tab
  showed Accessibility's page. Gamepad bumpers are untested.
  The options widget checks the default Q and E keys each frame while the tab is rendered,
  without registering with the navigation panel or changing input mode. The page on the previous
  frame shows where the key came from, because native input may move the switcher first.
  While the tab is closed, E after Accessibility or Q after Game queues the open. While it is
  open, Q or E closes it: native code has already shown the next page (Game or Accessibility),
  and `CloseModTab` gives the Game page its rows back and puts the other tabs' underlines back.
  Before r10 the tab stayed open after E because Game is the borrowed page, which left Game
  without an underline and Q on the wrong side.
  E and both click delegates queue the request, and Tick consumes it outside the game's input
  dispatch. A vanilla tab click cancels the queued request, and the request is discarded if the
  mod tab is no longer rendered. Each open starts `KeyboardHoldSeconds` (0.5 s, clicks included).
  While it runs, a switch to another page re-shows the Game page and re-marks the tab. The scan
  doesn't close the tab for Accessibility during the hold. During the hold, restore focus to
  Enabled whenever Enabled (or one of its descendants) lacks focus and no mod row is hovered:
  focus on another mod row then is native code returning it to the row focused when the tab last
  closed (r14; r13 left it there, so Hands FOV stayed white with Enabled's description). r14
  assumed the white row was the focused one; r21 to r23 showed focus doesn't follow it (see r24),
  so that screenshot was more likely the game's own selection left on Hands FOV.
  `SetNewPointState` operates on the native New marker (`NewPoint`), not row highlight or focus.
  A click may not move the game's own slot. After a click-open, Q/E would then move relative to
  the tab selected before the click (untested).
  The underline is moved with render opacity; native code may restyle it
  on hover or focus. Whether native code tolerates an extra child in `SlotContainer`, and whether
  the tab's `SizeBox` fits "Panini Press", is untested until Ian's in-game check. Two mods built
  this way would each hide the other's rows while their own tab is open, which is the intent.
- Two mods with a tab each do not coexist yet (2026-12-17, read from the graph, not tested).
  Both give their tab `ButtonIndex` 7 and both open on the same test, E after Accessibility or
  Q after Game, so one key press opens both; each then collapses the other's rows and both
  write the panel. Native Q/E would count slots 7 and 8, but neither mod knows which one
  native code has selected, and the strip's class (`SettingsNavigationPanel`) has no selected
  index or selection delegate to ask; `OnChangeSelectSlot` belongs to `NavigationPanel`, a
  different class. By mouse, a mod only binds the inner buttons of the tabs that
  existed when it made its own, so the mod that attached first may not hear a click on the
  other's tab. On closing, a mod also makes every other tab's underline opaque, another mod's
  included. Since no mod may depend on another, the cure has to be a convention each mod
  follows on its own: a tab per mod that finds its own slot and reads native selection from
  the tab, one shared tab that every mod adds a section to, or no tab and a section at the end
  of the Game page. Ian chose a tab per mod (2026-12-17), to be worked on after Panini Press
  1.0 and revisited if it proves blocked; Panini Press needs the same convention before a
  second mod ships with a tab.
- Coexistence convention (2026-12-18, Panini Press options r28; supersedes the click, key and
  underline handling above). The OptionsTabProbe UE4SS dev mod (Shift+F7 adds a bare "Probe 8"
  tab) showed that native code sets the selected tab's `SelectLine` to `SelfHitTestInvisible`
  and every other tab's to `Collapsed`, for Q/E and clicks, on added tabs too, and never
  touches opacity. The probe tab's missing underline on Q/E was r27 setting it transparent.
  So each mod now appends its tab with `ButtonIndex` = the strip's child count, remembers its
  own `SelectLine`, opens one frame after that line shows and closes the frame it collapses,
  binds no clicks or keys and writes no underline. Details in the `stalker2-options-menu`
  skill, `references/two-mods.md`. In-game result pending.
- Generator note: a bound custom event needs its `OutputDelegate` pin linked to the Bind Event
  node's `Delegate` pin (`t3d.custom_event(..., is_bindable=True)`).
- r4 in-game results (2026-12-16): the tab showed up, but it used a pink fallback font and
  clicking it did nothing. A class-defaults probe found the cause of the font: the
  `SettingsNavPanelSlot_C` class defaults have the misspelt style ids
  `SetStyleIdHover=SettingTabElement` and `SetStyleIdUnHover=SetttingTabElementHover`, and
  `bEnableSelectAnimation=False`. The game's own tabs override these in the designer
  (`SettingElementTab`, `SettingElementTabHovered`, True). A tab created at runtime keeps the
  broken defaults, so from r5 it copies all three from the anchor tab before `AddChild`.
- Clicks: from r5 the tab also binds its inner UMG `Button.OnClicked` (the `Button` that is a
  sibling of `ButtonText`, found through the label's parent) to `OnModTabButtonClicked`. That
  event joins `OnModTabClicked` at the `IsTabOpen` guard, so it doesn't matter if both fire.
- First selection (r6): the stock slider row is not focusable. Use a child widget Blueprint
  with **Is Focusable** set, leaving the game's widget and styling alone. After showing the
  rows, focus **Enabled** and clear the last selection and cached panel references. r6 preferred
  the hovered row, then the focused row or its focused control; r24 replaced the focus check with
  the row the game draws as selected. Keep the last selection when nothing changes, falling back
  to **Enabled** on entry. Refresh the cached title and body every frame
  while the mod's tab is open and its rows are on screen: native code can overwrite the text
  (e.g. with Colour Correction) without changing the selected mod row. Don't gate this on
  `IsRendered` alone; the panel is shared with the game's tabs.
- The paste dialog "Fix Self Context Function References", listing `CloseModTab`/`MarkTabs`,
  appears when a paste calls custom events that the same paste creates. Choose "Do Nothing"; the
  calls resolve by name when it compiles. Molotov's `Mark`/`Detonate` calls worked this way.
- A "Crash detected during previous launch, skip custom mods?" prompt is usually not the mod. Look
  for `LogPluginManager: Error: Unable to load plugin '<Name>'. Aborting.` in
  `%LOCALAPPDATA%\Stalker2\Saved\Logs`. On 2026-12-16, S-Watch, Immersive HUD, GutFeeling and the
  S2MM compat pak needed `ModConfigurationMenu`, which had been disabled in Vortex.

### Zone Kit setup and cook notes


- **Headless Zone Kit startup has one five-minute silent stretch (unexplained, 2026-12-15).** In
  a 429 s `-run=pythonscript` run, 303 s passed between `LogNIS: FNISCoreModule::StartupModule
  Leave` (then one `LogDerivedDataCache: ... Maintenance finished` line) and
  `LogEditorDataStorage: Initializing`, with nothing logged. A second slow run showed the same
  259 s gap. One run the same evening took 77 s in total, with a 2 s gap at that point and no
  DerivedDataCache maintenance line. The GUI's Package also sat at 0% for five minutes
  (22:43:45 to 22:48:47) before its cook process started, which the editor labelled as
  verifying game data; that is probably the same step. What decides fast or slow is not known
  yet; compare the two cases before trying to skip it. The next morning every run was fast
  again: three `pythonscript` runs took 79 to 86 s, and a full verify, cook and deploy took 482 s.

- **A GameFeatureData duplicated from `/Test/Test` keeps the template's names** (found
  2026-12-16). It holds two actions: `AddConfigsPathGameFeatureAction` with `ConfigPathName = Test`
  and `ConfigPath = Content/GameLite/ModGameData/Test/`, and `AddToContentPackAction` with
  `ContentPackName = Test`. Duplicating the asset renames neither. Time Zone, Holstered
  Detector and MolotovFire still carry them; Panini Press did until it was fixed as below. A
  mod made with Zone Kit's own New Mod flow (the S2MM kit) carries its own name in all three
  places.
  - The config path is resolved through the name, into the **Test** plugin, not the mod's own
    folder: the Panini Press cook logged `Resolved config path 'Test' at
    '../../Mods/Test/Content/GameLite/ModGameData/Test/' does not exist`, then `Activated config
    path 'Test'` at that path anyway.
  - None of these mods ships game data that way, so nothing is loaded from it. What the shipped
    game does with a missing or repeated config path name is not known; the four mods run
    together without a visible problem.
  - **Fix, from editor Python** (Panini Press `zonekit.py`, `name_feature_data`): the action
    classes are not wrapped for Python, so `get/set_editor_property` only accepts the engine's
    own names, `ConfigPathName`, `ConfigPath`, and `Settings` then `ContentPackName` (the
    struct is read, changed and written back). `config_path_name` fails with "Failed to find
    property". The cook then resolves `'PaniniPress'` at
    `'../../Mods/PaniniPress/Content/GameLite/ModGameData/PaniniPress/'`. It still warns that
    the folder does not exist; the S2MM kit has no such folder either.
  - One template name remains: a string `Test` beside the `Guid` of the
    `GameFeatureAction_AddWPContent` content bundle descriptor, where the S2MM kit has `S2MM`
    (its `DisplayName`, by position). Not tried: it is view-only in the editor. The Guid
    is not shared: none of the four copies holds the Test template's.

## Asset pipeline (Blender → Zone Kit → cook)

### Scale laundering (the big one)

GSC/UE's importer scales **geometry** by the FBX unit header but reads **bone numerics raw**:

| Export                       | Result                                  |
| ---------------------------- | --------------------------------------- |
| meter numerics, meter header | bind pose cooked ÷100 → invisible mesh  |
| cm numerics, meter header    | 26 m bottle                             |
| **cm numerics, cm header**   | **bit-identical to vanilla grenades** ✔ |

Winning recipe in [build_molotov.py](../../mods/molotov-cocktail/bottle-assets/build_molotov.py): bake
`Matrix.Scale(100)` into armature **and** mesh data (edit mode), clear delta transforms
(Blender's FBX importer hides the UE cm→m conversion in `DELTA_scale`, which
`transform_apply` ignores), set `unit_settings.scale_length = 0.01`, export
`apply_unit_scale=True` + `FBX_SCALE_NONE`.

**The editor preview lies** — it looks correct with broken scale. Only cooked output counts.
Verify by FModel-exporting the cooked pak and diffing in Blender; restart FModel between
cooks (stale pak cache).

### Mesh/import gotchas

- Keep the armature **object** named after the root bone (`jnt_wpn_rgd5`) — Blender absorbs
  the root bone into the object; naming it "Armature" strips the root on import.
- Flat-shaded geometry (`from_pydata` default) → UE can't weld verts → MikkTSpace makes
  per-**triangle** tangents → WPO cloth tears into shards. `use_smooth=True` on every poly.
- Import settings must force `recompute_normals=False`, `recompute_tangents=True`
  (MikkTSpace) and vertex colors `IVCIO_REPLACE` — FBX carries no tangents, and lost vertex
  colors read white (= whole-mesh droop).
- Interchange **dedupes identical bare materials** → sections fuse into one slot. Give every
  placeholder material a distinct base color, and import with materials/textures **off**
  (an FBX placeholder named like your editor material will stomp it).
- Setting material slots in a script only changes them **in memory** — call
  `EditorAssetLibrary.save_asset` and verify all slots non-NULL, or the cooked SK ships
  with a NULL slot (gray default material in game, correct in preview).
- `add_simple_collisions` returns the new shape **index** (0 = success, not failure);
  collision enum renamed `ScriptingCollisionShapeType` → `ScriptCollisionShapeType`.
- Disable Nanite on small static props (`nanite_settings.enabled=False`) — it broke the
  world bottle.

### Cook

```powershell
& "C:\...\STALKER2ZoneKit\Engine\Build\BatchFiles\RunUAT.bat" GSCCookModNewContent `
  "-Project=...\Stalker2\Stalker2.uproject" "-PluginPath=...\Mods\<Plugin>\<Plugin>.uplugin" `
  -TargetPlatform=Win64 -CustomConfig=ModCookNewContent -nocompile -nocompileuat `
  "-unrealexe=...\Binaries\Win64\Stalker2ModEditor-Win64-Shipping-Cmd.exe"
```

- `-CustomConfig=ModCookNewContent` is **mandatory** — without it the cook dies on a missing
  `S2_DLC1` asset-domain reference. `-TargetPlatform=Win64` (not `Windows`); full path to
  the unreal exe; editor must be closed.
- **Always grep the cook log for `Failed to translate|translation failed`** — the cook
  "succeeds" with a failed material translation and ships the checkerboard default. A ucas
  size drop vs the previous cook is the tell.
- Staged output lands in `SavedMods\Staged\<Plugin>\Windows\NewContent\...\Paks\Windows\`;
  copy pak/ucas/utoc into the game's `Stalker2\Mods\<Plugin>\Content\Paks\Windows\`.

## Materials

- **Vertex colors as data bus**: R = droop weight, G = shell sign, B = bend height,
  A = orange↔blue flame lerp. `MaterialExpressionVertexColor`'s default output is **RGB
  float3** — `ComponentMask(a)` on it passes editor recompile but **fails cook translation**
  ("Not enough components … for component mask 0001"). Use the node's dedicated `A` pin.
- Python can't wire WPO: `unreal.MaterialProperty` lacks the WPO member and the
  `Expressions` property is protected. Scripts build the graph; the final
  `Add → World Position Offset` hop is **hand-wired every time**.
- Subobject probe pattern (works where enumeration is blocked):
  `unreal.load_object(None, "<pkg>.<asset>:<ExpressionClass>_<N>")` in an index loop
  ("Failed to find object" spam is harmless), map edges with
  `MaterialEditingLibrary.get_inputs_for_material_expression`, mutate, `recompile_material`,
  `save_asset`. Preserves hand-wired pins.
- Flame material must **mirror the rag's** DroopStrength/flutter constants or the fire
  detaches from the cloth. Gravity re-point `(world_up − VertexNormalWS) × height` must be
  clamped (±0.75/axis) or an inverted tumbling bottle flings the flame ~28 cm off the mesh.
- **FP FOV seating**: GSC does foreground FOV warp _in material graphs_ —
  `MF_Foreground_FOVCorrection` (core HLSL), `MF_Foreground` (+anti-depth-clip),
  `MF_ForegroundWithShadowSwitch` (+shadow replace + MPC gate). Feed `Foreground FOV` from
  **`MPC_FOV` param `TanFOV`**, not a material FOV node (unit mismatch = floating mesh).
  Self-gating: world render has TanFOV == ViewFOV → factor 0. Opaque mats take the full
  switch; **additive** mats streak with it — use the core MF only.

## First-person rendering

- S2 uses UE 5.5 native FP rendering: `SetFirstPersonPrimitiveType(1)` = warped FP pass,
  `2` = world-space shadow twin. Unflagged comps sit at true world pos ("floating, 2× far").
  The FP pass also visually shrinks flagged prims ~⅓.
- Body-rig bones never visually match the rendered FP hands (separate authored warp). The
  only stable attach: author the pose, then `K2_AttachToComponent` to the **FP rig bone**
  KeepWorld — constant bone-local offset, perfect motion by construction.
- Swapping a grenade's FP rig to non-grenade assets (`MeshPrototypeSID` → vodka rig) = no
  hands, stuck state. Grenade AnimBPs are state-machine-coupled to the throw ability.

### Panini foreground framing investigation (2026-12-14)

- Increasing `r.LensDistortion.Panini.S` worsened the watch crop and perspective in the
  user's test. `r.Foreground.DepthScale.Default` did not visibly change rig framing.
- Native `CameraComponent.FirstPersonFieldOfView` / `FirstPersonScale` (+ `bEnable*` flags and
  setters) exist in this build (exe reflection strings). Not yet visually verified.
- `MPC_FOV` lives at `/Game/_Stalker_2/Materials/MPC/MPC_FOV` (the exe also carries a stale
  `/Materials/MPC_FOV` soft path). Cooked scalars: `TanFOV 1`, `DepthScale 0.225`,
  `IsFOVEnabled 1`, `DisplayFOV 110`, `CurrentFOV 90`, `AimAlpha 0`, plus optic/EMP scope
  params. Every player arm/glove/torso mesh uses a `*_fov` material instance, so `TanFOV`
  (fed into `MF_Foreground_FOVCorrection`) is the prime hands-distance lever. Export with
  EzExport `--filter 'MPC_FOV.*\.uasset$' --json-only` against the vanilla Paks.
- `FOVBlendComponent` exposes only `CachedCameraComponent` and `CachedCameraManager`.
  `HandlessFOVAimModifier = 0.8` is an aiming setting, not a rig-distance control.
- Dev-only probes are archived in the repo, not installed: see [probes/](../tools/probes/README.md)
  for how to install one temporarily. The A/B probe is [probe-fp-fov.lua](../tools/probe-fp-fov.lua). It writes nothing until a hotkey: Ctrl+Alt+7 cycles a `TanFOV`
  multiplier (x1.30, x1.60, x0.75, off) held every 16 ms and logs whether the game rewrites
  the value; Ctrl+Alt+8 cycles camera first-person FOV (70, 110, off); Ctrl+Alt+9 dumps all
  MPC/camera values and restores everything. Mock test:
  [test-probe-fp-fov.lua](../tools/test-probe-fp-fov.lua) (run with any Lua 5.4 or `lupa`).
- **Verified in game (2026-12-14, world FOV 125):** both levers visibly move the rig. The game
  set `TanFOV` to 1.1275 and never rewrote it during the A/B (0 rewrites while held). The
  user's pick was `TanFOV` x1.60 (1.8041) with camera first-person FOV 70, which became
  Panini Press r4's `Hands distance` / `Hands FOV` defaults. ADS transitions were not
  separately sampled.
- The v8 sky probe and `ZoneClockProbe` both ran on December 14 (clock forced to 15:30,
  then the v8 sweep "vanilla restored"), so that session's sun height is not evidence.
  The legacy Lua Panini controller also forced `D=1` before Panini Press set 0.5. Both
  were disabled in `mods.txt` afterwards; keep a single projection controller.
- **ADS / binocular / item-use jump (fixed in r5):** the game rewrites `TanFOV` during those
  transitions, so a 0.5 s reapply showed a visible jump. r5 reapplies hands distance every
  frame (in-game cast gate); cvars and hands FOV stay on the 0.5 s gate. User-confirmed.
- **Ghost shadows near lamps, walls and fences come from the Panini warp under TSR.** They vanish
  at weight 0. Toggling TSR away and back cleared it for the session, which points to stale TSR
  history (dynamic resolution was on). `r.Upscale.Panini.*` is ignored in UE 5.5, so it's no
  alternative. Known-good user settings (2026-12-14, 3440×1440 at 60 Hz, no VRR): DLSS **DLAA** at 100%,
  sharpness 0, exclusive fullscreen, VSync on, 60 fps cap, no frame generation, Reflex On.
  Snapshot: [settings/](../settings/README.md).
  The result had no ghosting, no tearing, and was sharp without jaggies. The earlier tearing
  came from VSync off in borderless mode.

### A wider view without stretch (2026-12-17, for the next Panini Press version)

Ian felt he had lost peripheral vision and asked whether the camera could sit further back in
the view, to show more at the far left and right without stretch.

**What cured it for him (same day): hands FOV.** He raised **Hands FOV** from the default `70`
to the slider's top, `120`, to sit near his world FOV of 125, and the closed-in feeling went.
At `70` the hands, watch and weapon are drawn large and fill the lower corners of a 125 degree
view. So the default suits a narrow world FOV, not a wide one, and the slider tops out below
his world FOV. The weight's effect on the middle of the view, below, is real but was not what
he was feeling. He settled on weight `0.45`, hands distance `1.5` and hands FOV `110`, which
became the defaults the same day (class defaults, so no paste). By the maths below that pair
suits a wide view and not a narrow one.

- That is what the Panini weight is: `D` is how far behind the centre of the view cylinder the
  eye sits (`0` rectilinear, `1` cylindrical stereographic). But the pass only reshapes the
  picture the game rendered, so it can't show anything outside the world FOV. More at the sides
  means a wider world FOV, with the weight pressing out the extra stretch.
- This build has `r.LensDistortion.Panini.D` and `.S` only (executable strings). There is no
  `ScreenFit` and no `r.Upscale.Panini.*`, so how the pressed picture is fitted to the screen
  can't be changed. `r.LensDistortion.AffectScreenPercentage` and
  `r.LensDistortion.LUTScreenPercentage` exist; their effect is untested.
- By the engine's Panini maths (edge at `(D+1) sin(h) / (D + cos(h))` for half-FOV `h`, then
  scaled so the left and right edges stay on the screen edges), the sides are not cut but the
  middle is drawn larger: 1.39 times at weight `0.5` and FOV 125 (1.25 times at FOV 110), so
  the middle looks as it would at FOV 108 (98). Keeping the middle as it is at FOV 125 with
  weight `0.5` would take a rendered FOV of about 150. This is from the formula, not measured
  in game; toggling **Enabled** while watching an object at the screen edge would confirm it.
- Ian's "FOV 125" is the game's 110 widened for 3440x1440: `2 atan(tan(55 deg) x 1.34375)` is
  124.95, where 1.34375 is the display's aspect over 16:9. The game appears to do that itself:
  the 2026-12-14 probe note above records world FOV 125, and the Camera Tweaks plugin (Nexus
  mod 2416, `STALKER2CameraTweaks`), which also offers it, was already gone. Ian had uninstalled
  it: no Vortex manifest names it, its staging folder is gone, no `STALKER2CameraTweaks.asi` is
  anywhere in the game tree, and no crash report from 2026-12-14 on lists it among the loaded
  modules. It last ran on 2026-12-11 at 10:44. What it left was the ini and three logs it
  writes beside the game executable, which Vortex never tracked; they were moved to
  `build\attic\removed-game-plugins\2026-12-17` on 2026-12-17. Its page has install and update
  steps but no uninstall section: it is the asi, the Ultimate ASI Loader as `dsound.dll` (also
  moved out, see the stutter note above), and the ini and logs the plugin writes itself. Its
  ini says it keeps the game's aspect
  conversion in sync after cutscenes and resolution changes and corrects cutscene and
  dialogue FOV; what its absence changes in play is untested. Measure the live camera FOV
  first (the [FOV probe](../tools/probe-fp-fov.lua) logs `manager FOV`).
- `TanFOV` decoded: the `1.1275` measured on 2026-12-14 is `tan(40 deg) x 1.34375` (1.12754, and
  1.80406 at x1.6, matching the recorded `1.8041`). So the game draws the hands at FOV 80,
  widened for the display's aspect, and it did so without Camera Tweaks loaded. Whether the 80
  follows the FOV slider is untested.
- Idea for the next version: a world FOV setting beside Panini weight, so the two can be raised
  together. Open: a Blueprint-safe way to set the gameplay FOV that survives aiming, cutscenes
  and Camera Tweaks, and the render cost of a wider FOV.

**Hands lens maths (read from the shaders, not measured in game, 2026-12-17).** Ian asked how
hands FOV relates to the camera FOV under Panini, and whether the fisheye look of the hands at a
high hands FOV can be compensated.

- Size goes with the lens: something drawn through a lens of full angle `F` has an on-screen
  size proportional to `1 / tan(F / 2)`.
- Both hands sliders widen the hands' lens, and the shader source Zone Kit ships
  (`Engine\Shaders\Private`) shows how:
  - **Hands distance.** GSC's `ForegroundPositionReconstructionCommon.ush` undoes the
    foreground correction for lighting. It divides a point's offset from the camera's axis by
    `WorldTanHalfFOV / ForegroundTanHalfFOV` (`View.ClipToView[0][0]` over
    `View.ForegroundParams.x`), so the correction itself, in the foreground materials,
    multiplies by it: the rig is drawn through a lens whose half-angle tangent is the
    foreground's own, whatever the world FOV. `MPC_FOV.TanFOV` is that tangent on the material
    side (the game's `1.12754` is an 80 degree lens widened for the aspect, 96.9 degrees
    across), and hands distance multiplies it. So hands distance scales the rig by the same
    amount at any world FOV and screen shape.
  - **Hands FOV.** `MaterialTemplate.ush` moves each vertex of a primitive flagged first
    person to `mul(WorldPosition + WPO, (float3x3)ResolvedView.FirstPersonTransform)`, a linear
    transform about the camera. The engine builds that transform from the view's FOV and the
    camera's first-person FOV, in code Zone Kit does not ship. Epic's UE 5.5 source has the
    sideways scale as `tan(FOV / 2) / tan(first-person FOV / 2)`, which fits what Ian saw
    (closed in at `70`, smaller at `120`) but is not checked against this build. So the same
    hands FOV draws the rig smaller on a narrower view, and a hands FOV equal to the view's
    does nothing.
  - Both are sideways scales about the camera's axis, so they multiply. The hands' effective
    lens is `tan(lens / 2) = 1.12754 x distance x tan(hands FOV / 2) / tan(world FOV / 2)`,
    without the last two terms when hands FOV is `0`.
- At world FOV 125 and distance `1.6`: hands FOV `70` is a 66.7 degree lens (hands 1.71 times
  vanilla size, which is what felt closed in), `100` is 96.5 (vanilla size), `110` is 106.6
  (0.84 times), `120` is 116.9 (0.69 times). Distance `1.7` with hands FOV `0` is the world's
  own lens.
- What that means for the defaults. Against vanilla, the hands' size is
  `tan(world FOV / 2) / (distance x tan(hands FOV / 2))`. Ian's `1.5` and `110` at his 125
  degree view give 0.90. The same pair gives 0.67 on a 16:9 screen at FOV 110 and 0.47 at
  FOV 90, because 110 is then wider than the view. Distance `1.1` with hands FOV `0` should
  look like his pair on his screen (1.115 exactly) and the same on every other. Not yet
  compared in game.
- A risk the shaders show, not seen in game: the renderer's own copy of the foreground
  tangent (`View.ForegroundParams.x`) is not the material parameter the mod writes. If the
  game doesn't take it from `MPC_FOV`, lighting and shadows work out where the rig is with the
  game's lens while the materials draw it with the mod's, so light and shadow on the hands
  would fall to one side by the same factors. It would show as shadow edges on the weapon
  that don't line up, most at a high hands distance.
- A wide lens stretches what is off-centre: at angle `a` things are drawn `1 / cos(a)^2` wider
  and `1 / cos(a)` taller than in the middle. Panini at weight `d` draws them
  `(d + 1)(d cos(a) + 1) / (d + cos(a))^2` wider and `(d + 1) / (d + cos(a))` taller instead. At
  the screen edge of a 125 degree view that is 4.68 by 2.16 with no weight, 1.99 by 1.56 at
  `0.5`, and 1.37 by 1.37 at `1`.
- The pass presses the whole picture by the amount the world's lens needs. Hands drawn through
  a narrower lens were stretched less to begin with, so they are pressed too much; through the
  world's lens they keep whatever stretch the weight leaves. Shapes at the screen edge come out
  in proportion when `cos(hands lens / 2) = cos(w) (d cos(w) + 1) / (d + cos(w))`, with `w` half
  the world FOV: an 87 degree hands lens at weight `0.25`, 107.5 at `0.5`, 118 at `0.75` and
  the world's own at `1`. At distance `1.6` and weight `0.5` that is hands FOV `111`.
- Limits: that condition is for the edge of the screen at eye height only, and the way the two
  levers combine is read from the shaders, not measured. Two checks at a 125 degree view:
  distance `1.6` with hands FOV `100` should give the same hand size as **Enabled** off, and
  distance `1.1` with hands FOV `0` the same as `1.5` with `110`.
- For the next version: one "hands size" setting worked out from the live camera FOV and the
  weight could replace two sliders that do the same thing.

## UE4SS survival rules

- Verified scheduling contract for installed commit `5e627997` (2026-11-03):
  `LoopAsync` and `ExecuteWithDelay` run asynchronously. UObject reads and mutations
  belong on the game thread. ZoneXM uses `LoopInGameThreadWithDelay`; the retired
  MolotovFire Lua script did too, with `ExecuteInGameThreadWithDelay` for its retries.
  These APIs already exist in the installed DLL's source; no DLL upgrade was made.
  The local configuration selects `EngineTick` as the default scheduling method.
  Source: [LuaMod.cpp at the installed commit](https://github.com/UE4SS-RE/RE-UE4SS/blob/5e627997bf265ae6fc89d23357543d8c8ac05a6f/UE4SS/src/Mod/LuaMod.cpp).
- Important API difference: native repeating timers in this commit **ignore callback
  return values** (`call_function(0, 0)`). Stop them with `CancelDelayedAction(handle)`,
  not `return true`. The native timer retains its callback through a Lua registry
  reference. Callback count alone does not establish a dangling reference or GC bug.
- `pcall` catches Lua errors, not native access violations. Use `wrapper:IsValid()`;
  there is no global `IsValid` in this build. Validity is not ownership and does not
  guarantee that a component is still part of the current equip. Do not treat either
  address lookup or validity checking as a lifetime guarantee.
- Widgets a mod creates (`WidgetBlueprintLibrary:Create`) die with the level. Re-check
  `IsValid()` on every cached widget **and** whatever it hangs off before each call. Drop the
  refs when the page or scene goes invalid. ZoneAtlas crashed the game (AV in
  `FField::GetClass` under `UStruct::FindProperty`, game thread, Lua hook frames) by calling
  `cap:IsHovered()` from an LMB click a few seconds after a level change. To attribute a
  UE4SS AV in a minidump, dump the crashing thread's stack bytes (`.ecxr; db <rsp range>`)
  and look for the property or function name being looked up (here `IsHovered`).
- Delayed rag physics/fire jobs carry an equip generation. Douse/restore invalidates
  pending jobs before they touch captured objects. Jobs also verify the held item and
  that the mesh's current animation instance still matches. Montage state resets on
  cleanup/new fire; a global "done" latch must not suppress the other montage.
- Keep physics-hook work minimal (OnHit records an impact for the tracker), and defer
  keybind-driven UObject work. Keep notification state-machine suppression disabled:
  a native crash was observed while calling those methods during animated banners.
- Crash `50ACE194...` occurred at 546 seconds, reading `0x0000023f26d754f9`, with UE4SS
  stack offsets beginning `c71b00`, `c7274f`, `c63fae`. This does **not** identify the
  responsible Lua callback, prove NotifyOnNewObject was involved, or prove that
  callback volume caused the crash. The preserved log is `UE4SS-investigation.log`
  alongside that crash report. In-game verification is still required.
- Exact symbolication needs a matching PDB: installed DLL identity is
  `{21AD178D-4639-470E-971E-F115B4924854}`, age 21. The stable and experimental PDBs
  previously checked did not match. Nearest-export offsets are not function boundaries;
  earlier claims that `c6xxxx` means generated trampolines were not established.
- Regression checks: from this repo, run `lua54 shared/tools/test-ue4ss.lua .` with Lua 5.4.
  Tests load the real mod scripts with mocked UE4SS APIs and check timer registration,
  cancellation, cleanup, animation ownership, and thread confinement. They do not
  exercise native UObject lifetimes, physics, or prove the game cannot crash.
- Player damage feedback is keyed engine-side to the damage **event**, not to the effect
  prototype. Burn pulls the fire roar + `BurnDamageEffectProcessor` red screen edges; re-typing
  to Strike merely swaps in that type's feedback (hit vignette plus a pain grunt that reads as
  chewing once it repeats on a timer). For a drain with _no_ reaction, leave the damage
  pipeline entirely: `Obj:ForceSetHP(int32)` writes HP straight in. Mind the asymmetry —
  `CppMediator:ObjGetHP` returns float while `ForceSetHP` takes int32, so sub-point ticks have
  to bank up and land as whole points. Siblings: `ForceSetBleeding`,
  `ForceSetCurrentHungerPoints`. (`XDealDamage` is a dead end on the player: `GetGUID(pawn)`
  reads 0.)
- **A game patch kills UE4SS itself**, not just a mod. GSC recompiles shift register
  allocation without changing the code, the vendored AOB patterns miss, and a missed
  `GUObjectArray` is fatal — UE4SS aborts and every Lua mod silently stops existing. Symptom
  2026-10-26: rag fire, impact detonation and rag physics all vanished at once while
  `Stalker2.log` stayed clean; the tell is `Fatal Error: ... scan timed out` in
  `Binaries/Win64/ue4ss/UE4SS.log`. Fix: [shared/tools/find_guobjectarray.py](../tools/find_guobjectarray.py)
  re-derives the pattern from the installed exe, and `deploy-ue4ss.ps1` now runs it every
  deploy. It locates the array by _structure_, not bytes — the inlined bounds check always
  pairs a RIP-relative `cmp [NumElements], reg` with a RIP-relative `mov r64, [Objects]` whose
  targets sit exactly `0x14` apart (`FUObjectArray` +0x24 vs +0x10), so
  `GUObjectArray = target(mov) - 0x10`. A pattern need not be _unique_, only unambiguous: 773
  matches all resolving to one address is the proof. Also delete the vendored
  `ProcessLocalScriptFunction.lua` — its miss is equally fatal, while UE4SS's built-in scan
  covers it and the only casualty is creating custom UFunctions/events for BPs.
- Don't hand-extend a byte pattern past a known instruction: a byte-walk can't tell opcodes
  from operands (`C1 E8 10`, `shr eax,0x10`, reads as a `call rel32` and silently corrupts the
  pattern). Stop at an anchor you decoded deliberately.
- HUD widget `W_UpdatedStatPanel_C:Tick` has registered without firing on some patches.
  Reflection presence and successful hook registration are not proof of execution.
- `FindAllOf` returns subclasses; skip `Default__*`. Missing-property reads return a
  `TrivialObject` sentinel that is `~= nil` — false positives everywhere.
- **Injecting into the inventory right-click menu** (probe series 2026-11-01/02):
  `W_RightClickMenu_C` is constructed per-open (currently discovered by polling), its `Menu`
  is a plain `VerticalBox`, and `MenuItemWidgetClass` + `WidgetBlueprintLibrary:Create` +
  `AddChild` renders a genuine styled row (copy `TextColor*` field-by-field — assigning a Lua
  table over a struct property silently no-ops). BUT the game binds row button delegates
  natively only for rows IT creates during population: a spawned row's
  `OnButtonClick/Hovered` never fire and Lua cannot `AddDynamic`. Own the click instead:
  `row:IsHovered()` is a callable native UFunction — gate an `LMB` keybind
  (`Key.LEFT_MOUSE_BUTTON` works) on it. Keep the keybind body a plain-field nil-check;
  it fires on every trigger pull in combat.
- Reflection dumps of BP widgets walk ONLY the leaf class by default — `ForEachProperty` on
  `GetClass()` misses every native-base property (that's where `ItemImage`, `SlotIndex` live).
  Walk `GetSuperStruct()` up the chain. Struct params with no usmap coverage expose no field
  names to Lua at all; brute-forcing names and `RegisterCustomProperty` by offset both failed
  on `RightClickMenuItemData` — item identity via the menu stayed unsolved (icon brush reads
  nil on the `W_Image_C` wrapper; the real texture sits deeper in its widget tree).
- ZoneXM's now-playing prototype creates its own `W_Text_C` through
  `WidgetBlueprintLibrary:Create`, using the reflected `TextWidget:SetText` and
  `CommonTextObj` text block. It never reuses a live quest notification or calls its state
  machine. All widget work stays inside the existing game-thread poll; viewport ownership
  keeps the widget alive until dismissal, with controller changes discarding it.
  Native rendering remains an in-game validation step.
- Live validation (2026-11-05): the original wrapper, direct text-block updates, explicit
  font/visibility, and a higher viewport layer all rendered in a bounded diagnostic probe.
  A subsequent real synthetic Windows toast also rendered through the normal Lua reader,
  confirmed visually by Ian. "Banner shown" logs alone are not visual verification;
  do not assume a missing banner means the widget is inherently invisible.
- The requested presentation is now a bottom-right, compact `+1` quest-style banner.
  A/B testing showed nonzero viewport anchors read back as `(0,0)` despite successful
  calls, so negative offsets plus `(1,1)` alignment placed the widget off-screen.
  B rendered using `GetViewportSize / GetViewportScale`, positive top-left coordinates,
  zero anchors/alignment, and `SetPositionInViewport(..., false)` (already DPI-adjusted).
  Use that measured approach and refresh it while visible for window/DPI changes.
  Tests emulate the failed nonzero anchors and check the actual rectangle at ultrawide,
  standard, high-DPI, and narrow viewport sizes. The 28-point font was also verified live.
- Subtitle-matched banners read `SubtitleView.SpeakerDialogText.CommonTextObj` and
  `SubtitleView.TextDialog.CommonTextObj`. Pass their full `Font` (including outline),
  `ColorAndOpacity`, `ShadowOffset`, and `ShadowColorAndOpacity` to two independently
  owned `W_Text_C` instances after construction; never mutate the subtitle source structs.
  Measure unwrapped text to lay out adjacent yellow title and white body segments, then
  wrap within the available width. Do not hardcode a font size when matching subtitle
  settings. `SubtitleView` can disappear during ordinary play, not just world transitions:
  logs showed banners failing before layout despite successful companion forwarding.
  Retain the copied styles in two collapsed viewport-owned `W_Text_C` widgets, not borrowed
  Lua struct wrappers whose source UObject can be collected. Capture while idle and refresh
  before displaying when a live subtitle view exists. Search other instances if `FindFirstOf`
  is stale. Drop holders on player changes; only missing both live and cached styles is an
  explicit banner error with retry. This does not change weapon-HUD positioning.
- Live log after a fresh load: the game received a Pandora event at age 1s but failed with
  "subtitle view unavailable" because nobody had spoken yet, so no style existed to retain.
  Live captures now persist `subtitle-style.txt` (`ZoneXM/style/1`, then `speaker` and `body`
  lines of 25 `|`-separated fields: font, material, typeface, size, spacing, outline, color,
  color rule, and shadow). It contains no notification text. Reconstruction uses
  `StaticFindObject`, then `LoadAsset` for non-transient paths. The font is required;
  missing materials are dropped with a log. Without a usable saved style, banners use the
  default `W_Text` font with yellow/white colors instead of failing. Struct-table
  reconstruction is mock-tested; its in-game fidelity still needs visual confirmation.
- Live banner creation failed on `CommonTextObj:SetWrapTextAt`: the native setter is not
  exposed as a UFunction in this game. `SetAutoWrapText` is reflected and sufficient with
  the fixed viewport width. Do not add mock methods to tests without checking reflection;
  the permissive original mock hid this failure.
- GSMTC metadata uses a separate Windows PowerShell 5.1 child: its .NET Framework WinRT
  projection supports `Windows.Media.Control`, unlike the PowerShell 7 audio watchdog.
  Keep media waits out of both the game thread and audio duck/fade loop. The bridge's
  `ZoneXM/1` snapshot is five newline-terminated UTF-8 lines (version, UTC epoch seconds,
  app ID, title, artist), no BOM; an empty title means inactive. Atomic replacement uses
  `[NullString]::Value` for the absent backup path in 5.1 (`$null` becomes an invalid empty
  string). Readers cap input at 4096 bytes and expire it after eight seconds.
- Notification Center access is separate from GSMTC. PowerShell's listener returned
  `Denied`; the initial locally registered WPF desktop package declaring `runFullTrust` and
  `uap3:userNotificationListener` successfully requested permission from its UI thread.
  `UserNotificationListener.GetNotificationsAsync(Toast)` then delivered a real synthetic
  toast into the shared ZoneXM folder (then `%LOCALAPPDATA%\Stalker2\Saved\ZoneXM`, now
  `%LOCALAPPDATA%\ZoneXM`), without appdata redirection only because the folder already existed.
  Fresh installs need the manifest's virtualization exclusion for that folder. Permission must be checked before and after
  each asynchronous read; denied/revoked access can otherwise look like an empty list.
- The companion now uses WinUI 3/Fluent with Windows App SDK, preserving package identity
  and notification permission. The external MSIX build must publish `App.xbf` and rename
  the assembly PRI to `resources.pri`; a successful compile alone does not verify startup.
  Both Minimize and Close hide to the native Shell tray; Exit restores audio and quits.
  Restoring from tray must also restore the `OverlappedPresenter`, not merely show a
  still-minimized window. No WinForms tray dependency is needed.
- Notification forwarding is now opt-in by exact app ID, checked both before text extraction
  and in the bridge. New apps cannot auto-enable. Legacy exclusions are not evidence of
  consent and are not migrated; the separate versioned settings file starts with an empty
  allowlist and stores the 0-100% retained-volume slider setting. Opt-in/out resets history.
- Notification snapshots are eight newline-terminated UTF-8 lines: `ZoneXM/notification/1`,
  UTC heartbeat seconds, event-received seconds, app ID, event ID, app display name,
  title, body. All text fields have control characters removed and are capped at 240
  Unicode scalars. Empty app/title means idle; fresh idle snapshots still own the banner
  surface over GSMTC. Events expire after 30 seconds; heartbeat staleness is eight.
  Keep event deduplication independent of media-track deduplication and track the
  currently displayed widget's key separately when changing sources.
- The listener exposes Notification Center entries, not "a banner was shown" events:
  Do Not Disturb and per-app banner suppression are not an equivalent filter. Ian
  explicitly chose new Notification Center entries as the prototype's forwarding policy.
  Baseline the current list on startup/resume; never replay existing notification history.
- Ian chose to show banners regardless of combat/dialogue/bark danger state; only pause or
  a missing player defers them. Danger still drives audio ducking. A Pandora notification was
  missed when forwarding had to be restarted manually and could stop after a transient
  `0x80070005` read: the helper now auto-resumes when permission is already granted and retries
  failed polls with 5-60 second backoff while keeping its history baseline. Lua logs
  metadata-only receipt, pause wait, and expiry once per event for correlation.
- The packaged companion owns its audio worker directly (no PowerShell child). Keep raw
  CoreAudio pointers on its dedicated COM-initialized MTA thread; use session instance IDs,
  not PIDs, because one app can expose multiple volumes. Every discarded enumeration
  reference is released, and retained references are restored/released on clear or exit.
  The worker shares `ZoneXM.Watchdog.Singleton` with the legacy script and must hold/release
  that mutex on the same thread. Notification permission and pause are independent of audio.
- TArray elements are `RemoteUnrealParam` — `:get()` before `:ToString()`.
- Console-verb gold on `/Script/Stalker2.CustomConsoleManager{RK,Build,AM,AA,…}`:
  `XSpawnObjBySID`, `XCreateItemInInventoryByID`, `XApplyEffectOnNPCByUID`,
  `XTeleportNPCToPlayer`, `XForceWeather`, `XStartEmission`, ~450 total
  (see `build/exe-scan.txt`). Call the UFunctions directly on live instances.
- `DumpAllObjects()` while playing works (~0.7 s) — re-dump per session; it is the map of
  everything.

## PDA world map (ZoneAtlas)

- The PDA map is a scene capture, not a widget texture. `BP_WorldMapScene_C`
  (`/Script/Stalker2.WorldMapScene`, in `WorldMap_WP`) has a `Map` StaticMeshComponent. Its
  MID of `M_WorldMapSceneMaterial` samples the texture parameter **`MapTexture`**, which
  `SceneCaptureComponent` renders into `RT_WorldMap`. `W_MapZoomContainer.MapTexture` is an
  Image widget, a red herring.
- Vanilla textures: `T_WorldMap_UDIM` (base, pakchunk16) and `T_DLCWorldMap_UDIM` (DLC1
  container, 202 MB bulk, the one owners actually see). Map mods (Topographic, Topo Dark)
  are Zone Kit NewContent containers shadowing `T_DLCWorldMap_UDIM`. They all share one path,
  so only one can win.
- Relocating a texture package without the editor: run `retoc to-legacy` (the input dir needs
  `global.utoc/ucas` hardlinked beside the mod container). Then same-length byte-patch the
  package path and object name in `.uasset` (the summary PackageName plus the name map; the
  `.uexp` has neither). Rename the files to match, since retoc derives the package name from the
  path, then run `to-zen --version UE5_5`. The round trip is byte-identical. Name-map hashes go
  stale harmlessly.
- retoc 0.1.5 `to-zen` never compresses, so a 71 MB Topo Dark ucas becomes 3.2 GB.
- UE4SS `LoadAsset(path)` fails ("can't load") for retoc-built packages: it goes through the
  asset registry, and those packages have no registry entry. Use
  `StaticFindObject("/Script/AssetRegistry.Default__AssetRegistryHelpers"):GetAsset({ PackageName
  = FName, AssetName = FName })`, which is FAssetData::GetAsset → LoadObject by path, the same call
  BPModLoaderMod makes. A cached texture can be GC'd and recycled, so re-check its path before reuse.
- Mod Configuration Menu 2.0 from Lua: the manager is `BP_MCM_Manager_C`, spawned per level and
  only in `WorldMap_WP`, so find it with FindAllOf and skip `Default__`. Call
  `AddUniqueModID(ModID)` every few seconds, because the menu lists only IDs added this session.
  `RegisterModSetting` takes 20 params: ModID, SettingID, HoverText, ModHeaderTex, Author,
  Category, CategoryHeaderTex, Type (0 = Bool), Bool, Int, Float, FloatStep, String, Transform,
  Vector, Rotator, ComboOptions (string array), ComboSelected, Keybind (a string), ButtonText.
  `RegisterDefaultModSetting` takes the same params.
  - Registering only appends new (ModID, SettingID) pairs; there is no remove.
  - The SettingID is the label shown in the menu.
  - Values persist in the save game.
  - To read values, poll `mgr.AllSettings` (an `ST_MCM_ModSetting` array). Its fields have GUID
    suffixes (`ModID_19_…`, `SettingID_20_…`, `BoolValue_18_…`), so match them by prefix.
- MCM's hotkey is **F9**. Any other UE4SS mod bound to F9 also fires while MCM opens. A
  `DumpAllObjects` on F9 (old MolotovFire/ZoneLink dev binds) froze the game, with MCM itself
  logging nothing. Use the built-in Keybinds `ObjectDumper` (Ctrl+J) for dumps instead.
- Map mods packed before the 2.0 (UE 5.5) update fail `retoc to-legacy` with "different versions
  PerfectHashWithOverflow and ReplaceIoChunkHashWithIoHash" against the current `global.utoc`.
  They were cooked for the old engine, so the ZoneAtlas builder skips them with a warning.
- PDA map hint bar: `W_MapPage_C` has `MoveToPlayerPositionHint`, `ShowLegendHint`, and others,
  as `W_HintInputController_C` in the HorizontalBox `ContextualHintsBox`. Each holds
  `PlatformSwitcher` → active view → `HintIconImage`. On keyboard that is a
  `W_HintImageKeyboard_C` with HintBackground and HintImage (Image) and HintChar (RichTextBlock).
  Its label is `LeftText`/`RightText` (`W_Text_C`). There are no native setters for an arbitrary
  key, so ZoneAtlas builds its own `W_HintImageKeyboard_C` and `W_Text_C`, then copies the brush
  and text style from a live hint.

## PDA codex data (ZoneCodex)

- `Game.en.csv` keys use the `ST_S2BaseGameLocalization/` prefix. The families used are:
  - Items: `sid_items_<LocalizationSID>_name` and `_description`. Several prototypes can share
    one `LocalizationSID`, for example `PArtifactBrain` → `GArtifactNightStar`.
  - Effects: `sid_effects_<SID>_name`.
  - Mutants: `sid_misc_statisticspack_pda_statictics_mutant_<id>`. The "statictics" typo is the
    game's own.
  - Faction lore (curated, `FACTION_LORE_KEYS` in `build_codex.py`): loading-screen tips
    `sid_lscreen_Loading_screen_<NN>_desc`, location blurbs `sid_locations_{region|hub}_<id>_desc`,
    and for Scientists `sid_lscreen_advicespack_Loading_screen_<NN>_desc`.
  - Factions: `sid_misc_answer_faction_<Id>`.
  - Relation labels: `sid_misc_Faction_{Enemy|Dislike|Neutral|Friend}_Name`.
- Mutant trophies are `EItemType::MutantLoot` with `LocalizationSID = mutpartspack_MutantPart<X>`.
  Match them to the statistics ids by that suffix or by the SID minus `Loot`. Mouldy blind dog,
  rat, and shadow chimera have no trophy.
- The amok is the DLC's `Object68`: `Statistics.cfg` `MutantsSID` lists it in the amok's slot, and
  its render is `Stats/Mutants/big/T_Object68_statisticbig`. Its prototypes, including the "Hand of
  Amok" trophy (`sid_items_DLC01_object68hand_*`), are DLC data. `extract-gamedata.ps1` now
  decodes the DLC item prototypes, but the codex doesn't link that trophy yet.
- `RelationPrototypes.cfg` `Default` holds:
  - a child → parent `Factions` hierarchy;
  - symmetric `A<->B = value` `Relations`;
  - `RelationLevelRanges`, assumed to be Enemy ≤ -800, Dislike -799..-201,
    Neutral -200..200, and Friend 201+.
- Anomaly prototypes have no localized names, and factions have no localized descriptions.
- Blueprints:
  - `ItemPrototypes.cfg` has 80 `Blueprint_*` items (`refkey=BlueprintTemplate`,
    `InvisibleInPlayerInventory = true`). `FittingWeaponsSIDs` names the gear, armor included.
  - The upgrades a blueprint unlocks list it under `RequiredItemPrototypeSIDs` in
    `UpgradePrototypes.cfg`. Their `Text` and `Hint` fields are already full keys
    (`sid_upgrades_<X>_name` / `_description`).
  - `Statistics.cfg` `Blueprints.Items` (`[*] = SID`) is the set behind "Blueprints found": 77.
    It leaves out the story suppressor (`FaustPsyResist_Quest_1_1`, no gear) and both
    `SciSEVA_Scientific_Armor` blueprints. `BattleExoskeleton_Varta_Armor_Upgrade_4` is counted
    but unlocks no upgrade.
  - Use the gear's `ItemSlotType` for its class (`Pistol`, `PrimaryWeapon`, `Body`, `Head` →
    `sid_misc_pda_reward_{handgun|weapon|armor|helmet}`); SID suffixes lie (the M10 is `_HG`).
    Weapons carry a `StatisticIconImagePath` render; armor has none.
  - Stash locations are `Stash_Blueprint_*` generators placed in `SpawnActorPrototypes.cfg`
    (coordinates only, a very slow file to scan). ZoneCodex doesn't use them.
- Runtime localization: `/Script/Engine.Default__KismetTextLibrary:FindTextInLocalizationTable(
  "ST_S2BaseGameLocalization", key, out, "")` returns a bool and fills `out.OutText` (UE4SS
  out-params land in the passed table under the parameter name). The culture comes from
  `Default__KismetInternationalizationLibrary:GetCurrentCulture()`. No StringTable asset is
  loaded for that namespace, so `TextFromStringTable` doesn't apply. ZoneCodex data stores
  `{sid_...}` templates plus English fallbacks and expands them on the game thread; in-game
  behaviour is not yet verified, and the log line reports game versus fallback counts.
- `CppMediator.GetItemsCountInInventory(pawn, sid)` counts only the items the player is carrying.
  It does not see stashes, discovery history, or reputation, and it returns 0 for hidden items
  (`InvisibleInPlayerInventory = true`), blueprints included. ZoneCodex reads those from the save
  files instead; see Save files below.

- Inventory grid data, from `ItemPrototypes.cfg` after inheritance:
  - `ItemGridWidth` / `ItemGridHeight` are the footprint in cells: rifles 4–6 × 2, armor 2 × 3,
    most ammo 2 × 1.
  - `MaxStackCount` is the stack size, but weapons and armor carry 999 and still take one
    footprint per copy, so ZoneCodex treats Weapon and Armor as single items. Artifacts carry 1,
    yet ZoneCodex stacks repeats of them (and of binoculars, detectors and NVGs) in one piece with
    a count, as consumables stack, rather than repeating the footprint.
  - Throwables (`EItemType::Grenade`: F1, RGD-5) have no caliber; they get the side grid in
    Weapons & Ammo, so guns and ammo can be arranged apart from them. Underbarrel launcher
    rounds (`EAmmoCaliber::AVOG`, `AHEDP`) join them there, since launchers are gun-mounted
    accessories; RPG rockets (`APG7V`) and Gauss batteries (`AGA`) stay with the ammo.
  - Ammo names its `Caliber = EAmmoCaliber::X`. Weapons name a `GeneralWeaponSetup` in
    `WeaponData\WeaponGeneralSetupPrototypes.cfg` (plus the Deluxe DLC copy), whose `AmmoCaliber`
    is the matching caliber. Underbarrel launchers aren't modeled, so VOG/HEDP/GA ammo matches no gun.
- ZoneCodex's grid is a `/Script/UMG.Overlay` inside a ScrollBox inside a SizeBox. Cells and pieces
  are Overlay children positioned by slot padding; the Overlay's desired size comes from a
  background Image's `Brush.ImageSize`, so the ScrollBox scrolls natively. Cell tiles are
  `Visible` and pieces click-through, so polled `IsHovered` on the cells finds the one under the
  cursor. A `ScrollBox` never reports `IsHovered` in game, even with the cursor over its content,
  so it can't gate that scan; ZoneCodex gates on the `Visible` cell-layer Overlay once that has
  been seen hovered along with a cell.
- Weapon inventory icons are layered. The item's `Icon` is a bare `_body` texture; the
  attachments it comes with are drawn over it. Take the weapon setup's
  `PreinstalledAttachmentsItemPrototypeSIDs` (`AttachSID`s, whether or not `bHiddenInInventory`)
  and draw each `CompatibleAttachments` entry with a matching `AttachPrototypeSID`, in list order,
  as its `WeaponSpecificIcon`. Each layer is a full-size texture (648x258 for the RAM-2) already
  positioned on the body, so it stacks at 0,0; `IconPosX`/`IconPosY` aren't used for this icon.
  A setup without its own lists takes its refkey parent's (`Gun_Texas_SG_GS` lists its own;
  templates' lists are empty). Default magazines are layers too, so a bare body has none.
- Inventory pieces should be filled with the color a cell tile renders at (`#181615` over
  ZoneCodex's grid), covering the footprint inset by half a grid line: the lines inside a piece
  disappear and the lines between pieces stay.
- PDA widgets, read from exported `UIRemaster/PDA` blueprints:
  - The root is `W_PDABookView_C`, native `/Script/Stalker2.PDAView`. Its `Switcher` holds the
    pages; `W_BestiaryPage_C` is an unused page whose root `Overlay` holds only a red
    "In Progress" text block.
  - `NavigationPanel` (`W_PDANavigationPanel_C`) has `W_PDANavPanelSlot_C` buttons.
    `BestiaryBtn` (`ButtonId "Bestiary"`, `sid_misc_pda_TopPanel_Bestiary` = "Archive") ships
    `Collapsed` and disabled. Q/E are the `UIPDAPreviosMenu`/`UIPDANextMenu` actions.
  - ZoneCodex shows and enables that button, collapses the placeholder, and adds its widgets with
    `AddChildToOverlay`. The page is active when `Switcher:GetActiveWidgetIndex()` equals
    `GetChildIndex(BestiaryPage)`. Only one mod can use this slot; "Live PDA Tab" mods use it
    or add native tabs.
  - Showing the button and adding page content works in game; the navigation panel switches to
    the page on its own.
- Upgrades-style layout (`W_UpgradePage`): a 505-wide left column (78-high top bar tinted
  `#131211`, then `T_pda_questframe_top`/`_tileing`/`_bot`), a 9-wide
  `T_pda_decorleftline_tileing` divider, a fill right pane, and a 76-high hint bar. Textures are
  under `/Game/GameLite/FPS_Game/UIRemaster/UITextures/PDA/` (`Journal/`, `PDAView/QuestBackground/`,
  `PDAView/Frame/MidleFrame/`).
- `W_Text_C` takes the game's font styles through `TextSettings.FontStyleId` (an FName; create it
  with `EFindName.FNAME_Add`). Styles used: `PDAQuestSlotName` (18), `PDAQuestDetailsRegion` (11),
  `PDAQuestDetailsNameMain` (27), `PDAQuestDetails` (17), `PDACurrQuestBtn` (15, dark text).
- Plain `/Script/UMG.Image` widgets come from `StaticConstructObject(class, page.WidgetTree)` and
  are placed with Overlay slot padding. ZoneCodex does not instantiate native PDA slot widgets
  (`PDAUpgradesSlot` and so on) outside their panels.
- The game's `UImage` has no `SetBrushSize`. Size images by writing `image.Brush.ImageSize`;
  `SetDesiredSizeOverride` set before parenting does not stick, so images draw at the 32x32
  default brush size.
- Click targets on PDA pages: use Slate `IsHovered` on the topmost hit-testable widget.
  `SlateBlueprintLibrary.IsUnderLocation(widget:GetCachedGeometry(), ...)` never matched in game
  (UE4SS doesn't marshal the native `FGeometry`). UE4SS mouse keybinds fire from `GetAsyncKeyState`
  sampling, and the poll runs after the press, so ZoneCodex also accepts the target hovered on the
  previous poll.
- UE4SS has no mouse-wheel key (`GetAsyncKeyState` can't see it). ZoneCodex catches the wheel with
  visible UMG `ScrollBox`es (`SizeBox` → `ScrollBox` with `ConsumeMouseWheel = Always` → a tall
  `Spacer`). Each poll reads how far `GetScrollOffset` moved from its rest point (32 Slate units per
  notch, `Slate.GlobalScrollAmount`) and resets it. A catcher steals Slate hover from everything
  beneath it, so each list row gets its own catcher, which is also that row's hover and click target;
  one list-wide catcher broke row clicks. The detail text needs no catcher: it sits in a real
  `ScrollBox`, which scrolls itself.
- Vanilla Notes (`W_PDANotesDetails`) scrolls its text in a `ScrollBox` whose `WidgetBarStyle`
  thumbs are flat `#C1B7A8` quads (DrawAs Image on `T_white`, alpha 0.5, 1.0 when hovered or
  dragged), 3 units thick, with no shadow brushes. A brush with DrawAs Image and no resource
  draws its tint flat, so ZoneCodex writes those fields one by one (DrawAs and the tint's
  R/G/B/A); assigning a table over the struct does nothing. Cap the scroll panel's `SizeBox` with
  `MaxDesiredHeight` so long text can't grow the page, and let the fill slot set the real height.
- Pictures: mutant renders are `PDA/Stats/Mutants/big/T_*_statisticbig`, referenced from the
  `ObjPrototypes.cfg` struct whose `NameSID` is the statistics name. Faction badges are
  `StyleManager/FactionIconsDataTable` rows (`T_icon_fraction_*`); they are white masks that
  ZoneCodex tints `#CABFB0`. Mutant renders, faction badges, and the Notes-style scroll panel are
  confirmed in game.
- Item icons are the prototype's `Icon = Texture2D'/Game/...'`; `PaperSprite` icons are
  placeholders. Load them with `StaticFindObject`, then `LoadAsset`.
- UMG tints (`SetColorAndOpacity`, `FLinearColor`) are linear. Convert sRGB hex samples
  (`((c + 0.055) / 1.055) ^ 2.4`), or every colour renders too bright. Upgrades tab buttons
  (`W_PDAUpgradesButton`) are `ButtonCollorEnable #232120` and selected `ButtonCollorDisable
  #CABFB0`; the detail pane is a plain `#141210`. The button's rounded ends are
  `Journal/T_button_side` (5x50) caps either side of a stretched middle, the right cap mirrored
  with render scale X = -1, and the label is centred in an Overlay slot; ZoneCodex centres it
  in a SizeBox slot. Font styles fix the text colour
  (`bUseFontColor`), so light and dark tab text are separate labels.
- PDA UI sounds: `/Game/GameLite/FPS_Game/UIRemaster/UISounds/BaseGame_UISounds` maps `EUISound`
  to Wwise events under `/Game/_STALKER2/Audio/WwiseAudio/Events/UI/` (`PDA/SFX_PDA_JournalTabSwitch`
  = 32, `PDA/SFX_UI_Upgrade/SFX_UI_Upgrade_Switch` = UpgradeItemSelect 28, ...). No PDA widget
  asset references a sound: C++ passes the `EUISound` constant to one native player (no
  UFunction, so UE4SS hooks can't see it). Disassembling `Stalker2-Win64-Shipping.exe` (capstone;
  rebase the object dump's `[f: ...]` thunk addresses with `.pdata` function starts) shows the
  Upgrades page posts JournalTabSwitch from `ClickButtonMenu` (its All/Weapon/Armor/Helmet
  `MenuButtons`) and `UIPDANavigationLeft/Right`, and UpgradeItemSelect from
  `UpgradeMenuWidget:OnSectionClicked/OnUpgradeClick`. `UIPDANavigationUp/Down` play nothing,
  and the wheel axis forwards to a list widget virtual. The shipping exe has no RTTI, so native
  slot clicks are untraceable. From Lua, use `/Script/AkAudio.Default__AkGameplayStatics:
  PostEventAtLocation(event, location, rotator, worldContext)`, which takes no delegate.
- Inventory grid lines: draw them as the gaps between cell tiles over one background, every
  tile inset by half the gap. 1-unit line images rounded to 0 pixels at some DPI scales and
  vanished, which made the grid look uneven.
- Drag and drop: UE4SS keybinds fire only on press, so ZoneCodex reads the button state each
  poll with `PlayerController:IsInputKeyDown({ KeyName = FName("LeftMouseButton") })`. If that
  returns nothing, a click carries the piece until the next click. While the button is held,
  Slate stops reporting `IsHovered` (the press captures the mouse), so a dragged piece maps the
  cursor (`GetMousePositionOnPlatform` / `GetViewportScale`, plus the grid's scroll offset) to a
  cell through the grid's on-screen origin. Each hovered cell bounds that origin to a cell-sized
  range, and the ranges narrow as the cursor moves. Hover can come back stale on release, and
  after a wheel scroll it keeps the old cell until the cursor moves. So a held drag drops where
  its last held poll aimed, and stale hover never teaches the origin. Each grid (the main one and
  the throwables' side grid) learns its own origin from its own cells.
- Grid widths are fixed budgets, not measured: UE4SS can't marshal `FGeometry`, so widget sizes
  can't be read. The grids fill the Notes page's text column plus picture (1244 units): 19
  columns alone, or 14 beside a 4-column side grid, each with room for its scrollbar.
- A `ScrollBox` draws `WidgetStyle.TopShadowBrush`/`BottomShadowBrush` whenever it isn't at its
  ends. Hidden wheel catchers rest mid-scroll, so set both brushes' `DrawAs` to None, or every
  catcher draws dark bands over the background behind it.
- Six Archive tabs crowd the vanilla button fonts (`PDACurrQuestBtn` 15, `PDAQuestDetails` 17).
  The font style table isn't exported, so ZoneCodex render-scales both labels to 14.
- Vanilla item popup: `/Game/GameLite/FPS_Game/UIRemaster/Inventory/W_ItemInfo.W_ItemInfo_C`
  (native parent `/Script/Stalker2.ItemInfo`). Its C++ fills it from a live item; created
  standalone with `WidgetBlueprintLibrary:Create`, its named parts (`HeaderText`,
  `ItemDescription`, `Price`, `Weight`, `OneItemWeight`, `AmmoTypeRichText`,
  `FittingWeaponsRichText`, ...) take `SetText(FText)`. ZoneCodex collapses the stat, durability,
  and attachment parts it has no data for. Only a few parts are Blueprint variables; the rest
  (`WeaponInfoBox`, `ItemStatValueBox`, `ArmorValuesBox`, ...) return nothing as properties and
  are found by walking `WidgetTree.RootWidget` with `GetChildrenCount`/`GetChildAt` and matching
  `GetFName()`. Left showing, `WeaponInfoBox` (top padding -45) overlaps the description and its
  empty blocks leave a gap. A `Hidden` (not `Collapsed`) popup still lays out, so its desired
  size is known before it shows.
- Item prototypes from the DLC editions live outside `pakchunk0`, under
  `Stalker2/Content/GameLite/DLCGameData/<Edition>/` in their own chunks (PreOrder 101, Deluxe
  102, Ultimate 104 on Steam 2.1.0), e.g. the SIRCA and Varta suits. They only add SIDs, each
  refkeying a base prototype (`refurl=../../../GameData/...`). `extract-gamedata.ps1` finds the
  chunks with `repak list` and decodes them to `extracted/decoded/DLCGameData`.
- Inventory sounds: `/Game/_STALKER2/Audio/WwiseAudio/Events/UI/Inventory/SFX_Inventory_Pickup_Item`
  and `SFX_Inventory_Place_Item`. They may not be loaded until the inventory has been opened;
  `LoadAsset` loads them.
- The styled layout is mock-tested only; image creation and font styles are not verified in game yet.

## Save files (ZoneCodexSave)

Verified on Steam 2.1.0 across 21 saves. Saves are in
`%LOCALAPPDATA%\Stalker2\Saved\<platform>\SaveGames\Data\*.sav`, with `CampaignsSave.sav` one
level up.

- Container: a u32 decompressed size, then one Oodle Kraken stream. A slot save decodes to about
  28 MB; `CampaignsSave.sav` decodes to about 25 KB.
- Oodle is statically linked into `Stalker2-Win64-Shipping.exe` (RVA `0x2683B00` in 2.1.0), with
  no export. To find it, look for the `lea reg,[rip+disp]` instructions that reference the
  assertion text `oo2::OodleLZ_Decompress` in `.rdata`. Both resolve, through `.pdata`, to one
  function whose prologue is `[3E] 40 55 53 56 57 41 54 ... 48 81 EC`.
  - Call it with `(comp, compLen, raw, rawLen, fuzzSafe=1, 0, 0, NULL, 0, NULL, NULL,
    decoderMem, 8 MB, threadPhase=3)`. Success returns `rawLen`.
  - Only scan sections with `IMAGE_SCN_MEM_READ`: `.retplne` and `.voltbl` are mapped with no
    access.
  - Offline, after `LoadLibraryEx(DONT_RESOLVE_DLL_REFERENCES)`, Oodle still works once the
    exe's CRT imports (`memset` and friends) are bound to System32 DLLs. That is how
    `SaveExtractTool.exe` checks the parser without the game.
- Name tables: the u32 at offset 5 points to a region that runs to EOF. It holds sets of a u16
  table count, then per table a u16 name count and u16-length strings. Item records index the
  **last** set; item SIDs sit in tables 4 and 5.
- Items follow the marker `\x11\x00struct FModelItem` (u32 count) and run until
  `struct FModelItemContainer`.
  - Each record is `uid u32 (0x30xxxxxx)`, `u32`, `table u8`, `name u16`,
    `grid cell u32 (FFFFFFFF = off-grid)`, `owner u32`, `quantity i32`: 23 bytes.
  - Off-grid backpack records are the equipped gear: on one save they were exactly the
    equipped weapons, armor, and other slotted items (11 kinds). `CppMediator.GetItemsCountInInventory` leaves
    equipped items out, so ZoneCodex adds them from the extract's `equipped` map.
  - The uid repeats within about 40 bytes after the record. Use that repeat as the anchor, scan
    without overlap, and dedupe by uid.
- Owners: `0x38000000` is the player's backpack (the first container). The u32 right after
  `class UItemManager` is the personal stash (`0x38000001`); the ids after it are other
  containers.
- Blueprints the player holds appear as backpack records. `CampaignsSave.sav` lists every
  blueprint picked up as u16-length strings between its `Analytics` marker and the next
  `CampaignExtension` / `SaveSlotStorage` / `CampaignDifficulties` section. It is written at
  exit, so it can include blueprints newer than the last slot save. ZoneCodex counts the union
  of both.
- `babtiss/stalker2-save-checker` (public) reads the same Analytics block.

## Trade / misc

- Bartender restock = `TradeRegenHoursPassed8` (8 **game** hours) — sleep before concluding
  a trade overlay failed. `XCreateItemInInventoryByID` is the oracle for "is the prototype
  live".
- Mechanically-generated cfg text can be **silently ignored** (parse failure); hand-written
  edits parsed. Byte-surgical line edits beat regex spans.
- Achievements: the "mods disable achievements" gate is mod.io-subsystem only. UE4SS + paks
  - console verbs are below the detection floor. Never ship via the in-game mod.io browser.
