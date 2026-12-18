-- SkySunProbe v4: temporary diagnostic for Time Zone's sky-only offset question (safe to delete).
-- v3 proved (visually) that StartSunSetTime/EndSunSetTime drive the rendered sky when pinned by
-- direct Lua writes. v4 asks the question that gates the r9 design: does the engine's
-- `set WeatherController <prop> <value>` console command land on these properties too?
-- If yes, a Blueprint-only Time Zone can hold seasonal windows itself; if not, it needs UE4SS.
--
-- Self-arms like v3: pins weather time to 03:00 every 10 s until the pin holds (set Time Zone's
-- source to GAME in S2MM after loading - it reloads from the save). Then ~45 s:
--   S1  weather 20:25, holder sends the two `set` commands every 250 ms; Lua only READS back
--   S2  weather 21:00 - if `set` lands, sky stays day-bright (and readback shows 23.0)
--   S3  weather 23:10 - sunset should happen here if `set` lands
--   S4  restore via direct Lua write, verify, park at noon
-- The readback counters decide the question even if the visuals are missed.
-- Stay in game, outdoors, sky visible; do NOT alt-tab. Quit WITHOUT saving.

local sequence_started = false
local last_game_seconds = nil
local console_route = nil
local weather_controller = nil
local original_window = nil
local hold_window_active = false
local mpc_writer_active = false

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
    if weather_controller and weather_controller:IsValid() then
        return weather_controller
    end

    weather_controller = FindFirstOf("WeatherController")

    if weather_controller and weather_controller:IsValid() then
        return weather_controller
    end

    return nil
end

local function sample(label)
    local manager = manager_or_nil()
    local controller = controller_or_nil()

    if not manager then
        log(label .. ": no TimeManager instance found")
        return
    end

    local solar = "n/a"

    if controller then
        local ok, value = pcall(function()
            return controller.SolarTime
        end)

        if ok then
            solar = string.format("%.3f", value)
        end
    end

    log(string.format(
        "%s: clock=%02d:%02d SolarTime=%s WeatherTimeSeconds=%.1f paused=%s",
        label,
        manager.GameHours,
        manager.GameMinutes,
        solar,
        manager.WeatherTimeSeconds,
        tostring(manager.bIsPaused)
    ))
end

local function dump_sun_window(label)
    local controller = controller_or_nil()

    if not controller then
        log(label .. ": no WeatherController instance found")
        return
    end

    local ok, text = pcall(function()
        return string.format(
            "SunRise %.3f-%.3f SunSet %.3f-%.3f",
            controller.StartSunRiseTime,
            controller.EndSunRiseTime,
            controller.StartSunSetTime,
            controller.EndSunSetTime
        )
    end)

    log(label .. ": " .. (ok and text or ("read failed: " .. tostring(text))))
end

local function dump_mpc_parameters(label, collection)
    if not collection or not collection:IsValid() then
        log(label .. ": collection not available")
        return
    end

    log(label .. ": " .. collection:GetFullName())

    local ok, problem = pcall(function()
        collection.ScalarParameters:ForEach(function(index, element)
            local parameter = element:get()
            log(string.format("  scalar[%d] %s default=%.4f",
                index, parameter.ParameterName:ToString(), parameter.DefaultValue))
        end)
    end)

    if not ok then
        log(label .. ": scalar dump failed: " .. tostring(problem))
    end
end

local function environment_mpc_or_nil()
    local controller = controller_or_nil()

    if not controller then
        return nil
    end

    local ok, collection = pcall(function()
        return controller.EnvironmentMPC
    end)

    if ok and collection and collection:IsValid() then
        return collection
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

    log("console route: NONE found; the sequence cannot run")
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

local function write_sun_window(start_set, end_set)
    local controller = controller_or_nil()

    if not controller then
        return false
    end

    local ok = pcall(function()
        controller.StartSunSetTime = start_set
        controller.EndSunSetTime = end_set
    end)

    return ok
end

local function start_window_holder(start_set, end_set)
    hold_window_active = true

    LoopAsync(250, function()
        if not hold_window_active then
            return true
        end

        ExecuteInGameThread(function()
            if hold_window_active then
                write_sun_window(start_set, end_set)
            end
        end)

        return false
    end)

    log(string.format("holder started: SunSet window pinned to %.2f-%.2f every 250 ms", start_set, end_set))
end

local function stop_window_holder()
    hold_window_active = false

    if original_window then
        local restored = write_sun_window(original_window.start_set, original_window.end_set)
        log("holder stopped; original SunSet window restore " .. (restored and "ok" or "FAILED"))
    else
        log("holder stopped; no original window captured to restore")
    end
end

local function mpc_write_and_readback(value)
    local collection = environment_mpc_or_nil()
    local kismet_material = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")
    local world = UEHelpers and UEHelpers.GetWorld and UEHelpers.GetWorld()

    if not collection or not kismet_material or not world then
        return nil, "missing collection/library/world"
    end

    local parameter_name = FName("WEATHER_TimeOfDay")

    local ok, problem = pcall(function()
        kismet_material:SetScalarParameterValue(world, collection, parameter_name, value)
    end)

    if not ok then
        return nil, "write failed: " .. tostring(problem)
    end

    local read_ok, readback = pcall(function()
        return kismet_material:GetScalarParameterValue(world, collection, parameter_name)
    end)

    if not read_ok then
        return nil, "readback failed: " .. tostring(readback)
    end

    return readback, nil
end

