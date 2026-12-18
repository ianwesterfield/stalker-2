"""Write the preset curve probe's Event Graph to a T3D file.

The probe retargets curve references inside the game's weather presets with the engine's `set`
console command, which Time Zone already uses for the sun curve. Once a second it sends one phase:

  original  each preset's own sun and sky light color curves, by preset object name
  magenta   a constant magenta curve from the probe plugin, by preset object name
  green     a constant green curve, sent once for the whole preset class

Usage: python preset-curve-probe-graph.py <output.t3d>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "zonekit"))

from t3d import BOOL, DOUBLE, FLOAT, STRING, SYSTEM_CLASS, Graph, GraphBuilder, Node

PLUGIN_ROOT = "/PresetCurveProbe"
MAGENTA_CURVE = "C_ProbeMagenta"
GREEN_CURVE = "C_ProbeGreen"
PRESET_CLASS = "WeatherPresetDataAsset"
SUBSYSTEM = "/Script/Stalker2.ModWorldSubsystem"
GAMEPLAY = "/Script/Engine.GameplayStatics"
TIMER = "CommandTimer"
COMMAND_INTERVAL_SECONDS = 1.0
# One loop is 60 seconds: original 20, magenta 10, green 20, magenta 10.
PHASE_RADIANS_PER_SECOND = 0.10472

# Verified against every preset's exported WeatherState in Zone Kit (2026-12-15): each one keeps its
# curves in /Game/light/Curves/<Weather>/ under <Weather><Field> names.
WEATHERS = (
    "CalmBeforeEmission", "Clearly", "Cloudy", "Emission", "Fogy",
    "LightRainy", "Rainy", "Stormy", "Thundery", "Underground",
)
# Only the named fields change: struct import text leaves the other 95 curve references in place.
LIGHT_FIELDS = "(DirLight=(Light=(LightColor=(Curve={light}))),SkyLight=(SkyLightColor=(Curve={sky})))"


def asset_reference(folder: str, name: str) -> str:
    return f"{folder}/{name}.{name}"


def original_command(weather: str) -> str:
    folder = f"/Game/light/Curves/{weather}"
    fields = LIGHT_FIELDS.format(
        light=asset_reference(folder, f"{weather}LightColor"),
        sky=asset_reference(folder, f"{weather}SkyLightColor"),
    )
    return f"set DA_{weather}Preset WeatherState {fields}"


def probe_command(target: str, curve_name: str) -> str:
    curve = asset_reference(PLUGIN_ROOT, curve_name)
    return f"set {target} WeatherState {LIGHT_FIELDS.format(light=curve, sky=curve)}"


def phase_commands() -> dict[str, list[str]]:
    return {
        "original": [original_command(weather) for weather in WEATHERS],
        "magenta": [probe_command(f"DA_{weather}Preset", MAGENTA_CURVE) for weather in WEATHERS],
        "green": [probe_command(PRESET_CLASS, GREEN_CURVE)],
    }


def send_commands(builder: GraphBuilder, previous: Node, exec_pin: str, commands: list[str], row: int) -> None:
    for column, command in enumerate(commands):
        node = builder.graph.call(
            SYSTEM_CLASS, "ExecuteConsoleCommand", (2400 + column * 420, row), is_pure=False,
            inputs={"Command": STRING}, defaults={"Command": command},
        )
        builder.then(previous, node, exec_pin)
        previous, exec_pin = node, "then"


def build_graph() -> Graph:
    builder = GraphBuilder({TIMER: DOUBLE}.__getitem__)
    graph = builder.graph
    commands = phase_commands()

    tick = graph.event(SUBSYSTEM, "OnTick", {"DeltaTime": FLOAT}, (0, 0))
    elapsed = builder.math("Add_DoubleDouble", (0, 220), builder.get(TIMER, (-260, 260)), tick["DeltaTime"])
    count_time = builder.set(TIMER, (320, 0), value=elapsed)
    graph.link(tick["then"], count_time["execute"])

    is_due = builder.at_least((620, 220), builder.get(TIMER, (380, 260)), str(COMMAND_INTERVAL_SECONDS))
    gate = builder.then(count_time, builder.branch((880, 0), is_due))
    restart_timer = builder.then(gate, builder.set(TIMER, (1140, 0), literal="0.0"))

    clock = graph.call(GAMEPLAY, "GetTimeSeconds", (880, 420), is_pure=True, outputs={"ReturnValue": DOUBLE})
    angle = builder.math("Multiply_DoubleDouble", (1140, 420), clock["ReturnValue"], str(PHASE_RADIANS_PER_SECOND))
    wave = builder.math("Sin", (1400, 420), angle)
    is_original = builder.math("Less_DoubleDouble", (1660, 300), wave, "-0.5", result_type=BOOL)
    is_green = builder.at_least((1660, 520), wave, "0.5")

    original_phase = builder.then(restart_timer, builder.branch((1900, 0), is_original))
    green_phase = builder.then(original_phase, builder.branch((2140, 260), is_green), "else")
    send_commands(builder, original_phase, "then", commands["original"], 0)
    send_commands(builder, green_phase, "then", commands["green"], 260)
    send_commands(builder, green_phase, "else", commands["magenta"], 520)
    return graph


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python preset-curve-probe-graph.py <output.t3d>")

    Path(sys.argv[1]).write_text(build_graph().render(), encoding="utf-8")
