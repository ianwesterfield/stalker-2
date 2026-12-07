"""Build the Molotov's own animation set so the RGD5 it borrows from keeps its pin pull and idles.

Vanilla routing: GrenadeAnimBlueprint (item config) -> AnimBP_Rgd5_fp, whose WeaponAnimCollection
(AninCollection_fp_Rgd5) holds the hands AnimBP, the throw montages and the inactive long idles.
This step creates Molotov copies of that chain under /MolotovBottle/Anims:

  - MG_*molotov* throw montages without the "TearOff" pin-pull section (see molotov_anim_text.py).
  - AnimCollection_Molotov_fp: the throw map points at those montages; long idles never launch.
  - AnimBP_Molotov_fp: the bottle AnimBP, using that collection. GrenadeMolotov.cfg selects it.

Montage section/segment/notify fields are not exposed to Python, so they are written with the
engine's "set" console command (ImportText on any property). Every value is re-derived from the
vanilla asset on each run, so existing copies are simply overwritten.

Runs inside editor_headless_all.py. Sentinel MOLOTOV_ANIMS_DONE.
"""

import os
import sys
import tempfile

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from molotov_anim_text import (
    disable_long_idles,
    has_tear_off,
    read_top_level_properties,
    retarget_montages,
    throw_montage_paths,
    trim_tear_off,
)

ANIM_FOLDER = "/MolotovBottle/Anims"
ANIM_BLUEPRINT_PATH = f"{ANIM_FOLDER}/AnimBP_Molotov_fp"
COLLECTION_PATH = f"{ANIM_FOLDER}/AnimCollection_Molotov_fp"
VANILLA_ANIM_BLUEPRINT_PATH = "/Game/_STALKER2/Animations/Weapons/grenades/RGD5/AnimBP_Rgd5_fp"
VANILLA_COLLECTION_PATH = "/Game/_STALKER2/Animations/Weapons/grenades/RGD5/AnimCollections/AninCollection_fp_Rgd5"


def package_path(object_path: str) -> str:
    return object_path.split(".", 1)[0]


def asset_name(object_path: str) -> str:
    return object_path.rsplit(".", 1)[1]


def molotov_montage_name(vanilla_name: str) -> str:
    return vanilla_name.replace("rgd5", "molotov") if "rgd5" in vanilla_name else f"{vanilla_name}_molotov"


def export_t3d(asset: unreal.Object) -> str:
    with tempfile.TemporaryDirectory() as folder:
        task = unreal.AssetExportTask()
        task.object = asset
        task.filename = os.path.join(folder, f"{asset.get_name()}.t3d")
        task.automated = True
        task.prompt = False
        task.replace_identical = True
        assert unreal.Exporter.run_asset_export_task(task), f"MOLOTOV_ANIMS_FAIL: T3D export of {asset.get_path_name()}"

        with open(task.filename, encoding="utf-8-sig") as handle:
            return handle.read()


def load_or_duplicate(source_path: str, target_path: str) -> unreal.Object:
    if unreal.EditorAssetLibrary.does_asset_exist(target_path):
        return unreal.EditorAssetLibrary.load_asset(target_path)

    copy = unreal.EditorAssetLibrary.duplicate_asset(source_path, target_path)
    assert copy, f"MOLOTOV_ANIMS_FAIL: could not duplicate {source_path} to {target_path}"
    return copy


def set_hidden_property(world: unreal.World, asset: unreal.Object, name: str, value: str) -> None:
    unreal.SystemLibrary.execute_console_command(world, f"set {asset.get_path_name()} {name} {value}")


