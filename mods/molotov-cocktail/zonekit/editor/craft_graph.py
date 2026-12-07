"""Attach a native UMG button to the live backpack and run the existing inventory recipe."""

from __future__ import annotations

from typing import TYPE_CHECKING

from t3d import (
    BOOL,
    DOUBLE,
    EXEC,
    FLOAT,
    INT,
    NAME,
    STRING,
    SYSTEM_CLASS,
    Node,
    Pin,
    PinType,
    class_type,
    object_type,
    struct_type,
)

from blueprint_spec import (
    BACKPACK_CLASS,
    CRAFT_BUTTON_NAME,
    CRAFT_ICON_CLASS,
    CRAFT_IMAGE_NAME,
    CRAFT_INGREDIENT_ICONS,
    CRAFT_INGREDIENTS,
    CRAFT_OUTPUT,
    CRAFT_REFRESH_SECONDS,
    CRAFT_SLOT_BASE_CLASS,
    CRAFT_TIMEOUT_SECONDS,
    CRAFT_WIDGET_CLASS,
    OBJ_CLASS,
    PROTOTYPE_SID_STRUCT,
)

if TYPE_CHECKING:
    from build_graph import MolotovGraph

BUTTON_CLASS = "/Script/UMG.Button"
GAMEPLAY_STATICS = "/Script/Engine.GameplayStatics"
ICON_MATERIAL_CLASS = "/Script/Engine.MaterialInstanceDynamic"
IMAGE_CLASS = "/Script/UMG.Image"
MEDIATOR_CLASS = "/Script/Stalker2.CppMediator"
OBJECT_CLASS = "/Script/CoreUObject.Object"
PAWN_CLASS = "/Script/Engine.Pawn"
PLAYER_CONTROLLER = "/Script/Engine.PlayerController"
PANEL_CLASS = "/Script/UMG.PanelWidget"
VERTICAL_BOX_CLASS = "/Script/UMG.VerticalBox"
VERTICAL_BOX_SLOT_CLASS = "/Script/UMG.VerticalBoxSlot"
USER_WIDGET_CLASS = "/Script/UMG.UserWidget"
WIDGET_CLASS = "/Script/UMG.Widget"
WIDGET_BLUEPRINT_LIBRARY = "/Script/UMG.WidgetBlueprintLibrary"
WIDGET_LIBRARY = "/Script/Stalker2.VictoryBPFunctionLibrary"
SLATE_BRUSH = "/Script/SlateCore.SlateBrush"
SOFT_OBJECT = PinType("softobject", "", f"/Script/CoreUObject.Class'{OBJECT_CLASS}'")
SOFT_OBJECT_PATH = "/Script/CoreUObject.SoftObjectPath"
STRING_LIBRARY = "/Script/Engine.KismetStringLibrary"
WIDGET_TREE_PREFIX = "WidgetTree_"

TIMER_HANDLE = "/Script/Engine.TimerHandle"
BACKPACK_REPAINT = "UpdateInputDependent"
BACKPACK_REPAINT_DELAY = 0.01


def game_seconds(builder: MolotovGraph, position: tuple[int, int]) -> Pin:
    return builder.pure(GAMEPLAY_STATICS, "GetTimeSeconds", position, result_type=DOUBLE)


def inventory_count(builder: MolotovGraph, position: tuple[int, int], player: Pin, item_sid: str) -> Node:
    return builder.action(
        MEDIATOR_CLASS, "GetItemsCountInInventory", position, outputs={"ReturnValue": INT},
        Obj=(object_type(OBJ_CLASS), player), ItemName=(STRING, item_sid),
    )


