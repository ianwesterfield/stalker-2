"""One-off Zone Kit export: where each weather preset keeps its curve references.

Writes preset_fields.json next to this file: a curve's name without its weather prefix -> the
dotted field path inside WeatherPresetDataAsset.WeatherState. palette_sets.py builds the `set`
console commands from it. Every preset must agree on the layout.

Run headless with no plugins mounted:
  Stalker2ModEditor-Win64-Shipping-Cmd.exe Stalker2.uproject -run=pythonscript -script=<this file>
"""

import json
import os
import sys

import unreal

EDITOR_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EDITOR_DIR)

from blueprint_spec import VANILLA_PALETTE_FOLDER  # noqa: E402
from palette_sets import FIELDS_PATH, curve_field_paths  # noqa: E402


def preset_fields(asset: unreal.AssetData) -> dict[str, str]:
    family = str(asset.package_path).rsplit("/", 1)[-1]
    preset = unreal.load_asset(str(asset.package_name))
    paths = curve_field_paths(preset.get_editor_property("weather_state").export_text())
    foreign = [name for name in paths if not name.startswith(family)]

    if foreign:
        raise RuntimeError(f"{asset.asset_name} references curves outside its family: {foreign[:5]}")

    return {name.removeprefix(family): path for name, path in paths.items()}


def main() -> None:
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous([VANILLA_PALETTE_FOLDER], True)
    presets = [
        asset for asset in registry.get_assets_by_path(VANILLA_PALETTE_FOLDER, recursive=True)
        if str(asset.asset_class_path.asset_name) == "WeatherPresetDataAsset"
    ]
    layouts = {str(asset.asset_name): preset_fields(asset) for asset in presets}
    reference_name, reference = next(iter(layouts.items()))

    for name, layout in layouts.items():
        if layout != reference:
            raise RuntimeError(f"{name} lays out its curves differently from {reference_name}")

    with open(FIELDS_PATH, "w", encoding="utf-8") as fields_file:
        json.dump(reference, fields_file, indent=1)
        fields_file.write("\n")

    unreal.log(f"PRESETFIELDS wrote {len(reference)} fields from {len(layouts)} presets to {FIELDS_PATH}")


main()
