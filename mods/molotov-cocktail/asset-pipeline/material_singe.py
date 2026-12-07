# Singe and smolder for the burning rag's cloth (editor_rag_glow.py wires them in). Stock expressions only.
# A burn mask follows where the flipbook's tongues run (along both side hems) and the free bottom hem,
# broken up by the ember noise: the cloth first browns (scorch), then chars nearly black. Where scorch meets
# char a thin rim smolders with a slow flicker, and the char behind it keeps a dimmer ember glow.
import unreal

from material_flipbook import NOISE_TEXTURE, NodeBuilder

# Rag UV: U runs down the tail (0 at the lip, 1 at the hem), V across it.
SIDE_WEIGHT = 0.75  # burn pull of the side hems, on (distance from the centre line)^2
HEM_WEIGHT = 0.55  # burn pull of the bottom hem, on U^2
# Noise repeats along and across the rag; the tail is about twice as long as it is wide.
CHAR_NOISE_SCALE = (2.4, 1.3)
CHAR_NOISE_SEED = 0.31
CHAR_NOISE_AMOUNT = 0.8
# Burn mask thresholds on the noisy pull: scorch spreads wide and soft, char sits inside it with a crisp edge.
SCORCH_THRESHOLD = 0.4
SCORCH_SHARPNESS = 2.5
SCORCH_TINT = (0.38, 0.24, 0.13)
CHAR_THRESHOLD = 0.8
CHAR_SHARPNESS = 7.0
CHAR_COLOR = (0.018, 0.014, 0.011)
# The burn creeps inward while the rag is held: BP_MolotovFire stamps the game time into BURN_START_PARAMETER
# when it lights the held bottle, and over BURN_SECONDS the pull rises by up to BURN_SPREAD, so the scorch,
# char and smoldering rim advance from the hems until the whole rag is charred. The lowest pull anywhere is
# -CHAR_NOISE_AMOUNT / 2 and full char needs CHAR_THRESHOLD + 1 / CHAR_SHARPNESS, so BURN_SPREAD must cover
# that gap (1.343) for the burn to consume every point. The default start is far in the future, so a rag that
# was never stamped keeps the edge-only singe.
BURN_START_PARAMETER = "BurnStart"
BURN_START_UNSET = 1.0e7
BURN_SECONDS = 60.0
BURN_SPREAD = 1.4
# Display-relative like the flames (exposure-compensated); 0 turns the smoldering rim off.
SMOLDER_GLOW = 0.6
# Fully charred cloth keeps smoldering at this fraction of the rim, in the same flickering patches, so the
# consumed rag still glows once the rim has passed.
CHAR_EMBER_LEVEL = 0.35
SMOLDER_COLOR = (1.0, 0.24, 0.035)
SMOLDER_FLICKER_SPEED = (0.04, -0.09)
SMOLDER_FLICKER_SCALE = (3.5, 2.0)


def ramp(builder: NodeBuilder, column: int, value: unreal.Object, threshold: float,
         sharpness: float) -> unreal.Object:
    """saturate((value - threshold) * sharpness)"""
    return builder.unary(
        unreal.MaterialExpressionSaturate, column + 1,
        builder.binary(
            unreal.MaterialExpressionMultiply, column,
            builder.binary(unreal.MaterialExpressionSubtract, column, value, const_b=threshold),
            const_b=sharpness,
        ),
    )


def noise_sample(builder: NodeBuilder, coordinates: unreal.Object, scale: tuple[float, float],
                 seed: float, speed: tuple[float, float] | None = None) -> unreal.Object:
    noise_texture = unreal.load_asset(NOISE_TEXTURE)
    assert noise_texture, f"{builder.fail_prefix}: {NOISE_TEXTURE} missing"
    scale_node = builder.node(unreal.MaterialExpressionConstant2Vector, 1, r=scale[0], g=scale[1])
    scaled = builder.binary(
        unreal.MaterialExpressionAdd, 2,
        builder.binary(unreal.MaterialExpressionMultiply, 1, coordinates, scale_node),
        const_b=seed,
    )

    if speed is not None:
        panner = builder.node(unreal.MaterialExpressionPanner, 3, speed_x=speed[0], speed_y=speed[1])
        builder.connect(scaled, panner, "Coordinate")
        scaled = panner

    sample = builder.node(unreal.MaterialExpressionTextureSample, 4, texture=noise_texture)
    builder.connect(scaled, sample, "UVs")
    return builder.channel(5, sample, "r")


