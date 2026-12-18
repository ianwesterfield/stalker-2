"""Builds the BP_HolsteredDetector Event Graph as paste-ready T3D.

Usage: python build_graph.py <runtime.t3d> <options.t3d>

The second output is the WBP_HolsteredDetector_Options graph from the shared options generator: the
mod's own tab in the game's Options screen, which holds and saves the settings.

Behaviour (runs on ModWorldSubsystem.OnTick):
  * Keep one options widget in the viewport, including on the title screen.
  * In a level, copy the settings (Enabled, key choices, beep volume) from that widget, each held
    within its row's range, since the settings file can hold anything.
  * While the detector is drawn, remember its SID. The leave-open key (Mouse 5 by default) requests
    a "leave open" stow and asks the game to put the detector away (EquipDetector, then
    EquipLastHeldItem as fallback). The same key draws the detector again while holstered.
  * When the detector leaves the hands, it stays open only if that stow was requested, or if the
    gamepad modifier (D-pad Down by default) is held while the vanilla detector button stows it.
    A normal stow closes it exactly like vanilla.
  * While open and holstered, scan for the nearest unattached Artifact within the detector's work
    radius every 0.25 s and play the detector's own signal sound and pitch curve. The beep interval
    is our own (the handheld rate is native): 0.5 s at the radius edge down to 0.1 s on top.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared" / "zonekit"))

from options_graph import build_options_graph
from t3d import (
    BOOL,
    DOUBLE,
    FLOAT,
    INSTANCED_STRUCT,
    INT,
    STRING,
    Graph,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    link_count,
    object_type,
    struct_type,
)
from widget_graph import player_controller, pure

from blueprint_spec import (
    ACTOR_CLASS,
    AK_EVENT_CLASS,
    ARTIFACT_SCAN_INTERVAL_SECONDS,
    BEEP_INTERVAL_FAR_SECONDS,
    BEEP_INTERVAL_NEAR_SECONDS,
    CURVE_FLOAT_CLASS,
    DANGER_RTPC_NAME,
    DETECTORS,
    GRAPH_REVISION,
    OPTIONS_CLASS,
    OPTIONS_Z_ORDER,
    SAVE_STRUCT,
    SAVE_STRUCT_FIELD,
    SETTINGS,
    STOW_FALLBACK_SECONDS,
    STOW_REQUEST_TIMEOUT_SECONDS,
    SUBSYSTEM_PARENT_CLASS,
    TOGGLE,
    USER_WIDGET_CLASS,
    VARIABLES,
)

AK_GAME_OBJECT_CLASS = "/Script/AkAudio.AkGameObject"
AK_STATICS_CLASS = "/Script/AkAudio.AkGameplayStatics"
GAMEPLAY_STATICS_CLASS = "/Script/Engine.GameplayStatics"
ITEM_IN_HANDS_STRUCT = "/Script/Stalker2.PlayerItemInHandsData"
MATH_CLASS = "/Script/Engine.KismetMathLibrary"
MEDIATOR_CLASS = "/Script/Stalker2.CppMediator"
OBJ_CLASS = "/Script/Stalker2.Obj"
PC_CLASS = "/Script/Stalker2.PC"
PLAYER_CONTROLLER_CLASS = "/Script/Engine.PlayerController"
SCENE_COMPONENT_CLASS = "/Script/Engine.SceneComponent"
STRING_CLASS = "/Script/Engine.KismetStringLibrary"

KEY = struct_type("/Script/InputCore.Key")
VECTOR = struct_type("/Script/CoreUObject.Vector")
# K2Node_DynamicCast names its output "As" + the class display name (FName::NameToDisplayString).
OPTIONS_CAST_PIN = "AsWBP Holstered Detector Options"


def variable_type(variable_name: str) -> PinType:
    kind, class_path = VARIABLES[variable_name]
    basic_types = {"bool": BOOL, "double": DOUBLE, "int": INT, "string": STRING, "key_array": KEY.as_array()}

    if kind == "class":
        return class_type(class_path)

    return basic_types.get(kind) or object_type(class_path)


class DetectorGraph(GraphBuilder):
    """The shared graph vocabulary plus the detector's player, key and curve reads."""

    def __init__(self) -> None:
        super().__init__(variable_type)

    def is_detector_in_hands(self, position) -> Pin:
        node = self.graph.call(
            OBJ_CLASS, "IsDetectorInHands", position, is_pure=True,
            target_type=object_type(OBJ_CLASS), outputs={"ReturnValue": BOOL},
        )
        self.link(self.get("Player", (position[0] - 220, position[1])), node["self"])
        return node["ReturnValue"]

    def key_check(self, function_name: str, key: Pin, position) -> Pin:
        node = self.graph.call(
            PLAYER_CONTROLLER_CLASS, function_name, position, is_pure=True,
            target_type=object_type(PLAYER_CONTROLLER_CLASS), inputs={"Key": KEY}, outputs={"ReturnValue": BOOL},
        )
        self.link(self.get("PlayerController", (position[0] - 260, position[1])), node["self"])
        self.link(key, node["Key"])
        return node["ReturnValue"]

    def chosen_key(self, key_table: str, choice: str, position) -> Pin:
        """The FKey picked on the Options tab: the choice index into the key table set on the class defaults."""
        node = self.graph.get_array_item(KEY, position)
        self.link(self.get(key_table, (position[0] - 260, position[1])), node["Array"])
        self.link(self.get(choice, (position[0] - 260, position[1] + 80)), node["Dimension 1"])
        return node["Output"]

    def player_call(self, owner_class: str, function_name: str, position) -> Node:
        node = self.graph.call(owner_class, function_name, position, is_pure=False, target_type=object_type(owner_class))
        self.link(self.get("Player", (position[0], position[1] + 160)), node["self"])
        return node

    def curve_value(self, curve_variable: str, position) -> Pin:
        node = self.graph.call(
            CURVE_FLOAT_CLASS, "GetFloatValue", position, is_pure=True,
            target_type=object_type(CURVE_FLOAT_CLASS), inputs={"InTime": FLOAT}, outputs={"ReturnValue": FLOAT},
        )
        self.link(self.get(curve_variable, (position[0] - 260, position[1])), node["self"])
        self.link(self.get("Proximity", (position[0] - 260, position[1] + 60)), node["InTime"])
        return node["ReturnValue"]

    def player_location(self, position) -> Pin:
        node = self.graph.call(
            ACTOR_CLASS, "K2_GetActorLocation", position, is_pure=True,
            target_type=object_type(ACTOR_CLASS), outputs={"ReturnValue": VECTOR},
        )
        self.link(self.get("Player", (position[0] - 220, position[1])), node["self"])
        return node["ReturnValue"]


