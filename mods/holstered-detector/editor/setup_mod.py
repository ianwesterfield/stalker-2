"""Zone Kit (headless) setup for the HolsteredDetector mod.

Creates, idempotently:
  * /HolsteredDetector/HolsteredDetector  GameFeatureData, duplicated from GSC's /Test/Test template
  * /HolsteredDetector/BP_HolsteredDetector  ModWorldSubsystem Blueprint with the member variables
    from blueprint_spec.VARIABLES, ticking enabled and CLASS_DEFAULTS / VALUE_DEFAULTS on its class defaults
  * /HolsteredDetector/WBP_HolsteredDetector_Options, _Heading, _Row and SG_HolsteredDetector for its
    own tab in the game's Options screen and its own settings file

It removes the former S2MM settings actor and starter subsystem (/HolsteredDetector/S2MM).

The Event Graphs themselves are pasted (Python cannot create graph nodes), and the
ModWorldSubsystemDataAsset that makes the game start the subsystem comes from pressing Package once
in Zone Kit (see subsystem_data.py).
Run via scripts/pipeline.ps1, which mounts the plugin and the template for the commandlet.
"""

import os
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "shared", "zonekit"))

from subsystem_data import subsystem_data_problems

from blueprint_spec import (
    BLUEPRINT_CLASS,
    BLUEPRINT_NAME,
    BLUEPRINT_PATH,
    CLASS_DEFAULTS,
    DISPLAY_NAME,
    FOCUSABLE_ROW_CLASS,
    FOCUSABLE_ROW_NAME,
    FOCUSABLE_ROW_PATH,
    GAME_PAGE_PATH,
    HEADING_CLASS,
    HEADING_NAME,
    HEADING_PATH,
    IMAGE_CLASS,
    LEGACY_S2MM_FOLDER,
    OPTIONS_DEFAULTS,
    OPTIONS_NAME,
    OPTIONS_PATH,
    OPTIONS_REFERENCES,
    PANEL_CLASS,
    PLUGIN_NAME,
    ROW_CLASS,
    SAVE_GAME_CLASS,
    SAVE_PATH,
    SETTING_DEFAULTS,
    SETTINGS,
    STYLE_SOURCE_NAME,
    SUBSYSTEM_PARENT_CLASS,
    TAB_CLASS,
    TAB_NATIVE_CLASS,
    TEXT_CLASS,
    TEXT_NATIVE_CLASS,
    TOGGLE,
    USER_WIDGET_CLASS,
    VALUE_DEFAULTS,
    VARIABLES,
    WIDGET_CLASS,
    background_variable,
    label_variable,
    row_variable,
    value_text_variable,
)

GAME_FEATURE_TEMPLATE = "/Test/Test"
GAME_FEATURE_PATH = f"/{PLUGIN_NAME}/{PLUGIN_NAME}"


def report(message: str) -> None:
    unreal.log(f"SETUP {message}")


def scan_plugin_content() -> None:
    # The commandlet does not scan plugin content up front, so the template would be invisible to duplicate_asset.
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous(["/Test", f"/{PLUGIN_NAME}"], True)


def ensure_game_feature_data() -> None:
    if unreal.EditorAssetLibrary.does_asset_exist(GAME_FEATURE_PATH):
        report(f"GAME_FEATURE_DATA exists {GAME_FEATURE_PATH}")
        return

    duplicate = unreal.EditorAssetLibrary.duplicate_asset(GAME_FEATURE_TEMPLATE, GAME_FEATURE_PATH)

    if duplicate is None:
        raise RuntimeError(f"could not duplicate {GAME_FEATURE_TEMPLATE} (is the Test template mounted?)")

    report(f"GAME_FEATURE_DATA created {GAME_FEATURE_PATH}")


def variable_pin_type(kind: str, class_path: str | None) -> unreal.EdGraphPinType:
    library = unreal.BlueprintEditorLibrary

    if kind == "object":
        return library.get_object_reference_type(unreal.load_class(None, class_path))

    if kind == "class":
        return library.get_class_reference_type(unreal.load_class(None, class_path))

    if kind == "key_array":
        return library.get_array_type(library.get_struct_type(unreal.Key.static_struct()))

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
    """Unreal raises a bare Exception for a property an object does not have."""
    try:
        class_defaults.get_editor_property(variable_name)
    except Exception:  # noqa: BLE001
        return False

    return True


def ensure_variables(blueprint: unreal.Blueprint) -> None:
    wanted = {
        name: variable_pin_type(kind, class_path)
        for name, (kind, class_path) in VARIABLES.items()
    }
    ensure_member_variables(blueprint, wanted)


def ensure_member_variables(blueprint: unreal.Blueprint, wanted: dict) -> unreal.Object:
    # add_member_variable does not refuse an existing name; it adds "Name_0" instead.
    class_defaults = class_defaults_of(blueprint)

    for variable_name, pin_type in wanted.items():
        if has_variable(class_defaults, variable_name):
            report(f"VARIABLE {variable_name} exists")
            continue

        is_added = unreal.BlueprintEditorLibrary.add_member_variable(blueprint, variable_name, pin_type)

        if not is_added:
            raise RuntimeError(f"could not add {variable_name} to {blueprint.get_name()}")

        report(f"VARIABLE {variable_name} added={is_added}")

    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    return unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))


