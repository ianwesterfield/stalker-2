import unittest

from molotov_anim_text import (
    disable_long_idles,
    has_tear_off,
    parse_struct,
    read_top_level_properties,
    split_top_level,
    throw_montage_paths,
    trim_tear_off,
    unwrap,
)

COPY_PATH = "/MolotovBottle/Anims/MG_fp_molotov_light_throw.MG_fp_molotov_light_throw"
MONTAGE = "LinkedMontage=\"/Script/Engine.AnimMontage'MG_fp_rgd5_light_throw'\""
TEAR_OFF = "LinkedSequence=\"/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_tear_off.AS_fp_rgd5_light_tear_off'\""
PREPARE = "LinkedSequence=\"/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_prepare.AS_fp_rgd5_light_prepare'\""
THROW = "LinkedSequence=\"/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_throw.AS_fp_rgd5_light_throw'\""

# Excerpt of the vanilla MG_fp_rgd5_light_throw export: tear-off 0-0.5, prepare 0.5-0.866667, throw 0.866667-1.633334.
VANILLA_LIGHT_THROW = f"""Begin Object Class=/Script/Engine.AnimMontage Name="MG_fp_rgd5_light_throw"
   Begin Object Name="AnimNotify_WeaponAction_0"
      WeaponAction=OnPullCotter
   End Object
   CompositeSections(0)=(SectionName="TearOff",NextSectionName="Prepare",{MONTAGE},SegmentIndex=0,SegmentLength=0.500000,{TEAR_OFF})
   CompositeSections(1)=(SectionName="Prepare",NextSectionName="Throw",{MONTAGE},SegmentIndex=1,SegmentBeginTime=0.500000,SegmentLength=0.366667,LinkValue=0.500000,{PREPARE})
   CompositeSections(2)=(SectionName="Throw",{MONTAGE},SegmentIndex=2,SegmentBeginTime=0.866667,SegmentLength=0.766667,LinkValue=0.866667,{THROW})
   SlotAnimTracks(0)=(SlotName="SecondaryActionSlot",AnimTrack=(AnimSegments=((AnimReference="/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_tear_off.AS_fp_rgd5_light_tear_off'",AnimEndTime=0.500000),(AnimReference="/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_prepare.AS_fp_rgd5_light_prepare'",StartPos=0.500000,AnimEndTime=0.366667),(AnimReference="/Script/Engine.AnimSequence'/Game/RGD5/AS_fp_rgd5_light_throw.AS_fp_rgd5_light_throw'",StartPos=0.866667,AnimEndTime=0.766667))))
   Notifies(0)=(NotifyName="HandIK",Notify="/Script/Stalker2.AnimNotify_HandIK'AnimNotify_HandIK_0'",EndLink=(LinkValue=0.033333),TrackIndex=1,{MONTAGE},SegmentIndex=0,SegmentLength=0.500000,LinkValue=0.033333,{TEAR_OFF})
   Notifies(1)=(NotifyName="ForceFeedback",Notify="/Script/Stalker2.AnimNotify_ForceFeedback'AnimNotify_ForceFeedback_0'",TrackIndex=3,{MONTAGE},SegmentIndex=0,SegmentLength=0.500000,LinkValue=0.387001,{TEAR_OFF})
   Notifies(2)=(NotifyName="WeaponAction",Notify="/Script/Stalker2.AnimNotify_WeaponAction'AnimNotify_WeaponAction_0'",EndLink=(LinkValue=0.466667),{MONTAGE},SegmentIndex=0,SegmentLength=0.500000,LinkValue=0.466667,{TEAR_OFF})
   Notifies(3)=(NotifyName="MotionAudioEnveloper",NotifyStateClass="/Script/Stalker2.AnimNotifyState_MotionAudioEnveloper'AnimNotifyState_MotionAudioEnveloper_3'",Duration=0.288970,EndLink=({MONTAGE},SegmentIndex=1,SegmentBeginTime=0.500000,SegmentLength=0.366667,LinkValue=0.810335,{PREPARE}),TrackIndex=5,{MONTAGE},SegmentIndex=1,SegmentBeginTime=0.500000,SegmentLength=0.366667,LinkValue=0.521365,{PREPARE})
   Notifies(4)=(NotifyName="MakeAttack",Notify="/Script/Stalker2.AnimNotify_MakeAttack'AnimNotify_MakeAttack_0'",EndLink=(LinkValue=1.200000),MontageTickType=BranchingPoint,{MONTAGE},SegmentIndex=2,SegmentBeginTime=0.866667,SegmentLength=0.766667,LinkValue=1.100000,{THROW})
   BranchingPointMarkers(0)=(NotifyIndex=4,TriggerTime=1.100000)
   SequenceLength=1.633334
End Object
"""


