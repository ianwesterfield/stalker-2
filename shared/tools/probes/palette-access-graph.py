"""Paste-ready compile test: can a Zone Kit Blueprint retarget one weather preset's horizon curve?

Writes Event Graph clipboard text for a custom event that walks
WeatherController.SourcePreset -> WeatherState.SkySphere.HorizonColor.Curve, swaps in the same
preset's zenith curve with "Set Members in" nodes, and writes WeatherState back onto the preset.
This mirrors SkyPaletteProbe v9, which proved the swap renders when UE4SS makes it.

Paste into the Event Graph of a scratch Actor Blueprint in Zone Kit and press Compile. Pins that
Blueprints cannot see are missing after the paste, and their links drop or the compile fails.
Nothing has to run: this checks Blueprint access only. Delete the scratch Blueprint afterwards.

Usage: python palette-access-graph.py <output.txt>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared" / "zonekit"))

from t3d import EXEC, Graph, Node, class_reference, object_type, struct_type

CONTROLLER_CLASS = "/Script/Stalker2.WeatherController"
PRESET_CLASS = "/Script/Stalker2.WeatherPresetDataAsset"
CURVE_CLASS = "/Script/Engine.CurveLinearColor"
WEATHER_STATE = "/Script/Stalker2.WeatherState"
SKY_SPHERE_STATE = "/Script/Stalker2.SkySphereState"
COLOR_PARAMETER = "/Script/Stalker2.LinearColorParameter"


def set_fields(graph: Graph, struct_path: str, field_name: str, field_type, position) -> Node:
    struct_reference = f"/Script/CoreUObject.ScriptStruct'{struct_path}'"
    node = graph.add_node(
        "/Script/BlueprintGraph.K2Node_SetFieldsInStruct",
        [
            f'StructType="{struct_reference}"',
            f'ShowPinForProperties(0)=(PropertyName="{field_name}",bShowPin=True,bCanToggleVisibility=True)',
        ],
        position,
    )
    node.add_pin("execute", EXEC)
    node.add_pin("then", EXEC, is_output=True)
    node.add_pin("StructRef", struct_type(struct_path).as_reference())
    node.add_pin(field_name, field_type)
    node.add_pin("StructOut", struct_type(struct_path), is_output=True)
    return node


def set_member(graph: Graph, owner_class: str, variable_name: str, value_type, position) -> Node:
    node = graph.add_node(
        "/Script/BlueprintGraph.K2Node_VariableSet",
        [f'VariableReference=(MemberParent="{class_reference(owner_class)}",MemberName="{variable_name}")'],
        position,
    )
    node.add_pin("execute", EXEC)
    node.add_pin("then", EXEC, is_output=True)
    node.add_pin("self", object_type(owner_class))
    node.add_pin(variable_name, value_type)
    node.add_pin("Output_Get", value_type, is_output=True)
    return node


def build_graph() -> Graph:
    graph = Graph()
    graph.comment("Palette access test: compile only, then delete", (-40, -120), (2600, 760))

    event = graph.custom_event("PaletteAccessTest", {"Controller": object_type(CONTROLLER_CLASS)}, (0, 0))
    preset = graph.get_member_variable(CONTROLLER_CLASS, "SourcePreset", object_type(PRESET_CLASS), (0, 200))
    graph.link(event["Controller"], preset["self"])

    state = graph.get_member_variable(PRESET_CLASS, "WeatherState", struct_type(WEATHER_STATE), (320, 200))
    graph.link(preset["SourcePreset"], state["self"])

    state_parts = graph.break_struct(
        WEATHER_STATE, "WeatherState", {"SkySphere": struct_type(SKY_SPHERE_STATE)}, (640, 200)
    )
    graph.link(state["WeatherState"], state_parts["WeatherState"])

    sky_parts = graph.break_struct(
        SKY_SPHERE_STATE, "SkySphereState",
        {"HorizonColor": struct_type(COLOR_PARAMETER), "ZenithColor": struct_type(COLOR_PARAMETER)},
        (960, 200),
    )
    graph.link(state_parts["SkySphere"], sky_parts["SkySphereState"])

    zenith_parts = graph.break_struct(
        COLOR_PARAMETER, "LinearColorParameter", {"Curve": object_type(CURVE_CLASS)}, (1280, 360)
    )
    graph.link(sky_parts["ZenithColor"], zenith_parts["LinearColorParameter"])

    horizon = set_fields(graph, COLOR_PARAMETER, "Curve", object_type(CURVE_CLASS), (1280, 0))
    graph.link(event["then"], horizon["execute"])
    graph.link(sky_parts["HorizonColor"], horizon["StructRef"])
    graph.link(zenith_parts["Curve"], horizon["Curve"])

    sky = set_fields(graph, SKY_SPHERE_STATE, "HorizonColor", struct_type(COLOR_PARAMETER), (1600, 0))
    graph.link(horizon["then"], sky["execute"])
    graph.link(state_parts["SkySphere"], sky["StructRef"])
    graph.link(horizon["StructOut"], sky["HorizonColor"])

    weather = set_fields(graph, WEATHER_STATE, "SkySphere", struct_type(SKY_SPHERE_STATE), (1920, 0))
    graph.link(sky["then"], weather["execute"])
    graph.link(state["WeatherState"], weather["StructRef"])
    graph.link(sky["StructOut"], weather["SkySphere"])

    write_back = set_member(graph, PRESET_CLASS, "WeatherState", struct_type(WEATHER_STATE), (2240, 0))
    graph.link(weather["then"], write_back["execute"])
    graph.link(preset["SourcePreset"], write_back["self"])
    graph.link(weather["StructOut"], write_back["WeatherState"])
    return graph


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python palette-access-graph.py <output.txt>")

    Path(sys.argv[1]).write_text(build_graph().render(), encoding="utf-8")


if __name__ == "__main__":
    main()
