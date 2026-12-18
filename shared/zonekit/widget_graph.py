"""Helpers shared by mod Options graph generators: node calls, comparisons and widget edits.

A Blueprint can't ask the game's menus for their parts, so the generators find widgets by class
and name, and walk from one widget to its parent, its owner or its children.
"""

from t3d import (
    BOOL,
    DOUBLE,
    INT,
    MATH_CLASS,
    STRING,
    SYSTEM_CLASS,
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
    GAMEPLAY_CLASS,
    OBJECT_CLASS,
    PANEL_CLASS,
    PANEL_SLOT_CLASS,
    PAWN_CLASS,
    PLAYER_CONTROLLER_CLASS,
    SCROLL_SLOT_CLASS,
    STRING_CLASS,
    TEXT_LIBRARY_CLASS,
    TEXT_NATIVE_CLASS,
    USER_WIDGET_CLASS,
    VISIBILITY_ENUM,
    WIDGET_CLASS,
    WIDGET_LIBRARY_CLASS,
)

TEXT = PinType("text")
VISIBILITY = enum_type(VISIBILITY_ENUM)
# What the game's own Options rows and tab parts use: drawn, but only their buttons take clicks.
SHOWN = "SelfHitTestInvisible"
COLLAPSED = "Collapsed"

Argument = tuple[PinType, Pin | str]


def invoke(builder: GraphBuilder, owner_class: str, function_name: str, position, *, is_pure: bool,
           target: Pin | None = None, outputs: dict[str, PinType] | None = None,
           **arguments: Argument) -> Node:
    """A function call with each argument given as (type, linked pin) or (type, literal)."""
    node = builder.graph.call(
        owner_class, function_name, position, is_pure=is_pure,
        target_type=None if target is None else object_type(owner_class),
        inputs={name: pin_type for name, (pin_type, _) in arguments.items()},
        outputs=outputs,
        defaults={name: value for name, (_, value) in arguments.items() if isinstance(value, str)},
    )

    if target is not None:
        builder.link(target, node["self"])

    for name, (_, value) in arguments.items():
        if isinstance(value, Pin):
            builder.link(value, node[name])

    return node


def pure(builder: GraphBuilder, owner_class: str, function_name: str, position, result_type: PinType, *,
         target: Pin | None = None, **arguments: Argument) -> Pin:
    return invoke(
        builder, owner_class, function_name, position, is_pure=True, target=target,
        outputs={"ReturnValue": result_type}, **arguments,
    )["ReturnValue"]


def join(builder: GraphBuilder, exits: list[tuple[Node, str]], next_node: Node) -> Node:
    """Continue at one node from every branch that reaches this point."""
    for node, exec_pin in exits:
        builder.then(node, next_node, exec_pin)

    return next_node


def object_name(builder: GraphBuilder, position, value: Pin) -> Pin:
    return pure(builder, SYSTEM_CLASS, "GetObjectName", position, STRING, Object=(object_type(OBJECT_CLASS), value))


def is_named(builder: GraphBuilder, position, value: Pin, name: str) -> Pin:
    x, y = position
    return pure(
        builder, STRING_CLASS, "EqualEqual_StrStr", (x + 280, y), BOOL,
        A=(STRING, object_name(builder, position, value)), B=(STRING, name),
    )


def same_object(builder: GraphBuilder, position, a: Pin, b: Pin) -> Pin:
    any_object = object_type(OBJECT_CLASS)
    return pure(builder, MATH_CLASS, "EqualEqual_ObjectObject", position, BOOL, A=(any_object, a), B=(any_object, b))


def nearly_equal(builder: GraphBuilder, position, a: Pin, b: Pin, tolerance: str) -> Pin:
    return pure(
        builder, MATH_CLASS, "NearlyEqual_FloatFloat", position, BOOL,
        A=(DOUBLE, a), B=(DOUBLE, b), ErrorTolerance=(DOUBLE, tolerance),
    )


def parent_of(builder: GraphBuilder, position, widget: Pin) -> Pin:
    return pure(builder, WIDGET_CLASS, "GetParent", position, object_type(PANEL_CLASS), target=widget)


def is_rendered(builder: GraphBuilder, position, widget: Pin) -> Pin:
    return pure(builder, WIDGET_CLASS, "IsRendered", position, BOOL, target=widget)


def owner_of(builder: GraphBuilder, position, widget: Pin) -> Pin:
    """The user widget a widget belongs to: its outer is that widget's tree, whose outer is the owner."""
    x, y = position
    any_object = object_type(OBJECT_CLASS)
    tree = pure(builder, SYSTEM_CLASS, "GetOuterObject", position, any_object, Object=(any_object, widget))
    return pure(builder, SYSTEM_CLASS, "GetOuterObject", (x + 280, y), any_object, Object=(any_object, tree))


