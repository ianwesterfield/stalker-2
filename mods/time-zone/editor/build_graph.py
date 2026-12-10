"""Builds the BP_TimeZone Event Graph as paste-ready T3D.

Usage: python build_graph.py <output.t3d>

Behaviour (runs on ModWorldSubsystem.OnTick):
  * Copy the S2MM TimeSource choice from the mod's S2MM settings actor when it exists; without S2MM
    the variable keeps its class default (Local).
  * Only in a loaded level with the player (the pawn is a PC), and only when the source changed or
    every SYNC_INTERVAL_SECONDS:
      - Local: snap the visible clock and sky to the PC's local time (XSetWeatherTime), without
        resetting the internal gameplay clock or reducing clock rates.
      - Chornobyl: the same with Kyiv time (UTC+2, UTC+3 under the EU summer-time rule).
      - Game: on switching to it, restore the vanilla rate once (XSetTimeSpeed 1) and leave the
        clock alone.
  * XSetTimeSpeed dilates the whole game (movement, animations), so it is only ever sent as 1.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared" / "zonekit"))

from blueprint_spec import (  # noqa: E402
    ACTOR_CLASS,
    DST_END_MONTH,
    DST_START_MONTH,
    DST_SWITCH_HOUR_UTC,
    EPOCH_WEEKDAY_SHIFT,
    GRAPH_REVISION,
    KYIV_STANDARD_OFFSET_HOURS,
    S2MM_PROVIDER_CLASS,
    S2MM_SETTINGS,
    SECONDS_PER_DAY,
    SET_TIME_SPEED_COMMAND,
    SET_WEATHER_TIME_COMMAND,
    SETTING_VARIABLE_KINDS,
    SOURCE_CHORNOBYL,
    SOURCE_GAME,
    SUBSYSTEM_PARENT_CLASS,
    SYNC_INTERVAL_SECONDS,
    VANILLA_TIME_SPEED,
    VARIABLES,
)
from t3d import (  # noqa: E402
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

GAMEPLAY_STATICS_CLASS = "/Script/Engine.GameplayStatics"
PC_CLASS = "/Script/Stalker2.PC"
STRING_CLASS = "/Script/Engine.KismetStringLibrary"

DATE_TIME = struct_type("/Script/CoreUObject.DateTime")
TIMESPAN = struct_type("/Script/CoreUObject.Timespan")
INT64 = PinType("int64")
# K2Node_DynamicCast names its output "As" + the class display name (FName::NameToDisplayString).
PROVIDER_CAST_PIN = "AsBP Time Zone S2MM"


def variable_type(variable_name: str) -> PinType:
    kind, class_path = VARIABLES[variable_name]
    basic_types = {"double": DOUBLE, "int": INT, "datetime": DATE_TIME}

    if kind == "class":
        return class_type(class_path)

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

    def kyiv_now(self, position) -> Pin:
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
        return self.pure(
            MATH_CLASS, "Add_DateTimeTimespan", (column + 3180, row),
            {"A": (DATE_TIME, utc_now), "B": (TIMESPAN, self.timespan((column + 2920, row + 320), hours=offset_hours))},
            DATE_TIME,
        )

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
    return builder.then(tick, builder.graph.sequence(2, (320, 0))), tick["DeltaTime"]


def build_settings_refresh(builder: ClockGraph, sequence: Node) -> None:
    """Mirror the S2MM settings actor's values; if S2MM is missing the cast fails and defaults stay."""
    graph = builder.graph
    row = -800

    settings_actor = graph.call(
        GAMEPLAY_STATICS_CLASS, "GetActorOfClass", (0, row), is_pure=False,
        inputs={"ActorClass": class_type(ACTOR_CLASS)}, outputs={"ReturnValue": object_type(ACTOR_CLASS)},
    )
    builder.link(sequence["then_0"], settings_actor["execute"])
    builder.link(builder.get("SettingsClass", (-260, row + 200)), settings_actor["ActorClass"])
    cast = builder.then(settings_actor, graph.cast(S2MM_PROVIDER_CLASS, PROVIDER_CAST_PIN, (320, row)))
    builder.link(settings_actor["ReturnValue"], cast["Object"])

    previous = cast
    setting_ids = [setting["id"] for setting in S2MM_SETTINGS if setting["type"] in SETTING_VARIABLE_KINDS]

    for setting_index, setting_id in enumerate(setting_ids):
        column = 700 + setting_index * 320
        value = graph.get_member_variable(
            S2MM_PROVIDER_CLASS, setting_id, variable_type(setting_id), (column - 40, row + 200)
        )
        builder.link(cast[PROVIDER_CAST_PIN], value["self"])
        previous = builder.then(previous, builder.set(setting_id, (column, row), value=value[setting_id]))


