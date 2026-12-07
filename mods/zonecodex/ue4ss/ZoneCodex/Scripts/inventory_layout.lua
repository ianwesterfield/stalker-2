-- Inventory grid placement that persists: every piece keeps the cell it was first given, across
-- refreshes and game sessions, and new pieces take the first free spot. Pieces are keyed by
-- item id and copy number, so a second rifle or a split ammo stack gets a spot of its own.
local InventoryLayout = {}
InventoryLayout.__index = InventoryLayout

-- Bounds the widgets one category can need; quantities past it show on the last piece.
local MAX_PIECES_PER_ITEM = 12
local SAVE_VERSION = 1

---@class ZoneCodexGridPiece
---@field caliber string
---@field count integer Items in this piece: 1 for single items, up to the stack size otherwise.
---@field entry ZoneCodexEntry
---@field equipped boolean True for copies in an equipment slot when the game last saved.
---@field height integer
---@field key string Item id and copy number ("AK74#2"), the placement's persistent key.
---@field onPerson integer How many of count Skif carries; the rest are in the stash.
---@field width integer
---@field x integer|nil 0-based column, set by arrange.
---@field y integer|nil 0-based row, set by arrange.

local function readSaved(path)
    if type(loadfile) ~= "function" then
        return {}
    end

    -- An empty environment: the file is data, so it can't reach any global.
    local chunkOk, chunk = pcall(loadfile, path, "t", {})

    if not chunkOk or not chunk then
        return {}
    end

    local ok, saved = pcall(chunk)

    if not ok or type(saved) ~= "table" or saved.version ~= SAVE_VERSION or type(saved.categories) ~= "table" then
        return {}
    end

    local placements = {}

    for category, pieces in pairs(saved.categories) do
        if type(category) == "string" and type(pieces) == "table" then
            placements[category] = {}

            for key, cell in pairs(pieces) do
                if type(key) == "string" and type(cell) == "table" and math.type(cell[1]) == "integer" and math.type(cell[2]) == "integer" then
                    placements[category][key] = { x = cell[1], y = cell[2] }
                end
            end
        end
    end

    return placements
end

---@param path string The layout file; missing or unreadable starts an empty layout.
function InventoryLayout.load(path)
    return setmetatable({ dirty = false, path = path, placements = readSaved(path) }, InventoryLayout)
end

-- The grid pieces for owned items: one per copy of a single item, one per full or partial stack.
-- The first copies of an item are the carried ones, equipped first, so a stack holding any
-- equipped copy is marked and one stack at most is split between Skif and the stash.
---@param members ZoneCodexEntry[] Owned items, in catalog order.
---@param counts ZoneCodexCounts Owned quantity per entry id.
---@param columns integer The grid's width; wider pieces are narrowed to it.
---@param holdings ZoneCodexHoldings|nil Carried and equipped quantities; nil counts all as carried.
---@return ZoneCodexGridPiece[]
function InventoryLayout.pieces(members, counts, columns, holdings)
    local pieces = {}

    for _, member in ipairs(members) do
        local grid = member.grid or { caliber = "", height = 1, stack = 1, width = 1 }
        local quantity = counts[member.id] or 0
        local carriedCount = holdings and holdings.carried[member.id] or quantity
        local equippedCount = holdings and holdings.equipped[member.id] or 0
        local pieceCount = math.min(MAX_PIECES_PER_ITEM, math.ceil(quantity / grid.stack))

        for copy = 1, pieceCount do
            local first = (copy - 1) * grid.stack

            -- The last piece holds the remainder, including any past MAX_PIECES_PER_ITEM.
            local count = copy < pieceCount and grid.stack or quantity - first

            pieces[#pieces + 1] = {
                caliber = grid.caliber,
                count = count,
                entry = member,
                equipped = first < equippedCount,
                height = grid.height,
                key = member.id .. "#" .. copy,
                onPerson = math.max(0, math.min(count, carriedCount - first)),
                width = math.min(grid.width, columns),
            }
        end
    end

    return pieces
end