def required_class(class_path: str) -> unreal.Class:
    loaded = unreal.load_class(None, class_path)

    if loaded is None:
        raise RuntimeError(f"Zone Kit cannot load {class_path}")

    return loaded


def ensure_widget_blueprint(name: str, path: str, parent_class: unreal.Class) -> unreal.Blueprint:
    blueprint = unreal.load_asset(path) if unreal.EditorAssetLibrary.does_asset_exist(path) else None

    if blueprint is None:
        factory = unreal.WidgetBlueprintFactory()
        factory.set_editor_property("parent_class", parent_class)
        factory.set_editor_property("edit_after_new", False)
        blueprint = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            name, f"/{PLUGIN_NAME}", unreal.WidgetBlueprint, factory,
        )

    if blueprint is None:
        raise RuntimeError(f"could not create {path}")

    return blueprint


def reference(path: str) -> unreal.Object:
    is_class = path.startswith("/Script/") or path.endswith("_C")
    loaded = unreal.load_class(None, path) if is_class else unreal.load_asset(path)

    if loaded is None:
        raise RuntimeError(f"Zone Kit cannot load {path}")

    return loaded


def save_asset(path: str) -> None:
    if not unreal.EditorAssetLibrary.save_asset(path, only_if_is_dirty=False):
        raise RuntimeError(f"could not save {path}")


def style_source() -> unreal.Object:
    unreal.load_asset(GAME_PAGE_PATH)
    page_class = GAME_PAGE_PATH.rsplit("/", 1)[-1] + "_C"
    source = unreal.find_object(None, f"{GAME_PAGE_PATH}.{page_class}:WidgetTree.{STYLE_SOURCE_NAME}")

    if source is None:
        raise RuntimeError(f"{GAME_PAGE_PATH} has no {STYLE_SOURCE_NAME} heading")

    return source


def ensure_save_game() -> None:
    blueprint = unreal.load_asset(SAVE_PATH) if unreal.EditorAssetLibrary.does_asset_exist(SAVE_PATH) else None

    if blueprint is None:
        blueprint = unreal.BlueprintEditorLibrary.create_blueprint_asset_with_parent(
            SAVE_PATH, required_class(SAVE_GAME_CLASS),
        )

    if blueprint is None:
        raise RuntimeError(f"could not create {SAVE_PATH}")

    real_type = unreal.BlueprintEditorLibrary.get_basic_type_by_name("real")
    defaults = ensure_member_variables(blueprint, dict.fromkeys(SETTING_DEFAULTS, real_type))

    for setting_id, value in SETTING_DEFAULTS.items():
        defaults.set_editor_property(setting_id, value)

    save_asset(SAVE_PATH)


def ensure_heading() -> None:
    blueprint = ensure_widget_blueprint(HEADING_NAME, HEADING_PATH, required_class(TEXT_CLASS))
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))
    text_settings = style_source().get_editor_property("text_settings")
    defaults.set_editor_property("text_settings", text_settings)
    defaults.set_editor_property("enable_localization", False)
    defaults.set_editor_property("default_text", unreal.Text(DISPLAY_NAME))
    save_asset(HEADING_PATH)


def ensure_focusable_row() -> None:
    blueprint = ensure_widget_blueprint(FOCUSABLE_ROW_NAME, FOCUSABLE_ROW_PATH, required_class(ROW_CLASS))
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))
    defaults.set_editor_property("is_focusable", True)
    save_asset(FOCUSABLE_ROW_PATH)


