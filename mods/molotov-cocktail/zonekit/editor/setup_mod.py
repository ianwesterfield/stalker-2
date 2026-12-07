"""Zone Kit (headless) setup for the MolotovFire mod.

Creates, idempotently:
  * /MolotovFire/MolotovFire  GameFeatureData, duplicated from GSC's /Test/Test template
  * /MolotovFire/BP_MolotovFirePatch  child of the vanilla BP_BonFire with an ApplyEffectComponent
    (MolotovBurn) that applies the pak's MolotovBurning effect and a NiagaraComponent (MolotovFlames)
    lifted out of the sunken patch
  * /MolotovFire/BP_MolotovFire  ModWorldSubsystem Blueprint with the member variables from
    blueprint_spec.VARIABLES, ticking enabled and CLASS_DEFAULTS / OBJECT_DEFAULTS / VALUE_DEFAULTS on its
    class defaults
  * /MolotovFire/NS_MolotovRagFire + M_MolotovRagFire  the held rag's fire, drawn in the foreground FOV
    (rag_fire_assets.py; rebuilt on every run)

The Event Graph itself is pasted (Python cannot create graph nodes), and the ModWorldSubsystemDataAsset
that makes the game start the subsystem comes from pressing Package once in Zone Kit.
Run via scripts/pipeline.ps1, which mounts the plugin and the template for the commandlet.
"""

import os
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)
sys.path.insert(0, os.path.join(EDITOR_DIR, "..", "..", "..", "..", "shared", "zonekit"))

from blueprint_spec import (  # noqa: E402
    BLUEPRINT_CLASS,
    BLUEPRINT_NAME,
    BLUEPRINT_PATH,
    BONFIRE_CLASS,
    BURN_EFFECT_SID,
    CLASS_DEFAULTS,
    FIRE_PATCH_EFFECT,
    FIRE_PATCH_FLAME_SYSTEM,
    FIRE_PATCH_FLAMES,
    FIRE_PATCH_PATH,
    GROUND_SINK,
    OBJECT_DEFAULTS,
    PLUGIN_NAME,
    STRUCT_DEFAULTS,
    SUBSYSTEM_PARENT_CLASS,
    VALUE_DEFAULTS,
    VARIABLES,
)
from craft_widget import ensure_craft_widget  # noqa: E402
from effect_data import effect_sids, make_effects  # noqa: E402
from rag_fire_assets import ensure_rag_fire  # noqa: E402
from subsystem_data import subsystem_data_problems  # noqa: E402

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


def ensure_blueprint(asset_path: str, parent_class_path: str) -> unreal.Blueprint:
    if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        report(f"BLUEPRINT exists {asset_path}")
        return unreal.load_asset(asset_path)

    parent_class = unreal.load_class(None, parent_class_path)

    if parent_class is None:
        raise RuntimeError(f"could not load parent class {parent_class_path}")

    blueprint = unreal.BlueprintEditorLibrary.create_blueprint_asset_with_parent(asset_path, parent_class)

    if blueprint is None:
        raise RuntimeError(f"could not create {asset_path}")

    report(f"BLUEPRINT created {asset_path}")
    return blueprint


def find_component_template(blueprint: unreal.Blueprint, component_name: str) -> unreal.Object | None:
    subobjects = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    library = unreal.SubobjectDataBlueprintFunctionLibrary

    for handle in subobjects.k2_gather_subobject_data_for_blueprint(blueprint):
        data = library.get_data(handle)

        if str(library.get_variable_name(data)) == component_name:
            return library.get_object(data)

    return None


def add_component(blueprint: unreal.Blueprint, component_name: str, component_class: type) -> unreal.Object:
    """The named component template, added under the root if the Blueprint does not have it yet."""
    component = find_component_template(blueprint, component_name)

    if component is not None:
        return component

    subobjects = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    root_handle = subobjects.k2_gather_subobject_data_for_blueprint(blueprint)[0]
    parameters = unreal.AddNewSubobjectParams(
        parent_handle=root_handle, new_class=component_class, blueprint_context=blueprint
    )
    new_handle, failure = subobjects.add_new_subobject(parameters)

    if not unreal.SubobjectDataBlueprintFunctionLibrary.is_handle_valid(new_handle):
        raise RuntimeError(f"could not add {component_name}: {failure}")

    subobjects.rename_subobject(new_handle, unreal.Text(component_name))
    component = find_component_template(blueprint, component_name)

    if component is None:
        raise RuntimeError(f"{component_name} was added but cannot be found by name")

    report(f"COMPONENT added {component_name}")
    return component


