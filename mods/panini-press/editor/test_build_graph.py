import itertools
import math
import re
import unittest
from typing import ClassVar

from blueprint_spec import (
    ANCHOR_ROW_NAME,
    ANCHOR_TAB_NAME,
    BINOCULARS_FADE_AIM,
    BINOCULARS_OFF_AIM,
    BINOCULARS_OFF_AIM_SETTING,
    DISABLED_TEXT,
    DISPLAY_NAME,
    ENABLED,
    ENABLED_SETTING,
    ENABLED_TEXT,
    FADE_SETTINGS,
    FADE_STEPS,
    GRAPH_REVISION,
    HANDS_DISTANCE,
    HANDS_DISTANCE_SETTING,
    HANDS_FOV,
    HANDS_FOV_OFF_BELOW,
    HANDS_FOV_SETTING,
    HEADING_CLASS,
    HEADING_GAP,
    KEYBOARD_HOLD_SECONDS,
    OPTIONS_CLASS,
    OPTIONS_REVISION,
    OPTIONS_Z_ORDER,
    PANEL_DESCRIPTION_NAME,
    PANEL_TITLE_NAME,
    PANINI_CVAR,
    ROW_CLASS,
    ROW_GAP,
    ROW_HIGHLIGHT_TEXTURE,
    ROW_LABEL_NAME,
    ROW_VALUE_NAME,
    SAVE_CLASS,
    SAVE_SLOT,
    SETTINGS,
    SWITCHER_CLASS,
    TAB_CLASS,
    TAB_LINE_NAME,
    TAB_NATIVE_CLASS,
    TAN_FOV_PARAMETER,
    TOGGLE,
    VIEW_FADE_FOV,
    VIEW_FADE_FOV_SETTING,
    VIEW_OFF_FOV,
    VIEW_OFF_FOV_SETTING,
    WEIGHT,
    WEIGHT_SETTING,
    background_variable,
    label_variable,
    row_variable,
    value_text_variable,
)
from build_graph import build_graph
from options_graph import build_options_graph


def calls(graph, name):
    return [
        node for node in graph.nodes
        if any(re.search(rf'MemberName="{re.escape(name)}"', prop) for prop in node.properties)
    ]


class RuntimeGraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_graph()

    def test_the_half_second_check_waits_for_gameplay_and_reads_the_settings_first(self):
        hands_fov, = calls(self.graph, "SetEnableFirstPersonFieldOfView")
        sequence = hands_fov["execute"].links[0].node
        player_cast = sequence["execute"].links[0]
        self.assertEqual(player_cast.name, "then")
        self.assertTrue(any("Stalker2.PC" in prop for prop in player_cast.node.properties))

        # The settings refresh copies every slider from the options widget, once that exists.
        has_options = sequence["then_0"].links[0].node
        self.assertEqual(member(has_options["Condition"].links[0].node), "IsValid")
        node, copied = has_options["then"].links[0].node, {}

        while True:
            name = next(pin for pin in node.pins if pin in {s["id"] for s in SETTINGS})
            source = node[name].links[0].node
            copied[name] = (member(source), any(OPTIONS_CLASS in prop for prop in source.properties))

            if not node["then"].links:
                break

            node = node["then"].links[0].node

        self.assertEqual(copied, {s["id"]: (s["id"], True) for s in SETTINGS})

    def test_options_widget_is_created_once_and_not_only_in_gameplay(self):
        # Options can open on the title screen, where there is no player pawn to gate on.
        tick = next(node for node in self.graph.nodes if node.node_class.endswith("K2Node_Event"))
        exists = tick["then"].links[0].node["then_2"].links[0].node
        self.assertEqual(member(exists["Condition"].links[0].node), "IsValid")
        self.assertFalse(exists["then"].links)

        create = exists["else"].links[0].node
        self.assertTrue(create.node_class.endswith("K2Node_CreateWidget"))
        self.assertEqual(create["Class"].links[0].name, "OptionsClass")
        show = create["then"].links[0].node
        self.assertEqual(member(show), "AddToViewport")
        self.assertEqual(show["ZOrder"].default_value, OPTIONS_Z_ORDER)
        self.assertIs(show["self"].links[0], create["ReturnValue"])
        remember = show["then"].links[0].node
        self.assertIs(remember["Options"].links[0], create["ReturnValue"])


def exec_chain(node, stop=lambda node: False):
    """The nodes reached by following the straight-through exec pin of each node.

    That is "then" for most nodes, "Completed" for a loop, and "then_0" for a one-output
    sequence used to rejoin two branches.
    """
    chain = []

    while node is not None and not stop(node):
        chain.append(node)
        onward = next((node[pin] for pin in ("then", "Completed", "then_0") if pin in node.pins and node[pin].links), None)
        node = onward.links[0].node if onward else None

    return chain


def sanitized(value):
    """Unreal's Conv_DoubleToString: six decimals with trailing zeros trimmed, keeping one."""
    text = f"{value:f}".rstrip("0")
    return text + "0" if text.endswith(".") else text


OPTIONS_PURE = {
    "BooleanOR": lambda p: p["A"] or p["B"],
    "EqualEqual_ObjectObject": lambda p: p["A"] is p["B"],
    "EqualEqual_StrStr": lambda p: p["A"] == p["B"],
    # A fake image's brush is the name of the texture it shows.
    "GetBrushResource": lambda p: p["Brush"],
    "GetObjectName": lambda p: p["Object"],
    "IsHovered": lambda p: p["self"]["hover"],
    "IsValid": lambda p: p["Object"] is not None,
    "Not_PreBool": lambda p: not p["A"],
    "GreaterEqual_DoubleDouble": lambda p: p["A"] >= p["B"],
    "SelectString": lambda p: p["A"] if p["bPickA"] else p["B"],
    "Conv_DoubleToString": lambda p: sanitized(p["InDouble"]),
    "Add_DoubleDouble": lambda p: p["A"] + p["B"],
    "FTrunc": lambda p: int(p["A"]),
    "Conv_IntToString": lambda p: str(p["inInt"]),
}


def evaluate(pin, state):
    """The value a pure chain feeds into a pin, given the widget's variables."""
    if not pin.links:
        text = pin.default_value

        if text is None:
            return None

        try:
            return float(text)
        except ValueError:
            return text

    source = pin.links[0]

    if source.node.node_class.endswith("K2Node_VariableGet"):
        owner = source.node.pins.get("self")
        return evaluate(owner, state)[source.name] if owner else state[source.name]

    inputs = {name: evaluate(p, state) for name, p in source.node.pins.items() if not p.is_output}
    return OPTIONS_PURE[member(source.node)](inputs)


def literal_text(write):
    return write["InText"].links[0].node["InString"]


# What a row's background shows until the game selects the row.
UNSELECTED_TEXTURE = "T_Setting_Element_Background"


def options_tick(graph):
    return next(node for node in graph.nodes if "Tick" in node.properties[0])


def options_frame(graph):
    """The main options widget's per-frame sequence; the panel writer instance takes the other branch."""
    return options_tick(graph)["then"].links[0].node["else"].links[0].node


class OptionsGraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_options_graph()
        self.creates = [node for node in self.graph.nodes if node.node_class.endswith("K2Node_CreateWidget")]
        self.text_writes = calls(self.graph, "SetText")

    def chain_from(self, create):
        """The exec chain that builds one widget, up to where the next widget is created."""
        return exec_chain(create, lambda node: node is not create and node in self.creates)

    def row_chains(self):
        row_creates = [node for node in self.creates if node["Class"].links[0].name == "RowClass"]
        self.assertEqual(len(row_creates), len(SETTINGS))
        return [self.chain_from(create) for create in row_creates]

    def test_each_setting_gets_a_native_row_with_its_range_before_opening(self):
        for setting, chain in zip(SETTINGS, self.row_chains(), strict=True):
            create = chain[0]
            self.assertIn(ROW_CLASS, create["ReturnValue"].pin_type.render())
            written = {
                member(node): node[member(node)].default_value
                for node in chain if node.node_class.endswith("K2Node_VariableSet") and member(node) in ("MinValue", "MaxValue", "Step")
            }
            self.assertEqual(written, {
                "MinValue": str(setting["min"]), "MaxValue": str(setting["max"]), "Step": str(setting["step"]),
            })

            self.assertNotIn("AddChild", {member(node) for node in chain})
            remembered, = [node for node in chain if member(node) == row_variable(setting)]
            self.assertIs(remembered[row_variable(setting)].links[0], create["ReturnValue"])

    def test_a_toggle_value_text_takes_its_labels_style_before_and_after_the_row_is_built(self):
        # The slider row forces its value text to upper case; the label's style is the toggle rows' own.
        toggles = [s for s in SETTINGS if s["format"] == TOGGLE]
        self.assertEqual([s["id"] for s in toggles], [ENABLED])
        copies = [
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_VariableSet") and "TextSettings" in node.pins
        ]
        routes = {}

        for copy in copies:
            source = copy["TextSettings"].links[0].node
            self.assertEqual(member(source), "TextSettings")
            routes[copy["self"].links[0].name] = source["self"].links[0].name

        self.assertEqual(routes, {"StyleTarget": "StyleSource", value_text_variable(toggles[0]): label_variable(toggles[0])})

        for setting, chain in zip(SETTINGS, self.row_chains(), strict=True):
            names = [member(node) for node in chain]
            before_remembering = names[:names.index(row_variable(setting))]
            self.assertEqual("TextSettings" in before_remembering, setting["format"] == TOGGLE, setting["id"])

        # Before the row is built its texts are picked out by owner: the row just created.
        source_store, = [
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_VariableSet") and "StyleSource" in node.pins and node["StyleSource"].links
        ]
        name_check = source_store["execute"].links[0].node
        self.assertEqual(name_check["Condition"].links[0].node["B"].default_value, ROW_LABEL_NAME)
        in_row = name_check["execute"].links[0].node["Condition"].links[0].node
        self.assertTrue(in_row["B"].links[0].node.node_class.endswith("K2Node_CreateWidget"))

    def test_heading_is_titled_and_kept_detached_until_opening(self):
        heading = next(node for node in self.creates if node["Class"].links[0].name == "HeadingClass")
        self.assertIn(HEADING_CLASS, heading["ReturnValue"].pin_type.render())
        _, titled, remembered = self.chain_from(heading)
        self.assertEqual(literal_text(titled).default_value, DISPLAY_NAME)
        self.assertIs(titled["self"].links[0], heading["ReturnValue"])
        self.assertIs(remembered["Heading"].links[0], heading["ReturnValue"])

    def test_detached_rows_are_reused_for_the_same_game_list(self):
        heading = next(node for node in self.creates if node["Class"].links[0].name == "HeadingClass")
        entries = heading["execute"].links
        self.assertEqual([pin.name for pin in entries], ["else", "then"])
        has_list, close_old = (pin.node for pin in entries)
        self.assertEqual(has_list["Condition"].links[0].node["Object"].links[0].name, "RowList")

        self.assertEqual(member(close_old), "CloseModTab")
        previous = close_old["execute"].links[0]
        self.assertEqual(previous.name, "else")
        in_place = previous.node
        self.assertFalse(in_place["then"].links)
        self.assertIs(in_place["execute"].links[0], has_list["then"])
        same = in_place["Condition"].links[0].node
        self.assertEqual(member(same), "EqualEqual_ObjectObject")
        self.assertEqual(same["A"].links[0].name, "RowList")
        list_on_screen = same["B"].links[0].node
        self.assertTrue(list_on_screen.node_class.endswith("K2Node_DynamicCast"))

        # The list is the parent of the page's own first row, and only while that row is on screen.
        native_row = list_on_screen["Object"].links[0].node["self"].links[0]
        anchored = list_on_screen["execute"].links[0].node["Condition"].links[0].node
        named, rendered = anchored["A"].links[0].node, anchored["B"].links[0].node
        self.assertEqual(named["B"].default_value, ANCHOR_ROW_NAME)
        self.assertEqual(member(rendered), "IsRendered")
        self.assertIs(rendered["self"].links[0], native_row)

    def owned_by(self, check):
        """The row variable a branch compares a text widget's owner against, and what names the text."""
        same = check["Condition"].links[0].node
        owner = same["A"].links[0].node
        self.assertEqual(member(owner), "GetOuterObject")
        self.assertEqual(member(owner["Object"].links[0].node), "GetOuterObject")
        node = check

        # Walk back up the row-by-row checks to the branch that tested the text widget's name.
        while member(node["Condition"].links[0].node) != "EqualEqual_StrStr":
            node = node["execute"].links[0].node

        return same["B"].links[0].name, node["Condition"].links[0].node["B"].default_value, node

    def test_each_open_restores_the_labels_after_the_rows_are_reattached(self):
        frame = options_frame(self.graph)
        opening = frame["then_1"].links[0].node
        last_setting = SETTINGS[-1]
        initialized, = [
            node for node in reachable(opening)
            if member(node) == "SetValue" and node["InValue"].links[0].name == last_setting["id"]
        ]
        after_mount = reachable(initialized)
        scan = frame["then_0"].links[0].node
        during_scan = reachable(scan)
        labels = {}

        for write in self.text_writes:
            if member(write["InText"].links[0].node) != "Conv_StringToText":
                continue

            text = literal_text(write).default_value

            if text in {s["label"] for s in SETTINGS} and write["execute"].links[0].name == "then":
                row, text_name, _ = self.owned_by(write["execute"].links[0].node)
                self.assertEqual(text_name, ROW_LABEL_NAME)
                self.assertIn(write, after_mount)
                self.assertNotIn(write, during_scan)
                labels[row] = text

        self.assertEqual(labels, {row_variable(s): s["label"] for s in SETTINGS})

    def test_each_open_remembers_the_background_the_game_highlights_for_each_row(self):
        opening = options_frame(self.graph)["then_1"].links[0].node
        remembered = {}

        for store in reachable(opening):
            variable = member(store)

            if variable not in {background_variable(s) for s in SETTINGS}:
                continue

            # The image is found from the row's own label: the first child of the overlay around the label's box.
            image = store[variable].links[0].node
            self.assertTrue(image.node_class.endswith("K2Node_DynamicCast"))
            first_child = image["Object"].links[0].node
            self.assertEqual((member(first_child), first_child["Index"].default_value), ("GetChildAt", "0"))
            box = first_child["self"].links[0].node["self"].links[0].node
            self.assertEqual(member(box), "GetParent")
            label = box["self"].links[0].node
            labelled = image["execute"].links[0].node

            # The image is remembered right after its row's label is written (a toggle stores the label between).
            while member(labelled) != "SetText":
                labelled = labelled["execute"].links[0].node

            self.assertIs(labelled["self"].links[0].node, label)
            row, text_name, _ = self.owned_by(labelled["execute"].links[0].node)
            self.assertEqual(text_name, ROW_LABEL_NAME)
            remembered[variable] = row

        self.assertEqual(remembered, {background_variable(s): row_variable(s) for s in SETTINGS})

    def test_each_row_value_text_is_remembered_for_the_row_that_owns_it(self):
        remembered = {}

        for setting in SETTINGS:
            store, = [
                node for node in self.graph.nodes
                if node.node_class.endswith("K2Node_VariableSet") and value_text_variable(setting) in node.pins
            ]
            row, text_name, name_check = self.owned_by(store["execute"].links[0].node)
            self.assertEqual(text_name, ROW_VALUE_NAME)
            # A text widget is a label or a value text, never both: this check hangs off the label's "else".
            self.assertEqual(name_check["execute"].links[0].name, "else")
            remembered[value_text_variable(setting)] = row

        self.assertEqual(remembered, {value_text_variable(s): row_variable(s) for s in SETTINGS})

    def shown_text(self, setting, value):
        write, = [
            node for node in self.text_writes if node["self"].links[0].name == value_text_variable(setting)
        ]
        return evaluate(literal_text(write), {setting["id"]: value})

    def test_rows_show_their_own_value_text_because_the_games_row_only_draws_whole_numbers(self):
        self.assertEqual(self.shown_text(ENABLED_SETTING, 1.0), ENABLED_TEXT)
        self.assertEqual(self.shown_text(ENABLED_SETTING, 0.0), DISABLED_TEXT)
        self.assertEqual(self.shown_text(WEIGHT_SETTING, 0.5), "0.5")
        self.assertEqual(self.shown_text(WEIGHT_SETTING, 0.8500000000000001), "0.85")
        self.assertEqual(self.shown_text(HANDS_DISTANCE_SETTING, 1.6), "1.6")
        self.assertEqual(self.shown_text(HANDS_DISTANCE_SETTING, 1.0), "1.0")
        self.assertEqual(self.shown_text(HANDS_FOV_SETTING, 70.0), "70")
        self.assertEqual(self.shown_text(HANDS_FOV_SETTING, 69.99999999), "70")

    def stepped_value(self, setting):
        """The node that snaps a row's raw value to the setting's step."""
        snap, = [
            node for node in calls(self.graph, "GridSnap_Float")
            if node["Location"].links[0].node["self"].links[0].name == row_variable(setting)
        ]
        self.assertEqual(member(snap["Location"].links[0].node), "Value")
        self.assertEqual(float(snap["GridSize"].default_value), setting["step"])
        return snap

    def test_a_changed_row_stores_its_stepped_value_and_marks_the_settings_dirty(self):
        for setting in SETTINGS:
            snap = self.stepped_value(setting)
            store, = [
                node for node in self.graph.nodes
                if node.node_class.endswith("K2Node_VariableSet") and setting["id"] in node.pins
                and "self" not in node.pins and node[setting["id"]].links[0].node is snap
            ]
            self.assertEqual(store["execute"].links[0].name, "else")
            unchanged = store["execute"].links[0].node["Condition"].links[0].node
            self.assertEqual(member(unchanged), "NearlyEqual_FloatFloat")
            self.assertIs(unchanged["A"].links[0].node, snap)
            self.assertEqual(unchanged["B"].links[0].name, setting["id"])
            self.assertEqual(store["then"].links[0].node["IsDirty"].default_value, "true")

    def test_a_row_left_between_steps_by_a_drag_is_moved_onto_the_step(self):
        for setting in SETTINGS:
            snap = self.stepped_value(setting)
            push, = [node for node in calls(self.graph, "SetValue") if node["InValue"].links[0].node is snap]
            self.assertEqual((push["self"].links[0].name, push["bForce"].default_value), (row_variable(setting), "true"))
            self.assertEqual(push["execute"].links[0].name, "else")
            on_step = push["execute"].links[0].node["Condition"].links[0].node
            self.assertIs(on_step["A"].links[0].node, snap["Location"].links[0].node)
            self.assertIs(on_step["B"].links[0].node, snap)

    def test_rows_are_followed_every_frame_but_only_while_the_mod_tab_shows_them(self):
        exists = options_frame(self.graph)["then_2"].links[0].node
        first_row = row_variable(SETTINGS[0])
        # IsRendered ignores the page around the row; without IsTabOpen the game's tabs get the mod's text.
        self.assertTrue({"IsValid", first_row, "IsTabOpen"} <= pure_names(exists["Condition"]))
        on_screen = exists["then"].links[0].node
        rendered = on_screen["Condition"].links[0].node
        self.assertEqual((member(rendered), rendered["self"].links[0].name), ("IsRendered", first_row))
        steps = on_screen["then"].links[0].node
        self.assertEqual(sum(pin.startswith("then_") for pin in steps.pins), len(SETTINGS) + 1)

    def test_the_description_follows_the_row_the_game_draws_as_selected(self):
        frame = options_frame(self.graph)
        exists = frame["then_2"].links[0].node
        on_screen = exists["then"].links[0].node
        follow = on_screen["then"].links[0].node
        selection = follow[f"then_{len(SETTINGS)}"].links[0].node
        rows = [{"hover": False} for _ in SETTINGS]
        backgrounds = [{"Brush": UNSELECTED_TEXTURE} for _ in SETTINGS]
        state = {row_variable(setting): row for setting, row in zip(SETTINGS, rows, strict=True)}
        state.update({background_variable(setting): image for setting, image in zip(SETTINGS, backgrounds, strict=True)})
        state.update(HoveredRow=None, LastHighlightedRow=None, LastPointerRow=None)

        def follow_selection(node):
            while node is not None:
                if "then_3" in node.pins:  # Panel updates start here.
                    return

                if "Condition" in node.pins:
                    onward = "then" if evaluate(node["Condition"], state) else "else"
                elif node.node_class.endswith("K2Node_VariableSet"):
                    variable = member(node)
                    state[variable] = evaluate(node[variable], state)
                    onward = "then"
                elif "then_1" in node.pins:
                    for name, pin in node.pins.items():
                        if name.startswith("then_") and pin.links:
                            follow_selection(pin.links[0].node)
                    return
                else:
                    onward = "then_0"

                links = node[onward].links
                node = links[0].node if links else None

        def game_selects(selected):
            """The game draws one row as selected, or none, however the player chose it."""
            for index, image in enumerate(backgrounds):
                image["Brush"] = ROW_HIGHLIGHT_TEXTURE if index == selected else UNSELECTED_TEXTURE

        def check_description(expected):
            follow_selection(selection)

            setting = SETTINGS[expected]
            self.assertIs(state["HoveredRow"], rows[expected])
            self.assertEqual(state["HoveredTitle"], setting["label"])
            self.assertEqual(state["HoveredDescription"], setting["description"])

        check_description(0)

        # The arrow keys move the game's selection with no pointer over a row and no change of focus.
        game_selects(1)
        check_description(1)
        game_selects(len(rows) - 1)
        check_description(len(rows) - 1)

        # The pointer entering a row still counts while the game's selection stays where it was.
        rows[0]["hover"] = True
        check_description(0)

        # A resting pointer must not mask the arrow keys.
        game_selects(2)
        check_description(2)
        check_description(2)

        # When both change in one tick, the row the game draws wins, and it must not bounce.
        rows[0]["hover"] = False
        rows[1]["hover"] = True
        game_selects(len(rows) - 1)
        check_description(len(rows) - 1)
        check_description(len(rows) - 1)

        # The description stays when the pointer leaves and the game draws no row as selected.
        rows[1]["hover"] = False
        game_selects(None)
        check_description(len(rows) - 1)

    def test_description_refreshes_cached_widgets_even_when_the_selected_row_does_not_change(self):
        caches = {}

        for node in self.graph.nodes:
            variable = member(node)

            pushed_to_writer = "self" in node.pins and node["self"].links

            if variable in ("PanelTitle", "PanelDescription") and "execute" in node.pins and node[variable].links \
                    and not pushed_to_writer:
                guard = node["execute"].links[0].node
                self.assertEqual(pure_names(guard["Condition"]), {"IsValid", variable})
                condition = guard["execute"].links[0].node["Condition"].links[0].node
                caches[variable] = condition["B"].default_value
                snapshot = node["then"].links[0].node
                read = snapshot[f"Previous{variable}"].links[0].node
                self.assertEqual(member(read), "GetText")
                self.assertIs(read["self"].links[0], node[variable].links[0])

        self.assertEqual(caches, {"PanelTitle": PANEL_TITLE_NAME, "PanelDescription": PANEL_DESCRIPTION_NAME})

        retained, = [
            node for node in self.graph.nodes
            if "Condition" in node.pins and pure_names(node["Condition"]) == {"IsValid", "HoveredRow"}
        ]
        parts = retained["then"].links[0].node
        cached = parts["then_0"].links[0].node
        self.assertTrue({"IsValid", "PanelTitle", "PanelDescription"} <= pure_names(cached["Condition"]))
        self.assertFalse(cached["then"].links)
        self.assertEqual(member(cached["else"].links[0].node), "GetAllWidgetsOfClass")

        for index, (target, source) in enumerate((("PanelTitle", "HoveredTitle"), ("PanelDescription", "HoveredDescription")), start=1):
            valid = parts[f"then_{index}"].links[0].node
            self.assertEqual(pure_names(valid["Condition"]), {"IsValid", target})
            write = valid["then"].links[0].node
            self.assertEqual(member(write), "SetText")
            self.assertEqual(write["self"].links[0].name, target)
            self.assertEqual(literal_text(write).links[0].name, source)

    def test_a_panel_writer_inside_the_menu_writes_the_description_last(self):
        tick = options_tick(self.graph)
        is_writer = tick["then"].links[0].node
        self.assertEqual(pure_names(is_writer["Condition"]), {"IsPanelWriter"})

        # The writer only writes the panel, once for each frame the main widget described it.
        describing = is_writer["then"].links[0].node
        self.assertEqual(pure_names(describing["Condition"]), {"IsDescribing"})
        cleared = describing["then"].links[0].node
        self.assertEqual((member(cleared), cleared["IsDescribing"].default_value), ("IsDescribing", "false"))
        writes = [node for node in reachable(cleared) if member(node) == "SetText"]
        self.assertEqual(
            {(write["self"].links[0].name, literal_text(write).links[0].name) for write in writes},
            {("PanelTitle", "HoveredTitle"), ("PanelDescription", "HoveredDescription")},
        )
        self.assertNotIn("GetAllWidgetsOfClass", {member(node) for node in reachable(describing)})

        # After both writes, the panel is measured again so the title outline fits the new title this frame.
        steps = cleared["then"].links[0].node
        last = steps["then_2"].links[0].node
        measure = last["then"].links[0].node
        self.assertEqual(member(measure), "ForceLayoutPrepass")
        panel = measure["self"].links[0].node
        self.assertEqual((member(panel), panel["self"].links[0].name), ("GetParent", "PanelTitle"))
        self.assertIs(last["Condition"].links[0].node["Object"].links[0].node, panel)
        # The main widget makes the writer once and keeps it last in the overlay holding the pages.
        create = next(
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_CreateWidget") and node["Class"].links[0].name == "PanelWriterClass"
        )
        add = next(node for node in reachable(create) if member(node) == "AddChild")
        overlay = add["self"].links[0].node
        self.assertEqual(member(overlay), "GetParent")
        self.assertIn(SWITCHER_CLASS, "".join(overlay["self"].links[0].node.properties))
        self.assertEqual(add["Content"].links[0].name, "PanelWriter")
        aligned = {member(node): node for node in reachable(add) if "Alignment" in (member(node) or "")}
        self.assertEqual(aligned["SetHorizontalAlignment"]["InHorizontalAlignment"].default_value, "HAlign_Fill")
        self.assertEqual(aligned["SetVerticalAlignment"]["InVerticalAlignment"].default_value, "VAlign_Fill")

        pushed = {
            member(node): node for node in reachable(add)
            if node.node_class.endswith("K2Node_VariableSet") and "self" in node.pins and node["self"].links
            and node["self"].links[0].name == "PanelWriter"
        }
        self.assertEqual(set(pushed), {"PanelTitle", "PanelDescription", "HoveredTitle", "HoveredDescription", "IsDescribing"})
        self.assertEqual(pushed["IsDescribing"]["IsDescribing"].default_value, "true")

        for variable in ("PanelTitle", "HoveredDescription"):
            self.assertEqual(pushed[variable][variable].links[0].name, variable)

    def test_values_load_from_the_mods_slot_on_creation(self):
        load, = calls(self.graph, "LoadGameFromSlot")
        self.assertEqual(load["SlotName"].default_value, SAVE_SLOT)
        self.assertTrue(load["execute"].links[0].node.node_class.endswith("K2Node_Event"))
        chain = exec_chain(load)
        self.assertTrue(any(SAVE_CLASS in prop for prop in chain[1].properties))
        loaded = {member(node): member(node[member(node)].links[0].node) for node in chain[2:]}
        self.assertEqual(loaded, {s["id"]: s["id"] for s in SETTINGS})

    def test_saves_every_setting_to_the_mods_slot_only_when_dirty(self):
        save, = calls(self.graph, "SaveGameToSlot")
        self.assertEqual(save["SlotName"].default_value, SAVE_SLOT)
        chain, node = [], save

        while not node.node_class.endswith("K2Node_IfThenElse"):
            node = node["execute"].links[0].node
            chain.append(node)

        self.assertEqual(save["execute"].links[0].name, "then")
        self.assertEqual(chain[-1]["Condition"].links[0].name, "IsDirty")
        self.assertEqual(chain[-2]["IsDirty"].default_value, "false")
        written = {member(n): n[member(n)].links[0].name for n in chain if "self" in n.pins and member(n) in {s["id"] for s in SETTINGS}}
        self.assertEqual(written, {s["id"]: s["id"] for s in SETTINGS})


