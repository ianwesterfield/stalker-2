"""Create Panini Press's assets or verify its pasted graphs in a Zone Kit commandlet."""

import os
import sys
from pathlib import Path

import unreal

EDITOR_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EDITOR_DIR))
sys.path.insert(0, str(EDITOR_DIR.parents[2] / "shared" / "zonekit"))

from subsystem_data import subsystem_data_problems
from t3d import MATH_CLASS, SYSTEM_CLASS

from blueprint_spec import (
    ANCHOR_ROW_CLASS,
    ANCHOR_ROW_NAME,
    ANCHOR_TAB_NAME,
    BLUEPRINT_NAME,
    BLUEPRINT_PATH,
    CAMERA_CLASS,
    CHARACTER_CLASS,
    COLLECTION_CLASS,
    DISABLED_TEXT,
    DISPLAY_NAME,
    ENABLED_TEXT,
    FOCUSABLE_ROW_CLASS,
    FOCUSABLE_ROW_NAME,
    FOCUSABLE_ROW_PATH,
    FOV_COLLECTION_PATH,
    GAME_PAGE_PATH,
    GAMEPLAY_CLASS,
    GRAPH_REVISION,
    HEADING_CLASS,
    HEADING_NAME,
    HEADING_PATH,
    IMAGE_CLASS,
    MATERIAL_CLASS,
    OPTIONS_CLASS,
    OPTIONS_NAME,
    OPTIONS_PATH,
    OPTIONS_REVISION,
    OVERLAY_SLOT_CLASS,
    PANEL_CLASS,
    PANEL_DESCRIPTION_NAME,
    PANEL_TITLE_NAME,
    PANINI_CVAR,
    PLAYER_CAMERA_MANAGER_CLASS,
    PLUGIN_NAME,
    ROW_BACKGROUND_NAME,
    ROW_CLASS,
    ROW_HIGHLIGHT_TEXTURE,
    ROW_LABEL_NAME,
    ROW_NATIVE_CLASS,
    ROW_VALUE_NAME,
    SAVE_CLASS,
    SAVE_GAME_CLASS,
    SAVE_PATH,
    SAVE_SLOT,
    SCROLL_BOX_CLASS,
    SCROLL_SLOT_CLASS,
    SETTINGS,
    STRING_CLASS,
    STYLE_SOURCE_NAME,
    SUBSYSTEM_CLASS,
    SWITCHER_CLASS,
    TAB_CLASS,
    TAB_LABEL_NAME,
    TAB_LINE_NAME,
    TAB_NATIVE_CLASS,
    TAN_FOV_PARAMETER,
    TEXT_CLASS,
    TEXT_LIBRARY_CLASS,
    TEXT_NATIVE_CLASS,
    TOGGLE,
    UMG_LIBRARY_CLASS,
    USER_WIDGET_CLASS,
    WIDGET_CLASS,
    WIDGET_LIBRARY_CLASS,
    background_variable,
    label_variable,
    row_variable,
    value_text_variable,
)