def build_trimmed_montage(world: unreal.World, vanilla_path: str) -> unreal.AnimMontage:
    vanilla = unreal.EditorAssetLibrary.load_asset(vanilla_path)
    target_path = f"{ANIM_FOLDER}/{molotov_montage_name(asset_name(vanilla_path))}"
    montage = load_or_duplicate(package_path(vanilla_path), target_path)
    tear_off_length, values = trim_tear_off(read_top_level_properties(export_t3d(vanilla)), montage.get_path_name())

    for name, value in values.items():
        set_hidden_property(world, montage, name, value)

    expected_length = vanilla.get_play_length() - tear_off_length
    first_section = str(montage.get_section_name(0))
    assert montage.get_section_index("TearOff") == -1, f"MOLOTOV_ANIMS_FAIL: {target_path} kept its TearOff"
    assert first_section == "Prepare", f"MOLOTOV_ANIMS_FAIL: {target_path} starts at {first_section}"
    assert abs(montage.get_play_length() - expected_length) < 1.0e-3, (
        f"MOLOTOV_ANIMS_FAIL: {target_path} is {montage.get_play_length()}s, expected {expected_length}s"
    )
    trimmed_export = export_t3d(montage)
    slot_tracks = "".join(read_top_level_properties(trimmed_export)["SlotAnimTracks"])

    if "tear_off" in slot_tracks.lower():
        dump_path = os.path.join(tempfile.gettempdir(), f"{montage.get_name()}.t3d")

        with open(dump_path, "w", encoding="utf-8") as handle:
            handle.write(trimmed_export)

        raise AssertionError(f"MOLOTOV_ANIMS_FAIL: {target_path} still plays a tear-off segment (export: {dump_path})")

    unreal.log(f"[molotov-anims] {target_path} trimmed {tear_off_length:.3f}s pin pull")
    return montage


def build_collection(world: unreal.World) -> tuple[unreal.Object, list[unreal.Object]]:
    vanilla = unreal.EditorAssetLibrary.load_asset(VANILLA_COLLECTION_PATH)
    collection = load_or_duplicate(VANILLA_COLLECTION_PATH, COLLECTION_PATH)
    internal = vanilla.get_editor_property("internal_animations")
    weapon = vanilla.get_editor_property("weapon_animations")
    replacements, montages = {}, []

    for vanilla_path in throw_montage_paths(internal.export_text()):
        if not has_tear_off(read_top_level_properties(export_t3d(unreal.EditorAssetLibrary.load_asset(vanilla_path)))):
            unreal.log(f"[molotov-anims] {vanilla_path} has no pin pull; shared with the RGD5")
            continue

        montage = build_trimmed_montage(world, vanilla_path)
        replacements[vanilla_path] = montage.get_path_name()
        montages.append(montage)

    assert replacements, "MOLOTOV_ANIMS_FAIL: no throw montage had a TearOff section"
    assert internal.import_text(retarget_montages(internal.export_text(), replacements)), (
        "MOLOTOV_ANIMS_FAIL: internal animations rejected the retargeted throw map"
    )
    assert weapon.import_text(disable_long_idles(weapon.export_text())), (
        "MOLOTOV_ANIMS_FAIL: weapon animations rejected the long-idle delay"
    )
    collection.set_editor_property("internal_animations", internal)
    collection.set_editor_property("weapon_animations", weapon)

    saved_internal = collection.get_editor_property("internal_animations").export_text()
    saved_weapon = collection.get_editor_property("weapon_animations").export_text()
    stale = [path for path in replacements if f"'{path}'" in saved_internal]
    assert not stale, f"MOLOTOV_ANIMS_FAIL: collection still throws with {stale}"
    assert "TimeToLaunchInactiveIdle=1000000000" in saved_weapon, "MOLOTOV_ANIMS_FAIL: long idle still enabled"
    return collection, montages


def build_anim_blueprint(collection: unreal.Object) -> unreal.AnimBlueprint:
    anim_blueprint = load_or_duplicate(VANILLA_ANIM_BLUEPRINT_PATH, ANIM_BLUEPRINT_PATH)
    unreal.BlueprintEditorLibrary.compile_blueprint(anim_blueprint)

    defaults = unreal.get_default_object(anim_blueprint.generated_class())
    defaults.set_editor_property("weapon_anim_collection", collection)
    assigned = defaults.get_editor_property("weapon_anim_collection")
    assert assigned == collection, f"MOLOTOV_ANIMS_FAIL: {ANIM_BLUEPRINT_PATH} uses {assigned}"
    return anim_blueprint


world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
collection, montages = build_collection(world)
anim_blueprint = build_anim_blueprint(collection)
save_results = [
    unreal.EditorAssetLibrary.save_loaded_asset(asset, only_if_is_dirty=False)
    for asset in (*montages, collection, anim_blueprint)
]
saved = all(save_results)
unreal.log(f"MOLOTOV_ANIMS_DONE saved={saved} montages={len(montages)}")