def burn_pull(builder: NodeBuilder, coordinates: unreal.Object, progress: unreal.Object) -> unreal.Object:
    """How strongly each point of the cloth has burned: high at the hems, noisy everywhere."""
    down = builder.channel(1, coordinates, "r")
    across = builder.binary(
        unreal.MaterialExpressionMultiply, 3,
        builder.unary(
            unreal.MaterialExpressionAbs, 2,
            builder.binary(unreal.MaterialExpressionSubtract, 2, builder.channel(1, coordinates, "g"), const_b=0.5),
        ),
        const_b=2.0,
    )
    side = builder.binary(
        unreal.MaterialExpressionMultiply, 5,
        builder.binary(unreal.MaterialExpressionMultiply, 4, across, across),
        const_b=SIDE_WEIGHT,
    )
    hem = builder.binary(
        unreal.MaterialExpressionMultiply, 5,
        builder.binary(unreal.MaterialExpressionMultiply, 4, down, down),
        const_b=HEM_WEIGHT,
    )
    noise = builder.binary(
        unreal.MaterialExpressionMultiply, 7,
        builder.binary(
            unreal.MaterialExpressionSubtract, 6,
            noise_sample(builder, coordinates, CHAR_NOISE_SCALE, CHAR_NOISE_SEED),
            const_b=0.5,
        ),
        const_b=CHAR_NOISE_AMOUNT,
    )
    edges = builder.binary(
        unreal.MaterialExpressionAdd, 8, builder.binary(unreal.MaterialExpressionAdd, 7, side, hem), noise
    )
    return builder.binary(
        unreal.MaterialExpressionAdd, 9, edges,
        builder.binary(unreal.MaterialExpressionMultiply, 8, progress, const_b=BURN_SPREAD),
    )


def burn_progress(builder: NodeBuilder) -> unreal.Object:
    """saturate((Time - BurnStart) / BURN_SECONDS): 0 until the rag is lit, 1 once it is fully consumed."""
    start = builder.node(
        unreal.MaterialExpressionScalarParameter, 5,
        parameter_name=BURN_START_PARAMETER, default_value=BURN_START_UNSET,
    )
    held = builder.binary(
        unreal.MaterialExpressionSubtract, 6, builder.node(unreal.MaterialExpressionTime, 5), start
    )
    return builder.unary(
        unreal.MaterialExpressionSaturate, 7,
        builder.binary(unreal.MaterialExpressionDivide, 6, held, const_b=BURN_SECONDS),
    )


def build_singe(builder: NodeBuilder, cloth: unreal.Object) -> tuple[unreal.Object, unreal.Object | None]:
    """Returns (singed base colour, smolder light or None when SMOLDER_GLOW is 0)."""
    coordinates = builder.node(unreal.MaterialExpressionTextureCoordinate, 0)
    progress = burn_progress(builder)
    pull = burn_pull(builder, coordinates, progress)
    scorch = ramp(builder, 9, pull, SCORCH_THRESHOLD, SCORCH_SHARPNESS)
    char = ramp(builder, 9, pull, CHAR_THRESHOLD, CHAR_SHARPNESS)

    tint = builder.node(
        unreal.MaterialExpressionConstant3Vector, 10, constant=unreal.LinearColor(*SCORCH_TINT, 1.0)
    )
    scorched = builder.node(unreal.MaterialExpressionLinearInterpolate, 12)
    builder.connect(cloth, scorched, "A")
    builder.connect(builder.binary(unreal.MaterialExpressionMultiply, 11, cloth, tint), scorched, "B")
    builder.connect(scorch, scorched, "Alpha")

    charred = builder.node(unreal.MaterialExpressionLinearInterpolate, 13)
    builder.connect(scorched, charred, "A")
    builder.connect(
        builder.node(unreal.MaterialExpressionConstant3Vector, 12, constant=unreal.LinearColor(*CHAR_COLOR, 1.0)),
        charred, "B",
    )
    builder.connect(char, charred, "Alpha")

    if SMOLDER_GLOW <= 0.0:
        return charred, None

    # char * (1 - char) * 4 peaks at 1 halfway through the char edge and is 0 on clean or fully black cloth;
    # the charred cloth behind it adds a lower smolder that grows with the burn, so an unlit rag keeps its
    # edge-only singe.
    char_embers = builder.binary(
        unreal.MaterialExpressionMultiply, 11, char,
        builder.binary(unreal.MaterialExpressionMultiply, 10, progress, const_b=CHAR_EMBER_LEVEL),
    )
    rim = builder.binary(
        unreal.MaterialExpressionAdd, 12,
        builder.binary(
            unreal.MaterialExpressionMultiply, 12,
            builder.binary(
                unreal.MaterialExpressionMultiply, 11, char, builder.unary(unreal.MaterialExpressionOneMinus, 11, char)
            ),
            const_b=4.0,
        ),
        char_embers,
    )
    flicker = builder.binary(
        unreal.MaterialExpressionMultiply, 7,
        noise_sample(builder, coordinates, SMOLDER_FLICKER_SCALE, 0.77, SMOLDER_FLICKER_SPEED),
        const_b=2.0,
    )
    glow = builder.binary(
        unreal.MaterialExpressionMultiply, 14,
        builder.binary(unreal.MaterialExpressionMultiply, 13, rim, flicker),
        builder.node(
            unreal.MaterialExpressionConstant3Vector, 13,
            constant=unreal.LinearColor(*(channel * SMOLDER_GLOW for channel in SMOLDER_COLOR), 1.0),
        ),
    )
    return charred, glow