ASSETS = unreal.EditorAssetLibrary
BLUEPRINTS = unreal.BlueprintEditorLibrary
PLUGIN_DIR = Path(unreal.Paths.project_dir()) / "Mods" / PLUGIN_NAME
FEATURE_PATH = f"/{PLUGIN_NAME}/{PLUGIN_NAME}"
# The Test template registers a config path and a content pack under its own name, and the
# game looks the config path up by that name, so a copy has to be given this mod's.
CONFIG_ACTION = "AddConfigsPathGameFeatureAction"
CONFIG_NAMES = {"ConfigPathName": PLUGIN_NAME, "ConfigPath": f"Content/GameLite/ModGameData/{PLUGIN_NAME}/"}
PACK_ACTION = "AddToContentPackAction"
PACK_SETTINGS = "Settings"
PACK_NAME = "ContentPackName"
SETTING_DEFAULTS = {setting["id"]: setting["default"] for setting in SETTINGS}
RUNTIME_DEFAULTS = {
    "CheckElapsed": 0.0, "TanFOVBase": 0.0, "TanFOVWritten": 0.0, "is_tick_enabled": True,
    **SETTING_DEFAULTS,
}
OPTIONS_DEFAULTS = {
    "ScanElapsed": 0.0, "IsDirty": False, "IsTabOpen": False, "WasTabSelected": False,
    "KeyboardHoldSeconds": 0.0, "IsPanelWriter": False, "IsDescribing": False,
    "HoveredTitle": "", "HoveredDescription": "", **SETTING_DEFAULTS,
}
# Asset and class references are class defaults: pasted graphs drop object pin defaults.
RUNTIME_REFERENCES = {
    "FovCollection": FOV_COLLECTION_PATH,
    "CameraClass": CAMERA_CLASS,
    "OptionsClass": OPTIONS_CLASS,
}
OPTIONS_REFERENCES = {
    "RowClass": FOCUSABLE_ROW_CLASS,
    "HeadingClass": HEADING_CLASS,
    "AnchorRowClass": ANCHOR_ROW_CLASS,
    "TextClass": TEXT_CLASS,
    "SaveClass": SAVE_CLASS,
    "TabClass": TAB_CLASS,
    "PanelWriterClass": OPTIONS_CLASS,
}
# Keep these checks in the editor: the game dump confirms names but not Zone Kit exposure.
REQUIRED_FUNCTIONS = {
    MATH_CLASS: (
        "FClamp", "NearlyEqual_FloatFloat", "Multiply_DoubleDouble", "EqualEqual_ObjectObject", "GridSnap_Float",
        "SelectFloat", "SelectString", "FTrunc", "BooleanOR", "Not_PreBool", "GreaterEqual_IntInt", "LessEqual_IntInt",
        "Greater_DoubleDouble", "Subtract_DoubleDouble",
        "MapRangeClamped", "Divide_DoubleDouble",
    ),
    STRING_CLASS: ("Concat_StrStr", "Conv_DoubleToString", "Conv_IntToString", "EqualEqual_StrStr"),
    SYSTEM_CLASS: ("ExecuteConsoleCommand", "GetConsoleVariableFloatValue", "GetObjectName", "GetOuterObject"),
    MATERIAL_CLASS: ("GetScalarParameterValue", "SetScalarParameterValue"),
    OVERLAY_SLOT_CLASS: ("SetHorizontalAlignment", "SetVerticalAlignment"),
    CAMERA_CLASS: ("SetEnableFirstPersonFieldOfView", "SetFirstPersonFieldOfView"),
    CHARACTER_CLASS: ("GetAimAlpha", "IsBinocularsInHands"),
    GAMEPLAY_CLASS: (
        "CreateSaveGameObject", "GetPlayerCameraManager", "GetPlayerController", "GetPlayerPawn", "IsGamePaused",
        "LoadGameFromSlot", "SaveGameToSlot",
    ),
    PANEL_CLASS: ("AddChild", "GetAllChildren", "GetChildAt", "GetChildIndex", "GetChildrenCount"),
    PLAYER_CAMERA_MANAGER_CLASS: ("GetFOVAngle",),
    ROW_NATIVE_CLASS: ("SetValue",),
    SCROLL_BOX_CLASS: ("ScrollToStart",),
    SCROLL_SLOT_CLASS: ("SetPadding",),
    SWITCHER_CLASS: ("GetActiveWidget", "SetActiveWidget"),
    TEXT_LIBRARY_CLASS: ("Conv_StringToText", "EqualEqual_TextText"),
    TEXT_NATIVE_CLASS: ("GetText", "SetText"),
    UMG_LIBRARY_CLASS: ("GetBrushResource",),
    USER_WIDGET_CLASS: ("AddToViewport", "Construct", "Tick"),
    WIDGET_CLASS: (
        "ForceLayoutPrepass", "GetParent", "HasFocusedDescendants", "HasKeyboardFocus", "IsHovered", "IsRendered",
        "IsVisible", "RemoveFromParent", "SetKeyboardFocus", "SetUserFocus", "SetVisibility",
    ),
    WIDGET_LIBRARY_CLASS: ("GetAllWidgetsOfClass",),
}


def save(path: str) -> None:
    if not ASSETS.save_asset(path, only_if_is_dirty=False):
        raise RuntimeError(f"could not save {path}")


def required_class(class_path: str) -> unreal.Class:
    loaded = unreal.load_class(None, class_path)

    if loaded is None:
        raise RuntimeError(f"Zone Kit cannot load the class {class_path}")

    return loaded


def package_file(path: str) -> Path:
    return PLUGIN_DIR / "Content" / f"{path.removeprefix(f'/{PLUGIN_NAME}/')}.uasset"


def holds_literal(data: bytes, literal: str) -> bool:
    """Whether a saved package stores this string (a graph comment or a pin's literal)."""
    encoded = literal.encode("ascii") + b"\0"
    return len(encoded).to_bytes(4, "little") + encoded in data


