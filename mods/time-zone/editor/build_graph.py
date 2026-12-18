"""Builds the BP_TimeZone Event Graph as paste-ready T3D.

Usage: python build_graph.py <output.t3d>

Behaviour (runs on ModWorldSubsystem.OnTick):
  * Keep the mod's own options widget alive, and copy its saved settings into the subsystem.
  * Only in a loaded level with the player (the pawn is a PC), while the source is Local or
    Chornobyl:
      - Every tick: snap the visible clock and sky to the target time (XSetWeatherTime) — Local
        uses the PC's clock, Chornobyl Kyiv time (UTC+2, UTC+3 under the EU summer-time rule).
        Per-tick corrections stay under a frame's worth of 24x drift; once-a-second corrections
        made the sun/moon hop visibly and TAA ghosted the hop.
      - Every SYNC_INTERVAL_SECONDS (or on a source change): hold the WeatherController
        sunrise/sunset windows at today's real dawn/dusk (solar declination + hour angle +
        equation of time; the Latitude setting on Local, the Zone's coordinates on Chornobyl),
        and repoint SunPositionCurve at the cooked per-period, per-latitude-band curve
        (/TimeZone/Sun, see editor/sun_curves.py) so the sun's arc follows the season too.
        With a Longitude set, Local runs on true solar time: noon moves by (UTC offset -
        longitude / 15), which carries daylight saving, and the curve baked for that shift is
        used. Then repoint every weather preset's hour-keyed curves at the palette set whose
        morning (before 12:00) or evening (after) matches today's windows (/TimeZone/Palette,
        see editor/palette_sets.py), so the sky colors and light follow them as well.
      - Game: on switching to it, restore the vanilla rate once (XSetTimeSpeed 1), the vanilla
        sunrise/sunset windows, sun-position curve and palette curves, then leave the clock alone.
  * The internal gameplay clock is never reset and clock rates stay vanilla; XSetTimeSpeed
    dilates the whole game, so it is only ever sent as 1.
  * The sunrise/sunset windows drive the rendered sky and something resets them within ~11 s, so
    they are re-sent on every gate (SkySunProbe 2026-12-12/13, shared/docs/modding-notes.md).
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared" / "zonekit"))

from options_graph import build_options_graph
from t3d import (
    BOOL,
    DOUBLE,
    FLOAT,
    INT,
    MATH_CLASS,
    STRING,
    SYSTEM_CLASS,
    Graph,
    GraphBuilder,
    Node,
    Pin,
    PinType,
    class_type,
    link_count,
    object_type,
    struct_type,
)
from widget_graph import player_controller

from blueprint_spec import (
    CHOICE,
    CIVIL_TWILIGHT_ALTITUDE_DEG,
    DECLINATION_AMPLITUDE_DEG,
    DECLINATION_PHASE_DAYS,
    DEGREES_PER_DAY,
    DEGREES_PER_HOUR,
    DST_END_MONTH,
    DST_START_MONTH,
    DST_SWITCH_HOUR_UTC,
    EOT_COS_B_MINUTES,
    EOT_PHASE_DAYS,
    EOT_SIN_2B_MINUTES,
    EOT_SIN_B_MINUTES,
    EPOCH_WEEKDAY_SHIFT,
    GRAPH_REVISION,
    KYIV_CURVE_INDEX,
    KYIV_STANDARD_OFFSET_HOURS,
    LATITUDE_LIMIT_DEG,
    LONGITUDE_LIMIT_DEG,
    LONGITUDE_UNSET,
    OPTIONS_CLASS,
    OPTIONS_Z_ORDER,
    PALETTE_CODE_LENGTH,
    PALETTE_DAY_BUCKET_COUNT,
    PALETTE_DAY_STEPS_PER_HOUR,
    PALETTE_FOLDER,
    PALETTE_ROOT_TOKEN,
    PALETTE_SET_PREFIX,
    PALETTE_SWITCH_HOUR,
    PALETTE_TWILIGHT_BUCKET_COUNT,
    PALETTE_TWILIGHT_STEPS_PER_HOUR,
    PRIPYAT_LATITUDE_DEG,
    PRIPYAT_LONGITUDE_DEG,
    SECONDS_PER_DAY,
    SET_SUN_CURVE_COMMAND,
    SET_SUN_WINDOW_COMMAND,
    SET_TIME_SPEED_COMMAND,
    SET_WEATHER_TIME_COMMAND,
    SETTINGS,
    SOURCE_CHORNOBYL,
    SOURCE_GAME,
    SUBSYSTEM_PARENT_CLASS,
    SUN_CURVE_BAND_MAX_LAT,
    SUN_CURVE_BAND_MIN_LAT,
    SUN_CURVE_BAND_OFFSET,
    SUN_CURVE_BAND_STEP,
    SUN_CURVE_FOLDER,
    SUN_CURVE_HALF_SPLIT_DAY,
    SUN_CURVE_PREFIX,
    SUN_HORIZON_ALTITUDE_DEG,
    SUN_SHIFT_MAX_HOURS,
    SUN_SHIFT_MIN_HOURS,
    SUN_SHIFT_STEPS_PER_HOUR,
    SUN_SHIFT_ZERO_BUCKET,
    SUN_WINDOW_PROPERTIES,
    SYNC_INTERVAL_SECONDS,
    TOGGLE,
    USER_WIDGET_CLASS,
    UTC_OFFSET_STEPS_PER_HOUR,
    VANILLA_PALETTE_FOLDER,
    VANILLA_SUN_CURVE_PATH,
    VANILLA_SUN_WINDOWS,
    VANILLA_TIME_SPEED,
    VARIABLES,
)

GAMEPLAY_STATICS_CLASS = "/Script/Engine.GameplayStatics"
PC_CLASS = "/Script/Stalker2.PC"
STRING_CLASS = "/Script/Engine.KismetStringLibrary"

DATE_TIME = struct_type("/Script/CoreUObject.DateTime")
TIMESPAN = struct_type("/Script/CoreUObject.Timespan")
INT64 = PinType("int64")
def variable_type(variable_name: str) -> PinType:
    kind, class_path = VARIABLES[variable_name]
    basic_types = {"double": DOUBLE, "int": INT, "datetime": DATE_TIME, "bool": BOOL, "string": STRING}

    if kind == "class":
        return class_type(class_path)

    if kind == "object_array":
        return object_type(class_path, is_array=True)

    if kind == "object":
        return object_type(class_path)

    if kind.endswith("_array"):
        return basic_types[kind.removesuffix("_array")].as_array()

    return basic_types[kind]


class ClockGraph(GraphBuilder):
    """The shared graph vocabulary plus date, integer and console-command helpers."""

    def __init__(self) -> None:
        super().__init__(variable_type)

    def pure(self, owner_class: str, function_name: str, position, inputs: dict[str, tuple[PinType, Pin | str]],
             result_type: PinType) -> Pin:
        """A pure library call whose inputs are pins or literal defaults; returns ReturnValue."""
        node = self.graph.call(
            owner_class, function_name, position, is_pure=True,
            inputs={name: pin_type for name, (pin_type, _) in inputs.items()},
            outputs={"ReturnValue": result_type},
            defaults={name: value for name, (_, value) in inputs.items() if isinstance(value, str)},
        )

        for name, (_, value) in inputs.items():
            if isinstance(value, Pin):
                self.link(value, node[name])

        return node["ReturnValue"]

    def int_compare(self, function_name: str, position, a: Pin, b: Pin | str) -> Pin:
        return self.math(function_name, position, a, b, INT, BOOL)

    def date_part(self, function_name: str, date: Pin, position) -> Pin:
        return self.pure(MATH_CLASS, function_name, position, {"A": (DATE_TIME, date)}, INT)

    def int_to_string(self, value: Pin, position) -> Pin:
        return self.pure(STRING_CLASS, "Conv_IntToString", position, {"inInt": (INT, value)}, STRING)

    def concat(self, position, a: Pin | str, b: Pin | str) -> Pin:
        return self.pure(STRING_CLASS, "Concat_StrStr", position, {"A": (STRING, a), "B": (STRING, b)}, STRING)

    def console_command(self, position, command: Pin | str) -> Node:
        """ExecuteConsoleCommand; with no SpecificPlayer the engine uses the first player controller."""
        node = self.graph.call(
            SYSTEM_CLASS, "ExecuteConsoleCommand", position, is_pure=False,
            inputs={"Command": STRING},
            defaults={"Command": command} if isinstance(command, str) else None,
        )

        if isinstance(command, Pin):
            self.link(command, node["Command"])

        return node

    def timespan(self, position, *, days: Pin | None = None, hours: Pin | None = None) -> Pin:
        inputs = {name: (INT, value) for name, value in (("Days", days), ("Hours", hours)) if value is not None}
        return self.pure(MATH_CLASS, "MakeTimespan", position, inputs, TIMESPAN)

    def last_sunday_switch(self, year: Pin, month: int, position) -> Pin:
        """01:00 UTC on the month's last Sunday (March and October both have 31 days)."""
        column, row = position
        last_day = self.pure(
            MATH_CLASS, "MakeDateTime", (column, row),
            {
                "Year": (INT, year), "Month": (INT, str(month)), "Day": (INT, "31"),
                "Hour": (INT, str(DST_SWITCH_HOUR_UTC)),
            },
            DATE_TIME,
        )
        unix_seconds = self.pure(MATH_CLASS, "ToUnixTimestamp", (column + 260, row), {"Time": (DATE_TIME, last_day)}, INT64)
        epoch_days = self.pure(
            MATH_CLASS, "Divide_Int64Int64", (column + 520, row),
            {"A": (INT64, unix_seconds), "B": (INT64, str(SECONDS_PER_DAY))}, INT64,
        )
        shifted_days = self.pure(
            MATH_CLASS, "Add_Int64Int64", (column + 780, row),
            {"A": (INT64, epoch_days), "B": (INT64, str(EPOCH_WEEKDAY_SHIFT))}, INT64,
        )
        weekday = self.pure(
            MATH_CLASS, "Percent_Int64Int64", (column + 1040, row), {"A": (INT64, shifted_days), "B": (INT64, "7")}, INT64
        )
        days_after_sunday = self.pure(MATH_CLASS, "Conv_Int64ToInt", (column + 1300, row), {"inInt": (INT64, weekday)}, INT)
        return self.pure(
            MATH_CLASS, "Subtract_DateTimeTimespan", (column + 1560, row),
            {"A": (DATE_TIME, last_day), "B": (TIMESPAN, self.timespan((column + 1300, row + 120), days=days_after_sunday))},
            DATE_TIME,
        )

    def kyiv_now(self, position) -> tuple[Pin, Pin]:
        """Kyiv time and its UTC offset in hours (2, or 3 under the EU summer-time rule)."""
        column, row = position
        utc_now = self.pure(MATH_CLASS, "UtcNow", (column, row), {}, DATE_TIME)
        year = self.date_part("GetYear", utc_now, (column + 260, row + 200))
        summer_start = self.last_sunday_switch(year, DST_START_MONTH, (column + 520, row + 200))
        summer_end = self.last_sunday_switch(year, DST_END_MONTH, (column + 520, row + 440))
        is_summer = self.both(
            (column + 2400, row + 320),
            self.pure(
                MATH_CLASS, "GreaterEqual_DateTimeDateTime", (column + 2140, row + 200),
                {"A": (DATE_TIME, utc_now), "B": (DATE_TIME, summer_start)}, BOOL,
            ),
            self.pure(
                MATH_CLASS, "Less_DateTimeDateTime", (column + 2140, row + 440),
                {"A": (DATE_TIME, utc_now), "B": (DATE_TIME, summer_end)}, BOOL,
            ),
        )
        offset_hours = self.pure(
            MATH_CLASS, "SelectInt", (column + 2660, row + 320),
            {
                "A": (INT, str(KYIV_STANDARD_OFFSET_HOURS + 1)), "B": (INT, str(KYIV_STANDARD_OFFSET_HOURS)),
                "bPickA": (BOOL, is_summer),
            },
            INT,
        )
        kyiv_time = self.pure(
            MATH_CLASS, "Add_DateTimeTimespan", (column + 3180, row),
            {"A": (DATE_TIME, utc_now), "B": (TIMESPAN, self.timespan((column + 2920, row + 320), hours=offset_hours))},
            DATE_TIME,
        )
        return kyiv_time, offset_hours

    def deg_trig(self, function_name: str, value: Pin | str, position) -> Pin:
        return self.pure(MATH_CLASS, function_name, position, {"A": (DOUBLE, value)}, DOUBLE)

    def double_to_string(self, value: Pin, position) -> Pin:
        return self.pure(STRING_CLASS, "Conv_DoubleToString", position, {"InDouble": (DOUBLE, value)}, STRING)

    def sun_windows(self, date: Pin, latitude: Pin | str, noon_shift: Pin | str, position) -> dict[str, Pin]:
        """Today's sunrise/sunset window hours (local clock) from the solar position formulas.

        Declination and the equation of time come from the day of year; the hour angle at the
        sunrise (-0.833 deg) and civil-twilight (-6 deg) altitudes turns into half-day lengths
        around solar noon. noon_shift is (UTC offset - longitude / 15) in hours, 0 when the
        player is assumed to sit on their time zone's meridian. FClamp keeps the hour-angle
        cosine in [-1, 1], which collapses or stretches the windows correctly on polar days.
        """
        column, row = position

        def pos(column_index: int, row_index: int) -> tuple[int, int]:
            return (column + column_index * 280, row + row_index * 180)

        day = self.pure(
            MATH_CLASS, "Conv_IntToDouble", pos(1, 0),
            {"InInt": (INT, self.date_part("GetDayOfYear", date, pos(0, 0)))}, DOUBLE,
        )

        eot_angle = self.math(
            "Multiply_DoubleDouble", pos(3, 0),
            self.math("Subtract_DoubleDouble", pos(2, 0), day, str(float(EOT_PHASE_DAYS))),
            str(DEGREES_PER_DAY),
        )
        doubled_angle = self.math("Multiply_DoubleDouble", pos(4, 0), eot_angle, "2.0")
        eot_minutes = self.math(
            "Subtract_DoubleDouble", pos(8, 0),
            self.math(
                "Subtract_DoubleDouble", pos(7, 0),
                self.math(
                    "Multiply_DoubleDouble", pos(6, 0),
                    self.deg_trig("DegSin", doubled_angle, pos(5, 0)), str(EOT_SIN_2B_MINUTES),
                ),
                self.math(
                    "Multiply_DoubleDouble", pos(6, 1),
                    self.deg_trig("DegCos", eot_angle, pos(5, 1)), str(EOT_COS_B_MINUTES),
                ),
            ),
            self.math(
                "Multiply_DoubleDouble", pos(6, 2),
                self.deg_trig("DegSin", eot_angle, pos(5, 2)), str(EOT_SIN_B_MINUTES),
            ),
        )
        noon = self.math(
            "Subtract_DoubleDouble", pos(10, 0),
            self.math("Add_DoubleDouble", pos(9, 1), "12.0", noon_shift),
            self.math("Divide_DoubleDouble", pos(9, 0), eot_minutes, "60.0"),
        )

        declination = self.math(
            "Multiply_DoubleDouble", pos(5, 3),
            self.deg_trig(
                "DegCos",
                self.math(
                    "Multiply_DoubleDouble", pos(3, 3),
                    self.math("Add_DoubleDouble", pos(2, 3), day, str(float(DECLINATION_PHASE_DAYS))),
                    str(DEGREES_PER_DAY),
                ),
                pos(4, 3),
            ),
            str(DECLINATION_AMPLITUDE_DEG),
        )
        latitude_sine_product = self.math(
            "Multiply_DoubleDouble", pos(7, 3),
            self.deg_trig("DegSin", latitude, pos(6, 3)), self.deg_trig("DegSin", declination, pos(6, 4)),
        )
        latitude_cosine_product = self.math(
            "Multiply_DoubleDouble", pos(7, 5),
            self.deg_trig("DegCos", latitude, pos(6, 5)), self.deg_trig("DegCos", declination, pos(6, 6)),
        )

        def half_day_hours(altitude_deg: float, row_index: int) -> Pin:
            altitude_sine = str(math.sin(math.radians(altitude_deg)))
            hour_angle_cosine = self.pure(
                MATH_CLASS, "FClamp", pos(10, row_index),
                {
                    "Value": (DOUBLE, self.math(
                        "Divide_DoubleDouble", pos(9, row_index),
                        self.math("Subtract_DoubleDouble", pos(8, row_index), altitude_sine, latitude_sine_product),
                        latitude_cosine_product,
                    )),
                    "Min": (DOUBLE, "-1.0"), "Max": (DOUBLE, "1.0"),
                },
                DOUBLE,
            )
            return self.math(
                "Divide_DoubleDouble", pos(12, row_index),
                self.deg_trig("DegAcos", hour_angle_cosine, pos(11, row_index)), str(DEGREES_PER_HOUR),
            )

        sun_half = half_day_hours(SUN_HORIZON_ALTITUDE_DEG, 3)
        civil_half = half_day_hours(CIVIL_TWILIGHT_ALTITUDE_DEG, 5)

        return {
            "StartSunRiseTime": self.math("Subtract_DoubleDouble", pos(13, 0), noon, civil_half),
            "EndSunRiseTime": self.math("Subtract_DoubleDouble", pos(13, 1), noon, sun_half),
            "StartSunSetTime": self.math("Add_DoubleDouble", pos(13, 2), noon, sun_half),
            "EndSunSetTime": self.math("Add_DoubleDouble", pos(13, 3), noon, civil_half),
        }

    def sun_window_commands(self, previous: Node, windows: dict[str, Pin], position, exec_pin: str = "then") -> Node:
        """Chain a `set WeatherController <property> <hours>` command per window property."""
        column, row = position

        for property_index, property_name in enumerate(SUN_WINDOW_PROPERTIES):
            command_column = column + property_index * 560
            value_text = self.double_to_string(windows[property_name], (command_column - 260, row + 300))
            command = self.concat(
                (command_column - 60, row + 150),
                f"{SET_SUN_WINDOW_COMMAND} {property_name} ", value_text,
            )
            node = self.console_command((command_column, row), command)
            previous = self.then(previous, node, exec_pin if property_index == 0 else "then")

        return previous

    def vanilla_window_commands(self, previous: Node, position) -> Node:
        """Restore the vanilla windows, sun curve and palette curves; continue from "Completed"."""
        column, row = position

        for property_index, property_name in enumerate(SUN_WINDOW_PROPERTIES):
            previous = self.then(previous, self.console_command(
                (column + property_index * 320, row),
                f"{SET_SUN_WINDOW_COMMAND} {property_name} {VANILLA_SUN_WINDOWS[property_name]}",
            ))

        sun_curve = self.then(previous, self.console_command(
            (column + len(SUN_WINDOW_PROPERTIES) * 320, row),
            f"{SET_SUN_CURVE_COMMAND} {VANILLA_SUN_CURVE_PATH}",
        ))
        return self.palette_commands(sun_curve, VANILLA_PALETTE_FOLDER, (column + 1700, row - 300))

    def period_parts(self, date: Pin, position) -> tuple[Pin, Pin]:
        """The date's month and half-month (1 or 2): the period sun curves and palette sets share."""
        column, row = position
        month = self.date_part("GetMonth", date, (column, row))
        is_second_half = self.int_compare(
            "Greater_IntInt", (column + 260, row + 200),
            self.date_part("GetDay", date, (column, row + 200)), str(SUN_CURVE_HALF_SPLIT_DAY),
        )
        half = self.pure(
            MATH_CLASS, "SelectInt", (column + 520, row + 200),
            {"A": (INT, "2"), "B": (INT, "1"), "bPickA": (BOOL, is_second_half)}, INT,
        )
        return month, half

    def sun_curve_command(self, previous: Node, month: Pin, half: Pin, curve_index: Pin, shift: Pin,
                          position) -> Node:
        """`set WeatherController SunPositionCurve <folder>/<name>.<name>` for the period, where
        <name> is Sun_<index>_<month>_<half>_<shift>: the index picks the latitude band (0 = Kyiv)
        and the shift bucket how far solar noon sits from 12:00."""
        column, row = position
        index_text = self.int_to_string(curve_index, (column - 1040, row + 100))
        month_text = self.int_to_string(month, (column - 1040, row + 200))
        half_text = self.int_to_string(half, (column - 520, row + 400))
        shift_text = self.int_to_string(shift, (column - 520, row + 520))
        name = self.concat((column - 900, row + 150), SUN_CURVE_PREFIX, index_text)
        name = self.concat((column - 780, row + 200), name, "_")
        name = self.concat((column - 650, row + 250), name, month_text)
        name = self.concat((column - 520, row + 200), name, "_")
        name = self.concat((column - 390, row + 250), name, half_text)
        name = self.concat((column - 330, row + 320), name, "_")
        name = self.concat((column - 260, row + 200), name, shift_text)
        command = self.concat((column - 520, row + 50), f"{SET_SUN_CURVE_COMMAND} {SUN_CURVE_FOLDER}/", name)
        command = self.concat((column - 260, row + 50), command, ".")
        command = self.concat((column - 100, row + 100), command, name)
        return self.then(previous, self.console_command(position, command))

    def shift_bucket(self, noon_shift: Pin, position) -> Pin:
        """The sun curves' noon-shift bucket for a shift already inside the baked range."""
        column, row = position
        scaled = self.math(
            "Multiply_DoubleDouble", (column + 260, row),
            self.math("Subtract_DoubleDouble", (column, row), noon_shift, str(SUN_SHIFT_MIN_HOURS)),
            str(float(SUN_SHIFT_STEPS_PER_HOUR)),
        )
        return self.pure(MATH_CLASS, "Round", (column + 520, row), {"A": (DOUBLE, scaled)}, INT)

    def baked_shift(self, noon_shift: Pin, position) -> Pin:
        """Clamp a noon shift to the range the sun curves are baked for."""
        return self.pure(
            MATH_CLASS, "FClamp", position,
            {
                "Value": (DOUBLE, noon_shift),
                "Min": (DOUBLE, str(SUN_SHIFT_MIN_HOURS)), "Max": (DOUBLE, str(SUN_SHIFT_MAX_HOURS)),
            },
            DOUBLE,
        )

    def local_noon_shift(self, local_now: Pin, position) -> Pin:
        """Hours solar noon sits after 12:00 on the Local clock, before the equation of time.

        With a Longitude set it is (UTC offset - longitude / 15): the offset is read from the
        two clocks, so it already includes daylight saving. With none (0) the player is assumed
        to sit on their time zone's meridian in standard time, and the shift is 0.
        """
        column, row = position
        clock_gap = self.pure(
            MATH_CLASS, "Subtract_DateTimeDateTime", (column + 260, row),
            {"A": (DATE_TIME, local_now), "B": (DATE_TIME, self.pure(MATH_CLASS, "UtcNow", (column, row), {}, DATE_TIME))},
            TIMESPAN,
        )
        offset_steps = self.pure(
            MATH_CLASS, "Round", (column + 1040, row),
            {"A": (DOUBLE, self.math(
                "Multiply_DoubleDouble", (column + 780, row),
                self.pure(MATH_CLASS, "GetTotalHours", (column + 520, row), {"A": (TIMESPAN, clock_gap)}, DOUBLE),
                str(float(UTC_OFFSET_STEPS_PER_HOUR)),
            ))},
            INT,
        )
        utc_offset = self.math(
            "Divide_DoubleDouble", (column + 1560, row),
            self.pure(MATH_CLASS, "Conv_IntToDouble", (column + 1300, row), {"InInt": (INT, offset_steps)}, DOUBLE),
            str(float(UTC_OFFSET_STEPS_PER_HOUR)),
        )
        longitude = self.pure(
            MATH_CLASS, "FClamp", (column + 1040, row + 200),
            {
                "Value": (DOUBLE, self.get("Longitude", (column + 780, row + 200))),
                "Min": (DOUBLE, str(-LONGITUDE_LIMIT_DEG)), "Max": (DOUBLE, str(LONGITUDE_LIMIT_DEG)),
            },
            DOUBLE,
        )
        solar_shift = self.math(
            "Subtract_DoubleDouble", (column + 1820, row), utc_offset,
            self.math("Divide_DoubleDouble", (column + 1300, row + 200), longitude, str(DEGREES_PER_HOUR)),
        )
        has_longitude = self.math(
            "NotEqual_DoubleDouble", (column + 1040, row + 400),
            self.get("Longitude", (column + 780, row + 400)), str(LONGITUDE_UNSET), result_type=BOOL,
        )
        return self.pure(
            MATH_CLASS, "SelectFloat", (column + 2340, row),
            {
                "A": (DOUBLE, self.baked_shift(solar_shift, (column + 2080, row))), "B": (DOUBLE, "0.0"),
                "bPickA": (BOOL, has_longitude),
            },
            DOUBLE,
        )

    def grid_bucket(self, hours: Pin, steps_per_hour: int, bucket_count: int, position) -> Pin:
        """A palette grid bucket: scale, clamp into the table, round."""
        column, row = position
        clamped = self.pure(
            MATH_CLASS, "FClamp", (column + 260, row),
            {
                "Value": (DOUBLE, self.math("Multiply_DoubleDouble", (column, row), hours, str(float(steps_per_hour)))),
                "Min": (DOUBLE, "0.0"), "Max": (DOUBLE, str(float(bucket_count - 1))),
            },
            DOUBLE,
        )
        return self.pure(MATH_CLASS, "Round", (column + 520, row), {"A": (DOUBLE, clamped)}, INT)

    def palette_set_code(self, daylight: Pin, twilight: Pin, position) -> Pin:
        """The set code for a half-day: PaletteSetTable lists one per (day, twilight) bucket pair."""
        column, row = position
        day = self.grid_bucket(daylight, PALETTE_DAY_STEPS_PER_HOUR, PALETTE_DAY_BUCKET_COUNT, (column, row))
        dimness = self.grid_bucket(
            twilight, PALETTE_TWILIGHT_STEPS_PER_HOUR, PALETTE_TWILIGHT_BUCKET_COUNT, (column, row + 110)
        )
        cell = self.math(
            "Add_IntInt", (column + 1040, row),
            self.math("Multiply_IntInt", (column + 780, row), day, str(PALETTE_TWILIGHT_BUCKET_COUNT), INT, INT),
            dimness, INT, INT,
        )
        return self.pure(
            STRING_CLASS, "GetSubstring", (column + 1560, row),
            {
                "SourceString": (STRING, self.get("PaletteSetTable", (column + 1300, row + 150))),
                "StartIndex": (INT, self.math(
                    "Multiply_IntInt", (column + 1300, row), cell, str(PALETTE_CODE_LENGTH), INT, INT
                )),
                "Length": (INT, str(PALETTE_CODE_LENGTH)),
            },
            STRING,
        )

    def palette_folder(self, windows: dict[str, Pin], position) -> Pin:
        """Today's palette set folder: the set matching the morning's dawn and sunrise before
        12:00 on the clock, and the one matching the evening's sunset and dusk from 12:00 on.
        Every set shows the same colors at 12:00 and at midnight, so the switches do not show."""
        column, row = position
        switch_hour = str(float(PALETTE_SWITCH_HOUR))
        dawn, sunrise, sunset, dusk = (windows[name] for name in SUN_WINDOW_PROPERTIES)
        morning = self.palette_set_code(
            self.math("Subtract_DoubleDouble", (column, row), switch_hour, sunrise),
            self.math("Subtract_DoubleDouble", (column, row + 110), sunrise, dawn),
            (column + 260, row),
        )
        evening = self.palette_set_code(
            self.math("Subtract_DoubleDouble", (column, row + 330), sunset, switch_hour),
            self.math("Subtract_DoubleDouble", (column, row + 440), dusk, sunset),
            (column + 260, row + 330),
        )
        is_morning = self.int_compare(
            "Less_IntInt", (column + 1820, row + 220),
            self.date_part("GetHour", self.get("TargetTime", (column + 1300, row + 260)), (column + 1560, row + 260)),
            str(PALETTE_SWITCH_HOUR),
        )
        code = self.pure(
            MATH_CLASS, "SelectString", (column + 2080, row + 110),
            {"A": (STRING, morning), "B": (STRING, evening), "bPickA": (BOOL, is_morning)}, STRING,
        )
        return self.concat((column + 2340, row + 110), f"{PALETTE_FOLDER}/{PALETTE_SET_PREFIX}", code)

    def palette_commands(self, previous: Node, curve_folder: Pin | str, position) -> Node:
        """Send every PaletteCommands entry with curve_folder in place of PALETTE_ROOT_TOKEN.

        Each entry repoints one weather preset's hour-keyed curve references. Returns the
        ForEach node: execution continues from its "Completed" pin.
        """
        column, row = position
        loop = self.graph.for_each(STRING, position)
        self.link(previous["then"], loop["Exec"])
        self.link(self.get("PaletteCommands", (column - 260, row + 120)), loop["Array"])
        command = self.pure(
            STRING_CLASS, "Replace", (column + 300, row + 220),
            {
                "SourceString": (STRING, loop["Array Element"]),
                "From": (STRING, PALETTE_ROOT_TOKEN), "To": (STRING, curve_folder),
            },
            STRING,
        )
        self.link(loop["LoopBody"], self.console_command((column + 600, row + 60), command)["execute"])
        return loop

    def band_index(self, latitude: Pin, position) -> Pin:
        """Round((clamped latitude + offset) / step): the Sun_<index> latitude band, 1-based."""
        column, row = position
        clamped = self.pure(
            MATH_CLASS, "FClamp", (column, row),
            {
                "Value": (DOUBLE, latitude),
                "Min": (DOUBLE, str(SUN_CURVE_BAND_MIN_LAT)), "Max": (DOUBLE, str(SUN_CURVE_BAND_MAX_LAT)),
            },
            DOUBLE,
        )
        scaled = self.math(
            "Divide_DoubleDouble", (column + 520, row),
            self.math("Add_DoubleDouble", (column + 260, row), clamped, str(SUN_CURVE_BAND_OFFSET)),
            str(SUN_CURVE_BAND_STEP),
        )
        return self.pure(MATH_CLASS, "Round", (column + 780, row), {"A": (DOUBLE, scaled)}, INT)

    def time_command(self, prefix: str, position) -> Pin:
        """'<prefix> H M S' from TargetTime."""
        column, row = position
        command: Pin | str = f"{prefix} "

        for part_index, function_name in enumerate(["GetHour", "GetMinute", "GetSecond"]):
            part_column = column + part_index * 520
            part = self.date_part(function_name, self.get("TargetTime", (part_column - 260, row + 200)), (part_column, row + 200))
            command = self.concat((part_column + 260, row), command, self.int_to_string(part, (part_column + 260, row + 200)))

            if function_name != "GetSecond":
                command = self.concat((part_column + 260, row + 320), command, " ")

        return command


