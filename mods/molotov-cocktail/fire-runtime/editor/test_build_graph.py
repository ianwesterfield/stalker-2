import unittest

from blueprint_spec import RAG_FIRE_BONE, RAG_MUTED_EMITTERS
from build_graph import EVENT_PARAMETERS, build_graph


def calls(graph, member_name: str):
    return [node for node in graph.nodes if any(f'MemberName="{member_name}"' in text for text in node.properties)]


def array_variable(node) -> str:
    return node["TargetArray"].links[0].name


def walk_inputs(node) -> list:
    """The node plus every node feeding its data inputs, transitively."""
    seen, pending = [], [node]

    while pending:
        current = pending.pop()

        if current in seen:
            continue

        seen.append(current)
        pending.extend(
            link.node for pin in current.pins.values()
            if not pin.is_output and pin.pin_type.category != "exec" for link in pin.links
        )

    return seen


def walk_exec_ancestors(node) -> list:
    """Every node whose exec flow can reach this node."""
    seen, pending = [], [link.node for link in node["execute"].links]

    while pending:
        current = pending.pop()

        if current in seen or "execute" not in current.pins:
            continue

        seen.append(current)
        pending.extend(link.node for link in current["execute"].links)

    return seen


class FlightTrackingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()

    def test_velocity_is_stored_before_the_location_it_is_computed_from(self) -> None:
        velocity_store = next(
            node for node in calls(self.graph, "Array_Set") if array_variable(node) == "GrenadeVelocities"
        )
        location_store = velocity_store["then"].links[0].node
        self.assertEqual(array_variable(location_store), "GrenadeLocations")
        self.assertGreaterEqual(len(velocity_store["execute"].links), 3)

    def test_impact_detonates_before_explode_and_stops_there(self) -> None:
        explode = calls(self.graph, "Explode")[0]
        detonate = explode["execute"].links[0].node
        self.assertIn('MemberName="Detonate"', detonate.properties[0])
        location = detonate["Location"].links[0].node
        self.assertIn('MemberName="SelectVector"', location.properties[0])
        self.assertEqual(location["A"].links[0].node["Array"].links[0].name, "GrenadeHitLocations")
        self.assertIn('MemberName="K2_GetActorLocation"', location["B"].links[0].node.properties[0])
        self.assertFalse(explode["then"].links)

    def test_impacts_use_pending_collision_hits_not_velocity_changes(self) -> None:
        landed = next(
            node for node in calls(self.graph, "BooleanOR")
            if node["A"].links[0].node.node_class.endswith("K2Node_GetArrayItem")
            and node["A"].links[0].node["Array"].links[0].name == "GrenadeHitPending"
        )
        self.assertIn('MemberName="GreaterEqual_DoubleDouble"', landed["B"].links[0].node.properties[0])
        self.assertEqual(landed["B"].links[0].node["A"].links[0].node["Array"].links[0].name, "GrenadeFlightTimes")

    def test_hit_callback_records_contact_without_exploding_inside_physics_dispatch(self) -> None:
        event = next(node for node in self.graph.nodes if 'CustomFunctionName="RecordGrenadeHit"' in node.properties)
        pending = [event]
        visited = set()
        writes = set()

        while pending:
            node = pending.pop()

            if node in visited:
                continue

            visited.add(node)
            self.assertFalse(any('MemberName="Explode"' in text or 'MemberName="Detonate"' in text for text in node.properties))

            if node in calls(self.graph, "Array_Set"):
                writes.add(array_variable(node))

            for pin in node.pins.values():
                if pin.is_output and pin.pin_type.category == "exec":
                    pending.extend(link.node for link in pin.links)

        self.assertEqual(writes, {"GrenadeHitPending", "GrenadeHitLocations"})
        binding = event["OutputDelegate"].links[0].node
        self.assertIn('MemberName="OnComponentHit"', binding.properties[0])
        self.assertTrue(event["Hit"].pin_type.is_reference)
        self.assertTrue(event["Hit"].pin_type.is_const)

    def test_final_grenade_disappearance_is_processed_before_array_cleanup(self) -> None:
        clear = next(node for node in calls(self.graph, "Array_Clear") if array_variable(node) == "Grenades")
        empty_world = clear["execute"].links[0].node
        completed = empty_world["execute"].links[0]
        self.assertEqual(completed.name, "Completed")
        self.assertEqual(completed.node["Array"].links[0].name, "Grenades")


