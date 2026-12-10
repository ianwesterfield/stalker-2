"""Single source of truth for the MolotovFire Zone Kit mod: asset names, member variables, tuning.

Replaces the UE4SS MolotovFire scripts' bottle behavior and crafting with a ModWorldSubsystem Blueprint.
Imported by the T3D graph builder (system Python) and the Zone Kit scripts (editor Python), so it must
stay free of `unreal` imports.
"""

PLUGIN_NAME = "MolotovFire"
BLUEPRINT_NAME = "BP_MolotovFire"
BLUEPRINT_PATH = f"/{PLUGIN_NAME}/{BLUEPRINT_NAME}"
BLUEPRINT_CLASS = f"{BLUEPRINT_PATH}.{BLUEPRINT_NAME}_C"
SUBSYSTEM_PARENT_CLASS = "/Script/Stalker2.ModWorldSubsystem"

# A burning patch of the pool: the ambient bonfire (flames, light, sound and a BurnTriggerCollider that
# burns the player) with its log pile hidden at spawn, plus our own ApplyEffectComponent that the
# subsystem uses to set NPCs alight.
FIRE_PATCH_NAME = "BP_MolotovFirePatch"
FIRE_PATCH_PATH = f"/{PLUGIN_NAME}/{FIRE_PATCH_NAME}"
FIRE_PATCH_CLASS = f"{FIRE_PATCH_PATH}.{FIRE_PATCH_NAME}_C"
BONFIRE_CLASS = "/Game/_Stalker_2/VFX/Environment/BonFire/Blueprint/BP_BonFire.BP_BonFire_C"
BONFIRE_LOG_PILE = "SM_vil_fire_death_01"
FIRE_PATCH_EFFECT = "MolotovBurn"
BURN_EFFECT_SID = "MolotovBurning"  # pak EffectPrototypes/MolotovEffects.cfg
# The bonfire's StaticEnvironmentNiagara only shows its ember bed when spawned at runtime: GSC's static
# environment system, which never registers runtime spawns, drives its flame emitters. So each patch
# carries an ordinary Niagara fuel fire as well. It emits from its origin, so it is lifted back out of the
# ground by the same GROUND_SINK that buries the patch.
FIRE_PATCH_FLAMES = "MolotovFlames"
FIRE_PATCH_FLAME_SYSTEM = "/Game/_Stalker_2/VFX/Environment/Fire/Niagara/NS_Fire_Kerosene_2.NS_Fire_Kerosene_2"

# Saved into BP_MolotovFire by the pasted graph's comment box; verify_mod.py refuses older pastes.
GRAPH_REVISION = "MolotovFire graph r42: the lit rag carries a flickering torch light"

ACTOR_CLASS = "/Script/Engine.Actor"
APPLY_EFFECT_CLASS = "/Script/Stalker2.ApplyEffectComponent"
EXPLOSION_COMPONENT_CLASS = "/Script/Stalker2.GrenadeExplosionComponent"
GRENADE_CLASS = "/Script/Stalker2.Grenade"
OBJ_CLASS = "/Script/Stalker2.Obj"
STATIC_MESH_COMPONENT_CLASS = "/Script/Engine.StaticMeshComponent"

# Grenade.SID is not Blueprint-visible, but only the molotov's thrown mesh (pak
# MeshPrototypes/MolotovMeshes.cfg) carries the M_MolotovRag material on one of its first slots.
MOLOTOV_MATERIAL_MARKER = "MolotovRag"
MOLOTOV_MATERIAL_SLOTS = 4

# Throw detection from the bottle's own movement (cm/s and s). Actual blocking hits, not velocity
# changes, trigger impact detonation. A pending hit also arms short throws whose materials arrived
# after they landed. The fallback fuse covers water/bushes that produce no blocking hit.
ARM_SPEED = 1200.0
FUSE_SECONDS = 3.5

BURN_RADIUS = 650.0  # splash, matches ExplosionMolotov ConcussionRadius
POOL_BURN_RADIUS = 210.0  # standing in a patch's flames
POOL_BURN_INTERVAL_SECONDS = 1.0

