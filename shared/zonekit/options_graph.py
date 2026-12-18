"""Generate an options widget's Event Graph from its mod-specific settings and widget names.

The widget is never seen. It sits in the viewport because a widget keeps ticking while the game
is paused and the mod's subsystem does not, and Options is only ever open while paused.

A few times a second while a menu may be open, it looks for the game's Options screen, makes a
heading and one slider row per setting for it, and adds the mod's own tab (see options_tab).
The rows are only in the page while that tab is open. Every frame they are on screen it copies
their values into its own variables, writes each row's value text, and fills the description
panel for the row the game draws as selected. It saves the values to the mod's slot file when
they change. The subsystem reads those variables.
"""

from typing import NamedTuple

from t3d import (
    BOOL,
    DOUBLE,
    FLOAT,
    INT,
    MATH_CLASS,
    STRING,
    Graph,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    enum_type,
    object_type,
    struct_type,
)

from blueprint_spec import (
    ANCHOR_ROW_NAME,
    CHOICE,
    DECIMAL,
    DISABLED_TEXT,
    DISPLAY_NAME,
    ENABLED_TEXT,
    GAMEPLAY_CLASS,
    HEADING_CLASS,
    HORIZONTAL_ALIGNMENT_ENUM,
    IMAGE_CLASS,
    OBJECT_CLASS,
    OPTIONS_CLASS,
    OPTIONS_REVISION,
    OVERLAY_SLOT_CLASS,
    PANEL_CLASS,
    PANEL_DESCRIPTION_NAME,
    PANEL_SLOT_CLASS,
    PANEL_TITLE_NAME,
    ROW_CLASS,
    ROW_HIGHLIGHT_TEXTURE,
    ROW_LABEL_NAME,
    ROW_NATIVE_CLASS,
    ROW_VALUE_NAME,
    SAVE_CLASS,
    SAVE_GAME_CLASS,
    SAVE_PIN,
    SAVE_SLOT,
    SCAN_INTERVAL_SECONDS,
    SETTINGS,
    SLATE_BRUSH_STRUCT,
    STRING_CLASS,
    TEXT_LIBRARY_CLASS,
    TEXT_NATIVE_CLASS,
    TEXT_SETTINGS_STRUCT,
    TOGGLE,
    UMG_LIBRARY_CLASS,
    USER_WIDGET_CLASS,
    VERTICAL_ALIGNMENT_ENUM,
    WIDGET_CLASS,
    background_variable,
    label_variable,
    row_variable,
    value_text_variable,
)
from options_tab import (
    CLOSE_TAB,
    RESTORE_DESCRIPTION,
    TAB_VARIABLES,
    attach_tab,
    call,
    close_mod_tab,
    find_page,
    follow_tab,
    menu_is_open,
    open_tab,
)
from widget_graph import (
    TEXT,
    create_widget,
    invoke,
    is_named,
    is_rendered,
    join,
    nearly_equal,
    owner_of,
    parent_of,
    pure,
    same_object,
    set_text,
    to_text,
    widgets_of_class,
)

GEOMETRY = struct_type("/Script/SlateCore.Geometry")
IMAGE_PIN = "AsImage"
SLATE_BRUSH = struct_type(SLATE_BRUSH_STRUCT)
TEXT_PIN = "AsTextWidget"
TEXT_SETTINGS = struct_type(TEXT_SETTINGS_STRUCT)
VALUE_TOLERANCE = "0.00001"


class PanelField(NamedTuple):
    """One text of the description panel beside the rows, as the variables that track it.

    widget caches the game's text widget, found by widget_name. text is what the mod shows
    there, and game_text what the game showed before, to hand back on leaving.
    """

    widget: str
    widget_name: str
    text: str
    game_text: str


PANEL_FIELDS = (
    PanelField("PanelTitle", PANEL_TITLE_NAME, "HoveredTitle", "PreviousPanelTitle"),
    PanelField("PanelDescription", PANEL_DESCRIPTION_NAME, "HoveredDescription", "PreviousPanelDescription"),
)
# What the panel writer needs from this widget to write the panel itself.
WRITER_VARIABLES = (*(field.widget for field in PANEL_FIELDS), *(field.text for field in PANEL_FIELDS))