def build_tick_preamble(builder: DetectorGraph) -> Node:
    """Keep the options widget alive, then, only with a player pawn, run the detector each tick."""
    graph = builder.graph
    tick = graph.event(SUBSYSTEM_PARENT_CLASS, "OnTick", {"DeltaTime": FLOAT}, (-640, 0))
    tick_sequence = builder.then(tick, graph.sequence(2, (-320, 0)))
    ensure_options(builder, tick_sequence)

    pawn = graph.call(
        GAMEPLAY_STATICS_CLASS, "GetPlayerPawn", (0, 200), is_pure=True,
        inputs={"PlayerIndex": INT}, defaults={"PlayerIndex": "0"},
        outputs={"ReturnValue": object_type("/Script/Engine.Pawn")},
    )
    cast = builder.then(tick_sequence, graph.cast(PC_CLASS, "AsPC", (320, 0)), "then_1")
    builder.link(pawn["ReturnValue"], cast["Object"])

    set_player = builder.then(cast, builder.set("Player", (640, 0), value=cast["AsPC"]))

    controller = graph.call(
        GAMEPLAY_STATICS_CLASS, "GetPlayerController", (640, 200), is_pure=True,
        inputs={"PlayerIndex": INT}, defaults={"PlayerIndex": "0"},
        outputs={"ReturnValue": object_type(PLAYER_CONTROLLER_CLASS)},
    )
    previous = builder.then(set_player, builder.set("PlayerController", (960, 0), value=controller["ReturnValue"]))

    for timer_index, timer_name in enumerate(["ScanTimer", "BeepTimer", "StowRequestAge"]):
        column = 1280 + timer_index * 320
        elapsed = builder.math("Add_DoubleDouble", (column, 200), builder.get(timer_name, (column, 320)), tick["DeltaTime"])
        previous = builder.then(previous, builder.set(timer_name, (column, 0), value=elapsed))

    return builder.then(previous, graph.sequence(5, (2240, 0)))