def has_ingredients(
    builder: MolotovGraph, entry: Pin, position: tuple[int, int], player: Pin,
) -> tuple[Node, Pin]:
    column, row = position
    queries = [
        inventory_count(builder, (column + index * 280, row), player, item_sid)
        for index, item_sid in enumerate(CRAFT_INGREDIENTS)
    ]
    counts = []

    for index, query in enumerate(queries):
        builder.link(entry, query["execute"])
        entry = query["then"]
        counts.append(builder.math(
            "GreaterEqual_IntInt", (column + index * 280, row + 200),
            query["ReturnValue"], "1", INT, BOOL,
        ))

    return queries[-1], builder.both((column + 560, row + 200), *counts)


def backpack_visible(builder: MolotovGraph, entry: Pin, position: tuple[int, int], backpack: Pin) -> Node:
    column, row = position
    valid = builder.branch(position, builder.is_valid((column - 240, row + 150), backpack))
    builder.link(entry, valid["execute"])
    return builder.then(valid, builder.branch(
        (column + 260, row),
        builder.pure(WIDGET_CLASS, "IsRendered", (column + 40, row + 150), result_type=BOOL, target=backpack),
    ))


def button_of(builder: MolotovGraph, position: tuple[int, int], widget: Pin) -> Pin:
    member = builder.graph.get_member_variable(CRAFT_WIDGET_CLASS, CRAFT_BUTTON_NAME, object_type(BUTTON_CLASS), position)
    builder.link(widget, member["self"])
    return member[CRAFT_BUTTON_NAME]


def build_request(builder: MolotovGraph) -> Node:
    graph = builder.graph
    row = 12100
    clicked = graph.custom_event("TryCraft", {}, (0, row))
    clicked.add_pin("OutputDelegate", PinType("delegate"), is_output=True)
    backpack = builder.get("CraftBackpack", (280, row + 230))
    visible = backpack_visible(builder, clicked["then"], (520, row), backpack)
    pending = builder.math(
        "Greater_DoubleDouble", (800, row + 180), builder.get("CraftDeadline", (560, row + 340)), "0.0", DOUBLE, BOOL,
    )
    idle = builder.then(visible, builder.branch((1060, row), builder.negate((1020, row + 180), pending)))
    player = graph.cast(OBJ_CLASS, "AsObj", (1320, row))
    builder.then(idle, player)
    builder.link(
        builder.pure(GAMEPLAY_STATICS, "GetPlayerPawn", (1060, row + 330), result_type=object_type(PAWN_CLASS)),
        player["Object"],
    )
    checked, eligible = has_ingredients(builder, player["then"], (1600, row), player["AsObj"])
    ingredients = builder.then(checked, builder.branch(
        (2440, row), eligible,
    ))
    count = builder.then(ingredients, inventory_count(builder, (2710, row), player["AsObj"], CRAFT_OUTPUT))
    before = builder.then(count, builder.set(
        "CraftBefore", (2990, row), value=count["ReturnValue"],
    ))
    remember = builder.then(before, builder.set("CraftPlayer", (3270, row), value=player["AsObj"]))
    deadline = builder.then(remember, builder.set(
        "CraftDeadline", (3550, row), value=builder.math(
            "Add_DoubleDouble", (3270, row + 240), game_seconds(builder, (2990, row + 240)), str(CRAFT_TIMEOUT_SECONDS),
        ),
    ))
    started = builder.then(deadline, builder.action(
        MEDIATOR_CLASS, "StartQuestNode", (3830, row),
        SID=(struct_type(PROTOTYPE_SID_STRUCT).as_reference(is_const=True), builder.get("CraftRecipe", (3550, row + 530))),
    ))
    builder.then(started, builder.mark((4110, row), "craft-requested"))
    return clicked


