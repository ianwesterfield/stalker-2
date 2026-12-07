"""Move the in-hands rag simulation into a component-space RigidBody post-process Animation Blueprint.

World-space physics on the held bottle runs a frame behind the first-person hands, so the simulated
links trail the animated mouth on fast turns and the cloth stretches. A RigidBody anim node simulates
in the mesh's component space alongside the animated pose, so the mouth and links stay in sync.

  - SKEL_RGD5 override: the RigidBody node maps bodies through SKELETON bone indices, but the rag
    bones are merged into the vanilla skeleton only in memory by each reimport. A copy carrying them
    is saved under the plugin's /_STALKER2 mirror path, which the cook remaps over /Game. Merged bones
    are appended, so the vanilla bone indices that cooked RGD5 animations rely on stay valid.
  - ABP_MolotovRag: created once (its AnimGraph is pasted in Zone Kit from build_rag_anim_graph.py)
    and assigned as SK_MolotovBottle's post-process Animation Blueprint.

Runs inside editor_headless_all.py after editor_reimport_sk.py (the merge) and editor_fix_phys.py.
Sentinel RAG_ANIM_DONE.
"""

import unreal

ANIM_BLUEPRINT_NAME = "ABP_MolotovRag"
PLUGIN = "/MolotovBottle"
RAG_BONES = ["jnt_fuse", "jnt_fuse_01", "jnt_fuse_02", "jnt_fuse_03", "jnt_fuse_04", "jnt_fuse_end"]
SK_PATH = f"{PLUGIN}/SK_MolotovBottle"
VANILLA_SKELETON_PATH = "/Game/_STALKER2/SkeletalMeshes/weapons/grenades/RGD5/SKEL_RGD5"
OVERRIDE_SKELETON_PATH = VANILLA_SKELETON_PATH.replace("/Game/", f"{PLUGIN}/", 1)
ANIM_BLUEPRINT_PATH = f"{PLUGIN}/{ANIM_BLUEPRINT_NAME}"


def bone_names(skeleton: unreal.Skeleton) -> list[str]:
    pose = unreal.AnimPoseExtensions.get_reference_pose(skeleton)
    return [str(name) for name in unreal.AnimPoseExtensions.get_bone_names(pose)]


def assert_rag_bones_appended(skeleton: unreal.Skeleton) -> None:
    names = bone_names(skeleton)
    missing = [bone for bone in RAG_BONES if bone not in names]
    assert not missing, f"RAG_ANIM_FAIL: {skeleton.get_path_name()} lacks {missing}"

    first_rag_index = min(names.index(bone) for bone in RAG_BONES)
    vanilla_after_rag = [bone for bone in names[first_rag_index:] if bone not in RAG_BONES]
    assert not vanilla_after_rag, f"RAG_ANIM_FAIL: rag bones were not appended; {vanilla_after_rag} follow them"
    unreal.log(f"[rag-anim] {skeleton.get_path_name()} bones={names}")


sk = unreal.EditorAssetLibrary.load_asset(SK_PATH)
assert sk, "RAG_ANIM_FAIL: SK_MolotovBottle missing"
skeleton = sk.get_editor_property("skeleton")
assert skeleton.get_path_name().startswith(VANILLA_SKELETON_PATH), (
    f"RAG_ANIM_FAIL: SK_MolotovBottle uses {skeleton.get_path_name()}, expected {VANILLA_SKELETON_PATH}"
)
assert_rag_bones_appended(skeleton)

# The pipeline deletes the override from disk before boot: an in-session delete crashes the commandlet.
assert not unreal.EditorAssetLibrary.does_asset_exist(OVERRIDE_SKELETON_PATH), (
    f"RAG_ANIM_FAIL: stale {OVERRIDE_SKELETON_PATH}; run through pipeline.ps1, which pre-deletes it"
)
override = unreal.EditorAssetLibrary.duplicate_loaded_asset(skeleton, OVERRIDE_SKELETON_PATH)
assert override, f"RAG_ANIM_FAIL: could not duplicate {VANILLA_SKELETON_PATH}"
assert_rag_bones_appended(override)
override_saved = unreal.EditorAssetLibrary.save_asset(OVERRIDE_SKELETON_PATH, only_if_is_dirty=False)

anim_blueprint = unreal.EditorAssetLibrary.load_asset(ANIM_BLUEPRINT_PATH)

if anim_blueprint is None:
    factory = unreal.AnimBlueprintFactory()
    factory.set_editor_property("parent_class", unreal.AnimInstance)
    factory.set_editor_property("preview_skeletal_mesh", sk)
    factory.set_editor_property("target_skeleton", skeleton)
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    anim_blueprint = asset_tools.create_asset(ANIM_BLUEPRINT_NAME, PLUGIN, unreal.AnimBlueprint, factory)
    assert anim_blueprint, "RAG_ANIM_FAIL: could not create ABP_MolotovRag"
    unreal.EditorAssetLibrary.save_asset(ANIM_BLUEPRINT_PATH, only_if_is_dirty=False)
    unreal.log("[rag-anim] created ABP_MolotovRag; paste its AnimGraph in Zone Kit")

anim_class = anim_blueprint.generated_class()
sk.set_editor_property("post_process_anim_blueprint", anim_class)
assert sk.get_editor_property("post_process_anim_blueprint") == anim_class, (
    "RAG_ANIM_FAIL: post-process Animation Blueprint readback mismatch"
)
mesh_saved = unreal.EditorAssetLibrary.save_asset(SK_PATH, only_if_is_dirty=False)
unreal.log(f"RAG_ANIM_DONE override_saved={override_saved} mesh_saved={mesh_saved}")
