-- Pure master/detail state and text layout. No Unreal access, so it is safe anywhere.
local Model = {}

local ELLIPSIS = "..."
local NAME_COLUMNS = 30
local ROW_NAME_COLUMNS = 36
local ROW_SUBTITLE_COLUMNS = 52

---@class ZoneCodexView
---@field detailOffset integer First visible detail line (0-based).
---@field offsets integer[] First visible list row per tab (0-based).
---@field selections integer[] Selected entry per tab.
---@field tabIndex integer

---@alias ZoneCodexCounts table<string, integer> Owned quantity per entry id; nil table = unknown.

local function clamp(value, minimum, maximum)
    return math.max(minimum, math.min(maximum, value))
end

local function length(text)
    return utf8.len(text) or #text
end

local function prefix(text, characters)
    local cutoff = utf8.offset(text, characters + 1)

    if cutoff then
        return text:sub(1, cutoff - 1)
    end

    return text
end

---@param tabCount integer
---@return ZoneCodexView
function Model.new(tabCount)
    local view = { detailOffset = 0, offsets = {}, selections = {}, tabIndex = 1 }

    for tabIndex = 1, tabCount do
        view.offsets[tabIndex] = 0
        view.selections[tabIndex] = 1
    end

    return view
end

---@param tabs ZoneCodexTab[]
---@param view ZoneCodexView
function Model.selectedEntry(tabs, view)
    return tabs[view.tabIndex].entries[view.selections[view.tabIndex]]
end

function Model.switchTab(view, tabs, direction)
    view.tabIndex = (view.tabIndex - 1 + direction) % #tabs + 1
    view.detailOffset = 0
end

function Model.selectTab(view, tabs, tabIndex)
    if tabs[tabIndex] and tabIndex ~= view.tabIndex then
        view.tabIndex = tabIndex
        view.detailOffset = 0
    end
end

-- Section headers are never selected: the nearest entry in `direction` wins, else the other way.
local function nearestSelectable(entries, index, direction)
    for _, step in ipairs({ direction, -direction }) do
        local candidate = index

        while entries[candidate] do
            if not entries[candidate].header then
                return candidate
            end

            candidate = candidate + step
        end
    end

    return index
end

