-- The codex as a styled PDA Archive page, laid out like the vanilla Upgrades page: category
-- buttons over an icon list on the left, a titled detail pane on the right, and a hint bar.
-- Everything is a child of the page's root overlay, positioned by slot padding, so the layout
-- needs no page size. Images are plain UMG Images; text uses the game's own font style ids.
-- Game thread only.
local Unreal = require("unreal")

local ArchivePage = {}

local ALIGN_BOTTOM, ALIGN_CENTER, ALIGN_FILL, ALIGN_LEFT, ALIGN_RIGHT, ALIGN_TOP = 3, 2, 0, 1, 3, 1
local BRUSH_DRAW_IMAGE, BRUSH_DRAW_NONE = 3, 0
local CONSUME_WHEEL_ALWAYS = 1
local VISIBILITY_COLLAPSED, VISIBILITY_HIDDEN, VISIBILITY_HIT_TEST_INVISIBLE, VISIBILITY_VISIBLE = 1, 2, 3, 0
local VISIBILITY_SELF_HIT_TEST_INVISIBLE = 4

-- UE4SS keybinds can't see the mouse wheel, so hidden ScrollBoxes catch it over the list. Each
-- one rests at WHEEL_CENTER; the distance a wheel moved it, in Slate.GlobalScrollAmount units
-- per notch, is read and reset every poll. Bigger jumps are layout resets, not the wheel.
local WHEEL_CENTER = 2000
local WHEEL_CONTENT_HEIGHT = 3 * WHEEL_CENTER
local WHEEL_MAX_DELTA = 1000
local WHEEL_NOTCH = 32

-- Slate units, measured from W_UpgradePage and its slot widgets.
local DETAIL_ICON_SIZE = 128
local DETAIL_IMAGE_GAP = 24
local DETAIL_IMAGE_HEIGHT = 330
local DETAIL_IMAGE_WIDTH = 520
local DETAIL_INSET = 30
local DETAIL_SCROLL_STEP = 240
local DETAIL_TEXT_WIDTH = 700
local DETAIL_TOP = 25
local DIVIDER_HEIGHT = 6
local GRID_CELL = 64
local GRID_COUNT_INSET = 6
local GRID_COUNT_HEIGHT = 28
local GRID_COUNT_PADDING = 4
local GRID_DIMMED_OPACITY = 0.4
local GRID_GAP = 2
local GRID_ICON_INSET = 4
local GRID_ICON_LAYERS = 4
local GRID_MIN_ROWS = 8
local GRID_ORIGIN_SLACK = 4
local GRID_PANE_GAP = 24
local GRID_SCROLLBAR_ROOM = 16
local GRID_SIDE_COLUMNS = 4
local GRID_SPARE_ROWS = 1
local HINT_BAR_HEIGHT = 76
local LEFT_LINE_WIDTH = 9
local LIST_FRAME_BOTTOM_HEIGHT = 469.5
local LIST_FRAME_TOP_HEIGHT = 16
local LIST_WIDTH = 505
local POPUP_DEFAULT_DELAY = 2
local POPUP_GAP = 12
local POPUP_MAX_BOTTOM = 900
local ROW_HEIGHT = 64
local ROW_ICON_HEIGHT = 46
local ROW_ICON_LEFT = 16
local ROW_ICON_WIDTH = 64
-- Rows without icons (the Inventory categories) start their text here, clear of the selection edge.
local ROW_PLAIN_TEXT_LEFT = 28
local ROW_TEXT_LEFT = 94
local SCROLLBAR_THICKNESS = 3
local SECTION_BAND_INSET = 8
local SECTION_LABEL_TOP = 20
local TAB_CAP_WIDTH = 5
local TAB_GAP = 4
local TAB_HEIGHT = 50
-- Point sizes of the tab font styles (PDACurrQuestBtn, PDAQuestDetails) and what they're scaled to.
local TAB_IDLE_STYLE_SIZE = 17
local TAB_INSET = 8
local TAB_STYLE_SIZE = 15
local TAB_TEXT_INSET = 10
local TAB_TEXT_SIZE = 14
local TAB_TEXT_TOP = 14
local TOP_BAR_HEIGHT = 78

local DETAIL_LEFT = LIST_WIDTH + LEFT_LINE_WIDTH + DETAIL_INSET
-- The inventory grids fill the width the Notes page gives its text column and picture.
local GRID_AREA_WIDTH = DETAIL_TEXT_WIDTH + DETAIL_IMAGE_GAP + DETAIL_IMAGE_WIDTH
local LIST_TOP = TOP_BAR_HEIGHT + LIST_FRAME_TOP_HEIGHT + 4

local STYLES = {
    body = "PDAQuestDetails",
    hint = "PDAQuestDetailsRegion",
    rowName = "PDAQuestSlotName",
    rowSubtitle = "PDAQuestDetailsRegion",
    sectionHeader = "PDAQuestSlotName",
    status = "PDAQuestSlotName",
    tab = "PDACurrQuestBtn",
    tabIdle = "PDAQuestDetails",
    title = "PDAQuestDetailsNameMain",
}

local TEXTURE_ROOT = "/Game/GameLite/FPS_Game/UIRemaster/UITextures/PDA/"

local TEXTURES = {
    buttonSide = "Journal/T_button_side",
    divider = "Journal/T_turial_dieline",
    frameBottom = "PDAView/QuestBackground/T_pda_questframe_bot",
    frameMiddle = "PDAView/QuestBackground/T_pda_questframe_tileing",
    frameTop = "PDAView/QuestBackground/T_pda_questframe_top",
    leftLine = "PDAView/Frame/MidleFrame/T_pda_decorleftline_tileing",
    rowSelected = "Journal/T_quest_scroll_hover",
}

-- UMG tints are linear FLinearColor; hex values are sRGB, as sampled from the vanilla PDA.
local function color(hex, alpha)
    local function channel(offset)
        local srgb = tonumber(hex:sub(offset, offset + 1), 16) / 255

        if srgb <= 0.04045 then
            return srgb / 12.92
        end

        return ((srgb + 0.055) / 1.055) ^ 2.4
    end

    return { A = alpha or 1, B = channel(5), G = channel(3), R = channel(1) }
end

-- Pieces are opaque #181615, the color a cell tile renders at, so a piece hides the grid lines
-- under it and reads as one tile. Hover and caliber match are their accent blended over it. The
-- landing footprint of a carried piece is translucent, so the pieces it would collide with show.
-- Items in the stash, not on Skif, draw their icons faded. Stack counts sit on a dark plate so
-- they read over any icon.
-- Tab tints are W_PDAUpgradesButton's ButtonCollorEnable/ButtonCollorDisable; the scrollbar
-- is W_PDANotesDetails' TextScroll thumb. Badges are white masks, tinted like selected tabs.
local COLORS = {
    badge = color("CABFB0"),
    clear = color("000000", 0),
    detailShade = color("141210"),
    gridCell = color("131211", 0.85),
    gridCount = color("0A0908", 0.85),
    gridDropBlocked = color("B03A2E", 0.45),
    gridDropOpen = color("7A9A3A", 0.45),
    gridGhost = color("3A3632", 0.85),
    gridIconStashed = color("FFFFFF", GRID_DIMMED_OPACITY),
    gridItemHover = color("3A3632"),
    gridLines = color("3A3734", 0.8),
    gridMatch = color("583A0F"),
    gridPiece = color("181615"),
    hintBar = color("131211", 0.85),
    hover = color("000000", 0.6),
    iconBox = color("131211", 0.7),
    rowSelected = color("EF8E02", 0.9),
    rowSelectedPlain = color("EF8E02", 0.4),
    scrollThumb = color("C1B7A8", 0.5),
    scrollThumbActive = color("C1B7A8"),
    scrollTrack = color("C1B7A8", 0.12),
    sectionBand = color("131211", 0.85),
    tab = color("232120"),
    tabSelected = color("CABFB0"),
    topBar = color("131211"),
    white = color("FFFFFF"),
}

-- One widget set per UE4SS mod Lua state; it exists only while the Archive tab is claimed.
local parts
local shown = {}

local function texturePath(relative)
    local name = relative:match("([^/]+)$")
    return TEXTURE_ROOT .. relative .. "." .. name
end

local function padding(left, top, right, bottom)
    return { Bottom = bottom or 0, Left = left or 0, Right = right or 0, Top = top or 0 }
end

