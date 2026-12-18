"""Write the disposable palette selector subsystem's Event Graph to a T3D file."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "zonekit"))

from t3d import BOOL, DOUBLE, FLOAT, NAME, Graph, GraphBuilder, object_type

COLLECTION = object_type("/Script/Engine.MaterialParameterCollection")
SUBSYSTEM = "/Script/Stalker2.ModWorldSubsystem"
GAMEPLAY = "/Script/Engine.GameplayStatics"
MATERIALS = "/Script/Engine.KismetMaterialLibrary"


def build_graph() -> Graph:
    builder = GraphBuilder({"PaletteCollection": COLLECTION}.__getitem__)
    graph = builder.graph
    tick = graph.event(SUBSYSTEM, "OnTick", {"DeltaTime": FLOAT}, (0, 0))
    clock = graph.call(
        GAMEPLAY, "GetTimeSeconds", (0, 270), is_pure=True, outputs={"ReturnValue": DOUBLE}
    )
    angle = builder.math("Multiply_DoubleDouble", (270, 270), clock["ReturnValue"], "0.25")
    phase = builder.math("Sin", (520, 270), angle)
    original = builder.math("Less_DoubleDouble", (800, 270), phase, "-0.5", result_type=BOOL)
    magenta = builder.math("Less_DoubleDouble", (800, 420), phase, "0.5", result_type=BOOL)
    baseline = builder.branch((1060, 0), original)
    color = builder.branch((1300, 240), magenta)
    graph.link(tick["then"], baseline["execute"])
    builder.then(baseline, color, "else")
    collection = builder.get("PaletteCollection", (1300, -180))

    for row, previous, pin in ((0, baseline, "then"), (1, color, "then"), (2, color, "else")):
        write = graph.call(
            MATERIALS, "SetScalarParameterValue", (1590, row * 210), is_pure=False,
            inputs={"Collection": COLLECTION, "ParameterName": NAME, "ParameterValue": FLOAT},
            defaults={"ParameterName": "PaletteRow", "ParameterValue": str(row)},
        )
        graph.link(collection, write["Collection"])
        builder.then(previous, write, pin)

    return graph


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python sky-palette-selector-graph.py <output.t3d>")

    Path(sys.argv[1]).write_text(build_graph().render(), encoding="utf-8")