local function start_mpc_writer(value, duration_ms)
    mpc_writer_active = true
    local elapsed = 0
    local overwrite_count = 0
    local cycle_count = 0

    LoopAsync(100, function()
        if not mpc_writer_active then
            return true
        end

        elapsed = elapsed + 100

        ExecuteInGameThread(function()
            if not mpc_writer_active then
                return
            end

            -- Pre-read: if the engine restored SolarTime since our last write, we are
            -- fighting a per-frame writer and the readback successes are misleading.
            local collection = environment_mpc_or_nil()
            local kismet_material = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")
            local world = UEHelpers and UEHelpers.GetWorld and UEHelpers.GetWorld()

            if collection and kismet_material and world then
                local read_ok, pre_value = pcall(function()
                    return kismet_material:GetScalarParameterValue(world, collection, FName("WEATHER_TimeOfDay"))
                end)

                if read_ok and cycle_count > 0 and math.abs(pre_value - value) > 0.1 then
                    overwrite_count = overwrite_count + 1
                end
            end

            cycle_count = cycle_count + 1
            local readback, problem = mpc_write_and_readback(value)

            if elapsed % 5000 == 0 then
                if problem then
                    log(string.format("MPC writer t+%ds: %s", elapsed / 1000, problem))
                else
                    log(string.format(
                        "MPC writer t+%ds: wrote %.1f, readback %.4f, engine overwrote %d/%d cycles (WATCH THE SKY)",
                        elapsed / 1000, value, readback, overwrite_count, cycle_count))
                end
            end
        end)

        if elapsed >= duration_ms then
            mpc_writer_active = false
            return true
        end

        return false
    end)

    log(string.format("MPC writer started: WEATHER_TimeOfDay=%.1f every 100 ms for %ds", value, duration_ms / 1000))
end

local function start_console_window_holder(start_set, end_set)
    hold_window_active = true
    local elapsed = 0
    local landed_count = 0
    local reverted_count = 0
    local cycle_count = 0

    LoopAsync(250, function()
        if not hold_window_active then
            return true
        end

        elapsed = elapsed + 250

        ExecuteInGameThread(function()
            if not hold_window_active then
                return
            end

            -- Read back BEFORE this cycle's set: shows whether the previous set landed/held.
            local controller = controller_or_nil()

            if controller and cycle_count > 0 then
                local ok, current = pcall(function()
                    return controller.StartSunSetTime
                end)

                if ok then
                    if math.abs(current - start_set) < 0.01 then
                        landed_count = landed_count + 1
                    else
                        reverted_count = reverted_count + 1
                    end
                end
            end

            cycle_count = cycle_count + 1

            if console_route then
                pcall(console_route, string.format("set WeatherController StartSunSetTime %.2f", start_set))
                pcall(console_route, string.format("set WeatherController EndSunSetTime %.2f", end_set))
            end

            if elapsed % 5000 == 0 then
                local ok, current = pcall(function()
                    local c = controller_or_nil()
                    return c and c.StartSunSetTime or -1
                end)

                log(string.format(
                    "console holder t+%ds: StartSunSetTime now %.3f; previous sets held %d, reverted/missed %d of %d cycles",
                    elapsed / 1000, ok and current or -1, landed_count, reverted_count, cycle_count - 1))
            end
        end)

        return false
    end)

    log(string.format("console holder started: `set WeatherController` pins %.2f-%.2f every 250 ms", start_set, end_set))
end

local function at(delay_ms, action)
    ExecuteWithDelay(delay_ms, function()
        ExecuteInGameThread(action)
    end)
end

local function run_sequence()
    log("v4: starting the ~45 s console-set sequence")
    sample("baseline (t=0)")

    at(2000, function()
        dump_sun_window("initial sun window (t=2)")

        local controller = controller_or_nil()

        if controller then
            local ok = pcall(function()
                original_window = {
                    start_set = controller.StartSunSetTime,
                    end_set = controller.EndSunSetTime,
                }
            end)

            if not ok then
                original_window = nil
            end
        end
    end)

    -- Phase S: pin the window via console `set` commands only
    at(4000, function()
        log("PHASE S: sunset window pinned to 23.0-23.5 via console `set` only")
        start_console_window_holder(23.0, 23.5)
        run_command("S1", "XSetWeatherTime 20 25 0")
    end)

    at(14000, function()
        dump_sun_window("S window check (t=14)")
        run_command("S2", "XSetWeatherTime 21 0 0")
        log("S2: KEY OBSERVATION - day-bright sky here means `set` lands; sunset means it does not")
    end)

    at(24000, function()
        run_command("S3", "XSetWeatherTime 23 10 0")
        log("S3: KEY OBSERVATION - mid-sunset here = `set` fully drives the window")
    end)

    -- Restore via direct Lua write and park at noon
    at(34000, function()
        log("PHASE S4: restoring the original window (direct Lua write)")
        stop_window_holder()
        dump_sun_window("S4 window after restore (t=34)")
        run_command("S4", "XSetWeatherTime 12 0 0")
    end)

    at(42000, function()
        dump_sun_window("final window (t=42)")
        sample("final (t=42)")
        log("ALL DONE - note your sky observations for S2/S3, then quit WITHOUT saving")
    end)
end

local helpers_ok, helpers = pcall(require, "UEHelpers")
UEHelpers = helpers_ok and helpers or nil

local gate_started = false

local function start_gate()
    log("level detected; verifying Time Zone is not resyncing (set source to GAME in S2MM now if you haven't)")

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

            run_command("gate", "XSetWeatherTime 3 0 0")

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
                        log("gate passed: weather time held at 03:00 - Time Zone is idle; starting the sequence")
                        run_sequence()
                    else
                        log(string.format(
                            "gate: clock snapped to %02d:%02d - Time Zone is still resyncing; set source to GAME in S2MM (retrying every 10 s)",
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

log("v4 loaded: waiting for a level; the sequence self-arms only once the GAME source holds (stay in game, sky visible)")
