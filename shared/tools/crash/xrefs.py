"""Find code that refers to a data address through RIP-relative addressing.

usage: xrefs.py <exe> <target rva hex>... [--name TEXT]

--name looks the target up as a UTF-16 string first. For each referring instruction the
containing function is printed, so the function can then be read with disasm.py.
"""

import sys

import numpy as np

from crash_stack_strings import Image

CHUNK = 1 << 24


def references(image: Image, target: int) -> list[tuple[int, int]]:
    """(instruction-relative position, trailing bytes) of every disp32 that resolves to target."""
    _, text_address, text_size, raw_offset, raw_size = next(section for section in image.sections if section[0] == ".text")
    size = min(text_size, raw_size)
    code = np.frombuffer(image.data, dtype=np.uint8, count=size, offset=raw_offset)
    found = []

    for start in range(0, size - 8, CHUNK):
        part = code[start:start + CHUNK + 8].astype(np.int64)
        count = len(part) - 8
        displacement = part[:count] | (part[1:count + 1] << 8) | (part[2:count + 2] << 16) | (part[3:count + 3] << 24)
        displacement = np.where(displacement >= 1 << 31, displacement - (1 << 32), displacement)
        position = text_address + start + np.arange(count, dtype=np.int64)

        # The displacement is relative to the next instruction; up to four immediate bytes may follow it.
        for trailing in (0, 1, 4):
            for hit in np.nonzero(position + 4 + trailing + displacement == target)[0]:
                found.append((int(position[hit]), trailing))

    return found


def main() -> None:
    image = Image(sys.argv[1])
    arguments = sys.argv[2:]
    targets = []

    if "--name" in arguments:
        name = arguments[arguments.index("--name") + 1]
        needle = name.encode("utf-16-le") + b"\0\0"
        position = image.data.find(needle)

        while position >= 0:
            for section_name, address, _, raw_offset, raw_size in image.sections:
                if raw_offset <= position < raw_offset + raw_size:
                    targets.append(address + position - raw_offset)
                    print(f'"{name}" at {targets[-1]:#x} ({section_name})')

            position = image.data.find(needle, position + 2)
    else:
        targets = [int(argument, 16) for argument in arguments]

    for target in targets:
        for position, trailing in references(image, target):
            function = image.function_at(position)
            where = f"function {function[0]:#x}..{function[1]:#x}" if function else "no function entry"
            print(f"  {target:#x} <- displacement at {position:#x} (+{trailing} trailing) in {where}")


if __name__ == "__main__":
    main()
