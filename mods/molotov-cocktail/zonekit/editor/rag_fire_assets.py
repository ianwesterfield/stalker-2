"""The held rag's fire: a copy of the player-burn Niagara system whose flame sprites skip the depth test.

In-hands meshes, the rag included, render after translucency, so with depth testing the flame sprites only
showed round the cloth's outline. The rag material's own flipbook (MolotovBottle asset pipeline's
editor_rag_glow.py) reads the same flame texture the same way, so the cloth's face matches the sprites.
"""

from pathlib import Path

import unreal

from blueprint_spec import (
    RAG_FIRE_MATERIAL,
    RAG_FIRE_RENDERER,
    RAG_FIRE_SOURCE_MATERIAL,
    RAG_FIRE_SOURCE_SYSTEM,
    RAG_FIRE_SYSTEM,
    RAG_SAMPLER_MATERIAL,
    RAG_SPAWN_MESH,
)


def asset_package(asset_path: str) -> str:
    return asset_path.split(".", 1)[0]


def build_flame_material() -> unreal.Material:
    material = unreal.EditorAssetLibrary.duplicate_asset(
        asset_package(RAG_FIRE_SOURCE_MATERIAL), asset_package(RAG_FIRE_MATERIAL)
    )

    if material is None:
        raise RuntimeError(f"could not duplicate {RAG_FIRE_SOURCE_MATERIAL}")

    material.set_editor_property("disable_depth_test", True)
    unreal.MaterialEditingLibrary.recompile_material(material)
    return material


def build_fire_system(material: unreal.Material) -> unreal.NiagaraSystem:
    system = unreal.EditorAssetLibrary.duplicate_asset(
        asset_package(RAG_FIRE_SOURCE_SYSTEM), asset_package(RAG_FIRE_SYSTEM)
    )

    if system is None:
        raise RuntimeError(f"could not duplicate {RAG_FIRE_SOURCE_SYSTEM}")

    renderer = unreal.find_object(None, f"{system.get_path_name()}:{RAG_FIRE_RENDERER}")

    if renderer is None:
        raise RuntimeError(f"{RAG_FIRE_SYSTEM} has no {RAG_FIRE_RENDERER}")

    renderer.set_editor_property("material", material)
    return system


def rag_fire_problems() -> list[str]:
    material = unreal.load_asset(RAG_FIRE_MATERIAL)
    system = unreal.load_asset(RAG_FIRE_SYSTEM)

    if material is None or system is None:
        return [f"{RAG_FIRE_MATERIAL} or {RAG_FIRE_SYSTEM} missing (run pipeline.ps1 -Setup)"]

    problems = []

    if not material.get_editor_property("disable_depth_test"):
        problems.append(f"{RAG_FIRE_MATERIAL} still depth tests, so the cloth hides its flames")

    renderer = unreal.find_object(None, f"{system.get_path_name()}:{RAG_FIRE_RENDERER}")
    renderer_material = renderer.get_editor_property("material") if renderer is not None else None

    if renderer_material is None or renderer_material.get_path_name() != RAG_FIRE_MATERIAL:
        problems.append(f"{RAG_FIRE_SYSTEM} {RAG_FIRE_RENDERER} draws with {renderer_material}")

    sampler = unreal.load_asset(RAG_SPAWN_MESH)
    invisible = unreal.load_asset(RAG_SAMPLER_MATERIAL)

    if sampler is None or invisible is None:
        problems.append("rag sampler mesh or invisible material missing (run pipeline.ps1 -Setup)")
    else:
        slots = sampler.get_editor_property("materials")

        if not slots or any(slot.get_editor_property("material_interface") != invisible for slot in slots):
            problems.append("rag sampler must use the invisible material in every slot")

        if invisible.get_editor_property("blend_mode") != unreal.BlendMode.BLEND_MASKED:
            problems.append("rag sampler material must be masked")

    return problems