# Pool layout, ported from ground_fire.lua: (patch count, distance min/max cm, lifetime min/max s, scale).
# The heart burns longest and the ragged edge dies first.
FIRE_RINGS = [
    (1, 0.0, 0.0, 40.0, 45.0, 1.4),
    (4, 35.0, 65.0, 32.0, 40.0, 1.2),
    (5, 70.0, 110.0, 24.0, 32.0, 1.0),
]
# Offsets stretch along the throw and narrow across it, and the splash carries past the impact.
SPLASH_ALONG_STRETCH = 1.5
SPLASH_ACROSS_STRETCH = 0.8
SPLASH_CARRY = 30.0
GROUND_TRACE_UP = 150.0  # clears tall grass
GROUND_TRACE_DOWN = 1500.0  # reaches downslope
GROUND_SINK = 30.0  # bonfire flames emit from the log-pile top; sink the patch to grass level

# The burning rag, ported from rag_fire.lua. The held bottle is the player's visible WeaponInHandsMesh
# showing the MolotovBottle plugin's mesh; it is matched by name so this plugin never references (and
# cooks a copy of) the other plugin's asset. A fresh component is made on every equip.
SKELETAL_MESH_COMPONENT_CLASS = "/Script/Engine.SkeletalMeshComponent"
SKELETAL_MESH_ACTOR_CLASS = "/Script/Engine.SkeletalMeshActor"
SKELETAL_MESH_CLASS = "/Script/Engine.SkeletalMesh"
NIAGARA_COMPONENT_CLASS = "/Script/Niagara.NiagaraComponent"
NIAGARA_SYSTEM_CLASS = "/Script/Niagara.NiagaraSystem"
HELD_BOTTLE_MESH_NAME = "SK_MolotovBottle"
# The player-burn system samples its parent skeletal mesh, so its fire crawls the swinging rag itself.
# In-hands meshes render with GSC's Foreground FOV (PrimitiveComponent.SetForeground), not Unreal's
# FirstPersonPrimitiveType; they also render after translucency, so the vanilla flame sprites only showed
# round the rag's outline; setup copies the system with a depth-test-off flame material (rag_fire_assets.py).
RAG_FIRE_SOURCE_SYSTEM = "/Game/_Stalker_2/VFX/Player/NS_Character_Fire.NS_Character_Fire"
RAG_FIRE_SOURCE_MATERIAL = "/Game/_Stalker_2/VFX/Cinematic/E06_MQ02/M_VFX_Fire_Cin_4.M_VFX_Fire_Cin_4"
RAG_FIRE_SYSTEM = f"/{PLUGIN_NAME}/NS_MolotovRagFire.NS_MolotovRagFire"
RAG_FIRE_MATERIAL = f"/{PLUGIN_NAME}/M_MolotovRagFire.M_MolotovRagFire"
RAG_FIRE_RENDERER = "fire001_1.NiagaraSpriteRendererProperties_0"
RAG_FIRE_BONE = "jnt_fuse_02"
RAG_SPAWN_MESH = f"/{PLUGIN_NAME}/SK_MolotovRagSpawn.SK_MolotovRagSpawn"
RAG_SAMPLER_MATERIAL = f"/{PLUGIN_NAME}/M_MolotovRagSampler.M_MolotovRagSampler"
# A smoke sprite at the rag blanks the view when sprinting pushes the camera through it. The fire001 flame
# sprite read as a separate fire beside the rag once M_MolotovRag burned the cloth and its fringe itself.
RAG_MUTED_EMITTERS = ("smoke", "fire001")
RAG_MATERIAL_SLOT = 2  # SK_MolotovBottle's MI_molotov_rag
RAG_DROOP_PARAMETER = "DroopStrength"  # material droop stacks on bone motion into vertex spikes
# The rag material creeps its singe inward from this game time (bottle-assets material_singe.py); the
# material's Time node and GetTimeSeconds both read the world's game clock.
RAG_BURN_START_PARAMETER = "BurnStart"

