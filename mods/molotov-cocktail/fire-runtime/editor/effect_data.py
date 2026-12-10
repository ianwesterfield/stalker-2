"""ApplyEffectComponent effect lists, read and written through struct text.

InteractEffectData and PrototypeSID expose no fields to Python, so their contents travel as
exported text such as (PrototypeSID=(Value="MolotovBurning")).
"""

import re

import unreal

PROTOTYPE_SID_TEXT = re.compile(r'PrototypeSID=\(Value="([^"]*)"\)')


def make_effects(effect_sids: list[str]) -> list:
    effects = []

    for effect_sid in effect_sids:
        effect = unreal.InteractEffectData()
        effect.import_text(f'(PrototypeSID=(Value="{effect_sid}"))')
        effects.append(effect)

    return effects


def effect_sids(component: unreal.Object) -> list[str]:
    sids = []

    for effect in component.get_editor_property("effects_to_apply"):
        match = PROTOTYPE_SID_TEXT.search(effect.export_text())
        sids.append(match.group(1) if match else f"unparsed {effect.export_text()}")

    return sids
