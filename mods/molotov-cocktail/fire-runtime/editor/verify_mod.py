"""Zone Kit (headless) recompile + save of the mod's Blueprints, then a cook-readiness check.

  * ticking is enabled and every CLASS_DEFAULTS / OBJECT_DEFAULTS / VALUE_DEFAULTS value is set
  * BP_MolotovFirePatch still applies the molotov burn effect through its MolotovBurn component, and its
    MolotovFlames component plays the patch flame system above the sunken patch
  * the pasted Event Graph compiled: Python cannot enumerate graph nodes, but a compiled Blueprint with
    event-graph nodes carries an ExecuteUbergraph function in its saved package
  * BP_MolotovFire's graph carries the current GRAPH_REVISION comment (no stale paste), and every function
    and variable the generated graph references is in the saved package (no nodes dropped on paste)
  * the ModWorldSubsystemDataAsset that Zone Kit's Package wrote lists the subsystem
  * the rag fire copy's flame sprites draw with the depth-test-off material copy
Compiler errors surface as LogBlueprint/[Compiler] lines that scripts/pipeline.ps1 gates on.
"""

import os
import re
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "..", "shared", "zonekit"))

from blueprint_spec import (  # noqa: E402
    BLUEPRINT_CLASS,
    BLUEPRINT_PATH,
    BURN_EFFECT_SID,
    CLASS_DEFAULTS,
    CRAFT_WIDGET_PATH,
    FIRE_PATCH_EFFECT,
    FIRE_PATCH_FLAME_SYSTEM,
    FIRE_PATCH_FLAMES,
    FIRE_PATCH_PATH,
    GRAPH_REVISION,
    GROUND_SINK,
    OBJECT_DEFAULTS,
    PLUGIN_NAME,
    STRUCT_DEFAULTS,
    VALUE_DEFAULTS,
)
from build_graph import build_graph  # noqa: E402
from craft_widget import check_craft_widget  # noqa: E402
from effect_data import effect_sids  # noqa: E402
from rag_fire_assets import rag_fire_problems  # noqa: E402
from subsystem_data import subsystem_data_problems  # noqa: E402


def report(message: str) -> None:
    unreal.log(f"VERIFY {message}")


def package_file(asset_path: str) -> str:
    relative_path = asset_path.removeprefix(f"/{PLUGIN_NAME}/")
    return os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "Content", f"{relative_path}.uasset")


def has_fstring(package_data: bytes, text: str) -> bool:
    # Unreal stores an ASCII FString as its little-endian length and null-terminated bytes.
    literal = text.encode("ascii") + b"\0"
    return (len(literal).to_bytes(4, "little") + literal) in package_data


def blueprint_status(blueprint: unreal.Blueprint) -> str:
    # UBlueprint::Status is not always reflected; the log's [Compiler] lines are the fallback gate.
    try:
        return str(blueprint.get_editor_property("status"))
    except Exception:
        return "unavailable"


def compile_and_save(asset_path: str) -> tuple[unreal.Blueprint | None, list[str]]:
    blueprint = unreal.load_asset(asset_path)

    if blueprint is None:
        return None, [f"{asset_path} not found (run pipeline.ps1 -Setup)"]

    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
    status = blueprint_status(blueprint)
    report(f"STATUS {asset_path} {status}")
    problems = [f"{asset_path} compile status {status}"] if "ERROR" in status.upper() else []
    return blueprint, problems


def check_event_graph() -> list[str]:
    blueprint_name = BLUEPRINT_PATH.rsplit("/", 1)[-1]

    with open(package_file(BLUEPRINT_PATH), "rb") as package:
        package_data = package.read()

    if f"ExecuteUbergraph_{blueprint_name}".encode("ascii") not in package_data:
        return [f"{blueprint_name} has no compiled Event Graph in its saved package (paste, compile, save)"]

    if not has_fstring(package_data, GRAPH_REVISION):
        return [f"{blueprint_name} has an older Event Graph; replace it with the current paste, Compile, then Save"]

    # Zone Kit silently drops pasted nodes whose function is not Blueprint-callable in this engine.
    referenced = set(re.findall(r'MemberName="([^"]+)"', build_graph().render()))
    dropped = sorted(name for name in referenced if name.encode("ascii") not in package_data)

    if dropped:
        return [f"{blueprint_name} is missing pasted nodes for: {', '.join(dropped)}"]

    return []


