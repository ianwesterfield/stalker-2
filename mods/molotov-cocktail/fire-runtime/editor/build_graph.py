"""Writes BP_MolotovFire's Event Graph as paste-ready T3D.

Every tick the subsystem:
  0. discovers new Grenade actors and starts watching them,
  1. follows each watched grenade: a thrown molotov detonates on a deferred blocking hit, when its
     fallback fuse runs out, or when it vanishes,
  2. once a second, burns NPCs standing in any live fire patch,
  3. lights the rag of a newly held molotov (douses it once thrown or put away) and kicks its physics awake,
  4. updates the backpack's crafting button and checks pending recipes,
  5. flickers the lit rag's torch light.
Detonate lays the fire pool (BP_MolotovFirePatch actors snapped to the ground, flames activated) and burns
NPCs within the splash, since a manual Explode skips the cfg's concussion effects. Mark leaves probe
folders on disk.

Usage: build_graph.py <output.t3d>
"""

import dataclasses
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "shared" / "zonekit"))

from t3d import (  # noqa: E402
    BOOL,
    DOUBLE,
    FLOAT,
    INT,
    MATH_CLASS,
    NAME,
    STRING,
    SYSTEM_CLASS,
    VECTOR,
    Graph,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    enum_type,
    link_count,
    object_type,
    struct_type,
)

from blueprint_spec import (  # noqa: E402
    ACTOR_CLASS,
    APPLY_EFFECT_CLASS,
    ARM_SPEED,
    BONFIRE_CLASS,
    BONFIRE_LOG_PILE,
    BURN_RADIUS,
    EXPLOSION_COMPONENT_CLASS,
    FINISHED,
    FIRE_PATCH_CLASS,
    FIRE_PATCH_EFFECT,
    FIRE_PATCH_FLAMES,
    FLYING,
    FUSE_SECONDS,
    GRAPH_REVISION,
    GRENADE_CLASS,
    GROUND_SINK,
    GROUND_TRACE_DOWN,
    GROUND_TRACE_UP,
    HELD_BOTTLE_MESH_NAME,
    MOLOTOV_MATERIAL_MARKER,
    MOLOTOV_MATERIAL_SLOTS,
    NIAGARA_COMPONENT_CLASS,
    NIAGARA_SYSTEM_CLASS,
    OBJ_CLASS,
    POINT_LIGHT_CLASS,
    POINT_LIGHT_COMPONENT_CLASS,
    POOL_BURN_INTERVAL_SECONDS,
    POOL_BURN_RADIUS,
    PROBE_FOLDER,
    RAG_BURN_START_PARAMETER,
    RAG_DROOP_PARAMETER,
    RAG_FIRE_BONE,
    RAG_LIGHT_CASTS_SHADOWS,
    RAG_LIGHT_COLOR,
    RAG_LIGHT_FLICKER_DEPTH,
    RAG_LIGHT_FLICKER_RATES,
    RAG_LIGHT_LUMENS,
    RAG_LIGHT_RADIUS,
    RAG_MATERIAL_SLOT,
    RAG_MUTED_EMITTERS,
    SKELETAL_MESH_ACTOR_CLASS,
    SKELETAL_MESH_CLASS,
    SKELETAL_MESH_COMPONENT_CLASS,
    SPLASH_ACROSS_STRETCH,
    SPLASH_ALONG_STRETCH,
    SPLASH_CARRY,
    STATIC_MESH_COMPONENT_CLASS,
    SUBSYSTEM_PARENT_CLASS,
    VARIABLES,
    WATCHING,
)
from craft_graph import build_crafting  # noqa: E402

ACTOR_COMPONENT_CLASS = "/Script/Engine.ActorComponent"
EXPLOSION_BASE_CLASS = "/Script/Stalker2.ExplosionComponent"
FILE_UTILS_CLASS = "/Script/BlueprintFileUtils.BlueprintFileUtilsBPLibrary"
GAMEPLAY_STATICS_CLASS = "/Script/Engine.GameplayStatics"
LIGHT_COMPONENT_CLASS = "/Script/Engine.LightComponent"
LIGHT_COMPONENT_BASE_CLASS = "/Script/Engine.LightComponentBase"
LOCAL_LIGHT_COMPONENT_CLASS = "/Script/Engine.LocalLightComponent"
MATERIAL_INSTANCE_DYNAMIC_CLASS = "/Script/Engine.MaterialInstanceDynamic"
MATERIAL_INTERFACE_CLASS = "/Script/Engine.MaterialInterface"
NIAGARA_LIBRARY_CLASS = "/Script/Niagara.NiagaraFunctionLibrary"
OBJECT_CLASS = "/Script/CoreUObject.Object"
PAWN_CLASS = "/Script/Engine.Pawn"
PRIMITIVE_COMPONENT_CLASS = "/Script/Engine.PrimitiveComponent"
SCENE_COMPONENT_CLASS = "/Script/Engine.SceneComponent"
SKINNED_MESH_COMPONENT_CLASS = "/Script/Engine.SkinnedMeshComponent"
STRING_CLASS = "/Script/Engine.KismetStringLibrary"

COLLISION_ENABLED = enum_type("/Script/Engine.ECollisionEnabled")
ATTACHMENT_RULE = enum_type("/Script/Engine.EAttachmentRule")
COMPONENT_MOBILITY = enum_type("/Script/Engine.EComponentMobility")
LIGHT_UNITS = enum_type("/Script/Engine.ELightUnits")
LINEAR_COLOR = struct_type("/Script/CoreUObject.LinearColor")
FIRST_PERSON_PRIMITIVE_TYPE = enum_type("/Script/Engine.EFirstPersonPrimitiveType")
HIT_RESULT = struct_type("/Script/Engine.HitResult")
TRANSFORM = struct_type("/Script/CoreUObject.Transform")
FULL_TURN_RADIANS = "6.283185"

EVENT_PARAMETERS = {
    "Mark": {"Text": STRING},
    "TryCraft": {},
    "Detonate": {"Location": VECTOR, "Heading": VECTOR},
    "BurnNear": {"Location": VECTOR, "Radius": DOUBLE, "Effect": object_type(APPLY_EFFECT_CLASS)},
    "RecordGrenadeHit": {
        "HitComponent": object_type(PRIMITIVE_COMPONENT_CLASS),
        "OtherActor": object_type(ACTOR_CLASS),
        "OtherComp": object_type(PRIMITIVE_COMPONENT_CLASS),
        "NormalImpulse": VECTOR,
        "Hit": HIT_RESULT.as_reference(is_const=True),
    },
}

GRENADE_ARRAYS = (
    "Grenades", "GrenadeStates", "GrenadeLocations", "GrenadeVelocities", "GrenadeFlightTimes",
    "GrenadeHitBound", "GrenadeHitPending", "GrenadeHitLocations",
)

Argument = tuple[PinType, Pin | str]


def variable_type(variable_name: str) -> PinType:
    kind, class_path = VARIABLES[variable_name]
    basic_types = {
        "bool": BOOL,
        "double": DOUBLE,
        "int": INT,
        "int_array": INT.as_array(),
        "bool_array": BOOL.as_array(),
        "double_array": DOUBLE.as_array(),
        "vector_array": VECTOR.as_array(),
    }

    if kind == "class":
        return class_type(class_path)

    if kind == "object":
        return object_type(class_path)

    if kind == "object_array":
        return object_type(class_path, is_array=True)

    if kind == "struct":
        return struct_type(class_path)

    return basic_types[kind]


def element_type(variable_name: str) -> PinType:
    return dataclasses.replace(variable_type(variable_name), is_array=False)


