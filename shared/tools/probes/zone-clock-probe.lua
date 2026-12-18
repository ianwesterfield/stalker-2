-- ZoneClockProbe v3: temporary diagnostic for the ZoneClock mod (safe to delete).
-- Tests whether `set TimeManager CurrentDate <datetime>` snaps the visible clock persistently.
-- Fully automatic, ~40 s once a level is loaded and the clock is advancing.
-- STAY IN GAME for the whole run (tabbing out or opening menus freezes time).
--   t=2   find a console route (KismetSystemLibrary CDO, then the game's PC actor)
--   t=4   set TimeManager CurrentDate 2021.08.01-15.30.00  -> clock should snap to 15:30 and
--         KEEP advancing from there; it is night in the save, so WATCH THE SKY: if the sky
--         follows, it should turn to afternoon daylight
--   t=16  XSetWeatherTime 15 30 0 -> watch the sky again
--   t=28  direct CurrentDate assignment from Lua via KismetMathLibrary.MakeDateTime (backup route)
-- Results go to UE4SS.log, prefixed [ZoneClockProbe]. Quit WITHOUT saving afterwards.

local sequence_started = false
local last_game_seconds = nil
local console_route = nil

local function log(message)
    print(string.format("[ZoneClockProbe] %s\n", message))
end

local function manager_or_nil()
    local manager = FindFirstOf("TimeManager")

    if manager and manager:IsValid() then
        return manager
    end

    return nil
end

local function sample(label)
    local manager = manager_or_nil()

    if not manager then
        log(label .. ": no TimeManager instance found")
        return nil
    end

    log(string.format(
        "%s: clock=%02d:%02d:%02.0f SpeedFactor=%.6f GameTimeSeconds=%.1f WeatherTimeSeconds=%.1f paused=%s",
        label,
        manager.GameHours,
        manager.GameMinutes,
        manager.GameSecondsClamped,
        manager.SpeedFactor,
        manager.GameTimeSecondsDouble,
        manager.WeatherTimeSeconds,
        tostring(manager.bIsPaused)
    ))
end

local function find_console_route()
    local kismet = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
    local world = UEHelpers and UEHelpers.GetWorld and UEHelpers.GetWorld()

    local ok = pcall(function()
        kismet:ExecuteConsoleCommand(world, "XSetTimeSpeed 1", nil)
    end)

    if ok then
        log("console route: KismetSystemLibrary.ExecuteConsoleCommand works")
        return function(command)
            kismet:ExecuteConsoleCommand(world, command, nil)
        end
    end

    local pc = FindFirstOf("PC")

    ok = pcall(function()
        pc:ConsoleCommand("XSetTimeSpeed 1", true)
    end)

    if ok then
        log("console route: PC:ConsoleCommand works")
        return function(command)
            pc:ConsoleCommand(command, true)
        end
    end

    log("console route: NONE found; command tests will be skipped")
    return nil
end

local function run_command(label, command)
    if not console_route then
        log(label .. " skipped: no console route")
        return
    end

    local ok, problem = pcall(console_route, command)
    log(string.format("%s: %s -> %s", label, command, ok and "sent" or ("failed: " .. tostring(problem))))
end

local function at(delay_ms, action)
    ExecuteWithDelay(delay_ms, function()
        ExecuteInGameThread(action)
    end)
end

local function run_sequence()
    log("level detected, clock advancing; starting the 40 s sequence (STAY IN GAME, WATCH THE SKY)")
    sample("baseline (t=0)")

    at(2000, function()
        console_route = find_console_route()
    end)

    at(4000, function()
        sample("before set CurrentDate (t=4)")
        run_command("set CurrentDate", "set TimeManager CurrentDate 2021.08.01-15.30.00")
        sample("immediately after (t=4)")
    end)

    at(6000, function()
        sample("set CurrentDate +2 s (t=6)")
    end)

    at(14000, function()
        sample("set CurrentDate +10 s (t=14)")
    end)

    at(16000, function()
        sample("before XSetWeatherTime (t=16)")
        run_command("XSetWeatherTime", "XSetWeatherTime 15 30 0")
        sample("immediately after (t=16)")
    end)

    at(18000, function()
        sample("XSetWeatherTime +2 s (t=18)")
    end)

    at(26000, function()
        sample("XSetWeatherTime +10 s (t=26)")
    end)

    at(28000, function()
        local manager = manager_or_nil()
        local kismet_math = StaticFindObject("/Script/Engine.Default__KismetMathLibrary")

        if not manager or not kismet_math then
            log("direct CurrentDate test skipped: missing TimeManager or KismetMathLibrary")
            return
        end

        sample("before direct CurrentDate write (t=28)")
        local ok, problem = pcall(function()
            manager.CurrentDate = kismet_math:MakeDateTime(2021, 8, 1, 6, 45, 0, 0)
        end)
        log("direct CurrentDate = MakeDateTime(2021-08-01 06:45) " .. (ok and "accepted" or ("failed: " .. tostring(problem))))
        sample("immediately after (t=28)")
    end)

    at(30000, function()
        sample("direct write +2 s (t=30)")
    end)

    at(38000, function()
        sample("direct write +10 s (t=38)")
        log("ALL DONE - quit WITHOUT saving")
    end)
end

local helpers_ok, helpers = pcall(require, "UEHelpers")
UEHelpers = helpers_ok and helpers or nil

LoopAsync(2000, function()
    if sequence_started then
        return true
    end

    ExecuteInGameThread(function()
        if sequence_started then
            return
        end

        local manager = manager_or_nil()

        if not manager then
            return
        end

        if last_game_seconds and manager.GameTimeSecondsDouble > last_game_seconds then
            sequence_started = true
            run_sequence()
        end

        last_game_seconds = manager.GameTimeSecondsDouble
    end)

    return sequence_started
end)

log("v3 loaded: waiting for a level with an advancing clock (stay in game once loaded)")
