// Offline check of the in-game reader: maps the game executable without running it, locates its
// Oodle decoder the same way the plugin does, and prints the extract a save would produce.
// Usage: SaveExtractTool.exe <Stalker2-Win64-Shipping.exe> <slot .sav> [CampaignsSave.sav]
#include "SaveReader.h"
#include <cstdio>

// Oodle calls a few CRT functions such as memset. The game's loader binds them in game; here,
// only System32 libraries are bound, so nothing from the game folder runs.
static void BindSystemImports(std::uintptr_t base)
{
    const auto *nt = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(base + reinterpret_cast<const IMAGE_DOS_HEADER *>(base)->e_lfanew);
    const auto &importTable = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];

    for (auto *descriptor = reinterpret_cast<const IMAGE_IMPORT_DESCRIPTOR *>(base + importTable.VirtualAddress);
         descriptor->Name; ++descriptor)
    {
        const auto *libraryName = reinterpret_cast<const char *>(base + descriptor->Name);
        const HMODULE library = LoadLibraryExA(libraryName, nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);

        if (!library)
            continue;

        auto *names = reinterpret_cast<const IMAGE_THUNK_DATA64 *>(base + descriptor->OriginalFirstThunk);
        auto *slots = reinterpret_cast<IMAGE_THUNK_DATA64 *>(base + descriptor->FirstThunk);

        for (; names->u1.AddressOfData; ++names, ++slots)
        {
            const auto *symbol = IMAGE_SNAP_BY_ORDINAL64(names->u1.Ordinal)
                                     ? reinterpret_cast<const char *>(IMAGE_ORDINAL64(names->u1.Ordinal))
                                     : reinterpret_cast<const IMAGE_IMPORT_BY_NAME *>(base + names->u1.AddressOfData)->Name;
            const auto address = GetProcAddress(library, symbol);
            DWORD protection{};

            if (address && VirtualProtect(slots, sizeof(*slots), PAGE_READWRITE, &protection))
            {
                slots->u1.Function = reinterpret_cast<ULONGLONG>(address);
                VirtualProtect(slots, sizeof(*slots), protection, &protection);
            }
        }
    }
}

int wmain(int argumentCount, wchar_t **arguments)
{
    if (argumentCount < 3)
    {
        std::fputs("usage: SaveExtractTool <game exe> <slot .sav> [CampaignsSave.sav]\n", stderr);
        return 2;
    }

    const HMODULE image = LoadLibraryExW(arguments[1], nullptr, DONT_RESOLVE_DLL_REFERENCES);

    if (!image)
    {
        std::fprintf(stderr, "cannot map the game executable (error %lu)\n", GetLastError());
        return 1;
    }

    std::string report;
    const auto base = reinterpret_cast<std::uintptr_t>(image);
    const auto *nt = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(base + reinterpret_cast<const IMAGE_DOS_HEADER *>(base)->e_lfanew);
    const auto &unwindTable = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];

    // A mapping without references resolved has no registered unwind table, so faults inside the
    // game's code could not reach the decoder's exception handler.
    RtlAddFunctionTable(reinterpret_cast<PRUNTIME_FUNCTION>(base + unwindTable.VirtualAddress),
                        unwindTable.Size / sizeof(RUNTIME_FUNCTION), base);
    BindSystemImports(base);

    const auto decompress = ZoneCodexSave::LocateOodle(base, report);
    std::fprintf(stderr, "%s\n", report.c_str());

    if (!decompress)
        return 1;

    ZoneCodexSave::Extract extract;
    std::string error;
    std::string campaignNote;
    const std::wstring campaignPath = argumentCount > 3 ? arguments[3] : L"";

    if (!ZoneCodexSave::ReadExtract(decompress, arguments[2], campaignPath, extract, error, campaignNote))
    {
        std::fprintf(stderr, "extract failed: %s\n", error.c_str());
        return 1;
    }

    if (!campaignNote.empty())
        std::fprintf(stderr, "%s\n", campaignNote.c_str());

    std::fprintf(stderr, "%zu item records; stash %08X; %zu carried kinds, %zu stash kinds, %zu blueprints found\n",
                 extract.itemRecords, extract.stashId, extract.carried.size(), extract.stash.size(),
                 extract.found.size());
    std::fputs(ZoneCodexSave::ToLua(extract, "offline.sav", 0).c_str(), stdout);
    return 0;
}