class MolotovGraph(GraphBuilder):
    """The shared graph vocabulary plus function calls, array slots and the graph's own events."""

    def __init__(self) -> None:
        super().__init__(variable_type)

    def wire(self, node: Node, target: Pin | None, arguments: dict[str, Argument]) -> Node:
        if target is not None:
            self.link(target, node["self"])

        for pin_name, (_, value) in arguments.items():
            if isinstance(value, Pin):
                self.link(value, node[pin_name])

        return node

    def pure(self, owner_class: str, function_name: str, position, *, result_type: PinType,
             target: Pin | None = None, **arguments: Argument) -> Pin:
        node = self.graph.call(
            owner_class, function_name, position, is_pure=True,
            target_type=object_type(owner_class) if target is not None else None,
            inputs={name: pin_type for name, (pin_type, _) in arguments.items()},
            outputs={"ReturnValue": result_type},
            defaults={name: value for name, (_, value) in arguments.items() if isinstance(value, str)},
        )
        return self.wire(node, target, arguments)["ReturnValue"]

    def action(self, owner_class: str, function_name: str, position, *, target: Pin | None = None,
               outputs: dict[str, PinType] | None = None, **arguments: Argument) -> Node:
        node = self.graph.call(
            owner_class, function_name, position, is_pure=False,
            target_type=object_type(owner_class) if target is not None else None,
            inputs={name: pin_type for name, (pin_type, _) in arguments.items()},
            outputs=outputs,
            defaults={name: value for name, (_, value) in arguments.items() if isinstance(value, str)},
        )
        return self.wire(node, target, arguments)

    def int_equals(self, position, value: Pin, expected: int) -> Pin:
        return self.math("EqualEqual_IntInt", position, value, str(expected), INT, BOOL)

    def increment(self, variable_name: str, position) -> Node:
        x, y = position
        total = self.math("Add_IntInt", (x, y + 160), self.get(variable_name, (x - 220, y + 160)), "1", INT, INT)
        return self.set(variable_name, position, value=total)

    def add_vectors(self, position, a: Pin, b: Pin | str) -> Pin:
        return self.pure(MATH_CLASS, "Add_VectorVector", position, result_type=VECTOR, A=(VECTOR, a), B=(VECTOR, b))

    def scale_vector(self, position, vector: Pin, scale: Pin) -> Pin:
        return self.pure(
            MATH_CLASS, "Multiply_VectorFloat", position, result_type=VECTOR, A=(VECTOR, vector), B=(DOUBLE, scale)
        )

    def vector_length(self, position, vector: Pin) -> Pin:
        return self.pure(MATH_CLASS, "VSize", position, result_type=DOUBLE, A=(VECTOR, vector))

    def select_vector(self, position, a: Pin, b: Pin | str, pick_a: Pin) -> Pin:
        return self.pure(
            MATH_CLASS, "SelectVector", position, result_type=VECTOR,
            A=(VECTOR, a), B=(VECTOR, b), bPickA=(BOOL, pick_a),
        )

    def random_between(self, position, minimum: Pin | str, maximum: Pin | str) -> Pin:
        return self.pure(
            MATH_CLASS, "RandomFloatInRange", position, result_type=DOUBLE, Min=(DOUBLE, minimum), Max=(DOUBLE, maximum)
        )

    def concat(self, position, *parts: Pin | str) -> Pin:
        text = parts[0]

        for part_index, part in enumerate(parts[1:]):
            text = self.pure(
                STRING_CLASS, "Concat_StrStr", (position[0] + part_index * 220, position[1]), result_type=STRING,
                A=(STRING, text), B=(STRING, part),
            )

        return text

    def int_text(self, position, value: Pin) -> Pin:
        return self.pure(STRING_CLASS, "Conv_IntToString", position, result_type=STRING, InInt=(INT, value))

    def literal_name(self, position, value: str) -> Pin:
        return self.pure(
            STRING_CLASS, "Conv_StringToName", position, result_type=NAME, InString=(STRING, value)
        )

    def actor_location(self, position, actor: Pin) -> Pin:
        return self.pure(ACTOR_CLASS, "K2_GetActorLocation", position, result_type=VECTOR, target=actor)

    def component_of(self, position, actor: Pin, class_variable: str, component_class: str) -> Pin:
        """GetComponentByClass; its output takes the class variable's type, so no cast is needed."""
        return self.pure(
            ACTOR_CLASS, "GetComponentByClass", position, result_type=object_type(component_class), target=actor,
            ComponentClass=(class_type(ACTOR_COMPONENT_CLASS), self.get(class_variable, (position[0] - 260, position[1] + 80))),
        )

    def item(self, variable_name: str, index: Pin, position) -> Pin:
        node = self.graph.get_array_item(element_type(variable_name), position)
        self.link(self.get(variable_name, (position[0] - 240, position[1])), node["Array"])
        self.link(index, node["Dimension 1"])
        return node["Output"]

    def array_call(self, function_name: str, variable_name: str, position, *, is_pure: bool,
                   outputs: dict[str, PinType] | None = None, **arguments: Argument) -> Node:
        node = self.graph.array_function(
            function_name, element_type(variable_name), position, is_pure=is_pure,
            inputs={name: pin_type for name, (pin_type, _) in arguments.items()},
            outputs=outputs,
            defaults={name: value for name, (_, value) in arguments.items() if isinstance(value, str)},
        )
        self.link(self.get(variable_name, (position[0] - 240, position[1] + 120)), node["TargetArray"])
        return self.wire(node, None, arguments)

    def store(self, variable_name: str, index: Pin, value: Pin | str, position) -> Node:
        """Array_Set: one slot of a parallel per-grenade array."""
        return self.array_call(
            "Array_Set", variable_name, position, is_pure=False,
            Index=(INT, index), Item=(element_type(variable_name), value),
        )

    def append(self, variable_name: str, value: Pin | str, position) -> Node:
        return self.array_call(
            "Array_Add", variable_name, position, is_pure=False, NewItem=(element_type(variable_name), value)
        )

    def call_event(self, event_name: str, position, **arguments: Pin | str) -> Node:
        node = self.graph.call_custom_event(event_name, EVENT_PARAMETERS[event_name], position)

        for pin_name, value in arguments.items():
            if isinstance(value, Pin):
                self.link(value, node[pin_name])
            else:
                node[pin_name].default_value = value

        return node

    def mark(self, position, text: Pin | str) -> Node:
        return self.call_event("Mark", position, Text=text)

    def numbered_mark(self, position, prefix: Pin | str) -> Node:
        """Mark '<prefix>-<next detonation number>' so repeated throws leave distinct, timestamped folders."""
        x, y = position
        next_detonation = self.math(
            "Add_IntInt", (x - 480, y + 400), self.get("DetonationCount", (x - 700, y + 400)), "1", INT, INT
        )
        text = self.concat((x - 480, y + 260), prefix, "-", self.int_text((x - 260, y + 400), next_detonation))
        return self.mark(position, text)

    def is_molotov(self, position, grenade: Pin) -> Pin:
        """True when any of the grenade's first material slots is the molotov's rag."""
        x, y = position
        mesh = self.component_of((x - 900, y), grenade, "StaticMeshComponentClass", STATIC_MESH_COMPONENT_CLASS)
        names: Pin | None = None

        for slot in range(MOLOTOV_MATERIAL_SLOTS):
            row = y + slot * 120
            material = self.pure(
                PRIMITIVE_COMPONENT_CLASS, "GetMaterial", (x - 640, row),
                result_type=object_type(MATERIAL_INTERFACE_CLASS), target=mesh, ElementIndex=(INT, str(slot)),
            )
            name = self.pure(
                SYSTEM_CLASS, "GetObjectName", (x - 420, row), result_type=STRING,
                Object=(object_type(OBJECT_CLASS), material),
            )
            names = name if names is None else self.concat((x - 200, row), names, name)

        return self.pure(
            STRING_CLASS, "Contains", position, result_type=BOOL,
            SearchIn=(STRING, names), Substring=(STRING, MOLOTOV_MATERIAL_MARKER),
        )


def build_tick(builder: MolotovGraph) -> tuple[Node, Pin]:
    tick = builder.graph.event(SUBSYSTEM_PARENT_CLASS, "OnTick", {"DeltaTime": FLOAT}, (0, 0))
    sequence = builder.then(tick, builder.graph.sequence(6, (260, 0)))
    return sequence, tick["DeltaTime"]


