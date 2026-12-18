"""Label the frames of a symbol-less crash stack by the string literals each function refers to.

usage: crash_stack_strings.py <exe> <rva hex>...

Each frame's function is found in the PE exception directory (following chained unwind info
from a cold fragment to its parent), then scanned for RIP-relative LEA instructions whose
target is a readable string.
"""

import bisect
import mmap
import struct
import sys

CHAINED = 0x4
MAX_STRINGS = 45


class Image:
    def __init__(self, path: str) -> None:
        self.file = open(path, "rb")  # noqa: SIM115 - kept open for the mapping's lifetime
        self.data = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        header = struct.unpack_from("<I", self.data, 0x3C)[0]
        assert self.data[header:header + 4] == b"PE\0\0"
        section_count, optional_size = struct.unpack_from("<H", self.data, header + 6)[0], struct.unpack_from("<H", self.data, header + 20)[0]
        optional = header + 24
        assert struct.unpack_from("<H", self.data, optional)[0] == 0x20B
        directory_count = struct.unpack_from("<I", self.data, optional + 108)[0]
        directories = [struct.unpack_from("<II", self.data, optional + 112 + 8 * index) for index in range(directory_count)]
        self.sections = []

        for index in range(section_count):
            name, virtual_size, address, raw_size, raw_offset = struct.unpack_from("<8sIIII", self.data, optional + optional_size + 40 * index)
            self.sections.append((name.rstrip(b"\0").decode(), address, virtual_size, raw_offset, raw_size))

        exception_address, exception_size = directories[3]
        table = self.offset(exception_address)
        self.functions = [struct.unpack_from("<III", self.data, table + 12 * index) for index in range(exception_size // 12)]
        self.begins = [function[0] for function in self.functions]

    def offset(self, address: int) -> int | None:
        for _, section_address, _, raw_offset, raw_size in self.sections:
            if section_address <= address < section_address + raw_size:
                return raw_offset + address - section_address

        return None

    def section_name(self, address: int) -> str:
        for name, section_address, virtual_size, _, raw_size in self.sections:
            if section_address <= address < section_address + max(virtual_size, raw_size):
                return name

        return "?"

    def function_at(self, address: int) -> tuple[int, int, int] | None:
        index = bisect.bisect_right(self.begins, address) - 1

        if index < 0:
            return None

        begin, end, unwind = self.functions[index]
        return (begin, end, unwind) if begin <= address < end else None

    def parent(self, function: tuple[int, int, int]) -> tuple[int, int, int] | None:
        """The function a chained fragment belongs to, or None for a root."""
        info = self.offset(function[2])
        flags = self.data[info] >> 3

        if not flags & CHAINED:
            return None

        code_count = self.data[info + 2]
        return struct.unpack_from("<III", self.data, info + 4 + ((code_count + 1) & ~1) * 2)

    def string_at(self, address: int) -> str | None:
        if self.section_name(address) not in (".rdata", ".data"):
            return None

        start = self.offset(address)

        if start is None:
            return None

        wide = self.data[start:start + 400]
        text = wide.decode("utf-16-le", errors="ignore").split("\0")[0]

        if len(text) >= 4 and all(32 <= ord(character) < 127 or character in "\n\t" for character in text):
            return text

        text = wide.split(b"\0")[0].decode("ascii", errors="ignore")

        if len(text) >= 5 and all(32 <= ord(character) < 127 or character in "\n\t" for character in text):
            return text

        return None

    def strings_in(self, function: tuple[int, int, int]) -> list[str]:
        begin, end, _ = function
        start = self.offset(begin)
        code = self.data[start:start + end - begin]
        found: list[str] = []

        for position in range(len(code) - 7):
            # LEA r64, [rip + disp32]
            if code[position] in (0x48, 0x4C) and code[position + 1] == 0x8D and code[position + 2] & 0xC7 == 0x05:
                displacement = struct.unpack_from("<i", code, position + 3)[0]
                text = self.string_at(begin + position + 7 + displacement)

                if text and text not in found:
                    found.append(text)

        return found


def main() -> None:
    image = Image(sys.argv[1])
    print("sections:", ", ".join(f"{name} {address:#x}+{size:#x}" for name, address, size, _, _ in image.sections))

    for frame_index, frame_text in enumerate(sys.argv[2:]):
        # A return address points after the call; step back into the calling instruction.
        address = int(frame_text, 16) - 1
        fragment = image.function_at(address)

        if fragment is None:
            print(f"\n#{frame_index} +{frame_text}: no function entry")
            continue

        fragments = [fragment]

        while (parent := image.parent(fragments[-1])) is not None:
            fragments.append(parent)

        root = fragments[-1]
        note = "" if len(fragments) == 1 else f"  (fragment {fragment[0]:#x}..{fragment[1]:#x} of it)"
        print(f"\n#{frame_index} +{frame_text}: function {root[0]:#x}..{root[1]:#x}, {root[1] - root[0]} bytes{note}")
        strings: list[str] = []

        for part in fragments:
            for text in image.strings_in(part):
                if text not in strings:
                    strings.append(text)

        for text in strings[:MAX_STRINGS]:
            print("     ", text[:96].replace("\n", " | "))

        if len(strings) > MAX_STRINGS:
            print(f"      ... {len(strings) - MAX_STRINGS} more")


if __name__ == "__main__":
    main()
