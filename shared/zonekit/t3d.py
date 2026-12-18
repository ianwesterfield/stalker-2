"""Minimal writer for Unreal Blueprint node clipboard text (T3D), shared by the Zone Kit mods.

Zone Kit's Python cannot create graph nodes, so the Event Graph is authored as
the text Unreal puts on the clipboard when nodes are copied. Pasting rebuilds
each node from its class defaults and re-attaches links by pin name, so every
linked pin must use the engine's exact pin name and a compatible pin type.
Pins a node gets from its function signature may be left out; pasting adds them with their defaults.

Object/class pin defaults (DefaultObject) are deliberately unsupported: Zone Kit drops them on
paste, so asset references must come from Blueprint variables whose class defaults Python sets.
"""

import hashlib
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

PIN_TRAILER = (
    "PersistentGuid=00000000000000000000000000000000,bHidden=False,bNotConnectable=False,"
    "bDefaultValueIsReadOnly=False,bDefaultValueIsIgnored=False,bAdvancedView=False,bOrphanedPin=False,"
)


@dataclass(frozen=True)
class PinType:
    category: str
    sub_category: str = ""
    sub_category_object: str = ""
    is_array: bool = False
    is_reference: bool = False
    is_const: bool = False

    def as_array(self, is_reference: bool = False) -> "PinType":
        return PinType(self.category, self.sub_category, self.sub_category_object, True, is_reference)

    def as_reference(self, is_const: bool = False) -> "PinType":
        return PinType(self.category, self.sub_category, self.sub_category_object, self.is_array, True, is_const)

    def render(self) -> str:
        sub_object = f'"{self.sub_category_object}"' if self.sub_category_object else "None"
        container = "Array" if self.is_array else "None"
        single_precision = "True" if self.sub_category == "float" else "False"

        return (
            f'PinType.PinCategory="{self.category}",PinType.PinSubCategory="{self.sub_category}",'
            f"PinType.PinSubCategoryObject={sub_object},PinType.PinSubCategoryMemberReference=(),"
            f"PinType.PinValueType=(),PinType.ContainerType={container},PinType.bIsReference={self.is_reference},"
            f"PinType.bIsConst={self.is_const},PinType.bIsWeakPointer=False,PinType.bIsUObjectWrapper=False,"
            f"PinType.bSerializeAsSinglePrecisionFloat={single_precision},"
        )

    def render_user_defined(self) -> str:
        """The nested FEdGraphPinType form custom events store their parameters in."""
        sub_object = f',PinSubCategoryObject="{self.sub_category_object}"' if self.sub_category_object else ""
        container = ",ContainerType=Array" if self.is_array else ""
        reference = ",bIsReference=True" if self.is_reference else ""
        const = ",bIsConst=True" if self.is_const else ""
        return f'(PinCategory="{self.category}",PinSubCategory="{self.sub_category}"{sub_object}{container}{reference}{const})'


def object_type(class_path: str, is_array: bool = False) -> PinType:
    return PinType("object", "", f"/Script/CoreUObject.Class'{class_path}'", is_array)


def class_type(class_path: str) -> PinType:
    return PinType("class", "", f"/Script/CoreUObject.Class'{class_path}'")


def struct_type(struct_path: str) -> PinType:
    return PinType("struct", "", f"/Script/CoreUObject.ScriptStruct'{struct_path}'")


def enum_type(enum_path: str) -> PinType:
    return PinType("byte", "", f"/Script/CoreUObject.Enum'{enum_path}'")


EXEC = PinType("exec")
INSTANCED_STRUCT = "/Script/CoreUObject.InstancedStruct"
BOOL = PinType("bool")
INT = PinType("int")
DOUBLE = PinType("real", "double")
FLOAT = PinType("real", "float")
NAME = PinType("name")
STRING = PinType("string")
VECTOR = struct_type("/Script/CoreUObject.Vector")

ARRAY_CLASS = "/Script/Engine.KismetArrayLibrary"
MATH_CLASS = "/Script/Engine.KismetMathLibrary"
SYSTEM_CLASS = "/Script/Engine.KismetSystemLibrary"


@dataclass(eq=False)
class Pin:
    node: "Node"
    name: str
    pin_type: PinType
    is_output: bool
    default_value: str | None = None
    pin_id: str = field(default_factory=lambda: uuid.uuid4().hex.upper())
    links: list["Pin"] = field(default_factory=list)

    def render(self) -> str:
        parts = [f"PinId={self.pin_id}", f'PinName="{self.name}"']

        if self.is_output:
            parts.append('Direction="EGPD_Output"')

        text = ",".join(parts) + "," + self.pin_type.render()

        if self.default_value is not None:
            text += f'DefaultValue="{self.default_value}",'

        if self.links:
            linked = "".join(f"{linked_pin.node.name} {linked_pin.pin_id}," for linked_pin in self.links)
            text += f"LinkedTo=({linked}),"

        return f"   CustomProperties Pin ({text}{PIN_TRAILER})"