def trimmed() -> dict[str, str]:
    tear_off_length, values = trim_tear_off(read_top_level_properties(VANILLA_LIGHT_THROW), COPY_PATH)
    assert tear_off_length == 0.5
    return values


def elements(array_text: str) -> list[dict[str, str]]:
    return [parse_struct(element) for element in split_top_level(unwrap(array_text))]


class TrimTearOffTest(unittest.TestCase):
    def test_sections_start_at_prepare_and_link_to_the_copy(self):
        sections = elements(trimmed()["CompositeSections"])

        self.assertEqual([section["SectionName"] for section in sections], ['"Prepare"', '"Throw"'])
        self.assertEqual([section["LinkValue"] for section in sections], ["0.000000", "0.366667"])
        self.assertEqual([section["SegmentIndex"] for section in sections], ["0", "1"])
        self.assertTrue(all(COPY_PATH in section["LinkedMontage"] for section in sections))

    def test_slot_track_drops_the_tear_off_segment_and_closes_the_gap(self):
        track = parse_struct(elements(trimmed()["SlotAnimTracks"])[0]["AnimTrack"])
        segments = elements(track["AnimSegments"])

        self.assertNotIn("tear_off", track["AnimSegments"])
        self.assertEqual([segment["StartPos"] for segment in segments], ["0.000000", "0.366667"])

    def test_gameplay_notifies_move_to_start_and_pin_rumble_is_dropped(self):
        notifies = elements(trimmed()["Notifies"])
        names = [notify["NotifyName"] for notify in notifies]

        self.assertEqual(names, ['"HandIK"', '"WeaponAction"', '"MotionAudioEnveloper"', '"MakeAttack"'])
        self.assertEqual([notify["LinkValue"] for notify in notifies[:2]], ["0.000000", "0.000000"])
        self.assertTrue(all("prepare" in notify["LinkedSequence"] for notify in notifies[:2]))
        self.assertIn(f"{COPY_PATH}:AnimNotify_WeaponAction_0", notifies[1]["Notify"])

        audio_end = parse_struct(notifies[2]["EndLink"])
        self.assertEqual((audio_end["SegmentIndex"], audio_end["LinkValue"]), ("0", "0.310335"))

    def test_branching_point_follows_the_release_notify(self):
        values = trimmed()
        markers = elements(values["BranchingPointMarkers"])

        self.assertEqual(markers, [{"NotifyIndex": "3", "TriggerTime": "0.600000"}])
        self.assertEqual(values["SequenceLength"], "1.133334")

    def test_lone_tear_off_section_is_not_a_pin_pull(self):
        whole_clip = f'   CompositeSections(0)=(SectionName="TearOff",{MONTAGE},SegmentIndex=0,SegmentLength=1.0,{THROW})\n'

        self.assertTrue(has_tear_off(read_top_level_properties(VANILLA_LIGHT_THROW)))
        self.assertFalse(has_tear_off(read_top_level_properties(whole_clip)))


class CollectionTextTest(unittest.TestCase):
    def test_long_idle_never_launches(self):
        text = "(InactiveLongIdles=(TimeToLaunchInactiveIdle=10.000000,Idles=()))"

        self.assertIn("TimeToLaunchInactiveIdle=1000000000.000000", disable_long_idles(text))

    def test_only_throw_montages_are_retargeted(self):
        text = (
            "(Throw=((Weak, (Character=\"/Script/Engine.AnimMontage'/Game/A.A'\"))),"
            "CancelThrow=((Weak, (Character=\"/Script/Engine.AnimMontage'/Game/Cancel.Cancel'\"))))"
        )

        self.assertEqual(throw_montage_paths(text), ["/Game/A.A"])


if __name__ == "__main__":
    unittest.main()