def repaint_backpack(builder: MolotovGraph, entry: Pin, position: tuple[int, int]) -> list[Pin]:
    """Ask the open native backpack to repaint its grids; returns the exec pins that continue afterwards.

    UpdateInputDependent is a parameterless native UFunction that is not BlueprintCallable. SetTimerByFunctionName
    binds a weak dynamic delegate by name and invokes it through ProcessEvent, so it reaches the function without
    a callable flag and skips the call if the widget is collected before the timer fires.
    """
    column, row = position
    backpack = builder.get("CraftBackpack", (column - 240, row + 230))
    valid = builder.branch(position, builder.is_valid((column - 240, row + 120), backpack))
    builder.link(entry, valid["execute"])
    rendered = builder.then(valid, builder.branch(
        (column + 260, row),
        builder.pure(WIDGET_CLASS, "IsRendered", (column + 40, row + 150), result_type=BOOL, target=backpack),
    ))
    scheduled = builder.then(rendered, builder.action(
        SYSTEM_CLASS, "K2_SetTimer", (column + 520, row), outputs={"ReturnValue": struct_type(TIMER_HANDLE)},
        Object=(object_type("/Script/CoreUObject.Object"), backpack),
        FunctionName=(STRING, BACKPACK_REPAINT),
        Time=(FLOAT, str(BACKPACK_REPAINT_DELAY)),
    ))
    marked = builder.then(scheduled, builder.mark((column + 800, row), "craft-repaint-scheduled"))
    return [valid["else"], rendered["else"], marked["then"]]


def build_pending_check(builder: MolotovGraph, entry: Pin, now: Pin, row: int) -> None:
    deadline = builder.get("CraftDeadline", (790, row + 180))
    active = builder.branch((1250, row), builder.math(
        "Greater_DoubleDouble", (1010, row + 180), deadline, "0.0", DOUBLE, BOOL,
    ))
    builder.link(entry, active["execute"])
    owner = builder.get("CraftPlayer", (1230, row + 310))
    player_matches = builder.math(
        "EqualEqual_ObjectObject", (1490, row + 290), owner,
        builder.pure(GAMEPLAY_STATICS, "GetPlayerPawn", (1240, row + 460), result_type=object_type(PAWN_CLASS)),
        object_type("/Script/CoreUObject.Object"), BOOL,
    )
    current = builder.then(active, builder.branch((1750, row), builder.both(
        (1720, row + 170), builder.is_valid((1490, row + 170), owner), player_matches,
    )))
    count = builder.then(current, inventory_count(builder, (2030, row), owner, CRAFT_OUTPUT))
    added = builder.then(count, builder.branch((2580, row), builder.math(
        "Greater_IntInt", (2310, row + 180), count["ReturnValue"],
        builder.get("CraftBefore", (2030, row + 360)), INT, BOOL,
    )))
    expired = builder.then(added, builder.branch((2850, row + 400), builder.at_least(
        (2590, row + 570), now, deadline,
    )), "else")
    completed = builder.then(added, builder.mark((2850, row), "craft-completed"))
    failed = builder.then(expired, builder.action(
        MEDIATOR_CLASS, "LogError", (3130, row + 400), Sender=(object_type("/Script/Engine.Actor"), owner),
        ErrorMessage=(STRING, "Molotov crafting did not grant an item. Check the recipe package."),
    ))
    failure_marker = builder.then(failed, builder.mark((3410, row + 400), "craft-no-item-granted"))
    clear_deadline = builder.set("CraftDeadline", (3690, row), literal="0.0")
    repainted = repaint_backpack(builder, completed["then"], (3130, row + 800))

    for resume in repainted:
        builder.link(resume, clear_deadline["execute"])

    builder.then(failure_marker, clear_deadline)
    builder.then(current, clear_deadline, "else")
    builder.then(clear_deadline, builder.set("CraftPlayer", (3970, row)))


