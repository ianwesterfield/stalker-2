assert(type(LoopInGameThreadWithDelay) == "function", "SoftFog requires UE4SS LoopInGameThreadWithDelay")

local source = debug and debug.getinfo and debug.getinfo(1, "S").source or ""
local modDirectory = source:match("^@(.*)[\\/][Ss]cripts[\\/][^\\/]+$")
assert(modDirectory, "SoftFog cannot locate its settings directory")

local controller
local originalTint
local originalBrightness
local originalDesaturate
local brightnessMaterialAddress
local desaturateMaterialAddress
local brightnessSetting
local desaturateSetting
local reportedBrightness
local reportedDesaturate
local syncHookRegistered = false
local syncCorrectionReported = false
local stopped = false
local overrideActive = false
local captureRefreshPending = false
local reportedCaptureError
local reportedSettingError
local searchTicks = 0
local waitingForMaterial = false

local function log(message)
    print("[SoftFog] " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

local function readSetting(fileName, maximum)
    local path = modDirectory .. "\\" .. fileName
    local file, openError = io.open(path, "r")

    if not file then
        return nil, "cannot open " .. path .. ": " .. tostring(openError)
    end

    local text, readError = file:read("*a")
    local closed, closeError = file:close()

    if not text then
        return nil, "cannot read " .. path .. ": " .. tostring(readError)
    end

    if not closed then
        return nil, "cannot close " .. path .. ": " .. tostring(closeError)
    end

    text = text:match("^%s*(.-)%s*$")

    if text == "original" then
        return { original = true }
    end

    local value = tonumber(text)
    maximum = maximum or 1

    if not value or value ~= value or value < 0 or value > maximum then
        return nil, string.format("%s must contain 'original' or a number from 0 to %g", fileName, maximum)
    end

    return { value = value }
end

local function findController()
    for _, candidate in ipairs(FindAllOf("BP_FogOfWar_Controller_C") or {}) do
        if isValid(candidate) and not candidate:GetFullName():find("Default__", 1, true) then
            log("found fog controller: " .. candidate:GetFullName())
            return candidate
        end
    end
end

local function refreshCapture()
    local ok, refreshed = pcall(function()
        local scene = FindFirstOf("BP_WorldMapScene_C")

        if not isValid(scene) then
            scene = FindFirstOf("WorldMapScene")
        end

        if not isValid(scene) then
            return false
        end

        local capture = scene.SceneCaptureComponent

        if not isValid(capture) then
            return false
        end

        if not capture.bCaptureEveryFrame then
            capture:CaptureScene()
        end

        return true
    end)

    if not ok then
        local message = tostring(refreshed)

        if message ~= reportedCaptureError then
            reportedCaptureError = message
            log("map capture refresh failed: " .. message)
        end
    elseif refreshed then
        reportedCaptureError = nil
    end

    return ok and refreshed == true
end

local function applyTint(material, tint)
    local previousSolid = controller.bSolidFog
    local previousTint = controller.SoftFogTint

    controller.bSolidFog = false
    controller.SoftFogTint = tint

    local ok, errorMessage = pcall(function()
        controller:ApplyMaterialParams()
        local actualTint = material:K2_GetScalarParameterValue(FName("FogTint"))
        assert(type(actualTint) == "number" and math.abs(actualTint - tint) < 0.0001,
            "FogTint readback did not match: " .. tostring(actualTint))
    end)

    if not ok then
        controller.bSolidFog = previousSolid
        controller.SoftFogTint = previousTint
        local rollbackOk, rollbackError = pcall(function()
            controller:ApplyMaterialParams()
        end)

        if not rollbackOk then
            error("fog application failed: " .. tostring(errorMessage)
                .. "; material rollback also failed: " .. tostring(rollbackError))
        end

        error("fog application failed; previous settings restored: " .. tostring(errorMessage))
    end

    captureRefreshPending = not refreshCapture()

    if captureRefreshPending then
        log("waiting for the world-map scene before refreshing the fog")
    else
        log("fog map capture refreshed")
    end
end

local function applyScalar(material, parameter, value)
    local parameterName = FName(parameter)
    local previousValue = material:K2_GetScalarParameterValue(parameterName)

    local ok, errorMessage = pcall(function()
        material:SetScalarParameterValue(parameterName, value)
        local actualValue = material:K2_GetScalarParameterValue(parameterName)
        assert(type(actualValue) == "number" and math.abs(actualValue - value) < 0.0001,
            parameter .. " readback did not match: " .. tostring(actualValue))
    end)

    if not ok then
        local rollbackOk, rollbackError = pcall(function()
            material:SetScalarParameterValue(parameterName, previousValue)
        end)

        if not rollbackOk then
            error(parameter .. " update failed: " .. tostring(errorMessage)
                .. "; rollback also failed: " .. tostring(rollbackError))
        end

        error(parameter .. " update failed; previous value restored: " .. tostring(errorMessage))
    end

    captureRefreshPending = true
end

local function updateBrightness(material)
    local materialAddress = material:GetAddress()

    if materialAddress ~= brightnessMaterialAddress then
        brightnessMaterialAddress = materialAddress
        originalBrightness = material:K2_GetScalarParameterValue(FName("FogBrightness"))
        assert(type(originalBrightness) == "number", "fog material FogBrightness is not numeric")
        reportedBrightness = nil
        log(string.format("original FogBrightness: %.3f", originalBrightness))
    end

    local targetBrightness = brightnessSetting.original and originalBrightness or brightnessSetting.value
    local actualBrightness = material:K2_GetScalarParameterValue(FName("FogBrightness"))
    assert(type(actualBrightness) == "number", "fog material FogBrightness is not numeric")

    if math.abs(actualBrightness - targetBrightness) < 0.0001 then
        return false
    end

    applyScalar(material, "FogBrightness", targetBrightness)

    if reportedBrightness ~= targetBrightness then
        reportedBrightness = targetBrightness
        log(string.format("FogBrightness applied: %.3f (original %.3f)", targetBrightness, originalBrightness))
    end

    return true
end

local function updateDesaturate(material)
    local materialAddress = material:GetAddress()

    if materialAddress ~= desaturateMaterialAddress then
        desaturateMaterialAddress = materialAddress
        originalDesaturate = material:K2_GetScalarParameterValue(FName("FogDesaturate"))
        assert(type(originalDesaturate) == "number", "fog material FogDesaturate is not numeric")
        reportedDesaturate = nil
        log(string.format("original FogDesaturate: %.3f", originalDesaturate))
    end

    local targetDesaturate = desaturateSetting.original and originalDesaturate or desaturateSetting.value
    local actualDesaturate = material:K2_GetScalarParameterValue(FName("FogDesaturate"))
    assert(type(actualDesaturate) == "number", "fog material FogDesaturate is not numeric")

    if math.abs(actualDesaturate - targetDesaturate) < 0.0001 then
        return false
    end

    applyScalar(material, "FogDesaturate", targetDesaturate)

    if reportedDesaturate ~= targetDesaturate then
        reportedDesaturate = targetDesaturate
        log(string.format("FogDesaturate applied: %.3f (original %.3f)", targetDesaturate, originalDesaturate))
    end

    return true
end

local function registerSyncHook()
    if syncHookRegistered then
        return
    end

    local functionPath = "/Script/Engine.MaterialInstanceDynamic:K2_CopyMaterialInstanceParameters"

    RegisterHook(functionPath, function() end, function(context)
        if stopped or not brightnessSetting or not desaturateSetting then
            return
        end

        local ok, errorMessage = pcall(function()
            local copiedMaterial = context:get()

            if not isValid(controller) or not controller.bFogEnabled or not isValid(copiedMaterial) then
                return
            end

            local overlayMaterial = controller.OverlayMID

            if not isValid(overlayMaterial)
                or copiedMaterial:GetAddress() ~= overlayMaterial:GetAddress() then
                return
            end

            local brightnessChanged = updateBrightness(copiedMaterial)
            local desaturateChanged = updateDesaturate(copiedMaterial)

            if (brightnessChanged or desaturateChanged) and not syncCorrectionReported then
                syncCorrectionReported = true
                log("material-copy fog correction active")
            end
        end)

        if not ok then
            stopped = true
            log("ERROR: " .. tostring(errorMessage) .. "; stopping SoftFog")
        end
    end)

    syncHookRegistered = true
    log("material-copy post-hook registered")
end

local function tick()
    if not isValid(controller) then
        controller = nil
        originalTint = nil
        originalBrightness = nil
        originalDesaturate = nil
        brightnessMaterialAddress = nil
        desaturateMaterialAddress = nil
        brightnessSetting = nil
        desaturateSetting = nil
        reportedBrightness = nil
        reportedDesaturate = nil
        overrideActive = false
        captureRefreshPending = false
        waitingForMaterial = false

        if searchTicks > 0 then
            searchTicks = searchTicks - 1
            return
        end

        searchTicks = 4
        controller = findController()

        if controller then
            assert(type(controller.bFogEnabled) == "boolean", "fog controller has no boolean bFogEnabled")
            assert(type(controller.bSolidFog) == "boolean", "fog controller has no boolean bSolidFog")
            assert(type(controller.SoftFogTint) == "number", "fog controller has no numeric SoftFogTint")
            log(string.format("controller status: fog enabled=%s, solid fog=%s, soft tint=%s",
                tostring(controller.bFogEnabled), tostring(controller.bSolidFog), tostring(controller.SoftFogTint)))
        end
    end

    if not controller or not controller.bFogEnabled then
        return
    end

    registerSyncHook()
    local material = controller.OverlayMID

    if not isValid(material) then
        if not waitingForMaterial then
            log("waiting for the fog overlay material")
            waitingForMaterial = true
        end

        return
    end

    waitingForMaterial = false

    if captureRefreshPending and refreshCapture() then
        captureRefreshPending = false
        log("fog map capture refreshed")
    end

    local tintSetting, settingError = readSetting("fog-tint.txt")

    if not tintSetting then
        if settingError ~= reportedSettingError then
            log("settings ERROR: " .. settingError .. "; retaining current fog settings")
            reportedSettingError = settingError
        end

        return
    end

    local newBrightnessSetting
    newBrightnessSetting, settingError = readSetting("fog-brightness.txt")

    if not newBrightnessSetting then
        if settingError ~= reportedSettingError then
            log("settings ERROR: " .. settingError .. "; retaining current fog settings")
            reportedSettingError = settingError
        end

        return
    end

    local newDesaturateSetting
    newDesaturateSetting, settingError = readSetting("fog-desaturate.txt")

    if not newDesaturateSetting then
        if settingError ~= reportedSettingError then
            log("settings ERROR: " .. settingError .. "; retaining current fog settings")
            reportedSettingError = settingError
        end

        return
    end

    brightnessSetting = newBrightnessSetting
    desaturateSetting = newDesaturateSetting

    if reportedSettingError then
        log("settings are readable again")
        reportedSettingError = nil
    end

    local currentTint = controller.SoftFogTint
    assert(type(currentTint) == "number", "fog controller SoftFogTint is no longer numeric")

    if not overrideActive then
        originalTint = currentTint
    end

    local targetTint = tintSetting.original and originalTint or tintSetting.value
    local actualTint = material:K2_GetScalarParameterValue(FName("FogTint"))
    assert(type(actualTint) == "number", "fog material FogTint is not numeric")

    local needsApply = controller.bSolidFog
        or math.abs(currentTint - targetTint) >= 0.0001
        or ((not tintSetting.original or overrideActive) and math.abs(actualTint - targetTint) >= 0.0001)

    if needsApply then
        applyTint(material, targetTint)
        log(string.format("soft fog mode applied; tint %.3f (original %.3f)", targetTint, originalTint))
    end

    overrideActive = not tintSetting.original

    updateBrightness(material)
    updateDesaturate(material)

    if captureRefreshPending and refreshCapture() then
        captureRefreshPending = false
        log("fog map capture refreshed")
    end
end

log("waiting for PointOfNoReturn fog controller; settings directory: " .. modDirectory)

LoopInGameThreadWithDelay(1000, function()
    if stopped then
        return true
    end

    local ok, errorMessage = pcall(tick)

    if not ok then
        stopped = true
        log("ERROR: " .. tostring(errorMessage) .. "; stopping SoftFog")
        return true
    end

    return false
end)