def build_tick_preamble(builder: ClockGraph) -> tuple[Node, Pin]:
    tick = builder.graph.event(SUBSYSTEM_PARENT_CLASS, "OnTick", {"DeltaTime": FLOAT}, (0, 0))
    return builder.then(tick, builder.graph.sequence(3, (320, 0))), tick["DeltaTime"]


def ensure_options(builder: ClockGraph, sequence: Node) -> None:
    """Keep the per-mod options widget alive; it continues ticking while the game is paused."""
    graph = builder.graph
    row = -1200
    has_options = builder.then(
        sequence, builder.branch(
            (0, row),
            builder.is_valid((0, row + 200), builder.get("Options", (-260, row + 200))),
        ), "then_0",
    )
    create = graph.create_widget(USER_WIDGET_CLASS, (320, row + 500))
    builder.link(builder.get("OptionsClass", (0, row + 720)), create["Class"])
    builder.link(player_controller(builder, (0, row + 840)), create["OwningPlayer"])
    builder.then(has_options, create, "else")

    # Zone Kit rebuilds the return pin from OptionsClass, whose base type is UserWidget.
    options_pin = "AsWBP Time Zone Options"
    options = builder.then(create, graph.cast(OPTIONS_CLASS, options_pin, (640, row + 500)))
    builder.link(create["ReturnValue"], options["Object"])
    add_to_viewport = graph.call(
        USER_WIDGET_CLASS, "AddToViewport", (960, row + 500), is_pure=False,
        target_type=object_type(USER_WIDGET_CLASS), inputs={"ZOrder": INT},
        defaults={"ZOrder": OPTIONS_Z_ORDER},
    )
    builder.link(options[options_pin], add_to_viewport["self"])
    builder.then(options, add_to_viewport)
    builder.then(add_to_viewport, builder.set("Options", (1280, row + 500), value=options[options_pin]))


