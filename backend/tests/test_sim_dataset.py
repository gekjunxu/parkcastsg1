from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_sim_carparks import parse_sim_page


FIXTURE = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "sim_carparks" / "contact.html"


class SimDatasetTests(unittest.TestCase):
    def test_parses_both_official_sim_carparks_and_current_rates(self):
        rows = parse_sim_page(FIXTURE.read_text(encoding="utf-8"), date(2026, 12, 18))

        self.assertEqual(
            [row["carpark_id"] for row in rows],
            ["SIM_CLEMENTI", "SIM_MANAGEMENT_HOUSE"],
        )
        self.assertEqual(rows[0]["weekdays_rate_1"], "0600-2300: $1.32 per hour (30-min block)")
        self.assertIn("Public holidays: closed", rows[0]["sunday_ph_rate"])
        self.assertEqual(rows[1]["weekdays_rate_2"], "1801-2359: $2.50 per entry")
        self.assertEqual(rows[1]["saturday_rate"], "0600-2359: $2.50 per entry")
        self.assertTrue(all(row["rate_source"] == "SIM official contact page" for row in rows))
        self.assertTrue(all(row["rate_source_url"] == "https://www.sim.edu.sg/contact-us" for row in rows))
        self.assertTrue(all(row["rate_as_of"] == "2026-12-18" for row in rows))

    def test_fails_closed_when_the_official_rate_marker_disappears(self):
        html = FIXTURE.read_text(encoding="utf-8").replace("S$1.32 per hour", "rate unavailable")

        with self.assertRaisesRegex(ValueError, "missing marker"):
            parse_sim_page(html, date(2026, 12, 18))