# The lit rag is a torch: a movable point light rides the bottle's rag bone and flickers on two Perlin
# octaves. Units match BP_BonFire's MainLight (75 lm, 320 cm). No shadows: the hands would shadow the room.
POINT_LIGHT_CLASS = "/Script/Engine.PointLight"
POINT_LIGHT_COMPONENT_CLASS = "/Script/Engine.PointLightComponent"
RAG_LIGHT_LUMENS = 60.0
RAG_LIGHT_RADIUS = 550.0
RAG_LIGHT_COLOR = (1.0, 0.62, 0.28)
RAG_LIGHT_CASTS_SHADOWS = False
RAG_LIGHT_FLICKER_DEPTH = 0.35  # fraction of RAG_LIGHT_LUMENS the flicker swings either way
RAG_LIGHT_FLICKER_RATES = (7.0, 19.0)  # Perlin octaves (per second), weighted 0.7 / 0.3

# The button is inserted into the live backpack; neither the vanilla widget nor its menu is replaced.
BACKPACK_CLASS = "/Game/GameLite/FPS_Game/UIRemaster/Inventory/W_Inventory.W_Inventory_C"
CRAFT_MENU_ITEM_CLASS = "/Script/Stalker2.RightClickMenuItemWidget"
CRAFT_WIDGET_NAME = "WBP_MolotovCraft"
CRAFT_WIDGET_PATH = f"/{PLUGIN_NAME}/{CRAFT_WIDGET_NAME}"
CRAFT_WIDGET_CLASS = f"{CRAFT_WIDGET_PATH}.{CRAFT_WIDGET_NAME}_C"
CRAFT_BUTTON_NAME = "CraftButton"
CRAFT_INGREDIENTS = ("Vodka", "Bandage")
CRAFT_OUTPUT = "GrenadeMolotov"
CRAFT_QUEST_NODE = "MolotovCraft_TakeVodka"
PROTOTYPE_SID_STRUCT = "/Script/Stalker2.PrototypeSID"
# The context menu doesn't expose its item, so the craft action follows the last hovered slot. The slot's
# rendered image carries the item's Icon/Icon1x1 texture from ItemPrototypes.cfg, matched by texture name.
CRAFT_SLOT_CLASS = "/Script/Stalker2.InteractableItemSlotBaseWidget"
CRAFT_SLOT_BASE_CLASS = "/Script/Stalker2.ItemSlotBaseWidget"
CRAFT_ICON_CLASS = "/Script/Stalker2.ImageWidget"
CRAFT_IMAGE_NAME = "ImageObj"
# How far below its slot's widget-tree number the image widget's own tree number can sit (4 in the PDA slots).
CRAFT_IMAGE_TREE_OFFSETS = tuple(range(1, 65))
CRAFT_INGREDIENT_ICONS = ("T_cns_cossacks_vodka_01", "T_cns_cossacks_vodka_01_1x1", "T_cns_bandage_01")
# Also the hover sampling rate: a right-click sooner than this after reaching an item may read the previous one.
CRAFT_REFRESH_SECONDS = 0.1
CRAFT_TIMEOUT_SECONDS = 2.0

# Probe markers: empty folders under <game Saved>, because PrintString is stripped from
# the shipping game and Blueprints cannot write file contents. Releases ship with them off;
# set IsProbeLogging in VALUE_DEFAULTS and rerun the pipeline's -Setup to diagnose a build.
PROBE_FOLDER = "MolotovFire/Probes/"

# Tracked grenade states, one per element of the parallel Grenade* arrays.
WATCHING, FLYING, FINISHED = 0, 1, 2

