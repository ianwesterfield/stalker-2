#include "SaveExtract.h"
#include <cstdio>
#include <cstdlib>
#include <initializer_list>

namespace
{
    using namespace ZoneCodexSave;

    constexpr std::uint32_t PlayerId = 0x38000000;
    constexpr std::uint32_t StashId = 0x38000001;
    constexpr std::uint32_t OtherId = 0x38000002;

    int failures = 0;

    void Check(bool condition, const char *what)
    {
        if (condition)
            return;

        std::printf("FAILED: %s\n", what);
        ++failures;
    }

    struct Record
    {
        std::uint32_t uid;
        std::uint8_t table;
        std::uint16_t name;
        std::uint32_t owner;
        std::int32_t quantity;
        std::uint32_t cell = 0;
    };

    class SaveBuilder
    {
    public:
        std::vector<std::uint8_t> bytes = std::vector<std::uint8_t>(9, 0);

        void U8(std::uint8_t value) { bytes.push_back(value); }

        void U16(std::uint16_t value)
        {
            U8(static_cast<std::uint8_t>(value));
            U8(static_cast<std::uint8_t>(value >> 8));
        }

        void U32(std::uint32_t value)
        {
            U16(static_cast<std::uint16_t>(value));
            U16(static_cast<std::uint16_t>(value >> 16));
        }

        void Text(std::string_view text) { bytes.insert(bytes.end(), text.begin(), text.end()); }

        void Name(std::string_view name)
        {
            U16(static_cast<std::uint16_t>(name.size()));
            Text(name);
        }

        void Stash(std::uint32_t stashId)
        {
            Text(Marker("class UItemManager"));
            U32(stashId);
        }

        // Each record is followed by filler and its uid again, as the game writes it.
        void Items(std::initializer_list<Record> records)
        {
            Text(Marker("struct FModelItem"));
            U32(static_cast<std::uint32_t>(records.size()));

            for (const auto &record : records)
            {
                U32(record.uid);
                U32(0x3F800000);
                U8(record.table);
                U16(record.name);
                U32(record.cell);
                U32(record.owner);
                U32(static_cast<std::uint32_t>(record.quantity));
                U32(0);
                U32(record.uid);
            }

            Text(Marker("struct FModelItemContainer"));
        }

        // The name region runs to the end of the save; its offset lives at byte 5.
        void NameSets(std::initializer_list<std::initializer_list<std::initializer_list<std::string_view>>> sets)
        {
            const auto offset = static_cast<std::uint32_t>(bytes.size());
            std::memcpy(bytes.data() + Layout::NameRegionOffset, &offset, sizeof(offset));

            for (const auto &tables : sets)
            {
                U16(static_cast<std::uint16_t>(tables.size()));

                for (const auto &table : tables)
                {
                    U16(static_cast<std::uint16_t>(table.size()));

                    for (const auto name : table)
                        Name(name);
                }
            }
        }
    };

    std::vector<std::uint8_t> StandardSave(std::initializer_list<Record> records)
    {
        SaveBuilder save;
        save.Stash(StashId);
        save.Items(records);
        save.NameSets({{{"Ignored"}}, {{"Medkit", "Blueprint_D12_Upgrade_2", "Bad Name\"", "A045D"}}});
        return save.bytes;
    }

    void SumsCarriedAndStashPerSid()
    {
        const auto save = StandardSave({{0x30000001, 0, 0, PlayerId, 3},
                                        {0x30000002, 0, 0, PlayerId, 2},
                                        {0x30000003, 0, 0, StashId, 7},
                                        {0x30000004, 0, 3, StashId, 685},
                                        {0x30000005, 0, 1, PlayerId, 1}});
        Extract extract;
        std::string error;

        Check(ParseSlot(save, extract, error), "standard save parses");
        Check(extract.stashId == StashId, "stash id comes from UItemManager");
        Check(extract.carried["Medkit"] == 5, "carried records are summed");
        Check(extract.stash["Medkit"] == 7, "stash is counted apart from carried");
        Check(extract.stash["A045D"] == 685, "stash ammo is counted");
        Check(extract.found.contains("Blueprint_D12_Upgrade_2"), "an owned blueprint counts as found");
    }

    void IgnoresOtherOwnersDuplicatesAndEmptyStacks()
    {
        const auto save = StandardSave({{0x30000001, 0, 0, PlayerId, 3},
                                        {0x30000001, 0, 0, PlayerId, 3},
                                        {0x30000002, 0, 0, OtherId, 50},
                                        {0x30000003, 0, 0, StashId, 0},
                                        {0x30000004, 0, 3, PlayerId, -4}});
        Extract extract;
        std::string error;

        Check(ParseSlot(save, extract, error), "save with foreign items parses");
        Check(extract.itemRecords == 4, "a repeated uid is one record");
        Check(extract.carried.size() == 1 && extract.carried["Medkit"] == 3, "only the player's positive stacks count");
        Check(extract.stash.empty(), "an empty stash stack is dropped");
    }

