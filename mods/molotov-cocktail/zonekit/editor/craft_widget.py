"""Create the focusable UMG action inserted into the inventory context menu."""

import unreal

from blueprint_spec import (
    CRAFT_BUTTON_NAME,
    CRAFT_WIDGET_NAME,
    CRAFT_WIDGET_PATH,
    PLUGIN_NAME,
)

# The action mirrors a vanilla W_RightClickMenuItem row: its backgrounds, label font and text colours.
MENU_ROW_TEXTURES = "/Game/GameLite/FPS_Game/UIRemaster/UITextures/Inventory/RightClickMenu"
ROW_BACKGROUND = f"{MENU_ROW_TEXTURES}/T_ddm_menuslot"
ROW_BACKGROUND_HOVERED = f"{MENU_ROW_TEXTURES}/T_ddm_menuslot_active"
ROW_BACKGROUND_SIZE = (241, 31)
ROW_GAP = 1
ROW_NAME = "CraftRow"

LABEL_FONT = "/Game/GameLite/FPS_Game/UIRemaster/Fonts/Rubik"
LABEL_FONT_SIZE = 12
LABEL_INSET = 7
LABEL_NAME = "CraftLabel"
TEXT_COLOR = (0.266356, 0.266356, 0.223228)
TEXT_COLOR_HOVERED = (0.584078, 0.234551, 0.018500)
DISABLED_TEXT_OPACITY = 0.5


def set_protected_property(target: unreal.Object, property_name: str, value: str) -> None:
    """Zone Kit's editor Python protects the widget tree's root and the designer-variable flag."""
    unreal.SystemLibrary.execute_console_command(None, f"set {target.get_path_name()} {property_name} {value}")


def load_required(asset_path: str) -> unreal.Object:
    asset = unreal.load_asset(asset_path)

    if asset is None:
        raise RuntimeError(f"{CRAFT_WIDGET_PATH} needs the vanilla asset {asset_path}")

    return asset


def text_color(color: tuple[float, float, float], opacity: float = 1.0) -> unreal.SlateColor:
    return unreal.SlateColor(specified_color=unreal.LinearColor(*color, opacity))


def row_brush(texture_path: str) -> unreal.SlateBrush:
    return unreal.WidgetLibrary.make_brush_from_texture(load_required(texture_path), *ROW_BACKGROUND_SIZE)


def row_style() -> unreal.ButtonStyle:
    """Button states do the hover swap the vanilla row drives from native code."""
    no_padding = unreal.Margin(0.0, 0.0, 0.0, 0.0)
    states = {
        "normal": row_brush(ROW_BACKGROUND),
        "hovered": row_brush(ROW_BACKGROUND_HOVERED),
        "pressed": row_brush(ROW_BACKGROUND_HOVERED),
        "disabled": row_brush(ROW_BACKGROUND),
        "normal_foreground": text_color(TEXT_COLOR),
        "hovered_foreground": text_color(TEXT_COLOR_HOVERED),
        "pressed_foreground": text_color(TEXT_COLOR_HOVERED),
        "disabled_foreground": text_color(TEXT_COLOR, DISABLED_TEXT_OPACITY),
        "normal_padding": no_padding,
        "pressed_padding": no_padding,
    }
    style = unreal.ButtonStyle()

    for state_name, value in states.items():
        style.set_editor_property(state_name, value)

    return style


def label_font() -> unreal.SlateFontInfo:
    font = unreal.SlateFontInfo()
    font.set_editor_property("font_object", load_required(LABEL_FONT))
    font.set_editor_property("typeface_font_name", "Regular")
    font.set_editor_property("size", LABEL_FONT_SIZE)
    return font


def ensure_button(tree: unreal.Object) -> unreal.Button:
    button = unreal.find_object(tree, CRAFT_BUTTON_NAME)

    if button is None:
        button = unreal.new_object(unreal.Button, outer=tree, name=CRAFT_BUTTON_NAME)
        button.set_tool_tip_text(unreal.Text("Requires 1 Vodka and 1 Bandage"))
        button.set_is_enabled(False)
        set_protected_property(button, "bIsVariable", "True")

    return unreal.Button.cast(button)