-- Every created widget, so list membership doubles as the liveness and cleanup set.
local function track(widget)
    parts.all[#parts.all + 1] = widget
    return widget
end

-- The given widgets in order, skipping missing ones.
local function present(...)
    local widgets = {}

    for index = 1, select("#", ...) do
        local widget = select(index, ...)

        if widget then
            widgets[#widgets + 1] = widget
        end
    end

    return widgets
end

local function place(widget, horizontal, vertical, slotPadding)
    if not widget then
        return nil
    end

    local slot = parts.root:AddChildToOverlay(widget)

    slot:SetHorizontalAlignment(horizontal)
    slot:SetVerticalAlignment(vertical)
    slot:SetPadding(slotPadding)
    return slot
end

local function setOnce(key, value, apply)
    if shown[key] ~= value then
        apply(value)
        shown[key] = value
    end
end

local function setText(key, widget, text)
    setOnce(key .. ".text", text or "", function(value)
        widget:SetText(FText(value))
    end)
end

local function setVisible(key, widget, visible, visibleState)
    setOnce(key .. ".visible", visible, function(value)
        widget:SetVisibility(value and (visibleState or VISIBILITY_HIT_TEST_INVISIBLE) or VISIBILITY_COLLAPSED)
    end)
end

local function setColor(key, image, tint)
    setOnce(key .. ".color", string.format("%.3f,%.3f,%.3f,%.3f", tint.R, tint.G, tint.B, tint.A), function()
        image:SetColorAndOpacity(tint)
    end)
end

-- The game's UImage has no SetBrushSize, and DesiredSizeOverride set before parenting is lost,
-- so the brush's stored ImageSize is written directly. Sizing never aborts the page.
local function setImageSize(imageWidget, width, height)
    local size = { X = width or 0, Y = height or 0 }
    local ok, errorMessage = pcall(function()
        imageWidget.Brush.ImageSize = size
    end)

    if not ok and not parts.sizeWarned then
        parts.sizeWarned = true
        Unreal.log("Archive image size not applied (" .. tostring(errorMessage) .. "); images may draw at 32x32")
    end

    pcall(function()
        imageWidget:SetDesiredSizeOverride(size)
    end)
end

local function setPadding(key, slot, slotPadding)
    local text = string.format("%g,%g,%g,%g", slotPadding.Left, slotPadding.Top, slotPadding.Right, slotPadding.Bottom)

    setOnce(key .. ".padding", text, function()
        slot:SetPadding(slotPadding)
    end)
end

-- Scales a texture to fit a box, centered, keeping its aspect ratio. Mask textures take a tint.
local function showIcon(key, iconImage, slot, path, left, top, width, height, tint)
    local texture = path ~= "" and Unreal.loadTexture(path) or nil

    setVisible(key, iconImage, texture ~= nil)

    if not texture then
        return
    end

    setColor(key, iconImage, tint or COLORS.white)
    setOnce(key .. ".texture", string.format("%s@%g,%g,%gx%g", path, left, top, width, height), function()
        local textureWidth, textureHeight = Unreal.textureSize(texture)
        local scale = math.min(width / textureWidth, height / textureHeight)
        local shownWidth, shownHeight = textureWidth * scale, textureHeight * scale

        iconImage:SetBrushResourceObject(texture)
        setImageSize(iconImage, shownWidth, shownHeight)
        slot:SetPadding(padding(left + (width - shownWidth) / 2, top + (height - shownHeight) / 2))
    end)
end

-- Images are decoration; without them the page still works as styled text. A textured image
-- whose texture is missing is skipped, unless it has a solid fallback tint.
local function image(tint, texture, width, height, fallbackTint)
    if not parts.imagesAvailable then
        return nil
    end

    local loaded = texture and Unreal.loadTexture(texturePath(texture))

    if texture and not loaded then
        if not fallbackTint then
            return nil
        end

        tint = fallbackTint
    end

    local ok, result = pcall(Unreal.createImage, parts.outer)

    if not ok then
        parts.imagesAvailable = false
        Unreal.log("Archive images unavailable (" .. tostring(result) .. "); showing text only")
        return nil
    end

    if loaded then
        result:SetBrushResourceObject(loaded)
    end

    result:SetColorAndOpacity(tint)
    setImageSize(result, width, height)
    result:SetVisibility(VISIBILITY_HIT_TEST_INVISIBLE)
    return track(result)
end

local function text(styleId)
    local widget, styled = Unreal.createStyledText(parts.controller, styleId)

    if not styled and not parts.styleWarned then
        parts.styleWarned = true
        Unreal.log("game font style '" .. styleId .. "' not applied; Archive text may use the default look")
    end

    widget:SetVisibility(VISIBILITY_HIT_TEST_INVISIBLE)
    return track(widget)
end

-- Category widths follow title length so long titles fit at the button font size.
local function tabWidths(titles)
    local available = LIST_WIDTH - 2 * TAB_INSET - TAB_GAP * (#titles - 1)
    local weights, total = {}, 0

    for index, title in ipairs(titles) do
        weights[index] = (utf8.len(title) or #title) + 4
        total = total + weights[index]
    end

    local widths = {}

    for index, weight in ipairs(weights) do
        widths[index] = math.floor(available * weight / total)
    end

    return widths
end

local function buildFrame()
    place(image(COLORS.topBar, nil, LIST_WIDTH, TOP_BAR_HEIGHT), ALIGN_LEFT, ALIGN_TOP, padding())
    place(
        image(COLORS.white, TEXTURES.frameTop, LIST_WIDTH, LIST_FRAME_TOP_HEIGHT),
        ALIGN_LEFT,
        ALIGN_TOP,
        padding(0, TOP_BAR_HEIGHT)
    )
    place(
        image(COLORS.white, TEXTURES.frameMiddle, LIST_WIDTH, 0),
        ALIGN_LEFT,
        ALIGN_FILL,
        padding(0, TOP_BAR_HEIGHT + LIST_FRAME_TOP_HEIGHT, 0, HINT_BAR_HEIGHT + LIST_FRAME_BOTTOM_HEIGHT)
    )
    place(
        image(COLORS.white, TEXTURES.frameBottom, LIST_WIDTH, LIST_FRAME_BOTTOM_HEIGHT),
        ALIGN_LEFT,
        ALIGN_BOTTOM,
        padding(0, 0, 0, HINT_BAR_HEIGHT)
    )
    place(
        image(COLORS.white, TEXTURES.leftLine, LEFT_LINE_WIDTH, 0),
        ALIGN_LEFT,
        ALIGN_FILL,
        padding(LIST_WIDTH, 0, 0, HINT_BAR_HEIGHT)
    )
    place(image(COLORS.detailShade), ALIGN_FILL, ALIGN_FILL, padding(LIST_WIDTH + LEFT_LINE_WIDTH, 0, 0, HINT_BAR_HEIGHT))
    place(image(COLORS.hintBar, nil, 0, HINT_BAR_HEIGHT), ALIGN_FILL, ALIGN_BOTTOM, padding())
end

-- A label centred in a box, as W_PDAUpgradesButton centres its text; falls back to a fixed
-- inset from the box's left edge if a SizeBox can't be made.
local function placeCentered(label, left, top, width, height)
    local ok, sizeBox = pcall(Unreal.createWidget, Unreal.SIZE_BOX_CLASS, parts.outer)

    if not ok then
        if not parts.centerWarned then
            parts.centerWarned = true
            Unreal.log("centred labels unavailable (" .. tostring(sizeBox) .. "); tab text is left-aligned")
        end

        place(label, ALIGN_LEFT, ALIGN_TOP, padding(left + TAB_TEXT_INSET, top + TAB_TEXT_TOP))
        return
    end

    track(sizeBox)
    sizeBox:SetWidthOverride(width)
    sizeBox:SetHeightOverride(height)

    local slot = sizeBox:AddChild(label)

    slot:SetHorizontalAlignment(ALIGN_CENTER)
    slot:SetVerticalAlignment(ALIGN_CENTER)
    sizeBox:SetVisibility(VISIBILITY_SELF_HIT_TEST_INVISIBLE)
    place(sizeBox, ALIGN_LEFT, ALIGN_TOP, padding(left, top))
end

-- Category buttons are built like W_PDAUpgradesButton: a tinted middle between two rounded
-- T_button_side caps, the right one mirrored, with the label centred over all three.
local function buildTabs(titles)
    local left = TAB_INSET
    local top = (TOP_BAR_HEIGHT - TAB_HEIGHT) / 2

    for index, width in ipairs(tabWidths(titles)) do
        local middleWidth = width - 2 * TAB_CAP_WIDTH
        local leftCap = image(COLORS.tab, TEXTURES.buttonSide, TAB_CAP_WIDTH, TAB_HEIGHT, COLORS.tab)
        local background = image(COLORS.tab, nil, middleWidth, TAB_HEIGHT)
        local rightCap = image(COLORS.tab, TEXTURES.buttonSide, TAB_CAP_WIDTH, TAB_HEIGHT, COLORS.tab)
        -- Font styles fix the text colour, so the dark selected and light idle looks are two labels.
        local label = text(STYLES.tab)
        local idleLabel = text(STYLES.tabIdle)

        place(leftCap, ALIGN_LEFT, ALIGN_TOP, padding(left, top))
        place(background, ALIGN_LEFT, ALIGN_TOP, padding(left + TAB_CAP_WIDTH, top))
        place(rightCap, ALIGN_LEFT, ALIGN_TOP, padding(left + TAB_CAP_WIDTH + middleWidth, top))

        if rightCap then
            pcall(function()
                rightCap:SetRenderScale({ X = -1, Y = 1 })
            end)
        end

        label:SetText(FText(titles[index]))
        idleLabel:SetText(FText(titles[index]))
        placeCentered(label, left, top, width, TAB_HEIGHT)
        placeCentered(idleLabel, left, top, width, TAB_HEIGHT)

        -- Six categories crowd the vanilla sizes, so both labels render at TAB_TEXT_SIZE.
        for labelWidget, styleSize in pairs({ [label] = TAB_STYLE_SIZE, [idleLabel] = TAB_IDLE_STYLE_SIZE }) do
            local scale = TAB_TEXT_SIZE / styleSize

            pcall(function()
                labelWidget:SetRenderScale({ X = scale, Y = scale })
            end)
        end

        -- The middle is the click target; without images the labels take clicks instead.
        if background then
            background:SetVisibility(VISIBILITY_VISIBLE)
        end

        parts.tabs[index] = {
            background = background,
            caps = present(leftCap, rightCap),
            hits = present(background, label, idleLabel),
            idleLabel = idleLabel,
            label = label,
            labelState = background and VISIBILITY_HIT_TEST_INVISIBLE or VISIBILITY_VISIBLE,
        }
        left = left + width + TAB_GAP
    end
end

-- A hidden ScrollBox that catches the wheel natively. Sized by a SizeBox: a fixed box, or with
-- no height, capped at 1 so the tall scroll content can't grow the page while a fill slot
-- stretches it. It is also Slate-hoverable, so a row's catcher doubles as its click target.
local function wheelCatcher(vertical, slotPadding, width, height)
    local sizeBox = track(Unreal.createWidget(Unreal.SIZE_BOX_CLASS, parts.outer))
    local scrollBox = track(Unreal.createWidget(Unreal.SCROLL_BOX_CLASS, parts.outer))
    local spacer = track(Unreal.createWidget(Unreal.SPACER_CLASS, parts.outer))

    for property, value in pairs({ AllowOverscroll = false, bAnimateWheelScrolling = false, ConsumeMouseWheel = CONSUME_WHEEL_ALWAYS }) do
        pcall(function()
            scrollBox[property] = value
        end)
    end

    pcall(function()
        scrollBox:SetScrollBarVisibility(VISIBILITY_COLLAPSED)
    end)

    -- A catcher rests mid-scroll, where a ScrollBox draws its edge shadows; each row's would
    -- band the list background at every slot.
    pcall(function()
        scrollBox.WidgetStyle.TopShadowBrush.DrawAs = BRUSH_DRAW_NONE
        scrollBox.WidgetStyle.BottomShadowBrush.DrawAs = BRUSH_DRAW_NONE
    end)

    spacer:SetSize({ X = 1, Y = WHEEL_CONTENT_HEIGHT })
    spacer:SetVisibility(VISIBILITY_HIT_TEST_INVISIBLE)
    scrollBox:AddChild(spacer)
    scrollBox:SetVisibility(VISIBILITY_VISIBLE)

    if height then
        sizeBox:SetHeightOverride(height)
    else
        sizeBox:SetMaxDesiredHeight(1)
    end

    if width then
        sizeBox:SetWidthOverride(width)
    end

    sizeBox:AddChild(scrollBox)
    sizeBox:SetVisibility(VISIBILITY_SELF_HIT_TEST_INVISIBLE)
    place(sizeBox, width and ALIGN_LEFT or ALIGN_FILL, vertical, slotPadding)
    scrollBox:SetScrollOffset(WHEEL_CENTER)
    return scrollBox, sizeBox
end

-- Without catchers the page still works: clicks go to the row images, scrolling to the keyboard.
local function tryWheelCatcher(...)
    if not parts.wheelAvailable then
        return nil
    end

    local ok, result, sizeBox = pcall(wheelCatcher, ...)

    if ok then
        return result, sizeBox
    end

    parts.wheelAvailable = false
    Unreal.log("mouse wheel unavailable (" .. tostring(result) .. "); use PgUp/PgDn and [ ]")
end

local function buildRows(rowCount)
    for index = 1, rowCount do
        local top = LIST_TOP + (index - 1) * ROW_HEIGHT
        local row = {}

        row.hover = image(COLORS.clear, nil, LIST_WIDTH, ROW_HEIGHT)
        row.selected = image(COLORS.rowSelected, TEXTURES.rowSelected, LIST_WIDTH, ROW_HEIGHT, COLORS.rowSelectedPlain)
        row.band = image(COLORS.sectionBand, nil, LIST_WIDTH, ROW_HEIGHT - SECTION_BAND_INSET * 2)
        row.icon = image(COLORS.white, nil, ROW_ICON_WIDTH, ROW_ICON_HEIGHT)
        row.name = text(STYLES.rowName)
        row.subtitle = text(STYLES.rowSubtitle)
        row.header = text(STYLES.sectionHeader)

        if row.hover then
            place(row.hover, ALIGN_LEFT, ALIGN_TOP, padding(0, top))
        end

        if row.selected then
            place(row.selected, ALIGN_LEFT, ALIGN_TOP, padding(0, top))
        end

        if row.band then
            place(row.band, ALIGN_LEFT, ALIGN_TOP, padding(0, top + SECTION_BAND_INSET))
            row.band:SetVisibility(VISIBILITY_COLLAPSED)
        end

        if row.icon then
            row.iconSlot = place(row.icon, ALIGN_LEFT, ALIGN_TOP, padding(ROW_ICON_LEFT, top))
            row.icon:SetVisibility(VISIBILITY_COLLAPSED)
        end

        row.nameSlot = place(row.name, ALIGN_LEFT, ALIGN_TOP, padding(ROW_TEXT_LEFT, top + 4))
        row.subtitleSlot = place(row.subtitle, ALIGN_LEFT, ALIGN_TOP, padding(ROW_TEXT_LEFT, top + 38))
        place(row.header, ALIGN_LEFT, ALIGN_TOP, padding(ROW_ICON_LEFT, top + SECTION_LABEL_TOP))

        -- The topmost hit-testable widget takes the row's hover, clicks and wheel. Slate marks
        -- the whole hit path hovered, so the catcher's SizeBox and the row image are checked too.
        row.wheel, row.wheelBox = tryWheelCatcher(ALIGN_TOP, padding(0, top), LIST_WIDTH, ROW_HEIGHT)

        if not row.wheel then
            local fallback = row.hover or row.name

            fallback:SetVisibility(VISIBILITY_VISIBLE)
        end

        row.hits = present(row.wheel, row.wheelBox, row.hover, row.name)

        row.top = top
        parts.rows[index] = row
    end
end

-- Struct properties only take field-by-field writes; assigning a Lua table over one no-ops.
local function setLinearColor(target, tint)
    target.R, target.G, target.B, target.A = tint.R, tint.G, tint.B, tint.A
end

-- W_PDANotesDetails' TextScroll look: a 3-unit flat thumb over a faint track, no edge shadows.
-- Best effort; a failure leaves the engine's default bar, which still scrolls.
local function styleScrollBar(scrollBox)
    local ok, errorMessage = pcall(function()
        scrollBox:SetScrollbarThickness({ X = SCROLLBAR_THICKNESS, Y = SCROLLBAR_THICKNESS })

        local barStyle = scrollBox.WidgetBarStyle
        local thumbTints = {
            DraggedThumbImage = COLORS.scrollThumbActive,
            HoveredThumbImage = COLORS.scrollThumbActive,
            NormalThumbImage = COLORS.scrollThumb,
            VerticalBackgroundImage = COLORS.scrollTrack,
        }

        -- An Image brush with no texture draws as a flat tinted quad.
        for brushName, tint in pairs(thumbTints) do
            local brush = barStyle[brushName]

            brush.DrawAs = BRUSH_DRAW_IMAGE
            setLinearColor(brush.TintColor.SpecifiedColor, tint)
        end

        scrollBox.WidgetStyle.TopShadowBrush.DrawAs = BRUSH_DRAW_NONE
        scrollBox.WidgetStyle.BottomShadowBrush.DrawAs = BRUSH_DRAW_NONE
    end)

    if not ok then
        Unreal.log("detail scrollbar style not applied (" .. tostring(errorMessage) .. "); using the default bar")
    end
end

-- The body text in a real ScrollBox, as W_PDANotesDetails scrolls its notes: the wheel scrolls
-- it natively and a thin bar shows when the text overflows. A fixed-width SizeBox sets the
-- text column, so wrapping never depends on the page's width.
local function buildDetailScroll(body)
    local sizeBox = Unreal.createWidget(Unreal.SIZE_BOX_CLASS, parts.outer)
    local scrollBox = Unreal.createWidget(Unreal.SCROLL_BOX_CLASS, parts.outer)

    for property, value in pairs({ AllowOverscroll = false, ConsumeMouseWheel = CONSUME_WHEEL_ALWAYS }) do
        pcall(function()
            scrollBox[property] = value
        end)
    end

    styleScrollBar(scrollBox)
    scrollBox:AddChild(body)
    scrollBox:SetVisibility(VISIBILITY_VISIBLE)
    sizeBox:SetWidthOverride(DETAIL_TEXT_WIDTH)
    -- As with the wheel catchers: the fill slot sets the height, so long text can't grow the page.
    sizeBox:SetMaxDesiredHeight(1)
    sizeBox:AddChild(scrollBox)
    sizeBox:SetVisibility(VISIBILITY_SELF_HIT_TEST_INVISIBLE)
    track(sizeBox)
    track(scrollBox)
    return scrollBox, place(sizeBox, ALIGN_LEFT, ALIGN_FILL, padding(DETAIL_LEFT, 0, 0, HINT_BAR_HEIGHT + 10)), sizeBox
end

local function buildDetail()
    local detail = {}

    detail.iconBox = image(COLORS.iconBox, nil, DETAIL_ICON_SIZE, DETAIL_ICON_SIZE)
    detail.icon = image(COLORS.white, nil, DETAIL_ICON_SIZE, DETAIL_ICON_SIZE)
    detail.title = text(STYLES.title)
    detail.subtitle = text(STYLES.hint)
    detail.divider = image(COLORS.white, TEXTURES.divider, 0, DIVIDER_HEIGHT)
    detail.picture = image(COLORS.white, nil, DETAIL_IMAGE_WIDTH, DETAIL_IMAGE_HEIGHT)
    detail.body = text(STYLES.body)

    if detail.iconBox then
        place(detail.iconBox, ALIGN_LEFT, ALIGN_TOP, padding(DETAIL_LEFT, DETAIL_TOP))
        detail.iconSlot = place(detail.icon, ALIGN_LEFT, ALIGN_TOP, padding(DETAIL_LEFT, DETAIL_TOP))
        detail.iconBox:SetVisibility(VISIBILITY_COLLAPSED)
        detail.icon:SetVisibility(VISIBILITY_COLLAPSED)
    end

    detail.titleSlot = place(detail.title, ALIGN_LEFT, ALIGN_TOP, padding(DETAIL_LEFT, DETAIL_TOP))
    detail.subtitleSlot = place(detail.subtitle, ALIGN_LEFT, ALIGN_TOP, padding(DETAIL_LEFT, DETAIL_TOP + 44))

    if detail.divider then
        detail.dividerSlot = place(detail.divider, ALIGN_FILL, ALIGN_TOP, padding(DETAIL_LEFT, 0, DETAIL_INSET))
    end

    -- Beside the text column, like the Notes page's picture; past a narrow page it clips, not overlaps.
    if detail.picture then
        detail.pictureSlot = place(detail.picture, ALIGN_LEFT, ALIGN_TOP, padding(DETAIL_LEFT + DETAIL_TEXT_WIDTH + DETAIL_IMAGE_GAP))
        detail.picture:SetVisibility(VISIBILITY_COLLAPSED)
    end

    -- The generated text is pre-wrapped; auto-wrap only catches lines wider than the column.
    pcall(function()
        detail.body.CommonTextObj:SetAutoWrapText(true)
        detail.body:SetClipping(1)
    end)

    local ok, scrollBox, scrollSlot, scrollFrame = pcall(buildDetailScroll, detail.body)

    if ok then
        detail.scroll, detail.bodySlot, detail.bodyFrame = scrollBox, scrollSlot, scrollFrame
    else
        -- Without a ScrollBox, main.lua pages the body by line instead.
        Unreal.log("detail scroll panel unavailable (" .. tostring(scrollBox) .. "); [ ] page the details")
        detail.bodySlot = place(detail.body, ALIGN_LEFT, ALIGN_FILL, padding(DETAIL_LEFT, 0, 0, HINT_BAR_HEIGHT + 10))
        detail.bodyFrame = detail.body
    end

    parts.detail = detail
end

-- A child of one grid layer, positioned by slot padding like the page's root children.
local function gridChild(layer, widget, left, top)
    local slot = layer:AddChildToOverlay(widget)

    slot:SetHorizontalAlignment(ALIGN_LEFT)
    slot:SetVerticalAlignment(ALIGN_TOP)
    slot:SetPadding(padding(left, top))
    return slot
end

-- The inventory grid, in place of the body text: a ScrollBox over an overlay whose background
-- shows through the gaps between cell tiles as the grid lines. Cells are a layer under the
-- pieces, so pooled widgets added later keep that order, and a carried piece's landing footprint
-- and ghost are a layer over both. Cells are the hit targets; everything else lets the mouse
-- through to them. See showGrid. A category can show two side by side, each its own pane.
---@param paneIndex integer
local function buildGridPane(paneIndex)
    local sizeBox = track(Unreal.createWidget(Unreal.SIZE_BOX_CLASS, parts.outer))
    local scrollBox = track(Unreal.createWidget(Unreal.SCROLL_BOX_CLASS, parts.outer))
    local overlay = track(Unreal.createWidget(Unreal.OVERLAY_CLASS, parts.outer))
    local cellLayer = track(Unreal.createWidget(Unreal.OVERLAY_CLASS, parts.outer))
    local pieceLayer = track(Unreal.createWidget(Unreal.OVERLAY_CLASS, parts.outer))
    local dragLayer = track(Unreal.createWidget(Unreal.OVERLAY_CLASS, parts.outer))
    local background = image(COLORS.gridLines, nil, 0, 0)

    assert(background, "grid images unavailable")

    for property, value in pairs({ AllowOverscroll = false, ConsumeMouseWheel = CONSUME_WHEEL_ALWAYS }) do
        pcall(function()
            scrollBox[property] = value
        end)
    end

    styleScrollBar(scrollBox)
    scrollBox:AddChild(overlay)
    scrollBox:SetVisibility(VISIBILITY_VISIBLE)
    sizeBox:SetMaxDesiredHeight(1)
    sizeBox:AddChild(scrollBox)
    sizeBox:SetVisibility(VISIBILITY_COLLAPSED)

    local pane = {
        background = background,
        base = 0,
        box = sizeBox,
        cellLayer = cellLayer,
        cells = {},
        dragLayer = dragLayer,
        index = paneIndex,
        left = DETAIL_LEFT,
        name = "grid" .. paneIndex,
        occupants = {},
        overlay = overlay,
        pieceLayer = pieceLayer,
        pieces = {},
        scroll = scrollBox,
        top = 0,
    }

    pane.slot = place(sizeBox, ALIGN_LEFT, ALIGN_FILL, padding(DETAIL_LEFT, 0, 0, HINT_BAR_HEIGHT + 10))
    gridChild(overlay, background, 0, 0)

    for index, layer in ipairs({ cellLayer, pieceLayer, dragLayer }) do
        gridChild(overlay, layer, 0, 0)

        -- The cell layer takes hover itself, so it can gate the cell scan (see hoveredCell).
        layer:SetVisibility(index == 1 and VISIBILITY_VISIBLE or VISIBILITY_SELF_HIT_TEST_INVISIBLE)
    end

    overlay:SetVisibility(VISIBILITY_SELF_HIT_TEST_INVISIBLE)
    return pane
end

-- Tiles are inset by half the gap on every side, so every line is the same GRID_GAP wide:
-- 1-unit lines rounded to 0 pixels at some positions and vanished.
local function gridCell(grid, index)
    if not grid.cells[index] then
        local size = GRID_CELL - GRID_GAP
        local tile = assert(image(COLORS.gridCell, nil, size, size), "grid cell image unavailable")

        grid.cells[index] = { image = tile, slot = gridChild(grid.cellLayer, tile, 0, 0) }
    end

    return grid.cells[index]
end

-- A piece's frame (its footprint inset by half the grid gap, covering the lines inside it), its
-- icon and the attachment layers a gun comes with, all in one overlay layer and click-through.
local function pieceWidgets(layer, frameTint)
    local frame = assert(image(frameTint, nil, GRID_CELL, GRID_CELL), "grid piece image unavailable")
    local icon = assert(image(COLORS.white, nil, GRID_CELL, GRID_CELL), "grid icon image unavailable")
    local piece = { frame = frame, icon = icon, layers = {} }

    piece.frameSlot = gridChild(layer, frame, 0, 0)
    piece.iconSlot = gridChild(layer, icon, 0, 0)

    for layerIndex = 1, GRID_ICON_LAYERS do
        local layerImage = assert(image(COLORS.white, nil, GRID_CELL, GRID_CELL), "grid icon image unavailable")

        piece.layers[layerIndex] = { image = layerImage, slot = gridChild(layer, layerImage, 0, 0) }
        layerImage:SetVisibility(VISIBILITY_COLLAPSED)
    end

    frame:SetVisibility(VISIBILITY_COLLAPSED)
    icon:SetVisibility(VISIBILITY_COLLAPSED)
    return piece
end

-- A grid piece, plus a stack count. Hover, a caliber match or being
-- carried retints the frame. The count is a row of two texts on a dark plate, so a stack split
-- between Skif and the stash reads "12 / 18" with the stashed side dimmed.
local function gridPiece(grid, index)
    if not grid.pieces[index] then
        local layer = grid.pieceLayer
        local piece = pieceWidgets(layer, COLORS.gridPiece)
        local countPlate = track(Unreal.createWidget(Unreal.BORDER_CLASS, parts.outer))
        local countRow = track(Unreal.createWidget(Unreal.HORIZONTAL_BOX_CLASS, parts.outer))

        piece.count = text(STYLES.rowSubtitle)
        piece.stashed = text(STYLES.rowSubtitle)
        countRow:AddChild(piece.count)
        countRow:AddChild(piece.stashed)
        piece.stashed:SetRenderOpacity(GRID_DIMMED_OPACITY)
        countPlate:SetBrushColor(COLORS.gridCount)
        countPlate:SetPadding(padding(GRID_COUNT_PADDING, 0, GRID_COUNT_PADDING, 0))
        countPlate:SetContent(countRow)
        countPlate:SetVisibility(VISIBILITY_COLLAPSED)
        piece.countPlate = countPlate
        piece.countRow = countRow
        piece.countSlot = gridChild(layer, countPlate, 0, 0)
        grid.pieces[index] = piece
    end

    return grid.pieces[index]
end

-- The carried piece's landing footprint and the ghost that follows the cursor, made on first drag.
local function dragWidgets(grid)
    if not grid.dragParts then
        local landing = assert(image(COLORS.gridDropOpen, nil, GRID_CELL, GRID_CELL), "grid drag image unavailable")
        local dragParts = { landing = landing, landingSlot = gridChild(grid.dragLayer, landing, 0, 0) }

        landing:SetVisibility(VISIBILITY_COLLAPSED)
        dragParts.ghost = pieceWidgets(grid.dragLayer, COLORS.gridGhost)
        grid.dragParts = dragParts
    end

    return grid.dragParts
end

-- Draws a piece's frame, icon and layers with its footprint's top-left at left, top (grid units).
local function drawPiece(key, piece, item, left, top)
    local frameLeft, frameTop = left + GRID_GAP / 2, top + GRID_GAP / 2
    local frameWidth, frameHeight = item.width * GRID_CELL - GRID_GAP, item.height * GRID_CELL - GRID_GAP
    local inset = GRID_ICON_INSET
    local iconLeft, iconTop = frameLeft + inset, frameTop + inset
    local iconWidth, iconHeight = frameWidth - 2 * inset, frameHeight - 2 * inset
    local iconTint = item.onPerson == 0 and COLORS.gridIconStashed or COLORS.white

    setOnce(key .. ".rect", string.format("%g,%g,%g,%g", frameLeft, frameTop, frameWidth, frameHeight), function()
        setImageSize(piece.frame, frameWidth, frameHeight)
        piece.frameSlot:SetPadding(padding(frameLeft, frameTop))

        if piece.countSlot then
            piece.countSlot:SetPadding(padding(frameLeft + GRID_COUNT_INSET, frameTop + frameHeight - GRID_COUNT_HEIGHT))
        end
    end)

    showIcon(key .. ".icon", piece.icon, piece.iconSlot, item.icon, iconLeft, iconTop, iconWidth, iconHeight, iconTint)

    -- Attachment textures share the body texture's size and framing, so they fit the same box.
    for layerIndex, layer in ipairs(piece.layers) do
        local path = item.icon ~= "" and (item.iconLayers or {})[layerIndex] or ""

        showIcon(key .. ".layer" .. layerIndex, layer.image, layer.slot, path, iconLeft, iconTop, iconWidth, iconHeight, iconTint)
    end
end

local function hidePieceWidgets(key, piece)
    setVisible(key .. ".frame", piece.frame, false)
    setVisible(key .. ".icon", piece.icon, false)

    for layerIndex, layer in ipairs(piece.layers) do
        setVisible(key .. ".layer" .. layerIndex, layer.image, false)
    end
end

-- A stack's count, or for a stack split with the stash "on Skif / in stash" with the stashed
-- side dimmed. A piece wholly in the stash dims its whole count, like its icon. A single item
-- has no count, and no plate.
---@param item ZoneCodexGridItem
local function showCount(key, piece, item)
    local onPerson = item.onPerson or item.count
    local split = onPerson > 0 and onPerson < item.count
    local counted = item.count > 1 or split

    setText(key .. ".count", piece.count, counted and tostring(split and onPerson or item.count) or "")
    setText(key .. ".stashed", piece.stashed, split and " / " .. (item.count - onPerson) or "")
    setVisible(key .. ".stashed", piece.stashed, split)
    setOnce(key .. ".countOpacity", onPerson == 0 and GRID_DIMMED_OPACITY or 1, function(opacity)
        piece.countRow:SetRenderOpacity(opacity)
    end)
    setVisible(key .. ".count", piece.countPlate, counted)
end

---@param grid table The pane.
---@param content ZoneCodexGridContent
---@param left number
---@param top number
---@param base integer Cells in the panes before this one, so cell indexes are page-wide.
local function showGrid(grid, content, left, top, base)
    local name = grid.name
    local columns, rows = content.columns, content.rows
    local width, height = columns * GRID_CELL, rows * GRID_CELL

    if grid.top ~= top or grid.left ~= left or grid.columns ~= columns then
        grid.origin = nil
    end

    grid.base, grid.columns, grid.left, grid.rows, grid.top = base, columns, left, rows, top
    setPadding(name, grid.slot, padding(left, top, 0, HINT_BAR_HEIGHT + 10))
    setOnce(name .. ".size", width .. "x" .. height, function()
        grid.box:SetWidthOverride(width + GRID_SCROLLBAR_ROOM)
        setImageSize(grid.background, width, height)
    end)

    for index = 1, columns * rows do
        local key = name .. ".cell" .. index
        local cell = gridCell(grid, index)
        local column, row = (index - 1) % columns, (index - 1) // columns

        setVisible(key, cell.image, true, VISIBILITY_VISIBLE)
        setOnce(key .. ".cell", column .. "," .. row, function()
            cell.slot:SetPadding(padding(column * GRID_CELL + GRID_GAP / 2, row * GRID_CELL + GRID_GAP / 2))
        end)
    end

    for index = columns * rows + 1, #grid.cells do
        setVisible(name .. ".cell" .. index, grid.cells[index].image, false)
    end

    grid.occupants = {}

    for index, item in ipairs(content.pieces) do
        local key = name .. ".piece" .. index
        local piece = gridPiece(grid, index)

        for row = item.y, item.y + item.height - 1 do
            for column = item.x, item.x + item.width - 1 do
                grid.occupants[row * columns + column + 1] = index
            end
        end

        setVisible(key .. ".frame", piece.frame, true)
        drawPiece(key, piece, item, item.x * GRID_CELL, item.y * GRID_CELL)
        showCount(key, piece, item)
    end

    for index = #content.pieces + 1, #grid.pieces do
        local key = name .. ".piece" .. index
        local piece = grid.pieces[index]

        hidePieceWidgets(key, piece)
        setVisible(key .. ".count", piece.countPlate, false)
    end

    grid.shownPieces = content.pieces
end

-- The panes showing a grid now, in page order.
local function shownPanes()
    local panes = {}

    for _, pane in ipairs(parts and parts.grids or {}) do
        if pane.shownPieces then
            panes[#panes + 1] = pane
        end
    end

    return panes
end

-- The pane holding a page-wide cell index, and the index within it.
local function paneOfCell(index)
    for _, pane in ipairs(shownPanes()) do
        local localIndex = index - pane.base

        if localIndex >= 1 and localIndex <= pane.columns * pane.rows then
            return pane, localIndex
        end
    end

    return nil
end

local function buildHintBar()
    parts.status = text(STYLES.status)
    parts.controls = text(STYLES.hint)
    place(parts.status, ALIGN_LEFT, ALIGN_BOTTOM, padding(15, 0, 0, 26))
    place(parts.controls, ALIGN_RIGHT, ALIGN_BOTTOM, padding(0, 0, 15, 30))
end

function ArchivePage.hide()
    if parts then
        for index, widget in ipairs(parts.all) do
            local ok, errorMessage = pcall(function()
                if Unreal.isValid(widget) then
                    widget:RemoveFromParent()
                end
            end)

            if not ok then
                Unreal.log("Archive cleanup failed for widget " .. index .. ": " .. tostring(errorMessage))
            end
        end
    end

    parts, shown = nil, {}
end

function ArchivePage.isShown()
    return parts ~= nil
end

function ArchivePage.isAlive()
    if not parts then
        return false
    end

    for _, widget in ipairs(parts.all) do
        if not Unreal.isValid(widget) then
            return false
        end
    end

    return true
end

---@param archive { page: any, root: any }
---@param options { popupDelay: number|nil, rows: integer, tabTitles: string[] }
function ArchivePage.show(archive, controller, options)
    ArchivePage.hide()

    local ok, errorMessage = pcall(function()
        parts = {
            all = {},
            controller = controller,
            imagesAvailable = true,
            outer = archive.page.WidgetTree,
            popupDelay = options.popupDelay or POPUP_DEFAULT_DELAY,
            root = archive.root,
            rows = {},
            tabs = {},
            wheelAvailable = true,
        }
        buildFrame()
        buildTabs(options.tabTitles)
        buildRows(options.rows)
        buildDetail()
        buildHintBar()
    end)

    if not ok then
        ArchivePage.hide()
        error("Archive page creation failed: " .. tostring(errorMessage), 0)
    end

    -- The grid is an extra: without it, inventory categories list their items as text.
    local gridOk, gridError = pcall(function()
        parts.grids = { buildGridPane(1), buildGridPane(2) }
    end)

    if not gridOk then
        parts.grids = nil
        Unreal.log("inventory grid unavailable (" .. tostring(gridError) .. "); listing items as text")
    end
end

---@class ZoneCodexGridItem
---@field caliber string Pieces sharing a non-empty caliber highlight together on hover.
---@field count integer
---@field equipped boolean
---@field height integer Cells.
---@field icon string
---@field iconLayers string[] Attachment textures stacked over the icon, each the icon's size.
---@field key string The piece's persistent layout key.
---@field onPerson integer|nil How many of count Skif carries; nil means all of them.
---@field popup ZoneCodexItemPopup
---@field width integer Cells.
---@field x integer 0-based column.
---@field y integer 0-based row.

---@class ZoneCodexItemPopup
---@field ammo string Ammo a gun fires, comma separated, or "".
---@field cost number Coupons per item.
---@field description string
---@field fitting string Guns an ammo box fits, comma separated, or "".
---@field name string
---@field weight number Kilograms per item.

---@class ZoneCodexGridContent
---@field columns integer
---@field pieces ZoneCodexGridItem[]
---@field rows integer Rows to draw; see ArchivePage.gridRows.

---@class ZoneCodexGridDrag
---@field grabX integer Column of the piece the cursor holds it by.
---@field grabY integer Row of the piece the cursor holds it by.
---@field key string The carried piece.
---@field pane integer The grid pane it belongs to.
---@field valid boolean Whether it would drop at x, y.
---@field x integer|nil Column it would drop at; nil while the cursor is off its pane.
---@field y integer|nil

---@class ZoneCodexPageContent
---@field controls string
---@field detail { body: string, grids: ZoneCodexGridContent[]|nil, icon: string, image: string, key: string, subtitle: string, title: string }
---@field maskIcons boolean Icons are white masks (faction badges) that need a tint.
---@field plainRows boolean|nil Rows are text only, without icons.
---@field rows (ZoneCodexRow|false)[]
---@field selectedTab integer
---@field status string

---@param content ZoneCodexPageContent
function ArchivePage.setContent(content)
    if not parts then
        return
    end

    for index, tab in ipairs(parts.tabs) do
        local selected = index == content.selectedTab
        local key = "tab" .. index

        if tab.background then
            setColor(key, tab.background, selected and COLORS.tabSelected or COLORS.tab)
        end

        for capIndex, cap in ipairs(tab.caps) do
            setColor(key .. ".cap" .. capIndex, cap, selected and COLORS.tabSelected or COLORS.tab)
        end

        setVisible(key .. ".label", tab.label, selected, tab.labelState)
        setVisible(key .. ".idleLabel", tab.idleLabel, not selected, tab.labelState)
    end

    local iconTint = content.maskIcons and COLORS.badge or COLORS.white
    local textLeft = content.plainRows and ROW_PLAIN_TEXT_LEFT or ROW_TEXT_LEFT

    for index, row in ipairs(parts.rows) do
        local item = content.rows[index]
        local key = "row" .. index
        local isHeader = item and item.header or false
        local entryItem = not isHeader and item or nil

        -- Section headers are labels: no hover, selection, icon, or entry text.
        row.filled = entryItem and true or false
        setText(key .. ".name", row.name, entryItem and entryItem.name or "")
        setText(key .. ".subtitle", row.subtitle, entryItem and entryItem.subtitle or "")
        setText(key .. ".header", row.header, isHeader and item.name or "")
        setPadding(key .. ".name", row.nameSlot, padding(textLeft, row.top + 4))
        setPadding(key .. ".subtitle", row.subtitleSlot, padding(textLeft, row.top + 38))

        if row.band then
            setVisible(key .. ".band", row.band, isHeader)
        end

        if row.selected then
            setVisible(key .. ".selected", row.selected, entryItem and entryItem.selected or false)
        end

        if row.icon then
            local path = entryItem and not content.plainRows and entryItem.icon or ""
            local iconTop = row.top + (ROW_HEIGHT - ROW_ICON_HEIGHT) / 2

            showIcon(key .. ".icon", row.icon, row.iconSlot, path, ROW_ICON_LEFT, iconTop, ROW_ICON_WIDTH, ROW_ICON_HEIGHT, iconTint)
        end
    end

    local detail = parts.detail
    local hasIcon = false

    if detail.icon then
        showIcon("detail.icon", detail.icon, detail.iconSlot, content.detail.icon, DETAIL_LEFT, DETAIL_TOP, DETAIL_ICON_SIZE, DETAIL_ICON_SIZE, iconTint)
        hasIcon = shown["detail.icon.visible"] == true
        setVisible("detail.iconBox", detail.iconBox, hasIcon)
    end

    -- Entries without an icon pull the title left and the body up.
    local titleLeft = hasIcon and DETAIL_LEFT + DETAIL_ICON_SIZE + 24 or DETAIL_LEFT
    local headerBottom = DETAIL_TOP + (hasIcon and DETAIL_ICON_SIZE or 72) + 12
    local bodyTop = headerBottom + DIVIDER_HEIGHT + 14

    setPadding("detail.title", detail.titleSlot, padding(titleLeft, DETAIL_TOP + (hasIcon and 30 or 0)))
    setPadding("detail.subtitle", detail.subtitleSlot, padding(titleLeft, DETAIL_TOP + (hasIcon and 74 or 44)))

    if detail.dividerSlot then
        setPadding("detail.divider", detail.dividerSlot, padding(DETAIL_LEFT, headerBottom, DETAIL_INSET))
    end

    if detail.picture then
        local pictureLeft = DETAIL_LEFT + DETAIL_TEXT_WIDTH + DETAIL_IMAGE_GAP

        showIcon("detail.picture", detail.picture, detail.pictureSlot, content.detail.image, pictureLeft, bodyTop, DETAIL_IMAGE_WIDTH, DETAIL_IMAGE_HEIGHT)
    end

    setPadding("detail.body", detail.bodySlot, padding(DETAIL_LEFT, bodyTop, 0, HINT_BAR_HEIGHT + 10))
    setText("detail.title", detail.title, content.detail.title)
    setText("detail.subtitle", detail.subtitle, content.detail.subtitle)
    setText("detail.body", detail.body, content.detail.body)

    local gridContents = parts.grids and content.detail.grids or nil

    setVisible("detail.bodyFrame", detail.bodyFrame, gridContents == nil, VISIBILITY_SELF_HIT_TEST_INVISIBLE)

    -- The side pane sits right of the main one, each with its own scrollbar.
    local paneLeft, base = DETAIL_LEFT, 0

    for paneIndex, pane in ipairs(parts.grids or {}) do
        local paneContent = gridContents and gridContents[paneIndex]

        setVisible(pane.name .. ".box", pane.box, paneContent ~= nil, VISIBILITY_SELF_HIT_TEST_INVISIBLE)

        if paneContent then
            showGrid(pane, paneContent, paneLeft, bodyTop, base)
            paneLeft = paneLeft + paneContent.columns * GRID_CELL + GRID_SCROLLBAR_ROOM + GRID_PANE_GAP
            base = base + paneContent.columns * paneContent.rows
        else
            pane.shownPieces = nil
        end
    end

    -- A new entry starts at the top; count refreshes of the same entry keep the reader's place.
    setOnce("detail.key", content.detail.key, function()
        local scrollBoxes = { detail.scroll }

        for _, pane in ipairs(parts.grids or {}) do
            scrollBoxes[#scrollBoxes + 1] = pane.scroll
        end

        for _, scrollBox in ipairs(scrollBoxes) do
            pcall(function()
                scrollBox:ScrollToStart()
            end)
        end
    end)

    setText("status", parts.status, content.status)
    setText("controls", parts.controls, content.controls)
end

---@return boolean scrollable Whether the detail body sits in a real scroll panel.
function ArchivePage.hasDetailScroll()
    return parts ~= nil and parts.detail.scroll ~= nil
end

---@return boolean available Whether inventory categories can show their item grid.
function ArchivePage.hasGrid()
    return parts ~= nil and parts.grids ~= nil
end

-- Columns per pane that fill the grid area: one wide grid, or a main grid and a side grid.
---@param split boolean
---@return integer[]
function ArchivePage.gridColumns(split)
    local function fit(width)
        return (width - GRID_SCROLLBAR_ROOM) // GRID_CELL
    end

    if not split then
        return { fit(GRID_AREA_WIDTH) }
    end

    local sideWidth = GRID_SIDE_COLUMNS * GRID_CELL + GRID_SCROLLBAR_ROOM

    return { fit(GRID_AREA_WIDTH - sideWidth - GRID_PANE_GAP), GRID_SIDE_COLUMNS }
end

-- Scrolls the detail panel by a step, as [ and ] do; false when there's no panel to scroll.
---@param direction integer 1 down, -1 up.
---@return boolean
function ArchivePage.scrollDetail(direction)
    if not ArchivePage.hasDetailScroll() then
        return false
    end

    local scrollBox = parts.detail.scroll
    local ok, errorMessage = pcall(function()
        local endOffset = scrollBox:GetScrollOffsetOfEnd()
        local offset = scrollBox:GetScrollOffset() + direction * DETAIL_SCROLL_STEP

        scrollBox:SetScrollOffset(math.max(0, math.min(endOffset, offset)))
    end)

    if not ok and not parts.scrollWarned then
        parts.scrollWarned = true
        Unreal.log("detail keyboard scroll failed (" .. tostring(errorMessage) .. "); the wheel still scrolls")
    end

    return true
end

local function isHovered(widget)
    local ok, hovered = pcall(function()
        return widget:IsHovered()
    end)

    return ok and hovered == true
end

-- The grid cell under the cursor: the last one first, since the mouse mostly stays put. Scroll
-- boxes never report hover in game, so they can't gate the scan. The cell layer's own hover
-- gates it once the layer has been seen hovered along with a cell; until then every poll scans.
local function hoveredCell(grid)
    if not grid.shownPieces then
        return nil
    end

    local layerHovered = isHovered(grid.cellLayer)

    if grid.layerHoverWorks and not layerHovered then
        return nil
    end

    local count = grid.columns * grid.rows
    local last = grid.hoverCell
    local found = nil

    if last and last <= count and isHovered(grid.cells[last].image) then
        found = last
    else
        for index = 1, count do
            if index ~= last and isHovered(grid.cells[index].image) then
                found = index
                break
            end
        end
    end

    if found and layerHovered then
        grid.layerHoverWorks = true
    end

    return found
end

-- The cursor in Slate units, with the pane's scroll added so it compares to grid positions, and
-- that scroll.
local function gridCursor(grid)
    local mouse, scale = Unreal.mousePosition(), Unreal.viewportScale()

    if not (mouse and scale) then
        return nil
    end

    local ok, scrolled = pcall(function()
        return grid.scroll:GetScrollOffset()
    end)

    scrolled = ok and type(scrolled) == "number" and scrolled or 0
    return mouse.X / scale, mouse.Y / scale + scrolled, scrolled
end

-- Slate keeps the old cell hovered when the grid scrolls under a still cursor, until the cursor
-- moves; call every poll so a scroll is seen.
---@return boolean
local function hoverIsStale(grid)
    local x, y, scrolled = gridCursor(grid)

    if not x then
        return true
    end

    local last = grid.lastCursor

    grid.lastCursor = { scrolled = scrolled, x = x, y = y - scrolled }

    if last and last.scrolled ~= scrolled then
        grid.hoverStale = true
    elseif last and (last.x ~= x or last.y ~= y - scrolled) then
        grid.hoverStale = nil
    end

    return grid.hoverStale == true
end

-- Slate hover goes quiet while the mouse button is held (the press captures the mouse), so a
-- dragged piece finds its cell from the cursor instead, through the grid's on-screen origin.
-- Each hovered cell bounds that origin to a cell-sized range; the ranges narrow as the cursor
-- moves. A sample that contradicts the rest (the window moved) starts over.
local function learnGridOrigin(grid, cell)
    local x, y = gridCursor(grid)

    if not x then
        return
    end

    local column, row = (cell - 1) % grid.columns, (cell - 1) // grid.columns
    local slack = GRID_ORIGIN_SLACK
    local sample = {
        bottom = y - row * GRID_CELL + slack,
        left = x - (column + 1) * GRID_CELL - slack,
        right = x - column * GRID_CELL + slack,
        top = y - (row + 1) * GRID_CELL - slack,
    }
    local known = grid.origin

    if known then
        local merged = {
            bottom = math.min(known.bottom, sample.bottom),
            left = math.max(known.left, sample.left),
            right = math.min(known.right, sample.right),
            top = math.max(known.top, sample.top),
        }

        if merged.left <= merged.right and merged.top <= merged.bottom then
            sample = merged
        end
    end

    grid.origin = sample
end

-- The cell under the cursor by position, and the cursor in grid units; nil off the grid or
-- before any cell has been hovered.
local function cursorCell(grid)
    local origin = grid.origin
    local x, y = gridCursor(grid)

    if not (origin and x) then
        return nil
    end

    local left, top = x - (origin.left + origin.right) / 2, y - (origin.top + origin.bottom) / 2
    local column, row = math.floor(left / GRID_CELL), math.floor(top / GRID_CELL)

    if column < 0 or column >= grid.columns or row < 0 or row >= grid.rows then
        return nil
    end

    return row * grid.columns + column + 1, left, top
end

-- Slate hover only: UE4SS can't pass FGeometry to IsUnderLocation, so a geometry hit test
-- never matched in game.
---@return "tab"|"row"|"cell"|nil kind
---@return integer|nil index A cell counts row by row from 1.
function ArchivePage.hovered()
    if not parts then
        return nil
    end

    for _, kind in ipairs({ "tab", "row" }) do
        for index, item in ipairs(parts[kind .. "s"]) do
            for _, widget in ipairs(item.hits) do
                if isHovered(widget) then
                    return kind, index
                end
            end
        end
    end

    for _, pane in ipairs(shownPanes()) do
        local cell = hoveredCell(pane)

        if cell then
            return "cell", pane.base + cell
        end
    end

    return nil
end

-- Rows the inventory grid draws for pieces spanning `spanRows`: a spare row to drag into, and
-- never fewer than a screenful.
---@param spanRows integer
---@return integer
function ArchivePage.gridRows(spanRows)
    return math.max(spanRows + GRID_SPARE_ROWS, GRID_MIN_ROWS)
end

-- A page-wide grid cell's 0-based column and row in its pane, the shown piece covering it, if
-- any, and the pane's number.
---@param index integer
---@return integer|nil column
---@return integer|nil row
---@return ZoneCodexGridItem|nil item
---@return integer|nil pane
function ArchivePage.gridCell(index)
    local grid, localIndex = paneOfCell(index)

    if not grid then
        return nil
    end

    local occupant = grid.occupants[localIndex]
    local column, row = (localIndex - 1) % grid.columns, (localIndex - 1) // grid.columns

    return column, row, occupant and grid.shownPieces[occupant] or nil, grid.index
end

-- The cell the last hover update found under the cursor, or nil off the grids.
---@return integer|nil column
---@return integer|nil row
---@return integer|nil pane
function ArchivePage.hoveredGridCell()
    for _, pane in ipairs(shownPanes()) do
        if pane.hoverCell then
            local column, row = ArchivePage.gridCell(pane.base + pane.hoverCell)

            return column, row, pane.index
        end
    end

    return nil
end

-- Tints the hovered piece and its caliber matches. A carried piece stays lit where it was, a
-- ghost of it follows the cursor, and its landing footprint shows green where it fits and red
-- where it would collide.
local function paintGrid(grid)
    local drag = parts.gridDrag

    if drag and drag.pane ~= grid.index then
        drag = nil
    end

    local hoveredPiece = grid.hoveredPiece
    local caliber = hoveredPiece and hoveredPiece.caliber or ""
    local carried = nil
    local name = grid.name

    for pieceIndex, item in ipairs(grid.shownPieces or {}) do
        local tint = COLORS.gridPiece

        if drag and item.key == drag.key then
            tint, carried = COLORS.gridItemHover, item
        elseif item == hoveredPiece then
            tint = COLORS.gridItemHover
        elseif caliber ~= "" and item.caliber == caliber then
            tint = COLORS.gridMatch
        end

        setColor(name .. ".piece" .. pieceIndex .. ".frame", grid.pieces[pieceIndex].frame, tint)
    end

    if not (carried or grid.dragParts) then
        return
    end

    local dragParts = dragWidgets(grid)
    local landing = carried and drag.x ~= nil
    local cursor = carried and grid.cursor

    setVisible(name .. ".landing", dragParts.landing, landing)

    if landing then
        local width, height = carried.width * GRID_CELL - GRID_GAP, carried.height * GRID_CELL - GRID_GAP

        setColor(name .. ".landing", dragParts.landing, drag.valid and COLORS.gridDropOpen or COLORS.gridDropBlocked)
        setOnce(name .. ".landing.size", width .. "x" .. height, function()
            setImageSize(dragParts.landing, width, height)
        end)
        setPadding(name .. ".landing", dragParts.landingSlot, padding(drag.x * GRID_CELL + GRID_GAP / 2, drag.y * GRID_CELL + GRID_GAP / 2))
    end

    if cursor then
        -- The cursor holds the ghost by the middle of the cell it was picked up by. It stays
        -- inside the grid, which would otherwise grow to fit it and change the scroll range.
        local left = cursor.x - (drag.grabX + 0.5) * GRID_CELL
        local top = cursor.y - (drag.grabY + 0.5) * GRID_CELL

        left = math.floor(math.max(0, math.min(left, (grid.columns - carried.width) * GRID_CELL)))
        top = math.floor(math.max(0, math.min(top, (grid.rows - carried.height) * GRID_CELL)))

        setVisible(name .. ".ghost.frame", dragParts.ghost.frame, true)
        drawPiece(name .. ".ghost", dragParts.ghost, carried, left, top)
    else
        hidePieceWidgets(name .. ".ghost", dragParts.ghost)
    end
end

-- Shows a carried piece where it would drop, tinted by whether it fits; nil puts it back.
---@param drag ZoneCodexGridDrag|nil
function ArchivePage.setDrag(drag)
    if parts and parts.grids then
        parts.gridDrag = drag

        for _, pane in ipairs(parts.grids) do
            paintGrid(pane)
        end
    end
end

local function hoverFlags(items, field)
    local flags = {}

    for index, item in ipairs(items) do
        flags[index] = item[field] and (isHovered(item[field]) and "1" or "0") or "-"
    end

    return table.concat(flags)
end

-- Which page widgets Slate reports as hovered, one flag per tab or row ("-" when absent),
-- so a missed click shows whether hover reaches the page at all.
---@return string
function ArchivePage.hoverReport()
    if not parts then
        return "no page"
    end

    local paneFlags = {}

    for _, grid in ipairs(parts.grids or {}) do
        local hoveredCells = 0

        for _, cell in ipairs(grid.cells) do
            hoveredCells = hoveredCells + (isHovered(cell.image) and 1 or 0)
        end

        paneFlags[#paneFlags + 1] = string.format(
            "%s layer=%s cells=%d",
            isHovered(grid.scroll) and "1" or "0",
            isHovered(grid.cellLayer) and "1" or "0",
            hoveredCells
        )
    end

    local gridFlags = #paneFlags > 0 and table.concat(paneFlags, " | ") or "-"

    return string.format(
        "root=%s detail=%s grid=%s tabs=%s rowWheels=%s rowBoxes=%s rowImages=%s",
        isHovered(parts.root) and "1" or "0",
        parts.detail.scroll and (isHovered(parts.detail.scroll) and "1" or "0") or "-",
        gridFlags,
        hoverFlags(parts.tabs, "background"),
        hoverFlags(parts.rows, "wheel"),
        hoverFlags(parts.rows, "wheelBox"),
        hoverFlags(parts.rows, "hover")
    )
end

-- A click is handled on the poll after the press, so the target hovered on the previous poll
-- (at most one poll old) catches presses that already changed the hover state.
---@return "tab"|"row"|"cell"|nil kind
---@return integer|nil index
---@return { X: number, Y: number }|nil mouse The cursor, for diagnosing a missed click.
function ArchivePage.clickTarget()
    if not parts then
        return nil
    end

    local kind, index = ArchivePage.hovered()

    if kind then
        return kind, index
    end

    if parts.lastHover then
        return parts.lastHover.kind, parts.lastHover.index
    end

    return nil, nil, Unreal.mousePosition()
end

local function wheelNotches(scrollBox)
    if not scrollBox then
        return 0
    end

    local ok, offset = pcall(function()
        return scrollBox:GetScrollOffset()
    end)

    if not ok or type(offset) ~= "number" then
        return 0
    end

    local delta = offset - WHEEL_CENTER

    if math.abs(delta) < 1 then
        return 0
    end

    pcall(function()
        scrollBox:SetScrollOffset(WHEEL_CENTER)
    end)

    if math.abs(delta) > WHEEL_MAX_DELTA then
        return 0
    end

    local notches = math.max(1, math.floor(math.abs(delta) / WHEEL_NOTCH + 0.5))

    return delta > 0 and notches or -notches
end

-- List wheel notches since the last call, positive for down, then re-arms the catchers. The
-- detail panel scrolls itself natively.
---@return integer listNotches
function ArchivePage.takeWheel()
    if not parts then
        return 0
    end

    local listNotches = 0

    for _, row in ipairs(parts.rows) do
        listNotches = listNotches + wheelNotches(row.wheel)
    end

    return listNotches
end

local function setPopupVisibility(popup, visibility)
    if popup.visibility ~= visibility then
        popup.visibility = visibility
        pcall(function()
            popup.widget:SetVisibility(visibility)
        end)
    end
end

-- Collapses the popup and forgets the dwell, so the next hovered piece waits again.
local function hidePopup()
    parts.dwell = nil

    if parts.popup then
        setPopupVisibility(parts.popup, VISIBILITY_COLLAPSED)
    end
end

-- Called while the Archive tab is hidden, so a stale hover can't catch a later click.
function ArchivePage.forgetHover()
    if parts then
        parts.lastHover = nil

        for _, pane in ipairs(parts.grids or {}) do
            pane.hoverCell = nil
        end

        hidePopup()
    end
end

-- Every named widget in the popup's tree. Only a few of W_ItemInfo's parts are Blueprint
-- variables, so most can't be reached as properties and are found here by name instead.
local function popupNamedParts(widget)
    local named = {}

    local function walk(node, depth)
        local nameOk, name = pcall(function()
            return node:GetFName():ToString()
        end)

        if nameOk and type(name) == "string" then
            named[name] = node
        end

        local countOk, childCount = pcall(function()
            return node:GetChildrenCount()
        end)

        if depth >= 32 or not countOk or type(childCount) ~= "number" then
            return
        end

        for childIndex = 0, childCount - 1 do
            local childOk, child = pcall(function()
                return node:GetChildAt(childIndex)
            end)

            if childOk and Unreal.isValid(child) then
                walk(child, depth + 1)
            end
        end
    end

    local rootOk, root = pcall(function()
        return widget.WidgetTree.RootWidget
    end)

    if rootOk and Unreal.isValid(root) then
        walk(root, 0)
    end

    return named
end

-- The game's own inventory tooltip, W_ItemInfo. Its C++ fills it from a live item, which the
-- codex doesn't have, so its named parts are filled and the rest collapsed. Created on first
-- hover; if that fails the grid simply has no popup.
local function popupWidget()
    if parts.popupFailed then
        return nil
    end

    if parts.popup then
        return parts.popup
    end

    local ok, widget = pcall(Unreal.createUserWidget, parts.controller, Unreal.ITEM_INFO_WIDGET)

    if not ok then
        parts.popupFailed = true
        Unreal.log("item popup unavailable (" .. tostring(widget) .. "); the grid has no hover details")
        return nil
    end

    track(widget)
    widget:SetVisibility(VISIBILITY_COLLAPSED)
    parts.popup = {
        missing = {},
        named = popupNamedParts(widget),
        slot = place(widget, ALIGN_LEFT, ALIGN_TOP, padding()),
        visibility = VISIBILITY_COLLAPSED,
        widget = widget,
    }
    return parts.popup
end

-- Item-specific parts the codex has no data for: durability, stats, armor, artifact slots,
-- fire modes, magazine, radiation, attachments, and the blueprint marker.
local POPUP_UNUSED_PARTS = {
    "ArmorValuesBox",
    "ArtContainersBox",
    "BlueprintIndicatorText",
    "DurabilityOverlay",
    "FireTypesBox",
    "FireTypesBox1",
    "ImageAttach",
    "ItemStatValueBox",
    "MagBox",
    "RadiationMark",
    "WeaponInfoBox",
}

-- A part found in the widget tree, or failing that a property; nil if the widget lacks it.
local function popupPart(popup, name)
    local part = popup.named[name]

    if not part then
        local ok, property = pcall(function()
            return popup.widget[name]
        end)

        part = ok and property or nil
    end

    if Unreal.isValid(part) then
        return part
    end

    popup.missing[name] = true
    return nil
end

local function setPopupText(popup, name, value)
    local part = popupPart(popup, name)

    if part then
        pcall(function()
            part:SetText(FText(value))
        end)
    end
end

local function showPopupPart(popup, name, visible)
    local part = popupPart(popup, name)

    if part then
        pcall(function()
            part:SetVisibility(visible and VISIBILITY_HIT_TEST_INVISIBLE or VISIBILITY_COLLAPSED)
        end)
    end
end

-- Missing parts are logged once, as they may leave item-specific blocks showing.
---@param item ZoneCodexGridItem
local function fillPopup(popup, item)
    local info = item.popup

    for _, name in ipairs(POPUP_UNUSED_PARTS) do
        showPopupPart(popup, name, false)
    end

    setPopupText(popup, "HeaderText", info.name)
    setPopupText(popup, "ItemDescription", info.description)
    setPopupText(popup, "Price", string.format("%d", math.floor(info.cost * item.count + 0.5)))
    setPopupText(popup, "Weight", string.format("%.2f", info.weight * item.count))
    setPopupText(popup, "OneItemWeight", string.format("%.2f", info.weight))
    showPopupPart(popup, "OneItemWeight", item.count > 1)
    setPopupText(popup, "AmmoTypeRichText", info.ammo)
    showPopupPart(popup, "AmmoTypeBox", info.ammo ~= "")
    setPopupText(popup, "FittingWeaponsRichText", info.fitting)
    showPopupPart(popup, "FittingWeaponsBox", info.fitting ~= "")
    showPopupPart(popup, "EquipmentMarkOverlay", item.equipped == true)

    if next(popup.missing) and not popup.missingLogged then
        local names = {}

        for name in pairs(popup.missing) do
            names[#names + 1] = name
        end

        table.sort(names)
        popup.missingLogged = true
        Unreal.log("item popup parts not found: " .. table.concat(names, ", "))
    end
end

-- The popup waits for the cursor to rest on a piece for the popup delay; moving first restarts
-- the wait. Once shown, it stays while the cursor is on that piece.
---@return boolean
local function popupDue(grid, item)
    local mouse = Unreal.mousePosition()
    local at = mouse and string.format("%g,%g", mouse.X, mouse.Y) or ""
    local now = os.clock and os.clock() or 0
    local key = grid.name .. "/" .. item.key
    local dwell = parts.dwell

    if dwell and dwell.key == key and (dwell.due or dwell.at == at) then
        dwell.due = dwell.due or now - dwell.since >= parts.popupDelay
        return dwell.due
    end

    parts.dwell = { at = at, due = parts.popupDelay <= 0, key = key, since = now }
    return parts.dwell.due
end

-- Left of the piece, level with its top and held above the hint bar; right of it only when the
-- left would run off the page. While the dwell runs the popup is filled but hidden, which still
-- lays it out, so its size is known by the time it shows.
---@param grid table The piece's pane.
---@param item ZoneCodexGridItem
---@param visible boolean
local function showPopup(grid, item, visible)
    local popup = popupWidget()

    if not popup then
        return
    end

    local fillKey = item.key .. "x" .. item.count
    local ok, errorMessage = pcall(function()
        if popup.filled ~= fillKey then
            fillPopup(popup, item)
            popup.filled = fillKey
        end

        local scrolled = grid.scroll:GetScrollOffset()
        local size = popup.widget:GetDesiredSize()
        local width = size ~= nil and type(size.X) == "number" and size.X or 0
        local height = size ~= nil and type(size.Y) == "number" and size.Y or 0
        local left = grid.left + item.x * GRID_CELL - POPUP_GAP - width
        local top = grid.top + item.y * GRID_CELL - (type(scrolled) == "number" and scrolled or 0)

        if left < 0 then
            left = grid.left + (item.x + item.width) * GRID_CELL + POPUP_GAP
        end

        top = math.max(0, math.min(top, POPUP_MAX_BOTTOM - height))
        setPadding("popup", popup.slot, padding(left, top))
        setPopupVisibility(popup, visible and VISIBILITY_HIT_TEST_INVISIBLE or VISIBILITY_HIDDEN)
    end)

    if not ok and not parts.popupWarned then
        parts.popupWarned = true
        Unreal.log("item popup not filled (" .. tostring(errorMessage) .. ")")
    end
end

-- Darkens the row under the mouse, like the vanilla list; polled because UMG events need Blueprint.
-- Over the inventory grid, the hovered piece lights up and so does every piece of its caliber:
-- a gun and the ammo it fires, or a box of ammo and every gun that takes it. The hovered piece
-- also shows the vanilla item popup once the cursor rests on it. A carried piece follows the
-- cursor instead.
function ArchivePage.updateHover()
    if not parts then
        return
    end

    local kind, index = ArchivePage.hovered()

    parts.lastHover = kind and { index = index, kind = kind } or nil

    for rowIndex, row in ipairs(parts.rows) do
        if row.hover then
            local hovered = kind == "row" and rowIndex == index and row.filled == true
            setColor("row" .. rowIndex .. ".hover", row.hover, hovered and COLORS.hover or COLORS.clear)
        end
    end

    local panes = shownPanes()

    if #panes == 0 then
        hidePopup()
        return
    end

    local drag = parts.gridDrag
    local hoveredPane, cell = nil, nil

    if kind == "cell" then
        hoveredPane, cell = paneOfCell(index)
    end

    -- A carried piece's release poll, or a scroll the cursor hasn't moved since, can report a
    -- stale cell, which would teach the origin a wrong spot.
    for _, pane in ipairs(panes) do
        pane.stale = hoverIsStale(pane)

        if pane == hoveredPane and not (drag or pane.stale) then
            learnGridOrigin(pane, cell)
        end

        pane.cursor = nil
    end

    -- While a piece is carried, the cursor's position stands in for Slate hover, which a held
    -- button silences; a hovered tab or row still means the cursor is off the grids. Only the
    -- carried piece's pane draws its ghost.
    if drag then
        local hoverTrusted = kind ~= nil and not (hoveredPane and hoveredPane.stale)

        for _, pane in ipairs(panes) do
            local cursorIndex, left, top = cursorCell(pane)

            if pane.index == drag.pane then
                pane.cursor = left and { x = left, y = top } or nil
            end

            if cursorIndex and not hoverTrusted then
                kind, hoveredPane, cell, hoverTrusted = "cell", pane, cursorIndex, true
            end
        end
    end

    for _, pane in ipairs(panes) do
        local hoverCell = kind == "cell" and pane == hoveredPane and cell or nil
        local occupant = hoverCell and pane.occupants[hoverCell]

        pane.hoverCell = hoverCell
        pane.hoveredPiece = not drag and occupant and pane.shownPieces[occupant] or nil
        paintGrid(pane)
    end

    local piece = hoveredPane and hoveredPane.hoveredPiece

    if piece then
        showPopup(hoveredPane, piece, popupDue(hoveredPane, piece))
    else
        hidePopup()
    end
end

return ArchivePage
