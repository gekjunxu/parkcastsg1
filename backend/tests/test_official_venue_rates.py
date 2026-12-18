from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_official_venue_rates import (
    GARDENS_BY_THE_BAY_URL,
    GARDENS_RATE_SOURCE,
    GARDENS_TARGET_IDS,
    apply_official_venue_rates,
    parse_gardens_by_the_bay_page,
)


FIXTURE = (
    Path(__file__).parents[2]
    / "src"
    / "data_pipeline"
    / "fixtures"
    / "official_venue_rates"
    / "gardens_by_the_bay.html"
)


class OfficialVenueRateTests(unittest.TestCase):
    def test_gardens_page_maps_only_stable_existing_targets(self):
        overrides = parse_gardens_by_the_bay_page(
            FIXTURE.read_text(encoding="utf-8"), date(2026, 12, 18)
        )

        self.assertEqual(set(overrides), GARDENS_TARGET_IDS)
        self.assertEqual(
            overrides["way/171981662"]["weekdays_rate_1"],
            "Daily 0500-0200: $0.035 per minute; max $30 per day",
        )
        self.assertEqual(overrides["gp:ChIJ89sRlc8Z2jERpBQOYymQmQQ"]["rate_source"], GARDENS_RATE_SOURCE)
        self.assertEqual(
            overrides["gp:ChIJ89sRlc8Z2jERpBQOYymQmQQ"]["rate_source_url"],
            GARDENS_BY_THE_BAY_URL,
        )

    def test_overlay_fails_closed_if_a_catalogue_target_disappears(self):
        overrides = {
            "way/171981662": {
                "weekdays_rate_1": "$1/hour",
                "rate_source": GARDENS_RATE_SOURCE,
                "rate_source_url": GARDENS_BY_THE_BAY_URL,
                "rate_as_of": "2026-12-18",
            }
        }

        with self.assertRaisesRegex(ValueError, "way/171981662"):
            apply_official_venue_rates(
                [{"external_id": "way/changed", "name": "The Meadow Carpark"}],
                overrides,
            )

    def test_overlay_preserves_other_locations_and_stamps_provenance(self):
        overrides = parse_gardens_by_the_bay_page(
            FIXTURE.read_text(encoding="utf-8"), date(2026, 12, 18)
        )
        rows = [
            {"external_id": "way/171981662", "name": "The Meadow Carpark"},
            {"external_id": "way/other", "name": "Other OSM carpark"},
        ]

        updated = apply_official_venue_rates(
            rows,
            overrides,
            expected_ids={"way/171981662"},
        )

        meadow = updated[0]
        self.assertEqual(meadow["weekdays_rate_1"], "Daily 0500-0200: $0.035 per minute; max $30 per day")
        self.assertEqual(meadow["rate_as_of"], "2026-12-18")
        self.assertEqual(updated[1]["name"], "Other OSM carpark")


if __name__ == "__main__":
    unittest.main()
