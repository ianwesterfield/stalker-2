-- ZoneCodex: a PDA encyclopedia of the Zone generated from the game's own data.
-- It lives on the PDA's unused Archive tab; Ctrl+E opens a viewport fallback when that slot is
-- taken or disabled. Input queues plain intents; all UObject access stays on the game-thread poll.
local ArchivePage = require("archive_page")
local Catalog = require("catalog")
local InventoryDrag = require("inventory_drag")
local InventoryLayout = require("inventory_layout")
local InventoryState = require("inventory_state")
local Localizer = require("localizer")
local Model = require("model")
local Overlay = require("overlay")
local Pda = require("pda")
local Unreal = require("unreal")

assert(type(LoopInGameThreadWithDelay) == "function", "ZoneCodex requires UE4SS LoopInGameThreadWithDelay")

local CLAIM_RETRY_SECONDS = 5
local CULTURE_CHECK_SECONDS = 5
local DRAG_POLL_MILLISECONDS = 33
local MAX_QUEUED_INTENTS = 32
local MAX_CLICK_MISS_LOGS = 20
local POLL_MILLISECONDS = 100
local WHEEL_STEP = 3

local MODIFIER_LABELS = { ALT = "Alt", CONTROL = "Ctrl", SHIFT = "Shift" }

-- The Upgrades page's own sounds (BaseGame_UISounds): its category tabs post JournalTabSwitch
-- and picking an upgrade posts UpgradeItemSelect. Its scrolling is silent, so ours is too. Grid
-- pieces pick up and drop with the inventory's own sounds.
local SOUND_ROOT = "/Game/_STALKER2/Audio/WwiseAudio/Events/UI/"
local SOUNDS = {
    pickup = SOUND_ROOT .. "Inventory/SFX_Inventory_Pickup_Item.SFX_Inventory_Pickup_Item",
    place = SOUND_ROOT .. "Inventory/SFX_Inventory_Place_Item.SFX_Inventory_Place_Item",
    select = SOUND_ROOT .. "PDA/SFX_UI_Upgrade/SFX_UI_Upgrade_Switch.SFX_UI_Upgrade_Switch",
    tab = SOUND_ROOT .. "PDA/SFX_PDA_JournalTabSwitch.SFX_PDA_JournalTabSwitch",
}

local NAVIGATION_KEYS = {
    { intent = "previousTab", key = "LEFT_ARROW" },
    { intent = "nextTab", key = "RIGHT_ARROW" },
    { intent = "previousEntry", key = "UP_ARROW" },
    { intent = "nextEntry", key = "DOWN_ARROW" },
    { intent = "previousPage", key = "PAGE_UP" },
    { intent = "nextPage", key = "PAGE_DOWN" },
    { intent = "detailUp", key = "OEM_FOUR" },
    { intent = "detailDown", key = "OEM_SIX" },
}

local source = debug and debug.getinfo and debug.getinfo(1, "S").source or ""
local modDirectory = source:match("^@(.*)[\\/][Ss]cripts[\\/][^\\/]+$") or "ue4ss\\Mods\\ZoneCodex"
local config, templateTabs, fallbacks = Catalog.load(modDirectory)

-- English until the game thread can ask the game for the player's language; see localize().
local tabs = Localizer.resolveTabs(templateTabs, function()
    return nil
end, fallbacks)

