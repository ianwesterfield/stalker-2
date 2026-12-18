"""Generates the seasonal SunPositionCurve replacements as CSV key tables.

Pure Python (no `unreal`): setup_mod.py imports the CSVs into /TimeZone/Sun as CurveLinearColor
assets inside Zone Kit, and test_sun_curves.py validates the math against USNO data.

Channel encoding (the cooked /Game/light/SunPositionCurve keys, exported with EzExport; the
SkySunProbe v5 UE4SS read mislabeled R as B):
  R = light pitch in degrees: minus the elevation, never above -MIN_LIGHT_ELEVATION_DEG (the
      sunrise/sunset windows drive visibility and grading; vanilla keeps its light above the
      horizon too; vanilla noon is -29.6)
  G = light azimuth as world yaw (compass azimuth + GAME_YAW_OFFSET_DEG), unwrapped so it is
      continuous over [0, 24] with G(24) = G(0) + 360
  B = night light (moon) elevation: equal to -R at night, 0 by day
  A = anti-light azimuth: G - 180 at night, 0 by day, ramped across the twilight windows

Day segment: the real sun at the band's latitude (hour angle + declination). Night segment: a
synthetic moon arc with vanilla-like levels but absolute-time rise/fall ramps anchored at dusk
and dawn, so the horizon-hugging handoff light dies ~1.3 h after civil dusk (about when real
astronomical twilight ends) instead of stretching across long winter nights.
"""

import math
from dataclasses import dataclass
from datetime import date, timedelta

from blueprint_spec import (
    CIVIL_TWILIGHT_ALTITUDE_DEG,
    DECLINATION_AMPLITUDE_DEG,
    DECLINATION_PHASE_DAYS,
    DEGREES_PER_DAY,
    DEGREES_PER_HOUR,
    DST_END_MONTH,
    DST_START_MONTH,
    EOT_COS_B_MINUTES,
    EOT_PHASE_DAYS,
    EOT_SIN_2B_MINUTES,
    EOT_SIN_B_MINUTES,
    GAME_YAW_OFFSET_DEG,
    KYIV_CURVE_INDEX,
    KYIV_STANDARD_OFFSET_HOURS,
    MIN_LIGHT_ELEVATION_DEG,
    PRIPYAT_LATITUDE_DEG,
    PRIPYAT_LONGITUDE_DEG,
    SUN_CURVE_BAND_COUNT,
    SUN_CURVE_BAND_MIN_LAT,
    SUN_CURVE_BAND_STEP,
    SUN_CURVE_HALF_SPLIT_DAY,
    SUN_CURVE_KEY_STEP_HOURS,
    SUN_CURVE_PREFIX,
    SUN_CURVE_REFERENCE_YEAR,
    SUN_HORIZON_ALTITUDE_DEG,
    SUN_SHIFT_BUCKET_COUNT,
    SUN_SHIFT_MIN_HOURS,
    SUN_SHIFT_STEPS_PER_HOUR,
    SUN_SHIFT_ZERO_BUCKET,
)

# The vanilla curve's night light (the moon) hugs the horizon only briefly before lifting; its
# absolute timing is what kills the sunset afterglow. Anchoring the rise to night *fraction*
# stretched the horizon glow across long winter nights (sunset light 1.75 h after civil dusk),
# so the rise/fall are absolute-time ramps instead, scaled down only when the night is short.
# Full dark lands ~dusk + MOON_HOLD + MOON_RISE, close to real astronomical twilight's end.
MOON_HOLD_HOURS = 0.3
MOON_RISE_HOURS = 1.0
MOON_FALL_HOURS = 1.0
MOON_LOW_DEG = MIN_LIGHT_ELEVATION_DEG
MOON_MID_DEG = 31.0
MOON_PEAK_DEG = 37.4
MOON_PREDAWN_DEG = 22.3


@dataclass(frozen=True)
class SunCurve:
    name: str
    keys: list  # of (time_hours, g_yaw, light_elevation, a_anti_yaw, moon_elevation)

    def to_csv(self) -> str:
        # No header row: the curve importer keys every row, so a header becomes a zero key at hour 0.
        lines = [
            f"{time_hours:.4f},{-light_elevation:.4f},{g_yaw:.4f},{moon_elevation:.4f},{a_anti_yaw:.4f}"
            for time_hours, g_yaw, light_elevation, a_anti_yaw, moon_elevation in self.keys
        ]
        return "\n".join(lines) + "\n"


