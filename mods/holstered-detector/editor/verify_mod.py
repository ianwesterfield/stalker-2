"""Zone Kit (headless) recompile + save of the mod's Blueprints, then a cook-readiness check.

  * ticking and game-save data are enabled, and every CLASS_DEFAULTS / VALUE_DEFAULTS value is set
    (references are hard package dependencies)
  * each pasted Event Graph compiled: Python cannot enumerate graph nodes, but a compiled Blueprint
    with event-graph nodes carries an ExecuteUbergraph function in its saved package
  * BP_HolsteredDetector's graph carries the current GRAPH_REVISION comment (no stale paste)
  * the options widget carries its revision, setting labels, descriptions, choices and save slot
  * no S2MM asset or plugin dependency is left, and the Options assets carry their defaults
  * the ModWorldSubsystemDataAsset that Zone Kit's Package wrote lists only BP_HolsteredDetector
Compiler errors surface as LogBlueprint/[Compiler] lines that scripts/pipeline.ps1 gates on.
"""

import json
import os
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "shared", "zonekit"))

from subsystem_data import subsystem_data_problems

from blueprint_spec import (
    ANCHOR_ROW_NAME,
    ANCHOR_TAB_NAME,
    BLUEPRINT_CLASS,
    BLUEPRINT_PATH,
    CLASS_DEFAULTS,
    DISABLED_TEXT,
    DISPLAY_NAME,
    ENABLED_TEXT,
    FOCUSABLE_ROW_PATH,
    GAME_PAGE_PATH,
    GRAPH_REVISION,
    HEADING_PATH,
    LEGACY_S2MM_FOLDER,
    OPTIONS_DEFAULTS,
    OPTIONS_NAME,
    OPTIONS_PATH,
    OPTIONS_REFERENCES,
    OPTIONS_REVISION,
    PANEL_DESCRIPTION_NAME,
    PANEL_TITLE_NAME,
    PLUGIN_NAME,
    ROW_LABEL_NAME,
    ROW_VALUE_NAME,
    SAVE_PATH,
    SAVE_SLOT,
    SETTING_DEFAULTS,
    SETTINGS,
    STYLE_SOURCE_NAME,
    TAB_LABEL_NAME,
    TAB_LINE_NAME,
    VALUE_DEFAULTS,
    VARIABLES,
)

PASTED_BLUEPRINTS = [BLUEPRINT_PATH, OPTIONS_PATH]


def report(message: str) -> None:
    unreal.log(f"VERIFY {message}")


def package_file(asset_path: str) -> str:
    relative_path = asset_path.removeprefix(f"/{PLUGIN_NAME}/")
    return os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "Content", f"{relative_path}.uasset")


def package_dependencies(package_name: str) -> set[str]:
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    options = unreal.AssetRegistryDependencyOptions(include_hard_package_references=True)
    dependencies = asset_registry.get_dependencies(package_name, options) or []
    return {str(dependency) for dependency in dependencies}


def check_class_defaults(class_defaults: unreal.Object) -> list[str]:
    problems = []

    if not class_defaults.get_editor_property("is_tick_enabled"):
        problems.append("bIsTickEnabled is off")

    if not class_defaults.get_editor_property("should_save_data"):
        problems.append("bShouldSaveData is off (run pipeline.ps1 -Setup)")

    for variable_name, reference_path in CLASS_DEFAULTS.items():
        reference = class_defaults.get_editor_property(variable_name)

        if reference is None or reference.get_path_name() != reference_path:
            problems.append(f"{variable_name} default is {reference}")

    for variable_name, expected in VALUE_DEFAULTS.items():
        stored = class_defaults.get_editor_property(variable_name)

        if VARIABLES[variable_name][0] == "key_array":
            stored = [key.export_text() for key in stored]
            expected = [key_name or "None" for key_name in expected]

        if stored != expected:
            problems.append(f"{variable_name} default is {stored}, expected {expected}")

    asset_packages = {
        reference_path.split(".")[0]
        for variable_name, reference_path in CLASS_DEFAULTS.items()
        if VARIABLES[variable_name][0] == "object"
    }
    missing_packages = asset_packages - package_dependencies(BLUEPRINT_PATH)

    if missing_packages:
        problems.append(f"not hard dependencies: {sorted(missing_packages)}")

    return problems


def has_fstring(package_data: bytes, text: str) -> bool:
    # Unreal stores an ASCII FString as its little-endian length and null-terminated bytes.
    literal = text.encode("ascii") + b"\0"
    return (len(literal).to_bytes(4, "little") + literal) in package_data


