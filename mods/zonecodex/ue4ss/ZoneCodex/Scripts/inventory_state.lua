-- What Skif has, read once and shared by every tab. Game thread only.
-- A refresh reads each SID that any inventory tab names, so tabs derive their counts from one
-- snapshot instead of querying the game themselves. GetItemsCountInInventory reports what the
-- backpack holds right now: not equipped gear, not stash contents, and not hidden items such as
-- blueprints. Those come from save_extract.lua, which ZoneCodexSave.asi rewrites from the newest
-- save file.
local Unreal = require("unreal")

local EXTRACT_VERSION = 1

---@class ZoneCodexSaveExtract
---@field carried table<string, integer> Quantity per SID in the backpack when the game saved.
---@field equipped table<string, integer> Quantity per SID in equipment slots when the game saved.
---@field found table<string, boolean> Blueprint SIDs ever picked up.
---@field saveFile string
---@field savedAt integer Unix seconds of the save file's last write.
---@field stash table<string, integer> Quantity per SID in the personal stash when the game saved.

---@class ZoneCodexHoldings
---@field carried ZoneCodexCounts Live backpack quantity plus saved equipped quantity per entry id.
---@field equipped ZoneCodexCounts Saved equipped quantity per entry id; empty without a save extract.
---@field owned ZoneCodexCounts Carried plus stashed per entry id; at least 1 for a found blueprint.
---@field savedAt integer|nil When the stash counts were saved; nil without a save extract.
---@field stash ZoneCodexCounts|nil Stashed quantity per entry id; nil without a save extract.

---@class ZoneCodexInventoryState
---@field carried table<string, integer>|nil Quantity per item SID; nil until a read succeeds.
---@field errorMessage string|nil Why the last read failed.
---@field extractError string|nil Why save_extract.lua could not be used; nil when absent or loaded.
---@field extractPath string|nil
---@field readAt number|nil
---@field readCount integer Successful reads so far.
---@field save ZoneCodexSaveExtract|nil The last valid save extract.
---@field sidCount integer SIDs read by the last refresh.
---@field tabHoldings table<string, ZoneCodexHoldings> Per-tab holdings derived from the snapshot.
local InventoryState = {}
InventoryState.__index = InventoryState

---@param extractPath string|nil Where ZoneCodexSave.asi writes save_extract.lua.
---@return ZoneCodexInventoryState
function InventoryState.new(extractPath)
    return setmetatable({ extractPath = extractPath, readCount = 0, sidCount = 0, tabHoldings = {} }, InventoryState)
end

local function baseTab(tab)
    return tab.source or tab
end