def build_discovery(builder: MolotovGraph, sequence: Node, hit_event: Node) -> Pin:
    """Start watching new grenades and retry hit binding until their mesh component is available."""
    graph = builder.graph
    row = 400
    find = builder.action(
        GAMEPLAY_STATICS_CLASS, "GetAllActorsOfClass", (500, row),
        outputs={"OutActors": object_type(GRENADE_CLASS, is_array=True)},
        ActorClass=(class_type(ACTOR_CLASS), builder.get("GrenadeClass", (260, row + 160))),
    )
    builder.link(sequence["then_0"], find["execute"])
    loop = graph.for_each(object_type(GRENADE_CLASS), (820, row))
    builder.link(find["then"], loop["Exec"])
    builder.link(find["OutActors"], loop["Array"])
    grenade = loop["Array Element"]

    is_known = builder.array_call(
        "Array_Contains", "Grenades", (1060, row + 220), is_pure=True,
        outputs={"ReturnValue": BOOL}, ItemToFind=(object_type(ACTOR_CLASS), grenade),
    )
    is_new = builder.branch((1300, row), builder.negate((1300, row + 220), is_known["ReturnValue"]))
    builder.link(loop["LoopBody"], is_new["execute"])
    add_grenade = builder.then(is_new, builder.append("Grenades", grenade, (1560, row)))
    add_state = builder.then(add_grenade, builder.append("GrenadeStates", str(WATCHING), (1860, row)))
    add_location = builder.then(
        add_state, builder.append("GrenadeLocations", builder.actor_location((1900, row + 300), grenade), (2160, row))
    )
    add_velocity = builder.then(add_location, builder.append("GrenadeVelocities", "0,0,0", (2460, row)))
    add_flight = builder.then(add_velocity, builder.append("GrenadeFlightTimes", "0.0", (2760, row)))
    add_bound = builder.then(add_flight, builder.append("GrenadeHitBound", "false", (3060, row)))
    add_pending = builder.then(add_bound, builder.append("GrenadeHitPending", "false", (3360, row)))
    add_hit_location = builder.then(add_pending, builder.append("GrenadeHitLocations", "0,0,0", (3660, row)))

    index = builder.array_call(
        "Array_Find", "Grenades", (3900, row + 300), is_pure=True,
        outputs={"ReturnValue": INT}, ItemToFind=(object_type(ACTOR_CLASS), grenade),
    )["ReturnValue"]
    mesh = builder.component_of((4160, row + 300), grenade, "StaticMeshComponentClass", STATIC_MESH_COMPONENT_CLASS)
    needs_binding = builder.branch((4420, row), builder.both(
        (4420, row + 300), builder.is_valid((4160, row + 500), mesh),
        builder.negate((4160, row + 650), builder.item("GrenadeHitBound", index, (3900, row + 650))),
    ))
    builder.then(add_hit_location, needs_binding)
    builder.link(is_new["else"], needs_binding["execute"])
    bind = builder.then(needs_binding, graph.bind_event(PRIMITIVE_COMPONENT_CLASS, "OnComponentHit", (4680, row)))
    builder.link(mesh, bind["self"])
    builder.link(hit_event["OutputDelegate"], bind["Delegate"])
    enable_hits = builder.then(bind, builder.action(
        PRIMITIVE_COMPONENT_CLASS, "SetNotifyRigidBodyCollision", (4940, row),
        target=mesh, bNewNotifyRigidBodyCollision=(BOOL, "true"),
    ))
    builder.then(enable_hits, builder.store("GrenadeHitBound", index, "true", (5200, row)))

    found_count = graph.array_function(
        "Array_Length", object_type(GRENADE_CLASS), (820, row + 420), is_pure=True, outputs={"ReturnValue": INT}
    )
    builder.link(find["OutActors"], found_count["TargetArray"])
    return found_count["ReturnValue"]


def build_flight_tracking(builder: MolotovGraph, sequence: Node, delta_time: Pin, found_count: Pin) -> None:
    """Arm detached molotovs by motion or pending contact, then detonate on contact/fuse/disappearance."""
    graph = builder.graph
    row = 1400
    loop = graph.for_each(object_type(ACTOR_CLASS), (500, row))
    builder.link(sequence["then_1"], loop["Exec"])
    builder.link(builder.get("Grenades", (260, row + 160)), loop["Array"])
    grenade, index = loop["Array Element"], loop["Array Index"]
    state = builder.item("GrenadeStates", index, (800, row + 300))

    is_tracked = builder.branch(
        (1000, row), builder.math("NotEqual_IntInt", (1000, row + 300), state, str(FINISHED), INT, BOOL)
    )
    builder.link(loop["LoopBody"], is_tracked["execute"])
    is_present = builder.then(is_tracked, builder.branch((1240, row), builder.is_valid((1240, row + 160), grenade)))

    # Gone without a detected impact (e.g. destroyed on contact): detonate where it was last seen.
    vanished_row = row + 1400
    was_flying = builder.branch((1500, vanished_row), builder.int_equals((1500, vanished_row + 160), state, FLYING))
    builder.link(is_present["else"], was_flying["execute"])
    mark_vanished = builder.then(was_flying, builder.numbered_mark((1760, vanished_row), "vanished"))
    detonate_vanished = builder.then(mark_vanished, builder.call_event(
        "Detonate", (2020, vanished_row),
        Location=builder.item("GrenadeLocations", index, (2020, vanished_row + 220)),
        Heading=builder.item("GrenadeVelocities", index, (2020, vanished_row + 340)),
    ))
    finish_vanished = builder.then(
        detonate_vanished, builder.store("GrenadeStates", index, str(FINISHED), (2320, vanished_row))
    )
    builder.link(was_flying["else"], finish_vanished["execute"])

    location = builder.actor_location((1500, row + 500), grenade)
    displacement = builder.pure(
        MATH_CLASS, "Subtract_VectorVector", (1760, row + 500), result_type=VECTOR,
        A=(VECTOR, location), B=(VECTOR, builder.item("GrenadeLocations", index, (1760, row + 640))),
    )
    velocity = builder.pure(
        MATH_CLASS, "Divide_VectorFloat", (2020, row + 500), result_type=VECTOR,
        A=(VECTOR, displacement), B=(DOUBLE, delta_time),
    )

    # Velocity is stored first: it is computed from the location slot that the second store overwrites.
    store_velocity = builder.store("GrenadeVelocities", index, velocity, (4200, row))
    builder.then(store_velocity, builder.store("GrenadeLocations", index, location, (4500, row)))

    is_watching = builder.branch((1500, row), builder.int_equals((1500, row + 160), state, WATCHING))
    builder.link(is_present["then"], is_watching["execute"])
    is_thrown_fast = builder.at_least(
        (2300, row - 300), builder.vector_length((2300, row - 160), velocity), str(ARM_SPEED)
    )
    is_thrown = builder.branch(
        (2600, row - 400),
        builder.both(
            (2600, row - 200),
            builder.either(
                (2300, row - 450), is_thrown_fast,
                builder.item("GrenadeHitPending", index, (2060, row - 450)),
            ),
            builder.both(
                (2300, row - 650), builder.is_molotov((2300, row - 900), grenade),
                builder.negate((2060, row - 1100), builder.is_valid(
                    (1800, row - 1100),
                    builder.pure(
                        ACTOR_CLASS, "GetAttachParentActor", (1540, row - 1100),
                        result_type=object_type(ACTOR_CLASS), target=grenade,
                    ),
                )),
            ),
        ),
    )
    builder.link(is_watching["then"], is_thrown["execute"])
    arm = builder.then(is_thrown, builder.store("GrenadeStates", index, str(FLYING), (2900, row - 400)))
    reset_flight = builder.then(arm, builder.store("GrenadeFlightTimes", index, "0.0", (3200, row - 400)))
    mark_armed = builder.then(reset_flight, builder.numbered_mark((3500, row - 400), "armed"))
    builder.link(mark_armed["then"], store_velocity["execute"])
    builder.link(is_thrown["else"], store_velocity["execute"])

    flight_time = builder.math(
        "Add_DoubleDouble", (2300, row + 960), builder.item("GrenadeFlightTimes", index, (2060, row + 960)), delta_time
    )
    advance_flight = builder.store("GrenadeFlightTimes", index, flight_time, (2600, row + 800))
    builder.link(is_watching["else"], advance_flight["execute"])
    is_impact = builder.item("GrenadeHitPending", index, (2860, row + 1100))
    is_fuse_out = builder.at_least(
        (2860, row + 1240), builder.item("GrenadeFlightTimes", index, (2600, row + 1240)), str(FUSE_SECONDS)
    )
    has_landed = builder.then(
        advance_flight, builder.branch((3100, row + 800), builder.either((3100, row + 1100), is_impact, is_fuse_out))
    )
    builder.link(has_landed["else"], store_velocity["execute"])
    finish = builder.then(has_landed, builder.store("GrenadeStates", index, str(FINISHED), (3400, row + 800)))
    reason = builder.pure(
        MATH_CLASS, "SelectString", (3700, row + 1000), result_type=STRING,
        A=(STRING, "impact"), B=(STRING, "fuse"), bPickA=(BOOL, is_impact),
    )
    mark_impact = builder.then(finish, builder.numbered_mark((3700, row + 800), reason))
    detonate = builder.then(mark_impact, builder.call_event(
        "Detonate", (4000, row + 800),
        Location=builder.select_vector(
            (4000, row + 1200), builder.item("GrenadeHitLocations", index, (3760, row + 1300)),
            location, is_impact,
        ),
        Heading=builder.item("GrenadeVelocities", index, (3760, row + 1000)),
    ))
    # Detonate reads the bottle's location, so it goes before Explode, which may destroy the bottle.
    explosion = builder.component_of(
        (4300, row + 1000), grenade, "ExplosionComponentClass", EXPLOSION_COMPONENT_CLASS
    )
    builder.then(detonate, builder.action(EXPLOSION_BASE_CLASS, "Explode", (4600, row + 800), target=explosion))

    # The final grenade may have vanished this tick. Process its saved state before clearing arrays.
    is_world_clear = builder.branch((800, row + 1900), builder.int_equals((800, row + 2060), found_count, 0))
    builder.link(loop["Completed"], is_world_clear["execute"])
    previous = is_world_clear

    for column, variable_name in enumerate(GRENADE_ARRAYS):
        previous = builder.then(
            previous, builder.array_call("Array_Clear", variable_name, (1100 + column * 300, row + 1900), is_pure=False)
        )


