local UEHelpers = require("UEHelpers")

local MIN_RGB_DIFFERENCE = 0.05
local RESTORE_DELAY_MS = 15000
local SWAP_SAMPLE_DELAYS_MS = { 2000, 8000, 14000 }

local activeRun

local function log(message)
    print("[SkyPaletteProbe] " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and object:IsValid()
end

local function objectPath(object)
    if isValid(object) then
        return object:GetFullName():match("^%S+ (%S+)$")
    end
end

local function horizonParameter(preset)
    return preset.WeatherState.SkySphere.HorizonColor
end

local function resolveOriginal(path)
    local original = StaticFindObject(path)

    if not isValid(original) then
        original = LoadAsset(path)
    end

    assert(objectPath(original) == path, "cannot resolve the original horizon curve")
    return original
end

local function describeColor(color)
    return string.format("(%.4f, %.4f, %.4f)", color.R, color.G, color.B)
end

local function after(delayMs, action)
    ExecuteWithDelay(delayMs, function()
        ExecuteInGameThread(action)
    end)
end

local function reportSample(label, controller, original, donor)
    local hour = controller.SolarTime
    log(string.format("%s hour=%.3f live=%s A=%s B=%s", label, hour,
        describeColor(controller.SkySphereHorizonColor),
        describeColor(original:GetLinearColorValue(hour)),
        describeColor(donor:GetLinearColorValue(hour))))
end

local function reportControl(run)
    if not run.controlPresetPath then
        return
    end

    local controlPreset = StaticFindObject(run.controlPresetPath)

    if not isValid(controlPreset) then
        log("control preset unloaded; isolation not measured")
        return
    end

    local curvePath = objectPath(horizonParameter(controlPreset).Curve)

    if curvePath == run.controlCurvePath then
        log("control unchanged: " .. run.controlPresetPath)
    else
        log("WARNING: control reference changed; isolation not established: " .. run.controlPresetPath)
    end
end

local function restore(run)
    local preset = StaticFindObject(run.presetPath)

    if not isValid(preset) then
        activeRun = nil
        log("target preset unloaded; no live reference to restore")
        return
    end

    local parameter = horizonParameter(preset)
    local currentPath = objectPath(parameter.Curve)

    if currentPath == run.donorPath then
        parameter.Curve = resolveOriginal(run.originalPath)
        assert(objectPath(horizonParameter(preset).Curve) == run.originalPath, "restore did not stick")
    elseif currentPath ~= run.originalPath then
        activeRun = nil
        log("target reference changed externally; leaving it alone")
        return
    end

    activeRun = nil
    log("A restored: " .. run.originalPath)

    after(1000, function()
        if activeRun then
            return
        end

        local ok, err = pcall(function()
            local controller = FindFirstOf("WeatherController")
            local original = StaticFindObject(run.originalPath)
            local donor = StaticFindObject(run.donorPath)

            if objectPath(controller) == run.controllerPath and objectPath(controller.SourcePreset) == run.presetPath
                and objectPath(controller.TargetPreset) == run.targetPath and isValid(original) and isValid(donor) then
                reportSample("A after restore", controller, original, donor)
            else
                log("A after restore: rendered sample unavailable (weather or level changed)")
            end
        end)

        if not ok then
            log("ERROR sampling restored sky: " .. tostring(err))
        end
    end)
end

local function stopProbe()
    if not activeRun then
        log("no swap active")
        return
    end

    local ok, err = pcall(restore, activeRun)

    if not ok then
        log("ERROR restoring horizon curve: " .. tostring(err) .. "; retry F7 or quit without saving")
    end
end

local function sampleSwap(run, delayMs)
    if activeRun ~= run then
        return
    end

    local ok, err = pcall(function()
        local controller = FindFirstOf("WeatherController")
        assert(objectPath(controller) == run.controllerPath, "level changed")
        assert(objectPath(controller.SourcePreset) == run.presetPath
            and objectPath(controller.TargetPreset) == run.targetPath, "weather changed")

        local donor = horizonParameter(controller.SourcePreset).Curve
        assert(objectPath(donor) == run.donorPath, "horizon reference was overwritten")

        local original = resolveOriginal(run.originalPath)

        reportSample(string.format("B +%.0fs", delayMs / 1000), controller, original, donor)
        reportControl(run)
    end)

    if not ok then
        log("INCONCLUSIVE: " .. tostring(err))
        stopProbe()
    end
end

local function startProbe()
    local player = UEHelpers.GetPlayerController()
    assert(isValid(player) and isValid(player:K2_GetPawn()), "load a save and stand outdoors first")

    local controller = FindFirstOf("WeatherController")
    local controllerPath = assert(objectPath(controller), "no live WeatherController")
    local preset = controller.SourcePreset
    local presetPath = assert(objectPath(preset), "no active source preset")
    local targetPath = objectPath(controller.TargetPreset)
    assert(not targetPath or targetPath == presetPath, "weather is blending; try again when it settles")

    local original = horizonParameter(preset).Curve
    local donor = preset.WeatherState.SkySphere.ZenithColor.Curve
    local originalPath = assert(objectPath(original), "active preset has no horizon curve")
    local donorPath = assert(objectPath(donor), "active preset has no zenith curve")
    assert(originalPath ~= donorPath, "active preset shares the same horizon and zenith curve")

    local hour = controller.SolarTime
    local base = original:GetLinearColorValue(hour)
    local replacement = donor:GetLinearColorValue(hour)
    local rgbDifference = math.max(math.abs(base.R - replacement.R),
        math.abs(base.G - replacement.G), math.abs(base.B - replacement.B))
    assert(rgbDifference >= MIN_RGB_DIFFERENCE, "curves are too similar right now; try near twilight")

    local run = {
        controllerPath = controllerPath,
        donorPath = donorPath,
        originalPath = originalPath,
        presetPath = presetPath,
        targetPath = targetPath,
    }

    for _, other in ipairs(FindAllOf("WeatherPresetDataAsset") or {}) do
        local otherPath = objectPath(other)

        if otherPath and otherPath ~= presetPath and not otherPath:find("Default__", 1, true) then
            local curvePath = objectPath(horizonParameter(other).Curve)

            if curvePath then
                run.controlCurvePath = curvePath
                run.controlPresetPath = otherPath
                break
            end
        end
    end

    log("target " .. presetPath .. " | control " .. (run.controlPresetPath or "none loaded"))
    log("A " .. originalPath .. " | B " .. donorPath)
    reportSample("A baseline", controller, original, donor)

    activeRun = run
    after(RESTORE_DELAY_MS, function()
        if activeRun == run then
            stopProbe()
        end
    end)

    horizonParameter(preset).Curve = donor
    assert(objectPath(horizonParameter(preset).Curve) == donorPath, "nested curve assignment did not stick")
    log("B active for 15 seconds; compare the horizon without moving the camera")

    for _, delayMs in ipairs(SWAP_SAMPLE_DELAYS_MS) do
        after(delayMs, function()
            sampleSwap(run, delayMs)
        end)
    end
end

RegisterKeyBind(Key.F7, function()
    ExecuteInGameThread(function()
        if activeRun then
            stopProbe()
            return
        end

        local ok, err = pcall(startProbe)

        if not ok then
            log("ERROR starting swap: " .. tostring(err))

            if activeRun then
                stopProbe()
            end
        end
    end)
end)

log("loaded; tap F7 for the 15-second horizon swap, tap again to restore early")
