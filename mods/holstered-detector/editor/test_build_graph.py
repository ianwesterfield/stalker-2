import unittest
from typing import ClassVar

from blueprint_spec import GRAPH_REVISION, OPTIONS_CLASS, OPTIONS_REVISION, SETTINGS
from build_graph import build_graph, build_options_graph


def calls(graph, function_name: str) -> list:
    return [
        node for node in graph.nodes
        if any(f'MemberName="{function_name}"' in text for text in node.properties)
    ]


def evaluate(pin, options_values: dict[str, float]) -> float | bool:
    """The value a pure chain of reads, FClamp, Round and >= gives for the options widget's values."""
    node = pin.node
    text = " ".join(node.properties)

    def argument(name: str) -> float:
        links = node[name].links
        return evaluate(links[0], options_values) if links else float(node[name].default_value)

    if node.node_class.endswith("K2Node_VariableGet") and OPTIONS_CLASS.split(".")[0] in text:
        return options_values[pin.name]

    if 'MemberName="FClamp"' in text:
        return min(max(argument("Value"), argument("Min")), argument("Max"))

    if 'MemberName="Round"' in text:
        return round(argument("A"))

    if 'MemberName="GreaterEqual_DoubleDouble"' in text:
        return argument("A") >= argument("B")

    raise AssertionError(f"unexpected node in the settings refresh: {text}")


class DetectorToggleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()
        self.toggle_calls = [
            node for node in self.graph.nodes
            if any('MemberName="EquipDetector"' in property_text for property_text in node.properties)
        ]

    def test_holstered_press_draws_with_the_same_enabled_key_as_stow(self) -> None:
        self.assertEqual(len(self.toggle_calls), 2)
        stow_call, draw_call = self.toggle_calls
        draw_branch = draw_call["execute"].links[0].node
        stow_branch = stow_call["execute"].links[0].node

        while stow_branch.node_class.endswith("K2Node_VariableSet"):
            stow_branch = stow_branch["execute"].links[0].node

        condition = draw_branch["Condition"].links[0]
        self.assertIs(condition, stow_branch["Condition"].links[0])
        self.assertTrue(any('MemberName="BooleanAND"' in text for text in condition.node.properties))
        enabled, key_pressed = (condition.node[name].links[0] for name in ("A", "B"))
        self.assertEqual(enabled.name, "Enabled")
        self.assertTrue(any('MemberName="WasInputKeyJustPressed"' in text for text in key_pressed.node.properties))

    def test_first_holstered_frame_only_decides_leave_open_state(self) -> None:
        self.assertEqual(len(self.toggle_calls), 2)
        draw_branch = self.toggle_calls[1]["execute"].links[0].node
        transition_output = draw_branch["execute"].links[0]
        self.assertEqual(transition_output.name, "else")
        transition = transition_output.node
        self.assertEqual(transition["Condition"].links[0].name, "WasInHands")
        leave_open = transition["then"].links[0].node
        self.assertIn("IsLeftOpen", leave_open.pins)
        request_reset = leave_open["then"].links[0].node
        self.assertEqual(request_reset["IsStowRequested"].default_value, "false")
        self.assertFalse(request_reset["then"].links)

    def test_drawing_does_not_create_a_leave_open_stow_request(self) -> None:
        self.assertEqual(len(self.toggle_calls), 2)
        draw_call = self.toggle_calls[1]
        self.assertEqual(draw_call["execute"].links[0].name, "then")
        self.assertTrue(draw_call["execute"].links[0].node.node_class.endswith("K2Node_IfThenElse"))
        self.assertFalse(draw_call["then"].links)


class SaveHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()

    def event(self, event_name: str):
        return next(
            node for node in self.graph.nodes
            if any(f'MemberName="{event_name}"' in text for text in node.properties)
        )

    def test_save_stores_sid_only_while_holstered_open(self) -> None:
        wrap = self.event("OnSaveDataRequested")["then"].links[0].node
        self.assertTrue(wrap.node_class.endswith("K2Node_InstancedStruct"))
        self.assertTrue(any('MemberName="SetDataForSave"' in text for text in wrap["then"].links[0].node.properties))
        saved_path = wrap["Value"].links[0].node["Path"].links[0].node
        self.assertEqual(saved_path["A"].links[0].name, "EquippedSid")
        self.assertEqual(saved_path["B"].default_value, "")
        open_and_holstered = saved_path["bPickA"].links[0].node
        self.assertEqual(open_and_holstered["A"].links[0].name, "IsLeftOpen")
        not_in_hands = open_and_holstered["B"].links[0].node
        self.assertEqual(not_in_hands["A"].links[0].name, "WasInHands")

    def test_load_restores_open_state_only_for_a_saved_sid(self) -> None:
        unwrap = self.event("OnSaveDataLoaded")["then"].links[0].node
        self.assertIn("bWantsEnumToExecExpansion=True", unwrap.properties)
        has_sid = unwrap["Valid"].links[0].node
        self.assertFalse(unwrap["NotValid"].links)
        self.assertFalse(has_sid["else"].links)
        restore_sid = has_sid["then"].links[0].node
        self.assertEqual(restore_sid["EquippedSid"].links[0].name, "Path")
        restore_open = restore_sid["then"].links[0].node
        self.assertEqual(restore_open["IsLeftOpen"].default_value, "true")


