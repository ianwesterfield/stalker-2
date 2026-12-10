"""Generate the AnimGraph paste for ABP_MolotovRag, SK_MolotovBottle's post-process Animation Blueprint.

Input Pose -> Local To Component -> RigidBody -> Component To Local; after pasting, link the last node's
Pose output to the AnimGraph's Output Pose. The RigidBody node simulates the rag chain of the cooked
physics asset in component space, so the kinematic mouth and the hanging links share one pose and the
cloth cannot stretch when the first-person hands move faster than world physics follows them.
WorldAlpha 1 feeds the hands' full world motion back in as inertia, keeping the swing of the old
world-space simulation.

Usage: python build_rag_anim_graph.py  (writes out/ABP_MolotovRag_AnimGraph.t3d)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "shared", "zonekit"))

from t3d import FLOAT, NAME, Graph, struct_type

ANIM_GRAPH_REVISION = "MolotovRag anim r1: component-space RigidBody rag"
GRAPH_FILE = os.path.join(HERE, "out", "ABP_MolotovRag_AnimGraph.t3d")
RIGID_BODY_SETTINGS = "SimSpaceSettings=(WorldAlpha=1.000000),bForceDisableCollisionBetweenConstraintBodies=True"

ANIM_GRAPH = "/Script/AnimGraph"
COMPONENT_POSE = struct_type("/Script/Engine.ComponentSpacePoseLink")
LOCAL_POSE = struct_type("/Script/Engine.PoseLink")
POSE_LINK_DEFAULT = "(LinkID=-1,SourceLinkID=-1)"


def build_rag_anim_graph() -> Graph:
    graph = Graph()
    graph.comment(ANIM_GRAPH_REVISION, (-1400, -200), (1500, 500))

    input_pose = graph.add_node(f"{ANIM_GRAPH}.AnimGraphNode_LinkedInputPose", ['Node=(Name="InPose")'], (-1300, 0))
    input_pose.add_pin("Pose", LOCAL_POSE, is_output=True)

    to_component = graph.add_node(f"{ANIM_GRAPH}.AnimGraphNode_LocalToComponentSpace", [], (-1000, 0))
    to_component.add_pin("LocalPose", LOCAL_POSE, default_value=POSE_LINK_DEFAULT)
    to_component.add_pin("ComponentPose", COMPONENT_POSE, is_output=True)

    rigid_body = graph.add_node(f"{ANIM_GRAPH}.AnimGraphNode_RigidBody", [f"Node=({RIGID_BODY_SETTINGS})"], (-700, 0))
    rigid_body.add_pin("ComponentPose", COMPONENT_POSE, default_value=POSE_LINK_DEFAULT)
    rigid_body.add_pin("Alpha", FLOAT, default_value="1.000000")
    rigid_body.add_pin("AlphaCurveName", NAME, default_value="None")
    rigid_body.add_pin("Pose", COMPONENT_POSE, is_output=True)

    to_local = graph.add_node(f"{ANIM_GRAPH}.AnimGraphNode_ComponentToLocalSpace", [], (-300, 0))
    to_local.add_pin("ComponentPose", COMPONENT_POSE, default_value=POSE_LINK_DEFAULT)
    to_local.add_pin("Pose", LOCAL_POSE, is_output=True)

    graph.link(input_pose["Pose"], to_component["LocalPose"])
    graph.link(to_component["ComponentPose"], rigid_body["ComponentPose"])
    graph.link(rigid_body["Pose"], to_local["ComponentPose"])
    return graph


def main() -> None:
    os.makedirs(os.path.dirname(GRAPH_FILE), exist_ok=True)

    with open(GRAPH_FILE, "w", encoding="utf-8", newline="\r\n") as graph_file:
        graph_file.write(build_rag_anim_graph().render())

    print(f"RAG_ANIM_GRAPH {GRAPH_FILE}")


if __name__ == "__main__":
    main()