def variable_type(name: str) -> PinType:
    types = {
        "ScanElapsed": DOUBLE,
        "IsDirty": BOOL,
        # Keep the last selection until the game selects another row or the pointer enters one.
        "HoveredRow": object_type(ROW_CLASS),
        "LastHighlightedRow": object_type(ROW_CLASS),
        "LastPointerRow": object_type(ROW_CLASS),
        "HoveredTitle": STRING,
        "HoveredDescription": STRING,
        "PanelTitle": object_type(TEXT_NATIVE_CLASS),
        "PanelDescription": object_type(TEXT_NATIVE_CLASS),
        "PreviousPanelTitle": TEXT,
        "PreviousPanelDescription": TEXT,
        # A new toggle row's label and value text, held while one's style is copied to the other.
        "StyleSource": object_type(TEXT_NATIVE_CLASS),
        "StyleTarget": object_type(TEXT_NATIVE_CLASS),
        "RowClass": class_type(ROW_CLASS),
        "HeadingClass": class_type(HEADING_CLASS),
        # Typed as their base classes so the nodes they feed keep base-class outputs to cast from.
        "AnchorRowClass": class_type(USER_WIDGET_CLASS),
        "TextClass": class_type(USER_WIDGET_CLASS),
        "SaveClass": class_type(SAVE_GAME_CLASS),
        # A second instance inside the menu, which writes the description panel last (see hand_to_writer).
        "IsPanelWriter": BOOL,
        "IsDescribing": BOOL,
        "PanelWriter": object_type(OPTIONS_CLASS),
        "PanelWriterClass": class_type(OPTIONS_CLASS),
        **TAB_VARIABLES,
    }

    for setting in SETTINGS:
        types[setting["id"]] = DOUBLE
        types[row_variable(setting)] = object_type(ROW_CLASS)
        types[value_text_variable(setting)] = object_type(TEXT_NATIVE_CLASS)
        types[background_variable(setting)] = object_type(IMAGE_CLASS)

        if setting["format"] == TOGGLE:
            types[label_variable(setting)] = object_type(TEXT_NATIVE_CLASS)

    return types[name]


def copy_text_style(builder: GraphBuilder, position, source: Pin, target: Pin) -> Node:
    """Give one text widget another's text settings: its size, colour and case."""
    graph = builder.graph
    x, y = position
    style = graph.get_member_variable(TEXT_NATIVE_CLASS, "TextSettings", TEXT_SETTINGS, (x - 280, y + 200))
    builder.link(source, style["self"])
    write = graph.set_member_variable(TEXT_NATIVE_CLASS, "TextSettings", TEXT_SETTINGS, position)
    builder.link(target, write["self"])
    builder.link(style["TextSettings"], write["TextSettings"])
    return write


def style_toggle_text(builder: GraphBuilder, previous: Node, position, row: Pin) -> Node:
    """Make a new toggle row's value text read like the game's toggles, before the row is built.

    The slider row styles its value text for numbers: larger, and forced to upper case, so
    "Enabled" would read "ENABLED". The row's own label has the style the game's toggle rows use
    for their value, so the label's text settings are copied onto the value text. Returns the
    node to continue from.
    """
    graph = builder.graph
    x, y = position
    cleared = builder.then(previous, builder.set("StyleSource", position))
    cleared = builder.then(cleared, builder.set("StyleTarget", (x + 280, y)))
    found, texts = widgets_of_class(builder, (x + 880, y), "TextClass")
    builder.then(cleared, found)
    element = texts["Array Element"]
    text = graph.cast(TEXT_NATIVE_CLASS, TEXT_PIN, (x + 1520, y))
    builder.link(texts["LoopBody"], text["execute"])
    builder.link(element, text["Object"])
    in_row = builder.then(text, builder.branch((x + 2120, y), same_object(builder, (x + 1800, y + 420), owner_of(builder, (x + 1240, y + 420), element), row)))
    is_label = builder.then(in_row, builder.branch((x + 2720, y), is_named(builder, (x + 2400, y + 220), element, ROW_LABEL_NAME)))
    builder.then(is_label, builder.set("StyleSource", (x + 3040, y), value=text[TEXT_PIN]))
    is_value = builder.then(is_label, builder.branch(
        (x + 2720, y + 500), is_named(builder, (x + 2400, y + 720), element, ROW_VALUE_NAME),
    ), "else")
    builder.then(is_value, builder.set("StyleTarget", (x + 3040, y + 500), value=text[TEXT_PIN]))

    source, target = builder.get("StyleSource", (x + 1500, y + 1100)), builder.get("StyleTarget", (x + 1500, y + 1220))
    found_both = builder.branch((x + 2120, y + 1000), builder.both(
        (x + 2100, y + 1240), builder.is_valid((x + 1800, y + 1100), source), builder.is_valid((x + 1800, y + 1300), target),
    ))
    builder.link(texts["Completed"], found_both["execute"])
    copied = builder.then(found_both, copy_text_style(builder, (x + 2720, y + 1000), source, target))
    return join(builder, [(copied, "then"), (found_both, "else")], graph.sequence(1, (x + 3040, y + 1000)))


def create_row(builder: GraphBuilder, previous: Node, position, setting: dict) -> Node:
    """Prepare a native slider and set its range before it builds its Slate widget."""
    graph = builder.graph
    x, y = position
    row = builder.then(previous, create_widget(builder, position, ROW_CLASS, "RowClass"))
    last = row

    for property_index, (property_name, key) in enumerate((("MinValue", "min"), ("MaxValue", "max"), ("Step", "step"))):
        write = graph.set_member_variable(
            ROW_NATIVE_CLASS, property_name, FLOAT, (x + 320 + property_index * 280, y), default_value=str(setting[key]),
        )
        builder.link(row["ReturnValue"], write["self"])
        last = builder.then(last, write)

    exec_pin = "then"

    if setting["format"] == TOGGLE:
        last, exec_pin = style_toggle_text(builder, last, (x + 320, y - 1900), row["ReturnValue"]), "then_0"

    return builder.then(last, builder.set(row_variable(setting), (x + 1160, y), value=row["ReturnValue"]), exec_pin)


