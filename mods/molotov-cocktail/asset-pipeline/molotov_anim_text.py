"""Text transforms that derive the Molotov's animation assets from the vanilla RGD5 ones.

Unreal exposes the montage fields involved (CompositeSections, SlotAnimTracks, Notifies,
BranchingPointMarkers) only as T3D / ImportText strings, so the edits are made on that text:

  - Throw montages lose their leading "TearOff" (pin pull) section; every later section,
    segment and notify moves earlier by its length. The tear-off's gameplay notifies
    (hand IK and OnPullCotter) are kept at t=0, while its pin rumble and sound are dropped.
  - The anim collection's inactive long idles (Skif fiddling with the item) never start.

Pure Python so it can be unit tested outside the editor; editor_molotov_anims.py applies it.
"""

import re

KEPT_TEAR_OFF_NOTIFIES = ("AnimNotify_HandIK", "AnimNotify_WeaponAction")
LONG_IDLE_DELAY_SECONDS = 1.0e9
TEAR_OFF_SECTION = "TearOff"
TIME_TOLERANCE = 1.0e-3


def split_top_level(body: str) -> list[str]:
    """Split ImportText items on commas outside parentheses and quotes."""
    items, depth, is_quoted, start = [], 0, False, 0

    for index, character in enumerate(body):
        if character == '"':
            is_quoted = not is_quoted
        elif is_quoted:
            continue
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            items.append(body[start:index])
            start = index + 1

    if body[start:]:
        items.append(body[start:])

    return items


def unwrap(text: str) -> str:
    assert text.startswith("(") and text.endswith(")"), f"not a parenthesised value: {text[:80]}"
    return text[1:-1]


def parse_struct(text: str) -> dict[str, str]:
    fields = {}

    for item in split_top_level(unwrap(text)):
        key, value = item.split("=", 1)
        fields[key] = value

    return fields


def format_struct(fields: dict[str, str]) -> str:
    return "(" + ",".join(f"{key}={value}" for key, value in fields.items()) + ")"


def format_array(elements: list[str]) -> str:
    return "(" + ",".join(elements) + ")"


def format_time(seconds: float) -> str:
    return f"{seconds:.6f}"


def unquote(value: str) -> str:
    return value.strip('"')


def read_top_level_properties(t3d_text: str) -> dict[str, list[str]]:
    """Top-level object properties of a T3D export; array elements are listed in index order."""
    properties: dict[str, list[str]] = {}
    pattern = re.compile(r"^ {3}(\w+)(?:\((\d+)\))?=(.*)$")

    for line in t3d_text.splitlines():
        match = pattern.match(line)

        if match:
            name, _, value = match.groups()
            properties.setdefault(name, []).append(value)

    return properties


def montage_reference(montage_path: str) -> str:
    return f"\"/Script/Engine.AnimMontage'{montage_path}'\""


def absolute_subobject(value: str, montage_path: str) -> str:
    """Rewrite a montage-relative notify reference so it resolves to the copy's own subobject."""
    match = re.fullmatch(r"\"([^']+)'([A-Za-z0-9_]+)'\"", value)
    assert match, f"unexpected notify reference {value}"

    class_path, object_name = match.groups()
    return f"\"{class_path}'{montage_path}:{object_name}'\""


def notify_class(notify: dict[str, str]) -> str:
    reference = notify.get("Notify") or notify.get("NotifyStateClass", "")
    match = re.search(r"\.(\w+)'", reference)
    assert match, f"notify without a class: {notify}"
    return match.group(1)


def segment_end(segment: dict[str, str]) -> float:
    start = float(segment.get("StartPos", 0))
    clip = float(segment["AnimEndTime"]) - float(segment.get("AnimStartTime", 0))
    rate = abs(float(segment.get("AnimPlayRate", 1)))
    loops = int(segment.get("LoopingCount", 1))
    return start + clip / rate * loops


def shift_link(link: dict[str, str], tear_off_length: float, montage_path: str) -> dict[str, str]:
    """Move a montage-linked element (section, notify, notify end) one segment earlier."""
    shifted = dict(link)
    shifted["LinkedMontage"] = montage_reference(montage_path)
    shifted["SegmentIndex"] = str(int(link["SegmentIndex"]) - 1)
    shifted["SegmentBeginTime"] = format_time(float(link.get("SegmentBeginTime", 0)) - tear_off_length)
    shifted["LinkValue"] = format_time(float(link.get("LinkValue", 0)) - tear_off_length)
    return shifted


def shift_unlinked_time(link: dict[str, str], tear_off_length: float) -> dict[str, str]:
    shifted = dict(link)

    if "LinkValue" in link:
        shifted["LinkValue"] = format_time(max(0.0, float(link["LinkValue"]) - tear_off_length))

    return shifted


def trim_sections(sections: list[dict[str, str]], montage_path: str) -> tuple[float, list[dict[str, str]]]:
    tear_off, *remaining = sections
    assert unquote(tear_off["SectionName"]) == TEAR_OFF_SECTION, f"first section is {tear_off['SectionName']}"
    assert remaining, "montage has nothing after its tear-off"
    assert all(unquote(section.get("NextSectionName", "")) != TEAR_OFF_SECTION for section in remaining)

    tear_off_length = min(float(section["SegmentBeginTime"]) for section in remaining)
    return tear_off_length, [shift_link(section, tear_off_length, montage_path) for section in remaining]


