"""Zone Kit check: the palette console commands repoint the weather presets as intended.

Runs the Blueprint's commands through the engine's `set` handler against the loaded presets,
compares every curve reference with the catalog, then restores the vanilla curves. Nothing is
saved; the presets only change in memory. Imported by verify_mod.py.
"""

import unreal

from blueprint_spec import PALETTE_ROOT_TOKEN, VANILLA_PALETTE_FOLDER
from palette_sets import (
    build_catalog,
    curve_references,
    field_paths,
    moving_curve_names,
    palette_commands,
    preset_asset_paths,
)


def preset_references(preset: unreal.Object) -> dict[str, str]:
    return curve_references(preset.get_editor_property("weather_state").export_text())


def send(command: str, curve_folder: str) -> None:
    unreal.SystemLibrary.execute_console_command(None, command.replace(PALETTE_ROOT_TOKEN, curve_folder))


def palette_command_problems() -> list[str]:
    """Problems found when the commands run with a palette set's folder, then the vanilla folder."""
    problems = []
    fields = field_paths()
    palette_set = build_catalog()[0][-1]

    for command, asset_path, (family, names) in zip(palette_commands(), preset_asset_paths(), moving_curve_names().items()):
        preset = unreal.load_asset(asset_path)

        if preset is None:
            problems.append(f"could not load {asset_path}")
            continue

        vanilla = preset_references(preset)
        expected = dict(vanilla)

        for name in names:
            expected[fields[name.removeprefix(family)]] = f"{palette_set.folder}/{family}/{name}.{name}"

        send(command, palette_set.folder)
        wrong = [field for field, reference in preset_references(preset).items() if reference != expected[field]]

        if wrong:
            problems.append(f"{family}: {len(wrong)} curve references differ from set {palette_set.code}: {wrong[:3]}")

        send(command, VANILLA_PALETTE_FOLDER)

        if preset_references(preset) != vanilla:
            problems.append(f"{family}: the vanilla folder did not restore the preset's curves")

    return problems
