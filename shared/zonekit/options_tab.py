"""Generate the part of an options widget's graph that gives its mod a tab in Options.

The game's Options screen has a strip of tabs, and a switcher with one page per tab. Native code
builds the pages it knows about when the screen opens, and a Blueprint can't build a page of its
own. So the mod's tab borrows the Game page:

- A copy of the game's tab button, labelled with the mod's name and wearing the game tab's text
  styles, goes at the end of the strip.
- Native code selects it like any other tab, by Q/E or a click: it shows the selected tab's
  underline and collapses every other tab's. The mod opens its tab while its own underline shows
  and closes it when the underline collapses, so tabs from several mods take turns without
  knowing about each other.
- While the mod's tab is closed, its heading and rows are detached from the Game page. Opening
  shows only them on that page and focuses the first; closing puts the game's rows back.

No mod may write any tab's underline visibility: it is the only record of native selection.
"""

from t3d import (
    BOOL,
    DOUBLE,
    FLOAT,
    INT,
    NAME,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    object_type,
)

from blueprint_spec import (
    ANCHOR_TAB_NAME,
    DISPLAY_NAME,
    GAMEPLAY_CLASS,
    HEADING_GAP,
    KEYBOARD_HOLD_SECONDS,
    PANEL_CLASS,
    PANEL_SLOT_CLASS,
    PLAYER_CONTROLLER_CLASS,
    ROW_GAP,
    ROW_NATIVE_CLASS,
    SCROLL_BOX_CLASS,
    SETTINGS,
    SWITCHER_CLASS,
    TAB_CLASS,
    TAB_LABEL_NAME,
    TAB_LINE_NAME,
    TAB_NATIVE_CLASS,
    WIDGET_CLASS,
    row_variable,
)
from widget_graph import (
    COLLAPSED,
    SHOWN,
    TEXT,
    add_to_list,
    children_of,
    create_widget,
    invoke,
    is_named,
    is_rendered,
    join,
    owner_of,
    parent_of,
    player_controller,
    player_pawn,
    pure,
    row_has_focus,
    same_object,
    set_visibility,
    to_text,
    widgets_of_class,
)

CLOSE_TAB = "CloseModTab"
RESTORE_DESCRIPTION = "RestoreDescription"
WIDGETS = object_type(WIDGET_CLASS, True)
# The game sets these on each of its tabs in the designer; a new tab's class defaults name
# text styles that don't exist, which draws its label in the engine's fallback font.
TAB_STYLE: dict[str, PinType] = {"SetStyleIdHover": NAME, "SetStyleIdUnHover": NAME, "bEnableSelectAnimation": BOOL}

TAB_VARIABLES: dict[str, PinType] = {
    "TabClass": class_type(TAB_CLASS),
    "ModTab": object_type(TAB_NATIVE_CLASS),
    # The mod tab's underline, visible only while native code has the tab selected.
    "TabLine": object_type(WIDGET_CLASS),
    # The tab strip on screen, and the Game page's row list and the mod's heading in it.
    "TabStrip": object_type(PANEL_CLASS),
    "RowList": object_type(PANEL_CLASS),
    "Heading": object_type(WIDGET_CLASS),
    "IsTabOpen": BOOL,
    "WasTabSelected": BOOL,
    "KeyboardHoldSeconds": DOUBLE,
    # The game's rows the open tab collapsed, to show again when it closes.
    "HiddenRows": WIDGETS,
}


def menu_is_open(builder: GraphBuilder, position) -> Pin:
    """Whether any menu may be on screen: the game is paused, the cursor is shown, or there is no player.

    The Options screen only opens from a menu, and the scans that look for it walk every live
    user widget, which is too slow to run a few times a second during play.
    """
    x, y = position
    paused = pure(builder, GAMEPLAY_CLASS, "IsGamePaused", position, BOOL)
    cursor = builder.graph.get_member_variable(PLAYER_CONTROLLER_CLASS, "bShowMouseCursor", BOOL, (x, y + 200))
    builder.link(player_controller(builder, (x - 280, y + 200)), cursor["self"])
    no_player = builder.negate((x + 560, y + 400), builder.is_valid((x + 280, y + 400), player_pawn(builder, (x, y + 400))))
    return builder.either((x + 840, y), builder.either((x + 560, y), paused, cursor["bShowMouseCursor"]), no_player)