def attach_button(
    builder: MolotovGraph, entry: Pin, backpack: Pin, controller: Pin, clicked: Node, row: int,
) -> None:
    graph = builder.graph
    include_nested = builder.pure(
        SYSTEM_CLASS, "MakeLiteralBool", (2280, row + 360), result_type=BOOL, Value=(BOOL, "false"),
    )
    found = builder.action(
        WIDGET_LIBRARY, "GetAllWidgetsOfClass", (2280, row),
        outputs={"FoundWidgets": object_type(USER_WIDGET_CLASS, True)},
        WorldContextObject=(object_type("/Script/CoreUObject.Object"), controller),
        WidgetClass=(class_type(USER_WIDGET_CLASS), builder.get("CraftMenuItemClass", (2010, row + 360))),
        TopLevelOnly=(BOOL, include_nested),
    )
    builder.link(entry, found["execute"])
    rows = graph.for_each(object_type(USER_WIDGET_CLASS), (2560, row))
    builder.link(found["then"], rows["Exec"])
    builder.link(found["FoundWidgets"], rows["Array"])
    already_attached = builder.branch((2840, row), builder.is_valid(
        (2840, row + 210), builder.get("CraftWidget", (2560, row + 360)),
    ))
    builder.link(rows["LoopBody"], already_attached["execute"])
    rendered = builder.then(already_attached, builder.branch(
        (3120, row),
        builder.pure(
            WIDGET_CLASS, "IsRendered", (3120, row + 210), result_type=BOOL, target=rows["Array Element"],
        ),
    ), "else")
    menu = builder.then(rendered, graph.cast(VERTICAL_BOX_CLASS, "AsVerticalBox", (3400, row)))
    builder.link(builder.pure(
        WIDGET_CLASS, "GetParent", (3400, row + 210), result_type=object_type(PANEL_CLASS),
        target=rows["Array Element"],
    ), menu["Object"])
    builder.then(menu, builder.mark(
        (3680, row - 250), "craft-right-click-row-parent-not-vertical-box",
    ), "CastFailed")

    create_widget = graph.add_node("/Script/UMGEditor.K2Node_CreateWidget", [], (3680, row))
    create_widget.add_pin("execute", EXEC)
    create_widget.add_pin("then", EXEC, is_output=True)
    create_widget.add_pin("Class", class_type(USER_WIDGET_CLASS))
    create_widget.add_pin("OwningPlayer", object_type(PLAYER_CONTROLLER))
    widget = create_widget.add_pin("ReturnValue", object_type(CRAFT_WIDGET_CLASS), is_output=True)
    builder.link(builder.get("CraftWidgetClass", (3430, row + 480)), create_widget["Class"])
    builder.link(controller, create_widget["OwningPlayer"])
    builder.then(menu, create_widget)
    available = builder.then(create_widget, builder.branch((3970, row), builder.is_valid((3700, row + 230), widget)))
    builder.then(available, builder.mark((4230, row - 250), "craft-widget-create-failed"), "else")

    button = button_of(builder, (3970, row + 210), widget)
    has_button = builder.then(available, builder.branch((4230, row), builder.is_valid((4240, row + 210), button)))
    builder.then(has_button, builder.mark((4510, row - 250), "craft-button-missing"), "else")
    mounted = builder.then(has_button, builder.action(
        VERTICAL_BOX_CLASS, "AddChildToVerticalBox", (4520, row),
        outputs={"ReturnValue": object_type(VERTICAL_BOX_SLOT_CLASS)},
        target=menu["AsVerticalBox"], Content=(object_type(WIDGET_CLASS), widget),
    ))
    attached = builder.then(mounted, builder.branch(
        (4800, row), builder.is_valid((4800, row + 210), mounted["ReturnValue"]),
    ))
    builder.then(attached, builder.mark((5080, row - 250), "craft-right-click-menu-attach-failed"), "else")
    bind = builder.then(attached, graph.bind_event(BUTTON_CLASS, "OnClicked", (5080, row)))
    builder.link(button, bind["self"])
    builder.link(clicked["OutputDelegate"], bind["Delegate"])
    stored_backpack = builder.then(bind, builder.set("CraftBackpack", (5370, row), value=backpack))
    builder.then(stored_backpack, builder.set("CraftWidget", (5640, row), value=widget))