def ensure_blueprint(path: str, parent_class: unreal.Class) -> unreal.Blueprint:
    blueprint = unreal.load_asset(path) if ASSETS.does_asset_exist(path) else None

    if blueprint is None:
        blueprint = BLUEPRINTS.create_blueprint_asset_with_parent(path, parent_class)

    if blueprint is None:
        raise RuntimeError(f"could not create {path}")

    return blueprint


def ensure_widget_blueprint(name: str, path: str, parent_class: unreal.Class) -> unreal.Blueprint:
    blueprint = unreal.load_asset(path) if ASSETS.does_asset_exist(path) else None

    if blueprint is None:
        factory = unreal.WidgetBlueprintFactory()
        factory.set_editor_property("parent_class", parent_class)
        factory.set_editor_property("edit_after_new", False)
        blueprint = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            name, f"/{PLUGIN_NAME}", unreal.WidgetBlueprint, factory
        )

    if blueprint is None:
        raise RuntimeError(f"could not create {path}")

    return blueprint


def has_variable(defaults: unreal.Object, name: str) -> bool:
    """Unreal raises a bare Exception for a property an object does not have."""
    try:
        defaults.get_editor_property(name)
    except Exception:  # noqa: BLE001
        return False

    return True


def ensure_variables(blueprint: unreal.Blueprint, wanted: dict) -> unreal.Object:
    """Add the missing member variables and return the recompiled class defaults."""
    # add_member_variable does not refuse an existing name (it adds Name_0), so probe first.
    BLUEPRINTS.compile_blueprint(blueprint)
    existing = unreal.get_default_object(blueprint.generated_class())

    for name, pin_type in wanted.items():
        if has_variable(existing, name):
            continue

        if not BLUEPRINTS.add_member_variable(blueprint, name, pin_type):
            raise RuntimeError(f"could not add {name} to {blueprint.get_name()}")

    BLUEPRINTS.compile_blueprint(blueprint)
    return unreal.get_default_object(blueprint.generated_class())


def set_defaults(defaults: unreal.Object, values: dict) -> None:
    for name, value in values.items():
        defaults.set_editor_property(name, value)


def reference(path: str) -> unreal.Object:
    """Class paths end in _C or live under /Script/; everything else is an asset."""
    is_class = path.startswith("/Script/") or path.endswith("_C")
    loaded = unreal.load_class(None, path) if is_class else unreal.load_asset(path)

    if loaded is None:
        raise RuntimeError(f"Zone Kit cannot load {path}")

    return loaded


def style_source() -> unreal.Object:
    """The game's own section heading in Options > Game, whose text style the mod's heading copies."""
    unreal.load_asset(GAME_PAGE_PATH)
    page_class = GAME_PAGE_PATH.rsplit("/", 1)[-1] + "_C"
    source = unreal.find_object(None, f"{GAME_PAGE_PATH}.{page_class}:WidgetTree.{STYLE_SOURCE_NAME}")

    if source is None:
        raise RuntimeError(f"{GAME_PAGE_PATH} has no {STYLE_SOURCE_NAME} heading to copy the style from")

    return source


def ensure_save_game() -> None:
    blueprint = ensure_blueprint(SAVE_PATH, required_class(SAVE_GAME_CLASS))
    real_type = BLUEPRINTS.get_basic_type_by_name("real")
    set_defaults(ensure_variables(blueprint, dict.fromkeys(SETTING_DEFAULTS, real_type)), SETTING_DEFAULTS)
    save(SAVE_PATH)


def ensure_heading() -> None:
    """A child of the game's text widget, so it can carry the game's heading style as class defaults."""
    blueprint = ensure_widget_blueprint(HEADING_NAME, HEADING_PATH, required_class(TEXT_CLASS))
    BLUEPRINTS.compile_blueprint(blueprint)
    defaults = unreal.get_default_object(blueprint.generated_class())
    set_defaults(defaults, {
        "text_settings": style_source().get_editor_property("text_settings"),
        "enable_localization": False,
        "default_text": unreal.Text(DISPLAY_NAME),
    })
    save(HEADING_PATH)


def ensure_focusable_row() -> None:
    """Keep the native slider's tree and styling, but allow Slate to focus the mod's rows."""
    blueprint = ensure_widget_blueprint(FOCUSABLE_ROW_NAME, FOCUSABLE_ROW_PATH, required_class(ROW_CLASS))
    BLUEPRINTS.compile_blueprint(blueprint)
    set_defaults(unreal.get_default_object(blueprint.generated_class()), {"is_focusable": True})
    save(FOCUSABLE_ROW_PATH)
    require_defaults(FOCUSABLE_ROW_PATH, {"is_focusable": True}, {})


