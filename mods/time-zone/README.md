# Time Zone

Formerly Zone Clock; r1–r7 below were built under that name. r8 is the same design, renamed.

A Blueprint-only Zone Kit mod that runs the in-game clock on real time. It has one setting in
S2MM (Stalker 2 Mod Manager), **Time source**:

| Option                    | Effect                                                                          |
| ------------------------- | ------------------------------------------------------------------------------- |
| Local (system clock)      | Resyncs game time to your PC's clock every second (default).                    |
| Game (vanilla)            | No sync. Restores vanilla time speed once, then leaves the clock alone.          |
| Chornobyl (Kyiv time)     | Resyncs game time to Kyiv time (UTC+2, or UTC+3 from the last Sunday of March to the last Sunday of October) every second. |

Without S2MM installed, the mod runs on the default (Local).

## How it works

`BP_TimeZone` is a ticking `ModWorldSubsystem`. Each tick it reads the S2MM setting. While a
player is in a level and the source is Local or Chornobyl, every second (and on a source
change) it runs one console command:

`XSetWeatherTime H M S` snaps the visible clock and the sky to the target time. The HUD/PDA
clock and the sky run on TimeManager's *weather* time, found with UE4SS probing. r7 deliberately
does not send `XSetGameTime`: the internal gameplay counter is left to advance normally.

The clock advances at the game's existing rate between corrections; it is not continuously
real-time. At vanilla 24× speed it can gain roughly 23 seconds before each correction; no clock,
lighting or weather jumps were noticeable in play.

Because internal gameplay time still runs at the game's 24× rate, systems that read it (scheduled
hours, NPC routines, quest timers) may not match the displayed clock.

On startup/source changes, `XSetTimeSpeed 1` restores normal timing, including recovery from r5.
Choosing Game then leaves the clock alone. Periodic syncs never set `SpeedFactor` or simulation
speed. No game-config override or UE4SS component is required by this design.

**Older builds (r1–r4):** r1/r2 sent `XSetTimeSpeed 0.0416667`, which slowed movement and
animations and hid MCM's tab in S2MM. r3/r4 used `XSetGameTime` alone, which moves only the
internal counter — the visible clock never followed. Switching to Game recovers from any of them.

**r5:** time sources switched correctly and the PDA stayed synced with a real-world clock, but the
reduced `SpeedFactor` caused intermittent walking inside a whirlwind anomaly. Camera movement and
aiming stayed normal. Switching to Game immediately restored walking. r6 removes that rate override.

**r6:** walking became normal, but the player could not escape an anomaly; HP reached zero and
instantly refilled, whereas Game mode allowed normal death. r6 still reset the internal gameplay
clock every second; r7 removes that reset and syncs only weather time.

**r7 (current):** confirmed in play. The PDA stayed synced to local time; whirlwind anomalies
damaged the player and could be escaped, and a gravitational anomaly also behaved normally.

**Rejected r8 idea:** restore r5's real-time `SpeedFactor` but switch it back to 1 while the player
overlaps an `Anomaly` actor. Other systems likely depend on the same gameplay timer, so per-system
exceptions would be fragile; r7 avoids changing the timer instead.

**Before removing the mod:** set the source to Game once, so normal simulation speed is restored.

## Compatibility

Time Zone doesn't conflict with other mods' files, but its behavior can override theirs. On Local or
Chornobyl, any change another mod makes to the time of day is overwritten at the next one-second
sync (during active gameplay). That includes the visible clock/sky changes from time-skip,
sleep-anywhere and longer-day mods. Internal gameplay time is not synchronized to the display;
this does not guarantee quests or other systems ignore weather-time changes.
Simulation speed is restored only on startup/source changes, not every second. To let another mod
control the clock, set the source to Game.

## TimeManager findings (UE4SS probes)

Probed live with a temporary UE4SS Lua mod (`ZoneClockProbe`, now disabled in `mods.txt`):

- The visible HUD/PDA clock and the sky follow TimeManager's **weather time**; `XSetWeatherTime`
  snaps them persistently. `GameHours`/`GameMinutes` are per-tick reflections (writing them
  reverts on the next tick), and `CurrentDate` (a plain FDateTime) drives nothing visible.
- `XSetGameTime` sets only the internal counter `GameTimeSecondsDouble`
  (`visible seconds = counter × RealToGameTimeCoef`); the display never re-derives after jumps.
- At `TimeManager.SpeedFactor = 0.0416667`, the visible clock measured 1.00 s/s and
  `WorldSettings.TimeDilation` stayed 1. That did not prove gameplay timing was unaffected:
  the later r5 playtest found choppy walking inside whirlwind anomalies. r6+ leave the rate vanilla.
- `XSetTimeSpeed` resets `SpeedFactor` *and* dilates the whole game — the r2 slow-motion bug.
- Direct Lua property writes worked in the probes. Those writes do not establish whether the
  equivalent `set` console command succeeds; a command being sent is not proof of its effect.
- `pak/` also holds an untested `RealToGameTimeCoef = 1` config patch (`scripts\pack-time-rate.ps1`),
  retained as an undeployed experiment, not part of the r7 design.

## Build

The pipeline is generated from [editor/blueprint_spec.py](editor/blueprint_spec.py) and follows the
same steps as Holstered Detector. Close Zone Kit before running it.

```powershell
cd mods\time-zone\scripts
.\pipeline.ps1 -Setup   # graph + S2MM assets + BP_TimeZone with variables/defaults (headless)
# In Zone Kit: paste the three graphs from the copy window (S2MM, S2MMSubsystem, BP_TimeZone),
# Compile and Save each, then press Package once.
.\pipeline.ps1          # verify, cook, deploy to ~mods\TimeZone
```

Tests for the generated graph, including the Kyiv DST switch dates:

```powershell
cd mods\time-zone\editor
python -m unittest -v test_build_graph
```

### Just want to look at the Blueprint?

You don't need the full pipeline. Generate the Event Graph as paste-ready text, then paste it into
any Blueprint's Event Graph in Zone Kit to inspect or edit it:

```powershell
cd mods\time-zone\editor
python build_graph.py ..\out\BP_TimeZone_EventGraph.t3d
```

The graph reads its member variables (`TimeSource`, `AppliedSource`, `SyncTimer`, `TargetTime`,
`SettingsClass`) from [editor/blueprint_spec.py](editor/blueprint_spec.py). Create them first, or
run `pipeline.ps1 -Setup`, which creates them for you.

## License

MIT; see [LICENSE](LICENSE). The vendored S2MM toolkit in [vendor/s2mm-toolkit](vendor/s2mm-toolkit)
keeps its own MIT license.

## In-game checks

r7 passed:

- The PDA stayed synced to local time.
- Whirlwind anomalies damaged the player and could be escaped; a gravitational anomaly behaved normally.
- Sleeping, long walks between regions (Cordon to Zalissya) and guide fast travel (to Pripyat) kept
  local time with no issues.

Still worth checking after changes:

- The clock snaps to your local (or Kyiv) time shortly after loading in.
- Movement, animations and the MCM tab in S2MM stay normal.
- Switching the source in S2MM takes effect, and Game restores the vanilla 24× clock.