def ensure_options() -> None:
    blueprint = ensure_widget_blueprint(OPTIONS_NAME, OPTIONS_PATH, required_class(USER_WIDGET_CLASS))
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    library = unreal.BlueprintEditorLibrary
    bool_type = library.get_basic_type_by_name("bool")
    real_type = library.get_basic_type_by_name("real")
    string_type = library.get_basic_type_by_name("string")
    text_type = library.get_basic_type_by_name("text")
    row_type = library.get_object_reference_type(required_class(FOCUSABLE_ROW_CLASS))
    text_widget_type = library.get_object_reference_type(required_class(TEXT_NATIVE_CLASS))
    user_widget_class_type = library.get_class_reference_type(required_class(USER_WIDGET_CLASS))
    panel_type = library.get_object_reference_type(required_class(PANEL_CLASS))
    widget_type = library.get_object_reference_type(required_class(WIDGET_CLASS))
    image_type = library.get_object_reference_type(required_class(IMAGE_CLASS))
    options_class = blueprint.generated_class()
    wanted = {
        "ScanElapsed": real_type,
        "IsDirty": bool_type,
        "HoveredRow": row_type,
        "LastHighlightedRow": row_type,
        "LastPointerRow": row_type,
        "HoveredTitle": string_type,
        "HoveredDescription": string_type,
        "PanelTitle": text_widget_type,
        "PanelDescription": text_widget_type,
        "PreviousPanelTitle": text_type,
        "PreviousPanelDescription": text_type,
        "StyleSource": text_widget_type,
        "StyleTarget": text_widget_type,
        "RowClass": library.get_class_reference_type(required_class(FOCUSABLE_ROW_CLASS)),
        "HeadingClass": library.get_class_reference_type(required_class(HEADING_CLASS)),
        "AnchorRowClass": user_widget_class_type,
        "TextClass": user_widget_class_type,
        "SaveClass": library.get_class_reference_type(required_class(SAVE_GAME_CLASS)),
        "TabClass": library.get_class_reference_type(required_class(TAB_CLASS)),
        "ModTab": library.get_object_reference_type(required_class(TAB_NATIVE_CLASS)),
        "TabLine": widget_type,
        "TabStrip": panel_type,
        "RowList": panel_type,
        "Heading": widget_type,
        "IsTabOpen": bool_type,
        "WasTabSelected": bool_type,
        "KeyboardHoldSeconds": real_type,
        "HiddenRows": library.get_array_type(widget_type),
        "IsPanelWriter": bool_type,
        "IsDescribing": bool_type,
        "PanelWriter": library.get_object_reference_type(options_class),
        "PanelWriterClass": library.get_class_reference_type(options_class),
    }

    for setting in SETTINGS:
        wanted[setting["id"]] = real_type
        wanted[row_variable(setting)] = row_type
        wanted[value_text_variable(setting)] = text_widget_type
        wanted[background_variable(setting)] = image_type

        if setting["format"] == TOGGLE:
            wanted[label_variable(setting)] = text_widget_type

    defaults = ensure_member_variables(blueprint, wanted)

    for variable_name, asset_path in OPTIONS_REFERENCES.items():
        defaults.set_editor_property(variable_name, reference(asset_path))

    for variable_name, value in OPTIONS_DEFAULTS.items():
        defaults.set_editor_property(variable_name, value)

    defaults.set_editor_property("visibility", unreal.SlateVisibility.HIT_TEST_INVISIBLE)
    save_asset(OPTIONS_PATH)


def remove_legacy_s2mm_assets() -> None:
    assets = unreal.EditorAssetLibrary.list_assets(LEGACY_S2MM_FOLDER, recursive=True)

    for asset_path in assets:
        package_path = asset_path.split(".", 1)[0]

        if not unreal.EditorAssetLibrary.delete_asset(package_path):
            raise RuntimeError(f"could not remove legacy S2MM asset {package_path}")

    report(f"LEGACY_S2MM_ASSETS_REMOVED {len(assets)}")


def make_key(key_name: str) -> unreal.Key:
    key = unreal.Key()

    if key_name:
        key.import_text(key_name)

        if key.export_text() != key_name:
            raise RuntimeError(f"FKey {key_name} imported as {key.export_text()}")

    return key


def configure_class_defaults(blueprint: unreal.Blueprint) -> None:
    class_defaults = class_defaults_of(blueprint)
    class_defaults.set_editor_property("is_tick_enabled", True)
    report(f"TICK_ENABLED {class_defaults.get_editor_property('is_tick_enabled')}")
    class_defaults.set_editor_property("should_save_data", True)
    report(f"SAVE_DATA_ENABLED {class_defaults.get_editor_property('should_save_data')}")

    if has_variable(class_defaults, "SettingsClass"):
        class_defaults.set_editor_property("SettingsClass", None)
        report("DEFAULT SettingsClass cleared")

    for variable_name, reference_path in CLASS_DEFAULTS.items():
        is_class = VARIABLES[variable_name][0] == "class"
        reference = unreal.load_class(None, reference_path) if is_class else unreal.load_asset(reference_path)

        if reference is None:
            raise RuntimeError(f"could not load {reference_path} for {variable_name}")

        class_defaults.set_editor_property(variable_name, reference)
        report(f"DEFAULT {variable_name} = {class_defaults.get_editor_property(variable_name).get_path_name()}")

    for variable_name, value in VALUE_DEFAULTS.items():
        if VARIABLES[variable_name][0] == "key_array":
            value = [make_key(key_name) for key_name in value]

        class_defaults.set_editor_property(variable_name, value)
        stored = class_defaults.get_editor_property(variable_name)
        shown = [key.export_text() for key in stored] if isinstance(value, list) else stored
        report(f"DEFAULT {variable_name} = {shown}")

    report(f"DEFAULTS_SET {len(CLASS_DEFAULTS) + len(VALUE_DEFAULTS)}")


def main() -> None:
    scan_plugin_content()
    ensure_game_feature_data()
    remove_legacy_s2mm_assets()
    ensure_save_game()
    ensure_heading()
    ensure_focusable_row()
    ensure_options()
    blueprint = ensure_blueprint()
    ensure_variables(blueprint)
    configure_class_defaults(blueprint)
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)

    for asset_path in (GAME_FEATURE_PATH, BLUEPRINT_PATH):
        save_asset(asset_path)
        report(f"SAVED {asset_path}")

    for problem in subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS]):
        report(f"TODO {problem}")

    report(f"DONE {BLUEPRINT_NAME}")


main()