def require_row_highlight() -> None:
    """The options graph reads the game's selection from a row's background image.

    It takes the first child of the overlay around the label's box and compares its texture by
    name, so fail here, not silently in game, when a game update moves or renames either.
    """
    unreal.load_asset(ROW_CLASS.split(".")[0])
    label = unreal.find_object(None, f"{ROW_CLASS}:WidgetTree.{ROW_LABEL_NAME}")

    if label is None:
        raise RuntimeError(f"{ROW_CLASS} has no {ROW_LABEL_NAME} to find its {ROW_BACKGROUND_NAME} from")

    background = label.get_parent().get_parent().get_child_at(0)

    if not isinstance(background, unreal.Image) or background.get_name() != ROW_BACKGROUND_NAME:
        raise RuntimeError(f"{ROW_CLASS}: {ROW_BACKGROUND_NAME} is not the first child of the overlay around {ROW_LABEL_NAME}")

    highlight = class_defaults(FOCUSABLE_ROW_PATH).get_editor_property("hovered_background")

    if highlight is None or highlight.get_name() != ROW_HIGHLIGHT_TEXTURE:
        raise RuntimeError(f"{FOCUSABLE_ROW_NAME} does not highlight with {ROW_HIGHLIGHT_TEXTURE}")


def ensure_options() -> None:
    blueprint = ensure_widget_blueprint(OPTIONS_NAME, OPTIONS_PATH, required_class(USER_WIDGET_CLASS))
    bool_type = BLUEPRINTS.get_basic_type_by_name("bool")
    real_type = BLUEPRINTS.get_basic_type_by_name("real")
    string_type = BLUEPRINTS.get_basic_type_by_name("string")
    text_type = BLUEPRINTS.get_basic_type_by_name("text")
    row_type = BLUEPRINTS.get_object_reference_type(required_class(ROW_CLASS))
    text_widget_type = BLUEPRINTS.get_object_reference_type(required_class(TEXT_NATIVE_CLASS))
    user_widget_class_type = BLUEPRINTS.get_class_reference_type(required_class(USER_WIDGET_CLASS))
    panel_type = BLUEPRINTS.get_object_reference_type(required_class(PANEL_CLASS))
    widget_type = BLUEPRINTS.get_object_reference_type(required_class(WIDGET_CLASS))
    image_type = BLUEPRINTS.get_object_reference_type(required_class(IMAGE_CLASS))
    wanted = {
        "ScanElapsed": real_type,
        "IsDirty": bool_type,
        "HoveredRow": row_type,
        "LastHighlightedRow": row_type,
        "LastPointerRow": row_type,
        "HoveredTitle": string_type,
        "HoveredDescription": string_type,
        "PanelTitle": text_widget_type,
        "PanelDescription": text_widget_type,
        "PreviousPanelTitle": text_type,
        "PreviousPanelDescription": text_type,
        "StyleSource": text_widget_type,
        "StyleTarget": text_widget_type,
        "RowClass": BLUEPRINTS.get_class_reference_type(required_class(ROW_CLASS)),
        "HeadingClass": BLUEPRINTS.get_class_reference_type(required_class(HEADING_CLASS)),
        "AnchorRowClass": user_widget_class_type,
        "TextClass": user_widget_class_type,
        "SaveClass": BLUEPRINTS.get_class_reference_type(required_class(SAVE_GAME_CLASS)),
        "TabClass": BLUEPRINTS.get_class_reference_type(required_class(TAB_CLASS)),
        "ModTab": BLUEPRINTS.get_object_reference_type(required_class(TAB_NATIVE_CLASS)),
        "TabLine": widget_type,
        "TabStrip": panel_type,
        "RowList": panel_type,
        "Heading": widget_type,
        "IsTabOpen": bool_type,
        "WasTabSelected": bool_type,
        "KeyboardHoldSeconds": real_type,
        "HiddenRows": BLUEPRINTS.get_array_type(widget_type),
        "IsPanelWriter": bool_type,
        "IsDescribing": bool_type,
        "PanelWriter": BLUEPRINTS.get_object_reference_type(blueprint.generated_class()),
        "PanelWriterClass": BLUEPRINTS.get_class_reference_type(blueprint.generated_class()),
    }

    for setting in SETTINGS:
        wanted[setting["id"]] = real_type
        wanted[row_variable(setting)] = row_type
        wanted[value_text_variable(setting)] = text_widget_type
        wanted[background_variable(setting)] = image_type

        if setting["format"] == TOGGLE:
            wanted[label_variable(setting)] = text_widget_type

    defaults = ensure_variables(blueprint, wanted)
    set_defaults(defaults, {name: reference(path) for name, path in OPTIONS_REFERENCES.items()})
    set_defaults(defaults, OPTIONS_DEFAULTS)
    # It is in the viewport only to tick; it must never take a click meant for the game.
    defaults.set_editor_property("visibility", unreal.SlateVisibility.HIT_TEST_INVISIBLE)
    save(OPTIONS_PATH)


