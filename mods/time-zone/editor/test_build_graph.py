import math
import re
import unittest
from datetime import datetime, timedelta, timezone

from blueprint_spec import (
    OPTIONS_CLASS,
    PALETTE_ROOT_TOKEN,
    SET_SUN_CURVE_COMMAND,
    SET_TIME_SPEED_COMMAND,
    SOURCE_CHORNOBYL,
    SOURCE_GAME,
    SUN_CURVE_FOLDER,
    SUN_SHIFT_ZERO_BUCKET,
    SUN_WINDOW_PROPERTIES,
    TIME_SOURCE_OPTIONS,
    VANILLA_PALETTE_FOLDER,
    VANILLA_SUN_CURVE_PATH,
    VANILLA_SUN_WINDOWS,
    VANILLA_TIME_SPEED,
)
from build_graph import build_graph, build_options_graph
from palette_sets import (
    build_catalog,
    day_bucket,
    set_folder,
    table_offset,
    twilight_bucket,
)

MEMBER_NAME = re.compile(r'MemberName="([^"]+)"')


def member_name(node) -> str | None:
    for text in node.properties:
        match = MEMBER_NAME.search(text)

        if match:
            return match.group(1)

    return None


def calls(graph, function_name: str) -> list:
    return [node for node in graph.nodes if member_name(node) == function_name]


class TimeZoneOptionsGraphTests(unittest.TestCase):
    def test_created_user_widget_is_cast_before_being_added_or_stored(self) -> None:
        graph = build_graph()
        add_to_viewport, = calls(graph, "AddToViewport")
        options_value, = add_to_viewport["self"].links
        cast = options_value.node
        created_value, = cast["Object"].links
        stored = add_to_viewport["then"].links[0].node

        self.assertTrue(created_value.node.node_class.endswith("K2Node_CreateWidget"))
        self.assertTrue(cast.node_class.endswith("K2Node_DynamicCast"))
        self.assertIn(OPTIONS_CLASS, options_value.pin_type.sub_category_object)
        self.assertEqual(options_value.pin_type, stored["Options"].pin_type)
        self.assertEqual(add_to_viewport["execute"].links, [cast["then"]])
        self.assertEqual(stored["Options"].links, [options_value])

    def test_time_source_choices_and_decimal_steps_are_in_the_options_graph(self) -> None:
        graph = build_options_graph()
        choice_literals = {
            node[pin_name].default_value
            for node in calls(graph, "SelectString")
            for pin_name in ("A", "B")
            if node[pin_name].default_value
        }
        coordinate_steps = [
            node["GridSize"].default_value
            for node in calls(graph, "GridSnap_Float")
            if node["GridSize"].default_value == "0.1"
        ]

        self.assertTrue(set(TIME_SOURCE_OPTIONS).issubset(choice_literals))
        self.assertEqual(len(coordinate_steps), 2)


def target_time_sets(graph) -> tuple:
    """The Chornobyl and Local TargetTime set nodes, told apart by what feeds them."""
    kyiv_set = local_set = None

    for node in calls(graph, "TargetTime"):
        if not node.node_class.endswith("K2Node_VariableSet") or not node["TargetTime"].links:
            continue

        feeder = member_name(node["TargetTime"].links[0].node)

        if feeder == "Add_DateTimeTimespan":
            kyiv_set = node
        elif feeder == "Now":
            local_set = node

    return kyiv_set, local_set


def chornobyl_branches(graph) -> tuple:
    """(pick_clock, sun_pick): the two Branch nodes testing TimeSource == Chornobyl.

    pick_clock routes the per-tick TargetTime sets; sun_pick routes the gated window/curve chains.
    """
    pick_clock = sun_pick = None

    for node in graph.nodes:
        if not node.node_class.endswith("K2Node_IfThenElse") or not node["Condition"].links:
            continue

        condition = node["Condition"].links[0].node

        if member_name(condition) != "EqualEqual_IntInt":
            continue

        if condition["B"].default_value != str(SOURCE_CHORNOBYL):
            continue

        if node["then"].links[0].node.node_class.endswith("K2Node_VariableSet"):
            pick_clock = node
        else:
            sun_pick = node

    return pick_clock, sun_pick