def build_held_bottle_search(builder: MolotovGraph, sequence: Node, row: int) -> Node:
    """Set HeldBottle to the player's visible in-hands molotov mesh (or None); returns the node to continue from."""
    graph = builder.graph
    forget = builder.set("HeldBottle", (500, row))
    builder.link(sequence["then_3"], forget["execute"])
    player = builder.pure(GAMEPLAY_STATICS_CLASS, "GetPlayerPawn", (500, row + 300), result_type=object_type(PAWN_CLASS))
    has_player = builder.then(forget, builder.branch((800, row), builder.is_valid((800, row + 160), player)))
    components = builder.pure(
        ACTOR_CLASS, "K2_GetComponentsByClass", (1100, row + 180),
        target=player, result_type=object_type(ACTOR_COMPONENT_CLASS, is_array=True),
        ComponentClass=(class_type(ACTOR_COMPONENT_CLASS), builder.get("SkeletalMeshComponentClass", (860, row + 300))),
    )
    loop = graph.for_each(object_type(ACTOR_COMPONENT_CLASS), (1400, row))
    builder.link(has_player["then"], loop["Exec"])
    builder.link(components, loop["Array"])
    cast = graph.cast(SKELETAL_MESH_COMPONENT_CLASS, "AsSkeletalMeshComponent", (1650, row))
    builder.link(loop["LoopBody"], cast["execute"])
    builder.link(loop["Array Element"], cast["Object"])
    mesh = cast["AsSkeletalMeshComponent"]

    mesh_asset = builder.pure(
        SKELETAL_MESH_COMPONENT_CLASS, "GetSkeletalMeshAsset", (1400, row + 400),
        result_type=object_type(SKELETAL_MESH_CLASS), target=mesh,
    )
    shows_bottle = builder.pure(
        STRING_CLASS, "Contains", (1900, row + 400), result_type=BOOL,
        SearchIn=(STRING, builder.pure(
            SYSTEM_CLASS, "GetObjectName", (1650, row + 400), result_type=STRING,
            Object=(object_type(OBJECT_CLASS), mesh_asset),
        )),
        Substring=(STRING, HELD_BOTTLE_MESH_NAME),
    )
    # The game hides the in-hands mesh itself at release, so a thrown bottle drops out here and is doused.
    is_visible = builder.pure(SCENE_COMPONENT_CLASS, "IsVisible", (1900, row + 600), result_type=BOOL, target=mesh)
    is_held_bottle = builder.branch((2200, row), builder.both((2200, row + 400), shows_bottle, is_visible))
    builder.link(cast["then"], is_held_bottle["execute"])
    builder.then(is_held_bottle, builder.set("HeldBottle", (2500, row), value=mesh))

    has_changed = builder.branch((1700, row + 900), builder.math(
        "NotEqual_ObjectObject", (1400, row + 1000), builder.get("HeldBottle", (1160, row + 1000)),
        builder.get("LitBottle", (1160, row + 1100)), object_type(OBJECT_CLASS), BOOL,
    ))
    builder.link(loop["Completed"], has_changed["execute"])
    builder.link(has_player["else"], has_changed["execute"])
    return has_changed


def build_douse(builder: MolotovGraph, entry: Pin, position) -> list[Pin]:
    """Kill held-rag effects and clear their references before adopting another bottle.

    Returns the exec pins that continue past the douse.
    """
    x, y = position
    exits = [entry]

    for column, variable_name in enumerate(("RagFire",)):
        left = x + column * 1200
        is_lit = builder.branch((left, y), builder.is_valid((left, y + 160), builder.get(variable_name, (left - 240, y + 160))))

        for exit_pin in exits:
            builder.link(exit_pin, is_lit["execute"])

        # Hiding first makes the douse instant; Deactivate then lets bAutoDestroy remove the component without
        # the player-owned DestroyComponent. DeactivateImmediate is not Blueprint-callable, so paste drops it.
        hide = builder.then(is_lit, builder.action(
            SCENE_COMPONENT_CLASS, "SetVisibility", (left + 300, y),
            target=builder.get(variable_name, (left + 60, y + 300)),
            bNewVisibility=(BOOL, builder.pure(
                SYSTEM_CLASS, "MakeLiteralBool", (left + 60, y + 440), result_type=BOOL, Value=(BOOL, "false")
            )),
            bPropagateToChildren=(BOOL, "true"),
        ))
        put_out = builder.then(hide, builder.action(
            ACTOR_COMPONENT_CLASS, "Deactivate", (left + 600, y),
            target=builder.get(variable_name, (left + 360, y + 300)),
        ))
        clear = builder.then(put_out, builder.set(variable_name, (left + 900, y)))
        builder.link(is_lit["else"], clear["execute"])
        exits = [clear["then"]]

    # Attached actors outlive their parent, so the sampler and the torch light are destroyed in turn.
    for column, variable_name in enumerate(("RagSampler", "RagLight")):
        left = x + 1200 + column * 1000
        actor = builder.get(variable_name, (left - 200, y + 180))
        has_actor = builder.branch((left, y), builder.is_valid((left, y + 180), actor))

        for exit_pin in exits:
            builder.link(exit_pin, has_actor["execute"])

        destroy = builder.then(has_actor, builder.action(ACTOR_CLASS, "K2_DestroyActor", (left + 300, y), target=actor))
        clear = builder.then(destroy, builder.set(variable_name, (left + 600, y)))
        builder.link(has_actor["else"], clear["execute"])
        exits = [clear["then"]]

    return exits