def ensure_runtime() -> None:
    fov_collection = unreal.load_asset(FOV_COLLECTION_PATH)

    if fov_collection is None:
        raise RuntimeError(f"Zone Kit cannot load {FOV_COLLECTION_PATH}")

    if not any(str(parameter.get_editor_property("parameter_name")) == TAN_FOV_PARAMETER
               for parameter in fov_collection.get_editor_property("scalar_parameters")):
        raise RuntimeError(f"{FOV_COLLECTION_PATH} has no {TAN_FOV_PARAMETER} parameter")

    blueprint = ensure_blueprint(BLUEPRINT_PATH, required_class(SUBSYSTEM_CLASS))
    options_class = required_class(OPTIONS_CLASS)
    real_type = BLUEPRINTS.get_basic_type_by_name("real")
    wanted = {
        "CheckElapsed": real_type,
        "OptionsClass": BLUEPRINTS.get_class_reference_type(options_class),
        "Options": BLUEPRINTS.get_object_reference_type(options_class),
        "CameraClass": BLUEPRINTS.get_class_reference_type(required_class(CAMERA_CLASS)),
        "FovCollection": BLUEPRINTS.get_object_reference_type(required_class(COLLECTION_CLASS)),
        "TanFOVBase": real_type,
        "TanFOVWritten": real_type,
    }
    wanted.update(dict.fromkeys(SETTING_DEFAULTS, real_type))
    defaults = ensure_variables(blueprint, wanted)
    set_defaults(defaults, {name: reference(path) for name, path in RUNTIME_REFERENCES.items()})
    set_defaults(defaults, RUNTIME_DEFAULTS)
    save(BLUEPRINT_PATH)


def feature_action(class_name: str) -> unreal.Object:
    actions = unreal.load_asset(FEATURE_PATH).get_editor_property("actions")
    matches = [action for action in actions if action.get_class().get_name() == class_name]

    if len(matches) != 1:
        raise RuntimeError(f"{FEATURE_PATH} must hold one {class_name}, found {len(matches)}")

    return matches[0]


def feature_names() -> dict:
    config = feature_action(CONFIG_ACTION)
    names = {name: str(config.get_editor_property(name)) for name in CONFIG_NAMES}
    names[PACK_NAME] = str(feature_action(PACK_ACTION).get_editor_property(PACK_SETTINGS).get_editor_property(PACK_NAME))
    return names


def name_feature_data() -> None:
    unreal.log(f"PANINI_PRESS feature names were {feature_names()}")
    config = feature_action(CONFIG_ACTION)

    for name, value in CONFIG_NAMES.items():
        config.set_editor_property(name, value)

    pack = feature_action(PACK_ACTION)
    settings = pack.get_editor_property(PACK_SETTINGS)
    settings.set_editor_property(PACK_NAME, PLUGIN_NAME)
    pack.set_editor_property(PACK_SETTINGS, settings)
    unreal.log(f"PANINI_PRESS feature names are {feature_names()}")


def setup() -> None:
    if not ASSETS.does_asset_exist(FEATURE_PATH) and not ASSETS.duplicate_asset("/Test/Test", FEATURE_PATH):
        raise RuntimeError(f"could not create {FEATURE_PATH} from Zone Kit's Test template")

    name_feature_data()

    for owner_class, names in REQUIRED_FUNCTIONS.items():
        for name in names:
            if unreal.find_object(None, f"{owner_class}:{name}") is None:
                raise RuntimeError(f"Zone Kit function not found: {owner_class}:{name}")

    ensure_save_game()
    ensure_heading()
    ensure_focusable_row()
    require_row_highlight()
    ensure_options()
    ensure_runtime()
    save(FEATURE_PATH)


