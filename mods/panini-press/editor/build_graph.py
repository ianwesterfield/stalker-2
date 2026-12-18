"""Generate Panini Press's two Event Graphs: the runtime subsystem's here, the options widget's in options_graph."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared" / "zonekit"))

from t3d import (
    BOOL,
    DOUBLE,
    FLOAT,
    INT,
    MATH_CLASS,
    NAME,
    STRING,
    SYSTEM_CLASS,
    Graph,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    link_count,
    object_type,
)

from blueprint_spec import (
    ACTOR_CLASS,
    ACTOR_COMPONENT_CLASS,
    BINOCULARS_FADE_AIM_SETTING,
    BINOCULARS_OFF_AIM_SETTING,
    CAMERA_CLASS,
    CHARACTER_CLASS,
    CHECK_INTERVAL_SECONDS,
    COLLECTION_CLASS,
    ENABLED,
    FADE_STEPS_SETTING,
    GAMEPLAY_CLASS,
    GRAPH_REVISION,
    HANDS_DISTANCE_SETTING,
    HANDS_FOV_OFF_BELOW,
    HANDS_FOV_SETTING,
    MATERIAL_CLASS,
    OPTIONS_CLASS,
    OPTIONS_Z_ORDER,
    PANINI_CVAR,
    PLAYER_CAMERA_MANAGER_CLASS,
    PLAYER_CLASS,
    SETTINGS,
    STRING_CLASS,
    SUBSYSTEM_CLASS,
    TAN_FOV_PARAMETER,
    USER_WIDGET_CLASS,
    VIEW_FADE_FOV_SETTING,
    VIEW_OFF_FOV_SETTING,
    WEIGHT_SETTING,
)
from options_graph import build_options_graph
from widget_graph import nearly_equal, player_controller, player_pawn, pure

PLAYER_PIN = "AsPC"
# Where each part starts down the graph. The settings are read above the tick event, and the
# weight's chain starts level with it.
READ_ROW = -520
FADE_ROW = 700
HANDS_ROW = 2200
OPTIONS_ROW = 4500
CVAR_TOLERANCE = "0.0001"
TAN_FOV_TOLERANCE = "0.00001"


def variable_type(name: str) -> PinType:
    types = {
        "OptionsClass": class_type(OPTIONS_CLASS),
        "Options": object_type(OPTIONS_CLASS),
        "CheckElapsed": DOUBLE,
        "FovCollection": object_type(COLLECTION_CLASS),
        "CameraClass": class_type(CAMERA_CLASS),
        "TanFOVBase": DOUBLE,
        "TanFOVWritten": DOUBLE,
    }
    types.update({setting["id"]: DOUBLE for setting in SETTINGS})
    return types[name]


def ensure_options(builder: GraphBuilder, frame: Node, exec_pin: str, row: int) -> None:
    """Keep one options widget in the viewport.

    This subsystem stops ticking while the game is paused, which is exactly when Options is open.
    A widget keeps ticking then, so the widget adds the rows and holds the values, and this
    graph only has to create it and read from it.
    """
    graph = builder.graph
    exists = builder.then(frame, builder.branch((0, row), builder.is_valid((0, row + 200), builder.get("Options", (-260, row + 200)))), exec_pin)
    create = graph.create_widget(OPTIONS_CLASS, (320, row))
    builder.link(builder.get("OptionsClass", (60, row + 320)), create["Class"])
    builder.link(player_controller(builder, (60, row + 440)), create["OwningPlayer"])
    builder.then(exists, create, "else")
    show = graph.call(
        USER_WIDGET_CLASS, "AddToViewport", (640, row), is_pure=False,
        target_type=object_type(USER_WIDGET_CLASS), inputs={"ZOrder": INT}, defaults={"ZOrder": OPTIONS_Z_ORDER},
    )
    builder.link(create["ReturnValue"], show["self"])
    builder.then(create, show)
    builder.then(show, builder.set("Options", (960, row), value=create["ReturnValue"]))


def read_settings(builder: GraphBuilder, sequence: Node, row: int) -> None:
    graph = builder.graph
    previous = builder.then(sequence, builder.branch(
        (1920, row), builder.is_valid((1920, row + 180), builder.get("Options", (1680, row + 160))),
    ), "then_0")

    for setting_index, setting in enumerate(SETTINGS):
        column = 2460 + setting_index * 320
        value = graph.get_member_variable(OPTIONS_CLASS, setting["id"], DOUBLE, (column - 260, row + 180))
        builder.link(builder.get("Options", (column - 260, row + 280)), value["self"])
        previous = builder.then(previous, builder.set(setting["id"], (column, row), value=value[setting["id"]]))


def is_mod_enabled(builder: GraphBuilder, position) -> Pin:
    column, row = position
    return builder.at_least(position, builder.get(ENABLED, (column - 240, row + 40)), "0.5")


def bounded(builder: GraphBuilder, position, setting: dict, *, minimum: Pin | None = None, maximum: Pin | None = None) -> Pin:
    """The setting's value held within its range, or within a tighter one that another setting gives."""
    column, row = position
    return pure(
        builder, MATH_CLASS, "FClamp", position, DOUBLE,
        Value=(DOUBLE, builder.get(setting["id"], (column - 280, row + 20))),
        min=(DOUBLE, str(setting["min"]) if minimum is None else minimum),
        max=(DOUBLE, str(setting["max"]) if maximum is None else maximum),
    )


