# Node builders for the rag's flame flipbook (editor_rag_glow.py burns it into the cloth). Stock
# expressions only: the Zone Kit's material validation warns that Custom HLSL nodes don't work on
# non-Windows platforms.
import unreal

from flame_atlas_layout import CELLS as FLIPBOOK_CELLS
from flame_atlas_layout import FRAMES as FLIPBOOK_FRAMES
from flame_atlas_layout import PLAYBACK_FPS as FRAMES_PER_SECOND
from flame_atlas_layout import TEXTURE_NAME

# Cropped, looped and normalized from the Niagara bake by build_flame_atlas.py.
FLAME_TEXTURE = f"/MolotovBottle/{TEXTURE_NAME}.{TEXTURE_NAME}"
# The rag material's ember noise, reused to bend the tongues.
NOISE_TEXTURE = "/MolotovBottle/T_FlameNoise.T_FlameNoise"
# Turbulence: two octaves of noise rising up the rag (atlas -V is up the plume) at different scales and
# speeds. Their sum pushes each height of the plume sideways (and slightly along) by a different, ever
# changing amount, so the tongues lick and bend instead of repeating the baked shapes. Scales are noise
# repeats per cell (across, along); offsets are in cell widths.
TURBULENCE_OCTAVES = (
    # (scale across, scale along, rise speed per second, sideways drift per second, weight)
    (0.9, 0.6, 0.45, 0.03, 1.0),
    (2.1, 1.4, 0.95, -0.07, 0.5),
)
TURBULENCE_STRENGTH = (0.16, 0.05)


class NodeBuilder:
    """Places expressions in a column-by-column grid and wires them, tagging each for later cleanup."""

    def __init__(self, material: unreal.Material, tag: str, x: int, y: int, fail_prefix: str):
        self.material = material
        self.tag = tag
        self.x = x
        self.y = y
        self.fail_prefix = fail_prefix
        self.row = 0

    def node(self, expression_class: type, column: int, **properties) -> unreal.Object:
        expression = unreal.MaterialEditingLibrary.create_material_expression(
            self.material, expression_class, self.x + column * 220, self.y + self.row * 110
        )
        self.row += 1
        expression.set_editor_property("desc", self.tag)

        for name, value in properties.items():
            expression.set_editor_property(name, value)

        return expression

    def connect(self, source: unreal.Object, target: unreal.Object, input_name: str = "",
                output_name: str = "") -> None:
        connected = unreal.MaterialEditingLibrary.connect_material_expressions(
            source, output_name, target, input_name
        )
        assert connected, f"{self.fail_prefix}: could not wire {source.get_name()} into {target.get_name()}.{input_name}"

    def binary(self, expression_class: type, column: int, a: unreal.Object, b: unreal.Object | None = None,
               **properties) -> unreal.Object:
        expression = self.node(expression_class, column, **properties)
        self.connect(a, expression, "A")

        if b is not None:
            self.connect(b, expression, "B")

        return expression

    def unary(self, expression_class: type, column: int, source: unreal.Object, output_name: str = "",
              **properties) -> unreal.Object:
        expression = self.node(expression_class, column, **properties)
        self.connect(source, expression, output_name=output_name)
        return expression

    def constant(self, column: int, value: float) -> unreal.Object:
        return self.node(unreal.MaterialExpressionConstant, column, r=value)

    def channel(self, column: int, source: unreal.Object, channel: str, output_name: str = "") -> unreal.Object:
        # ComponentMask defaults to R on, so every channel is set explicitly.
        selected = {name: name == channel for name in ("r", "g", "b", "a")}
        return self.unary(unreal.MaterialExpressionComponentMask, column, source, output_name, **selected)


def turbulence(builder: NodeBuilder, cell_uv: unreal.Object, seed: float) -> unreal.Object:
    """A (U, V) offset of rising noise; seed picks a different patch of noise per layer."""
    noise_texture = unreal.load_asset(NOISE_TEXTURE)
    assert noise_texture, f"{builder.fail_prefix}: {NOISE_TEXTURE} missing"
    total = None
    total_weight = 0.0

    for scale_across, scale_along, rise, drift, weight in TURBULENCE_OCTAVES:
        scale = builder.node(unreal.MaterialExpressionConstant2Vector, 1, r=scale_across, g=scale_along)
        scaled = builder.binary(
            unreal.MaterialExpressionAdd, 3,
            builder.binary(unreal.MaterialExpressionMultiply, 2, cell_uv, scale),
            const_b=seed,
        )
        panner = builder.node(unreal.MaterialExpressionPanner, 4, speed_x=drift, speed_y=-rise)
        builder.connect(scaled, panner, "Coordinate")
        sample = builder.node(unreal.MaterialExpressionTextureSample, 5, texture=noise_texture)
        builder.connect(panner, sample, "UVs")
        octave = builder.binary(
            unreal.MaterialExpressionMultiply, 6, builder.channel(6, sample, "r"), const_b=weight
        )
        total = octave if total is None else builder.binary(unreal.MaterialExpressionAdd, 7, total, octave)
        total_weight += weight

    centered = builder.binary(
        unreal.MaterialExpressionSubtract, 8,
        builder.binary(unreal.MaterialExpressionDivide, 8, total, const_b=total_weight),
        const_b=0.5,
    )
    strength = builder.node(
        unreal.MaterialExpressionConstant2Vector, 8, r=TURBULENCE_STRENGTH[0], g=TURBULENCE_STRENGTH[1]
    )
    return builder.binary(unreal.MaterialExpressionMultiply, 9, centered, strength)