def adopt_row_parts(builder: GraphBuilder, previous: Node, position) -> None:
    """Restore the labels and cache each row's value text and background image after each attachment.

    Rows can reset to their template label when they are put back into the list. None of
    NameText, ValueText and Background is exposed, so find the two texts by name and row owner,
    and the background from the label: it is the first child of the overlay around the label's box.
    """
    graph = builder.graph
    x, y = position
    found, texts = widgets_of_class(builder, position, "TextClass")
    builder.then(previous, found)
    element = texts["Array Element"]
    text = graph.cast(TEXT_NATIVE_CLASS, TEXT_PIN, (x + 640, y))
    builder.link(texts["LoopBody"], text["execute"])
    builder.link(element, text["Object"])
    owner = owner_of(builder, (x + 640, y + 420), element)

    is_label = builder.then(text, builder.branch((x + 1240, y), is_named(builder, (x + 920, y + 220), element, ROW_LABEL_NAME)))
    is_value = builder.then(is_label, builder.branch(
        (x + 1240, y + 1400), is_named(builder, (x + 920, y + 1620), element, ROW_VALUE_NAME),
    ), "else")
    label_check, label_pin, value_check, value_pin = is_label, "then", is_value, "then"
    label_overlay = parent_of(builder, (x + 2200, y - 400), parent_of(builder, (x + 1920, y - 400), text[TEXT_PIN]))
    background = pure(
        builder, PANEL_CLASS, "GetChildAt", (x + 2480, y - 400), object_type(WIDGET_CLASS),
        target=label_overlay, Index=(INT, "0"),
    )

    for setting_index, setting in enumerate(SETTINGS):
        row_y = y + setting_index * 320
        row = builder.get(row_variable(setting), (x + 1300, row_y + 260))
        check = builder.then(label_check, builder.branch((x + 1880, row_y), same_object(builder, (x + 1560, row_y + 200), owner, row)), label_pin)
        labelled = builder.then(check, set_text(builder, (x + 2200, row_y), text[TEXT_PIN], setting["label"]))
        label_check, label_pin = check, "else"

        if setting["format"] == TOGGLE:
            labelled = builder.then(labelled, builder.set(label_variable(setting), (x + 2520, row_y), value=text[TEXT_PIN]))

        image = builder.then(labelled, graph.cast(IMAGE_CLASS, IMAGE_PIN, (x + 2840, row_y)))
        builder.link(background, image["Object"])
        builder.then(image, builder.set(background_variable(setting), (x + 3160, row_y), value=image[IMAGE_PIN]))

        check = builder.then(value_check, builder.branch(
            (x + 1880, row_y + 1400), same_object(builder, (x + 1560, row_y + 1600), owner, row),
        ), value_pin)
        builder.then(check, builder.set(value_text_variable(setting), (x + 2200, row_y + 1400), value=text[TEXT_PIN]))
        value_check, value_pin = check, "else"

    # Apply the style to the live widget as well; reattachment can reapply its native style.
    toggles = [setting for setting in SETTINGS if setting["format"] == TOGGLE]
    copy_styles = builder.then(texts, graph.sequence(len(toggles), (x + 640, y + 2800)), "Completed")

    for toggle_index, setting in enumerate(toggles):
        copy_y = y + 3000 + toggle_index * 600
        label = builder.get(label_variable(setting), (x + 640, copy_y + 200))
        shown = builder.get(value_text_variable(setting), (x + 640, copy_y + 320))
        found_both = builder.then(copy_styles, builder.branch((x + 1240, copy_y), builder.both(
            (x + 1220, copy_y + 240), builder.is_valid((x + 920, copy_y + 200), label), builder.is_valid((x + 920, copy_y + 400), shown),
        )), f"then_{toggle_index}")
        builder.then(found_both, copy_text_style(builder, (x + 1880, copy_y), label, shown))


