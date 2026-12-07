import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_codex

ITEMS = """
TemplateArtifact : struct.begin
   Type = EItemType::Artifact
   Rarity = EArtifactRarity::Common
   Cost = 100.0
   Icon = PaperSprite'/Game/GameLite/FPS_Game/UI/ItemIcons/Placeholder.Placeholder'
struct.end
Shell : struct.begin {refkey=TemplateArtifact}
   Rarity = EArtifactRarity::Rare
   Icon = Texture2D'/Game/Inventory/T_inv_shell.T_inv_shell'
   EffectPrototypeSIDs : struct.begin
      [0] = Hidden
      [1] = Shown
   struct.end
   ShouldShowEffects : struct.begin
      [0] = false
      [1] = true
   struct.end
struct.end
ShellVariant : struct.begin {refkey=Shell}
   LocalizationSID = Shell
struct.end
FakeShell : struct.begin {refkey=Shell}
   ArtifactType = EArtifactType::Fake
   LocalizationSID = FakeShell
struct.end
MutantLootTemplate : struct.begin
   Type = EItemType::MutantLoot
struct.end
DeerLoot : struct.begin {refkey=MutantLootTemplate}
   LocalizationSID = mutpartspack_MutantPartHornhead
   Cost = 14000.0
   Icon = Texture2D'/Game/Inventory/T_inv_horn.T_inv_horn'
struct.end
"""

OBJECTS = """
Deer : struct.begin
   NameSID = sid_misc_statisticspack_pda_statictics_mutant_deer
   Icon = Texture2D'/Game/Stats/T_Deer_statisticbig.T_Deer_statisticbig'
struct.end
DeerVariant : struct.begin
   NameSID = sid_misc_statisticspack_pda_statictics_mutant_deer
   Icon = Texture2D'/Game/Stats/T_Other_statisticbig.T_Other_statisticbig'
struct.end
Soldier : struct.begin
   NameSID = sid_npc_soldier
   Icon = Texture2D'/Game/Stats/T_Soldier.T_Soldier'
struct.end
"""

EFFECTS = """
Hidden : struct.begin
struct.end
Shown : struct.begin
   Positive = EBeneficial::Negative
   EffectLevel = EEffectLevel::Medium
struct.end
"""

GEAR = """
BlueprintTemplate : struct.begin
   Type = EItemType::Other
   InvisibleInPlayerInventory = true
struct.end
Blueprint_Seva_1 : struct.begin {refkey=BlueprintTemplate}
   FittingWeaponsSIDs : struct.begin
      [0] = Seva_Armor
   struct.end
struct.end
Blueprint_Zubr_2 : struct.begin {refkey=BlueprintTemplate}
   FittingWeaponsSIDs : struct.begin
      [0] = GunZubr_PP
   struct.end
struct.end
Blueprint_Zubr_1 : struct.begin {refkey=BlueprintTemplate}
   FittingWeaponsSIDs : struct.begin
      [0] = GunZubr_PP
   struct.end
struct.end
Blueprint_Cut_1 : struct.begin {refkey=BlueprintTemplate}
   FittingWeaponsSIDs : struct.begin
      [0] = Cut_Armor
   struct.end
struct.end
GunZubr_PP : struct.begin
   Type = EItemType::Weapon
   ItemSlotType = EInventoryEquipmentSlot::PrimaryWeapon
   Icon = Texture2D'/Game/Inventory/T_inv_zubr.T_inv_zubr'
   StatisticIconImagePath = Texture2D'/Game/Stats/T_stat_zubr.T_stat_zubr'
struct.end
Seva_Armor : struct.begin
   Type = EItemType::Armor
   ItemSlotType = EInventoryEquipmentSlot::Body
struct.end
Cut_Armor : struct.begin
   Type = EItemType::Armor
   ItemSlotType = EInventoryEquipmentSlot::Body
struct.end
"""