def custom_event(graph, name):
    event, = [
        node for node in graph.nodes
        if node.node_class.endswith("K2Node_CustomEvent") and f'CustomFunctionName="{name}"' in node.properties
    ]
    return event


def pure_names(pin):
    """Every function and variable a pure chain reads to feed a pin."""
    names = set()

    for source in pin.links:
        names.add(member(source.node) or source.name)

        for input_pin in source.node.pins.values():
            if not input_pin.is_output and input_pin.pin_type.category != "exec":
                names |= pure_names(input_pin)

    return names


def pure_literals(pin):
    """Every unlinked input value a pure chain reads to feed a pin."""
    literals = set()

    for source in pin.links:
        for input_pin in source.node.pins.values():
            if input_pin.is_output or input_pin.pin_type.category == "exec":
                continue

            if input_pin.links:
                literals |= pure_literals(input_pin)
            elif input_pin.default_value is not None:
                literals.add(input_pin.default_value)

    return literals


def visibility_of(write):
    return write["InVisibility"].default_value


class OptionsTabTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_options_graph()

    def test_widget_scans_run_only_while_a_menu_may_be_open_but_saving_always_does(self):
        scans = {member(node) for node in calls(self.graph, "GetAllWidgetsOfClass")}
        self.assertEqual(scans, {"GetAllWidgetsOfClass"})
        gate, = [
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_IfThenElse") and "IsGamePaused" in pure_names(node["Condition"])
        ]
        self.assertTrue({"bShowMouseCursor", "GetPlayerPawn", "Not_PreBool", "BooleanOR"} <= pure_names(gate["Condition"]))
        scan_steps = gate["then"].links[0].node
        # Rows and tab.
        self.assertEqual(len([pin for pin in scan_steps.pins if pin.startswith("then_")]), 2)
        self.assertFalse(gate["else"].links)

        # Saving hangs off the same interval, beside the gate rather than behind it.
        dirty, = [node for node in self.graph.nodes if node.node_class.endswith("K2Node_IfThenElse") and pure_names(node["Condition"]) == {"IsDirty"}]
        self.assertIs(dirty["execute"].links[0].node, gate["execute"].links[0].node)

    def test_the_mods_tab_is_added_once_to_the_strip_on_screen_with_its_name_and_slot(self):
        create, = [node for node in self.graph.nodes if node.node_class.endswith("K2Node_CreateWidget") and node["Class"].links[0].name == "TabClass"]
        self.assertIn(TAB_CLASS, create["ReturnValue"].pin_type.render())
        self.assertEqual([pin.name for pin in create["execute"].links], ["else", "else"])

        chain = exec_chain(create)
        writes = {member(node): node for node in chain if node.node_class.endswith("K2Node_VariableSet")}
        self.assertEqual(pure_names(writes["DisplayText"]["DisplayText"]), {"Conv_StringToText"})
        self.assertEqual(writes["DisplayText"]["DisplayText"].links[0].node["InString"].default_value, DISPLAY_NAME)
        self.assertEqual(writes["bEnableLocalisation"]["bEnableLocalisation"].default_value, "false")
        names = [member(node) for node in chain]
        added = chain[names.index("AddChild")]
        # Its index is the slot it is about to take, after any other mod's tab.
        count = writes["ButtonIndex"]["ButtonIndex"].links[0].node
        self.assertEqual(member(count), "GetChildrenCount")
        self.assertIs(count["self"].links[0].node, added["self"].links[0].node)
        self.assertLess(names.index("ButtonIndex"), names.index("AddChild"))
        # A new tab forgets the old strip's underline, then finds its own.
        self.assertEqual(names[names.index("AddChild") + 1:names.index("AddChild") + 5], ["ModTab", "TabStrip", "TabLine", "GetAllWidgetsOfClass"])
        self.assertFalse(chain[names.index("TabLine")]["TabLine"].links)

        # The strip is the parent of the game's last tab, while that tab is on screen.
        strip = create["execute"].links[0].node["execute"].links[0].node
        anchored = strip["execute"].links[0].node
        self.assertIn(ANCHOR_TAB_NAME, pure_literals(anchored["Condition"]))
        self.assertIn("IsRendered", pure_names(anchored["Condition"]))

    def test_the_mods_tab_wears_the_game_tabs_style_before_it_is_built(self):
        create, = [node for node in self.graph.nodes if node.node_class.endswith("K2Node_CreateWidget") and node["Class"].links[0].name == "TabClass"]
        chain = exec_chain(create)
        names = [member(node) for node in chain]

        for property_name in ("SetStyleIdHover", "SetStyleIdUnHover", "bEnableSelectAnimation"):
            write = chain[names.index(property_name)]
            self.assertLess(names.index(property_name), names.index("AddChild"))
            self.assertIs(write["self"].links[0].node, create)
            source = write[property_name].links[0].node
            self.assertEqual(member(source), property_name)
            anchor = source["self"].links[0].node
            self.assertTrue(any(TAB_NATIVE_CLASS in prop for prop in anchor.properties))
            self.assertEqual(anchor["Object"].links[0].name, "Array Element")

    def test_the_mods_underline_is_found_beside_its_own_label(self):
        found, = [node for node in calls(self.graph, "TabLine") if node.node_class.endswith("K2Node_VariableSet") and node["TabLine"].links]
        is_line = found["execute"].links[0].node
        self.assertIn(TAB_LINE_NAME, pure_literals(is_line["Condition"]))
        parts = is_line["execute"].links[0].node
        loop_input, = [pin for pin in parts.pins.values() if not pin.is_output and pin.pin_type.category == "exec"]
        is_mod_label = loop_input.links[0].node
        self.assertTrue({"ModTab", "GetOuterObject", "EqualEqual_ObjectObject"} <= pure_names(is_mod_label["Condition"]))
        self.assertIn("ButtonText", pure_literals(is_mod_label["Condition"]))

    def test_no_tab_underline_is_ever_written(self):
        # Its visibility is the only record of which tab native code has selected, for every mod.
        self.assertFalse(calls(self.graph, "SetRenderOpacity"))

        for write in calls(self.graph, "SetVisibility"):
            self.assertNotIn("TabLine", pure_names(write["self"]))
            self.assertNotIn(TAB_LINE_NAME, pure_literals(write["self"]))

    def test_the_tab_follows_native_selection_opening_a_frame_late_and_closing_at_once(self):
        self.assertFalse(calls(self.graph, "WasInputKeyJustPressed"))
        self.assertFalse([node for node in self.graph.nodes if node.node_class.endswith("K2Node_AssignDelegate")])
        follow = options_frame(self.graph)["then_1"].links[0].node
        checked = follow["then_0"].links[0].node
        self.assertTrue({"IsValid", "ModTab", "TabLine"} <= pure_names(checked["Condition"]))
        is_open = checked["then"].links[0].node
        self.assertEqual(pure_names(is_open["Condition"]), {"IsTabOpen"})

        still_selected = is_open["then"].links[0].node
        self.assertTrue({"IsRendered", "IsVisible", "ModTab", "TabLine"} <= pure_names(still_selected["Condition"]))
        self.assertFalse(still_selected["then"].links)
        released = still_selected["else"].links[0].node
        self.assertEqual(released["KeyboardHoldSeconds"].default_value, "0.0")
        self.assertEqual(member(released["then"].links[0].node), "CloseModTab")
        # A tab that went away while open closes as well.
        lost = checked["else"].links[0].node
        self.assertEqual(pure_names(lost["Condition"]), {"IsTabOpen"})
        self.assertIs(lost["then"].links[0].node, released)
        self.assertFalse(lost["else"].links)

        # Opening waits for a second frame of selection, so another mod's tab has closed first.
        settled = is_open["else"].links[0].node
        self.assertTrue({"IsVisible", "TabLine", "WasTabSelected"} <= pure_names(settled["Condition"]))
        self.assertFalse(settled["else"].links)
        opening = reachable(settled["then"].links[0].node)
        self.assertTrue({"SetActiveWidget", "IsTabOpen"} <= {member(node) for node in opening})
        holds = [node for node in opening if member(node) == "KeyboardHoldSeconds"]
        self.assertEqual([node["KeyboardHoldSeconds"].default_value for node in holds], [str(KEYBOARD_HOLD_SECONDS)])

        # Then every frame remembers the selection for the next.
        remember = follow["then_1"].links[0].node
        self.assertTrue({"ModTab", "TabLine"} <= pure_names(remember["Condition"]))
        self.assertTrue({"IsVisible", "TabLine"} <= pure_names(remember["then"].links[0].node["WasTabSelected"]))
        self.assertEqual(remember["else"].links[0].node["WasTabSelected"].default_value, "false")

    def test_native_bounce_to_accessibility_after_opening_restores_the_mods_page_and_focus(self):
        holds = [
            node for node in self.graph.nodes if node.node_class.endswith("K2Node_IfThenElse")
            and "Greater_DoubleDouble" in pure_names(node["Condition"])
        ]
        restore, = [hold for hold in holds if hold["then"].links and "Subtract_DoubleDouble" in pure_names(hold["then"].links[0].node["KeyboardHoldSeconds"])]
        names = {member(node) for node in reachable(restore)}
        self.assertTrue({
            "SetActiveWidget", "SetUserFocus", "SetKeyboardFocus",
        } <= names)
        self.assertNotIn("CloseModTab", names)

        # During the hold, leave a hovered row or one with a focused child alone.
        refocus, = [
            node for node in reachable(restore) if node.node_class.endswith("K2Node_IfThenElse")
            and "HasKeyboardFocus" in pure_names(node["Condition"])
        ]
        focus_calls = {member(node) for node in reachable(refocus["then"].links[0].node)}
        self.assertTrue({"SetUserFocus", "SetKeyboardFocus"} <= focus_calls)
        self.assertTrue({"HasFocusedDescendants", "IsHovered"} <= pure_names(refocus["Condition"]))
        # Focus native code put back on another row is overridden; only the pointer is respected.
        condition = refocus["Condition"].links[0].node
        focus_targets, hover_targets = set(), set()
        pending = [condition]

        while pending:
            node = pending.pop()
            name = member(node)

            if name in {"HasKeyboardFocus", "HasFocusedDescendants"}:
                focus_targets.add(node["self"].links[0].name)
            elif name == "IsHovered":
                hover_targets.add(node["self"].links[0].name)

            pending += [link.node for pin in node.pins.values() if not pin.is_output for link in pin.links]

        self.assertEqual(focus_targets, {row_variable(SETTINGS[0])})
        self.assertEqual(hover_targets, {row_variable(s) for s in SETTINGS})
        bounce, = [
            node for node in reachable(restore) if node.node_class.endswith("K2Node_IfThenElse")
            and {"IsTabOpen", "GetActiveWidget"} <= pure_names(node["Condition"])
        ]
        self.assertIn(refocus, reachable(bounce["else"].links[0].node))
        self.assertFalse(restore["else"].links)

    def test_opening_the_mods_tab_shows_only_its_rows_and_hides_the_games(self):
        has_rows, = [
            node for node in self.graph.nodes if node.node_class.endswith("K2Node_IfThenElse")
            and pure_names(node["Condition"]) == {"IsValid", "BooleanAND", "Heading", "RowList"}
        ]
        reached = reachable(has_rows)
        activate, = [node for node in reached if member(node) == "SetActiveWidget"]
        mount = exec_chain(activate, lambda node: member(node) == "Array_Clear")
        added = [node for node in mount if member(node) == "AddChild"]
        self.assertEqual([node["Content"].links[0].name for node in added], ["Heading", *(row_variable(s) for s in SETTINGS)])
        self.assertTrue(all(node["self"].links[0].name == "RowList" for node in added))

        for add, gap in zip(added, (HEADING_GAP, *(ROW_GAP for _ in SETTINGS)), strict=True):
            slot = add["then"].links[0].node
            padding = slot["then"].links[0].node
            self.assertEqual(member(padding), "SetPadding")
            self.assertIn(f"Top={gap:.6f}", padding["InPadding"].default_value)

        self.assertEqual(
            [
                (node["self"].links[0].name, node["InValue"].links[0].name, node["bForce"].default_value)
                for node in mount if member(node) == "SetValue"
            ],
            [(row_variable(setting), setting["id"], "true") for setting in SETTINGS],
        )
        is_mod_row, = [
            node for node in reached
            if node.node_class.endswith("K2Node_IfThenElse") and "GetChildIndex" in pure_names(node["Condition"])
        ]
        bounds = pure_names(is_mod_row["Condition"])
        self.assertTrue({"Heading", row_variable(SETTINGS[-1]), "GreaterEqual_IntInt", "LessEqual_IntInt"} <= bounds)
        self.assertEqual(visibility_of(is_mod_row["then"].links[0].node), "SelfHitTestInvisible")

        visible = is_mod_row["else"].links[0].node
        self.assertIn("IsVisible", pure_names(visible["Condition"]))
        hidden = visible["then"].links[0].node
        self.assertEqual(visibility_of(hidden), "Collapsed")
        remembered = hidden["then"].links[0].node
        self.assertEqual((member(remembered), remembered["TargetArray"].links[0].name), ("Array_Add", "HiddenRows"))
        self.assertTrue({"SetActiveWidget", "ScrollToStart"} <= {member(node) for node in reached})
        focus_calls = [
            node for node in reached if member(node) in {"SetUserFocus", "SetKeyboardFocus"}
        ]
        self.assertEqual({member(node) for node in focus_calls}, {"SetUserFocus", "SetKeyboardFocus"})
        self.assertTrue(all(node["self"].links[0].name == row_variable(SETTINGS[0]) for node in focus_calls))
        loop = is_mod_row["execute"].links[0].node
        self.assertIn(focus_calls[0], reachable(loop["Completed"].links[0].node))
        self.assertTrue({
            "HoveredRow", "LastHighlightedRow", "LastPointerRow", "PanelTitle", "PanelDescription",
        } <= {member(node) for node in reachable(focus_calls[0])})

    def test_closing_the_mods_tab_restores_the_games_rows_and_detaches_its_own(self):
        close = custom_event(self.graph, "CloseModTab")
        steps = close["then"].links[0].node
        closed = steps["then_1"].links[0].node
        self.assertEqual(closed["IsTabOpen"].default_value, "false")
        restore = closed["then"].links[0].node
        self.assertEqual(restore["Array"].links[0].name, "HiddenRows")
        self.assertEqual(visibility_of(restore["LoopBody"].links[0].node), "SelfHitTestInvisible")

        detached = [node["self"].links[0].name for node in reachable(close) if member(node) == "RemoveFromParent"]
        self.assertEqual(detached, ["Heading", *(row_variable(s) for s in SETTINGS)])

    def test_leaving_restores_only_panel_text_still_written_by_the_mod(self):
        close = custom_event(self.graph, "CloseModTab")
        was_open = close["then"].links[0].node["then_0"].links[0].node
        self.assertEqual(pure_names(was_open["Condition"]), {"IsTabOpen"})
        self.assertEqual(member(was_open["then"].links[0].node), "RestoreDescription")
        self.assertFalse(was_open["else"].links)
        event = custom_event(self.graph, "RestoreDescription")
        steps = event["then"].links[0].node

        for index, (target, current) in enumerate((("PanelTitle", "HoveredTitle"), ("PanelDescription", "HoveredDescription"))):
            valid = steps[f"then_{index}"].links[0].node
            owned = valid["then"].links[0].node
            self.assertEqual(pure_names(valid["Condition"]), {"IsValid", target})
            self.assertEqual(pure_names(owned["Condition"]), {"EqualEqual_TextText", "GetText", target, "Conv_StringToText", current})
            self.assertFalse(owned["else"].links)
            restore = owned["then"].links[0].node
            self.assertEqual(member(restore), "SetText")
            self.assertEqual(restore["InText"].links[0].name, f"Previous{target}")

    def test_preparing_rows_does_not_mount_them_on_game(self):
        heading, = [
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_CreateWidget") and node["Class"].links[0].name == "HeadingClass"
        ]
        prepared = {member(node) for node in reachable(heading)}
        self.assertTrue({"RowList", "Heading", *(row_variable(setting) for setting in SETTINGS)} <= prepared)
        self.assertNotIn("AddChild", prepared)


