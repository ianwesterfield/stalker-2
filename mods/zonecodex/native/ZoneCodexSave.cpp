// ZoneCodexSave.asi: whenever the game writes a save, decodes the newest slot save (plus
// CampaignsSave.sav) with the game's own Oodle and writes Skif's carried, stashed, and found
// blueprint counts to ue4ss\Mods\ZoneCodex\save_extract.lua. Reads save files only; never touches
// game memory beyond calling the decompressor.
#include "SaveReader.h"
#include <exception>

namespace
{
    namespace Timing
    {
        constexpr DWORD PollMilliseconds = 3000;
    }

    namespace Paths
    {
        constexpr wchar_t LogName[] = L"ZoneCodexSave.log";
        constexpr wchar_t ModDirectory[] = L"ue4ss\\Mods\\ZoneCodex";
        constexpr wchar_t ExtractName[] = L"save_extract.lua";
        constexpr wchar_t SavedRoot[] = L"Stalker2\\Saved";
        constexpr wchar_t SlotDirectory[] = L"SaveGames\\Data";
        constexpr wchar_t CampaignFile[] = L"SaveGames\\CampaignsSave.sav";
    }

    // Seconds between 1601-01-01 (FILETIME) and 1970-01-01 (Unix), in 100 ns ticks.
    constexpr std::uint64_t UnixEpochTicks = 116444736000000000ull;
    constexpr std::uint64_t TicksPerSecond = 10000000ull;

    HANDLE logFile = INVALID_HANDLE_VALUE;

    void Log(const std::string &message)
    {
        SYSTEMTIME time{};
        GetLocalTime(&time);
        char stamp[16]{};
        sprintf_s(stamp, "[%02u:%02u:%02u] ", time.wHour, time.wMinute, time.wSecond);

        const std::string line = stamp + message + "\r\n";
        OutputDebugStringA(line.c_str());

        if (logFile != INVALID_HANDLE_VALUE)
        {
            DWORD written{};
            WriteFile(logFile, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);
        }
    }

    std::string Narrow(const std::wstring &text)
    {
        std::string result;

        for (const wchar_t character : text)
            result += character < 0x80 ? static_cast<char>(character) : '?';

        return result;
    }

    std::uint64_t Ticks(const FILETIME &time)
    {
        return (static_cast<std::uint64_t>(time.dwHighDateTime) << 32) | time.dwLowDateTime;
    }

    struct SaveFile
    {
        std::wstring campaignPath;
        std::wstring name;
        std::wstring path;
        std::uint64_t size = 0;
        std::uint64_t writeTicks = 0;
    };

    struct SaveSignature
    {
        std::uint64_t campaignTicks = 0;
        std::wstring path;
        std::uint64_t size = 0;
        std::uint64_t writeTicks = 0;

        bool operator==(const SaveSignature &) const = default;
    };