-- Codex state is owned by this mod's single Lua state for the whole game session.
local archive
local archiveNotice
local claimedBefore = false
local clickMissLogs = 0
local collectedLogged = false
local detailLineCount = 0
local inventoryState = InventoryState.new(modDirectory .. "\\save_extract.lua")
local layout = InventoryLayout.load(modDirectory .. "\\inventory_layout.lua")
local localizedCulture
local loggedSave
local needsRender = false
local nextClaimAttempt = 0
local nextCultureCheck = 0
local pendingIntents = {}
local reportedErrors = {}
local toggleLabel
local view = Model.new(#tabs)

local function queue(intent)
    if #pendingIntents < MAX_QUEUED_INTENTS then
        pendingIntents[#pendingIntents + 1] = intent
    end
end

local function bind(keyName, intent)
    if not Key[keyName] then
        Unreal.log("UE4SS has no Key." .. keyName .. "; '" .. intent .. "' is unbound")
        return false
    end

    RegisterKeyBind(Key[keyName], function()
        queue(intent)
    end)

    return true
end

local function report(name, errorMessage)
    if errorMessage == nil then
        reportedErrors[name] = nil
    elseif reportedErrors[name] ~= errorMessage then
        reportedErrors[name] = errorMessage
        Unreal.log(name .. " ERROR: " .. errorMessage)
    end
end

-- Another mod owning the Archive slot is expected, not an error; say so once per change.
local function noteArchive(message)
    if message and message ~= archiveNotice then
        Unreal.log(message)
    end

    archiveNotice = message
end

-- The Archive page and the fallback overlay fit different numbers of list rows and detail lines.
local function listRowCount()
    return archive and config.ArchiveRows or config.VisibleRows
end

local function detailLineLimit()
    return archive and config.ArchiveDetailLines or config.VisibleRows
end

-- Game text follows the player's language: templates are re-expanded the first time the culture
-- is read and whenever it changes. Entries re-sort by localized name, so the view starts over.
local function localize(now)
    if now < nextCultureCheck then
        return
    end

    nextCultureCheck = now + CULTURE_CHECK_SECONDS

    local culture = Unreal.currentCulture() or "unknown"

    if culture == localizedCulture then
        return
    end

    local resolved, stats = Localizer.resolveTabs(templateTabs, Unreal.localizedText, fallbacks)
    local tabIndex = view.tabIndex

    tabs, localizedCulture = resolved, culture
    view = Model.new(#tabs)
    view.tabIndex = tabIndex
    inventoryState.readAt, needsRender = nil, true
    Unreal.log(
        string.format("text language %s: %d game strings, %d English fallbacks", culture, stats.localized, stats.fallback)
    )
end

local function closeViewport(reason)
    if Overlay.isShown() then
        Overlay.hide()

        if reason then
            Unreal.log("closed: " .. reason)
        end
    end
end

local function openViewport(pdaOpen)
    if #tabs == 0 then
        Unreal.log("nothing to show: codex_data.lua is missing or empty")
        return
    end

    if config.RequirePda and not pdaOpen then
        Unreal.log("open the PDA first (" .. Pda.describe() .. "); or set RequirePda = false in config.lua")
        return
    end

    local controller = Unreal.playerController()

    if not controller then
        Unreal.log("no player controller yet; try again in game")
        return
    end

    Overlay.show(controller, { lineHeight = config.LineHeight, tabCount = #tabs, visibleRows = config.VisibleRows })
    inventoryState.readAt, needsRender = nil, true
end

local function claimArchive(bookView, now)
    if now < nextClaimAttempt then
        return
    end

    nextClaimAttempt = now + CLAIM_RETRY_SECONDS

    local candidate = Pda.archive(bookView)

    if not candidate then
        noteArchive("PDA Archive tab not found (game update?); use " .. toggleLabel .. " instead")
        return
    end

    local owner = Pda.archiveOwner(candidate, claimedBefore)

    if owner then
        noteArchive(owner .. "; ZoneCodex stays on " .. toggleLabel .. " instead")
        return
    end

    local controller = Unreal.playerController()

    if not controller then
        return
    end

    local titles = {}

    for index, tab in ipairs(tabs) do
        titles[index] = tab.title
    end

    closeViewport("moving to the PDA Archive tab")
    ArchivePage.show(candidate, controller, { popupDelay = config.PopupDelaySeconds, rows = config.ArchiveRows, tabTitles = titles })
    Pda.hidePlaceholder(candidate)
    archive, claimedBefore = candidate, true
    inventoryState.readAt, needsRender = nil, true
    noteArchive(nil)
    Unreal.log("added to the PDA Archive tab")
end

local layoutSaveLogged = false

local function saveLayout()
    local saved, saveError = layout:save()

    if not saved and saveError and not layoutSaveLogged then
        layoutSaveLogged = true
        Unreal.log("inventory layout not saved (" .. saveError .. "); it lasts this session only")
    end
end

local function playSound(name)
    if config.Sounds then
        Unreal.playSound(SOUNDS[name])
    end
end

local gridDrag = InventoryDrag.new(layout, {
    onDrop = function()
        saveLayout()
        playSound("place")
    end,
    onPickup = function()
        playSound("pickup")
    end,
})

local caliberNamesBySource = setmetatable({}, { __mode = "k" })

-- Gun and ammo names per caliber across the whole tab, owned or not, for the item popup.
local function caliberNames(tab)
    local source = tab.source or tab
    local names = caliberNamesBySource[source]

    if names then
        return names
    end

    local lists = { ammo = {}, guns = {} }

    for _, item in ipairs(source.entries) do
        local grid = item.grid

        if grid and grid.caliber ~= "" then
            local list = lists[grid.stack == 1 and "guns" or "ammo"]

            list[grid.caliber] = list[grid.caliber] or {}
            table.insert(list[grid.caliber], item.name)
        end
    end

    names = { ammo = {}, guns = {} }

    for kind, byCaliber in pairs(lists) do
        for caliber, list in pairs(byCaliber) do
            names[kind][caliber] = table.concat(list, ", ")
        end
    end

    caliberNamesBySource[source] = names
    return names
end

local splitGroupsBySource = setmetatable({}, { __mode = "k" })

-- Whether a category's catalog has items for the side pane, owned or not, so its panes keep their
-- widths as items come and go.
local function hasSidePane(tab, group)
    local source = tab.source or tab
    local groups = splitGroupsBySource[source]

    if not groups then
        groups = {}

        for _, item in ipairs(source.entries) do
            if item.grid and item.grid.pane == 2 then
                groups[item.group] = true
            end
        end

        splitGroupsBySource[source] = groups
    end

    return groups[group] == true
end

-- Page grid items for placed pieces.
local function gridItems(pieces, names)
    local items = {}

    for index, piece in ipairs(pieces) do
        local grid = piece.entry.grid or { caliber = "", cost = 0, stack = 1, weight = 0 }
        local isGun = grid.caliber ~= "" and grid.stack == 1

        items[index] = {
            caliber = piece.caliber,
            count = piece.count,
            equipped = piece.equipped,
            height = piece.height,
            icon = piece.entry.icon,
            iconLayers = grid.iconLayers or {},
            key = piece.key,
            onPerson = piece.onPerson,
            popup = {
                ammo = isGun and names.ammo[grid.caliber] or "",
                cost = grid.cost or 0,
                description = piece.entry.description,
                fitting = not isGun and grid.caliber ~= "" and names.guns[grid.caliber] or "",
                name = piece.entry.name,
                weight = grid.weight or 0,
            },
            width = piece.width,
            x = piece.x,
            y = piece.y,
        }
    end

    return items
end

-- An inventory category's owned items, placed on its persistent grids: one filling the width,
-- or a main grid with a side grid (throwables beside guns and ammo), each laid out on its own.
local function gridContent(tab, entry, tabCounts, holdings)
    local columns = ArchivePage.gridColumns(hasSidePane(tab, entry.group))
    local names = caliberNames(tab)
    local members, grids, panes = {}, {}, {}

    for paneIndex = 1, #columns do
        members[paneIndex] = {}
    end

    for _, member in ipairs(entry.members) do
        local paneIndex = math.min(member.grid and member.grid.pane or 1, #columns)

        table.insert(members[paneIndex], member)
    end

    for paneIndex, paneColumns in ipairs(columns) do
        local key = paneIndex == 1 and entry.group or entry.group .. "/pane" .. paneIndex
        local pieces = InventoryLayout.pieces(members[paneIndex], tabCounts or {}, paneColumns, holdings)
        local rows = ArchivePage.gridRows(layout:arrange(key, pieces, paneColumns))

        grids[paneIndex] = { columns = paneColumns, pieces = gridItems(pieces, names), rows = rows }
        panes[paneIndex] = { columns = paneColumns, key = key, pieces = pieces, rows = rows }
    end

    saveLayout()
    gridDrag:show({ category = entry.group, panes = panes })
    return grids
end

local function navigate(intent)
    local rows = listRowCount()
    local detailLines = detailLineLimit()
    if intent == "previousTab" or intent == "nextTab" then
        Model.switchTab(view, tabs, intent == "nextTab" and 1 or -1)
    elseif intent == "previousEntry" or intent == "nextEntry" then
        Model.move(view, tabs, intent == "nextEntry" and 1 or -1, rows)
    elseif intent == "previousPage" or intent == "nextPage" then
        Model.move(view, tabs, intent == "nextPage" and rows or -rows, rows)
    elseif intent == "detailUp" or intent == "detailDown" then
        local direction = intent == "detailDown" and 1 or -1

        -- The page's scroll panel moves by itself; the overlay and fallback page by line.
        if not (archive and ArchivePage.scrollDetail(direction)) then
            Model.scrollDetail(view, direction * (detailLines - 2), detailLineCount, detailLines)
        end
    elseif intent == "click" then
        local kind, index, mouse = ArchivePage.clickTarget()

        if kind == "cell" then
            gridDrag:click(index)
        elseif kind == "tab" then
            gridDrag:cancel()
            Model.selectTab(view, tabs, index)
        elseif kind == "row" then
            gridDrag:cancel()
            Model.selectRow(view, tabs, index, rows)
        elseif gridDrag:isActive() then
            gridDrag:cancel()
        elseif clickMissLogs < MAX_CLICK_MISS_LOGS then
            -- Clicks elsewhere on the PDA land here too; the position tells them apart.
            clickMissLogs = clickMissLogs + 1
            local position = mouse and string.format("%.0f,%.0f", mouse.X, mouse.Y) or "unavailable"
            Unreal.log("click matched no tab or row (cursor " .. position .. "; hover " .. ArchivePage.hoverReport() .. ")")
        end
    end

    needsRender = true
end

-- A grouped tab is rebuilt only when an entry changes section, so the selection and scroll hold
-- still between refreshes. The first grouping starts at the top, under the first header.
local function regroup(tabIndex, tabCounts)
    local tab = tabs[tabIndex]
    local grouped = Model.arrange(tab, tabCounts)

    if grouped.arrangement == tab.arrangement then
        return
    end

    local selected = tab.entries[view.selections[tabIndex]]
    tabs[tabIndex] = grouped

    if tab.arrangement == nil or not (selected and Model.selectEntry(view, tabs, selected.id, listRowCount())) then
        view.selections[tabIndex], view.offsets[tabIndex] = 1, 0
        Model.move(view, tabs, 0, listRowCount())
    end

    if tab.groupCollected and tabCounts and not collectedLogged then
        collectedLogged = true
        Unreal.log(
            string.format(
                "%s: %s (compare with PDA Statistics)",
                grouped.title,
                Model.listStatus(grouped, view, tabCounts, listRowCount())
            )
        )
    end
end

-- One read of every tracked item feeds all tabs; grouped tabs re-arrange from the new snapshot.
local function refreshCounts(now)
    local clock = os.clock or function() return 0 end
    local started = clock()
    local ok = inventoryState:refresh(tabs, now)
    local save = inventoryState.save

    report("inventory", inventoryState.errorMessage)
    report("save extract", inventoryState.extractError)

    if save and loggedSave ~= save.saveFile .. "@" .. save.savedAt then
        local stashKinds, foundCount = 0, 0

        for _ in pairs(save.stash) do
            stashKinds = stashKinds + 1
        end

        for _ in pairs(save.found) do
            foundCount = foundCount + 1
        end

        loggedSave = save.saveFile .. "@" .. save.savedAt
        collectedLogged = false
        Unreal.log(string.format("save extract: %s, %d stash kinds, %d blueprints found", save.saveFile, stashKinds, foundCount))
    end

    if ok and inventoryState.readCount == 1 then
        Unreal.log(
            string.format(
                "inventory: read %d items in %.0f ms",
                inventoryState.sidCount,
                (clock() - started) * 1000
            )
        )
    end

    for tabIndex, tab in ipairs(tabs) do
        if tab.groupCollected or tab.groupOwned then
            regroup(tabIndex, inventoryState:counts(tab))
        end
    end

    needsRender = true
end

local PAGE_CONTROLS = "Click, wheel or arrows: browse     PgUp/PgDn: page     Q/E: PDA pages"

local function renderPage(tab, entry, tabCounts)
    local rows, lines = config.ArchiveRows, config.ArchiveDetailLines
    local holdings = inventoryState:holdings(tab)
    local bodyLines = Model.detailBody(tab, entry, tabCounts, config.ArchiveDetailColumns, holdings)
    local subtitle = tab.title
    local owned = tabCounts and tabCounts[entry.id]
    local grids = entry.members and ArchivePage.hasGrid() and gridContent(tab, entry, tabCounts, holdings) or nil

    if not grids then
        gridDrag:show(nil)
    end

    local body

    if tab.groupCollected and tabCounts then
        subtitle = subtitle .. ((tabCounts[entry.id] or 0) > 0 and "  |  Collected" or "  |  Not found yet")
    elseif entry.members then
        for _, fact in ipairs(entry.facts) do
            subtitle = subtitle .. "  |  " .. fact[2]
        end
    elseif owned and owned > 0 then
        subtitle = subtitle .. "  |  Owned: " .. owned
    end

    -- Mutants picture their render beside the text and keep the trophy part in the header.
    local headerIcon = entry.detailIcon ~= "" and entry.detailIcon or (entry.image == "" and entry.icon or "")

    detailLineCount = #bodyLines

    if ArchivePage.hasDetailScroll() then
        body = table.concat(bodyLines, "\n")
    else
        Model.scrollDetail(view, 0, detailLineCount, lines)
        body = Model.detailText(bodyLines, view, lines)
    end

    ArchivePage.setContent({
        controls = PAGE_CONTROLS,
        detail = {
            body = body,
            grids = grids,
            icon = headerIcon,
            image = entry.image,
            key = tab.id .. "/" .. entry.id,
            subtitle = subtitle,
            title = entry.name,
        },
        maskIcons = tab.maskIcons,
        plainRows = tab.groupOwned,
        rows = Model.rowItems(tab, view, tabCounts, rows),
        selectedTab = view.tabIndex,
        status = tab.title .. "     " .. Model.listStatus(tab, view, tabCounts, rows),
    })
end

local function renderViewport(tab, entry, tabCounts)
    local rows = config.VisibleRows
    local detailLines = Model.detailLines(tab, entry, tabCounts, config.DetailColumns, inventoryState:holdings(tab))
    local controls = "Left/Right tab   Up/Down select   PgUp/PgDn page   [ ] scroll details   " .. toggleLabel .. " close"

    detailLineCount = #detailLines
    Model.scrollDetail(view, 0, detailLineCount, rows)
    Overlay.setTexts({
        detail = Model.detailText(detailLines, view, rows),
        header = Model.headerText(tabs, view, tabCounts, rows, controls),
        rows = Model.listRows(tab, view, tabCounts, rows),
        tabs = Model.tabLabels(tabs, view),
    })
end

-- Selections compare by entry id, so regrouping a list under the cursor plays no sound.
local function viewSnapshot()
    local tabIndex = view.tabIndex
    local entry = tabs[tabIndex] and Model.selectedEntry(tabs, view)

    return {
        selection = entry and entry.id,
        tabIndex = tabIndex,
    }
end

-- One Upgrades sound per poll: a tab switch wins over a selection change; scrolling is silent.
local function playChangeSound(before)
    if not config.Sounds then
        return
    end

    local after = viewSnapshot()
    local sound

    if after.tabIndex ~= before.tabIndex then
        sound = SOUNDS.tab
    elseif after.selection ~= before.selection then
        sound = SOUNDS.select
    end

    if sound then
        Unreal.playSound(sound)
    end
end

local function render()
    local tab = tabs[view.tabIndex]
    local tabCounts = inventoryState:counts(tab)

    -- Headers are never selected; a list regrouped elsewhere can leave the index on one.
    if Model.selectedEntry(tabs, view).header then
        Model.move(view, tabs, 0, listRowCount())
    end

    local entry = Model.selectedEntry(tabs, view)

    if archive then
        renderPage(tab, entry, tabCounts)
    else
        renderViewport(tab, entry, tabCounts)
    end

    needsRender = false
end

local function tick(now)
    local intents = pendingIntents
    pendingIntents = {}

    local pageGone = archive ~= nil and not Unreal.isValid(archive.page)
    local pageLost = archive ~= nil and (pageGone or not ArchivePage.isAlive())

    if (Overlay.isShown() and not Overlay.isAlive()) or pageLost then
        Overlay.hide()
        ArchivePage.hide()
        Pda.reset()
        -- A surviving page keeps our shown Archive button, so re-adding must not read it as foreign.
        archive, claimedBefore, nextClaimAttempt = nil, claimedBefore and not pageGone, 0
        Unreal.log("codex widgets were destroyed (level change?); will re-add them")
    end

    local bookView = Pda.find(now)
    local pdaOpen = bookView ~= nil and Pda.isOpen(bookView)

    if pdaOpen or Overlay.isShown() or #intents > 0 then
        localize(now)
    end

    if pdaOpen and config.UseArchiveTab and #tabs > 0 then
        if not archive then
            claimArchive(bookView, now)
        end

        if archive then
            Pda.showArchiveButton(archive)
        end
    end

    local pageActive = archive ~= nil and pdaOpen and Pda.isArchiveActive(archive)

    if not pageActive then
        gridDrag:cancel()
        ArchivePage.forgetHover()
    end

    local before = viewSnapshot()

    for _, intent in ipairs(intents) do
        if intent == "toggle" then
            if archive then
                Unreal.log("ZoneCodex is on the PDA's Archive tab; " .. toggleLabel .. " is only the fallback")
            elseif Overlay.isShown() then
                closeViewport()
            else
                openViewport(pdaOpen)
            end
        elseif pageActive or Overlay.isShown() then
            navigate(intent)
        end
    end

    if Overlay.isShown() and config.RequirePda and not pdaOpen then
        closeViewport("PDA closed")
        return
    end

    if pageActive then
        local listNotches = ArchivePage.takeWheel()

        if listNotches ~= 0 then
            Model.scrollList(view, tabs, listNotches * WHEEL_STEP, listRowCount())
            needsRender = true
        end

        playChangeSound(before)
    end

    if not (pageActive or Overlay.isShown()) then
        return
    end

    if inventoryState:isStale(now, config.RefreshSeconds) then
        refreshCounts(now)
    end

    if needsRender then
        render()
    end

    if pageActive then
        ArchivePage.updateHover()
        needsRender = gridDrag:update() or needsRender
    end
end

local toggleKey = config.Key
local modifier = config.Modifier

if not Key[toggleKey] then
    Unreal.log("unknown Key '" .. toggleKey .. "' in config.lua; using E")
    toggleKey = "E"
end

if modifier ~= "" and not (ModifierKey and ModifierKey[modifier]) then
    Unreal.log("unknown Modifier '" .. modifier .. "' in config.lua; using CONTROL")
    modifier = "CONTROL"
end

if modifier == "" then
    toggleLabel = toggleKey
    bind(toggleKey, "toggle")
else
    toggleLabel = (MODIFIER_LABELS[modifier] or modifier) .. "+" .. toggleKey
    RegisterKeyBind(Key[toggleKey], { ModifierKey[modifier] }, function()
        queue("toggle")
    end)
end

for _, binding in ipairs(NAVIGATION_KEYS) do
    bind(binding.key, binding.intent)
end

local clickOk, clickError = pcall(function()
    RegisterKeyBind(Key.LEFT_MOUSE_BUTTON, function()
        queue("click")
    end)
end)

if not clickOk then
    Unreal.log("click keybind unavailable (" .. tostring(clickError) .. "); use the arrow keys")
end

LoopInGameThreadWithDelay(POLL_MILLISECONDS, function()
    local ok, errorMessage = pcall(tick, os.time())

    report("poll", not ok and tostring(errorMessage) or nil)

    -- Page widgets only show on the Archive tab, so only the viewport fallback is torn down here.
    if not ok and Overlay.isShown() then
        local closed, closeError = pcall(closeViewport, "error")

        if not closed then
            Unreal.log("cleanup ERROR: " .. tostring(closeError))
        end
    end

    return false
end)

-- A carried piece follows the cursor faster than the main poll; idle otherwise.
LoopInGameThreadWithDelay(DRAG_POLL_MILLISECONDS, function()
    if gridDrag:isActive() then
        local ok, errorMessage = pcall(function()
            ArchivePage.updateHover()
            needsRender = gridDrag:update() or needsRender
        end)

        report("drag", not ok and tostring(errorMessage) or nil)
    end

    return false
end)

local entryCount = 0

for _, tab in ipairs(tabs) do
    entryCount = entryCount + #tab.entries
end

Unreal.log(string.format("%d tabs, %d entries; PDA Archive tab, or %s as a fallback", #tabs, entryCount, toggleLabel))