def find_backpack(builder: MolotovGraph, entry: Pin, clicked: Node, row: int) -> None:
    graph = builder.graph
    controller = builder.pure(
        GAMEPLAY_STATICS, "GetPlayerController", (960, row + 330), result_type=object_type(PLAYER_CONTROLLER),
    )
    current_player = builder.branch((1150, row), builder.is_valid((1150, row + 200), controller))
    builder.link(entry, current_player["execute"])
    include_nested = builder.pure(
        SYSTEM_CLASS, "MakeLiteralBool", (1430, row + 360), result_type=BOOL, Value=(BOOL, "false"),
    )
    found = builder.action(
        WIDGET_LIBRARY, "GetAllWidgetsOfClass", (1430, row), outputs={"FoundWidgets": object_type(USER_WIDGET_CLASS, True)},
        WorldContextObject=(object_type("/Script/CoreUObject.Object"), controller),
        WidgetClass=(class_type(USER_WIDGET_CLASS), builder.get("BackpackClass", (1150, row + 360))),
        TopLevelOnly=(BOOL, include_nested),
    )
    builder.then(current_player, found)
    loop = graph.for_each(object_type(USER_WIDGET_CLASS), (1710, row))
    builder.link(found["then"], loop["Exec"])
    builder.link(found["FoundWidgets"], loop["Array"])
    already_attached = builder.branch((1970, row), builder.is_valid(
        (1970, row + 210), builder.get("CraftWidget", (1710, row + 360)),
    ))
    builder.link(loop["LoopBody"], already_attached["execute"])
    backpack = builder.then(already_attached, graph.cast(BACKPACK_CLASS, "AsW Inventory", (2230, row)), "else")
    builder.link(loop["Array Element"], backpack["Object"])
    rendered = builder.then(backpack, builder.branch(
        (2500, row),
        builder.pure(WIDGET_CLASS, "IsRendered", (2250, row + 210), result_type=BOOL, target=backpack["AsW Inventory"]),
    ))
    attach_button(builder, rendered["then"], backpack["AsW Inventory"], controller, clicked, row + 780)


def object_name(builder: MolotovGraph, position: tuple[int, int], value: Pin) -> Pin:
    return builder.pure(
        SYSTEM_CLASS, "GetObjectName", position, result_type=STRING, Object=(object_type(OBJECT_CLASS), value),
    )


def object_at_path(builder: MolotovGraph, position: tuple[int, int], path: Pin) -> Pin:
    """The live object at an object path, or none. Soft references resolve any object, not only assets."""
    column, row = position
    soft_path = builder.pure(
        SYSTEM_CLASS, "MakeSoftObjectPath", position, result_type=struct_type(SOFT_OBJECT_PATH),
        PathString=(STRING, path),
    )
    soft_object = builder.pure(
        SYSTEM_CLASS, "Conv_SoftObjPathToSoftObjRef", (column + 280, row), result_type=SOFT_OBJECT,
        SoftObjectPath=(struct_type(SOFT_OBJECT_PATH).as_reference(is_const=True), soft_path),
    )
    # Pasting drops calls to the internal-only conversion function, so resolve through the editor's own node.
    resolved = builder.graph.add_node("/Script/BlueprintGraph.K2Node_ConvertAsset", [], (column + 560, row))
    resolved.add_pin("Input", SOFT_OBJECT)
    resolved.add_pin("Output", object_type(OBJECT_CLASS), is_output=True)
    builder.link(soft_object, resolved["Input"])
    return resolved["Output"]