def moon_elevation(hours_from_dusk: float, night_hours: float) -> float:
    """The night light's elevation: a brief horizon hold, an absolute-time rise, a gentle arc,
    then a pre-dawn descent. Segment lengths shrink proportionally when the night is short."""
    hold = min(MOON_HOLD_HOURS, night_hours * 0.08)
    rise = min(MOON_RISE_HOURS, night_hours * 0.2)
    fall = min(MOON_FALL_HOURS, night_hours * 0.2)
    hours_to_dawn = night_hours - hours_from_dusk

    if hours_from_dusk <= hold:
        return MOON_LOW_DEG

    if hours_from_dusk <= hold + rise:
        return MOON_LOW_DEG + (hours_from_dusk - hold) / rise * (MOON_MID_DEG - MOON_LOW_DEG)

    if hours_to_dawn <= fall:
        return MOON_PREDAWN_DEG + hours_to_dawn / fall * (MOON_MID_DEG - MOON_PREDAWN_DEG)

    arc_span = max(night_hours - hold - rise - fall, 1e-9)
    arc_position = (hours_from_dusk - hold - rise) / arc_span
    return MOON_MID_DEG + (MOON_PEAK_DEG - MOON_MID_DEG) * math.sin(math.pi * arc_position)


def declination_deg(day_of_year: int) -> float:
    return DECLINATION_AMPLITUDE_DEG * math.cos(math.radians(DEGREES_PER_DAY * (day_of_year + DECLINATION_PHASE_DAYS)))


def equation_of_time_minutes(day_of_year: int) -> float:
    angle = math.radians(DEGREES_PER_DAY * (day_of_year - EOT_PHASE_DAYS))
    return (EOT_SIN_2B_MINUTES * math.sin(2 * angle)
            - EOT_COS_B_MINUTES * math.cos(angle)
            - EOT_SIN_B_MINUTES * math.sin(angle))


def kyiv_offset_hours(midpoint: date) -> int:
    """UTC offset at the period midpoint under the EU summer-time rule (last Sundays, March/October)."""

    def last_sunday(month: int) -> date:
        last_day = date(midpoint.year, month, 31)
        return last_day - timedelta(days=(last_day.weekday() + 1) % 7)

    is_summer = last_sunday(DST_START_MONTH) <= midpoint < last_sunday(DST_END_MONTH)
    return KYIV_STANDARD_OFFSET_HOURS + (1 if is_summer else 0)


def solar_elevation_azimuth(latitude_deg: float, declination: float, hour_angle_deg: float) -> tuple:
    """Elevation and compass azimuth (degrees from north, clockwise) for an hour angle."""
    latitude = math.radians(latitude_deg)
    decl = math.radians(declination)
    hour_angle = math.radians(hour_angle_deg)
    elevation = math.asin(
        math.sin(latitude) * math.sin(decl) + math.cos(latitude) * math.cos(decl) * math.cos(hour_angle)
    )
    azimuth = math.atan2(
        math.sin(hour_angle),
        math.cos(hour_angle) * math.sin(latitude) - math.tan(decl) * math.cos(latitude),
    )
    return math.degrees(elevation), (math.degrees(azimuth) + 180.0) % 360.0


def half_day_hours(declination: float, altitude_deg: float, latitude_deg: float = PRIPYAT_LATITUDE_DEG) -> float:
    cosine = ((math.sin(math.radians(altitude_deg))
               - math.sin(math.radians(latitude_deg)) * math.sin(math.radians(declination)))
              / (math.cos(math.radians(latitude_deg)) * math.cos(math.radians(declination))))
    return math.degrees(math.acos(min(max(cosine, -1.0), 1.0))) / DEGREES_PER_HOUR


@dataclass(frozen=True)
class PeriodGeometry:
    """Solar milestones of one period at one latitude, in curve-input hours (the synced clock)."""
    latitude: float
    noon: float
    sunrise: float
    sunset: float
    dawn: float
    dusk: float
    declination: float

    @property
    def night_hours(self) -> float:
        return max(24.0 - (self.dusk - self.dawn), 1e-9)