# name -> (kind, class path for object/class kinds)
VARIABLES = {
    "GrenadeClass": ("class", GRENADE_CLASS),
    "ObjClass": ("class", OBJ_CLASS),
    "FirePatchClass": ("class", FIRE_PATCH_CLASS),
    "StaticMeshComponentClass": ("class", STATIC_MESH_COMPONENT_CLASS),
    "ExplosionComponentClass": ("class", EXPLOSION_COMPONENT_CLASS),
    "Grenades": ("object_array", ACTOR_CLASS),
    "GrenadeStates": ("int_array", None),
    "GrenadeLocations": ("vector_array", None),
    "GrenadeVelocities": ("vector_array", None),
    "GrenadeFlightTimes": ("double_array", None),
    "GrenadeHitBound": ("bool_array", None),
    "GrenadeHitPending": ("bool_array", None),
    "GrenadeHitLocations": ("vector_array", None),
    "FireEffects": ("object_array", APPLY_EFFECT_CLASS),
    "LiveFireCount": ("int", None),
    "PoolTimer": ("double", None),
    "BurnCount": ("int", None),
    "DetonationCount": ("int", None),
    "PatchAngle": ("double", None),
    "PatchDistance": ("double", None),
    "IsProbeLogging": ("bool", None),
    "PatchRings": ("int_array", None),
    "RingDistanceMin": ("double_array", None),
    "RingDistanceMax": ("double_array", None),
    "RingLifetimeMin": ("double_array", None),
    "RingLifetimeMax": ("double_array", None),
    "RingScale": ("double_array", None),
    "LastFlames": ("object", NIAGARA_COMPONENT_CLASS),
    "SkeletalMeshComponentClass": ("class", SKELETAL_MESH_COMPONENT_CLASS),
    "RagSamplerClass": ("class", SKELETAL_MESH_ACTOR_CLASS),
    "RagSampler": ("object", SKELETAL_MESH_ACTOR_CLASS),
    "RagSpawnMesh": ("object", SKELETAL_MESH_CLASS),
    "RagFireSystem": ("object", NIAGARA_SYSTEM_CLASS),
    "HeldBottle": ("object", SKELETAL_MESH_COMPONENT_CLASS),
    "LitBottle": ("object", SKELETAL_MESH_COMPONENT_CLASS),
    "RagFire": ("object", NIAGARA_COMPONENT_CLASS),
    "RagLightClass": ("class", POINT_LIGHT_CLASS),
    "PointLightComponentClass": ("class", POINT_LIGHT_COMPONENT_CLASS),
    "RagLight": ("object", POINT_LIGHT_CLASS),
    "BackpackClass": ("class", BACKPACK_CLASS),
    "CraftMenuItemClass": ("class", CRAFT_MENU_ITEM_CLASS),
    "CraftWidgetClass": ("class", CRAFT_WIDGET_CLASS),
    "CraftSlotClass": ("class", CRAFT_SLOT_CLASS),
    "CraftHoverSeen": ("bool", None),
    "CraftHoverMatch": ("bool", None),
    "CraftImageFound": ("bool", None),
    "CraftImageTreeOffsets": ("int_array", None),
    "CraftTargetMatch": ("bool", None),
    "CraftBackpack": ("object", BACKPACK_CLASS),
    "CraftWidget": ("object", CRAFT_WIDGET_CLASS),
    "CraftRecipe": ("struct", PROTOTYPE_SID_STRUCT),
    "CraftRefreshAt": ("double", None),
    "CraftDeadline": ("double", None),
    "CraftBefore": ("int", None),
    "CraftPlayer": ("object", OBJ_CLASS),
}

# Class and asset references live in class defaults set by setup_mod.py: pasting drops object pin defaults.
CLASS_DEFAULTS = {name: class_path for name, (kind, class_path) in VARIABLES.items() if kind == "class"}
OBJECT_DEFAULTS = {"RagFireSystem": RAG_FIRE_SYSTEM, "RagSpawnMesh": RAG_SPAWN_MESH}
STRUCT_DEFAULTS = {"CraftRecipe": f'(Value="{CRAFT_QUEST_NODE}")'}

VALUE_DEFAULTS = {
    "CraftImageTreeOffsets": list(CRAFT_IMAGE_TREE_OFFSETS),
    "IsProbeLogging": False,
    "PatchRings": [ring_index for ring_index, ring in enumerate(FIRE_RINGS) for _ in range(ring[0])],
    "RingDistanceMin": [ring[1] for ring in FIRE_RINGS],
    "RingDistanceMax": [ring[2] for ring in FIRE_RINGS],
    "RingLifetimeMin": [ring[3] for ring in FIRE_RINGS],
    "RingLifetimeMax": [ring[4] for ring in FIRE_RINGS],
    "RingScale": [ring[5] for ring in FIRE_RINGS],
}
