-- Dev-only UE4SS probe for mod settings without S2MM. Never shipped.
--   F7 with Options > Game showing: dumps that page, then adds a heading and two temporary test
--       rows using only what a Blueprint can reach. Nothing is saved; the rows go away with the
--       settings screen. F7 again reads them back.
--   Shift+F7 with Options > Game showing: adds an unconfigured choice row. Do this last; a
--       switcher with no values is the likeliest of the three to crash the game.
--   F7 anywhere else: read-only dump of the pause/main menu and its button models.
--   Ctrl+F7: persistence test. Writes small test files under Saved and deletes them again.
-- Results go to UE4SS.log under [ModMenuProbe].
local UEHelpers = require("UEHelpers")

local CONFIG_WRITER_FILE = "ModMenuProbe-config.cfg"
local EXEC_CVAR = "net.MaxRPCPerNetUpdate"
local EXEC_STEP_DELAY_MS = 1000
local EXEC_VALUES = {
    console = 7,
    exec = 9,
    gscExec = 11,
}
local FUNCTION_FLAGS = {
    BLUEPRINT_CALLABLE = 0x04000000,
    BLUEPRINT_EVENT = 0x08000000,
    NATIVE = 0x00000400,
}
local HEADING_CLASS_PATH = "/Game/GameLite/FPS_Game/UIRemaster/CommonWidgets/W_Text.W_Text_C"
local HEADING_TEXT = "Probe heading"
local KNOWN_PROPERTY_TYPES = {
    "ArrayProperty",
    "StructProperty",
    "ObjectProperty",
    "ClassProperty",
    "TextProperty",
    "NameProperty",
    "StrProperty",
}
local MAX_MODEL_DEPTH = 5
local MAX_WIDGET_DEPTH = 14
local MENU_CLASS_PATHS = {
    "/Script/Stalker2.MenuSubViewBase",
    "/Script/Stalker2.PushOptionButton",
    "/Script/Stalker2.MenuButtonModel",
    "/Script/Stalker2.GotoViewAction",
}
local MODEL_CLASS = "MenuButtonModel"
local MOD_SUBSYSTEM_CLASS = "ModWorldSubsystem"
local NATIVE_ROW_CLASSES = { "W_SettingsElementOnOff_C", "W_SettingsElementSwitcher_C" }
local PANEL_CLASS_PATH = "/Script/UMG.PanelWidget"
local PROPERTY_FLAGS = {
    BLUEPRINT_READ_ONLY = 0x10,
    BLUEPRINT_VISIBLE = 0x4,
}
local RISKY_ROW = {
    asset = "W_SettingsElementSwitcher",
    label = "Probe choice",
    name = "switcher",
    properties = { NameLocSID = "sid_modmenuprobe_switcher" },
}
local ROOT_CLASSES = { "W_PauseMenuSubViewRoot_C", "W_MainMenuSubViewRoot_C" }
local ROOT_MODEL_NAMES = { "PauseRootButtonData", "MainMenuRootButtonData" }
local SAVE_GAME_CLASS_PATHS = {
    "/S2MM/Core/SG_S2MM_Settings.SG_S2MM_Settings_C",
    "/Script/Engine.LocalPlayerSaveGame",
}
local SAVE_SLOTS = {
    { file = "SaveGames\\ModMenuProbe.sav", slot = "ModMenuProbe" },
    { file = "SaveGames\\ModMenuProbe\\settings.sav", slot = "ModMenuProbe/settings" },
    { file = "ModMenuProbe\\settings.sav", slot = "../ModMenuProbe/settings" },
}
local SETTINGS_CLASS_PATHS = {
    "/Script/Stalker2.SettingsPage",
    "/Script/Stalker2.SettingElementOnOff",
    "/Script/Stalker2.SettingElementSwitcher",
    "/Script/Stalker2.SettingsElementPercent",
    "/Script/Stalker2.SettingElementValueLocSwitcher",
    "/Script/Stalker2.SettingsView",
    "/Game/GameLite/FPS_Game/UIRemaster/CommonWidgets/W_Text.W_Text_C",
}
local SETTINGS_PAGE_CLASS = "W_GameSettings_C"
local SETTINGS_WIDGET_DIRECTORY = "/Game/GameLite/FPS_Game/UIRemaster/View/Settings/"
local STOP_CLASS_NAMES = {
    DataAsset = true,
    Object = true,
    PrimaryDataAsset = true,
    UserWidget = true,
    Widget = true,
}
-- Listed in the order the rows are added. A made-up SID shows how an unknown label is drawn.
local TEST_ROWS = {
    {
        asset = "W_SettingElementPercent",
        label = "Probe slider",
        name = "percent",
        properties = {
            MaxValue = 1.0,
            MinValue = 0.0,
            NameLocSID = "sid_modmenuprobe_percent",
            Step = 0.05,
            bShowAsInteger = false,
        },
    },
    {
        asset = "W_SettingsElementOnOff",
        label = "Probe toggle",
        name = "onOff",
        properties = { NameLocSID = "sid_modmenuprobe_onoff" },
    },
}
local TEXT_CLASS = "W_Text_C"
local TICK_SAMPLE = { class = "BP_PaniniPress_C", property = "CheckElapsed" }
local TICK_SAMPLE_DELAY_MS = 300
local USER_WIDGET_CLASS_PATH = "/Script/UMG.UserWidget"

