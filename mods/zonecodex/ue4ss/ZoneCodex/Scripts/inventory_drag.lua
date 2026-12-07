-- Drag and drop on the inventory grid. Pressing on a piece picks it up; holding the button drags
-- it and releasing on another cell drops it. A release where it was picked up, off the grid, or
-- an unreadable button state puts it back, as does a drop that doesn't fit or one off the piece's
-- own pane: a category's panes keep their items apart.
local ArchivePage = require("archive_page")
local InventoryLayout = require("inventory_layout")
local Unreal = require("unreal")

---@class ZoneCodexShownPane
---@field columns integer
---@field key string The pane's layout key.
---@field pieces ZoneCodexGridPiece[] The layout's pieces, as placed.
---@field rows integer Rows the pane draws.

---@class ZoneCodexShownGrid
---@field category string The inventory category the grid shows.
---@field panes ZoneCodexShownPane[]

---@class ZoneCodexCarriedPiece
---@field aim { column: integer, row: integer }|nil The cell under the cursor at the last poll.
---@field category string
---@field grabX integer Column offset of the grabbed cell within the piece.
---@field grabY integer Row offset of the grabbed cell within the piece.
---@field key string
---@field pane integer
---@field startColumn integer
---@field startRow integer

---@class ZoneCodexInventoryDrag
---@field carried ZoneCodexCarriedPiece|nil
---@field grid ZoneCodexShownGrid|nil
---@field layout table
---@field onDrop fun() Called after a piece lands in a new cell.
---@field onPickup fun() Called when a piece is picked up.
local InventoryDrag = {}
InventoryDrag.__index = InventoryDrag

---@param layout table The persistent InventoryLayout pieces move in.
---@param callbacks { onDrop: fun(), onPickup: fun() }
---@return ZoneCodexInventoryDrag
function InventoryDrag.new(layout, callbacks)
    return setmetatable({
        layout = layout,
        onDrop = callbacks.onDrop,
        onPickup = callbacks.onPickup,
    }, InventoryDrag)
end

---@return boolean
function InventoryDrag:isActive()
    return self.carried ~= nil
end

-- Puts a carried piece back where it was.
function InventoryDrag:cancel()
    if self.carried then
        self.carried = nil
        ArchivePage.setDrag(nil)
    end
end

-- The grid now on the page, or nil when none is. A carried piece belongs to one category;
-- showing any other puts it back.
---@param grid ZoneCodexShownGrid|nil
function InventoryDrag:show(grid)
    self.grid = grid

    if self.carried and not (grid and grid.category == self.carried.category) then
        self:cancel()
    end
end

-- The hovered cell when it's in the carried piece's pane, or nil.
---@return integer|nil column
---@return integer|nil row
function InventoryDrag:aimedCell()
    local column, row, pane = ArchivePage.hoveredGridCell()

    if pane ~= self.carried.pane then
        return nil
    end

    return column, row
end

-- Where the carried piece's top-left would land with the cursor on the given cell: that cell minus
-- where the piece was grabbed.
---@param column integer|nil
---@param row integer|nil
---@return integer|nil x
---@return integer|nil y
function InventoryDrag:dropCell(column, row)
    if not column then
        return nil
    end

    return column - self.carried.grabX, row - self.carried.grabY
end

-- Drops the carried piece with the cursor on the given cell; one that doesn't fit there goes
-- back.
---@param column integer
---@param row integer
---@return boolean needsRender
function InventoryDrag:drop(column, row)
    local carried = self.carried
    local pane = self.grid and self.grid.panes[carried.pane]
    local x, y = self:dropCell(column, row)
    local moved = x ~= nil and pane ~= nil and self.layout:move(pane.key, pane.pieces, carried.key, x, y, pane.rows, pane.columns)

    self:cancel()

    if moved then
        self.onDrop()
    end

    return true
end

-- Follows the carried piece; call after the page's hover update.
---@return boolean needsRender The piece landed or went back, so the grid should be redrawn.
function InventoryDrag:update()
    local carried = self.carried

    if not carried then
        return false
    end

    local down = Unreal.isLeftMouseDown()

    if not down then
        -- Hover can come back stale on release, above all after the grid scrolled under the
        -- cursor, so the piece lands where the last held poll showed it.
        local aim = carried.aim

        if down == nil or not aim or (aim.column == carried.startColumn and aim.row == carried.startRow) then
            self:cancel()
            return true
        end

        return self:drop(aim.column, aim.row)
    end

    local column, row = self:aimedCell()
    local pane = self.grid.panes[carried.pane]

    carried.aim = column and { column = column, row = row } or nil

    local x, y = self:dropCell(column, row)

    ArchivePage.setDrag({
        grabX = carried.grabX,
        grabY = carried.grabY,
        key = carried.key,
        pane = carried.pane,
        valid = x ~= nil and InventoryLayout.fits(pane.pieces, carried.key, x, y, pane.rows, pane.columns),
        x = x,
        y = y,
    })
    return false
end

-- A press on a grid cell picks up the piece there, if the button is still held; a quick click
-- moves nothing.
---@param cellIndex integer
---@return boolean needsRender
function InventoryDrag:click(cellIndex)
    self:cancel()

    local column, row, item, pane = ArchivePage.gridCell(cellIndex)

    if not (item and self.grid and self.grid.panes[pane]) or not Unreal.isLeftMouseDown() then
        return false
    end

    self.carried = {
        category = self.grid.category,
        grabX = column - item.x,
        grabY = row - item.y,
        key = item.key,
        pane = pane,
        startColumn = column,
        startRow = row,
    }
    self.onPickup()
    return self:update()
end

return InventoryDrag
