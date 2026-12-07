import unittest

from build_graph import build_graph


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


if __name__ == "__main__":
    unittest.main()
