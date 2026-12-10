"""Writes the S2MM toolkit's s2mm_settings.json from blueprint_spec.

Usage: python build_settings.py <s2mm_settings.json>
"""

import json
import sys
from pathlib import Path

from blueprint_spec import s2mm_settings_file


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: build_settings.py <s2mm_settings.json>")

    output_path = Path(sys.argv[1])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    settings = s2mm_settings_file()
    output_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(f"S2MM_SETTINGS settings={len(settings['settings'])} -> {output_path}")


if __name__ == "__main__":
    main()
