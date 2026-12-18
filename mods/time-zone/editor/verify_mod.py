"""Zone Kit (headless) recompile + save of the mod's Blueprints, then a cook-readiness check.

  * ticking is enabled and every CLASS_DEFAULTS / VALUE_DEFAULTS value is set
  * each pasted Event Graph compiled: Python cannot enumerate graph nodes, but a compiled Blueprint
    with event-graph nodes carries an ExecuteUbergraph function in its saved package
  * BP_TimeZone's graph carries the current GRAPH_REVISION and its console command literals survived
  * the options widget carries its revision, setting labels, descriptions, and save slot
  * the ModWorldSubsystemDataAsset lists only the Time Zone subsystem
  * the curve catalogs are complete: every sun curve and every palette set's curves exist, the
    class defaults carry the current commands, set table and preset references, the commands
    land on the presets, and the retired override bake is gone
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
    LEGACY_PALETTE_FOLDER,
    OPTIONS_DEFAULTS,
    OPTIONS_NAME,
    OPTIONS_PATH,
    OPTIONS_REFERENCES,
    OPTIONS_REVISION,
    PALETTE_FOLDER,
    PALETTE_ROOT_TOKEN,
    PALETTE_SET_PREFIX,
    PANEL_DESCRIPTION_NAME,
    PANEL_TITLE_NAME,
    PLUGIN_NAME,
    ROW_LABEL_NAME,
    ROW_VALUE_NAME,
    SAVE_PATH,
    SAVE_SLOT,
    SET_SUN_WINDOW_COMMAND,
    SET_TIME_SPEED_COMMAND,
    SET_WEATHER_TIME_COMMAND,
    SETTING_DEFAULTS,
    SETTINGS,
    STYLE_SOURCE_NAME,
    SUN_CURVE_FOLDER,
    SUN_WINDOW_PROPERTIES,
    TAB_LABEL_NAME,
    TAB_LINE_NAME,
    VALUE_DEFAULTS,
    VANILLA_PALETTE_FOLDER,
    VANILLA_SUN_WINDOWS,
    VANILLA_TIME_SPEED,
)
from palette_check import palette_command_problems
from palette_sets import (
    build_catalog,
    class_value_defaults,
    moving_curve_names,
    preset_asset_paths,
)
from sun_curves import curve_periods

PASTED_BLUEPRINTS = [BLUEPRINT_PATH, OPTIONS_PATH]
COMMAND_LITERALS = [
    f"{SET_WEATHER_TIME_COMMAND} ",
    " ",
    f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}",
    *[f"{SET_SUN_WINDOW_COMMAND} {name} " for name in SUN_WINDOW_PROPERTIES],
    *[f"{SET_SUN_WINDOW_COMMAND} {name} {VANILLA_SUN_WINDOWS[name]}" for name in SUN_WINDOW_PROPERTIES],
    f"{PALETTE_FOLDER}/{PALETTE_SET_PREFIX}",
    VANILLA_PALETTE_FOLDER,
    PALETTE_ROOT_TOKEN,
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

    for variable_name, expected in {**VALUE_DEFAULTS, **class_value_defaults()}.items():
        stored = class_defaults.get_editor_property(variable_name)

        if isinstance(expected, list):
            stored = list(stored)

        if stored != expected:
            problems.append(f"{variable_name} default is {str(stored)[:80]}, expected {str(expected)[:80]}")

    presets = [
        preset.get_path_name().split(".")[0] if preset else None
        for preset in class_defaults.get_editor_property("PalettePresets")
    ]

    if presets != preset_asset_paths():
        problems.append(f"PalettePresets default is {presets}")

    return problems


def curve_problems() -> list[str]:
    """Every sun curve and palette set must be imported, and the retired override bake must not cook."""
    problems = []
    sun_count = len(unreal.EditorAssetLibrary.list_assets(SUN_CURVE_FOLDER, recursive=False))
    report(f"SUN_CURVES {sun_count}")

    if sun_count != len(curve_periods()):
        problems.append(
            f"{SUN_CURVE_FOLDER} holds {sun_count} curves, expected {len(curve_periods())} (run pipeline.ps1 -Curves)"
        )

    sets, _ = build_catalog()
    expected_count = len(sets) * sum(len(names) for names in moving_curve_names().values())
    found_count = len(unreal.EditorAssetLibrary.list_assets(PALETTE_FOLDER, recursive=True))
    report(f"PALETTE {found_count} curves in {len(sets)} sets")

    if found_count != expected_count:
        problems.append(
            f"{PALETTE_FOLDER} holds {found_count} curves, expected {expected_count} (run pipeline.ps1 -Curves)"
        )

    if unreal.EditorAssetLibrary.does_directory_exist(LEGACY_PALETTE_FOLDER):
        problems.append(f"{LEGACY_PALETTE_FOLDER} still exists (run pipeline.ps1 -Curves)")

    command_problems = palette_command_problems()
    report(f"PALETTE_COMMANDS {len(command_problems)} problems")
    return problems + command_problems


def has_fstring(package_data: bytes, text: str) -> bool:
    # Unreal stores an ASCII FString as its little-endian length and null-terminated bytes.
    literal = text.encode("ascii") + b"\0"
    return (len(literal).to_bytes(4, "little") + literal) in package_data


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

    if asset_path == BLUEPRINT_PATH:
        if not has_fstring(package_data, GRAPH_REVISION):
            problems.append(
                f"{blueprint_name} has an older Event Graph; replace it with the current runtime paste, Compile, and Save"
            )

        for literal in COMMAND_LITERALS:
            if not has_fstring(package_data, literal):
                problems.append(f"{blueprint_name} lost the console command text {literal!r} when pasted")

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
                problems.append(f"{blueprint_name} is missing the options text {literal!r}")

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

    legacy_assets = unreal.EditorAssetLibrary.list_assets(f"/{PLUGIN_NAME}/S2MM", recursive=True)

    if legacy_assets:
        problems.append(f"/{PLUGIN_NAME}/S2MM still contains legacy S2MM assets")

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
    problems += curve_problems()

    for problem in problems:
        report(f"PROBLEM {problem}")

    if problems:
        raise RuntimeError(f"{len(problems)} problem(s); see VERIFY PROBLEM above")

    report("COMPILED_CLEAN")
    report("DONE")


main()