def window_chain(start_node, exec_pin: str = "then") -> tuple[dict, list, object]:
    """Follows exec links through a branch's `set WeatherController` commands.

    Returns ({property: value pin}, [properties in send order], the node after the chain).
    """
    values = {}
    order = []
    node = start_node[exec_pin].links[0].node

    while True:
        concat = node["Command"].links[0].node
        prefix = concat["A"].default_value

        if prefix and prefix.startswith("set WeatherController "):
            property_name = prefix.split()[2]
            order.append(property_name)
            to_string = concat["B"].links[0].node
            values[property_name] = to_string["InDouble"].links[0]
            node = node["then"].links[0].node
            continue

        return values, order, node


class PureGraphEvaluator:
    """Evaluates the pure library calls behind a pin, with the clocks and settings fixed to chosen values.

    target_time stands for the TargetTime variable: the clock the tick has just synced to.
    """

    def __init__(self, utc_now: datetime, local_now: datetime | None = None, latitude: float = 51.406,
                 link_sun: bool = True, longitude: float = 0.0, target_time: datetime | None = None) -> None:
        self.utc_now = utc_now.replace(tzinfo=None)
        self.local_now = (local_now or utc_now).replace(tzinfo=None)
        self.target_time = target_time or self.local_now
        self.functions = {
            "UtcNow": lambda: self.utc_now,
            "Now": lambda: self.local_now,
            "TargetTime": lambda: self.target_time,
            "Latitude": lambda: latitude,
            "Longitude": lambda: longitude,
            "LinkSunToSource": lambda: link_sun,
            "GetHour": lambda A: A.hour,
            "Subtract_DateTimeDateTime": lambda A, B: A - B,
            "GetTotalHours": lambda A: A.total_seconds() / 3600.0,
            "NotEqual_DoubleDouble": lambda A, B: A != B,
            "Less_IntInt": lambda A, B: A < B,
            "SelectString": lambda A, B, bPickA: A if bPickA else B,
            "GetYear": lambda A: A.year,
            "GetDayOfYear": lambda A: A.timetuple().tm_yday,
            "GetMonth": lambda A: A.month,
            "GetDay": lambda A: A.day,
            "MakeDateTime": lambda Year, Month, Day, Hour: datetime(Year, Month, Day, Hour),
            "ToUnixTimestamp": lambda Time: int(Time.replace(tzinfo=timezone.utc).timestamp()),
            "Divide_Int64Int64": lambda A, B: A // B,
            "Add_Int64Int64": lambda A, B: A + B,
            "Percent_Int64Int64": lambda A, B: A % B,
            "Conv_Int64ToInt": lambda inInt: inInt,
            "Conv_IntToDouble": lambda InInt: float(InInt),
            "MakeTimespan": lambda Days=0, Hours=0: timedelta(days=Days, hours=Hours),
            "Subtract_DateTimeTimespan": lambda A, B: A - B,
            "Add_DateTimeTimespan": lambda A, B: A + B,
            "GreaterEqual_DateTimeDateTime": lambda A, B: A >= B,
            "Less_DateTimeDateTime": lambda A, B: A < B,
            "BooleanAND": lambda A, B: A and B,
            "SelectInt": lambda A, B, bPickA: A if bPickA else B,
            "SelectFloat": lambda A, B, bPickA: A if bPickA else B,
            "Add_DoubleDouble": lambda A, B: A + B,
            "Subtract_DoubleDouble": lambda A, B: A - B,
            "Multiply_DoubleDouble": lambda A, B: A * B,
            "Divide_DoubleDouble": lambda A, B: A / B,
            "DegSin": lambda A: math.sin(math.radians(A)),
            "DegCos": lambda A: math.cos(math.radians(A)),
            "DegAcos": lambda A: math.degrees(math.acos(A)),
            "FClamp": lambda Value, Min, Max: max(Min, min(Max, Value)),
            "Round": lambda A: int(math.floor(A + 0.5)),
            "Greater_IntInt": lambda A, B: A > B,
            "Multiply_IntInt": lambda A, B: A * B,
            "Add_IntInt": lambda A, B: A + B,
            "Conv_IntToString": lambda inInt: str(inInt),
            "Concat_StrStr": lambda A, B: f"{A}{B}",
            "PaletteSetTable": lambda: build_catalog()[1],
            "GetSubstring": lambda SourceString, StartIndex, Length: SourceString[StartIndex:StartIndex + Length],
        }

    def value(self, pin):
        if pin.links:
            return self.output(pin.links[0])

        if pin.default_value is None:
            return 0

        try:
            return int(pin.default_value)
        except ValueError:
            pass

        try:
            return float(pin.default_value)
        except ValueError:
            return pin.default_value

    def output(self, pin):
        node = pin.node
        inputs = {name: self.value(node_pin) for name, node_pin in node.pins.items() if not node_pin.is_output}
        return self.functions[member_name(node)](**inputs)


class KyivTimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()
        kyiv_sets = [
            node for node in calls(self.graph, "TargetTime")
            if node.node_class.endswith("K2Node_VariableSet") and node["TargetTime"].links
            and member_name(node["TargetTime"].links[0].node) == "Add_DateTimeTimespan"
        ]
        self.assertEqual(len(kyiv_sets), 1)
        self.kyiv_time = kyiv_sets[0]["TargetTime"].links[0]

    def kyiv_at(self, utc_now: datetime) -> datetime:
        return PureGraphEvaluator(utc_now).output(self.kyiv_time)

    def assert_offset(self, utc_now: datetime, hours: int) -> None:
        self.assertEqual(self.kyiv_at(utc_now), utc_now + timedelta(hours=hours), utc_now)

    def test_winter_is_utc_plus_two(self) -> None:
        self.assert_offset(datetime(2026, 12, 8, 20, 15, 30), 2)
        self.assert_offset(datetime(2027, 1, 1, 0, 0, 0), 2)

    def test_summer_is_utc_plus_three(self) -> None:
        self.assert_offset(datetime(2026, 7, 1, 12, 0, 0), 3)

    def test_switches_at_one_utc_on_last_sundays(self) -> None:
        # 2026: March 29 and October 25. 2027: March 28 and October 31 (the 31st itself is a Sunday).
        for start, end in ((datetime(2026, 3, 29, 1), datetime(2026, 10, 25, 1)),
                           (datetime(2027, 3, 28, 1), datetime(2027, 10, 31, 1))):
            self.assert_offset(start - timedelta(seconds=1), 2)
            self.assert_offset(start, 3)
            self.assert_offset(end - timedelta(seconds=1), 3)
            self.assert_offset(end, 2)


# Sunrise/sunset etc. for Pripyat (51.406 N, 30.057 E) from the USNO oneday API, as decimal
# local-clock hours. Dec 13 is UTC+2; Sep 16 is UTC+3 (Kyiv summer time).
USNO_DEC_13_2026 = {
    "StartSunRiseTime": 7 + 17 / 60,   # civil dawn 07:17
    "EndSunRiseTime": 7 + 56 / 60,     # sunrise 07:56
    "StartSunSetTime": 15 + 51 / 60,   # sunset 15:51
    "EndSunSetTime": 16 + 31 / 60,     # civil dusk 16:31
}
USNO_SEP_16_2026 = {
    "StartSunRiseTime": 6 + 3 / 60,    # civil dawn 06:03
    "EndSunRiseTime": 6 + 36 / 60,     # sunrise 06:36
    "StartSunSetTime": 19 + 12 / 60,   # sunset 19:12
    "EndSunSetTime": 19 + 46 / 60,     # civil dusk 19:46
}