@dataclass(eq=False)
class Node:
    node_class: str
    name: str
    properties: list[str]
    position_x: int
    position_y: int
    pins: dict[str, Pin] = field(default_factory=dict)
    node_guid: str | None = None

    def add_pin(self, name: str, pin_type: PinType, is_output: bool = False,
                default_value: str | None = None) -> Pin:
        if name in self.pins:
            raise ValueError(f"{self.name} already has pin {name}")

        pin = Pin(self, name, pin_type, is_output, default_value)
        self.pins[name] = pin
        return pin

    def __getitem__(self, pin_name: str) -> Pin:
        return self.pins[pin_name]

    def render(self) -> str:
        lines = [f'Begin Object Class={self.node_class} Name="{self.name}"']
        lines += [f"   {line}" for line in self.properties]
        lines += [
            f"   NodePosX={self.position_x}",
            f"   NodePosY={self.position_y}",
            f"   NodeGuid={self.node_guid or uuid.uuid4().hex.upper()}",
        ]
        lines += [pin.render() for pin in self.pins.values()]
        lines.append("End Object")
        return "\n".join(lines)


def class_reference(class_path: str) -> str:
    return f"/Script/CoreUObject.Class'{class_path}'"


class Graph:
    def __init__(self) -> None:
        self.nodes: list[Node] = []
        self.name_counts: dict[str, int] = {}
        self.event_guids: dict[str, str] = {}

    def add_node(self, node_class: str, properties: list[str], position: tuple[int, int]) -> Node:
        short_name = node_class.rsplit(".", 1)[-1]
        index = self.name_counts.get(short_name, 0)
        self.name_counts[short_name] = index + 1
        node = Node(node_class, f"{short_name}_{index}", properties, position[0], position[1])
        self.nodes.append(node)
        return node

    def link(self, source: Pin, target: Pin) -> None:
        if not source.is_output or target.is_output:
            raise ValueError(
                f"link must go output -> input: {source.node.name}.{source.name} -> {target.node.name}.{target.name}"
            )

        source.links.append(target)
        target.links.append(source)

    def render(self) -> str:
        return "\n".join(node.render() for node in self.nodes) + "\n"

    def fingerprint(self) -> str:
        """A digest of the paste that is the same each time the same graph is generated.

        Pin, node and event ids are random on every run, so each is replaced by its order of
        first appearance before hashing. Graphs with the same fingerprint paste identically.
        """
        order: dict[str, str] = {}
        paste = re.sub(r"\b[0-9A-F]{32}\b", lambda found: order.setdefault(found.group(), f"{len(order):05}"), self.render())
        return hashlib.sha256(paste.encode()).hexdigest()[:16]

    # Node builders. Pin names are the engine's own (UEdGraphSchema_K2 and each K2Node).

    def comment(self, text: str, position, size: tuple[int, int]) -> Node:
        return self.add_node(
            "/Script/UnrealEd.EdGraphNode_Comment",
            [f"NodeWidth={size[0]}", f"NodeHeight={size[1]}", f'NodeComment="{text}"'],
            position,
        )

    def event(self, owner_class: str, event_name: str, outputs: dict[str, PinType], position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_Event",
            [
                f'EventReference=(MemberParent="{class_reference(owner_class)}",MemberName="{event_name}")',
                "bOverrideFunction=True",
            ],
            position,
        )
        node.add_pin("then", EXEC, is_output=True)

        for pin_name, pin_type in outputs.items():
            node.add_pin(pin_name, pin_type, is_output=True)

        return node

    def call(self, owner_class: str, function_name: str, position, *, is_pure: bool,
             target_type: PinType | None = None, inputs: dict[str, PinType] | None = None,
             outputs: dict[str, PinType] | None = None, defaults: dict[str, str] | None = None) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_CallFunction",
            [f'FunctionReference=(MemberParent="{class_reference(owner_class)}",MemberName="{function_name}")'],
            position,
        )

        if not is_pure:
            node.add_pin("execute", EXEC)
            node.add_pin("then", EXEC, is_output=True)

        if target_type is not None:
            node.add_pin("self", target_type)

        defaults = defaults or {}

        for pin_name, pin_type in (inputs or {}).items():
            node.add_pin(pin_name, pin_type, default_value=defaults.get(pin_name))

        for pin_name, pin_type in (outputs or {}).items():
            node.add_pin(pin_name, pin_type, is_output=True)

        return node

    def get_variable(self, variable_name: str, pin_type: PinType, position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_VariableGet",
            [f'VariableReference=(MemberName="{variable_name}",bSelfContext=True)'],
            position,
        )
        node.add_pin(variable_name, pin_type, is_output=True)
        return node

    def get_member_variable(self, owner_class: str, variable_name: str, pin_type: PinType, position) -> Node:
        """Reads a variable of another Blueprint's instance, wired into the "self" pin."""
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_VariableGet",
            [f'VariableReference=(MemberParent="{class_reference(owner_class)}",MemberName="{variable_name}")'],
            position,
        )
        node.add_pin("self", object_type(owner_class))
        node.add_pin(variable_name, pin_type, is_output=True)
        return node

    def set_member_variable(self, owner_class: str, variable_name: str, pin_type: PinType, position, *,
                            default_value: str | None = None) -> Node:
        """Writes a variable of another class's instance, wired into the "self" pin."""
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_VariableSet",
            [f'VariableReference=(MemberParent="{class_reference(owner_class)}",MemberName="{variable_name}")'],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("self", object_type(owner_class))
        node.add_pin(variable_name, pin_type, default_value=default_value)
        node.add_pin("Output_Get", pin_type, is_output=True)
        return node

    def create_widget(self, widget_class: str, position) -> Node:
        """Create Widget from a class pin; link the class from a variable (class pin defaults do not paste)."""
        node = self.add_node("/Script/UMGEditor.K2Node_CreateWidget", [], position)
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("Class", class_type("/Script/UMG.UserWidget"))
        node.add_pin("OwningPlayer", object_type("/Script/Engine.PlayerController"))
        node.add_pin("ReturnValue", object_type(widget_class), is_output=True)
        return node

    def get_array_item(self, element_type: PinType, position) -> Node:
        node = self.add_node("/Script/BlueprintGraph.K2Node_GetArrayItem", ["bReturnByRefDesired=False"], position)
        node.add_pin("Array", element_type.as_array(is_reference=True))
        node.add_pin("Dimension 1", INT)
        node.add_pin("Output", element_type, is_output=True)
        return node

    def set_variable(self, variable_name: str, pin_type: PinType, position, *,
                     default_value: str | None = None) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_VariableSet",
            [f'VariableReference=(MemberName="{variable_name}",bSelfContext=True)'],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin(variable_name, pin_type, default_value=default_value)
        node.add_pin("Output_Get", pin_type, is_output=True)
        return node

    def branch(self, position) -> Node:
        node = self.add_node("/Script/BlueprintGraph.K2Node_IfThenElse", [], position)
        node.add_pin("execute", EXEC)
        node.add_pin("Condition", BOOL, default_value="true")
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("else", EXEC, is_output=True)
        return node

    def sequence(self, output_count: int, position) -> Node:
        node = self.add_node("/Script/BlueprintGraph.K2Node_ExecutionSequence", [], position)
        node.add_pin("execute", EXEC)

        for output_index in range(output_count):
            node.add_pin(f"then_{output_index}", EXEC, is_output=True)

        return node

    def switch_string(self, cases: list[str], position) -> Node:
        quoted_cases = ",".join(f'"{case}"' for case in cases)
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_SwitchString",
            [f"PinNames=({quoted_cases})", "bIsCaseSensitive=False"],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("Selection", STRING)
        node.add_pin("Default", EXEC, is_output=True)

        for case in cases:
            node.add_pin(case, EXEC, is_output=True)

        return node

    def cast(self, target_class: str, cast_pin_name: str, position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_DynamicCast",
            [f'TargetType="{class_reference(target_class)}"'],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("CastFailed", EXEC, is_output=True)
        node.add_pin("Object", object_type("/Script/CoreUObject.Object"))
        node.add_pin(cast_pin_name, object_type(target_class), is_output=True)
        return node

    def break_struct(self, struct_path: str, input_pin_name: str, outputs: dict[str, PinType], position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_BreakStruct",
            [f"StructType=\"/Script/CoreUObject.ScriptStruct'{struct_path}'\""],
            position,
        )
        node.add_pin(input_pin_name, struct_type(struct_path))

        for pin_name, pin_type in outputs.items():
            node.add_pin(pin_name, pin_type, is_output=True)

        return node

    def make_struct(self, struct_path: str, output_pin_name: str, inputs: dict[str, PinType], position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_MakeStruct",
            [f"StructType=\"/Script/CoreUObject.ScriptStruct'{struct_path}'\""],
            position,
        )

        for pin_name, pin_type in inputs.items():
            node.add_pin(pin_name, pin_type)

        node.add_pin(output_pin_name, struct_type(struct_path), is_output=True)
        return node

    def instanced_struct(self, function_name: str, value_type: PinType, position) -> Node:
        """MakeInstancedStruct / GetInstancedStructValue: only K2Node_InstancedStruct pastes (not CallFunction)."""
        library = "/Script/Engine.BlueprintInstancedStructLibrary"
        properties = [f'FunctionReference=(MemberParent="{class_reference(library)}",MemberName="{function_name}")']
        is_get = function_name == "GetInstancedStructValue"

        if is_get:
            properties.append("bWantsEnumToExecExpansion=True")

        node = self.add_node("/Script/BlueprintGraph.K2Node_InstancedStruct", properties, position)
        node.add_pin("execute", EXEC)

        if is_get:
            node.add_pin("Valid", EXEC, is_output=True)
            node.add_pin("NotValid", EXEC, is_output=True)
            node.add_pin("InstancedStruct", struct_type(INSTANCED_STRUCT).as_reference())
            node.add_pin("Value", value_type, is_output=True)
        else:
            node.add_pin("then", EXEC, is_output=True)
            node.add_pin("Value", value_type)
            node.add_pin("ReturnValue", struct_type(INSTANCED_STRUCT), is_output=True)

        return node

    def for_each(self, element_type: PinType, position) -> Node:
        macros = "/Engine/EditorBlueprintResources/StandardMacros.StandardMacros"
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_MacroInstance",
            [
                f"MacroGraphReference=(MacroGraph=\"/Script/Engine.EdGraph'{macros}:ForEachLoop'\","
                f"GraphBlueprint=\"/Script/Engine.Blueprint'{macros}'\",GraphGuid=99DBFD5540A796041F72A5A9DA655026)"
            ],
            position,
        )
        node.add_pin("Exec", EXEC)
        node.add_pin("Array", element_type.as_array())
        node.add_pin("LoopBody", EXEC, is_output=True)
        node.add_pin("Array Element", element_type, is_output=True)
        node.add_pin("Array Index", INT, is_output=True)
        node.add_pin("Completed", EXEC, is_output=True)
        return node

    def custom_event(self, event_name: str, parameters: dict[str, PinType], position, *,
                     is_bindable: bool = False) -> Node:
        """An event the graph itself calls (see call_custom_event); its parameters become output pins.

        A bindable event also has the delegate pin that a Bind Event node links to.
        """
        user_defined_pins = [
            f'CustomProperties UserDefinedPin (PinName="{pin_name}",PinType={pin_type.render_user_defined()},'
            "DesiredPinDirection=EGPD_Output)"
            for pin_name, pin_type in parameters.items()
        ]
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_CustomEvent",
            [f'CustomFunctionName="{event_name}"', *user_defined_pins],
            position,
        )
        node.node_guid = self.event_guids.setdefault(event_name, uuid.uuid4().hex.upper())

        if is_bindable:
            node.add_pin("OutputDelegate", PinType("delegate"), is_output=True)

        node.add_pin("then", EXEC, is_output=True)

        for pin_name, pin_type in parameters.items():
            node.add_pin(pin_name, pin_type, is_output=True)

        return node

    def call_custom_event(self, event_name: str, parameters: dict[str, PinType], position) -> Node:
        # Unreal matches pasted calls to custom events by the event node's GUID, not just its name.
        event_guid = self.event_guids.setdefault(event_name, uuid.uuid4().hex.upper())
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_CallFunction",
            [f'FunctionReference=(MemberName="{event_name}",MemberGuid={event_guid},bSelfContext=True)'],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)

        for pin_name, pin_type in parameters.items():
            node.add_pin(pin_name, pin_type)

        return node

    def bind_event(self, owner_class: str, delegate_name: str, position) -> Node:
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_AddDelegate",
            [f'DelegateReference=(MemberParent="{class_reference(owner_class)}",MemberName="{delegate_name}")'],
            position,
        )
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("self", object_type(owner_class))
        node.add_pin("Delegate", PinType("delegate"))
        return node

    def array_function(self, function_name: str, element_type: PinType, position, *, is_pure: bool,
                       inputs: dict[str, PinType] | None = None,
                       outputs: dict[str, PinType] | None = None,
                       defaults: dict[str, str] | None = None) -> Node:
        """KismetArrayLibrary call; its wildcard pins take their types from the linked array."""
        node = self.add_node(
            "/Script/BlueprintGraph.K2Node_CallArrayFunction",
            [f'FunctionReference=(MemberParent="{class_reference(ARRAY_CLASS)}",MemberName="{function_name}")'],
            position,
        )

        if not is_pure:
            node.add_pin("execute", EXEC)
            node.add_pin("then", EXEC, is_output=True)

        node.add_pin("TargetArray", element_type.as_array(is_reference=True))
        defaults = defaults or {}

        for pin_name, pin_type in (inputs or {}).items():
            node.add_pin(pin_name, pin_type, default_value=defaults.get(pin_name))

        for pin_name, pin_type in (outputs or {}).items():
            node.add_pin(pin_name, pin_type, is_output=True)

        return node

    def spawn_actor(self, actor_class: str, position) -> Node:
        """SpawnActor from a class pin; link the class from a variable (class pin defaults do not paste)."""
        node = self.add_node("/Script/BlueprintGraph.K2Node_SpawnActorFromClass", [], position)
        node.add_pin("execute", EXEC)
        node.add_pin("then", EXEC, is_output=True)
        node.add_pin("Class", class_type(actor_class))
        node.add_pin("SpawnTransform", struct_type("/Script/CoreUObject.Transform"))
        node.add_pin("ReturnValue", object_type(actor_class), is_output=True)
        return node


