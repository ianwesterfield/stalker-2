"""The year-round palette catalog: which re-timed curve sets ship and how the Blueprint picks one.

Pure Python (no `unreal`). palette_curves.py re-times the vanilla weather curves for one period;
this module decides what to bake and how the game reaches it:

  * Only curves that are keyed by the hour, change through the day, and are referenced by their
    weather preset ship re-timed. The rest are flat, so the vanilla assets already fit every day.
  * Every set is a day that is symmetric about 12:00: `day` hours of daylight on each side of
    it, then `twilight` hours of civil twilight. Its morning fits any real morning with that
    much daylight before 12:00, and its evening any real evening with that much after, so the
    Blueprint uses one set before 12:00 and another from 12:00 on. Every set shows the vanilla
    noon colors at 12:00 and the same deep-night colors at midnight, so neither switch shows.
    A solar noon moved by longitude or daylight saving just changes which two sets are used.
  * The grid is bucketed (PALETTE_DAY_STEPS_PER_HOUR, PALETTE_TWILIGHT_STEPS_PER_HOUR). Only
    cells a player between the catalog's latitudes can reach are baked; the table maps every
    other cell to its nearest baked neighbor.
  * The Blueprint buckets today's windows, looks the cell up in PaletteSetTable and sends
    PaletteCommands with the set's folder in place of PALETTE_ROOT_TOKEN. Each command repoints
    one preset's curve references.

preset_fields.json maps a curve's name without its weather prefix to the field that references
it inside WeatherPresetDataAsset.WeatherState (exported by dump_preset_fields.py).
"""

import json
import math
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from blueprint_spec import (
    CIVIL_TWILIGHT_ALTITUDE_DEG,
    PALETTE_CODE_LENGTH,
    PALETTE_DAY_BUCKET_COUNT,
    PALETTE_DAY_STEPS_PER_HOUR,
    PALETTE_FOLDER,
    PALETTE_MAX_LATITUDE_DEG,
    PALETTE_MIN_LATITUDE_DEG,
    PALETTE_MOVING_FRACTION,
    PALETTE_ROOT_TOKEN,
    PALETTE_SET_PREFIX,
    PALETTE_SWITCH_HOUR,
    PALETTE_TWILIGHT_BUCKET_COUNT,
    PALETTE_TWILIGHT_STEPS_PER_HOUR,
    SUN_HORIZON_ALTITUDE_DEG,
    SUN_SHIFT_MAX_HOURS,
    SUN_SHIFT_MIN_HOURS,
    VANILLA_PALETTE_FOLDER,
)
from palette_curves import (
    DaySchedule,
    PaletteCurve,
    is_hour_keyed,
    load_vault,
    retimed_curves,
)
from sun_curves import declination_deg, equation_of_time_minutes, half_day_hours

FIELDS_PATH = Path(__file__).resolve().parent / "preset_fields.json"
# Latitudes sampled when working out which grid cells a player can reach.
REACH_LATITUDE_STEP_DEG = 0.5
EXPORT_TOKEN = re.compile(r"Curve=\"[^\"']*'(?P<curve>[^']+)'\"|(?P<name>\w+)=\(|(?P<open>\()|(?P<close>\))")


@dataclass(frozen=True)
class PaletteSet:
    """One shipped set of re-timed curves: the grid cell whose symmetric day it is built for."""
    code: str
    day_bucket: int
    twilight_bucket: int

    @property
    def folder(self) -> str:
        return set_folder(self.code)

    @property
    def schedule(self) -> DaySchedule:
        return symmetric_schedule(self.day_bucket, self.twilight_bucket)


def set_folder(code: str) -> str:
    return f"{PALETTE_FOLDER}/{PALETTE_SET_PREFIX}{code}"


def curve_references(export_text: str) -> dict[str, str]:
    """Dotted field path -> the referenced curve's object path, read from a WeatherState's exported text."""
    open_fields = []
    references = {}

    for token in EXPORT_TOKEN.finditer(export_text):
        if token["curve"]:
            references[".".join(field for field in open_fields if field)] = token["curve"]
        elif token["name"]:
            open_fields.append(token["name"])
        elif token["open"]:
            # Unnamed groups, such as TransitionOverrides entries, still close with a parenthesis.
            open_fields.append("")
        else:
            open_fields.pop()

    return references