def build_settings_refresh(builder: ClockGraph, sequence: Node) -> None:
    """Read the widget's bounded slider values and convert them to the subsystem's setting types."""
    graph = builder.graph
    row = -800
    has_options = builder.then(
        sequence, builder.branch(
            (0, row),
            builder.is_valid((0, row + 200), builder.get("Options", (-260, row + 200))),
        ), "then_1",
    )
    previous = has_options

    for setting_index, setting in enumerate(SETTINGS):
        x = 700 + setting_index * 1040
        value = graph.get_member_variable(OPTIONS_CLASS, setting["id"], DOUBLE, (x, row + 200))
        builder.link(builder.get("Options", (x - 280, row + 360)), value["self"])
        bounded = builder.pure(
            MATH_CLASS, "FClamp", (x + 280, row + 200),
            {
                "Value": (DOUBLE, value[setting["id"]]),
                "Min": (DOUBLE, str(setting["min"])),
                "Max": (DOUBLE, str(setting["max"])),
            },
            DOUBLE,
        )

        if setting["format"] == CHOICE:
            converted = builder.pure(
                MATH_CLASS, "Round", (x + 560, row + 200),
                {"A": (DOUBLE, bounded)},
                INT,
            )
        elif setting["format"] == TOGGLE:
            converted = builder.at_least((x + 560, row + 200), bounded, "0.5")
        else:
            converted = bounded

        previous = builder.then(
            previous, builder.set(setting["id"], (x + 840, row), value=converted),
        )


