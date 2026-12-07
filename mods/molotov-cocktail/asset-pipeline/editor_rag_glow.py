# Make the burning rag's cloth burn. M_MolotovRag's ember emissive is
# (flame noise * flame noise + EMBER_FLOOR) * EmberColor * BurnGlow; the hand-built
# asset shipped a dim blue (0.12, 0.28, 1.0) * 0.8, so wherever the fire sprites
# didn't cover the cloth (the camera side) the rag read as dark fabric. Flipbook
# flame tongues are added on top so the cloth itself is on fire.
# Run via editor_headless_all.py.
import os
import tempfile

import unreal

from material_flipbook import NodeBuilder, flame_sample
from material_singe import BURN_START_PARAMETER, BURN_START_UNSET, build_singe

MATERIAL_PATH = "/MolotovBottle/M_MolotovRag.M_MolotovRag"
FRINGE_MATERIAL_PATH = "/MolotovBottle/M_MolotovRagFringe"
CLOTH_TEXTURE_NODE = "MaterialExpressionTextureSample_0"  # the hand-built base colour sample
CLOTH_TEXTURE = "T_RagCloth"
SINGE_NODE_TAG = "MolotovRagSinge"
EMBER_COLOR_NODE = "MaterialExpressionConstant3Vector_2"
BURN_GLOW_NODE = "MaterialExpressionScalarParameter_2"
EMBER_FLOOR_NODE = "MaterialExpressionAdd_2"
EMBER_GLOW_NODE = "MaterialExpressionMultiply_9"  # the ember emissive the hand-built asset wires to the root
EMBER_COLOR = unreal.LinearColor(1.0, 0.32, 0.06, 0.0)
# Low enough that the flame tongues read against the cloth rather than drowning in an orange sheet.
BURN_GLOW = 2.0
# The even base glow under the noise; the static noise layers add hot patches on top.
# Keep the cloth mostly charred; the moving noise layers provide the ember-hot patches.
EMBER_FLOOR = 0.08
# The two noise layers shipped scrolling (-0.22, 0.04) and (-0.5, -0.07) UV/s: both the same way, so the
# glow swept down the rag as one band. Rising at different speeds and lateral drifts makes their product
# churn into flickering hot spots that climb the cloth. The panners only feed the emissive noise samples
# (the droop sway has its own Time/Sine chain).
PANNER_SPEEDS = {
    "MaterialExpressionPanner_0": (0.45, 0.08),
    "MaterialExpressionPanner_1": (0.2, -0.15),
}

# The asset's EmissiveColor root input also carries UseConstant=True, so the
# compiler emitted a black constant and ignored the wired glow entirely. Python
# doesn't expose that flag; the engine's "set" command imports struct text over
# the existing value, clearing just the flag and keeping the wire. It touches
# every loaded material's editor data, but only this material is saved here.
# OpacityMask shipped with the same flag, so it gets the same treatment.
CLEAR_CONSTANT_ROOTS = (
    "set MaterialEditorOnlyData EmissiveColor (UseConstant=False)",
    "set MaterialEditorOnlyData OpacityMask (UseConstant=False)",
)

# The flames are exposure-compensated (EyeAdaptationInverse, as the game's own fire is through its
# NiagaraEyeAdaptationProvider): a fixed emissive that glowed at dusk washed out once daylight auto-exposure
# darkened the frame. FLAME_GLOW is therefore display-relative, ~1 reading as white before tonemapping, so the
# 0-1 atlas burns the same orange day or night.
FLAME_GLOW = 3.0
FLAME_EXPOSURE_COMPENSATION = 1.0
# Where the flame covers the cloth the embers dim by up to this much, so the tongues read against it.
EMBER_CUT = 0.75
FLAME_NODE_TAG = "MolotovRagFlames"
FLAME_SUM_TAG = "MolotovRagFlames/sum"
FLAME_STRENGTH_TAG = "MolotovRagFlames/strength"
FLAME_MASK_TAG = "MolotovRagFlames/mask"
# The flame fringe (vertex color B = 1) shows only where the flipbook burns: its flame alpha, boosted so
# the tongue edges don't erode, is dithered into the opacity mask (masked, not translucent, so the held
# rag never sorts wrong against the hands); the cloth keeps a solid mask.
DITHER_FUNCTION = "/Engine/Functions/Engine_MaterialFunctions02/Utility/DitherTemporalAA.DitherTemporalAA"
FRINGE_ALPHA_BOOST = 1.5
# Two copies of the flipbook take turns: over each CROSSFADE_SECONDS cycle one fades in, drifts
# DRIFT_WIDTH of a cell across the rag and fades out while the other fades in drifting the opposite way.
# The weights are sin^2/cos^2 of the same cycle, so they always sum to 1: tongues spawn, merge and subside
# without the overall glow pulsing or the whole rag appearing to swing. Each layer is (frame offset,
# base shift in cell widths, drift direction, turbulence seed). The second layer's shift is deliberately
# not half a cell, and each layer bends through its own patch of noise, so the two never line up into a
# mirrored, regular pattern.
CROSSFADE_SECONDS = 2.4
DRIFT_WIDTH = 0.4
FLAME_LAYERS = (
    (0.0, 0.0, 1.0, 0.0),
    (23.0, 0.37, -1.0, 0.53),
)