def curve_field_paths(export_text: str) -> dict[str, str]:
    """Curve asset name -> dotted field path, read from a WeatherState's exported text."""
    return {reference.rsplit(".", 1)[-1]: field for field, reference in curve_references(export_text).items()}


@cache
def field_paths() -> dict[str, str]:
    with open(FIELDS_PATH, encoding="utf-8") as fields_file:
        return json.load(fields_file)


def moves(record: dict) -> bool:
    """True when some channel changes by more than PALETTE_MOVING_FRACTION of its largest value."""
    for channel in record["channels"]:
        values = [value for _, value in channel]

        if values and max(values) - min(values) > PALETTE_MOVING_FRACTION * max(abs(value) for value in values):
            return True

    return False


@cache
def moving_curve_names() -> dict[str, tuple[str, ...]]:
    """Weather family -> the curves that ship re-timed; families with none are left out."""
    fields = field_paths()
    names = {}

    for family, family_curves in load_vault().items():
        moving = tuple(
            name for name, record in family_curves.items()
            if is_hour_keyed(record["channels"]) and moves(record) and name.removeprefix(family) in fields
        )

        if moving:
            names[family] = moving

    return names


def nearest_bucket(hours: float, steps_per_hour: int, bucket_count: int) -> int:
    """The Blueprint's bucketing: scale, clamp into the table, round half up."""
    scaled = min(max(hours * steps_per_hour, 0.0), bucket_count - 1.0)
    return math.floor(scaled + 0.5)


def day_bucket(daylight_hours: float) -> int:
    """Bucket for the daylight between sunrise and 12:00, or between 12:00 and sunset."""
    return nearest_bucket(daylight_hours, PALETTE_DAY_STEPS_PER_HOUR, PALETTE_DAY_BUCKET_COUNT)


def twilight_bucket(twilight_hours: float) -> int:
    """Bucket for the civil twilight between dawn and sunrise, or between sunset and dusk."""
    return nearest_bucket(twilight_hours, PALETTE_TWILIGHT_STEPS_PER_HOUR, PALETTE_TWILIGHT_BUCKET_COUNT)


def symmetric_schedule(day: int, twilight: int) -> DaySchedule:
    """A grid cell's day: equal daylight either side of 12:00, twilight clipped at midnight."""
    daylight = day / PALETTE_DAY_STEPS_PER_HOUR
    dimness = min(twilight / PALETTE_TWILIGHT_STEPS_PER_HOUR, PALETTE_SWITCH_HOUR - daylight)
    return DaySchedule(
        dawn=PALETTE_SWITCH_HOUR - daylight - dimness,
        sunrise=PALETTE_SWITCH_HOUR - daylight,
        noon=float(PALETTE_SWITCH_HOUR),
        sunset=PALETTE_SWITCH_HOUR + daylight,
        dusk=PALETTE_SWITCH_HOUR + daylight + dimness,
    )


def table_offset(day: int, twilight: int) -> int:
    """Where a grid cell's set code starts in PaletteSetTable; the Blueprint does the same sum."""
    return (day * PALETTE_TWILIGHT_BUCKET_COUNT + twilight) * PALETTE_CODE_LENGTH


@cache
def reachable_cells() -> frozenset[tuple[int, int]]:
    """Grid cells some morning or evening lands in between the catalog's latitudes.

    Solar noon sits (noon shift - equation of time) after 12:00, which takes daylight from the
    morning and gives it to the evening, so each day reaches a run of day buckets.
    """
    cells = set()
    latitude_count = round((PALETTE_MAX_LATITUDE_DEG - PALETTE_MIN_LATITUDE_DEG) / REACH_LATITUDE_STEP_DEG) + 1

    for day_of_year in range(1, 366):
        declination = declination_deg(day_of_year)
        noon_wobble = -equation_of_time_minutes(day_of_year) / 60.0
        earliest_noon = SUN_SHIFT_MIN_HOURS + noon_wobble
        latest_noon = SUN_SHIFT_MAX_HOURS + noon_wobble

        for latitude_index in range(latitude_count):
            latitude = PALETTE_MIN_LATITUDE_DEG + latitude_index * REACH_LATITUDE_STEP_DEG
            sun_half = half_day_hours(declination, SUN_HORIZON_ALTITUDE_DEG, latitude)
            civil_half = half_day_hours(declination, CIVIL_TWILIGHT_ALTITUDE_DEG, latitude)
            twilight = twilight_bucket(civil_half - sun_half)
            mornings = (day_bucket(sun_half - latest_noon), day_bucket(sun_half - earliest_noon))
            evenings = (day_bucket(sun_half + earliest_noon), day_bucket(sun_half + latest_noon))

            for first, last in (mornings, evenings):
                cells.update((day, twilight) for day in range(first, last + 1))

    return frozenset(cells)


