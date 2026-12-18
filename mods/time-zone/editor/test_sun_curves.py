import unittest

from blueprint_spec import (
    KYIV_CURVE_INDEX,
    MIN_LIGHT_ELEVATION_DEG,
    PRIPYAT_LATITUDE_DEG,
    SUN_CURVE_BAND_COUNT,
    SUN_SHIFT_BUCKET_COUNT,
    SUN_SHIFT_ZERO_BUCKET,
)
from sun_curves import (
    band_latitude,
    build_curve,
    curve_asset_name,
    curve_periods,
    period_geometry,
    shift_hours,
    sun_elevation,
)


class PeriodGeometryTests(unittest.TestCase):
    def test_winter_kyiv_period_matches_usno(self) -> None:
        # Period 12/1 midpoint is Dec 8; USNO Pripyat Dec 8-13 sunset ~15:51, civil dusk ~16:31.
        geometry = period_geometry(12, 1, KYIV_CURVE_INDEX)
        self.assertAlmostEqual(geometry.sunset, 15 + 51 / 60, delta=0.1)
        self.assertAlmostEqual(geometry.dusk, 16 + 31 / 60, delta=0.1)

    def test_summer_kyiv_noon_carries_the_dst_shift(self) -> None:
        kyiv = period_geometry(7, 1, KYIV_CURVE_INDEX)
        band = period_geometry(7, 1, 23)
        self.assertAlmostEqual(kyiv.noon - band.noon, 0.996, delta=0.01)
        self.assertAlmostEqual(band.noon, 12.0, delta=0.2)

    def test_band_latitudes_cover_the_configured_range(self) -> None:
        self.assertEqual(band_latitude(KYIV_CURVE_INDEX), PRIPYAT_LATITUDE_DEG)
        self.assertEqual(band_latitude(1), -60.0)
        self.assertEqual(band_latitude(SUN_CURVE_BAND_COUNT), 70.0)
        # 44.34 rounds into the 45-degree band: index (44.34 + 65) / 5 rounded = 22.
        self.assertEqual(band_latitude(22), 45.0)

    def test_band_sunset_matches_the_latitude(self) -> None:
        # 45 N, early December, tz-meridian aligned: sunset ~16:21, not the Zone's 15:51.
        geometry = period_geometry(12, 1, 22)
        self.assertAlmostEqual(geometry.sunset, 16.35, delta=0.12)


class CurveShapeTests(unittest.TestCase):
    def assert_shape(self, month: int, half: int, index: int) -> None:
        curve = build_curve(month, half, index)
        times = [key[0] for key in curve.keys]
        yaws = [key[1] for key in curve.keys]
        elevations = [key[2] for key in curve.keys]

        self.assertEqual(times[0], 0.0)
        self.assertEqual(times[-1], 24.0)

        # One full turn per day, clockwise in the north, counterclockwise in the south.
        net_sweep = yaws[-1] - yaws[0]
        self.assertAlmostEqual(abs(net_sweep), 360.0, delta=1.0, msg=curve.name)
        direction = 1.0 if net_sweep >= 0 else -1.0

        for earlier, later in zip(yaws, yaws[1:]):
            self.assertGreaterEqual((later - earlier) * direction, -1e-6, f"{curve.name} yaw not monotonic")

        for elevation in elevations:
            self.assertGreaterEqual(elevation, MIN_LIGHT_ELEVATION_DEG - 1e-6, curve.name)

    def test_all_periods_and_bands_have_valid_shape(self) -> None:
        for index in (KYIV_CURVE_INDEX, 1, 7, 22, SUN_CURVE_BAND_COUNT):
            for month in range(1, 13):
                for half in (1, 2):
                    self.assert_shape(month, half, index)

    def noon_key(self, curve, geometry):
        return min(curve.keys, key=lambda key: abs(key[0] - geometry.noon))

    def test_noon_yaw_is_south_plus_offset(self) -> None:
        for month in (6, 12):
            geometry = period_geometry(month, 1, KYIV_CURVE_INDEX)
            yaw = self.noon_key(build_curve(month, 1, KYIV_CURVE_INDEX), geometry)[1]
            self.assertAlmostEqual(yaw % 360.0, 270.0, delta=4.0)

    def test_noon_elevation_tracks_season_and_latitude(self) -> None:
        winter_zone = period_geometry(12, 1, KYIV_CURVE_INDEX)
        winter_45 = period_geometry(12, 1, 22)
        zone_noon = self.noon_key(build_curve(12, 1, KYIV_CURVE_INDEX), winter_zone)[2]
        band_noon = self.noon_key(build_curve(12, 1, 22), winter_45)[2]
        # Real noon maxima: 90 - latitude - 23.2 in December.
        self.assertAlmostEqual(zone_noon, 90 - PRIPYAT_LATITUDE_DEG - 23.2, delta=1.5)
        self.assertAlmostEqual(band_noon, 90 - 45.0 - 23.2, delta=1.5)
        self.assertGreater(band_noon, zone_noon + 5.0)

    def test_polar_bands_collapse_instead_of_failing(self) -> None:
        # 70 N December: polar night, elevation pinned to the floor all "day".
        polar_winter = build_curve(12, 1, SUN_CURVE_BAND_COUNT)
        geometry = period_geometry(12, 1, SUN_CURVE_BAND_COUNT)
        day_keys = [key for key in polar_winter.keys if geometry.dawn <= key[0] <= geometry.dusk]
        self.assertTrue(day_keys)

        for key in day_keys:
            self.assertAlmostEqual(key[2], MIN_LIGHT_ELEVATION_DEG, delta=0.5)

        # 70 N June: midnight sun, the elevation never dips into the moon arc's deep-night shape.
        polar_summer = build_curve(6, 2, SUN_CURVE_BAND_COUNT)
        self.assertGreater(min(key[2] for key in polar_summer.keys), MIN_LIGHT_ELEVATION_DEG - 1e-6)

    def test_night_light_leaves_the_horizon_after_astronomical_twilight(self) -> None:
        # The post-dusk handoff light must not keep painting a sunset for hours: held low just
        # after dusk, well off the horizon by ~1.5 h after, and back down approaching dawn.
        geometry = period_geometry(12, 1, 22)
        curve = build_curve(12, 1, 22)

        def elevation_at(hours: float) -> float:
            wrapped = hours % 24.0
            return min(curve.keys, key=lambda key: abs(key[0] - wrapped))[2]

        self.assertLessEqual(elevation_at(geometry.dusk + 0.25), 5.0)
        self.assertGreaterEqual(elevation_at(geometry.dusk + 1.5), 25.0)
        self.assertGreaterEqual(elevation_at(geometry.dusk + geometry.night_hours / 2), 30.0)
        self.assertLessEqual(elevation_at(geometry.dawn + 24.0 - 0.25), 25.0)


