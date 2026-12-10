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

### MCM from a Zone Kit mod (not used)

- The Zone Kit Python API can add functions and variables but not function parameters, and it can't
  create K2 nodes. An MCM stub Blueprint therefore can't be generated headlessly.
- S2MM 1.3.1's `S2MMCompat` is a cooked Blueprint plugin that declares a `ModConfigurationMenu`
  dependency and calls MCM, which shows that a separate MCM bridge plugin works.
- `E_MCM_SettingType` order: Bool 0, Int 1, Float 2, String 3, Transform 4, Vector 5, Rot 6,
  ComboBox 7, Keybind 8, Button 9.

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