def ensure_options(builder: DetectorGraph, sequence: Node) -> None:
    """Keep the mod's options widget alive; it continues ticking while the game is paused."""
    graph = builder.graph
    row = -1600
    has_options = builder.then(
        sequence, builder.branch(
            (0, row),
            builder.is_valid((0, row + 200), builder.get("Options", (-260, row + 200))),
        ), "then_0",
    )
    create = graph.create_widget(USER_WIDGET_CLASS, (320, row + 500))
    builder.link(builder.get("OptionsClass", (0, row + 720)), create["Class"])
    builder.link(player_controller(builder, (0, row + 840)), create["OwningPlayer"])
    builder.then(has_options, create, "else")

    # Zone Kit rebuilds the return pin from OptionsClass, whose base type is UserWidget.
    options = builder.then(create, graph.cast(OPTIONS_CLASS, OPTIONS_CAST_PIN, (640, row + 500)))
    builder.link(create["ReturnValue"], options["Object"])
    add_to_viewport = graph.call(
        USER_WIDGET_CLASS, "AddToViewport", (960, row + 500), is_pure=False,
        target_type=object_type(USER_WIDGET_CLASS), inputs={"ZOrder": INT},
        defaults={"ZOrder": OPTIONS_Z_ORDER},
    )
    builder.link(options[OPTIONS_CAST_PIN], add_to_viewport["self"])
    builder.then(options, add_to_viewport)
    builder.then(add_to_viewport, builder.set("Options", (1280, row + 500), value=options[OPTIONS_CAST_PIN]))


def build_settings_refresh(builder: DetectorGraph, sequence: Node) -> None:
    """Copy the options widget's values, each held within its range, into the subsystem's typed settings."""
    graph = builder.graph
    row = -800
    has_options = builder.then(
        sequence, builder.branch(
            (0, row),
            builder.is_valid((0, row + 200), builder.get("Options", (-260, row + 200))),
        ), "then_0",
    )
    previous = has_options

    for setting_index, setting in enumerate(SETTINGS):
        x = 700 + setting_index * 1040
        value = graph.get_member_variable(OPTIONS_CLASS, setting["id"], DOUBLE, (x, row + 200))
        builder.link(builder.get("Options", (x - 280, row + 360)), value["self"])
        bounded = pure(
            builder, MATH_CLASS, "FClamp", (x + 280, row + 200), DOUBLE,
            Value=(DOUBLE, value[setting["id"]]), Min=(DOUBLE, str(setting["min"])), Max=(DOUBLE, str(setting["max"])),
        )

        if setting["format"] == TOGGLE:
            converted = builder.at_least((x + 560, row + 200), bounded, "0.5")
        else:
            converted = pure(builder, MATH_CLASS, "Round", (x + 560, row + 200), INT, A=(DOUBLE, bounded))

        previous = builder.then(previous, builder.set(setting["id"], (x + 840, row), value=converted))