class CatalogTests(unittest.TestCase):
    def test_catalog_has_the_kyiv_set_and_every_band_at_every_noon_shift(self) -> None:
        names = [curve_asset_name(*period) for period in curve_periods()]
        self.assertEqual(len(names), 24 + SUN_CURVE_BAND_COUNT * SUN_SHIFT_BUCKET_COUNT * 24)
        self.assertEqual(len(set(names)), len(names))
        self.assertIn(f"Sun_0_12_1_{SUN_SHIFT_ZERO_BUCKET}", names)
        self.assertNotIn("Sun_0_12_1_0", names)
        self.assertIn(f"Sun_22_12_1_{SUN_SHIFT_ZERO_BUCKET}", names)
        self.assertIn(f"Sun_{SUN_CURVE_BAND_COUNT}_6_2_{SUN_SHIFT_BUCKET_COUNT - 1}", names)

    def test_a_noon_shift_bucket_slides_the_whole_band_curve_along_the_clock(self) -> None:
        # Six 10-minute buckets are one hour: daylight saving time. Keys sit every 15 minutes.
        base = build_curve(12, 1, 22)
        shifted = build_curve(12, 1, 22, SUN_SHIFT_ZERO_BUCKET + 6)
        self.assertEqual(shifted.name, f"Sun_22_12_1_{SUN_SHIFT_ZERO_BUCKET + 6}")
        self.assertAlmostEqual(period_geometry(12, 1, 22, SUN_SHIFT_ZERO_BUCKET + 6).sunset,
                               period_geometry(12, 1, 22).sunset + 1.0)
        self.assertAlmostEqual(shift_hours(SUN_SHIFT_ZERO_BUCKET), 0.0)

        for earlier, later in zip(base.keys, shifted.keys[4:]):
            self.assertAlmostEqual(later[0], earlier[0] + 1.0)
            self.assertAlmostEqual(later[2], earlier[2], places=6, msg=f"elevation at {earlier[0]}")
            turns = (later[1] - earlier[1] + 180.0) % 360.0 - 180.0
            self.assertAlmostEqual(turns, 0.0, places=6, msg=f"yaw at {earlier[0]}")

    def test_csv_rows_match_keys(self) -> None:
        # The importer keys every row, so a header row would add a zero key at hour 0.
        curve = build_curve(3, 2, 10)
        lines = curve.to_csv().strip().splitlines()
        self.assertEqual(len(lines), len(curve.keys))
        self.assertEqual([float(line.split(",")[0]) for line in lines], [round(key[0], 4) for key in curve.keys])
        self.assertTrue(all(len(line.split(",")) == 5 for line in lines))

    def test_csv_uses_vanilla_channel_layout(self) -> None:
        # Cooked vanilla keys: noon R = -29.6 (pitch), B = 0 by day; at night B = -R (moon).
        geometry = period_geometry(12, 1, 22)
        rows = {
            float(line.split(",")[0]): [float(value) for value in line.split(",")[1:]]
            for line in build_curve(12, 1, 22).to_csv().strip().splitlines()
        }
        noon_r, _, noon_b, _ = min(rows.items(), key=lambda row: abs(row[0] - geometry.noon))[1]
        self.assertAlmostEqual(noon_r, -sun_elevation(geometry, geometry.noon), delta=0.5)
        self.assertEqual(noon_b, 0.0)

        midnight_r, _, midnight_b, _ = rows[0.0]
        self.assertLess(midnight_r, 0.0)
        self.assertAlmostEqual(midnight_b, -midnight_r)


if __name__ == "__main__":
    unittest.main()