def map_range(builder: GraphBuilder, position, value: Pin, source: tuple[Pin, Pin], target: tuple[float, float]) -> Pin:
    """value carried from the source range onto the target range, and held at the target's ends.

    Where the source range is a single point, the engine gives the target's far end from that
    point on and its near end before it.
    """
    return pure(
        builder, MATH_CLASS, "MapRangeClamped", position, DOUBLE,
        Value=(DOUBLE, value), InRangeA=(DOUBLE, source[0]), InRangeB=(DOUBLE, source[1]),
        OutRangeA=(DOUBLE, str(target[0])), OutRangeB=(DOUBLE, str(target[1])),
    )


def view_fade(builder: GraphBuilder, player: Pin, position) -> Pin:
    """How much of the Panini weight the view can take: 1 for a wide view, 0 before it gets narrow.

    The engine's pass divides by zero for a narrow view (see VIEW_OFF_FOV_SETTING), so the weight
    follows the camera's field of view. That is a frame old when this graph ticks, and the
    binoculars cut to their zoom in a single frame. So while they are in hand the weight also
    follows the aim, which climbs for 0.43 seconds before the cut.

    Each bound is a setting held within its range. The end of a fade is the limit that keeps
    clear of the crash, so it also bounds the start: a fade set to start after it ends is a cut
    at the end, never a weight that comes back on.
    """
    column, row = position
    camera_manager = pure(
        builder, GAMEPLAY_CLASS, "GetPlayerCameraManager", (column, row), object_type(PLAYER_CAMERA_MANAGER_CLASS),
        PlayerIndex=(INT, "0"),
    )
    view = pure(builder, PLAYER_CAMERA_MANAGER_CLASS, "GetFOVAngle", (column + 320, row), FLOAT, target=camera_manager)
    off_fov = bounded(builder, (column + 640, row + 180), VIEW_OFF_FOV_SETTING)
    fade_fov = bounded(builder, (column + 640, row + 360), VIEW_FADE_FOV_SETTING, minimum=off_fov)
    by_view = map_range(builder, (column + 960, row), view, (off_fov, fade_fov), (0.0, 1.0))

    aim = pure(builder, CHARACTER_CLASS, "GetAimAlpha", (column + 320, row + 560), FLOAT, target=player)
    off_aim = bounded(builder, (column + 640, row + 740), BINOCULARS_OFF_AIM_SETTING)
    fade_aim = bounded(builder, (column + 640, row + 920), BINOCULARS_FADE_AIM_SETTING, maximum=off_aim)
    by_aim = map_range(builder, (column + 960, row + 560), aim, (fade_aim, off_aim), (1.0, 0.0))
    in_hand = pure(builder, CHARACTER_CLASS, "IsBinocularsInHands", (column + 960, row + 800), BOOL, target=player)
    by_binoculars = pure(
        builder, MATH_CLASS, "SelectFloat", (column + 1280, row + 560), DOUBLE,
        A=(DOUBLE, by_aim), B=(DOUBLE, "1.0"), bPickA=(BOOL, in_hand),
    )

    fade = builder.math("Multiply_DoubleDouble", (column + 1600, row + 280), by_view, by_binoculars)
    steps = bounded(builder, (column + 1280, row + 1000), FADE_STEPS_SETTING)
    step = builder.math("Divide_DoubleDouble", (column + 1600, row + 1000), "1.0", steps)
    return pure(
        builder, MATH_CLASS, "GridSnap_Float", (column + 1920, row + 280), DOUBLE,
        Location=(DOUBLE, fade), GridSize=(DOUBLE, step),
    )


def desired_value(builder: GraphBuilder, setting: dict, row: int, is_applied: Pin) -> Pin:
    """The setting's value within its range, or its off value while the setting is not applied."""
    return pure(
        builder, MATH_CLASS, "SelectFloat", (2080, row + 480), DOUBLE,
        A=(DOUBLE, bounded(builder, (1920, row + 320), setting)), B=(DOUBLE, str(setting["off"])),
        bPickA=(BOOL, is_applied),
    )