def rendered_image_candidate(
    builder: MolotovGraph, position: tuple[int, int], icon: Pin, slot_tree_name: Pin, tree_offset: Pin,
) -> Pin:
    """The UMG Image an ImageWidget draws with, if its widget tree sits tree_offset below the slot's.

    ImageWidget.ImageObj is not Blueprint-visible, but the image is a named sub-object at
    <icon path>.WidgetTree_<number>.ImageObj. Widget trees take descending numbers as a slot initializes
    its children, so the icon's tree number is a little below the number of the slot tree that owns it.
    """
    column, row = position
    slot_tree_number = builder.pure(
        STRING_LIBRARY, "Conv_StringToInt", (column + 280, row + 160), result_type=INT,
        InString=(STRING, builder.pure(
            STRING_LIBRARY, "RightChop", (column, row + 160), result_type=STRING,
            SourceString=(STRING, slot_tree_name), Count=(INT, str(len(WIDGET_TREE_PREFIX))),
        )),
    )
    icon_tree_number = builder.math(
        "Subtract_IntInt", (column + 560, row + 160), slot_tree_number, tree_offset, INT, INT,
    )
    icon_path = builder.pure(
        SYSTEM_CLASS, "GetPathName", position, result_type=STRING, Object=(object_type(OBJECT_CLASS), icon),
    )
    image_path = builder.concat(
        (column + 1100, row), icon_path, f".{WIDGET_TREE_PREFIX}",
        builder.int_text((column + 840, row + 160), icon_tree_number), f".{CRAFT_IMAGE_NAME}",
    )
    return object_at_path(builder, (column + 1800, row), image_path)


def texture_is_ingredient(builder: MolotovGraph, position: tuple[int, int], texture: Pin) -> Pin:
    column, row = position
    name = object_name(builder, (column - 420, row), texture)
    matches = [
        builder.pure(
            STRING_LIBRARY, "EqualEqual_StrStr", (column - 200, row + index * 160), result_type=BOOL,
            A=(STRING, name), B=(STRING, icon_name),
        )
        for index, icon_name in enumerate(CRAFT_INGREDIENT_ICONS)
    ]
    found = matches[0]

    for match in matches[1:]:
        found = builder.either(position, found, match)

    return found


def match_slot_icon(builder: MolotovGraph, entry: Pin, row: int, icon: Pin) -> None:
    """Flag the hovered slot as an ingredient when its rendered image shows an ingredient icon texture."""
    graph = builder.graph
    slot_tree_name = object_name(builder, (2700, row + 520), builder.pure(
        SYSTEM_CLASS, "GetOuterObject", (2440, row + 520), result_type=object_type(OBJECT_CLASS),
        Object=(object_type(OBJECT_CLASS), icon),
    ))
    searching = builder.set("CraftImageFound", (2700, row), literal="false")
    builder.link(entry, searching["execute"])
    tree_offsets = graph.for_each(INT, (2980, row))
    builder.link(searching["then"], tree_offsets["Exec"])
    builder.link(builder.get("CraftImageTreeOffsets", (2700, row + 200)), tree_offsets["Array"])

    image = graph.cast(IMAGE_CLASS, "AsImage", (5600, row))
    builder.link(tree_offsets["LoopBody"], image["execute"])
    builder.link(
        rendered_image_candidate(builder, (3000, row + 360), icon, slot_tree_name, tree_offsets["Array Element"]),
        image["Object"],
    )
    found = builder.then(image, builder.set("CraftImageFound", (5880, row), literal="true"))

    # The image's brush holds a dynamic material; the item's texture is that material's Icon parameter.
    brush = graph.get_member_variable(IMAGE_CLASS, "Brush", struct_type(SLATE_BRUSH), (5880, row + 240))
    builder.link(image["AsImage"], brush["self"])
    resource = builder.pure(
        WIDGET_BLUEPRINT_LIBRARY, "GetBrushResource", (6160, row + 240), result_type=object_type(OBJECT_CLASS),
        Brush=(struct_type(SLATE_BRUSH).as_reference(is_const=True), brush["Brush"]),
    )
    material = builder.then(found, graph.cast(ICON_MATERIAL_CLASS, "AsIconMaterial", (6440, row)))
    builder.link(resource, material["Object"])
    builder.then(material, builder.mark((6720, row + 500), "craft-slot-image-brush-not-material"), "CastFailed")
    texture = builder.then(material, builder.action(
        ICON_MATERIAL_CLASS, "K2_GetTextureParameterValue", (6720, row), target=material["AsIconMaterial"],
        outputs={"ReturnValue": object_type("/Script/Engine.Texture")}, ParameterName=(NAME, "Icon"),
    ))
    ingredient = builder.then(texture, builder.branch(
        (7300, row), texture_is_ingredient(builder, (7060, row + 220), texture["ReturnValue"]),
    ))
    builder.then(ingredient, builder.set("CraftHoverMatch", (7580, row), literal="true"))

    missing = builder.branch((3300, row - 300), builder.negate(
        (3060, row - 160), builder.get("CraftImageFound", (2820, row - 160)),
    ))
    builder.link(tree_offsets["Completed"], missing["execute"])
    builder.then(missing, builder.mark((3580, row - 300), "craft-slot-image-not-found"))

