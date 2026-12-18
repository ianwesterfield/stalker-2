"""List the camera projection matrices a crash minidump happens to hold.

usage: crash_projections.py <UEMinidump.dmp>...

A dump keeps a small window of memory around every pointer on a stack, and one of those is
usually the view being drawn. A UE perspective matrix is recognisable by its shape: rows
(xs, 0, 0, 0) (0, ys, 0, 0) (jitter x, jitter y, z, 1) (0, 0, near, 0), sixteen doubles. The
horizontal field of view is 2 atan(1 / xs), and ys / xs is the aspect ratio of the view.
"""

import math
import struct
import sys
from pathlib import Path

from crash_view_rects import memory_ranges, streams

ZEROS = (1, 2, 3, 4, 6, 7, 12, 13, 15)


def is_projection(values: tuple[float, ...]) -> bool:
    if any(values[index] != 0.0 for index in ZEROS) or values[11] != 1.0:
        return False

    # Denormal leftovers pass the shape test; a real matrix has ordinary numbers on its diagonal.
    return all(math.isfinite(values[index]) and abs(values[index]) > 1e-6 for index in (0, 5))


def main() -> None:
    for dump in sys.argv[1:]:
        data = Path(dump).read_bytes()
        found: dict[tuple[float, float, float], int] = {}

        for address, size, where in memory_ranges(data, streams(data)):
            # Doubles sit on 8-byte addresses.
            for offset in range((-address) % 8, size - 127, 8):
                values = struct.unpack_from("<16d", data, where + offset)

                if is_projection(values):
                    found.setdefault((values[0], values[5], values[14]), address + offset)

        print(Path(dump).parent.name)

        for (xs, ys, near), address in found.items():
            fov = 2 * math.degrees(math.atan(1 / xs))
            print(f"  FOV {fov:8.3f}  xs {xs:.9g}  ys {ys:.9g}  aspect {ys / xs:.4f}  near {near:g}  at {address:#x}")


if __name__ == "__main__":
    main()