def member(node):
    """The function or variable a node uses, or None."""
    for prop in node.properties:
        match = re.search(r'MemberName="([^"]+)"', prop)

        if match:
            return match.group(1)

    return None


def reachable(start):
    """Every node an exec path from start reaches."""
    seen, pending = [], [start]

    while pending:
        node = pending.pop()

        if node in seen:
            continue

        seen.append(node)
        pending += [target.node for pin in node.pins.values() if pin.is_output and pin.pin_type.category == "exec" for target in pin.links]

    return seen


def map_range_clamped(parameters):
    """Unreal's MapRangeClamped, including its answer for an empty input range."""
    low, high = parameters["InRangeA"], parameters["InRangeB"]

    if low == high:
        alpha = 1.0 if parameters["Value"] >= high else 0.0
    else:
        alpha = min(max((parameters["Value"] - low) / (high - low), 0.0), 1.0)

    return parameters["OutRangeA"] + alpha * (parameters["OutRangeB"] - parameters["OutRangeA"])


class RuntimeChain:
    """Runs one exec chain of the generated subsystem graph against fake game state.

    state holds the Blueprint's variables; tan_fov is the live MPC value and cvars the live console
    variables; camera and commands record what the graph set.
    """

    PURE: ClassVar[dict] = {
        "FClamp": lambda p: max(min(p["Value"], p["max"]), p["min"]),
        "NearlyEqual_FloatFloat": lambda p: abs(p["A"] - p["B"]) <= p["ErrorTolerance"],
        "Multiply_DoubleDouble": lambda p: p["A"] * p["B"],
        "Divide_DoubleDouble": lambda p: p["A"] / p["B"],
        "GreaterEqual_DoubleDouble": lambda p: p["A"] >= p["B"],
        "SelectFloat": lambda p: p["A"] if p["bPickA"] else p["B"],
        "IsBinocularsInHands": lambda p: p["self"]["binoculars"],
        "GetAimAlpha": lambda p: p["self"]["aim"],
        "GetFOVAngle": lambda p: p["self"]["fov"],
        "MapRangeClamped": map_range_clamped,
        "GridSnap_Float": lambda p: math.floor((p["Location"] + p["GridSize"] / 2) / p["GridSize"]) * p["GridSize"],
        # A command is kept as its cvar prefix and its number, so no number formatting is assumed.
        "Conv_DoubleToString": lambda p: p["InDouble"],
        "Concat_StrStr": lambda p: (p["A"], p["B"]),
    }

    def __init__(self, start, state, tan_fov=1.0, *, binoculars=False, aim=0.0, view_fov=125.0, cvars=None):
        self.start = start
        self.state, self.tan_fov, self.cvars = state, tan_fov, cvars or {}
        self.camera, self.commands, self.outputs = {}, [], {}
        self.player = {"binoculars": binoculars, "aim": aim}
        self.camera_manager = {"fov": view_fov}
        self.cast = start

        # The player the chain may read is the one cast on the way to it.
        while not self.cast.node_class.endswith("K2Node_DynamicCast"):
            self.cast = self.cast["execute"].links[0].node

    def value(self, pin):
        if not pin.links:
            text = pin.default_value

            if text in ("true", "false"):
                return text == "true"

            try:
                return float(text)
            except (TypeError, ValueError):
                return text

        source = pin.links[0]
        node = source.node

        if node.node_class.endswith("K2Node_VariableGet"):
            return self.state[source.name]

        if node.node_class.endswith("K2Node_DynamicCast"):
            assert source.name == "AsPC" and node is self.cast, "reads a player this path did not cast"
            return self.player

        if (node.name, source.name) in self.outputs:
            return self.outputs[(node.name, source.name)]

        if member(node) == "GetPlayerCameraManager":
            return self.camera_manager

        inputs = {name: self.value(p) for name, p in node.pins.items() if not p.is_output}
        return self.PURE[member(node)](inputs)

    def run(self):
        node = self.start

        while node is not None:
            name = member(node)
            exec_pin = "then"

            if node.node_class.endswith("K2Node_IfThenElse"):
                exec_pin = "then" if self.value(node["Condition"]) else "else"
            elif node.node_class.endswith("K2Node_VariableSet"):
                variable = next(p for p in node.pins if p not in ("execute", "then", "Output_Get"))
                self.state[variable] = self.value(node[variable])
            elif name == "GetScalarParameterValue":
                self.assertTan(node)
                self.outputs[(node.name, "ReturnValue")] = self.tan_fov
            elif name == "SetScalarParameterValue":
                self.assertTan(node)
                self.tan_fov = self.value(node["ParameterValue"])
            elif name in ("SetEnableFirstPersonFieldOfView", "SetFirstPersonFieldOfView"):
                argument = next(p for p in node.pins if p not in ("execute", "then", "self"))
                self.camera[name] = self.value(node[argument])
            elif name == "GetConsoleVariableFloatValue":
                self.outputs[(node.name, "ReturnValue")] = self.cvars[node["VariableName"].default_value]
            elif name == "ExecuteConsoleCommand":
                self.commands.append(self.value(node["Command"]))
            else:
                raise AssertionError(f"unexpected exec node {name}")

            links = node[exec_pin].links
            node = links[0].node if links else None

        return self

    @staticmethod
    def assertTan(node):
        assert node["ParameterName"].default_value == TAN_FOV_PARAMETER
        assert node["Collection"].links[0].node.properties[0].find("FovCollection") > 0


