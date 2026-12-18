-- Dev-only UE4SS probe: how native Options navigation treats tabs added after Accessibility.
--   F7 on the Options screen: log a full snapshot, then log every change until Options closes.
--   Shift+F7: the same, after adding "Probe" tabs until the strip has slots 7 and 8, so a
--       Panini Press tab and one more sit side by side.
-- A snapshot holds the page CategorySwitcher shows, and for every tab, its label and the screens
-- that own the strip, each reflected scalar property. Something in it should mark the tab
-- native Q/E has selected; the underline does not (native code only moves it between its own
-- tabs). Results go to UE4SS.log under [OptionsTabProbe].
local UEHelpers = require("UEHelpers")

local LAST_TEST_SLOT = 8
local OWNER_DEPTH = 8
local SCALAR_PROPERTIES = {
    BoolProperty = true,
    ByteProperty = true,
    DoubleProperty = true,
    EnumProperty = true,
    FloatProperty = true,
    IntProperty = true,
    NameProperty = true,
    StrProperty = true,
    TextProperty = true,
}
local STOP_CLASSES = { UserWidget = true, Widget = true, Visual = true, Object = true }
local TAB_CLASS = "SettingsNavPanelSlot_C"
local VANILLA_TAB_COUNT = 7
local WATCH_INTERVAL_MS = 150
local WIDGET_LIBRARY = "/Script/UMG.Default__WidgetBlueprintLibrary"

local lastLines = {}
local isWatching = false

local function log(message)
    print("[OptionsTabProbe] " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and object:IsValid()
end

local function className(object)
    return object:GetClass():GetFName():ToString()
end

local function readable(value)
    local valueType = type(value)

    if valueType == "userdata" or valueType == "table" then
        local isText, text = pcall(function()
            return value:ToString()
        end)

        if isText and type(text) == "string" then
            return text
        end
    end

    return tostring(value)
end

-- Every reflected scalar the object's classes declare below UserWidget, as "name=value".
local function scalars(object)
    local parts = {}
    local struct = object:GetClass()

    while isValid(struct) and not STOP_CLASSES[struct:GetFName():ToString()] do
        struct:ForEachProperty(function(property)
            if SCALAR_PROPERTIES[property:GetClass():GetFName():ToString()] then
                local name = property:GetFName():ToString()
                local isRead, value = pcall(function()
                    return object[name]
                end)

                table.insert(parts, name .. "=" .. (isRead and readable(value) or "?"))
            end
        end)

        struct = struct:GetSuperStruct()
    end

    return table.concat(parts, " ")
end

-- The rendered strip and its Accessibility tab, or nil when Options is not showing.
local function findStrip()
    for _, tab in ipairs(FindAllOf(TAB_CLASS) or {}) do
        if isValid(tab) and tab:GetFName():ToString() == "Accessibility" and tab:IsRendered() then
            local strip = tab:GetParent()

            if isValid(strip) then
                return strip, tab
            end
        end
    end
end

local function activePage()
    for _, switcher in ipairs(FindAllOf("WidgetSwitcher") or {}) do
        if isValid(switcher) and switcher:GetFName():ToString() == "CategorySwitcher" and switcher:IsRendered() then
            return switcher:GetActiveWidgetIndex()
        end
    end
end

local function snapshot(strip)
    local lines = { page = "page=" .. tostring(activePage()) .. " tabs=" .. strip:GetChildrenCount() }

    for slot = 0, strip:GetChildrenCount() - 1 do
        local tab = strip:GetChildAt(slot)
        local line = tab.SelectLine
        local label = tab.ButtonText
        local key = string.format("slot %d", slot)

        lines[key] = string.format(
            "%s %s line=%s/%.2f %s", key, tab:GetFName():ToString(),
            isValid(line) and readable(line:GetVisibility()) or "-", isValid(line) and line:GetRenderOpacity() or -1,
            scalars(tab)
        )

        if isValid(label) then
            lines[key .. " label"] = string.format("%s label %s %s", key, className(label), scalars(label))
        end
    end

    local owner = strip:GetOuter()

    for depth = 1, OWNER_DEPTH do
        if not isValid(owner) then
            break
        end

        local ownerScalars = scalars(owner)

        if ownerScalars ~= "" then
            local key = string.format("owner %d", depth)

            lines[key] = string.format("%s %s (%s) %s", key, owner:GetFName():ToString(), className(owner), ownerScalars)
        end

        owner = owner:GetOuter()
    end

    return lines
end

local function logChanges(lines)
    local keys = {}

    for key in pairs(lines) do
        table.insert(keys, key)
    end

    table.sort(keys)

    for _, key in ipairs(keys) do
        if lastLines[key] ~= lines[key] then
            log(lines[key])
        end
    end

    lastLines = lines
end

local function addTestTabs(strip, anchor)
    local childCount = strip:GetChildrenCount()

    assert(childCount >= VANILLA_TAB_COUNT and childCount <= LAST_TEST_SLOT + 1,
        "expected the vanilla strip, or one with Panini Press added")

    local library = StaticFindObject(WIDGET_LIBRARY)
    local controller = UEHelpers.GetPlayerController()

    assert(isValid(library) and isValid(controller), "widget library or player controller unavailable")

    for slot = childCount, LAST_TEST_SLOT do
        local tab = library:Create(controller, anchor:GetClass(), controller)

        assert(isValid(tab), "failed to create test tab at slot " .. slot)

        local title = FText("Probe " .. slot)

        tab.ButtonIndex = slot
        tab.DisplayText = title
        tab.bEnableLocalisation = false
        tab.SetStyleIdHover = anchor.SetStyleIdHover
        tab.SetStyleIdUnHover = anchor.SetStyleIdUnHover
        tab.bEnableSelectAnimation = anchor.bEnableSelectAnimation

        assert(isValid(strip:AddChild(tab)), "failed to attach test tab at slot " .. slot)
        log("added Probe tab at slot " .. slot)
    end
end

local function watch()
    local isFound, strip = pcall(findStrip)

    if not isFound or not strip then
        log("Options closed; watch stopped")
        isWatching = false
        lastLines = {}
        return
    end

    local isRead, result = pcall(snapshot, strip)

    if isRead then
        logChanges(result)
    else
        log("ERROR: " .. tostring(result))
    end
end

local function start(isAddingTabs)
    local isStarted, failure = pcall(function()
        local strip, anchor = findStrip()

        assert(strip, "open the Options screen first")

        if isAddingTabs then
            addTestTabs(strip, anchor)
        end

        log(isWatching and "snapshot" or "watch started")
        lastLines = {}
        logChanges(snapshot(strip))
    end)

    if not isStarted then
        log("ERROR: " .. tostring(failure))
        return
    end

    if isWatching then
        return
    end

    isWatching = true

    LoopAsync(WATCH_INTERVAL_MS, function()
        if isWatching then
            ExecuteInGameThread(watch)
        end

        return not isWatching
    end)
end

RegisterKeyBind(Key.F7, function()
    ExecuteInGameThread(function()
        start(false)
    end)
end)

RegisterKeyBind(Key.F7, { ModifierKey.SHIFT }, function()
    ExecuteInGameThread(function()
        start(true)
    end)
end)