local root = arg[1] or "Gaming/stalker-2"
local modFolders = {
    SoftFog = "soft-fog",
    ZoneAtlas = "zoneatlas",
    ZoneCodex = "zonecodex",
    ZoneXM = "zonexm",
}
local nativeOpen = io.open

local function loadMod(name, exports, configure)
    local state = { timers = {}, delayed = {}, queue = {}, logs = {}, reads = 0, violations = 0 }
    state.bindings = {}
    local scriptDirectory = root .. "/mods/" .. modFolders[name] .. "/ue4ss/" .. name .. "/Scripts"
    local moduleCache = {}

    local function objectRead()
        state.reads = state.reads + 1
        if not state.onGameThread then state.violations = state.violations + 1 end
    end
    local function forbidden()
        error("Async scheduling is forbidden in these mods")
    end

    local function loadModule(moduleName)
        if moduleName == "UEHelpers" then
            return {
                GetPlayerController = function()
                    objectRead()
                    return state.controller
                end,
            }
        end
        if moduleCache[moduleName] then return moduleCache[moduleName] end

        local modulePath = scriptDirectory .. "/" .. moduleName .. ".lua"
        local moduleFile = assert(nativeOpen(modulePath, "rb"))
        local moduleSource = moduleFile:read("*a")
        moduleFile:close()
        moduleCache[moduleName] = assert(load(moduleSource, "@" .. modulePath, "t", state.env))()
        return moduleCache[moduleName]
    end

    state.env = setmetatable({
        print = function(message) state.logs[#state.logs + 1] = message end,
        require = loadModule,
        RegisterHook = function() end,
        RegisterKeyBind = function(key, callbackOrModifiers, modifierCallback)
            local callback = modifierCallback or callbackOrModifiers
            if key then state.bindings[modifierCallback and (callbackOrModifiers[1] .. "+" .. key) or key] = callback end
            if key == "LEFT_MOUSE_BUTTON" then state.click = callback end
        end,
        Key = {
            DOWN_ARROW = "DOWN_ARROW",
            E = "E",
            F6 = "F6",
            F7 = "F7",
            LEFT_ARROW = "LEFT_ARROW",
            LEFT_MOUSE_BUTTON = "LEFT_MOUSE_BUTTON",
            OEM_FOUR = "OEM_FOUR",
            OEM_SIX = "OEM_SIX",
            PAGE_DOWN = "PAGE_DOWN",
            PAGE_UP = "PAGE_UP",
            RIGHT_ARROW = "RIGHT_ARROW",
            UP_ARROW = "UP_ARROW",
        },
        ModifierKey = { CONTROL = "CONTROL", SHIFT = "SHIFT" },
        LoopAsync = forbidden,
        ExecuteWithDelay = forbidden,
        ExecuteAsync = forbidden,
        LoopInGameThreadWithDelay = function(delay, callback)
            state.timers[#state.timers + 1] = { delay = delay, callback = callback }
            return #state.timers
        end,
        CancelDelayedAction = function(handle)
            assert(state.timers[handle], "Unknown timer handle")
            state.timers[handle].cancelled = true
            return true
        end,
        ExecuteInGameThreadWithDelay = function(delay, callback)
            state.delayed[#state.delayed + 1] = callback
            return #state.delayed
        end,
        ExecuteInGameThread = function(callback) state.queue[#state.queue + 1] = callback end,
        FindAllOf = function()
            objectRead()
            return {}
        end,
        FindFirstOf = function()
            objectRead()
            return nil
        end,
        StaticFindObject = function()
            objectRead()
            return nil
        end,
        io = {
            open = function(_, mode)
                if mode == "rb" then return nil, "not found", 2 end
                if name == "ZoneAtlas" and mode == "r" then return nil, "not found", 2 end
                error("Unexpected flag write")
            end,
        },
    }, { __index = _G })

    if configure then configure(state) end

    local path = scriptDirectory .. "/main.lua"
    local file = assert(nativeOpen(path, "rb"))
    local source = file:read("*a")
    file:close()
    state.exports = assert(load(source .. "\n" .. (exports or ""), "@" .. path, "t", state.env))()
    function state:run(callback)
        self.onGameThread = true
        local ok, result = pcall(callback)
        self.onGameThread = false
        assert(ok, result)
        return result
    end
    function state:drain(field)
        local ready = self[field]
        self[field] = {}
        for _, callback in ipairs(ready) do
            self:run(callback)
        end
    end
    function state:check()
        assert(self.violations == 0, "UObject read outside game thread")
        for _, message in ipairs(self.logs) do
            assert(not message:find("ERR"), message)
        end
    end
    return state
end

do
    local function makeFogController(state, tint, brightness, desaturate)
        state.nextAddress = (state.nextAddress or 100) + 2
        local controllerAddress = state.nextAddress
        local materialAddress = controllerAddress + 1
        local material = {
            tint = tint,
            brightness = brightness or 0.35,
            desaturate = desaturate or 0.8,
            valid = true,
            GetAddress = function() return materialAddress end,
            IsValid = function(self) return self.valid end,
            K2_GetScalarParameterValue = function(self, parameter)
                assert(state.onGameThread)

                if parameter == "FogTint" then return self.tint end
                if parameter == "FogBrightness" then return self.brightness end
                if parameter == "FogDesaturate" then return self.desaturate end

                error("Unexpected material scalar " .. tostring(parameter))
            end,
            SetScalarParameterValue = function(self, parameter, value)
                assert(state.onGameThread)

                if parameter == "FogBrightness" then self.brightness = value end
                if parameter == "FogDesaturate" then self.desaturate = value end
            end,
        }

        return {
            bFogEnabled = true,
            bSolidFog = true,
            OverlayMID = material,
            SoftFogTint = tint,
            valid = true,
            GetAddress = function() return controllerAddress end,
            IsValid = function(self) return self.valid end,
            GetFullName = function() return "BP_FogOfWar_Controller_C /Game/Test.Fog" end,
            ApplyMaterialParams = function(self)
                assert(state.onGameThread, "fog mutation outside game thread")
                self.OverlayMID.tint = self.bSolidFog and 1 or self.SoftFogTint
                state.applied = (state.applied or 0) + 1
            end,
        }
    end

    local function softFogFixture(configure)
        return loadMod("SoftFog", "", function(state)
            state.fog = makeFogController(state, 0.3)
            state.tintSetting = "0.15\n"
            state.brightnessSetting = "0.8\n"
            state.desaturateSetting = "0.4\n"
            state.hooks = {}
            state.env.RegisterHook = function(path, preCallback, postCallback)
                assert(state.onGameThread, "fog hook registration outside game thread")
                state.hooks[#state.hooks + 1] = { path = path, callback = postCallback, preCallback = preCallback }
                return 1, 2
            end
            state.env.FName = function(name) return name end
            state.env.io.open = function(path, mode)
                assert((path:find("fog-tint.txt", 1, true)
                    or path:find("fog-brightness.txt", 1, true)
                    or path:find("fog-desaturate.txt", 1, true)) and mode == "r")

                if state.openError then return nil, state.openError end

                local setting

                if path:find("fog-tint.txt", 1, true) then
                    setting = state.tintSetting
                elseif path:find("fog-brightness.txt", 1, true) then
                    setting = state.brightnessSetting
                else
                    setting = state.desaturateSetting
                end

                return {
                    read = function() return setting end,
                    close = function() return true end,
                }
            end
            state.env.FindAllOf = function(className)
                assert(state.onGameThread, "fog discovery outside game thread")
                assert(className == "BP_FogOfWar_Controller_C")
                return state.candidates or { state.fog }
            end

            if configure then configure(state) end
        end)
    end

    local softFog = softFogFixture()
    local fogPoll = softFog.timers[1].callback
    assert(softFog:run(fogPoll) == false)
    assert(softFog.fog.bSolidFog == false and softFog.applied == 1)
    assert(softFog.fog.SoftFogTint == 0.15 and softFog.fog.OverlayMID.tint == 0.15)
    assert(softFog.fog.OverlayMID.brightness == 0.8)
    assert(softFog.fog.OverlayMID.desaturate == 0.4)

    local capture = { bCaptureEveryFrame = false }
    capture.IsValid = function() return true end
    capture.CaptureScene = function(self) self.captureCount = (self.captureCount or 0) + 1 end
    local scene = { SceneCaptureComponent = capture }
    scene.IsValid = function() return true end
    softFog.env.FindFirstOf = function(className)
        assert(softFog.onGameThread and className == "BP_WorldMapScene_C")
        return scene
    end
    softFog:run(fogPoll)
    assert(capture.captureCount == 1, "pending fog updates must refresh the capture when its scene appears")
    assert(softFog.applied == 1, "unchanged settings should not reapply material")
    softFog.fog.bSolidFog = true
    softFog.fog.OverlayMID.tint = 1
    softFog:run(fogPoll)
    assert(softFog.applied == 2 and softFog.fog.OverlayMID.tint == 0.15)
    softFog:check()
    print("PASS: SoftFog refreshes deferred captures and reapplies tint after solid-mode resets")

    local originalMaterial = softFog.fog.OverlayMID
    softFog.fog.OverlayMID = {
        GetAddress = function() return originalMaterial:GetAddress() end,
        IsValid = function() return originalMaterial:IsValid() end,
        K2_GetScalarParameterValue = function(_, parameter)
            return originalMaterial:K2_GetScalarParameterValue(parameter)
        end,
        SetScalarParameterValue = function(_, parameter, value)
            originalMaterial:SetScalarParameterValue(parameter, value)
        end,
    }
    softFog:run(fogPoll)
    softFog.brightnessSetting = "original"
    softFog:run(fogPoll)
    assert(originalMaterial.brightness == 0.35, "new Lua wrappers must not replace the native material baseline")
    softFog.fog.OverlayMID = originalMaterial
    softFog.brightnessSetting = "0.8"
    softFog:run(fogPoll)

    local syncHook = softFog.hooks[1]
    assert(syncHook.path:find(":K2_CopyMaterialInstanceParameters", 1, true))
    local syncContext = { get = function() return originalMaterial end }

    for _ = 1, 3 do
        softFog:run(function() syncHook.preCallback(syncContext) end)
        originalMaterial.brightness = 0.35
        originalMaterial.desaturate = 0.8
        softFog:run(function() syncHook.callback(syncContext) end)
        assert(originalMaterial.brightness == 0.8, "map synchronization must be corrected without waiting for a poll")
        assert(originalMaterial.desaturate == 0.4, "map synchronization must restore reduced desaturation")
    end

    local otherController = makeFogController(softFog, 0.3)
    softFog:run(function()
        syncHook.callback({ get = function() return otherController.OverlayMID end })
    end)
    assert(otherController.OverlayMID.brightness == 0.35, "sync hooks must ignore other controller instances")
    softFog.fog.bFogEnabled = false
    originalMaterial.brightness = 0.35
    softFog:run(function() syncHook.callback(syncContext) end)
    assert(originalMaterial.brightness == 0.35, "sync hooks must leave disabled fog unchanged")
    softFog.fog.bFogEnabled = true

    assert(#softFog.hooks == 1, "polling must not register duplicate sync hooks")
    softFog.brightnessSetting = "original"
    softFog:run(fogPoll)
    originalMaterial.brightness = 0.9
    softFog:run(function() syncHook.callback(syncContext) end)
    assert(originalMaterial.brightness == 0.35)
    softFog:check()
    print("PASS: SoftFog preserves native material identity and corrects map-sync resets before the next poll")

    softFog.desaturateSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.desaturate == 0.8)
    softFog.desaturateSetting = "0.4"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.desaturate == 0.4)
    softFog.brightnessSetting = "0.95"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.brightness == 0.95)
    softFog.brightnessSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.brightness == 0.35)
    softFog.tintSetting = "0.05"
    softFog:run(fogPoll)
    assert(softFog.fog.SoftFogTint == 0.05 and softFog.fog.OverlayMID.tint == 0.05)
    softFog.tintSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.SoftFogTint == 0.3 and softFog.fog.OverlayMID.tint == 0.3)
    softFog:check()
    print("PASS: SoftFog reloads live material settings and restores original values")

    local alreadySoftFog = softFogFixture(function(state)
        state.fog.bSolidFog = false
        state.tintSetting = "original"
    end)
    alreadySoftFog:run(alreadySoftFog.timers[1].callback)
    assert(alreadySoftFog.applied == nil and alreadySoftFog.fog.SoftFogTint == 0.3)
    alreadySoftFog:check()

    local disabledFog = softFogFixture(function(state) state.fog.bFogEnabled = false end)
    disabledFog:run(disabledFog.timers[1].callback)
    assert(disabledFog.fog.bSolidFog == true and disabledFog.applied == nil)
    assert(disabledFog.fog.bFogEnabled == false and disabledFog.fog.SoftFogTint == 0.3)
    disabledFog:check()

    local defaultFog = softFogFixture(function(state)
        state.fog.GetFullName = function() return "BP_FogOfWar_Controller_C /Game/Test.Default__Fog" end
    end)
    defaultFog:run(defaultFog.timers[1].callback)
    assert(defaultFog.fog.bSolidFog == true and defaultFog.applied == nil)
    defaultFog:check()
    print("PASS: SoftFog leaves disabled fog, original settings, and default objects unchanged")

    local pendingFog = softFogFixture(function(state) state.fog.OverlayMID.valid = false end)
    pendingFog:run(pendingFog.timers[1].callback)
    assert(pendingFog.applied == nil and pendingFog.fog.SoftFogTint == 0.3)
    pendingFog.fog.OverlayMID.valid = true
    pendingFog:run(pendingFog.timers[1].callback)
    assert(pendingFog.fog.OverlayMID.tint == 0.15)
    pendingFog:check()

    local invalidFog = softFogFixture(function(state) state.desaturateSetting = "1.5" end)
    invalidFog:run(invalidFog.timers[1].callback)
    assert(invalidFog.applied == nil and invalidFog.fog.SoftFogTint == 0.3)
    assert(invalidFog.logs[#invalidFog.logs]:find("must contain", 1, true))
    local loggedCount = #invalidFog.logs
    invalidFog:run(invalidFog.timers[1].callback)
    assert(#invalidFog.logs == loggedCount, "invalid settings should not spam the log")
    invalidFog.desaturateSetting = "0.2"
    invalidFog:run(invalidFog.timers[1].callback)
    assert(invalidFog.fog.OverlayMID.desaturate == 0.2)
    print("PASS: SoftFog waits for the overlay and reports invalid settings without losing recovery")

    local previousFog = softFog.fog
    previousFog.valid = false
    softFog.fog = makeFogController(softFog, 0.6, 0.42, 0.9)
    softFog.tintSetting = "0.15"

    for _ = 1, 5 do softFog:run(fogPoll) end

    assert(softFog.fog.OverlayMID.tint == 0.15)
    assert(softFog.fog.OverlayMID.brightness == 0.42)
    assert(softFog.fog.OverlayMID.desaturate == 0.4)
    softFog.desaturateSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.desaturate == 0.9, "replacement material must keep its own desaturation baseline")
    softFog.desaturateSetting = "0.4"
    softFog:run(fogPoll)
    softFog.brightnessSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.brightness == 0.42, "replacement material must keep its own baseline")
    softFog.tintSetting = "original"
    softFog:run(fogPoll)
    assert(softFog.fog.OverlayMID.tint == 0.6, "replacement controller must keep its own baseline")
    softFog:check()
    print("PASS: SoftFog reacquires replacement controllers and restores their own baseline")

    local failedFog = softFogFixture(function(state)
        local apply = state.fog.ApplyMaterialParams
        local first = true
        state.fog.ApplyMaterialParams = function(self)
            if first then first = false; error("test material failure") end
            apply(self)
        end
    end)
    assert(failedFog:run(failedFog.timers[1].callback) == true)
    assert(failedFog.fog.bSolidFog == true and failedFog.fog.SoftFogTint == 0.3)
    assert(failedFog.fog.OverlayMID.tint == 1)
    assert(failedFog.logs[#failedFog.logs]:find("test material failure", 1, true))
    print("PASS: SoftFog rolls back and reports a material-call failure")

    local mismatchFog = softFogFixture(function(state)
        state.fog.ApplyMaterialParams = function() end
    end)
    assert(mismatchFog:run(mismatchFog.timers[1].callback) == true)
    assert(mismatchFog.fog.bSolidFog == true and mismatchFog.fog.SoftFogTint == 0.3)
    assert(mismatchFog.logs[#mismatchFog.logs]:find("readback did not match", 1, true))
    print("PASS: SoftFog rejects a material parameter that did not actually change")

    local failedBrightness = softFogFixture(function(state)
        local setBrightness = state.fog.OverlayMID.SetScalarParameterValue
        local first = true
        state.fog.OverlayMID.SetScalarParameterValue = function(self, parameter, value)
            if first then first = false; error("test brightness failure") end
            setBrightness(self, parameter, value)
        end
    end)
    assert(failedBrightness:run(failedBrightness.timers[1].callback) == true)
    assert(failedBrightness.fog.OverlayMID.brightness == 0.35)
    assert(failedBrightness.logs[#failedBrightness.logs]:find("test brightness failure", 1, true))
    print("PASS: SoftFog restores FogBrightness after a failed material update")

    local failedSync = softFogFixture()
    failedSync:run(failedSync.timers[1].callback)
    failedSync.fog.OverlayMID.brightness = 0.35
    local nativeSetter = failedSync.fog.OverlayMID.SetScalarParameterValue
    local failNextWrite = true
    failedSync.fog.OverlayMID.SetScalarParameterValue = function(self, parameter, value)
        if failNextWrite then
            failNextWrite = false
            error("test sync failure")
        end

        nativeSetter(self, parameter, value)
    end
    local failedContext = { get = function() return failedSync.fog.OverlayMID end }
    failedSync:run(function() failedSync.hooks[1].callback(failedContext) end)
    assert(failedSync.fog.OverlayMID.brightness == 0.35)
    assert(failedSync.logs[#failedSync.logs]:find("test sync failure", 1, true))
    failedSync:run(function() failedSync.hooks[1].callback(failedContext) end)
    assert(failedSync.fog.OverlayMID.brightness == 0.35, "failed sync hooks must stop making changes")
    assert(failedSync:run(failedSync.timers[1].callback) == true)
    print("PASS: SoftFog rolls back failed sync corrections and stops both hook and poll updates")
end

local zoneAtlas = loadMod("ZoneAtlas", "")
assert(#zoneAtlas.timers == 1)
assert(zoneAtlas:run(zoneAtlas.timers[1].callback) == false)
zoneAtlas:check()
print("PASS: ZoneAtlas loads mod-local modules and polls safely")

local originalLoadfile = zoneAtlas.env.loadfile
zoneAtlas.env.loadfile = function(path)
    if path:find("config.lua", 1, true) then
        return function() return { Key = 42, ToastSeconds = "invalid" } end
    end
    if path:find("atlas_manifest.lua", 1, true) then
        return function()
            return {
                { name = "Test map", texture = "/Game/Test.Test" },
                { name = false, texture = "/Game/Invalid.Invalid" },
            }
        end
    end
    return originalLoadfile(path)
end
local testCatalog = zoneAtlas.env.require("catalog").load("test/ZoneAtlas")
zoneAtlas.env.loadfile = originalLoadfile
assert(testCatalog.config.Key == "F6" and testCatalog.config.ToastSeconds == 2.5)
assert(#testCatalog.entries == 2 and testCatalog.ownedPaths["/Game/Test.Test"])
local invalidKeyLogged = false
local invalidManifestLogged = false
for _, message in ipairs(zoneAtlas.logs) do
    invalidKeyLogged = invalidKeyLogged or message:find("invalid config value for Key", 1, true) ~= nil
    invalidManifestLogged = invalidManifestLogged or message:find("invalid atlas manifest entry", 1, true) ~= nil
end
assert(invalidKeyLogged and invalidManifestLogged)
print("PASS: ZoneAtlas validates config types and skips malformed manifest entries")

local function atlasFixture(config, configure)
    return loadMod("ZoneAtlas", "", function(state)
        local function object(path)
            return {
                IsValid = function(self)
                    if not state.onGameThread then state.violations = state.violations + 1 end
                    assert(state.onGameThread, "ZoneAtlas UObject access outside game thread")
                    return not self.destroyed
                end,
                GetFullName = function() return "Object " .. path end,
            }
        end

        state.assets = {}
        for _, name in ipairs({ "Default", "Satellite", "Topographic", "Mismatch" }) do
            local path = "/Game/" .. name .. "." .. name
            state.assets[path] = object(path)
            state.assets[path].VirtualTextureStreaming = name == "Mismatch"
        end

        local material = object("MapMaterial")
        material.GetClass = function()
            return { GetFName = function()
                return { ToString = function() return "MaterialInstanceDynamic" end }
            end }
        end
        material.texture = state.assets["/Game/Default.Default"]
        material.K2_GetTextureParameterValue = function(self) return self.texture end
        material.SetTextureParameterValue = function(self, _, texture)
            self.texture = texture
            state.swaps = state.swaps + 1
        end
        state.material, state.swaps, state.time = material, 0, 0
        state.scene = object("WorldMapScene")
        state.scene.Map = object("MapMesh")
        state.scene.Map.GetMaterial = function() return material end
        state.scene.SceneCaptureComponent = { bCaptureEveryFrame = true }
        state.settings = {}
        state.manager = object("MCMManager")
        state.manager.AllSettings = { ForEach = function(_, callback)
            for name, enabled in pairs(state.settings) do
                callback(1, { get = function()
                    return {
                        ModID_19_16F2EB904B3610C78A68FE94C1064C9B = {
                            ToString = function() return "ZoneAtlas" end,
                        },
                        SettingID_20_5CDB958A4AF1113D73FA76BF15153E78 = {
                            ToString = function() return name end,
                        },
                        BoolValue_18_561E7B474E51CDC6C657A89251AA5995 = enabled,
                    }
                end })
            end
        end }
        state.manager.GetClass = function() return object("MCMManagerClass") end
        state.manager.AddUniqueModID = function() end
        state.manager.RegisterModSetting = function(_, _, name)
            state.settings[name] = true
        end
        state.manager.RegisterDefaultModSetting = function() end
        state.env.FindFirstOf = function() return state.scene end
        state.env.FindAllOf = function(class)
            return class == "BP_MCM_Manager_C" and { state.manager } or {}
        end
        state.env.StaticFindObject = function(path)
            if path == "/ModConfigurationMenu/BP_MCM_Manager.BP_MCM_Manager_C" then
                return state.manager
            end
            return state.assets[path]
        end
        state.env.os = { clock = function() return state.time end }
        state.env.FName = function(name) return name end
        state.env.loadfile = function(path)
            return function()
                if path:find("config.lua", 1, true) then
                    return config or { ShowHint = false, ToastSeconds = 0, UseMCM = false }
                end
                return {
                    { name = "Satellite", texture = "/Game/Satellite.Satellite" },
                    { name = "Topographic", texture = "/Game/Topographic.Topographic" },
                    { name = "Mismatch", texture = "/Game/Mismatch.Mismatch" },
                }
            end
        end
        state.env.io.open = function(_, mode)
            if mode == "r" then return nil end
            return {
                write = function(self, value)
                    state.savedName = value
                    return self
                end,
                close = function() return true end,
            }
        end

        function state:poll()
            self.time = self.time + 1
            self:run(self.timers[1].callback)
        end

        if configure then configure(state, object) end
    end)
end

local atlas = atlasFixture()
atlas:poll()
atlas.bindings.F6()
assert(atlas.swaps == 0, "A key callback accessed Unreal instead of queueing an intent")
atlas:poll()
assert(atlas.swaps == 0, "The Shift grace tick was lost")
atlas:poll()
assert(atlas.savedName == "Satellite" and atlas.swaps == 1)
local collectedTexture = atlas.assets["/Game/Satellite.Satellite"]
collectedTexture.destroyed = true
local reloadedTexture = {
    IsValid = collectedTexture.IsValid,
    GetFullName = collectedTexture.GetFullName,
    VirtualTextureStreaming = false,
}
atlas.assets["/Game/Satellite.Satellite"] = reloadedTexture
atlas:poll()
assert(atlas.material.texture == reloadedTexture, "A collected texture was not reloaded")
atlas.bindings.F6()
atlas.bindings["SHIFT+F6"]()
atlas:poll()
atlas:poll()
assert(atlas.savedName == "Game default", "Shift and plain binds advanced twice")
atlas.bindings["SHIFT+F6"]()
atlas:poll()
atlas:poll()
assert(atlas.savedName == "Topographic", "A mismatched virtual texture entered the cycle")
atlas.scene.destroyed = true
atlas.env.FindFirstOf = function() return nil end
atlas:poll()
atlas:check()
print("PASS: ZoneAtlas queues input, persists selection, skips unsafe textures, reloads collected assets, and survives scene loss")

local atlasMCM = atlasFixture({ ShowHint = false, ToastSeconds = 0 })
atlasMCM:poll()
atlasMCM.bindings.F6()
atlasMCM:poll()
atlasMCM:poll()
assert(atlasMCM.savedName == "Satellite")
atlasMCM.settings.Satellite = false
atlasMCM.settings.Topographic = true
atlasMCM.settings.Mismatch = false
atlasMCM.settings["Game default"] = false
for _ = 1, 5 do atlasMCM:poll() end
assert(atlasMCM.savedName == "Topographic", "MCM did not move away from a disabled map")
for name in pairs(atlasMCM.settings) do atlasMCM.settings[name] = false end
atlasMCM:poll()
atlasMCM.bindings.F6()
atlasMCM:poll()
atlasMCM:poll()
assert(atlasMCM.savedName == "Game default", "An empty MCM selection did not restore the full cycle")
atlasMCM:check()
print("PASS: ZoneAtlas honors MCM filtering and the empty-selection fallback")

local atlasUI = atlasFixture({ ShowHint = true, ToastSeconds = 2, UseMCM = false }, function(state, object)
    local capClass = object("KeyCapClass")
    local function widget()
        local result = object("Widget")
        result.ColorAndOpacity = {
            R = 1, G = 1, B = 1, A = 1,
            SpecifiedColor = { R = 1, G = 1, B = 1, A = 1 }, ColorUseRule = 0,
        }
        result.Font, result.TextSettings = "PDAFont", {}
        result.CommonTextObj = result
        result.GetVisibility = function(self) return self.visibility or 0 end
        result.SetVisibility = function(self, visibility) self.visibility = visibility end
        result.GetText = function(self) return { ToString = function() return self.text or "" end } end
        result.SetText = function(self, text) self.text = text end
        result.IsHovered = function(self) return self.hovered == true end
        result.GetClass = function() return capClass end
        result.SetFont = function(self, font) self.Font = font end
        result.SetColorAndOpacity = function(self, color) self.ColorAndOpacity = color end
        result.SetTextTransformPolicy = function(self, policy) self.TextTransformPolicy = policy end
        result.SetJustification = function(self, value) self.justification = value end
        result.SetShadowOffset = function(self, value) self.shadowOffset = value end
        result.SetShadowColorAndOpacity = function(self, value) self.shadowColor = value end
        result.AddToViewport = function(self, layer) self.layer = layer end
        result.SetDesiredSizeInViewport = function(self, value) self.size = value end
        result.SetAnchorsInViewport = function(self, value) self.anchors = value end
        result.SetAlignmentInViewport = function(self, value) self.alignment = value end
        result.SetPositionInViewport = function(self, value, removeDPI)
            self.position, self.removeDPI = value, removeDPI
        end
        result.RemoveFromParent = function(self) self.removed = true end
        return result
    end
    local row = object("HintRow")
    row.AddChild = function(_, child)
        state.children[#state.children + 1] = child
        return {
            SetPadding = function(_, value) child.padding = value end,
            SetVerticalAlignment = function(_, value) child.vertical = value end,
            SetSize = function(_, value) child.slotSize = value end,
        }
    end
    local source, sourceCap, sourceView = widget(), widget(), object("KeyboardView")
    sourceCap.HintChar = widget()
    sourceCap.HintChar.text = "P"
    sourceView.HintIconImage = sourceCap
    source.GetParent = function() return row end
    source.PlatformSwitcher = object("Switcher")
    source.PlatformSwitcher.GetActiveWidget = function() return sourceView end
    source.RightText = widget()
    source.RightText.text = "Existing prompt"
    source.Slot = { Padding = { Left = 4, Top = 2, Right = 4, Bottom = 2 } }
    state.page = object("MapPage")
    state.page.MoveToPlayerPositionHint = source
    state.children, state.created = {}, {}
    state.controller = object("PlayerController")
    state.env.FText = function(text) return text end
    state.env.NotifyOnNewObject = function(_, callback) state.notify = callback end
    local library = object("WidgetLibrary")
    library.Create = function(_, _, class)
        local created = widget()
        if class == capClass then created.HintChar = widget() end
        state.created[#state.created + 1] = created
        return created
    end
    local layout = object("LayoutLibrary")
    layout.GetViewportSize = function() return { X = 1920, Y = 1080 } end
    layout.GetViewportScale = function() return 2 end
    local findObject = state.env.StaticFindObject
    state.env.StaticFindObject = function(path)
        if path == "/Script/UMG.Default__WidgetBlueprintLibrary" then return library end
        if path == "/Script/UMG.Default__WidgetLayoutLibrary" then return layout end
        if path == "/Game/GameLite/FPS_Game/UIRemaster/CommonWidgets/W_Text.W_Text_C" then
            return object("TextClass")
        end
        return findObject(path)
    end
    state.setKeyboard = function(enabled) sourceView.HintIconImage = enabled and sourceCap or nil end
end)
atlasUI.notify(atlasUI.page)
atlasUI:poll()
atlasUI:poll()
local hintCap, hintLabel = atlasUI.children[1], atlasUI.children[2]
assert(hintCap.HintChar.text == "F6" and hintLabel.text == "Map style")
assert(hintLabel.Font == "PDAFont" and hintCap.padding.Left == 4 and hintLabel.vertical == 2)
atlasUI.setKeyboard(false)
atlasUI:poll()
assert(hintCap.visibility == 1 and hintLabel.visibility == 1, "Gamepad view did not collapse the keyboard hint")
atlasUI.setKeyboard(true)
atlasUI:poll()
assert(hintCap.visibility == 0 and hintLabel.visibility == 0)
hintCap.hovered = true
atlasUI.click()
atlasUI:poll()
assert(atlasUI.savedName == "Satellite", "Clicking the hint did not cycle the map")
local toast = atlasUI.created[#atlasUI.created]
assert(toast.text == "Satellite  (2/4)" and toast.visibility == 4 and toast.layer == 1000)
assert(toast.size.X == 640 and toast.position.X == 160 and toast.position.Y == 32.4)
assert(toast.removeDPI == false and toast.anchors.Minimum.X == 0)
atlasUI:poll()
atlasUI:poll()
assert(toast.removed, "Toast did not expire")
hintCap.destroyed = true
atlasUI:poll()
assert(atlasUI.children[3] ~= hintCap, "A stale key-cap widget was not rebuilt")
atlasUI.scene.destroyed = true
atlasUI.env.FindFirstOf = function() return nil end
atlasUI:poll()
atlasUI:check()
print("PASS: ZoneAtlas preserves native hints, keyboard/gamepad switching, clicks, DPI-aware toasts, expiry, and widget recovery")

local zone = loadMod(
    "ZoneXM",
    [[
return {
    bannerLine = Banner.truncateLine,
    bannerText = function(event)
        local firstLine, secondLine = Banner.parts(event)
        return firstLine .. secondLine
    end,
    pollBanner = Banner.tick,
    readNotification = Bridge.readNotification,
    readTrack = Bridge.readTrack,
}
]],
    function(state)
        state.env.os = setmetatable({
            getenv = function(name)
                assert(name == "USERPROFILE", "ZoneXM must not use a virtualized AppData bridge")
                return "C:\\ZoneXM Test User"
            end,
            remove = function(path)
                assert(path == "C:\\ZoneXM Test User\\ZoneXM\\alert.flag")
                return true
            end,
        }, { __index = os })
        local originalOpen = state.env.io.open
        state.env.io.open = function(path, mode)
            assert(path:find("C:\\ZoneXM Test User\\ZoneXM\\", 1, true) == 1)
            return originalOpen(path, mode)
        end
    end
)
assert(#zone.timers == 2 and zone.reads == 0)
zone.controller = {
    IsValid = function() return true end,
    IsInStaticDialog = function() return false end,
    Pawn = {
        IsValid = function() return true end,
        K2_GetActorLocation = function() return { X = 0, Y = 0, Z = 0 } end,
    },
}
for _, timer in ipairs(zone.timers) do
    assert(zone:run(timer.callback) == false)
end
assert(zone.reads > 0)
zone:check()
print("PASS: ZoneXM polls Unreal objects on native game-thread timers")

local snapshot, notificationSnapshot, styleSnapshot, paused, created, removed = nil, nil, nil, false, {}, 0
zone.controller.GetAddress = function() return 123 end
zone.env.FText = function(text) return text end
zone.env.FName = function(text) return text end
local function openSnapshot(path, mode)
    assert(path:find("C:\\ZoneXM Test User\\ZoneXM\\", 1, true) == 1, "ZoneXM used a different shared folder")
    if path:match("subtitle%-style%.txt$") then
        if mode == "wb" then
            local buffer = {}
            return {
                write = function(self, text)
                    buffer[#buffer + 1] = text
                    return self
                end,
                close = function() styleSnapshot = table.concat(buffer); return true end,
            }
        end
        assert(mode == "rb")
        if not styleSnapshot then return nil, "not found", 2 end
        return { read = function(_, count) return styleSnapshot:sub(1, count) end, close = function() return true end }
    end
    assert(mode == "rb")
    local data = snapshot
    if path:match("notification%.txt$") then data = notificationSnapshot end
    if not data then return nil, "not found", 2 end
    return { read = function(_, count) return data:sub(1, count) end, close = function() return true end }
end
zone.env.io.open = openSnapshot
local function noop() end
local function valid() return true end
local assets = {}
local function asset(class, path)
    local object = { IsValid = valid, GetFullName = function() return class .. " " .. path end }
    assets[path] = object
    return object
end
local subtitleFont = asset("Font", "/Game/UI/Fonts/Subtitle.Subtitle")
local speakerMaterial = asset("MaterialInstanceConstant", "/Game/UI/Materials/MI_Speaker.MI_Speaker")
local bodyMaterial = asset("MaterialInstanceConstant", "/Game/UI/Materials/MI_Body.MI_Body")
local speakerOutline = asset("MaterialInstanceConstant", "/Game/UI/Materials/MI_SpeakerOutline.MI_SpeakerOutline")
local bodyOutline = asset("MaterialInstanceConstant", "/Game/UI/Materials/MI_BodyOutline.MI_BodyOutline")
local viewport, viewportScale = { X = 3440, Y = 1440 }, 4 / 3
local speakerStyle = {
    IsValid = valid,
    Font = {
        Size = 20,
        FontObject = subtitleFont,
        FontMaterial = speakerMaterial,
        TypefaceFontName = "Bold",
        LetterSpacing = 2,
        OutlineSettings = {
            OutlineSize = 1,
            OutlineMaterial = speakerOutline,
            bApplyOutlineToDropShadows = true,
            OutlineColor = { R = 0, G = 0, B = 0, A = 1 },
        },
    },
    ColorAndOpacity = { SpecifiedColor = { R = 1, G = 0.55, B = 0, A = 1 } },
    ShadowOffset = { X = 1, Y = 1 },
    ShadowColorAndOpacity = { R = 0, G = 0, B = 0, A = 1 },
}
local bodyStyle = {
    IsValid = valid,
    Font = {
        Size = 20,
        FontObject = subtitleFont,
        FontMaterial = bodyMaterial,
        TypefaceFontName = "Bold",
        LetterSpacing = 2,
        OutlineSettings = {
            OutlineSize = 1,
            OutlineMaterial = bodyOutline,
            bApplyOutlineToDropShadows = true,
            OutlineColor = { R = 0, G = 0, B = 0, A = 1 },
        },
    },
    ColorAndOpacity = { SpecifiedColor = { R = 1, G = 1, B = 1, A = 1 }, ColorUseRule = 0 },
    ShadowOffset = { X = 1, Y = 1 },
    ShadowColorAndOpacity = { R = 0, G = 0, B = 0, A = 1 },
}
local subtitleView = {
    IsValid = valid,
    SpeakerDialogText = { IsValid = valid, CommonTextObj = speakerStyle },
    TextDialog = { IsValid = valid, CommonTextObj = bodyStyle },
}
local subtitleCandidates = {}
zone.env.FindAllOf = function(class)
    assert(zone.onGameThread and class == "SubtitleView")
    return subtitleCandidates
end
zone.env.FindFirstOf = function(class)
    assert(zone.onGameThread)
    assert(class == "SubtitleView")
    return subtitleView
end
local creatingBody = false
local styleHolders = {}
zone.env.StaticFindObject = function(path)
    assert(zone.onGameThread)
    if path:find("GameplayStatics") then return { IsValid = valid, IsGamePaused = function() return paused end } end
    if path:find("WidgetLayoutLibrary") then
        return {
            IsValid = valid,
            GetViewportSize = function() return viewport end,
            GetViewportScale = function() return viewportScale end,
        }
    end
    if path:find("WidgetBlueprintLibrary") then
        return {
            IsValid = valid,
            Create = function(_, pc)
                assert(pc == zone.controller)
                local isBody = creatingBody
                creatingBody = not creatingBody
                local titleWidget = isBody and created[#created] or nil
                local widget = {
                    IsValid = valid,
                    AddToViewport = noop,
                    ForceLayoutPrepass = noop,
                    SetAnchorsInViewport = function(self)
                        self.anchors = { Minimum = { X = 0, Y = 0 }, Maximum = { X = 0, Y = 0 } }
                    end,
                    SetAlignmentInViewport = function(self, alignment) self.alignment = alignment end,
                    SetPositionInViewport = function(self, position, removeDpi)
                        self.position, self.removeDpi = position, removeDpi
                        self.anchors = nil
                    end,
                    SetDesiredSizeInViewport = function(self, size) self.size = size end,
                    SetVisibility = function(self, visibility)
                        assert(visibility == 4 or visibility == 1)
                        if visibility == 1 then
                            self.styleHolder = true
                            styleHolders[#styleHolders + 1] = self
                            if not isBody then
                                assert(created[#created] == self)
                                table.remove(created)
                            end
                        end
                    end,
                    SetText = function(self, text)
                        self.partText = text
                        self.text = text
                        self.CommonTextObj.value = text
                        if titleWidget then titleWidget.text = titleWidget.partText .. text end
                    end,
                    RemoveFromParent = function(self)
                        self.removed = true
                        if not isBody and not self.styleHolder then removed = removed + 1 end
                    end,
                    CommonTextObj = {
                        IsValid = valid,
                        SetAutoWrapText = noop,
                        Font = { Size = 18 },
                        SetFont = function(self, font) self.Font = font end,
                        SetJustification = function(self, value) self.justification = value end,
                        SetColorAndOpacity = function(self, value) self.ColorAndOpacity = value end,
                        SetShadowOffset = function(self, value) self.ShadowOffset = value end,
                        SetShadowColorAndOpacity = function(self, value) self.ShadowColorAndOpacity = value end,
                        GetDesiredSize = function(self) return { X = #(self.value or "") * 10, Y = 24 } end,
                        GetText = function(self)
                            return { ToString = function() return self.value or "" end }
                        end,
                    },
                }
                if isBody then
                    titleWidget.body = widget
                else
                    created[#created + 1] = widget
                end
                return widget
            end,
        }
    end
    if path:find("^/Game/UI/") then return assets[path] end
    assert(path:find("W_Text"), "Unexpected widget class")
    return { IsValid = valid }
end
local function track(now, title, artist, source)
    snapshot = string.format("ZoneXM/1\n%d\n%s\n%s\n%s\n", now, source or "Pandora", title or "", artist or "")
end
local function poll(now, pc)
    zone:run(function() zone.exports.pollBanner(now, pc or zone.controller) end)
end
track(100, "First song", "Artist")
poll(100)
assert(#created == 1 and created[1].text == "Artist - First song")
local layout = created[1]
assert(layout.position.X == 2326 and layout.position.Y == 900 and layout.removeDpi == false)
assert(
    layout.anchors.Minimum.X == 0
        and layout.anchors.Minimum.Y == 0
        and layout.anchors.Maximum.X == 0
        and layout.anchors.Maximum.Y == 0
)
assert(layout.alignment.X == 0 and layout.alignment.Y == 0 and layout.size.X == 60 and layout.size.Y == 100)
assert(layout.partText == "Artist" and layout.body.partText == " - First song")
assert(
    layout.CommonTextObj.Font == speakerStyle.Font
        and layout.CommonTextObj.ColorAndOpacity == speakerStyle.ColorAndOpacity
)
assert(
    layout.body.CommonTextObj.Font == bodyStyle.Font
        and layout.body.CommonTextObj.ColorAndOpacity == bodyStyle.ColorAndOpacity
)
assert(
    layout.CommonTextObj.Font.FontMaterial == speakerMaterial
        and layout.body.CommonTextObj.Font.FontMaterial == bodyMaterial
        and layout.CommonTextObj.Font.OutlineSettings.OutlineMaterial == speakerOutline
        and layout.body.CommonTextObj.Font.OutlineSettings.OutlineMaterial == bodyOutline
        and layout.body.CommonTextObj.Font.OutlineSettings.bApplyOutlineToDropShadows
        and layout.CommonTextObj.Font.TypefaceFontName == "Bold"
        and layout.CommonTextObj.Font.LetterSpacing == 2,
    "Subtitle font materials/outline/spacing were lost"
)
assert(
    layout.CommonTextObj.ShadowOffset == speakerStyle.ShadowOffset
        and layout.body.CommonTextObj.ShadowColorAndOpacity == bodyStyle.ShadowColorAndOpacity
)
assert(speakerStyle.Font.Size == 20 and bodyStyle.Font.Size == 20, "Live subtitle style was modified")
assert(layout.CommonTextObj.justification == 0 and layout.body.CommonTextObj.justification == 0)
for _, dimensions in ipairs({ { 1920, 1080, 1 }, { 3840, 2160, 2 }, { 800, 600, 1 }, { 400, 300, 2 } }) do
    viewport, viewportScale = { X = dimensions[1], Y = dimensions[2] }, dimensions[3]
    poll(100)
    local w, h = viewport.X / viewportScale, viewport.Y / viewportScale
    assert(math.abs(layout.body.position.X + layout.body.size.X - (w - math.min(64, w / 10))) < 0.001)
    assert(layout.position.X + layout.size.X == layout.body.position.X, "Subtitle segments overlap or gap")
    assert(math.abs(layout.position.Y + layout.size.Y - (h - math.min(80, h / 10))) < 0.001)
    assert(
        layout.position.X >= 0
            and layout.position.Y >= 0
            and layout.position.X + layout.size.X <= w
            and layout.position.Y + layout.size.Y <= h,
        "Banner extends outside DPI-scaled viewport"
    )
end
assert(#created == 1, "Resize recreated or repeated the banner")
viewport, viewportScale = { X = 3440, Y = 1440 }, 4 / 3
track(101, "First song", "Artist")
poll(101)
assert(#created == 1, "Heartbeat repeated a banner")
poll(106)
assert(removed == 1, "Banner did not expire after six seconds")
assert(layout.removed and layout.body.removed, "Subtitle segments not both removed")
assert(zone.logs[#zone.logs]:find("banner dismissed: six%-second expiry, age=6s"), "Banner lifetime diagnostic missing")
poll(107)
assert(#created == 1)
track(108, "Latest song", "Other artist", "iTunes")
poll(108)
assert(#created == 2 and created[2].text:find("Latest song"), "Banner was suppressed during danger/dialogue")
poll(109)
assert(#created == 2 and removed == 1, "Banner repeated or was dismissed early")
poll(110)
track(111, "", "", "")
poll(111)
assert(removed == 2, "Paused/absent media left its banner visible")
track(112, "Latest song", "Other artist", "iTunes")
poll(112)
assert(#created == 2, "Resume repeated the same song")
track(113, "No artist", "", "AppleMusic")
paused = true
poll(113)
assert(#created == 2)
paused = false
poll(114)
assert(#created == 3 and created[3].text == "No artist")
poll(115, { IsValid = function() return false end })
assert(removed == 3, "World transition left its banner visible")
track(100, "Stale song")
poll(116)
track(130, "Future song")
poll(117)
assert(#created == 3, "Stale/future metadata was displayed")
snapshot = nil
poll(118)
track(119, "New world song")
poll(119)
assert(#created == 4)
track(120, "Replaced song")
poll(120)
assert(#created == 5 and removed == 4, "New song stacked instead of replacing")
zone:check()
print("PASS: app-agnostic banners, deduplication, expiry, pause, danger, and world transitions")

for _, bad in ipairs({
    "",
    "ZoneXM/2\n100\nsource\ntitle\nartist\n",
    "ZoneXM/1\n100\nsource\ntitle\n",
    string.rep("a", 4097),
    "ZoneXM/1\n100\nsource\ntitle\0\nartist\n",
    "ZoneXM/1\n100\nsource\n\255\nartist\n",
}) do
    snapshot = bad
    assert(not pcall(zone.exports.readTrack, 100), "Malformed snapshot accepted")
end
snapshot = "bad snapshot"
poll(121)
local errorLogged = false
for _, message in ipairs(zone.logs) do
    if message:find("banner ERROR") then errorLogged = true end
end
assert(errorLogged, "Invalid input was not logged")
track(131, "Recovered song")
poll(131)
assert(#created == 6, "Banner did not recover after malformed input")
print("PASS: bounded UTF-8 protocol rejects malformed input and recovers with logged errors")
local unicodeTitle = string.rep(utf8.char(0x1F3B5), 81)
assert(zone.exports.bannerLine(unicodeTitle) == string.rep(utf8.char(0x1F3B5), 80) .. "...")
zone.env.io.open = function() return nil, "permission denied", 13 end
assert(not pcall(zone.exports.readTrack, 132), "Read failure was hidden as absent media")
print("PASS: display truncation preserves Unicode; file access errors are surfaced")

zone.env.io.open = openSnapshot
local function notification(now, received, id, title, body, app)
    notificationSnapshot = string.format(
        "ZoneXM/notification/1\n%d\n%d\nApp.Id\n%s\n%s\n%s\n%s\n",
        now,
        received,
        id,
        app or "Pandora",
        title or "Notification",
        body or "Body"
    )
end
track(140, "Media should not win")
notification(140, 140, "event1", "Song title", "Artist")
poll(140)
assert(#created == 7 and created[7].text == "Song title - Artist")
notification(141, 140, "event1", "Song title", "Artist")
poll(141)
assert(#created == 7, "Notification heartbeat repeated a banner")
notification(142, 142, "event2", "Song title", "Artist")
poll(142)
assert(#created == 8, "Identical text with a new event ID was lost")
notification(143, 143, "event4", "Latest", "Newest only", "Calendar")
local beforeReceipt = #zone.logs
poll(143)
assert(
    #created == 9 and created[9].text == "Latest - Newest only",
    "Notification was suppressed during danger/dialogue"
)
local receiptLogged = false
for i = beforeReceipt + 1, #zone.logs do
    assert(
        not zone.logs[i]:find("Latest") and not zone.logs[i]:find("Newest"),
        "Diagnostic leaked notification contents"
    )
    if zone.logs[i]:find("notification event received by game %(age=0s%)") then receiptLogged = true end
end
assert(receiptLogged, "Event receipt diagnostic missing")
notification(144, 144, "event5", "Paused", "Waiting")
paused = true
poll(144)
assert(
    #created == 9 and zone.logs[#zone.logs]:find("notification waiting: game paused or no player"),
    "Paused notification wait was not diagnosed"
)
local waitLogs = #zone.logs
poll(145)
assert(#zone.logs == waitLogs, "Waiting diagnostic repeated every poll")
notification(175, 144, "event5", "Paused", "Waiting")
poll(175)
assert(
    zone.logs[#zone.logs]:find("notification not displayed: event age 31s is outside the 30%-second window")
        and not zone.logs[#zone.logs]:find("Paused"),
    "Expired notification was not diagnosed"
)
paused = false
notification(180, 143, "event4", "Latest", "Newest only", "Calendar")
track(180, "Suppressed by live idle companion")
poll(180)
assert(#created == 9, "Expired notification or media was shown while companion owns banners")
notificationSnapshot = "ZoneXM/notification/1\n181\n0\n\n\n\n\n\n"
track(181, "Still suppressed")
poll(181)
assert(#created == 9, "Empty live companion did not suppress duplicate media")
track(190, "Media after companion exit")
poll(190)
assert(#created == 10 and created[10].text:find("Media after companion exit"), "Stale companion blocked media fallback")
notificationSnapshot = "ZoneXM/notification/1\n191\n191\napp\nid\nname\ntitle\n"
assert(not pcall(zone.exports.readNotification, 191), "Truncated notification was accepted")
track(192, "Media after companion exit")
notification(192, 192, "event5", "Temporary", "Notification")
poll(192)
assert(#created == 11)
local removedBeforeFallback = removed
notificationSnapshot = nil
poll(193)
assert(
    #created == 11 and removed == removedBeforeFallback + 1,
    "Returning to an already-shown media track left the notification widget visible"
)
assert(zone.exports.bannerText({ title = "Title only", artist = "", notification = true }) == "Title only")
assert(zone.exports.bannerText({ title = "Title", artist = "Body", notification = true }) == "Title - Body")
notificationSnapshot =
    "ZoneXM/notification/1\n193\n193\nPandoraMediaInc.29680B314EFC2_n619g4d5j0fnw!App\npandora-test\nPandora\nRock With Me\nRebelution\n"
local pandoraTrack = zone.exports.readNotification(193)
assert(zone.exports.bannerText(pandoraTrack) == "Rebelution - Rock With Me")
local unchangedKey = pandoraTrack.key
pandoraTrack.artist = ""
assert(zone.exports.bannerText(pandoraTrack) == "Rock With Me" and pandoraTrack.key == unchangedKey)
assert(not zone.exports.bannerText({ title = "Title", artist = "Body", notification = true }):find("\n"))
print("PASS: bottom-right layout, prefix-free formatting, Pandora artist order, event IDs, and media fallback")
notificationSnapshot = nil
track(194, "Invalid viewport test")
viewportScale = 0
poll(194)
assert(
    zone.logs[#zone.logs - 1]:find("invalid banner viewport") or zone.logs[#zone.logs]:find("invalid banner viewport"),
    "Invalid viewport was not surfaced"
)
viewportScale = 4 / 3
track(204, "Viewport recovered")
poll(204)
assert(created[#created].text == "Viewport recovered", "Viewport failure did not recover")
print("PASS: measured DPI-aware positioning, live resize, narrow viewports, invalid-DPI diagnostics and recovery")
local savedSubtitles = subtitleView
subtitleView = nil
track(211, "Missing style")
local beforeMissingStyle = #created
poll(211)
assert(#created == beforeMissingStyle + 1, "Transient subtitle removal blocked the banner")
assert(
    created[#created].CommonTextObj.Font == speakerStyle.Font
        and created[#created].CommonTextObj.ShadowOffset == speakerStyle.ShadowOffset
        and created[#created].body.CommonTextObj.Font == bodyStyle.Font,
    "Retained style lost original font/material/shadow data"
)
subtitleView = savedSubtitles
local largeFont = asset("Font", "/Game/UI/Fonts/SubtitleLarge.SubtitleLarge")
for _, style in ipairs({ speakerStyle, bodyStyle }) do
    local font = {}
    for key, value in pairs(style.Font) do
        font[key] = value
    end
    font.Size, font.FontObject = 26, largeFont
    style.Font = font
end
track(221, "New subtitle setting", "Band")
poll(221)
local styled = created[#created]
assert(
    styled.CommonTextObj.Font.Size == 26 and styled.body.CommonTextObj.Font.Size == 26,
    "New banner did not pick up current subtitle font size"
)
assert(
    styled.CommonTextObj.ColorAndOpacity == speakerStyle.ColorAndOpacity
        and styled.body.CommonTextObj.ColorAndOpacity == bodyStyle.ColorAndOpacity
)
poll(227)
assert(styled.removed and styled.body.removed)
assert(
    styleSnapshot
        and styleSnapshot:find("/Game/UI/Fonts/SubtitleLarge.SubtitleLarge|", 1, true)
        and styleSnapshot:find("|26|", 1, true),
    "Changed subtitle style was not persisted"
)
for _, text in ipairs({ "New subtitle setting", "Band", "Missing style", "Latest", "Rebelution" }) do
    assert(not styleSnapshot:find(text, 1, true), "Saved style leaked banner text")
end
print(
    "PASS: subtitle font/size, separate speaker/body colors, read-only style copying, missing-style diagnostics and recovery"
)
subtitleView = { IsValid = function() return false end }
savedSubtitles.GetFullName = function() return "SubtitleView live" end
subtitleCandidates = { savedSubtitles }
track(230, "Second live subtitle view")
poll(230)
assert(created[#created].text == "Second live subtitle view", "Invalid first subtitle view hid a live candidate")
subtitleCandidates = {}
subtitleView = nil
for _, holder in ipairs(styleHolders) do
    holder.IsValid = function() return false end
end
local function assertSavedStyle(widget, message)
    local font, bodyFont = widget.CommonTextObj.Font, widget.body.CommonTextObj.Font
    assert(
        font ~= speakerStyle.Font
            and font.FontObject == largeFont
            and font.Size == 26
            and font.FontMaterial == speakerMaterial
            and font.OutlineSettings.OutlineMaterial == speakerOutline
            and font.OutlineSettings.bApplyOutlineToDropShadows
            and font.TypefaceFontName == "Bold"
            and font.LetterSpacing == 2
            and bodyFont.FontMaterial == bodyMaterial,
        message
    )
    local color = widget.CommonTextObj.ColorAndOpacity.SpecifiedColor
    assert(
        color.R == 1
            and color.G == 0.55
            and color.B == 0
            and widget.body.CommonTextObj.ColorAndOpacity.SpecifiedColor.G == 1
            and widget.CommonTextObj.ShadowOffset.X == 1,
        message
    )
end
track(237, "Collected cache")
local beforeCollected = #created
poll(237)
assert(#created == beforeCollected + 1, "Collected styles blocked the banner")
assertSavedStyle(created[#created], "Collected style holder was reused instead of the saved style")
assert(zone.logs[#zone.logs - 1]:find("banner style: saved subtitle style"), "Saved style use was not logged")
subtitleView = savedSubtitles
track(247, "Cache rebuilt")
poll(247)
assert(created[#created].text == "Cache rebuilt", "Style cache failed to rebuild")
assert(
    created[#created].CommonTextObj.Font == speakerStyle.Font,
    "Live subtitles did not take priority over saved style"
)
local lastHolder = styleHolders[#styleHolders]
subtitleView = nil
zone.controller.GetAddress = function() return 987 end
track(254, "New player without styles")
poll(254)
assert(lastHolder.removed, "Player transition retained old viewport style holders")
assert(created[#created].text == "New player without styles", "Fresh load without subtitles blocked the banner")
assertSavedStyle(created[#created], "Old-world style holders were reused")
subtitleView = savedSubtitles
track(264, "New world styled")
poll(264)
assert(created[#created].text == "New world styled")
print(
    "PASS: retained styles survive missing SubtitleView; invalid-first lookup, GC, and player transitions recover safely"
)
subtitleView = nil
zone.controller.GetAddress = function() return 989 end
local goodStyle = styleSnapshot
assets["/Game/UI/Materials/MI_Speaker.MI_Speaker"] = nil
track(266, "Optional material unloaded")
poll(266)
assert(
    created[#created].text == "Optional material unloaded"
        and created[#created].CommonTextObj.Font.FontObject == largeFont
        and created[#created].CommonTextObj.Font.FontMaterial == nil,
    "Missing optional material blocked saved style"
)
assets["/Game/UI/Materials/MI_Speaker.MI_Speaker"] = speakerMaterial
local function assertFallback(now, text, reason)
    track(now, text)
    poll(now)
    local widget = created[#created]
    assert(widget.text == text, "Fallback did not display the banner: " .. reason)
    assert(
        widget.CommonTextObj.Font.Size == 18
            and widget.CommonTextObj.ColorAndOpacity.SpecifiedColor.B == 0.1
            and widget.body.CommonTextObj.ColorAndOpacity.SpecifiedColor.B == 1,
        "Fallback colors wrong: " .. reason
    )
    local logged = false
    for i = #zone.logs - 2, #zone.logs do
        if zone.logs[i] and zone.logs[i]:find(reason, 1, true) then logged = true end
    end
    assert(logged, "Fallback reason not logged: " .. reason)
end
styleSnapshot = nil
assertFallback(268, "Cold start", "subtitle style not captured yet")
styleSnapshot = "ZoneXM/style/1\nspeaker|broken\nbody|broken\n"
assertFallback(270, "Corrupt style", "saved subtitle style unusable")
styleSnapshot = goodStyle
assets["/Game/UI/Fonts/SubtitleLarge.SubtitleLarge"] = nil
assertFallback(272, "Missing font", "saved subtitle font is not loaded")
zone.env.LoadAsset = function(path)
    assert(zone.onGameThread and path == "/Game/UI/Fonts/SubtitleLarge.SubtitleLarge")
    return largeFont
end
track(274, "Font loaded on demand")
poll(274)
assert(
    created[#created].text == "Font loaded on demand" and created[#created].CommonTextObj.Font.FontObject == largeFont,
    "Unloaded saved font was not loaded"
)
zone.env.LoadAsset = nil
assets["/Game/UI/Fonts/SubtitleLarge.SubtitleLarge"] = largeFont
subtitleView = savedSubtitles
print(
    "PASS: saved subtitle style covers fresh loads; optional materials degrade; cold/corrupt/missing-font fall back visibly"
)
snapshot = nil
zone.controller.GetAddress = function() return 988 end
poll(280)
local idleHolders = #styleHolders
assert(styleHolders[idleHolders].styleHolder, "Idle poll did not retain subtitle styles")
poll(281)
assert(#styleHolders == idleHolders, "Idle polls recreated valid style holders")
subtitleView = nil
track(282, "First event after dialogue disappeared", "Artist")
poll(282)
assert(#styleHolders == idleHolders, "Danger invalidated retained subtitle styles")
track(283, "First event after dialogue disappeared", "Artist")
poll(283)
assert(
    created[#created].text == "Artist - First event after dialogue disappeared",
    "Banner could not use styles captured before the first notification"
)
assert(created[#created].CommonTextObj.Font == speakerStyle.Font, "Retained live style lost priority")
print("PASS: idle style capture survives dialogue ending and combat deferral without widget churn")

zone.env.io.open = function()
    return {
        close = function() return nil, "close failed" end,
        read = function() return "ZoneXM/1\n300\nPlayer\nTitle\nArtist\n" end,
    }
end
assert(not pcall(zone.exports.readTrack, 300), "Snapshot close failure was hidden")
zone.env.io.open = openSnapshot

local alertAttempts, alertRemovals, alertTime, isTalking = 0, 0, 300, true
local sensorState = loadMod("ZoneXM", "", function(state)
    state.env.os = setmetatable({
        getenv = function() return "C:\\ZoneXM Sensor Test" end,
        remove = function()
            alertRemovals = alertRemovals + 1
            return true
        end,
        time = function() return alertTime end,
    }, { __index = os })
    state.env.io.open = function(path, mode)
        if mode == "rb" then return nil, "not found", 2 end

        assert(path == "C:\\ZoneXM Sensor Test\\ZoneXM\\alert.flag" and mode == "w")
        alertAttempts = alertAttempts + 1

        if alertAttempts <= 2 then return nil, "directory missing", 2 end

        return {
            close = function()
                if alertAttempts == 3 then return nil, "close failed" end
                return true
            end,
            write = function(self, timestamp)
                assert(timestamp == tostring(alertTime))
                return self
            end,
        }
    end
end)
sensorState.controller = {
    GetAddress = function() return 1 end,
    IsInStaticDialog = function() return isTalking end,
    IsValid = valid,
    Pawn = { IsValid = valid },
}
local sensorPoll = sensorState.timers[2].callback

for _ = 1, 4 do
    sensorState:run(sensorPoll)
end

assert(alertAttempts == 4, "Failed alert writes/close were incorrectly counted as a heartbeat")
sensorState:run(sensorPoll)
assert(alertAttempts == 4, "Successful alert write did not respect heartbeat cadence")
alertTime = 303
sensorState:run(sensorPoll)
assert(alertAttempts == 5, "Alert heartbeat did not refresh after three seconds")
isTalking, alertTime = false, 306
sensorState:run(sensorPoll)
assert(alertRemovals == 1, "Alert was not cleared after the speech holdoff")
assert(sensorState.violations == 0, "Extracted sensors accessed Unreal objects outside the game thread")

local writeErrors = 0

for _, message in ipairs(sensorState.logs) do
    if message:find("alert flag write ERROR", 1, true) then writeErrors = writeErrors + 1 end
end

assert(writeErrors == 2, "Repeated write errors were not deduplicated or close failures were not reported")
sensorState.controller = nil
local sensorLogCount = #sensorState.logs
sensorState:run(sensorState.timers[1].callback)
assert(#sensorState.logs == sensorLogCount and sensorState.violations == 0, "Absent player was treated as a radar error")
print("PASS: module isolation, snapshot close errors, failed flag-write retries, heartbeat cadence and clearing")

local codexIcon = "/Game/GameLite/FPS_Game/UIRemaster/UITextures/Inventory/Artifacts/Art.Art"
local codexData = {
    fallbacks = {
        sid_lore_freedom = "English lore",
        sid_misc_Faction_Enemy_Name = "Enemy",
        sid_misc_answer_faction_Duty = "Duty",
        sid_misc_answer_faction_Freedom = "Freedom",
    },
    tabs = {
        {
            bulletsTitle = "Effects",
            entries = {},
            id = "artifacts",
            title = "Artifacts",
            tracksInventory = true,
        },
        {
            bulletsTitle = "Stance toward others",
            descriptionFirst = true,
            entries = {
                {
                    bullets = { "{sid_misc_answer_faction_Duty}: {sid_misc_Faction_Enemy_Name}", "Monolith: Enemy of everyone" },
                    -- sid_lore_gone has neither game text nor a fallback, so its paragraph drops out.
                    description = "{sid_lore_freedom}\n\n{sid_lore_gone}",
                    facts = { { "Starting standing", "{sid_misc_Faction_Enemy_Name}" } },
                    icon = codexIcon,
                    id = "Freedom",
                    name = "{sid_misc_answer_faction_Freedom}",
                    sids = {},
                },
            },
            id = "factions",
            maskIcons = true,
            title = "Factions",
            tracksInventory = false,
        },
    },
}

for index = 1, 8 do
    codexData.tabs[1].entries[index] = {
        bullets = { "Radiation +" .. index },
        description = "The quick brown fox jumps over the lazy dog near the old Zone checkpoint.",
        facts = { { "Anomaly", "Thermal" } },
        icon = index == 2 and "/Game/Missing.Missing" or codexIcon,
        id = "Art" .. index,
        -- Artifact 1 stands in for a mutant: a large render beside the text, its part in the header.
        detailIcon = index == 1 and codexIcon or nil,
        image = index == 1 and codexIcon or nil,
        name = "Artifact " .. index,
        sids = { "Art" .. index },
    }
end

codexData.tabs[1].entries[9] = { id = "broken" }

local function codexFixture(config, archiveState, options)
    options = options or {}

    return loadMod("ZoneCodex", "", function(state)
        local function object(name)
            return {
                IsHovered = function(self) return self.hovered == true end,
                IsValid = function(self)
                    if not state.onGameThread then state.violations = state.violations + 1 end
                    return not self.destroyed
                end,
                GetFullName = function() return name end,
                RemoveFromParent = function(self)
                    self.removed = true
                    local siblings = self.parent and self.parent.children or {}
                    for index = #siblings, 1, -1 do
                        if siblings[index] == self then table.remove(siblings, index) end
                    end
                end,
                SetVisibility = function(self, value) self.visibility = value end,
            }
        end

        local function widget()
            local result = object("W_Text_C")
            result.CommonTextObj = result
            result.TextSettings = {}
            result.AddToViewport = function(self, layer) self.layer = layer end
            result.SetAlignmentInViewport = function() end
            result.SetAnchorsInViewport = function() end
            result.SetAutoWrapText = function(self, value) self.autoWrap = value end
            result.SetClipping = function(self, value) self.clipping = value end
            result.SetColorAndOpacity = function() end
            result.SetDesiredSizeInViewport = function(self, value) self.size = value end
            result.SetJustification = function() end
            result.SetPositionInViewport = function(self, value) self.position = value end
            result.SetRenderOpacity = function(self, value) self.renderOpacity = value end
            result.SetRenderScale = function(self, value) self.renderScale = value end
            result.SetShadowColorAndOpacity = function() end
            result.SetShadowOffset = function() end
            result.SetText = function(self, text) self.text = text end
            return result
        end

        local function texture(width, height)
            local result = object("Texture2D")
            result.Blueprint_GetSizeX = function() return width end
            result.Blueprint_GetSizeY = function() return height end
            return result
        end

        -- Vanilla W_PDABookView_C: collapsed, disabled Archive button and an "In Progress" page.
        function state.makeBook(path)
            local book = object("W_PDABookView_C " .. path)
            book.IsInViewport = function() return state.pdaVisible end
            book.IsVisible = function() return state.pdaVisible end

            local button = object("W_PDANavPanelSlot_C BestiaryBtn")
            button.enabled, button.visibility = false, archiveState == "button" and 0 or 1
            button.GetIsEnabled = function(self) return self.enabled end
            button.GetVisibility = function(self) return self.visibility end
            button.SetIsEnabled = function(self, value) self.enabled = value end

            local root = object("Overlay_25")
            root.children = { object("TextBlock_45") }
            root.AddChildToOverlay = function(self, child)
                self.children[#self.children + 1] = child
                child.parent = self
                child.slot = {
                    SetHorizontalAlignment = function(slot, value) slot.horizontal = value end,
                    SetPadding = function(slot, value) slot.padding = value end,
                    SetVerticalAlignment = function(slot, value) slot.vertical = value end,
                }
                return child.slot
            end
            root.GetChildAt = function(self, index) return self.children[index + 1] end
            root.GetChildrenCount = function(self) return #self.children end

            if archiveState == "page" then root.children[2] = object("ForeignWidget") end

            local page = object("W_BestiaryPage_C")
            page.WidgetTree = { RootWidget = root }

            local switcher = object("Switcher")
            switcher.GetActiveWidgetIndex = function() return state.activePage end
            switcher.GetChildIndex = function(_, child) return child == page and 6 or -1 end

            book.BestiaryPage, book.Switcher = page, switcher
            book.NavigationPanel = { BestiaryBtn = button }
            book.button, book.placeholder, book.root = button, root.children[1], root
            return book
        end

        state.activePage, state.countReads, state.created, state.images, state.inventory = 0, 0, {}, {}, { Art2 = 3 }
        state.findCount, state.now, state.pdaVisible, state.sounds = 0, 100, false, {}
        state.culture = "uk"
        state.localized = { sid_lore_freedom = "<b>Freedom</b> fights for the Zone.", sid_misc_answer_faction_Freedom = "Svoboda" }
        state.book = state.makeBook("/Game/PDA")
        state.controller = object("PlayerController")
        state.controller.IsInputKeyDown = function(_, key)
            assert(key.KeyName:ToString() == "LeftMouseButton", "Unexpected key state read")
            return state.mouseDown == true
        end
        state.controller.Pawn = object("Pawn")
        state.controller.Pawn.K2_GetActorLocation = function() return { X = 1, Y = 2, Z = 3 } end
        state.env.FName = function(value) return { ToString = function() return value end } end
        state.env.FText = function(text) return text end
        state.env.NotifyOnNewObject = function(class, callback)
            assert(class == "/Script/Stalker2.PDAView")
            state.notify = callback
        end
        state.env.os = { clock = function() return state.clock or 0 end, time = function() return state.now end }
        state.layoutWrites = {}
        state.env.loadfile = function(path, mode, environment)
            if path:find("config.lua", 1, true) then return function() return config end end
            if path:find("codex_data.lua", 1, true) then return function() return options.data or codexData end end
            if path:find("save_extract.lua", 1, true) then
                if not state.saveExtract then return nil, "cannot open " .. path end
                assert(mode == "t" and type(environment) == "table" and next(environment) == nil, "The save extract must load as data")
                return load(state.saveExtract, "=extract", "t", environment)
            end
            if path:find("inventory_layout.lua", 1, true) then
                if not state.savedLayout then return nil, "not found" end
                assert(mode == "t" and type(environment) == "table" and next(environment) == nil, "The layout file must load as data")
                return load(state.savedLayout, "=layout", "t", environment)
            end
            error("Unexpected loadfile " .. path)
        end
        state.env.io = {
            open = function(path, mode)
                assert(path:find("inventory_layout.lua", 1, true) and mode == "w", "Unexpected file write " .. path)
                if state.layoutWriteFailure then return nil, "access denied" end
                local chunks = {}
                return {
                    close = function()
                        state.savedLayout = table.concat(chunks)
                        state.layoutWrites[#state.layoutWrites + 1] = state.savedLayout
                        return true
                    end,
                    write = function(self, ...)
                        for _, value in ipairs({ ... }) do chunks[#chunks + 1] = value end
                        return self
                    end,
                }
            end,
        }
        state.savedLayout = options.savedLayout
        state.saveExtract = options.saveExtract

        local defaultBook = object("W_PDABookView_C Default__W_PDABookView_C")
        state.env.FindAllOf = function(class)
            if not state.onGameThread then state.violations = state.violations + 1 end
            if class == "W_PDABookView_C" then
                state.findCount = state.findCount + 1
                return { defaultBook, state.book }
            end
            return nil
        end

        local mediator = object("Default__CppMediator")
        mediator.GetItemsCountInInventory = function(_, pawn, sid)
            assert(pawn == state.controller.Pawn, "Counts were not read for the player pawn")
            state.countReads = state.countReads + 1
            if state.countFailure then return nil end
            return state.inventory[sid] or 0
        end
        local library = object("WidgetLibrary")
        local itemInfoClass = object("W_ItemInfo_C")
        state.itemInfos = {}
        library.Create = function(_, _, class)
            -- The vanilla item popup: named parts the codex fills, outside the text widget count.
            -- Most of W_ItemInfo's parts aren't Blueprint variables, so these are only reachable
            -- by walking its widget tree.
            if class == itemInfoClass then
                local popup = widget()
                popup.GetDesiredSize = function() return { X = 400, Y = 300 } end
                for _, name in ipairs({ "AmmoTypeBox", "AmmoTypeRichText", "DurabilityOverlay", "EquipmentMarkOverlay", "FittingWeaponsBox",
                    "FittingWeaponsRichText", "HeaderText", "ItemDescription", "OneItemWeight", "Price", "Weight" }) do
                    popup[name] = widget()
                end
                local function treeNode(name, children)
                    local node = widget()
                    node.children = children or {}
                    node.GetChildAt = function(self, index) return self.children[index + 1] end
                    node.GetChildrenCount = function(self) return #self.children end
                    node.GetFName = function() return { ToString = function() return name end } end
                    popup[name .. "Node"] = node
                    return node
                end
                popup.WidgetTree = { RootWidget = treeNode("Root", { treeNode("InfoBox", { treeNode("WeaponInfoBox"), treeNode("ItemStatValueBox") }) }) }
                state.itemInfos[#state.itemInfos + 1] = popup
                return popup
            end
            local created = widget()
            state.created[#state.created + 1] = created
            return created
        end
        local layout = object("LayoutLibrary")
        layout.GetViewportScale = function() return 2 end
        layout.GetViewportSize = function() return { X = 3840, Y = 2160 } end
        layout.GetMousePositionOnPlatform = function() return state.mouse or { X = 300, Y = 200 } end
        local textLibrary = object("Default__KismetTextLibrary")
        textLibrary.FindTextInLocalizationTable = function(_, namespace, key, outText, source)
            assert(state.onGameThread and namespace == "ST_S2BaseGameLocalization" and source == "")
            local text = state.localized[key]
            if not text then return false end
            outText.OutText = { ToString = function() return text end }
            return true
        end
        local internationalization = object("Default__KismetInternationalizationLibrary")
        internationalization.GetCurrentCulture = function() return state.culture end
        local borderClass = object("Border")
        local horizontalBoxClass = object("HorizontalBox")
        local imageClass = object("Image")
        local overlayClass = object("Overlay")
        local scrollBoxClass = object("ScrollBox")
        local sizeBoxClass = object("SizeBox")
        local spacerClass = object("Spacer")
        local textClass = object("W_Text_C")
        local akStatics = object("Default__AkGameplayStatics")
        akStatics.PostEventAtLocation = function(_, event, location, orientation, context)
            assert(state.onGameThread, "Sound posted outside the game thread")
            assert(location.Z == 3 and orientation.Yaw == 0 and context == state.controller.Pawn, "Sound was not posted at the player")
            state.sounds[#state.sounds + 1] = event:GetFullName():match("([^.]+)$")
            return 1
        end
        state.wheels = {}

        local function panel(name)
            local result = object(name)
            result.children = {}
            result.AddChild = function(self, child)
                self.children[#self.children + 1] = child
                child.parent = self
                child.slot = {
                    SetHorizontalAlignment = function(slot, value) slot.horizontal = value end,
                    SetVerticalAlignment = function(slot, value) slot.vertical = value end,
                }
                return child.slot
            end
            return result
        end

        if not options.noImages then
            state.env.StaticConstructObject = function(class, outer)
                assert(outer.RootWidget, "Widgets must be owned by the page's widget tree")
                if class == scrollBoxClass then
                    local function brush() return { DrawAs = 2, TintColor = { SpecifiedColor = { R = 1, G = 1, B = 1, A = 1 } } } end
                    local result = panel("ScrollBox")
                    result.offset = 0
                    result.GetScrollOffset = function(self) return self.offset end
                    result.GetScrollOffsetOfEnd = function() return 300 end
                    result.ScrollToStart = function(self) self.offset = 0 end
                    result.SetScrollBarVisibility = function(self, value) self.scrollBarVisibility = value end
                    result.SetScrollbarThickness = function(self, value) self.thickness = value end
                    result.SetScrollOffset = function(self, value) self.offset = value end
                    result.WidgetBarStyle = {
                        DraggedThumbImage = brush(),
                        HoveredThumbImage = brush(),
                        NormalThumbImage = brush(),
                        VerticalBackgroundImage = brush(),
                    }
                    result.WidgetStyle = { BottomShadowBrush = brush(), TopShadowBrush = brush() }
                    state.wheels[#state.wheels + 1] = result
                    return result
                elseif class == sizeBoxClass then
                    local result = panel("SizeBox")
                    result.SetHeightOverride = function(self, value) self.height = value end
                    result.SetMaxDesiredHeight = function(self, value) self.maxHeight = value end
                    result.SetWidthOverride = function(self, value) self.width = value end
                    return result
                elseif class == horizontalBoxClass then
                    local result = panel("HorizontalBox")
                    result.SetRenderOpacity = function(self, value) self.renderOpacity = value end
                    return result
                elseif class == borderClass then
                    local result = panel("Border")
                    result.SetBrushColor = function(self, value) self.color = value end
                    result.SetContent = function(self, child) return self:AddChild(child) end
                    result.SetPadding = function(self, value) self.padding = value end
                    return result
                elseif class == spacerClass then
                    local result = object("Spacer")
                    result.SetSize = function(self, value) self.size = value end
                    return result
                elseif class == overlayClass then
                    local result = object("Overlay")
                    result.children = {}
                    result.AddChildToOverlay = function(self, child)
                        self.children[#self.children + 1] = child
                        child.parent = self
                        child.slot = {
                            SetHorizontalAlignment = function(slot, value) slot.horizontal = value end,
                            SetPadding = function(slot, value) slot.padding = value end,
                            SetVerticalAlignment = function(slot, value) slot.vertical = value end,
                        }
                        return child.slot
                    end
                    state.overlays = state.overlays or {}
                    state.overlays[#state.overlays + 1] = result
                    return result
                end
                assert(class == imageClass, "Unexpected widget class")
                local result = object("Image")
                result.SetBrushResourceObject = function(self, value) self.brush = value end
                result.SetColorAndOpacity = function(self, value) self.color = value end
                result.SetRenderScale = function(self, value) self.renderScale = value end
                -- The game's UImage has no SetBrushSize; the size lives in the Brush struct.
                result.Brush = { ImageSize = { X = 32, Y = 32 } }
                result.SetDesiredSizeOverride = function() end
                state.images[#state.images + 1] = result
                return result
            end
        end

        state.env.LoadAsset = function(path)
            assert(state.onGameThread, "LoadAsset outside the game thread")
            return path == codexIcon and texture(64, 32) or nil
        end
        state.env.StaticFindObject = function(path)
            if not state.onGameThread then state.violations = state.violations + 1 end
            if path == "/Script/Stalker2.Default__CppMediator" then return mediator end
            if path == "/Script/UMG.Default__WidgetBlueprintLibrary" then return library end
            if path == "/Script/UMG.Default__WidgetLayoutLibrary" then return layout end
            if path == "/Script/UMG.Border" then return borderClass end
            if path == "/Script/UMG.HorizontalBox" then return horizontalBoxClass end
            if path == "/Script/UMG.Image" then return imageClass end
            if path == "/Script/UMG.Overlay" then return overlayClass end
            if path == "/Script/UMG.ScrollBox" then return scrollBoxClass end
            if path == "/Script/UMG.SizeBox" then return sizeBoxClass end
            if path == "/Script/UMG.Spacer" then return spacerClass end
            if path == "/Game/GameLite/FPS_Game/UIRemaster/CommonWidgets/W_Text.W_Text_C" then return textClass end
            if path == "/Script/AkAudio.Default__AkGameplayStatics" then return akStatics end
            if path == "/Script/Engine.Default__KismetTextLibrary" then return textLibrary end
            if path == "/Script/Engine.Default__KismetInternationalizationLibrary" then return internationalization end
            if path:find("^/Game/_STALKER2/Audio/WwiseAudio/Events/UI/") then return object(path) end
            if path == "/Game/GameLite/FPS_Game/UIRemaster/Inventory/W_ItemInfo.W_ItemInfo_C" then return itemInfoClass end
            if path:find("^/Game/GameLite/FPS_Game/UIRemaster/UITextures/PDA/") then return texture(32, 32) end
            return nil
        end
    end)
end

local function codexLogCount(state, text)
    local count = 0

    for _, message in ipairs(state.logs) do
        if message:find(text, 1, true) then count = count + 1 end
    end

    return count
end

local function codexLogged(state, text)
    return codexLogCount(state, text) > 0
end

-- Fallback widgets are created as header, detail, one per tab, then one per visible row.
local function codexWidgets(state, first)
    first = first or 1
    local created = state.created
    return {
        detail = created[first + 1],
        header = created[first],
        rows = { table.unpack(created, first + 4, first + 9) },
        tabs = { created[first + 2], created[first + 3] },
    }
end

-- Archive texts: selected + idle label per tab, name + subtitle + section header per row, title,
-- subtitle, body, status, controls.
-- Archive images: 7 frame pieces, left cap + middle + right cap per tab, hover + selected +
-- section band + icon per row, icon box, icon, divider, picture.
local function codexPageWidgets(state, firstText, firstImage)
    local texts, images = state.created, state.images
    local page = { rows = {}, tabs = {} }

    for index = 1, 2 do
        local label, cap = firstText + 2 * (index - 1), firstImage + 4 + 3 * index
        page.tabs[index] = {
            background = images[cap + 1],
            idleLabel = texts[label + 1],
            label = texts[label],
            leftCap = images[cap],
            rightCap = images[cap + 2],
        }
    end

    for row = 1, 6 do
        local text, image = firstText + 1 + 3 * row, firstImage + 9 + 4 * row
        page.rows[row] = {
            band = images[image + 2],
            header = texts[text + 2],
            hover = images[image],
            icon = images[image + 3],
            name = texts[text],
            selected = images[image + 1],
            subtitle = texts[text + 1],
        }
    end

    page.title, page.subtitle, page.body = texts[firstText + 22], texts[firstText + 23], texts[firstText + 24]
    page.status, page.controls = texts[firstText + 25], texts[firstText + 26]
    page.iconBox, page.icon, page.divider = images[firstImage + 37], images[firstImage + 38], images[firstImage + 39]
    page.picture = images[firstImage + 40]
    return page
end

-- Selected tabs use W_PDAUpgradesButton's light ButtonCollorDisable, in linear colour.
local function isSelectedTab(tab)
    local tinted = tab.background.color.R > 0.5 and tab.leftCap.color.R > 0.5 and tab.rightCap.color.R > 0.5
    return tinted and tab.label.visibility == 3 and tab.idleLabel.visibility == 1
end

local function isIdleTab(tab)
    local tinted = tab.background.color.R < 0.05 and tab.leftCap.color.R < 0.05 and tab.rightCap.color.R < 0.05
    return tinted and tab.label.visibility == 1 and tab.idleLabel.visibility == 3
end

local function takeSounds(state)
    local sounds = table.concat(state.sounds, ",")
    state.sounds = {}
    return sounds
end

local codex = codexFixture({ ArchiveDetailColumns = 24, ArchiveDetailLines = 6, ArchiveRows = 6, DetailColumns = 24, VisibleRows = 6 })
local function codexPoll() codex:run(codex.timers[1].callback) end
local function codexPress(key, times)
    for _ = 1, times or 1 do codex.bindings[key]() end
end

assert(#codex.timers == 2 and codex.timers[1].delay == 100 and codex.timers[2].delay == 33)
assert(codexLogged(codex, "2 tabs, 9 entries; PDA Archive tab, or Ctrl+E as a fallback"))
assert(codexLogged(codex, "invalid codex entry Artifacts[9]"))
assert(codex.bindings["CONTROL+E"] and codex.bindings.LEFT_MOUSE_BUTTON and not codex.bindings.E)
codexPress("CONTROL+E")
codexPress("DOWN_ARROW")
codexPress("LEFT_MOUSE_BUTTON")
assert(codex.violations == 0 and #codex.created == 0, "Key callbacks must only queue intents")
codexPoll()
assert(#codex.created == 0 and codexLogged(codex, "open the PDA first"), "Codex opened without a visible PDA")
assert(codex.book.button.visibility == 1, "Archive button was shown while the PDA was closed")

codex.pdaVisible = true
codexPoll()
assert(#codex.created == 27 and #codex.images == 43 and codexLogged(codex, "added to the PDA Archive tab"), "Codex did not claim the Archive tab")
assert(codexLogged(codex, "text language uk: "), "Codex text was not localized on the game thread")
local codexPage = codexPageWidgets(codex, 1, 1)
assert(#codex.book.root.children == 77 and codex.book.placeholder.visibility == 1, "Placeholder was not replaced")
assert(codex.book.button.visibility == 0 and codex.book.button.enabled == true, "Archive button was not shown")
assert(codexPage.tabs[1].label.text == "Artifacts" and codexPage.tabs[1].label.TextSettings.FontStyleId:ToString() == "PDACurrQuestBtn")
assert(codexPage.tabs[1].idleLabel.text == "Artifacts" and codexPage.tabs[1].idleLabel.TextSettings.FontStyleId:ToString() == "PDAQuestDetails")
assert(codexPage.tabs[1].label.renderScale.X == 14 / 15 and codexPage.tabs[1].idleLabel.renderScale.Y == 14 / 17, "Tab labels were not scaled to one smaller size")
assert(codex.wheels[1].WidgetStyle.TopShadowBrush.DrawAs == 0 and codex.wheels[1].WidgetStyle.BottomShadowBrush.DrawAs == 0, "Row catchers band the list with edge shadows")
assert(codexPage.title.TextSettings.FontStyleId:ToString() == "PDAQuestDetailsNameMain" and codexPage.title.bEnableStyleManager == true)
assert(codexPage.tabs[1].background.visibility == 0 and codexPage.tabs[1].label.visibility == 3, "Tab backgrounds must take the clicks")
assert(codexPage.rows[1].hover.visibility == 3 and codexPage.rows[1].name.visibility == 3, "Row wheel catchers must take the clicks")
-- Tabs are W_PDAUpgradesButton's rounded T_button_side caps around a tinted middle, label centred.
assert(codexPage.tabs[2].leftCap.slot.padding.Left == 264 and codexPage.tabs[2].leftCap.brush and codexPage.tabs[2].leftCap.Brush.ImageSize.X == 5)
assert(codexPage.tabs[2].background.slot.padding.Left == 269 and codexPage.tabs[2].background.Brush.ImageSize.X == 222)
assert(codexPage.tabs[2].rightCap.slot.padding.Left == 491 and codexPage.tabs[2].rightCap.renderScale.X == -1)
local codexTabBox = codexPage.tabs[2].label.parent
assert(codexTabBox.width == 232 and codexTabBox.height == 50 and codexTabBox.slot.padding.Left == 264 and codexTabBox.visibility == 4)
assert(codexPage.tabs[2].label.slot.horizontal == 2 and codexPage.tabs[2].label.slot.vertical == 2, "Tab labels were not centred")
assert(codexPage.rows[2].hover.slot.padding.Top == 162 and codexPage.rows[2].name.slot.padding.Top == 166 and codexPage.rows[2].name.slot.padding.Left == 94)
assert(codexPage.divider.brush and codexPage.divider.slot.horizontal == 0 and codexPage.body.clipping == 1 and codexPage.body.autoWrap == true)
-- The body scrolls in a W_PDANotesDetails-style ScrollBox: thin flat thumb, no edge shadows.
local codexDetailScroll = codex.wheels[7]
assert(codexPage.body.parent == codexDetailScroll and codexDetailScroll.visibility == 0 and codexDetailScroll.ConsumeMouseWheel == 1)
assert(codexDetailScroll.parent.width == 700 and codexDetailScroll.parent.maxHeight == 1 and codexDetailScroll.parent.slot.padding.Left == 544)
assert(codexDetailScroll.AllowOverscroll == false and codexDetailScroll.thickness.X == 3)
assert(codexDetailScroll.WidgetBarStyle.NormalThumbImage.DrawAs == 3 and codexDetailScroll.WidgetBarStyle.NormalThumbImage.TintColor.SpecifiedColor.A == 0.5)
assert(codexDetailScroll.WidgetBarStyle.DraggedThumbImage.TintColor.SpecifiedColor.A == 1 and codexDetailScroll.WidgetStyle.TopShadowBrush.DrawAs == 0)
assert(codexPage.picture.visibility == 1, "The picture showed before any entry")
assert(codexPage.title.text == nil and codex.countReads == 0, "Codex rendered while its tab was inactive")
assert(codexPage.title.layer == nil, "Archive widgets were added to the viewport")

codex.book.button.visibility, codex.book.button.enabled = 1, false
codexPoll()
assert(codex.book.button.visibility == 0 and codex.book.button.enabled == true, "Archive button was not re-shown")
codexPress("DOWN_ARROW")
codexPoll()
assert(codexPage.title.text == nil, "Navigation acted while the Archive tab was inactive")

codex.activePage = 6
codexPoll()
assert(codexPage.status.text == "Artifacts     1-6 of 8   |   owning 1 of 8" and codexPage.controls.text:find("Q/E: PDA pages", 1, true))
assert(isSelectedTab(codexPage.tabs[1]) and isIdleTab(codexPage.tabs[2]), "Tabs were not styled like the Upgrades buttons")
assert(takeSounds(codex) == "", "Opening the Archive tab played a navigation sound")
assert(codexPage.rows[1].name.text == "Artifact 1" and codexPage.rows[1].subtitle.text == "Thermal")
assert(codexPage.rows[1].band.visibility == 1 and codexPage.rows[1].header.text == "", "An entry row showed a section header")
assert(codexPage.rows[2].subtitle.text == "Owned x3  |  Thermal")
assert(codexPage.rows[1].selected.visibility == 3 and codexPage.rows[2].selected.visibility == 1)
assert(codexPage.title.text == "Artifact 1" and codexPage.subtitle.text == "Artifacts")
assert(codexPage.body.text:find("^Anomaly: Thermal\nCarried: 0\nIn stash: unknown\n\nEffects:\n%- Radiation %+1\n") and not codexPage.body.text:find("for more", 1, true), "The scroll panel did not take the whole body")
assert(codexPage.controls.text == "Click, wheel or arrows: browse     PgUp/PgDn: page     Q/E: PDA pages")
assert(codexPage.picture.visibility == 3 and codexPage.picture.Brush.ImageSize.X == 520 and codexPage.picture.Brush.ImageSize.Y == 260)
assert(codexPage.picture.slot.padding.Left == 1268 and codexPage.picture.slot.padding.Top == 220, "The picture did not sit beside the text")
assert(codexDetailScroll.parent.slot.padding.Top == 185 and codexPage.icon.color.R == 1, "Unmasked icons were tinted")
assert(codexPage.rows[1].icon.visibility == 3 and codexPage.rows[1].icon.Brush.ImageSize.X == 64 and codexPage.rows[1].icon.slot.padding.Top == 114)
assert(codexPage.rows[2].icon.visibility == 1 and codexLogCount(codex, "texture unavailable: /Game/Missing.Missing") == 1)
assert(codexPage.icon.Brush.ImageSize.X == 128 and codexPage.icon.Brush.ImageSize.Y == 64 and codexPage.icon.slot.padding.Top == 57)
assert(codexPage.iconBox.visibility == 3 and codexPage.title.slot.padding.Left == 696, "Title did not make room for the icon")
local codexReads = codex.countReads
codexPoll()
assert(codex.countReads == codexReads, "Counts were re-read before RefreshSeconds elapsed")

local codexRowWheels = {}
for row = 1, 6 do codexRowWheels[row] = codex.wheels[row] end
assert(codexRowWheels[1].offset == 2000 and codexRowWheels[1].ConsumeMouseWheel == 1 and codexRowWheels[1].visibility == 0)
assert(codexRowWheels[2].parent.width == 505 and codexRowWheels[2].parent.height == 64 and codexRowWheels[2].parent.slot.padding.Top == 162)
codexRowWheels[3].offset = 2032
codexPoll()
assert(codexPage.status.text:find("3-8 of 8", 1, true) and codexPage.title.text == "Artifact 1", "Wheel did not scroll the list window")
assert(codexRowWheels[3].offset == 2000, "Wheel catcher was not re-armed")
assert(takeSounds(codex) == "", "List wheel played a sound; Upgrades scrolling is silent")
codexRowWheels[1].offset = 0
codexPoll()
assert(codexPage.status.text:find("3-8 of 8", 1, true) and codexRowWheels[1].offset == 2000, "A layout reset was read as wheel input")
assert(takeSounds(codex) == "", "A layout reset played a sound")
-- The detail panel scrolls natively; refreshes of the same entry keep the reader's place.
codexRowWheels[1].offset = 1968
codexDetailScroll.offset = 120
codexPoll()
assert(codexPage.status.text:find("1-6 of 8", 1, true) and codexDetailScroll.offset == 120, "Wheel did not scroll back or the detail lost its place")
assert(takeSounds(codex) == "", "Detail wheel played a sound; Upgrades scrolling is silent")

codexPress("DOWN_ARROW", 6)
codexPoll()
assert(takeSounds(codex) == "SFX_UI_Upgrade_Switch", "Selection change did not play the Upgrades select sound once")
assert(codexPage.status.text:find("2-7 of 8", 1, true) and codexPage.rows[1].name.text == "Artifact 2")
assert(codexPage.rows[6].selected.visibility == 3 and codexPage.rows[1].selected.visibility == 1 and codexPage.title.text == "Artifact 7")
codexPress("PAGE_DOWN")
codexPoll()
assert(codexPage.status.text:find("3-8 of 8", 1, true) and codexPage.rows[6].name.text == "Artifact 8")
codexPress("PAGE_UP")
codexPoll()
assert(codexPage.status.text:find("2-7 of 8", 1, true) and codexPage.body.text:find("Carried: 3", 1, true))
assert(codexPage.subtitle.text == "Artifacts  |  Owned: 3" and codexPage.iconBox.visibility == 1)
assert(codexPage.title.slot.padding.Left == 544, "Title kept the icon gap for an entry without an icon")
assert(codexPage.picture.visibility == 1, "An entry without a render kept the last picture")
assert(codexLogCount(codex, "texture unavailable: /Game/Missing.Missing") == 1, "A missing texture was retried")

-- Slate marks the whole hit path hovered, so the catcher's SizeBox alone also counts.
codexRowWheels[3].parent.hovered = true
codexPoll()
assert(codexPage.rows[3].hover.color.A == 0.6, "Hovered row was not highlighted")
codexPress("LEFT_MOUSE_BUTTON")
codexPoll()
codexRowWheels[3].parent.hovered = false
codexPoll()
assert(codexPage.title.text == "Artifact 4" and codexPage.rows[3].selected.visibility == 3, "Row click did not select")
assert(codexPage.rows[3].hover.color.A == 0, "Row highlight outlived the hover")
codexPress("LEFT_MOUSE_BUTTON")
codexPoll()
assert(codexPage.title.text == "Artifact 4", "A click outside the codex changed the selection")
codexRowWheels[2].hovered = true
codexPoll()
codexRowWheels[2].hovered = false
codexPress("LEFT_MOUSE_BUTTON")
codexPoll()
assert(codexPage.title.text == "Artifact 3", "A press that cleared the hover lost the click")
codexRowWheels[3].hovered = true
codexPoll()
codexRowWheels[3].hovered = false
codex.activePage = 2
codexPoll()
codex.activePage = 6
codexPress("LEFT_MOUSE_BUTTON")
codexPoll()
assert(codexPage.title.text == "Artifact 3", "A hover from before leaving the Archive tab caught a later click")
assert(codexLogged(codex, "click matched no tab or row (cursor 300,200; hover root=0 detail=0 grid=0 layer=0 cells=0 | 0 layer=0 cells=0 tabs=00 rowWheels=000000 rowBoxes=000000 rowImages=000000)"), "A missed click was not logged with its hover report")
codexPress("DOWN_ARROW", 3)
codexPress("UP_ARROW", 2)

codexDetailScroll.offset = 90
codexPress("UP_ARROW", 3)
codexPoll()
assert(codexPage.title.text == "Artifact 1" and codexDetailScroll.offset == 0, "A new entry did not start at the top")
codexPress("OEM_SIX")
codexPoll()
assert(codexDetailScroll.offset == 240 and codexPage.body.text:find("^Anomaly: Thermal\n"), "] did not scroll the panel")
codexPress("OEM_SIX")
codexPoll()
assert(codexDetailScroll.offset == 300, "] scrolled past the end")
codexPress("OEM_FOUR")
codexPoll()
assert(codexDetailScroll.offset == 60, "[ did not scroll back")
takeSounds(codex)

codexPage.tabs[2].background.hovered = true
codexPress("LEFT_MOUSE_BUTTON")
codexReads = codex.countReads
codexPoll()
codexPage.tabs[2].background.hovered = false
assert(isSelectedTab(codexPage.tabs[2]) and isIdleTab(codexPage.tabs[1]), "Tab click did not switch")
assert(takeSounds(codex) == "SFX_PDA_JournalTabSwitch", "Tab click did not play only the tab switch sound")
assert(codexPage.status.text == "Factions     1-1 of 1" and codex.countReads == codexReads)
assert(codexPage.body.text == "Freedom fights for the\nZone.\n\nStarting standing: Enemy\n\nStance toward others:\n- Duty: Enemy\n- Monolith: Enemy of\n  everyone", "Lore did not lead the faction detail")
assert(codexPage.title.text == "Svoboda" and codexPage.rows[1].name.text == "Svoboda", "Faction name was not localized")
assert(codexPage.rows[2].name.text == "" and codexPage.rows[2].subtitle.text == "")
-- Faction badges are white masks, tinted like the game's own badge art.
assert(codexPage.rows[1].icon.visibility == 3 and codexPage.rows[1].icon.color.R < 1 and codexPage.icon.color.R < 1, "Badges were not tinted")
assert(codexPage.iconBox.visibility == 3 and codexPage.picture.visibility == 1)
codexRowWheels[2].hovered = true
codexPoll()
codexRowWheels[2].hovered = false
assert(codexPage.rows[2].hover.color.A == 0, "An empty row was highlighted")
codexPress("RIGHT_ARROW")
codex.inventory.Art1 = 1
codexReads = codex.countReads
codexPoll()
-- Every tab reads from one shared snapshot, so switching tabs doesn't re-read the inventory.
assert(isSelectedTab(codexPage.tabs[1]) and codexPage.rows[1].subtitle.text == "Thermal" and codex.countReads == codexReads)
codex.now = codex.now + 2
codexPoll()
assert(codexPage.rows[1].subtitle.text == "Owned x1  |  Thermal", "Counts did not refresh after RefreshSeconds")
codex.inventory.Art1 = 2
codex.now = codex.now + 1
codexPoll()
assert(codexPage.rows[1].subtitle.text == "Owned x1  |  Thermal", "Counts refreshed before RefreshSeconds")
codex.now = codex.now + 1
codexPoll()
assert(codexPage.rows[1].subtitle.text == "Owned x2  |  Thermal", "Counts did not refresh after RefreshSeconds")

codex.countFailure = true
codex.now = codex.now + 2
codexPoll()
assert(codexPage.status.text:find("item counts unavailable", 1, true) and codexPage.body.text:find("Carried: unknown", 1, true))
assert(codexLogged(codex, "inventory ERROR: unexpected count for Art1: nil"))
codex.countFailure = false
codex.now = codex.now + 2
codexPoll()
assert(codexPage.status.text:find("owning 2 of 8", 1, true), "Counts did not recover after a failed read")

for index = #codex.logs, 1, -1 do
    if codex.logs[index]:find("inventory ERROR", 1, true) then table.remove(codex.logs, index) end
end

codexPress("CONTROL+E")
codexPoll()
assert(#codex.created == 27 and codexLogged(codex, "Ctrl+E is only the fallback"), "Ctrl+E opened a second codex")
codex.pdaVisible = false
codexPoll()
assert(not codexPage.title.removed, "Archive page widgets were removed when the PDA closed")

codex.pdaVisible = true
codex.created[5]:RemoveFromParent()
codex.created[5].destroyed = true
codexPoll()
assert(codexPage.title.removed and codexPage.rows[1].hover.removed and codexLogCount(codex, "will re-add them") == 1)
codex.now = codex.now + 1
codexPoll()
assert(#codex.created == 54 and #codex.book.root.children == 77, "Codex did not re-add destroyed Archive widgets")

local oldBook = codex.book
codex.book = codex.makeBook("/Game/PDA2")
codex.notify(codex.book)
oldBook.BestiaryPage.destroyed = true
codexPoll()
assert(codexLogCount(codex, "will re-add them") == 2, "Lost Archive page was not released")
assert(#codex.created == 81 and #codex.images == 129 and #codex.book.root.children == 77, "Codex did not claim the new PDA's Archive tab")
codex:check()

local plainCodex = codexFixture({ ArchiveRows = 6, VisibleRows = 6 }, nil, { noImages = true })
plainCodex.pdaVisible, plainCodex.activePage = true, 6
plainCodex:run(plainCodex.timers[1].callback)
assert(#plainCodex.created == 27 and #plainCodex.images == 0 and codexLogged(plainCodex, "Archive images unavailable"))
assert(codexLogged(plainCodex, "centred labels unavailable") and plainCodex.created[1].slot.padding.Left == 18, "Labels did not fall back to a left inset")
assert(plainCodex.created[1].visibility == 0 and plainCodex.created[2].visibility == 1, "Text-only tabs did not show only the selected label")
assert(plainCodex.created[8].visibility == 0 and plainCodex.created[9].visibility == 3)
plainCodex.created[8].hovered = true
plainCodex.bindings.LEFT_MOUSE_BUTTON()
plainCodex:run(plainCodex.timers[1].callback)
assert(plainCodex.created[23].text == "Artifact 2", "Text-only rows did not take clicks")
plainCodex:check()

-- A grouped tab on the page: headers are bands with labels, and picking up an entry regroups the
-- list without moving the selection or playing a sound.
codexData.tabs[1].groupCollected = true
local groupedCodex = codexFixture({ ArchiveDetailColumns = 24, ArchiveDetailLines = 6, ArchiveRows = 6, DetailColumns = 24, VisibleRows = 6 })
codexData.tabs[1].groupCollected = nil
groupedCodex.pdaVisible, groupedCodex.activePage = true, 6
groupedCodex:run(groupedCodex.timers[1].callback)
local groupedPage = codexPageWidgets(groupedCodex, 1, 1)
assert(groupedPage.rows[1].header.text == "COLLECTED 1 / 8" and groupedPage.rows[1].band.visibility == 3 and groupedPage.rows[1].name.text == "")
assert(groupedPage.rows[2].name.text == "Artifact 2" and groupedPage.rows[2].selected.visibility == 3, "Grouping did not select the first collected entry")
assert(groupedPage.rows[3].header.text == "NOT YET FOUND 7" and groupedPage.rows[4].name.text == "Artifact 1")
assert(groupedPage.status.text == "Artifacts     collected 1 of 8" and groupedPage.subtitle.text == "Artifacts  |  Collected")
assert(codexLogged(groupedCodex, "Artifacts: collected 1 of 8 (compare with PDA Statistics)"))
groupedCodex.bindings.DOWN_ARROW()
groupedCodex:run(groupedCodex.timers[1].callback)
assert(groupedPage.title.text == "Artifact 1" and groupedPage.subtitle.text == "Artifacts  |  Not found yet", "Down did not skip the header")
takeSounds(groupedCodex)
groupedCodex.inventory.Art5 = 1
groupedCodex.now = groupedCodex.now + 60
groupedCodex:run(groupedCodex.timers[1].callback)
assert(groupedPage.rows[1].header.text == "COLLECTED 2 / 8" and groupedPage.rows[3].name.text == "Artifact 5", "Picking up an entry did not regroup")
assert(groupedPage.title.text == "Artifact 1" and groupedPage.rows[5].selected.visibility == 3, "Regrouping moved the selection")
assert(takeSounds(groupedCodex) == "", "Regrouping played a navigation sound")
groupedCodex:check()

local foreignCodex = codexFixture({ VisibleRows = 6 }, "button")
local function foreignPoll() foreignCodex:run(foreignCodex.timers[1].callback) end
foreignCodex.pdaVisible = true
foreignPoll()
foreignPoll()
assert(#foreignCodex.created == 0 and #foreignCodex.book.root.children == 1, "Codex took an Archive tab owned by another mod")
assert(codexLogCount(foreignCodex, "already shown by another mod; ZoneCodex stays on Ctrl+E instead") == 1)
foreignCodex.bindings["CONTROL+E"]()
foreignPoll()
local codexViewport = codexWidgets(foreignCodex)
assert(#foreignCodex.created == 10 and codexViewport.header.layer == 1000, "Ctrl+E fallback did not open")
assert(codexViewport.header.visibility == 4 and codexViewport.tabs[1].visibility == 4 and codexViewport.rows[1].visibility == 4)
assert(codexViewport.header.position.X == 260 and codexViewport.header.position.Y == 424)
assert(codexViewport.rows[1].position.X == 504 and codexViewport.rows[1].position.Y == 500 and codexViewport.rows[1].size.X == 400)
assert(codexViewport.detail.position.X == 928 and codexViewport.header.text:find("Ctrl+E close", 1, true))
assert(codexViewport.header.text:find("^ZONE CODEX   |   Artifacts   |   1%-6 of 8   |   owning 1 of 8\n"))
assert(codexViewport.tabs[1].text == "> Artifacts" and codexViewport.rows[2].text == "   Artifact 2  x3")
assert(codexViewport.detail.text == "Artifact 1\n\nAnomaly: Thermal\nCarried: 0\nIn stash: unknown\n...  ] for more", codexViewport.detail.text)
codexViewport.rows[2].hovered = true
foreignCodex.bindings.LEFT_MOUSE_BUTTON()
foreignPoll()
assert(codexViewport.rows[1].text == "> Artifact 1", "Viewport fallback took a click")
foreignCodex.bindings.DOWN_ARROW()
foreignPoll()
assert(codexViewport.rows[2].text == "> Artifact 2  x3", "Viewport fallback did not navigate")
foreignCodex.pdaVisible = false
foreignPoll()
assert(codexViewport.header.removed and codexViewport.rows[6].removed and codexLogged(foreignCodex, "closed: PDA closed"))
foreignCodex.pdaVisible = true
foreignCodex.bindings["CONTROL+E"]()
foreignPoll()
assert(#foreignCodex.created == 20, "Fallback did not reopen")
foreignCodex.created[15].destroyed = true
foreignPoll()
assert(codexLogged(foreignCodex, "codex widgets were destroyed"), "Destroyed widgets did not close the codex")
foreignCodex.bindings["CONTROL+E"]()
foreignPoll()
assert(#foreignCodex.created == 30)
foreignCodex.bindings["CONTROL+E"]()
foreignPoll()
assert(foreignCodex.created[21].removed and foreignCodex.created[30].removed, "Ctrl+E did not close the fallback")
foreignCodex:check()

local filledCodex = codexFixture({ VisibleRows = 6 }, "page")
filledCodex.pdaVisible = true
filledCodex:run(filledCodex.timers[1].callback)
assert(#filledCodex.created == 0 and codexLogged(filledCodex, "Archive page already has content from another mod"))
assert(filledCodex.book.button.visibility == 1, "Codex showed another mod's Archive button")
filledCodex:check()

local ungatedCodex = codexFixture({ Key = "NOT_A_KEY", Modifier = "hyper", RequirePda = false, UseArchiveTab = false, VisibleRows = 6 })
assert(codexLogged(ungatedCodex, "unknown Key 'NOT_A_KEY'") and codexLogged(ungatedCodex, "unknown Modifier 'HYPER'"))
ungatedCodex.bindings["CONTROL+E"]()
ungatedCodex:run(ungatedCodex.timers[1].callback)
assert(#ungatedCodex.created == 10 and ungatedCodex.created[1].layer == 1000, "Ungated fallback did not open")
ungatedCodex.pdaVisible = true
ungatedCodex:run(ungatedCodex.timers[1].callback)
assert(#ungatedCodex.book.root.children == 1 and #ungatedCodex.created == 10, "UseArchiveTab = false still claimed the tab")
ungatedCodex:check()

local plainKeyCodex = codexFixture({ Modifier = "" })
assert(plainKeyCodex.bindings.E and codexLogged(plainKeyCodex, "or E as a fallback"), "Empty Modifier did not bind the bare key")
plainKeyCodex:check()

-- Inventory: categories of what Skif carries, each detailed as a persistent inventory grid where
-- guns and their ammo sit together and light each other up on hover.
local function inventoryItem(id, name, group, sortKey, grid)
    return { bullets = {}, description = "", facts = {}, grid = grid, group = group, icon = codexIcon, id = id, name = name, sids = { id }, sortKey = sortKey }
end
local inventoryData = {
    fallbacks = codexData.fallbacks,
    tabs = {
        {
            bulletsTitle = "Effects",
            entries = {
                inventoryItem("AK74", "AKM-74", "Weapons & Ammo", "01", { caliber = "A545", height = 2, iconLayers = { codexIcon }, stack = 1, width = 5 }),
                inventoryItem("Ammo545", "Ammo 5.45", "Weapons & Ammo", "01", { caliber = "A545", height = 1, stack = 900, width = 2 }),
                inventoryItem("Ammo9", "Ammo 9x18", "Weapons & Ammo", "01", { caliber = "A9x18", height = 1, stack = 50, width = 2 }),
                inventoryItem("PM", "PM", "Weapons & Ammo", "01", { caliber = "A9x18", height = 2, iconLayers = { "/Game/Missing" }, stack = 1, width = 3 }),
                inventoryItem("F1", "F1 Grenade", "Weapons & Ammo", "01", { caliber = "", height = 1, pane = 2, stack = 10, width = 1 }),
                inventoryItem("Medkit", "Medkit", "Consumables", "06", { caliber = "", height = 1, stack = 10, width = 1 }),
                inventoryItem("Vodka", "Vodka", "Consumables", "06", { caliber = "", height = 1, stack = 10, width = 1 }),
            },
            groupOwned = true,
            id = "inventory",
            title = "Inventory",
        },
        codexData.tabs[2],
    },
}
local inventoryConfig = { ArchiveDetailColumns = 24, ArchiveDetailLines = 6, ArchiveRows = 6, DetailColumns = 24, VisibleRows = 6 }
local inventoryCodex = codexFixture(inventoryConfig, nil, { data = inventoryData })
local function inventoryPoll() inventoryCodex:run(inventoryCodex.timers[1].callback) end
inventoryCodex.inventory = { AK74 = 2, Ammo545 = 950, Ammo9 = 30, F1 = 3, Medkit = 3, PM = 1 }
inventoryCodex.pdaVisible, inventoryCodex.activePage = true, 6
inventoryPoll()
local inventoryPage = codexPageWidgets(inventoryCodex, 1, 1)
local gridOverlay = assert(inventoryCodex.overlays and inventoryCodex.overlays[1], "The inventory grid was not built")
local gridBox = gridOverlay.parent.parent
assert(inventoryPage.rows[1].name.text == "Weapons & Ammo" and inventoryPage.rows[2].name.text == "Consumables" and inventoryPage.rows[3].name.text == "")
assert(inventoryPage.status.text:find("owning 6 kinds", 1, true), "Inventory status did not count kinds: " .. inventoryPage.status.text)
assert(inventoryPage.subtitle.text == "Inventory  |  5 kinds  |  986 items", "Category subtitle: " .. inventoryPage.subtitle.text)

-- Inventory categories list as plain text rows, without icons.
assert(inventoryPage.rows[1].icon.visibility == 1 and inventoryPage.rows[1].name.slot.padding.Left == 28, "Category rows kept their icons")
assert(gridBox.visibility == 4 and inventoryCodex.wheels[7].parent.visibility == 1, "The grid did not replace the body text")
-- Throwables get a 4-column side grid, so guns and ammo get the rest of the width: 14 columns.
assert(gridBox.width == 14 * 64 + 16 and gridOverlay.children[1].Brush.ImageSize.Y == 8 * 64, "Grid did not size to 14 columns and 8 rows")

-- The overlay holds the background (its gaps are the grid lines), then a layer of hit-testable
-- cell tiles, then a layer of click-through pieces: frame + icon + 4 attachment layers + count
-- plate (count + dimmed " / stashed"), in list order AK74 x2, two 5.45 stacks (900 + 50), 9x18,
-- PM, then a layer for a carried piece's landing footprint and ghost. Placement goes gun, then
-- its ammo.
local function gridPiecesOf(overlay)
    local pieces, children = {}, overlay.children[3].children
    for index = 1, #children // 7 do
        local child = 7 * (index - 1) + 1
        local countPlate = children[child + 6]
        local countRow = countPlate.children[1]
        pieces[index] = {
            count = countRow.children[1], countPlate = countPlate, countRow = countRow, frame = children[child], icon = children[child + 1],
            layers = { children[child + 2], children[child + 3], children[child + 4], children[child + 5] },
            stashed = countRow.children[2],
        }
    end
    return pieces
end
-- Tints are sRGB hex colors, as the page converts them to linear.
local function tinted(widget, hex, alpha)
    local function channel(offset)
        local srgb = tonumber(hex:sub(offset, offset + 1), 16) / 255
        return srgb <= 0.04045 and srgb / 12.92 or ((srgb + 0.055) / 1.055) ^ 2.4
    end
    local color = widget.color
    return color.A == (alpha or 1) and math.abs(color.R - channel(1)) < 1e-6 and math.abs(color.G - channel(3)) < 1e-6 and math.abs(color.B - channel(5)) < 1e-6
end
local IDLE, HOVER, MATCH = "181615", "3A3632", "583A0F"
local gridCellLayer = gridOverlay.children[2]
local gridCells = gridCellLayer.children
local gridPieces = gridPiecesOf(gridOverlay)
local function cellOf(piece) return string.format("%d,%d", (piece.frame.slot.padding.Left - 1) // 64, (piece.frame.slot.padding.Top - 1) // 64) end
local function cellIndex(column, row) return row * 14 + column + 1 end
local function hoverCell(index)
    for _, cell in ipairs(gridCells) do cell.hovered = false end
    if index then gridCells[index].hovered = true end
end
local cells = {}
for index, piece in ipairs(gridPieces) do cells[index] = cellOf(piece) end
assert(#gridPieces == 6 and #gridCells == 112, "Expected 6 pieces over 112 cells")
assert(table.concat(cells, " ") == "0,0 5,0 10,0 12,0 0,2 10,1", "Pieces were not placed gun-then-ammo: " .. table.concat(cells, " "))
local insetCell = gridCells[cellIndex(1, 1)]
assert(insetCell.slot.padding.Left == 64 + 1 and insetCell.slot.padding.Top == 64 + 1 and insetCell.Brush.ImageSize.X == 62, "Cell tiles were not evenly inset")
assert(gridCells[1].visibility == 0 and gridCellLayer.visibility == 0 and gridPieces[1].frame.visibility == 3, "Cells must take the mouse and pieces let it through")
assert(gridPieces[1].frame.Brush.ImageSize.X == 5 * 64 - 2 and gridPieces[1].frame.Brush.ImageSize.Y == 2 * 64 - 2)
assert(tinted(gridPieces[1].frame, IDLE), "An idle piece is not the opaque color a cell renders at")

-- A gun's attachment layers draw over its icon in the same box; missing textures stay hidden.
local rifleLayer, rifleIcon = gridPieces[1].layers[1], gridPieces[1].icon
assert(rifleLayer.visibility == 3 and rifleLayer.slot.padding.Left == rifleIcon.slot.padding.Left and rifleLayer.Brush.ImageSize.X == rifleIcon.Brush.ImageSize.X, "The rifle's attachment layer did not overlay its icon")
assert(gridPieces[1].layers[2].visibility == 1 and gridPieces[6].layers[1].visibility == 1 and gridPieces[3].layers[1].visibility == 1, "An absent attachment layer showed")
assert(gridPieces[1].count.text == "" and gridPieces[3].count.text == "900" and gridPieces[4].count.text == "50" and gridPieces[5].count.text == "30")
assert(gridPieces[3].stashed.visibility == 1 and gridPieces[3].countPlate.visibility == 3 and gridPieces[3].icon.color.A == 1, "A carried stack showed a stashed share or dimmed")
assert(gridPieces[1].countPlate.visibility == 1 and tinted(gridPieces[3].countPlate, "0A0908", 0.85), "Counts did not sit on a dark plate, or a single item showed one")
assert(gridPieces[1].icon.visibility == 3 and gridPieces[1].icon.Brush.ImageSize.X <= 5 * 64, "Piece icon did not fit its footprint")
assert(#gridOverlay.children[3].children == 7 * #gridPieces, "A grid piece kept an extra widget, such as the equipped mark")
assert(#inventoryCodex.layoutWrites == 1 and inventoryCodex.savedLayout:find('["PM#1"] = { 10, 1 },', 1, true), "The layout was not saved")

-- Hovering a gun lights its ammo; hovering ammo lights every gun that fires it.
hoverCell(cellIndex(11, 2))
inventoryPoll()
assert(tinted(gridPieces[6].frame, HOVER) and tinted(gridPieces[5].frame, MATCH), "The PM did not light its 9x18 ammo")
assert(tinted(gridPieces[1].frame, IDLE) and tinted(gridPieces[3].frame, IDLE), "Other calibers lit up")
hoverCell(cellIndex(11, 0))
inventoryPoll()
assert(tinted(gridPieces[1].frame, MATCH) and tinted(gridPieces[2].frame, MATCH) and tinted(gridPieces[4].frame, MATCH), "5.45 ammo did not light both rifles and its other stack")
assert(tinted(gridPieces[5].frame, IDLE) and tinted(gridPieces[6].frame, IDLE))

-- The hovered piece shows the vanilla item popup left of it, filled from the codex, once the
-- cursor has rested on it for the popup delay (2 s). It is laid out hidden while the wait runs.
local popup = assert(inventoryCodex.itemInfos[1], "The item popup was not created")
assert(#inventoryCodex.itemInfos == 1 and popup.visibility == 2 and popup.HeaderText.text == "Ammo 5.45", "The popup did not wait, filled, for the dwell")
inventoryCodex.clock = (inventoryCodex.clock or 0) + 2
inventoryPoll()
assert(popup.visibility == 3, "The popup did not show after the dwell")
assert(popup.OneItemWeight.visibility == 3 and popup.DurabilityOverlay.visibility == 1 and popup.EquipmentMarkOverlay.visibility == 1)
assert(popup.WeaponInfoBoxNode.visibility == 1 and popup.ItemStatValueBoxNode.visibility == 1, "Tree-only popup parts were not collapsed")
assert(popup.FittingWeaponsBox.visibility == 3 and popup.FittingWeaponsRichText.text == "AKM-74", "Ammo did not list the guns it fits")
assert(popup.slot.padding.Left == gridBox.slot.padding.Left + 10 * 64 - 12 - 400, "The popup was not left of the piece")
hoverCell(nil)
inventoryPoll()
assert(tinted(gridPieces[3].frame, IDLE) and tinted(gridPieces[1].frame, IDLE) and popup.visibility == 1, "Highlight or popup outlived the hover")

-- Holding the button drags a piece. Slate hover goes quiet while the button is held, so the cell
-- comes from the cursor, mapped through the grid origin hovered cells taught it (scale 2, here
-- at 1000,300). A ghost follows the cursor and the landing footprint shows where it fits; the
-- piece stays put until it lands. Releasing on a free cell moves it there and saves.
local function pointAt(column, row, slateHover)
    inventoryCodex.mouse = { X = 2 * (1000 + column * 64 + 32), Y = 2 * (300 + row * 64 + 32) }
    hoverCell(slateHover ~= false and cellIndex(column, row) or nil)
end
local writesBefore = #inventoryCodex.layoutWrites
pointAt(11, 2)
inventoryPoll()
inventoryCodex.mouseDown = true
inventoryCodex.bindings.LEFT_MOUSE_BUTTON()
inventoryPoll()
assert(inventoryCodex.sounds[#inventoryCodex.sounds] == "SFX_Inventory_Pickup_Item", "Picking up did not play the pickup sound")
assert(#inventoryCodex.timers == 2 and inventoryCodex.timers[2].delay == 33)
local dragLayer = assert(gridOverlay.children[4], "The drag layer was not built")
local landing, ghostFrame, ghostIcon = dragLayer.children[1], dragLayer.children[2], dragLayer.children[3]
pointAt(1, 6, false)
inventoryCodex:run(inventoryCodex.timers[2].callback)
assert(cellOf(gridPieces[6]) == "10,1" and tinted(gridPieces[6].frame, HOVER), "The carried PM left its cell before landing")
assert(landing.visibility == 3 and landing.slot.padding.Left == 1 and landing.slot.padding.Top == 5 * 64 + 1, "The landing footprint did not follow the cursor")
assert(landing.Brush.ImageSize.X == 3 * 64 - 2 and tinted(landing, "7A9A3A", 0.45), "A free landing was not green over the PM's footprint")
assert(ghostFrame.visibility == 3 and ghostFrame.slot.padding.Left == 1 and ghostFrame.slot.padding.Top == 5 * 64 + 1, "The ghost did not follow the cursor")
assert(ghostIcon.visibility == 3 and ghostIcon.brush == gridPieces[6].icon.brush, "The ghost did not show the PM")
inventoryCodex.mouse.X = inventoryCodex.mouse.X + 2 * 20
inventoryCodex:run(inventoryCodex.timers[2].callback)
assert(ghostFrame.slot.padding.Left == 21 and landing.slot.padding.Left == 1, "The ghost did not track the cursor within a cell")
inventoryCodex.mouse.X = inventoryCodex.mouse.X - 2 * 20
inventoryCodex.mouseDown = false
inventoryCodex:run(inventoryCodex.timers[2].callback)
assert(landing.visibility == 1 and ghostFrame.visibility == 1 and ghostIcon.visibility == 1, "The ghost or landing outlived the drop")
pointAt(1, 6)
inventoryPoll()
assert(cellOf(gridPieces[6]) == "0,5" and tinted(gridPieces[6].frame, HOVER), "The PM did not land, hovered, where it was dropped")
assert(#inventoryCodex.layoutWrites == writesBefore + 1 and inventoryCodex.savedLayout:find('["PM#1"] = { 0, 5 },', 1, true), "The drop was not saved")
assert(inventoryCodex.sounds[#inventoryCodex.sounds] == "SFX_Inventory_Place_Item", "Dropping did not play the place sound")

-- Placing is drag-only: a quick click carries nothing. Dragging onto a spot where the piece
-- collides shows red, and releasing there puts it back unsaved.
local soundsBefore = #inventoryCodex.sounds
pointAt(0, 0)
inventoryCodex.bindings.LEFT_MOUSE_BUTTON()
inventoryPoll()
assert(#inventoryCodex.timers == 2 and #inventoryCodex.sounds == soundsBefore and landing.visibility == 1, "A quick click picked a piece up")
inventoryCodex.mouseDown = true
inventoryCodex.bindings.LEFT_MOUSE_BUTTON()
inventoryPoll()
pointAt(1, 2, false)
inventoryCodex:run(inventoryCodex.timers[2].callback)
assert(cellOf(gridPieces[1]) == "0,0" and landing.slot.padding.Left == 64 + 1 and tinted(landing, "B03A2E", 0.45), "A blocked spot was not tinted red")
inventoryCodex.mouseDown = false
inventoryCodex:run(inventoryCodex.timers[2].callback)
inventoryPoll()
assert(cellOf(gridPieces[1]) == "0,0" and landing.visibility == 1 and #inventoryCodex.layoutWrites == writesBefore + 1, "A blocked drop moved or saved the rifle")
hoverCell(nil)
inventoryPoll()

-- Selling a rifle frees its cells without moving the rest; buying one back returns it there.
inventoryCodex.inventory.AK74 = 1
inventoryCodex.now = inventoryCodex.now + 2
inventoryPoll()
assert(cellOf(gridPieces[2]) == "10,0" and cellOf(gridPieces[5]) == "0,5" and gridPieces[6].frame.visibility == 1, "Pieces moved when one left")
inventoryCodex.inventory.AK74 = 2
inventoryCodex.now = inventoryCodex.now + 2
inventoryPoll()
assert(cellOf(gridPieces[2]) == "5,0" and cellOf(gridPieces[3]) == "10,0", "The rifle did not return to its remembered cell")

-- Scroll boxes never report hover in game, so cells are scanned without it. Once the cell layer
-- has been seen hovered with a cell, an unhovered layer skips the scan.
hoverCell(cellIndex(1, 6))
inventoryPoll()
assert(tinted(gridPieces[6].frame, HOVER), "A cell hover was missed without scroll hover")
gridCellLayer.hovered = true
inventoryPoll()
gridCellLayer.hovered = false
inventoryPoll()
assert(tinted(gridPieces[6].frame, IDLE), "The calibrated cell layer did not gate the scan")
hoverCell(nil)
inventoryPoll()

-- Scrolling the grid mid-drag moves the cell under a still cursor. The drop lands where the
-- footprint showed it, though Slate's hover comes back stale on release.
local gridScroll = gridOverlay.parent
gridCellLayer.hovered = true
pointAt(1, 5)
inventoryPoll()
inventoryCodex.mouseDown = true
inventoryCodex.bindings.LEFT_MOUSE_BUTTON()
inventoryPoll()
gridScroll.offset = 64
hoverCell(nil)
inventoryCodex:run(inventoryCodex.timers[2].callback)
assert(landing.slot.padding.Top == 6 * 64 + 1 and tinted(landing, "7A9A3A", 0.45), "The landing did not follow the scroll")
hoverCell(cellIndex(1, 5))
inventoryCodex.mouseDown = false
inventoryCodex:run(inventoryCodex.timers[2].callback)
inventoryPoll()
assert(cellOf(gridPieces[6]) == "0,6", "A drop after scrolling did not land where it showed: " .. cellOf(gridPieces[6]))
gridScroll.offset = nil
gridCellLayer.hovered = false
hoverCell(nil)
inventoryPoll()

-- Throwables sit in the side grid, laid out apart from guns and ammo. The popup opens on the
-- piece's left. A piece can't be dropped into the other grid.
local sideOverlay = assert(inventoryCodex.overlays[5], "The side grid was not built")
local sideBox, sideCells, sidePieces = sideOverlay.parent.parent, sideOverlay.children[2].children, gridPiecesOf(sideOverlay)
assert(sideBox.visibility == 4 and sideBox.width == 4 * 64 + 16 and #sideCells == 4 * 8, "The side grid did not show 4 columns")
assert(sideBox.slot.padding.Left == gridBox.slot.padding.Left + 14 * 64 + 16 + 24, "The side grid was not beside the main one")
assert(#sidePieces == 1 and cellOf(sidePieces[1]) == "0,0" and sidePieces[1].count.text == "3", "The grenades were not in the side grid")
assert(inventoryCodex.savedLayout:find('["Weapons & Ammo/pane2"] = {', 1, true), "The side grid's layout was not saved under its own key")
sideCells[1].hovered = true
inventoryPoll()
inventoryCodex.clock = inventoryCodex.clock + 2
inventoryPoll()
assert(tinted(sidePieces[1].frame, HOVER) and popup.visibility == 3 and popup.HeaderText.text == "F1 Grenade", "The side grid's piece did not hover")
assert(popup.slot.padding.Left == sideBox.slot.padding.Left - 12 - 400, "The popup did not open left of the edge piece")
writesBefore = #inventoryCodex.layoutWrites
inventoryCodex.mouseDown = true
inventoryCodex.bindings.LEFT_MOUSE_BUTTON()
inventoryPoll()
sideCells[1].hovered = false
pointAt(3, 4)
inventoryCodex:run(inventoryCodex.timers[2].callback)
inventoryCodex.mouseDown = false
inventoryCodex:run(inventoryCodex.timers[2].callback)
inventoryPoll()
assert(cellOf(sidePieces[1]) == "0,0" and #inventoryCodex.layoutWrites == writesBefore and cellOf(gridPieces[1]) == "0,0", "A grenade dropped into the main grid")
hoverCell(nil)
inventoryPoll()

inventoryCodex.bindings.DOWN_ARROW()
inventoryPoll()
assert(inventoryPage.title.text == "Consumables" and inventoryPage.subtitle.text == "Inventory  |  1 kind  |  3 items")
assert(cellOf(gridPieces[1]) == "0,0" and gridPieces[1].count.text == "3" and gridPieces[2].frame.visibility == 1, "Consumables grid kept weapon pieces")
assert(gridBox.width == 19 * 64 + 16 and sideBox.visibility == 1, "A category without throwables did not fill the width with one grid")
inventoryCodex:check()

-- A remembered cell survives a restart; an unwritable layout file is logged once and kept in memory.
local savedLayout = 'return { categories = { ["Weapons & Ammo"] = { ["PM#1"] = { 0, 5 } } }, version = 1 }'
local restartedCodex = codexFixture(inventoryConfig, nil, { data = inventoryData, savedLayout = savedLayout })
restartedCodex.inventory = { PM = 1 }
restartedCodex.layoutWriteFailure = true
restartedCodex.pdaVisible, restartedCodex.activePage = true, 6
restartedCodex:run(restartedCodex.timers[1].callback)
local restartedPM = gridPiecesOf(restartedCodex.overlays[1])[1].frame
assert(restartedPM.slot.padding.Left == 1 and restartedPM.slot.padding.Top == 5 * 64 + 1, "The saved cell was not restored")
assert(#restartedCodex.layoutWrites == 0 and codexLogCount(restartedCodex, "inventory layout not saved (") == 0, "An unchanged layout was rewritten")
restartedCodex.inventory.Ammo9 = 10
restartedCodex.now = restartedCodex.now + 2
restartedCodex:run(restartedCodex.timers[1].callback)
restartedCodex.now = restartedCodex.now + 2
restartedCodex:run(restartedCodex.timers[1].callback)
assert(codexLogCount(restartedCodex, "inventory layout not saved (") == 1, "A failed layout save was not logged once")
restartedCodex:check()

-- Equipped gear from the save (off the backpack grid) counts as carried and wears the mark.
local equippedCodex = codexFixture(inventoryConfig, nil, { data = inventoryData,
    saveExtract = 'return { equipped = { Ammo9 = 1, PM = 1 }, found = {}, saveFile = "e.sav", savedAt = 0, stash = {}, version = 1 }' })
equippedCodex.inventory = { Ammo9 = 30 }
equippedCodex.pdaVisible, equippedCodex.activePage = true, 6
equippedCodex:run(equippedCodex.timers[1].callback)
local equippedPieces = gridPiecesOf(equippedCodex.overlays[1])
assert(#equippedPieces == 2 and equippedPieces[2].frame.visibility ~= 1, "The equipped PM was not in the grid")
assert(codexPageWidgets(equippedCodex, 1, 1).subtitle.text == "Inventory  |  2 kinds  |  32 items", "Equipped gear was not counted as carried")
equippedCodex:check()

local emptyCodex = codexFixture(inventoryConfig, nil, { data = inventoryData })
emptyCodex.inventory = {}
emptyCodex.pdaVisible, emptyCodex.activePage = true, 6
emptyCodex:run(emptyCodex.timers[1].callback)
local emptyPage = codexPageWidgets(emptyCodex, 1, 1)
assert(emptyPage.title.text == "Nothing owned" and emptyCodex.overlays[1].parent.parent.visibility == 1, "An empty inventory showed a grid")
emptyCodex:check()

-- ZoneCodexSave.asi's extract adds the stash (as of the last save) to the live carried counts, and
-- found blueprints count as collected. The extract is data: bad fields are dropped, globals absent.
local stashExtract = 'return { carried = { Medkit = 99 }, found = {}, saveFile = "slot.sav", savedAt = 1700000000, stash = { Bogus = "x", Medkit = 186, PM = 1 }, version = 1 }'
local stashCodex = codexFixture({ ArchiveDetailColumns = 40, ArchiveDetailLines = 6, ArchiveRows = 6, DetailColumns = 40, VisibleRows = 6 }, nil, { data = inventoryData, saveExtract = stashExtract })
stashCodex.inventory = { Medkit = 3 }
stashCodex.pdaVisible, stashCodex.activePage = true, 6
stashCodex:run(stashCodex.timers[1].callback)
local stashPage = codexPageWidgets(stashCodex, 1, 1)
assert(stashPage.rows[1].name.text == "Weapons & Ammo" and stashPage.rows[2].name.text == "Consumables", "Stashed items were not listed")
assert(stashPage.status.text:find("owning 2 kinds", 1, true), "Stash status: " .. stashPage.status.text)
assert(codexLogged(stashCodex, "save extract: slot.sav, 2 stash kinds, 0 blueprints found"), "The save extract was not logged")
stashCodex.bindings.DOWN_ARROW()
stashCodex:run(stashCodex.timers[1].callback)
assert(stashPage.subtitle.text == "Inventory  |  1 kind  |  189 items", "The save's carried count replaced the live one: " .. stashPage.subtitle.text)
assert(stashPage.body.text:find("Medkit x189 (186 in stash)", 1, true), "Members did not show their stashed share: " .. tostring(stashPage.body.text))

-- Of the medkits' 10-stacks, the first holds Skif's 3 ("3 / 7", the stashed side dimmed); the
-- rest are wholly in the stash, so their icon and count dim.
local stashPieces = gridPiecesOf(stashCodex.overlays[1])
assert(stashPieces[1].count.text == "3" and stashPieces[1].stashed.text == " / 7" and stashPieces[1].stashed.visibility == 3, "A split stack did not read 3 / 7")
assert(stashPieces[1].stashed.renderOpacity == 0.4 and stashPieces[1].countRow.renderOpacity == 1 and stashPieces[1].icon.color.A == 1, "A split stack dimmed the wrong side")
assert(stashPieces[2].count.text == "10" and stashPieces[2].stashed.visibility == 1 and stashPieces[2].countRow.renderOpacity == 0.4, "A stashed stack's count was not dimmed")
assert(tinted(stashPieces[2].icon, "FFFFFF", 0.4), "A stashed stack's icon was not dimmed")
stashCodex:check()

local stashDetailCodex = codexFixture({ ArchiveDetailColumns = 40, ArchiveDetailLines = 6, ArchiveRows = 6, DetailColumns = 40, VisibleRows = 6 }, nil,
    { saveExtract = 'return { found = {}, saveFile = "a.sav", savedAt = 0, stash = { Art1 = 4 }, version = 1 }' })
stashDetailCodex.pdaVisible, stashDetailCodex.activePage = true, 6
stashDetailCodex:run(stashDetailCodex.timers[1].callback)
local stashDetailPage = codexPageWidgets(stashDetailCodex, 1, 1)
assert(stashDetailPage.rows[1].subtitle.text == "Owned x4  |  Thermal" and stashDetailPage.status.text:find("owning 2 of 8", 1, true))
assert(stashDetailPage.body.text:find("Carried: 0\nIn stash: 4\n", 1, true), "Detail did not split carried and stashed")
stashDetailCodex:check()

codexData.tabs[1].groupCollected = true
local foundCodex = codexFixture({ ArchiveRows = 6, VisibleRows = 6 }, nil,
    { saveExtract = 'return { found = { Art5 = true, ["Bad"] = 1 }, saveFile = "b.sav", savedAt = 0, stash = {}, version = 1 }' })
codexData.tabs[1].groupCollected = nil
foundCodex.pdaVisible, foundCodex.activePage = true, 6
foundCodex:run(foundCodex.timers[1].callback)
local foundPage = codexPageWidgets(foundCodex, 1, 1)
assert(foundPage.rows[1].header.text == "COLLECTED 2 / 8" and foundPage.rows[3].name.text == "Artifact 5", "A found blueprint was not collected")
assert(codexLogged(foundCodex, "Artifacts: collected 2 of 8 (compare with PDA Statistics)"))
foundCodex:check()

local badExtractCodex = codexFixture({ ArchiveRows = 6, VisibleRows = 6 }, nil, { saveExtract = "return { version = 1, stash = { Art1 = os.time() } }" })
badExtractCodex.pdaVisible, badExtractCodex.activePage = true, 6
badExtractCodex:run(badExtractCodex.timers[1].callback)
local badExtractPage = codexPageWidgets(badExtractCodex, 1, 1)
assert(codexLogged(badExtractCodex, "save extract ERROR: save extract has an unexpected format"), "An extract reaching for globals was not rejected")
assert(badExtractPage.status.text:find("owning 1 of 8", 1, true), "A bad extract lost the live counts")
for index = #badExtractCodex.logs, 1, -1 do
    if badExtractCodex.logs[index]:find("save extract ERROR", 1, true) then table.remove(badExtractCodex.logs, index) end
end
badExtractCodex:check()

-- Blueprints: collected entries list under a Collected header above the not-yet-found ones.
local CodexModel = assert(loadfile(root .. "/mods/zonecodex/ue4ss/ZoneCodex/Scripts/model.lua"))()
local function blueprint(id) return { bullets = {}, description = "", facts = { { "Type", "Weapons" } }, icon = "", id = id, name = id, sids = { id } } end
local blueprintTab = { entries = { blueprint("A"), blueprint("B"), blueprint("C"), blueprint("D") }, groupCollected = true, title = "Blueprints", tracksInventory = true }
local blueprintCounts = { A = 0, B = 1, C = 0, D = 2 }
local function entryIds(tab)
    local ids = {}
    for index, entry in ipairs(tab.entries) do ids[index] = entry.header and ("[" .. entry.name .. "]") or entry.id end
    return table.concat(ids, " ")
end

local flatBlueprints = CodexModel.groupCollected(blueprintTab, nil)
assert(entryIds(flatBlueprints) == "A B C D" and flatBlueprints.arrangement == "flat", "Blueprints without counts were not flat")
local groupedBlueprints = CodexModel.groupCollected(flatBlueprints, blueprintCounts)
assert(entryIds(groupedBlueprints) == "[COLLECTED 2 / 4] B D [NOT YET FOUND 2] A C", "Blueprints were not grouped: " .. entryIds(groupedBlueprints))
assert(CodexModel.groupCollected(groupedBlueprints, blueprintCounts).arrangement == groupedBlueprints.arrangement, "Regrouping unchanged counts changed the arrangement")
assert(CodexModel.groupCollected(groupedBlueprints, { A = 1 }).arrangement ~= groupedBlueprints.arrangement, "A newly collected blueprint kept the arrangement")

local blueprintTabs = { groupedBlueprints }
local blueprintView = CodexModel.new(1)
CodexModel.move(blueprintView, blueprintTabs, 0, 3)
assert(blueprintView.selections[1] == 2 and blueprintView.offsets[1] == 0, "Selection started on a header")
CodexModel.move(blueprintView, blueprintTabs, 1, 3)
CodexModel.move(blueprintView, blueprintTabs, 1, 3)
assert(CodexModel.selectedEntry(blueprintTabs, blueprintView).id == "A", "Down did not skip the Not Yet Found header")
assert(blueprintView.offsets[1] == 2, "The header above the selection scrolled out of view")
CodexModel.move(blueprintView, blueprintTabs, -1, 3)
assert(CodexModel.selectedEntry(blueprintTabs, blueprintView).id == "D", "Up did not skip the Not Yet Found header")
CodexModel.move(blueprintView, blueprintTabs, -10, 3)
assert(CodexModel.selectedEntry(blueprintTabs, blueprintView).id == "B" and blueprintView.offsets[1] == 0, "Home did not stop below the Collected header")
CodexModel.selectRow(blueprintView, blueprintTabs, 4, 3)
assert(CodexModel.selectedEntry(blueprintTabs, blueprintView).id == "B", "Clicking a header selected it")

blueprintView.detailOffset = 4
blueprintTabs[1] = CodexModel.groupCollected(groupedBlueprints, { A = 1, B = 1, D = 2 })
assert(CodexModel.selectEntry(blueprintView, blueprintTabs, "B", 3) and blueprintView.detailOffset == 4, "Regrouping lost the selection or detail scroll")
assert(CodexModel.selectedEntry(blueprintTabs, blueprintView).id == "B", "Regrouping did not keep the selected blueprint")

local blueprintRows = CodexModel.rowItems(groupedBlueprints, CodexModel.new(1), blueprintCounts, 3)
assert(blueprintRows[1].header and blueprintRows[1].name == "COLLECTED 2 / 4" and not blueprintRows[1].selected, "Header row was not a label")
assert(blueprintRows[3].subtitle == "Weapons", "Grouped rows still showed the owned count")
assert(CodexModel.listRows(groupedBlueprints, CodexModel.new(1), blueprintCounts, 1)[1] == "-- COLLECTED 2 / 4 --")
assert(CodexModel.listStatus(groupedBlueprints, CodexModel.new(1), blueprintCounts, 3) == "collected 2 of 4")
assert(CodexModel.listStatus(flatBlueprints, CodexModel.new(1), nil, 3):find("collected counts unavailable", 1, true))
local blueprintDetail = table.concat(CodexModel.detailBody(groupedBlueprints, groupedBlueprints.entries[2], blueprintCounts, 60), "\n")
assert(blueprintDetail:find("Status: Collected", 1, true) and not blueprintDetail:find("Carried:", 1, true), "Blueprint detail did not show its status")
assert(table.concat(CodexModel.detailBody(groupedBlueprints, groupedBlueprints.entries[5], blueprintCounts, 60), "\n"):find("Status: Not found yet", 1, true))
print("PASS: ZoneCodex styles the PDA Archive tab like the Upgrades page, backs off from other Archive mods, handles clicks, hover and keys, and keeps a Ctrl+E fallback")
print("PASS: ZoneCodex groups Blueprints by collected, never selects section headers, and keeps the selection when the list regroups")
print("PASS: ZoneCodex Inventory lists owned categories as persistent grids that pair guns with their ammo on hover")
print("PASS: ZoneCodex merges the ZoneCodexSave extract: stash counts as owned, found blueprints as collected, bad extracts rejected")