def material_expression(material: unreal.Material, name: str, expected_class: type) -> unreal.Object:
    expression = unreal.find_object(None, f"{material.get_path_name()}:{name}")
    assert isinstance(expression, expected_class), f"RAG_GLOW_FAIL: {name} is {expression}"
    return expression


def tagged(expression: unreal.Object, tag: str) -> bool:
    return expression is not None and str(expression.get_editor_property("desc")) == tag


def crossfade_layer(builder: NodeBuilder, cycle: unreal.Object, phase: float, shift: float,
                    direction: float) -> tuple[unreal.Object, unreal.Object]:
    """Returns (lateral offset, weight) for one layer; the weight is zero where its drift wraps around."""
    position = builder.unary(
        unreal.MaterialExpressionFrac, 2, builder.binary(unreal.MaterialExpressionAdd, 1, cycle, const_b=phase)
    )
    centered = builder.binary(unreal.MaterialExpressionSubtract, 3, position, const_b=0.5)
    lateral = builder.binary(
        unreal.MaterialExpressionAdd, 4,
        builder.binary(unreal.MaterialExpressionMultiply, 3, centered, const_b=direction * DRIFT_WIDTH),
        const_b=shift,
    )
    # 0.5 - 0.5 cos(2 pi p) = sin^2(pi p): zero at the wrap, full at mid-drift.
    cosine = builder.unary(unreal.MaterialExpressionCosine, 3, position, period=1.0)
    weight = builder.binary(
        unreal.MaterialExpressionAdd, 5,
        builder.binary(unreal.MaterialExpressionMultiply, 4, cosine, const_b=-0.5),
        const_b=0.5,
    )
    return lateral, weight


def build_rag_flames(material: unreal.Material, ember_glow: unreal.Object, *,
                     fringe_only: bool = False, smolder: unreal.Object | None = None) -> unreal.Object:
    builder = NodeBuilder(material, FLAME_NODE_TAG, -4200, 1200, "RAG_GLOW_FAIL")
    cycle = builder.binary(
        unreal.MaterialExpressionMultiply, 1, builder.node(unreal.MaterialExpressionTime, 0),
        const_b=1.0 / CROSSFADE_SECONDS,
    )
    rgb = None
    alpha = None

    for index, (frame_offset, shift, direction, seed) in enumerate(FLAME_LAYERS):
        lateral, weight = crossfade_layer(builder, cycle, index / len(FLAME_LAYERS), shift, direction)
        sample = flame_sample(
            builder, swap_axes=True, frame_offset=frame_offset, lateral=lateral, turbulence_seed=seed,
        )
        layer_rgb = builder.binary(
            unreal.MaterialExpressionMultiply, 14,
            builder.unary(unreal.MaterialExpressionComponentMask, 13, sample, r=True, g=True, b=True, a=False),
            weight,
        )
        # A texture sample's default output is RGB only; alpha has to come off its RGBA output.
        layer_alpha = builder.binary(
            unreal.MaterialExpressionMultiply, 14, builder.channel(13, sample, "a", output_name="RGBA"), weight
        )
        rgb = layer_rgb if rgb is None else builder.binary(unreal.MaterialExpressionAdd, 15, rgb, layer_rgb)
        alpha = layer_alpha if alpha is None else builder.binary(unreal.MaterialExpressionAdd, 15, alpha, layer_alpha)

    if fringe_only:
        vertex_color = builder.node(unreal.MaterialExpressionVertexColor, 14)
        fringe = builder.channel(15, vertex_color, "b")
        edge_fade = builder.unary(unreal.MaterialExpressionSaturate, 15, vertex_color, output_name="A")
        rgb = builder.binary(unreal.MaterialExpressionMultiply, 15, rgb, edge_fade)

    strength = builder.binary(
        unreal.MaterialExpressionMultiply, 15, rgb, desc=FLAME_STRENGTH_TAG
    )
    compensated = exposure_compensate(builder, strength)

    if smolder is not None:
        compensated = builder.binary(
            unreal.MaterialExpressionAdd, 17, compensated, exposure_compensate(builder, smolder)
        )

    if fringe_only:
        embers = builder.constant(17, 0.0)
        wire_fringe_mask(builder, alpha, fringe, edge_fade)
    else:
        coverage = builder.binary(unreal.MaterialExpressionMultiply, 15, alpha, const_b=EMBER_CUT)
        ember_cut = builder.unary(unreal.MaterialExpressionOneMinus, 16, coverage)
        embers = builder.binary(unreal.MaterialExpressionMultiply, 17, ember_glow, ember_cut)

    flame_sum = builder.binary(unreal.MaterialExpressionAdd, 19, embers, compensated, desc=FLAME_SUM_TAG)
    assert unreal.MaterialEditingLibrary.connect_material_property(
        flame_sum, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR
    ), "RAG_GLOW_FAIL: could not wire the flames into emissive"
    return strength