def build_stow_tracking(builder: DetectorGraph, sequence: Node) -> None:
    graph = builder.graph
    row = 600

    in_hands = builder.branch((0, row), builder.is_detector_in_hands((-300, row + 160)))
    builder.link(sequence["then_1"], in_hands["execute"])

    # Drawn: remember which detector this is, and handle the leave-open hotkey.
    item_data = graph.call(
        MEDIATOR_CLASS, "GetPlayerItemInHandsData", (320, row), is_pure=False,
        outputs={"ReturnValue": struct_type(ITEM_IN_HANDS_STRUCT)},
    )
    builder.then(in_hands, item_data)
    hands = graph.break_struct(
        ITEM_IN_HANDS_STRUCT, "PlayerItemInHandsData", {"SupportHandItemPrototypeID": STRING}, (320, row + 200)
    )
    builder.link(item_data["ReturnValue"], hands["PlayerItemInHandsData"])
    remember_sid = builder.then(item_data, builder.set("EquippedSid", (700, row), value=hands["SupportHandItemPrototypeID"]))

    is_hotkey_pressed = builder.both(
        (1020, row + 180),
        builder.get("Enabled", (780, row + 140)),
        builder.key_check(
            "WasInputKeyJustPressed", builder.chosen_key("LeaveOpenKeys", "LeaveOpenKey", (520, row + 260)), (780, row + 260)
        ),
    )
    hotkey = builder.branch((1020, row), is_hotkey_pressed)
    builder.then(remember_sid, hotkey)

    request = builder.then(hotkey, builder.set("IsStowRequested", (1340, row), literal="true"))
    request = builder.then(request, builder.set("StowRequestAge", (1660, row), literal="0.0"))
    request = builder.then(request, builder.set("IsStowFallbackUsed", (1980, row), literal="false"))
    builder.then(request, builder.player_call(OBJ_CLASS, "EquipDetector", (2300, row)))

    is_fallback_due = builder.both(
        (1340, row + 420),
        builder.get("IsStowRequested", (1040, row + 380)),
        builder.both(
            (1180, row + 480),
            builder.negate((1040, row + 460), builder.get("IsStowFallbackUsed", (820, row + 460))),
            builder.at_least((1040, row + 540), builder.get("StowRequestAge", (820, row + 540)), str(STOW_FALLBACK_SECONDS)),
        ),
    )
    fallback = builder.branch((1340, row + 300), is_fallback_due)
    builder.then(hotkey, fallback, "else")
    use_fallback = builder.then(fallback, builder.set("IsStowFallbackUsed", (1660, row + 300), literal="true"))
    builder.then(use_fallback, builder.player_call(PC_CLASS, "EquipLastHeldItem", (1980, row + 300)))

    is_request_stale = builder.at_least(
        (1660, row + 640), builder.get("StowRequestAge", (1400, row + 640)), str(STOW_REQUEST_TIMEOUT_SECONDS)
    )
    expire = builder.branch((1660, row + 480), is_request_stale)
    builder.then(fallback, expire, "else")
    builder.then(expire, builder.set("IsStowRequested", (1980, row + 480), literal="false"))

    # Holstered: on the frame it left the hands, decide whether this stow keeps it open.
    left_hands = builder.branch((320, row + 800), builder.get("WasInHands", (100, row + 960)))
    builder.then(in_hands, left_hands, "else")
    keep_open = builder.both(
        (860, row + 1000),
        builder.get("Enabled", (640, row + 940)),
        builder.either(
            (640, row + 1000),
            builder.get("IsStowRequested", (400, row + 960)),
            builder.key_check(
                "IsInputKeyDown",
                builder.chosen_key("GamepadModifierKeys", "GamepadModifier", (140, row + 1060)),
                (400, row + 1060),
            ),
        ),
    )
    decide = builder.then(left_hands, builder.set("IsLeftOpen", (640, row + 800), value=keep_open))
    builder.then(decide, builder.set("IsStowRequested", (960, row + 800), literal="false"))

    # Do not reverse a stow on the frame the detector first leaves the hands.
    redraw = builder.branch((1340, row + 1000), is_hotkey_pressed)
    builder.then(left_hands, redraw, "else")
    builder.then(redraw, builder.player_call(OBJ_CLASS, "EquipDetector", (1660, row + 1000)))

    remember_hands = builder.set("WasInHands", (0, row + 1300), value=builder.is_detector_in_hands((-300, row + 1460)))
    builder.link(sequence["then_2"], remember_hands["execute"])