UPGRADES = """
Rifling : struct.begin
   Text = sid_upgrades_Rifling_name
   Hint = sid_upgrades_Rifling_description
   RequiredItemPrototypeSIDs : struct.begin
      [0] = Blueprint_Zubr_1
   struct.end
struct.end
Weight : struct.begin
   Text = sid_upgrades_Weight_name
   RequiredItemPrototypeSIDs : struct.begin
      [0] = Blueprint_Zubr_1
   struct.end
struct.end
"""

STATISTICS = """
Blueprints : struct.begin
   Items : struct.begin
      [*] = Blueprint_Zubr_2
      [*] = Blueprint_Seva_1
      [*] = Blueprint_Cut_1
      [*] = Blueprint_Zubr_1
   struct.end
struct.end
"""

INVENTORY = """
GunZubr_PP : struct.begin
   Type = EItemType::Weapon
   GeneralWeaponSetup = ZubrSetup
   ItemGridWidth = 4
   ItemGridHeight = 2
   MaxStackCount = 999
   Cost = 9500.0
   Weight = 2.75
struct.end
Ammo_9x19 : struct.begin
   Type = EItemType::Ammo
   Caliber = EAmmoCaliber::A9x19
   ItemGridWidth = 2
   MaxStackCount = 300
struct.end
Bandage : struct.begin
   Type = EItemType::Consumable
   MaxStackCount = 20
struct.end
GrenadeF1 : struct.begin
   Type = EItemType::Grenade
   MaxStackCount = 300000
struct.end
AmmoVOG25 : struct.begin
   Type = EItemType::Ammo
   Caliber = EAmmoCaliber::AVOG
   MaxStackCount = 30
struct.end
ArtifactJelly : struct.begin
   Type = EItemType::Artifact
   MaxStackCount = 1
struct.end
QuestNote : struct.begin
   Type = EItemType::Consumable
   InvisibleInPlayerInventory = true
struct.end
"""

WEAPON_SETUPS = """
BaseSetup : struct.begin
   AmmoCaliber = EAmmoCaliber::None
struct.end
ZubrSetup : struct.begin {refkey=BaseSetup}
   AmmoCaliber = EAmmoCaliber::A9x19
   CompatibleAttachments : struct.begin {refkey=BaseSetup.CompatibleAttachments}
      [0] : struct.begin
         AttachPrototypeSID = Silencer
         WeaponSpecificIcon = Texture2D'/Game/Inv/T_zubr_silencer.T_zubr_silencer'
      struct.end
      [1] : struct.begin
         AttachPrototypeSID = Magazine
         WeaponSpecificIcon = Texture2D'/Game/Inv/T_zubr_mag.T_zubr_mag'
      struct.end
      [2] : struct.begin
         AttachPrototypeSID = Scope
         WeaponSpecificIcon = Texture2D'/Game/Inv/T_zubr_scope.T_zubr_scope'
      struct.end
   struct.end
   PreinstalledAttachmentsItemPrototypeSIDs : struct.begin
      [0] : struct.begin
         AttachSID = Scope
         bHiddenInInventory = true
      struct.end
      [1] : struct.begin
         AttachSID = Magazine
      struct.end
   struct.end
struct.end
ZubrVariantSetup : struct.begin {refkey=ZubrSetup}
   Weight = 3.0
struct.end
"""

RELATIONS = """
Default : struct.begin
   RelationLevelRanges : struct.begin
      [0] : struct.begin
         start = -9999
         end = -800
      struct.end
      [1] : struct.begin
         start = -799
         end = -201
      struct.end
      [2] : struct.begin
         start = -200
         end = 200
      struct.end
      [3] : struct.begin
         start = 201
         end = 9999
      struct.end
   struct.end
   Factions : struct.begin
      Player =
      Army =
      Duty = Army
      Bandits =
   struct.end
   Relations : struct.begin
      Army<->Player = 0
      Bandits<->Player = -800
      Duty<->Bandits = -500
   struct.end
struct.end
"""