class GraphBuilder:
    """Thin vocabulary over Graph so a generator reads like the Blueprint it produces.

    variable_type maps the Blueprint's member variable names to their pin types.
    """

    def __init__(self, variable_type: Callable[[str], PinType]) -> None:
        self.graph = Graph()
        self.variable_type = variable_type

    def link(self, source: Pin, target: Pin) -> None:
        self.graph.link(source, target)

    def then(self, previous: Node, next_node: Node, exec_pin: str = "then") -> Node:
        # Macro instances such as ForEachLoop name their entry pin "Exec".
        entry_pin = "execute" if "execute" in next_node.pins else "Exec"
        self.graph.link(previous[exec_pin], next_node[entry_pin])
        return next_node

    def get(self, variable_name: str, position) -> Pin:
        return self.graph.get_variable(variable_name, self.variable_type(variable_name), position)[variable_name]

    def set(self, variable_name: str, position, *, value: Pin | None = None, literal: str | None = None) -> Node:
        node = self.graph.set_variable(
            variable_name, self.variable_type(variable_name), position, default_value=literal
        )

        if value is not None:
            self.link(value, node[variable_name])

        return node

    def math(self, function_name: str, position, a: Pin | str, b: Pin | str | None = None,
             operand_type: PinType = DOUBLE, result_type: PinType = DOUBLE) -> Pin:
        operands = {"A": a} if b is None else {"A": a, "B": b}
        node = self.graph.call(
            MATH_CLASS,
            function_name,
            position,
            is_pure=True,
            inputs={name: operand_type for name in operands},
            outputs={"ReturnValue": result_type},
            defaults={name: value for name, value in operands.items() if isinstance(value, str)},
        )

        for name, value in operands.items():
            if isinstance(value, Pin):
                self.link(value, node[name])

        return node["ReturnValue"]

    def both(self, position, a: Pin, b: Pin) -> Pin:
        return self.math("BooleanAND", position, a, b, BOOL, BOOL)

    def either(self, position, a: Pin, b: Pin) -> Pin:
        return self.math("BooleanOR", position, a, b, BOOL, BOOL)

    def negate(self, position, value: Pin) -> Pin:
        return self.math("Not_PreBool", position, value, None, BOOL, BOOL)

    def at_least(self, position, a: Pin, b: Pin | str) -> Pin:
        return self.math("GreaterEqual_DoubleDouble", position, a, b, DOUBLE, BOOL)

    def branch(self, position, condition: Pin) -> Node:
        node = self.graph.branch(position)
        self.link(condition, node["Condition"])
        return node

    def is_valid(self, position, value: Pin) -> Pin:
        node = self.graph.call(
            SYSTEM_CLASS, "IsValid", position, is_pure=True,
            inputs={"Object": object_type("/Script/CoreUObject.Object")}, outputs={"ReturnValue": BOOL},
        )
        self.link(value, node["Object"])
        return node["ReturnValue"]


def link_count(graph: Graph) -> int:
    return sum(len(pin.links) for node in graph.nodes for pin in node.pins.values()) // 2
