"""Names, settings and class paths shared by Panini Press's graph generators and its Zone Kit setup."""

PLUGIN_NAME = "PaniniPress"
DISPLAY_NAME = "Panini Press"
BLUEPRINT_NAME = f"BP_{PLUGIN_NAME}"
BLUEPRINT_PATH = f"/{PLUGIN_NAME}/{BLUEPRINT_NAME}"
SUBSYSTEM_CLASS = "/Script/Stalker2.ModWorldSubsystem"

# The options widget sits unseen in the viewport, builds the mod's tab and rows in Options and
# holds the values; the heading is a child of the game's own text widget; the save class is the
# slot file.
OPTIONS_NAME = f"WBP_{PLUGIN_NAME}_Options"
OPTIONS_PATH = f"/{PLUGIN_NAME}/{OPTIONS_NAME}"
OPTIONS_CLASS = f"{OPTIONS_PATH}.{OPTIONS_NAME}_C"
HEADING_NAME = f"WBP_{PLUGIN_NAME}_Heading"
HEADING_PATH = f"/{PLUGIN_NAME}/{HEADING_NAME}"
HEADING_CLASS = f"{HEADING_PATH}.{HEADING_NAME}_C"
SAVE_NAME = f"SG_{PLUGIN_NAME}"
SAVE_PATH = f"/{PLUGIN_NAME}/{SAVE_NAME}"
SAVE_CLASS = f"{SAVE_PATH}.{SAVE_NAME}_C"
SAVE_PIN = "AsSG Panini Press"
# A slot name that climbs out of SaveGames lands in the mod's own folder: Saved\PaniniPress\settings.sav.
SAVE_SLOT = f"../{PLUGIN_NAME}/settings"

GRAPH_REVISION = "Panini Press graph r13: the fade's bounds are settings, each held in its safe range"
OPTIONS_REVISION = "Panini Press options r28: the tab follows native selection beside other mods' tabs"
# Below every game widget, so the options widget ticks before the Options menu is drawn in the
# same frame. The panel writer it puts inside the menu writes the description last.
OPTIONS_Z_ORDER = "-1000"

CHECK_INTERVAL_SECONDS = 0.5
SCAN_INTERVAL_SECONDS = 0.25
# After opening, keep the page and focus against native code putting back Accessibility's this long.
KEYBOARD_HOLD_SECONDS = 0.5

# How a row shows its value. The game's slider row only ever draws a whole number, so the options
# widget writes the value text itself: a toggle is a two-position slider that reads Enabled or
# Disabled, a decimal shows the stepped value, a whole number shows it without a fraction.
CHOICE, TOGGLE, DECIMAL, WHOLE = "choice", "toggle", "decimal", "whole"
ENABLED_TEXT = "Enabled"
DISABLED_TEXT = "Disabled"

# A setting's "off" is the value that leaves the game as it was; it is used while Enabled is off.
# The gameplay graph holds every value within its setting's range before using it, so a
# hand-edited settings file can't take one past a limit.
ENABLED = "ModEnabled"
ENABLED_SETTING = {
    "id": ENABLED, "label": "Enabled", "format": TOGGLE,
    "default": 1.0, "min": 0.0, "max": 1.0, "step": 1.0,
    "description": "Turns Panini Press on or off. Off puts the projection, hands distance and hands FOV back "
                   "to the game's own; the values below are kept.",
}

# The weight is the engine's Panini cvar D, compared with the live value every frame. The other
# Panini cvar (S, hard vertical compression) made the watch crop and the perspective worse in
# testing, so it is left at the engine default.
WEIGHT = "PaniniWeight"
PANINI_CVAR = "r.LensDistortion.Panini.D"
WEIGHT_SETTING = {
    "id": WEIGHT, "label": "Panini weight",
    "format": DECIMAL, "default": 0.45, "min": 0.0, "max": 1.0, "step": 0.05, "off": 0.0,
    "description": "Press the stretch out of the edges of a wide view. 0 is off; 1 is full strength. "
                   "Does not change your FOV.",
}