def ensure_sampler_material() -> unreal.Material:
    material = unreal.load_asset(RAG_SAMPLER_MATERIAL) if (
        unreal.EditorAssetLibrary.does_asset_exist(RAG_SAMPLER_MATERIAL)
    ) else None

    if material is None:
        package = asset_package(RAG_SAMPLER_MATERIAL)
        folder, name = package.rsplit("/", 1)
        material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            name, folder, unreal.Material, unreal.MaterialFactoryNew()
        )

    assert isinstance(material, unreal.Material), f"could not create {RAG_SAMPLER_MATERIAL}"
    unreal.MaterialEditingLibrary.delete_all_material_expressions(material)
    material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    material.set_editor_property("used_with_skeletal_mesh", True)
    zero = unreal.MaterialEditingLibrary.create_material_expression(material, unreal.MaterialExpressionConstant)
    zero.set_editor_property("r", 0.0)
    assert unreal.MaterialEditingLibrary.connect_material_property(
        zero, "", unreal.MaterialProperty.MP_OPACITY_MASK
    ), "could not connect invisible sampler opacity mask"
    unreal.MaterialEditingLibrary.recompile_material(material)
    assert unreal.EditorAssetLibrary.save_loaded_asset(material, only_if_is_dirty=False), (
        f"could not save {RAG_SAMPLER_MATERIAL}"
    )
    return material


def import_rag_sampler(report) -> None:
    source = Path(__file__).resolve().parents[2] / "asset-pipeline" / "out" / "SK_MolotovRagSpawn.fbx"

    if not source.is_file():
        raise FileNotFoundError(f"{source} missing; run the Bottle pipeline with Blender enabled")

    skeleton = unreal.load_asset("/Game/_STALKER2/SkeletalMeshes/weapons/grenades/RGD5/SKEL_RGD5.SKEL_RGD5")
    assert skeleton is not None, "vanilla SKEL_RGD5 missing"
    pipeline = unreal.InterchangeGenericAssetsPipeline()
    settings = pipeline.get_editor_property("common_skeletal_meshes_and_animations_properties")
    settings.set_editor_property("skeleton", skeleton)
    pipeline.get_editor_property("mesh_pipeline").set_editor_property("create_physics_asset", False)
    materials = pipeline.get_editor_property("material_pipeline")
    materials.set_editor_property("import_materials", False)
    materials.get_editor_property("texture_pipeline").set_editor_property("import_textures", False)
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.reimport_asset = unreal.EditorAssetLibrary.load_asset(RAG_SPAWN_MESH) if (
        unreal.EditorAssetLibrary.does_asset_exist(RAG_SPAWN_MESH)
    ) else None
    params.override_pipelines = [unreal.SoftObjectPath(pipeline.get_path_name())]
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    source_data = unreal.InterchangeManager.create_source_data(str(source))
    manager.import_asset(RAG_SPAWN_MESH.rsplit("/", 1)[0], source_data, params)
    mesh = unreal.load_asset(RAG_SPAWN_MESH)
    assert isinstance(mesh, unreal.SkeletalMesh), f"could not import {RAG_SPAWN_MESH}"
    assert mesh.get_editor_property("skeleton") == skeleton, "rag sampler has the wrong skeleton"
    assert mesh.get_editor_property("physics_asset") is None, "rag sampler should not have physics"
    invisible = ensure_sampler_material()
    slots = list(mesh.get_editor_property("materials"))
    assert slots, "rag sampler has no material slots"

    for slot in slots:
        slot.set_editor_property("material_interface", invisible)

    mesh.set_editor_property("materials", slots)
    assert unreal.EditorAssetLibrary.save_loaded_asset(mesh, only_if_is_dirty=False), f"could not save {RAG_SPAWN_MESH}"
    report(f"RAG_SAMPLER {RAG_SPAWN_MESH}")


def ensure_rag_fire(report) -> None:
    """Builds both copies; scripts/pipeline.ps1 -Setup deletes the previous ones first."""
    import_rag_sampler(report)
    material = build_flame_material()
    system = build_fire_system(material)

    for asset in (material, system):
        if not unreal.EditorAssetLibrary.save_loaded_asset(asset, only_if_is_dirty=False):
            raise RuntimeError(f"could not save {asset.get_path_name()}")

    problems = rag_fire_problems()

    if problems:
        raise RuntimeError("; ".join(problems))

    report(f"RAG_FIRE {RAG_FIRE_SYSTEM} with {RAG_FIRE_MATERIAL}")