def ensure_fire_patch() -> unreal.Blueprint:
    """BP_BonFire child with visible flames, whose MolotovBurn component sets NPCs alight."""
    blueprint = ensure_blueprint(FIRE_PATCH_PATH, BONFIRE_CLASS)

    vanilla_burn = find_component_template(blueprint, "ApplyEffect")
    report(f"BONFIRE_APPLY_EFFECT {effect_sids(vanilla_burn) if vanilla_burn else 'not found'}")

    burner = add_component(blueprint, FIRE_PATCH_EFFECT, unreal.ApplyEffectComponent)
    burner.set_editor_property("effects_to_apply", make_effects([BURN_EFFECT_SID]))
    report(f"PATCH_EFFECTS {effect_sids(burner)}")

    flame_system = unreal.load_asset(FIRE_PATCH_FLAME_SYSTEM)

    if flame_system is None:
        raise RuntimeError(f"could not load {FIRE_PATCH_FLAME_SYSTEM}")

    flames = add_component(blueprint, FIRE_PATCH_FLAMES, unreal.NiagaraComponent)
    flames.set_editor_property("asset", flame_system)
    flames.set_editor_property("auto_activate", True)
    flames.set_editor_property("relative_location", unreal.Vector(0.0, 0.0, GROUND_SINK))
    report(f"PATCH_FLAMES {flames.get_editor_property('asset').get_path_name()}")

    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    return blueprint


def variable_pin_type(kind: str, class_path: str | None) -> unreal.EdGraphPinType:
    library = unreal.BlueprintEditorLibrary
    # "real" yields PinSubCategory="double"; unknown names such as "double" silently fall back to int.
    basic_names = {"bool": "bool", "int": "int", "double": "real"}

    if kind == "class":
        return library.get_class_reference_type(unreal.load_class(None, class_path))

    if kind == "object":
        return library.get_object_reference_type(unreal.load_class(None, class_path))

    if kind == "object_array":
        return library.get_array_type(library.get_object_reference_type(unreal.load_class(None, class_path)))

    if kind == "struct":
        return library.get_struct_type(unreal.load_object(None, class_path))

    if kind == "vector_array":
        return library.get_array_type(library.get_struct_type(unreal.Vector.static_struct()))

    if kind.endswith("_array"):
        return library.get_array_type(library.get_basic_type_by_name(basic_names[kind.removesuffix("_array")]))

    return library.get_basic_type_by_name(basic_names[kind])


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

    for variable_name, asset_path in OBJECT_DEFAULTS.items():
        asset = unreal.load_asset(asset_path)

        if asset is None:
            raise RuntimeError(f"could not load {asset_path} for {variable_name}")

        class_defaults.set_editor_property(variable_name, asset)
        report(f"DEFAULT {variable_name} = {class_defaults.get_editor_property(variable_name).get_path_name()}")

    for variable_name, value in VALUE_DEFAULTS.items():
        class_defaults.set_editor_property(variable_name, value)
        stored = class_defaults.get_editor_property(variable_name)
        report(f"DEFAULT {variable_name} = {list(stored) if isinstance(value, list) else stored}")

    for variable_name, text in STRUCT_DEFAULTS.items():
        value = class_defaults.get_editor_property(variable_name)
        value.import_text(text)
        class_defaults.set_editor_property(variable_name, value)
        stored = class_defaults.get_editor_property(variable_name).export_text()

        if stored != text:
            raise RuntimeError(f"{variable_name} default is {stored}, expected {text}")

        report(f"DEFAULT {variable_name} = {stored}")

    report(f"DEFAULTS_SET {len(CLASS_DEFAULTS) + len(OBJECT_DEFAULTS) + len(VALUE_DEFAULTS) + len(STRUCT_DEFAULTS)}")


def main() -> None:
    scan_plugin_content()
    ensure_game_feature_data()
    ensure_fire_patch()
    ensure_rag_fire(report)
    ensure_craft_widget()
    report("CRAFT_WIDGET saved")
    blueprint = ensure_blueprint(BLUEPRINT_PATH, SUBSYSTEM_PARENT_CLASS)
    ensure_variables(blueprint)
    configure_class_defaults(blueprint)
    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)

    for asset_path in (GAME_FEATURE_PATH, FIRE_PATCH_PATH, BLUEPRINT_PATH):
        is_saved = unreal.EditorAssetLibrary.save_asset(asset_path, only_if_is_dirty=False)
        report(f"SAVED {asset_path} {is_saved}")

    for problem in subsystem_data_problems(PLUGIN_NAME, [BLUEPRINT_CLASS]):
        report(f"TODO {problem}")

    report(f"DONE {BLUEPRINT_NAME}")


main()