def track_hovered_item(builder: MolotovGraph, entry: Pin, controller: Pin, row: int) -> None:
    """Remember whether the item under the cursor is a craft ingredient.

    The context menu keeps its item private, so the item it opened on is the last hovered slot. Hovering
    the open menu itself leaves no slot hovered, which keeps the item recorded when it was right-clicked.
    """
    graph = builder.graph
    reset_seen = builder.set("CraftHoverSeen", (250, row), literal="false")
    builder.link(entry, reset_seen["execute"])
    reset_match = builder.then(reset_seen, builder.set("CraftHoverMatch", (520, row), literal="false"))
    include_nested = builder.pure(
        SYSTEM_CLASS, "MakeLiteralBool", (790, row + 360), result_type=BOOL, Value=(BOOL, "false"),
    )
    found = builder.then(reset_match, builder.action(
        WIDGET_LIBRARY, "GetAllWidgetsOfClass", (790, row), outputs={"FoundWidgets": object_type(USER_WIDGET_CLASS, True)},
        WorldContextObject=(object_type("/Script/CoreUObject.Object"), controller),
        WidgetClass=(class_type(USER_WIDGET_CLASS), builder.get("CraftSlotClass", (520, row + 360))),
        TopLevelOnly=(BOOL, include_nested),
    ))
    slots = graph.for_each(object_type(USER_WIDGET_CLASS), (1070, row))
    builder.link(found["then"], slots["Exec"])
    builder.link(found["FoundWidgets"], slots["Array"])
    hovered = builder.branch(
        (1350, row),
        builder.pure(WIDGET_CLASS, "IsHovered", (1350, row + 200), result_type=BOOL, target=slots["Array Element"]),
    )
    builder.link(slots["LoopBody"], hovered["execute"])
    slot = builder.then(hovered, graph.cast(CRAFT_SLOT_BASE_CLASS, "AsItemSlotBaseWidget", (1620, row)))
    builder.link(slots["Array Element"], slot["Object"])
    seen = builder.then(slot, builder.set("CraftHoverSeen", (1890, row), literal="true"))
    item_image = graph.get_member_variable(
        CRAFT_SLOT_BASE_CLASS, "ItemImage", object_type(CRAFT_ICON_CLASS), (1890, row + 220),
    )
    builder.link(slot["AsItemSlotBaseWidget"], item_image["self"])
    has_image = builder.then(seen, builder.branch(
        (2420, row), builder.is_valid((2160, row + 220), item_image["ItemImage"]),
    ))
    match_slot_icon(builder, has_image["then"], row, item_image["ItemImage"])

    any_seen = builder.branch((1350, row - 300), builder.get("CraftHoverSeen", (1100, row - 160)))
    builder.link(slots["Completed"], any_seen["execute"])
    builder.then(any_seen, builder.set(
        "CraftTargetMatch", (1620, row - 300), value=builder.get("CraftHoverMatch", (1370, row - 160)),
    ))


