-- Dev-only UE4SS probe. Read-only: logs what the camera and the player report while the binoculars
-- or a scope zoom, so Panini Press can make its weight follow the view instead of switching off.
-- One line per game tick in which any value changed; nothing is written to the game.
local UEHelpers = require("UEHelpers")

local COLLECTION_PATH = "/Game/_Stalker_2/Materials/MPC/MPC_FOV.MPC_FOV"
local MPC_NAMES = { "CurrentFOV", "DisplayFOV", "AimAlpha", "TanFOV" }
local PANINI_CVAR = "r.LensDistortion.Panini.D"

local startClock = os.clock()
local lastValues

local function log(message)
    print(string.format("[BinocularTrace] %8.3f %s\n", os.clock() - startClock, message))
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

-- A value the object may not have (the pawn is not always the player character).
local function read(reader)
    local ok, value = pcall(reader)

    if not ok or value == nil then
        return "?"
    end

    if type(value) == "boolean" then
        return value and "1" or "0"
    end

    return string.format("%.3f", value)
end

local function sample()
    local controller = UEHelpers.GetPlayerController()

    if not isValid(controller) then
        return
    end

    local pawn = controller:K2_GetPawn()
    local collection = StaticFindObject(COLLECTION_PATH)
    local materials = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")
    local system = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")
    local cameraClass = StaticFindObject("/Script/Engine.CameraComponent")
    local values = {
        "bino=" .. read(function() return pawn:IsBinocularsInHands() end),
        "aiming=" .. read(function() return pawn:IsAiming() end),
        "aimAlpha=" .. read(function() return pawn:GetAimAlpha() end),
        "managerFOV=" .. read(function() return controller.PlayerCameraManager:GetFOVAngle() end),
        "cameraFOV=" .. read(function() return pawn:GetComponentByClass(cameraClass).FieldOfView end),
    }

    for _, name in ipairs(MPC_NAMES) do
        values[#values + 1] = "mpc" .. name .. "=" .. read(function()
            return materials:GetScalarParameterValue(controller, collection, FName(name))
        end)
    end

    values[#values + 1] = "weight=" .. read(function() return system:GetConsoleVariableFloatValue(PANINI_CVAR) end)
    local line = table.concat(values, " ")

    if line ~= lastValues then
        log(line)
        lastValues = line
    end
end

local handle
handle = LoopInGameThreadWithDelay(1, function()
    local ok, err = pcall(sample)

    if not ok then
        log("ERROR: " .. tostring(err) .. "; stopping")
        CancelDelayedAction(handle)
    end
end)

log("loaded (read-only trace)")