def period_midpoint(month: int, half: int) -> date:
    day = 8 if half == 1 else 23
    return date(SUN_CURVE_REFERENCE_YEAR, month, day)


def band_latitude(index: int) -> float:
    """Band 1..N -> its center latitude; index 0 is the Kyiv-aligned Zone set."""
    if index == KYIV_CURVE_INDEX:
        return PRIPYAT_LATITUDE_DEG

    return SUN_CURVE_BAND_MIN_LAT + (index - 1) * SUN_CURVE_BAND_STEP


def shift_hours(shift_bucket: int) -> float:
    """How far a noon-shift bucket moves solar noon past 12:00 on the clock."""
    return SUN_SHIFT_MIN_HOURS + shift_bucket / SUN_SHIFT_STEPS_PER_HOUR


def period_geometry(month: int, half: int, index: int, shift_bucket: int = SUN_SHIFT_ZERO_BUCKET) -> PeriodGeometry:
    """A band's milestones with its noon moved by the shift bucket; the Kyiv set has its own shift."""
    midpoint = period_midpoint(month, half)
    day_of_year = midpoint.timetuple().tm_yday
    declination = declination_deg(day_of_year)
    latitude = band_latitude(index)

    if index == KYIV_CURVE_INDEX:
        noon_shift = kyiv_offset_hours(midpoint) - PRIPYAT_LONGITUDE_DEG / DEGREES_PER_HOUR
    else:
        noon_shift = shift_hours(shift_bucket)

    noon = 12.0 + noon_shift - equation_of_time_minutes(day_of_year) / 60.0
    sun_half = half_day_hours(declination, SUN_HORIZON_ALTITUDE_DEG, latitude)
    civil_half = half_day_hours(declination, CIVIL_TWILIGHT_ALTITUDE_DEG, latitude)
    return PeriodGeometry(
        latitude=latitude,
        noon=noon,
        sunrise=noon - sun_half,
        sunset=noon + sun_half,
        dawn=noon - civil_half,
        dusk=noon + civil_half,
        declination=declination,
    )


def sun_yaw(geometry: PeriodGeometry, time_hours: float) -> float:
    hour_angle = DEGREES_PER_HOUR * (time_hours - geometry.noon)
    _, azimuth = solar_elevation_azimuth(geometry.latitude, geometry.declination, hour_angle)
    return azimuth + GAME_YAW_OFFSET_DEG


def sun_elevation(geometry: PeriodGeometry, time_hours: float) -> float:
    hour_angle = DEGREES_PER_HOUR * (time_hours - geometry.noon)
    elevation, _ = solar_elevation_azimuth(geometry.latitude, geometry.declination, hour_angle)
    return elevation


class CycleSampler:
    """Continuous light direction over one dawn->dawn+24 cycle, hemisphere-agnostic.

    Day yaw is integrated in small steps with nearest-angle unwrapping, so it follows the real
    azimuth whether the sun arcs clockwise (northern latitudes), counterclockwise (southern), or
    swings quickly past a near-zenith culmination (tropics). The night sweeps linearly from the
    dusk yaw to the next dawn's yaw, completing +/-360 degrees in the day's direction.
    """

    MICRO_STEP_HOURS = 1.0 / 32.0

    def __init__(self, geometry: PeriodGeometry) -> None:
        self.geometry = geometry
        day_length = geometry.dusk - geometry.dawn
        step_count = max(2, round(day_length / self.MICRO_STEP_HOURS))
        self.day_times = [geometry.dawn + day_length * step / step_count for step in range(step_count + 1)]
        self.day_yaws = [sun_yaw(geometry, self.day_times[0])]

        for time_hours in self.day_times[1:]:
            raw_yaw = sun_yaw(geometry, time_hours)
            delta = (raw_yaw - self.day_yaws[-1] + 180.0) % 360.0 - 180.0
            self.day_yaws.append(self.day_yaws[-1] + delta)

        day_delta = self.day_yaws[-1] - self.day_yaws[0]
        direction = 1.0 if day_delta >= 0 else -1.0
        self.night_delta = direction * 360.0 - day_delta

    def yaw_at(self, cycle_time: float) -> float:
        geometry = self.geometry

        if cycle_time <= geometry.dusk:
            position = (cycle_time - geometry.dawn) / max(geometry.dusk - geometry.dawn, 1e-9)
            scaled = min(max(position, 0.0), 1.0) * (len(self.day_yaws) - 1)
            index = min(int(scaled), len(self.day_yaws) - 2)
            blend = scaled - index
            return self.day_yaws[index] + blend * (self.day_yaws[index + 1] - self.day_yaws[index])

        night_fraction = (cycle_time - geometry.dusk) / self.geometry.night_hours
        return self.day_yaws[-1] + night_fraction * self.night_delta

    def sample(self, cycle_time: float) -> tuple:
        """(g_yaw, light_elevation, a_anti_yaw) at a cycle time in [dawn, dawn + 24)."""
        geometry = self.geometry
        yaw = self.yaw_at(cycle_time)

        if cycle_time <= geometry.dusk:
            elevation = max(sun_elevation(geometry, cycle_time), MIN_LIGHT_ELEVATION_DEG)

            if cycle_time < geometry.sunrise:
                ramp = (geometry.sunrise - cycle_time) / max(geometry.sunrise - geometry.dawn, 1e-9)
            elif cycle_time > geometry.sunset:
                ramp = (cycle_time - geometry.sunset) / max(geometry.dusk - geometry.sunset, 1e-9)
            else:
                ramp = 0.0

            anti_yaw = (yaw - 180.0) * ramp if ramp > 0.0 else 0.0
            return yaw, elevation, anti_yaw

        elevation = moon_elevation(cycle_time - geometry.dusk, geometry.night_hours)
        return yaw, elevation, yaw - 180.0


