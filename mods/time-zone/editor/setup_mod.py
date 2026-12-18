"""Zone Kit (headless) setup for Time Zone.

Creates, idempotently:
  * /TimeZone/TimeZone  GameFeatureData, duplicated from GSC's /Test/Test template
  * /TimeZone/BP_TimeZone  ModWorldSubsystem Blueprint with the member variables from
    blueprint_spec.VARIABLES, ticking enabled and the menu settings on its class defaults
  * /TimeZone/WBP_TimeZone_Options, /TimeZone/WBP_TimeZone_Heading, /TimeZone/WBP_TimeZone_Row,
    and /TimeZone/SG_TimeZone for the native Options tab and independent settings file
  * /TimeZone/Sun/*  the per-period sun-position curves (sun_curves.py)
  * /TimeZone/Palette/P<code>/*  the re-timed weather curve sets, plus the commands, set table and
    preset references the Blueprint needs to switch between them (palette_sets.py)

The Event Graphs themselves are pasted (Python cannot create graph nodes), and the
ModWorldSubsystemDataAsset that makes the game start the subsystem comes from pressing Package once
in Zone Kit (see subsystem_data.py).
Run via scripts/pipeline.ps1, which mounts the mod and the template for the commandlet.
"""

import os
import shutil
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
    LEGACY_PALETTE_FOLDER,
    OPTIONS_DEFAULTS,
    OPTIONS_NAME,
    OPTIONS_PATH,
    OPTIONS_REFERENCES,
    PALETTE_FOLDER,
    PALETTE_SET_PREFIX,
    PANEL_CLASS,
    PLUGIN_NAME,
    ROW_CLASS,
    SAVE_GAME_CLASS,
    SAVE_PATH,
    SETTING_DEFAULTS,
    SETTINGS,
    STYLE_SOURCE_NAME,
    SUBSYSTEM_PARENT_CLASS,
    SUN_CURVE_FOLDER,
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
from palette_sets import (
    build_catalog,
    class_value_defaults,
    curve_asset_path,
    preset_asset_paths,
    set_curves,
)
from sun_curves import all_curves

GAME_FEATURE_TEMPLATE = "/Test/Test"
CURVE_IMPORT_BATCH = 500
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

    if kind == "class":
        return library.get_class_reference_type(unreal.load_class(None, class_path))

    if kind == "object_array":
        return library.get_array_type(library.get_object_reference_type(unreal.load_class(None, class_path)))

    if kind == "object":
        return library.get_object_reference_type(unreal.load_class(None, class_path))

    if kind.endswith("_array"):
        return library.get_array_type(library.get_basic_type_by_name(kind.removesuffix("_array")))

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

        is_added = unreal.BlueprintEditorLibrary.add_member_variable(
            blueprint, variable_name, pin_type,
        )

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
    legacy_folder = f"/{PLUGIN_NAME}/S2MM"
    assets = unreal.EditorAssetLibrary.list_assets(legacy_folder, recursive=True)

    for asset_path in assets:
        package_path = asset_path.split(".", 1)[0]

        if not unreal.EditorAssetLibrary.delete_asset(package_path):
            raise RuntimeError(f"could not remove legacy S2MM asset {package_path}")

    report(f"LEGACY_S2MM_ASSETS_REMOVED {len(assets)}")


def configure_class_defaults(blueprint: unreal.Blueprint) -> None:
    class_defaults = class_defaults_of(blueprint)
    class_defaults.set_editor_property("is_tick_enabled", True)
    report(f"TICK_ENABLED {class_defaults.get_editor_property('is_tick_enabled')}")

    if has_variable(class_defaults, "SettingsClass"):
        class_defaults.set_editor_property("SettingsClass", None)
        report("DEFAULT SettingsClass cleared")

    for variable_name, class_path in CLASS_DEFAULTS.items():
        reference = unreal.load_class(None, class_path)

        if reference is None:
            raise RuntimeError(f"could not load {class_path} for {variable_name}")

        class_defaults.set_editor_property(variable_name, reference)
        report(f"DEFAULT {variable_name} = {class_defaults.get_editor_property(variable_name).get_path_name()}")

    value_defaults = {**VALUE_DEFAULTS, **class_value_defaults()}

    for variable_name, value in value_defaults.items():
        class_defaults.set_editor_property(variable_name, value)
        stored = class_defaults.get_editor_property(variable_name)
        report(f"DEFAULT {variable_name} = {describe(list(stored) if isinstance(value, list) else stored)}")

    presets = [unreal.load_asset(asset_path) for asset_path in preset_asset_paths()]

    if None in presets:
        raise RuntimeError(f"could not load every weather preset: {preset_asset_paths()}")

    class_defaults.set_editor_property("PalettePresets", presets)
    report(f"DEFAULT PalettePresets = {len(class_defaults.get_editor_property('PalettePresets'))} presets")
    report(f"DEFAULTS_SET {len(CLASS_DEFAULTS) + len(value_defaults) + 1}")