def build_rag_sampler(builder: MolotovGraph, entry: Pin, position) -> tuple[Pin, Pin]:
    """Attach a visible tail sampler with an invisible material, following the bottle's rag pose."""
    x, y = position
    bottle = builder.get("HeldBottle", (x - 280, y + 240))
    transform = builder.pure(
        SCENE_COMPONENT_CLASS, "K2_GetComponentToWorld", (x - 280, y + 400), target=bottle, result_type=TRANSFORM,
    )
    spawn = builder.graph.spawn_actor(SKELETAL_MESH_ACTOR_CLASS, (x, y))
    builder.link(entry, spawn["execute"])
    builder.link(builder.get("RagSamplerClass", (x - 280, y + 100)), spawn["Class"])
    builder.link(transform, spawn["SpawnTransform"])
    actor = spawn["ReturnValue"]
    mesh = builder.pure(
        ACTOR_CLASS, "GetComponentByClass", (x + 300, y + 200), target=actor,
        result_type=object_type(SKELETAL_MESH_COMPONENT_CLASS),
        ComponentClass=(class_type(ACTOR_COMPONENT_CLASS), builder.get("SkeletalMeshComponentClass", (x, y + 400))),
    )
    spawned = builder.then(spawn, builder.branch((x + 300, y), builder.is_valid((x + 300, y + 440), actor)))
    builder.then(spawned, builder.numbered_mark((x + 600, y + 600), "rag-sampler-spawn-failed"), exec_pin="else")
    remember = builder.then(spawned, builder.set("RagSampler", (x + 600, y), value=actor))
    visible = builder.then(remember, builder.action(
        SCENE_COMPONENT_CLASS, "SetVisibility", (x + 900, y), target=mesh,
        bNewVisibility=(BOOL, builder.pure(
            SYSTEM_CLASS, "MakeLiteralBool", (x + 600, y + 420), result_type=BOOL, Value=(BOOL, "true")
        )),
        bPropagateToChildren=(BOOL, "false"),
    ))
    collision = builder.then(visible, builder.action(
        PRIMITIVE_COMPONENT_CLASS, "SetCollisionEnabled", (x + 1200, y), target=mesh,
        NewType=(COLLISION_ENABLED, "NoCollision"),
    ))
    set_mesh = builder.then(collision, builder.action(
        SKELETAL_MESH_COMPONENT_CLASS, "SetSkeletalMeshAsset", (x + 1500, y), target=mesh,
        NewMesh=(object_type(SKELETAL_MESH_CLASS), builder.get("RagSpawnMesh", (x + 1240, y + 260))),
    ))
    attach = builder.then(set_mesh, builder.action(
        SCENE_COMPONENT_CLASS, "K2_AttachToComponent", (x + 1800, y), target=mesh, outputs={"ReturnValue": BOOL},
        Parent=(object_type(SCENE_COMPONENT_CLASS), bottle),
        LocationRule=(ATTACHMENT_RULE, "SnapToTarget"), RotationRule=(ATTACHMENT_RULE, "SnapToTarget"),
        ScaleRule=(ATTACHMENT_RULE, "SnapToTarget"), bWeldSimulatedBodies=(BOOL, "false"),
    ))
    attached = builder.then(attach, builder.branch((x + 2100, y), attach["ReturnValue"]))
    builder.then(attached, builder.numbered_mark((x + 2400, y + 600), "rag-sampler-attach-failed"), exec_pin="else")
    pose = builder.then(attached, builder.action(
        SKINNED_MESH_COMPONENT_CLASS, "SetLeaderPoseComponent", (x + 2400, y), target=mesh,
        NewLeaderBoneComponent=(object_type(SKINNED_MESH_COMPONENT_CLASS), bottle),
        bForceUpdate=(BOOL, "true"), bInFollowerShouldTickPose=(BOOL, "false"),
    ))
    return pose["then"], mesh


def build_rag_flame(builder: MolotovGraph, entry: Pin, position, *, sample_mesh: Pin, system_variable: str,
                    bone: str, component_variable: str,
                    muted_emitters: tuple[str, ...] = RAG_MUTED_EMITTERS) -> None:
    """Spawn on the rag sampler's bone in the in-hands foreground FOV with smoke off."""
    x, y = position
    # Configure the foreground render mode before activation; skip the world-space spawn cull.
    disabled = builder.pure(
        SYSTEM_CLASS, "MakeLiteralBool", (x - 260, y + 440), result_type=BOOL, Value=(BOOL, "false")
    )
    spawn = builder.action(
        NIAGARA_LIBRARY_CLASS, "SpawnSystemAttached", (x, y),
        outputs={"ReturnValue": object_type(NIAGARA_COMPONENT_CLASS)},
        SystemTemplate=(object_type(NIAGARA_SYSTEM_CLASS), builder.get(system_variable, (x - 260, y + 200))),
        AttachToComponent=(object_type(SCENE_COMPONENT_CLASS), sample_mesh),
        AttachPointName=(NAME, bone),
        bAutoActivate=(BOOL, disabled),
        bAutoDestroy=(BOOL, "true"),
        bPreCullCheck=(BOOL, disabled),
    )
    builder.link(entry, spawn["execute"])
    flame = spawn["ReturnValue"]
    remember = builder.then(spawn, builder.set(component_variable, (x + 300, y), value=flame))
    spawned = builder.then(remember, builder.branch((x + 540, y), builder.is_valid((x + 540, y + 160), flame)))
    builder.then(spawned, builder.numbered_mark((x + 840, y + 300), f"rag-spawn-failed-{bone}"), exec_pin="else")
    # Unreal's first-person projection would stack on GSC's foreground FOV, so keep it off.
    first_person = builder.then(spawned, builder.action(
        PRIMITIVE_COMPONENT_CLASS, "SetFirstPersonPrimitiveType", (x + 840, y),
        target=flame, Value=(FIRST_PERSON_PRIMITIVE_TYPE, "None"),
    ))
    foreground = builder.then(first_person, builder.action(
        PRIMITIVE_COMPONENT_CLASS, "SetForeground", (x + 1140, y), target=flame, bInForeground=(BOOL, "true"),
    ))
    solo = builder.then(foreground, builder.action(
        NIAGARA_COMPONENT_CLASS, "SetForceSolo", (x + 1440, y), target=flame, bInForceSolo=(BOOL, "true"),
    ))
    activate = builder.then(solo, builder.action(
        ACTOR_COMPONENT_CLASS, "Activate", (x + 1740, y), target=flame, bReset=(BOOL, "true"),
    ))
    configure_from = activate

    for index, emitter_name in enumerate(muted_emitters):
        configure_from = builder.then(configure_from, builder.action(
            NIAGARA_COMPONENT_CLASS, "SetEmitterEnable", (x + 2040 + index * 300, y),
            target=flame, EmitterName=(NAME, emitter_name), bNewEnableState=(BOOL, disabled),
        ))


def build_rag_light(builder: MolotovGraph, entry: Pin, position) -> None:
    """Spawn a movable, shadowless point light on the held bottle's rag bone so the rag lights the room."""
    x, y = position
    bottle = builder.get("HeldBottle", (x - 280, y + 240))
    transform = builder.pure(
        SCENE_COMPONENT_CLASS, "K2_GetComponentToWorld", (x - 280, y + 400), target=bottle, result_type=TRANSFORM,
    )
    spawn = builder.graph.spawn_actor(POINT_LIGHT_CLASS, (x, y))
    builder.link(entry, spawn["execute"])
    builder.link(builder.get("RagLightClass", (x - 280, y + 100)), spawn["Class"])
    builder.link(transform, spawn["SpawnTransform"])
    actor = spawn["ReturnValue"]
    light = builder.component_of((x + 300, y + 600), actor, "PointLightComponentClass", POINT_LIGHT_COMPONENT_CLASS)
    spawned = builder.then(spawn, builder.branch((x + 300, y), builder.is_valid((x + 300, y + 440), actor)))
    builder.then(spawned, builder.numbered_mark((x + 600, y + 800), "rag-light-spawn-failed"), exec_pin="else")
    remember = builder.then(spawned, builder.set("RagLight", (x + 600, y), value=actor))
    # A placed PointLight is Stationary, which can neither follow the hands nor change brightness cheaply.
    movable = builder.then(remember, builder.action(
        SCENE_COMPONENT_CLASS, "SetMobility", (x + 900, y), target=light,
        NewMobility=(COMPONENT_MOBILITY, "Movable"),
    ))
    units = builder.then(movable, builder.action(
        LOCAL_LIGHT_COMPONENT_CLASS, "SetIntensityUnits", (x + 1200, y), target=light,
        NewIntensityUnits=(LIGHT_UNITS, "Lumens"),
    ))
    intensity = builder.then(units, builder.action(
        LIGHT_COMPONENT_CLASS, "SetIntensity", (x + 1500, y), target=light,
        NewIntensity=(FLOAT, str(RAG_LIGHT_LUMENS)),
    ))
    red, green, blue = RAG_LIGHT_COLOR
    color = builder.then(intensity, builder.action(
        LIGHT_COMPONENT_CLASS, "SetLightColor", (x + 1800, y), target=light,
        NewLightColor=(LINEAR_COLOR, f"(R={red},G={green},B={blue},A=1.0)"), bSRGB=(BOOL, "false"),
    ))
    radius = builder.then(color, builder.action(
        LOCAL_LIGHT_COMPONENT_CLASS, "SetAttenuationRadius", (x + 2100, y), target=light,
        NewRadius=(FLOAT, str(RAG_LIGHT_RADIUS)),
    ))
    shadows = builder.then(radius, builder.action(
        LIGHT_COMPONENT_BASE_CLASS, "SetCastShadows", (x + 2400, y), target=light,
        bNewValue=(BOOL, str(RAG_LIGHT_CASTS_SHADOWS).lower()),
    ))
    attach = builder.then(shadows, builder.action(
        SCENE_COMPONENT_CLASS, "K2_AttachToComponent", (x + 2700, y), target=light, outputs={"ReturnValue": BOOL},
        Parent=(object_type(SCENE_COMPONENT_CLASS), bottle), SocketName=(NAME, RAG_FIRE_BONE),
        LocationRule=(ATTACHMENT_RULE, "SnapToTarget"), RotationRule=(ATTACHMENT_RULE, "KeepWorld"),
        ScaleRule=(ATTACHMENT_RULE, "KeepWorld"), bWeldSimulatedBodies=(BOOL, "false"),
    ))
    attached = builder.branch((x + 3000, y), attach["ReturnValue"])
    builder.then(attach, attached)
    builder.then(attached, builder.numbered_mark((x + 3300, y + 300), "rag-light-attach-failed"), exec_pin="else")