class SunWindowTests(unittest.TestCase):
    # The declination/equation-of-time approximations sit within ~4 minutes of USNO values.
    TOLERANCE_HOURS = 0.08

    def setUp(self) -> None:
        self.graph = build_graph()
        _, sun_pick = chornobyl_branches(self.graph)
        self.kyiv_windows, self.kyiv_order, self.kyiv_tail = window_chain(sun_pick, "then")
        self.local_windows, self.local_order, self.local_tail = window_chain(sun_pick, "else")

    def assert_windows(self, windows: dict, evaluator: PureGraphEvaluator, expected: dict) -> None:
        for property_name, expected_hours in expected.items():
            actual_hours = evaluator.output(windows[property_name])
            self.assertAlmostEqual(
                actual_hours, expected_hours, delta=self.TOLERANCE_HOURS,
                msg=f"{property_name}: {actual_hours:.3f} vs USNO {expected_hours:.3f}",
            )

    def test_chornobyl_winter_matches_usno(self) -> None:
        self.assert_windows(self.kyiv_windows, PureGraphEvaluator(datetime(2026, 12, 13, 10, 0)), USNO_DEC_13_2026)

    def test_chornobyl_summer_matches_usno(self) -> None:
        self.assert_windows(self.kyiv_windows, PureGraphEvaluator(datetime(2026, 9, 16, 10, 0)), USNO_SEP_16_2026)

    def test_local_default_latitude_matches_the_zone(self) -> None:
        evaluator = PureGraphEvaluator(datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0))
        self.assert_windows(self.local_windows, evaluator, USNO_DEC_13_2026)

    def test_local_latitude_setting_shortens_the_southern_day(self) -> None:
        zone = PureGraphEvaluator(datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0))
        south = PureGraphEvaluator(
            datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0), latitude=33.45
        )
        self.assertGreater(
            south.output(self.local_windows["StartSunSetTime"]),
            zone.output(self.local_windows["StartSunSetTime"]) + 0.5,
        )

    def test_polar_winter_collapses_the_windows_to_noon(self) -> None:
        evaluator = PureGraphEvaluator(
            datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0), latitude=89.0
        )
        hours = [evaluator.output(self.local_windows[name]) for name in SUN_WINDOW_PROPERTIES]

        for value in hours:
            self.assertAlmostEqual(value, hours[0], delta=0.02)

        self.assertTrue(11.0 < hours[0] < 13.0)

    def test_out_of_range_latitude_is_clamped(self) -> None:
        at_limit = PureGraphEvaluator(
            datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0), latitude=89.0
        )
        beyond_pole = PureGraphEvaluator(
            datetime(2026, 12, 13, 10, 0), local_now=datetime(2026, 12, 13, 18, 0), latitude=120.0
        )
        self.assertEqual(
            beyond_pole.output(self.local_windows["StartSunSetTime"]),
            at_limit.output(self.local_windows["StartSunSetTime"]),
        )

    def test_linked_chornobyl_ignores_the_latitude_setting(self) -> None:
        linked = PureGraphEvaluator(datetime(2026, 12, 13, 10, 0), latitude=33.45)
        self.assert_windows(self.kyiv_windows, linked, USNO_DEC_13_2026)

    def test_unlinked_chornobyl_follows_the_latitude_setting(self) -> None:
        linked = PureGraphEvaluator(datetime(2026, 12, 13, 10, 0), latitude=33.45)
        unlinked = PureGraphEvaluator(datetime(2026, 12, 13, 10, 0), latitude=33.45, link_sun=False)
        self.assertGreater(
            unlinked.output(self.kyiv_windows["StartSunSetTime"]),
            linked.output(self.kyiv_windows["StartSunSetTime"]) + 0.5,
        )

    def test_both_branches_send_the_windows_then_converge_on_applied_source(self) -> None:
        self.assertEqual(self.kyiv_order, SUN_WINDOW_PROPERTIES)
        self.assertEqual(self.local_order, SUN_WINDOW_PROPERTIES)

        def command_text(tail, evaluator) -> str:
            return evaluator.output(tail["Command"].links[0])

        # After the four windows, each branch sends its period's curve command, then both
        # converge on the shared AppliedSource bookkeeping.
        december = datetime(2026, 12, 13, 10, 0)

        def expected(index: int, month: int = 12, shift: int = SUN_SHIFT_ZERO_BUCKET) -> str:
            name = f"Sun_{index}_{month}_1_{shift}"
            return f"{SET_SUN_CURVE_COMMAND} {SUN_CURVE_FOLDER}/{name}.{name}"

        linked = PureGraphEvaluator(december, local_now=december, latitude=44.34)
        unlinked = PureGraphEvaluator(december, local_now=december, latitude=44.34, link_sun=False)
        # Chornobyl linked -> the Kyiv/Zone set (0); unlinked -> the 45-degree band (22). Kyiv's
        # winter clock runs on its meridian, so the band curve needs no noon shift.
        self.assertEqual(command_text(self.kyiv_tail, linked), expected(0))
        self.assertEqual(command_text(self.kyiv_tail, unlinked), expected(22))
        # Local always follows the latitude band; with no Longitude set, at the zero shift.
        self.assertEqual(command_text(self.local_tail, linked), expected(22))
        # Kyiv summer time moves solar noon an hour: six 10-minute buckets on the band curve,
        # while the Kyiv set keeps its zero bucket because that shift is baked into it.
        july = datetime(2026, 7, 1, 10, 0)
        summer_linked = PureGraphEvaluator(july, latitude=44.34)
        summer_unlinked = PureGraphEvaluator(july, latitude=44.34, link_sun=False)
        self.assertEqual(command_text(self.kyiv_tail, summer_linked), expected(0, 7))
        self.assertEqual(command_text(self.kyiv_tail, summer_unlinked), expected(22, 7, SUN_SHIFT_ZERO_BUCKET + 6))

        # Each curve command leads into its palette loop; both loops finish on the bookkeeping.
        applied = self.kyiv_tail["then"].links[0].node["Completed"].links[0].node
        self.assertIs(applied, self.local_tail["then"].links[0].node["Completed"].links[0].node)
        self.assertIn("AppliedSource", applied.pins)
        self.assertFalse(applied["then"].links)

    def test_clock_sync_runs_every_tick_and_sun_commands_on_the_gate(self) -> None:
        kyiv_set, local_set = target_time_sets(self.graph)
        set_weather = kyiv_set["then"].links[0].node
        # Both per-tick clock branches feed one XSetWeatherTime, which is NOT behind the gate...
        self.assertIs(set_weather, local_set["then"].links[0].node)
        self.assertEqual(member_name(set_weather), "ExecuteConsoleCommand")
        # ...and leads into the once-a-second gate that owns the window/curve chains.
        gate = set_weather["then"].links[0].node
        self.assertTrue(gate.node_class.endswith("K2Node_IfThenElse"))
        self.assertEqual(member_name(gate["Condition"].links[0].node), "BooleanOR")


class SourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()
        self.commands = calls(self.graph, "ExecuteConsoleCommand")

    def test_game_source_restores_vanilla_speed_and_windows_once(self) -> None:
        vanilla = [node for node in self.commands if node["Command"].default_value == f"XSetTimeSpeed {VANILLA_TIME_SPEED}"]
        game_restore = next(
            node for node in vanilla
            if member_name(node["then"].links[0].node) == "ExecuteConsoleCommand"
        )
        once_check = game_restore["execute"].links[0].node
        game_branch = once_check["execute"].links[0].node
        self.assertEqual(game_restore["execute"].links[0].name, "then")
        self.assertEqual(member_name(game_branch["Condition"].links[0].node), "EqualEqual_IntInt")
        self.assertEqual(game_branch["Condition"].links[0].node["B"].default_value, str(SOURCE_GAME))

        node = game_restore

        for property_name in SUN_WINDOW_PROPERTIES:
            node = node["then"].links[0].node
            self.assertEqual(
                node["Command"].default_value,
                f"set WeatherController {property_name} {VANILLA_SUN_WINDOWS[property_name]}",
            )

        node = node["then"].links[0].node
        self.assertEqual(node["Command"].default_value, f"{SET_SUN_CURVE_COMMAND} {VANILLA_SUN_CURVE_PATH}")
        applied = node["then"].links[0].node["Completed"].links[0].node
        self.assertEqual(applied["AppliedSource"].default_value, str(SOURCE_GAME))
        self.assertFalse(applied["then"].links)

    def test_sync_sets_only_weather_clock_without_resetting_gameplay_time(self) -> None:
        dynamic_commands = [node for node in self.commands if node["Command"].links]
        # One XSetWeatherTime; four window commands, one curve command and one palette command
        # per clock branch; and the Game source's palette restore.
        self.assertEqual(len(dynamic_commands), 14)

        def flatten(pin) -> list[str]:
            if not pin.links:
                return [pin.default_value]

            node = pin.links[0].node

            if member_name(node) == "Concat_StrStr":
                return flatten(node["A"]) + flatten(node["B"])

            if member_name(node) == "Replace":
                return ["Replace"]

            return [member_name(node["inInt"].links[0].node)]

        set_weather = next(
            node for node in dynamic_commands
            if flatten(node["Command"])[0] == "XSetWeatherTime "
        )
        # Fed every tick by both TargetTime branches, never by the one-second gate.
        self.assertEqual(len(set_weather["execute"].links), 2)

        for source in set_weather["execute"].links:
            self.assertIn("TargetTime", source.node.pins)

        self.assertEqual(
            flatten(set_weather["Command"]),
            ["XSetWeatherTime ", "GetHour", " ", "GetMinute", " ", "GetSecond"],
        )
        self.assertNotIn("XSetGameTime", self.graph.render())
        literal_commands = sorted(node["Command"].default_value for node in self.commands if not node["Command"].links)
        expected_literals = sorted(
            [f"XSetTimeSpeed {VANILLA_TIME_SPEED}"] * 2
            + [f"set WeatherController {name} {VANILLA_SUN_WINDOWS[name]}" for name in SUN_WINDOW_PROPERTIES]
            + [f"{SET_SUN_CURVE_COMMAND} {VANILLA_SUN_CURVE_PATH}"]
        )
        self.assertEqual(literal_commands, expected_literals)

    def test_periodic_sync_becomes_due_after_one_second(self) -> None:
        comparison = next(
            node for node in calls(self.graph, "GreaterEqual_DoubleDouble")
            if node["A"].links and member_name(node["A"].links[0].node) == "SyncTimer"
        )
        self.assertIn("SyncTimer", comparison["A"].links[0].node.pins)
        threshold = float(comparison["B"].default_value)
        self.assertFalse(0.99 >= threshold)
        self.assertTrue(1.0 >= threshold)
        self.assertTrue(1.01 >= threshold)

    def test_speed_commands_only_restore_normal_speed_on_source_changes(self) -> None:
        speed_commands = [
            node for node in self.commands
            if not node["Command"].links and node["Command"].default_value.startswith(SET_TIME_SPEED_COMMAND)
        ]
        self.assertEqual(len(speed_commands), 2)

        for command in speed_commands:
            self.assertEqual(command["Command"].default_value, f"XSetTimeSpeed {VANILLA_TIME_SPEED}")
            guard = command["execute"].links[0]
            self.assertEqual(guard.name, "then")
            comparison = guard.node["Condition"].links[0].node
            self.assertEqual(member_name(comparison), "NotEqual_IntInt")
            self.assertIn("AppliedSource", comparison["A"].links[0].node.pins)

        sync_restore = next(
            node for node in speed_commands
            if node["then"].links[0].node.pins.get("SyncTimer") is not None
        )
        guard = sync_restore["execute"].links[0].node
        comparison = guard["Condition"].links[0].node
        self.assertIn("TimeSource", comparison["B"].links[0].node.pins)
        self.assertIs(guard["else"].links[0].node, sync_restore["then"].links[0].node)

    def test_chornobyl_choice_picks_kyiv_time(self) -> None:
        pick_clock, _ = chornobyl_branches(self.graph)
        kyiv_set = pick_clock["then"].links[0].node
        local_set = pick_clock["else"].links[0].node
        self.assertEqual(member_name(kyiv_set["TargetTime"].links[0].node), "Add_DateTimeTimespan")
        self.assertEqual(member_name(local_set["TargetTime"].links[0].node), "Now")


class PaletteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()
        _, sun_pick = chornobyl_branches(self.graph)
        _, _, self.kyiv_tail = window_chain(sun_pick, "then")
        _, _, self.local_tail = window_chain(sun_pick, "else")

    def replace_node(self, curve_command):
        """The Replace feeding the palette loop that follows a sun-curve command."""
        loop = curve_command["then"].links[0].node
        self.assertIn("PaletteCommands", loop["Array"].links[0].node.pins)
        send = loop["LoopBody"].links[0].node
        self.assertEqual(member_name(send), "ExecuteConsoleCommand")
        replace = send["Command"].links[0].node
        self.assertEqual(member_name(replace), "Replace")
        self.assertIs(replace["SourceString"].links[0], loop["Array Element"])
        self.assertEqual(replace["From"].default_value, PALETTE_ROOT_TOKEN)
        return replace

    def assert_set(self, curve_command, windows: dict, evaluator: PureGraphEvaluator, is_morning: bool) -> None:
        """The folder sent is the set for this half of the day, from the same windows the tick sends."""
        dawn, sunrise, sunset, dusk = (evaluator.output(windows[name]) for name in SUN_WINDOW_PROPERTIES)
        daylight, twilight = (12.0 - sunrise, sunrise - dawn) if is_morning else (sunset - 12.0, dusk - sunset)
        offset = table_offset(day_bucket(daylight), twilight_bucket(twilight))
        folder = evaluator.output(self.replace_node(curve_command)["To"].links[0])
        self.assertEqual(folder, set_folder(build_catalog()[1][offset:offset + 3]))

    def test_morning_and_evening_use_the_sets_matching_their_own_windows(self) -> None:
        _, sun_pick = chornobyl_branches(self.graph)
        kyiv_windows, _, _ = window_chain(sun_pick, "then")
        local_windows, _, _ = window_chain(sun_pick, "else")
        morning = datetime(2026, 12, 13, 10, 0)
        evening = datetime(2026, 12, 13, 15, 0)

        for moment, is_morning in ((morning, True), (evening, False)):
            evaluator = PureGraphEvaluator(moment, local_now=moment, latitude=44.34)
            self.assert_set(self.local_tail, local_windows, evaluator, is_morning)
            self.assert_set(self.kyiv_tail, kyiv_windows, evaluator, is_morning)

    def test_longitude_puts_local_on_true_solar_time_through_daylight_saving(self) -> None:
        _, sun_pick = chornobyl_branches(self.graph)
        local_windows, _, _ = window_chain(sun_pick, "else")

        def local_sky(local_now: datetime, utc_offset_hours: int, longitude: float):
            evaluator = PureGraphEvaluator(
                local_now - timedelta(hours=utc_offset_hours), local_now=local_now, latitude=44.34, longitude=longitude
            )
            return evaluator, evaluator.output(self.local_tail["Command"].links[0]).rsplit(".", 1)[-1]

        # 106.9 W on Mountain time: solar noon runs 0.127 h late in winter, 1.127 h late on MDT.
        july = datetime(2026, 7, 1, 15, 0)
        unset, unset_curve = local_sky(july, -6, 0.0)
        summer, summer_curve = local_sky(july, -6, -106.9)
        winter, winter_curve = local_sky(datetime(2026, 12, 15, 15, 0), -7, -106.9)
        self.assertEqual(unset_curve, f"Sun_22_7_1_{SUN_SHIFT_ZERO_BUCKET}")
        self.assertEqual(summer_curve, f"Sun_22_7_1_{SUN_SHIFT_ZERO_BUCKET + 7}")
        self.assertEqual(winter_curve, f"Sun_22_12_1_{SUN_SHIFT_ZERO_BUCKET + 1}")
        # Real sunset there on 1 July is about 20:55 MDT; with no longitude it lands an hour early.
        self.assertAlmostEqual(unset.output(local_windows["StartSunSetTime"]), 19.8, delta=0.05)
        self.assertAlmostEqual(summer.output(local_windows["StartSunSetTime"]), 20.92, delta=0.05)
        self.assertAlmostEqual(winter.output(local_windows["StartSunSetTime"]), 16.5, delta=0.05)
        # The long evening and the short morning each get the set that fits them.
        self.assert_set(self.local_tail, local_windows, summer, is_morning=False)
        morning = PureGraphEvaluator(
            datetime(2026, 7, 1, 15, 0), local_now=datetime(2026, 7, 1, 9, 0), latitude=44.34, longitude=-106.9
        )
        self.assert_set(self.local_tail, local_windows, morning, is_morning=True)
        self.assertNotEqual(
            morning.output(self.replace_node(self.local_tail)["To"].links[0]),
            summer.output(self.replace_node(self.local_tail)["To"].links[0]),
        )

    def test_a_noon_shift_outside_the_baked_range_is_clamped(self) -> None:
        # UTC+8 at 75 E: solar noon three hours late; the curves stop at +2.5 h.
        moment = datetime(2026, 12, 13, 15, 0)
        evaluator = PureGraphEvaluator(moment - timedelta(hours=8), local_now=moment, latitude=44.34, longitude=75.0)
        curve = evaluator.output(self.local_tail["Command"].links[0]).rsplit(".", 1)[-1]
        self.assertEqual(curve, "Sun_22_12_1_21")

    def test_game_source_restores_the_vanilla_palette_curves(self) -> None:
        vanilla_curve = next(
            node for node in calls(self.graph, "ExecuteConsoleCommand")
            if node["Command"].default_value == f"{SET_SUN_CURVE_COMMAND} {VANILLA_SUN_CURVE_PATH}"
        )
        self.assertEqual(self.replace_node(vanilla_curve)["To"].default_value, VANILLA_PALETTE_FOLDER)


if __name__ == "__main__":
    unittest.main()
