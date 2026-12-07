// Reads Skif's items out of a decompressed STALKER 2 save. Platform-neutral so tests can feed it
// synthetic buffers. Layout verified on Steam 2.1.0 saves; every read is bounds-checked, and an
// unexpected layout is reported rather than guessed around.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <map>
#include <set>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace ZoneCodexSave
{
    using Bytes = std::span<const std::uint8_t>;

    struct Extract
    {
        std::map<std::string, std::int64_t> carried;
        std::map<std::string, std::int64_t> equipped;
        std::set<std::string> found;
        std::size_t itemRecords = 0;
        std::map<std::string, std::int64_t> stash;
        std::uint32_t stashId = 0;
    };

    namespace Layout
    {
        constexpr std::uint32_t ContainerType = 0x38000000u;
        constexpr std::uint32_t ItemType = 0x30000000u;
        constexpr std::uint32_t TypeMask = 0xF8000000u;

        // The first container the game creates is the player's inventory; UItemManager stores the
        // personal stash's id first.
        constexpr std::uint32_t PlayerInventoryId = ContainerType;

        // Item record: uid u32, u32, name table u8, name index u16, grid cell u32, owner u32,
        // quantity i32. The uid repeats shortly after, which anchors a real record.
        constexpr std::size_t RecordSize = 23;
        constexpr std::size_t NameTableOffset = 8;
        constexpr std::size_t NameIndexOffset = 9;
        constexpr std::size_t GridCellOffset = 11;
        constexpr std::size_t OwnerOffset = 15;
        constexpr std::size_t QuantityOffset = 19;
        constexpr std::size_t UidRepeatWindow = 40;

        // Backpack items outside the grid are the ones in equipment slots: weapons, armor,
        // helmet, detector, binoculars, NVG, and belt artifacts.
        constexpr std::uint32_t OffGridCell = 0xFFFFFFFFu;

        constexpr std::size_t NameRegionOffset = 5;
        constexpr std::size_t MaxNameSets = 8;
    }

    inline bool ReadU16(Bytes data, std::size_t offset, std::uint16_t &value)
    {
        if (offset > data.size() || data.size() - offset < sizeof(value))
            return false;

        std::memcpy(&value, data.data() + offset, sizeof(value));
        return true;
    }

    inline bool ReadU32(Bytes data, std::size_t offset, std::uint32_t &value)
    {
        if (offset > data.size() || data.size() - offset < sizeof(value))
            return false;

        std::memcpy(&value, data.data() + offset, sizeof(value));
        return true;
    }

    inline bool IsIdentifierCharacter(char character)
    {
        return (character >= 'A' && character <= 'Z') || (character >= 'a' && character <= 'z') ||
               (character >= '0' && character <= '9') || character == '_';
    }

    // Item ids are plain identifiers; anything else is skipped so the Lua output stays data.
    inline bool IsSid(std::string_view text)
    {
        return !text.empty() && text.size() <= 128 && std::all_of(text.begin(), text.end(), IsIdentifierCharacter);
    }

    inline std::size_t Find(Bytes data, std::string_view needle, std::size_t from = 0, std::size_t to = SIZE_MAX)
    {
        to = std::min(to, data.size());

        if (from >= to || needle.size() > to - from)
            return SIZE_MAX;

        const auto begin = data.begin() + static_cast<std::ptrdiff_t>(from);
        const auto end = data.begin() + static_cast<std::ptrdiff_t>(to);
        const auto hit = std::search(begin, end, needle.begin(), needle.end(),
                                     [](std::uint8_t byte, char character)
                                     { return byte == static_cast<std::uint8_t>(character); });

        return hit == end ? SIZE_MAX : static_cast<std::size_t>(hit - data.begin());
    }

    // A section marker as the save writes it: u16 length, then the class or struct name.
    inline std::string Marker(std::string_view name)
    {
        std::string marker(2, '\0');
        marker[0] = static_cast<char>(name.size() & 0xFF);
        marker[1] = static_cast<char>(name.size() >> 8);
        marker += name;
        return marker;
    }

    using NameTables = std::vector<std::vector<std::string>>;

    // The name region at the end of the save holds sets of u16-counted tables of u16-length
    // strings and must end exactly at the end of the save. Item records use the last set.
    inline bool ReadNameTables(Bytes data, NameTables &tables, std::string &error)
    {
        std::uint32_t offset{};

        if (!ReadU32(data, Layout::NameRegionOffset, offset) || offset >= data.size())
        {
            error = "name region offset out of range";
            return false;
        }

        std::size_t cursor = offset;
        std::size_t setCount = 0;

        while (cursor < data.size())
        {
            if (++setCount > Layout::MaxNameSets)
            {
                error = "too many name sets";
                return false;
            }

            std::uint16_t tableCount{};

            if (!ReadU16(data, cursor, tableCount))
            {
                error = "truncated name set";
                return false;
            }

            cursor += 2;
            tables.assign(tableCount, {});

            for (auto &table : tables)
            {
                std::uint16_t nameCount{};

                if (!ReadU16(data, cursor, nameCount))
                {
                    error = "truncated name table";
                    return false;
                }

                cursor += 2;
                table.reserve(nameCount);

                for (std::uint16_t nameIndex = 0; nameIndex < nameCount; ++nameIndex)
                {
                    std::uint16_t length{};

                    if (!ReadU16(data, cursor, length) || data.size() - cursor - 2 < length)
                    {
                        error = "truncated name";
                        return false;
                    }

                    table.emplace_back(reinterpret_cast<const char *>(data.data() + cursor + 2), length);
                    cursor += 2 + static_cast<std::size_t>(length);
                }
            }
        }

        if (tables.empty())
        {
            error = "no name tables";
            return false;
        }

        return true;
    }

    inline bool ReadStashId(Bytes data, std::uint32_t &stashId, std::string &error)
    {
        const auto marker = Marker("class UItemManager");
        const auto at = Find(data, marker);

        if (at == SIZE_MAX || !ReadU32(data, at + marker.size(), stashId) ||
            (stashId & Layout::TypeMask) != Layout::ContainerType || stashId == Layout::PlayerInventoryId)
        {
            error = "UItemManager stash id not found";
            return false;
        }

        return true;
    }

    // Sums item quantities owned directly by the player's inventory and personal stash, and the
    // inventory's equipped subset.
    inline bool ParseSlot(Bytes data, Extract &extract, std::string &error)
    {
        NameTables tables;

        if (!ReadNameTables(data, tables, error) || !ReadStashId(data, extract.stashId, error))
            return false;

        const auto itemMarker = Marker("struct FModelItem");
        const auto start = Find(data, itemMarker);

        if (start == SIZE_MAX)
        {
            error = "FModelItem section not found";
            return false;
        }

        auto end = Find(data, Marker("struct FModelItemContainer"), start);

        if (end == SIZE_MAX)
            end = data.size();

        std::set<std::uint32_t> seenUids;
        std::size_t cursor = start + itemMarker.size();

        while (cursor + Layout::RecordSize <= end)
        {
            std::uint32_t uid{};
            std::uint16_t nameIndex{};
            ReadU32(data, cursor, uid);
            ReadU16(data, cursor + Layout::NameIndexOffset, nameIndex);

            const auto table = data[cursor + Layout::NameTableOffset];
            const bool isCandidate = (uid & Layout::TypeMask) == Layout::ItemType && table < tables.size() &&
                                     nameIndex < tables[table].size();

            if (!isCandidate)
            {
                ++cursor;
                continue;
            }

            const std::string_view uidBytes(reinterpret_cast<const char *>(data.data() + cursor), sizeof(uid));
            const auto repeatFrom = cursor + Layout::RecordSize;

            if (Find(data, uidBytes, repeatFrom, std::min(end, repeatFrom + Layout::UidRepeatWindow)) == SIZE_MAX)
            {
                ++cursor;
                continue;
            }

            std::uint32_t gridCell{};
            std::uint32_t owner{};
            std::uint32_t quantityBits{};
            ReadU32(data, cursor + Layout::GridCellOffset, gridCell);
            ReadU32(data, cursor + Layout::OwnerOffset, owner);
            ReadU32(data, cursor + Layout::QuantityOffset, quantityBits);

            const auto quantity = static_cast<std::int32_t>(quantityBits);
            const auto &sid = tables[table][nameIndex];

            if (seenUids.insert(uid).second)
            {
                ++extract.itemRecords;

                const bool isPlayers = owner == Layout::PlayerInventoryId || owner == extract.stashId;

                if (isPlayers && quantity > 0 && IsSid(sid))
                {
                    auto &counts = owner == Layout::PlayerInventoryId ? extract.carried : extract.stash;
                    counts[sid] += quantity;

                    if (sid.starts_with("Blueprint_"))
                        extract.found.insert(sid);
                    else if (owner == Layout::PlayerInventoryId && gridCell == Layout::OffGridCell)
                        extract.equipped[sid] += quantity;
                }
            }

            cursor += Layout::RecordSize;
        }

        if (extract.itemRecords == 0)
        {
            error = "no item records";
            return false;
        }

        return true;
    }

    // CampaignsSave.sav records every blueprint picked up as a length-prefixed name between its
    // Analytics block and the next campaign section, even ones picked up after the last slot save.
    inline void ParseCampaign(Bytes data, std::set<std::string> &found)
    {
        const auto analytics = Find(data, Marker("Analytics"));

        if (analytics == SIZE_MAX)
            return;

        auto end = data.size();

        for (const auto *section : {"CampaignExtension", "SaveSlotStorage", "CampaignDifficulties"})
            end = std::min(end, Find(data, section, analytics));

        constexpr std::string_view prefix = "Blueprint_";

        for (auto at = Find(data, prefix, analytics, end); at != SIZE_MAX; at = Find(data, prefix, at + 1, end))
        {
            std::uint16_t length{};

            if (at < 2 || !ReadU16(data, at - 2, length) || length > end - at)
                continue;

            const std::string_view sid(reinterpret_cast<const char *>(data.data() + at), length);

            if (IsSid(sid))
                found.emplace(sid);
        }
    }

    inline void AppendCounts(std::string &lua, const char *name, const std::map<std::string, std::int64_t> &counts)
    {
        lua += "    ";
        lua += name;
        lua += " = {\n";

        for (const auto &[sid, quantity] : counts)
            lua += "        [\"" + sid + "\"] = " + std::to_string(quantity) + ",\n";

        lua += "    },\n";
    }

    // Data-only Lua; ZoneCodex loads it into an empty environment. Keys are validated SIDs, and the
    // save name keeps only identifier characters and dots.
    inline std::string ToLua(const Extract &extract, std::string_view saveFile, std::int64_t savedAt)
    {
        std::string safeName;

        for (const char character : saveFile)
        {
            if (IsIdentifierCharacter(character) || character == '.')
                safeName += character;
        }

        std::string lua = "-- Written by ZoneCodexSave.asi from the newest save; overwritten on every save.\nreturn {\n";
        AppendCounts(lua, "carried", extract.carried);
        AppendCounts(lua, "equipped", extract.equipped);
        lua += "    found = {\n";

        for (const auto &sid : extract.found)
            lua += "        [\"" + sid + "\"] = true,\n";

        lua += "    },\n";
        lua += "    saveFile = \"" + safeName + "\",\n";
        lua += "    savedAt = " + std::to_string(savedAt) + ",\n";
        AppendCounts(lua, "stash", extract.stash);
        lua += "    version = 1,\n}\n";
        return lua;
    }
}