def call(builder: GraphBuilder, event_name: str, position, **parameters: tuple[PinType, str]) -> Node:
    node = builder.graph.call_custom_event(event_name, {name: pin_type for name, (pin_type, _) in parameters.items()}, position)

    for name, (_, literal) in parameters.items():
        node[name].default_value = literal

    return node


def find_page(builder: GraphBuilder, previous: Node, exec_pin: str, position) -> tuple[Node, Node]:
    """The Game page, as a widget, and the switcher it is a page of; the row list's owner is the page."""
    graph = builder.graph
    x, y = position
    page = builder.then(previous, graph.cast(WIDGET_CLASS, "AsWidget", position), exec_pin)
    builder.link(owner_of(builder, (x - 560, y + 240), builder.get("RowList", (x - 840, y + 240))), page["Object"])
    switcher = builder.then(page, graph.cast(SWITCHER_CLASS, "AsWidgetSwitcher", (x + 320, y)))
    builder.link(parent_of(builder, (x + 320, y + 240), page["AsWidget"]), switcher["Object"])
    return page, switcher


def attach_tab(builder: GraphBuilder, steps: Node, exec_pin: str, position) -> None:
    """Add the mod's tab to the end of the tab strip on screen, unless it is already there.

    The strip is the parent of the game's last tab. It is rebuilt each time Options opens, so the
    tab is made again for each new strip.
    """
    graph = builder.graph
    x, y = position
    found, tabs = widgets_of_class(builder, position, "TabClass")
    builder.then(steps, found, exec_pin)
    tab = tabs["Array Element"]
    anchored = builder.branch((x + 1240, y), builder.both(
        (x + 1240, y + 220), is_named(builder, (x + 640, y + 220), tab, ANCHOR_TAB_NAME), is_rendered(builder, (x + 640, y + 420), tab),
    ))
    builder.link(tabs["LoopBody"], anchored["execute"])
    strip = builder.then(anchored, graph.cast(PANEL_CLASS, "AsPanelWidget", (x + 1560, y)))
    builder.link(parent_of(builder, (x + 1240, y + 420), tab), strip["Object"])

    mod_tab = builder.get("ModTab", (x + 1560, y + 300))
    has_tab = builder.then(strip, builder.branch((x + 1880, y), builder.is_valid((x + 1880, y + 220), mod_tab)))
    in_place = builder.then(has_tab, builder.branch((x + 2200, y), same_object(
        builder, (x + 2200, y + 420), parent_of(builder, (x + 1880, y + 420), mod_tab), strip["AsPanelWidget"],
    )))

    create = join(builder, [(has_tab, "else"), (in_place, "else")], create_widget(builder, (x + 2600, y + 700), TAB_CLASS, "TabClass"))
    new_tab = create["ReturnValue"]
    # The tab's index is its slot, which depends on how many other mods' tabs are already there.
    slot = pure(builder, PANEL_CLASS, "GetChildrenCount", (x + 3240, y + 1000), INT, target=strip["AsPanelWidget"])
    last = create

    for column, (property_name, pin_type, value) in enumerate((
        ("DisplayText", TEXT, to_text(builder, (x + 2640, y + 1000), DISPLAY_NAME)),
        ("bEnableLocalisation", BOOL, "false"),
        ("ButtonIndex", INT, slot),
    )):
        literal = value if isinstance(value, str) else None
        write = graph.set_member_variable(TAB_NATIVE_CLASS, property_name, pin_type, (x + 2920 + column * 320, y + 700), default_value=literal)
        builder.link(new_tab, write["self"])

        if literal is None:
            builder.link(value, write[property_name])

        last = builder.then(last, write)

    anchor = builder.then(last, graph.cast(TAB_NATIVE_CLASS, "AsSettingsNavigationButton", (x + 2920, y + 1600)))
    builder.link(tab, anchor["Object"])
    last = anchor

    for column, (property_name, pin_type) in enumerate(TAB_STYLE.items()):
        read = graph.get_member_variable(TAB_NATIVE_CLASS, property_name, pin_type, (x + 3240 + column * 320, y + 1300))
        builder.link(anchor["AsSettingsNavigationButton"], read["self"])
        write = graph.set_member_variable(TAB_NATIVE_CLASS, property_name, pin_type, (x + 3880 + column * 320, y + 1000))
        builder.link(new_tab, write["self"])
        builder.link(read[property_name], write[property_name])
        last = builder.then(last, write)

    added = builder.then(last, invoke(
        builder, PANEL_CLASS, "AddChild", (x + 4840, y + 700), is_pure=False, target=strip["AsPanelWidget"],
        outputs={"ReturnValue": object_type(PANEL_SLOT_CLASS)}, Content=(object_type(WIDGET_CLASS), new_tab),
    ))
    last = builder.then(added, builder.set("ModTab", (x + 5160, y + 700), value=new_tab))
    last = builder.then(last, builder.set("TabStrip", (x + 5480, y + 700), value=strip["AsPanelWidget"]))
    last = builder.then(last, builder.set("TabLine", (x + 5800, y + 700)))
    find_tab_line(builder, last, (x + 6120, y + 700))