@cache
def build_catalog() -> tuple[tuple[PaletteSet, ...], str]:
    """The shipped sets and the table of one set code per grid cell, day bucket first."""
    sets = []
    code_by_schedule = {}
    code_by_cell = {}

    # Cells whose twilight is clipped at midnight describe the same day and share one set.
    for cell in sorted(reachable_cells()):
        schedule = symmetric_schedule(*cell)

        if schedule not in code_by_schedule:
            code_by_schedule[schedule] = f"{len(sets):0{PALETTE_CODE_LENGTH}d}"
            sets.append(PaletteSet(code_by_schedule[schedule], *cell))

        code_by_cell[cell] = code_by_schedule[schedule]

    if len(sets) > 10 ** PALETTE_CODE_LENGTH:
        raise ValueError(f"{len(sets)} palette sets do not fit {PALETTE_CODE_LENGTH}-digit codes")

    def nearest_code(day: int, twilight: int) -> str:
        nearest = min(
            code_by_cell,
            key=lambda cell: (
                abs(cell[0] - day) / PALETTE_DAY_STEPS_PER_HOUR + abs(cell[1] - twilight) / PALETTE_TWILIGHT_STEPS_PER_HOUR,
                cell,
            ),
        )
        return code_by_cell[nearest]

    table = "".join(
        code_by_cell.get((day, twilight)) or nearest_code(day, twilight)
        for day in range(PALETTE_DAY_BUCKET_COUNT)
        for twilight in range(PALETTE_TWILIGHT_BUCKET_COUNT)
    )
    return tuple(sets), table


def set_curves(palette_set: PaletteSet) -> list[PaletteCurve]:
    """The moving curves re-timed onto the set's symmetric day."""
    names = moving_curve_names()
    return [
        curve for curve in retimed_curves(palette_set.schedule)
        if curve.name in names.get(curve.family, ())
    ]


def curve_asset_path(palette_set: PaletteSet, curve: PaletteCurve) -> str:
    return f"{palette_set.folder}/{curve.family}/{curve.name}"


def struct_text(curve_references: dict[str, str]) -> str:
    """Struct import text assigning only the given dotted field paths; other fields keep their values."""
    tree = {}

    for field_path, reference in curve_references.items():
        *groups, field = field_path.split(".")
        node = tree

        for group in groups:
            node = node.setdefault(group, {})

        node[field] = reference

    def render(node: dict) -> str:
        fields = (
            f"{name}={render(child) if isinstance(child, dict) else f'(Curve={child})'}"
            for name, child in node.items()
        )
        return "(" + ",".join(fields) + ")"

    return render(tree)


def palette_commands() -> list[str]:
    """One `set` console command per weather preset, with PALETTE_ROOT_TOKEN for the curve folder."""
    fields = field_paths()
    commands = []

    for family, names in moving_curve_names().items():
        references = {
            fields[name.removeprefix(family)]: f"{PALETTE_ROOT_TOKEN}/{family}/{name}.{name}"
            for name in names
        }
        commands.append(f"set DA_{family}Preset WeatherState {struct_text(references)}")

    return commands


def preset_asset_paths() -> list[str]:
    """The presets the commands address; the Blueprint holds them so they stay loaded."""
    return [f"{VANILLA_PALETTE_FOLDER}/{family}/DA_{family}Preset" for family in moving_curve_names()]


def class_value_defaults() -> dict:
    """BP_TimeZone class defaults that carry the catalog into the game."""
    return {"PaletteCommands": palette_commands(), "PaletteSetTable": build_catalog()[1]}