def prepare_rows(builder: GraphBuilder, steps: Node, exec_pin: str, position) -> None:
    """Prepare a set of mod rows for the current Options screen.

    Compare against the remembered list, not the mod rows' parent: they are detached while the
    Panini tab is closed.
    """
    graph = builder.graph
    x, y = position
    found, native_rows = widgets_of_class(builder, position, "AnchorRowClass")
    builder.then(steps, found, exec_pin)
    native_row = native_rows["Array Element"]
    is_anchor = builder.both(
        (x + 1240, y + 220), is_named(builder, (x + 640, y + 220), native_row, ANCHOR_ROW_NAME),
        is_rendered(builder, (x + 640, y + 420), native_row),
    )
    anchored = builder.branch((x + 1240, y), is_anchor)
    builder.link(native_rows["LoopBody"], anchored["execute"])
    container = builder.then(anchored, graph.cast(PANEL_CLASS, "AsPanelWidget", (x + 1560, y)))
    builder.link(parent_of(builder, (x + 1240, y + 420), native_row), container["Object"])

    cached_list = builder.get("RowList", (x + 1560, y + 300))
    has_list = builder.then(container, builder.branch((x + 1880, y), builder.is_valid((x + 1880, y + 220), cached_list)))
    current = builder.then(has_list, builder.branch((x + 2200, y), same_object(
        builder, (x + 2200, y + 420), cached_list, container["AsPanelWidget"],
    )))
    closed = builder.then(current, call(builder, CLOSE_TAB, (x + 2520, y)), "else")

    heading = join(builder, [(has_list, "else"), (closed, "then")], create_widget(
        builder, (x + 2600, y + 700), HEADING_CLASS, "HeadingClass",
    ))
    titled = builder.then(heading, set_text(builder, (x + 2920, y + 700), heading["ReturnValue"], DISPLAY_NAME))
    last = builder.then(titled, builder.set("Heading", (x + 3240, y + 700), value=heading["ReturnValue"]))

    for setting_index, setting in enumerate(SETTINGS):
        last = create_row(builder, last, (x + 2600, y + 1300 + setting_index * 600), setting)

    builder.then(last, builder.set("RowList", (x + 4200, y + 1300 + len(SETTINGS) * 600), value=container["AsPanelWidget"]))


def value_text(builder: GraphBuilder, position, setting: dict) -> Pin:
    """What a row shows for its value; the game's slider row can only draw a whole number."""
    x, y = position
    value = builder.get(setting["id"], position)

    if setting["format"] == TOGGLE:
        return pure(
            builder, MATH_CLASS, "SelectString", (x + 560, y), STRING,
            A=(STRING, ENABLED_TEXT), B=(STRING, DISABLED_TEXT), bPickA=(BOOL, builder.at_least((x + 280, y), value, "0.5")),
        )

    if setting["format"] == DECIMAL:
        return pure(builder, STRING_CLASS, "Conv_DoubleToString", (x + 280, y), STRING, InDouble=(DOUBLE, value))

    if setting["format"] == CHOICE:
        selected = setting["choices"][-1]

        for option_index in range(len(setting["choices"]) - 2, -1, -1):
            threshold = option_index + 0.5
            below_threshold = builder.negate(
                (x + 280 + option_index * 560, y + 200),
                builder.at_least((x + 280 + option_index * 560, y + 400), value, str(threshold)),
            )
            selected = pure(
                builder, MATH_CLASS, "SelectString", (x + 560 + option_index * 560, y), STRING,
                A=(STRING, setting["choices"][option_index]), B=(STRING, selected), bPickA=(BOOL, below_threshold),
            )

        return selected

    # FTrunc drops the fraction, so half is added first; every whole-number setting is zero or more.
    nearest = pure(builder, MATH_CLASS, "FTrunc", (x + 560, y), INT, A=(DOUBLE, builder.math("Add_DoubleDouble", (x + 280, y), value, "0.5")))
    return pure(builder, STRING_CLASS, "Conv_IntToString", (x + 840, y), STRING, inInt=(INT, nearest))


def sync_row(builder: GraphBuilder, steps: Node, exec_pin: str, position, setting: dict) -> None:
    """Keep one row, its variable and its value text in step.

    A drag leaves the row between steps, so the stepped value is what gets stored, pushed back
    to the row's bar, and shown.
    """
    graph = builder.graph
    x, y = position
    row = builder.get(row_variable(setting), (x, y + 240))
    raw = graph.get_member_variable(ROW_NATIVE_CLASS, "Value", FLOAT, (x + 280, y + 240))
    builder.link(row, raw["self"])
    stepped = pure(
        builder, MATH_CLASS, "GridSnap_Float", (x + 560, y + 240), DOUBLE,
        Location=(DOUBLE, raw["Value"]), GridSize=(DOUBLE, str(setting["step"])),
    )
    parts = builder.then(steps, graph.sequence(3, position), exec_pin)

    unchanged = builder.then(parts, builder.branch((x + 880, y), nearly_equal(
        builder, (x + 880, y + 240), stepped, builder.get(setting["id"], (x + 620, y + 400)), VALUE_TOLERANCE,
    )), "then_0")
    stored = builder.then(unchanged, builder.set(setting["id"], (x + 1200, y), value=stepped), "else")
    builder.then(stored, builder.set("IsDirty", (x + 1520, y), literal="true"))

    on_step = builder.then(parts, builder.branch(
        (x + 880, y + 560), nearly_equal(builder, (x + 880, y + 780), raw["Value"], stepped, VALUE_TOLERANCE),
    ), "then_1")
    builder.then(on_step, invoke(
        builder, ROW_NATIVE_CLASS, "SetValue", (x + 1200, y + 560), is_pure=False, target=row,
        InValue=(FLOAT, stepped), bForce=(BOOL, "true"),
    ), "else")

    shown = builder.get(value_text_variable(setting), (x + 620, y + 1260))
    has_text = builder.then(parts, builder.branch((x + 880, y + 1080), builder.is_valid((x + 880, y + 1300), shown)), "then_2")
    builder.then(has_text, set_text(builder, (x + 1760, y + 1080), shown, value_text(builder, (x + 620, y + 1460), setting)))