function Model.move(view, tabs, delta, visibleRows)
    local entries = tabs[view.tabIndex].entries
    local target = clamp(view.selections[view.tabIndex] + delta, 1, #entries)
    local selected = nearestSelectable(entries, target, delta < 0 and -1 or 1)
    local offset = view.offsets[view.tabIndex]
    local above = entries[selected - 1]

    -- A header directly above the selection scrolls into view with it.
    local top = above and above.header and selected - 1 or selected

    if top <= offset then
        offset = top - 1
    elseif selected > offset + visibleRows then
        offset = selected - visibleRows
    end

    view.selections[view.tabIndex] = selected
    view.offsets[view.tabIndex] = offset
    view.detailOffset = 0
end

-- A click on visible row `row` selects the entry shown there; empty and header rows are ignored.
function Model.selectRow(view, tabs, row, visibleRows)
    local entryIndex = view.offsets[view.tabIndex] + row
    local entry = tabs[view.tabIndex].entries[entryIndex]

    if entry and not entry.header then
        Model.move(view, tabs, entryIndex - view.selections[view.tabIndex], visibleRows)
    end
end

-- Reselects entry `id` after the list was rearranged, keeping the detail pane's scroll.
---@return boolean found
function Model.selectEntry(view, tabs, id, visibleRows)
    for entryIndex, entry in ipairs(tabs[view.tabIndex].entries) do
        if entry.id == id and not entry.header then
            local detailOffset = view.detailOffset

            Model.move(view, tabs, entryIndex - view.selections[view.tabIndex], visibleRows)
            view.detailOffset = detailOffset

            return true
        end
    end

    return false
end

local function headerEntry(id, name)
    return {
        bullets = {},
        description = "",
        detailIcon = "",
        facts = {},
        group = "",
        header = true,
        icon = "",
        id = id,
        image = "",
        name = name,
        sids = {},
        sortKey = "",
    }
end

local function copyTab(tab)
    local source = tab.source or tab
    local copy = {}

    for key, value in pairs(source) do
        copy[key] = value
    end

    copy.source = source
    return copy, source
end

-- A grouped copy of `tab`: a Collected header and the owned entries, then a Not Yet Found header
-- and the rest, each in catalog order. Without counts the copy stays flat. `arrangement` changes
-- only when an entry moves between sections, so callers can skip rebuilding an unchanged list.
---@param tab ZoneCodexTab A resolved tab, or a copy this function returned earlier.
---@param counts ZoneCodexCounts|nil
---@return ZoneCodexTab grouped
function Model.groupCollected(tab, counts)
    local grouped, source = copyTab(tab)

    if not counts then
        grouped.arrangement = "flat"
        return grouped
    end

    local collected, missing, collectedIds = {}, {}, {}

    for _, entry in ipairs(source.entries) do
        if (counts[entry.id] or 0) > 0 then
            collected[#collected + 1] = entry
            collectedIds[#collectedIds + 1] = entry.id
        else
            missing[#missing + 1] = entry
        end
    end

    local entries = {
        headerEntry("header:collected", string.format("COLLECTED %d / %d", #collected, #source.entries)),
    }

    for _, entry in ipairs(collected) do
        entries[#entries + 1] = entry
    end

    entries[#entries + 1] = headerEntry("header:missing", string.format("NOT YET FOUND %d", #missing))

    for _, entry in ipairs(missing) do
        entries[#entries + 1] = entry
    end

    grouped.arrangement = "grouped:" .. table.concat(collectedIds, ",")
    grouped.entries = entries

    return grouped
end

-- A copy of `tab` listing one entry per group that holds owned items, in catalog order. Each
-- category entry carries its owned items as `members` (catalog order) for the inventory grid.
-- With nothing owned, or no counts, one placeholder says why, since an empty list has nothing
-- to select. `arrangement` changes only when an owned item or its quantity does.
---@param tab ZoneCodexTab A resolved tab, or a copy this function returned earlier.
---@param counts ZoneCodexCounts|nil
---@return ZoneCodexTab grouped
function Model.groupOwned(tab, counts)
    local grouped, source = copyTab(tab)
    local entries, owned = {}, {}
    local category

    for _, entry in ipairs(counts and source.entries or {}) do
        local quantity = counts[entry.id] or 0

        if quantity > 0 then
            if not category or category.group ~= entry.group then
                category = headerEntry("category:" .. entry.group, entry.group)
                category.header, category.group, category.icon = nil, entry.group, entry.icon
                category.members, category.quantity, category.sortKey = {}, 0, entry.sortKey
                entries[#entries + 1] = category
            end

            category.members[#category.members + 1] = entry
            category.quantity = category.quantity + quantity
            owned[#owned + 1] = entry.id .. "=" .. quantity
        end
    end

    for _, ownedCategory in ipairs(entries) do
        local kinds = #ownedCategory.members

        ownedCategory.facts = {
            { "Kinds", kinds == 1 and "1 kind" or kinds .. " kinds" },
            { "Items", ownedCategory.quantity == 1 and "1 item" or ownedCategory.quantity .. " items" },
        }
    end

    if #entries == 0 then
        local placeholder = headerEntry(counts and "placeholder:empty" or "placeholder:unavailable", "")

        placeholder.header = nil

        if counts then
            placeholder.name = "Nothing owned"
            placeholder.description = "Skif's pockets and stash are empty. Items he picks up are listed here by category."
        else
            placeholder.name = "Inventory unavailable"
            placeholder.description = "The game did not report Skif's items; they are listed once it does."
        end

        entries = { placeholder }
    end

    grouped.arrangement = (counts and "owned:" or "unavailable:") .. table.concat(owned, ",")
    grouped.entries = entries

    return grouped
end

-- The tab as listed for these counts: grouped when it asks to be, otherwise the tab itself.
---@param tab ZoneCodexTab
---@param counts ZoneCodexCounts|nil
---@return ZoneCodexTab
function Model.arrange(tab, counts)
    if tab.groupOwned then
        return Model.groupOwned(tab, counts)
    end

    if tab.groupCollected then
        return Model.groupCollected(tab, counts)
    end

    return tab
end

function Model.scrollDetail(view, delta, lineCount, visibleRows)
    view.detailOffset = clamp(view.detailOffset + delta, 0, math.max(0, lineCount - visibleRows))
end

-- Wheel scrolling moves the visible window, like a vanilla list; the selection stays put.
function Model.scrollList(view, tabs, delta, visibleRows)
    local entryCount = #tabs[view.tabIndex].entries
    local offset = view.offsets[view.tabIndex] + delta

    view.offsets[view.tabIndex] = clamp(offset, 0, math.max(0, entryCount - visibleRows))
end

function Model.truncate(text, columns)
    if length(text) <= columns then
        return text
    end

    return prefix(text, columns - #ELLIPSIS) .. ELLIPSIS
end

-- Greedy word wrap by character count; words longer than a line are split.
function Model.wrap(text, columns)
    local lines = {}

    for paragraph in (text .. "\n"):gmatch("(.-)\n") do
        local line = ""

        for word in paragraph:gmatch("%S+") do
            while length(word) > columns do
                if line ~= "" then
                    lines[#lines + 1] = line
                    line = ""
                end

                lines[#lines + 1] = prefix(word, columns)
                word = word:sub(#prefix(word, columns) + 1)
            end

            if line == "" then
                line = word
            elseif length(line) + 1 + length(word) <= columns then
                line = line .. " " .. word
            else
                lines[#lines + 1] = line
                line = word
            end
        end

        lines[#lines + 1] = line
    end

    return lines
end

---@param counts ZoneCodexCounts
local function ownedTypes(tab, counts)
    local owned = 0

    for _, entry in ipairs((tab.source or tab).entries) do
        if (counts[entry.id] or 0) > 0 then
            owned = owned + 1
        end
    end

    return owned
end

---@param tabs ZoneCodexTab[]
---@param view ZoneCodexView
---@return string[]
function Model.tabLabels(tabs, view)
    local labels = {}

    for tabIndex, tab in ipairs(tabs) do
        labels[tabIndex] = (tabIndex == view.tabIndex and "> " or "   ") .. tab.title
    end

    return labels
end

---@param counts ZoneCodexCounts|nil
---@return string status Visible range, plus the owned summary for inventory tabs.
function Model.listStatus(tab, view, counts, visibleRows)
    local offset = view.offsets[view.tabIndex]
    local lastRow = math.min(#tab.entries, offset + visibleRows)
    local status = string.format("%d-%d of %d", offset + 1, lastRow, #tab.entries)

    -- Grouped lists already show their sections, so the count replaces the row range.
    if tab.groupCollected then
        if counts then
            return string.format("collected %d of %d", ownedTypes(tab, counts), #(tab.source or tab).entries)
        end

        return status .. "   |   collected counts unavailable"
    end

    if tab.groupOwned then
        if counts then
            return string.format("%s   |   owning %d kinds of item", status, ownedTypes(tab, counts))
        end

        return status .. "   |   item counts unavailable"
    end

    if tab.tracksInventory then
        if counts then
            status = status .. string.format("   |   owning %d of %d", ownedTypes(tab, counts), #tab.entries)
        else
            status = status .. "   |   item counts unavailable"
        end
    end

    return status
end

---@param tabs ZoneCodexTab[]
---@param view ZoneCodexView
---@param counts ZoneCodexCounts|nil
---@param controls string Input help for the fallback overlay.
function Model.headerText(tabs, view, counts, visibleRows, controls)
    local tab = tabs[view.tabIndex]
    local status = Model.listStatus(tab, view, counts, visibleRows)

    return "ZONE CODEX   |   " .. tab.title .. "   |   " .. status .. "\n" .. controls
end

-- The second line of an Archive row: owned count, then the entry's first two facts. Grouped
-- tabs hide the count, since their section header already says the entry is collected.
---@param counts ZoneCodexCounts|nil
function Model.rowSubtitle(entry, counts, hideCount)
    local parts = {}
    local owned = counts and counts[entry.id] or 0

    if owned > 0 and not hideCount then
        parts[1] = "Owned x" .. owned
    end

    for factIndex = 1, math.min(2, #entry.facts) do
        parts[#parts + 1] = entry.facts[factIndex][2]
    end

    return Model.truncate(table.concat(parts, "  |  "), ROW_SUBTITLE_COLUMNS)
end

---@class ZoneCodexRow
---@field header boolean A section header: a label only, never selected or highlighted.
---@field icon string
---@field name string
---@field selected boolean
---@field subtitle string

---@return (ZoneCodexRow|false)[] rows One item per visible row; false past the last entry.
function Model.rowItems(tab, view, counts, visibleRows)
    local rows = {}
    local offset = view.offsets[view.tabIndex]

    for row = 1, visibleRows do
        local entryIndex = offset + row
        local entry = tab.entries[entryIndex]

        if not entry then
            rows[row] = false
        elseif entry.header then
            rows[row] = { header = true, icon = "", name = entry.name, selected = false, subtitle = "" }
        else
            rows[row] = {
                header = false,
                icon = entry.icon or "",
                name = Model.truncate(entry.name, ROW_NAME_COLUMNS),
                selected = entryIndex == view.selections[view.tabIndex],
                subtitle = Model.rowSubtitle(entry, counts, tab.groupCollected),
            }
        end
    end

    return rows
end

---@return string[] rows One string per visible row; rows past the last entry are empty.
function Model.listRows(tab, view, counts, visibleRows)
    local rows = {}
    local offset = view.offsets[view.tabIndex]

    for row = 1, visibleRows do
        local entryIndex = offset + row
        local entry = tab.entries[entryIndex]

        if entry and entry.header then
            rows[row] = "-- " .. entry.name .. " --"
        elseif entry then
            local marker = entryIndex == view.selections[view.tabIndex] and "> " or "   "
            local owned = counts and counts[entry.id] or 0
            local suffix = owned > 0 and ("  x" .. owned) or ""
            rows[row] = marker .. Model.truncate(entry.name, NAME_COLUMNS) .. suffix
        else
            rows[row] = ""
        end
    end

    return rows
end

-- "In stash" for a detail page: the count as of the save it came from.
---@param holdings ZoneCodexHoldings|nil
local function stashLine(holdings, entryId)
    if not (holdings and holdings.stash) then
        return "In stash: unknown"
    end

    local savedAt = os.date and holdings.savedAt and holdings.savedAt > 0 and os.date("%d %b %H:%M", holdings.savedAt)
    local quantity = tostring(holdings.stash[entryId] or 0)

    return "In stash: " .. quantity .. (savedAt and " (save of " .. savedAt .. ")" or "")
end

---@param tab ZoneCodexTab
---@param entry ZoneCodexEntry
---@param counts ZoneCodexCounts|nil
---@param holdings ZoneCodexHoldings|nil Carried and stashed split of `counts`.
---@return string[] lines Facts, owned counts, bullets, and description (first on lore tabs); no title.
function Model.detailBody(tab, entry, counts, columns, holdings)
    local lines = {}

    local function add(text)
        for _, line in ipairs(Model.wrap(text, columns)) do
            lines[#lines + 1] = line
        end
    end

    local function separate()
        if #lines > 0 and lines[#lines] ~= "" then
            lines[#lines + 1] = ""
        end
    end

    if tab.descriptionFirst and entry.description ~= "" then
        add(entry.description)
        separate()
    end

    for _, fact in ipairs(entry.facts) do
        add(fact[1] .. ": " .. fact[2])
    end

    if entry.members then
        separate()

        for _, member in ipairs(entry.members) do
            local stashed = holdings and holdings.stash and holdings.stash[member.id] or 0
            local note = stashed > 0 and "  (" .. stashed .. " in stash)" or ""

            add(member.name .. "  x" .. ((counts and counts[member.id]) or 0) .. note)
        end
    end

    if tab.groupCollected and #entry.sids > 0 then
        local owned = counts and counts[entry.id]
        local status = owned == nil and "unknown" or (owned > 0 and "Collected" or "Not found yet")
        add("Status: " .. status)
    elseif tab.tracksInventory and #entry.sids > 0 then
        local carried = holdings and holdings.carried[entry.id]
        add("Carried: " .. (carried and tostring(carried) or "unknown"))

        local equipped = holdings and holdings.equipped and holdings.equipped[entry.id] or 0

        if equipped > 0 then
            add("Equipped: " .. tostring(equipped))
        end

        add(stashLine(holdings, entry.id))
    end

    if #entry.bullets > 0 then
        separate()
        add(tab.bulletsTitle ~= "" and tab.bulletsTitle .. ":" or "Notes:")

        -- Wrapping collapses whitespace, so bullets get a hanging indent after wrapping.
        for _, bullet in ipairs(entry.bullets) do
            for lineIndex, line in ipairs(Model.wrap(bullet, columns - 2)) do
                lines[#lines + 1] = (lineIndex == 1 and "- " or "  ") .. line
            end
        end
    end

    if entry.description ~= "" and not tab.descriptionFirst then
        separate()
        add(entry.description)
    end

    if lines[#lines] == "" then
        lines[#lines] = nil
    end

    return lines
end

---@return string[] lines The title, a blank line, then the detail body.
function Model.detailLines(tab, entry, counts, columns, holdings)
    local lines = { entry.name, "" }

    for _, line in ipairs(Model.detailBody(tab, entry, counts, columns, holdings)) do
        lines[#lines + 1] = line
    end

    return lines
end

function Model.detailText(lines, view, visibleRows)
    local shown = {}
    local hasMore = view.detailOffset + visibleRows < #lines
    local lastRow = hasMore and visibleRows - 1 or visibleRows

    for row = 1, lastRow do
        local line = lines[view.detailOffset + row]

        if not line then
            break
        end

        shown[#shown + 1] = line
    end

    if hasMore then
        shown[#shown + 1] = "...  ] for more"
    end

    return table.concat(shown, "\n")
end

return Model