def blueprint_status(blueprint: unreal.Blueprint) -> str:
    # UBlueprint::Status is not always reflected; the cook log's [Compiler] lines are the fallback gate.
    try:
        return str(blueprint.get_editor_property("status"))
    except Exception:  # noqa: BLE001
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

    if asset_path == BLUEPRINT_PATH and not has_fstring(package_data, GRAPH_REVISION):
        problems.append(
            f"{blueprint_name} has an older Event Graph; "
            "replace it with Copy 2 (the runtime graph), Compile, then Save in the Blueprint editor"
        )

    if asset_path == OPTIONS_PATH:
        literals = [
            OPTIONS_REVISION,
            SAVE_SLOT,
            DISPLAY_NAME,
            ENABLED_TEXT,
            DISABLED_TEXT,
            ANCHOR_ROW_NAME,
            ANCHOR_TAB_NAME,
            ROW_LABEL_NAME,
            ROW_VALUE_NAME,
            PANEL_TITLE_NAME,
            PANEL_DESCRIPTION_NAME,
            TAB_LABEL_NAME,
            TAB_LINE_NAME,
            *[text for setting in SETTINGS for text in (setting["label"], setting["description"], *setting.get("choices", []))],
        ]

        for literal in literals:
            if not has_fstring(package_data, literal):
                problems.append(
                    f"{blueprint_name} is missing the options text {literal!r}; "
                    "replace its Graph with Copy 1 (the options graph), Compile, then Save"
                )

    return problems


def options_problems() -> list[str]:
    problems = []
    options = unreal.load_asset(OPTIONS_PATH)

    if options is None:
        return [f"{OPTIONS_PATH} not found (run pipeline.ps1 -Setup)"]

    defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(options))

    for variable_name, expected in OPTIONS_DEFAULTS.items():
        if defaults.get_editor_property(variable_name) != expected:
            problems.append(f"{OPTIONS_NAME}.{variable_name} does not default to {expected!r}")

    for variable_name, expected_path in OPTIONS_REFERENCES.items():
        reference = defaults.get_editor_property(variable_name)

        if reference is None or reference.get_path_name() != expected_path:
            problems.append(f"{OPTIONS_NAME}.{variable_name} does not point to {expected_path}")

    if defaults.get_editor_property("visibility") != unreal.SlateVisibility.HIT_TEST_INVISIBLE:
        problems.append(f"{OPTIONS_NAME} must be hit-test invisible so it does not block the game's menu")

    return problems


def menu_asset_problems() -> list[str]:
    problems = []
    plugin_dir = os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME)
    descriptor_path = os.path.join(plugin_dir, f"{PLUGIN_NAME}.uplugin")

    with open(descriptor_path, encoding="utf-8-sig") as descriptor_file:
        descriptor = json.load(descriptor_file)

    dependencies = [plugin["Name"] for plugin in descriptor.get("Plugins", [])]

    if "S2MM" in dependencies:
        problems.append(f"{descriptor_path} still declares S2MM as a plugin dependency")

    if unreal.EditorAssetLibrary.list_assets(LEGACY_S2MM_FOLDER, recursive=True):
        problems.append(f"{LEGACY_S2MM_FOLDER} still contains legacy S2MM assets (run pipeline.ps1 -Setup)")

    save_game = unreal.load_asset(SAVE_PATH)

    if save_game is None:
        problems.append(f"{SAVE_PATH} not found (run pipeline.ps1 -Setup)")
    else:
        defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(save_game))

        for setting_id, expected in SETTING_DEFAULTS.items():
            if defaults.get_editor_property(setting_id) != expected:
                problems.append(f"{SAVE_PATH}.{setting_id} does not default to {expected}")

    row_class = unreal.load_asset(FOCUSABLE_ROW_PATH)

    if row_class is None:
        problems.append(f"{FOCUSABLE_ROW_PATH} not found (run pipeline.ps1 -Setup)")
    elif not unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(row_class)).get_editor_property("is_focusable"):
        problems.append(f"{FOCUSABLE_ROW_PATH} must be focusable")

    unreal.load_asset(GAME_PAGE_PATH)
    page_class = GAME_PAGE_PATH.rsplit("/", 1)[-1] + "_C"
    style = unreal.find_object(None, f"{GAME_PAGE_PATH}.{page_class}:WidgetTree.{STYLE_SOURCE_NAME}")
    heading = unreal.load_asset(HEADING_PATH)

    if style is None:
        problems.append(f"{GAME_PAGE_PATH} has no {STYLE_SOURCE_NAME} heading")
    elif heading is None:
        problems.append(f"{HEADING_PATH} not found (run pipeline.ps1 -Setup)")
    else:
        heading_defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(heading))
        style_id = str(style.get_editor_property("text_settings").get_editor_property("font_style_id"))
        heading_id = str(heading_defaults.get_editor_property("text_settings").get_editor_property("font_style_id"))

        if heading_id != style_id or heading_defaults.get_editor_property("enable_localization"):
            problems.append(f"{HEADING_PATH} does not carry the game's heading style and fixed text")

    return problems


def main() -> None:
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous([f"/{PLUGIN_NAME}"], True)
    problems = []

    for asset_path in PASTED_BLUEPRINTS:
        problems += compile_and_check(asset_path)

    blueprint = unreal.load_asset(BLUEPRINT_PATH)

    if blueprint is not None:
        generated_class = unreal.BlueprintEditorLibrary.generated_class(blueprint)
        problems += check_class_defaults(unreal.get_default_object(generated_class))

    problems += options_problems()
    problems += menu_asset_problems()
    problems += subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS])

    for problem in problems:
        report(f"PROBLEM {problem}")

    if problems:
        raise RuntimeError(f"{len(problems)} problem(s); see VERIFY PROBLEM above")

    report("COMPILED_CLEAN")
    report("DONE")


main()
