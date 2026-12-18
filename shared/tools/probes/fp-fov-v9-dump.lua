-- Dev-only UE4SS probe. No clock commands, console commands, or property writes.
local UEHelpers = require("UEHelpers")

local COLLECTION_PATH = "/Game/_Stalker_2/Materials/MPC/MPC_FOV.MPC_FOV"
local CAMERA_PROPERTIES = {
    "FieldOfView",
    "FirstPersonFieldOfView",
    "FirstPersonScale",
    "bEnableFirstPersonFieldOfView",
    "bEnableFirstPersonScale",
}
local MAX_SAMPLES = 12
local MAX_WAIT_TICKS = 60

local sampleCount = 0
local timerHandle
local waitTicks = 0

local function log(message)
    print("[SkySunProbe] v9 FOV: " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

local function stop(message)
    log(message)
    CancelDelayedAction(timerHandle)
end

local function dumpBlendProperties(cameraManager)
    local blend = cameraManager.FOVBlendComponent

    if not isValid(blend) then
        log("no FOVBlendComponent on the current camera manager")
        return
    end

    log("blend=" .. blend:GetFullName())
    blend:GetClass():ForEachProperty(function(property)
        log("  reflected blend property: " .. property:GetFName():ToString())
    end)
end

local function dumpCollection(controller)
    local collection = StaticFindObject(COLLECTION_PATH)
    local library = StaticFindObject("/Script/Engine.Default__KismetMaterialLibrary")

    assert(isValid(collection), "MPC_FOV is not loaded")
    assert(isValid(library), "KismetMaterialLibrary is unavailable")

    collection.ScalarParameters:ForEach(function(_, element)
        local parameter = element:get()
        local value = library:GetScalarParameterValue(controller, collection, parameter.ParameterName)

        log(string.format("  MPC %s: live=%.6f default=%.6f",
            parameter.ParameterName:ToString(), value, parameter.DefaultValue))
    end)
end

local function sample(controller, pawn)
    local cameraClass = StaticFindObject("/Script/Engine.CameraComponent")

    assert(isValid(cameraClass), "CameraComponent class is unavailable")

    local camera = pawn:GetComponentByClass(cameraClass)
    local cameraManager = controller.PlayerCameraManager

    assert(isValid(camera), "current pawn has no CameraComponent")
    assert(isValid(cameraManager), "current controller has no PlayerCameraManager")

    sampleCount = sampleCount + 1
    log(string.format("sample %d/%d; pawn=%s", sampleCount, MAX_SAMPLES, pawn:GetFullName()))
    log("camera=" .. camera:GetFullName())

    for _, propertyName in ipairs(CAMERA_PROPERTIES) do
        log("  " .. propertyName .. "=" .. tostring(camera[propertyName]))
    end

    log(string.format("  manager FOV=%.6f", cameraManager:GetFOVAngle()))

    if sampleCount == 1 then
        dumpBlendProperties(cameraManager)
    end

    dumpCollection(controller)
end

local function tick()
    local controller = UEHelpers.GetPlayerController()

    if not isValid(controller) then
        waitTicks = waitTicks + 1
    else
        local pawn = controller:K2_GetPawn()

        if isValid(pawn) then
            sample(controller, pawn)
        else
            waitTicks = waitTicks + 1
        end
    end

    if sampleCount >= MAX_SAMPLES then
        stop("complete; no game settings were changed")
    elseif waitTicks >= MAX_WAIT_TICKS then
        stop("timed out waiting for a possessed pawn; restart to retry")
    end
end

timerHandle = LoopInGameThreadWithDelay(5000, function()
    local ok, errorMessage = pcall(tick)

    if not ok then
        stop("ERROR: " .. tostring(errorMessage) .. "; stopping")
    end
end)

log("loaded (read-only); after loading a save, hold the watch, then a weapon and aim during the next minute")
