import unittest

from palette_curves import (
    VANILLA_DUSK,
    VANILLA_NOON,
    VANILLA_SUNSET,
    all_palette_curves,
    build_warp,
    load_vault,
    sample_channel,
    warp_channel,
)
from sun_curves import period_geometry

WINTER_45 = period_geometry(12, 1, 22)  # 45 N band, early December


class WarpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.warp = build_warp(WINTER_45)

    def test_anchors_map_exactly(self) -> None:
        self.assertAlmostEqual(self.warp(VANILLA_SUNSET), WINTER_45.sunset, places=6)
        self.assertAlmostEqual(self.warp(VANILLA_DUSK), WINTER_45.dusk, places=6)
        self.assertAlmostEqual(self.warp(VANILLA_NOON), WINTER_45.noon, places=6)

    def test_warp_is_monotonic(self) -> None:
        samples = [4.5 + step * 0.25 for step in range(97)]
        mapped = [self.warp(hour) for hour in samples]

        for earlier, later in zip(mapped, mapped[1:]):
            self.assertLess(earlier, later)

        self.assertAlmostEqual(mapped[-1] - mapped[0], 24.0, places=6)

    def test_vanilla_sunset_block_lands_at_real_dusk(self) -> None:
        # Vanilla 21:00 (mid sunset) must land between the real sunset and real civil dusk.
        mapped = self.warp(21.0)
        self.assertGreater(mapped, WINTER_45.sunset)
        self.assertLess(mapped, WINTER_45.dusk)

    def test_twilight_decay_keeps_absolute_pace(self) -> None:
        # Vanilla's full-dark hour pins ~1.33 h after the real dusk instead of stretching
        # across the long winter night; the pre-dawn mirror pins before the real dawn.
        self.assertAlmostEqual(self.warp(23.0), WINTER_45.dusk + 1.33, places=6)
        self.assertAlmostEqual(self.warp(4.0 + 24.0), WINTER_45.dawn + 24.0 - 1.33, places=6)
        # So by 19:00 on the clock the palette is deep night, not decay.
        self.assertLess(self.warp(23.0), 18.5)


class WarpChannelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.warp = build_warp(WINTER_45)

    def test_values_are_preserved_and_times_resorted(self) -> None:
        keys = [[0.0, 10.0], [4.5, 1.0], [13.0, 2.0], [20.5, 3.0], [21.5, 4.0], [24.0, 10.0]]
        warped = warp_channel(keys, self.warp)
        times = [key[0] for key in warped]
        values = {value for _, value in warped}
        self.assertEqual(times, sorted(times))
        self.assertEqual(times[0], 0.0)
        self.assertEqual(times[-1], 24.0)
        self.assertTrue({1.0, 2.0, 3.0, 4.0}.issubset(values))
        # The daytime anchor keys land on the real schedule.
        self.assertAlmostEqual(dict((round(v, 3), t) for t, v in warped)[2.0], WINTER_45.noon, places=3)
        self.assertAlmostEqual(dict((round(v, 3), t) for t, v in warped)[3.0], WINTER_45.sunset, places=3)

    def test_wrap_is_seamless(self) -> None:
        keys = [[0.0, 5.0], [12.0, 9.0], [24.0, 5.5]]
        warped = warp_channel(keys, self.warp)
        self.assertEqual(warped[0][0], 0.0)
        self.assertEqual(warped[-1][0], 24.0)
        self.assertEqual(warped[0][1], warped[-1][1])

    def test_sampling_matches_vanilla_through_the_warp(self) -> None:
        keys = [[0.0, 1.0], [4.5, 0.2], [13.0, 0.9], [20.5, 0.4], [21.5, 0.1], [24.0, 1.0]]
        warped = warp_channel(keys, self.warp)

        for vanilla_hour in (6.0, 10.0, 15.0, 20.0, 21.0, 21.25):
            expected = sample_channel(keys, vanilla_hour)
            actual = sample_channel(warped, self.warp(vanilla_hour) % 24.0)
            self.assertAlmostEqual(actual, expected, places=3, msg=f"vanilla hour {vanilla_hour}")


class CatalogTests(unittest.TestCase):
    def test_vault_loads_complete(self) -> None:
        vault = load_vault()
        self.assertEqual(len(vault), 10)
        self.assertEqual(sum(len(curves) for curves in vault.values()), 970)
        self.assertIn("ClearlyHorizonColor", vault["Clearly"])

    def test_all_curves_generate_valid_csv(self) -> None:
        curves = all_palette_curves(12, 1, 22)
        # 970 vault curves minus the non-hour-keyed transfer functions and empty curves.
        self.assertEqual(len(curves), 924)
        color = next(c for c in curves if c.name == "ClearlyHorizonColor")
        csv_lines = color.to_csv().strip().splitlines()
        self.assertTrue(all(len(line.split(",")) == 5 for line in csv_lines))
        float_curve = next(c for c in curves if c.curve_type == "CurveFloat")
        float_lines = float_curve.to_csv().strip().splitlines()
        self.assertTrue(all(len(line.split(",")) == 2 for line in float_lines))

        # The importer keys every row, so a header row would add a zero key at hour 0.
        for lines in (csv_lines, float_lines):
            times = [float(line.split(",")[0]) for line in lines]
            self.assertEqual(times, sorted(times))

        for curve in curves:
            for channel in curve.channels:
                if channel:
                    times = [key[0] for key in channel]
                    self.assertEqual(times, sorted(times), curve.name)
                    self.assertEqual(times[0], 0.0, curve.name)
                    self.assertEqual(times[-1], 24.0, curve.name)

    def test_horizon_color_dusk_block_moves_to_real_dusk(self) -> None:
        # The vanilla orange block lives around 19-21.5; after the warp its influence must be
        # gone from the early evening: the warped curve at clock 19:00 equals the vanilla curve
        # deep in its night, not its golden hour.
        vault = load_vault()
        vanilla = vault["Clearly"]["ClearlyHorizonColor"]["channels"][0]
        warp = build_warp(WINTER_45)
        warped = warp_channel(vanilla, warp)
        # 19:00 on the warped clock sits in the night segment (dusk 16.9 + fraction of night).
        night_equivalent = sample_channel(warped, 19.0)
        vanilla_at_19 = sample_channel(vanilla, 19.0)
        vanilla_deep_night = sample_channel(vanilla, 23.5)
        self.assertNotAlmostEqual(night_equivalent, vanilla_at_19, places=2)
        self.assertLess(abs(night_equivalent - vanilla_deep_night), abs(night_equivalent - vanilla_at_19))


if __name__ == "__main__":
    unittest.main()