TEXTS = {
    "sid_effects_Shown_name": "Radiation",
    "sid_items_Shell_name": "Shell",
    "sid_items_Shell_description": "Line one\r\n\r\n\r\n\r\nLine <b>two</b>",
    "sid_items_FakeShell_name": "Fake shell",
    "sid_items_mutpartspack_MutantPartHornhead_name": "Hornhead horn",
    "sid_items_mutpartspack_MutantPartHornhead_description": "A horn.",
    "sid_misc_statisticspack_pda_statictics_mutant_deer": "Hornhead",
    "sid_misc_statisticspack_pda_statictics_mutant_rat": "Rat",
    "sid_misc_answer_faction_Duty": "Duty",
    "sid_misc_answer_faction_Bandits": "Bandits",
    "sid_misc_Faction_Enemy_Name": "Hostile",
    "sid_misc_Faction_Dislike_Name": "Dislikes",
    "sid_misc_Faction_Neutral_Name": "Neutral",
    "sid_misc_Faction_Friend_Name": "Friendly",
    "sid_lscreen_Loading_screen_24_desc": "Duty <b>guards</b> the Zone.",
    "sid_locations_region_cement_factory_desc": "Duty guards the Zone.",
    "sid_items_GunZubr_PP_name": "Zubr-19",
    "sid_items_GunZubr_PP_description": "A compact SMG.",
    "sid_items_Seva_Armor_name": "SEVA Suit",
    "sid_misc_pda_reward_armor": "Armor",
    "sid_misc_pda_reward_weapon": "Weapons",
    "sid_upgrades_Rifling_name": "Extra Barrel Rifling",
    "sid_upgrades_Rifling_description": "Improves accuracy.",
    "sid_upgrades_Weight_name": "Counterweight",
    "sid_items_Ammo_9x19_name": "9x19 rounds",
    "sid_items_Bandage_name": "Bandage",
    "sid_items_ArtifactJelly_name": "Jelly",
    "sid_items_GrenadeF1_name": "F1 Grenade",
    "sid_items_AmmoVOG25_name": "VOG-25",
    "sid_items_QuestNote_name": "Note",
}


def prototypes(text):
    return build_codex.prototypes_from(build_codex.parse_config(text))