def row_has_focus(builder: GraphBuilder, position, row: Pin) -> Pin:
    x, y = position
    focused = pure(builder, WIDGET_CLASS, "HasKeyboardFocus", position, BOOL, target=row)
    child_focused = pure(builder, WIDGET_CLASS, "HasFocusedDescendants", (x, y + 180), BOOL, target=row)
    return builder.either((x + 320, y), focused, child_focused)


def player_controller(builder: GraphBuilder, position) -> Pin:
    return pure(
        builder, GAMEPLAY_CLASS, "GetPlayerController", position, object_type(PLAYER_CONTROLLER_CLASS),
        PlayerIndex=(INT, "0"),
    )


def player_pawn(builder: GraphBuilder, position) -> Pin:
    return pure(builder, GAMEPLAY_CLASS, "GetPlayerPawn", position, object_type(PAWN_CLASS), PlayerIndex=(INT, "0"))


def widgets_of_class(builder: GraphBuilder, position, class_variable: str) -> tuple[Node, Node]:
    """Every live widget of a class, nested ones included, and the loop over them.

    This walks every live user widget in the game, so it only runs while a menu is open.
    """
    x, y = position
    include_nested = pure(builder, SYSTEM_CLASS, "MakeLiteralBool", (x, y + 360), BOOL, Value=(BOOL, "false"))
    found = invoke(
        builder, WIDGET_LIBRARY_CLASS, "GetAllWidgetsOfClass", position, is_pure=False,
        outputs={"FoundWidgets": object_type(USER_WIDGET_CLASS, True)},
        WorldContextObject=(object_type(OBJECT_CLASS), player_controller(builder, (x - 280, y + 120))),
        WidgetClass=(class_type(USER_WIDGET_CLASS), builder.get(class_variable, (x - 280, y + 240))),
        TopLevelOnly=(BOOL, include_nested),
    )
    loop = builder.graph.for_each(object_type(USER_WIDGET_CLASS), (x + 320, y))
    builder.link(found["then"], loop["Exec"])
    builder.link(found["FoundWidgets"], loop["Array"])
    return found, loop


def children_of(builder: GraphBuilder, position, panel: Pin) -> Node:
    """A loop over a panel's children, in their order on screen."""
    x, y = position
    children = pure(builder, PANEL_CLASS, "GetAllChildren", (x - 280, y + 200), object_type(WIDGET_CLASS, True), target=panel)
    loop = builder.graph.for_each(object_type(WIDGET_CLASS), position)
    builder.link(children, loop["Array"])
    return loop


def add_to_list(builder: GraphBuilder, previous: Node, position, container: Pin, widget: Pin, gap: float,
                exec_pin: str = "then") -> Node:
    """Append a widget to the page's row list with the game's own spacing above it."""
    x, y = position
    add = builder.then(previous, invoke(
        builder, PANEL_CLASS, "AddChild", position, is_pure=False, target=container,
        outputs={"ReturnValue": object_type(PANEL_SLOT_CLASS)}, Content=(object_type(WIDGET_CLASS), widget),
    ), exec_pin)
    slot = builder.then(add, builder.graph.cast(SCROLL_SLOT_CLASS, "AsScrollBoxSlot", (x + 320, y)))
    builder.link(add["ReturnValue"], slot["Object"])
    return builder.then(slot, invoke(
        builder, SCROLL_SLOT_CLASS, "SetPadding", (x + 640, y), is_pure=False,
        target=slot["AsScrollBoxSlot"],
        InPadding=(struct_type("/Script/SlateCore.Margin"), f"(Left=0.000000,Top={gap:.6f},Right=0.000000,Bottom=0.000000)"),
    ))


def create_widget(builder: GraphBuilder, position, widget_class: str, class_variable: str) -> Node:
    x, y = position
    node = builder.graph.create_widget(widget_class, position)
    builder.link(builder.get(class_variable, (x - 260, y + 200)), node["Class"])
    builder.link(player_controller(builder, (x - 260, y + 320)), node["OwningPlayer"])
    return node


def to_text(builder: GraphBuilder, position, text: Pin | str) -> Pin:
    return pure(builder, TEXT_LIBRARY_CLASS, "Conv_StringToText", position, TEXT, InString=(STRING, text))


def set_text(builder: GraphBuilder, position, text_widget: Pin, text: Pin | str) -> Node:
    x, y = position
    converted = to_text(builder, (x - 280, y + 160), text)
    return invoke(builder, TEXT_NATIVE_CLASS, "SetText", position, is_pure=False, target=text_widget, InText=(TEXT, converted))


def set_visibility(builder: GraphBuilder, position, widget: Pin, visibility: str) -> Node:
    return invoke(builder, WIDGET_CLASS, "SetVisibility", position, is_pure=False, target=widget, InVisibility=(VISIBILITY, visibility))
