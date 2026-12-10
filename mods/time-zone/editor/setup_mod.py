"""Zone Kit (headless) setup for the TimeZone mod.

Creates, idempotently:
  * /TimeZone/TimeZone  GameFeatureData, duplicated from GSC's /Test/Test template
  * /TimeZone/S2MM/*  the S2MM settings actor and its starter subsystem, via the vendored toolkit's
    s2mm_make.py (S2MM_SETTINGS / S2MM_TOOLKIT are set by scripts/pipeline.ps1)
  * /TimeZone/BP_TimeZone  ModWorldSubsystem Blueprint with the member variables from
    blueprint_spec.VARIABLES, ticking enabled and CLASS_DEFAULTS / VALUE_DEFAULTS on its class defaults

The Event Graphs themselves are pasted (Python cannot create graph nodes), and the
ModWorldSubsystemDataAsset that makes the game start both subsystems comes from pressing Package once
in Zone Kit (see subsystem_data.py).
Run via scripts/pipeline.ps1, which mounts the plugin, S2MM and the template for the commandlet.
"""

import os
import runpy
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "shared", "zonekit"))

from blueprint_spec import (  # noqa: E402
    BLUEPRINT_CLASS,
    BLUEPRINT_NAME,
    BLUEPRINT_PATH,
    CLASS_DEFAULTS,
    PLUGIN_NAME,
    S2MM_PROVIDER_PATH,
    S2MM_STARTER_CLASS,
    S2MM_STARTER_PATH,
    SUBSYSTEM_PARENT_CLASS,
    VALUE_DEFAULTS,
    VARIABLES,
)
from subsystem_data import subsystem_data_problems  # noqa: E402

GAME_FEATURE_TEMPLATE = "/Test/Test"
GAME_FEATURE_PATH = f"/{PLUGIN_NAME}/{PLUGIN_NAME}"
S2MM_REPORT_FILE = os.path.join(
    unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "S2MM", "out", "s2mm_make_report.txt"
)


def report(message: str) -> None:
    unreal.log(f"SETUP {message}")


def scan_plugin_content() -> None:
    # The commandlet does not scan plugin content up front, so the template would be invisible to duplicate_asset.
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous(["/Test", "/S2MM", f"/{PLUGIN_NAME}"], True)


def ensure_game_feature_data() -> None:
    if unreal.EditorAssetLibrary.does_asset_exist(GAME_FEATURE_PATH):
        report(f"GAME_FEATURE_DATA exists {GAME_FEATURE_PATH}")
        return

    duplicate = unreal.EditorAssetLibrary.duplicate_asset(GAME_FEATURE_TEMPLATE, GAME_FEATURE_PATH)

    if duplicate is None:
        raise RuntimeError(f"could not duplicate {GAME_FEATURE_TEMPLATE} (is the Test template mounted?)")

    report(f"GAME_FEATURE_DATA created {GAME_FEATURE_PATH}")


def run_s2mm_make() -> None:
    # The toolkit catches its own errors and writes a report whose last line is ALL DONE or FAILED.
    toolkit_script = os.path.join(os.environ["S2MM_TOOLKIT"], "s2mm_make.py")

    if os.path.isfile(S2MM_REPORT_FILE):
        os.remove(S2MM_REPORT_FILE)

    runpy.run_path(toolkit_script, run_name="__main__")

    if not os.path.isfile(S2MM_REPORT_FILE):
        raise RuntimeError(f"s2mm_make.py wrote no report at {S2MM_REPORT_FILE}")

    with open(S2MM_REPORT_FILE, encoding="utf-8") as report_file:
        report_lines = report_file.read().strip().splitlines()

    if not report_lines or report_lines[-1] != "ALL DONE":
        raise RuntimeError(f"s2mm_make.py failed, see {S2MM_REPORT_FILE}")

    report(f"S2MM_MADE {S2MM_PROVIDER_PATH} {S2MM_STARTER_PATH}")


def variable_pin_type(kind: str, class_path: str | None) -> unreal.EdGraphPinType:
    library = unreal.BlueprintEditorLibrary

    if kind == "class":
        return library.get_class_reference_type(unreal.load_class(None, class_path))

    if kind == "datetime":
        return library.get_struct_type(unreal.DateTime.static_struct())

    if kind == "double":
        # "real" yields PinSubCategory="double"; unknown names such as "double" silently fall back to int.
        return library.get_basic_type_by_name("real")

    return library.get_basic_type_by_name(kind)


def ensure_blueprint() -> unreal.Blueprint:
    if unreal.EditorAssetLibrary.does_asset_exist(BLUEPRINT_PATH):
        report(f"BLUEPRINT exists {BLUEPRINT_PATH}")
        return unreal.load_asset(BLUEPRINT_PATH)

    parent_class = unreal.load_class(None, SUBSYSTEM_PARENT_CLASS)
    blueprint = unreal.BlueprintEditorLibrary.create_blueprint_asset_with_parent(BLUEPRINT_PATH, parent_class)

    if blueprint is None:
        raise RuntimeError(f"could not create {BLUEPRINT_PATH}")

    report(f"BLUEPRINT created {BLUEPRINT_PATH}")
    return blueprint


def class_defaults_of(blueprint: unreal.Blueprint) -> unreal.Object:
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    return unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))


def has_variable(class_defaults: unreal.Object, variable_name: str) -> bool:
    try:
        class_defaults.get_editor_property(variable_name)
    except Exception:
        return False

    return True


def ensure_variables(blueprint: unreal.Blueprint) -> None:
    # add_member_variable does not refuse an existing name; it adds "Name_0" instead.
    class_defaults = class_defaults_of(blueprint)

    for variable_name, (kind, class_path) in VARIABLES.items():
        if has_variable(class_defaults, variable_name):
            report(f"VARIABLE {variable_name} {kind} exists")
            continue

        is_added = unreal.BlueprintEditorLibrary.add_member_variable(
            blueprint, variable_name, variable_pin_type(kind, class_path)
        )
        report(f"VARIABLE {variable_name} {kind} added={is_added}")


def configure_class_defaults(blueprint: unreal.Blueprint) -> None:
    class_defaults = class_defaults_of(blueprint)
    class_defaults.set_editor_property("is_tick_enabled", True)
    report(f"TICK_ENABLED {class_defaults.get_editor_property('is_tick_enabled')}")

    for variable_name, class_path in CLASS_DEFAULTS.items():
        reference = unreal.load_class(None, class_path)

        if reference is None:
            raise RuntimeError(f"could not load {class_path} for {variable_name}")

        class_defaults.set_editor_property(variable_name, reference)
        report(f"DEFAULT {variable_name} = {class_defaults.get_editor_property(variable_name).get_path_name()}")

    for variable_name, value in VALUE_DEFAULTS.items():
        class_defaults.set_editor_property(variable_name, value)
        report(f"DEFAULT {variable_name} = {class_defaults.get_editor_property(variable_name)}")

    report(f"DEFAULTS_SET {len(CLASS_DEFAULTS) + len(VALUE_DEFAULTS)}")


def main() -> None:
    scan_plugin_content()
    ensure_game_feature_data()
    run_s2mm_make()
    blueprint = ensure_blueprint()
    ensure_variables(blueprint)
    configure_class_defaults(blueprint)
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)

    for asset_path in (GAME_FEATURE_PATH, BLUEPRINT_PATH):
        is_saved = unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
        report(f"SAVED {asset_path} {is_saved}")

    for problem in subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS, S2MM_STARTER_CLASS]):
        report(f"TODO {problem}")

    report(f"DONE {BLUEPRINT_NAME}")


main()