def describe(value) -> str:
    """A log-sized view of a class default; the palette commands run to kilobytes."""
    if isinstance(value, list):
        return f"{len(value)} entries"

    text = str(value)
    return text if len(text) <= 60 else f"{text[:60]}... ({len(text)} characters)"


def check_first_keys(imported_csv: dict[str, str]) -> None:
    """Fail when an imported curve does not read back its first CSV row.

    The importer keys every row, so a stray row such as a header lands as a zero key at hour 0.
    """
    for asset_path, csv_text in imported_csv.items():
        time_text, *value_texts = csv_text.splitlines()[0].split(",")
        curve = unreal.load_asset(asset_path)

        if isinstance(curve, unreal.CurveFloat):
            sampled = [curve.get_float_value(float(time_text))]
        else:
            # The adjusted read round-trips through HSV, which mangles the sun curves' negative pitch.
            color = curve.get_unadjusted_linear_color_value(float(time_text))
            sampled = [color.r, color.g, color.b, color.a]

        for actual, value_text in zip(sampled, value_texts):
            expected = float(value_text)

            if abs(actual - expected) > 0.001 + abs(expected) * 0.0001:
                raise RuntimeError(f"{asset_path} reads {sampled} at hour {time_text}, expected {value_texts}")


def curve_import_task(csv_path: str, folder: str, name: str, curve_type: str) -> unreal.AssetImportTask:
    factory = unreal.CSVImportFactory()
    # Constant-stepped keys make the sun/moon teleport ~4 degrees per key, which TAA renders
    # as a fan of ghost copies; interpolate linearly like the vanilla curves.
    factory.automated_import_settings.import_curve_interp_mode = unreal.RichCurveInterpMode.RCIM_LINEAR

    if curve_type == "CurveFloat":
        factory.automated_import_settings.import_type = unreal.CSVImportType.ECSV_CURVE_FLOAT
    else:
        factory.automated_import_settings.import_type = unreal.CSVImportType.ECSV_CURVE_LINEAR_COLOR

    task = unreal.AssetImportTask()
    task.filename = csv_path
    task.destination_path = folder
    task.destination_name = name
    task.factory = factory
    task.automated = True
    task.replace_existing = True
    task.save = True
    return task


def read_text(file_path: str) -> str | None:
    if not os.path.isfile(file_path):
        return None

    with open(file_path, encoding="ascii") as text_file:
        return text_file.read()


def import_changed_curves(curves: list[tuple[str, str, str, str]]) -> int:
    """Import the (asset path, CSV path, CSV text, curve type) entries that are new or changed.

    The CSV kept on disk records what each asset was imported from, so an unchanged catalog
    re-runs in seconds instead of re-importing every curve. Returns how many were imported.
    """
    tasks = []
    imported_csv = {}
    written = []

    for asset_path, csv_path, csv_text, curve_type in curves:
        if unreal.EditorAssetLibrary.does_asset_exist(asset_path) and read_text(csv_path) == csv_text:
            continue

        os.makedirs(os.path.dirname(csv_path), exist_ok=True)

        with open(csv_path, "w", encoding="ascii") as csv_file:
            csv_file.write(csv_text)

        folder, name = asset_path.rsplit("/", 1)
        written.append(csv_path)
        imported_csv[asset_path] = csv_text
        tasks.append(curve_import_task(csv_path, folder, name, curve_type))

    if not tasks:
        return 0

    try:
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
        missing = [asset_path for asset_path in imported_csv if not unreal.EditorAssetLibrary.does_asset_exist(asset_path)]

        if missing:
            raise RuntimeError(f"curve import failed for {len(missing)}: {', '.join(missing[:5])}")

        check_first_keys(imported_csv)
    except Exception:
        # Without its CSV a curve counts as changed, so the next run imports the whole batch again.
        for csv_path in written:
            os.remove(csv_path)

        raise

    return len(tasks)


