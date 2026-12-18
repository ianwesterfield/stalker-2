"""Re-times the vanilla weather palette curves onto a real solar schedule.

Pure Python (no `unreal`). The vanilla palette (vanilla_palette.json, exported once from the
game via FModel) keys every per-weather curve to the vanilla solar day: civil dawn 4.5, sunrise
5.5, noon 13, sunset 20.5, civil dusk 21.5. The engine samples these by the raw clock hour, out
of reach of the sunrise/sunset windows (probed 2026-12-13), so the colors are re-anchored here:
a piecewise-linear time warp maps each vanilla anchor to a schedule's dawn, sunrise, noon,
sunset and dusk, and every key moves with it. Values are untouched and all vanilla keys are
RCIM_Linear, so the re-timing is lossless.

palette_sets.py picks which curves and which periods to bake; setup_mod.py imports the CSVs as
/TimeZone/Palette/P<code>/<Family>/<Name>, ordinary plugin content the Blueprint switches between.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from blueprint_spec import VANILLA_SUN_WINDOWS
from sun_curves import PeriodGeometry, period_geometry

VANILLA_DAWN = float(VANILLA_SUN_WINDOWS["StartSunRiseTime"])
VANILLA_SUNRISE = float(VANILLA_SUN_WINDOWS["EndSunRiseTime"])
VANILLA_SUNSET = float(VANILLA_SUN_WINDOWS["StartSunSetTime"])
VANILLA_DUSK = float(VANILLA_SUN_WINDOWS["EndSunSetTime"])
VANILLA_NOON = (VANILLA_SUNRISE + VANILLA_SUNSET) / 2.0
# Vanilla's twilight colors finish decaying ~1.5 h after its dusk and start ~0.5 h before its
# dawn. Mapping the night linearly would stretch that decay across long winter nights (the same
# bug the moon arc had), so the dark edges are pinned at an absolute offset from dusk/dawn,
# close to real astronomical twilight's end.
VANILLA_DARK_EVENING = 23.0
VANILLA_DARK_MORNING = 4.0  # on the next-day side of the night segment
TWILIGHT_TAIL_HOURS = 1.33

VAULT_PATH = Path(__file__).resolve().parent / "vanilla_palette.json"


@dataclass(frozen=True)
class DaySchedule:
    """The clock hours a palette is re-timed onto; a sun_curves.PeriodGeometry fits as well."""
    dawn: float
    sunrise: float
    noon: float
    sunset: float
    dusk: float


@dataclass(frozen=True)
class PaletteCurve:
    family: str
    name: str
    curve_type: str  # CurveLinearColor | CurveFloat

    # channels: list of [ [time, value], ... ] - 4 for colors, 1 for floats
    channels: list

    def to_csv(self) -> str:
        # No header row: the curve importer keys every row, so a header becomes a zero key at hour 0.
        if self.curve_type == "CurveFloat":
            lines = [f"{time_hours:.4f},{value:.6g}" for time_hours, value in self.channels[0]]
            return "\n".join(lines) + "\n"

        # A CSV row keys all four channels at once, so merge onto the union of key times;
        # linear interpolation at the added points reproduces each channel's shape exactly.
        union_times = sorted({round(time_hours, 4) for keys in self.channels for time_hours, _ in keys})
        lines = []

        for time_hours in union_times:
            values = ",".join(f"{sample_channel(keys, time_hours):.6g}" for keys in self.channels)
            lines.append(f"{time_hours:.4f},{values}")

        return "\n".join(lines) + "\n"


def sample_channel(keys: list, time_hours: float) -> float:
    if not keys:
        return 0.0

    if time_hours <= keys[0][0]:
        return keys[0][1]

    if time_hours >= keys[-1][0]:
        return keys[-1][1]

    for (left_time, left_value), (right_time, right_value) in zip(keys, keys[1:]):
        if left_time <= time_hours <= right_time:
            if right_time == left_time:
                return left_value

            blend = (time_hours - left_time) / (right_time - left_time)
            return left_value + blend * (right_value - left_value)

    return keys[-1][1]


def load_vault() -> dict:
    with open(VAULT_PATH, encoding="utf-8") as vault_file:
        return json.load(vault_file)


def build_warp(geometry: PeriodGeometry | DaySchedule):
    """vanilla hour (unwrapped onto [VANILLA_DAWN, VANILLA_DAWN + 24]) -> target hour (unwrapped).

    Piecewise linear through the solar anchors. The twilight decay after dusk and before dawn
    keeps its absolute pace (pinned TWILIGHT_TAIL_HOURS from the window edges, shrunk on short
    nights); only the fully dark middle of the night is stretched or compressed.
    """
    night_hours = 24.0 - (geometry.dusk - geometry.dawn)
    tail = min(TWILIGHT_TAIL_HOURS, night_hours * 0.3)
    vanilla_anchors = [VANILLA_DAWN, VANILLA_SUNRISE, VANILLA_NOON, VANILLA_SUNSET, VANILLA_DUSK,
                       VANILLA_DARK_EVENING, VANILLA_DARK_MORNING + 24.0, VANILLA_DAWN + 24.0]
    target_anchors = [geometry.dawn, geometry.sunrise, geometry.noon, geometry.sunset, geometry.dusk,
                      geometry.dusk + tail, geometry.dawn + 24.0 - tail, geometry.dawn + 24.0]

    def warp(vanilla_hours: float) -> float:
        for (v_left, t_left), (v_right, t_right) in zip(
            zip(vanilla_anchors, target_anchors), zip(vanilla_anchors[1:], target_anchors[1:])
        ):
            if v_left <= vanilla_hours <= v_right:
                if v_right == v_left:
                    return t_left

                blend = (vanilla_hours - v_left) / (v_right - v_left)
                return t_left + blend * (t_right - t_left)

        raise ValueError(f"hour {vanilla_hours} outside the warp domain")

    return warp


VANILLA_ANCHOR_HOURS = (VANILLA_DARK_MORNING, VANILLA_DAWN, VANILLA_SUNRISE, VANILLA_NOON,
                        VANILLA_SUNSET, VANILLA_DUSK, VANILLA_DARK_EVENING)


def warp_channel(keys: list, warp) -> list:
    """Re-time one channel's keys and normalize back to a [0, 24] curve with wrap keys.

    Keys at the five vanilla anchors are injected first (sampled from the original) so no key
    interval straddles a warp segment boundary — linear interpolation of the re-timed keys then
    reproduces the warped original exactly. Keys before the vanilla dawn belong to the previous
    night: unwrap them by +24, map, then fold back into [0, 24) and pin equal values at 0 and 24
    so the curve has no discontinuity at the wrap.
    """
    if not keys:
        return []

    enriched = list(keys)

    for anchor in VANILLA_ANCHOR_HOURS:
        if all(abs(anchor - time_hours) > 1e-4 for time_hours, _ in keys):
            enriched.append([anchor, sample_channel(keys, anchor)])

    unwrapped = sorted(
        (warp(time_hours if time_hours >= VANILLA_DAWN else time_hours + 24.0), value)
        for time_hours, value in enriched
    )
    folded = {}

    for mapped_hours, value in unwrapped:
        folded[round(mapped_hours % 24.0, 4)] = value

    # The mapped domain is [dawn, dawn + 24], so hour 24.0 always falls inside it.
    wrap_value = sample_channel(unwrapped, 24.0)
    folded[0.0] = folded.get(0.0, wrap_value)
    folded[24.0] = folded[0.0]
    return [[time_hours, folded[time_hours]] for time_hours in sorted(folded)]


def is_hour_keyed(channels: list) -> bool:
    """True when the curve is keyed by the time of day: all keys inside [0, 24] and spanning
    most of it. Weather folders also hold transfer functions keyed by fractions or other inputs
    (Drying 0..1, WaterWindBaseSpeedMultiplier, ...); warping those would corrupt them."""
    key_times = [time_hours for channel in channels for time_hours, _ in channel]

    if not key_times:
        return False

    return min(key_times) >= 0.0 and max(key_times) <= 24.0 and max(key_times) - min(key_times) >= 10.0


def all_palette_curves(month: int, half: int, index: int) -> list:
    """The hour-keyed palette curves re-timed onto one sun-curve period's schedule."""
    return retimed_curves(period_geometry(month, half, index))


def retimed_curves(schedule: PeriodGeometry | DaySchedule) -> list:
    """The hour-keyed palette curves re-timed onto the schedule; others are skipped
    (transfer functions keyed by something else must keep their vanilla keys)."""
    warp = build_warp(schedule)
    vault = load_vault()
    curves = []

    for family, family_curves in vault.items():
        for name, record in family_curves.items():
            if not is_hour_keyed(record["channels"]):
                continue

            curves.append(PaletteCurve(
                family=family,
                name=name,
                curve_type=record["type"],
                channels=[warp_channel(keys, warp) for keys in record["channels"]],
            ))

    return curves