def build_button_refresh(builder: MolotovGraph, entry: Pin, clicked: Node, row: int) -> None:
    graph = builder.graph
    widget = builder.get("CraftWidget", (960, row + 240))
    backpack = builder.get("CraftBackpack", (1220, row + 240))
    target_matches = builder.get("CraftTargetMatch", (1470, row + 560))
    existing = builder.branch((1450, row), builder.is_valid((1220, row + 380), widget))
    builder.link(entry, existing["execute"])
    parent = builder.pure(WIDGET_CLASS, "GetParent", (1460, row + 380), result_type=object_type(PANEL_CLASS), target=widget)
    # The native menu collapses rows it doesn't fill when it reopens, including ours, so a hidden entry is remounted.
    shown = builder.pure(WIDGET_CLASS, "IsRendered", (1460, row + 560), result_type=BOOL, target=widget)
    mounted = builder.then(existing, builder.branch((1720, row), builder.both(
        (1720, row + 210), builder.both(
            (1700, row + 390), builder.is_valid((1470, row + 210), backpack), builder.is_valid((1470, row + 390), parent),
        ),
        builder.both((1700, row + 560), shown, target_matches),
    )))
    rendered = builder.then(mounted, builder.branch(
        (1990, row), builder.pure(WIDGET_CLASS, "IsRendered", (1980, row + 190), result_type=BOOL, target=backpack),
    ))
    detached = builder.then(rendered, builder.action(
        WIDGET_CLASS, "RemoveFromParent", (2280, row + 370), target=widget,
    ), "else")
    builder.then(mounted, detached, "else")
    clear_widget = builder.then(detached, builder.set("CraftWidget", (2550, row + 370)))
    clear_backpack = builder.then(clear_widget, builder.set("CraftBackpack", (2810, row + 370)))

    search = graph.sequence(2, (3090, row + 450))
    builder.then(clear_backpack, search)
    builder.then(existing, search, "else")
    offered = builder.branch((3350, row + 700), target_matches)
    builder.link(search["then_0"], offered["execute"])
    find_backpack(builder, offered["then"], clicked, row + 700)

    attached = builder.branch((3350, row), builder.is_valid((3110, row + 210), widget))
    builder.then(search, attached, "then_1")
    builder.then(rendered, attached)
    player = builder.then(attached, graph.cast(OBJ_CLASS, "AsObj", (3620, row)))
    builder.link(builder.pure(
        GAMEPLAY_STATICS, "GetPlayerPawn", (3370, row + 190), result_type=object_type(PAWN_CLASS),
    ), player["Object"])
    button = button_of(builder, (3620, row + 180), widget)
    checked, eligible = has_ingredients(builder, player["then"], (3900, row), player["AsObj"])
    builder.then(checked, builder.action(
        WIDGET_CLASS, "SetIsEnabled", (4750, row), target=button, bInIsEnabled=(BOOL, eligible),
    ))
    disabled = builder.pure(SYSTEM_CLASS, "MakeLiteralBool", (3900, row - 180), result_type=BOOL, Value=(BOOL, "false"))
    builder.then(player, builder.action(
        WIDGET_CLASS, "SetIsEnabled", (4180, row - 180), target=button, bInIsEnabled=(BOOL, disabled),
    ), "CastFailed")


def build_crafting(builder: MolotovGraph, entry: Pin) -> None:
    row = 13300
    now = game_seconds(builder, (0, row + 220))
    refresh = builder.branch((510, row), builder.at_least(
        (250, row + 220), now, builder.get("CraftRefreshAt", (0, row + 360)),
    ))
    builder.link(entry, refresh["execute"])
    schedule = builder.then(refresh, builder.set("CraftRefreshAt", (780, row), value=builder.math(
        "Add_DoubleDouble", (520, row + 230), now, str(CRAFT_REFRESH_SECONDS),
    )))
    paths = builder.then(schedule, builder.graph.sequence(3, (1050, row)))
    clicked = build_request(builder)
    build_pending_check(builder, paths["then_0"], now, row)
    controller = builder.pure(
        GAMEPLAY_STATICS, "GetPlayerController", (520, row + 3900), result_type=object_type(PLAYER_CONTROLLER),
    )
    track_hovered_item(builder, paths["then_1"], controller, row + 3600)
    build_button_refresh(builder, paths["then_2"], clicked, row + 1050)