def flame_sample(builder: NodeBuilder, *, swap_axes: bool, frame_offset: float = 0.0,
                 lateral: unreal.Object | None = None, turbulence_seed: float | None = None,
                 cell_margin: tuple[tuple[float, float], tuple[float, float]] | None = None) -> unreal.Object:
    """Samples one baked plume over the rag UVs; its U runs down the tail.

    frame_offset desynchronizes layered copies; lateral (a scalar expression, in cell widths) moves the
    plume across the cell (atlas U); turbulence_seed, when given, bends it with rising noise. cell_margin,
    ((before x, before y), (after x, after y)) in (possibly swapped) UV units, widens the cell past 0..1.
    """
    coordinates = builder.node(unreal.MaterialExpressionTextureCoordinate, 0)

    if swap_axes:
        tiled = builder.binary(
            unreal.MaterialExpressionAppendVector, 1,
            builder.channel(0, coordinates, "g"), builder.channel(0, coordinates, "r"),
        )
    else:
        tiled = coordinates

    if cell_margin is not None:
        # Stretch one cell over UVs from -margin to 1 + margin_end, so the plume spans cloth and fringe.
        margin, margin_end = cell_margin
        start = builder.node(unreal.MaterialExpressionConstant2Vector, 1, r=margin[0], g=margin[1])
        span = builder.node(
            unreal.MaterialExpressionConstant2Vector, 1,
            r=1 + margin[0] + margin_end[0], g=1 + margin[1] + margin_end[1],
        )
        tiled = builder.binary(
            unreal.MaterialExpressionDivide, 2, builder.binary(unreal.MaterialExpressionAdd, 1, tiled, start), span
        )

    if turbulence_seed is not None:
        tiled = builder.binary(unreal.MaterialExpressionAdd, 9, tiled, turbulence(builder, tiled, turbulence_seed))

    if lateral is not None:
        offset = builder.binary(unreal.MaterialExpressionAppendVector, 6, lateral, builder.constant(5, 0.0))
        tiled = builder.binary(unreal.MaterialExpressionAdd, 7, tiled, offset)

    clock = builder.binary(
        unreal.MaterialExpressionMultiply, 3, builder.node(unreal.MaterialExpressionTime, 2),
        const_b=FRAMES_PER_SECOND,
    )

    if frame_offset:
        clock = builder.binary(unreal.MaterialExpressionAdd, 3, clock, const_b=frame_offset)

    looped = builder.binary(
        unreal.MaterialExpressionFmod, 4, clock, builder.constant(3, FLIPBOOK_FRAMES),
    )
    frame = builder.unary(unreal.MaterialExpressionFloor, 6, looped)
    cell_column = builder.binary(
        unreal.MaterialExpressionFmod, 7, frame, builder.constant(6, FLIPBOOK_CELLS)
    )
    cell_row = builder.unary(
        unreal.MaterialExpressionFloor, 8,
        builder.binary(unreal.MaterialExpressionDivide, 7, frame, const_b=FLIPBOOK_CELLS),
    )
    cell_origin = builder.binary(unreal.MaterialExpressionAppendVector, 9, cell_column, cell_row)
    in_cell = builder.unary(unreal.MaterialExpressionFrac, 2, tiled)
    flipbook_uv = builder.binary(
        unreal.MaterialExpressionDivide, 11,
        builder.binary(unreal.MaterialExpressionAdd, 10, in_cell, cell_origin),
        const_b=FLIPBOOK_CELLS,
    )

    texture = unreal.load_asset(FLAME_TEXTURE)
    assert texture, f"{builder.fail_prefix}: {FLAME_TEXTURE} missing"
    sample = builder.node(unreal.MaterialExpressionTextureSample, 12, texture=texture)
    builder.connect(flipbook_uv, sample, "UVs")
    return sample
