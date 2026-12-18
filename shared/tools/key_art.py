"""Build the mod.io key art for Time Zone and Panini Press in the ZoneXM house style.

Every image is composed from a source painting in the mod's assets/source folder, with the
lettering set in the fonts that ship in mods/zonexm/assets/fonts and finished with the ZoneXM
texture tiles. Run with no arguments to rebuild every image:

    python shared/tools/key_art.py
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parents[2]
ZONEXM_ASSETS = REPO / "mods" / "zonexm" / "assets"
FONTS = ZONEXM_ASSETS / "fonts"
TEXTURES = ZONEXM_ASSETS / "companion"

AMBER = (230, 173, 56)
CANVAS = (20, 23, 21)
GREEN = (168, 186, 128)
OFF_WHITE = (240, 236, 227)
PANEL_BORDER = (88, 83, 72)
RUST = (139, 76, 40)
TEXT_SECONDARY = (190, 192, 184)


def font(name: str, size: int, variation: str | None = None) -> ImageFont.FreeTypeFont:
    loaded = ImageFont.truetype(str(FONTS / name), size)

    if variation:
        loaded.set_variation_by_name(variation)

    return loaded


def wordmark_font(size: int) -> ImageFont.FreeTypeFont:
    return font("BigShouldersStencil.ttf", size, "Black")


def display_font(size: int) -> ImageFont.FreeTypeFont:
    return font("BarlowCondensed/BarlowCondensed-Bold.ttf", size)


def label_font(size: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans/IBMPlexSans-Medium.ttf", size)


def body_font(size: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans/IBMPlexSans-Regular.ttf", size)


def mono_font(size: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexMono/IBMPlexMono-Regular.ttf", size)


def tile(texture_name: str, size: tuple[int, int]) -> Image.Image:
    texture = Image.open(TEXTURES / texture_name).convert("RGBA")
    tiled = Image.new("RGBA", size)

    for top in range(0, size[1], texture.height):
        for left in range(0, size[0], texture.width):
            tiled.paste(texture, (left, top))

    return tiled


def with_opacity(layer: Image.Image, opacity: float) -> Image.Image:
    faded = layer.copy()
    faded.putalpha(faded.getchannel("A").point(lambda alpha: int(alpha * opacity)))
    return faded


def grain(image: Image.Image, opacity: float = 0.08) -> Image.Image:
    return Image.alpha_composite(
        image, with_opacity(tile("fine_grain_overlay_512.png", image.size), opacity)
    )


def metal_canvas(size: tuple[int, int], opacity: float = 0.3) -> Image.Image:
    canvas = Image.new("RGBA", size, CANVAS + (255,))
    metal = tile("dark_oxidized_metal_tile_512.png", size)
    metal.putalpha(int(255 * opacity))
    return Image.alpha_composite(canvas, metal)


def chip_mask(
    size: tuple[int, int], seed: int, coverage: float, scales=((24, 0.65), (7, 0.35))
) -> Image.Image:
    """White where paint survives. Blurred noise at two scales gives ragged, clustered chips."""

    generator = np.random.default_rng(seed)
    width, height = size
    noise = np.zeros((height, width))

    for scale, weight in scales:
        coarse = generator.random((height // scale + 2, width // scale + 2))
        layer = Image.fromarray((coarse * 255).astype(np.uint8)).resize(
            (width + 2 * scale, height + 2 * scale), Image.BICUBIC
        )
        noise += (
            weight
            * np.asarray(
                layer.crop((scale, scale, scale + width, scale + height)), float
            )
            / 255
        )

    threshold = np.quantile(noise, coverage)
    return Image.fromarray(np.where(noise > threshold, 255, 0).astype(np.uint8)).filter(
        ImageFilter.MedianFilter(3)
    )


@dataclass(frozen=True)
class Word:
    text: str
    color: tuple[int, int, int]


def draw_wordmark(words: list[Word], height: int, seed: int) -> Image.Image:
    """Stencil lettering, distressed through a texture mask so the type stays sharp underneath."""

    letters = wordmark_font(height)
    tracking = round(height * 0.04)
    space = round(height * 0.22)
    ascent = letters.getbbox("H")[1]
    glyph_height = letters.getbbox("H")[3] - ascent

    width = (
        int(
            sum(tracked_length(word.text, letters, tracking) for word in words)
            + space * (len(words) - 1)
        )
        + 4
    )
    layer = Image.new("RGBA", (width, glyph_height + 4))
    draw = ImageDraw.Draw(layer)
    left = 2

    for word in words:
        tracked(
            draw, (left, 2 - ascent), word.text, letters, word.color + (255,), tracking
        )
        left += tracked_length(word.text, letters, tracking) + space

    peel_mask = chip_mask(
        layer.size, seed + 101, coverage=0.8, scales=((40, 0.5), (12, 0.3), (3, 0.2))
    )
    survives = chip_mask(layer.size, seed, coverage=0.04)
    wear = (
        tile("paint_wear_overlay_512.png", layer.size)
        .getchannel("A")
        .point(lambda alpha: 255 if alpha > 70 else 0)
    )
    survives = ImageChops.subtract(survives, wear)
    letter_alpha = layer.getchannel("A")

    # Peeled paint shows oxidized metal ringed by rust, as in the ZoneXM wordmark.
    rim = peel_mask.filter(ImageFilter.MaxFilter(3))
    rust_rim = Image.new("RGBA", layer.size, RUST + (255,))
    rust_rim.putalpha(ImageChops.multiply(letter_alpha, rim))
    layer = Image.alpha_composite(layer, rust_rim)
    peeled = Image.alpha_composite(
        tile("dark_oxidized_metal_tile_512.png", layer.size),
        with_opacity(Image.new("RGBA", layer.size, RUST + (255,)), 0.25),
    )
    peeled.putalpha(ImageChops.multiply(letter_alpha, peel_mask))
    layer = Image.alpha_composite(layer, peeled)
    layer.putalpha(ImageChops.multiply(letter_alpha, survives))

    rust = tile("rust_patina_overlay_512.png", layer.size)
    rust.putalpha(
        ImageChops.multiply(
            rust.getchannel("A").point(lambda alpha: min(255, alpha * 3)),
            layer.getchannel("A"),
        )
    )
    layer = Image.alpha_composite(layer, rust)

    shadow = Image.new("RGBA", (layer.width + 24, layer.height + 24))
    shadow.paste((0, 0, 0, 200), (12, 16), layer.getchannel("A"))
    shadow = shadow.filter(ImageFilter.GaussianBlur(8))
    shadow.alpha_composite(layer, (12, 12))
    return shadow


@dataclass(frozen=True)
class Lockup:
    words: list[Word]
    subtitle: str
    tagline: str
    line: str
    seed: int


def tracked(
    draw: ImageDraw.ImageDraw,
    origin: tuple[float, float],
    text: str,
    letters,
    fill,
    tracking: float,
) -> None:
    left, top = origin

    for char in text:
        draw.text((left, top), char, font=letters, fill=fill)
        left += letters.getlength(char) + tracking


def tracked_length(text: str, letters, tracking: float) -> float:
    return sum(letters.getlength(char) + tracking for char in text) - tracking


def draw_lockup(
    lockup: Lockup, wordmark_height: int, align: str, include_tagline: bool = True
) -> Image.Image:
    """The ZoneXM title block: wordmark, amber rule, subtitle, amber tagline and a plain line."""

    mark = draw_wordmark(lockup.words, wordmark_height, lockup.seed)
    rule_width = mark.width - 24
    subtitle_font = label_font(round(wordmark_height * 0.24))
    subtitle_tracking = subtitle_font.size * 0.06

    while (
        tracked_length(lockup.subtitle, subtitle_font, subtitle_tracking) > rule_width
    ):
        subtitle_font = label_font(subtitle_font.size - 1)
        subtitle_tracking = subtitle_font.size * 0.06

    tagline_font = label_font(round(subtitle_font.size * 1.12))
    line_font = body_font(round(subtitle_font.size * 1.04))
    gap = round(wordmark_height * 0.1)

    rows: list[tuple[str, str, ImageFont.FreeTypeFont, tuple[int, int, int], float]] = [
        ("subtitle", lockup.subtitle, subtitle_font, OFF_WHITE, subtitle_tracking)
    ]

    if include_tagline:
        rows.append(
            ("tagline", lockup.tagline, tagline_font, AMBER, tagline_font.size * 0.04)
        )
        rows.append(("line", lockup.line, line_font, OFF_WHITE, 0))

    height = mark.height + gap + 6
    row_heights = []

    for kind, _text, letters, _fill, _tracking in rows:
        row_height = round(letters.size * (1.25 if kind != "tagline" else 1.6))
        row_heights.append(row_height)
        height += row_height

    block = Image.new("RGBA", (mark.width, height + 12))
    block.alpha_composite(mark, (0, 0))
    draw = ImageDraw.Draw(block)
    rule_top = mark.height - 6
    draw.rectangle(
        (12, rule_top, 12 + rule_width, rule_top + max(3, wordmark_height // 40)),
        fill=AMBER + (255,),
    )
    top = rule_top + gap

    for (kind, text, letters, fill, tracking), row_height in zip(
        rows, row_heights, strict=True
    ):
        text_width = tracked_length(text, letters, tracking)
        left = 12 if align == "left" else 12 + (rule_width - text_width) / 2

        if kind == "tagline":
            top += round(letters.size * 0.35)

        for offset in ((2, 2), (0, 0)):
            colour = (0, 0, 0, 170) if offset == (2, 2) else fill + (255,)
            tracked(
                draw,
                (left + offset[0], top + offset[1]),
                text,
                letters,
                colour,
                tracking,
            )

        top += row_height - (round(letters.size * 0.35) if kind == "tagline" else 0)

    return block


def fade(size: tuple[int, int], start: float, end: float, axis: str) -> Image.Image:
    """Opaque from `start` to `end` along the axis (fractions of the size), clear before it."""

    length = size[1] if axis == "y" else size[0]
    ramp = np.clip((np.arange(length) / length - start) / (end - start), 0, 1) ** 1.4

    if axis == "y":
        values = np.repeat(ramp[:, None], size[0], axis=1)
    else:
        values = np.repeat(ramp[None, :], size[1], axis=0)

    return Image.fromarray((values * 255).astype(np.uint8))


def bottom_titled(
    art: Image.Image,
    size: tuple[int, int],
    lockup: Lockup,
    art_fraction: float,
    wordmark_fraction: float,
) -> Image.Image:
    """Art across the top, sinking into oxidized metal, with the centred lockup beneath it."""

    width, height = size
    art_height = round(height * art_fraction)
    scale = max(width / art.width, art_height / art.height)
    scaled = art.resize(
        (round(art.width * scale), round(art.height * scale)), Image.LANCZOS
    ).convert("RGBA")
    left = (scaled.width - width) // 2
    image = metal_canvas(size)
    image.alpha_composite(
        scaled.crop((left, scaled.height - art_height, left + width, scaled.height)),
        (0, 0),
    )
    shade = metal_canvas(size)
    shade.putalpha(fade(size, art_fraction * 0.8, art_fraction, "y"))
    image = Image.alpha_composite(image, shade)
    block = draw_lockup(lockup, round(height * wordmark_fraction), "centre")
    image.alpha_composite(
        block,
        ((width - block.width) // 2, height - block.height - round(height * 0.035)),
    )
    return grain(image).convert("RGB")


def side_titled(
    art: Image.Image, size: tuple[int, int], lockup: Lockup, art_shift: int
) -> Image.Image:
    """Banner: art on the right, faded into metal on the left under a left-aligned lockup.

    `art_shift` pushes the art right, past the banner's edge, to clear the lockup.
    """

    width, height = size
    scaled = art.resize(
        (round(art.width * height / art.height), height), Image.LANCZOS
    ).convert("RGBA")
    image = metal_canvas(size)
    art_left = width - scaled.width + art_shift
    image.alpha_composite(scaled.crop((0, 0, width - art_left, height)), (art_left, 0))
    shade = metal_canvas(size)
    left_edge = art_left / width
    shade.putalpha(fade(size, left_edge + 0.32, left_edge, "x"))
    image = Image.alpha_composite(image, shade)
    block = draw_lockup(lockup, round(height * 0.26), "left", include_tagline=True)

    if block.height > height - 20:
        block = block.resize(
            (round(block.width * (height - 20) / block.height), height - 20),
            Image.LANCZOS,
        )

    image.alpha_composite(block, (round(width * 0.03), (height - block.height) // 2))
    return grain(image).convert("RGB")


@dataclass(frozen=True)
class KeyArt:
    mod: str
    art_box: tuple[int, int, int, int]
    lockup: Lockup
    gallery_art_fraction: float
    gallery_wordmark_fraction: float
    header_art_shift: int


def build_key_art(key_art: KeyArt) -> None:
    assets = REPO / "mods" / key_art.mod / "assets"
    art = (
        Image.open(assets / "source" / "key-art.png")
        .convert("RGB")
        .crop(key_art.art_box)
    )

    for size, name in (
        ((1920, 1080), "gallery-1920x1080.png"),
        ((1536, 864), "logo.png"),
    ):
        bottom_titled(
            art,
            size,
            key_art.lockup,
            key_art.gallery_art_fraction,
            key_art.gallery_wordmark_fraction,
        ).save(assets / name, optimize=True)

    side_titled(art, (1300, 372), key_art.lockup, key_art.header_art_shift).save(
        assets / "header-1300x372.png", optimize=True
    )


def framed(
    image: Image.Image, box: tuple[int, int, int, int], colour=PANEL_BORDER
) -> None:
    ImageDraw.Draw(image).rectangle(box, outline=colour + (255,), width=2)


def badge(
    image: Image.Image, centre_x: int, top: int, title: str, caption: str, on: bool
) -> None:
    """A trapezoid plate naming the row, amber for Panini off and olive green for Panini on."""

    title_font = display_font(26)
    caption_font = label_font(15)
    width = max(title_font.getlength(title), caption_font.getlength(caption)) + 80
    plate = Image.new("RGBA", (int(width), 62))
    draw = ImageDraw.Draw(plate)
    fill = (40, 44, 41, 245) if not on else (52, 58, 46, 245)
    draw.polygon(
        [(0, 0), (plate.width - 1, 0), (plate.width - 20, 61), (19, 61)],
        fill=fill,
        outline=PANEL_BORDER + (255,),
    )
    rust = with_opacity(tile("rust_patina_overlay_512.png", plate.size), 0.6)
    rust.putalpha(ImageChops.multiply(rust.getchannel("A"), plate.getchannel("A")))
    plate = Image.alpha_composite(plate, rust)
    draw = ImageDraw.Draw(plate)
    draw.text(
        (plate.width / 2, 18),
        title,
        font=title_font,
        fill=(AMBER if not on else GREEN) + (255,),
        anchor="mm",
    )
    draw.text(
        (plate.width / 2, 45),
        caption,
        font=caption_font,
        fill=OFF_WHITE + (255,),
        anchor="mm",
    )
    image.alpha_composite(plate, (int(centre_x - plate.width / 2), top))


def sheet_header(image: Image.Image, subtitle: str) -> int:
    draw = ImageDraw.Draw(image)
    width = image.width
    title = draw_wordmark([Word("PANINI", AMBER), Word("PRESS", OFF_WHITE)], 58, seed=7)
    image.alpha_composite(title, ((width - title.width) // 2, 14))
    top = 14 + title.height
    letters = label_font(17)
    tracking = 1.2
    text_width = tracked_length(subtitle, letters, tracking)
    tracked(
        draw,
        ((width - text_width) / 2, top),
        subtitle,
        letters,
        TEXT_SECONDARY + (255,),
        tracking,
    )
    rule_top = top + 34
    draw.rectangle((24, rule_top, width - 24, rule_top + 2), fill=AMBER + (200,))
    return rule_top + 2


def sheet_canvas(size: tuple[int, int]) -> Image.Image:
    image = metal_canvas(size, opacity=0.45)
    framed(image, (6, 6, size[0] - 7, size[1] - 7))
    return image


def edge_comparison(assets: Path) -> None:
    frames = assets / "edge-comparison"
    image = sheet_canvas((940, 990))
    top = sheet_header(image, "ULTRAWIDE SCREEN-EDGE SCALE COMPARISON  ·  FOV 125")
    rows = [
        (
            "panini-off_02.75s.png",
            "PANINI OFF",
            "Edge stretch balloons the character, so he looks too close",
            False,
        ),
        (
            "panini-on_23.25s.png",
            "PANINI ON",
            "Corrected projection keeps his natural size and distance",
            True,
        ),
    ]
    top += 28

    for name, title, caption, on in rows:
        frame = (
            Image.open(frames / name).convert("RGBA").resize((860, 360), Image.LANCZOS)
        )
        image.alpha_composite(frame, (40, top + 14))
        framed(image, (39, top + 13, 900, top + 374), AMBER if not on else GREEN)
        badge(image, 470, top - 14, title, caption, on)
        top += 396

    note = "Unedited in-game frames at the same scale  ·  camera panned to the screen edge from about the same spot"
    ImageDraw.Draw(image).text(
        (470, top + 4),
        note,
        font=label_font(14),
        fill=TEXT_SECONDARY + (255,),
        anchor="mt",
    )
    grain(image, 0.06).convert("RGB").save(
        frames / "panini-press-edge-comparison.png", optimize=True
    )


def pan_sequence(assets: Path) -> None:
    raw = assets / "pan-sequence" / "raw"
    image = sheet_canvas((1386, 720))
    top = sheet_header(image, "ULTRAWIDE PAN SEQUENCE  ·  FOV 125")
    draw = ImageDraw.Draw(image)
    columns = [(36, "CENTER"), (478, "MID-PAN"), (920, "NEAR EDGE")]

    for left, label in columns:
        draw.text(
            (left + 215, top + 24),
            label,
            font=display_font(20),
            fill=OFF_WHITE + (255,),
            anchor="mm",
        )

    rows = [
        (
            "panini-off",
            ["6.56", "7.79", "8.61"],
            "PANINI OFF",
            "Edge stretch makes him look closer",
            False,
        ),
        (
            "panini-on",
            ["21.94", "22.55", "22.96"],
            "PANINI ON",
            "Less stretch as he reaches the edge",
            True,
        ),
    ]
    row_top = top + 80

    for folder, stamps, title, caption, on in rows:
        for (left, _label), stamp in zip(columns, stamps, strict=True):
            frame = (
                Image.open(raw / folder / f"{folder}_{stamp}s.png")
                .convert("RGBA")
                .resize((430, 180), Image.LANCZOS)
            )
            image.alpha_composite(frame, (left, row_top))
            framed(
                image,
                (left - 1, row_top - 1, left + 430, row_top + 180),
                AMBER if not on else GREEN,
            )
            draw.text(
                (left + 215, row_top + 196),
                f"{float(stamp):05.2f}s",
                font=mono_font(14),
                fill=TEXT_SECONDARY + (255,),
                anchor="mm",
            )

        badge(image, 693, row_top - 32, title, caption, on)
        row_top += 252

    note = "Full gameplay frames at the same scale  ·  Each row follows a separate pan"
    draw.text(
        (693, row_top - 26),
        note,
        font=label_font(14),
        fill=TEXT_SECONDARY + (255,),
        anchor="mt",
    )
    grain(image, 0.06).convert("RGB").save(
        assets / "pan-sequence" / "panini-press-pan-sequence.png", optimize=True
    )


def main() -> None:
    build_key_art(
        KeyArt(
            mod="time-zone",
            art_box=(0, 0, 1920, 790),
            lockup=Lockup(
                words=[Word("TIME", OFF_WHITE), Word("ZONE", AMBER)],
                subtitle="REAL-TIME CLOCK & SEASONAL SKY",
                tagline="KEEP YOUR OWN HOURS.",
                line="Your time zone, in The Zone.",
                seed=3,
            ),
            gallery_art_fraction=0.76,
            gallery_wordmark_fraction=0.135,
            header_art_shift=0,
        )
    )
    build_key_art(
        KeyArt(
            mod="panini-press",
            art_box=(0, 0, 1344, 536),
            lockup=Lockup(
                words=[Word("PANINI", AMBER), Word("PRESS", OFF_WHITE)],
                subtitle="ULTRAWIDE PROJECTION CORRECTION",
                tagline="PRESS OUT THE STRETCH.",
                line="Wide screen, natural Zone.",
                seed=7,
            ),
            gallery_art_fraction=0.72,
            gallery_wordmark_fraction=0.11,
            header_art_shift=150,
        )
    )

    panini_assets = REPO / "mods" / "panini-press" / "assets"
    edge_comparison(panini_assets)
    pan_sequence(panini_assets)


if __name__ == "__main__":
    main()