class BuildCodexTests(unittest.TestCase):
    def test_artifacts_inherit_group_by_localization_and_filter_hidden_effects(self):
        effects = {sid: build_codex.resolve(prototypes(EFFECTS), sid) for sid in prototypes(EFFECTS)}
        exclude_fake = lambda fields: fields.get("ArtifactType") == "EArtifactType::Fake"

        entries = build_codex.item_entries(prototypes(ITEMS), effects, TEXTS, "EItemType::Artifact", exclude_fake)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["sids"], ["Shell", "ShellVariant"])
        self.assertEqual(entries[0]["name"], "{sid_items_Shell_name}")
        self.assertEqual(entries[0]["bullets"], ["- {sid_effects_Shown_name} (Medium)"])
        self.assertIn(["Rarity", "Rare"], entries[0]["facts"])
        self.assertIn(["Value", "100 coupons"], entries[0]["facts"])
        self.assertEqual(build_codex.english(entries[0]["description"], TEXTS), "Line one\n\nLine two")
        self.assertEqual(entries[0]["icon"], "/Game/Inventory/T_inv_shell.T_inv_shell")

    def test_placeholder_sprite_icons_are_dropped(self):
        self.assertEqual(build_codex.icon_path(prototypes(ITEMS)["TemplateArtifact"]["fields"]), "")

    def test_mutants_link_trophies_by_localized_name_stem(self):
        entries = build_codex.mutant_entries(prototypes(ITEMS), TEXTS)
        hornhead, rat = entries

        self.assertEqual(hornhead["sids"], ["DeerLoot"])
        self.assertEqual(build_codex.english(hornhead["name"], TEXTS), "Hornhead")
        self.assertEqual(
            hornhead["facts"][:2],
            [["Trophy", "{sid_items_mutpartspack_MutantPartHornhead_name}"], ["Trophy value", "14,000 coupons"]],
        )
        self.assertEqual(rat["sids"], [])

    def test_mutants_picture_their_render_and_keep_the_trophy_icon_for_the_detail(self):
        renders = build_codex.mutant_renders(prototypes(OBJECTS))
        hornhead, rat = build_codex.mutant_entries(prototypes(ITEMS), TEXTS, renders)

        self.assertNotIn("sid_npc_soldier", renders)
        self.assertEqual(hornhead["icon"], "/Game/Stats/T_Deer_statisticbig.T_Deer_statisticbig")
        self.assertEqual(hornhead["image"], hornhead["icon"])
        self.assertEqual(hornhead["detailIcon"], "/Game/Inventory/T_inv_horn.T_inv_horn")
        self.assertEqual((rat["icon"], rat["image"]), ("", ""))

    def test_factions_take_badges_from_the_icon_table_with_default_fallback(self):
        rows = {
            "Default": {"Texture": {"ObjectPath": "/Game/Icons/T_icon_fraction_neutrals.0"}},
            "Duty": {"Texture": {"ObjectPath": "/Game/Icons/T_icon_fraction_duty.0"}},
        }

        with tempfile.TemporaryDirectory() as directory:
            table_path = Path(directory) / "FactionIconsDataTable.json"
            table_path.write_text(json.dumps([{"Name": "FactionIconsDataTable", "Rows": rows}]), encoding="utf-8")
            badges = build_codex.faction_badges(table_path)

        bandits, duty = build_codex.faction_entries(build_codex.parse_config(RELATIONS), TEXTS, badges)

        self.assertEqual(duty["icon"], "/Game/Icons/T_icon_fraction_duty.T_icon_fraction_duty")
        self.assertEqual(bandits["icon"], "/Game/Icons/T_icon_fraction_neutrals.T_icon_fraction_neutrals")
        self.assertEqual(build_codex.faction_badges(None), {})

    def test_factions_resolve_stances_through_parent_factions(self):
        entries = build_codex.faction_entries(build_codex.parse_config(RELATIONS), TEXTS)
        bandits, duty = entries

        self.assertEqual(bandits["facts"], [["Starting standing", "{sid_misc_Faction_Enemy_Name}"]])
        self.assertEqual(duty["facts"], [["Starting standing", "{sid_misc_Faction_Neutral_Name}"]])
        self.assertEqual(build_codex.english(duty["bullets"][0], TEXTS), "Bandits: Dislikes")

    def test_faction_lore_keeps_present_distinct_passages_in_curated_order(self):
        entries = build_codex.faction_entries(build_codex.parse_config(RELATIONS), TEXTS)
        bandits, duty = entries

        # The location text cleans to the tip's text, and the Bandits keys are absent here.
        self.assertEqual(duty["description"], "{sid_lscreen_Loading_screen_24_desc}")
        self.assertEqual(build_codex.english(duty["description"], TEXTS), "Duty guards the Zone.")
        self.assertEqual(bandits["description"], "")

    def test_blueprints_are_the_counted_set_titled_by_gear_and_ordered_by_class(self):
        counted = build_codex.statistics_blueprints(build_codex.parse_config(STATISTICS))
        entries = build_codex.blueprint_entries(prototypes(GEAR), prototypes(UPGRADES), TEXTS, counted)

        # The cut armor has no localized name, so its blueprint is skipped.
        self.assertEqual([item["id"] for item in entries], ["Blueprint_Zubr_1", "Blueprint_Zubr_2", "Blueprint_Seva_1"])
        zubr = entries[0]
        self.assertEqual(zubr["sids"], ["Blueprint_Zubr_1"])
        self.assertEqual(zubr["name"], "{sid_items_GunZubr_PP_name}")
        self.assertEqual(
            zubr["facts"],
            [
                ["Type", "{sid_misc_pda_reward_weapon}"],
                ["Unlocks", "{sid_upgrades_Rifling_name}, {sid_upgrades_Weight_name}"],
            ],
        )
        self.assertEqual(
            zubr["bullets"],
            ["{sid_upgrades_Rifling_name}: {sid_upgrades_Rifling_description}", "{sid_upgrades_Weight_name}"],
        )
        self.assertEqual((zubr["icon"], zubr["detailIcon"]), ("/Game/Inventory/T_inv_zubr.T_inv_zubr",) * 2)
        self.assertEqual(zubr["image"], "/Game/Stats/T_stat_zubr.T_stat_zubr")
        self.assertEqual(entries[2]["facts"], [["Type", "{sid_misc_pda_reward_armor}"]])

    def test_inventory_puts_guns_with_their_ammo_and_sizes_each_item_on_the_grid(self):
        entries = build_codex.inventory_entries(prototypes(INVENTORY), {}, TEXTS, prototypes(WEAPON_SETUPS))
        by_id = {item["id"]: item for item in entries}

        # Hidden items never show in the inventory, so the quest note is left out.
        self.assertEqual([item["id"] for item in entries], ["Ammo_9x19", "GrenadeF1", "AmmoVOG25", "GunZubr_PP", "ArtifactJelly", "Bandage"])
        self.assertEqual({by_id["Ammo_9x19"]["group"], by_id["GunZubr_PP"]["group"]}, {"Weapons & Ammo"})
        self.assertEqual(by_id["Bandage"]["group"], "Consumables")
        # Guns hold one per footprint whatever MaxStackCount says; the caliber pairs gun and ammo.
        # Cost and weight are raw per-item numbers for the item popup; missing ones are 0.
        self.assertEqual(
            by_id["GunZubr_PP"]["grid"],
            {
                "caliber": "A9x19",
                "cost": 9500.0,
                "height": 2,
                "iconLayers": ["/Game/Inv/T_zubr_mag.T_zubr_mag", "/Game/Inv/T_zubr_scope.T_zubr_scope"],
                "pane": 1,
                "stack": 1,
                "weight": 2.75,
                "width": 4,
            },
        )
        self.assertEqual(
            by_id["Ammo_9x19"]["grid"],
            {"caliber": "A9x19", "cost": 0.0, "height": 1, "iconLayers": [], "pane": 1, "stack": 300, "weight": 0.0, "width": 2},
        )
        self.assertEqual(
            by_id["Bandage"]["grid"],
            {"caliber": "", "cost": 0.0, "height": 1, "iconLayers": [], "pane": 1, "stack": 20, "weight": 0.0, "width": 1},
        )
        # Grenades and underbarrel launcher rounds get the grid beside the guns, apart from the
        # gun-fed ammo; artifacts stack every copy in one footprint.
        self.assertEqual((by_id["GrenadeF1"]["grid"]["pane"], by_id["GrenadeF1"]["grid"]["stack"]), (2, 300000))
        self.assertEqual((by_id["AmmoVOG25"]["grid"]["pane"], by_id["AmmoVOG25"]["grid"]["caliber"]), (2, "AVOG"))
        self.assertEqual((by_id["ArtifactJelly"]["grid"]["pane"], by_id["ArtifactJelly"]["grid"]["stack"]), (1, 9999))
        # Helmets share Armor's one grid with suits.
        self.assertEqual(build_codex.grid_pane("EItemType::Armor", {"ItemSlotType": "EInventoryEquipmentSlot::Head"}), 1)

        tab = build_codex.tab("inventory", "Inventory", entries, "Effects", group_owned=True)
        rendered = build_codex.render([tab], TEXTS)

        self.assertIn(
            'grid = { caliber = "A9x19", cost = 9500, height = 2, iconLayers = { '
            '"/Game/Inv/T_zubr_mag.T_zubr_mag", "/Game/Inv/T_zubr_scope.T_zubr_scope" }, '
            "pane = 1, stack = 1, weight = 2.75, width = 4 }",
            rendered,
        )
        self.assertIn('group = "Weapons & Ammo"', rendered)
        self.assertIn("groupOwned = true", rendered)
        self.assertIn("tracksInventory = true", rendered)

    def test_guns_draw_preinstalled_attachments_in_setup_order_inheriting_lists(self):
        setups = prototypes(WEAPON_SETUPS)
        variant = {"GeneralWeaponSetup": "ZubrVariantSetup", "Type": "EItemType::Weapon"}

        # Only preinstalled attachments draw, in CompatibleAttachments order; a setup without
        # its own lists takes its refkey parent's.
        self.assertEqual(
            build_codex.icon_layers(variant, setups),
            ["/Game/Inv/T_zubr_mag.T_zubr_mag", "/Game/Inv/T_zubr_scope.T_zubr_scope"],
        )
        self.assertEqual(build_codex.icon_layers({"GeneralWeaponSetup": "BaseSetup", "Type": "EItemType::Weapon"}, setups), [])

    def test_game_prototypes_add_every_dlc_file_and_resolve_against_the_base(self):
        with tempfile.TemporaryDirectory() as directory:
            decoded = Path(directory)
            deluxe = decoded / "DLCGameData" / "Deluxe"
            deluxe.mkdir(parents=True)
            (decoded / "ItemPrototypes.cfg").write_text(
                "Base_Armor : struct.begin\n   Type = EItemType::Armor\n   Cost = 10.0\nstruct.end\n",
                encoding="utf-8",
            )
            (deluxe / "ItemPrototypes.cfg").write_text(
                "Dlc_Armor : struct.begin {refkey=Base_Armor}\n   Cost = 20.0\nstruct.end\n"
                "Base_Armor : struct.begin\n   Type = EItemType::Other\nstruct.end\n",
                encoding="utf-8",
            )

            items = build_codex.game_prototypes(decoded, "ItemPrototypes.cfg")

        # The DLC adds its SID, inheriting from the base; the base keeps any SID both define.
        self.assertEqual(build_codex.resolve(items, "Dlc_Armor")["fields"]["Type"], "EItemType::Armor")
        self.assertEqual(build_codex.resolve(items, "Dlc_Armor")["fields"]["Cost"], "20.0")
        self.assertEqual(items["Base_Armor"]["fields"]["Type"], "EItemType::Armor")

    def test_unbalanced_config_is_rejected(self):
        with self.assertRaises(ValueError):
            build_codex.parse_config("Broken : struct.begin\n   Type = X\n")

    def test_rendered_lua_escapes_quotes_and_newlines(self):
        tab = build_codex.tab("notes", "Notes", [build_codex.entry("id", 'Say "hi"', "a\\b\nc")])
        rendered = build_codex.render([tab], {})

        self.assertIn('name = "Say \\"hi\\""', rendered)
        self.assertIn('description = "a\\\\b\\nc"', rendered)

    def test_rendered_lua_carries_english_fallbacks_for_referenced_keys_only(self):
        entries = [build_codex.entry("Shell", "{sid_items_Shell_name}", "{sid_items_Shell_description}")]
        tab = build_codex.tab("lore", "Lore", entries, description_first=True)
        rendered = build_codex.render([tab], TEXTS)

        self.assertIn('["sid_items_Shell_description"] = "Line one\\n\\nLine two"', rendered)
        self.assertIn('["sid_items_Shell_name"] = "Shell"', rendered)
        self.assertNotIn("sid_items_FakeShell_name", rendered)
        self.assertIn("descriptionFirst = true", rendered)


if __name__ == "__main__":
    unittest.main()
