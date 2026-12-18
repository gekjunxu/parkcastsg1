from datetime import date
import unittest

from src.data_pipeline.geocode_rates_carparks import (
    _distance_metres,
    _in_singapore,
    _is_current_rate,
)


class GeocodeRatesTests(unittest.TestCase):
    def test_rate_filter_requires_current_provenance(self):
        today = date(2026, 12, 18)
        current = {
            "rate_source": "test",
            "rate_source_url": "https://example.test/rates",
            "rate_as_of": "2026-12-18",
            "rate_valid_until": "",
        }
        stale = {**current, "rate_as_of": "2026-10-01"}
        expired = {**current, "rate_valid_until": "2026-12-17"}

        self.assertTrue(_is_current_rate(current, today))
        self.assertFalse(_is_current_rate(stale, today))
        self.assertFalse(_is_current_rate(expired, today))

    def test_coordinates_are_limited_to_singapore(self):
        self.assertTrue(_in_singapore(1.3521, 103.8198))
        self.assertFalse(_in_singapore(51.5074, -0.1278))

    def test_duplicate_distance_uses_metres(self):
        self.assertLess(_distance_metres(1.3521, 103.8198, 1.3521, 103.8198), 1)
        self.assertGreater(_distance_metres(1.3521, 103.8198, 1.3530, 103.8198), 40)


if __name__ == "__main__":
    unittest.main()
