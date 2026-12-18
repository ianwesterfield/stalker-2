-- Dev-only UE4SS probe (v9 A/B). Never shipped. Nothing is written until a hotkey is pressed;
-- Ctrl+Alt+9 restores every value this probe touched.
--   Ctrl+Alt+7  cycle MPC_FOV.TanFOV multiplier (viewmodel projection): x1.30, x1.60, x0.75, off
--   Ctrl+Alt+8  cycle CameraComponent first-person FOV: 70, 110, off
--   Ctrl+Alt+9  dump live values and restore everything
local UEHelpers = require("UEHelpers")

local COLLECTION_PATH = "/Game/_Stalker_2/Materials/MPC/MPC_FOV.MPC_FOV"
local TAN_FOV = "TanFOV"
local TAN_MULTIPLIERS = { 1.30, 1.60, 0.75 }
local CAMERA_FOVS = { 70.0, 110.0 }
local HOLD_INTERVAL_MS = 16
local REPORT_INTERVAL_MS = 2000
local CAMERA_PROPERTIES = {
    "FieldOfView",
    "FirstPersonFieldOfView",
    "bEnableFirstPersonFieldOfView",
    "FirstPersonScale",
    "bEnableFirstPersonScale",
}

local tanStep = 0
local tanBase
local tanWritten
local tanRewrites = 0
local tanHoldHandle
local tanReportHandle

local cameraStep = 0
local cameraOriginal

local function log(message)
    print("[SkySunProbe] v9 FOV: " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

local function context()
    local controller = UEHelpers.GetPlayerController()

    assert(isValid(controller), "no player controller yet; load a save first")

    local collection = StaticFindObject(COLLECTION_PATH)
    local library = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")

    assert(isValid(collection), "MPC_FOV is not loaded")
    assert(isValid(library), "KismetMaterialLibrary is unavailable")

    return controller, collection, library
end

local function playerCamera(controller)
    local pawn = controller:K2_GetPawn()
    local cameraClass = StaticFindObject("/Script/Engine.CameraComponent")

    assert(isValid(pawn), "controller has no pawn")
    assert(isValid(cameraClass), "CameraComponent class is unavailable")

    local camera = pawn:GetComponentByClass(cameraClass)

    assert(isValid(camera), "pawn has no CameraComponent")

    return camera
end

local function readScalar(name)
    local controller, collection, library = context()

    return library:GetScalarParameterValue(controller, collection, FName(name))
end

local function writeScalar(name, value)
    local controller, collection, library = context()

    library:SetScalarParameterValue(controller, collection, FName(name), value)
end

local function dump(label)
    local controller, collection, library = context()
    local camera = playerCamera(controller)

    log("---- " .. label .. " ----")
    collection.ScalarParameters:ForEach(function(_, element)
        local parameter = element:get()
        local value = library:GetScalarParameterValue(controller, collection, parameter.ParameterName)

        log(string.format("  MPC %s live=%.4f default=%.4f",
            parameter.ParameterName:ToString(), value, parameter.DefaultValue))
    end)

    for _, propertyName in ipairs(CAMERA_PROPERTIES) do
        log("  camera." .. propertyName .. "=" .. tostring(camera[propertyName]))
    end

    log(string.format("  manager FOV=%.3f", controller.PlayerCameraManager:GetFOVAngle()))
end

local function stopTanHold()
    if tanHoldHandle then
        CancelDelayedAction(tanHoldHandle)
        CancelDelayedAction(tanReportHandle)
        tanHoldHandle, tanReportHandle = nil, nil
    end

    if tanBase then
        writeScalar(TAN_FOV, tanBase)
        log(string.format("TanFOV restored to %.4f", tanBase))
    end

    tanBase, tanWritten, tanStep = nil, nil, 0
end

-- The game may rewrite TanFOV every frame; re-read before each write so the multiplier tracks
-- the game's own value (aiming, settings) instead of fighting it with a stale base.
local function holdTan()
    local current = readScalar(TAN_FOV)

    if tanWritten == nil or math.abs(current - tanWritten) > 1e-5 then
        tanBase = current

        if tanWritten ~= nil then
            tanRewrites = tanRewrites + 1
        end
    end

    tanWritten = tanBase * TAN_MULTIPLIERS[tanStep]
    writeScalar(TAN_FOV, tanWritten)
end

local function cycleTan()
    if tanStep >= #TAN_MULTIPLIERS then
        stopTanHold()
        log("TanFOV test OFF - compare the hands to the previous step")
        return
    end

    if tanStep == 0 then
        tanBase = readScalar(TAN_FOV)
        tanRewrites = 0
        tanHoldHandle = LoopInGameThreadWithDelay(HOLD_INTERVAL_MS, function()
            local ok, err = pcall(holdTan)

            if not ok then
                log("ERROR holding TanFOV: " .. tostring(err))
                CancelDelayedAction(tanHoldHandle)
            end
        end)
        tanReportHandle = LoopInGameThreadWithDelay(REPORT_INTERVAL_MS, function()
            log(string.format("  TanFOV game rewrites so far: %d (0 = static, a one-time pak edit works)",
                tanRewrites))
        end)
    end

    tanStep = tanStep + 1
    log(string.format("TanFOV x%.2f (base %.4f) - SMALLER/FARTHER, LARGER/CLOSER, or NO CHANGE?",
        TAN_MULTIPLIERS[tanStep], tanBase))
end

local function restoreCamera(camera)
    if cameraOriginal then
        camera:SetFirstPersonFieldOfView(cameraOriginal.fov)
        camera:SetEnableFirstPersonFieldOfView(cameraOriginal.enabled)
        log(string.format("camera first-person FOV restored (%.1f, enabled=%s)",
            cameraOriginal.fov, tostring(cameraOriginal.enabled)))
    end

    cameraOriginal, cameraStep = nil, 0
end

local function cycleCamera()
    local controller = context()
    local camera = playerCamera(controller)

    if cameraStep >= #CAMERA_FOVS then
        restoreCamera(camera)
        log("camera first-person FOV test OFF")
        return
    end

    if cameraStep == 0 then
        cameraOriginal = {
            fov = camera.FirstPersonFieldOfView,
            enabled = camera.bEnableFirstPersonFieldOfView,
        }
    end

    cameraStep = cameraStep + 1
    camera:SetEnableFirstPersonFieldOfView(true)
    camera:SetFirstPersonFieldOfView(CAMERA_FOVS[cameraStep])
    log(string.format("camera first-person FOV %.0f (read back %.1f, enabled=%s) - did the hands change?",
        CAMERA_FOVS[cameraStep], camera.FirstPersonFieldOfView, tostring(camera.bEnableFirstPersonFieldOfView)))
end

local function restoreAll()
    dump("live values")
    stopTanHold()
    restoreCamera(playerCamera(context()))
    log("all probe changes restored")
end

local function bind(key, action, name)
    RegisterKeyBind(key, { ModifierKey.CONTROL, ModifierKey.ALT }, function()
        ExecuteInGameThread(function()
            local ok, err = pcall(action)

            if not ok then
                log("ERROR in " .. name .. ": " .. tostring(err))
            end
        end)
    end)
end

bind(Key.SEVEN, cycleTan, "TanFOV cycle")
bind(Key.EIGHT, cycleCamera, "camera cycle")
bind(Key.NINE, restoreAll, "dump/restore")

log("loaded; in game hold the watch, then press Ctrl+Alt+9 (dump), Ctrl+Alt+7 x4, Ctrl+Alt+8 x3")
