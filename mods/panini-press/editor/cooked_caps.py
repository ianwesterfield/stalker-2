"""Check that the cooked subsystem holds every setting within its range.

The generator's tests prove the graph it writes. They can't see a pin that lost its link or its
default when the graph was pasted, and nor can the verify stage, which only reads literals. So
this reads the compiled bytecode of the cooked Blueprint: every setting must go straight into a
clamp whose bounds are its range, and each fade's start must be bounded by its clamped end.

usage: cooked_caps.py <the cooked plugin's Content folder>

The bytecode, as UE 5.5 writes it to a cooked .uexp:

- 68, then a function's index: call a native function. Its parameters follow, and 16 ends them.
- 01 or 00, then a field path: read a member variable, or the temporary that holds another
  node's result.
- 37, then a double: a literal.

A field path is four int32: a count of 1, the name's index in the package's name map, the
name's number (0, or one more than its _N suffix) and the owner.
"""

import struct
import sys
from pathlib import Path

from blueprint_spec import (
    BINOCULARS_FADE_AIM,
    BINOCULARS_OFF_AIM,
    BLUEPRINT_NAME,
    ENABLED,
    SETTINGS,
    VIEW_FADE_FOV,
    VIEW_OFF_FOV,
)

CALL_NATIVE, END_PARAMETERS, LITERAL_DOUBLE, READ_RESULT, READ_VARIABLE = 0x68, 0x16, 0x37, 0x00, 0x01
FIELD_PATH = struct.Struct("<iiii")
# Each fade's start is held to its end as well: which bound, and the setting whose clamp gives it.
HELD_TO = {VIEW_FADE_FOV: ("min", VIEW_OFF_FOV), BINOCULARS_FADE_AIM: ("max", BINOCULARS_OFF_AIM)}


def name_map(header: bytes) -> list[str]:
    """The package's names: the longest run of entries in the header.

    An entry is a length, that many characters ending in a null, and four bytes of hashes.
    """
    longest: list[str] = []

    for start in range(min(len(header), 4096)):
        names, offset = [], start

        while offset + 4 <= len(header):
            (length,) = struct.unpack_from("<i", header, offset)
            characters = header[offset + 4:offset + 4 + length]

            if not 1 < length <= 512 or len(characters) < length or characters[-1] != 0 or not characters[:-1].isascii():
                break

            names.append(characters[:-1].decode("ascii"))
            offset += 4 + length + 4

        if len(names) > len(longest):
            longest = names

    return longest


class CookedScript:
    """The bytecode of one cooked Blueprint, with the names it refers to."""

    def __init__(self, content: Path, blueprint: str) -> None:
        self.names = name_map((content / f"{blueprint}.uasset").read_bytes())
        self.code = (content / f"{blueprint}.uexp").read_bytes()

    def read_of(self, opcode: int, name: str, number: int = 0) -> bytes:
        """The opcode and the start of the field path that reads this name; the owner follows it."""
        return bytes([opcode]) + struct.pack("<iii", 1, self.names.index(name), number)

    def bounds_after(self, offset: int) -> tuple | None:
        """The two parameters that end a call, each a literal or the (name, number) of a result."""
        bounds = []

        for _ in range(2):
            if self.code[offset] == LITERAL_DOUBLE:
                bounds.append(struct.unpack_from("<d", self.code, offset + 1)[0])
                offset += 1 + 8
            elif self.code[offset] == READ_RESULT:
                _, index, number, _ = FIELD_PATH.unpack_from(self.code, offset + 1)
                bounds.append((self.names[index], number))
                offset += 1 + FIELD_PATH.size
            else:
                return None

        return tuple(bounds) if self.code[offset] == END_PARAMETERS else None

    def clamps_of(self, variable: str) -> list[tuple]:
        """The bounds of every native call that takes the variable first and two bounds after it."""
        read = self.read_of(READ_VARIABLE, variable)
        found = []
        offset = self.code.find(read)

        while offset != -1:
            is_first_parameter = self.code[offset - 5] == CALL_NATIVE
            bounds = self.bounds_after(offset + 1 + FIELD_PATH.size)

            if is_first_parameter and bounds:
                found.append(bounds)

            offset = self.code.find(read, offset + 1)

        return found

    def clamped_variable(self, result: tuple) -> str | None:
        """The variable whose clamp is assigned to this result, if that is what it holds."""
        read = self.read_of(READ_RESULT, *result)
        offset = self.code.find(read)

        while offset != -1:
            call = offset + 1 + FIELD_PATH.size
            first_parameter = call + 1 + 4

            if self.code[call] == CALL_NATIVE and self.code[first_parameter] == READ_VARIABLE:
                _, index, _, _ = FIELD_PATH.unpack_from(self.code, first_parameter + 1)
                return self.names[index]

            offset = self.code.find(read, offset + 1)

        return None


def problems(content: Path) -> list[str]:
    script = CookedScript(content, BLUEPRINT_NAME)
    found = []

    # Enabled is a switch the graph compares; every other setting is a value it uses.
    for setting in (setting for setting in SETTINGS if setting["id"] != ENABLED):
        expected = {"min": setting["min"], "max": setting["max"]}
        held_side, other_setting = HELD_TO.get(setting["id"], (None, None))

        if held_side:
            expected[held_side] = other_setting

        clamps = script.clamps_of(setting["id"])

        if not clamps:
            found.append(f"{setting['id']} is not held within a range")

        for bounds in clamps:
            actual = {
                side: script.clamped_variable(bound) if isinstance(bound, tuple) else bound
                for side, bound in zip(("min", "max"), bounds, strict=True)
            }

            if actual != expected:
                found.append(f"{setting['id']} is held between {actual['min']} and {actual['max']}, not {expected['min']} and {expected['max']}")

    return found


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: cooked_caps.py <the cooked plugin's Content folder>")

    found = problems(Path(sys.argv[1]))

    for problem in found:
        print(f"COOKED_CAPS {problem}")

    if found:
        raise SystemExit(1)

    print(f"COOKED_CAPS every setting is held within its range in the cooked {BLUEPRINT_NAME}")


if __name__ == "__main__":
    main()