def build_artifact_scan(builder: DetectorGraph, sequence: Node) -> None:
    graph = builder.graph
    row = 2300

    is_active = builder.both(
        (-300, row + 160),
        builder.both((-460, row + 100), builder.get("Enabled", (-700, row + 60)), builder.get("IsLeftOpen", (-700, row + 120))),
        builder.negate((-460, row + 220), builder.get("WasInHands", (-700, row + 220))),
    )
    active = builder.branch((0, row), is_active)
    builder.link(sequence["then_3"], active["execute"])
    builder.then(active, builder.set("Proximity", (320, row + 300), literal="0.0"), "else")

    is_scan_due = builder.at_least((320, row + 160), builder.get("ScanTimer", (100, row + 160)), str(ARTIFACT_SCAN_INTERVAL_SECONDS))
    scan_due = builder.then(active, builder.branch((320, row), is_scan_due))
    reset_scan = builder.then(scan_due, builder.set("ScanTimer", (640, row), literal="0.0"))

    detector_switch = graph.switch_string([detector.sid for detector in DETECTORS], (960, row))
    builder.then(reset_scan, detector_switch)
    builder.link(builder.get("EquippedSid", (700, row + 160)), detector_switch["Selection"])
    builder.then(detector_switch, builder.set("Proximity", (1280, row + 1100), literal="0.0"), "Default")

    start_nearest = builder.set("NearestDistance", (2600, row), value=builder.get("WorkRadius", (2400, row + 160)))

    for detector_index, detector in enumerate(DETECTORS):
        case_row = row + detector_index * 260
        step = builder.set("WorkRadius", (1280, case_row), literal=str(detector.work_radius_cm))
        builder.link(detector_switch[detector.sid], step["execute"])
        asset_sources = dict(zip(("BeepEvent", "PitchCurve"), detector.asset_variables))

        for column, (active_variable, source_variable) in enumerate(asset_sources.items(), start=1):
            column_x = 1280 + column * 280
            source = builder.get(source_variable, (column_x - 40, case_row + 140))
            step = builder.then(step, builder.set(active_variable, (column_x, case_row), value=source))

        builder.then(step, start_nearest)

    artifacts = graph.call(
        GAMEPLAY_STATICS_CLASS, "GetAllActorsOfClass", (2920, row), is_pure=False,
        inputs={"ActorClass": class_type(ACTOR_CLASS)}, outputs={"OutActors": object_type(ACTOR_CLASS, is_array=True)},
    )
    builder.then(start_nearest, artifacts)
    builder.link(builder.get("ArtifactClass", (2700, row + 200)), artifacts["ActorClass"])
    each_artifact = graph.for_each(object_type(ACTOR_CLASS), (3240, row))
    builder.graph.link(artifacts["then"], each_artifact["Exec"])
    builder.link(artifacts["OutActors"], each_artifact["Array"])
    artifact = each_artifact["Array Element"]

    # Artifacts attached to something (carried, socketed) are not lying in the world.
    attach_parent = graph.call(
        ACTOR_CLASS, "GetAttachParentActor", (3240, row + 400), is_pure=True,
        target_type=object_type(ACTOR_CLASS), outputs={"ReturnValue": object_type(ACTOR_CLASS)},
    )
    builder.link(artifact, attach_parent["self"])
    distance = graph.call(
        ACTOR_CLASS, "GetDistanceTo", (3240, row + 560), is_pure=True,
        target_type=object_type(ACTOR_CLASS), inputs={"OtherActor": object_type(ACTOR_CLASS)},
        outputs={"ReturnValue": FLOAT},
    )
    builder.link(artifact, distance["self"])
    builder.link(builder.get("Player", (3000, row + 640)), distance["OtherActor"])

    is_closer = builder.both(
        (3860, row + 400),
        builder.negate((3640, row + 400), builder.is_valid((3500, row + 400), attach_parent["ReturnValue"])),
        builder.math(
            "Less_DoubleDouble", (3640, row + 560), distance["ReturnValue"],
            builder.get("NearestDistance", (3400, row + 700)), DOUBLE, BOOL,
        ),
    )
    closer = builder.branch((3860, row), is_closer)
    builder.graph.link(each_artifact["LoopBody"], closer["execute"])
    builder.then(closer, builder.set("NearestDistance", (4180, row), value=distance["ReturnValue"]))

    # Proximity is the curves' input: 0 at the edge of the work radius, 1 on top of the artifact.
    share_of_radius = builder.math(
        "Divide_DoubleDouble", (3500, row + 1000),
        builder.get("NearestDistance", (3240, row + 960)), builder.get("WorkRadius", (3240, row + 1040)),
    )
    closeness = builder.math("FMax", (3940, row + 1000), builder.math("Subtract_DoubleDouble", (3720, row + 1000), "1.0", share_of_radius), "0.0")
    set_proximity = builder.set("Proximity", (4180, row + 800), value=closeness)
    builder.graph.link(each_artifact["Completed"], set_proximity["execute"])