def find_tab_line(builder: GraphBuilder, previous: Node, position) -> None:
    """Remember the mod tab's underline, an image beside its label; only the label can be found by class."""
    x, y = position
    found, labels = widgets_of_class(builder, position, "TextClass")
    builder.then(previous, found)
    label = labels["Array Element"]
    is_mod_label = builder.branch((x + 960, y), builder.both(
        (x + 960, y + 220), is_named(builder, (x + 640, y + 220), label, TAB_LABEL_NAME),
        same_object(builder, (x + 640, y + 420), owner_of(builder, (x + 320, y + 420), label), builder.get("ModTab", (x + 320, y + 620))),
    ))
    builder.link(labels["LoopBody"], is_mod_label["execute"])
    parts = builder.then(is_mod_label, children_of(builder, (x + 1280, y), parent_of(builder, (x + 960, y + 620), label)))
    part = parts["Array Element"]
    is_line = builder.then(parts, builder.branch((x + 1920, y), is_named(builder, (x + 1600, y + 220), part, TAB_LINE_NAME)), "LoopBody")
    builder.then(is_line, builder.set("TabLine", (x + 2240, y), value=part))


def follow_tab(builder: GraphBuilder, frame: Node, exec_pin: str, delta: Pin, position) -> Node:
    """Follow native selection of the mod's tab, and return the branch whose "then" opens it.

    The tab closes in the frame its underline collapses and opens a frame after it shows, so a
    mod whose tab was just left has put the game's rows back before this one hides them.
    """
    graph = builder.graph
    x, y = position
    steps = builder.then(frame, graph.sequence(3, position), exec_pin)
    has_tab = builder.both(
        (x + 640, y + 420), builder.is_valid((x + 380, y + 320), builder.get("ModTab", (x + 120, y + 320))),
        builder.is_valid((x + 380, y + 520), builder.get("TabLine", (x + 120, y + 520))),
    )
    selected = builder.both(
        (x + 1280, y + 900), is_rendered(builder, (x + 960, y + 800), builder.get("ModTab", (x + 700, y + 800))),
        pure(builder, WIDGET_CLASS, "IsVisible", (x + 960, y + 1000), BOOL, target=builder.get("TabLine", (x + 700, y + 1000))),
    )
    checked = builder.then(steps, builder.branch((x + 640, y), has_tab), "then_0")
    is_open = builder.then(checked, builder.branch((x + 960, y), builder.get("IsTabOpen", (x + 700, y + 220))))
    still_selected = builder.then(is_open, builder.branch((x + 1280, y), selected))
    lost_tab = builder.then(checked, builder.branch((x + 960, y - 400), builder.get("IsTabOpen", (x + 700, y - 180))), "else")
    released = join(builder, [(still_selected, "else"), (lost_tab, "then")], builder.set("KeyboardHoldSeconds", (x + 1600, y - 400), literal="0.0"))
    builder.then(released, call(builder, CLOSE_TAB, (x + 1920, y - 400)))
    settled = builder.then(is_open, builder.branch((x + 1280, y + 400), builder.both(
        (x + 1280, y + 620), selected, builder.get("WasTabSelected", (x + 1020, y + 620)),
    )), "else")

    remember = builder.then(steps, builder.branch((x + 640, y + 1400), has_tab), "then_1")
    builder.then(remember, builder.set("WasTabSelected", (x + 960, y + 1400), value=selected))
    builder.then(remember, builder.set("WasTabSelected", (x + 960, y + 1700), literal="false"), "else")
    hold_tab(builder, steps, "then_2", delta, (x, y + 2400))
    return settled