    void CountsOffGridInventoryItemsAsEquipped()
    {
        constexpr std::uint32_t OffGrid = 0xFFFFFFFF;
        const auto save = StandardSave({{0x30000001, 0, 3, PlayerId, 1, OffGrid},
                                        {0x30000002, 0, 3, PlayerId, 4},
                                        {0x30000003, 0, 0, StashId, 2, OffGrid},
                                        {0x30000004, 0, 1, PlayerId, 1, OffGrid}});
        Extract extract;
        std::string error;

        Check(ParseSlot(save, extract, error), "save with equipped items parses");
        Check(extract.carried["A045D"] == 5, "equipped items still count as carried");
        Check(extract.equipped.size() == 1 && extract.equipped["A045D"] == 1,
              "only off-grid inventory items count as equipped, never stash or blueprints");
    }

    void SkipsNamesThatAreNotIdentifiers()
    {
        const auto save = StandardSave({{0x30000001, 0, 2, PlayerId, 1}, {0x30000002, 0, 0, PlayerId, 1}});
        Extract extract;
        std::string error;

        Check(ParseSlot(save, extract, error), "save with an odd name parses");
        Check(!extract.carried.contains("Bad Name\""), "a non-identifier name never reaches the extract");
        Check(extract.carried["Medkit"] == 1, "valid neighbours still count");
    }

    void RejectsBrokenLayouts()
    {
        Extract extract;
        std::string error;
        auto save = StandardSave({{0x30000001, 0, 0, PlayerId, 1}});
        const std::uint32_t badOffset = static_cast<std::uint32_t>(save.size() + 10);
        std::memcpy(save.data() + Layout::NameRegionOffset, &badOffset, sizeof(badOffset));
        Check(!ParseSlot(save, extract, error) && !error.empty(), "a name region past the end is rejected");

        SaveBuilder truncated;
        truncated.Stash(StashId);
        truncated.Items({{0x30000001, 0, 0, PlayerId, 1}});
        truncated.NameSets({{{"Medkit"}}});
        truncated.bytes.pop_back();
        error.clear();
        Check(!ParseSlot(truncated.bytes, extract, error) && !error.empty(), "a truncated name table is rejected");

        SaveBuilder noManager;
        noManager.Items({{0x30000001, 0, 0, PlayerId, 1}});
        noManager.NameSets({{{"Medkit"}}});
        error.clear();
        Check(!ParseSlot(noManager.bytes, extract, error) && !error.empty(), "a save without UItemManager is rejected");

        SaveBuilder noItems;
        noItems.Stash(StashId);
        noItems.NameSets({{{"Medkit"}}});
        error.clear();
        Check(!ParseSlot(noItems.bytes, extract, error) && !error.empty(), "a save without items is rejected");
    }

    void ReadsCampaignBlueprintsInsideAnalyticsOnly()
    {
        SaveBuilder campaign;
        campaign.Name("Unrelated");
        campaign.Name("Blueprint_Before_Analytics");
        campaign.Name("Analytics");
        campaign.Name("Blueprint_GunM10_Upgrade_1");
        campaign.Name("Blueprint_D12_Upgrade_2");
        campaign.Name("CampaignExtension");
        campaign.Name("Blueprint_After_Analytics");
        std::set<std::string> found;

        ParseCampaign(campaign.bytes, found);
        Check(found == std::set<std::string>{"Blueprint_D12_Upgrade_2", "Blueprint_GunM10_Upgrade_1"},
              "only blueprints between Analytics and the next section count");
    }

    void WritesDataOnlyLua()
    {
        Extract extract;
        extract.carried["Medkit"] = 5;
        extract.equipped["GunArev_ST"] = 1;
        extract.found.insert("Blueprint_D12_Upgrade_2");
        extract.stash["A045D"] = 685;

        const auto lua = ToLua(extract, "Slot \"1\"\n.sav", 1700000000);
        Check(lua.find("        [\"Medkit\"] = 5,\n") != std::string::npos, "carried counts are written");
        Check(lua.find("    equipped = {\n        [\"GunArev_ST\"] = 1,\n") != std::string::npos, "equipped counts are written");
        Check(lua.find("        [\"Blueprint_D12_Upgrade_2\"] = true,\n") != std::string::npos, "found blueprints are written");
        Check(lua.find("        [\"A045D\"] = 685,\n") != std::string::npos, "stash counts are written");
        Check(lua.find("    saveFile = \"Slot1.sav\",\n") != std::string::npos, "the save name is sanitised");
        Check(lua.find("    savedAt = 1700000000,\n") != std::string::npos, "the save time is written");
        Check(lua.find("    version = 1,\n") != std::string::npos, "the format version is written");
    }
}

int main()
{
    SumsCarriedAndStashPerSid();
    IgnoresOtherOwnersDuplicatesAndEmptyStacks();
    CountsOffGridInventoryItemsAsEquipped();
    SkipsNamesThatAreNotIdentifiers();
    RejectsBrokenLayouts();
    ReadsCampaignBlueprintsInsideAnalyticsOnly();
    WritesDataOnlyLua();

    if (failures)
        return EXIT_FAILURE;

    std::puts("SaveExtract tests passed.");
    return EXIT_SUCCESS;
}