local dumpedStructs = {}
local testRows = {}

local function log(message)
    print("[ModMenuProbe] " .. message .. "\n")
end

local function isValid(object)
    return object ~= nil and type(object) ~= "boolean" and type(object) ~= "number" and object:IsValid()
end

local function attempt(label, action)
    local ok, errorMessage = pcall(action)

    if not ok then
        log("  ! " .. label .. " failed: " .. tostring(errorMessage))
    end

    return ok
end

local function read(action, fallback)
    local ok, value = pcall(action)

    if ok and value ~= nil then
        return value
    end

    return fallback
end

local function nameOf(object)
    return read(function()
        return object:GetFName():ToString()
    end, "?")
end

local function classNameOf(object)
    return read(function()
        return object:GetClass():GetFName():ToString()
    end, "?")
end

local function fullNameOf(object, fallback)
    if not isValid(object) then
        return fallback
    end

    return object:GetFullName()
end

local function hasFlag(flags, flag)
    return type(flags) == "number" and flags & flag ~= 0
end

local function propertyTypeOf(property)
    local typeName = classNameOf(property)

    if typeName ~= "?" or type(PropertyTypes) ~= "table" then
        return typeName
    end

    for _, knownType in ipairs(KNOWN_PROPERTY_TYPES) do
        local propertyType = PropertyTypes[knownType]

        if propertyType ~= nil and read(function()
            return property:IsA(propertyType)
        end, false) then
            return knownType
        end
    end

    return typeName
end

local function forEachStructInChain(struct, visit)
    local current = struct

    while isValid(current) and not STOP_CLASS_NAMES[nameOf(current)] do
        visit(current)
        current = read(function()
            return current:GetSuperStruct()
        end, nil)
    end
end

local function propertyAccess(property)
    local flags = read(function()
        return property:GetPropertyFlags()
    end, nil)

    if type(flags) ~= "number" then
        return "access unknown"
    end

    if not hasFlag(flags, PROPERTY_FLAGS.BLUEPRINT_VISIBLE) then
        return "hidden from Blueprint"
    end

    if hasFlag(flags, PROPERTY_FLAGS.BLUEPRINT_READ_ONLY) then
        return "Blueprint read-only"
    end

    return "Blueprint read/write"
end