def open_tab(builder: GraphBuilder, previous: Node, exec_pin: str, position) -> Node:
    """Show the mod's rows alone on the Game page and return the end of the successful open path."""
    graph = builder.graph
    x, y = position
    has_rows = builder.then(previous, builder.branch((x + 640, y), builder.both(
        (x + 640, y + 420), builder.is_valid((x + 380, y + 220), builder.get("Heading", (x + 120, y + 340))),
        builder.is_valid((x + 380, y + 420), builder.get("RowList", (x + 120, y + 460))),
    )), exec_pin)
    page, switcher = find_page(builder, has_rows, "then", (x + 1240, y))
    shown = builder.then(switcher, invoke(
        builder, SWITCHER_CLASS, "SetActiveWidget", (x + 1880, y), is_pure=False,
        target=switcher["AsWidgetSwitcher"], Widget=(object_type(WIDGET_CLASS), page["AsWidget"]),
    ))
    rows = builder.get("RowList", (x + 2200, y + 600))
    last = shown
    entries = [("Heading", HEADING_GAP), *((row_variable(setting), ROW_GAP) for setting in SETTINGS)]

    for index, (variable, gap) in enumerate(entries):
        column = x + 2200 + index * 1280
        widget = builder.get(variable, (column - 260, y - 1160))
        last = add_to_list(builder, last, (column, y - 1400), rows, widget, gap)

        if index:
            setting = SETTINGS[index - 1]
            # bForce moves the bar even when the value equals the row's default.
            last = builder.then(last, invoke(
                builder, ROW_NATIVE_CLASS, "SetValue", (column + 960, y - 1400), is_pure=False, target=widget,
                InValue=(FLOAT, builder.get(setting["id"], (column + 700, y - 1150))), bForce=(BOOL, "true"),
            ))

    cleared = builder.then(last, graph.array_function("Array_Clear", object_type(WIDGET_CLASS), (x + 2200, y), is_pure=False))
    builder.link(builder.get("HiddenRows", (x + 1940, y + 220)), cleared["TargetArray"])

    first = pure(builder, PANEL_CLASS, "GetChildIndex", (x + 2520, y + 600), INT, target=rows,
                 Content=(object_type(WIDGET_CLASS), builder.get("Heading", (x + 2200, y + 720))))
    final = pure(builder, PANEL_CLASS, "GetChildIndex", (x + 2520, y + 840), INT, target=rows,
                 Content=(object_type(WIDGET_CLASS), builder.get(row_variable(SETTINGS[-1]), (x + 2200, y + 960))))
    children = builder.then(cleared, children_of(builder, (x + 2840, y), rows))
    index = children["Array Index"]
    is_mod_row = builder.both(
        (x + 3480, y + 400),
        builder.math("GreaterEqual_IntInt", (x + 3160, y + 400), index, first, INT, BOOL),
        builder.math("LessEqual_IntInt", (x + 3160, y + 600), index, final, INT, BOOL),
    )
    sorted_row = builder.then(children, builder.branch((x + 3480, y), is_mod_row), "LoopBody")
    builder.then(sorted_row, set_visibility(builder, (x + 3800, y), children["Array Element"], SHOWN))
    visible = builder.then(sorted_row, builder.branch(
        (x + 3800, y + 400), pure(builder, WIDGET_CLASS, "IsVisible", (x + 3800, y + 620), BOOL, target=children["Array Element"]),
    ), "else")
    hidden = builder.then(visible, set_visibility(builder, (x + 4120, y + 400), children["Array Element"], COLLAPSED))
    remembered = builder.then(hidden, graph.array_function(
        "Array_Add", object_type(WIDGET_CLASS), (x + 4440, y + 400), is_pure=False,
        inputs={"NewItem": object_type(WIDGET_CLASS)}, outputs={"ReturnValue": INT},
    ))
    builder.link(builder.get("HiddenRows", (x + 4180, y + 620)), remembered["TargetArray"])
    builder.link(children["Array Element"], remembered["NewItem"])

    scroll = builder.then(children, graph.cast(SCROLL_BOX_CLASS, "AsScrollBox", (x + 3480, y - 600)), "Completed")
    builder.link(builder.get("RowList", (x + 3200, y - 400)), scroll["Object"])
    to_top = builder.then(scroll, invoke(builder, SCROLL_BOX_CLASS, "ScrollToStart", (x + 3800, y - 600), is_pure=False, target=scroll["AsScrollBox"]))
    opened = join(builder, [(to_top, "then"), (scroll, "CastFailed")], builder.set("IsTabOpen", (x + 4120, y - 600), literal="true"))
    focused = focus_enabled(builder, opened, (x + 4440, y - 600))
    last = focused

    for column, variable in enumerate(("HoveredRow", "LastHighlightedRow", "LastPointerRow", "PanelTitle", "PanelDescription")):
        last = builder.then(last, builder.set(variable, (x + 5080 + column * 320, y - 600)))

    return builder.then(last, builder.set("KeyboardHoldSeconds", (x + 6680, y - 600), literal=str(KEYBOARD_HOLD_SECONDS)))


