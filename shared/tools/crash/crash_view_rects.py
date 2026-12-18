"""Read the view rectangles the renderer was sizing a buffer from when it crashed.

usage: crash_view_rects.py <UEMinidump.dmp> <image base hex> [return rva hex]

For "Attempt to create zero-sized buffer 'VirtualTexture_FeedbackBuffer'". The frame that calls
the buffer's creator (VirtualTextureFeedbackBegin) holds the array of view rectangles, inline for
up to four views. The return address and the frame offsets below are those of the game build of
December 2026; for another build, find the frame with crash_stack_strings.py and read the
offsets from disasm.py.
"""

import struct
import sys
from pathlib import Path

RETURN_RVA = 0x24EB91
RECTS, RECTS_ON_HEAP, VIEW_COUNT, DESCRIPTION = 0x80, 0xC0, 0xC8, 0x30
MEMORY_LIST = 5


def streams(data: bytes) -> dict[int, tuple[int, int]]:
    signature, _, count, directory = struct.unpack_from("<IIII", data, 0)
    assert signature == 0x504D444D, "not a minidump"
    found = {}

    for index in range(count):
        kind, size, offset = struct.unpack_from("<III", data, directory + 12 * index)
        found[kind] = (offset, size)

    return found


def memory_ranges(data: bytes, found: dict[int, tuple[int, int]]) -> list[tuple[int, int, int]]:
    """(address, size, file offset) of every memory block in the dump."""
    offset, _ = found[MEMORY_LIST]
    count = struct.unpack_from("<I", data, offset)[0]
    return [struct.unpack_from("<QII", data, offset + 4 + 16 * index) for index in range(count)]


def main() -> None:
    data = Path(sys.argv[1]).read_bytes()
    image_base = int(sys.argv[2], 16)
    return_rva = int(sys.argv[3], 16) if len(sys.argv) > 3 else RETURN_RVA
    ranges = memory_ranges(data, streams(data))
    needle = struct.pack("<Q", image_base + return_rva)
    position = data.find(needle)

    if position < 0:
        print("return address not found: a different crash, or a different game build")

    # The thread list's stack locations are not usable in these dumps, so the frame is found by
    # its return address in the memory blocks themselves.
    while position >= 0:
        frame = position + 8
        block = next(((address, where) for address, size, where in ranges if where <= position < where + size), None)

        if block:
            print(f"frame at {block[0] + frame - block[1]:#x}")

        count = struct.unpack_from("<i", data, frame + VIEW_COUNT)[0]
        on_heap = struct.unpack_from("<Q", data, frame + RECTS_ON_HEAP)[0] != 0
        print(f"  views: {count}{' (rectangles on the heap, not in the dump)' if on_heap else ''}")

        for view in range(0 if on_heap else max(0, min(count, 4))):
            print("  view rect", view, struct.unpack_from("<iiii", data, frame + RECTS + 16 * view), "(min x, min y, max x, max y)")

        print("  buffer description:", struct.unpack_from("<20i", data, frame + DESCRIPTION))
        position = data.find(needle, position + 1)


if __name__ == "__main__":
    main()
