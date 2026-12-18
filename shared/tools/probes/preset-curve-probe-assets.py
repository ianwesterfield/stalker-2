"""Build the disposable preset curve probe in Zone Kit; never run against the release plugin.

Creates the scratch plugin's game feature data, two constant color curves, and an empty
ModWorldSubsystem Blueprint whose Event Graph comes from preset-curve-probe-graph.py.
Run with the scratch plugin and the Test template mounted under Plugins.
"""

import os
import tempfile

import unreal

ROOT = "/PresetCurveProbe"
FEATURE_PATH = f"{ROOT}/PresetCurveProbe"
BLUEPRINT_PATH = f"{ROOT}/BP_PresetCurveProbe"
TIMER = "CommandTimer"
# Sun and sky light colors normally sit near white, so pure tints are unmistakable.
CURVE_COLORS = {
    "C_ProbeMagenta": (1.0, 0.0, 1.0),
    "C_ProbeGreen": (0.0, 1.0, 0.0),
}

ASSETS = unreal.EditorAssetLibrary
BLUEPRINTS = unreal.BlueprintEditorLibrary


def save(asset: unreal.Object) -> None:
    if not ASSETS.save_loaded_asset(asset, only_if_is_dirty=False):
        raise RuntimeError(f"Could not save {asset.get_path_name()}")


def ensure_feature_data() -> None:
    if ASSETS.does_asset_exist(FEATURE_PATH):
        return

    feature = ASSETS.duplicate_asset("/Test/Test", FEATURE_PATH)

    if feature is None:
        raise RuntimeError("Could not duplicate /Test/Test (is the Test template mounted?)")

    save(feature)


def import_constant_curves() -> None:
    csv_folder = tempfile.mkdtemp(prefix="preset-curve-probe-")
    tasks = []

    for name, (red, green, blue) in CURVE_COLORS.items():
        csv_path = os.path.join(csv_folder, f"{name}.csv")

        # No header row: the curve importer turns every CSV row into a key, so a header becomes
        # a zero-valued key at hour 0.
        with open(csv_path, "w", encoding="ascii") as csv_file:
            csv_file.write(f"0,{red},{green},{blue},1\n24,{red},{green},{blue},1\n")

        factory = unreal.CSVImportFactory()
        factory.automated_import_settings.import_type = unreal.CSVImportType.ECSV_CURVE_LINEAR_COLOR
        factory.automated_import_settings.import_curve_interp_mode = unreal.RichCurveInterpMode.RCIM_LINEAR
        task = unreal.AssetImportTask()
        task.filename = csv_path
        task.destination_path = ROOT
        task.destination_name = name
        task.factory = factory
        task.automated = True
        task.replace_existing = True
        task.save = True
        tasks.append(task)

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)

    for name, color in CURVE_COLORS.items():
        curve = ASSETS.load_asset(f"{ROOT}/{name}")

        if curve is None:
            raise RuntimeError(f"Curve import failed for {ROOT}/{name}")

        for hour in (0.0, 12.0, 24.0):
            sampled = curve.get_linear_color_value(hour)
            channels = (sampled.r, sampled.g, sampled.b)

            if any(abs(actual - expected) > 0.001 for actual, expected in zip(channels, color)):
                raise RuntimeError(f"{name} samples {sampled} at hour {hour} instead of {color}")


def ensure_blueprint() -> None:
    if ASSETS.does_asset_exist(BLUEPRINT_PATH):
        raise RuntimeError(f"Refusing to overwrite an existing Blueprint at {BLUEPRINT_PATH}")

    parent = unreal.load_class(None, "/Script/Stalker2.ModWorldSubsystem")
    blueprint = BLUEPRINTS.create_blueprint_asset_with_parent(BLUEPRINT_PATH, parent)

    if blueprint is None:
        raise RuntimeError(f"Could not create {BLUEPRINT_PATH}")

    # "real" is the double pin type; an unknown name such as "double" silently becomes int.
    if not BLUEPRINTS.add_member_variable(blueprint, TIMER, BLUEPRINTS.get_basic_type_by_name("real")):
        raise RuntimeError(f"Could not add the {TIMER} variable")

    BLUEPRINTS.compile_blueprint(blueprint)
    defaults = unreal.get_default_object(blueprint.generated_class())
    defaults.set_editor_property("is_tick_enabled", True)
    save(blueprint)


def main() -> None:
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous(["/Test", ROOT], True)
    ensure_feature_data()
    import_constant_curves()
    ensure_blueprint()
    unreal.log("PRESET_CURVE_PROBE assets ready for Event Graph paste")


main()
