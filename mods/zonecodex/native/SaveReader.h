// Finds the game's statically linked OodleLZ_Decompress and decodes save files with it, so no
// Oodle library ships with the mod. Works on the running game and on an image mapped by a test.
#pragma once

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>
#include "SaveExtract.h"

namespace ZoneCodexSave
{
    using OodleDecompress = std::intptr_t(__fastcall *)(const void *compressed, std::intptr_t compressedSize, void *raw,
                                                        std::intptr_t rawSize, int fuzzSafe, int checkCrc,
                                                        int verbosity, void *decodeBufferBase,
                                                        std::intptr_t decodeBufferSize, void *callback,
                                                        void *callbackData, void *decoderMemory,
                                                        std::intptr_t decoderMemorySize, int threadPhase);

    namespace OodleLayout
    {
        // Oodle's own error text names the function; only the function itself references it.
        constexpr std::string_view AssertText{"oo2::OodleLZ_Decompress", sizeof("oo2::OodleLZ_Decompress")};

        // push rbp, rbx, rsi, rdi, r12-r15; sub rsp, imm32 (an optional 3E prefix first).
        constexpr std::uint8_t Prologue[] = {0x40, 0x55, 0x53, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55,
                                             0x41, 0x56, 0x41, 0x57, 0x48, 0x81, 0xEC};
        constexpr std::uint8_t UnwindChained = 0x4;
        constexpr std::size_t DecoderMemorySize = 8u << 20;
        constexpr std::uint32_t MaxRawSize = 512u << 20;
        constexpr int ThreadPhaseAll = 3;
    }

    struct ImageSection
    {
        bool isCode;
        std::uint32_t rva;
        std::uint32_t size;
    };

    // Readable sections only: some, such as .retplne, are mapped with no access at all.
    inline std::vector<ImageSection> Sections(std::uintptr_t base)
    {
        const auto dos = reinterpret_cast<const IMAGE_DOS_HEADER *>(base);
        const auto nt = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(base + dos->e_lfanew);
        const auto *section = IMAGE_FIRST_SECTION(nt);
        std::vector<ImageSection> sections;

        for (WORD index = 0; index < nt->FileHeader.NumberOfSections; ++index, ++section)
        {
            if (!(section->Characteristics & IMAGE_SCN_MEM_READ))
                continue;

            sections.push_back({(section->Characteristics & IMAGE_SCN_MEM_EXECUTE) != 0, section->VirtualAddress,
                                std::min<std::uint32_t>(section->Misc.VirtualSize, section->SizeOfRawData)});
        }

        return sections;
    }

    // The function containing `rva`, from the image's unwind table; chained entries resolve to
    // their primary function. Zero when no entry covers it.
    inline std::uint32_t FunctionStart(std::uintptr_t base, std::uint32_t rva)
    {
        const auto dos = reinterpret_cast<const IMAGE_DOS_HEADER *>(base);
        const auto nt = reinterpret_cast<const IMAGE_NT_HEADERS64 *>(base + dos->e_lfanew);
        const auto &directory = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXCEPTION];
        const auto *functions = reinterpret_cast<const RUNTIME_FUNCTION *>(base + directory.VirtualAddress);
        std::size_t low = 0;
        std::size_t high = directory.Size / sizeof(RUNTIME_FUNCTION);

        while (low < high)
        {
            const auto middle = (low + high) / 2;

            if (rva < functions[middle].BeginAddress)
                high = middle;
            else if (rva >= functions[middle].EndAddress)
                low = middle + 1;
            else
            {
                const RUNTIME_FUNCTION *function = &functions[middle];

                for (int depth = 0; depth < 32; ++depth)
                {
                    const auto unwind = reinterpret_cast<const std::uint8_t *>(base + function->UnwindData);

                    if (!((unwind[0] >> 3) & OodleLayout::UnwindChained))
                        return function->BeginAddress;

                    const auto codeSlots = (static_cast<std::size_t>(unwind[2]) + 1) & ~std::size_t{1};
                    function = reinterpret_cast<const RUNTIME_FUNCTION *>(unwind + 4 + codeSlots * 2);
                }

                return 0;
            }
        }