def curve_asset_name(index: int, month: int, half: int, shift_bucket: int = SUN_SHIFT_ZERO_BUCKET) -> str:
    return f"{SUN_CURVE_PREFIX}{index}_{month}_{half}_{shift_bucket}"


def build_curve(month: int, half: int, index: int, shift_bucket: int = SUN_SHIFT_ZERO_BUCKET) -> SunCurve:
    geometry = period_geometry(month, half, index, shift_bucket)
    sampler = CycleSampler(geometry)
    keys = []
    step_count = round(24.0 / SUN_CURVE_KEY_STEP_HOURS)
    previous_raw = None
    previous_yaw = None

    for step in range(step_count + 1):
        time_hours = step * SUN_CURVE_KEY_STEP_HOURS
        cycle_time = geometry.dawn + (min(time_hours, 24.0) - geometry.dawn) % 24.0
        raw_yaw, elevation, raw_anti = sampler.sample(cycle_time)

        # Re-anchor the per-cycle yaw along [0, 24] by nearest angle: every real step is well
        # under 180 degrees, and the +/-360 jump at the dawn seam collapses to zero, giving a
        # continuous curve with G(24) = G(0) +/- 360 like the vanilla asset (sign = hemisphere).
        if previous_yaw is None:
            yaw = raw_yaw
        else:
            delta = (raw_yaw - previous_raw + 180.0) % 360.0 - 180.0
            yaw = previous_yaw + delta

        anti_yaw = 0.0 if raw_anti == 0.0 else yaw - (raw_yaw - raw_anti)
        previous_raw = raw_yaw
        previous_yaw = yaw
        # Vanilla keeps B at 0 by day and mirrors the light's elevation into it at night.
        moon = elevation if cycle_time > geometry.dusk else 0.0
        keys.append((time_hours, yaw, elevation, anti_yaw, moon))

    return SunCurve(name=curve_asset_name(index, month, half, shift_bucket), keys=keys)


def curve_periods() -> list[tuple[int, int, int, int]]:
    """(index, month, half, shift bucket) of every shipped curve: the Kyiv set at its zero
    bucket, then every latitude band at every noon-shift bucket."""
    periods = [(month, half) for month in range(1, 13) for half in (1, 2)]
    shipped = [(KYIV_CURVE_INDEX, month, half, SUN_SHIFT_ZERO_BUCKET) for month, half in periods]

    for index in range(1, SUN_CURVE_BAND_COUNT + 1):
        for shift_bucket in range(SUN_SHIFT_BUCKET_COUNT):
            shipped += [(index, month, half, shift_bucket) for month, half in periods]

    return shipped


def all_curves() -> list:
    return [build_curve(month, half, index, shift_bucket) for index, month, half, shift_bucket in curve_periods()]