def remove_stale_assets(folder: str, expected: set[str], expected_folders: set[str]) -> int:
    """Delete assets under folder that are no longer generated; whole stale subfolders go at once."""
    stale = [
        asset_path.split(".")[0] for asset_path in unreal.EditorAssetLibrary.list_assets(folder, recursive=True)
        if asset_path.split(".")[0] not in expected
    ]
    stale_folders = set()

    for asset_path in stale:
        subfolder = "/".join(asset_path.split("/")[:len(folder.split("/")) + 1])

        if subfolder == asset_path or subfolder in expected_folders:
            unreal.EditorAssetLibrary.delete_asset(asset_path)
        else:
            stale_folders.add(subfolder)

    for subfolder in sorted(stale_folders):
        unreal.EditorAssetLibrary.delete_directory(subfolder)

    return len(stale)


def ensure_sun_curves() -> None:
    """Import the per-period, per-noon-shift CurveLinearColor assets from generated CSV key tables."""
    csv_dir = os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "out", "sun_curves")
    curves = all_curves()
    expected = {f"{SUN_CURVE_FOLDER}/{curve.name}" for curve in curves}
    removed = remove_stale_assets(SUN_CURVE_FOLDER, expected, set())
    imported = 0

    for batch_start in range(0, len(curves), CURVE_IMPORT_BATCH):
        imported += import_changed_curves([
            (f"{SUN_CURVE_FOLDER}/{curve.name}", os.path.join(csv_dir, f"{curve.name}.csv"), curve.to_csv(), "CurveLinearColor")
            for curve in curves[batch_start:batch_start + CURVE_IMPORT_BATCH]
        ])

    if os.path.isdir(csv_dir):
        for file_name in os.listdir(csv_dir):
            if f"{SUN_CURVE_FOLDER}/{file_name.removesuffix('.csv')}" not in expected:
                os.remove(os.path.join(csv_dir, file_name))

    report(f"SUN_CURVES {len(curves)} in {SUN_CURVE_FOLDER} ({imported} imported, {removed} stale removed)")


def remove_legacy_palette(csv_root: str) -> None:
    """Drop the retired one-period bake: it cooked as OverrideContent over the vanilla curves."""
    if unreal.EditorAssetLibrary.does_directory_exist(LEGACY_PALETTE_FOLDER):
        is_removed = unreal.EditorAssetLibrary.delete_directory(LEGACY_PALETTE_FOLDER)
        report(f"PALETTE_LEGACY removed {LEGACY_PALETTE_FOLDER} {is_removed}")

    shutil.rmtree(os.path.join(os.path.dirname(csv_root), "palette"), ignore_errors=True)


def ensure_palette_curves() -> None:
    """Import every palette set's re-timed curves: plugin content the Blueprint switches between."""
    csv_root = os.path.join(unreal.Paths.project_dir(), "Mods", PLUGIN_NAME, "out", "palette_sets")
    remove_legacy_palette(csv_root)
    sets, _ = build_catalog()
    set_folders = {palette_set.folder for palette_set in sets}
    expected = set()
    imported = 0

    for palette_set in sets:
        curves = [
            (
                curve_asset_path(palette_set, curve),
                os.path.join(csv_root, palette_set.code, curve.family, f"{curve.name}.csv"),
                curve.to_csv(), curve.curve_type,
            )
            for curve in set_curves(palette_set)
        ]
        expected.update(asset_path for asset_path, _, _, _ in curves)
        imported += import_changed_curves(curves)

    removed = remove_stale_assets(PALETTE_FOLDER, expected, set_folders)

    if os.path.isdir(csv_root):
        for code in os.listdir(csv_root):
            if f"{PALETTE_FOLDER}/{PALETTE_SET_PREFIX}{code}" not in set_folders:
                shutil.rmtree(os.path.join(csv_root, code), ignore_errors=True)

    report(
        f"PALETTE {len(sets)} sets, {len(expected)} curves in {PALETTE_FOLDER} "
        f"({imported} imported, {removed} stale removed)"
    )


def refresh_curves() -> None:
    """Re-import only the sun and palette curves; Blueprints and Options assets stay untouched."""
    scan_plugin_content()
    ensure_sun_curves()
    ensure_palette_curves()
    remove_legacy_s2mm_assets()
    report("CURVES_DONE")


def main() -> None:
    scan_plugin_content()
    ensure_game_feature_data()
    remove_legacy_s2mm_assets()
    ensure_sun_curves()
    ensure_palette_curves()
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


# scripts/pipeline.ps1 -Curves sets the scope to refresh curve assets on an already set-up mod.
if os.environ.get("TIMEZONE_SETUP_SCOPE") == "curves":
    refresh_curves()
else:
    main()
