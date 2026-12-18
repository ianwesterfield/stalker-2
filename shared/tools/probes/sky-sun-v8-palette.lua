-- SkySunProbe v8: temporary diagnostic for the lingering sunset palette (safe to delete).
-- The horizon stays sunset-orange long after the windows' civil dusk. Two suspects predict
-- different hour behavior:
--   * raw-hour colors: the glow dies near the VANILLA dusk hours (~21:00-22:00) no matter what
--     the windows say
--   * night-fraction phase: the glow dies a fixed fraction into the window-defined night, so
--     stepping the clock deep into the night kills it proportionally
-- The probe holds the r11 winter windows and curve, then steps the evening hour by hour.
-- Set Time Zone's source to GAME in S2MM first (the gate waits for it). Stay outdoors, watch
-- the western horizon at each step. Quit WITHOUT saving.

local sequence_started = false
local gate_started = false
local last_game_seconds = nil
local console_route = nil
local holder_active = false

local WINTER_WINDOWS = {
    StartSunRiseTime = "7.30",
    EndSunRiseTime = "7.96",
    StartSunSetTime = "15.85",
    EndSunSetTime = "16.52",
}
local WINTER_CURVE = "/TimeZone/Sun/Sun_22_12_1.Sun_22_12_1"

local STEPS = {
    { delay = 4000, hour = "17", label = "dusk + 0.5 h" },
    { delay = 16000, hour = "18", label = "dusk + 1.5 h" },
    { delay = 28000, hour = "19", label = "dusk + 2.5 h" },
    { delay = 40000, hour = "20", label = "dusk + 3.5 h" },
    { delay = 52000, hour = "21", label = "vanilla sunset hour" },
    { delay = 64000, hour = "23", label = "vanilla deep night" },
    { delay = 76000, hour = "2", label = "middle of the window night" },
}

local function log(message)
    print(string.format("[SkySunProbe] %s\n", message))
end

local function manager_or_nil()
    local manager = FindFirstOf("TimeManager")

    if manager and manager:IsValid() then
        return manager
    end

    return nil
end

local function find_console_route()
    local kismet = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
    local world = UEHelpers and UEHelpers.GetWorld and UEHelpers.GetWorld()

    local ok = pcall(function()
        kismet:ExecuteConsoleCommand(world, "XSetTimeSpeed 1", nil)
    end)

    if ok then
        return function(command)
            kismet:ExecuteConsoleCommand(world, command, nil)
        end
    end

    return nil
end

local function run_command(command)
    if console_route then
        pcall(console_route, command)
    end
end

local function start_holder()
    holder_active = true

    LoopAsync(250, function()
        if not holder_active then
            return true
        end

        ExecuteInGameThread(function()
            if not holder_active then
                return
            end

            for property_name, value in pairs(WINTER_WINDOWS) do
                run_command(string.format("set WeatherController %s %s", property_name, value))
            end

            run_command("set WeatherController SunPositionCurve " .. WINTER_CURVE)
        end)

        return false
    end)

    log("holder started: winter windows + winter curve pinned every 250 ms")
end

local function at(delay_ms, action)
    ExecuteWithDelay(delay_ms, function()
        ExecuteInGameThread(action)
    end)
end

local function run_sequence()
    log("v8: stepping the evening; note at each step whether the western horizon still glows")
    start_holder()

    for _, step in ipairs(STEPS) do
        at(step.delay, function()
            run_command(string.format("XSetWeatherTime %s 0 0", step.hour))
            log(string.format("STEP %s:00 (%s) - GLOW OR DARK?", step.hour, step.label))
        end)
    end

    at(88000, function()
        holder_active = false
        run_command("set WeatherController StartSunRiseTime 4.5")
        run_command("set WeatherController EndSunRiseTime 5.5")
        run_command("set WeatherController StartSunSetTime 20.5")
        run_command("set WeatherController EndSunSetTime 21.5")
        run_command("set WeatherController SunPositionCurve /Game/light/SunPositionCurve.SunPositionCurve")
        run_command("XSetWeatherTime 12 0 0")
        log("ALL DONE - vanilla restored, parked at noon; quit WITHOUT saving")
    end)
end

local helpers_ok, helpers = pcall(require, "UEHelpers")
UEHelpers = helpers_ok and helpers or nil

local function start_gate()
    log("level detected; set Time Zone's source to GAME - the probe starts once the pin holds")

    ExecuteInGameThread(function()
        console_route = find_console_route()
    end)

    LoopAsync(10000, function()
        if sequence_started then
            return true
        end

        ExecuteInGameThread(function()
            if sequence_started then
                return
            end

            run_command("XSetWeatherTime 3 0 0")

            ExecuteWithDelay(3000, function()
                ExecuteInGameThread(function()
                    if sequence_started then
                        return
                    end

                    local manager = manager_or_nil()

                    if not manager then
                        return
                    end

                    if manager.GameHours >= 2 and manager.GameHours <= 4 then
                        sequence_started = true
                        log("gate passed: Time Zone is idle; starting the ~90 s hour sweep")
                        run_sequence()
                    else
                        log(string.format(
                            "gate: clock snapped to %02d:%02d - set source to GAME in S2MM (retrying every 10 s)",
                            manager.GameHours, manager.GameMinutes))
                    end
                end)
            end)
        end)

        return sequence_started
    end)
end

LoopAsync(2000, function()
    if gate_started then
        return true
    end

    ExecuteInGameThread(function()
        if gate_started then
            return
        end

        local manager = manager_or_nil()

        if not manager then
            return
        end

        if last_game_seconds and manager.GameTimeSecondsDouble > last_game_seconds then
            gate_started = true
            start_gate()
        end

        last_game_seconds = manager.GameTimeSecondsDouble
    end)

    return gate_started
end)

log("v8 loaded: waiting for a level; set Time Zone source to GAME after loading")
