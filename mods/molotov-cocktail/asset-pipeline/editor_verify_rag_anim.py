"""Gate the cook on ABP_MolotovRag holding the pasted, linked, compiling RigidBody AnimGraph.

SK_MolotovBottle runs ABP_MolotovRag as its post-process Animation Blueprint, and an empty or
unlinked AnimGraph outputs the reference pose, freezing every bottle animation. Python cannot walk
anim graph nodes, so the Blueprint is exported to T3D and the text is checked instead.

Run by pipeline.ps1 before the cook. Sentinel RAG_ANIM_VERIFIED, or RAG_ANIM_PROBLEM lines.
"""

import os
import re

import unreal

ANIM_BLUEPRINT_PATH = "/MolotovBottle/ABP_MolotovRag"
ANIM_GRAPH_REVISION = "MolotovRag anim r1: component-space RigidBody rag"
EXPORT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "ABP_MolotovRag_saved.t3d")
LINKED_ROOT_RESULT = re.compile(r'PinName="Result".*LinkedTo=\(AnimGraphNode_ComponentToLocalSpace_')
SK_PATH = "/MolotovBottle/SK_MolotovBottle"


def blueprint_status(blueprint: unreal.Blueprint) -> str:
    # UBlueprint::Status is not always reflected; RAG_ANIM_VERIFIED still requires the linked graph text.
    try:
        return str(blueprint.get_editor_property("status"))
    except Exception:  # noqa: BLE001
        return "unavailable"


def export_text(asset: unreal.Object) -> str:
    task = unreal.AssetExportTask()
    task.object = asset
    task.filename = EXPORT_FILE
    task.automated = True
    task.prompt = False
    task.replace_identical = True
    assert unreal.Exporter.run_asset_export_task(task), f"export of {asset.get_path_name()} failed"

    with open(EXPORT_FILE, encoding="utf-8", errors="replace") as exported:
        return exported.read()


def find_problems() -> list[str]:
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    asset_registry.scan_paths_synchronous([ANIM_BLUEPRINT_PATH.rsplit("/", 1)[0]])
    anim_blueprint = unreal.EditorAssetLibrary.load_asset(ANIM_BLUEPRINT_PATH)

    if anim_blueprint is None:
        return [f"{ANIM_BLUEPRINT_PATH} missing (run the editor step)"]

    unreal.BlueprintEditorLibrary.compile_blueprint(anim_blueprint)
    status = blueprint_status(anim_blueprint)
    unreal.log(f"[rag-anim] {ANIM_BLUEPRINT_PATH} status={status}")
    problems = [f"compile status {status}"] if "ERROR" in status.upper() else []

    text = export_text(anim_blueprint)

    if ANIM_GRAPH_REVISION not in text:
        problems.append("AnimGraph is not the current paste (python build_rag_anim_graph.py, paste, compile, save)")

    if "AnimGraphNode_RigidBody" not in text:
        problems.append("AnimGraph has no RigidBody node")

    if not LINKED_ROOT_RESULT.search(text):
        problems.append("Output Pose is not linked from Component To Local")

    sk = unreal.EditorAssetLibrary.load_asset(SK_PATH)

    if sk.get_editor_property("post_process_anim_blueprint") != anim_blueprint.generated_class():
        problems.append("SK_MolotovBottle does not use ABP_MolotovRag as its post-process Animation Blueprint")

    return problems


problems = find_problems()

for problem in problems:
    unreal.log_error(f"RAG_ANIM_PROBLEM {problem}")

if not problems:
    unreal.log("RAG_ANIM_VERIFIED")
