# Rag flame flipbook layout shared by build_flame_atlas.py (offline) and material_flipbook.py (editor).
CELLS = 8
FRAMES = CELLS * CELLS
SOURCE_FPS = 16.0  # the Niagara Baker's 64 frames span 4 s
# Bake frames before this are the emitter spinning up from nothing.
STEADY_START = 16
LOOP_BLEND_FRAMES = 8
LOOP_SOURCE_FRAMES = FRAMES - STEADY_START - 1 - LOOP_BLEND_FRAMES
# The baked playback felt slow beside the live sprite plume.
PLAYBACK_SPEED = 2.0
PLAYBACK_FPS = FRAMES * SOURCE_FPS / LOOP_SOURCE_FRAMES * PLAYBACK_SPEED
TEXTURE_NAME = "T_MolotovRagFlames"
# Continue the cloth UVs into a narrow fringe without stretching the approved flame mapping.
FRINGE_MARGIN_V = 0.10
FRINGE_RISE_METERS = 0.025
FRINGE_TOP_FADE_METERS = 0.010