def build_clock_sync(builder: ClockGraph, sequence: Node, delta_time: Pin) -> None:
    graph = builder.graph
    row = 400

    elapsed = builder.math("Add_DoubleDouble", (0, row + 200), builder.get("SyncTimer", (-260, row + 260)), delta_time)
    count_time = builder.set("SyncTimer", (0, row), value=elapsed)
    builder.link(sequence["then_2"], count_time["execute"])

    # Only in a loaded level: the main menu has no PC pawn.
    pawn = graph.call(
        GAMEPLAY_STATICS_CLASS, "GetPlayerPawn", (320, row + 200), is_pure=True,
        inputs={"PlayerIndex": INT}, defaults={"PlayerIndex": "0"},
        outputs={"ReturnValue": object_type("/Script/Engine.Pawn")},
    )
    in_level = builder.then(count_time, graph.cast(PC_CLASS, "AsPC", (320, row)))
    builder.link(pawn["ReturnValue"], in_level["Object"])

    is_game_source = builder.int_compare(
        "EqualEqual_IntInt", (640, row + 200), builder.get("TimeSource", (400, row + 200)), str(SOURCE_GAME)
    )
    game_source = builder.then(in_level, builder.branch((640, row), is_game_source))

    # Game: restore the vanilla speed, sunrise/sunset windows and sun curve once, then leave the
    # clock to the game.
    was_synced = builder.int_compare(
        "NotEqual_IntInt", (960, row - 200), builder.get("AppliedSource", (720, row - 200)), str(SOURCE_GAME)
    )
    restore = builder.then(game_source, builder.branch((960, row - 400), was_synced))
    vanilla_speed = builder.then(
        restore, builder.console_command((1280, row - 400), f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}")
    )
    vanilla_windows = builder.vanilla_window_commands(vanilla_speed, (1600, row - 400))
    builder.then(
        vanilla_windows, builder.set("AppliedSource", (4400, row - 400), literal=str(SOURCE_GAME)), "Completed"
    )

    # Local / Chornobyl: snap the clock EVERY tick, so the 24x drift correction stays under a
    # frame's worth of game time (~0.4 s). Larger once-a-second corrections made the sun and moon
    # hop visibly and TAA rendered the hop as a trail of ghost copies.
    is_chornobyl = builder.int_compare(
        "EqualEqual_IntInt", (960, row + 300), builder.get("TimeSource", (720, row + 300)), str(SOURCE_CHORNOBYL)
    )
    pick_clock = builder.then(game_source, builder.branch((960, row + 100), is_chornobyl), "else")

    safe_latitude = builder.pure(
        MATH_CLASS, "FClamp", (-1480, row + 2200),
        {
            "Value": (DOUBLE, builder.get("Latitude", (-1740, row + 2200))),
            "Min": (DOUBLE, str(-LATITUDE_LIMIT_DEG)), "Max": (DOUBLE, str(LATITUDE_LIMIT_DEG)),
        },
        DOUBLE,
    )
    kyiv_time, kyiv_offset = builder.kyiv_now((-1200, row + 1000))
    use_kyiv = builder.then(pick_clock, builder.set("TargetTime", (1280, row + 100), value=kyiv_time))
    local_now = builder.pure(MATH_CLASS, "Now", (1040, row + 500), {}, DATE_TIME)
    use_local = builder.then(pick_clock, builder.set("TargetTime", (1280, row + 400), value=local_now), "else")

    set_weather = builder.console_command(
        (1700, row + 100), builder.time_command(SET_WEATHER_TIME_COMMAND, (-1200, row + 5600))
    )
    builder.link(use_kyiv["then"], set_weather["execute"])
    builder.link(use_local["then"], set_weather["execute"])

    # The windows, curve picks and speed restores only change daily or on a source change, so
    # they stay on the one-second gate.
    source_changed = builder.int_compare(
        "NotEqual_IntInt", (2060, row + 300),
        builder.get("AppliedSource", (1820, row + 300)), builder.get("TimeSource", (1820, row + 360)),
    )
    is_due = builder.either(
        (2320, row + 360),
        source_changed,
        builder.at_least((2060, row + 420), builder.get("SyncTimer", (1820, row + 420)), str(SYNC_INTERVAL_SECONDS)),
    )
    due = builder.then(set_weather, builder.branch((2320, row + 100), is_due))
    restore_on_change = builder.then(due, builder.branch((2640, row - 400), source_changed))
    normal_speed = builder.then(
        restore_on_change,
        builder.console_command((2960, row - 400), f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}"),
    )
    restart_timer = builder.then(normal_speed, builder.set("SyncTimer", (2960, row + 100), literal="0.0"))
    builder.link(restore_on_change["else"], restart_timer["execute"])

    # Chornobyl: today's dawn/dusk at the Zone's real coordinates — unless the sun is unlinked
    # from the time source, in which case the Latitude setting governs. Solar noon shifts by
    # (UTC offset - longitude / 15): nearly zero in winter, almost +1 h under summer time. The
    # Latitude setting is a free number box, clamped below the poles where the math divides by zero.
    sun_pick = builder.then(
        restart_timer,
        builder.branch((3280, row + 100), builder.int_compare(
            "EqualEqual_IntInt", (3280, row + 300),
            builder.get("TimeSource", (3040, row + 300)), str(SOURCE_CHORNOBYL),
        )),
    )
    kyiv_noon_shift = builder.math(
        "Subtract_DoubleDouble", (-600, row + 2200),
        builder.pure(MATH_CLASS, "Conv_IntToDouble", (-880, row + 2200), {"InInt": (INT, kyiv_offset)}, DOUBLE),
        str(PRIPYAT_LONGITUDE_DEG / DEGREES_PER_HOUR),
    )
    kyiv_latitude = builder.pure(
        MATH_CLASS, "SelectFloat", (-1200, row + 2400),
        {
            "A": (DOUBLE, str(PRIPYAT_LATITUDE_DEG)), "B": (DOUBLE, safe_latitude),
            "bPickA": (BOOL, builder.get("LinkSunToSource", (-1460, row + 2480))),
        },
        DOUBLE,
    )
    kyiv_windows = builder.sun_windows(kyiv_time, kyiv_latitude, kyiv_noon_shift, (-1200, row + 2600))
    kyiv_commands = builder.sun_window_commands(sun_pick, kyiv_windows, (3600, row - 200))
    latitude_band = builder.band_index(safe_latitude, (-1200, row + 2000))
    kyiv_curve_index = builder.pure(
        MATH_CLASS, "SelectInt", (-100, row + 2000),
        {
            "A": (INT, str(KYIV_CURVE_INDEX)), "B": (INT, latitude_band),
            "bPickA": (BOOL, builder.get("LinkSunToSource", (-360, row + 2080))),
        },
        INT,
    )
    # The Kyiv set is baked with its own noon; an unlinked sun uses the band curve for Kyiv's shift.
    kyiv_shift = builder.pure(
        MATH_CLASS, "SelectInt", (-100, row + 2300),
        {
            "A": (INT, str(SUN_SHIFT_ZERO_BUCKET)),
            "B": (INT, builder.shift_bucket(builder.baked_shift(kyiv_noon_shift, (-1200, row + 2300)), (-940, row + 2300))),
            "bPickA": (BOOL, builder.get("LinkSunToSource", (-360, row + 2380))),
        },
        INT,
    )
    kyiv_month, kyiv_half = builder.period_parts(kyiv_time, (4440, row + 150))
    kyiv_commands = builder.sun_curve_command(
        kyiv_commands, kyiv_month, kyiv_half, kyiv_curve_index, kyiv_shift, (6000, row - 200)
    )
    kyiv_palette = builder.palette_commands(
        kyiv_commands, builder.palette_folder(kyiv_windows, (6400, row + 40)), (9300, row - 200)
    )

    # Local: dawn/dusk for the Latitude setting, on true solar time when a Longitude is set.
    local_shift = builder.local_noon_shift(local_now, (-1200, row + 6200))
    local_windows = builder.sun_windows(local_now, safe_latitude, local_shift, (-1200, row + 4200))
    local_commands = builder.sun_window_commands(sun_pick, local_windows, (3600, row + 600), exec_pin="else")
    local_month, local_half = builder.period_parts(local_now, (4440, row + 950))
    local_commands = builder.sun_curve_command(
        local_commands, local_month, local_half, latitude_band,
        builder.shift_bucket(local_shift, (4440, row + 1500)), (6000, row + 600),
    )
    local_palette = builder.palette_commands(
        local_commands, builder.palette_folder(local_windows, (6400, row + 900)), (9300, row + 600)
    )

    applied = builder.set("AppliedSource", (10300, row + 100), value=builder.get("TimeSource", (10060, row + 300)))
    builder.link(kyiv_palette["Completed"], applied["execute"])
    builder.link(local_palette["Completed"], applied["execute"])


def build_graph() -> Graph:
    builder = ClockGraph()
    builder.graph.comment(GRAPH_REVISION, (-400, -1000), (600, 120))
    sequence, delta_time = build_tick_preamble(builder)
    ensure_options(builder, sequence)
    build_settings_refresh(builder, sequence)
    build_clock_sync(builder, sequence, delta_time)
    return builder.graph


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_graph.py <runtime.t3d> <options.t3d>")

    runtime_path, options_path = map(Path, sys.argv[1:])

    for path, graph in ((runtime_path, build_graph()), (options_path, build_options_graph())):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(graph.render(), encoding="utf-8")
        print(f"GRAPH_T3D nodes={len(graph.nodes)} links={link_count(graph)} fingerprint={graph.fingerprint()} -> {path}")


if __name__ == "__main__":
    main()