# The first-person rig is drawn by GSC's foreground materials with a lens of their own, whose
# half-angle tangent is MPC_FOV.TanFOV. The game rewrites it when the FOV setting changes and
# through aiming, binocular and item-use transitions. A larger value draws the hands, watch and
# weapon smaller, as if held farther from the camera, whatever the world FOV.
HANDS_DISTANCE = "HandsDistance"
TAN_FOV_PARAMETER = "TanFOV"
FOV_COLLECTION_PATH = "/Game/_Stalker_2/Materials/MPC/MPC_FOV.MPC_FOV"
HANDS_DISTANCE_SETTING = {
    "id": HANDS_DISTANCE, "label": "Hands distance",
    "format": DECIMAL, "default": 1.5, "min": 0.5, "max": 2.0, "step": 0.05, "off": 1.0,
    "description": "Draws your hands, watch and weapon farther away (higher) or closer (lower), so the "
                   "Panini weight doesn't push them off the edges of the screen. 1 is the game's default.",
}

# The engine's own first-person field of view, on the player's camera. The engine scales the rig
# about the camera by a transform built from the view's field of view and this one, so the same
# value draws the rig smaller on a narrower view (modding-notes, "Hands lens maths"). The
# default was tuned on a view 125 degrees wide.
HANDS_FOV = "HandsFOV"
# Below this the Hands FOV slider means "off": the camera's own first-person FOV stays disabled.
HANDS_FOV_OFF_BELOW = 1.0
HANDS_FOV_SETTING = {
    "id": HANDS_FOV, "label": "Hands FOV",
    "format": WHOLE, "default": 110.0, "min": 0.0, "max": 120.0, "step": 5.0, "off": 0.0,
    "description": "Field of view for your hands, watch and weapon, in degrees. Wider than your view draws "
                   "them smaller; narrower, larger. 0 leaves the game's default.",
}

# With the weight above 0.01 the engine works out how much the pass magnifies the middle of the
# view, in single precision. For a narrow view on a wide screen that sum divides by zero and
# the renderer dies (modding-notes, "Crash when raising the binoculars"). At 0.01 or less the
# sum is never done, and for a narrow view the pass shows next to nothing. So the weight eases
# off as the view narrows from one field of view to another, and is off below the second.
# That one may not go under 35 degrees, which clears the fault for any view up to 7,680 pixels
# wide; nor may the first go under it, or the weight would come back on for a narrow view.
VIEW_FADE_FOV = "ViewFadeFOV"
VIEW_OFF_FOV = "ViewOffFOV"
VIEW_FADE_FOV_SETTING = {
    "id": VIEW_FADE_FOV, "label": "FOV fade start",
    "format": WHOLE, "default": 50.0, "min": 35.0, "max": 120.0, "step": 5.0,
    "description": "The Panini weight starts to ease off when your view gets narrower than this many degrees, "
                   "as when you zoom in. Never less than FOV fade end.",
}
VIEW_OFF_FOV_SETTING = {
    "id": VIEW_OFF_FOV, "label": "FOV fade end",
    "format": WHOLE, "default": 35.0, "min": 35.0, "max": 100.0, "step": 5.0,
    "description": "The Panini weight is off when your view is this many degrees or narrower. It stops at 35 "
                   "to keep clear of a game crash: the engine's Panini pass fails on a very narrow view.",
}