def background_texture(builder: GraphBuilder, position, setting: dict) -> Pin:
    """The texture a row's background image shows now."""
    x, y = position
    brush = builder.graph.get_member_variable(IMAGE_CLASS, "Brush", SLATE_BRUSH, position)
    builder.link(builder.get(background_variable(setting), (x - 280, y)), brush["self"])
    return pure(
        builder, UMG_LIBRARY_CLASS, "GetBrushResource", (x + 280, y), object_type(OBJECT_CLASS),
        Brush=(SLATE_BRUSH, brush["Brush"]),
    )


def is_highlighted(builder: GraphBuilder, position, setting: dict) -> Pin:
    """Whether the row's background shows the texture the game gives its selected row.

    The row class has an unhovered and a hovered background texture, and the game moves its
    selection for the pointer and the arrow keys alike. Slate focus on the rows does not follow
    the arrow keys in game, so the description follows the texture instead.
    """
    x, y = position
    return is_named(builder, (x + 560, y), background_texture(builder, position, setting), ROW_HIGHLIGHT_TEXTURE)


def is_pointed_at(builder: GraphBuilder, position, setting: dict) -> Pin:
    x, y = position
    row = builder.get(row_variable(setting), (x + 560, y))
    return pure(builder, WIDGET_CLASS, "IsHovered", (x + 840, y), BOOL, target=row)


# What can change the described row: the variable holding the row each last reported, and its test.
# They are sampled in this order every frame, so the game's own highlight wins a tie.
SELECTION_SIGNALS = (("LastPointerRow", is_pointed_at), ("LastHighlightedRow", is_highlighted))


def describe_selected_row(builder: GraphBuilder, steps: Node, exec_pin: str, position) -> None:
    """Describe the row the game draws as selected, or the row the pointer last entered.

    A signal changes the description only when the row it reports changes, so a pointer resting
    on one row does not mask the arrow keys moving the game's selection to another. Cache the
    panel widgets, not the last write: the game can change their text even when the mod's
    selection has not changed.
    """
    graph = builder.graph
    x, y = position
    row_pitch = 560
    selection = builder.then(steps, graph.sequence(len(SELECTION_SIGNALS) + 1, (x - 340, y)), exec_pin)

    def select_row(row: Pin, setting: dict, selection_position) -> tuple[Node, Node]:
        column, row_y = selection_position
        selected = builder.set("HoveredRow", selection_position, value=row)
        titled = builder.then(selected, builder.set("HoveredTitle", (column + 320, row_y), literal=setting["label"]))
        described = builder.then(titled, builder.set("HoveredDescription", (column + 640, row_y), literal=setting["description"]))
        return selected, described

    for signal_index, (reported_row, is_reported) in enumerate(SELECTION_SIGNALS):
        signal_y = y + signal_index * len(SETTINGS) * row_pitch
        check, check_pin = selection, f"then_{signal_index}"

        for setting_index, setting in enumerate(SETTINGS):
            row_y = signal_y + setting_index * row_pitch
            row = builder.get(row_variable(setting), (x + 1160, row_y + 420))
            check = builder.then(check, builder.branch(
                (x + 1480, row_y), is_reported(builder, (x, row_y + 200), setting),
            ), check_pin)
            is_new = builder.then(check, builder.branch((x + 1800, row_y), builder.negate(
                (x + 1800, row_y + 220),
                same_object(builder, (x + 1480, row_y + 420), row, builder.get(reported_row, (x + 1160, row_y + 540))),
            )))
            remembered = builder.then(is_new, builder.set(reported_row, (x + 2120, row_y), value=row))
            selected, _ = select_row(row, setting, (x + 2440, row_y))
            builder.then(remembered, selected)
            check_pin = "else"

        # No row reports this signal now, so the next row to report it counts as new.
        builder.then(check, builder.set(reported_row, (x + 2120, signal_y + len(SETTINGS) * row_pitch - 300)), "else")

    panel_y = y + len(SELECTION_SIGNALS) * len(SETTINGS) * row_pitch + 320
    has_selection = builder.then(selection, builder.branch((x + 920, panel_y - 320), builder.is_valid(
        (x + 600, panel_y - 240), builder.get("HoveredRow", (x + 280, panel_y - 240)),
    )), f"then_{len(SELECTION_SIGNALS)}")
    first_row = builder.get(row_variable(SETTINGS[0]), (x + 960, panel_y - 80))
    fallback, noted = select_row(first_row, SETTINGS[0], (x + 1240, panel_y - 320))
    builder.then(has_selection, fallback, "else")

    parts = join(builder, [(has_selection, "then"), (noted, "then")], graph.sequence(4, (x + 2200, panel_y)))
    title = builder.get("PanelTitle", (x, panel_y + 220))
    body = builder.get("PanelDescription", (x, panel_y + 420))
    cached = builder.then(parts, builder.branch((x + 960, panel_y + 440), builder.both(
        (x + 640, panel_y + 440), builder.is_valid((x + 280, panel_y + 220), title),
        builder.is_valid((x + 280, panel_y + 420), body),
    )), "then_0")

    found, texts = widgets_of_class(builder, (x + 1560, panel_y + 740), "TextClass")
    builder.then(cached, found, "else")
    element = texts["Array Element"]
    shown = builder.branch((x + 2200, panel_y + 740), is_rendered(builder, (x + 2200, panel_y + 960), element))
    builder.link(texts["LoopBody"], shown["execute"])
    text = builder.then(shown, graph.cast(TEXT_NATIVE_CLASS, TEXT_PIN, (x + 2520, panel_y + 740)))
    builder.link(element, text["Object"])
    checked, exec_pin = text, "then"

    for index, field in enumerate(PANEL_FIELDS):
        row_y = panel_y + 740 + index * 500
        checked = builder.then(checked, builder.branch(
            (x + 3120, row_y), is_named(builder, (x + 2800, row_y + 220), element, field.widget_name),
        ), exec_pin)
        uncached = builder.then(checked, builder.branch((x + 3440, row_y), builder.is_valid(
            (x + 3440, row_y + 220), builder.get(field.widget, (x + 3160, row_y + 220)),
        )))
        cached_widget = builder.then(uncached, builder.set(field.widget, (x + 3760, row_y), value=text[TEXT_PIN]), "else")
        builder.then(cached_widget, builder.set(field.game_text, (x + 4080, row_y), value=pure(
            builder, TEXT_NATIVE_CLASS, "GetText", (x + 3760, row_y + 220), TEXT, target=text[TEXT_PIN],
        )))
        exec_pin = "else"

    for index, (field, widget) in enumerate(zip(PANEL_FIELDS, (title, body), strict=True), start=1):
        text_y = panel_y - index * 480
        valid = builder.then(parts, builder.branch(
            (x + 2520, text_y), builder.is_valid((x + 2520, text_y + 220), widget),
        ), f"then_{index}")
        builder.then(valid, set_text(builder, (x + 3120, text_y), widget, builder.get(field.text, (x + 2540, text_y + 360))))

    hand_to_writer(builder, parts, "then_3", (x + 4600, panel_y))