    std::uint64_t WriteTicks(const std::wstring &path)
    {
        WIN32_FILE_ATTRIBUTE_DATA attributes{};

        if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &attributes))
            return 0;

        return Ticks(attributes.ftLastWriteTime);
    }

    // Saved\<platform>\SaveGames\Data\*.sav; the newest file across platforms is the save just written.
    bool FindNewestSave(const std::wstring &savedRoot, SaveFile &newest)
    {
        WIN32_FIND_DATAW platform{};
        HANDLE platforms = FindFirstFileW((savedRoot + L"\\*").c_str(), &platform);

        if (platforms == INVALID_HANDLE_VALUE)
            return false;

        bool found = false;

        do
        {
            const std::wstring platformName = platform.cFileName;

            if (!(platform.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || platformName == L"." || platformName == L"..")
                continue;

            const std::wstring platformRoot = savedRoot + L"\\" + platformName + L"\\";
            const std::wstring slotRoot = platformRoot + Paths::SlotDirectory + L"\\";
            WIN32_FIND_DATAW slot{};
            HANDLE slots = FindFirstFileW((slotRoot + L"*.sav").c_str(), &slot);

            if (slots == INVALID_HANDLE_VALUE)
                continue;

            do
            {
                const auto writeTicks = Ticks(slot.ftLastWriteTime);

                if ((slot.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || writeTicks <= newest.writeTicks)
                    continue;

                newest.campaignPath = platformRoot + Paths::CampaignFile;
                newest.name = slot.cFileName;
                newest.path = slotRoot + slot.cFileName;
                newest.size = (static_cast<std::uint64_t>(slot.nFileSizeHigh) << 32) | slot.nFileSizeLow;
                newest.writeTicks = writeTicks;
                found = true;
            } while (FindNextFileW(slots, &slot));

            FindClose(slots);
        } while (FindNextFileW(platforms, &platform));

        FindClose(platforms);
        return found;
    }

    // Written beside the old file and swapped in, so ZoneCodex never reads a partial extract.
    bool WriteExtract(const std::wstring &path, const std::string &lua, std::string &error)
    {
        const std::wstring temporary = path + L".tmp";
        HANDLE file = CreateFileW(temporary.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);

        if (file == INVALID_HANDLE_VALUE)
        {
            error = "cannot create extract (error " + std::to_string(GetLastError()) + ")";
            return false;
        }

        DWORD written{};
        const bool complete = WriteFile(file, lua.data(), static_cast<DWORD>(lua.size()), &written, nullptr) &&
                              written == lua.size();
        CloseHandle(file);

        if (!complete || !MoveFileExW(temporary.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
        {
            error = "cannot replace extract (error " + std::to_string(GetLastError()) + ")";
            DeleteFileW(temporary.c_str());
            return false;
        }

        return true;
    }

    // One attempt for a stable save; false means "try again on the next poll".
    bool Publish(ZoneCodexSave::OodleDecompress decompress, const SaveFile &save, const std::wstring &extractPath,
                 bool &retryable)
    {
        const auto started = GetTickCount64();
        ZoneCodexSave::Extract extract;
        std::string error;
        std::string campaignNote;

        if (!ZoneCodexSave::ReadExtract(decompress, save.path, save.campaignPath, extract, error, campaignNote))
        {
            // A save still held open by the game reports a sharing violation; anything else is a
            // layout or decode problem that retrying the same file will not fix.
            retryable = error.find("error 32)") != std::string::npos;

            if (!retryable)
                Log("Skipped " + Narrow(save.name) + ": " + error + ".");

            return false;
        }

        const auto savedAt = static_cast<std::int64_t>((save.writeTicks - UnixEpochTicks) / TicksPerSecond);
        const auto lua = ZoneCodexSave::ToLua(extract, Narrow(save.name), savedAt);

        if (!WriteExtract(extractPath, lua, error))
        {
            retryable = true;
            Log("Extract not written: " + error + ".");
            return false;
        }

        if (!campaignNote.empty())
            Log(campaignNote + ".");

        char summary[256]{};
        sprintf_s(summary,
                  "Extracted %s: %zu carried kinds (%zu equipped), %zu stash kinds, %zu blueprints found (%llu ms).",
                  Narrow(save.name).c_str(), extract.carried.size(), extract.equipped.size(), extract.stash.size(),
                  extract.found.size(), GetTickCount64() - started);
        Log(summary);
        return true;
    }

    std::wstring ModuleDirectory(HMODULE module)
    {
        wchar_t path[MAX_PATH]{};
        const auto length = GetModuleFileNameW(module, path, MAX_PATH);

        if (!length || length >= MAX_PATH - 1)
            return {};

        std::wstring directory(path, length);
        const auto slash = directory.find_last_of(L'\\');
        return slash == std::wstring::npos ? std::wstring{} : directory.substr(0, slash);
    }

    void Run(HMODULE module)
    {
        const auto pluginDirectory = ModuleDirectory(module);

        if (pluginDirectory.empty())
            return;

        logFile = CreateFileW((pluginDirectory + L"\\" + Paths::LogName).c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                              CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        Log("Starting: mirrors the newest save into ZoneCodex's inventory and blueprint views.");

        std::string report;
        const auto decompress = ZoneCodexSave::LocateOodle(reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)), report);
        Log(report + ".");

        if (!decompress)
        {
            Log("DISABLED: the game's Oodle decompressor was not found; ZoneCodex shows live carried counts only.");
            return;
        }

        const auto modDirectory = ModuleDirectory(GetModuleHandleW(nullptr)) + L"\\" + Paths::ModDirectory;
        const DWORD modAttributes = GetFileAttributesW(modDirectory.c_str());

        if (modAttributes == INVALID_FILE_ATTRIBUTES || !(modAttributes & FILE_ATTRIBUTE_DIRECTORY))
        {
            Log("DISABLED: ZoneCodex is not installed at " + Narrow(modDirectory) + ".");
            return;
        }

        wchar_t localAppData[MAX_PATH]{};
        const auto localLength = GetEnvironmentVariableW(L"LOCALAPPDATA", localAppData, MAX_PATH);

        if (!localLength || localLength >= MAX_PATH)
        {
            Log("DISABLED: LOCALAPPDATA is not set.");
            return;
        }

        const std::wstring savedRoot = std::wstring(localAppData) + L"\\" + Paths::SavedRoot;
        const std::wstring extractPath = modDirectory + L"\\" + Paths::ExtractName;
        SaveSignature published;
        SaveSignature pending;
        Log("ACTIVE: watching " + Narrow(savedRoot) + " every 3 s.");

        for (;; Sleep(Timing::PollMilliseconds))
        {
            SaveFile save;

            if (!FindNewestSave(savedRoot, save))
                continue;

            const SaveSignature current{WriteTicks(save.campaignPath), save.path, save.size, save.writeTicks};

            if (current == published)
                continue;

            // Unchanged across two polls means the game has finished writing it.
            if (!(current == pending))
            {
                pending = current;
                continue;
            }

            bool retryable = false;

            if (Publish(decompress, save, extractPath, retryable) || !retryable)
                published = current;
        }
    }

    DWORD WINAPI Start(void *module)
    {
        try
        {
            Run(static_cast<HMODULE>(module));
        }
        catch (const std::exception &exception)
        {
            Log(std::string("STOPPED: ") + exception.what() + ".");
        }

        return 0;
    }
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH)
    {
        DisableThreadLibraryCalls(module);
        HMODULE pinned{};

        // The watcher thread runs for the process lifetime, so the plugin must never unload under it.
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                                reinterpret_cast<LPCWSTR>(&Start), &pinned))
            return FALSE;

        HANDLE thread = CreateThread(nullptr, 0, Start, module, 0, nullptr);

        if (!thread)
            return FALSE;

        CloseHandle(thread);
    }

    return TRUE;
}