def is_holding(builder: GraphBuilder, position) -> Pin:
    x, y = position
    return builder.math("Greater_DoubleDouble", position, builder.get("KeyboardHoldSeconds", (x - 280, y)), "0.0", DOUBLE, BOOL)


def focus_enabled(builder: GraphBuilder, opened: Node, position) -> Node:
    """Put Slate focus on the first row."""
    x, y = position
    widget = builder.get(row_variable(SETTINGS[0]), (x - 280, y + 240))
    user_focus = builder.then(opened, invoke(
        builder, WIDGET_CLASS, "SetUserFocus", position, is_pure=False,
        target=widget,
        PlayerController=(object_type(PLAYER_CONTROLLER_CLASS), player_controller(builder, (x - 280, y + 440))),
    ))
    return builder.then(user_focus, invoke(
        builder, WIDGET_CLASS, "SetKeyboardFocus", (x + 320, y), is_pure=False, target=widget,
    ))


def hold_tab(builder: GraphBuilder, steps: Node, exec_pin: str, delta: Pin, position) -> None:
    """Just after the tab opens, undo native code putting back another page and focus.

    Native code asks the switcher for the mod tab's own page index, which does not exist, so
    the switcher clamps to Accessibility. A real leave closes the tab first, so any other page
    shown while it is open is native code's.
    """
    x, y = position
    holding = builder.then(steps, builder.branch(position, is_holding(builder, (x, y + 220))), exec_pin)
    remaining = builder.math("Subtract_DoubleDouble", (x + 320, y + 220), builder.get("KeyboardHoldSeconds", (x + 60, y + 220)), delta)
    counted = builder.then(holding, builder.set("KeyboardHoldSeconds", (x + 320, y), value=remaining))
    page, switcher = find_page(builder, counted, "then", (x + 960, y))
    x += 960
    active = pure(builder, SWITCHER_CLASS, "GetActiveWidget", (x + 640, y + 420), object_type(WIDGET_CLASS), target=switcher["AsWidgetSwitcher"])
    bounced = builder.both(
        (x + 960, y + 420), builder.get("IsTabOpen", (x + 640, y + 220)),
        builder.negate((x + 640, y + 620), same_object(builder, (x + 360, y + 620), active, page["AsWidget"])),
    )
    restore = builder.then(switcher, builder.branch((x + 1280, y), bounced))
    shown = builder.then(restore, invoke(
        builder, SWITCHER_CLASS, "SetActiveWidget", (x + 1600, y), is_pure=False,
        target=switcher["AsWidgetSwitcher"], Widget=(object_type(WIDGET_CLASS), page["AsWidget"]),
    ))

    # Native code can put focus back on the row focused before the tab last closed, so during
    # the hold any focus but Enabled's is native code's. Only the pointer on a row is the player's.
    hovers = [
        pure(builder, WIDGET_CLASS, "IsHovered", (x + 1300, y + 1000 + index * 520), BOOL,
             target=builder.get(row_variable(setting), (x + 1020, y + 1000 + index * 520)))
        for index, setting in enumerate(SETTINGS)
    ]
    on_mod_row = row_has_focus(builder, (x + 1300, y + 600), builder.get(row_variable(SETTINGS[0]), (x + 1020, y + 600)))

    for index, hovered in enumerate(hovers):
        on_mod_row = builder.either((x + 2240, y + 1000 + index * 520), on_mod_row, hovered)

    lost_focus = builder.both(
        (x + 2240, y + 800), builder.get("IsTabOpen", (x + 1980, y + 800)), builder.negate((x + 2240, y + 1000), on_mod_row),
    )
    refocus = join(builder, [(shown, "then"), (restore, "else")],
                   builder.branch((x + 2560, y), lost_focus))
    focus_enabled(builder, refocus, (x + 2880, y))


