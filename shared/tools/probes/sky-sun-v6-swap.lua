-- SkySunProbe v6: temporary diagnostic for the r10 curve-swap question (safe to delete).
-- v5 decoded SunPositionCurve (G=azimuth yaw, B=elevation, A=night anti-azimuth). v6 asks the
-- question that gates r10: does `set WeatherController SunPositionCurve <path>` repoint the
-- property AND move the rendered sun? It swaps in a garbage curve (RadiationColorCurve) for 20 s
-- - the sun should visibly jump - then restores the vanilla path the same way, with readback
-- counters so the log decides even if the visuals are missed.
-- Run in DAYTIME game time (the sun must be visible). Any Time Zone source works; its syncs do
-- not touch this property. Stay outdoors, watch the sun. Quit WITHOUT saving afterwards.

local sequence_started = false
local last_game_seconds = nil
local console_route = nil
local holder_active = false

local VANILLA_CURVE = "/Game/light/SunPositionCurve.SunPositionCurve"
local GARBAGE_CURVE = "/Game/GameLite/Blueprints/Curves/Radiation/RadiationColorCurve.RadiationColorCurve"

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

local function controller_or_nil()
    local controller = FindFirstOf("WeatherController")

    if controller and controller:IsValid() then
        return controller
    end

    return nil
end

local function current_curve_name()
    local controller = controller_or_nil()

    if not controller then
        return "no WeatherController"
    end

    local ok, curve = pcall(function()
        return controller.SunPositionCurve
    end)

    if not ok or not curve or not curve:IsValid() then
        return "unreadable"
    end

    return curve:GetFullName()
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

    log("console route: NONE found; the sequence cannot run")
    return nil
end

local function send_swap(path)
    if not console_route then
        return
    end

    pcall(console_route, "set WeatherController SunPositionCurve " .. path)
end

local function start_swap_holder(path, expected_suffix, duration_ms)
    holder_active = true
    local elapsed = 0
    local held_count = 0
    local missed_count = 0
    local cycle_count = 0

    LoopAsync(250, function()
        if not holder_active then
            return true
        end

        elapsed = elapsed + 250

        ExecuteInGameThread(function()
            if not holder_active then
                return
            end

            if cycle_count > 0 then
                if string.find(current_curve_name(), expected_suffix, 1, true) then
                    held_count = held_count + 1
                else
                    missed_count = missed_count + 1
                end
            end

            cycle_count = cycle_count + 1
            send_swap(path)

            if elapsed % 5000 == 0 then
                log(string.format(
                    "swap holder t+%ds: property now [%s]; previous sets held %d, missed %d of %d cycles",
                    elapsed / 1000, current_curve_name(), held_count, missed_count, cycle_count - 1))
            end
        end)

        if elapsed >= duration_ms then
            holder_active = false
            return true
        end

        return false
    end)

    log(string.format("swap holder started: pinning SunPositionCurve to %s every 250 ms", path))
end

local function at(delay_ms, action)
    ExecuteWithDelay(delay_ms, function()
        ExecuteInGameThread(action)
    end)
end

local function run_sequence()
    log("v6: starting the ~35 s curve-swap sequence (WATCH THE SUN)")
    log("baseline property: " .. current_curve_name())

    at(2000, function()
        console_route = find_console_route()
    end)

    at(4000, function()
        log("SWAP: garbage curve in - KEY OBSERVATION: does the sun jump/sit at the horizon?")
        start_swap_holder(GARBAGE_CURVE, "RadiationColorCurve", 20000)
    end)

    at(26000, function()
        holder_active = false
        log("RESTORE: vanilla curve back via the same `set` route")
        send_swap(VANILLA_CURVE)
    end)

    at(28000, function()
        log("after restore, property: " .. current_curve_name())
        log("KEY OBSERVATION: is the sun back to normal?")
    end)

    at(34000, function()
        log("final property: " .. current_curve_name())
        log("ALL DONE - note whether the sun jumped and returned, then quit WITHOUT saving")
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

log("v6 loaded: waiting for a level; make sure it is DAYTIME game time and the sun is visible")
