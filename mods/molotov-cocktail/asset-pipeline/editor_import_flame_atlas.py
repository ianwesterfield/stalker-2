# Import the rag flame flipbook built by build_flame_atlas.py into the plugin.
# Run via editor_headless_all.py (before editor_rag_glow.py, which samples it).
import os

import unreal

from flame_atlas_layout import TEXTURE_NAME

PLUGIN = "/MolotovBottle"
SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", f"{TEXTURE_NAME}.png")
# Mips would blend neighbouring atlas cells into a grid at distance; the rag is always close to the camera.
SETTINGS = {
    "srgb": True,
    "compression_settings": unreal.TextureCompressionSettings.TC_DEFAULT,
    "mip_gen_settings": unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS,
    "never_stream": True,
}

assert os.path.isfile(SOURCE), f"FLAME_ATLAS_FAIL: {SOURCE} missing (run build_flame_atlas.py)"
task = unreal.AssetImportTask()
task.set_editor_property("filename", SOURCE)
task.set_editor_property("destination_path", PLUGIN)
task.set_editor_property("destination_name", TEXTURE_NAME)
task.set_editor_property("automated", True)
task.set_editor_property("replace_existing", True)
task.set_editor_property("save", False)
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])

path = f"{PLUGIN}/{TEXTURE_NAME}"
texture = unreal.EditorAssetLibrary.load_asset(path)
assert isinstance(texture, unreal.Texture2D), f"FLAME_ATLAS_FAIL: import produced {texture}"

for name, value in SETTINGS.items():
    texture.set_editor_property(name, value)
    assert texture.get_editor_property(name) == value, f"FLAME_ATLAS_FAIL: {name} did not stick"

size = (texture.blueprint_get_size_x(), texture.blueprint_get_size_y())
saved = unreal.EditorAssetLibrary.save_asset(path, only_if_is_dirty=False)
assert saved, f"FLAME_ATLAS_FAIL: could not save {path}"
unreal.log(f"FLAME_ATLAS_DONE {path} size={size}")