def hand_to_writer(builder: GraphBuilder, previous: Node, exec_pin: str, position) -> None:
    """Pass the description to the panel writer, a second instance of this widget inside the menu.

    Slate ticks each widget as it paints it. This widget is in the viewport below the menu, so it
    ticks before the game's rows, which can write the panel again later in the same frame. The
    writer is the last child of the overlay that holds the Options pages, so it ticks after the
    rows and before the panel paints, and its write is the one that shows.
    """
    graph = builder.graph
    x, y = position
    _, switcher = find_page(builder, previous, exec_pin, position)
    overlay = parent_of(builder, (x + 640, y + 240), switcher["AsWidgetSwitcher"])
    has_overlay = builder.then(switcher, builder.branch((x + 960, y), builder.is_valid((x + 960, y + 220), overlay)))
    writer = builder.get("PanelWriter", (x + 1000, y + 460))
    exists = builder.then(has_overlay, builder.branch((x + 1280, y), builder.is_valid((x + 1280, y + 220), writer)))
    attached = builder.then(exists, builder.branch((x + 1600, y), same_object(
        builder, (x + 1600, y + 220), parent_of(builder, (x + 1320, y + 340), writer), overlay,
    )))

    created = builder.then(exists, create_widget(builder, (x + 1600, y + 700), OPTIONS_CLASS, "PanelWriterClass"), "else")
    kept = builder.then(created, builder.set("PanelWriter", (x + 1920, y + 700), value=created["ReturnValue"]))
    marked = builder.then(kept, graph.set_member_variable(
        OPTIONS_CLASS, "IsPanelWriter", BOOL, (x + 2240, y + 700), default_value="true",
    ))
    builder.link(kept["Output_Get"], marked["self"])

    # AddChild takes the writer out of an older Options screen's overlay first.
    added = join(builder, [(attached, "else"), (marked, "then")], invoke(
        builder, PANEL_CLASS, "AddChild", (x + 2560, y), is_pure=False, target=overlay,
        outputs={"ReturnValue": object_type(PANEL_SLOT_CLASS)},
        Content=(object_type(WIDGET_CLASS), builder.get("PanelWriter", (x + 2300, y + 240))),
    ))
    slot = builder.then(added, graph.cast(OVERLAY_SLOT_CLASS, "AsOverlaySlot", (x + 2880, y)))
    builder.link(added["ReturnValue"], slot["Object"])
    # The writer draws nothing; filling the overlay keeps Slate from culling it, and its tick with it.
    wide = builder.then(slot, invoke(
        builder, OVERLAY_SLOT_CLASS, "SetHorizontalAlignment", (x + 3200, y), is_pure=False,
        target=slot["AsOverlaySlot"], InHorizontalAlignment=(enum_type(HORIZONTAL_ALIGNMENT_ENUM), "HAlign_Fill"),
    ))
    tall = builder.then(wide, invoke(
        builder, OVERLAY_SLOT_CLASS, "SetVerticalAlignment", (x + 3520, y), is_pure=False,
        target=slot["AsOverlaySlot"], InVerticalAlignment=(enum_type(VERTICAL_ALIGNMENT_ENUM), "VAlign_Fill"),
    ))

    exits = [(attached, "then"), (tall, "then")]

    for index, (variable, literal) in enumerate((*((name, None) for name in WRITER_VARIABLES), ("IsDescribing", "true"))):
        column = x + 3840 + index * 320
        write = graph.set_member_variable(
            OPTIONS_CLASS, variable, variable_type(variable), (column, y), default_value=literal,
        )
        builder.link(builder.get("PanelWriter", (column - 240, y + 240)), write["self"])

        if literal is None:
            builder.link(builder.get(variable, (column - 240, y + 400)), write[variable])

        join(builder, exits, write)
        exits = [(write, "then")]