def close_mod_tab(builder: GraphBuilder, position) -> None:
    """Restore the game's rows and detach the mod's so the game cannot show them again."""
    graph = builder.graph
    x, y = position
    event = graph.custom_event(CLOSE_TAB, {}, position)
    steps = builder.then(event, graph.sequence(2, (x + 320, y)))
    was_open = builder.then(steps, builder.branch((x + 640, y - 420), builder.get("IsTabOpen", (x + 360, y - 220))), "then_0")
    builder.then(was_open, call(builder, RESTORE_DESCRIPTION, (x + 960, y - 420)))
    closed = builder.then(steps, builder.set("IsTabOpen", (x + 640, y), literal="false"), "then_1")
    hidden = builder.then(closed, graph.for_each(object_type(WIDGET_CLASS), (x + 640, y)))
    builder.link(builder.get("HiddenRows", (x + 380, y + 220)), hidden["Array"])
    builder.then(hidden, set_visibility(builder, (x + 960, y), hidden["Array Element"], SHOWN), "LoopBody")
    cleared = builder.then(hidden, graph.array_function("Array_Clear", object_type(WIDGET_CLASS), (x + 960, y + 400), is_pure=False), "Completed")
    builder.link(builder.get("HiddenRows", (x + 700, y + 620)), cleared["TargetArray"])

    heading = builder.get("Heading", (x + 1000, y + 820))
    has_rows = builder.then(cleared, builder.branch((x + 1280, y + 400), builder.is_valid((x + 1280, y + 620), heading)))
    last = has_rows

    for index, variable in enumerate(("Heading", *(row_variable(setting) for setting in SETTINGS))):
        column = x + 1600 + index * 320
        widget = heading if variable == "Heading" else builder.get(variable, (column - 260, y + 620))
        last = builder.then(last, invoke(
            builder, WIDGET_CLASS, "RemoveFromParent", (column, y + 400), is_pure=False, target=widget,
        ))