def apply_weight(builder: GraphBuilder, previous: Node, exec_pin: str, player: Pin) -> None:
    """Keep the Panini cvar at the slider's weight, eased off as the view narrows."""
    graph = builder.graph
    slider = desired_value(builder, WEIGHT_SETTING, 0, is_mod_enabled(builder, (1920, 600)))
    weight = builder.math("Multiply_DoubleDouble", (2400, 480), slider, view_fade(builder, player, (0, FADE_ROW)))

    current = graph.call(
        SYSTEM_CLASS, "GetConsoleVariableFloatValue", (1920, 0), is_pure=False,
        inputs={"VariableName": STRING}, defaults={"VariableName": PANINI_CVAR},
        outputs={"ReturnValue": FLOAT},
    )
    builder.then(previous, current, exec_pin)
    # Compare against the live cvar so a renderer reset is repaired even when the slider has not moved.
    matches = nearly_equal(builder, (2240, 320), weight, current["ReturnValue"], CVAR_TOLERANCE)
    check = builder.then(current, builder.branch((2560, 0), matches))

    value_text = graph.call(
        STRING_CLASS, "Conv_DoubleToString", (2240, 680), is_pure=True,
        inputs={"InDouble": DOUBLE}, outputs={"ReturnValue": STRING},
    )
    builder.link(weight, value_text["InDouble"])
    command = graph.call(
        STRING_CLASS, "Concat_StrStr", (2560, 640), is_pure=True,
        inputs={"A": STRING, "B": STRING}, defaults={"A": f"{PANINI_CVAR} "},
        outputs={"ReturnValue": STRING},
    )
    builder.link(value_text["ReturnValue"], command["B"])

    apply = graph.call(
        SYSTEM_CLASS, "ExecuteConsoleCommand", (2880, 0), is_pure=False,
        inputs={"Command": STRING},
    )
    builder.link(command["ReturnValue"], apply["Command"])
    builder.then(check, apply, "else")


def apply_hands_distance(builder: GraphBuilder, previous: Node, exec_pin: str, row: int) -> None:
    """TanFOV = the game's own TanFOV x Hands distance, without compounding.

    TanFOVWritten is the value this graph last left in the collection, whether it wrote it or
    found it there. Any other live value means the game set a new base (aiming, FOV setting
    changed, new world), so it is re-captured before multiplying.
    """
    graph = builder.graph
    collection = builder.get("FovCollection", (1680, row + 160))
    current = graph.call(
        MATERIAL_CLASS, "GetScalarParameterValue", (1920, row), is_pure=False,
        inputs={"Collection": object_type(COLLECTION_CLASS), "ParameterName": NAME},
        defaults={"ParameterName": TAN_FOV_PARAMETER}, outputs={"ReturnValue": FLOAT},
    )
    builder.link(collection, current["Collection"])
    builder.then(previous, current, exec_pin)

    ours = nearly_equal(
        builder, (2240, row + 320), current["ReturnValue"], builder.get("TanFOVWritten", (1920, row + 400)), TAN_FOV_TOLERANCE,
    )
    check_base = builder.then(current, builder.branch((2240, row), ours))
    capture = builder.then(check_base, builder.set("TanFOVBase", (2560, row + 160), value=current["ReturnValue"]), "else")
    # Remembered even when nothing gets written, or the game returning to an earlier value would pass for the mod's own.
    remember = builder.then(capture, builder.set("TanFOVWritten", (2560, row + 300), value=current["ReturnValue"]))

    is_applied = is_mod_enabled(builder, (1920, row + 960))
    desired = builder.math(
        "Multiply_DoubleDouble", (2560, row + 480),
        builder.get("TanFOVBase", (2300, row + 520)), desired_value(builder, HANDS_DISTANCE_SETTING, row + 400, is_applied),
    )
    matches = nearly_equal(builder, (2880, row + 320), current["ReturnValue"], desired, TAN_FOV_TOLERANCE)
    check_desired = builder.branch((2880, row), matches)
    builder.then(check_base, check_desired)
    builder.then(remember, check_desired)

    write = graph.call(
        MATERIAL_CLASS, "SetScalarParameterValue", (3200, row), is_pure=False,
        inputs={"Collection": object_type(COLLECTION_CLASS), "ParameterName": NAME, "ParameterValue": FLOAT},
        defaults={"ParameterName": TAN_FOV_PARAMETER},
    )
    builder.link(builder.get("FovCollection", (2960, row + 160)), write["Collection"])
    builder.link(desired, write["ParameterValue"])
    builder.then(check_desired, write, "else")
    builder.then(write, builder.set("TanFOVWritten", (3520, row), value=desired))