def check_class_defaults(blueprint: unreal.Blueprint) -> list[str]:
    class_defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))
    problems = []

    if not class_defaults.get_editor_property("is_tick_enabled"):
        problems.append("bIsTickEnabled is off (run pipeline.ps1 -Setup)")

    for variable_name, class_path in CLASS_DEFAULTS.items():
        reference = class_defaults.get_editor_property(variable_name)

        if reference is None or reference.get_path_name() != class_path:
            problems.append(f"{variable_name} default is {reference}")

    for variable_name, asset_path in OBJECT_DEFAULTS.items():
        asset = class_defaults.get_editor_property(variable_name)

        if asset is None or asset.get_path_name() != asset_path:
            problems.append(f"{variable_name} default is {asset}")

    for variable_name, expected in VALUE_DEFAULTS.items():
        stored = class_defaults.get_editor_property(variable_name)
        stored = list(stored) if isinstance(expected, list) else stored

        if stored != expected:
            problems.append(f"{variable_name} default is {stored}, expected {expected}")

    for variable_name, expected in STRUCT_DEFAULTS.items():
        stored = class_defaults.get_editor_property(variable_name).export_text()

        if stored != expected:
            problems.append(f"{variable_name} default is {stored}, expected {expected}")

    return problems


def check_fire_patch(blueprint: unreal.Blueprint) -> list[str]:
    subobjects = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    library = unreal.SubobjectDataBlueprintFunctionLibrary
    components = {
        str(library.get_variable_name(library.get_data(handle))): library.get_object(library.get_data(handle))
        for handle in subobjects.k2_gather_subobject_data_for_blueprint(blueprint)
    }
    problems = []
    burner = components.get(FIRE_PATCH_EFFECT)

    if burner is None:
        problems.append(f"{FIRE_PATCH_PATH} has no {FIRE_PATCH_EFFECT} component (run pipeline.ps1 -Setup)")
    else:
        effects = effect_sids(burner)
        report(f"PATCH_EFFECTS {effects}")

        if effects != [BURN_EFFECT_SID]:
            problems.append(f"{FIRE_PATCH_EFFECT} applies {effects}, expected {[BURN_EFFECT_SID]}")

    flames = components.get(FIRE_PATCH_FLAMES)
    flame_system = flames.get_editor_property("asset") if flames is not None else None
    report(f"PATCH_FLAMES {flame_system.get_path_name() if flame_system else None}")

    if flame_system is None or flame_system.get_path_name() != FIRE_PATCH_FLAME_SYSTEM:
        problems.append(f"{FIRE_PATCH_FLAMES} does not play {FIRE_PATCH_FLAME_SYSTEM} (run pipeline.ps1 -Setup)")

    flame_height = flames.get_editor_property("relative_location").z if flames is not None else None
    report(f"PATCH_FLAMES_HEIGHT {flame_height}")

    if flame_height != GROUND_SINK:
        problems.append(f"{FIRE_PATCH_FLAMES} sits at {flame_height}, expected {GROUND_SINK} (run pipeline.ps1 -Setup)")

    return problems


def main() -> None:
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous([f"/{PLUGIN_NAME}"], True)
    problems = []

    fire_patch, fire_patch_problems = compile_and_save(FIRE_PATCH_PATH)
    problems += fire_patch_problems

    if fire_patch is not None:
        problems += check_fire_patch(fire_patch)

    craft_widget, widget_problems = compile_and_save(CRAFT_WIDGET_PATH)
    problems += widget_problems

    if craft_widget is not None:
        check_craft_widget(craft_widget)

    subsystem, subsystem_problems = compile_and_save(BLUEPRINT_PATH)
    problems += subsystem_problems

    if subsystem is not None:
        problems += check_event_graph()
        problems += check_class_defaults(subsystem)

    problems += subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS])
    problems += rag_fire_problems()

    for problem in problems:
        report(f"PROBLEM {problem}")

    if problems:
        raise RuntimeError(f"{len(problems)} problem(s); see VERIFY PROBLEM above")

    report("COMPILED_CLEAN")
    report("DONE")


main()