def write_panel(builder: GraphBuilder, previous: Node, exec_pin: str, position) -> None:
    """The panel writer's whole tick: write the panel once for each frame the main widget described it.

    Slate measured the panel before this tick, so the title's outline would keep the old title's
    size for a frame. Measuring the panel again after the write sizes it for the new title.
    """
    x, y = position
    describing = builder.then(previous, builder.branch(position, builder.get("IsDescribing", (x - 260, y + 200))), exec_pin)
    cleared = builder.then(describing, builder.set("IsDescribing", (x + 320, y), literal="false"))
    steps = builder.then(cleared, builder.graph.sequence(len(PANEL_FIELDS) + 1, (x + 640, y)))

    for index, field in enumerate(PANEL_FIELDS):
        row_y = y + index * 480
        widget = builder.get(field.widget, (x + 700, row_y + 220))
        valid = builder.then(steps, builder.branch(
            (x + 960, row_y), builder.is_valid((x + 960, row_y + 220), widget),
        ), f"then_{index}")
        builder.then(valid, set_text(builder, (x + 1560, row_y), widget, builder.get(field.text, (x + 980, row_y + 360))))

    measure_y = y + len(PANEL_FIELDS) * 480
    panel = parent_of(builder, (x + 700, measure_y + 220), builder.get("PanelTitle", (x + 420, measure_y + 220)))
    has_panel = builder.then(steps, builder.branch(
        (x + 960, measure_y), builder.is_valid((x + 960, measure_y + 220), panel),
    ), f"then_{len(PANEL_FIELDS)}")
    builder.then(has_panel, invoke(builder, WIDGET_CLASS, "ForceLayoutPrepass", (x + 1560, measure_y), is_pure=False, target=panel))


def restore_description(builder: GraphBuilder, position) -> None:
    """Hand back the shared panel without replacing text the game has already updated."""
    x, y = position
    event = builder.graph.custom_event(RESTORE_DESCRIPTION, {}, position)
    steps = builder.then(event, builder.graph.sequence(len(PANEL_FIELDS), (x + 320, y)))

    for index, field in enumerate(PANEL_FIELDS):
        row_y = y + index * 760
        widget = builder.get(field.widget, (x + 380, row_y + 200))
        valid = builder.then(steps, builder.branch(
            (x + 640, row_y), builder.is_valid((x + 640, row_y + 200), widget),
        ), f"then_{index}")
        owned = builder.then(valid, builder.branch((x + 1280, row_y), pure(
            builder, TEXT_LIBRARY_CLASS, "EqualEqual_TextText", (x + 1280, row_y + 220), BOOL,
            A=(TEXT, pure(builder, TEXT_NATIVE_CLASS, "GetText", (x + 960, row_y + 220), TEXT, target=widget)),
            B=(TEXT, to_text(builder, (x + 960, row_y + 420), builder.get(field.text, (x + 640, row_y + 420)))),
        )))
        builder.then(owned, invoke(
            builder, TEXT_NATIVE_CLASS, "SetText", (x + 1600, row_y), is_pure=False,
            target=widget, InText=(TEXT, builder.get(field.game_text, (x + 1320, row_y + 420))),
        ))


def follow_rows(builder: GraphBuilder, frame: Node, exec_pin: str, position) -> None:
    """Every frame the mod's tab shows the rows: sync each one, then describe the selected one.

    Rows from a closed Options screen are still valid objects, so "on screen" is tested too.
    IsRendered checks only the row itself, not the page around it, and the description panel is
    shared with the game's tabs, so the rows are only followed while the mod's tab is open.
    """
    x, y = position
    first_row = builder.get(row_variable(SETTINGS[0]), (x - 260, y + 220))
    exists = builder.then(frame, builder.branch(position, builder.both(
        (x, y + 420), builder.is_valid((x - 260, y + 420), first_row), builder.get("IsTabOpen", (x - 260, y + 620)),
    )), exec_pin)
    on_screen = builder.then(exists, builder.branch((x + 320, y), is_rendered(builder, (x + 320, y + 220), first_row)))
    steps = builder.then(on_screen, builder.graph.sequence(len(SETTINGS) + 1, (x + 640, y)))

    for setting_index, setting in enumerate(SETTINGS):
        sync_row(builder, steps, f"then_{setting_index}", (x + 1000, y + setting_index * 1900), setting)

    describe_selected_row(builder, steps, f"then_{len(SETTINGS)}", (x + 1000, y + len(SETTINGS) * 1900))


