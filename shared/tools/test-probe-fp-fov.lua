-- Mock harness for probe-fp-fov.lua: lua54 test-probe-fp-fov.lua probe-fp-fov.lua
local probePath = assert(arg[1], "Pass the path to probe-fp-fov.lua")

local logs, loops, binds = {}, {}, {}
local nextLoop = 0
local mpc = { TanFOV = 1.0, CurrentFOV = 90.0 }

local function object(fields)
    fields.IsValid = function()
        return true
    end

    return fields
end

local function name(text)
    return { s = text, ToString = function(self) return self.s end }
end

local camera = object({
    FieldOfView = 90, FirstPersonFieldOfView = 90, bEnableFirstPersonFieldOfView = false,
    FirstPersonScale = 1, bEnableFirstPersonScale = false,
})

function camera:SetFirstPersonFieldOfView(value)
    self.FirstPersonFieldOfView = value
end

function camera:SetEnableFirstPersonFieldOfView(value)
    self.bEnableFirstPersonFieldOfView = value
end

local pawn = object({ GetComponentByClass = function() return camera end })
local controller = object({
    K2_GetPawn = function() return pawn end,
    PlayerCameraManager = { GetFOVAngle = function() return 90 end },
})
local parameters = {
    { ParameterName = name("TanFOV"), DefaultValue = 1.0 },
    { ParameterName = name("CurrentFOV"), DefaultValue = 90.0 },
}
local collection = object({
    ScalarParameters = {
        ForEach = function(_, callback)
            for index, parameter in ipairs(parameters) do
                callback(index, { get = function() return parameter end })
            end
        end,
    },
})
local library = object({
    GetScalarParameterValue = function(_, _, _, parameterName) return mpc[parameterName.s] end,
    SetScalarParameterValue = function(_, _, _, parameterName, value) mpc[parameterName.s] = value end,
})

print = function(message) logs[#logs + 1] = message end
FName = name
Key = { SEVEN = "7", EIGHT = "8", NINE = "9" }
ModifierKey = { CONTROL = 1, ALT = 2 }
RegisterKeyBind = function(key, _, callback) binds[key] = callback end
ExecuteInGameThread = function(callback) callback() end
CancelDelayedAction = function(handle)
    if handle then
        loops[handle] = nil
    end
end
LoopInGameThreadWithDelay = function(_, callback)
    nextLoop = nextLoop + 1
    loops[nextLoop] = callback
    return nextLoop
end
StaticFindObject = function(path)
    if path:find("MPC_FOV", 1, true) then
        return collection
    elseif path:find("KismetMaterialLibrary", 1, true) then
        return library
    end

    return object({})
end
package.preload.UEHelpers = function()
    return { GetPlayerController = function() return controller end }
end

-- Odd handles are the 16 ms hold loops; even handles are the 2 s reports.
local function press(key, gameRewrites)
    binds[key]()

    for _ = 1, 3 do
        if gameRewrites then
            mpc.TanFOV = 1.0
        end

        for handle, callback in pairs(loops) do
            if handle % 2 == 1 then
                callback()
            end
        end
    end
end

local function near(actual, expected, label)
    assert(math.abs(actual - expected) < 1e-6, string.format("%s: %s ~= %s", label, actual, expected))
end

dofile(probePath)

press("7")
near(mpc.TanFOV, 1.30, "first TanFOV step")
press("7")
press("7")
near(mpc.TanFOV, 0.75, "third TanFOV step")
press("7")
near(mpc.TanFOV, 1.0, "TanFOV restored")
assert(next(loops) == nil, "hold loops cancelled")

press("7", true)
near(mpc.TanFOV, 1.30, "multiplier tracks a game that rewrites every frame")

press("8")
assert(camera.bEnableFirstPersonFieldOfView and camera.FirstPersonFieldOfView == 70, "camera step 1")
press("9")
near(mpc.TanFOV, 1.0, "restore-all TanFOV")
assert(camera.FirstPersonFieldOfView == 90 and not camera.bEnableFirstPersonFieldOfView, "restore-all camera")

for _, line in ipairs(logs) do
    assert(not line:find("ERROR", 1, true), line)
end

io.write("probe-fp-fov mock: OK\n")