def trim_slot_track(track_text: str, tear_off_length: float) -> str:
    track = parse_struct(track_text)
    anim_track = parse_struct(track["AnimTrack"])

    if "AnimSegments" not in anim_track:
        return track_text

    kept_segments = []

    for segment_text in split_top_level(unwrap(anim_track["AnimSegments"])):
        segment = parse_struct(segment_text)
        start = float(segment.get("StartPos", 0))

        if start < tear_off_length - TIME_TOLERANCE:
            assert abs(segment_end(segment) - tear_off_length) < TIME_TOLERANCE, (
                f"tear-off segment ends at {segment_end(segment)}, section boundary is {tear_off_length}"
            )
            continue

        segment["StartPos"] = format_time(start - tear_off_length)
        kept_segments.append(format_struct(segment))

    anim_track["AnimSegments"] = format_array(kept_segments)
    track["AnimTrack"] = format_struct(anim_track)
    return format_struct(track)


def trim_notifies(
    notifies: list[dict[str, str]], tear_off_length: float, first_section: dict[str, str], montage_path: str
) -> list[dict[str, str]]:
    kept_from_tear_off, shifted = [], []

    for notify in notifies:
        is_in_tear_off = float(notify.get("LinkValue", 0)) < tear_off_length - TIME_TOLERANCE

        if is_in_tear_off and notify_class(notify) not in KEPT_TEAR_OFF_NOTIFIES:
            continue

        moved = dict(notify)

        for reference_key in ("Notify", "NotifyStateClass"):
            if reference_key in moved:
                moved[reference_key] = absolute_subobject(moved[reference_key], montage_path)

        if is_in_tear_off:
            assert "NotifyStateClass" not in notify, f"tear-off notify state {notify_class(notify)} cannot move to t=0"

            for link_key in ("LinkedSequence", "SegmentLength"):
                moved[link_key] = first_section[link_key]

            moved.update(
                LinkedMontage=montage_reference(montage_path),
                LinkValue=format_time(0),
                SegmentBeginTime=format_time(0),
                SegmentIndex="0",
            )
            moved.pop("TriggerTimeOffset", None)
        else:
            moved.update(shift_link(notify, tear_off_length, montage_path))

        if "EndLink" in notify:
            end_link = parse_struct(notify["EndLink"])
            is_linked = "LinkedMontage" in end_link and not is_in_tear_off
            moved["EndLink"] = format_struct(
                shift_link(end_link, tear_off_length, montage_path)
                if is_linked
                else shift_unlinked_time(end_link, tear_off_length)
            )

        (kept_from_tear_off if is_in_tear_off else shifted).append(moved)

    return kept_from_tear_off + shifted


def branching_point_markers(notifies: list[dict[str, str]]) -> list[str]:
    markers = []

    for notify_index, notify in enumerate(notifies):
        if notify.get("MontageTickType") != "BranchingPoint":
            continue

        assert "NotifyStateClass" not in notify, "branching-point notify states need begin/end markers"
        trigger_time = float(notify["LinkValue"]) + float(notify.get("TriggerTimeOffset", 0))
        markers.append((trigger_time, notify_index))

    return [
        format_struct({"NotifyIndex": str(notify_index), "TriggerTime": format_time(trigger_time)})
        for trigger_time, notify_index in sorted(markers)
    ]


def has_tear_off(properties: dict[str, list[str]]) -> bool:
    """True when a TearOff section leads into later sections; a lone TearOff is the whole clip, not a pin pull."""
    sections = properties.get("CompositeSections", [])
    return len(sections) > 1 and unquote(parse_struct(sections[0])["SectionName"]) == TEAR_OFF_SECTION


def trim_tear_off(properties: dict[str, list[str]], montage_path: str) -> tuple[float, dict[str, str]]:
    """Set-command values for a montage copy at montage_path with its tear-off removed.

    Returns the removed length and {property name: ImportText value}, in the order to apply them.
    """
    sections = [parse_struct(section) for section in properties["CompositeSections"]]
    tear_off_length, trimmed_sections = trim_sections(sections, montage_path)
    notifies = trim_notifies(
        [parse_struct(notify) for notify in properties.get("Notifies", [])],
        tear_off_length,
        trimmed_sections[0],
        montage_path,
    )
    sequence_length = float(properties["SequenceLength"][0]) - tear_off_length

    return tear_off_length, {
        "CompositeSections": format_array([format_struct(section) for section in trimmed_sections]),
        "SlotAnimTracks": format_array(
            [trim_slot_track(track, tear_off_length) for track in properties["SlotAnimTracks"]]
        ),
        "Notifies": format_array([format_struct(notify) for notify in notifies]),
        "BranchingPointMarkers": format_array(branching_point_markers(notifies)),
        "SequenceLength": format_time(sequence_length),
    }


def disable_long_idles(weapon_animations_text: str) -> str:
    """Push the inactive long idle out of reach so Skif never fiddles with the held item."""
    replaced, count = re.subn(
        r"TimeToLaunchInactiveIdle=[0-9.]+",
        f"TimeToLaunchInactiveIdle={format_time(LONG_IDLE_DELAY_SECONDS)}",
        weapon_animations_text,
    )
    assert count == 1, f"expected one TimeToLaunchInactiveIdle, found {count}"
    return replaced


def throw_montage_paths(internal_animations_text: str) -> list[str]:
    """Object paths of every montage the collection plays for a throw (not for a cancel)."""
    throw_text = parse_struct(internal_animations_text)["Throw"]
    return sorted(set(re.findall(r"AnimMontage'([^']+)'", throw_text)))


def retarget_montages(collection_text: str, replacements: dict[str, str]) -> str:
    retargeted = collection_text

    for vanilla_path, molotov_path in replacements.items():
        reference = f"'{vanilla_path}'"
        assert reference in retargeted, f"{vanilla_path} not referenced by the collection"
        retargeted = retargeted.replace(reference, f"'{molotov_path}'")

    return retargeted