        return 0;
    }

    // Every `lea reg, [rip+disp32]` aimed at Oodle's own error text lies in OodleLZ_Decompress;
    // the match must be one function with the expected prologue, or nothing is called.
    inline OodleDecompress LocateOodle(std::uintptr_t base, std::string &report)
    {
        const auto sections = Sections(base);
        std::vector<std::uint32_t> textRvas;

        for (const auto &section : sections)
        {
            if (section.isCode)
                continue;

            const auto *bytes = reinterpret_cast<const char *>(base + section.rva);
            const std::string_view data(bytes, section.size);

            for (auto at = data.find(OodleLayout::AssertText); at != std::string_view::npos;
                 at = data.find(OodleLayout::AssertText, at + 1))
            {
                textRvas.push_back(section.rva + static_cast<std::uint32_t>(at));
            }
        }

        if (textRvas.empty())
        {
            report = "Oodle error text not found";
            return nullptr;
        }

        std::uint32_t function = 0;
        std::size_t references = 0;

        for (const auto &section : sections)
        {
            if (!section.isCode || section.size < 7)
                continue;

            const auto *code = reinterpret_cast<const std::uint8_t *>(base + section.rva);

            for (std::uint32_t offset = 0; offset + 7 <= section.size; ++offset)
            {
                const bool isLea = (code[offset] == 0x48 || code[offset] == 0x4C) && code[offset + 1] == 0x8D &&
                                   (code[offset + 2] & 0xC7) == 0x05;

                if (!isLea)
                    continue;

                std::int32_t displacement{};
                std::memcpy(&displacement, code + offset + 3, sizeof(displacement));

                const auto instruction = section.rva + offset;
                const auto target = static_cast<std::uint32_t>(static_cast<std::int64_t>(instruction) + 7 + displacement);

                if (std::find(textRvas.begin(), textRvas.end(), target) == textRvas.end())
                    continue;

                const auto start = FunctionStart(base, instruction);
                ++references;

                if (!start || (function && function != start))
                {
                    report = "Oodle error text is referenced outside a single function";
                    return nullptr;
                }

                function = start;
            }
        }

        if (!function)
        {
            report = "no code references Oodle's error text";
            return nullptr;
        }

        const auto *entry = reinterpret_cast<const std::uint8_t *>(base + function);
        const auto *prologue = entry[0] == 0x3E ? entry + 1 : entry;

        if (std::memcmp(prologue, OodleLayout::Prologue, sizeof(OodleLayout::Prologue)) != 0)
        {
            report = "located function has an unexpected prologue";
            return nullptr;
        }

        char message[96]{};
        sprintf_s(message, "OodleLZ_Decompress at RVA 0x%X (%zu references)", function, references);
        report = message;
        return reinterpret_cast<OodleDecompress>(base + function);
    }

    inline bool ReadWholeFile(const std::wstring &path, std::vector<std::uint8_t> &bytes, std::string &error)
    {
        // Denying writers means a save still being written is retried later, never read half-done.
        HANDLE file = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                                  FILE_FLAG_SEQUENTIAL_SCAN, nullptr);

        if (file == INVALID_HANDLE_VALUE)
        {
            error = "cannot open (error " + std::to_string(GetLastError()) + ")";
            return false;
        }

        LARGE_INTEGER size{};
        bool ok = GetFileSizeEx(file, &size) && size.QuadPart > 4 && size.QuadPart < (256ll << 20);

        if (ok)
        {
            bytes.resize(static_cast<std::size_t>(size.QuadPart));
            DWORD read{};
            ok = ReadFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &read, nullptr) && read == bytes.size();
        }

        CloseHandle(file);

        if (!ok)
            error = "unreadable or unexpected size";

        return ok;
    }

    // Structured exception handling needs a frame without C++ objects to unwind.
    inline std::intptr_t CallOodle(OodleDecompress decompress, const void *compressed, std::intptr_t compressedSize,
                                   void *raw, std::intptr_t rawSize, void *decoderMemory,
                                   std::intptr_t decoderMemorySize, bool &faulted)
    {
        __try
        {
            return decompress(compressed, compressedSize, raw, rawSize, 1, 0, 0, nullptr, 0, nullptr, nullptr,
                              decoderMemory, decoderMemorySize, OodleLayout::ThreadPhaseAll);
        }
        __except (EXCEPTION_EXECUTE_HANDLER)
        {
            faulted = true;
            return 0;
        }
    }

    // A save file is a u32 decompressed size followed by one Oodle stream.
    inline bool DecodeSave(OodleDecompress decompress, const std::vector<std::uint8_t> &file,
                           std::vector<std::uint8_t> &raw, std::string &error)
    {
        std::uint32_t rawSize{};
        std::memcpy(&rawSize, file.data(), sizeof(rawSize));

        if (rawSize == 0 || rawSize > OodleLayout::MaxRawSize)
        {
            error = "implausible decompressed size";
            return false;
        }

        raw.assign(rawSize, 0);
        std::vector<std::uint8_t> decoderMemory(OodleLayout::DecoderMemorySize);
        bool faulted = false;
        const auto decoded = CallOodle(decompress, file.data() + 4, static_cast<std::intptr_t>(file.size() - 4),
                                       raw.data(), static_cast<std::intptr_t>(rawSize), decoderMemory.data(),
                                       static_cast<std::intptr_t>(decoderMemory.size()), faulted);

        if (faulted)
        {
            error = "Oodle raised an exception";
            return false;
        }

        if (decoded != static_cast<std::intptr_t>(rawSize))
        {
            error = "Oodle decoded " + std::to_string(decoded) + " of " + std::to_string(rawSize) + " bytes";
            return false;
        }

        return true;
    }

    // The slot save gives carried and stash counts; the campaign file, when present, adds every
    // blueprint picked up. A campaign that cannot be read only loses those extra blueprints.
    inline bool ReadExtract(OodleDecompress decompress, const std::wstring &slotPath, const std::wstring &campaignPath,
                            Extract &extract, std::string &error, std::string &campaignNote)
    {
        std::vector<std::uint8_t> file;
        std::vector<std::uint8_t> raw;

        if (!ReadWholeFile(slotPath, file, error) || !DecodeSave(decompress, file, raw, error) ||
            !ParseSlot(raw, extract, error))
        {
            return false;
        }

        std::string campaignError;

        if (ReadWholeFile(campaignPath, file, campaignError) && DecodeSave(decompress, file, raw, campaignError))
            ParseCampaign(raw, extract.found);
        else
            campaignNote = "campaign blueprints unavailable: " + campaignError;

        return true;
    }
}