def compiled_package(path: str, *, has_graph: bool = True) -> bytes:
    blueprint = unreal.load_asset(path)

    if blueprint is None:
        raise RuntimeError(f"{path} missing; run pipeline.ps1 -Setup")

    BLUEPRINTS.compile_blueprint(blueprint)
    save(path)
    data = package_file(path).read_bytes()

    if has_graph and f"ExecuteUbergraph_{blueprint.get_name()}\0".encode("ascii") not in data:
        raise RuntimeError(f"{path} has no compiled Event Graph; paste, compile, and save it")

    return data


def require_literals(data: bytes, path: str, *literals: str) -> None:
    for literal in literals:
        if not holds_literal(data, literal):
            raise RuntimeError(f"{path} is missing {literal!r}; replace its Event Graph with the current paste")


def class_defaults(path: str) -> unreal.Object:
    return unreal.get_default_object(unreal.load_asset(path).generated_class())


def require_defaults(path: str, values: dict, references: dict) -> None:
    defaults = class_defaults(path)
    name = path.rsplit("/", 1)[-1]

    for variable, expected in values.items():
        if defaults.get_editor_property(variable) != expected:
            raise RuntimeError(f"{name}.{variable} must default to {expected!r}")

    for variable, expected_path in references.items():
        value = defaults.get_editor_property(variable)

        if value is None or value.get_path_name() != expected_path:
            raise RuntimeError(f"{name}.{variable} does not point to {expected_path}")


def verify() -> None:
    compiled_package(SAVE_PATH, has_graph=False)
    compiled_package(HEADING_PATH, has_graph=False)
    compiled_package(FOCUSABLE_ROW_PATH, has_graph=False)
    options = compiled_package(OPTIONS_PATH)
    row_texts = [text for setting in SETTINGS for text in (setting["label"], setting["description"])]
    names = [
        ANCHOR_ROW_NAME, ROW_LABEL_NAME, ROW_VALUE_NAME, PANEL_TITLE_NAME, PANEL_DESCRIPTION_NAME,
        ANCHOR_TAB_NAME, TAB_LABEL_NAME, TAB_LINE_NAME,
    ]
    shown = [DISPLAY_NAME, ENABLED_TEXT, DISABLED_TEXT, *row_texts]
    require_literals(options, OPTIONS_PATH, OPTIONS_REVISION, SAVE_SLOT, *names, *shown)
    runtime = compiled_package(BLUEPRINT_PATH)
    require_literals(runtime, BLUEPRINT_PATH, GRAPH_REVISION, PANINI_CVAR, f"{PANINI_CVAR} ")

    require_defaults(SAVE_PATH, SETTING_DEFAULTS, {})
    require_defaults(FOCUSABLE_ROW_PATH, {"is_focusable": True}, {})
    require_row_highlight()
    require_defaults(OPTIONS_PATH, OPTIONS_DEFAULTS, OPTIONS_REFERENCES)
    require_defaults(BLUEPRINT_PATH, RUNTIME_DEFAULTS, RUNTIME_REFERENCES)

    if class_defaults(OPTIONS_PATH).get_editor_property("visibility") != unreal.SlateVisibility.HIT_TEST_INVISIBLE:
        raise RuntimeError(f"{OPTIONS_NAME} must be hit-test invisible, or it blocks clicks")

    heading = class_defaults(HEADING_PATH)
    style_id = str(style_source().get_editor_property("text_settings").get_editor_property("font_style_id"))

    if str(heading.get_editor_property("text_settings").get_editor_property("font_style_id")) != style_id:
        raise RuntimeError(f"{HEADING_NAME} does not carry the game's heading style {style_id!r}")

    if heading.get_editor_property("enable_localization"):
        raise RuntimeError(f"{HEADING_NAME} must not look its text up as a localization key")

    if feature_names() != {**CONFIG_NAMES, PACK_NAME: PLUGIN_NAME}:
        raise RuntimeError(f"{FEATURE_PATH} still carries the template's names {feature_names()}; run pipeline.ps1 -Setup")

    problems = subsystem_data_problems(PLUGIN_NAME, [f"{BLUEPRINT_PATH}.{BLUEPRINT_NAME}_C"])

    if problems:
        raise RuntimeError("\n".join(problems))


def main() -> None:
    stage = os.environ["PANINI_PRESS_STAGE"]
    action = {"SETUP": setup, "VERIFY": verify}[stage]
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.scan_paths_synchronous(["/Test", f"/{PLUGIN_NAME}"], True)
    action()
    unreal.log(f"PANINI_PRESS {stage} DONE")


main()