def build_beeper(builder: DetectorGraph, sequence: Node) -> None:
    graph = builder.graph
    row = 4000

    in_range = builder.branch(
        (0, row),
        builder.math("Greater_DoubleDouble", (-260, row + 160), builder.get("Proximity", (-500, row + 160)), "0.0", DOUBLE, BOOL),
    )
    builder.link(sequence["then_4"], in_range["execute"])

    # Proximity is 1 - distance / work radius, so the interval follows the metres to the artifact.
    interval_lerp = graph.call(
        MATH_CLASS, "Lerp", (560, row + 300), is_pure=True,
        inputs={"A": DOUBLE, "B": DOUBLE, "Alpha": DOUBLE}, outputs={"ReturnValue": DOUBLE},
        defaults={"A": str(BEEP_INTERVAL_FAR_SECONDS), "B": str(BEEP_INTERVAL_NEAR_SECONDS)},
    )
    builder.link(builder.get("Proximity", (320, row + 380)), interval_lerp["Alpha"])
    beep_interval = interval_lerp["ReturnValue"]
    beep_due = builder.then(
        in_range, builder.branch((960, row), builder.at_least((960, row + 160), builder.get("BeepTimer", (760, row + 120)), beep_interval))
    )
    reset_beep = builder.then(beep_due, builder.set("BeepTimer", (1280, row), literal="0.0"))
    has_component = builder.then(
        reset_beep, builder.branch((1600, row), builder.is_valid((1400, row + 160), builder.get("BeepComponent", (1200, row + 160))))
    )

    # A dedicated emitter keeps the danger RTPC off the player's own Ak component (vanilla anomaly beeps).
    # A pasted "false" literal is dropped (the declared default, AutoDestroy=true, would win), so feed it from NOT(true).
    spawn = graph.call(
        AK_STATICS_CLASS, "SpawnAkComponentAtLocation", (1920, row + 300), is_pure=False,
        inputs={"AkEvent": object_type(AK_EVENT_CLASS), "Location": VECTOR, "AutoPost": BOOL, "AutoDestroy": BOOL},
        outputs={"ReturnValue": object_type("/Script/AkAudio.AkComponent")},
    )
    builder.then(has_component, spawn, "else")
    never = builder.math("Not_PreBool", (1700, row + 620), "true", None, BOOL, BOOL)
    builder.link(never, spawn["AutoPost"])
    builder.link(never, spawn["AutoDestroy"])
    builder.link(builder.get("BeepEvent", (1700, row + 460)), spawn["AkEvent"])
    builder.link(builder.player_location((1700, row + 540)), spawn["Location"])
    keep_component = builder.then(spawn, builder.set("BeepComponent", (2240, row + 300), value=spawn["ReturnValue"]))

    move = graph.call(
        SCENE_COMPONENT_CLASS, "K2_SetWorldLocation", (2560, row), is_pure=False,
        target_type=object_type(SCENE_COMPONENT_CLASS),
        inputs={"NewLocation": VECTOR, "bSweep": BOOL, "bTeleport": BOOL},
        defaults={"bSweep": "false", "bTeleport": "true"},
    )
    builder.then(has_component, move)
    builder.then(keep_component, move)
    builder.link(builder.get("BeepComponent", (2300, row + 160)), move["self"])
    builder.link(builder.player_location((2300, row + 240)), move["NewLocation"])

    set_rtpc = graph.call(
        AK_GAME_OBJECT_CLASS, "SetRTPCValue", (2900, row), is_pure=False,
        target_type=object_type(AK_GAME_OBJECT_CLASS),
        inputs={"Value": FLOAT, "InterpolationTimeMs": INT, "RTPC": STRING},
        defaults={"InterpolationTimeMs": "0", "RTPC": DANGER_RTPC_NAME},
    )
    builder.then(move, set_rtpc)
    builder.link(builder.get("BeepComponent", (2660, row + 200)), set_rtpc["self"])
    builder.link(builder.curve_value("PitchCurve", (2660, row + 300)), set_rtpc["Value"])

    volume = graph.call(
        "/Script/AkAudio.AkComponent", "SetOutputBusVolume", (3240, row), is_pure=False,
        target_type=object_type("/Script/AkAudio.AkComponent"), inputs={"BusVolume": FLOAT},
    )
    builder.then(set_rtpc, volume)
    builder.link(builder.get("BeepComponent", (3000, row + 200)), volume["self"])
    volume_percent = graph.call(
        MATH_CLASS, "Conv_IntToDouble", (2900, row + 400), is_pure=True,
        inputs={"InInt": INT}, outputs={"ReturnValue": DOUBLE},
    )
    builder.link(builder.get("BeepVolume", (2700, row + 400)), volume_percent["InInt"])
    builder.link(builder.math("Divide_DoubleDouble", (3100, row + 400), volume_percent["ReturnValue"], "100.0"), volume["BusVolume"])

    post = graph.call(
        AK_GAME_OBJECT_CLASS, "PostAkEvent", (3560, row), is_pure=False,
        target_type=object_type(AK_GAME_OBJECT_CLASS),
        inputs={"AkEvent": object_type(AK_EVENT_CLASS)},
    )
    builder.then(volume, post)
    builder.link(builder.get("BeepComponent", (3320, row + 200)), post["self"])
    builder.link(builder.get("BeepEvent", (3320, row + 280)), post["AkEvent"])


