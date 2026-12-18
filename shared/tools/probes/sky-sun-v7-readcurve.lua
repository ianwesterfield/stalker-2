-- SkySunProbe v7: temporary read-only diagnostic for the r10 curve swap (safe to delete).
-- Logs which asset WeatherController.SunPositionCurve actually points at, every 5 s for 30 s,
-- plus samples of that curve at the current hour. Tells apart the three suspects:
--   * vanilla path  -> the `set` command never landed (object properties unsupported?)
--   * None/invalid  -> the `set` nulled the property (asset not resolvable at runtime)
--   * /TimeZone/Sun/... -> the swap works; the rendered arc is the curve's actual content
-- Load any save on Local or Chornobyl, wait ~30 s, quit. No writes, no commands.

local started = false
local last_game_seconds = nil
local samples_taken = 0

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

local function report_once()
    local controller = FindFirstOf("WeatherController")

    if not controller or not controller:IsValid() then
        log("no WeatherController instance found")
        return
    end

    local ok, curve = pcall(function()
        return controller.SunPositionCurve
    end)

    if not ok then
        log("SunPositionCurve read failed: " .. tostring(curve))
        return
    end

    if not curve or not curve:IsValid() then
        log("SunPositionCurve is None/invalid - the `set` nulled it (asset not resolvable)")
        return
    end

    local manager = manager_or_nil()
    local clock_hours = 12.0

    if manager then
        clock_hours = manager.GameHours + manager.GameMinutes / 60.0
    end

    local sample_ok, color = pcall(function()
        return curve:GetLinearColorValue(clock_hours)
    end)

    if sample_ok and color then
        log(string.format(
            "SunPositionCurve = %s | clock=%.2f curve G(az yaw)=%.2f B(elev)=%.2f A=%.2f",
            curve:GetFullName(), clock_hours, color.G, color.B, color.A))
    else
        log("SunPositionCurve = " .. curve:GetFullName() .. " (sample failed)")
    end
end

LoopAsync(5000, function()
    ExecuteInGameThread(function()
        if not started then
            local manager = manager_or_nil()

            if not manager then
                return
            end

            if last_game_seconds and manager.GameTimeSecondsDouble > last_game_seconds then
                started = true
                log("v7: reporting the live SunPositionCurve every 5 s")
            end

            last_game_seconds = manager.GameTimeSecondsDouble
            return
        end

        report_once()
        samples_taken = samples_taken + 1

        if samples_taken == 6 then
            log("ALL DONE - read-only probe, safe to quit")
        end
    end)

    return samples_taken >= 6
end)

log("v7 loaded: waiting for a level; will report the live SunPositionCurve (read-only)")
