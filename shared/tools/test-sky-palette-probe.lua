local probePath = assert(arg[1], "Pass the path to sky-sun-v9-live-palette.lua")
local writeLine = print

local function fixture()
    local bindings = {}
    local logs = {}
    local objects = {}
    local timers = {}

    local function object(class, path, properties)
        properties.GetFullName = function()
            return class .. " " .. path
        end
        properties.IsValid = function()
            return true
        end
        objects[path] = properties
        return properties
    end

    local function curve(name, red)
        return object("CurveLinearColor", "/Game/" .. name, {
            GetLinearColorValue = function()
                return { R = red, G = 0, B = 0 }
            end,
        })
    end

    local function preset(name, horizon, zenith)
        return object("WeatherPresetDataAsset", "/Game/" .. name, {
            WeatherState = { SkySphere = { HorizonColor = { Curve = horizon }, ZenithColor = { Curve = zenith } } },
        })
    end

    local original = curve("Original", 0.1)
    local donor = curve("Donor", 0.5)
    local controlCurve = curve("Control", 0.2)
    local target = preset("Target", original, donor)
    local control = preset("Other", controlCurve, controlCurve)
    local horizon = target.WeatherState.SkySphere.HorizonColor
    local controller = object("WeatherController", "/Game/Controller", {
        SolarTime = 16.25,
        SourcePreset = target,
        TargetPreset = target,
    })
    setmetatable(controller, {
        __index = function(_, key)
            assert(key == "SkySphereHorizonColor")
            return horizon.Curve:GetLinearColorValue()
        end,
    })

    local environment = setmetatable({
        Key = { F7 = "F7" },
        RegisterKeyBind = function(key, callback)
            bindings[key] = callback
        end,
        ExecuteInGameThread = function(callback)
            callback()
        end,
        ExecuteWithDelay = function(delay, callback)
            timers[delay] = callback
        end,
        FindFirstOf = function()
            return controller
        end,
        FindAllOf = function()
            return { target, control }
        end,
        StaticFindObject = function(path)
            return objects[path]
        end,
        LoadAsset = function(path)
            assert(path == "/Game/Original")
            objects[path] = original
            return original
        end,
        print = function(message)
            logs[#logs + 1] = message
        end,
        require = function()
            return {
                GetPlayerController = function()
                    return object("PlayerController", "/Game/Player", {
                        K2_GetPawn = function()
                            return object("Pawn", "/Game/Pawn", {})
                        end,
                    })
                end,
            }
        end,
    }, { __index = _G })

    assert(loadfile(probePath, "t", environment))()
    return {
        bindings = bindings,
        control = control,
        controlCurve = controlCurve,
        controller = controller,
        donor = donor,
        horizon = horizon,
        logs = logs,
        objects = objects,
        original = original,
        timers = timers,
    }
end

local function logged(test, text)
    return table.concat(test.logs):find(text, 1, true) ~= nil
end

local swap = fixture()
assert(swap.horizon.Curve == swap.original and next(swap.timers) == nil)
swap.bindings.F7()
assert(swap.horizon.Curve == swap.donor)
swap.objects["/Game/Original"] = nil
swap.timers[2000]()
assert(swap.objects["/Game/Original"] == swap.original and swap.horizon.Curve == swap.donor)
swap.timers[8000]()
swap.timers[14000]()
assert(logged(swap, "A baseline hour=16.250 live=(0.1000"))
assert(logged(swap, "B +14s hour=16.250 live=(0.5000"))
assert(swap.control.WeatherState.SkySphere.HorizonColor.Curve == swap.controlCurve)
assert(logged(swap, "control unchanged"))
swap.objects["/Game/Original"] = nil
swap.timers[15000]()
swap.timers[1000]()
assert(swap.horizon.Curve == swap.original, "automatic restore must reload the original if necessary")
assert(logged(swap, "A after restore hour=16.250 live=(0.1000"))

local blend = fixture()
blend.controller.TargetPreset = blend.control
blend.bindings.F7()
assert(blend.horizon.Curve == blend.original and next(blend.timers) == nil)
assert(logged(blend, "weather is blending"))

local transition = fixture()
transition.bindings.F7()
transition.controller.TargetPreset = transition.control
transition.timers[2000]()
assert(transition.horizon.Curve == transition.original)
assert(logged(transition, "weather changed"))

local overwritten = fixture()
overwritten.bindings.F7()
overwritten.horizon.Curve = overwritten.controlCurve
overwritten.timers[2000]()
assert(overwritten.horizon.Curve == overwritten.controlCurve, "restore must not clobber an external write")
assert(logged(overwritten, "horizon reference was overwritten"))

local stopped = fixture()
stopped.bindings.F7()
local previousTimeout = stopped.timers[15000]
stopped.bindings.F7()
assert(stopped.horizon.Curve == stopped.original)
stopped.bindings.F7()
previousTimeout()
assert(stopped.horizon.Curve == stopped.donor, "a previous run's timer must not restore a new run")
stopped.bindings.F7()
assert(stopped.horizon.Curve == stopped.original)

writeLine("Sky palette probe: swap, restore, weather guards, and stale timer checks passed")