# The binoculars cut from the wide view straight to their zoom when the aim reaches 1, and keep
# the zoom while lowering until the aim is back near 0.85, so the view's own width warns a frame
# too late. The aim climbs for 0.43 seconds first (2.3 a second), so with the binoculars in hand
# the weight also eases off from one aim value to another, and is off beyond the second.
# That one may not go over 0.8; it is the safety margin. If the subsystem reads the aim a frame
# late, a frame longer than (1 - that value) / 2.3 seconds at the end of a raise would leave the
# weight on for the cut, and 0.8 allows for a 90 ms frame. Nor may the first go over it.
BINOCULARS_FADE_AIM = "BinocularsFadeAim"
BINOCULARS_OFF_AIM = "BinocularsOffAim"
BINOCULARS_FADE_AIM_SETTING = {
    "id": BINOCULARS_FADE_AIM, "label": "Binoculars fade start",
    "format": DECIMAL, "default": 0.0, "min": 0.0, "max": 0.8, "step": 0.05,
    "description": "How far through raising the binoculars the Panini weight starts to ease off. 0 is as they "
                   "start to come up; the game zooms in at 1. Never later than Binoculars fade end.",
}
BINOCULARS_OFF_AIM_SETTING = {
    "id": BINOCULARS_OFF_AIM, "label": "Binoculars fade end",
    "format": DECIMAL, "default": 0.8, "min": 0.05, "max": 0.8, "step": 0.05,
    "description": "How far through raising the binoculars the Panini weight is off. It stops at 0.8 to keep "
                   "clear of a game crash: the engine's Panini pass fails if it is still on when they zoom in.",
}

# The eased weight moves in this many steps from full to off, so a fade is a few console
# commands, not one a frame.
FADE_STEPS = "FadeSteps"
FADE_STEPS_SETTING = {
    "id": FADE_STEPS, "label": "Fade steps",
    "format": WHOLE, "default": 10.0, "min": 2.0, "max": 40.0, "step": 2.0,
    "description": "How many steps the Panini weight takes when it eases off or back. More steps are smoother.",
}

FADE_SETTINGS = [
    VIEW_FADE_FOV_SETTING, VIEW_OFF_FOV_SETTING, BINOCULARS_FADE_AIM_SETTING, BINOCULARS_OFF_AIM_SETTING,
    FADE_STEPS_SETTING,
]
SETTINGS = [ENABLED_SETTING, WEIGHT_SETTING, HANDS_DISTANCE_SETTING, HANDS_FOV_SETTING, *FADE_SETTINGS]

# The game's Options > Game page. A Blueprint can't reach the row list directly, so it finds the
# page's first row by name and takes that row's parent.
SETTINGS_WIDGETS = "/Game/GameLite/FPS_Game/UIRemaster/View/Settings"
GAME_PAGE_PATH = f"{SETTINGS_WIDGETS}/W_GameSettings"
ANCHOR_ROW_CLASS = f"{SETTINGS_WIDGETS}/W_SettingsElementOnOff.W_SettingsElementOnOff_C"
ANCHOR_ROW_NAME = "AutoSave"
ROW_CLASS = f"{SETTINGS_WIDGETS}/W_SettingElementPercent.W_SettingElementPercent_C"
ROW_NATIVE_CLASS = "/Script/Stalker2.SettingsElementPercent"
FOCUSABLE_ROW_NAME = "WBP_PaniniPress_Row"
FOCUSABLE_ROW_PATH = f"/{PLUGIN_NAME}/{FOCUSABLE_ROW_NAME}"
FOCUSABLE_ROW_CLASS = f"{FOCUSABLE_ROW_PATH}.{FOCUSABLE_ROW_NAME}_C"
ROW_LABEL_NAME = "NameText"
ROW_VALUE_NAME = "ValueText"
# The game shows its selected row, chosen by pointer or by arrow keys, by giving the row's
# background image this texture (the row class's HoveredBackground).
ROW_BACKGROUND_NAME = "Background"
ROW_HIGHLIGHT_TEXTURE = "T_Setting_Element_Background1"
# The panel beside the list: its title and body are text widgets of the settings view.
PANEL_TITLE_NAME = "SettingName"
PANEL_DESCRIPTION_NAME = "SettingDescription"
TEXT_CLASS = "/Game/GameLite/FPS_Game/UIRemaster/CommonWidgets/W_Text.W_Text_C"
TEXT_NATIVE_CLASS = "/Script/Stalker2.TextWidget"
TEXT_SETTINGS_STRUCT = "/Script/Stalker2.TextSettings"
STYLE_SOURCE_NAME = "PostProcessingCategory"
# Top padding of the game's own slots in that list.
HEADING_GAP = 30.0
ROW_GAP = 20.0