def build_rag_light_flicker(builder: MolotovGraph, entry: Pin) -> None:
    """Swing the torch light's brightness on two Perlin octaves of game time."""
    row = 17000
    light_actor = builder.get("RagLight", (300, row + 200))
    is_lit = builder.branch((600, row), builder.is_valid((600, row + 200), light_actor))
    builder.link(entry, is_lit["execute"])
    clock = builder.pure(GAMEPLAY_STATICS_CLASS, "GetTimeSeconds", (300, row + 400), result_type=DOUBLE)
    slow_rate, fast_rate = RAG_LIGHT_FLICKER_RATES
    slow = builder.pure(
        MATH_CLASS, "PerlinNoise1D", (800, row + 400), result_type=FLOAT,
        Value=(FLOAT, builder.math("Multiply_DoubleDouble", (560, row + 400), clock, str(slow_rate))),
    )
    # The offset keeps the fast octave out of step with the slow one at the same instant.
    fast = builder.pure(
        MATH_CLASS, "PerlinNoise1D", (800, row + 600), result_type=FLOAT,
        Value=(FLOAT, builder.math(
            "Add_DoubleDouble", (560, row + 700),
            builder.math("Multiply_DoubleDouble", (560, row + 600), clock, str(fast_rate)), "17.3",
        )),
    )
    noise = builder.math(
        "Add_DoubleDouble", (1260, row + 500),
        builder.math("Multiply_DoubleDouble", (1040, row + 400), slow, "0.7"),
        builder.math("Multiply_DoubleDouble", (1040, row + 600), fast, "0.3"),
    )
    swing = builder.math("Multiply_DoubleDouble", (1480, row + 500), noise, str(RAG_LIGHT_LUMENS * RAG_LIGHT_FLICKER_DEPTH))
    lumens = builder.math("Add_DoubleDouble", (1700, row + 500), swing, str(RAG_LIGHT_LUMENS))
    light = builder.component_of((900, row + 200), light_actor, "PointLightComponentClass", POINT_LIGHT_COMPONENT_CLASS)
    builder.then(is_lit, builder.action(
        LIGHT_COMPONENT_CLASS, "SetIntensity", (1960, row), target=light, NewIntensity=(FLOAT, lumens),
    ))


def build_rag_fire(builder: MolotovGraph, sequence: Node) -> None:
    """Light the rag of each newly held molotov and douse it once thrown or put away.

    The rag swings in SK_MolotovBottle's post-process RigidBody Animation Blueprint (MolotovBottle plugin), in
    component space with the hands. World-space body physics here would lag the hands and stretch the cloth.
    """
    row = 12000
    has_changed = build_held_bottle_search(builder, sequence, row)
    light_row = row + 1600
    douse_exits = build_douse(builder, has_changed["then"], (2000, light_row))
    adopt_left = 5200
    adopt = builder.set(
        "LitBottle", (adopt_left, light_row), value=builder.get("HeldBottle", (adopt_left - 240, light_row + 160))
    )

    for exit_pin in douse_exits:
        builder.link(exit_pin, adopt["execute"])

    is_holding = builder.then(adopt, builder.branch(
        (adopt_left + 600, light_row),
        builder.is_valid(
            (adopt_left + 600, light_row + 160), builder.get("HeldBottle", (adopt_left + 360, light_row + 160))
        ),
    ))
    held = builder.then(is_holding, builder.numbered_mark((adopt_left + 880, light_row), "held"))
    prepare = builder.then(held, builder.graph.sequence(3, (adopt_left + 1140, light_row)))
    light_left = adopt_left + 1400

    rag_material = builder.action(
        PRIMITIVE_COMPONENT_CLASS, "CreateDynamicMaterialInstance", (light_left, light_row),
        target=builder.get("HeldBottle", (light_left - 240, light_row + 420)),
        outputs={"ReturnValue": object_type(MATERIAL_INSTANCE_DYNAMIC_CLASS)},
        ElementIndex=(INT, str(RAG_MATERIAL_SLOT)),
    )
    builder.link(prepare["then_0"], rag_material["execute"])
    material = rag_material["ReturnValue"]
    material_ready = builder.then(rag_material, builder.branch(
        (light_left + 300, light_row), builder.is_valid((light_left + 300, light_row + 180), material)
    ))
    builder.then(
        material_ready, builder.numbered_mark((light_left + 600, light_row + 300), "rag-material-failed"),
        exec_pin="else",
    )
    # Moving bones with the material droop enabled stack into vertex spikes that tear the cloth.
    zero_droop = builder.then(material_ready, builder.action(
        MATERIAL_INSTANCE_DYNAMIC_CLASS, "SetScalarParameterValue", (light_left + 600, light_row),
        target=material, ParameterName=(NAME, RAG_DROOP_PARAMETER), Value=(FLOAT, "0.0"),
    ))
    builder.then(zero_droop, builder.action(
        MATERIAL_INSTANCE_DYNAMIC_CLASS, "SetScalarParameterValue", (light_left + 900, light_row),
        target=material, ParameterName=(NAME, RAG_BURN_START_PARAMETER),
        Value=(FLOAT, builder.pure(
            GAMEPLAY_STATICS_CLASS, "GetTimeSeconds", (light_left + 600, light_row + 180), result_type=DOUBLE
        )),
    ))

    sampler_ready, sample_mesh = build_rag_sampler(builder, prepare["then_1"], (light_left, light_row + 1100))
    build_rag_flame(
        builder, sampler_ready, (light_left + 2700, light_row + 1100),
        sample_mesh=sample_mesh, system_variable="RagFireSystem", bone=RAG_FIRE_BONE, component_variable="RagFire",
    )
    build_rag_light(builder, prepare["then_2"], (light_left, light_row + 2400))
    build_rag_light_flicker(builder, sequence["then_5"])


def build_hit_handler(builder: MolotovGraph) -> Node:
    """Record real non-owner hits; never explode an actor during the physics callback."""
    graph = builder.graph
    row = 10600
    event = graph.custom_event("RecordGrenadeHit", EVENT_PARAMETERS["RecordGrenadeHit"], (0, row))
    event.add_pin("OutputDelegate", PinType("delegate"), is_output=True)
    grenade = builder.pure(
        ACTOR_COMPONENT_CLASS, "GetOwner", (300, row + 200),
        result_type=object_type(ACTOR_CLASS), target=event["HitComponent"],
    )
    index = builder.array_call(
        "Array_Find", "Grenades", (560, row + 200), is_pure=True,
        outputs={"ReturnValue": INT}, ItemToFind=(object_type(ACTOR_CLASS), grenade),
    )["ReturnValue"]
    is_known = builder.branch((560, row), builder.math("GreaterEqual_IntInt", (560, row + 400), index, "0", INT, BOOL))
    builder.then(event, is_known)
    player = builder.pure(
        GAMEPLAY_STATICS_CLASS, "GetPlayerPawn", (800, row + 500),
        result_type=object_type(PAWN_CLASS),
    )
    owner = builder.pure(
        ACTOR_CLASS, "GetOwner", (800, row + 650), result_type=object_type(ACTOR_CLASS), target=grenade,
    )
    parent = builder.pure(
        ACTOR_CLASS, "GetAttachParentActor", (800, row + 800),
        result_type=object_type(ACTOR_CLASS), target=grenade,
    )
    non_player_hit = builder.math(
        "NotEqual_ObjectObject", (1060, row + 500), event["OtherActor"], player, object_type(OBJECT_CLASS), BOOL,
    )
    non_owner_hit = builder.math(
        "NotEqual_ObjectObject", (1060, row + 650), event["OtherActor"], owner, object_type(OBJECT_CLASS), BOOL,
    )
    # Weapons and arms are separate actors attached to the pawn; brushing them on release is not an impact.
    other_parent = builder.pure(
        ACTOR_CLASS, "GetAttachParentActor", (800, row + 1150),
        result_type=object_type(ACTOR_CLASS), target=event["OtherActor"],
    )
    non_player_gear_hit = builder.math(
        "NotEqual_ObjectObject", (1060, row + 1150), other_parent, player, object_type(OBJECT_CLASS), BOOL,
    )
    is_detached = builder.negate((1060, row + 800), builder.is_valid((800, row + 1000), parent))
    is_tracked = builder.math(
        "NotEqual_IntInt", (1060, row + 350), builder.item("GrenadeStates", index, (800, row + 350)),
        str(FINISHED), INT, BOOL,
    )
    accept_hit = builder.branch((1580, row), builder.both(
        (1580, row + 500), builder.both((1320, row + 350), is_tracked, is_detached),
        builder.both(
            (1320, row + 650), non_player_hit, builder.both((1320, row + 950), non_owner_hit, non_player_gear_hit)
        ),
    ))
    builder.then(is_known, accept_hit)
    hit = graph.call(
        GAMEPLAY_STATICS_CLASS, "BreakHitResult", (1580, row + 800), is_pure=True,
        inputs={"Hit": HIT_RESULT}, outputs={"ImpactPoint": VECTOR},
    )
    builder.link(event["Hit"], hit["Hit"])
    save_location = builder.then(
        accept_hit, builder.store("GrenadeHitLocations", index, hit["ImpactPoint"], (1840, row))
    )
    builder.then(save_location, builder.store("GrenadeHitPending", index, "true", (2100, row)))
    return event


