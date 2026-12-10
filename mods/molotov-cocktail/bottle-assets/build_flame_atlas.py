# Turn the Niagara Baker export of the rag flame (art/rag_flame_bake.exr, an 8x8 HDR atlas exported from
# the baked texture) into the rag cloth's flame flipbook. Bakes rarely frame the plume tightly and start
# with the emitter spinning up, so this crops every frame to the plume, drops the spin-up, crossfades a
# seamless loop, boosts hot cores and composites two phase-shifted tongues. Alpha carries flame coverage
# so the material can let the flame cut through the embers.
# Usage: python build_flame_atlas.py  (writes out/T_MolotovRagFlames.png; needs opencv-python + numpy)
import os

os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"

import cv2
import numpy as np

from flame_atlas_layout import (
    CELLS, FRAMES, LOOP_BLEND_FRAMES, LOOP_SOURCE_FRAMES, PLAYBACK_FPS, STEADY_START, TEXTURE_NAME,
)

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "art", "rag_flame_bake.exr")
TARGET = os.path.join(HERE, "out", f"{TEXTURE_NAME}.png")
CELL_SIZE = 256
# Pixels dimmer than this (relative to the plume's peak) don't count toward the crop box.
CROP_THRESHOLD = 0.04
CROP_PADDING = 2
# Highlights above this percentile clip to white-hot so the cores pop instead of averaging out.
NORMALIZE_PERCENTILE = 99.0
CONTRAST = 1.4
FLAME_HEIGHT = CELL_SIZE - 16
FLAME_CENTERS = (0.25, 0.75)
FLAME_PHASE_OFFSET = FRAMES // 4
FLAME_VERTICAL_OFFSETS = (0, 8)


def source_frames(atlas: np.ndarray) -> np.ndarray:
    rgb = np.clip(atlas[..., [2, 1, 0]], 0.0, None)
    cell = rgb.shape[0] // CELLS
    return rgb.reshape(CELLS, cell, CELLS, cell, 3).transpose(0, 2, 1, 3, 4).reshape(FRAMES, cell, cell, 3)


def crop_box(frames: np.ndarray) -> tuple[int, int, int, int]:
    brightness = frames.max(axis=(0, 3))
    rows, columns = np.nonzero(brightness > brightness.max() * CROP_THRESHOLD)
    size = brightness.shape[0]
    top = max(rows.min() - CROP_PADDING, 0)
    bottom = min(rows.max() + CROP_PADDING + 1, size)
    left = max(columns.min() - CROP_PADDING, 0)
    right = min(columns.max() + CROP_PADDING + 1, size)
    return top, bottom, left, right


def frame_at(frames: np.ndarray, position: float) -> np.ndarray:
    index = min(int(position), len(frames) - 2)
    blend = position - index
    return frames[index] * (1.0 - blend) + frames[index + 1] * blend


def looped(frames: np.ndarray) -> np.ndarray:
    """Resamples the steady frames into FRAMES slots; the tail crossfades into the head so the loop is seamless."""
    output = []

    for position in LOOP_BLEND_FRAMES + np.linspace(0.0, LOOP_SOURCE_FRAMES, FRAMES, endpoint=False):
        frame = frame_at(frames, position)
        overlap = position - LOOP_SOURCE_FRAMES

        if overlap > 0.0:
            # At the loop's end this reaches the start frame exactly.
            weight = overlap / LOOP_BLEND_FRAMES
            frame = frame * (1.0 - weight) + frame_at(frames, overlap) * weight

        output.append(frame)

    return np.stack(output)


def main() -> None:
    atlas = cv2.imread(SOURCE, cv2.IMREAD_UNCHANGED)
    assert atlas is not None and atlas.shape[0] == atlas.shape[1] and atlas.shape[0] % CELLS == 0, (
        f"bad bake: {SOURCE}"
    )
    steady = source_frames(atlas)[STEADY_START:]
    top, bottom, left, right = crop_box(steady)
    frames = looped(steady[:, top:bottom, left:right])

    brightness = frames.max(axis=3)
    peak = np.percentile(brightness[brightness > 0.0], NORMALIZE_PERCENTILE)
    linear = np.clip(frames / peak, 0.0, 1.0) ** CONTRAST
    intensity = linear.max(axis=3)
    yellow_heat = np.clip((intensity - 0.28) / 0.48, 0.0, 1.0)
    white_heat = np.clip((intensity - 0.72) / 0.28, 0.0, 1.0)
    orange = np.array((1.0, 0.12, 0.015), dtype=np.float32)
    yellow = np.array((1.0, 0.68, 0.22), dtype=np.float32)
    white = np.array((1.0, 0.96, 0.78), dtype=np.float32)
    orange_to_yellow = orange + (yellow - orange) * yellow_heat[..., None]
    palette = orange_to_yellow + (white - orange_to_yellow) * white_heat[..., None]
    colored = intensity[..., None] * palette

    scale = min(FLAME_HEIGHT / (bottom - top), (CELL_SIZE // 2 - 16) / (right - left))
    plume_width = max(1, round((right - left) * scale))
    plume_height = max(1, round((bottom - top) * scale))
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    plumes = np.stack([
        cv2.resize(frame, (plume_width, plume_height), interpolation=interpolation)
        for frame in colored
    ])
    canvas = np.zeros((FRAMES, CELL_SIZE, CELL_SIZE, 4), dtype=np.float32)

    for plume_index, center in enumerate(FLAME_CENTERS):
        source = plumes if plume_index == 0 else np.roll(plumes, FLAME_PHASE_OFFSET, axis=0)

        if plume_index:
            source = source[:, :, ::-1, :]

        left_edge = round(center * CELL_SIZE - plume_width / 2)
        top_edge = CELL_SIZE - FLAME_HEIGHT - FLAME_VERTICAL_OFFSETS[plume_index]
        right_edge = left_edge + plume_width
        bottom_edge = top_edge + plume_height
        canvas[:, top_edge:bottom_edge, left_edge:right_edge, :3] = source
        canvas[:, top_edge:bottom_edge, left_edge:right_edge, 3] = source.max(axis=3)

    srgb = canvas.copy()
    srgb[..., :3] = np.clip(canvas[..., :3], 0.0, 1.0) ** (1.0 / 2.2)
    sheet = srgb.reshape(CELLS, CELLS, CELL_SIZE, CELL_SIZE, 4).transpose(0, 2, 1, 3, 4)
    sheet = sheet.reshape(CELLS * CELL_SIZE, CELLS * CELL_SIZE, 4)

    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    bgra = (sheet[..., [2, 1, 0, 3]] * 255.0 + 0.5).astype(np.uint8)
    assert cv2.imwrite(TARGET, bgra), f"could not write {TARGET}"
    print(
        f"FLAME_ATLAS_DONE crop=({left},{top})-({right},{bottom}) of {steady.shape[1]}px cells "
        f"fps={PLAYBACK_FPS:.3f} peak={peak:.4f} coverage={float((canvas[..., 3] > 0.1).mean()):.3f} "
        f"plumes=2 size={plume_width}x{plume_height} -> {TARGET}"
    )


if __name__ == "__main__":
    main()
