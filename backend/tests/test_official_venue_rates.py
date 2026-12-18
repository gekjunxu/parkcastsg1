from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_official_venue_rates import (
    GARDENS_BY_THE_BAY_URL,
    GARDENS_RATE_SOURCE,
    GARDENS_TARGET_IDS,
    THE_KALLANG_GUIDE_URL,
    THE_KALLANG_RATE_SOURCE,
    THE_KALLANG_TARGET_IDS,
    apply_official_venue_rates,
    parse_gardens_by_the_bay_page,
    parse_the_kallang_guide_text,
)


FIXTURE = (
    Path(__file__).parents[2]
    / "src"
    / "data_pipeline"
    / "fixtures"
    / "official_venue_rates"
    / "gardens_by_the_bay.html"
)
KALLANG_FIXTURE = FIXTURE.with_name("the_kallang_guide.txt")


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

    def test_kallang_guide_maps_shared_tariff_to_existing_sports_hub_records(self):
        overrides = parse_the_kallang_guide_text(
            KALLANG_FIXTURE.read_text(encoding="utf-8"), date(2026, 12, 18)
        )

        self.assertEqual(set(overrides), THE_KALLANG_TARGET_IDS)
        for values in overrides.values():
            self.assertEqual(
                values["weekdays_rate_1"],
                "Daily 0000-2359: $0.65 per 30 minutes; 10-min grace; per-minute charging",
            )
            self.assertEqual(values["rate_source"], THE_KALLANG_RATE_SOURCE)
            self.assertEqual(values["rate_source_url"], THE_KALLANG_GUIDE_URL)
            self.assertEqual(values["rate_as_of"], "2026-12-18")

    def test_kallang_parser_fails_closed_when_tariff_marker_changes(self):
        with self.assertRaisesRegex(ValueError, "published car tariff"):
            parse_the_kallang_guide_text(
                KALLANG_FIXTURE.read_text(encoding="utf-8").replace(
                    "$0.65 per half hour", "contact venue for current tariff"
                ),
                date(2026, 12, 18),
            )


if __name__ == "__main__":
    unittest.main()