def ensure_label(tree: unreal.Object, button: unreal.Button) -> unreal.TextBlock:
    label = unreal.find_object(tree, LABEL_NAME)

    if label is None:
        label = unreal.new_object(unreal.TextBlock, outer=tree, name=LABEL_NAME)
        label.set_text(unreal.Text("Craft Molotov"))
        button.set_content(label)

    return unreal.TextBlock.cast(label)


def ensure_row(tree: unreal.Object, button: unreal.Button) -> unreal.SizeBox:
    """The row's fixed height, with the gap the vanilla rows leave below their background."""
    row = unreal.find_object(tree, ROW_NAME)

    if row is None:
        row = unreal.new_object(unreal.SizeBox, outer=tree, name=ROW_NAME)
        row.set_content(button)
        set_protected_property(tree, "RootWidget", row.get_path_name())

    return unreal.SizeBox.cast(row)


def style_craft_row(row: unreal.SizeBox, button: unreal.Button, label: unreal.TextBlock) -> None:
    row.set_height_override(ROW_BACKGROUND_SIZE[1] + ROW_GAP)
    unreal.SizeBoxSlot.cast(button.get_editor_property("slot")).set_padding(unreal.Margin(0.0, 0.0, 0.0, ROW_GAP))
    button.set_style(row_style())

    label.set_font(label_font())
    # The vanilla label's design default is upper case, but in game its rows read as written.
    label.set_text_transform_policy(unreal.TextTransformPolicy.NONE)
    # The button's foreground colour reaches the label only while the label inherits it.
    label.set_color_and_opacity(unreal.SlateColor(color_use_rule=unreal.SlateColorStylingMode.USE_COLOR_FOREGROUND))
    label_slot = unreal.ButtonSlot.cast(label.get_editor_property("slot"))
    label_slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_LEFT)
    label_slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_CENTER)
    label_slot.set_padding(unreal.Margin(LABEL_INSET, 0.0, 0.0, 0.0))


def ensure_craft_widget() -> None:
    blueprint = unreal.load_asset(CRAFT_WIDGET_PATH) if unreal.EditorAssetLibrary.does_asset_exist(
        CRAFT_WIDGET_PATH
    ) else None

    if blueprint is None:
        factory = unreal.WidgetBlueprintFactory()
        factory.set_editor_property("parent_class", unreal.UserWidget)
        factory.set_editor_property("edit_after_new", False)
        blueprint = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            CRAFT_WIDGET_NAME, f"/{PLUGIN_NAME}", unreal.WidgetBlueprint, factory
        )

        if blueprint is None:
            raise RuntimeError(f"could not create {CRAFT_WIDGET_PATH}")

    tree = unreal.find_object(blueprint, "WidgetTree")

    if tree is None:
        raise RuntimeError(f"{CRAFT_WIDGET_PATH} has no widget tree")

    button = ensure_button(tree)
    label = ensure_label(tree, button)
    style_craft_row(ensure_row(tree, button), button, label)

    unreal.BlueprintEditorLibrary.compile_blueprint(blueprint)
    check_craft_widget(blueprint)

    if not unreal.EditorAssetLibrary.save_asset(CRAFT_WIDGET_PATH, only_if_is_dirty=False):
        raise RuntimeError(f"could not save {CRAFT_WIDGET_PATH}")


def check_craft_widget(blueprint: unreal.WidgetBlueprint) -> None:
    tree = unreal.find_object(blueprint, "WidgetTree")
    button = unreal.Button.cast(unreal.find_object(tree, CRAFT_BUTTON_NAME)) if tree is not None else None

    if button is None or not isinstance(button.get_content(), unreal.TextBlock):
        raise RuntimeError(f"{CRAFT_WIDGET_PATH} is missing its labeled Craft button")

    if not button.get_editor_property("is_focusable"):
        raise RuntimeError(f"{CRAFT_WIDGET_PATH}'s Craft button must accept controller focus")

    style = button.get_editor_property("widget_style")
    background = unreal.WidgetLibrary.get_brush_resource(style.get_editor_property("normal"))
    font = button.get_content().get_editor_property("font").get_editor_property("font_object")

    if background != unreal.load_asset(ROW_BACKGROUND) or font != unreal.load_asset(LABEL_FONT):
        raise RuntimeError(f"{CRAFT_WIDGET_PATH} does not carry the vanilla menu row's background and font")

    defaults = unreal.get_default_object(unreal.BlueprintEditorLibrary.generated_class(blueprint))
    defaults.get_editor_property(CRAFT_BUTTON_NAME)