class DetonateTests(unittest.TestCase):
    def test_random_angle_and_distance_are_rolled_once_per_patch(self) -> None:
        graph = build_graph()

        for trig_name in ("Cos", "Sin"):
            trig = calls(graph, trig_name)[0]
            self.assertEqual(trig["A"].links[0].name, "PatchAngle")

        random_consumers = [pin.node for node in calls(graph, "RandomFloatInRange") for pin in node["ReturnValue"].links]
        self.assertEqual(
            sorted(next(name for name in ("PatchAngle", "PatchDistance", "InLifespan") if name in node.pins)
                   for node in random_consumers),
            ["InLifespan", "PatchAngle", "PatchDistance"],
        )

    def test_every_event_call_matches_its_event_parameters(self) -> None:
        graph = build_graph()
        events = {
            node.properties[0].split('"')[1]: node
            for node in graph.nodes if node.node_class.endswith("K2Node_CustomEvent")
        }
        self.assertEqual(set(events), set(EVENT_PARAMETERS))

        for event_name, parameters in EVENT_PARAMETERS.items():
            for call in calls(graph, event_name):
                self.assertEqual(set(call.pins) - {"execute", "then"}, set(parameters))
                self.assertTrue(all(call[name].links or call[name].default_value for name in parameters))

    def test_event_calls_reference_the_guid_serialized_on_their_event(self) -> None:
        graph = build_graph()
        rendered = graph.render()

        for event_name in EVENT_PARAMETERS:
            event = next(
                node for node in graph.nodes if f'CustomFunctionName="{event_name}"' in node.properties
            )
            self.assertIsNotNone(event.node_guid)
            self.assertIn(f"NodeGuid={event.node_guid}", rendered)

            for call in calls(graph, event_name):
                self.assertIn(f"MemberGuid={event.node_guid},", call.properties[0])

    def test_heading_normalization_keeps_a_three_dimensional_vector(self) -> None:
        graph = build_graph()
        normalize = calls(graph, "Vector_Normal2D")[0]
        self.assertEqual(normalize["A"].links[0].name, "Heading")
        self.assertEqual(normalize["A"].pin_type, normalize["ReturnValue"].pin_type)
        self.assertTrue(normalize["ReturnValue"].links)
        self.assertFalse(calls(graph, "Normal2D"))
        self.assertFalse(calls(graph, "NormalSafe2D"))

    def test_probe_directory_enables_the_native_recursive_creation_pin(self) -> None:
        directory = calls(build_graph(), "MakeDirectory")[0]
        self.assertEqual(directory["bCreateTree"].default_value, "true")
        self.assertNotIn("CreateTree", directory.pins)

    def test_hits_on_actors_attached_to_the_player_are_rejected(self) -> None:
        graph = build_graph()
        gear_parents = [
            node for node in calls(graph, "GetAttachParentActor")
            if any(link.name == "OtherActor" for link in node["self"].links)
        ]
        self.assertEqual(len(gear_parents), 1)
        comparison = gear_parents[0]["ReturnValue"].links[0].node
        self.assertIn('MemberName="NotEqual_ObjectObject"', comparison.properties[0])
        compared_sources = {link.node.properties[0] for link in comparison["B"].links}
        self.assertTrue(any("GetPlayerPawn" in source for source in compared_sources))

    def test_each_fire_patch_activates_its_own_flames(self) -> None:
        activate = next(
            node for node in calls(build_graph(), "Activate") if node["self"].links[0].name == "MolotovFlames"
        )
        self.assertEqual(activate["self"].links[0].name, "MolotovFlames")
        self.assertEqual(activate["bReset"].default_value, "true")
        spawn = activate["self"].links[0].node["self"].links[0].node
        self.assertTrue(spawn.node_class.endswith("K2Node_SpawnActorFromClass"))


class CraftingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()

    def test_inventory_queries_execute_before_their_results_are_consumed(self) -> None:
        queries = calls(self.graph, "GetItemsCountInInventory")
        self.assertTrue(queries)

        for query in queries:
            self.assertTrue("execute" in query.pins, f"{query.name} must be an executed call")
            self.assertTrue(query["execute"].links)
            self.assertTrue(query["then"].links)

            for consumer in self.graph.nodes:
                if consumer is not query and "execute" in consumer.pins and query in walk_inputs(consumer):
                    self.assertTrue(query in walk_exec_ancestors(consumer), f"{consumer.name} reads an unexecuted query")

    def test_menu_discovery_does_not_read_native_private_properties(self) -> None:
        self.assertFalse(calls(self.graph, "RightClickMenuWidget"))
        self.assertFalse(calls(self.graph, "Menu"))

    def test_backpack_right_click_menu_attaches_the_button_that_handles_the_click(self) -> None:
        binding, = calls(self.graph, "OnClicked")
        delegate, = binding["Delegate"].links
        self.assertIn('CustomFunctionName="TryCraft"', delegate.node.properties)
        request, = calls(self.graph, "StartQuestNode")
        self.assertIn(delegate.node["then"], [
            link for ancestor in walk_exec_ancestors(request) for link in ancestor["execute"].links
        ])

        mounted, = calls(self.graph, "AddChildToVerticalBox")
        menu, = mounted["self"].links
        self.assertEqual(menu.name, "AsVerticalBox")
        parent = menu.node["Object"].links[0].node
        self.assertIn('MemberName="GetParent"', parent.properties[0])
        row, = parent["self"].links
        self.assertEqual(row.name, "Array Element")
        menu_search = row.node["Array"].links[0].node
        self.assertEqual(menu_search["WidgetClass"].links[0].name, "CraftMenuItemClass")
        self.assertEqual(menu_search["TopLevelOnly"].links[0].node["Value"].default_value, "false")
        rendered = menu.node["execute"].links[0].node
        visible = rendered["Condition"].links[0].node
        self.assertIn('MemberName="IsRendered"', visible.properties[0])
        self.assertEqual(visible["self"].links, [row])
        unattached, = rendered["execute"].links
        self.assertEqual(unattached.name, "else")
        self.assertEqual(unattached.node["Condition"].links[0].node["Object"].links[0].name, "CraftWidget")
        self.assertFalse(unattached.node["then"].links)
        button, = binding["self"].links
        self.assertEqual(mounted["Content"].links, button.node["self"].links)
        self.assertIn(mounted, walk_exec_ancestors(binding))

        find = next(
            node for node in calls(self.graph, "GetAllWidgetsOfClass")
            if node["WidgetClass"].links[0].name == "BackpackClass"
        )
        loop = find["then"].links[0].node
        attached = loop["LoopBody"].links[0].node
        self.assertFalse(attached["then"].links)
        self.assertEqual(attached["Condition"].links[0].node["Object"].links[0].name, "CraftWidget")
        store = binding["then"].links[0].node
        self.assertIn("CraftBackpack", store.pins)
        self.assertEqual(store["then"].links[0].node["CraftWidget"].links, mounted["Content"].links)

    def test_hidden_menu_entry_is_detached_so_the_reopened_menu_gets_a_fresh_one(self) -> None:
        detach, = calls(self.graph, "RemoveFromParent")
        mounted, = [
            link.node for link in detach["execute"].links
            if any('MemberName="BooleanAND"' in text for text in link.node["Condition"].links[0].node.properties)
        ]
        hidden_checks = [
            node for node in walk_inputs(mounted)
            if any('MemberName="IsRendered"' in text for text in node.properties)
            and node["self"].links[0].name == "CraftWidget"
        ]
        self.assertEqual(len(hidden_checks), 1)

    def test_craft_action_is_offered_only_while_the_hovered_item_shows_an_ingredient_icon(self) -> None:
        find = next(
            node for node in calls(self.graph, "GetAllWidgetsOfClass")
            if node["WidgetClass"].links[0].name == "BackpackClass"
        )
        gates = [
            ancestor for ancestor in walk_exec_ancestors(find)
            if "Condition" in ancestor.pins and ancestor["Condition"].links
            and ancestor["Condition"].links[0].name == "CraftTargetMatch"
        ]
        self.assertTrue(gates, "the menu must not be searched unless the hovered item is an ingredient")

        detach, = calls(self.graph, "RemoveFromParent")
        mounted, = [
            link.node for link in detach["execute"].links
            if any('MemberName="BooleanAND"' in text for text in link.node["Condition"].links[0].node.properties)
        ]
        self.assertIn("CraftTargetMatch", [
            pin.links[0].name for node in walk_inputs(mounted) for pin in node.pins.values()
            if not pin.is_output and pin.links
        ])

        matched, = [node for node in self.graph.nodes if "CraftHoverMatch" in node.pins and "execute" in node.pins
                    and node["CraftHoverMatch"].default_value == "true"]
        hovered, = calls(self.graph, "IsHovered")
        hover_target, = hovered["self"].links
        slots = hover_target.node
        self.assertEqual(slots["Array"].links[0].node["WidgetClass"].links[0].name, "CraftSlotClass")
        hover_branch, = hovered["ReturnValue"].links
        item_image, = calls(self.graph, "ItemImage")
        slot_cast = item_image["self"].links[0].node
        self.assertEqual(slot_cast["Object"].links, [hover_target])
        self.assertEqual(slot_cast["execute"].links, [hover_branch.node["then"]])
        self.assertFalse(calls(self.graph, "ImageObj"), "ImageWidget.ImageObj is not Blueprint-visible")

        texture, = calls(self.graph, "K2_GetTextureParameterValue")
        self.assertEqual(texture["ParameterName"].default_value, "Icon")
        material, = texture["self"].links
        resource, = material.node["Object"].links
        brush, = resource.node["Brush"].links
        image, = brush.node["self"].links
        self.assertEqual(image.name, "AsImage")
        self.assertIn(image.node, walk_exec_ancestors(material.node))
        self.assertTrue(texture["execute"].links, "the texture getter is impure and must execute")
        self.assertIn(texture, walk_exec_ancestors(matched["execute"].links[0].node))

        icon_checks = [
            node for node in walk_inputs(matched["execute"].links[0].node)
            if node in calls(self.graph, "EqualEqual_StrStr")
        ]
        for check in icon_checks:
            self.assertEqual(check["A"].links[0].node["Object"].links, [texture["ReturnValue"]])

        self.assertEqual(
            {node["B"].default_value for node in icon_checks},
            {"T_cns_cossacks_vodka_01", "T_cns_cossacks_vodka_01_1x1", "T_cns_bandage_01"},
        )

        target, = [node for node in self.graph.nodes if "CraftTargetMatch" in node.pins and "execute" in node.pins]
        self.assertEqual(target["CraftTargetMatch"].links[0].name, "CraftHoverMatch")
        loop_end, = target["execute"].links[0].node["execute"].links
        self.assertEqual(loop_end.name, "Completed")

    def test_rendered_image_is_resolved_by_object_path_below_the_slot_tree_number(self) -> None:
        image, = [node for node in self.graph.nodes if "AsImage" in node.pins]
        tree_offsets = image["execute"].links[0].node
        self.assertEqual(image["execute"].links, [tree_offsets["LoopBody"]])
        self.assertEqual(tree_offsets["Array"].links[0].name, "CraftImageTreeOffsets")

        resolved, = image["Object"].links
        self.assertTrue(resolved.node.node_class.endswith("K2Node_ConvertAsset"))
        self.assertFalse(
            calls(self.graph, "Conv_SoftObjectReferenceToObject"), "pasting drops calls to internal-only functions",
        )
        soft_object, = resolved.node["Input"].links
        soft_path, = soft_object.node["SoftObjectPath"].links
        self.assertIn('MemberName="MakeSoftObjectPath"', soft_path.node.properties[0])

        path_nodes = walk_inputs(soft_path.node)
        item_image, = calls(self.graph, "ItemImage")
        icon_path, = [node for node in calls(self.graph, "GetPathName") if node in path_nodes]
        self.assertEqual(icon_path["Object"].links, [item_image["ItemImage"]])
        literals = [
            node["B"].default_value for node in calls(self.graph, "Concat_StrStr")
            if node in path_nodes and not node["B"].links
        ]
        self.assertEqual(literals, [".WidgetTree_", ".ImageObj"])

        tree_number, = [node for node in calls(self.graph, "Subtract_IntInt") if node in path_nodes]
        self.assertEqual(tree_number["B"].links, [tree_offsets["Array Element"]])
        chop, = [node for node in calls(self.graph, "RightChop") if node in walk_inputs(tree_number)]
        self.assertEqual(chop["Count"].default_value, str(len("WidgetTree_")))
        slot_tree, = [node for node in calls(self.graph, "GetOuterObject") if node in walk_inputs(chop)]
        self.assertEqual(slot_tree["Object"].links, [item_image["ItemImage"]])

    def test_click_rechecks_both_ingredients_before_locking_and_dispatching(self) -> None:
        request, = calls(self.graph, "StartQuestNode")
        self.assertEqual(request["SID"].links[0].name, "CraftRecipe")
        lock = request["execute"].links[0].node
        self.assertTrue(lock["CraftDeadline"].links)
        store_player = lock["execute"].links[0].node
        store_count = store_player["execute"].links[0].node
        output_count = store_count["execute"].links[0].node
        success, = output_count["execute"].links
        self.assertEqual(success.name, "then")
        self.assertFalse(success.node["else"].links)

        condition = success.node["Condition"].links[0].node
        self.assertIn('MemberName="BooleanAND"', condition.properties[0])
        ingredient_sids = set()

        for name in ("A", "B"):
            check = condition[name].links[0].node
            self.assertIn('MemberName="GreaterEqual_IntInt"', check.properties[0])
            self.assertEqual(check["B"].default_value, "1")
            count = check["A"].links[0].node
            self.assertIn('MemberName="GetItemsCountInInventory"', count.properties[0])
            ingredient_sids.add(count["ItemName"].default_value)
            self.assertEqual(count["Obj"].links, store_player["CraftPlayer"].links)

        self.assertEqual(ingredient_sids, {"Vodka", "Bandage"})
        self.assertEqual(store_count["CraftBefore"].links[0].node["ItemName"].default_value, "GrenadeMolotov")
        bandage_count = success.node["execute"].links[0].node
        vodka_count = bandage_count["execute"].links[0].node
        player = vodka_count["execute"].links[0].node
        idle, = player["execute"].links
        self.assertEqual(idle.name, "then")
        self.assertFalse(idle.node["else"].links)
        unlocked = idle.node["Condition"].links[0].node
        self.assertIn('MemberName="Not_PreBool"', unlocked.properties[0])
        pending = unlocked["A"].links[0].node
        self.assertIn('MemberName="Greater_DoubleDouble"', pending.properties[0])
        self.assertEqual(pending["A"].links[0].name, "CraftDeadline")
        self.assertEqual(pending["B"].default_value, "0.0")

    def test_completion_timeout_and_player_change_release_the_lock(self) -> None:
        completion, timeout = [
            next(node for node in calls(self.graph, "Mark") if node["Text"].default_value == f"craft-{outcome}")
            for outcome in ("completed", "no-item-granted")
        ]
        timeout_release, = timeout["then"].links
        release = timeout_release.node
        self.assertEqual(release["CraftDeadline"].default_value, "0.0")
        self.assertIn("CraftPlayer", release["then"].links[0].node.pins)
        self.assertIn(completion, walk_exec_ancestors(release))

        increase = completion["execute"].links[0].node
        compare = increase["Condition"].links[0].node
        self.assertIn('MemberName="Greater_IntInt"', compare.properties[0])
        self.assertEqual(compare["B"].links[0].name, "CraftBefore")
        count = increase["execute"].links[0].node
        current = count["execute"].links[0].node
        self.assertEqual(current["else"].links, [timeout_release])

        expired = increase["else"].links[0].node
        error, = calls(self.graph, "LogError")
        self.assertEqual(expired["then"].links, [error["execute"]])
        self.assertEqual(error["then"].links, [timeout["execute"]])
        self.assertFalse(expired["else"].links)

    def test_completed_craft_repaints_only_a_live_rendered_backpack_then_releases(self) -> None:
        timer, = calls(self.graph, "K2_SetTimer")
        self.assertEqual(timer["FunctionName"].default_value, "UpdateInputDependent")
        self.assertGreater(float(timer["Time"].default_value), 0.0)
        self.assertEqual(timer["Object"].links[0].name, "CraftBackpack")

        rendered = timer["execute"].links[0].node
        self.assertIn('MemberName="IsRendered"', rendered["Condition"].links[0].node.properties[0])
        valid = rendered["execute"].links[0].node
        completion = next(node for node in calls(self.graph, "Mark") if node["Text"].default_value == "craft-completed")
        self.assertEqual(valid["execute"].links, [completion["then"]])

        scheduled = timer["then"].links[0].node
        release = scheduled["then"].links[0]
        self.assertEqual(release.node["CraftDeadline"].default_value, "0.0")
        self.assertEqual(valid["else"].links, [release])
        self.assertEqual(rendered["else"].links, [release])


class RagFireTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = build_graph()

    def test_previous_rag_is_doused_on_every_path_before_a_new_bottle_is_adopted(self) -> None:
        adopt = next(
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_VariableSet") and "LitBottle" in node.pins
        )
        clear_light, = [link.node for link in adopt["execute"].links]
        self.assertIn("RagLight", clear_light.pins)
        destroys = calls(self.graph, "K2_DestroyActor")
        self.assertEqual({node["self"].links[0].name for node in destroys}, {"RagSampler", "RagLight"})

        for destroy in destroys:
            clear, = [link.node for link in destroy["then"].links]
            self.assertIn(destroy["self"].links[0].name, clear.pins)
            self.assertIn(destroy, walk_exec_ancestors(adopt))
        douses = [
            node for node in calls(self.graph, "Deactivate")
            if node in walk_exec_ancestors(adopt)
        ]
        self.assertEqual({node["self"].links[0].name for node in douses}, {"RagFire"})

    def test_rag_cleanup_kills_particles_and_clears_references_on_valid_and_missing_paths(self) -> None:
        douses = calls(self.graph, "Deactivate")
        self.assertEqual(len(douses), 1)
        self.assertFalse(calls(self.graph, "K2_DestroyComponent"))

        for douse in douses:
            variable_name = douse["self"].links[0].name
            hide = douse["execute"].links[0].node
            self.assertIn('MemberName="SetVisibility"', hide.properties[0])
            self.assertEqual(hide["self"].links[0].name, variable_name)
            hidden, = hide["bNewVisibility"].links
            self.assertIn('MemberName="MakeLiteralBool"', hidden.node.properties[0])
            self.assertEqual(hidden.node["Value"].default_value, "false")
            valid_path, = hide["execute"].links
            self.assertEqual(valid_path.name, "then")
            guard = valid_path.node
            self.assertEqual(guard["Condition"].links[0].node["Object"].links[0].name, variable_name)
            clear, = [link.node for link in douse["then"].links]
            self.assertIn(variable_name, clear.pins)
            self.assertFalse(clear[variable_name].links)
            self.assertIsNone(clear[variable_name].default_value)
            self.assertEqual(guard["else"].links, [clear["execute"]])

    def test_rag_fire_samples_the_rag_and_renders_in_the_in_hands_foreground_fov(self) -> None:
        spawn, = calls(self.graph, "SpawnSystemAttached")
        self.assertEqual(spawn["AttachPointName"].default_value, RAG_FIRE_BONE)
        self.assertEqual(RAG_FIRE_BONE, "jnt_fuse_02")
        self.assertEqual(spawn["SystemTemplate"].links[0].name, "RagFireSystem")
        sampler = spawn["AttachToComponent"].links[0]
        self.assertEqual(sampler.node["self"].links[0].node["Class"].links[0].name, "RagSamplerClass")
        pose, = calls(self.graph, "SetLeaderPoseComponent")
        self.assertEqual(pose["self"].links, [sampler])
        self.assertEqual(pose["NewLeaderBoneComponent"].links[0].name, "HeldBottle")
        self.assertEqual(pose["then"].links, [spawn["execute"]])
        set_mesh, = calls(self.graph, "SetSkeletalMeshAsset")
        self.assertEqual(set_mesh["self"].links, [sampler])
        self.assertEqual(set_mesh["NewMesh"].links[0].name, "RagSpawnMesh")
        self.assertIn(set_mesh, walk_exec_ancestors(pose))
        visible, = [
            node for node in calls(self.graph, "SetVisibility") if node["self"].links == [sampler]
        ]
        self.assertEqual(visible["bNewVisibility"].links[0].node["Value"].default_value, "true")
        self.assertEqual(visible["bPropagateToChildren"].default_value, "false")
        self.assertIn(visible, walk_exec_ancestors(pose))
        self.assertEqual(spawn["bAutoDestroy"].default_value, "true")
        flame = spawn["ReturnValue"]

        muted = calls(self.graph, "SetEmitterEnable")
        self.assertEqual(RAG_MUTED_EMITTERS, ("smoke", "fire001"))
        self.assertEqual({node["EmitterName"].default_value for node in muted}, set(RAG_MUTED_EMITTERS))
        self.assertTrue(all(node["self"].links == [flame] for node in muted))

        foreground, = calls(self.graph, "SetForeground")
        first_person = foreground["execute"].links[0].node
        solo = foreground["then"].links[0].node
        activate = solo["then"].links[0].node
        self.assertIn('MemberName="SetFirstPersonPrimitiveType"', first_person.properties[0])
        self.assertIn('MemberName="SetForceSolo"', solo.properties[0])
        self.assertIn('MemberName="Activate"', activate.properties[0])
        self.assertTrue(all(node["self"].links == [flame] for node in (first_person, foreground, solo, activate)))
        self.assertEqual(foreground["bInForeground"].default_value, "true")
        self.assertEqual(first_person["Value"].default_value, "None")
        disabled, = spawn["bAutoActivate"].links
        self.assertEqual(spawn["bPreCullCheck"].links, [disabled])
        self.assertEqual(disabled.node["Value"].default_value, "false")

    def test_rag_fire_stays_bone_attached_without_per_tick_repositioning(self) -> None:
        for function_name in ("TransformWorldToFirstPerson", "K2_SetWorldLocation", "GetCameraView", "SetAbsolute"):
            self.assertFalse(calls(self.graph, function_name), function_name)

    def test_held_rag_never_switches_to_world_space_physics(self) -> None:
        # The post-process RigidBody anim swings the rag; world simulation would override it and lag the hands.
        for function_name in ("SetAllBodiesBelowSimulatePhysics", "SetAllBodiesBelowPhysicsBlendWeight"):
            self.assertFalse(calls(self.graph, function_name), function_name)

    def test_live_player_branch_drives_the_loop_using_the_native_component_query(self) -> None:
        cast, = [
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_DynamicCast") and "SkeletalMeshComponent" in node.properties[0]
        ]
        loop = cast["execute"].links[0].node
        self.assertEqual(cast["Object"].links, [loop["Array Element"]])
        self.assertIn("SkeletalMeshComponent", cast.properties[0])

        lookup, = [
            node for node in calls(self.graph, "K2_GetComponentsByClass")
            if node["ComponentClass"].links[0].name == "SkeletalMeshComponentClass"
        ]
        self.assertFalse({"execute", "then"} & lookup.pins.keys())
        self.assertEqual(loop["Array"].links, [lookup["ReturnValue"]])

        live_player = loop["Exec"].links[0]
        self.assertEqual(live_player.name, "then")
        is_valid = live_player.node["Condition"].links[0].node
        self.assertEqual(is_valid["Object"].links, lookup["self"].links)

    def rag_parameter_write(self, parameter_name: str):
        return next(
            node for node in calls(self.graph, "SetScalarParameterValue")
            if node["ParameterName"].default_value == parameter_name
        )

    def test_rag_droop_is_zeroed_once_the_material_is_ready(self) -> None:
        set_droop = self.rag_parameter_write("DroopStrength")
        ready = set_droop["execute"].links[0]
        self.assertEqual(ready.name, "then")
        self.assertEqual(ready.node["Condition"].links[0].node["Object"].links, set_droop["self"].links)
        self.assertEqual(set_droop["Value"].default_value, "0.0")

    def test_rag_burn_starts_from_the_game_time_it_was_lit(self) -> None:
        set_droop = self.rag_parameter_write("DroopStrength")
        set_burn_start = self.rag_parameter_write("BurnStart")
        self.assertEqual(set_burn_start["execute"].links, [set_droop["then"]])
        self.assertEqual(set_burn_start["self"].links, set_droop["self"].links)
        clock, = set_burn_start["Value"].links
        self.assertIn('MemberName="GetTimeSeconds"', clock.node.properties[0])

    def test_graph_avoids_functions_that_paste_drops_and_strands_the_douse(self) -> None:
        # Zone Kit silently drops non-Blueprint-callable calls on paste, which cut r10's douse before adoption.
        self.assertFalse(calls(self.graph, "DeactivateImmediate"))

    def test_held_search_skips_the_bottle_the_game_hides_on_throw(self) -> None:
        is_held = next(
            node for node in self.graph.nodes
            if node.node_class.endswith("K2Node_VariableSet") and "HeldBottle" in node.pins
            and node["HeldBottle"].links
        )["execute"].links[0].node
        sources = {node.properties[0] for node in walk_inputs(is_held["Condition"].links[0].node)}
        self.assertTrue(any('MemberName="IsVisible"' in source for source in sources))

    def test_rag_light_is_a_movable_shadowless_light_on_the_held_bottles_rag_bone(self) -> None:
        attach, = [
            node for node in calls(self.graph, "K2_AttachToComponent") if "SocketName" in node.pins
        ]
        self.assertEqual(attach["SocketName"].default_value, RAG_FIRE_BONE)
        self.assertEqual(attach["Parent"].links[0].name, "HeldBottle")
        light = attach["self"].links[0].node
        self.assertEqual(light["ComponentClass"].links[0].name, "PointLightComponentClass")
        spawn = light["self"].links[0].node
        self.assertEqual(spawn["Class"].links[0].name, "RagLightClass")
        setup = walk_exec_ancestors(attach)
        mobility, = [node for node in calls(self.graph, "SetMobility") if node in setup]
        self.assertEqual(mobility["NewMobility"].default_value, "Movable")
        units, = [node for node in calls(self.graph, "SetIntensityUnits") if node in setup]
        self.assertEqual(units["NewIntensityUnits"].default_value, "Lumens")
        shadows, = [node for node in calls(self.graph, "SetCastShadows") if node in setup]
        self.assertEqual(shadows["bNewValue"].default_value, "false")
        remember, = [
            node for node in setup
            if node.node_class.endswith("K2Node_VariableSet") and "RagLight" in node.pins and node["RagLight"].links
        ]
        self.assertIn(spawn, walk_exec_ancestors(remember))

    def test_rag_light_flickers_every_tick_from_perlin_noise_of_game_time(self) -> None:
        flicker, = [
            node for node in calls(self.graph, "SetIntensity") if node["NewIntensity"].links
        ]
        gate = flicker["execute"].links[0].node
        self.assertEqual(gate["Condition"].links[0].node["Object"].links[0].name, "RagLight")
        self.assertEqual(gate["execute"].links[0].name, "then_5")
        sources = [node.properties[0] for node in walk_inputs(flicker["NewIntensity"].links[0].node)]
        self.assertEqual(sum('MemberName="PerlinNoise1D"' in source for source in sources), 2)
        self.assertTrue(any('MemberName="GetTimeSeconds"' in source for source in sources))


if __name__ == "__main__":
    unittest.main()
