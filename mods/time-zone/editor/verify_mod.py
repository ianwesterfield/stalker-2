"""Zone Kit (headless) recompile + save of the mod's Blueprints, then a cook-readiness check.

  * ticking is enabled and every CLASS_DEFAULTS / VALUE_DEFAULTS value is set
  * each pasted Event Graph compiled: Python cannot enumerate graph nodes, but a compiled Blueprint
    with event-graph nodes carries an ExecuteUbergraph function in its saved package
  * the settings actor contains this mod's registration, not just S2MM's template graph
  * BP_TimeZone's graph carries the current GRAPH_REVISION comment (no stale paste) and its console
    command literals survived the paste with their spaces
  * the ModWorldSubsystemDataAsset that Zone Kit's Package wrote lists both subsystems
Compiler errors surface as LogBlueprint/[Compiler] lines that scripts/pipeline.ps1 gates on.
"""

import os
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "shared", "zonekit"))

from blueprint_spec import (  # noqa: E402
    BLUEPRINT_CLASS,
    BLUEPRINT_PATH,
    CLASS_DEFAULTS,
    GRAPH_REVISION,
    PLUGIN_NAME,
    S2MM_MOD_ID,
    S2MM_PROVIDER_PATH,
    S2MM_STARTER_CLASS,
    S2MM_STARTER_PATH,
    SET_TIME_SPEED_COMMAND,
    SET_WEATHER_TIME_COMMAND,
    VALUE_DEFAULTS,
    VANILLA_TIME_SPEED,
)
from subsystem_data import subsystem_data_problems  # noqa: E402

PASTED_BLUEPRINTS = [BLUEPRINT_PATH, S2MM_PROVIDER_PATH, S2MM_STARTER_PATH]
COMMAND_LITERALS = [
    f"{SET_WEATHER_TIME_COMMAND} ",
    " ",
    f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}",
]


def report(message: str) -> None:
    unreal.log(f"VERIFY {message}")


def package_file(asset_path: str) -> str:
    relative_path = asset_path.removeprefix(f"/{PLUGIN_NAME}/")
    return os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "Content", f"{relative_path}.uasset")


def check_class_defaults(class_defaults: unreal.Object) -> list[str]:
    problems = []

    if not class_defaults.get_editor_property("is_tick_enabled"):
        problems.append("bIsTickEnabled is off")

    for variable_name, class_path in CLASS_DEFAULTS.items():
        reference = class_defaults.get_editor_property(variable_name)

        if reference is None or reference.get_path_name() != class_path:
            problems.append(f"{variable_name} default is {reference}")

    for variable_name, expected in VALUE_DEFAULTS.items():
        stored = class_defaults.get_editor_property(variable_name)

        if stored != expected:
            problems.append(f"{variable_name} default is {stored}, expected {expected}")

    return problems


def has_fstring(package_data: bytes, text: str) -> bool:
    # Unreal stores an ASCII FString as its little-endian length and null-terminated bytes.
    literal = text.encode("ascii") + b"\0"
    return (len(literal).to_bytes(4, "little") + literal) in package_data


def has_s2mm_registration(package_data: bytes, mod_id: str) -> bool:
    return b"S2MM_AddMod\0" in package_data and has_fstring(package_data, mod_id)


def blueprint_status(blueprint: unreal.Blueprint) -> str:
    # UBlueprint::Status is not always reflected; the cook log's [Compiler] lines are the fallback gate.
    try:
        return str(blueprint.get_editor_property("status"))
    except Exception:
        return "unavailable"


def compile_and_check(asset_path: str) -> list[str]:
    blueprint = unreal.load_asset(asset_path)

    if blueprint is None:
        return [f"{asset_path} not found (run pipeline.ps1 -Setup)"]

    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
    status = blueprint_status(blueprint)
    report(f"STATUS {asset_path} {status}")
    problems = []

    if "ERROR" in status.upper():
        problems.append(f"{asset_path} compile status {status}")

    blueprint_name = asset_path.rsplit("/", 1)[-1]

    with open(package_file(asset_path), "rb") as package:
        package_data = package.read()

    if f"ExecuteUbergraph_{blueprint_name}".encode("ascii") not in package_data:
        problems.append(f"{asset_path} has no compiled Event Graph in its saved package (paste, compile, save)")

    if asset_path == S2MM_PROVIDER_PATH and not has_s2mm_registration(package_data, S2MM_MOD_ID):
        problems.append(
            f"{blueprint_name} does not register {S2MM_MOD_ID}; "
            "replace its Event Graph with Copy 1 (paste_provider.txt), Compile, then Save in the Blueprint editor"
        )

    if asset_path == BLUEPRINT_PATH:
        if not has_fstring(package_data, GRAPH_REVISION):
            problems.append(
                f"{blueprint_name} has an older Event Graph; "
                "replace it with Copy 3 (paste_clock.txt), Compile, then Save in the Blueprint editor"
            )

        for literal in COMMAND_LITERALS:
            if not has_fstring(package_data, literal):
                problems.append(f"{blueprint_name} lost the console command text {literal!r} when pasted")

    return problems


def main() -> None:
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous(["/S2MM", f"/{PLUGIN_NAME}"], True)
    problems = []

    for asset_path in PASTED_BLUEPRINTS:
        problems += compile_and_check(asset_path)

    blueprint = unreal.load_asset(BLUEPRINT_PATH)

    if blueprint is not None:
        generated_class = unreal.BlueprintEditorLibrary.generated_class(blueprint)
        problems += check_class_defaults(unreal.get_default_object(generated_class))

    problems += subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS, S2MM_STARTER_CLASS])

    for problem in problems:
        report(f"PROBLEM {problem}")

    if problems:
        raise RuntimeError(f"{len(problems)} problem(s); see VERIFY PROBLEM above")

    report("COMPILED_CLEAN")
    report("DONE")


main()