# The strip of tabs above the pages. The mod's tab is a copy of the game's tab button, added after
# the last game tab, whose name is unique among every tab strip the game builds.
TAB_CLASS = f"{SETTINGS_WIDGETS}/SettingsNavPanelSlot.SettingsNavPanelSlot_C"
TAB_NATIVE_CLASS = "/Script/Stalker2.SettingsNavigationButton"
ANCHOR_TAB_NAME = "Accessibility"
TAB_LABEL_NAME = "ButtonText"
# The tab's underline. Native code shows it only on the selected tab, the mod's included.
TAB_LINE_NAME = "SelectLine"

ACTOR_CLASS = "/Script/Engine.Actor"
ACTOR_COMPONENT_CLASS = "/Script/Engine.ActorComponent"
CAMERA_CLASS = "/Script/Engine.CameraComponent"
# The game's character base class; PC, the player, derives from it.
CHARACTER_CLASS = "/Script/Stalker2.Obj"
COLLECTION_CLASS = "/Script/Engine.MaterialParameterCollection"
GAMEPLAY_CLASS = "/Script/Engine.GameplayStatics"
HORIZONTAL_ALIGNMENT_ENUM = "/Script/SlateCore.EHorizontalAlignment"
IMAGE_CLASS = "/Script/UMG.Image"
MATERIAL_CLASS = "/Script/Engine.KismetMaterialLibrary"
OBJECT_CLASS = "/Script/CoreUObject.Object"
OVERLAY_SLOT_CLASS = "/Script/UMG.OverlaySlot"
PANEL_CLASS = "/Script/UMG.PanelWidget"
PANEL_SLOT_CLASS = "/Script/UMG.PanelSlot"
PAWN_CLASS = "/Script/Engine.Pawn"
PLAYER_CAMERA_MANAGER_CLASS = "/Script/Engine.PlayerCameraManager"
PLAYER_CLASS = "/Script/Stalker2.PC"
PLAYER_CONTROLLER_CLASS = "/Script/Engine.PlayerController"
SAVE_GAME_CLASS = "/Script/Engine.SaveGame"
SCROLL_BOX_CLASS = "/Script/UMG.ScrollBox"
SCROLL_SLOT_CLASS = "/Script/UMG.ScrollBoxSlot"
SLATE_BRUSH_STRUCT = "/Script/SlateCore.SlateBrush"
STRING_CLASS = "/Script/Engine.KismetStringLibrary"
SWITCHER_CLASS = "/Script/UMG.WidgetSwitcher"
TEXT_LIBRARY_CLASS = "/Script/Engine.KismetTextLibrary"
UMG_LIBRARY_CLASS = "/Script/UMG.WidgetBlueprintLibrary"
USER_WIDGET_CLASS = "/Script/UMG.UserWidget"
VERTICAL_ALIGNMENT_ENUM = "/Script/SlateCore.EVerticalAlignment"
VISIBILITY_ENUM = "/Script/UMG.ESlateVisibility"
WIDGET_CLASS = "/Script/UMG.Widget"
WIDGET_LIBRARY_CLASS = "/Script/Stalker2.VictoryBPFunctionLibrary"


def row_variable(setting: dict) -> str:
    return f"{setting['id']}Row"


def value_text_variable(setting: dict) -> str:
    return f"{setting['id']}Text"


def label_variable(setting: dict) -> str:
    return f"{setting['id']}Label"


def background_variable(setting: dict) -> str:
    return f"{setting['id']}Background"