def build_save_hooks(builder: DetectorGraph) -> None:
    """Keep a holstered-open detector open across saves; any other state loads as vanilla (closed)."""
    graph = builder.graph
    row = 5000
    save_type = struct_type(SAVE_STRUCT)
    save_struct_name = SAVE_STRUCT.rsplit(".", 1)[-1]

    save_requested = graph.event(SUBSYSTEM_PARENT_CLASS, "OnSaveDataRequested", {}, (0, row))
    is_holstered_open = builder.both(
        (0, row + 300),
        builder.get("IsLeftOpen", (-260, row + 260)),
        builder.negate((-260, row + 340), builder.get("WasInHands", (-500, row + 340))),
    )
    saved_sid = graph.call(
        MATH_CLASS, "SelectString", (260, row + 200), is_pure=True,
        inputs={"A": STRING, "B": STRING, "bPickA": BOOL}, defaults={"B": ""}, outputs={"ReturnValue": STRING},
    )
    builder.link(builder.get("EquippedSid", (0, row + 160)), saved_sid["A"])
    builder.link(is_holstered_open, saved_sid["bPickA"])
    save_value = graph.make_struct(SAVE_STRUCT, save_struct_name, {SAVE_STRUCT_FIELD: STRING}, (560, row + 200))
    builder.link(saved_sid["ReturnValue"], save_value[SAVE_STRUCT_FIELD])
    wrap = builder.then(save_requested, graph.instanced_struct("MakeInstancedStruct", save_type, (560, row)))
    builder.link(save_value[save_struct_name], wrap["Value"])
    store = graph.call(
        SUBSYSTEM_PARENT_CLASS, "SetDataForSave", (900, row), is_pure=False,
        inputs={"SaveData": struct_type(INSTANCED_STRUCT)}, outputs={"ReturnValue": BOOL},
    )
    builder.then(wrap, store)
    builder.link(wrap["ReturnValue"], store["SaveData"])

    load_row = row + 600
    save_loaded = graph.event(
        SUBSYSTEM_PARENT_CLASS, "OnSaveDataLoaded", {"SaveData": struct_type(INSTANCED_STRUCT)}, (0, load_row)
    )
    unwrap = builder.then(save_loaded, graph.instanced_struct("GetInstancedStructValue", save_type, (320, load_row)))
    builder.link(save_loaded["SaveData"], unwrap["InstancedStruct"])
    loaded_value = graph.break_struct(SAVE_STRUCT, save_struct_name, {SAVE_STRUCT_FIELD: STRING}, (320, load_row + 260))
    builder.link(unwrap["Value"], loaded_value[save_struct_name])
    is_empty = graph.call(
        STRING_CLASS, "IsEmpty", (600, load_row + 260), is_pure=True,
        inputs={"InString": STRING}, outputs={"ReturnValue": BOOL},
    )
    builder.link(loaded_value[SAVE_STRUCT_FIELD], is_empty["InString"])
    has_sid = builder.branch((700, load_row), builder.negate((860, load_row + 260), is_empty["ReturnValue"]))
    builder.then(unwrap, has_sid, "Valid")
    restore_sid = builder.then(has_sid, builder.set("EquippedSid", (1020, load_row), value=loaded_value[SAVE_STRUCT_FIELD]))
    builder.then(restore_sid, builder.set("IsLeftOpen", (1340, load_row), literal="true"))


def build_graph() -> Graph:
    builder = DetectorGraph()
    builder.graph.comment(GRAPH_REVISION, (-400, -1000), (600, 120))
    sequence = build_tick_preamble(builder)
    build_settings_refresh(builder, sequence)
    build_stow_tracking(builder, sequence)
    build_artifact_scan(builder, sequence)
    build_beeper(builder, sequence)
    build_save_hooks(builder)
    return builder.graph


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_graph.py <runtime.t3d> <options.t3d>")

    runtime_path, options_path = map(Path, sys.argv[1:])

    for path, graph in ((runtime_path, build_graph()), (options_path, build_options_graph())):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(graph.render(), encoding="utf-8")
        print(f"GRAPH_T3D nodes={len(graph.nodes)} links={link_count(graph)} fingerprint={graph.fingerprint()} -> {path}")


if __name__ == "__main__":
    main()