def build_clock_sync(builder: ClockGraph, sequence: Node, delta_time: Pin) -> None:
    graph = builder.graph
    row = 400

    elapsed = builder.math("Add_DoubleDouble", (0, row + 200), builder.get("SyncTimer", (-260, row + 260)), delta_time)
    count_time = builder.set("SyncTimer", (0, row), value=elapsed)
    builder.link(sequence["then_1"], count_time["execute"])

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

    # Game: restore the vanilla speed once, then leave the clock to the game.
    was_synced = builder.int_compare(
        "NotEqual_IntInt", (960, row - 200), builder.get("AppliedSource", (720, row - 200)), str(SOURCE_GAME)
    )
    restore = builder.then(game_source, builder.branch((960, row - 400), was_synced))
    vanilla_speed = builder.then(
        restore, builder.console_command((1280, row - 400), f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}")
    )
    builder.then(vanilla_speed, builder.set("AppliedSource", (1600, row - 400), literal=str(SOURCE_GAME)))

    # Local / Chornobyl: resync on a source change or every interval.
    source_changed = builder.int_compare(
        "NotEqual_IntInt", (1020, row + 200),
        builder.get("AppliedSource", (780, row + 200)), builder.get("TimeSource", (780, row + 260)),
    )
    is_due = builder.either(
        (1280, row + 260),
        source_changed,
        builder.at_least((1020, row + 320), builder.get("SyncTimer", (780, row + 320)), str(SYNC_INTERVAL_SECONDS)),
    )
    due = builder.branch((1280, row), is_due)
    builder.then(game_source, due, "else")
    restore_on_change = builder.then(due, builder.branch((1440, row - 600), source_changed))
    normal_speed = builder.then(
        restore_on_change,
        builder.console_command((1760, row - 600), f"{SET_TIME_SPEED_COMMAND} {VANILLA_TIME_SPEED}"),
    )
    restart_timer = builder.then(normal_speed, builder.set("SyncTimer", (1600, row), literal="0.0"))
    builder.link(restore_on_change["else"], restart_timer["execute"])

    is_chornobyl = builder.int_compare(
        "EqualEqual_IntInt", (1920, row + 200), builder.get("TimeSource", (1680, row + 200)), str(SOURCE_CHORNOBYL)
    )
    pick_clock = builder.then(restart_timer, builder.branch((1920, row), is_chornobyl))
    use_kyiv = builder.then(pick_clock, builder.set("TargetTime", (2240, row - 200), value=builder.kyiv_now((-1200, row + 1000))))
    local_now = builder.pure(MATH_CLASS, "Now", (2000, row + 400), {}, DATE_TIME)
    use_local = builder.then(pick_clock, builder.set("TargetTime", (2240, row + 200), value=local_now), "else")

    set_weather = builder.console_command(
        (2880, row), builder.time_command(SET_WEATHER_TIME_COMMAND, (2560, row + 1600))
    )
    builder.link(use_kyiv["then"], set_weather["execute"])
    builder.link(use_local["then"], set_weather["execute"])
    builder.then(
        set_weather, builder.set("AppliedSource", (3200, row), value=builder.get("TimeSource", (2960, row + 200)))
    )


def build_graph() -> Graph:
    builder = ClockGraph()
    builder.graph.comment(GRAPH_REVISION, (-400, -1000), (600, 120))
    sequence, delta_time = build_tick_preamble(builder)
    build_settings_refresh(builder, sequence)
    build_clock_sync(builder, sequence, delta_time)
    return builder.graph


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_graph.py <output.t3d>")

    graph = build_graph()
    output_path = Path(sys.argv[1])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(graph.render(), encoding="utf-8")
    print(f"GRAPH_T3D nodes={len(graph.nodes)} links={link_count(graph)} -> {output_path}")


if __name__ == "__main__":
    main()