def build_fire_pool_burns(builder: MolotovGraph, sequence: Node, delta_time: Pin) -> None:
    """Once a second, burn whoever stands in a live patch; forget the patches once all burned out."""
    graph = builder.graph
    row = 4200
    timer = builder.math("Add_DoubleDouble", (500, row + 160), builder.get("PoolTimer", (260, row + 160)), delta_time)
    advance = builder.set("PoolTimer", (700, row), value=timer)
    builder.link(sequence["then_2"], advance["execute"])
    is_due = builder.then(advance, builder.branch(
        (1000, row),
        builder.at_least((1000, row + 160), builder.get("PoolTimer", (760, row + 200)), str(POOL_BURN_INTERVAL_SECONDS)),
    ))
    reset_timer = builder.then(is_due, builder.set("PoolTimer", (1260, row), literal="0.0"))
    reset_count = builder.then(reset_timer, builder.set("LiveFireCount", (1520, row), literal="0"))

    loop = graph.for_each(object_type(APPLY_EFFECT_CLASS), (1800, row))
    builder.link(reset_count["then"], loop["Exec"])
    builder.link(builder.get("FireEffects", (1560, row + 200)), loop["Array"])
    effect = loop["Array Element"]
    is_live = builder.branch((2100, row), builder.is_valid((2100, row + 160), effect))
    builder.link(loop["LoopBody"], is_live["execute"])
    patch = builder.pure(
        ACTOR_COMPONENT_CLASS, "GetOwner", (2100, row + 300), result_type=object_type(ACTOR_CLASS), target=effect
    )
    burn = builder.then(is_live, builder.call_event(
        "BurnNear", (2600, row),
        Location=builder.actor_location((2340, row + 300), patch), Radius=str(POOL_BURN_RADIUS), Effect=effect,
    ))
    builder.then(burn, builder.increment("LiveFireCount", (2900, row)))

    are_all_out = builder.branch((2100, row + 560), builder.int_equals((2100, row + 720), builder.get("LiveFireCount", (1860, row + 720)), 0))
    builder.link(loop["Completed"], are_all_out["execute"])
    builder.then(are_all_out, builder.array_call("Array_Clear", "FireEffects", (2400, row + 560), is_pure=False))


def build_detonate(builder: MolotovGraph) -> None:
    """Lay the fire pool around Location, stretched along Heading, and burn NPCs in the splash."""
    graph = builder.graph
    row = 5600
    event = graph.custom_event("Detonate", EVENT_PARAMETERS["Detonate"], (0, row))
    count = builder.then(event, builder.increment("DetonationCount", (300, row)))

    flat_heading = builder.pure(MATH_CLASS, "Vector_Normal2D", (300, row + 400), result_type=VECTOR, A=(VECTOR, event["Heading"]))
    has_heading = builder.math(
        "Greater_DoubleDouble", (560, row + 520), builder.vector_length((300, row + 520), flat_heading), "0.5", DOUBLE, BOOL
    )
    forward = builder.select_vector((800, row + 400), flat_heading, "1,0,0", has_heading)

    loop = graph.for_each(INT, (600, row))
    builder.link(count["then"], loop["Exec"])
    builder.link(builder.get("PatchRings", (360, row + 200)), loop["Array"])
    ring = loop["Array Element"]

    # The angle and distance feed several pure nodes, so each is rolled once into a variable.
    roll_angle = builder.set(
        "PatchAngle", (900, row), value=builder.random_between((900, row + 160), "0.0", FULL_TURN_RADIANS)
    )
    builder.link(loop["LoopBody"], roll_angle["execute"])
    roll_distance = builder.then(roll_angle, builder.set("PatchDistance", (1200, row), value=builder.random_between(
        (1200, row + 160),
        builder.item("RingDistanceMin", ring, (1200, row + 300)),
        builder.item("RingDistanceMax", ring, (1200, row + 400)),
    )))

    along_offset = builder.math("Multiply_DoubleDouble", (1300, row + 700), builder.math(
        "Cos", (1100, row + 700), builder.get("PatchAngle", (900, row + 700)), None
    ), builder.get("PatchDistance", (1100, row + 800)))
    along = builder.math("Add_DoubleDouble", (1700, row + 700), builder.math(
        "Multiply_DoubleDouble", (1500, row + 700), along_offset, str(SPLASH_ALONG_STRETCH)
    ), str(SPLASH_CARRY))
    across_offset = builder.math("Multiply_DoubleDouble", (1300, row + 950), builder.math(
        "Sin", (1100, row + 950), builder.get("PatchAngle", (900, row + 950)), None
    ), builder.get("PatchDistance", (1100, row + 1050)))
    across = builder.math("Multiply_DoubleDouble", (1500, row + 950), across_offset, str(SPLASH_ACROSS_STRETCH))

    axes = graph.call(
        MATH_CLASS, "BreakVector", (1100, row + 1200), is_pure=True,
        inputs={"InVec": VECTOR}, outputs={"X": DOUBLE, "Y": DOUBLE, "Z": DOUBLE},
    )
    builder.link(forward, axes["InVec"])
    side = builder.pure(
        MATH_CLASS, "MakeVector", (1500, row + 1200), result_type=VECTOR,
        X=(DOUBLE, builder.math("Multiply_DoubleDouble", (1300, row + 1200), axes["Y"], "-1.0")), Y=(DOUBLE, axes["X"]),
    )
    point = builder.add_vectors(
        (2200, row + 800),
        builder.add_vectors(
            (2000, row + 700), event["Location"], builder.scale_vector((1900, row + 800), forward, along)
        ),
        builder.scale_vector((1900, row + 1000), side, across),
    )

    trace = builder.action(
        SYSTEM_CLASS, "LineTraceSingle", (2500, row),
        outputs={"OutHit": HIT_RESULT, "ReturnValue": BOOL},
        Start=(VECTOR, builder.add_vectors((2400, row + 400), point, f"0,0,{GROUND_TRACE_UP}")),
        End=(VECTOR, builder.add_vectors((2400, row + 520), point, f"0,0,-{GROUND_TRACE_DOWN}")),
    )
    builder.then(roll_distance, trace)
    hit = graph.call(
        GAMEPLAY_STATICS_CLASS, "BreakHitResult", (2900, row + 400), is_pure=True,
        inputs={"Hit": HIT_RESULT}, outputs={"Location": VECTOR},
    )
    builder.link(trace["OutHit"], hit["Hit"])
    ground = builder.select_vector((3200, row + 400), hit["Location"], point, trace["ReturnValue"])
    scale = builder.pure(
        MATH_CLASS, "Conv_DoubleToVector", (3200, row + 600), result_type=VECTOR,
        InDouble=(DOUBLE, builder.item("RingScale", ring, (2960, row + 600))),
    )
    transform = builder.pure(
        MATH_CLASS, "MakeTransform", (3500, row + 400), result_type=TRANSFORM,
        Location=(VECTOR, builder.add_vectors((3400, row + 300), ground, f"0,0,-{GROUND_SINK}")), Scale=(VECTOR, scale),
    )

    spawn = builder.then(trace, graph.spawn_actor(FIRE_PATCH_CLASS, (3800, row)))
    builder.link(builder.get("FirePatchClass", (3560, row + 160)), spawn["Class"])
    builder.link(transform, spawn["SpawnTransform"])
    patch = spawn["ReturnValue"]
    lifetime = builder.random_between(
        (4100, row + 300),
        builder.item("RingLifetimeMin", ring, (3860, row + 300)),
        builder.item("RingLifetimeMax", ring, (3860, row + 400)),
    )
    set_lifetime = builder.then(
        spawn, builder.action(ACTOR_CLASS, "SetLifeSpan", (4200, row), target=patch, InLifespan=(FLOAT, lifetime))
    )

    log_pile = graph.get_member_variable(
        BONFIRE_CLASS, BONFIRE_LOG_PILE, object_type(STATIC_MESH_COMPONENT_CLASS), (4300, row + 300)
    )
    builder.link(patch, log_pile["self"])
    hide_log_pile = builder.then(set_lifetime, builder.action(
        SCENE_COMPONENT_CLASS, "SetHiddenInGame", (4500, row),
        target=log_pile[BONFIRE_LOG_PILE], NewHidden=(BOOL, "true"),
    ))
    # SetCollisionEnabled's NewType pin defaults to NoCollision.
    disable_log_pile = builder.then(hide_log_pile, builder.action(
        PRIMITIVE_COMPONENT_CLASS, "SetCollisionEnabled", (4800, row), target=log_pile[BONFIRE_LOG_PILE]
    ))
    burner = graph.get_member_variable(
        FIRE_PATCH_CLASS, FIRE_PATCH_EFFECT, object_type(APPLY_EFFECT_CLASS), (4800, row + 300)
    )
    builder.link(patch, burner["self"])
    add_burner = builder.then(disable_log_pile, builder.append("FireEffects", burner[FIRE_PATCH_EFFECT], (5100, row)))

    # Auto-activation of an inherited template component is not guaranteed on a runtime spawn.
    flames = graph.get_member_variable(
        FIRE_PATCH_CLASS, FIRE_PATCH_FLAMES, object_type(NIAGARA_COMPONENT_CLASS), (5400, row + 300)
    )
    builder.link(patch, flames["self"])
    light_flames = builder.then(add_burner, builder.action(
        ACTOR_COMPONENT_CLASS, "Activate", (5700, row), target=flames[FIRE_PATCH_FLAMES], bReset=(BOOL, "true"),
    ))
    builder.then(light_flames, builder.set("LastFlames", (6000, row), value=flames[FIRE_PATCH_FLAMES]))

    last_effect_index = builder.array_call(
        "Array_LastIndex", "FireEffects", (600, row + 1700), is_pure=True, outputs={"ReturnValue": INT}
    )
    splash = builder.call_event(
        "BurnNear", (900, row + 1500),
        Location=event["Location"], Radius=str(BURN_RADIUS),
        Effect=builder.item("FireEffects", last_effect_index["ReturnValue"], (800, row + 1700)),
    )
    builder.link(loop["Completed"], splash["execute"])
    flames_active = builder.pure(
        ACTOR_COMPONENT_CLASS, "IsActive", (700, row + 2100), result_type=BOOL,
        target=builder.get("LastFlames", (460, row + 2100)),
    )
    summary = builder.concat(
        (1100, row + 1800),
        "detonation-",
        builder.int_text((900, row + 1900), builder.get("DetonationCount", (700, row + 1900))),
        "-burned-",
        builder.int_text((900, row + 2000), builder.get("BurnCount", (700, row + 2000))),
        "-flames-",
        builder.pure(STRING_CLASS, "Conv_BoolToString", (900, row + 2100), result_type=STRING, InBool=(BOOL, flames_active)),
    )
    builder.then(splash, builder.mark((1300, row + 1500), summary))