class HandsTests(unittest.TestCase):
    def setUp(self):
        self.graph = build_graph()
        self.distance_start, = calls(self.graph, "GetScalarParameterValue")
        self.fov_start, = calls(self.graph, "SetEnableFirstPersonFieldOfView")

    def tick(self, state, tan_fov):
        return RuntimeChain(self.distance_start, state, tan_fov).run().tan_fov

    def test_hands_distance_runs_every_frame_in_game(self):
        player_cast = self.distance_start["execute"].links[0].node["execute"].links[0].node
        self.assertTrue(any("Stalker2.PC" in prop for prop in player_cast.properties))
        frame_pin = player_cast["execute"].links[0]
        self.assertEqual(frame_pin.name, "then_0")
        tick_link = frame_pin.node["execute"].links[0]
        self.assertTrue(tick_link.node.node_class.endswith("K2Node_Event"))

    def test_hands_distance_multiplies_the_games_value_without_compounding(self):
        state = {ENABLED: 1.0, HANDS_DISTANCE: 1.6, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        tan_fov = self.tick(state, 1.1275)
        self.assertAlmostEqual(tan_fov, 1.1275 * 1.6)

        for _ in range(3):
            tan_fov = self.tick(state, tan_fov)

        self.assertAlmostEqual(tan_fov, 1.1275 * 1.6)

        # Moving the slider rescales the remembered base, not the already-scaled value.
        state[HANDS_DISTANCE] = 1.0
        self.assertAlmostEqual(self.tick(state, tan_fov), 1.1275)

    def test_a_new_game_value_becomes_the_base(self):
        state = {ENABLED: 1.0, HANDS_DISTANCE: 1.5, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        tan_fov = self.tick(state, 1.0)
        self.assertAlmostEqual(tan_fov, 1.5)

        # The FOV setting changed: the game wrote its own value over ours.
        self.assertAlmostEqual(self.tick(state, 1.2), 1.8)

    def test_hands_distance_is_clamped(self):
        state = {ENABLED: 1.0, HANDS_DISTANCE: 9.0, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        maximum = next(s["max"] for s in SETTINGS if s["id"] == HANDS_DISTANCE)
        self.assertAlmostEqual(self.tick(state, 1.0), maximum)

    def test_hands_fov_enables_the_camera_fov_only_above_the_off_threshold(self):
        on = RuntimeChain(self.fov_start, {ENABLED: 1.0, HANDS_FOV: 70.0}, 1.0).run().camera
        self.assertEqual(on, {"SetEnableFirstPersonFieldOfView": True, "SetFirstPersonFieldOfView": 70.0})

        off = RuntimeChain(self.fov_start, {ENABLED: 1.0, HANDS_FOV: HANDS_FOV_OFF_BELOW / 2}, 1.0).run().camera
        self.assertEqual(off, {"SetEnableFirstPersonFieldOfView": False})

    def test_disabling_the_mod_gives_the_hands_back_to_the_game(self):
        state = {ENABLED: 1.0, HANDS_DISTANCE: 1.6, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        tan_fov = self.tick(state, 1.1275)
        self.assertAlmostEqual(tan_fov, 1.1275 * 1.6)

        # The slider keeps its value; only the effect goes away, and comes back on re-enabling.
        state[ENABLED] = 0.0
        self.assertAlmostEqual(self.tick(state, tan_fov), 1.1275)
        state[ENABLED] = 1.0
        self.assertAlmostEqual(self.tick(state, 1.1275), 1.1275 * 1.6)

        camera = RuntimeChain(self.fov_start, {ENABLED: 0.0, HANDS_FOV: 70.0}, 1.0).run().camera
        self.assertEqual(camera, {"SetEnableFirstPersonFieldOfView": False})

    def test_the_hands_settings_stay_while_the_binoculars_are_in_hand(self):
        # Only the weight follows the view; the hands are drawn the same through the raise.
        state = {ENABLED: 1.0, HANDS_DISTANCE: 1.6, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        tan_fov = self.tick(state, 1.1275)

        for aim in (0.0, 0.5, 1.0):
            chain = RuntimeChain(self.distance_start, state, tan_fov, binoculars=True, aim=aim).run()
            self.assertAlmostEqual(chain.tan_fov, 1.1275 * 1.6)

        camera = RuntimeChain(self.fov_start, {ENABLED: 1.0, HANDS_FOV: 70.0}, binoculars=True, aim=1.0).run().camera
        self.assertEqual(camera, {"SetEnableFirstPersonFieldOfView": True, "SetFirstPersonFieldOfView": 70.0})

    def test_an_unscaled_value_the_game_returns_to_is_not_mistaken_for_the_mods_own(self):
        state = {ENABLED: 1.0, HANDS_DISTANCE: 1.6, "TanFOVBase": 0.0, "TanFOVWritten": 0.0}
        tan_fov = self.tick(state, 1.1275)
        state[ENABLED] = 0.0
        self.assertAlmostEqual(self.tick(state, tan_fov), 1.1275)

        # The game aims and returns to the very value the mod last wrote; neither is the mod's to change.
        self.assertAlmostEqual(self.tick(state, 0.9), 0.9)
        self.assertAlmostEqual(self.tick(state, 1.1275), 1.1275)


class WeightTests(unittest.TestCase):
    """The Panini weight is whole for a wide view and eases off before the view gets narrow.

    With the weight above 0.01 the engine works out how much the pass magnifies the middle of the
    view, in single precision; for a narrow view on a wide screen that sum divides by zero and the
    renderer dies. At or below 0.01 the sum is never done.
    """

    FADE_DEFAULTS: ClassVar[dict] = {setting["id"]: setting["default"] for setting in FADE_SETTINGS}

    def setUp(self):
        self.read, = calls(build_graph(), "GetConsoleVariableFloatValue")

    def commands(self, live, *, enabled=1.0, slider=0.5, fade=None, **view):
        """The console commands one frame sends, given the value the cvar has now."""
        state = {**self.FADE_DEFAULTS, **(fade or {}), ENABLED: enabled, WEIGHT: slider}
        return RuntimeChain(self.read, state, cvars={PANINI_CVAR: live}, **view).run().commands

    def weight(self, **frame):
        """The weight the graph leaves the cvar at, starting from one it has to change."""
        (prefix, value), = self.commands(-1.0, **frame)
        self.assertEqual(prefix, f"{PANINI_CVAR} ")
        return value

    def test_the_cvar_is_written_only_when_it_differs_from_the_weight(self):
        # The renderer can reset the cvar, so it is the live value that is compared, every frame.
        self.assertEqual(self.commands(0.0), [(f"{PANINI_CVAR} ", 0.5)])
        self.assertEqual(self.commands(0.5 - WEIGHT_SETTING["step"]), [(f"{PANINI_CVAR} ", 0.5)])
        self.assertEqual(self.commands(0.5), [])

    def test_the_weight_is_off_while_the_mod_is_disabled(self):
        self.assertEqual(self.commands(0.5, enabled=0.0), [(f"{PANINI_CVAR} ", WEIGHT_SETTING["off"])])
        self.assertEqual(self.commands(WEIGHT_SETTING["off"], enabled=0.0), [])

    def test_the_weight_stays_within_the_sliders_range(self):
        self.assertEqual(self.weight(slider=9.0), WEIGHT_SETTING["max"])
        self.assertEqual(self.commands(WEIGHT_SETTING["min"], slider=-9.0), [])

    def test_the_weight_is_whole_for_a_wide_view_and_off_for_a_narrow_one(self):
        fade_fov, off_fov = VIEW_FADE_FOV_SETTING["default"], VIEW_OFF_FOV_SETTING["default"]
        self.assertAlmostEqual(self.weight(view_fov=125.0), 0.5)
        self.assertAlmostEqual(self.weight(view_fov=fade_fov), 0.5)
        self.assertEqual(self.weight(view_fov=off_fov), 0.0)
        # The binoculars' full zoom, where it crashed.
        self.assertEqual(self.weight(view_fov=14.4), 0.0)
        between = self.weight(view_fov=(off_fov + fade_fov) / 2)
        self.assertTrue(0.2 <= between <= 0.3, between)
        self.assertEqual(self.weight(view_fov=14.4, enabled=0.0), 0.0)

    def test_the_weight_eases_off_through_the_binoculars_raise(self):
        # The binoculars cut straight from the wide view to their zoom when the aim reaches 1, and
        # keep the zoom while lowering until the aim is back near 0.85, so the view's own width
        # warns too late. The aim climbs for 0.43 seconds first.
        begin, off = self.FADE_DEFAULTS[BINOCULARS_FADE_AIM], self.FADE_DEFAULTS[BINOCULARS_OFF_AIM]
        self.assertAlmostEqual(self.weight(binoculars=True, aim=begin), 0.5)
        halfway = self.weight(binoculars=True, aim=(begin + off) / 2)
        self.assertTrue(0.2 <= halfway <= 0.3, halfway)

        for aim in (off, (off + 1) / 2, 1.0):
            self.assertEqual(self.weight(binoculars=True, aim=aim), 0.0)

        # Aiming a weapon leaves the weight alone.
        self.assertAlmostEqual(self.weight(aim=1.0), 0.5)

    def test_each_fade_runs_between_the_two_values_the_player_set(self):
        raise_fade = {BINOCULARS_FADE_AIM: 0.3, BINOCULARS_OFF_AIM: 0.5}
        self.assertAlmostEqual(self.weight(binoculars=True, aim=0.3, fade=raise_fade), 0.5)
        self.assertAlmostEqual(self.weight(binoculars=True, aim=0.4, fade=raise_fade), 0.25)
        self.assertEqual(self.weight(binoculars=True, aim=0.5, fade=raise_fade), 0.0)

        view_fade = {VIEW_FADE_FOV: 100.0, VIEW_OFF_FOV: 80.0}
        self.assertAlmostEqual(self.weight(view_fov=100.0, fade=view_fade), 0.5)
        self.assertAlmostEqual(self.weight(view_fov=90.0, fade=view_fade), 0.25)
        self.assertEqual(self.weight(view_fov=80.0, fade=view_fade), 0.0)

    def test_a_fade_set_to_start_after_it_ends_is_a_cut_at_the_end(self):
        # The end is the limit that keeps clear of the crash, so the weight must never come back on past it.
        backwards = {BINOCULARS_FADE_AIM: 0.7, BINOCULARS_OFF_AIM: 0.3}
        self.assertAlmostEqual(self.weight(binoculars=True, aim=0.29, fade=backwards), 0.5)

        for aim in (0.3, 0.5, 0.7, 1.0):
            self.assertEqual(self.weight(binoculars=True, aim=aim, fade=backwards), 0.0, aim)

        backwards = {VIEW_FADE_FOV: 40.0, VIEW_OFF_FOV: 60.0}
        self.assertAlmostEqual(self.weight(view_fov=60.0, fade=backwards), 0.5)

        for view_fov in (59.9, 50.0, 40.0, 35.0):
            self.assertEqual(self.weight(view_fov=view_fov, fade=backwards), 0.0, view_fov)

    def test_no_setting_leaves_the_weight_on_where_the_engine_fails(self):
        # A settings file can hold anything. Whatever it holds, the weight is off for a view
        # narrower than 35 degrees and from 0.8 of the binoculars' raise.
        wild_steps = (-4.0, 0.0, 1.0, 10.0, 999.0)
        wild_fovs = (-50.0, 0.0, 0.5, 35.0, 60.0, 500.0)
        narrow_views = (5.0, 14.4, 31.8, VIEW_OFF_FOV_SETTING["min"] - 0.01)

        for off_fov, fade_fov, steps in itertools.product(wild_fovs, wild_fovs, wild_steps):
            fade = {VIEW_OFF_FOV: off_fov, VIEW_FADE_FOV: fade_fov, FADE_STEPS: steps}

            for view_fov in narrow_views:
                self.assertEqual(self.weight(slider=1.0, view_fov=view_fov, fade=fade), 0.0, (fade, view_fov))

        wild_aims = (-1.0, 0.0, 0.3, 0.8, 0.95, 7.0)
        late_aims = (BINOCULARS_OFF_AIM_SETTING["max"], 0.9, 1.0)

        for off_aim, fade_aim, steps in itertools.product(wild_aims, wild_aims, wild_steps):
            fade = {BINOCULARS_OFF_AIM: off_aim, BINOCULARS_FADE_AIM: fade_aim, FADE_STEPS: steps}

            for aim in late_aims:
                self.assertEqual(self.weight(slider=1.0, binoculars=True, aim=aim, fade=fade), 0.0, (fade, aim))

    def test_the_weight_moves_in_as_many_steps_as_the_setting(self):
        def levels(fade):
            off = self.FADE_DEFAULTS[BINOCULARS_OFF_AIM]
            return {round(self.weight(binoculars=True, aim=off * step / 200, fade=fade), 6) for step in range(201)}

        self.assertEqual(levels({}), {round(0.5 * tenth / 10, 6) for tenth in range(11)})
        self.assertEqual(levels({FADE_STEPS: 4.0}), {0.0, 0.125, 0.25, 0.375, 0.5})

    def test_the_weight_is_checked_every_frame_in_game(self):
        every_frame = self.read["execute"].links[0].node
        player_cast = every_frame["execute"].links[0].node
        self.assertTrue(any("Stalker2.PC" in prop for prop in player_cast.properties))
        frame_pin = player_cast["execute"].links[0]
        self.assertEqual(frame_pin.name, "then_0")
        self.assertTrue(frame_pin.node["execute"].links[0].node.node_class.endswith("K2Node_Event"))


class PasteTests(unittest.TestCase):
    """The Blueprints hold whatever was last pasted, and the pipeline can only read a paste's revision.

    So a generator may not change its graph under the same revision. If this fails after a change
    that was meant: give the graph a new revision in blueprint_spec.py, record its fingerprint
    here (build_graph.py prints it), and paste the graph again.
    """

    PASTED: ClassVar[dict] = {
        "Panini Press graph r13: the fade's bounds are settings, each held in its safe range": "fef106c291949d60",
        "Panini Press options r28: the tab follows native selection beside other mods' tabs": "7248bc31112234c1",
    }

    def test_each_graph_is_the_one_pasted_under_its_revision(self):
        self.assertEqual(self.PASTED.get(GRAPH_REVISION), build_graph().fingerprint())
        self.assertEqual(self.PASTED.get(OPTIONS_REVISION), build_options_graph().fingerprint())


if __name__ == "__main__":
    unittest.main()