def exposure_compensate(builder: NodeBuilder, light: unreal.Object) -> unreal.Object:
    compensated = builder.node(unreal.MaterialExpressionEyeAdaptationInverse, 16)
    input_names = [
        str(name) for name in unreal.MaterialEditingLibrary.get_material_expression_input_names(compensated)
    ]
    light_input = next((name for name in input_names if "Light" in name), None)
    alpha_input = next((name for name in input_names if "Alpha" in name), None)
    assert light_input and alpha_input, f"RAG_GLOW_FAIL: EyeAdaptationInverse inputs are {input_names}"
    builder.connect(light, compensated, light_input)
    builder.connect(builder.constant(15, FLAME_EXPOSURE_COMPENSATION), compensated, alpha_input)
    return compensated


def wire_fringe_mask(builder: NodeBuilder, alpha: unreal.Object, fringe: unreal.Object,
                     edge_fade: unreal.Object) -> None:
    library = unreal.MaterialEditingLibrary
    flame_alpha = builder.unary(
        unreal.MaterialExpressionSaturate, 16,
        builder.binary(
            unreal.MaterialExpressionMultiply, 15,
            builder.binary(unreal.MaterialExpressionMultiply, 15, alpha, edge_fade),
            const_b=FRINGE_ALPHA_BOOST,
        ),
    )
    dither = builder.node(unreal.MaterialExpressionMaterialFunctionCall, 17)
    dither_function = unreal.load_asset(DITHER_FUNCTION)
    assert dither_function, f"RAG_GLOW_FAIL: {DITHER_FUNCTION} missing"
    dither.set_editor_property("material_function", dither_function)
    dither_inputs = [str(name) for name in library.get_material_expression_input_names(dither)]
    threshold_input = next((name for name in dither_inputs if "Alpha" in name), None)
    assert threshold_input, f"RAG_GLOW_FAIL: dither inputs are {dither_inputs}"
    builder.connect(flame_alpha, dither, threshold_input)
    mask = builder.node(unreal.MaterialExpressionLinearInterpolate, 18, const_a=1.0, desc=FLAME_MASK_TAG)
    builder.connect(dither, mask, "B")
    builder.connect(fringe, mask, "Alpha")
    assert library.connect_material_property(mask, "", unreal.MaterialProperty.MP_OPACITY_MASK), (
        "RAG_GLOW_FAIL: could not wire the fringe mask"
    )


def flame_chain(material: unreal.Material, roots: list, keep: list) -> list:
    """Every expression feeding the roots except the hand-built nodes in keep and what feeds them."""
    library = unreal.MaterialEditingLibrary
    chain, pending, seen = [], list(roots), {node.get_path_name() for node in keep}

    while pending:
        node = pending.pop()

        if node is None or node.get_path_name() in seen:
            continue

        seen.add(node.get_path_name())
        chain.append(node)
        pending.extend(library.get_inputs_for_material_expression(material, node))

    return chain