-- New pieces are placed gun first, then the ammo that fits it, so a fresh grid pairs them.
local function placementOrder(pieces)
    local ordered, taken = {}, {}

    local function take(piece)
        if not taken[piece] then
            taken[piece] = true
            ordered[#ordered + 1] = piece
        end
    end

    for _, piece in ipairs(pieces) do
        if piece.caliber ~= "" and piece.entry.grid and piece.entry.grid.stack == 1 then
            take(piece)

            for _, other in ipairs(pieces) do
                if other.caliber == piece.caliber then
                    take(other)
                end
            end
        end
    end

    for _, piece in ipairs(pieces) do
        take(piece)
    end

    return ordered
end

-- Sets each piece's x and y. Remembered cells are kept when still free; the rest go to the first
-- free spot, scanning rows top to bottom, and are remembered.
---@param category string The layout's key: a category, or a category's side pane.
---@param pieces ZoneCodexGridPiece[]
---@param columns integer
---@return integer rows Rows the placed pieces span.
function InventoryLayout:arrange(category, pieces, columns)
    local remembered = self.placements[category] or {}
    local occupied, unplaced, rows = {}, {}, 0

    self.placements[category] = remembered

    local function fits(piece, x, y)
        if x < 0 or y < 0 or x + piece.width > columns then
            return false
        end

        for row = y, y + piece.height - 1 do
            for column = x, x + piece.width - 1 do
                if occupied[row * columns + column] then
                    return false
                end
            end
        end

        return true
    end

    local function occupy(piece, x, y)
        for row = y, y + piece.height - 1 do
            for column = x, x + piece.width - 1 do
                occupied[row * columns + column] = true
            end
        end

        piece.x, piece.y = x, y
        rows = math.max(rows, y + piece.height)
    end

    for _, piece in ipairs(pieces) do
        local cell = remembered[piece.key]

        if cell and fits(piece, cell.x, cell.y) then
            occupy(piece, cell.x, cell.y)
        else
            unplaced[#unplaced + 1] = piece
        end
    end

    for _, piece in ipairs(placementOrder(unplaced)) do
        local y = 0

        while not piece.x do
            for x = 0, columns - piece.width do
                if fits(piece, x, y) then
                    occupy(piece, x, y)
                    break
                end
            end

            y = y + 1
        end

        remembered[piece.key] = { x = piece.x, y = piece.y }
        self.dirty = true
    end

    return rows
end

local function findPiece(pieces, key)
    for _, piece in ipairs(pieces) do
        if piece.key == key then
            return piece
        end
    end

    return nil
end

-- Whether an arranged piece fits at a cell: inside the grid's columns and shown rows, and over
-- no other piece. Its own current cells count as free.
---@param pieces ZoneCodexGridPiece[] The category's arranged pieces, the moved one included.
---@param key string
---@param x integer
---@param y integer
---@param rows integer Rows the grid shows.
---@param columns integer
---@return boolean
function InventoryLayout.fits(pieces, key, x, y, rows, columns)
    local moving = findPiece(pieces, key)

    if not moving or x < 0 or y < 0 or x + moving.width > columns or y + moving.height > rows then
        return false
    end

    for _, other in ipairs(pieces) do
        local overlaps = other ~= moving
            and other.x and other.y
            and x < other.x + other.width and other.x < x + moving.width
            and y < other.y + other.height and other.y < y + moving.height

        if overlaps then
            return false
        end
    end

    return true
end

-- Moves an arranged piece to a cell where it fits, and remembers it there.
---@param category string
---@param pieces ZoneCodexGridPiece[]
---@param key string
---@param x integer
---@param y integer
---@param rows integer
---@param columns integer
---@return boolean moved
function InventoryLayout:move(category, pieces, key, x, y, rows, columns)
    if not InventoryLayout.fits(pieces, key, x, y, rows, columns) then
        return false
    end

    local moving = findPiece(pieces, key)

    moving.x, moving.y = x, y
    self.placements[category] = self.placements[category] or {}
    self.placements[category][key] = { x = x, y = y }
    self.dirty = true
    return true
end

-- Writes the layout when it changed. Best effort: a failed write keeps the layout in memory.
---@return boolean saved
---@return string|nil errorMessage
function InventoryLayout:save()
    if not self.dirty then
        return false
    end

    if not (io and io.open) then
        return false, "io unavailable"
    end

    local lines = {
        "-- ZoneCodex inventory grid: each piece's remembered cell { column, row }. Safe to delete.",
        "return {",
        "    categories = {",
    }
    local categories = {}

    for category in pairs(self.placements) do
        categories[#categories + 1] = category
    end

    table.sort(categories)

    for _, category in ipairs(categories) do
        local keys = {}

        for key in pairs(self.placements[category]) do
            keys[#keys + 1] = key
        end

        table.sort(keys)
        lines[#lines + 1] = string.format("        [%q] = {", category)

        for _, key in ipairs(keys) do
            local cell = self.placements[category][key]
            lines[#lines + 1] = string.format("            [%q] = { %d, %d },", key, cell.x, cell.y)
        end

        lines[#lines + 1] = "        },"
    end

    lines[#lines + 1] = "    },"
    lines[#lines + 1] = "    version = " .. SAVE_VERSION .. ","
    lines[#lines + 1] = "}"

    local ok, saveError = pcall(function()
        local file = assert(io.open(self.path, "w"))

        file:write(table.concat(lines, "\n"), "\n")
        file:close()
    end)

    if not ok then
        return false, tostring(saveError)
    end

    self.dirty = false
    return true
end

return InventoryLayout
