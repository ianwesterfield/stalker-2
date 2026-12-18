-- Dev-only UE4SS probe (v10 trace). Read-only: logs every frame-level change of the values that
-- size the first-person rig, so aim/binocular/eat transitions show who rewrites what, and when.
-- Ctrl+Alt+7 drops a numbered marker in the log before each action.
local UEHelpers = require("UEHelpers")

local COLLECTION_PATH = "/Game/_Stalker_2/Materials/MPC/MPC_FOV.MPC_FOV"
local MPC_NAMES = { "TanFOV", "CurrentFOV", "DisplayFOV", "AimAlpha" }
local CAMERA_NAMES = { "FieldOfView", "FirstPersonFieldOfView", "bEnableFirstPersonFieldOfView" }

local last = {}
local marker = 0
local startClock = os.clock()

local function log(message)
    print(string.format("[SkySunProbe] v10 %7.3f %s\n", os.clock() - startClock, message))
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

local function note(key, value)
    local text = type(value) == "number" and string.format("%.4f", value) or tostring(value)

    if last[key] ~= text then
        log(string.format("%s %s -> %s", key, tostring(last[key]), text))
        last[key] = text
    end
end

local function sample()
    local controller = UEHelpers.GetPlayerController()
    local collection = StaticFindObject(COLLECTION_PATH)
    local library = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")

    if not (isValid(controller) and isValid(collection) and isValid(library)) then
        return
    end

    for _, name in ipairs(MPC_NAMES) do
        note(name, library:GetScalarParameterValue(controller, collection, FName(name)))
    end

    local pawn = controller:K2_GetPawn()
    local cameraClass = StaticFindObject("/Script/Engine.CameraComponent")

    if isValid(pawn) and isValid(cameraClass) then
        local camera = pawn:GetComponentByClass(cameraClass)

        if isValid(camera) then
            for _, name in ipairs(CAMERA_NAMES) do
                note("camera." .. name, camera[name])
            end
        end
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

RegisterKeyBind(Key.SEVEN, { ModifierKey.CONTROL, ModifierKey.ALT }, function()
    marker = marker + 1
    log(string.format("==== MARKER %d ====", marker))
end)

log("loaded (read-only trace)")