def build_burn_near(builder: MolotovGraph) -> None:
    """Set alight every living NPC (any Obj but the player) within Radius of Location."""
    graph = builder.graph
    row = 8000
    event = graph.custom_event("BurnNear", EVENT_PARAMETERS["BurnNear"], (0, row))
    find = builder.then(event, builder.action(
        GAMEPLAY_STATICS_CLASS, "GetAllActorsOfClass", (300, row),
        outputs={"OutActors": object_type(OBJ_CLASS, is_array=True)},
        ActorClass=(class_type(ACTOR_CLASS), builder.get("ObjClass", (60, row + 160))),
    ))
    loop = graph.for_each(object_type(OBJ_CLASS), (620, row))
    builder.link(find["then"], loop["Exec"])
    builder.link(find["OutActors"], loop["Array"])
    target = loop["Array Element"]

    distance = builder.pure(
        MATH_CLASS, "Vector_Distance", (1100, row + 200), result_type=DOUBLE,
        V1=(VECTOR, builder.actor_location((860, row + 200), target)), V2=(VECTOR, event["Location"]),
    )
    is_near = builder.math("LessEqual_DoubleDouble", (1340, row + 200), distance, event["Radius"], DOUBLE, BOOL)
    player = builder.pure(GAMEPLAY_STATICS_CLASS, "GetPlayerPawn", (860, row + 400), result_type=object_type(PAWN_CLASS))
    is_npc = builder.math(
        "NotEqual_ObjectObject", (1100, row + 400), target, player,
        object_type(OBJECT_CLASS), BOOL,
    )
    is_alive = builder.pure(OBJ_CLASS, "IsAlive", (1100, row + 560), result_type=BOOL, target=target)
    should_burn = builder.branch(
        (1600, row), builder.both((1600, row + 300), builder.both((1340, row + 400), is_near, is_npc), is_alive)
    )
    builder.link(loop["LoopBody"], should_burn["execute"])
    ignite = builder.then(should_burn, builder.action(
        APPLY_EFFECT_CLASS, "ApplyEffects", (1900, row),
        target=event["Effect"], TargetObject=(object_type(OBJ_CLASS), target),
    ))
    builder.then(ignite, builder.increment("BurnCount", (2200, row)))


def build_mark(builder: MolotovGraph) -> None:
    """Probe marker: an empty folder named Text under the game's Saved folder, while IsProbeLogging."""
    graph = builder.graph
    row = 9000
    event = graph.custom_event("Mark", EVENT_PARAMETERS["Mark"], (0, row))
    is_logging = builder.then(event, builder.branch((300, row), builder.get("IsProbeLogging", (60, row + 160))))
    saved_folder = builder.pure(SYSTEM_CLASS, "GetProjectSavedDirectory", (300, row + 300), result_type=STRING)
    path = builder.concat((560, row + 300), saved_folder, PROBE_FOLDER, event["Text"])
    builder.then(is_logging, builder.action(
        FILE_UTILS_CLASS, "MakeDirectory", (1000, row),
        outputs={"ReturnValue": BOOL}, Path=(STRING, path), bCreateTree=(BOOL, "true"),
    ))

    began = graph.event(SUBSYSTEM_PARENT_CLASS, "OnWorldBeginPlay", {}, (0, row + 600))
    builder.then(began, builder.mark((300, row + 600), "started"))


def build_graph() -> Graph:
    builder = MolotovGraph()
    builder.graph.comment(GRAPH_REVISION, (-400, -400), (600, 120))
    hit_event = build_hit_handler(builder)
    sequence, delta_time = build_tick(builder)
    found_count = build_discovery(builder, sequence, hit_event)
    build_flight_tracking(builder, sequence, delta_time, found_count)
    build_fire_pool_burns(builder, sequence, delta_time)
    build_rag_fire(builder, sequence)
    build_crafting(builder, sequence["then_4"])
    build_detonate(builder)
    build_burn_near(builder)
    build_mark(builder)
    return builder.graph


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_graph.py <output.t3d>")

    graph = build_graph()
    output_path = Path(sys.argv[1])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(graph.render(), encoding="utf-8")
    print(f"GRAPH_T3D nodes={len(graph.nodes)} links={link_count(graph)} -> {output_path}")


if __name__ == "__main__":
    main()