def save_settings(builder: GraphBuilder, steps: Node, exec_pin: str, position) -> None:
    graph = builder.graph
    x, y = position
    dirty = builder.then(steps, builder.branch(position, builder.get("IsDirty", (x - 260, y + 200))), exec_pin)
    cleared = builder.then(dirty, builder.set("IsDirty", (x + 320, y), literal="false"))
    created = builder.then(cleared, invoke(
        builder, GAMEPLAY_CLASS, "CreateSaveGameObject", (x + 640, y), is_pure=False,
        outputs={"ReturnValue": object_type(SAVE_GAME_CLASS)},
        SaveGameClass=(class_type(SAVE_GAME_CLASS), builder.get("SaveClass", (x + 380, y + 200))),
    ))
    save = builder.then(created, graph.cast(SAVE_CLASS, SAVE_PIN, (x + 960, y)))
    builder.link(created["ReturnValue"], save["Object"])
    last = save

    for setting_index, setting in enumerate(SETTINGS):
        column = x + 1280 + setting_index * 320
        write = graph.set_member_variable(SAVE_CLASS, setting["id"], DOUBLE, (column, y))
        builder.link(save[SAVE_PIN], write["self"])
        builder.link(builder.get(setting["id"], (column - 240, y + 200)), write[setting["id"]])
        last = builder.then(last, write)

    builder.then(last, invoke(
        builder, GAMEPLAY_CLASS, "SaveGameToSlot", (x + 1280 + len(SETTINGS) * 320, y), is_pure=False,
        outputs={"ReturnValue": BOOL}, SaveGameObject=(object_type(SAVE_GAME_CLASS), save[SAVE_PIN]),
        SlotName=(STRING, SAVE_SLOT), UserIndex=(INT, "0"),
    ))


def load_settings(builder: GraphBuilder, position) -> None:
    """On creation, take the values from the slot file; without one the class defaults stand."""
    graph = builder.graph
    x, y = position
    construct = graph.event(USER_WIDGET_CLASS, "Construct", {}, position)
    loaded = builder.then(construct, invoke(
        builder, GAMEPLAY_CLASS, "LoadGameFromSlot", (x + 320, y), is_pure=False,
        outputs={"ReturnValue": object_type(SAVE_GAME_CLASS)}, SlotName=(STRING, SAVE_SLOT), UserIndex=(INT, "0"),
    ))
    save = builder.then(loaded, graph.cast(SAVE_CLASS, SAVE_PIN, (x + 640, y)))
    builder.link(loaded["ReturnValue"], save["Object"])
    last = save

    for setting_index, setting in enumerate(SETTINGS):
        column = x + 960 + setting_index * 320
        value = graph.get_member_variable(SAVE_CLASS, setting["id"], DOUBLE, (column - 240, y + 200))
        builder.link(save[SAVE_PIN], value["self"])
        last = builder.then(last, builder.set(setting["id"], (column, y), value=value[setting["id"]]))


def build_options_graph() -> Graph:
    builder = GraphBuilder(variable_type)
    graph = builder.graph
    graph.comment(OPTIONS_REVISION, (-400, -2800), (900, 120))
    load_settings(builder, (0, -800))

    tick = graph.event(USER_WIDGET_CLASS, "Tick", {"MyGeometry": GEOMETRY, "InDeltaTime": FLOAT}, (0, 0))
    is_writer = builder.then(tick, builder.branch((160, -400), builder.get("IsPanelWriter", (-100, -200))))
    write_panel(builder, is_writer, "then", (480, -1400))
    frame = builder.then(is_writer, graph.sequence(3, (320, 0)), "else")
    selected = follow_tab(builder, frame, "then_1", tick["InDeltaTime"], (5000, -1800))
    opened = open_tab(builder, selected, "then", (15000, 6400))
    adopt_row_parts(builder, opened, (18400, 10400))
    follow_rows(builder, frame, "then_2", (0, 6000))

    elapsed = builder.math("Add_DoubleDouble", (640, 220), builder.get("ScanElapsed", (400, 300)), tick["InDeltaTime"])
    counted = builder.then(frame, builder.set("ScanElapsed", (960, 0), value=elapsed), "then_0")
    is_due = builder.at_least((960, 220), counted["Output_Get"], str(SCAN_INTERVAL_SECONDS))
    due = builder.then(counted, builder.branch((1280, 0), is_due))
    reset = builder.then(due, builder.set("ScanElapsed", (1600, 0), literal="0.0"))
    steps = builder.then(reset, graph.sequence(2, (1920, 0)))

    in_menu = builder.then(steps, builder.branch((2240, 0), menu_is_open(builder, (1400, 400))), "then_0")
    scans = builder.then(in_menu, graph.sequence(2, (2560, 0)))
    prepare_rows(builder, scans, "then_0", (3000, 0))
    attach_tab(builder, scans, "then_1", (12000, 0))
    close_mod_tab(builder, (12000, 9000))
    restore_description(builder, (12000, 14500))
    save_settings(builder, steps, "then_1", (0, 5000))
    return graph
