import re
import unittest
from datetime import datetime, timedelta, timezone

from blueprint_spec import (
    SET_TIME_SPEED_COMMAND,
    SOURCE_CHORNOBYL,
    SOURCE_GAME,
    VANILLA_TIME_SPEED,
)
from build_graph import build_graph

MEMBER_NAME = re.compile(r'MemberName="([^"]+)"')


def member_name(node) -> str | None:
    for text in node.properties:
        match = MEMBER_NAME.search(text)

        if match:
            return match.group(1)

    return None


def calls(graph, function_name: str) -> list:
    return [node for node in graph.nodes if member_name(node) == function_name]


class PureGraphEvaluator:
    """Evaluates the pure library calls behind a pin, with UtcNow fixed to a chosen instant."""

    def __init__(self, utc_now: datetime) -> None:
        self.utc_now = utc_now.replace(tzinfo=None)
        self.functions = {
            "UtcNow": lambda: self.utc_now,
            "GetYear": lambda A: A.year,
            "MakeDateTime": lambda Year, Month, Day, Hour: datetime(Year, Month, Day, Hour),
            "ToUnixTimestamp": lambda Time: int(Time.replace(tzinfo=timezone.utc).timestamp()),
            "Divide_Int64Int64": lambda A, B: A // B,
            "Add_Int64Int64": lambda A, B: A + B,
            "Percent_Int64Int64": lambda A, B: A % B,
            "Conv_Int64ToInt": lambda inInt: inInt,
            "MakeTimespan": lambda Days=0, Hours=0: timedelta(days=Days, hours=Hours),
            "Subtract_DateTimeTimespan": lambda A, B: A - B,
            "Add_DateTimeTimespan": lambda A, B: A + B,
            "GreaterEqual_DateTimeDateTime": lambda A, B: A >= B,
            "Less_DateTimeDateTime": lambda A, B: A < B,
            "BooleanAND": lambda A, B: A and B,
            "SelectInt": lambda A, B, bPickA: A if bPickA else B,
        }

    def value(self, pin):
        if pin.links:
            return self.output(pin.links[0])

        return int(pin.default_value) if pin.default_value is not None else 0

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


class SourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()
        self.commands = calls(self.graph, "ExecuteConsoleCommand")

    def test_game_source_only_restores_vanilla_speed(self) -> None:
        vanilla = [node for node in self.commands if node["Command"].default_value == f"XSetTimeSpeed {VANILLA_TIME_SPEED}"]
        game_restore = next(
            node for node in vanilla
            if node["then"].links[0].node.pins.get("AppliedSource") is not None
        )
        once_check = game_restore["execute"].links[0].node
        game_branch = once_check["execute"].links[0].node
        self.assertEqual(game_restore["execute"].links[0].name, "then")
        self.assertEqual(member_name(game_branch["Condition"].links[0].node), "EqualEqual_IntInt")
        self.assertEqual(game_branch["Condition"].links[0].node["B"].default_value, str(SOURCE_GAME))
        applied = game_restore["then"].links[0].node
        self.assertEqual(applied["AppliedSource"].default_value, str(SOURCE_GAME))
        self.assertFalse(applied["then"].links)

    def test_sync_sets_only_weather_clock_without_resetting_gameplay_time(self) -> None:
        dynamic_commands = [node for node in self.commands if node["Command"].links]
        self.assertEqual(len(dynamic_commands), 1)
        set_weather, = dynamic_commands
        self.assertEqual(len(set_weather["execute"].links), 2)
        applied = set_weather["then"].links[0].node
        self.assertIn("AppliedSource", applied.pins)
        self.assertFalse(applied["then"].links)

        def flatten(pin) -> list[str]:
            if not pin.links:
                return [pin.default_value]

            node = pin.links[0].node

            if member_name(node) == "Concat_StrStr":
                return flatten(node["A"]) + flatten(node["B"])

            return [member_name(node["inInt"].links[0].node)]

        self.assertEqual(
            flatten(set_weather["Command"]),
            ["XSetWeatherTime ", "GetHour", " ", "GetMinute", " ", "GetSecond"],
        )
        self.assertNotIn("XSetGameTime", self.graph.render())
        literal_commands = [node["Command"].default_value for node in self.commands if not node["Command"].links]
        self.assertEqual(literal_commands, [f"XSetTimeSpeed {VANILLA_TIME_SPEED}"] * 2)

    def test_periodic_sync_becomes_due_after_one_second(self) -> None:
        comparison, = calls(self.graph, "GreaterEqual_DoubleDouble")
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
        chornobyl_branch = next(
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_IfThenElse") and node["Condition"].links
            and node["Condition"].links[0].node.pins.get("B") is not None
            and node["Condition"].links[0].node["B"].default_value == str(SOURCE_CHORNOBYL)
        )
        kyiv_set = chornobyl_branch["then"].links[0].node
        local_set = chornobyl_branch["else"].links[0].node
        self.assertEqual(member_name(kyiv_set["TargetTime"].links[0].node), "Add_DateTimeTimespan")
        self.assertEqual(member_name(local_set["TargetTime"].links[0].node), "Now")


if __name__ == "__main__":
    unittest.main()
