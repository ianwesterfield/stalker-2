"""Build a disposable Zone Kit sky material selector; never run against the release plugin."""

import unreal

ROOT = "/SkyPaletteSelectorProbe"
SKY_MATERIAL = "/Game/light/Clouds/Materials/M_SkySphere"
SKY_INSTANCE = "/Game/light/Clouds/Materials/MI_SkySphere"
PROBE_MATERIAL = f"{ROOT}/M_SkyPaletteSelectorProbe"
PROBE_INSTANCE = f"{ROOT}/light/Clouds/Materials/MI_SkySphere"
COLLECTION_NAME = "MPC_SkyPaletteSelectorProbe"
PARAMETER = "PaletteRow"

ASSETS = unreal.EditorAssetLibrary
MATERIALS = unreal.MaterialEditingLibrary


def duplicate(source: str, target: str) -> unreal.Object:
    asset = ASSETS.duplicate_asset(source, target)

    if asset is None:
        raise RuntimeError(f"Could not duplicate {source} to {target}")

    return asset


def connect(source: unreal.Object, target: unreal.Object, pin: str, output: str = "") -> None:
    if not MATERIALS.connect_material_expressions(source, output, target, pin):
        raise RuntimeError(f"Could not wire {source.get_name()} to {target.get_name()}.{pin}")


def build_material_assets() -> None:
    source = ASSETS.load_asset(SKY_MATERIAL)
    instance_source = ASSETS.load_asset(SKY_INSTANCE)

    if not isinstance(source, unreal.Material) or not isinstance(instance_source, unreal.MaterialInstanceConstant):
        raise RuntimeError("The vanilla sky material or material instance is unavailable")

    material = duplicate(SKY_MATERIAL, PROBE_MATERIAL)
    emissive = unreal.MaterialProperty.MP_EMISSIVE_COLOR
    original = MATERIALS.get_material_property_input_node(material, emissive)
    output = MATERIALS.get_material_property_input_node_output_name(material, emissive)

    if original is None:
        raise RuntimeError("The copied sky material has no editable emissive input")

    collection = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
        COLLECTION_NAME, ROOT, unreal.MaterialParameterCollection, unreal.MaterialParameterCollectionFactoryNew()
    )

    if collection is None:
        raise RuntimeError(f"Could not create {ROOT}/{COLLECTION_NAME}")

    scalar = unreal.CollectionScalarParameter()
    scalar.set_editor_property("parameter_name", PARAMETER)
    scalar.set_editor_property("default_value", 0.0)
    collection.set_editor_property("scalar_parameters", [scalar])
    node = MATERIALS.create_material_expression
    row = node(material, unreal.MaterialExpressionCollectionParameter, -900, -820)
    row.set_editor_property("collection", collection)
    row.set_editor_property("parameter_name", PARAMETER)

    if str(row.get_editor_property("parameter_name")) != PARAMETER:
        raise RuntimeError("The material expression did not bind the palette selector")

    magenta = node(material, unreal.MaterialExpressionConstant3Vector, -900, -700)
    magenta.set_editor_property("constant", unreal.LinearColor(0.8, 0.01, 0.45, 1.0))
    green = node(material, unreal.MaterialExpressionConstant3Vector, -900, -580)
    green.set_editor_property("constant", unreal.LinearColor(0.01, 0.8, 0.08, 1.0))
    offset = node(material, unreal.MaterialExpressionSubtract, -680, -820)
    offset.set_editor_property("const_b", 1.0)
    connect(row, offset, "A")
    row_alpha = node(material, unreal.MaterialExpressionSaturate, -460, -820)
    connect(offset, row_alpha, "")
    color = node(material, unreal.MaterialExpressionLinearInterpolate, -230, -700)
    connect(magenta, color, "A")
    connect(green, color, "B")
    connect(row_alpha, color, "Alpha")

    # 0 preserves the original sky; 1 and 2 select the two diagnostic colors.
    enabled = node(material, unreal.MaterialExpressionSaturate, -460, -970)
    connect(row, enabled, "")
    blend = node(material, unreal.MaterialExpressionLinearInterpolate, 20, -700)
    connect(original, blend, "A", str(output))
    connect(color, blend, "B")
    connect(enabled, blend, "Alpha")

    if not MATERIALS.connect_material_property(blend, "", emissive):
        raise RuntimeError("Could not connect the probe to sky emissive")

    MATERIALS.recompile_material(material)
    instance = duplicate(SKY_INSTANCE, PROBE_INSTANCE)
    MATERIALS.set_material_instance_parent(instance, material)

    for asset in (collection, material, instance):
        if not ASSETS.save_loaded_asset(asset, only_if_is_dirty=False):
            raise RuntimeError(f"Could not save {asset.get_path_name()}")

    unreal.log("SKY_PALETTE_SELECTOR built: PaletteRow 0=original, 1=magenta, 2=green")


def prepare_subsystem() -> None:
    blueprints = unreal.BlueprintEditorLibrary
    feature_path = f"{ROOT}/SkyPaletteSelectorProbe"
    blueprint_path = f"{ROOT}/BP_SkyPaletteSelectorProbe"
    collection = ASSETS.load_asset(f"{ROOT}/{COLLECTION_NAME}")

    if not ASSETS.does_asset_exist(feature_path):
        feature = duplicate("/Test/Test", feature_path)

        if not ASSETS.save_loaded_asset(feature, only_if_is_dirty=False):
            raise RuntimeError(f"Could not save {feature_path}")

    if ASSETS.does_asset_exist(blueprint_path):
        raise RuntimeError(f"Refusing to overwrite an existing Blueprint at {blueprint_path}")

    parent = unreal.load_class(None, "/Script/Stalker2.ModWorldSubsystem")
    blueprint = blueprints.create_blueprint_asset_with_parent(blueprint_path, parent)

    if blueprint is None:
        raise RuntimeError(f"Could not create {blueprint_path}")

    pin_type = blueprints.get_object_reference_type(unreal.MaterialParameterCollection.static_class())

    if not blueprints.add_member_variable(blueprint, "PaletteCollection", pin_type):
        raise RuntimeError("Could not add the palette collection variable")

    blueprints.compile_blueprint(blueprint)
    defaults = unreal.get_default_object(blueprint.generated_class())
    defaults.set_editor_property("is_tick_enabled", True)
    defaults.set_editor_property("PaletteCollection", collection)

    if not ASSETS.save_loaded_asset(blueprint, only_if_is_dirty=False):
        raise RuntimeError(f"Could not save {blueprint_path}")

    unreal.log("SKY_PALETTE_SELECTOR subsystem ready for Event Graph paste")


def main() -> None:
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous(["/Test", ROOT], True)
    paths = (PROBE_MATERIAL, PROBE_INSTANCE, f"{ROOT}/{COLLECTION_NAME}")
    existing = [path for path in paths if ASSETS.does_asset_exist(path)]

    if not existing:
        build_material_assets()
    elif len(existing) != len(paths):
        raise RuntimeError(f"Incomplete disposable material set; found {existing}")

    prepare_subsystem()


main()