local function functionAccess(unrealFunction)
    local flags = read(function()
        return unrealFunction:GetFunctionFlags()
    end, nil)
    local labels = {}

    if hasFlag(flags, FUNCTION_FLAGS.BLUEPRINT_CALLABLE) then
        labels[#labels + 1] = "callable"
    end

    if hasFlag(flags, FUNCTION_FLAGS.BLUEPRINT_EVENT) then
        labels[#labels + 1] = "event"
    end

    if hasFlag(flags, FUNCTION_FLAGS.NATIVE) then
        labels[#labels + 1] = "native"
    end

    if #labels == 0 then
        return "hidden from Blueprint"
    end

    return table.concat(labels, ", ")
end

local function dumpClass(classPath)
    local class = StaticFindObject(classPath)

    if not isValid(class) then
        log("class not loaded: " .. classPath)
        return
    end

    forEachStructInChain(class, function(struct)
        local structName = nameOf(struct)

        if dumpedStructs[structName] then
            return
        end

        dumpedStructs[structName] = true
        log("class " .. structName)

        attempt("properties of " .. structName, function()
            struct:ForEachProperty(function(property)
                log(string.format("  property %s : %s (%s)",
                    nameOf(property), propertyTypeOf(property), propertyAccess(property)))
            end)
        end)

        attempt("functions of " .. structName, function()
            struct:ForEachFunction(function(unrealFunction)
                log(string.format("  function %s (%s)", nameOf(unrealFunction), functionAccess(unrealFunction)))
            end)
        end)
    end)
end

local function dumpClasses(classPaths)
    for _, classPath in ipairs(classPaths) do
        attempt("class " .. classPath, function()
            dumpClass(classPath)
        end)
    end
end

local dumpValue

local function dumpFields(struct, container, indent, depth, ownerPath)
    forEachStructInChain(struct, function(current)
        current:ForEachProperty(function(property)
            local fieldName = nameOf(property)

            attempt("field " .. fieldName, function()
                dumpValue(fieldName, property, container[fieldName], indent, depth, ownerPath)
            end)
        end)
    end)
end

local function dumpObject(label, value, indent, depth, ownerPath)
    if not isValid(value) then
        log(indent .. label .. " = none")
        return
    end

    local fullName = value:GetFullName()

    log(indent .. label .. " = " .. fullName)

    -- Only follow objects stored inside the owning asset; widget classes and textures are just named.
    if depth < MAX_MODEL_DEPTH and fullName:find(ownerPath, 1, true) then
        dumpFields(value:GetClass(), value, indent .. "  ", depth + 1, ownerPath)
    end
end

local function dumpArray(label, property, value, indent, depth, ownerPath)
    local inner = property:GetInner()
    local count = read(function()
        return #value
    end, 0)

    assert(isValid(inner), "array has no inner property")
    log(string.format("%s%s = array of %d %s", indent, label, count, propertyTypeOf(inner)))

    if depth >= MAX_MODEL_DEPTH then
        return
    end

    value:ForEach(function(elementIndex, element)
        dumpValue("[" .. tostring(elementIndex) .. "]", inner, element:get(), indent .. "  ", depth + 1, ownerPath)
    end)
end

function dumpValue(label, property, value, indent, depth, ownerPath)
    local propertyClass = propertyTypeOf(property)

    if propertyClass == "ArrayProperty" then
        dumpArray(label, property, value, indent, depth, ownerPath)
    elseif propertyClass == "StructProperty" then
        local struct = property:GetStruct()

        assert(isValid(struct), "struct property has no struct")
        log(indent .. label .. " = struct " .. nameOf(struct))

        if depth < MAX_MODEL_DEPTH then
            dumpFields(struct, value, indent .. "  ", depth + 1, ownerPath)
        end
    elseif propertyClass == "ObjectProperty" or propertyClass == "ClassProperty" then
        dumpObject(label, value, indent, depth, ownerPath)
    elseif propertyClass == "TextProperty" or propertyClass == "NameProperty" or propertyClass == "StrProperty" then
        local text = read(function()
            return value:ToString()
        end, "?")

        log(string.format("%s%s = %q", indent, label, text))
    else
        log(string.format("%s%s = %s (%s)", indent, label, tostring(value), propertyClass))
    end
end

local function dumpModels()
    local models = FindAllOf(MODEL_CLASS) or {}

    log(string.format("%d loaded %s object(s)", #models, MODEL_CLASS))

    for _, model in ipairs(models) do
        local modelName = nameOf(model)

        log("model " .. model:GetFullName())

        for _, rootModelName in ipairs(ROOT_MODEL_NAMES) do
            if modelName == rootModelName then
                attempt("fields of " .. modelName, function()
                    dumpFields(model:GetClass(), model, "  ", 1, modelName)
                end)
            end
        end
    end
end

local function widgetClasses()
    local classes = {
        panel = StaticFindObject(PANEL_CLASS_PATH),
        userWidget = StaticFindObject(USER_WIDGET_CLASS_PATH),
    }

    assert(isValid(classes.panel) and isValid(classes.userWidget), "UMG classes are unavailable")

    return classes
end

local function describeWidget(widget)
    local className = classNameOf(widget)
    local text = read(function()
        return widget:GetText():ToString()
    end, nil)
    local visibility = read(function()
        return widget:GetVisibility()
    end, "?")
    local isVariable = read(function()
        return widget.bIsVariable
    end, "?")
    local description = string.format("%s : %s (visibility %s, variable %s)",
        nameOf(widget), className, tostring(visibility), tostring(isVariable))

    if text then
        description = description .. string.format(" text %q", text)
    end

    -- Toggle and choice rows hide their value from Blueprint, so their bar may be the readable state.
    if className == "ProgressBar" then
        description = description .. " percent " .. tostring(read(function()
            return widget.Percent
        end, "?"))
    elseif className == "Slider" then
        description = description .. " value " .. tostring(read(function()
            return widget:GetValue()
        end, "?"))
    end

    return description
end

local function walkWidget(widget, depth, classes)
    log(string.rep("  ", depth) .. describeWidget(widget))

    if depth >= MAX_WIDGET_DEPTH then
        return
    end

    if widget:IsA(classes.panel) then
        for childIndex = 0, widget:GetChildrenCount() - 1 do
            local child = widget:GetChildAt(childIndex)

            if isValid(child) then
                walkWidget(child, depth + 1, classes)
            end
        end
    elseif widget:IsA(classes.userWidget) then
        local widgetTree = read(function()
            return widget.WidgetTree
        end, nil)

        if isValid(widgetTree) and isValid(widgetTree.RootWidget) then
            walkWidget(widgetTree.RootWidget, depth + 1, classes)
        end
    end
end

local function dumpRoots()
    local classes = widgetClasses()

    for _, rootClass in ipairs(ROOT_CLASSES) do
        local roots = FindAllOf(rootClass) or {}

        log(string.format("%d live %s widget(s)", #roots, rootClass))

        for _, root in ipairs(roots) do
            log("root " .. root:GetFullName())
            log("  outer " .. fullNameOf(read(function()
                return root:GetOuter()
            end, nil), "none"))
            log("  parent " .. fullNameOf(read(function()
                return root:GetParent()
            end, nil), "none"))
            log("  in viewport " .. tostring(read(function()
                return root:IsInViewport()
            end, "?")))

            attempt("widget tree of " .. rootClass, function()
                walkWidget(root, 1, classes)
            end)
        end
    end
end

-- A mod's Blueprint starts from a ModWorldSubsystem, so this shows whether mods already run here
-- (for example on the title screen, before a save is loaded).
local function dumpModSubsystems()
    local subsystems = FindAllOf(MOD_SUBSYSTEM_CLASS) or {}

    log(string.format("%d live %s object(s)", #subsystems, MOD_SUBSYSTEM_CLASS))

    for _, subsystem in ipairs(subsystems) do
        log("  " .. subsystem:GetFullName())
    end
end

-- Panini Press adds every frame's time to CheckElapsed and resets it each half second, so two
-- different readings a moment apart mean a mod subsystem's OnTick is running right now.
local function sampleSubsystemTicks()
    local subsystem = (FindAllOf(TICK_SAMPLE.class) or {})[1]

    if not isValid(subsystem) then
        log(TICK_SAMPLE.class .. " is not live, so subsystem ticking was not sampled")
        return
    end

    local first = subsystem[TICK_SAMPLE.property]

    ExecuteWithDelay(TICK_SAMPLE_DELAY_MS, function()
        ExecuteInGameThread(function()
            attempt("second tick sample", function()
                local second = subsystem[TICK_SAMPLE.property]

                log(string.format("%s.%s read %s, then %s: mod subsystems are %s",
                    TICK_SAMPLE.class, TICK_SAMPLE.property, tostring(first), tostring(second),
                    first == second and "NOT TICKING here" or "ticking here"))
            end)
        end)
    end)
end

local function dumpGameState()
    local controller = UEHelpers.GetPlayerController()
    local gameplay = StaticFindObject("/Script/Engine.Default__GameplayStatics")

    if not isValid(controller) or not isValid(gameplay) then
        log("no player controller yet")
        return
    end

    log("level: " .. tostring(read(function()
        return gameplay:GetCurrentLevelName(controller, true):ToString()
    end, "?")))
    log("game paused: " .. tostring(gameplay:IsGamePaused(controller)))
    log("global time dilation: " .. tostring(gameplay:GetGlobalTimeDilation(controller)))
    attempt("mod subsystems", dumpModSubsystems)
    attempt("subsystem ticks", sampleSubsystemTicks)
end

local function dumpMenus()
    log("---- menu dump start ----")
    attempt("game state", dumpGameState)
    attempt("root widgets", dumpRoots)
    attempt("button models", dumpModels)
    dumpClasses(MENU_CLASS_PATHS)
    log("---- menu dump end; nothing was changed ----")
end

local function isActiveTab(page)
    local switcher = read(function()
        return page:GetParent()
    end, nil)

    if not isValid(switcher) then
        return true
    end

    local active = read(function()
        return switcher:GetActiveWidget()
    end, nil)

    -- A page that is not inside a switcher has no notion of an active tab.
    return not isValid(active) or active:GetFullName() == page:GetFullName()
end

local function isShown(widget)
    local rendered = read(function()
        return widget:IsRendered()
    end, nil)

    if rendered ~= nil then
        return rendered
    end

    return read(function()
        return widget:IsVisible()
    end, false)
end

local function findOpenSettingsPage()
    for _, page in ipairs(FindAllOf(SETTINGS_PAGE_CLASS) or {}) do
        local isTemplate = page:GetFullName():find("/Game/", 1, true) ~= nil

        if not isTemplate and isShown(page) and isActiveTab(page) then
            return page
        end
    end

    return nil
end

local function describeRow(row, indent)
    local parts = { nameOf(row) .. " : " .. classNameOf(row) }

    for _, propertyName in ipairs({ "NameLocSID", "DescriptionLocSID" }) do
        local text = read(function()
            return row[propertyName]:ToString()
        end, nil)

        if text then
            parts[#parts + 1] = string.format("%s=%q", propertyName, text)
        end
    end

    for _, propertyName in ipairs({ "Value", "Index", "MinValue", "MaxValue", "Step" }) do
        local value = read(function()
            return row[propertyName]
        end, nil)

        if type(value) == "number" then
            parts[#parts + 1] = propertyName .. "=" .. tostring(value)
        end
    end

    log(indent .. table.concat(parts, " "))
end

local function dumpSettingsPage(page, container)
    local classes = widgetClasses()

    log("page " .. page:GetFullName())
    log("  outer " .. fullNameOf(read(function()
        return page:GetOuter()
    end, nil), "none"))
    log("  container " .. describeWidget(container))

    for childIndex = 0, container:GetChildrenCount() - 1 do
        local row = container:GetChildAt(childIndex)

        if isValid(row) then
            describeRow(row, "  row " .. tostring(childIndex) .. ": ")
        end
    end

    local firstRow = container:GetChildAt(0)

    if isValid(firstRow) then
        log("first row widget tree:")
        attempt("first row widget tree", function()
            walkWidget(firstRow, 1, classes)
        end)
    end

    dumpClasses(SETTINGS_CLASS_PATHS)
end

-- A Blueprint can't read SettingsPage.OptionsContainer, SettingElement.NameText or
-- SettingElement.Settings, and this game exposes neither GetWidgetFromName nor GetRootWidget.
-- What a Blueprint can do is list every widget of a class and ask which user widget one sits in
-- (WidgetGetParentOfClass), so the probe takes that route and sets no owner. If the route fails
-- it says so and falls back to the hidden property, so the rest of the run still reports.
local function sitsInside(part, owner)
    local victory = StaticFindObject("/Script/Stalker2.Default__VictoryBPFunctionLibrary")

    assert(isValid(victory), "VictoryBPFunctionLibrary is unavailable")

    local found = victory:WidgetGetParentOfClass(part, owner:GetClass())

    return isValid(found) and found:GetFullName() == owner:GetFullName()
end

local function findPart(owner, partClassName, partName)
    for _, part in ipairs(FindAllOf(partClassName) or {}) do
        if nameOf(part) == partName and sitsInside(part, owner) then
            return part
        end
    end

    return nil
end

local function findLabel(row, partName)
    local label = read(function()
        return findPart(row, TEXT_CLASS, partName)
    end, nil)

    if isValid(label) then
        return label, "Blueprint route"
    end

    return row[partName], "FALLBACK to the hidden property"
end

local function findRowContainer(page)
    for _, rowClassName in ipairs(NATIVE_ROW_CLASSES) do
        for _, row in ipairs(FindAllOf(rowClassName) or {}) do
            local inPage = read(function()
                return sitsInside(row, page)
            end, false)

            if inPage and isValid(row:GetParent()) then
                log("row container found through " .. nameOf(row) .. " (Blueprint route)")

                return row:GetParent()
            end
        end
    end

    log("row container: FALLBACK to the hidden property; no native row led back to the page")

    return page.OptionsContainer
end

local function createWidget(classPath, controller)
    local library = StaticFindObject("/Script/UMG.Default__WidgetBlueprintLibrary")
    local widgetClass = StaticFindObject(classPath)

    assert(isValid(library), "WidgetBlueprintLibrary is unavailable")
    assert(isValid(widgetClass), "widget class is not loaded: " .. classPath)

    local widget = library:Create(controller, widgetClass, controller)

    assert(isValid(widget), "could not create " .. classPath)

    return widget
end

local function createTestRow(definition, container, controller)
    local classPath = SETTINGS_WIDGET_DIRECTORY .. definition.asset .. "." .. definition.asset .. "_C"
    local row = createWidget(classPath, controller)

    for propertyName, value in pairs(definition.properties) do
        attempt("set " .. propertyName .. " on " .. definition.name, function()
            row[propertyName] = value
        end)
    end

    log(string.format("adding %s row %s with no owner", definition.name, row:GetFullName()))

    local slot = container:AddChild(row)

    log(string.format("  added to slot %s", fullNameOf(slot, "none")))

    local labelSet = attempt("label of " .. definition.name, function()
        local label, route = findLabel(row, "NameText")

        label:SetText(FText(definition.label))
        log(string.format("  label of %s set through the %s", definition.name, route))
    end)

    if not labelSet then
        log("  label of " .. definition.name .. " was not set")
    end

    return row
end

local function addTestRow(definition, container)
    local controller = UEHelpers.GetPlayerController()

    assert(isValid(controller), "no player controller")
    attempt("test row " .. definition.name, function()
        testRows[definition.name] = createTestRow(definition, container, controller)
    end)
end

local function addHeading(container)
    local controller = UEHelpers.GetPlayerController()

    assert(isValid(controller), "no player controller")

    local heading = createWidget(HEADING_CLASS_PATH, controller)

    heading:SetText(FText(HEADING_TEXT))
    container:AddChild(heading)
    log("added a plain text heading: " .. heading:GetFullName())
end

local function addTestRows(container)
    attempt("heading", function()
        addHeading(container)
    end)

    for _, definition in ipairs(TEST_ROWS) do
        addTestRow(definition, container)
    end

    attempt("slider start value", function()
        testRows.percent:SetValue(0.5, true)
    end)
end

-- Rows from an Options screen that has since closed stay alive for a while, still attached to
-- their old container, so "do I already have rows" has to mean "in the container on screen now".
local function hasLiveTestRows(container)
    local containerName = container:GetFullName()

    for _, row in pairs(testRows) do
        local parent = isValid(row) and read(function()
            return row:GetParent()
        end, nil)

        if isValid(parent) and parent:GetFullName() == containerName then
            return true
        end
    end

    return false
end

-- A toggle keeps its value out of Blueprint, but its bar sits beside its value text, and a
-- Blueprint can reach that text, then the text's parent, then the parent's children.
local function readToggleBar(row)
    local valueText, route = findLabel(row, "ValueText")
    local parent = valueText:GetParent()

    assert(isValid(parent), "the value text has no parent")

    for childIndex = 0, parent:GetChildrenCount() - 1 do
        local child = parent:GetChildAt(childIndex)

        if isValid(child) and classNameOf(child) == "ProgressBar" then
            log(string.format("  toggle shows %q with its bar at %s (value text through the %s)",
                valueText:GetText():ToString(), tostring(child.Percent), route))

            return
        end
    end

    log("  toggle bar was not found beside the value text")
end

local function readTestRows()
    local classes = widgetClasses()
    local definitions = { TEST_ROWS[1], TEST_ROWS[2], RISKY_ROW }

    for _, definition in ipairs(definitions) do
        local row = testRows[definition.name]

        if row == nil then
            log(definition.name .. " row was not added")
        elseif not isValid(row) then
            log(definition.name .. " row is gone")
        else
            describeRow(row, definition.name .. " ")
            log("  hovered " .. tostring(read(function()
                return row:IsHovered()
            end, "?")) .. ", enabled element " .. tostring(read(function()
                return row:GetIsEnabledElement()
            end, "?")))

            attempt("widget tree of " .. definition.name, function()
                walkWidget(row, 1, classes)
            end)

            if definition.name == "onOff" then
                attempt("toggle bar", function()
                    readToggleBar(row)
                end)
            end
        end
    end
end

local function probeSettingsPage(page)
    local container = findRowContainer(page)

    assert(isValid(container), "the page has no row container")

    if hasLiveTestRows(container) then
        log("---- test row readout ----")
        attempt("subsystem ticks", sampleSubsystemTicks)
        readTestRows()
        log("---- readout end ----")
        return
    end

    log("---- settings page dump start ----")
    attempt("game state", dumpGameState)
    attempt("settings page", function()
        dumpSettingsPage(page, container)
    end)
    testRows = {}
    addTestRows(container)
    log("---- a heading and two test rows added at the bottom of Options > Game; change them, then press F7 again ----")
end

local function onProbeKey()
    local page = read(findOpenSettingsPage, nil)

    if isValid(page) then
        attempt("settings page probe", function()
            probeSettingsPage(page)
        end)
    else
        dumpMenus()
    end
end

local function onRiskyRowKey()
    local page = read(findOpenSettingsPage, nil)

    if not isValid(page) then
        log("open Options > Game before pressing Shift+F7")
        return
    end

    log("---- adding the unconfigured choice row; a crash here means it needs its values first ----")
    addTestRow(RISKY_ROW, findRowContainer(page))
    log("---- choice row step survived; press F7 to read all rows ----")
end

local function fileExists(path)
    local file = io.open(path, "rb")

    if file == nil then
        return false
    end

    file:close()

    return true
end

local function writeTextFile(path, text)
    local file, openError = io.open(path, "w")

    assert(file, "cannot write " .. path .. ": " .. tostring(openError))
    file:write(text)
    file:close()
end

local function removeFile(path)
    if fileExists(path) then
        local removed, removeError = os.remove(path)

        log(string.format("  removed %s: %s", path, removed and "yes" or tostring(removeError)))
    end
end

local function readTextFile(path)
    local file = io.open(path, "rb")

    if file == nil then
        return nil
    end

    local text = file:read("a")

    file:close()

    return text
end

-- SaveConfigToFile is the only Blueprint-callable function in the game that writes a text file.
-- It is called with no bindings, so this shows where the file lands and its layout, nothing more.
local function testConfigWriter(savedDirectory)
    local controlsPath = savedDirectory .. "CustomizeControls.cfg"
    local controlsBefore = readTextFile(controlsPath)
    local path = savedDirectory .. CONFIG_WRITER_FILE
    local victory = StaticFindObject("/Script/Stalker2.Default__VictoryBPFunctionLibrary")

    assert(isValid(victory), "VictoryBPFunctionLibrary is unavailable")
    victory:SaveConfigToFile({}, path)

    local written = readTextFile(path)

    if written then
        log(string.format("config writer output at %s (%d bytes): %q", path, #written, written:sub(1, 600)))
        removeFile(path)
    else
        log("config writer left no file at " .. path)
    end

    if controlsBefore and readTextFile(controlsPath) ~= controlsBefore then
        writeTextFile(controlsPath, controlsBefore)
        log("SaveConfigToFile rewrote CustomizeControls.cfg; restored the original")
    end
end

-- The engine refuses to instantiate the abstract SaveGame base, so use the first concrete class.
local function findSaveGameClass()
    for _, classPath in ipairs(SAVE_GAME_CLASS_PATHS) do
        local saveGameClass = StaticFindObject(classPath)

        if isValid(saveGameClass) then
            return saveGameClass
        end
    end

    return nil
end

local function testSaveSlots(savedDirectory)
    local gameplay = StaticFindObject("/Script/Engine.Default__GameplayStatics")
    local saveGameClass = findSaveGameClass()

    assert(isValid(gameplay) and isValid(saveGameClass), "save game API is unavailable")

    local saveGame = gameplay:CreateSaveGameObject(saveGameClass)

    assert(isValid(saveGame), "could not create a save game object from " .. saveGameClass:GetFullName())

    for _, candidate in ipairs(SAVE_SLOTS) do
        local path = savedDirectory .. candidate.file

        attempt("slot " .. candidate.slot, function()
            local saved = gameplay:SaveGameToSlot(saveGame, candidate.slot, 0)
            local exists = gameplay:DoesSaveGameExist(candidate.slot, 0)
            local loaded = isValid(gameplay:LoadGameFromSlot(candidate.slot, 0))

            log(string.format("slot %q: saved=%s, game sees it=%s, loads=%s, file at %s=%s",
                candidate.slot, tostring(saved), tostring(exists), tostring(loaded), path, tostring(fileExists(path))))
        end)

        removeFile(path)
    end
end

-- Each step runs a command, then the next step reads the result a second later, because the
-- engine may queue the commands of an executed file for the following frame.
local function runExecSteps(steps, system, original, onFinished)
    local stepIndex = 0

    local function runCommand(command)
        local controller = UEHelpers.GetPlayerController()

        system:ExecuteConsoleCommand(controller, command, controller)
    end

    local function nextStep()
        local reached = system:GetConsoleVariableIntValue(EXEC_CVAR)

        if stepIndex > 0 then
            local finished = steps[stepIndex]

            log(string.format("%s: wanted %d, got %d -> %s",
                finished.label, finished.expected, reached, reached == finished.expected and "WORKS" or "no effect"))

            if finished.path then
                removeFile(finished.path)
            end
        end

        stepIndex = stepIndex + 1

        local step = steps[stepIndex]

        if step == nil then
            runCommand(EXEC_CVAR .. " " .. tostring(original))
            log(string.format("%s restored to %d", EXEC_CVAR, original))
            onFinished()
            return
        end

        if step.path then
            writeTextFile(step.path, EXEC_CVAR .. " " .. tostring(step.expected) .. "\n")
        end

        runCommand(step.command)
        ExecuteWithDelay(EXEC_STEP_DELAY_MS, function()
            ExecuteInGameThread(function()
                attempt("exec step", nextStep)
            end)
        end)
    end

    nextStep()
end

local function testExec(savedDirectory, onFinished)
    local system = StaticFindObject("/Script/Engine.Default__KismetSystemLibrary")

    assert(isValid(system), "KismetSystemLibrary is unavailable")

    local execPath = savedDirectory .. "ModMenuProbe-exec.txt"
    local gscExecPath = savedDirectory .. "ModMenuProbe-xexec.txt"
    local original = system:GetConsoleVariableIntValue(EXEC_CVAR)

    log(string.format("%s starts at %d", EXEC_CVAR, original))
    runExecSteps({
        {
            command = EXEC_CVAR .. " " .. tostring(EXEC_VALUES.console),
            expected = EXEC_VALUES.console,
            label = "plain console command",
        },
        {
            command = "exec \"" .. execPath .. "\"",
            expected = EXEC_VALUES.exec,
            label = "exec <file>",
            path = execPath,
        },
        {
            command = "XExecuteFromFile \"" .. gscExecPath .. "\"",
            expected = EXEC_VALUES.gscExec,
            label = "XExecuteFromFile <file>",
            path = gscExecPath,
        },
    }, system, original, onFinished)
end

local function testPersistence()
    local controller = UEHelpers.GetPlayerController()
    local localAppData = os.getenv("LOCALAPPDATA")
    local victory = StaticFindObject("/Script/Stalker2.Default__VictoryBPFunctionLibrary")

    assert(isValid(controller), "no player controller")
    assert(localAppData, "LOCALAPPDATA is not set")

    local savedDirectory = localAppData .. "\\Stalker2\\Saved\\"

    log("---- persistence test start ----")
    log("game reports Saved as " .. tostring(read(function()
        return victory:VictoryPaths__SavedDir():ToString()
    end, "?")) .. "; testing under " .. savedDirectory)
    attempt("save slots", function()
        testSaveSlots(savedDirectory)
    end)

    -- The config writer runs last: it is the only step that calls an untried native function.
    local function finish()
        attempt("config writer", function()
            testConfigWriter(savedDirectory)
        end)
        log("---- persistence test end ----")
    end

    if not attempt("exec test", function()
        testExec(savedDirectory, finish)
    end) then
        finish()
    end
end

RegisterKeyBind(Key.F7, function()
    ExecuteInGameThread(onProbeKey)
end)

RegisterKeyBind(Key.F7, { ModifierKey.SHIFT }, function()
    ExecuteInGameThread(function()
        attempt("choice row", onRiskyRowKey)
    end)
end)

RegisterKeyBind(Key.F7, { ModifierKey.CONTROL }, function()
    ExecuteInGameThread(function()
        attempt("persistence test", testPersistence)
    end)
end)

log("loaded; F7 probes Options > Game or the pause menu, Shift+F7 adds a choice row, Ctrl+F7 tests settings files")
