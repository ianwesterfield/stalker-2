import unittest

from blueprint_spec import (
    CIVIL_TWILIGHT_ALTITUDE_DEG,
    PALETTE_CODE_LENGTH,
    PALETTE_DAY_BUCKET_COUNT,
    PALETTE_DAY_STEPS_PER_HOUR,
    PALETTE_ROOT_TOKEN,
    PALETTE_TWILIGHT_BUCKET_COUNT,
    PALETTE_TWILIGHT_MAX_HOURS,
    PALETTE_TWILIGHT_STEPS_PER_HOUR,
    SUN_HORIZON_ALTITUDE_DEG,
)
from palette_curves import sample_channel
from palette_sets import (
    build_catalog,
    curve_asset_path,
    curve_field_paths,
    day_bucket,
    field_paths,
    moving_curve_names,
    palette_commands,
    preset_asset_paths,
    reachable_cells,
    set_curves,
    struct_text,
    table_offset,
    twilight_bucket,
)
from sun_curves import declination_deg, equation_of_time_minutes, half_day_hours

# Shaped like WeatherState.export_text(): nested groups, quoted class'path' references, and a
# TransitionOverrides entry whose unnamed parentheses must not disturb the field path.
EXPORT_SAMPLE = (
    "(SkySphere=(ZenithColor=(Curve=\"/Script/Engine.CurveLinearColor'/Game/light/Curves/Clearly/"
    "ClearlyZenithColor.ClearlyZenithColor'\",TransitionOverrides=())),"
    "DirLight=(Light=(Intensity=(Curve=\"/Script/Engine.CurveFloat'/Game/light/Curves/Clearly/"
    "ClearlyIntensity.ClearlyIntensity'\",TransitionOverrides=((Stormy, (Duration=5.000000))))),"
    "LightShafts=(BloomTint=(Curve=\"/Script/Engine.CurveLinearColor'/Game/light/Curves/Clearly/"
    "ClearlyBloomTint.ClearlyBloomTint'\",TransitionOverrides=()))))"
)


class FieldLayoutTests(unittest.TestCase):
    def test_export_text_yields_each_curve_s_field_path(self) -> None:
        self.assertEqual(curve_field_paths(EXPORT_SAMPLE), {
            "ClearlyZenithColor": "SkySphere.ZenithColor",
            "ClearlyIntensity": "DirLight.Light.Intensity",
            "ClearlyBloomTint": "DirLight.LightShafts.BloomTint",
        })

    def test_struct_text_names_only_the_given_fields(self) -> None:
        text = struct_text({"DirLight.Light.Intensity": "a", "DirLight.Light.LightColor": "b", "SkyLight.Intensity": "c"})
        self.assertEqual(
            text, "(DirLight=(Light=(Intensity=(Curve=a),LightColor=(Curve=b))),SkyLight=(Intensity=(Curve=c)))"
        )


class CatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sets, self.table = build_catalog()
        self.by_code = {palette_set.code: palette_set for palette_set in self.sets}

    def set_for(self, daylight: float, twilight: float):
        offset = table_offset(day_bucket(daylight), twilight_bucket(twilight))
        return self.by_code[self.table[offset:offset + PALETTE_CODE_LENGTH]]

    def test_table_has_a_shipped_set_for_every_cell(self) -> None:
        self.assertEqual(
            len(self.table), PALETTE_DAY_BUCKET_COUNT * PALETTE_TWILIGHT_BUCKET_COUNT * PALETTE_CODE_LENGTH
        )

        for day in range(PALETTE_DAY_BUCKET_COUNT):
            for twilight in range(PALETTE_TWILIGHT_BUCKET_COUNT):
                offset = table_offset(day, twilight)
                self.assertIn(self.table[offset:offset + PALETTE_CODE_LENGTH], self.by_code)

        self.assertLess(len(self.sets), 120)

    def test_real_mornings_and_evenings_land_on_sets_within_the_bucket_error(self) -> None:
        day_error = 0.5 / PALETTE_DAY_STEPS_PER_HOUR + 1e-9
        twilight_error = 0.5 / PALETTE_TWILIGHT_STEPS_PER_HOUR + 1e-9

        for latitude in (-60.0, -33.9, 0.0, 44.34, 51.406, 65.0, 70.0):
            for day_of_year in (1, 80, 172, 266, 355):
                declination = declination_deg(day_of_year)
                sun_half = half_day_hours(declination, SUN_HORIZON_ALTITUDE_DEG, latitude)
                twilight = half_day_hours(declination, CIVIL_TWILIGHT_ALTITUDE_DEG, latitude) - sun_half

                # No longitude, Ian's winter and summer shifts, and both ends of the baked range.
                for noon_shift in (0.0, 0.127, 1.127, -1.0, 2.5):
                    noon = 12.0 + noon_shift - equation_of_time_minutes(day_of_year) / 60.0

                    for label, daylight in (("morning", 12.0 - (noon - sun_half)), ("evening", noon + sun_half - 12.0)):
                        case = (latitude, day_of_year, noon_shift, label)
                        self.assertIn((day_bucket(daylight), twilight_bucket(twilight)), reachable_cells(), case)
                        schedule = self.set_for(daylight, twilight).schedule
                        shipped_daylight = schedule.sunset - 12.0
                        self.assertAlmostEqual(shipped_daylight, min(max(daylight, 0.0), 12.0), delta=day_error, msg=case)
                        self.assertAlmostEqual(12.0 - schedule.sunrise, shipped_daylight, msg=case)
                        fitting_twilight = min(twilight, PALETTE_TWILIGHT_MAX_HOURS, 12.0 - shipped_daylight)
                        self.assertAlmostEqual(
                            schedule.dusk - schedule.sunset, fitting_twilight, delta=twilight_error, msg=case
                        )

    def test_every_set_shows_the_same_colors_at_noon_and_midnight(self) -> None:
        # The Blueprint swaps sets at 12:00 and, a day later, at midnight; neither may show.
        # Sets with no day or no night collapse that hour and are only met at the poles.
        with_day_and_night = [
            palette_set for palette_set in self.sets
            if palette_set.day_bucket > 0 and palette_set.schedule.dusk < 24.0
        ]
        sampled = with_day_and_night[::max(len(with_day_and_night) // 7, 1)]
        self.assertGreaterEqual(len(sampled), 7)
        reference = {curve.name: curve for curve in set_curves(sampled[0])}

        for palette_set in sampled[1:]:
            for curve in set_curves(palette_set):
                for channel, reference_channel in zip(curve.channels, reference[curve.name].channels):
                    for hour in (0.0, 12.0, 24.0):
                        self.assertAlmostEqual(
                            sample_channel(channel, hour), sample_channel(reference_channel, hour),
                            places=5, msg=f"{curve.name} in set {palette_set.code} at {hour}",
                        )

    def test_set_curves_are_the_moving_curves_retimed_over_the_whole_day(self) -> None:
        names = moving_curve_names()
        palette_set = self.set_for(4.5, 0.5)
        curves = set_curves(palette_set)
        self.assertEqual({curve.name for curve in curves}, {name for family in names.values() for name in family})
        self.assertIn("ClearlyIntensity", names["Clearly"])
        # Flat all day in vanilla, so the vanilla asset already fits every schedule.
        self.assertNotIn("ClearlyWetness", names["Clearly"])
        self.assertNotIn("Underground", names)

        for curve in curves:
            for channel in curve.channels:
                if channel:
                    self.assertEqual((channel[0][0], channel[-1][0]), (0.0, 24.0), curve.name)

        self.assertEqual(
            curve_asset_path(palette_set, curves[0]),
            f"/TimeZone/Palette/P{palette_set.code}/{curves[0].family}/{curves[0].name}",
        )


class CommandTests(unittest.TestCase):
    def test_one_command_per_preset_repoints_exactly_its_moving_curves(self) -> None:
        names = moving_curve_names()
        commands = palette_commands()
        self.assertEqual(len(commands), len(names))
        self.assertEqual(len(preset_asset_paths()), len(names))

        for command, (family, family_names) in zip(commands, names.items()):
            target, property_name, text = command.removeprefix("set ").split(" ", 2)
            self.assertEqual((target, property_name), (f"DA_{family}Preset", "WeatherState"))
            self.assertIn(f"/Game/light/Curves/{family}/DA_{family}Preset", preset_asset_paths())
            self.assertEqual(text.count("("), text.count(")"))
            self.assertEqual(text.count("Curve="), len(family_names))

            for name in family_names:
                field = field_paths()[name.removeprefix(family)].rsplit(".", 1)[-1]
                self.assertIn(f"{field}=(Curve={PALETTE_ROOT_TOKEN}/{family}/{name}.{name})", text)


if __name__ == "__main__":
    unittest.main()