-- Every SID named by a tab that tracks inventory, each once.
---@param tabs ZoneCodexTab[]
---@return string[]
function InventoryState.trackedSids(tabs)
    local sids, seen = {}, {}

    for _, tab in ipairs(tabs) do
        if tab.tracksInventory then
            for _, entry in ipairs(baseTab(tab).entries) do
                for _, sid in ipairs(entry.sids) do
                    if not seen[sid] then
                        seen[sid] = true
                        sids[#sids + 1] = sid
                    end
                end
            end
        end
    end

    return sids
end

---@param now number
---@param maxAgeSeconds number
function InventoryState:isStale(now, maxAgeSeconds)
    return self.readAt == nil or now - self.readAt >= maxAgeSeconds
end

local function readCarried(sids)
    local mediator = StaticFindObject(Unreal.CPP_MEDIATOR)

    if not Unreal.isValid(mediator) then
        return nil, "CppMediator unavailable"
    end

    local pawn = Unreal.playerPawn()

    if not pawn then
        return nil, "no player pawn (main menu or loading?)"
    end

    local carried = {}

    for _, sid in ipairs(sids) do
        local quantity = mediator:GetItemsCountInInventory(pawn, sid)

        if type(quantity) ~= "number" or quantity < 0 then
            return nil, string.format("unexpected count for %s: %s", sid, tostring(quantity))
        end

        if quantity > 0 then
            carried[sid] = math.floor(quantity)
        end
    end

    return carried
end

-- Positive whole quantities keyed by SID; anything else in the file is dropped.
local function quantities(source)
    local result = {}

    for sid, quantity in pairs(type(source) == "table" and source or {}) do
        if type(sid) == "string" and type(quantity) == "number" and quantity >= 1 then
            result[sid] = math.floor(quantity)
        end
    end

    return result
end

-- The extract is data only: it runs with no globals, and only the expected fields are kept.
-- A missing file just means the ASI is not installed or no save exists yet.
---@return ZoneCodexSaveExtract|nil extract
---@return string|nil errorMessage
local function loadExtract(path)
    if not path then
        return nil
    end

    local chunk, loadError = loadfile(path, "t", {})

    if not chunk then
        if tostring(loadError):find("cannot open", 1, true) then
            return nil
        end

        return nil, "save extract unreadable: " .. tostring(loadError)
    end

    local ok, extract = pcall(chunk)

    if not ok or type(extract) ~= "table" or extract.version ~= EXTRACT_VERSION then
        return nil, "save extract has an unexpected format"
    end

    local found = {}

    for sid, isFound in pairs(type(extract.found) == "table" and extract.found or {}) do
        if type(sid) == "string" and isFound == true then
            found[sid] = true
        end
    end

    return {
        carried = quantities(extract.carried),
        equipped = quantities(extract.equipped),
        found = found,
        saveFile = type(extract.saveFile) == "string" and extract.saveFile or "",
        savedAt = type(extract.savedAt) == "number" and math.floor(extract.savedAt) or 0,
        stash = quantities(extract.stash),
    }
end

-- Re-reads every tracked SID and the save extract. A failed live read clears the snapshot, so no
-- tab shows stale counts; a bad extract only drops the stash and blueprint counts.
---@param tabs ZoneCodexTab[]
---@param now number
---@return boolean ok
function InventoryState:refresh(tabs, now)
    local sids = InventoryState.trackedSids(tabs)
    local ok, carried, errorMessage = pcall(readCarried, sids)
    local loaded, extract, extractError = pcall(loadExtract, self.extractPath)

    self.readAt, self.sidCount, self.tabHoldings = now, #sids, {}

    if loaded then
        self.save, self.extractError = extract, extractError
    else
        self.save, self.extractError = nil, tostring(extract)
    end

    if ok and carried then
        self.carried, self.errorMessage = carried, nil
        self.readCount = self.readCount + 1
        return true
    end

    self.carried, self.errorMessage = nil, tostring(ok and errorMessage or carried)
    return false
end

-- Each entry's carried and stashed quantities summed over its SIDs; nil while no snapshot is
-- available. Equipped gear and the stash lag the live backpack count until the next save, so
-- items moved since then can show in two places, or none, for a while.
---@param tab ZoneCodexTab
---@return ZoneCodexHoldings|nil
function InventoryState:holdings(tab)
    if not (self.carried and tab.tracksInventory) then
        return nil
    end

    local source = baseTab(tab)
    local cached = self.tabHoldings[source.id]

    if cached then
        return cached
    end

    local save = self.save
    local holdings = {
        carried = {},
        equipped = {},
        owned = {},
        savedAt = save and save.savedAt,
        stash = save and {} or nil,
    }

    for _, entry in ipairs(source.entries) do
        local carried, equipped, stashed, found = 0, 0, 0, false

        for _, sid in ipairs(entry.sids) do
            carried = carried + (self.carried[sid] or 0)

            if save then
                equipped = equipped + (save.equipped[sid] or 0)
                stashed = stashed + (save.stash[sid] or 0)
                found = found or save.found[sid] == true
            end
        end

        carried = carried + equipped
        holdings.carried[entry.id] = carried
        holdings.equipped[entry.id] = equipped
        holdings.owned[entry.id] = math.max(carried + stashed, found and 1 or 0)

        if holdings.stash then
            holdings.stash[entry.id] = stashed
        end
    end

    self.tabHoldings[source.id] = holdings
    return holdings
end

-- What Skif owns per entry: carried plus stashed, and found blueprints count once.
---@param tab ZoneCodexTab
---@return ZoneCodexCounts|nil
function InventoryState:counts(tab)
    local holdings = self:holdings(tab)
    return holdings and holdings.owned
end

return InventoryState