class BeepIntervalTests(unittest.TestCase):
    def test_interval_shrinks_from_half_second_at_radius_edge_with_proximity(self) -> None:
        graph = build_graph()
        lerp = next(
            node for node in graph.nodes
            if any('MemberName="Lerp"' in text for text in node.properties)
        )
        self.assertEqual(lerp["A"].default_value, "0.5")
        self.assertEqual(lerp["B"].default_value, "0.1")
        self.assertEqual(lerp["Alpha"].links[0].name, "Proximity")
        beep_due = lerp["ReturnValue"].links[0]
        self.assertEqual(beep_due.name, "B")
        self.assertEqual(beep_due.node["A"].links[0].name, "BeepTimer")
        self.assertFalse(any("FrequencyCurve" in text for node in graph.nodes for text in node.properties))


class OptionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()

    def test_created_user_widget_is_cast_before_being_added_or_stored(self) -> None:
        add_to_viewport, = calls(self.graph, "AddToViewport")
        options_value, = add_to_viewport["self"].links
        cast = options_value.node
        created_value, = cast["Object"].links
        stored = add_to_viewport["then"].links[0].node

        self.assertTrue(created_value.node.node_class.endswith("K2Node_CreateWidget"))
        self.assertTrue(cast.node_class.endswith("K2Node_DynamicCast"))
        self.assertEqual(options_value.pin_type, stored["Options"].pin_type)
        self.assertEqual(add_to_viewport["execute"].links, [cast["then"]])
        self.assertEqual(stored["Options"].links, [options_value])

    def test_options_widget_is_kept_before_the_player_pawn_is_needed(self) -> None:
        player_cast = next(node for node in self.graph.nodes if "AsPC" in node.pins)
        options_check = next(
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_IfThenElse") and node["else"].links
            and node["else"].links[0].node.node_class.endswith("K2Node_CreateWidget")
        )
        tick_sequence = player_cast["execute"].links[0]

        self.assertEqual(tick_sequence.name, "then_1")
        self.assertEqual(options_check["execute"].links, [tick_sequence.node["then_0"]])

    def test_each_setting_is_held_within_its_range_whatever_the_settings_file_holds(self) -> None:
        extremes = [
            ({setting["id"]: -1e9 for setting in SETTINGS}, "min"),
            ({setting["id"]: 1e9 for setting in SETTINGS}, "max"),
        ]

        for options_values, limit in extremes:
            for setting in SETTINGS:
                with self.subTest(setting=setting["id"], limit=limit):
                    stored = self.stored_value(setting["id"], options_values)
                    expected = setting[limit] >= 0.5 if isinstance(stored, bool) else setting[limit]
                    self.assertEqual(stored, expected)

    def test_saved_values_convert_to_the_subsystem_types(self) -> None:
        options_values = {"Enabled": 0.0, "LeaveOpenKey": 3.2, "GamepadModifier": 5.0, "BeepVolume": 45.0}
        stored = {setting_id: self.stored_value(setting_id, options_values) for setting_id in options_values}
        self.assertEqual(stored, {"Enabled": False, "LeaveOpenKey": 3, "GamepadModifier": 5, "BeepVolume": 45})

    def test_no_s2mm_reference_is_left_in_either_paste(self) -> None:
        for graph in (self.graph, build_options_graph()):
            self.assertNotIn("S2MM", graph.render())

    def stored_value(self, setting_id: str, options_values: dict[str, float]) -> float | bool:
        setter, = (
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_VariableSet") and setting_id in node.pins
        )
        return evaluate(setter[setting_id].links[0], options_values)


class PasteTests(unittest.TestCase):
    """The Blueprints hold whatever was last pasted, and the pipeline can only read a paste's revision.

    So a generator may not change its graph under the same revision. If this fails after a change
    that was meant: give the graph a new revision in blueprint_spec.py, record its fingerprint
    here (build_graph.py prints it), and paste the graph again.
    """

    PASTED: ClassVar[dict] = {
        "HolsteredDetector graph r5: settings from its own Options tab, held within range": "cee6c4c67d26e59b",
        "Holstered Detector options r1: owns the vanilla Options tab and saved settings": "730b7210873e7c33",
    }

    def test_each_graph_is_the_one_pasted_under_its_revision(self) -> None:
        self.assertEqual(self.PASTED.get(GRAPH_REVISION), build_graph().fingerprint())
        self.assertEqual(self.PASTED.get(OPTIONS_REVISION), build_options_graph().fingerprint())


if __name__ == "__main__":
    unittest.main()
