-- SkySunProbe v5: temporary diagnostic for the SunPositionCurve investigation (safe to delete).
-- Read-only: no console commands, no property writes. Once a level is loaded it dumps to UE4SS.log:
--   * WeatherController's SunPositionCurve property (exact asset path, for the r10 `set` command)
--   * curve samples every half hour 0..24 and a fine sweep 0..1 (whichever the time axis is,
--     one sweep shows structure and the other shows a near-constant slice)
--   * every loaded CurveLinearColor asset (swap-test candidates for the next probe)
-- Load any save, wait ~10 s, quit. Time Zone's source setting does not matter.

local dumped = false
local last_game_seconds = nil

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

local function sample_curve(curve, in_time)
    local ok, color = pcall(function()
        return curve:GetLinearColorValue(in_time)
    end)

    if not ok or not color then
        return nil
    end

    return color
end

local function dump_curve_samples(curve, label, times)
    log(label)

    for _, in_time in ipairs(times) do
        local color = sample_curve(curve, in_time)

        if color then
            log(string.format("  t=%7.3f  R=%.6f  G=%.6f  B=%.6f  A=%.6f",
                in_time, color.R, color.G, color.B, color.A))
        else
            log(string.format("  t=%7.3f  sample failed", in_time))
        end
    end
end

local function hourly_times()
    local times = {}

    for half_hour = 0, 48 do
        times[#times + 1] = half_hour * 0.5
    end

    return times
end

local function fine_times()
    local times = {}

    for step = 0, 20 do
        times[#times + 1] = step * 0.05
    end

    return times
end

local function dump_everything()
    local controller = FindFirstOf("WeatherController")

    if not controller or not controller:IsValid() then
        log("no WeatherController instance found")
        return false
    end

    log("WeatherController: " .. controller:GetFullName())

    local ok, curve = pcall(function()
        return controller.SunPositionCurve
    end)

    if not ok or not curve or not curve:IsValid() then
        log("SunPositionCurve property not readable: " .. tostring(curve))
        return false
    end

    log("SunPositionCurve: " .. curve:GetFullName())

    local manager = manager_or_nil()

    if manager then
        log(string.format("current clock=%02d:%02d (for relating samples to the visible sun)",
            manager.GameHours, manager.GameMinutes))
    end

    dump_curve_samples(curve, "samples, half-hour steps 0..24:", hourly_times())
    dump_curve_samples(curve, "samples, fine steps 0..1:", fine_times())

    log("loaded CurveLinearColor assets (swap-test candidates):")

    local curves = FindAllOf("CurveLinearColor") or {}

    for _, candidate in ipairs(curves) do
        if candidate:IsValid() then
            log("  " .. candidate:GetFullName())
        end
    end

    log("ALL DONE - read-only probe, safe to quit")
    return true
end

LoopAsync(2000, function()
    if dumped then
        return true
    end

    ExecuteInGameThread(function()
        if dumped then
            return
        end

        local manager = manager_or_nil()

        if not manager then
            return
        end

        if last_game_seconds and manager.GameTimeSecondsDouble > last_game_seconds then
            dumped = dump_everything()
        end

        last_game_seconds = manager.GameTimeSecondsDouble
    end)

    return dumped
end)

log("v5 loaded: waiting for a level; will dump SunPositionCurve samples once the clock advances")