def ensure_rag_flames(material: unreal.Material, ember_glow: unreal.Object, *,
                      fringe_only: bool = False) -> unreal.Object:
    """Rebuilds the flame chain on every run, replacing the one a previous run added."""
    library = unreal.MaterialEditingLibrary
    emissive_root = library.get_material_property_input_node(material, unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mask_root = library.get_material_property_input_node(material, unreal.MaterialProperty.MP_OPACITY_MASK)
    base_root = library.get_material_property_input_node(material, unreal.MaterialProperty.MP_BASE_COLOR)
    cloth = material_expression(material, CLOTH_TEXTURE_NODE, unreal.MaterialExpressionTextureSample)
    assert cloth.get_editor_property("texture").get_name() == CLOTH_TEXTURE, "RAG_GLOW_FAIL: cloth texture node moved"

    if tagged(emissive_root, FLAME_SUM_TAG):
        # The mask and singe share nodes with the flames, so every chain is collected before any is deleted.
        roots = [emissive_root] + [
            root for root, tag in ((mask_root, FLAME_MASK_TAG), (base_root, SINGE_NODE_TAG)) if tagged(root, tag)
        ]
        stale_chain = flame_chain(material, roots, [ember_glow, cloth])

        for node in stale_chain:
            library.delete_material_expression(material, node)

        unreal.log(f"RAG_GLOW replaced {len(stale_chain)} flame nodes")
    else:
        assert emissive_root == ember_glow, f"RAG_GLOW_FAIL: emissive root is {emissive_root}, expected the ember glow"

    smolder = None

    if not fringe_only:
        singed, smolder = build_singe(NodeBuilder(material, SINGE_NODE_TAG, -4200, -1800, "RAG_GLOW_FAIL"), cloth)
        assert library.connect_material_property(singed, "", unreal.MaterialProperty.MP_BASE_COLOR), (
            "RAG_GLOW_FAIL: could not wire the singed cloth into base colour"
        )

    strength = build_rag_flames(material, ember_glow, fringe_only=fringe_only, smolder=smolder)
    strength.set_editor_property("const_b", FLAME_GLOW)
    return strength


def root_input_lines(material: unreal.Material, inputs: tuple[str, ...]) -> dict[str, str]:
    export_path = os.path.join(tempfile.gettempdir(), "molotov_rag_glow_check.t3d")
    task = unreal.AssetExportTask()
    task.object = material
    task.filename = export_path
    task.automated = True
    task.prompt = False
    task.replace_identical = True
    assert unreal.Exporter.run_asset_export_task(task), "RAG_GLOW_FAIL: material export failed"

    with open(export_path, encoding="utf-8-sig") as export_file:
        lines = [line.strip() for line in export_file if line.strip().startswith(tuple(f"{name}=" for name in inputs))]

    os.remove(export_path)
    assert len(lines) == len(inputs), f"RAG_GLOW_FAIL: expected root inputs {inputs}, found {lines}"
    return {line.split("=", 1)[0]: line for line in lines}


material = unreal.EditorAssetLibrary.load_asset(MATERIAL_PATH)
assert material, f"RAG_GLOW_FAIL: {MATERIAL_PATH} missing"
ember_color = material_expression(material, EMBER_COLOR_NODE, unreal.MaterialExpressionConstant3Vector)
burn_glow = material_expression(material, BURN_GLOW_NODE, unreal.MaterialExpressionScalarParameter)
assert str(burn_glow.get_editor_property("parameter_name")) == "BurnGlow", "RAG_GLOW_FAIL: BurnGlow node moved"

material.modify()
ember_color.set_editor_property("constant", EMBER_COLOR)
burn_glow.set_editor_property("default_value", BURN_GLOW)
ember_floor = material_expression(material, EMBER_FLOOR_NODE, unreal.MaterialExpressionAdd)
ember_floor.set_editor_property("const_b", EMBER_FLOOR)

for panner_name, (speed_x, speed_y) in PANNER_SPEEDS.items():
    panner = material_expression(material, panner_name, unreal.MaterialExpressionPanner)
    panner.set_editor_property("speed_x", speed_x)
    panner.set_editor_property("speed_y", speed_y)
    written_speed = (panner.get_editor_property("speed_x"), panner.get_editor_property("speed_y"))
    assert abs(written_speed[0] - speed_x) < 1.0e-4 and abs(written_speed[1] - speed_y) < 1.0e-4, (
        f"RAG_GLOW_FAIL: {panner_name} speed is {written_speed}"
    )

ember_glow = material_expression(material, EMBER_GLOW_NODE, unreal.MaterialExpressionMultiply)
material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
flame_strength = ensure_rag_flames(material, ember_glow)

for command in CLEAR_CONSTANT_ROOTS:
    unreal.SystemLibrary.execute_console_command(None, command)

unreal.MaterialEditingLibrary.recompile_material(material)

root_lines = root_input_lines(material, ("BaseColor", "EmissiveColor"))
assert "MaterialExpressionLinearInterpolate" in root_lines["BaseColor"], (
    f"RAG_GLOW_FAIL: base colour is not the singed cloth: {root_lines['BaseColor']}"
)
emissive_root = root_lines["EmissiveColor"]
assert "UseConstant" not in emissive_root and "MaterialExpressionAdd" in emissive_root, (
    f"RAG_GLOW_FAIL: emissive root is not the flame sum: {emissive_root}"
)
assert material.get_editor_property("blend_mode") == unreal.BlendMode.BLEND_OPAQUE, "RAG_GLOW_FAIL: cloth not opaque"
written_color = ember_color.get_editor_property("constant")
assert abs(written_color.r - EMBER_COLOR.r) < 1.0e-4 and abs(written_color.b - EMBER_COLOR.b) < 1.0e-4, (
    f"RAG_GLOW_FAIL: ember colour is {written_color}"
)
assert unreal.MaterialEditingLibrary.get_material_default_scalar_parameter_value(material, "BurnGlow") == BURN_GLOW, (
    "RAG_GLOW_FAIL: BurnGlow default not applied"
)
burn_start = unreal.MaterialEditingLibrary.get_material_default_scalar_parameter_value(material, BURN_START_PARAMETER)
assert burn_start == BURN_START_UNSET, f"RAG_GLOW_FAIL: {BURN_START_PARAMETER} default is {burn_start}"
saved = unreal.EditorAssetLibrary.save_loaded_asset(material, only_if_is_dirty=False)
assert saved, "RAG_GLOW_FAIL: cloth material not saved"

fringe_material = unreal.load_asset(FRINGE_MATERIAL_PATH)

if fringe_material is None:
    fringe_material = unreal.EditorAssetLibrary.duplicate_asset(MATERIAL_PATH, FRINGE_MATERIAL_PATH)

assert fringe_material, "RAG_GLOW_FAIL: fringe material could not be created"
fringe_material.modify()
fringe_material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
fringe_material.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
# The graph disables cloth WPO on slot 2; the new fringe slot must also follow only the rag's bones.
fringe_droop = material_expression(fringe_material, "MaterialExpressionScalarParameter_0",
                                 unreal.MaterialExpressionScalarParameter)
assert str(fringe_droop.get_editor_property("parameter_name")) == "DroopStrength", "RAG_GLOW_FAIL: droop node moved"
fringe_droop.set_editor_property("default_value", 0.0)
fringe_embers = material_expression(fringe_material, EMBER_GLOW_NODE, unreal.MaterialExpressionMultiply)
ensure_rag_flames(fringe_material, fringe_embers, fringe_only=True)

for command in CLEAR_CONSTANT_ROOTS:
    unreal.SystemLibrary.execute_console_command(None, command)

unreal.MaterialEditingLibrary.recompile_material(fringe_material)
fringe_roots = root_input_lines(fringe_material, ("EmissiveColor", "OpacityMask"))
assert "UseConstant" not in fringe_roots["EmissiveColor"] and "MaterialExpressionAdd" in fringe_roots["EmissiveColor"], (
    f"RAG_GLOW_FAIL: fringe emissive root invalid: {fringe_roots}"
)
assert "UseConstant" not in fringe_roots["OpacityMask"] and "MaterialExpressionLinearInterpolate" in fringe_roots["OpacityMask"], (
    f"RAG_GLOW_FAIL: fringe opacity root invalid: {fringe_roots}"
)
assert unreal.MaterialEditingLibrary.get_material_default_scalar_parameter_value(fringe_material, "DroopStrength") == 0.0, (
    "RAG_GLOW_FAIL: fringe WPO still enabled"
)
assert unreal.EditorAssetLibrary.save_loaded_asset(fringe_material, only_if_is_dirty=False), (
    "RAG_GLOW_FAIL: fringe material not saved"
)
unreal.log(f"RAG_FRINGE_DONE saved=True material={FRINGE_MATERIAL_PATH} unlit=True droop=0")
unreal.log(
    f"RAG_GLOW_DONE saved={saved} color={written_color} glow={BURN_GLOW} floor={ember_floor.get_editor_property('const_b')} "
    f"pan={[(name, material_expression(material, name, unreal.MaterialExpressionPanner).get_editor_property('speed_x'), material_expression(material, name, unreal.MaterialExpressionPanner).get_editor_property('speed_y')) for name in PANNER_SPEEDS]} "
    f"flames={flame_strength.get_editor_property('const_b')} emissive={emissive_root}"
)