def apply_hands_fov(builder: GraphBuilder, sequence: Node, sequence_pin: str, row: int) -> None:
    """Enable the player camera's own first-person FOV at the slider value, or disable it at 0."""
    graph = builder.graph
    pawn = player_pawn(builder, (1680, row + 200))
    # GetComponentByClass's output takes the class variable's type, so no cast is needed.
    camera = graph.call(
        ACTOR_CLASS, "GetComponentByClass", (1920, row + 200), is_pure=True,
        target_type=object_type(ACTOR_CLASS), inputs={"ComponentClass": class_type(ACTOR_COMPONENT_CLASS)},
        outputs={"ReturnValue": object_type(CAMERA_CLASS)},
    )
    builder.link(pawn, camera["self"])
    builder.link(builder.get("CameraClass", (1680, row + 320)), camera["ComponentClass"])

    is_applied = is_mod_enabled(builder, (1920, row + 960))
    value = desired_value(builder, HANDS_FOV_SETTING, row + 400, is_applied)
    enabled = builder.at_least((2240, row + 480), value, str(HANDS_FOV_OFF_BELOW))
    enable = graph.call(
        CAMERA_CLASS, "SetEnableFirstPersonFieldOfView", (2240, row), is_pure=False,
        target_type=object_type(CAMERA_CLASS), inputs={"bInEnableFirstPersonFieldOfView": BOOL},
    )
    builder.link(camera["ReturnValue"], enable["self"])
    builder.link(enabled, enable["bInEnableFirstPersonFieldOfView"])
    builder.then(sequence, enable, sequence_pin)

    when_enabled = builder.then(enable, builder.branch((2560, row), enabled))
    set_fov = graph.call(
        CAMERA_CLASS, "SetFirstPersonFieldOfView", (2880, row), is_pure=False,
        target_type=object_type(CAMERA_CLASS), inputs={"InFirstPersonFieldOfView": FLOAT},
    )
    builder.link(camera["ReturnValue"], set_fov["self"])
    builder.link(value, set_fov["InFirstPersonFieldOfView"])
    builder.then(when_enabled, set_fov)


def in_game_cast(builder: GraphBuilder, previous: Node, exec_pin: str, position) -> Node:
    """Continue only while the player pawn is the game's PC (not in menus or loading)."""
    pawn = player_pawn(builder, (position[0] - 320, position[1] + 200))
    cast = builder.then(previous, builder.graph.cast(PLAYER_CLASS, PLAYER_PIN, position), exec_pin)
    builder.link(pawn, cast["Object"])
    return cast


def build_graph() -> Graph:
    builder = GraphBuilder(variable_type)
    graph = builder.graph
    graph.comment(GRAPH_REVISION, (-340, READ_ROW - 320), (900, 120))

    tick = graph.event(SUBSYSTEM_CLASS, "OnTick", {"DeltaTime": FLOAT}, (0, 0))
    frame = builder.then(tick, graph.sequence(3, (-80, -280)))
    ensure_options(builder, frame, "then_2", OPTIONS_ROW)
    # The weight has to follow the view frame by frame. Aiming, binoculars and item use also make
    # the game rewrite TanFOV; repairing it every frame instead of every check interval keeps
    # the hands from visibly snapping back to vanilla.
    every_frame_in_game = in_game_cast(builder, frame, "then_0", (1280, HANDS_ROW - 200))
    every_frame = builder.then(every_frame_in_game, graph.sequence(2, (1600, HANDS_ROW - 200)))
    apply_weight(builder, every_frame, "then_0", every_frame_in_game[PLAYER_PIN])
    apply_hands_distance(builder, every_frame, "then_1", HANDS_ROW)

    elapsed = builder.math("Add_DoubleDouble", (0, 200), builder.get("CheckElapsed", (-220, 280)), tick["DeltaTime"])
    count = builder.then(frame, builder.set("CheckElapsed", (320, 0), value=elapsed), "then_1")
    is_due = builder.at_least((320, 220), count["Output_Get"], str(CHECK_INTERVAL_SECONDS))
    due = builder.then(count, builder.branch((640, 0), is_due))
    reset = builder.then(due, builder.set("CheckElapsed", (960, 0), literal="0.0"))

    in_game = in_game_cast(builder, reset, "then", (1280, READ_ROW))
    sequence = builder.then(in_game, graph.sequence(2, (1600, READ_ROW)))
    read_settings(builder, sequence, READ_ROW)
    apply_hands_fov(builder, sequence, "then_1", HANDS_ROW + 1100)

    return graph


def write_graph(graph: Graph, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(graph.render(), encoding="utf-8")
    print(f"GRAPH_T3D nodes={len(graph.nodes)} links={link_count(graph)} fingerprint={graph.fingerprint()} -> {path}")


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_graph.py <runtime.t3d> <options.t3d>")

    runtime_path, options_path = map(Path, sys.argv[1:])
    write_graph(build_graph(), runtime_path)
    write_graph(build_options_graph(), options_path)


if __name__ == "__main__":
    main()
